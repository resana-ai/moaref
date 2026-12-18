"""moaref-share: ``/r/{code}`` (redirect with click counting), ``/c/{link_id}/{square|story}.png``
(cards) and ``/q/{code}.svg`` (QR) — the busiest public paths of Moaref, kept stateless.

- Link previews from messengers get a small HTML page with Open Graph tags (job title and
  company; the referrer's name only if they allowed it); people get a 302 to ``/apply/{code}``.
- A click counts once per visitor per day (daily-salted hash, no raw IP); previews, crawlers and
  prefetches never count; the ``s`` parameter only names the channel.
- An inactive or unknown link still redirects to ``/apply/{code}``, where moaref-web explains it.
"""

import contextlib
import hashlib
import html
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Literal

import anyio
import httpx
import structlog
from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from redis.asyncio import Redis

from moaref_common.clicks import ip_hash, is_preview, ua_class, visitor_hash
from moaref_common.logs import configure_logging
from moaref_share import __version__
from moaref_share.cards import Card, qr_svg, render
from moaref_share.clicks import AWAY, Clicks, MemoryBuffer, RedisBuffer
from moaref_share.lookup import Links
from moaref_share.settings import Settings, get_settings

log = structlog.get_logger()

CODE_ALPHABET = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
CHANNELS = {
    "bale",
    "telegram",
    "whatsapp",
    "linkedin",
    "instagram",
    "sms",
    "email",
    "copy",
    "qr",
    "story",
}
REDIRECTS = Counter("moaref_share_redirects_total", "Redirects", ["kind"])
CARDS = Counter("moaref_share_cards_rendered_total", "Cards rendered", ["variant"])
REQUESTS = Counter(
    "moaref_share_requests_total", "Requests by route and status", ["route", "status"]
)
ROUTES = {"r": "redirect", "c": "card", "q": "qr"}


def valid_code(code: str) -> bool:
    return len(code) == 8 and set(code) <= CODE_ALPHABET


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    host = request.client.host if request.client else "0.0.0.0"  # noqa: S104 — unknown client
    return forwarded.split(",")[0].strip() or host


