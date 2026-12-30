"""Every tool of the manifest is called once, with valid values, against the real API and a real
database. A tool that calls a route that is gone, or sends it something it refuses, fails here.

Each call has a program, a job, a campaign and a referral of its own, so one tool cannot spoil the
next. Resana's policy lets the outward tools through, because only then is their route called."""

import secrets
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from moaref_support import PEOPLE, Addresses, NoValueError, Repeats, arguments, choices, refused
from sqlalchemy import select

from moaref_api.db import system_session
from moaref_api.mcp.catalog import ACTIONS
from moaref_api.mcp.tools import CATALOG
from moaref_api.models.member import MemberInvitation
from moaref_api.platform.models import Entitlements
from moaref_api.ratelimit import WithoutRateLimits
from moaref_api.services import tokens
from moaref_api.services.jobs import suggest_from_source

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_local"
# tool -> why it cannot be called here
NOT_CALLED: dict[str, str] = {}


class People:
    def __init__(self, client: AsyncClient) -> None:
        self.client = client

    async def __call__(self, who: str, method: str, path: str, body: Any = None) -> Any:
        headers = {"Authorization": f"Bearer {who}"}
        if who in ("owner", "reza"):
            headers["X-Resana-Org"] = ORG
        answer = await self.client.request(method, path, json=body, headers=headers)
        assert answer.is_success, (path, answer.status_code, answer.text)
        return answer.json() if answer.content else {}


async def member(app: FastAPI, people: People) -> str:
    invited = await people(
        "owner",
        "POST",
        "/v1/members",
        {
            "name": "رضا کریمی",
            "mobile": "09120000005",
            "department": "فروش",
            "employee_code": "1001",
        },
    )
    async with system_session(app.state.sessionmaker) as session:
        invitation = await session.scalar(
            select(MemberInvitation).where(MemberInvitation.member_id == invited["id"])
        )
        assert invitation is not None
        token = tokens.member_invite(invitation)
    await people("reza", "POST", "/v1/members/join", {"token": token})
    return str(invited["id"])


async def world(people: People, member_id: str, tool: str) -> dict[str, Any]:
    mark = secrets.token_hex(3)
    program = await people(
        "owner",
        "POST",
        "/v1/programs",
        {"name": f"برنامه‌ی معرفی {mark}", "default_reward": {"amount": 150_000_000}},
    )
    terms = {"body_md": "## قوانین\n\nپاداش پس از پایان دوره‌ی آزمایشی.", "change_summary": "اول"}
    path = f"/v1/programs/{program['id']}"
    await people("owner", "POST", f"{path}/terms", terms)
    await people("owner", "POST", f"{path}/activate")
    job = {
        "program_id": program["id"],
        "title": f"برنامه‌نویس اندروید {mark}",
        "department": "فنی",
        "city": "تهران",
        "status": "open",
        "resume_required": False,
    }
    job_id = (await people("owner", "POST", "/v1/jobs", job))["id"]
    for listed in (await people("reza", "GET", "/v1/me"))["programs"]:
        accepted = {"program_id": listed["id"], "version": listed["terms_version"]}
        await people("reza", "POST", "/v1/me/terms/accept", accepted)
    link = await people("reza", "POST", "/v1/me/share-links", {"job_id": job_id})
    guest = f"guest_{mark}"  # someone new, or the first referral of this person keeps the credit
    PEOPLE[guest] = ("سینا محمدی", "", f"+98914{secrets.randbelow(10**7):07d}")
    applied = await people(
        guest,
        "POST",
        f"/v1/public/apply/{link['code']}",
        {"name": "سینا محمدی", "consent": True},
    )
    referral_id = applied["referral_id"]
    if tool == "cancel_my_referral":  # only one the candidate did not confirm yet
        direct = {
            "job_id": job_id,
            "candidate": {"name": "مینا صادقی", "mobile": f"0915{secrets.randbelow(10**7):07d}"},
            "relationship": "friend",
        }
        referral_id = (await people("reza", "POST", "/v1/me/referrals", direct))["id"]
    reward_id = None
    if tool in ("get_reward", "undo_referral_status"):
        moves: list[dict[str, Any]] = [{"status": "in_review"}]
        if tool == "get_reward":
            hired = datetime.now(UTC).date().isoformat()
            moves += [{"status": "interviewing"}, {"status": "hired", "hire_date": hired}]
        for move in moves:
            moved = await people("owner", "POST", f"/v1/referrals/{referral_id}/status", move)
        reward_id = (moved.get("reward") or {}).get("id")
    now = datetime.now(UTC)
    starts, ends = now + timedelta(days=1), now + timedelta(days=30)
    if tool == "end_campaign":
        starts = now
    campaign = await people(
        "owner",
        "POST",
        "/v1/campaigns",
        {
            "program_id": program["id"],
            "name": f"پویش {mark}",
            "job_ids": [job_id],
            "starts_at": starts.isoformat(),
            "ends_at": ends.isoformat(),
            "multiplier": 1.5,
        },
    )
    return {
        "program_id": program["id"],
        "job_id": job_id,
        "job_ids": [job_id],
        "link_id": link["id"],
        "referral_id": referral_id,
        "reward_id": reward_id,
        "campaign_id": campaign["id"],
        "member_id": member_id,
        "starts_at": (now + timedelta(days=2)).isoformat(),
        "ends_at": (now + timedelta(days=20)).isoformat(),
        "reviewer_user_id": "owner",
        "period": "1405-09",
        "record_id": referral_id,
        "candidate_name": "مینا صادقی",
        "candidate_mobile": f"0913{secrets.randbelow(10**7):07d}",
        "profile_url": f"https://example.com/{mark}",
        "suggestion_ids": [],
    }


