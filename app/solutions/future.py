"""Solutions for the pages that look ahead: predictions, forecast, wealth plan, coach, economics, and the goal."""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any

from app.clustering import build_payee_segments
from app.deep_insights import build_cfp_advisory, build_self_improvement_plan
from app.economics import build_economics
from app.forecasting import build_forecast
from app.loans import add_months, month_label, months_between
from app.panel_details import join
from app.predictive import (
    build_bill_calendar,
    build_month_landing,
    build_month_risk,
    build_spending_eras,
    build_unusual_payments,
)
from app.purpose import value_of
from app.solutions.base import Solution, SolutionTools, good

MONTH = ("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


class FutureSolutions(SolutionTools):
    # ----- helpers -----
    def _monthly(self, months: set[str]) -> Counter[str]:
        """Average monthly cost of every category in these months."""
        c: Counter[str] = Counter()
        for t in self.all:
            if t.ym in months and not t.once:
                c[t.category] += t.spend / max(1, len(months))
        return c

    def _year_gap(self) -> float:
        f = build_forecast(self.e)
        return (sum(f["income"][:12]) - sum(f["expense"][:12])) / 12 if f.get("available") else 0.0

    def _gap_fix(self, problem: str, *more: str, n: int = 3) -> Solution:
        """For every panel that shows a year that ends short."""
        rows = self._levers(n)
        return self.bad(problem, *self._limits(rows), *more, gain=max(self.d["saved"], self._sum(rows)))

    # ----- predictions -----
    def s_predict_kpis(self) -> Solution | None:
        gap = self._year_gap()
        if gap >= 0:
            return good(f"The next 12 months should end {self.fm(gap * 12)} ahead.", self._save_step())
        saved = self.d["saved"] * 12
        s = self._gap_fix(f"Without a change the next 12 months end {self.fm(-gap * 12)} short.", "Look at this figure on the first of every month. If it did not improve, one of the limits did not hold.")
        s["result"] = f"All limits of the goal plan together free {self.fm(saved)} in 12 months. The gap is {'closed' if saved >= -gap * 12 else 'smaller, but not closed'}."
        return s

    def s_chart_landing(self) -> Solution | None:
        x = build_month_landing(self.e)
        if not x["available"]:
            return None
        gap, left, days = x["gap_mid"], max(0.0, x["spend"]["mid"] - x["spend"]["booked"]), x["days_in_month"] - x["day"]
        if gap >= 0:
            return good(f"This month should end {self.fm(gap)} ahead.", f"Move {self.fm(gap)} to savings on the last day.")
        if days <= 0:
            return self._gap_fix(f"This month ends about {self.fm(-gap)} short.")
        rows = self._levers(3, None, ("Luxury", "Wants"))
        return self.bad(f"This month should end about {self.fm(-gap)} short.", f"{days} day{'s' if days != 1 else ''} are left. Spend at most {self.fm(left / 2 / days)} a day, half of what is expected.",
                        f"Move purchases in {join([c['category'] for c in rows])} to next month." if rows else "", "Pay nothing new with a card this month.", result=f"The month ends {self.fm(left / 2)} better, near {self.fm(gap + left / 2)}.")

    def s_chart_gap_forecast(self) -> Solution | None:
        f = build_forecast(self.e)
        if not f.get("available"):
            return None
        short = [ym for ym, i, x in zip(f["future_months"], f["income"], f["expense"]) if i < x]
        gap = self._year_gap()
        if gap >= 0:
            return good("On average the coming months are covered.", self._save_step())
        ends = [x for x in self._active() if x["latest_end"] and months_between(self.d["start"], x["latest_end"]) < 12]
        return self._gap_fix(f"The coming months cost {self.fm(-gap)} more than you earn on average." + (f" The first of them is {month_label(short[0])}." if short else ""), f"{ends[0]['loan']} ends around {month_label(ends[0]['latest_end'])} and frees {self.fm(ends[0]['emi'])} a month. Do not replace it with a new loan." if ends else "")

    def s_chart_bill_orbit(self) -> Solution | None:
        b = build_bill_calendar(self.e)
        if not b["available"] or not b["upcoming"]:
            return None
        cash, big = self.d["cash"], sorted((x for x in b["upcoming"] if self.loud(f"{x['category']} {x['description']}")), key=lambda x: -x["amount"])[:3]
        dates = "; ".join(f"{x['description'] or x['payee']} {self.fm(x['amount'])} around {x['due']}" for x in sorted(big, key=lambda x: x["due"]))
        if b["upcoming_total"] <= cash:
            return good(f"Your cash of {self.fm(cash)} covers the {self.fm(b['upcoming_total'])} of bills ahead.", f"Reserve it now for the largest: {dates}.")
        return self.bad(f"{self.fm(b['upcoming_total'])} of bills come in {b['days_ahead']} days, and your accounts hold {self.fm(cash)}.", f"On salary day, first set aside the largest: {dates}.", "Keep a separate account for bills and let them be paid from there automatically.", "Spend on everything else only from what remains.", result="No bill bounces, and no late fee or card interest begins.")

    def s_table_unusual(self) -> Solution | None:
        u = build_unusual_payments(self.e)
        if not u["available"]:
            return None
        items = [i for i in u["items"] if self.loud(f"{i['category']} {i['payee']}")]
        if not items:
            return good("No payment of the last year stands out.", "Look here once a month.")
        cats: Counter[str] = Counter()
        for i in items:
            cats[i["category"]] += i["amount"]
        must = {c: v for c, v in cats.items() if (row := self._row(c)) and row["keep"] and not self.e.profile.has_tag(c, "leak") and row["now"] >= self.e.profile.scaled(500)}
        free = [c for c, _ in cats.most_common() if c not in must]
        return self.bad(f"{self.fm(sum(cats.values()))} went to {len(items)} payments that were far from your usual ones.", f"Check the first three against your bank statement: {'; '.join(i['payee'] + ' ' + self.fm(i['amount']) for i in items[:3])}.",
                        f"{join(list(must)[:3])} will come again. Put {self.fm(sum(must.values()) / 12)} a month aside for {'them' if len(must) > 1 else 'it'}." if must else "", f"The others were a choice, mostly {join(free[:2])}. Wait seven days before the next one." if free else "", result="What must be paid next year is saved by then, and the rest is decided calmly.")

    def s_table_sinking(self) -> Solution | None:
        items = self._pots()
        if not items:
            return None
        changeable = [c for i in items if (c := self._row(i["category"])) and c["cut"] >= 1]
        fixed = [i for i in items if (c := self._row(i["category"])) and c["keep"]]
        return self.bad(f"These costs feel like surprises, but they average {self.fm(sum(i['per_month'] for i in items))} a month.",
                        f"Decide first how much they may cost a month: {self._list(changeable[:2])}." if changeable else "",
                        f"Save first for what you cannot refuse: {'; '.join(i['category'] + ' ' + self.fm(i['per_month']) + ' a month' for i in fixed[:2])}." if fixed else "", "Keep this money in its own account and pay such costs only from there.", gain=self._sum(changeable[:2]))

    def s_chart_eras(self) -> Solution | None:
        r = build_spending_eras(self.e)
        if not r["available"] or len(r["eras"]) < 2:
            return None
        x = r["eras"][-1]
        if not x["change_pct"] or x["change_pct"] <= 5:
            return good("Your present spending level is not higher than the one before.", self._save_step())
        done = self.e.complete_months()
        before, after = self._monthly({m for m in done if add_months(x["start"], -12) <= m < x["start"]}), self._monthly(set(done[-12:]))
        up = [(after[c] - before[c], c) for c in after if self.loud(c) and self.e.profile.classify_pillar(c) != "Savings" and after[c] > before[c]]
        up.sort(reverse=True)
        if not up:
            return None
        steps, gain = self._fix(up[0][1])
        mine = next((c for _, c in up if (row := self._row(c)) and row["cut"] >= 1), None)
        if mine and mine != up[0][1]:
            steps, gain = [*steps[:2], f"{mine} rose as well. Its new limit is {self.fm(self._row(mine)['new'])} a month instead of {self.fm(self._row(mine)['now'])}."], gain + self._row(mine)["cut"]
        return self.bad(f"Your months cost {x['change_pct']:.0f}% more since {month_label(x['start'])}. The largest reasons are " + join([f"{c} (+{self.fm(v)})" for v, c in up[:3]]) + ".", *steps, gain=gain)

    def s_chart_payees(self) -> Solution | None:
        p = build_payee_segments(self.e)
        b = build_bill_calendar(self.e)
        if not p["available"]:
            return None
        keep = ("Faith & Devotion", "Generosity & Dharma", "Family & People", "Health")
        rows = sorted((c for c in b["commitments"] if not self.e.profile.is_financing(c["category"]) and value_of(self.e, c["category"]) not in keep and self._touchable(f"{c['description']} {c['payee']}")), key=lambda c: -c["per_month"])[:3] if b["available"] else []
        shops: Counter[str] = Counter()
        window = set(self.recent)
        for t in self.all:
            if t.ym in window and t.spend > 0 and (row := self._row(t.category)) and row["cut"] >= 1 and t.counterparty not in row["contracts"] and self._touchable(t.counterparty):
                shops[t.counterparty] += t.spend / max(1, len(window))
        s = max(p["segments"], key=lambda x: x["share_pct"])
        if not rows:
            return self._gap_fix(f"{s['payees']} payees receive {s['share_pct']:.0f}% of your money.")
        total = sum(c["per_month"] for c in rows)
        return self.bad(f"{s['payees']} payees receive {s['share_pct']:.0f}% of your money, and they get it without being compared.", "Ask these for a better price or a yearly discount: " + "; ".join(f"{c['payee'] or c['description']} {self.fm(c['per_month'])} a month" for c in rows) + ".", "Have one other offer in hand before you ask.", "The most money that you choose to spend goes to " + join([f"{k} ({self.fm(v)} a month)" for k, v in shops.most_common(3)]) + ". Set one limit per shop, across all categories." if shops else "", result=f"A discount of 5% on these alone brings {self.fm(total * 0.05)} a month, for one conversation each.")

    def s_chart_month_risk(self) -> Solution | None:
        r = build_month_risk(self.e)
        if not r["available"]:
            return None
        usual = statistics.median([self.cash[m]["expense"] for m in self.recent if m in self.cash] or [0.0])
        peak = max(0.0, r["threshold"] - usual)
        return self.bad(f"About {round(r['base_rate_pct'] / 100 * 12)} months a year cost more than {self.fm(r['threshold'])}, and nobody can say which.", f"Keep a cushion of {self.fm(max(peak, self.e.profile.scaled(5000)))} only for such months. Refill it in the month after.", f"Build it with {self.fm(max(peak, self.e.profile.scaled(5000)) / 6)} a month for half a year.", *self._limits(self._levers(1)), result="A costly month empties the cushion and not your card.")

    def s_table_models(self) -> Solution | None:
        a = build_forecast(self.e).get("accuracy")
        return a and good(f"The forecast is usually within {a['expense_typical_miss_pct']:.0f}% on spending, which is good enough to plan with.", f"Keep a margin of {a['expense_typical_miss_pct']:.0f}% when you plan with it.", "Look again after each sync, because every new month improves it.")

    # ----- forecast page -----
    def s_fc_kpis(self) -> Solution | None:
        gap = self._year_gap()
        if gap >= 0:
            return good("Income is expected to cover spending.", self._save_step())
        cut = -gap / max(1.0, self.d["living"]) * 100
        return self._gap_fix(f"Spending is expected to be {self.fm(-gap)} a month above income.", f"Try it above: set the spending slider to {cut:.0f}% less and see the gap close.")

    def s_chart_forecast(self) -> Solution | None:
        gap = self._year_gap()
        if gap >= 0:
            return good("The income line stays above the spending line.", self._save_step())
        rows = self._levers(8)
        names = join([c["category"] for c in rows[:4]])
        return self.bad(f"The two lines do not meet within a year. {self.fm(-gap)} a month is missing.", f"Bring living costs from {self.fm(self.d['living'])} to {self.fm(self.d['living'] - self.d['saved'])} a month. The largest parts are {names}.", "Use every new income first to close the gap, and only then for something new.", gain=max(self.d["saved"], self._sum(rows)))

    def s_chart_mc_nw(self) -> Solution | None:
        f = self.ml().get("forecast")
        if not f:
            return None
        m = f["model_metrics"]
        p = m["prob_positive_savings"]
        if p >= 75:
            return good(f"In {p:.0f}% of the simulated years you end with more than you have.", self._save_step())
        middle = m["projected_nw_p50"] + self.d["saved"] * 12
        s = self._gap_fix(f"Only {p:.0f} of 100 simulated years end with more money than today.", f"The weak years end near {self.fm(m['projected_nw_p10'])}. No new loan and no new lending are the best protection against them.")
        s["result"] = f"With all limits of the goal plan the middle result moves from {self.fm(m['projected_nw_p50'])} to about {self.fm(middle)}."
        return s

    def s_chart_ts_rolling(self) -> Solution | None:
        rows, income = [self.cash[m] for m in self.recent if m in self.cash], self.d["income_now"]
        earned = sum(r["income"] for r in rows)
        if not earned:
            return None
        rate = (earned - sum(r["expense"] - r["invested"] for r in rows)) / earned * 100
        if rate >= 20:
            return good(f"You save {rate:.0f}% of your income.", self._save_step())
        return self._gap_fix(f"Your savings rate is {rate:.0f}%. From 20% on, a plan carries itself.", f"Go in steps: first 0%, then 10% ({self.fm(income * 0.1)} a month), then 20% ({self.fm(income * 0.2)}).")

    def s_chart_ts_momentum(self) -> Solution | None:
        rows = [self.cash[m]["expense"] for m in self.e.complete_months(sorted(self.cash))]
        if len(rows) < 12:
            return None
        a, b = statistics.fmean(rows[-3:]), statistics.fmean(rows[-12:])
        done = self.e.complete_months(sorted(self.cash))
        income = self.d["income_now"]
        if income < a <= b:
            rows = self._levers(2)
            return self.bad(f"Spending slows down by {self.fm(b - a)} a month, but the last three months still cost {self.fm(a - income)} more than you earn.", f"Keep the level of these three months: {self.fm(a)} is now your upper limit.", *self._limits(rows), gain=self._sum(rows))
        if a <= b:
            return good(f"Your spending is slowing down: {self.fm(b - a)} a month below the average of the year.", f"Keep it: send {self.fm(b - a)} a month to {'the card and your reserve' if self.d['card'] > self.d['cash'] else 'savings'} before it disappears.", "Decide on next month's total today, while the last one was good.")
        now, year = self._monthly(set(done[-3:])), self._monthly(set(done[-12:]))
        top = max((c for c in now if self.loud(c)), key=lambda c: now[c] - year[c])
        steps, gain = self._fix(top)
        return self.bad(f"The last three months cost {self.fm(a - b)} a month more than your year. {top} rose most.", *steps, gain=gain)

    def s_chart_cluster_months(self) -> Solution | None:
        c = self.ml().get("clusters")
        if not c or not c["month_summary"]:
            return None
        best = min(c["month_summary"], key=lambda m: m["avg_expense"])
        group = {m["ym"] for m in c["months"] if m["cluster_name"] == best["name"]}
        then, now = self._monthly(group), self._monthly(set(self.recent))
        more = sorted(((now[k] - then[k], k) for k in now if self._row(k) and self._row(k)["cut"] >= 1 and self.loud(k)), reverse=True)[:3]
        if not more or more[0][0] <= 0:
            return good(f"Your last year is already like your best kind of month, \"{best['name']}\".", self._save_step())
        return self.bad(f"Your best kind of month is \"{best['name']}\". Now you spend more on {join([f'{k} (+{self.fm(v)})' for v, k in more if v > 0])}.", *self._limits([self._row(k) for v, k in more if v > 0]), gain=self._sum([self._row(k) for v, k in more if v > 0]))

    def s_chart_cluster_cats(self) -> Solution | None:
        c = self.ml().get("clusters")
        if not c or not c["categories"]:
            return None
        items = self._pots()
        lumpy = {x["category"] for x in c["categories"] if x["cluster_name"] == c["categories_by_volatility"][-1]} | {i["category"] for i in items}
        items = items[:3]
        steady = self._levers(2, {x["category"] for x in c["categories"] if (row := self._row(x["category"])) and row["new"] >= 1} - lumpy)
        if not steady and not items:
            return good("Your categories are steady enough for one monthly budget.", self._save_step())
        return self.bad("One monthly budget for everything fails, because some categories jump and others do not.", f"Steady ones get a monthly limit: {self._list(steady)}." if steady else "", "Jumping ones get a yearly pot: " + "; ".join(f"{i['category']} {self.fm(i['save'] * 12)} a year" for i in items) + "." if items else "", gain=self._sum(steady))

    def s_chart_corr(self) -> Solution | None:
        s = self.ml().get("stats")
        pairs = [p for p in s["correlation_matrix"] if p["x"] < p["y"] and self.loud(p["x"]) and self.loud(p["y"])] if s else []
        if not pairs:
            return None
        p = max(pairs, key=lambda p: abs(p["r"]))
        mine = next((x for x in (p["x"], p["y"]) if (row := self._row(x)) and row["cut"] >= 1), None)
        if abs(p["r"]) < 0.3 or p["r"] < 0 or not mine:
            return good("No pair of categories pulls your spending up together.", *self._limits(self._levers(1)))
        steps, gain = self._fix(mine)
        return self.bad(f"{p['x']} and {p['y']} rise together, so a costly month is hit twice.", "An EMI is fixed, so the other one has to give." if self.e.profile.is_financing(p["x"]) or self.e.profile.is_financing(p["y"]) else "Plan both on the same day and look at one total.", *steps, gain=gain)

    def s_table_creep(self) -> Solution | None:
        d = self.ml().get("diagnostics")
        rows = [x for x in d["lifestyle_creep"] if self.loud(x["category"])] if d else []
        if not rows:
            return good("No large category grew more than 20% in a year.", self._save_step())
        plan = [(x, self._row(x["category"])) for x in rows]
        cut, keep = [c for _, c in plan if c and c["cut"] >= 1][:3], [x["category"] for x, c in plan if c and c["keep"]][:3]
        return self.bad(f"{len(rows)} categories grew by {self.fm(sum(x['delta'] for x in rows) / 12)} a month in one year.", *self._limits(cut), f"Accept the rise of {join(keep)}: it is protected." if keep else "", gain=self._sum(cut))

    def s_diag_issues(self) -> Solution | None:
        d = self.ml().get("diagnostics")
        if not d:
            return None
        weak = min(d["pillars"], key=lambda k: d["pillars"][k]["score"] / d["pillars"][k]["max"])
        lost = d["pillars"][weak]["max"] - d["pillars"][weak]["score"]
        head = f"{weak.replace('_', ' ').capitalize()} costs you {lost} of the {100 - d['health_score']} points you are missing."
        if weak == "debt_ratio":
            steps, gain = self._loan_steps()
            return self.bad(head, *steps, gain=gain)
        if weak == "stability":
            return {**(self.s_table_sinking() or self._gap_fix(head)), "problem": head}
        return self._gap_fix(head, self._save_step())

    def s_table_cc_cards(self) -> Solution | None:
        s = self._card()
        if s["total_cc_debt"] <= s["liquid_assets"] and s["r12_cc_loan_to"] < self.e.profile.scaled(5000):
            return good("Your cash covers everything your cards owe.", *self._card_steps()[:1])
        return self.bad(f"Your cards owe {self.fm(s['total_cc_debt'])} and carry {self.pct(s['r12_cc_spend'], self.d['living'] * 12)} of your living costs.", *self._card_steps(), "Pay everyday things from your account until the card is at zero.", result="No card interest, and no due date for money that somebody else has.")

    # ----- wealth plan -----
    def s_advisor_plan(self) -> Solution | None:
        plan = self._plan()
        moves = [m for m in plan["moves"] if m["when"] in ("This week", "This month")]
        if not moves:
            return good("Nothing urgent is open.", self._save_step())
        return self.bad(f"{len(moves)} things are urgent at the same time, so it is easy to do none of them.", *[f"{m['title']}. {m['do']}" for m in moves[:3]], result="After these three, every other step on this page becomes easier.")

    def s_chart_gap_bridge(self) -> Solution | None:
        gap = self._year_gap()
        if gap >= 0:
            return good("There is no gap to close.", self._save_step())
        return self._gap_fix(f"{self.fm(-gap)} a month is missing on average.", "Do one change a month and keep the earlier ones going.")

    def s_chart_cfp_runway(self) -> Solution | None:
        needs, cash = self._needs(), self.d["cash"]
        if cash >= 3 * needs:
            return good("You hold three months of needs.", self._save_step())
        n = 1 if cash < needs else 3
        steps, when = self._reserve(n)
        return self.bad(f"Three months of needs are {self.fm(3 * needs)}, and you hold {self.fm(cash)}.", *steps, result=when)

    def s_chart_cfp_5y(self) -> Solution | None:
        k, x = build_cfp_advisory(self.e)["kpis"], self.d["flow_plan"]
        want = k.get("cfp_monthly_sip", 0.0)
        if x >= want > 0:
            return good(f"Your goal plan frees {self.fm(x)} a month, enough for the {self.fm(want)} that this chart assumes.", self._save_step(), "Fill the reserve first, then invest.") if self.d["flow_now"] >= 0 else self.bad(
                f"The chart assumes {self.fm(want)} a month, but today {self.fm(-self.d['flow_now'])} is missing.", *self._limits(self._levers(3)), "Invest only after the card is paid and one month of needs is in the bank.", gain=self.d["saved"])
        return self.bad(f"The chart assumes {self.fm(want)} a month, and even with all limits only {self.fm(max(0.0, x))} is free.", *self._limits(self._levers(2)), *self._loan_steps()[0][:2], gain=self.d["saved"])

    def s_cfp_memo(self) -> Solution | None:
        memo = build_cfp_advisory(self.e)["memo"]
        bad = next((m for m in memo if m["status"] == "critical"), None)
        if not bad:
            return good("None of the points in this memo is critical.", self._save_step())
        steps, when = self._reserve()
        days = self.d["cash"] / self._needs() * 30 if self._needs() else 0
        return self.bad(f"The first point is critical: your cash covers {days:.0f} days of needs." if "Liquid" in bad["pillar"] else bad["detail"], self._card_steps()[0] if self.d["card"] > self.d["cash"] else "", *steps[:3], result=when)

    # ----- coach -----
    def s_coach_kpis(self) -> Solution | None:
        s = self._coach()["summary"]
        gap = max(0.0, -self.d["flow_now"])
        if gap < 1:
            return good("Your month already balances.", self._save_step())
        rows = self._levers(3)
        return self.bad(f"Small habits bring {self.fm(s['recurring_monthly_boost'])} a month, and {self.fm(gap)} is missing.", "Do the habits on this page, and add three limits:", *self._limits(rows), gain=s["recurring_monthly_boost"] + self._sum(rows))

    def s_coach_actions(self) -> Solution | None:
        a = sorted(self._real_actions(), key=lambda x: -x["annual_impact"] / max(1, x["effort"]))
        return self.bad(f"{len(a)} actions are open. All at once is too much.", *[f"{'First' if i == 0 else 'Then'}: {x['title']}. {x['target']}." for i, x in enumerate(a[:2])], "Tick off the first one before you begin the second.", result=f"By the estimate on this page, the two are worth about {self.fm(sum(x['annual_impact'] for x in a[:2]))} a year.") if a else None

    def _real_actions(self) -> list[dict[str, Any]]:
        """Without moving money into a reserve: that is saving, not a gain."""
        return [x for x in self._coach()["actions"] if "Buffer" not in x["title"]]

    def _coach(self) -> dict[str, Any]:
        return self.e.memo("coach-plan", lambda: build_self_improvement_plan(self.e))

    def s_chart_coach_matrix(self) -> Solution | None:
        a = self._real_actions()
        if not a:
            return None
        easy = min(a, key=lambda x: (x["effort"], -x["annual_impact"]))
        big = max(a, key=lambda x: x["annual_impact"])
        return self.bad("Effort and effect are far apart, so a wrong start costs motivation.", f"This week, the easiest: {easy['title']}. {easy['target']}.", f"This quarter, the largest: {big['title']}. {big['target']}." if big is not easy else "", result=f"By the estimate on this page: {self.fm(easy['annual_impact'])} a year from the first" + (f" and {self.fm(big['annual_impact'])} from the second." if big is not easy else "."))

    def s_chart_coach_nw(self) -> Solution | None:
        gap = self._year_gap()
        if gap >= 0:
            return good("The path already points upwards.", self._save_step())
        return self._gap_fix(f"On today's path you lose {self.fm(-gap)} a month.", "Compare the real balance with this chart on the last day of every month.")

    def s_chart_it_runway(self) -> Solution | None:
        s = self._shield()
        if s["months_survival"] >= 3:
            return good(f"Without salary you could live for {s['months_survival']:.1f} months.", self._save_step())
        steps, when = self._reserve()
        stop = self._levers(40)
        return self.bad(f"Without salary your money lasts {s['months_survival'] * 30:.0f} days.", steps[0], f"Prepare an emergency month: without everything you can cut it costs {self.fm(self._sum(stop))} less.", "Ask your lenders now how an EMI break works, while you do not need it.", result=when)

    def s_chart_it_blueprint(self) -> Solution | None:
        rows = self._shield()["salary_blueprint"]
        worst = max(rows[1:], key=lambda r: r["actual"] - r["target"])
        over, name = worst["actual"] - worst["target"], worst["bucket"].split(" (")[0]
        if over <= 0:
            return good("Every part of your salary stays within the blueprint.", self._save_step())
        pillar = next((p for p in ("Needs", "Wants", "Luxury") if p.lower() in name.lower()), "Needs")
        cuts = self._levers(2, None, (pillar,))
        loan, x = self._loan_steps() if pillar == "Needs" else ([], 0.0)
        return self.bad(f"{name} take {self.fm(over)} a month more than the blueprint allows.", *self._limits(cuts), *loan[:2], gain=self._sum(cuts) + x)

    def s_chart_it_stepup(self) -> Solution | None:
        x, y = self.d["flow_plan"], self.d["income_now"] * self.d["goal"]["income_growth_pct"] / 100
        return self.bad("Without a fixed date, raising your savings never happens.", self._save_step(), f"Write it into your calendar: in the month of your next raise, add {self.fm(y / 2)} a month.", "Repeat it every year in the same month.", result=self._grow(max(0.0, x) + y / 2))

    # ----- economics -----
    def _eco_or_none(self) -> dict[str, Any] | None:
        d = build_economics(self.e)
        return d if d["available"] else None

    def _sign_fix(self, key: str) -> tuple[list[str], float, str]:
        """Steps for one vital sign."""
        if key == "emi":
            steps, gain = self._loan_steps()
            return steps, gain, ""
        if key == "runway":
            steps, when = self._reserve()
            return steps, 0.0, when
        if key == "card":
            return self._card_steps(), 0.0, "No card interest begins."
        rows = self._levers(3, None, ("Needs",) if key == "needs" else ())
        return [*self._limits(rows), "" if key == "needs" else self._save_step()], max(self._sum(rows), 0.0 if key == "needs" else self.d["saved"]), ""

    def _vitals_fix(self, rank: int) -> Solution | None:
        d = self._eco_or_none()
        if not d or not d["vitals"]["signs"]:
            return None
        order = ("saved", "card", "runway", "emi", "invested", "needs")
        sick = sorted((s for s in d["vitals"]["signs"] if not s["healthy"]), key=lambda s: order.index(s["key"]) if s["key"] in order else 9)
        if not sick:
            return good("All vital signs are in their range.", self._save_step())
        s = sick[min(rank, len(sick) - 1)]
        aim = f"at least {s['low']:g}" if s["low"] is not None else f"at most {s['high']:g}"
        unit = "%" if s["unit"] == "%" else " months"
        steps, gain, result = self._sign_fix(s["key"])
        return self.bad(f"{s['name']}: {s['now']:g}{unit}. It should be {aim}{unit}.", *steps, gain=gain, result=result)

    def s_eco_kpis(self) -> Solution | None:
        return self._vitals_fix(0)

    def s_chart_eco_vitals(self) -> Solution | None:
        return self._vitals_fix(1)

    def s_eco_reading(self) -> Solution | None:
        d = self._eco_or_none()
        sure = next((r for r in d["reading"] if r["sure"] == "Clear"), None) if d else None
        if not d:
            return None
        if self.d["flow_now"] >= 0:
            return good("Your underlying costs fit your income.", self._save_step())
        base = d["signal"]["trend_now"]
        return self._gap_fix((sure["answer"] + " " if sure and "cost" in sure["answer"] else "") + "Even without one-off events you spend more than you earn.", f"Do not wait for a better month. The base itself has to come down from {self.fm(base)} to about {self.fm(base - self.d['saved'])} a month.")

    def s_chart_eco_signal(self) -> Solution | None:
        d = self._eco_or_none()
        s = d and d["signal"]
        if not s:
            return None
        ups = [p for p in s["points"][-12:] if p["surprise"] and p["rest"] > 0]
        if not ups:
            return good("No month of the last year was a real surprise.", f"Your underlying cost is {self.fm(s['trend_now'])} a month. Work on that, not on single months.")
        worst = max(ups, key=lambda p: p["rest"])
        fund = sum(p["rest"] for p in ups) / 12
        return self.bad(f"{len(ups)} surprise{'s' if len(ups) != 1 else ''} cost {self.fm(sum(p['rest'] for p in ups))} on top in the last 12 months.", f"Put {self.fm(fund)} a month into a surprise fund." + (f" The largest, {month_label(worst['ym'])}, was {self.fm(worst['rest'])} above plan." if worst else ""), "Refill the fund after each surprise before you spend on anything new.", *self._limits(self._levers(1)), result="A surprise of the same size is paid without a card or a loan.")

    def s_chart_eco_clock(self) -> Solution | None:
        d = self._eco_or_none()
        c = d and d["clock"]
        if not c or not c.get("available"):
            return None
        last = c["rows"][-1]
        ahead = last["income"] - last["spend"]
        if self.d["flow_now"] >= 0 and ahead > 0:
            return good(f"Income grows {ahead:.0f} points faster than spending.", self._save_step())
        if ahead > 0:
            return self._gap_fix(f"The direction is right, but {self.fm(-self.d['flow_now'])} a month is still missing.", "Use the good phase now: a gap closes more easily while income grows.")
        return self._gap_fix(f"Spending grows {-ahead:.0f} points faster than income.", "Sign no new commitment until this turns.")

    def s_chart_eco_prices(self) -> Solution | None:
        d = self._eco_or_none()
        p = d and d["prices"]
        if not p or not p.get("available"):
            return None
        ups = [x for x in p["items"] if x["effect"] > 0 and self.loud(f"{x['category']} {x['payee']}")][:3]
        if not ups:
            return good("None of your regular payees became clearly more expensive.", "Look again in three months.")
        return self.bad("These became more expensive for you: " + join([f"{x['payee']} ({x['change_pct']:+.0f}% per payment)" for x in ups]) + ".", f"Compare one alternative for {ups[0]['payee']} this week.", "If there is none, use it less often. The price of one payment rose, so every one that you skip counts more.", gain=sum(x["effect"] for x in ups) / 12)

    def s_chart_eco_income(self) -> Solution | None:
        d = self._eco_or_none()
        i = d and d["income"]
        if not i or not i.get("available") or i["real_raise_pct"] is None:
            return None
        gain = self.d["income_now"] * abs(i["real_raise_pct"]) / 100
        if i["real_raise_pct"] < 0:
            return self.bad(f"You can buy {-i['real_raise_pct']:.1f}% less with your income than a year ago.", f"Ask for at least {self.fm(gain)} a month more. That only brings you back to level.", *self._limits(self._levers(1)), gain=gain)
        return good(f"Your income grew {i['real_raise_pct']:.1f}% more than your prices, about {self.fm(gain)} a month.", self._raise_step())

    def s_chart_eco_movers(self) -> Solution | None:
        d = self._eco_or_none()
        m = d and d["movers"]
        up = max((r for r in m["rows"] if r["change"] > 0 and self.loud(r["category"])), key=lambda r: r["change"], default=None) if m else None
        if not up:
            return good("No category that counts became more expensive.", self._save_step())
        n = up["n_now"] / 12
        steps, gain = self._fix(up["category"])
        how = f"It rose through larger payments. Set a limit of {self.fm(up['before'] / max(1, up['n_before']))} per payment, as in the year before." if abs(up["size"]) > abs(up["volume"]) else f"It rose through more payments. Go back from {n:.0f} to {up['n_before'] / 12:.0f} a month."
        return self.bad(f"{up['category']} costs {self.fm(up['change'] / 12)} a month more than a year ago.", *steps, how, gain=gain)

    def s_chart_eco_elasticity(self) -> Solution | None:
        d = self._eco_or_none()
        x = d and d["elasticity"]
        if not x or not x.get("available"):
            return None
        rows = [r["category"] for r in x["rows"] if r["kind"] in ("Luxury", "Rises with income") and self.loud(r["category"])]
        cuts = self._levers(3, set(rows))
        raise_ = self.d["income_now"] * self.d["goal"]["income_growth_pct"] / 100
        if not cuts:
            return good("None of your free choices grows with your income.", f"Your next raise can go to savings in full, about {self.fm(raise_)} a month.")
        return self.bad(f"{join([c['category'] for c in cuts])} {'grows' if len(cuts) == 1 else 'grow'} faster than your income, so a raise disappears there.", *self._limits(cuts), f"Keep these limits after your next raise of about {self.fm(raise_)} a month.", gain=self._sum(cuts))

    def s_chart_eco_response(self) -> Solution | None:
        d = self._eco_or_none()
        r = d and d["response"]
        if not r or not r.get("available"):
            return None
        first = "the card" if self.d["card"] > self.d["cash"] else "your reserve"
        return self.bad(f"About {max(0, r['after_3']['share']):.0f} of every extra 100 are spent within three months, although the range is wide." if r["after_3"]["share"] > 0 else "Extra income leaves no visible trace in your savings.", f"Decide now, before the money comes: 50 of every extra 100 go to {first}, 30 to the goal, and 20 are free.", "Make the transfer on the day the money arrives.", result=f"From an extra {self.fm(r['typical'] / 2)}, {self.fm(r['typical'] * 0.4)} stays with you.")

    def s_chart_eco_memory(self) -> Solution | None:
        d = self._eco_or_none()
        m = d and d["memory"]
        if not m or not m["lags"]:
            return None
        one = m["lags"][0]
        if one["clear"] and one["r"] > 0:
            week = (self.d["living"] - self.d["saved"]) / 4.35
            return self.bad("One costly month pulls the next one up.", f"After a costly month, fix a total of {self.fm(week)} for the first week. It breaks the chain.", "Write down which costs of that month will come again, and which will not.", *self._limits(self._levers(1)), gain=self._sum(self._levers(1)))
        return good("A costly month does not pull the next one up.", "Go back to the usual plan at once after a bad month.")

    def s_chart_eco_ridges(self) -> Solution | None:
        d = self._eco_or_none()
        r = d and d["ridges"]
        if not r or not r.get("available"):
            return None
        a, b = r["rows"][max(0, len(r["rows"]) - 4)], r["rows"][-1]
        if b["median"] <= a["median"] * 1.2:
            return good(f"Your middle payment hardly changed since {a['year']}.", f"Keep everyday spending near {self.fm(self._free() / 30)} a day.")
        rows = self._levers(3)
        return self.bad(f"Your middle payment rose from {self.fm(a['median'])} in {a['year']} to {self.fm(b['median'])} in {b['year']}. Many small steps up are hard to notice.", *[f"{c['category']}: {c['how']}" if c["how"] else self._limit(c) for c in rows], gain=self._sum(rows))

    def s_chart_eco_stress(self) -> Solution | None:
        d = self._eco_or_none()
        s = d and d["stress"]
        if not s or not s["events"]:
            return None
        open_ = sorted((e for e in s["events"] if e["covered_pct"] < 100), key=lambda e: e["cost"])
        if not open_:
            return good("Your cash covers each of these events.", "Keep it apart from daily money.")
        short = open_[0]["cost"] - s["cash"]
        return self.bad(f"Your cash covers {s['covered']} of {len(s['events'])} events.", f"First stage: \"{open_[0]['name']}\" costs {self.fm(open_[0]['cost'])}. {self.fm(short)} is missing.", f"Next stage: \"{open_[1]['name']}\" at {self.fm(open_[1]['cost'])}." if len(open_) > 1 else "", *self._limits(self._levers(1)), result=self._months_to(short))

    def s_table_eco_stats(self) -> Solution | None:
        d = self._eco_or_none()
        if not d or not d["table"]:
            return None
        up = {r["category"] for r in d["table"] if r["steady"] and r["trend_pct"] > 0 and not r["emi"] and self.loud(r["category"])}
        cuts = self._levers(3, up)
        if not cuts:
            return good("Nothing that you can change grows steadily.", self._save_step())
        return self.bad(f"{join([c['category'] for c in cuts])} {'grows' if len(cuts) == 1 else 'grow'} year after year. A steady rise does not stop by itself.", *self._limits(cuts), f"Let {'it' if len(cuts) == 1 else 'them'} rise by at most {self.d['goal']['price_rise_pct']:g}% a year from there.", gain=self._sum(cuts))

    # ----- goal planner -----
    def _goal_ways(self) -> list[str]:
        """Without returns that nobody can count on."""
        return [f"{w['title']}: {w['text']}" for w in self.d["ways"] if w["value"] and not (w["key"] == "return" and w["value"] > 12) and w["key"] != "target"]

    def _loses_value(self) -> bool:
        """The goal keeps its value, but the return is lower than the rise in prices."""
        g = self.d["goal"]
        return bool(g["keep_value"]) and g["return_pct"] < g["price_rise_pct"]

    def _assumption_step(self) -> str:
        g = self.d["goal"]
        return f"Check two numbers in Settings, under Goal: a return of {g['return_pct']:g}% is lower than a price rise of {g['price_rise_pct']:g}%, so your savings lose value every year. The Economist's View shows how fast your own prices really rise." if self._loses_value() else ""

    def _honest_step(self) -> str:
        """The target that the plan can reach, in the money in which the user enters it."""
        d, g = self.d, self.d["goal"]
        final = max(0.0, d["final_most"])
        today = final / (1 + g["price_rise_pct"] / 100) ** g["years"] if g["keep_value"] else final
        return f"Realistic for {g['years']} years is a target of {self.fm(today)}" + (f" in today's money, which will be {self.fm(final)} then." if g["keep_value"] else ".")

    def s_goal_answer(self) -> Solution | None:
        d = self.d
        if d["reachable"] and d["saved"] < 1:
            return good("Your habits of today are enough for this goal.", self._save_step())
        cuts = self._limits(self._levers(3))
        if d["reachable"]:
            return self.bad(f"The goal works only with {self.fm(d['saved'])} a month less spending.", *cuts, self._save_step(), result=f"{self.fm(d['goal_amount'])} by {month_label(d['reached'] or d['end'])}.")
        if not d["no_debt"]:
            steps, gain = self._loan_steps()
            return self.bad("Even with every cut some months end with new debt.", *steps, *cuts[:1], gain=gain)
        return self.bad(f"{self.fm(d['goal_amount'] - max(0, d['final_most']))} is missing at the end, even with every cut.", "Set all limits in the table below. They are the base of every way.", self._assumption_step(), self._honest_step(), "Or use another way: " + " ".join(self._goal_ways()[:2]) if self._goal_ways() else "", result=f"With all limits alone you reach {self.fm(max(0, d['final_most']))} of {self.fm(d['goal_amount'])}.")

    def s_goal_kpis(self) -> Solution | None:
        d = self.d
        if d["flow_now"] >= 0 and d["reachable"]:
            return good(f"{self.fm(d['flow_now'])} a month is left over today.", self._save_step())
        return self.bad(f"Today {self.fm(max(0, -d['flow_now']))} a month is missing before you can save anything." if d["flow_now"] < 0 else "What is left over today is not enough.", *self._limits(self._levers(3)), "Count on smaller raises too: " + f"with {d['slow_raise']:g}% a year the plan ends at {self.fm(max(0, d['final_slow']))}.", gain=d["saved"])

    def s_chart_goal_path(self) -> Solution | None:
        d = self.d
        if d["reached"] and d["saved"] < 1:
            return good("Your path reaches the target.", self._save_step())
        check = add_months(d["start"], 5)
        point = next((p for p in d["path"] if p["ym"] == check), None)
        return self.bad(f"On today's path you end at {self.fm(d['final_today'])}.", "Start with the first limit now. Every month of waiting costs " + f"{self.fm(d['saved'])}.", f"Check yourself in {month_label(check)}: your savings should be about {self.fm(max(0, point['plan']))}." if point else "", "If you are below the line then, lower one more limit or give the goal one more year.", result=f"The plan ends at {self.fm(d['final'])}, which is {self.fm(d['final'] - d['final_today'])} more.")

    def s_chart_goal_bridge(self) -> Solution | None:
        d = self.d
        if d["flow_now"] >= 0 and d["saved"] < 1:
            return good("Nothing has to be bridged.", self._save_step())
        later = [s for s in d["bridge"] if s["kind"] == "loan"]
        return self.bad(f"You start at {self.fm(d['flow_now'])} a month." if d["flow_now"] < 0 else f"You start with {self.fm(d['flow_now'])} a month, and the goal needs more.", *self._limits(self._levers(2)), *[f"From {month_label(s['when'])}: raise the transfer by {self.fm(s['amount'])}, because {s['name']}." for s in later if s["amount"] > 0][:2], gain=d["saved"])

    def s_chart_goal_cuts(self) -> Solution | None:
        rows = self._levers(3)
        if self.d["saved"] < 1 or not rows:
            return good("No cut is needed for this goal.", self._save_step())
        return self.bad(f"{self.fm(self.d['saved'])} a month has to come from {sum(c['cut'] >= 1 for c in self.d['cuts'])} categories.", *[f"{self._limit(c)} {self._payee_step(c['category'])}".strip() for c in rows], gain=self._sum(rows))

    def s_table_goal_cuts(self) -> Solution | None:
        rows = self._levers(40)
        if self.d["saved"] < 1 or not rows:
            return good("Every category can stay as it is.", self._save_step())
        half = [c for c in rows if c["pillar"] in ("Luxury", "Wants")]
        return self.bad("A list of limits helps only when it is checked.", "This month change only luxuries and wants: " + ", ".join(f"{c['category']} {self.fm(c['new'])}" for c in half[:5]) + "." if half else "", "Next month add the needs. Check each limit on the 10th and the 20th.", "If a limit does not work twice, enter your own in Settings, under Categories. The others adjust.", gain=self._sum(half))

    def s_chart_goal_loans(self) -> Solution | None:
        if not self.d["loans"]:
            return good("You have no running EMI.", self._save_step())
        steps, gain = self._loan_steps()
        return self.bad(f"EMIs take {self.d['emi_now'] / self.d['income_now'] * 100:.0f}% of your income while you want to save.", *steps, gain=gain)

    def s_chart_goal_frontier(self) -> Solution | None:
        p = self.d["frontier"]["points"]
        gap = max(0.0, -self.d["flow_now"])
        half = next((x for x in p[10:] if x["cut"] >= gap), p[-1])  # Less than this would mean new debt.
        if self.d["saved"] < 1:
            return good("The goal needs no cut, so you can stay on the left.", self._save_step())
        return self.bad("Going to the maximum at once is hard to keep up.", f"Start with {self.fm(half['cut'])} a month less, {'just enough to stop new debt' if gap >= 1 else 'about half of what is possible'}, mostly from {join([c['category'] for c in self._levers(3, None, ('Luxury', 'Wants'))])}.", f"After three months go on to {self.fm(self.d['saved'])}." if self.d["saved"] > half["cut"] else "", result=f"The first stage alone ends at {self.fm(max(0, half['final']))}, the whole plan at {self.fm(max(0, self.d['final']))}.")

    def s_goal_ways(self) -> Solution | None:
        d = self.d
        if d["reachable"]:
            return good("The goal can be reached. These ways make it easier.", *self._goal_ways()[:2])
        by = {w["key"]: w for w in d["ways"]}
        t, more = by["time"]["value"], by["income"]["value"]
        cheaper = self._loan_steps()
        return self.bad("Cuts alone are not enough, so one more lever is needed.", f"Safest: give it {t} years." if t else self._assumption_step(), self._honest_step(), f"Or earn {self.fm(more)} a month more, for example with a side job or a better salary." if more else "", cheaper[0][0], result=f"More time or more income, together with all limits, reaches {self.fm(d['goal_amount'])}." if t and more else f"A target that you can reach is worth more than one that you give up after three months.")

    def s_chart_goal_heat(self) -> Solution | None:
        d = self.d
        own = [c for c in d["heat"]["cells"] if c["rate"] == max(0, d["goal"]["return_pct"] - 4)] or [c for c in d["heat"]["cells"] if c["rate"] == min(x["rate"] for x in d["heat"]["cells"])]
        safe = next((c for c in sorted(own, key=lambda c: c["years"]) if c["pct"] >= 100), None)
        if d["reachable"] and d["final_low"] >= d["goal_amount"]:
            return good("The goal holds even with a low return.", self._save_step())
        if self._loses_value():
            return self.bad(f"No square helps while prices rise by {d['goal']['price_rise_pct']:g}% and your money earns {d['goal']['return_pct']:g}%. Time then works against you.", self._assumption_step(), self._honest_step(), "Money for more than five years can take a little more risk for a higher return. Money for less than three years should not.", result="With a return above the price rise, every additional year helps again.")
        return self.bad(f"The plan needs a return of {d['goal']['return_pct']:g}% every year, and nobody can promise that.", f"Plan with {safe['years']} years. Then {safe['rate']:g}% a year is enough." if safe else "Lower the target or add income, because even much more time is not enough at a low return.", "Click that square to see what it changes.", "Spread the money over time and do not sell in a bad year.", result=f"The plan then holds even if the return is {d['goal']['return_pct'] - safe['rate']:g} points lower than hoped." if safe else "")

    def s_goal_steps(self) -> Solution | None:
        steps = self.d["steps"]
        return self.bad(f"{len(steps)} steps are too many for one evening.", *[f"{s['when']}: {s['title']}. {s['do']}" for s in steps[:2]], "Open this page again on the last day of the month and do the next two.", result=self._gain(self.d["saved"])) if steps else good("There is nothing left to do for this goal.")
