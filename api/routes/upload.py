"""
upload.py — POST /upload endpoint.

Accepts:
  file:         multipart PDF file (CAMS statement or Form 16)
  password:     optional form field (PDF password)
  salary_data:  optional JSON string with income and deduction fields

Flow:
  1. Save uploaded file to .tmp/uploads/<session_id>.pdf
  2. director.classify() → intent
  3. Create session
  4. Fire orchestrator in background task
  5. Return session_id immediately (polling via GET /session/{id})
"""

import json
import logging
import os
import tempfile
import asyncio
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

log = logging.getLogger(__name__)
router = APIRouter()

UPLOAD_DIR = Path(__file__).parent.parent.parent / ".tmp" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


# ── Background task runners ───────────────────────────────────────────────────

async def _run_portfolio(session_id: str, pdf_path: str, password: str | None):
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from orchestrator.portfolio_orchestrator import run as portfolio_run
    from api.session_store import update_analysis, update_status

    update_status(session_id, "processing")
    try:
        result = await portfolio_run(pdf_path, password)
        status = "success" if result.get("status") == "success" else "error"
        update_analysis(session_id, result, status)
    except Exception as exc:
        log.exception("[upload] portfolio pipeline crashed for session %s", session_id)
        update_analysis(session_id, {"error": str(exc)}, "error")


async def _run_tax(session_id: str, salary_data: dict):
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from orchestrator.tax_orchestrator import run as tax_run
    from api.session_store import update_analysis, update_status

    update_status(session_id, "processing")
    try:
        gross_income        = float(salary_data.get("gross_income", 0))
        salary_components   = salary_data.get("salary_components", {})
        claimed_deductions  = salary_data.get("claimed_deductions", {})
        is_metro            = bool(salary_data.get("is_metro", True))

        result = await tax_run(gross_income, salary_components, claimed_deductions, is_metro)
        status = "success" if result.get("status") == "success" else "error"
        update_analysis(session_id, result, status)
    except Exception as exc:
        log.exception("[upload] tax pipeline crashed for session %s", session_id)
        update_analysis(session_id, {"error": str(exc)}, "error")


async def _run_hybrid(session_id: str, pdf_path: str, password: str | None, salary_data: dict):
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from orchestrator.portfolio_orchestrator import run as portfolio_run
    from orchestrator.tax_orchestrator import run as tax_run
    from api.session_store import update_analysis, update_status

    update_status(session_id, "processing")
    try:
        gross_income       = float(salary_data.get("gross_income", 0))
        salary_components  = salary_data.get("salary_components", {})
        claimed_deductions = salary_data.get("claimed_deductions", {})
        is_metro           = bool(salary_data.get("is_metro", True))

        portfolio_task = portfolio_run(pdf_path, password)
        tax_task       = tax_run(gross_income, salary_components, claimed_deductions, is_metro)

        portfolio_result, tax_result = await asyncio.gather(portfolio_task, tax_task)

        combined = {
            "portfolio": portfolio_result,
            "tax":       tax_result,
            "status":    "success",
        }
        update_analysis(session_id, combined, "success")
    except Exception as exc:
        log.exception("[upload] hybrid pipeline crashed for session %s", session_id)
        update_analysis(session_id, {"error": str(exc)}, "error")


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.post("/upload")
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(None),
    password: str | None    = Form(None),
    salary_data: str | None = Form(None),
):
    """
    Accepts PDF + optional password + optional salary_data JSON.
    Returns session_id for async polling.
    """
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from orchestrator.director import classify
    from api.session_store import create_session

    # ── Parse salary_data if provided ────────────────────────────────────────
    salary_dict: dict = {}
    if salary_data:
        try:
            salary_dict = json.loads(salary_data)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"salary_data is not valid JSON: {exc}")

    # ── Save uploaded file ────────────────────────────────────────────────────
    pdf_path: str | None = None
    filename: str | None = None

    if file and file.filename:
        filename = file.filename
        # Validate file type
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=422, detail="Only PDF files are supported.")

        # Generate a temp path; we'll rename after session creation
        temp_fd, temp_path = tempfile.mkstemp(suffix=".pdf", dir=UPLOAD_DIR)
        try:
            content = await file.read()
            with os.fdopen(temp_fd, "wb") as f:
                f.write(content)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {exc}")
        pdf_path = temp_path

    # Validate: at least one of file or salary_data must be provided
    if not pdf_path and not salary_dict:
        raise HTTPException(
            status_code=422,
            detail="Provide either a PDF file or salary_data (or both)."
        )

    # ── Classify intent ───────────────────────────────────────────────────────
    classification = classify(
        user_message=None,
        filename=filename,
        salary_data_present=bool(salary_dict.get("gross_income")),
    )
    intent = classification["intent"]
    log.info("[upload] intent=%s confidence=%.2f file=%s",
             intent, classification["confidence"], filename)

    # ── Create session ────────────────────────────────────────────────────────
    session_id = create_session(intent, metadata={
        "filename":    filename,
        "intent":      intent,
        "confidence":  classification["confidence"],
        "reason":      classification["reason"],
    })

    # Rename temp file to session-scoped name
    if pdf_path:
        named_path = str(UPLOAD_DIR / f"{session_id}.pdf")
        os.rename(pdf_path, named_path)
        pdf_path = named_path

    # ── Fire orchestrator as background task ─────────────────────────────────
    if intent == "portfolio_xray":
        if not pdf_path:
            raise HTTPException(status_code=422, detail="PDF file required for portfolio analysis.")
        background_tasks.add_task(_run_portfolio, session_id, pdf_path, password)

    elif intent == "tax_wizard":
        if not salary_dict:
            # If only a PDF was given (e.g. Form 16), we can't parse it yet (future feature)
            # For now, return a clear error
            if pdf_path:
                raise HTTPException(
                    status_code=422,
                    detail="Form 16 PDF parsing is not yet implemented. "
                           "Please provide salary data as JSON in the salary_data field.",
                )
            raise HTTPException(status_code=422, detail="salary_data required for tax analysis.")
        background_tasks.add_task(_run_tax, session_id, salary_dict)

    elif intent == "hybrid":
        if not pdf_path:
            raise HTTPException(status_code=422, detail="PDF required for hybrid analysis.")
        if not salary_dict:
            raise HTTPException(status_code=422, detail="salary_data required for hybrid analysis.")
        background_tasks.add_task(_run_hybrid, session_id, pdf_path, password, salary_dict)

    return JSONResponse(
        status_code=202,
        content={
            "session_id":  session_id,
            "intent":      intent,
            "confidence":  classification["confidence"],
            "reason":      classification["reason"],
            "status":      "pending",
            "poll_url":    f"/session/{session_id}",
            "message":     "Analysis started. Poll /session/{session_id} for results.",
        },
    )


