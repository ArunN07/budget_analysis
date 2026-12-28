"""Financial adviser layer: one computed note per panel, a ranked plan, and the bridge that closes the monthly gap.

Rules: every sentence must come from the ledger, name its numbers, and lead to something the user can do. Notes are
keyed by the id of the chart or table they belong to. This is guidance from data, not licensed financial advice.
"""

from __future__ import annotations

import logging
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from app.analytics import BudgetEngine
from app.clustering import build_payee_segments
from app.deep_insights import build_category_pros_cons, build_cfp_advisory, build_loan_analytics, build_self_improvement_plan
from app.family_insights import build_family_care_report, build_utilization_and_savings_plan
from app.forecasting import build_forecast
from app.economics import EconomicsNotes
from app.goal import GoalNotes
from app.investing import InvestingNotes
from app.ml_lab import LabNotes
from app.ml_engine import build_behavioral_intelligence, build_credit_card_health, run_ml_analysis
from app.panel_details import MONTHS, PanelDetails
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
from app.profile import matches_any
from app.purpose import (
    build_family_outlook,
    build_hundred,
    build_life_chapters,
    build_money_eq,
    build_purpose,
    build_values,
    meaning_of,
    value_of,
)
from app.recurring import build_one_time
from app.separation import SeparationNotes
from app.solutions import Solutions

log = logging.getLogger(__name__)


def ym_label(ym: str) -> str:
    return f"{MONTHS[int(ym[5:])][:3]} {ym[:4]}"


