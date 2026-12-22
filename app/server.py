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
from app.config import settings
from app.deep_insights import (
    build_category_pros_cons,
    build_cfp_advisory,
    build_eq_report,
    build_loan_analytics,
    build_self_improvement_plan,
    build_timeseries_management,
)
from app.family_insights import build_family_care_report, build_utilization_and_savings_plan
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
    if prof.active_source == "imported_csv" and settings.imported_ledger_path.exists():
        return settings.imported_ledger_path, None
    return settings.budgetpulse_export_path, settings.budgetpulse_balances_path


_tx_path, _bal_path = _resolve_source_paths(profile)
engine = BudgetEngine(_tx_path, _bal_path, profile=profile)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def _no_cache_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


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
    family_members: list[dict[str, Any]] | None = None
    savings_targets: dict[str, Any] | None = None


class PanelPdfPayload(BaseModel):
    title: str
    subtitle: str = ""
    body_html: str
    summary: str = ""
    theme: str = "dark"
    landscape: bool = True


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


@app.get("/api/family-care")
def api_family_care(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
) -> dict[str, Any]:
    return build_family_care_report(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
    )


@app.get("/api/utilization-savings")
def api_utilization_savings(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return build_utilization_and_savings_plan(
        engine,
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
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
    member: str | None = Query(default=None),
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
        member=member,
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
    drill_inc_viz: str = Query(default="donut"),
    drill_flow: str = Query(default="expense"),
    horizon: int = Query(default=12),
    expense_delta_pct: float = Query(default=0.0),
    income_delta_pct: float = Query(default=0.0),
    robust_outliers: bool = Query(default=True),
    theme: str = Query(default="dark"),
    table_sorts: str = Query(default=""),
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
            "drill_inc_viz": drill_inc_viz,
            "drill_flow": drill_flow,
            "horizon": str(horizon),
            "expense_delta_pct": str(expense_delta_pct),
            "income_delta_pct": str(income_delta_pct),
            "robust_outliers": str(robust_outliers).lower(),
            "table_sorts": table_sorts,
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
            "--virtual-time-budget=4500",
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


@app.post("/api/export-panel-pdf")
async def api_export_panel_pdf(payload: PanelPdfPayload) -> Response:
    """Render a single chart or full table directly to a downloadable PDF via Headless Chrome/Edge."""
    import html as _html
    import re as _re

    browser = _find_browser_exe()
    if not browser:
        raise HTTPException(status_code=500, detail="Chrome or Edge browser not found for PDF rendering.")

    is_light = payload.theme.strip().lower() == "light"
    bg = "#f4f7fb" if is_light else "#090e1a"
    card_bg = "#ffffff" if is_light else "#111827"
    elev = "#f1f5f9" if is_light else "#0e1526"
    border = "#d8e2ee" if is_light else "#1f2d47"
    text = "#0f172a" if is_light else "#e6edf7"
    muted = "#475569" if is_light else "#8fa1c2"
    accent = "#0284c7" if is_light else "#38bdf8"
    page_sz = "A4 landscape" if payload.landscape else "A4 portrait"

    safe_title = _html.escape(payload.title or "Panel Report")
    safe_sub = _html.escape(payload.subtitle or f"Generated {date.today().isoformat()}")
    summary_block = (
        f'<div class="summary"><strong>Summary:</strong> {_html.escape(payload.summary)}</div>'
        if payload.summary
        else ""
    )

    green = "#059669" if is_light else "#10b981"
    red = "#e11d48" if is_light else "#f43f5e"
    amber = "#d97706" if is_light else "#f59e0b"
    violet = "#4f46e5" if is_light else "#818cf8"
    track = "#e2e8f0" if is_light else "#1e293b"

    doc_html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8" /><style>
      :root {{ --bg: {bg}; --bg-elev: {elev}; --card: {card_bg}; --border: {border}; --text: {text}; --muted: {muted}; --accent: {accent}; --green: {green}; --red: {red}; --amber: {amber}; --violet: {violet}; }}
      @page {{ size: {page_sz}; margin: 0.35in; }}
      * {{ box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
      html, body {{ margin: 0; padding: 0; background: {bg}; color: {text}; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif; font-size: 11.5px; line-height: 1.45; }}
      .wrap {{ background: {card_bg}; border: 1px solid {border}; border-radius: 12px; padding: 16px 18px; }}
      .hdr {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; border-bottom: 1px solid {border}; padding-bottom: 9px; margin-bottom: 12px; }}
      .hdr h1 {{ margin: 0; font-size: 16px; color: {text}; }}
      .hdr .sub {{ font-size: 10.5px; color: {muted}; white-space: nowrap; }}
      .body {{ overflow: hidden; }}
      .body svg {{ display: block; max-width: 100% !important; max-height: 5.4in !important; width: auto !important; height: auto !important; margin: 0 auto; }}
      .grid-2 .chart-box svg {{ max-height: 4.2in !important; }}
      .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: start; }}
      .diag-layout {{ display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 14px; align-items: start; }}
      .insight-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin-bottom: 10px; }}
      .insight-card {{ background: {elev}; border: 1px solid {border}; border-left: 3px solid {accent}; border-radius: 8px; padding: 9px 11px; break-inside: avoid; }}
      .insight-card.warn {{ border-left-color: {amber}; }}
      .insight-card.good {{ border-left-color: {green}; }}
      .insight-metric {{ font-size: 15px; font-weight: 700; margin: 3px 0; }}
      .issue-card {{ background: {elev}; border: 1px solid {border}; border-left: 4px solid {accent}; border-radius: 8px; padding: 9px 12px; margin-bottom: 8px; break-inside: avoid; page-break-inside: avoid; }}
      .issue-card.critical {{ border-left-color: #ef4444; background: rgba(239, 68, 68, 0.08); }}
      .issue-card.high {{ border-left-color: {red}; }}
      .issue-card.medium {{ border-left-color: {amber}; }}
      .issue-card.low {{ border-left-color: {accent}; }}
      .sev-tag {{ display: inline-block; font-size: 9.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; padding: 2px 7px; border-radius: 999px; margin-right: 6px; }}
      .sev-critical {{ background: rgba(239, 68, 68, 0.18); color: {"#b91c1c" if is_light else "#fca5a5"}; }}
      .sev-high {{ background: rgba(244, 63, 94, 0.18); color: {"#be123c" if is_light else "#fda4af"}; }}
      .sev-medium {{ background: rgba(245, 158, 11, 0.18); color: {"#b45309" if is_light else "#fcd34d"}; }}
      .sev-low {{ background: rgba(56, 189, 248, 0.18); color: {"#0369a1" if is_light else "#7dd3fc"}; }}
      .pill, .badge {{ display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10px; font-weight: 700; background: rgba(56, 189, 248, 0.14); color: {accent}; margin-right: 6px; }}
      .pillar-row {{ display: flex; align-items: center; gap: 8px; margin-top: 5px; font-size: 11px; }}
      .pillar-bar {{ flex: 1; height: 7px; background: {track}; border-radius: 99px; overflow: hidden; }}
      .pillar-fill {{ height: 100%; background: linear-gradient(90deg, {accent}, {green}); border-radius: 99px; }}
      .card-hint {{ font-size: 10.5px; color: {muted}; }}
      .table-wrap {{ max-height: none !important; overflow: visible !important; margin-bottom: 8px; }}
      table {{ width: 100%; border-collapse: collapse; font-size: 10.5px; font-variant-numeric: tabular-nums; }}
      thead {{ display: table-header-group; }}
      th {{ background: {elev}; color: {muted}; text-align: left; padding: 6px 7px; border-bottom: 2px solid {border}; font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.04em; }}
      td {{ padding: 5px 7px; border-bottom: 1px solid {border}; vertical-align: top; overflow-wrap: anywhere; }}
      tr {{ break-inside: avoid; page-break-inside: avoid; }}
      tbody tr:nth-child(even) {{ background: {"#f8fafc" if is_light else "#0c1322"}; }}
      .num {{ text-align: right; white-space: nowrap; font-weight: 600; }}
      .neg {{ color: {red}; }}
      .pos {{ color: {green}; }}
      .info {{ color: {accent}; }}
      .warn {{ color: {amber}; }}
      .summary {{ margin-top: 10px; padding: 8px 11px; border-radius: 8px; background: {elev}; border: 1px solid {border}; color: {muted}; font-size: 11px; }}
      .summary strong {{ color: {accent}; }}
    </style></head><body><div class="wrap">
      <div class="hdr"><h1>{safe_title}</h1><div class="sub">{safe_sub}</div></div>
      <div class="body">{payload.body_html}</div>
      {summary_block}
    </div></body></html>"""

    with tempfile.TemporaryDirectory(prefix="bp_panel_pdf_", ignore_cleanup_errors=True) as tmp_dir:
        html_path = Path(tmp_dir) / "panel.html"
        pdf_path = Path(tmp_dir) / "panel.pdf"
        profile_dir = Path(tmp_dir) / "chrome_profile"
        profile_dir.mkdir(exist_ok=True)
        html_path.write_text(doc_html, encoding="utf-8")
        proc = await asyncio.create_subprocess_exec(
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.as_uri(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        if not pdf_path.exists() or pdf_path.stat().st_size == 0:
            raise HTTPException(
                status_code=500,
                detail=f"Panel PDF generation failed: {stderr.decode(errors='ignore')[:300]}",
            )
        pdf_bytes = pdf_path.read_bytes()

    slug = _re.sub(r"[^a-z0-9]+", "_", (payload.title or "panel").lower()).strip("_")[:48] or "panel"
    filename = f"{slug}_{date.today().isoformat()}.pdf"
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


@app.post("/api/reload")
def api_reload(reset_profile: bool = Query(default=False)) -> dict[str, Any]:
    """Reload config.json & profile.json (regenerating if missing/reset) and rebuild in-memory engine."""
    global profile
    if reset_profile:
        profile = FinanceProfile()
        save_profile(profile, settings.profile_path)
    else:
        profile = load_profile(settings.profile_path)
    tx_p, bal_p = _resolve_source_paths(profile)
    engine.switch_source(tx_p, bal_p, profile=profile)
    return {"status": "ok", "profile": profile.to_dict(), "meta": engine.get_metadata()}


@app.get("/api/profile")
def api_get_profile() -> dict[str, Any]:
    return {
        "profile": profile.to_dict(),
        "presets": CURRENCY_PRESETS,
        "sources": {
            "budgetpulse": {"available": settings.budgetpulse_export_path.exists(), "label": "BudgetPulse (Live Sync)"},
            "imported_csv": {"available": settings.imported_ledger_path.exists(), "label": "Imported Generic CSV"},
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
    if payload.family_members:
        profile.family_members = FinanceProfile.from_dict({"family_members": payload.family_members}).family_members
    if payload.savings_targets:
        profile.savings_targets = FinanceProfile.from_dict({"savings_targets": payload.savings_targets}).savings_targets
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
        result = normalize_csv_to_canonical(payload.csv_text, payload.mapping, settings.imported_ledger_path)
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
