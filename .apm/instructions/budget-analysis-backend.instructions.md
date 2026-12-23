---
description: "Python backend, BudgetPulse Smart Sync, and financial domain rules for budget_analysis."
applyTo: "**/*.py"
---

# Budget Analysis Backend Engineering & Domain Standards

## Runtime & Dependencies
- Target Python `>=3.11` (compatible with macOS 3.11–3.14 and Windows 3.14) managed exclusively via `uv` (`uv add`, `uv sync`, `uv run`).
- Keep analytics pure Python stdlib (`csv`, `collections`, `math`, `statistics`, `datetime`) — do **not** add heavy native wheels like `pandas`/`numpy` so startup stays <150ms and installs cleanly behind corporate proxies.
- **Privacy (hard rule):** Never commit or push `.env` or anything in `data/` (real personal finances; both are gitignored). Never use `git add -f` on them, and never paste real ledger rows into code, tests, docs, or commit messages. Use `examples/` or synthetic rows instead.
- **Centralized Path Config (`config.json` + `app/config.py`):** Never hardcode `profile.json`, `imported_ledger.csv`, or BudgetPulse CSV paths in modules — always read from `app.config.settings` (supports `BUDGET_*` env overrides).
- **Cross-Platform Launchers & No-Cache Static Middleware:** Keep `run_app.sh` and `run_app.command` tracked as `100755` with LF enforced via `.gitattributes`, and export `$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin` in `PATH` so macOS Finder double-clicks always find `uv` (Apple Silicon & Intel). Keep `_no_cache_static` middleware (`Cache-Control: no-store`) in `app/server.py` so macOS Safari/Chrome always load fresh JS/CSS after `git pull`.

## BudgetPulse Sync Architecture (`export_budgetpulse.py`)
- BudgetPulse (`/tools/export_submit`) times out / returns `HTTP 500` on large accounts when exporting `"all"`. Always export every changed account in **two separate requests (`expense` then `income`)** — never request `"all"`.
- Decode HTML entities (`&#8360;` Rupee symbol) **before** stripping non-numeric characters when parsing `/accounts`.
- **Smart Sync decides per account in `_needs_refresh()`:** download when the cache is incomplete or invalid, the balance changed, there is activity in the last `RECENT_ACTIVITY_DAYS` (35), or the cache is older than `CACHE_MAX_AGE_DAYS` (7). A balance comparison alone misses edits such as a new category.
- **Never destroy good data (order matters):** download into a staging directory → validate with `_csv_problem()` (BudgetPulse can return a login page with HTTP 200) → `os.replace()` both files of an account → merge → write `account_initial_balances.csv` **last**, because a matching balance marks the account as up to date.
- **One decision path, two transports:** `RequestsTransport` and `PowerShellTransport` only move bytes. Put sync rules in `_sync_account_files()`, never in the PowerShell script.
- Keep Windows corporate proxy SSPI fallback (`sys.platform == "win32"` + HTTP 407) isolated so macOS/Linux uses pure `requests.Session()`.

## Isolated Generic CSV & Profile System (`app/profile.py`, `app/adapters.py`)
- **Zero Impact on BudgetPulse Flow:** Keep `"budgetpulse"` as the default `active_source`. Generic CSV uploads normalize into a separate ledger (`settings.imported_ledger_path`), leaving BudgetPulse CSVs & sync untouched.
- **Profile-Driven Rules (`data/profile.json`, auto-generated on first `load_profile()`):** Currency presets, `transfer_categories`, `loan_categories`, `financing_categories`, `income_categories`, `category_tags`, `pillar_keywords`, `category_overrides`, `family_members`, and `savings_targets` all live in `FinanceProfile`.
- **One taxonomy:** Never add keyword lists to `ml_engine.py`, `deep_insights.py`, or `family_insights.py`. Use `t.pillar` for Needs/Wants/Luxury/Savings and `profile.has_tag(category, tag)` for `leak`, `obligation`, `religious`, `social`, `family`, `fixed`. Match keywords only through `keyword_pattern()` / `matches_any()`; plain substring checks once put "Health Policy" in Savings because it contains "lic".
- **Currency:** Format money with `profile.format_money()` and wrap INR-tuned thresholds in `profile.scaled()`. Never write a currency symbol in backend text.
- **Generic CSV Adapter (`app/adapters.py`):** Supports single signed `Amount` and split `Debit`/`Credit`. Keep these guarantees: headers match by whole words with debit/credit claimed before amount; day/month order is decided for the **whole column**, never per row; unreadable cells are skipped and reported in `warnings`, never turned into 0 or a crash; the output file is replaced atomically.

