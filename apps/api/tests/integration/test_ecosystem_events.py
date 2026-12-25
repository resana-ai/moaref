"""Moaref on the shared Resana event bus: a referral delivered to Kadr through Core's marketplace
follows Kadr's stage events and Pazira's probation outcome by the ids Resana Core assigned."""

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.db import system_session
from moaref_api.models.referral import Referral

from .helpers import apply_via_link, join_member, make_job, make_program, publish

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]


async def test_kadr_and_pazira_events_follow_a_referral_by_resana_ids(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        referral.ats = {"kind": "kadr", "state": "delivered", "external_ref": "mapp_eco_1"}

    async def deliver(event_type: str, data: dict[str, Any]) -> None:
        """Kadr and Pazira do not run here: the event goes through the bus, its data checked
        against the publishing product's own contract first."""
        await publish(app, people, event_type, data)

    stage = {
        "application_id": "app_kadr_1",
        "job_id": "job_kadr_1",
        "from_stage": "stg_1",
        "to_stage": "stg_2",
        "stage_category": "interview",
        "status": "active",
        "actor": {"type": "user", "id": "usr_recruiter"},
        "resana_application_id": "mapp_eco_1",
    }
    await deliver("kadr.application.stage_changed", {**stage, "core_status": "interview"})
    as_user("usr_admin")
    seen = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert seen["status"] == "interviewing"
    await deliver(
        "kadr.application.stage_changed",
        {**stage, "core_status": "hired", "status": "hired", "stage_category": "hired"},
    )
    assert (await client.get(f"/v1/referrals/{referral_id}")).json()["status"] == "hired"

    # Pazira names the person by their Resana account and the application it onboarded from
    await deliver(
        "pazira.probation.ended",
        {
            "new_hire_id": "nh_1",
            "tenant_id": people.org("org_test"),
            "outcome": "passed",
            "ended_at": "2026-12-01T00:00:00Z",
            "resana_user_id": people.uid("usr_sina"),
            "source_ref": {"product": "kadr", "ref_id": "app_kadr_1"},
        },
    )
    rewards = (await client.get("/v1/rewards")).json()["items"]
    mine = [r for r in rewards if r.get("referral_id") == referral_id] or rewards
    assert mine[0]["eligible_at"] == "2026-12-01"
    assert mine[0]["eligibility_source"] == "pazira"
