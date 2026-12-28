import json
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.assets import link_loans
from app.goal import build_goal
from app.investing import build_investing
from app.loans import balance_for
from app.deep_insights import build_loan_analytics
from app.family_insights import build_family_care_report
from app.ml_engine import build_behavioral_intelligence
from app.people import build_people
from app.predictive import build_emi_outlook, build_lending_outlook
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

    def test_the_loan_is_found_under_another_name(self):
        for received, emi, one in (("Hillside Plot", "Hillside Loan", True), ("Home Loan Sanction", "Home Loan", True), ("Car Loan", "Hillside Loan", False)):
            rows = [*rows_with(emi, "Hillside Plot"), ("2024-10-01", "B", "Loan", received, 900000, "Bank")]
            e = self.engine(rows)
            x = next(x for x in build_emi_outlook(e)["active"] if x["loan"] == emi)
            self.assertEqual((e.loan_names[received], x["received"]), (emi, 900000) if one else (received, 0), received)
        linked = self.engine([*rows_with("EMI 4711", "Hillside Plot"), ("2024-10-01", "B", "Loan", "Hillside Plot", 900000, "Bank")], loan_assets={"EMI 4711": "Hillside Plot"})
        self.assertEqual(linked.loan_names["Hillside Plot"], "EMI 4711")  # Without a shared word, the user's link decides.

    def test_a_purchase_with_the_banks_money_is_a_price_but_not_spending(self):
        plain = rows_with("Hillside Loan", "Hillside Plot")
        bank = [("2024-10-20", "B", "Loan", "Hillside Loan", 900000, "Bank"), ("2024-10-20", "B", "Investments", "Hillside Plot", -900000, "Seller")]
        a, b = self.engine(plain), self.engine([*plain, *bank])
        site = next(h for h in build_investing(b)["holdings"] if h["name"] == "Hillside Plot")
        self.assertEqual((site["put"], site["inside"], site["financed"]), (1100000, 1100000, 900000))
        # The fee of the days before must not use up the loan: the payment of the same size does.
        self.assertEqual([t.financed for t in b.transactions if t.description == "Hillside Plot"], [0, 900000])
        for build in (lambda e: [y["expense"] for y in e.get_overview_and_cashflow()["yearly"]], lambda e: e.get_overview_and_cashflow()["kpis"]["invested"], lambda e: e.get_overview_and_cashflow()["kpis"]["capital_inflow"], lambda e: build_goal(e)["flow_now"], lambda e: e.get_daily_expenses()["top_dates"][0]["expense"]):
            self.assertEqual(build(a), build(b))
        tail = self.engine([*plain, *bank], rules={"loan_use_days": 0})
        self.assertEqual(sum(t.financed for t in tail.transactions if t.amount < 0), 900000)

    def test_emis_are_split_into_loan_and_interest(self):
        emis = lambda **p: next(x for x in build_emi_outlook(self.engine(rows_with("Hillside Loan", "Hillside Plot"), **p))["active"] if x["loan"] == "Hillside Loan")
        x = emis(loan_terms={"Hillside Loan": {"tenure": 120, "rate": 12}})
        whole, left = balance_for(10000, 12, 120), balance_for(10000, 12, 100)
        self.assertAlmostEqual(x["repaid"], whole - left, delta=1)
        self.assertAlmostEqual(x["repaid"] + x["interest_paid"], 200000, delta=1)
        self.assertAlmostEqual(x["next_repaid"], left - balance_for(10000, 12, 99), delta=1)
        self.assertEqual(x["asset"], "Hillside Plot")
        self.assertIsNone(emis()["repaid"])  # Unknown stays unknown.

    def test_what_a_loan_paid_for_is_only_an_investment_if_it_is_one(self):
        rows = [*rows_with("Family Loan", "Mutual Funds"), ("2024-10-02", "B", "Loan", "Family Loan", 90000, "Bank"), *[(f"{m}-08", "B", "Investments", "Mutual Funds", -1000, "Fund") for m in months(6)]]
        names = lambda link: [h["name"] for h in build_investing(self.engine(rows, loan_assets={"Family Loan": link}))["holdings"]]
        self.assertNotIn("Wedding", names("Wedding"))
        flat = next(h for h in build_investing(self.engine([r for r in rows if r[4] != 90000], loan_assets={"Family Loan": "My flat"}))["holdings"] if h["name"] == "My flat")
        self.assertEqual((flat["put"], flat["kind"], flat["status"], flat["rate"]), (0, "Land", "Loan payment missing", None))


