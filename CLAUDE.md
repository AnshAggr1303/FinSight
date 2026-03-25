# Agent Instructions

> This file is mirrored as CLAUDE.md, AGENTS.md, and GEMINI.md so the same instructions load in any AI coding environment.

You are building **FinSight** — an AI-powered personal finance mentor that gives every Indian retail investor access to portfolio X-Ray analysis and tax optimization. You operate within a 3-layer architecture that separates concerns to maximize reliability.

---

## Project Overview

**What we're building:**
Two core features inside a single web app:

1. **MF Portfolio X-Ray** — User uploads their CAMS/KFintech PDF statement. The system parses it, computes true XIRR, detects fund overlap, measures expense ratio drag, compares against benchmark, and delivers an AI-generated rebalancing recommendation.

2. **Tax Wizard** — User uploads Form 16 or inputs salary structure. The system models old vs new tax regime with their exact numbers, identifies every missed deduction (80C, 80D, HRA, NPS, 80CCD), and outputs a ranked tax-saving action plan.

**Stack:**
- Frontend: React + Vite (single page app, file upload + chat interface)
- Backend: Python FastAPI
- PDF Parsing: `pdfplumber`
- Financial computation: `pyxirr`, `pandas`, `numpy`
- LLM Intelligence Layer: Groq API (Llama 3.3 70B) — primary; Gemini Flash — fallback
- State: In-memory session store (Redis-compatible dict for hackathon)
- Package manager: `pip` with `requirements.txt`

---

## The 3-Layer Architecture

**Layer 1: Directives (What to do)**
- SOPs written in Markdown, live in `directives/`
- Each directive defines: goal, inputs, which execution script to call, expected outputs, and known edge cases
- Written in plain language, like instructions to a capable junior developer
- Examples: `directives/parse_cams_pdf.md`, `directives/compute_xirr.md`, `directives/detect_overlap.md`, `directives/generate_insight.md`

**Layer 2: Orchestration — this is YOU (Decision making)**
- Your job is intelligent routing: read directives, call execution tools in the right order, handle errors, update directives with learnings
- You are the glue between user intent and execution
- You do NOT write financial logic yourself — you call the appropriate script from `execution/`
- You manage the parallel execution pattern: parse first, then run XIRR + overlap + expense ratio concurrently via asyncio, then feed all results to the LLM intelligence layer
- If a script errors, you self-anneal (see below)

**Layer 3: Execution (Doing the work)**
- Deterministic Python scripts in `execution/`
- Each script does exactly one thing and returns clean JSON
- API keys and environment variables live in `.env`
- Scripts must be independently testable — never have side effects that depend on other scripts

**Why this separation matters:** LLMs are probabilistic. Financial calculations must be deterministic. XIRR computed by an LLM will be wrong. XIRR computed by `pyxirr` will be correct. Keep computation in Python, keep reasoning in the LLM layer.

---

## Directory Structure

```
finsight/
├── CLAUDE.md                  # This file
├── AGENTS.md                  # Mirror of this file
├── .env                       # API keys (never commit)
├── requirements.txt           # Python dependencies
├── directives/                # SOPs — Layer 1
│   ├── parse_cams_pdf.md
│   ├── compute_xirr.md
│   ├── detect_overlap.md
│   ├── compute_expense_drag.md
│   ├── benchmark_comparison.md
│   ├── tax_regime_calculator.md
│   ├── deduction_finder.md
│   └── generate_insight.md
├── execution/                 # Python scripts — Layer 3
│   ├── parse_cams_pdf.py
│   ├── compute_xirr.py
│   ├── detect_overlap.py
│   ├── compute_expense_drag.py
│   ├── benchmark_comparison.py
│   ├── tax_regime_calculator.py
│   ├── deduction_finder.py
│   └── llm_client.py          # Groq + Gemini fallback wrapper
├── orchestrator/              # Layer 2 logic
│   ├── director.py            # Intent classification + routing
│   ├── portfolio_orchestrator.py
│   └── tax_orchestrator.py
├── api/                       # FastAPI app
│   ├── main.py
│   ├── routes/
│   │   ├── upload.py
│   │   └── chat.py
│   └── session_store.py
├── frontend/                  # React + Vite
│   ├── src/
│   │   ├── App.jsx
│   │   ├── components/
│   │   │   ├── FileUpload.jsx
│   │   │   ├── ChatInterface.jsx
│   │   │   ├── PortfolioDashboard.jsx
│   │   │   └── TaxSummary.jsx
│   │   └── api/
│   │       └── client.js
│   └── package.json
└── .tmp/                      # Intermediate files — never commit
    ├── parsed_transactions/
    └── session_data/
```

