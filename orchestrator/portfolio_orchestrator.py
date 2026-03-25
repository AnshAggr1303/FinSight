"""
portfolio_orchestrator.py — Parallel execution of the MF Portfolio X-Ray pipeline.

Execution order (per CLAUDE.md):
  1. parse_cams_pdf          (blocking — everything depends on it)
  2. asyncio.gather(          (concurrent)
       compute_xirr,
       detect_overlap,
       compute_expense_drag
     )
  3. benchmark_comparison     (needs xirr result)
  4. llm_client.generate_insight (Analyst → Narrator)

Returns complete analysis dict keyed for session storage.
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
    """Run a synchronous function in the thread-pool executor (non-blocking)."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, fn, *args)


async def run(pdf_path: str, password: str | None = None) -> dict:
    """
    Full portfolio analysis pipeline.

    Args:
        pdf_path:  Absolute path to the CAMS/KFintech PDF.
        password:  Optional PDF password.

    Returns:
        dict with keys: status, parse, xirr, overlap, expense, benchmark, insight,
                        elapsed_seconds, error (if any stage failed fatally)
    """
    start = time.time()
    result: dict = {"status": "in_progress"}

    # ── Step 1: Parse PDF ────────────────────────────────────────────────────
    log.info("[portfolio] Step 1: parsing PDF %s", pdf_path)
    try:
        from execution.parse_cams_pdf import parse_cams_pdf
        parse_result = await _run_in_executor(parse_cams_pdf, pdf_path, password)
    except Exception as exc:
        log.exception("[portfolio] PDF parse failed")
        return {
            "status": "error",
            "stage": "parse_cams_pdf",
            "error": str(exc),
            "elapsed_seconds": round(time.time() - start, 2),
        }

    if parse_result.get("status") != "success" or not parse_result.get("transactions"):
        return {
            "status": "error",
            "stage": "parse_cams_pdf",
            "error": parse_result.get("error", "No transactions extracted from PDF."),
            "parse": parse_result,
            "elapsed_seconds": round(time.time() - start, 2),
        }

    result["parse"] = parse_result
    transactions = parse_result["transactions"]
    summary      = parse_result.get("summary", {})
    log.info("[portfolio] Parsed %d transactions across %d funds",
             len(transactions), parse_result.get("fund_count", 0))

    # ── Step 2: Parallel — xirr + overlap + expense drag ─────────────────────
    log.info("[portfolio] Step 2: xirr / overlap / expense_drag in parallel")

    async def safe_xirr():
        try:
            from execution.compute_xirr import compute_xirr
            return await _run_in_executor(compute_xirr, transactions, summary)
        except Exception as exc:
            log.warning("[portfolio] xirr failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    async def safe_overlap():
        try:
            from execution.detect_overlap import detect_overlap
            return await _run_in_executor(detect_overlap, transactions)
        except Exception as exc:
            log.warning("[portfolio] overlap failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    async def safe_expense():
        try:
            from execution.compute_expense_drag import compute_expense_drag
            return await _run_in_executor(compute_expense_drag, transactions, summary)
        except Exception as exc:
            log.warning("[portfolio] expense_drag failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    async def safe_comparison():
        try:
            from execution.fund_comparison import fund_comparison
            fund_names   = list({t["fund"] for t in transactions if t.get("fund")})
            date_range   = summary.get("date_range", [])
            return await _run_in_executor(
                fund_comparison, fund_names, {}, date_range, 10_000.0
            )
        except Exception as exc:
            log.warning("[portfolio] fund_comparison failed: %s", exc)
            return {"status": "error", "error": str(exc)}

    xirr_res, overlap_res, expense_res, comparison_res = await asyncio.gather(
        safe_xirr(), safe_overlap(), safe_expense(), safe_comparison()
    )

    result["xirr"]       = xirr_res
    result["overlap"]    = overlap_res
    result["expense"]    = expense_res
    result["comparison"] = comparison_res

    # ── Step 3: Benchmark comparison (needs xirr + transactions) ─────────────
    log.info("[portfolio] Step 3: benchmark comparison")
    try:
        from execution.benchmark_comparison import benchmark_comparison
        portfolio_xirr = xirr_res.get("xirr_percent") if isinstance(xirr_res, dict) else None
        benchmark_res  = await _run_in_executor(
            benchmark_comparison, transactions, summary, portfolio_xirr
        )
        result["benchmark"] = benchmark_res
    except Exception as exc:
        log.warning("[portfolio] benchmark failed: %s", exc)
        result["benchmark"] = {"status": "error", "error": str(exc)}

    # ── Step 4: LLM insight (Analyst → Narrator) ─────────────────────────────
    log.info("[portfolio] Step 4: LLM insight generation")
    try:
        from execution.llm_client import generate_insight
        executor_outputs = {
            "parse":     summary,
            "xirr":      xirr_res,
            "overlap":   overlap_res,
            "expense":   expense_res,
            "benchmark": result["benchmark"],
        }
        insight_res = await _run_in_executor(generate_insight, executor_outputs)
        result["insight"] = insight_res
    except Exception as exc:
        log.warning("[portfolio] LLM insight failed: %s", exc)
        result["insight"] = {
            "status": "error",
            "error": str(exc),
            "narrative": "Analysis complete. LLM narrative unavailable.",
        }

    result["status"]          = "success"
    result["elapsed_seconds"] = round(time.time() - start, 2)
    log.info("[portfolio] Pipeline complete in %.1fs", result["elapsed_seconds"])
    return result


# ── CLI runner ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    parser = argparse.ArgumentParser()
    parser.add_argument("pdf_path")
    parser.add_argument("--password", default=None)
    args = parser.parse_args()

    out = asyncio.run(run(args.pdf_path, args.password))
    print(json.dumps(out, indent=2, default=str))
