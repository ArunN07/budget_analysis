# System Architecture — BudgetPulse Analytics & Forecasting

## High-Level Component Architecture

```mermaid
flowchart TB
    subgraph Source["External Data Source"]
        BP["BudgetPulse.com (CakePHP / PHP 5.4)<br/>/users/login · /accounts · /tools/export_submit"]
    end

    subgraph Sync["Smart Sync Layer (export_budgetpulse.py)"]
        SYNC["Smart / Full Sync CLI<br/>requests (macOS/Linux) · SSPI fallback (Win Proxy)"]
        CACHE[("data/accounts/<id>.csv<br/>Per-Account Cache")]
        BAL[("data/account_initial_balances.csv")]
        FULL[("data/budgetpulse_full_export.csv")]
    end

    subgraph Backend["Analytics & ML Backend (FastAPI · Port 8050)"]
        ENG["BudgetEngine (app/analytics.py)<br/>In-Memory Ledger & Global Filters"]
        MLE["Models (forecasting · predictive · clustering · purpose · ml_engine)<br/>Tested forecasts · Early warnings · Clusters · Values · Credit Health"]
        ADV["Adviser (app/advisor.py)<br/>A note for every panel · 12-step plan · Gap bridge"]
        DEEP["Deep Insights (app/deep_insights.py)<br/>CFP Advisory · Loan ML · Pros/Cons · EQ · Coach · Time-Series"]
        SRV["FastAPI Server (app/server.py)<br/>REST Endpoints + /api/sync + exports"]
    end

    subgraph Frontend["Presentation & Export Layer"]
        SPA["16-Tab D3.js v7 SPA (Offline Vendor D3)<br/>Docked Sidebar · Scope Badges · Panel Guides"]
        PDF["Headless Chrome / Edge (--user-data-dir)<br/>Paginated A4 Landscape Report"]
    end

    BP -->|1. Fetch /accounts| SYNC
    BP -->|2. Export Changed Accounts| SYNC
    SYNC --> BAL
    SYNC --> CACHE --> FULL
    BAL --> ENG
    FULL --> ENG
    ENG --> MLE --> SRV
    ENG --> DEEP --> SRV
    MLE --> ADV --> SRV
    DEEP --> ADV
    SRV <-->|JSON / REST| SPA
    SRV -->|/?print_mode=1| PDF
```

