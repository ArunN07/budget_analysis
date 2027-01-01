import asyncio
import io
import json
import random
import re
import struct
import unittest
import zipfile
import zlib
from datetime import date
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.advisor import _PanelNotes, build_advisor_plan, build_gap_bridge, build_panel_notes
from app.clustering import best_clusters, build_payee_segments
from app.forecasting import build_forecast, fit_series, simulate
from app.ml_lab import build_ml_lab
from app.png import _chunk, trim_bottom
from app.predictive import (
    build_bill_calendar,
    build_emi_outlook,
    build_lending_outlook,
    build_month_landing,
    build_month_risk,
    build_sinking_fund,
    build_spending_eras,
    build_unusual_payments,
)
from app.profile import FinanceProfile
from app.purpose import build_family_outlook, build_hundred, build_life_chapters, build_life_spiral, build_money_eq, build_purpose, build_values
from app.xlsx import Look, Run, build_xlsx
from tests.test_metrics import make_engine
from tests.test_server import call

TODAY = date(2026, 7, 10)
BUILDERS = [
    build_forecast, build_month_landing, build_bill_calendar, build_unusual_payments, build_spending_eras, build_lending_outlook, build_month_risk, build_emi_outlook,
    build_sinking_fund, build_payee_segments, build_values, build_life_spiral, build_life_chapters, build_money_eq, build_purpose, build_hundred, build_family_outlook,
    build_advisor_plan, build_gap_bridge, build_ml_lab,
]


def household(years=6, seed=3):
    """Six years of a plausible household: living cost jumps two years before the end, rent and an EMI are regular."""
    rng, rows = random.Random(seed), []
    for i in range(years * 12 + 1):  # The last month is the one in progress.
        y, m = divmod((TODAY.year - years) * 12 + TODAY.month - 1 + i, 12)
        d, late = lambda day: f"{y}-{m + 1:02d}-{day:02d}", i >= (years - 2) * 12
        scale = 3 if late else 1
        rows += [
            (d(1), "Bank", "Salary", "Pay", 100000, "Employer"),
            (d(3), "Bank", "House Rent", "Rent", -20000, "Owner"),
            (d(5), "Bank", "Loan", "Car EMI", -9000, "Lender"),
            (d(8), "Card", "Household Expense", "Groceries", -scale * rng.randint(18000, 22000), "Market"),
            (d(15), "Card", "Shopping", "Clothes", -scale * rng.randint(3000, 6000), rng.choice(["Shop A", "Shop B", "Shop C"])),
            (d(18), "Card", "Family Needs", "Mother", -scale * 4000, "Mother"),
            (d(20), "Card", "Temple", "Offering", -rng.randint(300, 900), "Temple"),
            (d(24), "Card", "Medical Expenses", "Pharmacy", -rng.randint(400, 1500), "Pharmacy"),
        ]
        if m + 1 == 11:
            rows.append((d(12), "Card", "Trip", "Holiday", -60000, "Travels"))
        if i % 3 == 0:
            rows += [(d(10), "Bank", "Loan To", "Help", -5000, "Ravi"), (d(26), "Bank", "Loan From", "Back", 4000, "Ravi")]
    rows += [("2026-05-19", "Card", "Shopping", "Laptop", -190000, "Electronics"), ("2026-05-20", "Bank", "Divorce Expenses", "Lawyer", -500000, "Lawyer")]
    return [r for r in rows if r[0] <= TODAY.isoformat()]


class ForecastTests(unittest.TestCase):
    def test_a_yearly_pattern_beats_repeating_last_month(self):
        series = [100.0 + 10 * (i % 12) for i in range(72)]
        fit = fit_series(series, 12)
        expected = [100.0 + 10 * (i % 12) for i in range(72, 84)]
        worst = max(abs(a - b) for a, b in zip(fit["forecast"], expected))
        self.assertLess(worst, 0.4 * max(abs(series[-1] - b) for b in expected))

    def test_models_never_see_the_months_they_are_tested_on(self):
        """Changing only the last month must not change errors measured before it."""
        rng = random.Random(1)
        series = [1000 + rng.randint(-50, 50) for _ in range(60)]
        a = fit_series(series, 3)
        b = fit_series(series[:-1] + [series[-1] + 1], 3)
        self.assertAlmostEqual(a["select_mae"], b["select_mae"], delta=0.5)
        self.assertEqual(len(a["forecast"]), 3)

    def test_forecast_starts_after_the_last_complete_month_and_ranges_are_ordered(self):
        e = make_engine(self, household())
        f = build_forecast(e)
        self.assertEqual(f["future_months"][0], "2026-07")
        sim = simulate(f, 0.0, 12)
        for g in sim["gap"]:
            self.assertLessEqual(g["p10"], g["p90"])
        self.assertLessEqual(sim["total_p10"], sim["total_p50"])
        self.assertAlmostEqual(f["income"][0], 100000, delta=1000)


