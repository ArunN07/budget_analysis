import json
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.assets import build_asset_loans, link_loans
from app.goal import build_goal
from app.investing import build_investing
from app.loans import balance_for
from app.profile import FinanceProfile
from app.rules import RULES
from tests.test_goal import ledger, months
from tests.test_metrics import make_engine
from tests.test_server import call


def rows_with(loan, asset, emis=20):
    """An own payment for something, and a loan that the bank paid straight to the seller."""
    return [*ledger(), ("2024-10-02", "B", "Investments", asset, -200000, "Seller"), *[(f"{m}-07", "B", "Loan", loan, -10000, "Bank") for m in months(emis)]]


class AssetTests(unittest.TestCase):
    def engine(self, rows, **profile):
        return make_engine(self, rows, today=date(2026, 7, 10), profile=FinanceProfile.from_dict(profile))

    def test_loans_find_what_they_bought_by_telling_words(self):
        for loan, asset, found in (("Hillside Site Loan", "Hillside Plot", True), ("Home Loan", "Home", True), ("Car Loan", "Hillside Plot", False), ("Lakeview Home Loan", "Hillside Home", False)):
            self.assertEqual(link_loans(self.engine(rows_with(loan, asset)))[loan]["asset"], asset if found else None, loan)
        e = self.engine(rows_with("Car EMI", "Hillside Plot"), loan_assets={"Car EMI": "Hillside Plot"})
        self.assertEqual(link_loans(e)["Car EMI"], {"asset": "Hillside Plot", "source": "you"})

    def test_every_emi_builds_the_investment(self):
        terms = {"Hillside Loan": {"tenure": 120, "rate": 12}}
        e, before = (self.engine(rows_with("Hillside Loan", "Hillside Plot", n), loan_terms=terms) for n in (20, 19))
        a = build_asset_loans(e)["Hillside Plot"]
        whole, left = balance_for(10000, 12, 120), balance_for(10000, 12, 100)
        self.assertAlmostEqual(a["principal"], whole - left, delta=1)
        self.assertAlmostEqual(a["principal"] + a["interest"], 200000, delta=1)
        self.assertAlmostEqual(sum(a["by_year"].values()), a["principal"], delta=1)
        now, then = (next(h for h in build_investing(x)["holdings"] if h["name"] == "Hillside Plot") for x in (e, before))
        self.assertAlmostEqual(now["inside"], 200000 + a["principal"], delta=1)
        self.assertEqual(now["paid"], 400000)
        self.assertGreater(now["inside"], then["inside"])

    def test_something_only_the_bank_paid_for_and_a_market_value(self):
        profile = {"loan_terms": {"Flat Loan": {"tenure": 120, "rate": 12}}, "loan_assets": {"Flat Loan": "My flat"}}
        rows = [r for r in rows_with("Flat Loan", "Mutual Funds")] + [(f"{m}-08", "B", "Investments", "Mutual Funds", -1000, "Fund") for m in months(6)]
        flat = next(h for h in build_investing(self.engine(rows, **profile))["holdings"] if h["name"] == "My flat")
        self.assertEqual((flat["put"], flat["paid"], flat["kind"]), (0, 200000, "Land"))
        self.assertGreater(flat["inside"], 0)
        valued = next(h for h in build_investing(self.engine(rows, **profile, investment_values={"My flat": 1000000}))["holdings"] if h["name"] == "My flat")
        self.assertAlmostEqual(valued["inside"], 1000000 - valued["loan"]["left"], delta=1)  # The full price is entered; the loan is taken off.

    def test_without_the_balance_nothing_is_invented(self):
        h = next(h for h in build_investing(self.engine(rows_with("Hillside Loan", "Hillside Plot")))["holdings"] if h["name"] == "Hillside Plot")
        self.assertEqual((h["inside"], h["loan"]["known"], h["loan"]["paid"]), (200000, False, 200000))


