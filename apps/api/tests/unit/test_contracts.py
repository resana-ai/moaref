"""README §7 contracts implemented once: cursors, ETags, problem titles, settings guards, and the
bounds of request values (dates, Jalali months, money, partial updates)."""

import base64
import json
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError

from moaref_api.concurrency import check_if_match, etag
from moaref_api.errors import Problem, install_problem_handlers
from moaref_api.i18n import register_titles
from moaref_api.pagination import decode_cursor, encode_cursor
from moaref_api.schemas.common import JalaliMonth, PlausibleDate, PlausibleDatetime
from moaref_api.services.common import changes
from moaref_api.settings import Settings
from moaref_common.money import MAX_RIALS, Money, MoneyIn

# naive bounds, as hypothesis wants them; the zone comes from `timezones` (UTC)
FIRST, LAST = datetime(1900, 1, 1), datetime(2100, 12, 31)  # noqa: DTZ001


@given(
    created_at=st.datetimes(FIRST, LAST, timezones=st.just(UTC)),
    row_id=st.text(alphabet="0123456789ABCDEFGHJKMNPQRSTVWXYZ", min_size=26, max_size=26),
)
def test_cursor_round_trip(created_at: datetime, row_id: str) -> None:
    assert decode_cursor(encode_cursor(created_at, row_id)) == (created_at, row_id)


def _cursor(raw: list[str]) -> str:
    return base64.urlsafe_b64encode(json.dumps(raw).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "not-a-cursor!!",
        # well-formed, but not what a page could end on: PostgreSQL would fail on each
        _cursor(["0001-01-01T00:00:00+14:00", "ref_1"]),
        _cursor(["2026-10-22T10:00:00", "ref_1"]),
        _cursor(["2026-10-22T10:00:00Z", "ref\u0000"]),
    ],
)
def test_bad_cursor_is_a_400_problem(cursor: str) -> None:
    with pytest.raises(Problem) as exc:
        decode_cursor(cursor)
    assert exc.value.status == 400
    assert exc.value.slug == "invalid-cursor"


def test_if_match() -> None:
    assert etag(3) == '"3"'
    check_if_match('"3"', 3)
    check_if_match('W/"3", "4"', 4)
    check_if_match("*", 9)
    with pytest.raises(Problem) as stale:
        check_if_match('"2"', 3)
    assert stale.value.status == 412
    assert stale.value.extra == {"current_version": 3}
    with pytest.raises(Problem) as missing:
        check_if_match(None, 3)
    assert missing.value.status == 428


def _problem_app() -> FastAPI:
    app = FastAPI()
    install_problem_handlers(app)
    register_titles({"duplicate-thing": {"fa": "تکراری است", "en": "Duplicate"}})

    @app.get("/boom")
    async def boom() -> None:
        raise Problem(
            409, "duplicate-thing", "Duplicate", detail="seen before", first_seen="2026-10-01"
        )

    @app.get("/typed/{n}")
    async def typed(n: int) -> dict[str, int]:
        return {"n": n}

    return app


