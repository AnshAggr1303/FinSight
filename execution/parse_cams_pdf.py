"""
parse_cams_pdf.py
-----------------
Layer 3 executor: parse a CAMS / KFintech consolidated account statement PDF
and return a clean JSON payload for the orchestrator.

Contract (success):
{
  "status": "success",
  "fund_count": <int>,
  "extraction_method": "regex" | "positional",
  "transactions": [
    {"date": "YYYY-MM-DD", "fund": <str>, "type": <str>, "amount": <float>, "nav": <float>, "units": <float>}
  ],
  "summary": {
    "total_invested": <float>,
    "current_value": <float|null>,
    "date_range": ["YYYY-MM-DD", "YYYY-MM-DD"]
  }
}

Contract (failure):
{
  "status": "error",
  "message": <str>
}

Run standalone:
  python execution/parse_cams_pdf.py --pdf path/to/statement.pdf [--password abc123]
"""

import re
import json
import argparse
import sys
import tempfile
import os
from datetime import datetime
from pathlib import Path

import pdfplumber
import pikepdf

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Regex for date formats seen in CAMS/KFintech statements
_DATE_PATTERNS = [
    # DD-Mon-YYYY  e.g. 05-Jan-2023  (Axis, some HDFC)
    (r"\b(\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{4})\b", "%d-%b-%Y"),
    # DD/MM/YYYY  e.g. 05/01/2023  (CAMS standard)
    (r"\b(\d{2}/\d{2}/\d{4})\b", "%d/%m/%Y"),
    # DD-MM-YYYY  e.g. 05-01-2023  (KFintech)
    (r"\b(\d{2}-\d{2}-\d{4})\b", "%d-%m-%Y"),
]

