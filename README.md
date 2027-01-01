# BudgetPulse Analytics & Forecasting App

An executable, cross-platform (Windows & macOS) personal-finance analytics, ML forecasting, CFP wealth advisory, and interactive **D3.js v7** drilldown dashboard built on top of your complete BudgetPulse history.

## System Overview

```mermaid
flowchart LR
    BP[BudgetPulse.com<br/>CakePHP /accounts & /tools] -->|Smart Sync<br/>Expense + Income Split| EXP[export_budgetpulse.py]
    CSV[Any CSV, Excel, or JSON file] -->|Settings page<br/>column mapping| ADP[app/ingest]
    EXP --> BAL[(data/account_initial_balances.csv)]
    EXP --> TXN[(data/budgetpulse_full_export.csv)]
    ADP --> IMP[(data/datasets/&lt;id&gt;/)]
    BAL --> SRC[SourceRegistry + LedgerSession<br/>one open source at a time]
    TXN --> SRC
    IMP --> SRC
    SRC --> ENG[BudgetEngine + FinanceProfile<br/>Pure Python Stdlib]
    ENG --> ML[ML & CFP Advisory<br/>Forecasts · Clusters · Early warnings · Values]
    ML --> API[FastAPI Server<br/>127.0.0.1:8050]
    API --> UI[19-Page D3.js v7 SPA + Setup<br/>Light/Dark Theme · Docked Sidebar]
    API --> PDF[Headless Chrome/Edge<br/>Theme-Aware Vector PDF]
```

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [Financial Domain Rules](docs/DOMAIN_RULES.md)
- [Settings, Files, Columns, and New Sources](docs/GENERIC_CSV_GUIDE.md)
- [REST API Reference](docs/API_REFERENCE.md)
- [Development & APM Agent Guide](docs/DEVELOPMENT_GUIDE.md)
- [Docker on a Mac](docs/DOCKER_MAC.md) and [Docker in the Cloud](docs/DOCKER_DEPLOYMENT.md)

## Key Features

1. **Smart & Full Exporter (`budget-export` / `export_budgetpulse.py`)**
   - Bypasses BudgetPulse's `HTTP 500` and timeout limits by exporting every updated account in **two separate requests (`expense` + `income`)** and merging them into `data/budgetpulse_full_export.csv`.
   - Extracts opening/initial and live balances from `/accounts` into `data/account_initial_balances.csv`.
   - **Smart Sync (default):** Re-downloads accounts whose balance changed, that had activity in the last 35 days, or whose cache is over 7 days old. Downloads are validated before they replace anything, so a failed sync keeps your existing data. Use `--full` or the **Full Sync** button to refresh every account.
2. **Settings: one page for everything you can change (`app/settings_api.py`, `settings_tab.js`)**
   - Nine parts: data, goal, loans, debts with people, investments, one-time and regular payments, categories, you and your family, and rules and words. A change is saved where you make it and never reloads the page.
   - **Nothing personal is built in.** Loans find what they bought by the words both names share, and you can choose it yourself. An investment counts with its full price, also when a bank paid it. EMIs stay on the loan pages, split into loan and interest.
   - **One-time or regular:** a payment that did not come back in the months or years around it is one-time. Plans set aside a usual year of such purchases and do not treat a single one as a monthly cost. You can overrule each decision.
   - **Which debts count:** all Loan To and Loan From entries count until you say otherwise. For each person you can choose a start date, conditions on the note, description, category, account, amount, or date, or that nothing counts. One query in the style of Splunk covers rules for many people at once. The page shows what is left out and warns about names that it cannot find. Account balances and the ledger do not change.
   - **Every limit, percentage, and word list** used in the calculations is listed, can be changed, and can be reset.
   - **People are shown by relation** ("your wife"), or by name if you switch that on.
   - **Any file, any bank (`app/ingest/`, `app/sources/`):**
   - Drop a **CSV, TSV, Excel (.xlsx), or JSON** file. The page finds the header row, suggests which column belongs to which final column, draws the links, and shows the result before anything is loaded.
   - Works with one signed amount, separate money-out and money-in columns, or an amount with a Dr / Cr column. A balance column gives the true balance of the account.
   - Add next month's statement to the same data set: the mapping is remembered and overlapping rows are not counted twice.
   - Say what your categories mean (transfer, personal loan, bank loan, income) and which group they belong to, name your people, set account balances, and hide pages you do not need. No code or JSON editing.
   - Every data set keeps its own settings. BudgetPulse stays as it is, with its live sync, and is one source among others.
   - Samples are in [`examples/`](examples/). See the [guide](docs/GENERIC_CSV_GUIDE.md).
