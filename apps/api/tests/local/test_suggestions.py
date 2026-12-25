"""Source suggestions remain unpublished and tied to what HR actually reviewed."""

import asyncio
import secrets
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from moaref_api.db import system_session
from moaref_api.ids import new_id
from moaref_api.models.program import Program, ReferableJob
from moaref_api.services.jobs import update_from_source

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_local"
HEADERS = {"Authorization": "Bearer owner", "X-Resana-Org": ORG}
LIST = "/v1/jobs/suggestions"
IMPORT = "/v1/jobs/import"


async def seed(app: FastAPI, count: int) -> tuple[str, str, list[str]]:
    marker = secrets.token_hex(6)
    created = datetime.now(UTC)
    program = new_id("prg")
    ids = sorted([new_id("rjob") for _ in range(count)], reverse=True)
    async with system_session(app.state.sessionmaker) as db:
        db.add(Program(id=program, name="برنامه معرفی", tenant_id=ORG))
        for i, ref in enumerate([*ids, new_id("rjob"), new_id("rjob")]):
            db.add(
                ReferableJob(
                    id=ref,
                    tenant_id=ORG if i != count else "org_other",
                    program_id="",
                    source="fori" if i == count + 1 else "kadr",
                    external_ref=ref,
                    title=f"کارشناس {marker} بررسی پرونده {i}",
                    city="رشت",
                    department="توسعه",
                    created_at=created,
                    status="suggested",
                )
            )
    return marker, program, ids


async def tool(client: AsyncClient, **args: Any) -> dict[str, Any]:
    response = await client.post(
        "/mcp/",
        headers={
            **HEADERS,
            "accept": "application/json, text/event-stream",
            "idempotency-key": secrets.token_hex(12),
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "list_job_suggestions",
                "arguments": args,
            },
        },
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert not result.get("isError"), result
    return dict(result["structuredContent"])


async def test_scoped_suggestions_through_cursor_and_tool(
    app: FastAPI, client: AsyncClient
) -> None:
    marker, _, ids = await seed(app, 212)
    filters = {"source": "kadr", "q": marker}
    first = await client.get(LIST, params=filters, headers=HEADERS)
    assert first.status_code == 200
    assert first.headers["x-total-count"] == "212"
    assert [r["id"] for r in first.json()] == ids[:200]
    cursor = first.headers["x-next-cursor"]
    tail = await client.get(LIST, params={**filters, "cursor": cursor}, headers=HEADERS)
    assert tail.status_code == 200
    assert tail.headers["x-total-count"] == "212"
    assert [r["id"] for r in tail.json()] == ids[200:]
    assert "x-next-cursor" not in tail.headers
    forbidden = await client.get(
        LIST, params=filters, headers={**HEADERS, "Authorization": "Bearer reza"}
    )
    assert forbidden.status_code == 403
    mixed = await client.get(
        LIST, params={**filters, "cursor": cursor, "rows_from": 1}, headers=HEADERS
    )
    assert mixed.status_code == 422
    assert (await client.get(LIST, params={"source": "csv"}, headers=HEADERS)).status_code == 422
    batch = await tool(client, **filters, limit=100)
    assert batch["total"] == 212
    assert [r["id"] for r in batch["items"]] == ids[:20]
    assert batch["items"][0]["version"] == 1
    following = await tool(client, **filters, cursor=batch["next_cursor"], limit=7)
    assert [r["id"] for r in following["items"]] == ids[20:27]
    last = await tool(client, **filters, rows_from=201)
    assert [r["id"] for r in last["items"]] == ids[200:]


async def test_reviewed_import_is_atomic_and_replay_safe(app: FastAPI, client: AsyncClient) -> None:
    marker, program, ids = await seed(app, 2)
    body = {
        "source": "kadr",
        "program_id": program,
        "suggestion_ids": ids,
        "suggestion_versions": dict.fromkeys(ids, 1),
    }
    invalid_inputs: list[dict[str, object]] = [
        {"suggestion_ids": []},
        {"suggestion_ids": ids * 2},
        {"suggestion_versions": {ids[0]: 1}},
    ]
    for bad in invalid_inputs:
        assert (await client.post(IMPORT, json={**body, **bad}, headers=HEADERS)).status_code == 422
    wrong = await client.post(IMPORT, json={**body, "source": "fori"}, headers=HEADERS)
    assert wrong.status_code == 409
    preview = await client.post(IMPORT, json={**body, "dry_run": True}, headers=HEADERS)
    assert preview.status_code == 202
    assert preview.json()["dry_run"]
    assert preview.json()["rows_ok"] == 2
    async with system_session(app.state.sessionmaker) as db:
        for _ in range(2):
            changed = await update_from_source(
                db,
                app.state.platform,
                tenant_id=ORG,
                source="kadr",
                external_ref=ids[0],
                status="open",
                city="قم",
            )
            assert changed
            assert changed.version == 2
            assert changed.status == "suggested"
    stale = await client.post(IMPORT, json=body, headers=HEADERS)
    assert stale.status_code == 409
    assert "suggestions-changed" in stale.text
    listed = await client.get(LIST, params={"source": "kadr", "q": marker}, headers=HEADERS)
    assert listed.headers["x-total-count"] == "2"
    reviewed = {**body, "suggestion_versions": {ids[0]: 2, ids[1]: 1}, "dry_run": False}
    keys = [{**HEADERS, "idempotency-key": secrets.token_hex(16)} for _ in range(2)]
    copies = await asyncio.gather(*(client.post(IMPORT, json=reviewed, headers=h) for h in keys))
    assert sorted(r.status_code for r in copies) == [202, 409]
    accepted = next(i for i, r in enumerate(copies) if r.status_code == 202)
    replay = await client.post(IMPORT, json=reviewed, headers=keys[accepted])
    assert replay.status_code == 202
    assert replay.json()["id"] == copies[accepted].json()["id"]
    async with system_session(app.state.sessionmaker) as db:
        jobs = (await db.scalars(select(ReferableJob).where(ReferableJob.id.in_(ids)))).all()
        assert len(jobs) == 2
        assert all(j.status == "draft" and j.program_id == program for j in jobs)