def table(w: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The values a schema alone cannot tell, by tool."""
    return {
        "create_job": {"title": "کارشناس فروش"},
        "update_job": {"city": "کرج"},
        "change_jobs_status": {"action": "pause"},
        "create_campaign": {"name": "پویش پاییز", "bonus_toman": 2_000_000},
        "update_campaign": {"name": "پویش زمستان"},
        "set_my_preferences": {"language": "en"},
        "change_referral_status": {"status": "in_review"},
        "set_monthly_hires": {"total_hires": 12},
        "open_person_step": {
            "step": "record_hire_or_not_selected",
            "record_id": w["referral_id"],
        },
        "add_suggested_jobs": {"source": "kadr", "suggestion_ids": w["suggestion_ids"]},
        "share_job": {"channel": "linkedin"},
    }


async def test_every_tool_reaches_its_route_with_valid_values(
    client: AsyncClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    repeats = Repeats(monkeypatch)
    addresses = Addresses(monkeypatch)

    async def rpc(token: str, method: str, params: dict[str, Any], key: str = "") -> dict[str, Any]:
        answer = await client.post(
            "/mcp/",
            headers={
                "accept": "application/json, text/event-stream",
                "authorization": f"Bearer {token}",
                "x-resana-org": ORG,
                "idempotency-key": f"every:{key}",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json()["result"])

    async def plain(token: str, name: str, /, **given: Any) -> dict[str, Any]:
        key = secrets.token_hex(8)
        return await rpc(token, "tools/call", {"name": name, "arguments": given}, key)

    unlimited = {
        "programs": -1,
        "open_jobs": -1,
        "webhooks": -1,
        "exports_per_day": -1,
        "active_campaigns": -1,
    }

    async def entitlements(_: str) -> Entitlements:
        return Entitlements(plan="moaref-local", limits=unlimited)

    async def integration_call(**_: Any) -> dict[str, Any]:
        return {"url": "https://example.com/post"}

    async def register_prompt(*_: Any) -> dict[str, Any]:
        return {"version": 1}

    async def run_prompt(**_: Any) -> dict[str, Any]:
        return {"output": {}}  # nothing usable: the ready-made text answers

    core = app.state.platform
    monkeypatch.setattr(core, "entitlements", entitlements)
    monkeypatch.setattr(core, "integration_call", integration_call, raising=False)
    monkeypatch.setattr(core, "register_prompt", register_prompt, raising=False)
    monkeypatch.setattr(core, "run_prompt", run_prompt, raising=False)
    # one address applies once per tool here, more often than the public form allows
    monkeypatch.setattr(app.state, "counters", WithoutRateLimits(app.state.counters))
    people = People(client)
    member_id = await member(app, people)
    tools = (await rpc("owner", "tools/list", {}))["tools"]
    assert {t["name"] for t in tools} == set(CATALOG)
    assert set(ACTIONS) <= set(CATALOG)
    failed: dict[str, str] = {}
    for number, tool in enumerate(tools):
        name = tool["name"]
        if name in NOT_CALLED:
            continue
        w = await world(people, member_id, name)
        if name == "add_suggested_jobs":
            async with system_session(app.state.sessionmaker) as db:
                suggested = await suggest_from_source(
                    db,
                    tenant_id=ORG,
                    source="kadr",
                    external_ref=secrets.token_hex(10),
                    title="پشتیبانی مشتری",
                )
                assert suggested
                w["suggestion_ids"] = [suggested.id]
        # what an employee does for themselves is called as that employee
        # (the step of a recruiter is asked for by a recruiter)
        own = CATALOG[name][1].startswith("moaref.me:") and name != "open_person_step"
        who = "reza" if own else "owner"
        _, options = choices(tool)
        for option in options:
            label = f"{name} {option}".strip()
            try:
                given = arguments(tool, w, table(w).get(name, {}))
            except NoValueError as exc:
                failed[label] = f"no value for {exc}"
                continue
            token = f"{who}|agent_{number // 20}"
            bare = partial(plain, token, name)
            if wrong := await addresses(ACTIONS.get(name), option, given, bare):
                failed[f"{label} address"] = wrong
            ask = partial(rpc, token, "tools/call", {"name": name, "arguments": given}, label)
            result = await ask()
            if result.get("isError"):
                said = str(result["content"][0]["text"])
                if refused({"error": said}) or "Error executing" in said:
                    failed[label] = said[:400]
            elif not tool["annotations"]["readOnlyHint"]:
                if name in ACTIONS:
                    answer = result["structuredContent"]
                    assert answer["status"] == "done", label
                    assert answer["action"] == name, label
                if wrong := await repeats(ask, result):
                    failed[label] = wrong
    assert failed == {}
    assert set(NOT_CALLED) <= {t["name"] for t in tools}


async def test_workspace_jobs(client: AsyncClient) -> None:
    owner = People(client)
    marker = secrets.token_hex(6)
    program = await owner("owner", "POST", "/v1/programs", {"name": "پاداش " + marker})
    await owner(
        "owner",
        "POST",
        "/v1/jobs",
        {
            "program_id": program["id"],
            "title": "برنامه‌نویس " + marker,
            "city": "تهران",
            "status": "draft",
        },
    )

    found = await client.post(
        "/mcp/",
        headers={
            "accept": "application/json, text/event-stream",
            "authorization": "Bearer owner",
            "x-resana-org": ORG,
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search_records", "arguments": {"q": "برنامه", "limit": 1}},
        },
    )
    assert found.is_success, found.text
    page = found.json()["result"]["structuredContent"]
    assert page["total"] >= 1
    (row,) = page["items"]
    assert row["url"].endswith(f"/jobs/{row['id']}")
    assert set(row) == {"id", "title", "kind", "note", "url"}
