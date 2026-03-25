"""
director.py — Intent classification layer.

Classifies user intent into: portfolio_xray | tax_wizard | hybrid
Uses filename patterns first (deterministic), then LLM call (probabilistic).

Returns:
  { "intent": str, "confidence": float, "reason": str }
"""

import os
import re
import json
import time
import logging
from pathlib import Path

log = logging.getLogger(__name__)

# ── Filename-pattern classification (fast, free) ─────────────────────────────

PORTFOLIO_PATTERNS = re.compile(
    r"(cams|kfintech|karvy|consolidated.?account|cas_|portfolio|mf_statement|"
    r"mutual.?fund|statement.?of.?account)",
    re.IGNORECASE,
)

TAX_PATTERNS = re.compile(
    r"(form.?16|form16|salary.?cert|tds.?cert|itr|tax.?return|payslip|income.?tax)",
    re.IGNORECASE,
)


def classify_by_filename(filename: str | None) -> dict | None:
    if not filename:
        return None
    if PORTFOLIO_PATTERNS.search(filename):
        return {"intent": "portfolio_xray", "confidence": 0.95,
                "reason": f"Filename '{filename}' matches CAMS/KFintech pattern."}
    if TAX_PATTERNS.search(filename):
        return {"intent": "tax_wizard", "confidence": 0.95,
                "reason": f"Filename '{filename}' matches Form-16/tax document pattern."}
    return None


# ── LLM-based classification ──────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an intent classifier for a personal finance app.

Given a user message or filename, classify the request into ONE of:
  - portfolio_xray  : user wants mutual fund portfolio analysis, XIRR, fund overlap,
                      expense ratio, rebalancing, or performance vs benchmark
  - tax_wizard      : user wants income tax calculation, Form 16 analysis, deduction
                      advice, old vs new regime comparison, or tax-saving suggestions
  - hybrid          : user wants both portfolio and tax analysis in one session

Respond with ONLY valid JSON in exactly this shape:
{
  "intent": "portfolio_xray" | "tax_wizard" | "hybrid",
  "confidence": 0.0–1.0,
  "reason": "one-sentence explanation"
}

Few-shot examples:
User: "Can you analyse my CAMS statement?"
→ {"intent":"portfolio_xray","confidence":0.98,"reason":"Explicit mention of CAMS mutual fund statement."}

User: "Help me decide old vs new tax regime for FY 2024-25"
→ {"intent":"tax_wizard","confidence":0.97,"reason":"Direct tax regime comparison request."}

User: "I uploaded my portfolio and Form 16 — check everything"
→ {"intent":"hybrid","confidence":0.90,"reason":"User mentions both portfolio and tax document."}

User: "What is my XIRR?"
→ {"intent":"portfolio_xray","confidence":0.95,"reason":"XIRR is a portfolio return metric."}

User: "How much can I save in 80C?"
→ {"intent":"tax_wizard","confidence":0.96,"reason":"80C is a tax deduction section."}
"""


def _call_llm(user_text: str) -> dict:
    """Single LLM call for intent classification. Tries Groq first, falls back to Gemini."""
    from dotenv import load_dotenv
    load_dotenv()

    # ── Try Groq ──────────────────────────────────────────────────────────────
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        try:
            from groq import Groq, RateLimitError
            client = Groq(api_key=groq_key)
            for attempt in range(2):
                try:
                    resp = client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user",   "content": user_text},
                        ],
                        temperature=0.1,
                        max_tokens=150,
                    )
                    raw = resp.choices[0].message.content.strip()
                    result = _parse_json(raw)
                    result["_provider"] = "groq"
                    return result
                except RateLimitError:
                    if attempt == 0:
                        time.sleep(2)
                    else:
                        break
        except Exception as exc:
            log.warning("Groq classification failed: %s", exc)

    # ── Fallback: Gemini ──────────────────────────────────────────────────────
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel(
                "gemini-2.5-flash",
                system_instruction=SYSTEM_PROMPT,
            )
            resp = model.generate_content(user_text)
            raw = resp.text.strip()
            result = _parse_json(raw)
            result["_provider"] = "gemini"
            return result
        except Exception as exc:
            log.warning("Gemini classification failed: %s", exc)

    # ── Hard fallback ─────────────────────────────────────────────────────────
    return {"intent": "portfolio_xray", "confidence": 0.40,
            "reason": "LLM unavailable; defaulted to portfolio_xray.", "_provider": "none"}


def _parse_json(raw: str) -> dict:
    """Strip markdown fences and parse JSON."""
    raw = re.sub(r"```(?:json)?", "", raw).strip(" `\n")
    data = json.loads(raw)
    # Validate required keys
    assert data.get("intent") in ("portfolio_xray", "tax_wizard", "hybrid")
    return {
        "intent":     data["intent"],
        "confidence": float(data.get("confidence", 0.5)),
        "reason":     data.get("reason", ""),
    }


# ── Public API ────────────────────────────────────────────────────────────────

def classify(
    user_message: str | None = None,
    filename: str | None = None,
    salary_data_present: bool = False,
) -> dict:
    """
    Classify user intent.

    Priority:
      1. Filename pattern match (deterministic, free)
      2. Both salary_data + file → hybrid
      3. LLM call on user_message or filename
      4. Hard default
    """
    # 1. Filename pattern
    by_file = classify_by_filename(filename)
    if by_file and by_file["confidence"] >= 0.90:
        # If salary data also present, upgrade to hybrid
        if salary_data_present and by_file["intent"] == "portfolio_xray":
            return {"intent": "hybrid", "confidence": 0.88,
                    "reason": "Both portfolio PDF and salary data provided.",
                    "_provider": "rule"}
        by_file["_provider"] = "rule"
        return by_file

    # 2. Explicit salary data only → tax_wizard
    if salary_data_present and not filename:
        return {"intent": "tax_wizard", "confidence": 0.92,
                "reason": "Only salary/tax data provided; no PDF.",
                "_provider": "rule"}

    # 3. LLM classification
    text = user_message or filename or ""
    if text.strip():
        return _call_llm(text)

    # 4. Default
    return {"intent": "portfolio_xray", "confidence": 0.30,
            "reason": "No input provided; defaulted to portfolio_xray.",
            "_provider": "default"}


# ── CLI runner ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO)

    parser = argparse.ArgumentParser()
    parser.add_argument("--message",  default="")
    parser.add_argument("--filename", default="")
    parser.add_argument("--salary",   action="store_true")
    args = parser.parse_args()

    result = classify(args.message or None, args.filename or None, args.salary)
    print(json.dumps(result, indent=2))
