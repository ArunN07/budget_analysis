"""BudgetPulse: a ledger that is downloaded from budgetpulse.com."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.config import settings
from app.sources.base import LedgerFiles, LedgerSource, Progress


class BudgetPulseSource(LedgerSource):
    id = "budgetpulse"
    label = "BudgetPulse"
    kind = "Live sync"

    @property
    def files(self) -> LedgerFiles:
        return LedgerFiles(settings.budgetpulse_export_path, settings.budgetpulse_balances_path)

    @property
    def profile_path(self) -> Path:
        return settings.profile_path

    def sync(self, full: bool, progress: Progress) -> dict[str, Any]:
        from export_budgetpulse import run_smart_sync  # Only needed for a sync, so other sources work without it.

        summary = run_smart_sync(force_full=full, progress=progress)
        return {k: summary[k] for k in ("mode", "updated_accounts", "skipped_accounts", "elapsed_sec", "total_rows", "max_date")}
