"""Forecasting engine: competing models, rolling-origin backtests, and empirical prediction intervals.

Spending is forecast twice: directly, and bottom-up from five components (EMIs, other needs, wants, luxury,
savings moves). Everything is chosen on older backtest months and scored on newer months the choice never saw,
so the reported accuracy is honest. Pure Python standard library.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from app.analytics import BudgetEngine

TRAIN_WINDOW = 60
MAX_LEAD = 6
ORIGINS = 24
COMPONENTS = ("EMIs", "Other needs", "Wants", "Luxury", "Savings moves")

Model = Callable[[list[float], int], list[float]]


def next_months(ym: str, n: int) -> list[str]:
    y, m = map(int, ym.split("-"))
    return [f"{y + (m - 1 + i) // 12:04d}-{(m - 1 + i) % 12 + 1:02d}" for i in range(1, n + 1)]


def quantile(vals: list[float], q: float) -> float:
    s = sorted(vals)
    if not s:
        return 0.0
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def cap_spikes(vals: list[float], k: float = 3.5) -> list[float]:
    """Cap one-off spikes at median + k robust deviations, so a property payment does not set the trend."""
    if len(vals) < 6:
        return list(vals)
    med = statistics.median(vals)
    mad = statistics.median(abs(v - med) for v in vals) * 1.4826
    if mad <= 0:
        return list(vals)
    return [min(v, med + k * mad) for v in vals]


# ---------- Candidate models: each maps (history, horizon) -> forecasts ----------
def last_value(y: list[float], h: int) -> list[float]:
    return [y[-1]] * h


def seasonal_naive(y: list[float], h: int) -> list[float]:
    return [y[-12 + i % 12] if len(y) >= 12 else y[-1] for i in range(h)]


def recent_average(y: list[float], h: int) -> list[float]:
    return [statistics.fmean(y[-6:])] * h


def yearly_median(y: list[float], h: int) -> list[float]:
    return [statistics.median(y[-12:])] * h


def damped_trend(y: list[float], h: int) -> list[float]:
    """Exponential smoothing with a damped trend; parameters minimise one-step error."""
    best = (math.inf, y[-1], 0.0, 0.9)
    for alpha in (0.1, 0.25, 0.5, 0.8):
        for beta in (0.0, 0.1):
            for phi in (0.8, 0.95):
                level, trend, sse = y[0], 0.0, 0.0
                for v in y[1:]:
                    pred = level + phi * trend
                    sse += (v - pred) ** 2
                    new = alpha * v + (1 - alpha) * pred
                    trend = beta * (new - level) + (1 - beta) * phi * trend
                    level = new
                if sse < best[0]:
                    best = (sse, level, trend, phi)
    _, level, trend, phi = best
    out, step = [], 0.0
    for i in range(1, h + 1):
        step += phi**i
        out.append(max(0.0, level + step * trend))
    return out


def theta(y: list[float], h: int) -> list[float]:
    """Theta method: half the long-run linear trend plus a smoothed level."""
    n = len(y)
    xm, ym = (n - 1) / 2, statistics.fmean(y)
    denom = sum((i - xm) ** 2 for i in range(n)) or 1.0
    slope = sum((i - xm) * (v - ym) for i, v in enumerate(y)) / denom
    level = y[0]
    for v in y[1:]:
        level = 0.3 * v + 0.7 * level
    return [max(0.0, level + 0.5 * slope * i) for i in range(1, h + 1)]


def seasonal_average(y: list[float], h: int) -> list[float]:
    """Recent level multiplied by a shrunken month-of-year index."""
    if len(y) < 24:
        return recent_average(y, h)
    n = len(y)
    mean = statistics.fmean(y) or 1.0
    by_pos: dict[int, list[float]] = defaultdict(list)
    for i, v in enumerate(y):
        by_pos[(i - n) % 12].append(v / mean)
    index = {p: 1 + 0.5 * (statistics.fmean(v) - 1) for p, v in by_pos.items()}
    level = statistics.fmean(v / (index[(i - 12) % 12] or 1.0) for i, v in enumerate(y[-12:]))
    return [max(0.0, level * index[i % 12]) for i in range(h)]


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve a small dense linear system by Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [[*row, b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[p] = m[p], m[c]
        if abs(m[c][c]) < 1e-12:
            continue
        for r in range(c + 1, n):
            f = m[r][c] / m[c][c]
            if f:
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        tail = sum(m[r][k] * x[k] for k in range(r + 1, n))
        x[r] = (m[r][n] - tail) / m[r][r] if abs(m[r][r]) > 1e-12 else 0.0
    return x


def ridge_regression(y: list[float], h: int, lam: float = 3.0) -> list[float]:
    """Autoregression on recent months, last year, and the time of year, with ridge shrinkage."""
    if len(y) < 30:
        return recent_average(y, h)
    scale = statistics.fmean(y) or 1.0
    z = [v / scale for v in y]

    def features(hist: list[float], pos: int) -> list[float]:
        ang = 2 * math.pi * pos / 12
        return [1.0, hist[-1] - 1, hist[-2] - 1, statistics.fmean(hist[-3:]) - 1, statistics.fmean(hist[-12:]) - 1,
                hist[-12] - 1, math.sin(ang), math.cos(ang)]

    rows = [features(z[:i], i) for i in range(12, len(z))]
    targets = z[12:]
    k = len(rows[0])
    xtx = [[sum(r[i] * r[j] for r in rows) + (lam if i == j and i else 0.0) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * t for r, t in zip(rows, targets)) for i in range(k)]
    w = solve(xtx, xty)
    hist, out = list(z), []
    ceiling = 2 * max(z)
    for i in range(h):
        pred = sum(a * b for a, b in zip(w, features(hist, len(hist))))
        pred = min(ceiling, max(0.0, pred))
        hist.append(pred)
        out.append(pred * scale)
    return out


MODELS: dict[str, Model] = {
    "Last value": last_value,
    "Same month last year": seasonal_naive,
    "6-month average": recent_average,
    "12-month median": yearly_median,
    "Damped trend (ETS)": damped_trend,
    "Theta": theta,
    "Seasonal average": seasonal_average,
    "Ridge autoregression": ridge_regression,
}
BENCHMARKS = ("Last value", "Same month last year")


def _mae(errors: list[float]) -> float:
    return statistics.fmean(abs(e) for e in errors) if errors else 0.0


def backtest(series: list[float], robust: bool = True) -> dict[str, dict[int, list[float]]]:
    """Forecast 1-6 months ahead from each of the last 24 origins. Returns {model: {origin: [forecasts]}}."""
    n = len(series)
    first = max(12, n - ORIGINS)
    out: dict[str, dict[int, list[float]]] = {m: {} for m in MODELS}
    for origin in range(first, n):
        train = series[max(0, origin - TRAIN_WINDOW):origin]
        train = cap_spikes(train) if robust else train
        h = min(MAX_LEAD, n - origin)
        for name, model in MODELS.items():
            out[name][origin] = model(train, h)
    return out


def _errors(series: list[float], forecasts: dict[int, list[float]], origins: list[int]) -> list[float]:
    return [series[o + i] - f for o in origins for i, f in enumerate(forecasts[o])]


def fit_series(series: list[float], horizon: int, robust: bool = True) -> dict[str, Any]:
    """Run the competition for one series and return the blended forecast with its backtest."""
    train = cap_spikes(series[-TRAIN_WINDOW:]) if robust else series[-TRAIN_WINDOW:]
    if len(series) < 18:
        # Too little history to compare models fairly.
        return {"forecast": recent_average(train, horizon), "used": ["6-month average"], "scores": [], "backtest": {}, "select": [], "test": []}
    bt = backtest(series, robust)
    origins = sorted(bt["Last value"])
    half = len(origins) // 2
    # Selection may only use outcomes known before the test period starts.
    select = [o for o in origins[:half] if o + min(MAX_LEAD, len(series) - o) <= origins[half]] or origins[:half]
    test = origins[half:]
    select_mae = {m: _mae(_errors(series, bt[m], select)) for m in MODELS}
    top = sorted(MODELS, key=lambda m: select_mae[m])[:3]
    blend = {o: [statistics.median(col) for col in zip(*(bt[m][o] for m in top))] for o in origins}
    test_mae = {m: _mae(_errors(series, bt[m], test)) for m in MODELS}
    blend_mae = _mae(_errors(series, blend, test))
    naive = min(test_mae[b] for b in BENCHMARKS)
    scores = [{"model": m, "mae": test_mae[m], "used": m in top} for m in MODELS]
    scores.append({"model": "Blend of the 3 best", "mae": blend_mae, "used": True})
    for row in scores:
        row["skill_pct"] = round((1 - row["mae"] / naive) * 100, 1) if naive > 0 else 0.0
        row["mae"] = round(row["mae"], 2)
    scores.sort(key=lambda r: r["mae"])
    return {
        "forecast": [statistics.median(col) for col in zip(*(MODELS[m](train, horizon) for m in top))],
        "used": top, "scores": scores, "backtest": blend, "select": select, "test": test,
        "test_mae": blend_mae, "select_mae": _mae(_errors(series, blend, select)), "naive_mae": naive,
    }


def _component(engine: BudgetEngine, category: str, pillar: str) -> str:
    if engine.profile.is_financing(category):
        return "EMIs"
    return {"Needs": "Other needs", "Savings": "Savings moves"}.get(pillar, pillar)


def monthly_components(
    engine: BudgetEngine, account: str | None, exclude_transfers: bool, exclude_loans: bool
) -> tuple[list[str], dict[str, list[float]]]:
    """Complete months with no gaps, and one aligned series each for income, spending, and spending components."""
    txns = engine._filter_txns(account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans)
    if not txns:
        return [], {}
    months = engine.complete_months(sorted({t.ym for t in txns}))
    y0, m0 = map(int, months[0].split("-"))
    y1, m1 = map(int, months[-1].split("-"))
    yms = [months[0], *next_months(months[0], (y1 - y0) * 12 + m1 - m0)]
    pos = {ym: i for i, ym in enumerate(yms)}
    out = {k: [0.0] * len(yms) for k in ("income", "expense", *COMPONENTS)}
    for t in txns:
        i = pos.get(t.ym)
        if i is None:
            continue
        out["income"][i] += t.earned
        out["expense"][i] += t.spend
        out[_component(engine, t.category, t.pillar)][i] += t.spend
    return yms, {k: [max(0.0, v) for v in vals] for k, vals in out.items()}


def build_forecast(
    engine: BudgetEngine,
    account: str | None = None,
    exclude_transfers: bool = True,
    exclude_loans: bool = True,
    robust: bool = True,
    horizon: int = 36,
) -> dict[str, Any]:
    """Income and spending forecast shared by every panel. Cached per ledger, so all panels agree."""
    acc = None if account in (None, "ALL") else account
    key = ("forecast", acc, exclude_transfers, exclude_loans, robust, horizon)
    return engine.memo(key, lambda: _build_forecast(engine, acc, exclude_transfers, exclude_loans, robust, horizon))


def _build_forecast(
    engine: BudgetEngine, account: str | None, exclude_transfers: bool, exclude_loans: bool, robust: bool, horizon: int
) -> dict[str, Any]:
    yms, data = monthly_components(engine, account, exclude_transfers, exclude_loans)
    if len(yms) < 4:
        return {"available": False}
    fits = {k: fit_series(v, horizon, robust) for k, v in data.items()}
    income, direct = fits["income"], fits["expense"]
    spend = data["expense"]

    bottom_up = [sum(fits[c]["forecast"][i] for c in COMPONENTS) for i in range(horizon)]
    method, expense_fc, expense_bt = "Direct total", direct["forecast"], direct["backtest"]
    comparison: dict[str, Any] = {}
    if direct["backtest"]:
        bu_bt = {o: [sum(v) for v in zip(*(fits[c]["backtest"][o] for c in COMPONENTS))] for o in direct["backtest"]}
        bu_select = _mae(_errors(spend, bu_bt, direct["select"]))
        comparison = {
            "direct_mae": round(_mae(_errors(spend, direct["backtest"], direct["test"])), 2),
            "bottom_up_mae": round(_mae(_errors(spend, bu_bt, direct["test"])), 2),
        }
        if bu_select < direct["select_mae"]:
            method, expense_fc, expense_bt = "Bottom-up from 5 components", bottom_up, bu_bt

    # Whole error paths keep the month-to-month and income/spending correlation that single draws would lose.
    origins = sorted(expense_bt)
    paths = [
        {"income": [data["income"][o + i] - f for i, f in enumerate(income["backtest"][o])],
         "expense": [spend[o + i] - f for i, f in enumerate(expense_bt[o])]}
        for o in origins if len(expense_bt[o]) >= 3
    ] or [{"income": [0.0], "expense": [0.0]}]

    accuracy: dict[str, Any] = {}
    if origins:
        select, test = direct["select"], direct["test"]
        lo, hi = (quantile(_errors(spend, expense_bt, select), q) for q in (0.1, 0.9))
        test_err = _errors(spend, expense_bt, test)
        naive = direct["naive_mae"]
        typical = statistics.median(spend[-12:]) or 1.0
        one_step = [spend[o] - expense_bt[o][0] for o in test]
        inc_one_step = [data["income"][o] - income["backtest"][o][0] for o in test]
        accuracy = {
            "expense_mae": round(_mae(test_err), 2),
            "expense_skill_pct": round((1 - _mae(test_err) / naive) * 100, 1) if naive else 0.0,
            "expense_typical_miss_pct": round(statistics.median(abs(e) for e in one_step) / typical * 100, 1),
            "income_mae": round(income["test_mae"], 2),
            "income_typical_miss_pct": round(statistics.median(abs(e) for e in inc_one_step) / (statistics.median(data["income"][-12:]) or 1.0) * 100, 1),
            "coverage_80_pct": round(sum(lo <= e <= hi for e in test_err) / len(test_err) * 100, 1) if test_err else None,
            "test_months": len(test),
        }
    return {
        "available": True, "months": yms, "history": data, "future_months": next_months(yms[-1], horizon),
        "income": income["forecast"], "expense": expense_fc, "components": {c: fits[c]["forecast"] for c in COMPONENTS},
        "method": method, "comparison": comparison, "error_paths": paths, "accuracy": accuracy,
        "income_scores": income["scores"], "expense_scores": direct["scores"],
        "component_models": {c: fits[c]["used"] for c in COMPONENTS}, "income_models": income["used"], "expense_models": direct["used"],
    }


def simulate(
    fc: dict[str, Any], start: float, horizon: int, expense_mult: float = 1.0, income_mult: float = 1.0, paths: int = 600
) -> dict[str, Any]:
    """Monte Carlo over real past forecast errors: monthly spending, monthly gap, and net worth."""
    rng = random.Random(2026)
    spend = [[] for _ in range(horizon)]
    gap = [[] for _ in range(horizon)]
    worth = [[] for _ in range(horizon)]
    totals = []
    for _ in range(paths):
        nw, total = start, 0.0
        block: dict[str, list[float]] = {}
        k = 0
        for i in range(horizon):
            if not block or k >= len(block["expense"]):
                block, k = rng.choice(fc["error_paths"]), 0
            inc = max(0.0, (fc["income"][i] + block["income"][k]) * income_mult)
            exp = max(0.0, (fc["expense"][i] + block["expense"][k]) * expense_mult)
            k += 1
            nw += inc - exp
            total += inc - exp
            spend[i].append(exp)
            gap[i].append(inc - exp)
            worth[i].append(nw)
        totals.append(total)

    def bands(cols: list[list[float]]) -> list[dict[str, float]]:
        return [{"p10": quantile(c, 0.1), "p50": quantile(c, 0.5), "p90": quantile(c, 0.9)} for c in cols]

    return {
        "expense": bands(spend), "gap": bands(gap), "net_worth": bands(worth),
        "deficit_prob": [round(sum(v < 0 for v in c) / paths * 100, 1) for c in gap],
        "prob_positive": round(sum(t > 0 for t in totals) / paths * 100, 1),
        "total_p10": quantile(totals, 0.1), "total_p50": quantile(totals, 0.5), "total_p90": quantile(totals, 0.9),
    }
