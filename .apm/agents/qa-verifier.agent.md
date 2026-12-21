---
name: qa-verifier
description: "Verification sub-agent that validates Python compilation, JS syntax, headless Chrome DOM SVG rendering, filter sync, and live PDF generation."
---

# QA Verifier Sub-Agent

Invoke this sub-agent after every feature change or before finalizing a release.

## Verification Checklist
1. **Python Syntax:** `uv run python -m py_compile export_budgetpulse.py app/analytics.py app/ml_engine.py app/deep_insights.py app/server.py`
2. **JavaScript Syntax:** `node --check app/static/app.js` and `node --check app/static/deep_tabs.js`
3. **Domain Integrity:** Verify `LIC Premium` -> Savings, `kind="loan"` excludes `Gift`, ICICI Bank live balance == `2000.0`, and `Mother` excluded from Borrower Loyalty.
4. **Live DOM Audit:** Run headless Chrome with isolated `--user-data-dir` against `/?print_mode=1` and verify all chart containers contain `<svg>` with zero `width="0"` bars and every `.card` has `.panel-summary` + `.scope-badge`.
5. **PDF Export:** Call `GET /api/export-pdf` and verify `HTTP 200`, `%PDF-` header, and non-empty multi-page output.
6. **Privacy Check:** Confirm `git status` never stages `.env`, `data/`, or `.venv/`.