# ── /simulate endpoint ────────────────────────────────────────────────────────

class SimulateRequest(BaseModel):
    amount: float = 10_000.0
    start_date: str | None = None


@router.post("/simulate/{session_id}")
async def simulate(session_id: str, body: SimulateRequest):
    """
    Re-run the hypothetical calculator with a new amount (and optional start_date).
    Uses cached NAV data — does not re-fetch from AMFI.
    Returns updated hypothetical results for all funds in the session.
    """
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent))
    from api.session_store import get_session

    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found or expired.")
    if session.get("status") != "success":
        raise HTTPException(status_code=409, detail="Analysis not yet complete.")

    analysis   = session.get("analysis", {})
    portfolio  = analysis.get("portfolio", analysis)
    comparison = portfolio.get("comparison", {})

    if comparison.get("status") != "success":
        raise HTTPException(status_code=422, detail="Fund comparison data not available.")

    # Reconstruct inputs from existing comparison data
    fund_names   = list(comparison.get("nav_history", {}).keys())
    if not fund_names:
        raise HTTPException(status_code=422, detail="No fund NAV history found in session.")

    # Resolve date range: use caller override or fall back to session data
    existing_hyp = comparison.get("hypothetical", {})
    first_fund   = next(iter(existing_hyp.values()), {}) if existing_hyp else {}
    start_date   = body.start_date or first_fund.get("start_date", "")
    end_date     = first_fund.get("end_date", "")

    if not start_date or not end_date:
        parse_summary = portfolio.get("parse", {}).get("summary", {})
        date_range    = parse_summary.get("date_range", [])
        start_date    = start_date or (date_range[0] if date_range else "")
        end_date      = end_date   or (date_range[1] if date_range else "")

    try:
        from execution.fund_comparison import fund_comparison
        result = fund_comparison(
            fund_names=fund_names,
            scheme_codes={},
            date_range=[start_date, end_date],
            hypothetical_amount=body.amount,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Simulation failed: {exc}")

    return JSONResponse(content={
        "session_id":   session_id,
        "amount":       body.amount,
        "hypothetical": result.get("hypothetical", {}),
        "status":       result.get("status", "error"),
    })
