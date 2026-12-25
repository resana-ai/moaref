"""Moaref and the rest of the Resana hire stack, on real Core: the event it publishes, Fori's and
Pazira's events it follows (they do not run here: their payloads are checked against their own
published contracts, copied into contracts/events/consumed/), the token Core issues it for Fori's
API, and an organisation its owner closes at Core."""

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import jwt
import pytest
from aiokafka import AIOKafkaProducer
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from moaref_api.db import system_session
from moaref_api.events.consumer import handle
from moaref_api.events.handlers import HANDLERS
from moaref_api.events.relay import relay_once
from moaref_api.models.member import MemberInvitation, ShareLink
from moaref_api.models.platform import ClosedOrg, OutboxEvent
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.platform import Platform
from moaref_api.platform.http import UpstreamProblem
from moaref_api.security import signing_key
from moaref_api.services import housekeeping, tokens
from moaref_api.services.common import today_tehran
from moaref_api.services.notify import INTERNAL_NOTIFY
from moaref_api.settings import get_settings
from moaref_common.cloudevents import dumps, loads, make_event

from .helpers import (
    TERMS,
    apply_via_link,
    from_bus,
    join_member,
    make_job,
    make_program,
    publish,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
TODAY = today_tehran()
CONTRACTS = Path(__file__).resolve().parents[4] / "contracts" / "events"


async def _referral(app: FastAPI, client: AsyncClient, as_user: AsUser) -> str:
    """A member's link, and the friend (usr_sina) who confirmed through it: the referral id."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    return str((await apply_via_link(client, as_user, code))["referral_id"])


async def _claims(token: str, audience: str) -> dict[str, Any]:
    """The token's claims, verified with Core's published keys for ``audience``."""
    claims: dict[str, Any] = jwt.decode(
        token,
        await signing_key(token),
        algorithms=["RS256", "ES256"],
        audience=audience,
        issuer=str(get_settings().oidc_issuer).rstrip("/"),
    )
    return claims


async def test_a_submitted_referral_reaches_the_bus_as_its_contract_says(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    """Kadr and Ahanroba consume moaref.referral.submitted: the relay puts it on the real bus and
    the CloudEvent there validates, whole, against contracts/events/. Ids only, no contact."""
    referral_id = await _referral(app, client, as_user)
    producer = AIOKafkaProducer(bootstrap_servers=people.core.kafka)
    await producer.start()
    try:
        assert await relay_once(app.state.sessionmaker, producer) >= 1
    finally:
        await producer.stop()
    event = await from_bus(
        app,
        people,
        "moaref.referral.submitted",
        lambda e: e["data"]["referral_id"] == referral_id,
    )
    schema = json.loads((CONTRACTS / "moaref.referral.submitted.json").read_text())
    jsonschema.Draft202012Validator(schema).validate(event)
    assert event["tenantid"] == people.org("org_test")
    assert event["data"]["candidate_resana_user_id"] == people.uid("usr_sina")
    assert event["data"]["referrer_user_id"] == people.uid("usr_member")
    assert not {"name", "mobile", "phone", "email", "resume_file_id"} & set(event["data"])


async def test_core_issues_moaref_a_short_token_for_foris_hires_only(
    client: AsyncClient, platform: Platform
) -> None:
    """Fori's manifest lets Moaref have ``fori.hires:read`` (accepts_from: moaref); Core issues
    it as a five-minute service token for Fori's API, of no use anywhere else."""
    token = await platform.product_token("fori", "fori.hires:read")
    claims = await _claims(token, "fori")
    audiences = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
    assert "moaref" not in audiences
    assert (claims["product"], claims["token_type"]) == ("moaref", "service")
    assert claims["scope"] == "fori.hires:read"
    assert claims["exp"] - claims["iat"] <= 300
    assert await platform.product_token("fori", "fori.hires:read") == token  # cached
    refused = await client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert refused.status_code == 401  # not a token for Moaref's own API
    # a scope Fori does not accept from Moaref is refused by Core
    with pytest.raises(UpstreamProblem) as exc:
        await platform.product_token("fori", "fori.applications:read")
    assert exc.value.upstream_status == 400


async def test_a_fori_hire_moves_the_referral_and_asks_fori_for_the_first_day(
    app: FastAPI,
    client: AsyncClient,
    as_user: AsUser,
    people: Any,
    recorder: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HR invited the friend to a Fori branch with Moaref's referral id (referral_ref). Fori's
    application events move the referral; its hire makes Moaref read the first working day from
    Fori's ``GET /v1/hires`` with the token Core issued for it. Fori does not run here: its
    address is a recording endpoint, which lists no hire, so the day of the hire counts."""
    referral_id = await _referral(app, client, as_user)
    org = people.org("org_test")
    monkeypatch.setenv("MOAREF_FORI_API_URL", recorder.url)
    get_settings.cache_clear()
    await publish(
        app,
        people,
        "fori.application.received",
        {
            "application_id": "fapp_sina",
            "requisition_id": "freq_cashier",
            "branch_ids": ["fbr_valiasr"],
            "source": {"channel": "referral"},
            "eligibility": "eligible",
            "referral_ref": referral_id,
        },
    )
    await publish(
        app,
        people,
        "fori.application.status_changed",
        {"application_id": "fapp_sina", "status": "booked", "changed_at": "2026-12-08T10:00:00Z"},
    )
    as_user("usr_admin")
    assert (await client.get(f"/v1/referrals/{referral_id}")).json()["status"] == "interviewing"
    await publish(
        app,
        people,
        "fori.candidate.hired",
        {
            "application_id": "fapp_sina",
            "applicant_id": "fapl_sina",
            "tenant_id": org,
            "hire_ref": {"product": "fori", "ref_id": "fapp_sina"},
            "opening_id": "fopn_cashier",
            "branch_id": "fbr_valiasr",
            "offer_id": "foff_sina",
            "source": "referral",
            "resana_user_id": people.uid("usr_sina"),
            "hired_at": f"{TODAY.isoformat()}T07:00:00Z",
        },
    )
    hired = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert (hired["status"], hired["hire_date"]) == ("hired", TODAY.isoformat())
    assert hired["reward"]["status"] == "pending_probation"
    # what Moaref asked Fori: hires starting from that day, as Moaref, for this organisation
    (asked,) = recorder.received("/v1/hires")
    assert (asked["method"], asked["query"]) == ("GET", f"from={TODAY.isoformat()}")
    assert asked["headers"]["x-resana-org"] == org
    bearer = asked["headers"]["authorization"].removeprefix("Bearer ")
    claims = await _claims(bearer, "fori")
    assert (claims["product"], claims["scope"]) == ("moaref", "fori.hires:read")
    # Pazira onboarded the Fori hire and names it; probation passed, so the reward falls due
    await publish(
        app,
        people,
        "pazira.probation.ended",
        {
            "new_hire_id": "nh_sina",
            "tenant_id": org,
            "source_ref": {"product": "fori", "ref_id": "fapp_sina"},
            "outcome": "passed",
            "ended_at": "2027-03-08T08:00:00Z",
        },
    )
    reward = (await client.get("/v1/rewards")).json()["items"][0]
    assert (reward["eligible_at"], reward["eligibility_source"]) == ("2027-03-08", "pazira")
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert (referral.ats or {})["fori_application_id"] == "fapp_sina"


async def test_a_closed_organisation_is_served_no_more(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    """An owner closes the organisation at Core. Core closes its board jobs (reason org_closed)
    and announces core.org.closed; Moaref closes its jobs without telling link holders, revokes
    the links, answers 404 to everyone, drops what is still queued for it and bills it no more."""
    core = people.core
    owner = await asyncio.to_thread(core.sign_up, "usr_closing", "کامران دانشور")
    await asyncio.to_thread(core.verify_phone, owner, "+989121118888")
    org = await asyncio.to_thread(core.create_org, "org_closing", owner, "کارگاه دانشور")
    await asyncio.to_thread(core.install, org, owner)
    await asyncio.to_thread(people.set_plan, org, "moaref-growth")
    await asyncio.to_thread(
        core.verify_company, owner, core.people["usr_ops"], org, "کارگاه دانشور"
    )
    await asyncio.to_thread(core.install, org, owner, "kadr")
    as_user("usr_closing", org=org)
    program = await client.post(
        "/v1/programs", json={"name": "معرفی دانشور", "default_reward": {"amount": 10**8}}
    )
    assert program.status_code == 201, program.text
    program_id = program.json()["id"]
    for step, body in (
        ("terms", {"body_md": TERMS, "change_summary": "نسخه‌ی اول"}),
        ("activate", None),
    ):
        done = await client.post(f"/v1/programs/{program_id}/{step}", json=body)
        assert done.status_code in (200, 201), done.text
    # its ATS (Kadr, called as Kadr calls Core) has a job on Resana's board; HR imports it
    async with httpx.AsyncClient(
        base_url=core.platform_url,
        headers={
            "Authorization": f"Bearer {core.service_token('kadr', 'platform')}",
            "X-Resana-Org": org,
        },
        timeout=10,
    ) as kadr:
        published = await kadr.post(
            "/jobs",
            json={
                "external_id": "kadr-closing-1",
                "title": "سرپرست کارگاه",
                "description_fa": "سرپرستی شیفت و نظم کارگاه تولید.",
                "city": "اصفهان",
            },
        )
        assert published.status_code == 201, published.text
    board_job = published.json()["id"]
    await from_bus(app, people, "core.job.published", lambda e: e["data"]["job_id"] == board_job)
    suggestion = next(
        s
        for s in (await client.get("/v1/jobs/suggestions", params={"source": "core"})).json()
        if s["external_ref"] == board_job
    )
    imported = await client.post(
        "/v1/jobs/import",
        json={"source": "core", "program_id": program_id, "suggestion_ids": [suggestion["id"]]},
    )
    assert imported.json()["rows_ok"] == 1
    path = f"/v1/jobs/{suggestion['id']}"
    opened = await client.patch(
        path,
        json={"status": "open", "resume_required": False},
        headers={"If-Match": (await client.get(path)).headers["ETag"]},
    )
    assert opened.status_code == 200, opened.text
    # the owner is also a referrer, with a link to that job
    invited = await client.post(
        "/v1/members", json={"name": "کامران دانشور", "mobile": "09121118888"}
    )
    assert invited.status_code == 201, invited.text
    async with system_session(app.state.sessionmaker) as session:
        invitation = await session.scalar(
            select(MemberInvitation).where(MemberInvitation.member_id == invited.json()["id"])
        )
        assert invitation is not None
        token = tokens.member_invite(invitation)
    joined = await client.post("/v1/members/join", json={"token": token})
    assert joined.status_code == 200, joined.text
    for terms in (await client.get("/v1/me")).json()["programs"]:
        await client.post(
            "/v1/me/terms/accept",
            json={"program_id": terms["id"], "version": terms["terms_version"]},
        )
    link = await client.post("/v1/me/share-links", json={"job_id": suggestion["id"]})
    assert link.status_code in (200, 201), link.text
    code = link.json()["code"]
    # the owner closes the organisation at Core
    await asyncio.to_thread(core.close_org, owner, org)
    closed_job = await from_bus(
        app, people, "core.job.closed", lambda e: e["data"]["job_id"] == board_job
    )
    assert closed_job["data"]["reason"] == "org_closed"
    closure = await from_bus(app, people, "core.org.closed", lambda e: e["data"]["org_id"] == org)
    async with system_session(app.state.sessionmaker) as session:
        assert await session.get(ClosedOrg, org) is not None
        statuses = (
            await session.scalars(select(ReferableJob.status).where(ReferableJob.tenant_id == org))
        ).all()
        assert set(statuses) == {"closed"}
        share = await session.scalar(select(ShareLink).where(ShareLink.code == code))
        assert share is not None
        assert share.revoked_at is not None
        # nobody was told that the job closed: the organisation closed
        queued = [loads(row.payload) for row in (await session.scalars(select(OutboxEvent))).all()]
        assert not [
            e
            for e in queued
            if e["type"] == INTERNAL_NOTIFY and e["data"]["template"] == "moaref.job_closed"
        ]
        assert await housekeeping.report_usage(session, app.state.platform) == 0  # billed no more
    # 404 for everyone, as from Core; the friend's link is no longer active
    gone = await client.get("/v1/me")
    assert (gone.status_code, gone.json()["code"]) == (404, "org_closed")
    as_user("usr_neda", org=None)
    assert (await client.get(f"/v1/public/apply/{code}")).status_code == 410
    # what was still queued for it is dropped; the closure is handled once
    late = make_event(
        type=INTERNAL_NOTIFY,
        source="moaref",
        subject="hr",
        data={"template": "moaref.stale_weekly", "recipient": {"kind": "role", "ref": "hr"}},
        tenant_id=org,
    )
    sessionmaker, platform = app.state.sessionmaker, app.state.platform
    assert not await handle(sessionmaker, platform, HANDLERS, dumps(late))
    assert not await handle(sessionmaker, platform, HANDLERS, dumps(closure))
    again = make_event(
        type="core.org.closed", source="core", subject=org, data=closure["data"], tenant_id=org
    )
    assert await handle(sessionmaker, platform, HANDLERS, dumps(again))
