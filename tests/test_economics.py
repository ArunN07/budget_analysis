import json
import random
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app.economics import build_economics, build_mover_payees
from app.stats import autocorrelation_test, mann_kendall_p, ols_hac, theil_sen
from tests.test_metrics import make_engine
from tests.test_models import household

TODAY = date(2026, 7, 10)


def months(n):
    return [f"{y}-{m + 1:02d}" for y, m in (divmod(2026 * 12 + 5 - i, 12) for i in range(n - 1, -1, -1))]


class StatsTests(unittest.TestCase):
    def test_regression_finds_the_slope_whatever_the_units(self):
        rng = random.Random(1)
        x = [rng.gauss(200000, 50000) for _ in range(120)]
        (_, _), (b, se) = ols_hac([[v] for v in x], [0.4 * v + rng.gauss(0, 9000) for v in x], 3)
        self.assertAlmostEqual(b, 0.4, delta=0.03)
        self.assertLess(se, 0.05)
        self.assertIsNone(ols_hac([[1.0]] * 20, [2.0] * 20, 2))  # Income that never changes explains nothing.

    def test_trend_and_no_trend(self):
        self.assertEqual(theil_sen([1, 2, 3, 400, 5]), 1)
        self.assertLess(mann_kendall_p(list(range(20))), 0.001)
        self.assertGreater(mann_kendall_p([3, 1, 2, 3, 1, 2, 3, 1, 2]), 0.3)

    def test_random_months_have_no_memory_although_a_trend_was_removed(self):
        rng = random.Random(4)
        noise = autocorrelation_test([rng.gauss(0, 1) for _ in range(150)], 12)
        self.assertLessEqual(sum(not lo <= r <= hi for r, lo, hi in noise), 1)
        yearly = autocorrelation_test([10 * (i % 12 == 3) + rng.random() for i in range(150)], 12)
        self.assertGreater(yearly[11][0], yearly[11][2])


class EconomicsTests(unittest.TestCase):
    def build(self, rows, **kw):
        d = build_economics(make_engine(self, rows, today=TODAY, **kw))
        json.dumps(d)
        return d

    def test_a_short_ledger_says_what_is_missing(self):
        for rows in ([], [("2026-06-01", "B", "Food", "x", -1, "p")], [(f"{m}-05", "B", "Food", "x", -1, "p") for m in months(12)]):
            self.assertFalse(self.build(rows)["available"])
        self.assertTrue(self.build([(f"{m}-05", "B", "Food", "x", -1, "p") for m in months(30)])["available"])  # No income at all must not break it.

    def test_same_payee_at_a_higher_price_is_inflation_but_a_larger_allowance_is_not(self):
        rows = []
        for i, m in enumerate(months(36)):
            price = 100 if i < 24 else 110
            rows += [(f"{m}-{d:02d}", "B", "Utilities", "x", -price, f"Shop {d}") for d in range(1, 8)]
            rows += [(f"{m}-20", "B", "Family Needs", "x", -(100 if i < 24 else 900), "Mother"), (f"{m}-28", "B", "Salary", "Pay", 5000, "Employer")]
        d = self.build(rows)
        self.assertEqual((d["prices"]["latest_pct"], d["prices"]["clear"], d["prices"]["years"][-1]["items"]), (10.0, True, 7))
        self.assertAlmostEqual(d["income"]["real_raise_pct"], -9.1, delta=0.1)

    def test_change_splits_exactly_into_number_and_size(self):
        rows = [(f"{m}-{d:02d}", "B", "Snacks", "x", -(10 if i < 12 else 15), "Cafe") for i, m in enumerate(months(24)) for d in range(1, 3 if i < 12 else 5)]
        rows += [(f"{m}-28", "B", "Investments", "x", -1000, "Fund") for m in months(24)[12:]]
        engine = make_engine(self, rows, today=TODAY)
        d = build_economics(engine)["movers"]
        self.assertEqual([(r["category"], r["change"], r["volume"], r["size"]) for r in d["rows"]], [("Snacks", 480, 300, 180)])  # Savings are not spending.
        self.assertEqual(build_mover_payees(engine, "Snacks")["rows"][0]["category"], "Cafe")
        self.assertEqual(build_mover_payees(engine, "Nothing")["rows"], [])

    def test_a_surprise_month_is_found_and_named(self):
        d = self.build(household())
        surprises = {p["ym"]: p["why"] for p in d["signal"]["points"] if p["surprise"]}
        self.assertIn("2026-05", surprises)
        for p in d["signal"]["points"]:
            self.assertAlmostEqual(p["trend"] + p["season"] + p["rest"], p["value"], delta=0.05)

    def test_monthly_balances_are_averages_that_end_at_todays_balance(self):
        rows = [r for m in months(30) for r in ((f"{m}-01", "B", "Salary", "Pay", 3000, "E"), (f"{m}-02", "B", "Rent", "x", -2990, "O"))]
        d = self.build(rows, balances=[("B", "Savings", 300)])
        runway = next(s for s in d["vitals"]["signs"] if s["key"] == "runway")
        self.assertLess(runway["now"], 0.2)  # Not the one month that the day after payday would show.

    def test_notes_do_not_name_quiet_topics(self):
        from app.advisor import build_panel_notes

        notes = build_panel_notes(make_engine(self, household(), today=TODAY), None, None, None, True, True)
        eco = {k: v for k, v in notes.items() if "eco-" in k}
        self.assertGreaterEqual(len(eco), 10)
        self.assertNotIn("divorce", json.dumps(eco).lower())


if __name__ == "__main__":
    unittest.main()
