"""
deduction_finder.py — Surface missed deductions under old tax regime.

Inputs:
  income:              float   gross annual income
  claimed_deductions:  dict    keys: 80C, 80D, HRA, NPS, home_loan_interest, 80TTA
  salary_components:   dict    basic, hra, rent_paid (for HRA formula check)
  is_metro:            bool    metro city flag for HRA (default True)

Returns clean JSON matching CLAUDE.md data contract.
"""

import json
import sys

# ── Section limits ─────────────────────────────────────────────────────────

SECTIONS = {
    "80C": {
        "label": "80C (ELSS/PPF/EPF/LIC/NSC/home-loan principal)",
        "max": 150_000,
        "tax_rate_hint": None,  # computed from slab below
        "action": "Invest ₹{gap:,} more in ELSS, PPF, or NSC to fully utilise 80C.",
    },
    "80D_self": {
        "label": "80D — Health insurance (self + family)",
        "max": 25_000,
        "action": "Buy/top-up health insurance for ₹{gap:,} annual premium to reach the ₹25,000 limit.",
    },
    "80D_parents": {
        "label": "80D — Health insurance (parents)",
        "max": 50_000,
        "action": "Buy health insurance for your parents; up to ₹50,000 additional deduction available (₹75,000 if parents are senior citizens).",
    },
    "NPS_80CCD_1B": {
        "label": "80CCD(1B) — NPS Tier 1 (over and above 80C)",
        "max": 50_000,
        "action": "Invest ₹{gap:,} in NPS Tier 1 to claim 80CCD(1B) deduction.",
    },
    "home_loan_24b": {
        "label": "24(b) — Home loan interest",
        "max": 200_000,
        "action": "If you have a home loan, ensure interest certificate is submitted for up to ₹2,00,000 deduction.",
    },
    "80TTA": {
        "label": "80TTA — Savings account interest",
        "max": 10_000,
        "action": "Up to ₹10,000 interest from savings accounts is deductible. Confirm with your bank.",
    },
    "HRA": {
        "label": "HRA — House rent allowance exemption",
        "max": None,   # formula-based; handled separately
        "action": "Submit rent receipts to HR to claim HRA exemption you may have missed.",
    },
}


def _marginal_rate(income: float) -> float:
    """Approximate old-regime marginal rate (excluding cess) for savings calculation."""
    if income <= 500_000:
        return 0.05
    if income <= 1_000_000:
        return 0.20
    return 0.30


def _hra_potential(salary_components: dict, claimed_hra: float, is_metro: bool) -> float:
    """Maximum HRA exemption achievable given salary structure."""
    basic     = salary_components.get("basic", 0)
    rent_paid = salary_components.get("rent_paid", 0)
    actual_hra = salary_components.get("hra", 0)

    if actual_hra <= 0 or basic <= 0:
        return 0.0
    if rent_paid <= 0:
        return 0.0  # can't claim without paying rent

    city_pct = 0.50 if is_metro else 0.40
    limit1 = actual_hra
    limit2 = city_pct * basic
    limit3 = max(0.0, rent_paid - 0.10 * basic)
    return min(limit1, limit2, limit3)


