"""Moaref's MCP server against the real Resana Core (ADR 0018).

- ``/mcp`` is a protected resource of Core (RFC 9728): 401 and the challenge without a token.
- Each tool declares its class, scope and answer schema, and checks scope and relation like REST.
- An agent's ``outward`` and ``write`` calls go by Core's ``/policies/check``: the person's
  approval (what they approve is what runs, once), the limits they set, or a refusal.
- Through Core's own ``/mcp`` gateway the tools are ``moaref.<tool>``: Core asks the person,
  then relays the approved call once with a delegated token.
- Every call is in Moaref's audit trail with the person, the agent and the run.
"""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from moaref_api.db import system_session, tenant_session
from moaref_api.mcp import Authority, Clearance, ToolDeps, gate
from moaref_api.mcp.tools import CATALOG
from moaref_api.models.ops import Activity
from moaref_api.models.referral import Referral
from moaref_api.security import decode_token, principal_from_claims
from moaref_api.services.common import unseal_text
from moaref_api.settings import get_settings

from .helpers import (
    core_api,
    decide,
    join_member,
    let_agent,
    make_job,
    make_program,
    mcp_call,
    rpc,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]

ME = frozenset({"moaref.me:read", "moaref.me:write"})


async def _job(app: FastAPI, client: AsyncClient, as_user: Any) -> dict[str, Any]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    return job


def _refer(job: dict[str, Any], mobile: str, **extra: Any) -> dict[str, Any]:
    return {
        "job_id": job["id"],
        "candidate_name": "سینا محمدی",
        "candidate_mobile": mobile,
        "relationship": "former_colleague",
        **extra,
    }


async def _agent(people: Any, key: str = "usr_member") -> str:
    """The agent the person connected (a dynamically registered MCP client), as Core names it."""
    token = await asyncio.to_thread(
        people.core.token, people.person(key), "openid profile moaref.me:read", agent=True
    )
    agent = principal_from_claims(await decode_token(token), token, None).agent
    assert agent is not None
    return agent


async def _activity(app: FastAPI, people: Any, action: str) -> list[Activity]:
    async with tenant_session(app.state.sessionmaker, people.org("org_test")) as session:
        rows = await session.scalars(
            select(Activity).where(Activity.action == action).order_by(Activity.at)
        )
        return list(rows.all())


async def _ledger(people: Any, key: str) -> list[dict[str, Any]]:
    """What Core's ledger says agents did for the person (their own view)."""
    return list((await core_api(people, key, "GET", "/agents/ledger"))["items"])


async def test_mcp_is_a_protected_resource_of_core(app: FastAPI, people: Any) -> None:
    settings = get_settings()
    resource = str(settings.mcp_url).rstrip("/")
    metadata_url = resource.replace("/mcp", "/.well-known/oauth-protected-resource/mcp")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        missing = await anon.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == f'Bearer resource_metadata="{metadata_url}"'
        forged = await anon.post(
            "/mcp/", headers={"authorization": "Bearer not-a-token"}, json={"method": "ping"}
        )
        assert forged.status_code == 401
        assert 'error="invalid_token"' in forged.headers["www-authenticate"]
        # a token Core issued for another product is not one for Moaref
        fori = await asyncio.to_thread(people.core.service_token, "fori-api", "platform")
        other = await anon.post(
            "/mcp/", headers={"authorization": f"Bearer {fori}"}, json={"method": "ping"}
        )
        assert other.status_code == 401
        document = (await anon.get("/.well-known/oauth-protected-resource/mcp")).json()
    assert document["resource"] == resource
    assert document["authorization_servers"] == [people.core.url]
    assert {"moaref.me:read", "moaref.me:write", "moaref.referrals:read"} <= set(
        document["scopes_supported"]
    )
    # and Core is that authorization server: its metadata names the same issuer
    async with httpx.AsyncClient(timeout=10) as http:
        core_meta = await http.get(f"{people.core.url}/.well-known/oauth-authorization-server")
    assert core_meta.json()["issuer"] == people.core.url


