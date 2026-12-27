"""Learning methods in plain Python, small enough for a few hundred months. They know nothing about money.

Every classifier is made by `Method(rows, labels)` and answers `chance(rows)`: the chance of a 1 for the last row. Only the
LSTM looks at the rows before it. Rows are in time order and already standardized with what was known at that time.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable, Sequence
from typing import Any

from app.forecasting import solve

Row = Sequence[float]


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def dot(a: Row, b: Row) -> float:
    return sum(x * y for x, y in zip(a, b))


def ranks(scores: Row) -> list[float]:
    """Place of every score from 1 up; equal scores share the average place."""
    order, out, i = sorted(range(len(scores)), key=lambda k: scores[k]), [0.0] * len(scores), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def rank_auc(places: Row, y: Sequence[int]) -> float:
    pos = sum(y)
    neg = len(y) - pos
    return (sum(r for r, t in zip(places, y) if t) - pos * (pos + 1) / 2) / (pos * neg) if pos and neg else 0.5


def auc(scores: Row, y: Sequence[int]) -> float:
    """How often a 1 is ranked above a 0. 0.5 is a coin toss."""
    return rank_auc(ranks(scores), y)


def roc(scores: Row, y: Sequence[int]) -> list[tuple[float, float]]:
    """(share of false alarms, share of hits) for every possible alarm level."""
    pos, neg = sum(y) or 1, len(y) - sum(y) or 1
    points, hit, false = [(0.0, 0.0)], 0, 0
    order = sorted(zip(scores, y), key=lambda x: -x[0])
    for i, (s, t) in enumerate(order):
        hit, false = hit + t, false + 1 - t
        if i + 1 == len(order) or order[i + 1][0] != s:
            points.append((false / neg, hit / pos))
    return points


def scaler(rows: Sequence[Row]) -> Callable[[Row], list[float]]:
    mid = [statistics.fmean(c) for c in zip(*rows)]
    sd = [statistics.pstdev(c) or 1.0 for c in zip(*rows)]
    return lambda r: [(v - m) / s for v, m, s in zip(r, mid, sd)]


# ---------- straight lines ----------
def logit_fit(rows: Sequence[Row], y: Sequence[int], lam: float = 2.0) -> list[float]:
    """Logistic regression by Newton's method. The first column is the constant, which lam does not shrink."""
    k = len(rows[0])
    w = [0.0] * k
    for _ in range(8):
        hess = [[lam if i == j and i else 1e-6 if i == j else 0.0 for j in range(k)] for i in range(k)]
        grad = [-lam * w[i] if i else 0.0 for i in range(k)]
        for r, t in zip(rows, y):
            p = sigmoid(dot(w, r))
            q = p * (1 - p)
            for i in range(k):
                grad[i] += (t - p) * r[i]
                for j in range(k):
                    hess[i][j] += q * r[i] * r[j]
        step = solve(hess, grad)
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-6:
            break
    return w


def log_loss(w: Row, rows: Sequence[Row], y: Sequence[int], lam: float = 0.0) -> float:
    """What logit_fit makes as small as possible, per row."""
    total = -sum(math.log(max(1e-12, p if t else 1 - p)) for r, t in zip(rows, y) for p in (sigmoid(dot(w, r)),))
    return (total + lam / 2 * sum(v * v for v in w[1:])) / len(rows)


class Svm:
    """Linear support vector machine, solved in its dual form. Both classes weigh the same."""

    def __init__(self, rows: Sequence[Row], y: Sequence[int], cost: float = 0.3, rounds: int = 40) -> None:
        x, sign = [[1.0, *r] for r in rows], [1 if t else -1 for t in y]
        ones = sum(y)
        limit = [cost * len(y) / (2 * max(1, ones if t else len(y) - ones)) for t in y]
        self.alpha, self.w = [0.0] * len(x), [0.0] * len(x[0])
        size, order, rng = [dot(r, r) for r in x], list(range(len(x))), random.Random(3)
        for _ in range(rounds):
            rng.shuffle(order)
            for i in order:
                new = min(limit[i], max(0.0, self.alpha[i] - (sign[i] * dot(self.w, x[i]) - 1) / size[i]))
                if new != self.alpha[i]:
                    step = (new - self.alpha[i]) * sign[i]
                    self.w = [a + step * b for a, b in zip(self.w, x[i])]
                    self.alpha[i] = new
        # The distance from the line is not a chance, so a small logistic regression translates it.
        self.scale = logit_fit([[1.0, self.side(r)] for r in rows], y) if 0 < ones < len(y) else [math.log((ones + 0.5) / (len(y) - ones + 0.5)), 0.0]

    def side(self, row: Row) -> float:
        return self.w[0] + dot(self.w[1:], row)

    def chance(self, rows: Sequence[Row]) -> float:
        return sigmoid(self.scale[0] + self.scale[1] * self.side(rows[-1]))


