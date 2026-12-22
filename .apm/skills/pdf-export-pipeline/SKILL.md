---
name: pdf-export-pipeline
description: "Generate theme-aware A4 Landscape vector PDFs across all 13 tabs AND direct per-panel exports (PNG 2x, SVG, Full CSV, Excel .xls, Direct Panel/Full-Table PDF) via headless Chrome/Edge."
---

# PDF & Per-Panel Export Pipeline Skill

## 1. Full Dashboard PDF (`app/server.py` -> `GET /api/export-pdf`)
- Discover Chrome, Edge, Brave, or Chromium across macOS (`/Applications/*.app/...`), Windows (`C:\Program Files\...`), and Linux (`which`).
- Run `asyncio.create_subprocess_exec` (never blocking the uvicorn loop so Chrome can fetch `/api/*` concurrently from the same server).
- Forward `theme=dark|light`, `drill_viz`, `drill_inc_viz`, and `table_sorts` (`<tableId>:<col>:<dir>,...`, replayed via `applyTableSortsFromUrl()`) to `/?print_mode=1&...`.
- Always pass:
  - `--headless=new --disable-gpu --no-sandbox --disable-extensions`
  - `--user-data-dir=<temp_profile>` (prevents conflict with the user's open Chrome window on Windows)
  - `--window-size=1540,1000 --virtual-time-budget=4500 --no-pdf-header-footer`
- Use `tempfile.TemporaryDirectory(ignore_cleanup_errors=True)` to prevent Windows file-handle release `PermissionError`s.

## 2. Direct Per-Panel & Full-Table PDF (`app/server.py` -> `POST /api/export-panel-pdf`)
- Never use `window.print()` (avoids browser Save-as-PDF dialog).
- Accepts `{ title, subtitle, body_html, summary, theme, landscape }` and renders a clean self-contained A4 Landscape (`A4 landscape`, `0.35in` margin) HTML document via Headless Chrome/Edge in ~2–3s, returning a direct `.pdf` download (`Content-Disposition: attachment`).
- Includes full Dark/Light `:root` CSS variables and styles for `.issue-card` (`.critical`/`.high`/`.medium`/`.low`), `.sev-tag`, `.pill`, `.badge`, `.diag-layout`, `.pillar-bar`, `.grid-2`, `.insight-grid`, and `.table-wrap` (`max-height: none`), plus repeating `<thead>` and alternating row shading for full tables.
- **Zero Chart Overflow:** Always set `preserveAspectRatio="xMidYMid meet"` in `cloneThemedSvg()` and style `.body svg` with `max-width: 100%; max-height: 5.4in; width: auto; height: auto; margin: 0 auto;` (`4.2in` inside `.grid-2`) so both wide and tall/square SVGs fit cleanly on 1 A4 Landscape page.
- **Zero UI Noise on Rich/Mixed Cards:** In `panel_export.js`, clone rich/multi-viz cards cleanly, strip `.card-header`, `.panel-summary`, `.panel-exp-wrap`, `.sub-exp-bar`, `.controls`, `.viz-pills`, `.sort-ico`, `button`, and `input`, and replace each `<svg>` with its themed inline clone.

## 3. Per-Panel Export UI (`app/static/panel_export.js`)
- Auto-attaches a `↓ Export` dropdown to every `.card-header` across all 13 tabs (hidden in `@media print`).
- **Chart Panels (SVG):** `Chart PNG (2× HiDPI)` (computed theme styles + card bg inlined onto 2× canvas), `Chart SVG (Vector)`, and `Panel PDF (Direct)`.
- **Table Panels (`<table>`):** `Table CSV (Full Data)` (UTF-8 BOM for `₹`/`$`/`€` in Excel), `Table Excel (.xls)`, and `Full Table PDF (Direct)` — all preserve active 3-state column sort order (`sortMatrixRows`) with sort icons stripped from headers, and export 100% of filtered rows.

## 4. Print CSS (`app/static/styles.css`)
- Use `@page { size: A4 landscape; margin: 7mm; }` with theme-aware CSS variables (`var(--bg)`, `var(--card)`, `var(--text)`).
- Hide `.topbar`, `.sidebar`, `.settings-menu`, `.slider-bar`, `.viz-pills`, `.drawer`, `.modal-box`, `.panel-exp-wrap`, `.d3-tooltip`.
- Prevent orphan headings & split charts: `break-before: page` per `.tab-panel` (except `#tab-overview`), `.drill-card + .drill-card { break-before: page; }`, `break-after: avoid` on `.print-section-title` & `.kpi-grid`, `break-inside: avoid` on `.card` & `.grid-2`, `th { position: static !important; }` (prevents Chrome sticky `thead` from covering top table rows in PDF), and compact A4 SVG height caps (`2.15in` in `.grid-2`, `2.35in` full-width, `5.1in` in side-by-side `.drill-split`).
- In Full PDF (`?print_mode=1`), cull sub-pixel Sunburst arcs (`< 0.004 rad`), apply `?table_sorts=` to the **full** dataset, and then truncate **every** `.tab-panel table` to top 20 sorted rows via `truncateAllTablesForFullPdf(20)`. Interactive page browsing and per-panel exports (**Full CSV**, **Excel `.xls`**, **Full Table PDF (Direct)**) always load and export **100% of rows**, with individual `.sub-exp-bar` down-arrow icons on multi-visualization cards.
