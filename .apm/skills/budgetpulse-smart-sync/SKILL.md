---
name: budgetpulse-smart-sync
description: "Authenticate to BudgetPulse (CakePHP), bypass the HTTP 500 all-accounts export limit via per-account partitioning, parse HTML-encoded opening/live balances, and perform fast incremental Smart Sync."
---

# BudgetPulse Smart Sync Skill

## Server Constraints
- Login: `GET /users/login` -> `POST /users/login` (`_method=POST`, `data[User][email]`, `data[User][password]`).
- Export: `POST /tools/export_submit` (`data[Tools][account]=<id>`, `data[Tools][transaction]=all|expense|income`).
- Submitting `account=all` returns `HTTP 500` (PHP 5.4 memory limit). Always partition per account **and** into two requests (`expense`, `income`).
- An expired session can return the login page with `HTTP 200`, so a successful status does not mean the body is a CSV.

## Smart / Incremental Sync Pattern
1. Fetch `/accounts` once inside the authenticated session.
2. Parse `#manage_accounts` rows (`Account-name-<id>`, `Account-account_type_id-<id>`, `Account-opening_date-<id>`, `Account-starting_balance-<id>`, and `td[5]` current balance).
3. **Critical:** Always HTML-decode (`&#8360;` Rupee entity) before stripping non-numeric characters.
4. For each account call `_needs_refresh()`. Download when the cached expense + income pair is missing or invalid, the balance signature changed, there is activity in the last 35 days, or the cache is older than 7 days.
5. Download stale accounts into a `.staging_*` directory beside the cache and check every file with `_csv_problem()`. On any problem raise an error; the cache, merged ledger, and balances stay untouched.
6. Swap in both files of each account with `os.replace()`, then remove files left over from a renamed account.
7. Negate Credit Card opening and current balances (plain negation, so an overpaid card becomes an asset).
8. Merge the per-account CSVs into the full export (newest first), then write the balances snapshot **last**.

`--full` skips step 4 and refreshes every account with the same safety steps. All paths come from `app.config.settings`.

## Corporate Proxy Handling
- Use `requests.Session()` by default (macOS/Linux and direct Windows).
- Only if `sys.platform == "win32"` and `ProxyError` contains `407`, fall back to PowerShell `Invoke-WebRequest -ProxyUseDefaultCredentials` (Windows SSPI).
- The PowerShell transport logs in twice (once for `/accounts`, once for downloads) so that every decision stays in Python.

## Testing
- `tests/test_sync.py` runs both transports against a local fake server. `BUDGETPULSE_BASE_URL` can point the CLI at a stand-in server too.
- **Place in the app:** `BudgetPulseSource.sync()` calls `run_smart_sync(force_full, progress)` in a background task. Report each step with `progress("…")`; the page shows that text. Nothing else in the app may import this module.
