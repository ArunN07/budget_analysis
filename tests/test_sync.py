import contextlib
import csv
import io
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs

import tests  # noqa: F401  Before any app module: keeps data/ safe.

import export_budgetpulse as sync

HEADER = "Date, Account Name, Category, Description, Amount, Check, Payee, Note\n"


class FakeBudgetPulse(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, status=200):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path != "/accounts":
            return self._send("login")
        rows = "".join(
            f'<tr><td><span id="Account-name-{i}">{a["name"]}</span></td><td><span id="Account-account_type_id-{i}">{a["type"]}</span></td>'
            f'<td><span id="Account-opening_date-{i}">01/01/2020</span></td><td><span id="Account-starting_balance-{i}">&#8360;0</span></td>'
            f'<td></td><td>&#8360;{a["balance"]}</td></tr>'
            for i, a in self.server.accounts.items()
        )
        self._send(f'<div id="manage_accounts"><table>{rows}</table></div>')

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if self.path != "/tools/export_submit":
            return self._send("ok")
        acc_id, kind = form["data[Tools][account]"][0], form["data[Tools][transaction]"][0]
        self.server.exports.append((acc_id, kind))
        fail = self.server.failures.get((acc_id, kind))
        if fail == "500":
            return self._send("error", 500)
        if fail == "html":
            return self._send("<html>Please log in</html>")
        acc = self.server.accounts[acc_id]
        self._send(HEADER + f'{acc["date"]},{acc["name"]},{acc[kind]},x,{"-10" if kind == "expense" else "110"},,,\n')


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeBudgetPulse)
        self.server.exports, self.server.failures = [], {}
        old = (datetime.now() - timedelta(days=200)).strftime("%m/%d/%Y")
        self.server.accounts = {
            "1": {"name": "Bank", "type": "Savings", "balance": "100.00", "date": old, "expense": "Food", "income": "Salary"},
            "2": {"name": "Card", "type": "Credit Card", "balance": "40.00", "date": old, "expense": "Fuel", "income": "Cashback"},
        }
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.tmp = Path(tempfile.mkdtemp(prefix="sync_"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out, self.bal, self.cache = self.tmp / "full.csv", self.tmp / "bal.csv", self.tmp / "accounts"
        base = f"http://127.0.0.1:{self.server.server_port}"
        for name, value in {
            "BASE_URL": base, "LOGIN_URL": f"{base}/users/login", "ACCOUNTS_URL": f"{base}/accounts",
            "EXPORT_URL": f"{base}/tools/export_submit", "ACCOUNTS_DIR": self.cache,
        }.items():
            patcher = mock.patch.object(sync, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        env.start()
        self.addCleanup(env.stop)

    def run_sync(self, full=False):
        self.server.exports.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            return sync.run_smart_sync(self.out, self.bal, full)

    def categories(self):
        with self.out.open(encoding="utf-8", newline="") as fh:
            return sorted(r[2] for r in list(csv.reader(fh))[1:])

    def test_unchanged_idle_accounts_are_cached(self):
        self.run_sync()
        self.assertEqual(self.categories(), ["Cashback", "Food", "Fuel", "Salary"])
        self.assertEqual(self.run_sync()["updated_accounts"], 0)
        self.assertEqual(self.server.exports, [])
        self.server.accounts["2"]["balance"] = "55.00"
        self.assertEqual(self.run_sync()["updated_accounts"], 1)
        self.assertEqual({a for a, _ in self.server.exports}, {"2"})

    def test_failed_download_changes_nothing_and_is_retried(self):
        self.run_sync()
        snapshot = {p.name: p.read_bytes() for p in [*self.cache.iterdir(), self.out, self.bal]}
        for failure in ("500", "html"):
            with self.subTest(failure=failure):
                self.server.accounts["1"].update(balance="90.00", expense="Medical")
                self.server.failures = {("1", "income"): failure}
                with self.assertRaises(Exception):
                    self.run_sync()
                self.assertEqual({p.name: p.read_bytes() for p in [*self.cache.iterdir(), self.out, self.bal]}, snapshot)
        self.server.failures = {}
        self.run_sync()
        self.assertIn("Medical", self.categories())

    def test_half_or_poisoned_cache_is_not_trusted(self):
        self.run_sync()
        (self.cache / "1_Bank_income.csv").unlink()
        (self.cache / "2_Card_income.csv").write_text("<html>login</html>")
        self.assertEqual(self.run_sync()["updated_accounts"], 2)
        self.assertEqual(self.categories(), ["Cashback", "Food", "Fuel", "Salary"])

    def test_edits_that_keep_the_balance_are_picked_up(self):
        self.server.accounts["1"]["date"] = datetime.now().strftime("%m/%d/%Y")
        self.run_sync()
        self.server.accounts["1"]["expense"] = "Medical"
        self.run_sync()
        self.assertIn("Medical", self.categories())
        self.assertEqual({a for a, _ in self.server.exports}, {"1"})

    def test_old_cache_expires(self):
        self.run_sync()
        stamp = time.time() - (sync.CACHE_MAX_AGE_DAYS + 1) * 86400
        os.utime(self.cache / "2_Card_income.csv", (stamp, stamp))
        self.run_sync()
        self.assertEqual({a for a, _ in self.server.exports}, {"2"})

    def test_renamed_account_does_not_duplicate_rows(self):
        self.run_sync()
        self.server.accounts["1"].update(name="Main Bank", balance="101.00")
        self.run_sync()
        self.assertEqual(self.categories(), ["Cashback", "Food", "Fuel", "Salary"])
        self.assertEqual(len(list(self.cache.glob("1_*.csv"))), 2)

    def test_overpaid_credit_card_is_an_asset(self):
        self.server.accounts["2"]["balance"] = "-25.00"
        self.run_sync()
        with self.bal.open(encoding="utf-8", newline="") as fh:
            card = next(r for r in csv.DictReader(fh) if r["Account Name"] == "Card")
        self.assertEqual(card["Signed Current Balance"], "25.00")

    @unittest.skipUnless(sys.platform == "win32", "Windows proxy fallback")
    def test_powershell_transport(self):
        with mock.patch.object(sync, "_connect") as connect:
            transport = sync.PowerShellTransport("test@example.com", "x", "")
            connect.return_value = (transport, transport.accounts_html())
            self.assertEqual(self.run_sync()["updated_accounts"], 2)
        self.assertEqual(self.categories(), ["Cashback", "Food", "Fuel", "Salary"])
