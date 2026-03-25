# FinSight — AI Mutual Fund Portfolio Analyser

> Built for ET AI Hackathon 2026 · Problem Statement #9 — AI Money Mentor

FinSight gives every Indian retail investor access to institutional-grade portfolio intelligence. Upload your CAMS statement and get your true XIRR, fund overlap detection, expense ratio drag, benchmark comparison, peer fund ranking, and an AI-generated rebalancing plan — in under 15 seconds, completely free.

---

## The Problem

95% of Indian investors don't know if their mutual funds are actually making money. Financial advisors charge ₹25,000+ per year and serve only HNIs. Most retail investors are flying blind — holding overlapping funds, paying unnecessary fees, and never knowing how they compare against better-performing alternatives in the same category.

## The Solution

FinSight is a personal finance mentor powered by AI. Upload your CAMS/KFintech consolidated account statement PDF and get:

- **True XIRR** — your actual annualised return accounting for every SIP date and amount
- **Fund overlap detection** — which funds hold the same stocks (the hidden diversification killer)
- **Expense ratio drag** — exactly how much you're losing to fees vs a simple index fund
- **Nifty 50 benchmark comparison** — are you beating the market or lagging it?
- **NAV history charts** — visual growth curves for all your funds
- **Hypothetical simulator** — "if I had invested ₹10,000 on this date, I'd have ₹X today"
- **Peer comparison** — how your funds rank within their category against all alternatives
- **AI rebalancing plan** — 3 specific actions ranked by financial impact, in plain English
- **Tax Wizard** — old vs new regime comparison + missed deductions finder (upload Form 16)
- **Conversational Q&A** — ask follow-up questions about your own portfolio in plain language

---

## Architecture

FinSight uses a 3-layer DOE (Directive / Orchestrator / Executor) architecture that separates LLM reasoning from deterministic financial computation.

```
User uploads CAMS PDF
        ↓
Director Agent (one Groq call — classifies intent)
        ↓
Portfolio Orchestrator
        ↓
asyncio.gather() — runs in parallel:
  ├── parse_cams_pdf.py      (pdfplumber + regex)
  ├── compute_xirr.py        (pyxirr + CAGR fallback)
  ├── detect_overlap.py      (AMFI holdings + Jaccard)
  ├── compute_expense_drag.py (TER vs index baseline)
  ├── benchmark_comparison.py (yfinance Nifty 50)
  └── fund_comparison.py     (NAV history + peer rank)
        ↓
Intelligence Layer (Groq Llama 3.3 70B)
  ├── Analyst call  → structured JSON findings
  └── Narrator call → 350-word plain-English insight
        ↓
React Dashboard
```

**Key design principle:** LLMs are probabilistic — financial calculations must be deterministic. All computation happens in Python. The LLM only handles intent classification and insight generation.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18 + Vite 5 + Tailwind CSS |
| Backend | Python FastAPI + uvicorn |
| PDF parsing | pdfplumber + pikepdf |
| Financial computation | pyxirr + pandas + numpy |
| NAV data | AMFI public API + mfapi.in |
| Benchmark data | yfinance (NIFTYBEES.NS) |
| LLM — primary | Groq API (llama-3.3-70b-versatile) |
| LLM — fallback | Google Gemini 2.0 Flash |
| Retry logic | tenacity |
| UI design | Stitch (Anthropic) + Material Symbols |
| AI coding | Claude Code in Antigravity |

---

## Setup

### Prerequisites
- Python 3.10+
- Node.js 18+
- A CAMS or KFintech consolidated account statement PDF

### 1. Clone the repo

```bash
git clone https://github.com/AnshAggr1303/FinSight.git
cd FinSight
```

### 2. Set up Python environment