## Smart Sync & PDF Export Sequence

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as D3.js Dashboard
    participant API as FastAPI Server
    participant BP as BudgetPulse.com
    participant Chrome as Headless Chrome

    User->>UI: Click ⚙ → Smart Sync
    UI->>API: POST /api/sync?full=false
    API->>BP: Login + GET /accounts
    BP-->>API: Live Opening & Current Balances
    API->>API: Pick stale accounts (balance changed, recent activity, or cache > 7 days)
    loop Each Stale Account (into a staging folder)
        API->>BP: POST /tools/export_submit (account=<id>, transaction=expense)
        BP-->>API: Per-Account Expense CSV
        API->>BP: POST /tools/export_submit (account=<id>, transaction=income)
        BP-->>API: Per-Account Income CSV
    end
    API->>API: Validate all files, swap them in, merge, save balances last, engine.reload()
    API-->>UI: {updated_accounts, elapsed_sec, meta}
    UI->>API: Refresh Active Tab + ML Models

    User->>UI: Click ⚙ → Export Full PDF
    UI->>API: GET /api/export-pdf?theme=dark|light&year=...&month=...
    API->>Chrome: Launch --headless=new --user-data-dir=<tmp>
    Chrome->>API: GET /?print_mode=1&theme=dark|light + all /api/* endpoints
    API-->>Chrome: Live JSON & Offline D3 v7 Assets
    Chrome->>Chrome: Render all tabs, pack cards onto A4 sheets
    Chrome-->>API: Paginated PDF (Active Theme)
    API-->>UI: Download budgetpulse_report_YYYY-MM-DD.pdf
```

## Directory Layout

| Path | Responsibility |
|---|---|
| `export_budgetpulse.py` | Smart & Full sync CLI (`budget-export`); CakePHP auth, per-account split `expense` + `income` export, Windows SSPI fallback, balance extraction, CSV merging |
| `config.json` + `app/config.py` | Centralized path configuration (data dir, profile, imported CSV, BudgetPulse export & balances) with `.env` / environment variable overrides |
| `app/profile.py` | Externalized `FinanceProfile` (currency/locale presets, taxonomy, family members, savings targets & isolated data-source switching) |
| `app/adapters.py` | Pluggable Generic CSV adapter (`inspect_csv`, `normalize_csv_to_canonical`) supporting single signed or split Debit/Credit bank statements → `data/imported_ledger.csv` |
| `app/analytics.py` | `BudgetEngine`: CSV loader, profile-driven classification & dynamic account synthesis, global filter engine, 4-level drilldown tree, 4-pillar buckets, daily/heatmap/D3 gallery data |
| `app/forecasting.py` | Eight competing forecasts, rolling back-tests, blending, and Monte Carlo from real forecast errors. Every panel uses this one forecast |
| `app/predictive.py` | Month landing, bill calendar, unusual payments, spending eras, lending recovery, month risk, EMI outlook, set-aside amounts |
| `app/clustering.py` | K-means++ with a silhouette-chosen number of groups; payee segments |
| `app/people.py` | Balances with people, running instalment plans, and payments passed on for others |
| `app/separation.py` | Life before and after a date: areas, health per person, case costs, letter, steps, and the notes of that page |
| `app/investing.py` | Investment review: returns (XIRR), habits, mistakes, repair plan, and the notes of that page |
| `app/purpose.py` | Values, life chapters and spiral, money EQ, purpose reflection, family outlook |
| `app/advisor.py` | A note for every panel, the ranked plan, and the gap bridge |
| `app/panel_details.py` | The figures behind each note ("In detail") |
| `app/xlsx.py` | Small `.xlsx` writer for formatted tables |
| `app/png.py` | Trims the empty space below page screenshots |
| `app/ml_engine.py` | Month and category clusters, correlations, health diagnosis, Credit Card Health, Debt Loyalty & Luxury Audit |
| `app/deep_insights.py` | Loan Utilization ML, Category Pros & Cons (A/B/C), EQ/Values/Purpose, Self-Improvement Coach, Time-Series Signals (Rolling 12M, Depletion Curve, Momentum), CFP Wealth Advisory |
| `app/family_insights.py` | Verifiable Family Care & Support Evidence (Shwetha, Mother, Father, Shared Family), Week-of-Month & 24M Income Utilization Patterns, and IT Job Uncertainty Savings Shield |
| `app/server.py` | FastAPI app (`budget-app`), REST endpoints, live `/api/sync`, generic `/api/profile` & `/api/import/*`, and theme-aware headless Chrome/Edge `/api/export-pdf` |
| `app/static/vendor/` | Offline-bundled `d3.v7.min.js` and `d3-sankey.min.js` (zero external CDN dependencies) |
| `app/static/index.html` | 16-tab SPA with Light/Dark theme switch, docked collapsible left sidebar, top-right `⚙` action menu, Generic CSV modal, and slide-over Transaction Ledger drawer |
| `app/static/styles.css` | Obsidian Dark & Crisp Light themes (CSS variables + Light SVG contrast remapping) |
| `app/static/print_report.css`, `print_screen.css` | Full report sheets, and Ctrl+P / Cmd+P of the current tab |
| `app/static/app.js` | Core state, theme persistence, dynamic currency formatting, filter sync, drawer, PDF trigger, and D3 renderers for Tabs 1–6 & Gallery |
| `app/static/deep_tabs.js` | D3 renderers for Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, plus automatic Scope Badges |
| `app/static/family_savings_tabs.js` | D3 renderers for Family Care & Support Evidence tab, Monthly Utilization Pattern charts (`tab-buckets`), and IT Job Uncertainty Shield charts (`tab-coach`) |
| `app/static/predict_tab.js` | Predictions tab, EMI and lending outlook, adviser plan, gap bridge, and shared drawing helpers |
| `app/static/separation_tab.js` | Life Since the Separation, plus shared step cards and private profile saving |
| `app/static/investing_tab.js` | Investment Review |
| `app/static/purpose_tabs.js` | Purpose reflection, values, life chapters and spiral, Circle of Care, Care Outlook |
| `app/static/advisor_notes.js` | Places the adviser's note on every panel |
| `app/static/panel_guide.js` | What each panel shows, how to read it, and why it matters |
| `app/static/print_layout.js` | Fills A4 sheets for the full report, one page, or one panel |
| `app/static/page_export.js` | `Export Page`: the current tab as PDF or PNG |
| `app/static/generic_import.js` | Isolated Generic CSV Import column-mapper & Data Source / Currency switcher modal controller |
| `app/static/panel_export.js` | Per-panel `↓ Export` menu on every `.card` (A4 PDF and PNG / SVG / CSV / formatted Excel) + automatic 3-state column sorting (`Asc ▲` → `Desc ▼` → `Initial ⇅`) on all tables |
| `tests/` | Regression tests on synthetic data (adapter, metrics, models and advice, exports, sync against a fake server, server guards) |
| `run_app.*` | Cross-platform launchers: `run_app.ps1` / `run_app.bat` (Windows), `run_app.sh` / `run_app.command` (macOS/Linux) |
| `apm.yml` + `.apm/` | Agent Package Manager manifest, coding instructions, 4 sub-agents, 4 skills, and scaffolding prompts |

## Cross-Platform Design (Windows & macOS)
- **Python:** `requires-python = ">=3.11"` managed via `uv` with zero heavy native wheels (pure stdlib analytics).
- **Network:** Uses standard `requests.Session()` on macOS/Linux and direct Windows; Windows corporate proxy HTTP 407 automatically falls back to PowerShell SSPI (`Invoke-WebRequest -ProxyUseDefaultCredentials`).
- **PDF Engine:** `_find_browser_exe()` automatically discovers Chrome, Edge, Brave, or Chromium across macOS `/Applications` and `~/Applications`, Windows `Program Files`, and Linux `PATH` (`BUDGET_BROWSER_PATH` overrides it). Without one, the app prints through the current browser, including Safari.
- **Safari:** charts avoid SVG filters and gradients, and Excel files are real `.xlsx` that Numbers can open.
