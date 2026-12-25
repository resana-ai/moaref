"""Every action of the pages has a tool or a written reason, and the lists are up to date."""

import asyncio
from pathlib import Path
from typing import Any, cast

import pytest

from moaref_api.mcp import ToolError, build_mcp
from moaref_api.mcp.actions import api_routes, fill, rule_of, shown
from moaref_api.mcp.catalog import ACTIONS
from moaref_api.mcp.coverage import NO_TOOL, OTHER_TOOLS, covered, document
from moaref_api.mcp.rows import Rows
from moaref_api.mcp.tools import CATALOG
from moaref_api.settings import get_settings

ROOT = Path(__file__).resolve().parents[4]
PRIVATE = {"mobile", "email", "candidate", "referrer", "employee_code", "invite", "actor"}


def test_every_action_of_the_pages_has_a_tool_or_a_reason() -> None:
    outside = ("/sync/", "/hooks/")  # what other systems call
    routes = {route for route in api_routes() if not route.split(" ")[1].startswith(outside)}
    tools, reasons = set(covered()), set(NO_TOOL)
    assert routes - tools - reasons == set()
    assert (tools | reasons) - routes == set()
    assert tools & reasons == set()
    assert set(OTHER_TOOLS.values()) <= set(CATALOG)


def test_the_table_is_up_to_date() -> None:
    server, _ = build_mcp(get_settings(), cast(Any, None))
    listed = {t.name: t.description or "" for t in asyncio.run(server.list_tools())}
    assert set(listed) == set(CATALOG)
    assert (ROOT / "docs" / "agent-actions.md").read_text("utf-8") == document(listed)


def test_every_change_says_what_it_asks_and_no_action_shows_private_fields() -> None:
    for action in ACTIONS.values():
        private = PRIVATE - {"email"} if "by_channel" in action.keep else PRIVATE  # a count
        assert not private & set(action.keep), action.name
        assert (action.kind != "read") == all(action.asks), action.name
        assert action.keep, action.name


def test_an_action_has_the_rule_of_its_route() -> None:
    for action in ACTIONS.values():
        rule = rule_of(api_routes()[action.route])
        assert rule["scope"] == action.scope, action.name
        assert rule["levels"], action.name
        assert not rule["human_only"], f"{action.name} is a person's own step"


def test_an_id_cannot_change_the_address_and_answers_are_cleaned() -> None:
    for wrong in ("../offers", "..", "a/b", "a?x=1", "", None):
        with pytest.raises(ToolError):
            fill("/jobs/{job_id}", {"job_id": wrong})
    rows = {"mobile": "1", "text": "Call 09121112233", "items": [{"text": "x", "email": "y"}] * 30}
    view = Rows(21, 20)
    assert shown(rows, view, frozenset({"items"})) == {"items": [{}] * 10}
    assert view.told() == {"rows_shown": {"items": "21 to 30 of 30"}}
    view = Rows(None, 20)
    assert shown(rows, view, frozenset({"text", "items"})) == {
        "text": "Call [phone]",
        "items": [{"text": "x"}] * 20,
    }
    assert view.told()["rows_shown"] == {"items": "1 to 20 of 30"}
    assert "rows_from=21" in view.told()["more"]