class DebtStartTests(unittest.TestCase):
    """Old: 50,000 lent and 20,000 back in 2015. New: 10,000 lent and 4,000 back, starting on the chosen day itself."""

    ROWS = [("2015-03-01", "Bank", "Loan To", "Help", -50000, "Borrower B"), ("2015-06-01", "Bank", "Loan From", "Back", 20000, "Borrower B"),
            ("2020-04-01", "Bank", "Loan To", "Help", -10000, "Borrower B"), ("2021-02-01", "Bank", "Loan From", "Back", 4000, "Borrower B"),
            ("2015-04-01", "Bank", "Loan To", "Help", -7000, "Borrower C"),
            *[(f"2022-{m:02d}-0{d}", "Bank", c, "Small", a, "Meera") for m in range(1, 11) for d, c, a in ((1, "Loan To", -6000), (5, "Loan From", 5000))],
            ("2026-06-30", "Bank", "Salary", "Pay", 1000, "Employer")]

    def engine(self, starts):
        members = [{"name": "Borrower B", "keywords": ["borrower b"], "is_primary": True}]
        return make_engine(self, self.ROWS, profile=FinanceProfile.from_dict({"debt_starts": starts, "family_members": members}))

    def figures(self, e):
        """What every page says about Borrower B, and about everybody together."""
        loyal = {b["person"]: b for k in ("most_loyal", "highest_pending") for b in build_behavioral_intelligence(e)["debt_loyalty"][k]}
        return {
            "loyalty": loyal["Borrower B"]["net_pending"], "ledger": next(p["balance"] for p in build_people(e)["people"] if p["person"] == "Borrower B"),
            "tide": next(p["outstanding"] for p in build_lending_outlook(e)["people"] if p["person"] == "Borrower B"), "family": build_family_care_report(e)["kpis"]["primary_net_loan"],
            "drawer": -e.get_transactions(counterparty="Borrower B", kind="loan")["sum"], "others": {k: b["net_pending"] for k, b in loyal.items() if k != "Borrower B"},
        }

    def test_every_page_counts_from_the_same_day(self):
        everything, since = (self.figures(self.engine(s)) for s in ({}, {"Borrower B": "2020-04-01"}))
        for k in ("loyalty", "ledger", "tide", "family", "drawer"):
            self.assertEqual((everything[k], since[k]), (36000, 6000), k)
        self.assertEqual((since["others"], set(since["others"])), (everything["others"], {"Borrower C", "Meera"}))
        totals = [build_loan_analytics(self.engine(s))["kpis"]["net_personal_gap"] for s in ({}, {"Borrower B": "2020-04-01"})]
        self.assertEqual(totals[0] - totals[1], 30000)

    def test_money_itself_does_not_change(self):
        a, b = self.engine({}), self.engine({"Borrower B": "2020-04-01"})
        self.assertEqual(a.get_account_balances(), b.get_account_balances())
        for flags in ({"exclude_loans": True}, {"exclude_loans": False}):
            self.assertEqual(a.get_overview_and_cashflow(**flags), b.get_overview_and_cashflow(**flags))
        self.assertEqual(b.get_transactions(search="borrower b")["total"], 4)  # The ledger still lists everything.
        self.assertEqual(b.get_transactions(counterparty="Borrower B", kind="loan")["left_out"], 2)

    def test_changing_the_date_works_without_reading_the_files_again(self):
        e = self.engine({"Borrower B": "2020-04-01"})
        e.reclassify(FinanceProfile())
        self.assertEqual(next(p["balance"] for p in build_people(e)["people"] if p["person"] == "Borrower B"), 36000)

    def test_damaged_dates_are_ignored(self):
        self.assertEqual(FinanceProfile.from_dict({"debt_starts": {"A": "2020-02-30", "B": 5, "C": "2020-02-29"}}).debt_starts, {"C": "2020-02-29"})
        self.assertEqual(FinanceProfile.from_dict({"debt_starts": ["A"]}).debt_starts, {})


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
        self.assertEqual(next(h for h in json.loads(call("GET", "/api/investing")[1])["holdings"] if h["name"] == "Hillside Plot")["loan"]["left"], round(balance_for(10000, 12, 100), 2))
        self.assertIsNone(self.post("loans", {"loan": "Hillside Loan", "asset": ""})[1]["section"]["loans"][-1]["link"]["asset"])
        self.assertEqual(self.post("loans", {"loan": "Hillside Loan", "asset": None})[1]["section"]["loans"][-1]["link"]["source"], "words")

    def test_a_person_gets_one_start_date(self):
        extra = "".join(f"{d},Bank,{c},Help,{a},,{p}\n" for d, c, a, p in (("2019-01-05", "Loan To", -900, "Borrower B"), ("2021-01-05", "Loan From", 300, "Borrower B"), ("2021-02-05", "Loan To", -50, "Borrower A")))
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(extra)
        server.session.reload()
        self.assertEqual([p["person"] for p in json.loads(call("GET", "/api/settings/debts")[1])["people"]], ["Borrower A", "Borrower B"])
        status, out = self.post("debts", {"person": "Borrower B", "start": "2020-01-01"})
        row = out["section"]["people"][1]
        self.assertEqual((status, row["start"], row["entries"], row["left_out"], row["open_before"], row["open_now"]), (200, "2020-01-01", 2, 1, 900, -300))
        for change in ({"person": "Borrower B", "start": "2021-01-01"}, {"person": "Nobody", "start": "2021-01-01"}, {"person": "Borrower A", "start": "2020-13-01"}, {"person": "Borrower A", "start": "2999-01-01"}, {"person": "Borrower B", "start": "2020-01-01", "was": "Borrower A"}):
            self.assertEqual(self.post("debts", change)[0], 400, change)
        self.assertEqual(self.post("debts", {"person": "Borrower A", "start": "2020-01-01", "was": "Borrower B"})[0], 200)  # The row now belongs to somebody else.
        self.assertEqual(server.session.profile.debt_starts, {"Borrower A": "2020-01-01"})
        self.post("debts", {"person": "Borrower A", "start": None})
        self.assertEqual(server.session.profile.debt_starts, {})

    def test_a_rejected_change_leaves_nothing_behind(self):
        before = server.session.profile.to_dict()
        for part, change in (("rules", {"rules": {"keep_pct": 30, "emi_limit_pct": 900}}), ("rules", {"rules": {"cut_luxury_low": 90}}), ("you", {"show_names": True, "event": {"date": "31-31-2024"}}), ("you", {"values": ["Health", "Health"]}),
                             ("investments", {"name": "Nothing", "value": 5}), ("payments", {"marks": {"x": "maybe"}}), ("loans", {"loan": "Hillside Loan", "terms": {"rate": 80}}), ("loans", {"loan": "Hillside Loan", "terms": 5})):
            self.assertEqual(self.post(part, change)[0], 400, change)
        self.assertEqual(server.session.profile.to_dict(), before)
        self.assertEqual(call("GET", "/api/settings/secrets")[0], 404)

    def test_renaming_a_person_moves_everything_along(self):
        people = [{"name": "Asha", "relation": "wife", "keywords": ["asha"], "is_primary": True}]
        self.post("you", {"people": people, "event": {"date": "2025-03-01", "relation": "wife", "person": "Asha"}})
        out = self.post("you", {"people": [{**people[0], "was": "Asha", "name": "Partner", "keywords": ["spouse"]}]})[1]["section"]
        self.assertEqual((out["event"]["person"], out["people"][0]["keywords"]), ("Partner", ["spouse", "Asha"]))
        self.assertEqual(out["people"][0]["payments"], 0)

    def test_limits_belong_to_the_categories(self):
        call("POST", "/api/setup/categories", body=json.dumps({"changes": {"Shopping": {"limit": 10}}}).encode())
        call("POST", "/api/goal", body=b'{"target": 100000, "years": 5}')
        self.assertEqual(next(c for c in build_goal(server.engine)["cuts"] if c["category"] == "Shopping")["own_limit"], 10)
        call("POST", "/api/goal", body=b"{}")
        self.assertEqual(server.session.profile.cut_limits, {"Shopping": 10})  # Removing the goal keeps them.
        self.assertEqual(FinanceProfile.from_dict({"goal": {"target": 5, "limits": {"Old": 40}}}).cut_limits, {"Old": 40})  # Older profiles.


if __name__ == "__main__":
    unittest.main()
