"""Predictive analytics: month-end landing, upcoming bills, unusual payments, spending eras, loan recovery, month risk.

Each model reports how well it did on past data. When a model has no real skill, it says so. Pure standard library.
"""

from __future__ import annotations

import calendar
import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from app import analytics
from app.people import plan_of
from app.analytics import BudgetEngine, Transaction
from app.loans import loan_status, split_emis
from app.forecasting import cap_spikes, monthly_components, quantile, solve
from app.profile import FinanceProfile, matches_any
from app.recurring import ONE_TIME, build_one_time


def _operating(engine: BudgetEngine) -> list[Transaction]:
    return engine._filter_txns(exclude_transfers=True, exclude_loans=True)


# ---------- 1. Where will this month land? ----------
def build_month_landing(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("landing", lambda: _month_landing(engine))


def _month_landing(engine: BudgetEngine) -> dict[str, Any]:
    """Add what past months still had to come after the same day to what is already booked this month."""
    partial = engine.partial_month()
    months = engine.complete_months()
    if not partial or len(months) < 9:
        return {"available": False, "reason": "There is no month in progress, or too little history."}
    spend: dict[str, list[float]] = defaultdict(lambda: [0.0] * 32)
    income: dict[str, list[float]] = defaultdict(lambda: [0.0] * 32)
    for t in _operating(engine):
        spend[t.ym][t.date.day] += t.spend
        income[t.ym][t.date.day] += t.earned
    today = analytics._today()
    last_day = calendar.monthrange(int(partial[:4]), int(partial[5:]))[1]
    day = today.day if today.strftime("%Y-%m") == partial else engine.transactions[-1].date.day

    def remaining(ym: str, series: dict[str, list[float]]) -> float:
        return max(0.0, sum(series[ym][day + 1:]))

    def project(target: str, history: list[str], series: dict[str, list[float]]) -> tuple[float, float, float, float]:
        rest = [remaining(m, series) for m in history[-12:]]
        booked = sum(series[target][: day + 1])
        return booked, booked + quantile(rest, 0.1), booked + statistics.median(rest), booked + quantile(rest, 0.9)

    errors, naive_errors, inside = [], [], 0
    tests = months[-12:]
    for m in tests:
        history = months[: months.index(m)]
        if len(history) < 6:
            continue
        actual = sum(spend[m])
        _, lo, mid, hi = project(m, history, spend)
        errors.append(abs(actual - mid))
        naive_errors.append(abs(actual - statistics.median(sum(spend[h]) for h in history[-12:])))
        inside += lo <= actual <= hi
    s_booked, s_lo, s_mid, s_hi = project(partial, months, spend)
    i_booked, i_lo, i_mid, i_hi = project(partial, months, income)

    recent = months[-12:]
    curve, run = [], 0.0
    for d in range(1, last_day + 1):
        run += spend[partial][d]
        typical = statistics.median(sum(spend[m][: d + 1]) for m in recent)
        point: dict[str, Any] = {"day": d, "typical": round(typical, 2), "actual": round(run, 2) if d <= day else None}
        if d >= day:
            extra = [sum(spend[m][day + 1: d + 1]) for m in recent]
            point.update(mid=round(s_booked + statistics.median(extra), 2), low=round(s_booked + quantile(extra, 0.1), 2), high=round(s_booked + quantile(extra, 0.9), 2))
        curve.append(point)
    mae, naive = (statistics.fmean(errors), statistics.fmean(naive_errors)) if errors else (0.0, 0.0)
    return {
        "available": True, "month": partial, "day": day, "days_in_month": last_day,
        "spend": {"booked": round(s_booked, 2), "low": round(s_lo, 2), "mid": round(s_mid, 2), "high": round(s_hi, 2)},
        "income": {"booked": round(i_booked, 2), "low": round(i_lo, 2), "mid": round(i_mid, 2), "high": round(i_hi, 2)},
        "gap_mid": round(i_mid - s_mid, 2), "typical_spend": round(statistics.median(sum(spend[m]) for m in recent), 2), "curve": curve,
        "accuracy": {"mae": round(mae, 2), "naive_mae": round(naive, 2), "skill_pct": round((1 - mae / naive) * 100, 1) if naive else 0.0,
                     "in_range": inside, "tested": len(errors)},
    }


# ---------- 2. Upcoming bills ----------
def bill_key(category: str, description: str, payee: str) -> str:
    return f"bill|{category}|{description}|{payee}"


def _find_bills(txns: list[Transaction], as_of: date, profile: FinanceProfile) -> list[dict[str, Any]]:
    """Detect monthly, quarterly, and yearly payments using only rows dated on or before as_of.

    Two payments a year apart may be chance, so a yearly bill needs three, or a word such as "insurance" or "fee".
    """
    groups: dict[tuple[str, str, str], list[Transaction]] = defaultdict(list)
    for t in txns:
        if t.amount < 0 and t.date.date() <= as_of and not t.once:
            groups[(t.category, t.description, t.payee)].append(t)
    bills = []
    for (cat, desc, payee), rows in groups.items():
        if len(rows) < 2 or (as_of - rows[-1].date.date()).days > 400 or profile.payment_marks.get(bill_key(cat, desc, payee)) == "no":
            continue
        yearly = 2 if matches_any(f"{cat} {desc} {payee}", profile.rule("yearly_words")) else int(profile.rule("one_time_years"))
        days = sorted({t.date.date() for t in rows})
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        for label, cycle, tol, need in (("Monthly", 30.4, 6, 4), ("Quarterly", 91.3, 12, 3), ("Yearly", 365.25, 25, yearly)):
            recent = gaps[-(need + 1):]
            if len(gaps) < need - 1 or len(rows) > 1.5 * len(days):
                continue
            fits = sum(abs(g - cycle) <= tol for g in recent)
            if fits < max(1, math.ceil(0.75 * len(recent))):
                continue
            amounts = [-t.amount for t in rows[-(need + 1):]]
            typical = statistics.median(amounts[-3:])
            spread = (max(amounts) - min(amounts)) / typical if typical else 1.0
            if spread > (0.35 if label == "Monthly" else 0.6):
                continue
            last = days[-1]
            if label == "Monthly":
                dom = round(statistics.median(d.day for d in days[-6:]))
                y, m = (last.year + last.month // 12, last.month % 12 + 1)
                due = date(y, m, min(dom, calendar.monthrange(y, m)[1]))
            else:
                due = last + timedelta(days=round(cycle))
            if (as_of - due).days > tol + 10:
                continue  # Stopped: the next payment is well overdue.
            bills.append({
                "category": cat, "description": desc, "payee": payee, "cycle": label, "due": due, "amount": round(typical, 2),
                "seen": len(days), "last": last, "steady": spread <= 0.05,
            })
            break
    return bills


def _due_dates(bill: dict[str, Any], start: date, end: date) -> list[date]:
    out, due = [], bill["due"]
    while due <= end:
        if due >= start:
            out.append(due)
        if bill["cycle"] == "Monthly":
            y, m = due.year + due.month // 12, due.month % 12 + 1
            due = date(y, m, min(bill["due"].day, calendar.monthrange(y, m)[1]))
        else:
            due += timedelta(days=91 if bill["cycle"] == "Quarterly" else 365)
    return out


def build_bill_calendar(engine: BudgetEngine, days_ahead: int = 45) -> dict[str, Any]:
    return engine.memo(("bills", days_ahead), lambda: _bill_calendar(engine, days_ahead))


def _bill_calendar(engine: BudgetEngine, days_ahead: int) -> dict[str, Any]:
    txns = _operating(engine)
    if not txns:
        return {"available": False, "upcoming": [], "commitments": []}
    as_of = min(analytics._today(), txns[-1].date.date() + timedelta(days=31))
    bills = _find_bills(txns, as_of, engine.profile)
    upcoming = []
    for b in bills:
        overdue = b["due"] < as_of
        for due in ([as_of] if overdue else []) + _due_dates(b, as_of, as_of + timedelta(days=days_ahead)):
            upcoming.append({
                "due": due.isoformat(), "category": b["category"], "description": b["description"], "payee": b["payee"], "cycle": b["cycle"],
                "amount": b["amount"], "confidence": "High" if b["steady"] and b["seen"] >= 6 else "Medium",
                "status": "Expected now" if overdue and due == as_of else "Upcoming",
            })
    upcoming.sort(key=lambda r: (r["due"], -r["amount"]))

    # Replay the detector at each of the last 6 month starts, using only what was known then.
    hits = predicted = 0
    amount_err = []
    months = engine.complete_months()[-6:]
    for ym in months:
        y, m = map(int, ym.split("-"))
        start = date(y, m, 1)
        end = date(y, m, calendar.monthrange(y, m)[1])
        actual: dict[tuple[str, str, str], float] = defaultdict(float)
        for t in txns:
            if t.ym == ym and t.amount < 0:
                actual[(t.category, t.description, t.payee)] -= t.amount
        for b in _find_bills(txns, start - timedelta(days=1), engine.profile):
            if _due_dates(b, start, end):
                predicted += 1
                got = actual.get((b["category"], b["description"], b["payee"]))
                if got:
                    hits += 1
                    amount_err.append(abs(got - b["amount"]) / b["amount"] * 100)
    monthly = {"Monthly": 1.0, "Quarterly": 1 / 3, "Yearly": 1 / 12}
    commitments = sorted(({
        "description": b["description"], "category": b["category"], "payee": b["payee"], "cycle": b["cycle"], "amount": b["amount"],
        "per_month": round(b["amount"] * monthly[b["cycle"]], 2), "seen": b["seen"], "id": bill_key(b["category"], b["description"], b["payee"]),
    } for b in bills), key=lambda r: -r["per_month"])
    return {
        "available": True, "as_of": as_of.isoformat(), "days_ahead": days_ahead, "upcoming": upcoming,
        "upcoming_total": round(sum(r["amount"] for r in upcoming), 2), "commitments": commitments,
        "committed_per_month": round(sum(r["per_month"] for r in commitments), 2),
        "accuracy": {"predicted": predicted, "hits": hits, "hit_rate_pct": round(hits / predicted * 100, 1) if predicted else None,
                     "median_amount_error_pct": round(statistics.median(amount_err), 1) if amount_err else None},
    }


# ---------- 3. Unusual payments (isolation forest) ----------
class IsolationForest:
    """Unusual points are isolated by few random splits. Score is in (0, 1); higher means more unusual."""

    def __init__(self, rows: list[list[float]], trees: int = 80, sample: int = 256, seed: int = 11) -> None:
        self.rng = random.Random(seed)
        self.size = min(sample, len(rows))
        limit = math.ceil(math.log2(max(self.size, 2)))
        self.trees = [self._grow(self.rng.sample(rows, self.size), 0, limit) for _ in range(trees)]

    @staticmethod
    def _expected(n: int) -> float:
        return 2 * (math.log(n - 1) + 0.5772156649) - 2 * (n - 1) / n if n > 2 else float(n == 2)

    def _grow(self, rows: list[list[float]], depth: int, limit: int) -> tuple:
        if depth >= limit or len(rows) <= 1:
            return (depth + self._expected(len(rows)),)
        for _ in range(4):
            f = self.rng.randrange(len(rows[0]))
            lo, hi = min(r[f] for r in rows), max(r[f] for r in rows)
            if hi > lo:
                cut = self.rng.uniform(lo, hi)
                return (f, cut, self._grow([r for r in rows if r[f] < cut], depth + 1, limit), self._grow([r for r in rows if r[f] >= cut], depth + 1, limit))
        return (depth + self._expected(len(rows)),)

    def score(self, row: list[float]) -> float:
        total = 0.0
        for node in self.trees:
            while len(node) == 4:
                node = node[2] if row[node[0]] < node[1] else node[3]
            total += node[0]
        return 2 ** (-total / len(self.trees) / (self._expected(self.size) or 1.0))


def build_unusual_payments(engine: BudgetEngine, limit: int = 15) -> dict[str, Any]:
    return engine.memo(("unusual", limit), lambda: _unusual_payments(engine, limit))


def _unusual_payments(engine: BudgetEngine, limit: int) -> dict[str, Any]:
    txns = [t for t in _operating(engine) if t.own_paid > 0]
    if len(txns) < 100:
        return {"available": False, "items": []}
    fm = engine.profile.format_money
    cutoff = txns[-1].date - timedelta(days=365)
    by_cat: dict[str, list[float]] = defaultdict(list)
    last_seen: dict[str, Any] = {}
    rows, recent = [], []
    for t in txns:
        past = by_cat[t.category][-200:]
        amt = t.own_paid
        typical = statistics.median(past) if len(past) >= 5 else None
        gap = (t.date - last_seen[t.counterparty]).days if t.counterparty in last_seen else 730
        if t.date >= cutoff:
            ratio = math.log(amt / typical) if typical else 0.0
            rows.append([math.log1p(amt), ratio, math.log1p(min(gap, 730)), 1 / math.sqrt(len(past) + 1)])
            recent.append((t, typical, gap, len(past)))
        by_cat[t.category].append(amt)
        last_seen[t.counterparty] = t.date
    forest = IsolationForest(rows)
    floor = engine.profile.scaled(2000)
    scored = sorted(((forest.score(r), r, info) for r, info in zip(rows, recent) if -info[0].amount >= floor), key=lambda x: -x[0])
    items = []
    for score, _, (t, typical, gap, seen) in scored[:limit]:
        amt = t.own_paid
        why = []
        if typical and amt >= 3 * typical:
            why.append(f"{amt / typical:.0f}× your usual {t.category} payment ({fm(typical)})")
        if seen < 5:
            why.append(f"you rarely use the category {t.category}")
        if gap >= 730:
            why.append("first payment to this payee in 2+ years")
        elif gap > 180:
            why.append(f"first payment to this payee in {gap // 30} months")
        items.append({"date": t.date_str, "category": t.category, "description": t.description, "payee": t.payee, "account": t.account,
                      "amount": round(amt, 2), "score": round(score * 100), "why": "; ".join(why) or "unusual mix of amount and timing"})
    return {"available": True, "items": items, "screened": len(rows), "total": round(sum(i["amount"] for i in items), 2)}


# ---------- 4. Spending eras (optimal change-point detection) ----------
def segment(values: list[float], min_len: int, penalty: float) -> list[int]:
    """Exact optimal partitioning with squared-error cost. Returns the segment start indexes."""
    n = len(values)
    c1, c2 = [0.0], [0.0]
    for v in values:
        c1.append(c1[-1] + v)
        c2.append(c2[-1] + v * v)

    def cost(a: int, b: int) -> float:
        return c2[b] - c2[a] - (c1[b] - c1[a]) ** 2 / (b - a)

    best = [-penalty] + [math.inf] * n
    prev = [0] * (n + 1)
    for b in range(min_len, n + 1):
        for a in range(0, b - min_len + 1):
            if best[a] < math.inf:
                c = best[a] + cost(a, b) + penalty
                if c < best[b]:
                    best[b], prev[b] = c, a
    starts, b = [], n
    while b > 0:
        starts.append(prev[b])
        b = prev[b]
    return starts[::-1]


def build_spending_eras(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("eras", lambda: _spending_eras(engine))


def _spending_eras(engine: BudgetEngine) -> dict[str, Any]:
    yms, data = monthly_components(engine, None, True, True)
    if len(yms) < 18:
        return {"available": False, "eras": [], "series": []}
    living = [e - s for e, s in zip(data["expense"], data["Savings moves"])]
    logs = [math.log1p(max(0.0, v)) for v in cap_spikes(living, 6)]
    diffs = [b - a for a, b in zip(logs, logs[1:])]
    noise = (statistics.median(abs(d) for d in diffs) * 1.4826 / math.sqrt(2)) or 0.1
    starts = segment(logs, 6, 4 * noise**2 * math.log(len(logs)))
    eras = []
    for a, b in zip(starts, [*starts[1:], len(yms)]):
        level = statistics.median(living[a:b])
        inc = statistics.median(data["income"][a:b])
        eras.append({"start": yms[a], "end": yms[b - 1], "months": b - a, "typical_spend": round(level, 2), "typical_income": round(inc, 2),
                     "change_pct": round((level / eras[-1]["typical_spend"] - 1) * 100, 1) if eras and eras[-1]["typical_spend"] else None})
    return {"available": True, "eras": eras, "series": [{"ym": m, "value": round(v, 2), "income": round(i, 2)} for m, v, i in zip(yms, living, data["income"])]}


# ---------- 5. Will lent money come back? (FIFO matching + survival curve) ----------
LoanRecords = dict[str, list[tuple[int, float, bool]]]


def _loan_lots(txns: list[Transaction], as_of: date) -> tuple[LoanRecords, dict[str, list[tuple[date, float]]]]:
    """Match returns to the oldest loan first. Returns (days, amount, returned?) records and open lots, per person."""
    open_lots: dict[str, list[tuple[date, float]]] = defaultdict(list)
    credit: dict[str, float] = defaultdict(float)
    records: LoanRecords = defaultdict(list)
    for t in txns:
        d = t.date.date()
        if t.kind != "loan" or d > as_of:
            continue
        who = t.counterparty
        amt = abs(t.amount)
        if t.amount < 0:
            used = min(credit[who], amt)  # They had paid ahead, or you owed them.
            credit[who] -= used
            if amt - used > 0.5:
                open_lots[who].append((d, amt - used))
            continue
        while amt > 0.5 and open_lots[who]:
            start, left = open_lots[who][0]
            paid = min(left, amt)
            records[who].append(((d - start).days, paid, True))
            amt -= paid
            if left - paid > 0.5:
                open_lots[who][0] = (start, left - paid)
            else:
                open_lots[who].pop(0)
        credit[who] += max(0.0, amt)
    for who, lots in open_lots.items():
        records[who] += [((as_of - start).days, left, False) for start, left in lots]
    return records, open_lots


def _survival(records: list[tuple[int, float, bool]]) -> list[tuple[int, float]]:
    """Money-weighted Kaplan-Meier curve: share of lent money still not returned after each day."""
    records = sorted(records)
    at_risk = sum(a for _, a, _ in records)
    curve, s, i = [(0, 1.0)], 1.0, 0
    while i < len(records) and at_risk > 1e-9:
        day, returned, gone = records[i][0], 0.0, 0.0
        while i < len(records) and records[i][0] == day:
            gone += records[i][1]
            returned += records[i][1] if records[i][2] else 0.0
            i += 1
        s *= max(0.0, 1 - returned / at_risk)
        at_risk -= gone
        curve.append((day, s))
    return curve


def _still_out(curve: list[tuple[int, float]], day: int) -> float:
    s = 1.0
    for d, v in curve:
        if d > day:
            break
        s = v
    return s


def _return_chance(curve: list[tuple[int, float]], age: int, within: int) -> float:
    now = _still_out(curve, age)
    return max(0.0, 1 - _still_out(curve, age + within) / now) if now > 1e-6 else 0.0


def _recovery_model(records: LoanRecords) -> tuple[list[tuple[int, float]], Callable[[str, int, int], float]]:
    """Blend each person's own repayment curve with everyone's; people with more history rely on their own."""
    pooled = _survival([r for rows in records.values() for r in rows])
    own = {who: _survival(rows) for who, rows in records.items() if len(rows) >= 5}

    def chance(who: str, age: int, within: int) -> float:
        general = _return_chance(pooled, age, within)
        if who not in own:
            return general
        weight = len(records[who]) / (len(records[who]) + 8)
        return weight * _return_chance(own[who], age, within) + (1 - weight) * general

    return pooled, chance


def build_lending_outlook(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("lending", lambda: _lending_outlook(engine))


def _lending_outlook(engine: BudgetEngine) -> dict[str, Any]:
    txns = [t for t in engine.transactions if t.kind == "loan"]
    if len(txns) < 20:
        return {"available": False, "people": [], "curve": []}
    as_of = engine.transactions[-1].date.date()
    records, open_lots = _loan_lots(txns, as_of)
    curve, chance = _recovery_model(records)

    # Replay one year ago: what the model promised then vs. what actually came back.
    then = as_of - timedelta(days=365)
    past_records, past_lots = _loan_lots(txns, then)
    check, calibration = None, 1.0
    if past_lots and sum(map(len, past_records.values())) >= 20:
        _, past_chance = _recovery_model(past_records)
        base = sum(a for lots in past_lots.values() for _, a in lots)
        promised = sum(a * past_chance(who, (then - d).days, 365) for who, lots in past_lots.items() for d, a in lots)
        still = sum(a for lots in open_lots.values() for d, a in lots if d <= then)
        if base > 0 and promised > 0:
            came_back = max(0.0, base - still)
            # Old balances have returned slower than the curve suggests; scale down, never up.
            calibration = min(1.0, came_back / promised)
            check = {"outstanding_then": round(base, 2), "predicted_return_pct": round(promised / base * 100, 1), "actual_return_pct": round(came_back / base * 100, 1),
                     "calibration": round(calibration, 2)}

    people = []
    floor = engine.profile.scaled(1000)
    for who, lots in open_lots.items():
        total = sum(a for _, a in lots)
        if total < floor:
            continue
        ages = [(as_of - d).days for d, _ in lots]
        exp = {w: calibration * sum(a * chance(who, age, w) for (_, a), age in zip(lots, ages)) for w in (90, 365)}
        people.append({"person": who, "outstanding": round(total, 2), "oldest_days": max(ages), "newest_days": min(ages),
                       "chance_90d_pct": round(exp[90] / total * 100, 1), "chance_365d_pct": round(exp[365] / total * 100, 1), "expected_12m": round(exp[365], 2), "plan": plan_of(engine, who)})
    people.sort(key=lambda r: -r["outstanding"])
    r12 = as_of - timedelta(days=365)
    lent_12m = -sum(t.amount for t in txns if t.amount < 0 and t.date.date() > r12)
    back_12m = sum(t.amount for t in txns if t.amount > 0 and t.date.date() > r12)
    grid = [0, 7, 15, 30, 60, 90, 120, 180, 270, 365, 545, 730]
    return {
        "available": True, "people": people[:15], "outstanding": round(sum(p["outstanding"] for p in people), 2),
        "expected_12m": round(sum(p["expected_12m"] for p in people), 2), "lent_12m": round(lent_12m, 2), "returned_12m": round(back_12m, 2),
        "curve": [{"day": d, "returned_pct": round((1 - _still_out(curve, d)) * 100, 1)} for d in grid], "check": check,
    }


# ---------- 6. Is a high-spend month coming? (logistic regression) ----------
def _logit_fit(rows: list[list[float]], y: list[int], lam: float = 2.0) -> list[float]:
    k = len(rows[0])
    w = [0.0] * k
    for _ in range(8):
        hess = [[lam if i == j and i else 1e-6 if i == j else 0.0 for j in range(k)] for i in range(k)]
        grad = [-lam * w[i] if i else 0.0 for i in range(k)]
        for r, t in zip(rows, y):
            p = 1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, r))))))
            q = p * (1 - p)
            for i in range(k):
                grad[i] += (t - p) * r[i]
                for j in range(k):
                    hess[i][j] += q * r[i] * r[j]
        step = solve(hess, grad)
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-6:
            break
    return w


