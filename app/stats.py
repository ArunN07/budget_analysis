"""Small statistics toolbox in plain Python. Every function works on lists and never fails on short input."""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Sequence


def mad_sd(values: Sequence[float]) -> float:
    """Standard deviation from the median distance to the median: a few extreme months do not blow it up."""
    if len(values) < 2:
        return 0.0
    mid = statistics.median(values)
    return 1.4826 * statistics.median(abs(v - mid) for v in values)


def winsorize(values: Sequence[float], k: float = 4.0) -> list[float]:
    """Pull values that are more than k robust deviations from the median back to that limit."""
    if not values:
        return []
    mid, sd = statistics.median(values), mad_sd(values)
    if sd == 0:
        return list(values)
    return [min(mid + k * sd, max(mid - k * sd, v)) for v in values]


def _solve(a: list[list[float]], b: list[list[float]]) -> list[list[float]] | None:
    """Solve a·x = b by elimination with pivoting; None when a is singular."""
    n = len(a)
    m = [[*a[i], *b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-12:
            return None
        m[i], m[p] = m[p], m[i]
        m[i] = [v / m[i][i] for v in m[i]]
        for r in range(n):
            if r != i and m[r][i]:
                f = m[r][i]
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [row[n:] for row in m]


def ols_hac(rows: Sequence[Sequence[float]], y: Sequence[float], lag: int) -> list[tuple[float, float]] | None:
    """Least squares with Newey-West errors, which stay honest when neighbouring months resemble each other.

    rows: regressors without the constant. Returns [(coefficient, standard error)] with the constant first.
    """
    n = len(y)
    if not n or n <= len(rows[0]) + 3:
        return None
    # Scale each column, so that amounts in lakhs and rates near 1 can share one matrix.
    k = len(rows[0]) + 1
    scale = [1.0, *(statistics.pstdev(c) or 1.0 for c in zip(*rows))]
    x = [[1.0, *(v / s for v, s in zip(r, scale[1:]))] for r in rows]
    xtx = [[sum(r[i] * r[j] for r in x) for j in range(k)] for i in range(k)]
    inv = _solve(xtx, [[1.0 if i == j else 0.0 for j in range(k)] for i in range(k)])
    if inv is None:
        return None
    xty = [sum(r[i] * v for r, v in zip(x, y)) for i in range(k)]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    u = [[c * (v - sum(b * q for b, q in zip(beta, r))) for c in r] for r, v in zip(x, y)]
    meat = [[0.0] * k for _ in range(k)]
    for step in range(min(lag, n - 1) + 1):
        w = 1.0 - step / (lag + 1)
        for t in range(step, n):
            for i in range(k):
                for j in range(k):
                    meat[i][j] += w * u[t][i] * u[t - step][j] + (w * u[t - step][i] * u[t][j] if step else 0.0)
    half = [[sum(inv[i][q] * meat[q][j] for q in range(k)) for j in range(k)] for i in range(k)]
    var = [sum(half[i][q] * inv[q][i] for q in range(k)) * n / (n - k) for i in range(k)]
    return [(b / s, math.sqrt(max(0.0, v)) / s) for b, v, s in zip(beta, var, scale)]


def autocorrelation(values: Sequence[float], lags: int) -> list[float]:
    n = len(values)
    if n < 3:
        return []
    mean = statistics.fmean(values)
    d = [v - mean for v in values]
    total = sum(v * v for v in d)
    return [sum(d[i] * d[i - k] for i in range(k, n)) / total for k in range(1, min(lags, n - 2) + 1)] if total else []


def smooth(values: Sequence[float], reach: int = 6) -> list[float]:
    """Average of the months around each point: a year, or what there is of it at both ends."""
    return [statistics.fmean(values[max(0, i - reach):i + reach + 1]) for i in range(len(values))]


def autocorrelation_test(values: Sequence[float], lags: int, rounds: int = 200) -> list[tuple[float, float, float]]:
    """(correlation, low, high) for every distance, after removing the slow trend.

    Removing a trend creates correlation by itself. The limits come from the same months in random order, treated in
    exactly the same way, so only what real order adds can pass them.
    """
    rest = [v - t for v, t in zip(values, smooth(values))]
    real = autocorrelation(rest, lags)
    rng, pool = random.Random(7), list(rest)
    trials: list[list[float]] = []
    for _ in range(rounds):
        rng.shuffle(pool)
        trials.append(autocorrelation([v - t for v, t in zip(pool, smooth(pool))], lags))
    out = []
    for k, r in enumerate(real):
        seen = sorted(t[k] for t in trials if len(t) > k)
        out.append((r, seen[int(len(seen) * 0.01)], seen[int(len(seen) * 0.99)]) if seen else (r, -1.0, 1.0))
    return out


def theil_sen(values: Sequence[float]) -> float:
    """Typical change per step: the median of all slopes between two points."""
    slopes = [(values[j] - values[i]) / (j - i) for i in range(len(values)) for j in range(i + 1, len(values))]
    return statistics.median(slopes) if slopes else 0.0


def mann_kendall_p(values: Sequence[float]) -> float:
    """Chance of a trend this steady if there were none (two-sided)."""
    n = len(values)
    if n < 6:
        return 1.0
    s = sum((values[j] > values[i]) - (values[j] < values[i]) for i in range(n) for j in range(i + 1, n))
    ties = {v: values.count(v) for v in set(values)}
    var = (n * (n - 1) * (2 * n + 5) - sum(c * (c - 1) * (2 * c + 5) for c in ties.values())) / 18
    if var <= 0 or s == 0:
        return 1.0
    return math.erfc((abs(s) - 1) / math.sqrt(var) / math.sqrt(2))


def density(values: Sequence[float], grid: Sequence[float], width: float) -> list[float]:
    """Smooth histogram (Gaussian kernel) at the points of the grid."""
    if not values:
        return [0.0 for _ in grid]
    c = 1 / (len(values) * width * math.sqrt(2 * math.pi))
    return [c * sum(math.exp(-0.5 * ((g - v) / width) ** 2) for v in values) for g in grid]
