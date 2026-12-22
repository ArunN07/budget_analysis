# BudgetPulse Analytics & Forecasting App

An executable, cross-platform (Windows & macOS) personal-finance analytics, ML forecasting, CFP wealth advisory, and interactive **D3.js v7** drilldown dashboard built on top of your complete BudgetPulse history.

## System Overview

```mermaid
flowchart LR
    BP[BudgetPulse.com<br/>CakePHP /accounts & /tools] -->|Smart Sync<br/>Expense + Income Split| EXP[export_budgetpulse.py]
    CSV[Any Bank / Finance CSV] -->|Column Mapper| ADP[app/adapters.py]
    EXP --> BAL[(data/account_initial_balances.csv)]
    EXP --> TXN[(data/budgetpulse_full_export.csv)]
    ADP --> IMP[(data/imported_ledger.csv)]
    BAL --> ENG[BudgetEngine + FinanceProfile<br/>Pure Python Stdlib]
    TXN --> ENG
    IMP -.->|Isolated Mode| ENG
    ENG --> ML[ML & CFP Advisory<br/>Holt-Winters · Monte Carlo · K-Means++]
    ML --> API[FastAPI Server<br/>127.0.0.1:8050]
    API --> UI[12-Tab D3.js v7 SPA<br/>Light/Dark Theme · Docked Sidebar]
    API --> PDF[Headless Chrome/Edge<br/>Theme-Aware Vector PDF]
```

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Financial Domain Rules](docs/DOMAIN_RULES.md)
- [Generic CSV Import & Column Guide](docs/GENERIC_CSV_GUIDE.md)
- [REST API Reference](docs/API_REFERENCE.md)
- [Development & APM Agent Guide](docs/DEVELOPMENT_GUIDE.md)

## Key Features

1. **Smart & Full Exporter (`budget-export` / `export_budgetpulse.py`)**
   - Bypasses BudgetPulse's `HTTP 500` and timeout limits by exporting every updated account in **two separate requests (`expense` + `income`)** and merging them into `data/budgetpulse_full_export.csv`.
   - Extracts opening/initial and live balances from `/accounts` into `data/account_initial_balances.csv`.
   - **Smart / Incremental Sync (default):** Compares live balances from `/accounts` against the cached snapshot and only re-downloads accounts that changed (~17× faster). Use `--full` or the **Full Sync** button to force a complete refresh.
2. **Isolated Generic CSV & Multi-Currency Mode (`app/adapters.py`, `app/profile.py`)**
   - Upload **any** bank or finance app CSV via `⚙ → Import Generic CSV` with automatic column detection (supports single signed `Amount` or split `Debit`/`Credit` columns and 10+ date formats).
   - Ready-to-upload sample CSVs are included in [`examples/`](examples/):
     - `examples/sample_generic_single_amount_usd.csv` (single signed `Amount`, multi-account USD dataset)
     - `examples/sample_bank_statement_split_debit_credit.csv` (bank statement with separate `Withdrawal` / `Deposit` columns & `DD/MM/YYYY` dates)
   - Stores imported data in an isolated `data/imported_ledger.csv` without affecting BudgetPulse files or sync.
   - Switch anytime between **BudgetPulse (Live Sync)** and **Imported Generic CSV**, with dynamic currency/locale presets (`INR ₹`, `USD $`, `EUR €`, `GBP £`).