class PredictiveTests(unittest.TestCase):
    def setUp(self):
        self.e = make_engine(self, household())

    def test_regular_bills_are_found_with_date_and_amount(self):
        b = build_bill_calendar(self.e)
        rent = next(x for x in b["upcoming"] if x["description"] == "Rent")
        self.assertEqual((rent["due"], rent["amount"], rent["cycle"]), ("2026-08-03", 20000, "Monthly"))
        self.assertGreaterEqual(b["accuracy"]["hit_rate_pct"], 90)

    def test_the_month_living_cost_jumped_is_found(self):
        eras = build_spending_eras(self.e)["eras"]
        self.assertIn("2024-07", [x["start"] for x in eras])

    def test_a_one_off_purchase_stands_out(self):
        items = build_unusual_payments(self.e)["items"]
        self.assertIn("Laptop", [i["description"] for i in items[:4]])

    def test_landing_is_never_below_what_is_already_spent(self):
        s = build_month_landing(self.e)["spend"]
        self.assertLessEqual(s["booked"], s["low"])
        self.assertLessEqual(s["low"], s["high"])

    def test_random_high_months_are_reported_as_not_predictable(self):
        r = build_month_risk(self.e)
        if r["available"] and not r["useful"]:
            self.assertEqual(r["source"], "history")
            self.assertEqual(r["probability_pct"], r["base_rate_pct"])

    def test_running_emi_is_active_and_money_lent_is_tracked(self):
        emi = build_emi_outlook(self.e)
        self.assertEqual([(x["loan"], x["emi"]) for x in emi["active"]], [("Car EMI", 9000)])
        lend = build_lending_outlook(self.e)
        self.assertEqual(lend["people"][0]["person"], "Ravi")
        self.assertLessEqual(lend["expected_12m"], lend["outstanding"])


class ClusterTests(unittest.TestCase):
    def test_number_of_groups_comes_from_the_data(self):
        rng = random.Random(2)
        rows = [[c + rng.random(), c + rng.random()] for c in (0, 20, 40) for _ in range(12)]
        labels, k, score = best_clusters(rows, range(2, 7))
        self.assertEqual(k, 3)
        self.assertGreater(score, 0.8)
        self.assertEqual([len(set(labels[i:i + 12])) for i in (0, 12, 24)], [1, 1, 1])


class PurposeTests(unittest.TestCase):
    def test_tiles_add_up_to_what_was_spent(self):
        h = build_hundred(make_engine(self, household()))
        self.assertEqual(sum(p["tiles"] for p in h["parts"]), h["used"])
        self.assertEqual(h["over"], max(0, h["used"] - 100))

    def test_chosen_values_are_compared_with_money(self):
        chosen = ["Learning & Growth", "Family & People", "Health"]
        p = build_purpose(make_engine(self, household(), profile=FinanceProfile(life_values=chosen)))
        self.assertEqual(p["declared"], chosen)
        self.assertEqual(p["alignment"]["gap_value"], "Learning & Growth")
        self.assertIsNone(build_purpose(make_engine(self, household()))["alignment"])

    def test_eq_scores_are_bounded_and_explained(self):
        eq = build_money_eq(make_engine(self, household()))
        skills = next(v for v in eq.values() if isinstance(v, list))
        self.assertEqual(len(skills), 5)
        for s in skills:
            self.assertTrue(0 <= s["score"] <= 100 and s["evidence"] and s["formula"] and s["step"])


    def test_circle_of_care_keeps_people_supported_long_ago(self):
        rows = household() + [("2023-02-10", "Card", "Family Needs", "Father", -7000, "Father")]
        members = {m["name"]: m for m in build_family_outlook(make_engine(self, rows))["members"]}
        self.assertEqual(members["Mother"]["months"], 12)
        self.assertEqual((members["Father"]["months"], members["Father"]["amount_all"], members["Father"]["last_month"]), (0, 7000, "2023-02"))


