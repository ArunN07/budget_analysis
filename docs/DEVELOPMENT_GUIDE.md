# Development & Agent Continuation Guide

This guide ensures that when you clone `budget_analysis` onto another system (e.g., macOS or a new Windows machine), both you and your AI coding agent have 100% of the context needed to run, extend, and verify the application.

## 1. Fresh Machine Setup

### Prerequisites
- [`uv`](https://docs.astral.sh/uv/) (Python package & environment manager)
- Python `>=3.11` (auto-managed by `uv`)
- **Google Chrome** (or Microsoft Edge / Brave / Chromium) for 1-click PDF export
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
- **Windows:** Double-click `run_app.bat` (or `Launch_Budget_Analysis.bat` on Desktop), or run `.\run_app.ps1`.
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
    BA --> QA[qa-verifier<br/>py_compile · node --check · Headless Chrome]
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
# Python syntax check
uv run python -m py_compile export_budgetpulse.py app/analytics.py app/ml_engine.py app/deep_insights.py app/server.py

# JavaScript syntax check
node --check app/static/app.js && node --check app/static/deep_tabs.js

# APM validation
apm compile --validate
```

## 4. Security & Privacy Reminder
- `.env` (credentials) and `data/` (personal financial CSVs) are strictly listed in `.gitignore`.
- Never commit `.env` or `data/*.csv` to version control.