```bash
python -m venv venv
source venv/bin/activate        # Mac/Linux
venv\Scripts\activate           # Windows

pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and add your API keys:

```
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxx
GEMINI_API_KEY=your_gemini_key_here
```

Get your **Groq key** free at [console.groq.com](https://console.groq.com)
Get your **Gemini key** free at [aistudio.google.com](https://aistudio.google.com)

### 4. Install frontend dependencies

```bash
cd frontend
npm install
cd ..
```

### 5. Run both servers

Open two terminals:

```bash
# Terminal 1 — Backend
source venv/bin/activate
uvicorn api.main:app --reload --port 8000

# Terminal 2 — Frontend
cd frontend && npm run dev
```

Open [http://localhost:5173](http://localhost:5173)

---

## Using FinSight

1. Go to [http://localhost:5173](http://localhost:5173)
2. Drag your CAMS PDF onto the upload zone
3. Enter your PAN number as the PDF password (CAMS default)
4. Click **Analyse Portfolio →**
5. Watch the 6 executor agents run in parallel (~12 seconds)
6. Explore your Portfolio X-Ray, Fund Comparison, and Tax Wizard
7. Ask follow-up questions in **Ask FinSight**

### Getting your CAMS statement
1. Go to [camsonline.com](https://www.camsonline.com)
2. Investor Services → Statement of Account
3. Select **Detailed** statement (not Summary)
4. Set date range to **Since Inception**
5. Download the PDF (password is your PAN in uppercase)

---

## Project Structure

```
FinSight/
├── CLAUDE.md                    # Agent instructions (3-layer architecture)
├── requirements.txt
├── .env.example
├── directives/                  # Layer 1 — SOPs for each executor
│   ├── parse_cams_pdf.md
│   ├── compute_xirr.md
│   ├── detect_overlap.md
│   ├── compute_expense_drag.md
│   ├── benchmark_comparison.md
│   ├── fund_comparison.md
│   ├── tax_regime_calculator.md
│   ├── deduction_finder.md
│   └── generate_insight.md
├── execution/                   # Layer 3 — deterministic Python scripts
│   ├── parse_cams_pdf.py
│   ├── compute_xirr.py
│   ├── detect_overlap.py
│   ├── compute_expense_drag.py
│   ├── benchmark_comparison.py
│   ├── fund_comparison.py
│   ├── tax_regime_calculator.py
│   ├── deduction_finder.py
│   └── llm_client.py
├── orchestrator/                # Layer 2 — async coordination
│   ├── director.py
│   ├── portfolio_orchestrator.py
│   └── tax_orchestrator.py
├── api/                         # FastAPI app
│   ├── main.py
│   ├── session_store.py
│   └── routes/
│       ├── upload.py
│       └── chat.py
└── frontend/                    # React + Vite
    └── src/
        ├── App.jsx
        ├── api/client.js
        └── components/
            ├── Sidebar.jsx
            ├── FileUpload.jsx
            ├── ProcessingView.jsx
            ├── PortfolioDashboard.jsx
            ├── FundComparison.jsx
            ├── TaxSummary.jsx
            └── ChatInterface.jsx
```

---

## Impact Model

| Metric | Value | Assumption |
|---|---|---|
| Indians with demat accounts | 14 crore+ | SEBI 2024 data |
| Retail investors flying blind | ~95% | No financial plan |
| Average fee drag per investor | ₹1,400/yr | 1.18% TER on ₹1.2L avg portfolio |
| Potential savings per user/yr | ₹15,000–₹25,000 | Fee reduction + tax optimisation |
| Financial advisor cost replaced | ₹25,000/yr | Industry average for HNI advisory |

FinSight delivers HNI-grade portfolio intelligence to every retail investor for free, democratising financial advice at scale.

---

## Submission

**Hackathon:** ET AI Hackathon 2026
**Problem Statement:** #9 — AI Money Mentor (MF Portfolio X-Ray)
**Team:** Ansh Agrawal
**Built with:** Claude Code + Antigravity + Stitch (Anthropic tools)

---

## License

MIT