"""FastAPI server and executable CLI entrypoint for Budget Analysis Dashboard."""

from __future__ import annotations

import argparse
import asyncio
import tempfile
import threading
import time
import webbrowser
from datetime import date
from pathlib import Path
from shutil import which
from typing import Any
from urllib.parse import urlencode

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.adapters import inspect_csv, normalize_csv_to_canonical
from app.analytics import BudgetEngine
from app.deep_insights import (
    build_category_pros_cons,
    build_cfp_advisory,
    build_eq_report,
    build_loan_analytics,
    build_self_improvement_plan,
    build_timeseries_management,
)
from app.ml_engine import (
    build_behavioral_intelligence,
    build_credit_card_health,
    run_ml_analysis,
)
from app.profile import (
    CURRENCY_PRESETS,
    IMPORTED_LEDGER_PATH,
    FinanceProfile,
    load_profile,
    save_profile,
)
from export_budgetpulse import FULL_EXPORT_PATH, INITIAL_BALANCES_PATH, run_smart_sync

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="BudgetPulse Analytics & Forecasting", version="1.0.0")
profile: FinanceProfile = load_profile()


def _resolve_source_paths(prof: FinanceProfile) -> tuple[Path, Path | None]:
    if prof.active_source == "imported_csv" and IMPORTED_LEDGER_PATH.exists():
        return IMPORTED_LEDGER_PATH, None
    return FULL_EXPORT_PATH, INITIAL_BALANCES_PATH


_tx_path, _bal_path = _resolve_source_paths(profile)
engine = BudgetEngine(_tx_path, _bal_path, profile=profile)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class CsvPreviewPayload(BaseModel):
    csv_text: str


class CsvCommitPayload(BaseModel):
    csv_text: str
    mapping: dict[str, Any]
    currency_code: str | None = None
    profile_name: str | None = None


class ProfileUpdatePayload(BaseModel):
    active_source: str | None = None
    currency_code: str | None = None
    profile_name: str | None = None
    transfer_categories: list[str] | None = None
    loan_categories: list[str] | None = None
    category_overrides: dict[str, str] | None = None


def _parse_int_opt(val: str | None) -> int | None:
    if not val or val.upper() == "ALL":
        return None
    try:
        return int(val)
    except ValueError:
        return None


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/meta")
def api_meta() -> dict[str, Any]:
    return engine.get_metadata()