3. **19 Interactive D3.js v7 Dashboard Tabs + Light/Dark Theme (`budget-app` / `run_app.ps1` / `run_app.bat`)**
   - **Overview & Cash Flow:** Expense & Income Donut/Bar charts, Monthly Cash Flow & Running Net Worth, Yearly Income/Expense/Savings Rate Combo, Monthly Surplus/Deficit Streak, and Cash Flow Sankey.
   - **Category Drilldown (D3):** Full 4-level **`Category → Description → Payee → Note`** drilldown across **Donut, Pie, Bar, Treemap, Sunburst, Circle Pack, and Icicle** + Top 6 Categories Multi-Year Trends.
   - **Needs · Wants · Luxury · Savings:** 4-pillar segregation (`LIC Premium` in Savings), Donut, 50/20/10/20 Benchmark Bars, Multi-Year Stacked Bars, **Week-of-Month Payday Utilization Stacked Bar**, **24-Month 100% Income Allocation Split**, and filterable Category Table.
   - **Heatmap & High-Expense Dates:** Top High-Expense Dates Bar Chart, Day-of-Month (1–31) Pattern, Year × Month Heatmap, and Dual-Axis Weekday Chart.
   - **ML, Forecast & Diagnostics:** Financial Health Score Gauge, "Where You Are Going Wrong" diagnostics, live **Credit Card Health & Risk Report**, a forecast chosen from eight tested models with a likely range, Month & Category Clusters, and Pearson Correlation Matrix.
   - **Predictions & Early Warnings:** Next-12-month gap, Landing Cone (where this month will end), Bill Orbit (what is due in 45 days), Spending Eras, Payee Galaxy, High-Spend Month Clock, unusual payments, monthly set-aside amounts, and a model contest that shows how accurate each forecast was.
   - **CFP Wealth Advisory:** A 12-step plan ordered by urgency, a chart that shows how to close the monthly gap, emergency runway, and the 5-year plan.
   - **EQ, Values & Purpose:** A reflection on what your money stands for, five measured money skills with evidence, Values Constellation, 100 Tiles of Your Income, Life Chapters River, Life Spiral, and value rhythm. Choose your three values to compare them with your spending.
   - **Goal Planner:** enter any target, number of years, return, raises, and price rise. It finds which categories to cut and by how much, protects what your own history says cannot be cut, counts loans that end, shows other ways to the same goal, and puts a matching solution on every other page.
   - **Economist's View:** trend, season, and surprise in your cost of living; six vital ratios with healthy ranges; a money cycle clock; your own price index; raises after prices; what moved your spending (more often or more each time, down to the payee); where extra income goes; reaction of each category to income; memory of spending; payment-size ridgeline; and a stress test. Every answer says how sure it is.
   - **ML Lab: 20 Methods:** linear and logistic regression, k-nearest neighbours, decision tree, random forest, boosting, support vector machine, neural network, LSTM, attention, hidden Markov model, PCA, reinforcement learning, and how learning and testing work, all in plain Python on your own ledger. Nine of them compete to predict a costly month on months they have not seen, and the page says plainly when none of them beats chance. Every chart starts with one sentence about your money and whether you can use it. The first group explains what makes a month costly, where your cost of living is heading, and when wants should wait.
   - **Loans:** Loan Tracker (enter tenure, first EMI, and interest once in Settings; it shows EMIs paid and to go, balance, and interest still to come), EMI Countdown and Lending Tide (how likely lent money is to come back). Money You Owe to People lists everybody you still owe, with what you borrowed, what you paid back, and since when. Where Your EMIs Go shows how much paid off each loan and how much was interest.
   - **Explanation under every panel:** an adviser's note for the current filters (insight, figures, next step) and a guide (what it shows, how to read it, why it matters).
   - **Self-Improvement & Job Uncertainty Shield:** Personalized 30d/90d/12m roadmap, **Layoff Survival Runway (3M/6M/12M)**, **Pay-Yourself-First Monthly Salary Blueprint**, and **24-Month +2%/Quarter Savings Step-Up Curve**.
   - **Investment Review:** what went in and came back, yearly returns against a plain deposit, where sold funds went, a family ledger with running instalments, investor habits, mistakes with a rule for each, and a repair plan. What a bank loan paid is part of the price. Enter today's value of land, funds, or policies in Settings to get their return.
   - **Life Since the Separation:** for a divorce or separation from a wife, husband, or partner: two years before a date against all months since: living cost, health of each family member, areas that rose or fell, days of strength, cab rides against public transport, care for your mind, and cost of the case. Trips with temple payments count as pilgrimages. The date is stored only in `data/profile.json`.
   - **Family Care & Support (Verifiable Evidence Tab):** Dedicated breakdown for every person in your settings (excluding internal transfers & separating loans from direct non-loan expenses), Donut share, category breakdown and monthly + cumulative care chart of the main person, Multi-Year Family Care Timeline, Circle of Care (every family member; earlier support on the outer ring), 12-month Care Outlook, and filterable Evidence Ledger (exported unclipped in PDF).
   - **Insights & Accounts:** Borrower **Debt Return Loyalty** (All-Time), Money Leaks, Luxury Audit, Pareto 80/20 Curve, Transaction Size Histogram, Assets vs. Debt Area, **D3 Net Worth Waterfall + Live Active Accounts Table**, and Full Account Reconciliation.
   - **D3 Gallery Insights:** Streamgraph, 12-Month Polar Seasonality Radar, Prior-12M → Recent-12M Slopegraph, 365-Day Calendar Grid, Account Transfer Chord Diagram, Avg vs. Peak Dumbbell, 100% Normalized Share-of-Wallet, and Yearly Box Plots.
