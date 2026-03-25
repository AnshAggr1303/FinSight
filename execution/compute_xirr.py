"""
compute_xirr.py
---------------
Layer 3 executor: compute portfolio-level XIRR and fund-wise XIRR from the
parsed transaction data produced by parse_cams_pdf.py.

Contract (success):
{
  "xirr_percent": 11.2,
  "absolute_gain": 34500,
  "gain_percent": 19.2,
  "fund_wise_xirr": {"Axis Bluechip Fund": 9.8, "Mirae Asset Large Cap": 12.4},
  "fallback_used": false,
  "note": null
}

Contract (failure):
{
  "status": "error",
  "message": "..."
}

Run standalone:
  python execution/compute_xirr.py --input path/to/parsed_output.json [--pretty]
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime


# ---------------------------------------------------------------------------
# Cash-flow helpers
# ---------------------------------------------------------------------------

_OUTFLOW_TYPES = {"purchase", "switch_in", "dividend_reinvestment"}
_INFLOW_TYPES  = {"redemption", "switch_out"}


def _build_cashflows(
    transactions: list[dict],
    current_value: float | None,
    today: date,
) -> tuple[list[date], list[float]]:
    """
    Convert transaction list into parallel (dates, amounts) cash-flow vectors.

    Purchases  → negative amounts (money leaves the investor's pocket)
    Redemptions → positive amounts (money returns to the investor)
    Terminal    → current portfolio value as a positive cash flow at today
    """
    dates: list[date]   = []
    amounts: list[float] = []

    for t in transactions:
        try:
            d = date.fromisoformat(t["date"])
        except (KeyError, ValueError):
            continue

        amt = abs(float(t.get("amount") or 0))
        if amt == 0:
            continue

        if t.get("type") in _OUTFLOW_TYPES:
            dates.append(d)
            amounts.append(-amt)
        elif t.get("type") in _INFLOW_TYPES:
            dates.append(d)
            amounts.append(amt)

    if current_value and current_value > 0:
        dates.append(today)
        amounts.append(current_value)

    return dates, amounts


def _xirr_safe(dates: list[date], amounts: list[float]) -> tuple[float | None, bool, str | None]:
    """
    Attempt XIRR via pyxirr.  Returns (rate, fallback_used, note).

    Falls back to simple CAGR when:
    - pyxirr is not installed
    - fewer than 2 distinct dates
    - XIRR fails to converge (e.g. < 6 months of history)
    - result is outside a plausible range (-99% … +500%)
    """
    try:
        from pyxirr import xirr  # type: ignore

        # pyxirr accepts date objects or datetimes
        rate = xirr(dates, amounts)

        if rate is None:
            raise ValueError("pyxirr returned None")
        if not (-0.99 <= rate <= 5.0):
            raise ValueError(f"XIRR out of plausible range: {rate:.4f}")

        return rate, False, None

    except Exception as xirr_err:
        # ------------------------------------------------------------------
        # CAGR fallback
        # ------------------------------------------------------------------
        note = f"XIRR could not converge ({xirr_err}); using simple CAGR instead."
        try:
            invested = sum(abs(a) for a in amounts if a < 0)
            terminal = amounts[-1] if amounts else 0
            if invested <= 0 or terminal <= 0 or len(dates) < 2:
                return None, True, note + " CAGR also failed (insufficient data)."

            years = (dates[-1] - dates[0]).days / 365.25
            if years <= 0:
                return None, True, note + " CAGR also failed (zero time span)."

            cagr = (terminal / invested) ** (1.0 / years) - 1.0
            return cagr, True, note

        except Exception as cagr_err:
            return None, True, f"{note} CAGR fallback also failed: {cagr_err}"


# ---------------------------------------------------------------------------
# Per-fund current value estimation
# ---------------------------------------------------------------------------

def _estimate_fund_values(transactions: list[dict]) -> dict[str, float]:
    """
    Estimate per-fund current value as: remaining_units × last_nav.

    We track cumulative units for each fund by processing transactions in
    chronological order. The last seen NAV is used as the current price proxy.
    """
    fund_units: dict[str, float] = defaultdict(float)
    fund_last_nav: dict[str, float] = {}

    for t in sorted(transactions, key=lambda x: x.get("date", "")):
        fund = t.get("fund")
        if not fund:
            continue

        units = abs(float(t.get("units") or 0))
        nav   = float(t.get("nav") or 0)

        if t.get("type") in _OUTFLOW_TYPES:
            fund_units[fund] += units
        elif t.get("type") in _INFLOW_TYPES:
            fund_units[fund] -= units

        if nav > 0:
            fund_last_nav[fund] = nav

    return {
        fund: max(0.0, fund_units[fund]) * fund_last_nav.get(fund, 0.0)
        for fund in fund_units
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def compute_xirr(transactions: list[dict], summary: dict) -> dict:
    """
    Compute portfolio-level and fund-wise XIRR.

    Args:
        transactions: List of transaction dicts from parse_cams_pdf output.
        summary:      Summary dict from parse_cams_pdf output.

    Returns:
        Dict matching the compute_xirr contract defined in CLAUDE.md.
    """
    if not transactions:
        return {"status": "error", "message": "No transactions provided."}

    today = date.today()

    # ------------------------------------------------------------------
    # Portfolio-level XIRR
    # ------------------------------------------------------------------
    current_value = summary.get("current_value")
    total_invested = float(summary.get("total_invested") or 0)

    # Estimate current_value from units×nav if not stated in summary
    if not current_value:
        fund_values = _estimate_fund_values(transactions)
        current_value = sum(fund_values.values()) or None

    dates, amounts = _build_cashflows(transactions, current_value, today)

    if len(dates) < 2:
        return {"status": "error", "message": "Not enough transactions to compute XIRR (need at least 2)."}

    rate, fallback_used, note = _xirr_safe(dates, amounts)

    if rate is None:
        return {
            "status": "error",
            "message": note or "Both XIRR and CAGR computation failed.",
        }

    absolute_gain = round((current_value or 0) - total_invested, 2)
    gain_percent  = round((absolute_gain / total_invested * 100), 2) if total_invested else 0.0

    # ------------------------------------------------------------------
    # Fund-wise XIRR
    # ------------------------------------------------------------------
    # Group transactions by fund
    fund_txns: dict[str, list[dict]] = defaultdict(list)
    for t in transactions:
        fund = t.get("fund")
        if fund:
            fund_txns[fund].append(t)

    # Estimate per-fund current value (use breakdown only if total matches)
    fund_values = _estimate_fund_values(transactions)
    total_estimated = sum(fund_values.values())

    # Scale estimated values to match stated current_value (if available)
    scale = 1.0
    if current_value and total_estimated > 0:
        scale = current_value / total_estimated

    fund_wise_xirr: dict[str, float | None] = {}
    for fund, txns in fund_txns.items():
        fv = fund_values.get(fund, 0) * scale
        fdates, famounts = _build_cashflows(txns, fv if fv > 0 else None, today)
        if len(fdates) < 2:
            fund_wise_xirr[fund] = None
            continue
        frate, _, _ = _xirr_safe(fdates, famounts)
        fund_wise_xirr[fund] = round(frate * 100, 2) if frate is not None else None

    return {
        "xirr_percent":   round(rate * 100, 2),
        "absolute_gain":  absolute_gain,
        "gain_percent":   gain_percent,
        "fund_wise_xirr": fund_wise_xirr,
        "fallback_used":  fallback_used,
        "note":           note,
    }


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Compute XIRR from parse_cams_pdf JSON output."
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

    result = compute_xirr(parsed["transactions"], parsed["summary"])
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))
    sys.exit(0 if "status" not in result or result.get("status") == "success" else 1)


if __name__ == "__main__":
    _cli()
