---
name: d3-drilldown-visualizations
description: "Build interactive, offline-bundled D3.js v7 visualizations with 4-level Category -> Description -> Payee -> Note drilldown, scope badges, panel summaries, and print-mode synchronous rendering."
---

# D3.js v7 Drilldown Visualization Skill

## Core Patterns
- Use locally bundled `/static/vendor/d3.v7.min.js` and `/static/vendor/d3-sankey.min.js`.
- Use shared helpers from `app/static/app.js`: `fmtINR`, `fmtCompact`, `showTip`, `hideTip`, `escapeHtml`, `openDrawer`, `jumpToCategoryDrilldown`, `PALETTE`.
- Every drilldown chart follows **`Category -> Description -> Payee -> Note -> Transactions`** (no dead-end `Other` buckets; wrap tail slices in `makeOtherGroupNode`).
- Always check `state.isPrintMode`: when `true`, render final SVG attributes (`d`, `width`) synchronously with **zero** `.transition()` so headless Chrome PDF captures never snapshot mid-animation.

## Checklist When Adding Any New Panel
- [ ] Add `<div class="card">` with `<div class="card-header"><h2 class="card-title">...</h2>...</div>`.
- [ ] Register the title prefix in `_PANEL_SUMMARIES` inside `app/static/deep_tabs.js`.
- [ ] If the panel uses overall multi-year/live data (not the Year/Month dropdown), add its title prefix to `_OVERALL_PANEL_KEYS` so it gets the indigo `Overall Data` badge; otherwise it automatically receives the sky-blue `Filtered: ...` badge.
- [ ] Support click-to-drilldown into `openDrawer(...)` or `jumpToCategoryDrilldown(...)`.
