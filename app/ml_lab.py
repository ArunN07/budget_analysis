"""ML Lab: twenty methods of machine learning on one ledger, each with a plain answer and a fair test.

Nine of them compete on one question: will next month cost 20% more than the usual month? All get the same facts, learn
only from the past, and are scored on the same months. The question and the logistic model come from `predictive.py`, so
this page and the Month Clock can never disagree. Only one number is ever used as a forecast: the one of `build_month_risk`.
"""

from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from app.analytics import BudgetEngine
from app.learners import (
    Attention,
    Boosting,
    Forest,
    Lstm,
    Neighbours,
    Network,
    Svm,
    Tree,
    auc,
    correlation,
    directions,
    dot,
    log_loss,
    logit_fit,
    q_learning,
    rank_auc,
    ranks,
    roc,
    scaler,
    sigmoid,
    two_states,
)
from app.predictive import build_month_risk, month_risk_data
from app.profile import matches_any
from app.stats import ols_hac, smooth, winsorize

if TYPE_CHECKING:
    from app.advisor import Note

FACTS = ("Last month", "Last three months", "Same month last year", "Near April", "Near January")
GROUPS = {"Last month": (0,), "Last three months": (1,), "Same month last year": (2,), "Time of year": (3, 4)}
LOGISTIC = "Logistic regression"
METHODS: dict[str, Any] = {
    "K-nearest neighbours": Neighbours, "Decision tree": Tree, "Random forest": Forest, "Gradient boosting": Boosting, "Support vector machine": Svm,
    "Neural network": Network, "LSTM": Lstm, "Attention": Attention,
}
SHRINK = (0.2, 0.7, 2.0, 7.0, 20.0, 70.0, 200.0)
DEPTHS = range(8)
ZERO, PAUSES, AHEAD = 12, (0.0, 0.5, 1.0), 24  # Reserve in steps of half a month of needs, from 6 months owed upwards, share of wants that waits, months simulated.
MARGIN = 0.1
MONTH = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _label(ym: str) -> str:
    return f"{MONTH[int(ym[5:]) - 1]} {ym[:4]}"


def _low(name: str) -> str:
    return name[0].lower() + name[1:]


def _method(name: str) -> str:
    return "the LSTM" if name == "LSTM" else _low(name)


def build_ml_lab(engine: BudgetEngine) -> dict[str, Any]:
    return engine.memo("ml_lab", lambda: _ml_lab(engine))


def _ml_lab(engine: BudgetEngine) -> dict[str, Any]:
    d = month_risk_data(engine)
    if d is None or len(set(d["ys"].values())) < 2 or len(set(d["truth"])) < 2:
        n = len(engine.complete_months()) if engine.transactions else 0
        return {"available": False, "reason": f"These methods need 60 complete months to learn from and be tested on. This ledger has {n}." if n < 60 else "Your months cost almost the same, so there is nothing to predict."}
    lab = _Lab(d)
    risk = build_month_risk(engine)
    contest = lab.contest(risk["useful"])
    out = {
        "available": True, "risk": risk, "contest": contest, "line": _line(d), "logistic": lab.logistic(), "descent": lab.descent(), "shrink": lab.shrink(),
        "balance": lab.balance(), "neighbours": lab.neighbours(), "tree": lab.tree(), "forest": lab.forest(), "boosting": lab.boosting(), "svm": lab.svm(),
        "importance": lab.importance(contest), "network": lab.network(), "lstm": lab.lstm(), "attention": lab.attention(), "states": _states(d), "pca": _pca(engine), "policy": _policy(engine),
    }
    out["months"], out["causes"] = _causes(engine, d)
    out["states"]["phases"] = _phases(engine, out)
    for p in out["line"].get("points", []):  # A name printed on the chart; private events are only in the tooltip.
        p["why"] = next((w["category"] for w in out["months"][p["ym"]]["why"] if not matches_any(w["category"], engine.profile.quiet_topics)), "")
    out["usual"] = round(lab.usual, 2)
    out["says"] = _says(engine, lab, out)
    out["map"] = _map(engine, out)
    return out


