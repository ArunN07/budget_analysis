"""Where a loan stands: EMIs paid and left, balance, and end, from what the user entered and what the ledger shows.

The terms (tenure, first EMI, rate, amount, balance) are private settings in the profile. Whatever is missing is worked out
from the rest; what cannot be known stays unknown. A balance is entered with its month, so it goes down with every EMI after it.
"""

from __future__ import annotations

import math
from typing import Any

ASSUMED_LOAN_RATE = 12.0
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def add_months(ym: str, n: int) -> str:
    y, m = divmod(int(ym[:4]) * 12 + int(ym[5:]) - 1 + n, 12)
    return f"{y:04d}-{m + 1:02d}"


def months_between(a: str, b: str) -> int:
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:]) - int(a[5:])


def month_label(ym: str) -> str:
    return f"{MONTH_NAMES[int(ym[5:])]} {ym[:4]}"


def balance_for(emi: float, rate: float, months: int) -> float:
    """What is owed when this many EMIs are still to come."""
    r = rate / 1200
    return emi * months if r == 0 else emi * (1 - (1 + r) ** -months) / r


def months_for(balance: float, emi: float, rate: float) -> int | None:
    """EMIs until the balance is zero; None when the EMI does not even cover the interest."""
    r = rate / 1200
    if r == 0:
        return math.ceil(balance / emi - 1e-6)
    if balance * r >= emi:
        return None
    return max(0, math.ceil(-math.log(1 - balance * r / emi) / math.log(1 + r) - 0.02))


def rate_for(balance: float, emi: float, months: int) -> float | None:
    """The yearly rate that fits a balance, an EMI, and a number of EMIs."""
    if months <= 0 or emi * months <= balance:
        return None
    low, high = 0.0, 60.0
    if balance_for(emi, high, months) > balance:
        return None
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if balance_for(emi, mid, months) > balance else (low, mid)
    return round(high, 2)


def loan_status(emi: float, paid: list[str], terms: dict[str, Any], guess: tuple[str, str] | None = None, borrowed: float | None = None, usual_rate: float = ASSUMED_LOAN_RATE) -> dict[str, Any]:
    """paid: months with an EMI in the ledger, sorted. guess: earliest and latest end estimated from the ledger, used without a tenure.
    borrowed: the amount received according to the ledger; with a tenure it reveals the rate."""
    last, tenure, amount = paid[-1], terms.get("tenure"), terms.get("amount")
    first = terms.get("first_emi") or paid[0]
    rate, rate_source = terms.get("rate"), "you"
    end = add_months(first, int(tenure) - 1) if tenure else None
    to_go = max(0, months_between(last, end)) if end else None
    basis = []

    given = terms.get("left")
    if rate is None:
        fitted = rate_for(given, emi, months_between(terms.get("left_on") or last, end)) if given and end else rate_for(amount or borrowed, emi, int(tenure)) if (amount or borrowed) and tenure else None
        rate, rate_source = (fitted, "worked out") if fitted is not None else (usual_rate, "assumed")

    def after(balance: float, n: int) -> float:
        for _ in range(n):
            balance = max(0.0, balance * (1 + rate / 1200) - emi)
        return balance

    left, source = None, "unknown"
    if given:
        left, source = after(given, sum(m > (terms.get("left_on") or last) for m in paid)), "you"
        basis.append(f"From the balance you entered for {month_label(terms.get('left_on') or last)}.")
    elif to_go is not None:
        left, source = balance_for(emi, rate, to_go), "you"
        basis.append("From the tenure you entered.")
    elif amount and terms.get("rate") is not None:
        left, source = after(amount, max(0, months_between(first, last) + 1)), "you"
        basis.append("From the amount and the rate you entered.")
    elif guess:
        left, source = balance_for(emi, rate, max(1, round((months_between(last, guess[0]) + months_between(last, guess[1])) / 2))), "estimate"

    warning = None
    if source == "you" and left:
        n = months_for(left, emi, rate)
        if n is None:
            warning = "At this rate the EMI does not cover the interest. Check the balance and the rate."
        elif end is None:
            to_go, end = n, add_months(last, n)
        elif given and abs(n - (to_go or 0)) > 2:
            warning = f"With this balance and rate the loan ends around {month_label(add_months(last, n))}, not {month_label(end)}. Check the figures with your lender."
    if tenure and end and end < last:
        warning = "The tenure is over, but EMIs still run. Check the first EMI and the tenure."
    earliest, latest = (end, end) if end else guess or (None, None)
    known = set(paid)
    gaps = [m for i in range(1, months_between(paid[0], last)) if (m := add_months(paid[0], i)) not in known]
    done = months_between(first, last) + 1
    return {
        "first_emi": first, "tenure": int(tenure) if tenure else done + to_go if to_go is not None else None, "made": done if to_go is not None or tenure else len(paid), "recorded": len(paid), "to_go": to_go,
        "left": None if left is None else round(left, 2), "rate": rate, "rate_source": rate_source, "source": source, "earliest_end": earliest, "latest_end": latest, "gaps": gaps,
        "interest_to_come": round(max(0.0, emi * to_go - left), 2) if left is not None and to_go is not None else None, "warning": warning, "basis": " ".join(basis), "terms": terms,
    }


def split_emis(emi: float, emis: int, paid: float, left: float, rate: float) -> dict[str, Any]:
    """How much of the recorded EMIs paid off the loan and how much was interest, worked back from the balance of today.

    emis: EMIs in the ledger. Fees and part payments are in `paid` too and count as interest and fees."""
    r, balance = rate / 1200, left
    for _ in range(emis):
        balance = max(balance, (balance + emi) / (1 + r))
    repaid = min(paid, balance - left)
    return {"repaid": round(repaid, 2), "interest_paid": round(paid - repaid, 2), "next_repaid": round(min(left, max(0.0, emi - left * r)), 2)}
