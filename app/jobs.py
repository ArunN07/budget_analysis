"""One long task at a time, away from the request. Safari gives up on a request after about a minute, and a full sync can take longer."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)


class BackgroundJob:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {"id": 0, "status": "idle", "message": "", "result": None, "error": None}
        self._started = 0.0

    def start(self, work: Callable[[Callable[[str], None]], dict[str, Any]], message: str = "Starting…") -> bool:
        """Run work(progress) in a thread. Returns False when a task is already running."""
        with self._lock:
            if self._state["status"] == "running":
                return False
            self._state = {"id": self._state["id"] + 1, "status": "running", "message": message, "result": None, "error": None}
            self._started = time.monotonic()
        threading.Thread(target=self._run, args=(work,), daemon=True).start()
        return True

    def _run(self, work: Callable[[Callable[[str], None]], dict[str, Any]]) -> None:
        try:
            result = work(lambda text: self._update(message=text))
            self._update(status="done", result=result)
        except Exception as exc:  # The reason must reach the page, whatever it is.
            log.exception("Background task failed")
            self._update(status="failed", error=str(exc) or type(exc).__name__)

    def _update(self, **changes: Any) -> None:
        with self._lock:
            self._state = {**self._state, **changes, "seconds": round(time.monotonic() - self._started, 1)}

    @property
    def state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)
