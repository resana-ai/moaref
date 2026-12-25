"""The last place of a plan, asked for twice at the same moment, is given once."""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import func, select

from moaref_api.db import system_session
from moaref_api.models.member import Member
from moaref_api.models.program import Campaign, Program
from moaref_api.platform.models import Entitlements
from moaref_api.services import campaigns

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_local"
OWNER = {"Authorization": "Bearer owner", "X-Resana-Org": ORG}


async def used(app: FastAPI, model: Any, *where: Any) -> int:
    async with system_session(app.state.sessionmaker) as session:
        counted = select(func.count()).select_from(model).where(model.tenant_id == ORG, *where)
        return int(await session.scalar(counted) or 0)


@pytest.mark.parametrize("limit", ["programs", "members"])
async def test_the_last_place_is_given_once(
    client: AsyncClient, app: FastAPI, core: Any, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    if limit == "programs":
        counted: tuple[Any, ...] = (Program, Program.status != "archived")
        path = "/v1/programs"
        bodies = [{"name": f"برنامه‌ی معرفی {n}"} for n in ("تهران", "شیراز")]
    else:
        counted = (Member, Member.status.in_(("active", "invited")))
        path = "/v1/members"
        bodies = [
            {"name": name, "mobile": f"0913{secrets.randbelow(10**7):07d}", "department": "فروش"}
            for name in ("نیلوفر رضایی", "امیر صادقی")
        ]
    before = await used(app, *counted)

    async def plan(_: str) -> Entitlements:
        return Entitlements(plan="moaref-free", limits={limit: before + 1})

    monkeypatch.setattr(core, "entitlements", plan)
    both = await asyncio.gather(*(client.post(path, json=b, headers=OWNER) for b in bodies))
    assert sorted(r.is_success for r in both) == [False, True], [r.text for r in both]
    refused = next(r for r in both if not r.is_success)
    assert (refused.status_code, refused.json()["limit"]) == (403, limit)
    assert await used(app, *counted) == before + 1


async def test_campaign_quota_covers_future_windows_and_rescheduling(
    client: AsyncClient, app: FastAPI, core: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    cap = 0

    async def plan(_: str) -> Entitlements:
        return Entitlements(
            plan="moaref-local", limits={"programs": -1, "open_jobs": -1, "active_campaigns": cap}
        )

    monkeypatch.setattr(core, "entitlements", plan)

    async def create(path: str, **body: Any) -> str:
        response = await client.post(path, headers=OWNER, json=body)
        assert response.is_success, response.text
        return str(response.json().get("id", ""))

    program = await create("/v1/programs", name="برنامه پاداش")
    path = f"/v1/programs/{program}"
    await create(f"{path}/terms", body_md="قوانین برنامه معرفی همکار", change_summary="نسخه اول")
    await create(f"{path}/activate")
    job = await create(
        "/v1/jobs", program_id=program, title="کارشناس فروش", department="فروش", status="open"
    )
    start = datetime.now(UTC) + timedelta(days=60)
    path = "/v1/campaigns"

    def window(day: int) -> dict[str, Any]:
        return {
            "program_id": program,
            "name": "پویش بهار",
            "job_ids": [job],
            "multiplier": 2,
            "starts_at": (start + timedelta(days=day)).isoformat(),
            "ends_at": (start + timedelta(days=day + 1)).isoformat(),
        }

    denied = await client.post(path, headers=OWNER, json=window(0))
    assert denied.status_code == 403
    assert denied.json()["limit"] == "active_campaigns"
    cap = 1
    both = await asyncio.gather(
        *(client.post(path, headers=OWNER, json=window(0)) for _ in range(2))
    )
    assert sorted(r.status_code for r in both) == [201, 403], [r.text for r in both]
    adjacent = await create(path, **window(1))
    read = await client.get(f"{path}/{adjacent}", headers=OWNER)
    refused = await client.patch(
        f"{path}/{adjacent}",
        headers={**OWNER, "If-Match": read.headers["etag"]},
        json={"starts_at": start.isoformat()},
    )
    assert refused.status_code == 403
    unchanged = await client.get(f"{path}/{adjacent}", headers=OWNER)
    assert unchanged.json()["starts_at"] == read.json()["starts_at"]
    assert unchanged.headers["etag"] == read.headers["etag"]

    # Even before a worker updates the stored status, exactly the second window is visible.
    monkeypatch.setattr(campaigns, "now", lambda: start + timedelta(days=1))
    async with system_session(app.state.sessionmaker) as session:
        visible = select(Campaign.id).where(
            Campaign.program_id == program, campaigns.active_window()
        )
        assert list(await session.scalars(visible)) == [adjacent]
