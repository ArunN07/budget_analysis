---
description: "Python backend, BudgetPulse Smart Sync, and financial domain rules for budget_analysis."
applyTo: "**/*.py"
---

# Budget Analysis Backend Engineering & Domain Standards

## Runtime & Dependencies
- Target Python `>=3.11` (compatible with macOS 3.11–3.14 and Windows 3.14) managed exclusively via `uv` (`uv add`, `uv sync`, `uv run`).
- Keep analytics pure Python stdlib (`csv`, `collections`, `math`, `statistics`, `datetime`) — do **not** add heavy native wheels like `pandas`/`numpy` so startup stays <150ms and installs cleanly behind corporate proxies.
- Never hardcode credentials or commit `.env` (gitignored). Note: `data/` push is intentionally enabled by user in `.gitignore`.
- **Centralized Path Config (`config.json` + `app/config.py`):** Never hardcode `profile.json`, `imported_ledger.csv`, or BudgetPulse CSV paths in modules — always read from `app.config.settings` (supports `BUDGET_*` env overrides).
- **Cross-Platform Launchers & No-Cache Static Middleware:** Keep `run_app.sh` and `run_app.command` tracked as `100755` with LF enforced via `.gitattributes`, and export `$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin` in `PATH` so macOS Finder double-clicks always find `uv` (Apple Silicon & Intel). Keep `_no_cache_static` middleware (`Cache-Control: no-store`) in `app/server.py` so macOS Safari/Chrome always load fresh JS/CSS after `git pull`.

## BudgetPulse Sync Architecture (`export_budgetpulse.py`)
- BudgetPulse (`/tools/export_submit`) times out / returns `HTTP 500` on large accounts when exporting `"all"`. Always export every changed account in **two separate requests (`expense` then `income`)** — never request `"all"`.
- Decode HTML entities (`&#8360;` Rupee symbol) **before** stripping non-numeric characters when parsing `/accounts`.
- Default to **Smart / Incremental Sync**: fetch `/accounts`, compare `Initial Balance|Current Balance` against `account_initial_balances.csv`, and only re-download changed accounts into `data/accounts/`.
- Keep Windows corporate proxy SSPI fallback (`sys.platform == "win32"` + HTTP 407) isolated so macOS/Linux uses pure `requests.Session()`.

## Isolated Generic CSV & Profile System (`app/profile.py`, `app/adapters.py`)
- **Zero Impact on BudgetPulse Flow:** Keep `"budgetpulse"` as the default `active_source`. Generic CSV uploads normalize into a separate ledger (`settings.imported_ledger_path`), leaving BudgetPulse CSVs & sync untouched.
- **Profile-Driven Rules (`data/profile.json`, auto-generated on first `load_profile()`):** Currency/locale presets (`INR`/`USD`/`EUR`/`GBP`), `transfer_categories`, `loan_categories`, `pillar_keywords`, `category_overrides`, `family_members`, and `savings_targets` all live in `FinanceProfile` — never hardcode personal names or static savings percentages in Python or JS.
- **Generic CSV Adapter (`app/adapters.py`):** Supports single signed `Amount` (positive = income, negative / `(parentheses)` = expense, optional `invert_sign`) AND split `Debit`/`Credit` (`Credit - Debit`), plus 10+ date formats.

## Financial Domain Rules (Must Preserve)
1. **Credit Cards Signed Ledger:** Negate positive Credit Card balances from BudgetPulse (`-starting_balance`, `-current_balance`) for net worth math.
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
   - Always exclude `Transfer`, compute **Net Direct Care = Outflows − Returned Inflows** (e.g., returned `Family Needs` / `Shwetha Expenses` amounts are subtracted), and track **`Loan To` vs. `Loan From`** in a dedicated timeline chart (`primary_loan_timeline`) plus a strictly primary-member **Aggregated Summary Table** grouped by `(Account, Category)` with an enriched **`Kind & Insight`** column (e.g. `Direct Care · Essential Needs (Net of Returns)`, `Direct Care · Medical`, `Loan · Lent (Pending)`) and an **`Exclude Loan To / Loan From`** checkbox (`#fam-agg-ex-loans`) synced to CSV/Excel/PDF exports.
   - Evidence Ledger defaults to **`All Family`** in both on-screen view and PDF/CSV/Excel exports; when a specific member filter pill is selected, only that member is exported.
   - Use `/api/transactions?member=<name>` for Family Care drawer clicks so drawer filtering matches chart attribution 1-to-1.
6. **Live Recalculation & Direct PDF Exports:** Every ML, CFP, Credit Health, EQ, Family Care, Utilization, and Self-Improvement endpoint computes dynamically from live `engine` (reloaded via `POST /api/sync` or `POST /api/reload`). Single-panel/table PDFs use direct server-side `POST /api/export-panel-pdf` (A4 Landscape, no browser print dialog).
