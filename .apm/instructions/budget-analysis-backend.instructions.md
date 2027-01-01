---
description: "Python backend, BudgetPulse Smart Sync, and financial domain rules for budget_analysis."
applyTo: "**/*.py"
---

# Budget Analysis Backend Engineering & Domain Standards

## Runtime & Dependencies
- **Python 3.11 must start the app.** Do not nest the same quotes inside an f-string (3.12 syntax); a test checks this.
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
- Replace files only with `replace_file()` from `app/files.py`, never with `os.replace` or `Path.replace`. On Windows a virus scanner or the search index can hold a file for a moment, and the plain call then fails with "Access is denied".
- Keep Windows corporate proxy SSPI fallback (`sys.platform == "win32"` + HTTP 407) isolated so macOS/Linux uses pure `requests.Session()`.

## Data Sources and Profiles (`app/sources/`, `app/ingest/`, `app/session.py`)
- **Depend on the interface.** The engine, the models, and the server use `LedgerSource` and `LedgerSession` only. Never import `export_budgetpulse` or test for a source id outside `app/sources/budgetpulse.py`. Ask for an ability with `isinstance(source, Syncable)`.
- **New source:** add a `LedgerSource` and list it in `default_registry()`. **New file format:** add a reader to `READERS`. **New final column:** add a `Field` to `FIELDS`; the mapping page is built from that list. Nothing else should need a change. See `docs/GENERIC_CSV_GUIDE.md`.
- **Every source has its own profile, ledger, and balances.** Change settings on a copy, then call `session.save(profile)`. Never write a profile file directly.
- **`app/ingest` is pure:** no settings, no engine, no HTTP. Guarantees to keep: headers match by whole words with debit/credit claimed before amount; the day/month order is decided for the whole column; a direction column is recognised by its values; unreadable cells are skipped and reported, never turned into 0; ledgers are replaced in one step.
- **Uploads are untrusted:** size limits, no XML declarations, and tokens and ids checked with a full pattern before they become a path.
- **No personal words in code.** Names, clinics, and places belong in the profile. Defaults must make sense for anybody; country-specific lists go into the profile too (`ride_words`).
- **Everything a user could disagree with is a setting.** Before you write a number, a limit, or a list of words into a calculation, add a `Rule` to `app/rules.py` and read it with `profile.rule(key)`. It then appears on the Settings page by itself, with its range, its check, and a reset. Never read `profile.rules` directly.
- **Roles, not names.** Text comes from `profile.in_words(name)` ("your wife") or `profile.label_of(name)` ("Wife"). They return the name only when `show_names` is on. Find people with `member_words()`, and the person of a divorce or separation with `profile.event_person()`; a stored name can be older than a rename. Use the relation of a family member (`wife`, `husband`, `partner`, `mother`, ...) and never a name from one ledger. The screen gets the same words from `labels` in `meta`.
- **Settings page (`app/settings_api.py`):** one `Section` per part, with `read()` and `change()`. The router gives `change()` a copy of the profile. Raise `ValueError` with a sentence for the user when a value is invalid; then nothing is saved. The answer holds only `meta` and that part. `session.save()` calls `engine.reclassify()`, which does not read the files again.
- **Long tasks** run in `BackgroundJob`. A request must answer within seconds, because Safari drops requests after about a minute.
- **One taxonomy:** Never add keyword lists to `ml_engine.py`, `deep_insights.py`, or `family_insights.py`. Use `t.pillar` for Needs/Wants/Luxury/Savings and `profile.has_tag(category, tag)` for `leak`, `obligation`, `religious`, `social`, `family`, `fixed`. Match keywords only through `keyword_pattern()` / `matches_any()`; plain substring checks once put "Health Policy" in Savings because it contains "lic".
- **Currency:** Format money with `profile.format_money()` and wrap INR-tuned thresholds in `profile.scaled()`. Never write a currency symbol in backend text.

## Money-Flow Semantics (Read Before Touching Any Total)
- `Transaction.kind` is `income`, `expense`, `refund`, `capital`, `transfer`, or `loan`. `BudgetEngine._assign_kinds_and_pillars()` sets it from the whole ledger.
  - `capital` = borrowed money (`financing_categories`) or withdrawals from Savings-pillar categories. **Never income.**
  - `refund` = money back in a category that is mostly spending. **Lowers the payment it belongs to; never income.**
