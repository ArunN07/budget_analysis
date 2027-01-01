# REST API Reference (`app/server.py`)

Base URL (local): `http://127.0.0.1:8050`

Common query parameters supported by filtered endpoints:
- `year`: `"ALL"` or 4-digit year (e.g. `"2026"`)
- `month`: `"ALL"` or `"1"`–`"12"`
- `account`: `"ALL"` or exact Account Name (e.g. `"HDFC Bank"`)
- `exclude_transfers`: `true` | `false` (default `true`)
- `exclude_loans`: `true` | `false` (default `true` on analytics, `false` on `/api/transactions`)

Requests with an unknown `Host` header, and writes sent by another website, return `403`. Errors use `{"detail": "..."}`.

With `BUDGET_PASSWORD_HASH` set, every address except `/login` needs the session cookie. Without it, `GET /` redirects to `/login` and everything else returns `401`.

| Method & Path | Module | Purpose |
|---|---|---|
| `GET /` | `server.py` | Serves `app/static/index.html` (supports `?print_mode=1&theme=dark|light&...` for PDF capture) |
| `GET /login`, `POST /login`, `POST /logout` | `auth.py` | Sign-in page, sign in with `{password}` (`401` if wrong, `429` with `Retry-After` after five wrong ones), and sign out |
| `GET /api/meta` | `analytics.py` | Available `years`, `months_by_year`, `accounts`, date range, total transaction count, `partial_month`, `default_year` / `default_month` (latest complete month), active `currency`/`locale`/`compact_style`, `source` (`id`, `label`, `can_sync`), `pages_off`, `export_table_rows` (configured table row limit for PDF reports & PNG exports), `data_version` (changes with every reload), `can_export_pdf`, and `login` (whether a login is set up) |
| `GET /api/overview` | `analytics.py` | Filtered KPIs (incl. `invested`, `capital_inflow`; net worth follows `account`), monthly `cashflow` (income, expense, 3M avg, running Net Worth), 14-year `yearly` evolution, and `trend` (up to 24 months ending at a selected month, each with `selected`) |
| `GET /api/accounts` | `analytics.py` | All 20 accounts (`signed_initial_balance`, `transactions_net`, `computed_balance`, `budgetpulse_balance`, `reconciliation_diff`), live totals, and 48M `assets_vs_debt` |
| `GET /api/drilldown` | `analytics.py` | 4-level `Category → Description → Payee → Note` hierarchy (`flow=expense|income`) + top-6 multi-year `trends` |
| `GET /api/budget-buckets` | `analytics.py` | 4-pillar (`Needs`, `Wants`, `Luxury`, `Savings`) totals, 50/20/10/20 benchmark, yearly stacked evolution, and full category mapping |
| `GET /api/heatmap` | `analytics.py` | Year × Month spending intensity cells (filtered by `year`, `month`, `account`) |
| `GET /api/daily-expenses` | `analytics.py` | Top 25 highest-expense dates, daily timeline (`1–31` when single Year+Month selected), and Day-of-Month (1–31) pattern |
| `GET /api/sankey` | `analytics.py` | (Supports `account`) Income Categories → Cash Pool → Top 14 Expense Categories + `Other Expenses (N)` + Net Savings, plus `total_income`, `total_expense`, and `net_flow` |
| `GET /api/forecast` | `analytics.py` | Legacy seasonal damped-trend forecast (kept for backwards compatibility) |
| `GET /api/ml-analysis` | `ml_engine.py`, `forecasting.py` | Shared forecast with what-if sliders, `model_metrics` (usual miss, skill against a simple guess, how often the 80% range held), month and category clusters, correlations, Financial Health Score, Credit Health, and Behavioral Intelligence |
| `GET /api/credit-health` | `ml_engine.py` | Live Credit Health Score (0–100), per-card scorecard, risk flags, and top 12M CC categories |
| `GET /api/behavioral-insights` | `ml_engine.py` | Borrower Debt Return Loyalty (All-Time), ranked Money Leaks, and Luxury Audit verdict |
| `GET /api/loan-analytics` | `deep_insights.py` | Bank/EMI breakdown, Debt-to-Income % trend, Loan-month Utilization Donut, and K-Means++ Borrower Risk Clusters |
| `GET /api/category-pros-cons` | `deep_insights.py` | A/B/C graded Pros & Cons scorecard for every Expense and Income category (YoY %, CV %, share %) |
| `GET /api/eq-report` | `deep_insights.py` | Five money-EQ skills (`score`, `evidence`, `formula`, `step`), Family Care, Social/Dharma & Religious breakdown, and Salary Worth verdict |
| `GET /api/family-care` | `family_insights.py` | Verifiable Family Care & Support breakdown for the people in the settings (direct expenses vs. loans, multi-year timeline, cumulative care of the main person, and Evidence Ledger) |
| `GET /api/utilization-savings` | `family_insights.py` | Week-of-Month spending pattern (`Filtered`), 24-Month 100% Income Allocation (`Overall Data`), IT Layoff Survival Runway (3M/6M/12M), Pay-Yourself-First Salary Blueprint, and 24M Savings Step-Up Curve |
| `GET /api/self-improvement` | `deep_insights.py` | Prioritized 30d/90d/12m action plan with Effort vs. Impact matrix and 12M Current vs. Improved Net Worth curve |
| `GET /api/timeseries-management` | `deep_insights.py` | Rolling 12M Savings Rate %, Day 1–31 Payday Cash Depletion Curve, and 3M vs. 12M Momentum Crossover |
| `GET /api/cfp-advisory` | `deep_insights.py` | Emergency Fund Runway, Fixed Commitment Ratio, FI 25× Progress (`wealth_contributed` − `wealth_withdrawn`), Income Dependency, 5-Year 12% CAGR Plan, and CFP Memo |
| `GET /api/d3-gallery` | `analytics.py` | Streamgraph, 12M Radial Area (Min–Max & Q25–Q75 bands + Avg Income/Expense), Multi-Year 12M Slopegraph (up to 4 consecutive 12M windows), 365-Day Calendar, Transfer Chord Matrix, Avg-vs-Peak Dumbbell, and Yearly Box Plots |
| `GET /api/predictions` | `predictive.py`, `forecasting.py`, `clustering.py` | Month landing, bills due in 45 days, 12-month gap with ranges, model scores, spending eras, payee segments, unusual payments, month risk, and set-aside amounts. Every block has `available` |
| `GET /api/life-values` | `purpose.py` | Values, purpose reflection, life chapters, life spiral, and the 100-tile split of income |
| `GET /api/separation` | `separation.py` | Comparison of the two years before `life_event.date` with all complete months since. `available: false` with a `reason` when no date is set |
| `GET /api/investing` | `investing.py` | Holdings with money-weighted returns, habits, mistakes, steps, and a ten-year illustration |
| `GET /api/goal` | `goal.py` | The plan for the saved goal, or an example (`is_set: false`): answer, path, cuts per category, bridge, loans, years and returns, other ways, steps, and one solution per page |
| `POST /api/goal` | `goal.py` | Saves `{target, years, return_pct, return_range, income_growth_pct, price_rise_pct, start, keep_value, count_people, one_time_year}` and returns the plan. `{}` removes the goal and keeps the limits of the categories. The ledger is not computed again |
| `GET /api/goal/pages`, `GET /api/goal/payees?category=` | `goal.py` | The solutions for all pages (empty without a goal); the payees of one category with their part of the cut |
| `GET /api/ml-lab` | `ml_lab.py`, `learners.py` | The contest of nine methods (`auc`, `skill_pct`, `passed`, `roc`, test folds), one block per method, hidden states, PCA, the learned rule, `causes` (what makes a month costly), `months` (cost and main reasons of each month), `says` (per chart: `text`, and `use`: `yes`, `no`, or `how`), and `map` with the verdict on all 20. `available: false` with `reason` below 60 complete months |
| `GET /api/economics` | `economics.py`, `stats.py` | Trend and season, vital ratios, cycle, prices, real income, movers, elasticity, response to income, memory, payment sizes, stress test, and statistics per category. Each block that can lack data has `available` and `reason` |
| `GET /api/economics/movers?category=` | `economics.py` | The payees that moved one category |
| `GET /api/family-outlook` | `purpose.py` | Every family member with recorded support (`months: 0` = earlier than the last 12 months) and a 12-month support forecast |
| `GET /api/lending-emi` | `predictive.py`, `people.py` | Chance and expected amount of lent money returning, and every running loan: end, balance, `repaid`, `interest_paid`, `next_repaid`, `received`, and the `asset` it paid for. `owed`: everybody you owe money (`owed`, `borrowed`, `paid`, `since`, `last_paid`, `what`) |
| `GET /api/settings/{part}` | `settings_api.py` | One part of the Settings page: `loans`, `debts`, `investments`, `payments`, `rules`, or `you`. `404` for another name |
| `POST /api/settings/{part}` | `settings_api.py` | Saves one change and answers `{meta, section}`. `400` with the reason when it is not valid; then nothing is changed. Bodies: see below |
| `GET /api/advisor-plan` | `advisor.py` | Ranked 12-step plan and the monthly gap bridge |
| `GET /api/advisor-notes` | `advisor.py` | `{element id: {insight, detail, action, solution}}` for every panel, for the given filters. `solution` is `{ok, problem, steps, result}`, or null with less than a year of data. `tab=<page>` returns only that page and is about ten times faster |
| `GET /api/transactions` | `analytics.py` | Paginated ledger search supporting `year`, `month`, `ym`, `date`, `account`, `category`, `description`, `payee`, `note`, `kind`, `flow`, `search`, `member` (strict Category/Description/Payee match), and `counterparty` (payee, or description when blank). Page with `limit` (max 1000) and `offset`. `cost` is your own spending: without money that came back (`returned`) and without what a bank loan paid (`financed`). Both are also given per row. With `kind=loan` or `member`, personal loans that the user left out are not listed; `left_out` counts them |
| `POST /api/sync` | `server.py`, `jobs.py` | Starts a sync of the open source in the background and answers `202` at once (`?full=true` for everything). `409` if one is running, `400` if the source has no live connection |
| `GET /api/sync/status` | `server.py`, `jobs.py` | `{status: idle, running, done, or failed, message, seconds, result, error}`; with `meta` once it is done |
| `POST /api/reload` | `session.py` | Reads the settings and files of the open source again and rebuilds the engine |
| `GET /api/export-pdf` | `server.py` | Headless Chrome/Edge A4 Landscape theme-aware (`?theme=dark|light&drill_viz=...&drill_inc_viz=...`) vector PDF download of all pages that are switched on on A4 pages. `tab=<name>` exports one page, `panel=<element id>` one panel of it, and `part=true` only that chart; `view` repeats choices made in the page. `501` if no Chrome-family browser is found |
| `GET /api/export-page-png` | `server.py`, `png.py` | One panel (`tab` and `panel` are both required; whole-page PNG is disabled) in the shape of an A4 landscape sheet. Tables are capped to `export_table_rows` (default 20). Same filter parameters and errors as `/api/export-pdf` |
| `POST /api/export-panel-pdf` | `server.py` | `{title, subtitle, body_html, theme, as_html}` → a complete table with its notes as an A4 landscape PDF, drawn with the style sheet of the app. `as_html: true` returns a printable page instead |
| `POST /api/export-table-xlsx` | `xlsx.py` | `{title, headers, rows, looks}` → `.xlsx` table with a coloured header, borders, filters, and real numbers. `looks` (optional) has one entry per cell or `null`: `{runs: [{text, color, bold, italic, small}], fill, right}`, colours as `RRGGBB` |
| `GET /api/profile` | `server.py` | Settings (`FinanceProfile`) of the open source, and the currency presets |
| `POST /api/profile` | `server.py` | Changes settings of the open source: currency, category lists, `category_overrides`, `family_members`, `pages_off`, `life_values` (up to three), `life_event` (`{date, kind, relation, person}`), `investment_values`, or `undelivered` |
| `GET /api/setup` | `setup_api.py` | The first two parts of the Settings page: sources with payments per month, final columns, categories with their meaning and limit, and accounts |
| `POST /api/setup/source`, `POST /api/setup/source/remove` | `setup_api.py` | `{id}`: open or remove a source. BudgetPulse cannot be removed |
| `POST /api/uploads?name=` | `setup_api.py`, `ingest/` | The raw file is the request body (at most 60 MB). Returns a `token`, the columns, a suggested mapping, and `remembered` if a file with the same columns was loaded before |
| `POST /api/uploads/preview` | `setup_api.py` | `{token, mapping, currency_code}` → totals, first rows in the final columns, and warnings. Stores nothing |
| `POST /api/uploads/commit` | `setup_api.py` | Same, plus `label` for a new data set or `source_id` to add to one. Opens the data set |
| `POST /api/setup/categories` | `setup_api.py` | `{changes: {category: {role, pillar, limit}}}`; `auto` returns to the automatic choice. `limit` is the most that a goal may cut, in percent |
| `POST /api/setup/accounts` | `setup_api.py` | `{accounts: {name: {type, balance}}}` for uploaded data sets |

