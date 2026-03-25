"""
main.py — FinSight FastAPI application.

Routes:
  POST /upload              — upload PDF / salary data, start analysis
  GET  /session/{id}        — poll analysis state
  POST /chat/{id}           — follow-up chat
  GET  /health              — service health check
"""

import logging
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Ensure project root is on path so orchestrator/ and execution/ are importable
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="FinSight",
    description="AI-powered personal finance mentor for Indian retail investors.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],       # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

from api.routes.upload import router as upload_router
from api.routes.chat   import router as chat_router

app.include_router(upload_router)
app.include_router(chat_router)


# ── Session polling endpoint ──────────────────────────────────────────────────

@app.get("/session/{session_id}")
async def get_session(session_id: str):
    """Poll the state of an analysis session."""
    from api.session_store import get_session as _get

    session = _get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found or expired.")

    # Return full session for completed analyses, slim view for pending/processing
    status = session["status"]

    if status in ("pending", "processing"):
        return JSONResponse(content={
            "session_id": session_id,
            "status":     status,
            "intent":     session.get("intent"),
            "message":    "Analysis in progress. Poll again in a few seconds.",
        })

    # Completed (success or error)
    return JSONResponse(content={
        "session_id": session_id,
        "status":     status,
        "intent":     session.get("intent"),
        "metadata":   session.get("metadata", {}),
        "analysis":   session.get("analysis"),
    })


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    import os
    return {
        "status": "ok",
        "groq_configured":   bool(os.getenv("GROQ_API_KEY")),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
    }


# ── Dev entrypoint ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api.main:app", host="0.0.0.0", port=8000, reload=True)
