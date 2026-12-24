import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app.ingest import inspect_table, normalize, read_table, write_ledger
from app.ingest.values import parse_flexible_amount, parse_flexible_date

HDFC = (
    "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
    "05/01/2026,RENT,1,05/01/2026,24000.00,,76000.00\n"
    "15/01/2026,SALARY,2,15/01/2026,,100000.00,176000.00\n"
)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "ledger.csv"

    def commit(self, text, currency=None, **overrides):
        table = read_table(text.encode())
        info = inspect_table(table)
        ledger = normalize(table, {**info["suggested_mapping"], "amount_mode": info["amount_mode"], **overrides}, currency)
        write_ledger(self.out, ledger.rows)
        result = ledger.summary()
        rows = [line.split(",") for line in self.out.read_text(encoding="utf-8").splitlines()[1:]]
        return result, [(r[0], float(r[4])) for r in rows]

    def test_amount_formats(self):
        cases = {
            "Rs.500": 500.0, "Rs. 1,250.50": 1250.5, "1,00,000": 100000.0, "(145.50)": -145.5, "500.00-": -500.0,
            "\u2212145.50": -145.5, "1,200.00 Dr": -1200.0, "1,200 CR": 1200.0, "": 0.0, "12-34": None, "see note": None,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(parse_flexible_amount(raw), expected)

    def test_date_formats(self):
        for raw in ("15-OCT-2025", "15-Oct-25", "15 October 2025", "15.10.2025", "Wed, 15 Oct 2025", "2025-10-15T09:30:00Z", "15-Oct-2025 10:30:00"):
            with self.subTest(raw=raw):
                self.assertEqual(str(parse_flexible_date(raw))[:10], "2025-10-15")

    def test_bank_statement_with_value_date_uses_debit_and_credit(self):
        _, rows = self.commit(HDFC)
        self.assertEqual(rows, [("2026-01-05", -24000.0), ("2026-01-15", 100000.0)])

    def test_day_month_order_is_decided_for_the_whole_column(self):
        _, rows = self.commit("Date,Amount\n01/05/2026,-1\n01/15/2026,-2\n")
        self.assertEqual([d for d, _ in rows], ["2026-01-05", "2026-01-15"])
        result, rows = self.commit("Date,Amount\n01/05/2026,-1\n", currency="INR")
        self.assertEqual(rows[0][0], "2026-05-01")
        self.assertTrue(result["warnings"])
        with self.assertRaises(ValueError):
            self.commit("Date,Amount\n15/01/2026,-1\n01/15/2026,-2\n")

    def test_european_csv(self):
        _, rows = self.commit("Date;Description;Amount\n01.02.2025;x;-1.250,50\n02.02.2025;y;-85,00\n")
        self.assertEqual(rows, [("2025-02-01", -1250.5), ("2025-02-02", -85.0)])

    def test_unreadable_rows_are_reported_not_fatal(self):
        result, rows = self.commit("Date,Amount\n2026-01-01,-5\n2026-01-02,12-34\nnot a date,-5\n")
        self.assertEqual(len(rows), 1)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(len(result["warnings"]), 2)

    def test_failed_import_keeps_previous_ledger(self):
        self.commit(HDFC)
        before = self.out.read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            self.commit("Date,Amount\nbad,-5\n")
        self.assertEqual(self.out.read_text(encoding="utf-8"), before)
