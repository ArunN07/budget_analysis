"""Monthly analysis for the ML tab: forecast view, month and category clusters, statistics, and diagnostics."""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from app.analytics import BudgetEngine
from app.clustering import best_clusters, quality
from app.forecasting import build_forecast, simulate
from app.profile import matches_any


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _kmeans_pp(
    points: list[list[float]], k: int, seed: int = 42, iters: int = 35
) -> tuple[list[int], list[list[float]]]:
    n = len(points)
    if n == 0:
        return [], []
    k = max(1, min(k, n))
    dim = len(points[0])

    means = [sum(p[j] for p in points) / n for j in range(dim)]
    stds = [
        math.sqrt(sum((p[j] - means[j]) ** 2 for p in points) / n) or 1.0
        for j in range(dim)
    ]
    norm = [[(p[j] - means[j]) / stds[j] for j in range(dim)] for p in points]

    rng = random.Random(seed)
    centroids = [list(norm[rng.randrange(n)])]
    for _ in range(1, k):
        dists = [
            min(sum((p[j] - c[j]) ** 2 for j in range(dim)) for c in centroids)
            for p in norm
        ]
        total_d = sum(dists)
        if total_d <= 1e-12:
            centroids.append(list(norm[rng.randrange(n)]))
            continue
        r = rng.random() * total_d
        acc = 0.0
        chosen = norm[-1]
        for p, d in zip(norm, dists):
            acc += d
            if acc >= r:
                chosen = p
                break
        centroids.append(list(chosen))

    labels = [0] * n
    for _ in range(iters):
        changed = False
        for i, p in enumerate(norm):
            best_c = min(
                range(k), key=lambda c: sum((p[j] - centroids[c][j]) ** 2 for j in range(dim))
            )
            if labels[i] != best_c:
                labels[i] = best_c
                changed = True
        if not changed:
            break
        for c in range(k):
            members = [norm[i] for i in range(n) if labels[i] == c]
            if members:
                centroids[c] = [sum(m[j] for m in members) / len(members) for j in range(dim)]

    raw_centroids = [
        [centroids[c][j] * stds[j] + means[j] for j in range(dim)] for c in range(k)
    ]
    return labels, raw_centroids


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(num / (dx * dy), 3) if dx > 0 and dy > 0 else 0.0


def _distribution_stats(vals: list[float]) -> dict[str, float]:
    if not vals:
        return {}
    s = sorted(vals)
    n = len(s)
    mean = sum(s) / n
    std = statistics.pstdev(s) if n > 1 else 0.0
    q25, med, q75 = _quantile(s, 0.25), _quantile(s, 0.5), _quantile(s, 0.75)
    skew = (
        sum(((v - mean) / std) ** 3 for v in s) / n if std > 1e-9 else 0.0
    )
    return {
        "mean": round(mean, 2),
        "median": round(med, 2),
        "std": round(std, 2),
        "cv": round((std / mean * 100.0) if mean > 0 else 0.0, 1),
        "q25": round(q25, 2),
        "q75": round(q75, 2),
        "iqr": round(q75 - q25, 2),
        "p90": round(_quantile(s, 0.90), 2),
        "p95": round(_quantile(s, 0.95), 2),
        "skewness": round(skew, 2),
    }


def _gini(vals: list[float]) -> float:
    pos = sorted(v for v in vals if v > 0)
    n = len(pos)
    total = sum(pos)
    if n == 0 or total <= 0:
        return 0.0
    cum = sum((i + 1) * v for i, v in enumerate(pos))
    return round((2.0 * cum) / (n * total) - (n + 1.0) / n, 3)