# ---------- months that look alike ----------
def _far(a: Row, b: Row) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


class Neighbours:
    def __init__(self, rows: Sequence[Row], y: Sequence[int]) -> None:
        self.rows, self.y, self.k = rows, y, max(5, round(math.sqrt(len(rows))))

    def nearest(self, row: Row) -> list[int]:
        return sorted(range(len(self.rows)), key=lambda i: _far(self.rows[i], row))[:self.k]

    def chance(self, rows: Sequence[Row]) -> float:
        near = self.nearest(rows[-1])
        return (sum(self.y[i] for i in near) + statistics.fmean(self.y)) / (len(near) + 1)


class Attention:
    """Every past month answers, and gets a weight by how much it looks like now. Only the sharpness is learned."""

    def __init__(self, rows: Sequence[Row], y: Sequence[int]) -> None:
        self.rows, self.y = rows, y
        far: list[list[float]] = [[0.0] * len(rows) for _ in rows]
        for i, a in enumerate(rows):
            for j in range(i):
                far[i][j] = far[j][i] = _far(a, rows[j])
        self.width = min((0.5, 2.0, 8.0), key=lambda width: sum((self._mix(d, width, i) - y[i]) ** 2 for i, d in enumerate(far)))

    def _mix(self, far: Row, width: float, skip: int = -1) -> float:
        w = self._weights(far, width, skip)
        return dot(w, self.y)

    @staticmethod
    def _weights(far: Row, width: float, skip: int = -1) -> list[float]:
        near = min(d for i, d in enumerate(far) if i != skip)
        raw = [0.0 if i == skip else math.exp(-(d - near) / width) for i, d in enumerate(far)]
        total = sum(raw)
        return [v / total for v in raw]

    def weights(self, row: Row) -> list[float]:
        return self._weights([_far(r, row) for r in self.rows], self.width)

    def chance(self, rows: Sequence[Row]) -> float:
        return dot(self.weights(rows[-1]), self.y)


