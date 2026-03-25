"""
tax_regime_calculator.py — FY2024-25 old vs new tax regime comparison.

Inputs (via __main__ or function call):
  gross_income: float
  salary_components: dict  (basic, hra, lta, special_allowance, other)
  deductions: dict         (80C, 80D, HRA, NPS, home_loan_interest, 80TTA, other)
  is_metro: bool           (for HRA calculation, default True)

Returns clean JSON matching CLAUDE.md data contract.
"""

import json
import sys


# ── Slab tables ──────────────────────────────────────────────────────────────

OLD_SLABS = [
    (250_000,   0.00),
    (500_000,   0.05),
    (1_000_000, 0.20),
    (float("inf"), 0.30),
]

NEW_SLABS = [
    (300_000,   0.00),
    (700_000,   0.05),
    (1_000_000, 0.10),
    (1_200_000, 0.15),
    (1_500_000, 0.20),
    (float("inf"), 0.30),
]

CESS_RATE = 0.04
OLD_STANDARD_DEDUCTION = 50_000
NEW_STANDARD_DEDUCTION = 75_000


def _slab_tax(taxable: float, slabs: list) -> float:
    """Compute tax from slab table.  taxable must already be reduced by exemptions."""
    tax = 0.0
    prev_limit = 0
    for limit, rate in slabs:
        if taxable <= prev_limit:
            break
        chunk = min(taxable, limit) - prev_limit
        tax += chunk * rate
        prev_limit = limit
    return max(0.0, tax)


def _surcharge(tax: float, income: float) -> float:
    if income <= 5_000_000:
        return 0.0
    if income <= 10_000_000:
        return tax * 0.10
    if income <= 20_000_000:
        return tax * 0.15
    if income <= 50_000_000:
        return tax * 0.25
    return tax * 0.37


def _hra_exemption(salary_components: dict, claimed_hra: float, is_metro: bool) -> float:
    """Compute HRA exemption under old regime — minimum of 3 limits."""
    basic = salary_components.get("basic", 0)
    rent_paid = salary_components.get("rent_paid", 0)  # caller may pass this
    actual_hra = salary_components.get("hra", 0)

    if actual_hra <= 0 or rent_paid <= 0:
        return claimed_hra  # trust the caller's figure

    city_pct = 0.50 if is_metro else 0.40
    limit1 = actual_hra
    limit2 = city_pct * basic
    limit3 = max(0.0, rent_paid - 0.10 * basic)
    return min(limit1, limit2, limit3)


def _apply_87a_rebate(tax: float, taxable_income: float, regime: str) -> float:
    """Section 87A rebate wipes out tax if taxable income is within threshold."""
    threshold = 700_000 if regime == "new" else 500_000
    if taxable_income <= threshold:
        return 0.0
    return tax


def compute_old_regime(
    gross_income: float,
    salary_components: dict,
    deductions: dict,
    is_metro: bool = True,
) -> dict:
    income = gross_income

    # Standard deduction
    income -= OLD_STANDARD_DEDUCTION

    # HRA exemption (recompute if salary components provided)
    claimed_hra = deductions.get("HRA", 0)
    if claimed_hra and salary_components.get("basic"):
        claimed_hra = _hra_exemption(salary_components, claimed_hra, is_metro)
    income -= claimed_hra

    # LTA (take at face value from salary_components)
    income -= salary_components.get("lta", 0)

    # Named deductions
    deduction_80c  = min(deductions.get("80C", 0),  150_000)
    deduction_80d  = min(deductions.get("80D", 0),   75_000)   # 25k self + 50k parents max
    deduction_nps  = min(deductions.get("NPS", 0),   50_000)   # 80CCD(1B)
    deduction_hl   = min(deductions.get("home_loan_interest", 0), 200_000)  # 24(b)
    deduction_80tta = min(deductions.get("80TTA", 0), 10_000)
    deduction_other = deductions.get("other", 0)

    total_deductions = (
        deduction_80c + deduction_80d + deduction_nps
        + deduction_hl + deduction_80tta + deduction_other
    )
    taxable = max(0.0, income - total_deductions)

    base_tax   = _slab_tax(taxable, OLD_SLABS)
    base_tax   = _apply_87a_rebate(base_tax, taxable, "old")
    surcharge  = _surcharge(base_tax, taxable)
    cess       = (base_tax + surcharge) * CESS_RATE
    total_tax  = round(base_tax + surcharge + cess)

    return {
        "regime": "old",
        "taxable_income": round(taxable),
        "base_tax": round(base_tax),
        "surcharge": round(surcharge),
        "cess": round(cess),
        "total_tax": total_tax,
        "effective_rate_percent": round(total_tax / gross_income * 100, 2) if gross_income else 0,
        "deductions_applied": {
            "standard_deduction": OLD_STANDARD_DEDUCTION,
            "hra_exemption": round(claimed_hra),
            "80C": deduction_80c,
            "80D": deduction_80d,
            "NPS_80CCD_1B": deduction_nps,
            "home_loan_24b": deduction_hl,
            "80TTA": deduction_80tta,
            "other": deduction_other,
        },
    }


