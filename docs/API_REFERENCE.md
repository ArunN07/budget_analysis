# REST API Reference (`app/server.py`)

Base URL (local): `http://127.0.0.1:8050`

Common query parameters supported by filtered endpoints:
- `year`: `"ALL"` or 4-digit year (e.g. `"2026"`)
- `month`: `"ALL"` or `"1"`–`"12"`
- `account`: `"ALL"` or exact Account Name (e.g. `"HDFC Bank"`)
- `exclude_transfers`: `true` | `false` (default `true`)
- `exclude_loans`: `true` | `false` (default `true` on analytics, `false` on raw ledger)

| Method & Path | Module | Purpose |
|---|---|---|
| `GET /` | `server.py` | Serves `app/static/index.html` (supports `?print_mode=1&theme=dark|light&...` for PDF capture) |
| `GET /api/meta` | `analytics.py` | Available `years`, `months_by_year`, `accounts`, date range, total transaction count, active `currency`/`locale`/`compact_style`, and `active_source` |
| `GET /api/overview` | `analytics.py` | Filtered KPIs, monthly `cashflow` (income, expense, 3M avg, running Net Worth), and 14-year `yearly` evolution |
| `GET /api/accounts` | `analytics.py` | All 20 accounts (`signed_initial_balance`, `transactions_net`, `computed_balance`, `budgetpulse_balance`, `reconciliation_diff`), live totals, and 48M `assets_vs_debt` |
| `GET /api/drilldown` | `analytics.py` | 4-level `Category → Description → Payee → Note` hierarchy (`flow=expense|income`) + top-6 multi-year `trends` |
| `GET /api/budget-buckets` | `analytics.py` | 4-pillar (`Needs`, `Wants`, `Luxury`, `Savings`) totals, 50/20/10/20 benchmark, yearly stacked evolution, and full category mapping |
| `GET /api/heatmap` | `analytics.py` | Year × Month spending intensity cells (filtered by `year`, `month`, `account`) |
| `GET /api/daily-expenses` | `analytics.py` | Top 25 highest-expense dates, daily timeline (`1–31` when single Year+Month selected), and Day-of-Month (1–31) pattern |
| `GET /api/sankey` | `analytics.py` | Income Categories → Cash Pool → Top 14 Expense Categories + `Other Expenses (N)` + Net Savings |
| `GET /api/forecast` | `analytics.py` | Legacy seasonal damped-trend forecast (kept for backwards compatibility) |
| `GET /api/ml-analysis` | `ml_engine.py` | Auto-tuned Holt-Winters + MAD outlier winsorization + 500-path Monte Carlo, K-Means++ Month & Category clusters, Pearson correlations, Financial Health Score, Credit Health, and Behavioral Intelligence |
| `GET /api/credit-health` | `ml_engine.py` | Live Credit Health Score (0–100), per-card scorecard, risk flags, and top 12M CC categories |
| `GET /api/behavioral-insights` | `ml_engine.py` | Borrower Debt Return Loyalty (All-Time), ranked Money Leaks, and Luxury Audit verdict |
| `GET /api/loan-analytics` | `deep_insights.py` | Bank/EMI breakdown, Debt-to-Income % trend, Loan-month Utilization Donut, and K-Means++ Borrower Risk Clusters |
| `GET /api/category-pros-cons` | `deep_insights.py` | A/B/C graded Pros & Cons scorecard for every Expense and Income category (YoY %, CV %, share %) |
| `GET /api/eq-report` | `deep_insights.py` | Emotional Quotient 5-pillar radar, Family Care, Social/Dharma & Religious breakdown, and Salary Worth verdict |
| `GET /api/family-care` | `family_insights.py` | Verifiable Family Care & Support breakdown for Shwetha, Mother, Father, and Shared Family (direct expenses vs. loans, multi-year timeline, Shwetha cumulative care, and Evidence Ledger) |
| `GET /api/utilization-savings` | `family_insights.py` | Week-of-Month spending pattern (`Filtered`), 24-Month 100% Income Allocation (`Overall Data`), IT Layoff Survival Runway (3M/6M/12M), Pay-Yourself-First Salary Blueprint, and 24M Savings Step-Up Curve |
| `GET /api/self-improvement` | `deep_insights.py` | Prioritized 30d/90d/12m action plan with Effort vs. Impact matrix and 12M Current vs. Improved Net Worth curve |
| `GET /api/timeseries-management` | `deep_insights.py` | Rolling 12M Savings Rate %, Day 1–31 Payday Cash Depletion Curve, and 3M vs. 12M Momentum Crossover |
| `GET /api/cfp-advisory` | `deep_insights.py` | Emergency Fund Runway, Fixed Commitment Ratio, FI 25× Progress, Income Dependency, 5-Year 12% CAGR Plan, and CFP Memo |
| `GET /api/d3-gallery` | `analytics.py` | Streamgraph, 12M Polar Radar, Prior→Recent Slopegraph, 365-Day Calendar, Transfer Chord Matrix, Avg-vs-Peak Dumbbell, and Yearly Box Plots |
| `GET /api/transactions` | `analytics.py` | Paginated ledger search supporting `year`, `month`, `ym`, `date`, `account`, `category`, `description`, `payee`, `note`, `kind`, `flow`, `search`, and `member` (strict Category/Description/Payee match) |
| `POST /api/sync` | `server.py` | Runs `run_smart_sync(force_full=full)` (`?full=false|true`, exports `expense` + `income` per changed account) and reloads `engine` live |
| `POST /api/reload` | `server.py` | Reloads `config.json` & `profile.json` (`?reset_profile=true` regenerates defaults) and rebuilds in-memory `engine` |
| `GET /api/export-pdf` | `server.py` | Headless Chrome/Edge A4 Landscape theme-aware (`?theme=dark|light&drill_viz=...&drill_inc_viz=...`) vector PDF download across all 13 tabs |
| `POST /api/export-panel-pdf` | `server.py` | Direct server-side Headless Chrome/Edge A4 Landscape PDF download for any single chart SVG or full unclipped table |
| `GET /api/profile` | `server.py` | Returns active `FinanceProfile`, currency presets (`INR`/`USD`/`EUR`/`GBP`), and available data sources (`budgetpulse`, `imported_csv`) |
| `POST /api/profile` | `server.py` | Switches `active_source` (`budgetpulse` ↔ `imported_csv`), updates currency preset or taxonomy overrides, persists `data/profile.json`, and reloads `engine` |
| `POST /api/import/preview` | `adapters.py` | Inspects uploaded CSV text and returns detected headers, 5 sample rows, and auto-suggested column mapping (single `amount` or split `debit`/`credit`) |
| `POST /api/import/commit` | `adapters.py` | Normalizes mapped CSV to isolated `data/imported_ledger.csv`, switches active source to `imported_csv`, and reloads `engine` |
