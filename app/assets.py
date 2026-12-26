"""Loans and what they paid for: which entries belong to one loan, what it bought, and which part of the price the bank paid.

A loan can be up to three things in a ledger: money received, EMIs, and the purchase. They are found by the words they share,
without words such as "loan" or "house" that say nothing (`loan_filler` in app/rules.py). The user can set each link in
Settings (`loan_assets` in the profile). An investment is worth its price; EMIs belong to the loan and never to the investment.

A purchase made with the bank's money is not spending of that day: the EMIs are what it costs. `Transaction.financed` holds
that part, so that no month, average, or forecast counts the same thing twice.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from app.profile import FinanceProfile, matches_any
from app.rules import KIND_WORDS

if TYPE_CHECKING:
    from app.analytics import BudgetEngine, Transaction

Flow = tuple[date, float]
EARLY = timedelta(days=7)  # A purchase may be entered a few days before the loan that paid for it.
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


def loan_names(txns: list[Transaction], profile: FinanceProfile) -> dict[str, str]:
    """{description: loan}. Money received under another name than the EMIs belongs to the loan whose EMIs begin after it."""
    first_emi: dict[str, date] = {}
    received: dict[str, date] = {}
    for t in txns:
        if profile.is_financing(t.category):
            (first_emi if t.amount < 0 else received).setdefault(t.description, t.date.date())
    names = {d: d for d in [*first_emi, *received]}
    for name, day in received.items():
        if name in first_emi:
            continue
        near = []
        for loan, start in first_emi.items():
            words = max(shared_words(name, loan, profile), shared_words(loan, name, profile))
            if loan not in received and -31 <= (start - day).days <= 400 and (words or profile.loan_assets.get(loan) == name):
                near.append((-words, abs((start - day).days), loan))
        if near:
            names[name] = min(near)[2]
    return names


def match_loans(txns: list[Transaction], profile: FinanceProfile) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """(loan of every description, {loan: {"asset": name or None, "source": "you" | "words" | "none"}}). Also sets `financed`."""
    names = loan_names(txns, profile)
    put: Counter[str] = Counter()
    if names:
        for t in txns:
            if is_investment(t) and t.amount < 0:
                put[label_of(t, profile)[0]] -= t.amount
    links: dict[str, dict[str, Any]] = {}
    for loan in dict.fromkeys(names.values()):
        if loan in profile.loan_assets:
            links[loan] = {"asset": profile.loan_assets[loan] or None, "source": "you"}
            continue
        near = [(n, amount, name) for name, amount in put.items() if (n := shared_words(loan, name, profile))]
        links[loan] = {"asset": max(near)[2], "source": "words"} if near else {"asset": None, "source": "none"}
    _mark_financed(txns, profile, names, links)
    return names, links


def _mark_financed(txns: list[Transaction], profile: FinanceProfile, names: dict[str, str], links: dict[str, dict[str, Any]]) -> None:
    """Use the money of every loan for the payments to its investment, from the day it arrived."""
    for t in txns:
        t.financed = 0.0
    bought: dict[str, list[Transaction]] = defaultdict(list)
    assets = {x["asset"] for x in links.values() if x["asset"]}
    for t in txns:
        if t.amount < 0 and is_investment(t) and (name := label_of(t, profile)[0]) in assets:
            bought[name].append(t)
    window = timedelta(days=profile.rule("loan_use_days"))
    for loan in (t for t in txns if t.amount > 0 and profile.is_financing(t.category)):
        # The payment of the same size is the one the bank made; what is left of the loan goes to the others by date.
        for t in sorted(bought.get(links[names[loan.description]]["asset"] or "", []), key=lambda t: (abs(-t.amount - loan.amount) > 0.01 * loan.amount, t.date)):
            if loan.date - EARLY <= t.date <= loan.date + window and (part := round(min(loan.amount - loan.financed, t.spend), 2)) > 0:
                t.financed = round(t.financed + part, 2)
                loan.financed = round(loan.financed + part, 2)


def link_loans(engine: BudgetEngine) -> dict[str, dict[str, Any]]:
    return engine.loan_links
