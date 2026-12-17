"""Rate-limit dependencies (product doc §6 "rate limits"): fixed windows in Valkey."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request

from moaref_api.domain.links import ip_hash
from moaref_api.ratelimit import counters, limit
from moaref_api.security import Principal, current_principal
from moaref_api.services.common import secret, today_tehran


def client_ip(request: Request) -> str:
    """The first hop the ingress saw; the raw IP is never stored, only a salted daily hash."""
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "0.0.0.0")  # noqa: S104


def per_ip(bucket: str, allowed: int, window_seconds: int = 60) -> Callable[..., Awaitable[None]]:
    async def dependency(request: Request) -> None:
        key = ip_hash(secret(), client_ip(request), today_tehran())
        await limit(
            counters(request), f"{bucket}:{key}", allowed=allowed, window_seconds=window_seconds
        )

    return dependency


def per_user(bucket: str, allowed: int, window_seconds: int = 60) -> Callable[..., Awaitable[None]]:
    async def dependency(
        request: Request, principal: Annotated[Principal, Depends(current_principal)]
    ) -> None:
        await limit(
            counters(request),
            f"{bucket}:{principal.sub}",
            allowed=allowed,
            window_seconds=window_seconds,
        )

    return dependency


def per_org(bucket: str, allowed: int, window_seconds: int = 60) -> Callable[..., Awaitable[None]]:
    async def dependency(
        request: Request, principal: Annotated[Principal, Depends(current_principal)]
    ) -> None:
        await limit(
            counters(request),
            f"{bucket}:{principal.org_id or principal.sub}",
            allowed=allowed,
            window_seconds=window_seconds,
        )

    return dependency


EMPLOYEE = Depends(per_user("employee", 120))
HR_READ = Depends(per_org("hr-read", 600))
HR_WRITE = Depends(per_org("hr-write", 120))
BULK = Depends(per_org("bulk", 10))
PUBLIC = Depends(per_ip("public", 20))