def find_deductions(
    income: float,
    claimed_deductions: dict | None = None,
    salary_components: dict | None = None,
    is_metro: bool = True,
) -> dict:
    claimed_deductions = claimed_deductions or {}
    salary_components  = salary_components  or {}

    rate = _marginal_rate(income)
    missed = []
    total_additional_savings = 0

    # ── 80C ──────────────────────────────────────────────────────────────────
    claimed_80c = min(claimed_deductions.get("80C", 0), 150_000)
    gap_80c = 150_000 - claimed_80c
    if gap_80c > 0:
        saving = round(gap_80c * rate * 1.04)  # incl. 4% cess
        missed.append({
            "section": "80C",
            "max_allowed": 150_000,
            "claimed": claimed_80c,
            "gap": gap_80c,
            "potential_saving": saving,
            "action": f"Invest ₹{gap_80c:,} more in ELSS, PPF, or NSC to fully utilise 80C.",
        })
        total_additional_savings += saving

    # ── 80D self ─────────────────────────────────────────────────────────────
    claimed_80d = claimed_deductions.get("80D", 0)
    # If caller passes combined 80D, split into self portion and parents
    claimed_80d_self = min(claimed_80d, 25_000)
    gap_80d_self = 25_000 - claimed_80d_self
    if gap_80d_self > 0:
        saving = round(gap_80d_self * rate * 1.04)
        missed.append({
            "section": "80D (self/family)",
            "max_allowed": 25_000,
            "claimed": claimed_80d_self,
            "gap": gap_80d_self,
            "potential_saving": saving,
            "action": f"Buy/top-up health insurance for ₹{gap_80d_self:,} annual premium to reach the ₹25,000 self+family limit.",
        })
        total_additional_savings += saving

    # ── 80D parents (separate key so caller can provide individually) ─────────
    claimed_80d_parents = claimed_deductions.get("80D_parents", 0)
    gap_80d_parents = 50_000 - min(claimed_80d_parents, 50_000)
    if gap_80d_parents > 0:
        saving = round(gap_80d_parents * rate * 1.04)
        missed.append({
            "section": "80D (parents)",
            "max_allowed": 50_000,
            "claimed": claimed_80d_parents,
            "gap": gap_80d_parents,
            "potential_saving": saving,
            "action": "Buy health insurance for your parents; additional deduction up to ₹50,000 (₹75,000 for senior-citizen parents).",
        })
        total_additional_savings += saving

    # ── NPS 80CCD(1B) ─────────────────────────────────────────────────────────
    claimed_nps = min(claimed_deductions.get("NPS", 0), 50_000)
    gap_nps = 50_000 - claimed_nps
    if gap_nps > 0:
        saving = round(gap_nps * rate * 1.04)
        missed.append({
            "section": "NPS 80CCD(1B)",
            "max_allowed": 50_000,
            "claimed": claimed_nps,
            "gap": gap_nps,
            "potential_saving": saving,
            "action": f"Invest ₹{gap_nps:,} in NPS Tier 1 to claim 80CCD(1B) — this is separate from the 80C limit.",
        })
        total_additional_savings += saving

    # ── HRA ──────────────────────────────────────────────────────────────────
    claimed_hra = claimed_deductions.get("HRA", 0)
    potential_hra = _hra_potential(salary_components, claimed_hra, is_metro)
    gap_hra = max(0, potential_hra - claimed_hra)
    if gap_hra > 0:
        saving = round(gap_hra * rate * 1.04)
        missed.append({
            "section": "HRA exemption",
            "max_allowed": round(potential_hra),
            "claimed": claimed_hra,
            "gap": round(gap_hra),
            "potential_saving": saving,
            "action": "Submit rent receipts to your employer/HR — you are not fully utilising your HRA exemption.",
        })
        total_additional_savings += saving

    # ── 80TTA ────────────────────────────────────────────────────────────────
    claimed_80tta = min(claimed_deductions.get("80TTA", 0), 10_000)
    gap_80tta = 10_000 - claimed_80tta
    if gap_80tta > 0:
        saving = round(gap_80tta * rate * 1.04)
        missed.append({
            "section": "80TTA (savings interest)",
            "max_allowed": 10_000,
            "claimed": claimed_80tta,
            "gap": gap_80tta,
            "potential_saving": saving,
            "action": "Confirm with your bank that savings account interest is being declared — up to ₹10,000 is deductible.",
        })
        total_additional_savings += saving

    # ── 24(b) home loan ──────────────────────────────────────────────────────
    claimed_hl = min(claimed_deductions.get("home_loan_interest", 0), 200_000)
    # Only flag if caller has NOT claimed anything but hinted they have a home loan
    # We cannot know if they have a home loan, so we skip auto-flag for 24(b)
    # unless caller explicitly passes a partial claimed value
    if 0 < claimed_hl < 200_000:
        gap_hl = 200_000 - claimed_hl
        saving  = round(gap_hl * rate * 1.04)
        missed.append({
            "section": "24(b) home loan interest",
            "max_allowed": 200_000,
            "claimed": claimed_hl,
            "gap": gap_hl,
            "potential_saving": saving,
            "action": f"Obtain an interest certificate from your lender; you can claim ₹{gap_hl:,} more in home-loan interest deduction.",
        })
        total_additional_savings += saving

    # Sort by potential saving descending
    missed.sort(key=lambda x: x["potential_saving"], reverse=True)

    return {
        "income": income,
        "claimed_deductions": {k: v for k, v in claimed_deductions.items() if v},
        "missed_deductions": missed,
        "total_potential_additional_savings": total_additional_savings,
    }


# ── CLI runner ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Deduction gap finder")
    parser.add_argument("--income",   type=float, default=1_200_000)
    parser.add_argument("--d80C",     type=float, default=0,   dest="d80C")
    parser.add_argument("--d80D",     type=float, default=0,   dest="d80D")
    parser.add_argument("--dHRA",     type=float, default=0,   dest="dHRA")
    parser.add_argument("--dNPS",     type=float, default=0,   dest="dNPS")
    parser.add_argument("--basic",    type=float, default=0)
    parser.add_argument("--hra_comp", type=float, default=0,   dest="hra_comp")
    parser.add_argument("--rent",     type=float, default=0)
    parser.add_argument("--metro",    action="store_true", default=True)
    args = parser.parse_args()

    claimed = {"80C": args.d80C, "80D": args.d80D, "HRA": args.dHRA, "NPS": args.dNPS}
    salary  = {"basic": args.basic, "hra": args.hra_comp, "rent_paid": args.rent}

    result = find_deductions(args.income, claimed, salary, args.metro)
    print(json.dumps(result, indent=2))
