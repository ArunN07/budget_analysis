"""Which payments belong to a normal month, and which happened once.

A yearly total divided by twelve turns one gold purchase into a monthly habit. So every large payment is judged by its own
history: is the same thing paid in many other months, or in the same season year after year? If neither, it was one-time.
Health, insurance, taxes, and legal costs always count as coming back, because they do so in another form.
The user can correct each decision in Settings (`payment_marks` in the profile); the limits are rules in app/rules.py.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, Any

from app.profile import FinanceProfile, matches_any

if TYPE_CHECKING:
    from app.analytics import BudgetEngine, Transaction

ONE_TIME = "One-time purchases"  # The name of this group next to the categories of a plan.
SAME_EVENT_DAYS = 14  # Payments for one thing within two weeks are one purchase.
_PERIOD = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(19|20)\d\d\b|[^\w&'/ ]|\b\d+\b", re.IGNORECASE)


def what_of(t: Transaction) -> str:
    """What was paid for, without months and numbers, so that "June - 2026" and "July - 2026" are the same thing."""
    text = re.sub(r"\s+", " ", _PERIOD.sub(" ", t.description)).strip()
    return text if len(text) > 1 and t.description != "(No Description)" else t.payee


def _never_once(t: Transaction, profile: FinanceProfile) -> bool:
    text = f"{t.category} {t.description} {t.payee}"
    return t.care or t.meaning == "Health" or matches_any(text, profile.value_keywords.get("Health", [])) or matches_any(text, profile.rule("yearly_words")) or matches_any(text, profile.rule("legal_words"))


def _months(ym: str) -> int:
    return int(ym[:4]) * 12 + int(ym[5:])


def _comes_yearly(day: int, events: list[int], years: int) -> bool:
    """events: days on which the same thing was paid. True for one payment in each of `years` years in a row."""
    run = 1
    for step in (-1, 1):
        at = day
        while (near := next((e for e in events if 330 <= (e - at) * step <= 400), None)) is not None:
            run, at = run + 1, near
    return run >= years


def mark_one_time(txns: list[Transaction], profile: FinanceProfile) -> list[dict[str, Any]]:
    """Set `once` on every one-time payment. Returns the large purchases with the reason for each decision."""
    least, factor, habit, years = profile.rule("one_time_min"), profile.rule("one_time_factor"), profile.rule("one_time_months"), int(profile.rule("one_time_years"))
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for t in txns:
        t.once = False
        if t.spend > 0 and t.kind == "expense" and t.pillar != "Savings" and not profile.is_financing(t.category):
            groups[(t.category, what_of(t).lower())].append(t)
    out = []
    for (category, _), rows in groups.items():
        if sum(t.spend for t in rows) < least:
            continue
        seen = sorted({_months(t.ym) for t in rows})
        amounts = [(_months(t.ym), t.spend) for t in rows]
        purchases: list[list[Transaction]] = []
        for t in rows:
            if purchases and (t.date - purchases[-1][-1].date).days <= SAME_EVENT_DAYS:
                purchases[-1].append(t)
            else:
                purchases.append([t])
        days = [p[0].date.toordinal() for p in purchases]
        for p in purchases:
            at = _months(p[0].ym)
            if sum(0 < abs(m - at) <= 12 for m in seen) >= habit:
                # A habit: only a single payment far above the usual one stands out.
                near = [(m, a) for m, a in amounts if abs(m - at) <= 12]
                usual = statistics.median([a for _, a in near])
                # A monthly bulk purchase is a habit too, even when many small ones have the same name.
                candidates = [([t], f"{t.spend / usual:.0f} times the usual payment of {profile.format_money(usual)}.") for t in p
                              if t.spend >= least and t.spend > factor * usual and len({m for m, a in near if m != at and a >= t.spend / 2}) < habit]
                again = ""
            elif sum(t.spend for t in p) >= least:
                yearly = _comes_yearly(p[0].date.toordinal(), days, years)
                again = f"Paid at the same time of year for at least {years} years." if yearly else ""
                candidates = [(p, again or "Not paid in other months, and not every year.")]
            else:
                continue
            for part, why in candidates:
                if _never_once(part[0], profile):
                    again, why = "yes", "Health, insurance, taxes, fees, and legal costs come back."
                key = f"{part[0].date_str}|{category}|{what_of(part[0])}"
                mark = profile.payment_marks.get(key)
                once = mark == "once" if mark else not again
                for t in part:
                    t.once = once
                out.append({
                    "id": key, "date": part[0].date_str, "category": category, "what": what_of(part[0]), "payee": part[0].payee, "amount": round(sum(t.spend for t in part), 2),
                    "payments": len(part), "once": once, "auto": "again" if again else "once", "mark": mark, "why": why,
                })
    return sorted(out, key=lambda e: e["date"], reverse=True)


def build_one_time(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("one_time", lambda: _one_time(engine))


def _one_time(engine: BudgetEngine) -> dict[str, Any]:
    """What one-time purchases cost in a year. Single purchases do not come back, but every year has some."""
    done = engine.complete_months()
    windows = [done[max(0, i - 12):i] for i in range(len(done), 11, -12)][:4]
    at = {m: i for i, w in enumerate(windows) for m in w}
    totals = [0.0] * len(windows)
    share: Counter[str] = Counter()
    for t in engine.transactions:
        if t.once and t.ym in at:
            totals[at[t.ym]] += t.spend
            share[t.category] += t.spend
    usual = statistics.median(totals) if totals else 0.0
    whole = sum(share.values())
    recent = set(windows[0]) if windows else set()
    return {
        "events": [e for e in engine.purchases if e["once"] and e["date"][:7] in recent], "last_12m": round(totals[0], 2) if totals else 0.0, "years": [round(v, 2) for v in totals],
        "usual_year": round(usual, 2), "lowest_year": round(min(totals), 2) if totals else 0.0, "share": {k: v / whole for k, v in share.most_common()} if whole else {},
    }
