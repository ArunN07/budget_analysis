"""Uploaded files. Every data set has its own folder with its ledger, its balances, and its private settings."""

from __future__ import annotations

import csv
import json
import re
import secrets
import shutil
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import settings
from app.files import replace_file
from app.ingest import NormalizedLedger, write_ledger
from app.profile import FinanceProfile
from app.sources.base import LedgerFiles, LedgerSource

ACCOUNT_TYPES = ("Bank Account", "Credit Card", "Cash or Wallet", "Investment Account")
BALANCE_HEADERS = [
    "Account ID", "Account Name", "Account Type", "Opening Date", "Initial Balance", "Signed Initial Balance", "BudgetPulse Current Balance", "Signed Current Balance",
]
_ID = re.compile(r"up_[0-9a-f]{10}")
STAGED_FOR_SECONDS = 24 * 3600


class UploadedSource(LedgerSource):
    kind = "Uploaded files"

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.id = folder.name
        self.info: dict[str, Any] = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
        self.label = str(self.info.get("label") or self.id)

    @property
    def files(self) -> LedgerFiles:
        balances = self.folder / "balances.csv"
        return LedgerFiles(self.folder / "ledger.csv", balances if balances.exists() else None)

    @property
    def profile_path(self) -> Path:
        return self.folder / "profile.json"

    def describe(self) -> dict[str, Any]:
        return {**super().describe(), "files": self.info.get("files", [])}

    def add(self, ledger: NormalizedLedger, file_name: str, fingerprint: str, mapping: dict[str, Any]) -> dict[str, int]:
        """Add rows that are not there yet. Statements often overlap by some days; two equal payments in one file are both kept."""
        path = self.files.transactions
        old: list[list[str]] = []
        if path.exists():
            with path.open("r", encoding="utf-8", newline="") as fh:
                old = list(csv.reader(fh))[1:]
        left = Counter(map(tuple, old))
        new = []
        for row in ledger.rows:
            key = tuple(row)
            if left[key] > 0:
                left[key] -= 1
            else:
                new.append(row)
        write_ledger(path, sorted([*old, *new], key=lambda r: r[0]))
        accounts = self.info.setdefault("accounts", {})
        for name, (day, balance) in ledger.balances.items():
            known = accounts.setdefault(name, {})
            if day >= known.get("as_of", ""):
                known.update({"as_of": day, "balance": round(balance, 2)})
        self.info.setdefault("files", []).append({"name": file_name, "rows": len(new), "duplicates": len(ledger.rows) - len(new), "added": datetime.now().isoformat(timespec="minutes")})
        self.info.setdefault("mappings", {})[fingerprint] = mapping
        self._save()
        return {"rows_added": len(new), "duplicates": len(ledger.rows) - len(new)}

    def set_accounts(self, accounts: dict[str, dict[str, Any]]) -> None:
        """The type of each account, and its balance today when the files do not tell it."""
        known = self.info.setdefault("accounts", {})
        today = datetime.now().strftime("%Y-%m-%d")
        for name, given in accounts.items():
            entry = known.setdefault(name, {})
            if given.get("type") in ACCOUNT_TYPES:
                entry["type"] = given["type"]
            if isinstance(given.get("balance"), (int, float)) and round(float(given["balance"]), 2) != self._current(name):
                entry.update({"as_of": today, "balance": round(float(given["balance"]), 2)})
        self._save()

    def _current(self, name: str) -> float | None:
        path = self.folder / "balances.csv"
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8", newline="") as fh:
            return next((float(r["Signed Current Balance"]) for r in csv.DictReader(fh) if r["Account Name"] == name), None)

    def _save(self) -> None:
        tmp = self.folder / "dataset.json.tmp"
        tmp.write_text(json.dumps(self.info, indent=2, ensure_ascii=False), encoding="utf-8")
        replace_file(tmp, self.folder / "dataset.json")
        self._write_balances()

    def _write_balances(self) -> None:
        """A balance on a date fixes the balance before and after it, so later files need no new balance."""
        path = self.files.transactions
        known = self.info.get("accounts") or {}
        if not known or not path.exists():
            return
        total: Counter[str] = Counter()
        until: Counter[str] = Counter()
        first: dict[str, str] = {}
        with path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                name, amount = r["Account Name"], float(r["Amount"])
                total[name] += amount
                first.setdefault(name, r["Date"])
                if r["Date"] <= known.get(name, {}).get("as_of", ""):
                    until[name] += amount
        rows = []
        for i, (name, entry) in enumerate(sorted(known.items()), 1):
            opening = round(entry["balance"] - until[name], 2) if "balance" in entry else 0.0
            kind = entry.get("type") or ("Credit Card" if re.search(r"credit|card", name, re.IGNORECASE) else "Bank Account")
            now = round(opening + total[name], 2)
            rows.append([f"{self.id}-{i}", name, kind, first.get(name, ""), opening, opening, now, now])
        tmp = self.folder / "balances.csv.tmp"
        with tmp.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh).writerows([BALANCE_HEADERS, *rows])
        replace_file(tmp, self.folder / "balances.csv")

    def remove(self) -> None:
        shutil.rmtree(self.folder)


