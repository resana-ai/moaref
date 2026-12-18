"""Clicks leave in batches (every ``click_flush_seconds`` or ``click_batch`` events) to the API.

The redirect never waits for them. With Valkey configured the buffer is shared by every pod and
survives an API outage; without it, a bounded in-memory queue is used (local runs, tests).
"""

import json
from collections import deque
from typing import Any, Protocol

import httpx
import structlog
from redis.exceptions import ConnectionError as Away
from redis.exceptions import ReadOnlyError
from redis.exceptions import TimeoutError as Slow

log = structlog.get_logger()

KEY = "moaref-share:clicks"
MAX_BUFFER = 100_000
AWAY = (Away, Slow, ReadOnlyError, OSError)


class Buffer(Protocol):
    async def push(self, events: list[dict[str, Any]]) -> None: ...
    async def take(self, count: int) -> list[dict[str, Any]]: ...
    async def size(self) -> int: ...


class MemoryBuffer:
    def __init__(self, limit: int = MAX_BUFFER) -> None:
        self._events: deque[dict[str, Any]] = deque(maxlen=limit)

    async def push(self, events: list[dict[str, Any]]) -> None:
        self._events.extend(events)

    async def take(self, count: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        while self._events and len(out) < count:
            out.append(self._events.popleft())
        return out

    async def size(self) -> int:
        return len(self._events)


class RedisBuffer:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def push(self, events: list[dict[str, Any]]) -> None:
        if events:
            await self._redis.rpush(KEY, *(json.dumps(e) for e in events))
            await self._redis.ltrim(KEY, -MAX_BUFFER, -1)

    async def take(self, count: int) -> list[dict[str, Any]]:
        raw = await self._redis.lpop(KEY, count) or []
        return [json.loads(item) for item in raw]

    async def size(self) -> int:
        return int(await self._redis.llen(KEY))


class Clicks:
    def __init__(self, buffer: Buffer, http: httpx.AsyncClient, batch: int) -> None:
        self.buffer = buffer
        self._own = MemoryBuffer()  # clicks made while Valkey is away
        self._http = http
        self._batch = batch

    async def add(self, event: dict[str, Any]) -> None:
        await self._push([event])

    async def _push(self, events: list[dict[str, Any]]) -> None:
        try:
            await self.buffer.push(events)
        except AWAY:
            await self._own.push(events)

    async def _take(self) -> list[dict[str, Any]]:
        if events := await self._own.take(self._batch):
            return events
        return await self.buffer.take(self._batch)

    async def flush(self) -> int:
        """Send what is buffered; on failure the batch goes back for the next round."""
        sent = 0
        while True:
            events = await self._take()
            if not events:
                return sent
            try:
                response = await self._http.post("/internal/link-events", json={"events": events})
                response.raise_for_status()
            except httpx.HTTPError:
                log.warning("click_flush_failed", events=len(events))
                await self._push(events)
                return sent
            sent += len(events)
