# Directive: detect_overlap

## Goal
Detect portfolio concentration risk by computing the stock-level overlap between every pair of mutual funds held by the user. Returns overlap pairs and an overall diversification score.

## Script
`execution/detect_overlap.py`

## Inputs
Takes the `transactions` list from `parse_cams_pdf.py` output — pass it directly when calling `detect_overlap(transactions)`, or supply the full parsed JSON file via `--input` in CLI mode.

## Expected Output
```json
{
  "overlap_pairs": [
    {
      "fund_a": "Axis Bluechip Fund",
      "fund_b": "Mirae Asset Large Cap",
      "overlap_percent": 67,
      "common_stocks": ["Reliance Industries", "HDFC Bank", "Infosys"]
    }
  ],
  "diversification_score": 42
}
```

On failure:
```json
{"status": "error", "message": "...reason..."}
```

## Data Sources (priority order)
1. **Cache** — `.tmp/amfi_cache.json`, TTL 24 hours. Stores both the AMFI scheme list and previously fetched holdings. Always read cache before making any network request.
2. **AMFI NAVAll.txt** — `https://www.amfiindia.com/spages/NAVAll.txt` — used for scheme code lookup (name → code mapping). Fetched once and cached.
3. **Seed holdings database** — Built into `detect_overlap.py` as `_SEED_HOLDINGS`. Covers ~20 of the most popular Indian MF schemes with their typical top-10 to top-15 equity positions. Used as fallback when live data is unavailable.

## Cache Format (`.tmp/amfi_cache.json`)
```json
{
  "amfi_schemes": {
    "ts": 1711000000,
    "data": {"axis bluechip fund": "120503", ...}
  },
  "holdings:axis bluechip fund": {
    "ts": 1711000000,
    "data": ["HDFC Bank", "ICICI Bank", ...]
  }
}
```
Each entry has a `ts` (Unix timestamp) and `data` field. Entries older than 86,400 seconds are treated as stale and re-fetched.

## Overlap Computation
Overlap uses a **Jaccard similarity** metric:

```
overlap_percent = |holdings_A ∩ holdings_B| / |holdings_A ∪ holdings_B| × 100
```

Stock names are normalised before comparison (lowercased, common suffixes like "Ltd", "Industries", "Corp" stripped) to handle minor spelling differences across data sources.

## Diversification Score
A score from 0 (fully redundant portfolio) to 100 (fully diversified). Computed by penalising pairs with high overlap:

| Pair overlap | Penalty |
|---|---|
| > 80% | 30 points |
| 60–80% | 20 points |
| 40–60% | 10 points |
| ≤ 40% | 0 points |

The final score is `100 - (total_penalty / max_possible_penalty × 100)`, clamped to [0, 100]. A score below 50 warrants a rebalancing recommendation.

## Extending the Seed Database
When a user holds a fund not in `_SEED_HOLDINGS`, the pair is skipped (not reported). To add support:
1. Find the fund's latest monthly portfolio factsheet (AMC website or AMFI portal)
2. Extract the top 10–15 equity holdings by weight
3. Add an entry to `_SEED_HOLDINGS` in `detect_overlap.py`
4. Update this directive with the fund name and date it was added

## Known Edge Cases
- **Index funds vs. active large-cap funds**: Nifty 50 index funds will show 60–80% overlap with active large-cap funds — this is expected and should be flagged in the AI narrative as "you're paying active management fees for index-like exposure."
- **Sector funds**: Two sector funds (e.g., two pharma funds) will show very high overlap. This is intentional concentration, not accidental redundancy — the Narrator LLM should distinguish between the two cases.
- **Fund name variations**: CAMS and KFintech use slightly different scheme names (e.g. "Axis Bluechip Fund - Regular Plan - Growth" vs "Axis Bluechip Fund"). The `_fuzzy_match` function uses contains-matching and word-overlap to normalise these.
- **Funds with no holdings data**: If neither cached nor seed data is available, the pair is omitted from `overlap_pairs` rather than returning a zero-overlap false negative. Log a warning.
- **Single-fund portfolios**: If the user holds only one fund, return `overlap_pairs: []` and `diversification_score: 100` (no overlap possible).

## Failures to Document Here
*(Update this section when new edge cases are encountered in production)*