def compute_new_regime(gross_income: float) -> dict:
    taxable = max(0.0, gross_income - NEW_STANDARD_DEDUCTION)

    base_tax   = _slab_tax(taxable, NEW_SLABS)
    base_tax   = _apply_87a_rebate(base_tax, taxable, "new")
    surcharge  = _surcharge(base_tax, taxable)
    cess       = (base_tax + surcharge) * CESS_RATE
    total_tax  = round(base_tax + surcharge + cess)

    return {
        "regime": "new",
        "taxable_income": round(taxable),
        "base_tax": round(base_tax),
        "surcharge": round(surcharge),
        "cess": round(cess),
        "total_tax": total_tax,
        "effective_rate_percent": round(total_tax / gross_income * 100, 2) if gross_income else 0,
        "deductions_applied": {
            "standard_deduction": NEW_STANDARD_DEDUCTION,
        },
    }


def calculate(
    gross_income: float,
    salary_components: dict | None = None,
    deductions: dict | None = None,
    is_metro: bool = True,
) -> dict:
    salary_components = salary_components or {}
    deductions = deductions or {}

    old = compute_old_regime(gross_income, salary_components, deductions, is_metro)
    new = compute_new_regime(gross_income)

    recommended = "new" if new["total_tax"] <= old["total_tax"] else "old"
    savings = abs(old["total_tax"] - new["total_tax"])

    return {
        "gross_income": gross_income,
        "old_regime_tax": old["total_tax"],
        "new_regime_tax": new["total_tax"],
        "recommended_regime": recommended,
        "savings_from_switch": savings,
        "old_regime_detail": old,
        "new_regime_detail": new,
    }


# ── CLI runner ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="FY2024-25 tax regime calculator")
    parser.add_argument("--gross_income", type=float, default=1_200_000,
                        help="Gross annual income in rupees")
    parser.add_argument("--basic",        type=float, default=0)
    parser.add_argument("--hra",          type=float, default=0)
    parser.add_argument("--lta",          type=float, default=0)
    parser.add_argument("--rent_paid",    type=float, default=0)
    parser.add_argument("--metro",        action="store_true", default=True)
    parser.add_argument("--d80C",         type=float, default=0, dest="d80C")
    parser.add_argument("--d80D",         type=float, default=0, dest="d80D")
    parser.add_argument("--dNPS",         type=float, default=0, dest="dNPS")
    parser.add_argument("--dHL",          type=float, default=0, dest="dHL")
    args = parser.parse_args()

    salary = {"basic": args.basic, "hra": args.hra, "lta": args.lta,
              "rent_paid": args.rent_paid}
    deds   = {"80C": args.d80C, "80D": args.d80D, "NPS": args.dNPS,
              "home_loan_interest": args.dHL}

    result = calculate(args.gross_income, salary, deds, args.metro)
    print(json.dumps(result, indent=2))
