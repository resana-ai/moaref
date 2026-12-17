"""CSV imports (members, referable jobs, ATS statuses): validate row by row, report errors.

Files from Iranian HR desks come as UTF-8 (often with a BOM, from Excel), Windows-1256 or UTF-16.
Resana Core keeps them as uploaded and reads them out as UTF-8 (``GET /files/{id}/text``), so the
parsers here take text. A dry run validates every row and writes nothing; valid rows go in and the
rest come back in an error file.
"""

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from moaref_api.domain.contacts import normalize_email, normalize_mobile, normalize_name, valid_name
from moaref_common.persian import normalize_text, to_latin_digits

MAX_MEMBER_ROWS = 5_000
MAX_JOB_ROWS = 500
MAX_STATUS_ROWS = 5_000


@dataclass(slots=True)
class RowError:
    row: int  # 1-based data row, header excluded
    field: str
    message: str


@dataclass(slots=True)
class Parsed:
    rows: list[dict[str, Any]] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    total: int = 0
    raw_rows: dict[int, dict[str, str]] = field(default_factory=dict)

    @property
    def failed_rows(self) -> list[int]:
        return sorted({error.row for error in self.errors})


class TooManyRowsError(ValueError):
    pass


class MalformedCsvError(ValueError):
    pass


# Column headers in Persian or English; matching is case-insensitive and ignores spaces/ZWNJ.
_ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("name", "نام", "نام و نام خانوادگی", "full_name"),
    "mobile": ("mobile", "phone", "موبایل", "تلفن همراه", "شماره موبایل"),
    "email": ("email", "ایمیل", "رایانامه"),
    "employee_code": ("employee_code", "code", "کد پرسنلی", "کد"),
    "department": ("department", "unit", "واحد", "دپارتمان"),
    "title": ("title", "عنوان", "عنوان شغل"),
    "city": ("city", "شهر"),
    "employment_type": ("employment_type", "type", "نوع همکاری"),
    "summary": ("summary", "خلاصه", "توضیح"),
    "details_url": ("details_url", "url", "لینک"),
    "resume_required": ("resume_required", "رزومه لازم"),
    "referral_id": ("referral_id", "شناسه معرفی"),
    "external_ref": ("external_ref", "شناسه بیرونی", "شناسه ats"),
    "stage": ("stage", "مرحله"),
    "date": ("date", "تاریخ"),
}


def _key(header: str) -> str:
    return normalize_text(header).replace("‌", " ").replace(" ", "").casefold()


def _canonical_headers(headers: list[str]) -> dict[str, str]:
    lookup = {_key(alias): name for name, aliases in _ALIASES.items() for alias in aliases}
    return {header: lookup.get(_key(header), _key(header)) for header in headers}


def _read(text: str, max_rows: int) -> tuple[list[dict[str, str]], list[str]]:
    reader = csv.DictReader(io.StringIO(text, newline=""))  # a lone \r ends a row (old Excel)
    out: list[dict[str, str]] = []
    try:
        headers = reader.fieldnames or []
        mapping = _canonical_headers(list(headers))
        for row in reader:
            if len(out) >= max_rows:
                raise TooManyRowsError(f"more than {max_rows} rows")
            out.append({mapping[k]: (v or "").strip() for k, v in row.items() if k is not None})
    except csv.Error as exc:  # e.g. a cell over the csv module's size limit
        raise MalformedCsvError(str(exc)) from exc
    return out, [mapping[h] for h in headers]


def _parse(
    text: str,
    max_rows: int,
    required: tuple[str, ...],
    row_fn: Callable[[dict[str, str], int, Parsed], None],
) -> Parsed:
    rows, headers = _read(text, max_rows)
    result = Parsed(total=len(rows))
    missing = [name for name in required if name not in headers]
    if missing:
        result.errors.append(RowError(0, ",".join(missing), "missing column"))
        return result
    for index, row in enumerate(rows, start=1):
        result.raw_rows[index] = row
        row_fn(row, index, result)
    return result


