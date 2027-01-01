import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from dotenv import dotenv_values

from app import auth, server
from tests.test_server import request

PASSWORD = "a long test password"
HASH = auth.hash_password(PASSWORD, n=16, p=1)  # Cheap, so that the tests are fast.
PUBLIC = "budget.example.com"
PDF = b"%PDF-1.4 test"


class LoginTests(unittest.TestCase):
    def setUp(self):
        for patch in (
            mock.patch.object(server.login, "password_hash", HASH),
            mock.patch.object(server.login, "public_host", PUBLIC),
            mock.patch.object(server, "ALLOWED_HOSTS", {"127.0.0.1", PUBLIC}),
            mock.patch.dict(server.login._failures, clear=True),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(server.login._sessions.clear)
        self.addCleanup(server.login._failures.clear)

    def sign_in(self, password=PASSWORD, host="127.0.0.1:8050", client="127.0.0.1"):
        return request("POST", "/login", {"host": host}, json.dumps({"password": password}).encode(), client=client)

    def cookie(self, **kwargs):
        return {"cookie": self.sign_in(**kwargs)[1]["set-cookie"].split(";")[0]}

    def test_every_route_needs_a_login(self):
        paths = set(server.app.openapi()["paths"]) | {"/static/app.js", "/static/index.html", "/openapi.json", "/docs"}
        self.assertGreater(len(paths), 40)
        for path in paths - {"/", "/login"}:
            for method in ("GET", "POST"):
                self.assertEqual(request(method, path)[0], 401, (method, path))
        status, headers, _ = request("GET", "/")
        self.assertEqual((status, headers["location"]), (303, "/login"))
        self.assertEqual(request("GET", "/login")[0], 200)

    def test_sign_in_and_out(self):
        with self.assertLogs("app.auth", "WARNING"):
            self.assertEqual(self.sign_in("wrong password")[0], 401)
        mine = self.cookie()
        status, headers, body = request("GET", "/api/meta", mine)
        self.assertEqual((status, headers["cache-control"], json.loads(body)["login"]), (200, "no-store", True))
        self.assertEqual(request("POST", "/logout", mine)[0], 200)
        self.assertEqual(request("GET", "/api/meta", mine)[0], 401)

    def test_a_session_ends_by_itself(self):
        mine = self.cookie()
        later = auth.time.monotonic() + auth.SESSION_SECONDS + 1
        with mock.patch.object(auth.time, "monotonic", return_value=later):
            self.assertFalse(server.login.is_open(mine["cookie"].split("=", 1)[1]))

    def test_the_cookie_is_secure_on_the_public_address_only(self):
        for host, secure in ((PUBLIC, True), ("127.0.0.1:8050", False)):
            cookie = self.sign_in(host=host)[1]["set-cookie"].lower()
            self.assertEqual("; secure" in cookie, secure)
            self.assertIn("httponly", cookie)
            self.assertIn("samesite=strict", cookie)

    def test_guessing_is_stopped_for_that_client_only(self):
        with self.assertLogs("app.auth", "WARNING"):
            for i in range(auth.MAX_FAILURES):
                self.assertEqual(self.sign_in("wrong password", client=f"2001:db8::{i + 1}")[0], 401)  # One /64 network.
        status, headers, _ = self.sign_in(client="2001:db8::99")
        self.assertEqual(status, 429)
        self.assertGreater(int(headers["retry-after"]), 0)
        self.assertEqual(self.sign_in(client="203.0.113.7")[0], 200)
        later = auth.time.monotonic() + auth.BLOCK_SECONDS + 1
        with mock.patch.object(auth.time, "monotonic", return_value=later):
            self.assertEqual(self.sign_in(client="2001:db8::99")[0], 200)

    def test_an_export_browser_gets_in_until_the_export_ends(self):
        seen = {}

        async def render(url, *args, **kwargs):
            seen["url"] = urlsplit(url)
            seen["ticket"] = parse_qs(seen["url"].query)["ticket"][0]
            seen["open"] = server.login.is_open(seen["ticket"])
            return PDF

        for path, name in (("/api/export-pdf", "_render_pdf"), ("/api/export-page-png?tab=overview&panel=chart-cashflow", "_render_png")):
            with self.subTest(path), mock.patch.object(server, name, render):
                # As in a container behind a proxy: a public Host header, and a server address the host check refuses.
                status, _, body = request("GET", path, {"host": PUBLIC, **self.cookie()}, address=("172.18.0.2", 9000))
                self.assertEqual((status, body), (200, PDF))
                self.assertEqual(seen["url"].netloc, "127.0.0.1:9000")
                self.assertTrue(seen["open"])
                self.assertEqual(request("GET", f"/?ticket={seen['ticket']}")[0], 303)

    def test_a_ticket_opens_the_page_and_its_data(self):
        with server.login.ticket() as ticket:
            self.assertEqual(request("GET", f"/api/meta?ticket={ticket['ticket']}")[0], 401)  # Only the page takes a ticket.
            status, headers, _ = request("GET", f"/?ticket={ticket['ticket']}")
            self.assertEqual(status, 200)
            self.assertEqual(request("GET", "/api/meta", {"cookie": headers["set-cookie"].split(";")[0]})[0], 200)


class LoginSetupTests(unittest.TestCase):
    def test_a_public_address_without_a_login_does_not_start(self):
        for env in ({"BUDGET_PUBLIC_HOST": PUBLIC}, {"BUDGET_PASSWORD_HASH": "plain password"}, {"BUDGET_PUBLIC_HOST": f"https://{PUBLIC}", "BUDGET_PASSWORD_HASH": HASH}):
            with self.subTest(env), self.assertRaises(ValueError):
                auth.Login.from_env(env)

    def test_the_real_hash_works_and_is_safe_in_a_compose_env_file(self):
        stored = auth.hash_password(PASSWORD)
        self.assertNotRegex(stored, r"[$#\s'\"]")
        login = auth.Login(stored)
        self.assertTrue(login.is_open(login.sign_in(PASSWORD, "127.0.0.1")))

    def test_the_command_saves_the_password_and_keeps_the_other_values(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / ".env"
            for path_exists in (False, True):
                if path_exists:
                    env.write_text("# BUDGET_PASSWORD_HASH=scrypt:...\nBUDGETPULSE_EMAIL=me@example.com\nBUDGET_PASSWORD_HASH=old\n", encoding="utf-8")
                shown = io.StringIO()
                with mock.patch.object(auth, "_ENV_FILE", env), mock.patch.object(auth.getpass, "getpass", return_value=PASSWORD), contextlib.redirect_stdout(shown):
                    auth.main()
                self.assertEqual("BUDGET_PASSWORD_HASH=scrypt:" in shown.getvalue(), not path_exists)
                self.assertEqual(env.exists(), path_exists)
            values = dotenv_values(env)
        self.assertEqual(values["BUDGETPULSE_EMAIL"], "me@example.com")
        login = auth.Login.from_env(values)
        self.assertTrue(login.is_open(login.sign_in(PASSWORD, "127.0.0.1")))

    def test_without_a_password_nothing_changes(self):
        self.assertEqual(request("GET", "/api/meta")[0], 200)
        self.assertEqual(request("GET", "/login")[1]["location"], "/")