# ---------- questions with yes or no ----------
def _cuts(rows: Sequence[Row], steps: int = 12) -> list[list[float]]:
    """A few places to ask at for every column, so that a question depends on the order of values and not on one of them."""
    out = []
    for c in zip(*rows):
        s = sorted(c)
        out.append(sorted({s[len(s) * i // steps] for i in range(1, steps)}))
    return out


def grow_tree(rows: Sequence[Row], y: Sequence[int], depth: int, leaf: int, base: float, cuts: list[list[float]], pick: Callable[[], Sequence[int]]) -> dict[str, Any]:
    """The question that separates the answers best, asked again on each side. Small groups lean towards the overall rate."""
    n, ones = len(y), sum(y)
    node: dict[str, Any] = {"n": n, "ones": ones, "p": (ones + 4 * base) / (n + 4)}
    if depth == 0 or n < 2 * leaf or ones in (0, n):
        return node
    best = (1e-9, -1, 0.0)
    whole = ones * (n - ones) / n
    for f in pick():
        column = [r[f] for r in rows]
        for cut in cuts[f]:
            left = [t for v, t in zip(column, y) if v < cut]
            a, b = len(left), n - len(left)
            if a < leaf or b < leaf:
                continue
            s = sum(left)
            gain = whole - s * (a - s) / a - (ones - s) * (b - ones + s) / b
            if gain > best[0]:
                best = (gain, f, cut)
    if best[1] < 0:
        return node
    _, f, cut = best
    sides = [[i for i, r in enumerate(rows) if (r[f] < cut) == low] for low in (True, False)]
    low, high = (grow_tree([rows[i] for i in s], [y[i] for i in s], depth - 1, leaf, base, cuts, pick) for s in sides)
    return {**node, "feature": f, "cut": cut, "low": low, "high": high}


def walk(node: dict[str, Any], row: Row) -> dict[str, Any]:
    while "low" in node:
        node = node["low"] if row[node["feature"]] < node["cut"] else node["high"]
    return node


class Tree:
    def __init__(self, rows: Sequence[Row], y: Sequence[int], depth: int = 3) -> None:
        every = range(len(rows[0]))
        self.root = grow_tree(rows, y, depth, 6, statistics.fmean(y), _cuts(rows), lambda: every)

    def chance(self, rows: Sequence[Row]) -> float:
        return walk(self.root, rows[-1])["p"]


class Forest:
    """Many trees, each on other months and other questions, so that their mistakes cancel out."""

    def __init__(self, rows: Sequence[Row], y: Sequence[int], trees: int = 60) -> None:
        rng, n, k, cuts, base = random.Random(7), len(rows), len(rows[0]), _cuts(rows), statistics.fmean(y)
        few = max(1, round(math.sqrt(k)))
        self.trees = []
        for _ in range(trees):
            take = [rng.randrange(n) for _ in range(n)]
            self.trees.append(grow_tree([rows[i] for i in take], [y[i] for i in take], 4, 4, base, cuts, lambda: rng.sample(range(k), few)))

    def votes(self, row: Row) -> list[float]:
        return [walk(t, row)["p"] for t in self.trees]

    def chance(self, rows: Sequence[Row]) -> float:
        return statistics.fmean(self.votes(rows[-1]))


class Boosting:
    """One small question after the other, each about what is still wrong. The answers add up."""

    def __init__(self, rows: Sequence[Row], y: Sequence[int], rounds: int = 40, rate: float = 0.12) -> None:
        base = min(0.95, max(0.05, statistics.fmean(y)))
        self.start, self.stumps = math.log(base / (1 - base)), []
        splits = [(f, cut, [r[f] < cut for r in rows]) for f, column in enumerate(_cuts(rows)) for cut in column]
        splits = [s for s in splits if 6 <= sum(s[2]) <= len(rows) - 6]
        z = [self.start] * len(rows)
        for _ in range(rounds if splits else 0):
            p = [sigmoid(v) for v in z]
            g, h = [t - q for t, q in zip(y, p)], [q * (1 - q) for q in p]
            all_g, all_h, best = sum(g), sum(h), None
            for f, cut, low in splits:
                a, b = sum(v for v, s in zip(g, low) if s), sum(v for v, s in zip(h, low) if s)
                gain = a * a / (b + 2) + (all_g - a) ** 2 / (all_h - b + 2)
                if best is None or gain > best[0]:
                    best = (gain, f, cut, low, rate * a / (b + 2), rate * (all_g - a) / (all_h - b + 2))
            _, f, cut, low, left, right = best
            self.stumps.append((f, cut, left, right))
            z = [v + (left if s else right) for v, s in zip(z, low)]

    def path(self, row: Row) -> list[tuple[int, float]]:
        """(column that was asked, chance after this round) for every round."""
        z, out = self.start, []
        for f, cut, left, right in self.stumps:
            z += left if row[f] < cut else right
            out.append((f, sigmoid(z)))
        return out

    def chance(self, rows: Sequence[Row]) -> float:
        path = self.path(rows[-1])
        return path[-1][1] if path else sigmoid(self.start)


# ---------- networks ----------
class _Adam:
    def __init__(self, n: int, rate: float) -> None:
        self.m, self.v, self.t, self.rate = [0.0] * n, [0.0] * n, 0, rate

    def step(self, w: list[float], g: list[float]) -> list[float]:
        self.t += 1
        a, b = 1 - 0.9 ** self.t, 1 - 0.999 ** self.t
        self.m = [0.9 * m + 0.1 * x for m, x in zip(self.m, g)]
        self.v = [0.999 * v + 0.001 * x * x for v, x in zip(self.v, g)]
        return [x - self.rate * (m / a) / (math.sqrt(v / b) + 1e-8) for x, m, v in zip(w, self.m, self.v)]


class Network:
    """One hidden layer. With `before`, it goes on learning from there instead of starting again."""

    HIDDEN = 4

    def __init__(self, rows: Sequence[Row], y: Sequence[int], before: Network | None = None, rounds: int = 120) -> None:
        k, h, rng = len(rows[0]) + 1, self.HIDDEN, random.Random(4)
        self.k = k
        self.w = list(before.w) if before else [rng.gauss(0, 0.4) for _ in range(h * k)] + [0.0] * (h + 1)
        x, n, lam, adam = [[1.0, *r] for r in rows], len(rows), 0.02, _Adam(len(self.w), 0.05)
        for _ in range(rounds // 4 if before else rounds):
            units, out = [self.w[j * k:j * k + k] for j in range(h)], self.w[h * k:]
            g = [lam * v for v in self.w]
            for r, t in zip(x, y):
                a = [math.tanh(dot(u, r)) for u in units]
                d = (sigmoid(out[0] + dot(out[1:], a)) - t) / n
                g[h * k] += d
                for j in range(h):
                    g[h * k + 1 + j] += d * a[j]
                    e, at = d * out[1 + j] * (1 - a[j] * a[j]), j * k
                    for i in range(k):
                        g[at + i] += e * r[i]
            self.w = adam.step(self.w, g)

    def layers(self) -> tuple[list[list[float]], list[float]]:
        """Weights into every hidden unit (constant first), and out of them (constant first)."""
        return [self.w[j * self.k:j * self.k + self.k] for j in range(self.HIDDEN)], self.w[self.HIDDEN * self.k:]

    def hidden(self, row: Row) -> list[float]:
        return [math.tanh(u[0] + dot(u[1:], row)) for u in self.layers()[0]]

    def chance(self, rows: Sequence[Row]) -> float:
        out = self.layers()[1]
        return sigmoid(out[0] + dot(out[1:], self.hidden(rows[-1])))


class Lstm:
    """A network with a memory. Three gates decide in every month what to forget, what to store, and what to show."""

    HIDDEN = 2

    def __init__(self, rows: Sequence[Row], y: Sequence[int], before: Lstm | None = None, rounds: int = 60) -> None:
        h, rng = self.HIDDEN, random.Random(6)
        self.k = len(rows[0]) + 1 + h  # The constant, the inputs, and what the units showed last month.
        size = 4 * h * self.k
        if before:
            self.w = list(before.w)
        else:
            self.w = [rng.gauss(0, 0.25) for _ in range(size)] + [0.0] * (h + 1)
            for j in range(h):
                self.w[j * self.k] = 1.0  # Start by remembering.
        adam = _Adam(len(self.w), 0.04)
        for _ in range(rounds // 5 if before else rounds):
            self.w = adam.step(self.w, self._gradient(rows, y))

    def _run(self, rows: Sequence[Row]) -> list[tuple]:
        h, k, w = self.HIDDEN, self.k, self.w
        gates = [[w[(g * h + j) * k:(g * h + j) * k + k] for j in range(h)] for g in range(4)]
        shown, cell, out, trace = [0.0] * h, [0.0] * h, w[4 * h * k:], []
        for r in rows:
            x = [1.0, *r, *shown]
            forget, store, show = ([sigmoid(dot(u, x)) for u in gates[g]] for g in range(3))
            new, old = [math.tanh(dot(u, x)) for u in gates[3]], cell
            cell = [f * c + s * v for f, c, s, v in zip(forget, old, store, new)]
            squashed = [math.tanh(c) for c in cell]
            shown = [o * c for o, c in zip(show, squashed)]
            trace.append((x, forget, store, show, new, old, cell, squashed, shown, sigmoid(out[0] + dot(out[1:], shown))))
        return trace

    def _gradient(self, rows: Sequence[Row], y: Sequence[int], lam: float = 0.01) -> list[float]:
        h, k, w, n = self.HIDDEN, self.k, self.w, len(rows)
        g, trace, at = [lam * v for v in w], self._run(rows), 4 * h * k
        first = k - h
        d_shown, d_cell = [0.0] * h, [0.0] * h
        for (x, forget, store, show, new, old, _cell, squashed, shown, p), t in zip(reversed(trace), reversed(y)):
            d = (p - t) / n
            g[at] += d
            back, carry = [0.0] * h, [0.0] * h
            for j in range(h):
                g[at + 1 + j] += d * shown[j]
                ds = d_shown[j] + d * w[at + 1 + j]
                dc = d_cell[j] + ds * show[j] * (1 - squashed[j] ** 2)
                parts = (dc * old[j] * forget[j] * (1 - forget[j]), dc * new[j] * store[j] * (1 - store[j]), ds * squashed[j] * show[j] * (1 - show[j]), dc * store[j] * (1 - new[j] ** 2))
                carry[j] = dc * forget[j]
                for gate, e in enumerate(parts):
                    base = (gate * h + j) * k
                    for i, v in enumerate(x):
                        g[base + i] += e * v
                    for i in range(h):
                        back[i] += e * w[base + first + i]
            d_shown, d_cell = back, carry
        return g

    def memory(self, rows: Sequence[Row]) -> list[dict[str, float]]:
        """The average gate and the size of the memory in every month."""
        return [{"keep": statistics.fmean(t[1]), "store": statistics.fmean(t[2]), "show": statistics.fmean(t[3]), "cell": statistics.fmean(abs(c) for c in t[6]), "p": t[9]} for t in self._run(rows)]

    def chance(self, rows: Sequence[Row]) -> float:
        return self._run(rows)[-1][9]


# ---------- hidden states ----------
def two_states(x: Sequence[float], rounds: int = 60) -> dict[str, Any]:
    """Hidden Markov model with a low and a high state (Baum-Welch). `gain` compares it with a single state (BIC, above 0 is better)."""
    n, s = len(x), sorted(x)
    floor = max(1e-6, statistics.pvariance(x) * 0.05)
    mean, var = [statistics.fmean(s[:n // 2]), statistics.fmean(s[-(n // 4):])], [statistics.pvariance(x) or 1e-6] * 2
    move, first, like = [[0.85, 0.15], [0.3, 0.7]], [0.5, 0.5], 0.0
    post: list[list[float]] = []
    for _ in range(rounds):
        seen = [[math.exp(-(v - mean[k]) ** 2 / (2 * var[k])) / math.sqrt(2 * math.pi * var[k]) + 1e-300 for k in (0, 1)] for v in x]
        ahead, size = [], []
        for t in range(n):
            a = [seen[t][k] * (first[k] if t == 0 else sum(ahead[-1][j] * move[j][k] for j in (0, 1))) for k in (0, 1)]
            size.append(sum(a))
            ahead.append([v / size[-1] for v in a])
        back = [[1.0, 1.0]]
        for t in range(n - 1, 0, -1):
            back.append([sum(move[k][j] * seen[t][j] * back[-1][j] for j in (0, 1)) / size[t] for k in (0, 1)])
        back.reverse()
        post, like = [[a * b for a, b in zip(ahead[t], back[t])] for t in range(n)], sum(map(math.log, size))
        both = [[sum(ahead[t][j] * move[j][k] * seen[t + 1][k] * back[t + 1][k] / size[t + 1] for t in range(n - 1)) for k in (0, 1)] for j in (0, 1)]
        move = [[(both[j][k] + 1) / (sum(both[j]) + 2) for k in (0, 1)] for j in (0, 1)]
        first = post[0]
        for k in (0, 1):
            w = sum(p[k] for p in post) or 1e-9
            mean[k] = sum(p[k] * v for p, v in zip(post, x)) / w
            var[k] = max(floor, sum(p[k] * (v - mean[k]) ** 2 for p, v in zip(post, x)) / w)
    if mean[0] > mean[1]:
        mean, var, move, post = mean[::-1], var[::-1], [r[::-1] for r in move[::-1]], [p[::-1] for p in post]
    one = statistics.pvariance(x) or 1e-6
    single = -n / 2 * (math.log(2 * math.pi * one) + 1)
    return {"mean": mean, "stay": [move[0][0], move[1][1]], "high": [p[1] for p in post], "next_high": post[-1][0] * move[0][1] + post[-1][1] * move[1][1], "gain": 2 * (like - single) - 5 * math.log(n)}


# ---------- directions ----------
def correlation(columns: Sequence[Row]) -> list[list[float]]:
    n = len(columns[0])
    z = []
    for c in columns:
        m, s = statistics.fmean(c), statistics.pstdev(c) or 1.0
        z.append([(v - m) / s for v in c])
    return [[dot(a, b) / n for b in z] for a in z]


def directions(m: list[list[float]], count: int = 2, rounds: int = 150) -> list[tuple[float, list[float]]]:
    """The largest eigenvalues of a symmetric matrix with their vectors, by power iteration."""
    m, out = [list(r) for r in m], []
    for c in range(count):
        v = [1.0 + 0.1 * ((i * 7 + c) % 5) for i in range(len(m))]
        for _ in range(rounds):
            v = [dot(r, v) for r in m]
            size = math.sqrt(dot(v, v)) or 1.0
            v = [x / size for x in v]
        value = dot(v, [dot(r, v) for r in m])
        out.append((value, v))
        m = [[x - value * v[i] * v[j] for j, x in enumerate(r)] for i, r in enumerate(m)]
    return out


# ---------- learning by trying ----------
def q_learning(levels: int, actions: int, act: Callable[[int, int, random.Random], tuple[int, float]], steps: int = 300000, future: float = 0.95) -> list[list[float]]:
    """Value of every action at every level, learned from tried moves only. act(level, action, rng) gives (new level, reward)."""
    rng = random.Random(9)
    q, tried = [[0.0] * actions for _ in range(levels)], [[0] * actions for _ in range(levels)]
    for i in range(steps):
        s = rng.randrange(levels)
        a = rng.randrange(actions)
        nxt, reward = act(s, a, rng)
        tried[s][a] += 1
        q[s][a] += (reward + future * max(q[nxt]) - q[s][a]) / tried[s][a] ** 0.7
    return q
