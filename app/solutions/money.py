"""Solutions for the pages about today's money: overview, drilldown, buckets, dates, accounts, and the gallery."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Any

from app.deep_insights import build_cfp_advisory
from app.loans import month_label
from app.panel_details import MONTHS, join
from app.predictive import build_bill_calendar, build_unusual_payments
from app.purpose import value_of
from app.recurring import build_one_time
from app.solutions.base import Solution, SolutionTools, good

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class MoneySolutions(SolutionTools):
    # ----- helpers -----
    def _last_year(self) -> list[Any]:
        window = set(self.recent)
        return [t for t in self.all if t.ym in window]

    def _choice(self, category: str) -> bool:
        """True for spending that can be changed: no EMI, no contract, not protected."""
        row = self._row(category)
        return bool(row) and row["cut"] >= 1

    def _net(self) -> tuple[int, int, float]:
        """(short months, months, average left over) of the last 12 complete months."""
        rows = [self.cash[m] for m in self.recent if m in self.cash]
        return sum(r["net"] < 0 for r in rows), len(rows), statistics.fmean(r["net"] for r in rows) if rows else 0.0

    def _limit_fix(self, problem: str, n: int = 3, among: Any = None, pillars: tuple[str, ...] = (), *more: str) -> Solution | None:
        rows = self._levers(n, among, pillars)
        return self.bad(problem, *self._limits(rows), *more, gain=self._sum(rows)) if rows else None

    def _once_part(self, gap: float) -> str:
        """How much of a gap came from purchases that do not come back."""
        once = min(gap, build_one_time(self.e)["last_12m"] / 12)
        return f" One-time purchases made {self.fm(once)} of that, so the usual gap is {self.fm(gap - once)}." if once >= self.e.profile.scaled(1000) else ""

    # ----- overview -----
    def s_kpi_grid(self) -> Solution | None:
        if not self.total_income:
            return None
        kept = self.total_income - self.total_spend + max(self._pillars().get("Savings", 0.0), 0.0)
        share = kept / self.total_income * 100
        if share >= self.e.profile.rule("keep_pct"):
            return good(f"You kept {share:.0f}% of your income in {self.where}. A healthy share is {self.e.profile.rule('keep_pct')}% or more.", self._save_step())
        rows = self._levers(3)
        return self.bad(f"You kept {share:.0f}% of your income in {self.where}. A healthy share is {self.e.profile.rule('keep_pct')}%." if share >= 0 else f"{self.fm(-kept)} more was used up than earned in {self.where}.", *self._limits(rows), self._save_step(), gain=self.d["saved"] or self._sum(rows))

    def s_chart_sankey(self) -> Solution | None:
        if not self.total_income or not self.spend:
            return None
        over = self.total_spend - self.total_income
        if over <= 0:
            return good(f"All flows together stay below your income in {self.where}.", self._save_step())
        steps, gain = [], 0.0
        for c in [c for c, _ in self.spend.most_common() if self.loud(c)][:3]:
            fix, x = self._fix(c)
            if fix[0] not in steps:
                steps.append(fix[0])
                gain += x if self._choice(c) or self.e.profile.is_financing(c) else 0.0
        return self.bad(f"{self.fm(over)} more flowed out than came in during {self.where}. The widest bands decide this, not the thin ones.", *steps, gain=gain)

    def s_chart_surplus(self) -> Solution | None:
        short, n, avg = self._net()
        if not n:
            return None
        cap = self.d["living"] - self.d["saved"]
        if avg >= 0:
            return good(f"{n - short} of the last {n} months ended with money left.", self._save_step())
        return self.bad(f"{short} of the last {n} months ended red, by {self.fm(-avg)} on average.",
                        f"Make next month green with one number: {self.fm(cap)} for everything except EMIs and policies. It is {self.fm(self.d['living'])} now.",
                        f"Split it into weeks and check every Sunday: {self.fm(cap / 4.35)} a week.",
                        "If a week goes over, take the difference from the next week, not from a card.", gain=self.d["saved"])

    def s_chart_cashflow(self) -> Solution | None:
        short, n, avg = self._net()
        if not n:
            return None
        if avg >= 0:
            return good(f"Income covered spending in {n - short} of the last {n} months.", self._save_step())
        paid = sum(p["monthly"] for p in self.d["people"])
        rows = self._levers(3)
        return self.bad(f"Spending was above income in {short} of the last {n} months, by {self.fm(-avg)} a month." + self._once_part(-avg) + (f" The {self.fm(paid)} a month that people pay back covers part of it." if paid else ""),
                        *self._limits(rows), *[self._payee_step(c["category"]) for c in rows[:1]], "Follow the smaller limits on the Goal Planner page too; they bring the rest." if self.d["saved"] > self._sum(rows) + 1 else "", gain=max(self.d["saved"], self._sum(rows)))

    def s_chart_yearly_evo(self) -> Solution | None:
        by: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for t in self.all:
            by[t.year][0] += t.earned
            by[t.year][1] += t.spend
        years = [y for y in sorted(by) if by[y][0] > 0 and y < self.e.transactions[-1].year]
        if len(years) < 4:
            return None
        a, b = years[-4], years[-1]
        gi, gs = ((by[b][k] / by[a][k]) ** (1 / 3) * 100 - 100 if by[a][k] > 0 else 0.0 for k in (0, 1))
        growth = self.d["goal"]["income_growth_pct"]
        raise_ = self.d["income_now"] * growth / 100
        plan = f"Your next raise of {growth:g}% would be {self.fm(raise_)} a month. Send {self.fm(raise_ / 2)} of it to savings in the first month, before you get used to it." if raise_ >= 1 else ""
        if gs <= gi:
            return good(f"Income grew {gi:.0f}% a year and spending {gs:.0f}%.", plan)
        top = self._levers(1)
        return self.bad(f"Spending grew {gs:.0f}% a year and income only {gi:.0f}%. At this pace no raise is ever enough.", plan, *self._limits(top), "Allow a category to grow only by the rise in prices, and check that once a year.", gain=self._sum(top))

    def s_chart_overview_inc_donut(self) -> Solution | None:
        if not self.income:
            return None
        top, amt = self.income.most_common(1)[0]
        share = amt / self.total_income * 100
        if share < 80:
            return good(f"No single source brings more than {share:.0f}% of your income.", "Protect the steady ones first.")
        stop = sum(c["now"] for c in self.d["cuts"] if c["pillar"] in ("Wants", "Luxury") and not c["keep"])
        steps, when = self._reserve()
        return self.bad(f"{share:.0f}% of your income depends on {top}. If it stops, everything stops.", steps[0], f"Write down today what you would stop at once: wants and luxuries are {self.fm(stop)} a month.", "Keep your profile and contacts up to date, so that a new job takes weeks and not months.", result=when)

    def s_chart_overview_inc_bars(self) -> Solution | None:
        months: dict[str, set[str]] = defaultdict(set)
        amt: Counter[str] = Counter()
        for t in self._last_year():
            if t.earned:
                months[t.category].add(t.ym)
                amt[t.category] += t.earned
        rest = Counter({c: v for c, v in amt.items() if len(months[c]) < 10})
        extra = sum(rest.values())
        if not amt:
            return None
        if extra < self.e.profile.scaled(5000):
            return good("Almost all of your income arrives every month, so you can plan with it.", self._save_step())
        first = "the card" if self.d["card"] > self.d["cash"] else "your reserve"
        return self.bad(f"{self.fm(extra)} arrived irregularly in the last 12 months ({join([c for c, _ in rest.most_common(3)])}) and had no fixed job.", f"Plan the month only with {self.fm(sum(v for c, v in amt.items() if c not in rest) / max(1, len(self.recent)))}, your steady income.",
                        f"Send everything else to {first} on the day it arrives.", gain=extra / max(1, len(self.recent)))

    def s_chart_overview_donut(self) -> Solution | None:
        top = next((c for c, _ in self.spend.most_common() if self.loud(c)), None)
        if not top:
            return None
        steps, gain = self._fix(top)
        mine = self._changeable(self.spend)
        if mine and mine != top and not self._choice(top):
            row = self._row(mine)
            steps, gain = [*steps[:1], f"The largest slice that you can change is {mine}. Its new limit is {self.fm(row['new'])} a month instead of {self.fm(row['now'])}.", self._payee_step(mine)], gain + row["cut"]
        return self.bad(f"{top} is the largest slice, with {self.pct(self.spend[top], self.total_spend)} of spending in {self.where}.", *steps, gain=gain)

    def s_chart_overview_bars(self) -> Solution | None:
        up = next((m for m in self.movers() if m[0] > self.e.profile.scaled(500)), None)
        if up:
            steps, gain = self._fix(up[1])
            return self.bad(f"{up[1]} costs {self.fm(up[0])} a month more than usual.", *steps, gain=gain)
        return self._limit_fix(f"A few categories decide where your money goes in {self.where}, and three of them can give the most.", 3, None, (), "Leave the small ones alone; they are not worth the effort.")

    # ----- drilldown -----
    def s_chart_cat_trends(self) -> Solution | None:
        years = [y for y in self.e.years if y < self.e.transactions[-1].year]
        if len(years) < 4:
            return None
        a, b = years[-4], years[-1]
        by: dict[str, Counter[int]] = defaultdict(Counter)
        for t in self.all:
            by[t.category][t.year] += t.spend
        c = max(filter(self.loud, by), key=lambda c: by[c][b] - by[c][a])
        steps, gain = self._fix(c)
        mine = max((x for x in by if self._choice(x) and self.loud(x)), key=lambda x: by[x][b] - by[x][a], default=None)
        if mine and mine != c and not self._choice(c):
            steps, gain = [*steps[:2], f"Of what you can change, {mine} grew most: from {self.fm(by[mine][a])} to {self.fm(by[mine][b])} a year. New limit: {self.fm(self._row(mine)['new'])} a month."], gain + self._row(mine)["cut"]
        return self.bad(f"{c} costs {self.fm(by[c][b] - by[c][a])} a year more than in {a}.", *steps, gain=gain)

    def s_chart_drilldown(self) -> Solution | None:
        mine = self._changeable(self.spend)
        if not mine:
            return good("Nothing here can be cut without harm.", self._save_step())
        steps, gain = self._fix(mine)
        return self.bad(f"{mine} is the largest category here that you can change. It costs {self.fm(self._row(mine)['now'])} a month now.", *steps, "Click the category in the chart to see every payee.", gain=gain)

    def s_chart_drilldown_inc(self) -> Solution | None:
        by: dict[str, Counter[str]] = defaultdict(Counter)
        for t in self._last_year():
            by[t.category][t.ym] += t.earned
        top = max(by, key=lambda c: sum(by[c].values()), default=None)
        if not top or len(by[top]) < 6:
            return good("No single source pays you every month, so there is no regular amount to check.", self._raise_step())
        usual = statistics.median(by[top].values())
        low = min(self.recent[-3:], key=lambda m: by[top][m])
        drop = usual - by[top][low]
        if drop > 0.05 * usual:
            return self.bad(f"{top} was {self.fm(drop)} below your usual {self.fm(usual)} in {month_label(low)}.", f"Compare the payslip of {month_label(low)} with the month before: days, tax, and deductions.", "If something is missing, ask for the correction in writing this month.", result=f"Up to {self.fm(drop)} comes back, and the mistake does not repeat itself.")
        return good(f"The last three payments of {top} are as high as usual, about {self.fm(usual)} a month.", self._raise_step(), "Compare every payslip with the one before; a wrong deduction is easy to miss.")

    def _raise_step(self) -> str:
        x, first = self.d["income_now"] * self.d["goal"]["income_growth_pct"] / 100, "the gap" if self.d["flow_now"] < 0 else "savings"
        used = f"The last raise is used up already, because {self.fm(-self.d['flow_now'])} a month is still missing. " if self.d["flow_now"] < 0 else ""
        return f"{used}Give the next one a job today: of about {self.fm(x)} a month, half goes to {first}." if x >= 1 else self._save_step()

    # ----- buckets -----
    def _plan_group(self, *pillars: str) -> tuple[float, float]:
        rows = [g for g in self.d["groups"] if g["pillar"] in pillars]
        return sum(g["now"] for g in rows), sum(g["cut"] for g in rows)

    def s_bucket_kpis(self) -> Solution | None:
        now, cut = self._plan_group("Wants", "Luxury")
        if now < 1:
            return good("Almost nothing goes to wants or luxury.", self._save_step())
        return self._limit_fix(f"Things you choose freely cost {self.fm(now)} a month now, {now / self.d['income_now'] * 100:.0f}% of your income.", 3, None, ("Wants", "Luxury"), f"Together all wants and luxuries may cost {self.fm(now - cut)} a month." if cut >= 1 else "")

    def _future_share(self) -> float:
        spent, saved = 0.0, 0.0
        for t in self._last_year():
            spent += t.spend
            saved += t.spend if t.pillar == "Savings" else 0.0
        return saved / spent * 100 if spent > 0 else 0.0

    def s_chart_bucket_donut(self) -> Solution | None:
        share = self._future_share()
        if share >= self.e.profile.rule("keep_pct"):
            return good(f"{share:.0f} of every 100 went to your future in the last 12 months.", self._save_step())
        want = self.d["income_now"] * self.e.profile.rule("keep_pct") / 100
        return self.bad(f"Only {share:.0f} of every 100 went to your future in the last 12 months. {self.e.profile.rule('keep_pct')} is a healthy share, about {self.fm(want)} a month.", *self._limits(self._levers(2, None, ("Luxury", "Wants"))), self._save_step(), gain=self.d["saved"])

    def s_chart_bucket_bench(self) -> Solution | None:
        p = self._pillars()
        total = sum(p.values())
        if not total or not self.months:
            return None
        gap = (p["Needs"] - 0.5 * total) / len(self.months)
        if gap <= 0:
            return good("Needs stay within half of your spending.", self._save_step())
        rows = self._levers(2, None, ("Needs",))
        loan, x = self._loan_steps()
        return self.bad(f"Needs are {self.fm(gap)} a month above the guide of 50%.", *self._limits(rows), loan[0], gain=self._sum(rows) + x)

    def s_chart_bucket_yearly(self) -> Solution | None:
        by: dict[int, Counter[str]] = defaultdict(Counter)
        for t in self.all:
            by[t.year][t.pillar] += t.spend
        share = {y: c["Savings"] / sum(c.values()) * 100 for y, c in by.items() if sum(c.values()) > 0}
        if len(share) < 3:
            return None
        best, now = max(share, key=lambda y: share[y]), max(share)
        if share[now] >= self.e.profile.rule("keep_pct"):
            return good(f"{share[now]:.0f}% goes to your future in {now}.", self._save_step())
        ended = next((x for x in self._active() if x["latest_end"] and x["latest_end"] <= self.d["end"]), None)
        return self.bad(f"Your future gets {share[now]:.0f}% in {now}. In {best} it was {share[best]:.0f}%.", self._save_step(), f"When {ended['loan']} ends around {month_label(ended['latest_end'])}, add its {self.fm(ended['emi'])} a month to the transfer." if ended else "", "Buy in every month, also in small amounts. One large year does not replace the habit.", result=self._grow(self.d["flow_plan"]))

    def s_table_bucket_cats(self) -> Solution | None:
        small = [v for v in self.spend.values() if v < 0.01 * self.total_spend]
        if len(self.spend) < 5:
            return None
        rows = self._levers(5)
        return good(f"The {len(small)} small categories need no work. They are {self.pct(sum(small), self.total_spend)} of your spending.", "Check only these once a month: " + ", ".join(f"{c['category']} (limit {self.fm(c['new'])})" for c in rows) + "." if rows else "", result=self._gain(self._sum(rows)))

    def s_chart_util_weekly(self) -> Solution | None:
        w = self._weeks()
        if not self.total_spend:
            return None
        top = max(w, key=lambda k: w[k])
        share = w[top] / self.total_spend * 100
        if share < 33:
            return good("Your spending is spread evenly over the month.", f"Keep it that way with {self.fm(self._free() / 4.35)} a week for everyday things.")
        return self.bad(f"Week {top + 1} takes {share:.0f}% of the money, so the other weeks start with too little.", *self._bill_steps(), f"Give every week the same {self.fm(self._free() / 4.35)} for everyday things.", result="Every week starts with the same amount, and the last one needs no card.")

    def _bill_steps(self) -> list[str]:
        b = build_bill_calendar(self.e)
        return [f"On salary day, move {self.fm(b['committed_per_month'])} for regular bills to a separate account and pay them only from there."] if b["available"] and b["commitments"] else []

    def s_chart_util_alloc24(self) -> Solution | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))[-24:]]
        if len(rows) < 12:
            return None
        full = sum(r["net"] < 0 for r in rows)
        if full <= len(rows) / 4:
            return good(f"Money was left over in {len(rows) - full} of the last {len(rows)} months.", self._save_step())
        return self.bad(f"In {full} of the last {len(rows)} months nothing was left at the end.", *self._limits(self._levers(2)), self._save_step(), "Treat that transfer like an EMI: it is paid first, in every month.", gain=self.d["saved"])

    # ----- dates -----
    def _big_days(self) -> tuple[float, int, float, Counter[str]]:
        """Days of the last 12 months on which you chose to spend a lot: (limit, days, amount, categories)."""
        limit = max(self._free() / 30 * 5, self.e.profile.scaled(1000))
        day: dict[str, Counter[str]] = defaultdict(Counter)
        for t in self._last_year():
            if t.spend > 0 and self._choice(t.category) and self.loud(t.category):
                day[t.date_str][t.category] += t.spend
        big = [c for c in day.values() if sum(c.values()) > limit]
        cats: Counter[str] = Counter()
        for c in big:
            cats.update(c)
        return limit, len(big), sum(cats.values()), cats

    def s_chart_daily_high(self) -> Solution | None:
        d = self._days()
        if len(d) < 5:
            return None
        items = self._pots()
        limit, *_ = self._big_days()
        return self.bad(f"Three days alone took {self.pct(sum(v for _, v in d.most_common(3)), self.total_spend)} of the money in {self.where}. A single day can undo months of saving.",
                        "Put known large costs on a calendar one month ahead" + (f": {join([i['category'] for i in items[:3]])}." if items else "."),
                        f"Save for the first one every month: {self.fm(items[0]['save'])} for {items[0]['category']}." if items else "", f"For anything unplanned above {self.fm(limit)}, wait seven days before you pay.",
                        result=f"In a year {self.fm(items[0]['save'] * 12)} is ready for {items[0]['category']}. What costs more has to wait." if items else "Large days are planned and no longer a surprise.")

    def s_chart_dom(self) -> Solution | None:
        first = sum(t.spend for t in self.rows if t.date.day <= 10)
        if not self.total_spend:
            return None
        if first / self.total_spend < 0.45:
            return good("The first ten days take no more than their share.", f"Keep everyday spending near {self.fm(self._free() / 30)} a day.")
        save = self.d["flow_plan"]
        return self.bad(f"{self.pct(first, self.total_spend)} is gone after ten days, so the rest of the month runs on what is left.", *self._bill_steps(), f"Move {self.fm(save)} to savings on the same day." if save >= 1 else "", f"What remains is {self.fm(self._free() / 30)} a day for everyday things. Look at it once a week.", result="From day 11 on you know exactly what is free to spend.")

    def s_table_high_dates(self) -> Solution | None:
        limit, n, amount, cats = self._big_days()
        if not n:
            return good(f"In the last 12 months no day with free choices went above {self.fm(limit)}.", "Keep it that way.")
        gain = amount / max(1, len(self.recent)) / 4
        return self.bad(f"On {n} days of the last 12 months you chose to spend more than {self.fm(limit)}, {self.fm(amount)} in all. Most of it was {join([c for c, _ in cats.most_common(3)])}.",
                        f"Wait seven days before any unplanned payment above {self.fm(limit)}. Many of them are no longer wanted after that.", "Choose such a day in advance, and allow only one a month.", result=f"Leaving out one in four brings {self._gain(gain)}")

    def s_chart_heatmap(self) -> Solution | None:
        by: dict[int, list[float]] = defaultdict(list)
        for m in self.e.complete_months(sorted(self.cash))[-60:]:
            by[int(m[5:])].append(self.cash[m]["expense"])
        med = {k: statistics.median(v) for k, v in by.items() if len(v) >= 3}
        if len(med) < 6:
            return None
        hi, usual = max(med, key=lambda k: med[k]), statistics.median(med.values())
        extra = med[hi] - usual
        if extra < 0.1 * usual:
            return good("No calendar month is much more expensive than the others.", "One steady monthly budget is enough.")
        left = (hi - self.e.transactions[-1].date.month) % 12 or 12
        return self.bad(f"{MONTHS[hi]} usually costs {self.fm(extra)} more than a normal month.", f"Put {self.fm(extra / left)} aside every month until {MONTHS[hi]}, {left} month{'s' if left != 1 else ''} from now.", f"Open {MONTHS[hi]} of last year in this chart and list what is sure to come again.", result=f"{MONTHS[hi]} costs you no card debt and no sold investment.")

    def s_chart_weekday(self) -> Solution | None:
        amt: Counter[int] = Counter()
        for t in self._last_year():
            if t.spend > 0 and not t.once and self._choice(t.category):
                amt[t.weekday] += t.spend
        if len(amt) < 7:
            return None
        top, mean = max(amt, key=lambda k: amt[k]), sum(amt.values()) / 7
        if amt[top] < 1.4 * mean:
            return good("In the last 12 months no weekday stands out in what you choose to spend.", f"A daily budget of {self.fm(self._free() / 30)} works on every day.")
        gain = (amt[top] - mean) / max(1, len(self.recent)) / 2
        return self.bad(f"On {WEEKDAYS[top]}s you choose to spend {amt[top] / mean:.1f} times as much as on other days.", f"Set a {WEEKDAYS[top]} limit of {self.fm((amt[top] + mean) / 2 / 52)}; it is {self.fm(amt[top] / 52)} now.", "Write the list the evening before and buy only what is on it.", gain=gain)

    # ----- insights and accounts -----
    def s_insight_cards(self) -> Solution | None:
        now = sum(c["now"] - c["fixed"] for c in self.d["cuts"] if not c["keep"]) / 30
        new = self._free() / 30
        if now - new < 1:
            return good(f"Everyday choices cost {self.fm(now)} a day, and your goal needs no less.", self._save_step())
        return self.bad(f"Everyday choices cost {self.fm(now)} a day, without EMIs, bills, and health.", f"Live on {self.fm(new)} a day. That is {self.fm(new * 7)} a week.", "Load the weekly amount into one wallet or one account and pay everyday things only from there.", gain=(now - new) * 30)

    def s_chart_assets_debt(self) -> Solution | None:
        s = self.e.get_account_balances()["assets_vs_debt"]
        if len(s) < 12:
            return None
        cash, needs = self.d["cash"], self._needs()
        if cash >= needs and cash > self.d["card"]:
            return good(f"Your accounts hold {self.fm(cash)}, more than one month of needs.", *self._reserve(3)[0][:1])
        steps, when = self._reserve()
        return self.bad(f"Your accounts hold {self.fm(cash)}, and one month of needs costs {self.fm(needs)}.", self._card_steps()[0] if self.d["card"] >= 1 else "", steps[0], steps[-1], result=when)

    def s_chart_pareto(self) -> Solution | None:
        run, top = 0.0, []
        for c, v in self.spend.most_common():
            run += v
            top.append(c)
            if run >= 0.8 * self.total_spend:
                break
        return self._limit_fix(f"{len(top)} categories take 80% of the money in {self.where}. Work anywhere else changes little.", 4, set(top)) if top else None

    def s_chart_tx_hist(self) -> Solution | None:
        amounts = sorted((t.spend for t in self._last_year() if t.spend > 0 and self._choice(t.category)), reverse=True)
        if len(amounts) < 20:
            return None
        top = amounts[: max(1, len(amounts) // 20)]
        return self.bad(f"In the last 12 months, {len(top)} payments of your own choice took {self.pct(sum(top), sum(amounts))} of the money you can change.", f"Ask two questions before any payment above {self.fm(top[-1])}: do I still want it in seven days, and which category gives the money?", "Let small and regular payments run automatically.",
                        result=f"Leaving out one in five brings {self._gain(sum(top) / max(1, len(self.recent)) / 5)}")

    def s_lux_verdict(self) -> Solution | None:
        paying, silent = self._debtors()
        if not paying and not silent:
            return good("Nobody owes you a large amount.", "Keep a yearly limit for lending.")
        steps, gain = self._people_steps()
        total = sum(p["balance"] for p in [*paying, *silent])
        return self.bad(f"{self.fm(total)} of your money is with other people, and it earns nothing there.", *steps, gain=gain, result="" if gain else "The amount falls every month.")

    def s_chart_accounts_bar(self) -> Solution | None:
        card, cash = self.d["card"], self.d["cash"]
        if card <= cash:
            return good(f"Your accounts hold more than your cards owe: {self.fm(cash)} against {self.fm(card)}.", "Keep paying every card in full by its due date.")
        return self.bad(f"Your cards owe {self.fm(card)} and your accounts hold only {self.fm(cash)}.", *self._card_steps(), result=f"You start the month at zero and not {self.fm(card - cash)} below it, and no card interest begins.")

    def s_table_accounts(self) -> Solution | None:
        rows = self.e.get_account_balances()["accounts"]
        off = [r for r in rows if abs(r["reconciliation_diff"]) > 1]
        idle = [r for r in rows if r["tx_count"] and r["last_tx_date"] < f"{self.e.transactions[-1].year - 1}"]
        if not off and not idle:
            return good("Every account matches its records and is in use.", "Compare the balances with your bank once a month.")
        return self.bad(" ".join(x for x in (f"{join([r['name'] for r in off])} {'does' if len(off) == 1 else 'do'} not match the records." if off else "", f"{len(idle)} accounts were not used for more than a year." if idle else "") if x),
                        *[f"{r['name']}: the difference is {self.fm(abs(r['reconciliation_diff']))}. Compare it with the bank statement and add the missing entry." for r in off[:2]],
                        f"Close the ones you no longer need: {', '.join(r['name'] for r in idle[:5] if self.loud(r['name']))}." if idle else "", "Write one list of all accounts for your family, with the nominee of each.", result="Fewer fees, fewer surprises, and your family finds everything.")

    def s_table_recurring(self) -> Solution | None:
        b = build_bill_calendar(self.e)
        if not b["available"] or not b["commitments"]:
            return None
        keep = ("Faith & Devotion", "Generosity & Dharma", "Security & Future", "Family & People", "Health")
        subs = sorted((c for c in b["commitments"] if c["amount"] < self.e.profile.scaled(2000) and value_of(self.e, c["category"]) not in keep and self.loud(f"{c['category']} {c['description']}")), key=lambda c: -c["per_month"])
        loan, x = self._loan_steps()
        share = b["committed_per_month"] / self.d["income_now"] * 100
        return self.bad(f"{self.fm(b['committed_per_month'])} a month is gone before you decide anything. That is {share:.0f}% of your income.", loan[0],
                        "Look at each small one and cancel what you did not use in 60 days: " + ", ".join(f"{c['description'] or c['payee']} ({self.fm(c['per_month'])} a month)" for c in subs[:4]) + "." if subs else "", "Sign no new contract that renews by itself.", gain=x + sum(c["per_month"] for c in subs))

    def s_table_anomalies(self) -> Solution | None:
        u = build_unusual_payments(self.e)
        i = next((x for x in u["items"] if self.loud(f"{x['category']} {x['payee']}")), None) if u["available"] else None
        if not i:
            return good("No payment of the last year stands out.", "Look here once a month.")
        return self.bad(f"{self.fm(i['amount'])} to {i['payee']} came without a plan for it.", "Check that it is yours and correct. If not, tell the bank within three days.", f"If it can come again, put {self.fm(i['amount'] / 12)} a month aside for {i['category']}.", result="Next time the money is already there.")

    # ----- gallery -----
    def s_chart_streamgraph(self) -> Solution | None:
        items = self._pots()[:3]
        if not items:
            return good("No category comes in large waves.", "Keep one steady monthly budget.")
        return self.bad("Your costs come in waves, and a wave hits a month that has no room for it.", "Prepare for the waves that come back: " + "; ".join(f"{i['category']} {self.fm(i['save'])} a month" for i in items) + ".", "Begin with the first one. Add the next when the month balances.", result=f"{self.fm(sum(i['save'] for i in items) * 12)} a year is ready before the wave comes. {items[0]['category']} took {self.fm(items[0]['peak_amount'])} in {month_label(items[0]['peak_month'])} alone.")

    def s_chart_radial(self) -> Solution | None:
        r = [x for x in self.gallery()["radial"] if x["avg_expense"]]
        if len(r) < 12:
            return None
        gap = max(r, key=lambda x: x["avg_expense"] - x["avg_income"])
        short = gap["avg_expense"] - gap["avg_income"]
        if short <= 0:
            return good("Income covers every calendar month on average.", self._save_step())
        left = (gap["month"] - self.e.transactions[-1].date.month) % 12 or 12
        usual = statistics.median(x["avg_expense"] for x in r)
        need = max(0.0, min(short, gap["avg_expense"] - usual))
        return self.bad(f"{MONTHS[gap['month']]} is short by {self.fm(short)} on average.", f"Put {self.fm(need / left)} aside in each of the {left} months before it." if need >= 1 else "", f"Allow no large purchase in {MONTHS[gap['month']]} that can wait for a month with room.", *self._limits(self._levers(1)), result=f"{MONTHS[gap['month']]} starts with {self.fm(need)} in reserve." if need >= 1 else "")

    def s_chart_slope(self) -> Solution | None:
        rows = [x for x in self.gallery()["slopegraph"] if self.loud(x["category"]) and self.e.profile.classify_pillar(x["category"]) != "Savings"]
        up = max((x for x in rows if x["delta"] > 0 and self._choice(x["category"])), key=lambda x: x["delta"], default=None)
        down = min(rows, key=lambda x: x["delta"], default=None)
        if not up:
            return good("None of the large categories that you can change became more expensive.", self._save_step())
        steps, gain = self._fix(up["category"])
        return self.bad(f"{up['category']} rose by {self.fm(up['delta'])} in a year" + (f" and used up what you saved on {down['category']}." if down and down["delta"] < 0 else "."), *steps, gain=gain)

    def s_chart_calendar_grid(self) -> Solution | None:
        small = Counter(t.date_str for t in self._last_year() if 0 < t.spend <= self.e.profile.scaled(500) and self._choice(t.category))
        spent = sum(t.spend for t in self._last_year() if 0 < t.spend <= self.e.profile.scaled(500) and self._choice(t.category))
        if len(small) < 60:
            return good("Small purchases happen on few days.", "Keep it that way.")
        weeks = max(1, len(self.recent)) * 4.35
        return self.bad(f"Small purchases happen on {len(small) / weeks:.1f} days a week. Each one is cheap; together they cost {self.fm(spent / max(1, len(self.recent)))} a month.", "Choose two fixed days a week without any purchase, for example Tuesday and Thursday.", "Buy food and home things once for the whole week.", gain=spent / max(1, len(self.recent)) * min(1.0, 2 / max(2.0, len(small) / weeks)) / 2,
                        )

    def s_chart_chord(self) -> Solution | None:
        moved = [t for t in self.e.transactions if t.kind == "transfer" and t.ym in set(self.recent) and t.amount < 0]
        per = len(moved) / max(1, len(self.recent))
        used = sum(abs(a.signed_current_balance) > 1 for a in self.e.accounts.values())
        if per < 5:
            return good("You move money between your accounts only rarely.", "Keep one account for bills and one for daily money.")
        return self.bad(f"You move money between accounts about {per:.0f} times a month. That hides what you really have.", "Use three accounts only: salary and bills, everyday money, and savings.", "Make two transfers on salary day, one to everyday money and one to savings, and none after that.", result=f"One look at three balances is enough. Today {used} of {len(self.e.accounts)} accounts hold money or debt.")

    def s_chart_dumbbell(self) -> Solution | None:
        d = [x for x in self.gallery()["dumbbell"] if x["months"] >= 6 and x["avg_month"] > 0 and self.loud(x["category"]) and self._choice(x["category"])]
        if not d:
            return None
        x = max(d, key=lambda r: r["peak_month"] / r["avg_month"])
        row = self._row(x["category"])
        return self.bad(f"{x['category']} is the most uneven cost that you can change. Its peak month was {self.fm(x['peak_month'])}.", f"Plan {self.fm(row['new'] * 12)} for the whole year instead of a monthly limit. It was {self.fm(row['now'] * 12)} in the last 12 months.", f"Put {self.fm(row['new'])} aside every month and buy only from that pot.", gain=row["cut"])

    def s_chart_norm_share(self) -> Solution | None:
        rows, keys = self.gallery()["streamgraph"], self.gallery()["stream_keys"]
        if len(rows) < 4 or not keys:
            return None

        def share(r: dict[str, Any], k: str) -> float:
            return r[k] / (sum(r[x] for x in keys) or 1.0) * 100

        k = max(filter(self.loud, keys), key=lambda k: share(rows[-1], k) - share(rows[-4], k))
        steps, gain = self._fix(k)
        return self.bad(f"{k} pushes everything else aside: {share(rows[-1], k):.0f}% of your main categories, against {share(rows[-4], k):.0f}% three years ago.", *steps, gain=gain)

    def s_chart_boxplot(self) -> Solution | None:
        b = [x for x in self.gallery()["boxplots"] if x["months"] >= 6]
        if len(b) < 3:
            return None
        middle, cap = b[-1]["median"], self.d["living"] + self.d["insurance"] + self.d["emi_now"] - self.d["saved"]
        if middle <= cap:
            return good(f"Your middle month in {b[-1]['year']} is already below {self.fm(cap)}, the limit of your plan.", self._save_step())
        return self.bad(f"Your middle month in {b[-1]['year']} cost {self.fm(middle)}. The plan allows {self.fm(cap)} with EMIs and policies.", *self._limits(self._levers(3)), "Aim for the middle, not for one perfect month. Seven good months of twelve already move it.", gain=self.d["saved"])

    # ----- wealth plan -----
    def s_cfp_kpis(self) -> Solution | None:
        k = build_cfp_advisory(self.e)["kpis"]
        if k["runway_months"] >= 3:
            return good(f"Your cash covers {k['runway_months']:.1f} months of needs.", self._save_step())
        steps, when = self._reserve()
        return self.bad(f"Your cash lasts {k['runway_months'] * 30:.0f} days without income.", *steps, result=when)
