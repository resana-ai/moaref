"""Building blocks for Moaref's integration tests: a program with terms and a job, members who
joined through their invitation, the worker drained between steps."""

import asyncio
import json
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import jsonschema
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from moaref_api import worker
from moaref_api.db import system_session
from moaref_api.models.member import MemberInvitation
from moaref_api.models.referral import CandidateInvite, Referral
from moaref_api.services import tokens
from moaref_common.cloudevents import dumps, loads, make_event, topic_of

TERMS = "## قوانین برنامه‌ی معرفی\n\nپاداش پس از پایان دوره‌ی آزمایشی و تأیید اشتغال پرداخت می‌شود."
REWARD = 150_000_000


async def drain(app: FastAPI) -> int:
    """Run the worker until the internal queues are empty (it calls the real Core)."""
    return await worker.drain(app.state.sessionmaker, app.state.platform)


async def make_program(
    client: AsyncClient, as_user: Callable[..., Any], *, reward: int = REWARD, **extra: Any
) -> dict[str, Any]:
    as_user("usr_admin")
    created = await client.post(
        "/v1/programs",
        json={"name": "برنامه‌ی معرفی ۱۴۰۵", "default_reward": {"amount": reward}, **extra},
    )
    assert created.status_code == 201, created.text
    program = created.json()
    published = await client.post(
        f"/v1/programs/{program['id']}/terms",
        json={"body_md": TERMS, "change_summary": "نسخه‌ی اول"},
    )
    assert published.status_code == 201, published.text
    activated = await client.post(f"/v1/programs/{program['id']}/activate")
    assert activated.status_code == 200, activated.text
    return dict(activated.json())


async def make_job(
    client: AsyncClient,
    as_user: Callable[..., Any],
    program_id: str,
    *,
    title: str = "برنامه‌نویس اندروید",
    **extra: Any,
) -> dict[str, Any]:
    as_user("usr_admin")
    body = {
        "program_id": program_id,
        "title": title,
        "department": "فنی",
        "city": "تهران",
        "status": "open",
        "resume_required": False,
        **extra,
    }
    created = await client.post("/v1/jobs", json=body)
    assert created.status_code == 201, created.text
    return dict(created.json())


async def join_member(
    app: FastAPI,
    client: AsyncClient,
    as_user: Callable[..., Any],
    *,
    user: str = "usr_member",
    name: str = "رضا کریمی",
    mobile: str = "09120000005",
    department: str = "فروش",
    code: str = "1001",
    accept: bool = True,
) -> dict[str, Any]:
    """HR invites, the person signs in and redeems the invitation, then accepts the terms."""
    as_user("usr_admin")
    invited = await client.post(
        "/v1/members",
        json={"name": name, "mobile": mobile, "department": department, "employee_code": code},
    )
    assert invited.status_code == 201, invited.text
    member = invited.json()
    async with system_session(app.state.sessionmaker) as session:
        invitation = await session.scalar(
            select(MemberInvitation).where(MemberInvitation.member_id == member["id"])
        )
        assert invitation is not None
        token = tokens.member_invite(invitation)
    as_user(user)
    joined = await client.post("/v1/members/join", json={"token": token})
    assert joined.status_code == 200, joined.text
    if accept:
        me = (await client.get("/v1/me")).json()
        for program in me["programs"]:
            accepted = await client.post(
                "/v1/me/terms/accept",
                json={"program_id": program["id"], "version": program["terms_version"]},
            )
            assert accepted.status_code == 200, accepted.text
    return dict(member)


async def invite_token(app: FastAPI, referral_id: str) -> str:
    async with system_session(app.state.sessionmaker) as session:
        invite = await session.get(CandidateInvite, referral_id)
        assert invite is not None
        return tokens.candidate_invite(invite)


async def status_token(app: FastAPI, referral_id: str) -> str:
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        return tokens.candidate_status(referral)


async def apply_via_link(
    client: AsyncClient,
    as_user: Callable[..., Any],
    code: str,
    *,
    candidate: str = "usr_sina",
    name: str = "سینا محمدی",
    **extra: Any,
) -> dict[str, Any]:
    as_user(candidate, org=None)
    applied = await client.post(
        f"/v1/public/apply/{code}", json={"name": name, "consent": True, **extra}
    )
    assert applied.status_code == 200, applied.text
    return dict(applied.json())


