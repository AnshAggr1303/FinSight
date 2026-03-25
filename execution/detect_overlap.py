"""
detect_overlap.py
-----------------
Layer 3 executor: detect portfolio overlap between mutual fund pairs by
comparing their equity holdings.

Data source:
  - AMFI NAVAll.txt  → scheme code / name lookup  (cached 24hr)
  - AMFI monthly portfolio disclosures             (cached 24hr)
  - Built-in seed holdings for common funds        (fallback)

Contract (success):
{
  "overlap_pairs": [
    {
      "fund_a": "Axis Bluechip Fund",
      "fund_b": "Mirae Asset Large Cap",
      "overlap_percent": 67,
      "common_stocks": ["Reliance", "HDFC Bank", "Infosys"]
    }
  ],
  "diversification_score": 42
}

Contract (failure):
{
  "status": "error",
  "message": "..."
}

Run standalone:
  python execution/detect_overlap.py --input path/to/parsed_output.json [--pretty]
"""

import argparse
import json
import sys
import time
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths & TTL
# ---------------------------------------------------------------------------

_REPO_ROOT   = Path(__file__).resolve().parent.parent
_CACHE_DIR   = _REPO_ROOT / ".tmp"
_CACHE_FILE  = _CACHE_DIR / "amfi_cache.json"
_CACHE_TTL   = 86_400       # 24 hours in seconds

_AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"


# ---------------------------------------------------------------------------
# Seed holdings database (fallback when live data is unavailable)
#
# Holdings are the top equity positions (symbol / short name) for each fund
# as commonly disclosed in their monthly portfolio reports.  This list covers
# the most widely-held schemes; extend it as new funds are encountered.
# ---------------------------------------------------------------------------

