"""
llm_client.py
-------------
Layer 3 executor: LLM intelligence layer wrapping Groq (primary) and
Gemini Flash (fallback).  Implements the two-call Analyst → Narrator pattern.

Analyst call:
  Input:  all executor JSON outputs (xirr, overlap, expense_drag, benchmark)
  Output: structured JSON with findings, severity levels, ranked action items

Narrator call:
  Input:  Analyst structured JSON
  Output: ≤350-word plain-English explanation + exactly 3 numbered action items

Run standalone:
  python execution/llm_client.py --input path/to/executor_results.json [--pretty]
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

_GROQ_API_KEY   = os.getenv("GROQ_API_KEY")
_GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

_GROQ_MODEL   = "llama-3.3-70b-versatile"
_GEMINI_MODEL = "gemini-2.5-flash"


# ---------------------------------------------------------------------------
# System prompts (module-level constants — do NOT rebuild per request)
# ---------------------------------------------------------------------------

_ANALYST_SYSTEM = """\
You are a quantitative financial analyst specialising in Indian mutual fund portfolios.

Your task: analyse the provided executor metrics and return a structured JSON assessment.

Return ONLY valid JSON — no markdown fences, no prose, no trailing text.
Use this exact schema:

{
  "findings": [
    {
      "category": "xirr|overlap|expense|benchmark|tax",
      "severity": "critical|warning|info",
      "title": "<short title>",
      "detail": "<one sentence with specific numbers>",
      "metric_value": <number or null>
    }
  ],
  "action_items": [
    {
      "rank": 1,
      "action": "<specific action the investor should take>",
      "expected_impact": "<quantified benefit if possible>"
    }
  ],
  "overall_health_score": <0-100>,
  "recommended_regime": "old|new|null"
}

Severity rules:
- XIRR < 8 %: critical | 8–10 %: warning | > 10 %: info
- Any fund-pair overlap > 60 %: critical | 40–60 %: warning
- Weighted expense ratio > 1.5 %: warning
- Portfolio underperforms Nifty XIRR by > 2 pp: warning
- Missed deduction savings > ₹10,000: critical

Rank action_items by potential rupee impact (highest first). Limit to 5 items.\
"""

_NARRATOR_SYSTEM = """\
You are a warm, knowledgeable financial mentor explaining a portfolio review to a
first-time Indian investor.

