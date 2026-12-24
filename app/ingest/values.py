"""Read dates and amounts the way banks write them. Unreadable text is reported, never guessed."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime

YMD_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")
DMY_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y")
MDY_FORMATS = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y", "%m-%d-%y", "%m.%d.%y")
NAMED_MONTH_FORMATS = (
    "%d-%b-%Y", "%d %b %Y", "%d/%b/%Y", "%d-%b-%y", "%d %b %y", "%d/%b/%y",
    "%d-%B-%Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
)


def _clean_date(raw: str) -> str:
    s = re.sub(r"\s+", " ", (raw or "").strip())
    s = re.sub(r"^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^(\d{4}-\d{2}-\d{2})T.*$", r"\1", s)
    s = re.sub(r",?\s+\d{1,2}:\d{2}.*$", "", s)
    return re.sub(r"\bsept\b", "Sep", s, flags=re.IGNORECASE)


def detect_date_order(values: Iterable[str]) -> tuple[str | None, bool]:
    """Return ("DMY" | "MDY" | None, has_ambiguous_numeric_dates) by looking at the whole column."""
    dmy = mdy = ambiguous = False
    for raw in values:
        m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-]\d{2,4}$", _clean_date(raw))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            dmy = True
        elif b > 12 >= a:
            mdy = True
        elif a != b:
            ambiguous = True
    if dmy and mdy:
        raise ValueError("The date column mixes DD/MM and MM/DD values. Choose a Date Format or fix the file.")
    return ("DMY" if dmy else "MDY" if mdy else None), ambiguous


def parse_flexible_date(raw: str, preferred_fmt: str = "DMY") -> datetime | None:
    """Parse one date. Numeric day/month order follows preferred_fmt strictly; it is never guessed per row."""
    s = _clean_date(raw)
    if not s:
        return None
    numeric = MDY_FORMATS if preferred_fmt == "MDY" else DMY_FORMATS
    for fmt in (*YMD_FORMATS, *numeric, *NAMED_MONTH_FORMATS):
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        if 1990 <= dt.year <= 2100:
            return dt
    return None


def detect_decimal_comma(values: Iterable[str]) -> bool:
    """True when a column clearly uses European numbers (1.250,50 or 85,5 / 85,00)."""
    comma = point = 0
    for raw in values:
        s = re.sub(r"[^0-9.,]", "", raw or "").strip(".,")
        if re.search(r"\.\d{3},\d{1,2}$", s) or re.fullmatch(r"\d+,\d{1,2}", s):
            comma += 1
        elif re.search(r",\d{2,3}\.\d{1,2}$", s) or re.fullmatch(r"\d+\.\d{1,2}", s):
            point += 1
    return comma > point


def parse_flexible_amount(raw: str, decimal_comma: bool = False) -> float | None:
    """Parse an amount. Blank cells are 0.0; text that is not a single number returns None."""
    s = (raw or "").strip()
    if not s or s.lower() in {"-", "--", "n/a", "na", "null", "nil"}:
        return 0.0
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u00a0", " ")
    negative = s.startswith("(") and s.endswith(")")
    suffix = re.search(r"\b(dr|cr)\b\.?\s*\)?$", s, flags=re.IGNORECASE)
    if suffix:
        negative = negative or suffix.group(1).lower() == "dr"
        s = s[: suffix.start()].strip()
    s = re.sub(r"[A-Za-z]+\.", "", s)  # "Rs.500": the dot belongs to the currency label
    numbers = re.findall(r"\d[\d.,' ]*|\.\d+", s)
    if len(numbers) != 1:
        return None
    before, after = s.split(numbers[0], 1)
    if re.search(r"[A-Za-z]{4,}", before + after):
        return None
    if "-" in before or after.strip().startswith("-"):
        negative = True
    digits = re.sub(r"[' ]", "", numbers[0]).rstrip(".,")
    if decimal_comma:
        digits = digits.replace(".", "").replace(",", ".")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "").replace(",", "")
    else:
        digits = digits.replace(",", "")
    try:
        value = float(digits)
    except ValueError:
        return None
    return -value if negative else value
