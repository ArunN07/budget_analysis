"""Minimal .xlsx writer (standard library only). Works in Excel, Apple Numbers, Google Sheets, and LibreOffice."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

_NUMBER = re.compile(r"^[-\u2212]?[^\d\s.,-]{0,3}\s?\d[\d,]*(\.\d+)?$")
_PERCENT = re.compile(r"^([-+\u2212]?\d+(?:\.\d+)?)\s?%$")
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
_LINE = "".join(f'<{side} style="thin"><color rgb="FFBFCAD9"/></{side}>' for side in ("left", "right", "top", "bottom"))
_COLOUR = re.compile(r"[0-9A-Fa-f]{6}")
_FORMATS = {"text": 0, "amount": 4, "whole": 3, "percent": 164}
_SHADE = "EAF1F9"


@dataclass(frozen=True)
class Run:
    """A piece of text in one look."""

    text: str
    color: str = ""
    bold: bool = False
    italic: bool = False
    small: bool = False


@dataclass(frozen=True)
class Look:
    """How a cell appears on the page. Excel cannot colour the background of single words, so a label colours its whole cell."""

    runs: list[Run] = field(default_factory=list)
    fill: str = ""
    right: bool = False


def _font(run: Run, name: str = "name") -> str:
    color = f'<color rgb="FF{run.color.upper()}"/>' if _COLOUR.fullmatch(run.color) else ""
    return f'{"<b/>" if run.bold else ""}{"<i/>" if run.italic else ""}<sz val="{9 if run.small else 11}"/>{color}<{name} val="Calibri"/>'


class _Styles:
    """Collects every combination that the cells use. Numbers 0 and 1 are the default and the header."""

    def __init__(self) -> None:
        self.fonts = {_font(Run("")): 0, _font(Run("", "FFFFFF", bold=True)): 1}
        self.fills = {"": 0, "gray125": 1, "1F4E78": 2}  # Excel reserves the first two.
        self.cells: dict[str, int] = {
            '<xf xfId="0"/>': 0,
            '<xf fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>': 1,
        }

    def cell(self, kind: str, run: Run, fill: str, right: bool) -> int:
        font = self.fonts.setdefault(_font(run), len(self.fonts))
        paint = self.fills.setdefault(fill.upper(), len(self.fills))
        extra = (' wrapText="1"' if kind == "text" else "") + (' horizontal="right"' if right else "")
        xf = f'<xf numFmtId="{_FORMATS[kind]}" fontId="{font}" fillId="{paint}" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"{extra}/></xf>'
        return self.cells.setdefault(xf, len(self.cells))

    def xml(self, main: str) -> str:
        fills = "".join(f'<fill><patternFill patternType="{f or "none"}"/></fill>' if i < 2 else f'<fill><patternFill patternType="solid"><fgColor rgb="FF{f}"/></patternFill></fill>' for f, i in self.fills.items())
        return (
            f'<styleSheet xmlns="{main}"><numFmts count="1"><numFmt numFmtId="164" formatCode="0.0%"/></numFmts><fonts count="{len(self.fonts)}">{"".join(f"<font>{f}</font>" for f in self.fonts)}</fonts>'
            f'<fills count="{len(self.fills)}">{fills}</fills><borders count="2"><border/><border>{_LINE}</border></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
            f'<cellXfs count="{len(self.cells)}">{"".join(self.cells)}</cellXfs></styleSheet>'
        )


def parse_number(text: str) -> float | None:
    """Numbers written with a currency symbol and separators become real numbers; dates and codes stay text."""
    s = text.strip()
    if not _NUMBER.match(s) or re.match(r"^0\d", s):
        return None
    sign = -1 if s[0] in "-\u2212" else 1
    return sign * float(re.sub(r"[^\d.]", "", s))


def _col(i: int) -> str:
    name = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        name = chr(65 + r) + name
    return name


def _text(text: str) -> str:
    return f'<t xml:space="preserve">{escape(_ILLEGAL.sub("", text))}</t>'


def _cell(ref: str, text: str, row: int, look: Look | None, styles: _Styles) -> str:
    if row == 1:
        return f'<c r="{ref}" t="inlineStr" s="1"><is>{_text(text)}</is></c>'
    runs = (look.runs if look else None) or [Run(text)]
    fill, right = look.fill if look and _COLOUR.fullmatch(look.fill) else _SHADE if row % 2 else "", bool(look and look.right)
    value, kind = parse_number(text), "amount" if "." in text else "whole"
    percent = _PERCENT.match(text.strip()) if value is None else None
    if percent:
        value, kind = round(float(percent[1].replace(chr(0x2212), "-")) / 100, 8), "percent"
    if value is not None:
        return f'<c r="{ref}" s="{styles.cell(kind, runs[0], fill, right)}"><v>{value!r}</v></c>'
    body = _text(runs[0].text) if len(runs) == 1 else "".join(f'<r><rPr>{_font(r, "rFont")}</rPr>{_text(r.text)}</r>' for r in runs)
    return f'<c r="{ref}" t="inlineStr" s="{styles.cell("text", runs[0], fill, right)}"><is>{body}</is></c>'


def _width(text: str, look: Look | None) -> int:
    shown = "".join(r.text for r in look.runs) if look and look.runs else text
    return max(map(len, shown.split("\n")))


def build_xlsx(title: str, headers: list[str], rows: list[list[str]], looks: list[list[Look | None]] | None = None) -> bytes:
    """One formatted table: coloured header with filter buttons, borders, shaded rows, and A4 landscape print settings. `looks` holds the appearance of the cells, in the same order as `rows`."""
    styles = _Styles()

    def look(r: int, c: int) -> Look | None:
        row = looks[r] if looks and 0 <= r < len(looks) else []
        return row[c] if c < len(row) else None

    # Short rows are filled up, so that the borders have no holes.
    table = [headers, *([*row, *[""] * (len(headers) - len(row))] for row in rows)]
    body = "".join(f'<row r="{r}">' + "".join(_cell(f"{_col(c)}{r}", str(v), r, look(r - 2, c), styles) for c, v in enumerate(row)) + "</row>" for r, row in enumerate(table, 1))
    area = f"A1:{_col(max(len(headers), 1) - 1)}{len(table)}"
    widths = [min(60, max(10, max((_width(str(row[c]), look(r, c)) for r, row in enumerate(table, -1) if c < len(row)), default=10) + 4)) for c in range(len(headers))]
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006"
    sheet_name = escape(re.sub(r"[\\[\]:*?/\\\\]", " ", title).strip()[:31] or "Table", {'"': "&quot;"})
    quoted = "'" + sheet_name.replace("'", "''") + "'"
    fixed = re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", area)
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    parts = {
        "[Content_Types].xml": f'{head}<Types xmlns="{pkg}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'{head}<workbook xmlns="{main}" xmlns:r="{rel}"><sheets><sheet name="{sheet_name}" sheetId="1" r:id="rId1"/></sheets><definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">{quoted}!{fixed}</definedName><definedName name="_xlnm.Print_Titles" localSheetId="0">{quoted}!$1:$1</definedName></definedNames></workbook>',
        "xl/_rels/workbook.xml.rels": f'{head}<Relationships xmlns="{pkg}/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": head + styles.xml(main),
        "xl/worksheets/sheet1.xml": f'{head}<worksheet xmlns="{main}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{cols}</cols><sheetData>{body}</sheetData><autoFilter ref="{area}"/><pageMargins left="0.4" right="0.4" top="0.4" bottom="0.4" header="0.2" footer="0.2"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/></worksheet>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return buf.getvalue()
