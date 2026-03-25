# Directive: parse_cams_pdf

## Goal
Extract all mutual fund transactions and a portfolio summary from a CAMS or KFintech consolidated account statement PDF.

## Script
`execution/parse_cams_pdf.py`

## Inputs
- `pdf_path` (str): Absolute path to the uploaded PDF file.
- `password` (str, optional): PDF password if the file is encrypted.

## Expected Output
```json
{
  "status": "success",
  "fund_count": 6,
  "transactions": [
    {"date": "2023-01-05", "fund": "Axis Bluechip Fund", "type": "purchase", "amount": 5000, "nav": 42.31, "units": 118.2}
  ],
  "summary": {
    "total_invested": 180000,
    "current_value": 214500,
    "date_range": ["2022-01-01", "2025-03-15"]
  }
}
```

On failure:
```json
{"status": "error", "message": "...reason..."}
```

## Parsing Strategy (in order of priority)
1. **Regex extraction** — try named patterns for CAMS and KFintech formats first (fastest, most reliable for known layouts).
2. **Positional / table extraction** — fall back to `pdfplumber` table detection if regex yields < 3 transactions.
3. Log which method succeeded (`extraction_method: "regex"` or `"positional"`) in the output for debugging.

## Transaction Types to Capture
- `purchase` — SIP or lump-sum buy
- `redemption` — full or partial sell
- `switch_in` / `switch_out` — fund-to-fund switches
- `dividend` — dividend payout (not reinvestment)
- `dividend_reinvestment` — dividend reinvested as units

## Known Edge Cases
- **HDFC MF statements** include a "Folio No." line before each fund block; skip it or use it as a fund-block delimiter.
- **Axis MF statements** sometimes use "DD-MMM-YYYY" date format (e.g., 05-Jan-2023) instead of "DD/MM/YYYY".
- **SBI MF statements** may repeat the fund name on every transaction row rather than grouping — handle both grouped and flat layouts.
- **Multi-page PDFs**: the parser must concatenate all pages before running regex.
- **Zero-unit transactions**: Some statements include ₹0 dividend lines — filter these out.
- **Negative units on redemption**: Store as positive `units` with `type: "redemption"`.

## Output Notes
- All dates must be normalized to ISO 8601 (`YYYY-MM-DD`).
- `amount` is always positive rupees (INR).
- `current_value` in summary is the last stated market value row; if not present, set to `null`.
- `total_invested` = sum of all purchase amounts minus redemptions.

## Password-Protected PDFs

When `--password` is supplied, the script uses **pikepdf** to decrypt the PDF into a temporary file
under `.tmp/` before handing it to pdfplumber. The temp file is always deleted in a `finally` block,
even if parsing fails.

**Why pikepdf instead of pdfplumber's built-in password kwarg:**
pdfplumber's password support is inconsistent across PDF encryption schemes (RC4 vs AES-256).
pikepdf reliably handles all common encryption types and outputs a clean, unencrypted PDF that
pdfplumber can parse without issue.

**Usage:**
```bash
python execution/parse_cams_pdf.py --pdf statement.pdf --password YourPassword --pretty
```

**Edge case — wrong password:** pikepdf raises `pikepdf.PasswordError`; the script catches it and
returns `{"status": "error", "message": "Could not unlock PDF with provided password: ..."}`.

**Edge case — Form 16 PDFs:** Often AES-256 encrypted. pikepdf handles this correctly.
User may need to export an unlocked version if password is unknown (the password is typically
PAN number + DOB, e.g., `ABCDE1234F01011990`).

## Failures to Document Here
*(Update this section when new edge cases are encountered in production)*