class _Lab:
    """The question as rows and labels, the walk-forward folds, and every method trained on all months."""

    def __init__(self, d: dict[str, Any]) -> None:
        self.d, self.idx = d, d["idx"]
        self.y = [d["ys"][i] for i in self.idx]
        self.x = [d["xs"][i][1:] for i in [*self.idx, len(d["living"])]]  # The last row is the month to come.
        self.yms = [d["yms"][i] for i in self.idx]
        self.truth, self.first = d["truth"], len(self.y) - len(d["truth"])
        self.scale = scaler(self.x[:-1])
        self.z = [self.scale(r) for r in self.x]
        self.base = statistics.fmean(self.y)
        self.usual = statistics.median(d["living"][-12:])  # What a month costs now, to turn "so much above usual" into money.
        self.folds = []  # (months known, months tested up to, all rows in the scale of the known ones)
        for cut in range(self.first, len(self.y), 12):
            scale = scaler(self.x[:cut])
            self.folds.append((cut, min(cut + 12, len(self.y)), [scale(r) for r in self.x]))
        self.models: dict[str, Any] = {}
        self.tested: dict[str, list[Any]] = defaultdict(list)

    def today(self, rows: Sequence[int]) -> float:
        """What these months cost, in the level of today: how far they were from their usual month, applied to the present one."""
        return self.usual * (1 + statistics.median(self._month(i)["over_pct"] for i in rows) / 100)

    def what_if(self, name: str, over: float = 0.5) -> float:
        """The answer of a method if last month had been that far above usual."""
        r = list(self.x[-1])
        r[1] += (over - r[0]) / 3
        r[0] = over
        return self.models[name].chance([*self.z[:-1], self.scale(r)]) * 100

    def skill(self, preds: Sequence[float]) -> float:
        """How much smaller the error is than with the plain share of costly months so far, in %."""
        err, base = (statistics.fmean((p - t) ** 2 for p, t in zip(ps, self.truth)) for ps in (preds, self.d["base_preds"]))
        return (1 - err / base) * 100 if base else 0.0

    def contest(self, useful: bool) -> dict[str, Any]:
        """useful: the verdict on the logistic model. It was chosen before the contest, so it does not have to beat the luck of nine tries."""
        preds = {LOGISTIC: self.d["preds"]}
        for name, method in METHODS.items():
            before, out = None, []
            for cut, end, z in self.folds:
                rows, y = z[:cut], self.y[:cut]
                before = method(rows, y, before) if method in (Network, Lstm) else method(rows, y)
                self.tested[name].append(before)
                out += [before.chance(z[:i + 1]) for i in range(cut, end)]
            preds[name] = out
            self.models[name] = method(self.z[:-1], self.y, before) if method in (Network, Lstm) else method(self.z[:-1], self.y)
        n = len(self.truth)
        # What luck can do: the same forecasts against the same months, shifted in time. That keeps runs of costly months together.
        places = [ranks(p) for p in preds.values()]
        tries = [max(rank_auc(r, self.truth[s:] + self.truth[:s]) for r in places) for s in range(1, n)]
        score = {k: auc(p, self.truth) for k, p in preds.items()}
        best = max(score, key=lambda k: score[k])
        p_value = (1 + sum(t >= score[best] for t in tries)) / n
        limit = sorted(tries)[math.ceil(len(tries) * 0.95) - 1]
        chance = {LOGISTIC: self.d["chance"], **{k: m.chance(self.z) for k, m in self.models.items()}}
        rows = [{"name": k, "auc": round(score[k], 3), "skill_pct": round(self.skill(p), 1), "next_pct": round(chance[k] * 100, 1), "passed": useful if k == LOGISTIC else score[k] > limit and self.skill(p) > 0,
                 "roc": [[round(a, 4), round(b, 4)] for a, b in roc(p, self.truth)]} for k, p in preds.items()]
        rows.sort(key=lambda r: -r["auc"])
        # The method to show: the best that passed. One that only scored higher may have been lucky.
        best = next((r["name"] for r in rows if r["passed"]), rows[0]["name"])
        months = self.yms[self.first:]
        folds = [{"from": self.yms[0], "to": self.yms[cut - 1], "known": cut, "months": [{"ym": self.yms[i], "chance": round(preds[best][i - self.first], 3), "costly": self.y[i]} for i in range(cut, end)]} for cut, end, _ in self.folds]
        return {"rows": rows, "best": best, "passed": any(r["passed"] for r in rows), "limit": round(limit, 3), "p_value": round(p_value, 3), "tested": n, "from": months[0], "to": months[-1],
                "costly": sum(self.truth), "base_pct": round(statistics.fmean(self.truth) * 100, 1), "folds": folds}

    # ----- one panel each -----
    def logistic(self) -> dict[str, Any]:
        w = self.d["w"]
        side = lambda r: dot(w, [1.0, *r])  # noqa: E731
        weights = [{"name": f, "weight": round(v * s, 3)} for f, v, s in zip(FACTS, w[1:], (statistics.pstdev(c) for c in zip(*self.x[:-1])))]
        points = [{"ym": m, "z": round(side(r), 3), "p": round(sigmoid(side(r)), 4), "costly": t} for m, r, t in zip(self.yms, self.x, self.y)]
        high = [q for q in points if q["p"] >= statistics.quantiles([q["p"] for q in points], n=4)[2]]
        order = sorted(points, key=lambda q: q["z"])
        fifths = [order[len(order) * k // 5:len(order) * (k + 1) // 5] for k in range(5)]
        alike = sorted(points, key=lambda q: abs(q["p"] - self.d["chance"]))[:20]
        return {"points": points, "fifths": [{"z": round(statistics.fmean(q["z"] for q in f), 3), "costly": sum(q["costly"] for q in f), "n": len(f)} for f in fifths], "alike": [sum(q["costly"] for q in alike), len(alike)], "next": {"z": round(side(self.x[-1]), 3), "p": round(self.d["chance"], 4)}, "weights": weights, "top_quarter_pct": round(statistics.fmean(q["costly"] for q in high) * 100, 1), "base_pct": round(self.base * 100, 1)}

    def descent(self) -> dict[str, Any]:
        """The error as a function of the strongest weight, with the others where they end up."""
        rows, lam = [[1.0, *r] for r in self.z[:-1]], 2.0
        w = logit_fit(rows, self.y, lam)
        k = max(range(1, len(w)), key=lambda i: abs(w[i]))
        at = lambda v: log_loss([*w[:k], v, *w[k + 1:]], rows, self.y, lam)  # noqa: E731
        reach = max(1.2, 2.2 * abs(w[k]))
        v, path, n = w[k] - reach, [], len(rows)
        for _ in range(16):
            path.append({"weight": round(v, 4), "loss": round(at(v), 5)})
            slope = (sum((sigmoid(dot([*w[:k], v, *w[k + 1:]], r)) - t) * r[k] for r, t in zip(rows, self.y)) + lam * v) / n
            v -= 2.0 * slope
        grid = [w[k] - reach * 1.1 + reach * 2.2 * i / 48 for i in range(49)]
        return {"name": FACTS[k - 1], "effect_pct": [round(sigmoid(w[0] + s * w[k]) * 100) for s in (0, 1)], "best": round(w[k], 4), "curve": [{"weight": round(g, 4), "loss": round(at(g), 5)} for g in grid], "path": path}

    def shrink(self) -> dict[str, Any]:
        steps = []
        for lam in SHRINK:
            preds = []
            for cut, end, z in self.folds:
                w = logit_fit([[1.0, *r] for r in z[:cut]], self.y[:cut], lam)
                preds += [sigmoid(dot(w, [1.0, *z[i]])) for i in range(cut, end)]
            w = logit_fit([[1.0, *r] for r in self.z[:-1]], self.y, lam)
            steps.append({"lam": lam, "weights": [round(v, 4) for v in w[1:]], "skill_pct": round(self.skill(preds), 2)})
        best = max(steps, key=lambda s: s["skill_pct"])
        return {"names": FACTS, "steps": steps, "best": best["lam"], "used": 2.0, "best_skill_pct": best["skill_pct"], "noise": best["lam"] == SHRINK[-1]}

    def balance(self) -> dict[str, Any]:
        """The same tree with more and more questions: the error on months it has seen, and on months it has not."""
        rows = []
        for depth in DEPTHS:
            known, new = [], []
            for cut, end, z in self.folds:
                t = Tree(z[:cut], self.y[:cut], depth)
                known.append(statistics.fmean((t.chance(z[:i + 1]) - self.y[i]) ** 2 for i in range(cut)))
                new += [(t.chance(z[:i + 1]) - self.y[i]) ** 2 for i in range(cut, end)]
            rows.append({"depth": depth, "known": round(statistics.fmean(known), 4), "new": round(statistics.fmean(new), 4)})
        return {"rows": rows, "best": min(rows, key=lambda r: (r["new"], r["depth"]))["depth"]}

    def _month(self, i: int) -> dict[str, Any]:
        at, living = self.idx[i], self.d["living"]
        return {"ym": self.yms[i], "costly": self.y[i], "over_pct": round((living[at] / (statistics.median(living[at - 12:at]) or 1.0) - 1) * 100, 1), "cost": round(living[at], 2)}

    def neighbours(self) -> dict[str, Any]:
        now, near = self.z[-1], set(self.models["K-nearest neighbours"].nearest(self.z[-1]))
        rows = [{**self._month(i), "far": round(math.dist(r, now), 3), "near": i in near} for i, r in enumerate(self.z[:-1])]
        close = sorted((r for r in rows if r["near"]), key=lambda r: r["far"])
        for r in close:
            r["today"] = round(self.usual * (1 + r["over_pct"] / 100), 2)
        low, _, high = statistics.quantiles([r["today"] for r in close], n=4)
        return {"rows": rows, "low": round(low, 2), "high": round(high, 2), "k": len(close), "costly": sum(r["costly"] for r in close), "typical_over_pct": round(statistics.median(r["over_pct"] for r in close), 1), "closest": close[0]["ym"], "base_pct": round(self.base * 100, 1)}

    def _question(self, f: int, cut: float) -> tuple[str, bool]:
        """The question in words, and whether "yes" is the side below the cut."""
        columns = list(zip(*self.x[:-1]))
        value = cut * (statistics.pstdev(columns[f]) or 1.0) + statistics.fmean(columns[f])
        if f < 3:
            name = ("Did last month cost", "Did the last three months cost", "Did this month cost, a year ago,")[f]
            return f"{name} {'more' if value >= 0 else 'at most'} {f'than {abs(value) * 100:.0f}% above usual' if value >= 0 else f'{abs(value) * 100:.0f}% below usual'}?", value < 0
        wave = (math.sin, math.cos)[f - 3]
        inside = [m for m in range(12) if wave(2 * math.pi * m / 12) >= value - 1e-9]
        below = len(inside) > 6  # Ask about the shorter part of the year.
        part = [m for m in range(12) if m not in inside] if below else inside
        first = next((m for m in part if (m - 1) % 12 not in part), 0)
        last = (first + len(part) - 1) % 12
        return f"Is it {MONTH[first]}?" if first == last else f"Is it {MONTH[first]} to {MONTH[last]}?", below

    def tree(self) -> dict[str, Any]:
        root, now = self.models["Decision tree"].root, self.z[-1]

        def show(node: dict[str, Any], on: bool, rows: list[int]) -> dict[str, Any]:
            out = {"n": node["n"], "costly": node["ones"], "chance_pct": round(node["p"] * 100, 1), "on": on, "today": round(self.today(rows), 2)}
            if "low" in node:
                text, below = self._question(node["feature"], node["cut"])
                goes_low = now[node["feature"]] < node["cut"]
                sides = [[i for i in rows if (self.z[i][node["feature"]] < node["cut"]) == side] for side in (True, False)]
                low, high = show(node["low"], on and goes_low, sides[0]), show(node["high"], on and not goes_low, sides[1])
                out |= {"ask": text, "yes": low if below else high, "no": high if below else low}
            return out

        view, path, at = show(root, True, list(range(len(self.y)))), [], None
        at = view
        while "ask" in at:
            yes = at["yes"]["on"]
            path.append({"ask": at["ask"], "answer": "yes" if yes else "no"})
            at = at["yes"] if yes else at["no"]
        return {"root": view, "path": path, "leaf": {k: at[k] for k in ("n", "costly", "chance_pct", "today")}, "base_pct": round(self.base * 100, 1)}

    def forest(self) -> dict[str, Any]:
        votes = sorted(self.models["Random forest"].votes(self.z[-1]), reverse=True)
        high, _, low = statistics.quantiles(votes[::-1], n=4)[::-1]
        return {"half": [round(low * 100), round(high * 100)], "votes": [round(v * 100, 1) for v in votes], "average_pct": round(statistics.fmean(votes) * 100, 1), "base_pct": round(self.base * 100, 1), "above": sum(v > self.base for v in votes)}

    def boosting(self) -> dict[str, Any]:
        m = self.models["Gradient boosting"]
        path, start, before = m.path(self.z[-1]), sigmoid(m.start) * 100, sigmoid(m.start) * 100
        rounds, moved = [], Counter({g: 0.0 for g in GROUPS})
        for f, p in path:
            group = next(g for g, cols in GROUPS.items() if f in cols)
            moved[group] += p * 100 - before
            before = p * 100
            rounds.append({"fact": group, "chance_pct": round(before, 2)})
        return {"start_pct": round(start, 1), "end_pct": round(before, 1), "rounds": rounds, "moved": [{"fact": g, "points": round(v, 1)} for g, v in sorted(moved.items(), key=lambda x: -abs(x[1]))]}

    def svm(self) -> dict[str, Any]:
        """On two facts only, so that the line can be drawn. The one in the contest uses all of them."""
        pair = (0, 2)
        rows = [[r[c] for c in pair] for r in self.z]
        m = Svm(rows[:-1], self.y)
        columns = [[r[c] for r in self.x[:-1]] for c in pair]
        mid, sd = [statistics.fmean(c) for c in columns], [statistics.pstdev(c) or 1.0 for c in columns]
        w = [m.w[1] / sd[0] / 100, m.w[2] / sd[1] / 100]
        points = [{"ym": ym, "x": round(r[pair[0]] * 100, 1), "y": round(r[pair[1]] * 100, 1), "costly": t, "support": a > 1e-9} for ym, r, t, a in zip(self.yms, self.x, self.y, m.alpha)]
        right = statistics.fmean((m.side(r) > 0) == bool(t) for r, t in zip(rows, self.y))
        sides = {k: [t for r, t in zip(rows, self.y) if (m.side(r) > 0) == (k == "costly")] for k in ("costly", "normal")}
        return {"names": [FACTS[c] for c in pair], "line": [m.w[0] - m.w[1] * mid[0] / sd[0] - m.w[2] * mid[1] / sd[1], *w], "points": points, "now": {"x": round(self.x[-1][pair[0]] * 100, 1), "y": round(self.x[-1][pair[1]] * 100, 1), "costly_side": m.side(rows[-1]) > 0},
                "sides": {k: [sum(v), len(v)] for k, v in sides.items()}, "support": sum(p["support"] for p in points), "right_pct": round(right * 100, 1)}

    def importance(self, contest: dict[str, Any]) -> dict[str, Any]:
        """How much worse the forest ranks unseen months when one fact is mixed up between them."""
        rng, months = random.Random(12), [(k, i) for k, (cut, end, _) in enumerate(self.folds) for i in range(cut, end)]
        forests = self.tested["Random forest"]
        score = lambda rows: auc([forests[k].chance([r]) for (k, _), r in zip(months, rows)], self.truth)  # noqa: E731
        plain = [self.folds[k][2][i] for k, i in months]
        whole, rows = score(plain), []
        for name, cols in GROUPS.items():
            drops = []
            for _ in range(6):
                order = rng.sample(range(len(plain)), len(plain))
                drops.append(whole - score([[plain[o][c] if c in cols else v for c, v in enumerate(r)] for r, o in zip(plain, order)]))
            rows.append({"fact": name, "drop": round(statistics.fmean(drops), 4), "low": round(min(drops), 4), "high": round(max(drops), 4)})
        rows.sort(key=lambda r: -r["drop"])
        plain_words = self._facts_in_counts()
        for r in rows:
            r["plain"] = plain_words[r["fact"]]
        passed = any(r["passed"] for r in contest["rows"] if r["name"] == "Random forest")  # What helps a method that only guesses is no help.
        for r in rows:
            r["helps"] = passed and r["low"] > 0.01
        return {"rows": rows, "after": self._after(), "auc": round(whole, 3), "passed": passed, "best": next((r["fact"] for r in rows if r["helps"]), None), "clear": any(r["helps"] for r in rows)}

    def _after(self) -> dict[str, list[int]]:
        """[costly months, all months] that followed a costly and a normal one."""
        pairs = list(zip(self.y, self.y[1:]))
        return {k: [sum(b for a, b in pairs if a == v), sum(a == v for a, _ in pairs)] for k, v in (("costly", 1), ("normal", 0))}

    def _facts_in_counts(self) -> dict[str, str]:
        """The same facts without any model: how often was a month costly when the fact was high, and when it was low?"""
        out = {}
        for name, c in (("Last month", 0), ("Last three months", 1), ("Same month last year", 2)):
            order = sorted(range(len(self.y)), key=lambda i: self.x[i][c])
            third = len(order) // 3
            low, high = (sum(self.y[i] for i in part) for part in (order[:third], order[-third:]))
            out[name] = f"was high: {high} of {third} months costly · was low: {low} of {third}"
        by = defaultdict(list)
        for ym, t in zip(self.yms, self.y):
            by[int(ym[5:])].append(t)
        top, bottom = max(by, key=lambda m: statistics.fmean(by[m])), min(by, key=lambda m: statistics.fmean(by[m]))
        out["Time of year"] = f"{MONTH[top - 1]}: {sum(by[top])} of {len(by[top])} years costly · {MONTH[bottom - 1]}: {sum(by[bottom])} of {len(by[bottom])}"
        return out

    def now_in_words(self) -> list[str]:
        """What the facts are for the coming month."""
        r = self.x[-1]
        return [*(f"{v * 100:+.0f}%" for v in r[:3]), *("yes" if v > 0.6 else "no" if v < -0.6 else "partly" for v in r[3:])]

    def network(self) -> dict[str, Any]:
        m = self.models["Neural network"]
        units, out = m.layers()
        return {"inputs": [{"name": f, "now": w, "value": round(v, 2)} for f, w, v in zip(FACTS, self.now_in_words(), self.z[-1])], "hidden": [round(v, 3) for v in m.hidden(self.z[-1])], "into": [[round(v, 3) for v in u[1:]] for u in units], "out": [round(v, 3) for v in out[1:]],
                "chance_pct": round(m.chance(self.z) * 100, 1), "after_costly_pct": round(self.what_if("Neural network"), 1), "weights": len(m.w), "months": len(self.y)}

    def lstm(self) -> dict[str, Any]:
        m = self.models["LSTM"]
        rows = [{"ym": ym, "costly": t, **{k: round(v, 3) for k, v in s.items()}} for ym, t, s in zip([*self.yms, ""], [*self.y, None], m.memory(self.z))]
        keep = statistics.fmean(r["keep"] for r in rows)
        return {"months": rows[-37:-1], "next": rows[-1], "keep": round(keep, 2), "after_costly_pct": round(self.what_if("LSTM"), 1), "half_life": round(math.log(0.5) / math.log(min(0.99, max(0.01, keep))), 1), "weights": len(m.w)}

    def attention(self) -> dict[str, Any]:
        w = self.models["Attention"].weights(self.z[-1])
        rows = [{**self._month(i), "weight_pct": round(v * 100, 2)} for i, v in enumerate(w)]
        top = sorted(rows, key=lambda r: -r["weight_pct"])[:5]
        for r in rows:
            r["today"] = round(self.usual * (1 + r["over_pct"] / 100), 2)
        return {"rows": rows, "top": top, "expected": round(sum(v * r["today"] for v, r in zip(w, rows)), 2), "months_that_count": round(1 / sum(v * v for v in w)), "chance_pct": round(dot(w, self.y) * 100, 1)}


# ---------- what makes a month costly ----------
def _causes(engine: BudgetEngine, d: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Every month with its cost and the categories that pushed it up, and what costly months have in common.

    A category counts with what it cost above its own average of the 12 months before. No model is needed for this.
    """
    yms, living = d["yms"], d["living"]
    at = {m: i for i, m in enumerate(yms)}
    spend: dict[str, list[float]] = defaultdict(lambda: [0.0] * len(yms))
    single: dict[str, list[float]] = defaultdict(lambda: [0.0] * len(yms))
    for t in engine._filter_txns(exclude_transfers=True, exclude_loans=True):
        i = at.get(t.ym)
        if i is not None and t.spend and (engine.profile.is_financing(t.category) or t.pillar != "Savings"):
            spend[t.category][i] += t.spend
            if t.once:
                single[t.category][i] += t.spend
    months, extras = {}, {}
    for i in d["idx"]:
        usual = statistics.median(living[i - 12:i]) or 1.0
        extra = {c: v[i] - statistics.fmean(v[i - 12:i]) for c, v in spend.items()}
        extras[i] = extra
        top = sorted((c for c in extra if extra[c] >= 0.05 * usual), key=lambda c: -extra[c])[:2]
        months[yms[i]] = {"cost": round(living[i], 2), "over_pct": round((living[i] / usual - 1) * 100, 1), "costly": d["ys"][i], "why": [{"category": c, "extra": round(extra[c], 2)} for c in top]}
    costly = [i for i in d["idx"][-60:] if d["ys"][i]]
    if len(costly) < 3:
        costly = [i for i in d["idx"] if d["ys"][i]]
    mean = {c: statistics.fmean(extras[i][c] for i in costly) for c in spend}
    total = sum(mean.values())
    rows = [{"category": c, "extra": round(mean[c], 2), "months": sum(any(w["category"] == c for w in months[yms[i]]["why"]) for i in costly),
             "single_pct": round(min(1.0, statistics.fmean(single[c][i] for i in costly) / mean[c]) * 100)} for c in sorted(mean, key=lambda c: -mean[c])[:8] if mean[c] > 0.01 * total > 0]
    return months, {"available": bool(rows), "reason": "Your costly months have no common reason.", "rows": rows, "costly": len(costly), "from": yms[costly[0]], "extra": round(total, 2), "rest": round(total - sum(r["extra"] for r in rows), 2)}


def _phases(engine: BudgetEngine, d: dict[str, Any]) -> list[dict[str, Any]]:
    """Costly phases of two months or more, each with the category that cost most above its average."""
    out, run = [], []
    for m in [*d["states"]["months"], None]:
        if m and m["high"] > 0.5:
            run.append(m["ym"])
            continue
        if len(run) > 1:
            why: Counter[str] = Counter()
            for ym in run:
                for w in d["months"][ym]["why"]:
                    why[w["category"]] += w["extra"]
            out.append({"from": run[0], "to": run[-1], "months": len(run), "why": next((c for c, _ in why.most_common() if not matches_any(c, engine.profile.quiet_topics)), "")})
        run = []
    return out


# ---------- one sentence for every chart ----------
YES, NO, HOW = "yes", "no", "how"  # You can use it, only look at it, or it explains a method.


def _says(engine: BudgetEngine, lab: _Lab, d: dict[str, Any]) -> dict[str, dict[str, str]]:
    """What each chart means for your money, in one or two sentences with your own numbers, and whether you can rely on it."""
    fm, c, s, line, pca, pol = engine.profile.format_money, d["contest"], d["states"], d["line"], d["pca"], d["policy"]
    loud = lambda rows: [r["category"] for r in rows if not matches_any(r["category"], engine.profile.quiet_topics)]  # noqa: E731
    best, passed = next(r for r in c["rows"] if r["name"] == c["best"]), {r["name"]: r["passed"] for r in c["rows"]}
    use = lambda name: YES if passed[name] else NO  # noqa: E731
    out: dict[str, dict[str, str]] = {}

    def say(key: str, how: str, text: str) -> None:
        out[key] = {"use": how, "text": text}

    x = d["causes"]
    if x["available"]:
        names, top = loud(x["rows"])[:2], x["rows"][:2]
        share = sum(r["extra"] for r in x["rows"] if r["category"] in names) / x["extra"] * 100
        say("causes", YES, f"A costly month is about {fm(x['extra'])} dearer than an average one." + (f" {' and '.join(names)} make up {min(100, share):.0f}% of that." if names and share >= 10 else "") + (" Mostly these are single large purchases, not everyday spending." if statistics.fmean(r["single_pct"] for r in top) >= 50 else ""))
    if line["available"]:
        say("line", YES if line["clear"] else NO, f"A month of living costs about {fm(line['now'])} now. If this goes on, it will be {fm(max(0, line['now'] + line['per_year']))} in a year." if line["clear"] else f"A month of living costs about {fm(line['now'])}, and there is no clear way up or down.")
    if s["clear"]:
        last = s["phases"][-1] if s["phases"] else None
        gap = d["usual"] * max(0.0, s["level_pct"][1] - s["level_pct"][0]) / 100
        say("states", YES, f"In a costly phase, every month is about {fm(gap)} dearer than in a calm one." + (f" The last one went from {_label(last['from'])} to {_label(last['to'])}" + (f", mostly because of {last['why']}." if last["why"] else ".") if last else ""))
    else:
        say("states", NO, "Costly stretches like these also appear when your months are put in random order. So one costly month does not mean that more will follow.")
    if pca["available"]:
        names = [c for c in pca["together"] if not matches_any(c, engine.profile.quiet_topics)][:4]
        say("pca", YES if len(names) > 1 else NO, f"When one of these gets expensive, the others usually do too: {', '.join(names)}." if len(names) > 1 else "One category getting expensive says nothing about the others. Each one needs its own limit.")
    if pol["available"]:
        have = f"You hold {fm(pol['reserve'])}" if pol["reserve"] >= 0 else f"You owe {fm(-pol['reserve'])} more than you hold"
        say("policy", YES, f"{have}, and one month of needs is {fm(pol['need'])}. " + (f"So {pol['pause_now_pct']}% of your wants, about {fm(pol['wants'] * pol['pause_now_pct'] / 100)} a month, should wait." if pol["pause_now_pct"] else "So your wants do not have to wait.") + (" Even without any wants your months lose money, so fixed costs have to come down first." if pol["sinking"] else ""))

    say("contest", YES if c["passed"] else NO, (f"{best['name']} passed the test. Shown" if c["passed"] else "No method passed the test. Shown") + f" a costly and a normal month, {'it' if c['passed'] else 'the best one'} picks the costly one {best['auc'] * 100:.0f} times out of 100. Tossing a coin gets 50.")
    normal = c["tested"] - c["costly"]
    alarms = next(a for a, hit in best["roc"] if hit >= 0.5)
    say("roc", YES if c["passed"] else NO, f"To be warned of half of your {c['costly']} costly months by {_method(c['best'])}, you would also get about {alarms * normal:.0f} false alarm{'s' if round(alarms * normal) != 1 else ''} in {normal} normal months.")
    last = c["folds"][-1]["months"]
    loudest = sorted(last, key=lambda m: -m["chance"])[:3]
    say("folds", YES if c["passed"] and any(m["costly"] for m in loudest) else NO, f"Of the last {len(last)} months, {sum(m['costly'] for m in last)} were costly. The three strongest warnings were for {', '.join(_label(m['ym']) for m in sorted(loudest, key=lambda m: m['ym']))}, and {sum(m['costly'] for m in loudest) or 'none'} of them came true.")
    a = d["importance"]["after"]
    say("importance", YES if d["importance"]["clear"] else NO, f"After a costly month, the next one was costly {a['costly'][0]} of {a['costly'][1]} times. After a normal month, {a['normal'][0]} of {a['normal'][1]} times.")

    p = d["logistic"]
    say("logistic", use(LOGISTIC), f"Next month looks like a {p['next']['p'] * 100:.0f}% case. Of the {p['alike'][1]} past months that looked most like that, {p['alike'][0]} were costly.")
    p = d["neighbours"]
    say("neighbours", use("K-nearest neighbours"), f"Half of the {p['k']} months most like the coming one would cost between {fm(p['low'])} and {fm(p['high'])} today. Your usual month costs {fm(d['usual'])}.")
    p = d["svm"]
    mine, other = ("costly", "normal") if p["now"]["costly_side"] else ("normal", "costly")
    say("svm", use("Support vector machine"), f"Next month falls on the {mine} side. There, {p['sides'][mine][0]} of {p['sides'][mine][1]} months were really costly; on the other side, {p['sides'][other][0]} of {p['sides'][other][1]}.")
    p = d["tree"]["leaf"]
    say("tree", use("Decision tree"), f"Months with the same answers as the coming one would cost about {fm(p['today'])} today. {p['costly']} of {p['n']} were costly.")
    p = d["forest"]
    say("forest", use("Random forest"), f"Half of the trees say between {p['half'][0]}% and {p['half'][1]}%. " + ("They do not agree, so the average hides a guess." if p["half"][1] - p["half"][0] > 15 else "They mostly agree, but agreeing is not the same as being right." if not passed["Random forest"] else "They mostly agree."))
    p = d["boosting"]
    say("boosting", use("Gradient boosting"), f"{len(p['rounds'])} small questions move the chance from {p['start_pct']:.0f}% to {p['end_pct']:.0f}%. " + ("That is almost nothing: what you did lately says little about next month." if abs(p["end_pct"] - p["start_pct"]) < 5 else f"The largest push comes from \"{_low(p['moved'][0]['fact'])}\"."))
    p = d["network"]
    react = lambda p: "It hardly reacts." if abs(p["after_costly_pct"] - p["chance_pct"]) < 5 else "So it expects costly months to follow each other." if p["after_costly_pct"] > p["chance_pct"] else "So it expects a cheaper month after a costly one."  # noqa: E731
    say("network", use("Neural network"), f"It gives next month {p['chance_pct']:.0f}%. If last month had cost 50% more than usual, it would say {p['after_costly_pct']:.0f}%. {react(p)}")
    p = {**d["lstm"], "chance_pct": d["lstm"]["next"]["p"] * 100}
    say("lstm", use("LSTM"), f"It gives next month {p['chance_pct']:.0f}%. If last month had cost 50% more than usual, it would say {p['after_costly_pct']:.0f}%. {react(p)}")
    p = d["attention"]
    say("attention", use("Attention"), f"Weighed by how much they look like now, your past months point to about {fm(p['expected'])} for next month. Your usual month costs {fm(d['usual'])}.")

    p = d["descent"]
    say("descent", HOW, f"What it learned after {len(p['path']) - 1} steps: when \"{_low(p['name'])}\" is high, the chance of a costly month is {p['effect_pct'][1]}% instead of {p['effect_pct'][0]}%.")
    p = d["shrink"]
    say("shrink", HOW, "The less the model listens to your last months, the better it predicts. Your plain average is the best forecast you have." if p["best_skill_pct"] <= 1 else f"Listening a little helps: with a brake of {p['best']:g}, the error is {p['best_skill_pct']:.0f}% smaller than with your plain average.")
    p = d["balance"]
    zero, end = p["rows"][0]["new"], p["rows"][-1]["new"]
    worse = (end / zero - 1) * 100
    say("balance", HOW, (f"Asking nothing beats every question about your past. With {p['rows'][-1]['depth']} questions, the forecast gets {worse:.0f}% worse." if p["best"] == 0 else f"{p['best']} question{'s' if p['best'] != 1 else ''} about your past help. More of them make the forecast worse again.") + " Few rules last longer than many.")
    return out


# ---------- not about the question ----------
def _line(d: dict[str, Any]) -> dict[str, Any]:
    """The straight line through the last three years. Extreme months are drawn in full, but may not bend it."""
    yms, values = d["yms"][-36:], d["living"][-36:]
    calm = winsorize(values, 3.0)
    fit = ols_hac([[float(i)] for i in range(len(calm))], calm, 6)
    if fit is None:
        return {"available": False}
    (a, _), (b, se) = fit
    line = [a + b * i for i in range(len(calm))]
    total = statistics.pvariance(calm)
    return {"available": True, "points": [{"ym": m, "value": round(v, 2), "fit": round(f, 2)} for m, v, f in zip(yms, values, line)], "per_year": round(b * 12, 2), "error": round(2 * se * 12, 2), "clear": abs(b) > 2 * se,
            "typical_miss": round(statistics.median(abs(v - f) for v, f in zip(values, line)), 2), "explained_pct": round((1 - statistics.pvariance([v - f for v, f in zip(calm, line)]) / total) * 100 if total else 0.0, 1), "now": round(line[-1], 2)}


def _states(d: dict[str, Any]) -> dict[str, Any]:
    living, idx = d["living"], d["idx"]
    x = [math.log(max(living[i], 1.0) / max(statistics.median(living[i - 12:i]), 1.0)) for i in idx]
    x = winsorize(x, 5.0)
    m = two_states(x)
    # A few extreme months alone also look like a second state. Real phases need the order of the months.
    rng = random.Random(10)
    mixed = max(two_states(rng.sample(x, len(x)), 20)["gain"] for _ in range(19)) if m["gain"] > 0 else 0.0
    high = [p > 0.5 for p in m["high"]]
    streak = next((n for n in range(1, len(high)) if high[-1 - n] != high[-1]), len(high))
    show = max(0, len(idx) - 72)
    return {"clear": m["gain"] > max(0.0, mixed), "gain": round(m["gain"], 1), "mixed": round(mixed, 1), "months": [{"ym": d["yms"][i], "over_pct": round((math.exp(v) - 1) * 100, 1), "high": round(p, 3)} for i, v, p in list(zip(idx, x, m["high"]))[show:]],
            "level_pct": [round((math.exp(v) - 1) * 100, 1) for v in m["mean"]], "stay_pct": [round(v * 100, 1) for v in m["stay"]], "lasts": [round(1 / max(0.01, 1 - v), 1) for v in m["stay"]], "now": "costly" if high[-1] else "calm", "streak": streak,
            "share_pct": round(statistics.fmean(high) * 100, 1), "next_high_pct": round(m["next_high"] * 100, 1)}


def _pca(engine: BudgetEngine) -> dict[str, Any]:
    """Which categories rise and fall together? The slow trend is taken out first, or everything would simply follow prices."""
    months = engine.complete_months()[-60:]
    at = {m: i for i, m in enumerate(months)}
    spend: dict[str, list[float]] = defaultdict(lambda: [0.0] * len(months))
    for t in engine.transactions:
        if t.ym in at and t.kind not in ("transfer", "loan") and t.pillar != "Savings" and not t.once and not engine.profile.is_financing(t.category):
            spend[t.category][at[t.ym]] += t.spend
    often = sorted((c for c, v in spend.items() if sum(x > 0 for x in v) >= 0.6 * len(months)), key=lambda c: -sum(spend[c]))[:12]
    if len(months) < 36 or len(often) < 4:
        return {"available": False, "reason": "This needs three years with at least four categories that you pay in most months."}
    logs = [[math.log1p(max(0.0, v)) for v in spend[c]] for c in often]
    rest = [winsorize([v - s for v, s in zip(c, smooth(c))], 3.0) for c in logs]
    alike = correlation(rest)
    (first, a), (second, b) = directions(alike)
    rng, luck = random.Random(8), []
    for _ in range(60):
        luck.append(directions(correlation([rng.sample(c, len(c)) for c in rest]), 1, 60)[0][0])
    if sum(a) < 0:
        a = [-v for v in a]
    z = [[(v - statistics.fmean(c)) / (statistics.pstdev(c) or 1.0) for v in c] for c in rest]
    n, limit = len(often), sorted(luck)[int(len(luck) * 0.95)]
    spots = [{"ym": m, "x": round(dot(a, [c[i] for c in z]), 3), "y": round(dot(b, [c[i] for c in z]), 3)} for i, m in enumerate(months)]
    arrows = sorted(({"category": c, "x": round(p, 3), "y": round(q, 3)} for c, p, q in zip(often, a, b)), key=lambda r: -abs(r["x"]))
    # Arrows can look alike and still not move together, so the group is read from the correlations with the leading category.
    lead = max(range(n), key=lambda i: a[i])
    group = [often[i] for i in sorted(range(n), key=lambda i: -alike[lead][i]) if alike[lead][i] >= 0.35][:5]
    return {"available": True, "together": group if first > limit and len(group) > 1 else [], "share_pct": [round(first / n * 100, 1), round(second / n * 100, 1)], "luck_pct": round(limit / n * 100, 1), "clear": first > limit, "months": spots, "arrows": arrows}


def _policy(engine: BudgetEngine) -> dict[str, Any]:
    """Learn by trying: how many wants should wait at each size of the reserve? Tried on your own months, in random order."""
    months = engine.complete_months()[-36:]
    inside = set(months)
    flow: dict[str, Counter[str]] = {m: Counter() for m in months}
    for t in engine.transactions:
        if t.ym in inside and t.kind not in ("transfer", "loan"):
            flow[t.ym]["in"] += t.earned
            if t.pillar != "Savings":
                flow[t.ym]["wants" if t.pillar in ("Wants", "Luxury") and not t.once else "needs"] += t.spend
    unit = statistics.fmean(f["needs"] for f in flow.values()) if flow else 0.0
    wants = statistics.fmean(f["wants"] for f in flow.values()) if flow else 0.0
    if len(months) < 24 or unit <= 0 or wants <= 0 or not any(f["in"] for f in flow.values()):
        return {"available": False, "reason": "This needs two years with income, needs, and wants."}
    cost = float(engine.profile.rule("short_month_cost"))
    tries = [((f["in"] - f["needs"]) / unit, f["wants"] / unit) for f in flow.values()]
    totals = engine.net_worth_totals()
    reserve = totals["assets"] + totals["liabilities"]
    top = ZERO + 2 * min(18, max(6, math.ceil(reserve / unit) + 1))
    levels = range(top + 1)

    def outcome(level: int, action: int, case: tuple[float, float]) -> tuple[int, float, float, float]:
        """(lower level, chance of the next one, reward, money owed in months of needs). What is owed stays owed."""
        left = (level - ZERO) / 2 + case[0] - (1 - PAUSES[action]) * case[1]
        spot = min(top, max(0.0, left * 2 + ZERO))
        low = min(top - 1, int(spot))
        return low, spot - low, math.sqrt(1 - PAUSES[action]) - cost * max(0.0, -left), max(0.0, -left)

    seen: Counter[tuple[int, int]] = Counter()
    mixed = random.Random(2).sample(tries, len(tries))

    def act(level: int, action: int, rng: random.Random) -> tuple[int, float]:
        seen[level, action] += 1  # Every month comes equally often, so that luck with a few bad ones does not decide.
        low, up, reward, _ = outcome(level, action, mixed[seen[level, action] % len(mixed)])
        return low + (rng.random() < up), reward

    q = q_learning(len(levels), len(PAUSES), act)
    # Waiting has to be clearly worth it. Without this margin, chance decides wherever two choices are equally good.
    learned = [next(a for a in range(len(PAUSES)) if q[s][a] >= max(q[s]) - MARGIN) for s in levels]
    learned = [min(learned[:s + 1]) for s in levels]  # A larger reserve never asks for more waiting.
    table = [[[outcome(s, a, c) for c in tries] for a in range(len(PAUSES))] for s in levels]

    def value(s: int, a: int, v: list[float]) -> float:
        return statistics.fmean(r + 0.95 * ((1 - up) * v[low] + up * v[low + 1]) for low, up, r, _ in table[s][a])

    v = [0.0] * len(levels)
    for _ in range(150):
        v = [max(value(s, a, v) for a in range(len(PAUSES))) for s in levels]
    exact = [[value(s, a, v) for a in range(len(PAUSES))] for s in levels]
    agree = sum(max(exact[s]) - exact[s][learned[s]] < 2 * MARGIN for s in levels)  # A tie is not a mistake.

    now = min(top, max(0, round(reserve / unit * 2) + ZERO))

    def follow(rule: Callable[[int], int]) -> dict[str, float]:
        """Average result of two years with a rule, from today's reserve."""
        spread, short, kept = [float(s == now) for s in levels], 0.0, 0.0
        for _ in range(AHEAD):
            nxt = [0.0] * len(levels)
            for s, p in enumerate(spread):
                if p:
                    kept += p * (1 - PAUSES[rule(s)]) / AHEAD
                    for low, up, _, missing in table[s][rule(s)]:
                        short += p * (missing > 0) / len(tries)
                        nxt[low] += p * (1 - up) / len(tries)
                        nxt[low + 1] += p * up / len(tries)
            spread = nxt
        return {"short_months": round(short, 1), "kept_pct": round(kept * 100), "end": round(sum((s - ZERO) / 2 * p for s, p in enumerate(spread)), 1)}

    rules = [{"name": "Never pause", **follow(lambda s: 0)}, {"name": "Always pause everything", **follow(lambda s: 2)}, {"name": "What it learned", **follow(lambda s: learned[s])}]
    free = next((s for s in levels if all(learned[k] == 0 for k in range(s, len(levels)))), None)
    return {"available": True, "levels": [{"months": (s - ZERO) / 2, "pause_pct": round(PAUSES[learned[s]] * 100), "worth": [round(x - max(q[s]), 3) for x in q[s]]} for s in levels], "now": (now - ZERO) / 2, "pause_now_pct": round(PAUSES[learned[now]] * 100),
            "free_from": None if free is None else (free - ZERO) / 2, "sinking": rules[1]["end"] < 0, "reserve": round(reserve, 2), "need": round(unit, 2), "wants": round(wants, 2), "agree": agree, "rules": rules, "cost": cost, "tried": len(tries)}


# ---------- the list of twenty ----------
def _map(engine: BudgetEngine, d: dict[str, Any]) -> list[dict[str, Any]]:
    """(number, method, what it is, what it says about this ledger, verdict, panel or page)."""
    fm, rows = engine.profile.format_money, {r["name"]: r for r in d["contest"]["rows"]}
    quiet = engine.profile.quiet_topics
    say = lambda k: f"{rows[k]['next_pct']:.0f}% chance of a costly month. Ranks unseen months right in {rows[k]['auc'] * 100:.0f} of 100 pairs."  # noqa: E731
    test = lambda k: "Beats chance" if rows[k]["passed"] else "Not better than chance"  # noqa: E731
    line, p, s, pol = d["line"], d["pca"], d["states"], d["policy"]
    together = [c for c in p["together"] if not matches_any(c, quiet)][:3] if p["available"] else []
    items = [
        ("Linear regression", "A straight line through points", f"A month costs {fm(abs(line['per_year']))} {'more' if line['per_year'] >= 0 else 'less'} with every year, give or take {fm(line['error'])}." if line["available"] else "Not enough months.", "Clear" if line["available"] and line["clear"] else "Not clear", "chart-lab-line"),
        (LOGISTIC, "Turns facts into a chance", say(LOGISTIC), test(LOGISTIC), "chart-lab-logistic"),
        ("Gradient descent", "Learns by walking downhill", f"{len(d['descent']['path']) - 1} steps to the best weight for \"{_low(d['descent']['name'])}\".", "How it learns", "chart-lab-descent"),
        ("Regularisation", "Keeps weights small, so that noise is not learned", "The stronger the brake, the better: a sign that there is little to learn." if d["shrink"]["noise"] else f"A brake of {d['shrink']['best']:g} works best on unseen months.", "How it learns", "chart-lab-shrink"),
        ("Bias and variance", "Too simple misses, too complex memorises", f"{d['balance']['best']} question{'s' if d['balance']['best'] != 1 else ''} in a row work best on unseen months.", "How it learns", "chart-lab-balance"),
        ("K-nearest neighbours", "Looks at the months most like now", say("K-nearest neighbours"), test("K-nearest neighbours"), "chart-lab-neighbours"),
        ("Decision tree", "A few questions with yes or no", say("Decision tree"), test("Decision tree"), "chart-lab-tree"),
        ("Random forest", "Many trees vote", say("Random forest"), test("Random forest"), "chart-lab-forest"),
        ("Gradient boosting", "Each step repairs the last mistake", say("Gradient boosting"), test("Gradient boosting"), "chart-lab-boosting"),
        ("Support vector machine", "The widest gap between two groups", say("Support vector machine"), test("Support vector machine"), "chart-lab-svm"),
        ("K-means clustering", "Sorts months into kinds", "Your kinds of months are on the page ML, Forecast & Diagnostics.", "Already there", "forecast"),
        ("PCA", "The main directions in many numbers", (f"{', '.join(together)} rise and fall together." if len(together) > 1 else "One common pattern stands out." if p["clear"] else "No common pattern: your categories move on their own.") if p["available"] else p["reason"], "Clear" if p["available"] and p["clear"] else "Not clear", "chart-lab-pca"),
        ("Walk-forward testing", "Learns from the past, tested on what came next", f"{d['contest']['tested']} months were predicted without seeing them.", "The test", "chart-lab-folds"),
        ("ROC curve", "Hits against false alarms", f"The curve of {_method(d['contest']['best'])} covers {rows[d['contest']['best']]['auc'] * 100:.0f}% of the area. A coin toss covers 50%.", "The test", "chart-lab-roc"),
        ("Feature importance", "Which fact matters", f"\"{d['importance']['best']}\" matters most." if d["importance"]["clear"] else "No fact helps reliably on unseen months.", "The test", "chart-lab-importance"),
        ("Hidden Markov model", "States that you cannot see directly", f"You are in a {s['now']} phase for {s['streak']} month{'s' if s['streak'] != 1 else ''}." if s["clear"] else "Your months do not fall into two phases.", "Clear" if s["clear"] else "Not clear", "chart-lab-states"),
        ("Neural network", "Layers of small sums", say("Neural network"), test("Neural network"), "chart-lab-network"),
        ("LSTM", "A network with a memory", say("LSTM"), test("LSTM"), "chart-lab-lstm"),
        ("Attention", "Weighs every past month", say("Attention"), test("Attention"), "chart-lab-attention"),
        ("Reinforcement learning", "Learns a rule by trying", (f"With your reserve, pause {pol['pause_now_pct']}% of your wants." if pol["pause_now_pct"] else "With your reserve, no wants have to wait.") if pol["available"] else pol["reason"], "A rule to try" if pol["available"] else "Not enough data", "chart-lab-policy"),
    ]
    return [{"no": i, "method": m, "what": w, "answer": a, "verdict": v, "open": o} for i, (m, w, a, v, o) in enumerate(items, 1)]


# ---------- notes ----------
class LabNotes:
    """Adviser's notes for the ML Lab page; mixed into _PanelNotes."""

    e: BudgetEngine
    fm: Callable[[float], str]

    def _lab(self) -> dict[str, Any] | None:
        d = build_ml_lab(self.e)
        return d if d["available"] else None

    def _lab_part(self, name: str) -> dict[str, Any] | None:
        d = self._lab()
        return d[name] if d and d[name].get("available", True) else None

    def _lab_row(self, name: str) -> dict[str, Any] | None:
        d = self._lab()
        return next(r for r in d["contest"]["rows"] if r["name"] == name) if d else None

    def _lab_best(self) -> dict[str, Any] | None:
        d = self._lab()
        return self._lab_row(d["contest"]["best"]) if d else None

    def _lab_trust(self, name: str) -> str:
        """What to do with the answer of one method."""
        r = self._lab_row(name)
        if r and r["passed"]:
            return f"It beats chance, so take its {r['next_pct']:.0f}% seriously when you plan next month."
        return f"It ranked unseen months right in {r['auc'] * 100:.0f} of 100 pairs, and a coin toss gets 50. Look at the picture, but do not plan with its number." if r else ""

    def _lab_pairs(self, name: str) -> str | None:
        r = self._lab_row(name)
        if not r:
            return None
        gain = round(r["skill_pct"])
        return f"Tested on {self._lab()['contest']['tested']} months it had not seen: {r['auc'] * 100:.0f} of 100 pairs right, and " + (f"an error {abs(gain)}% {'smaller' if gain > 0 else 'larger'} than" if gain else "the same error as") + " simply using the share of costly months."

    def n_lab_kpis(self) -> Note | None:
        d = self._lab()
        if not d:
            return None
        c, r = d["contest"], d["risk"]
        if c["passed"]:
            return f"{sum(x['passed'] for x in c['rows'])} of 9 methods predict your costly months better than chance. {c['best']} is the best of those that passed.", f"Use the {r['probability_pct']:.0f}% for next month and keep a margin."
        return f"None of the 9 methods can predict your costly months. Your records do not show them coming, so the honest answer is the plain share: {r['probability_pct']:.0f}%.", "Prepare for a costly month at any time instead of trying to guess which one it will be."

    def d_lab_kpis(self) -> str | None:
        d = self._lab()
        return d and f"A month is costly when it is 20% above the middle month of the year before, now {self.fm(d['risk']['threshold'])} without money put into savings. {d['contest']['costly']} of the {d['contest']['tested']} tested months were."

    def n_table_lab_map(self) -> Note | None:
        d = self._lab()
        if not d:
            return None
        clear = [m["method"] for m in d["map"] if m["verdict"] in ("Clear", "Beats chance")]
        return (f"{len(clear)} of the 20 methods found something clear in your ledger: {', '.join(clear)}." if clear else "None of the 20 methods found a clear pattern in your ledger."), "Act on the clear ones first. The others show how a method thinks, not what you should do."

    def d_table_lab_map(self) -> str | None:
        return self._lab() and "Nine methods answer the same question, five explain how learning and testing work, and six describe your money in another way."

    def n_chart_lab_causes(self) -> Note | None:
        x = self._lab_part("causes")
        if not x:
            return None
        rows = [r for r in x["rows"] if not matches_any(r["category"], self.e.profile.quiet_topics)]
        if not rows:
            return "Your costly months come from single events, not from everyday spending.", "Keep a reserve for events, and leave your daily budget as it is."
        top = max(rows, key=lambda r: (r["months"], r["extra"]))
        return (f"{top['category']} is the most frequent reason: it stood out in {top['months']} of {x['costly']} costly months.",
                f"Put money aside for {top['category']} every month, because it comes in large single payments." if top["single_pct"] >= 50 else f"Before you pay more than usual for {top['category']}, look at what else is due in the same month.")

    def d_chart_lab_causes(self) -> str | None:
        x = self._lab_part("causes")
        rows = [r for r in x["rows"] if not matches_any(r["category"], self.e.profile.quiet_topics)][:4] if x else []
        return x and (f"{x['costly']} costly months since {_label(x['from'])}. Above their average of the year before: " + ", ".join(f"{r['category']} {self.fm(r['extra'])}" for r in rows) + "." if rows else f"{x['costly']} costly months since {_label(x['from'])}.")

    def n_chart_lab_contest(self) -> Note | None:
        c = self._lab_part("contest")
        if not c:
            return None
        best = self._lab_best()
        if c["passed"]:
            text = f"{best['name']} ranks {best['auc'] * 100:.0f} of 100 pairs of months in the right order."
            if best["auc"] > c["limit"]:
                return f"{text} With nine tries, luck reaches {c['limit'] * 100:.0f}.", "Trust only the methods marked green."
            return f"{text} It was chosen before the contest, so that is enough for it. The other eight would need more than {c['limit'] * 100:.0f}.", "Trust only the methods marked green."
        return f"The best of the nine, {_method(best['name'])}, ranks {best['auc'] * 100:.0f} of 100 pairs right. With nine tries, luck alone reaches {c['limit'] * 100:.0f}.", "Do not pay for an app that promises to foresee such months. Keep a reserve instead."

    def d_chart_lab_contest(self) -> str | None:
        c = self._lab_part("contest")
        return c and f"{c['tested']} months from {_label(c['from'])} to {_label(c['to'])}. If the methods knew nothing, the best of nine would do at least this well in {c['p_value'] * 100:.0f} of 100 cases."

    def n_chart_lab_folds(self) -> Note | None:
        c = self._lab_part("contest")
        if not c:
            return None
        last = c["folds"][-1]
        n = sum(m["costly"] for m in last["months"])
        return f"In the latest test, {n} of {len(last['months'])} months were costly.", "Whenever somebody shows you a prediction, ask for this test: was it made before the result was known?"

    def d_chart_lab_folds(self) -> str | None:
        c = self._lab_part("contest")
        return c and f"The first test knew {c['folds'][0]['known']} months, the last one {c['folds'][-1]['known']}. The shade is the chance given by {_method(c['best'])}, {'the best method that passed the test' if c['passed'] else 'the best of the nine'}."

    def n_chart_lab_roc(self) -> Note | None:
        c = self._lab_part("contest")
        if not c:
            return None
        hits = max((y for x, y in self._lab_best()["roc"] if x <= 0.25), default=0.0)
        return f"If you accept a false alarm in one of four normal months, {_method(self._lab_best()['name'])} catches {hits * 100:.0f}% of the costly ones. Guessing catches 25%.", "An alarm is worth having only if it catches far more than guessing." if hits < 0.5 else "Use it as a reminder to check your plan, not as a certainty."

    def d_chart_lab_roc(self) -> str | None:
        c = self._lab_part("contest")
        return c and "Area under each curve: " + ", ".join(f"{r['name']} {r['auc'] * 100:.0f}%" for r in c["rows"][:4]) + "."

    def n_chart_lab_importance(self) -> Note | None:
        i = self._lab_part("importance")
        if not i:
            return None
        return (f"\"{i['best']}\" helps the forest most on unseen months.", "Look at this fact first when you plan a month.") if i["clear"] else ("No fact helps reliably. " + ("Mixing any of them up changes the result by no more than luck does." if i["passed"] else "The forest itself did not beat chance, so what it listens to is no help either."), "Last month and the season tell you little about the next one, so do not relax after a cheap month.")

    def d_chart_lab_importance(self) -> str | None:
        i = self._lab_part("importance")
        return i and "Loss in points when a fact is mixed up: " + ", ".join(f"{_low(r['fact'])} {r['drop'] * 100:+.0f} ({r['low'] * 100:+.0f} to {r['high'] * 100:+.0f})" for r in i["rows"]) + "."

    def n_chart_lab_line(self) -> Note | None:
        x = self._lab_part("line")
        if not x:
            return None
        if not x["clear"]:
            return "A straight line finds no clear rise or fall in your cost of living over three years.", "Your level is steady, so a fixed monthly budget works."
        return f"A month of living costs about {self.fm(abs(x['per_year']))} {'more' if x['per_year'] > 0 else 'less'} with every year that passes.", "Plan next year with this rise, or decide now which part of it you do not want." if x["per_year"] > 0 else "Move what you no longer spend into savings before it finds another use."

    def d_chart_lab_line(self) -> str | None:
        x = self._lab_part("line")
        return x and f"The likely range is {self.fm(x['per_year'] - x['error'])} to {self.fm(x['per_year'] + x['error'])}. The line explains {x['explained_pct']:.0f}% of the ups and downs, and a normal month is {self.fm(x['typical_miss'])} away from it."

    def n_chart_lab_logistic(self) -> Note | None:
        x = self._lab_part("logistic")
        return x and (f"Next month gets {x['next']['p'] * 100:.0f}% from the S-curve. In the quarter of months with the highest chances, {x['top_quarter_pct']:.0f}% were really costly, against {x['base_pct']:.0f}% of all.", self._lab_trust(LOGISTIC))

    def d_chart_lab_logistic(self) -> str | None:
        x = self._lab_part("logistic")
        return x and "Pull of each fact: " + ", ".join(f"{_low(w['name'])} {w['weight']:+.2f}" for w in sorted(x["weights"], key=lambda w: -abs(w["weight"]))) + f". {self._lab_pairs(LOGISTIC)}"

    def n_chart_lab_descent(self) -> Note | None:
        x = self._lab_part("descent")
        if not x:
            return None
        gain = (x["path"][0]["loss"] - x["path"][-1]["loss"]) / x["path"][0]["loss"] * 100
        half = next(i for i, p in enumerate(x["path"]) if p["loss"] <= (x["path"][0]["loss"] + x["path"][-1]["loss"]) / 2)
        return f"{len(x['path']) - 1} small steps cut the error by {gain:.0f}%. " + ("Half of that came with the first one." if half <= 1 else f"Half of that came in the first {half}."), "It works for a budget too: change one amount, look at the result after a month, and take the next small step."

    def d_chart_lab_descent(self) -> str | None:
        x = self._lab_part("descent")
        return x and f"The weight for \"{_low(x['name'])}\" goes from {x['path'][0]['weight']:.2f} to {x['path'][-1]['weight']:.2f}. The lowest point is at {x['best']:.2f}."

    def n_chart_lab_shrink(self) -> Note | None:
        x = self._lab_part("shrink")
        if not x:
            return None
        if x["best_skill_pct"] <= 1:
            return "The model does best when its weights are pressed almost to zero. There is little in these facts to learn from.", "When only a strong brake helps, use the plain average and keep a margin."
        return f"A brake of {x['best']:g} works best on unseen months and makes the error {x['best_skill_pct']:.0f}% smaller.", "Prefer simple rules for your money. They hold up better in new months than clever ones."

    def d_chart_lab_shrink(self) -> str | None:
        x = self._lab_part("shrink")
        return x and "Error against the plain share, on unseen months: " + ", ".join(f"brake {s['lam']:g} {s['skill_pct']:+.0f}%" for s in x["steps"]) + "."

    def n_chart_lab_balance(self) -> Note | None:
        x = self._lab_part("balance")
        if not x:
            return None
        a, b = x["rows"][0], x["rows"][-1]
        known, new = (1 - b["known"] / a["known"]) * 100, (b["new"] / a["new"] - 1) * 100
        return (f"With {b['depth']} questions the tree knows its own months {known:.0f}% better, but new months {abs(new):.0f}% {'worse' if new > 0 else 'better'}.",
                "A perfect explanation of last year is not a plan for next year. Keep your rules few." if new > 0 else f"{x['best']} question{'s' if x['best'] != 1 else ''} are enough. More detail adds little.")

    def d_chart_lab_balance(self) -> str | None:
        x = self._lab_part("balance")
        return x and f"The error on unseen months is lowest with {x['best']} question{'s' if x['best'] != 1 else ''}" + (", which means no question at all: the plain share of costly months." if x["best"] == 0 else ".")

    def n_chart_lab_neighbours(self) -> Note | None:
        x = self._lab_part("neighbours")
        return x and (f"{_label(x['closest'])} started most like the coming month. Of the {x['k']} most similar months, {x['costly']} turned out costly.", self._lab_trust("K-nearest neighbours"))

    def d_chart_lab_neighbours(self) -> str | None:
        x = self._lab_part("neighbours")
        return x and f"The similar months ended {x['typical_over_pct']:+.0f}% against their usual level. {self._lab_pairs('K-nearest neighbours')}"

    def n_chart_lab_tree(self) -> Note | None:
        x = self._lab_part("tree")
        return x and ((f"After {len(x['path'])} question{'s' if len(x['path']) != 1 else ''}, next month lands in a group of {x['leaf']['n']} months. {x['leaf']['costly']} of them were costly." if x["path"] else "The tree finds no question that is worth asking."), self._lab_trust("Decision tree"))

    def d_chart_lab_tree(self) -> str | None:
        x = self._lab_part("tree")
        return x and "; ".join(f"{p['ask']} {p['answer'].capitalize()}" for p in x["path"]) + f". {self._lab_pairs('Decision tree')}"

    def n_chart_lab_forest(self) -> Note | None:
        x = self._lab_part("forest")
        return x and (f"{x['above']} of {len(x['votes'])} trees see a higher risk than usual for next month. Their average is {x['average_pct']:.0f}%, and {x['base_pct']:.0f}% of all your months were costly.", self._lab_trust("Random forest"))

    def d_chart_lab_forest(self) -> str | None:
        x = self._lab_part("forest")
        return x and f"The single trees say anything from {min(x['votes']):.0f}% to {max(x['votes']):.0f}%, which shows how unsure one tree is. {self._lab_pairs('Random forest')}"

    def n_chart_lab_boosting(self) -> Note | None:
        x = self._lab_part("boosting")
        if not x:
            return None
        top = x["moved"][0]
        return f"It starts at {x['start_pct']:.0f}%, the share of all your months that were costly, and ends at {x['end_pct']:.0f}% for next month. \"{top['fact']}\" moves it most, by {top['points']:+.0f} points.", self._lab_trust("Gradient boosting")

    def d_chart_lab_boosting(self) -> str | None:
        x = self._lab_part("boosting")
        return x and "Moved by " + ", ".join(f"{_low(m['fact'])} {m['points']:+.1f}" for m in x["moved"]) + f" points. {self._lab_pairs('Gradient boosting')}"

    def n_chart_lab_svm(self) -> Note | None:
        x = self._lab_part("svm")
        return x and (f"The line puts {x['right_pct']:.0f}% of your months on the right side. {x['support']} of {len(x['points'])} months lie inside the gap or on the wrong side, so the two groups {'overlap' if x['support'] > len(x['points']) / 2 else 'are fairly separate'}.", self._lab_trust("Support vector machine"))

    def d_chart_lab_svm(self) -> str | None:
        x = self._lab_part("svm")
        return x and f"Next month falls on the {'costly' if x['now']['costly_side'] else 'normal'} side. The picture uses two facts; the method in the contest uses all of them. {self._lab_pairs('Support vector machine')}"

    def n_chart_lab_network(self) -> Note | None:
        x = self._lab_part("network")
        return x and (f"This small network has {x['weights']} weights to learn from {x['months']} months, and gives next month {x['chance_pct']:.0f}%.", self._lab_trust("Neural network"))

    def d_chart_lab_network(self) -> str | None:
        return self._lab_pairs("Neural network")

    def n_chart_lab_lstm(self) -> Note | None:
        x = self._lab_part("lstm")
        return x and (f"The memory keeps about {x['keep'] * 100:.0f}% from one month to the next, so half of it is gone after {x['half_life']:g} months.", self._lab_trust("LSTM"))

    def d_chart_lab_lstm(self) -> str | None:
        return self._lab_pairs("LSTM")

    def n_chart_lab_attention(self) -> Note | None:
        x = self._lab_part("attention")
        if not x:
            return None
        n = len(x["rows"])
        spread = x["months_that_count"] > n / 2
        return (f"No month stands out: the attention is spread over about {x['months_that_count']} of {n} months." if spread else f"{_label(x['top'][0]['ym'])} gets the most attention, with {x['top'][0]['weight_pct']:.0f}%. About {x['months_that_count']} months count."), self._lab_trust("Attention")

    def d_chart_lab_attention(self) -> str | None:
        x = self._lab_part("attention")
        return x and "Most weight: " + ", ".join(f"{_label(r['ym'])} {r['weight_pct']:.1f}%" for r in x["top"]) + f". {self._lab_pairs('Attention')}"

    def n_chart_lab_states(self) -> Note | None:
        x = self._lab_part("states")
        if not x:
            return None
        if not x["clear"]:
            return "Your months do not fall into a calm and a costly phase. They simply go up and down.", "One reserve for the whole year is enough. You do not have to prepare for a long costly phase."
        return (f"You are in a {x['now']} phase for {x['streak']} month{'s' if x['streak'] != 1 else ''}. A costly phase usually lasts about {x['lasts'][1]:g} months, a calm one {x['lasts'][0]:g}.",
                "Use the calm phase to fill the reserve; it has to last for months and not for one bill." if x["now"] == "calm" else "Plan for several more months like this one, not for a quick return to normal.")

    def d_chart_lab_states(self) -> str | None:
        x = self._lab_part("states")
        return x and f"Typical level against the year before: calm {x['level_pct'][0]:+.0f}%, costly {x['level_pct'][1]:+.0f}%. {x['share_pct']:.0f}% of all months belong to the costly phase. " + (f"The phases explain your months better than their random order does ({x['gain']:.0f} against at most {x['mixed']:.0f})." if x["clear"] else "In random order, your months look just the same to the model.")

    def n_chart_lab_pca(self) -> Note | None:
        x = self._lab_part("pca")
        if not x:
            return None
        names = [c for c in x["together"] if not matches_any(c, self.e.profile.quiet_topics)][:4]
        if len(names) < 2:
            return "Your categories go up and down on their own. No common pattern is stronger than luck.", "Plan each category for itself. A cut in one will not pull the others down."
        return f"{', '.join(names)} rise and fall together.", "Give these categories one common limit, because they come in the same months."

    def d_chart_lab_pca(self) -> str | None:
        x = self._lab_part("pca")
        return x and f"The strongest direction holds {x['share_pct'][0]:.0f}% of all movement and the second {x['share_pct'][1]:.0f}%. The same amounts in random order reach {x['luck_pct']:.0f}%."

    def n_chart_lab_policy(self) -> Note | None:
        x = self._lab_part("policy")
        if not x:
            return None
        learned = x["rules"][2]
        now = f"You {'hold' if x['now'] >= 0 else 'owe'} {'at least' if -x['now'] == ZERO / 2 else 'about'} {abs(x['now']):g} months of needs"
        text = f"{now}. At this level the rule is to pause {x['pause_now_pct']}% of your wants." if x["pause_now_pct"] else f"{now}. At this level no wants have to wait."
        return text, (f"Your months lose money even without any wants, so pausing them is not enough. Work on the fixed costs on the Goal Planner." if x["sinking"] else f"From {x['free_from']:g} months of needs on, spend on wants freely." if x["free_from"] is not None and x["pause_now_pct"] else f"With this rule, {learned['short_months']:g} of the next {AHEAD} months would end in debt.")

    def d_chart_lab_policy(self) -> str | None:
        x = self._lab_part("policy")
        return x and f"Two years, from today's level: " + "; ".join(f"{_low(r['name'])} {r['short_months']:g} months in debt with {r['kept_pct']}% of the wants kept" for r in x["rules"]) + f". One month of needs is {self.fm(x['need'])}, and wants are {self.fm(x['wants'])}. An exact calculation agrees at {x['agree']} of {len(x['levels'])} levels."
