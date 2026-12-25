"""moaref-share in front of the real API: redirects, messenger previews, clicks, cards and QR
codes for a link an employee made (the share app reaches the API in process, with the internal
token both are deployed with)."""

import io
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select

from moaref_api.db import system_session
from moaref_api.models.member import LinkEvent
from moaref_api.settings import get_settings
from moaref_share.main import create_app as create_share
from moaref_share.settings import Settings as ShareSettings

from .helpers import join_member, make_job, make_program

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
WEB = "https://moaref.test"
BROWSER = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"


@pytest.fixture
async def share(app: FastAPI) -> AsyncIterator[FastAPI]:
    settings = ShareSettings(
        api_url="http://moaref-api.test",
        web_url=WEB,
        internal_token=get_settings().internal_token.get_secret_value(),
        click_flush_seconds=3600,
        redirects_per_minute=5,
    )
    application = create_share(settings, transport=httpx.ASGITransport(app=app))
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def visitor(share: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=share), base_url=WEB) as client:
        yield client


async def _link(app: FastAPI, client: AsyncClient, as_user: AsUser) -> dict[str, Any]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    made = await client.post("/v1/me/share-links", json={"job_id": job["id"]})
    assert made.status_code in (200, 201), made.text
    return {**made.json(), "job": job}


async def test_people_are_redirected_and_counted_once_flushed(
    app: FastAPI, client: AsyncClient, as_user: AsUser, share: FastAPI, visitor: httpx.AsyncClient
) -> None:
    link = await _link(app, client, as_user)
    code = link["code"]
    first = await visitor.get(
        f"/r/{code}",
        params={"s": "bale"},
        headers={"User-Agent": BROWSER, "X-Forwarded-For": "5.6.7.8"},
    )
    assert first.status_code == 302
    assert first.headers["location"] == f"{WEB}/apply/{code}?s=bale"
    assert first.headers["cache-control"] == "no-store"
    unknown_channel = await visitor.get(
        f"/r/{code}", params={"s": "<script>"}, headers={"User-Agent": BROWSER}
    )
    assert unknown_channel.headers["location"] == f"{WEB}/apply/{code}"
    assert await share.state.clicks.flush() == 2
    assert await share.state.clicks.flush() == 0
    async with system_session(app.state.sessionmaker) as session:
        events = (await session.scalars(select(LinkEvent))).all()
    assert len(events) == 2
    assert all("5.6.7.8" not in repr(vars(e)) for e in events)  # visitors are hashed
    as_user("usr_member")
    stats = (await client.get(f"/v1/me/share-links/{link['id']}")).json()["stats"]
    assert stats["clicks"] == 2
    assert stats["by_channel"].get("bale") == 1


@pytest.mark.parametrize(
    "agent",
    [
        "TelegramBot (like TwitterBot)",
        "WhatsApp/2.23.20.0",
        "Mozilla/5.0 (compatible; BaleBot/1.0)",
    ],
)
async def test_messenger_previews_get_open_graph_and_are_not_clicks(
    app: FastAPI,
    client: AsyncClient,
    as_user: AsUser,
    share: FastAPI,
    visitor: httpx.AsyncClient,
    agent: str,
) -> None:
    link = await _link(app, client, as_user)
    preview = await visitor.get(f"/r/{link['code']}", headers={"User-Agent": agent})
    assert preview.status_code == 200
    assert f'property="og:title" content="{link["job"]["title"]} — ' in preview.text
    assert f"/c/{link['id']}/square.png?v=" in preview.text
    assert "معرفی از طرف" not in preview.text  # the referrer did not allow their name
    assert await share.state.clicks.buffer.size() == 0
    head = await visitor.head(f"/r/{link['code']}", headers={"User-Agent": BROWSER})
    assert head.status_code == 200
    assert await share.state.clicks.buffer.size() == 0


async def test_closed_jobs_and_unknown_links_still_reach_the_explanation_page(
    app: FastAPI, client: AsyncClient, as_user: AsUser, share: FastAPI, visitor: httpx.AsyncClient
) -> None:
    link = await _link(app, client, as_user)
    as_user("usr_admin")
    path = f"/v1/jobs/{link['job']['id']}"
    etag = (await client.get(path)).headers["ETag"]
    closed = await client.patch(path, json={"status": "closed"}, headers={"If-Match": etag})
    assert closed.status_code == 200, closed.text
    inactive = await visitor.get(f"/r/{link['code']}", headers={"User-Agent": BROWSER})
    assert inactive.headers["location"].endswith(f"/apply/{link['code']}")
    missing = await visitor.get("/r/Zz9Yy8Xx", headers={"User-Agent": BROWSER})
    assert missing.status_code == 302
    assert await share.state.clicks.buffer.size() == 0
    invalid = await visitor.get("/r/bad", headers={"User-Agent": BROWSER})
    assert invalid.headers["location"] == WEB


async def test_redirects_are_rate_limited_per_visitor_and_link(
    app: FastAPI, client: AsyncClient, as_user: AsUser, visitor: httpx.AsyncClient
) -> None:
    link = await _link(app, client, as_user)
    statuses = [
        (await visitor.get(f"/r/{link['code']}", headers={"User-Agent": BROWSER})).status_code
        for _ in range(6)
    ]
    assert statuses == [302] * 5 + [429]


async def test_cards_and_qr(
    app: FastAPI, client: AsyncClient, as_user: AsUser, visitor: httpx.AsyncClient
) -> None:
    link = await _link(app, client, as_user)
    square = await visitor.get(f"/c/{link['id']}/square.png")
    assert square.status_code == 200, square.text
    assert square.headers["content-type"] == "image/png"
    assert len(square.content) < 400_000
    assert Image.open(io.BytesIO(square.content)).size == (1080, 1080)
    again = await visitor.get(
        f"/c/{link['id']}/square.png", headers={"If-None-Match": square.headers["etag"]}
    )
    assert again.status_code == 304
    story = await visitor.get(f"/c/{link['id']}/story.png")
    assert Image.open(io.BytesIO(story.content)).size == (1080, 1920)
    assert (await visitor.get(f"/c/{link['id']}/banner.png")).status_code == 422
    assert (await visitor.get("/c/lnk_404/square.png")).status_code == 404
    svg = await visitor.get(f"/q/{link['code']}.svg")
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert svg.content.lstrip().startswith(b"<svg")
    assert (await visitor.get("/q/x.svg")).status_code == 404
    assert (await visitor.get("/livez")).json() == {"status": "ok"}
    assert (await visitor.get("/readyz")).json() == {"status": "ok"}
    metrics = (await visitor.get("/metrics")).content
    assert b"moaref_share_cards_rendered_total" in metrics
    assert b'moaref_share_requests_total{route="card",status="304"}' in metrics