def _build_forecast_and_mc(
    engine: BudgetEngine,
    train: list[dict[str, Any]],
    account: str | None,
    exclude_transfers: bool,
    exclude_loans: bool,
    horizon: int,
    expense_delta_pct: float,
    income_delta_pct: float,
    robust_outliers: bool,
) -> dict[str, Any]:
    """Shape the shared forecast (app/forecasting.py) for the charts, with what-if adjustments applied."""
    fc = build_forecast(engine, account, exclude_transfers, exclude_loans, robust_outliers)
    inc_mult, exp_mult = 1.0 + income_delta_pct / 100.0, 1.0 + expense_delta_pct / 100.0
    current_nw = engine.projection_base_net_worth(account)
    sim = simulate(fc, current_nw, horizon, exp_mult, inc_mult)
    rows = []
    for h in range(horizon):
        inc, exp = fc["income"][h] * inc_mult, fc["expense"][h] * exp_mult
        e_band, w_band = sim["expense"][h], sim["net_worth"][h]
        rows.append({
            "ym": fc["future_months"][h], "income": round(inc, 2), "expense": round(exp, 2), "net": round(inc - exp, 2),
            "expense_p10": round(e_band["p10"], 2), "expense_p50": round(e_band["p50"], 2), "expense_p90": round(e_band["p90"], 2),
            "nw_p10": round(w_band["p10"], 2), "nw_p50": round(w_band["p50"], 2), "nw_p90": round(w_band["p90"], 2),
            "gap_p10": round(sim["gap"][h]["p10"], 2), "gap_p90": round(sim["gap"][h]["p90"], 2), "deficit_prob_pct": sim["deficit_prob"][h],
        })
    acc = fc["accuracy"]
    return {
        "history": [{"ym": c["ym"], "income": c["income"], "expense": c["expense"], "net_worth": c["net_worth"]} for c in train[-24:]],
        "forecast": rows,
        "model_metrics": {
            "method": fc["method"], "expense_typical_miss_pct": acc.get("expense_typical_miss_pct"), "income_typical_miss_pct": acc.get("income_typical_miss_pct"),
            "expense_skill_pct": acc.get("expense_skill_pct"), "coverage_80_pct": acc.get("coverage_80_pct"), "test_months": acc.get("test_months"),
            "robust_outliers": robust_outliers, "prob_positive_savings": sim["prob_positive"],
            "projected_income": round(sum(r["income"] for r in rows), 2), "projected_expense": round(sum(r["expense"] for r in rows), 2), "projected_net": round(sum(r["net"] for r in rows), 2),
            "projected_nw_p10": rows[-1]["nw_p10"], "projected_nw_p50": rows[-1]["nw_p50"], "projected_nw_p90": rows[-1]["nw_p90"],
        },
    }


def _build_month_types(train: list[dict[str, Any]], txns: list[Any], financing: Callable[[str], bool]) -> dict[str, Any]:
    """Group the last 60 months by how the money was used relative to income; the data picks the number of groups."""
    months = train[-60:]
    mix: dict[str, Counter[str]] = defaultdict(Counter)
    emi: Counter[str] = Counter()
    for t in txns:
        mix[t.ym][t.pillar] += t.spend
        if t.pillar == "Needs" and financing(t.category):
            emi[t.ym] += t.spend
    rows = []
    for c in months:
        living = max(1.0, c["expense"] - c["invested"])
        inc = max(1.0, c["income"])
        lifestyle = max(0.0, mix[c["ym"]]["Wants"] + mix[c["ym"]]["Luxury"])
        emis = max(0.0, emi[c["ym"]])
        rows.append([min(2.0, living / inc), min(1.0, lifestyle / living), min(1.0, emis / living), math.sqrt(min(1.0, max(0.0, c["invested"]) / inc))])
    labels, k, score = best_clusters(rows, range(3, 6), min_size=3)
    centers = {g: [statistics.median(col) for col in zip(*(r for r, lab in zip(rows, labels) if lab == g))] for g in set(labels)}
    order = sorted(centers, key=lambda g: centers[g][0])
    overall = [statistics.median(col) for col in zip(*rows)]
    palette = ["#10b981", "#38bdf8", "#a78bfa", "#f59e0b", "#f43f5e"]
    names: dict[int, str] = {}
    for rank, g in enumerate(order):
        cost, lifestyle, emis, invested = centers[g]
        if invested > overall[3] + 0.15:
            name = "Future-building month"
        elif lifestyle > overall[1] + 0.08:
            name = "Lifestyle-heavy month"
        elif emis > overall[2] + 0.08:
            name = "EMI-heavy month"
        elif cost > 1.0:
            name = "Stretched month"
        elif cost < 0.8:
            name = "Comfortable month"
        else:
            name = "Break-even month"
        names[g] = name if name not in names.values() else f"{name} {rank + 1}"
    color = {g: palette[round(i * (len(palette) - 1) / max(1, len(order) - 1))] for i, g in enumerate(order)}
    out = []
    for c, g in zip(months, labels):
        saved = c["income"] - c["expense"] + c["invested"]
        out.append({"ym": c["ym"], "income": c["income"], "expense": c["expense"], "net": c["net"], "count": c["count"], "cluster": order.index(g), "cluster_name": names[g], "color": color[g],
                    "savings_rate": round(saved / c["income"] * 100, 1) if c["income"] > 0 else 0.0})
    summary = []
    for i, g in enumerate(order):
        m = [x for x in out if x["cluster"] == i]
        summary.append({"cluster": i, "name": names[g], "color": color[g], "months": len(m), "avg_expense": round(statistics.fmean(x["expense"] for x in m), 2),
                        "avg_income": round(statistics.fmean(x["income"] for x in m), 2), "avg_savings_rate": round(statistics.fmean(x["savings_rate"] for x in m), 1)})
    return {"months": out, "month_summary": summary, "k": k, "silhouette": round(score, 2), "quality": quality(score)}