class LegacyImportSource(LedgerSource):
    """The single CSV that older versions stored as data/imported_ledger.csv."""

    id = "imported_csv"
    label = "Imported CSV"
    kind = "Uploaded files"

    @property
    def files(self) -> LedgerFiles:
        return LedgerFiles(settings.imported_ledger_path)

    @property
    def profile_path(self) -> Path:
        return settings.imported_ledger_path.with_suffix(".profile.json")

    def load_profile(self) -> FinanceProfile:
        if not self.profile_path.exists() and settings.profile_path.exists():
            shutil.copyfile(settings.profile_path, self.profile_path)  # It used to share these settings.
        return super().load_profile()

    def remove(self) -> None:
        settings.imported_ledger_path.unlink(missing_ok=True)
        self.profile_path.unlink(missing_ok=True)


class UploadStore:
    """Finds, creates, and stages uploads. It is a provider for the source registry."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def _staging(self) -> Path:
        return self.root / ".staging"

    def sources(self) -> list[LedgerSource]:
        found: list[LedgerSource] = [LegacyImportSource()] if settings.imported_ledger_path.exists() else []
        if self.root.exists():
            for folder in sorted(self.root.iterdir()):
                if _ID.fullmatch(folder.name) and (folder / "dataset.json").exists():
                    found.append(UploadedSource(folder))
        return found

    def create(self, label: str, profile: FinanceProfile) -> UploadedSource:
        folder = self.root / f"up_{secrets.token_hex(5)}"
        folder.mkdir(parents=True)
        (folder / "dataset.json").write_text(json.dumps({"label": label.strip()[:60] or "My data"}), encoding="utf-8")
        source = UploadedSource(folder)
        source.save_profile(profile)
        return source

    def stage(self, name: str, data: bytes) -> str:
        """Keep an uploaded file until its columns are mapped."""
        self._staging.mkdir(parents=True, exist_ok=True)
        for old in self._staging.iterdir():
            if time.time() - old.stat().st_mtime > STAGED_FOR_SECONDS:
                old.unlink(missing_ok=True)
        token = secrets.token_hex(16)
        (self._staging / f"{token}.bin").write_bytes(data)
        (self._staging / f"{token}.name").write_text(Path(name.replace("\\", "/")).name[:120] or "file", encoding="utf-8")
        return token

    def staged(self, token: str) -> tuple[str, bytes]:
        if not re.fullmatch(r"[0-9a-f]{32}", token) or not (self._staging / f"{token}.bin").exists():
            raise ValueError("The file is no longer here. Choose it again.")
        return (self._staging / f"{token}.name").read_text(encoding="utf-8"), (self._staging / f"{token}.bin").read_bytes()

    def discard(self, token: str) -> None:
        for ext in ("bin", "name"):
            (self._staging / f"{token}.{ext}").unlink(missing_ok=True)

    def remembered_mapping(self, fingerprint: str) -> dict[str, Any] | None:
        """How a file with the same columns was mapped before."""
        for source in reversed(self.sources()):
            if isinstance(source, UploadedSource) and fingerprint in source.info.get("mappings", {}):
                return source.info["mappings"][fingerprint]
        return None