def build_gap_bridge(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("gap_bridge", lambda: _gap_bridge(engine))


def _gap_bridge(engine: BudgetEngine) -> dict[str, Any]:
    """From the expected monthly gap to break-even, using only levers the ledger shows are realistic."""
    fc = build_forecast(engine)
    months = engine.complete_months()
    if not fc.get("available") or len(months) < 24:
        return {"available": False, "steps": []}
    gap = (sum(fc["income"][:12]) - sum(fc["expense"][:12])) / 12
    recent, before = set(months[-12:]), months[-36:-12]
    now: Counter[str] = Counter()
    then: Counter[str] = Counter()
    before_set = set(before)
    for t in engine._filter_txns(exclude_transfers=True, exclude_loans=True):
        if t.once:
            continue
        if t.ym in recent:
            now[meaning_of(engine, t)] += t.spend
        elif t.ym in before_set:
            then[meaning_of(engine, t)] += t.spend
    steps = []
    for value, label in (("Joy & Experiences", "Joy spending back to its earlier level"), ("Everyday Self", "Personal spending back to its earlier level"), ("Home & Living", "Home costs back to their earlier level")):
        extra = now[value] / 12 - then[value] / len(before)
        if extra > engine.profile.scaled(1000):
            steps.append({"label": label, "amount": round(extra, 2)})
    fees = build_behavioral_intelligence(engine)["money_leaks"]
    small = next(x["amount"] for x in fees if x["id"] == "micro_spend") / 12 * 0.2
    if small > engine.profile.scaled(500):
        steps.append({"label": "One in five small purchases skipped", "amount": round(small, 2)})
    for loan in build_emi_outlook(engine)["active"]:
        if loan["latest_end"] and loan["latest_end"] <= f"{int(months[-1][:4]) + 1}-12":
            steps.append({"label": f"{loan['loan']} ends ({ym_label(loan['latest_end'])})", "amount": loan["emi"]})
    after = gap + sum(s["amount"] for s in steps)
    return {"available": True, "start": round(gap, 2), "steps": steps, "end": round(after, 2)}


def build_advisor_plan(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("advisor_plan", lambda: _advisor_plan(engine))


def _advisor_plan(engine: BudgetEngine) -> dict[str, Any]:
    fm = engine.profile.format_money
    scaled = engine.profile.scaled
    months = engine.complete_months()
    fc = build_forecast(engine)
    if len(months) < 12 or not fc.get("available"):
        return {"available": False, "moves": []}
    recent = months[-12:]
    cf = {c["ym"]: c for c in engine.get_overview_and_cashflow(exclude_loans=True)["cashflow"]}
    rows = [cf[m] for m in recent if m in cf]
    gap = statistics.fmean(c["net"] for c in rows)
    overspent = sum(c["net"] < 0 for c in rows)
    once = min(-gap, build_one_time(engine)["last_12m"] / 12) if gap < 0 else 0.0
    withdrawn = sum(t.amount for t in engine.transactions if t.kind == "capital" and t.pillar == "Savings" and t.ym in set(recent))
    totals = engine.net_worth_totals()
    cash, card = max(0.0, totals["assets"]), max(0.0, -totals["liabilities"])
    bills, lending, emis = build_bill_calendar(engine), build_lending_outlook(engine), build_emi_outlook(engine)
    sinking, family = build_sinking_fund(engine), build_family_outlook(engine)
    needs = build_cfp_advisory(engine)["kpis"]["avg_mo_essential"]
    landing = build_month_landing(engine)
    bridge = build_gap_bridge(engine)
    moves: list[dict[str, Any]] = []

    def add(when: str, title: str, why: str, do: str, monthly: float = 0.0, sure: str = "High") -> None:
        moves.append({"when": when, "title": title, "why": why, "do": do, "monthly_impact": round(monthly, 2), "confidence": sure})

    if bills["available"] and bills["upcoming_total"] > cash:
        due = [b for b in bills["upcoming"] if b["amount"] >= scaled(5000)]
        first = f" The next large one is {due[0]['description']} ({fm(due[0]['amount'])}) around {due[0]['due']}." if due else ""
        add("This week", "Protect the money for bills already on the way",
            f"{fm(bills['upcoming_total'])} of regular bills are expected in the next {bills['days_ahead']} days, and you hold {fm(cash)}.{first}",
            "On salary day, move the bill total to a separate account before spending anything else.")
    if card > cash:
        add("This week", "Clear the card before it charges interest", f"Cards owe {fm(card)} against {fm(cash)} in cash.",
            "Pay the full statement from the next salary. If that is not possible, stop using the card until it is.")
    if gap < 0:
        found = [s for s in bridge.get("steps", [])]
        levers = f" The bridge chart finds {fm(sum(s['amount'] for s in found))} a month." if found else ""
        add("This month", "Close the monthly gap first",
            f"Spending was above income in {overspent} of the last {len(rows)} months, by {fm(-gap)} a month on average." + (f" One-time purchases made {fm(once)} of that." if once > scaled(1000) else "") + (f" {fm(withdrawn)} came out of investments in that time." if withdrawn > 0 else ""),
            f"Agree one number with yourself: total spending of {fm(statistics.median(c['income'] for c in rows))} a month, the same as your usual income.{levers}", -gap)
    if lending.get("available") and lending["outstanding"] > scaled(50000):
        big = lending["people"][0]
        lent = lending["lent_12m"]
        if lent > scaled(50000) and gap < 0:
            add("This month", "Stop lending until your own months balance", f"You lent {fm(lent)} in the last 12 months while spending more than you earned.",
                "Set a yearly lending limit. Offer time or advice instead of money until you have three months of expenses saved.")
        if big["plan"]:
            add("This month", f"Protect the instalments from {big['person']}", f"{big['person']} pays back about {fm(big['plan']['monthly'])} a month. {fm(big['outstanding'])} is open, so it ends around {big['plan']['clear_by']}.",
                "Move each instalment to your reserve on the day it arrives, and lend nothing on top until the balance is zero.", 0, "High")
        else:
                    add("This month", f"Agree a written repayment plan with {big['person']}",
                f"{big['person']} accounts for {fm(big['outstanding'])} of the {fm(lending['outstanding'])} still out. Going by past returns, only about {fm(lending['expected_12m'])} in total is likely to come back within a year.",
                f"Ask for {fm(big['outstanding'] / 24)} a month for two years. A small regular amount is easier to say yes to than the full sum.", big["outstanding"] / 24, "Medium")
    if emis.get("available"):
        if emis["finished"]:
            done = emis["finished"][0]
            add("This month", "Give the finished EMI a new job", f"{done['loan']} ({fm(done['emi'])} a month) ended in {ym_label(done['last'][:7])}. Money without a job gets absorbed into everyday spending.",
                f"Set up an automatic transfer of {fm(done['emi'])} to savings on the old EMI date.", done["emi"])
        soon = next((a for a in emis["active"] if a["latest_end"] and a["earliest_end"] == a["latest_end"]), None)
        if soon:
            add("Next 12 months", f"Plan for {soon['loan']} ending", f"At the current pace it finishes around {ym_label(soon['latest_end'])}, freeing {fm(soon['emi'])} a month.",
                "Decide now where that money goes, so it does not disappear into everyday spending.", soon["emi"], "Medium")
        unknown = next((a for a in emis["active"] if not a["latest_end"]), None)
        if unknown:
            add("This month", f"Get the real numbers for {unknown['loan']}", f"It is your largest EMI ({fm(unknown['emi'])} a month), and neither its amount nor its tenure is known here.",
                "Take the tenure and the interest rate from the loan letter and enter them in Settings, under Loans. If a cheaper rate is available, compare the total cost including fees before switching.", 0, "High")
    if sinking["available"]:
        names = ", ".join([i["category"] for i in sinking["items"] if not matches_any(i["category"], engine.profile.quiet_topics)][:3])
        add("Next 3 months", "Turn surprises into a monthly amount", f"Occasional big costs such as {names} averaged {fm(sinking['per_month'])} a month over two years. They feel like surprises but happen every year.",
            f"Once the gap is closed, set aside {fm(sinking['per_month'])} a month for them and pay from that pot.", 0, "Medium")
    if cash < needs * 3:
        add("Next 12 months", "Build the first month of safety", f"Your cash covers {cash / needs * 30:.0f} days of essentials ({fm(needs)} a month)." if needs else "You have little cash in reserve.",
            f"First target {fm(needs)}, then three months. Until then, treat it as more important than new investments.")
    if family.get("available") and family["care_in_overspent_pct"] >= 50:
        add("Next 3 months", "Make family support dependable", f"{family['care_in_overspent_pct']:.0f}% of last year's family support was given in months when you overspent.",
            f"Set a fixed family amount of {fm(family['typical_month'])} a month plus {fm(family['reserve_per_month'])} for occasions. A promise you can always keep is worth more than a larger one you cannot.", 0, "Medium")
    insured = Counter()
    for t in engine.transactions:
        if t.ym in set(recent) and "insurance" in t.category.lower():
            insured[t.category] += t.spend
    if insured:
        add("Next 3 months", "Check that your cover fits your family", "You paid " + ", ".join(f"{fm(v)} for {c}" for c, v in insured.most_common(3)) + " in the last 12 months. The ledger shows premiums, not how much you are covered for.",
            "Look up the sum assured. A common starting point is 10–15 times yearly income plus outstanding loans, and health cover that includes your parents.", 0, "Medium")
    order = {"This week": 0, "This month": 1, "Next 3 months": 2, "Next 12 months": 3}
    moves.sort(key=lambda m: order[m["when"]])
    for i, m in enumerate(moves, 1):
        m["rank"] = i
    if gap < 0:
        headline = f"Your income is steady and your bills are predictable, but each month costs about {fm(-gap)} more than you earn. Fix that first; every other goal becomes easier."
    else:
        headline = f"You keep about {fm(gap)} a month. The next step is to give that money a job before it is spent."
    return {"available": True, "headline": headline, "moves": moves, "landing_gap": landing.get("gap_mid"), "disclaimer": "Guidance calculated from your own ledger. For tax, insurance, or loan decisions, confirm with a qualified professional."}


Note = tuple[str, str]


def build_panel_notes(engine: BudgetEngine, year: int | None, month: int | None, account: str | None, exclude_transfers: bool, exclude_loans: bool, only: frozenset[str] | None = None) -> dict[str, dict[str, Any]]:
    """Notes for every panel, or only for the panels with these ids: a page needs a tenth of the time of the whole report."""
    acc = None if account in (None, "ALL") else account
    return engine.memo(("notes", year, month, acc, exclude_transfers, exclude_loans, only, str(engine.profile.goal), str(engine.profile.cut_limits)), lambda: _PanelNotes(engine, year, month, acc, exclude_transfers, exclude_loans).build(only))


class _PanelNotes(PanelDetails, SeparationNotes, InvestingNotes, EconomicsNotes, GoalNotes, LabNotes, Solutions):
    def __init__(self, engine: BudgetEngine, year: int | None, month: int | None, account: str | None, exclude_transfers: bool, exclude_loans: bool) -> None:
        self.e = engine
        self.fm = engine.profile.format_money
        self.scope = {"year": year, "month": month, "account": account}
        self.flags = {"exclude_transfers": exclude_transfers, "exclude_loans": exclude_loans}
        self.year, self.month, self.account = year, month, account
        self.rows = engine._filter_txns(**self.scope, **self.flags)
        self.all = engine._filter_txns(account=account, **self.flags)
        self.months = sorted({t.ym for t in self.rows})
        self.recent = engine.complete_months(sorted({t.ym for t in self.all}))[-12:]
        self.where = f"{MONTHS[month]} {year}" if year and month else str(year) if year else f"every {MONTHS[month]}" if month else "all years"
        self.spend: Counter[str] = Counter()
        self.income: Counter[str] = Counter()
        for t in self.rows:
            self.spend[t.category] += t.spend
            self.income[t.category] += t.earned
        self.spend, self.income = +self.spend, +self.income
        self.total_spend, self.total_income = sum(self.spend.values()), sum(self.income.values())
        # The 12 complete months before the selected period are the yardstick for "more or less than usual".
        ref = [m for m in engine.complete_months(sorted({t.ym for t in self.all})) if not self.months or m < self.months[0]][-12:]
        self.ref_months = ref if len(ref) >= 6 else []
        self.usual: Counter[str] = Counter()
        ref_set = set(self.ref_months)
        for t in self.all:
            if t.ym in ref_set:
                self.usual[t.category] += t.spend / len(ref_set)
        self.cash = {c["ym"]: c for c in engine.get_overview_and_cashflow(account=account, **self.flags)["cashflow"]}

    def build(self, only: frozenset[str] | None = None) -> dict[str, dict[str, Any]]:
        notes = {}
        for name in dir(self):
            if name.startswith("n_") and (only is None or name[2:].replace("_", "-") in only):
                try:
                    result: Note | None = getattr(self, name)()
                except Exception:  # One note must never take the dashboard down.
                    log.exception("Advisor note %s failed", name)
                    result = None
                if result and self._may_say(name[2:], result[0]):
                    notes[name[2:].replace("_", "-")] = {"insight": result[0], "detail": self._detail(name[2:]), "action": result[1], "solution": self._solution(name[2:])}
        return notes

    def _solution(self, name: str) -> dict[str, Any] | None:
        """What is wrong, what to do, and what it brings. None without a year of data; the note's action is shown then."""
        try:
            s = getattr(self, f"s_{name}", lambda: None)() if self.d["available"] else None
        except Exception:  # The note is still useful without its solution.
            log.exception("Solution for %s failed", name)
            s = None
        return s if s and s["steps"] and self._may_say(name, " ".join([s["problem"], *s["steps"], s["result"]])) else None

    def _detail(self, name: str) -> str:
        try:
            text = getattr(self, f"d_{name}", lambda: None)() or ""
        except Exception:  # The note is still useful without its figures.
            log.exception("Advisor detail %s failed", name)
            text = ""
        return text if self._may_say(name, text) else ""

    def _may_say(self, name: str, text: str) -> bool:
        """Quiet topics are named only on the page that is about them."""
        return "sep" in name.split("_") or not matches_any(text, self.e.profile.quiet_topics)

    # ----- helpers -----
    def loud(self, category: str) -> bool:
        """False for private life events, which notes must not bring up."""
        return not matches_any(category, self.e.profile.quiet_topics)

    def pct(self, part: float, whole: float) -> str:
        return f"{part / whole * 100:.0f}%" if whole else "0%"

    def memo(self, name: str, fn: Callable[[], Any]) -> Any:
        return self.e.memo(("notes-src", name, *self.scope.values(), *self.flags.values()), fn)

    def ml(self) -> dict[str, Any]:
        return self.memo("ml", lambda: run_ml_analysis(self.e, account=self.account, **self.flags))

    def family(self) -> dict[str, Any]:
        return self.memo("family", lambda: build_family_care_report(self.e, **self.scope))

    def insights(self) -> dict[str, Any]:
        return self.memo("insights", lambda: self.e.get_insights(**self.scope, **self.flags))

    def gallery(self) -> dict[str, Any]:
        return self.memo("gallery", lambda: self.e.get_d3_gallery_data(**self.scope, **self.flags))

    def movers(self) -> list[tuple[float, str, float, float]]:
        """(change, category, monthly now, monthly usual), biggest increase first."""
        if not self.ref_months or not self.months:
            return []
        n = len(self.months)
        cats = set(self.spend) | set(self.usual)
        return sorted(((self.spend[c] / n - self.usual[c], c, self.spend[c] / n, self.usual[c]) for c in cats if self.loud(c)), reverse=True)

    def _plan(self) -> dict[str, Any]:
        return self.e.memo("notes-plan", lambda: build_advisor_plan(self.e))

    def _bridge(self) -> dict[str, Any]:
        return self.e.memo("notes-bridge", lambda: build_gap_bridge(self.e))

    # ----- Figures at the top of each page -----
    def n_kpi_grid(self) -> Note | None:
        if not self.rows:
            return None
        gap, saved = self.total_income - self.total_spend, max(self._pillars().get("Savings", 0.0), 0.0)
        if gap < 0 <= gap + saved:
            return (f"In {self.where} you earned {self.fm(self.total_income)} and spent {self.fm(self.total_spend)}. That includes {self.fm(saved)} you moved into savings, so {self.fm(gap + saved)} was kept in the end.",
                    "Look at Net Savings first. The other figures explain why it is what it is.")
        return (f"In {self.where} you earned {self.fm(self.total_income)} and spent {self.fm(self.total_spend)}, so {self.fm(abs(gap))} {'was left' if gap >= 0 else 'had to come from savings, loans, or cards'}.",
                "Look at Net Savings first. The other figures explain why it is what it is.")

    def n_bucket_kpis(self) -> Note | None:
        p = self._pillars()
        if not sum(p.values()):
            return None
        return f"{self.fm(p['Needs'])} went to needs in {self.where}, {self.fm(p['Wants'] + p['Luxury'])} to things you chose, and {self.fm(p['Savings'])} to your future.", "Needs change slowly. This month's decisions are in wants and luxury."

    def n_predict_kpis(self) -> Note | None:
        f = build_forecast(self.e)
        if not f.get("available"):
            return None
        gap = sum(f["income"][:12]) - sum(f["expense"][:12])
        return f"If nothing changes, the next 12 months end about {self.fm(abs(gap))} {'short' if gap < 0 else 'ahead'}.", "Cover the bills due first, then work on the yearly figure."

    def n_insight_cards(self) -> Note | None:
        if not self.spend:
            return None
        days = len(self._days())
        return f"You spent on {days} day{'s' if days != 1 else ''} in {self.where}, {self.fm(self.total_spend / max(1, days))} on an average spending day.", "Pick the card that surprises you most and open the panel that explains it."

    def n_fc_kpis(self) -> Note | None:
        m = (self.ml().get("forecast") or {}).get("model_metrics")
        return (f"The forecast expects {self.fm(m['projected_income'])} in and {self.fm(m['projected_expense'])} out over the chosen period.", "Move the sliders above to see what a change in income or spending would do.") if m else None

    def n_loan_kpis(self) -> Note | None:
        o = build_emi_outlook(self.e)
        if not o.get("available") or not o["active"]:
            return None
        return f"EMIs now take {self.fm(o['emi_per_month'])} every month, before any other choice is made.", "Do not add an EMI until one of these ends."

    def n_family_kpis(self) -> Note | None:
        k = self.family()["kpis"]
        return (f"Family support came to {self.fm(k['total_family_care'])} in {self.where}, after refunds.", "Agree a monthly amount you can always keep, and save separately for occasions.") if k["total_family_care"] > 0 else None

    def n_eq_kpis(self) -> Note | None:
        q = build_money_eq(self.e)
        return (f"Your money EQ is {round(sum(s['score'] for s in q['skills']) / len(q['skills']))} of 100. {q['strongest']} is the strongest skill and {q['growth'].lower()} has the most room to grow.", "Work on the weakest skill only. The step for it is in the table below.") if q.get("available") else None

    def n_coach_kpis(self) -> Note | None:
        s = build_self_improvement_plan(self.e)["summary"]
        return f"The listed changes would add {self.fm(s['recurring_monthly_boost'])} to every month.", "Treat this as the most you could gain. Half of it, kept up, beats all of it for one month."

    def n_cfp_kpis(self) -> Note | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"Your cash would last {k['runway_months'] * 30:.0f} days at today's essential costs.", "Build one month of essentials before anything else. It changes every other number here."

    def n_advisor_plan(self) -> Note | None:
        p = self._plan()
        return (f"Start with step 1: {p['moves'][0]['title'].lower() if not p['moves'][0]['title'].isupper() else p['moves'][0]['title']}. The order matters more than the speed.", "Finish one step before starting the next, and look at this list again each month.") if p["available"] and p["moves"] else None

    def n_table_eq_skills(self) -> Note | None:
        q = build_money_eq(self.e)
        weak = min(q["skills"], key=lambda s: s["score"]) if q.get("available") else None
        return (f"{weak['axis']} scores lowest, at {weak['score']}.", weak["step"]) if weak else None

    # ----- Overview -----
    def n_chart_overview_donut(self) -> Note | None:
        if not self.spend:
            return None
        top, amt = next((x for x in self.spend.most_common() if self.loud(x[0])), self.spend.most_common(1)[0])
        text = f"{top} took {self.pct(amt, self.total_spend)} of spending in {self.where}."
        if self.usual[top]:
            now = amt / len(self.months)
            text += f" That is {self.fm(now)} a month against your usual {self.fm(self.usual[top])}."
        fixed = sum(v for c, v in self.spend.items() if self.e.profile.is_financing(c))
        return text, f"EMIs are {self.pct(fixed, self.total_spend)} of the total and cannot be cut quickly, so look for savings in the other slices." if fixed else "Start with the largest slice you can actually change."

    def n_chart_overview_bars(self) -> Note | None:
        m = self.movers()
        if not m and self.spend:
            total, count = 0.0, 0
            while total < self.total_spend * 0.8 and count < len(self.spend):
                total, count = total + self.spend.most_common(count + 1)[count][1], count + 1
            return (f"{count} of {len(self.spend)} categories make up {self.pct(total, self.total_spend)} of spending in {self.where}.",
                    "Work only on these. Savings in the many small categories below them change little.")
        if not m:
            return None
        up, down = m[0], m[-1]
        return (f"Biggest rise against your usual month: {up[1]} (+{self.fm(up[0])})." + (f" Biggest fall: {down[1]} ({self.fm(down[0])})." if down[0] < 0 else ""),
                f"Ask whether {up[1]} was a one-off. If it was, plan for the next one; if not, it is your new normal.")

    def n_chart_overview_inc_donut(self) -> Note | None:
        if not self.income:
            return None
        top, amt = self.income.most_common(1)[0]
        share = amt / self.total_income * 100
        return (f"{top} is {share:.0f}% of income in {self.where}.", "With one main source, your emergency fund is your second income. Build it before taking new commitments." if share >= 80 else "Several sources make you more resilient. Protect the steady ones first.")

    def n_chart_overview_inc_bars(self) -> Note | None:
        by: dict[str, set[str]] = defaultdict(set)
        amt: Counter[str] = Counter()
        window = set(self.recent)
        for t in self.all:
            if t.ym in window and t.earned:
                by[t.category].add(t.ym)
                amt[t.category] += t.earned
        steady = [c for c in by if len(by[c]) >= 10]
        rest = sum(v for c, v in amt.items() if c not in steady)
        return (f"Over the last {len(window)} complete months, {len(steady)} income source{'s' if len(steady) != 1 else ''} paid almost every month ({', '.join(steady[:3]) or 'none'}). Everything else added {self.fm(rest)}.",
                "Budget only on the steady sources. Send irregular income straight to savings or debt.")

    def n_chart_cashflow(self) -> Note | None:
        rows = [self.cash[m] for m in self.recent if m in self.cash]
        if len(rows) < 6:
            return None
        short = [r for r in rows if r["net"] < 0]
        avg = statistics.fmean(r["net"] for r in rows)
        return (f"Spending was above income in {len(short)} of the last {len(rows)} complete months, averaging {self.fm(avg)} a month.",
                f"Hold total spending at {self.fm(statistics.median(r['income'] for r in rows))} a month, your usual income." if avg < 0 else f"Move {self.fm(avg)} on salary day so the surplus is saved, not absorbed.")

    def n_chart_yearly_evo(self) -> Note | None:
        by: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for t in self.all:
            by[t.year][0] += t.earned
            by[t.year][1] += t.spend
        years = [y for y in sorted(by) if by[y][0] > 0 and y < self.e.transactions[-1].year]
        if len(years) < 4:
            return None
        a, b = years[-4], years[-1]
        gi, gs = ((by[b][k] / by[a][k]) ** (1 / 3) * 100 - 100 if by[a][k] > 0 else 0.0 for k in (0, 1))
        return (f"From {a} to {b}, income grew {gi:.0f}% a year and spending {gs:.0f}% a year.",
                "Spending is growing faster than income. Commit half of every raise to savings before it arrives." if gs > gi else "Income is outpacing spending. Keep it that way by saving part of every raise.")

    def n_chart_surplus(self) -> Note | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))]
        if not rows:
            return None
        sign, streak = rows[-1]["net"] >= 0, 0
        for r in reversed(rows):
            if (r["net"] >= 0) != sign:
                break
            streak += 1
        last_good = next((r["ym"] for r in reversed(rows) if r["net"] >= 0), None)
        if sign:
            return f"You are on a run of {streak} month{'s' if streak != 1 else ''} in surplus.", "Protect the streak: decide next month's spending total today."
        return (f"You are on a run of {streak} month{'s' if streak != 1 else ''} in deficit." + (f" The last month in surplus was {ym_label(last_good)}." if last_good else ""),
                "Aim for one green month. A single month in surplus breaks the pattern and shows what it takes.")

    def n_chart_sankey(self) -> Note | None:
        if not self.total_income or not self.spend:
            return None
        top = [x for x in self.spend.most_common() if self.loud(x[0])][:3]
        return (f"The three largest flows ({', '.join(c for c, _ in top)}) use {self.pct(sum(v for _, v in top), self.total_income)} of income in {self.where}. In total, {self.pct(self.total_spend, self.total_income)} of income flows out.",
                "Money above 100% comes from savings, loans, or cards. Trace which one paid for it." if self.total_spend > self.total_income else "Send what is left to savings the day it arrives.")

    # ----- Drilldown -----
    def _drill(self, attr: str, counter: Counter[str], kind: str) -> Note | None:
        if not counter:
            return None
        top = counter.most_common(1)[0][0]
        inner: Counter[str] = Counter()
        for t in self.rows:
            if t.category == top:
                inner[t.description] += getattr(t, attr)
        inner = +inner
        if not inner:
            return None
        desc, amt = inner.most_common(1)[0]
        if len(inner) == 1:
            return f"{top} came as a single item, \"{desc}\" ({self.fm(amt)}).", kind
        return f"Inside {top}, \"{desc}\" alone is {self.pct(amt, sum(inner.values()))} ({self.fm(amt)}).", kind

    def n_chart_drilldown(self) -> Note | None:
        return self._drill("spend", self.spend, "Click through to the payee level. One phone call or one cancelled plan at that level often does more than a general cutback.")

    def n_chart_drilldown_inc(self) -> Note | None:
        return self._drill("earned", self.income, "Check the last three entries for changes in amount or date. A small drop in take-home pay is easy to miss.")

    def n_chart_cat_trends(self) -> Note | None:
        years = [y for y in self.e.years if y < self.e.transactions[-1].year]
        if len(years) < 4:
            return None
        by: dict[str, Counter[int]] = defaultdict(Counter)
        for t in self.all:
            by[t.category][t.year] += t.spend
        a, b = years[-4], years[-1]
        c = max(filter(self.loud, by), key=lambda c: by[c][b] - by[c][a])
        return f"{c} grew the most since {a}: from {self.fm(by[c][a])} to {self.fm(by[c][b])} in {b}.", "If this growth was a decision, keep it and cut elsewhere. If it just happened, set a yearly limit."

    # ----- Pillars -----
    def _pillars(self) -> dict[str, float]:
        b = self.memo("buckets", lambda: self.e.get_budget_buckets(**self.scope, **self.flags))
        return {s["bucket"]: s["amount"] for s in b["summary"]}

    def n_chart_bucket_donut(self) -> Note | None:
        p = self._pillars()
        total = sum(p.values())
        if not total:
            return None
        return (f"Out of every 100 spent in {self.where}: {p['Needs'] / total * 100:.0f} for needs, {p['Wants'] / total * 100:.0f} for wants, {p['Luxury'] / total * 100:.0f} for luxury, {p['Savings'] / total * 100:.0f} for your future.",
                "Raise the last number by one point a month. Small steady steps last longer than big resolutions.")

    def n_chart_bucket_bench(self) -> Note | None:
        p = self._pillars()
        total = sum(p.values())
        if not total or not self.months:
            return None
        gap = p["Needs"] - 0.5 * total
        emi = sum(v for c, v in self.spend.items() if self.e.profile.is_financing(c))
        if gap <= 0:
            return "Needs are within the 50% guide.", "Use the room for savings rather than new commitments."
        return (f"Needs are {self.fm(gap / len(self.months))} a month above the 50% guide, and EMIs make up {self.pct(emi, p['Needs'])} of needs.", "This gap closes mainly when loans end, so avoid any new EMI until then.")

    def n_chart_bucket_yearly(self) -> Note | None:
        by: dict[int, Counter[str]] = defaultdict(Counter)
        for t in self.all:
            by[t.year][t.pillar] += t.spend
        share = {y: c["Savings"] / sum(c.values()) * 100 for y, c in by.items() if sum(c.values()) > 0}
        if len(share) < 3:
            return None
        best, now = max(share, key=lambda y: share[y]), max(share)
        return f"Savings were {share[best]:.0f}% of outflow in {best}, your best year, and {share[now]:.0f}% in {now}.", "You have done it before. Look at what was different that year and bring one habit back."

    def n_table_bucket_cats(self) -> Note | None:
        if len(self.spend) < 5:
            return None
        small = [v for v in self.spend.values() if v < 0.01 * self.total_spend]
        return f"{len(small)} of {len(self.spend)} categories are each under 1% of spending and add up to {self.pct(sum(small), self.total_spend)}.", "Ignore those. Review only the top five categories each month and you cover most of your money."

    def _weeks(self) -> Counter[int]:
        w: Counter[int] = Counter()
        for t in self.rows:
            w[min(3, (t.date.day - 1) // 7)] += t.spend
        return w

    def n_chart_util_weekly(self) -> Note | None:
        w = self._weeks()
        if not self.total_spend:
            return None
        top = max(w, key=lambda k: w[k])
        return f"Week {top + 1} carries {self.pct(w[top], self.total_spend)} of spending in {self.where}.", "Bills cluster here. Keep that week's money apart so the rest of the month does not depend on what is left."

    def n_chart_util_alloc24(self) -> Note | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))[-24:]]
        if len(rows) < 12:
            return None
        full = sum(r["net"] < 0 for r in rows)
        return f"Income was fully used up in {full} of the last {len(rows)} complete months.", "Pick a fixed share to keep unspent, even 2%, and take it out first."

    # ----- Dates -----
    def _days(self) -> Counter[str]:
        d: Counter[str] = Counter()
        for t in self.rows:
            d[t.date_str] += t.spend
        return +d

    def n_chart_daily_high(self) -> Note | None:
        d = self._days()
        if len(d) < 5:
            return None
        top = d.most_common(3)
        return f"Your three most expensive days make up {self.pct(sum(v for _, v in top), self.total_spend)} of spending in {self.where}. The largest was {top[0][0]} ({self.fm(top[0][1])}).", "Big days decide the month. Put known ones on a calendar a month ahead."

    def n_chart_dom(self) -> Note | None:
        d: Counter[int] = Counter()
        for t in self.rows:
            d[t.date.day] += t.spend
        if not self.total_spend:
            return None
        first = sum(v for k, v in d.items() if k <= 10)
        return f"{self.pct(first, self.total_spend)} of spending happens in the first 10 days.", "What is left on day 11 is your real budget. Divide it by the remaining days and check it once a week."

    def n_table_high_dates(self) -> Note | None:
        d = self._days()
        if len(d) < 5:
            return None
        typical = statistics.median(d.values())
        big = sum(v > 5 * typical for v in d.values())
        return f"A typical spending day costs {self.fm(typical)}. {big} day{'s' if big != 1 else ''} went above five times that.", "Check whether each of those days was planned. The unplanned ones show where a waiting rule would help."

    def n_chart_heatmap(self) -> Note | None:
        by: dict[int, list[float]] = defaultdict(list)
        for m in self.e.complete_months(sorted(self.cash))[-60:]:
            by[int(m[5:])].append(self.cash[m]["expense"])
        med = {k: statistics.median(v) for k, v in by.items() if len(v) >= 3}
        if len(med) < 6:
            return None
        hi, lo = max(med, key=lambda k: med[k]), min(med, key=lambda k: med[k])
        return f"Over five years, {MONTHS[hi]} is usually your costliest month ({self.fm(med[hi])}) and {MONTHS[lo]} the lightest ({self.fm(med[lo])}).", f"Save the difference in {MONTHS[lo]} so {MONTHS[hi]} does not need a card or a withdrawal."

    def n_chart_weekday(self) -> Note | None:
        amt: Counter[int] = Counter()
        n: Counter[int] = Counter()
        for t in self.rows:
            if t.amount < 0 and not self.e.profile.is_financing(t.category):
                amt[t.weekday] -= t.amount
                n[t.weekday] += 1
        if sum(n.values()) < 20:
            return None
        names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        top = max(amt, key=lambda k: amt[k])
        return f"Without EMIs, {names[top]} is your heaviest day ({self.pct(amt[top], sum(amt.values()))} of spending, {n[top]} payments).", f"Decide on a {names[top]} budget the evening before."

    # ----- ML & diagnostics -----
    def n_diag_issues(self) -> Note | None:
        d = self.ml().get("diagnostics")
        if not d:
            return None
        weak = min(d["pillars"], key=lambda k: d["pillars"][k]["score"] / d["pillars"][k]["max"])
        lost = d["pillars"][weak]["max"] - d["pillars"][weak]["score"]
        return f"Your weakest area is {weak.replace('_', ' ')}, which costs you {lost} of the {100 - d['health_score']} missing points.", "Work on this one area for three months. Improving everything at once rarely works."

    def n_table_cc_cards(self) -> Note | None:
        s = build_credit_card_health(self.e)["summary"]
        return f"Cards carry {self.fm(s['total_cc_debt'])} against {self.fm(s['liquid_assets'])} in cash, and {self.fm(s['r12_cc_loan_to'])} was lent to others on cards in 12 months.", "Never lend on a card: you carry the due date while someone else holds the money."

    def n_chart_forecast(self) -> Note | None:
        f = build_forecast(self.e, account=self.account, **self.flags)
        if not f.get("available"):
            return None
        gap = sum(f["income"][:12]) - sum(f["expense"][:12])
        a = f["accuracy"]
        trust = f" In tests, income was usually within {a['income_typical_miss_pct']:.0f}% and spending within {a['expense_typical_miss_pct']:.0f}%." if a else ""
        return f"If nothing changes, the next 12 months end {self.fm(abs(gap))} {'short' if gap < 0 else 'ahead'}.{trust}", "Use the sliders to find the spending cut that brings the total to zero." if gap < 0 else "Decide now where the surplus goes."

    def n_chart_mc_nw(self) -> Note | None:
        f = self.ml().get("forecast")
        if not f:
            return None
        m = f["model_metrics"]
        return f"In {m['prob_positive_savings']:.0f}% of simulated years you finish with more than you started. The middle outcome is {self.fm(m['projected_nw_p50'])}.", "This assumes no new loans and no investment withdrawals. Plan for the lower edge, not the middle."

    def n_chart_ts_rolling(self) -> Note | None:
        rows = [self.cash[m] for m in self.e.complete_months(sorted(self.cash))]
        if len(rows) < 24:
            return None

        def rate(block: list[dict[str, Any]]) -> float:
            inc = sum(r["income"] for r in block)
            return (inc - sum(r["expense"] - r["invested"] for r in block)) / inc * 100 if inc else 0.0

        now, then = rate(rows[-12:]), rate(rows[-24:-12])
        return f"Your 12-month savings rate is {now:.0f}%, " + ("about the same as a year ago." if abs(now - then) < 1 else f"{'down' if now < then else 'up'} from {then:.0f}% a year ago."), "Track only this one number each month. It smooths out one-off costs."

    def n_chart_ts_momentum(self) -> Note | None:
        rows = [self.cash[m]["expense"] for m in self.e.complete_months(sorted(self.cash))]
        if len(rows) < 12:
            return None
        a, b = statistics.fmean(rows[-3:]), statistics.fmean(rows[-12:])
        return f"The last three months averaged {self.fm(a)}, {abs(a / b - 1) * 100:.0f}% {'above' if a > b else 'below'} your 12-month average.", "Spending is speeding up. Check the last 30 days for anything new that repeats." if a > b else "You are slowing down. Move the difference to savings while it lasts."

    def n_chart_cluster_months(self) -> Note | None:
        c = self.ml().get("clusters")
        if not c or not c["month_summary"]:
            return None
        last = c["months"][-1]
        same = [m for m in c["month_summary"] if m["name"] == last["cluster_name"]][0]
        return f"Your months fall into {len(c['month_summary'])} types ({c['quality']}). {ym_label(last['ym'])} was \"{last['cluster_name']}\", like {same['months'] - 1} others.", "Open a month from the lowest-spend group and see what was missing. That is your template."

    def n_chart_cluster_cats(self) -> Note | None:
        c = self.ml().get("clusters")
        if not c or not c["categories"]:
            return None
        lumpy = [x for x in c["categories"] if x["cluster_name"] == c["categories_by_volatility"][-1] and self.loud(x["category"])]
        return f"{len(lumpy)} categories behave unpredictably, led by {', '.join(x['category'] for x in lumpy[:3])}.", "Predictable categories need a budget. Unpredictable ones need a reserve."

    def n_chart_corr(self) -> Note | None:
        s = self.ml().get("stats")
        if not s:
            return None
        pairs = [p for p in s["correlation_matrix"] if p["x"] < p["y"] and self.loud(p["x"]) and self.loud(p["y"])]
        if not pairs:
            return None
        p = max(pairs, key=lambda p: abs(p["r"]))
        if abs(p["r"]) < 0.3:
            return "No two large categories move together strongly.", "Treat each one on its own; cutting one will not pull another down."
        return f"{p['x']} and {p['y']} move {'together' if p['r'] > 0 else 'in opposite directions'} (r = {p['r']}).", "Plan them as a pair. This shows a pattern, not that one causes the other."

    def n_table_creep(self) -> Note | None:
        d = self.ml().get("diagnostics")
        if not d or not d["lifestyle_creep"]:
            return "No large category grew more than 20% in a year.", "Costs are under control here. Keep an eye on new subscriptions."
        c = [x for x in d["lifestyle_creep"] if self.loud(x["category"])] or d["lifestyle_creep"]
        return f"{len(c)} categories grew more than 20% and added {self.fm(sum(x['delta'] for x in c))} in a year, led by {c[0]['category']}.", "For each one, choose: keep, cap, or cancel. Not choosing is choosing to keep."

    # ----- Insights & accounts -----
    def n_lux_verdict(self) -> Note | None:
        x = build_lending_outlook(self.e)
        if not x.get("available"):
            return None
        return f"{self.fm(x['outstanding'])} is still with others, and past returns suggest about {self.fm(x['expected_12m'])} will come back within a year.", "Count on the lower number when you plan. Treat anything above it as a bonus."

    def n_chart_pareto(self) -> Note | None:
        run, n = 0.0, 0
        for _, v in self.spend.most_common():
            run += v
            n += 1
            if run >= 0.8 * self.total_spend:
                break
        return (f"{n} of {len(self.spend)} categories make up 80% of spending in {self.where}.", f"Set limits for these {n} only.") if n else None

    def n_chart_tx_hist(self) -> Note | None:
        amounts = sorted((-t.amount for t in self.rows if t.amount < 0), reverse=True)
        if len(amounts) < 20:
            return None
        top = amounts[: max(1, len(amounts) // 20)]
        return f"The largest 5% of payments make up {self.pct(sum(top), sum(amounts))} of the money. Half of all payments are under {self.fm(statistics.median(amounts))}.", "Spend your attention where the money is: question each large payment, and automate the small ones."

    def n_chart_assets_debt(self) -> Note | None:
        s = self.e.get_account_balances()["assets_vs_debt"]
        if len(s) < 12:
            return None
        peak, now = max(s, key=lambda r: r["assets"]), self.e.net_worth_totals()
        return f"Cash peaked at {self.fm(peak['assets'])} in {ym_label(peak['ym'])} and is {self.fm(now['assets'])} now, with {self.fm(-now['liabilities'])} on cards.", "Set a floor for your bank balance and treat it as zero."

    def n_table_anomalies(self) -> Note | None:
        u = build_unusual_payments(self.e)
        if not u["available"] or not u["items"]:
            return None
        i = next((x for x in u["items"] if self.loud(f"{x['category']} {x['payee']}")), None)
        if not i:
            return None
        return f"The most unusual payment of the past year was {self.fm(i['amount'])} to {i['payee']} on {i['date']}: {i['why']}.", "Check that you recognise every unusual payment. This is also the quickest way to catch fraud."

    def n_table_recurring(self) -> Note | None:
        b = build_bill_calendar(self.e)
        if not b["available"] or not b["commitments"]:
            return None
        keep = ("Faith & Devotion", "Generosity & Dharma", "Security & Future", "Family & People", "Health")
        subs = [c for c in b["commitments"] if c["amount"] < self.e.profile.scaled(2000) and value_of(self.e, c["category"]) not in keep]
        return f"{len(b['commitments'])} regular payments commit {self.fm(b['committed_per_month'])} a month before you make any choice. {len(subs)} are small subscriptions and fees, worth {self.fm(sum(c['per_month'] for c in subs))} a month.", "Cancel any small one you did not use in the last 60 days."

    def n_chart_accounts_bar(self) -> Note | None:
        t = self.e.net_worth_totals()
        used = sum(abs(a.signed_current_balance) > 1 for a in self.e.accounts.values())
        return f"{used} of {len(self.e.accounts)} accounts hold a balance. Together you have {self.fm(t['assets'])} and owe {self.fm(-t['liabilities'])}.", "This covers bank, wallet, and card balances only. Property and investments are not included, so list them once a year."

    def n_table_accounts(self) -> Note | None:
        rows = self.e.get_account_balances()["accounts"]
        off = [r for r in rows if abs(r["reconciliation_diff"]) > 1]
        idle = [r for r in rows if r["tx_count"] and r["last_tx_date"] < f"{self.e.transactions[-1].year - 1}"]
        first = f"{', '.join(r['name'] for r in off)} {'does' if len(off) == 1 else 'do'} not match the ledger." if off else "Every account matches the ledger."
        return f"{first} {len(idle)} have been idle for over a year.", "Close idle accounts, or make sure your family knows they exist."

    # ----- Loans -----
    def _loans(self) -> dict[str, Any]:
        return self.memo("loans", lambda: build_loan_analytics(self.e, **self.scope))

    def n_chart_loan_util(self) -> Note | None:
        u = self._loans()["utilization"]
        return (f"In months with a loan running, {u[0]['purpose']} was the largest use of money ({u[0]['pct']}%).", "Borrow only for things that outlast the loan.") if u else None

    def n_chart_loan_emi(self) -> Note | None:
        o = build_emi_outlook(self.e)
        if not o.get("available") or not o["active"]:
            return None
        return f"{len(o['active'])} EMIs take {self.fm(o['emi_per_month'])} a month, {o['share_of_income_pct'] or 0:.0f}% of income.", "When one ends, keep paying the same amount to yourself."

    def n_chart_loan_dti(self) -> Note | None:
        y = [r for r in self._loans()["yearly_trend"] if r["income"] > 0]
        if len(y) < 3:
            return None
        peak = max(y, key=lambda r: r["dti_pct"])
        return f"EMIs took {y[-1]['dti_pct']:.0f}% of income in {y[-1]['year']}. The highest was {peak['dti_pct']:.0f}% in {peak['year']}.", "Lenders grow cautious above 40%, and you should too. Aim for under 30% before any new loan."

    def n_chart_loan_clusters(self) -> Note | None:
        x = build_lending_outlook(self.e)
        if not x.get("available") or not x["people"]:
            return None
        p = x["people"][0]
        return f"{p['person']} holds {self.pct(p['outstanding'], x['outstanding'])} of what is still out.", f"About {self.fm(p['plan']['monthly'])} a month comes back, so the plan works. Lend nothing on top of it." if p["plan"] else "One conversation matters more than all the others together. Have it kindly, and put the plan in writing."

    def n_chart_loan_tracker(self) -> Note | None:
        o = build_emi_outlook(self.e)
        if not o.get("available") or not o["active"]:
            return None
        warned, open_ = next((x for x in o["active"] if x["warning"]), None), [x for x in o["active"] if x["source"] != "you"]
        if warned:
            return f"{warned['loan']}: {warned['warning']}", "Correct the figures in Settings, under Loans, because every plan in this app depends on them."
        if open_:
            return f"{len(open_)} of {len(o['active'])} loans have no terms from you yet. The largest is {open_[0]['loan']} with {self.fm(open_[0]['emi'])} a month.", "Take the total tenure, the first EMI, and the interest from the loan letter and enter them in Settings, under Loans. It takes five minutes and makes every plan more exact."
        soon = min(o["active"], key=lambda x: x["latest_end"] or "9999")
        return f"{soon['loan']} ends first, around {ym_label(soon['latest_end'])}, and frees {self.fm(soon['emi'])} a month." if soon["latest_end"] else "No loan has a known end.", "Decide today where that EMI goes afterwards."

    def n_chart_loan_split(self) -> Note | None:
        o = build_emi_outlook(self.e)
        run = [x for x in o["active"] if x["repaid"] is not None] if o.get("available") else []
        if not run:
            return ("Nobody can tell how much of your EMIs is interest, because no balance is known.", "Enter the tenure and the interest of each loan in Settings, under Loans.") if o.get("active") else None
        paid, interest = sum(x["paid"] for x in run), sum(x["interest_paid"] for x in run)
        return (f"Of {self.fm(paid)} paid in EMIs on your running loans, {self.fm(interest)} was interest ({interest / paid * 100:.0f}%).",
                f"The next EMIs pay off {self.fm(sum(x['next_repaid'] for x in run))} of the loans. Only this part makes them smaller, so ask for a lower rate where interest takes the most.")

    def n_table_emi(self) -> Note | None:
        o = build_emi_outlook(self.e)
        if not o.get("available"):
            return None
        done = o["finished"][0] if o["finished"] else None
        return (f"{done['loan']} finished in {ym_label(done['last'][:7])}, which freed {self.fm(done['emi'])} a month." if done else "No EMI finished in the past year."), "Compare the balance with your lender's statement once a year." if all(x["source"] == "you" for x in o["active"]) else "Enter the tenure of every loan in Settings, under Loans. Until then, some end dates are estimates."

    def n_chart_lending(self) -> Note | None:
        x = build_lending_outlook(self.e)
        if not x.get("available"):
            return None
        c = {p["day"]: p["returned_pct"] for p in x["curve"]}
        return f"Historically {c[90]:.0f}% of money you lent came back within 90 days and {c[365]:.0f}% within a year. What is not back by then usually takes much longer.", "Follow up at 60 days, while people still expect the question."

    def n_table_owed(self) -> Note | None:
        rows = build_owed(self.e)
        if not rows:
            return "By your records, you owe nobody money.", "Keep writing down what you borrow, also small amounts."
        top, total = rows[0], sum(r["owed"] for r in rows)
        return (f"By your records you owe {self.fm(total)} to {len(rows)} people. {top['person']} is owed the most: {self.fm(top['owed'])}." if len(rows) > 1 else f"By your records you owe {self.fm(total)} to {top['person']}."), "Ask each person whether the figure is right before you pay. A missing entry changes it."

    # ----- Pros & cons -----
    def _scores(self) -> dict[str, Any]:
        return self.memo("scores", lambda: build_category_pros_cons(self.e, **self.scope, **self.flags))

    def n_chart_pc_quad(self) -> Note | None:
        r = [x for x in self._scores()["expenses"] if x["yoy_pct"] > 20 and x["cv"] > 80 and self.loud(x["category"])]
        return (f"{len(r)} categories are both growing fast and erratic, led by {r[0]['category']}.", "Set a yearly amount for these. Monthly limits do not work for irregular costs.") if r else None

    def n_chart_pc_inc(self) -> Note | None:
        r = self._scores()["incomes"]
        return (f"{r[0]['category']} grew {r[0]['yoy_pct']:+.0f}% over the year.", "If your raise is below inflation, your real income is shrinking. Take these numbers to your next review.") if r else None

    def n_table_proscons(self) -> Note | None:
        g = Counter(x["grade"] for x in self._scores()["expenses"])
        return (f"{g['A']} categories earn an A, {g['B']} a B, and {g['C']} a C.", "Move one C to a B this quarter.") if g else None

    # ----- Family -----
    def n_family_summary_notes(self) -> Note | None:
        o = build_family_outlook(self.e)
        if not o.get("available"):
            return None
        return f"Family support was {self.fm(o['last_12m'])} in the last 12 months, {o['share_of_income_pct']:.0f}% of income.", "Tell your family what you can promise every month. Certainty is a form of care."

    def n_chart_fam_donut(self) -> Note | None:
        s = self.family()["member_share"]
        if not s:
            return None
        top = max(s, key=lambda x: x["amount"])
        return f"{self.e.profile.label_of(top['member'])} received {self.pct(top['amount'], sum(x['amount'] for x in s))} of family support in {self.where}.", "Fair does not mean equal. Ask whether anyone needs something other than money from you."

    def _primary(self) -> str:
        return self.e.profile.in_words(self.family()["primary_member"])

    def n_chart_fam_focus_cats(self) -> Note | None:
        c = self.family()["primary_categories"]
        return (f"{c[0]['category']} is the main form of support for {self._primary()} in {self.where}.", "Choose what to keep, not only what to cut.") if c else (f"No support is recorded for {self._primary()} in {self.where}.", "To focus these panels on someone else, choose another main person in Settings, under You and Your Family.")

    def n_chart_fam_focus_descs(self) -> Note | None:
        c = self.family()["primary_descriptions"]
        return (f"\"{c[0]['description']}\" is the largest item.", "Clear descriptions make this page useful years later. Keep writing them.") if c else None

    def n_chart_fam_focus_tl(self) -> Note | None:
        tl = self.family()["primary_timeline"]
        return (f"The latest entry for {self._primary()} is {ym_label(tl[-1]['ym'])}, and the total so far is {self.fm(tl[-1]['cumulative'])}.", "The line shows what you gave over time. It does not measure the relationship.") if tl else None

    def n_chart_fam_yearly(self) -> Note | None:
        y = self.family()["yearly_by_member"]
        if len(y) < 3:
            return None
        totals = [(r["year"], sum(v for k, v in r.items() if k != "year")) for r in y]
        peak = max(totals, key=lambda x: x[1])
        return f"You have supported family in {sum(v > 0 for _, v in totals)} of {len(totals)} years. The highest was {peak[0]} ({self.fm(peak[1])}).", "Look for the years that were expensive for a reason, and prepare for the next such event early."

    def n_chart_fam_parents(self) -> Note | None:
        c = self.family()["other_members_categories"]
        return (f"The largest item here is {c[0]['category']} ({self.fm(c[0]['amount'])}).", "For ageing parents, a health fund and good cover matter more than larger monthly transfers.") if c else None

    def n_chart_fam_loans(self) -> Note | None:
        k = self.family()["kpis"]
        if not k["primary_loan_to"] and not k["primary_loan_from"] and not self.family()["primary_loan_timeline"]:
            return None
        tl = self.family()["primary_loan_timeline"]
        return f"Across all years, the net amount still between you and {self._primary()} is {self.fm(tl[-1]['cumulative_net'])}.", "Within a family, decide openly whether something is a gift or a loan."

    def n_table_family_primary_agg(self) -> Note | None:
        r = self.family()["primary_aggregated"]
        return (f"{len(r)} combinations of account and category are recorded for {self._primary()} in {self.where}.", "Tick \"Exclude Loan To / Loan From\" to see gifts only.") if r else None

    def n_table_family_evidence(self) -> Note | None:
        r = self.family()["evidence_ledger"]
        return (f"{len(r)} entries back up this page in {self.where}. The latest is {r[0]['date']}.", "If a row is assigned to the wrong person, fix its description in your ledger.") if r else None

    def n_chart_care_circle(self) -> Note | None:
        o = build_family_outlook(self.e)
        if not o.get("available"):
            return None
        steady = [self.e.profile.in_words(m["name"]) for m in o["members"] if m["months"] and m["months"] >= o["window"] - 1]
        return (f"You supported {', '.join(steady[:-1]) + ' and ' + steady[-1] if len(steady) > 1 else ''.join(steady)} in almost every one of the last {o['window']} months." if steady else "Support came in bursts rather than every month."), "Steady small support often means more than rare large help. Add a visit or a call to the same rhythm."

    def n_chart_care_outlook(self) -> Note | None:
        o = build_family_outlook(self.e)
        if not o.get("available"):
            return None
        return f"Expect around {self.fm(o['forecast'][0]['mid'])} a month for family, plus {self.fm(o['reserve_per_month'])} a month on average for occasions. {o['care_in_overspent_pct']:.0f}% of last year's support came in months when you overspent.", "Put the regular amount on standing instruction and build a separate pot for occasions."

    # ----- EQ, values, purpose -----
    def n_eq_verdicts(self) -> Note | None:
        p = build_purpose(self.e)
        return (p["statement"], "Read it once more slowly. If a word feels wrong, that is worth noticing.") if p.get("available") else None

    def n_chart_eq_radar(self) -> Note | None:
        q = build_money_eq(self.e)
        if not q.get("available"):
            return None
        g = next(s for s in q["skills"] if s["axis"] == q["growth"])
        return f"Your strongest skill is {q['strongest'].lower()}, and your growth area is {q['growth'].lower()}.", g["step"]

    def n_chart_eq_family(self) -> Note | None:
        v = build_values(self.e)
        f = next((x for x in v["values"] if x["value"] == "Family & People"), None)
        return (f"Family and people took {f['share_12m']:.0f}% of the money you had a choice about in the last year, against {f['share_all']:.0f}% over all years.", "Ask one family member what help mattered most to them. The answer may not be the most expensive one.") if f else None

    def n_chart_eq_social(self) -> Note | None:
        v = {x["value"]: x for x in build_values(self.e)["values"]}
        if not v:
            return None
        give, faith = v["Generosity & Dharma"], v["Faith & Devotion"]
        return f"You gave in {give['months_active']} of {give['months']} months and supported your faith in {faith['months_active']}: {self.fm(give['amount_12m'] + faith['amount_12m'])} in all.", "Fix giving as a share of income. It then grows with you and never asks you to borrow."

    def n_chart_eq_yearly(self) -> Note | None:
        v = build_values(self.e)["values"]
        if not v:
            return None
        up, down = max(v, key=lambda x: x["shift"]), min(v, key=lambda x: x["shift"])
        return f"Compared with your lifetime average, {up['value']} gained the most ({up['shift']:+.0f} points) and {down['value']} lost the most ({down['shift']:+.0f}).", "Did you decide on this shift, or did it just happen?"

    def n_chart_values_sky(self) -> Note | None:
        v = build_values(self.e)["values"]
        if not v:
            return None
        always = [x["value"] for x in v if x["months_active"] == x["months"]]
        return f"{len(always)} of your {len(v)} values received something every single month.", "Bright small stars are habits. Large faint ones are events. A good life has both."

    def n_purpose_text(self) -> Note | None:
        p = build_purpose(self.e)
        if not p.get("available"):
            return None
        a = p["alignment"]
        if not a:
            return "You have not yet told the app which three values matter most to you.", "Choose three in Settings, under You and Your Family. It then compares what you intend with what you fund."
        return f"Your money matches the values you chose {a['score']}%.", f"The widest gap is {a['gap_value']}. Give it one small, regular amount or one hour a week."

    def n_chart_life_river(self) -> Note | None:
        c = build_life_chapters(self.e)
        if not c["available"]:
            return None
        now = c["chapters"][-1]
        return f"You are in chapter {len(c['chapters'])}, \"{now['title']}\", since {now['start']}. {now['lead']} takes {now['lead_share']:.0f}% of spending, against {now['usual_share']:.0f}% over your whole record.", "Chapters end. Write down what you want the next one to be about, and what would have to change first."

    def n_chart_life_spiral(self) -> Note | None:
        months = self.e.complete_months()
        return (f"{len(months)} months of your life are on this spiral, one turn per year.", "Find a wide band that you remember. Then find one you do not, and look up what it paid for.") if len(months) > 12 else None

    def n_chart_value_rhythm(self) -> Note | None:
        v = build_values(self.e)["values"]
        gaps = [x for x in v if x["months_active"] <= x["months"] / 2]
        return (f"{', '.join(x['value'] for x in gaps)} {'is' if len(gaps) == 1 else 'are'} missing in most months." if gaps else "None of your values goes missing for long."), "A row with gaps is a value waiting for a routine. Start with something small and monthly."

    def n_chart_hundred(self) -> Note | None:
        h = build_hundred(self.e)
        if not h["available"]:
            return None
        return (f"For every 100 you earned last year, {h['used']} went out. {h['over']} of that was not covered by income." if h["over"] else f"For every 100 you earned last year, {h['left']} stayed with you."), "Name three tiles you would happily give up. Start there."

    # ----- Coach -----
    def _shield(self) -> dict[str, Any]:
        return self.memo("shield", lambda: build_utilization_and_savings_plan(self.e, **self.scope, **self.flags)["it_shield"])

    def n_chart_coach_nw(self) -> Note | None:
        b = build_gap_bridge(self.e)
        return (f"The expected gap is {self.fm(b['start'])} a month, and the listed changes would bring it to {self.fm(b['end'])}.", "Small habits slow the fall. Reaching break-even also needs one larger decision, such as lending less or restructuring a loan." if b["end"] < 0 else "It takes all of them together, so add one a month and keep the earlier ones going.") if b["available"] and b["start"] < 0 else None

    def n_chart_coach_matrix(self) -> Note | None:
        return "Actions at the top left give the most for the least effort.", "Start one this week. Add the next only when the first feels normal."

    def n_coach_actions(self) -> Note | None:
        q = build_money_eq(self.e)
        return (f"Your growth area is {q['growth'].lower()}, so begin with the action that trains it.", "Tell one person you trust which action you chose.") if q.get("available") else None

    def n_chart_it_runway(self) -> Note | None:
        s = self._shield()
        return f"If your salary stopped today, cash would cover {s['months_survival'] * 30:.0f} days of essentials.", "Before saving more, list what you could stop within a week if income stopped. Knowing that list is protection too."

    def n_chart_it_blueprint(self) -> Note | None:
        s = self._shield()["salary_blueprint"]
        worst = max(s[1:], key=lambda r: r["actual"] - r["target"])
        return f"The largest distance from the blueprint is {worst['bucket'].split(' (')[0]}: {self.fm(worst['actual'] - worst['target'])} a month over.", "Treat the blueprint as a direction. Move 2% closer each quarter."

    def n_chart_it_stepup(self) -> Note | None:
        s = self._shield()["stepup_24m"]
        return f"Raising savings step by step leads to {self.fm(s[-1]['stepup_habit'])} in two years, against {self.fm(s[-1]['current_habit'])} on today's path.", "Schedule the increases now, on the month of your yearly raise."

    # ----- CFP -----
    def n_chart_cfp_runway(self) -> Note | None:
        k = build_cfp_advisory(self.e)["kpis"]
        return f"You are {self.fm(max(0.0, k['target_3m'] - k['liquid_cash']))} away from three months of essentials.", f"First milestone: one month ({self.fm(k['avg_mo_essential'])}). Celebrate it."

    def n_chart_cfp_5y(self) -> Note | None:
        k = build_cfp_advisory(self.e)["kpis"]
        gap = build_gap_bridge(self.e)
        extra = " Right now there is no monthly surplus to fund it." if gap.get("start", 0) < 0 else ""
        return f"The plan assumes {self.fm(k['cfp_monthly_sip'])} invested every month at 12% growth, which is not guaranteed.{extra}", "Close the monthly gap first. Investing borrowed or needed money adds risk."

    def n_cfp_memo(self) -> Note | None:
        p = build_advisor_plan(self.e)
        return (p["headline"], "Follow the ranked plan on this page from top to bottom.") if p["available"] else None

    def n_chart_gap_bridge(self) -> Note | None:
        b = build_gap_bridge(self.e)
        if not b["available"]:
            return None
        return (f"The changes shown would leave {self.fm(b['end'])} a month still to find." if b["end"] < 0 else f"Together these changes turn the gap into {self.fm(b['end'])} a month."), "Each bar uses your own earlier spending level, so you have lived this way before."

    # ----- Gallery -----
    def n_chart_streamgraph(self) -> Note | None:
        rows, keys = self.gallery()["streamgraph"], self.gallery()["stream_keys"]
        if len(rows) < 3 or not keys:
            return None
        peak = max(((r[k], k, r["year"]) for r in rows for k in keys if self.loud(k)))
        return f"The widest point is {peak[1]} in {peak[2]} ({self.fm(peak[0])}).", "Wide bands are your life events. Which one is likely next, and how much would it need?"

    def n_chart_radial(self) -> Note | None:
        r = [x for x in self.gallery()["radial"] if x["avg_expense"]]
        if len(r) < 12:
            return None
        gap = min(r, key=lambda x: x["avg_income"] - x["avg_expense"])
        return f"{MONTHS[gap['month']]} is the hardest month on average: spending exceeds income by {self.fm(gap['avg_expense'] - gap['avg_income'])}." if gap["avg_expense"] > gap["avg_income"] else "Income covers spending in every calendar month on average.", "Averages include one-off years, so use this to plan, not to predict."

    def n_chart_slope(self) -> Note | None:
        s = [x for x in self.gallery()["slopegraph"] if self.loud(x["category"]) and self.e.profile.classify_pillar(x["category"]) != "Savings"]
        if not s:
            return None
        down = min(s, key=lambda x: x["delta"])
        return f"You cut {down['category']} by {self.fm(-down['delta'])} in a year." if down["delta"] < 0 else "None of the largest categories fell this year.", "Decide where the freed money goes, or another category will take it."

    def n_chart_calendar_grid(self) -> Note | None:
        g = self.gallery()
        days = {d["date"] for d in g["calendar_days"]}
        if not days:
            return None
        return f"You spent on {len(days)} days in the {g['calendar_year']} view.", "Try two no-spend days a week. They are easier to keep than a lower daily limit."

    def n_chart_chord(self) -> Note | None:
        c = self.gallery()["chord"]
        flows = [(v, c["accounts"][i], c["accounts"][j]) for i, r in enumerate(c["matrix"]) for j, v in enumerate(r)]
        if not flows or max(flows)[0] <= 0:
            return None
        v, a, b = max(flows)
        return f"The busiest route is {a} to {b} ({self.fm(v)} over all years).", "Fewer accounts make it easier to see what you really have."

    def n_chart_dumbbell(self) -> Note | None:
        d = [x for x in self.gallery()["dumbbell"] if x["months"] >= 6 and x["avg_month"] > 0 and self.loud(x["category"])]
        if not d:
            return None
        x = max(d, key=lambda r: r["peak_month"] / r["avg_month"])
        return f"{x['category']} has the largest spike: {x['peak_month'] / x['avg_month']:.0f} times its average month.", f"Keep {self.fm(x['avg_month'])} a month aside for it and the spike stops hurting."

    def n_chart_norm_share(self) -> Note | None:
        rows, keys = self.gallery()["streamgraph"], self.gallery()["stream_keys"]
        if len(rows) < 4 or not keys:
            return None

        def share(r: dict[str, Any], k: str) -> float:
            return r[k] / (sum(r[x] for x in keys) or 1.0) * 100

        k = max(filter(self.loud, keys), key=lambda k: share(rows[-1], k) - share(rows[-4], k))
        return f"In three years, {k} went from {share(rows[-4], k):.0f}% to {share(rows[-1], k):.0f}% of your main categories.", "Shares show priorities better than amounts. Is this the order you want?"

    def n_chart_boxplot(self) -> Note | None:
        b = [x for x in self.gallery()["boxplots"] if x["months"] >= 6]
        if len(b) < 3:
            return None
        return f"Your middle month cost {self.fm(b[-1]['median'])} in {b[-1]['year']}, {(b[-1]['median'] / b[-2]['median'] - 1) * 100:+.0f}% on {b[-2]['year']}." if b[-2]["median"] else "", "Judge a year by its middle month. Peaks tell you about events, the middle tells you about your lifestyle."

    # ----- Predictions -----
    def n_chart_landing(self) -> Note | None:
        x = build_month_landing(self.e)
        if not x["available"]:
            return None
        a = x["accuracy"]
        return f"{ym_label(x['month'])} should end near {self.fm(x['spend']['mid'])}. On past months this method missed by {self.fm(a['mae'])} on average, {a['skill_pct']:.0f}% better than assuming a usual month.", f"You have about {self.fm(max(0.0, x['spend']['mid'] - x['spend']['booked']))} still to go. Every payment you postpone lowers the landing point."

    def n_chart_gap_forecast(self) -> Note | None:
        f = build_forecast(self.e)
        if not f.get("available"):
            return None
        short = sum(i < x for i, x in zip(f["income"][:12], f["expense"][:12]))
        return f"{short} of the next 12 months are expected to cost more than you earn.", "Mark the first of those months in your calendar and decide today what will pay for it."

    def n_table_models(self) -> Note | None:
        a = build_forecast(self.e).get("accuracy")
        if not a:
            return None
        cov = f" The 80% range held {a['coverage_80_pct']:.0f}% of the time, so treat it as slightly too narrow." if a["coverage_80_pct"] is not None and a["coverage_80_pct"] < 75 else ""
        return f"The spending forecast is {a['expense_skill_pct']:.0f}% more accurate than simply repeating the past, tested on {a['test_months']} months it had not seen.{cov}", "Trust the direction and the range more than any single month."

    def n_chart_bill_orbit(self) -> Note | None:
        b = build_bill_calendar(self.e)
        if not b["available"] or not b["upcoming"]:
            return None
        a = b["accuracy"]
        hit = f" This method found {a['hit_rate_pct']:.0f}% of past bills." if a["hit_rate_pct"] is not None else ""
        return f"{len(b['upcoming'])} bills worth {self.fm(b['upcoming_total'])} are expected in {b['days_ahead']} days.{hit}", "Keep this amount untouchable from salary day onward."

    def n_table_unusual(self) -> Note | None:
        u = build_unusual_payments(self.e)
        return (f"{len(u['items'])} of {u['screened']} payments in the past year stand out, worth {self.fm(u['total'])} together.", "Unusual does not mean wrong. Label each as planned, unplanned, or not mine.") if u["available"] else None

    def n_table_sinking(self) -> Note | None:
        r = build_sinking_fund(self.e)
        if not r["available"] or not r["items"]:
            return None
        top = r["items"][0]
        return f"{len(r['items'])} categories arrive in lumps. Spread evenly they cost {self.fm(r['per_month'])} a month; {top['category']} is the largest at {self.fm(top['per_month'])}.", "Open one separate account for these and move the money on salary day."

    def n_chart_eras(self) -> Note | None:
        r = build_spending_eras(self.e)
        if not r["available"] or not r["eras"]:
            return None
        x = r["eras"][-1]
        move = f", {x['change_pct']:+.0f}% on the one before" if x["change_pct"] is not None else ""
        return f"Your current spending level began in {ym_label(x['start'])}: {self.fm(x['typical_spend'])} a month{move}. Income in the same period is {self.fm(x['typical_income'])}.", "Something changed that month. Find it, because undoing one decision is easier than cutting everywhere."

    def n_chart_payees(self) -> Note | None:
        p = build_payee_segments(self.e)
        if not p["available"]:
            return None
        s = max(p["segments"], key=lambda x: x["share_pct"])
        return f"{s['payees']} of {p['payee_count']} payees, the \"{s['name'].lower()}\", receive {s['share_pct']:.0f}% of the money ({p['quality']}).", "Negotiate with the few you pay regularly. Loyalty is worth asking a discount for."

    def n_chart_month_risk(self) -> Note | None:
        r = build_month_risk(self.e)
        if not r["available"]:
            return None
        if r["useful"]:
            return f"The chance of a high-spend month in {ym_label(r['month'])} is {r['probability_pct']:.0f}%, against a usual {r['base_rate_pct']:.0f}%.", "Delay optional purchases by a month if the chance is above usual."
        return f"High-spend months cannot be predicted from your history: the model did no better than chance in {r['tested_months']} tests. They simply happen in about {r['base_rate_pct']:.0f}% of months.", "What cannot be predicted must be prepared for. That is what the reserve is for."