---

## Operating Principles

**1. Check for existing scripts before writing new ones**
Before creating any file in `execution/`, check if a script already exists that covers the need. Modify and extend existing scripts rather than duplicating logic.

**2. Self-anneal when things break**
When a script errors:
- Read the full stack trace carefully
- Fix the script and test it in isolation first
- Update the relevant directive in `directives/` with what you learned (API quirks, edge cases, input format assumptions)
- Never leave a broken script without updating the directive to prevent the same failure again

**3. Directives are living documents**
When you discover that a CAMS PDF from a specific fund house has an unusual format, or that AMFI's API has a rate limit, or that the Groq API returns a slightly different response schema — update the relevant directive. Future you (and future runs) will thank you.

**4. Token efficiency is a design constraint**
The LLM layer uses free-tier APIs with rate limits. Every call to `llm_client.py` should:
- Send only computed summary metrics, never raw transaction rows
- Include explicit output length constraints in the system prompt
- Use the two-call pattern: Analyst call (structured JSON out) → Narrator call (human prose out)
- Cache the system prompt string — don't regenerate it per request

**5. The parallel execution pattern**
Inside both orchestrators, use `asyncio.gather()` to run independent executor scripts concurrently. The correct order is:

```
parse_cams_pdf          ← must complete first (everything depends on it)
        ↓
[compute_xirr, detect_overlap, compute_expense_drag]  ← run in parallel
        ↓
[benchmark_comparison]  ← depends on xirr result
        ↓
llm_client (Analyst)    ← receives all results as structured JSON
        ↓
llm_client (Narrator)   ← receives Analyst output, generates user-facing prose
```

---

## LLM Intelligence Layer

The LLM layer sits in `execution/llm_client.py`. It wraps both Groq and Gemini Flash and handles fallback automatically.

**Two-call pattern (always use this):**

Call 1 — Analyst: Takes raw executor outputs (numbers, lists, computed metrics). Returns structured JSON with flagged findings, severity levels, and ranked action items. System prompt is financial-logic focused. Output is constrained to JSON only.

Call 2 — Narrator: Takes the Analyst's structured JSON. Returns a maximum 350-word plain-English explanation written for a first-time investor. Warm, clear, non-jargon. Ends with exactly 3 numbered action items.

**Why two calls instead of one big prompt:** Each call has a single clear job. The Analyst doesn't need to worry about tone. The Narrator doesn't need to re-derive financial logic. Both are independently testable. Input tokens to the Narrator are dramatically smaller because it works from the Analyst's clean summary, not the raw executor data.

**Model priority:**
1. Groq `llama-3.3-70b-versatile` — primary (fast, free, high quality)
2. Google `gemini-2.5-flash` — fallback if Groq rate-limits
3. Graceful error message to user if both fail

---

## Data Contracts Between Layers

Scripts in `execution/` must return clean, typed JSON. These contracts are the interface between layers — do not break them without updating every caller.

`parse_cams_pdf.py` returns:
```json
{
  "status": "success",
  "fund_count": 6,
  "transactions": [
    {"date": "2023-01-05", "fund": "Axis Bluechip Fund", "type": "purchase", "amount": 5000, "nav": 42.31, "units": 118.2}
  ],
  "summary": {"total_invested": 180000, "current_value": 214500, "date_range": ["2022-01-01", "2025-03-15"]}
}
```

`compute_xirr.py` returns:
```json
{
  "xirr_percent": 11.2,
  "absolute_gain": 34500,
  "gain_percent": 19.2,
  "fund_wise_xirr": {"Axis Bluechip Fund": 9.8, "Mirae Asset Large Cap": 12.4}
}
```

