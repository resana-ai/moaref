"""Text PostgreSQL cannot store is refused before a handler runs; anything else passes as sent."""

from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from moaref_api.errors import ValidationIssue, install_problem_handlers
from moaref_api.textguard import MAX_ISSUES, TextGuard, json_issues, unstorable


def _app() -> FastAPI:
    app = FastAPI()
    install_problem_handlers(app)
    app.add_middleware(TextGuard)

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, str]:
        return {"body": (await request.body()).decode("utf-8", "replace")}

    @app.get("/things/{name}")
    async def thing(name: str, q: str | None = None) -> dict[str, str | None]:
        return {"name": name, "q": q}

    return app


client = TestClient(_app())


def _refused(response: Any) -> list[tuple[list[Any], str]]:
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    problem = response.json()
    assert problem["code"] == "validation_error"
    issues = [ValidationIssue.model_validate(issue) for issue in problem["errors"]]
    return [(issue.loc, issue.type) for issue in issues]


@pytest.mark.parametrize(
    ("body", "issues"),
    [
        ('{"note": "a\\u0000b"}', [(["body", "note"], "null_character")]),
        ('{"tags": ["ok", "\\ud800"]}', [(["body", "tags", 1], "unpaired_surrogate")]),
        (
            '{"x": {"k\\u0000": 1}, "y": "\\udfff"}',
            [(["body", "x", "k\\u0000"], "null_character"), (["body", "y"], "unpaired_surrogate")],
        ),
        ('[{"deep": [["\\u0000"]]}]', [(["body", 0, "deep", 0, 0], "null_character")]),
    ],
)
def test_unstorable_json_is_a_validation_problem(
    body: str, issues: list[tuple[list[Any], str]]
) -> None:
    response = client.post("/echo", content=body, headers={"Content-Type": "application/json"})
    assert _refused(response) == issues


def test_json_suffix_types_are_checked_too() -> None:
    response = client.post(
        "/echo",
        content='{"name": "\\u0000"}',
        headers={"Content-Type": "application/merge-patch+json; charset=utf-8"},
    )
    assert _refused(response) == [(["body", "name"], "null_character")]


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        ('{"name": "رضا \\ud83d\\ude00", "n": [1, null, true]}', "application/json"),
        ('{"name": "unterminated', "application/json"),  # malformed: the route decides
        ("name\x00,mobile\r\nرضا,0912\r\n", "text/csv"),  # not JSON: never parsed
    ],
)
def test_other_bodies_reach_the_route_unchanged(body: str, content_type: str) -> None:
    response = client.post("/echo", content=body.encode(), headers={"Content-Type": content_type})
    assert response.status_code == 200
    assert response.json() == {"body": body}


def test_nul_in_the_path_or_query_is_a_validation_problem() -> None:
    assert _refused(client.get("/things/a%00b")) == [(["path"], "null_character")]
    assert _refused(client.get("/things/a", params={"q": "x\x00"})) == [
        (["query", "q"], "null_character")
    ]
    assert _refused(client.get("/things/a?%00=1")) == [(["query", "\\u0000"], "null_character")]
    assert client.get("/things/a", params={"q": "سلام"}).json() == {"name": "a", "q": "سلام"}


def test_issues_are_capped_and_named() -> None:
    assert len(json_issues(["\x00"] * (MAX_ISSUES + 5))) == MAX_ISSUES
    assert unstorable("سلام 😀") is None
    assert unstorable("a\x00") == "null_character"
    assert unstorable("\udc80") == "unpaired_surrogate"
