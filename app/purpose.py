"""Values, emotional intelligence with money, life chapters, and family outlook.

Spending shows what someone funded, not how much they loved or how much time they gave. Every score here has a
stated formula and evidence, and the wording must stay reflective, never a verdict on the person.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.analytics import BudgetEngine, Transaction
from app.family_insights import _compile_member_patterns, classify_family_member
from app.forecasting import build_forecast, fit_series, next_months, quantile
from app.profile import matches_any

VALUE_COLORS = {
    "Family & People": "#38bdf8", "Faith & Devotion": "#a78bfa", "Generosity & Dharma": "#f59e0b", "Health": "#10b981",
    "Security & Future": "#22d3ee", "Joy & Experiences": "#f472b6", "Learning & Growth": "#84cc16",
    "Home & Living": "#94a3b8", "Responsibility": "#f43f5e", "Everyday Self": "#cbd5e1",
}
# Rent and EMIs are mostly not a choice, so they do not count as evidence of values.
NOT_CHOICES = ("Home & Living", "Responsibility")
CHOICE_VALUES = [v for v in VALUE_COLORS if v not in NOT_CHOICES]
GIVING = ("Faith & Devotion", "Generosity & Dharma")
CARING = {
    "Family & People": "look after your people", "Faith & Devotion": "keep your faith alive", "Generosity & Dharma": "give to others",
    "Health": "protect health", "Security & Future": "build security", "Joy & Experiences": "make memories",
    "Learning & Growth": "keep learning", "Everyday Self": "take care of everyday life",
}


def _operating(engine: BudgetEngine, account: str | None = None) -> list[Transaction]:
    return engine._filter_txns(account=account, exclude_transfers=True, exclude_loans=True)


def value_of(engine: BudgetEngine, category: str) -> str:
    return engine.memo(("value", category), lambda: engine.profile.classify_value(category, engine.profile.classify_pillar(category)))


def meaning_of(engine: BudgetEngine, t: Transaction) -> str:
    """The life value of one payment. A rule in the profile knows more than the category."""
    return t.meaning or value_of(engine, t.category)


def _monthly_values(engine: BudgetEngine) -> tuple[list[str], dict[str, Counter[str]], dict[str, float]]:
    """Net spend per value per month, and income per month."""
    def build() -> tuple[list[str], dict[str, Counter[str]], dict[str, float]]:
        by: dict[str, Counter[str]] = defaultdict(Counter)
        income: dict[str, float] = defaultdict(float)
        for t in _operating(engine):
            by[t.ym][meaning_of(engine, t)] += t.spend
            income[t.ym] += t.earned
        return engine.complete_months(), by, income
    return engine.memo("monthly_values", build)


def _value_profile(months: list[str], by: dict[str, Counter[str]]) -> dict[str, dict[str, float]]:
    totals = {v: sum(max(0.0, by[m][v]) for m in months) for v in CHOICE_VALUES}
    grand = sum(totals.values()) or 1.0
    return {v: {"amount": totals[v], "share": totals[v] / grand * 100, "active": sum(by[m][v] > 0 for m in months)} for v in CHOICE_VALUES}


def build_values(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("values", lambda: _values(engine))


def _values(engine: BudgetEngine) -> dict[str, Any]:
    months, by, _ = _monthly_values(engine)
    if len(months) < 6:
        return {"available": False, "values": [], "links": [], "rhythm": []}
    recent = months[-12:]
    now, ever = _value_profile(recent, by), _value_profile(months, by)
    top_share = max(p["share"] for p in now.values()) or 1.0
    values = []
    for v in CHOICE_VALUES:
        n = now[v]
        consistency = n["active"] / len(recent) * 100
        # Half how much, half how often: a small gift every month says as much as one large payment.
        values.append({
            "value": v, "color": VALUE_COLORS[v], "amount_12m": round(n["amount"], 2), "share_12m": round(n["share"], 1), "share_all": round(ever[v]["share"], 1),
            "months_active": n["active"], "months": len(recent), "consistency_pct": round(consistency, 1), "strength": round(0.5 * n["share"] / top_share * 100 + 0.5 * consistency),
            "shift": round(n["share"] - ever[v]["share"], 1),
        })
    values.sort(key=lambda r: -r["strength"])

    window = months[-60:]
    series = {v: [math.log1p(max(0.0, by[m][v])) for m in window] for v in CHOICE_VALUES}
    links = []
    for i, a in enumerate(CHOICE_VALUES):
        for b in CHOICE_VALUES[i + 1:]:
            sa, sb = statistics.pstdev(series[a]), statistics.pstdev(series[b])
            if sa > 0 and sb > 0:
                ma, mb = statistics.fmean(series[a]), statistics.fmean(series[b])
                r = statistics.fmean((x - ma) * (y - mb) for x, y in zip(series[a], series[b])) / (sa * sb)
                if r >= 0.25:
                    links.append({"a": a, "b": b, "r": round(r, 2)})
    return {
        "available": True, "values": values, "links": links,
        "rhythm": [{"ym": m, "value": v, "amount": round(max(0.0, by[m][v]), 2)} for m in months[-24:] for v in CHOICE_VALUES],
        "period": f"{recent[0]} to {recent[-1]}",
    }


def build_life_spiral(engine: BudgetEngine) -> dict[str, Any]:
    """One turn per year: how intense each month was against its own time, and which value led it."""
    months, by, income = _monthly_values(engine)
    totals = [sum(max(0.0, x) for x in by[m].values()) for m in months]
    out = []
    for i, m in enumerate(months):
        typical = statistics.median(totals[max(0, i - 12):i + 1]) or 1.0
        lead = max(CHOICE_VALUES, key=lambda v: by[m][v])
        out.append({"ym": m, "spend": round(totals[i], 2), "income": round(income[m], 2), "intensity": round(min(3.0, totals[i] / typical), 2), "lead": lead, "color": VALUE_COLORS[lead]})
    return {"available": bool(out), "months": out}


def build_life_chapters(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("chapters", lambda: _life_chapters(engine))


def _life_chapters(engine: BudgetEngine) -> dict[str, Any]:
    """Split the years where the mix of values changes most, then describe each chapter by what stood out."""
    months, by, income = _monthly_values(engine)
    per_year: dict[int, list[str]] = defaultdict(list)
    for m in months:
        per_year[int(m[:4])].append(m)
    years = [y for y in sorted(per_year) if len(per_year[y]) >= 6]
    if len(years) < 4:
        return {"available": False, "chapters": [], "years": []}
    amounts = {y: {v: sum(max(0.0, by[m][v]) for m in per_year[y]) for v in VALUE_COLORS} for y in years}
    shares = {y: {v: a / (sum(amounts[y].values()) or 1.0) for v, a in amounts[y].items()} for y in years}

    def cost(a: int, b: int) -> float:
        block = [shares[y] for y in years[a:b]]
        return sum(statistics.pvariance([s[v] for s in block]) * len(block) for v in VALUE_COLORS)

    n = len(years)
    penalty = 0.12 * cost(0, n)
    best, prev = [0.0] + [math.inf] * n, [0] * (n + 1)
    for b in range(2, n + 1):
        for a in range(0, b - 1):
            c = best[a] + cost(a, b) + penalty
            if c < best[b]:
                best[b], prev[b] = c, a
    starts, b = [], n
    while b > 0:
        starts.append(prev[b])
        b = prev[b]
    starts = starts[::-1]

    overall = {v: statistics.fmean(shares[y][v] for y in years) for v in VALUE_COLORS}
    cat_year: dict[int, Counter[str]] = defaultdict(Counter)
    for t in _operating(engine):
        cat_year[t.year][t.category] += t.spend
    titles = {
        "Family & People": "Holding the family together", "Faith & Devotion": "Turning toward faith", "Generosity & Dharma": "Giving more",
        "Health": "Protecting health", "Security & Future": "Building for the future", "Joy & Experiences": "Making room for joy",
        "Learning & Growth": "Learning and growing", "Home & Living": "Running the home", "Responsibility": "Carrying commitments", "Everyday Self": "Everyday living",
    }
    chapters, used = [], set()
    for a, b in zip(starts, [*starts[1:], n]):
        block = years[a:b]
        mean = {v: statistics.fmean(shares[y][v] for y in block) for v in VALUE_COLORS}
        lifts = sorted(VALUE_COLORS, key=lambda v: mean[v] - overall[v], reverse=True)
        lead = next((v for v in lifts if v not in used and mean[v] >= 0.05), lifts[0])
        used.add(lead)
        others = [y for y in years if y not in block]
        stand_out = []
        for cat in {c for y in block for c in cat_year[y] if not matches_any(c, engine.profile.quiet_topics)}:
            here = sum(cat_year[y][cat] for y in block) / len(block)
            elsewhere = sum(cat_year[y][cat] for y in others) / max(1, len(others))
            stand_out.append((here - elsewhere, cat, sum(cat_year[y][cat] for y in block)))
        stand_out.sort(reverse=True)
        chapter_months = [m for y in block for m in per_year[y]]
        chapters.append({
            "start": block[0], "end": block[-1], "title": titles[lead], "lead": lead, "color": VALUE_COLORS[lead], "lead_share": round(mean[lead] * 100, 1),
            "usual_share": round(overall[lead] * 100, 1), "monthly_income": round(statistics.median(income[m] for m in chapter_months), 2),
            "landmarks": [{"category": c, "amount": round(total, 2)} for d, c, total in stand_out[:3] if d > 0],
        })
    return {"available": True, "chapters": chapters, "years": [{"year": y, **{v: round(amounts[y][v], 2) for v in VALUE_COLORS}} for y in years], "colors": VALUE_COLORS}


def build_money_eq(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("money_eq", lambda: _money_eq(engine))


def _money_eq(engine: BudgetEngine) -> dict[str, Any]:
    """Five emotional-intelligence skills, each measured by money behaviour over the last 12 complete months."""
    months, by, income = _monthly_values(engine)
    recent = months[-12:]
    n = len(recent)
    if n < 6:
        return {"available": False, "skills": [], "score": 0}
    window = set(recent)
    fm = engine.profile.format_money
    rows = [t for t in _operating(engine) if t.ym in window]
    living = {m: sum(max(0.0, x) for v, x in by[m].items() if v != "Security & Future") for m in recent}
    saved = {m: max(0.0, by[m]["Security & Future"]) for m in recent}
    surplus = {m: income[m] - living[m] - saved[m] for m in recent}

    first, last = rows[0].date.date(), rows[-1].date.date()
    days = max(1, (last - first).days + 1)
    logged = len({t.date_str for t in rows})
    logged_pct = min(100.0, logged / days * 100)
    noted_pct = sum(bool(t.note) or t.description != "(No Description)" for t in rows) / len(rows) * 100
    awareness = 0.7 * logged_pct + 0.3 * noted_pct

    typical = statistics.median(living.values())
    steady = sum(v <= 1.15 * typical for v in living.values())
    control = steady / n * 100

    save_months = sum(v > 0 for v in saved.values())
    ahead = sum(v >= 0 for v in surplus.values())
    motivation = (save_months + ahead) / (2 * n) * 100

    family_months = sum(by[m]["Family & People"] > 0 for m in recent)
    give_months = sum(sum(by[m][v] for v in GIVING) > 0 for m in recent)
    empathy = (family_months + give_months) / (2 * n) * 100

    lent: Counter[str] = Counter()
    returned = 0.0
    for t in engine.transactions:
        if t.kind == "loan" and t.ym in window:
            if t.amount < 0:
                lent[t.ym] -= t.amount
            else:
                returned += t.amount
    lent_total = sum(lent.values())
    strained = sum(v for m, v in lent.items() if surplus[m] < 0)
    if lent_total > 0:
        boundaries = max(0.0, 100 - 60 * strained / lent_total - 40 * max(0.0, 1 - returned / lent_total))
    else:
        boundaries = 100.0

    skills = [
        {"axis": "Self-awareness", "score": round(awareness), "evidence": f"You recorded money on {logged} of {days} days, and {noted_pct:.0f}% of entries say what they were for.",
         "formula": "70% days with an entry + 30% entries with a description", "step": "Keep this up. Once a month, spend ten minutes asking which three payments you would make again."},
        {"axis": "Self-control", "score": round(control), "evidence": f"{steady} of {n} months stayed within 15% of your usual {fm(typical)} living cost.",
         "formula": "Share of months within 15% of your own typical month", "step": "For any unplanned payment above a week's spending, wait 48 hours before paying."},
        {"axis": "Motivation for your future", "score": round(motivation), "evidence": f"You put money aside in {save_months} of {n} months, and income covered everything in {ahead} of {n}.",
         "formula": "Average of months you saved and months you did not overspend", "step": "Move even a small fixed amount on salary day, before anything else."},
        {"axis": "Empathy", "score": round(empathy), "evidence": f"You supported family in {family_months} and gave to faith or others in {give_months} of {n} months.",
         "formula": "Average of months with family support and months with giving", "step": "Add one act of care each month that costs no money."},
        {"axis": "Healthy boundaries", "score": round(boundaries),
         "evidence": f"You lent {fm(lent_total)} and got {fm(returned)} back; {strained / lent_total * 100:.0f}% was lent in months when your own spending already exceeded income." if lent_total else "You did not lend money in this period.",
         "formula": "100 minus 60% of money lent in overspent months minus 40% of money not returned", "step": "Set a yearly lending limit now. Saying \"I have already lent what I can this year\" is honest and kind."},
    ]
    score = round(statistics.fmean(s["score"] for s in skills))
    ranked = sorted(skills, key=lambda s: s["score"])
    return {"available": True, "skills": skills, "score": score, "strongest": ranked[-1]["axis"], "growth": ranked[0]["axis"], "overspent_months": n - ahead, "months": n}


def build_purpose(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("purpose", lambda: _purpose(engine))


def _purpose(engine: BudgetEngine) -> dict[str, Any]:
    vals = build_values(engine)
    if not vals["available"]:
        return {"available": False}
    months, by, _ = _monthly_values(engine)
    eq = build_money_eq(engine)
    fm = engine.profile.format_money
    ranked = [v for v in vals["values"] if v["value"] != "Everyday Self"]
    top = ranked[:3]
    years: dict[str, list[str]] = defaultdict(list)
    for m in months:
        years[m[:4]].append(m)
    full = [ms for ms in years.values() if len(ms) >= 6]
    constant: Counter[str] = Counter()
    for ms in full:
        p = _value_profile(ms, by)
        for v in sorted((v for v in CHOICE_VALUES if v != "Everyday Self"), key=lambda v: -p[v]["share"])[:3]:
            constant[v] += 1
    lasting = [(v, c) for v, c in constant.most_common(3) if full and c / len(full) >= 0.6]

    phrases = [CARING[v["value"]] for v in top]
    statement = f"Your money says you live to {phrases[0]}, {phrases[1]}, and {phrases[2]}." if len(phrases) == 3 else ""
    evidence = [f"{v['value']}: {fm(v['amount_12m'])} in the last {v['months']} months, active in {v['months_active']} of them ({v['share_12m']:.0f}% of the money you had a choice about)." for v in top]
    if lasting:
        evidence.append(" and ".join(f"{v} was among your top three values in {c} of {len(full)} years" for v, c in lasting[:2]) + ". That is not a phase; it is who you have been.")

    tensions = []
    giving = sum(v["amount_12m"] for v in vals["values"] if v["value"] in ("Family & People", *GIVING))
    security = next(v for v in vals["values"] if v["value"] == "Security & Future")
    if eq.get("overspent_months", 0) >= eq.get("months", 12) / 2:
        tensions.append(f"You were generous with family, faith, and others ({fm(giving)}), but spending exceeded income in {eq['overspent_months']} of {eq['months']} months. Part of that care was paid for by your future self.")
    if security["shift"] <= -5:
        tensions.append(f"Security & Future fell from {security['share_all']:.0f}% of your choices over the years to {security['share_12m']:.0f}% now. The people who depend on you also depend on this.")
    joy = next(v for v in vals["values"] if v["value"] == "Joy & Experiences")
    learn = next(v for v in vals["values"] if v["value"] == "Learning & Growth")
    if learn["months_active"] <= 3:
        tensions.append(f"Learning & Growth appears in only {learn['months_active']} of {learn['months']} months. It may be free or paid by your employer; if not, it is the value your money mentions least.")
    if joy["shift"] >= 4:
        tensions.append(f"Joy & Experiences grew to {joy['share_12m']:.0f}% of your choices, from a usual {joy['share_all']:.0f}%. Worth asking which of those moments you still remember.")

    declared = [v for v in engine.profile.life_values if v in CHOICE_VALUES][:3]
    alignment = None
    if declared:
        order = [v["value"] for v in ranked]
        # A declared value in the lived top 3 scores fully; further down it fades.
        parts = [max(0.0, 1 - max(0, order.index(v) - 2) / max(1, len(order) - 3)) if v in order else 0.0 for v in declared]
        gap = max(declared, key=lambda v: order.index(v) if v in order else 99)
        alignment = {"score": round(statistics.fmean(parts) * 100), "gap_value": gap, "gap_rank": order.index(gap) + 1 if gap in order else None, "of": len(order)}
    return {
        "available": True, "statement": statement, "evidence": evidence, "tensions": tensions[:3],
        "questions": [
            f"If nobody could see your spending, would {top[0]['value']} still come first?" if top else "",
            "Which expense this year made someone you love feel safe, and did you tell them why you did it?",
            "What would you like the next chapter of your life to be called?",
        ],
        "practice": f"This month, find one way to {phrases[0] if phrases else 'care for someone'} that costs nothing, and write one line about it somewhere you will find it again.",
        "declared": declared, "choices": [v for v in CHOICE_VALUES if v != "Everyday Self"], "alignment": alignment,
        "limits": "This reads only your money. It cannot see your time, patience, prayers, or love. If it feels wrong, trust yourself and not the chart.",
    }


def build_hundred(engine: BudgetEngine) -> dict[str, Any]:
    """Where every 100 of income went in the last 12 complete months. Tiles above 100 were not covered by income."""
    months, by, income = _monthly_values(engine)
    recent = months[-12:]
    inc = sum(income[m] for m in recent)
    if inc <= 0:
        return {"available": False, "parts": []}
    totals = {v: sum(max(0.0, by[m][v]) for m in recent) for v in VALUE_COLORS}
    exact = {v: a / inc * 100 for v, a in totals.items() if a > 0}
    tiles = {v: math.floor(x) for v, x in exact.items()}
    # Largest-remainder rounding keeps the tile count equal to the rounded total.
    for v in sorted(exact, key=lambda v: exact[v] - tiles[v], reverse=True)[: round(sum(exact.values())) - sum(tiles.values())]:
        tiles[v] += 1
    parts = [{"value": v, "color": VALUE_COLORS[v], "tiles": tiles[v], "amount": round(totals[v], 2), "pct": round(exact[v], 1)} for v in sorted(exact, key=lambda v: -exact[v])]
    used = sum(tiles.values())
    return {"available": True, "parts": parts, "used": used, "left": max(0, 100 - used), "over": max(0, used - 100), "income": round(inc, 2)}


def build_family_outlook(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("family_outlook", lambda: _family_outlook(engine))


def _family_outlook(engine: BudgetEngine) -> dict[str, Any]:
    """Who you support and how recently, what the next year of care may cost, and whether income covers it."""
    cfg = engine.profile.family_members
    patterns = _compile_member_patterns(cfg)
    months, _, income = _monthly_values(engine)
    recent = months[-12:]
    window = set(recent)
    monthly: Counter[str] = Counter()
    member_12m: Counter[str] = Counter()
    member_usual: Counter[str] = Counter()  # Without one-time help, so that a fixed amount can be planned from it.
    member_all: Counter[str] = Counter()
    member_months: dict[str, set[str]] = defaultdict(set)
    last_date: dict[str, Any] = {}
    spend: Counter[str] = Counter()
    for t in _operating(engine):
        spend[t.ym] += t.spend
        if t.spend == 0 or engine.profile.is_financing(t.category):
            continue
        who, _ = classify_family_member(t, patterns)
        if not who:
            continue
        monthly[t.ym] += t.spend
        member_all[who] += t.spend
        if t.amount < 0:
            last_date[who] = t.date
        if t.ym in window:
            member_12m[who] += t.spend
            member_usual[who] += 0.0 if t.once else t.spend
            if t.amount < 0:
                member_months[who].add(t.ym)
    if not monthly or len(months) < 6:
        return {"available": False}
    now = engine.transactions[-1].date
    series = [max(0.0, monthly[m]) for m in months]
    fit = fit_series(series, 12)
    errors = [series[o + i] - f for o, path in fit["backtest"].items() for i, f in enumerate(path)] or [0.0]
    lo, hi = quantile(errors, 0.1), quantile(errors, 0.9)
    year_total = sum(series[-12:])
    overspent = [m for m in recent if spend[m] > income[m]]
    in_overspent = sum(max(0.0, monthly[m]) for m in overspent)
    fc = build_forecast(engine)
    typical = statistics.median(series[-12:])
    members = [{
        "name": m["name"], "label": engine.profile.label_of(m["name"]), "color": m.get("color", "#38bdf8"), "usual_month": round(max(0.0, member_usual[m["name"]]) / max(1, len(recent)), 2), "amount_12m": round(max(0.0, member_12m[m["name"]]), 2), "months": len(member_months[m["name"]]),
        "amount_all": round(max(0.0, member_all[m["name"]]), 2), "days_since": (now - last_date[m["name"]]).days, "last_month": last_date[m["name"]].strftime("%Y-%m"),
    } for m in cfg if m["name"] in last_date]  # months == 0 means the support was earlier than the last 12 months.
    return {
        "available": True, "members": members, "window": len(recent),
        "history": [{"ym": m, "value": round(v, 2)} for m, v in zip(months[-24:], series[-24:])],
        "forecast": [{"ym": m, "mid": round(v, 2), "low": round(max(0.0, v + lo), 2), "high": round(max(0.0, v + hi), 2)} for m, v in zip(next_months(months[-1], 12), fit["forecast"])],
        "last_12m": round(year_total, 2), "typical_month": round(typical, 2), "reserve_per_month": round(max(0.0, year_total / len(recent) - typical), 2),
        "share_of_income_pct": round(year_total / (sum(income[m] for m in recent) or 1.0) * 100, 1),
        "overspent_months": len(overspent), "care_in_overspent_pct": round(in_overspent / year_total * 100, 1) if year_total else 0.0,
        "expected_gap": round(sum(fc["income"][:12]) - sum(fc["expense"][:12]), 2) if fc.get("available") else None,
        "skill_pct": next((s["skill_pct"] for s in fit["scores"] if s["model"].startswith("Blend")), None),
    }