## Bodies of `POST /api/settings/{part}`

| Part | Body |
|---|---|
| `loans` | `{loan, terms: {tenure (months), first_emi (YYYY-MM), rate, amount, left}}`, all terms optional, `{}` returns to the estimate. `{loan, asset}` links the loan to an investment or to a new name; `""` means that it paid for nothing you own, `null` returns to the automatic link |
| `debts` | `{person, rule, was}` with `rule`: `{never: true}` or `{start (YYYY-MM-DD), only: [{column, how, value}]}`; all parts optional, `null` removes the rule. `how` is `is`, `is_not`, `has`, or `has_not` for `Note`, `Description`, `Category`, `Account`, and `Payee`, and `min` or `max` for `Amount` and `Date`. `was` is the name that the row had before. A person can have one rule only.<br>`{query}` sets the query for everybody; `""` removes it. The answer names texts that are in no entry (`unknown`) and people whom the query names although all their entries count (`idle`) |
| `investments` | `{name, value}`: the full price today, without taking off a loan; `null` removes it. `{name, waiting: true}` marks something that was paid for but not received |
| `payments` | `{marks: {id: "once", "again", or null}}` for purchases; `{marks: {bill id: "no" or null}}` for something that is not a yearly bill |
| `rules` | `{rules: {key: value}}`; `null` returns to the default |
| `you` | Any of `show_names`, `people`, `event` (`{date, kind, relation, person}`), `values`, `pages_off`, `currency` (code) |
