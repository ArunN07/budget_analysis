"""Machine Learning (Holt-Winters, Monte Carlo, K-Means++), statistical analysis,
and actionable 'Where You Are Going Wrong' financial diagnostics."""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.analytics import BudgetEngine


def _quantile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _winsorize_mad(vals: list[float], k: float = 3.2) -> tuple[list[float], float]:
    """Cap extreme one-off spikes (e.g. property purchases) using Median + k*MAD."""
    if len(vals) < 6:
        return list(vals), max(vals) if vals else 0.0
    med = statistics.median(vals)
    mad = statistics.median([abs(v - med) for v in vals]) or (statistics.pstdev(vals) * 0.6745) or 1.0
    cap = med + k * 1.4826 * mad
    return [min(v, cap) for v in vals], cap


def _holt_winters_fit_predict(
    series: list[float],
    horizon: int,
    alpha: float,
    beta: float,
    gamma: float,
    phi: float,
    season_len: int = 12,
) -> tuple[list[float], list[float]]:
    n = len(series)
    if n < 4:
        avg = sum(series) / max(n, 1)
        return [avg] * n, [avg] * horizon

    use_season = n >= season_len * 2
    s_len = season_len if use_season else 1
    if use_season:
        first_avg = sum(series[:s_len]) / s_len
        seasonals = [series[i] - first_avg for i in range(s_len)]
        level = first_avg
        trend = (sum(series[s_len : 2 * s_len]) / s_len - first_avg) / s_len
    else:
        seasonals = [0.0]
        level = series[0]
        trend = (series[-1] - series[0]) / max(n - 1, 1)

    fitted: list[float] = []
    for t in range(n):
        s_prev = seasonals[t % s_len] if use_season else 0.0
        fitted.append(max(0.0, level + phi * trend + s_prev))
        val = series[t]
        last_level = level
        level = alpha * (val - s_prev) + (1.0 - alpha) * (level + phi * trend)
        trend = beta * (level - last_level) + (1.0 - beta) * phi * trend
        if use_season:
            seasonals[t % s_len] = gamma * (val - level) + (1.0 - gamma) * s_prev

    forecast: list[float] = []
    cum_phi = 0.0
    for h in range(1, horizon + 1):
        cum_phi += phi ** h
        s_val = seasonals[(n + h - 1) % s_len] if use_season else 0.0
        forecast.append(max(0.0, level + cum_phi * trend + s_val))
    return fitted, forecast


