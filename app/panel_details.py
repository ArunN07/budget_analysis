"""The "In detail" line of each adviser's note: the figures behind the insight, for the current filters.

Method names follow the element id, like the notes in advisor.py: chart-foo-bar -> d_chart_foo_bar.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import TYPE_CHECKING, Any

from app.clustering import build_payee_segments
from app.deep_insights import build_cfp_advisory, build_self_improvement_plan
from app.forecasting import build_forecast
from app.ml_engine import build_credit_card_health
from app.people import build_owed
from app.predictive import (
    build_bill_calendar,
    build_emi_outlook,
    build_lending_outlook,
    build_month_landing,
    build_month_risk,
    build_sinking_fund,
    build_spending_eras,
    build_unusual_payments,
)
from app.purpose import build_family_outlook, build_hundred, build_life_chapters, build_money_eq, build_purpose, build_values

if TYPE_CHECKING:
    from app.advisor import _PanelNotes

    Base = _PanelNotes
else:
    Base = object

MONTHS = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def month_name(ym: str) -> str:
    return f"{MONTHS[int(ym[5:])][:3]} {ym[:4]}"


def join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}" if parts else ""


class PanelDetails(Base):
    # ----- helpers -----
    def _top(self, c: Counter[str], n: int = 3, total: float | None = None) -> str:
        whole = total if total is not None else sum(c.values())
        return join([f"{k} {self.fm(v)} ({self.pct(v, whole)})" for k, v in c.most_common() if self.loud(k)][:n])

    def _done(self, n: int) -> list[dict[str, Any]]:
        """The last n complete months of cash flow for this account."""
        return [self.cash[m] for m in self.e.complete_months(sorted(self.cash))[-n:]]

    def _usual_month(self) -> tuple[float, float] | None:
        rows = [self.cash[m] for m in self.ref_months if m in self.cash]
        return (statistics.fmean(r["income"] for r in rows), statistics.fmean(r["expense"] for r in rows)) if rows else None

    # ----- Overview -----
    def d_kpi_grid(self) -> str | None:
        usual, n = self._usual_month(), len(self.months)
        if not n:
            return None
        saved = self._pillars().get("Savings", 0.0)
        kept = f"Spending includes {self.fm(saved)} moved into savings, which the Net Savings figure counts as kept." if saved > 0 else ""
        if not usual:
            return kept or None
        return f"{kept} Per month that is {self.fm(self.total_income / n)} in and {self.fm(self.total_spend / n)} out. In the {len(self.ref_months)} months before, the averages were {self.fm(usual[0])} in and {self.fm(usual[1])} out.".strip()

    def d_chart_overview_donut(self) -> str | None:
        return f"The largest slices are {self._top(self.spend, 5)}. All {len(self.spend)} categories add up to {self.fm(self.total_spend)}." if self.spend else None

    def d_chart_overview_bars(self) -> str | None:
        ups = [m for m in self.movers() if m[0] > 0][:3]
        if not ups and self.spend:
            n, small = len(self.months), [c for c, v in self.spend.items() if v < self.total_spend * 0.01]
            return f"Averages per month: {'; '.join(f'{c} {self.fm(v / n)}' for c, v in self.spend.most_common(4) if self.loud(c))}. {len(small)} categories are below 1% each."
        return "Monthly cost now against usual: " + "; ".join(f"{c} {self.fm(now)} against {self.fm(was)}" for _, c, now, was in ups) + "." if ups else None

    def d_chart_overview_inc_donut(self) -> str | None:
        return f"Income by source: {self._top(self.income, 4)}. Borrowed money, refunds, and withdrawn savings are left out because they are not earned." if self.income else None

    def d_chart_overview_inc_bars(self) -> str | None:
        rows = self._done(12)
        if len(rows) < 6:
            return None
        inc = [r["income"] for r in rows]
        return f"Monthly income ranged from {self.fm(min(inc))} to {self.fm(max(inc))} in the last {len(rows)} complete months, with a middle value of {self.fm(statistics.median(inc))}."

    def d_chart_cashflow(self) -> str | None:
        rows = self._done(12)
        if len(rows) < 6:
            return None
        worst, best = min(rows, key=lambda r: r["net"]), max(rows, key=lambda r: r["net"])
        return (f"The hardest month was {month_name(worst['ym'])} ({self.fm(worst['net'])}) and the best was {month_name(best['ym'])} ({self.fm(best['net'])}). "
                f"Bank, wallet, and card balances together went from {self.fm(rows[0]['net_worth'])} to {self.fm(rows[-1]['net_worth'])} in this time.")

    def d_chart_yearly_evo(self) -> str | None:
        by: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for t in self.all:
            by[t.year][0] += t.earned
            by[t.year][1] += t.spend
        years = [y for y in sorted(by) if y < self.e.transactions[-1].year][-3:] if self.e.transactions else []
        return " ".join(f"In {y} you earned {self.fm(by[y][0])} and spent {self.fm(by[y][1])}." for y in years) or None

    def d_chart_surplus(self) -> str | None:
        rows = self._done(24)
        if len(rows) < 6:
            return None
        good, bad = [r["net"] for r in rows if r["net"] >= 0], [r["net"] for r in rows if r["net"] < 0]
        parts = [f"{len(good)} of the last {len(rows)} complete months were green and {len(bad)} were red."]
        if bad:
            parts.append(f"A red month was short by {self.fm(-statistics.fmean(bad))} on average.")
        if good:
            parts.append(f"A green month kept {self.fm(statistics.fmean(good))}.")
        return " ".join(parts)

    def d_chart_sankey(self) -> str | None:
        if not self.total_income:
            return None
        left = self.total_income - self.total_spend
        return f"{self.fm(self.total_income)} came in and {self.fm(self.total_spend)} went out in {self.where}, {'leaving' if left >= 0 else 'a shortfall of'} {self.fm(abs(left))}. As a share of spending, the widest bands are {self._top(self.spend, 4)}."

    # ----- Drilldown -----
    def _inside(self, attr: str, counter: Counter[str]) -> str | None:
        parts = []
        for cat, amt in [x for x in counter.most_common() if self.loud(x[0])][:3]:
            inner: Counter[str] = Counter()
            for t in self.rows:
                if t.category == cat:
                    inner[t.payee or t.description] += getattr(t, attr)
            if +inner:
                name, v = inner.most_common(1)[0]
                parts.append(f"{cat} ({self.fm(amt)}) goes mostly to {name}, {self.pct(v, amt)}" if attr == "spend" else f"{cat} ({self.fm(amt)}) comes mostly from {name}, {self.pct(v, amt)}")
        return "; ".join(parts) + "." if parts else None

    def d_chart_drilldown(self) -> str | None:
        return self._inside("spend", self.spend)

    def d_chart_drilldown_inc(self) -> str | None:
        return self._inside("earned", self.income)

    def d_chart_cat_trends(self) -> str | None:
        years = [y for y in self.e.years if y < self.e.transactions[-1].year] if self.e.transactions else []
        if len(years) < 2:
            return None
        by: dict[str, Counter[int]] = defaultdict(Counter)
        for t in self.all:
            by[t.category][t.year] += t.spend
        a, b = years[-2], years[-1]
        big = sorted(filter(self.loud, by), key=lambda c: -by[c][b])[:4]
        return f"From {a} to {b}: " + "; ".join(f"{c} {self.fm(by[c][a])} to {self.fm(by[c][b])}" for c in big) + "."

    # ----- Pillars -----
    def d_bucket_kpis(self) -> str | None:
        p = self._pillars()
        return f"As a share of income: needs {self.pct(p['Needs'], self.total_income)}, wants {self.pct(p['Wants'], self.total_income)}, luxury {self.pct(p['Luxury'], self.total_income)}, and savings {self.pct(p['Savings'], self.total_income)}." if self.total_income and p else None

    def _pillar_leaders(self) -> dict[str, Counter[str]]:
        by: dict[str, Counter[str]] = defaultdict(Counter)
        for t in self.rows:
            by[t.pillar][t.category] += t.spend
        return {k: +v for k, v in by.items()}

    def d_chart_bucket_donut(self) -> str | None:
        by = self._pillar_leaders()
        parts = [f"{k}: {self._top(by[k], 2)}" for k in ("Needs", "Wants", "Luxury", "Savings") if by.get(k) and self._top(by[k], 2)]
        return "What leads each part. " + "; ".join(parts) + "." if parts else None

    def d_chart_bucket_bench(self) -> str | None:
        p = self._pillars()
        total = sum(p.values())
        if not total or not self.months:
            return None
        goal = {"Needs": 50, "Wants": 20, "Luxury": 10, "Savings": 20}
        return "Distance from the guide: " + ", ".join(f"{k} {p[k] / total * 100 - g:+.0f} points" for k, g in goal.items()) + f". Reaching the 20% savings guide would take {self.fm(max(0.0, 0.2 * total - p['Savings']) / len(self.months))} more a month."

    def d_chart_bucket_yearly(self) -> str | None:
        by: dict[int, Counter[str]] = defaultdict(Counter)
        for t in self.all:
            by[t.year][t.pillar] += t.spend
        years = [y for y in sorted(by) if sum(by[y].values()) > 0][-3:]
        return " ".join(f"{y}: needs {self.pct(by[y]['Needs'], sum(by[y].values()))}, wants {self.pct(by[y]['Wants'], sum(by[y].values()))}, luxury {self.pct(by[y]['Luxury'], sum(by[y].values()))}, savings {self.pct(by[y]['Savings'], sum(by[y].values()))}." for y in years) or None

    def d_table_bucket_cats(self) -> str | None:
        return f"The top five are {self._top(self.spend, 5)}. Together they decide most of the result." if len(self.spend) >= 5 else None

    def d_chart_util_weekly(self) -> str | None:
        w = self._weeks()
        return "By week: " + ", ".join(f"week {i + 1} {self.pct(w[i], self.total_spend)}" for i in range(4)) + ". Week 4 includes every day after the 21st, so it is longer than the others." if self.total_spend else None

    def d_chart_util_alloc24(self) -> str | None:
        rows = self._done(12)
        if len(rows) < 12:
            return None
        inc, out = sum(r["income"] for r in rows), sum(r["expense"] for r in rows)
        return f"Over the last 12 complete months, {self.pct(out, inc)} of income went out, including {self.pct(sum(r['invested'] for r in rows), inc)} that moved into savings."

    # ----- Dates -----
    def d_chart_daily_high(self) -> str | None:
        d = self._days()
        by_day: dict[str, Counter[str]] = defaultdict(Counter)
        for t in self.rows:
            by_day[t.date_str][t.category] += t.spend
        parts = [f"{day} {self.fm(v)}, mostly {by_day[day].most_common(1)[0][0]}" for day, v in d.most_common(8) if self.loud(by_day[day].most_common(1)[0][0])][:4]
        return "What drove them: " + "; ".join(parts) + "." if len(d) >= 5 and parts else None

    def d_chart_dom(self) -> str | None:
        d: Counter[int] = Counter()
        for t in self.rows:
            d[t.date.day] += t.spend
        if not self.total_spend:
            return None
        late = sum(v for k, v in d.items() if k > 20)
        return f"The heaviest dates are {join([f'the {k}{self._ordinal(k)} ({self.pct(v, self.total_spend)})' for k, v in d.most_common(3)])}. After the 20th, {self.pct(late, self.total_spend)} is spent."

    @staticmethod
    def _ordinal(n: int) -> str:
        return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")

    def d_table_high_dates(self) -> str | None:
        d = self._days()
        return f"You spent on {len(d)} days in {self.where}. The top five days cost {self.fm(sum(v for _, v in d.most_common(5)))}, or {self.pct(sum(v for _, v in d.most_common(5)), self.total_spend)} of the total." if len(d) >= 5 else None

    def d_chart_heatmap(self) -> str | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))]
        top = sorted(rows, key=lambda r: -r["expense"])[:3]
        return f"The most expensive months on record are {join([f'''{month_name(r['ym'])} ({self.fm(r['expense'])})''' for r in top])}. The last 12 months averaged {self.fm(statistics.fmean(r['expense'] for r in rows[-12:]))}." if len(rows) >= 12 else None

    def d_chart_weekday(self) -> str | None:
        amt: Counter[int] = Counter()
        n: Counter[int] = Counter()
        for t in self.rows:
            if t.amount < 0 and not self.e.profile.is_financing(t.category):
                amt[t.weekday] -= t.amount
                n[t.weekday] += 1
        total = sum(amt.values())
        if sum(n.values()) < 20 or not total:
            return None
        weekend = amt[5] + amt[6]
        return f"Without EMIs, the weekend takes {self.pct(weekend, total)} of spending; an even week would give it 29%. An average payment is {self.fm(weekend / max(1, n[5] + n[6]))} at the weekend and {self.fm((total - weekend) / max(1, sum(n.values()) - n[5] - n[6]))} on weekdays."

    # ----- Predictions -----
    def d_predict_kpis(self) -> str | None:
        f = build_forecast(self.e)
        return f"The forecast expects {self.fm(statistics.fmean(f['income'][:12]))} in and {self.fm(statistics.fmean(f['expense'][:12]))} out in an average month of the next year. Personal loans and transfers are not included." if f.get("available") else None

    def d_chart_landing(self) -> str | None:
        x = build_month_landing(self.e)
        if not x["available"]:
            return None
        s = x["spend"]
        return f"By day {x['day']} of {x['days_in_month']} you had spent {self.fm(s['booked'])}. The month is likely to end between {self.fm(s['low'])} and {self.fm(s['high'])}, against {self.fm(x['typical_spend'])} in a typical month."

    def d_chart_gap_forecast(self) -> str | None:
        f = build_forecast(self.e)
        if not f.get("available"):
            return None
        gaps = [(i - x, m) for i, x, m in zip(f["income"][:12], f["expense"][:12], f["future_months"])]
        parts = ", ".join(f"{name} {self.fm(statistics.fmean(v[:12]))}" for name, v in sorted(f["components"].items(), key=lambda kv: -sum(kv[1][:12])))
        return f"The hardest month is expected to be {month_name(min(gaps)[1])} ({self.fm(min(gaps)[0])}). An average month is built from: {parts}."

    def d_table_models(self) -> str | None:
        f = build_forecast(self.e)
        rows = f.get("expense_scores") or []
        if not rows:
            return None
        best = min(rows, key=lambda r: r["mae"])
        return f"For spending, the smallest average miss in the test months was {self.fm(best['mae'])} ({best['model']}). The blend was chosen on older months, before these results were known, so it is not always first in the table."

    def d_chart_bill_orbit(self) -> str | None:
        b = build_bill_calendar(self.e)
        if not b["available"] or not b["upcoming"]:
            return None
        big = [x for x in sorted(b["upcoming"], key=lambda x: -x["amount"]) if self.loud(f"{x['category']} {x['description']}")][:3]
        return f"The largest are {join([f'''{x['description']} {self.fm(x['amount'])} on {x['due']}''' for x in big])}. Accounts hold {self.fm(self.e.net_worth_totals()['assets'])} today."

    def d_chart_eras(self) -> str | None:
        r = build_spending_eras(self.e)
        return "Your levels so far: " + "; ".join(f"from {month_name(x['start'])} {self.fm(x['typical_spend'])} a month" for x in r["eras"]) + ". Money moved into savings is not counted as living cost." if r["available"] and r["eras"] else None

    def d_chart_payees(self) -> str | None:
        p = build_payee_segments(self.e)
        if not p["available"]:
            return None
        category = {x["payee"]: x["category"] for x in p["payees"]}

        def names(top: list[str]) -> str:
            shown = [x for x in top[:3] if self.loud(f"{x} {category.get(x, '')}")]
            return f", led by {', '.join(shown)}" if shown else ""

        return "Groups: " + "; ".join(f"{s['name']} has {s['payees']} payees and {s['share_pct']:.0f}% of the money{names(s['top'])}" for s in p["segments"]) + "."

    def d_table_unusual(self) -> str | None:
        u = build_unusual_payments(self.e)
        c = Counter(i["category"] for i in u["items"] if self.loud(i["category"])) if u["available"] else Counter()
        return f"They appear most in {join([f'{k} ({v})' for k, v in c.most_common(3)])}. The score compares amount, timing, category, and payee with your own habits, not with other people." if c else None

    def d_table_sinking(self) -> str | None:
        r = build_sinking_fund(self.e)
        items = [i for i in r["items"] if self.loud(i["category"])][:4] if r["available"] else []
        return "Each month: " + ", ".join(f"{i['category']} {self.fm(i['per_month'])}" for i in items) + f". Over a year the whole set costs {self.fm(r['per_month'] * 12)}." if items else None

    def d_chart_month_risk(self) -> str | None:
        r = build_month_risk(self.e)
        if not r["available"]:
            return None
        rows = sorted(r["by_calendar_month"], key=lambda m: -m["rate_pct"])
        return f"Most often high: {join([f'''{m['label']} ({m['rate_pct']:.0f}%)''' for m in rows[:3]])}. Least often: {join([f'''{m['label']} ({m['rate_pct']:.0f}%)''' for m in rows[-2:]])}. Each month has only about {rows[0]['years']} past years to learn from."

    # ----- ML & diagnostics -----
    def d_diag_issues(self) -> str | None:
        d = self.ml().get("diagnostics")
        return "Points by area: " + ", ".join(f"{k.replace('_', ' ')} {v['score']} of {v['max']}" for k, v in d["pillars"].items()) + "." if d else None

    def d_table_cc_cards(self) -> str | None:
        s = build_credit_card_health(self.e)["summary"]
        return f"In 12 months, {self.fm(s['r12_cc_spend'])} went on cards ({s['cc_share_of_spend_pct']:.0f}% of spending) and {s['r12_repay_pct']:.0f}% of it was repaid. Fees and failed payments cost {self.fm(s['r12_cc_fees_losses'])}."

    def d_fc_kpis(self) -> str | None:
        m = (self.ml().get("forecast") or {}).get("model_metrics")
        return f"Net worth at the end is likely between {self.fm(m['projected_nw_p10'])} and {self.fm(m['projected_nw_p90'])}. The wide range is honest: spending varies a lot from month to month." if m else None

    def d_chart_forecast(self) -> str | None:
        f = build_forecast(self.e, account=self.account, **self.flags)
        if not f.get("available"):
            return None
        return f"An average coming month: {self.fm(statistics.fmean(f['income'][:12]))} in and {self.fm(statistics.fmean(f['expense'][:12]))} out. The best three of eight models are blended ({f['method'].lower()})."

    def d_chart_mc_nw(self) -> str | None:
        m = (self.ml().get("forecast") or {}).get("model_metrics")
        return f"One path in ten ends below {self.fm(m['projected_nw_p10'])} and one in ten above {self.fm(m['projected_nw_p90'])}. Property and investments are not part of this figure." if m else None

    def d_chart_ts_rolling(self) -> str | None:
        d: Counter[int] = Counter()
        window = set(self.recent)
        for t in self.all:
            if t.ym in window:
                d[t.date.day] += t.spend
        total = sum(d.values())
        if total <= 0:
            return None
        run, half = 0.0, 31
        for day in range(1, 32):
            run += d[day]
            if run >= total / 2:
                half = day
                break
        return f"On the right-hand chart, half of a month's money is gone by day {half}. A steady pace would reach half on day 16."

    def d_chart_ts_momentum(self) -> str | None:
        rows = self._done(3)
        return "The three latest complete months: " + ", ".join(f"{month_name(r['ym'])} {self.fm(r['expense'])}" for r in rows) + "." if len(rows) == 3 else None

    def d_chart_cluster_months(self) -> str | None:
        c = self.ml().get("clusters")
        return "The types: " + "; ".join(f"{m['name']}, {m['months']} months, about {self.fm(m['avg_expense'])} spent" for m in c["month_summary"]) + "." if c and c["month_summary"] else None

    def d_chart_cluster_cats(self) -> str | None:
        c = self.ml().get("clusters")
        if not c or not c["categories"]:
            return None
        by: dict[str, list[str]] = defaultdict(list)
        for x in c["categories"]:
            if self.loud(x["category"]):
                by[x["cluster_name"]].append(x["category"])
        return "Groups: " + "; ".join(f"{k} ({len(v)}), such as {', '.join(v[:2])}" for k, v in by.items()) + "."

    def d_chart_corr(self) -> str | None:
        s = self.ml().get("stats")
        pairs = [p for p in s["correlation_matrix"] if p["x"] < p["y"] and self.loud(p["x"]) and self.loud(p["y"])] if s else []
        top = sorted(pairs, key=lambda p: -abs(p["r"]))[:3]
        return "Strongest pairs: " + "; ".join(f"{p['x']} with {p['y']} ({p['r']:+.2f})" for p in top) + ". Values under about 0.3 are mostly chance." if top else None

    def d_table_creep(self) -> str | None:
        d = self.ml().get("diagnostics")
        c = [x for x in d["lifestyle_creep"] if self.loud(x["category"])][:4] if d else []
        return "The largest rises: " + "; ".join(f"{x['category']} from {self.fm(x['prior_12m'])} to {self.fm(x['recent_12m'])}" for x in c) + "." if c else None

    # ----- Insights & accounts -----
    def d_insight_cards(self) -> str | None:
        n = sum(t.amount < 0 for t in self.rows)
        return f"These cards cover {len(self.rows):,} records in {self.where}, of which {n:,} are payments. The top three categories are {self._top(self.spend, 3)}." if self.spend else None

    def d_lux_verdict(self) -> str | None:
        x = build_lending_outlook(self.e)
        if not x.get("available") or not x["people"]:
            return None
        return f"Most of it is with {join([f'''{p['person']} ({self.fm(p['outstanding'])})''' for p in x['people'][:3]])}. In the last 12 months you lent {self.fm(x['lent_12m'])} and {self.fm(x['returned_12m'])} came back."

    def d_chart_pareto(self) -> str | None:
        return f"In order: {self._top(self.spend, 5)}." if len(self.spend) >= 3 else None

    def d_chart_tx_hist(self) -> str | None:
        small = self.e.profile.scaled(500)
        amounts = [-t.amount for t in self.rows if t.amount < 0]
        s = [a for a in amounts if a <= small]
        return f"{len(s):,} of {len(amounts):,} payments are {self.fm(small)} or less. They are {self.pct(len(s), len(amounts))} of the count but only {self.pct(sum(s), sum(amounts))} of the money ({self.fm(sum(s))})." if len(amounts) >= 20 else None

    def d_chart_assets_debt(self) -> str | None:
        s = self.e.get_account_balances()["assets_vs_debt"]
        if len(s) < 12:
            return None
        under = sum(r["assets"] < r["debt"] for r in s) if "debt" in s[0] else None
        a, b = s[-12], s[-1]
        extra = f" In {under} of these {len(s)} months, card debt was larger than cash." if under is not None else ""
        return f"A year ago cash was {self.fm(a['assets'])}; at the last month shown it was {self.fm(b['assets'])}.{extra}"

    def d_table_anomalies(self) -> str | None:
        rows = self._done(24)
        if len(rows) < 12:
            return None
        typical = statistics.median(r["expense"] for r in rows)
        high = [r for r in rows if r["expense"] > 1.3 * typical]
        return f"A typical month in the last two years cost {self.fm(typical)}. {len(high)} of {len(rows)} months were more than 30% above that" + (f": {', '.join(month_name(r['ym']) for r in high[-5:])}." if high else ".")

    def d_table_recurring(self) -> str | None:
        b = build_bill_calendar(self.e)
        c = [x for x in sorted(b["commitments"], key=lambda x: -x["per_month"]) if self.loud(f"{x['category']} {x['description']}")][:4] if b["available"] else []
        return "The largest regular payments per month: " + "; ".join(f"{x['description']} {self.fm(x['per_month'])}" for x in c) + "." if c else None

    def d_chart_accounts_bar(self) -> str | None:
        acc = sorted(((a.signed_current_balance, a.name) for a in self.e.accounts.values() if abs(a.signed_current_balance) > 1), reverse=True)
        up, down = [f"{n} {self.fm(v)}" for v, n in acc if v > 0][:3], [f"{n} {self.fm(-v)}" for v, n in reversed(acc) if v < 0][:3]
        return (f"Most cash is in {join(up)}." if up else "") + (f" Owed on {join(down)}." if down else "") or None

    def d_table_accounts(self) -> str | None:
        off = [r for r in self.e.get_account_balances()["accounts"] if abs(r["reconciliation_diff"]) > 1]
        return f"Differences: {join([f'''{r['name']} {self.fm(r['reconciliation_diff'])}''' for r in off[:4]])}. A difference usually means a missing or duplicate entry in the export, not lost money." if off else "Opening balance plus every transaction equals the live balance for all accounts, so the totals elsewhere can be trusted."

    # ----- Loans -----
    def d_loan_kpis(self) -> str | None:
        x = build_lending_outlook(self.e)
        return f"Across all years, {self.fm(x['outstanding'])} that you lent is still out. EMIs and money lent to people are kept apart, because only EMIs are a cost." if x.get("available") else None

    def d_chart_loan_util(self) -> str | None:
        u = [x for x in self._loans()["utilization"] if self.loud(x["purpose"])]
        return "In those months money went to " + join([f"{x['purpose']} {self.fm(x['amount'])}" for x in u[:4]]) + ". This shows what happened at the same time, not proof of what each loan paid for." if u else None

    def d_chart_loan_emi(self) -> str | None:
        o = build_emi_outlook(self.e)
        return "Current EMIs: " + "; ".join(f"{x['loan']} {self.fm(x['emi'])}, {x['payments']} paid" for x in o["active"]) + "." if o.get("available") and o["active"] else None

    def d_chart_loan_dti(self) -> str | None:
        y = [r for r in self._loans()["yearly_trend"] if r["income"] > 0][-3:]
        return " ".join(f"{r['year']}: {self.fm(r['emi_paid'])} of EMIs, {r['dti_pct']:.0f}% of income." for r in y) or None if y and "emi_paid" in y[0] else None

    def d_chart_loan_clusters(self) -> str | None:
        x = build_lending_outlook(self.e)
        return "Still out: " + "; ".join(f"{p['person']} {self.fm(p['outstanding'])}, oldest part {p['oldest_days']} days" for p in x["people"][:4]) + "." if x.get("available") and x["people"] else None

    def d_chart_loan_tracker(self) -> str | None:
        o = build_emi_outlook(self.e)
        rows = []
        for x in o["active"] if o.get("available") else []:
            text = f"{x['loan']}: {x['made']} of {x['tenure']} EMIs paid" if x["to_go"] is not None else f"{x['loan']}: {x['recorded']} EMIs in your records"
            text += f", {'' if x['source'] == 'you' else 'about '}{self.fm(x['left'])} still owed" if x["left"] is not None else ""
            text += f", {self.fm(x['interest_to_come'])} of interest still to come" if x["interest_to_come"] else ""
            rows.append(text + (f", {len(x['gaps'])} month(s) without an EMI" if x["gaps"] else ""))
        return "; ".join(rows) + "." if rows else None

    def d_chart_loan_split(self) -> str | None:
        o = build_emi_outlook(self.e)
        rows = [f"{x['loan']}: {x['recorded']} EMIs of {self.fm(x['paid'])}, {self.fm(x['repaid'])} paid off the loan and {self.fm(x['interest_paid'])} was interest and fees, {self.fm(x['left'])} still owed" + (f". It paid for {x['asset']}" if x["asset"] else "") for x in (o["active"] if o.get("available") else []) if x["repaid"] is not None]
        return "; ".join(rows) + "." if rows else None

    def d_table_emi(self) -> str | None:
        o = build_emi_outlook(self.e)
        known = [x for x in o["active"] if x["latest_end"]] if o.get("available") else []
        unknown = [x["loan"] for x in o["active"] if not x["latest_end"]] if o.get("available") else []
        text = "Next to end: " + "; ".join(f"{x['loan']} around {month_name(x['latest_end'])}, freeing {self.fm(x['emi'])} a month" for x in sorted(known, key=lambda x: x["latest_end"])) + "." if known else ""
        return (text + (f" The end of {join(unknown)} is not known. Enter the tenure to see it." if unknown else "")).strip() or None

    def d_chart_lending(self) -> str | None:
        x = build_lending_outlook(self.e)
        if not x.get("available"):
            return None
        c = x.get("check")
        test = f" A test on last year predicted that {c['predicted_return_pct']:.0f}% would return and {c['actual_return_pct']:.0f}% did, so the estimates here are scaled down to match." if c else ""
        return f"Of {self.fm(x['outstanding'])} still out, about {self.fm(x['expected_12m'])} is likely within a year.{test}"

    def d_table_owed(self) -> str | None:
        rows = build_owed(self.e)
        if not rows:
            return None
        old, never, cut = min(rows, key=lambda r: r["since"]), sum(not r["last_paid"] for r in rows), sum(bool(r["counted"]) for r in rows)
        return (f"The oldest is open since {old['since']}: {old['person']}, {self.fm(old['owed'])}. " + (f"You have not paid anything back yet to {never} of {len(rows)}." if never else "You have paid something back to everybody.")
                + (f" For {cut} of them your filters leave out entries, which can make a debt look larger or smaller than it is." if cut else ""))

    # ----- Pros & cons -----
    def d_chart_pc_quad(self) -> str | None:
        r = [x for x in self._scores()["expenses"] if self.loud(x["category"])]
        fast, calm = sorted(r, key=lambda x: -x["yoy_pct"])[:3], [x["category"] for x in r if abs(x["yoy_pct"]) <= 10 and x["cv"] <= 60][:3]
        return f"Fastest growing: {join([f'''{x['category']} ({x['yoy_pct']:+.0f}%)''' for x in fast])}." + (f" Steady: {join(calm)}." if calm else "") if r else None

    def d_chart_pc_inc(self) -> str | None:
        return f"Sources in {self.where}: {self._top(self.income, 4)}." if self.income else None

    def d_table_proscons(self) -> str | None:
        weak = [x["category"] for x in self._scores()["expenses"] if x["grade"] == "C" and self.loud(x["category"])][:4]
        return f"The largest with a C: {join(weak)}. The grade looks at growth, how predictable the cost is, and its share of spending. It does not judge whether the spending is worthwhile." if weak else None

    # ----- Family -----
    def _care_people(self, active: bool) -> list[dict[str, Any]]:
        o = build_family_outlook(self.e)
        return [m for m in o["members"] if bool(m["months"]) == active] if o.get("available") else []

    def d_family_kpis(self) -> str | None:
        s = [x for x in self.family()["member_share"] if x["amount"] > 0]
        return f"In {self.where}: {join([f'''{x['member']} {self.fm(x['amount'])}''' for x in sorted(s, key=lambda x: -x['amount'])[:5]])}. Money lent to family is not included." if s else None

    def d_family_summary_notes(self) -> str | None:
        o = build_family_outlook(self.e)
        return f"A typical month of family support is {self.fm(o['typical_month'])}. Occasions add about {self.fm(o['reserve_per_month'])} a month on average." if o.get("available") else None

    def d_chart_fam_donut(self) -> str | None:
        s = sorted((x for x in self.family()["member_share"] if x["amount"] > 0), key=lambda x: -x["amount"])
        total = sum(x["amount"] for x in s)
        return "; ".join(f"{x['member']} {self.fm(x['amount'])} ({self.pct(x['amount'], total)})" for x in s) + "." if s else None

    def d_chart_fam_focus_cats(self) -> str | None:
        f = self.family()
        c = [x for x in f["primary_categories"] if self.loud(x["category"])][:4]
        if c:
            return "; ".join(f"{x['category']} {self.fm(x['amount'])}" for x in c) + ". Refunds are already taken off."
        tl = f["primary_timeline"]
        return f"The all-time total is {self.fm(tl[-1]['cumulative'])}, with the latest entry in {month_name(tl[-1]['ym'])}. Choose All Years at the top to see the full breakdown." if tl else None

    def d_chart_fam_focus_descs(self) -> str | None:
        c = [x for x in self.family()["primary_descriptions"] if self.loud(x["description"])][:4]
        return "; ".join(f"{x['description']} {self.fm(x['amount'])}" for x in c) + "." if c else None

    def d_chart_fam_focus_tl(self) -> str | None:
        tl = self.family()["primary_timeline"]
        by: Counter[str] = Counter()
        for r in tl:
            by[r["ym"][:4]] += r["monthly"]
        return f"Support was recorded in {len(tl)} months. The largest years were {join([f'{y} ({self.fm(v)})' for y, v in by.most_common(3) if v > 0])}." if tl and +by else None

    def d_chart_fam_yearly(self) -> str | None:
        y = self.family()["yearly_by_member"][-3:]
        parts = []
        for r in y:
            who = Counter({k: v for k, v in r.items() if k != "year" and v > 0})
            if who:
                parts.append(f"{r['year']}: {self.fm(sum(who.values()))}, most for {who.most_common(1)[0][0]}")
        return "; ".join(parts) + "." if parts else None

    def d_chart_fam_parents(self) -> str | None:
        c = self.family()["other_members_categories"][:4]
        return "; ".join(f"{x['category']} {self.fm(x['amount'])}" for x in c) + "." if c else None

    def d_chart_fam_loans(self) -> str | None:
        tl = self.family()["primary_loan_timeline"]
        return f"Money moved in {len(tl)} months, the first in {month_name(tl[0]['ym'])} and the latest in {month_name(tl[-1]['ym'])}." if tl else None

    def d_table_family_primary_agg(self) -> str | None:
        r = sorted(self.family()["primary_aggregated"], key=lambda x: -x["net_paid"])[:3]
        return "The largest rows: " + "; ".join(f"{x['category']} from {x['account']} {self.fm(x['net_paid'])}" for x in r if self.loud(x["category"])) + "." if r else None

    def d_table_family_evidence(self) -> str | None:
        c = Counter(r["member"] for r in self.family()["evidence_ledger"])
        return f"Entries per person: {join([f'{k} {v}' for k, v in c.most_common(5)])}. Each row states which field matched, so every total can be checked." if c else None

    def d_chart_care_circle(self) -> str | None:
        now, before = self._care_people(True), self._care_people(False)
        text = "In the last 12 months: " + "; ".join(f"{m['label']} {self.fm(m['amount_12m'])} in {m['months']} months" for m in now) + "." if now else ""
        if before:
            text += " On the outer ring: " + "; ".join(f"{m['label']}, last recorded in {month_name(m['last_month'])}, {self.fm(m['amount_all'])} over all years" for m in before) + "."
        return text.strip() or None

    def d_chart_care_outlook(self) -> str | None:
        o = build_family_outlook(self.e)
        if not o.get("available"):
            return None
        first = o["forecast"][0]
        return f"Next month is likely between {self.fm(first['low'])} and {self.fm(first['high'])}. The last 12 months came to {self.fm(o['last_12m'])}, {o['share_of_income_pct']:.0f}% of income."

    # ----- EQ, values, purpose -----
    def _values_line(self, key: str, unit: str, n: int = 4) -> str | None:
        v = sorted(build_values(self.e)["values"], key=lambda x: -x[key])[:n]
        return ", ".join(f"{x['value']} {x[key]:.0f}{unit}" for x in v) if v else None

    def d_eq_kpis(self) -> str | None:
        q = build_money_eq(self.e)
        return "The EQ score is the average of five skills: " + ", ".join(f"{s['axis'].lower()} {s['score']}" for s in q["skills"]) + "." if q.get("available") else None

    def d_purpose_text(self) -> str | None:
        line = self._values_line("share_12m", "%")
        p = build_purpose(self.e)
        return f"Where your freely chosen money went in 12 months: {line}. Rent, EMIs, and running the home are left out because they are hardly a choice." if line and p.get("available") else None

    def d_eq_verdicts(self) -> str | None:
        h = build_hundred(self.e)
        return "Of every 100 earned in the last 12 months: " + ", ".join(f"{p['tiles']} for {p['value']}" for p in sorted(h["parts"], key=lambda p: -p["tiles"])[:5]) + "." if h["available"] else None

    def d_chart_values_sky(self) -> str | None:
        v = build_values(self.e)
        if not v["values"]:
            return None
        link = v["links"][0] if v.get("links") else None
        return f"The largest stars: {self._values_line('share_12m', '%')}." + (f" {link['a']} and {link['b']} tend to rise and fall together (r = {link['r']})." if link else "")

    def d_chart_hundred(self) -> str | None:
        h = build_hundred(self.e)
        return "In tiles: " + ", ".join(f"{p['value']} {p['tiles']} ({self.fm(p['amount'])})" for p in sorted(h["parts"], key=lambda p: -p["tiles"])[:5]) + "." if h["available"] else None

    def d_chart_eq_radar(self) -> str | None:
        q = build_money_eq(self.e)
        return "Scores: " + ", ".join(f"{s['axis'].lower()} {s['score']}" for s in q["skills"]) + ". They describe money habits, not you as a person." if q.get("available") else None

    def d_table_eq_skills(self) -> str | None:
        q = build_money_eq(self.e)
        weak = min(q["skills"], key=lambda s: s["score"]) if q.get("available") else None
        return f"For {weak['axis'].lower()}: {weak['evidence'][0].lower()}{weak['evidence'][1:]}" if weak and not weak["evidence"].startswith(("You", "I ")) else f"For {weak['axis'].lower()}, the record says: {weak['evidence']}" if weak else None

    def d_chart_life_river(self) -> str | None:
        c = build_life_chapters(self.e)
        return "The chapters: " + "; ".join(f"{x['title']} ({x['start']} to {x['end']}), with {self.fm(x['monthly_income'])} a month coming in" for x in c["chapters"]) + "." if c["available"] else None

    def d_chart_life_spiral(self) -> str | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))]
        if len(rows) < 13:
            return None
        top = max(rows, key=lambda r: r["expense"])
        return f"The record starts in {month_name(rows[0]['ym'])}. The single most expensive month was {month_name(top['ym'])} ({self.fm(top['expense'])})."

    def d_chart_value_rhythm(self) -> str | None:
        v = build_values(self.e)["values"]
        return "Months with something recorded: " + ", ".join(f"{x['value']} {x['months_active']} of {x['months']}" for x in v[:8]) + "." if v else None

    def d_chart_eq_family(self) -> str | None:
        v = next((x for x in build_values(self.e)["values"] if x["value"] == "Family & People"), None)
        return f"That is {self.fm(v['amount_12m'])} in 12 months, with something in {v['months_active']} of {v['months']} months." if v else None

    def d_chart_eq_social(self) -> str | None:
        v = {x["value"]: x for x in build_values(self.e)["values"]}
        return f"Generosity was {self.fm(v['Generosity & Dharma']['amount_12m'])} and faith {self.fm(v['Faith & Devotion']['amount_12m'])} in the last 12 months." if v else None

    def d_chart_eq_yearly(self) -> str | None:
        v = sorted(build_values(self.e)["values"], key=lambda x: -abs(x["shift"]))[:3]
        return "The largest shifts: " + "; ".join(f"{x['value']} from {x['share_all']:.0f}% over all years to {x['share_12m']:.0f}% now" for x in v) + "." if v else None

    # ----- Coach -----
    def _actions(self) -> list[dict[str, Any]]:
        return build_self_improvement_plan(self.e)["actions"]

    def d_coach_kpis(self) -> str | None:
        a = sorted(self._actions(), key=lambda x: -x["annual_impact"])[:2]
        return "The largest parts: " + "; ".join(f"{x['title']} ({self.fm(x['annual_impact'])} a year)" for x in a) + ". Money recovered from loans returns once, so it is not counted as a monthly gain." if a else None

    def d_chart_coach_nw(self) -> str | None:
        s = build_self_improvement_plan(self.e)["summary"]
        return f"In 12 months, today's path leads to {self.fm(s['current_12m_nw'])} and the improved path to {self.fm(s['improved_12m_nw'])}, a difference of {self.fm(s['improved_12m_nw'] - s['current_12m_nw'])}."

    def d_chart_coach_matrix(self) -> str | None:
        a = sorted(self._actions(), key=lambda x: -x["annual_impact"] / max(1, x["effort"]))[:3]
        return "Most value per unit of effort: " + "; ".join(f"{x['title']} (effort {x['effort']} of 10, {self.fm(x['annual_impact'])} a year)" for x in a) + "." if a else None

    def d_coach_actions(self) -> str | None:
        a = self._actions()
        return f"There are {len(a)} actions. The first is \"{a[0]['title']}\": from {a[0]['current']} to {a[0]['target']}." if a else None

    def d_chart_it_runway(self) -> str | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"Essentials cost {self.fm(k['avg_mo_essential'])} a month and cash is {self.fm(k['liquid_cash'])}. Three months of safety would need {self.fm(k['target_3m'])}."

    def d_chart_it_blueprint(self) -> str | None:
        s = self._shield()["salary_blueprint"]
        return "Each month, actual against blueprint: " + "; ".join(f"{r['bucket'].split(' (')[0]} {self.fm(r['actual'])} against {self.fm(r['target'])}" for r in s) + "."

    def d_chart_it_stepup(self) -> str | None:
        s = self._shield()["stepup_24m"]
        half = s[len(s) // 2]
        return f"Halfway, the step-up path holds {self.fm(half['stepup_habit'])}. The gain is small at first and grows because each step stays in place."

    # ----- CFP -----
    def d_cfp_kpis(self) -> str | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"Cash of {self.fm(k['liquid_cash'])} against essentials of {self.fm(k['avg_mo_essential'])} a month gives the runway. {k['fixed_ratio_pct']:.0f}% of income is already promised to EMIs, family essentials, and insurance."

    def d_advisor_plan(self) -> str | None:
        p = self._plan()
        now = [m["title"] for m in p["moves"] if m["when"] in ("This week", "This month")] if p["available"] else []
        return f"{len(now)} of the {len(p['moves'])} steps belong to this week or this month: {'; '.join(now[:4])}. Amounts are not additive, because some steps free the same money." if now else None

    def d_chart_gap_bridge(self) -> str | None:
        b = self._bridge()
        return "The steps: " + "; ".join(f"{s['label']} +{self.fm(s['amount'])}" for s in b["steps"]) + "." if b["available"] and b["steps"] else None

    def d_chart_cfp_runway(self) -> str | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"You hold {self.fm(k['liquid_cash'])}. The targets are {self.fm(k['target_3m'])} for three months and {self.fm(k['target_6m'])} for six."

    def d_chart_cfp_5y(self) -> str | None:
        y = build_cfp_advisory(self.e)["five_year"]
        return f"After five years the plan would hold {self.fm(y[-1]['cfp_plan'])} and today's path {self.fm(y[-1]['status_quo'])}. The start is what you paid into savings minus withdrawals, not today's market value." if y else None

    def d_cfp_memo(self) -> str | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"Three numbers sit behind the memo: {k['runway_months']} months of cash, {k['fixed_ratio_pct']:.0f}% of income committed, and {k['fi_progress_pct']}% of the way to financial independence."

    # ----- Gallery -----
    def d_chart_streamgraph(self) -> str | None:
        rows, keys = self.gallery()["streamgraph"], self.gallery()["stream_keys"]
        total = Counter({k: sum(r[k] for r in rows) for k in keys})
        return f"Over all years, the widest streams are {self._top(total, 4)} of these {len(keys)} categories." if rows and +total else None

    def d_chart_radial(self) -> str | None:
        r = [x for x in self.gallery()["radial"] if x["avg_expense"]]
        if len(r) < 12:
            return None
        top = sorted(r, key=lambda x: -x["avg_expense"])[:3]
        return f"On average, spending is highest in {join([f'''{x['label']} ({self.fm(x['avg_expense'])})''' for x in top])}."

    def d_chart_slope(self) -> str | None:
        s = [x for x in self.gallery()["slopegraph"] if self.loud(x["category"])]
        up = [x for x in sorted(s, key=lambda x: -x["delta"]) if x["delta"] > 0][:3]
        return "The steepest rises: " + "; ".join(f"{x['category']} +{self.fm(x['delta'])}" for x in up) + "." if up else None

    def d_chart_calendar_grid(self) -> str | None:
        d = self.gallery()["calendar_days"]
        if not d:
            return None
        top = max(d, key=lambda x: x["expense"])
        return f"The darkest day is {top['date']} ({self.fm(top['expense'])}). A middle spending day costs {self.fm(statistics.median(x['expense'] for x in d))}."

    def d_chart_chord(self) -> str | None:
        c = self.gallery()["chord"]
        flows = sorted(((v, c["accounts"][i], c["accounts"][j]) for i, r in enumerate(c["matrix"]) for j, v in enumerate(r) if v > 0), reverse=True)[:3]
        return "The main routes: " + "; ".join(f"{a} to {b} {self.fm(v)}" for v, a, b in flows) + ". Transfers are not spending, so they are not in any expense total." if flows else None

    def d_chart_dumbbell(self) -> str | None:
        d = sorted((x for x in self.gallery()["dumbbell"] if x["months"] >= 6 and x["avg_month"] > 0 and self.loud(x["category"])), key=lambda x: -x["peak_month"] / x["avg_month"])[:3]
        return "Average against peak: " + "; ".join(f"{x['category']} {self.fm(x['avg_month'])} against {self.fm(x['peak_month'])}" for x in d) + "." if d else None

    def d_chart_norm_share(self) -> str | None:
        rows, keys = self.gallery()["streamgraph"], self.gallery()["stream_keys"]
        last = Counter({k: rows[-1][k] for k in keys}) if rows else Counter()
        return f"In {rows[-1]['year']}, the shares are {join([f'{k} {self.pct(v, sum(last.values()))}' for k, v in last.most_common() if self.loud(k)][:4])}." if +last else None

    def d_chart_boxplot(self) -> str | None:
        b = [x for x in self.gallery()["boxplots"] if x["months"] >= 6]
        return f"In {b[-1]['year']}, half of your months cost between {self.fm(b[-1]['q25'])} and {self.fm(b[-1]['q75'])}. The cheapest was {self.fm(b[-1]['min'])} and the most expensive {self.fm(b[-1]['max'])}." if b else None