def _build_clusters(
    train: list[dict[str, Any]], txns: list[Any], financing: Callable[[str], bool], min_total: float = 500.0
) -> dict[str, Any]:
    # 2) Category Behavior Clustering (K=4): [avg_monthly_spend, cv_volatility, months_active, tx_freq]
    cat_monthly: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    cat_tx_cnt: Counter[str] = Counter()
    for t in txns:
        if t.spend:
            cat_monthly[t.category][t.ym] += t.spend
            cat_tx_cnt[t.category] += 1

    cat_rows_raw = []
    for cat, ym_map in cat_monthly.items():
        vals = [v for v in ym_map.values() if v > 0]
        total = sum(vals)
        if total < min_total or len(vals) < 2:
            continue
        avg_m = total / len(vals)
        std_m = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        cv = (std_m / avg_m * 100.0) if avg_m > 0 else 0.0
        cat_rows_raw.append((cat, total, avg_m, cv, len(vals), cat_tx_cnt[cat]))

    cat_rows_raw.sort(key=lambda x: x[1], reverse=True)
    cat_rows_raw = cat_rows_raw[:35]
    cat_pts = [[math.log1p(r[2]), r[3], float(r[4]), math.log1p(r[5])] for r in cat_rows_raw]
    c_labels, _, cat_score = best_clusters(cat_pts, range(3, 5), min_size=2) if len(cat_pts) > 4 else ([0] * len(cat_pts), 1, 0.0)

    # Label each category cluster by its typical volatility
    cat_cluster_names: dict[int, tuple[str, str]] = {}
    if cat_pts:
        typical_cv = {g: statistics.median(p[1] for p, lab in zip(cat_pts, c_labels) if lab == g) for g in set(c_labels)}
        by_cv = sorted(typical_cv, key=lambda g: typical_cv[g])
        palette_c = [
            ("Core Predictable", "#10b981"),
            ("Habitual Recurring", "#38bdf8"),
            ("Discretionary Variable", "#f59e0b"),
            ("Lumpy / Volatile", "#f43f5e"),
        ]
        for rk, orig in enumerate(by_cv):
            cat_cluster_names[orig] = palette_c[rk % len(palette_c)]

    category_clusters = []
    for r, lbl in zip(cat_rows_raw, c_labels):
        cname, ccol = cat_cluster_names.get(lbl, ("Other", "#94a3b8"))
        category_clusters.append(
            {
                "category": r[0],
                "total": round(r[1], 2),
                "avg_monthly": round(r[2], 2),
                "cv": round(r[3], 1),
                "months_active": r[4],
                "tx_count": r[5],
                "cluster_name": cname,
                "color": ccol,
            }
        )

    return {
        **_build_month_types(train, txns, financing),
        "categories": category_clusters,
        "categories_by_volatility": [cat_cluster_names[g][0] for g in by_cv] if cat_pts else [],
        "category_silhouette": round(cat_score, 2),
    }


def _build_correlations_and_stats(
    train: list[dict[str, Any]], txns: list[Any]
) -> dict[str, Any]:
    yms = [c["ym"] for c in train]
    exp_stats = _distribution_stats([c["expense"] for c in train])
    inc_stats = _distribution_stats([c["income"] for c in train])

    cat_totals: Counter[str] = Counter()
    cat_ym: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for t in txns:
        cat_totals[t.category] += t.spend
        cat_ym[t.category][t.ym] += t.spend
    cat_totals = +cat_totals

    gini = _gini(list(cat_totals.values()))
    total_exp = sum(cat_totals.values()) or 1.0
    cum = 0.0
    pareto_n = 0
    for _, v in cat_totals.most_common():
        cum += v
        pareto_n += 1
        if cum / total_exp >= 0.80:
            break

    top8 = [c for c, _ in cat_totals.most_common(8)]
    corr_matrix = []
    for c1 in top8:
        v1 = [cat_ym[c1].get(ym, 0.0) for ym in yms]
        for c2 in top8:
            v2 = [cat_ym[c2].get(ym, 0.0) for ym in yms]
            corr_matrix.append({"x": c1, "y": c2, "r": _pearson(v1, v2)})

    return {
        "expense_dist": exp_stats,
        "income_dist": inc_stats,
        "gini_concentration": gini,
        "pareto_80_categories": pareto_n,
        "total_categories": len(cat_totals),
        "correlation_labels": top8,
        "correlation_matrix": corr_matrix,
    }


