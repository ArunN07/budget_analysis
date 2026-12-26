---
name: qa-verifier
description: "Verification sub-agent that validates Python compilation, JS syntax, headless Chrome DOM SVG rendering, filter sync, and live PDF generation."
---

# QA Verifier Sub-Agent

Invoke this sub-agent after every feature change or before finalizing a release.

## Verification Checklist
1. **Tests:** `uv run python -m unittest discover -s tests -t .` must pass. Confirm each bug fix added a test.
2. **Python Syntax:** `uv run python -m compileall -q app export_budgetpulse.py`
3. **JavaScript Syntax:** `node --check` on every file in `app/static/*.js`.
4. **Domain Integrity:** Verify `LIC Premium` -> Savings, `kind="loan"` excludes `Gift`, strict 3-field Family Care attribution (`Category`/`Description`/`Payee` only — never `Account Name` or `Note`), net-of-returns aggregation, and `Mother` excluded from Borrower Loyalty.
5. **macOS / Safari Readiness:** Verify `run_app.sh` and `run_app.command` remain `100755` with LF line endings (`.gitattributes`), `/static/*` returns `Cache-Control: no-store`, `.card { overflow: visible; }`, and `.chart-box svg` has explicit `width: 100%; height: auto;`.
6. **PDF & Panel Export:** Render `GET /api/export-pdf` for one month and for all years, in light and dark, and **look at the pages as images**: no cut cards, no half-empty runs of pages, no missing list items. Export panels as PNG, SVG, CSV, Excel, and PDF in Chromium **and WebKit**, and check the files. Test the no-Chrome path (`can_export_pdf: false`).
7. **Totals Agree:** For the same filters, KPI expense = expense drilldown = 4-pillar outflow, and KPI income = income drilldown. CFP and IT Shield runways match.
8. **Every Tab:** Open all 18 pages and all parts of Settings in both themes and check the console, empty charts, and that each panel has an adviser's note, a guide, and an export button. In WebKit dark mode, check the drop-downs.
9. **UI State:** Switch filters quickly, simulate a failing API, load a file in Settings and then change the year, and open a borrower from the all-time table.
10. **Privacy Check:** `git ls-files data .env` must print nothing. Never commit or push either path. Run write tests (import, profile, sync) against a temp copy using the `BUDGET_*` overrides, never against real `data/`.
11. **Report Check:** In the full PDF, count the adviser's notes and compare them with `GET /api/advisor-notes`. Look at a page as a picture: an error during the layout leaves pages that are cut on the right.
12. **Settings Check:** Change one value in every part. There must be one `POST`, no page load, and the same row and scroll position. A wrong value must show its reason and change nothing. Then open another page and confirm that it uses the new value.
13. **Generic Check:** Run the app with a small ledger of an invented person: other loan names, no family, another currency. No text may mention something that this ledger does not contain. Add one large single purchase and confirm that no monthly figure or plan treats it as regular.
14. **Loan Check:** Add a loan and a purchase of the same amount on one day. The investment must rise by the full price. Spending, savings, forecasts, and the goal must not change by a single unit.
15. **People Check:** Rename a person in Settings. Every figure about that person must stay the same.
16. **Sync Check:** With a fake `sync`, start a sync, change the page, and confirm that the open page and a second window show the new data without a reload. Let it fail once and read the message.
