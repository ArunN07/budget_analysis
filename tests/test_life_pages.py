import json
import re
import unittest
from datetime import date

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.advisor import build_panel_notes
from app.investing import build_investing, xirr
from app.people import build_owed, build_people
from app.profile import FinanceProfile
from app.separation import _rank_p, build_separation
from tests.test_metrics import make_engine
from tests.test_models import household
from tests.test_server import call


def life(date_="2023-03-15", person="Mother", **extra):
    return FinanceProfile.from_dict({"life_event": {"date": date_, "person": person}, **extra})


def notes(engine):
    return build_panel_notes(engine, None, None, None, True, True)


class SeparationTests(unittest.TestCase):
    def test_periods_leave_out_the_month_of_the_event_and_add_up(self):
        d = build_separation(make_engine(self, household(), profile=life()))
        self.assertEqual((d["period_before"], d["period_after"]), (["2021-03", "2023-02"], ["2023-04", "2026-06"]))
        for p in d["periods"][:1]:
            total = sum(a["before"] for a in d["areas"])
            self.assertAlmostEqual(p["living"] + p["emis"] + p["divorce"], total, delta=1)

    def test_case_costs_are_kept_out_of_living_cost(self):
        d = build_separation(make_engine(self, household(), profile=life()))
        self.assertEqual(d["legal"]["total"], 500000)
        self.assertNotIn(500000, [round(r["living"]) for r in d["line"]])

    def test_city_rides_are_split_into_cabs_and_public_transport(self):
        def ride(day, payee, amount=-200, place="City"):
            return (day, "Card", "Transportation", place, amount, payee)
        rows = [*household(), *[ride(f"2022-{m:02d}-05", "City Bus", -30) for m in range(1, 13)], *[ride(f"2022-{m:02d}-06", "Auto") for m in range(1, 13)]]
        rows += [ride(f"2026-{m:02d}-{d:02d}", "Uber") for m in range(1, 7) for d in range(1, 10)] + [ride("2026-05-20", "KSRTC", -900), ride("2026-05-21", "BMRCL", -50), ride("2026-05-22", "Parking")]
        d = build_separation(make_engine(self, rows, profile=life()))
        r, may = d["rides"], next(m for m in d["rides"]["months"] if m["ym"] == "2026-05")
        self.assertEqual((may["cab_n"], may["cab_spend"], may["public_n"], may["public_spend"]), (9, 1800, 1, 50))  # No long-distance bus and no parking.
        self.assertEqual((r["before"]["cab_n"], r["before"]["public_n"], r["recent"]["cab_n"]), (0.5, 0.5, 9))
        self.assertIn("Trade every third cab ride", [s["title"] for s in d["steps"]])
        calm = build_separation(make_engine(self, household(), profile=life()))
        self.assertNotIn("Trade every third cab ride", [s["title"] for s in calm["steps"]])

    def test_one_large_payment_is_not_called_a_lasting_change(self):
        rows = [*household(), ("2025-03-03", "Card", "Ornaments", "Necklace", -300000, "Jeweller")]
        d = build_separation(make_engine(self, rows, profile=life()))
        self.assertNotIn("Gold & ornaments", [a["key"] for a in d["areas"]])  # One necklace is not a monthly cost of gold.
        self.assertGreater(next(a for a in d["areas"] if a["key"] == "One-time purchases")["after"], 0)
        self.assertEqual(d["living"], build_separation(make_engine(self, household(), profile=life()))["living"])
        self.assertLess(_rank_p([1.0] * 12 + [2.0], [5.0] * 12), 0.05)
        self.assertGreater(_rank_p([1.0, 2.0, 3.0, 4.0], [1.0, 2.0, 3.0, 4.0]), 0.9)

    def test_only_its_own_page_may_name_the_separation(self):
        e = make_engine(self, household(), profile=life())
        found = notes(e)
        self.assertIn("500,000", found["chart-sep-legal"]["insight"].replace("5,00,000", "500,000"))
        others = json.dumps({k: v for k, v in found.items() if "sep" not in k.split("-")}).lower()
        self.assertNotRegex(others, r"divorce|separation|lawyer")
        self.assertNotRegex(json.dumps(build_investing(e)).lower(), r"divorce|separation|your case")

    def test_people_are_shown_by_relation_unless_names_are_wanted(self):
        family = [{"name": "Asha", "relation": "wife", "keywords": ["asha"], "is_primary": True}]
        rows = [*household(), *[(f"2026-0{m}-06", "Card", "Family Needs", "Asha", -14000, "Asha") for m in range(1, 7)]]
        for show in (False, True):
            e = make_engine(self, rows, profile=life(person="", family_members=family, show_names=show))  # No relation chosen: the wife is the partner.
            d, text = build_separation(e), json.dumps(notes(e))
            self.assertEqual(next(a["name"] for a in d["areas"] if a["key"] == "Support for {person}"), "Support for Asha" if show else "Support for your wife")
            self.assertEqual("for Asha" in text, show)
        self.assertEqual(life(kind="divorce").life_event["kind"], "divorce")

    def test_a_renamed_person_keeps_payments_and_the_event(self):
        family = [{"name": "Asha", "relation": "wife", "keywords": ["spouse"], "is_primary": True}]
        rows = [*household(), *[(f"2026-0{m}-06", "Card", "Family Needs", "Asha", -14000, "Asha") for m in range(1, 7)]]
        shown = lambda p: [a["now"] for a in build_separation(make_engine(self, rows, profile=p))["areas"] if a["key"] == "Support for {person}"]
        before = life(person="Asha", family_members=family)
        self.assertEqual(shown(before), [7000])  # The name itself is a search word.
        renamed = life(person="Asha", family_members=[{**family[0], "name": "Wife", "keywords": ["spouse", "asha"]}])
        self.assertEqual(shown(renamed), [7000])  # Also in profiles where the event still has the old name.

    def test_no_date_and_short_histories_explain_themselves(self):
        self.assertIn("date", build_separation(make_engine(self, household()))["reason"])
        for profile in (life("2026-06-20"), life("2020-07-05")):
            self.assertFalse(build_separation(make_engine(self, household(), profile=profile))["available"])
        self.assertEqual(life("2024-13-99").life_event, {})


