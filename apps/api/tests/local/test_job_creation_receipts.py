"""Cross-session retry, current authority, transaction and retention checks for job creation."""

import asyncio
import secrets
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select

from moaref_api import security
from moaref_api.db import system_session, utcnow
from moaref_api.ids import new_id
from moaref_api.models.ops import JobCreationReceipt
from moaref_api.models.program import Program, ReferableJob
from moaref_api.services import jobs

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
PATH = "/v1/jobs"


async def setup_job(app: FastAPI, org: str) -> dict[str, Any]:
    async with system_session(app.state.sessionmaker) as db:
        program_id = new_id("prg")
        db.add(Program(id=program_id, name="Private program", tenant_id=org))
    return {
        "program_id": program_id,
        "title": "Coordinator " + secrets.token_hex(5),
        "status": "draft",
    }


def caller(org: str, key: str, fixture: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {fixture}", "X-Resana-Org": org, "Idempotency-Key": key}


async def test_replay_after_renewal_needs_original_scope_and_roles(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = new_id("org")
    data = await setup_job(app, org)
    key = secrets.token_hex(12)
    headers = caller(org, key)
    current = security.decode_token

    async def issued(token: str) -> dict[str, Any]:
        if token == "renewed":
            return await current("owner")
        if token == "narrow":
            return {**await current("owner"), "scope": "moaref.jobs:write"}
        if token == "read":
            return {**await current("owner"), "scope": "moaref.jobs:read"}
        return await current(token)

    monkeypatch.setattr(security, "decode_token", issued)
    first = await client.post(PATH, headers=headers, json=data)
    assert first.status_code == 201
    refreshed = caller(org, key, "renewed")
    replay = await client.post(PATH, headers=refreshed, json=data)
    assert replay.status_code == 201
    assert replay.headers["idempotent-replayed"] == "true"
    assert replay.headers["etag"] == first.headers["etag"]
    assert replay.json() == first.json()
    for token in ("narrow", "read"):
        denied = await client.post(PATH, headers=caller(org, key, token), json=data)
        assert denied.status_code == 403
        assert "idempotent-replayed" not in denied.headers
        assert data["title"] not in denied.text
    altered = await client.post(PATH, headers=refreshed, json={**data, "title": "Changed contract"})
    assert altered.status_code == 422
    assert altered.json()["code"] == "idempotency_key_reused"
    assert (
        await client.post(PATH + "?mode=second", headers=refreshed, json=data)
    ).status_code == 422
    async with system_session(app.state.sessionmaker) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(ReferableJob).where(ReferableJob.tenant_id == org)
            )
            == 1
        )
        created = await db.get(ReferableJob, first.json()["id"])
        assert created
        created.version += 1
    stale = await client.post(PATH, headers=headers, json=data)
    assert stale.status_code == 409
    assert stale.json()["code"] == "job_receipt_updated"


async def test_concurrent_key_is_busy_then_replayable(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = new_id("org")
    data = await setup_job(app, org)
    headers = caller(org, secrets.token_hex(12))
    started, resume = asyncio.Event(), asyncio.Event()
    original = jobs.create_job

    async def hold_first(*args: Any, **kwargs: Any) -> ReferableJob:
        made = await original(*args, **kwargs)
        started.set()
        await asyncio.wait_for(resume.wait(), 10)
        return made

    monkeypatch.setattr(jobs, "create_job", hold_first)
    task = asyncio.create_task(client.post(PATH, headers=headers, json=data))
    try:
        await asyncio.wait_for(started.wait(), 5)
        pending = await asyncio.wait_for(client.post(PATH, headers=headers, json=data), 3)
        assert pending.status_code == 409
        assert pending.headers["retry-after"] == "2"
    finally:
        resume.set()
        initial = await task
    assert initial.status_code == 201
    replayed = await client.post(PATH, headers=headers, json=data)
    assert replayed.headers["idempotent-replayed"] == "true"
    assert replayed.json() == initial.json()


async def test_independent_org_expiration_and_rollback(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    org, second_org = new_id("org"), new_id("org")
    data = await setup_job(app, org)
    other = await setup_job(app, second_org)
    key = secrets.token_hex(12)
    headers = caller(org, key)
    original = jobs.job_out

    async def abort(*args: Any, **kwargs: Any) -> None:
        from moaref_api.errors import Problem

        raise Problem(409, "invalid-transition", "Draft interrupted")

    monkeypatch.setattr(jobs, "job_out", abort)
    assert (await client.post(PATH, headers=headers, json=data)).status_code == 409
    async with system_session(app.state.sessionmaker) as db:
        for model in (ReferableJob, JobCreationReceipt):
            assert (
                await db.scalar(
                    select(func.count()).select_from(model).where(model.tenant_id == org)
                )
                == 0
            )
    monkeypatch.setattr(jobs, "job_out", original)
    first = await client.post(PATH, headers=headers, json=data)
    separate = await client.post(PATH, headers=caller(second_org, key), json=other)
    assert first.status_code == separate.status_code == 201
    assert first.json()["id"] != separate.json()["id"]
    async with system_session(app.state.sessionmaker) as db:
        saved = await db.scalar(
            select(JobCreationReceipt).where(JobCreationReceipt.tenant_id == org)
        )
        assert saved
        assert saved.job_id == first.json()["id"]
        saved.expires_at = utcnow() - timedelta(seconds=1)
    later = await client.post(PATH, headers=headers, json=data)
    assert later.status_code == 201
    assert later.json()["id"] != first.json()["id"]
    assert "idempotent-replayed" not in later.headers


async def test_previous_token_cache_payload_requires_review(
    app: FastAPI, client: AsyncClient
) -> None:
    org = new_id("org")
    headers = caller(org, secrets.token_hex(12))
    name = "Other operation " + secrets.token_hex(6)
    first = await client.post("/v1/programs", headers=headers, json={"name": name})
    assert first.status_code == 201
    data = {"program_id": first.json()["id"], "title": "Coordinator", "status": "draft"}
    review = await client.post(PATH, headers=headers, json=data)
    assert review.status_code == 409
    assert review.json()["code"] == "job_receipt_review"
    assert "idempotent-replayed" not in review.headers
    assert name not in review.text
    assert first.json()["id"] not in review.text
    async with system_session(app.state.sessionmaker) as db:
        for model in (ReferableJob, JobCreationReceipt):
            assert (
                await db.scalar(
                    select(func.count()).select_from(model).where(model.tenant_id == org)
                )
                == 0
            )
