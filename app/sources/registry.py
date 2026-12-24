"""All known sources. To add one, write a LedgerSource and list it in default_registry()."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.config import settings
from app.sources.base import LedgerSource
from app.sources.budgetpulse import BudgetPulseSource
from app.sources.uploads import UploadStore


class SourceProvider(Protocol):
    def sources(self) -> Sequence[LedgerSource]: ...


class FixedSources:
    def __init__(self, *sources: LedgerSource) -> None:
        self._sources = sources

    def sources(self) -> Sequence[LedgerSource]:
        return self._sources


class SourceRegistry:
    def __init__(self, *providers: SourceProvider) -> None:
        self._providers = providers

    def all(self) -> list[LedgerSource]:
        return [s for p in self._providers for s in p.sources()]

    def get(self, source_id: str) -> LedgerSource | None:
        return next((s for s in self.all() if s.id == source_id), None)

    @property
    def default(self) -> LedgerSource:
        return self.all()[0]


def default_registry() -> tuple[SourceRegistry, UploadStore]:
    uploads = UploadStore(settings.data_dir / "datasets")
    return SourceRegistry(FixedSources(BudgetPulseSource()), uploads), uploads
