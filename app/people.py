"""Money between you and people: real balances, instalments, and payments you only passed on.

A category such as "Loan To" does not say what a payment was. The running balance does: money sent to somebody you owe is
a repayment, not a loan. The notes say the rest: "Installment" marks a plan, and the same note in both directions marks
something you paid for somebody who gave it back. Results depend on complete records, so the wording says "by your records".
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.analytics import BudgetEngine, Transaction
from app.profile import matches_any

INSTALMENT = re.compile(r"instal+ment", re.IGNORECASE)
CLEARED = re.compile(r"debt|pledge", re.IGNORECASE)


def quarter_of(ym: str) -> str:
    return f"{ym[:4]} Q{(int(ym[5:]) + 2) // 3}"


def build_people(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("people", lambda: _people(engine))


def _passed_on(rows: list[Transaction]) -> tuple[list[dict[str, Any]], set[int]]:
    """Payments made for somebody and returned: the same note goes out and comes back at least three times, in similar totals."""
    outs, ins = [t for t in rows if t.amount < 0 and t.note], [t for t in rows if t.amount > 0 and t.note]
    found, ids = [], set()
    for note, n in sorted(Counter(t.note.strip() for t in outs).items(), key=lambda x: len(x[0])):
        key = note.lower()
        a, b = [t for t in outs if key in t.note.lower() and id(t) not in ids], [t for t in ins if key in t.note.lower() and id(t) not in ids]
        paid, back = -sum(t.amount for t in a), sum(t.amount for t in b)
        if n >= 3 and len(b) >= 3 and min(paid, back) >= 0.85 * max(paid, back):
            found.append({"what": note, "paid": round(paid, 2), "back": round(back, 2), "last": max(t.date_str for t in [*a, *b])})
            ids |= {id(t) for t in [*a, *b]}
    return sorted(found, key=lambda x: -x["paid"]), ids


def _plan(rows: list[Transaction], months: list[str], owed: float) -> dict[str, Any] | None:
    """The usual monthly instalment. Only entries whose note says so count, and four of the last six months must have one."""
    paid: Counter[str] = Counter()
    for t in rows:
        if t.amount > 0 and INSTALMENT.search(t.note or ""):
            paid[t.ym] += t.amount
    recent = [paid[m] for m in months[-6:]]
    if owed <= 0 or len(recent) < 6 or sum(v > 0 for v in recent) < 4:
        return None
    monthly = statistics.median(recent)
    level = [m for m in months if m >= min(paid)]
    since = level[-1]
    for i in range(len(level) - 1, 0, -1):  # Walk back while the usual amount was already being paid.
        if statistics.fmean(paid[m] for m in level[max(0, i - 2):i + 1]) < monthly * 0.75:
            break
        since = level[i]
    left = max(1, round(owed / monthly))
    y, m = divmod(int(months[-1][:4]) * 12 + int(months[-1][5:]) - 1 + left, 12)
    return {"monthly": round(monthly, 2), "since": since, "months_left": left, "clear_by": f"{y}-{m + 1:02d}", "paid_so_far": round(sum(paid.values()), 2)}


def _people(engine: BudgetEngine) -> dict[str, Any]:
    by: dict[str, list[Transaction]] = defaultdict(list)
    for t in engine.transactions:
        if t.is_debt:
            by[t.counterparty].append(t)
    months = engine.complete_months()
    flows: dict[str, Counter[str]] = {k: Counter() for k in ("lent", "repaid", "borrowed", "returned")}
    totals: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    notes: dict[tuple[str, str, str], tuple[float, str]] = {}
    people = []
    for who, rows in by.items():
        passed, ids = _passed_on(rows)
        balance, lent_12m, cleared, series = 0.0, 0.0, 0.0, {}
        for t in rows:
            amount = abs(t.amount)
            # Positive balance: they owe you. Money first settles what is open in the other direction.
            settles = min(amount, max(0.0, -balance if t.amount < 0 else balance))
            balance -= t.amount
            series[t.ym] = round(balance, 2)
            if id(t) in ids:
                continue
            for kind, part in (("repaid" if t.amount < 0 else "returned", settles), ("lent" if t.amount < 0 else "borrowed", amount - settles)):
                if part > 0.5:
                    q = quarter_of(t.ym)
                    flows[kind][q] += part
                    totals[(kind, q)][who] += part
                    if t.note and part > notes.get((kind, q, who), (0.0, ""))[0]:
                        notes[(kind, q, who)] = (part, t.note.strip())
                    if kind == "lent":
                        lent_12m += part if t.ym in months[-12:] else 0.0
                        cleared += part if CLEARED.search(t.note or "") else 0.0
        people.append({
            "person": who, "counted": engine.debt_hint(who), "balance": round(balance, 2), "plan": _plan(rows, months, balance), "lent_12m": round(lent_12m, 2), "cleared": round(cleared, 2),
            "passed": passed, "linked": sorted(o for o in by if o != who and len(o) > 3 and sum(o.lower() in (t.note or "").lower() for t in rows) >= 2), "series": [{"ym": m, "balance": v} for m, v in series.items()], "last": rows[-1].date_str,
        })
    people.sort(key=lambda p: -abs(p["balance"]))
    largest = {}
    for (kind, q), by_person in totals.items():
        who, amount = by_person.most_common(1)[0]
        largest[(kind, q)] = (round(amount, 2), who, notes.get((kind, q, who), (0.0, ""))[1])
    return {"people": people, "flows": {k: dict(v) for k, v in flows.items()}, "largest": largest}


def build_owed(engine: BudgetEngine) -> list[dict[str, Any]]:
    """Everybody you owe money, largest first. Each row starts on the day after which you were never even again, so borrowed minus paid is what is open."""
    return engine.memo("owed", lambda: _owed(engine))


def _owed(engine: BudgetEngine) -> list[dict[str, Any]]:
    by: dict[str, list[Transaction]] = defaultdict(list)
    for t in engine.transactions:
        if t.is_debt:
            by[t.counterparty].append(t)
    out = []
    for who, rows in by.items():
        open_, since, borrowed, paid, last_paid = 0.0, "", 0.0, 0.0, None
        what: Counter[str] = Counter()
        for t in rows:
            before, open_ = open_, open_ + t.amount
            if open_ < 0.5:
                continue
            if before < 0.5:  # The entry that starts the debt. A part of it may have settled what they owed you.
                since, borrowed, paid, last_paid = t.date_str, open_, 0.0, None
                what.clear()
            elif t.amount > 0:
                borrowed += t.amount
            else:
                paid, last_paid = paid - t.amount, t.date_str
            if t.amount > 0:
                text = t.note.strip() or t.description.strip()
                if text and text.lower() != who.lower() and not matches_any(text, engine.profile.quiet_topics):  # Often the description only repeats the name.
                    what[text] += t.amount
        if open_ >= 0.5:
            out.append({"person": who, "counted": engine.debt_hint(who), "owed": round(open_, 2), "borrowed": round(borrowed, 2), "paid": round(paid, 2), "since": since, "last_paid": last_paid, "what": what.most_common(1)[0][0] if what else ""})
    return sorted(out, key=lambda r: -r["owed"])


def plan_of(engine: BudgetEngine, person: str) -> dict[str, Any] | None:
    return next((p["plan"] for p in build_people(engine)["people"] if p["person"] == person), None)
