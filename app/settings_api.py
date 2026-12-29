"""The Settings page: everything the user can configure, in independent sections.

Each section knows how to read its values and how to put a change into a profile. The router adds the rest: it works on a
copy, so a rejected change leaves nothing behind, saves it, and returns the section again. A new section needs one class
and one line in `build_settings_router`. The page saves in place and never reloads.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any, Protocol

from fastapi import APIRouter, HTTPException

from app import analytics
from app.assets import label_of, link_loans
from app.debt_filter import TEXTS, Query, check_rule
from app.family_insights import _compile_member_patterns, classify_family_member
from app.investing import build_investing
from app.loans import add_months
from app.predictive import build_bill_calendar, build_emi_outlook
from app.profile import CURRENCY_PRESETS, EVENT_KINDS, RELATIONS, FinanceProfile, clean_life_event, clean_loan_terms
from app.purpose import CHOICE_VALUES
from app.recurring import build_one_time
from app.rules import describe_rules
from app.session import LedgerSession

SHOWN_MONTHS = 36  # Purchases older than this no longer change any monthly figure.


class Section(Protocol):
    def read(self) -> dict[str, Any]: ...

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        """Put the change into the profile, or raise ValueError with a sentence for the user."""


class Loans:
    """Terms of every loan, and what it paid for."""

    TERMS = {"tenure": "The tenure must be 1 to 480 months.", "first_emi": "The month of the first EMI is not valid.", "rate": "The interest must be between 0 and 60%.", "amount": "The amount must be above zero.", "left": "The balance must be above zero."}

    def __init__(self, session: LedgerSession) -> None:
        self.s = session

    def read(self) -> dict[str, Any]:
        engine = self.s.engine
        links, active = link_loans(engine), build_emi_outlook(engine)["active"]
        running = {x["loan"] for x in active}
        names = sorted({label_of(t, engine.profile)[0] for t in engine.transactions if t.pillar == "Savings" and t.amount < 0} | {a for a in engine.profile.loan_assets.values() if a}, key=str.lower)
        return {"loans": [{**x, "link": links.get(x["loan"])} for x in active], "earlier": [{"loan": k, "link": v} for k, v in links.items() if k not in running], "assets": names}

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        loan, outlook = str(data.get("loan") or ""), build_emi_outlook(self.s.engine)
        if loan not in link_loans(self.s.engine):
            raise ValueError("This loan is not in your records.")
        if "asset" in data:  # None: found by the words again. "": it bought nothing that lasts.
            profile.loan_assets.pop(loan, None)
            if data["asset"] is not None:
                profile.loan_assets[loan] = str(data["asset"]).strip()[:120]
        if "terms" in data:
            row = next((x for x in outlook["active"] if x["loan"] == loan), None)
            if row is None:
                raise ValueError("This loan has no running EMI.")
            profile.loan_terms = {**{k: v for k, v in profile.loan_terms.items() if k != loan}, **self._terms(loan, data["terms"] or {}, row, outlook["as_of"])}

    def _terms(self, loan: str, raw: dict[str, Any], row: dict[str, Any], as_of: str) -> dict[str, Any]:
        terms = clean_loan_terms({loan: raw}).get(loan, {})
        for key, text in self.TERMS.items():
            if raw.get(key) not in (None, "") and key not in terms:
                raise ValueError(text)
        if terms.get("first_emi", "") > row["last"][:7]:
            raise ValueError("The first EMI cannot be later than the last one in your records.")
        if "left" in terms:
            terms.setdefault("left_on", as_of)
        else:
            terms.pop("left_on", None)
        return {loan: terms} if terms else {}


class Debts:
    """Which Loan To and Loan From entries count: a rule for each person, and one query for everybody."""

    def __init__(self, session: LedgerSession) -> None:
        self.s = session

    def read(self) -> dict[str, Any]:
        profile = self.s.profile
        rows: dict[str, list[Any]] = {name: [] for name in profile.debt_rules}  # A name can disappear from the records; its rule must still be removable.
        for t in self.s.engine.transactions:
            if t.kind == "loan":
                rows.setdefault(t.counterparty, []).append(t)
        people = [{
            "person": who, "rule": profile.debt_rules.get(who), "entries": len(ts), "first": ts[0].date_str if ts else None, "last": ts[-1].date_str if ts else None, "left_out": sum(t.left_out for t in ts),
            # Above zero: they owe you.
            "open_left": round(-sum(t.amount for t in ts if t.left_out), 2), "open_now": round(-sum(t.amount for t in ts if t.is_debt), 2),
            "values": {c: sorted({get(t) for t in ts} - {""}, key=str.lower) for c, get in TEXTS.items() if c != "Payee"},
        } for who, ts in sorted(rows.items(), key=lambda x: x[0].lower())]
        return {"people": people, "query": profile.debt_query, **self._doubts(profile.debt_query, rows)}

    @staticmethod
    def _doubts(query: str, rows: dict[str, list[Any]]) -> dict[str, list[str]]:
        """Names in the query that are in no entry, and people whom it names although all their entries count. Both are often mistakes."""
        named = list(dict.fromkeys(Query(query).names)) if query else []
        known = {c: {" ".join(get(t).split()).lower() for ts in rows.values() for t in ts} for c, get in TEXTS.items()}
        idle = {who.lower() for who, ts in rows.items() if ts and not any(t.left_out for t in ts)}
        return {"unknown": [f"{c} \"{v}\"" for c, v in named if v.lower() not in known[c]], "idle": [v for c, v in named if c == "Payee" and v.lower() in idle]}

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        if "query" in data:
            query = str(data["query"] or "").strip()
            profile.debt_query = Query(query).text if query else ""
            return
        who, was = str(data.get("person") or ""), str(data.get("was") or "")
        if data.get("rule") is None:
            profile.debt_rules.pop(who, None)
            return
        if not any(t.kind == "loan" and t.counterparty == who for t in self.s.engine.transactions):
            raise ValueError("Choose a person from the list.")
        if was != who and who in profile.debt_rules:
            raise ValueError(f"{who} already has a row.")
        rule = check_rule(data["rule"])
        if "start" in rule and not "1990-01-01" <= rule["start"] <= analytics._today().isoformat():
            raise ValueError("The date must be between 1990 and today.")
        profile.debt_rules.pop(was, None)
        profile.debt_rules.pop(who, None)
        if rule:
            profile.debt_rules[who] = rule


class Investments:
    """What each investment is worth today, and what was paid but never handed over."""

    def __init__(self, session: LedgerSession) -> None:
        self.s = session

    def read(self) -> dict[str, Any]:
        d = build_investing(self.s.engine)
        keep = ("name", "kind", "put", "back", "financed", "inside", "value_now", "status", "loan")
        waiting = set(self.s.profile.undelivered)
        return {"available": d["available"], "reason": d.get("reason", ""), "holdings": [{**{k: h[k] for k in keep}, "waiting": h["name"] in waiting} for h in d.get("holdings", [])]}

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        name = str(data.get("name") or "")
        if not any(h["name"] == name for h in build_investing(self.s.engine).get("holdings", [])):
            raise ValueError("This investment is not in your records.")
        if "value" in data:
            profile.investment_values.pop(name, None)
            if data["value"] is not None:
                value = FinanceProfile.from_dict({"investment_values": {name: data["value"]}}).investment_values
                if not value:
                    raise ValueError("Enter a value of 0 or more.")
                profile.investment_values.update(value)
        if "waiting" in data:
            profile.undelivered = [x for x in profile.undelivered if x != name] + ([name] if data["waiting"] else [])


class Payments:
    """One-time or regular: every large purchase and every regular bill, with the reason and the user's correction."""

    def __init__(self, session: LedgerSession) -> None:
        self.s = session

    def read(self) -> dict[str, Any]:
        engine, profile = self.s.engine, self.s.profile
        pot, bills = build_one_time(engine), build_bill_calendar(engine)
        since = add_months(engine.transactions[-1].ym, -SHOWN_MONTHS) if engine.transactions else ""
        stopped = [{"id": k, "description": " · ".join(x for x in k.split("|")[1:] if x)} for k, v in profile.payment_marks.items() if v == "no"]
        return {
            "purchases": [p for p in engine.purchases if p["date"][:7] >= since or p["mark"]], "bills": bills.get("commitments", []), "stopped": stopped,
            "usual_year": pot["usual_year"], "years": pot["years"], "own_year": profile.goal.get("one_time_year"), "has_goal": bool(profile.goal),
        }

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        for key, mark in (data.get("marks") or {}).items():
            allowed = ("no",) if key.startswith("bill|") else ("once", "again")
            if mark not in (None, *allowed):
                raise ValueError("Choose one of the listed options.")
            profile.payment_marks.pop(key, None)
            if mark:
                profile.payment_marks[str(key)] = mark