class RateLimiter:
    """Fixed one-minute windows per (IP hash, link); Valkey when configured."""

    def __init__(self, redis: Redis | None) -> None:
        self._redis = redis
        self._memory: dict[str, tuple[int, int]] = {}

    async def allow(self, key: str, limit: int) -> bool:
        window = int(datetime.now(UTC).timestamp() // 60)
        if self._redis is not None:
            name = f"moaref-share:rl:{key}:{window}"
            try:
                count = int(await self._redis.incr(name))
                if count == 1:
                    await self._redis.expire(name, 120)
            except AWAY as exc:  # a link opens without Valkey; this pod counts by itself
                log.warning("valkey.away", error=type(exc).__name__)
            else:
                return count <= limit
        stored_window, count = self._memory.get(key, (window, 0))
        count = count + 1 if stored_window == window else 1
        if len(self._memory) > 100_000:
            self._memory.clear()
        self._memory[key] = (window, count)
        return count <= limit


def og_page(settings: Settings, code: str, link: dict[str, object] | None, target: str) -> str:
    job = link.get("job") if link else None
    company = link.get("company") if link else None
    title = "معرفی در رسانا"
    description = "از این لینک برای این موقعیت اقدام کنید."
    image = ""
    if isinstance(job, dict) and isinstance(company, dict) and link and link.get("active"):
        title = f"{job.get('title')} — {company.get('name')}"
        if link.get("referrer_name"):
            description = f"معرفی از طرف {link['referrer_name']}"
        version = link.get("card_version", 1)
        image = f"{settings.share_origin}/c/{link['link_id']}/square.png?v={version}"
    escape = html.escape
    tags = [
        f'<meta property="og:title" content="{escape(title)}">',
        f'<meta property="og:description" content="{escape(description)}">',
        f'<meta property="og:url" content="{escape(settings.share_origin)}/r/{escape(code)}">',
        '<meta property="og:type" content="website">',
        '<meta name="twitter:card" content="summary_large_image">',
    ]
    if image:
        tags.append(f'<meta property="og:image" content="{escape(image)}">')
    return (
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>{''.join(tags)}"
        f'<meta http-equiv="refresh" content="0;url={escape(target)}">'
        f'</head><body><a href="{escape(target)}">{escape(title)}</a></body></html>'
    )


def create_app(
    settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level)
        redis = (
            Redis.from_url(str(settings.redis_url), socket_connect_timeout=2, socket_timeout=2)
            if settings.redis_url
            else None
        )
        http = httpx.AsyncClient(
            base_url=str(settings.api_url).rstrip("/"),
            headers={
                "X-Internal-Token": settings.internal_token.get_secret_value(),
                "User-Agent": "moaref-share",
            },
            timeout=3.0,
            transport=transport,
        )
        app.state.links = Links(http, settings.lookup_cache_seconds)
        app.state.clicks = Clicks(
            RedisBuffer(redis) if redis else MemoryBuffer(), http, settings.click_batch
        )
        app.state.limiter = RateLimiter(redis)
        app.state.cards = {}
        async with anyio.create_task_group() as tg:

            async def flusher() -> None:
                while True:
                    await anyio.sleep(settings.click_flush_seconds)
                    with contextlib.suppress(Exception):
                        await app.state.clicks.flush()

            tg.start_soon(flusher)
            try:
                yield
            finally:
                tg.cancel_scope.cancel()
                with contextlib.suppress(Exception):
                    await app.state.clicks.flush()
                await http.aclose()
                if redis is not None:
                    await redis.aclose()

    app = FastAPI(
        title="moaref-share",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def count(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        route = ROUTES.get(request.url.path.split("/", 2)[1], "other")
        try:
            response = await call_next(request)
        except Exception:
            REQUESTS.labels(route, "500").inc()
            raise
        REQUESTS.labels(route, str(response.status_code)).inc()
        return response

    @app.get("/livez")
    async def livez() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.api_route("/r/{code}", methods=["GET", "HEAD"])
    async def redirect(code: str, request: Request, s: str | None = None) -> Response:
        if not valid_code(code):
            return RedirectResponse(settings.web_origin, status_code=302)
        ip = client_ip(request)
        today = datetime.now(UTC).date()
        if not await request.app.state.limiter.allow(
            f"{ip_hash(settings.secret_key.get_secret_value().encode(), ip, today)}:{code}",
            settings.redirects_per_minute,
        ):
            return Response("Too many requests", status_code=429, headers={"Retry-After": "60"})
        channel = s if s in CHANNELS else None
        target = f"{settings.web_origin}/apply/{code}" + (f"?s={channel}" if channel else "")
        link = await request.app.state.links.by_code(code)
        agent = request.headers.get("user-agent")
        if is_preview(agent, dict(request.headers), request.method):
            REDIRECTS.labels("preview").inc()
            return HTMLResponse(
                og_page(settings, code, link, target),
                headers={"Cache-Control": "public, max-age=300"},
            )
        if link and link.get("active"):
            await request.app.state.clicks.add(
                {
                    "link_id": link["link_id"],
                    "kind": "click",
                    "visitor_hash": visitor_hash(
                        settings.secret_key.get_secret_value().encode(), ip, agent, today
                    ),
                    "ua_class": ua_class(agent),
                    "channel": channel,
                    "at": datetime.now(UTC).isoformat(),
                }
            )
            REDIRECTS.labels("click").inc()
        else:
            REDIRECTS.labels("inactive").inc()
        return RedirectResponse(
            target,
            status_code=302,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    @app.get("/c/{link_id}/{variant}.png")
    async def card(link_id: str, variant: Literal["square", "story"], request: Request) -> Response:
        data = await request.app.state.links.by_link(link_id)
        if data is None:
            return Response(status_code=404)
        version = f"{data.get('card_version')}:{data.get('updated_at')}:{data.get('active')}"
        tag = '"' + hashlib.sha256(f"{link_id}:{variant}:{version}".encode()).hexdigest()[:20] + '"'
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers={"ETag": tag})
        cache: dict[str, bytes] = request.app.state.cards
        key = f"{link_id}:{variant}:{version}"
        if key not in cache:
            url = f"{settings.share_origin}/r/{data['code']}?s=qr"
            cache[key] = await anyio.to_thread.run_sync(render, Card.from_link(data, url), variant)
            CARDS.labels(variant).inc()
            if len(cache) > 500:
                cache.pop(next(iter(cache)))
        return Response(
            cache[key],
            media_type="image/png",
            headers={"ETag": tag, "Cache-Control": "public, max-age=86400"},
        )

    @app.get("/q/{code}.svg")
    async def qr(code: str) -> Response:
        if not valid_code(code):
            return Response(status_code=404)
        svg = qr_svg(f"{settings.share_origin}/r/{code}?s=qr")
        return Response(
            svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"}
        )

    return app


def __getattr__(name: str) -> FastAPI:
    if name == "app":
        return create_app()
    raise AttributeError(name)
