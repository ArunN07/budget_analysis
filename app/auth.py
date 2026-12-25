"""Optional login with one password. It is on when BUDGET_PASSWORD_HASH is set, and required when BUDGET_PUBLIC_HOST is set.

Set or change the password with: python -m app.auth
"""

from __future__ import annotations

import base64
import contextlib
import getpass
import hashlib
import hmac
import ipaddress
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Iterator, Mapping
from pathlib import Path

from dotenv import set_key
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

COOKIE = "budget_session"
SESSION_SECONDS = 12 * 3600
TICKET_SECONDS = 300  # Longer than the slowest export; a ticket is withdrawn as soon as its export ends.
MAX_FAILURES = 5
BLOCK_SECONDS = 15 * 60
MIN_PASSWORD_LENGTH = 12
MAX_WAITING = 4  # Checking a password is slow on purpose, so a flood of attempts must not use up every worker thread.

_LOGIN_PAGE = Path(__file__).resolve().parent / "static" / "login.html"
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
_HOST_NAME = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def hash_password(password: str, n: int = 2**15, r: int = 8, p: int = 3) -> str:
    """No "$" in the result, because Docker Compose would read it as a variable."""
    salt = secrets.token_bytes(16)
    parts = (base64.urlsafe_b64encode(raw).decode() for raw in (salt, _scrypt(password, salt, n, r, p)))
    return ":".join(("scrypt", str(n), str(r), str(p), *parts))


def _parse_hash(stored: str) -> tuple[int, int, int, bytes, bytes]:
    try:
        name, n, r, p, salt, digest = stored.split(":")
        parsed = int(n), int(r), int(p), base64.urlsafe_b64decode(salt), base64.urlsafe_b64decode(digest)
        if name != "scrypt" or len(parsed[3]) < 16 or len(parsed[4]) != 32:
            raise ValueError
    except ValueError:
        raise ValueError("BUDGET_PASSWORD_HASH is not valid. Create it with: python -m app.auth") from None
    return parsed


def _client_key(address: str) -> str:
    """One IPv6 user owns a whole /64 network, so count that as one client."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


class TooManyAttempts(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many attempts. Try again later.")
        self.retry_after = retry_after


class Login:
    """Sessions live in memory: signing out really ends one, and a restart ends all of them."""

    def __init__(self, password_hash: str = "", public_host: str = "") -> None:
        if password_hash:
            _parse_hash(password_hash)
        if public_host and not _HOST_NAME.fullmatch(public_host):
            raise ValueError("BUDGET_PUBLIC_HOST must be a host name only, such as budget.example.com.")
        if public_host and not password_hash:
            raise ValueError("BUDGET_PUBLIC_HOST needs a login. Set BUDGET_PASSWORD_HASH; create it with: python -m app.auth")
        self.password_hash, self.public_host = password_hash, public_host
        self._sessions: dict[str, float] = {}
        self._failures: dict[str, tuple[int, float]] = {}
        self._lock, self._checking = threading.Lock(), threading.Lock()
        self._waiting = threading.BoundedSemaphore(MAX_WAITING)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Login:
        return cls(env.get("BUDGET_PASSWORD_HASH", "").strip(), env.get("BUDGET_PUBLIC_HOST", "").strip().lower())

    @property
    def enabled(self) -> bool:
        return bool(self.password_hash)

    def open(self, seconds: float = SESSION_SECONDS) -> str:
        token, now = secrets.token_urlsafe(32), time.monotonic()
        with self._lock:
            self._sessions = {t: end for t, end in self._sessions.items() if end > now}
            self._sessions[token] = now + seconds
        return token

    def is_open(self, token: str | None) -> bool:
        with self._lock:
            return bool(token) and self._sessions.get(token, 0) > time.monotonic()

    def close(self, token: str | None) -> None:
        with self._lock:
            self._sessions.pop(token or "", None)

    @contextlib.contextmanager
    def ticket(self) -> Iterator[dict[str, str]]:
        """Lets the headless browser of one export in, as a query parameter, until that export ends."""
        if not self.enabled:
            yield {}
            return
        token = self.open(TICKET_SECONDS)
        try:
            yield {"ticket": token}
        finally:
            self.close(token)

    def sign_in(self, password: str, address: str) -> str | None:
        """A new session, or None for a wrong password."""
        if not self._waiting.acquire(blocking=False):
            raise TooManyAttempts(5)
        try:
            with self._checking:  # One at a time, so that parallel guesses cannot slip past the limit.
                return self._check(password, _client_key(address))
        finally:
            self._waiting.release()

    def _check(self, password: str, client: str) -> str | None:
        now = time.monotonic()
        self._failures = {c: f for c, f in self._failures.items() if f[1] > now}
        count, until = self._failures.get(client, (0, 0.0))
        if count >= MAX_FAILURES:
            raise TooManyAttempts(int(until - now) + 1)
        n, r, p, salt, digest = _parse_hash(self.password_hash)
        if hmac.compare_digest(_scrypt(password, salt, n, r, p), digest):
            self._failures.pop(client, None)
            return self.open()
        self._failures[client] = (count + 1, now + BLOCK_SECONDS)
        log.warning("Wrong password from %s (%d of %d)", client, count + 1, MAX_FAILURES)
        return None

    def set_cookie(self, request: Request, response: Response, token: str) -> None:
        # The public address always has HTTPS. An SSH tunnel to 127.0.0.1 has not, and Safari drops Secure cookies there.
        secure = bool(self.public_host) and request.url.hostname == self.public_host
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict", secure=secure)


class LoginPayload(BaseModel):
    password: str = Field(max_length=1024)


def build_login_router(login: Login) -> APIRouter:
    router = APIRouter()

    @router.get("/login")
    def login_page(request: Request) -> Response:
        if not login.enabled or login.is_open(request.cookies.get(COOKIE)):
            return RedirectResponse("/", status_code=303)
        return FileResponse(_LOGIN_PAGE, headers={"Cache-Control": "no-store"})

    @router.post("/login")
    def sign_in(request: Request, payload: LoginPayload) -> Response:
        if not login.enabled:
            raise HTTPException(status_code=404, detail="No login is set up.")
        try:
            token = login.sign_in(payload.password, request.client.host if request.client else "")
        except TooManyAttempts as err:
            raise HTTPException(status_code=429, detail=str(err), headers={"Retry-After": str(err.retry_after)}) from None
        if token is None:
            raise HTTPException(status_code=401, detail="Wrong password.")
        response = JSONResponse({"status": "ok"})
        login.set_cookie(request, response, token)
        return response

    @router.post("/logout")
    def sign_out(request: Request) -> Response:
        login.close(request.cookies.get(COOKIE))
        response = JSONResponse({"status": "ok"})
        response.delete_cookie(COOKIE)
        return response

    return router


def main() -> None:
    password = getpass.getpass(f"New password (at least {MIN_PASSWORD_LENGTH} characters): ")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SystemExit(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if getpass.getpass("Repeat it: ") != password:
        raise SystemExit("The two passwords are different.")
    stored = hash_password(password)
    if _ENV_FILE.exists():
        set_key(_ENV_FILE, "BUDGET_PASSWORD_HASH", stored)
        print(f"\nSaved in {_ENV_FILE}. Stop the app and start it again; it then asks for this password.")
    else:  # In a container, .env is on the host.
        print(f"\nAdd this line to .env:\nBUDGET_PASSWORD_HASH={stored}")


if __name__ == "__main__":
    main()
