# Directive: compute_xirr

## Goal
Compute the portfolio-level XIRR (Extended Internal Rate of Return) and per-fund XIRR from the parsed transaction data produced by `parse_cams_pdf.py`. Fall back to simple CAGR when XIRR fails to converge.

## Script
`execution/compute_xirr.py`

## Inputs
Takes the `transactions` list and `summary` dict from `parse_cams_pdf.py` output — pass them directly when calling `compute_xirr(transactions, summary)`, or supply the full parsed JSON file via `--input` in CLI mode.

## Expected Output
```json
{
  "xirr_percent": 11.2,
  "absolute_gain": 34500,
  "gain_percent": 19.2,
  "fund_wise_xirr": {"Axis Bluechip Fund": 9.8, "Mirae Asset Large Cap": 12.4},
  "fallback_used": false,
  "note": null
}
```

On failure:
```json
{"status": "error", "message": "...reason..."}
```

## Cash-Flow Convention
- **Purchases, SIP instalments, switch-ins, dividend reinvestments** → negative amounts (money leaves the investor's pocket)
- **Redemptions, switch-outs** → positive amounts (money returns)
- **Terminal value** → `summary.current_value` added as a positive cash flow at `date.today()`. If `current_value` is null, it is estimated as `Σ (remaining_units × last_known_nav)` per fund.

## Computation Steps
1. Build the portfolio-level `(dates, amounts)` cash-flow series.
2. Call `pyxirr.xirr(dates, amounts)` — returns an annualised decimal rate.
3. Validate the result is in the plausible range `[-0.99, 5.00]` (i.e., -99% to +500%). Values outside this range indicate bad input, not extreme returns.
4. If XIRR fails (convergence error, <2 distinct dates, out-of-range result), compute simple CAGR: `(terminal / invested) ^ (1 / years) - 1` and set `fallback_used: true`.
5. Repeat steps 1-4 per fund, scaling per-fund estimated current values to match the stated portfolio total.

## Fund-Wise Current Value Estimation
The parser only reports a single `current_value` for the whole portfolio. Per-fund value is estimated by:
```
remaining_units[fund] = Σ purchase_units - Σ redemption_units
current_value[fund]   = remaining_units[fund] × last_nav[fund]
```
These per-fund estimates are then scaled proportionally to match the stated total (prevents drift from stale NAVs).

## XIRR Fallback Triggers
XIRR is expected to fail in these cases — handle gracefully and fall back to CAGR:
- Investment history shorter than 6 months
- All transactions on the same date (zero time span)
- Only one distinct cash flow direction (all purchases, no terminal value)
- `pyxirr` returns `None` or raises `InvalidPaymentsError`

When CAGR is used, set `fallback_used: true` and populate the `note` field with the reason.

## Known Edge Cases
- **Switch transactions**: a `switch_out` from Fund A + `switch_in` to Fund B represent the same rupees — they cancel at the portfolio level but must be tracked per-fund. The current implementation correctly treats them as inflow/outflow by type.
- **Dividend reinvestment**: treated as a purchase (units added, no cash out). This is correct for XIRR — the investor "received" the dividend as units.
- **Negative remaining units**: can occur with rounding in positional parsing. Clamp to 0 before multiplying by NAV.
- **Very high XIRR values (>500%)**: almost always indicate a data error (e.g. incorrect current_value). The script rejects these and falls back to CAGR.

## Failures to Document Here
*(Update this section when new edge cases are encountered in production)*