async def test_tools_declare_their_class_scope_and_answer(
    client: AsyncClient, as_user: Any
) -> None:
    as_user("usr_admin", scopes=frozenset({"moaref.referrals:read"}))
    await rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "t", "version": "1"},
        },
    )
    tools = {tool["name"]: tool for tool in (await rpc(client, "tools/list"))["tools"]}
    assert set(tools) == set(CATALOG)
    for name, (authority, scope) in CATALOG.items():
        tool = tools[name]
        hints = tool["annotations"]
        assert hints["readOnlyHint"] is (authority is Authority.READ), name
        assert hints["destructiveHint"] is (authority is Authority.CRITICAL), name
        assert hints["openWorldHint"] is (authority in (Authority.OUTWARD, Authority.CRITICAL))
        assert f"Authority class: {authority} (scope {scope})" in tool["description"]
        assert tool["outputSchema"]["type"] == "object", name
        assert tool["title"]
    assert tools["refer_candidate"]["annotations"]["idempotentHint"] is False
    assert tools["get_share_link"]["annotations"]["idempotentHint"] is True
    # a gated tool's answer may be "a person decides first": only the status is always there
    for gated in ("refer_candidate", "get_share_link"):
        assert tools[gated]["outputSchema"]["required"] == ["status"], gated
    assert set(tools["refer_candidate"]["inputSchema"]["required"]) == {
        "job_id",
        "candidate_name",
        "candidate_mobile",
        "relationship",
    }
    listed = await mcp_call(client, "list_referrals", {})
    assert listed["structuredContent"] == {"items": [], "next_cursor": None, "total": 0}