`detect_overlap.py` returns:
```json
{
  "overlap_pairs": [
    {"fund_a": "Axis Bluechip Fund", "fund_b": "Mirae Asset Large Cap", "overlap_percent": 67, "common_stocks": ["Reliance", "HDFC Bank", "Infosys"]}
  ],
  "diversification_score": 42
}
```

`compute_expense_drag.py` returns:
```json
{
  "weighted_avg_expense_ratio": 1.18,
  "annual_drag_rupees": 2130,
  "5yr_drag_rupees": 14200,
  "comparison": {"index_fund_avg": 0.1, "your_premium": 1.08}
}
```

`tax_regime_calculator.py` returns:
```json
{
  "gross_income": 1200000,
  "old_regime_tax": 142500,
  "new_regime_tax": 127500,
  "recommended_regime": "new",
  "savings_from_switch": 15000
}
```

`deduction_finder.py` returns:
```json
{
  "claimed_deductions": {"80C": 150000, "80D": 25000},
  "missed_deductions": [
    {"section": "NPS 80CCD(1B)", "potential_saving": 15600, "action": "Invest ₹50,000 in NPS Tier 1"}
  ],
  "total_potential_additional_savings": 15600
}
```

---

## Known Edge Cases and Constraints

**CAMS PDF formats vary by fund house.** Axis, HDFC, SBI MF all have slightly different statement layouts. The parser should attempt extraction by regex pattern first, then fall back to positional parsing. Log which method succeeded and update `directives/parse_cams_pdf.md` when new formats are encountered.

**XIRR can fail to converge** on very short transaction histories (under 6 months) or if all transactions are the same date. Handle with a try/except that falls back to simple CAGR and flags this to the user.

**AMFI holdings data for overlap detection** is fetched from `https://www.amfiindia.com/spages/NAVAll.txt` for NAV and from individual fund factsheets for holdings. This is free and public but may be slow — cache it with a 24-hour TTL in `.tmp/amfi_cache.json`.

**Groq rate limits** are approximately 30 requests/minute on free tier. Add a simple retry with 2-second backoff in `llm_client.py`. If retry fails twice, switch to Gemini Flash immediately.

**Form 16 PDFs are password-protected** in many cases. Use `pikepdf` to handle password removal if the user provides the password, or prompt the user to export an unlocked version. Document this in `directives/tax_regime_calculator.md`.

---

## Self-Annealing Loop

When something breaks, follow this sequence without skipping steps:

1. Read the full error message and stack trace — do not guess
2. Identify which execution script failed and why
3. Fix the script and run it in isolation with a test input
4. Once the script passes in isolation, re-run the full orchestrator flow
5. Update the directive for that script with a note about what failed and what fixed it
6. If the fix required a new dependency, add it to `requirements.txt`

The goal is that every failure makes the system more robust. A bug that happens twice is a process failure, not just a code failure.

---

## What Done Looks Like

**MF Portfolio X-Ray — complete when:**
- User can upload a CAMS PDF and receive XIRR, overlap score, expense ratio drag, benchmark comparison, and a 3-point rebalancing plan within 15 seconds
- All computed numbers are deterministic and match manual verification
- AI-generated explanation is readable by someone with no financial background
- User can ask follow-up questions in the chat interface and get contextually aware answers

**Tax Wizard — complete when:**
- User can input salary components (or upload Form 16) and receive old vs new regime comparison with exact rupee amounts
- All missed deductions are surfaced with specific action steps
- Numbers match CA-verified test cases for at least 3 sample inputs

**Demo ready when:**
- App runs locally with a single `make dev` command
- README has clear setup instructions with a sample CAMS PDF included for testing
- Live demo works end-to-end in under 2 minutes with a real uploaded file

---

## Environment Variables

```
GROQ_API_KEY=your_groq_key_here
GEMINI_API_KEY=your_gemini_key_here
FRONTEND_URL=http://localhost:5173
DEBUG=true
```

---

## Summary

You sit between human intent (directives) and deterministic execution (Python scripts). Read directives, make decisions, call tools in the right order using the parallel execution pattern, handle errors by self-annealing, and continuously improve the directive set.

Be pragmatic. Be reliable. Keep financial logic in Python and reasoning in the LLM. Self-anneal.