"""Exercise global directory filters against tenant-scoped PostgreSQL, including tied rows."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.db import set_tenant
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import Program, ReferableJob
from moaref_api.services.members import search_key

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_directory_pages"
STAMP = datetime(2026, 12, 26, 6, 0, tzinfo=UTC)
DEPARTMENT = "توسعه نرم‌افزار"
CITY = "کرمان"


async def directory(app: FastAPI, tenant: str = ORG, count: int = 139) -> str:
    program = new_id("prg")
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, tenant)
        session.add(Program(id=program, tenant_id=tenant, name="Engineering", status="active"))
        for i in range(count):
            department = DEPARTMENT if i < 137 else "Sales"
            name = f"کیانا منصوری {i:04d}"
            session.add(
                Member(
                    id=new_id("mem"),
                    tenant_id=tenant,
                    name=name,
                    department=department,
                    employee_code=f"HR-{i:04d}-{program[-6:]}",
                    status="active" if i < 136 else "suspended",
                    name_search=search_key(name, f"HR-{i:04d}-{program[-6:]}"),
                    created_at=STAMP,
                )
            )
            session.add(
                ReferableJob(
                    id=new_id("job"),
                    tenant_id=tenant,
                    title=f"برنامه‌نویس {i:04d}",
                    department=department,
                    program_id=program,
                    city=CITY if i < 135 else "تهران",
                    status="open" if i < 134 else "closed",
                    created_at=STAMP,
                )
            )
    return program


@pytest.mark.parametrize("resource", ["members", "jobs"])
async def test_deep_filters_and_concurrent_insert(
    client: AsyncClient, app: FastAPI, resource: str
) -> None:
    program = await directory(app)
    await directory(app, new_id("org"), 3)
    jobs = resource == "jobs"
    target = "/v1/" + resource
    params = {
        "q": "barnamenevis" if jobs else "نرم افزار",
        "department": "توسعه نرم افزار",
        "status": "open" if jobs else "active",
        "limit": "25",
    }
    if jobs:
        params.update(program_id=program, city="كرمان")
    headers = {"X-Resana-Org": ORG, "Authorization": "Bearer owner"}
    expected = 134 if jobs else 136
    denied = await client.get(
        target, headers={**headers, "Authorization": "Bearer reza"}, params=params
    )
    assert denied.status_code == 403
    first = await client.get(target, headers=headers, params=params)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["total"] == expected
    seen = [row["id"] for row in data["items"]]
    cursor = data["next_cursor"]
    assert cursor
    assert not cursor.isdecimal()
    legacy = (await client.get(target, headers=headers, params={**params, "cursor": "25"})).json()
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        newer = STAMP + timedelta(days=1)
        if jobs:
            session.add(
                ReferableJob(
                    id=new_id("job"),
                    tenant_id=ORG,
                    program_id=program,
                    title="برنامه‌نویس جدید",
                    department=DEPARTMENT,
                    city=CITY,
                    status="open",
                    created_at=newer,
                )
            )
        else:
            session.add(
                Member(
                    id=new_id("mem"),
                    tenant_id=ORG,
                    name="نغمه",
                    department=DEPARTMENT,
                    status="active",
                    created_at=newer,
                )
            )
    for n in range(5):
        page = await client.get(target, headers=headers, params={**params, "cursor": cursor})
        assert page.status_code == 200, page.text
        body = page.json()
        assert body["total"] == expected + 1
        if n == 0:
            assert [row["id"] for row in body["items"]] == [row["id"] for row in legacy["items"]]
        seen.extend(row["id"] for row in body["items"])
        cursor = body["next_cursor"]
    assert cursor is None
    assert seen == sorted(set(seen), reverse=True)
    assert len(seen) == expected
    exact = await client.get(
        target, headers=headers, params={**params, "q": "٠١٢٣" if jobs else "HR-۰۱۲۳"}
    )
    assert exact.json()["total"] == 1, exact.text
    blank = await client.get(target, headers=headers, params={**params, "department": "%"})
    assert blank.json() == {"items": [], "total": 0, "next_cursor": None}
    for invalid in ("broken", "9" * 520):
        response = await client.get(target, headers=headers, params={**params, "cursor": invalid})
        assert response.status_code == 400
