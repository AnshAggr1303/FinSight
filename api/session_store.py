"""
session_store.py — In-memory session store (dict-based, Redis-compatible interface).

Sessions expire after SESSION_TTL_SECONDS (default 3600 = 1 hour).
Each session holds: status, intent, analysis result, conversation history.
"""

import time
import uuid
import threading
from typing import Any

SESSION_TTL_SECONDS = 3600  # 1 hour

_store: dict[str, dict] = {}
_lock = threading.Lock()


def _now() -> float:
    return time.time()


def create_session(intent: str, metadata: dict | None = None) -> str:
    """Create a new session and return the session ID."""
    session_id = str(uuid.uuid4())
    with _lock:
        _store[session_id] = {
            "id":          session_id,
            "intent":      intent,
            "status":      "pending",
            "analysis":    None,
            "history":     [],          # conversation turns: [{role, content}]
            "metadata":    metadata or {},
            "created_at":  _now(),
            "updated_at":  _now(),
        }
    return session_id


def get_session(session_id: str) -> dict | None:
    """Return session dict or None if not found / expired."""
    with _lock:
        session = _store.get(session_id)
        if session is None:
            return None
        if _now() - session["created_at"] > SESSION_TTL_SECONDS:
            del _store[session_id]
            return None
        return dict(session)  # shallow copy to prevent external mutation


def update_analysis(session_id: str, analysis: dict, status: str = "success") -> bool:
    """Store the completed analysis result."""
    with _lock:
        if session_id not in _store:
            return False
        _store[session_id]["analysis"]   = analysis
        _store[session_id]["status"]     = status
        _store[session_id]["updated_at"] = _now()
        return True


def update_status(session_id: str, status: str) -> bool:
    with _lock:
        if session_id not in _store:
            return False
        _store[session_id]["status"]     = status
        _store[session_id]["updated_at"] = _now()
        return True


def append_message(session_id: str, role: str, content: str) -> bool:
    """Append a chat turn to the session history."""
    with _lock:
        if session_id not in _store:
            return False
        _store[session_id]["history"].append({"role": role, "content": content})
        _store[session_id]["updated_at"] = _now()
        return True


def get_history(session_id: str) -> list[dict]:
    session = get_session(session_id)
    if session is None:
        return []
    return session.get("history", [])


def delete_session(session_id: str) -> bool:
    with _lock:
        if session_id in _store:
            del _store[session_id]
            return True
        return False


def list_sessions() -> list[str]:
    """Return all active (non-expired) session IDs."""
    cutoff = _now() - SESSION_TTL_SECONDS
    with _lock:
        return [sid for sid, s in _store.items() if s["created_at"] >= cutoff]
