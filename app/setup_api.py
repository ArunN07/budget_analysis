"""Settings, first part: choose a source, map a file to the final columns, and say what the categories mean."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.ingest import CANONICAL_HEADERS, NormalizedLedger, describe_fields, inspect_table, normalize, read_table
from app.profile import CATEGORY_ROLES, CURRENCY_PRESETS, FinanceProfile
from app.session import LedgerSession
from app.sources import EditableAccounts, Removable, SourceRegistry
from app.sources.uploads import ACCOUNT_TYPES, UploadedSource, UploadStore

MAX_UPLOAD = 60 * 1024 * 1024
PILLARS = ("Needs", "Wants", "Luxury", "Savings")
PERSONAL_PAGES = ["separation"]  # Off for a new data set, because few people need them.


class SourceChoice(BaseModel):
    id: str


class MappingPayload(BaseModel):
    token: str
    mapping: dict[str, Any]
    currency_code: str = "INR"


class CommitPayload(MappingPayload):
    label: str = Field(default="", max_length=60)
    source_id: str = ""  # Add to this data set; empty makes a new one.


class CategoryChoice(BaseModel):
    role: str = "auto"
    pillar: str = "auto"
    limit: float | None = Field(default=None, ge=0, le=100)  # The largest cut in %; None leaves it to the plan.


class CategoriesPayload(BaseModel):
    changes: dict[str, CategoryChoice]


class AccountsPayload(BaseModel):
    accounts: dict[str, dict[str, Any]]


def _categories(session: LedgerSession) -> list[dict[str, Any]]:
    profile, stats = session.profile, {}
    for t in session.engine.transactions:
        c = stats.setdefault(t.category, {"name": t.category, "count": 0, "paid": 0.0, "received": 0.0, "last": ""})
        c["count"] += 1
        c["paid" if t.amount < 0 else "received"] += abs(t.amount)
        c["last"] = t.date_str
    own = {k.strip().lower() for k in profile.category_overrides}
    for c in stats.values():
        c.update({"paid": round(c["paid"], 2), "received": round(c["received"], 2), "role": profile.role_of(c["name"]), "pillar": profile.classify_pillar(c["name"]), "own_pillar": c["name"].strip().lower() in own, "limit": profile.cut_limits.get(c["name"])})
    return sorted(stats.values(), key=lambda c: -(c["paid"] + c["received"]))


def _accounts(session: LedgerSession) -> list[dict[str, Any]]:
    return [{"name": a.name, "type": a.account_type, "balance": round(a.signed_current_balance, 2)} for a in sorted(session.engine.accounts.values(), key=lambda a: a.name.lower())]


def build_setup_router(session: LedgerSession, registry: SourceRegistry, uploads: UploadStore, meta: Callable[[], dict[str, Any]]) -> APIRouter:
    router = APIRouter()

    def bad(exc: Exception, status: int = 400) -> HTTPException:
        return HTTPException(status_code=status, detail=str(exc))

    def read_staged(payload: MappingPayload) -> tuple[str, str, NormalizedLedger]:
        try:
            name, data = uploads.staged(payload.token)
            table = read_table(data)
            return name, table.fingerprint, normalize(table, payload.mapping, payload.currency_code)
        except ValueError as exc:
            raise bad(exc) from exc

    @router.get("/api/setup")
    def get_setup() -> dict[str, Any]:
        p = session.profile
        return {
            "active": session.source.id, "sources": [s.describe() for s in registry.all()], "fields": describe_fields(), "final_columns": CANONICAL_HEADERS,
            "currencies": [{"code": c, "name": v["name"]} for c, v in CURRENCY_PRESETS.items()], "currency": p.currency_code, "categories": _categories(session),
            "roles": ["auto", *CATEGORY_ROLES], "pillars": PILLARS, "accounts": _accounts(session), "account_types": ACCOUNT_TYPES,
            "can_edit_accounts": isinstance(session.source, EditableAccounts), "people": p.family_members, "pages_off": p.pages_off,
        }

    @router.post("/api/setup/source")
    def choose_source(payload: SourceChoice) -> dict[str, Any]:
        try:
            session.activate(payload.id)
        except ValueError as exc:
            raise bad(exc) from exc
        return {"meta": meta()}

    @router.post("/api/setup/source/remove")
    def remove_source(payload: SourceChoice) -> dict[str, Any]:
        source = registry.get(payload.id)
        if not isinstance(source, Removable):
            raise HTTPException(status_code=400, detail="This data source cannot be removed.")
        if session.source.id == payload.id:
            other = next((s for s in registry.all() if s.id != payload.id and s.available), None)
            if other is None:
                raise HTTPException(status_code=400, detail="This is the only data set. Add another one first.")
            session.activate(other.id)
        source.remove()
        return {"meta": meta()}

    @router.post("/api/uploads")
    async def upload(request: Request, name: str = Query(default="file", max_length=255)) -> dict[str, Any]:
        """The raw file is the body. It is kept for a day, until it is imported."""
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_UPLOAD:
                raise HTTPException(status_code=413, detail="The file is larger than 60 MB.")
        try:
            table = read_table(bytes(data))
            info = inspect_table(table)
        except ValueError as exc:
            raise bad(exc) from exc
        return {"token": uploads.stage(name, bytes(data)), "name": name, **info, "remembered": uploads.remembered_mapping(table.fingerprint)}

    @router.post("/api/uploads/preview")
    def preview(payload: MappingPayload) -> dict[str, Any]:
        _, _, ledger = read_staged(payload)
        return {**ledger.summary(), "columns": CANONICAL_HEADERS, "sample": ledger.rows[:6], "balances": {k: v[1] for k, v in ledger.balances.items()}}

    @router.post("/api/uploads/commit")
    def commit(payload: CommitPayload) -> dict[str, Any]:
        name, fingerprint, ledger = read_staged(payload)
        if payload.source_id:
            source = registry.get(payload.source_id)
            if not isinstance(source, UploadedSource):
                raise HTTPException(status_code=400, detail="Files can only be added to an uploaded data set.")
        else:
            profile = FinanceProfile(profile_name=payload.label.strip() or name, pages_off=list(PERSONAL_PAGES))
            profile.apply_currency_preset(payload.currency_code)
            source = uploads.create(payload.label or name.rsplit(".", 1)[0], profile)
        added = source.add(ledger, name, fingerprint, payload.mapping)
        uploads.discard(payload.token)
        session.activate(source.id)
        return {"import": {**ledger.summary(), **added}, "source": source.id, "meta": meta()}

    @router.post("/api/setup/categories")
    def save_categories(payload: CategoriesPayload) -> dict[str, Any]:
        profile = FinanceProfile.from_dict(session.profile.to_dict())
        for name, choice in payload.changes.items():
            if choice.role not in ("auto", *CATEGORY_ROLES) or choice.pillar not in ("auto", *PILLARS):
                raise HTTPException(status_code=400, detail=f"Unknown choice for {name}.")
            profile.set_role(name, choice.role)
            profile.category_overrides = {k: v for k, v in profile.category_overrides.items() if k.strip().lower() != name.strip().lower()}
            if choice.pillar != "auto":
                profile.category_overrides[name.strip()] = choice.pillar
            profile.cut_limits.pop(name, None)
            if choice.limit is not None:
                profile.cut_limits[name] = choice.limit
        session.save(profile)
        return {"meta": meta()}

    @router.post("/api/setup/accounts")
    def save_accounts(payload: AccountsPayload) -> dict[str, Any]:
        source = session.source
        if not isinstance(source, EditableAccounts):
            raise HTTPException(status_code=400, detail=f"{source.label} brings its own balances.")
        known = {a["name"] for a in _accounts(session)}
        source.set_accounts({k: v for k, v in payload.accounts.items() if k in known})
        session.reload()
        return {"meta": meta()}

    return router
