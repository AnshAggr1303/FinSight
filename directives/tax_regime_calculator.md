# Directive: tax_regime_calculator

## Goal
Compare old vs new tax regime for FY2024-25 and recommend the better option for the user.

## Script
`execution/tax_regime_calculator.py`

## Inputs
| Field | Type | Notes |
|---|---|---|
| `gross_income` | float | Annual CTC / gross salary in rupees |
| `salary_components` | dict | `basic`, `hra`, `lta`, `rent_paid` — used for HRA formula |
| `deductions` | dict | `80C`, `80D`, `80D_parents`, `HRA`, `NPS`, `home_loan_interest`, `80TTA`, `other` |
| `is_metro` | bool | True for Delhi, Mumbai, Kolkata, Chennai (50% HRA); False for others (40%) |

## Tax Slabs FY2024-25

### Old Regime
| Income Slab | Rate |
|---|---|
| Up to ₹2,50,000 | Nil |
| ₹2,50,001 – ₹5,00,000 | 5% |
| ₹5,00,001 – ₹10,00,000 | 20% |
| Above ₹10,00,000 | 30% |

- Standard deduction: ₹50,000
- Section 87A rebate: Full tax waived if taxable income ≤ ₹5,00,000
- Named deductions apply (80C, 80D, HRA, NPS, 24b, 80TTA)

### New Regime
| Income Slab | Rate |
|---|---|
| Up to ₹3,00,000 | Nil |
| ₹3,00,001 – ₹7,00,000 | 5% |
| ₹7,00,001 – ₹10,00,000 | 10% |
| ₹10,00,001 – ₹12,00,000 | 15% |
| ₹12,00,001 – ₹15,00,000 | 20% |
| Above ₹15,00,000 | 30% |

- Standard deduction: ₹75,000 (enhanced from ₹50,000 in Budget 2024)
- Section 87A rebate: Full tax waived if taxable income ≤ ₹7,00,000
- No other deductions allowed (no 80C, 80D, HRA, NPS, etc.)

## HRA Exemption Formula (Old Regime)
Least of:
1. Actual HRA received
2. 50% of basic (metro) or 40% of basic (non-metro)
3. Rent paid − 10% of basic

If `rent_paid` is 0 or `basic` is 0, skip HRA formula and use the claimed HRA value directly.

## Surcharge
- Income ₹50L–1Cr: 10%
- Income ₹1Cr–2Cr: 15%
- Income ₹2Cr–5Cr: 25%
- Income >₹5Cr: 37%

## Health and Education Cess
4% on (tax + surcharge) — always applied.

## Output Contract
```json
{
  "gross_income": 1200000,
  "old_regime_tax": 142500,
  "new_regime_tax": 127500,
  "recommended_regime": "new",
  "savings_from_switch": 15000,
  "old_regime_detail": {
    "regime": "old",
    "taxable_income": 920000,
    "base_tax": 137019,
    "surcharge": 0,
    "cess": 5481,
    "total_tax": 142500,
    "effective_rate_percent": 11.88,
    "deductions_applied": {
      "standard_deduction": 50000,
      "hra_exemption": 0,
      "80C": 150000,
      "80D": 25000,
      "NPS_80CCD_1B": 0,
      "home_loan_24b": 0,
      "80TTA": 0,
      "other": 0
    }
  },
  "new_regime_detail": { ... }
}
```

## Known Edge Cases
- **Form 16 PDFs**: Often password-protected with `PAN + DOB (DDMMYYYY)` as password. Use `pikepdf` if user provides password; otherwise prompt for unlocked export.
- **Multiple Form 16s**: If the user changed jobs mid-year, there may be two Form 16s. Sum the gross incomes; salary_components from the primary employer.
- **NPS via employer (80CCD(2))**: This is NOT capped at ₹50,000 — it can be up to 10% of basic. Track separately from 80CCD(1B).
- **Profession tax**: ₹2,400/year is deductible under old regime. Add to `other` deductions.
- **87A rebate (new regime)**: Applies if taxable income ≤ ₹7,00,000 AFTER standard deduction. Taxable = gross − 75,000. So someone earning ₹7,75,000 gross can still get 87A in new regime.

## Learnings
- (Add learnings here when edge cases are encountered in production)
