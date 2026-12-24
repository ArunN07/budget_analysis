---
name: d3-drilldown-visualizations
description: "Build interactive, offline-bundled D3.js v7 visualizations with 4-level Category -> Description -> Payee -> Note drilldown, scope badges, panel guides, and print-mode synchronous rendering."
---

# D3.js v7 Drilldown Visualization Skill

## Core Patterns
- Use locally bundled `/static/vendor/d3.v7.min.js` and `/static/vendor/d3-sankey.min.js`.
- Use shared helpers from `app/static/app.js`: `fmtINR`, `fmtCompact`, `showTip`, `hideTip`, `escapeHtml`, `openDrawer`, `jumpToCategoryDrilldown`, `PALETTE`, `chartH`, `logTicks`, `spreadLabels`, `donutLegend`; and from `predict_tab.js`: `vizCanvas`, `label`, `wrapLegend`.
- Every drilldown chart follows **`Category -> Description -> Payee -> Note -> Transactions`** (no dead-end `Other` buckets; wrap tail slices in `makeOtherGroupNode`).
- Always check `state.isPrintMode`: when `true`, render final SVG attributes (`d`, `width`) synchronously with **zero** `.transition()` so headless Chrome PDF captures never snapshot mid-animation.

## Checklist When Adding Any New Panel
- [ ] Add `<div class="card">` with `<div class="card-header"><h2 class="card-title">...</h2>...</div>`.
- [ ] Give the chart or table an id and add a matching note in `app/advisor.py` (`chart-foo` → `n_chart_foo`) and a solution in `app/solutions/` (`s_chart_foo`).
- [ ] Put the legend inside the SVG, wrap **every** height in `chartH()` (exports draw the chart at nine heights to fill A4), and avoid filters and gradients.
- [ ] Add an entry with three parts to `PANEL_GUIDE` in `app/static/panel_guide.js`, and a `d_chart_foo` method with the figures in `app/panel_details.py`.
- [ ] If the panel uses overall multi-year/live data (not the Year/Month dropdown), add its title prefix to `_OVERALL_PANEL_KEYS` so it gets the indigo `Overall Data` badge; otherwise it automatically receives the sky-blue `Filtered: ...` badge.
- [ ] If the card combines all-time and filtered sections, add it to `_MIXED_PANEL_KEYS` instead.
- [ ] Support click-to-drilldown into `openDrawer(...)` or `jumpToCategoryDrilldown(...)`; all-time panels must pass `{ ...ALL_TIME, ... }`.
- [ ] Wrap every data value in `escapeHtml()`, including attributes, and let `guardedRender()` handle errors.
