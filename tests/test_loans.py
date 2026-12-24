import json
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.loans import add_months, balance_for, loan_status, months_for, rate_for
from app.predictive import build_emi_outlook
from app.profile import FinanceProfile, clean_loan_terms
from tests.test_goal import ledger
from tests.test_metrics import make_engine
from tests.test_server import call

PAID = [add_months("2025-01", i) for i in range(18)]  # January 2025 to June 2026.


class LoanMathTests(unittest.TestCase):
    def test_balance_months_and_rate_fit_together(self):
        balance = balance_for(10000, 9.5, 120)
        self.assertEqual(months_for(balance, 10000, 9.5), 120)
        self.assertAlmostEqual(rate_for(balance, 10000, 120), 9.5, delta=0.02)
        self.assertEqual((balance_for(100, 0, 7), months_for(700, 100, 0)), (700, 7))
        self.assertIsNone(months_for(1_000_000, 5000, 12))  # Interest alone is 10,000 a month.
        self.assertIsNone(rate_for(1000, 10, 50))

    def test_tenure_gives_end_and_balance(self):
        s = loan_status(10000, PAID, {"tenure": 60, "rate": 10})
        self.assertEqual((s["latest_end"], s["made"], s["to_go"], s["tenure"], s["source"]), ("2029-12", 18, 42, 60, "you"))
        self.assertAlmostEqual(s["left"], balance_for(10000, 10, 42), delta=0.01)
        self.assertAlmostEqual(s["interest_to_come"], 420000 - s["left"], delta=0.01)

    def test_a_loan_older_than_the_records(self):
        s = loan_status(10000, PAID, {"tenure": 60, "first_emi": "2023-01", "rate": 10})
        self.assertEqual((s["made"], s["recorded"], s["to_go"], s["latest_end"]), (42, 18, 18, "2027-12"))

    def test_amount_and_tenure_reveal_the_rate(self):
        s = loan_status(10000, PAID, {"tenure": 60, "amount": round(balance_for(10000, 11, 60))})
        self.assertAlmostEqual(s["rate"], 11, delta=0.05)
        self.assertEqual(s["rate_source"], "worked out")
        self.assertAlmostEqual(loan_status(10000, PAID, {"tenure": 60}, None, balance_for(10000, 11, 60))["rate"], 11, delta=0.05)  # The ledger knew the amount.

    def test_an_entered_balance_goes_down_with_every_later_emi(self):
        at = loan_status(10000, PAID, {"left": 200000, "left_on": "2026-06", "rate": 12})
        later = loan_status(10000, [*PAID, "2026-07", "2026-08"], {"left": 200000, "left_on": "2026-06", "rate": 12})
        self.assertEqual(at["left"], 200000)
        self.assertAlmostEqual(later["left"], (200000 * 1.01 - 10000) * 1.01 - 10000, delta=0.02)
        self.assertEqual(at["latest_end"], later["latest_end"])

    def test_figures_that_do_not_fit_are_reported(self):
        self.assertIn("not Dec 2029", loan_status(10000, PAID, {"tenure": 60, "left": 100000, "left_on": "2026-06", "rate": 10})["warning"])
        self.assertIn("does not cover", loan_status(10000, PAID, {"left": 5_000_000, "left_on": "2026-06", "rate": 12})["warning"])
        self.assertIn("tenure is over", loan_status(10000, PAID, {"tenure": 6})["warning"])

    def test_nothing_known_stays_unknown_and_gaps_are_listed(self):
        s = loan_status(10000, [m for m in PAID if m != "2025-09"], {})
        self.assertEqual((s["left"], s["latest_end"], s["to_go"], s["source"], s["gaps"]), (None, None, None, "unknown", ["2025-09"]))

    def test_terms_are_checked(self):
        self.assertEqual(clean_loan_terms({"A": {"tenure": 240.0, "first_emi": "2024-13", "rate": 99}, "B": {"left_on": "2026-01"}, "C": 3}), {"A": {"tenure": 240}})


class LoanPagesTests(unittest.TestCase):
    def test_every_page_uses_the_entered_tenure(self):
        engine = make_engine(self, ledger(), today=date(2026, 7, 10), profile=FinanceProfile.from_dict({"loan_terms": {"Car Loan": {"tenure": 60, "rate": 12}}}))
        loan = build_emi_outlook(engine)["active"][0]
        self.assertEqual((loan["earliest_end"], loan["latest_end"]), ("2027-06", "2027-06"))
        from app.advisor import build_panel_notes

        self.assertIn("Jun 2027", build_panel_notes(engine, None, None, None, True, True)["chart-loan-tracker"]["insight"])

    def test_saving_through_the_page(self):
        path = server.registry.default.files.transactions
        path.write_text("Date,Account Name,Category,Description,Amount\n" + "".join(f"{m}-05,B,Loan,Car,-100\n" for m in PAID), encoding="utf-8")
        self.addCleanup(server.session.reload)
        self.addCleanup(path.unlink)
        server.session.reload()
        self.addCleanup(call, "POST", "/api/settings/loans", None, json.dumps({"loan": "Car", "terms": {}}).encode())
        post = lambda terms, loan="Car": call("POST", "/api/settings/loans", body=json.dumps({"loan": loan, "terms": terms}).encode())  # noqa: E731
        status, body = post({"tenure": 24, "left": 550})
        loan = json.loads(body)["section"]["loans"][0]
        self.assertEqual((status, loan["to_go"], loan["terms"]["left_on"]), (200, 6, "2026-06"))
        for terms in ({"tenure": 0}, {"rate": 80}, {"first_emi": "soon"}, {"first_emi": "2027-01"}):
            self.assertEqual(post(terms)[0], 400, terms)
        self.assertEqual(post({"tenure": 5}, "Unknown")[0], 400)
        self.assertEqual(json.loads(post({})[1])["section"]["loans"][0]["source"], "unknown")


if __name__ == "__main__":
    unittest.main()
