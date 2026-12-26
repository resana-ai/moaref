"""Rate limits switched off for a throwaway stack leave every other count alone."""

import pytest

from moaref_api.errors import Problem
from moaref_api.ratelimit import MemoryCounters, WithoutRateLimits, limit

pytestmark = pytest.mark.anyio


async def test_a_limit_answers_429_once_its_window_is_full() -> None:
    store = MemoryCounters()
    await limit(store, "hr-write:org_1", allowed=1, window_seconds=60)
    with pytest.raises(Problem) as raised:
        await limit(store, "hr-write:org_1", allowed=1, window_seconds=60)
    assert raised.value.status == 429


async def test_without_rate_limits_no_limit_trips_but_quotas_still_count() -> None:
    inner = MemoryCounters()
    store = WithoutRateLimits(inner)
    for _ in range(5):
        await limit(store, "hr-write:org_1", allowed=1, window_seconds=60)
    day = "direct:org_1:mem_1:2026-10-22"
    assert [await store.incr(day, 3600) for _ in range(3)] == [1, 2, 3]
    assert await store.get(day) == await inner.get(day) == 3
