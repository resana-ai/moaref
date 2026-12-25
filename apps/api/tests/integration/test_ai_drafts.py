"""Drafts of share messages and campaign announcements through Resana Core's AI layer.

Core in these tests has no model key, so its AI layer answers 503 ``CORE_AI_UNAVAILABLE`` and every
draft is the ready-made text; the prompts still register in Core (as ``moaref-api``, scope
``core.ai:write``) and each run reaches Core's gateway (``core.ai:use``). With
``OPENROUTER_API_KEY`` in the environment, Core asks a free model instead: run the ``llm`` test
alone (``-m llm``), two model calls, and the ready-made test steps aside.
"""

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.ai import PROMPTS, Drafts
from moaref_api.domain import copy

from .helpers import join_member, make_job, make_program

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
MODEL_KEY = bool(os.environ.get("OPENROUTER_API_KEY"))
SUMMARY = "تیم کوچک و ساعت کاری منعطف"


async def _link(app: FastAPI, client: AsyncClient, as_user: AsUser) -> tuple[dict[str, Any], str]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"], summary=SUMMARY)
    await join_member(app, client, as_user)
    as_user("usr_member")
    link = await client.post("/v1/me/share-links", json={"job_id": job["id"]})
    assert link.status_code == 201, link.text
    return job, str(link.json()["id"])


async def _campaign(client: AsyncClient, as_user: AsUser, job: dict[str, Any]) -> str:
    as_user("usr_admin")
    starts = datetime.now(UTC) + timedelta(days=1)
    created = await client.post(
        "/v1/campaigns",
        json={
            "program_id": job["program_id"],
            "name": "جشنواره‌ی پاییز",
            "job_ids": [job["id"]],
            "multiplier": "1.5",
            "starts_at": starts.isoformat(),
            "ends_at": (starts + timedelta(days=14)).isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


@pytest.mark.skipif(MODEL_KEY, reason="Core has a model key here: the llm test covers drafts")
async def test_without_a_model_every_draft_is_the_ready_made_text(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    job, link_id = await _link(app, client, as_user)
    drafts = await client.post(f"/v1/me/share-links/{link_id}/drafts", json={"locale": "fa"})
    assert drafts.status_code == 200, drafts.text
    body = drafts.json()
    assert body["reason"] == "unavailable"
    assert body["prompt_version"] is None
    assert [(o["tone"], o["source"]) for o in body["options"]] == [
        ("friendly", "template"),
        ("professional", "template"),
        ("short", "template"),
    ]
    assert all(job["title"] in o["text"] and len(o["text"]) <= 200 for o in body["options"])
    assert "/r/" in body["url"]
    campaign_id = await _campaign(client, as_user, job)
    draft = await client.post(
        f"/v1/campaigns/{campaign_id}/announcement-draft", json={"locale": "en"}
    )
    assert draft.status_code == 200, draft.text
    assert (draft.json()["source"], draft.json()["reason"]) == ("template", "unavailable")
    assert "rewards multiplied by 1.5" in draft.json()["text"]
    assert job["title"] in draft.json()["text"]
    # both prompts are in Core under Moaref's own ids, with the output schema Core checks
    token = people.core.service_token("moaref-api", "core.ai:write")
    async with httpx.AsyncClient(base_url=people.core.platform_url, timeout=10) as core:
        for prompt in PROMPTS:
            stored = await core.get(
                f"/ai/prompts/{prompt.id}", headers={"Authorization": f"Bearer {token}"}
            )
            assert stored.status_code == 200, stored.text
            assert stored.json()["output_schema"] == prompt.output.model_json_schema()
    # only HR drafts announcements; only an employee drafts for their own link
    as_user("usr_member")
    refused = await client.post(f"/v1/campaigns/{campaign_id}/announcement-draft", json={})
    assert refused.status_code == 403
    await join_member(
        app,
        client,
        as_user,
        user="usr_member2",
        name="علی رضایی",
        mobile="09120000006",
        code="1002",
    )
    as_user("usr_member2")
    others = await client.post(f"/v1/me/share-links/{link_id}/drafts", json={})
    assert others.status_code == 404


async def test_drafts_can_be_turned_off(app: FastAPI, client: AsyncClient, as_user: AsUser) -> None:
    configured = app.state.drafts
    app.state.drafts = Drafts(app.state.platform, enabled=False)  # MOAREF_AI_ENABLED=false
    try:
        _, link_id = await _link(app, client, as_user)
        body = (await client.post(f"/v1/me/share-links/{link_id}/drafts", json={})).json()
    finally:
        app.state.drafts = configured
    assert body["reason"] == "disabled"
    assert {o["source"] for o in body["options"]} == {"template"}


@pytest.mark.llm
@pytest.mark.skipif(not MODEL_KEY, reason="needs OPENROUTER_API_KEY (Core asks a free model)")
async def test_drafts_from_a_free_model_keep_to_the_facts(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    job, link_id = await _link(app, client, as_user)
    body = (await client.post(f"/v1/me/share-links/{link_id}/drafts", json={"locale": "fa"})).json()
    facts = [job["title"], job["city"], job["department"], SUMMARY]
    written = [o for o in body["options"] if o["source"] == "ai"]
    for option in written:
        assert copy.problems(option["text"], facts=facts, limit=200, must_name=job["title"]) == []
    campaign_id = await _campaign(client, as_user, job)
    draft = (
        await client.post(f"/v1/campaigns/{campaign_id}/announcement-draft", json={"locale": "fa"})
    ).json()
    print("share:", body["reason"], [o["text"] for o in body["options"]])
    print("announcement:", draft["source"], draft.get("reason"), draft["text"])
    assert written or draft["source"] == "ai", (body, draft)
    if written:
        assert body["prompt_version"].startswith("prompts/moaref/share_message@")
    if draft["source"] == "ai":
        assert draft["prompt_version"].startswith("prompts/moaref/campaign_announcement@")
