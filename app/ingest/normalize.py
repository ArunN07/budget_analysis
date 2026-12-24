"""Apply a mapping: a table with any columns becomes rows with the final columns."""

from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.files import replace_file
from app.ingest.fields import CANONICAL_HEADERS, FIELDS
from app.ingest.mapping import direction_of, suggest_mapping
from app.ingest.readers import Table
from app.ingest.values import detect_date_order, detect_decimal_comma, parse_flexible_amount, parse_flexible_date


@dataclass(slots=True)
class NormalizedLedger:
    rows: list[list[str]]  # In the order of CANONICAL_HEADERS.
    warnings: list[str] = field(default_factory=list)
    skipped: int = 0
    date_order: str = "DMY"
    balances: dict[str, tuple[str, float]] = field(default_factory=dict)  # Account -> (date, balance after the last payment).

    def summary(self) -> dict[str, Any]:
        amounts, dates = [float(r[4]) for r in self.rows], [r[0] for r in self.rows]
        return {
            "rows": len(self.rows), "skipped": self.skipped, "warnings": self.warnings, "date_order": self.date_order, "accounts": sorted({r[1] for r in self.rows}),
            "categories": len({r[2] for r in self.rows}), "min_date": min(dates), "max_date": max(dates),
            "money_in": round(sum(a for a in amounts if a > 0), 2), "money_out": round(-sum(a for a in amounts if a < 0), 2),
        }


def inspect_table(table: Table) -> dict[str, Any]:
    """What the mapping screen needs to know about a file."""
    suggested, mode = suggest_mapping(table.headers, table.records)
    warnings: list[str] = []
    order = None
    if suggested["date"]:
        try:
            order, ambiguous = detect_date_order(r[suggested["date"]] for r in table.records)
            if ambiguous and not order:
                warnings.append("Dates such as 05/01/2026 can be read in two ways. Choose DD/MM/YYYY or MM/DD/YYYY as the date format.")
        except ValueError as exc:
            warnings.append(str(exc))
    if table.skipped_top:
        warnings.append(f"Skipped {table.skipped_top} line(s) above the column names.")
    return {
        "headers": table.headers, "total_rows": len(table.records), "sample_rows": table.records[:5], "amount_mode": mode,
        "suggested_mapping": suggested, "detected_date_order": order, "warnings": warnings,
    }


def normalize(table: Table, mapping: dict[str, Any], currency_code: str | None = None) -> NormalizedLedger:
    records = table.records

    def col(name: str) -> str:
        header = str(mapping.get(name) or "").strip()
        if header and header not in table.headers:
            raise ValueError(f"Column '{header}' (mapped to {name}) is not in this file.")
        return header

    cols = {f.name: col(f.name) for f in FIELDS}
    mode = str(mapping.get("amount_mode") or "single").strip().lower()
    if not cols["date"]:
        raise ValueError("Choose the column that holds the date.")
    if mode == "split" and not (cols["debit"] or cols["credit"]):
        raise ValueError("Choose the column for money out, money in, or both.")
    if mode != "split" and not cols["amount"]:
        raise ValueError("Choose the column that holds the amount.")
    if mode == "flag" and not cols["direction"]:
        raise ValueError("Choose the column that says whether money left or arrived.")
    amount_cols = [c for c in (cols["debit"], cols["credit"]) if c] if mode == "split" else [cols["amount"]]
    if cols["date"] in amount_cols:
        raise ValueError("The date column cannot also be the amount column.")

    warnings: list[str] = []
    order = str(mapping.get("date_format") or "AUTO").strip().upper()
    if order not in ("DMY", "MDY"):
        found, ambiguous = detect_date_order(r[cols["date"]] for r in records)
        order = found or ("MDY" if (currency_code or "").upper() == "USD" else "DMY")
        if ambiguous and not found:
            warnings.append(f"Every date can be read in two ways, and was read as {'MM/DD' if order == 'MDY' else 'DD/MM'}. Choose a date format if that is wrong.")
    comma = detect_decimal_comma(r[c] for r in records for c in amount_cols)
    default_account = str(mapping.get("default_account") or "").strip() or "Primary Account"
    invert = bool(mapping.get("invert_sign", False))
    text = lambda row, name: row[cols[name]] if cols[name] else ""  # noqa: E731

    rows: list[list[str]] = []
    seen: list[tuple[str, str, float]] = []  # (date, account, balance) in file order
    bad_dates = bad_amounts = no_direction = 0
    for row in records:
        day = parse_flexible_date(row[cols["date"]], preferred_fmt=order)
        if day is None:
            bad_dates += 1
            continue
        values = [parse_flexible_amount(row[c], comma) for c in amount_cols]
        if any(v is None for v in values):
            bad_amounts += 1
            continue
        if mode == "split":
            by_col = dict(zip(amount_cols, values))
            amount = abs(by_col.get(cols["credit"]) or 0.0) - abs(by_col.get(cols["debit"]) or 0.0)
        elif mode == "flag":
            way = direction_of(row[cols["direction"]])
            if not way:
                no_direction += 1
                continue
            amount = way * abs(values[0] or 0.0)
        else:
            amount = -values[0] if invert else values[0]
        account = text(row, "account") or default_account
        category = text(row, "category") or ("Income" if amount >= 0 else "Uncategorized")
        iso = day.strftime("%Y-%m-%d")
        rows.append([iso, account, category, text(row, "description") or category, f"{amount:.2f}", text(row, "check"), text(row, "payee"), text(row, "note")])
        balance = parse_flexible_amount(text(row, "balance"), comma) if text(row, "balance").strip() else None
        if balance is not None:
            seen.append((iso, account, balance))

    if not rows:
        raise ValueError("No payment could be read. Check the columns for the date and the amount.")
    for count, what in ((bad_dates, "an unreadable date"), (bad_amounts, "an unreadable amount"), (no_direction, "no clear direction")):
        if count:
            warnings.append(f"Skipped {count:,} row(s) with {what}.")
    if len(rows) > 1 and all(float(r[4]) >= 0 for r in rows):
        warnings.append("Every amount is positive, so there are no expenses. Turn the sign around, or choose the columns for money out and money in.")
    return NormalizedLedger(rows, warnings, bad_dates + bad_amounts + no_direction, order, _last_balances(seen))


def _last_balances(seen: list[tuple[str, str, float]]) -> dict[str, tuple[str, float]]:
    """The balance after the newest payment of each account. Some banks list the newest payment first."""
    by_account: dict[str, list[tuple[str, float]]] = {}
    for iso, account, balance in seen:
        by_account.setdefault(account, []).append((iso, balance))
    out = {}
    for account, items in by_account.items():
        newest = max(d for d, _ in items)
        same_day = [b for d, b in items if d == newest]
        out[account] = (newest, same_day[-1] if items[0][0] <= items[-1][0] else same_day[0])
    return out


def write_ledger(path: Path, rows: Iterable[list[str]]) -> None:
    """Replace the file in one step, so that a crash never leaves half a ledger."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(CANONICAL_HEADERS)
        writer.writerows(rows)
    replace_file(tmp, path)