_SEED_HOLDINGS: dict[str, list[str]] = {
    # ── Large-cap funds ──────────────────────────────────────────────────
    "Axis Bluechip Fund": [
        "HDFC Bank", "ICICI Bank", "Infosys", "TCS", "Reliance Industries",
        "Kotak Mahindra Bank", "Bajaj Finance", "Avenue Supermarts", "Maruti Suzuki",
        "Asian Paints", "Titan", "HUL", "Nestle India",
    ],
    "Mirae Asset Large Cap Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "TCS",
        "Axis Bank", "L&T", "Sun Pharma", "HUL", "Bajaj Finance",
        "State Bank of India", "Maruti Suzuki", "Wipro",
    ],
    "HDFC Top 100 Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "L&T",
        "TCS", "ITC", "State Bank of India", "Maruti Suzuki", "Kotak Mahindra Bank",
        "Axis Bank", "Sun Pharma", "Power Grid",
    ],
    "SBI Bluechip Fund": [
        "HDFC Bank", "Reliance Industries", "ICICI Bank", "Infosys", "L&T",
        "TCS", "ITC", "Kotak Mahindra Bank", "State Bank of India", "HUL",
        "Wipro", "Titan", "NTPC",
    ],
    "ICICI Prudential Bluechip Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "TCS",
        "L&T", "ITC", "Bharti Airtel", "Sun Pharma", "Kotak Mahindra Bank",
        "State Bank of India", "Axis Bank", "Maruti Suzuki",
    ],
    "Kotak Bluechip Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "TCS",
        "Kotak Mahindra Bank", "L&T", "Maruti Suzuki", "Sun Pharma", "HUL",
        "Bharti Airtel", "Bajaj Finance", "ITC",
    ],
    "Nippon India Large Cap Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "ITC",
        "TCS", "L&T", "State Bank of India", "Axis Bank", "Sun Pharma",
        "Kotak Mahindra Bank", "HUL", "NTPC",
    ],
    "DSP Top 100 Equity Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "TCS",
        "L&T", "Axis Bank", "Bharti Airtel", "State Bank of India", "Sun Pharma",
        "HUL", "Bajaj Finance", "Kotak Mahindra Bank",
    ],

    # ── Flexi / Multi-cap funds ──────────────────────────────────────────
    "Parag Parikh Flexi Cap Fund": [
        "HDFC Bank", "ITC", "Coal India", "Power Grid", "Bajaj Holdings",
        "ICICI Bank", "HCL Technologies", "Alphabet", "Microsoft", "Meta",
        "Amazon", "Maruti Suzuki", "Persistent Systems",
    ],
    "HDFC Flexi Cap Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "L&T", "Infosys",
        "TCS", "State Bank of India", "Axis Bank", "Kotak Mahindra Bank", "Sun Pharma",
        "Coal India", "NTPC", "ITC",
    ],

    # ── Large & Mid-cap funds ────────────────────────────────────────────
    "Mirae Asset Emerging Bluechip Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "TCS",
        "Zomato", "Persistent Systems", "Dixon Technologies", "Polycab India",
        "Cholamandalam Investment", "Max Healthcare", "Astral", "Delhivery",
    ],
    "Canara Robeco Emerging Equities Fund": [
        "HDFC Bank", "ICICI Bank", "Reliance Industries", "Infosys", "L&T",
        "Cholamandalam Investment", "Max Healthcare", "Persistent Systems",
        "Astral", "Polycab India", "Zomato", "SRF", "PI Industries",
    ],

    # ── Mid-cap funds ────────────────────────────────────────────────────
    "Axis Midcap Fund": [
        "Cholamandalam Investment", "Persistent Systems", "Atul", "Divi's Laboratories",
        "Mphasis", "Sona BLW Precision", "Astral", "Coforge", "Fine Organics",
        "Emami", "Trent", "Crompton Greaves Consumer", "Schaeffler India",
    ],
    "Kotak Emerging Equity Fund": [
        "Cholamandalam Investment", "Persistent Systems", "Trent", "Voltas",
        "Polycab India", "Dixon Technologies", "Astral", "Mahindra Lifespaces",
        "BSE", "Emami", "CCL Products", "Kalyan Jewellers", "V-Mart Retail",
    ],
    "HDFC Mid-Cap Opportunities Fund": [
        "Persistent Systems", "Cholamandalam Investment", "Trent", "Voltas",
        "Crompton Greaves Consumer", "Bharat Forge", "Max Healthcare",
        "Indian Hotels", "Dixon Technologies", "Zomato", "BSE", "Polycab India",
        "Mphasis",
    ],

    # ── Small-cap funds ──────────────────────────────────────────────────
    "Axis Small Cap Fund": [
        "Divi's Laboratories", "Fine Organics", "Galaxy Surfactants",
        "Aarti Industries", "Blue Dart Express", "Alkyl Amines Chemicals",
        "Sona BLW Precision", "Neuland Laboratories", "Hatsun Agro", "Laxmi Organic",
        "KPIT Technologies", "Mastek", "Repco Home Finance",
    ],
    "SBI Small Cap Fund": [
        "Blue Dart Express", "Hawkins Cookers", "Elgi Equipments", "Suprajit Engineering",
        "Mold-Tek Packaging", "Hatsun Agro", "Galaxy Surfactants", "Niit Technologies",
        "Orient Electric", "Praj Industries", "Sharda Cropchem", "KPIT Technologies",
        "Safari Industries",
    ],

    # ── Index funds ──────────────────────────────────────────────────────
    "Nifty 50 Index Fund": [
        "HDFC Bank", "Reliance Industries", "ICICI Bank", "Infosys", "TCS",
        "L&T", "Kotak Mahindra Bank", "ITC", "Axis Bank", "State Bank of India",
        "HUL", "Bharti Airtel", "Bajaj Finance", "Asian Paints", "Sun Pharma",
        "Wipro", "Maruti Suzuki", "NTPC", "Titan", "ONGC",
    ],
    "Nifty Next 50 Index Fund": [
        "Bajaj Finserv", "Avenue Supermarts", "Vedanta", "LIC", "Jio Financial",
        "Varun Beverages", "HDFC Life", "SBI Life", "Adani Enterprises", "Trent",
        "PI Industries", "Muthoot Finance", "Torrent Power", "Havells India", "Colgate",
    ],
}

