---
name: qa-verifier
description: "Verification sub-agent that validates Python compilation, JS syntax, headless Chrome DOM SVG rendering, filter sync, and live PDF generation."
---

# QA Verifier Sub-Agent

Invoke this sub-agent after every feature change or before finalizing a release.

## Verification Checklist
1. **Python Syntax:** `uv run python -m py_compile export_budgetpulse.py app/config.py app/profile.py app/adapters.py app/analytics.py app/ml_engine.py app/deep_insights.py app/family_insights.py app/server.py`
2. **JavaScript Syntax:** `node --check` on `app/static/app.js`, `deep_tabs.js`, `family_savings_tabs.js`, `generic_import.js`, and `panel_export.js`.
3. **Domain Integrity:** Verify `LIC Premium` -> Savings, `kind="loan"` excludes `Gift`, strict 3-field Family Care attribution (`Category`/`Description`/`Payee` only — never `Account Name` or `Note`), net-of-returns aggregation, and `Mother` excluded from Borrower Loyalty.
4. **macOS / Safari Readiness:** Verify `run_app.sh` and `run_app.command` remain `100755` with LF line endings (`.gitattributes`), `/static/*` returns `Cache-Control: no-store`, `.card { overflow: visible; }`, and `.chart-box svg` has explicit `width: 100%; height: auto;`.
5. **PDF & Panel Export:** Call `GET /api/export-pdf?theme=dark` / `light` and `POST /api/export-panel-pdf`, verifying `HTTP 200`, `%PDF-` header, and A4 Landscape output.
6. **Privacy Check:** Confirm `git status` never stages `.env` or `.venv/` (note: `data/` push is intentionally enabled by user).
