"""Investment review: what was put in, what came back, which habits cost money, and how to repair them.

The ledger knows payments, not market values. Something that is still held has no return until the user enters its value
today (`investment_values` in the private profile). Returns are money-weighted (XIRR). The text judges decisions, never
the person, and it says what went well too. A purchase counts with its full price, also when a bank paid for it; EMIs are the
cost of the loan and are shown on the Loans page only. General guidance, not licensed advice: no product names, no promised returns.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.analytics import BudgetEngine
from app.assets import KIND_COLORS, Flow, is_investment, kind_of, label_of, shared_words
from app.deep_insights import build_cfp_advisory
from app.people import build_people, quarter_of
from app.loans import add_months, balance_for
from app.predictive import build_emi_outlook, build_lending_outlook
from app.profile import matches_any

TOO_GOOD = 40.0  # A higher yearly return usually means that a payment is missing in the records.
WAITING = "Paid, not received"
BANK = "Paid by a bank loan"
NO_PRICE = "Loan payment missing"  # The bank paid, but the ledger does not show the purchase.
COLORS = {**KIND_COLORS, BANK: "#64748b", "Other": "#cbd5e1", WAITING: "#dc2626"}
Note = tuple[str, str]


def xirr(flows: list[Flow]) -> float | None:
    """Yearly money-weighted return in percent. None when it cannot be determined."""
    if len(flows) < 2 or not (any(v < 0 for _, v in flows) and any(v > 0 for _, v in flows)):
        return None
    start = min(d for d, _ in flows)
    points = [((d - start).days / 365.25, v) for d, v in flows]
    if max(t for t, _ in points) < 0.25:
        return None  # A yearly rate for a few weeks means nothing.

    def value(rate: float) -> float:
        return sum(v / (1 + rate) ** t for t, v in points)

    lo, hi = -0.95, 5.0
    if value(lo) * value(hi) > 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value(lo) * value(mid) > 0 else (lo, mid)
    return round((lo + hi) / 2 * 100, 1)


def build_investing(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("investing", lambda: _investing(engine))


def _loans_on(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    """{investment: the loans that paid for it}. `missing`: what a bank paid although the records do not show it (0 = amount unknown), else None."""
    active = {x["loan"]: x for x in build_emi_outlook(engine)["active"]}
    rows: dict[str, list[Any]] = defaultdict(list)
    for t in engine.transactions:
        if engine.profile.is_financing(t.category):
            rows[engine.loan_names[t.description]].append(t)
    out: dict[str, dict[str, Any]] = {}
    for loan, link in engine.loan_links.items():
        if not link["asset"]:
            continue
        a = out.setdefault(link["asset"], {"loans": [], "left": 0.0, "known": True, "emi": 0.0, "emis_paid": 0.0, "emis": 0, "missing": None, "since": "9999"})
        x, paid = active.get(loan), -sum(t.amount for t in rows[loan] if t.amount < 0)
        first = min(rows[loan][0].ym, x["first_emi"] if x else "9999")
        a["loans"].append(loan)
        a["emis"] += sum(t.amount < 0 for t in rows[loan])
        a["emis_paid"], a["since"] = round(a["emis_paid"] + paid, 2), min(a["since"], first)
        if x:
            a["left"], a["known"], a["emi"] = round(a["left"] + (x["left"] or 0.0), 2), a["known"] and x["left"] is not None, round(a["emi"] + x["emi"], 2)
        if not any(t.amount > 0 for t in rows[loan]):
            whole = (x["terms"].get("amount") or (balance_for(x["emi"], x["rate"], x["tenure"]) if x["tenure"] else 0.0)) if x else 0.0
            since = add_months(first, -6)
            bought = -sum(t.amount for t in engine.transactions if t.amount < 0 and t.ym >= since and is_investment(t) and label_of(t, engine.profile)[0] == link["asset"])
            if bought < (whole or paid) / 2:  # Otherwise the purchase is there, and only the loan itself was not entered.
                a["missing"] = round((a["missing"] or 0.0) + whole, 2)
    return out


def _holdings(engine: BudgetEngine, flows: dict[str, list[Flow]], kinds: dict[str, str], financed: Counter[str], loans: dict[str, dict[str, Any]], as_of: date) -> list[dict[str, Any]]:
    out, benchmark = [], engine.profile.rule("benchmark_pct")
    for name, fl in flows.items():
        loan = loans.get(name)
        put, back = -sum(v for _, v in fl if v < 0), sum(v for _, v in fl if v > 0)
        last_in, last_out = max((d for d, v in fl if v < 0), default=None), max((d for d, v in fl if v > 0), default=None)
        now = engine.profile.investment_values.get(name)
        # Funds and policies are never assumed to be finished: units or cover may remain after a payout.
        done = put > 0 and back >= put and last_out is not None and (last_in is None or last_out >= last_in) and kinds[name] not in ("Market funds", "Life insurance")
        if now is None and name in engine.profile.undelivered and back < put:
            status, rate, end = "Not received yet", None, None
        elif loan and loan["missing"] is not None:  # Without the price, any return would look far too high.
            status, rate, end = NO_PRICE, None, None
        elif now is not None:
            status, rate, end = "Your value", xirr([*fl, (as_of, now)] if now > 0 else fl), as_of
        elif back >= put:
            status, rate, end = "Finished" if done else "At least", xirr(fl), last_out
        else:
            status, rate, end = "Still inside", None, None
        deposit = sum(v * (1 + benchmark / 100) ** ((end - d).days / 365.25) for d, v in fl) + (now or 0) if rate is not None and end else None
        inside = now if now is not None else 0.0 if done else max(0.0, put - back)
        kind = WAITING if status == "Not received yet" else kinds[name]
        out.append({
            "name": name, "loan": loan, "financed": round(financed[name], 2), "kind": kind, "color": COLORS[kind], "put": round(put, 2), "back": round(back, 2), "gain": round(sum(v for _, v in fl) + (now or 0), 2), "value_now": now,
            "check": rate is not None and rate > TOO_GOOD, "first": min(d for d, _ in fl).isoformat(), "last": max(d for d, _ in fl).isoformat(), "rate": rate, "status": status, "against_deposit": round(deposit, 2) if deposit is not None else None, "inside": round(inside, 2),
        })
    return sorted(out, key=lambda h: -h["put"])


def _investing(engine: BudgetEngine) -> dict[str, Any]:
    txns = [t for t in engine.transactions if is_investment(t)]
    benchmark, spread = engine.profile.rule("benchmark_pct"), engine.profile.rule("spread_pct")
    months = engine.complete_months()
    loans, financed = _loans_on(engine), Counter()
    if len(txns) + sum(a["emis"] for a in loans.values()) < 6 or len(months) < 12:
        return {"available": False, "reason": "At least 12 complete months and 6 investment records or EMIs are needed."}
    fm, as_of = engine.profile.format_money, engine.transactions[-1].date.date()
    flows: dict[str, list[Flow]] = defaultdict(list)
    kinds: dict[str, str] = {}
    by_year: dict[int, dict[str, Counter[str]]] = defaultdict(lambda: {"in": Counter(), "out": Counter()})
    fund_day: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    funds: set[str] = set()
    for t in txns:
        name, kind = label_of(t, engine.profile)
        kinds[name] = kind
        flows[name].append((t.date.date(), t.amount))
        by_year[t.year]["in" if t.amount < 0 else "out"][kind] += abs(t.amount) - (t.financed if t.amount < 0 else 0.0)
        if t.amount < 0 and t.financed:
            by_year[t.year]["in"][BANK] += t.financed
            financed[name] += t.financed
        if kind == "Market funds":
            fund_day[t.date_str][t.amount > 0] += abs(t.amount)
            if t.amount < 0 and t.payee:
                funds.add(re.sub(r"[^a-z]", "", t.payee.lower()))
    for name, a in loans.items():
        if name not in flows and a["emi"] and a["missing"] is not None and (kind := kind_of(name, engine.profile)) != "Other":  # A flat that only the bank paid for.
            flows[name], kinds[name] = [(date.fromisoformat(a["since"] + "-01"), 0.0)], kind
    holdings = _holdings(engine, flows, kinds, financed, loans, as_of)

    # A fund bought and sold on the same day is a switch, not new money and not a withdrawal.
    buys: Counter[str] = Counter()
    sells: Counter[str] = Counter()
    buy_months: set[str] = set()
    for day, (b, s) in fund_day.items():
        switched = min(b, s)
        buys[day[:7]] += b - switched
        sells[day[:7]] += s - switched
        if b:
            buy_months.add(day[:7])
    fund_months = [m for m in months if m >= min(fund_day, default="9999")[:7]]
    window = months[-24:]
    regular = sum(m in buy_months for m in window)
    yearly = {y: statistics.fmean(buys[m] for m in fund_months if m[:4] == y) for y in {m[:4] for m in fund_months}}
    best_year = max(yearly, key=lambda y: yearly[y], default="")
    current = sum(buys[m] for m in months[-12:]) / 12

    folk = build_people(engine)
    borrowed: Counter[str] = Counter()
    paid: Counter[str] = Counter()
    last_paid: dict[str, date] = {}
    emi_year: Counter[int] = Counter()
    income_year: Counter[int] = Counter()
    for t in engine.transactions:
        if t.kind == "income":
            income_year[t.year] += t.earned
        if engine.profile.is_financing(t.category):
            if t.amount > 0:
                borrowed[engine.loan_names[t.description]] += t.amount
            else:
                loan = engine.loan_names[t.description]
                paid[loan] -= t.amount
                last_paid[loan] = t.date.date()
                emi_year[t.year] -= t.amount
    sold_q: Counter[str] = Counter()
    for m, v in sells.items():
        sold_q[quarter_of(m)] += v
    sales = [{"quarter": q, "sold": round(v, 2), **{k: round(folk["flows"][k].get(q, 0.0), 2) for k in ("repaid", "lent", "returned")}, "top": {k: folk["largest"].get((k, q)) for k in ("repaid", "lent")}} for q, v in sorted(sold_q.items()) if v >= engine.profile.scaled(10000)]
    interest = {k: round(paid[k] - borrowed[k], 2) for k in borrowed if paid[k] > borrowed[k] and (as_of - last_paid[k]).days > 90}

    emis, lending, cfp = build_emi_outlook(engine), build_lending_outlook(engine), build_cfp_advisory(engine)["kpis"]
    land = [h for h in holdings if h["kind"] == "Land" and h["inside"] > 0]
    land_loans = [x for x in emis["active"] if kinds.get(x["asset"] or "") == "Land"]
    land_emi = sum(x["emi"] for x in land_loans)
    inside: Counter[str] = Counter()
    for h in holdings:
        inside[h["kind"]] += h["inside"]
    total_inside = sum(inside.values())
    waiting = []
    for h in holdings:
        if h["kind"] == WAITING:
            rows, a = [t for t in txns if label_of(t, engine.profile)[0] == h["name"] and t.amount < 0], loans.get(h["name"], {})
            waiting.append({
                "name": h["name"], "to": Counter(t.payee for t in rows).most_common(1)[0][0], "put": h["put"], "payments": len(rows), "first": h["first"], "last": h["last"],
                "emi": a.get("emi", 0.0), "emis_paid": a.get("emis_paid", 0.0),
                "shared_by": [p["person"] for p in folk["people"] if any(shared_words(x["what"], h["name"], engine.profile) for x in p["passed"])],
            })
    floor = engine.profile.scaled(5000)
    people = [p for p in folk["people"] if abs(p["balance"]) >= floor or p["plan"] or any(x["last"][:7] >= months[-12] for x in p["passed"])]
    income, emi_share = cfp["avg_mo_income"], emis.get("share_of_income_pct", 0.0)
    known = [h for h in holdings if h["rate"] is not None and not h["check"]]
    pooled = xirr([f for h in known for f in flows[h["name"]]] + [(as_of, h["inside"]) for h in known if h["value_now"]])
    fund_put = sum(h["put"] for h in holdings if h["kind"] == "Market funds")
    sold_recent = sum(sells[m] for m in window)
    # For the spread, something that was never handed over still counts as what it was meant to be.
    meant: Counter[str] = Counter()
    for h in holdings:
        meant[kinds[h["name"]]] += h["inside"]
    top_kind, top_amount = meant.most_common(1)[0]

    def clamp(x: float) -> int:
        return round(max(0.0, min(100.0, x)))

    habits = [
        {"name": "Cushion first", "score": clamp(cfp["runway_months"] / 3 * 100), "formula": "Cash as a share of three months of needs", "evidence": f"Cash covers {cfp['runway_months']:.1f} months."},
        {"name": "Regular buying", "score": clamp(regular / len(window) * 100), "formula": "Months with a fund purchase in the last 24", "evidence": f"{regular} of {len(window)} months."},
        {"name": "Staying invested", "score": clamp(100 - sold_recent / fund_put * 100) if fund_put else 0, "formula": "100 minus the fund sales of the last 24 months as a share of all money ever put into funds", "evidence": f"{fm(sold_recent)} sold in {len(window)} months."},
        {"name": "Spread", "score": clamp(100 - max(0.0, top_amount / total_inside * 100 - spread) / max(1, 100 - spread) * 100) if total_inside else 0, "formula": f"Full marks while no kind holds more than {spread:g}% of the money still inside", "evidence": f"{top_kind} holds {top_amount / total_inside * 100:.0f}%, by what you paid." if total_inside else "Nothing is invested."},
        {"name": "Free of loans", "score": clamp(100 - emi_share / 40 * 100), "formula": "0 when EMIs reach 40% of income", "evidence": f"EMIs take {emi_share:.0f}% of income."},
    ]
    if pooled is not None:
        habits.append({"name": "Results", "score": clamp(50 + (pooled - benchmark) * 10), "formula": f"50 for the same return as a {benchmark:.0f}% deposit, and 10 more or less for each percent", "evidence": f"{pooled:.1f}% a year on what is known."})
    years = range(int(months[0][:4]), as_of.year + 1)
    d: dict[str, Any] = {
        "available": True, "as_of": as_of.isoformat(), "holdings": holdings, "colors": COLORS, "benchmark": benchmark, "spread": spread, "habits": habits, "pooled_rate": pooled,
        "put": round(sum(h["put"] for h in holdings), 2), "financed": round(sum(financed.values()), 2), "owed": round(sum(h["loan"]["left"] for h in holdings if h["loan"]), 2),
        "missing": [{"name": h["name"], "loans": h["loan"]["loans"], "amount": h["loan"]["missing"]} for h in holdings if h["loan"] and h["loan"]["missing"] is not None], "back": round(sum(h["back"] for h in holdings), 2), "total_inside": round(total_inside, 2),
        "inside": [{"kind": k, "amount": round(v, 2), "color": COLORS[k]} for k, v in inside.most_common() if v > 0],
        "years": [{"year": y, "in": {k: round(v, 2) for k, v in by_year[y]["in"].items()}, "out": {k: round(v, 2) for k, v in by_year[y]["out"].items()}} for y in years],
        "pulse": [{"ym": m, "bought": round(buys[m], 2), "sold": round(sells[m], 2)} for m in fund_months], "sales": sales,
        "sip": {"now": round(current, 2), "peak": round(yearly.get(best_year, 0.0), 2), "peak_year": best_year, "regular": regular, "window": len(window)},
        "shares": [{"year": y, "emis": round(emi_year[y] / income_year[y] * 100, 1), "invested": round((sum(by_year[y]["in"].values()) - by_year[y]["in"][BANK]) / income_year[y] * 100, 1)} for y in years if income_year[y] > 0],
        "people": [{**p, "passed": [x for x in p["passed"] if x["last"][:7] >= months[-12]]} for p in people[:12]],
        "waiting": waiting,
        "lending": {"outstanding": lending.get("outstanding", 0.0), "expected": lending.get("expected_12m", 0.0), "top": (lending.get("people") or [None])[0]},
        "interest": {"total": round(sum(interest.values()), 2), "loans": [{"name": k, "amount": v} for k, v in sorted(interest.items(), key=lambda x: -x[1])]},
        "land": {"inside": round(sum(h["inside"] for h in land), 2), "emi": round(land_emi, 2), "share": round(land_emi / income * 100, 1) if income else 0.0, "names": [h["name"] for h in land], "loans": land_loans},
        "funds": len(funds), "cash": cfp["liquid_cash"], "card": cfp["cc_debt"], "needs": cfp["avg_mo_essential"], "active_loans": emis["active"], "emi_share": emi_share,
    }
    d["mistakes"], d["wins"], d["steps"], d["path"] = _mistakes(engine, d), _wins(engine, d), _steps(engine, d), _path(d, as_of)
    return d


def join_words(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}" if parts else ""


def _worst_sale(d: dict[str, Any]) -> dict[str, Any] | None:
    return max((s for s in d["sales"] if s["lent"] + s["repaid"] > s["sold"] * 0.3), key=lambda s: s["sold"], default=None)


def _where_it_went(d: dict[str, Any], fm: Any) -> tuple[dict[str, Any] | None, str, list[str]]:
    """(largest sale, title, sentences) with the two uses that the records show for the same quarter."""
    s = _worst_sale(d)
    if not s:
        return None, "", []
    used = [k for k in ("repaid", "lent") if s[k] > s["sold"] * 0.3]
    words = {"repaid": "went back to people you had borrowed from", "lent": "was newly lent to people"}
    lines = []
    for k in used:
        amount, who, note = s["top"][k]
        lines.append(f"{fm(s[k])} {words[k]}, most of it to {who}: {fm(amount)}{f' ({chr(34)}{note}{chr(34)})' if note else ''}.")
    title = {("repaid",): "Funds were sold to pay back borrowed money", ("lent",): "Funds were sold while money was lent out"}.get(tuple(used), "Funds were sold to pay back borrowed money and to help others")
    return s, title, lines


def _planned(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in d["people"] if p["plan"]]


def _unplanned(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in d["people"] if p["balance"] > 0 and not p["plan"]]


def _open_deposit(d: dict[str, Any]) -> dict[str, Any] | None:
    as_of = date.fromisoformat(d["as_of"])
    return next((h for h in d["holdings"] if h["kind"] == "Bank deposits" and h["status"] == "Still inside" and (as_of - date.fromisoformat(h["last"])).days > 365), None)


def _wins(engine: BudgetEngine, d: dict[str, Any]) -> list[str]:
    fm = engine.profile.format_money
    good = sorted((h for h in d["holdings"] if h["rate"] is not None and h["rate"] > d["benchmark"]), key=lambda h: -h["gain"])[:3]
    out = [f"{h['name']}: {fm(h['put'])} in, {fm(h['back'])} back{'' if h['status'] == 'Finished' else ' so far'}. That is {'at least ' if h['status'] == 'At least' else ''}{h['rate']:.0f}% a year{', which is unusually high, so check that every payment is recorded' if h['check'] else ''}." for h in good]
    run = best = 0
    for p in d["pulse"]:
        run = run + 1 if p["bought"] > 0 else 0
        best = max(best, run)
    for p in _planned(d):
        out.append(f"{p['person']} pays back about {fm(p['plan']['monthly'])} every month. You helped, and the help is coming back.")
    for p in d["people"]:
        if p["passed"]:
            out.append(f"What you paid for {p['person']} came back: " + ", ".join(f"{x['what']} {fm(x['back'])} of {fm(x['paid'])}" for x in p["passed"][:3]) + ".")
    if best >= 12:
        out.append(f"You once bought funds in {best} months in a row. The discipline is there, and it can come back.")
    return out


def _mistakes(engine: BudgetEngine, d: dict[str, Any]) -> list[dict[str, str]]:
    fm, scaled = engine.profile.format_money, engine.profile.scaled
    out: list[dict[str, str]] = []

    def add(weight: str, title: str, evidence: str, cost: str, fix: str) -> None:
        out.append({"weight": weight, "title": title, "evidence": evidence, "cost": cost, "fix": fix})

    sip = d["sip"]
    sale, title, lines = _where_it_went(d, fm)
    for w in d["waiting"]:
        loan = f" The loan for it takes {fm(w['emi'])} a month, and {fm(w['emis_paid'])} went to the bank already." if w["emi"] else ""
        add("High", f"{w['name']}: paid, but never handed over", f"{fm(w['put'])} went to {w['to']} in {w['payments']} payments from {w['first']} to {w['last']}.{loan}", f"{fm(w['put'])} is at risk until it is registered in your name or paid back.", "Pay the full price only against registered papers. Until then pay a small advance, with a written date and a refund clause.")
    if sale:
        add("High", title, f"{sale['quarter']}: {fm(sale['sold'])} of funds sold. " + " ".join(lines),
            f"About {fm(sale['sold'] * (1.1 ** 10 - 1))} of growth in 10 years, if funds earn 10% a year.", ("Money borrowed for a purchase belongs to its price. Before you buy, plan how you will pay it back without selling your funds." if "pay back" in title else "Never sell an investment to lend. If this month's money cannot cover it, the answer is no."))
    for p in _planned(d):
        add("On track", f"Large help for {p['person']}, now being paid back", f"{fm(p['balance'])} is open by your records" + (f", and {fm(p['cleared'])} of what you gave cleared debts" if p["cleared"] > scaled(10000) else "") + f". About {fm(p['plan']['monthly'])} comes back every month, so it ends around {p['plan']['clear_by']}.",
            f"About {fm(p['balance'] * d['benchmark'] / 100)} a year in lost deposit interest, falling every month.", "Keep the instalments going, and lend nothing on top until the balance is zero." + (f" In the last 12 months {fm(p['lent_12m'])} of new money went out." if p["lent_12m"] > scaled(5000) else ""))
    loose = [p for p in _unplanned(d) if p["balance"] > scaled(50000)]
    if loose:
        add("Medium", "Money lent without a repayment plan", "; ".join(f"{p['person']} {fm(p['balance'])}" for p in loose[:3]) + " by your records." + "".join(f" {x['person']}'s entries also name {p['person']}, so one instalment may be meant for both." for p in loose[:3] for x in _planned(d) if p["person"] in x["linked"]), f"About {fm(sum(p['balance'] for p in loose) * d['benchmark'] / 100)} a year in lost deposit interest, and part may never return.", "Agree a small monthly amount, as you did with others." if _planned(d) else "Agree written monthly repayments. Lend nothing new until the cushion is full.")
    if d["land"]["share"] > 15:
        add("High", "Land bought on loans", f"EMIs for land take {fm(d['land']['emi'])} a month, {d['land']['share']:.0f}% of income." + "".join(f" {x['loan']}: of {fm(x['paid'])} in EMIs so far, {fm(x['interest_paid'])} was interest." for x in d["land"]["loans"][:2] if x["interest_paid"] is not None),
            "Land pays no income, and the EMI leaves little room for anything else.", "Get today's value, loan balance, and interest rate for each. If one does not beat its loan rate, plan to sell it and close the loan.")
    business = next((h for h in d["holdings"] if h["kind"] == "Family business" and h["status"] == "Still inside" and h["inside"] > scaled(100000)), None)
    if business:
        add("High", "A family business without a recorded return", f"{business['name']}: {fm(business['put'])} went in up to {business['last']}. {fm(business['back']) if business['back'] else 'Nothing'} came back in your records.",
            f"{fm(business['inside'])}, unless it was repaid outside this ledger.", "If it was help for family, call it that and let it go. Next time agree the amount, the purpose, and an end date first.")
    if d["cash"] < d["needs"]:
        add("High", "Investing without a cushion", f"Cash of {fm(d['cash'])} covers {d['cash'] / d['needs'] * 30:.0f} days of needs.", "Every surprise becomes a card bill, a loan, or a sale at a bad moment.", f"Build one month of needs ({fm(d['needs'])}) before the next investment.")
    if sip["peak"] > 2 * sip["now"] and sip["regular"] < sip["window"] / 2:
        add("Medium", "Regular buying stopped", f"From {fm(sip['peak'])} a month in {sip['peak_year']} to {fm(sip['now'])} now. You bought in {sip['regular']} of the last {sip['window']} months.", "Time is the one thing you cannot buy later.", "Restart small and automatic once the month balances. The habit matters more than the amount.")
    if d["interest"]["total"] > scaled(20000):
        add("Medium", "Borrowing again and again", "More repaid than borrowed: " + "; ".join(f"{x['name']} {fm(x['amount'])}" for x in d["interest"]["loans"][:3]) + ".", f"{fm(d['interest']['total'])} of interest on finished loans.", "The cushion replaces these loans. Before a new one, compare its rate with what your investments earn.")
    hole = _open_deposit(d)
    if hole:
        add("Check now", "A deposit without a recorded return", f"{hole['name']}: {fm(hole['inside'])} has not come back in your records. The last entry is from {hole['last']}.", f"Up to {fm(hole['inside'])}, if it was forgotten.", "Call the bank and check the maturity date. If it is there, use it for the card and the cushion.")
    policy = next((h for h in d["holdings"] if h["kind"] == "Life insurance" and h["put"] > scaled(100000)), None)
    if policy:
        add("Low", "Insurance used as an investment", f"{policy['name']}: {fm(policy['put'])} paid and {fm(policy['back'])} received so far.", "Such policies often return less than a deposit. Your ledger does not know the maturity value.", "Ask for the surrender, paid-up, and maturity values. Compare first, and stop nothing before your cover is safe.")
    if d["funds"] > 5:
        add("Low", "Too many small funds", f"You bought {d['funds']} different funds.", "Funds of the same kind hold the same shares. They add work, not safety.", "Two or three broad funds are enough.")
    order = ("High", "Check now", "Medium", "On track", "Low")
    return sorted(out, key=lambda m: order.index(m["weight"]))


def _steps(engine: BudgetEngine, d: dict[str, Any]) -> list[dict[str, str]]:
    fm = engine.profile.format_money
    steps: list[dict[str, str]] = []

    def add(when: str, title: str, why: str, do: str) -> None:
        steps.append({"when": when, "title": title, "why": why, "do": do})

    hole, loose = _open_deposit(d), _unplanned(d)[:1]
    owe = [p for p in d["people"] if p["balance"] < -engine.profile.scaled(10000)]
    for w in d["waiting"]:
        limit = " In India such claims usually have a time limit of three years, so do not wait." if engine.profile.currency_code == "INR" else " Such claims have a time limit, so do not wait."
        add("This week", f"Secure {w['name']}: the papers or the money", f"You paid {w['to']} {fm(w['put'])} and have not received it. The last payment was on {w['last']}." + (f" It still costs you {fm(w['emi'])} a month." if w["emi"] else ""),
            f"Collect the agreement, receipts, and bank statements for all {w['payments']} payments. Ask {w['to']} for a written date for registration or for the refund, and pay nothing more until then. Show everything to a property lawyer this month." + limit + (f" {' and '.join(w['shared_by'])} shares the EMI, so decide together." if w["shared_by"] else ""))
    if hole:
        add("This week", "Find the missing deposit", f"{fm(hole['inside'])} in {hole['name']} has no return in your records since {hole['last']}.", "Call the bank. If it is still there, use it for the card and the cushion when it matures.")
    if d["lending"]["outstanding"] > 0:
        add("This week", "Close the door for new loans to people", f"{fm(d['lending']['outstanding'])} is still out.", "Say: \"I promised myself not to lend until my own reserve is full.\" You need no other reason.")
    if d["card"] > 0:
        add("This month", "Clear the card", f"{fm(d['card'])} is due. No investment reliably earns what a card charges.", "Pay it in full, then let the bank pay it in full every month.")
    for p in _planned(d):
        year = p["plan"]["monthly"] * min(12, p["plan"]["months_left"])
        add("This month", f"Give {p['person']}'s instalment a job", f"About {fm(p['plan']['monthly'])} arrives every month. In 12 months that is {fm(year)}, or {year / d['needs']:.1f} months of needs." if d["needs"] else f"About {fm(p['plan']['monthly'])} arrives every month.", "Move it to your cushion on the day it arrives. Once a year, write down the open balance together, so that it stays clear and friendly.")
    if loose and loose[0]["balance"] > engine.profile.scaled(10000):
        p = loose[0]
        shared = next((x["person"] for x in _planned(d) if p["person"] in x["linked"]), None)
        if shared:
            add("This month", f"Ask what {shared}'s instalment covers", f"{fm(p['balance'])} is also open with {p['person']}, and the entries for {shared} name {p['person']} too.", "Agree together whether the instalment is for both. If it is, add the two balances and note one end date.")
        else:
            add("This month", f"Agree a small instalment with {p['person']}", f"{fm(p['balance'])} is open by your records, and no regular instalment shows.", f"Compare your notes first. Then agree a fixed sum, for example {fm(p['balance'] / 36)} a month for three years.")
    if owe:
        add("Next 3 months", "Settle what you owe in the family", "By your records you owe " + ", ".join(f"{p['person']} {fm(-p['balance'])}" for p in owe[:3]) + ". Gifts or missing entries can change this.", "Agree the figure with each of them and write it down. Pay it back after the cushion and before new investments.")
    if d["land"]["emi"]:
        add("This month", "Put the land on one page", f"It costs {fm(d['land']['emi'])} a month, {d['land']['share']:.0f}% of income.", "Write down for each property: value today, loan balance, interest rate, years left. Ask the lender for a lower rate. Have the papers checked by a lawyer before any sale.")
    if d["cash"] < d["needs"]:
        add("Next 3 months", "One month of needs in cash", f"You hold {fm(d['cash'])} and need {fm(d['needs'])} a month.", "Send every repayment, bonus, and matured deposit here first. After that, grow it to three months.")
    elif d["cash"] < 3 * d["needs"]:
        add("Next 12 months", "Grow the cushion to three months", f"You hold {fm(d['cash'])}, which covers {d['cash'] / d['needs']:.1f} months. Three months are {fm(3 * d['needs'])}.", "Keep adding a fixed amount on salary day. Use it only for real emergencies.")
    if d["sip"]["regular"] >= d["sip"]["window"] * 0.8:
        add("Next 12 months", "Keep buying every month", f"You bought in {d['sip']['regular']} of the last {d['sip']['window']} months. That habit is worth more than any single choice.", "Raise the amount a little whenever a loan ends or your income grows.")
    else:
        add("Next 12 months", "Restart buying, small and automatic", f"You managed {fm(d['sip']['peak'])} a month in {d['sip']['peak_year']}." if d["sip"]["peak"] else "Regular buying beats good timing.", f"When the month balances, start with {fm(engine.profile.scaled(2000))} in one broad fund on salary day. Raise it only when a loan ends.")
    ends = sorted((x for x in d["active_loans"] if x["latest_end"]), key=lambda x: x["latest_end"])
    if ends:
        add("Next 12 months", "Promise every finished EMI to yourself", f"{ends[0]['loan']} should end around {ends[0]['latest_end']} and frees {fm(ends[0]['emi'])} a month.", "Set up the transfer to the cushion or the fund in the week the loan ends.")
    add("Always", "One rule for selling", "Funds were used as a wallet. A rule protects them better than willpower." if d["sales"] else "A rule works better than willpower.", "Sell only for a goal you wrote down before, or for a real emergency. Wait 30 days for everything else.")
    order = ("This week", "This month", "Next 3 months", "Next 12 months", "Always")
    return sorted(steps, key=lambda s: order.index(s["when"]))


def _path(d: dict[str, Any], as_of: date) -> dict[str, Any]:
    """Ten years of two habits: buying as in the last 12 months, or putting each finished EMI to work. Illustration only."""
    ends = sorted(({"loan": x["loan"], "end": x["latest_end"], "emi": x["emi"]} for x in d["active_loans"] if x["latest_end"]), key=lambda x: x["end"])

    def grow(plan: bool, rate: float) -> list[float]:
        total, out, monthly = 0.0, [0.0], (1 + rate) ** (1 / 12) - 1
        for i in range(1, 121):
            y, m = divmod(as_of.year * 12 + as_of.month - 1 + i, 12)
            total = total * (1 + monthly) + (sum(x["emi"] for x in ends if f"{y}-{m + 1:02d}" > x["end"]) if plan else d["sip"]["now"])
            if i % 12 == 0:
                out.append(round(total, 2))
        return out

    return {
        "years": [as_of.year + i for i in range(11)], "now": grow(False, 0.10), "plan": grow(True, 0.10), "low": grow(True, 0.06), "high": grow(True, 0.12),
        "ends": ends, "unknown": [x["loan"] for x in d["active_loans"] if not x["latest_end"]],
    }


class InvestingNotes:
    """Adviser's notes for the page. `self.e` and `self.fm` come from _PanelNotes."""

    e: BudgetEngine
    fm: Any

    def _inv(self) -> dict[str, Any] | None:
        d = build_investing(self.e)
        return d if d["available"] else None

    def n_inv_kpis(self) -> Note | None:
        d = self._inv()
        if not d:
            return None
        if d["pooled_rate"] is None or d["pooled_rate"] < d["benchmark"]:
            return "What can be measured earned less than a plain deposit, or cannot be measured yet.", "Enter today's values in Settings, under Investments, then decide what to keep."
        land = " Land, the largest part, has no known value yet." if d["inside"] and d["inside"][0]["kind"] == "Land" else ""
        if d["waiting"]:
            w = d["waiting"][0]
            return f"{self.fm(w['put'])} for {w['name']} is paid but not received. What can be measured earned {d['pooled_rate']:.0f}% a year, so your choices were not the main problem. Missing security was.", "Secure the property or the money first. Then repair in this order: cushion, card, loans, investing."
        return f"The part that can be measured earned {d['pooled_rate']:.0f}% a year, so your choices were not the main problem. Cash, loans, and money lent out were.{land}", "Repair in this order: cushion, card, loans, then investing."

    def d_inv_kpis(self) -> str | None:
        d = self._inv()
        return d and f"{self.fm(d['put'])} went in over the years and {self.fm(d['back'])} came back. {self.fm(d['total_inside'])} is still inside, counted at the price you paid unless you entered today's value." + (f" Bank loans paid {self.fm(d['financed'])} of what went in." if d["financed"] else "") + (f" {self.fm(d['owed'])} is still owed on loans for it; the EMIs are on the Loans page." if d["owed"] else "")

    def n_inv_verdict(self) -> Note | None:
        d = self._inv()
        high = [m for m in d["mistakes"] if m["weight"] == "High"] if d else []
        return (f"{len(high)} decision{'s' if len(high) != 1 else ''} did most of the damage, starting with this one: \"{high[0]['title']}\".", "Fix the ones marked High. The others will hardly matter after that.") if high else None

    def d_inv_verdict(self) -> str | None:
        d = self._inv()
        return d and f"Costs that can be counted: {self.fm(d['interest']['total'])} of interest on finished loans, and about {self.fm(d['lending']['outstanding'] * d['benchmark'] / 100)} a year that lent money does not earn."

    def n_chart_inv_years(self) -> Note | None:
        d = self._inv()
        if not d:
            return None
        top, out = (max(d["years"], key=lambda y, k=k: sum(y[k].values())) for k in ("in", "out"))
        return f"The largest year was {top['year']} with {self.fm(sum(top['in'].values()))} put in. The most came out in {out['year']}: {self.fm(sum(out['out'].values()))}.", "Aim for bars of similar height. A single tall year is usually one big decision."

    def d_chart_inv_years(self) -> str | None:
        d = self._inv()
        return d and "Put in and taken out: " + "; ".join(f"{y['year']} {self.fm(sum(y['in'].values()))} and {self.fm(sum(y['out'].values()))}" for y in d["years"][-3:]) + "."

    def n_chart_inv_returns(self) -> Note | None:
        d = self._inv()
        known = sorted((h for h in d["holdings"] if h["rate"] is not None and not h["check"]), key=lambda h: -h["rate"]) if d else []
        return (f"Best known result: {known[0]['name']} with {known[0]['rate']:.0f}% a year. Weakest: {known[-1]['name']} with {known[-1]['rate']:.0f}%.", "Enter today's value for what is still inside in Settings, under Investments. Only then is this comparison complete.") if len(known) > 1 else None

    def d_chart_inv_returns(self) -> str | None:
        d = self._inv()
        known = [h for h in d["holdings"] if h["against_deposit"] is not None][:5] if d else []
        return f"Money more or less than a {d['benchmark']:.0f}% deposit would have given: " + "; ".join(f"{h['name']} {'+' if h['against_deposit'] > 0 else ''}{self.fm(h['against_deposit'])}" for h in known) + "." if known else None

    def n_chart_inv_mix(self) -> Note | None:
        d = self._inv()
        top = d["inside"][0] if d and d["inside"] else None
        return top and (f"{top['kind']} holds {top['amount'] / d['total_inside'] * 100:.0f}% of the money that is still inside.", f"Put new money anywhere but there until no single kind holds more than about {d['spread']:g}%.")

    def d_chart_inv_mix(self) -> str | None:
        d = self._inv()
        return "Still inside: " + "; ".join(f"{x['kind']} {self.fm(x['amount'])}" for x in d["inside"][:5]) + ". Funds you still hold count only after you enter their value." + (f" On loans for them you still owe {self.fm(d['owed'])}, which is not subtracted here." if d["owed"] else "") if d and d["inside"] else None

    def n_chart_inv_pulse(self) -> Note | None:
        d = self._inv()
        return (f"Fund purchases went from {self.fm(d['sip']['peak'])} a month in {d['sip']['peak_year']} to {self.fm(d['sip']['now'])} in the last 12 months.", "Restart with an amount so small that no month can stop it.") if d and d["pulse"] else None

    def d_chart_inv_pulse(self) -> str | None:
        d = self._inv()
        top = sorted((p for p in d["pulse"] if p["sold"]), key=lambda p: -p["sold"])[:3] if d else []
        return "Largest sales: " + "; ".join(f"{p['ym']} {self.fm(p['sold'])}" for p in top) + ". Switches between funds on the same day are left out." if top else None

    def n_chart_inv_sales(self) -> Note | None:
        d = self._inv()
        s = _worst_sale(d) if d else None
        lines = _where_it_went(d, self.fm)[2] if d else []
        return s and (f"In {s['quarter']} you sold {self.fm(s['sold'])} of funds. In the same three months {lines[0]}", "Before the next purchase or promise, write down where the money to repay it will come from.")

    def d_chart_inv_sales(self) -> str | None:
        d = self._inv()
        s = _worst_sale(d) if d else None
        more = _where_it_went(d, self.fm)[2][1:] if d else []
        return s and " ".join([*more, f"People returned {self.fm(s['returned'])} in that quarter.", "Payments that you only passed on for somebody are left out."])

    def n_chart_inv_people(self) -> Note | None:
        d = self._inv()
        p = _planned(d)[:1] if d else []
        if p:
            return f"{p[0]['person']} pays back about {self.fm(p[0]['plan']['monthly'])} a month. {self.fm(p[0]['balance'])} is open, so it ends around {p[0]['plan']['clear_by']}.", "Protect this plan. A new loan on top moves the end further away."
        top = _unplanned(d)[:1] if d else []
        return (f"{top[0]['person']} has the largest open balance: {self.fm(top[0]['balance'])}.", "Agree a small monthly amount, so that the line starts to fall.") if top else None

    def d_chart_inv_people(self) -> str | None:
        d = self._inv()
        rows = d["people"][:5] if d else []
        return "Open by your records: " + "; ".join(f"{p['person']} {'owes you' if p['balance'] > 0 else 'you owe'} {self.fm(abs(p['balance']))}" for p in rows) + "." if rows else None

    def n_table_inv_people(self) -> Note | None:
        d = self._inv()
        passed = [(p["person"], x) for p in d["people"] for x in p["passed"]] if d else []
        if passed:
            who, x = max(passed, key=lambda y: y[1]["paid"])
            return f"Not everything you pay for others is a loan. For {who} you paid {self.fm(x['paid'])} for \"{x['what']}\", and {self.fm(x['back'])} came back.", "Keep writing the same note on both sides. That is what makes these payments easy to tell apart."
        return ("No payment that you only passed on for somebody was found in the last 12 months.", "Write the same note when you pay and when it comes back. Then it is not mistaken for a loan.") if d and d["people"] else None

    def d_table_inv_people(self) -> str | None:
        d = self._inv()
        new = [p for p in d["people"] if p["lent_12m"] > 0] if d else []
        return "New money lent in the last 12 months: " + "; ".join(f"{p['person']} {self.fm(p['lent_12m'])}" for p in sorted(new, key=lambda p: -p["lent_12m"])[:4]) + "." if new else ("No new money was lent in the last 12 months." if d and d["people"] else None)

    def n_chart_inv_habits(self) -> Note | None:
        d = self._inv()
        if not d:
            return None
        low, high = min(d["habits"], key=lambda h: h["score"]), max(d["habits"], key=lambda h: h["score"])
        return f"Strongest: {high['name'].lower()} ({high['score']}). Weakest: {low['name'].lower()} ({low['score']}).", "Raise the weakest one first. The others depend on it."

    def d_chart_inv_habits(self) -> str | None:
        d = self._inv()
        return d and " ".join(f"{h['name']}: {h['evidence']}" for h in d["habits"])

    def n_chart_inv_lenders(self) -> Note | None:
        d = self._inv()
        last = d["shares"][-1] if d and d["shares"] else None
        return last and (f"In {last['year']} lenders received {last['emis']:.0f}% of your income and your own future {last['invested']:.0f}%.", "Turn this around loan by loan. Do not start a new one before an old one ends.")

    def d_chart_inv_lenders(self) -> str | None:
        d = self._inv()
        best = max(d["shares"], key=lambda s: s["invested"] - s["emis"]) if d and d["shares"] else None
        return best and f"The year most in your favour was {best['year']}: {best['invested']:.0f}% invested and {best['emis']:.0f}% to lenders. More than 100% means that loans or older savings paid for it."

    def n_table_inv_holdings(self) -> Note | None:
        d = self._inv()
        unknown = [h for h in d["holdings"] if h["status"] == "Still inside" and h["inside"] > 0] if d else []
        if d and d["missing"]:
            m = d["missing"][0]
            return f"The price of {m['name']} is not complete: what the bank paid{' (about ' + self.fm(m['amount']) + ')' if m['amount'] else ''} is not in your records.", f"Add two entries for the day of the purchase, in the same account: the money received from {join_words(m['loans'])}, and the same amount paid for {m['name']}. No balance changes."
        if d and d["waiting"]:
            w = d["waiting"][0]
            return f"{w['name']} is not yours yet: {self.fm(w['put'])} is paid and nothing was handed over.", "Remove the tick in Settings, under Investments, on the day it is registered in your name. Then enter its value."
        return (f"{len(unknown)} investments have no known value today. The largest is {unknown[0]['name']} with {self.fm(unknown[0]['inside'])} paid.", "Ask for the current value of the three largest and enter the full price in Settings, under Investments.") if unknown else None

    def d_table_inv_holdings(self) -> str | None:
        d = self._inv()
        if not d:
            return None
        check = [h["name"] for h in d["holdings"] if h["check"]]
        return "Still inside means that less came back than was put in. At least means that you already received more than you paid, and what you still hold comes on top." + (f" Check the records of {' and '.join(check)}: the return is unusually high. A missing payment, a partner's share, or a large price rise can be the reason. {'They are' if len(check) > 1 else 'It is'} left out of the total." if check else "")

    def n_table_inv_mistakes(self) -> Note | None:
        d = self._inv()
        return (f"{len(d['mistakes'])} patterns can be improved, and {sum(m['weight'] == 'High' for m in d['mistakes'])} of them matter most.", "Read the last column as rules for the next ten years, not as blame for the last ten.") if d and d["mistakes"] else None

    def d_table_inv_mistakes(self) -> str | None:
        return "Each row is based on your records. Growth figures are illustrations, because nobody knows future returns." if self._inv() else None

    def n_chart_inv_path(self) -> Note | None:
        d = self._inv()
        p = d["path"] if d else None
        return (f"If every finished EMI goes into investments, about {self.fm(p['plan'][-1])} could be there in {p['years'][-1]}. With today's habit it would be {self.fm(p['now'][-1])}.", "This works only when the month balances without borrowing. Close the monthly gap first.") if p and p["ends"] else None

    def d_chart_inv_path(self) -> str | None:
        d = self._inv()
        p = d["path"] if d else None
        if not p or not p["ends"]:
            return None
        unknown = f" The end of {' and '.join(p['unknown'])} is unknown, so it is not included." if p["unknown"] else ""
        return "Loans that end: " + "; ".join(f"{x['loan']} around {x['end']} ({self.fm(x['emi'])} a month)" for x in p["ends"]) + f". The line assumes 10% a year and the band 6% to 12%.{unknown}"

    def n_inv_steps(self) -> Note | None:
        d = self._inv()
        return d and (f"Start here: {d['steps'][0]['title']}.", "Follow the order. Each step pays for the next one.")

    def d_inv_steps(self) -> str | None:
        return "General guidance from your ledger. For tax, property, or a large sale, ask a registered adviser who charges a fee and sells no products." if self._inv() else None