## Money-Flow Semantics (Read Before Touching Any Total)
- `Transaction.kind` is `income`, `expense`, `refund`, `capital`, `transfer`, or `loan`. `BudgetEngine._assign_kinds_and_pillars()` sets it from the whole ledger.
  - `capital` = borrowed money (`financing_categories`) or withdrawals from Savings-pillar categories. **Never income.**
  - `refund` = money back in a category that is mostly spending. **Reduces that spending; never income.**
- **Use `t.earned` for income and `t.spend` for spending** (refunds are negative, so sums are net). Do not write `if t.amount > 0: income += ...`. Use raw `t.amount < 0` only for per-transaction statistics such as sizes, weekdays, or counts.
- `expense` includes EMIs and money moved to savings. `net_savings = income - (expense - invested)`, so saving is not counted as spending.
- KPI totals, drilldown totals, and 4-pillar totals must match for the same filters (`tests/test_metrics.py`).
- **Complete months:** use `engine.complete_months()` for "last 12 months", training data, and comparisons; never slice `[-13:-1]`. Start projections from `engine.projection_base_net_worth(account)`.
- **Account filter:** use `engine.net_worth_totals(account)` for filtered net worth, and pass `account` through every filtered endpoint.

## Models and Advice
- **One forecast:** every panel uses `build_forecast()` in `app/forecasting.py`. Do not add a second forecast or a quick average elsewhere.
- **Test before you trust:** a predictive model must be scored on months it has not seen and compared with a simple guess. If it has no skill, return `useful: False`, fall back to history, and say so in the text (see `build_month_risk`). Never hide a poor score.
- **Group counts come from the data:** use `best_clusters()` (silhouette), not a fixed `k`.
- **Cache heavy work** with `engine.memo(key, build)`. It clears on reload. Never change a memoised result.
- **Empty and small ledgers are normal** (imported CSVs). Return `{"available": False}`; `tests/test_models.py` runs every builder on an empty, a two-row, and a one-year ledger.
- **Advice text (`app/advisor.py`, `app/panel_details.py`, `app/purpose.py`):** state the number, then one action. Do not promise returns, name products, or give tax or legal advice.
- **Page notes in their own module:** `separation.py` and `investing.py` keep their `n_`/`d_` note methods in a mixin (`SeparationNotes`, `InvestingNotes`) that `_PanelNotes` inherits. Do the same for a new page.
- **How advice is made:** no language model runs in the app. Python computes figures, conditions, and scores from the ledger, and fixed sentence patterns state the result. Every sentence needs a condition that can become false when the data changes. Only the guides in `panel_guide.js` are fixed text.
- **Read every column before judging a payment.** Notes and payees often say what a category hides: a repayment, a pilgrimage, treatment, or something paid for somebody else. Use `meaning_of()` (`purpose.py`) for the life value of a payment and `build_people()` (`people.py`) for money with people. Do not add up `Loan To` as lending.
- **Private settings:** `life_event`, `meanings`, `investment_values`, and `undelivered` live only in the profile (`data/` is ignored by git). Never put the date, names, or amounts in code, tests, or documents. Rules for both pages are in `docs/DOMAIN_RULES.md`.
- **Sensitive topics:** advice must skip categories in `profile.quiet_topics` (`loud()` / `matches_any`). Only notes whose id contains `sep` may name them (`_may_say()`). Data tables may still list them. Purpose text is a reflection, never a verdict, and must say that money cannot show time or love. Do not guess why someone stopped receiving support.
- **Values:** `profile.classify_value()` maps categories to values. `life_values` holds the three the user chose.

