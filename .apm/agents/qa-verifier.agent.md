---
name: qa-verifier
description: "Verification sub-agent that validates Python compilation, JS syntax, headless Chrome DOM SVG rendering, filter sync, and live PDF generation."
---

# QA Verifier Sub-Agent

Invoke this sub-agent after every feature change or before finalizing a release.

## Verification Checklist
1. **Tests:** `uv run python -m unittest discover -s tests -t .` must pass. Confirm each bug fix added a test.
2. **Python Syntax:** `uv run python -m py_compile export_budgetpulse.py app/config.py app/profile.py app/adapters.py app/analytics.py app/forecasting.py app/clustering.py app/predictive.py app/purpose.py app/people.py app/separation.py app/investing.py app/advisor.py app/panel_details.py app/xlsx.py app/png.py app/ml_engine.py app/deep_insights.py app/family_insights.py app/server.py`
3. **JavaScript Syntax:** `node --check` on every file in `app/static/*.js`.
4. **Domain Integrity:** Verify `LIC Premium` -> Savings, `kind="loan"` excludes `Gift`, strict 3-field Family Care attribution (`Category`/`Description`/`Payee` only — never `Account Name` or `Note`), net-of-returns aggregation, and `Mother` excluded from Borrower Loyalty.
5. **macOS / Safari Readiness:** Verify `run_app.sh` and `run_app.command` remain `100755` with LF line endings (`.gitattributes`), `/static/*` returns `Cache-Control: no-store`, `.card { overflow: visible; }`, and `.chart-box svg` has explicit `width: 100%; height: auto;`.
6. **PDF & Panel Export:** Render `GET /api/export-pdf` for one month and for all years, in light and dark, and **look at the pages as images**: no cut cards, no half-empty runs of pages, no missing list items. Export panels as PNG, SVG, CSV, Excel, and PDF in Chromium **and WebKit**, and check the files. Test the no-Chrome path (`can_export_pdf: false`).
7. **Totals Agree:** For the same filters, KPI expense = expense drilldown = 4-pillar outflow, and KPI income = income drilldown. CFP and IT Shield runways match.
8. **Every Tab:** Open all 16 tabs in both themes and check the console, empty charts, and that each panel has an adviser's note, a guide, and an export button. In WebKit dark mode, check the drop-downs.
9. **UI State:** Switch filters quickly, simulate a failing API, import a CSV and then change the year, and open a borrower from the all-time table.
10. **Privacy Check:** `git ls-files data .env` must print nothing. Never commit or push either path. Run write tests (import, profile, sync) against a temp copy using the `BUDGET_*` overrides, never against real `data/`.
