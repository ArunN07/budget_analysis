import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app.goal import build_goal, build_goal_payees
from app.predictive import build_bill_calendar
from app.profile import FinanceProfile
from app.recurring import ONE_TIME, build_one_time
from tests.test_goal import ledger, months
from tests.test_metrics import make_engine

TODAY = date(2026, 7, 10)


class OneTimeTests(unittest.TestCase):
    def engine(self, *extra, **profile):
        return make_engine(self, [*ledger(), *extra], today=TODAY, profile=FinanceProfile.from_dict(profile))

    def judged(self, engine):
        return {p["what"]: p["once"] for p in engine.purchases}

    def test_a_single_purchase_is_not_a_monthly_cost(self):
        plain, gold = self.engine(), self.engine(("2026-03-11", "B", "Ornaments", "Necklace", -240000, "Jeweller"))
        self.assertTrue(self.judged(gold)["Necklace"])
        rows = {c["category"]: c for c in build_goal(gold)["cuts"]}
        self.assertNotIn("Ornaments", rows)
        # One such purchase in four years: a usual year had none, so the plan does not reserve anything.
        self.assertNotIn(ONE_TIME, rows)
        self.assertEqual(build_goal(gold)["flow_now"], build_goal(plain)["flow_now"])

    def test_every_year_has_some_so_a_plan_keeps_money_for_them(self):
        e = self.engine(*[(f"{y}-03-11", "B", "Gadgets", f"Thing number{'x' * i}", -36000, "Shop") for i, y in enumerate((2023, 2024, 2025, 2026))])
        self.assertEqual(build_one_time(e)["usual_year"], 36000)
        row = next(c for c in build_goal(e)["cuts"] if c["category"] == ONE_TIME)
        self.assertEqual(row["now"], 3000)
        self.assertEqual(build_goal_payees(e, ONE_TIME)["rows"][0]["now"], 36000)  # The price, not a monthly share of it.
        e.profile.goal = {"target": 1000, "years": 5, "one_time_year": 12000}
        self.assertEqual(next(c for c in build_goal(e)["cuts"] if c["category"] == ONE_TIME)["now"], 1000)

    def test_what_comes_back_stays_regular(self):
        e = self.engine(
            ("2026-02-03", "B", "Car", "Insurance", -30000, "Insurer"), *[(f"{y}-10-05", "B", "Festival", "Lights", -9000, "Shop") for y in (2023, 2024, 2025)], *[(f"{m}-09", "B", "Groceries", "Bulk", -9000, "Store") for m in months(8)],
            *[(f"{m}-{d:02d}", "B", "Groceries", "Bulk", -300, "Store") for m in months(8) for d in (2, 12, 22)], ("2026-01-05", "B", "Parents", "Mother", -90000, "Mother"), *[(f"{m}-04", "B", "Parents", "Mother", -5000, "Mother") for m in months(12)])
        self.assertEqual({k: self.judged(e).get(k, False) for k in ("Insurance", "Lights", "Bulk", "Mother")}, {"Insurance": False, "Lights": False, "Bulk": False, "Mother": True})
        self.assertEqual(sum(t.once for t in e.transactions if t.description == "Mother"), 1)  # Only the large one.

    def test_payments_of_one_event_count_together_and_the_user_decides(self):
        rows = [("2026-04-10", "B", "Journey", "Hill Town", -3000, "Hotel"), ("2026-04-12", "B", "Journey", "Hill Town", -4000, "Driver")]
        e = self.engine(*rows)
        event = next(p for p in e.purchases if p["what"] == "Hill Town")
        self.assertEqual((event["amount"], event["payments"], event["once"]), (7000, 2, True))
        kept = self.engine(*rows, payment_marks={event["id"]: "again"})
        self.assertFalse(any(t.once for t in kept.transactions if t.category == "Journey"))
        self.assertFalse(any(p["what"] == "Hill Town" for p in self.engine(*rows, rules={"one_time_min": 8000}).purchases))

    def test_two_payments_a_year_apart_are_not_a_bill(self):
        def bills(*rows, **profile):
            return [b["description"] for b in build_bill_calendar(self.engine(*rows, **profile))["commitments"]]

        gift = [(f"{y}-06-20", "B", "Gift", "Wedding", -1000, "Cousin") for y in (2025, 2026)]
        self.assertNotIn("Wedding", bills(*gift))
        fee = [(f"{y}-06-20", "B", "Bank", "Annual Fee", -500, "Bank") for y in (2025, 2026)]
        self.assertIn("Annual Fee", bills(*fee))
        self.assertNotIn("Annual Fee", bills(*fee, payment_marks={"bill|Bank|Annual Fee|Bank": "no"}))


if __name__ == "__main__":
    unittest.main()
