"""Turn an uploaded file into a table. One reader per format; add a class to READERS to support another one."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol
from xml.etree import ElementTree

from app.ingest.mapping import header_score, norm_header

HEADER_SEARCH_ROWS = 40
MAX_UNPACKED = 400 * 1024 * 1024  # A small .xlsx can unpack to something huge.


@dataclass(slots=True)
class Table:
    headers: list[str]
    records: list[dict[str, str]] = field(default_factory=list)
    skipped_top: int = 0  # Lines above the header, such as the bank's address.

    @property
    def fingerprint(self) -> str:
        """Files with the same columns share a mapping, so that next month's statement needs no work."""
        return "|".join(sorted(norm_header(h) for h in self.headers))


class TableReader(Protocol):
    def can_read(self, data: bytes) -> bool: ...

    def read(self, data: bytes) -> list[list[str]]: ...


def table_from_rows(rows: list[list[str]]) -> Table:
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ValueError("The file has no rows.")
    scores = [header_score(r) for r in rows[:HEADER_SEARCH_ROWS]]
    top = scores.index(max(scores)) if max(scores) else 0
    headers: list[str] = []
    keep: list[int] = []
    for i, raw in enumerate(rows[top]):
        name = re.sub(r"\s+", " ", str(raw)).strip()
        if not name:
            continue
        n = 2
        base = name
        while name in headers:
            name, n = f"{base} ({n})", n + 1
        headers.append(name)
        keep.append(i)
    if not headers:
        raise ValueError("The file has no header row.")
    records = [{h: (str(r[i]).strip() if i < len(r) else "") for h, i in zip(headers, keep)} for r in rows[top + 1:]]
    return Table(headers, records, top)


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


class DelimitedReader:
    """CSV, TSV, and text files with ; or | between the values."""

    def can_read(self, data: bytes) -> bool:
        return b"\0" not in data[:2000] or data[:2] in (b"\xff\xfe", b"\xfe\xff")

    def read(self, data: bytes) -> list[list[str]]:
        text = decode(data)
        lines = [ln for ln in text.splitlines()[:200] if ln.strip()]

        def regularity(delimiter: str) -> int:
            counts = Counter(n for ln in lines if (n := ln.count(delimiter)))
            return max((n * times for n, times in counts.items()), default=0)

        return list(csv.reader(io.StringIO(text), delimiter=max(",;\t|", key=regularity)))


class JsonReader:
    """A list of records, or an object with such a list inside."""

    def can_read(self, data: bytes) -> bool:
        return data.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] in (b"[", b"{")

    def read(self, data: bytes) -> list[list[str]]:
        try:
            raw: Any = json.loads(decode(data))
        except json.JSONDecodeError as exc:
            raise ValueError("The file looks like JSON but cannot be read.") from exc
        if isinstance(raw, dict):
            raw = next((v for v in raw.values() if isinstance(v, list) and v and isinstance(v[0], dict)), None)
        if not isinstance(raw, list) or not raw or not all(isinstance(r, dict) for r in raw):
            raise ValueError("The JSON file needs a list of records, one per payment.")
        headers = list(dict.fromkeys(k for r in raw for k in r))
        return [headers, *[["" if r.get(h) is None else str(r.get(h)) for h in headers] for r in raw]]


