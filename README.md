# BudgetPulse Analytics & Forecasting App

An executable local personal-finance analytics, ML forecasting, credit health, and interactive **D3.js v7** drilldown dashboard built on top of your complete BudgetPulse history.

## Key Features

1. **Smart & Full Exporter (`budget-export` / `export_budgetpulse.py`)**
   - Bypasses BudgetPulse's `HTTP 500` limit on `All Accounts` by exporting per-account CSVs (with automatic `expense` + `income` fallback) and merging them into `data/budgetpulse_full_export.csv`.
   - Extracts opening/initial and live balances from `/accounts` into `data/account_initial_balances.csv`.
   - **Smart / Incremental Sync (default):** Compares live balances from `/accounts` against the cached snapshot and only re-downloads accounts that changed (~17× faster). Use `--full` or the **Full Sync** button to force a complete refresh.
2. **7 Interactive D3.js v7 Dashboard Tabs (`budget-app` / `run_app.ps1` / `run_app.bat`)**
   - **Overview & Cash Flow:** Expense & Income Donut/Bar charts, Monthly Cash Flow & Running Net Worth, Yearly Income/Expense/Savings Rate Combo, Monthly Surplus/Deficit Streak, and Cash Flow Sankey.
   - **Category Drilldown (D3):** Full 4-level **`Category → Description → Payee → Note`** drilldown across **Donut, Pie, Bar, Treemap, Sunburst, Circle Pack, and Icicle** + Top 6 Categories Multi-Year Trends.
   - **Needs · Wants · Luxury · Savings:** 4-pillar segregation (`LIC Premium` in Savings), Donut, 50/20/10/20 Benchmark Bars, Multi-Year Stacked Bars, and filterable Category Table.
   - **Heatmap & High-Expense Dates:** Top High-Expense Dates Bar Chart, Day-of-Month (1–31) Pattern, Year × Month Heatmap, and Dual-Axis Weekday Chart.
   - **ML, Forecast & Diagnostics:** Financial Health Score Gauge, "Where You Are Going Wrong" diagnostics, live **Credit Card Health & Risk Report**, Holt-Winters + 500-path Monte Carlo Fan Charts, K-Means++ Month & Category Clusters, and Pearson Correlation Matrix.
   - **Insights & Accounts:** Borrower **Debt Return Loyalty** (All-Time), Money Leaks, Luxury Audit, Pareto 80/20 Curve, Transaction Size Histogram, Assets vs. Debt Area, **D3 Net Worth Waterfall + Live Active Accounts Table**, and Full Account Reconciliation.
   - **D3 Gallery Insights:** Streamgraph, 12-Month Polar Seasonality Radar, Prior-12M → Recent-12M Slopegraph, 365-Day Calendar Grid, Account Transfer Chord Diagram, Avg vs. Peak Dumbbell, 100% Normalized Share-of-Wallet, and Yearly Box Plots.
3. **1-Click Full PDF Export (`GET /api/export-pdf`)**
   - Generates an exact widescreen dark-theme vector PDF replica of all tabs (with complete unclipped tables) using headless Chrome/Edge.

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


