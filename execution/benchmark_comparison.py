"""
benchmark_comparison.py
-----------------------
Layer 3 executor: compare portfolio XIRR against the Nifty 50 benchmark by
mirroring the user's investment timeline in the index.

Method:
  1. Download Nifty 50 (^NSEI) daily close prices via yfinance.
  2. For every purchase transaction in the portfolio, look up the Nifty
     closing price on that date (forward-fill up to 5 days for holidays).
  3. Build "mirror cash flows" — same rupee amounts, same dates, but invested
     in Nifty instead of the fund.
  4. Compute XIRR on the mirror cash flows using today's Nifty level as the
     terminal value.
  5. Also report category-average returns from a seed database.

Contract (success):
{
  "nifty_xirr_percent": 13.4,
  "portfolio_xirr_percent": 11.2,
  "alpha_percent": -2.2,
  "nifty_start_value": 17452.2,
  "nifty_current_value": 22530.7,
  "nifty_gain_percent": 29.1,
  "category_avg_return": 10.8,
  "date_range": ["2022-01-01", "2025-03-15"],
  "fallback_used": false,
  "note": null
}

Contract (failure):
{
  "status": "error",
  "message": "..."
}

Run standalone:
  python execution/benchmark_comparison.py \\
    --input path/to/parsed_output.json \\
    --xirr-result path/to/xirr_result.json [--pretty]
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, timedelta


# ---------------------------------------------------------------------------
# Category-average 3-year CAGR seed (approximate, sourced from AMFI data)
# Used when live category data is unavailable.
# ---------------------------------------------------------------------------

_CATEGORY_AVG_RETURN: dict[str, float] = {
    "large_cap":   12.5,
    "mid_cap":     18.2,
    "small_cap":   22.1,
    "flexi_cap":   14.8,
    "elss":        14.0,
    "hybrid":      11.5,
    "index":       13.2,   # ~Nifty 3yr CAGR
    "unknown":     13.0,
}


def _infer_category(fund_name: str) -> str:
    name_lower = fund_name.lower()
    if any(x in name_lower for x in ["index", "nifty", "sensex", "bse", "etf"]):
        return "index"
    if any(x in name_lower for x in ["small cap", "smallcap"]):
        return "small_cap"
    if any(x in name_lower for x in ["mid cap", "midcap"]):
        return "mid_cap"
    if any(x in name_lower for x in ["flexi", "flexicap", "multicap", "multi cap"]):
        return "flexi_cap"
    if any(x in name_lower for x in ["elss", "tax saver", "tax saving", "long term equity"]):
        return "elss"
    if any(x in name_lower for x in ["balanced", "hybrid", "equity savings"]):
        return "hybrid"
    return "large_cap"   # default assumption for large-cap active funds


def _portfolio_category(transactions: list[dict]) -> str:
    """Return the plurality category across all funds (by transaction count)."""
    counts: dict[str, int] = defaultdict(int)
    for t in transactions:
        fund = t.get("fund", "")
        cat = _infer_category(fund)
        counts[cat] += 1
    return max(counts, key=lambda k: counts[k]) if counts else "unknown"


# ---------------------------------------------------------------------------
# Nifty price helpers
# ---------------------------------------------------------------------------

def _download_nifty(start_date: str, end_date: str) -> dict[str, float]:
    """
    Download Nifty 50 daily close prices between start_date and end_date.

    Tries tickers in order until one returns a non-empty DataFrame:
      1. ^NSEI         — Nifty 50 index (canonical; works with yfinance >= 0.2.54)
      2. NIFTYBEES.NS  — Nifty 50 BeES ETF (proxy; price ~1/100 of index level)
      3. 0P0001TIXB.BO — Nifty 50 index on BSE (alternate feed)

    yfinance >= 0.2.54 returns a MultiIndex column DataFrame when downloading a
    single ticker: columns are (Price, Ticker) tuples.  We normalise this to a
    flat {date_str: close_float} dict regardless of yfinance version.

    Returns {date_str: close_price}.  Raises ValueError if all tickers fail.
    """
    import yfinance as yf   # type: ignore
    import pandas as pd

    TICKERS = ["^NSEI", "NIFTYBEES.NS", "0P0001TIXB.BO"]

    # Add a small buffer so end_date itself is included
    end_dt = date.fromisoformat(end_date) + timedelta(days=5)

    last_error: str = ""
    for ticker in TICKERS:
        try:
            df = yf.download(
                ticker,
                start=start_date,
                end=end_dt.isoformat(),
                auto_adjust=True,
                progress=False,
            )
        except Exception as exc:
            last_error = f"{ticker}: download raised {exc}"
            continue

        if df is None or df.empty:
            last_error = f"{ticker}: empty DataFrame"
            continue

        # ── Normalise multi-level columns (yfinance >= 0.2.54) ──────────────
        # df["Close"] is a DataFrame with the ticker as column, not a Series.
        close_col = df["Close"]
        if isinstance(close_col, pd.DataFrame):
            # Take the first (and only) column — the ticker's close prices
            close_series = close_col.iloc[:, 0]
        else:
            # Older yfinance: df["Close"] is already a Series
            close_series = close_col

        prices: dict[str, float] = {}
        for idx, val in close_series.items():
            day_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            try:
                fval = float(val)
                if fval > 0:
                    prices[day_str] = fval
            except (TypeError, ValueError):
                continue

        if prices:
            return prices

        last_error = f"{ticker}: no valid price rows after parsing"

    raise ValueError(
        f"All Nifty tickers failed to return price data. Last error: {last_error}"
    )


def _price_on_date(
    prices: dict[str, float],
    target_date: str,
    max_forward: int = 5,
    max_back: int = 5,
) -> float | None:
    """
    Return Nifty closing price for `target_date`.

    Search order:
      1. Exact date match.
      2. Forward-fill up to `max_forward` calendar days (e.g. weekend after a Friday close).
      3. Back-fill up to `max_back` calendar days (e.g. today before market opens, or
         the most-recent close when called with today's date at end-of-day).
    """
    target = date.fromisoformat(target_date)
    # Forward scan (covers holidays / weekends where next trading day is ahead)
    for offset in range(max_forward + 1):
        day_str = (target + timedelta(days=offset)).isoformat()
        if day_str in prices:
            return prices[day_str]
    # Backward scan (covers today before NSE opens, or data ending yesterday)
    for offset in range(1, max_back + 1):
        day_str = (target - timedelta(days=offset)).isoformat()
        if day_str in prices:
            return prices[day_str]
    return None


# ---------------------------------------------------------------------------
# XIRR helper (mirrors compute_xirr._xirr_safe without importing it)
# ---------------------------------------------------------------------------

def _xirr_safe(dates: list[date], amounts: list[float]) -> tuple[float | None, bool, str | None]:
    try:
        from pyxirr import xirr  # type: ignore
        rate = xirr(dates, amounts)
        if rate is None:
            raise ValueError("pyxirr returned None")
        if not (-0.99 <= rate <= 5.0):
            raise ValueError(f"XIRR out of plausible range: {rate:.4f}")
        return rate, False, None
    except Exception as xirr_err:
        note = f"XIRR could not converge ({xirr_err}); using simple CAGR."
        try:
            invested = sum(abs(a) for a in amounts if a < 0)
            terminal = amounts[-1] if amounts else 0
            if invested <= 0 or terminal <= 0 or len(dates) < 2:
                return None, True, note + " CAGR also failed."
            years = (dates[-1] - dates[0]).days / 365.25
            if years <= 0:
                return None, True, note + " Zero time span."
            cagr = (terminal / invested) ** (1.0 / years) - 1.0
            return cagr, True, note
        except Exception as cagr_err:
            return None, True, f"{note} CAGR also failed: {cagr_err}"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def benchmark_comparison(
    transactions: list[dict],
    summary: dict,
    portfolio_xirr_percent: float | None = None,
) -> dict:
    """
    Compare portfolio performance against Nifty 50.

    Args:
        transactions:           Transaction list from parse_cams_pdf.
        summary:                Summary dict from parse_cams_pdf.
        portfolio_xirr_percent: Pre-computed portfolio XIRR (passed from orchestrator).
                                If None, alpha is omitted from the result.

    Returns:
        Dict matching the benchmark_comparison contract.
    """
    if not transactions:
        return {"status": "error", "message": "No transactions provided."}

    date_range = summary.get("date_range", [])
    if not date_range or len(date_range) < 2:
        return {"status": "error", "message": "summary.date_range is missing or incomplete."}

    start_date, end_date = date_range[0], date_range[1]
    today = date.today()

    # ── Download Nifty prices ─────────────────────────────────────────────
    try:
        nifty_prices = _download_nifty(start_date, today.isoformat())
    except Exception as exc:
        # Graceful fallback: cannot compute Nifty XIRR without prices
        category = _portfolio_category(transactions)
        cat_avg = _CATEGORY_AVG_RETURN.get(category, _CATEGORY_AVG_RETURN["unknown"])
        return {
            "nifty_xirr_percent":      None,
            "portfolio_xirr_percent":  portfolio_xirr_percent,
            "alpha_percent":           None,
            "nifty_start_value":       None,
            "nifty_current_value":     None,
            "nifty_gain_percent":      None,
            "category_avg_return":     cat_avg,
            "date_range":              date_range,
            "fallback_used":           True,
            "note":                    f"yfinance fetch failed ({exc}); Nifty XIRR unavailable.",
        }

    # ── Build mirror cash flows (purchases only) ──────────────────────────
    # Benchmark question: "If you had invested each purchase amount in Nifty
    # on the same date, how would it have performed?"
    # Redemptions are excluded — they represent the actual fund's exit decisions,
    # which don't map cleanly to a Nifty mirror sell.
    _PURCHASE_TYPES = {"purchase", "switch_in", "dividend_reinvestment"}

    mirror_dates:   list[date]  = []
    mirror_amounts: list[float] = []
    nifty_units = 0.0

    for t in sorted(transactions, key=lambda x: x.get("date", "")):
        if t.get("type") not in _PURCHASE_TYPES:
            continue
        amt = abs(float(t.get("amount") or 0))
        if amt == 0:
            continue
        price = _price_on_date(nifty_prices, t.get("date", ""))
        if price is None:
            continue
        txn_date = date.fromisoformat(t["date"])
        mirror_dates.append(txn_date)
        mirror_amounts.append(-amt)          # outflow (money leaves investor)
        nifty_units += amt / price

    if not mirror_dates:
        return {"status": "error", "message": "No purchase transactions could be mapped to Nifty prices."}

    # Terminal value: remaining Nifty units × today's index level
    today_nifty = _price_on_date(nifty_prices, today.isoformat(), max_forward=5, max_back=5)
    if today_nifty is None and nifty_prices:
        # Last-resort: most recent price by date key
        today_nifty = nifty_prices[sorted(nifty_prices.keys())[-1]]

    if today_nifty is None or nifty_units <= 0:
        return {"status": "error", "message": "Could not determine Nifty terminal value."}

    mirror_terminal = nifty_units * today_nifty
    mirror_dates.append(today)
    mirror_amounts.append(mirror_terminal)

    # ── Compute Nifty XIRR ────────────────────────────────────────────────
    nifty_rate, fallback_used, note = _xirr_safe(mirror_dates, mirror_amounts)

    nifty_xirr_pct = round(nifty_rate * 100, 2) if nifty_rate is not None else None

    # ── Nifty point-to-point gain (start → today) ─────────────────────────
    nifty_start = _price_on_date(nifty_prices, start_date)
    nifty_gain_pct = None
    if nifty_start and today_nifty:
        nifty_gain_pct = round((today_nifty - nifty_start) / nifty_start * 100, 2)

    # ── Alpha ──────────────────────────────────────────────────────────────
    alpha = None
    if portfolio_xirr_percent is not None and nifty_xirr_pct is not None:
        alpha = round(portfolio_xirr_percent - nifty_xirr_pct, 2)

    # ── Category average ──────────────────────────────────────────────────
    category = _portfolio_category(transactions)
    cat_avg = _CATEGORY_AVG_RETURN.get(category, _CATEGORY_AVG_RETURN["unknown"])

    return {
        "nifty_xirr_percent":     nifty_xirr_pct,
        "portfolio_xirr_percent": portfolio_xirr_percent,
        "alpha_percent":          alpha,
        "nifty_start_value":      round(nifty_start, 2) if nifty_start else None,
        "nifty_current_value":    round(today_nifty, 2),
        "nifty_gain_percent":     nifty_gain_pct,
        "category_avg_return":    cat_avg,
        "date_range":             date_range,
        "fallback_used":          fallback_used,
        "note":                   note,
    }


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Compare portfolio XIRR vs Nifty 50 benchmark."
    )
    parser.add_argument(
        "--input", required=True,
        help="Path to JSON file produced by parse_cams_pdf.py",
    )
    parser.add_argument(
        "--xirr-result",
        help="Path to JSON file produced by compute_xirr.py (optional, for alpha calculation)",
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

    portfolio_xirr = None
    if args.xirr_result:
        try:
            with open(args.xirr_result) as f:
                xirr_data = json.load(f)
            portfolio_xirr = xirr_data.get("xirr_percent")
        except Exception:
            pass

    result = benchmark_comparison(
        parsed["transactions"],
        parsed["summary"],
        portfolio_xirr_percent=portfolio_xirr,
    )
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))
    sys.exit(0 if "status" not in result else 1)


if __name__ == "__main__":
    _cli()
