---
name: budgetpulse-smart-sync
description: "Authenticate to BudgetPulse (CakePHP), bypass the HTTP 500 all-accounts export limit via per-account partitioning, parse HTML-encoded opening/live balances, and perform fast incremental Smart Sync."
---

# BudgetPulse Smart Sync Skill

## Server Constraints
- Login: `GET /users/login` -> `POST /users/login` (`_method=POST`, `data[User][email]`, `data[User][password]`).
- Export: `POST /tools/export_submit` (`data[Tools][account]=<id>`, `data[Tools][transaction]=all|expense|income`).
- Submitting `account=all` returns `HTTP 500` (PHP 5.4 memory limit). Partition per account, with automatic `expense` + `income` fallback if any single account ever returns `500`.

## Smart / Incremental Sync Pattern
1. Fetch `/accounts` once inside the authenticated session.
2. Parse `#manage_accounts` rows (`Account-name-<id>`, `Account-account_type_id-<id>`, `Account-opening_date-<id>`, `Account-starting_balance-<id>`, and `td[5]` current balance).
3. **Critical:** Always HTML-decode (`&#8360;` Rupee entity) before stripping non-numeric characters.
4. Compare `Initial Balance|Current Balance` against `data/account_initial_balances.csv`. Skip `/tools/export_submit` if unchanged and `data/accounts/<id>_*.csv` exists.
5. Negate Credit Card opening & current balances in `Signed Initial Balance` / `Signed Current Balance`.
6. Merge cached per-account CSVs into `data/budgetpulse_full_export.csv` (sorted newest-first).

## Corporate Proxy Handling
- Use `requests.Session()` by default (macOS/Linux and direct Windows).
- Only if `sys.platform == "win32"` and `ProxyError` contains `407`, fall back to PowerShell `Invoke-WebRequest -ProxyUseDefaultCredentials` (Windows SSPI).