def _build_diagnostics(
    engine: BudgetEngine,
    train: list[dict[str, Any]],
    txns: list[Any],
    balances_totals: dict[str, float],
    stats_out: dict[str, Any],
) -> dict[str, Any]:
    """Compute Financial Health Score (0-100) and honest 'Where You Are Going Wrong' items."""
    issues: list[dict[str, Any]] = []
    wins: list[str] = []
    fm = engine.profile.format_money
    scaled = engine.profile.scaled
    micro_cap = scaled(500)

    recent12 = train[-12:] if len(train) >= 12 else train
    prior12 = train[-24:-12] if len(train) >= 24 else []
    r12_inc = sum(c["income"] for c in recent12)
    r12_exp = sum(c["expense"] for c in recent12)
    r12_net = r12_inc - r12_exp + sum(c["invested"] for c in recent12)
    r12_sr = (r12_net / r12_inc * 100.0) if r12_inc > 0 else 0.0

    if r12_sr < 15.0:
        need = max(0.0, (0.20 * r12_inc - r12_net) / max(len(recent12), 1))
        issues.append({
            "severity": "critical" if r12_sr < 0 else "high",
            "title": "Low / Negative Recent Savings Rate",
            "finding": f"Last {len(recent12)} complete months: {r12_sr:.1f}% savings rate (Income {fm(r12_inc)} vs Spending {fm(r12_inc - r12_net)}, excluding money moved into savings).",
            "fix": f"Trim {fm(need)}/month from variable categories to reach a 20% savings rate.",
        })
    else:
        wins.append(f"Healthy 12-month savings rate of {r12_sr:.1f}% ({fm(r12_net)} saved).")

    assets = balances_totals.get("assets", 0.0)
    debt = abs(balances_totals.get("liabilities", 0.0))
    if debt > 0 and debt >= assets * 0.5:
        issues.append({
            "severity": "critical" if debt > assets else "high",
            "title": "Credit Card Debt Exceeds Safe Cash Buffer",
            "finding": f"Credit card debt is {fm(debt)} vs {fm(assets)} in liquid accounts (Net Worth: {fm(assets - debt)}).",
            "fix": "Clear high-balance credit cards before discretionary spending to avoid revolving interest.",
        })

    r12_yms = {c["ym"] for c in recent12}
    p12_yms = {c["ym"] for c in prior12}
    cat_r12: Counter[str] = Counter()
    cat_p12: Counter[str] = Counter()
    micro_total, micro_count = 0.0, 0
    wkday_amts: list[float] = []
    wkend_amts: list[float] = []

    for t in txns:
        if t.once:
            pass  # One purchase is not a habit that grows.
        elif t.ym in r12_yms:
            cat_r12[t.category] += t.spend
        elif t.ym in p12_yms:
            cat_p12[t.category] += t.spend
        if t.amount >= 0:
            continue
        a = abs(t.amount)
        if t.ym in r12_yms:
            if a <= micro_cap:
                micro_total += a
                micro_count += 1
            (wkend_amts if t.weekday >= 5 else wkday_amts).append(a)

    creep_rows = []
    for cat, cur_v in cat_r12.most_common(25):
        prev_v = cat_p12.get(cat, 0.0)
        if prev_v >= scaled(5000) and cur_v > prev_v * 1.20:
            delta = cur_v - prev_v
            creep_rows.append({
                "category": cat, "prior_12m": round(prev_v, 2), "recent_12m": round(cur_v, 2),
                "delta": round(delta, 2), "pct_increase": round(delta / prev_v * 100.0, 1),
            })
    creep_rows.sort(key=lambda r: r["delta"], reverse=True)
    if creep_rows:
        top_c = [r for r in creep_rows if not matches_any(r["category"], engine.profile.quiet_topics)][:3] or creep_rows[:3]
        names = ", ".join(f"{r['category']} (+{r['pct_increase']:.0f}%)" for r in top_c)
        tot_delta = sum(r["delta"] for r in top_c)
        issues.append({
            "severity": "high",
            "title": "Lifestyle Creep Detected (12M vs Prior 12M)",
            "finding": f"Fastest-growing expenses: {names} — adding {fm(tot_delta)}/year ({fm(tot_delta/12)}/mo).",
            "fix": f"Trimming 20% from these 3 categories saves {fm(tot_delta*0.2/12)}/month ({fm(tot_delta*0.2)}/year).",
        })

    if micro_total > scaled(30000):
        issues.append({
            "severity": "medium",
            "title": f"Micro-Spend Leakage (Transactions ≤ {fm(micro_cap)})",
            "finding": f"{micro_count:,} small transactions (≤ {fm(micro_cap)}) totaled {fm(micro_total)} in the last 12 months ({fm(micro_total/12)}/mo).",
            "fix": "Set a weekly cash/card cap for snacks, rides, and small impulse purchases.",
        })

    exp_cv = stats_out.get("expense_dist", {}).get("cv", 0.0)
    if exp_cv > 55.0:
        issues.append({
            "severity": "medium",
            "title": "High Month-to-Month Spending Volatility",
            "finding": f"Monthly expense CV is {exp_cv:.1f}% (Median {fm(stats_out['expense_dist'].get('median', 0))} vs P90 {fm(stats_out['expense_dist'].get('p90', 0))}).",
            "fix": "Automate a monthly sinking fund for trips, insurance, and big purchases to smooth cash flow.",
        })

    if wkend_amts and wkday_amts:
        avg_we = sum(wkend_amts) / len(wkend_amts)
        avg_wd = sum(wkday_amts) / len(wkday_amts)
        if avg_we > avg_wd * 1.25:
            issues.append({
                "severity": "low",
                "title": "Weekend Spending Surge",
                "finding": f"Avg weekend transaction ({fm(avg_we)}) is {((avg_we / avg_wd) - 1) * 100:.0f}% higher than weekdays ({fm(avg_wd)}).",
                "fix": "Pre-plan weekend dining and outing budgets before Friday evening.",
            })

    loan_to = sum(-t.amount for t in engine.transactions if t.is_debt and t.amount < 0)
    loan_from = sum(t.amount for t in engine.transactions if t.is_debt and t.amount > 0)
    net_loan = loan_to - loan_from
    if abs(net_loan) > scaled(50000):
        issues.append({
            "severity": "medium",
            "title": "Large Unsettled Personal Loans Balance",
            "finding": f"{'By your filters,' if engine.profile.debt_rules or engine.profile.debt_query else 'All-time'} Loan To ({fm(loan_to)}) minus Loan From ({fm(loan_from)}) leaves a net gap of {fm(net_loan)}.",
            "fix": "Review open loans by Payee in the Ledger to confirm what is still recoverable.",
        })

    s_savings = max(0, min(30, int((r12_sr / 25.0) * 30))) if r12_sr > 0 else 0
    s_debt = 25 if debt == 0 else max(0, min(25, int(25 * (1.0 - debt / max(assets + debt, 1.0)))))
    s_stability = max(0, min(20, int(20 * max(0.0, 1.0 - exp_cv / 120.0))))
    s_creep = max(0, min(15, 15 - len(creep_rows[:5]) * 3))
    s_balance = max(0, min(10, int(10 * (1.0 - stats_out.get("gini_concentration", 0.5) * 0.5))))
    health_score = s_savings + s_debt + s_stability + s_creep + s_balance

    top3_r12 = cat_r12.most_common(3)
    potential_monthly_save = round(sum(v for _, v in top3_r12) * 0.20 / max(len(recent12), 1), 2)

    return {
        "health_score": health_score,
        "pillars": {
            "savings_rate": {"score": s_savings, "max": 30},
            "debt_ratio": {"score": s_debt, "max": 25},
            "stability": {"score": s_stability, "max": 20},
            "inflation_control": {"score": s_creep, "max": 15},
            "balance": {"score": s_balance, "max": 10},
        },
        "issues": issues,
        "wins": wins,
        "lifestyle_creep": creep_rows[:8],
        "potential_monthly_save": potential_monthly_save,
        "potential_annual_save": round(potential_monthly_save * 12, 2),
    }