def _auto_holt_winters(series: list[float], horizon: int) -> dict[str, Any]:
    """Grid-search Holt-Winters parameters minimizing 6-month walk-forward backtest RMSE."""
    n = len(series)
    test_len = min(6, max(1, n // 5)) if n >= 10 else 0
    train = series[:-test_len] if test_len > 0 else series
    test = series[-test_len:] if test_len > 0 else []

    best_params = (0.3, 0.1, 0.2, 0.85)
    best_rmse = float("inf")
    best_mape = 0.0

    for alpha in (0.15, 0.3, 0.5):
        for beta in (0.05, 0.15):
            for gamma in (0.1, 0.25):
                for phi in (0.8, 0.92):
                    if test_len > 0:
                        _, preds = _holt_winters_fit_predict(train, test_len, alpha, beta, gamma, phi)
                        errs = [a - p for a, p in zip(test, preds)]
                        rmse = math.sqrt(sum(e * e for e in errs) / len(errs))
                        mt = [abs(a - p) / a for a, p in zip(test, preds) if a > 1.0]
                        mape = (sum(mt) / len(mt) * 100.0) if mt else 0.0
                    else:
                        fitted, _ = _holt_winters_fit_predict(series, 1, alpha, beta, gamma, phi)
                        errs = [a - p for a, p in zip(series, fitted)]
                        rmse = math.sqrt(sum(e * e for e in errs) / max(len(errs), 1))
                        mape = 0.0
                    if rmse < best_rmse:
                        best_rmse, best_mape, best_params = rmse, mape, (alpha, beta, gamma, phi)

    alpha, beta, gamma, phi = best_params
    fitted, forecast = _holt_winters_fit_predict(series, horizon, alpha, beta, gamma, phi)
    residuals = [a - p for a, p in zip(series, fitted)]
    return {
        "fitted": fitted,
        "forecast": forecast,
        "residuals": residuals,
        "rmse": round(best_rmse, 2),
        "mape": round(best_mape, 1),
        "params": {"alpha": alpha, "beta": beta, "gamma": gamma, "phi": phi},
    }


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
    train: list[dict[str, Any]],
    current_nw: float,
    horizon: int,
    expense_delta_pct: float,
    income_delta_pct: float,
    robust_outliers: bool = True,
) -> dict[str, Any]:
    window = train[-48:] if len(train) > 48 else train
    yms = [c["ym"] for c in window]
    raw_inc = [c["income"] for c in window]
    raw_exp = [c["expense"] for c in window]

    if robust_outliers:
        inc_in, inc_cap = _winsorize_mad(raw_inc, k=3.2)
        exp_in, exp_cap = _winsorize_mad(raw_exp, k=3.2)
    else:
        inc_in, inc_cap = raw_inc, max(raw_inc) if raw_inc else 0.0
        exp_in, exp_cap = raw_exp, max(raw_exp) if raw_exp else 0.0

    hw_inc = _auto_holt_winters(inc_in, horizon)
    hw_exp = _auto_holt_winters(exp_in, horizon)

    inc_mult = 1.0 + income_delta_pct / 100.0
    exp_mult = 1.0 + expense_delta_pct / 100.0

    # 500-path bootstrap Monte Carlo simulation using empirical residuals
    rng = random.Random(2026)
    inc_res = hw_inc["residuals"][-24:] or [0.0]
    exp_res = hw_exp["residuals"][-24:] or [0.0]
    n_paths = 500
    mc_exp: list[list[float]] = [[] for _ in range(horizon)]
    mc_nw: list[list[float]] = [[] for _ in range(horizon)]
    pos_savings_paths = 0

    for _ in range(n_paths):
        nw = current_nw
        cum_net = 0.0
        for h in range(horizon):
            s_inc = max(0.0, (hw_inc["forecast"][h] + rng.choice(inc_res)) * inc_mult)
            s_exp = max(0.0, (hw_exp["forecast"][h] + rng.choice(exp_res)) * exp_mult)
            net = s_inc - s_exp
            nw += net
            cum_net += net
            mc_exp[h].append(s_exp)
            mc_nw[h].append(nw)
        if cum_net > 0:
            pos_savings_paths += 1

    last_yr, last_mo = map(int, yms[-1].split("-"))
    forecast_rows = []
    for h in range(horizon):
        mo_idx = last_mo + h + 1
        yr = last_yr + (mo_idx - 1) // 12
        mo = ((mo_idx - 1) % 12) + 1
        se = sorted(mc_exp[h])
        snw = sorted(mc_nw[h])
        inc_pt = round(hw_inc["forecast"][h] * inc_mult, 2)
        exp_pt = round(hw_exp["forecast"][h] * exp_mult, 2)
        forecast_rows.append(
            {
                "ym": f"{yr:04d}-{mo:02d}",
                "income": inc_pt,
                "expense": exp_pt,
                "expense_p10": round(_quantile(se, 0.10), 2),
                "expense_p50": round(_quantile(se, 0.50), 2),
                "expense_p90": round(_quantile(se, 0.90), 2),
                "net": round(inc_pt - exp_pt, 2),
                "nw_p10": round(_quantile(snw, 0.10), 2),
                "nw_p50": round(_quantile(snw, 0.50), 2),
                "nw_p90": round(_quantile(snw, 0.90), 2),
            }
        )

    history_rows = [
        {
            "ym": window[i]["ym"],
            "income": window[i]["income"],
            "expense": window[i]["expense"],
            "fitted_expense": round(hw_exp["fitted"][i], 2),
            "net_worth": window[i]["net_worth"],
        }
        for i in range(max(0, len(window) - 24), len(window))
    ]

    return {
        "history": history_rows,
        "forecast": forecast_rows,
        "model_metrics": {
            "expense_mape": hw_exp["mape"],
            "expense_rmse": hw_exp["rmse"],
            "income_mape": hw_inc["mape"],
            "outlier_cap": round(exp_cap, 2),
            "robust_outliers": robust_outliers,
            "prob_positive_savings": round(pos_savings_paths / n_paths * 100.0, 1),
            "projected_income": round(sum(r["income"] for r in forecast_rows), 2),
            "projected_expense": round(sum(r["expense"] for r in forecast_rows), 2),
            "projected_net": round(sum(r["net"] for r in forecast_rows), 2),
            "projected_nw_p50": forecast_rows[-1]["nw_p50"] if forecast_rows else current_nw,
            "projected_nw_p10": forecast_rows[-1]["nw_p10"] if forecast_rows else current_nw,
            "projected_nw_p90": forecast_rows[-1]["nw_p90"] if forecast_rows else current_nw,
        },
    }


def _build_clusters(
    train: list[dict[str, Any]], txns: list[Any]
) -> dict[str, Any]:
    # 1) Monthly Spending Regime Clustering (K=4)
    month_pts = []
    for c in train:
        inc, exp = c["income"], c["expense"]
        sr = ((inc - exp) / inc * 100.0) if inc > 0 else -100.0
        month_pts.append([exp, inc, max(-100.0, min(100.0, sr)), float(c["count"])])

    m_labels, m_centroids = _kmeans_pp(month_pts, k=min(4, len(month_pts)), seed=42)
    # Order clusters by average expense so labels are always meaningful
    order = sorted(range(len(m_centroids)), key=lambda i: m_centroids[i][0])
    names_4 = ["Disciplined / Lean", "Balanced Normal", "High Lifestyle Spend", "Major Outflow / Spike"]
    colors_4 = ["#10b981", "#38bdf8", "#f59e0b", "#f43f5e"]
    rank_map = {orig: idx for idx, orig in enumerate(order)}

    month_clusters = []
    cluster_counts: Counter[int] = Counter()
    for c, lbl in zip(train, m_labels):
        rk = rank_map[lbl]
        cluster_counts[rk] += 1
        sr = ((c["income"] - c["expense"]) / c["income"] * 100.0) if c["income"] > 0 else 0.0
        month_clusters.append(
            {
                "ym": c["ym"],
                "income": c["income"],
                "expense": c["expense"],
                "net": c["net"],
                "savings_rate": round(sr, 1),
                "count": c["count"],
                "cluster": rk,
                "cluster_name": names_4[rk % len(names_4)],
                "color": colors_4[rk % len(colors_4)],
            }
        )

    month_summary = [
        {
            "cluster": rk,
            "name": names_4[rk % len(names_4)],
            "color": colors_4[rk % len(colors_4)],
            "months": cluster_counts[rk],
            "avg_expense": round(m_centroids[orig][0], 2),
            "avg_income": round(m_centroids[orig][1], 2),
            "avg_savings_rate": round(m_centroids[orig][2], 1),
        }
        for rk, orig in enumerate(order)
    ]

    # 2) Category Behavior Clustering (K=4): [avg_monthly_spend, cv_volatility, months_active, tx_freq]
    cat_monthly: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    cat_tx_cnt: Counter[str] = Counter()
    for t in txns:
        if t.amount < 0:
            cat_monthly[t.category][t.ym] += abs(t.amount)
            cat_tx_cnt[t.category] += 1

    cat_rows_raw = []
    for cat, ym_map in cat_monthly.items():
        vals = list(ym_map.values())
        total = sum(vals)
        if total < 500 or len(vals) < 2:
            continue
        avg_m = total / len(vals)
        std_m = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        cv = (std_m / avg_m * 100.0) if avg_m > 0 else 0.0
        cat_rows_raw.append((cat, total, avg_m, cv, len(vals), cat_tx_cnt[cat]))

    cat_rows_raw.sort(key=lambda x: x[1], reverse=True)
    cat_rows_raw = cat_rows_raw[:35]
    cat_pts = [[math.log1p(r[2]), r[3], float(r[4]), math.log1p(r[5])] for r in cat_rows_raw]
    c_labels, c_centroids = _kmeans_pp(cat_pts, k=min(4, len(cat_pts)), seed=7)

    # Label each category cluster by volatility (CV) & frequency
    cat_cluster_names: dict[int, tuple[str, str]] = {}
    if c_centroids:
        by_cv = sorted(range(len(c_centroids)), key=lambda i: c_centroids[i][1])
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
        "months": month_clusters,
        "month_summary": month_summary,
        "categories": category_clusters,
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
        if t.amount < 0:
            cat_totals[t.category] += abs(t.amount)
            cat_ym[t.category][t.ym] += abs(t.amount)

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

    recent12 = train[-12:] if len(train) >= 12 else train
    prior12 = train[-24:-12] if len(train) >= 24 else []
    r12_inc = sum(c["income"] for c in recent12)
    r12_exp = sum(c["expense"] for c in recent12)
    r12_net = r12_inc - r12_exp
    r12_sr = (r12_net / r12_inc * 100.0) if r12_inc > 0 else 0.0

    if r12_sr < 15.0:
        need = max(0.0, (0.20 * r12_inc - r12_net) / max(len(recent12), 1))
        issues.append({
            "severity": "critical" if r12_sr < 0 else "high",
            "title": "Low / Negative Recent Savings Rate",
            "finding": f"Last {len(recent12)} complete months: {r12_sr:.1f}% savings rate (Income ₹{r12_inc:,.0f} vs Expense ₹{r12_exp:,.0f}).",
            "fix": f"Trim ₹{need:,.0f}/month from variable categories to reach a 20% savings rate.",
        })
    else:
        wins.append(f"Healthy 12-month savings rate of {r12_sr:.1f}% (₹{r12_net:,.0f} saved).")

    assets = balances_totals.get("assets", 0.0)
    debt = abs(balances_totals.get("liabilities", 0.0))
    if debt > 0 and debt >= assets * 0.5:
        issues.append({
            "severity": "critical" if debt > assets else "high",
            "title": "Credit Card Debt Exceeds Safe Cash Buffer",
            "finding": f"Credit card debt is ₹{debt:,.0f} vs ₹{assets:,.0f} in liquid accounts (Net Worth: ₹{assets - debt:,.0f}).",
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
        if t.amount >= 0:
            continue
        a = abs(t.amount)
        if t.ym in r12_yms:
            cat_r12[t.category] += a
            if a <= 500:
                micro_total += a
                micro_count += 1
            (wkend_amts if t.weekday >= 5 else wkday_amts).append(a)
        elif t.ym in p12_yms:
            cat_p12[t.category] += a

    creep_rows = []
    for cat, cur_v in cat_r12.most_common(25):
        prev_v = cat_p12.get(cat, 0.0)
        if prev_v >= 5000 and cur_v > prev_v * 1.20:
            delta = cur_v - prev_v
            creep_rows.append({
                "category": cat, "prior_12m": round(prev_v, 2), "recent_12m": round(cur_v, 2),
                "delta": round(delta, 2), "pct_increase": round(delta / prev_v * 100.0, 1),
            })
    creep_rows.sort(key=lambda r: r["delta"], reverse=True)
    if creep_rows:
        top_c = creep_rows[:3]
        names = ", ".join(f"{r['category']} (+{r['pct_increase']:.0f}%)" for r in top_c)
        tot_delta = sum(r["delta"] for r in top_c)
        issues.append({
            "severity": "high",
            "title": "Lifestyle Creep Detected (12M vs Prior 12M)",
            "finding": f"Fastest-growing expenses: {names} — adding ₹{tot_delta:,.0f}/year (₹{tot_delta/12:,.0f}/mo).",
            "fix": f"Trimming 20% from these 3 categories saves ₹{tot_delta*0.2/12:,.0f}/month (₹{tot_delta*0.2:,.0f}/year).",
        })

    if micro_total > 30000:
        issues.append({
            "severity": "medium",
            "title": "Micro-Spend Leakage (Transactions ≤ ₹500)",
            "finding": f"{micro_count:,} small transactions (≤ ₹500) totaled ₹{micro_total:,.0f} in the last 12 months (₹{micro_total/12:,.0f}/mo).",
            "fix": "Set a weekly UPI/cash cap for snacks, rides, and small impulse purchases.",
        })

    exp_cv = stats_out.get("expense_dist", {}).get("cv", 0.0)
    if exp_cv > 55.0:
        issues.append({
            "severity": "medium",
            "title": "High Month-to-Month Spending Volatility",
            "finding": f"Monthly expense CV is {exp_cv:.1f}% (Median ₹{stats_out['expense_dist'].get('median', 0):,.0f} vs P90 ₹{stats_out['expense_dist'].get('p90', 0):,.0f}).",
            "fix": "Automate a monthly sinking fund for trips, insurance, and big purchases to smooth cash flow.",
        })

    if wkend_amts and wkday_amts:
        avg_we = sum(wkend_amts) / len(wkend_amts)
        avg_wd = sum(wkday_amts) / len(wkday_amts)
        if avg_we > avg_wd * 1.25:
            issues.append({
                "severity": "low",
                "title": "Weekend Spending Surge",
                "finding": f"Avg weekend transaction (₹{avg_we:,.0f}) is {((avg_we / avg_wd) - 1) * 100:.0f}% higher than weekdays (₹{avg_wd:,.0f}).",
                "fix": "Pre-plan weekend dining and outing budgets before Friday evening.",
            })

    loan_to = sum(abs(t.amount) for t in engine.transactions if t.category.lower() == "loan to")
    loan_from = sum(abs(t.amount) for t in engine.transactions if t.category.lower() == "loan from")
    net_loan = loan_to - loan_from
    if abs(net_loan) > 50000:
        issues.append({
            "severity": "medium",
            "title": "Large Unsettled Personal Loans Balance",
            "finding": f"All-time Loan To (₹{loan_to:,.0f}) minus Loan From (₹{loan_from:,.0f}) leaves a net gap of ₹{net_loan:,.0f}.",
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
    """Dynamically compute Credit Card health score, per-card scorecard, and red flags."""
    cc_names = {name for name, info in engine.accounts.items() if info.is_credit}
    all_yms = sorted({t.ym for t in engine.transactions})
    recent_yms = all_yms[-13:-1] if len(all_yms) > 13 else all_yms
    recent_set = set(recent_yms)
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

        cur_debt, peak_debt = max(0.0, -bal), max(0.0, -min_bal)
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
    fee_kw = ("transaction fee", "late fee", "interest", "finance charge", "internet payment loses", "penalty")

    for t in engine.transactions:
        if t.amount >= 0:
            continue
        val, is_cc = abs(t.amount), (t.account in cc_names)
        if t.ym in recent_set and t.kind not in ("transfer", "loan"):
            r12_total_op_exp += val
            if is_cc:
                r12_cc_op_exp += val
                r12_cc_cats[t.category] += val
        if is_cc:
            cat_l = t.category.lower()
            if cat_l == "loan to":
                if t.ym in recent_set: r12_cc_loan_to += val
                if t.ym == latest_ym: latest_cc_loan_to += val
            if t.ym in recent_set and any(k in cat_l for k in fee_kw):
                r12_cc_fees_losses += val

    liquid_assets = max(0.0, engine.get_account_balances()["totals"]["assets"])
    cc_share_pct = (r12_cc_op_exp / r12_total_op_exp * 100.0) if r12_total_op_exp > 0 else 0.0
    debt_to_cash_pct = (total_cc_debt / liquid_assets * 100.0) if liquid_assets > 0 else (100.0 if total_cc_debt > 0 else 0.0)
    active_r12 = [c for c in cards_out if c["r12_spend"] > 0]
    top_card_share = (active_r12[0]["r12_spend"] / total_r12_cc_spend * 100.0) if (active_r12 and total_r12_cc_spend > 0) else 0.0
    overall_repay = (total_r12_cc_paid / total_r12_cc_spend * 100.0) if total_r12_cc_spend > 0 else 100.0

    flags, strengths = [], []
    if overall_repay >= 98.0 and total_r12_cc_spend > 0:
        strengths.append(f"Paid off {overall_repay:.1f}% of ₹{total_r12_cc_spend:,.0f} charged over the last 12 months.")
    if total_cc_debt > 0 and debt_to_cash_pct >= 50.0:
        flags.append({"severity": "critical" if debt_to_cash_pct >= 90 else "high", "title": "Credit Debt vs. Liquid Cash Crunch",
            "finding": f"CC debt is ₹{total_cc_debt:,.0f} vs ₹{liquid_assets:,.0f} liquid cash ({debt_to_cash_pct:.0f}% of cash).",
            "fix": "Build a ₹1,00,000+ cash buffer and never swipe more than your available bank balance."})
    if latest_cc_loan_to > 5000 or r12_cc_loan_to > 20000:
        flags.append({"severity": "high", "title": "Lending to Others on Credit Cards",
            "finding": f"₹{latest_cc_loan_to:,.0f} in 'Loan To' during {latest_ym} (₹{r12_cc_loan_to:,.0f} over last 12M) on credit cards.",
            "fix": "Stop putting others' loans on credit cards — it spikes CIBIL utilization and risks your credit score."})
    if max_single_peak > 100000:
        flags.append({"severity": "medium", "title": "High Peak Utilization Spikes",
            "finding": f"{max_peak_card} peaked at ₹{max_single_peak:,.0f} on {max_peak_date}.",
            "fix": "Pre-pay big purchases 2–3 days before statement generation so reported utilization stays < 30%."})
    if r12_cc_fees_losses > 5000:
        flags.append({"severity": "high" if r12_cc_fees_losses > 30000 else "medium", "title": "CC Fees & Payment Losses",
            "finding": f"₹{r12_cc_fees_losses:,.0f} in CC transaction fees / payment losses over the last 12 months.",
            "fix": "Move fee-bearing bills (e.g., LIC premiums) to zero-fee UPI/NetBanking auto-debit and audit losses."})
    if top_card_share > 70.0 and len(cards_out) > 1:
        flags.append({"severity": "low", "title": "Heavy Spend Concentration on One Card",
            "finding": f"{active_r12[0]['name']} carries {top_card_share:.0f}% of 12M CC spend while older cards sit at ₹0.",
            "fix": "Spread large spends across cards to lower per-card utilization; keep oldest zero-fee cards open for credit age."})

    score = 100
    if debt_to_cash_pct >= 90: score -= 35
    elif debt_to_cash_pct >= 50: score -= 22
    if latest_cc_loan_to > 5000 or r12_cc_loan_to > 20000: score -= 18
    if r12_cc_fees_losses > 30000: score -= 15
    elif r12_cc_fees_losses > 5000: score -= 8
    if max_single_peak > 150000: score -= 10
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
    lent: dict[str, float] = defaultdict(float)
    returned: dict[str, float] = defaultdict(float)
    loan_cnt: Counter[str] = Counter()
    # Debt Return Loyalty is always computed All-Time (respecting Account filter) so loans spanning months stay accurate
    for t in engine._filter_txns(account=account, exclude_transfers=False, exclude_loans=False):
        cl = t.category.lower()
        if cl not in ("loan to", "loan from"):
            continue
        person = t.payee if t.payee != "(No Payee)" else t.description
        loan_cnt[person] += 1
        if t.amount < 0:
            lent[person] += abs(t.amount)
        else:
            returned[person] += abs(t.amount)

    borrowers = []
    for p in set(lent.keys()) | set(returned.keys()):
        l_amt, r_amt = lent[p], returned[p]
        if l_amt < 5000:
            continue
        # Skip net lenders (people you borrowed from more than you lent to, e.g. Mother)
        if r_amt > l_amt * 1.15 and (r_amt - l_amt) > 10000:
            continue
        net_pending = max(0.0, l_amt - r_amt)
        rate = min(100.0, (r_amt / l_amt * 100.0)) if l_amt > 0 else 100.0
        status = (
            "Loyal (Settled)" if (rate >= 99.0 or net_pending <= 1000)
            else "Mostly Loyal" if rate >= 92.0
            else "Partial / Slow" if rate >= 75.0
            else "High Risk"
        )
        borrowers.append({
            "person": p, "lent": round(l_amt, 2), "returned": round(r_amt, 2),
            "net_pending": round(net_pending, 2), "return_rate": round(rate, 1),
            "status": status, "tx_count": loan_cnt[p],
        })

    most_loyal = sorted([b for b in borrowers if b["status"] == "Loyal (Settled)"], key=lambda x: x["lent"], reverse=True)[:10]
    highest_pending = sorted([b for b in borrowers if b["net_pending"] > 1000], key=lambda x: x["net_pending"], reverse=True)[:10]
    wealth_kw = ("investment", "chit", "ornament", "father's business", "gold", "saving", "mutual", "stock", "lic")
    oblig_kw = ("loan", "divorce", "marriage", "tax", "emi")
    luxury_kw = ("trip", "shopping", "gadget", "personal expense", "gift", "outside food", "movie", "entertainment", "party", "dining", "vacation", "hotel", "pilgrimage")
    leak_kw = ("internet payment loses", "transaction fee", "late fee", "penalty", "fine", "interest", "bank charge")

    def bucket_of(cat: str) -> str:
        c = cat.lower()
        if any(k in c for k in leak_kw): return "Pure Money Leaks"
        if any(k in c for k in wealth_kw): return "Wealth & Assets"
        if any(k in c for k in oblig_kw): return "Debt & Major Obligations"
        if any(k in c for k in luxury_kw): return "Luxury & Discretionary"
        return "Essential Needs & Family"

    all_yms = sorted({t.ym for t in engine.transactions})
    r12_set = set(all_yms[-13:-1] if len(all_yms) > 13 else all_yms)
    use_custom_scope = (year is not None) or (month is not None)
    scoped = engine._filter_txns(year=year, month=month, account=account, exclude_transfers=True, exclude_loans=True)
    r12_buckets: Counter[str] = Counter()
    r12_luxury_cats: Counter[str] = Counter()
    r12_leak_cats: Counter[str] = Counter()
    r12_inc = r12_micro = 0.0

    for t in scoped:
        if not use_custom_scope and t.ym not in r12_set:
            continue
        if t.amount > 0:
            r12_inc += t.amount
            continue
        v = abs(t.amount)
        b = bucket_of(t.category)
        r12_buckets[b] += v
        if b == "Luxury & Discretionary": r12_luxury_cats[t.category] += v
        elif b == "Pure Money Leaks": r12_leak_cats[t.category] += v
        if v <= 500: r12_micro += v

    r12_tot = sum(r12_buckets.values()) or 1.0
    lux_r12 = r12_buckets["Luxury & Discretionary"]
    lux_pct_spend = round(lux_r12 / r12_tot * 100.0, 1)
    lux_pct_inc = round((lux_r12 / r12_inc * 100.0) if r12_inc > 0 else 0.0, 1)

    if lux_pct_inc <= 15.0:
        lux_verdict = f"NO — Luxury is NOT your main drain. Discretionary/luxury spend is {lux_pct_inc}% of income (₹{lux_r12:,.0f}/yr). Your real money drains are unreturned personal loans, debt/family obligations, and payment losses."
    elif lux_pct_inc <= 25.0:
        lux_verdict = f"MODERATE — Luxury/discretionary spend is {lux_pct_inc}% of income (₹{lux_r12:,.0f}/yr). Trimming 20% here saves ₹{lux_r12*0.2/12:,.0f}/month."
    else:
        lux_verdict = f"YES — Luxury/discretionary spend is high at {lux_pct_inc}% of income (₹{lux_r12:,.0f}/yr). Cutting top discretionary categories will directly boost savings."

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
        {"source": "Unreturned Personal Loans (All-Time Pending)", "amount": round(unreturned_tot, 2),
         "detail": ", ".join(f"{b['person']} (₹{b['net_pending']:,.0f})" for b in highest_pending[:3]) or "None"},
        {"source": f"Pure Losses & Fees ({scope_label})", "amount": round(r12_buckets["Pure Money Leaks"], 2),
         "detail": ", ".join(f"{c} (₹{v:,.0f})" for c, v in r12_leak_cats.most_common(3)) or "None"},
        {"source": f"Micro-Spend Leakage ≤₹500 ({scope_label})", "amount": round(r12_micro, 2),
         "detail": "Frequent small daily purchases (snacks, rides, impulse spends)"},
        {"source": f"Luxury & Discretionary ({scope_label})", "amount": round(lux_r12, 2),
         "detail": ", ".join(f"{c} (₹{v:,.0f})" for c, v in r12_luxury_cats.most_common(3)) or "None"},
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
    if len(cf) < 4:
        return {"error": "Not enough monthly history for ML analysis on this account."}

    med_cnt = statistics.median([c["count"] for c in cf[-12:]])
    train = cf[:-1] if cf[-1]["count"] < med_cnt * 0.65 else cf
    txns = engine._filter_txns(
        account=account, exclude_transfers=exclude_transfers, exclude_loans=exclude_loans
    )
    balances_totals = engine.get_account_balances()["totals"]

    forecast_pack = _build_forecast_and_mc(
        train=train,
        current_nw=balances_totals["computed_net_worth"],
        horizon=horizon,
        expense_delta_pct=expense_delta_pct,
        income_delta_pct=income_delta_pct,
        robust_outliers=robust_outliers,
    )
    clusters = _build_clusters(train, txns)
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


