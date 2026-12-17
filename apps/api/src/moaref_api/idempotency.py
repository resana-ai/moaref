"""``Idempotency-Key`` on effectful POSTs (README §7, handbook §6.5).

The key is scoped to the caller (org + subject), kept 24 h with a hash of the request body:
the same request returns the stored response; the same key with a different body is ``422
idempotency-key-reused``; a concurrent duplicate gets ``409 idempotency-in-progress``.
Valkey in staging/prod, an in-memory store for local runs and tests.
"""

import hashlib
import json
import time
from collections.abc import Callable, Coroutine
from typing import Any, Protocol

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from redis.asyncio import Redis

from moaref_api.errors import Problem, problem_response

TTL_SECONDS = 24 * 3600
_PENDING = "__pending__"


class IdempotencyStore(Protocol):
    async def exists(self, key: str) -> bool: ...
    async def reserve(self, key: str, fingerprint: str) -> dict[str, Any] | None: ...
    async def complete(self, key: str, record: dict[str, Any]) -> None: ...
    async def release(self, key: str) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, dict[str, Any]]] = {}

    async def exists(self, key: str) -> bool:
        current = self._data.get(key)
        return current is not None and current[0] > time.monotonic()

    async def reserve(self, key: str, fingerprint: str) -> dict[str, Any] | None:
        now = time.monotonic()
        current = self._data.get(key)
        if current and current[0] > now:
            return current[1]
        self._data[key] = (now + TTL_SECONDS, {"fingerprint": fingerprint, "status": _PENDING})
        return None

    async def complete(self, key: str, record: dict[str, Any]) -> None:
        self._data[key] = (time.monotonic() + TTL_SECONDS, record)

    async def release(self, key: str) -> None:
        self._data.pop(key, None)


class RedisStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def exists(self, key: str) -> bool:
        return bool(await self._redis.exists(f"idem:{key}"))

    async def reserve(self, key: str, fingerprint: str) -> dict[str, Any] | None:
        pending = json.dumps({"fingerprint": fingerprint, "status": _PENDING})
        if await self._redis.set(f"idem:{key}", pending, nx=True, ex=TTL_SECONDS):
            return None
        raw = await self._redis.get(f"idem:{key}")
        # A failed request may release the key between SET NX and GET. A missing
        # value is never permission to run without our own reservation.
        return json.loads(raw) if raw else {"fingerprint": fingerprint, "status": _PENDING}

    async def complete(self, key: str, record: dict[str, Any]) -> None:
        await self._redis.set(f"idem:{key}", json.dumps(record), ex=TTL_SECONDS)

    async def release(self, key: str) -> None:
        await self._redis.delete(f"idem:{key}")


def _caller(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    org = request.headers.get("x-resana-org", "")
    # the token itself is not stored; its hash plus the org scopes the key to this caller
    return hashlib.sha256(f"{org}\0{auth}".encode()).hexdigest()[:32]


def database_receipt[F: Callable[..., Any]](handler: F) -> F:
    """The authenticated handler commits its receipt and effect in a single transaction."""
    handler.__dict__["moaref_database_receipt"] = True
    return handler


async def previous_token_receipt(request: Request, key: str) -> bool:
    """An old-version receipt lacks a permission snapshot. Never replay its stored body."""
    store: IdempotencyStore = request.app.state.idempotency
    return await store.exists(f"{_caller(request)}:{key}")


class IdempotentRoute(APIRoute):
    """Route class: POSTs sending ``Idempotency-Key`` are deduplicated. Use on effectful routers."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            key = request.headers.get("idempotency-key")
            if request.method != "POST" or not key:
                return await handler(request)
            if len(key) > 255:
                return problem_response(
                    request, 400, "invalid-idempotency-key", "Idempotency-Key too long"
                )
            if getattr(self.endpoint, "moaref_database_receipt", False):
                return await handler(request)
            store: IdempotencyStore = request.app.state.idempotency
            body = await request.body()
            target = request.url.path.encode()
            if query := request.scope.get("query_string"):
                target += b"\0" + query
            fingerprint = hashlib.sha256(target + b"\0" + body).hexdigest()
            scoped = f"{_caller(request)}:{key}"
            existing = await store.reserve(scoped, fingerprint)
            if existing is not None:
                if existing["fingerprint"] != fingerprint:
                    return problem_response(
                        request, 422, "idempotency-key-reused", "Idempotency-Key reused"
                    )
                if existing["status"] == _PENDING:
                    return problem_response(
                        request, 409, "idempotency-in-progress", "Request still in progress"
                    )
                headers = {**existing["headers"], "Idempotent-Replayed": "true"}
                return Response(
                    existing["body"].encode("latin-1"),
                    status_code=existing["status"],
                    headers=headers,
                )
            try:
                response = await handler(request)
            except Problem, RequestValidationError:
                await store.release(scoped)
                raise
            if response.status_code >= 400:
                await store.release(scoped)
                return response
            raw = bytes(response.body) if hasattr(response, "body") else b""
            headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() in {"content-type", "etag", "location"}
            }
            await store.complete(
                scoped,
                {
                    "fingerprint": fingerprint,
                    "status": response.status_code,
                    "headers": headers,
                    "body": raw.decode("latin-1"),
                },
            )
            return response

        return route
