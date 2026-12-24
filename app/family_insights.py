"""Profile-Driven Family Care & Support Evidence + Monthly Utilization & Savings Plan."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

from app.analytics import BudgetEngine, Transaction
from app.profile import keyword_pattern


def _compile_member_patterns(members_cfg: list[dict[str, Any]]) -> list[tuple[str, re.Pattern[str]]]:
    compiled: list[tuple[str, re.Pattern[str]]] = []
    for m in members_cfg:
        name = str(m.get("name") or "").strip()
        kws = [str(k).strip() for k in (m.get("keywords") or []) if str(k).strip()]
        if not name or not kws:
            continue
        parts = [keyword_pattern(k).pattern for k in kws]
        compiled.append((name, re.compile("|".join(parts), re.IGNORECASE)))
    return compiled


def classify_family_member(
    t: Transaction,
    patterns: list[tuple[str, re.Pattern[str]]],
) -> tuple[str | None, list[str]]:
    """Match a transaction against profile-configured family members strictly via Category, Description & Payee.

    Account Name (payment instrument) and Note (free-text context) are intentionally excluded from matching
    to prevent misattribution, while remaining visible in the Evidence Ledger for reference.
    """
    fields = (
        ("Category", t.category),
        ("Description", t.description),
        ("Payee", t.payee),
    )
    for member, pat in patterns:
        hits = [fname for fname, val in fields if val and pat.search(val)]
        if hits:
            return member, hits
    return None, []


def build_family_care_report(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Profile-driven Family Care & Support breakdown (zero hardcoded personal names)."""
    members_cfg = engine.profile.family_members
    patterns = _compile_member_patterns(members_cfg)
    member_names = [m["name"] for m in members_cfg]
    color_map = {m["name"]: m.get("color", "#38bdf8") for m in members_cfg}
    labels = engine.profile.labels
    primary = next((m["name"] for m in members_cfg if m.get("is_primary")), member_names[0] if member_names else "Primary")

    match_cache: dict[tuple[str, str, str], tuple[str | None, list[str]]] = {}

    def match(t: Transaction) -> tuple[str | None, list[str]]:
        key = (t.category, t.description, t.payee)
        if key not in match_cache:
            match_cache[key] = classify_family_member(t, patterns)
        return match_cache[key]

    filt_txns = engine._filter_txns(year=year, month=month, account=account, exclude_transfers=True, exclude_loans=False)
    all_txns = engine._filter_txns(year=None, month=None, account=account, exclude_transfers=True, exclude_loans=False)

    total_income = sum(t.earned for t in filt_txns if t.kind != "loan")
    m_spend = {m: 0.0 for m in member_names}
    m_cnt = {m: 0 for m in member_names}
    m_cats: dict[str, Counter[str]] = {m: Counter() for m in member_names}
    primary_descs: Counter[str] = Counter()
    primary_gross = primary_returned = 0.0
    primary_loan_to = primary_loan_from = 0.0
    agg_map: dict[tuple[str, str, bool], dict[str, Any]] = {}
    evidence: list[dict[str, Any]] = []
    # Bank borrowing for family events is reported on its own: counting both the event spending and the
    # later EMIs as care would double-count, and money received is neither a return nor care.
    bank_borrowed = bank_repaid = 0.0

    for t in filt_txns:
        mem, hits = match(t)
        if not mem:
            continue
        if engine.profile.is_financing(t.category):
            if t.amount < 0:
                bank_repaid += abs(t.amount)
            else:
                bank_borrowed += t.amount
            continue
        if t.kind in ("income", "capital"):
            continue
        if mem == primary:
            is_loan = t.kind == "loan"
            akey = (t.account, t.category, is_loan)
            rec = agg_map.setdefault(akey, {
                "account": t.account, "category": t.category, "is_loan": is_loan,
                "tx_count": 0, "outflow": 0.0, "inflow": 0.0,
            })
            rec["tx_count"] += 1
            if t.amount < 0:
                rec["outflow"] += abs(t.amount)
            else:
                rec["inflow"] += t.amount
        if t.kind == "loan":
            if mem == primary:
                if t.amount < 0:
                    primary_loan_to += abs(t.amount)
                else:
                    primary_loan_from += t.amount
            continue
        if t.amount == 0:
            continue
        m_spend[mem] += t.spend
        m_cnt[mem] += 1
        m_cats[mem][t.category] += t.spend
        if mem == primary:
            if t.amount < 0:
                primary_gross += abs(t.amount)
                primary_returned += t.returned
            desc_lbl = t.description if t.description != "(No Description)" else (t.note or t.category)
            primary_descs[desc_lbl] += t.spend
        evidence.append({
            "date": t.date_str, "member": mem, "matched_in": ", ".join(hits),
            "account": t.account, "category": t.category, "description": t.description,
            "payee": t.payee, "note": t.note, "amount": round(-t.amount, 2),
        })

    evidence.sort(key=lambda r: (r["date"], abs(r["amount"])), reverse=True)
    total_family = sum(max(0.0, v) for v in m_spend.values())

    yr_map: dict[int, dict[str, float]] = defaultdict(lambda: {m: 0.0 for m in member_names})
    prim_ym: dict[str, float] = defaultdict(float)
    prim_loan_ym: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    all_spend = {m: 0.0 for m in member_names}
    all_cnt = {m: 0 for m in member_names}
    all_prim_gross = all_prim_ret = 0.0
    for t in all_txns:
        mem, _ = match(t)
        if not mem or t.kind in ("income", "capital") or engine.profile.is_financing(t.category):
            continue
        if t.kind == "loan":
            if mem == primary:
                if t.amount < 0:
                    prim_loan_ym[t.ym][0] += abs(t.amount)
                else:
                    prim_loan_ym[t.ym][1] += t.amount
            continue
        if t.amount == 0:
            continue
        yr_map[t.year][mem] += t.spend
        all_spend[mem] += t.spend
        all_cnt[mem] += 1
        if mem == primary:
            prim_ym[t.ym] += t.spend
            if t.amount < 0:
                all_prim_gross += abs(t.amount)
                all_prim_ret += t.returned

    merged_evidence = sorted(evidence, key=lambda r: (r["date"], abs(r["amount"])), reverse=True)

    yearly_by_member = [{"year": y, **{m: round(max(0.0, yr_map[y][m]), 2) for m in member_names}} for y in sorted(yr_map)]
    cum = 0.0
    primary_timeline = []
    for ym in sorted(prim_ym):
        cum += prim_ym[ym]
        primary_timeline.append({"ym": ym, "monthly": round(prim_ym[ym], 2), "cumulative": round(cum, 2)})

    cum_loan_net = 0.0
    primary_loan_timeline = []
    for ym in sorted(prim_loan_ym):
        lt, lf = prim_loan_ym[ym]
        cum_loan_net += lt - lf
        primary_loan_timeline.append({"ym": ym, "loan_to": round(lt, 2), "loan_from": round(lf, 2), "cumulative_net": round(cum_loan_net, 2)})

    def _build_kind_insight(rec: dict[str, Any]) -> str:
        out_v, in_v = rec["outflow"], rec["inflow"]
        if rec["is_loan"]:
            if out_v > 0 and in_v >= out_v * 0.99:
                return "Loan · Lent & Settled"
            if out_v > in_v:
                return "Loan · Lent (Pending)"
            return "Loan · Returned / Received"
        cat_low = rec["category"].lower()
        if any(k in cat_low for k in ("medical", "health", "hospital")):
            base = "Direct Care · Medical"
        else:
            pillar = engine.profile.classify_pillar(rec["category"])
            pillar_lbl = {"Needs": "Essential Needs", "Wants": "Lifestyle / Wants", "Luxury": "Luxury / Trips & Shopping", "Savings": "Savings / Investment"}.get(pillar, pillar)
            base = f"Direct Care · {pillar_lbl}"
        return f"{base} (Net of Returns)" if in_v > 0 else base

    primary_aggregated = sorted(
        [{
            "account": r["account"],
            "category": r["category"],
            "is_loan": r["is_loan"],
            "kind": _build_kind_insight(r),
            "tx_count": r["tx_count"],
            "outflow": round(r["outflow"], 2),
            "inflow": round(r["inflow"], 2),
            "net_paid": round(r["outflow"] - r["inflow"], 2),
        } for r in agg_map.values()],
        key=lambda x: abs(x["net_paid"]),
        reverse=True,
    )

    secondary = [m for m in member_names if m != primary]
    other_cats = [
        {"category": f"{m} · {c}", "member": m, "color": color_map[m], "raw_category": c, "amount": round(v, 2)}
        for m in secondary[:2]
        for c, v in m_cats[m].most_common(7)
        if v > 0
    ]

    return {
        "primary_member": primary,
        "secondary_members": secondary[:2],
        "members": [
            {
                "name": m, "color": color_map[m], "is_primary": m == primary,
                "spend": round(m_spend[m], 2), "tx_count": m_cnt[m],
                "all_time_spend": round(all_spend[m], 2), "all_time_count": all_cnt[m],
                "pct_income": round((m_spend[m] / total_income * 100.0) if total_income > 0 else 0.0, 1),
            }
            for m in member_names
        ],
        "kpis": {
            "total_family_care": round(total_family, 2),
            "family_pct_income": round((total_family / total_income * 100.0) if total_income > 0 else 0.0, 1),
            "primary_spend": round(m_spend.get(primary, 0.0), 2),
            "primary_gross": round(primary_gross, 2),
            "primary_returned": round(primary_returned, 2),
            "primary_tx_count": m_cnt.get(primary, 0),
            "primary_all_time": round(all_spend.get(primary, 0.0), 2),
            "primary_all_gross": round(all_prim_gross, 2),
            "primary_all_returned": round(all_prim_ret, 2),
            "primary_all_count": all_cnt.get(primary, 0),
            "primary_loan_to": round(primary_loan_to, 2),
            "primary_loan_from": round(primary_loan_from, 2),
            "bank_loan_borrowed": round(bank_borrowed, 2),
            "bank_loan_repaid": round(bank_repaid, 2),
            "primary_net_loan": round(primary_loan_to - primary_loan_from, 2),
        },
        "member_share": [{"member": m, "color": color_map[m], "amount": round(m_spend[m], 2), "count": m_cnt[m]} for m in member_names if m_spend[m] > 0],
        "yearly_by_member": yearly_by_member,
        "primary_categories": [{"category": c, "amount": round(v, 2)} for c, v in m_cats.get(primary, Counter()).most_common(14) if v > 0],
        "primary_descriptions": [{"description": d, "amount": round(v, 2)} for d, v in primary_descs.most_common(14) if v > 0],
        "primary_timeline": primary_timeline,
        "primary_loan_timeline": primary_loan_timeline,
        "primary_aggregated": primary_aggregated,
        "other_members_categories": other_cats,
        "evidence_ledger": merged_evidence,
        "evidence_total_count": len(evidence),
    }


