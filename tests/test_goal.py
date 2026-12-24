import json
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.advisor import _PanelNotes, build_panel_notes
from app.goal import build_goal, build_goal_payees
from app.profile import FinanceProfile, clean_goal
from tests.test_metrics import make_engine
from tests.test_server import call

TODAY = date(2026, 7, 10)
FLAT = {"return_pct": 0, "income_growth_pct": 0, "price_rise_pct": 0, "return_range": 0}


def months(n):
    return [f"{y}-{m + 1:02d}" for y, m in (divmod(2026 * 12 + 5 - i, 12) for i in range(n - 1, -1, -1))]


def ledger(n=48):
    """Income 100,000; rent and EMI fixed; shopping and food that were lower in an earlier year."""
    rows = []
    for i, m in enumerate(months(n)):
        now = i >= n - 24
        rows += [
            (f"{m}-01", "B", "Salary", "Pay", 100000, "Employer"), (f"{m}-02", "B", "House Rent", "Rent", -20000, "Owner"), (f"{m}-03", "B", "Loan", "Car Loan", -10000, "Lender"),
            (f"{m}-05", "B", "Medical Expenses", "Pills", -3000 - 40 * (i % 5), "Pharmacy"), (f"{m}-06", "B", "Health Insurance", "Policy", -2000, "Insurer"),
            (f"{m}-{10 + i % 3}", "B", "Shopping", "Clothes", -(20000 if now else 5000) - 4000 * (i % 4), "Shop"), (f"{m}-{15 + i % 3}", "B", "Groceries", "Food", -(20000 if now else 18000) - 1500 * (i % 7), "Market"),
        ]
    return [*rows, ("2026-07-02", "B", "Groceries", "Food", -100, "Market")]


