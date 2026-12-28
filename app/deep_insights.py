"""Deep live-recalculated analytics modules:
1. Loan Utilization & ML Analytics
2. Per-Category Pros & Cons (Expense & Income)
3. Emotional Quotient (EQ), Social Service, Religious & Family Care Report
4. Personalized Self-Improvement Coach
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.profile import DEFAULT_CATEGORY_TAGS
from app.analytics import BudgetEngine, Transaction
from app.ml_engine import _kmeans_pp, build_behavioral_intelligence, build_credit_card_health
from app.purpose import build_money_eq


def build_loan_analytics(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Analyze Bank/EMI Loans ('Loan') and Personal Lending ('Loan To'/'Loan From') + utilization."""
    scoped = engine._filter_txns(
        year=year, month=month, account=account, exclude_transfers=True, exclude_loans=False
    )
    all_tx = engine._filter_txns(account=account, exclude_transfers=True, exclude_loans=False)

    emi_by_desc: Counter[str] = Counter()
    emi_by_payee: Counter[str] = Counter()
    emi_total = emi_inflow = total_income = personal_lent = personal_returned = 0.0

    is_financing = {c: engine.profile.is_financing(c) for c in {t.category for t in all_tx}}
    for t in scoped:
        if is_financing[t.category]:
            if t.amount < 0:
                v = abs(t.amount)
                emi_total += v
                emi_by_desc[t.description] += v
                emi_by_payee[t.payee] += v
            else:
                emi_inflow += t.amount
        elif t.kind == "loan":
            if t.left_out: continue
            if t.amount < 0: personal_lent += abs(t.amount)
            else: personal_returned += t.amount
        else:
            total_income += t.earned

    yr_emi: dict[int, float] = defaultdict(float)
    yr_inc: dict[int, float] = defaultdict(float)
    yr_lent: dict[int, float] = defaultdict(float)
    yr_ret: dict[int, float] = defaultdict(float)
    loan_months: set[str] = set()

    for t in all_tx:
        if is_financing[t.category]:
            if t.amount < 0: yr_emi[t.year] += abs(t.amount)
            loan_months.add(t.ym)
        elif t.kind == "loan":
            if t.left_out: continue
            if t.amount < 0: yr_lent[t.year] += abs(t.amount)
            else: yr_ret[t.year] += t.amount
        else:
            yr_inc[t.year] += t.earned

    yearly_trend = [
        {
            "year": yr,
            "emi_paid": round(yr_emi[yr], 2),
            "income": round(yr_inc[yr], 2),
            "dti_pct": round(min(150.0, (yr_emi[yr] / yr_inc[yr] * 100.0) if yr_inc[yr] > 0 else 0.0), 1),
            "personal_lent": round(yr_lent[yr], 2),
            "personal_returned": round(yr_ret[yr], 2),
        }
        for yr in engine.years
    ]

    util_cats: Counter[str] = Counter()
    # Names of people that the user added to the family tag.
    own_words = [k.lower() for k in engine.profile.category_tags["family"] if k not in DEFAULT_CATEGORY_TAGS["family"] and "business" not in k.lower()]
    major_purpose_kw = (
        ("Property / Investments", ("investment", "site", "property", "chit")),
        ("Family & Marriage", ("marriage", "family", "home needs", *own_words)),
        ("Family Business", ("business",)),
        ("Medical & Legal", ("medical", "divorce")),
        ("Household & Living", ("household", "transportation", "vehicle")),
    )
    for t in all_tx:
        if t.ym in loan_months and t.amount < 0 and t.kind != "loan" and not is_financing[t.category]:
            cl = f"{t.category} {t.description}".lower()
            matched = False
            for label, kws in major_purpose_kw:
                if any(k in cl for k in kws):
                    util_cats[label] += abs(t.amount)
                    matched = True
                    break
            if not matched:
                util_cats["Other Lifestyle / Misc"] += abs(t.amount)

    util_total = sum(util_cats.values()) or 1.0
    utilization = [
        {"purpose": k, "amount": round(v, 2), "pct": round(v / util_total * 100.0, 1)}
        for k, v in util_cats.most_common()
    ]

    behav = build_behavioral_intelligence(engine, account=account)
    uniq_b, seen_p = [], set()
    for b in behav["debt_loyalty"]["most_loyal"] + behav["debt_loyalty"]["highest_pending"]:
        if b["person"] not in seen_p:
            seen_p.add(b["person"])
            uniq_b.append(b)

    borrower_clusters = []
    if len(uniq_b) >= 3:
        pts = [[math.log1p(b["lent"]), b["return_rate"], math.log1p(b["net_pending"])] for b in uniq_b]
        lbls, cents = _kmeans_pp(pts, k=min(3, len(pts)), seed=11)
        order = sorted(range(len(cents)), key=lambda i: cents[i][1], reverse=True)
        c_names = ["Tier 1: Reliable Repayer", "Tier 2: Moderate / Slow", "Tier 3: Stalled / High Risk"]
        c_cols = ["#10b981", "#f59e0b", "#f43f5e"]
        rmap = {orig: rk for rk, orig in enumerate(order)}
        for b, lb in zip(uniq_b, lbls):
            rk = rmap[lb]
            borrower_clusters.append({**b, "cluster": c_names[rk], "color": c_cols[rk]})

    return {
        "kpis": {
            "emi_paid": round(emi_total, 2),
            "emi_inflow": round(emi_inflow, 2),
            "dti_pct": round((emi_total / total_income * 100.0) if total_income > 0 else 0.0, 1),
            "personal_lent": round(personal_lent, 2),
            "personal_returned": round(personal_returned, 2),
            "net_personal_gap": round(personal_lent - personal_returned, 2),
        },
        "emi_breakdown": [{"description": d, "amount": round(v, 2)} for d, v in emi_by_desc.most_common(12)],
        "emi_payees": [{"payee": p, "amount": round(v, 2)} for p, v in emi_by_payee.most_common(10)],
        "yearly_trend": yearly_trend,
        "utilization": utilization,
        "borrower_clusters": borrower_clusters,
    }
