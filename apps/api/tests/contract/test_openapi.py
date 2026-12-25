"""Contract: the OpenAPI document is valid 3.1 and documented; Schemathesis loads it.

Schemathesis also fuzzes the running stack in CI (the e2e job).
"""

from typing import Any

import pytest
from fastapi import FastAPI

pytestmark = pytest.mark.contract


@pytest.fixture(scope="module")
def app() -> FastAPI:
    from moaref_api.main import create_app

    return create_app()  # the document only: nothing here calls Core


@pytest.fixture
def schema(app: FastAPI) -> dict[str, Any]:
    document: dict[str, Any] = app.openapi()
    return document


def test_openapi_is_3_1_with_versioned_paths(schema: dict[str, Any]) -> None:
    assert schema["openapi"].startswith("3.1")
    assert all(path.startswith("/v1/") for path in schema["paths"])
    assert "/mcp" not in schema["paths"]


def test_every_operation_has_a_tag_and_summary_or_description(schema: dict[str, Any]) -> None:
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            assert op.get("tags"), f"{method.upper()} {path} has no tag"
            assert op.get("summary") or op.get("description"), (
                f"{method.upper()} {path} is undocumented"
            )


def test_schemathesis_validates_the_schema(app: FastAPI) -> None:
    import schemathesis

    loaded = schemathesis.openapi.from_dict(app.openapi())
    assert len(list(loaded.get_all_operations())) >= 1


def test_errors_are_documented_as_problems(schema: dict[str, Any]) -> None:
    ids = [op["operationId"] for path in schema["paths"].values() for op in path.values()]
    assert len(ids) == len(set(ids)), "operationIds must be unique (function names)"
    for path in schema["paths"].values():
        for operation in path.values():
            for status, response in operation["responses"].items():
                if status.startswith(("4", "5")):
                    assert list(response["content"]) == ["application/problem+json"], status
    assert "HTTPValidationError" not in schema["components"]["schemas"]


def test_statuses_routes_answer_with_are_documented(schema: dict[str, Any]) -> None:
    paths = schema["paths"]
    token_routes = [p for p in paths if p.startswith("/v1/public/")] + ["/v1/members/join"]
    for path in token_routes:  # 410 link-expired for an unknown, expired or used code or token
        for method, operation in paths[path].items():
            assert "410" in operation["responses"], f"{method.upper()} {path}"
    for action in ("confirm-employment", "approve", "reject", "void"):  # optional If-Match
        assert "412" in paths[f"/v1/rewards/{{reward_id}}/{action}"]["post"]["responses"], action
