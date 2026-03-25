"""
compute_expense_drag.py
-----------------------
Layer 3 executor: compute the expense ratio drag of the user's mutual fund
portfolio versus a low-cost index fund baseline (0.10% TER).

Data source:
  - Seed TER database for ~30 common Indian MFs (direct/regular plans)
  - AMFI NAVAll.txt scheme lookup (shared cache from detect_overlap.py)

Contract (success):
{
  "weighted_avg_expense_ratio": 1.18,
  "annual_drag_rupees": 2130,
  "5yr_drag_rupees": 14200,
  "fund_wise_expense_ratio": {"Axis Bluechip Fund": 1.65, "Parag Parikh Flexi Cap Fund": 1.33},
  "comparison": {"index_fund_avg": 0.1, "your_premium": 1.08}
}

Contract (failure):
{
  "status": "error",
  "message": "..."
}

Run standalone:
  python execution/compute_expense_drag.py --input path/to/parsed_output.json [--pretty]
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths & cache (shared with detect_overlap.py)
# ---------------------------------------------------------------------------

_REPO_ROOT  = Path(__file__).resolve().parent.parent
_CACHE_DIR  = _REPO_ROOT / ".tmp"
_CACHE_FILE = _CACHE_DIR / "amfi_cache.json"
_CACHE_TTL  = 86_400   # 24 hours

_INDEX_BASELINE_TER = 0.10   # % — representative Nifty 50 index fund TER


# ---------------------------------------------------------------------------
# Seed TER database (Total Expense Ratio in %, Regular plan)
#
# Values are approximate and sourced from publicly-disclosed AMFI TER sheets.
# Update when SEBI resets TER slabs or a fund changes its plan structure.
# Direct plan TERs are typically 0.5–0.8 percentage points lower.
# ---------------------------------------------------------------------------

_SEED_TER: dict[str, float] = {
    # ── Large-cap active funds ─────────────────────────────────────────────
    "Axis Bluechip Fund":                  1.65,
    "Mirae Asset Large Cap Fund":          1.56,
    "HDFC Top 100 Fund":                   1.82,
    "SBI Bluechip Fund":                   1.79,
    "ICICI Prudential Bluechip Fund":      1.72,
    "Kotak Bluechip Fund":                 1.67,
    "Nippon India Large Cap Fund":         1.68,
    "DSP Top 100 Equity Fund":             1.79,

    # ── Flexi / Multi-cap funds ────────────────────────────────────────────
    "Parag Parikh Flexi Cap Fund":         1.33,
    "HDFC Flexi Cap Fund":                 1.77,
    "Kotak Flexicap Fund":                 1.62,
    "UTI Flexi Cap Fund":                  1.74,
    "SBI Flexicap Fund":                   1.80,

    # ── Large & Mid-cap funds ──────────────────────────────────────────────
    "Mirae Asset Emerging Bluechip Fund":  1.65,
    "Canara Robeco Emerging Equities Fund": 1.73,
    "HDFC Large and Mid Cap Fund":         1.80,

    # ── Mid-cap funds ──────────────────────────────────────────────────────
    "Axis Midcap Fund":                    1.74,
    "Kotak Emerging Equity Fund":          1.64,
    "HDFC Mid-Cap Opportunities Fund":     1.69,
    "Nippon India Growth Fund":            1.76,
    "DSP Midcap Fund":                     1.81,
    "SBI Magnum Midcap Fund":              1.88,

    # ── Small-cap funds ────────────────────────────────────────────────────
    "Axis Small Cap Fund":                 1.81,
    "SBI Small Cap Fund":                  1.85,
    "Nippon India Small Cap Fund":         1.82,
    "HDFC Small Cap Fund":                 1.85,
    "Kotak Small Cap Fund":                1.83,

    # ── Index / passive funds ──────────────────────────────────────────────
    "Nifty 50 Index Fund":                 0.10,
    "Nifty Next 50 Index Fund":            0.25,
    "Nifty 500 Index Fund":                0.18,
    "HDFC Index Fund Nifty 50 Plan":       0.10,
    "UTI Nifty 50 Index Fund":             0.18,
    "SBI Nifty Index Fund":                0.18,
    "ICICI Prudential Nifty 50 Index Fund": 0.17,

    # ── ELSS (tax-saving) funds ────────────────────────────────────────────
    "Axis Long Term Equity Fund":          1.68,
    "Mirae Asset Tax Saver Fund":          1.65,
    "Canara Robeco Equity Tax Saver Fund": 1.71,
    "SBI Long Term Equity Fund":           1.84,
    "HDFC Taxsaver Fund":                  1.82,
    "DSP Tax Saver Fund":                  1.79,

    # ── Hybrid / Balanced funds ────────────────────────────────────────────
    "HDFC Balanced Advantage Fund":        1.73,
    "ICICI Prudential Balanced Advantage Fund": 1.69,
    "Kotak Balanced Advantage Fund":       1.64,
    "SBI Equity Hybrid Fund":              1.68,
    "Mirae Asset Hybrid Equity Fund":      1.64,
}

# Normalise seed keys to lowercase for fuzzy matching
_SEED_LOWER: dict[str, float] = {k.lower(): v for k, v in _SEED_TER.items()}

# Default TER assumptions when a fund is not in the seed database
_DEFAULT_TER_BY_CATEGORY: dict[str, float] = {
    "index": 0.15,
    "large_cap": 1.70,
    "mid_cap": 1.75,
    "small_cap": 1.85,
    "flexi_cap": 1.70,
    "elss": 1.75,
    "hybrid": 1.65,
    "unknown": 1.75,   # conservative default for unlisted active funds
}


# ---------------------------------------------------------------------------
# Cache helpers (mirrors detect_overlap.py — do not duplicate the file)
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
# Fund name → TER lookup
# ---------------------------------------------------------------------------

def _fuzzy_ter(fund_name: str) -> float | None:
    """
    Try to find a TER for `fund_name` from the seed database.
    Tries: exact → substring → word-overlap (≥2 shared words).
    Returns None if no match found.
    """
    name_lower = fund_name.lower().strip()

    if name_lower in _SEED_LOWER:
        return _SEED_LOWER[name_lower]

    # Substring match
    candidates = [(k, v) for k, v in _SEED_LOWER.items() if k in name_lower or name_lower in k]
    if candidates:
        best_key, best_val = max(candidates, key=lambda x: len(x[0]))
        return best_val

    # Word-overlap fallback
    name_words = set(name_lower.split())
    best_score, best_val = 0, None
    for k, v in _SEED_LOWER.items():
        score = len(name_words & set(k.split()))
        if score > best_score:
            best_score, best_val = score, v
    return best_val if best_score >= 2 else None


def _infer_category_ter(fund_name: str) -> float:
    """
    Infer a default TER from keywords in the fund name when no seed match exists.
    """
    name_lower = fund_name.lower()
    if any(x in name_lower for x in ["index", "nifty", "sensex", "bse", "etf"]):
        return _DEFAULT_TER_BY_CATEGORY["index"]
    if any(x in name_lower for x in ["small cap", "smallcap"]):
        return _DEFAULT_TER_BY_CATEGORY["small_cap"]
    if any(x in name_lower for x in ["mid cap", "midcap"]):
        return _DEFAULT_TER_BY_CATEGORY["mid_cap"]
    if any(x in name_lower for x in ["flexi", "flexicap", "multicap", "multi cap"]):
        return _DEFAULT_TER_BY_CATEGORY["flexi_cap"]
    if any(x in name_lower for x in ["elss", "tax saver", "tax saving", "long term equity"]):
        return _DEFAULT_TER_BY_CATEGORY["elss"]
    if any(x in name_lower for x in ["balanced", "hybrid", "equity savings"]):
        return _DEFAULT_TER_BY_CATEGORY["hybrid"]
    return _DEFAULT_TER_BY_CATEGORY["unknown"]


def _get_ter(fund_name: str, cache: dict) -> float:
    """
    Return TER (%) for `fund_name`. Checks cache first, then seed DB, then infers from name.
    """
    cache_key = f"ter:{fund_name.lower()}"
    cached = _cache_get(cache, cache_key)
    if cached is not None:
        return cached

    ter = _fuzzy_ter(fund_name)
    if ter is None:
        ter = _infer_category_ter(fund_name)

    _cache_set(cache, cache_key, ter)
    return ter


# ---------------------------------------------------------------------------
# Portfolio value allocation helper
# ---------------------------------------------------------------------------

def _fund_allocation(transactions: list[dict], current_value: float) -> dict[str, float]:
    """
    Estimate each fund's share of total portfolio value based on remaining
    units × last NAV, then scale to match the stated current_value.

    Returns {fund_name: rupee_value}.
    """
    fund_units: dict[str, float] = defaultdict(float)
    fund_last_nav: dict[str, float] = {}

    _OUTFLOW = {"purchase", "switch_in", "dividend_reinvestment"}
    _INFLOW  = {"redemption", "switch_out"}

    for t in sorted(transactions, key=lambda x: x.get("date", "")):
        fund = t.get("fund")
        if not fund:
            continue
        units = abs(float(t.get("units") or 0))
        nav   = float(t.get("nav")   or 0)

        if t.get("type") in _OUTFLOW:
            fund_units[fund] += units
        elif t.get("type") in _INFLOW:
            fund_units[fund] -= units

        if nav > 0:
            fund_last_nav[fund] = nav

    raw_values = {
        fund: max(0.0, units) * fund_last_nav.get(fund, 0.0)
        for fund, units in fund_units.items()
    }
    total_raw = sum(raw_values.values())

    if total_raw <= 0:
        # Fallback: equal-weight allocation
        n = len(raw_values) or 1
        return {f: current_value / n for f in raw_values}

    scale = current_value / total_raw
    return {f: v * scale for f, v in raw_values.items()}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def compute_expense_drag(transactions: list[dict], summary: dict) -> dict:
    """
    Compute expense ratio drag versus the 0.10% index fund baseline.

    Args:
        transactions: List of transaction dicts from parse_cams_pdf output.
        summary:      Summary dict from parse_cams_pdf output.

    Returns:
        Dict matching the compute_expense_drag contract defined in CLAUDE.md.
    """
    if not transactions:
        return {"status": "error", "message": "No transactions provided."}

    current_value = float(summary.get("current_value") or 0)
    if current_value <= 0:
        # Estimate from units × last NAV
        fund_units: dict[str, float] = defaultdict(float)
        fund_last_nav: dict[str, float] = {}
        _OUTFLOW = {"purchase", "switch_in", "dividend_reinvestment"}
        for t in sorted(transactions, key=lambda x: x.get("date", "")):
            fund = t.get("fund")
            if not fund:
                continue
            units = abs(float(t.get("units") or 0))
            nav   = float(t.get("nav") or 0)
            if t.get("type") in _OUTFLOW:
                fund_units[fund] += units
            if nav > 0:
                fund_last_nav[fund] = nav
        current_value = sum(
            max(0.0, u) * fund_last_nav.get(f, 0.0)
            for f, u in fund_units.items()
        )

    if current_value <= 0:
        return {"status": "error", "message": "Could not determine portfolio current value."}

    cache = _load_cache()

    # Per-fund allocation (rupees)
    allocation = _fund_allocation(transactions, current_value)

    # Per-fund TER lookup
    fund_wise_ter: dict[str, float] = {}
    for fund in allocation:
        fund_wise_ter[fund] = _get_ter(fund, cache)

    _save_cache(cache)

    # Weighted average TER (weighted by portfolio value share)
    total_value = sum(allocation.values())
    weighted_ter = (
        sum(allocation[f] * fund_wise_ter[f] for f in allocation) / total_value
        if total_value > 0 else 0.0
    )
    weighted_ter = round(weighted_ter, 3)

    premium_over_index = round(weighted_ter - _INDEX_BASELINE_TER, 3)

    # Drag in rupees:
    #   annual_drag ≈ current_value × (weighted_ter - index_baseline) / 100
    #   5yr_drag uses FV of a growing portfolio: simplified as 5 × annual_drag
    #   (conservative — ignores compounding of drag, which would make it larger)
    annual_drag = round(current_value * premium_over_index / 100, 0)
    five_yr_drag = round(annual_drag * 5 * 1.10, 0)   # rough 10% growth assumption

    return {
        "weighted_avg_expense_ratio": weighted_ter,
        "annual_drag_rupees":         int(annual_drag),
        "5yr_drag_rupees":            int(five_yr_drag),
        "fund_wise_expense_ratio":    {f: round(fund_wise_ter[f], 2) for f in fund_wise_ter},
        "comparison": {
            "index_fund_avg": _INDEX_BASELINE_TER,
            "your_premium":   premium_over_index,
        },
    }


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Compute expense ratio drag from parse_cams_pdf JSON output."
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

    result = compute_expense_drag(parsed["transactions"], parsed["summary"])
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))
    sys.exit(0 if "status" not in result else 1)


if __name__ == "__main__":
    _cli()