class XlsxReader:
    """Excel workbooks (.xlsx), read with the standard library. The sheet with the most rows is used."""

    _NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    _DATE_IDS = frozenset({*range(14, 23), 27, 30, 36, 45, 46, 47, 50, 57})

    def can_read(self, data: bytes) -> bool:
        return data[:4] == b"PK\x03\x04"

    def read(self, data: bytes) -> list[list[str]]:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as book:
                if sum(i.file_size for i in book.infolist()) > MAX_UNPACKED:
                    raise ValueError("The workbook is too large.")
                names = book.namelist()
                sheets = [n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
                if not sheets:
                    raise ValueError("This is not an Excel workbook.")
                shared = self._shared(book) if "xl/sharedStrings.xml" in names else []
                dates, epoch = self._formats(book, names)
                return max((self._rows(self._xml(book, s), shared, dates, epoch) for s in sheets), key=len)
        except (zipfile.BadZipFile, ElementTree.ParseError, KeyError) as exc:
            raise ValueError("The Excel file cannot be read. Save it again as .xlsx or .csv.") from exc

    @staticmethod
    def _xml(book: zipfile.ZipFile, name: str) -> ElementTree.Element:
        raw = book.read(name)
        if b"<!DOCTYPE" in raw[:4000] or b"<!ENTITY" in raw:
            raise ValueError("The workbook contains declarations that are not allowed.")
        return ElementTree.fromstring(raw)

    def _shared(self, book: zipfile.ZipFile) -> list[str]:
        return ["".join(t.text or "" for t in si.iter(f"{self._NS}t")) for si in self._xml(book, "xl/sharedStrings.xml").iter(f"{self._NS}si")]

    def _formats(self, book: zipfile.ZipFile, names: list[str]) -> tuple[set[int], datetime]:
        """Style numbers that show a date, and day zero of the workbook."""
        epoch = datetime(1899, 12, 30)
        if "xl/workbook.xml" in names:
            pr = self._xml(book, "xl/workbook.xml").find(f"{self._NS}workbookPr")
            if pr is not None and pr.get("date1904") in ("1", "true"):
                epoch = datetime(1904, 1, 1)
        if "xl/styles.xml" not in names:
            return set(), epoch
        styles = self._xml(book, "xl/styles.xml")
        custom = {
            int(f.get("numFmtId", 0)) for f in styles.iter(f"{self._NS}numFmt")
            if re.search(r"[ymd]", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode", "").lower()))
        }
        xfs = styles.find(f"{self._NS}cellXfs")
        ids = [int(x.get("numFmtId", 0)) for x in xfs] if xfs is not None else []
        return {i for i, fmt in enumerate(ids) if fmt in self._DATE_IDS or fmt in custom}, epoch

    def _rows(self, sheet: ElementTree.Element, shared: list[str], dates: set[int], epoch: datetime) -> list[list[str]]:
        out = []
        for row in sheet.iter(f"{self._NS}row"):
            cells: dict[int, str] = {}
            for pos, c in enumerate(row.iter(f"{self._NS}c")):
                letters = re.match(r"[A-Z]+", c.get("r", ""))
                col = pos
                if letters:
                    col = -1
                    for ch in letters.group(0):
                        col = (col + 1) * 26 + ord(ch) - 65
                if col < 512:
                    cells[col] = self._value(c, shared, dates, epoch)
            out.append([cells.get(i, "") for i in range(max(cells, default=-1) + 1)])
        return out

    def _value(self, c: ElementTree.Element, shared: list[str], dates: set[int], epoch: datetime) -> str:
        kind = c.get("t", "n")
        if kind == "inlineStr":
            return "".join(t.text or "" for t in c.iter(f"{self._NS}t"))
        v = c.find(f"{self._NS}v")
        text = (v.text or "") if v is not None else ""
        if kind == "s":
            return shared[int(text)] if text and int(text) < len(shared) else ""
        if kind != "n" or not text:
            return text
        number = float(text)
        if int(c.get("s", 0)) in dates and 0 < number < 2958466:
            return (epoch + timedelta(days=number)).strftime("%Y-%m-%d")
        return str(int(number)) if number == int(number) else f"{number:.6f}".rstrip("0")


class OldExcelReader:
    def can_read(self, data: bytes) -> bool:
        return data[:4] == b"\xd0\xcf\x11\xe0"

    def read(self, data: bytes) -> list[list[str]]:
        raise ValueError("Old Excel files (.xls) are not supported. Open the file and save it as .xlsx or .csv.")


READERS: tuple[TableReader, ...] = (XlsxReader(), OldExcelReader(), JsonReader(), DelimitedReader())


def read_table(data: bytes) -> Table:
    for reader in READERS:
        if reader.can_read(data):
            return table_from_rows(reader.read(data))
    raise ValueError("This file type is not supported. Use CSV, TSV, Excel (.xlsx), or JSON.")