class RuleTests(unittest.TestCase):
    def test_every_rule_can_be_changed_and_reset(self):
        for r in RULES:
            p = FinanceProfile()
            before = p.rule(r.key)
            changed = ["abc"] if r.is_words else r.high
            self.assertTrue(p.set_rule(r.key, changed), r.key)
            again = FinanceProfile.from_dict(json.loads(json.dumps(p.to_dict())))
            self.assertEqual(list(again.rule(r.key)) if r.is_words else again.rule(r.key), changed, r.key)
            self.assertTrue(again.set_rule(r.key, None))
            self.assertEqual(again.rule(r.key), before, r.key)

    def test_wrong_values_change_nothing(self):
        p = FinanceProfile.from_dict({"rules": {"emi_limit_pct": 900, "unknown": 3, "keep_pct": 25}})
        self.assertEqual(p.rules, {"keep_pct": 25})
        self.assertFalse(p.set_rule("emi_limit_pct", "much"))
        dollars = FinanceProfile.from_dict({"currency_code": "USD"})
        self.assertLess(dollars.rule("one_time_min"), 200)  # Money limits fit the currency.
        self.assertEqual(dollars.format_money(1200), "$1,200")


class SettingsPageTests(unittest.TestCase):
    def setUp(self):
        self.path, before = server.registry.default.files.transactions, server.session.profile.to_dict()
        text = "\n".join(",".join(str(v) for v in (d, a, c, x, n, "", p)) for d, a, c, x, n, p in rows_with("Hillside Loan", "Hillside Plot"))
        self.path.write_text("Date,Account Name,Category,Description,Amount,Check,Payee\n" + text + "\n", encoding="utf-8")
        server.session.reload()

        def back():
            self.path.unlink()
            server.session.save(FinanceProfile.from_dict(before))
            server.session.reload()

        self.addCleanup(back)

    def post(self, part, change):
        status, body = call("POST", f"/api/settings/{part}", body=json.dumps(change).encode())
        return status, json.loads(body)

    def test_a_change_returns_its_own_part_and_reaches_every_figure(self):
        status, out = self.post("loans", {"loan": "Hillside Loan", "terms": {"tenure": 120, "rate": 12}})
        self.assertEqual((status, out["section"]["loans"][-1]["to_go"], out["section"]["loans"][-1]["link"]["asset"]), (200, 100, "Hillside Plot"))
        self.assertGreater(next(h for h in json.loads(call("GET", "/api/investing")[1])["holdings"] if h["name"] == "Hillside Plot")["inside"], 200000)
        self.assertIsNone(self.post("loans", {"loan": "Hillside Loan", "asset": ""})[1]["section"]["loans"][-1]["link"]["asset"])
        self.assertEqual(self.post("loans", {"loan": "Hillside Loan", "asset": None})[1]["section"]["loans"][-1]["link"]["source"], "words")

    def test_a_rejected_change_leaves_nothing_behind(self):
        before = server.session.profile.to_dict()
        for part, change in (("rules", {"rules": {"keep_pct": 30, "emi_limit_pct": 900}}), ("rules", {"rules": {"cut_luxury_low": 90}}), ("you", {"show_names": True, "event": {"date": "31-31-2024"}}), ("you", {"values": ["Health", "Health"]}),
                             ("investments", {"name": "Nothing", "value": 5}), ("payments", {"marks": {"x": "maybe"}}), ("loans", {"loan": "Hillside Loan", "terms": {"rate": 80}}), ("loans", {"loan": "Hillside Loan", "terms": 5})):
            self.assertEqual(self.post(part, change)[0], 400, change)
        self.assertEqual(server.session.profile.to_dict(), before)
        self.assertEqual(call("GET", "/api/settings/secrets")[0], 404)

    def test_limits_belong_to_the_categories(self):
        call("POST", "/api/setup/categories", body=json.dumps({"changes": {"Shopping": {"limit": 10}}}).encode())
        call("POST", "/api/goal", body=b'{"target": 100000, "years": 5}')
        self.assertEqual(next(c for c in build_goal(server.engine)["cuts"] if c["category"] == "Shopping")["own_limit"], 10)
        call("POST", "/api/goal", body=b"{}")
        self.assertEqual(server.session.profile.cut_limits, {"Shopping": 10})  # Removing the goal keeps them.
        self.assertEqual(FinanceProfile.from_dict({"goal": {"target": 5, "limits": {"Old": 40}}}).cut_limits, {"Old": 40})  # Older profiles.


if __name__ == "__main__":
    unittest.main()
