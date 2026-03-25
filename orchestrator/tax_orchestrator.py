"""
tax_orchestrator.py — Parallel execution of the Tax Wizard pipeline.

Execution order:
  1. asyncio.gather(tax_regime_calculator, deduction_finder)  [parallel]
  2. llm_client.generate_insight (Analyst → Narrator)

Returns complete tax analysis dict keyed for session storage.
"""

import asyncio
import json
import logging
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


async def _run_in_executor(fn, *args):
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, fn, *args)


async def run(
    gross_income: float,
    salary_components: dict | None = None,
    claimed_deductions: dict | None = None,
    is_metro: bool = True,
) -> dict:
    """
    Full tax wizard pipeline.

    Args:
        gross_income:        Annual gross income in rupees.
        salary_components:   basic, hra, lta, special_allowance, rent_paid, etc.
        claimed_deductions:  80C, 80D, HRA, NPS, home_loan_interest, 80TTA, other
        is_metro:            City tier for HRA calculation.

    Returns:
        dict with keys: status, tax_comparison, deductions, insight, elapsed_seconds
    """
    start = time.time()
    salary_components  = salary_components  or {}
    claimed_deductions = claimed_deductions or {}

    result: dict = {"status": "in_progress"}

    # ── Step 1: Parallel — tax calculator + deduction finder ─────────────────
    log.info("[tax] Step 1: tax_regime_calculator + deduction_finder in parallel")

    async def safe_tax():
        try:
            from execution.tax_regime_calculator import calculate
            return await _run_in_executor(
                calculate, gross_income, salary_components, claimed_deductions, is_metro
            )
        except Exception as exc:
            log.warning("[tax] tax_calculator failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    async def safe_deductions():
        try:
            from execution.deduction_finder import find_deductions
            return await _run_in_executor(
                find_deductions, gross_income, claimed_deductions, salary_components, is_metro
            )
        except Exception as exc:
            log.warning("[tax] deduction_finder failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    tax_res, ded_res = await asyncio.gather(safe_tax(), safe_deductions())

    result["tax_comparison"] = tax_res
    result["deductions"]     = ded_res

    # ── Step 2: LLM tax narrative ─────────────────────────────────────────────
    log.info("[tax] Step 2: LLM tax narrative")
    try:
        from execution.llm_client import generate_insight
        executor_outputs = {
            "type":           "tax_wizard",
            "tax_comparison": tax_res,
            "deductions":     ded_res,
        }
        insight_res = await _run_in_executor(generate_insight, executor_outputs)
        result["insight"] = insight_res
    except Exception as exc:
        log.warning("[tax] LLM narrative failed: %s", exc)
        result["insight"] = {
            "status": "error",
            "error": str(exc),
            "narrative": "Tax analysis complete. LLM narrative unavailable.",
        }

    result["status"]          = "success"
    result["elapsed_seconds"] = round(time.time() - start, 2)
    log.info("[tax] Pipeline complete in %.1fs", result["elapsed_seconds"])
    return result


# ── CLI runner ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    parser = argparse.ArgumentParser()
    parser.add_argument("--income",     type=float, default=1_200_000)
    parser.add_argument("--basic",      type=float, default=0)
    parser.add_argument("--hra",        type=float, default=0)
    parser.add_argument("--rent",       type=float, default=0)
    parser.add_argument("--d80C",       type=float, default=0, dest="d80C")
    parser.add_argument("--d80D",       type=float, default=0, dest="d80D")
    parser.add_argument("--dNPS",       type=float, default=0, dest="dNPS")
    parser.add_argument("--metro",      action="store_true", default=True)
    args = parser.parse_args()

    salary  = {"basic": args.basic, "hra": args.hra, "rent_paid": args.rent}
    claimed = {"80C": args.d80C, "80D": args.d80D, "NPS": args.dNPS}

    out = asyncio.run(run(args.income, salary, claimed, args.metro))
    print(json.dumps(out, indent=2, default=str))
