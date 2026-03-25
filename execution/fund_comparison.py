"""
fund_comparison.py
------------------
Layer 3 executor: compare mutual fund NAV performance, compute hypothetical
returns for a given investment amount, and rank funds against category peers.

Data sources:
  - AMFI NAVHistoryReport (per scheme, date-ranged) — cached 24hr per scheme
  - AMFI NAVAll.txt — scheme code + category lookup — cached 24hr
  - Seed category map for common funds (fallback)

Contract (success):
{
  "nav_history": {
    "Fund Name": [
      {"date": "YYYY-MM-DD", "nav": 75.79},
      ...  # weekly data points only
    ]
  },
  "hypothetical": {
    "Fund Name": {
      "invested": 10000.0,
      "nav_on_start": 75.79,
      "units_purchased": 131.93,
      "nav_on_end": 83.78,
      "current_value": 11054.0,
      "return_percent": 10.54,
      "start_date": "2024-04-16",
      "end_date": "2025-03-27"
    }
  },
  "peer_comparison": {
    "Fund Name": {
      "category": "Flexi Cap",
      "your_return_percent": 10.54,
      "your_rank": 34,
      "total_in_category": 89,
      "percentile": 62,
      "top_funds": [
        {"name": "...", "return_percent": 34.2, "scheme_code": "120503"}
      ]
    }
  },
  "status": "success"
}

Run standalone:
  python execution/fund_comparison.py --input .tmp/parsed_transactions/output.json \
    --amount 10000 [--pretty]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths & TTL
# ---------------------------------------------------------------------------

_REPO_ROOT     = Path(__file__).resolve().parent.parent
_TMP_DIR       = _REPO_ROOT / ".tmp"
_NAV_HIST_DIR  = _TMP_DIR / "nav_history"
_CACHE_FILE    = _TMP_DIR / "amfi_cache.json"
_PEER_CACHE    = _TMP_DIR / "peer_cache.json"
_CACHE_TTL     = 86_400   # 24 hours

_AMFI_NAV_URL   = "https://www.amfiindia.com/spages/NAVAll.txt"
_MFAPI_BASE_URL = "https://api.mfapi.in/mf"   # JSON: {"data": [{"date":"DD-MM-YYYY","nav":"87.00"}]}


# ---------------------------------------------------------------------------
# Seed: scheme codes for common funds (fallback when AMFI lookup is slow/absent)
# ---------------------------------------------------------------------------

_SEED_SCHEME_CODES: dict[str, str] = {
    # ── Large-cap ─────────────────────────────────────────────────────────
    "axis bluechip fund":                     "120503",
    "mirae asset large cap fund":             "118989",
    "mirae asset emerging bluechip fund":     "118778",
    "hdfc top 100 fund":                      "100267",
    "hdfc flexi cap fund":                    "100263",
    "hdfc mid-cap opportunities fund":        "100432",
    "sbi bluechip fund":                      "103204",
    "sbi small cap fund":                     "109230",
    "icici prudential bluechip fund":         "130655",
    "kotak bluechip fund":                    "103503",
    "kotak emerging equity fund":             "103060",
    "nippon india large cap fund":            "102885",
    "dsp top 100 equity fund":                "100232",
    "parag parikh flexi cap fund":            "122639",
    "axis midcap fund":                       "120843",
    "canara robeco emerging equities fund":   "102270",
    "quant flexi cap fund":                   "148451",
    "jm flexi cap fund":                      "103413",
    "nifty 50 index fund":                    "120478",
    "nifty next 50 index fund":               "120479",
    # ── Funds commonly seen in CAMS statements (direct-plan variants) ─────
    "tata digital india fund":                "135800",
    "aditya birla sun life psu equity fund":  "147844",
    "quant infrastructure fund":              "120833",
    "axis small cap fund":                    "119598",
    "kotak emerging equity fund":             "103060",
    "mirae asset tax saver fund":             "128029",
    "parag parikh tax saver fund":            "147481",
    "quant active fund":                      "120828",
    "quant small cap fund":                   "120842",
    "quant mid cap fund":                     "120841",
}

# Seed categories for common funds (fallback)
_SEED_CATEGORIES: dict[str, str] = {
    "axis bluechip fund":                     "Large Cap",
    "mirae asset large cap fund":             "Large Cap",
    "hdfc top 100 fund":                      "Large Cap",
    "sbi bluechip fund":                      "Large Cap",
    "icici prudential bluechip fund":         "Large Cap",
    "kotak bluechip fund":                    "Large Cap",
    "nippon india large cap fund":            "Large Cap",
    "dsp top 100 equity fund":                "Large Cap",
    "mirae asset emerging bluechip fund":     "Large & Mid Cap",
    "canara robeco emerging equities fund":   "Large & Mid Cap",
    "parag parikh flexi cap fund":            "Flexi Cap",
    "hdfc flexi cap fund":                    "Flexi Cap",
    "quant flexi cap fund":                   "Flexi Cap",
    "jm flexi cap fund":                      "Flexi Cap",
    "axis midcap fund":                       "Mid Cap",
    "kotak emerging equity fund":             "Mid Cap",
    "hdfc mid-cap opportunities fund":        "Mid Cap",
    "axis small cap fund":                    "Small Cap",
    "sbi small cap fund":                     "Small Cap",
    "nifty 50 index fund":                    "Index",
    "nifty next 50 index fund":               "Index",
}

# Peer funds by category (fallback set — top-performing funds for rankings demo)
_SEED_PEERS: dict[str, list[dict]] = {
    "Large Cap": [
        {"name": "Mirae Asset Large Cap Fund",    "scheme_code": "118989"},
        {"name": "ICICI Prudential Bluechip Fund","scheme_code": "130655"},
        {"name": "HDFC Top 100 Fund",             "scheme_code": "100267"},
        {"name": "SBI Bluechip Fund",             "scheme_code": "103204"},
        {"name": "Kotak Bluechip Fund",           "scheme_code": "103503"},
        {"name": "Nippon India Large Cap Fund",   "scheme_code": "102885"},
        {"name": "Axis Bluechip Fund",            "scheme_code": "120503"},
        {"name": "DSP Top 100 Equity Fund",       "scheme_code": "100232"},
    ],
    "Flexi Cap": [
        {"name": "Parag Parikh Flexi Cap Fund",   "scheme_code": "122639"},
        {"name": "HDFC Flexi Cap Fund",           "scheme_code": "100263"},
        {"name": "Quant Flexi Cap Fund",          "scheme_code": "120503"},
        {"name": "JM Flexi Cap Fund",             "scheme_code": "103413"},
    ],
    "Mid Cap": [
        {"name": "Kotak Emerging Equity Fund",       "scheme_code": "103060"},
        {"name": "HDFC Mid-Cap Opportunities Fund",  "scheme_code": "100432"},
        {"name": "Axis Midcap Fund",                 "scheme_code": "120843"},
    ],
    "Large & Mid Cap": [
        {"name": "Mirae Asset Emerging Bluechip Fund",   "scheme_code": "118778"},
        {"name": "Canara Robeco Emerging Equities Fund", "scheme_code": "102270"},
    ],
    "Small Cap": [
        {"name": "SBI Small Cap Fund",  "scheme_code": "109230"},
        {"name": "Axis Small Cap Fund", "scheme_code": "119598"},
    ],
    "Index": [
        {"name": "Nifty 50 Index Fund",      "scheme_code": "120478"},
        {"name": "Nifty Next 50 Index Fund", "scheme_code": "120479"},
    ],
}


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f)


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
# AMFI scheme lookup: name → (scheme_code, category)
# ---------------------------------------------------------------------------

def _fetch_amfi_all(cache: dict) -> tuple[dict[str, str], dict[str, str]]:
    """
    Download NAVAll.txt and parse into:
      name_lower → scheme_code
      name_lower → category

    Caches for 24 h.  Falls back to seed dicts on failure.
    """
    cached_codes = _cache_get(cache, "amfi_codes")
    cached_cats  = _cache_get(cache, "amfi_categories")
    if cached_codes is not None and cached_cats is not None:
        return cached_codes, cached_cats

    try:
        with urllib.request.urlopen(_AMFI_NAV_URL, timeout=10) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return _SEED_SCHEME_CODES.copy(), _SEED_CATEGORIES.copy()

    codes: dict[str, str] = {}
    categories: dict[str, str] = {}
    current_category = "Unknown"

    # NAVAll.txt format (semicolon-delimited):
    #   SchemeCode;ISIN1;ISIN2;SchemeName;NAV;Date
    # Category header lines contain no semicolons.
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if ";" not in line:
            current_category = line
            continue
        parts = line.split(";")
        if len(parts) < 4:
            continue
        code = parts[0].strip()
        name = parts[3].strip()
        if code.isdigit() and name:
            codes[name.lower()] = code
            categories[name.lower()] = current_category

    _cache_set(cache, "amfi_codes", codes)
    _cache_set(cache, "amfi_categories", categories)
    _save_json(_CACHE_FILE, cache)
    return codes, categories


_PLAN_SUFFIXES = re.compile(
    r"\s*[-–]\s*(direct plan|regular plan|direct|regular|growth|idcw|dividend"
    r"|payout|reinvestment|direct-growth|direct plan growth"
    r"|direct plan - growth|growth option.*)\s*$",
    re.IGNORECASE,
)

def _strip_plan_suffix(name: str) -> str:
    """Remove 'Direct Plan Growth' and similar trailing variants for matching."""
    return _PLAN_SUFFIXES.sub("", name).strip()


def _fuzzy_lookup(name: str, lookup: dict[str, str]) -> str | None:
    """
    Best-match fund name against a lowercase-keyed dict.
    Tries: exact → suffix-stripped exact → substring → word-overlap.
    """
    nl = name.lower().strip()

    # 1. Exact match
    if nl in lookup:
        return lookup[nl]

    # 2. Suffix-stripped exact match
    stripped = _strip_plan_suffix(nl)
    if stripped and stripped in lookup:
        return lookup[stripped]

    # 3. Substring match on both raw and stripped forms — longest key wins
    candidates: list[tuple[str, str]] = []
    for k, v in lookup.items():
        k_stripped = _strip_plan_suffix(k)
        # check both directions for raw and stripped
        if (k in nl or nl in k or
                (stripped and (k_stripped in stripped or stripped in k_stripped))):
            candidates.append((k, v))
    if candidates:
        return max(candidates, key=lambda x: len(x[0]))[1]

    # 4. Word-overlap fallback (use stripped form for both sides)
    words = set(stripped.split()) if stripped else set(nl.split())
    best_score, best_val = 0, None
    for k, v in lookup.items():
        k_words = set(_strip_plan_suffix(k).split())
        score = len(words & k_words)
        if score > best_score:
            best_score, best_val = score, v
    return best_val if best_score >= 2 else None


# ---------------------------------------------------------------------------
# NAV history fetch & cache
# ---------------------------------------------------------------------------

def _nav_history_cache_path(scheme_code: str) -> Path:
    return _NAV_HIST_DIR / f"{scheme_code}.json"


def _fetch_nav_history(
    scheme_code: str,
    from_date: str,
    to_date: str,
    debug: bool = False,
) -> list[dict]:
    """
    Fetch daily NAV history for one scheme.

    Source priority:
      1. On-disk cache  (.tmp/nav_history/{scheme_code}.json, 24hr TTL)
      2. mfapi.in       (JSON API: {"data": [{"date":"DD-MM-YYYY","nav":"87.00"}]})
      3. AMFI NAVAll.txt (current NAV only — single data point at today's date)

    Returns sorted list of {"date": "YYYY-MM-DD", "nav": float}
    filtered to [from_date, to_date].
    """
    cache_path = _nav_history_cache_path(scheme_code)
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text())
            if time.time() - cached.get("ts", 0) < _CACHE_TTL:
                records = cached.get("data", [])
                records = _filter_date_range(records, from_date, to_date)
                if debug:
                    print(f"    [cache hit] {len(records)} pts after date filter", flush=True)
                return records
        except Exception:
            pass

    # ── Source 1: mfapi.in ────────────────────────────────────────────────
    url = f"{_MFAPI_BASE_URL}/{scheme_code}"
    if debug:
        print(f"    [fetch] {url}", flush=True)
    records: list[dict] = []
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "curl/7.68.0", "Accept": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        # mfapi format: {"data": [{"date": "DD-MM-YYYY", "nav": "87.00"}, ...]}
        for entry in data.get("data", []):
            raw_date = entry.get("date", "")
            raw_nav  = entry.get("nav", "")
            norm_date = _normalise_date_mfapi(raw_date)
            if norm_date and _is_number(raw_nav):
                records.append({"date": norm_date, "nav": float(raw_nav)})
        records.sort(key=lambda x: x["date"])
    except Exception as exc:
        if debug:
            print(f"    [mfapi failed] {exc}", flush=True)

    # ── Source 2: AMFI NAVAll.txt (current NAV only, if mfapi failed) ─────
    if not records:
        if debug:
            print(f"    [fallback] fetching current NAV from NAVAll.txt", flush=True)
        current_nav = _fetch_current_nav_from_amfi(scheme_code)
        if current_nav:
            today = datetime.now().strftime("%Y-%m-%d")
            records = [{"date": today, "nav": current_nav}]

    # Cache the full history (unfiltered) so future calls with different date
    # ranges can reuse it without refetching.
    if records:
        _NAV_HIST_DIR.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps({"ts": time.time(), "data": records}))

    filtered = _filter_date_range(records, from_date, to_date)
    if debug:
        print(f"    [result] {len(records)} total pts → {len(filtered)} in range", flush=True)
    return filtered


def _filter_date_range(records: list[dict], from_date: str, to_date: str) -> list[dict]:
    """Return only records within [from_date, to_date] inclusive."""
    if not from_date and not to_date:
        return records
    return [r for r in records if
            (not from_date or r["date"] >= from_date) and
            (not to_date   or r["date"] <= to_date)]


def _normalise_date_mfapi(s: str) -> str:
    """Convert DD-MM-YYYY (mfapi format) to YYYY-MM-DD."""
    try:
        return datetime.strptime(s.strip(), "%d-%m-%Y").strftime("%Y-%m-%d")
    except ValueError:
        pass
    # Already YYYY-MM-DD?
    try:
        datetime.strptime(s.strip(), "%Y-%m-%d")
        return s.strip()
    except ValueError:
        return ""


def _fetch_current_nav_from_amfi(scheme_code: str) -> float | None:
    """
    Pull today's NAV for a single scheme from AMFI NAVAll.txt.
    Used as last-resort fallback when mfapi is unavailable.
    """
    # Re-use the already-cached AMFI codes to avoid a full re-download
    cache = _load_json(_CACHE_FILE)
    nav_map = _cache_get(cache, "amfi_current_navs")
    if nav_map is None:
        try:
            req = urllib.request.Request(
                _AMFI_NAV_URL, headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except Exception:
            return None
        nav_map: dict[str, float] = {}
        for line in raw.splitlines():
            if ";" not in line:
                continue
            parts = line.split(";")
            if len(parts) < 5:
                continue
            code = parts[0].strip()
            try:
                nav = float(parts[4].strip())
                if code.isdigit():
                    nav_map[code] = nav
            except ValueError:
                pass
        _cache_set(cache, "amfi_current_navs", nav_map)
        _save_json(_CACHE_FILE, cache)
    return nav_map.get(scheme_code)


def _is_number(s: str) -> bool:
    try:
        float(str(s).replace(",", ""))
        return True
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# NAV lookup helpers
# ---------------------------------------------------------------------------

def _nav_on_date(history: list[dict], target_date: str) -> float | None:
    """
    Return NAV on target_date, or the nearest earlier trading day.
    If no earlier record exists, fall forward to the nearest later record
    (handles funds where the first transaction post-dates the portfolio start).
    """
    if not history:
        return None
    # history is sorted ascending
    result = None
    for entry in history:
        if entry["date"] <= target_date:
            result = entry["nav"]
        else:
            # No exact or earlier match yet — take this forward entry as fallback
            if result is None:
                result = entry["nav"]
            break
    return result


def _weekly_downsample(history: list[dict]) -> list[dict]:
    """Keep roughly one data point per week (every 5th business day)."""
    if not history:
        return []
    result = [history[0]]
    last_dt = datetime.strptime(history[0]["date"], "%Y-%m-%d")
    for entry in history[1:]:
        dt = datetime.strptime(entry["date"], "%Y-%m-%d")
        if (dt - last_dt).days >= 7:
            result.append(entry)
            last_dt = dt
    # Always include last point
    if result[-1]["date"] != history[-1]["date"]:
        result.append(history[-1])
    return result


# ---------------------------------------------------------------------------
# Hypothetical calculator
# ---------------------------------------------------------------------------

def _compute_hypothetical(
    history: list[dict],
    start_date: str,
    end_date: str,
    amount: float,
) -> dict | None:
    nav_start = _nav_on_date(history, start_date)
    nav_end   = _nav_on_date(history, end_date)

    if nav_start is None or nav_end is None or nav_start == 0:
        return None

    units         = amount / nav_start
    current_value = round(units * nav_end, 2)
    return_pct    = round((current_value - amount) / amount * 100, 2)

    return {
        "invested":         round(amount, 2),
        "nav_on_start":     nav_start,
        "units_purchased":  round(units, 4),
        "nav_on_end":       nav_end,
        "current_value":    current_value,
        "return_percent":   return_pct,
        "start_date":       start_date,
        "end_date":         end_date,
    }


# ---------------------------------------------------------------------------
# Peer comparison
# ---------------------------------------------------------------------------

def _get_category(fund_name: str, amfi_cats: dict[str, str]) -> str:
    cat = _fuzzy_lookup(fund_name, amfi_cats)
    if cat:
        return cat
    return _fuzzy_lookup(fund_name, _SEED_CATEGORIES) or "Equity"


def _get_peers(category: str) -> list[dict]:
    """Return list of {name, scheme_code} for peers in the same category."""
    seed = _SEED_PEERS.get(category, [])
    if seed:
        return seed
    # Fallback: grab any seed category that partially matches
    for cat_key, peers in _SEED_PEERS.items():
        if cat_key.lower() in category.lower() or category.lower() in cat_key.lower():
            return peers
    return []


def _compute_peer_comparison(
    your_return: float,
    category: str,
    start_date: str,
    end_date: str,
    amount: float,
    amfi_codes: dict[str, str],
) -> dict:
    peers = _get_peers(category)
    peer_cache = _load_json(_PEER_CACHE)

    peer_returns: list[dict] = []
    for peer in peers:
        pname  = peer["name"]
        pcode  = peer.get("scheme_code", "")
        if not pcode:
            pcode = _fuzzy_lookup(pname, amfi_codes) or ""

        cache_key = f"{pcode}:{start_date}:{end_date}"
        cached_ret = _cache_get(peer_cache, cache_key)

        if cached_ret is not None:
            ret = cached_ret
        else:
            history = _fetch_nav_history(pcode, start_date, end_date) if pcode else []
            hyp = _compute_hypothetical(history, start_date, end_date, amount)
            ret = hyp["return_percent"] if hyp else None
            if ret is not None:
                _cache_set(peer_cache, cache_key, ret)

        if ret is not None:
            peer_returns.append({"name": pname, "return_percent": ret, "scheme_code": pcode})

    _save_json(_PEER_CACHE, peer_cache)

    # Sort descending by return
    peer_returns.sort(key=lambda x: x["return_percent"], reverse=True)
    total = len(peer_returns)

    # Rank the user's fund (1 = best)
    rank = 1
    for i, p in enumerate(peer_returns):
        if your_return >= p["return_percent"]:
            rank = i + 1
            break
    else:
        rank = total + 1

    total_in_cat = max(total, rank)
    percentile   = round((1 - (rank - 1) / total_in_cat) * 100) if total_in_cat > 0 else 50

    top_funds = peer_returns[:3]

    return {
        "category":           category,
        "your_return_percent": your_return,
        "your_rank":          rank,
        "total_in_category":  total_in_cat,
        "percentile":         percentile,
        "top_funds":          top_funds,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def _nav_history_from_transactions(fund: str, transactions: list[dict]) -> list[dict]:
    """
    Build a NAV history list from parsed transaction records for a single fund.
    Each purchase/redemption row already carries the NAV on that day.
    Returns sorted list of {"date": "YYYY-MM-DD", "nav": float}.
    """
    seen: dict[str, float] = {}
    for t in transactions:
        if t.get("fund") != fund:
            continue
        d   = t.get("date", "")
        nav = t.get("nav")
        if d and nav and _is_number(nav):
            seen[d] = float(nav)
    return [{"date": d, "nav": n} for d, n in sorted(seen.items())]


def fund_comparison(
    fund_names: list[str],
    scheme_codes: dict[str, str],
    date_range: list[str],
    hypothetical_amount: float = 10_000.0,
    transactions: list[dict] | None = None,
    debug: bool = False,
) -> dict:
    """
    Compare funds: NAV history, hypothetical returns, peer ranking.

    Args:
        fund_names:          List of fund display names.
        scheme_codes:        {fund_name: amfi_scheme_code}  (may be empty).
        date_range:          [start_date, end_date]  YYYY-MM-DD.
        hypothetical_amount: Amount to use for the hypothetical calculator.
        transactions:        Raw transaction list from parse_cams_pdf (used as
                             NAV history fallback when mfapi is unavailable).
        debug:               Print per-fund lookup diagnostics to stdout.

    Returns:
        Dict matching the fund_comparison contract in CLAUDE.md.
    """
    if not fund_names:
        return {"status": "error", "error": "No fund names provided."}

    start_date = date_range[0] if len(date_range) > 0 else (
        datetime.now() - timedelta(days=365)
    ).strftime("%Y-%m-%d")
    end_date = date_range[1] if len(date_range) > 1 else datetime.now().strftime("%Y-%m-%d")

    amfi_cache            = _load_json(_CACHE_FILE)
    amfi_codes, amfi_cats = _fetch_amfi_all(amfi_cache)

    nav_history_out: dict[str, list[dict]]  = {}
    hypothetical_out: dict[str, dict]       = {}
    peer_comparison_out: dict[str, dict]    = {}

    for fund in fund_names:
        # ── Resolve scheme code ───────────────────────────────────────────
        code = (
            scheme_codes.get(fund)
            or _fuzzy_lookup(fund, amfi_codes)
            or _fuzzy_lookup(fund, _SEED_SCHEME_CODES)
        )

        if debug:
            print(f"\n[{fund}]", flush=True)
            print(f"  scheme_code : {code or 'NOT FOUND'}", flush=True)

        # ── Fetch NAV history ─────────────────────────────────────────────
        history: list[dict] = []
        if code:
            history = _fetch_nav_history(code, start_date, end_date, debug=debug)

        # Fallback: reconstruct from transaction NAVs when live fetch fails
        if not history and transactions:
            history = _nav_history_from_transactions(fund, transactions)
            history = _filter_date_range(history, start_date, end_date)
            if debug and history:
                print(f"  [txn fallback] {len(history)} pts from transaction records", flush=True)

        if debug:
            print(f"  nav_points  : {len(history)}", flush=True)

        # NAV history (weekly downsampled)
        nav_history_out[fund] = _weekly_downsample(history)

        # Hypothetical
        hyp = _compute_hypothetical(history, start_date, end_date, hypothetical_amount)
        if hyp:
            hypothetical_out[fund] = hyp

        # Peer comparison
        your_return = hyp["return_percent"] if hyp else 0.0
        category    = _get_category(fund, amfi_cats)
        peer_comparison_out[fund] = _compute_peer_comparison(
            your_return, category, start_date, end_date,
            hypothetical_amount, amfi_codes
        )

    return {
        "nav_history":      nav_history_out,
        "hypothetical":     hypothetical_out,
        "peer_comparison":  peer_comparison_out,
        "status":           "success",
    }


# ---------------------------------------------------------------------------
# CLI runner
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Compare mutual fund NAV performance from parse_cams_pdf output."
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to the JSON file produced by parse_cams_pdf.py",
    )
    parser.add_argument(
        "--amount", type=float, default=10_000.0,
        help="Hypothetical investment amount (default: 10000)",
    )
    parser.add_argument("--pretty", action="store_true", help="Pretty-print output")
    parser.add_argument("--debug",  action="store_true",
                        help="Print per-fund scheme code + NAV fetch diagnostics")
    args = parser.parse_args()

    try:
        with open(args.input) as f:
            parsed = json.load(f)
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        sys.exit(1)

    if parsed.get("status") != "success":
        print(json.dumps({"status": "error", "error": "Input file has status != success"}))
        sys.exit(1)

    transactions = parsed.get("transactions", [])
    summary      = parsed.get("summary", {})

    fund_names = list({t["fund"] for t in transactions if t.get("fund")})
    date_range = summary.get("date_range", [])

    # Scheme codes: let fund_comparison resolve them (no pre-build needed).
    result = fund_comparison(
        fund_names,
        scheme_codes={},
        date_range=date_range,
        hypothetical_amount=args.amount,
        transactions=transactions,
        debug=args.debug,
    )

    if args.debug:
        print("\n--- JSON output follows ---", flush=True)

    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent, default=str))
    sys.exit(0 if result.get("status") == "success" else 1)


if __name__ == "__main__":
    _cli()