def build_category_pros_cons(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
    exclude_transfers: bool = True,
    exclude_loans: bool = True,
) -> dict[str, Any]:
    """ML pros & cons analysis for every Expense and Income category."""
    scoped = engine._filter_txns(
        year=year, month=month, account=account,
        exclude_transfers=exclude_transfers, exclude_loans=exclude_loans,
    )
    all_tx = engine._filter_txns(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    all_yms = sorted({t.ym for t in all_tx})
    comp = engine.complete_months(all_yms)
    r12_set, p12_set = set(comp[-12:]), set(comp[-24:-12])

    profile = engine.profile
    yoy_floor = profile.scaled(500)

    def analyze_flow(is_expense: bool) -> list[dict[str, Any]]:
        cat_tot: Counter[str] = Counter()
        cat_cnt: Counter[str] = Counter()
        cat_ym: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        cat_r12: Counter[str] = Counter()
        cat_p12: Counter[str] = Counter()

        for t in scoped:
            v = t.spend if is_expense else t.earned
            if v == 0:
                continue
            cat_tot[t.category] += v
            cat_cnt[t.category] += 1

        for t in all_tx:
            v = t.spend if is_expense else t.earned
            if v == 0:
                continue
            cat_ym[t.category][t.ym] += v
            if t.ym in r12_set: cat_r12[t.category] += v
            elif t.ym in p12_set: cat_p12[t.category] += v

        cat_tot = +cat_tot
        grand = sum(cat_tot.values()) or 1.0
        rows = []
        for cat, tot in cat_tot.most_common(45):
            mvals = list(cat_ym[cat].values())
            avg_m = sum(mvals) / max(len(mvals), 1)
            std_m = statistics.pstdev(mvals) if len(mvals) > 1 else 0.0
            cv = (std_m / avg_m * 100.0) if avg_m > 0 else 0.0
            r12_v, p12_v = cat_r12[cat], cat_p12[cat]
            yoy = ((r12_v - p12_v) / p12_v * 100.0) if p12_v > yoy_floor else 0.0
            share = tot / grand * 100.0
            is_wealth = profile.classify_pillar(cat) == "Savings"
            is_leak = profile.has_tag(cat, "leak")

            pros, cons = [], []
            if is_expense:
                if is_wealth: pros.append("Builds long-term wealth / protection")
                if yoy <= -10 and p12_v > yoy_floor: pros.append(f"Reduced {abs(yoy):.0f}% YoY — good control")
                if cv < 45 and len(mvals) >= 4: pros.append(f"Predictable budget (low CV {cv:.0f}%)")
                if share < 3: pros.append("Contained share of total spend")

                if is_leak: cons.append("Unrecoverable fee/loss — aim for zero")
                if yoy >= 20 and p12_v > yoy_floor: cons.append(f"Lifestyle creep: +{yoy:.0f}% YoY")
                if cv >= 90 and len(mvals) >= 4: cons.append(f"Erratic spikes (CV {cv:.0f}%)")
                if share >= 15 and not is_wealth: cons.append(f"Heavy concentration ({share:.1f}%)")
                if not pros: pros.append("Tracked recurring / necessary category")
                if not cons: cons.append("No major red flags detected")
                grade = "A" if (is_wealth or (yoy <= 5 and cv < 60)) else ("C" if (is_leak or yoy >= 30) else "B")
            else:
                if yoy >= 10 and p12_v > yoy_floor: pros.append(f"Growing income (+{yoy:.0f}% YoY)")
                if cv < 40 and len(mvals) >= 4: pros.append(f"Steady cashflow (CV {cv:.0f}%)")
                if share >= 25: pros.append(f"Core income anchor ({share:.1f}%)")
                if yoy <= -15 and p12_v > yoy_floor: cons.append(f"Declining stream ({yoy:.0f}% YoY)")
                if cv >= 85 and len(mvals) >= 4: cons.append(f"Irregular / lumpy inflow (CV {cv:.0f}%)")
                if share >= 80: cons.append("High single-source dependency — diversify")
                if not pros: pros.append("Supplementary income inflow")
                if not cons: cons.append("Healthy & stable income stream")
                grade = "A" if (yoy >= 0 and cv < 50) else ("C" if yoy < -20 else "B")

            rows.append({
                "category": cat, "total": round(tot, 2), "share_pct": round(share, 1),
                "tx_count": cat_cnt[cat], "avg_monthly": round(avg_m, 2),
                "cv": round(cv, 1), "yoy_pct": round(max(-100.0, min(300.0, yoy)), 1),
                "grade": grade, "pro": " · ".join(pros[:2]), "con": " · ".join(cons[:2]),
            })
        return rows

    return {"expenses": analyze_flow(True), "incomes": analyze_flow(False)}
def build_eq_report(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Emotional Quotient (EQ), Social Service, Religious/Spiritual, Family Care & Salary Worth."""
    profile = engine.profile
    fm = profile.format_money

    def value_group(cat: str, pillar: str) -> str:
        if profile.has_tag(cat, "religious"): return "religious"
        if profile.has_tag(cat, "social"): return "social"
        if pillar == "Savings": return "wealth"
        if profile.has_tag(cat, "family"): return "family"
        return "self"

    txns = engine._filter_txns(
        year=year, month=month, account=account, exclude_transfers=True, exclude_loans=True
    )
    all_tx = engine._filter_txns(account=account, exclude_transfers=True, exclude_loans=True)

    groups = {t.category: value_group(t.category, t.pillar) for t in all_tx}

    def group_of(t: Transaction) -> str:
        return {"Faith & Devotion": "religious", "Health": "self"}.get(t.meaning) or groups[t.category]

    total_income = sum(t.earned for t in txns)
    total_expense = sum(t.spend for t in txns)
    totals: Counter[str] = Counter()
    family_breakdown: Counter[str] = Counter()
    social_rel_breakdown: Counter[str] = Counter()

    for t in txns:
        grp = group_of(t)
        totals[grp] += t.spend
        if grp == "family":
            family_breakdown[t.category] += t.spend
        elif grp in ("religious", "social"):
            social_rel_breakdown[t.category] += t.spend
    family_breakdown, social_rel_breakdown = +family_breakdown, +social_rel_breakdown
    social_tot, religious_tot, family_tot, wealth_tot, self_tot = (
        max(0.0, totals[g]) for g in ("social", "religious", "family", "wealth", "self")
    )

    denom_inc = total_income if total_income > 0 else (total_expense or 1.0)
    fam_pct = round(family_tot / denom_inc * 100.0, 1)
    soc_pct = round(social_tot / denom_inc * 100.0, 1)
    rel_pct = round(religious_tot / denom_inc * 100.0, 1)
    wlth_pct = round(wealth_tot / denom_inc * 100.0, 1)
    self_pct = round(self_tot / denom_inc * 100.0, 1)

    # Yearly EQ values trend across all years
    yr_eq: dict[int, dict[str, float]] = defaultdict(lambda: {"family": 0.0, "social": 0.0, "religious": 0.0, "wealth": 0.0})
    for t in all_tx:
        if group_of(t) != "self":
            yr_eq[t.year][group_of(t)] += t.spend

    yearly_values = [
        {"year": yr, **{k: round(max(0.0, yr_eq[yr][k]), 2) for k in ("family", "social", "religious", "wealth")}}
        for yr in engine.years
    ]

    eq = build_money_eq(engine)
    eq_pillars = [{"axis": k["axis"], "score": k["score"], "evidence": k["evidence"], "formula": k["formula"], "step": k["step"]} for k in eq["skills"]]
    eq_score = eq["score"]

    worth_verdict = (
        f"Out of {fm(total_income)} earned, {fm(family_tot)} ({fam_pct}%) went to family and home, {fm(wealth_tot)} ({wlth_pct}%) to savings and protection, "
        f"and {fm(social_tot + religious_tot)} ({soc_pct + rel_pct:.1f}%) to giving and faith."
        if total_income > 0 else "No income is recorded in this period, so there is nothing to compare spending with yet."
    )
    people_verdict = (
        f"{len(family_breakdown)} family categories received support, led by {', '.join(c for c, _ in family_breakdown.most_common(3))}. "
        "The number that matters most is one this ledger cannot show: how supported they felt."
        if family_breakdown else "No family spending is recorded in this period."
    )

    return {
        "eq_score": eq_score,
        "kpis": {
            "total_income": round(total_income, 2),
            "family_care": round(family_tot, 2), "family_pct": fam_pct,
            "social_service": round(social_tot, 2), "social_pct": soc_pct,
            "religious_spend": round(religious_tot, 2), "religious_pct": rel_pct,
            "wealth_built": round(wealth_tot, 2), "wealth_pct": wlth_pct,
            "self_lifestyle": round(self_tot, 2), "self_pct": self_pct,
        },
        "worth_verdict": worth_verdict,
        "people_verdict": people_verdict,
        "eq_pillars": eq_pillars,
        "eq_strongest": eq.get("strongest"), "eq_growth": eq.get("growth"),
        "family_breakdown": [{"category": c, "amount": round(v, 2)} for c, v in family_breakdown.most_common(12)],
        "social_religious_breakdown": [{"category": c, "amount": round(v, 2)} for c, v in social_rel_breakdown.most_common(10)],
        "yearly_values": yearly_values,
    }
def build_self_improvement_plan(engine: BudgetEngine) -> dict[str, Any]:
    """Generate personalized, quantified self-improvement roadmap & Current vs. Improved Net Worth curve."""
    cc = build_credit_card_health(engine)
    behav = build_behavioral_intelligence(engine)
    ov = engine.get_overview_and_cashflow(exclude_transfers=True, exclude_loans=True)
    cf = ov["cashflow"]
    fm = engine.profile.format_money
    scaled = engine.profile.scaled
    complete = set(engine.complete_months([c["ym"] for c in cf]))
    r12 = [c for c in cf if c["ym"] in complete][-12:]
    avg_inc = sum(c["income"] for c in r12) / max(len(r12), 1)
    avg_exp = sum(c["expense"] for c in r12) / max(len(r12), 1)
    cur_nw = ov["kpis"]["net_worth"]

    cc_s = cc["summary"]
    dl = behav["debt_loyalty"]
    lux = behav["luxury_audit"]
    leaks = {lk["id"]: lk["amount"] for lk in behav["money_leaks"]}
    fee_loss = leaks["fees_losses"]
    micro_leak = leaks["micro_spend"]
    pending_loans = dl["total_pending_top"]

    actions = [
        {
            "id": "stop_cc_loans",
            "horizon": "Immediate (0–30 Days)",
            "pillar": "Credit Protection",
            "title": "Stop Putting Others' Loans on Credit Cards",
            "current": f"{fm(cc_s['r12_cc_loan_to'])}/yr charged as Loan To on CCs",
            "target": "No lending on credit cards",
            "effort": 2,
            "annual_impact": round(min(scaled(120000), cc_s["latest_cc_loan_to"] + scaled(25000)) if cc_s["r12_cc_loan_to"] or cc_s["latest_cc_loan_to"] else 0.0, 2),
            "why": "Keeps credit utilization below 30% and prevents credit-score damage when others delay repayment.",
        },
        {
            "id": "eliminate_losses",
            "horizon": "Immediate (0–30 Days)",
            "pillar": "Zero-Waste Cashflow",
            "title": "Eliminate Payment Losses & CC Transaction Fees",
            "current": f"{fm(fee_loss)}/yr lost to fees & payment losses (net of refunds)",
            "target": "Zero — switch bills to a fee-free auto-debit",
            "effort": 2,
            "annual_impact": round(fee_loss * 0.90, 2),
            "why": "Pure unrecoverable cash drain with zero lifestyle sacrifice when eliminated.",
        },
        {
            "id": "micro_cap",
            "horizon": "30–60 Days",
            "pillar": "Daily Habit",
            "title": f"Cap Micro-Spends (≤ {fm(scaled(500))}) With a Weekly Budget",
            "current": f"{fm(micro_leak)}/yr ({fm(micro_leak/12)}/mo) in small txns",
            "target": "Trim 25% via fixed weekly allowance",
            "effort": 4,
            "annual_impact": round(micro_leak * 0.25, 2),
            "why": f"Small daily snacks, rides, and impulse spends quietly drain {fm(micro_leak)} a year.",
        },
        {
            "id": "recover_loans",
            "horizon": "30–90 Days",
            "pillar": "Asset Recovery",
            "title": "Structured Recovery Plan for Pending Personal Loans",
            "current": f"{fm(pending_loans)} stuck across pending borrowers",
            "target": "Recover 25% over next 12 months via monthly installments",
            "effort": 7,
            "annual_impact": round(pending_loans * 0.25, 2),
            "why": "Even recovering 25% of stuck loans immediately rebuilds your emergency cash reserve.",
        },
        {
            "id": "emergency_fund",
            "horizon": "90 Days",
            "pillar": "Safety Net",
            "title": f"Build Dedicated {fm(scaled(150000))} Liquid Emergency Buffer",
            "current": f"Liquid cash {fm(cc_s['liquid_assets'])} vs CC debt {fm(cc_s['total_cc_debt'])}",
            "target": f"Auto-transfer {fm(scaled(15000))}/mo on Day 1 (payday) to separate savings",
            "effort": 5,
            "annual_impact": round(scaled(180000), 2),
            "why": "Pay-yourself-first automation on Day 1 eliminates end-of-month cash crunches.",
        },
        {
            "id": "trim_discretionary",
            "horizon": "3–12 Months",
            "pillar": "Lifestyle Discipline",
            "title": "Trim 15% From Variable Discretionary / Luxury Spend",
            "current": f"{fm(lux['luxury_r12'])}/yr discretionary spend",
            "target": "Cap discretionary at 10% of net income",
            "effort": 6,
            "annual_impact": round(lux["luxury_r12"] * 0.15, 2),
            "why": "Preserves joy & travel while redirecting surplus toward compounding wealth.",
        },
    ]

    # Monthly cashflow improvement from recurring habit fixes (fees + micro + discretionary)
    recurring_annual_gain = actions[1]["annual_impact"] + actions[2]["annual_impact"] + actions[5]["annual_impact"]
    monthly_gain = recurring_annual_gain / 12.0

    # 12-month Net Worth comparison: Current Path vs. Improved Path
    nw_cur = cur_nw
    nw_imp = cur_nw
    monthly_net_cur = avg_inc - avg_exp
    trajectory = []
    for m_idx in range(1, 13):
        nw_cur += monthly_net_cur
        nw_imp += monthly_net_cur + monthly_gain
        trajectory.append({
            "month": f"M+{m_idx}",
            "current_path": round(nw_cur, 2),
            "improved_path": round(nw_imp, 2),
            "gain": round(nw_imp - nw_cur, 2),
        })

    return {
        "summary": {
            "total_potential_annual_impact": round(sum(a["annual_impact"] for a in actions), 2),
            "recurring_monthly_boost": round(monthly_gain, 2),
            "current_12m_nw": round(nw_cur, 2),
            "improved_12m_nw": round(nw_imp, 2),
            "action_count": len(actions),
        },
        "actions": actions,
        "trajectory": trajectory,
    }


def build_timeseries_management(
    engine: BudgetEngine,
    account: str | None = None,
    exclude_transfers: bool = True,
    exclude_loans: bool = True,
) -> dict[str, Any]:
    """Time-series financial management: Rolling 12M savings rate, payday depletion curve, 3M/12M momentum."""
    ov = engine.get_overview_and_cashflow(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    fm = engine.profile.format_money
    complete = set(engine.complete_months([c["ym"] for c in ov["cashflow"]]))
    cf = [c for c in ov["cashflow"] if c["ym"] in complete]
    if not cf:
        return {"rolling_12m": [], "depletion_curve": [], "momentum": [], "insights": []}

    # 1) Rolling 12-Month Savings Rate & Avg Monthly Burn
    rolling_12m = []
    for i in range(len(cf)):
        w = cf[max(0, i - 11) : i + 1]
        if len(w) < 6:
            continue
        r_inc = sum(c["income"] for c in w)
        r_exp = sum(c["expense"] for c in w)
        r_saved = r_inc - r_exp + sum(c["invested"] for c in w)
        r_sr = (r_saved / r_inc * 100.0) if r_inc > 0 else 0.0
        rolling_12m.append({
            "ym": cf[i]["ym"],
            "rolling_savings_rate": round(max(-80.0, min(80.0, r_sr)), 1),
            "rolling_avg_burn": round(r_exp / len(w), 2),
            "rolling_avg_income": round(r_inc / len(w), 2),
        })

    # 2) 3M vs 12M Expense Momentum Crossover (last 48 months)
    momentum = []
    for i in range(len(cf)):
        w3 = cf[max(0, i - 2) : i + 1]
        w12 = cf[max(0, i - 11) : i + 1]
        ma3 = sum(c["expense"] for c in w3) / len(w3)
        ma12 = sum(c["expense"] for c in w12) / len(w12)
        momentum.append({
            "ym": cf[i]["ym"],
            "expense": cf[i]["expense"],
            "ma3": round(ma3, 2),
            "ma12": round(ma12, 2),
            "regime": "accelerating" if ma3 > ma12 else "tightening",
        })
    momentum = momentum[-48:]

    # 3) Payday-to-Payday Cash Depletion Curve (Day 1 -> Day 31 cumulative % of monthly spend)
    txns = engine._filter_txns(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    r12_set = set(engine.complete_months([c["ym"] for c in cf])[-12:])
    dom_all = [0.0] * 32
    dom_r12 = [0.0] * 32
    for t in txns:
        if t.amount < 0:
            v = t.own_paid
            dom_all[t.date.day] += v
            if t.ym in r12_set:
                dom_r12[t.date.day] += v

    tot_all = sum(dom_all) or 1.0
    tot_r12 = sum(dom_r12) or 1.0
    cum_a = cum_r = 0.0
    depletion = []
    day_50_r12 = 15
    found_50 = False
    for d in range(1, 32):
        cum_a += dom_all[d]
        cum_r += dom_r12[d]
        pct_a = round(cum_a / tot_all * 100.0, 1)
        pct_r = round(cum_r / tot_r12 * 100.0, 1)
        if not found_50 and pct_r >= 50.0:
            day_50_r12 = d
            found_50 = True
        depletion.append({"day": d, "all_time_pct": pct_a, "recent_12m_pct": pct_r})

    latest_m = momentum[-1] if momentum else {}
    latest_r = rolling_12m[-1] if rolling_12m else {}
    m_diff_pct = (
        ((latest_m["ma3"] - latest_m["ma12"]) / latest_m["ma12"] * 100.0)
        if latest_m.get("ma12")
        else 0.0
    )

    insights = [
        f"Payday Velocity: 50% of your monthly budget is spent by Day {day_50_r12} of the month (recent 12M).",
        f"Spending Momentum: Your 3-month average burn ({fm(latest_m.get('ma3', 0))}) is {m_diff_pct:+.1f}% vs. your 12-month trend ({fm(latest_m.get('ma12', 0))}) — regime: {latest_m.get('regime', 'neutral').upper()}.",
        f"Rolling 12M Savings Rate: Currently {latest_r.get('rolling_savings_rate', 0)}% (target: ≥ 20%).",
    ]
    return {
        "rolling_12m": rolling_12m[-60:],
        "depletion_curve": depletion,
        "momentum": momentum,
        "insights": insights,
    }


def build_cfp_advisory(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("cfp", lambda: _cfp_advisory(engine))


def _cfp_advisory(engine: BudgetEngine) -> dict[str, Any]:
    """Certified Financial Planner (CFP) metrics: Emergency Runway, Fixed Ratio, FI Progress & 5Y Wealth Plan."""
    ov = engine.get_overview_and_cashflow(exclude_transfers=True, exclude_loans=True)
    cf = ov["cashflow"]
    profile = engine.profile
    fm = profile.format_money
    complete = set(engine.complete_months([c["ym"] for c in cf]))
    r12 = [c for c in cf if c["ym"] in complete][-12:]
    r12_yms = {c["ym"] for c in r12}
    months_n = max(len(r12), 1)

    r12_inc = 0.0
    r12_fixed = 0.0
    r12_essential = 0.0
    inc_sources: Counter[str] = Counter()
    wealth_contributed = wealth_withdrawn = 0.0
    fixed = {c: profile.has_tag(c, "fixed") for c in {t.category for t in engine.transactions}}

    for t in engine._filter_txns(exclude_transfers=True, exclude_loans=True):
        if t.pillar == "Savings":
            wealth_contributed += t.spend
            if t.kind == "capital":
                wealth_withdrawn += t.amount
        if t.ym not in r12_yms:
            continue
        r12_inc += t.earned
        inc_sources[t.category] += t.earned
        if fixed[t.category]:
            r12_fixed += t.spend
        if t.pillar == "Needs" and not t.once:
            r12_essential += t.spend
    inc_sources = +inc_sources
    # Only money still deployed counts toward FI; withdrawn investments are not wealth any more.
    cum_wealth_built = max(0.0, wealth_contributed - wealth_withdrawn)

    avg_mo_essential = r12_essential / months_n
    avg_mo_inc = r12_inc / months_n
    balances = engine.net_worth_totals()
    liquid_cash = max(0.0, balances["assets"])
    cc_debt = abs(balances["liabilities"])

    runway_months = (liquid_cash / avg_mo_essential) if avg_mo_essential > 0 else 0.0
    target_3m = avg_mo_essential * 3.0
    target_6m = avg_mo_essential * 6.0
    fixed_ratio_pct = (r12_fixed / r12_inc * 100.0) if r12_inc > 0 else 0.0

    annual_core_exp = avg_mo_essential * 12.0
    fi_number = annual_core_exp * 25.0
    fi_progress_pct = (cum_wealth_built / fi_number * 100.0) if fi_number > 0 else 0.0

    top_inc_name, top_inc_val = inc_sources.most_common(1)[0] if inc_sources else ("Primary", 0.0)
    primary_inc_share = (top_inc_val / r12_inc * 100.0) if r12_inc > 0 else 100.0

    # 5-Year Wealth Compounding Projection: Status Quo vs CFP Plan (monthly SIP + fee/leak redirect @ 12% CAGR)
    imp = build_self_improvement_plan(engine)
    monthly_boost = max(profile.scaled(25000), imp["summary"]["recurring_monthly_boost"])
    r_mo = 0.12 / 12.0
    base_corpus = max(0.0, cum_wealth_built)
    sq_corpus = base_corpus
    cfp_corpus = base_corpus
    five_year = [{"year": "Now", "status_quo": round(sq_corpus, 2), "cfp_plan": round(cfp_corpus, 2)}]
    for yr in range(1, 6):
        for _ in range(12):
            sq_corpus = sq_corpus * (1.0 + 0.06 / 12.0)
            cfp_corpus = (cfp_corpus + monthly_boost) * (1.0 + r_mo)
        five_year.append({
            "year": f"Year +{yr}",
            "status_quo": round(sq_corpus, 2),
            "cfp_plan": round(cfp_corpus, 2),
        })

    memo = [
        {
            "pillar": "1. Liquidity First (Emergency Runway)",
            "status": "critical" if runway_months < 1.5 else ("medium" if runway_months < 6 else "good"),
            "detail": f"Your liquid cash ({fm(liquid_cash)}) covers {runway_months:.2f} months of essential expenses ({fm(avg_mo_essential)}/mo). CFP target is 6 months ({fm(target_6m)}).",
            "action": f"Park {fm(max(0.0, target_3m - liquid_cash))} in a liquid fund / sweep-in FD first to reach 3-month safety before any new discretionary commitments.",
        },
        {
            "pillar": "2. Fixed Commitment Breathing Room",
            "status": "high" if fixed_ratio_pct > 65 else ("medium" if fixed_ratio_pct > 50 else "good"),
            "detail": f"{fixed_ratio_pct:.1f}% of your recent 12M income ({fm(r12_fixed)} / {fm(r12_inc)}) is committed to EMIs, family essentials, and insurance.",
            "action": "Keep fixed commitments under 55% of net income; avoid adding new EMIs until existing loans close.",
        },
        {
            "pillar": "3. Long-Term Wealth & FI Compounding",
            "status": "good" if fi_progress_pct >= 20 else "medium",
            "detail": f"Net wealth & protection still deployed is {fm(cum_wealth_built)} ({fm(wealth_contributed)} contributed − {fm(wealth_withdrawn)} withdrawn; {fi_progress_pct:.1f}% of your 25× FI number {fm(fi_number)}). Based on amounts paid in, not market value. Primary income '{top_inc_name}' is {primary_inc_share:.0f}% of inflows.",
            "action": f"{'Close the monthly gap first; investing money you need for bills adds risk. Then automate' if sum(c['net'] for c in r12) < 0 else 'Automate'} a salary-day SIP of {fm(monthly_boost)} a month in diversified index funds. At 12% a year, which is not guaranteed, that adds {fm(cfp_corpus - sq_corpus)} over 5 years.",
        },
    ]

    return {
        "kpis": {
            "runway_months": round(runway_months, 2),
            "liquid_cash": round(liquid_cash, 2),
            "cc_debt": round(cc_debt, 2),
            "target_3m": round(target_3m, 2),
            "target_6m": round(target_6m, 2),
            "fixed_ratio_pct": round(fixed_ratio_pct, 1),
            "cum_wealth_built": round(cum_wealth_built, 2),
            "wealth_contributed": round(wealth_contributed, 2),
            "wealth_withdrawn": round(wealth_withdrawn, 2),
            "fi_number": round(fi_number, 2),
            "fi_progress_pct": round(fi_progress_pct, 1),
            "primary_income_name": top_inc_name,
            "primary_income_share": round(primary_inc_share, 1),
            "avg_mo_income": round(avg_mo_inc, 2),
            "avg_mo_essential": round(avg_mo_essential, 2),
            "cfp_monthly_sip": round(monthly_boost, 2),
        },
        "five_year": five_year,
        "memo": memo,
    }
