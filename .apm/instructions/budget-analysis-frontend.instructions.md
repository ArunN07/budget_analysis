---
description: "D3.js v7 visualization, UI/UX layout, scope highlighting, and PDF export standards for budget_analysis."
applyTo: "app/static/**"
---

# Budget Analysis Frontend & D3.js v7 Standards

## Bundled Local Assets (Zero External CDNs)
- Always load D3 from local `/static/vendor/d3.v7.min.js` and `/static/vendor/d3-sankey.min.js`. Never rely on external CDN links.
- Keep JS cleanly modular across `app.js` (core tabs, 7 drilldown charts, drawer, theme & PDF trigger), `deep_tabs.js` (Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, Scope Badges, Panel Summaries), `family_savings_tabs.js` (profile-driven Family Care tab, Week-of-Month & 24M Utilization, IT Job Uncertainty Shield), `generic_import.js` (Generic CSV Column Mapper & Data Source/Currency modal), and `panel_export.js` (per-panel PNG/SVG/CSV/Excel/Direct PDF export + automatic 3-state Asc ▲ / Desc ▼ / Initial column sorting on every table).
- **MacBook / Safari Compatibility:** Always sync `--topbar-h` dynamically via `ResizeObserver` so `.sidebar` never sits behind a wrapped `.topbar` on 13"/14" MacBooks; keep `-webkit-backdrop-filter`, `.card { min-width: 0; overflow-x: clip; }`, `.grid-2` `minmax(min(400px, 100%), 1fr)`, and `.chart-box svg { display: block; width: 100%; max-width: 100%; height: auto; }`.
- Always bootstrap via `window.addEventListener("DOMContentLoaded", () => init())` so all modular scripts are loaded before `init()` executes.

## UX & Layout Rules
- **Theme:** Supports **Obsidian Dark** (`data-theme="dark"`, default) and **Light** (`data-theme="light"`) via topbar `#btn-theme` toggle, persisted in `localStorage["bp_theme"]`, with anti-flash `<head>` boot script, CSS-variable tokens, and Light-mode D3 SVG contrast remapping.
- **Dynamic Currency:** `fmtINR()` and `fmtCompact()` dynamically read `state.currency` (`INR ₹` `k/L/Cr` vs `USD/EUR/GBP` `k/M/B`) hydrated from `/api/meta`.
- **Default Scope:** Automatically select the **latest Year** and **latest available Month** on load (unless `?print_mode=1` URL params override them). Keep `#filter-month` dynamically synced to `#filter-year` via `months_by_year`.
- **Navigation:** 13 tabs in docked collapsible left sidebar (`<body class="sidebar-open">`) grouped into `Core Analytics`, `Advisory & ML`, and `Purpose & Explore` (includes `Family Care & Support`).
- **Top-Right Actions:** Keep `Transaction Ledger`, `Export Full PDF`, `Smart Sync`, `Full Sync`, `Rebuild Metadata & Profile`, `Import Generic CSV`, and `Data Source & Currency` inside the `⚙` settings dropdown (and `#btn-theme` beside `⚙`).
- **Drilldown Tab:** Maintain two independent stacked panels (`Expense Drilldown` and `Income Drilldown`, class `.drill-card`) supporting all 7 D3 chart styles (`Donut`, `Pie`, `Bar`, `Treemap`, **2-layer `Sunburst`**, `Circle Pack`, `Icicle`) with uniform drillable **`Other (N) ›`** grouping (`groupNodeWithOther(focusNode, 10)`) and `drill_viz` + `drill_inc_viz` preserved in PDF export.
- **Per-Panel Export & Universal Table Sorting (`panel_export.js`):** Every `.card-header` gets a compact down-arrow SVG icon button (`class="exp-ico"`, hidden in `@media print`) aligned via 2-row flex order (`Title[1] · Scope[2] · Export[3]` on Row 1; `.card-hint[10]` / `.controls[11]` on Row 2) — always query `svg:not(.exp-ico)` when exporting charts, and keep `.card { overflow: visible; }` so Safari never clips dropdowns. Offers PNG (2× HiDPI), SVG, Full CSV, Excel (`.xls`), and **Direct Panel / Full-Table PDF** (`POST /api/export-panel-pdf`, no browser print dialog). Every `<table>` header supports **3-state column sorting** (Click 1: Ascending `▲` → Click 2: Descending `▼` → Click 3: Initial order `⇅`, preserving pinned summary/footer rows). Active table sort order is preserved in **all** exports — per-panel CSV/Excel/Direct PDF (`sortMatrixRows` with clean headers stripped of `⇅▲▼`) AND whole-page Full PDF (`table_sorts=<id>:<col>:<dir>` forwarded to `GET /api/export-pdf` and replayed via `applyTableSortsFromUrl()`).
- **Family Aggregated Summary Default:** `#fam-agg-ex-loans` (`Exclude Loan To / Loan From`) is **checked by default** and synced to CSV/Excel/PDF exports.

## Mandatory Panel Metadata
- **Scope Highlighting:** Every `.card` must be tagged by `updateScopeBadges()` as either `is-filtered` (sky-blue top border + live `Filtered: ...` badge) or `is-overall` (indigo top border + `Overall Data` badge).
- **Plain-English Summary:** Every `.card` must have a `.panel-summary` footer explaining what the panel represents.
- **Zero Overlapping Labels:** Use `drawWrappedLegend()` for multi-item legends and pixel-aware X-axis tick spacing; keep Sunburst arc labels gated on tangential & radial clearance.

## PDF Export Rules (`?print_mode=1` & `@media print`)
- When `state.isPrintMode === true`, skip all D3 transitions and set final `d` / `width` attributes synchronously; cull sub-pixel Sunburst micro-arcs (`< 0.004 rad`) and truncate **every** `.tab-panel table` to top 20 sorted rows via `truncateAllTablesForFullPdf(20)` (after `applyTableSortsFromUrl()`, preserving pinned summary rows; full unclipped tables export via per-panel `Full Table PDF (Direct)` / CSV / Excel).
- **Full Rows On-Screen & Individual Table Exports:** Always load **100% of rows** into every table during interactive page browsing and export **100% of rows** (respecting active sort order & filters) in individual panel CSV / Excel / Direct Full-Table PDF exports. Truncate tables to **20 rows** ONLY during whole-dashboard Full PDF (`?print_mode=1` via `truncateAllTablesForFullPdf(20)`).
- Multi-visualization cards (chart + table side-by-side) automatically receive individual `.sub-exp-bar` down-arrow export icons above each `.chart-box` and `.table-wrap`.
- Use `@page { size: A4 landscape; margin: 7mm; }` with theme-aware CSS variables (`?theme=dark|light`), `break-before: page` per `.tab-panel` (except `#tab-overview`), `.drill-card + .drill-card { break-before: page; }` (no orphan headings), side-by-side `.drill-split`, and compact A4 SVG height caps (`2.15in` in `.grid-2`, `2.35in` full-width, `5.1in` in `.drill-split`).