def test_problem_details_are_rfc9457_and_translated() -> None:
    client = TestClient(_problem_app())
    fa = client.get("/boom")
    assert fa.status_code == 409
    assert fa.headers["content-type"] == "application/problem+json"
    body = fa.json()
    assert body["type"] == "https://moaref.resana.ai/problems/duplicate-thing"
    assert body["code"] == "duplicate_thing"
    assert body["title"] == "تکراری است"
    assert body["first_seen"] == "2026-10-01"
    assert "trace_id" in body
    assert client.get("/boom", headers={"Accept-Language": "en-US"}).json()["title"] == "Duplicate"
    invalid = client.get("/typed/abc").json()
    assert invalid["status"] == 422
    assert invalid["errors"][0]["loc"] == ["path", "n"]
    missing = client.get("/nope")
    assert missing.status_code == 404
    assert missing.json()["type"].endswith("/not-found")


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "database_url": "postgresql+asyncpg://u:p@db/x",
        "oidc_issuer": "https://id.resana.ai",
        "oidc_jwks_url": "https://id.resana.ai/jwks",
        "secret_key": "x" * 40,
        "platform_token_url": "http://core:8000/oauth/token",
        "platform_client_secret": "a-synthetic-service-value",
    }
    return Settings(**(base | overrides))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("platform_token_url", None),
        ("platform_client_id", " "),
        ("platform_client_secret", " "),
        ("mcp_allowed_hosts", []),
    ],
)
def test_missing_core_configuration_is_rejected(field: str, value: Any) -> None:
    with pytest.raises(ValidationError, match=field):
        _settings(
            env="prod",
            redis_url="redis://v:6379/0",
            kafka_bootstrap="k:9092",
            internal_token="i" * 40,
            **{field: value},
        )


def test_settings_refuse_unsafe_production_config() -> None:
    with pytest.raises(ValidationError, match="redis_url"):
        _settings(env="prod")
    with pytest.raises(ValidationError, match="secret_key"):
        _settings(
            env="prod", redis_url="redis://v:6379/0", kafka_bootstrap="k:9092", secret_key="short"
        )
    with pytest.raises(ValidationError, match="internal_token"):
        _settings(env="prod", redis_url="redis://v:6379/0", kafka_bootstrap="k:9092")
    with pytest.raises(ValidationError, match="rate_limits"):
        _settings(
            env="prod",
            redis_url="redis://v:6379/0",
            kafka_bootstrap="k:9092",
            internal_token="i" * 40,
            rate_limits=False,
        )
    ok = _settings(
        env="prod",
        redis_url="redis://v:6379/0",
        kafka_bootstrap="k:9092",
        internal_token="i" * 40,
    )
    assert ok.secret_bytes == b"x" * 40
    assert ok.rate_limits


class _Dates(BaseModel):
    day: PlausibleDate | None = None
    at: PlausibleDatetime | None = None
    month: JalaliMonth | None = None


def _error(**body: Any) -> str:
    with pytest.raises(ValidationError) as exc:
        _Dates.model_validate(body)
    return str(exc.value.errors()[0]["type"])


def test_request_dates_stay_between_1900_and_2100() -> None:
    ok = _Dates.model_validate(
        {"day": "1900-01-01", "at": "2100-12-31T23:59:59+03:30", "month": "1405-08"}
    )
    assert ok.day == date(1900, 1, 1)
    assert _error(day="0001-01-01") == "date_out_of_range"
    assert _error(day="2101-01-01") == "date_out_of_range"
    assert _error(at="9999-12-31T23:59:59Z") == "date_out_of_range"
    assert _error(at="2026-10-22T10:00:00") == "timezone_aware"  # compared with aware times
    assert _error(month="1405-13") == "string_pattern_mismatch"
    assert _error(month="۱۴۰۵-۰۸") == "string_pattern_mismatch"
    for month in ("0000-01", "1278-10", "1479-10", "9999-12"):
        assert _error(month=month) == "date_out_of_range", month
    assert _Dates.model_validate({"month": "1278-11"}).month == "1278-11"


def test_money_a_client_sends_fits_in_bigint() -> None:
    assert MoneyIn(amount=MAX_RIALS).amount == MAX_RIALS
    with pytest.raises(ValidationError):
        MoneyIn(amount=MAX_RIALS + 1)
    assert Money(amount=MAX_RIALS * 5_000).amount  # totals the API computes are not capped


def test_null_in_a_partial_update_clears_only_what_may_be_empty() -> None:
    class Patch(BaseModel):
        name: str | None = None
        note: str | None = None
        days: int | None = None
        left_out: int | None = None

    patch = Patch.model_validate({"name": None, "note": None, "days": 5})
    assert changes(patch, frozenset({"note"})) == {"note": None, "days": 5}
