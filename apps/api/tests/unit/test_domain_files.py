"""Payroll files, CSV imports and link signatures."""

import io
import zipfile
from datetime import date

import pytest

from moaref_api.domain import csv_import, links
from moaref_api.domain import payroll as files

LINES = files.sample_lines()


def test_payroll_csv_is_deterministic_with_bom_and_latin_digits() -> None:
    mapping = files.Mapping()
    first = files.render(LINES, mapping, "1405-08")
    assert first == files.render(list(reversed(LINES)), mapping, "1405-08")
    assert first.startswith(b"\xef\xbb\xbf")
    text = first.decode("utf-8-sig")
    assert text.splitlines()[0] == "کد پرسنلی,نام,مبلغ,کد قلم,شرح,ماه"
    assert "150000000" in text
    assert files.checksum(first) == files.checksum(files.render(LINES, mapping, "1405-08"))


def test_payroll_total_equals_the_approved_rewards() -> None:
    table = files.rows(LINES, files.Mapping(), "1405-08")
    assert sum(int(row[2]) for row in table[1:]) == sum(line.amount_irr for line in LINES)


def test_toman_and_windows_1256() -> None:
    mapping = files.Mapping(encoding=files.Encoding.WINDOWS_1256, amount_unit=files.AmountUnit.IRT)
    content = files.render(LINES, mapping, "1405-08")
    decoded = content.decode("cp1256")
    assert "15000000" in decoded
    assert "علي رضايي" in decoded  # Persian yeh written as the Arabic form cp1256 has
    assert "?" not in decoded
    assert not content.startswith(b"\xef\xbb\xbf")


def test_xlsx_is_byte_for_byte_stable_and_readable() -> None:
    mapping = files.Mapping(format=files.FileFormat.XLSX)
    first = files.render(LINES, mapping, "1405-08")
    assert first == files.render(LINES, mapping, "1405-08")
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert "xl/worksheets/sheet1.xml" in archive.namelist()
        assert all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in archive.infolist())
    rows = files.read_xlsx_rows(first)
    assert rows[0][0] == "کد پرسنلی"
    assert rows[1][2] == "150000000"


def test_custom_columns_and_jalali_dates() -> None:
    mapping = files.Mapping(
        columns=(
            files.Column(files.Source.REWARD_ID, "id"),
            files.Column(files.Source.HIRE_DATE, "start"),
        ),
        date_format="jalali",
    )
    table = files.rows(LINES[:1], mapping, "1405-08")
    assert table == [["id", "start"], ["rwd_sample1", "1405/08/01"]]
    assert files.period_of(date(2026, 10, 23)) == "1405-08"
    assert files.period_label("1405-08") == "آبان 1405"


MEMBERS_CSV = (
    "نام,موبایل,ایمیل,کد پرسنلی,واحد\n"
    "رضا کریمی,۰۹۱۲۰۰۰۰۰۰۵,,1001,فروش\n"
    "رضا کریمی,+98 912 000 0005,reza@example.com,,فروش\n"
    "x,123,,1003,فنی\n"
    "علی رضایی,,ali@example.com,1004,فنی\n"
)


def test_member_csv() -> None:
    # Core reads uploads out as UTF-8, whatever Excel saved them in (the integration tests cover it)
    parsed = csv_import.parse_members(MEMBERS_CSV)
    assert parsed.total == 4
    assert [r["name"] for r in parsed.rows] == ["رضا کریمی", "علی رضایی"]
    assert parsed.rows[0]["email"] == "reza@example.com"  # duplicate rows merge
    assert {(e.row, e.field) for e in parsed.errors} == {(3, "name"), (3, "mobile")}
    report = csv_import.error_file(parsed, ["name", "mobile"]).decode("utf-8-sig")
    assert report.splitlines()[0] == "row,name,mobile,errors"
    assert report.splitlines()[1].startswith("3,x,123,")


def test_job_and_status_csv() -> None:
    jobs = csv_import.parse_jobs("عنوان,شهر,نوع همکاری\nانباردار,تهران,full_time\n,تهران,\n")
    assert [j["title"] for j in jobs.rows] == ["انباردار"]
    assert jobs.errors
    linked = csv_import.parse_jobs(
        "عنوان,لینک\nانباردار,http://[::1\nحسابدار,https://jobs.example.com/2\n"
    )
    assert [(e.row, e.field) for e in linked.errors] == [(1, "details_url")]  # no host parses
    assert [j["details_url"] for j in linked.rows] == ["https://jobs.example.com/2"]
    statuses = csv_import.parse_statuses(
        "referral_id,stage,date\nref_1,Interview,2026-10-01\n,x,\n"
    )
    assert statuses.rows[0]["stage"] == "Interview"
    assert statuses.errors[0].row == 2


def test_too_many_rows() -> None:
    text = "عنوان,mobile\n" + "علی,09120000000\n" * (csv_import.MAX_JOB_ROWS + 1)
    with pytest.raises(csv_import.TooManyRowsError):
        csv_import.parse_jobs(text)


def test_old_mac_line_ends_and_malformed_files() -> None:
    jobs = csv_import.parse_jobs("عنوان,شهر\rانباردار,تهران\r")
    assert [j["city"] for j in jobs.rows] == ["تهران"]
    huge = 'عنوان\n"' + "x" * 200_000 + '"\n'  # a cell over the csv field limit
    with pytest.raises(csv_import.MalformedCsvError):  # a ValueError: the import job fails
        csv_import.parse_jobs(huge)


def test_webhook_signature_round_trip_and_window() -> None:
    body = b'{"stage":"interview"}'
    header = links.sign("s3cret", body, timestamp=1_700_000_000)
    assert links.verify("s3cret", header, body, now=1_700_000_100)
    assert not links.verify("s3cret", header, body, now=1_700_000_400)  # older than 5 minutes
    assert not links.verify("other", header, body, now=1_700_000_100)
    assert not links.verify("s3cret", header, body + b" ", now=1_700_000_100)
    assert not links.verify("s3cret", None, body)
    assert not links.verify("s3cret", "t=abc,v1=00", body)
    assert not links.verify("s3cret", "t=1700000000,v1=é", body, now=1_700_000_100)


@pytest.mark.parametrize(
    "agent",
    [
        "TelegramBot (like TwitterBot)",
        "WhatsApp/2.23.20.0 A",
        "Mozilla/5.0 (compatible; BaleBot/1.0)",
        "facebookexternalhit/1.1",
        None,
    ],
)
def test_link_previews_are_not_clicks(agent: str | None) -> None:
    assert links.is_preview(agent)


def test_real_browsers_and_prefetch() -> None:
    browser = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
    assert not links.is_preview(browser)
    assert links.ua_class(browser) == "mobile"
    assert links.is_preview(browser, {"Sec-Purpose": "prefetch;prerender"})
    assert links.is_preview(browser, method="HEAD")
    day = date(2026, 10, 22)
    assert links.visitor_hash(b"k", "1.2.3.4", browser, day) != links.visitor_hash(
        b"k", "1.2.3.4", browser, date(2026, 10, 23)
    )
    assert links.CODE_PATTERN.match(links.new_code())
