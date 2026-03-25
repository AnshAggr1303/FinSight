"""
chat.py — POST /chat/{session_id} endpoint.

Single LLM call with:
  - Cached analysis context (summary from session)
  - Conversation history (last 10 turns)
  - User's new question

Returns LLM response as plain text.
"""

import json
import logging
import os
import re
import sys
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

log = logging.getLogger(__name__)
router = APIRouter()

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT))

MAX_HISTORY_TURNS = 10   # keep last 10 turns to stay within token budget


class ChatRequest(BaseModel):
    message: str


def _build_context_summary(analysis: dict | None, intent: str) -> str:
    """Condense analysis result to a compact context string for the LLM."""
    if not analysis:
        return "No analysis available yet."

    if intent == "portfolio_xray":
        xirr     = analysis.get("xirr", {})
        overlap  = analysis.get("overlap", {})
        expense  = analysis.get("expense", {})
        bench    = analysis.get("benchmark", {})
        parse    = analysis.get("parse", {}).get("summary", {})

        lines = [
            "=== PORTFOLIO ANALYSIS SUMMARY ===",
            f"Funds: {analysis.get('parse', {}).get('fund_count', 'N/A')}",
            f"Total invested: ₹{parse.get('total_invested', 'N/A'):,}" if isinstance(parse.get('total_invested'), (int, float)) else "",
            f"XIRR: {xirr.get('xirr_percent', 'N/A')}%  |  Absolute gain: ₹{xirr.get('absolute_gain', 'N/A'):,}" if isinstance(xirr.get('absolute_gain'), (int, float)) else f"XIRR: {xirr.get('xirr_percent', 'N/A')}%",
            f"Diversification score: {overlap.get('diversification_score', 'N/A')}/100",
            f"Weighted TER: {expense.get('weighted_avg_expense_ratio', 'N/A')}%  |  Annual drag: ₹{expense.get('annual_drag_rupees', 'N/A'):,}" if isinstance(expense.get('annual_drag_rupees'), (int, float)) else "",
            f"Alpha vs Nifty: {bench.get('alpha_percent', 'N/A')}%" if bench.get('alpha_percent') is not None else "",
        ]
        # Include the AI narrative if available
        narrative = analysis.get("insight", {}).get("narrative", "")
        if narrative:
            lines.append(f"\nAI Summary:\n{narrative}")
        return "\n".join(l for l in lines if l)

    elif intent == "tax_wizard":
        tax  = analysis.get("tax_comparison", {})
        deds = analysis.get("deductions", {})

        lines = [
            "=== TAX ANALYSIS SUMMARY ===",
            f"Gross income: ₹{tax.get('gross_income', 'N/A'):,}" if isinstance(tax.get('gross_income'), (int, float)) else "",
            f"Old regime tax: ₹{tax.get('old_regime_tax', 'N/A'):,}" if isinstance(tax.get('old_regime_tax'), (int, float)) else "",
            f"New regime tax: ₹{tax.get('new_regime_tax', 'N/A'):,}" if isinstance(tax.get('new_regime_tax'), (int, float)) else "",
            f"Recommended: {tax.get('recommended_regime', 'N/A')} regime  |  Saves: ₹{tax.get('savings_from_switch', 0):,}",
            f"Potential additional savings (deductions): ₹{deds.get('total_potential_additional_savings', 0):,}",
        ]
        missed = deds.get("missed_deductions", [])
        if missed:
            lines.append("Missed deductions: " + ", ".join(
                f"{d['section']} (saves ₹{d['potential_saving']:,})" for d in missed[:3]
            ))
        narrative = analysis.get("insight", {}).get("narrative", "")
        if narrative:
            lines.append(f"\nAI Summary:\n{narrative}")
        return "\n".join(l for l in lines if l)

    elif intent == "hybrid":
        portfolio_ctx = _build_context_summary(analysis.get("portfolio"), "portfolio_xray")
        tax_ctx       = _build_context_summary(analysis.get("tax"), "tax_wizard")
        return portfolio_ctx + "\n\n" + tax_ctx

    return json.dumps(analysis, indent=2)[:2000]  # fallback: truncated JSON


def _call_chat_llm(context: str, history: list[dict], user_message: str) -> str:
    """Single LLM call for follow-up chat."""
    from dotenv import load_dotenv
    load_dotenv()

    system = (
        "You are FinSight, an AI personal finance mentor for Indian retail investors. "
        "You have already analysed the user's financial data. "
        "Answer follow-up questions concisely using the analysis context provided. "
        "Be warm, clear, and jargon-free. If the answer requires a number from the analysis, "
        "state it explicitly. Never make up numbers not present in the context. "
        "Keep responses under 200 words unless more detail is explicitly requested.\n\n"
        f"ANALYSIS CONTEXT:\n{context}"
    )

    messages = []
    # Include last N turns
    for turn in history[-MAX_HISTORY_TURNS:]:
        messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({"role": "user", "content": user_message})

    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            from groq import Groq, RateLimitError
            client = Groq(api_key=groq_key)
            for attempt in range(2):
                try:
                    resp = client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=[{"role": "system", "content": system}] + messages,
                        temperature=0.4,
                        max_tokens=400,
                    )
                    return resp.choices[0].message.content.strip()
                except RateLimitError:
                    if attempt == 0:
                        time.sleep(2)
                    else:
                        break
        except Exception as exc:
            log.warning("Groq chat failed: %s", exc)

    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel(
                "gemini-2.5-flash",
                system_instruction=system,
            )
            # Gemini chat history format
            gemini_hist = []
            for turn in history[-MAX_HISTORY_TURNS:]:
                role = "user" if turn["role"] == "user" else "model"
                gemini_hist.append({"role": role, "parts": [turn["content"]]})

            chat = model.start_chat(history=gemini_hist)
            resp = chat.send_message(user_message)
            return resp.text.strip()
        except Exception as exc:
            log.warning("Gemini chat failed: %s", exc)

    return "I'm sorry, I'm unable to respond right now. Please try again shortly."


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.post("/chat/{session_id}")
async def chat(session_id: str, body: ChatRequest):
    from api.session_store import get_session, append_message

    session = get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found or expired.")

    if session["status"] == "pending":
        raise HTTPException(status_code=202, detail="Analysis still in progress. Please wait.")

    if session["status"] == "processing":
        raise HTTPException(status_code=202, detail="Analysis still processing. Please wait.")

    # Build context from cached analysis
    context = _build_context_summary(session.get("analysis"), session.get("intent", ""))
    history = session.get("history", [])

    # Call LLM
    response_text = _call_chat_llm(context, history, body.message)

    # Persist conversation
    append_message(session_id, "user",      body.message)
    append_message(session_id, "assistant", response_text)

    return JSONResponse(content={
        "session_id": session_id,
        "response":   response_text,
        "turn":       len(history) // 2 + 1,
    })
