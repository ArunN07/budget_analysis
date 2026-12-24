"""The ledger that is open right now. Only this class knows which source, profile, and engine belong together."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from app.analytics import BudgetEngine
from app.files import replace_file
from app.profile import FinanceProfile
from app.sources import LedgerSource, SourceRegistry


class ActiveSourceStore:
    """Remembers the chosen source between starts."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> str | None:
        try:
            return str(json.loads(self.path.read_text(encoding="utf-8"))["source"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def write(self, source_id: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"source": source_id}), encoding="utf-8")
        replace_file(tmp, self.path)


class LedgerSession:
    def __init__(self, registry: SourceRegistry, store: ActiveSourceStore) -> None:
        self.registry, self._store = registry, store
        self._lock = threading.RLock()
        self.source = self._remembered()
        self.profile = self.source.load_profile()
        files = self.source.files
        self.engine = BudgetEngine(files.transactions, files.balances, profile=self.profile)

    def _remembered(self) -> LedgerSource:
        wanted = self._store.read()
        if wanted is None:  # Older versions kept the choice in the main profile.
            wanted = self.registry.default.load_profile().active_source
        found = self.registry.get(wanted)
        return found if found and found.available else self.registry.default

    def activate(self, source_id: str) -> None:
        with self._lock:
            source = self.registry.get(source_id)
            if source is None or not source.available:
                raise ValueError("This data source has no data yet.")
            self._open(source, source.load_profile())
            self._store.write(source.id)

    def reload(self) -> None:
        """Read the files and the settings of the open source again."""
        with self._lock:
            self._open(self.registry.get(self.source.id) or self.registry.default, None)

    def save(self, profile: FinanceProfile | None = None, recompute: bool = True) -> None:
        """Store changed settings and recompute everything with them. recompute=False: the change does not touch the ledger."""
        with self._lock:
            profile = profile or self.profile
            self.source.save_profile(profile)
            self.profile = profile
            if recompute:
                self._open(self.source, self.profile)
            else:
                self.engine.profile = self.profile

    def _open(self, source: LedgerSource, profile: FinanceProfile | None) -> None:
        profile = profile or source.load_profile()
        files = source.files
        self.engine.switch_source(files.transactions, files.balances, profile=profile)
        self.source, self.profile = source, profile
