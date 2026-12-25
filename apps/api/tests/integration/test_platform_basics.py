"""Platform basics against PostgreSQL 18.

Health, /v1/me, auth errors, idempotency, RLS, outbox relay and consumers (MCP: test_mcp.py).
"""

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI, Response
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from sqlalchemy import select, text

from moaref_api.db import system_session, tenant_session
from moaref_api.events.consumer import handle
from moaref_api.events.handlers import HANDLERS
from moaref_api.events.outbox import audit, emit
from moaref_api.events.relay import relay_once
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.platform import OutboxEvent
from moaref_common.cloudevents import dumps, make_event

from .helpers import from_bus

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_health(client: AsyncClient) -> None:
    assert (await client.get("/livez")).json() == {"status": "ok"}
    assert (await client.get("/readyz")).json() == {"status": "ok"}
    metrics = await client.get("/metrics")
    assert "http_server_request_duration_seconds" in metrics.text


async def test_me_reports_orgs_and_relations(
    client: AsyncClient, as_user: Callable[..., Any], people: Any
) -> None:
    me = (await client.get("/v1/me")).json()
    assert me["name"] == "نگار احمدی"
    assert me["org_id"] == people.org("org_test")
    # Core: an owner also counts as admin; Moaref's own roles are given explicitly (HR access
    # comes with owner and admin, see access.LEVELS)
    assert set(me["relations"]) == {"owner", "admin", "member"}
    assert me["member"] is None  # HR, not a referrer
    as_user("usr_member")
    assert (await client.get("/v1/me")).json()["relations"] == ["member"]


async def test_unauthenticated_requests_get_a_problem(app: FastAPI) -> None:
    app.dependency_overrides.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        response = await anon.get("/v1/me", headers={"Accept-Language": "en"})
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["title"] == "Authentication required"


class Note(BaseModel):
    text: str


async def test_idempotency_key_replays_and_rejects_reuse(app: FastAPI, client: AsyncClient) -> None:
    calls: list[str] = []
    router = APIRouter(route_class=IdempotentRoute)

    @router.post("/v1/_notes", status_code=201)
    async def create_note(note: Note, response: Response) -> dict[str, str]:
        calls.append(note.text)
        response.headers["ETag"] = '"1"'
        return {"id": f"note_{len(calls)}", "text": note.text}

    app.include_router(router)
    key = {"Idempotency-Key": str(uuid.uuid4())}
    first = await client.post("/v1/_notes", json={"text": "سلام"}, headers=key)
    again = await client.post("/v1/_notes", json={"text": "سلام"}, headers=key)
    assert first.status_code == again.status_code == 201
    assert again.json() == first.json()
    assert again.headers["etag"] == '"1"'
    assert again.headers["idempotent-replayed"] == "true"
    assert calls == ["سلام"]
    reused = await client.post("/v1/_notes", json={"text": "دیگر"}, headers=key)
    assert reused.status_code == 422
    assert reused.json()["code"] == "idempotency_key_reused"
    no_key = await client.post("/v1/_notes", json={"text": "بدون کلید"})
    assert no_key.status_code == 201
    assert len(calls) == 2


async def test_row_level_security_isolates_tenants(
    app: FastAPI, database_urls: tuple[str, str]
) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    owner = create_async_engine(database_urls[0])
    async with owner.begin() as conn:
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS rls_probe "
                "(id text primary key, tenant_id text not null)"
            )
        )
        await conn.execute(text("ALTER TABLE rls_probe ENABLE ROW LEVEL SECURITY"))
        await conn.execute(text("ALTER TABLE rls_probe FORCE ROW LEVEL SECURITY"))
        await conn.execute(text("DROP POLICY IF EXISTS tenant_isolation ON rls_probe"))
        from moaref_api.migrations.rls import POLICY

        await conn.execute(
            text(
                f"CREATE POLICY tenant_isolation ON rls_probe "
                f"USING ({POLICY}) WITH CHECK ({POLICY})"
            )
        )
        await conn.execute(text("GRANT SELECT, INSERT ON rls_probe TO moaref_app"))
    await owner.dispose()

    sessionmaker = app.state.sessionmaker
    async with tenant_session(sessionmaker, "org_a") as session:
        await session.execute(text("INSERT INTO rls_probe VALUES ('a1', 'org_a')"))
    async with tenant_session(sessionmaker, "org_b") as session:
        await session.execute(text("INSERT INTO rls_probe VALUES ('b1', 'org_b')"))
        assert (await session.execute(text("SELECT id FROM rls_probe"))).scalars().all() == ["b1"]
    with pytest.raises(Exception, match="row-level security"):
        async with tenant_session(sessionmaker, "org_b") as session:
            await session.execute(text("INSERT INTO rls_probe VALUES ('x', 'org_a')"))
    async with sessionmaker() as session:
        assert (await session.execute(text("SELECT count(*) FROM rls_probe"))).scalar_one() == 0
    async with system_session(sessionmaker) as session:
        assert (await session.execute(text("SELECT count(*) FROM rls_probe"))).scalar_one() == 2


async def test_outbox_is_relayed_once(app: FastAPI, people: Any) -> None:
    """Moaref's outbox goes to the real bus (Redpanda), once."""
    from aiokafka import AIOKafkaProducer

    sessionmaker = app.state.sessionmaker
    org = people.org("org_test")
    async with tenant_session(sessionmaker, org) as session:
        event_id = emit(
            session,
            type="moaref.thing.created",
            subject="thg_1",
            data={"thing_id": "thg_1"},
            tenant_id=org,
        )
        audit(
            session,
            tenant_id=org,
            actor=people.uid("usr_admin"),
            action="thing.create",
            target="thg_1",
        )
    producer = AIOKafkaProducer(bootstrap_servers=people.core.kafka)
    await producer.start()
    try:
        assert await relay_once(sessionmaker, producer) >= 2
        assert await relay_once(sessionmaker, producer) == 0
    finally:
        await producer.stop()
    event = await from_bus(app, people, "moaref.thing.created", lambda e: e["id"] == event_id)
    assert event["tenantid"] == org
    async with system_session(sessionmaker) as session:
        row = await session.get(OutboxEvent, event_id)
        assert row is not None
        assert row.published_at is not None
        assert (
            await session.scalars(select(OutboxEvent.id).where(OutboxEvent.published_at.is_(None)))
        ).all() == []


async def test_consumers_are_idempotent_and_answer_dsr(app: FastAPI, people: Any) -> None:
    """A person asks Resana for their data; Core asks every product on the bus and Moaref
    answers once, however often the event arrives."""
    member = people.person("usr_member")
    asked = await asyncio.to_thread(people.core.request_dsr, member, "access")
    event = await from_bus(
        app, people, "core.dsr.requested", lambda e: e["data"]["dsr_id"] == asked
    )
    platform = app.state.platform
    assert not await handle(app.state.sessionmaker, platform, HANDLERS, dumps(event))
    unknown = make_event(type="core.unknown.thing", source="x", subject="y", data={})
    assert not await handle(app.state.sessionmaker, platform, HANDLERS, dumps(unknown))
    mine = next(r for r in people.core.my_dsr(member) if r["id"] == asked)
    assert "moaref" in mine["products"]


async def test_system_session_sees_outbox(app: FastAPI) -> None:
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.scalars(select(OutboxEvent.id).limit(1))).first() is not None
