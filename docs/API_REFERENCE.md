# REST API Reference (`app/server.py`)

Base URL (local): `http://127.0.0.1:8050`

Common query parameters supported by filtered endpoints:
- `year`: `"ALL"` or 4-digit year (e.g. `"2026"`)
- `month`: `"ALL"` or `"1"`–`"12"`
- `account`: `"ALL"` or exact Account Name (e.g. `"HDFC Bank"`)
- `exclude_transfers`: `true` | `false` (default `true`)
- `exclude_loans`: `true` | `false` (default `true` on analytics, `false` on `/api/transactions`)

Requests with an unknown `Host` header, and writes sent by another website, return `403`. Errors use `{"detail": "..."}`.

| Method & Path | Module | Purpose |
|---|---|---|
| `GET /` | `server.py` | Serves `app/static/index.html` (supports `?print_mode=1&theme=dark|light&...` for PDF capture) |
| `GET /api/meta` | `analytics.py` | Available `years`, `months_by_year`, `accounts`, date range, total transaction count, `partial_month`, `default_year` / `default_month` (latest complete month), active `currency`/`locale`/`compact_style`, `active_source`, and `can_export_pdf` |
| `GET /api/overview` | `analytics.py` | Filtered KPIs (incl. `invested`, `capital_inflow`; net worth follows `account`), monthly `cashflow` (income, expense, 3M avg, running Net Worth), 14-year `yearly` evolution, and `trend` (up to 24 months ending at a selected month, each with `selected`) |
| `GET /api/accounts` | `analytics.py` | All 20 accounts (`signed_initial_balance`, `transactions_net`, `computed_balance`, `budgetpulse_balance`, `reconciliation_diff`), live totals, and 48M `assets_vs_debt` |
| `GET /api/drilldown` | `analytics.py` | 4-level `Category → Description → Payee → Note` hierarchy (`flow=expense|income`) + top-6 multi-year `trends` |
| `GET /api/budget-buckets` | `analytics.py` | 4-pillar (`Needs`, `Wants`, `Luxury`, `Savings`) totals, 50/20/10/20 benchmark, yearly stacked evolution, and full category mapping |
| `GET /api/heatmap` | `analytics.py` | Year × Month spending intensity cells (filtered by `year`, `month`, `account`) |
| `GET /api/daily-expenses` | `analytics.py` | Top 25 highest-expense dates, daily timeline (`1–31` when single Year+Month selected), and Day-of-Month (1–31) pattern |
| `GET /api/sankey` | `analytics.py` | (Supports `account`) Income Categories → Cash Pool → Top 14 Expense Categories + `Other Expenses (N)` + Net Savings |
| `GET /api/forecast` | `analytics.py` | Legacy seasonal damped-trend forecast (kept for backwards compatibility) |
| `GET /api/ml-analysis` | `ml_engine.py`, `forecasting.py` | Shared forecast with what-if sliders, `model_metrics` (usual miss, skill against a simple guess, how often the 80% range held), month and category clusters, correlations, Financial Health Score, Credit Health, and Behavioral Intelligence |
| `GET /api/credit-health` | `ml_engine.py` | Live Credit Health Score (0–100), per-card scorecard, risk flags, and top 12M CC categories |
| `GET /api/behavioral-insights` | `ml_engine.py` | Borrower Debt Return Loyalty (All-Time), ranked Money Leaks, and Luxury Audit verdict |
| `GET /api/loan-analytics` | `deep_insights.py` | Bank/EMI breakdown, Debt-to-Income % trend, Loan-month Utilization Donut, and K-Means++ Borrower Risk Clusters |
| `GET /api/category-pros-cons` | `deep_insights.py` | A/B/C graded Pros & Cons scorecard for every Expense and Income category (YoY %, CV %, share %) |
| `GET /api/eq-report` | `deep_insights.py` | Five money-EQ skills (`score`, `evidence`, `formula`, `step`), Family Care, Social/Dharma & Religious breakdown, and Salary Worth verdict |
| `GET /api/family-care` | `family_insights.py` | Verifiable Family Care & Support breakdown for Shwetha, Mother, Father, and Shared Family (direct expenses vs. loans, multi-year timeline, Shwetha cumulative care, and Evidence Ledger) |
| `GET /api/utilization-savings` | `family_insights.py` | Week-of-Month spending pattern (`Filtered`), 24-Month 100% Income Allocation (`Overall Data`), IT Layoff Survival Runway (3M/6M/12M), Pay-Yourself-First Salary Blueprint, and 24M Savings Step-Up Curve |
| `GET /api/self-improvement` | `deep_insights.py` | Prioritized 30d/90d/12m action plan with Effort vs. Impact matrix and 12M Current vs. Improved Net Worth curve |
| `GET /api/timeseries-management` | `deep_insights.py` | Rolling 12M Savings Rate %, Day 1–31 Payday Cash Depletion Curve, and 3M vs. 12M Momentum Crossover |
| `GET /api/cfp-advisory` | `deep_insights.py` | Emergency Fund Runway, Fixed Commitment Ratio, FI 25× Progress (`wealth_contributed` − `wealth_withdrawn`), Income Dependency, 5-Year 12% CAGR Plan, and CFP Memo |
| `GET /api/d3-gallery` | `analytics.py` | Streamgraph, 12M Polar Radar, Prior→Recent Slopegraph, 365-Day Calendar, Transfer Chord Matrix, Avg-vs-Peak Dumbbell, and Yearly Box Plots |
| `GET /api/predictions` | `predictive.py`, `forecasting.py`, `clustering.py` | Month landing, bills due in 45 days, 12-month gap with ranges, model scores, spending eras, payee segments, unusual payments, month risk, and set-aside amounts. Every block has `available` |
| `GET /api/life-values` | `purpose.py` | Values, purpose reflection, life chapters, life spiral, and the 100-tile split of income |
| `GET /api/separation` | `separation.py` | Comparison of the two years before `life_event.date` with all complete months since. `available: false` with a `reason` when no date is set |
| `GET /api/investing` | `investing.py` | Holdings with money-weighted returns, habits, mistakes, steps, and a ten-year illustration |
| `GET /api/family-outlook` | `purpose.py` | Every family member with recorded support (`months: 0` = earlier than the last 12 months) and a 12-month support forecast |
| `GET /api/lending-emi` | `predictive.py` | Chance and expected amount of lent money returning, and EMI end dates |
| `GET /api/advisor-plan` | `advisor.py` | Ranked 12-step plan and the monthly gap bridge |
| `GET /api/advisor-notes` | `advisor.py` | `{element id: {insight, detail, action}}` for every panel, for the given filters |
| `GET /api/transactions` | `analytics.py` | Paginated ledger search supporting `year`, `month`, `ym`, `date`, `account`, `category`, `description`, `payee`, `note`, `kind`, `flow`, `search`, `member` (strict Category/Description/Payee match), and `counterparty` (payee, or description when blank). Page with `limit` (max 1000) and `offset` |
| `POST /api/sync` | `server.py` | Runs `run_smart_sync(force_full=full)` (`?full=false|true`, downloads `expense` + `income` per stale account), reloads `engine`, and returns `meta`. `409` if a sync is already running |
| `POST /api/reload` | `server.py` | Reloads `profile.json` (`?reset_profile=true` regenerates defaults) and rebuilds in-memory `engine` |
| `GET /api/export-pdf` | `server.py` | Headless Chrome/Edge A4 Landscape theme-aware (`?theme=dark|light&drill_viz=...&drill_inc_viz=...`) vector PDF download of all 16 tabs on A4 pages. `tab=<name>` exports one page, `panel=<element id>` one panel of it, and `part=true` only that chart; `view` repeats choices made in the page. `501` if no Chrome-family browser is found |
| `GET /api/export-page-png` | `server.py`, `png.py` | One page (`tab` is required) as a single tall PNG, or one panel in the shape of an A4 landscape sheet. Same parameters and errors as `/api/export-pdf` |
| `POST /api/export-panel-pdf` | `server.py` | A complete table with its notes as an A4 landscape PDF. `advice` adds the adviser's note; `as_html: true` returns a printable page instead |
| `POST /api/export-table-xlsx` | `xlsx.py` | `{title, headers, rows}` → `.xlsx` table with a coloured header, borders, filters, and real numbers |
| `GET /api/profile` | `server.py` | Returns active `FinanceProfile`, currency presets (`INR`/`USD`/`EUR`/`GBP`), and available data sources (`budgetpulse`, `imported_csv`) |
| `POST /api/profile` | `server.py` | Switches `active_source` (`budgetpulse` ↔ `imported_csv`), updates currency preset, taxonomy overrides, `life_values` (up to three), `life_event` (`{date, person}`), `investment_values` (`{name: value today}`), or `undelivered` (names of investments that were paid for but not received), persists `data/profile.json`, and reloads `engine` |
| `POST /api/import/preview` | `adapters.py` | Inspects uploaded CSV text and returns detected headers, 5 sample rows, and auto-suggested column mapping (single `amount` or split `debit`/`credit`), plus `detected_date_order` and `warnings` |
| `POST /api/import/commit` | `adapters.py` | Normalizes mapped CSV to isolated `data/imported_ledger.csv`, switches active source to `imported_csv`, and reloads `engine`. `import.warnings` lists skipped rows and assumptions |
