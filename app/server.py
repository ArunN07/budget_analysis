"""FastAPI server and executable CLI entrypoint for Budget Analysis Dashboard."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import re
import tempfile
import threading
import time
import webbrowser
from datetime import date
from pathlib import Path
from shutil import which
from typing import Annotated, Any
from urllib.parse import urlencode, urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.advisor import build_advisor_plan, build_gap_bridge, build_panel_notes
from app.auth import COOKIE, Login, build_login_router
from app.clustering import build_payee_segments
from app.config import settings
from app.deep_insights import (
    build_category_pros_cons,
    build_cfp_advisory,
    build_eq_report,
    build_loan_analytics,
    build_self_improvement_plan,
    build_timeseries_management,
)
from app.economics import build_economics, build_mover_payees
from app.family_insights import build_family_care_report, build_utilization_and_savings_plan
from app.forecasting import build_forecast, simulate
from app.goal import build_goal, build_goal_payees
from app.investing import build_investing
from app.ml_lab import build_ml_lab
from app.ml_engine import (
    build_behavioral_intelligence,
    build_credit_card_health,
    run_ml_analysis,
)
from app.people import build_owed
from app.png import trim_bottom
from app.predictive import (
    build_bill_calendar,
    build_emi_outlook,
    build_lending_outlook,
    build_month_landing,
    build_month_risk,
    build_sinking_fund,
    build_spending_eras,
    build_unusual_payments,
)
from app.purpose import (
    CHOICE_VALUES,
    build_family_outlook,
    build_hundred,
    build_life_chapters,
    build_life_spiral,
    build_purpose,
    build_values,
)
from app.jobs import BackgroundJob
from app.profile import CURRENCY_PRESETS, FinanceProfile, clean_goal
from app.separation import build_separation
from app.session import ActiveSourceStore, LedgerSession
from app.settings_api import build_settings_router
from app.setup_api import build_setup_router
from app.sources import Syncable, default_registry
from app.xlsx import build_xlsx

STARTED = int(time.time())
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="BudgetPulse Analytics & Forecasting", version="1.0.0")
registry, uploads = default_registry()
session = LedgerSession(registry, ActiveSourceStore(settings.data_dir / "active_source.json"))
engine = session.engine  # One object for the whole run; a switch of the source changes its content.
sync_job = BackgroundJob()
login = Login.from_env()  # After app.config, which reads .env.
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def _no_cache_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.middleware("http")
async def _login_required(request: Request, call_next):
    """Everything except the sign-in page needs a session, so a new endpoint is protected without doing anything."""
    path = request.url.path
    if not login.enabled or path == "/login":
        return await call_next(request)
    ticket = request.query_params.get("ticket") if path == "/" else None
    if not login.is_open(ticket) and not login.is_open(request.cookies.get(COOKIE)):
        if request.method == "GET" and path == "/":
            return RedirectResponse("/login", status_code=303)
        return JSONResponse({"detail": "Please sign in."}, status_code=401)
    response = await call_next(request)
    if login.is_open(ticket):
        login.set_cookie(request, response, ticket)
    response.headers.setdefault("Cache-Control", "no-store")
    return response


# Host names this server answers to. main() adds the --host value; "*" (from --host 0.0.0.0) allows any.
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"} | ({login.public_host} if login.public_host else set())


@app.middleware("http")
async def _same_origin_only(request: Request, call_next):
    """Stop other websites from reading this ledger (DNS rebinding) or triggering writes (cross-site POST)."""
    host = request.headers.get("host", "")
    if "*" not in ALLOWED_HOSTS and urlsplit(f"//{host}").hostname not in ALLOWED_HOSTS:
        return JSONResponse({"detail": "Unknown host."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin is not None and urlsplit(origin).netloc != host:
            return JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)
    return await call_next(request)


class ProfileUpdatePayload(BaseModel):
    currency_code: str | None = None
    profile_name: str | None = None
    transfer_categories: list[str] | None = None
    loan_categories: list[str] | None = None
    financing_categories: list[str] | None = None
    income_categories: list[str] | None = None
    category_overrides: dict[str, str] | None = None
    family_members: list[dict[str, Any]] | None = None
    savings_targets: dict[str, Any] | None = None
    life_values: list[str] | None = None
    life_event: dict[str, str] | None = None
    investment_values: dict[str, float] | None = None
    undelivered: list[str] | None = None
    pages_off: list[str] | None = None


class TablePayload(BaseModel):
    title: str
    headers: list[str]
    rows: list[list[str]]


class PanelPdfPayload(BaseModel):
    title: str
    subtitle: str = ""
    body_html: str
    summary: str = ""
    advice: str = ""
    theme: str = "dark"
    landscape: bool = True
    as_html: bool = False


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


def _meta() -> dict[str, Any]:
    # Without a Chrome-family browser the frontend falls back to the browser's own print window.
    source = session.source
    return {
        **engine.get_metadata(), "can_export_pdf": _find_browser_exe() is not None, "data_version": f"{STARTED}-{engine.version}",
        "source": {"id": source.id, "label": source.label, "can_sync": isinstance(source, Syncable)}, "labels": session.profile.labels,
        "login": login.enabled,
    }


@app.get("/api/meta")
def api_meta() -> dict[str, Any]:
    return _meta()


@app.get("/api/overview")
def api_overview(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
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
    exclude_loans: bool = Query(default=True),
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
    exclude_loans: bool = Query(default=True),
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
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
) -> dict[str, Any]:
    return engine.get_sankey(
        year=_parse_int_opt(year),
        month=_parse_int_opt(month),
        account=account,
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


@app.get("/api/predictions")
def api_predictions() -> dict[str, Any]:
    """Whole-ledger predictive models. They ignore the top-bar filters because each needs the full history."""
    fc = build_forecast(engine)
    out: dict[str, Any] = {
        "landing": build_month_landing(engine), "bills": build_bill_calendar(engine), "unusual": build_unusual_payments(engine), "eras": build_spending_eras(engine),
        "payees": build_payee_segments(engine), "month_risk": build_month_risk(engine), "sinking_fund": build_sinking_fund(engine), "forecast": {"available": False},
    }
    if fc.get("available"):
        sim = simulate(fc, engine.projection_base_net_worth(), 12)
        out["forecast"] = {
            "available": True, "method": fc["method"], "comparison": fc["comparison"], "accuracy": fc["accuracy"], "income_scores": fc["income_scores"], "expense_scores": fc["expense_scores"],
            "component_models": fc["component_models"], "total_gap": round(sum(fc["income"][:12]) - sum(fc["expense"][:12]), 2), "total_low": round(sim["total_p10"], 2), "total_high": round(sim["total_p90"], 2),
            "months": [{
                "ym": fc["future_months"][i], "income": round(fc["income"][i], 2), "expense": round(fc["expense"][i], 2), "gap": round(fc["income"][i] - fc["expense"][i], 2),
                "gap_low": round(sim["gap"][i]["p10"], 2), "gap_high": round(sim["gap"][i]["p90"], 2), "deficit_prob_pct": sim["deficit_prob"][i],
                "components": {c: round(v[i], 2) for c, v in fc["components"].items()},
            } for i in range(12)],
        }
    return out


@app.get("/api/life-values")
def api_life_values() -> dict[str, Any]:
    return {
        "values": build_values(engine), "purpose": build_purpose(engine), "chapters": build_life_chapters(engine), "spiral": build_life_spiral(engine), "hundred": build_hundred(engine),
    }


@app.get("/api/separation")
def api_separation() -> dict[str, Any]:
    return {**build_separation(engine), "people": [m["name"] for m in engine.profile.family_members]}


@app.get("/api/investing")
def api_investing() -> dict[str, Any]:
    return build_investing(engine)


@app.get("/api/economics")
def api_economics() -> dict[str, Any]:
    return build_economics(engine)


@app.get("/api/ml-lab")
def api_ml_lab() -> dict[str, Any]:
    return build_ml_lab(engine)


@app.get("/api/economics/movers")
def api_economics_movers(category: str = Query(max_length=300)) -> dict[str, Any]:
    return build_mover_payees(engine, category)


@app.get("/api/goal")
def api_goal() -> dict[str, Any]:
    return build_goal(engine)


@app.post("/api/goal")
def api_save_goal(payload: dict[str, Any]) -> dict[str, Any]:
    """Save the goal and return the plan for it. An empty object removes the goal."""
    goal = clean_goal(payload)
    if payload and not goal:
        raise HTTPException(status_code=400, detail="Enter a target above zero.")
    profile = FinanceProfile.from_dict(session.profile.to_dict())
    limits = goal.pop("limits", {})
    if "limits" in payload:
        profile.cut_limits = limits
    profile.goal = goal
    session.save(profile, recompute=False)
    return build_goal(engine)


@app.get("/api/goal/pages")
def api_goal_pages() -> dict[str, Any]:
    """What the saved goal means on every other page; empty while no goal is set."""
    d = build_goal(engine)
    if not d["is_set"] or not d["available"]:
        return {"pages": {}}
    return {"pages": d["pages"], "amount": d["goal_amount"], "end": d["end"], "reachable": d["reachable"]}


@app.get("/api/goal/payees")
def api_goal_payees(category: str = Query(max_length=300)) -> dict[str, Any]:
    return build_goal_payees(engine, category)


@app.get("/api/family-outlook")
def api_family_outlook() -> dict[str, Any]:
    return build_family_outlook(engine)


@app.get("/api/lending-emi")
def api_lending_emi() -> dict[str, Any]:
    return {"lending": build_lending_outlook(engine), "emi": build_emi_outlook(engine), "owed": build_owed(engine)}


@app.get("/api/advisor-plan")
def api_advisor_plan() -> dict[str, Any]:
    return {"plan": build_advisor_plan(engine), "bridge": build_gap_bridge(engine)}


@app.get("/api/advisor-notes")
def api_advisor_notes(
    year: str | None = Query(default="ALL"),
    month: str | None = Query(default="ALL"),
    account: str | None = Query(default="ALL"),
    exclude_transfers: bool = Query(default=True),
    exclude_loans: bool = Query(default=True),
    tab: str = Query(default=""),
) -> dict[str, dict[str, Any]]:
    """With ?tab= only the notes of that page, which is what the screen needs."""
    return build_panel_notes(engine, _parse_int_opt(year), _parse_int_opt(month), account, exclude_transfers, exclude_loans, TAB_IDS.get(tab))


@app.post("/api/export-table-xlsx")
def api_export_table_xlsx(payload: TablePayload) -> Response:
    """Real .xlsx workbook: opens in Excel, Numbers, and LibreOffice without a format warning."""
    return Response(
        content=build_xlsx(payload.title, payload.headers, payload.rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="table.xlsx"'},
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
    counterparty: str | None = Query(default=None),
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
        counterparty=counterparty,
        exclude_transfers=exclude_transfers,
        exclude_loans=exclude_loans,
        limit=limit,
        offset=offset,
    )


def _find_browser_exe() -> str | None:
    """Find a Chromium-family browser. BUDGET_BROWSER_PATH overrides the search."""
    override = os.getenv("BUDGET_BROWSER_PATH")
    if override and Path(override).exists():
        return override
    mac_apps = [
        "Google Chrome.app/Contents/MacOS/Google Chrome", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "Brave Browser.app/Contents/MacOS/Brave Browser",
        "Chromium.app/Contents/MacOS/Chromium", "Vivaldi.app/Contents/MacOS/Vivaldi", "Google Chrome Canary.app/Contents/MacOS/Google Chrome Canary",
    ]
    win_apps = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"]
    candidates = [root / app for app in mac_apps for root in (Path("/Applications"), Path.home() / "Applications")]
    candidates += [Path(os.environ[var]) / app for app in win_apps for var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if os.environ.get(var)]
    for path in candidates:
        if path.exists():
            return str(path)
    return next((found for name in ("google-chrome", "google-chrome-stable", "chrome", "msedge", "microsoft-edge", "chromium", "chromium-browser", "brave-browser") if (found := which(name))), None)


def _file_ends_with(path: Path, marker: bytes) -> bool:
    if not path.exists() or path.stat().st_size < 1000:
        return False
    with path.open("rb") as fh:
        fh.seek(-min(1024, path.stat().st_size), 2)
        return marker in fh.read()


def _pdf_page_count(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", data))


NO_BROWSER = "No Chrome, Edge, Brave, or Chromium was found to create the file."


async def _start_browser(work_dir: Path, *args: str) -> asyncio.subprocess.Process:
    browser = _find_browser_exe()
    if not browser:
        raise HTTPException(status_code=501, detail=NO_BROWSER)
    profile_dir = work_dir / "chrome_profile"
    profile_dir.mkdir(exist_ok=True)
    return await asyncio.create_subprocess_exec(
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
        "--use-mock-keychain",  # macOS: never ask for the login keychain
        "--password-store=basic",
        "--hide-scrollbars",
        f"--user-data-dir={profile_dir}",
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )


async def _stop_browser(proc: asyncio.subprocess.Process, grace: float = 2) -> None:
    if proc.returncode is None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(proc.wait(), timeout=grace)
    if proc.returncode is None:
        proc.kill()
        await proc.wait()


async def _render_file(work_dir: Path, args: tuple[str, ...], out: Path, end_marker: bytes, timeout: int, label: str) -> bytes:
    """Let headless Chrome/Edge write one file, making sure the browser never outlives a timeout."""
    out.unlink(missing_ok=True)
    proc = await _start_browser(work_dir, *args)
    # Chrome on macOS can keep running after writing the file, so a finished file counts as done.
    deadline = time.monotonic() + timeout
    while proc.returncode is None and not _file_ends_with(out, end_marker):
        if time.monotonic() > deadline:
            await _stop_browser(proc, grace=0)
            raise HTTPException(status_code=504, detail=f"{label} timed out after {timeout}s.")
        await asyncio.sleep(0.1)
    await _stop_browser(proc)
    if not _file_ends_with(out, end_marker):
        raise HTTPException(status_code=500, detail=f"{label} failed: the browser did not produce a file.")
    return out.read_bytes()


async def _render_pdf(url: str, work_dir: Path, timeout: int, label: str, extra_args: tuple[str, ...] = ()) -> bytes:
    out = work_dir / "output.pdf"
    return await _render_file(work_dir, (*extra_args, "--no-pdf-header-footer", f"--print-to-pdf={out}", url), out, b"%%EOF", timeout, label)


VIRTUAL_TIME = "--virtual-time-budget=20000"
MAX_IMAGE_PX = 16000  # Chrome cannot draw a taller picture.
# Width, padding below the last card (print_report.css), and (scale, canvas height in pixels) to try in this order.
PAGE_IMAGE = (1400, 28, ((2.0, MAX_IMAGE_PX), (1.0, MAX_IMAGE_PX)))
PANEL_IMAGE = (1050, 25, ((2.8, 3400), (2.8, MAX_IMAGE_PX), (1.5, MAX_IMAGE_PX)))


async def _render_png(url: str, work_dir: Path, timeout: int, layout: tuple[int, int, tuple[tuple[float, int], ...]] = PAGE_IMAGE) -> bytes:
    """Draw on a canvas that is taller than the page, then cut off the empty part.

    Measuring the page first is not safe: text wraps differently between two browser runs, which cut off the last card.
    """
    width, margin, attempts = layout
    png = b""
    for scale, height in attempts:
        out = work_dir / "output.png"
        args = (f"--window-size={width},{int(height / scale)}", f"--force-device-scale-factor={scale}", VIRTUAL_TIME, f"--screenshot={out}", url)
        raw = await _render_file(work_dir, args, out, b"IEND", timeout, "Page export")
        png, empty = await asyncio.to_thread(trim_bottom, raw, int(margin * scale))
        if empty >= margin * scale / 2:
            break  # There is space below the last card, so the whole page is in the picture.
    return png


_PAGE = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
TABS = frozenset(re.findall(r'data-tab="(\w+)"', _PAGE)) - {"setup"}  # Pages with panels; the setup page has none.
ELEMENT_IDS = frozenset(re.findall(r'\bid="([\w-]+)"', _PAGE))
TAB_IDS = {name: frozenset(re.findall(r'\bid="([\w-]+)"', html)) for name, html in re.findall(r'<section id="tab-(\w+)"(.*?)</section>', _PAGE, re.DOTALL)}


def _own_address(request: Request) -> str:
    """Where a browser on this computer reaches the app. The address the user typed may belong to a proxy or a mapped port."""
    host, port = request.scope["server"]
    if "*" not in ALLOWED_HOSTS and host not in ALLOWED_HOSTS:
        host = "127.0.0.1"  # In a container, the server address is one that the host check refuses.
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


class ReportParams(BaseModel):
    """The dashboard's filters and settings, passed on to print mode."""

    year: str = "ALL"
    month: str = "ALL"
    account: str = "ALL"
    exclude_transfers: bool = True
    exclude_loans: bool = True
    drill_viz: str = "donut"
    drill_inc_viz: str = "donut"
    drill_flow: str = "expense"
    horizon: int = 12
    expense_delta_pct: float = 0.0
    income_delta_pct: float = 0.0
    robust_outliers: bool = True
    theme: str = "dark"
    table_sorts: str = ""
    tab: str = ""  # One tab only; empty means the whole report.
    panel: str = ""  # Id of a chart, table, or card on that tab; empty means the whole tab.
    part: bool = False  # Only that chart or table, not the rest of its card.
    view: str = Field(default="", max_length=4000)  # Choices made inside the tab (see page_export.js).

    def url(self, request: Request, **extra: str) -> str:
        if self.tab and self.tab not in TABS:
            raise HTTPException(status_code=400, detail="Unknown page.")
        if self.panel and (not self.tab or self.panel not in ELEMENT_IDS):
            raise HTTPException(status_code=400, detail="Unknown panel.")
        values = {k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in self.model_dump().items()}
        values["theme"] = "light" if self.theme.strip().lower() == "light" else "dark"
        return f"{_own_address(request)}/?{urlencode({'print_mode': '1', **values, **extra})}"

    def download(self, content: bytes, ext: str, media_type: str) -> Response:
        name = f"budgetpulse_{self.tab or 'report'}_{date.today().isoformat()}.{ext}"
        return Response(content=content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/export-pdf")
async def api_export_pdf(request: Request, params: Annotated[ReportParams, Query()]) -> Response:
    """The whole report, or one page of it with ?tab=."""
    with login.ticket() as ticket, tempfile.TemporaryDirectory(prefix="bp_pdf_", ignore_cleanup_errors=True) as tmp_dir:
        pdf = await _render_pdf(params.url(request, **ticket), Path(tmp_dir), timeout=90, label="PDF export", extra_args=("--window-size=1540,1000", VIRTUAL_TIME))
    return params.download(pdf, "pdf", "application/pdf")


@app.get("/api/export-page-png")
async def api_export_page_png(request: Request, params: Annotated[ReportParams, Query()]) -> Response:
    """One page as a single tall image, or one panel of it in the shape of an A4 landscape sheet."""
    if not params.tab:
        raise HTTPException(status_code=400, detail="Choose a page to export.")
    with login.ticket() as ticket, tempfile.TemporaryDirectory(prefix="bp_png_", ignore_cleanup_errors=True) as tmp_dir:
        png = await _render_png(params.url(request, image="1", **ticket), Path(tmp_dir), timeout=60, layout=PANEL_IMAGE if params.panel else PAGE_IMAGE)
    return params.download(png, "png", "image/png")


@app.post("/api/export-panel-pdf")
async def api_export_panel_pdf(payload: PanelPdfPayload) -> Response:
    """A complete table with its notes as an A4 landscape PDF, or as a page to print when no browser can make the PDF."""
    import html as _html

    is_light = payload.theme.strip().lower() == "light"
    bg = "#f4f7fb" if is_light else "#090e1a"
    card_bg = "#ffffff" if is_light else "#111827"
    elev = "#f1f5f9" if is_light else "#0e1526"
    border = "#d8e2ee" if is_light else "#1f2d47"
    text = "#0f172a" if is_light else "#e6edf7"
    muted = "#475569" if is_light else "#8fa1c2"
    accent = "#0284c7" if is_light else "#38bdf8"

    safe_title = _html.escape(payload.title or "Panel Report")
    safe_sub = _html.escape(payload.subtitle or f"Generated {date.today().isoformat()}")
    summary_block = (
        f'<div class="summary">{_html.escape(payload.summary)}</div>'
        if payload.summary
        else ""
    )
    advice_block = f'<div class="advice">{_html.escape(payload.advice)}</div>' if payload.advice else ""

    green = "#059669" if is_light else "#10b981"
    red = "#e11d48" if is_light else "#f43f5e"

    doc_html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8" /><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:" /><style>
      @page {{ size: A4 landscape; margin: 0.35in; }}
      * {{ box-sizing: border-box; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
      html, body {{ margin: 0; padding: 0; background: {bg}; color: {text}; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif; font-size: 11.5px; line-height: 1.45; }}
      .wrap {{ background: {card_bg}; border: 1px solid {border}; border-radius: 12px; padding: 16px 18px; }}
      .hdr {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; border-bottom: 1px solid {border}; padding-bottom: 9px; margin-bottom: 12px; }}
      .hdr h1 {{ margin: 0; font-size: 16px; color: {text}; }}
      .hdr .sub {{ font-size: 10.5px; color: {muted}; white-space: nowrap; }}
      table {{ width: 100%; border-collapse: collapse; font-size: 10.5px; font-variant-numeric: tabular-nums; }}
      thead {{ display: table-header-group; }}
      th {{ background: {elev}; color: {muted}; text-align: left; padding: 6px 7px; border-bottom: 2px solid {border}; font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.04em; }}
      td {{ padding: 5px 7px; border-bottom: 1px solid {border}; vertical-align: top; overflow-wrap: anywhere; }}
      tr {{ break-inside: avoid; page-break-inside: avoid; }}
      tbody tr:nth-child(even) {{ background: {"#f8fafc" if is_light else "#0c1322"}; }}
      .num {{ text-align: right; white-space: nowrap; font-weight: 600; }}
      .neg {{ color: {red}; }}
      .summary, .advice {{ white-space: pre-line; break-inside: avoid; }}
      .summary {{ margin-top: 10px; padding: 8px 11px; border-radius: 8px; background: {elev}; border: 1px solid {border}; color: {muted}; font-size: 11px; }}
      .advice {{ margin-top: 10px; padding: 8px 11px; border-radius: 8px; background: {elev}; border: 1px solid {border}; border-left: 4px solid {green}; font-size: 11.5px; }}
    </style></head><body><div class="wrap">
      <div class="hdr"><h1>{safe_title}</h1><div class="sub">{safe_sub}</div></div>
      <div class="body">{payload.body_html}</div>
      {advice_block}
      {summary_block}
    </div></body></html>"""

    if payload.as_html:
        return Response(content=doc_html, media_type="text/html; charset=utf-8")

    with tempfile.TemporaryDirectory(prefix="bp_panel_pdf_", ignore_cleanup_errors=True) as tmp_dir:
        html_path = Path(tmp_dir) / "panel.html"
        html_path.write_text(doc_html, encoding="utf-8")
        pdf_bytes = await _render_pdf(html_path.as_uri(), Path(tmp_dir), timeout=60, label="Panel PDF export")
        if _pdf_page_count(pdf_bytes) == 2:
            # A few lines over one page: try once at a slightly smaller size, and keep it only if it then fits.
            html_path.write_text(doc_html.replace("<body>", '<body style="zoom:0.8">'), encoding="utf-8")
            smaller = await _render_pdf(html_path.as_uri(), Path(tmp_dir), timeout=60, label="Panel PDF export")
            pdf_bytes = smaller if _pdf_page_count(smaller) == 1 else pdf_bytes

    slug = re.sub(r"[^a-z0-9]+", "_", (payload.title or "panel").lower()).strip("_")[:48] or "panel"
    filename = f"{slug}_{date.today().isoformat()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/sync", status_code=202)
def api_sync(full: bool = Query(default=False)) -> dict[str, Any]:
    """Start a sync in the background. The page asks /api/sync/status until it is done."""
    source = session.source
    if not isinstance(source, Syncable):
        raise HTTPException(status_code=400, detail=f"{source.label} has no live connection. Add a new file in Settings instead.")

    def work(progress) -> dict[str, Any]:
        result = source.sync(full, progress)
        progress("Recalculating…")
        if session.source.id == source.id:
            session.reload()
        return result

    if not sync_job.start(work):
        raise HTTPException(status_code=409, detail="A sync is already running.")
    return sync_job.state


@app.get("/api/sync/status")
def api_sync_status() -> dict[str, Any]:
    state = sync_job.state
    return {**state, "meta": _meta()} if state["status"] == "done" else state


@app.post("/api/reload")
def api_reload() -> dict[str, Any]:
    """Read the settings and the files of the open source again. config.json is read at startup."""
    session.reload()
    return {"status": "ok", "profile": session.profile.to_dict(), "meta": _meta()}


@app.get("/api/profile")
def api_get_profile() -> dict[str, Any]:
    return {"profile": session.profile.to_dict(), "presets": CURRENCY_PRESETS}


@app.post("/api/profile")
def api_update_profile(payload: ProfileUpdatePayload) -> dict[str, Any]:
    profile = FinanceProfile.from_dict(session.profile.to_dict())  # A rejected change must not leave half of it behind.
    if payload.currency_code:
        profile.apply_currency_preset(payload.currency_code)
    if payload.profile_name is not None and payload.profile_name.strip():
        profile.profile_name = payload.profile_name.strip()
    for name in ("transfer_categories", "loan_categories", "financing_categories", "income_categories", "undelivered"):
        if (values := getattr(payload, name)) is not None:
            setattr(profile, name, list(dict.fromkeys(v.strip() for v in values if v.strip())))
    if payload.category_overrides is not None:
        profile.category_overrides = FinanceProfile.from_dict({"category_overrides": payload.category_overrides}).category_overrides
    if payload.family_members:
        profile.family_members = FinanceProfile.from_dict({"family_members": payload.family_members}).family_members
    if payload.pages_off is not None:
        profile.pages_off = [p for p in dict.fromkeys(payload.pages_off) if p in TABS - {"overview"}]
    if payload.life_values is not None:
        profile.life_values = [v for v in dict.fromkeys(payload.life_values) if v in CHOICE_VALUES][:3]
    if payload.life_event is not None:
        event = FinanceProfile.from_dict({"life_event": payload.life_event}).life_event
        if payload.life_event.get("date") and not event:
            raise HTTPException(status_code=400, detail="Enter a valid date.")
        profile.life_event = event
    if payload.investment_values is not None:
        profile.investment_values = FinanceProfile.from_dict({"investment_values": payload.investment_values}).investment_values
    if payload.savings_targets:
        profile.savings_targets = FinanceProfile.from_dict({"savings_targets": payload.savings_targets}).savings_targets
    session.save(profile)
    return {"status": "ok", "profile": profile.to_dict(), "meta": _meta()}


app.include_router(build_login_router(login))
app.include_router(build_setup_router(session, registry, uploads, _meta))
app.include_router(build_settings_router(session, _meta, lambda: TABS))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BudgetPulse Analysis Web App.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8050)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    ALLOWED_HOSTS.add("*" if args.host in ("0.0.0.0", "::") else args.host)
    url = f"http://{args.host}:{args.port}"
    if not args.no_browser:
        def _open() -> None:
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    print(f"Starting Budget Analysis App at {url}")
    print("Login: on" if login.enabled else "Login: off. To set a password: uv run python -m app.auth")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
