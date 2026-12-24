"""Goal planner: how to reach an amount in a number of years, by cutting what can be cut and using loans that end.

Every figure is a condition of the ledger and the goal in the profile. The plan never touches loans, health, insurance,
taxes, or contracts. For the rest, the ledger decides: a level that the user already lived on for a whole year is possible
again. Cuts start with luxuries and reach family support last. The result says so when a goal cannot be reached.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from app.analytics import BudgetEngine
from app.assets import build_asset_loans
from app.loans import add_months, month_label, months_between
from app.people import build_people
from app.predictive import build_emi_outlook
from app.profile import GOAL_DEFAULTS, matches_any
from app.recurring import ONE_TIME, build_one_time
from app.rules import cut_key

if TYPE_CHECKING:
    from app.advisor import Note

MAX_YEARS = 40
# How far the plan must be pushed before a group is touched. The smallest and largest cuts are rules (app/rules.py).
CUT_ORDER = {"Luxury": 0.0, "One-time": 0.05, "Wants": 0.15, "Faith and giving": 0.35, "Needs": 0.45, "Family support": 0.55}


def goal_settings(engine: BudgetEngine) -> dict[str, Any]:
    """The saved goal, or a starting point that the user can change."""
    return {**GOAL_DEFAULTS, "target": round(engine.profile.scaled(GOAL_DEFAULTS["target"])), **engine.profile.goal, "limits": engine.profile.cut_limits}


def build_goal(engine: BudgetEngine) -> dict[str, Any]:
    goal = goal_settings(engine)
    return engine.memo(("goal", bool(engine.profile.goal), json.dumps(goal, sort_keys=True)), lambda: _Planner(engine, goal).build())


# ---------- what can be cut ----------
def _facts(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo(("goal_facts", engine.profile.goal.get("one_time_year")), lambda: _read_facts(engine))


def _read_facts(engine: BudgetEngine) -> dict[str, Any]:
    """Monthly cost of every category, its contracts, and the lowest level of a whole year in the last four.

    One-time purchases are not a monthly cost of their category. Together they get one row: what they usually cost in a year.
    """
    profile, done = engine.profile, engine.complete_months()
    recent, window = done[-12:], done[-48:]
    at = {m: i for i, m in enumerate(window)}
    by: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0] * len(window)))
    count: Counter[str] = Counter()
    times: Counter[tuple[str, str]] = Counter()
    income = 0.0
    for t in engine.transactions:
        if t.kind in ("transfer", "loan") or t.ym not in at:
            continue
        if t.ym in recent:
            income += t.earned
        if t.once:
            continue
        if t.ym in recent:
            count[t.category] += t.spend > 0
            times[(t.category, t.counterparty)] += t.spend > 0
        if t.spend:
            by[t.category][t.counterparty][at[t.ym]] += t.spend
    rows, invested = [], 0.0
    for cat, payees in by.items():
        now = sum(sum(v[-12:]) for v in payees.values()) / 12
        if now <= 0 or profile.is_financing(cat):
            continue
        pillar, value = profile.classify_pillar(cat), profile.classify_value(cat, profile.classify_pillar(cat))
        insured = matches_any(cat, profile.value_keywords.get("Security & Future", []))
        if pillar == "Savings" and not insured:
            invested += now
            continue
        fixed, contracts = 0.0, []
        for who, v in payees.items():
            last = v[-12:]
            used = [x for x in last if x > 0]
            # A contract is paid about once a month and hardly changes. Steady shopping comes in several payments.
            if len(used) >= 10 and times[(cat, who)] <= 16 and statistics.pstdev(used) <= 0.1 * statistics.fmean(used):
                fixed += sum(last) / 12
                contracts.append(who)
        flexible = [sum(v[i] for who, v in payees.items() if who not in contracts) for i in range(len(window))]
        why = None
        if insured:
            why = "Insurance protects the family while you save."
        elif value == "Health":
            why = "Health comes before any goal."
        elif profile.has_tag(cat, "obligation"):
            why = "Not decided by you alone. When it ends, enter 100 as the limit."
        elif fixed >= 0.9 * now:
            why = "The same amount every month: a contract or a fixed bill."
        elif now < profile.scaled(500):
            why = "Too small to make a difference."
        group = "Faith and giving" if value in ("Faith & Devotion", "Generosity & Dharma") and pillar != "Luxury" else "Family support" if value == "Family & People" and pillar == "Needs" else pillar
        lowest = None
        if len(window) >= 24:
            ends = range(12, len(window) - 5)  # Years that ended at least half a year ago, so that this is not simply today.
            end = min(ends, key=lambda i: sum(flexible[i - 12:i]))
            lowest = {"monthly": sum(flexible[end - 12:end]) / 12, "ym": window[end - 1], "months_ago": len(window) - end}
        rows.append({
            "category": cat, "pillar": pillar, "group": group, "now": now, "fixed": min(now, fixed), "contracts": contracts, "keep_why": why, "lowest": lowest, "payments": count[cat] / 12,
        })
    pot, asked = build_one_time(engine), engine.profile.goal.get("one_time_year")
    yearly = pot["usual_year"] if asked is None else asked
    if yearly > 0:
        lowest = {"monthly": pot["lowest_year"] / 12, "ym": done[-1], "months_ago": 0} if asked is None and len(pot["years"]) > 1 else None
        rows.append({"category": ONE_TIME, "pillar": "Wants", "group": "One-time", "now": yearly / 12, "fixed": 0.0, "contracts": [], "keep_why": None, "lowest": lowest, "payments": 0.0})
    rows.sort(key=lambda r: -r["now"])
    plans = [{"person": p["person"], "monthly": p["plan"]["monthly"], "months": p["plan"]["months_left"]} for p in build_people(engine)["people"] if p["plan"]]
    totals = engine.net_worth_totals()
    earned: Counter[str] = Counter()
    for t in engine.transactions:
        if t.kind not in ("transfer", "loan"):
            earned[t.ym] += t.earned
    span = min(5, len(done) // 12 - 1)  # Yearly growth of income over up to five years, as a hint for the form.
    then = sum(earned[m] for m in done[-12 * (span + 1):-12 * span]) if span >= 1 else 0.0
    growth = round(((income / then) ** (1 / span) - 1) * 100, 1) if then > 0 and income > 0 else None
    return {"months": done, "income": income / max(1, len(recent)), "one_time": {"usual_year": pot["usual_year"], "last_12m": pot["last_12m"], "share": pot["share"], "own": asked is not None}, "growth": growth, "growth_years": span, "rows": rows, "invested": invested, "people": plans, "cash": max(0.0, totals["assets"]), "card": max(0.0, -totals["liabilities"])}


class _Planner:
    def __init__(self, engine: BudgetEngine, goal: dict[str, Any]) -> None:
        self.e, self.g, self.f = engine, goal, _facts(engine)
        self.fm = engine.profile.format_money
        self.years = int(goal["years"])
        self.start = add_months(engine.transactions[-1].ym, 1) if engine.transactions else ""

    # ---------- inputs of the calculation ----------
    def _cuts(self) -> list[dict[str, Any]]:
        limits, price = self.g["limits"], 1 + self.g["price_rise_pct"] / 100
        out = []
        for r in self.f["rows"]:
            flexible = r["now"] - r["fixed"]
            limit = limits.get(r["category"]) if r["pillar"] != "Savings" else None  # Stopping a policy is a decision of its own.
            most, why, level = 0.0, r["keep_why"], None
            if limit is not None:
                most, why = float(limit), "Your own limit." if limit else "You chose to keep it."
            elif not why:
                low, high = (self.e.profile.rule(cut_key(r["group"], end)) for end in ("low", "high"))
                most, why = low, f"The usual room for {r['group'].lower()}."
                if r["lowest"] and flexible > 0:
                    level = r["lowest"]["monthly"] * price ** (r["lowest"]["months_ago"] / 12 + 0.5)
                    seen = (1 - level / flexible) * 100
                    most = max(low, min(high, seen))
                    if seen > low:
                        why = f"You lived on {self.fm(r['lowest']['monthly'] + r['fixed'])} a month in the year to {month_label(r['lowest']['ym'])}" + ("." if seen <= high else f"; the plan takes at most {high:.0f}%.")
                    else:
                        why = f"You have not lived on much less in four years, so only a small cut of {low:.0f}% is planned." if low else "You have not lived on less in four years."
                if r["category"] == ONE_TIME:
                    why = f"Your cheapest of the last years had {self.fm(r['lowest']['monthly'] * 12)} of them." if r["lowest"] else "What does not come back can wait or be left out."
                    # Whoever wants less of a category also wants fewer one-time purchases of it.
                    asked = sum(part * limits[c] for c, part in self.f["one_time"]["share"].items() if c in limits)
                    if asked > most:
                        most, why = asked, "Your own limits count here too: " + ", ".join(c for c in self.f["one_time"]["share"] if limits.get(c))[:80] + "."
            base = r["now"] if limit is not None else flexible
            out.append({**r, "flexible": base, "most_pct": most, "most": base * most / 100, "why": why, "keep": most <= 0, "own_limit": limit})
        return out

    def _loans(self) -> list[dict[str, Any]]:
        out = []
        for x in build_emi_outlook(self.e)["active"]:
            loan = {k: x[k] for k in ("loan", "emi", "left", "rate", "rate_source", "source", "paid", "tenure", "made", "to_go")}
            for _ in range(months_between(x["last"][:7], self.start) - 1):  # EMIs that are still due before the plan begins.
                if loan["left"]:
                    loan["left"] = max(0.0, loan["left"] * (1 + x["rate"] / 1200) - x["emi"])
            out.append(loan)
        return out

    # ---------- the calculation ----------
    def _run(self, saved: float, years: int | None = None, rate: float | None = None, extra: float = 0.0, loans_first: bool = False) -> dict[str, Any]:
        """Month by month: income minus costs minus EMIs goes into the pot, which grows. saved: monthly cut in today's money."""
        g = self.g
        r = (1 + (g["return_pct"] if rate is None else rate) / 100) ** (1 / 12) - 1
        borrowed = self.e.profile.rule("loan_rate_pct") / 1200  # Money that is missing has to come from somewhere, and that costs interest.
        up, cost = 1 + g["income_growth_pct"] / 100, 1 + g["price_rise_pct"] / 100
        pot, put, interest = g["start"] - max(0.0, self.f["card"] - self.f["cash"]), 0.0, 0.0
        loans = [dict(x) for x in self.loans]
        ended: dict[str, str] = {}
        points, monthly = [], []
        for i in range((years or self.years) * 12):
            ym, y = add_months(self.start, i), i // 12
            emi = 0.0
            for x in loans:
                if x["left"] is None:
                    emi += x["emi"]
                elif x["left"] > 0:
                    due = x["left"] * x["rate"] / 1200
                    pay = min(x["emi"], x["left"] + due)
                    interest += due
                    x["left"] += due - pay
                    emi += pay
                    if x["left"] <= 1:
                        x["left"] = 0.0
                        ended[x["loan"]] = ym
            people = sum(p["monthly"] for p in self.f["people"] if i < p["months"]) if g["count_people"] else 0.0
            flow = self.f["income"] * up ** y + people + extra - (self.living - saved) * cost ** y - self.insured - emi
            pot *= 1 + (r if pot > 0 else borrowed)
            spare = flow
            if loans_first and flow > 0:
                for x in sorted((x for x in loans if x["left"]), key=lambda x: -x["rate"]):
                    part = min(spare, x["left"])
                    x["left"] -= part
                    spare -= part
                    if x["left"] <= 1:
                        x["left"] = 0.0
                        ended[x["loan"]] = ym
            pot += spare
            put += spare
            points.append(pot)
            monthly.append(flow)
        return {"points": points, "monthly": monthly, "final": points[-1], "put": put, "ended": ended, "interest": interest, "left": {x["loan"]: x["left"] or 0.0 for x in loans}}

    def _saved(self, push: float) -> float:
        return sum(self._part(c, push) * c["most"] for c in self.cuts)

    @staticmethod
    def _part(c: dict[str, Any], push: float) -> float:
        begin = CUT_ORDER.get(c["group"], 0.5)
        return max(0.0, min(1.0, (push - begin) / (1 - begin)))

    def _solve(self, reach: Callable[[float], float], goal: float, low: float, high: float) -> float | None:
        """Smallest input for which reach(input) gets to the goal; None when even the highest does not."""
        if reach(high) < goal:
            return None
        if reach(low) >= goal:
            return low
        for _ in range(40):
            mid = (low + high) / 2
            low, high = (low, mid) if reach(mid) >= goal else (mid, high)
        return high

    def build(self) -> dict[str, Any]:
        g, f = self.g, self.f
        base = {"goal": g, "is_set": bool(self.e.profile.goal), "income_now": round(f["income"], 2), "income_growth": f["growth"], "income_growth_years": f["growth_years"]}
        if len(f["months"]) < 12 or f["income"] <= 0:
            return {**base, "available": False, "reason": "A plan needs 12 complete months with income and spending."}
        self.cuts, self.loans = self._cuts(), self._loans()
        self.insured = sum(c["now"] for c in self.cuts if c["pillar"] == "Savings")  # Policies: a fixed premium, so prices do not raise it.
        self.living = sum(c["now"] for c in self.cuts if c["pillar"] != "Savings")
        self.cuts = [c for c in self.cuts if c["now"] >= 1]
        goal = g["target"] * ((1 + g["price_rise_pct"] / 100) ** self.years if g["keep_value"] else 1)
        most = self._saved(1)
        push = self._solve(lambda x: self._run(self._saved(x))["final"], goal, 0.0, 1.0)
        # A plan may never live on new debt, not even for the first years: every month has to pay for itself.
        self.even = self._solve(lambda x: min(self._run(self._saved(x))["monthly"]), 0.0, 0.0, 1.0)
        reachable = push is not None and self.even is not None
        rule = "debt" if reachable and self.even > push else "goal"
        push = max(push, self.even) if reachable else 1.0
        saved = self._saved(push)
        plan, today, best = self._run(saved), self._run(0.0), self._run(most)
        low, high = max(0.0, g["return_pct"] - g["return_range"]), g["return_pct"] + g["return_range"]
        worst, lucky = self._run(saved, rate=low), self._run(saved, rate=high)
        slow = max(0.0, g["income_growth_pct"] - 2)
        self.g = {**g, "income_growth_pct": slow}
        weaker = self._run(saved)["final"]
        self.g = g
        cuts = [self._cut_row(c, push) for c in self.cuts]
        months = [add_months(self.start, i) for i in range(self.years * 12)]
        n = len(months)
        out = {
            **base, "available": True, "goal_amount": round(goal, 2), "start": self.start, "end": months[-1], "reachable": reachable, "rule": rule, "no_debt": self.even is not None, "push": round(push, 3), "insurance": round(self.insured, 2), "invested_now": round(f["invested"], 2),
            "flow_now": round(today["monthly"][0], 2), "saved": round(saved, 2), "most_saved": round(most, 2), "flow_plan": round(plan["monthly"][0], 2), "flow_most": round(best["monthly"][0], 2), "average_plan": round(plan["put"] / n, 2),
            "final": round(plan["final"], 2), "final_low": round(worst["final"], 2), "final_high": round(lucky["final"], 2), "final_today": round(today["final"], 2), "final_most": round(best["final"], 2), "slow_raise": slow, "final_slow": round(weaker, 2), "returns": [low, g["return_pct"], high], "put": round(plan["put"], 2),
            "path": [{"ym": m, "today": round(today["points"][i], 2), "plan": round(plan["points"][i], 2), "low": round(worst["points"][i], 2), "high": round(lucky["points"][i], 2), "most": round(best["points"][i], 2)} for i, m in enumerate(months) if (i + 1) % 3 == 0 or i == 0 or i == n - 1],
            "reached": next((m for i, m in enumerate(months) if plan["points"][i] >= goal), None), "cash": round(f["cash"], 2), "card": round(f["card"], 2), "living": round(self.living, 2), "one_time": f["one_time"], "assets": self._assets(plan), "cuts": cuts,
            "groups": self._groups(cuts), "people": f["people"] if g["count_people"] else [], "emi_now": round(sum(x["emi"] for x in self.loans), 2),
        }
        out["loans"] = self._loan_rows(plan)
        out["bridge"] = self._bridge(out, plan)
        out["heat"] = self._heat(saved, goal)
        out["frontier"] = self._frontier(goal, push)
        out["ways"] = self._ways(goal, most, reachable)
        out["loans_first"] = self._loans_first(saved, plan)
        out["steps"] = self._steps(out)
        out["pages"] = self._pages(out)
        return out

    def _cut_row(self, c: dict[str, Any], push: float) -> dict[str, Any]:
        cut = c["most"] * self._part(c, push)
        left, n = c["now"] - cut, c["payments"]
        if cut < 1:
            how = "Keep as it is." if c["keep"] else "Not needed for this goal."
        elif c["fixed"] >= 1 and c["own_limit"] is None:
            how = f"{self.fm(left - c['fixed'])} a month besides {', '.join(c['contracts'][:2])} ({self.fm(c['fixed'])}, fixed)."
        elif n >= 4:
            how = f"About {n * (1 - cut / c['now']):.0f} instead of {n:.0f} payments a month, or the same number at {self.fm(left / n)} each."
        else:
            how = f"{self.fm(left * 12)} for the whole year instead of {self.fm(c['now'] * 12)}."
        return {
            "category": c["category"], "group": c["group"], "pillar": c["pillar"], "now": round(c["now"], 2), "fixed": round(c["fixed"], 2), "contracts": c["contracts"], "most": round(c["most"], 2), "most_pct": round(c["most_pct"]), "cut": round(cut, 2),
            "cut_pct": round(cut / c["now"] * 100) if c["now"] else 0, "new": round(left, 2), "why": c["why"], "how": how, "keep": c["keep"], "own_limit": c["own_limit"],
        }

    @staticmethod
    def _groups(cuts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for c in cuts:
            out[c["pillar"]][0] += c["now"]
            out[c["pillar"]][1] += c["cut"]
        return [{"pillar": k, "now": round(v[0], 2), "cut": round(v[1], 2)} for k, v in out.items()]

    def _loan_rows(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        return [{
            "loan": x["loan"], "emi": x["emi"], "left": None if x["left"] is None else round(x["left"], 2), "rate": x["rate"], "source": x["source"], "tenure": x["tenure"], "made": x["made"], "to_go": x["to_go"],
            "end": plan["ended"].get(x["loan"]), "months_free": (self.years * 12 - months_between(self.start, plan["ended"][x["loan"]]) - 1) if x["loan"] in plan["ended"] else 0,
        } for x in self.loans]

    def _assets(self, plan: dict[str, Any]) -> list[dict[str, Any]]:
        """What the EMIs of the plan build besides the savings: the part of a property that is paid off by the end."""
        out = []
        for name, a in build_asset_loans(self.e).items():
            now = sum(x["left"] or 0.0 for x in self.loans if x["loan"] in a["loans"])
            if a["known"] and now > 0:
                out.append({"asset": name, "left_now": round(now, 2), "left_end": round(sum(plan["left"].get(x, 0.0) for x in a["loans"]), 2), "builds": round(a["builds"], 2)})
        return out

    def _bridge(self, d: dict[str, Any], plan: dict[str, Any]) -> list[dict[str, Any]]:
        """From what is left today to the monthly saving, in today's money."""
        steps = [{"name": "Left over today", "amount": d["flow_now"], "kind": "start"}]
        cut = sorted((c for c in d["cuts"] if c["cut"] >= 1), key=lambda c: -c["cut"])
        steps += [{"name": c["category"], "amount": c["cut"], "kind": "cut", "category": c["category"]} for c in cut[:8]]
        if len(cut) > 8:
            steps.append({"name": f"{len(cut) - 8} smaller cuts", "amount": round(sum(c["cut"] for c in cut[8:]), 2), "kind": "cut"})
        steps.append({"name": "Saved from the start", "amount": d["flow_plan"], "kind": "total"})
        freed = [x for x in d["loans"] if x["end"]]
        steps += [{"name": f"{x['loan']} ends", "amount": x["emi"], "kind": "loan", "when": x["end"]} for x in sorted(freed, key=lambda x: x["end"])]
        stop = [p for p in d["people"] if p["months"] < self.years * 12]
        steps += [{"name": f"{p['person']} has paid back", "amount": -p["monthly"], "kind": "loan", "when": add_months(self.start, p["months"])} for p in stop]
        if freed or stop:
            steps.append({"name": "Saved after that", "amount": round(d["flow_plan"] + sum(x["emi"] for x in freed) - sum(p["monthly"] for p in stop), 2), "kind": "total"})
        return steps

    def _heat(self, saved: float, goal: float) -> dict[str, Any]:
        years = sorted({y for y in (self.years + k for k in (-6, -4, -3, -2, -1, 0, 1, 2, 3, 5, 7, 10)) if 1 <= y <= MAX_YEARS})
        own = self.g["return_pct"]
        rates = sorted({r for r in (own + k for k in (-6, -4, -2, 0, 2, 4, 6)) if 0 <= r <= 25})
        cells = []
        for r in rates:
            run = self._run(saved, years=max(years), rate=r)["points"]
            for y in years:
                need = self.g["target"] * ((1 + self.g["price_rise_pct"] / 100) ** y if self.g["keep_value"] else 1)
                cells.append({"years": y, "rate": r, "amount": round(run[y * 12 - 1], 2), "pct": round(run[y * 12 - 1] / need * 100, 1)})
        return {"years": years, "rates": rates, "cells": cells}

    def _frontier(self, goal: float, push: float) -> dict[str, Any]:
        """What every further step of doing without brings."""
        points = []
        for i in range(21):
            saved = self._saved(i / 20)
            run = self._run(saved)
            points.append({"push": i / 20, "cut": round(saved, 2), "cut_pct": round(saved / self.living * 100, 1), "final": round(run["final"], 2)})
        half = self._saved(0.5)
        return {"points": points, "plan": {"cut": round(self._saved(push), 2), "cut_pct": round(self._saved(push) / self.living * 100, 1)}, "half": {"cut": round(half, 2)}, "goal": round(goal, 2)}

    def _ways(self, goal: float, most: float, reachable: bool) -> list[dict[str, Any]]:
        """The same goal through something other than cuts: time, return, or income."""
        saved, used = (most / 2, "with half of the possible cuts") if reachable else (most, "with every possible cut")
        if reachable and self._saved(self.even) > saved:
            saved, used = self._saved(self.even), "with just enough cuts to avoid new debt"
        g, out = self.g, []

        def need(y: int) -> float:
            return g["target"] * ((1 + g["price_rise_pct"] / 100) ** y if g["keep_value"] else 1)

        run = self._run(saved, years=MAX_YEARS)["points"]
        y = next((k for k in range(1, MAX_YEARS + 1) if run[k * 12 - 1] >= need(k)), None)
        out.append({"key": "time", "title": "Time", "value": y, "text": f"{y} years instead of {self.years}, {used}." if y and y > self.years else f"{y} years are enough {used}." if y else f"Not within {MAX_YEARS} years {used}."})
        r = self._solve(lambda x: self._run(saved, rate=x)["final"], goal, 0.0, 25.0)
        r = None if r is None else round(r, 1)
        risky = r is not None and r > 12
        out.append({"key": "return", "title": "Return", "value": r, "text": (f"{r:g}% a year instead of {g['return_pct']:g}%, {used}." + (" Nobody can count on that." if risky else "") if r > g["return_pct"] else f"{r:g}% a year is enough {used}.") if r is not None else f"No realistic return is enough {used}."})
        zero, one = self._run(saved)["final"], self._run(saved, extra=1000)["final"]
        more = max(0.0, (goal - zero) / (one - zero) * 1000) if one > zero else None
        out.append({"key": "income", "title": "Income", "value": None if more is None else round(more, 2), "text": f"{self.fm(more)} more a month, {used}." if more else f"No extra income is needed {used}."})
        fair = self._run(saved)["final"]
        out.append({"key": "target", "title": "Target", "value": round(max(0.0, fair), 2), "text": f"{self.fm(max(0.0, fair))} is what {self.years} years bring {used}."})
        return out

    def _loans_first(self, saved: float, plan: dict[str, Any]) -> dict[str, Any] | None:
        """Pay loans off early with the money saved, or put it to work at the expected return?"""
        known = [x for x in self.loans if x["left"]]
        if not known or plan["monthly"][0] <= 0:
            return None
        other = self._run(saved, loans_first=True)
        return {"final": round(other["final"], 2), "difference": round(other["final"] - plan["final"], 2), "interest_saved": round(plan["interest"] - other["interest"], 2), "free": max(other["ended"].values(), default=None), "guess": any(x["source"] == "estimate" or x["rate_source"] == "assumed" for x in known), "unknown": [x["loan"] for x in self.loans if x["left"] is None]}

    # ---------- the solution in words ----------
    def _loud(self, rows: Iterable[dict[str, Any]], key: str = "category") -> list[dict[str, Any]]:
        return [r for r in rows if not matches_any(str(r[key]), self.e.profile.quiet_topics)]

    def _steps(self, d: dict[str, Any]) -> list[dict[str, str]]:
        fm, steps = self.fm, []

        def add(when: str, title: str, why: str, do: str) -> None:
            steps.append({"when": when, "title": title, "why": why, "do": do})

        cuts = sorted(self._loud(c for c in d["cuts"] if c["cut"] >= 1), key=lambda c: -c["cut"])
        if d["card"] > d["cash"]:
            add("This week", "Start from zero, not from below", f"Your cards owe {fm(d['card'])} and your accounts hold {fm(d['cash'])}.", f"Clear {fm(d['card'] - d['cash'])} first. The plan already takes it off the first savings.")
        if cuts:
            add("This week", "Set the new monthly limits", f"{len(cuts)} categories have to give {fm(d['saved'])} a month. The three largest are " + ", ".join(f"{c['category']} ({fm(c['cut'])})" for c in cuts[:3]) + ".",
                "; ".join(f"{c['category']}: {fm(c['new'])} a month" for c in cuts[:5]) + ". The table lists all of them.")
        if d["flow_plan"] > 0:
            add("This month", f"Move {fm(d['flow_plan'])} on salary day", "Money that waits for the end of the month is gone by then." + (f" Today you spend {fm(-d['flow_now'])} a month more than comes in." if d["flow_now"] < 0 else ""),
                f"Set up an automatic transfer for the day after your salary. Raise it once a year: over all {self.years} years the plan needs {fm(d['average_plan'])} a month on average.")
        elif not d["no_debt"]:
            add("This month", "Income has to rise or an EMI has to end", "Even with every possible cut, some months would end with new debt.", "Speak with your lenders about a longer term or a lower rate before you plan any saving.")
        unknown = next((x for x in d["loans"] if x["left"] is None), None)
        if unknown:
            add("This month", f"Get the numbers of {unknown['loan']}", f"It takes {fm(unknown['emi'])} a month. Its balance is not in your records, so the plan pays it for all {self.years} years.",
                "Take the total tenure and the interest rate from the loan letter and enter them in Settings, under Loans. If it ends sooner, the plan gets easier at once.")
        lf = d["loans_first"]
        if lf and abs(lf["difference"]) > 0.01 * d["goal_amount"]:
            better = "Pay loans early" if lf["difference"] > 0 else "Invest instead of paying loans early"
            add("Next 3 months", better, f"At {self.g['return_pct']:g}% a year, this ends {fm(abs(lf['difference']))} higher after {self.years} years." + (" Some loan figures are estimates." if lf["guess"] else ""),
                f"Send the monthly saving to the loan with the highest rate until {month_label(lf['free'])}, then invest it together with the old EMIs." if lf["difference"] > 0 and lf["free"] else "Keep the EMIs as they are and let the saving grow. Look again if a rate goes up.")
        for x in sorted((x for x in d["loans"] if x["end"]), key=lambda x: x["end"])[:2]:
            add("Next 12 months" if months_between(self.start, x["end"]) <= 12 else "Always", f"Give the EMI of {x['loan']} a new job", f"It ends around {month_label(x['end'])} and frees {fm(x['emi'])} a month for {x['months_free']} months of the plan.", "Raise the automatic transfer by the same amount in the month after the last EMI.")
        for p in d["people"][:1]:
            add("Always", f"Send the instalments of {p['person']} to the goal", f"{fm(p['monthly'])} a month for about {p['months']} more months is part of the plan.", "Move each one on the day it arrives, and lend nothing new until the goal is reached.")
        if self.g["income_growth_pct"] - d["slow_raise"] >= 1 and d["final_slow"] < 0.95 * d["goal_amount"]:
            add("Next 12 months", "Do not let a small raise break the plan", f"The plan counts on {self.g['income_growth_pct']:g}% more income every year. With {d['slow_raise']:g}% it ends at {fm(max(0, d['final_slow']))}.",
                "Send every raise and bonus to the goal first. If a raise is smaller than planned, enter it in Settings and see what has to change.")
        if self.years <= 3:
            add("Always", "Keep this money safe", f"{self.years} year{'s are' if self.years > 1 else ' is'} too short to wait out a bad market.", "Use deposits or something similar, and plan with their return instead of a market return.")
        else:
            add("Always", "Let it grow, then protect it", f"The result lies between {fm(d['final_low'])} at {d['returns'][0]:g}% and {fm(d['final_high'])} at {d['returns'][2]:g}%.", f"Accept ups and downs until about {month_label(add_months(d['end'], -30))}. Then move the money step by step into something safe.")
        if not d["reachable"]:
            way = next((w for w in d["ways"] if w["key"] == "time" and w["value"]), None)
            add("This month", "Choose what gives way", f"With every possible cut you reach {fm(d['final_most'])} of {fm(d['goal_amount'])}.", (way["text"] + " " if way else "") + "Change the years, the target, or the limits in Settings until the plan is one you believe in.")
        order = {k: i for i, k in enumerate(("This week", "This month", "Next 3 months", "Next 12 months", "Always"))}
        return sorted(steps, key=lambda s: order[s["when"]])

    def _pages(self, d: dict[str, Any]) -> dict[str, list[str]]:
        """What the goal means on every other page. A sentence appears only while its condition holds."""
        fm, out = self.fm, defaultdict(list)
        cuts = sorted(self._loud(c for c in d["cuts"] if c["cut"] >= 1), key=lambda c: -c["cut"])
        spend_now, spend_new = d["living"] + d["insurance"] + d["emi_now"], d["living"] + d["insurance"] + d["emi_now"] - d["saved"]
        find = lambda *words: next((c for c in cuts if matches_any(c["category"], words)), None)  # noqa: E731
        say = lambda page, ok, text: out[page].append(text) if ok else None  # noqa: E731
        groups = {g["pillar"]: g for g in d["groups"]}
        one = lambda c: f"{c['category']}: {fm(c['new'])} a month instead of {fm(c['now'])}"  # noqa: E731
        top = "; ".join(one(c) for c in cuts[:3])
        flex = sum(c["new"] - c["fixed"] for c in d["cuts"] if not c["keep"])
        say("overview", True, f"Keep all spending with EMIs and policies at {fm(spend_new)} a month. It is {fm(spend_now)} now.")
        say("overview", d["flow_plan"] > 0, f"Save {fm(d['flow_plan'])} on the day after your salary.")
        say("drilldown", bool(cuts), f"The three largest cuts: {top}.")
        say("buckets", bool(cuts), "New monthly limits: " + ", ".join(f"{k} {fm(groups[k]['now'] - groups[k]['cut'])} (now {fm(groups[k]['now'])})" for k in ("Needs", "Wants", "Luxury") if k in groups) + ".")
        say("heatmap", flex > 0, f"After bills and contracts, {fm(flex / 30)} a day is free to spend. A day above {fm(flex / 30 * 5)} uses up most of a week.")
        say("insights", d["card"] > d["cash"], f"Clear {fm(d['card'] - d['cash'])} of card debt before the first saving.")
        say("insights", bool(cuts), f"The accounts should grow by {fm(max(0, d['flow_plan']))} a month from now on. Check that here every month.")
        say("cfp", True, f"The first {fm(self.living)} of the savings is your emergency money for one month. Only what comes after it may take risk.")
        say("predict", bool(cuts), f"A month that lands above {fm(d['living'] - d['saved'])} without EMIs and policies puts the goal back.")
        say("forecast", True, f"The forecast shows your habits of today. The goal needs {fm(d['saved'])} a month less than that." if d["saved"] >= 1 else "Your habits of today are enough for the goal.")
        say("economics", d["income_now"] > 0, f"The goal needs {max(0, d['flow_plan']) / d['income_now'] * 100:.0f}% of your income saved from the start; today it is {d['flow_now'] / d['income_now'] * 100:.0f}%.")
        ends = sorted((x for x in d["loans"] if x["end"]), key=lambda x: x["end"])
        say("loans", bool(ends), "; ".join(f"{x['loan']} ends around {month_label(x['end'])} and adds {fm(x['emi'])} a month" for x in ends) + "." if ends else "")
        unknown = [x for x in d["loans"] if x["left"] is None]
        say("loans", bool(unknown), f"Enter the tenure of {unknown[0]['loan']} in Settings, under Loans. It takes {fm(unknown[0]['emi'])} a month, and the plan has to assume that it never ends." if unknown else "")
        say("loans", bool(d["people"]), f"New loans to people come straight out of the goal: {fm(self.e.profile.scaled(100000))} lent today is {fm(self.e.profile.scaled(100000) * (1 + self.g['return_pct'] / 100) ** self.years)} missing at the end.")
        say("proscons", bool(cuts), f"Start with {cuts[0]['category']}: {cuts[0]['how']}" if cuts else "")
        say("coach", bool(d["steps"]), f"Your next step: {d['steps'][0]['title']}. {d['steps'][0]['do']}" if d["steps"] else "")
        family = [c for c in d["cuts"] if c["group"] == "Family support"]
        kept, less = sum(c["new"] for c in family), sum(c["cut"] for c in family)
        say("family", bool(family), f"Family support stays at {fm(kept)} a month" + (f", {fm(less)} less than now. Agree on it together before you change it." if less >= 1 else " and is not cut."))
        giving = [c for c in d["cuts"] if c["group"] == "Faith and giving"]
        say("eq", bool(giving), f"The plan keeps {fm(sum(c['new'] for c in giving))} a month for faith and giving" + (f" and takes {fm(sum(c['cut'] for c in giving))}. If that hurts, protect it in Settings, under Categories, and let another category give more." if sum(c["cut"] for c in giving) >= 1 else "."))
        say("investing", d["flow_plan"] > 0.5, f"Invest {fm(d['flow_plan'])} a month at the start. At {self.g['return_pct']:g}% a year, {fm(d['put'])} paid in grows to {fm(d['final'])} by {month_label(d['end'])}.")
        say("investing", d["flow_plan"] <= 0.5 and bool(ends), f"There is nothing left to invest yet. Start with the EMI of {ends[0]['loan']} ({fm(ends[0]['emi'])}) after {month_label(ends[0]['end'])}." if ends else "")
        say("investing", d["flow_plan"] <= 0.5 and not ends, "There is nothing left to invest yet. Follow the cuts on the Goal Planner first.")
        say("investing", d["reachable"] and d["final_low"] < d["goal_amount"], f"At only {d['returns'][0]:g}% it would be {fm(d['final_low'])}, so do not sell in bad years.")
        health = sum(c["now"] for c in d["cuts"] if c["keep"] and c["why"] == "Health comes before any goal.")
        say("separation", health > 0, f"Your health budget of {fm(health)} a month is not touched.")
        ride = find("transport", "commut", "taxi")
        say("separation", bool(ride), f"{ride['category']}: {ride['how']}" if ride else "")
        lux = find("trip", "travel", "ornament", "shopping", "gadget")
        say("gallery", bool(lux), f"{one(lux)}. Spread large purchases over the year, so that no month jumps." if lux else "")
        return {k: [t for t in v if t] for k, v in out.items()}


def build_goal_payees(engine: BudgetEngine, category: str) -> dict[str, Any]:
    """The level below a category: who gets the money, and what the planned cut means for each."""
    d = build_goal(engine)
    row = next((c for c in d.get("cuts", []) if c["category"] == category), None)
    if row is None:
        return {"rows": []}
    if category == ONE_TIME:  # Each purchase with its full price, because a monthly share of it would mean nothing.
        rows = [{"payee": f"{e['what']} ({e['category']})", "now": e["amount"], "cut": 0.0, "payments": e["payments"], "fixed": False, "date": e["date"], "real": e["category"], "what": e["what"]} for e in sorted(build_one_time(engine)["events"], key=lambda e: -e["amount"])[:15]]
        return {"rows": rows, "others": 0.0, "category": category, "one_time": True}
    recent = set(engine.complete_months()[-12:])
    paid: Counter[str] = Counter()
    n: Counter[str] = Counter()
    for t in engine.transactions:
        if t.category == category and t.ym in recent and t.spend > 0 and not t.once:
            paid[t.counterparty] += t.spend
            n[t.counterparty] += 1
    fixed = set(row["contracts"]) if row["own_limit"] is None else set()
    free = sum(v for k, v in paid.items() if k not in fixed) / 12
    share = row["cut"] / free if free else 0.0
    rows = [{"payee": k, "now": round(v / 12, 2), "cut": round(0.0 if k in fixed else v / 12 * share, 2), "payments": n[k], "fixed": k in fixed} for k, v in paid.most_common(12)]
    return {"rows": rows, "others": round(sum(v for _, v in paid.most_common()[12:]) / 12, 2), "category": category}


# ---------- notes ----------
class GoalNotes:
    """Adviser's notes for the Goal Planner page; mixed into _PanelNotes."""

    e: BudgetEngine
    fm: Callable[[float], str]

    def _goal(self) -> dict[str, Any] | None:
        d = build_goal(self.e)
        return d if d["available"] else None

    def n_goal_answer(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        years = d["goal"]["years"]
        if d["reachable"]:
            return f"{self.fm(d['goal_amount'])} in {years} years is possible if you spend {self.fm(d['saved'])} a month less than now." if d["saved"] >= 1 else f"Your habits of today are enough for {self.fm(d['goal_amount'])} in {years} years.", ("Follow the steps at the end of this page from the first one on." if d["is_set"] else "Use this goal in Settings, then follow the steps at the end of this page.") + (" The cuts are a little larger than the target needs, because no month may end with new debt." if d["rule"] == "debt" else "")
        if not d["no_debt"]:
            return f"Even with every possible cut, some months would end with new debt of up to {self.fm(max(0, -d['flow_most']))}.", "Enter the real tenure of your loans, or speak with the lender about a longer term. Saving comes after that."
        return f"{self.fm(d['goal_amount'])} in {years} years is out of reach by cuts alone. The most you can expect is {self.fm(max(0, d['final_most']))}.", "Look at Other Ways to Reach It, and change the years or the target until the answer turns to yes."

    def d_goal_answer(self) -> str | None:
        d = self._goal()
        return d and f"Income {self.fm(d['income_now'])} a month, spending {self.fm(d['living'])}, policies {self.fm(d['insurance'])}, EMIs {self.fm(d['emi_now'])}" + (f", instalments from people {self.fm(sum(p['monthly'] for p in d['people']))}" if d["people"] else "") + f". That leaves {self.fm(d['flow_now'])} a month today."

    def n_goal_kpis(self) -> Note | None:
        d = self._goal()
        return d and (f"You can save at most {self.fm(max(0, d['flow_most']))} a month at the start; this plan uses {self.fm(max(0, d['flow_plan']))}.", "Do not plan with the maximum for long. A plan that leaves some room is one that lasts." if d["push"] < 1 else "This plan needs every possible cut. Give it more years if that feels too tight.")

    def d_goal_kpis(self) -> str | None:
        d = self._goal()
        return d and f"You pay in {self.fm(d['put'])} and growth adds {self.fm(d['final'] - d['put'] - d['goal']['start'])}. Assumptions: return {d['goal']['return_pct']:g}%, raises {d['goal']['income_growth_pct']:g}%, prices {d['goal']['price_rise_pct']:g}% a year. With raises of {d['slow_raise']:g}% the result would be {self.fm(max(0, d['final_slow']))}." + (f" The {self.fm(d['invested_now'])} a month you invest now is part of this saving, not extra." if d["invested_now"] >= 1 else "")

    def n_chart_goal_path(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        return (f"Without a change you would be at {self.fm(d['final_today'])} by {month_label(d['end'])}. With the plan it is {self.fm(d['final'])}.",
                f"The plan reaches the target around {month_label(d['reached'])}. Compare your real balance with this line every three months." if d["reached"] else "The line stays below the target, so use one more lever besides cuts.")

    def d_chart_goal_path(self) -> str | None:
        d = self._goal()
        return d and f"At {d['returns'][0]:g}% the plan gives {self.fm(d['final_low'])}, at {d['returns'][2]:g}% {self.fm(d['final_high'])}. With every possible cut it gives {self.fm(d['final_most'])}. Returns are never this even in real life."

    def n_chart_goal_bridge(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        freed = sum(x["emi"] for x in d["loans"] if x["end"])
        return (f"The cuts turn {self.fm(d['flow_now'])} a month into {self.fm(d['flow_plan'])}." + (f" Loans that end add {self.fm(freed)} later." if freed else ""), "Raise your automatic transfer in the month after each loan ends, before the money gets used to being spent." if freed else "None of your loans is known to end in time. Enter their tenure to check that.")

    def d_chart_goal_bridge(self) -> str | None:
        d = self._goal()
        return d and "In today's money. " + "; ".join(f"{s['name']} {self.fm(s['amount'])}" + (f" from {month_label(s['when'])}" if s.get("when") else "") for s in d["bridge"] if s["kind"] in ("start", "total", "loan")) + "."

    def _loud_cuts(self) -> list[dict[str, Any]]:
        d = self._goal()
        return [c for c in d["cuts"] if not matches_any(c["category"], self.e.profile.quiet_topics)] if d else []

    def n_chart_goal_cuts(self) -> Note | None:
        cuts = sorted((c for c in self._loud_cuts() if c["cut"] >= 1), key=lambda c: -c["cut"])
        kept = [c for c in self._loud_cuts() if c["keep"]]
        if not cuts:
            return ("No cut is needed for this goal.", "Put the money that is left over to work instead.") if self._goal() else None
        return f"{cuts[0]['category']} gives the most, {self.fm(cuts[0]['cut'])} a month." + (f" Protected: {', '.join(c['category'] for c in kept[:4])}." if kept else ""), f"Begin with {cuts[0]['category']}. {cuts[0]['how']}"

    def d_chart_goal_cuts(self) -> str | None:
        rows = self._loud_cuts()
        fixed = [c for c in rows if c["fixed"] >= 1 and not c["keep"]]
        d = self._goal()
        return d and (f"Not to be cut: {self.fm(sum(c['now'] for c in d['cuts'] if c['keep']) + d['emi_now'])} a month with EMIs." + (" Fixed inside other categories: " + "; ".join(f"{', '.join(c['contracts'][:2])} {self.fm(c['fixed'])} in {c['category']}" for c in fixed[:3]) + "." if fixed else "") + " Loans, health, insurance, and taxes are never cut.")

    def n_table_goal_cuts(self) -> Note | None:
        d = self._goal()
        return d and (f"{sum(c['cut'] >= 1 for c in d['cuts'])} of {len(d['cuts'])} categories change.", "Enter your own limits in Settings, under Categories: 0 protects one, 100 ends it. The other categories then adjust by themselves.")

    def d_table_goal_cuts(self) -> str | None:
        d = self._goal()
        return d and f"The plan takes {self.fm(d['saved'])} of the {self.fm(d['most_saved'])} a month that could be cut. Limits come from the lowest full year of the last four, brought to today's prices."

    def n_chart_goal_heat(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        y = d["goal"]["years"]
        ok = [c["rate"] for c in d["heat"]["cells"] if c["years"] == y and c["pct"] >= 99.5]
        return (f"With {y} years and this plan you need a return of about {min(ok):g}% or more." if ok else f"With {y} years, none of these returns is enough for this plan.", "Choose a square that is green even if the return falls by two steps. Time is safer than return.")

    def d_chart_goal_heat(self) -> str | None:
        d = self._goal()
        if not d:
            return None
        mine = {c["years"]: c for c in d["heat"]["cells"] if c["rate"] == d["goal"]["return_pct"]}
        return f"At {d['goal']['return_pct']:g}%: " + "; ".join(f"{y} years {self.fm(mine[y]['amount'])}" for y in sorted(mine)) + "."

    def n_chart_goal_frontier(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        p = d["frontier"]["points"]
        return (f"Cutting {d['frontier']['plan']['cut_pct']}% of your spending gives this plan. The limit is {p[-1]['cut_pct']}%.", "The first part of the curve costs you luxuries only. Go further to the right only if the target is worth it to you.")

    def d_chart_goal_frontier(self) -> str | None:
        d = self._goal()
        p = d["frontier"]["points"] if d else []
        return d and f"No cuts: {self.fm(p[0]['final'])}. Half way: {self.fm(p[10]['final'])} with {self.fm(p[10]['cut'])} a month less. Everything: {self.fm(p[-1]['final'])} with {self.fm(p[-1]['cut'])} a month less."

    def n_goal_ways(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        w = {x["key"]: x for x in d["ways"]}
        return w["time"]["text"], "A few more years usually hurt less than deeper cuts or more risk. Try it in Settings, under Goal." if d["goal"]["years"] < 20 else "Look at income next: a side income or a raise goes to the goal in full."

    def d_goal_ways(self) -> str | None:
        d = self._goal()
        return d and " ".join(f"{x['title']}: {x['text']}" for x in d["ways"][1:])

    def n_chart_goal_loans(self) -> Note | None:
        d = self._goal()
        if not d:
            return None
        if not d["loans"]:
            return "You have no running EMI, so all your savings can go to the goal.", "Keep it that way while you save."
        lf = d["loans_first"]
        unknown = [x["loan"] for x in d["loans"] if x["left"] is None]
        first = f"EMIs take {self.fm(d['emi_now'])} a month." + (f" {', '.join(unknown)} is counted for the whole time, because its balance is unknown." if unknown else "")
        if lf and abs(lf["difference"]) >= 1:
            return first, (f"Paying loans early ends {self.fm(lf['difference'])} higher than investing at once." if lf["difference"] > 0 else f"Investing at once ends {self.fm(-lf['difference'])} higher than paying loans early.") + (" Enter the real tenure and rate to be sure." if lf["guess"] else "")
        return first, "Enter the total tenure and the rate from your loan letter." if any(x["source"] != "you" for x in d["loans"]) else "Compare the balance with your lender's statement once a year."

    def d_chart_goal_loans(self) -> str | None:
        d = self._goal()
        if not d or not d["loans"]:
            return None
        lf = d["loans_first"]
        return "; ".join(f"{x['loan']} {self.fm(x['emi'])}" + (f", ends around {month_label(x['end'])}" if x["end"] else ", no end within the plan") for x in d["loans"]) + "." + (f" Paying early would save {self.fm(lf['interest_saved'])} of interest." if lf and lf["interest_saved"] > 0 else "")

    def n_goal_steps(self) -> Note | None:
        d = self._goal()
        return (f"{len(d['steps'])} steps lead to the goal. The first is: {d['steps'][0]['title']}.", "Do only the steps marked This week today.") if d and d["steps"] else None

    def d_goal_steps(self) -> str | None:
        d = self._goal()
        return d and "The steps follow your records and change with them. For tax, insurance, or loan decisions, ask a qualified professional."