3. **13 Interactive D3.js v7 Dashboard Tabs + Light/Dark Theme (`budget-app` / `run_app.ps1` / `run_app.bat`)**
   - **Overview & Cash Flow:** Expense & Income Donut/Bar charts, Monthly Cash Flow & Running Net Worth, Yearly Income/Expense/Savings Rate Combo, Monthly Surplus/Deficit Streak, and Cash Flow Sankey.
   - **Category Drilldown (D3):** Full 4-level **`Category → Description → Payee → Note`** drilldown across **Donut, Pie, Bar, Treemap, Sunburst, Circle Pack, and Icicle** + Top 6 Categories Multi-Year Trends.
   - **Needs · Wants · Luxury · Savings:** 4-pillar segregation (`LIC Premium` in Savings), Donut, 50/20/10/20 Benchmark Bars, Multi-Year Stacked Bars, **Week-of-Month Payday Utilization Stacked Bar**, **24-Month 100% Income Allocation Split**, and filterable Category Table.
   - **Heatmap & High-Expense Dates:** Top High-Expense Dates Bar Chart, Day-of-Month (1–31) Pattern, Year × Month Heatmap, and Dual-Axis Weekday Chart.
   - **ML, Forecast & Diagnostics:** Financial Health Score Gauge, "Where You Are Going Wrong" diagnostics, live **Credit Card Health & Risk Report**, Holt-Winters + 500-path Monte Carlo Fan Charts, K-Means++ Month & Category Clusters, and Pearson Correlation Matrix.
   - **Self-Improvement & IT Job Uncertainty Shield:** Personalized 30d/90d/12m roadmap, **IT Layoff Survival Runway (3M/6M/12M)**, **Pay-Yourself-First Monthly Salary Blueprint**, and **24-Month +2%/Quarter Savings Step-Up Curve**.
   - **Family Care & Support (Verifiable Evidence Tab):** Dedicated breakdown for **Shwetha**, **Mother**, **Father**, and **Marriage & Shared Family** (excluding internal transfers & separating loans from direct non-loan expenses), Donut share, Shwetha Category Breakdown, Shwetha Monthly + Cumulative Care Combo Chart, Multi-Year Family Care Timeline, and filterable Evidence Ledger (exported unclipped in PDF).
   - **Insights & Accounts:** Borrower **Debt Return Loyalty** (All-Time), Money Leaks, Luxury Audit, Pareto 80/20 Curve, Transaction Size Histogram, Assets vs. Debt Area, **D3 Net Worth Waterfall + Live Active Accounts Table**, and Full Account Reconciliation.
   - **D3 Gallery Insights:** Streamgraph, 12-Month Polar Seasonality Radar, Prior-12M → Recent-12M Slopegraph, 365-Day Calendar Grid, Account Transfer Chord Diagram, Avg vs. Peak Dumbbell, 100% Normalized Share-of-Wallet, and Yearly Box Plots.
4. **1-Click Theme-Aware A4 Landscape PDF & Per-Panel Exports (`GET /api/export-pdf`, `POST /api/export-panel-pdf`, `panel_export.js`)**
   - **Full Dashboard PDF:** Generates a compact A4 Landscape Dark or Light vector PDF replica of all 13 tabs with clean per-tab page breaks and side-by-side Drilldowns.
   - **Per-Panel `↓ Export` Menu (every card):** Export any chart as **PNG (2× HiDPI)**, **SVG (Vector)**, or **Direct Panel PDF**, and any table (including 100% of Family Support Evidence Ledger rows) as **Full CSV**, **Excel (`.xls`)**, or **Direct Full-Table PDF**.

## Quick Start

1. Configure `.env` with your credentials (see `.env.example`):
   ```env
   BUDGETPULSE_EMAIL=your_email@example.com
   BUDGETPULSE_PASSWORD=your_password
   ```
2. Launch the web app (defaults to latest Year & Month, auto-opens `http://127.0.0.1:8050`):
   - **Windows:**
     ```powershell
     .\run_app.ps1
     # or double-click run_app.bat
     ```
   - **macOS / Linux:**
     ```bash
     chmod +x run_app.sh run_app.command
     ./run_app.sh
     # or double-click run_app.command in Finder
     ```
   - **Any OS (via `uv`):**
     ```bash
     uv run budget-app
     ```
3. Refresh data from CLI only:
   ```powershell
   uv run budget-export         # Smart Sync (only changed accounts)
   uv run budget-export --full  # Full Sync (all accounts)
   ```