# Map description keywords → canonical transaction type
_TYPE_MAP = [
    (r"switch[\s-]*in",          "switch_in"),
    (r"switch[\s-]*out",         "switch_out"),
    (r"dividend\s+reinvest",     "dividend_reinvestment"),
    (r"dividend",                "dividend"),
    (r"redemption|redeem|sale",  "redemption"),
    (r"purchase|sip|lumpsum|buy|investment|allot", "purchase"),
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(raw: str) -> str | None:
    """Try all known date formats; return ISO YYYY-MM-DD or None."""
    raw = raw.strip()
    for _, fmt in _DATE_PATTERNS:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _classify_type(description: str) -> str:
    desc = description.lower()
    for pattern, txn_type in _TYPE_MAP:
        if re.search(pattern, desc, re.IGNORECASE):
            return txn_type
    return "purchase"  # safe default


def _clean_amount(raw: str) -> float | None:
    """Strip currency symbols, commas, parentheses; return float or None."""
    cleaned = re.sub(r"[₹,\s]", "", raw)
    cleaned = cleaned.replace("(", "-").replace(")", "")
    try:
        return abs(float(cleaned))  # always store positive
    except ValueError:
        return None


def _unlock_pdf(pdf_path: str, password: str) -> str:
    """
    Use pikepdf to decrypt a password-protected PDF into a temp file under .tmp/.
    Returns the path to the unlocked temp file (caller must delete it).
    """
    tmp_dir = Path(__file__).resolve().parent.parent / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf", dir=tmp_dir)
    os.close(fd)
    with pikepdf.open(pdf_path, password=password) as pdf:
        pdf.save(tmp_path)
    return tmp_path


def _extract_text(pdf_path: str) -> str:
    """Open PDF, return concatenated text from all pages."""
    with pdfplumber.open(pdf_path) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    return "\n".join(pages)


# ---------------------------------------------------------------------------
# Strategy 1: Regex extraction
# ---------------------------------------------------------------------------

# CAMS/KFintech transaction line pattern (anchored to end of line):
#   DATE  DESCRIPTION  AMOUNT  UNITS  NAV  BALANCE_UNITS
# e.g.:
#   16-Apr-2024  Purchase Systematic-BSE - Instalment No - 29/1000  999.95  13.194  75.7907  487.372
#   29-Jan-2025  *Redemption - ELECTRONIC PAYMENT-BSE...  (5,000.00)  (154.609)  32.34  656.775
#
# AMOUNT and UNITS may be parenthesized for redemptions; NAV and BALANCE are always positive.
_NUM = r"(?:[\d,]+\.\d+|\([\d,]+\.\d+\))"  # plain or (parenthesized) decimal
_CAMS_TXN_RE = re.compile(
    r"^(?P<raw_date>\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{4}|\d{2}[\/\-]\d{2}[\/\-]\d{4})"
    r"\s+(?P<description>.+?)\s+"
    rf"(?P<amount>{_NUM})\s+(?P<units>{_NUM})\s+(?P<nav>[\d,]+\.\d+)\s+[\d,]+\.\d+\s*$",
    re.IGNORECASE,
)

# Scheme-code header line — e.g. "B66Y-Aditya Birla Sun Life PSU Equity Fund Direct-Growth ... - ISIN: INF..."
# or "166ISDGG-quant Infrastructure Fund - Direct Plan Growth - ISIN: INF..."
_SCHEME_HEADER_RE = re.compile(
    r"^[A-Z0-9]+-(?P<fund>.+?)\s*-\s*ISIN:",
    re.IGNORECASE,
)

# KFintech folio header: "Fund Name  -  Folio: XXXX"
_KFIN_HEADER_RE = re.compile(
    r"(?P<fund>[A-Z][A-Za-z\s\(\)\-&]+(?:Fund|Scheme|Plan|Option)[\w\s\-]*)\s*[-–]\s*Folio",
    re.IGNORECASE,
)

# Current market value line
_MARKET_VALUE_RE = re.compile(
    r"(?:market\s+value|valuation|current\s+value)[^\d]*([\d,]+\.\d+)",
    re.IGNORECASE,
)

# Noise suffixes to strip from scheme names
_SCHEME_NOISE_RE = re.compile(
    r"\s*\((?:Non-Demat|Demat|formerly[^)]*)\)\s*",
    re.IGNORECASE,
)


def _regex_parse(text: str) -> list[dict]:
    """
    Walk through the PDF text, track the current scheme name,
    and extract transaction rows using the CAMS_TXN_RE pattern.
    """
    transactions: list[dict] = []
    current_fund: str | None = None

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        # Priority 1: scheme-code header (most reliable scheme name source)
        m = _SCHEME_HEADER_RE.match(line)
        if m:
            raw = m.group("fund")
            cleaned = _SCHEME_NOISE_RE.sub(" ", raw).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            if len(cleaned) > 5:
                current_fund = cleaned
                continue

        # Priority 2: KFintech folio-prefixed header
        m = _KFIN_HEADER_RE.search(line)
        if m:
            candidate = m.group("fund").strip()
            if len(candidate) > 10 and "folio" not in candidate.lower():
                current_fund = candidate
                continue

        if current_fund is None:
            continue

        # Try to match a transaction row
        m = _CAMS_TXN_RE.match(line)
        if m:
            iso_date = _parse_date(m.group("raw_date"))
            if iso_date is None:
                continue

            amount = _clean_amount(m.group("amount"))
            if amount is None or amount == 0.0:
                continue  # filter zero-amount rows (e.g. ₹0 dividends)

            nav = _clean_amount(m.group("nav"))
            units = _clean_amount(m.group("units"))

            transactions.append(
                {
                    "date": iso_date,
                    "fund": current_fund,
                    "type": _classify_type(m.group("description")),
                    "amount": amount,
                    "nav": nav,
                    "units": units,
                }
            )

    return transactions


# ---------------------------------------------------------------------------
# Strategy 2: Positional / table extraction (pdfplumber tables)
# ---------------------------------------------------------------------------

def _positional_parse(pdf_path: str) -> list[dict]:
    """
    Use pdfplumber's table extraction as a fallback.
    Walks every table on every page, identifies columns by header keywords,
    and builds the transaction list.
    """
    transactions: list[dict] = []

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables()
            for table in tables:
                if not table or len(table) < 2:
                    continue

                header_row = [str(c).lower().strip() if c else "" for c in table[0]]

                # Identify column indices from header keywords
                col = _identify_columns(header_row)
                if col is None:
                    continue

                current_fund: str | None = None
                for row in table[1:]:
                    if row is None:
                        continue

                    cells = [str(c).strip() if c else "" for c in row]

                    # Detect fund-name rows (all-text row spanning the table)
                    if _is_fund_header_row(cells):
                        current_fund = cells[0]
                        continue

                    if current_fund is None or col["date"] >= len(cells):
                        continue

                    iso_date = _parse_date(cells[col["date"]])
                    if iso_date is None:
                        continue

                    amount_raw = cells[col["amount"]] if col["amount"] < len(cells) else ""
                    amount = _clean_amount(amount_raw)
                    if amount is None or amount == 0.0:
                        continue

                    nav_raw = cells[col["nav"]] if col["nav"] < len(cells) else ""
                    nav = _clean_amount(nav_raw)

                    units_raw = cells[col["units"]] if col["units"] < len(cells) else ""
                    units = _clean_amount(units_raw)

                    description = cells[col["desc"]] if col["desc"] < len(cells) else ""

                    transactions.append(
                        {
                            "date": iso_date,
                            "fund": current_fund,
                            "type": _classify_type(description),
                            "amount": amount,
                            "nav": nav,
                            "units": units,
                        }
                    )

    return transactions


def _identify_columns(header: list[str]) -> dict | None:
    """
    Given a list of lowercased header strings, return a dict mapping
    logical column names to indices. Returns None if it doesn't look
    like a transaction table.
    """
    col_map = {}
    for i, h in enumerate(header):
        if re.search(r"date", h):
            col_map.setdefault("date", i)
        elif re.search(r"description|narration|particulars|type", h):
            col_map.setdefault("desc", i)
        elif re.search(r"amount|debit|credit|value", h):
            col_map.setdefault("amount", i)
        elif re.search(r"\bnav\b|price", h):
            col_map.setdefault("nav", i)
        elif re.search(r"unit", h):
            col_map.setdefault("units", i)

    required = {"date", "amount"}
    if not required.issubset(col_map):
        return None

    # Fill missing optional columns with a safe out-of-bounds index
    col_map.setdefault("desc", 999)
    col_map.setdefault("nav", 999)
    col_map.setdefault("units", 999)
    return col_map


def _is_fund_header_row(cells: list[str]) -> bool:
    """Heuristic: a row whose first cell contains a fund-like name and the rest are empty."""
    if not cells:
        return False
    first = cells[0]
    rest_empty = all(c == "" for c in cells[1:])
    looks_like_fund = (
        len(first) > 10
        and re.search(r"fund|scheme|plan|option|etf|fof", first, re.IGNORECASE) is not None
    )
    return looks_like_fund and rest_empty


# ---------------------------------------------------------------------------
# Summary computation
# ---------------------------------------------------------------------------

def _build_summary(transactions: list[dict], text: str) -> dict:
    purchases = [t for t in transactions if t["type"] in ("purchase", "switch_in", "dividend_reinvestment")]
    redemptions = [t for t in transactions if t["type"] in ("redemption", "switch_out")]

    total_invested = sum(t["amount"] for t in purchases) - sum(t["amount"] for t in redemptions)

    # Try to extract stated current/market value from the raw text.
    # Strategy 1: Portfolio summary "Total  <cost>  <market>" line (most accurate).
    # Strategy 2: Fall back to the first "Market Value on ..." line.
    current_value: float | None = None
    total_line_match = re.search(
        r"^Total\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)",
        text,
        re.MULTILINE,
    )
    if total_line_match:
        current_value = _clean_amount(total_line_match.group(2))
    else:
        mv_match = _MARKET_VALUE_RE.search(text)
        if mv_match:
            current_value = _clean_amount(mv_match.group(1))

    dates = sorted(t["date"] for t in transactions if t["date"])
    date_range = [dates[0], dates[-1]] if len(dates) >= 2 else (dates if dates else [])

    return {
        "total_invested": round(total_invested, 2),
        "current_value": round(current_value, 2) if current_value else None,
        "date_range": date_range,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def parse_cams_pdf(pdf_path: str, password: str | None = None) -> dict:
    """
    Parse a CAMS/KFintech PDF statement.

    Args:
        pdf_path: Path to the PDF file.
        password: Optional decryption password.

    Returns:
        Dict matching the parse_cams_pdf contract defined in CLAUDE.md.
    """
    path = Path(pdf_path)
    if not path.exists():
        return {"status": "error", "message": f"File not found: {pdf_path}"}
    if path.suffix.lower() != ".pdf":
        return {"status": "error", "message": "File must be a PDF (.pdf extension required)"}

    # If password-protected, unlock to a temp file first so pdfplumber
    # receives a plain, unencrypted PDF (avoids pdfplumber password quirks).
    working_path = pdf_path
    tmp_unlocked: str | None = None
    if password:
        try:
            tmp_unlocked = _unlock_pdf(pdf_path, password)
            working_path = tmp_unlocked
        except Exception as exc:
            return {"status": "error", "message": f"Could not unlock PDF with provided password: {exc}"}

    try:
        try:
            text = _extract_text(working_path)
        except Exception as exc:
            return {"status": "error", "message": f"Could not open PDF: {exc}"}

        if not text.strip():
            return {"status": "error", "message": "PDF appears to be empty or image-only (no extractable text)"}

        # Strategy 1: regex
        transactions = _regex_parse(text)
        extraction_method = "regex"

        # Strategy 2: positional fallback
        if len(transactions) < 3:
            try:
                transactions = _positional_parse(working_path)
                extraction_method = "positional"
            except Exception as exc:
                return {"status": "error", "message": f"Positional parsing failed: {exc}"}

    finally:
        # Always remove the temp unlocked file, even if parsing raised an exception
        if tmp_unlocked and os.path.exists(tmp_unlocked):
            os.remove(tmp_unlocked)

    if not transactions:
        return {
            "status": "error",
            "message": (
                "No transactions found. The PDF may be image-based, password-protected, "
                "or in an unrecognised format. Please export a text-based CAMS/KFintech statement."
            ),
        }

    funds = list({t["fund"] for t in transactions})
    summary = _build_summary(transactions, text)

    return {
        "status": "success",
        "fund_count": len(funds),
        "extraction_method": extraction_method,
        "transactions": transactions,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# CLI runner (for standalone testing)
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Parse a CAMS/KFintech PDF statement and print JSON output."
    )
    parser.add_argument("--pdf", required=True, help="Path to the PDF file")
    parser.add_argument("--password", default=None, help="PDF password (if encrypted)")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    parser.add_argument(
        "--output",
        default=".tmp/parsed_transactions/output.json",
        help="Path to save JSON output (default: .tmp/parsed_transactions/output.json)",
    )
    args = parser.parse_args()

    result = parse_cams_pdf(args.pdf, args.password)
    indent = 2 if args.pretty else None
    print(json.dumps(result, indent=indent))

    if result["status"] == "success" and args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2))

    sys.exit(0 if result["status"] == "success" else 1)


if __name__ == "__main__":
    _cli()