Rules:
- Maximum 350 words total (hard limit — count carefully)
- Plain language only — no jargon; if you must use a term, briefly define it
- Mention specific rupee amounts and percentages from the data
- Structure: 2–3 short paragraphs of explanation, then EXACTLY 3 numbered action items
- Action item format: "1. <action>" on its own line
- Tone: encouraging, honest, never condescending
- Do NOT repeat the action items in the body paragraphs — save them for the numbered list
- Do NOT add any text after the third action item\
"""


# ---------------------------------------------------------------------------
# Groq client with tenacity retry on 429 Rate-Limit errors
# ---------------------------------------------------------------------------

def _make_groq_client():
    from groq import Groq  # type: ignore
    return Groq(api_key=_GROQ_API_KEY)


def _call_groq(messages: list[dict], system: str, max_tokens: int = 1024) -> str:
    """Call Groq with tenacity retry (2 attempts, 2-second wait on 429)."""
    from tenacity import (  # type: ignore
        retry,
        retry_if_exception_type,
        stop_after_attempt,
        wait_fixed,
    )
    from groq import RateLimitError  # type: ignore

    client = _make_groq_client()

    @retry(
        retry=retry_if_exception_type(RateLimitError),
        stop=stop_after_attempt(2),
        wait=wait_fixed(2),
        reraise=True,
    )
    def _inner() -> str:
        response = client.chat.completions.create(
            model=_GROQ_MODEL,
            messages=[{"role": "system", "content": system}] + messages,
            max_tokens=max_tokens,
            temperature=0.2,
        )
        return response.choices[0].message.content or ""

    return _inner()


# ---------------------------------------------------------------------------
# Gemini fallback
# ---------------------------------------------------------------------------

def _call_gemini(messages: list[dict], system: str, max_tokens: int = 1024) -> str:
    """Call Gemini Flash with the same message structure as the Groq call."""
    from google import genai  # type: ignore
    from google.genai import types as gtypes  # type: ignore

    client = genai.Client(api_key=_GEMINI_API_KEY)

    # Flatten messages into a single user turn
    prompt_parts = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        prompt_parts.append(f"[{role.upper()}]\n{content}")
    full_prompt = "\n\n".join(prompt_parts)

    response = client.models.generate_content(
        model=_GEMINI_MODEL,
        contents=full_prompt,
        config=gtypes.GenerateContentConfig(
            system_instruction=system,
            max_output_tokens=max_tokens,
            temperature=0.2,
            thinking_config=gtypes.ThinkingConfig(thinking_budget=0),
        ),
    )
    return response.text or ""


# ---------------------------------------------------------------------------
# Provider router: try Groq → fallback to Gemini
# ---------------------------------------------------------------------------

def _llm_call(messages: list[dict], system: str, max_tokens: int = 1024) -> tuple[str, str]:
    """
    Try Groq first; fall back to Gemini on rate-limit or error.

    Returns:
        (response_text, provider_used)  where provider_used is "groq" or "gemini".
    """
    if _GROQ_API_KEY:
        try:
            return _call_groq(messages, system, max_tokens), "groq"
        except Exception as groq_err:
            # Rate-limit exhausted or Groq down — fall through to Gemini
            _last_groq_err = str(groq_err)
    else:
        _last_groq_err = "GROQ_API_KEY not set"

    if _GEMINI_API_KEY:
        try:
            return _call_gemini(messages, system, max_tokens), "gemini"
        except Exception as gemini_err:
            raise RuntimeError(
                f"Both providers failed. Groq: {_last_groq_err} | Gemini: {gemini_err}"
            )

    raise RuntimeError(
        "No LLM API keys configured. Set GROQ_API_KEY and/or GEMINI_API_KEY in .env"
    )


# ---------------------------------------------------------------------------
# Analyst call
# ---------------------------------------------------------------------------

def run_analyst(executor_results: dict) -> dict:
    """
    Call 1 — Analyst.

    Takes all executor JSON outputs and returns a structured findings dict.
    Raises on parse failure (calling code should handle).

    Args:
        executor_results: Dict with keys like "xirr", "overlap", "expense_drag",
                          "benchmark", "deductions" — any subset is accepted.

    Returns:
        Parsed analyst JSON dict.
    """
    # Send only computed summary metrics — never raw transaction rows
    safe_payload = _strip_raw_rows(executor_results)
    payload_str = json.dumps(safe_payload, indent=2)

    messages = [
        {
            "role": "user",
            "content": (
                "Analyse this portfolio data and return your structured JSON assessment:\n\n"
                f"```json\n{payload_str}\n```"
            ),
        }
    ]

    text, provider = _llm_call(messages, _ANALYST_SYSTEM, max_tokens=2048)

    # Strip any accidental markdown fences
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines if not line.strip().startswith("```")
        ).strip()

    try:
        result = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Analyst returned non-JSON ({provider}): {exc}\n---\n{text}")

    result["_provider"] = provider
    return result


# ---------------------------------------------------------------------------
# Narrator call
# ---------------------------------------------------------------------------

def run_narrator(analyst_output: dict) -> str:
    """
    Call 2 — Narrator.

    Takes the Analyst's structured JSON and returns a ≤350-word plain-English
    explanation ending with exactly 3 numbered action items.

    Args:
        analyst_output: Dict returned by run_analyst().

    Returns:
        Plain-text narrative string.
    """
    # Drop internal metadata before sending
    clean = {k: v for k, v in analyst_output.items() if not k.startswith("_")}
    payload_str = json.dumps(clean, indent=2)

    messages = [
        {
            "role": "user",
            "content": (
                "Here is the analyst's assessment of the investor's portfolio. "
                "Write the plain-English explanation according to your instructions:\n\n"
                f"```json\n{payload_str}\n```"
            ),
        }
    ]

    text, _ = _llm_call(messages, _NARRATOR_SYSTEM, max_tokens=512)
    return text.strip()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def generate_insight(executor_results: dict) -> dict:
    """
    Full two-call pipeline: Analyst → Narrator.

    Args:
        executor_results: Dict containing any combination of:
          - "xirr":          output of compute_xirr.py
          - "overlap":       output of detect_overlap.py
          - "expense_drag":  output of compute_expense_drag.py
          - "benchmark":     output of benchmark_comparison.py
          - "deductions":    output of deduction_finder.py   (optional)
          - "tax":           output of tax_regime_calculator.py (optional)

    Returns:
        {
          "analyst":  { <structured findings dict> },
          "narrative": "<plain-English explanation>",
          "status":   "success"
        }

    On failure:
        {"status": "error", "message": "..."}
    """
    try:
        analyst_output = run_analyst(executor_results)
    except Exception as exc:
        return {"status": "error", "message": f"Analyst call failed: {exc}"}

    try:
        narrative = run_narrator(analyst_output)
    except Exception as exc:
        return {"status": "error", "message": f"Narrator call failed: {exc}"}

    return {
        "analyst":   analyst_output,
        "narrative": narrative,
        "status":    "success",
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _strip_raw_rows(results: dict) -> dict:
    """
    Remove any "transactions" lists from executor outputs before sending to the
    LLM — we want only summary metrics to stay within token budget.
    """
    safe = {}
    for key, value in results.items():
        if isinstance(value, dict):
            safe[key] = {k: v for k, v in value.items() if k != "transactions"}
        else:
            safe[key] = value
    return safe


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Run the LLM Analyst + Narrator pipeline on executor outputs."
    )
    parser.add_argument(
        "--input", required=True,
        help=(
            "Path to a JSON file containing executor results. "
            'Expected keys: "xirr", "overlap", "expense_drag", "benchmark" (any subset).'
        ),
    )
    parser.add_argument("--pretty", action="store_true", help="Pretty-print output")
    args = parser.parse_args()

    try:
        with open(args.input) as f:
            executor_results = json.load(f)
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        sys.exit(1)

    result = generate_insight(executor_results)
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent, ensure_ascii=False))
    sys.exit(0 if result.get("status") == "success" else 1)


if __name__ == "__main__":
    _cli()
