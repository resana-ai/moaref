"""The Moaref worker (``python -m moaref_api.worker``): everything that must not slow a request.

- **Outbox → Kafka** (relay) and **Kafka → handlers** (consumer) when ``MOAREF_KAFKA_BOOTSTRAP``
  is set. Without Kafka (laptops, CI) internal events are dispatched straight from the outbox, so
  invitations, notifications, deliveries and imports work the same way.
- **Loops**: due ATS deliveries (5 s), referrer status notifications (30 s), campaign start/end
  (60 s) and the leaderboard (5 min). Daily and hourly jobs run as CronJobs
  (``python -m moaref_api.jobs <name>``).
"""

import signal
from collections.abc import Awaitable, Callable

import anyio
import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from moaref_api.db import SessionMaker, create_sessionmaker, system_session
from moaref_api.events.aside import OWN
from moaref_api.events.consumer import CONSUMER, Handler
from moaref_api.events.delivery import core_says, kind_of
from moaref_api.events.handlers import HANDLERS
from moaref_api.models.platform import OutboxEvent, ProcessedEvent
from moaref_api.platform import Platform
from moaref_api.services import campaigns, review, sync
from moaref_api.services import rewards as reward_service
from moaref_api.settings import get_settings
from moaref_common.cloudevents import loads
from moaref_common.logs import configure_logging

log = structlog.get_logger()

INTERNAL_PREFIX = "moaref-int."


async def dispatch_inline(
    sessionmaker: SessionMaker,
    platform: Platform,
    handlers: dict[str, Handler] | None = None,
    batch: int = 100,
) -> int:
    """Without Kafka: run internal events from the outbox in commit order and mark every row
    published (public events have nowhere to go locally). Each event has its own savepoint. While
    Core is away an event waits, and with it the later ones of the same record."""
    table = handlers or HANDLERS
    handled = 0
    waiting: set[str] = set()
    async with system_session(sessionmaker) as session:
        rows = (
            await session.scalars(
                select(OutboxEvent)
                .where(OutboxEvent.published_at.is_(None), OutboxEvent.topic.not_in(OWN))
                .order_by(OutboxEvent.created_at, OutboxEvent.id)
                .limit(batch)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            key = row.key
            if key in waiting:
                continue
            row.published_at = func.now()
            if not row.topic.startswith(INTERNAL_PREFIX):
                continue
            event = loads(row.payload)
            handler = table.get(event["type"])
            if handler is None:
                continue
            try:
                async with session.begin_nested():
                    inserted = await session.execute(
                        insert(ProcessedEvent)
                        .values(id=event["id"], consumer=CONSUMER)
                        .on_conflict_do_nothing()
                        .returning(ProcessedEvent.id)
                    )
                    if inserted.scalar_one_or_none() is not None:
                        await handler(session, platform, event)
                        handled += 1
            except Exception as exc:  # one bad event must not stop the queue
                about = {"type": event["type"], "event_id": event["id"]}
                if core_says(exc) == "away":
                    log.warning("inline_event_waits", error=type(exc).__name__, **about)
                    row.published_at = None
                    waiting.add(key)
                    continue
                row.refused = kind_of(row.payload)
                log.exception("inline_event_failed", kind=row.refused, **about)
    return handled


async def drain(sessionmaker: SessionMaker, platform: Platform, *, rounds: int = 20) -> int:
    """Process internal events until the outbox is quiet (tests, seed, local runs)."""
    total = 0
    for _ in range(rounds):
        handled = await dispatch_inline(sessionmaker, platform)
        async with system_session(sessionmaker) as session:
            left = await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.published_at.is_(None),
                    OutboxEvent.topic.like(f"{INTERNAL_PREFIX}%"),
                )
            )
        total += handled
        if not left:
            break
    return total


async def deliveries_once(sessionmaker: SessionMaker, platform: Platform) -> int:
    async with system_session(sessionmaker) as session:
        return await sync.process_due(session, platform, sync.http_client())


async def notify_once(sessionmaker: SessionMaker, platform: Platform) -> int:
    async with system_session(sessionmaker) as session:
        return await review.notify_status_changes(session)


async def campaigns_once(sessionmaker: SessionMaker, platform: Platform) -> int:
    async with system_session(sessionmaker) as session:
        return await campaigns.tick(session)


async def leaderboard_once(sessionmaker: SessionMaker, platform: Platform) -> int:
    async with system_session(sessionmaker) as session:
        return await reward_service.refresh_leaderboard(session)


LOOPS: list[tuple[str, float, Callable[[SessionMaker, Platform], Awaitable[int]]]] = [
    ("deliveries", 5, deliveries_once),
    ("status_notifications", 30, notify_once),
    ("campaigns", 60, campaigns_once),
    ("leaderboard", 300, leaderboard_once),
]


async def _every(
    name: str,
    seconds: float,
    work: Callable[[SessionMaker, Platform], Awaitable[int]],
    sessionmaker: SessionMaker,
    platform: Platform,
    stop: anyio.Event,
) -> None:
    while not stop.is_set():
        try:
            handled = await work(sessionmaker, platform)
            if handled:
                log.info("loop_ran", loop=name, handled=handled)
        except Exception:
            log.exception("loop_failed", loop=name)
        with anyio.move_on_after(seconds):
            await stop.wait()


async def main() -> None:  # pragma: no cover - exercised by the compose stack
    from moaref_api.main import build_platform

    settings = get_settings()
    configure_logging(settings.log_level)
    engine, sessionmaker = create_sessionmaker(
        str(settings.database_url),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    platform = build_platform(settings)
    stop = anyio.Event()
    try:
        async with anyio.create_task_group() as tg:

            async def watch_signals() -> None:
                with anyio.open_signal_receiver(signal.SIGTERM, signal.SIGINT) as signals:
                    async for _ in signals:
                        stop.set()
                        tg.cancel_scope.cancel()
                        return

            tg.start_soon(watch_signals)
            if settings.kafka_bootstrap:
                from moaref_api.events import consumer, relay

                tg.start_soon(relay.main)
                tg.start_soon(consumer.main)
            else:

                async def inline() -> None:
                    while not stop.is_set():
                        try:
                            handled = await dispatch_inline(sessionmaker, platform)
                        except Exception:
                            log.exception("inline_dispatch_failed")
                            handled = 0
                        if not handled:
                            with anyio.move_on_after(1):
                                await stop.wait()

                tg.start_soon(inline)
            for name, seconds, work in LOOPS:
                tg.start_soon(_every, name, seconds, work, sessionmaker, platform, stop)
            log.info(
                "worker_started",
                kafka=bool(settings.kafka_bootstrap),
                loops=[n for n, _, _ in LOOPS],
            )
    finally:
        await sync.http_client().aclose()
        await platform.aclose()
        await engine.dispose()


if __name__ == "__main__":
    anyio.run(main)
