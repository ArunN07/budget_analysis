"""Which Loan To and Loan From entries count as debts: a rule for each person, and one query for everybody.

An entry counts when both agree. The rule of a person is a start day, conditions that must all be true, or "never".
The query is written as in Splunk: (Payee="Asha" AND Note!="Plot*") OR Date>="2020-01-01". Nothing in it is executed as code.
"""

from __future__ import annotations

import calendar
import html
import math
import re
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.analytics import Transaction

Test = Callable[["Transaction"], bool]

TEXTS: dict[str, Callable[[Transaction], str]] = {
    "Payee": lambda t: t.counterparty, "Note": lambda t: t.note, "Description": lambda t: t.description, "Category": lambda t: t.category, "Account": lambda t: t.account,
}
NUMBERS: dict[str, Callable[[Transaction], float]] = {"Amount": lambda t: abs(t.amount), "Date": lambda t: calendar.timegm(t.date.timetuple())}
ALIASES = {**{c.lower(): c for c in (*TEXTS, *NUMBERS)}, "person": "Payee", "notes": "Note", "_time": "Date", "time": "Date"}
HOWS = {"text": {"is": "=", "is_not": "!=", "has": "~", "has_not": "!~"}, "number": {"min": ">=", "max": "<="}}
COMPARE: dict[str, Callable[[float, float], bool]] = {"=": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b, "<": lambda a, b: a < b, ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}
MAX_QUERY, MAX_DEPTH, MAX_CONDITIONS = 10_000, 40, 20

_TOKEN = re.compile(r'\s*(?:"((?:[^"\\]|\\.)*)"|(==|!=|>=|<=|=|>|<)|([(),])|([^\s()",=!<>]+))')


def _plain(text: str) -> str:
    return " ".join(text.split()).lower()


def _number(column: str, value: str) -> float:
    """An amount, or a day as seconds: written as 2020-06-01 or, as in Splunk, already in seconds."""
    try:
        if column == "Date" and not re.fullmatch(r"\d{8,11}(\.\d+)?", value):
            return calendar.timegm(date.fromisoformat(value).timetuple())
        number = float(value)
    except ValueError:
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f'"{value}" is not a valid {"date. Write it as 2020-06-01" if column == "Date" else "amount"}.')
    return number


def condition(column: str, op: str, value: str) -> Test:
    """One comparison. Text ignores upper and lower case, and * stands for anything."""
    if column in NUMBERS:
        read, limit, compare = NUMBERS[column], _number(column, value.strip()), COMPARE[op]
        return lambda t: compare(read(t), limit)
    if op not in ("=", "!=", "~", "!~"):
        raise ValueError(f'{column} is a text. Use = or != with it, not "{op}".')
    get, wanted, same = TEXTS[column], _plain(value), op in ("=", "~")
    if op in ("~", "!~"):
        return lambda t: (wanted in _plain(get(t))) == same
    if "*" in wanted:
        pattern = re.compile(".*".join(re.escape(p) for p in re.split(r"\*+", wanted)), re.S)
        return lambda t: bool(pattern.fullmatch(_plain(get(t)))) == same
    return lambda t: (_plain(get(t)) == wanted) == same