class InvestingTests(unittest.TestCase):
    def ledger(self):
        fund = [(f"{2020 + i // 12}-{i % 12 + 1:02d}-07", "Bank", "Investments", "Mutual Funds", -5000, "Index Fund") for i in range(60)]
        return [*household(), *fund, ("2025-02-03", "Bank", "Investments", "Mutual Funds", 200000, "Index Fund"), ("2025-02-04", "Bank", "Loan To", "Help", -150000, "Ravi"),
                ("2023-03-01", "Bank", "Investments", "Fixed Deposit", -100000, "Bank"), ("2022-01-10", "Bank", "Investments", "Site", -300000, "Seller")]

    def test_yearly_return(self):
        self.assertAlmostEqual(xirr([(date(2020, 1, 1), -100.0), (date(2021, 1, 1), 110.0)]), 10.0, delta=0.1)
        self.assertAlmostEqual(xirr([(date(2020, 1, 1), -100.0), (date(2022, 1, 1), 81.0)]), -10.0, delta=0.1)
        self.assertIsNone(xirr([(date(2020, 1, 1), -100.0)]))
        self.assertIsNone(xirr([(date(2020, 1, 1), -100.0), (date(2020, 1, 20), 110.0)]))

    def test_unknown_values_stay_unknown_until_entered(self):
        site = next(h for h in build_investing(make_engine(self, self.ledger()))["holdings"] if h["name"] == "Site")
        self.assertEqual((site["status"], site["rate"], site["inside"]), ("Still inside", None, 300000))
        profile = FinanceProfile.from_dict({"investment_values": {"Site": 600000, "bad": "x", "worse": -5}})
        self.assertEqual(profile.investment_values, {"Site": 600000.0})
        d = build_investing(make_engine(self, self.ledger(), profile=profile))
        site = next(h for h in d["holdings"] if h["name"] == "Site")
        self.assertGreater(site["rate"], 10)
        self.assertEqual(site["inside"], 600000)

    def test_no_return_is_claimed_when_the_price_paid_by_a_bank_is_missing(self):
        emis = [(f"{y}-{m:02d}-09", "Bank", "Loan", "Site Loan", -10000, "Lender") for y in (2023, 2024, 2025) for m in range(1, 13)]
        profile = FinanceProfile.from_dict({"investment_values": {"Site": 600000}})
        site = lambda rows: next(h for h in build_investing(make_engine(self, rows, profile=profile))["holdings"] if h["name"] == "Site")
        self.assertGreater(site(self.ledger())["rate"], 10)
        self.assertEqual((site([*self.ledger(), *emis])["rate"], site([*self.ledger(), *emis])["put"]), (None, 300000))
        both = [("2022-12-20", "Bank", "Loan", "Site Loan", 280000, "Lender"), ("2022-12-20", "Bank", "Investments", "Site", -280000, "Seller")]
        full = site([*self.ledger(), *emis, *both])
        self.assertEqual((full["put"], full["gain"], full["financed"]), (580000, 20000, 280000))  # The EMIs are no part of it.

    def test_findings_come_from_the_records(self):
        d = build_investing(make_engine(self, self.ledger()))
        titles = [m["title"] for m in d["mistakes"]]
        self.assertIn("Funds were sold while money was lent out", titles)
        self.assertIn("A deposit without a recorded return", titles)
        self.assertAlmostEqual(sum(k["amount"] for k in d["inside"]), d["total_inside"], delta=1)
        self.assertTrue(all(0 <= h["score"] <= 100 for h in d["habits"]))
        # Loans and money that people return are not income, so they must not shrink the share of the EMIs.
        self.assertAlmostEqual(next(s for s in d["shares"] if s["year"] == 2025)["emis"], 9.0, delta=0.2)

    def test_something_paid_for_but_not_received_comes_first(self):
        rows = [*self.ledger(), *[(f"2026-0{m}-09", "Bank", "Loan", "Site Loan", -10000, "Lender") for m in range(1, 7)]]
        d = build_investing(make_engine(self, rows, profile=FinanceProfile.from_dict({"undelivered": ["Site"]})))
        self.assertEqual((d["waiting"][0]["put"], d["waiting"][0]["to"], d["waiting"][0]["emi"], d["land"]["names"]), (300000, "Seller", 10000, []))
        self.assertIn("never handed over", d["mistakes"][0]["title"])
        self.assertIn("Secure Site", d["steps"][0]["title"])
        plain = build_investing(make_engine(self, rows))
        self.assertEqual(plain["waiting"], [])  # Gone as soon as the tick is removed.
        spread = [next(h["score"] for h in x["habits"] if h["name"] == "Spread") for x in (d, plain)]
        self.assertEqual(spread[0], spread[1])  # Money at risk must not improve a score.

    def test_advice_follows_the_cash_that_is_there(self):
        def titles(cash):
            d = build_investing(make_engine(self, self.ledger(), balances=[("Bank", "Bank Account", cash)]))
            return d["needs"], [s["title"] for s in d["steps"]] + [m["title"] for m in d["mistakes"]]
        needs, poor = titles(100)
        self.assertIn("One month of needs in cash", poor)
        self.assertIn("Investing without a cushion", poor)
        self.assertIn("Grow the cushion to three months", titles(needs * 2)[1])
        self.assertFalse({"One month of needs in cash", "Grow the cushion to three months", "Investing without a cushion"} & set(titles(needs * 4)[1]))

    def test_a_switch_between_funds_is_not_a_sale(self):
        rows = [*self.ledger(), ("2025-09-01", "Bank", "Investments", "Mutual Funds", 90000, "A"), ("2025-09-01", "Bank", "Investments", "Mutual Funds", -90000, "B")]
        self.assertEqual(next(p for p in build_investing(make_engine(self, rows))["pulse"] if p["ym"] == "2025-09"), {"ym": "2025-09", "bought": 0, "sold": 0})

    def test_small_ledgers_and_other_currencies(self):
        for rows in ([], [("2026-06-01", "Bank", "Investments", "Mutual Funds", -100, "Fund")]):
            self.assertFalse(build_investing(make_engine(self, rows))["available"])
        profile = life()
        profile.apply_currency_preset("USD")
        e = make_engine(self, self.ledger(), profile=profile)
        text = json.dumps([build_investing(e), build_separation(e), notes(e)], ensure_ascii=False, allow_nan=False)
        self.assertNotIn("₹", text)
        self.assertNotIn("14416", text)


