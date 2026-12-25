"""Members and jobs are searched as a whole; a page of the answer says how many there are."""

import secrets
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.db import set_tenant
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import Program, ReferableJob
from moaref_api.models.referral import Appeal, Referral
from moaref_api.models.reward import Reward
from moaref_api.services.members import search_key

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_search"


async def test_every_member_is_found(client: AsyncClient, app: FastAPI) -> None:
    mark = secrets.token_hex(4)
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        for n in range(130):
            name = "آرش میرزایی" if n == 0 else f"زهرا کاظمی {n}"
            session.add(
                Member(
                    id=new_id("mem"),
                    tenant_id=ORG,
                    name=name,
                    department=mark,
                    status="active",
                    name_search=search_key(name, None),
                )
            )

    async def ask(**query: Any) -> dict[str, Any]:
        answer = await client.get(
            "/v1/members",
            params={"department": mark, **query},
            headers={"Authorization": "Bearer owner", "X-Resana-Org": ORG},
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    for words in ("ارش", "ميرزايي", "mirzaei"):
        found = await ask(q=words)
        assert (found["total"], found["items"][0]["name"]) == (1, "آرش میرزایی"), words
    assert (await ask())["total"] == 130
    seen: list[str] = []
    cursor = None
    while True:
        page = await ask(q="كاظمي", limit=50, **({"cursor": cursor} if cursor else {}))
        assert page["total"] == 129
        seen += [m["id"] for m in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(set(seen)) == len(seen) == 129


async def test_referable_jobs_beyond_the_first_hundred(client: AsyncClient, app: FastAPI) -> None:
    program = new_id("prg")
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        session.add(
            Member(
                id=new_id("mem"), tenant_id=ORG, name="Reza", status="active", resana_user_id="reza"
            )
        )
        session.add(Program(id=program, tenant_id=ORG, name="Engineers", status="active"))
        for n in range(126):
            session.add(
                ReferableJob(
                    id=new_id("job"),
                    tenant_id=ORG,
                    title=f"Engineering {n}",
                    program_id=program,
                    status="open" if n != 0 else "closed",
                )
            )
    headers = {"Authorization": "Bearer reza", "X-Resana-Org": ORG}
    cursor = None
    seen: list[str] = []
    for _ in range(7):
        query = {"limit": "20", **({"cursor": cursor} if cursor else {})}
        answer = await client.get("/v1/me/jobs", headers=headers, params=query)
        assert answer.status_code == 200, answer.text
        page = answer.json()
        seen.extend(item["job_id"] for item in page["items"])
        assert all(item["title"] != "Engineering 0" for item in page["items"])
        cursor = page["next_cursor"]
    assert cursor is None
    assert len(set(seen)) == len(seen) == 125


async def test_reward_and_board_queue_counts(client: AsyncClient, app: FastAPI) -> None:
    member, job, program = new_id("mem"), new_id("job"), new_id("prg")
    today = date(2026, 11, 1)
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        session.add(Member(id=member, tenant_id=ORG, name="Queue tester", status="active"))
        session.add(Program(id=program, tenant_id=ORG, name="QA", status="active"))
        session.add(
            ReferableJob(id=job, tenant_id=ORG, title="QA", program_id=program, status="open")
        )
        for n in range(114):
            referral = new_id("ref")
            session.add(
                Referral(
                    id=referral,
                    tenant_id=ORG,
                    job_id=job,
                    program_id=program,
                    referrer_member_id=member,
                    mode="link",
                    status="hired",
                    confirmed_at=datetime.now(UTC),
                )
            )
            session.add(
                Reward(
                    id=new_id("rwd"),
                    tenant_id=ORG,
                    referral_id=referral,
                    member_id=member,
                    program_id=program,
                    amount_irr=1000,
                    amount_snapshot={},
                    hire_date=today,
                    eligible_at=today,
                    status="eligible" if n else "approved",
                )
            )
            session.add(
                Appeal(
                    id=new_id("app"),
                    tenant_id=ORG,
                    member_id=member,
                    subject="credit",
                    referral_id=referral,
                    body="Credit review",
                    decision_ref=referral,
                    status="open" if n else "dismissed",
                )
            )
    headers = {"Authorization": "Bearer owner", "X-Resana-Org": ORG}
    for endpoint, query, expected in (
        ("rewards", {"status": "eligible"}, 113),
        ("appeals", {"status": "open"}, 113),
        ("referrals", {"status": "hired", "sort": "days_in_status"}, 114),
    ):
        first = await client.get(f"/v1/{endpoint}", headers=headers, params={**query, "limit": 100})
        assert first.status_code == 200, first.text
        assert first.json()["total"] == expected
        following = await client.get(
            f"/v1/{endpoint}",
            headers=headers,
            params={**query, "limit": 100, "cursor": first.json()["next_cursor"]},
        )
        assert following.status_code == 200, following.text
        assert following.json()["total"] == expected
        assert following.json()["next_cursor"] is None
        assert len({r["id"] for r in first.json()["items"] + following.json()["items"]}) == expected
