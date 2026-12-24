"""Suggest which column of a file belongs to which final column."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from app.ingest.fields import FIELDS, HINTS

_NOT_AMOUNT = re.compile(r"\b(date|dt|balance|debit|credit|withdrawals?|deposits?|dr|cr|type|no|id|ref)\b")
_NOT_ONE_SIDED = re.compile(r"\b(date|dt|balance|card|type|no|id|ref|limit)\b")
OUT_WORDS = frozenset({"dr", "d", "debit", "withdrawal", "out", "outflow", "expense", "paid", "sent", "payment", "purchase"})
IN_WORDS = frozenset({"cr", "c", "credit", "deposit", "in", "inflow", "income", "received", "refund"})


def norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()


def direction_of(raw: str) -> int:
    """-1 for money out, 1 for money in, 0 when the text says neither."""
    word = norm_header(raw or "").split(" ")[0]
    return -1 if word in OUT_WORDS else 1 if word in IN_WORDS else 0


def _header_allowed(field: str, norm: str) -> bool:
    if field == "amount":
        return not _NOT_AMOUNT.search(norm)
    if field in ("debit", "credit"):
        # "Dr / Cr" is a direction flag, not an amount column.
        both = re.search(r"\b(dr|debit)\b", norm) and re.search(r"\b(cr|credit)\b", norm)
        return not both and not _NOT_ONE_SIDED.search(norm)
    return True


def _match_header(headers: Sequence[str], field: str, used: set[str]) -> str:
    """Exact header match first, then whole-word phrase match; never a bare substring."""
    options = [(h, norm_header(h)) for h in headers if h not in used]
    options = [(h, n) for h, n in options if _header_allowed(field, n)]
    for hint in HINTS[field]:
        for h, n in options:
            if n == hint:
                return h
    for hint in HINTS[field]:
        for h, n in options:
            if re.search(rf"\b{re.escape(hint)}\b", n):
                return h
    return ""


def _direction_column(headers: Sequence[str], records: Sequence[dict[str, str]]) -> str:
    """A direction column is recognised by its content, because "Type" can also be a category."""
    for h in headers:
        values = [r[h] for r in records[:400] if r[h].strip()]
        known = [direction_of(v) for v in values]
        if len(values) >= 1 and all(known) and len(set(v.strip().lower() for v in values)) <= 4 and any(re.search(rf"\b{re.escape(x)}\b", norm_header(h)) for x in HINTS["direction"]):
            return h
    return ""


def suggest_mapping(headers: Sequence[str], records: Sequence[dict[str, str]]) -> tuple[dict[str, str], str]:
    """Return ({final column: file column or ""}, amount layout)."""
    flag = _direction_column(headers, records)
    used = {flag} if flag else set()
    out: dict[str, str] = {}
    for field in FIELDS:
        out[field.name] = flag if field.name == "direction" else _match_header(headers, field.name, used)
        if out[field.name]:
            used.add(out[field.name])
    both, one = bool(out["debit"] and out["credit"]), bool(out["debit"] or out["credit"])
    if both or (one and not out["amount"]):
        return out, "split"
    return out, "flag" if flag and out["amount"] else "single"


def header_score(cells: Iterable[str]) -> int:
    """How many final columns this row could name. Bank files often have an address block above the real header."""
    names = [c.strip() for c in cells if c and c.strip()]
    if len(names) < 2 or len({n.lower() for n in names}) < len(names) // 2:
        return 0
    norm = {norm_header(n) for n in names}
    hits = {f.name for f in FIELDS if norm & set(f.hints) or _match_header(names, f.name, set())}
    return len(hits) if "date" in hits and hits & {"amount", "debit", "credit"} else 0
