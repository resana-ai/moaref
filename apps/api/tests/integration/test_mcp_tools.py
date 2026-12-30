"""The MCP tools beside the first five, against the real Resana Core: what an employee asks about
their own referrals and rewards, what HR reads and plans, and the tools that change something or
reach people, which wait for a person when an agent calls them (Core's policy gate and approvals).
Same scopes and roles as REST; never a candidate's name, contact or résumé for HR.

The browser companion's input of ``refer_candidate`` (a person found on a web page,
``link_to_send``) needs ``MOAREF_COMPANION_TOOLS``. Sharing on a member's own LinkedIn needs an
integrations hub Core v2 does not have, and the company's channels need a channel connection a
person makes at Core with a real bot, so those answer ``service-not-connected`` here.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from moaref_api.db import system_session, tenant_session
from moaref_api.mcp import Authority
from moaref_api.mcp.catalog import ACTIONS
from moaref_api.mcp.tools import CATALOG
from moaref_api.models.member import Member
from moaref_api.models.ops import Activity
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.security import decode_token, principal_from_claims
from moaref_api.services.common import now, today_tehran
from moaref_api.settings import get_settings

from .helpers import (
    REWARD,
    apply_via_link,
    core_api,
    decide,
    drain,
    join_member,
    let_agent,
    make_job,
    make_program,
    mcp_call,
    rpc,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox
EVERYTHING = frozenset(scope for _, scope in CATALOG.values())
ME = frozenset({"moaref.me:read", "moaref.me:write"})


class Agent:
    """An MCP client acting for one person; ``act`` switches who and with which scopes. A call is
    made as them and leaves the test's REST identity as it was. ``agent=True`` makes it a
    dynamically registered agent client the person consented to (Core's gate applies to it)."""

    def __init__(self, client: AsyncClient, as_user: AsUser, caller: Any) -> None:
        self.client, self.as_user, self.caller = client, as_user, caller
        self.act("usr_admin")

    def act(self, sub: str, *, scope: frozenset[str] | None = None, agent: bool = False) -> None:
        self.sub, self.scopes, self.agent = sub, scope or EVERYTHING, agent

    async def call(self, tool: str, /, **arguments: Any) -> dict[str, Any]:
        saved = (self.caller.token, self.caller.org)
        self.as_user(self.sub, scopes=self.scopes, agent="mcp" if self.agent else None)
        try:
            return await mcp_call(self.client, tool, arguments)
        finally:
            self.caller.token, self.caller.org = saved

    async def ok(self, tool: str, /, **arguments: Any) -> dict[str, Any]:
        result = await self.call(tool, **arguments)
        assert not result.get("isError"), result
        data: dict[str, Any] = result["structuredContent"]
        return data

    async def refused(self, tool: str, /, **arguments: Any) -> str:
        result = await self.call(tool, **arguments)
        assert result.get("isError"), result
        return str(result["content"][0]["text"])


@pytest.fixture
def agent(client: AsyncClient, as_user: AsUser, caller: Any) -> Agent:
    return Agent(client, as_user, caller)


@pytest.fixture
def companion(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The browser companion's input of ``refer_candidate`` on; request it before ``app``."""
    monkeypatch.setenv("MOAREF_COMPANION_TOOLS", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def members_join(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """People of the organisation join the referral program on first use; before ``app``."""
    monkeypatch.setenv("MOAREF_ORG_MEMBERS_JOIN", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _agent_id(people: Any, key: str) -> str:
    """The agent the person connected (a dynamically registered MCP client), as Core names it."""
    token = await asyncio.to_thread(
        people.core.token, people.person(key), "openid profile moaref.me:read", agent=True
    )
    named = principal_from_claims(await decode_token(token), token, None).agent
    assert named is not None
    return named


async def _hired_referral(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, Any]]:
    """A program, a job, a member whose link brought a candidate who was hired."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    link = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()
    referral_id = (await apply_via_link(client, as_user, link["code"], channel="bale"))[
        "referral_id"
    ]
    as_user("usr_admin")
    for target in ("in_review", "interviewing"):
        moved = await client.post(f"/v1/referrals/{referral_id}/status", json={"status": target})
        assert moved.status_code == 200, moved.text
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": today_tehran().isoformat()},
    )
    assert hired.status_code == 200, hired.text
    return program, job, referral_id, hired.json()["reward"]


async def _activity(app: FastAPI, people: Any, action: str) -> list[Activity]:
    async with tenant_session(app.state.sessionmaker, people.org("org_test")) as session:
        rows = await session.scalars(
            select(Activity).where(Activity.action == action).order_by(Activity.at)
        )
        return list(rows.all())


async def test_every_tool_is_declared_with_its_class_scope_and_answer(
    client: AsyncClient, as_user: AsUser
) -> None:
    """The manifest covers both named tools and the actions generated from product pages."""
    as_user("usr_admin", scopes=frozenset({"moaref.referrals:read"}))
    tools = {tool["name"]: tool for tool in (await rpc(client, "tools/list"))["tools"]}
    assert set(tools) == set(CATALOG)
    assert len(CATALOG) == 58
    assert set(ACTIONS) <= set(CATALOG)
    assert {
        "list_referable_jobs",
        "refer_candidate",
        "get_my_referrals",
        "get_share_link",
        "list_referrals",
    } <= set(CATALOG)
    outward = {name for name, (authority, _) in CATALOG.items() if authority is Authority.OUTWARD}
    assert outward == {
        "refer_candidate",
        "announce_campaign",
        "share_job",
        "change_jobs_status",
        "end_campaign",
        "change_referral_status",
        "resend_referral",
    }
    writes = {name for name, (authority, _) in CATALOG.items() if authority is Authority.WRITE}
    assert writes == {
        "get_share_link",
        "cancel_my_referral",
        "add_referral_note",
        "assign_reviewer",
        "create_campaign",
        "add_suggested_jobs",
        "create_job",
        "update_job",
        "update_campaign",
        "set_my_relationship",
        "set_my_preferences",
        "undo_referral_status",
        "set_monthly_hires",
    }
    assert Authority.CRITICAL not in {authority for authority, _ in CATALOG.values()}
    for name, (authority, scope) in CATALOG.items():
        tool = tools[name]
        assert f"Authority class: {authority} (scope {scope})" in tool["description"]
        assert tool["annotations"]["readOnlyHint"] is (authority is Authority.READ), name
        assert tool["outputSchema"]["type"] == "object", name
        assert tool["title"], name
    # Handwritten actions declare status. Page actions return an object whose actual
    # status is checked when each registered route is exercised in test_every_tool.
    for name in (writes | outward) - set(ACTIONS):
        assert "status" in tools[name]["outputSchema"]["required"], name
    for name in (writes | outward) & set(ACTIONS):
        assert tools[name]["outputSchema"]["type"] == "object", name
    # without the companion's input the contract is strict: the candidate's phone and the
    # relationship are required
    assert set(tools["refer_candidate"]["inputSchema"]["required"]) == {
        "job_id",
        "candidate_name",
        "candidate_mobile",
        "relationship",
    }


async def test_an_employee_follows_their_own_referrals_rewards_and_links(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent
) -> None:
    program, job, referral_id, reward = await _hired_referral(app, client, as_user)
    agent.act("usr_member", scope=ME | {"moaref.programs:read"})

    timeline = await agent.ok("get_referral_timeline", referral_id=referral_id)
    assert timeline["referral_id"] == referral_id
    assert timeline["job_title"] == "برنامه‌نویس اندروید"
    assert timeline["coarse_status"] == "hired"
    assert timeline["reward"]["status"] == "pending_probation"
    assert timeline["timeline"]
    assert all(isinstance(step.get("at"), str) for step in timeline["timeline"])
    assert timeline["can_cancel"] is False
    assert "not-found" in await agent.refused("get_referral_timeline", referral_id="ref_missing")
    assert "invalid-transition" in await agent.refused(
        "cancel_my_referral", referral_id=referral_id
    )

    mine = await agent.ok("get_my_rewards")
    assert [r["id"] for r in mine["rewards"]] == [reward["id"]]
    assert mine["rewards"][0]["amount"] == {"amount": REWARD, "currency": "IRR"}
    assert mine["points_total"] > 0
    board = await agent.ok("get_leaderboard", period="all")
    assert board["period"] == "all"
    assert board["my_points"] == mine["points_total"]
    assert all("candidate" not in json.dumps(row) for row in board["rows"])

    links = await agent.ok("list_my_share_links")
    [link] = links["items"]
    assert link["job_id"] == job["id"]
    assert link["revoked"] is False
    assert link["stats"]["referrals"] == 1
    programs = await agent.ok("list_programs")
    assert [p["program_id"] for p in programs["items"]] == [program["id"]]
    assert programs["items"][0]["open_jobs"] == 1
    assert programs["items"][0]["status"] == "active"

    serialized = json.dumps([timeline, mine, board, links], ensure_ascii=False)
    for secret in ("+989123456789", "09123456789", "resume"):
        assert secret not in serialized

    as_user("usr_member")
    direct = await client.post(
        "/v1/me/referrals",
        json={
            "job_id": job["id"],
            "candidate": {"name": "ندا شریفی", "mobile": "09121110022"},
            "relationship": "friend",
        },
    )
    assert direct.status_code == 202, direct.text
    pending = (await agent.ok("get_my_referrals", status="pending_candidate"))["items"]
    assert len(pending) == 1
    cancelled = await agent.ok("cancel_my_referral", referral_id=pending[0]["referral_id"])
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancelled"] is True
    assert (await agent.ok("get_my_referrals", status="pending_candidate"))["items"] == []

    agent.act("usr_member2", scope=ME)
    assert "member-inactive" in await agent.refused("get_my_rewards")
    agent.act("usr_member", scope=frozenset({"moaref.me:read"}))
    assert "insufficient-scope" in await agent.refused(
        "cancel_my_referral", referral_id=referral_id
    )
    for tool in ("list_rewards", "list_appeals", "get_sync_health", "get_referral_report"):
        assert "insufficient-scope" in await agent.refused(tool), tool


async def test_hr_reads_reports_rewards_and_sync_and_keeps_notes(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent
) -> None:
    program, job, referral_id, reward = await _hired_referral(app, client, as_user)

    waiting_pay = await agent.ok("list_rewards")
    [row] = waiting_pay["items"]
    assert row["reward_id"] == reward["id"]
    assert row["status"] == "pending_probation"
    assert row["amount"] == {"amount": REWARD, "currency": "IRR", "in_words": "۱۵ میلیون تومان"}
    assert row["job_title"] == "برنامه‌نویس اندروید"
    assert row["employment_confirmed"] is False
    assert row["on_hold"] is True
    assert row["hold_reason"] == "relationship_missing"
    assert row["web_url"].endswith(f"/rewards/{reward['id']}")
    as_user("usr_member")
    declared = await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "former_colleague"}
    )
    assert declared.status_code == 200, declared.text
    as_user("usr_admin")
    [released] = (await agent.ok("list_rewards", on_hold=False))["items"]
    assert released["hold_reason"] is None
    before = await agent.ok("get_referral_report")
    assert before["name"] == "overview"
    assert before["hires"] == 1
    assert before["reward_cost"]["amount"] == 0
    assert before["cost_per_hire"] is None

    current = await client.get(f"/v1/rewards/{reward['id']}")
    amended = await client.patch(
        f"/v1/rewards/{reward['id']}",
        json={"eligible_at": (today_tehran() - timedelta(days=1)).isoformat(), "reason": "قرارداد"},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert amended.status_code == 200, amended.text
    confirmed = await client.post(f"/v1/rewards/{reward['id']}/confirm-employment", json={})
    assert confirmed.status_code == 200, confirmed.text
    as_user("usr_approver")
    approved = await client.post(f"/v1/rewards/{reward['id']}/approve", json={"note": "تأیید شد"})
    assert approved.status_code == 200, approved.text
    as_user("usr_member")
    appeal = await client.post(
        "/v1/me/appeals",
        json={
            "subject": "reward_amount",
            "reward_id": reward["id"],
            "body": "پاداش من کمتر از قانون برنامه است",
        },
    )
    assert appeal.status_code == 201, appeal.text
    as_user("usr_admin")
    connection = await client.post(
        "/v1/ats-connections",
        json={"name": "ATS", "kind": "webhook", "endpoint": "https://ats.example.com/moaref"},
    )
    assert connection.status_code == 201, connection.text

    overview = await agent.ok("get_referral_report")
    assert overview["reward_cost"]["amount"] == REWARD
    assert overview["cost_per_hire"]["amount"] == REWARD
    funnel = await agent.ok("get_referral_report", name="funnel", job_id=job["id"])
    assert funnel["name"] == "funnel"
    assert funnel["steps"]
    assert sum(funnel["by_mode"].values()) == 1
    members = await agent.ok("get_referral_report", name="members")
    assert members["name"] == "members"
    assert isinstance(members["rows"], list)
    assert members["hidden_groups"] >= 1
    money = await agent.ok(
        "get_referral_report",
        name="rewards",
        from_date=(today_tehran() - timedelta(days=5)).isoformat(),
        to_date=today_tehran().isoformat(),
    )
    assert money["from"] < money["to"]
    assert money["counts"] == {"approved": 1}
    assert money["by_status"]["approved"]["amount"] == REWARD
    channels = await agent.ok("get_referral_report", name="channels")
    assert "bale" in json.dumps(channels)
    assert (await agent.ok("get_referral_report", name="campaigns"))["items"] == []
    assert "validation-error" in await agent.refused("get_referral_report", from_date="yesterday")
    assert "validation-error" in await agent.refused(
        "get_referral_report", from_date="2026-05-01", to_date="2026-04-01"
    )

    rewards = await agent.ok("list_rewards", status="approved")
    [row] = rewards["items"]
    assert row["employment_confirmed"] is True
    assert row["on_hold"] is True
    assert row["hold_reason"] == "open_appeal"
    assert (await agent.ok("list_rewards", status="paid"))["items"] == []
    assert len((await agent.ok("list_rewards", on_hold=True))["items"]) == 1
    assert (await agent.ok("list_rewards", on_hold=False, program_id=program["id"]))["items"] == []
    assert (await agent.ok("list_rewards", due_before="2020-01-01"))["items"] == []
    assert (
        len((await agent.ok("list_rewards", due_before=today_tehran().isoformat()))["items"]) == 1
    )
    assert "validation-error" in await agent.refused("list_rewards", status="lost")
    assert "validation-error" in await agent.refused("list_rewards", due_before="1 Jan")

    appeals = await agent.ok("list_appeals", status="open")
    [waiting] = appeals["items"]
    assert waiting["reward_id"] == reward["id"]
    assert waiting["subject"] == "reward_amount"
    assert waiting["status"] == "open"
    assert "body" not in waiting
    assert (await agent.ok("list_appeals", status="upheld"))["items"] == []

    health = await agent.ok("get_sync_health")
    [destination] = health["items"]
    assert destination["name"] == "ATS"
    assert destination["health"] == "unknown"
    assert destination["pending_deliveries"] >= 0
    assert health["failing"] == []
    assert "secret" not in json.dumps(health)
    assert "endpoint" not in destination

    note = await agent.ok(
        "add_referral_note", referral_id=referral_id, body="  با مدیر فنی هماهنگ شد  "
    )
    assert note["status"] == "added"
    assert note["note_id"]
    notes = (await client.get(f"/v1/referrals/{referral_id}/notes")).json()
    assert [n["body"] for n in notes] == ["با مدیر فنی هماهنگ شد"]
    assert "validation-error" in await agent.refused(
        "add_referral_note", referral_id=referral_id, body=" "
    )
    assert "not-found" in await agent.refused("add_referral_note", referral_id="ref_x", body="x")
    assigned = await agent.ok("assign_reviewer", referral_id=referral_id, user_id="usr_recruiter")
    assert assigned == {
        "status": "assigned",
        "referral_id": referral_id,
        "reviewer_user_id": "usr_recruiter",
    }
    detail = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert detail["review_owner_user_id"] == "usr_recruiter"
    cleared = await agent.ok("assign_reviewer", referral_id=referral_id)
    assert cleared["reviewer_user_id"] is None

    everything = json.dumps(
        [overview, funnel, members, money, rewards, appeals], ensure_ascii=False
    )
    for secret in ("سینا محمدی", "+989123456789", "09123456789"):
        assert secret not in everything

    agent.act("usr_recruiter")
    seen = await agent.ok("get_referral_report")
    assert seen["hires"] == 1
    assert seen["reward_cost"]["amount"] == 0
    assert seen["cost_per_hire"] is None
    for name in ("rewards", "campaigns", "channels"):
        assert "forbidden" in await agent.refused("get_referral_report", name=name), name
    for tool in ("list_rewards", "list_appeals", "get_sync_health"):
        assert "forbidden" in await agent.refused(tool), tool
    assert (await agent.ok("add_referral_note", referral_id=referral_id, body="دیده شد"))["note_id"]
    agent.act("usr_approver")
    assert len((await agent.ok("list_rewards"))["items"]) == 1
    assert (await agent.ok("get_referral_report", name="rewards"))["name"] == "rewards"
    assert "forbidden" in await agent.refused("get_referral_report")
    assert "forbidden" in await agent.refused(
        "add_referral_note", referral_id=referral_id, body="x"
    )
    agent.act("usr_member")
    for tool in ("list_rewards", "list_appeals", "get_sync_health", "get_referral_report"):
        assert "forbidden" in await agent.refused(tool), tool
    assert "forbidden" in await agent.refused("assign_reviewer", referral_id=referral_id)


async def test_hr_plans_a_campaign_and_a_person_lets_it_reach_the_members(
    app: FastAPI,
    client: AsyncClient,
    as_user: AsUser,
    agent: Agent,
    people: Any,
    inbox: Inbox,
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    window = {
        "starts_at": (now() - timedelta(hours=1)).isoformat(),
        "ends_at": (now() + timedelta(days=7)).isoformat(),
    }

    for wrong in (
        {"multiplier": 2, "bonus_irr": 1_000_000},
        {"multiplier": 2, "bonus_toman": 5_000_000},
        {"bonus_toman": 5},
        {"bonus_toman": 250_000_000},
        {},
        {"multiplier": 9},
        {"multiplier": 2, "name": "x"},
        {"multiplier": 2, "ends_at": (now() - timedelta(days=1)).isoformat()},
    ):
        arguments = {
            "program_id": program["id"],
            "name": "کمپین اندروید",
            "job_ids": [job["id"]],
            **window,
            **wrong,
        }
        assert "validation-error" in await agent.refused("create_campaign", **arguments), wrong
    assert "not-found" in await agent.refused(
        "create_campaign",
        program_id="prg_missing",
        name="کمپین اندروید",
        job_ids=[job["id"]],
        multiplier=2,
        **window,
    )
    extra = await agent.ok(
        "create_campaign",
        program_id=program["id"],
        name="کمپین با پاداش افزوده",
        job_ids=[job["id"]],
        bonus_toman="۵۰۰۰۰۰۰",
        starts_at=(now() + timedelta(days=30)).isoformat(),
        ends_at=(now() + timedelta(days=37)).isoformat(),
    )
    assert extra["campaign"]["bonus"] == {
        "in_words": "۵ میلیون تومان",
        "amount": 50_000_000,
        "currency": "IRR",
    }
    created = await agent.ok(
        "create_campaign",
        program_id=program["id"],
        name="کمپین اندروید",
        job_ids=[job["id"]],
        multiplier=2,
        announcement="این هفته پاداش معرفی برنامه‌نویس اندروید دو برابر است",
        **window,
    )
    assert created["status"] == "created"
    campaign = created["campaign"]
    assert campaign["status"] == "active"
    assert campaign["multiplier"] in {"2", "2.0", "2.00"}
    assert campaign["bonus"] is None
    assert campaign["announced_at"] is None

    listed = await agent.ok("list_campaigns", program_id=program["id"])
    both = {campaign["campaign_id"], extra["campaign"]["campaign_id"]}
    assert {c["campaign_id"] for c in listed["items"]} == both
    report = await agent.ok("get_referral_report", name="campaigns")
    stats = {i["campaign"]["campaign_id"]: i["stats"] for i in report["items"]}
    assert extra["campaign"]["status"] == "scheduled"
    # A future campaign is listed, but it has no measurement window yet.
    assert set(stats) == {campaign["campaign_id"]}
    assert stats[campaign["campaign_id"]]["referrals"] == 0

    # an agent reaches the members only with the person's approval, counted in the daily limit
    agent.act("usr_admin", agent=True)
    admin_agent = await _agent_id(people, "usr_admin")
    held = await agent.ok("announce_campaign", campaign_id=campaign["campaign_id"])
    assert held["status"] == "pending_approval"
    assert held["recipients"] == 1
    card = await core_api(people, "usr_admin", "GET", f"/approvals/{held['approval_id']}")
    assert card["agent"] == admin_agent
    assert card["tool_class"] == "outward"
    assert "1" in card["summary"]["en"]
    assert campaign["name"] in card["summary"]["fa"]
    await drain(app)
    assert not inbox.notified("usr_member", "moaref.campaign_started")
    try:
        await let_agent(people, "usr_admin", admin_agent, "observe")
        assert "forbidden" in await agent.refused(
            "announce_campaign", campaign_id=campaign["campaign_id"]
        )
    finally:
        await let_agent(people, "usr_admin", admin_agent, "act_with_approval")
    again = await agent.ok("announce_campaign", campaign_id=campaign["campaign_id"])
    assert again["approval_id"] == held["approval_id"]  # the same request is one approval
    await decide(people, "usr_admin", held["approval_id"])
    announced = await agent.ok("announce_campaign", campaign_id=campaign["campaign_id"])
    assert announced == {
        "status": "announced",
        "campaign_id": campaign["campaign_id"],
        "recipients": 1,
    }
    await drain(app)
    assert len(inbox.notified("usr_member", "moaref.campaign_started")) == 1
    told = await core_api(people, "usr_admin", "GET", f"/approvals/{held['approval_id']}")
    assert told["outcome"] == "executed"
    soon = await agent.ok("announce_campaign", campaign_id=campaign["campaign_id"])
    assert soon["status"] == "too_soon"
    assert soon["next_allowed_at"]
    await drain(app)
    assert len(inbox.notified("usr_member", "moaref.campaign_started")) == 1
    assert "not-found" in await agent.refused("announce_campaign", campaign_id="cmp_missing")

    agent.act("usr_member")
    for_members = await agent.ok("list_campaigns")
    assert [c["campaign_id"] for c in for_members["items"]] == [campaign["campaign_id"]]
    jobs = (await agent.ok("list_referable_jobs"))["items"]
    assert jobs[0]["reward"]["amount"] == 2 * REWARD
    assert jobs[0]["campaign"]["name"] == "کمپین اندروید"
    assert "forbidden" in await agent.refused(
        "announce_campaign", campaign_id=campaign["campaign_id"]
    )
    assert "forbidden" in await agent.refused(
        "create_campaign",
        program_id=program["id"],
        name="کمپین دوم",
        job_ids=[job["id"]],
        multiplier=2,
        **window,
    )
    agent.act("usr_recruiter")
    assert "forbidden" in await agent.refused("list_campaigns")
    agent.act("usr_admin", scope=frozenset({"moaref.campaigns:read"}))
    assert "insufficient-scope" in await agent.refused(
        "announce_campaign", campaign_id=campaign["campaign_id"]
    )


@asynccontextmanager
async def suggesting(people: Any, *keys: str) -> AsyncIterator[None]:
    """These people let their agent only suggest: every change it makes waits for them (by
    default Core lets an agent change Moaref's own data and holds only what reaches people)."""
    agents = {key: await _agent_id(people, key) for key in keys}
    try:
        for key, named in agents.items():
            await let_agent(people, key, named, "suggest")
        yield
    finally:
        for key, named in agents.items():
            await let_agent(people, key, named, "act_with_approval")


async def test_an_agents_changes_wait_for_the_person_who_may_edit_what_they_approve(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent, people: Any
) -> None:
    """Every ``write`` tool by an agent that only suggests: held until the person approves; the
    person's edit of the editable part is what runs; what they approved runs once and Core hears
    how it went."""
    async with suggesting(people, "usr_admin", "usr_member"):
        await _writes_wait(app, client, as_user, agent, people)


async def _writes_wait(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent, people: Any
) -> None:
    program, job, referral_id, _ = await _hired_referral(app, client, as_user)
    window = {
        "starts_at": (now() - timedelta(hours=1)).isoformat(),
        "ends_at": (now() + timedelta(days=7)).isoformat(),
    }

    # HR: a campaign (the announcement is editable), a note (its body), a reviewer
    agent.act("usr_admin", agent=True)
    asked = {
        "program_id": program["id"],
        "name": "کمپین پاییز",
        "job_ids": [job["id"]],
        "multiplier": 2,
        "announcement": "پیشنهاد دستیار",
        **window,
    }
    held = await agent.ok("create_campaign", **asked)
    assert held["status"] == "pending_approval"
    card = await core_api(people, "usr_admin", "GET", f"/approvals/{held['approval_id']}")
    assert card["tool_class"] == "write"
    assert sorted(card["editable"]) == ["announcement"]
    assert "کمپین پاییز" in card["summary"]["fa"]
    await decide(
        people, "usr_admin", held["approval_id"], edits={"announcement": "متن مورد تأیید HR"}
    )
    created = await agent.ok("create_campaign", **asked)
    assert created["status"] == "created"
    as_user("usr_admin")
    stored = (await client.get(f"/v1/campaigns/{created['campaign']['campaign_id']}")).json()
    assert stored["announcement"] == "متن مورد تأیید HR"
    assert (await core_api(people, "usr_admin", "GET", f"/approvals/{held['approval_id']}"))[
        "outcome"
    ] == "executed"

    note = await agent.ok("add_referral_note", referral_id=referral_id, body="پیش‌نویس دستیار")
    assert note["status"] == "pending_approval"
    await decide(people, "usr_admin", note["approval_id"], edits={"body": "بازبینی‌شده"})
    added = await agent.ok("add_referral_note", referral_id=referral_id, body="پیش‌نویس دستیار")
    assert added["status"] == "added"
    as_user("usr_admin")
    notes = (await client.get(f"/v1/referrals/{referral_id}/notes")).json()
    assert [n["body"] for n in notes] == ["بازبینی‌شده"]

    swap = await agent.ok("assign_reviewer", referral_id=referral_id, user_id="usr_recruiter")
    assert swap["status"] == "pending_approval"
    await decide(people, "usr_admin", swap["approval_id"])
    # the approval was for one reviewer: another one is another request
    other = await agent.ok("assign_reviewer", referral_id=referral_id, user_id="usr_manager")
    assert other["status"] == "pending_approval"
    assert other["approval_id"] != swap["approval_id"]
    assigned = await agent.ok("assign_reviewer", referral_id=referral_id, user_id="usr_recruiter")
    assert assigned["status"] == "assigned"
    as_user("usr_admin")
    detail = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert detail["review_owner_user_id"] == "usr_recruiter"

    # an employee: cancelling their own referral that the candidate has not confirmed
    as_user("usr_member")
    direct = await client.post(
        "/v1/me/referrals",
        json={
            "job_id": job["id"],
            "candidate": {"name": "ندا شریفی", "mobile": "09121110022"},
            "relationship": "friend",
        },
    )
    assert direct.status_code == 202, direct.text
    mine = direct.json()["id"]
    agent.act("usr_member", scope=ME, agent=True)
    wait = await agent.ok("cancel_my_referral", referral_id=mine)
    assert wait["status"] == "pending_approval"
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.get(Referral, mine)) is not None  # nothing happened yet
    await decide(people, "usr_member", wait["approval_id"])
    done = await agent.ok("cancel_my_referral", referral_id=mine)
    assert done["status"] == "cancelled"
    assert (await core_api(people, "usr_member", "GET", f"/approvals/{wait['approval_id']}"))[
        "outcome"
    ] == "executed"
    # the audit trail names the person and the agent for each, however the call ended
    cancelled = await _activity(app, people, "mcp.cancel_my_referral")
    assert [c.details["outcome"] for c in cancelled[-2:]] == ["pending_approval", "ok"]
    assert {c.actor for c in cancelled} == {people.uid("usr_member")}
    assert all(c.agent for c in cancelled)


async def test_an_agent_that_only_observes_reads_and_nothing_else(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent, people: Any
) -> None:
    _, _, referral_id, _ = await _hired_referral(app, client, as_user)
    admin_agent = await _agent_id(people, "usr_admin")
    try:
        await let_agent(people, "usr_admin", admin_agent, "observe")
        agent.act("usr_admin", agent=True)
        assert (await agent.ok("list_rewards"))["items"]
        for name, arguments in (
            ("add_referral_note", {"referral_id": referral_id, "body": "x"}),
            ("assign_reviewer", {"referral_id": referral_id}),
        ):
            assert "forbidden" in await agent.refused(name, **arguments), name
    finally:
        await let_agent(people, "usr_admin", admin_agent, "act_with_approval")


async def test_hr_reads_the_reward_forecast_month_by_month(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent
) -> None:
    program, _, _, reward = await _hired_referral(app, client, as_user)

    forecast = await agent.ok("get_reward_forecast")
    assert len(forecast["months"]) == 10
    assert forecast["today"] == today_tehran().isoformat()
    assert forecast["upcoming"] == {"count": 1, "amount": {"amount": REWARD, "currency": "IRR"}}
    assert forecast["on_hold"]["count"] == 1
    assert sum(m["on_hold"]["count"] for m in forecast["months"]) == 1
    assert sum(m["expected"]["count"] for m in forecast["months"]) == 0
    assert set(forecast["pipeline"]) == {"eligible", "approved", "exported"}
    assert forecast["web_url"].endswith("/rewards/forecast")
    serialized = json.dumps(forecast, ensure_ascii=False)
    for secret in ("سینا", "+989123456789", reward["id"], "usr_member"):
        assert secret not in serialized

    near = await agent.ok("get_reward_forecast", months_ahead=1, months_back=0)
    assert len(near["months"]) == 2
    assert near["later"]["count"] == 1
    other = await agent.ok("get_reward_forecast", program_id="prg_missing")
    assert other["upcoming"]["count"] == 0
    assert (await agent.ok("get_reward_forecast", program_id=program["id"]))["upcoming"][
        "count"
    ] == 1
    for bad in (
        {"months_ahead": 0},
        {"months_ahead": 13},
        {"months_back": -1},
        {"months_back": 13},
    ):
        assert "validation-error" in await agent.refused("get_reward_forecast", **bad), bad

    agent.act("usr_approver")
    assert (await agent.ok("get_reward_forecast"))["upcoming"]["count"] == 1
    agent.act("usr_member")
    assert "forbidden" in await agent.refused("get_reward_forecast")
    agent.act("usr_admin", scope=frozenset({"moaref.referrals:read"}))
    assert "insufficient-scope" in await agent.refused("get_reward_forecast")


async def test_a_job_of_another_product_is_found_by_its_id_there_and_links_carry_a_channel(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent
) -> None:
    """Agents working across products hold the id the job has in Kadr, Core or Fori; a channel
    marks the link and the text for where it is sent (and counts the clicks)."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    async with system_session(app.state.sessionmaker) as session:
        stored = await session.get(ReferableJob, job["id"])
        assert stored is not None
        stored.source, stored.external_ref = "kadr", "job_in_kadr"
    agent.act("usr_member", scope=ME)
    link = await agent.ok("get_share_link", job_id=job["id"], channel="linkedin")
    assert link["status"] == "ready"
    assert link["url"].endswith(f"/r/{link['short_code']}?s=linkedin")
    assert link["channel"] == "linkedin"
    assert link["url"] in link["share_text_fa"]
    assert link["intent_url"].startswith("https://www.linkedin.com/sharing/share-offsite/?url=")
    assert link["intent_url"].endswith("%3Fs%3Dlinkedin")
    plain = await agent.ok("get_share_link", job_id=job["id"])
    assert plain["url"].endswith(f"/r/{link['short_code']}")
    assert plain["channel"] is None
    assert plain["intent_url"] is None
    bale = await agent.ok("get_share_link", job_id=job["id"], channel="bale")
    assert bale["intent_url"].startswith("https://ble.ir/share/url?url=")
    assert (await agent.ok("get_share_link", job_id=job["id"], channel="copy"))[
        "intent_url"
    ] is None
    assert "validation-error" in await agent.refused(
        "get_share_link", job_id=job["id"], channel="pigeon"
    )
    same = await agent.ok("get_share_link", job_id="job_in_kadr")
    assert same["short_code"] == link["short_code"]
    jobs = await agent.ok("list_referable_jobs")
    assert jobs["items"][0]["job_id"] == job["id"]


async def test_a_person_found_in_the_browser_is_invited_or_gets_the_users_own_link(
    companion: None,
    app: FastAPI,
    client: AsyncClient,
    as_user: AsUser,
    agent: Agent,
    people: Any,
    inbox: Inbox,
) -> None:
    """The browser companion (MOAREF_COMPANION_TOOLS): a person with a phone is invited by SMS;
    one without gets the user's own link, marked with where they were found, to send there."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    agent.act("usr_member", scope=ME)
    link = await agent.ok("get_share_link", job_id=job["id"], channel="linkedin")
    profile = "https://www.linkedin.com/in/sina-mohammadi"
    found = await agent.ok(
        "refer_candidate",
        job_id=job["id"],
        name="سینا محمدی",
        profile_url=profile,
        note="همکار سابق من در تیم پرداخت",
    )
    assert found["status"] == "link_to_send"
    assert found["reason"] == "no_phone"
    assert found["channel"] == "linkedin"
    assert found["url"] == link["url"]
    elsewhere = await agent.ok(
        "refer_candidate", job_id=job["id"], name="سینا محمدی", profile_url="https://quera.org/u/x"
    )
    assert elsewhere["channel"] == "copy"
    await drain(app)
    assert inbox.texts("09123456789") == []
    as_user("usr_admin")
    assert (await client.get("/v1/referrals")).json()["items"] == []
    assert "validation-error" in await agent.refused(
        "refer_candidate", job_id=job["id"], profile_url=profile
    )
    assert "relationship-required" in await agent.refused(
        "refer_candidate", job_id=job["id"], name="سینا محمدی", phone="09123456789"
    )

    # an agent makes the link like get_share_link: at once, unless it only suggests
    agent.act("usr_member", scope=ME, agent=True)
    made = await agent.ok(
        "refer_candidate", job_id=job["id"], name="سینا محمدی", profile_url=profile
    )
    assert made["status"] == "link_to_send"
    async with suggesting(people, "usr_member"):
        held = await agent.ok(
            "refer_candidate", job_id=job["id"], name="سینا محمدی", profile_url=profile
        )
        assert held["status"] == "pending_approval"

    agent.act("usr_member", scope=ME)
    invited = await agent.ok(
        "refer_candidate",
        job_id=job["id"],
        name="سینا محمدی",
        phone="09123456789",
        email="sina@example.com",
        profile_url=profile,
        relationship="former_colleague",
        note="همکار سابق من در تیم پرداخت",
    )
    assert invited["status"] == "invited"
    assert invited["referral_id"].startswith("ref_")
    await drain(app)
    assert inbox.wait_text("09123456789", r"(https?://\S+)")  # Core sent the one invitation
    assert len(inbox.texts("09123456789")) == 1


async def test_a_job_is_shared_on_the_members_linkedin_and_in_the_company_channel(
    app: FastAPI, client: AsyncClient, as_user: AsUser, agent: Agent, people: Any
) -> None:
    """Core v2 posts to a company channel through a connection a person made there (a real bot)
    and has no member LinkedIn: both answer ``service-not-connected`` here. An agent's call is
    held first, and the person's approval learns that it failed."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    agent.act("usr_member", scope=ME, agent=True)
    waiting = await agent.ok("share_job", job_id=job["id"], channel="linkedin")
    assert waiting["status"] == "pending_approval"
    card = await core_api(people, "usr_member", "GET", f"/approvals/{waiting['approval_id']}")
    assert card["tool_class"] == "outward"
    assert card["payload"]["channel"] == "linkedin"
    assert sorted(card["editable"]) == ["text"]
    await decide(people, "usr_member", waiting["approval_id"])
    assert "service-not-connected" in await agent.refused(
        "share_job", job_id=job["id"], channel="linkedin"
    )
    failed = await core_api(people, "usr_member", "GET", f"/approvals/{waiting['approval_id']}")
    assert failed["outcome"] == "failed"

    agent.act("usr_member", scope=ME)
    assert "service-not-connected" in await agent.refused(
        "share_job", job_id=job["id"], channel="linkedin", text="تیم ما دنبال همکار اندروید است."
    )
    refused = await agent.refused("share_job", job_id=job["id"], channel="telegram")
    assert "forbidden" in refused  # a company channel is for HR
    agent.act("usr_admin")
    for channel in ("telegram", "bale"):
        assert "service-not-connected" in await agent.refused(
            "share_job", job_id=job["id"], channel=channel
        )
    assert "not-found" in await agent.refused("share_job", job_id="job_missing", channel="bale")


async def test_company_members_join_the_program_on_first_use_on_the_stack(
    members_join: None,
    app: FastAPI,
    client: AsyncClient,
    as_user: AsUser,
    agent: Agent,
    people: Any,
) -> None:
    """With MOAREF_ORG_MEMBERS_JOIN, someone Core knows as a member of the organisation joins the
    referral program the first time they use it, without an invitation; someone it does not know
    as a member never does."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    agent.act("usr_member2", scope=ME)
    listed = await agent.ok("list_referable_jobs")
    assert listed["items"][0]["job_id"] == job["id"]
    terms = await agent.refused("get_share_link", job_id=job["id"])
    assert "terms-not-accepted" in terms
    agent.act("usr_other", scope=ME)
    assert "forbidden" in await agent.refused("list_referable_jobs")
    async with system_session(app.state.sessionmaker) as session:
        joined = (
            await session.scalars(
                select(Member).where(
                    Member.resana_user_id.in_([people.uid("usr_member2"), people.uid("usr_other")])
                )
            )
        ).all()
    assert [(m.resana_user_id, m.status, m.name) for m in joined] == [
        (people.uid("usr_member2"), "active", "علی رضایی")
    ]
    assert await app.state.platform.authz_check(
        subject=f"user:{people.uid('usr_member2')}",
        relation="moaref_referrer",
        object=f"org:{people.org('org_test')}",
    )
