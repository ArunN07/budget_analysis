---
description: "Python backend, BudgetPulse Smart Sync, and financial domain rules for budget_analysis."
applyTo: "**/*.py"
---

# Budget Analysis Backend Engineering & Domain Standards

## Runtime & Dependencies
- Target Python `>=3.11` (compatible with macOS 3.11–3.14 and Windows 3.14) managed exclusively via `uv` (`uv add`, `uv sync`, `uv run`).
- Keep analytics pure Python stdlib (`csv`, `collections`, `math`, `statistics`, `datetime`) — do **not** add heavy native wheels like `pandas`/`numpy` so startup stays <150ms and installs cleanly behind corporate proxies.
- Never hardcode credentials or commit `.env` or `data/` (both are gitignored).

## BudgetPulse Sync Architecture (`export_budgetpulse.py`)
- BudgetPulse (`/tools/export_submit`) crashes with `HTTP 500` on `account=all` (PHP 5.4 memory limit). Always export per-account with automatic `expense` + `income` split fallback.
- Decode HTML entities (`&#8360;` Rupee symbol) **before** stripping non-numeric characters when parsing `/accounts`.
- Default to **Smart / Incremental Sync**: fetch `/accounts`, compare `Initial Balance|Current Balance` against `data/account_initial_balances.csv`, and only re-download changed accounts into `data/accounts/`.
- Keep Windows corporate proxy SSPI fallback (`sys.platform == "win32"` + HTTP 407) isolated so macOS/Linux uses pure `requests.Session()`.

## Financial Domain Rules (Must Preserve)
1. **Credit Cards Signed Ledger:** Negate positive Credit Card balances from BudgetPulse (`-starting_balance`, `-current_balance`) for net worth math.
2. **Live Account Balances:** Use `budgetpulse_balance` (`signed_current_balance`) for Account Balances Waterfall & Net Worth KPIs (matches BudgetPulse's ₹2,000 ICICI Bank balance), while preserving `computed_balance` and `reconciliation_diff` in the Reconciliation table.
3. **4-Level Drilldown Hierarchy:** Always build `Category -> Description -> Payee -> Note` with no category/payee truncation.
4. **Category Classifications:**
   - `Transfer` excluded by default from operating Income/Expense (`exclude_transfers=true`).
   - `Loan To` & `Loan From` excluded by default from operating budget (`exclude_loans=true`), never include `Gift` in Loans (`kind == "loan"` strictly filters Loan To/From).
   - `LIC Premium` and `Parents LIC Premium` are classified as **Savings** / **Wealth & Assets**.
   - **Borrower Debt Loyalty:** Exclude net lenders (`returned > lent * 1.15` and `returned - lent > 10000`, e.g. `Mother`) and cap borrower return rate at `100.0%`.
5. **Live Recalculation:** Every ML, CFP, Credit Health, EQ, and Self-Improvement endpoint must compute dynamically from the live `engine` instance (which reloads on `POST /api/sync`).
