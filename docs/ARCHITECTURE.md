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
        SPA["19-Page D3.js v7 SPA (Offline Vendor D3)<br/>Docked Sidebar · Scope Badges · Panel Guides"]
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

## Data Sources (Loosely Coupled)

```mermaid
flowchart LR
    subgraph Sources["app/sources"]
        BPS["BudgetPulseSource<br/>Syncable"]
        UPS["UploadedSource<br/>Removable · EditableAccounts"]
        NEW["Your next bank<br/>LedgerSource"]
    end
    FILE["CSV · Excel · JSON"] --> ING["app/ingest<br/>reader → mapping → normalize"] --> UPS
    BPS --> REG["SourceRegistry"]
    UPS --> REG
    NEW -.-> REG
    REG --> SES["LedgerSession<br/>source + profile + engine"] --> ENG["BudgetEngine"]
```

The engine reads two files in the final columns and does not know where they came from. A source brings its own profile, so data sets never share categories or people.

## Settings

```mermaid
flowchart LR
    PAGE["Settings page<br/>one change"] -->|POST /api/settings/part| SEC["Section.change()<br/>on a copy of the profile"]
    SEC -->|valid| SAVE["LedgerSession.save()"] --> RE["engine.reclassify()<br/>no file is read again"]
    SEC -->|not valid| ERR["400, nothing changed"]
    RE --> OUT["meta + this part only"] --> PAGE
    RULES["app/rules.py"] --> CALC["All calculations"]
    REC["app/recurring.py"] --> CALC
    AST["app/assets.py"] --> CALC
    RE --> RULES & REC & AST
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
    API-->>UI: 202, the sync runs in a background thread
    loop Until it is done
        UI->>API: GET /api/sync/status (progress text)
    end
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
    API-->>UI: status done, with meta (new data_version)
    UI->>API: Redraw the open page, then its notes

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
| `app/files.py` | `replace_file()`: replaces a file in one step and waits out short Windows locks (virus scanner, search index) |
| `app/profile.py` | `FinanceProfile`: currency, category rules, people, targets, hidden pages. Defaults are neutral; personal names live only in the private profile |
| `app/ingest/` | Reads any file: `readers.py` (CSV, Excel, JSON), `fields.py` (final columns), `mapping.py` (suggestions), `values.py` (dates and amounts), `normalize.py` (applies a mapping). Knows nothing about the dashboard |
| `app/sources/` | `LedgerSource` and its optional abilities (`base.py`), BudgetPulse, uploaded data sets, and the registry |
| `app/session.py` | `LedgerSession`: the open source with its profile and engine. The only place that switches them |
| `app/jobs.py` | One background task at a time, used for the sync |
| `app/auth.py` | Optional login: password hash, sessions in memory, limit on wrong attempts, and tickets for the export browser. `python -m app.auth` sets the password |
| `app/rules.py` | The list of every limit, assumption, and word list that a calculation uses, with its default, range, and explanation. Read with `profile.rule(key)` |
| `app/recurring.py` | Decides whether a payment is one-time (`Transaction.once`) and how much a usual year of such purchases costs |
| `app/assets.py` | Finds which entries belong to one loan and what it paid for, and marks the part of a purchase that the bank paid (`Transaction.financed`). Used by the engine |
| `app/settings_api.py` | Settings page: one `Section` class per part, each with `read()` and `change()` |
| `app/setup_api.py` | Settings page: sources, uploads, categories, and accounts |
| `app/loans.py` | Where a loan stands: EMIs paid and left, balance, rate, and end, and the split of EMIs into loan and interest, from the entered terms and the ledger |
| `app/goal.py` | Goal planner: what can be cut, the month-by-month calculation, the search for the smallest cut, steps, and the solution for every page |
| `app/ml_lab.py`, `app/learners.py` | ML Lab: the contest, one part per panel, and the notes. The learning methods themselves are in `learners.py` and know nothing about money |
| `app/debt_filter.py` | Which personal loans count: the rule of each person and the parser of the query for everybody |
| `app/economics.py`, `app/stats.py` | Economist's View (models, reading, notes) and its small statistics toolbox |
| `app/analytics.py` | `BudgetEngine`: CSV loader, profile-driven classification & dynamic account synthesis, global filter engine, 4-level drilldown tree, 4-pillar buckets, daily/heatmap/D3 gallery data |
| `app/forecasting.py` | Eight competing forecasts, rolling back-tests, blending, and Monte Carlo from real forecast errors. Every panel uses this one forecast |
| `app/predictive.py` | Month landing, bill calendar, unusual payments, spending eras, lending recovery, month risk, EMI outlook, set-aside amounts |
| `app/clustering.py` | K-means++ with a silhouette-chosen number of groups; payee segments |
| `app/people.py` | Balances with people, running instalment plans, and payments passed on for others |
| `app/separation.py` | Life before and after a date: areas, health per person, case costs, letter, steps, and the notes of that page |
| `app/investing.py` | Investment review: returns (XIRR), habits, mistakes, repair plan, and the notes of that page |
| `app/purpose.py` | Values, life chapters and spiral, money EQ, purpose reflection, family outlook |
| `app/advisor.py` | A note for every panel, the ranked plan, and the gap bridge |
| `app/solutions/` | The problem, the solution, and its effect for every panel, with amounts from the goal plan: `base.py` (shared tools), `money.py`, `future.py`, `life.py`, `lab.py` |
| `app/panel_details.py` | The figures behind each note ("In detail") |
| `app/xlsx.py` | Small `.xlsx` writer for formatted tables. Takes the look of each cell (`Look`, `Run`) from the page |
| `app/png.py` | Trims the empty space below page screenshots |
| `app/ml_engine.py` | Month and category clusters, correlations, health diagnosis, Credit Card Health, Debt Loyalty & Luxury Audit |
| `app/deep_insights.py` | Loan Utilization ML, Category Pros & Cons (A/B/C), EQ/Values/Purpose, Self-Improvement Coach, Time-Series Signals (Rolling 12M, Depletion Curve, Momentum), CFP Wealth Advisory |
| `app/family_insights.py` | Verifiable Family Care & Support Evidence (people from the settings), Week-of-Month & 24M Income Utilization Patterns, and Job Uncertainty Savings Shield |
| `app/server.py` | FastAPI app (`budget-app`), REST endpoints, live `/api/sync`, `/api/profile`, and theme-aware headless Chrome/Edge `/api/export-pdf` |
| `app/static/vendor/` | Offline-bundled `d3.v7.min.js` and `d3-sankey.min.js` (zero external CDN dependencies) |
| `app/static/index.html` | 19 pages plus Settings with Light/Dark theme switch, docked collapsible left sidebar, top-right `⚙` action menu, and slide-over Transaction Ledger drawer |
| `app/static/styles.css` | Obsidian Dark & Crisp Light themes (CSS variables + Light SVG contrast remapping) |
| `app/static/print_report.css`, `print_screen.css` | Full report sheets, and Ctrl+P / Cmd+P of the current tab |
| `app/static/app.js` | Core state, theme persistence, dynamic currency formatting, filter sync, drawer, PDF trigger, and D3 renderers for Tabs 1–6 & Gallery |
| `app/static/deep_tabs.js` | D3 renderers for Loan ML, Pros & Cons, EQ, Self-Improvement, CFP, Time-Series, plus automatic Scope Badges |
| `app/static/family_savings_tabs.js` | D3 renderers for Family Care & Support Evidence tab, Monthly Utilization Pattern charts (`tab-buckets`), and Job Uncertainty Shield charts (`tab-coach`) |
| `app/static/predict_tab.js` | Predictions tab, EMI and lending outlook, adviser plan, gap bridge, and shared drawing helpers |
| `app/static/separation_tab.js` | Life Since the Separation, plus shared step cards and private profile saving |
| `app/static/investing_tab.js` | Investment Review |
| `app/static/purpose_tabs.js` | Purpose reflection, values, life chapters and spiral, Circle of Care, Care Outlook |
| `app/static/advisor_notes.js` | Places the adviser's note on every panel |
| `app/static/panel_guide.js` | What each panel shows, how to read it, and why it matters |
| `app/static/print_layout.js` | Fills A4 sheets for the full report, one page, or one panel |
| `app/static/page_export.js` | `Export Page PDF`: the current tab as an A4 PDF |
| `app/static/loan_terms.js` | The Loan Tracker and the split of EMIs into loan and interest |
| `app/static/goal_tab.js` | Goal Planner, its form in Settings, and the goal strip on every other page |
| `app/static/ml_lab_tab.js` | ML Lab: 20 charts and the list of methods |
| `app/static/economics_tab.js` | Economist's View, with the category-to-payee drilldown |
| `app/static/settings_tab.js` | Settings page: menu, saving in place, and the parts for loans, investments, payments, rules, and people |
| `app/static/setup_tab.js` | Settings page: sources, column mapping with live preview, categories, and accounts |
| `app/static/login.html`, `session.js` | The sign-in page (everything in one file), and the way back to it when a session has ended |
| `app/static/data_refresh.js` | Follows a sync, redraws the open page with new data, and catches up when the window comes back |
| `app/static/panel_export.js` | Per-panel `↓ Export` menu on every `.card` (A4 PDF and PNG / SVG / CSV / formatted Excel). A table PDF is the table of the page itself; `looksOf()` reads the look of its cells for Excel. Also automatic 3-state column sorting (`Asc ▲` → `Desc ▼` → `Initial ⇅`) on all tables |
| `tests/` | Regression tests on synthetic data (adapter, metrics, models and advice, exports, sync against a fake server, server guards) |
| `Dockerfile`, `compose.yaml`, `compose.cloud.yaml`, `Caddyfile` | Container image, local use, and public HTTPS access. See the [deployment guide](DOCKER_DEPLOYMENT.md) |
| `run_app.*` | Cross-platform launchers: `run_app.ps1` / `run_app.bat` (Windows), `run_app.sh` / `run_app.command` (macOS/Linux) |
| `apm.yml` + `.apm/` | Agent Package Manager manifest, coding instructions, 4 sub-agents, 4 skills, and scaffolding prompts |

## Cross-Platform Design (Windows & macOS)
- **Python:** `requires-python = ">=3.11"` managed via `uv` with zero heavy native wheels (pure stdlib analytics).
- **Network:** Uses standard `requests.Session()` on macOS/Linux and direct Windows; Windows corporate proxy HTTP 407 automatically falls back to PowerShell SSPI (`Invoke-WebRequest -ProxyUseDefaultCredentials`).
- **PDF Engine:** `_find_browser_exe()` automatically discovers Chrome, Edge, Brave, or Chromium across macOS `/Applications` and `~/Applications`, Windows `Program Files`, and Linux `PATH` (`BUDGET_BROWSER_PATH` overrides it). Without one, the app prints through the current browser, including Safari.
- **Safari:** charts avoid SVG filters and gradients, and Excel files are real `.xlsx` that Numbers can open.