4. **1-Click Theme-Aware A4 Landscape PDF & Per-Panel Exports (`GET /api/export-pdf`, `POST /api/export-panel-pdf`, `panel_export.js`)**
   - **Full Report PDF:** All 19 pages on A4 landscape pages, with whole panels, a contents list, and page numbers, in dark or light.
   - **Export Page PDF (top bar):** The page you are viewing as an A4 PDF, with your current filters, drilldown level, and in-page choices. Table row limits for Full PDF, Page PDF, and panel PNG exports default to 20 rows and are configurable under **Settings → Rules and Words → Exports** (panel PDF, CSV, and Excel always include every row).
   - **Per-Panel `↓ Export` Menu (every card):** Export any panel as an **A4 landscape PDF or PNG** with its chart and explanations, or as **SVG**. Export any table with all rows as **CSV**, **formatted Excel** (the colours, bold text, and label backgrounds of the page, with real numbers, borders, and filters), or **PDF** (the table as you see it, with the sort arrow in the header). Labels that only decorate a value, such as "used", are left out of CSV and Excel. The **Key Figures** at the top of a page are exported together.

## Quick Start

1. Configure `.env` with your credentials (see `.env.example`):
   ```env
   BUDGETPULSE_EMAIL=your_email@example.com
   BUDGETPULSE_PASSWORD=your_password
   ```
   Without BudgetPulse, skip this step: the app opens on **Settings**, where you load a file.
