import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import analytics
from app.analytics import BudgetEngine
from app.deep_insights import build_cfp_advisory
from app.family_insights import build_family_care_report, build_utilization_and_savings_plan
from app.ml_engine import build_behavioral_intelligence, build_credit_card_health, run_ml_analysis
from app.profile import FinanceProfile, matches_any


def make_engine(case, rows, balances=None, profile=None, today=date(2026, 7, 10)):
    """rows: (date, account, category, description, amount, payee[, note])."""
    patcher = mock.patch.object(analytics, "_today", lambda: today)
    patcher.start()
    case.addCleanup(patcher.stop)
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    ledger = Path(tmp.name) / "ledger.csv"
    with ledger.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Date", "Account Name", "Category", "Description", "Amount", "Check", "Payee", "Note"])
        for d, acc, cat, desc, amt, payee, *note in rows:
            w.writerow([d, acc, cat, desc, amt, "", payee, *(note or [""])])
    bal = None
    if balances:
        bal = Path(tmp.name) / "balances.csv"
        with bal.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Account ID", "Account Name", "Account Type", "Signed Current Balance"])
            w.writerows((i, n, t, b) for i, (n, t, b) in enumerate(balances))
    return BudgetEngine(ledger, bal, profile)


def leaf_total(node):
    return node.get("value", 0) + sum(leaf_total(c) for c in node.get("children", []))


MONEY_FLOWS = [
    ("2026-06-01", "Bank", "Salary", "Pay", 1000, "Employer"),
    ("2026-06-02", "Bank", "Household", "Food", -400, "Shop"),
    ("2026-06-03", "Bank", "Household", "Returned item", 50, "Other shop"),
    ("2026-06-04", "Bank", "Loan", "Disbursal", 5000, "Lender"),
    ("2026-06-05", "Bank", "Loan", "EMI", -100, "Lender"),
    ("2026-06-06", "Bank", "Investments", "Buy fund", -300, "Fund"),
    ("2026-06-07", "Bank", "Investments", "Sell fund", 200, "Fund"),
    ("2026-06-30", "Bank", "Household", "Food", -10, "Shop"),
]


class MoneyFlowTests(unittest.TestCase):
    def test_only_earned_money_is_income(self):
        k = make_engine(self, MONEY_FLOWS).get_overview_and_cashflow()["kpis"]
        self.assertEqual(k["total_income"], 1000)
        self.assertEqual(k["capital_inflow"], 5200)
        self.assertEqual(k["total_expense"], 400 - 50 + 100 + 300 + 10)
        self.assertEqual(k["invested"], 300)
        self.assertEqual(k["net_savings"], 1000 - 460)
        self.assertEqual(k["savings_rate"], 54.0)

    def test_drilldown_buckets_and_sankey_match_the_kpis(self):
        e = make_engine(self, MONEY_FLOWS)
        k = e.get_overview_and_cashflow()["kpis"]
        self.assertAlmostEqual(leaf_total(e.get_category_drilldown(flow="expense")), k["total_expense"])
        self.assertAlmostEqual(leaf_total(e.get_category_drilldown(flow="income")), k["total_income"])
        self.assertAlmostEqual(e.get_budget_buckets()["total_outflow"], k["total_expense"])
        drawer = e.get_transactions(category="Household", flow="expense")
        self.assertEqual((drawer["total"], drawer["sum"]), (3, -360))

    def test_a_reimbursement_lowers_the_payment_it_belongs_to(self):
        e = make_engine(self, [
            ("2026-04-10", "Bank", "Trip", "Holiday", -900, "Hotel"),
            ("2026-05-20", "Card", "Trip", "Office trip", -700, "Taxi"),
            ("2026-05-21", "Card", "Trip", "Office trip", -200, "Food"),
            ("2026-06-12", "Bank", "Trip", "Office trip", 800, "Employer"),
            ("2026-06-30", "Bank", "Household", "Food", -10, "Shop"),
        ])
        months = {c["ym"]: c["expense"] for c in e.get_overview_and_cashflow()["cashflow"]}
        self.assertEqual(months, {"2026-04": 900, "2026-05": 100, "2026-06": 10})  # Not -790 in June, and the holiday is untouched.
        self.assertEqual(leaf_total(e.get_category_drilldown(year=2026, month=6)), 10)
        drawer = e.get_transactions(category="Trip", flow="expense")
        self.assertEqual((drawer["total"], drawer["cost"], drawer["returned"]), (4, 1000, 800))

    def test_an_advance_is_matched_with_the_later_payment(self):
        e = make_engine(self, [("2026-04-01", "Bank", "Trip", "Office trip", 500, "Employer"), ("2026-05-01", "Bank", "Trip", "Office trip", -800, "Hotel"), ("2026-06-28", "Bank", "Household", "Food", -10, "Shop")])
        self.assertEqual([c["expense"] for c in e.get_overview_and_cashflow()["cashflow"]], [0, 300, 10])

    def test_salary_in_a_catch_all_category_is_not_a_refund(self):
        e = make_engine(self, [
            ("2026-06-01", "Bank", "Uncategorized", "Pay", 1000, ""),
            ("2026-06-02", "Bank", "Uncategorized", "Rent", -3000, ""),
        ])
        self.assertEqual(e.get_overview_and_cashflow()["kpis"]["total_income"], 1000)

    def test_account_filter_applies_to_net_worth_sankey_and_forecast(self):
        rows = [(f"2026-{m:02d}-{d}", acc, cat, "x", amt, "p") for m in range(1, 7) for d, acc, cat, amt in
                (("01", "Bank", "Salary", 100), ("28", "Wallet", "Household", -10), ("28", "Bank", "Travel pass", -20))]
        e = make_engine(self, rows, balances=[("Bank", "Savings", 480), ("Wallet", "Savings", -60), ("Card", "Credit Card", -500)])
        self.assertEqual(e.get_overview_and_cashflow(account="Bank")["kpis"]["net_worth"], 480)
        self.assertEqual(e.get_overview_and_cashflow()["kpis"]["net_worth"], -80)
        self.assertNotIn("Household", [n["name"] for n in e.get_sankey(account="Bank")["nodes"]])
        first = run_ml_analysis(e, account="Bank", horizon=3)["forecast"]["forecast"][0]
        self.assertAlmostEqual(first["nw_p50"], 480 + first["net"], delta=60)


