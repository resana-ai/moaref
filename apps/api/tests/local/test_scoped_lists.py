"""Search each role's authorized rows in the application and its MCP tools."""

import time
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from test_directory_pages import STAMP, directory

from moaref_api.db import set_tenant
from moaref_api.domain import contacts
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.services.common import secret

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def populate(app: FastAPI, tenant: str) -> tuple[str, str]:
    program = await directory(app, tenant, 139)
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, tenant)
        job = await session.scalar(
            select(ReferableJob.id).where(ReferableJob.status == "open").limit(1)
        )
        member = await session.scalar(select(Member.id).limit(1))
        assert job is not None
        for i in range(139):
            session.add(
                Referral(
                    id=new_id("ref"),
                    tenant_id=tenant,
                    job_id=job,
                    program_id=program,
                    referrer_member_id=member,
                    mode="link",
                    status="hired" if i < 137 else "in_review",
                    name_index=contacts.name_index(
                        secret(), tenant, "آرش میرزایی" if i != 135 else "Other"
                    ),
                    ats={"state": "delivered" if i <= 135 else "pending"},
                    confirmed_at=STAMP if i != 134 else None,
                    created_at=STAMP,
                )
            )
        return program, str(job)


async def test_scoped_list_matrix(client: AsyncClient, app: FastAPI) -> None:
    tenant = new_id("org")
    program, job = await populate(app, tenant)
    await populate(app, new_id("org"))
    owner = {"Authorization": "Bearer owner", "X-Resana-Org": tenant}
    member = {**owner, "Authorization": "Bearer reza"}

    async def tool(name: str, args: dict[str, Any], *, denied: bool = False) -> dict[str, Any]:
        response = await client.post(
            "/mcp/",
            headers={
                **(member if denied else owner),
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            },
        )
        assert response.status_code == 200, response.text
        return dict(response.json()["result"])

    for resource, base, expected in (
        ("members", {"q": "كيانا", "status": "active", "department": "توسعه نرم افزار"}, 136),
        (
            "jobs",
            {"q": "barnamenevis", "status": "open", "city": "كرمان", "program_id": program},
            134,
        ),
        ("referrals", {"status": "hired", "job_id": job, "sync_state": "delivered"}, 135),
    ):
        path = "/v1/" + resource
        name = "list_" + resource
        args: dict[str, Any] = dict(base)
        if resource == "referrals":
            args["status"] = ["hired"]
        missing = await client.get(path, params=base, headers=member)
        assert missing.status_code == 403
        rejected = await tool(name, args, denied=True)
        assert rejected.get("isError") or "error" in rejected.get("structuredContent", {}), rejected
        query: dict[str, str | int] = {**base, "limit": 23}
        result: list[str] = []
        assistant: list[str] = []
        for mode in ("web", "mcp"):
            cursor: str | None = None
            found = result if mode == "web" else assistant
            for _ in range(22):
                pages: dict[str, str] = {"cursor": cursor} if cursor else {}
                started = time.monotonic()
                if mode == "web":
                    response = await client.get(path, headers=owner, params={**query, **pages})
                    assert response.status_code == 200, response.text
                    data = response.json()
                    found.extend(item["id"] for item in data["items"])
                else:
                    output = await tool(name, {**args, **pages})
                    assert "structuredContent" in output, output
                    data = output["structuredContent"]
                    assert "آرش" not in str(data)
                    assert "contact" not in str(data)
                    assert "name_index" not in str(data)
                    key = "referral_id" if resource == "referrals" else "id"
                    found.extend(item[key] for item in data["items"])
                assert data["total"] == expected, (mode, resource, data.get("total"))
                assert time.monotonic() - started < 1
                cursor = data.get("next_cursor")
                if not cursor:
                    break
            assert cursor is None
            assert len(found) == expected
            assert len(set(found)) == expected
        assert result == assistant
        for bad in ({"cursor": "bad-cursor"}, {"limit": 0}, {"q": "x" * 110}):
            assert (await client.get(path, headers=owner, params=bad)).status_code in (400, 422)
        empty = await client.get(path, headers=owner, params={"q": "nonmatching"})
        assert empty.json()["total"] == 0
    for question in ("ميرزايي ارش", "آرش میرزایی"):
        hits = await client.get(
            "/v1/referrals",
            headers=owner,
            params={"q": question, "status": "hired", "sync_state": "delivered"},
        )
        assert hits.json()["total"] == 134, hits.text[:220]
    for empty_query in ("آ", "_"):
        hits = await client.get("/v1/referrals", headers=owner, params={"q": empty_query})
        assert hits.json()["total"] == 0
    invalid = await tool("list_referrals", {"status": ["pending_candidate"]})
    assert invalid["isError"]
    for private in ("کیانا", "میرزایی"):
        assert (await tool("search_records", {"q": private}))["structuredContent"]["total"] == 0
    assert (await tool("search_records", {"q": "برنامه"}))["structuredContent"]["total"] == 139
    assert (await tool("search_records", {"q": "برنامه"}, denied=True))["isError"]
