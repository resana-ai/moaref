"""Payroll batch files: the company's payroll software imports them; Moaref never pays anyone.

The file holds only what payroll needs — employee code, the referrer's name, the gross approved
amount and a description — never anything about the candidate. Output is byte-for-byte
deterministic (fixed ZIP timestamps for XLSX), so exporting the same batch again yields the same
checksum.
"""

import csv
import hashlib
import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from xml.sax.saxutils import escape

from moaref_common.jalali import MONTHS_EN, MONTHS_FA, to_jalali
from moaref_common.persian import to_latin_digits


class FileFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"


class Encoding(StrEnum):
    UTF8_BOM = "utf8_bom"
    WINDOWS_1256 = "windows_1256"


class AmountUnit(StrEnum):
    IRR = "IRR"
    IRT = "IRT"  # Toman


class Source(StrEnum):
    EMPLOYEE_CODE = "employee_code"
    REFERRER_NAME = "referrer_name"
    AMOUNT = "amount"
    PAYROLL_ITEM_CODE = "payroll_item_code"
    DESCRIPTION = "description"
    PERIOD = "period"
    REWARD_ID = "reward_id"
    HIRE_DATE = "hire_date"


@dataclass(frozen=True, slots=True)
class Column:
    source: Source
    header: str


@dataclass(frozen=True, slots=True)
class Mapping:
    format: FileFormat = FileFormat.CSV
    encoding: Encoding = Encoding.UTF8_BOM
    amount_unit: AmountUnit = AmountUnit.IRR
    date_format: str = "jalali"
    payroll_item_code: str = ""
    columns: tuple[Column, ...] = (
        Column(Source.EMPLOYEE_CODE, "کد پرسنلی"),
        Column(Source.REFERRER_NAME, "نام"),
        Column(Source.AMOUNT, "مبلغ"),
        Column(Source.PAYROLL_ITEM_CODE, "کد قلم"),
        Column(Source.DESCRIPTION, "شرح"),
        Column(Source.PERIOD, "ماه"),
    )


@dataclass(frozen=True, slots=True)
class Line:
    reward_id: str
    employee_code: str
    referrer_name: str
    amount_irr: int
    hire_date: date | None
    description: str


def period_of(day: date) -> str:
    """Jalali month of a day as ``1405-08``."""
    j = to_jalali(day)
    return f"{j.year:04d}-{j.month:02d}"


def period_label(period: str, locale: str = "fa") -> str:
    year, month = (int(part) for part in period.split("-"))
    names = MONTHS_FA if locale == "fa" else MONTHS_EN
    return f"{names[month - 1]} {year}"


def _cell(line: Line, column: Column, mapping: Mapping, period: str) -> str:
    match column.source:
        case Source.EMPLOYEE_CODE:
            return line.employee_code
        case Source.REFERRER_NAME:
            return line.referrer_name
        case Source.AMOUNT:
            amount = (
                line.amount_irr // 10 if mapping.amount_unit == AmountUnit.IRT else line.amount_irr
            )
            return str(amount)
        case Source.PAYROLL_ITEM_CODE:
            return mapping.payroll_item_code
        case Source.DESCRIPTION:
            return line.description
        case Source.PERIOD:
            return period
        case Source.REWARD_ID:
            return line.reward_id
        case Source.HIRE_DATE:
            if line.hire_date is None:
                return ""
            if mapping.date_format == "jalali":
                j = to_jalali(line.hire_date)
                return f"{j.year:04d}/{j.month:02d}/{j.day:02d}"
            return line.hire_date.isoformat()


def rows(lines: Sequence[Line], mapping: Mapping, period: str) -> list[list[str]]:
    body = [
        [to_latin_digits(_cell(line, column, mapping, period)) for column in mapping.columns]
        for line in sorted(lines, key=lambda line: (line.employee_code, line.reward_id))
    ]
    return [[column.header for column in mapping.columns], *body]


_CP1256 = str.maketrans({"ی": "ي", "ۀ": "ه"})


def render(lines: Sequence[Line], mapping: Mapping, period: str) -> bytes:
    table = rows(lines, mapping, period)
    if mapping.format == FileFormat.XLSX:
        return _xlsx(table)
    buffer = io.StringIO(newline="")
    csv.writer(buffer, lineterminator="\r\n").writerows(table)
    text = buffer.getvalue()
    if mapping.encoding == Encoding.WINDOWS_1256:
        # Windows-1256 has no Persian yeh or heh-with-yeh: payroll software expects Arabic forms
        return text.translate(_CP1256).encode("cp1256", errors="replace")
    return b"\xef\xbb\xbf" + text.encode("utf-8")


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sample_lines() -> list[Line]:
    """Three fictional rows for previewing a column mapping."""
    return [
        Line("rwd_sample1", "1001", "رضا احمدی", 150_000_000, date(2026, 10, 23), "پاداش معرفی"),
        Line("rwd_sample2", "1002", "مریم کاظمی", 50_000_000, date(2026, 11, 1), "پاداش معرفی"),
        Line("rwd_sample3", "1003", "علی رضایی", 300_000_000, date(2026, 11, 15), "پاداش معرفی"),
    ]


# --- a minimal, deterministic XLSX writer (inline strings, one sheet) ------------------------

_FIXED_TIME = (1980, 1, 1, 0, 0, 0)
_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/'
    'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
    'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)
_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)
_WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="payroll" sheetId="1" r:id="rId1"/></sheets></workbook>'
)
_WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    "</Relationships>"
)


def _col(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        name = chr(65 + rem) + name
    return name


def _sheet(table: list[list[str]]) -> str:
    out = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0" rightToLeft="1"/></sheetViews><sheetData>'
    ]
    for r, row in enumerate(table, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{_col(c)}{r}"
            if r > 1 and value.isdigit() and len(value) < 16:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    out.append("</sheetData></worksheet>")
    return "".join(out)


def _xlsx(table: list[list[str]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in (
            ("[Content_Types].xml", _CONTENT_TYPES),
            ("_rels/.rels", _ROOT_RELS),
            ("xl/workbook.xml", _WORKBOOK),
            ("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS),
            ("xl/worksheets/sheet1.xml", _sheet(table)),
        ):
            info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content.encode("utf-8"))
    return buffer.getvalue()


def read_xlsx_rows(content: bytes) -> list[list[str]]:
    """Read back a file written by :func:`render` (tests and previews)."""
    import re

    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    result = []
    for row in re.findall(r"<row [^>]*>(.*?)</row>", sheet):
        values = re.findall(r"<c [^>]*>(?:<is><t>(.*?)</t></is>|<v>(.*?)</v>)</c>", row)
        result.append([_unescape(text or number) for text, number in values])
    return result


def _unescape(value: str) -> str:
    return value.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def xlsx(table: list[list[str]]) -> bytes:
    """Any table as a deterministic one-sheet workbook (exports use it too)."""
    return _xlsx(table)


def csv_bytes(table: list[list[str]]) -> bytes:
    """UTF-8 with BOM so Excel opens Persian text correctly."""
    buffer = io.StringIO(newline="")
    csv.writer(buffer, lineterminator="\r\n").writerows(table)
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