class PeriodTests(unittest.TestCase):
    ROWS = [("2026-05-05", "Bank", "Salary", "Pay", 100, "E"), ("2026-06-05", "Bank", "Salary", "Pay", 100, "E"),
            ("2026-07-02", "Bank", "Household", "Food", -30, "S")]

    def test_current_month_is_partial_and_not_the_default(self):
        meta = make_engine(self, self.ROWS).get_metadata()
        self.assertEqual(meta["partial_month"], "2026-07")
        self.assertEqual((meta["default_year"], meta["default_month"]), (2026, 6))

    def test_finished_month_is_complete(self):
        rows = [*self.ROWS[:2], ("2026-07-30", "Bank", "Household", "Food", -30, "S")]
        e = make_engine(self, rows, today=date(2026, 8, 3))
        self.assertIsNone(e.partial_month())
        self.assertEqual(e.complete_months()[-1], "2026-07")

    def test_projection_does_not_count_the_current_month_twice(self):
        e = make_engine(self, self.ROWS, balances=[("Bank", "Savings", 170)])
        self.assertEqual(e.projection_base_net_worth(), 200)


class AdvisoryTests(unittest.TestCase):
    def test_refunded_losses_are_not_leaks(self):
        e = make_engine(self, [
            ("2026-06-01", "Card", "Internet Payment Loses", "Failed", -9000, "Gateway"),
            ("2026-06-03", "Bank", "Internet Payment Loses", "Reversal", 8900, "Gateway"),
            ("2026-06-28", "Bank", "Household", "Food", -100, "Shop"),
        ], balances=[("Card", "Credit Card", 0), ("Bank", "Savings", 0)])
        leaks = {x["id"]: x["amount"] for x in build_behavioral_intelligence(e)["money_leaks"]}
        self.assertEqual(leaks["fees_losses"], 100)
        self.assertEqual(build_credit_card_health(e)["summary"]["r12_cc_fees_losses"], 100)

    def test_fi_progress_is_net_of_withdrawals(self):
        k = build_cfp_advisory(make_engine(self, MONEY_FLOWS))["kpis"]
        self.assertEqual((k["wealth_contributed"], k["wealth_withdrawn"], k["cum_wealth_built"]), (300, 200, 100))

    def test_runway_agrees_between_cfp_and_shield(self):
        e = make_engine(self, MONEY_FLOWS, balances=[("Bank", "Savings", 920)])
        self.assertEqual(build_cfp_advisory(e)["kpis"]["runway_months"],
                         build_utilization_and_savings_plan(e)["it_shield"]["months_survival"])

    def test_family_care_separates_income_and_bank_loans(self):
        report = build_family_care_report(make_engine(self, [
            ("2026-06-01", "Bank", "Medical", "Father checkup", -500, "Clinic"),
            ("2026-06-02", "Bank", "Medical", "Father refund", 100, "Clinic"),
            ("2026-06-03", "Bank", "Father's Income", "Rent", 2000, "Tenant"),
            ("2026-06-04", "Bank", "Loan", "Marriage loan", 9000, "Lender"),
            ("2026-06-05", "Bank", "Loan", "Marriage loan EMI", -700, "Lender"),
            ("2026-06-30", "Bank", "Marriage Expenses", "Hall", -8000, "Hall"),
        ]))
        spend = {m["name"]: m["spend"] for m in report["members"]}
        self.assertEqual((spend["Father"], spend["Shared Family"]), (400, 8000))
        self.assertEqual((report["kpis"]["bank_loan_borrowed"], report["kpis"]["bank_loan_repaid"]), (9000, 700))

    def test_usd_mode_never_prints_rupees(self):
        profile = FinanceProfile()
        profile.apply_currency_preset("USD")
        rows = [(f"2025-{m:02d}-{d}", "Card", c, "x", a, "p") for m in range(1, 13) for d, c, a in (("01", "Salary", 900), ("28", "Shopping", -1500))]
        e = make_engine(self, rows, profile=profile)
        self.assertNotIn("\u20b9", str([run_ml_analysis(e), build_cfp_advisory(e), e.get_insights()]))

    def test_sankey_totals_match_kpis(self):
        e = make_engine(self, [
            ("2026-06-01", "Bank", "Salary", "Pay", 10000, "Employer"),
            ("2026-06-02", "Bank", "Bonus", "Bonus", 2500, "Employer"),
            ("2026-06-05", "Bank", "Rent", "Rent", -4000, "Landlord"),
            ("2026-06-10", "Bank", "Groceries", "Food", -1500, "Market"),
        ])
        kpis = e.get_overview_and_cashflow()["kpis"]
        sk = e.get_sankey()
        self.assertEqual((sk["total_income"], sk["total_expense"], sk["net_flow"]), (kpis["total_income"], kpis["total_expense"], round(kpis["total_income"] - kpis["total_expense"], 2)))

    def test_radial_seasonality_includes_quantile_bands(self):
        e = make_engine(self, [
            ("2024-01-10", "Bank", "Salary", "Pay", 10000, "Employer"),
            ("2024-01-15", "Bank", "Rent", "Rent", -2000, "Landlord"),
            ("2025-01-10", "Bank", "Salary", "Pay", 12000, "Employer"),
            ("2025-01-15", "Bank", "Rent", "Rent", -5000, "Landlord"),
            ("2026-01-10", "Bank", "Salary", "Pay", 14000, "Employer"),
            ("2026-01-15", "Bank", "Rent", "Rent", -9000, "Landlord"),
            ("2026-06-30", "Bank", "Salary", "Pay", 14000, "Employer"),
        ], today=date(2026, 7, 10))
        jan = e.get_d3_gallery_data()["radial"][0]
        self.assertEqual((jan["label"], jan["years"], jan["peak_year"]), ("Jan", 3, 2026))
        self.assertEqual((jan["min_expense"], jan["median_expense"], jan["max_expense"]), (2000.0, 5000.0, 9000.0))
        self.assertLessEqual(jan["min_expense"], jan["q25_expense"])
        self.assertLessEqual(jan["q25_expense"], jan["median_expense"])
        self.assertLessEqual(jan["median_expense"], jan["q75_expense"])
        self.assertLessEqual(jan["q75_expense"], jan["max_expense"])

    def test_slopegraph_tracks_multi_year_12m_windows(self):
        rows = [
            (f"{yr}-{m:02d}-10", "Bank", "Rent", "Rent", -1000 * (yr - 2021), "Landlord")
            for yr in (2022, 2023, 2024, 2025) for m in range(1, 13)
        ] + [("2026-06-30", "Bank", "Salary", "Pay", 50000, "Employer")]
        g = make_engine(self, rows, today=date(2026, 7, 10)).get_d3_gallery_data()
        self.assertEqual(g["slopegraph_periods"], ["36–48M Ago", "24–36M Ago", "Prior 12M", "Recent 12M"])
        rent = next(x for x in g["slopegraph"] if x["category"] == "Rent")
        self.assertEqual(len(rent["periods"]), 4)
        self.assertEqual((rent["prior"], rent["recent"], rent["delta"]), (rent["periods"][-2], rent["periods"][-1], round(rent["periods"][-1] - rent["periods"][-2], 2)))


class ProfileTests(unittest.TestCase):
    def test_short_keywords_match_whole_words_only(self):
        p = FinanceProfile()
        for category, pillar in {
            "LIC Premium": "Savings", "Chits": "Savings", "Health Policy": "Needs", "Public Transport": "Needs",
            "Family Trip": "Luxury", "Jewellery": "Luxury", "Homa's and Pooja's": "Wants",
        }.items():
            with self.subTest(category=category):
                self.assertEqual(p.classify_pillar(category), pillar)
        self.assertFalse(matches_any("Refined Oil", ["fine"]))

    def test_money_format(self):
        p = FinanceProfile()
        self.assertEqual(p.format_money(-12345678), "-\u20b91,23,45,678")
        p.apply_currency_preset("USD")
        self.assertEqual(p.format_money(1234567), "$1,234,567")
