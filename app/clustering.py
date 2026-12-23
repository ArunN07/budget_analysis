"""Clustering with a data-driven number of groups (silhouette) for months, categories, and payees."""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from typing import Any

from app.analytics import BudgetEngine


def standardize(rows: list[list[float]]) -> list[list[float]]:
    cols = list(zip(*rows))
    stats = [(statistics.fmean(c), statistics.pstdev(c) or 1.0) for c in cols]
    return [[(v - m) / s for v, (m, s) in zip(r, stats)] for r in rows]


def _d2(a: list[float], b: list[float]) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def kmeans(rows: list[list[float]], k: int, starts: int = 8, seed: int = 5) -> tuple[list[int], float]:
    """Best of several k-means++ runs on standardized rows. Returns (labels, inertia)."""
    rng = random.Random(seed)
    best: tuple[list[int], float] = ([0] * len(rows), math.inf)
    for _ in range(starts):
        centers = [rng.choice(rows)]
        while len(centers) < k:
            dist = [min(_d2(r, c) for c in centers) for r in rows]
            centers.append(rng.choices(rows, weights=dist)[0] if sum(dist) > 0 else rng.choice(rows))
        labels: list[int] = []
        for _ in range(50):
            new = [min(range(k), key=lambda c: _d2(r, centers[c])) for r in rows]
            if new == labels:
                break
            labels = new
            for c in range(k):
                members = [r for r, lab in zip(rows, labels) if lab == c]
                if members:
                    centers[c] = [statistics.fmean(col) for col in zip(*members)]
        inertia = sum(_d2(r, centers[lab]) for r, lab in zip(rows, labels))
        if inertia < best[1]:
            best = (labels, inertia)
    return best


def silhouette(rows: list[list[float]], labels: list[int]) -> float:
    """Average silhouette: near 1 means clear groups, near 0 means the groups overlap."""
    sizes = Counter(labels)
    if len(sizes) < 2:
        return 0.0
    total = 0.0
    for i, r in enumerate(rows):
        dist: dict[int, float] = defaultdict(float)
        for j, other in enumerate(rows):
            if i != j:
                dist[labels[j]] += math.sqrt(_d2(r, other))
        if sizes[labels[i]] == 1:
            continue
        a = dist[labels[i]] / (sizes[labels[i]] - 1)
        b = min(dist[c] / sizes[c] for c in sizes if c != labels[i])
        total += (b - a) / (max(a, b) or 1.0)
    return total / len(rows)


def best_clusters(rows: list[list[float]], k_range: range, min_size: int = 2) -> tuple[list[int], int, float]:
    """Pick the k with the best silhouette, ignoring splits that only peel off a single outlier."""
    z = standardize(rows)
    best = ([0] * len(rows), 1, 0.0)
    for k in k_range:
        if k >= len(rows):
            break
        labels, _ = kmeans(z, k)
        sizes = Counter(labels)
        if len(sizes) < k or min(sizes.values()) < min_size:
            continue
        s = silhouette(z, labels)
        if s > best[2]:
            best = (labels, k, s)
    return best


def quality(score: float) -> str:
    return "clear groups" if score >= 0.5 else "reasonable groups" if score >= 0.3 else "overlapping groups, treat as a rough guide"


PAYEE_COLORS = {
    "Monthly commitments": "#f43f5e", "Everyday regulars": "#38bdf8", "Occasional big payments": "#f59e0b",
    "Occasional small payments": "#94a3b8", "Fading or dormant": "#a78bfa",
}


def build_payee_segments(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("payees", lambda: _payee_segments(engine))


def _payee_segments(engine: BudgetEngine) -> dict[str, Any]:
    """Group payees by how often, how recently, how regularly, and how much you pay them (last 24 months)."""
    months = engine.complete_months()[-24:]
    window = set(months) | {engine.partial_month()}
    groups: dict[str, list[Any]] = defaultdict(list)
    for t in engine._filter_txns(exclude_transfers=True, exclude_loans=True):
        if t.ym in window and t.amount < 0 and t.payee != "(No Payee)":
            groups[t.payee].append(t)
    groups = {p: v for p, v in groups.items() if len(v) >= 2}
    if len(groups) < 12:
        return {"available": False, "payees": [], "segments": []}
    now = engine.transactions[-1].date
    names = sorted(groups)
    raw = []
    for p in names:
        rows = groups[p]
        active = len({t.ym for t in rows})
        total = -sum(t.amount for t in rows)
        raw.append({"payee": p, "count": len(rows), "total": total, "avg": total / len(rows), "days_since": (now - rows[-1].date).days,
                    "months_active": active, "per_active_month": len(rows) / active, "category": Counter(t.category for t in rows).most_common(1)[0][0]})
    features = [[math.log1p(r["count"]), math.log1p(r["avg"]), math.log1p(r["days_since"]), r["months_active"] / len(months), math.log(r["per_active_month"])] for r in raw]
    labels, k, score = best_clusters(features, range(3, 7), min_size=3)

    med_avg = statistics.median(r["avg"] for r in raw)
    named: dict[int, str] = {}
    for c in set(labels):
        m = [r for r, lab in zip(raw, labels) if lab == c]
        active = statistics.median(r["months_active"] for r in m) / len(months)
        avg = statistics.median(r["avg"] for r in m)
        since = statistics.median(r["days_since"] for r in m)
        busy = statistics.median(r["per_active_month"] for r in m)
        if active >= 0.5:
            named[c] = "Monthly commitments" if busy <= 1.6 else "Everyday regulars"
        elif since > 150:
            named[c] = "Fading or dormant"
        else:
            named[c] = "Occasional big payments" if avg > med_avg else "Occasional small payments"
    grand = sum(r["total"] for r in raw) or 1.0
    segments = []
    for name in PAYEE_COLORS:
        m = [r for r, lab in zip(raw, labels) if named[lab] == name]
        if m:
            total = sum(r["total"] for r in m)
            segments.append({"name": name, "color": PAYEE_COLORS[name], "payees": len(m), "total": round(total, 2), "share_pct": round(total / grand * 100, 1),
                             "top": [r["payee"] for r in sorted(m, key=lambda r: -r["total"])[:3]]})
    payees = [{**r, "total": round(r["total"], 2), "avg": round(r["avg"], 2), "segment": named[lab], "color": PAYEE_COLORS[named[lab]]} for r, lab in zip(raw, labels)]
    payees.sort(key=lambda r: -r["total"])
    return {"available": True, "payees": payees[:120], "segments": segments, "k": k, "silhouette": round(score, 2), "quality": quality(score), "payee_count": len(raw), "months": len(months)}
