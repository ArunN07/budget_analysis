"""Which loan paid for which investment, and how every EMI builds it.

A loan and what it bought are two rows in a ledger that know nothing of each other. They are linked by the words they
share, without words such as "loan" or "house" that say nothing (`loan_filler` in app/rules.py). The user can set or remove
each link in Settings (`loan_assets` in the profile), also for something that has no payment of its own, like a flat that
the bank paid for. An EMI has two parts: interest is gone, the rest pays off the loan and so belongs to the owner.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.analytics import BudgetEngine, Transaction
from app.loans import balance_for
from app.predictive import build_emi_outlook
from app.profile import FinanceProfile, matches_any
from app.rules import KIND_WORDS

Flow = tuple[date, float]
KIND_COLORS = {"Gold": "#eab308", "Land": "#b45309", "Chit funds": "#f59e0b", "Market funds": "#38bdf8", "Rent deposit": "#94a3b8", "Bank deposits": "#10b981", "Life insurance": "#a78bfa", "Family business": "#f472b6"}


def kind_of(text: str, profile: FinanceProfile) -> str:
    return next((k for k in KIND_WORDS if matches_any(text, profile.rule(f"kind_{k}".replace(" ", "_").lower()))), "Other")


def label_of(t: Transaction, profile: FinanceProfile) -> tuple[str, str]:
    """(investment name, kind). Descriptions that only name a month say nothing, so the category is used."""
    generic = not t.description or re.fullmatch(r"[A-Za-z]+ ?- ?\d{4}", t.description.strip())
    own = t.category.strip().lower() in ("investment", "investments")
    kind = kind_of(t.category if generic else f"{t.description} {'' if own else t.category}", profile)
    if kind == "Chit funds":
        return "Chit funds", kind
    return (t.category if generic or not own else t.description), kind


def is_investment(t: Transaction) -> bool:
    return t.pillar == "Savings" and t.kind in ("expense", "capital", "refund")


def shared_words(loan: str, name: str, profile: FinanceProfile) -> int:
    """How many telling words two names share. "Father's" and "Father" are the same word.

    A loan that is only called "Home Loan" has no telling word; then the plain ones have to do.
    """
    def words(text: str) -> set[str]:
        return set(re.findall(r"[^\W\d_]{3,}", re.sub(r"['’]s\b", "", text.lower())))

    mine, other, filler = words(loan), words(name), {w.lower() for w in profile.rule("loan_filler")}
    return len((mine - filler or mine - {"loan", "loans", "emi", "bank", "the"}) & other)


def link_loans(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    """{loan: {"asset": name or None, "source": "you" | "words" | "none"}} for every loan in the ledger."""
    return engine.memo("loan_links", lambda: _link(engine))


def _link(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    profile = engine.profile
    put: Counter[str] = Counter()
    for t in engine.transactions:
        if is_investment(t) and t.amount < 0:
            put[label_of(t, profile)[0]] -= t.amount
    out: dict[str, dict[str, Any]] = {}
    for loan in dict.fromkeys(t.description for t in engine.transactions if profile.is_financing(t.category)):
        if loan in profile.loan_assets:
            out[loan] = {"asset": profile.loan_assets[loan] or None, "source": "you"}
            continue
        near = [(n, amount, name) for name, amount in put.items() if (n := shared_words(loan, name, profile))]
        out[loan] = {"asset": max(near)[2], "source": "words"} if near else {"asset": None, "source": "none"}
    return out


def build_asset_loans(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    """{investment: what its loans did for it}."""
    return engine.memo("asset_loans", lambda: _asset_loans(engine))


def _asset_loans(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    links = {k: v["asset"] for k, v in link_loans(engine).items() if v["asset"]}
    active = {x["loan"]: x for x in build_emi_outlook(engine)["active"]}
    rows: dict[str, list[Transaction]] = defaultdict(list)
    for t in engine.transactions:
        if t.description in links and engine.profile.is_financing(t.category):
            rows[t.description].append(t)
    out: dict[str, dict[str, Any]] = {}
    for loan, txns in rows.items():
        x = _one_loan(txns, active.get(loan))
        a = out.setdefault(links[loan], {"loans": [], "paid": 0.0, "principal": 0.0, "interest": 0.0, "left": 0.0, "known": True, "direct": 0.0, "received": 0.0, "emi": 0.0, "builds": 0.0, "count": 0, "by_year": Counter(), "flows": []})
        a["loans"].append(loan)
        a["known"] = a["known"] and x["known"]
        for k in ("paid", "principal", "interest", "left", "direct", "received", "emi", "builds", "count"):
            a[k] = round(a[k] + x[k], 2)
        a["by_year"].update(x["by_year"])
        a["flows"] += [(t.date.date(), t.amount) for t in txns]
    return out


def _one_loan(txns: list[Transaction], status: dict[str, Any] | None) -> dict[str, Any]:
    pays = [t for t in txns if t.amount < 0]
    paid, received = -sum(t.amount for t in pays), sum(t.amount for t in txns if t.amount > 0)
    out = {"paid": paid, "received": received, "count": len(pays), "emi": 0.0, "left": 0.0, "known": True, "direct": 0.0, "builds": 0.0}
    if status is None:  # Paid off. What was not borrowed was interest.
        principal, rate = min(paid, received) if received else paid, 0.0
    else:
        rate, terms = status["rate"], status["terms"]
        whole = balance_for(status["emi"], rate, terms["tenure"]) if terms.get("tenure") else terms.get("amount") or received
        out.update(emi=status["emi"], count=status["recorded"])  # Fees and part payments are not EMIs.
        if status["left"] is None or not whole:  # Without the balance nobody can tell interest from repayment.
            return {**out, "known": False, "principal": 0.0, "interest": 0.0, "by_year": Counter()}
        out["left"] = status["left"]
        principal = max(0.0, min(paid, whole - status["left"]))
        out["builds"] = max(0.0, status["emi"] - status["left"] * rate / 1200)
        out["direct"] = whole if received < 0.1 * whole else 0.0  # The bank paid the seller, so the ledger never saw this money.
    # Later EMIs repay more than early ones. Each part is scaled so that the years add up to the total.
    weights = [(-t.amount) * (1 + rate / 1200) ** i for i, t in enumerate(pays)]
    by_year: Counter[int] = Counter()
    for t, w in zip(pays, weights):
        by_year[t.year] += principal * w / (sum(weights) or 1.0)
    return {**out, "principal": principal, "interest": max(0.0, paid - principal), "by_year": by_year}