class GoalTests(unittest.TestCase):
    def plan(self, rows=None, **goal):
        engine = make_engine(self, ledger() if rows is None else rows, today=TODAY, profile=FinanceProfile.from_dict({"loan_terms": goal.pop("loans", {}), "goal": {"target": 1_500_000, "years": 5, **FLAT, **goal}}))
        d = build_goal(engine)
        json.dumps(d)
        self.engine = engine
        return d

    def test_the_plan_adds_up_without_growth(self):
        d = self.plan()
        self.assertAlmostEqual(d["final"], d["flow_plan"] * 60, delta=2)  # No return, no raises: 60 equal months.
        self.assertAlmostEqual(d["flow_plan"] - d["flow_now"], d["saved"], delta=0.05)
        self.assertAlmostEqual(d["saved"], sum(c["cut"] for c in d["cuts"]), delta=0.2)
        self.assertAlmostEqual(d["final"], 1_500_000, delta=5)  # Not more cuts than needed.
        self.assertTrue(d["reachable"])

    def test_loans_health_insurance_and_contracts_are_never_cut(self):
        d = self.plan(target=90_000_000)
        self.assertFalse(d["reachable"])
        cuts = {c["category"]: c for c in d["cuts"]}
        self.assertNotIn("Loan", cuts)
        for name in ("House Rent", "Medical Expenses", "Health Insurance"):
            self.assertEqual((cuts[name]["cut"], cuts[name]["keep"]), (0, True), name)
        self.assertLessEqual(d["final_most"], d["goal_amount"])
        self.assertIn("Choose what gives way", [s["title"] for s in d["steps"]])

    def test_a_level_from_an_earlier_year_sets_the_limit_and_luxury_goes_first(self):
        d = self.plan(target=1_300_000)
        cuts = {c["category"]: c for c in d["cuts"]}
        self.assertTrue(50 < cuts["Shopping"]["most_pct"] <= 70)
        self.assertIn("You lived on", cuts["Shopping"]["why"])
        self.assertLess(cuts["Groceries"]["most_pct"], 15)
        self.assertGreater(cuts["Shopping"]["cut_pct"], cuts["Groceries"]["cut_pct"])

    def test_steady_shopping_in_many_payments_is_not_a_contract(self):
        rows = [r for r in ledger() if r[2] != "Groceries"] + [(f"{m}-{d:02d}", "B", "Groceries", "Food", -5000, "Market") for m in months(48) for d in (4, 11, 18, 25)]
        self.assertEqual({c["category"]: c["fixed"] for c in self.plan(rows)["cuts"]}["Groceries"], 0)

    def test_own_limits_win_and_the_rest_gives_more(self):
        free = {c["category"]: c for c in self.plan()["cuts"]}
        held = {c["category"]: c for c in self.plan(limits={"Shopping": 30})["cuts"]}
        self.assertLess(held["Shopping"]["cut"], free["Shopping"]["cut"])
        self.assertLessEqual(held["Shopping"]["cut"], held["Shopping"]["now"] * 0.3 + 0.01)
        self.assertGreater(held["Groceries"]["cut"], free["Groceries"]["cut"])
        self.assertEqual({c["category"]: c["cut"] for c in self.plan(limits={"Shopping": 0, "Groceries": 0})["cuts"]}["Shopping"], 0)

    def test_a_known_balance_ends_the_loan_and_helps_the_goal(self):
        without = self.plan()
        self.assertIsNone(without["loans"][0]["end"])
        known = self.plan(loans={"Car Loan": {"tenure": 60, "rate": 12}})  # The first EMI is in July 2022.
        self.assertEqual((known["loans"][0]["source"], known["loans"][0]["end"], known["loans"][0]["to_go"]), ("you", "2027-06", 12))
        self.assertLess(known["saved"], without["saved"])

    def test_more_time_and_a_higher_return_need_fewer_cuts(self):
        base = self.plan()["saved"]
        self.assertLess(self.plan(years=7)["saved"], base)
        self.assertLess(self.plan(return_pct=10)["saved"], base)
        self.assertGreater(self.plan(price_rise_pct=5, keep_value=True)["goal_amount"], 1_500_000)
        cells = {(c["years"], c["rate"]): c["pct"] for c in self.plan(return_pct=8)["heat"]["cells"]}
        self.assertGreater(cells[(5, 10)], cells[(5, 8)])
        self.assertAlmostEqual(cells[(5, 8)], 100, delta=0.2)

    def test_a_plan_never_lives_on_new_debt(self):
        rows = [(d, a, c, n, -45000 if c == "House Rent" else v, p) for d, a, c, n, v, p in ledger()]  # Every month now costs more than it brings.
        d = self.plan(rows, target=10_000, years=20, income_growth_pct=5)
        self.assertLess(d["flow_now"], 0)
        self.assertGreaterEqual(d["flow_plan"], -0.01)
        self.assertEqual((d["reachable"], d["rule"]), (True, "debt"))
        rows = [(d, a, c, n, -90000 if c == "House Rent" else v, p) for d, a, c, n, v, p in ledger()]
        d = self.plan(rows, target=10_000, years=20, income_growth_pct=15)
        self.assertEqual((d["reachable"], d["no_debt"]), (False, False))

    def test_small_or_empty_ledgers_and_no_income(self):
        for rows in ([], ledger(4), [r for r in ledger() if r[2] != "Salary"]):
            d = self.plan(rows)
            self.assertFalse(d["available"])
            self.assertTrue(d["reason"])

    def test_payees_share_the_cut_of_their_category(self):
        d = self.plan()
        cut = next(c["cut"] for c in d["cuts"] if c["category"] == "Shopping")
        self.assertAlmostEqual(sum(r["cut"] for r in build_goal_payees(self.engine, "Shopping")["rows"]), cut, delta=0.1)
        self.assertEqual(build_goal_payees(self.engine, "Nothing"), {"rows": []})

    def test_values_are_checked(self):
        self.assertEqual(clean_goal({"target": -1}), {})
        self.assertEqual(clean_goal({"target": float("nan")}), {})
        g = clean_goal({"target": 5, "years": 99, "limits": {"A": 40, "B": 400}})
        self.assertEqual((g.get("years"), g["limits"]), (None, {"A": 40}))

    def test_saving_and_removing_through_the_page(self):
        self.addCleanup(call, "POST", "/api/goal", None, b"{}")
        version = server.engine.version
        self.assertEqual(call("POST", "/api/goal", body=b'{"target": 0}')[0], 400)
        self.assertEqual(json.loads(call("GET", "/api/goal/pages")[1]), {"pages": {}})
        status, body = call("POST", "/api/goal", body=b'{"target": 5000000, "years": 12}')
        self.assertEqual((status, json.loads(body)["is_set"], json.loads(body)["goal"]["years"]), (200, True, 12))
        self.assertEqual(server.session.source.load_profile().goal["target"], 5000000)
        self.assertEqual(server.engine.version, version)  # The ledger did not change, so nothing else is computed again.
        call("POST", "/api/goal", body=b"{}")
        self.assertFalse(json.loads(call("GET", "/api/goal")[1])["is_set"])
        example = json.dumps({"target": 8000000, "years": 10}).encode()  # The same values as the example still count as a goal.
        self.assertTrue(json.loads(call("POST", "/api/goal", body=example)[1])["is_set"])
        call("POST", "/api/goal", body=b"{}")
        self.assertEqual(server.session.source.load_profile().goal, {})