class AdvisorTests(unittest.TestCase):
    def notes(self, engine, year=None, month=None, account=None):
        return build_panel_notes(engine, year, month, account, True, True)

    def test_every_note_works_in_every_scope_and_avoids_quiet_topics(self):
        e = make_engine(self, household())
        for scope in [(None, None, None), (2026, None, None), (2026, 5, None), (2026, 7, None), (None, None, "Card"), (2021, 1, "Bank")]:
            with self.subTest(scope=scope), self.assertNoLogs(level="ERROR"):
                notes = self.notes(e, *scope)
                self.assertGreater(len(notes), 40)
                text = json.dumps([notes, build_advisor_plan(e)], ensure_ascii=False).lower()
                self.assertNotRegex(text, r"divorce|lawyer|\bnan\b|\binf\b")
                self.assertNotRegex(json.dumps(notes), r"\bNone\b[^ ]|[^.\"] None\b")

    def test_every_panel_has_a_guide_and_a_note(self):
        static = Path(server.__file__).parent / "static"
        guide = {k: re.findall(r'"((?:[^"\\]|\\.)+)"', v) for k, v in re.findall(r'^  "([\w-]+)": \[(.*?)\],?$', (static / "panel_guide.js").read_text(encoding="utf-8"), re.M | re.S)}
        cards = re.split(r'<div (?:id="[\w-]+" )?class="card[ "]', (static / "index.html").read_text(encoding="utf-8"))[1:]
        self.assertGreater(len(cards), 100)
        for card in cards:
            ids = re.findall(r'\bid="([\w-]+)"', card)
            with self.subTest(card=re.search(r'card-title[^>]*>([^<]*)', card)[1]):
                self.assertTrue(any(len(guide.get(i, [])) == 3 for i in ids))
                self.assertTrue(any(hasattr(_PanelNotes, f"n_{i.replace('-', '_')}") for i in ids))
        self.assertLessEqual(set(guide), server.ELEMENT_IDS)

    def test_charts_and_tables_are_not_grid_cells_themselves(self):
        """panel_export.js puts a button before each one. Directly in a .grid-2, that button takes a column of its own."""
        page = (Path(server.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
        parents, bad = [], []
        for close, attrs in re.findall(r"<(/?)div\b([^>]*)>", page):
            if close:
                parents.pop()
                continue
            names = set((re.search(r'class="([^"]*)"', attrs) or ["", ""])[1].split())
            if parents and "grid-2" in parents[-1] and names & {"table-wrap", "chart-box"}:
                bad.append(attrs)
            parents.append(names)
        self.assertEqual((parents, bad), ([], []))

    def test_all_models_accept_tiny_and_empty_ledgers(self):
        tiny = [("2026-06-01", "Bank", "Salary", "Pay", 1000, "Employer"), ("2026-06-02", "Bank", "Food", "Lunch", -40, "Cafe")]
        for rows in ([], tiny, household(1)):
            e = make_engine(self, rows)
            for build in BUILDERS:
                with self.subTest(rows=len(rows), build=build.__name__):
                    json.dumps(build(e), allow_nan=False)
            json.dumps(self.notes(e), allow_nan=False)

    def test_wording_uses_the_profile_currency(self):
        profile = FinanceProfile()
        profile.apply_currency_preset("USD")
        e = make_engine(self, household(), profile=profile)
        self.assertNotIn("₹", json.dumps([self.notes(e), build_advisor_plan(e), build_purpose(e)], ensure_ascii=False))

    def test_bridge_bars_add_up(self):
        b = build_gap_bridge(make_engine(self, household()))
        if b["available"]:
            self.assertAlmostEqual(b["start"] + sum(s["amount"] for s in b["steps"]), b["end"], places=1)


class ExportTests(unittest.TestCase):
    def test_xlsx_keeps_text_and_turns_money_into_numbers(self):
        data = build_xlsx("A/B: test", ["Name", "Amount"], [["<R&D>", "-₹1,23,456"], ["2026-01-05", "007"], ["Share", "+12.5%"]])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            sheet = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("<v>-123456.0</v>", sheet)
        self.assertIn("<v>0.125</v>", sheet)
        self.assertIn("&lt;R&amp;D&gt;", sheet)
        self.assertIn(">2026-01-05<", sheet)
        self.assertIn(">007<", sheet)

    def test_xlsx_looks_like_a_table(self):
        data = build_xlsx("Arun's figures", ["Name", "Amount", "Note"], [["A", "₹10"], ["B", "₹20.50", "x"]])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            sheet, styles = (ElementTree.fromstring(z.read(f"xl/{name}.xml")) for name in ("worksheets/sheet1", "styles"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        xfs, fills = styles.findall("m:cellXfs/m:xf", ns), styles.findall("m:fills/m:fill", ns)
        cells = {c.get("r"): xfs[int(c.get("s"))] for c in sheet.iterfind(".//m:c", ns)}
        self.assertEqual(set(cells), {f"{col}{row}" for col in "ABC" for row in (1, 2, 3)})  # Also the empty C2.
        self.assertTrue(all(x.get("borderId") == "1" for x in cells.values()))
        self.assertIsNotNone(fills[int(cells["A1"].get("fillId"))].find(".//m:fgColor", ns))
        self.assertNotEqual(cells["A2"].get("fillId"), cells["A3"].get("fillId"))
        self.assertEqual(sheet.find("m:autoFilter", ns).get("ref"), "A1:C3")

    def test_xlsx_keeps_the_look_of_a_cell(self):
        used = Look([Run("Blend ", bold=True), Run("used", "0284C7", small=True)], "D9F2FE")
        looks = [[used, Look([Run("₹10", "059669", bold=True)], right=True)], [Look([Run("A & B\nfor <x>", italic=True)], 'x"/><evil'), None]]
        with zipfile.ZipFile(io.BytesIO(build_xlsx("T", ["Name", "Amount"], [["Blend used", "₹10"], ["A & B for <x>", "+5%"]], looks))) as z:
            sheet, styles = (ElementTree.fromstring(z.read(f"xl/{name}.xml")) for name in ("worksheets/sheet1", "styles"))
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        xfs, fonts, fills = (styles.findall(f"m:{k}", ns) for k in ("cellXfs/m:xf", "fonts/m:font", "fills/m:fill"))
        cells = {c.get("r"): c for c in sheet.iterfind(".//m:c", ns)}
        style = {ref: xfs[int(c.get("s"))] for ref, c in cells.items()}
        font = {ref: fonts[int(x.get("fontId"))] for ref, x in style.items()}
        colour = lambda x: x.find(".//m:fgColor", ns).get("rgb")  # noqa: E731
        runs = cells["A2"].findall("m:is/m:r", ns)
        self.assertEqual([x.find("m:t", ns).text for x in runs], ["Blend ", "used"])
        self.assertEqual([x.find("m:rPr/m:b", ns) is not None for x in runs], [True, False])
        self.assertEqual((runs[1].find("m:rPr/m:color", ns).get("rgb"), colour(fills[int(style["A2"].get("fillId"))])), ("FF0284C7", "FFD9F2FE"))
        self.assertEqual((cells["B2"].find("m:v", ns).text, font["B2"].find("m:color", ns).get("rgb"), style["B2"].find("m:alignment", ns).get("horizontal")), ("10.0", "FF059669", "right"))
        self.assertIsNotNone(font["A3"].find("m:i", ns))
        self.assertEqual(style["A3"].get("fillId"), style["B3"].get("fillId"))  # Not a colour: the normal shade of the row stays.

    def test_new_endpoints_answer(self):
        forecast = json.loads(call("GET", "/api/predictions")[1])["forecast"]
        if forecast["available"]:
            self.assertAlmostEqual(forecast["total_gap"], sum(m["gap"] for m in forecast["months"]), delta=0.2)
        for path in ("predictions", "life-values", "family-outlook", "lending-emi", "advisor-plan", "advisor-notes?year=2026&month=5"):
            with self.subTest(path=path):
                self.assertEqual(call("GET", f"/api/{path}")[0], 200)
        status, body = call("POST", "/api/export-table-xlsx", body=json.dumps({"title": "T", "headers": ["A"], "rows": [["1"]], "looks": [[{"runs": [{"text": "1", "bold": True}]}]]}).encode())
        self.assertEqual((status, body[:2]), (200, b"PK"))

    def test_a_computer_without_chrome_gets_a_printable_page(self):
        panel = {"title": "<b>T</b>", "body_html": "<table><tr><td><span class=\"pill\">used</span></td></tr></table>", "theme": "light"}
        with mock.patch.object(server, "_find_browser_exe", return_value=None):
            self.assertFalse(json.loads(call("GET", "/api/meta")[1])["can_export_pdf"])
            self.assertEqual(call("GET", "/api/export-pdf")[0], 501)
            self.assertEqual(call("POST", "/api/export-panel-pdf", body=json.dumps(panel).encode())[0], 501)
            status, body = call("POST", "/api/export-panel-pdf", body=json.dumps({**panel, "as_html": True}).encode())
        self.assertEqual(status, 200)
        self.assertIn(b"&lt;b&gt;T&lt;/b&gt;", body)
        self.assertIn(b'data-theme="light"', body)
        self.assertRegex(body, rb"\.pill \{[^}]*background")  # The style sheet of the page comes along.
        self.assertIn(b"default-src 'none'", body)

    def test_page_export_checks_the_page_and_passes_the_view_on(self):
        self.assertEqual(len(server.TABS), 19)
        self.assertEqual(call("GET", "/api/export-page-png")[0], 400)
        self.assertEqual(call("GET", "/api/export-page-png?tab=overview")[0], 400)  # Whole-page PNG export is disabled.
        for path in ("export-page-png", "export-pdf"):
            for query in ("tab=../../x", "tab=eq&panel=nope", "panel=chart-cashflow"):
                self.assertEqual(call("GET", f"/api/{path}?{query}")[0], 400, query)
        with mock.patch.object(server, "_render_png", return_value=b"\x89PNG") as png:
            status, _ = call("GET", "/api/export-page-png?tab=overview&panel=chart-cashflow")
        self.assertEqual(status, 200)
        self.assertEqual(parse_qs(urlsplit(png.call_args.args[0]).query)["panel"], ["chart-cashflow"])
        self.assertEqual(json.loads(call("GET", "/api/meta")[1])["export_table_rows"], 20)
        with mock.patch.object(server, "_render_pdf", return_value=b"%PDF") as pdf:
            status, _ = call("GET", "/api/export-pdf?tab=eq&panel=chart-eq-radar&part=true&year=2026&theme=neon&exclude_loans=false&view=%7B%22a%22%3A%22%26tab%3Dx%22%7D")
        self.assertEqual(status, 200)
        sent = parse_qs(urlsplit(pdf.call_args.args[0]).query)
        self.assertEqual((sent["tab"], sent["panel"], sent["part"], sent["year"], sent["theme"], sent["exclude_loans"], sent["view"]), (["eq"], ["chart-eq-radar"], ["true"], ["2026"], ["dark"], ["false"], ['{"a":"&tab=x"}']))

    def test_page_image_is_trimmed_and_never_cut(self):
        def png(heights):  # (colour, rows) blocks, 3px wide, RGB
            rows = b"".join((b"\0" + bytes([c]) * 9) * n for c, n in heights)
            head = struct.pack(">IIBBBBB", 3, sum(n for _, n in heights), 8, 2, 0, 0, 0)
            return b"\x89PNG\r\n\x1a\n" + b"".join(_chunk(k, b) for k, b in [(b"IHDR", head), (b"IDAT", zlib.compress(rows)), (b"IEND", b"")])

        trimmed, empty = trim_bottom(png([(9, 40), (1, 300)]), 56)
        self.assertEqual(empty, 300)
        self.assertEqual(struct.unpack(">II", trimmed[16:24]), (3, 96))
        for canvas, renders in [([(9, 40), (1, 300)], 1), ([(1, 40), (9, 300), (7, 1)], 2)]:
            # Content that reaches the bottom of the canvas means the page is taller, so it is drawn again at half size.
            with mock.patch.object(server, "_render_file", return_value=png(canvas)) as draw:
                asyncio.run(server._render_png("http://x", Path("."), 5))
            self.assertEqual(draw.call_count, renders)


if __name__ == "__main__":
    unittest.main()