async def from_bus(
    app: FastAPI,
    people: Any,
    event_type: str,
    match: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """Read the first ``event_type`` event on the bus (Redpanda, where Core publishes) that
    ``match`` accepts and hand it to Moaref's consumer, as ``python -m moaref_api.events.consumer``
    does in a cluster. Returns the CloudEvent."""
    from aiokafka import AIOKafkaConsumer

    from moaref_api.events.consumer import handle
    from moaref_api.events.handlers import HANDLERS

    consumer = AIOKafkaConsumer(
        topic_of(event_type),
        bootstrap_servers=people.core.kafka,
        group_id=f"moaref-test-{uuid.uuid4().hex}",
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )
    await consumer.start()
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            batch = await consumer.getmany(timeout_ms=500)
            for records in batch.values():
                for record in records:
                    event = loads(record.value)
                    if event["type"] == event_type and (match is None or match(event)):
                        await handle(
                            app.state.sessionmaker, app.state.platform, HANDLERS, record.value
                        )
                        return dict(event)
    finally:
        await consumer.stop()
    raise AssertionError(f"no {event_type} event on the bus that matches")


CONSUMED = Path(__file__).resolve().parents[4] / "contracts" / "events" / "consumed"


def check_consumed(event_type: str, data: dict[str, Any]) -> None:
    """The data must be what the publishing product's own contract allows (copied into
    contracts/events/consumed/ from its repository): Moaref is tested on real payloads."""
    contract = CONSUMED / f"{event_type}.json"
    if event_type.startswith("core."):
        return  # Core runs here: its events come from Core, but for what cannot run (ClamAV)
    schema = json.loads(contract.read_text())
    if "data" in schema.get("properties", {}):  # a whole CloudEvent: its data part
        schema = schema["properties"]["data"]
    jsonschema.Draft202012Validator(schema).validate(data)


async def publish(
    app: FastAPI, people: Any, event_type: str, data: dict[str, Any], org: str = "org_test"
) -> dict[str, Any]:
    """Another product (Kadr, Fori, Pazira: they do not run here) publishes ``event_type`` to the
    bus, and Moaref's consumer takes it from there. The data is checked against that product's
    published contract first. Returns the CloudEvent."""
    from aiokafka import AIOKafkaProducer

    check_consumed(event_type, data)
    event = make_event(
        type=event_type,
        source=event_type.split(".", 1)[0],
        subject=str(next(iter(data.values()), "x")),
        data=data,
        tenant_id=people.org(org),
    )
    producer = AIOKafkaProducer(bootstrap_servers=people.core.kafka)
    await producer.start()
    try:
        await producer.send_and_wait(topic_of(event_type), dumps(event), key=event["id"].encode())
    finally:
        await producer.stop()
    return await from_bus(app, people, event_type, lambda e: e["id"] == event["id"])


PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def ats_endpoint(people: Any, status: str = "200") -> tuple[str, str]:
    """An ATS that takes referrals by webhook, on the receiver container (tests/receiver.py):
    its URL and the path it records requests under. ``status`` is the answer to each call
    in turn (``503,200``: down once, then up)."""
    path = f"/ats/{uuid.uuid4().hex[:12]}"
    return f"{people.core.receiver}{path}?status={status}", path


# ---- MCP: JSON-RPC over Streamable HTTP, and the person's side of an agent's request ----------

MCP_HEADERS = {
    "accept": "application/json, text/event-stream",
    "content-type": "application/json",
    "x-resana-org": "org_test",
}


async def rpc(
    http: AsyncClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    path: str = "/mcp/",
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """One JSON-RPC request to an MCP server; its ``result``."""
    response = await http.post(
        path,
        headers={**MCP_HEADERS, **(headers or {})},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "result" in body, body
    return dict(body["result"])


async def mcp_call(http: AsyncClient, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return await rpc(http, "tools/call", {"name": name, "arguments": arguments})


async def core_api(people: Any, key: str, method: str, path: str, **kwargs: Any) -> Any:
    """The person's own call to Core's Platform API (their token, organisation org_test)."""
    person = people.person(key)
    token = await asyncio.to_thread(people.core.token, person, "openid profile")
    async with httpx.AsyncClient(base_url=people.core.platform_url, timeout=10) as core:
        answer = await core.request(
            method,
            path,
            headers={"Authorization": f"Bearer {token}", "X-Resana-Org": people.org("org_test")},
            **kwargs,
        )
    assert answer.status_code < 300, answer.text
    return answer.json()


async def decide(
    people: Any,
    key: str,
    approval_id: str,
    decision: str = "approve",
    edits: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The person decides an agent's request in Resana (their bell, or a bot's buttons); an
    agent never can."""
    body: dict[str, Any] = {"decision": decision, **({"edits": edits} if edits else {})}
    return dict(
        await core_api(people, key, "POST", f"/approvals/{approval_id}/decision", json=body)
    )


async def let_agent(
    people: Any, key: str, agent: str, mode: str, caps: dict[str, int] | None = None
) -> None:
    """The person sets how freely this agent acts for them, in Resana's agent settings (Core
    asks for a fresh sign-in first; their earlier tokens are dropped)."""
    await asyncio.to_thread(people.core.sign_in_again, people.person(key))
    await core_api(
        people,
        key,
        "PUT",
        f"/agents/autonomy-profiles/{agent}",
        json={"mode": mode, "scope": "me", "caps": caps or {}},
    )