class Rules:
    """Limits, assumptions, and word lists, as declared in app/rules.py."""

    def __init__(self, session: LedgerSession) -> None:
        self.s = session

    def read(self) -> dict[str, Any]:
        return {"rules": describe_rules(self.s.profile)}

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        for key, value in (data.get("rules") or {}).items():
            if not profile.set_rule(key, value):
                raise ValueError(f"The value for \"{key}\" is not valid.")
        for low, high in ((k, k[:-4] + "_high") for k in list(data.get("rules") or {}) + [k[:-5] + "_low" for k in data.get("rules") or {} if k.startswith("cut_") and k.endswith("_high")] if k.startswith("cut_") and k.endswith("_low")):
            if profile.rule(low) > profile.rule(high):
                raise ValueError("The smallest cut cannot be larger than the largest one.")


class You:
    """People, the separation, what matters most, currency, and pages."""

    def __init__(self, session: LedgerSession, pages: Callable[[], frozenset[str]]) -> None:
        self.s, self._pages = session, pages

    def read(self) -> dict[str, Any]:
        p = self.s.profile
        patterns = _compile_member_patterns(p.family_members)
        found = Counter(classify_family_member(t, patterns)[0] for t in self.s.engine.transactions if t.kind != "transfer")
        return {
            "people": [{**m, "payments": found[m["name"]]} for m in p.family_members], "relations": list(RELATIONS), "show_names": p.show_names, "event": {**p.life_event, "person": p.event_person()} if p.life_event.get("person") else p.life_event, "event_kinds": list(EVENT_KINDS), "values": p.life_values, "value_choices": CHOICE_VALUES,
            "currency": p.currency_code, "currencies": [{"code": c, "name": v["name"]} for c, v in CURRENCY_PRESETS.items()], "pages_off": p.pages_off,
        }

    def change(self, profile: FinanceProfile, data: dict[str, Any]) -> None:
        if data.get("people"):
            names = [str(p.get("name") or "").strip() for p in data["people"]]
            if len({n.lower() for n in names if n}) != len([n for n in names if n]):
                raise ValueError("Every person needs a different name.")
            known = {m["name"] for m in profile.family_members}
            profile.family_members = FinanceProfile.from_dict({"family_members": data["people"]}).family_members
            for p in data["people"]:
                old, new = str(p.get("was") or ""), str(p.get("name") or "").strip()
                if new and old in known and old != new:
                    profile.rename_person(old, new)
        if "show_names" in data:
            profile.show_names = bool(data["show_names"])
        if "event" in data:
            event = clean_life_event(data["event"])
            if (data["event"] or {}).get("date") and not event:
                raise ValueError("Enter a valid date.")
            profile.life_event = event
        if "values" in data:
            chosen = [v for v in data["values"] if v]
            if len(set(chosen)) != len(chosen):
                raise ValueError("Choose three different values.")
            profile.life_values = [v for v in chosen if v in CHOICE_VALUES][:3]
        if data.get("currency"):
            profile.apply_currency_preset(str(data["currency"]))
        if "pages_off" in data:
            profile.pages_off = [p for p in dict.fromkeys(data["pages_off"]) if p in self._pages() - {"overview"}]


def build_settings_router(session: LedgerSession, meta: Callable[[], dict[str, Any]], pages: Callable[[], frozenset[str]]) -> APIRouter:
    router = APIRouter()
    sections: dict[str, Section] = {"loans": Loans(session), "debts": Debts(session), "investments": Investments(session), "payments": Payments(session), "rules": Rules(session), "you": You(session, pages)}

    def find(name: str) -> Section:
        if name not in sections:
            raise HTTPException(status_code=404, detail="This section does not exist.")
        return sections[name]

    @router.get("/api/settings/{name}")
    def read_section(name: str) -> dict[str, Any]:
        return find(name).read()

    @router.post("/api/settings/{name}")
    def save_section(name: str, payload: dict[str, Any]) -> dict[str, Any]:
        section, profile = find(name), FinanceProfile.from_dict(session.profile.to_dict())
        try:
            section.change(profile, payload)
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc) if isinstance(exc, ValueError) else "This change is not valid.") from exc
        session.save(profile)
        return {"meta": meta(), "section": section.read()}

    return router