def _auc(scores: list[float], y: list[int]) -> float:
    pos = [s for s, t in zip(scores, y) if t]
    neg = [s for s, t in zip(scores, y) if not t]
    if not pos or not neg:
        return 0.5
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def build_month_risk(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("month_risk", lambda: _month_risk(engine))


def _month_risk(engine: BudgetEngine) -> dict[str, Any]:
    """Chance that next month's living cost is 20%+ above the usual level, tested walk-forward."""
    yms, data = monthly_components(engine, None, True, True)
    if len(yms) < 60:
        return {"available": False}
    living = [e - s for e, s in zip(data["expense"], data["Savings moves"])]
    n = len(living)

    def features(i: int) -> list[float]:
        base = statistics.median(living[i - 12:i]) or 1.0
        month = (int(yms[0][5:]) - 1 + i) % 12
        a = 2 * math.pi * month / 12
        clip = lambda v: max(-1.5, min(1.5, v - 1))  # noqa: E731
        return [1.0, clip(living[i - 1] / base), clip(statistics.fmean(living[i - 3:i]) / base), clip(living[i - 12] / base), math.sin(a), math.cos(a)]

    idx = list(range(12, n))
    xs = {i: features(i) for i in [*idx, n]}
    ys = {i: int(living[i] > 1.2 * (statistics.median(living[i - 12:i]) or 1.0)) for i in idx}
    preds, truth, base_preds, w = [], [], [], None
    for step, i in enumerate(range(48, n)):
        past = [j for j in idx if j < i]
        if w is None or step % 3 == 0:
            w = _logit_fit([xs[j] for j in past], [ys[j] for j in past])
        preds.append(1 / (1 + math.exp(-sum(a * b for a, b in zip(w, xs[i])))))
        base_preds.append(statistics.fmean(ys[j] for j in past))
        truth.append(ys[i])
    brier = statistics.fmean((p - t) ** 2 for p, t in zip(preds, truth))
    base_brier = statistics.fmean((p - t) ** 2 for p, t in zip(base_preds, truth))
    auc = _auc(preds, truth)
    skill = (1 - brier / base_brier) * 100 if base_brier else 0.0
    useful = auc >= 0.6 and skill > 0
    w = _logit_fit([xs[j] for j in idx], [ys[j] for j in idx])
    model_p = 1 / (1 + math.exp(-sum(a * b for a, b in zip(w, xs[n]))))
    base_rate = statistics.fmean(ys[i] for i in idx[-36:])
    by_month: dict[int, list[int]] = defaultdict(list)
    for i in idx:
        by_month[(int(yms[0][5:]) - 1 + i) % 12 + 1].append(ys[i])
    return {
        "available": True, "month": f"{int(yms[-1][:4]) + int(yms[-1][5:]) // 12:04d}-{int(yms[-1][5:]) % 12 + 1:02d}",
        "probability_pct": round((model_p if useful else base_rate) * 100, 1), "source": "model" if useful else "history",
        "base_rate_pct": round(base_rate * 100, 1), "auc": round(auc, 2), "brier_skill_pct": round(skill, 1), "useful": useful, "tested_months": len(truth),
        "threshold": round(1.2 * statistics.median(living[-12:]), 2),
        "by_calendar_month": [{"month": m, "label": calendar.month_abbr[m], "rate_pct": round(statistics.fmean(by_month[m]) * 100, 1), "years": len(by_month[m])} for m in range(1, 13) if by_month[m]],
    }


# ---------- 7. Active EMIs ----------
def _emi_months(principal: float, emi: float, yearly_rate: float) -> float | None:
    r = yearly_rate / 12
    if emi <= principal * r:
        return None
    return -math.log(1 - principal * r / emi) / math.log(1 + r)


def build_emi_outlook(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("emis", lambda: _emi_outlook(engine))


def _emi_outlook(engine: BudgetEngine) -> dict[str, Any]:
    """Active and recently finished EMIs. The terms the user entered decide; without them an end is estimated if the loan amount is on record."""
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in engine.transactions:
        if engine.profile.is_financing(t.category):
            groups[engine.loan_names[t.description]].append(t)
    if not groups:
        return {"available": False, "active": [], "finished": []}
    as_of = engine.transactions[-1].date.date()
    active, finished = [], []
    for name, rows in groups.items():
        pays = [t for t in rows if t.amount < 0]
        if len(pays) < 3:
            continue
        emi = statistics.median(-t.amount for t in pays[-3:])
        idle = (as_of - pays[-1].date.date()).days
        base = {"loan": name, "emi": round(emi, 2), "payments": len(pays), "first": pays[0].date_str, "last": pays[-1].date_str, "paid": round(-sum(t.amount for t in pays), 2)}
        if idle > 45:
            if idle <= 400:
                finished.append(base)
            continue
        borrowed = [t for t in rows if t.amount > 0]
        ends: list[date] = []
        basis = "The amount borrowed is not in your records. Enter the tenure to see the end."
        if borrowed:
            principal = sum(t.amount for t in borrowed)
            since = borrowed[0].date
            made = sum(t.date >= since for t in pays)
            amounts = [-t.amount for t in pays[-6:]]
            growth = [b / a - 1 for a, b in zip(amounts, amounts[1:]) if a > 0]
            if len(growth) >= 3 and min(growth) > 0.003 and max(growth) - min(growth) < 0.003:
                # Payments growing at a constant small rate are the principal part of an EMI.
                g = statistics.fmean(growth)
                left = principal - sum(-t.amount for t in pays if t.date >= since)
                months, pay = 0, amounts[-1]
                while left > 0 and months < 360:
                    pay *= 1 + g
                    left -= pay
                    months += 1
                ends = [_add_months(as_of, months)] * 2
                basis = "Your entries record only the principal part, so the balance is known."
            else:
                terms = [_emi_months(principal, emi, r) for r in (0.09, 0.15)]
                if all(terms):
                    ends = [_add_months(as_of, max(0, round(x - made))) for x in terms if x]
                    basis = "Estimated from the amount borrowed, assuming 9–15% interest."
        paid = sorted({t.ym for t in pays if -t.amount >= 0.25 * emi})  # Fees and part payments are not EMIs.
        whole = sum(t.amount for t in borrowed) if borrowed and "principal part" not in basis else None
        guess = (min(ends).strftime("%Y-%m"), max(ends).strftime("%Y-%m")) if ends else None
        status = loan_status(emi, paid, engine.profile.loan_terms.get(name, {}), guess, whole, engine.profile.rule("loan_rate_pct"))
        only_principal = "principal part" in basis and not engine.profile.loan_terms.get(name)
        split = {"repaid": base["paid"], "interest_paid": 0.0, "next_repaid": base["emi"]} if only_principal else {"repaid": None, "interest_paid": None, "next_repaid": None} if status["left"] is None else split_emis(emi, len(paid), base["paid"], status["left"], status["rate"])
        received = sum(t.amount for t in borrowed)
        active.append({**base, **status, **split, "basis": status["basis"] or basis, "asset": engine.loan_links[name]["asset"], "received": round(received, 2), "received_on": borrowed[0].date_str if borrowed else None})
    active.sort(key=lambda r: -r["emi"])
    finished.sort(key=lambda r: r["last"], reverse=True)
    months = engine.complete_months()[-3:]
    income = sum(t.earned for t in _operating(engine) if t.ym in months) / max(1, len(months))
    total = sum(r["emi"] for r in active)
    return {"available": True, "active": active, "finished": finished, "emi_per_month": round(total, 2),
            "as_of": as_of.strftime("%Y-%m"), "share_of_income_pct": round(total / income * 100, 1) if income else None, "freed_per_month": round(sum(r["emi"] for r in finished), 2)}


def _add_months(d: date, n: int) -> date:
    y, m = d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1
    return date(y, m, 1)


# ---------- 8. Irregular but expected costs ----------
def build_sinking_fund(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("sinking", lambda: _sinking_fund(engine))


def _sinking_fund(engine: BudgetEngine) -> dict[str, Any]:
    """Costs that come back in lumps, and a pot for one-time purchases. Saving a little monthly removes the shock."""
    months = engine.complete_months()[-24:]
    recent = set(months)
    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    for t in _operating(engine):
        if t.ym in recent and t.pillar != "Savings" and not engine.profile.is_financing(t.category) and not t.once:
            by_cat[t.category][t.ym] += t.spend
    items = []
    pot = build_one_time(engine)
    if pot["usual_year"] > 0 and pot["events"]:
        top = max(pot["events"], key=lambda e: e["amount"])
        items.append({"category": ONE_TIME, "per_month": round(pot["usual_year"] / 12, 2), "yearly": pot["usual_year"], "peak_month": top["date"][:7], "peak_amount": top["amount"], "example": f"{top['category']}: {top['what']}"})
    for cat, c in by_cat.items():
        vals = [v for v in c.values() if v > 0]
        total = sum(vals)
        if not vals or total < engine.profile.scaled(20000):
            continue
        top2 = sum(sorted(vals, reverse=True)[: max(1, len(months) // 12)])
        if top2 / total >= 0.5:
            peak = max(c, key=lambda m: c[m])
            items.append({"category": cat, "per_month": round(total / len(months), 2), "yearly": round(total / len(months) * 12, 2), "peak_month": peak, "peak_amount": round(c[peak], 2)})
    items.sort(key=lambda r: -r["per_month"])
    return {"available": bool(items), "items": items[:10], "per_month": round(sum(i["per_month"] for i in items), 2), "months": len(months)}
