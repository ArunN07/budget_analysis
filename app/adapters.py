"""Pluggable Generic CSV Adapter — auto-detects and normalizes any bank/finance CSV."""

from __future__ import annotations

import csv
import io
import os
import re
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

CANONICAL_HEADERS = ["Date", "Account Name", "Category", "Description", "Amount", "Check", "Payee", "Note"]
YMD_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")
DMY_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y")
MDY_FORMATS = ("%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y", "%m-%d-%y", "%m.%d.%y")
NAMED_MONTH_FORMATS = (
    "%d-%b-%Y", "%d %b %Y", "%d/%b/%Y", "%d-%b-%y", "%d %b %y", "%d/%b/%y",
    "%d-%B-%Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
)

# Fields are assigned in this order and each column is used once, so specific columns
# (debit/credit) are claimed before the generic amount/description hints can grab them.
_HINTS: dict[str, tuple[str, ...]] = {
    "date": ("date", "txn date", "transaction date", "tran date", "posted date", "posting date", "booking date", "value date", "value dt", "txn dt"),
    "debit": ("debit", "debit amount", "withdrawal", "withdrawals", "withdrawal amt", "withdrawal amount", "outflow", "paid out", "money out", "spent", "dr"),
    "credit": ("credit", "credit amount", "deposit", "deposits", "deposit amt", "deposit amount", "inflow", "paid in", "money in", "received", "cr"),
    "amount": ("amount", "transaction amount", "net amount", "amt", "value"),
    "account": ("account name", "account", "wallet", "bank", "card"),
    "category": ("category", "cat", "group", "tag", "type"),
    "description": ("description", "narration", "particulars", "details", "memo", "title"),
    "payee": ("payee", "merchant", "counterparty", "vendor", "beneficiary"),
    "note": ("note", "notes", "remarks", "comment", "comments"),
}
_NOT_AMOUNT = re.compile(r"\b(date|dt|balance|debit|credit|withdrawals?|deposits?|dr|cr|type|no|id|ref)\b")
_NOT_ONE_SIDED = re.compile(r"\b(date|dt|balance|card|type|no|id|ref|limit)\b")


def _norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()


def _header_allowed(field: str, norm: str) -> bool:
    if field == "amount":
        return not _NOT_AMOUNT.search(norm)
    if field in ("debit", "credit"):
        # "Dr / Cr" is a direction flag, not an amount column.
        both = re.search(r"\b(dr|debit)\b", norm) and re.search(r"\b(cr|credit)\b", norm)
        return not both and not _NOT_ONE_SIDED.search(norm)
    return True


def _match_header(headers: list[str], field: str, used: set[str]) -> str:
    """Exact header match first, then whole-word phrase match; never a bare substring."""
    options = [(h, _norm_header(h)) for h in headers if h not in used]
    options = [(h, n) for h, n in options if _header_allowed(field, n)]
    for hint in _HINTS[field]:
        for h, n in options:
            if n == hint:
                return h
    for hint in _HINTS[field]:
        for h, n in options:
            if re.search(rf"\b{re.escape(hint)}\b", n):
                return h
    return ""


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