class SolutionTests(unittest.TestCase):
    def notes(self, rows=None, **profile):
        engine = make_engine(self, rows or ledger(), today=date(2026, 7, 10), profile=FinanceProfile.from_dict(profile))
        return engine, build_panel_notes(engine, None, None, None, True, True)

    def test_every_panel_with_a_note_has_a_solution_method(self):
        named = lambda kind: {n[2:] for n in dir(_PanelNotes) if n.startswith(kind)}  # noqa: E731
        self.assertEqual(named("n_"), named("s_"))

    def test_solutions_name_amounts_from_the_goal_plan(self):
        engine, notes = self.notes(goal={"target": 5000000, "years": 5})
        self.assertEqual([k for k, n in notes.items() if n["action"] and not n["solution"]], [])
        top = max((c for c in build_goal(engine)["cuts"] if c["cut"] >= 1), key=lambda c: c["cut"])
        text = " ".join(notes["chart-goal-cuts"]["solution"]["steps"])
        self.assertIn(top["category"], text)
        self.assertIn(engine.profile.format_money(top["new"]), text)

    def test_a_protected_category_is_never_a_step(self):
        _, notes = self.notes(goal={"target": 5000000, "years": 5, "limits": {"Shopping": 0}})
        steps = [s for n in notes.values() if n["solution"] for s in n["solution"]["steps"]]
        self.assertFalse([s for s in steps if "Shopping" in s and "instead of" in s.split("Shopping")[1][:40]])

    def test_without_a_year_of_data_the_next_step_stays(self):
        engine, notes = self.notes([r for r in ledger() if r[0] >= "2026-04"])
        self.assertTrue(notes)
        self.assertEqual({n["solution"] is None for n in notes.values()}, {True})
        self.assertIn("error", _PanelNotes(engine, None, None, None, True, True).ml())

    def test_a_gain_is_counted_against_the_gap_only_once(self):
        engine, _ = self.notes()
        tools = _PanelNotes(engine, None, None, None, True, True)
        tools.d = {**tools.d, "flow_now": -1000.0}
        self.assertIn("closes 50%", tools._gain(500))
        self.assertIn("leaves", tools._gain(1500))
        self.assertNotIn("gap", tools._grow(1500))

    def test_rent_stays_out_even_with_an_own_limit(self):
        rows = [(d, b, "Groceries" if c == "House Rent" else c, *rest) for d, b, c, *rest in ledger()]
        engine, _ = self.notes(rows, goal={"target": 5000000, "years": 5, "limits": {"Groceries": 30, "Shopping": 100}})
        tools = _PanelNotes(engine, None, None, None, True, True)
        self.assertIn("Market", tools._payee_step("Groceries"))
        self.assertNotIn("Owner", tools._payee_step("Groceries"))
        self.assertIn("nothing for now", tools._limit(tools._row("Shopping")))

    def test_a_return_below_the_price_rise_is_named(self):
        _, notes = self.notes(goal={"target": 90000000, "years": 5, "return_pct": 6, "price_rise_pct": 10, "keep_value": True})
        self.assertIn("lose value", " ".join(notes["goal-answer"]["solution"]["steps"]))

    def test_family_and_worship_are_never_told_to_get_less(self):
        engine, _ = self.notes(family_members=[{"name": "Mother", "keywords": ["mother"]}])
        tools = _PanelNotes(engine, None, None, None, True, True)
        self.assertEqual([tools._touchable(x) for x in ("Mother", "City Temple", "City Clinic", "Corner Shop")], [False, False, False, True])


if __name__ == "__main__":
    unittest.main()
