# Directive: Fund Comparison

**Goal:** For every fund in a parsed CAMS statement, fetch NAV history, compute
hypothetical returns for a configurable investment amount, and rank each fund
within its AMFI category against peers.

**Script:** `execution/fund_comparison.py`

---

## Inputs

Pass as keyword arguments (called from orchestrator) or via CLI:

| Field | Type | Notes |
|-------|------|-------|
| `fund_names` | `list[str]` | Fund display names from `parse_cams_pdf` output |
| `scheme_codes` | `dict[str, str]` | `{fund_name: amfi_scheme_code}` — may be empty; script resolves via AMFI |
| `date_range` | `[start_date, end_date]` | YYYY-MM-DD strings from `parse.summary.date_range` |
| `hypothetical_amount` | `float` | Default `10000.0`. Overridable by `/simulate` endpoint. |

---

## Data Flow

```
fund_names + date_range
        ↓
_fetch_amfi_all()         ← NAVAll.txt — scheme codes + categories, cached 24hr
        ↓
per fund: _fetch_nav_history(scheme_code, from, to)
          ← AMFI NAVHistoryReport endpoint
          ← cached per scheme in .tmp/nav_history/{scheme_code}.json, 24hr TTL
        ↓
_weekly_downsample()      ← reduce daily → weekly for frontend payload size
        ↓
_compute_hypothetical()   ← units = amount / nav_on_start;
                             current_value = units * nav_on_end
        ↓
_compute_peer_comparison() ← fetch peer NAV histories, rank user's fund
                             peer cache: .tmp/peer_cache.json
        ↓
return contract JSON
```

---

## Output Contract

```json
{
  "nav_history": {
    "Fund Name": [
      {"date": "YYYY-MM-DD", "nav": 75.79}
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
        {"name": "Quant Flexi Cap Fund", "return_percent": 34.2, "scheme_code": "120503"}
      ]
    }
  },
  "status": "success"
}
```

---

## Caching Strategy

| Cache | Location | TTL | Key |
|-------|----------|-----|-----|
| AMFI scheme codes + categories | `.tmp/amfi_cache.json` | 24hr | `amfi_codes`, `amfi_categories` |
| Per-scheme NAV history | `.tmp/nav_history/{scheme_code}.json` | 24hr | file timestamp |
| Peer fund returns | `.tmp/peer_cache.json` | 24hr | `{scheme_code}:{start}:{end}` |

---

## Execution in Orchestrator

`fund_comparison` runs in the **parallel gather** step alongside `compute_xirr`,
`detect_overlap`, and `compute_expense_drag` — it only needs the parse output.

```python
comparison_res = await safe_comparison()
# stored in result["comparison"]
```

---

## API Endpoint: /simulate/{session_id}

`POST /simulate/{session_id}` with body `{"amount": 25000, "start_date": "2024-04-16"}`
re-runs only the **hypothetical calculator** (not the full comparison) with a new
amount, returning updated `hypothetical` results instantly from cached NAV data.

---

## Known Edge Cases

- **AMFI NAV history endpoint** (`/modules/NAVHistoryReport`) can return 0 results
  for recently-listed or delisted funds. When history is empty, `hypothetical` and
  `peer_comparison` entries are omitted for that fund (not errored).

- **Scheme code not found:** Script tries three fallback sources in order:
  1. Caller-provided `scheme_codes` dict
  2. AMFI NAVAll.txt fuzzy name match
  3. Seed `_SEED_SCHEME_CODES` dict in the script

- **AMFI rate limiting:** The NAVHistoryReport endpoint is unmetered but slow
  (1–3s per fund). With 6 funds this adds ~10–18s. NAV history is cached on first
  run; subsequent calls for the same fund+period are instant.

- **Weekly downsampling:** Daily NAV records are kept internally but only every-7th-day
  points are returned in `nav_history`. This keeps frontend payload under ~100 points
  per fund per year.

- **Peer comparison with no live data:** If AMFI history returns empty for all peers,
  the peer_comparison block still returns the category, rank=1, total_in_category=1,
  percentile=100, and an empty `top_funds` list. The frontend handles this gracefully.

---

## Updates Log

_(Update this section when new edge cases are found during execution)_

- 2026-03-25: Initial directive created. AMFI NAVHistoryReport pipe-delimited format
  confirmed. Weekly downsampling implemented to cap payload size.
