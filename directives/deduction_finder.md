# Directive: deduction_finder

## Goal
Surface every missed or under-utilised tax deduction available under the old regime, ranked by potential savings.

## Script
`execution/deduction_finder.py`

## Inputs
| Field | Type | Notes |
|---|---|---|
| `income` | float | Gross annual income |
| `claimed_deductions` | dict | What the user has already claimed |
| `salary_components` | dict | `basic`, `hra`, `rent_paid` — for HRA formula |
| `is_metro` | bool | Metro = 50% HRA limit; non-metro = 40% |

## Deduction Sections Checked

| Section | Max Limit | Notes |
|---|---|---|
| 80C | ₹1,50,000 | ELSS, PPF, EPF, LIC premium, home-loan principal, NSC, tuition fees |
| 80D (self) | ₹25,000 | Health insurance premium (self + spouse + children) |
| 80D (parents) | ₹50,000 | ₹50,000 standard; ₹75,000 if parents are senior citizens (>60 yrs) |
| 80CCD(1B) | ₹50,000 | NPS Tier 1 — separate from and in addition to 80C limit |
| HRA exemption | Formula | See tax_regime_calculator directive |
| 80TTA | ₹10,000 | Interest from savings bank accounts only (not FDs) |
| 24(b) | ₹2,00,000 | Home loan interest (self-occupied property) |

## Calculation Logic
For each section:
1. `gap = max_allowed − claimed_amount`
2. `potential_saving = gap × marginal_rate × 1.04` (includes 4% cess)
3. Append to `missed_deductions` only if `gap > 0`

Marginal rate approximation (old regime, excluding surcharge):
- Income ≤ ₹5L → 5%
- ₹5L–₹10L → 20%
- Above ₹10L → 30%

This is an approximation. The actual saving may differ slightly due to slab effects.

## Output Contract
```json
{
  "income": 1200000,
  "claimed_deductions": {"80C": 100000, "80D": 15000},
  "missed_deductions": [
    {
      "section": "80C",
      "max_allowed": 150000,
      "claimed": 100000,
      "gap": 50000,
      "potential_saving": 15600,
      "action": "Invest ₹50,000 more in ELSS, PPF, or NSC to fully utilise 80C."
    },
    {
      "section": "NPS 80CCD(1B)",
      "max_allowed": 50000,
      "claimed": 0,
      "gap": 50000,
      "potential_saving": 15600,
      "action": "Invest ₹50,000 in NPS Tier 1 to claim 80CCD(1B) — separate from 80C limit."
    }
  ],
  "total_potential_additional_savings": 31200
}
```

## Ranking
Sort `missed_deductions` by `potential_saving` descending — highest-impact actions first.

## Known Edge Cases
- **Senior citizen parents**: 80D parents limit is ₹75,000 (not ₹50,000) if parents are >60 years. The script currently uses ₹50,000 conservatively. Prompt user for parent age if available.
- **Home loan 24(b)**: We cannot auto-detect if user has a home loan. Only flag the gap if the user has already claimed a partial amount (i.e., claimed > 0 and claimed < ₹2,00,000). Never auto-add a ₹2,00,000 gap for someone with no home loan.
- **80CCD(2) employer NPS**: This is not a limit the user can directly control — it's employer-side. Do not include in missed deductions.
- **HRA only applicable in old regime**: Do not surface HRA gaps for users choosing new regime.
- **80D — no medical insurance at all**: If claimed_80D = 0, flag both self and parents separately to maximise the nudge.

## Learnings
- (Add learnings here when new edge cases are encountered)
