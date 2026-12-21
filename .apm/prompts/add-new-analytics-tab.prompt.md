---
description: "Add a new analytics tab with backend model, FastAPI endpoint, D3.js v7 charts, scope badges, panel summaries, and PDF export support."
---

# Add a New Analytics Tab

1. **Design (Sub-Agent: `financial-adviser`):** Define the financial metrics, domain rules, and actionable insights; verify alignment with `docs/DOMAIN_RULES.md`.
2. **Backend (Sub-Agent: `backend-architect`):**
   - Implement `build_<feature>(engine, ...)` in `app/deep_insights.py` (or `app/analytics.py`) using pure Python stdlib.
   - Expose `GET /api/<feature>` in `app/server.py` accepting `year`, `month`, `account`, `exclude_transfers`, `exclude_loans` where applicable.
3. **Frontend (Sub-Agent: `d3-ux-designer`):**
   - Add sidebar button under the right `.sidebar-group` and `<section id="tab-<name>" class="tab-panel">` in `app/static/index.html`.
   - Implement `window.render<Name>Tab()` in `app/static/deep_tabs.js` with D3.js v7 charts, tooltips, click-to-drilldown, and synchronous `state.isPrintMode` rendering.
   - Wire into `refreshActiveTab()` and `print_mode=1` in `app/static/app.js`.
   - Add plain-English descriptions to `_PANEL_SUMMARIES` and register any overall-data panels in `_OVERALL_PANEL_KEYS`.
4. **Verify (Sub-Agent: `qa-verifier`):** Run `py_compile`, `node --check`, headless Chrome DOM audit (`/?print_mode=1`), and live `GET /api/export-pdf`.
