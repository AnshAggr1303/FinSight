# Directive: generate_insight (LLM Intelligence Layer)

## Goal
Transform all executor outputs (numbers, lists, computed metrics) into a structured analyst
assessment and then into a plain-English narrative for the investor. Implements the two-call
Analyst → Narrator pattern.

## Script
`execution/llm_client.py`

## Inputs
A dict of executor outputs, passed to `generate_insight(executor_results)`:

```python
{
  "xirr":         { ...compute_xirr output... },
  "overlap":      { ...detect_overlap output... },
  "expense_drag": { ...compute_expense_drag output... },
  "benchmark":    { ...benchmark_comparison output... },
  "deductions":   { ...deduction_finder output... },   # optional
  "tax":          { ...tax_regime_calculator output... } # optional
}
```

Any subset of keys is accepted — the LLM handles missing keys gracefully.

## Expected Output

```json
{
  "analyst": {
    "findings": [
      {
        "category": "xirr|overlap|expense|benchmark|tax",
        "severity": "critical|warning|info",
        "title": "...",
        "detail": "...",
        "metric_value": 11.2
      }
    ],
    "action_items": [
      {
        "rank": 1,
        "action": "...",
        "expected_impact": "..."
      }
    ],
    "overall_health_score": 72,
    "recommended_regime": "new",
    "_provider": "groq"
  },
  "narrative": "Plain-English explanation ending with exactly 3 numbered action items.",
  "status": "success"
}
```

On failure:
```json
{"status": "error", "message": "..."}
```

## Two-Call Pattern

### Call 1 — Analyst
- **Model**: `llama-3.3-70b-versatile` (Groq) / `gemini-2.5-flash` (fallback)
- **System prompt**: Financial-logic focused; instructs the model to return structured JSON only.
- **User message**: JSON of executor outputs (raw transaction rows stripped to save tokens).
- **Output format**: JSON only — no prose, no markdown fences.
- **Max tokens**: 1024

### Call 2 — Narrator
- **Model**: same provider routing
- **System prompt**: Tone/style focused; instructs warm, jargon-free 350-word output with
  exactly 3 numbered action items.
- **User message**: Analyst's JSON output (much smaller than executor data).
- **Output format**: Plain text.
- **Max tokens**: 512

**Why two calls instead of one:** Each call has a single clear job. The Analyst optimises for
accuracy and structure; it does not worry about tone. The Narrator optimises for clarity; it
does not re-derive financial logic. Both are independently testable. Input tokens to the
Narrator are dramatically smaller because it works from the Analyst's clean summary.

## Provider Routing and Retry

1. **Groq** (`llama-3.3-70b-versatile`) is tried first.
2. On `RateLimitError` (HTTP 429), tenacity retries **once** after a **2-second wait**.
3. If the retry also fails, the call falls through to Gemini Flash immediately.
4. **Gemini Flash** (`gemini-2.5-flash`) is tried as fallback.
5. If both fail, a `RuntimeError` is raised and `generate_insight` returns
   `{"status": "error", "message": "..."}`.

`_provider` in the analyst output records which provider was actually used ("groq" or "gemini").

## Token Efficiency Rules
- `_strip_raw_rows()` removes any `"transactions"` lists from executor payloads before sending.
- System prompts are module-level constants — never rebuilt per request.
- Analyst output is passed to Narrator directly; the Narrator never sees raw executor data.
- Use `temperature=0.2` for both calls (low creativity — we want consistent structured output).

## Severity Thresholds (Analyst)
| Metric | Critical | Warning | Info |
|---|---|---|---|
| Portfolio XIRR | < 8% | 8–10% | ≥ 10% |
| Fund-pair overlap | > 60% | 40–60% | ≤ 40% |
| Weighted expense ratio | — | > 1.5% | ≤ 1.5% |
| Alpha vs Nifty | — | < −2 pp | ≥ −2 pp |
| Missed deduction savings | > ₹10,000 | ₹5,000–₹10,000 | < ₹5,000 |

## Known Edge Cases
- **Analyst returns non-JSON**: `run_analyst` strips accidental markdown fences (` ``` `) before
  parsing. If JSON parsing still fails, a `ValueError` is raised with the raw text included for
  debugging. Do NOT silently return an empty dict.
- **Groq JSON mode**: Groq does not always honour `response_format={"type": "json_object"}` for
  all models. Rely on the system prompt instruction ("Return ONLY valid JSON") instead.
- **Gemini response wrapping**: Gemini sometimes wraps its response in markdown fences or adds
  a preamble like "Here is the JSON:". The fence-stripping logic in `run_analyst` handles this.
- **Rate limit on both providers simultaneously**: Extremely unlikely on free tier during a demo,
  but if it occurs, the error message will describe both failures — surface it to the user rather
  than hanging.
- **Missing executor keys**: If "overlap" is missing (e.g. single-fund portfolio), the Analyst
  will still function — it just won't generate overlap findings. This is correct behaviour.

## Failures to Document Here
*(Update this section when new edge cases are encountered in production)*
