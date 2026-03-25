# Directive: benchmark_comparison

## Goal
Compare the user's portfolio XIRR against the Nifty 50 benchmark by mirroring their exact
investment timeline in the index. Also report category-average returns and compute alpha
(portfolio XIRR − Nifty XIRR).

## Script
`execution/benchmark_comparison.py`

## Inputs
- `transactions`: list from `parse_cams_pdf.py`
- `summary`: dict from `parse_cams_pdf.py` (must include `date_range`)
- `portfolio_xirr_percent` (optional float): pre-computed from `compute_xirr.py`; passed
  by the orchestrator so this script does not re-derive it

In CLI mode: `--input` for the parsed JSON and `--xirr-result` for the XIRR JSON.

## Expected Output
```json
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
```

On failure:
```json
{"status": "error", "message": "...reason..."}
```

## Mirror Portfolio Method
For each **purchase** transaction in the user's portfolio:
1. Look up the Nifty 50 closing price on the transaction date.
   If the market was closed (weekend/holiday), forward-fill up to 5 calendar days,
   then back-fill up to 5 calendar days (handles today before market opens, and
   portfolios where the statement end-date is after the last available close).
2. Compute equivalent Nifty units purchased: `rupees_invested / nifty_price_on_date`.
3. Accumulate total Nifty units from purchases only — redemptions are excluded.
   Redemptions represent the actual fund's exit decisions and don't map cleanly to
   a mirror sell; including them yields negative unit counts on redemption-heavy
   statements and breaks XIRR convergence.
4. Terminal value = `total_nifty_units × today_nifty_close`.
5. XIRR of the mirror cash flows = Nifty XIRR.
6. Alpha = `portfolio_xirr − nifty_xirr`.

This method answers: "If I had invested the same purchase amounts on the same dates
in Nifty instead of these funds, what would my XIRR have been?" — a fair comparison.

## Data Source
- **Nifty prices**: `yfinance >= 0.2.54` required. Tickers tried in order:
  1. `^NSEI` — Nifty 50 index feed (canonical; confirmed working as of 2026-03-24)
  2. `NIFTYBEES.NS` — Nifty 50 BeES ETF proxy (~₹255/unit vs index at ~22,500 points)
  3. `0P0001TIXB.BO` — BSE alternate feed (returns 404 as of 2026-03-24; kept as last resort)

  **Why yfinance was failing before (root cause):** yfinance 0.2.51 had a broken
  cookie/crumb authentication mechanism against Yahoo Finance's updated API, causing
  all tickers to return `YFTzMissingError`. Fixed by upgrading to yfinance 0.2.61.

  **Multi-level columns:** yfinance >= 0.2.54 returns a MultiIndex DataFrame with
  `(Price, Ticker)` column tuples. `df["Close"]` yields a DataFrame, not a Series.
  Use `df["Close"].iloc[:, 0]` to get the scalar close series. The script handles
  both old and new formats automatically.

- **Category averages**: Seed dict of approximate 3-year CAGR by category (large-cap,
  mid-cap, small-cap, flexi-cap, ELSS, hybrid, index). Update quarterly from AMFI.

## Fallback Behaviour
If `yfinance` fails to fetch Nifty data (network error, API down):
- `nifty_xirr_percent` and `alpha_percent` are set to `null`.
- `category_avg_return` is still returned from the seed database.
- `fallback_used: true` and a descriptive `note` are included.
- The orchestrator should surface the partial result rather than erroring out entirely.

## XIRR Computation
Uses the same `_xirr_safe` helper as `compute_xirr.py` (locally copied to avoid circular
imports). Falls back to simple CAGR with `fallback_used: true` if pyxirr cannot converge.

## Known Edge Cases
- **Very short date ranges (< 6 months)**: Nifty XIRR will be volatile; CAGR fallback kicks in.
- **Transactions before 1990**: ^NSEI historical data starts ~1990. Transactions before that
  will be silently skipped (no Nifty price available), reducing the mirror sample.
- **Lump-sum-only portfolios**: XIRR simplifies to CAGR for a single purchase date — result
  will be identical to the point-to-point Nifty gain, which is correct.
- **yfinance column naming (multi-level):** yfinance >= 0.2.54 returns MultiIndex columns
  `(Price, Ticker)`. `df["Close"]` is a DataFrame, not a Series. Always use
  `df["Close"].iloc[:, 0]` to get the scalar series. Already handled in the script.
- **Holiday offset > 5 days**: Long market holidays (e.g. Diwali week closures) can span
  more than 5 days. `_price_on_date` looks forward then backward up to 5 days each.
  If a transaction date still cannot be mapped, that transaction is silently skipped.
- **Redemption-heavy statements**: Statements where redemptions exceed purchases (e.g.
  partial exits of funds started before the statement period) used to produce negative
  `nifty_units`, causing a "Could not determine Nifty terminal value" error. Fixed by
  excluding redemptions from the mirror portfolio entirely (2026-03-24).
- **Terminal value before market opens**: `_price_on_date` for today now back-fills
  up to 5 days, so the most recent available close is used when today's price isn't
  yet in the feed.

## Failures Encountered and Fixed
| Date | Symptom | Root Cause | Fix |
|---|---|---|---|
| 2026-03-24 | All tickers returned empty DataFrame | yfinance 0.2.51 broken auth against Yahoo Finance | Upgraded to yfinance 0.2.61 in requirements.txt |
| 2026-03-24 | "Could not determine Nifty terminal value" | `_price_on_date` forward-fill only; today's close not yet in feed | Added back-fill to `_price_on_date` |
| 2026-03-24 | Same error on redemption-heavy portfolios | Mirror portfolio accumulated negative Nifty units | Excluded redemptions from mirror — purchases only |
