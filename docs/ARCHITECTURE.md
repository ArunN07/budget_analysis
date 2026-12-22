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
        MLE["ML Engine (app/ml_engine.py)<br/>Holt-Winters · Monte Carlo · K-Means++ · Credit Health"]
        DEEP["Deep Insights (app/deep_insights.py)<br/>CFP Advisory · Loan ML · Pros/Cons · EQ · Coach · Time-Series"]
        SRV["FastAPI Server (app/server.py)<br/>23 REST Endpoints + /api/sync + /api/export-pdf"]
    end

    subgraph Frontend["Presentation & Export Layer"]
        SPA["12-Tab D3.js v7 SPA (Offline Vendor D3)<br/>Docked Sidebar · Scope Badges · Panel Summaries"]
        PDF["Headless Chrome / Edge (--user-data-dir)<br/>Edge-to-Edge Dark Obsidian Vector PDF"]
    end

    BP -->|1. Fetch /accounts| SYNC
    BP -->|2. Export Changed Accounts| SYNC
    SYNC --> BAL
    SYNC --> CACHE --> FULL
    BAL --> ENG
    FULL --> ENG
    ENG --> MLE --> SRV
    ENG --> DEEP --> SRV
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
    API->>API: Diff against data/account_initial_balances.csv
    loop Only Accounts Whose Balance Changed
        API->>BP: POST /tools/export_submit (account=<id>, transaction=expense)
        BP-->>API: Per-Account Expense CSV
        API->>BP: POST /tools/export_submit (account=<id>, transaction=income)
        BP-->>API: Per-Account Income CSV
    end
    API->>API: Merge CSVs & engine.reload()
    API-->>UI: {updated_accounts, elapsed_sec}
    UI->>API: Refresh Active Tab + ML Models

    User->>UI: Click ⚙ → Export Full PDF
    UI->>API: GET /api/export-pdf?theme=dark|light&year=...&month=...
    API->>Chrome: Launch --headless=new --user-data-dir=<tmp>
    Chrome->>API: GET /?print_mode=1&theme=dark|light + all /api/* endpoints
    API-->>Chrome: Live JSON & Offline D3 v7 Assets
    Chrome-->>API: Widescreen Vector PDF (Active Theme)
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
| `app/ml_engine.py` | Auto-tuned Holt-Winters + MAD outlier winsorization, 500-path Monte Carlo, K-Means++ clustering, Pearson correlations, Credit Card Health, Debt Loyalty & Luxury Audit |
| `app/deep_insights.py` | Loan Utilization ML, Category Pros & Cons (A/B/C), EQ/Values/Purpose, Self-Improvement Coach, Time-Series Signals (Rolling 12M, Depletion Curve, Momentum), CFP Wealth Advisory |
| `app/family_insights.py` | Verifiable Family Care & Support Evidence (Shwetha, Mother, Father, Shared Family), Week-of-Month & 24M Income Utilization Patterns, and IT Job Uncertainty Savings Shield |
| `app/server.py` | FastAPI app (`budget-app`), REST endpoints, live `/api/sync`, generic `/api/profile` & `/api/import/*`, and theme-aware headless Chrome/Edge `/api/export-pdf` |
| `app/static/vendor/` | Offline-bundled `d3.v7.min.js` and `d3-sankey.min.js` (zero external CDN dependencies) |
| `app/static/index.html` | 12-tab SPA with Light/Dark theme switch, docked collapsible left sidebar, top-right `⚙` action menu, Generic CSV modal, and slide-over Transaction Ledger drawer |
| `app/static/styles.css` | Obsidian Dark & Crisp Light themes (CSS variables + Light SVG contrast remapping) + theme-aware `@media print` CSS |
| `app/static/app.js` | Core state, theme persistence, dynamic currency formatting, filter sync, drawer, PDF trigger, and D3 renderers for Tabs 1–6 & Gallery |
| `app/static/deep_tabs.js` | D3 renderers for Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, plus automatic Scope Badges & Panel Summaries |
| `app/static/family_savings_tabs.js` | D3 renderers for Family Care & Support Evidence tab, Monthly Utilization Pattern charts (`tab-buckets`), and IT Job Uncertainty Shield charts (`tab-coach`) |
| `app/static/generic_import.js` | Isolated Generic CSV Import column-mapper & Data Source / Currency switcher modal controller |
| `app/static/panel_export.js` | Per-panel `↓ Export` menu on every `.card` (PNG 2× / SVG / Full CSV / Excel `.xls` / Direct Panel & Full-Table PDF) + automatic 3-state column sorting (`Asc ▲` → `Desc ▼` → `Initial ⇅`) on all tables |
| `run_app.*` | Cross-platform launchers: `run_app.ps1` / `run_app.bat` (Windows), `run_app.sh` / `run_app.command` (macOS/Linux) |
| `apm.yml` + `.apm/` | Agent Package Manager manifest, coding instructions, 4 sub-agents, 4 skills, and scaffolding prompts |

## Cross-Platform Design (Windows & macOS)
- **Python:** `requires-python = ">=3.11"` managed via `uv` with zero heavy native wheels (pure stdlib analytics).
- **Network:** Uses standard `requests.Session()` on macOS/Linux and direct Windows; Windows corporate proxy HTTP 407 automatically falls back to PowerShell SSPI (`Invoke-WebRequest -ProxyUseDefaultCredentials`).
- **PDF Engine:** `_find_browser_exe()` automatically discovers Chrome, Edge, Brave, or Chromium across macOS `/Applications/*.app`, Windows `Program Files`, and Linux `PATH`.
