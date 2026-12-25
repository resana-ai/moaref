"""A refused event cannot block others. An outage must preserve events for retry.

The relay receives real Kafka client errors. Moaref's Core client talks to a test
service that returns the same responses as Core.
"""

from types import SimpleNamespace
from typing import Any

import anyio
import asyncpg
import httpx
import pytest
from aiokafka.errors import (
    KafkaConnectionError,
    KafkaTimeoutError,
    MessageSizeTooLargeError,
    PolicyViolationError,
    UnknownTopicOrPartitionError,
)
from alembic import command
from fastapi import FastAPI
from pydantic import AnyHttpUrl
from sqlalchemy import delete, select, text

from moaref_api.db import create_sessionmaker, system_session
from moaref_api.events.consumer import ATTEMPTS, Handler, again, process
from moaref_api.events.handlers import HANDLERS
from moaref_api.events.relay import relay_once
from moaref_api.migrate import config
from moaref_api.models.platform import OutboxEvent, ProcessedEvent
from moaref_api.platform.http import HttpPlatform
from moaref_api.settings import get_settings
from moaref_api.worker import dispatch_inline
from moaref_common.cloudevents import dumps, make_event

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class Bus:
    """Kafka: takes what it can, and fails with the client's own errors for the rest."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.wrong: dict[str, Exception] = {}
        self.down: Exception | None = None

    async def send_and_wait(
        self, topic: str, value: bytes, key: bytes, headers: list[tuple[str, bytes]]
    ) -> None:
        wrong = self.down or self.wrong.get(value.decode()) or self.wrong.get(topic)
        if wrong is not None:
            raise wrong
        self.sent.append(value.decode())


class Core:
    """403 for a company that removed the product; ``answers`` come first, one for each call."""

    def __init__(self) -> None:
        self.answers: list[int | Exception] = []
        self.token = 200
        self.lines: list[tuple[str, str]] = []
        self.answered: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(self.token, json={"access_token": "t", "expires_in": 3600})
        answer = self.answers.pop(0) if self.answers else 200
        if isinstance(answer, Exception):
            raise answer
        if answer != 200:
            return httpx.Response(answer, json={})
        org = request.url.path.split("/")[-1]
        if request.url.path.endswith("/audit/events"):
            org = request.headers["X-Resana-Org"]
            self.lines.append((org, request.headers["Idempotency-Key"]))
        if request.url.path.endswith("/result"):
            self.answered.append(request.url.path.split("/")[-2])
        if org == "org_gone":
            return httpx.Response(403, json={"code": "CORE_ORG_NOT_INSTALLED"})
        if org == "org_odd":
            return httpx.Response(422, json={"code": "CORE_VALIDATION_ERROR"})
        return httpx.Response(200, json={"items": []})

    def client(self) -> HttpPlatform:
        settings = get_settings().model_copy(
            update={
                "platform_api_url": AnyHttpUrl("http://core/platform/v1"),
                "platform_token_url": AnyHttpUrl("http://core/token"),
            }
        )
        client = HttpPlatform(settings)
        client._http = httpx.AsyncClient(
            base_url="http://core/platform/v1", transport=httpx.MockTransport(self)
        )
        return client


async def store(app: FastAPI, *events: tuple[str, str]) -> None:
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(delete(OutboxEvent))
        for at, (name, key) in enumerate(events):
            topic = "moaref.lost" if name.startswith("lost") else "moaref.thing"
            session.add(OutboxEvent(id=f"evt_{at}", topic=topic, key=key, payload=name.encode()))
            await session.flush()


async def waiting(app: FastAPI) -> list[str]:
    async with system_session(app.state.sessionmaker) as session:
        query = select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
        rows = (await session.scalars(query.order_by(OutboxEvent.id))).all()
        return [row.payload.decode() for row in rows]


async def test_an_event_that_fails_alone_holds_up_only_its_own_record(app: FastAPI) -> None:
    db, bus = app.state.sessionmaker, Bus()
    await store(
        app,
        ("a1", "a"),
        ("huge", "b"),
        ("b2", "b"),
        ("c1", "c"),
        ("lost1", "e"),
        ("c2", "c"),
        ("d1", "d"),
    )
    bus.wrong = {
        "huge": MessageSizeTooLargeError("over the limit"),
        "c1": PolicyViolationError(),
        "moaref.lost": UnknownTopicOrPartitionError(),
    }
    while await relay_once(db, bus, batch=2):  # the ones that wait do not fill the batch
        pass
    assert bus.sent == ["a1", "b2", "d1"]
    assert await waiting(app) == ["c1", "lost1", "c2"]

    bus.wrong = {}
    assert await relay_once(db, bus) == 3
    assert bus.sent == ["a1", "b2", "d1", "c1", "lost1", "c2"]


@pytest.mark.parametrize("outage", [KafkaConnectionError(), KafkaTimeoutError()])
async def test_nothing_is_lost_or_sent_twice_while_kafka_is_away(
    app: FastAPI, outage: Exception
) -> None:
    db, bus = app.state.sessionmaker, Bus()
    await store(app, ("a1", "a"), ("a2", "a"), ("b1", "b"))
    bus.wrong = {"a2": outage}
    assert await relay_once(db, bus) == 1
    bus.wrong, bus.down = {}, outage
    assert await relay_once(db, bus) == 0
    assert await waiting(app) == ["a2", "b1"]
    bus.down = None
    assert await relay_once(db, bus) == 2
    assert bus.sent == ["a1", "a2", "b1"]


async def test_the_consumer_waits_for_core_and_sets_aside_what_is_refused(app: FastAPI) -> None:
    core, stop, done = Core(), anyio.Event(), list[str]()
    platform = core.client()
    tries: list[str] = []

    async def handler(session: Any, platform: Any, event: dict[str, Any]) -> None:
        tries.append(event["subject"])
        if event["subject"] == "broken":
            raise RuntimeError("this one always fails")
        await platform._call("GET", f"/orgs/{event['tenantid']}")
        done.append(event["subject"])

    async def consume(subject: str, org: str) -> bool:
        event = make_event(
            type="core.job.closed", source="core", subject=subject, data={}, tenant_id=org
        )
        record = SimpleNamespace(topic="core.job", partition=0, offset=1, value=dumps(event))
        handlers: dict[str, Any] = {"core.job.closed": handler}
        return await process(
            app.state.sessionmaker, platform, handlers, record, stop=stop, pause=0.01
        )

    assert await consume("gone", "org_gone")
    assert await consume("odd", "org_odd")
    assert tries == ["gone", "odd"]
    assert await consume("broken", "org_here")
    assert tries.count("broken") == ATTEMPTS

    core.answers = [503, 503, 503, 502, httpx.ConnectError("away"), httpx.ReadTimeout("slow")] * 5
    assert await consume("first", "org_here")
    assert await consume("second", "org_here")
    assert done == ["first", "second"]
    assert tries.count("first") > ATTEMPTS

    core.answers = [503] * 1000
    async with anyio.create_task_group() as tasks:

        async def stopped() -> None:
            assert not await consume("third", "org_here")

        tasks.start_soon(stopped)
        await anyio.sleep(0.1)
        stop.set()
    assert "third" not in done


async def test_without_kafka_an_event_waits_for_core_too(app: FastAPI) -> None:
    db, core, seen = app.state.sessionmaker, Core(), list[str]()
    async with system_session(db) as session:
        await session.execute(delete(OutboxEvent))
        for subject, key in (("a1", "a"), ("a2", "a"), ("b1", "b")):
            event = make_event(
                type="moaref-int.test.asked", source="moaref", subject=subject, data={}
            )
            row = OutboxEvent(
                id=event["id"], topic="moaref-int.test", key=key, payload=dumps(event)
            )
            session.add(row)
            await session.flush()

    async def handler(session: Any, platform: Any, event: dict[str, Any]) -> None:
        await platform._call("GET", "/orgs/org_here")
        seen.append(event["subject"])

    platform = core.client()
    handlers: dict[str, Handler] = {"moaref-int.test.asked": handler}
    core.answers = [503] * 3
    assert await dispatch_inline(db, platform, handlers) == 1
    assert seen == ["b1"]
    assert await dispatch_inline(db, platform, handlers) == 2
    assert seen == ["b1", "a1", "a2"]


AGAIN = "UPDATE outbox SET refused = NULL, published_at = NULL WHERE key = :key"  # the runbook's


async def marks(app: FastAPI) -> dict[str, tuple[str | None, bool]]:
    """What the operator sees: the mark of each row, and whether it is still open."""
    async with system_session(app.state.sessionmaker) as session:
        rows = (await session.scalars(select(OutboxEvent))).all()
        return {row.key: (row.refused, row.published_at is None) for row in rows}


async def test_what_is_set_aside_is_found_counted_and_sent_again(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    db, bus = app.state.sessionmaker, Bus()
    await store(app, ("huge", "b"))
    bus.wrong = {"huge": MessageSizeTooLargeError("over the limit")}
    assert await relay_once(db, bus) == 1
    assert await marks(app) == {"b": ("entry", False)}
    numbers = (await client.get("/metrics")).text
    assert 'moaref_outbox_refused{kind="entry"} 1.0' in numbers
    assert 'moaref_outbox_refused{kind="deletion"} 0.0' in numbers
    assert "moaref_outbox_oldest_waiting_seconds 0.0" in numbers

    bus.wrong = {}
    async with system_session(db) as session:
        await session.execute(text(AGAIN), {"key": "b"})
        await session.execute(text("UPDATE outbox SET created_at = now() - interval '1 hour'"))
    waited = (await client.get("/metrics")).text.split("moaref_outbox_oldest_waiting_seconds ")[-1]
    assert float(waited.split()[0]) > 3500
    assert await relay_once(db, bus) == 1
    assert bus.sent == ["huge"]
    assert await marks(app) == {"b": (None, False)}
    assert 'moaref_outbox_refused{kind="entry"} 0.0' in (await client.get("/metrics")).text


async def test_a_request_about_a_persons_data_stays_open_until_it_is_done(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    db, bus, core, done = app.state.sessionmaker, Bus(), Core(), list[str]()
    await store(app)
    platform = core.client()
    broken = True

    async def handler(session: Any, platform: Any, event: dict[str, Any]) -> None:
        if broken:
            raise RuntimeError("a fault of our own")
        done.append(event["subject"])

    handlers: Any = {"core.dsr.requested": handler, "core.job.closed": handler}
    for kind, subject in (("core.dsr.requested", "dsr_1"), ("core.job.closed", "job_1")):
        event = make_event(type=kind, source="core", subject=subject, data={}, tenant_id="org_x")
        record = SimpleNamespace(topic="core.x", partition=0, offset=1, value=dumps(event))
        for _ in range(2):  # read twice, it is still one row
            assert await process(
                app.state.sessionmaker, platform, handlers, record, stop=anyio.Event(), pause=0.001
            )
    left = {"dsr_1": ("deletion", True), "job_1": ("entry", False)}
    assert await marks(app) == left
    assert 'moaref_outbox_refused{kind="deletion"} 1.0' in (await client.get("/metrics")).text

    assert await relay_once(db, bus) == 0  # never on the bus
    assert await again(app.state.sessionmaker, platform, handlers) == 0
    assert (await marks(app), bus.sent) == (left, [])

    broken = False
    assert await again(app.state.sessionmaker, platform, handlers) == 1
    assert done == ["dsr_1"]
    async with system_session(db) as session:
        await session.execute(text(AGAIN), {"key": "job_1"})
    assert await again(app.state.sessionmaker, platform, handlers) == 1
    assert await again(app.state.sessionmaker, platform, handlers) == 0
    assert done == ["dsr_1", "job_1"]
    assert await marks(app) == {"dsr_1": (None, False), "job_1": (None, False)}
    assert 'moaref_outbox_refused{kind="deletion"} 0.0' in (await client.get("/metrics")).text


async def test_a_deletion_is_kept_although_core_refuses_our_answer(app: FastAPI) -> None:
    core = Core()
    await store(app)
    platform = core.client()
    data = {"dsr_id": "dsr_2", "kind": "delete", "subject": {"phones": ["+989121112233"]}}
    event = make_event(type="core.dsr.requested", source="core", subject="dsr_2", data=data)
    record = SimpleNamespace(topic="core.dsr", partition=0, offset=1, value=dumps(event))
    core.answers = [403]
    assert await process(app.state.sessionmaker, platform, HANDLERS, record, stop=anyio.Event())
    async with system_session(app.state.sessionmaker) as session:
        handled = await session.scalar(
            select(ProcessedEvent.id).where(ProcessedEvent.id == event["id"])
        )
    assert handled == event["id"]  # the deletion is committed; only the answer is open
    assert await marks(app) == {"dsr_2": ("deletion", True)}
    core.answers = [404]
    assert await again(app.state.sessionmaker, platform, HANDLERS) == 0
    assert await marks(app) == {"dsr_2": ("deletion", True)}
    core.answers = [503, 503, 503]  # away: tried again, whatever the mark says
    assert await again(app.state.sessionmaker, platform, HANDLERS) == 0
    assert core.answered == []
    assert await again(app.state.sessionmaker, platform, HANDLERS) == 1
    assert core.answered == ["dsr_2"]
    assert await marks(app) == {"dsr_2": (None, False)}


async def test_rows_that_waited_in_the_version_before_are_sent_once(
    local_urls: tuple[str, str],
) -> None:
    """The step before the mark existed, with rows still waiting: up, sent once, down, up again."""
    bus = Bus()

    async def move(step: Any, target: str) -> None:
        await anyio.to_thread.run_sync(step, config(local_urls[0]), target)

    async def send() -> int:
        engine, db = create_sessionmaker(local_urls[1])
        try:
            return await relay_once(db, bus)
        finally:
            await engine.dispose()

    owner = await asyncpg.connect(local_urls[0].replace("+asyncpg", ""))
    insert = (
        "INSERT INTO outbox (id, topic, key, payload, created_at) "
        "VALUES ($1, $2, $1, convert_to($1::varchar, 'UTF8'), now() - interval '1 hour')"
    )
    try:
        await owner.execute("DELETE FROM outbox")
        await move(command.downgrade, "0004")
        await owner.execute(insert, "evt_a", "moaref.thing")
        await owner.execute(insert, "evt_b", "moaref.thing")
        await move(command.upgrade, "head")
        assert await send() == 2
        assert await send() == 0
        await owner.execute(insert, "evt_c", "moaref.thing")
        await owner.execute(insert, "dsr_3", "core-dsr-answers")
        await move(command.downgrade, "0004")
        await move(command.upgrade, "head")
        assert await send() == 1
        rows = await owner.fetch("SELECT id FROM outbox WHERE published_at IS NOT NULL ORDER BY id")
        assert [row["id"] for row in rows] == ["dsr_3", "evt_a", "evt_b", "evt_c"]
    finally:
        await move(command.upgrade, "head")
        await owner.execute("DELETE FROM outbox")
        await owner.close()
    assert bus.sent == ["evt_a", "evt_b", "evt_c"]
