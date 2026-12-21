---
description: "D3.js v7 visualization, UI/UX layout, scope highlighting, and PDF export standards for budget_analysis."
applyTo: "app/static/**"
---

# Budget Analysis Frontend & D3.js v7 Standards

## Bundled Local Assets (Zero External CDNs)
- Always load D3 from local `/static/vendor/d3.v7.min.js` and `/static/vendor/d3-sankey.min.js`. Never rely on external CDN links.
- Keep `app.js` (core tabs, drilldown, drawer, PDF trigger) and `deep_tabs.js` (Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, Scope Badges, Panel Summaries) modular.
- Always bootstrap via `window.addEventListener("DOMContentLoaded", () => init())` so `deep_tabs.js` is fully loaded before `init()` executes.

## UX & Layout Rules
- **Theme:** Obsidian Dark Fintech palette (`--bg: #090e1a`, `--card: #111827`, `--border: #1f2d47`, emerald `#10b981`, sky `#38bdf8`, amber `#f59e0b`, coral `#f43f5e`, indigo `#818cf8`).
- **Default Scope:** Automatically select the **latest Year** and **latest available Month** on load (unless `?print_mode=1` URL params override them). Keep `#filter-month` dynamically synced to `#filter-year` via `months_by_year`.
- **Navigation:** Docked collapsible left sidebar (`<body class="sidebar-open">`) grouped into `Core Analytics`, `Advisory & ML`, and `Purpose & Explore`. Keep sidebar open across tab switches; user can unslide via `☰` / `×`.
- **Top-Right Actions:** Keep `Transaction Ledger`, `Export Full PDF`, `Smart Sync`, and `Full Sync` inside the `⚙` settings dropdown.
- **Drilldown Tab:** Maintain two independent stacked panels (`Expense Drilldown` and `Income Drilldown`) supporting all 7 D3 chart styles (`Donut`, `Pie`, `Bar`, `Treemap`, `Sunburst` [full-panel 600px+], `Circle Pack`, `Icicle`) through `Category -> Description -> Payee -> Note`.

## Mandatory Panel Metadata
- **Scope Highlighting:** Every `.card` must be tagged by `updateScopeBadges()` as either `is-filtered` (sky-blue top border + live `Filtered: ...` badge) or `is-overall` (indigo top border + `Overall Data` badge).
- **Plain-English Summary:** Every `.card` must have a `.panel-summary` footer explaining what the panel represents.

## PDF Export Rules (`?print_mode=1` & `@media print`)
- When `state.isPrintMode === true`, skip all D3 transitions and set final `d` / `width` attributes synchronously (no `width="0"` bars or mid-tween arcs).
- Keep `@page { size: 16in 10.5in; margin: 0; }` with edge-to-edge `#090e1a` dark obsidian theme so the PDF is an exact replica of the screen with zero white borders and unclipped tables (`max-height: none`).