- **Use `t.earned` for income and `t.spend` for spending.** `t.spend` is never negative: a refund is taken off the payment it belongs to (`t.returned`) and the refund row itself costs 0. What a bank loan paid (`t.financed`) is taken off too, because the EMIs are the spending. Lists that must show both use `t.is_spending`. Do not write `if t.amount > 0: income += ...`. For statistics about single payments or days use `t.own_paid`. The raw amount is only for prices, balances, and the ledger.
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
- **Solutions (`app/solutions/`):** every panel with a note needs one method `s_<id>` that returns `self.bad(problem, *steps, gain=...)` or `good(text, *steps)`; a test checks this. `money.py` holds today's money, `future.py` what lies ahead, `life.py` loans and people, `base.py` the shared tools. A step names a category, person, loan, or shop, an amount, and a time. Take amounts from the goal plan (`self.d`, `_levers`, `_row`), so that no panel contradicts the Goal Planner.
- `gain` is only for money that the steps free every month from now on. Money that comes later (an EMI that ends) or that the plan already counts (raises, `flow_plan`) goes into `result`, for example with `_grow()`. Say "No problem here" when nothing is wrong.
- Never suggest to pay less for health, or less to a family member or a place of worship by name; `_touchable()` filters payees.
- **Advice text (`app/advisor.py`, `app/panel_details.py`, `app/purpose.py`):** state the number, then one action. Do not promise returns, name products, or give tax or legal advice.
- **One-time or regular (`app/recurring.py`):** use `t.once`, set once for the whole ledger. An average, a forecast of bills, or a cut must not contain a single purchase as if it came every month. Use `build_one_time()` for what a usual year holds, and `usual_month()` (`purpose.py`) for a typical month. Do not write a second test for "regular".
- **Loans and what they paid for (`app/assets.py`):** an investment counts with its full price; EMIs are never part of an investment. Read links from `engine.loan_links`, and the loan of an entry from `engine.loan_names[t.description]`, because money received and EMIs can have different names. Never group loans by `t.description` alone, never match names elsewhere, and never use a word from one ledger.
- **Bank loans (`app/loans.py`):** read end, balance, rate, and the split into loan and interest from `build_emi_outlook()` only. What the user entered in `loan_terms` always wins over an estimate.
- **Goal planner (`app/goal.py`):** one calculation for everything (`_run()`); add a lever there and not in a second formula. The goal is saved with `session.save(profile, recompute=False)` and belongs into the memo key. How much a category may be cut is in `cut_limits`, not in the goal.
- **Statistics (`app/stats.py`, `app/economics.py`):** report how sure a result is, compare it with chance, and leave out what cannot be compared. Check every new figure against the real payments behind it before you trust it.
- **ML Lab (`app/ml_lab.py`, `app/learners.py`):** a new classifier needs a class in `learners.py` with `chance(rows)`, one line in `METHODS`, and a test on a known pattern and on noise. It never becomes a second forecast: the chance to plan with stays in `build_month_risk()`. Compare the best of several methods with the luck of as many tries. Every chart needs a sentence in `_says()` that agrees with its note, its test, and its picture. Give helpers of a note or solution mixin a prefix of their page, because all mixins share one class.
- **Notes per page:** the screen asks for `?tab=`. Never make a page wait for the notes of the whole report.
- **Page notes in their own module:** `separation.py`, `investing.py`, and `economics.py` keep their `n_`/`d_` note methods in a mixin (`SeparationNotes`, `InvestingNotes`, `EconomicsNotes`, `GoalNotes`) that `_PanelNotes` inherits. Do the same for a new page.
- **How advice is made:** no language model runs in the app. Python computes figures, conditions, and scores from the ledger, and fixed sentence patterns state the result. Every sentence needs a condition that can become false when the data changes. Only the guides in `panel_guide.js` are fixed text.
- **Read every column before judging a payment.** Notes and payees often say what a category hides: a repayment, a pilgrimage, treatment, or something paid for somebody else. Use `meaning_of()` (`purpose.py`) for the life value of a payment and `build_people()` (`people.py`) for money with people, and `build_owed()` for what the user owes them. Do not add up `Loan To` as lending. For every figure about debts with people test `t.is_debt`, not `t.kind == "loan"`: it respects what the user left out (`debt_rules` and `debt_query`, evaluated only in `app/debt_filter.py`). Show `engine.debt_hint(person)` as `counted` next to such a figure. `kind == "loan"` only keeps personal loans out of spending.
- **Private settings:** `life_event`, `meanings`, `investment_values`, `undelivered`, `goal`, `loan_terms`, `loan_assets`, `debt_rules`, `debt_query`, `payment_marks`, `cut_limits`, and `rules` live only in the profile (`data/` is ignored by git). Never put the date, names, or amounts in code, tests, or documents. Rules for both pages are in `docs/DOMAIN_RULES.md`.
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
   - Always exclude `Transfer`, compute **Net Direct Care = Outflows − Refunds** (`t.returned`; a member's income such as `Father's Income` does not). Bank loans tagged to family are reported separately in **both** directions (`bank_loan_borrowed`, `bank_loan_repaid`), because counting the funded spending and the EMIs would double-count. Track **`Loan To` vs. `Loan From`** in a dedicated timeline chart (`primary_loan_timeline`) plus a strictly primary-member **Aggregated Summary Table** grouped by `(Account, Category)` with an enriched **`Kind & Insight`** column (e.g. `Direct Care · Essential Needs (Net of Returns)`, `Direct Care · Medical`, `Loan · Lent (Pending)`) and an **`Exclude Loan To / Loan From`** checkbox (`#fam-agg-ex-loans`) synced to CSV/Excel/PDF exports.
   - Evidence Ledger defaults to **`All Family`** in both on-screen view and PDF/CSV/Excel exports; when a specific member filter pill is selected, only that member is exported.
   - Use `/api/transactions?member=<name>` for Family Care drawer clicks so drawer filtering matches chart attribution 1-to-1.
6. **Live Recalculation & Direct PDF Exports:** Every ML, CFP, Credit Health, EQ, Family Care, Utilization, and Self-Improvement endpoint computes dynamically from live `engine` (reloaded via `POST /api/sync` or `POST /api/reload`). Panels are exported by the report engine (`panel=<id>`); complete tables use `POST /api/export-panel-pdf` (A4 landscape).

## Server Safety (`app/server.py`)
- Keep `_same_origin_only`: unknown `Host` headers and cross-site writes get HTTP 403. New write endpoints must be `POST`, never `GET`.
- **Login (`app/auth.py`):** `_login_required` protects every path except `/login`, so a new endpoint needs nothing extra. Never add an exception to it. The login is on when `BUDGET_PASSWORD_HASH` is set, and `BUDGET_PUBLIC_HOST` without it must stop the start. Sessions are in memory, so run one worker only.
- **Export browser:** build its address with `_own_address()`, never with `request.base_url`, which can be the address of a proxy. Give it access with `login.ticket()`, which ends with the export.
- Render PDFs only through `_render_pdf()`. It kills the browser on timeout and treats a finished file as done, because Chrome on macOS can keep running after writing it. Without a browser it returns HTTP 501 and the UI prints instead. Keep the Content-Security-Policy in the panel PDF template.
- `/api/sync` answers 202 and works in the background; `/api/sync/status` ends with `meta`. `engine.version` changes on every reload, and `data_version` in `meta` tells open pages to redraw.

## Testing
- Run `uv run python -m unittest discover -s tests -t .` after every Python change. `tests/__init__.py` redirects all `BUDGET_*` paths to a temp directory, so never import `app` before it and never point tests at `data/`. Always keep `-t .`: without it unittest skips `tests/__init__.py`, and tests once deleted the real ledger that way. As a second guard, every test file has `import tests` before its first `app` import.
- Every bug fix needs a test that fails without the fix. Sync tests use the fake server in `tests/test_sync.py`; never call BudgetPulse from tests.
- **Excel (`app/xlsx.py`):** every export is a formatted table: coloured header with filter buttons, borders, shaded rows, real numbers and percentages, a frozen header, and A4 landscape print settings. Cell styles are collected by `_Styles`; the look of each cell comes from the page (`looks`). Open a sample in Excel after a change, because Excel is stricter than other readers.
