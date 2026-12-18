"""Link data from moaref-api, cached briefly (a revoked link stops within ``lookup_cache_seconds``).

The share service holds no database: it asks the API's internal endpoints, authenticated with a
shared token, and keeps answers — including "not found" — for a short time.
"""

import time
from typing import Any

import httpx
import structlog

log = structlog.get_logger()

NEGATIVE_SECONDS = 10


class Links:
    def __init__(
        self, http: httpx.AsyncClient, ttl_seconds: int, max_entries: int = 10_000
    ) -> None:
        self._http = http
        self._ttl = ttl_seconds
        self._max = max_entries
        self._cache: dict[str, tuple[float, dict[str, Any] | None]] = {}

    async def _get(self, key: str, path: str) -> dict[str, Any] | None:
        hit = self._cache.get(key)
        if hit is not None and hit[0] > time.monotonic():
            return hit[1]
        try:
            response = await self._http.get(path)
        except httpx.HTTPError:
            log.warning("link_lookup_failed", path=path)
            return hit[1] if hit is not None else None  # serve stale rather than fail
        value: dict[str, Any] | None = response.json() if response.status_code == 200 else None
        if response.status_code not in {200, 404}:
            log.warning("link_lookup_status", status=response.status_code)
            return hit[1] if hit is not None else None
        if len(self._cache) >= self._max:
            self._cache.clear()
        ttl = self._ttl if value is not None else NEGATIVE_SECONDS
        self._cache[key] = (time.monotonic() + ttl, value)
        return value

    async def by_code(self, code: str) -> dict[str, Any] | None:
        return await self._get(f"code:{code}", f"/internal/links/{code}")

    async def by_link(self, link_id: str) -> dict[str, Any] | None:
        return await self._get(f"link:{link_id}", f"/internal/cards/{link_id}")