class MeaningTests(unittest.TestCase):
    """What a payment was, read from its place, person, and note."""

    def values(self, rows, **raw):
        e = make_engine(self, rows, profile=FinanceProfile.from_dict(raw))
        return {(t.date_str, t.description): (t.meaning, t.care) for t in e.transactions}

    def test_trips_with_temple_payments_are_pilgrimages(self):
        def trip(day, place, payee="Bus", note="", cat="Trip"):
            return (day, "Card", cat, place, -500, payee, note)

        home = [(f"2024-0{m}-20", "Card", "Temple", "Hundi", -50, "Home Temple") for m in range(1, 6)]
        found = self.values([
            trip("2024-03-01", "Hilltown"), trip("2024-03-03", "Hilltown", "Shop", "Pooja items"), trip("2024-04-10", "Hilltown"),
            trip("2024-05-01", "Riverside", cat="Family Trip"), ("2024-05-01", "Card", "Temple", "Hundi", -100, "River Temple"),
            trip("2024-05-20", "Beach"), trip("2024-06-02", "Office Trip", "Hotel", "Temple visit"), *home])
        faith = {k for k, v in found.items() if v[0] == "Faith & Devotion"}
        self.assertEqual(faith, {("2024-03-01", "Hilltown"), ("2024-03-03", "Hilltown"), ("2024-05-01", "Riverside")})  # Not the other visit, the home temple's day, or work.

    def test_rules_in_the_profile_mark_treatment_and_the_travel_to_it(self):
        rules = [{"contains": ["calm clinic"], "value": "Health", "care": True}, {"contains": ["laketown"], "categories": ["Trip"], "near": "calm clinic", "value": "Health", "care": True}, {"contains": ["x"], "value": "Nonsense"}]
        rows = [("2024-06-10", "Card", "Medical Expenses", "Consultation", -300, "Calm Clinic"), ("2024-06-09", "Card", "Trip", "Laketown", -200, "Bus"), ("2024-08-01", "Card", "Trip", "Laketown", -200, "Bus")]
        found = self.values(rows, meanings=rules)
        self.assertEqual([found[k] for k in sorted(found)], [("Health", True), ("Health", True), ("", False)])

    def test_treatment_has_its_own_place_on_the_page(self):
        visits = [(f"2023-{m:02d}-11", "Card", "Medical Expenses", "Consultation", -400, "Calm Clinic") for m in range(5, 13)]
        profile = life(meanings=[{"contains": ["calm clinic"], "value": "Health", "care": True}])
        e = make_engine(self, [*household(), *visits], profile=profile)
        d = build_separation(e)
        self.assertEqual((d["mind"]["days"], d["mind"]["first"], d["mind"]["total"]), (8, "2023-05-11", 3200))
        self.assertIn("never stop or change a medicine", d["steps"][0]["do"])
        self.assertEqual(d["mind"]["place"], "Calm Clinic")
        self.assertIn("Your mind", [lane["name"] for lane in d["health"]["lanes"]])