@app.get("/api/overview")
def api_overview(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=False),
) -> dict[str, Any]:
    return engine.get_overview_and_cashflow(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/accounts")
def api_accounts() -> dict[str, Any]:
    return engine.get_account_balances()


@app.get("/api/drilldown")
def api_drilldown(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    ym: str | None = Query(default=None),
    account: str | None = Query(default="ALL"),
    flow: str = Query(default="expense"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=False),
) -> dict[str, Any]:
    return engine.get_category_drilldown(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        ym=ym,
        account=account,
        flow=flow,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/heatmap")
def api_heatmap(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=False),
) -> dict[str, Any]:
    return engine.get_heatmap(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/budget-buckets")
def api_budget_buckets(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return engine.get_budget_buckets(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/d3-gallery")
def api_d3_gallery(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return engine.get_d3_gallery_data(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/daily-expenses")
def api_daily_expenses(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return engine.get_daily_expenses(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/sankey")
def api_sankey(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=False),
) -> dict[str, Any]:
    return engine.get_sankey(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/forecast")
def api_forecast(
    horizon: int = Query(default=12, ge=1, le=24),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
    expense_delta_pct: float = Query(default=0.0, ge=-50.0, le=50.0),
    income_delta_pct: float = Query(default=0.0, ge=-50.0, le=50.0),
) -> dict[str, Any]:
    return engine.get_forecast(
        horizon=horizon,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
        expense_delta_pct=expense_delta_pct,
        income_delta_pct=income_delta_pct,
    )


@app.get("/api/ml-analysis")
def api_ml_analysis(
    horizon: int = Query(default=12, ge=3, le=36),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
    expense_delta_pct: float = Query(default=0.0, ge=-50.0, le=50.0),
    income_delta_pct: float = Query(default=0.0, ge=-50.0, le=50.0),
    robust_outliers: bool = Query(default=True),
) -> dict[str, Any]:
    return run_ml_analysis(
        engine=engine,
        horizon=horizon,
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
        expense_delta_pct=expense_delta_pct,
        income_delta_pct=income_delta_pct,
        robust_outliers=robust_outliers,
    )


@app.get("/api/credit-health")
def api_credit_health() -> dict[str, Any]:
    return build_credit_card_health(engine)


@app.get("/api/behavioral-insights")
def api_behavioral_insights(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
) -> dict[str, Any]:
    return build_behavioral_intelligence(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
    )


@app.get("/api/loan-analytics")
def api_loan_analytics(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
) -> dict[str, Any]:
    return build_loan_analytics(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
    )


@app.get("/api/category-pros-cons")
def api_category_pros_cons(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return build_category_pros_cons(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/eq-report")
def api_eq_report(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
) -> dict[str, Any]:
    return build_eq_report(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
    )


@app.get("/api/self-improvement")
def api_self_improvement() -> dict[str, Any]:
    return build_self_improvement_plan(engine)


@app.get("/api/cfp-advisory")
def api_cfp_advisory() -> dict[str, Any]:
    return build_cfp_advisory(engine)


@app.get("/api/timeseries-management")
def api_timeseries_management(
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return build_timeseries_management(
        engine,
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/insights")
def api_insights(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return engine.get_insights(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
    )


@app.get("/api/transactions")
def api_transactions(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    ym: str | None = Query(default=None),
    date: str | None = Query(default=None),
    account: str | None = Query(default="ALL"),
    category: str | None = Query(default=None),
    description: str | None = Query(default=None),
    payee: str | None = Query(default=None),
    note: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    flow: str | None = Query(default=None),
    search: str | None = Query(default=None),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return engine.get_transactions(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        ym=ym,
        date_str=date,
        account=account,
        category=category,
        description=description,
        payee=payee,
        note=note,
        kind=kind,
        flow=flow,
        search=search,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
        limit=limit,
        offset=offset,
    )


def _find_browser_exe() -> str | None:
    candidates = [
        # macOS
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        # Windows
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return (
        which("google-chrome")
        or which("chrome")
        or which("msedge")
        or which("chromium")
        or which("chromium-browser")
    )


@app.get("/api/export-pdf")
async def api_export_pdf(
    request: Request,
    year: str = Query(default="ALL"),
    month: str = Query(default="ALL"),
    account: str = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
    drill_viz: str = Query(default="donut"),
    drill_flow: str = Query(default="expense"),
    horizon: int = Query(default=12),
    expense_delta_pct: float = Query(default=0.0),
    income_delta_pct: float = Query(default=0.0),
    robust_outliers: bool = Query(default=True),
    theme: str = Query(default="dark"),
) -> Response:
    browser = _find_browser_exe()
    if not browser:
        raise HTTPException(
            status_code=500,
            detail="Chrome or Edge browser not found for PDF rendering.",
        )

    theme_val = "light" if theme.strip().lower() == "light" else "dark"
    qs = urlencode(
        {
            "print_mode": "1",
            "theme": theme_val,
            "year": year,
            "month": month,
            "account": account,
            "exclude_transfers": str(exclude_transfers).lower(),
            "exclude_loans": str(exclude_loans).lower(),
            "drill_viz": drill_viz,
            "drill_flow": drill_flow,
            "horizon": str(horizon),
            "expense_delta_pct": str(expense_delta_pct),
            "income_delta_pct": str(income_delta_pct),
            "robust_outliers": str(robust_outliers).lower(),
        }
    )
    target_url = f"{str(request.base_url).rstrip('/')}/?{qs}"

    with tempfile.TemporaryDirectory(prefix="bp_pdf_", ignore_cleanup_errors=True) as tmp_dir:
        pdf_path = Path(tmp_dir) / "report.pdf"
        profile_dir = Path(tmp_dir) / "chrome_profile"
        profile_dir.mkdir(exist_ok=True)
        proc = await asyncio.create_subprocess_exec(
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            f"--user-data-dir={profile_dir}",
            "--window-size=1540,1000",
            "--virtual-time-budget=9000",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            target_url,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=90)
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise HTTPException(
                status_code=500,
                detail=f"Headless PDF generation failed: {stderr.decode(errors='ignore')[:300]}",
            )
        pdf_bytes = pdf_path.read_bytes()

    filename = f"budgetpulse_report_{date.today().isoformat()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/sync")
def api_sync(full: bool = Query(default=False)) -> dict[str, Any]:
    try:
        summary = run_smart_sync(force_full=full)
        if profile.active_source == "budgetpulse":
            engine.reload()
        return {
            "status": "ok",
            "mode": summary["mode"],
            "updated_accounts": summary["updated_accounts"],
            "skipped_accounts": summary["skipped_accounts"],
            "elapsed_sec": summary["elapsed_sec"],
            "total_rows": summary["total_rows"],
            "accounts": summary["balances_count"],
            "max_date": summary["max_date"],
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/profile")
def api_get_profile() -> dict[str, Any]:
    return {
        "profile": profile.to_dict(),
        "presets": CURRENCY_PRESETS,
        "sources": {
            "budgetpulse": {"available": FULL_EXPORT_PATH.exists(), "label": "BudgetPulse (Live Sync)"},
            "imported_csv": {"available": IMPORTED_LEDGER_PATH.exists(), "label": "Imported Generic CSV"},
        },
    }


@app.post("/api/profile")
def api_update_profile(payload: ProfileUpdatePayload) -> dict[str, Any]:
    if payload.active_source in {"budgetpulse", "imported_csv"}:
        if payload.active_source == "imported_csv" and not IMPORTED_LEDGER_PATH.exists():
            raise HTTPException(status_code=400, detail="No imported CSV ledger found yet. Import a CSV first.")
        profile.active_source = payload.active_source
    if payload.currency_code:
        profile.apply_currency_preset(payload.currency_code)
    if payload.profile_name is not None and payload.profile_name.strip():
        profile.profile_name = payload.profile_name.strip()
    if payload.transfer_categories is not None:
        profile.transfer_categories = [c.strip() for c in payload.transfer_categories if c.strip()]
    if payload.loan_categories is not None:
        profile.loan_categories = [c.strip() for c in payload.loan_categories if c.strip()]
    if payload.category_overrides is not None:
        profile.category_overrides = {
            k.strip(): v.strip()
            for k, v in payload.category_overrides.items()
            if k.strip() and v.strip() in {"Needs", "Wants", "Luxury", "Savings"}
        }
    save_profile(profile)
    tx_p, bal_p = _resolve_source_paths(profile)
    engine.switch_source(tx_p, bal_p, profile=profile)
    return {"status": "ok", "profile": profile.to_dict(), "meta": engine.get_metadata()}


@app.post("/api/import/preview")
def api_import_preview(payload: CsvPreviewPayload) -> dict[str, Any]:
    try:
        return inspect_csv(payload.csv_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/import/commit")
def api_import_commit(payload: CsvCommitPayload) -> dict[str, Any]:
    try:
        result = normalize_csv_to_canonical(payload.csv_text, payload.mapping, IMPORTED_LEDGER_PATH)
        if payload.currency_code:
            profile.apply_currency_preset(payload.currency_code)
        if payload.profile_name and payload.profile_name.strip():
            profile.profile_name = payload.profile_name.strip()
        profile.active_source = "imported_csv"
        save_profile(profile)
        tx_p, bal_p = _resolve_source_paths(profile)
        engine.switch_source(tx_p, bal_p, profile=profile)
        return {"status": "ok", "import": result, "profile": profile.to_dict(), "meta": engine.get_metadata()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BudgetPulse Analysis Web App.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if not args.no_browser:
        def _open() -> None:
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    print(f"Starting Budget Analysis App at {url}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