class Query:
    """A parsed query. NOT is stronger than AND, and AND is stronger than OR."""

    def __init__(self, text: str) -> None:
        self.text = text = html.unescape(text).translate(str.maketrans("“”„", '"""')).strip()  # Copied from a page or a document.
        if len(text) > MAX_QUERY:
            raise ValueError("The query is too long.")
        self.names: list[tuple[str, str]] = []  # Every exact text that it asks for, to find spelling mistakes.
        self._tokens, self._at, self._depth = self._split(text), 0, 0
        self.test = self._any()
        if self._at < len(self._tokens):
            raise ValueError(f"{self._here()} is not expected there. Is AND or OR missing before it?")

    @staticmethod
    def _split(text: str) -> list[tuple[str, str]]:
        out, at = [], 0
        while at < len(text):
            m = _TOKEN.match(text, at)
            if not m:
                raise ValueError("A quotation mark is not closed." if text[at:].lstrip().startswith('"') else f'"{text[at:].strip()[:12]}" cannot be read.')
            kind = ("text", "op", "sign", "word")[m.lastindex - 1]
            value = m.group(m.lastindex)
            out.append((kind, re.sub(r"\\(.)", r"\1", value) if kind == "text" else "=" if value == "==" else value))
            at = m.end()
        return out

    def _here(self) -> str:
        return f'"{self._tokens[self._at][1][:40]}"' if self._at < len(self._tokens) else "The end of the query"

    def _take(self, kind: str, *values: str) -> str | None:
        if self._at < len(self._tokens):
            k, v = self._tokens[self._at]
            if k == kind and (not values or v.upper() in values):
                self._at += 1
                return v
        return None

    def _any(self) -> Test:
        parts = [self._all()]
        while self._take("word", "OR"):
            parts.append(self._all())
        return parts[0] if len(parts) == 1 else lambda t: any(p(t) for p in parts)

    def _all(self) -> Test:
        parts = [self._one()]
        while self._take("word", "AND"):
            parts.append(self._one())
        return parts[0] if len(parts) == 1 else lambda t: all(p(t) for p in parts)

    def _one(self) -> Test:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise ValueError("The query has too many brackets inside each other.")
        try:
            if self._take("word", "NOT"):
                inner = self._one()
                return lambda t: not inner(t)
            if self._take("sign", "("):
                inner = self._any()
                if not self._take("sign", ")"):
                    raise ValueError(f"A closing bracket is missing before {self._here()}." if self._at < len(self._tokens) else "A closing bracket is missing at the end.")
                return inner
            return self._comparison()
        finally:
            self._depth -= 1

    def _comparison(self) -> Test:
        where, name = self._here(), self._take("word")
        column = ALIASES.get((name or "").lower())
        if not column:
            raise ValueError(f"{where} is not a column. Use {', '.join(TEXTS)}, Amount, or Date.")
        if self._take("word", "IN"):
            if not self._take("sign", "("):
                raise ValueError(f'Write the list after IN in brackets: {column} IN ("one", "two").')
            tests = [self._value(column, "=")]
            while self._take("sign", ","):
                tests.append(self._value(column, "="))
            if not self._take("sign", ")"):
                raise ValueError("The list after IN needs commas and a closing bracket.")
            return lambda t: any(x(t) for x in tests)
        op = self._take("op")
        if not op:
            raise ValueError(f"After {column}, a comparison such as = or != is missing.")
        return self._value(column, op)

    def _value(self, column: str, op: str) -> Test:
        where, value = self._here(), self._take("text")
        if value is None:
            value = self._take("word")
        if value is None:
            raise ValueError(f"A value for {column} is missing. {where} was found instead.")
        if column in TEXTS and value.strip() and "*" not in value:
            self.names.append((column, " ".join(value.split())))
        return condition(column, op, value)


def clean_debt_rules(raw: Any) -> dict[str, dict[str, Any]]:
    """{person: {"start": day, "never": True, "only": [{"column", "how", "value"}]}}, without anything that is not valid."""
    out: dict[str, dict[str, Any]] = {}
    for person, rule in (raw.items() if isinstance(raw, dict) else ()):
        try:
            kept = check_rule(rule)
        except ValueError:
            continue
        if kept:
            out[str(person)] = kept
    return out


def check_rule(raw: Any) -> dict[str, Any]:
    """The rule in its stored form, empty when it leaves nothing out. Raises ValueError with a sentence for the user."""
    if not isinstance(raw, dict) or not isinstance(raw.get("only") or [], list):
        raise ValueError("This rule is not valid.")
    if raw.get("never") is True:
        return {"never": True}
    out: dict[str, Any] = {}
    if raw.get("start"):
        try:
            out["start"] = date.fromisoformat(str(raw["start"])).isoformat()
        except ValueError:
            raise ValueError("Enter a valid date.") from None
    only = [_check_condition(c) for c in raw.get("only") or []]
    if len(only) > MAX_CONDITIONS:
        raise ValueError(f"Use at most {MAX_CONDITIONS} conditions for one person.")
    return {**out, "only": only} if only else out


def _check_condition(raw: Any) -> dict[str, str]:
    c = {k: str(raw.get(k) or "").strip()[:200] for k in ("column", "how", "value")} if isinstance(raw, dict) else {"column": "", "how": "", "value": ""}
    ops = HOWS["text" if c["column"] in TEXTS else "number"]
    if c["column"] not in (*TEXTS, *NUMBERS) or c["how"] not in ops:
        raise ValueError("Choose a column and a comparison.")
    if not c["value"]:
        raise ValueError(f"Enter a value for {c['column']}.")
    condition(c["column"], ops[c["how"]], c["value"])
    return c


def clean_query(raw: Any) -> str:
    try:
        return Query(raw).text if isinstance(raw, str) and raw.strip() else ""
    except ValueError:
        return ""


def rule_test(rule: dict[str, Any]) -> Test:
    if rule.get("never"):
        return lambda t: False
    tests = [condition(c["column"], HOWS["text" if c["column"] in TEXTS else "number"][c["how"]], c["value"]) for c in rule.get("only", [])]
    start = rule.get("start", "")
    return lambda t: t.date_str >= start and all(x(t) for x in tests)


def debt_test(rules: dict[str, dict[str, Any]], query: str) -> Test:
    """Whether a personal loan counts."""
    people, everybody = {who: rule_test(r) for who, r in rules.items()}, Query(query).test if query else None
    return lambda t: (t.counterparty not in people or people[t.counterparty](t)) and (everybody is None or everybody(t))
