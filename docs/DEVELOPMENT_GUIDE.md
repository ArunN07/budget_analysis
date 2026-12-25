# Development & Agent Continuation Guide

This guide ensures that when you clone `budget_analysis` onto another system (e.g., macOS or a new Windows machine), both you and your AI coding agent have 100% of the context needed to run, extend, and verify the application.

## 1. Fresh Machine Setup

### Prerequisites
- [`uv`](https://docs.astral.sh/uv/) (Python package & environment manager)
- Python `>=3.11` (auto-managed by `uv`)
- **Google Chrome** (or Microsoft Edge / Brave / Chromium) for 1-click PDF export. Without one, the app uses the browser's own print window
- Optional: [`apm`](https://github.com/microsoft/apm) (`Microsoft.APM`) to compile/validate `.apm/` agent packages

### First-Time Run
```bash
git clone https://github.com/ArunN07/budget_analysis.git
cd budget_analysis
cp .env.example .env
# Edit .env with BUDGETPULSE_EMAIL and BUDGETPULSE_PASSWORD
uv sync
uv run budget-export     # Pulls initial balances + full transaction history
```

### Launching the App
- **Windows:** Double-click `run_app.bat` (or `Launch_Budget_Analysis.bat` on Desktop, which also restarts a running app when `.env` or the code has changed), or run `.\run_app.ps1`.
- **macOS / Linux:**
  ```bash
  chmod +x run_app.sh run_app.command
  ./run_app.sh
  # or double-click run_app.command in Finder
  ```

## 2. Agent Package Manager (APM) & Sub-Agent Routing

This repo ships with `apm.yml` and `.apm/` containing project instructions, skills, prompts, and 4 specialized sub-agents. Run `apm compile` after editing `.apm/` files to regenerate target files for Copilot, Claude, and Agent Skills.

```mermaid
flowchart LR
    REQ[New Feature / Change Request] --> FA[financial-adviser<br/>CFP Ratios & Domain Rules]
    FA --> BA[backend-architect<br/>FastAPI · Smart Sync · ML Engine]
    FA --> UX[d3-ux-designer<br/>D3 v7 · Drilldown · Scope Badges · PDF]
    BA --> QA[qa-verifier<br/>unit tests · py_compile · node --check · Headless Chrome]
    UX --> QA
    QA --> APM[apm compile --validate]
```

| Task Type | Sub-Agent to Invoke | Skills Applied |
|---|---|---|
| New financial ratios, forecasting, CFP/EQ/coaching logic | `financial-adviser` | `financial-ml-modeling` |
| BudgetPulse sync, FastAPI endpoints, CSV reconciliation, ML math | `backend-architect` | `budgetpulse-smart-sync`, `financial-ml-modeling`, `pdf-export-pipeline` |
| New D3.js v7 charts, drilldowns, sidebar/CSS, PDF styling | `d3-ux-designer` | `d3-drilldown-visualizations`, `pdf-export-pipeline` |
| Syntax checks, domain invariants, headless Chrome SVG & PDF audit | `qa-verifier` | All verification checklists |

## 3. Verification Commands
```bash
# Regression tests (synthetic data only; never touches data/ or BudgetPulse)
uv run python -m unittest discover -s tests -t .

# Python syntax check
uv run python -m compileall -q app export_budgetpulse.py

# JavaScript syntax check
for f in app/static/*.js; do node --check "$f"; done

# APM validation
apm compile --validate
```

## 4. Security & Privacy
- `.env` (credentials) and `data/` (real personal finances) are gitignored. Never commit, force-add, or push either one.
- `data/` was tracked before December 2026. Untracking it does not remove it from earlier commits, so keep the GitHub repository private and purge the history (for example with `git filter-repo --invert-paths --path data`).
- **Moving to another machine:** `data/` no longer arrives with `git clone`. Run `uv run budget-export --full`, or copy the folder privately. Before the first `git pull` that includes the untracking commit, back up `data/` on machines with an older clone, because Git deletes files that became untracked. The same happens when you switch to an older branch that still tracks `data/` and back again, including `profile.json` and your settings. To recover the last tracked copy: `git archive -o data.zip <commit> data`, unzip it, then sync.
- To try imports or profile changes safely, point the app at a copy with `BUDGET_DATA_DIR`, `BUDGET_PROFILE_PATH`, `BUDGET_IMPORTED_CSV_PATH`, `BUDGET_EXPORT_CSV_PATH`, and `BUDGET_BALANCES_CSV_PATH`.
- The server answers only to `127.0.0.1`, `localhost`, `BUDGET_PUBLIC_HOST`, and the `--host` value, and rejects writes from other websites. The login is off until `BUDGET_PASSWORD_HASH` is set (`uv run python -m app.auth`), so do not use `--host 0.0.0.0` without it. For the internet, follow the [Docker deployment guide](DOCKER_DEPLOYMENT.md).