## Financial Domain Rules (Must Preserve)
1. **Credit Cards Signed Ledger:** Negate positive Credit Card balances from BudgetPulse (`-starting_balance`, `-current_balance`) for net worth math. Negate, do not use `-abs()`: a negative value is an overpaid card, which is an asset.
2. **Live Account Balances:** Use `budgetpulse_balance` (`signed_current_balance`) for Account Balances Waterfall & Net Worth KPIs, while preserving `computed_balance` and `reconciliation_diff` in the Reconciliation table. In Generic CSV mode (no balances CSV), synthesize `AccountInfo` from transactions.
3. **4-Level Drilldown Hierarchy:** Always build `Category -> Description -> Payee -> Note` with no category/payee truncation.
4. **Category Classifications:**
   - `Transfer` excluded by default from operating Income/Expense (`exclude_transfers=true`).
   - `Loan To` & `Loan From` excluded by default from operating budget (`exclude_loans=true`), never include `Gift` in Loans (`kind == "loan"` strictly filters Loan To/From).
   - `LIC Premium` and `Parents LIC Premium` are classified as **Savings** / **Wealth & Assets**.
   - **Borrower Debt Loyalty:** Exclude net lenders (`returned > lent * 1.15` and `returned - lent > 10000`) and cap borrower return rate at `100.0%`.
5. **Family Care & Support (`app/family_insights.py`):**
   - Match profile-configured `family_members` **strictly via `Category`, `Description`, and `Payee`** — **NEVER** match `Account Name` (payment instruments) or free-text `Note`.
   - Separate `Parents (Mother & Father)` (`parent`/`parents`) from `Shared Family` (`marriage`/`wedding`/`family`).
   - Always exclude `Transfer`, compute **Net Direct Care = Outflows − Refunds** (only `kind == "refund"` counts as returned; a member's income such as `Father's Income` does not). Bank loans tagged to family are reported separately in **both** directions (`bank_loan_borrowed`, `bank_loan_repaid`), because counting the funded spending and the EMIs would double-count. Track **`Loan To` vs. `Loan From`** in a dedicated timeline chart (`primary_loan_timeline`) plus a strictly primary-member **Aggregated Summary Table** grouped by `(Account, Category)` with an enriched **`Kind & Insight`** column (e.g. `Direct Care · Essential Needs (Net of Returns)`, `Direct Care · Medical`, `Loan · Lent (Pending)`) and an **`Exclude Loan To / Loan From`** checkbox (`#fam-agg-ex-loans`) synced to CSV/Excel/PDF exports.
   - Evidence Ledger defaults to **`All Family`** in both on-screen view and PDF/CSV/Excel exports; when a specific member filter pill is selected, only that member is exported.
   - Use `/api/transactions?member=<name>` for Family Care drawer clicks so drawer filtering matches chart attribution 1-to-1.
6. **Live Recalculation & Direct PDF Exports:** Every ML, CFP, Credit Health, EQ, Family Care, Utilization, and Self-Improvement endpoint computes dynamically from live `engine` (reloaded via `POST /api/sync` or `POST /api/reload`). Panels are exported by the report engine (`panel=<id>`); complete tables use `POST /api/export-panel-pdf` (A4 landscape).

## Server Safety (`app/server.py`)
- Keep `_same_origin_only`: unknown `Host` headers and cross-site writes get HTTP 403. New write endpoints must be `POST`, never `GET`.
- Render PDFs only through `_render_pdf()`. It kills the browser on timeout and treats a finished file as done, because Chrome on macOS can keep running after writing it. Without a browser it returns HTTP 501 and the UI prints instead. Keep the Content-Security-Policy in the panel PDF template.
- `/api/sync` holds `_sync_lock` (HTTP 409 when busy) and returns `meta` so the UI can refresh its filters.

## Testing
- Run `uv run python -m unittest discover -s tests -t .` after every Python change. `tests/__init__.py` redirects all `BUDGET_*` paths to a temp directory, so never import `app` before it and never point tests at `data/`.
- Every bug fix needs a test that fails without the fix. Sync tests use the fake server in `tests/test_sync.py`; never call BudgetPulse from tests.
- **Excel (`app/xlsx.py`):** every export is a formatted table: coloured header with filter buttons, borders, shaded rows, real numbers and percentages, a frozen header, and A4 landscape print settings. Style numbers in `_cell()` must match the order in `_styles()`. Open a sample in Excel after a change, because Excel is stricter than other readers.