def build_utilization_and_savings_plan(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
    exclude_transfers: bool = True,
    exclude_loans: bool = True,
) -> dict[str, Any]:
    """Monthly money utilization pattern (Week-of-Month + 24M Allocation) & Job Uncertainty Savings Plan."""
    filt_txns = engine._filter_txns(year=year, month=month, account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans)
    all_txns = engine._filter_txns(year=None, month=None, account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans)
    wk_labels = ["Week 1 (1–7)", "Week 2 (8–14)", "Week 3 (15–21)", "Week 4 (22–31)"]
    wk_data = [{"week": lbl, "Needs": 0.0, "Wants": 0.0, "Luxury": 0.0, "Savings": 0.0, "total": 0.0} for lbl in wk_labels]
    for t in filt_txns:
        if t.spend == 0:
            continue
        idx = 0 if t.date.day <= 7 else 1 if t.date.day <= 14 else 2 if t.date.day <= 21 else 3
        amt = t.spend
        wk_data[idx][t.pillar] += amt
        wk_data[idx]["total"] += amt
    for w in wk_data:
        for k in ("Needs", "Wants", "Luxury", "Savings", "total"):
            w[k] = round(max(0.0, w[k]), 2)

    by_ym: dict[str, dict[str, float]] = defaultdict(lambda: {"income": 0.0, "Needs": 0.0, "Wants": 0.0, "Luxury": 0.0, "Savings": 0.0})
    one_time: Counter[tuple[str, str]] = Counter()  # Part of the month it happened in, but not of a normal month.
    for t in all_txns:
        r = by_ym[t.ym]
        r["income"] += t.earned
        r[t.pillar] += t.spend
        if t.once:
            one_time[(t.ym, t.pillar)] += t.spend
    for r in by_ym.values():
        for k in ("Needs", "Wants", "Luxury", "Savings"):
            r[k] = max(0.0, r[k])

    sorted_yms = sorted(by_ym)
    monthly_allocation = []
    for ym in sorted_yms[-24:]:
        r = by_ym[ym]
        outflow = r["Needs"] + r["Wants"] + r["Luxury"] + r["Savings"]
        base = max(r["income"], outflow, 1.0)
        unspent = max(0.0, r["income"] - outflow)
        monthly_allocation.append({
            "ym": ym, "income": round(r["income"], 2),
            "Needs": round(r["Needs"] / base * 100.0, 1),
            "Wants": round(r["Wants"] / base * 100.0, 1),
            "Luxury": round(r["Luxury"] / base * 100.0, 1),
            "Savings": round(r["Savings"] / base * 100.0, 1),
            "Unspent": round(unspent / base * 100.0, 1),
        })

    r12 = engine.complete_months(sorted_yms)[-12:]
    n12 = max(len(r12), 1)
    avg_inc = sum(by_ym[k]["income"] for k in r12) / n12
    avg_needs = sum(by_ym[k]["Needs"] - one_time[(k, "Needs")] for k in r12) / n12
    avg_wants = sum(by_ym[k]["Wants"] - one_time[(k, "Wants")] for k in r12) / n12
    avg_lux = sum(by_ym[k]["Luxury"] - one_time[(k, "Luxury")] for k in r12) / n12
    avg_sav = sum(by_ym[k]["Savings"] for k in r12) / n12
    survival_burn = max(avg_needs, 1.0)
    normal_burn = max(avg_needs + avg_wants + avg_lux, 1.0)
    liquid_cash = max(0.0, float(engine.net_worth_totals(account)["assets"]))

    tgt = engine.profile.savings_targets
    runway_mos = sorted(tgt.get("runway_months") or [3, 6, 12])
    max_shield_mo = runway_mos[-1] if runway_mos else 12
    save_pct = float(tgt.get("save_pct", 30.0)) / 100.0
    needs_pct = float(tgt.get("needs_pct", 50.0)) / 100.0
    wants_pct = float(tgt.get("wants_pct", 12.0)) / 100.0
    lux_pct = float(tgt.get("luxury_pct", 8.0)) / 100.0
    step_inc = float(tgt.get("stepup_per_quarter_pct", 2.0)) / 100.0
    step_cap = float(tgt.get("stepup_cap_pct", 35.0)) / 100.0

    it_runway = [{"label": "Current Liquid Cash", "amount": round(liquid_cash, 2), "months": round(liquid_cash / survival_burn, 2), "kind": "actual"}] + [
        {"label": f"{m}M Survival Target", "amount": round(survival_burn * m, 2), "months": float(m), "kind": "target"}
        for m in runway_mos
    ]
    salary_blueprint = [
        {"bucket": f"Day-1 Save ({round(save_pct*100)}%)", "actual": round(avg_sav + max(0.0, avg_inc - (avg_needs + avg_wants + avg_lux + avg_sav)), 2), "target": round(avg_inc * save_pct, 2)},
        {"bucket": f"Needs ({round(needs_pct*100)}%)", "actual": round(avg_needs, 2), "target": round(avg_inc * needs_pct, 2)},
        {"bucket": f"Wants ({round(wants_pct*100)}%)", "actual": round(avg_wants, 2), "target": round(avg_inc * wants_pct, 2)},
        {"bucket": f"Luxury ({round(lux_pct*100)}%)", "actual": round(avg_lux, 2), "target": round(avg_inc * lux_pct, 2)},
    ]

    cur_save = max(0.0, avg_inc - (avg_needs + avg_wants + avg_lux))
    cur_rate = (cur_save / avg_inc) if avg_inc > 0 else 0.05
    bal_cur = bal_step = liquid_cash
    shield_target = survival_burn * max_shield_mo
    stepup = []
    for m in range(1, 25):
        step_rate = min(step_cap, max(0.15, cur_rate + step_inc * (((m - 1) // 3) + 1)))
        bal_cur = bal_cur * (1 + 0.06 / 12) + cur_save
        bal_step = bal_step * (1 + 0.08 / 12) + avg_inc * step_rate
        stepup.append({"month": f"M+{m}", "current_habit": round(bal_cur, 2), "stepup_habit": round(bal_step, 2), "shield_12m": round(shield_target, 2), "step_rate_pct": round(step_rate * 100.0, 1)})

    return {
        "weekly_pattern": wk_data,
        "monthly_allocation": monthly_allocation,
        "it_shield": {
            "liquid_cash": round(liquid_cash, 2),
            "avg_monthly_income": round(avg_inc, 2),
            "survival_monthly_burn": round(survival_burn, 2),
            "normal_monthly_burn": round(normal_burn, 2),
            "months_survival": round(liquid_cash / survival_burn, 2),
            "months_normal": round(liquid_cash / normal_burn, 2),
            "gap_to_6m": round(max(0.0, survival_burn * 6 - liquid_cash), 2),
            "gap_to_12m": round(max(0.0, survival_burn * 12 - liquid_cash), 2),
            "recommended_day1_save": round(avg_inc * save_pct, 2),
            "runway_bars": it_runway,
            "salary_blueprint": salary_blueprint,
            "stepup_24m": stepup,
        },
    }