class PeopleTests(unittest.TestCase):
    def loan(self, day, amount, who, note=""):
        return (day, "Bank", "Loan To" if amount < 0 else "Loan From", who, amount, who, note)

    def test_a_running_plan_is_found_and_advice_follows_it(self):
        rows = [*household(), self.loan("2025-01-05", -500000, "Bala", "Card debt cleared")]
        rows += [self.loan(f"{2025 + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}-10", 10000, "Bala", "Installment") for m in range(3, 19)]
        e = make_engine(self, rows)
        p = next(p for p in build_people(e)["people"] if p["person"] == "Bala")
        self.assertEqual((p["balance"], p["plan"]["monthly"], p["plan"]["months_left"], p["cleared"]), (340000, 10000, 34, 500000))
        d = build_investing(make_engine(self, [*rows, *InvestingTests.ledger(self)[len(household()):]]))
        self.assertIn("On track", [m["weight"] for m in d["mistakes"]])
        self.assertIn("Give Bala's instalment a job", [s["title"] for s in d["steps"]])

    def test_paying_back_is_not_lending(self):
        rows = [*household(), self.loan("2025-01-05", 200000, "Kala", "Land"), self.loan("2025-04-05", -250000, "Kala", "Land debt")]
        flows = build_people(make_engine(self, rows))["flows"]
        self.assertEqual((flows["borrowed"]["2025 Q1"], flows["repaid"]["2025 Q2"], flows["lent"]["2025 Q2"] >= 50000), (200000, 200000, True))

    def test_what_you_owe_starts_when_you_were_last_even(self):
        rows = [*household(),
                self.loan("2015-01-05", 900, "Kala", "Old debt"), self.loan("2015-02-05", -900, "Kala"),  # Settled long ago.
                self.loan("2024-01-05", -300, "Kala"), self.loan("2024-02-05", 1000, "Kala", "Roof"), self.loan("2024-03-05", 50, "Kala", "Lunch"), self.loan("2024-04-05", -200, "Kala"),
                self.loan("2024-05-05", 5000, "Mani", "Divorce Expenses"), self.loan("2024-06-05", -80, "Asha"), self.loan("2024-06-06", 80, "Asha"), self.loan("2024-06-07", -40, "Bala"), self.loan("2024-07-01", 10, "Tara")]
        e = make_engine(self, rows, profile=life())
        owed = build_owed(e)
        self.assertEqual([(r["person"], r["owed"], r["borrowed"], r["paid"], r["since"], r["last_paid"], r["what"]) for r in owed],
                         [("Mani", 5000, 5000, 0, "2024-05-05", None, ""), ("Kala", 550, 750, 200, "2024-02-05", "2024-04-05", "Roof"), ("Tara", 10, 10, 0, "2024-07-01", None, "")])  # Her entry only repeats her name.
        self.assertEqual({r["person"]: -r["owed"] for r in owed}, {p["person"]: p["balance"] for p in build_people(e)["people"] if p["balance"] < 0})

    def test_what_you_owe_follows_the_filters(self):
        rows = [*household(), self.loan("2015-01-05", 900, "Kala"), self.loan("2024-01-05", 100, "Kala")]
        self.assertEqual([(r["owed"], r["counted"]) for r in build_owed(make_engine(self, rows, profile=life(debt_rules={"Kala": {"start": "2020-01-01"}})))], [(100, "since 2020-01-01")])

    def test_payments_passed_on_are_not_new_loans(self):
        rows = [*household()]
        for m in range(1, 6):
            rows += [self.loan(f"2026-0{m}-01", -10000, "Asha", "Gold plan"), self.loan(f"2026-0{m}-04", 10000, "Asha", "Sent to pay gold plan")]
        p = next(p for p in build_people(make_engine(self, rows))["people"] if p["person"] == "Asha")
        self.assertEqual((p["lent_12m"], p["passed"][0]["paid"], p["passed"][0]["back"]), (0, 50000, 50000))


class PageTests(unittest.TestCase):
    def test_endpoints_and_bad_input(self):
        for path in ("separation", "investing"):
            self.assertEqual(call("GET", f"/api/{path}")[0], 200)
        self.assertEqual(call("POST", "/api/profile", body=b'{"life_event": {"date": "31-31-2024"}}')[0], 400)

    def test_every_page_is_part_of_the_full_report(self):
        renderers = (server.STATIC_DIR / "app.js").read_text(encoding="utf-8").split("const TAB_RENDERERS = {")[1].split("};")[0]
        self.assertEqual(set(re.findall(r"^  (\w+):", renderers, re.M)) - {"setup"}, set(server.TABS))


if __name__ == "__main__":
    unittest.main()
