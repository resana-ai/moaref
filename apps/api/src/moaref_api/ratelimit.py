"""Counters for quotas and rate limits, and short-lived state: Valkey in every deployed
environment, memory in tests.

Used for the daily cap on direct referrals (every attempt counts, so "already referred" answers
cannot be used to probe phone numbers) and for the stricter limits of public candidate routes.
"""

import json
import time
from typing import Any, Protocol

from fastapi import Request

from moaref_api.errors import Problem

RATE_LIMIT_PREFIX = "rl:"  # the windows of limit(); quotas and other counts use other keys


class Counters(Protocol):
    async def incr(self, key: str, ttl_seconds: int) -> int: ...
    async def get(self, key: str) -> int: ...


class MemoryCounters:
    def __init__(self) -> None:
        self._values: dict[str, tuple[int, float]] = {}

    async def incr(self, key: str, ttl_seconds: int) -> int:
        value, expires = self._values.get(key, (0, 0.0))
        if expires < time.monotonic():
            value, expires = 0, time.monotonic() + ttl_seconds
        self._values[key] = (value + 1, expires)
        return value + 1

    async def get(self, key: str) -> int:
        value, expires = self._values.get(key, (0, 0.0))
        return value if expires >= time.monotonic() else 0


class RedisCounters:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def incr(self, key: str, ttl_seconds: int) -> int:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(f"ctr:{key}")
            pipe.expire(f"ctr:{key}", ttl_seconds, nx=True)
            value, _ = await pipe.execute()
        return int(value)

    async def get(self, key: str) -> int:
        value = await self._redis.get(f"ctr:{key}")
        return int(value or 0)


class WithoutRateLimits:
    """Counters on which :func:`limit` never trips (``MOAREF_RATE_LIMITS=false``); every other
    count, quotas and daily limits included, goes to the real store."""

    def __init__(self, inner: Counters) -> None:
        self._inner = inner

    async def incr(self, key: str, ttl_seconds: int) -> int:
        return 0 if key.startswith(RATE_LIMIT_PREFIX) else await self._inner.incr(key, ttl_seconds)

    async def get(self, key: str) -> int:
        return await self._inner.get(key)


def counters(request: Request) -> Counters:
    store: Counters = request.app.state.counters
    return store


async def limit(store: Counters, key: str, *, allowed: int, window_seconds: int) -> None:
    """Fixed-window limit; 429 with ``Retry-After`` when exceeded."""
    window = int(time.time() // window_seconds)
    if await store.incr(f"{RATE_LIMIT_PREFIX}{key}:{window}", window_seconds) > allowed:
        retry = window_seconds - int(time.time() % window_seconds)
        raise Problem(429, "rate-limited", "Too many requests", retry_after=retry)


class KeyValue(Protocol):
    """Short-lived state (bot conversations): JSON values with a TTL."""

    async def get_json(self, key: str) -> Any: ...
    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None: ...
    async def delete(self, key: str) -> None: ...


class MemoryKeyValue:
    def __init__(self) -> None:
        self._values: dict[str, tuple[Any, float]] = {}

    async def get_json(self, key: str) -> Any:
        value, expires = self._values.get(key, (None, 0.0))
        return value if expires >= time.monotonic() else None

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        self._values[key] = (value, time.monotonic() + ttl_seconds)

    async def delete(self, key: str) -> None:
        self._values.pop(key, None)


class RedisKeyValue:
    def __init__(self, redis: Any) -> None:
        self._redis = redis

    async def get_json(self, key: str) -> Any:
        raw = await self._redis.get(f"kv:{key}")
        return json.loads(raw) if raw else None

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        await self._redis.set(f"kv:{key}", json.dumps(value, ensure_ascii=False), ex=ttl_seconds)

    async def delete(self, key: str) -> None:
        await self._redis.delete(f"kv:{key}")
