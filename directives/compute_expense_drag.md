# Directive: compute_expense_drag

## Goal
Compute the expense ratio drag of the user's mutual fund portfolio versus a low-cost index fund
baseline (0.10% TER). Report the weighted average TER, annual rupee drag, and projected 5-year drag.

## Script
`execution/compute_expense_drag.py`

## Inputs
Takes the `transactions` list and `summary` dict from `parse_cams_pdf.py` output.
Call as `compute_expense_drag(transactions, summary)`, or supply the full parsed JSON file via
`--input` in CLI mode.

## Expected Output
```json
{
  "weighted_avg_expense_ratio": 1.18,
  "annual_drag_rupees": 2130,
  "5yr_drag_rupees": 14200,
  "fund_wise_expense_ratio": {"Axis Bluechip Fund": 1.65, "Parag Parikh Flexi Cap Fund": 1.33},
  "comparison": {"index_fund_avg": 0.1, "your_premium": 1.08}
}
```

On failure:
```json
{"status": "error", "message": "...reason..."}
```

## Data Source
The script uses a seed TER database (`_SEED_TER` dict) covering ~40 common Indian MF schemes.
TER values are approximate Regular-plan TERs sourced from AMFI/SEBI disclosures.
Direct plans are ~0.5–0.8 pp lower — the seed values are conservative (Regular plan) by design
so the drag estimate is not understated.

When a fund is not found in the seed database, the script:
1. Tries fuzzy name matching (substring → word-overlap with ≥2 shared words).
2. Falls back to a category-default TER inferred from keywords in the fund name
   ("small cap" → 1.85%, "mid cap" → 1.75%, "index/nifty" → 0.15%, etc.).
3. Uses 1.75% as the catch-all unknown default.

## Computation Steps
1. Estimate per-fund current value using `remaining_units × last_nav` (same logic as `compute_xirr`).
2. Scale per-fund values to match `summary.current_value` (prevents NAV staleness drift).
3. Look up TER for each fund.
4. Weighted average TER = Σ(fund_value × ter) / total_portfolio_value.
5. Annual drag = current_value × (weighted_ter − 0.10) / 100.
6. 5-year drag = annual_drag × 5 × 1.10 (assumes ~10% annual portfolio growth — conservative).

## Index Baseline
`_INDEX_BASELINE_TER = 0.10` — representative TER for a Nifty 50 index fund (e.g. HDFC Index Fund
Nifty 50 Plan). Update if SEBI further reduces index fund TER caps.

## Cache
TER lookups are cached in `.tmp/amfi_cache.json` (same file as `detect_overlap.py`) under the key
`ter:<fund_name_lowercase>`. Cache TTL is 24 hours. This prevents redundant lookups across
concurrent orchestrator runs.

## Known Edge Cases
- **Direct vs Regular plan mismatch**: CAMS statements sometimes append "- Direct Plan" or
  "- Growth" to fund names. The fuzzy matcher handles common suffixes gracefully, but if a new
  naming pattern causes a miss, add the variant to `_SEED_TER` and update this directive.
- **Zero current_value in summary**: The script re-estimates from `units × nav` in this case.
  If still zero (very old statements with no NAV data), returns an error.
- **All-index portfolio**: The drag will be near zero, which is correct and should be surfaced
  positively by the Narrator.

## Failures to Document Here
*(Update this section when new edge cases are encountered in production)*