def _read_rows(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    text = csv_text.lstrip("\ufeff")
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = max(",;\t|", key=first_line.count)
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("CSV file has no header row.")
    headers = [h.strip() for h in rows[0]]
    keep = [i for i, h in enumerate(headers) if h]
    if not keep:
        raise ValueError("CSV file has no header row.")
    records = [{headers[i]: (r[i].strip() if i < len(r) else "") for i in keep} for r in rows[1:]]
    return [headers[i] for i in keep], records


def inspect_csv(csv_text: str) -> dict[str, Any]:
    headers, records = _read_rows(csv_text)
    used: set[str] = set()
    suggested: dict[str, str] = {}
    for field in _HINTS:
        suggested[field] = _match_header(headers, field, used)
        if suggested[field]:
            used.add(suggested[field])
    has_split = bool(suggested["debit"] and suggested["credit"])
    has_one_side = bool(suggested["debit"] or suggested["credit"])
    mode = "split" if has_split or (has_one_side and not suggested["amount"]) else "single"
    warnings: list[str] = []
    date_order = None
    if suggested["date"]:
        try:
            date_order, ambiguous = detect_date_order(r[suggested["date"]] for r in records)
            if ambiguous and not date_order:
                warnings.append("Dates such as 05/01/2026 are ambiguous. Choose DD/MM/YYYY or MM/DD/YYYY as the Date Format.")
        except ValueError as exc:
            warnings.append(str(exc))
    return {
        "headers": headers, "total_rows": len(records), "sample_rows": records[:5],
        "amount_mode": mode, "suggested_mapping": suggested,
        "detected_date_order": date_order, "warnings": warnings,
    }


def normalize_csv_to_canonical(
    csv_text: str, mapping: dict[str, Any], output_path: Path, currency_code: str | None = None
) -> dict[str, Any]:
    headers, records = _read_rows(csv_text)

    def col(field: str) -> str:
        name = str(mapping.get(field) or "").strip()
        if name and name not in headers:
            raise ValueError(f"Column '{name}' (mapped to {field}) is not in this CSV.")
        return name

    date_col = col("date")
    if not date_col:
        raise ValueError("Date column mapping is required.")
    mode = str(mapping.get("amount_mode") or "single").strip().lower()
    amt_col, dr_col, cr_col = col("amount"), col("debit"), col("credit")
    if mode == "single" and not amt_col:
        raise ValueError("Amount column is required in single-column mode.")
    if mode == "split" and not (dr_col or cr_col):
        raise ValueError("Debit or Credit column is required in split mode.")
    amount_cols = [amt_col] if mode == "single" else [c for c in (dr_col, cr_col) if c]
    if date_col in amount_cols:
        raise ValueError("The Date column cannot also be the amount column.")

    acc_col, cat_col, desc_col, payee_col, note_col = (col(f) for f in ("account", "category", "description", "payee", "note"))
    def_acc = str(mapping.get("default_account") or "Primary Account").strip() or "Primary Account"
    invert = bool(mapping.get("invert_sign", False))
    warnings: list[str] = []

    date_fmt = str(mapping.get("date_format") or "AUTO").strip().upper()
    if date_fmt not in ("DMY", "MDY"):
        order, ambiguous = detect_date_order(r[date_col] for r in records)
        date_fmt = order or ("MDY" if (currency_code or "").upper() == "USD" else "DMY")
        if ambiguous and not order:
            warnings.append(f"Every numeric date was ambiguous; read as {'MM/DD' if date_fmt == 'MDY' else 'DD/MM'}. Re-import with an explicit Date Format if that is wrong.")
    decimal_comma = detect_decimal_comma(r[c] for r in records for c in amount_cols)

    out_rows: list[list[str]] = []
    accounts: set[str] = set()
    dates: list[str] = []
    bad_dates = bad_amounts = 0

    for row in records:
        dt = parse_flexible_date(row[date_col], preferred_fmt=date_fmt)
        if dt is None:
            bad_dates += 1
            continue
        values = [parse_flexible_amount(row[c], decimal_comma) for c in amount_cols]
        if any(v is None for v in values):
            bad_amounts += 1
            continue
        if mode == "split":
            by_col = dict(zip(amount_cols, values))
            amt = abs(by_col.get(cr_col) or 0.0) - abs(by_col.get(dr_col) or 0.0)
        else:
            amt = -values[0] if invert else values[0]
        acc = (row[acc_col] if acc_col else "") or def_acc
        cat = (row[cat_col] if cat_col else "") or ("Income" if amt >= 0 else "Uncategorized")
        desc = (row[desc_col] if desc_col else "") or cat
        iso = dt.strftime("%Y-%m-%d")
        accounts.add(acc)
        dates.append(iso)
        out_rows.append([iso, acc, cat, desc, f"{amt:.2f}", "", row[payee_col] if payee_col else "", row[note_col] if note_col else ""])

    if not out_rows:
        raise ValueError("No valid transaction rows parsed. Check Date and Amount mappings.")
    if bad_dates:
        warnings.append(f"Skipped {bad_dates:,} row(s) with an unreadable date.")
    if bad_amounts:
        warnings.append(f"Skipped {bad_amounts:,} row(s) with an unreadable amount.")
    if len(out_rows) > 1 and all(float(r[4]) >= 0 for r in out_rows):
        warnings.append("No expenses found: every amount is positive. Check the sign option or use Debit/Credit columns.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(output_path.name + ".tmp")
    with tmp_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(CANONICAL_HEADERS)
        w.writerows(out_rows)
    os.replace(tmp_path, output_path)

    dates.sort()
    return {
        "status": "ok", "rows_imported": len(out_rows), "rows_skipped": bad_dates + bad_amounts,
        "accounts": sorted(accounts), "min_date": dates[0], "max_date": dates[-1],
        "date_order": date_fmt, "warnings": warnings,
    }
