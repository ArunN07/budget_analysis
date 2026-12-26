"""Building blocks for solutions: cuts, loans, people, cards, and reserves, each with real names and amounts."""

from __future__ import annotations

import math
from collections import Counter
from functools import cached_property
from typing import TYPE_CHECKING, Any

from app.deep_insights import build_cfp_advisory
from app.goal import build_goal, build_goal_payees
from app.loans import add_months, balance_for, month_label, months_for
from app.ml_engine import build_credit_card_health
from app.people import build_people
from app.predictive import build_emi_outlook, build_sinking_fund
from app.profile import member_words, matches_any
from app.purpose import meaning_of
from app.recurring import ONE_TIME, build_one_time

if TYPE_CHECKING:
    from app.advisor import _PanelNotes

    Base = _PanelNotes
else:
    Base = object

Solution = dict[str, Any]


def good(text: str, *steps: str, result: str = "") -> Solution:
    """Nothing is wrong here. The steps say how to keep it that way."""
    return {"ok": True, "problem": text, "steps": [s for s in steps if s], "result": result}


class SolutionTools(Base):
    # ----- results -----
    def bad(self, problem: str, *steps: str, gain: float = 0.0, result: str = "") -> Solution:
        """gain: money that the steps free every month."""
        return {"ok": False, "problem": problem, "steps": [s for s in steps if s], "result": result or self._gain(gain)}

    @cached_property
    def d(self) -> dict[str, Any]:
        """The goal plan. Solutions are only asked for when it is available."""
        return build_goal(self.e)

    def _future(self, monthly: float) -> float:
        """What a monthly amount grows to by the end of the goal, at the expected return."""
        r, n = (1 + self.d["goal"]["return_pct"] / 100) ** (1 / 12) - 1, self.d["goal"]["years"] * 12
        return monthly * (((1 + r) ** n - 1) / r if r else n)

    def _gain(self, x: float) -> str:
        if x < 1:
            return ""
        gap, end = max(0.0, -self.d["flow_now"]), month_label(self.d["end"])
        if gap >= 1 and x < gap:
            return f"{self.fm(x)} a month. That closes {x / gap * 100:.0f}% of the {self.fm(gap)} you are short every month."
        if gap >= 1:
            rest = x - gap
            return f"{self.fm(x)} a month. It closes your gap of {self.fm(gap)}" + (f" and leaves {self.fm(rest)} to save, about {self.fm(self._future(rest))} by {end}." if rest >= 1 else ".")
        return f"{self.fm(x)} a month, about {self.fm(self._future(x))} by {end}."

    def _grow(self, x: float) -> str:
        """For money that is saved after the gap is closed, so it must not be counted against the gap again."""
        return f"{self.fm(x)} a month saved is about {self.fm(self._future(x))} by {month_label(self.d['end'])}." if x >= 1 else "The month balances first. Saving follows."

    # ----- cuts -----
    @cached_property
    def _by_category(self) -> dict[str, dict[str, Any]]:
        return {c["category"]: self._usable(c) for c in self.d["cuts"]}

    def _row(self, category: str) -> dict[str, Any] | None:
        """The plan for one category. When the goal does not need its cut, the cut that would be possible."""
        return self._by_category.get(category)

    @staticmethod
    def _usable(c: dict[str, Any]) -> dict[str, Any]:
        if c["cut"] >= 1:
            return c if c["new"] >= 1 else {**c, "how": ""}
        return {**c, "cut": c["most"], "new": c["now"] - c["most"], "how": ""}

    def _levers(self, n: int = 3, among: Any = None, pillars: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        """The largest cuts of the plan, or the largest possible ones when the goal needs none."""
        rows = [c for c in self.d["cuts"] if self.loud(c["category"]) and (among is None or c["category"] in among) and (not pillars or c["pillar"] in pillars)]
        planned = [c for c in rows if c["cut"] >= 1]
        return sorted(planned or [self._usable(c) for c in rows if c["most"] >= 1], key=lambda c: -c["cut"])[:n]

    @cached_property
    def _treated(self) -> set[str]:
        """Categories that also pay for health, such as trips to a clinic."""
        window = set(self.e.complete_months()[-12:])
        return {t.category for t in self.e.transactions if t.ym in window and t.spend > 0 and meaning_of(self.e, t) == "Health"}

    def _health_first(self, rows: list[dict[str, Any]]) -> str:
        names = [c["category"] for c in rows if not c["keep"] and c["category"] in self._treated]
        return f" Within {names[0]}, treatment always comes first." if names else ""

    def _limit(self, c: dict[str, Any]) -> str:
        if c["category"] == ONE_TIME:
            return f"{ONE_TIME}: {self.fm(c['new'] * 12)} in a whole year instead of {self.fm(c['now'] * 12)}."
        if c["new"] < 1:
            return f"{c['category']}: nothing for now instead of {self.fm(c['now'])} a month.{self._health_first([c])}"
        return f"{c['category']}: {self.fm(c['new'])} a month instead of {self.fm(c['now'])}.{self._health_first([c])}"

    def _list(self, rows: list[dict[str, Any]]) -> str:
        return ", ".join(f"{c['category']} {self.fm(c['new'])} (now {self.fm(c['now'])})" for c in rows)

    def _limits(self, rows: list[dict[str, Any]]) -> list[str]:
        """One line, so that panels about the whole month keep room for what is special about them."""
        return [self._limit(rows[0])] if len(rows) == 1 else [f"New monthly limits: {self._list(rows)}.{self._health_first(rows)}"] if rows else []

    def _family_name(self, name: str) -> bool:
        return any(matches_any(name, member_words(m)) for m in self.e.profile.family_members)

    def _touchable(self, payee: str) -> bool:
        """Never suggest to pay less to family, to a place of worship, or for health."""
        words = [w for v in ("Health", "Faith & Devotion", "Generosity & Dharma") for w in self.e.profile.value_keywords.get(v, [])]
        return self.loud(payee) and not self._family_name(payee) and not matches_any(payee, [*words, "fitness", "gym", "yoga", "ashram", "temple", "hospital", "clinic", "pharmacy"])

    @staticmethod
    def _sum(rows: list[dict[str, Any]]) -> float:
        return sum(c["cut"] for c in rows)

    def _payee_step(self, category: str) -> str:
        """The one or two payees that decide about a category."""
        if category == ONE_TIME:
            top = sorted((e for e in build_one_time(self.e)["events"] if self._touchable(f"{e['category']} {e['what']}")), key=lambda e: -e["amount"])[:3]
            return "Last year these were the largest: " + ", ".join(f"{e['what']} {self.fm(e['amount'])}" for e in top) + ". Save for the next one first, and wait 30 days before you buy it." if top else ""
        row = self._row(category)
        rows = [p for p in build_goal_payees(self.e, category)["rows"] if p["payee"] not in row["contracts"] and self._touchable(p["payee"])] if row and row["group"] != "Family support" else []
        free = row["now"] - row["fixed"] if row else 0.0
        if not rows or free <= 0:
            return ""
        share = min(1.0, row["cut"] / free)
        if share > 0.99:
            return f"Buy nothing more from {' and '.join(p['payee'] for p in rows[:2])} for now."
        return "Start with " + " and ".join(f"{p['payee']}: {self.fm(p['now'] * (1 - share))} a month instead of {self.fm(p['now'])}" for p in rows[:2]) + "."

    def _fix(self, category: str) -> tuple[list[str], float]:
        """Steps for one category, and what they free a month. Protected ones get help from elsewhere."""
        if self.e.profile.is_financing(category):
            return self._loan_steps()
        row = self._row(category)
        if self.e.profile.classify_pillar(category) == "Savings" and (row is None or row["pillar"] == "Savings"):
            if row:
                return [f"Keep {category}: the policy protects your family.", *self._limits(self._levers(2))], self._sum(self._levers(2))
            return [f"{category} is money for your own future, so it is not a loss. Pay it only from money that is left over, never from a loan or a card.", self._save_step()], 0.0
        if row is None:
            other = self._levers(2)
            return [f"{category} cost nothing in the last 12 months, so this one is solved.", *self._limits(other)], self._sum(other)
        if row["cut"] < 1:
            other = self._levers(2)
            return [f"Do not cut {category}. {row['why']}", f"Take the money from here instead: {self._list(other)}."] if other else [f"Do not cut {category}. {row['why']}"], self._sum(other)
        return [self._limit(row) + (f" {row['how']}" if row["how"] else ""), self._payee_step(category)], row["cut"]

    def _changeable(self, counter: Counter[str]) -> str | None:
        """The largest category that can really be changed."""
        return next((c for c, _ in counter.most_common() if self.loud(c) and (r := self._row(c)) and r["cut"] >= 1), None)

    # ----- money without a job -----
    def _free(self) -> float:
        """What the plan leaves for everyday choices in a month, without contracts and protected categories."""
        return sum(c["new"] - c["fixed"] for c in self.d["cuts"] if not c["keep"])

    def _save_step(self) -> str:
        x = self.d["flow_plan"]
        return f"Set up an automatic transfer of {self.fm(x)} for the day after your salary, once the cuts are in place." if x >= 1 else "First bring the month to zero. Saving starts when nothing is missing any more."

    def _months_to(self, amount: float) -> str:
        """How long the plan needs to save an amount."""
        x = self.d["flow_plan"]
        if x < 1:
            return "It can start when an EMI ends or income rises, because the cuts only close the gap."
        n = max(1, math.ceil(amount / x))
        return f"With the {self.fm(x)} a month that the plan frees, this takes {n} month{'s' if n != 1 else ''}, until about {month_label(add_months(self.d['start'], n - 1))}."

    def _pots(self) -> list[dict[str, Any]]:
        """Costs that come in lumps, with what the plan allows for them a month."""
        r = build_sinking_fund(self.e)
        rows = [i for i in r["items"] if self.loud(i["category"])] if r["available"] else []
        rows = [{**i, "save": min(i["per_month"], row["new"]) if (row := self._row(i["category"])) else i["per_month"]} for i in rows]
        return [i for i in rows if i["save"] >= 1]  # Nothing to save for a category that stops.

    # ----- loans -----
    def _active(self) -> list[dict[str, Any]]:
        o = build_emi_outlook(self.e)
        return sorted(o["active"], key=lambda x: -x["emi"]) if o.get("available") else []

    def _cheaper(self, x: dict[str, Any], points: float = 1.0) -> tuple[float, float] | None:
        """EMI saved a month and in total when the rate falls, with the same end date."""
        if not x["left"] or not x["to_go"] or x["rate"] <= points:
            return None
        before, after = (x["left"] / balance_for(1.0, r, x["to_go"]) for r in (x["rate"], x["rate"] - points))
        return before - after, (before - after) * x["to_go"]

    def _sooner(self, x: dict[str, Any]) -> tuple[int, float] | None:
        """Months and interest saved by paying one more EMI every year."""
        if not x["left"] or not x["to_go"]:
            return None
        n, usual = months_for(x["left"], x["emi"] * 13 / 12, x["rate"]), months_for(x["left"], x["emi"], x["rate"])
        return (usual - n, x["emi"] * usual - x["emi"] * 13 / 12 * n) if n and usual and usual > n else None

    def _loan_steps(self) -> tuple[list[str], float]:
        """Rate, early payment, and the job of an EMI that ends."""
        loans, steps, gain = self._active(), [], 0.0
        if not loans:
            return ["You have no running EMI. Keep it that way while you save."], 0.0
        big = loans[0]
        if big["left"] is None:
            steps.append(f"Enter the tenure and the interest of {big['loan']} in Settings, under Loans. Without them nobody can tell what a better rate would save.")
        elif (c := self._cheaper(big)) and big["to_go"] > 12:
            steps.append(f"Ask the lender of {big['loan']} for a lower rate than {big['rate']:g}%, and get one offer from another bank. One point less saves {self.fm(c[0])} a month and {self.fm(c[1])} in all, before fees.")
            gain = c[0]
        if big["left"] and (s := self._sooner(big)) and s[0] >= 6:
            steps.append(f"When a bonus arrives, pay one extra EMI a year on {big['loan']}. It then ends {s[0]} months sooner and saves about {self.fm(s[1])} of interest.")
        soon = min((x for x in loans if x["latest_end"]), key=lambda x: x["latest_end"], default=None)
        if soon and soon["latest_end"] <= self.d["end"]:
            steps.append(f"{soon['loan']} ends around {month_label(soon['latest_end'])}. Move its {self.fm(soon['emi'])} a month to savings from the next month on.")
        steps.append("Take no new EMI until then.")
        return steps, gain

    # ----- people -----
    def _debtors(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """People who owe money: with instalments, and without."""
        rows = [p for p in build_people(self.e)["people"] if p["balance"] > self.e.profile.scaled(10000)]
        return [p for p in rows if p["plan"]], sorted((p for p in rows if not p["plan"]), key=lambda p: -p["balance"])

    def _people_steps(self) -> tuple[list[str], float]:
        paying, silent = self._debtors()
        steps, gain = [], 0.0
        for p in paying[:1]:
            steps.append(f"Keep the instalments of {p['person']}: {self.fm(p['plan']['monthly'])} a month until about {month_label(p['plan']['clear_by'])}. Move each one to your reserve on the day it arrives.")
        for p in silent[:2]:
            payer = next((x["person"] for x in paying if p["person"] in x["linked"]), None)
            if payer:
                steps.append(f"Ask {payer} whether the instalments also cover the {self.fm(p['balance'])} open with {p['person']}. If not, agree on {self.fm(p['balance'] / 36)} a month for it.")
            else:
                n = 36 if p["balance"] > self.e.profile.scaled(50000) else 12
                steps.append(f"Agree on {self.fm(p['balance'] / n)} a month for {n} months with {p['person']}, who has {self.fm(p['balance'])} open.")
                gain += p["balance"] / n
        lent = sum(p["lent_12m"] for p in [*paying, *silent])
        steps.append("Lend nothing new until your own reserve is full." + (f" In the last 12 months {self.fm(lent)} of new money went to people who still owe you." if lent > self.e.profile.scaled(5000) else ""))
        return steps, gain

    # ----- cards and reserve -----
    def _card(self) -> dict[str, float]:
        return build_credit_card_health(self.e)["summary"]

    def _card_steps(self) -> list[str]:
        card, cash = self.d["card"], self.d["cash"]
        if card < 1:
            return ["Keep paying every card in full by its due date."]
        lent = self._card()["r12_cc_loan_to"]
        return [
            f"Pay the {self.fm(card)} on your cards in full from the next salary, before any other spending." + (f" Your accounts hold {self.fm(cash)}." if cash < card else ""),
            "Switch on automatic payment of the full amount at your bank, so that no interest starts.",
            f"Stop lending on cards. It was {self.fm(lent)} in 12 months." if lent > self.e.profile.scaled(5000) else "",
        ]

    def _needs(self) -> float:
        """One month of needs with EMIs."""
        return build_cfp_advisory(self.e)["kpis"]["avg_mo_essential"]

    def _reserve(self, months: int = 1) -> tuple[list[str], str]:
        short = max(0.0, self._needs() * months - self.d["cash"])
        if short < 1:
            return [f"You already hold {months} month{'s' if months > 1 else ''} of needs. Keep it apart from daily money."], ""
        return [f"Open a separate savings account and fill it to {self.fm(self._needs() * months)}, which is {months} month{'s' if months > 1 else ''} of needs. {self.fm(short)} is missing.",
                *self._limits(self._levers(2)), "Send every bonus, refund, and repayment there first."], self._months_to(short)
