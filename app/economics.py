"""The ledger as an economist, a statistician, and a financial adviser would read it: time series, prices, and reactions to income.

Everything works on complete months without transfers and personal loans, and follows no top-bar filter, because each
question needs a long history. A result that is not clear is reported as not clear. Payment sizes stand in for prices,
since a ledger has no quantities; every text that uses them says so.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from app.analytics import BudgetEngine, Transaction
from app.profile import matches_any
from app.stats import autocorrelation_test, density, mad_sd, mann_kendall_p, ols_hac, theil_sen, winsorize

if TYPE_CHECKING:
    from app.advisor import Note

MIN_MONTHS = 24
MAX_SPREAD = 0.45  # Typical distance from the middle payment (log): above it, a payee sells many different things.
SURE_Z = 2.6  # Stricter than usual, because many categories are tested at once.
Z90 = 1.645
SHOWN_MONTHS = 72
ECONOMIC_VITALS = (
    # key, name, unit, healthy from, healthy to, whether higher is better
    ("saved", "Saved from income", "%", 20.0, None),
    ("invested", "Money put into savings", "%", 15.0, None),
    ("emi", "Loan EMIs", "%", None, 35.0),
    ("needs", "Needs without EMIs", "%", None, 50.0),
    ("runway", "Months of needs in the bank", "months", 3.0, None),
    ("card", "Card debt against income", "months", None, 0.3),
)


def _add(ym: str, n: int) -> str:
    y, m = divmod(int(ym[:4]) * 12 + int(ym[5:]) - 1 + n, 12)
    return f"{y:04d}-{m + 1:02d}"


def _calendar(first: str, last: str) -> list[str]:
    out = [first]
    while out[-1] < last:
        out.append(_add(out[-1], 1))
    return out


def build_economics(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("economics", lambda: _economics(engine))


def _economics(engine: BudgetEngine) -> dict[str, Any]:
    done = engine.complete_months()
    txns = [t for t in engine.transactions if t.kind not in ("transfer", "loan")]
    if len(done) < MIN_MONTHS or not txns:
        return {"available": False, "reason": f"These charts need {MIN_MONTHS} complete months. This ledger has {len(done)}."}
    months = _calendar(done[0], done[-1])
    inside = set(months)
    txns = [t for t in txns if t.ym in inside]
    spend: Counter[str] = Counter()
    income: Counter[str] = Counter()
    living: Counter[str] = Counter()
    invested: Counter[str] = Counter()
    for t in txns:
        income[t.ym] += t.earned
        spend[t.ym] += t.spend
        (invested if t.pillar == "Savings" else living)[t.ym] += t.spend
    elasticity = _elasticities(txns, months)
    prices = _prices(engine, txns, months)
    signal = _decompose(txns, months, [living[m] for m in months])
    out = {
        "available": True, "from": months[0], "to": months[-1], "months": len(months),
        "signal": signal, "memory": _memory([living[m] for m in months]), "prices": prices, "income": _real_income(months, income, prices),
        "movers": _movers(txns, months), "elasticity": elasticity, "response": _response(months, income, living, invested),
        "ridges": _ridges(txns), "vitals": _vitals(engine, txns, months, income, spend, invested), "clock": _clock(months, income, spend),
        "table": _table(engine, txns, months, elasticity),
    }
    out["stress"] = _stress(engine, txns, months, income, living, out)
    out["reading"] = _reading(engine.profile.format_money, out)
    return out


# ---------- signal, season, surprise ----------
def _decompose(txns: list[Transaction], months: list[str], values: list[float]) -> dict[str, Any]:
    """Split monthly cost into a slow trend, a yearly pattern, and what is left. Extreme months may not bend the first two."""
    n = len(values)
    calm = winsorize(values, 3.0)
    trend = []
    for i in range(n):
        if 6 <= i < n - 6:
            trend.append((0.5 * calm[i - 6] + sum(calm[i - 5:i + 6]) + 0.5 * calm[i + 6]) / 12)
        else:
            part = calm[max(0, i - 6):i + 7]
            trend.append(statistics.fmean(part))
    by_month: dict[int, list[float]] = defaultdict(list)
    for m, v, t in zip(months, calm, trend):
        by_month[int(m[5:])].append(v - t)
    raw = {m: statistics.median(v) for m, v in by_month.items()}
    centre = statistics.fmean(raw.values())
    season = {m: v - centre for m, v in raw.items()}
    rest_calm = [v - t - season[int(m[5:])] for m, v, t in zip(months, calm, trend)]
    rest = [v - t - season[int(m[5:])] for m, v, t in zip(months, values, trend)]

    def strength(part: list[float]) -> float:
        total = statistics.pvariance([p + r for p, r in zip(part, rest_calm)])
        return max(0.0, 1 - statistics.pvariance(rest_calm) / total) if total > 0 else 0.0

    limit = 3 * mad_sd(rest)
    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    usual: Counter[str] = Counter()
    for t in txns:
        if t.pillar != "Savings":
            by_cat[t.ym][t.category] += t.spend
            usual[t.category] += t.spend / n
    points = []
    for i in range(max(0, n - SHOWN_MONTHS), n):
        m = months[i]
        out = abs(rest[i]) > limit > 0
        why = ""
        if out:
            cats = by_cat[m] if rest[i] > 0 else usual
            why = max(cats, key=lambda c: (by_cat[m][c] - usual[c]) * (1 if rest[i] > 0 else -1), default="")
        points.append({"ym": m, "value": round(values[i], 2), "trend": round(trend[i], 2), "season": round(season[int(m[5:])], 2), "rest": round(rest[i], 2), "surprise": out, "why": why})
    order = sorted(season, key=lambda k: season[k])
    return {
        "points": points, "limit": round(limit, 2), "trend_strength": round(strength(trend), 2), "season_strength": round(strength([season[int(m[5:])] for m in months]), 2),
        "season": [{"month": m, "value": round(season[m], 2)} for m in sorted(season)], "high_month": order[-1], "low_month": order[0],
        "trend_now": round(trend[-1], 2), "trend_year_ago": round(trend[-13], 2), "typical_miss": round(mad_sd(rest), 2),
    }


def _memory(values: list[float]) -> dict[str, Any]:
    """Does a costly month tend to be followed by another one, or by a cheap one? Measured without the slow trend."""
    lags = [{"lag": k, "r": round(r, 3), "lo": round(lo, 3), "hi": round(hi, 3), "clear": not lo <= r <= hi} for k, (r, lo, hi) in enumerate(autocorrelation_test(winsorize(values, 3.0), 24), 1)]
    return {"lags": lags, "clear": [x["lag"] for x in lags if x["clear"]]}


# ---------- prices ----------
def _prices(engine: BudgetEngine, txns: list[Transaction], months: list[str]) -> dict[str, Any]:
    """A private price index from payments to the same payee in two years, at their typical size.

    A payment size is only close to a price when it hardly varies, so payees with very different amounts are left out.
    Money for people and trips is left out too: a larger allowance is a decision, not a price.
    """
    people = engine.profile.people_words
    windows = []
    for k in range(min(9, len(months) // 12)):
        end = len(months) - 12 * k
        windows.append(months[end - 12:end])
    windows.reverse()
    if len(windows) < 2:
        return {"available": False, "reason": "A price comparison needs two full years."}
    where = {m: i for i, w in enumerate(windows) for m in w}
    items: dict[tuple[str, str], dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    total: Counter[int] = Counter()
    for t in txns:
        i = where.get(t.ym)
        if i is None or t.kind != "expense" or t.pillar == "Savings" or engine.profile.is_financing(t.category) or t.spend <= 0:
            continue
        total[i] += t.spend
        if t.pillar == "Luxury" or t.meaning or t.payee == "(No Payee)" or engine.profile.has_tag(t.category, "religious") or matches_any(f"{t.category} {t.payee}", engine.profile.rule("trip_words")) or matches_any(f"{t.category} {t.payee} {t.description}", people):
            continue
        items[(t.category, t.counterparty)][i].append(t.spend)
    years, level = [{"label": windows[0][-1], "from": windows[0][0], "index": 100.0, "change_pct": None, "coverage_pct": None, "error_pct": None, "items": 0}], 100.0
    latest: list[dict[str, Any]] = []
    for i in range(1, len(windows)):
        basket = []
        for (cat, who), sizes in items.items():
            a, b = sizes.get(i - 1, []), sizes.get(i, [])
            if len(a) >= 3 and len(b) >= 3 and max(mad_sd([math.log(v) for v in a]), mad_sd([math.log(v) for v in b])) <= MAX_SPREAD:
                old, new = statistics.median(a), statistics.median(b)
                share = (sum(a) / total[i - 1] + sum(b) / total[i]) / 2
                basket.append({"category": cat, "payee": who, "old": round(old, 2), "new": round(new, 2), "change_pct": round((new / old - 1) * 100, 1), "spend": round(sum(b), 2), "_w": share, "_r": math.log(max(0.5, min(2.0, new / old)))})
        weight = sum(x["_w"] for x in basket)
        change, error = None, 0.0
        if len(basket) >= 5 and weight:
            mean = sum(x["_w"] * x["_r"] for x in basket) / weight
            change = math.exp(mean) - 1
            error = math.sqrt(sum((x["_w"] * (x["_r"] - mean)) ** 2 for x in basket)) / weight
        level *= 1 + (change or 0.0)
        years.append({
            "label": windows[i][-1], "from": windows[i][0], "index": round(level, 1), "change_pct": None if change is None else round(change * 100, 1), "items": len(basket), "error_pct": round(error * Z90 * 100, 1),
            "coverage_pct": round(weight * 100, 1), "spend_change_pct": round((total[i] / total[i - 1] - 1) * 100, 1) if total[i - 1] else None,
        })
        for x in basket:
            x["effect"] = round(x["spend"] - x["spend"] * x["old"] / x["new"], 2)
        latest = basket
    known = [y["change_pct"] for y in years[1:] if y["change_pct"] is not None]
    if not known:
        return {"available": False, "reason": "Too few payees were paid at least three times in two years in a row."}
    top = sorted(latest, key=lambda x: -abs(x["effect"]))[:12]
    for x in latest:
        x.pop("_w"), x.pop("_r")
    span = len(years) - 1
    return {"available": True, "years": years, "items": top, "average_pct": round((level / 100) ** (1 / span) * 100 - 100, 1), "latest_pct": years[-1]["change_pct"], "coverage_pct": years[-1]["coverage_pct"], "error_pct": years[-1]["error_pct"],
            "clear": years[-1]["change_pct"] is not None and abs(years[-1]["change_pct"]) > years[-1]["error_pct"]}


def _real_income(months: list[str], income: Counter[str], prices: dict[str, Any]) -> dict[str, Any]:
    """Income of each year in the money of the latest year."""
    if not prices["available"]:
        return {"available": False, "reason": prices["reason"]}
    now = prices["years"][-1]["index"]
    rows = []
    for y in prices["years"]:
        got = sum(income[m] for m in _calendar(y["from"], y["label"]))
        rows.append({"label": y["label"], "from": y["from"], "nominal": round(got, 2), "real": round(got * now / y["index"], 2)})
    a, b = rows[-2], rows[-1]
    first = rows[0]
    return {
        "available": b["nominal"] > 0 and a["nominal"] > 0, "reason": "No income is recorded in the last two years.", "rows": rows,
        "raise_pct": round((b["nominal"] / a["nominal"] - 1) * 100, 1) if a["nominal"] else None, "real_raise_pct": round((b["real"] / a["real"] - 1) * 100, 1) if a["real"] else None,
        "long_pct": round(((b["real"] / first["real"]) ** (1 / (len(rows) - 1)) - 1) * 100, 1) if first["real"] > 0 else None,
    }


# ---------- what changed ----------
def build_mover_payees(engine: BudgetEngine, category: str) -> dict[str, Any]:
    """The level below a category on the same chart: which payees moved it."""
    months = engine.complete_months()
    if len(months) < MIN_MONTHS:
        return {"rows": [], "others": 0, "total": 0, "before": 0, "volume": 0, "size": 0}
    txns = [t for t in engine.transactions if t.category == category and t.kind not in ("transfer", "loan")]
    return _movers(txns, _calendar(months[0], months[-1]), lambda t: t.counterparty)


def _movers(txns: list[Transaction], months: list[str], key: Callable[[Transaction], str] = lambda t: t.category) -> dict[str, Any]:
    """Change of the last 12 months against the 12 before, split into more payments and bigger payments. The parts add up exactly."""
    now, before = set(months[-12:]), set(months[-24:-12])
    n: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    s: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    top: dict[str, float] = defaultdict(float)
    for t in txns:
        if t.spend > 0 and t.pillar != "Savings" and (t.ym in now or t.ym in before):
            i, name = int(t.ym in now), key(t)
            n[name][i] += 1
            s[name][i] += t.spend
            if i:
                top[name] = max(top[name], t.spend)
    rows = []
    for c in s:
        (n0, n1), (s0, s1) = n[c], s[c]
        if n0 and n1:
            volume = (n1 - n0) * (s0 / n0 + s1 / n1) / 2
        else:
            volume = s1 - s0  # New or finished: there is no size to compare.
        rows.append({
            "category": c, "before": round(s0, 2), "now": round(s1, 2), "change": round(s1 - s0, 2), "volume": round(volume, 2), "size": round(s1 - s0 - volume, 2),
            "n_before": n0, "n_now": n1, "one_payment": bool(s1 > s0 and top[c] > 0.6 * s1 and n1 > 1),
        })
    rows.sort(key=lambda r: -abs(r["change"]))
    return {"rows": rows[:14], "others": round(sum(r["change"] for r in rows[14:]), 2), "total": round(sum(r["change"] for r in rows), 2), "before": round(sum(r["before"] for r in rows), 2), "volume": round(sum(r["volume"] for r in rows), 2), "size": round(sum(r["size"] for r in rows), 2)}


# ---------- reactions to income ----------
def _rolling_growth(series: list[float], span: int = 12, step: int = 3) -> list[float | None]:
    """Yearly growth (log) of the 12-month total, once a quarter."""
    out: list[float | None] = []
    for end in range(len(series), 2 * span - 1, -step):
        a, b = sum(series[end - 2 * span:end - span]), sum(series[end - span:end])
        out.append(math.log(b / a) if a > 0 and b > 0 else None)
    return out[::-1]


def _elasticities(txns: list[Transaction], months: list[str]) -> dict[str, Any]:
    """If income grows by 1%, by how much does each category grow? Yearly growth against yearly growth, once a quarter.

    The yearly totals overlap, so few of these points are independent. A link counts only when it is strong and has the same direction in both halves of the history.
    """
    income: Counter[str] = Counter()
    by: dict[str, Counter[str]] = defaultdict(Counter)
    for t in txns:
        income[t.ym] += t.earned
        by[t.category][t.ym] += t.spend
    x = _rolling_growth([income[m] for m in months])
    if len([v for v in x if v is not None]) < 16:
        return {"available": False, "reason": "A link to income needs about six years of income and spending."}
    rows = []
    recent = set(months[-12:])
    for cat, per in by.items():
        yearly = sum(per[m] for m in recent)
        if yearly <= 0:
            continue
        pairs = [(a, b) for a, b in zip(x, _rolling_growth([per[m] for m in months])) if a is not None and b is not None]
        if len(pairs) < 16:
            continue
        xs, ys = winsorize([p[0] for p in pairs], 4), winsorize([p[1] for p in pairs], 4)
        fit = ols_hac([[v] for v in xs], ys, 6)
        if not fit or not math.isfinite(fit[1][1]) or statistics.pstdev(xs) < 0.02:
            continue
        b, se = fit[1]
        lo, hi = b - Z90 * se, b + Z90 * se
        half = len(xs) // 2
        halves = [ols_hac([[v] for v in xs[p]], ys[p], 3) for p in (slice(0, half), slice(half, None))]
        holds = all(h and h[1][0] * b > 0 for h in halves) and se > 0 and abs(b) / se >= SURE_Z  # The same direction in both halves of the history.
        kind = "No clear link" if not holds else "Luxury" if lo > 1 else "Need" if lo > 0 and hi < 1 else "Rises with income" if lo > 0 else "Falls when income rises" if hi < 0 else "No clear link"
        rows.append({"category": cat, "e": round(b, 2), "lo": round(lo, 2), "hi": round(hi, 2), "kind": kind, "yearly": round(yearly, 2), "n": len(pairs)})
    rows.sort(key=lambda r: -r["yearly"])
    if not rows:
        return {"available": False, "reason": "No category was used often enough to compare it with income."}
    shown = sorted(rows[:16], key=lambda r: -r["e"])
    return {"available": True, "rows": shown, "all": {r["category"]: r for r in rows}, "clear": sum(r["kind"] != "No clear link" for r in shown)}


def _response(months: list[str], income: Counter[str], living: Counter[str], invested: Counter[str]) -> dict[str, Any]:
    """Where an extra amount of income goes in the following months (local projections on income surprises)."""
    inc, liv, inv = [income[m] for m in months], winsorize([living[m] for m in months], 4), winsorize([invested[m] for m in months], 4)
    surprise = [None if i < 12 else inc[i] - statistics.median(inc[i - 12:i]) for i in range(len(inc))]
    known = [s for s in surprise if s is not None]
    if len(known) < 30 or statistics.pstdev(known) == 0:
        return {"available": False, "reason": "This needs about four years in which income sometimes differs from the usual month."}
    cap = max(3 * mad_sd(known), statistics.quantiles([abs(k) for k in known], n=20)[-1])
    x = [None if s is None else max(-cap, min(cap, s)) for s in surprise]
    out: dict[str, Any] = {"available": True, "months": len(known), "typical": round(statistics.median(inc[-12:]), 2)}
    for name, series in (("spent", liv), ("invested", inv)):
        steps = []
        for h in range(7):
            rows, ys = [], []
            for i in range(13, len(months) - h):
                if x[i] is None or x[i - 1] is None:
                    continue
                usual = statistics.fmean(series[i - 6:i])
                rows.append([x[i], x[i - 1]])
                ys.append(sum(series[i:i + h + 1]) - usual * (h + 1))
            fit = ols_hac(rows, ys, h + 2)
            if fit:
                b, se = fit[1]
                steps.append({"h": h, "share": round(b * 100, 1), "lo": round((b - Z90 * se) * 100, 1), "hi": round((b + Z90 * se) * 100, 1)})
        out[name] = steps
    if len(out["spent"]) < 7:
        return {"available": False, "reason": "There are too few months with a different income."}
    three = out["spent"][3]
    out["clear"] = three["lo"] > 0 or three["hi"] < 0
    out["after_3"] = three
    out["good_months"] = sum(k > 0.15 * out["typical"] for k in known) if out["typical"] > 0 else 0
    return out


# ---------- shapes and ratios ----------
def _ridges(txns: list[Transaction]) -> dict[str, Any]:
    """The mix of small and large payments in every year, on a log scale."""
    by: dict[int, list[float]] = defaultdict(list)
    for t in txns:
        if t.amount < 0 and t.pillar != "Savings":
            by[t.year].append(math.log10(max(1.0, -t.amount)))
    years = [y for y in sorted(by) if len(by[y]) >= 40][-14:]
    if len(years) < 2:
        return {"available": False, "reason": "At least two years with 40 payments are needed."}
    pool = sorted(v for y in years for v in by[y])
    lo, hi = pool[int(len(pool) * 0.004)], pool[int(len(pool) * 0.996)]
    grid = [lo + (hi - lo) * i / 56 for i in range(57)]
    rows = []
    for y in years:
        v = sorted(by[y])
        rows.append({"year": y, "n": len(v), "median": round(10 ** statistics.median(v), 2), "big": round(10 ** v[int(len(v) * 0.95)], 2), "curve": [round(d, 4) for d in density(v, grid, 0.13)]})
    return {"available": True, "grid": [round(10 ** g, 2) for g in grid], "rows": rows, "partial_year": txns[-1].year if txns[-1].month < 12 else None}


def _average_balances(engine: BudgetEngine) -> dict[str, dict[str, float]]:
    """Average money in the accounts and on the cards per month. The balance at the end of a month flatters: it is often taken just after payday."""
    out: dict[str, dict[str, float]] = {}
    moves: dict[bool, Counter[str]] = {True: Counter(), False: Counter()}
    for t in engine.transactions:
        info = engine.accounts.get(t.account)
        moves[bool(info and info.is_credit)][t.date_str] += t.amount
    level = {credit: sum(a.signed_current_balance for a in engine.accounts.values() if a.is_credit == credit) for credit in (True, False)}
    day, first = engine.transactions[-1].date.date(), engine.transactions[0].date.date()
    days: Counter[str] = Counter()
    while day >= first:  # Backwards from today's balance, which is the one figure that is known for certain.
        ym, iso = f"{day.year:04d}-{day.month:02d}", day.isoformat()
        entry = out.setdefault(ym, {"assets": 0.0, "debt": 0.0})
        entry["assets"] += max(0.0, level[False])
        entry["debt"] += max(0.0, -level[True])
        days[ym] += 1
        for credit in (True, False):
            level[credit] -= moves[credit][iso]
        day -= timedelta(days=1)
    return {ym: {k: v / days[ym] for k, v in e.items()} for ym, e in out.items()}


def _vitals(engine: BudgetEngine, txns: list[Transaction], months: list[str], income: Counter[str], spend: Counter[str], invested: Counter[str]) -> dict[str, Any]:
    emi: Counter[str] = Counter()
    needs: Counter[str] = Counter()
    for t in txns:
        if engine.profile.is_financing(t.category):
            emi[t.ym] += t.spend
        elif t.pillar == "Needs":
            needs[t.ym] += t.spend
    money = _average_balances(engine)
    points = []
    for i in range(max(11, len(months) - 48), len(months)):
        w = months[i - 11:i + 1]
        inc = sum(income[m] for m in w)
        need = sum(needs[m] for m in w)
        m = months[i]
        held = money.get(m)
        ratio = lambda v: round(v / inc * 100, 1) if inc > 0 else None  # noqa: B023, E731
        points.append({
            "ym": m, "saved": ratio(inc - sum(spend[x] - invested[x] for x in w)), "invested": ratio(sum(invested[x] for x in w)), "emi": ratio(sum(emi[x] for x in w)), "needs": ratio(need),
            "runway": round(held["assets"] / (need / 12), 2) if held and need > 0 else None, "card": round(held["debt"] / (inc / 12), 2) if held and inc > 0 else None,
        })
    signs = []
    for key, name, unit, low, high in ECONOMIC_VITALS:
        values = [p[key] for p in points if p[key] is not None]
        if not values:
            continue
        now, year_ago = values[-1], values[-13] if len(values) > 12 else values[0]
        ok = (low is None or now >= low) and (high is None or now <= high)
        better = None if abs(now - year_ago) < (1 if unit == "%" else 0.1) else (now > year_ago) == (low is not None)
        signs.append({"key": key, "name": name, "unit": unit, "low": low, "high": high, "now": now, "year_ago": year_ago, "healthy": ok, "better": better})
    return {"points": points, "signs": signs, "healthy": sum(s["healthy"] for s in signs)}


def _clock(months: list[str], income: Counter[str], spend: Counter[str]) -> dict[str, Any]:
    """Yearly growth of income and of spending, a point per quarter: the business cycle of a household."""
    rows = []
    for end in range(len(months), 23, -3):
        a, b = months[end - 24:end - 12], months[end - 12:end]
        i0, i1, s0, s1 = sum(income[m] for m in a), sum(income[m] for m in b), sum(spend[m] for m in a), sum(spend[m] for m in b)
        if min(i0, i1, s0, s1) <= 0:
            break
        x, y = (i1 / i0 - 1) * 100, (s1 / s0 - 1) * 100
        phase = ("Building" if y <= x else "Stretching") if x >= 0 else ("Trimming" if y <= x else "Squeezed")
        rows.append({"ym": b[-1], "from": b[0], "income": round(x, 1), "spend": round(y, 1), "phase": phase})
    rows = rows[:16][::-1]
    if len(rows) < 3:
        return {"available": False, "reason": "The clock needs income and spending in at least two and a half years."}
    streak = 1
    while streak < len(rows) and rows[-1 - streak]["phase"] == rows[-1]["phase"]:
        streak += 1
    return {"available": True, "rows": rows, "phase": rows[-1]["phase"], "streak": streak}


# ---------- stress test ----------
def _stress(engine: BudgetEngine, txns: list[Transaction], months: list[str], income: Counter[str], living: Counter[str], found: dict[str, Any]) -> dict[str, Any]:
    """What one bad event would cost, next to the money that is there to pay for it."""
    last = months[-12:]
    health: Counter[str] = Counter()
    emi = lux = 0.0
    for t in txns:
        if engine.profile.classify_value(t.category, t.pillar) == "Health" or t.meaning == "Health":
            health[t.ym] += t.spend
        if t.ym in last:
            emi += t.spend if engine.profile.is_financing(t.category) else 0.0
            lux += t.spend if t.pillar == "Luxury" else 0.0
    cost = sum(living[m] for m in last)
    usual_income = statistics.median(income[m] for m in last)
    totals = engine.net_worth_totals()
    cash, card = max(0.0, totals["assets"]), max(0.0, -totals["liabilities"])
    events = []

    def add(name: str, amount: float, how: str) -> None:
        if amount > 0:
            events.append({"name": name, "cost": round(amount, 2), "how": how, "covered_pct": round(min(100.0, cash / amount * 100), 1)})

    add("No salary for three months", 3 * usual_income, "Three times the usual monthly income of the last year.")
    worst = max(health, key=lambda m: health[m], default=None)
    if worst:
        add("Your costliest health month again", health[worst], f"All health payments of {worst}.")
    surprises = [p for p in found["signal"]["points"][-60:] if p["surprise"] and p["rest"] > 0]
    if surprises:
        big = max(surprises, key=lambda p: p["rest"])
        add("Your biggest surprise month again", big["rest"], f"What {big['ym']} cost above its usual level.")
    p = found["prices"]
    if p["available"] and p["average_pct"] > 0:
        add("One more year of your own price rise", cost * p["average_pct"] / 100, f"{p['average_pct']}% more for the same life, over 12 months.")
    add("Loan EMIs rise by a tenth", emi * 0.1, "10% on every EMI of the last 12 months.")
    events.sort(key=lambda e: -e["cost"])
    return {"events": events, "cash": round(cash, 2), "card": round(card, 2), "covered": sum(e["covered_pct"] >= 100 for e in events), "luxury_cut": round(lux * 0.2, 2)}


# ---------- one row per category ----------
def _table(engine: BudgetEngine, txns: list[Transaction], months: list[str], elasticity: dict[str, Any]) -> list[dict[str, Any]]:
    by: dict[str, Counter[str]] = defaultdict(Counter)
    for t in txns:
        by[t.category][t.ym] += t.spend
    window = months[-60:]
    known = elasticity.get("all", {})
    rows = []
    for cat, per in by.items():
        year = sum(per[m] for m in months[-12:])
        used = [m for m in window if per[m] > 0]
        if year <= 0 or len(used) < 8:
            continue
        values = [per[m] for m in window]
        quarters = [sum(values[i:i + 3]) for i in range(len(values) % 3, len(values), 3)]
        typical = statistics.fmean(quarters) or 1.0
        p = mann_kendall_p(quarters)
        by_month: dict[int, list[float]] = defaultdict(list)
        for m, v in zip(window, winsorize(values, 4)):
            by_month[int(m[5:])].append(v)
        means = {k: statistics.fmean(v) for k, v in by_month.items()}
        overall = statistics.fmean(means.values()) or 1.0
        peak = max(means, key=lambda k: means[k])
        rows.append({
            "category": cat, "monthly": round(year / 12, 2), "trend_pct": round(max(-999.0, min(999.0, theil_sen(quarters) * 4 / typical * 100)), 1), "steady": p < 0.05, "p": round(p, 3),
            "swing_pct": round(statistics.pstdev(values) / (statistics.fmean(values) or 1.0) * 100), "used_pct": round(len(used) / len(window) * 100),
            "peak_month": peak if means[peak] > 1.5 * overall else None, "elasticity": known.get(cat, {}).get("e"), "link": known.get(cat, {}).get("kind"), "emi": engine.profile.is_financing(cat),
        })
    return sorted(rows, key=lambda r: -r["monthly"])


# ---------- the reading ----------
MONTH = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _reading(fm: Callable[[float], str], d: dict[str, Any]) -> list[dict[str, str]]:
    """Five questions, each with an answer, its evidence, and how sure it is."""
    s, p, i, r, v, c = d["signal"], d["prices"], d["income"], d["response"], d["vitals"], d["clock"]
    out = []

    def say(question: str, answer: str, evidence: str, sure: str) -> None:
        out.append({"question": question, "answer": answer, "evidence": evidence, "sure": sure})

    change = (s["trend_now"] / s["trend_year_ago"] - 1) * 100 if s["trend_year_ago"] else 0.0
    verb = "rose" if change > 3 else "fell" if change < -3 else "stayed"
    where = f"from {fm(s['trend_year_ago'])} to {fm(s['trend_now'])}" if abs(change) > 3 else f"near {fm(s['trend_now'])}"
    say("Is your cost of living really moving?", f"Your underlying monthly cost {verb} {where} in a year.",
        f"One-off months and the yearly pattern are taken out. On a scale from 0 to 1, the trend stands out from the noise by {s['trend_strength']}.", "Clear" if s["trend_strength"] >= 0.6 else "Likely" if s["trend_strength"] >= 0.3 else "Not clear")
    if p["available"] and p["latest_pct"] is not None:
        say("Are you paying more, or buying more?", f"The same payees took {abs(p['latest_pct'])}% {'more' if p['latest_pct'] >= 0 else 'less'} per payment than a year ago." if p["clear"] else f"Payments to the same payees changed by {p['latest_pct']:+}%, which is within the usual scatter.",
            f"The likely range is {p['latest_pct'] - p['error_pct']:.0f}% to {p['latest_pct'] + p['error_pct']:.0f}%, from {p['years'][-1]['items']} payees with steady amounts that cover {p['coverage_pct']:.0f}% of your spending.", "Likely" if p["clear"] else "Not clear")
    if i["available"] and i["real_raise_pct"] is not None:
        say("Did your income keep up?", f"Income changed by {i['raise_pct']:+}% in a year, and by {i['real_raise_pct']:+}% after your own price rise.", f"{fm(i['rows'][-2]['nominal'])} before and {fm(i['rows'][-1]['nominal'])} in the last 12 months.", "Not clear" if abs(i["real_raise_pct"]) <= p["error_pct"] else "Clear" if p["coverage_pct"] >= 30 else "Likely")
    if r["available"]:
        a = r["after_3"]
        say("Where does extra income go?", f"Of every extra 100, about {max(0, a['share']):.0f} is spent within three months." if r["clear"] and a["share"] > 0 else "Your spending does not follow good or bad income months in a clear way.",
            f"The likely range is {a['lo']:.0f} to {a['hi']:.0f} out of 100, from {r['months']} months.", "Clear" if r["clear"] else "Not clear")
    if c["available"]:
        text = {"Building": "Income grows at least as fast as spending.", "Stretching": "Income grows, but spending grows faster.", "Trimming": "Income shrinks, and spending shrinks at least as fast.", "Squeezed": "Income shrinks faster than spending."}[c["phase"]]
        say("Which phase are you in?", f"{c['phase']}: {text}", f"For {c['streak']} quarter{'s' if c['streak'] > 1 else ''} in a row. {v['healthy']} of {len(v['signs'])} vital signs are in the healthy range.", "Clear" if c["streak"] >= 3 else "Likely")
    return out


def _low(name: str) -> str:
    return name[0].lower() + name[1:]


# ---------- notes ----------
class EconomicsNotes:
    """Adviser's notes for the Economist's View page; mixed into _PanelNotes."""

    e: BudgetEngine
    fm: Callable[[float], str]

    def _loud(self, rows: Iterable[dict[str, Any]], key: str = "category") -> list[dict[str, Any]]:
        """Notes never bring up quiet topics; the charts and the table still show them."""
        return [r for r in rows if not matches_any(str(r[key]), self.e.profile.quiet_topics)]

    def _eco(self) -> dict[str, Any] | None:
        d = build_economics(self.e)
        return d if d["available"] else None

    def _eco_part(self, name: str) -> dict[str, Any] | None:
        d = self._eco()
        return d[name] if d and d[name].get("available", True) else None

    def n_eco_kpis(self) -> Note | None:
        d = self._eco()
        if not d:
            return None
        bad = [_low(s["name"]) for s in d["vitals"]["signs"] if not s["healthy"]]
        return (f"{d['vitals']['healthy']} of {len(d['vitals']['signs'])} vital signs are healthy." + (f" Outside the range: {', '.join(bad)}." if bad else ""),
                "Start with the first one on that list; the Vital Signs panel shows its direction." if bad else "Keep the habits that brought you here, and look again in three months.")

    def d_eco_kpis(self) -> str | None:
        d = self._eco()
        return d and f"Everything on this page uses {d['months']} complete months, {d['from']} to {d['to']}, without transfers and personal loans."

    def n_eco_reading(self) -> Note | None:
        d = self._eco()
        if not d:
            return None
        sure = [r for r in d["reading"] if r["sure"] == "Clear"]
        return (f"{len(sure)} of {len(d['reading'])} answers are clear. " + (sure[0]["answer"] if sure else "The rest need more months before you act on them."), "Act only on answers marked Clear. Treat the others as questions to watch.")

    def d_eco_reading(self) -> str | None:
        d = self._eco()
        return d and "; ".join(f"{r['question'].rstrip('?')}: {r['sure'].lower()}" for r in d["reading"]) + "."

    def n_chart_eco_signal(self) -> Note | None:
        s = self._eco_part("signal")
        if not s:
            return None
        ups = [p for p in s["points"][-12:] if p["surprise"] and p["rest"] > 0]
        strong = s["season_strength"] >= 0.3
        most = max(ups, key=lambda p: p["rest"], default=None)
        cause = f"mostly {most['why']}" if most and self._loud([most], "why") else "from one event"
        return (f"{len(ups)} of the last 12 months were real surprises." + (f" The largest was {most['ym']}, {cause}." if most else " Your cost followed its usual path."),
                f"Expect {MONTH[s['high_month']]} to be your costliest month and set money aside before it." if strong else "Your months have no strong yearly pattern, so keep a steady monthly reserve instead of saving for one season.")

    def d_chart_eco_signal(self) -> str | None:
        s = self._eco_part("signal")
        return s and (f"Strength from 0 to 1: trend {s['trend_strength']}, season {s['season_strength']}. {MONTH[s['high_month']]} is usually highest and {MONTH[s['low_month']]} lowest. A month counts as a surprise beyond {self.fm(s['limit'])} from its "
                      f"expected value; a normal miss is {self.fm(s['typical_miss'])}.")

    def n_chart_eco_vitals(self) -> Note | None:
        v = self._eco_part("vitals")
        if not v or not v["signs"]:
            return None
        worse = [_low(s["name"]) for s in v["signs"] if s["better"] is False]
        better = [_low(s["name"]) for s in v["signs"] if s["better"]]
        return (("Better than a year ago: " + ", ".join(better) + "." if better else "No sign improved in a year.") + (" Worse: " + ", ".join(worse) + "." if worse else ""),
                "Pick one sign that is outside its range and change one standing payment for it this month." if any(not s["healthy"] for s in v["signs"]) else "All signs are in range. Raise your saving by one point.")

    def d_chart_eco_vitals(self) -> str | None:
        v = self._eco_part("vitals")
        show = lambda x, u: f"{x}%" if u == "%" else f"{x} months"  # noqa: E731
        return v and "; ".join(f"{s['name']} {show(s['now'], s['unit'])} (a year ago {show(s['year_ago'], s['unit'])})" for s in v["signs"]) + "."

    def n_chart_eco_clock(self) -> Note | None:
        c = self._eco_part("clock")
        if not c:
            return None
        advice = {
            "Building": "This is the time to clear card debt and build cash, because the room exists now.", "Stretching": "Freeze new monthly commitments until spending grows slower than income.",
            "Trimming": "Protect needs and insurance, and keep cutting wants first.", "Squeezed": "Pause wants and new investments for a quarter, and speak with lenders before a payment is missed.",
        }[c["phase"]]
        last = c["rows"][-1]
        saved = next((s["now"] for s in self._eco()["vitals"]["signs"] if s["key"] == "saved"), 0)
        if saved < 0 and c["phase"] in ("Building", "Trimming"):
            advice = f"The direction is right, but you still spend {-saved:.0f}% of your income more than you earn. Close that gap before you build anything new."
        return f"You are in the phase {c['phase']}: income {last['income']:+.0f}% and spending {last['spend']:+.0f}% in a year.", advice

    def d_chart_eco_clock(self) -> str | None:
        c = self._eco_part("clock")
        return c and "Last quarters: " + ", ".join(f"{r['ym']} {r['phase']}" for r in c["rows"][-5:]) + ". Loan EMIs and money put into savings are part of spending here."

    def n_chart_eco_prices(self) -> Note | None:
        p = self._eco_part("prices")
        if not p or p["latest_pct"] is None:
            return None
        ups = [x for x in self._loud(p["items"]) if x["effect"] > 0]
        return ((f"Your own prices changed by {p['latest_pct']:+}% in the last 12 months" + ("" if p["clear"] else ", which is within the usual scatter") + f", and by {p['average_pct']:+}% a year on average.") + (f" {ups[0]['payee']} added the most, about {self.fm(ups[0]['effect'])}." if ups else ""),
                f"Compare one alternative for {ups[0]['payee']} this month, or buy the same things less often." if ups else "No payee stands out, so there is nothing to renegotiate now.")

    def d_chart_eco_prices(self) -> str | None:
        p = self._eco_part("prices")
        return p and (f"The latest year compares {p['years'][-1]['items']} payees with steady amounts, paid at least three times in both years. They cover {p['coverage_pct']:.0f}% of spending, and the likely range is "
                      f"{p['latest_pct'] - p['error_pct']:.0f}% to {p['latest_pct'] + p['error_pct']:.0f}%. Money for people, trips, and worship is left out. A bigger basket still looks like a higher price, and rents or fees that stayed the same pull the result down, so compare it with the official rate too." if p["latest_pct"] is not None else None)

    def n_chart_eco_income(self) -> Note | None:
        i = self._eco_part("income")
        if not i or i["real_raise_pct"] is None:
            return None
        lost = i["real_raise_pct"] < 0
        return (f"Your income changed by {i['raise_pct']:+}% in a year. After your own price rise that is {i['real_raise_pct']:+}%.",
                "Take these two numbers to your next salary talk: the raise you got, and the raise that would have kept you level." if lost else "Move half of the real gain into savings before it becomes a habit.")

    def d_chart_eco_income(self) -> str | None:
        i = self._eco_part("income")
        years = ", ".join(f"{r['label'][:4]} {self.fm(r['real'])}" for r in i["rows"][-5:]) if i else ""
        return i and f"In today's money: {years}." + (f" That is {i['long_pct']:+}% a year since {i['rows'][0]['label']}." if i["long_pct"] is not None else "")

    def n_chart_eco_movers(self) -> Note | None:
        m = self._eco_part("movers")
        if not m or not m["rows"]:
            return None
        rows = self._loud(m["rows"])
        up, down = [r for r in rows if r["change"] > 0], [r for r in rows if r["change"] < 0]
        first = up[0] if up else down[0] if down else None  # The largest rise is what can still be changed.
        if not first:
            return None
        cause = "bigger payments" if abs(first["size"]) > abs(first["volume"]) else "more payments" if first["change"] > 0 else "fewer payments"
        if first["change"] < 0 and cause == "bigger payments":
            cause = "smaller payments"
        return (f"Spending {'rose' if m['total'] > 0 else 'fell'} by {self.fm(abs(m['total']))} in 12 months. {first['category']} {'rose' if first['change'] > 0 else 'fell'} most, by {self.fm(abs(first['change']))}, through {cause}.",
                "A single payment made most of it, so do not build it into your monthly budget." if first["one_payment"] else "Agree on a fixed monthly amount for it, so that help stays possible in every month." if first["change"] > 0 and self.e.profile.has_tag(first["category"], "family") else "Set a limit per payment for it." if cause == "bigger payments" else "Set a limit on how often you pay for it." if first["change"] > 0 else "Keep what worked here and move the difference to savings.")

    def d_chart_eco_movers(self) -> str | None:
        m = self._eco_part("movers")
        return m and "; ".join(f"{r['category']} {self.fm(r['change'])} ({r['n_before']} to {r['n_now']} payments)" for r in self._loud(m["rows"])[:4]) + f". Together, with everything else: more or fewer payments {self.fm(m['volume'])}, bigger or smaller payments {self.fm(m['size'])}."

    def n_chart_eco_elasticity(self) -> Note | None:
        x = self._eco_part("elasticity")
        if not x:
            return None
        lux = [r["category"] for r in x["rows"] if r["kind"] == "Luxury"]
        need = [r["category"] for r in x["rows"] if r["kind"] == "Need"]
        up = [r["category"] for r in x["rows"] if r["kind"] == "Rises with income"]
        if not x["clear"]:
            return "No category follows your income in a clear way.", "Your spending runs on habits and events, so plan by category and not by a share of income."
        text = [f"{name}: {', '.join(v[:3])}." for name, v in (("Grows faster than income", lux), ("Grows slower than income", need), ("Rises with income", up)) if v]
        return " ".join(text) or "Some categories shrink when income grows.", (f"After the next raise, fix the amount for {(lux or up)[0]} first." if lux or up else "Your needs are steady, so a raise can go to savings in full.")

    def d_chart_eco_elasticity(self) -> str | None:
        x = self._eco_part("elasticity")
        return x and f"{x['clear']} of {len(x['rows'])} categories have a clear link. " + "; ".join(f"{r['category']} {r['e']} ({r['lo']} to {r['hi']})" for r in x["rows"] if r["kind"] != "No clear link")[:420] + ("." if x["clear"] else "The ranges of all of them include zero.")

    def n_chart_eco_response(self) -> Note | None:
        r = self._eco_part("response")
        if not r:
            return None
        a, saved = r["after_3"], r["invested"][3] if len(r["invested"]) > 3 else None
        if r["clear"] and a["share"] > 0:
            return f"Of every extra 100 of income, about {a['share']:.0f} is spent within three months." + (f" About {saved['share']:.0f} goes to savings." if saved and saved["lo"] > 0 else ""), "On the day a bonus arrives, move half of it away before you see it in your account."
        return "Your records show no clear link between a good income month and what you spend after it.", "Give extra income a fixed place on the day it arrives, such as card debt or the cash reserve, so that you can see where it went."

    def d_chart_eco_response(self) -> str | None:
        r = self._eco_part("response")
        return r and f"Measured on {r['months']} months against the usual income of the 12 months before. After three months the likely range is {r['after_3']['lo']:.0f} to {r['after_3']['hi']:.0f} out of 100."

    def n_chart_eco_memory(self) -> Note | None:
        m = self._eco_part("memory")
        if not m or not m["lags"]:
            return None
        first, yearly = m["lags"][0], next((x for x in m["lags"] if x["lag"] == 12), None)
        if yearly and yearly["clear"] and yearly["r"] > 0:
            return "The same month of last year is a good guide to this year.", "Open last year's same month before you plan the next one."
        if first["clear"]:
            return ("A costly month tends to be followed by another one." if first["r"] > 0 else "A costly month tends to be followed by a cheaper one."), ("After a costly month, plan the next one in its first week." if first["r"] > 0 else "Do not panic after a costly month; keep your usual plan.")
        return "One month says little about the next.", "Plan with the average of a year, not with last month."

    def d_chart_eco_memory(self) -> str | None:
        m = self._eco_part("memory")
        return m and (f"Clear links after {', '.join(map(str, m['clear']))} month(s)." if m["clear"] else "No distance shows a clear link.") + " The grey band shows what the same months give in random order, so only bars outside it count."

    def n_chart_eco_ridges(self) -> Note | None:
        r = self._eco_part("ridges")
        if not r:
            return None
        a, b = r["rows"][0], r["rows"][-1]
        return f"Your middle payment was {self.fm(a['median'])} in {a['year']} and is {self.fm(b['median'])} in {b['year']}.", "Small payments are easy to repeat. Look at the ones below the middle once a month, all together." if b["median"] < 2 * a["median"] else "Your everyday payments have grown. Check which ones you would still choose today."

    def d_chart_eco_ridges(self) -> str | None:
        r = self._eco_part("ridges")
        return r and "; ".join(f"{x['year']}: {x['n']:,} payments, 5% of them above {self.fm(x['big'])}" for x in r["rows"][-4:]) + "."

    def n_chart_eco_stress(self) -> Note | None:
        s = self._eco_part("stress")
        if not s or not s["events"]:
            return None
        top = s["events"][0]
        return (f"The cash in your accounts covers {s['covered']} of {len(s['events'])} events in full. The hardest is \"{top['name']}\" at {self.fm(top['cost'])}.",
                f"Build cash for the cheapest uncovered event first: {self.fm(min(e['cost'] for e in s['events'] if e['covered_pct'] < 100))}." if s["covered"] < len(s["events"]) else "You can absorb each of these alone. Keep this cash apart from daily money.")

    def d_chart_eco_stress(self) -> str | None:
        s = self._eco_part("stress")
        return s and f"Cash and bank balances {self.fm(s['cash'])}, card debt {self.fm(s['card'])}. " + "; ".join(f"{e['name']} {self.fm(e['cost'])}" for e in s["events"]) + (f". Spending a fifth less on luxuries would free {self.fm(s['luxury_cut'])} in a year." if s["luxury_cut"] > 0 else ".")

    def n_table_eco_stats(self) -> Note | None:
        d = self._eco()
        if not d or not d["table"]:
            return None
        rows = [r for r in self._loud(d["table"]) if r["steady"] and not r["emi"]]
        up, down = [r["category"] for r in rows if r["trend_pct"] > 0], [r["category"] for r in rows if r["trend_pct"] < 0]
        return ((f"Steady growth in {', '.join(up[:3])}." if up else "No category grows steadily.") + (f" Steady decline in {', '.join(down[:3])}." if down else ""),
                f"Give {up[0]} a yearly limit; a steady rise does not stop by itself." if up else "Watch the categories with the widest swings instead.")

    def d_table_eco_stats(self) -> str | None:
        d = self._eco()
        return d and f"{len(d['table'])} categories with at least eight active months in five years. A trend is steady when chance alone would produce it in fewer than 5 of 100 cases."
