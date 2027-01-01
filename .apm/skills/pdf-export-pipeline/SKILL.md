---
name: pdf-export-pipeline
description: "Generate the paginated A4 Landscape full report, single-page (tab) PDF and PNG, and per-panel exports (A4 PDF and PNG with notes, SVG, CSV, formatted Excel .xlsx) on Windows, macOS, and Linux, with a browser-print fallback when no Chrome-family browser is installed."
---

# PDF & Per-Panel Export Pipeline Skill

## 1. Full Report (`GET /api/export-pdf`)
1. The server opens `/?print_mode=1&...` in headless Chrome, Edge, Brave, or Chromium. `BUDGET_BROWSER_PATH` overrides the search.
2. `init()` renders every entry of `TAB_RENDERERS` once per entry of `CHART_SIZES` (`renderAtEverySize()`), then applies `table_sorts`, cuts tables to `export_table_rows` (default 20), and loads the adviser's notes.
3. `composePrintPages()` (`app/static/print_layout.js`) packs cards onto sheets, enlarges the charts until each sheet is full, then adds page numbers and the contents list.
4. `_render_pdf()` returns as soon as the file ends with `%%EOF`, then stops the browser.

**Packing rules**
- Cards stay whole. If the next block does not fit, a later one from the same section fills the gap, or the charts on the sheet use a smaller drawing.
- **Filling a sheet:** `growCharts()` swaps in taller drawings of the same chart, smallest first, while the sheet still fits. `growBlocks()` then enlarges whole blocks slightly. Charts are redrawn, never stretched, so their text keeps its size.
- **Equal sizes:** charts side by side always grow together. Panels that are compared with each other, such as Expense Share and Income Share, carry the same `data-match` in `index.html`: `equalizeMatches()` gives them one size, and if one has a sheet to itself, so does the other. Use the same `chartH()` value for both.
- Two panels side by side that are too tall for one sheet are separated, and each gets the full width. In PDF reports, a table already cut to `export_table_rows` loses a few more (`trimRows()`) instead of continuing on a nearly empty sheet; panel PNG exports keep up to the full configured `export_table_rows`.
- A block slightly taller than a sheet is scaled down. A much taller list or table continues in a "(continued)" card.
- A chapter starts on the current sheet only if its title, key figures, and first panel fit. The cover sheet is the exception.

**Pitfalls that have already happened**
- Scaling before measuring makes blocks report 80% of their height, and pages overflow.
- `transform: scale()` on a sheet: Chrome cuts the sheet at its unscaled height, so the bottom third disappears. Use `zoom`.
- Anything wider than the paper makes Chrome shrink every page.
- A failed shrink attempt must restore the previous sizes, not the original ones. A failed split must put the moved rows back: 11 of 12 adviser steps were once missing from the PDF.
- A script error while composing still produces a PDF, but with sheets that are cut off. Look at the pages.
- Only a rendered PDF shows clipping. DOM measurements looked correct while charts were missing, so always look at the pages.

## 2. One Page (`Export Page PDF` in the top bar, `app/static/page_export.js`)
- **PDF:** `GET /api/export-pdf?tab=<tab>` uses the same composer with one section. Whole-page PNG export is disabled (`GET /api/export-page-png` requires `panel=<id>` and returns HTTP 400 without it).
- `view` (JSON) carries choices made inside the tab: drilldown path, filter pills, search text, and check boxes. A new control that changes a tab must be added to `PILL_GROUPS` or `INPUTS`, or the export will not match the screen.
- **Never measure the page in one browser run and draw it in another.** Text wrapped differently and the last card was cut off. `_render_png()` draws on a canvas that is taller than the page and `trim_bottom()` (`app/png.py`) removes the empty rows. If content reaches the bottom of the canvas, it draws again at a smaller scale.
- Only the header of a sorted column shows its arrow on these pages and in the full report.
- Tables show up to `export_table_rows` (default 20, configurable in Settings → Rules and Words → Exports), as in the full report and panel PNG exports. Without a Chrome-family browser the PDF opens through the print window.

## 3. One Panel (`panel_export.js`)
- **PDF and PNG:** the same endpoints with `tab=<tab>&panel=<element id>`. `isolatePanel()` gives the card the full width before it is drawn. `part=true` exports one chart of a card that has several, with the notes of the card.
- A panel uses `PANEL_SHEET`, a narrower sheet than the report, so everything prints larger. The PNG has the same A4 landscape shape and is longer only when the content needs it.
- **Key figures:** each page has one `.kpi-card`. Its menu exports all figures at once as PDF, PNG, SVG, CSV, or Excel.
- **A card that is only a table** uses `POST /api/export-panel-pdf` (`{ title, subtitle, body_html, theme, as_html }`), because it needs every row over many pages. `body_html` is the table and its notes exactly as they stand on the page, and the server adds `styles.css`, so colours, bold text, labels, and the sort arrow match the screen. Never rebuild the table from its text. If the result is two pages, the server tries once at a smaller size. Keep the Content-Security-Policy in that template: `body_html` contains imported data.

## 4. SVG, CSV, and Excel
- `composeSvg()` draws the title, the scope, **every** chart or figure in the card, and the wrapped notes. The PNG is made from it when there is no Chrome-family browser.
- Excel files come from `POST /api/export-table-xlsx` (`app/xlsx.py`): coloured header, borders, shaded rows, filter buttons. `looksOf()` reads the colour, bold, italic, and background of every cell in the light theme, because a sheet is white. Excel cannot colour the background of single words, so a label colours its whole cell. The old HTML-based `.xls` could not be opened by Apple Numbers.
- A label that only decorates another value, such as "used", gets `data-not-in-sheet`: Excel and CSV leave it out, PDF and PNG keep it. A label that is the value of its column stays.
- A cell over several columns is followed by empty cells (`perColumn()`), or the cells after it move to the left.
- Raise the `?v=` tag in `index.html` after a change, or an open browser keeps the old script.
- Cards with several visuals also get one export button per visual. Exports keep the active sort order and contain all rows.
- An empty table or a failure must show a message, never do nothing.

## 5. macOS
- Safari blocks windows opened after an `await`, reads blob URLs late (keep them for 60 seconds), and may fire `onload` before an SVG can be drawn (use `img.decode()`).
- `/api/meta` returns `can_export_pdf`. When it is false, the report opens in a window with a print button.

## 6. Verification
- Render one month and all years, in light and dark, and **view the pages as images**.
- Export every tab as PDF and PNG. A PNG must end with an even margin below the last card.
- Export every panel in every format in Chromium, Firefox, and WebKit (Playwright) and check the files, not only the clicks. CSV files and the `looks` for Excel must be the same in all three.
- Repeat the table PDF with `state.canExportPdf = false` to see the page that a computer without a Chrome-family browser prints.
- Open a sample of the `.xlsx` files in Excel.