def build_credit_card_health(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("card_health", lambda: _credit_card_health(engine))


def _credit_card_health(engine: BudgetEngine) -> dict[str, Any]:
    """Dynamically compute Credit Card health score, per-card scorecard, and red flags."""
    fm = engine.profile.format_money
    scaled = engine.profile.scaled
    cc_names = {name for name, info in engine.accounts.items() if info.is_credit}
    all_yms = sorted({t.ym for t in engine.transactions})
    recent_set = set(engine.complete_months()[-12:])
    latest_ym = all_yms[-1] if all_yms else ""

    cards_out = []
    total_cc_debt = total_r12_cc_spend = total_r12_cc_paid = max_single_peak = 0.0
    max_peak_card = max_peak_date = ""

    for name in sorted(cc_names):
        info = engine.accounts[name]
        txns = [t for t in engine.transactions if t.account == name]
        bal = info.signed_initial_balance
        min_bal, min_date = bal, info.opening_date
        all_spend = r12_spend = r12_paid = 0.0
        for t in txns:
            bal += t.amount
            if bal < min_bal:
                min_bal, min_date = bal, t.date_str
            if t.amount < 0:
                all_spend += abs(t.amount)
                if t.ym in recent_set: r12_spend += abs(t.amount)
            elif t.ym in recent_set:
                r12_paid += t.amount

        cur_debt, peak_debt = max(0.0, -info.signed_current_balance), max(0.0, -min_bal)
        total_cc_debt += cur_debt
        total_r12_cc_spend += r12_spend
        total_r12_cc_paid += r12_paid
        if peak_debt > max_single_peak:
            max_single_peak, max_peak_card, max_peak_date = peak_debt, name, min_date

        repay_pct = (r12_paid / r12_spend * 100.0) if r12_spend > 0 else 100.0
        cards_out.append({
            "name": name, "current_debt": round(cur_debt, 2), "peak_debt": round(peak_debt, 2),
            "peak_date": min_date, "r12_spend": round(r12_spend, 2), "r12_paid": round(r12_paid, 2),
            "repay_pct": round(min(100.0, repay_pct), 1), "all_time_spend": round(all_spend, 2),
            "tx_count": len(txns),
        })
    cards_out.sort(key=lambda c: (c["current_debt"], c["r12_spend"]), reverse=True)
    r12_total_op_exp = r12_cc_op_exp = r12_cc_loan_to = latest_cc_loan_to = r12_cc_fees_losses = 0.0
    r12_cc_cats: Counter[str] = Counter()
    leak_cc_gross: Counter[str] = Counter()
    leak_net_all: Counter[str] = Counter()

    for t in engine.transactions:
        is_cc = t.account in cc_names
        if t.ym in recent_set and t.kind not in ("transfer", "loan"):
            r12_total_op_exp += t.spend
            if is_cc:
                r12_cc_op_exp += t.spend
                r12_cc_cats[t.category] += t.spend
            if t.spend and engine.profile.has_tag(t.category, "leak"):
                leak_net_all[t.category] += t.spend
                if is_cc and t.amount < 0:
                    leak_cc_gross[t.category] += t.spend
        if is_cc and t.is_debt and t.amount < 0:
            if t.ym in recent_set: r12_cc_loan_to += t.spend
            if t.ym == latest_ym: latest_cc_loan_to += t.spend
    r12_cc_cats = +r12_cc_cats
    # A failed payment is often refunded to a different account, so cap card losses at the overall net loss.
    r12_cc_fees_losses = sum(max(0.0, min(g, leak_net_all[c])) for c, g in leak_cc_gross.items())

    liquid_assets = max(0.0, engine.get_account_balances()["totals"]["assets"])
    cc_share_pct = (r12_cc_op_exp / r12_total_op_exp * 100.0) if r12_total_op_exp > 0 else 0.0
    debt_to_cash_pct = (total_cc_debt / liquid_assets * 100.0) if liquid_assets > 0 else (100.0 if total_cc_debt > 0 else 0.0)
    active_r12 = [c for c in cards_out if c["r12_spend"] > 0]
    top_card_share = (active_r12[0]["r12_spend"] / total_r12_cc_spend * 100.0) if (active_r12 and total_r12_cc_spend > 0) else 0.0
    overall_repay = (total_r12_cc_paid / total_r12_cc_spend * 100.0) if total_r12_cc_spend > 0 else 100.0

    flags, strengths = [], []
    if overall_repay >= 98.0 and total_r12_cc_spend > 0:
        strengths.append(f"Paid off {overall_repay:.1f}% of {fm(total_r12_cc_spend)} charged over the last 12 months.")
    if total_cc_debt > 0 and debt_to_cash_pct >= 50.0:
        flags.append({"severity": "critical" if debt_to_cash_pct >= 90 else "high", "title": "Credit Debt vs. Liquid Cash Crunch",
            "finding": f"CC debt is {fm(total_cc_debt)} vs {fm(liquid_assets)} liquid cash ({debt_to_cash_pct:.0f}% of cash).",
            "fix": f"Build a {fm(scaled(100000))}+ cash buffer and never swipe more than your available bank balance."})
    if latest_cc_loan_to > scaled(5000) or r12_cc_loan_to > scaled(20000):
        flags.append({"severity": "high", "title": "Lending to Others on Credit Cards",
            "finding": f"{fm(latest_cc_loan_to)} in 'Loan To' during {latest_ym} ({fm(r12_cc_loan_to)} over last 12M) on credit cards.",
            "fix": "Stop putting others' loans on credit cards — it spikes credit utilization and risks your credit score."})
    if max_single_peak > scaled(100000):
        flags.append({"severity": "medium", "title": "High Peak Utilization Spikes",
            "finding": f"{max_peak_card} peaked at {fm(max_single_peak)} on {max_peak_date}.",
            "fix": "Pre-pay big purchases 2–3 days before statement generation so reported utilization stays < 30%."})
    if r12_cc_fees_losses > scaled(5000):
        flags.append({"severity": "high" if r12_cc_fees_losses > scaled(30000) else "medium", "title": "CC Fees & Payment Losses",
            "finding": f"{fm(r12_cc_fees_losses)} in CC transaction fees / payment losses (net of refunds) over the last 12 months.",
            "fix": "Move fee-bearing bills (e.g., LIC premiums) to zero-fee bank auto-debit and audit losses."})
    if top_card_share > 70.0 and len(cards_out) > 1:
        flags.append({"severity": "low", "title": "Heavy Spend Concentration on One Card",
            "finding": f"{active_r12[0]['name']} carries {top_card_share:.0f}% of 12M CC spend while other cards sit mostly idle.",
            "fix": "Spread large spends across cards to lower per-card utilization; keep oldest zero-fee cards open for credit age."})

    score = 100
    if debt_to_cash_pct >= 90: score -= 35
    elif debt_to_cash_pct >= 50: score -= 22
    if latest_cc_loan_to > scaled(5000) or r12_cc_loan_to > scaled(20000): score -= 18
    if r12_cc_fees_losses > scaled(30000): score -= 15
    elif r12_cc_fees_losses > scaled(5000): score -= 8
    if max_single_peak > scaled(150000): score -= 10
    if top_card_share > 75: score -= 7

    return {
        "score": max(0, min(100, score)),
        "summary": {
            "total_cc_debt": round(total_cc_debt, 2), "liquid_assets": round(liquid_assets, 2),
            "debt_to_cash_pct": round(debt_to_cash_pct, 1), "r12_cc_spend": round(total_r12_cc_spend, 2),
            "r12_cc_paid": round(total_r12_cc_paid, 2), "r12_repay_pct": round(min(100.0, overall_repay), 1),
            "cc_share_of_spend_pct": round(cc_share_pct, 1), "r12_cc_loan_to": round(r12_cc_loan_to, 2),
            "latest_cc_loan_to": round(latest_cc_loan_to, 2), "r12_cc_fees_losses": round(r12_cc_fees_losses, 2),
        },
        "cards": cards_out,
        "top_categories": [{"category": c, "amount": round(v, 2)} for c, v in r12_cc_cats.most_common(10)],
        "flags": flags, "strengths": strengths,
    }


def build_behavioral_intelligence(
    engine: BudgetEngine,
    year: int | None = None,
    month: int | None = None,
    account: str | None = None,
) -> dict[str, Any]:
    """Compute Debt Return Loyalty, Money Leaks, and Needs vs. Wants vs. Luxury audit."""
    profile = engine.profile
    fm = profile.format_money
    micro_cap = profile.scaled(500)
    lent: dict[str, float] = defaultdict(float)
    returned: dict[str, float] = defaultdict(float)
    loan_cnt: Counter[str] = Counter()
    # Debt Return Loyalty is always computed All-Time (respecting Account filter) so loans spanning months stay accurate
    for t in engine._filter_txns(account=account, exclude_transfers=False, exclude_loans=False):
        if not t.is_debt:
            continue
        person = t.counterparty
        loan_cnt[person] += 1
        if t.amount < 0:
            lent[person] += abs(t.amount)
        else:
            returned[person] += abs(t.amount)

    borrowers = []
    for p in set(lent.keys()) | set(returned.keys()):
        l_amt, r_amt = lent[p], returned[p]
        if l_amt < profile.scaled(5000):
            continue
        # Skip net lenders (people you borrowed from more than you lent to, e.g. Mother)
        if r_amt > l_amt * 1.15 and (r_amt - l_amt) > profile.scaled(10000):
            continue
        net_pending = max(0.0, l_amt - r_amt)
        rate = min(100.0, (r_amt / l_amt * 100.0)) if l_amt > 0 else 100.0
        status = (
            "Loyal (Settled)" if (rate >= 99.0 or net_pending <= profile.scaled(1000))
            else "Mostly Loyal" if rate >= 92.0
            else "Partial / Slow" if rate >= 75.0
            else "High Risk"
        )
        borrowers.append({
            "person": p, "lent": round(l_amt, 2), "returned": round(r_amt, 2),
            "net_pending": round(net_pending, 2), "return_rate": round(rate, 1),
            "status": status, "tx_count": loan_cnt[p], "counted": engine.debt_hint(p),
        })

    most_loyal = sorted([b for b in borrowers if b["status"] == "Loyal (Settled)"], key=lambda x: x["lent"], reverse=True)[:10]
    highest_pending = sorted([b for b in borrowers if b["net_pending"] > profile.scaled(1000)], key=lambda x: x["net_pending"], reverse=True)[:10]

    def bucket_of(cat: str, pillar: str) -> str:
        if profile.has_tag(cat, "leak"): return "Pure Money Leaks"
        if pillar == "Savings": return "Wealth & Assets"
        if profile.has_tag(cat, "obligation"): return "Debt & Major Obligations"
        if profile.has_tag(cat, "religious"): return "Giving & Spiritual"
        if pillar in ("Luxury", "Wants"): return "Luxury & Discretionary"
        return "Essential Needs & Family"

    r12_set = set(engine.complete_months()[-12:])
    use_custom_scope = (year is not None) or (month is not None)
    scoped = engine._filter_txns(year=year, month=month, account=account, exclude_transfers=True, exclude_loans=True)
    r12_buckets: Counter[str] = Counter()
    r12_luxury_cats: Counter[str] = Counter()
    r12_leak_cats: Counter[str] = Counter()
    r12_inc = r12_micro = 0.0
    bucket_cache: dict[str, str] = {}

    for t in scoped:
        if not use_custom_scope and t.ym not in r12_set:
            continue
        r12_inc += t.earned
        v = t.spend
        if v == 0:
            continue
        if t.category not in bucket_cache:
            bucket_cache[t.category] = bucket_of(t.category, t.pillar)
        b = bucket_cache[t.category]
        r12_buckets[b] += v
        if b == "Luxury & Discretionary": r12_luxury_cats[t.category] += v
        elif b == "Pure Money Leaks": r12_leak_cats[t.category] += v
        if 0 < v <= micro_cap: r12_micro += v
    r12_buckets, r12_luxury_cats, r12_leak_cats = +r12_buckets, +r12_luxury_cats, +r12_leak_cats

    r12_tot = sum(r12_buckets.values()) or 1.0
    lux_r12 = r12_buckets["Luxury & Discretionary"]
    lux_pct_spend = round(lux_r12 / r12_tot * 100.0, 1)
    lux_pct_inc = round((lux_r12 / r12_inc * 100.0) if r12_inc > 0 else 0.0, 1)

    if lux_pct_inc <= 15.0:
        lux_verdict = f"NO — Luxury is NOT your main drain. Discretionary/luxury spend is {lux_pct_inc}% of income ({fm(lux_r12)}/yr). Your real money drains are unreturned personal loans, debt/family obligations, and payment losses."
    elif lux_pct_inc <= 25.0:
        lux_verdict = f"MODERATE — Luxury/discretionary spend is {lux_pct_inc}% of income ({fm(lux_r12)}/yr). Trimming 20% here saves {fm(lux_r12*0.2/12)}/month."
    else:
        lux_verdict = f"YES — Luxury/discretionary spend is high at {lux_pct_inc}% of income ({fm(lux_r12)}/yr). Cutting top discretionary categories will directly boost savings."

    month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    if year is not None and month is not None:
        scope_label = f"{year} · {month_names[month]}"
    elif year is not None:
        scope_label = f"Year {year}"
    elif month is not None:
        scope_label = f"All {month_names[month]} Months"
    else:
        scope_label = "Last 12 Complete Months"

    unreturned_tot = sum(b["net_pending"] for b in highest_pending)
    leaks = [
        {"id": "unreturned_loans", "source": "Unreturned Personal Loans (All-Time Pending)", "amount": round(unreturned_tot, 2),
         "detail": ", ".join(f"{b['person']} ({fm(b['net_pending'])})" for b in highest_pending[:3]) or "None"},
        {"id": "fees_losses", "source": f"Pure Losses & Fees, Net of Refunds ({scope_label})", "amount": round(r12_buckets["Pure Money Leaks"], 2),
         "detail": ", ".join(f"{c} ({fm(v)})" for c, v in r12_leak_cats.most_common(3)) or "None"},
        {"id": "micro_spend", "source": f"Micro-Spend Leakage ≤{fm(micro_cap)} ({scope_label})", "amount": round(r12_micro, 2),
         "detail": "Frequent small daily purchases (snacks, rides, impulse spends)"},
        {"id": "luxury", "source": f"Luxury & Discretionary ({scope_label})", "amount": round(lux_r12, 2),
         "detail": ", ".join(f"{c} ({fm(v)})" for c, v in r12_luxury_cats.most_common(3)) or "None"},
    ]

    return {
        "scope_label": scope_label,
        "debt_loyalty": {"most_loyal": most_loyal, "highest_pending": highest_pending, "total_pending_top": round(unreturned_tot, 2)},
        "money_leaks": leaks,
        "luxury_audit": {
            "r12_total_spend": round(r12_tot, 2), "r12_income": round(r12_inc, 2),
            "luxury_r12": round(lux_r12, 2), "luxury_pct_spend": lux_pct_spend,
            "luxury_pct_income": lux_pct_inc, "verdict": lux_verdict,
            "buckets_r12": [{"bucket": k, "amount": round(v, 2), "pct": round(v / r12_tot * 100.0, 1)} for k, v in r12_buckets.most_common()],
            "top_luxury_categories": [{"category": c, "amount": round(v, 2)} for c, v in r12_luxury_cats.most_common(8)],
        },
    }


def run_ml_analysis(
    engine: BudgetEngine,
    horizon: int = 12,
    account: str | None = None,
    exclude_transfers: bool = True,
    exclude_loans: bool = True,
    expense_delta_pct: float = 0.0,
    income_delta_pct: float = 0.0,
    robust_outliers: bool = True,
) -> dict[str, Any]:
    horizon = max(3, min(36, horizon))
    ov = engine.get_overview_and_cashflow(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    cf = ov["cashflow"]
    if len(cf) < 4 or not build_forecast(engine, account, exclude_transfers, exclude_loans, robust_outliers).get("available"):
        return {"error": "Not enough monthly history for ML analysis on this account."}

    complete = set(engine.complete_months([c["ym"] for c in cf]))
    train = [c for c in cf if c["ym"] in complete]
    txns = engine._filter_txns(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    balances_totals = engine.net_worth_totals(account)

    forecast_pack = _build_forecast_and_mc(
        engine, train, account, exclude_transfers, exclude_loans, horizon, expense_delta_pct, income_delta_pct, robust_outliers
    )
    clusters = _build_clusters(train, txns, engine.profile.is_financing, min_total=engine.profile.scaled(500))
    stats_out = _build_correlations_and_stats(train, txns)
    diagnostics = _build_diagnostics(engine, train, txns, balances_totals, stats_out)
    credit_health = build_credit_card_health(engine)
    behavioral = build_behavioral_intelligence(engine)

    return {
        "forecast": forecast_pack,
        "clusters": clusters,
        "stats": stats_out,
        "diagnostics": diagnostics,
        "credit_health": credit_health,
        "behavioral": behavioral,
    }


