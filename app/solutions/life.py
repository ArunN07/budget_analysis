"""Solutions for the pages about commitments and people: loans, grades, family, values, investments, and the separation."""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.loans import add_months, month_label, months_between
from app.panel_details import join
from app.people import build_owed
from app.predictive import build_emi_outlook, build_lending_outlook
from app.purpose import build_family_outlook, build_hundred, build_life_chapters, build_money_eq, build_purpose, build_values
from app.solutions.base import Solution, SolutionTools, good

JOY = ("Joy & Experiences", "Everyday Self")


class LifeSolutions(SolutionTools):
    # ----- loans -----
    def _loan_fix(self, problem: str) -> Solution:
        steps, gain = self._loan_steps()
        return self.bad(problem, *steps, gain=gain)

    def s_loan_kpis(self) -> Solution | None:
        if not self._active():
            return good("You have no running EMI.", self._save_step())
        share, limit = self.d["emi_now"] / self.d["income_now"] * 100, self.e.profile.rule("emi_limit_pct")
        if share <= limit:
            return good(f"EMIs take {share:.0f}% of your income, which leaves room to save.", self._loan_steps()[0][0])
        return self._loan_fix(f"The EMIs that still run take {self.fm(self.d['emi_now'])} a month, {share:.0f}% of your income. Up to {limit}% leaves room to save.")

    def s_chart_loan_emi(self) -> Solution | None:
        loans = self._active()
        known = [x for x in loans if x["left"]]
        if not loans:
            return good("You have no running EMI.", self._save_step())
        if not known:
            return self._loan_fix("No loan has a known balance, so nobody can say which one to pay first.")
        cost = lambda x: x["left"] * x["rate"] / 1200  # noqa: E731
        interest, dear, small = sum(map(cost, known)), max(known, key=lambda x: x["rate"]), min(known, key=lambda x: x["left"])
        same = dear is small
        return self.bad(f"About {self.fm(interest)} of your EMIs is interest this month. It buys you nothing.",
                        f"Pay extra on {dear['loan']} first: it has the highest rate, {dear['rate']:g}%." + (f" {self.fm(small['left'])} ends it completely and frees {self.fm(small['emi'])} a month." if same else ""),
                        "" if same else f"If you need a quick success, close {small['loan']} first. {self.fm(small['left'])} ends it and frees {self.fm(small['emi'])} a month.",
                        "Use bonuses, refunds, and repaid money for this, never the money for the month.", result=f"{self.fm(small['left'])} once, and then {self.fm(small['emi'])} a month is yours." if same else f"Every {self.fm(self.e.profile.scaled(100000))} paid early on {dear['loan']} saves {self.fm(self.e.profile.scaled(100000) * dear['rate'] / 100)} of interest a year.")

    def s_chart_loan_dti(self) -> Solution | None:
        income, loans, limit = self.d["income_now"], self._active(), self.e.profile.rule("emi_limit_pct")
        share = self.d["emi_now"] / income * 100
        if share <= limit:
            return good(f"EMIs take {share:.0f}% of income.", "Keep it below this line before you agree to a new loan.")
        left, path = self.d["emi_now"], []
        for x in sorted((x for x in loans if x["latest_end"]), key=lambda x: x["latest_end"]):
            left -= x["emi"]
            path.append(f"{left / income * 100:.0f}% after {x['loan']} ends ({month_label(x['latest_end'])})")
            if left / income * 100 <= limit:
                break
        over = self.d["emi_now"] - income * limit / 100
        return self.bad(f"The EMIs that still run take {share:.0f}% of your income, without loans that have ended. For {limit}% they would have to be {self.fm(over)} a month lower.", "Take no new loan. Time alone then brings it down: " + ", ".join(path) + "." if path else "Take no new loan, and enter the tenure of each loan to see when this improves.",
                        self._loan_steps()[0][0], f"Or raise income: with {self.fm(self.d['emi_now'] / limit * 100)} a month the same EMIs would be {limit}%.", gain=self._loan_steps()[1], result="" if self._loan_steps()[1] else "The share falls with every loan that ends.")

    def s_chart_loan_util(self) -> Solution | None:
        u = self._loans()["utilization"]
        if not u:
            return None
        inv = self._inv()
        wait = inv["waiting"][0] if inv and inv["waiting"] else None
        if wait and wait["emi"]:
            return self.bad(f"You pay {self.fm(wait['emi'])} a month for {wait['name']}, which you have not received.", self._short(inv, wait["name"]), "Never again pay the full price before the papers are registered.", result=f"You get the papers or {self.fm(wait['put'])} back.")
        return self.bad(f"Borrowed money went mostly to {u[0]['purpose']} ({u[0]['pct']}%).", "Before any new loan write down three numbers: the total cost with interest, the EMI as a share of income, and what the thing is worth when the loan ends.", *self._loan_steps()[0][:1], gain=self._loan_steps()[1])

    def s_chart_loan_clusters(self) -> Solution | None:
        return self.s_lux_verdict()

    def s_chart_lending(self) -> Solution | None:
        x = build_lending_outlook(self.e)
        if not x.get("available"):
            return None
        c = {p["day"]: p["returned_pct"] for p in x["curve"]}
        paying, silent = self._debtors()
        late = [p for p in silent if p["balance"] > self.e.profile.scaled(10000)]
        lost = x["lent_12m"] * (100 - c[365]) / 100
        if x["lent_12m"] < self.e.profile.scaled(5000) and not late:
            return good("You lend little, and nobody without a plan owes you a large amount.", "Keep it that way.")
        return self.bad(f"{100 - c[365]:.0f} of every 100 you lend is not back after a year. You lent {self.fm(x['lent_12m'])} in the last 12 months.", "Write to these people this week: " + ", ".join(f"{p['person']} ({self.fm(p['balance'])})" for p in late[:3]) + "." if late else "", "For every new loan agree on a date and an instalment before you send the money, and ask after 60 days.",
                        f"Set a limit for the year, for example {self.fm(self.d['income_now'] * self.e.profile.rule('lend_limit_pct') / 100)} in all.", result=f"By your own record, about {self.fm(lost)} of last year's loans would otherwise still be out after a year.")

    def s_table_owed(self) -> Solution | None:
        rows = build_owed(self.e)
        if not rows:
            return good("You owe nobody money, by your records.", "Keep it that way.")
        scaled, total = self.e.profile.scaled, sum(r["owed"] for r in rows)
        small, large = [r for r in rows if r["owed"] <= scaled(5000)], [r for r in rows if r["owed"] > scaled(5000)]
        steps = [f"Ask {join([r['person'] for r in rows[:3]])} whether the figure is right, and write it down with a date."]
        if small:
            steps.append(f"Then settle the small ones: {self.fm(sum(r['owed'] for r in small))} clears {len(small)} of {len(rows)}.")
        if large:
            n = 36 if large[0]["owed"] > scaled(50000) else 12
            steps.append(f"Offer {large[0]['person']} {self.fm(large[0]['owed'] / n)} a month for {n} months. Start when your month is no longer short." if self.d["flow_now"] < 0 else f"Offer {large[0]['person']} {self.fm(large[0]['owed'] / n)} a month for {n} months, on the day your income arrives.")
        return self.bad(f"{self.fm(total)} belongs to other people, by your records.", *steps, result="Nobody has to ask you for the money.")

    def s_chart_loan_tracker(self) -> Solution | None:
        loans = self._active()
        if not loans:
            return good("You have no running EMI.", self._save_step())
        warned = next((x for x in loans if x["warning"]), None)
        if warned:
            return self.bad(f"The figures of {warned['loan']} do not fit together.", warned["warning"], "Take the loan letter and correct the tenure, the first EMI, or the interest in Settings, under Loans.", result="Every plan in this app becomes right again.")
        open_ = [x for x in loans if x["source"] != "you"]
        if open_:
            return self.bad(f"{join([x['loan'] for x in open_])} {'has' if len(open_) == 1 else 'have'} no terms from you, so {'its' if len(open_) == 1 else 'their'} end is only an estimate.", f"Find the loan letter of {open_[0]['loan']}. Enter the total tenure, the first EMI, and the interest in Settings, under Loans.", *self._loan_steps()[0][:2], gain=self._loan_steps()[1])
        far = max(loans, key=lambda x: x["to_go"] or 0)
        s = self._sooner(far)
        return self.bad(f"{far['loan']} runs until {month_label(far['latest_end'])}, {far['to_go']} more EMIs.", f"One extra EMI a year ends it {s[0]} months sooner." if s else "", *self._loan_steps()[0][:1], gain=self._loan_steps()[1]) if far["latest_end"] and (far["to_go"] or 0) > 60 else good("All loans have a known end within five years.", *self._loan_steps()[0][-2:])

    def s_chart_loan_split(self) -> Solution | None:
        loans = self._active()
        known = [x for x in loans if x["repaid"] is not None]
        if not loans:
            return good("You have no running EMI.", self._save_step())
        if not known:
            return self.bad("How much of your EMIs is interest is unknown.", "Enter the tenure and the interest of each loan in Settings, under Loans.", result="Every month shows how much of an EMI makes the loan smaller.")
        top = max(known, key=lambda x: x["emi"] - x["next_repaid"])
        share = (1 - top["next_repaid"] / top["emi"]) * 100
        steps, gain = self._loan_steps()
        if share < 25:
            return good(f"Interest takes at most {share:.0f} of every 100 you pay.", *steps[:1])
        return self.bad(f"Of every 100 you pay for {top['loan']} now, {share:.0f} are interest and only {100 - share:.0f} make the loan smaller.", *steps[:3], gain=gain, result="" if gain else "A larger part of each EMI pays off the loan.")

    def s_table_emi(self) -> Solution | None:
        o = build_emi_outlook(self.e)
        if not o.get("available"):
            return None
        done = o["finished"][0] if o["finished"] else None
        loans = sorted((x for x in self._active() if x["latest_end"]), key=lambda x: x["latest_end"])
        if not done and not loans:
            return self._loan_fix("No loan has a known end.") if self._active() else good("You have no running EMI.")
        steps = [f"{x['loan']}: from {month_label(add_months(x['latest_end'], 1))} send {self.fm(x['emi'])} a month to savings." for x in loans if x["latest_end"] <= self.d["end"]][:2]
        if done and months_between(done["last"][:7], self.d["start"]) <= 12:
            lost = self.d["flow_now"] < 0
            return self.bad(f"{done['loan']} ended in {month_label(done['last'][:7])} and freed {self.fm(done['emi'])} a month" + (", but the month still does not balance. The money was absorbed." if lost else "."), *(self._limits(self._levers(2)) if lost else [f"Set up a transfer of {self.fm(done['emi'])} on the old EMI date."]), *steps, result=f"The next EMIs that end become savings: {self.fm(sum(x['emi'] for x in loans if x['latest_end'] <= self.d['end']))} a month by {month_label(max((x['latest_end'] for x in loans if x['latest_end'] <= self.d['end']), default=self.d['end']))}." if steps else "")
        return self.bad("The money of a finished EMI disappears unless it gets a new job at once.", *(steps or self._loan_steps()[0][:1]), "Set a reminder for the month of the last EMI.", result="The money of every finished EMI goes to you.")

    # ----- grades -----
    def s_chart_pc_quad(self) -> Solution | None:
        r = [x for x in self._scores()["expenses"] if x["yoy_pct"] > 20 and x["cv"] > 80 and self.loud(x["category"])]
        rows = [c for x in r if (c := self._row(x["category"])) and c["cut"] >= 1][:3]
        if not rows:
            return good("No category that you can change grows fast and jumps at the same time.", self._save_step())
        return self.bad(f"{join([c['category'] for c in rows])} grow fast and come irregularly, so a monthly limit does not hold them.", *[f"{c['category']}: {self.fm(c['new'] * 12)} for the whole year instead of {self.fm(c['now'] * 12)}." for c in rows], "Note after each purchase what is left of the year's amount.", gain=self._sum(rows))

    def s_chart_pc_inc(self) -> Solution | None:
        return self.s_chart_eco_income() or self.s_chart_drilldown_inc()

    def s_table_proscons(self) -> Solution | None:
        weak = [x["category"] for x in self._scores()["expenses"] if x["grade"] == "C" and self.loud(x["category"])]
        rows = self._levers(3, set(weak))
        if not weak:
            return good("No category has the grade C.", self._save_step())
        if not rows:
            return good("The categories with the grade C are protected or too small to matter.", *self._limits(self._levers(2)))
        return self.bad(f"{len(weak)} categories have the grade C. {join([c['category'] for c in rows])} cost you the most.", *[f"{self._limit(c)} {c['how']}".strip() for c in rows], gain=self._sum(rows))

    # ----- family -----
    def _family(self) -> dict[str, Any] | None:
        o = build_family_outlook(self.e)
        return o if o.get("available") else None

    def _people_supported(self, o: dict[str, Any]) -> list[dict[str, Any]]:
        """Single persons, without rows that stand for several people."""
        return [m for m in o["members"] if self.loud(m["name"]) and "&" not in m["name"] and "family" not in m["name"].lower()]

    def _family_group(self) -> tuple[list[dict[str, Any]], float]:
        rows = self._levers(3, {c["category"] for c in self.d["cuts"] if c["group"] == "Family support"})
        return rows, self._sum(rows)

    def _family_plan(self, problem: str, *first: str) -> Solution | None:
        o = self._family()
        if not o:
            return None
        rows, gain = self._family_group()
        fixed = max(0.0, o["typical_month"] - gain)
        return self.bad(problem, *first, f"Promise one fixed amount of {self.fm(fixed)} a month and send it the day after your salary.", f"Keep {self.fm(o['reserve_per_month'])} a month apart for festivals, visits, and emergencies.", "Tell your family the amount yourself. They can plan with it, and nobody has to ask.", gain=gain, result="" if gain >= 1 else "Your family can rely on it, and your month stays predictable.")

    def s_family_kpis(self) -> Solution | None:
        o = self._family()
        if not o:
            return None
        if o["care_in_overspent_pct"] < 50:
            return good(f"Family support is {o['share_of_income_pct']:.0f}% of your income and mostly comes from months that balance.", f"Keep {self.fm(o['typical_month'])} a month as a fixed promise.")
        return self._family_plan(f"{o['care_in_overspent_pct']:.0f}% of last year's support was given in months when you had already spent too much.")

    def s_family_summary_notes(self) -> Solution | None:
        o = self._family()
        if not o:
            return None
        rows, gain = self._family_group()
        if o["share_of_income_pct"] <= 15 or not rows:
            return good(f"Family support takes {o['share_of_income_pct']:.0f}% of your income, which you can carry.", f"Keep {self.fm(o['typical_month'])} a month fixed.")
        return self.bad(f"Family support takes {o['share_of_income_pct']:.0f}% of your income, on top of {self.d['emi_now'] / self.d['income_now'] * 100:.0f}% for EMIs.", f"Make only small changes, and talk about them first: {self._list(rows)}.", "Ask brothers, sisters, or relatives to take over one regular bill.", gain=gain)

    def s_chart_fam_donut(self) -> Solution | None:
        o = self._family()
        now = sorted((m for m in self._people_supported(o) if m["usual_month"] > 0), key=lambda m: -m["usual_month"]) if o else []
        if not now:
            return good("No family member received support in the last 12 months.")
        whole = sum(m["usual_month"] for m in now)
        top = now[0]
        return self.bad(f"{top['label']} receives {top['usual_month'] / whole * 100:.0f}% of today's regular support. Without a fixed sum, neither of you can plan.", f"Agree on a fixed sum near {self.fm(top['usual_month'])} a month for {self.e.profile.in_words(top['name'])}.", *[f"{m['label']}: {self.fm(m['usual_month'])} a month." for m in now[1:3]], "Pay large bills, such as medicine, directly and outside of this sum.", result="Support becomes a plan and no longer depends on the state of your account.")

    def s_chart_fam_yearly(self) -> Solution | None:
        o = self._family()
        y = self.family()["yearly_by_member"]
        if not o or len(y) < 3:
            return None
        totals = [(r["year"], sum(v for k, v in r.items() if k != "year")) for r in y]
        peak = max(totals, key=lambda x: x[1])
        extra = max(0.0, peak[1] - o["last_12m"])
        return self.bad(f"One expensive year can come again. {peak[0]} cost {self.fm(peak[1])}.", "Write down which large events are likely in the next three years: health, a wedding, repairs.", f"Save {self.fm(extra / 36)} a month for them." if extra >= 1 else f"Keep {self.fm(o['reserve_per_month'])} a month for them.", "Check what the health cover of your parents pays, before you need it.", result=f"In three years a year like {peak[0]} is covered without a loan." if extra >= 1 else "The next event needs no loan.")

    def _no_longer(self) -> str | None:
        """The month of the last support for the main member, when it is more than half a year ago."""
        tl = self.family()["primary_timeline"]
        last = self.e.transactions[-1].ym
        return tl[-1]["ym"] if tl and months_between(tl[-1]["ym"], last) > 6 else None

    def _focus(self, say: str) -> Solution | None:
        tl = self.family()["primary_timeline"]
        if not tl:
            return good(f"No support is recorded for {self._primary()} here.", "Look at the other family panels, or choose another main person in Settings.")
        end = self._no_longer()
        if end:
            return good(f"Nothing is open here. The last support for {self._primary()} was in {month_label(end)}.", say)
        o = self._family()
        m = next((m for m in o["members"] if m["name"] == self.family()["primary_member"]), None) if o else None
        return self.bad(f"Support for {self._primary()} has no fixed amount.", f"Agree on about {self.fm(m['usual_month'])} a month." if m else "Agree on a fixed amount.", say, result="Both sides know what to expect.")

    def s_chart_fam_focus_cats(self) -> Solution | None:
        return self._focus("Keep these records as they are; they show what you gave.")

    def s_chart_fam_focus_descs(self) -> Solution | None:
        return self._focus("If a description is unclear, complete it now while you still remember.")

    def s_chart_fam_focus_tl(self) -> Solution | None:
        return self._focus("There is no need to look at this line every month.")

    def s_table_family_primary_agg(self) -> Solution | None:
        return self._focus("Export this table once and keep it with your papers.")

    def s_chart_fam_parents(self) -> Solution | None:
        o = self._family()
        med = [c for c in self.d["cuts"] if c["keep"] and c["why"].startswith("Health") and self.loud(c["category"])]
        cost = sum(c["now"] for c in med)
        if not o or cost < 1:
            return good("No regular medical cost is recorded for your family.", "Check the health cover of your parents once a year.")
        return self.bad(f"Medical costs come to {self.fm(cost)} a month now, and one hospital stay can cost many times that.", f"Build a health fund of {self.fm(cost * 6)}, which is six months of today's cost.", "Ask the insurer in writing: sum insured, waiting time, and what your parents have to pay themselves.", "Ask the doctor whether regular medicine can be bought for three months at once, and whether a generic one is as good.", result=self._months_to(cost * 6))

    def s_chart_fam_loans(self) -> Solution | None:
        tl = self.family()["primary_loan_timeline"]
        if not tl:
            return None
        net = tl[-1]["cumulative_net"]
        if abs(net) < self.e.profile.scaled(10000):
            return good(f"Lending and repaying with {self._primary()} is almost even: {self.fm(abs(net))} is left.", "Treat it as settled.")
        return self.bad(f"{self.fm(abs(net))} is open {'from' if net > 0 else 'to'} {self._primary()}.", "Decide whether it is a loan or a gift, and write that down.", f"If it is a loan, agree on {self.fm(abs(net) / 24)} a month.", gain=net / 24 if net > 0 else 0.0, result="" if net > 0 else "The question is closed for both of you.")

    def s_table_family_evidence(self) -> Solution | None:
        r = self.family()["evidence_ledger"]
        blank = sum(not (x["description"] or "").strip() for x in r)
        return good(f"{len(r)} entries back up this page" + (f", and {blank} have no description." if blank else ", and each has a description."), "Search for one name you know and check three rows. If they fit, the rest does too.", "Always write the person's name first in the description.") if r else None

    def s_chart_care_circle(self) -> Solution | None:
        o = self._family()
        if not o:
            return None
        gaps = [m for m in self._people_supported(o) if m["months"] and m["months"] < o["window"] - 1]
        if not gaps:
            return good("Everyone you support now can count on you every month.", "Add one call or visit a month. It costs nothing.")
        g = min(gaps, key=lambda m: m["months"])
        return self.bad(f"{g['label']} was supported in only {g['months']} of {o['window']} months.", f"Send {self.fm(g['amount_12m'] / 12)} every month and not {self.fm(g['amount_12m'] / g['months'])} now and then.", "If it was for one occasion only, nothing has to change.", result="The same money helps more, because it can be planned.")

    def s_chart_care_outlook(self) -> Solution | None:
        o = self._family()
        if not o:
            return None
        return self._family_plan(f"About {self.fm(o['forecast'][0]['mid'])} a month will be needed, and in an expensive month up to {self.fm(o['forecast'][0]['high'])}.")

    # ----- values -----
    def _values(self) -> dict[str, dict[str, Any]]:
        return {v["value"]: v for v in build_values(self.e)["values"]}

    def _value_levers(self, *names: str) -> list[dict[str, Any]]:
        p = self.e.profile
        return self._levers(2, {c["category"] for c in self.d["cuts"] if p.classify_value(c["category"], c["pillar"]) in names})

    def _skill(self) -> dict[str, Any] | None:
        q = build_money_eq(self.e)
        return min(q["skills"], key=lambda s: s["score"]) if q.get("available") else None

    def _skill_fix(self, *more: str) -> Solution | None:
        w = self._skill()
        if not w:
            return None
        if w["score"] >= 75:
            return good(f"Even your weakest skill, {w['axis'].lower()}, scores {w['score']}.", w["step"])
        steps, gain = self._people_steps() if w["axis"] == "Healthy boundaries" else ([], 0.0)
        return self.bad(f"{w['axis']} scores only {w['score']} of 100. {w['evidence']}", *(steps[-2:] or [w["step"]]), *more, gain=gain, result="" if gain else "This score rises first, and the average with it.")

    def s_eq_kpis(self) -> Solution | None:
        return self._skill_fix()

    def s_chart_eq_radar(self) -> Solution | None:
        return self._skill_fix(f"Set the limit now: {self.fm(self.d['income_now'] * self.e.profile.rule('lend_limit_pct') / 100)} a year for loans to others. When it is used up, the answer is no.")

    def s_table_eq_skills(self) -> Solution | None:
        q = build_money_eq(self.e)
        if not q.get("available"):
            return None
        weak = [s for s in sorted(q["skills"], key=lambda s: s["score"]) if s["score"] < 75][:2]
        return self.bad(f"{join([s['axis'] for s in weak])} {'is' if len(weak) == 1 else 'are'} below 75 points.", *[f"{s['axis']}: {s['step']}" for s in weak], "Practise the first for one month before you add the next.", result="Each point here is a habit, and habits decide what stays at the end of a month.") if weak else good("All skills are above 75 points.")

    def s_purpose_text(self) -> Solution | None:
        p = build_purpose(self.e)
        if not p.get("available"):
            return None
        if not p["alignment"]:
            return self.bad("The app cannot say whether your money serves your values, because you have not chosen them.", "Choose your three values in Settings, under You and Your Family. It takes one minute.", "Then compare the list with your three largest cuts, and protect what matters most to you.", result="Cuts then hit what you do not mind losing.")
        gap = p["alignment"]["gap_value"]
        return self.bad(f"{gap} matters to you, but your money hardly shows it.", f"Give it {self.fm(self.d['income_now'] * 0.01)} a month, 1% of your income, or one hour a week.", *self._limits(self._value_levers(*JOY)[:1]), result="Your money moves towards what you call important.")

    def s_eq_verdicts(self) -> Solution | None:
        p = build_purpose(self.e)
        if not p.get("available"):
            return None
        over = max(0.0, -self.d["flow_now"])
        if over < 1:
            return good("You live your values within your income.", self._save_step())
        return self.bad(f"You live your values on borrowed money: {self.fm(over)} a month is missing.", "Keep what carries you, and make it smaller but regular.", *self._limits(self._value_levers(*JOY)), p["practice"], gain=self._sum(self._value_levers(*JOY)))

    def s_chart_eq_family(self) -> Solution | None:
        v = self._values().get("Family & People")
        if not v:
            return None
        rows, gain = self._family_group()
        if v["share_12m"] <= v["share_all"]:
            return good(f"Family takes {v['share_12m']:.0f}% of your free money, less than your own average of {v['share_all']:.0f}%.", "Ask one person what help mattered most, and keep exactly that.")
        return self.bad(f"Family takes {v['share_12m']:.0f}% of your free money, more than your average of {v['share_all']:.0f}%.", *self._limits(rows[:2]), "Offer time where you gave money until now: a visit, a drive to the doctor, a call.", gain=gain)

    def s_chart_eq_social(self) -> Solution | None:
        v = self._values()
        give = sum(v[k]["amount_12m"] for k in ("Generosity & Dharma", "Faith & Devotion") if k in v)
        rows = self._value_levers("Generosity & Dharma", "Faith & Devotion")
        share = give / (self.d["income_now"] * 12) * 100
        if give < 1:
            return good("No giving is recorded in the last 12 months.", "If it matters to you, begin with a fixed small amount once the month balances.")
        if not rows or self.d["flow_now"] >= 0:
            return good(f"Faith and giving take {share:.0f}% of your income.", f"Keep them at this share, about {self.fm(give / 12)} a month.")
        now = sum(c["now"] for c in self.d["cuts"] if c["group"] == "Faith and giving")
        cut = sum(c["cut"] for c in self.d["cuts"] if c["group"] == "Faith and giving")
        return self.bad(f"Faith and giving take {share:.0f}% of your income while the month does not balance.", f"Put the whole amount for the month, {self.fm(now - cut)}, into one envelope on salary day. It is {self.fm(now)} now.", f"The largest parts: {self._list(rows)}.", "If this hurts, protect it with 0 in Settings, under Categories. Another category then gives more.", gain=cut or self._sum(rows))

    def s_chart_eq_yearly(self) -> Solution | None:
        v = list(self._values().values())
        if not v:
            return None
        up, down = max(v, key=lambda x: x["shift"]), min(v, key=lambda x: x["shift"])
        rows = self._value_levers(up["value"])
        if up["shift"] < 3:
            return good("Your values get about the same share as always.", self._save_step())
        return self.bad(f"{up['value']} grew by {up['shift']:.0f} points, and {down['value']} paid for it with {-down['shift']:.0f}.", *self._limits(rows), f"Move this money back to {down['value']}." if rows else f"Decide on a share for {up['value']} and write it down.", gain=self._sum(rows))

    def s_chart_values_sky(self) -> Solution | None:
        v = list(self._values().values())
        rare = [x["value"] for x in v if x["months_active"] <= x["months"] / 2]
        if not v:
            return None
        if not rare:
            return good("All your values are alive in most months.", "Leave it like this.")
        return self.bad(f"{join(rare)} hardly appears in your months.", f"Give it {self.fm(self.d['income_now'] * 0.005)} a month, half a percent of your income, or one free hour a week.", "Use a library, a free course, or a walk first. It does not have to cost money.", result="Every value gets light, and the budget hardly notices.")

    def s_chart_value_rhythm(self) -> Solution | None:
        v = list(self._values().values())
        rare = [x["value"] for x in v if x["months_active"] <= x["months"] / 2]
        if not v:
            return None
        if not rare:
            return good("No row has long gaps.", "Keep the rhythm.")
        return self.bad(f"The row {join(rare)} has long gaps.", "Choose one fixed day a month for it and write it into your calendar.", "Start free of charge, and keep it up for three months before you spend anything on it.", result="A small habit fills the row without a cut elsewhere.")

    def s_chart_life_river(self) -> Solution | None:
        c = build_life_chapters(self.e)
        if not c["available"]:
            return None
        now = c["chapters"][-1]
        ends = next((x for x in sorted(self._active(), key=lambda x: x["latest_end"] or "9999") if x["latest_end"]), None)
        if now["lead"] == "Responsibility" and self._active():
            return self.bad(f"This chapter belongs to commitments: they take {now['lead_share']:.0f}% of your spending.", f"The next one can begin when {ends['loan']} ends around {month_label(ends['latest_end'])}. Write down today what its {self.fm(ends['emi'])} a month will be for." if ends else "", *self._loan_steps()[0][:1], "Agree to nothing new that lasts longer than a year.", gain=self._loan_steps()[1], result="" if self._loan_steps()[1] else "The next chapter is one that you choose.")
        return good(f"{now['lead']} leads this chapter with {now['lead_share']:.0f}%.", "Decide whether it should also lead the next one.")

    def s_chart_life_spiral(self) -> Solution | None:
        cap = self.d["living"] - self.d["saved"]
        if self.d["saved"] < 1:
            return good("The outer turns of the spiral fit your income.", self._save_step())
        return self.bad(f"The spiral becomes wider from year to year. Today one month is {self.fm(self.d['living'])} without EMIs and policies.", f"Make the next turn narrower: {self.fm(cap)} a month.", *self._limits(self._levers(2)), gain=self.d["saved"])

    def s_chart_hundred(self) -> Solution | None:
        h = build_hundred(self.e)
        if not h["available"]:
            return None
        if not h["over"]:
            return good(f"{h['left']} of every 100 stay with you.", self._save_step())
        one = self.d["income_now"] / 100
        rows = self._levers(3)
        return self.bad(f"{h['used']} of every 100 are used, so {h['over']} have to be borrowed or taken from savings. One tile is {self.fm(one)} a month.", "Give back " + ", ".join(f"{c['cut'] / one:.1f} tiles from {c['category']}" for c in rows) + ".", f"You need {h['over']} tiles back to reach 100. The limits on the Goal Planner page give {self.d['saved'] / one:.0f} in all." if self.d["saved"] >= 1 else "", "Give the first tile that you win to your reserve.", gain=max(self.d["saved"], self._sum(rows)))

    # ----- investments -----
    def _step(self, d: dict[str, Any] | None, *words: str) -> str:
        """A step of the investment or separation page, found by a word in its title."""
        s = next((s for s in d["steps"] if any(w.lower() in s["title"].lower() for w in words)), None) if d else None
        return f"{s['title']}. {s['do']}" if s else ""

    def _short(self, d: dict[str, Any] | None, *words: str) -> str:
        """Only the first two sentences: the full text stands on the investment page."""
        s = self._step(d, *words)
        return ". ".join(s.split(". ")[:3]).rstrip(".") + "." if s else ""

    def _worst(self) -> dict[str, Any] | None:
        d = self._inv()
        return next((m for m in d["mistakes"] if m["weight"] in ("High", "Check now", "Medium")), None) if d else None

    def _cushion(self, d: dict[str, Any]) -> list[str]:
        short = max(0.0, d["needs"] - d["cash"])
        return [f"Before any new investment, fill one month of needs: {self.fm(short)} is missing."] if short >= 1 else []

    def s_inv_kpis(self) -> Solution | None:
        d = self._inv()
        if not d:
            return None
        if d["waiting"]:
            w = d["waiting"][0]
            return self.bad(f"{self.fm(w['put'])} is paid for {w['name']}, and you have nothing for it yet.", self._step(d, w["name"]), *self._cushion(d), result=f"{self.fm(w['put'])} is safe again, as land in your name or as money.")
        m = self._worst()
        return self.bad(f"{m['title']}. {m['cost']}", m["fix"], *self._cushion(d), result="The most expensive pattern stops.") if m else good("No serious pattern is open.", self._save_step())

    def s_inv_verdict(self) -> Solution | None:
        d = self._inv()
        high = [m for m in d["mistakes"] if m["weight"] == "High"] if d else []
        if not high:
            return None
        return self.bad(f"{len(high)} patterns cost the most. First: {high[0]['title']}." + (f" Then: {high[1]['title'][0].lower() + high[1]['title'][1:]}." if len(high) > 1 else ""), *[m["fix"] for m in high[:3]], result="These three rules would have prevented most of the damage.")

    def s_table_inv_mistakes(self) -> Solution | None:
        d = self._inv()
        m = self._worst()
        if not d or not m:
            return None
        return self.bad(f"The first row costs the most. {m['cost']}", *[self._short(d, s["title"]) for s in d["steps"][:2]], "Copy the last column onto one page and read it before every large payment.", result="The same mistake does not happen twice.")

    def s_inv_steps(self) -> Solution | None:
        d = self._inv()
        week = [s for s in d["steps"] if s["when"] == "This week"] if d else []
        return d and self.bad(f"{len(d['steps'])} steps are open, and {len(week)} of them belong to this week.", *[f"{'First' if i == 0 else 'Then'}: {s['title']}." for i, s in enumerate(week[:3])], "Block two hours this week for the first one.", result="Money that is at risk comes first, and growth comes after it.")

    def s_chart_inv_years(self) -> Solution | None:
        d = self._inv()
        if not d:
            return None
        x = self.d["flow_plan"]
        return self.bad("You invested in jumps and took money out again when a bill came.", *self._cushion(d), f"Then invest the same amount every month: {self.fm(x)} once the cuts are in place." if x >= 1 else "Then begin with a small amount that every month can carry.", "Sell only for a goal that you wrote down before.", result=f"{self.fm(x)} a month is {self.fm(x * 12)} a year, without a jump." if x >= 1 else "Even bars, and no forced sales.")

    def s_chart_inv_returns(self) -> Solution | None:
        d = self._inv()
        known = sorted((h for h in d["holdings"] if h["rate"] is not None and not h["check"]), key=lambda h: -h["rate"]) if d else []
        unknown = sorted((h for h in d["holdings"] if h["rate"] is None and h["inside"] > 0), key=lambda h: -h["inside"]) if d else []
        if len(known) < 2:
            return None
        return self.bad(f"The largest amounts have no known return: {join([h['name'] for h in unknown[:3]])}." if unknown else f"{known[-1]['name']} earned only {known[-1]['rate']:.0f}% a year.", f"Ask for today's value of {unknown[0]['name']} and enter it in Settings, under Investments." if unknown else "", f"Send new money to what worked, such as {known[0]['name']} with {known[0]['rate']:.0f}%, and not to {known[-1]['name']} with {known[-1]['rate']:.0f}%.", "Past returns are no promise, so spread it over time.",
                        result=f"On {self.fm(self.e.profile.scaled(100000))} the difference is {self.fm(self.e.profile.scaled(100000) * (known[0]['rate'] - known[-1]['rate']) / 100)} a year.")

    def s_chart_inv_mix(self) -> Solution | None:
        d = self._inv()
        top = d["inside"][0] if d and d["inside"] else None
        if not top:
            return None
        share = top["amount"] / d["total_inside"] * 100
        if share <= d["spread"]:
            return good(f"No kind holds more than {share:.0f}% of your money.", f"Keep every kind below {d['spread']:g}%.")
        more = top["amount"] / (d["spread"] / 100) - d["total_inside"]
        if self.d["flow_plan"] >= 1 and more > 120 * self.d["flow_plan"]:
            return self.bad(f"{share:.0f}% of what you own is in {top['kind'].lower()}. You cannot sell a part of it when you need cash.", f"Buy no more {top['kind'].lower()}. New savings alone would need more than ten years to balance it.", "Build one month of needs in the bank first, then broad funds.", self._step(d, "land on one page"), result="You decide which of them to keep, with its price and its loan side by side.")
        return self.bad(f"{share:.0f}% of your money is in {top['kind'].lower()}. You cannot sell a part of it when you need cash.", f"Buy no more {top['kind'].lower()}. About {self.fm(more)} in other kinds brings it to {d['spread']:g}%.", f"Do it in this order: one month of needs in the bank, then broad funds with {self.fm(max(0.0, self.d['flow_plan']))} a month." if self.d["flow_plan"] >= 1 else "Begin with cash in the bank, and then add broad funds.", self._step(d, "land on one page"), result=self._months_to(more) if self.d["flow_plan"] >= 1 else "Money becomes available when you need it.")

    def s_chart_inv_pulse(self) -> Solution | None:
        d = self._inv()
        if not d or not d["pulse"]:
            return None
        s = d["sip"]
        if s["regular"] >= s["window"] * 0.8:
            return good(f"You bought in {s['regular']} of the last {s['window']} months.", "Raise the amount with every EMI that ends.")
        small = self.e.profile.scaled(2000)
        return self.bad(f"You bought in only {s['regular']} of the last {s['window']} months.", *self._cushion(d), f"Then start with {self.fm(small)} on the day after your salary, automatically, in one broad fund.", f"Raise it to {self.fm(self.d['flow_plan'])} step by step while the cuts take hold." if self.d["flow_plan"] > small else "", result=f"{self.fm(small)} a month is about {self.fm(self._future(small))} by {month_label(self.d['end'])}, and the habit is back.")

    def s_chart_inv_sales(self) -> Solution | None:
        d = self._inv()
        s = max(d["sales"], key=lambda s: s["sold"], default=None) if d else None
        if not s:
            return good("No large sale is recorded.", "Keep it that way.")
        return self.bad(f"Funds worth {self.fm(s['sold'])} were sold in {s['quarter']}, and most of the money went to others.", *self._cushion(d), "Write one rule on paper: I sell only for a goal that I wrote down before, or for a hospital.", "Before you help or buy, ask which account pays for it. If the answer is a fund, wait 30 days.", result=f"Left alone for ten years at 10%, that money would be {self.fm(s['sold'] * 1.1 ** 10)}.")

    def s_chart_inv_people(self) -> Solution | None:
        return self.s_lux_verdict()

    def s_table_inv_people(self) -> Solution | None:
        d = self._inv()
        if not d or not d["people"]:
            return None
        owe = [p for p in d["people"] if p["balance"] < -self.e.profile.scaled(10000)]
        steps, gain = self._people_steps()
        return self.bad(f"By your records you owe {join([p['person'] + ' ' + self.fm(-p['balance']) for p in owe[:3]])}." if owe else "Balances with people exist only in your records, and they may remember them differently.", "Sit down once with each person, compare the figure, and write it down with a date." if owe else "Send each person the open balance once a year.", *steps[:2], gain=gain, result="" if gain else "Every balance is clear for both sides.")

    def s_chart_inv_habits(self) -> Solution | None:
        d = self._inv()
        if not d:
            return None
        low = min(d["habits"], key=lambda h: h["score"])
        if low["score"] >= 60:
            return good("All habits are above 60 points.", self._save_step())
        fix = {
            "Cushion first": self._cushion(d) + ["Send every repayment and bonus there first."], "Regular buying": ["Set up one automatic purchase a month, small enough for every month."], "Staying invested": ["Do not sell for daily costs. Use the cushion for them."],
            "Spread": ["Put new money into a kind that you hardly own yet."], "Free of loans": self._loan_steps()[0][:2],
        }.get(low["name"], ["Enter today's values, so that weak investments become visible."])
        return self.bad(f"{low['name']} has only {low['score']} of 100 points. {low['evidence']}", *fix, *self._limits(self._levers(1)), result=self._months_to(max(1.0, d["needs"] - d["cash"])) if low["name"] == "Cushion first" else "The weakest habit rises first, and the others follow.")

    def s_chart_inv_lenders(self) -> Solution | None:
        d = self._inv()
        last = d["shares"][-1] if d and d["shares"] else None
        if not last:
            return None
        if last["invested"] >= last["emis"]:
            return good("Your own future receives more than your lenders.", self._save_step())
        ends = sorted((x for x in self._active() if x["latest_end"] and x["latest_end"] <= self.d["end"]), key=lambda x: x["latest_end"])
        return self.bad(f"Lenders receive {last['emis']:.0f}% of your income and your own future {last['invested']:.0f}%.", *[f"From {month_label(add_months(x['latest_end'], 1))}: move {self.fm(x['emi'])} a month from {x['loan']} to investments." for x in ends[:2]], self._loan_steps()[0][0], result=f"By {month_label(ends[:2][-1]['latest_end'])}, {self.fm(sum(x['emi'] for x in ends[:2]))} a month changes sides, from your lenders to you." if ends else "Every amount of interest that you save is yours.")

    def s_table_inv_holdings(self) -> Solution | None:
        d = self._inv()
        unknown = [h for h in d["holdings"] if h["status"] == "Still inside" and h["inside"] > 0] if d else []
        if not d or not unknown:
            return d and good("The value of every investment is known.", "Update the values once a year.")
        return self.bad(f"{len(unknown)} investments have no value from today, so you do not know what you own.", *[f"{h['name']}: " + {"Land": "ask two local agents for a price, and enter the full amount.", "Life insurance": "ask the insurer for the surrender and the maturity value.", "Bank deposits": "call the bank and ask for the balance and the end date.", "Family business": "ask what is left of it, and agree whether it is a loan or a gift."}.get(h["kind"], "look up today's value.") for h in unknown[:3]], "Enter each value in Settings, under Investments.", result=f"{self.fm(sum(h['inside'] for h in unknown))} of paid money gets a true value.")

    def s_chart_inv_path(self) -> Solution | None:
        d = self._inv()
        p = d["path"] if d else None
        if not p or not p["ends"]:
            return None
        return self.bad(f"With today's habit you have {self.fm(p['now'][-1])} in {p['years'][-1]}.", *[f"{x['loan']}: after {month_label(x['end'])}, invest its {self.fm(x['emi'])} every month." for x in p["ends"][:2]], "Write these dates into your calendar today.", result=f"Finished EMIs alone lead to about {self.fm(p['plan'][-1])} in {p['years'][-1]}, at 10% a year.")

    # ----- since the separation -----
    def _area(self, d: dict[str, Any], key: str) -> dict[str, Any]:
        return next((a for a in d["areas"] if a["key"] == key), {"before": 0.0, "after": 0.0, "now": 0.0})

    def _sep_fix(self, problem: str, *first: str, n: int = 2) -> Solution:
        rows = self._levers(n)
        return self.bad(problem, *first, *self._limits(rows), gain=self._sum(rows))

    def s_sep_kpis(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        more = d["living"]["now"] - d["living"]["before"] * (1 + d["price_pct"] / 100)
        if more <= 0:
            return good("Your living cost rose no more than prices did.", self._save_step())
        return self._sep_fix(f"Daily life costs {self.fm(more)} a month more than before, beyond what prices explain.", "Leave health, treatment, and the case out of any cut.", n=3)

    def s_sep_letter(self) -> Solution | None:
        d = self._sep()
        return d and self.bad("A lot changed at once, and you carried it alone.", *[f"{s['title']}. {s['do']}" for s in d["steps"][:2]], "Tell one person you trust how you are, this week.", result="Your health and your money stop pulling on each other.")

    def s_chart_sep_shift(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        legal, rows = d["legal"]["pace"], [a for a in d["areas"] if a["beyond_prices"] > 0 and a["key"] not in ("Loan EMIs", "Divorce costs", "Care for your mind", "Your own health", "Family's health")]
        top = max(rows, key=lambda a: a["beyond_prices"], default=None)
        return self._sep_fix(f"{top['name']} costs {self.fm(top['beyond_prices'])} a month more than prices explain." if top else "The case and the EMIs explain the change.", f"Give the case its own account with {self.fm(legal)} a month, so that it no longer hides in daily costs." if legal > 0 else "", "Leave everything for your health and your family's health as it is.")

    def s_chart_sep_line(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        rows = [r for r in d["line"] if r["ym"] > d["month"]]
        top = max(rows, key=lambda r: r["living"])
        peak = top["living"] - d["living"]["now"]
        return self._sep_fix(f"The line stays higher than before, and single months such as {month_label(top['ym'])} go {self.fm(max(0, peak))} above it.", f"Keep {self.fm(max(0, peak) / 6)} a month for half a year as a cushion for such months.")

    def s_chart_sep_health(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        total = sum(self._area(d, k)["now"] for k in ("Family's health", "Your own health", "Care for your mind"))
        if total < 1:
            return good("No regular health cost is recorded.", "Book one full health check a year.")
        return self.bad(f"Health costs {self.fm(total)} a month now, and the bills come irregularly.", self._step(d, "family medical"), self._step(d, "Look after the person"), self._step(d, "treatment easier"), "Never save on any of this.", result="Bills are paid from a fund and not from a card, and nobody has to wait for treatment.")

    def s_chart_sep_legal(self) -> Solution | None:
        d = self._sep()
        if not d or not d["legal"]["total"]:
            return None
        x = d["legal"]
        if x["pace"] <= 0:
            return good("Nothing was paid for the case in the last six months.", "Keep all receipts in one folder.")
        return self.bad(f"The case takes {self.fm(x['pace'])} a month without a known end.", self._step(d, "remaining cost"), self._step(d, "own money"), "Collect your questions and ask them in one meeting; each visit costs.", result=f"One year less of the case keeps {self.fm(x['next_year'])}.")

    def s_chart_sep_wheel(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        gold = self._area(d, "Gold & ornaments")
        if gold["now"] > self.e.profile.scaled(3000) and gold["now"] > gold["before"]:
            return self._sep_fix(f"Gold and ornaments take {self.fm(gold['now'])} a month and took {self.fm(gold['before'])} before.", "Buy none for the next six months, unless it is promised already.")
        return self._sep_fix("The shape of your spending changed without a decision.", "Choose one petal that may grow, and one that shrinks for it.")

    def s_table_sep_cats(self) -> Solution | None:
        d = self._sep()
        ups = [c for c in d["ups"] if self.loud(c["name"].split(" (")[0])] if d else []
        rows = [r for c in ups if (r := self._row(c["name"].split(" (")[0])) and r["cut"] >= 1]
        rows = list({r["category"]: r for r in rows}.values())[:3]
        return self.bad(f"{join([r['category'] for r in rows])} cost more than before and can be changed.", *[f"{self._limit(r)} {r['how']}".strip() for r in rows[:2]], *self._limits(rows[2:]), "Rows marked as one payment need nothing; they are over.", gain=self._sum(rows)) if rows else d and good("What rose is protected or was a single payment.", self._save_step())

    def s_chart_sep_recovery(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        count: Counter[str] = Counter({r["theme"]: sum(c["count"] for c in r["cells"][-4:]) for r in d["recovery"] if r["theme"] != "Care for your mind"})
        ideas = {
            "Moving your body": "Walk 30 minutes on three days a week. Get off the bus or metro one stop early.", "Other trips": "Plan one free day out next month, near home, with a friend.", "Faith": "Visit the temple nearest to you once a week, on foot.",
            "Outings with family": "Eat together once a week, at home.", "Learning": "Take one free online course or a library book for next month.",
        }
        weak = sorted(count, key=lambda k: count[k])[:2]
        return self.bad(f"{join(weak)} {'is' if len(weak) == 1 else 'are'} almost missing in your last four quarters.", *[ideas.get(k, f"Plan one hour a week for it: {k.lower()}.") for k in weak], "Your doctor can tell you what fits your treatment." if d["mind"]["days"] else "", result="More strength for the same money. Movement and company help sleep and mood.")

    def s_chart_sep_rides(self) -> Solution | None:
        d = self._sep()
        r = d["rides"] if d else None
        if not r or not r["available"]:
            return None
        if r["recent"]["cab_n"] <= r["before"]["cab_n"] * 1.3 or r["swap_saves"] <= 0:
            return good("You do not take many more cabs than before.", "Keep choosing the ride that fits the day.")
        return self.bad(f"Cabs and autos cost {self.fm(r['recent']['cab_spend'])} a month now and {self.fm(r['before']['cab_spend'])} before.", f"Take the bus or metro for {r['swap']} rides a month, about {max(1, round(r['swap'] / 4.35))} a week. A ride then costs {self.fm(r['public_fare'])} and not {self.fm(r['cab_fare'])}.", "Buy a monthly pass if you use the same route to work.", "Keep the cab for late hours, the hospital, and hard days.", gain=r["swap_saves"])

    def s_chart_sep_money(self) -> Solution | None:
        d = self._sep()
        if not d:
            return None
        b, n = d["periods"][0], d["periods"][-1]
        name, diff = max((("EMIs", n["emis"] - b["emis"]), ("The case", n["divorce"] - b["divorce"]), ("Living cost", n["living"] - b["living"])), key=lambda x: x[1])
        if name == "EMIs":
            steps, gain = self._loan_steps()
            return self.bad(f"EMIs take {self.fm(diff)} a month more than before. No other change is larger.", *steps, gain=gain)
        return self._sep_fix(f"{name} takes {self.fm(diff)} a month more than before.", self._step(d, "own money") if name == "The case" else "", n=3)

    def s_sep_steps(self) -> Solution | None:
        d = self._sep()
        return d and self.bad(f"{len(d['steps'])} steps are a lot in a hard time.", f"This week only this: {d['steps'][0]['title'].lower()}.", f"Next week: {d['steps'][1]['title'].lower()}." if len(d["steps"]) > 1 else "", "A week without a step is fine. Go on in the next one.", result="Small steps, and none of them alone in one evening.")