def parse_members(text: str) -> Parsed:
    """name, mobile or email, employee_code, department. Duplicates (mobile or code) merge."""
    seen_mobile: dict[str, int] = {}
    seen_code: dict[str, int] = {}

    def handle(row: dict[str, str], index: int, result: Parsed) -> None:
        name = normalize_name(row.get("name", ""))
        mobile = normalize_mobile(row.get("mobile", "")) if row.get("mobile") else None
        email = normalize_email(row.get("email"))
        code = to_latin_digits(row.get("employee_code", "")).strip() or None
        errors = []
        if not valid_name(name):
            errors.append(RowError(index, "name", "invalid name"))
        if row.get("mobile") and mobile is None:
            errors.append(RowError(index, "mobile", "invalid mobile number"))
        if row.get("email") and email is None:
            errors.append(RowError(index, "email", "invalid email"))
        if mobile is None and email is None and not errors:
            errors.append(RowError(index, "mobile", "mobile or email required"))
        if errors:
            result.errors.extend(errors)
            return
        record = {
            "name": name,
            "mobile": mobile,
            "email": email,
            "employee_code": code,
            "department": normalize_text(row.get("department", "")) or None,
        }
        duplicate_of = seen_mobile.get(mobile) if mobile else None
        if duplicate_of is None and code:
            duplicate_of = seen_code.get(code)
        if duplicate_of is not None:
            merged = result.rows[duplicate_of]
            for key, value in record.items():
                merged[key] = merged.get(key) or value
            return
        result.rows.append(record)
        position = len(result.rows) - 1
        if mobile:
            seen_mobile[mobile] = position
        if code:
            seen_code[code] = position

    return _parse(text, MAX_MEMBER_ROWS, ("name",), handle)


def _web_address(url: str) -> bool:
    try:  # the host must parse too, as the job list hands the link on
        return url.startswith(("https://", "http://")) and bool(urlsplit(url).hostname)
    except ValueError:
        return False


_TRUE = {"1", "true", "yes", "بله", "آری", "دارد"}
_FALSE = {"0", "false", "no", "خیر", "ندارد"}
EMPLOYMENT_TYPES = {"full_time", "part_time", "contract", "internship", "remote"}


def parse_jobs(text: str) -> Parsed:
    """title, department, city, employment_type, summary (≤ 600), details_url, resume_required."""

    def handle(row: dict[str, str], index: int, result: Parsed) -> None:
        title = normalize_text(row.get("title", ""))
        summary = normalize_text(row.get("summary", ""))
        flag = row.get("resume_required", "").strip().casefold()
        errors = []
        if not 2 <= len(title) <= 120:
            errors.append(RowError(index, "title", "title must be 2–120 characters"))
        if len(summary) > 600:
            errors.append(RowError(index, "summary", "summary longer than 600 characters"))
        if flag and flag not in _TRUE | _FALSE:
            errors.append(RowError(index, "resume_required", "use yes/no"))
        employment = row.get("employment_type", "").strip() or "full_time"
        if employment not in EMPLOYMENT_TYPES:
            errors.append(RowError(index, "employment_type", "unknown employment type"))
        url = row.get("details_url", "").strip()
        if url and not _web_address(url):
            errors.append(RowError(index, "details_url", "must be an http(s) URL"))
        if errors:
            result.errors.extend(errors)
            return
        result.rows.append(
            {
                "title": title,
                "department": normalize_text(row.get("department", "")) or None,
                "city": normalize_text(row.get("city", "")) or None,
                "employment_type": employment,
                "summary": summary or None,
                "details_url": url or None,
                "resume_required": flag not in _FALSE,
            }
        )

    return _parse(text, MAX_JOB_ROWS, ("title",), handle)


def parse_statuses(text: str) -> Parsed:
    """referral_id or external_ref, stage, optional date."""

    def handle(row: dict[str, str], index: int, result: Parsed) -> None:
        ref = row.get("referral_id", "").strip()
        external = row.get("external_ref", "").strip()
        stage = normalize_text(row.get("stage", ""))
        if not ref and not external:
            result.errors.append(
                RowError(index, "referral_id", "referral_id or external_ref required")
            )
            return
        if not stage:
            result.errors.append(RowError(index, "stage", "stage required"))
            return
        result.rows.append(
            {
                "referral_id": ref or None,
                "external_ref": external or None,
                "stage": stage,
                "date": to_latin_digits(row.get("date", "")).strip() or None,
                "row": index,
            }
        )

    return _parse(text, MAX_STATUS_ROWS, ("stage",), handle)


def error_file(parsed: Parsed, columns: list[str]) -> bytes:
    """The failed rows with an extra ``errors`` column, UTF-8 with BOM for Excel."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(["row", *columns, "errors"])
    by_row: dict[int, list[str]] = {}
    for error in parsed.errors:
        by_row.setdefault(error.row, []).append(f"{error.field}: {error.message}")
    for row_number in sorted(by_row):
        original = parsed.raw_rows.get(row_number, {})
        writer.writerow(
            [row_number, *(original.get(c, "") for c in columns), "; ".join(by_row[row_number])]
        )
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
