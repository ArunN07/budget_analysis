import asyncio
import json
import unittest
from unittest import mock

from fastapi import HTTPException

from app import server


def call(method, path, headers=None, body=b""):
    """Send one request straight to the ASGI app and return (status, body)."""
    raw = {"host": "127.0.0.1:8050", "content-type": "application/json", **(headers or {})}
    path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
        "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
        "headers": [(k.encode(), v.encode()) for k, v in raw.items()], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8050),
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
    return sent[0]["status"], b"".join(m.get("body", b"") for m in sent)


class ServerTests(unittest.TestCase):
    def test_other_sites_cannot_read_or_write(self):
        self.assertEqual(call("GET", "/api/meta", {"host": "evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/reload", {"origin": "https://evil.example"})[0], 403)
        self.assertEqual(call("POST", "/api/reload", {"origin": "null"})[0], 403)

    def test_own_page_and_cli_are_allowed(self):
        self.assertEqual(call("GET", "/api/meta")[0], 200)
        self.assertEqual(call("POST", "/api/reload", {"origin": "http://127.0.0.1:8050"})[0], 200)
        self.assertEqual(call("POST", "/api/reload")[0], 200)

    def test_only_one_sync_at_a_time(self):
        with server._sync_lock, mock.patch.object(server, "run_smart_sync") as run:
            with self.assertRaises(HTTPException) as ctx:
                server.api_sync()
        self.assertEqual(ctx.exception.status_code, 409)
        run.assert_not_called()

    def test_import_reports_warnings(self):
        payload = {
            "csv_text": "Date,Amount\n2026-01-05,Rs.500\n2026-01-06,oops\n",
            "mapping": {"date": "Date", "amount": "Amount", "amount_mode": "single"}, "currency_code": "INR",
        }
        status, body = call("POST", "/api/import/commit", body=json.dumps(payload).encode())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["import"]["rows_skipped"], 1)
        self.addCleanup(server.api_update_profile, server.ProfileUpdatePayload(active_source="budgetpulse"))