2. Launch the web app (opens on the latest complete month, auto-opens `http://127.0.0.1:8050`):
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
   uv run budget-export         # Smart Sync (changed or recently active accounts)
   uv run budget-export --full  # Full Sync (all accounts)
   ```

   PDF export needs Chrome, Edge, Brave, or Chromium. On a Mac with only Safari, the app opens the same pages in a print window instead: choose A4, Landscape, and **Print backgrounds**, then **Save as PDF**. If your browser is in an unusual place, set `BUDGET_BROWSER_PATH`.

## Running with Docker

Docker is optional; the normal launchers still work without it. To use these files, copy or clone the project to a machine with a running Docker Engine and Docker Compose **2.24 or newer**. Docker cannot run on this laptop until a container engine is enabled or a remote Docker host is configured. **Step by step: [on a Mac](docs/DOCKER_MAC.md) (Apple Silicon and Intel) and [in the cloud](docs/DOCKER_DEPLOYMENT.md).** The APM development workflow is unchanged: Docker packages the app, not the APM tools. Agent guidance is maintained in [the APM Docker instructions](.apm/instructions/budget-analysis-docker.instructions.md).

1. Copy your `data` directory privately to the project directory on that machine if you want to keep existing ledgers and settings. Otherwise create an empty `data` directory. Back it up first; the container reads and writes the same files as a local run.
2. Only for BudgetPulse sync, copy `.env.example` to `.env` and add your credentials. No `.env` is needed for file imports. Never commit or share `.env` or `data`.
3. From the project directory:
   ```bash
   docker compose up --build -d
   docker compose ps
   docker compose logs -f
   ```
   Open **http://127.0.0.1:8050** on the Docker host. Stop the log view with Ctrl+C; stop the app with `docker compose down`. On Windows PowerShell, use the same commands.

The image uses the locked `uv` dependencies and includes Chromium for full-report and panel PDF, and page PNG exports. SVG, CSV, and Excel exports remain available. Exports are downloaded by your browser; ledger files, imports, settings, and sync caches persist in `./data` outside the container. `docker compose down` does not delete that directory. The image excludes `.env`, `data`, APM files, and other non-runtime files from its build context.

The app loads the ledger into memory, and Chromium adds a variable peak during PDF/PNG exports. Compose starts with a **2 GiB limit and 512 MiB shared memory**. Measured on Windows with 23,000 invented payments, the app needed about 70 MB when idle, 1.4 GB during one full PDF export, and 2.7 GB during two at once. So export one full report at a time, or raise the limit. Linux can differ a little. Observe usage while opening pages and exporting:
```bash
docker stats
```
If exports fail or the container is killed for exceeding memory, increase the limit and recreate the container. For example, in PowerShell:
```powershell
$env:BUDGET_DOCKER_MEMORY_LIMIT = "4g"
docker compose up -d
```
On macOS/Linux, use `export BUDGET_DOCKER_MEMORY_LIMIT=4g` before the same command. Also ensure Docker Desktop or the Docker host has enough memory available.

**Security and portability:** Compose publishes the port only on the Docker host itself. To reach the app over the internet, use `compose.cloud.yaml`, which adds HTTPS and requires a login; the [deployment guide](docs/DOCKER_DEPLOYMENT.md) has the steps. Never publish port 8050 directly. The container runs as UID 10001. On Linux, this user must be able to read and write the mounted `data` directory and its files; Docker Desktop handles this differently. `BUDGET_*` paths in `.env` must be paths inside the container, preferably under `/app/data`. Set `BUDGET_DOCKER_TIMEZONE` (such as `Asia/Kolkata`), because the container otherwise uses UTC to decide which month is the current one. Chromium runs with the application's existing `--no-sandbox` flag, so only use trusted data and a trusted host.

**Login:** optional on your own computer. Run `uv run python -m app.auth` and choose a password. It is saved as a hash in `.env` (if that file does not exist, the line to add is printed). Then restart the app. At the start, the app says whether the login is on.

For BudgetPulse sync, the container needs network access to BudgetPulse. The Windows-only PowerShell/SSPI proxy fallback is unavailable in a Linux container; corporate proxies may require separate container proxy and CA configuration.

> The predictions and advice are calculated from your own records. They are guidance, not licensed financial advice.

## Tests & Privacy

```bash
uv run python -m unittest discover -s tests -t .
```

Tests use synthetic data only. `.env` and `data/` hold your credentials and real finances: both are gitignored and must never be pushed. See the [Development Guide](docs/DEVELOPMENT_GUIDE.md) for moving data between machines.
