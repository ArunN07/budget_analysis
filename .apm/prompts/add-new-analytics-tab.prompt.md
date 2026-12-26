---
description: "Add a new analytics tab with backend model, FastAPI endpoint, D3.js v7 charts, scope badges, panel guides, and PDF export support."
---

# Add a New Analytics Tab

1. **Design (Sub-Agent: `financial-adviser`):** Define the financial metrics, domain rules, and actionable insights; verify alignment with `docs/DOMAIN_RULES.md`.
2. **Backend (Sub-Agent: `backend-architect`):**
   - Implement `build_<feature>(engine, ...)` in the module that fits (`economics.py`, `predictive.py`, `clustering.py`, `purpose.py`, `deep_insights.py`, or `analytics.py`) using pure Python stdlib. Use `t.earned` / `t.spend` / `t.pillar`, `profile.has_tag()`, `engine.complete_months()`, and `profile.format_money()`; add no keyword lists or currency symbols. Every limit or assumption is a `Rule` in `app/rules.py`; single purchases are `t.once`; loans and their investments come from `engine.loan_links` and `build_emi_outlook()`; people are named with `profile.in_words()`.
   - Add tests with synthetic rows to `tests/test_metrics.py` or `tests/test_models.py`, and add the builder to `BUILDERS` there so that it is run on an empty ledger.
   - Add one note per panel to `app/advisor.py` (`n_<id>`) its figures to `app/panel_details.py` (`d_<id>`), and its problem and solution to `app/solutions/` (`s_<id>`).
   - Expose `GET /api/<feature>` in `app/server.py` accepting `year`, `month`, `account`, `exclude_transfers`, `exclude_loans` where applicable.
3. **Frontend (Sub-Agent: `d3-ux-designer`):**
   - Add sidebar button under the right `.sidebar-group` and `<section id="tab-<name>" class="tab-panel">` in `app/static/index.html`.
   - Implement `window.render<Name>Tab()` in a tab module such as `app/static/predict_tab.js` with D3.js v7 charts, tooltips, click-to-drilldown, and synchronous `state.isPrintMode` rendering.
   - Register it in `TAB_RENDERERS` in `app/static/app.js`. The full report uses the same list and follows the sidebar order. Update the number of pages in `tests/test_models.py`.
   - Add one solution for the page to `_pages()` in `app/goal.py`, so that the saved goal speaks there too.
   - Put inputs that are stored on the Settings page (a `Section` in `app/settings_api.py`), and link to them with a `set-link` button.
   - Add a guide per panel to `PANEL_GUIDE` (`panel_guide.js`), put the top figures in a `.card.kpi-card`, and register any overall-data panels in `_OVERALL_PANEL_KEYS`.
4. **Verify (Sub-Agent: `qa-verifier`):** Run the unit tests, `py_compile`, `node --check`, headless Chrome DOM audit (`/?print_mode=1`), and live `GET /api/export-pdf`.
