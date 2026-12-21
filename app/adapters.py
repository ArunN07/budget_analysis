"""Pluggable Generic CSV Adapter — auto-detects and normalizes any bank/finance CSV."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any

CANONICAL_HEADERS = ["Date", "Account Name", "Category", "Description", "Amount", "Check", "Payee", "Note"]
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%b %d, %Y", "%m-%d-%Y", "%d/%m/%y", "%m/%d/%y")

_HINTS: dict[str, tuple[str, ...]] = {
    "date": ("date", "txn date", "transaction date", "value date", "posted date"),
    "account": ("account name", "account", "wallet", "bank", "card"),
    "category": ("category", "cat", "type", "group", "tag"),
    "description": ("description", "narration", "particulars", "details", "memo", "title"),
    "amount": ("amount", "amt", "value", "net amount", "transaction amount"),
    "debit": ("debit", "withdrawal", "outflow", "dr", "paid out", "spent"),
    "credit": ("credit", "deposit", "inflow", "cr", "paid in", "received"),
    "payee": ("payee", "merchant", "counterparty", "vendor", "beneficiary"),
    "note": ("note", "notes", "remarks", "comment"),
}


def _match_header(headers: list[str], cands: tuple[str, ...]) -> str:
    low = {h.strip().lower(): h for h in headers}
    for c in cands:
        if c in low:
            return low[c]
    for h in headers:
        if any(c in h.strip().lower() for c in cands):
            return h
    return ""


def parse_flexible_date(raw: str, preferred_fmt: str = "AUTO") -> datetime | None:
    s = (raw or "").strip()
    if not s:
        return None
    if "T" in s and len(s) >= 10:
        s = s.split("T", 1)[0]
    elif " " in s and re.match(r"^\d{2,4}[-/]\d{1,2}[-/]\d{2,4}\s+\d{1,2}:", s):
        s = s.split(" ", 1)[0]
    fmts = DATE_FORMATS
    if preferred_fmt == "DMY":
        fmts = ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%b-%Y", *DATE_FORMATS)
    elif preferred_fmt == "MDY":
        fmts = ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", *DATE_FORMATS)
    elif preferred_fmt == "YMD":
        fmts = ("%Y-%m-%d", "%Y/%m/%d", *DATE_FORMATS)
    for fmt in fmts:
        try:
            dt = datetime.strptime(s, fmt)
            if 1990 <= dt.year <= 2100:
                return dt
        except ValueError:
            continue
    return None


def parse_flexible_amount(raw: str) -> float:
    s = (raw or "").strip()
    if not s or s in {"-", "--", "N/A", "null"}:
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    cleaned = re.sub(r"[^0-9.\-]", "", s)
    if not cleaned or cleaned in {"-", ".", "-."}:
        return 0.0
    val = float(cleaned)
    return -abs(val) if neg else val


def inspect_csv(csv_text: str) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    headers = [h for h in (reader.fieldnames or []) if h is not None]
    if not headers:
        raise ValueError("CSV file has no header row.")
    sample_rows: list[dict[str, str]] = []
    total_rows = 0
    for row in reader:
        if not any((v or "").strip() for v in row.values()):
            continue
        total_rows += 1
        if len(sample_rows) < 5:
            sample_rows.append({h: (row.get(h) or "").strip() for h in headers})
    suggested = {k: _match_header(headers, v) for k, v in _HINTS.items()}
    mode = "split" if (not suggested["amount"] and (suggested["debit"] or suggested["credit"])) else "single"
    return {"headers": headers, "total_rows": total_rows, "sample_rows": sample_rows, "amount_mode": mode, "suggested_mapping": suggested}


def normalize_csv_to_canonical(csv_text: str, mapping: dict[str, Any], output_path: Path) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    date_col = str(mapping.get("date") or "").strip()
    if not date_col:
        raise ValueError("Date column mapping is required.")
    mode = str(mapping.get("amount_mode") or "single").strip().lower()
    amt_col = str(mapping.get("amount") or "").strip()
    dr_col = str(mapping.get("debit") or "").strip()
    cr_col = str(mapping.get("credit") or "").strip()
    if mode == "single" and not amt_col:
        raise ValueError("Amount column is required in single-column mode.")
    if mode == "split" and not (dr_col or cr_col):
        raise ValueError("Debit or Credit column is required in split mode.")

    acc_col = str(mapping.get("account") or "").strip()
    cat_col = str(mapping.get("category") or "").strip()
    desc_col = str(mapping.get("description") or "").strip()
    payee_col = str(mapping.get("payee") or "").strip()
    note_col = str(mapping.get("note") or "").strip()
    def_acc = str(mapping.get("default_account") or "Primary Account").strip() or "Primary Account"
    date_fmt = str(mapping.get("date_format") or "AUTO").strip().upper()
    invert = bool(mapping.get("invert_sign", False))

    out_rows: list[list[str]] = []
    accounts: set[str] = set()
    dates: list[str] = []
    skipped = 0

    for row in reader:
        dt = parse_flexible_date(row.get(date_col, ""), preferred_fmt=date_fmt)
        if dt is None:
            skipped += 1
            continue
        if mode == "split":
            amt = (abs(parse_flexible_amount(row.get(cr_col, ""))) if cr_col else 0.0) - (abs(parse_flexible_amount(row.get(dr_col, ""))) if dr_col else 0.0)
        else:
            amt = parse_flexible_amount(row.get(amt_col, ""))
            if invert:
                amt = -amt
        acc = ((row.get(acc_col) or "").strip() if acc_col else "") or def_acc
        cat = ((row.get(cat_col) or "").strip() if cat_col else "") or ("Income" if amt >= 0 else "Uncategorized")
        desc = ((row.get(desc_col) or "").strip() if desc_col else "") or cat
        payee = (row.get(payee_col) or "").strip() if payee_col else ""
        note = (row.get(note_col) or "").strip() if note_col else ""
        iso = dt.strftime("%Y-%m-%d")
        accounts.add(acc)
        dates.append(iso)
        out_rows.append([iso, acc, cat, desc, f"{amt:.2f}", "", payee, note])

    if not out_rows:
        raise ValueError("No valid transaction rows parsed. Check Date and Amount mappings.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(CANONICAL_HEADERS)
        w.writerows(out_rows)

    dates.sort()
    return {"status": "ok", "rows_imported": len(out_rows), "rows_skipped": skipped, "accounts": sorted(accounts), "min_date": dates[0], "max_date": dates[-1]}
