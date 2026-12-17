"""Outbox relay: publish committed events to Kafka in order, then mark them (``python -m
moaref_api.events.relay``).
"""

import signal
from typing import Protocol

import anyio
import structlog
from sqlalchemy import select

from moaref_api.db import SessionMaker, create_sessionmaker, system_session
from moaref_api.events.aside import OWN
from moaref_api.events.delivery import beyond_repair, deliver, kafka_says
from moaref_api.models.platform import OutboxEvent
from moaref_api.settings import get_settings
from moaref_common.logs import configure_logging

log = structlog.get_logger()


class Producer(Protocol):
    async def send_and_wait(
        self, topic: str, value: bytes, key: bytes, headers: list[tuple[str, bytes]]
    ) -> object: ...


async def relay_once(sessionmaker: SessionMaker, producer: Producer, batch: int = 200) -> int:
    due = select(OutboxEvent).where(
        OutboxEvent.published_at.is_(None), OutboxEvent.topic.not_in(OWN)
    )

    async def publish(event: OutboxEvent) -> None:
        await producer.send_and_wait(
            event.topic,
            value=event.payload,
            key=event.key.encode(),
            headers=[("content-type", b"application/cloudevents+json")],
        )

    async with system_session(sessionmaker) as session:
        sent, failed = await deliver(session, due, publish, kafka_says, batch)
    if failed is not None and beyond_repair(failed):
        raise failed
    return sent


async def main() -> None:  # pragma: no cover - exercised against Kafka in the compose e2e stack
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.kafka_bootstrap is None:
        log.warning("relay_disabled", reason="MOAREF_KAFKA_BOOTSTRAP is not set")
        return
    from aiokafka import AIOKafkaProducer

    engine, sessionmaker = create_sessionmaker(
        str(settings.database_url),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    producer = AIOKafkaProducer(
        bootstrap_servers=settings.kafka_bootstrap, enable_idempotence=True, acks="all"
    )
    stop = anyio.Event()
    await producer.start()
    try:
        async with anyio.create_task_group() as tg:

            async def watch_signals() -> None:
                with anyio.open_signal_receiver(signal.SIGTERM, signal.SIGINT) as signals:
                    async for _ in signals:
                        stop.set()
                        return

            tg.start_soon(watch_signals)
            while not stop.is_set():
                sent = await relay_once(sessionmaker, producer)
                if sent == 0:
                    with anyio.move_on_after(0.5):
                        await stop.wait()
            tg.cancel_scope.cancel()
    finally:
        await producer.stop()
        await engine.dispose()


if __name__ == "__main__":
    anyio.run(main)
