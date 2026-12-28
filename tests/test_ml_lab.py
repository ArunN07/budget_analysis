import json
import math
import random
import re
import unittest
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import learners, server
from app.advisor import _PanelNotes, build_panel_notes
from app.ml_lab import METHODS, _Lab, build_ml_lab
from app.predictive import build_month_risk, month_risk_data
from app.solutions.lab import LabSolutions
from tests.test_metrics import make_engine
from tests.test_models import household
from tests.test_server import call


def table(kind, n=170):
    rng = random.Random(5)
    rows = [[rng.gauss(0, 1) for _ in range(5)] for _ in range(n)]
    label = {"line": lambda r: r[0] + 0.5 * r[1] + rng.gauss(0, 0.6) > 0.6, "corners": lambda r: (r[0] > 0) != (r[1] > 0), "noise": lambda r: rng.random() < 0.3}[kind]
    return rows, [int(label(r)) for r in rows]


def score(method, kind):
    """Learns from 100 rows, and is scored on the 70 after them."""
    rows, y = table(kind)
    m = method(rows[:100], y[:100])
    return learners.auc([m.chance(rows[:i + 1]) for i in range(100, 170)], y[100:])


class LearnerTests(unittest.TestCase):
    def test_every_method_finds_a_real_pattern_and_none_in_noise(self):
        for name, method in METHODS.items():
            with self.subTest(name):
                self.assertGreater(score(method, "line"), 0.8)
                self.assertLess(abs(score(method, "noise") - 0.5), 0.15)

    def test_only_curved_methods_solve_what_no_line_can(self):
        self.assertGreater(score(learners.Network, "corners"), 0.85)
        self.assertGreater(score(learners.Forest, "corners"), 0.75)
        self.assertLess(score(learners.Svm, "corners"), 0.65)

    def test_the_lstm_gradient_is_the_slope_of_its_error(self):
        rng = random.Random(1)
        rows, y = [[rng.gauss(0, 1) for _ in range(3)] for _ in range(9)], [rng.randrange(2) for _ in range(9)]
        m = learners.Lstm(rows, y, rounds=2)

        def error(w):
            with mock.patch.object(m, "w", w):
                return sum(-math.log(t[9] if a else 1 - t[9]) for t, a in zip(m._run(rows), y)) / len(y) + 0.005 * sum(v * v for v in w)

        for i, g in enumerate(m._gradient(rows, y)):
            up, down = ([v + (d if k == i else 0) for k, v in enumerate(m.w)] for d in (1e-5, -1e-5))
            self.assertAlmostEqual((error(up) - error(down)) / 2e-5, g, places=6)

    def test_hidden_states_are_found_and_not_invented(self):
        rng, state, x, true = random.Random(3), 0, [], []
        for _ in range(160):
            state = int(rng.random() < (0.8 if state else 0.1))
            true.append(state)
            x.append(rng.gauss(0.7 * state, 0.18))
        m = learners.two_states(x)
        self.assertGreater(sum((p > 0.5) == bool(t) for p, t in zip(m["high"], true)), 150)
        self.assertGreater(m["gain"], 0)
        self.assertLess(learners.two_states([rng.gauss(0, 0.3) for _ in range(160)])["gain"], 0)

    def test_directions_are_eigenvectors(self):
        values = [v for v, _ in learners.directions([[2, 1, 0], [1, 2, 1], [0, 1, 2]], 3)]
        for got, want in zip(values, (2 + math.sqrt(2), 2, 2 - math.sqrt(2))):
            self.assertAlmostEqual(got, want, places=4)


class LabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = household(9, seed=4)

    def setUp(self):
        self.e = make_engine(self, self.rows)
        self.d = build_ml_lab(self.e)

    def test_no_method_sees_the_months_it_is_tested_on(self):
        """A different last month may only change what is predicted for it, not anything before."""
        last = max(r[0] for r in self.rows if r[0] < "2026-07")[:7]
        other = make_engine(self, [(*r[:4], r[4] * 5, *r[5:]) if r[0].startswith(last) and r[2] == "Shopping" else r for r in self.rows])
        a, b = ([m for f in build_ml_lab(e)["contest"]["folds"] for m in f["months"]] for e in (self.e, other))
        self.assertEqual(a[-1]["ym"], last)
        if build_ml_lab(other)["contest"]["best"] == self.d["contest"]["best"]:
            self.assertEqual([m["chance"] for m in a[:-1]], [m["chance"] for m in b[:-1]])
        self.assertEqual(month_risk_data(self.e)["preds"][:-1], month_risk_data(other)["preds"][:-1])

    def test_the_lab_and_the_month_clock_agree(self):
        risk, row = build_month_risk(self.e), next(r for r in self.d["contest"]["rows"] if r["name"] == "Logistic regression")
        self.assertEqual((self.d["risk"], round(row["auc"], 2), row["passed"]), (risk, risk["auc"], risk["useful"]))

    def test_months_with_the_same_season_look_the_same(self):
        """sin() differs between September and November in the last digit, and a tree would split on that."""
        d = month_risk_data(self.e)
        for name, column, count in (("April", 4, 7), ("January", 5, 7)):
            with self.subTest(name):
                self.assertEqual(len({r[column] for r in d["xs"].values()}), count)

    def test_twenty_methods_and_each_opens_something(self):
        self.assertEqual([m["no"] for m in self.d["map"]], list(range(1, 21)))
        self.assertLessEqual({m["open"] for m in self.d["map"]}, server.TAB_IDS["mlab"] | server.TABS)

    def test_debt_stays_and_a_larger_reserve_never_means_more_waiting(self):
        p = self.d["policy"]
        self.assertGreaterEqual(p["agree"], 22)
        never, always, learned = p["rules"]
        self.assertLessEqual(always["short_months"], learned["short_months"])
        self.assertLessEqual(learned["short_months"], never["short_months"])
        self.assertLess(never["end"], always["end"])

    def test_notes_say_so_when_nothing_beats_chance(self):
        notes = build_panel_notes(self.e, None, None, None, True, True)
        lab = {k: v for k, v in notes.items() if "lab-" in k}
        self.assertEqual(len(lab), 23)
        self.assertTrue(all(n["solution"] and n["detail"] for n in lab.values()), [k for k, n in lab.items() if not (n["solution"] and n["detail"])])
        panel = {m["method"]: m["open"] for m in self.d["map"]}
        for r in self.d["contest"]["rows"]:
            with self.subTest(r["name"]):
                self.assertIn("It beats chance" if r["passed"] else "do not plan with its number", lab[panel[r["name"]]]["action"])

    def test_every_chart_has_a_sentence_that_fits_its_test(self):
        page = (Path(server.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
        says = self.d["says"]
        self.assertEqual(set(re.findall(r'data-says="(\w+)"', page)), {i[len("chart-lab-"):] for i in server.TAB_IDS["mlab"] if i.startswith("chart-lab-")})
        self.assertEqual(set(re.findall(r'data-says="(\w+)"', page)), set(says))
        self.assertNotRegex(json.dumps(says), r"(?i)divorce|lawyer|\bnan\b|None")
        panel = {m["method"]: m["open"][len("chart-lab-"):] for m in self.d["map"]}
        for r in self.d["contest"]["rows"]:
            self.assertEqual(says[panel[r["name"]]]["use"], "yes" if r["passed"] else "no", r["name"])

    def test_only_a_method_that_passed_is_recommended(self):
        """Logistic regression may pass its own test while a luckier method ranks higher."""
        d = month_risk_data(self.e)
        for useful in (True, False):
            lab = _Lab(d)
            c = lab.contest(useful)
            rows = {r["name"]: r for r in c["rows"]}
            self.assertEqual(rows[c["best"]]["passed"], c["passed"])
            if not c["passed"]:
                self.assertEqual(c["best"], c["rows"][0]["name"])
        rows["Random forest"]["passed"] = False  # What a guessing method listens to is no help.
        self.assertFalse(any(r["helps"] for r in lab.importance(c)["rows"]))

    def test_the_reasons_of_costly_months_add_up(self):
        c = self.d["causes"]
        self.assertAlmostEqual(sum(r["extra"] for r in c["rows"]) + c["rest"], c["extra"], delta=0.1)
        may = self.d["months"]["2026-05"]  # A laptop and a lawyer.
        self.assertEqual([w["category"] for w in may["why"]], ["Divorce Expenses", "Shopping"])
        self.assertTrue(may["costly"])
        for ym, m in self.d["months"].items():
            self.assertAlmostEqual(m["cost"], sum(t.spend for t in self.e.transactions if t.ym == ym and t.kind not in ("transfer", "loan") and (t.pillar != "Savings" or self.e.profile.is_financing(t.category))), delta=0.1)

    def test_a_large_reserve_ends_all_waiting(self):
        """The scale grows with the reserve, so that 40 calm months in the bank are not treated like six."""
        rows = [r for r in household(6) if r[2] != "Divorce Expenses" and r[3] != "Laptop"]
        for money, pause in ((0, True), (2_000_000, False)):
            p = build_ml_lab(make_engine(self, rows, balances=[("Bank", "Savings", money), ("Card", "Credit Card", 0)]))["policy"]
            self.assertEqual(p["pause_now_pct"] > 0, pause)
            waits = [x["pause_pct"] for x in p["levels"]]
            self.assertEqual(waits, sorted(waits, reverse=True))
            self.assertGreaterEqual(p["agree"], len(waits) - 3)

    def test_helpers_do_not_replace_those_of_other_pages(self):
        own = {n for n in vars(LabSolutions) if not n.startswith("__")}
        others = {n for c in _PanelNotes.__mro__ if c is not LabSolutions for n in vars(c)}
        self.assertEqual(own & others, set())

    def test_the_endpoint_answers_on_any_ledger(self):
        status, body = call("GET", "/api/ml-lab")
        self.assertEqual(status, 200)
        self.assertIn("available", json.loads(body))
