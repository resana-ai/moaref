"""What Moaref logs and maps from Core's error answers (pure)."""

import httpx

from moaref_api.platform.http import _problem_code


def test_core_problem_codes_are_read_without_their_detail() -> None:
    answer = httpx.Response(
        403,
        json={"code": "CORE_ORG_NOT_INSTALLED", "detail": "org_1 has not installed moaref"},
    )
    assert _problem_code(answer) == "CORE_ORG_NOT_INSTALLED"


def test_validation_errors_name_fields_not_values() -> None:
    answer = httpx.Response(
        422,
        json={"detail": [{"loc": ["header", "Idempotency-Key"], "msg": "x", "input": "secret"}]},
    )
    assert _problem_code(answer) == "invalid:header.Idempotency-Key"


def test_answers_without_a_problem_have_no_code() -> None:
    assert _problem_code(None) is None
    assert _problem_code(httpx.Response(502, text="<html>bad gateway</html>")) is None
    assert _problem_code(httpx.Response(500, json=["not", "an", "object"])) is None
