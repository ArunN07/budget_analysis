"""Minimal .xlsx writer (standard library only). Works in Excel, Apple Numbers, Google Sheets, and LibreOffice."""

from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

_NUMBER = re.compile(r"^[-\u2212]?[^\d\s.,-]{0,3}\s?\d[\d,]*(\.\d+)?$")
_PERCENT = re.compile(r"^([-+\u2212]?\d+(?:\.\d+)?)\s?%$")
_ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
_LINE = "".join(f'<{side} style="thin"><color rgb="FFBFCAD9"/></{side}>' for side in ("left", "right", "top", "bottom"))
_HEADER_STYLE = 1


def _styles(main: str) -> str:
    """Cell styles: 0 plain, 1 header, then text, amount, whole number, and percentage for white rows (2-5) and shaded rows (6-9)."""
    body = "".join(
        f'<xf numFmtId="{fmt}" fontId="0" fillId="{fill}" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"{extra}/></xf>'
        for fill in (0, 3)
        for fmt, extra in ((0, ' wrapText="1"'), (4, ""), (3, ""), (164, ""))
    )
    return (
        f'<styleSheet xmlns="{main}"><numFmts count="1"><numFmt numFmtId="164" formatCode="0.0%"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        '<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF1F4E78"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEAF1F9"/></patternFill></fill></fills>'
        f'<borders count="2"><border/><border>{_LINE}</border></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="10"><xf xfId="0"/><xf fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
        f"{body}</cellXfs></styleSheet>"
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


def _cell(ref: str, text: str, row: int) -> str:
    style = _HEADER_STYLE if row == 1 else 2 if row % 2 == 0 else 6
    value = None if row == 1 else parse_number(text)
    if value is not None:
        return f'<c r="{ref}" s="{style + (1 if "." in text else 2)}"><v>{value!r}</v></c>'
    percent = _PERCENT.match(text.strip()) if row > 1 else None
    if percent:
        return f'<c r="{ref}" s="{style + 3}"><v>{round(float(percent[1].replace(chr(0x2212), "-")) / 100, 8)!r}</v></c>'
    clean = escape(_ILLEGAL.sub("", text))
    return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{clean}</t></is></c>'


def build_xlsx(title: str, headers: list[str], rows: list[list[str]]) -> bytes:
    """One formatted table: coloured header with filter buttons, borders, shaded rows, and A4 landscape print settings."""
    # Short rows are filled up, so that the borders have no holes.
    table = [headers, *([*row, *[""] * (len(headers) - len(row))] for row in rows)]
    body = "".join(f'<row r="{r}">' + "".join(_cell(f"{_col(c)}{r}", str(v), r) for c, v in enumerate(row)) + "</row>" for r, row in enumerate(table, 1))
    area = f"A1:{_col(max(len(headers), 1) - 1)}{len(table)}"
    widths = [min(60, max(10, max((len(str(row[c])) for row in table if c < len(row)), default=10) + 4)) for c in range(len(headers))]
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
        "xl/styles.xml": head + _styles(main),
        "xl/worksheets/sheet1.xml": f'{head}<worksheet xmlns="{main}"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{cols}</cols><sheetData>{body}</sheetData><autoFilter ref="{area}"/><pageMargins left="0.4" right="0.4" top="0.4" bottom="0.4" header="0.2" footer="0.2"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/></worksheet>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            z.writestr(name, content)
    return buf.getvalue()
