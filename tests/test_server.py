import asyncio
import json
import threading
import time
import unittest
from unittest import mock

import tests  # noqa: F401  Before any app module: keeps data/ safe.

from app import server


def call(method, path, headers=None, body=b""):
    """Send one request straight to the ASGI app and return (status, body)."""
    status, _, content = request(method, path, headers, body)
    return status, content


def request(method, path, headers=None, body=b"", client="127.0.0.1", address=("127.0.0.1", 8050)):
    """The same, but returns (status, headers, body)."""
    raw = {"host": "127.0.0.1:8050", "content-type": "application/json", **(headers or {})}
    path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
        "headers": [(k.encode(), v.encode()) for k, v in raw.items()], "client": (client, 1), "server": address,
    }
    sent = []

    async def run():
        done = asyncio.Event()

        async def receive():
            if not done.is_set():
                done.set()
                return {"type": "http.request", "body": body, "more_body": False}
            await asyncio.sleep(3600)

        async def send(message):
            sent.append(message)

        await server.app(scope, receive, send)

    asyncio.run(run())
    return sent[0]["status"], {k.decode(): v.decode() for k, v in sent[0]["headers"]}, b"".join(m.get("body", b"") for m in sent)


class ServerTests(unittest.TestCase):
    def test_other_sites_cannot_read_or_write(self):
        self.assertEqual(call("GET", "/api/meta", {"host": "evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/reload", {"origin": "https://evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/reload", {"origin": "null"})[0], 403)

    def test_own_page_and_cli_are_allowed(self):
        self.assertEqual(call("GET", "/api/meta")[0], 200)
        self.assertEqual(call("POST", "/api/reload", {"origin": "http://127.0.0.1:8050"})[0], 200)
        self.assertEqual(call("POST", "/api/reload")[0], 200)

    def finish_sync(self):
        for _ in range(200):
            state = json.loads(call("GET", "/api/sync/status")[1])
            if state["status"] != "running":
                return state
            time.sleep(0.02)
        self.fail("The sync never ended.")

    def test_a_sync_runs_in_the_background_and_then_offers_the_new_data(self):
        hold = threading.Event()
        before = json.loads(call("GET", "/api/meta")[1])["data_version"]

        def slow_sync(full, progress):
            progress("Downloading…")
            hold.wait(5)
            return {"mode": "smart", "updated_accounts": 1}

        with mock.patch.object(server.session.source, "sync", slow_sync, create=True):
            self.assertEqual(call("POST", "/api/sync")[0], 202)
            self.assertEqual(call("POST", "/api/sync")[0], 409)  # Only one at a time.
            self.assertEqual(json.loads(call("GET", "/api/sync/status")[1])["status"], "running")
            hold.set()
            state = self.finish_sync()
        self.assertEqual((state["status"], state["result"]["updated_accounts"]), ("done", 1))
        self.assertNotEqual(state["meta"]["data_version"], before)

    def test_a_failed_sync_says_why(self):
        with mock.patch.object(server.session.source, "sync", side_effect=RuntimeError("Wrong password"), create=True), self.assertLogs("app.jobs", "ERROR"):
            call("POST", "/api/sync")
            state = self.finish_sync()
        self.assertEqual((state["status"], state["error"]), ("failed", "Wrong password"))

    def test_notes_can_be_asked_for_one_page(self):
        some = json.loads(call("GET", "/api/advisor-notes?tab=overview")[1])
        self.assertTrue(set(some) <= server.TAB_IDS["overview"])
