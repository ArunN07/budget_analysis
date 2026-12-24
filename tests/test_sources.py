import ast
import csv
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server
from app.files import replace_file
from app.ingest import inspect_table, normalize, read_table
from app.profile import FinanceProfile
from app.sources import LedgerFiles, LedgerSource, Removable, SourceRegistry, Syncable
from app.sources.registry import FixedSources
from app.xlsx import build_xlsx
from tests.test_server import call


def post(path, payload):
    status, body = call("POST", path, body=json.dumps(payload).encode() if isinstance(payload, dict) else payload)
    return status, json.loads(body)


STATEMENT = b"""Some Bank Limited
12 Main Road
Account,12345

Txn Date,Narration,Amount,Dr / Cr,Closing Balance,Tag
01/03/2026,SALARY,50000.00,CR,60000.00,Pay
28/03/2026,RENT,20000.00,DR,40000.00,Rent
28/03/2026,TEA,20.00,DR,39980.00,Food
28/03/2026,TEA,20.00,DR,39960.00,Food
"""


class ReaderTests(unittest.TestCase):
    def test_bank_header_block_direction_column_and_balance(self):
        table = read_table(STATEMENT)
        info = inspect_table(table)
        self.assertEqual((table.skipped_top, info["amount_mode"], info["suggested_mapping"]["direction"], info["suggested_mapping"]["balance"]), (3, "flag", "Dr / Cr", "Closing Balance"))
        ledger = normalize(table, {**info["suggested_mapping"], "amount_mode": "flag", "default_account": "My Bank"})
        self.assertEqual([float(r[4]) for r in ledger.rows], [50000, -20000, -20, -20])
        self.assertEqual(ledger.balances, {"My Bank": ("2026-03-28", 39960)})

    def test_newest_first_statements_use_the_first_balance(self):
        rows = STATEMENT.decode().splitlines()
        table = read_table("\n".join([*rows[:5], *reversed(rows[5:])]).encode())
        ledger = normalize(table, {**inspect_table(table)["suggested_mapping"], "amount_mode": "flag", "default_account": "B"})
        self.assertEqual(ledger.balances["B"][1], 39960)

    def test_excel_with_date_cells(self):
        book = io.BytesIO()
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        with zipfile.ZipFile(book, "w") as z:
            z.writestr("xl/sharedStrings.xml", f"<sst {ns}><si><t>Date</t></si><si><t>Amount</t></si><si><r><t>Pay</t></r><r><t>ee</t></r></si></sst>")
            z.writestr("xl/styles.xml", f'<styleSheet {ns}><numFmts><numFmt numFmtId="170" formatCode="dd\\-mmm\\-yy"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="170"/></cellXfs></styleSheet>')
            z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="D1" t="s"><v>2</v></c></row>'
                       '<row><c r="A2" s="1"><v>46082</v></c><c r="B2"><v>-12.5</v></c><c r="D2" t="inlineStr"><is><t>Shop</t></is></c></row></sheetData></worksheet>')
        self.assertEqual(read_table(book.getvalue()).records, [{"Date": "2026-03-01", "Amount": "-12.5", "Payee": "Shop"}])
        # Our own Excel exports can be read back.
        self.assertEqual(read_table(build_xlsx("T", ["Date", "Amount"], [["2026-01-05", "7"]])).records, [{"Date": "2026-01-05", "Amount": "7"}])

    def test_other_formats_and_clear_errors(self):
        self.assertEqual(read_table(b'{"data":[{"date":"2026-01-05","amount":-3}]}').records, [{"date": "2026-01-05", "amount": "-3"}])
        self.assertEqual(read_table("Datum;Date;Amount\n1;2026-01-05;-3,5\n".encode("utf-16")).headers, ["Datum", "Date", "Amount"])
        for data in (b"", b"\xd0\xcf\x11\xe0old", b"PK\x03\x04broken", b"[1, 2]"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_table(data)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(self.reset)

    def reset(self):
        server.session.source = server.registry.default
        server.session._store.path.unlink(missing_ok=True)
        shutil.rmtree(server.uploads.root, ignore_errors=True)
        server.session.reload()

    def load(self, data, label="Trial", source_id=""):
        status, info = post("/api/uploads?name=march.csv", data)
        self.assertEqual(status, 200, info)
        mapping = {**info["suggested_mapping"], "amount_mode": info["amount_mode"], "default_account": "My Bank"}
        status, out = post("/api/uploads/commit", {"token": info["token"], "mapping": mapping, "label": label, "source_id": source_id})
        self.assertEqual(status, 200, out)
        return info, out

    def test_upload_becomes_the_open_source_with_its_own_settings(self):
        main_profile = server.registry.default.profile_path.read_text(encoding="utf-8")
        _, out = self.load(STATEMENT)
        meta = out["meta"]
        self.assertEqual((meta["source"]["label"], meta["source"]["can_sync"], meta["total_transactions"], meta["pages_off"]), ("Trial", False, 4, ["separation"]))
        self.assertEqual(server.engine.net_worth_totals()["assets"], 39960)  # The closing balance, not the sum of the rows.
        self.assertEqual(post("/api/sync", {})[0], 400)
        post("/api/setup/categories", {"changes": {"Pay": {"role": "transfer"}, "Food": {"pillar": "Luxury"}}})
        self.assertEqual({t.category: (t.kind, t.pillar) for t in server.engine.transactions}["Pay"][0], "transfer")
        self.assertEqual(server.session.profile.classify_pillar("Food"), "Luxury")
        post("/api/setup/categories", {"changes": {"Pay": {}, "Food": {}}})
        self.assertEqual((server.session.profile.role_of("Pay"), server.session.profile.category_overrides), ("auto", {}))
        self.assertEqual(server.registry.default.profile_path.read_text(encoding="utf-8"), main_profile)

    def test_overlapping_statement_adds_only_new_rows_and_keeps_the_mapping(self):
        _, first = self.load(STATEMENT)
        more = STATEMENT + b"02/04/2026,RENT,20000.00,DR,19960.00,Rent\n"
        info, out = self.load(more, source_id=first["source"])
        self.assertEqual((out["import"]["rows_added"], out["import"]["duplicates"], out["meta"]["total_transactions"]), (1, 4, 5))
        self.assertEqual(info["remembered"]["category"], "Tag")
        self.assertEqual(server.engine.net_worth_totals()["assets"], 19960)

    def test_accounts_can_be_corrected_and_the_data_set_removed(self):
        server.registry.default.files.transactions.write_text("Date,Account Name,Category,Description,Amount\n2026-01-01,A,Food,x,-1\n", encoding="utf-8")
        self.addCleanup(server.registry.default.files.transactions.unlink)
        _, out = self.load(STATEMENT)
        post("/api/setup/accounts", {"accounts": {"My Bank": {"type": "Credit Card", "balance": -500}, "unknown": {"balance": 9}}})
        self.assertEqual(server.engine.net_worth_totals(), {"assets": 0, "liabilities": -500, "computed_net_worth": -500})
        status, _ = post("/api/setup/source/remove", {"id": out["source"]})
        self.assertEqual((status, server.session.source.id, server.uploads.sources()), (200, "budgetpulse", []))
        self.assertEqual(post("/api/setup/source/remove", {"id": "budgetpulse"})[0], 400)

    def test_bad_requests_are_refused(self):
        self.assertEqual(post("/api/uploads/preview", {"token": "../../profile", "mapping": {}})[0], 400)
        self.assertEqual(post("/api/setup/source", {"id": "../x"})[0], 400)
        self.assertEqual(post("/api/setup/categories", {"changes": {"A": {"role": "admin"}}})[0], 400)
        info = post("/api/uploads?name=x.csv", STATEMENT)[1]
        self.assertEqual(post("/api/uploads/preview", {"token": info["token"], "mapping": {"date": "Nope"}})[0], 400)

    def test_a_new_kind_of_source_needs_no_change_elsewhere(self):
        root = server.uploads.root
        root.mkdir(parents=True, exist_ok=True)
        ledger = root / "bank.csv"
        with ledger.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([["Date", "Account Name", "Category", "Description", "Amount"], ["2026-01-05", "A", "Food", "x", "-5"]])

        class Bank(LedgerSource):
            id, label, kind = "bank", "Bank API", "Live sync"
            files = LedgerFiles(ledger)
            profile_path = root / "bank.json"

            def sync(self, full, progress):
                return {}

        source = SourceRegistry(FixedSources(Bank())).get("bank")
        self.assertTrue(isinstance(source, Syncable) and not isinstance(source, Removable))
        self.assertEqual((source.describe()["rows"], source.describe()["can_sync"]), (1, True))


class ReplaceFileTests(unittest.TestCase):
    """Windows refuses to replace a file while a virus scanner or the search index has it open."""

    def test_waits_for_a_short_lock_and_reports_a_long_one(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("app.files.time.sleep"):
            tmp, target = Path(folder) / "a.tmp", Path(folder) / "a.json"
            tmp.write_text("new", encoding="utf-8")
            target.write_text("old", encoding="utf-8")
            with mock.patch("app.files.os.replace", side_effect=PermissionError), self.assertRaises(PermissionError):
                replace_file(tmp, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            real, busy = os.replace, [PermissionError(), PermissionError()]
            with mock.patch("app.files.os.replace", side_effect=lambda *a: (_ for _ in ()).throw(busy.pop()) if busy else real(*a)):
                replace_file(tmp, target)
            self.assertEqual(target.read_text(encoding="utf-8"), "new")


class GenericProfileTests(unittest.TestCase):
    def test_people_from_the_settings_count_as_family(self):
        p = FinanceProfile.from_dict({"family_members": [{"name": "Asha", "keywords": ["asha"]}]})
        self.assertTrue(p.has_tag("Asha School", "family"))
        self.assertEqual(p.classify_value("Asha pocket", "Needs"), "Family & People")


class RealDataTests(unittest.TestCase):
    def test_every_test_file_is_redirected_before_the_app_loads(self):
        """Started without -t, unittest skips tests/__init__.py. Tests then once deleted the real ledger."""
        for path in Path(__file__).parent.glob("test_*.py"):
            names = [n for node in ast.parse(path.read_text(encoding="utf-8")).body if isinstance(node, (ast.Import, ast.ImportFrom))
                     for n in ([node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names])]
            first = next(i for i, n in enumerate(names) if n.split(".")[0] in ("app", "export_budgetpulse"))
            self.assertIn("tests", names[:first], path.name)


class OldestPythonTests(unittest.TestCase):
    def test_no_quotes_of_the_same_kind_inside_an_f_string(self):
        """Python 3.12 allows them, 3.11 refuses to start. Macs often have 3.11."""
        root = Path(server.__file__).resolve().parent.parent
        for path in [*root.glob("*.py"), *(root / "app").rglob("*.py")]:
            source = path.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.JoinedStr):
                    text = ast.get_source_segment(source, node) or ""
                    quote = text.lstrip("rRfFbB")[:1]
                    if quote and not text.lstrip("rRfFbB").startswith(quote * 3) and len(node.values) and node.lineno == node.end_lineno:
                        inner = [ast.get_source_segment(source, v.value) or "" for v in node.values if isinstance(v, ast.FormattedValue)]
                        self.assertFalse(any(quote in x for x in inner), f"{path.name}:{node.lineno}")
