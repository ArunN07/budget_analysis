"""The contract of a data source, split into small parts so that a source only promises what it can do."""

from __future__ import annotations

import csv
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from app.profile import FinanceProfile, load_profile, save_profile

Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class LedgerFiles:
    transactions: Path
    balances: Path | None = None


class LedgerSource(ABC):
    """A ledger in the final columns, with its own private settings."""

    id: str
    label: str
    kind: str  # Shown on the card: "Live sync" or "Uploaded files".

    @property
    @abstractmethod
    def files(self) -> LedgerFiles: ...

    @property
    @abstractmethod
    def profile_path(self) -> Path: ...

    @property
    def available(self) -> bool:
        return self.files.transactions.exists()

    def load_profile(self) -> FinanceProfile:
        return load_profile(self.profile_path)

    def save_profile(self, profile: FinanceProfile) -> None:
        save_profile(profile, self.profile_path)

    def describe(self) -> dict[str, Any]:
        path = self.files.transactions
        stats = summarize(path, path.stat().st_mtime_ns) if path.exists() else {"rows": 0, "accounts": 0, "months": {}}
        return {
            "id": self.id, "label": self.label, "kind": self.kind, "available": self.available, **stats,
            "can_sync": isinstance(self, Syncable), "can_remove": isinstance(self, Removable), "can_edit_accounts": isinstance(self, EditableAccounts),
        }


@runtime_checkable
class Syncable(Protocol):
    def sync(self, full: bool, progress: Progress) -> dict[str, Any]: ...


@runtime_checkable
class Removable(Protocol):
    def remove(self) -> None: ...


@runtime_checkable
class EditableAccounts(Protocol):
    def set_accounts(self, accounts: dict[str, dict[str, Any]]) -> None: ...


@lru_cache(maxsize=32)
def summarize(path: Path, _version: int) -> dict[str, Any]:
    """Rows, accounts, and payments per month of a ledger file. The version (file time) keeps the cache honest."""
    from app.analytics import _parse_date  # Imported late: analytics does not depend on sources, and must stay that way.

    months: Counter[str] = Counter()
    accounts: set[str] = set()
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        for row in csv.DictReader(fh):
            day = _parse_date(row.get("Date") or "")
            if day.year >= 1990:
                months[day.strftime("%Y-%m")] += 1
                accounts.add(row.get("Account Name") or "Unknown")
    return {"rows": sum(months.values()), "accounts": len(accounts), "months": dict(sorted(months.items()))}
