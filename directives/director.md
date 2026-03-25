# Directive: director (Intent Classifier)

## Goal
Classify user intent into one of three categories and route to the correct orchestrator.

## Script
`orchestrator/director.py`

## Classification Categories
| Intent | Description |
|---|---|
| `portfolio_xray` | User wants MF portfolio analysis: XIRR, overlap, expense ratio, benchmark, rebalancing |
| `tax_wizard` | User wants tax analysis: old vs new regime, missed deductions, Form 16, tax-saving advice |
| `hybrid` | User wants both portfolio and tax analysis in the same session |

## Classification Priority
1. **Filename pattern** (deterministic, zero tokens):
   - CAMS, KFintech, consolidated account, portfolio, MF statement → `portfolio_xray`
   - Form16, Form 16, salary certificate, TDS cert, ITR → `tax_wizard`
2. **Combined file + salary data** → `hybrid`
3. **LLM call** (when patterns don't match): Single call to Groq/Gemini with few-shot examples
4. **Hard default**: `portfolio_xray` with low confidence (0.30)

## LLM Call Spec
- Model: Groq `llama-3.3-70b-versatile`, fallback Gemini `gemini-2.5-flash`
- Temperature: 0.1 (deterministic)
- Max tokens: 150
- Output: JSON only `{"intent": str, "confidence": float, "reason": str}`

## Output Contract
```json
{
  "intent": "portfolio_xray" | "tax_wizard" | "hybrid",
  "confidence": 0.0–1.0,
  "reason": "one-sentence explanation",
  "_provider": "rule" | "groq" | "gemini" | "default"
}
```

## Few-Shot Examples (in system prompt)
- "Can you analyse my CAMS statement?" → portfolio_xray (0.98)
- "Help me decide old vs new tax regime for FY 2024-25" → tax_wizard (0.97)
- "I uploaded my portfolio and Form 16 — check everything" → hybrid (0.90)
- "What is my XIRR?" → portfolio_xray (0.95)
- "How much can I save in 80C?" → tax_wizard (0.96)

## Known Edge Cases
- **Generic filenames** (e.g., `download.pdf`, `document.pdf`): Fall through to LLM with the user message, or ask the user.
- **SIP confirmation PDFs**: Look like portfolio docs but contain no transaction history. The parser will return 0 transactions; handle the error in the orchestrator.
- **Salary slips vs Form 16**: A monthly payslip is not a valid Form 16. If Form 16 parsing is not yet implemented, return a clear error message asking for salary data as JSON.
- **Low confidence (<0.5)**: Log the classification and default to `portfolio_xray`. Consider asking the user to clarify in a future version.

## Learnings
- (Add learnings here when misclassification occurs in production)