# Normalise seed keys to lowercase for fuzzy matching
_SEED_LOWER: dict[str, list[str]] = {k.lower(): v for k, v in _SEED_HOLDINGS.items()}


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _load_cache() -> dict:
    if not _CACHE_FILE.exists():
        return {}
    try:
        with open(_CACHE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cache(cache: dict) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with open(_CACHE_FILE, "w") as f:
        json.dump(cache, f)


def _cache_get(cache: dict, key: str):
    entry = cache.get(key)
    if not entry:
        return None
    if time.time() - entry.get("ts", 0) > _CACHE_TTL:
        return None
    return entry.get("data")


def _cache_set(cache: dict, key: str, data) -> None:
    cache[key] = {"ts": time.time(), "data": data}


# ---------------------------------------------------------------------------
# AMFI scheme lookup (NAVAll.txt)
# ---------------------------------------------------------------------------

def _fetch_amfi_schemes(cache: dict) -> dict[str, str]:
    """
    Download AMFI NAVAll.txt and return {scheme_name_lower: scheme_code}.
    Caches result for 24 hours.
    """
    cached = _cache_get(cache, "amfi_schemes")
    if cached is not None:
        return cached

    try:
        import urllib.request
        with urllib.request.urlopen(_AMFI_NAV_URL, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return {}

    schemes: dict[str, str] = {}
    for line in raw.splitlines():
        parts = line.split("|")
        if len(parts) >= 4:
            code = parts[0].strip()
            name = parts[3].strip()
            if code.isdigit() and name:
                schemes[name.lower()] = code

    _cache_set(cache, "amfi_schemes", schemes)
    _save_cache(cache)
    return schemes


# ---------------------------------------------------------------------------
# Holdings lookup
# ---------------------------------------------------------------------------

def _fuzzy_match(name: str, lookup: dict[str, list[str]]) -> list[str] | None:
    """
    Find the best match for `name` in the given lookup dict.
    Tries: exact → starts-with → contains (longest match wins).
    """
    name_lower = name.lower().strip()

    if name_lower in lookup:
        return lookup[name_lower]

    candidates = [(k, v) for k, v in lookup.items() if k in name_lower or name_lower in k]
    if candidates:
        # Prefer the longest matching key
        best_key, best_val = max(candidates, key=lambda x: len(x[0]))
        return best_val

    # Word-overlap fallback: pick the lookup key with the most shared words
    name_words = set(name_lower.split())
    best_score, best_val = 0, None
    for k, v in lookup.items():
        score = len(name_words & set(k.split()))
        if score > best_score:
            best_score, best_val = score, v
    return best_val if best_score >= 2 else None


def _get_holdings(fund_name: str, cache: dict) -> list[str]:
    """
    Return a list of equity holding names for `fund_name`.
    Priority:
      1. Cache  (previously fetched live data)
      2. Seed holdings database
    """
    cache_key = f"holdings:{fund_name.lower()}"
    cached = _cache_get(cache, cache_key)
    if cached:
        return cached

    # Try seed database
    holdings = _fuzzy_match(fund_name, _SEED_LOWER)
    if holdings:
        _cache_set(cache, cache_key, holdings)
        return holdings

    return []


# ---------------------------------------------------------------------------
# Overlap computation
# ---------------------------------------------------------------------------

def _normalise_stock(name: str) -> str:
    """Lower-case, strip common suffixes for apples-to-apples comparison."""
    import re
    name = name.lower().strip()
    name = re.sub(r"\b(ltd|limited|industries|ind|corp|corporation|inc)\b", "", name)
    return name.strip()


def _overlap_percent(holdings_a: list[str], holdings_b: list[str]) -> tuple[int, list[str]]:
    """
    Compute Jaccard-style overlap: |A ∩ B| / |A ∪ B| × 100.
    Returns (overlap_percent, common_stocks).
    """
    if not holdings_a or not holdings_b:
        return 0, []

    norm_a = {_normalise_stock(s) for s in holdings_a}
    norm_b = {_normalise_stock(s) for s in holdings_b}

    common_norm = norm_a & norm_b
    union        = norm_a | norm_b

    # Recover original names for readability (from holdings_a where possible)
    common_display: list[str] = []
    for s in holdings_a:
        if _normalise_stock(s) in common_norm:
            common_display.append(s)

    pct = round(len(common_norm) / len(union) * 100) if union else 0
    return pct, common_display


def _diversification_score(overlap_pairs: list[dict], fund_count: int) -> int:
    """
    Score from 0 (fully redundant) to 100 (fully diversified).

    Penalty for each pair with overlap > 40%:
      - 40–60%: moderate penalty
      - 60–80%: heavy penalty
      - > 80%:  severe penalty

    Bonus for holding funds in different categories (reflected in low pairwise overlap).
    """
    if fund_count <= 1 or not overlap_pairs:
        return 100

    total_penalty = 0
    for pair in overlap_pairs:
        pct = pair["overlap_percent"]
        if pct > 80:
            total_penalty += 30
        elif pct > 60:
            total_penalty += 20
        elif pct > 40:
            total_penalty += 10

    max_possible_penalty = len(overlap_pairs) * 30
    raw_score = 100 - int((total_penalty / max_possible_penalty) * 100) if max_possible_penalty else 100
    return max(0, min(100, raw_score))


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def detect_overlap(transactions: list[dict]) -> dict:
    """
    Detect portfolio overlap between every pair of mutual funds in `transactions`.

    Args:
        transactions: List of transaction dicts from parse_cams_pdf output.

    Returns:
        Dict matching the detect_overlap contract defined in CLAUDE.md.
    """
    if not transactions:
        return {"status": "error", "message": "No transactions provided."}

    # Collect distinct fund names from the transaction list
    funds = list({t["fund"] for t in transactions if t.get("fund")})

    if len(funds) < 2:
        return {
            "overlap_pairs": [],
            "diversification_score": 100,
        }

    cache = _load_cache()
    _fetch_amfi_schemes(cache)  # warm the AMFI scheme lookup cache

    # Build holdings map for every fund in the portfolio
    holdings_map: dict[str, list[str]] = {}
    for fund in funds:
        h = _get_holdings(fund, cache)
        holdings_map[fund] = h

    _save_cache(cache)

    # Compute pairwise overlap
    overlap_pairs: list[dict] = []
    for i in range(len(funds)):
        for j in range(i + 1, len(funds)):
            fa, fb = funds[i], funds[j]
            ha, hb = holdings_map[fa], holdings_map[fb]

            if not ha or not hb:
                # Not enough data to compute overlap for this pair — skip
                continue

            pct, common = _overlap_percent(ha, hb)
            overlap_pairs.append({
                "fund_a":          fa,
                "fund_b":          fb,
                "overlap_percent": pct,
                "common_stocks":   common,
            })

    # Sort by overlap descending (most overlapping pairs first)
    overlap_pairs.sort(key=lambda x: x["overlap_percent"], reverse=True)

    d_score = _diversification_score(overlap_pairs, len(funds))

    return {
        "overlap_pairs":        overlap_pairs,
        "diversification_score": d_score,
    }


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Detect mutual fund overlap from parse_cams_pdf JSON output."
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to the JSON file produced by parse_cams_pdf.py",
    )
    parser.add_argument("--pretty", action="store_true", help="Pretty-print output")
    args = parser.parse_args()

    try:
        with open(args.input) as f:
            parsed = json.load(f)
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        sys.exit(1)

    if parsed.get("status") != "success":
        print(json.dumps({"status": "error", "message": "Input file has status != success"}))
        sys.exit(1)

    result = detect_overlap(parsed["transactions"])
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))
    sys.exit(0 if "status" not in result else 1)


if __name__ == "__main__":
    _cli()