async def test_every_tool_checks_scope_relation_and_organisation(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    job = await _job(app, client, as_user)
    as_user("usr_member", scopes=frozenset({"moaref.me:read"}))
    for name, arguments in (
        ("refer_candidate", _refer(job, "09125550100")),
        ("get_share_link", {"job_id": job["id"]}),
        ("list_referrals", {}),
    ):
        denied = await mcp_call(client, name, arguments)
        assert denied["isError"], name
        assert "insufficient-scope" in denied["content"][0]["text"], name
    # the scope alone is not enough: the HR queue needs a recruiter or more
    as_user("usr_member", scopes=frozenset({"moaref.referrals:read"}))
    forbidden = await mcp_call(client, "list_referrals", {})
    assert "forbidden" in forbidden["content"][0]["text"]
    as_user("usr_recruiter", scopes=frozenset({"moaref.referrals:read"}))
    assert not (await mcp_call(client, "list_referrals", {}))["isError"]
    # someone of another organisation is no member here
    as_user("usr_other", org="org_test", scopes=ME)
    outsider = await mcp_call(client, "list_referable_jobs", {})
    assert "forbidden" in outsider["content"][0]["text"]
    # a token bound to one organisation (as Core's delegated tokens are) acts there only
    agent_token = await asyncio.to_thread(
        people.core.token, people.person("usr_member"), "openid profile moaref.me:read", agent=True
    )
    bound = await asyncio.to_thread(
        people.core.exchange, agent_token, audience="moaref", org_id=people.org("org_test")
    )
    elsewhere = await mcp_call_with(client, bound, people.org("org_other"), "list_referable_jobs")
    assert "org-mismatch" in elsewhere["content"][0]["text"]
    here = await mcp_call_with(client, bound, "", "list_referable_jobs")
    assert here["structuredContent"]["items"][0]["job_id"] == job["id"]
    # each refusal is in the audit trail, with the person and how the call ended
    refused = await _activity(app, people, "mcp.list_referrals")
    outcomes = [row.details["outcome"] for row in refused]
    assert "insufficient-scope" in outcomes
    assert "forbidden" in outcomes
    assert "ok" in outcomes
    assert all(row.details["class"] == "read" for row in refused)
    listed = await _activity(app, people, "mcp.list_referable_jobs")
    assert listed[-1].actor == people.uid("usr_member")
    assert listed[-1].agent  # the agent client the person connected
    assert listed[-1].details["via"] == "direct"


async def mcp_call_with(client: AsyncClient, token: str, org: str, name: str) -> dict[str, Any]:
    """A call with this token and organisation header ("" sends none)."""
    headers = {"authorization": f"Bearer {token}", "x-resana-org": org}
    return await rpc(client, "tools/call", {"name": name, "arguments": {}}, headers=headers)


async def test_an_agents_referral_waits_for_the_employee_and_runs_once(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    """The employee sees a masked number and may change only the note and the endorsement; what
    they approve runs once, and the same call with the same key answers the same."""
    job = await _job(app, client, as_user)
    as_user("usr_member", scopes=ME, agent="mcp")
    agent = await _agent(people)
    arguments = _refer(job, "09125550101", idempotency_key="k-101", endorsement="دقیق و منظم")
    listed = await mcp_call(client, "list_referable_jobs", {})
    assert listed["structuredContent"]["items"][0]["job_id"] == job["id"]
    pending = await mcp_call(client, "refer_candidate", arguments)
    assert pending["structuredContent"]["status"] == "pending_approval"
    approval_id = pending["structuredContent"]["approval_id"]
    assert (await mcp_call(client, "refer_candidate", arguments))["structuredContent"] == (
        pending["structuredContent"]
    )  # asking again is the same request, not a second one
    card = await core_api(people, "usr_member", "GET", f"/approvals/{approval_id}")
    assert card["agent"] == agent
    assert card["tool_class"] == "outward"
    assert card["payload"]["candidate_mobile"] == "0912***0101"
    assert card["payload"]["candidate_name"] == "س. م."
    assert "9125550101" not in str(card)  # the full number never leaves Moaref
    # Core also shows the card to the organisation's owners and admins: they must not learn
    # who was referred before the candidate confirms
    assert "سینا" not in json.dumps(card, ensure_ascii=False)
    bell = await asyncio.to_thread(
        people.core.notifications, people.person("usr_admin"), people.org("org_test")
    )
    assert any(approval_id in json.dumps(item) for item in bell)
    assert "سینا" not in json.dumps(bell, ensure_ascii=False)
    assert sorted(card["editable"]) == ["endorsement", "relationship_note"]
    assert job["title"] in card["summary"]["fa"]
    assert "0912***0101" in card["summary"]["en"]
    await decide(people, "usr_member", approval_id, edits={"endorsement": "دقیق، منظم و صبور"})
    done = await mcp_call(client, "refer_candidate", arguments)
    assert done["structuredContent"]["status"] == "invited"
    referral_id = done["structuredContent"]["referral_id"]
    again = await mcp_call(client, "refer_candidate", arguments)
    assert again["structuredContent"] == done["structuredContent"]
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.mode == "mcp"
        # what the employee approved, their edit included
        assert unseal_text(referral.tenant_id, referral.endorsement_enc) == "دقیق، منظم و صبور"
        same = (
            await session.scalars(
                select(Referral).where(Referral.mobile_key == referral.mobile_key)
            )
        ).all()
        assert len(same) == 1
    told = await core_api(people, "usr_member", "GET", f"/approvals/{approval_id}")
    assert told["outcome"] == "executed"
    assert [e for e in await _ledger(people, "usr_member") if e["approval_id"] == approval_id]
    # the audit trail: the person, the agent, and how each call ended
    calls = await _activity(app, people, "mcp.refer_candidate")
    assert [c.details["outcome"] for c in calls[-4:]] == [
        "pending_approval",
        "pending_approval",
        "ok",
        "ok",
    ]
    assert {c.agent for c in calls[-4:]} == {agent}
    assert {c.actor for c in calls[-4:]} == {people.uid("usr_member")}
    direct = await _activity(app, people, "referral.direct")
    assert direct[-1].actor == people.uid("usr_member")
    assert direct[-1].agent == agent
    # the rest of the employee's tools, by the same agent
    link = await mcp_call(client, "get_share_link", {"job_id": job["id"]})
    assert link["structuredContent"]["short_code"]
    relink = await mcp_call(client, "get_share_link", {"job_id": job["id"]})
    assert relink["structuredContent"]["link_id"] == link["structuredContent"]["link_id"]
    mine = await mcp_call(client, "get_my_referrals", {})
    assert mine["structuredContent"]["items"][0]["coarse_status"] == "pending_candidate"
    shared = [
        e for e in await _ledger(people, "usr_member") if e["action"] == "moaref.get_share_link"
    ]
    assert shared
    assert shared[0]["agent"] == agent
    as_user("usr_admin")
    assert (await client.get("/v1/referrals")).json()["items"] == []  # not before the candidate


async def test_an_approval_covers_only_the_call_the_person_saw(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    job = await _job(app, client, as_user)
    as_user("usr_member", scopes=ME, agent="mcp")
    seen = _refer(job, "09125550102")
    pending = await mcp_call(client, "refer_candidate", seen)
    approval_id = pending["structuredContent"]["approval_id"]
    await decide(people, "usr_member", approval_id)
    # the approval was for one person; the agent tries another with it
    swapped = await mcp_call(client, "refer_candidate", _refer(job, "09125550103"))
    assert swapped["structuredContent"]["status"] == "pending_approval"
    assert swapped["structuredContent"]["approval_id"] != approval_id
    async with system_session(app.state.sessionmaker) as session:
        assert not (await session.scalars(select(Referral).where(Referral.mode == "mcp"))).all()
    # the call the person did see goes through once, and is then asked about again
    done = await mcp_call(client, "refer_candidate", seen)
    assert done["structuredContent"]["status"] != "pending_approval"
    anew = await mcp_call(client, "refer_candidate", _refer(job, "09125550104"))
    assert anew["structuredContent"]["status"] == "pending_approval"
    # a declined request stays declined
    await decide(people, "usr_member", anew["structuredContent"]["approval_id"], "reject")
    declined = await mcp_call(client, "refer_candidate", _refer(job, "09125550104"))
    assert "approval-declined" in declined["content"][0]["text"]


async def test_agents_act_within_the_limits_the_person_set(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    """Outward within a daily limit counted in Core's ledger, write unless the agent only
    suggests, nothing but reading when it only observes; critical never from MCP."""
    job = await _job(app, client, as_user)
    agent = await _agent(people)
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    me = people.uid("usr_member")
    used = [
        e
        for e in await _ledger(people, "usr_member")
        if e["tool_class"] == "outward"
        and e["on_behalf_of"] == me
        and datetime.fromisoformat(e["at"]) >= today
    ]
    try:
        await let_agent(
            people,
            "usr_member",
            agent,
            "autonomous_within_limits",
            caps={"outward_per_day": len(used) + 1},
        )
        as_user("usr_member", scopes=ME, agent="mcp")
        at_once = await mcp_call(client, "refer_candidate", _refer(job, "09125550104"))
        assert at_once["structuredContent"]["status"] == "invited"
        counted = [
            e
            for e in await _ledger(people, "usr_member")
            if e["output"].get("referral_id") == at_once["structuredContent"]["referral_id"]
        ]
        assert len(counted) == 1  # Moaref told Core, so the daily limit sees it
        assert counted[0]["agent"] == agent
        assert counted[0]["action"] == "moaref.refer_candidate"
        over = await mcp_call(client, "refer_candidate", _refer(job, "09125550105"))
        assert over["structuredContent"]["status"] == "pending_approval"

        await let_agent(people, "usr_member", agent, "suggest")
        as_user("usr_member", scopes=ME, agent="mcp")
        suggested = await mcp_call(client, "get_share_link", {"job_id": job["id"]})
        assert suggested["structuredContent"]["status"] == "pending_approval"
        await decide(people, "usr_member", suggested["structuredContent"]["approval_id"])
        made = await mcp_call(client, "get_share_link", {"job_id": job["id"]})
        assert made["structuredContent"]["status"] == "ready"
        assert made["structuredContent"]["short_code"]

        await let_agent(people, "usr_member", agent, "observe")
        as_user("usr_member", scopes=ME, agent="mcp")
        for name, arguments in (
            ("refer_candidate", _refer(job, "09125550106")),
            ("get_share_link", {"job_id": job["id"]}),
        ):
            refused = await mcp_call(client, name, arguments)
            assert refused["isError"], name
            assert "forbidden" in refused["content"][0]["text"], name
        assert not (await mcp_call(client, "list_referable_jobs", {}))["isError"]
    finally:
        await let_agent(people, "usr_member", agent, "act_with_approval")
    # the person themself is never held, and critical is never run from MCP
    as_user("usr_member", scopes=ME)
    token = await asyncio.to_thread(
        people.core.token, people.person("usr_member"), "openid profile moaref.me:write"
    )
    person = principal_from_claims(await decode_token(token), token, people.org("org_test"))
    deps = ToolDeps(sessionmaker=app.state.sessionmaker, platform=app.state.platform)
    action = "moaref.refer_candidate"
    assert await gate(deps, person, authority=Authority.OUTWARD, action=action) == Clearance()
    critical = await gate(deps, person, authority=Authority.CRITICAL, action=action, draft_id="d1")
    assert critical == {"status": "requires_human", "draft_id": "d1"}


async def test_core_gateway_relays_moaref_tools_with_a_delegated_token(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any, served: str
) -> None:
    """An agent connected to Resana's own MCP server (Core's ``/mcp``) sees ``moaref.*`` with
    their classes; Core holds the outward call for the employee, then relays it to Moaref once
    with a delegated token (``aud`` moaref, ``act`` naming the agent), and Moaref acts."""
    job = await _job(app, client, as_user)
    member = people.person("usr_member")
    token = await asyncio.to_thread(
        people.core.token,
        member,
        "openid profile moaref.me:read moaref.me:write",
        agent=True,
        resource=f"{people.core.url}/mcp",
    )
    agent = principal_from_claims(await decode_token(token), token, None).agent
    headers = {"authorization": f"Bearer {token}", "x-resana-org": people.org("org_test")}
    async with httpx.AsyncClient(base_url=people.core.url, timeout=30) as resana:
        tools = {
            t["name"]: t
            for t in (await rpc(resana, "tools/list", path="/mcp", headers=headers))["tools"]
        }
        assert {f"moaref.{name}" for name in CATALOG} <= set(tools)
        refer = tools["moaref.refer_candidate"]
        assert "[class: outward]" in refer["description"]
        assert refer["annotations"]["openWorldHint"] is True
        assert "[class: write]" in tools["moaref.get_share_link"]["description"]
        assert tools["moaref.list_referable_jobs"]["annotations"]["readOnlyHint"] is True

        async def call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            params = {"name": name, "arguments": arguments}
            return await rpc(resana, "tools/call", params, path="/mcp", headers=headers)

        jobs = await call("moaref.list_referable_jobs", {})
        assert job["id"] in {j["job_id"] for j in jobs["structuredContent"]["items"]}
        arguments = _refer(job, "09125550107", idempotency_key="gw-107")
        held = await call("moaref.refer_candidate", arguments)
        assert held["structuredContent"]["status"] == "pending_approval"
        approval_id = held["structuredContent"]["approval_id"]
        async with system_session(app.state.sessionmaker) as session:
            assert not (await session.scalars(select(Referral).where(Referral.mode == "mcp"))).all()
        await decide(people, "usr_member", approval_id)
        relayed = await call("moaref.refer_candidate", arguments)
    assert not relayed.get("isError"), relayed
    assert relayed["structuredContent"]["status"] == "invited"
    referral_id = relayed["structuredContent"]["referral_id"]
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.mode == "mcp"
    calls = [
        c
        for c in await _activity(app, people, "mcp.refer_candidate")
        if c.details.get("referral_id") == referral_id
    ]
    assert len(calls) == 1
    assert calls[0].agent == agent
    assert calls[0].actor == people.uid("usr_member")
    assert calls[0].details["via"] == "core"
    # Core keeps the ledger of what it relayed: one entry, under the person's approval
    entries = [e for e in await _ledger(people, "usr_member") if e["approval_id"] == approval_id]
    assert len(entries) == 1
    assert entries[0]["action"] == "moaref.refer_candidate"
    assert entries[0]["agent"] == agent
