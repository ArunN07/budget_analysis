---
description: "D3.js v7 visualization, UI/UX layout, scope highlighting, and PDF export standards for budget_analysis."
applyTo: "app/static/**"
---

# Budget Analysis Frontend & D3.js v7 Standards

## Bundled Local Assets (Zero External CDNs)
- Always load D3 from local `/static/vendor/d3.v7.min.js` and `/static/vendor/d3-sankey.min.js`. Never rely on external CDN links.
- Keep JS cleanly modular across `app.js` (core tabs, 7 drilldown charts, drawer, theme & PDF trigger), `deep_tabs.js` (Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, Scope Badges), `family_savings_tabs.js` (profile-driven Family Care tab, Week-of-Month & 24M Utilization, Job Uncertainty Shield), `settings_tab.js` (Settings page: menu, saving, loans, debts with people, investments, payments, rules, people), `setup_tab.js` (its parts for data, categories, and accounts), `session.js` (loaded first; goes to the sign-in page on HTTP 401, and signs out), `data_refresh.js` (sync progress and redraw), `economics_tab.js` (Economist's View), `ml_lab_tab.js` (ML Lab), `loan_terms.js` (Loan Tracker), `goal_tab.js` (Goal Planner, its form in Settings, and the goal strip on every page), `predict_tab.js` (Predictions tab, loan outlook, adviser plan, gap bridge, and the shared helpers `vizCanvas()`, `label()`, `wrapLegend()`), `purpose_tabs.js` (values, purpose, life chapters, Circle of Care), `separation_tab.js` (Life Since the Separation, `renderStepCards()`), `investing_tab.js` (Investment Review), `advisor_notes.js` (the note on every panel), `panel_guide.js` (the fixed explanation on every panel), `print_layout.js` (A4 composer for the report, a page, or a panel), `page_export.js` (`Export Page PDF`: the current tab as PDF), and `panel_export.js` (per-panel exports + 3-state column sorting on every table).
- **MacBook / Safari Compatibility:** Always sync `--topbar-h` dynamically via `ResizeObserver` so `.sidebar` never sits behind a wrapped `.topbar` on 13"/14" MacBooks; keep `-webkit-backdrop-filter`, `.card { min-width: 0; overflow-x: clip; }`, `.grid-2` `minmax(min(400px, 100%), 1fr)`, and `.chart-box svg { display: block; width: 100%; max-width: 100%; height: auto; }`.
- Always bootstrap via `window.addEventListener("DOMContentLoaded", () => init())` so all modular scripts are loaded before `init()` executes.

## UX & Layout Rules
- **Theme:** Supports **Obsidian Dark** (`data-theme="dark"`, default) and **Light** (`data-theme="light"`) via topbar `#btn-theme` toggle, persisted in `localStorage["bp_theme"]`, with anti-flash `<head>` boot script, CSS-variable tokens, and Light-mode D3 SVG contrast remapping.
- **Dynamic Currency:** `fmtINR()` and `fmtCompact()` dynamically read `state.currency` (`INR ₹` `k/L/Cr` vs `USD/EUR/GBP` `k/M/B`) hydrated from `/api/meta`.
- **Default Scope:** Open on the latest **complete** month from `/api/meta` (`default_year`, `default_month`), unless `?print_mode=1` URL params override it. Label the current month `(in progress)`. Rebuild filters only through `renderFilterOptions(meta)`, which reads `state.monthsByYear`; never capture months in a closure, because imports and syncs change them.
- **Navigation:** 19 pages plus `Settings` in docked collapsible left sidebar (`<body class="sidebar-open">`) grouped into `Core Analytics`, `Advisory & ML`, `Purpose & Explore`, and `Setup` (includes `Family Care & Support`).
- **Top-Right Actions:** Keep `Transaction Ledger`, `Export Full PDF`, `Smart Sync`, `Full Sync`, `Rebuild Metadata & Profile`, and `Settings` inside the `⚙` settings dropdown (and `#btn-theme` beside `⚙`).
- **Drilldown Tab:** Maintain two independent stacked panels (`Expense Drilldown` and `Income Drilldown`, class `.drill-card`) supporting all 7 D3 chart styles (`Donut`, `Pie`, `Bar`, `Treemap`, **2-layer `Sunburst`**, `Circle Pack`, `Icicle`) with uniform drillable **`Other (N) ›`** grouping (`groupNodeWithOther(focusNode, 10)`) and `drill_viz` + `drill_inc_viz` preserved in PDF export.
- **Per-Panel Export & Universal Table Sorting (`panel_export.js`):** Every `.card-header` gets a compact down-arrow SVG icon button (`class="exp-ico"`, hidden in `@media print`) aligned via 2-row flex order (`Title[1] · Scope[2] · Export[3]` on Row 1; `.card-hint[10]` / `.controls[11]` on Row 2) — always query `svg:not(.exp-ico)` when exporting charts, and keep `.card { overflow: visible; }` so Safari never clips dropdowns. Offers **PDF and PNG as an A4 landscape page** with the chart, the adviser's note, and the guide (`GET /api/export-pdf` and `GET /api/export-page-png` with `panel=<id>`), SVG, Full CSV, and Excel (`.xlsx`, built by the server). A card that is only a table uses `POST /api/export-panel-pdf`, which prints every row: send the table and its notes as they stand on the page, because the server adds `styles.css`. So style tables only with classes in `styles.css` or inline, never with a style sheet that the export does not know. The top figures of a page sit in one `.card.kpi-card` ("Key Figures: …"), so one menu exports all of them at once. Every `<table>` header supports **3-state column sorting** (Click 1: Ascending `▲` → Click 2: Descending `▼` → Click 3: Initial order `⇅`, preserving pinned summary/footer rows). Active table sort order is preserved in **all** exports — per-panel CSV/Excel/Direct PDF (they read the rows in the order on the page) AND whole-page Full PDF (`table_sorts=<id>:<col>:<dir>` forwarded to `GET /api/export-pdf` and replayed via `applyTableSortsFromUrl()`). PDFs and PNGs show `▲` or `▼` in the header of the sorted column; CSV and Excel headers have no arrows. Put `data-not-in-sheet` on a label that only decorates another value ("used"): CSV and Excel leave it out. A label that is the value of its column stays. If a file has more columns than the page, describe it in `FULL_ROWS`.
- **Family Aggregated Summary Default:** `#fam-agg-ex-loans` (`Exclude Loan To / Loan From`) is **checked by default** and synced to CSV/Excel/PDF exports.

## Adviser's Notes (Every Panel)
- Notes come from `GET /api/advisor-notes`, keyed by the element id of a chart, table, or text block. `renderAdvisorNotes()` places each one in the nearest `.card`. A new panel needs a method in `app/advisor.py` named after its id: `chart-foo-bar` → `n_chart_foo_bar`.
- A note has five parts: **Adviser's note** (the insight), **In detail** (the figures behind it, `d_chart_foo_bar` in `app/panel_details.py`), **Problem** or **No problem here**, **Solution** (numbered steps), and **What it brings**. The last three come from `s_chart_foo_bar` in `app/solutions/`. **Next step** appears only when there is no solution, for example with less than a year of data.
- Keep every line of a note a direct child `<div>`: the PNG, PDF, and report exports copy a note line by line.
- Notes load after the panels. `holdAdvisorNotes()` keeps their place so that the page does not jump under the pointer. If they fail, the panels must still show.

## Charts That Work in Safari and in Exports
- Use solid fills with opacity. Do not use SVG filters, gradients, `foreignObject`, or blend modes: Safari, PNG export, and PDF render them differently.
- A chart must be readable on its own once exported, so put the legend or labels **inside the SVG** (`wrapLegend()`, `donutLegend()`, `spreadLabels()`), not only in HTML around it. Size donuts with `donutRadius()`: a plain `min(w, h) / 2` pushes the legend out when an export draws the chart taller.
- Wrap chart heights in `chartH(px)`. It draws the chart shorter in the full report so that text keeps its size.
- Log axes use `logTicks(x)`; D3's default ticks collide once labels carry a currency symbol.
- One month cannot show a trend. Time-series panels use `trendFor(ov, id)` (the 24 months up to the selection, with the rest faded) and set `card.dataset.scopeNote` so that the badge says what is shown.

## New Data Without a Manual Refresh
- Whoever changes data or settings calls `showNewData(meta)`. It updates the filters and redraws the open page. `keepPeriod: true` keeps the chosen month.
- Start a sync with `startSync(full)`. It follows `/api/sync/status`, survives lost connections, and picks up a running sync after a reload. Never wait for a sync inside one request.
- `data_version` in `/api/meta` changes with every reload. A window that comes back compares it and redraws.
- `refreshActiveTab()` resolves when the panels are drawn; the notes follow on their own. Change pages only through `openTab()`.
- Pages in `pages_off` and `setup` are removed before a report is laid out, both the section and its menu button. After a layout change, check that the full report has every note and that nothing is cut at the right edge.
- An export button that sits beside a chart in a grid needs its own row (`.drill-split > .sub-exp-bar`), or it pushes the chart into the next column.
- **Goal strip:** `renderGoalStrips()` puts one `.goal-strip` at the top of each page, also in reports. Its text comes from `_pages()` in `app/goal.py`. A new page needs an entry there.
- **Inputs that recalculate** save on change, never replace a field while it has the focus, and ignore answers to older requests (`goalTurn`). Values that only exist in an input need a `.only-paper` text for paper and `data-value` on the cell for CSV and Excel. Do not use `type="month"`: Safari and Firefox show a plain text field.
- **All forms are on the Settings page.** Do not add an input that stores something to another page. Link to the right part with `<button class="set-link" data-settings="loans">`; exports hide it. Choices that only change the view (a drop-down above a chart, a category to look at) stay with their panel.
- **Saving must not reload or jump.** In `settings_tab.js`, `save(part, change)` posts one change after the other, and `tell()` or `act()` writes the result next to the control. Other files use `window.settingsKit`. Update only what changed, so that the focus and the scroll position stay. Other pages redraw when they are opened, because `data_version` changed. Never call `location.reload()` or `showNewData()` after a setting. A filter, the theme, the side menu, and the window size call `redrawCharts()`, which leaves Settings alone.
- **People:** show `memberLabel(name)`, never the raw name from a member list.
- Settings cards use `.setup-card`, not `.card`: they are forms and have no export, badge, or note.
- Reflection columns (`.purpose-cols > div`, including **Looking Back, Gently** with `.sep-col-changed`, `.sep-col-held`, `.sep-col-apart`) render as `.advisor-note`-style bordered panels with left accent borders and subtle theme-aware tinted backgrounds.

## Data Loading & Safety
- **Render through `guardedRender()`** (`refreshActiveTab()` already does). It aborts the previous render so slow responses cannot overwrite newer filters, and shows the `#load-error` banner on failure. Register new tabs in `TAB_RENDERERS`; print mode renders the same list. Do not catch `apiGet()` errors inside a render function.
- **Escape every data value with `escapeHtml()`** in HTML text and in attributes such as `data-*`. Imported CSVs are untrusted. Do not escape values passed to `.text()` or `textContent`.
- **Drawer scope must match its panel.** `openDrawer()` applies the top-bar period, so panels built on full history must spread `...ALL_TIME`. For borrowers pass `counterparty` (payee, or description when the payee is blank), not `payee`.
- Show API failures with `readError(res)`. Keep "Load more" paging in the ledger drawer.
- Never write a currency symbol in HTML or JS text; use `fmtINR()` / `fmtCompact()`.

## Mandatory Panel Metadata
- **Scope Highlighting:** Every `.card` must be tagged by `updateScopeBadges()` as either `is-filtered` (sky-blue top border + live `Filtered: ...` badge) or `is-overall` (indigo top border + `Overall Data` badge). A card that mixes both belongs in `_MIXED_PANEL_KEYS`.
- **Guide:** every `.card` needs an entry in `PANEL_GUIDE` (`panel_guide.js`), keyed by the id of its chart, table, or text block: `[What it shows, How to read it, Why it matters]`. It describes the panel, not the data, so it must be true for every filter. Figures belong in the adviser's note. A test fails when a card has no guide or no note.
- **Top figures** always go in a `.card.kpi-card`, never loose on the page. Otherwise they have no export, no note, and no guide.
- **Zero Overlapping Labels:** Use `drawWrappedLegend()` for multi-item legends and pixel-aware X-axis tick spacing; keep Sunburst arc labels gated on tangential & radial clearance.

## Exports and Printing
- **Full report (`?print_mode=1`):** `composePrintPages()` in `print_layout.js` packs whole cards onto fixed A4 landscape sheets. Do not add CSS page breaks. `print_report.css` holds its styles and applies on screen too, so what is measured is what is printed.
  - Sheets are laid out at 1400px and scaled once with `zoom` **after** packing. Do not use `transform`: scaled blocks report scaled heights, and Chrome cuts a transformed sheet at the page edge.
  - Every rule that changes columns needs a fixed version in `print_report.css`, because narrow-screen media queries match the paper width.
- **Forms inside a panel** use the class `purpose-picker`, which exports hide. Every tab in `TAB_RENDERERS` is part of the full report.
- **One page (`Export Page PDF`):** print mode with `tab=<name>` (PDF only; whole-page PNG is disabled). Build report links with `reportQuery()`. If you add a control inside a tab, register it in `page_export.js` so that exports show the same view.
- **Printing the current tab (Ctrl+P / Cmd+P):** `print_screen.css`. The report removes this stylesheet.
- When `state.isPrintMode === true`, skip all D3 transitions. Tables in Full PDF, Page PDF, and panel PNG exports are cut to the configured `export_table_rows` setting (`truncateAllTablesForFullPdf(state.exportTableRows)`, default 20, configurable under Settings → Rules and Words → Exports); per-panel PDF, CSV, and Excel exports always contain 100% of rows.
- **Safari form controls:** `select` needs `appearance: none` and its own arrow. Otherwise Safari draws a white box, which is unreadable in dark mode.
- **Safari:** open windows during the click, not after an `await`; keep blob URLs alive with `downloadBlob()`; use `img.decode()` before drawing an SVG on a canvas.
- **No Chrome-family browser (`state.canExportPdf === false`):** the full report opens in a new window with a print button, a panel PDF opens the same way, a table PDF opens as a printable page (`as_html`), and PNG and SVG are drawn in the browser by `composeSvg()` with the same text.
- Exported titles and hints pass through `paperText()`, which removes "Click…" wording.
