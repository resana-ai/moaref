"""The tools that follow a page action: the caller's right, another organisation's record, a yes
before a change, and what an answer holds. The routes are a stand-in here; their own rules are
tested with the routes."""

import inspect
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from moaref_api.mcp import ToolDeps, ToolError, arrived, tools
from moaref_api.mcp import actions as page_actions
from moaref_api.mcp.actions import PATH_PART, api_routes, person_step, run_action
from moaref_api.mcp.catalog import ACTIONS, STEPS
from moaref_api.platform.models import PolicyCheck
from moaref_api.security import Principal

pytestmark = pytest.mark.anyio
OURS = {"job_1", "cmp_1", "ref_1", "rwd_1", "lnk_1", "prg_1"}


class Moaref:
    """The routes, for records of one organisation, and Core's answers about rights and policy."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any, dict[str, str]]] = []
        self.asked: list[dict[str, Any]] = []
        self.done: list[dict[str, Any]] = []
        self.levels: list[tuple[str, ...]] = []
        self.decision, self.member, self.holds = "approval", True, True
        self.app = FastAPI()
        self.app.add_api_route(
            "/{path:path}", self.answer, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]
        )

    async def answer(self, path: str, request: Request) -> JSONResponse:
        body = await request.json() if await request.body() else None
        self.calls.append((request.method, path, body, dict(request.headers)))
        ids = [part for part in path.split("/") if "_" in part]
        if set(ids) - OURS:
            return JSONResponse({"type": "/problems/not-found", "title": "Not found"}, 404)
        row = {
            "id": ids[-1] if ids else "x",
            "status": "in_review",
            "candidate": {"name": "سینا محمدی", "mobile": "09125550101"},
            "job": {"id": "job_1", "title": "Accountant"},
        }
        return JSONResponse(row, headers={"ETag": '"3"'})

    async def authz_check(self, **_: Any) -> bool:
        return self.member

    async def policy_check(self, **asked: Any) -> PolicyCheck:
        return PolicyCheck(decision=cast(Any, self.decision))

    async def request_approval(self, **asked: Any) -> dict[str, Any]:
        self.asked.append(asked)
        return {"id": "apv_1", "status": "pending"}

    async def record_agent_action(self, **entry: Any) -> None:
        self.done.append(entry)

    def changes(self) -> list[tuple[str, str]]:
        return [(method, path) for method, path, _, _ in self.calls if method != "GET"]

    def deps(self) -> ToolDeps:
        return ToolDeps(sessionmaker=cast(Any, None), platform=cast(Any, self), app=self.app)


@pytest.fixture
def moaref(monkeypatch: pytest.MonkeyPatch) -> Moaref:
    found = Moaref()

    async def caller(ctx: Any, deps: Any) -> Principal:
        return Principal(
            sub="usr_1",
            scopes=frozenset(ctx.scopes),
            org_id="org_1",
            token="tok",
            agent="resana.copilot",
            run_id="run_1",
        )

    async def written(*_: Any, **__: Any) -> None:
        return None

    @asynccontextmanager
    async def session(*_: Any) -> AsyncIterator[None]:
        yield None

    async def actor(_session: Any, _deps: Any, _principal: Any, *levels: str) -> None:
        found.levels.append(levels)
        if not found.holds:
            raise ToolError("forbidden", "Not allowed")

    monkeypatch.setattr(tools, "authenticate", caller)
    monkeypatch.setattr(tools, "record_call", written)
    monkeypatch.setattr(tools, "_actor", actor)
    monkeypatch.setattr(page_actions, "tenant_session", session)
    return found


async def call(moaref: Moaref, name: str, scope: str | None = None, **values: Any) -> Any:
    ctx = cast(Any, SimpleNamespace(scopes=[ACTIONS[name].scope if scope is None else scope]))
    token = arrived.set(values)
    try:
        return await run_action(ACTIONS[name], moaref.deps(), ctx, values)
    finally:
        arrived.reset(token)


async def test_the_right_is_checked_before_any_route(moaref: Moaref) -> None:
    with pytest.raises(ToolError, match="Missing scope"):
        await call(moaref, "update_job", "moaref.jobs:read", job_id="job_1", title="Cashier")
    moaref.holds = False
    with pytest.raises(ToolError, match="Not allowed"):
        await call(moaref, "update_job", job_id="job_1", title="Cashier")
    assert moaref.levels == [("org:recruiter",)]
    moaref.member = False
    with pytest.raises(ToolError):
        await call(moaref, "get_job", job_id="job_1")
    assert moaref.calls == []
    assert moaref.asked == [], "nobody is asked about something the caller may not do"


async def test_a_record_of_another_organisation_is_refused(moaref: Moaref) -> None:
    for name, values in (
        ("get_job", {"job_id": "job_9"}),
        ("update_job", {"job_id": "job_9", "title": "Cashier"}),
        ("change_referral_status", {"referral_id": "ref_9", "status": "in_review"}),
        ("end_campaign", {"campaign_id": "cmp_9", "reason": "Enough people"}),
    ):
        with pytest.raises(ToolError, match="Not found"):
            await call(moaref, name, **values)
    assert moaref.changes() == []
    assert moaref.asked == []


async def test_a_change_waits_and_runs_once_it_is_allowed(moaref: Moaref) -> None:
    values = {"referral_id": "ref_1", "status": "interviewing"}
    held = await call(moaref, "change_referral_status", **values)
    assert held == {"status": "pending_approval", "approval_id": "apv_1"}
    assert moaref.changes() == []
    asked = moaref.asked[0]
    assert {k: asked["payload"][k] for k in values} == values
    assert set(asked["summary"]) == {"fa", "en"}
    moaref.decision = "allow"
    done = await call(moaref, "change_referral_status", **values)
    assert done["status"] == "done"
    assert "سینا" not in str(done)
    assert "0912" not in str(done)
    method, path, body, headers = moaref.calls[-1]
    assert (method, path, body) == (
        "POST",
        "v1/referrals/ref_1/status",
        {"status": "interviewing"},
    )
    assert headers["authorization"] == "Bearer tok"
    assert headers["x-resana-org"] == "org_1"
    assert moaref.done[-1]["action"] == "moaref.change_referral_status"


async def test_a_refused_policy_changes_nothing(moaref: Moaref) -> None:
    moaref.decision = "deny"
    with pytest.raises(ToolError, match="autonomy"):
        await call(moaref, "change_jobs_status", job_ids=["job_1"], action="open", preview=False)
    assert moaref.changes() == []


async def test_an_edit_uses_the_current_version(moaref: Moaref) -> None:
    moaref.decision = "allow"
    await call(moaref, "update_job", job_id="job_1", title="Cashier")
    assert moaref.calls[-1][3]["if-match"] == '"3"'


async def test_a_step_for_a_person_only_gives_the_page(moaref: Moaref) -> None:
    ctx = cast(Any, SimpleNamespace(scopes=["moaref.me:read"]))
    found = await person_step(moaref.deps(), ctx, "decide_or_change_reward", "rwd_1")
    assert found["status"] == "requires_human"
    assert found["page"].endswith("/rewards/rwd_1")
    with pytest.raises(ToolError, match="Not found"):
        await person_step(moaref.deps(), ctx, "decide_or_change_reward", "rwd_9")
    assert moaref.changes() == []


def test_the_decisions_of_a_person_are_not_offered() -> None:
    """A hire starts a reward and a rejection is told to a person; opening a job is asked for."""
    rule = str(page_actions.parameters(ACTIONS["change_referral_status"])["status"][0])
    assert "hired" not in rule
    assert "not_selected" not in rule
    for name in ("create_job", "update_job"):
        assert "status" not in page_actions.parameters(ACTIONS[name])


def test_every_action_can_be_called_and_a_version_can_be_read() -> None:
    routes = api_routes()
    plain = {PATH_PART.sub("{x}", route) for route in routes}
    for action in ACTIONS.values():
        assert action.route in routes, action.name
        assert not action.check or f"GET {action.check}" in routes, action.name
        names = page_actions.parameters(action)
        assert set(PATH_PART.findall(action.page)) <= set(names), action.name
        if "if_match" in inspect.signature(routes[action.route].endpoint).parameters:
            assert "GET " + action.route.split(" ", 1)[1] in routes, action.name
    for _, check in STEPS.values():
        assert not check or f"GET {PATH_PART.sub('{x}', check)}" in plain
