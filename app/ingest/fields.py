"""The final columns: every source, whatever it looks like, ends up in this one shape."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

CANONICAL_HEADERS = ["Date", "Account Name", "Category", "Description", "Amount", "Check", "Payee", "Note"]


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    label: str
    help: str
    hints: tuple[str, ...]  # Usual header names, best first.
    required: bool = False
    modes: tuple[str, ...] = ("single", "split", "flag")  # Amount layouts in which this field is asked for.


# Fields are assigned in this order and each column is used once, so specific columns (debit/credit) are claimed
# before the generic amount and description hints can take them.
FIELDS: tuple[Field, ...] = (
    Field("date", "Date", "When the payment happened.", (
        "date", "txn date", "transaction date", "tran date", "posted date", "posting date", "booking date", "value date", "value dt", "txn dt", "completed date", "started date"), required=True),
    Field("debit", "Money out", "The column that holds payments.", (
        "debit", "debit amount", "withdrawal", "withdrawals", "withdrawal amt", "withdrawal amount", "outflow", "paid out", "money out", "spent", "dr"), modes=("split",)),
    Field("credit", "Money in", "The column that holds receipts.", (
        "credit", "credit amount", "deposit", "deposits", "deposit amt", "deposit amount", "inflow", "paid in", "money in", "received", "cr"), modes=("split",)),
    Field("amount", "Amount", "Money in is positive and money out is negative, unless another column tells the direction.", (
        "amount", "transaction amount", "net amount", "amt", "value"), required=True, modes=("single", "flag")),
    Field("direction", "Direction (Dr / Cr)", "A column that says whether money left or arrived.", (
        "dr cr", "cr dr", "debit credit", "credit debit", "transaction type", "txn type", "direction", "type"), required=True, modes=("flag",)),
    Field("balance", "Balance after the payment", "Optional. Gives the true balance of the account today.", (
        "closing balance", "running balance", "available balance", "balance amt", "balance")),
    Field("account", "Account", "Bank account, card, or wallet. Without it, all rows go to one account.", ("account name", "account", "wallet", "bank", "card")),
    Field("category", "Category", "What the payment was for. Almost every chart uses it.", ("category", "cat", "group", "tag", "label", "type")),
    Field("description", "Description", "Second level of every drilldown.", ("description", "narration", "particulars", "details", "memo", "title")),
    Field("payee", "Payee", "Who was paid. Used for people, bills, and habits.", ("payee", "merchant", "counterparty", "vendor", "beneficiary")),
    Field("note", "Note", "Anything else you wrote down.", ("note", "notes", "remarks", "comment", "comments")),
    Field("check", "Reference", "Cheque or reference number.", ("chq ref no", "cheque no", "check", "ref no", "reference", "transaction id")),
)
HINTS: dict[str, tuple[str, ...]] = {f.name: f.hints for f in FIELDS}


def describe_fields() -> list[dict[str, Any]]:
    return [{k: v for k, v in asdict(f).items() if k != "hints"} for f in FIELDS]
