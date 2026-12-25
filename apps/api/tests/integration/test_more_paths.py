"""Less travelled paths: destination management, e-mail and Core destinations, more exports,
appeal kinds, reviews and event handlers."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from moaref_api.db import system_session
from moaref_api.errors import Problem
from moaref_api.models.ops import Delivery
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.services.common import now, today_tehran

from .helpers import (
    PDF,
    apply_via_link,
    ats_endpoint,
    drain,
    from_bus,
    join_member,
    make_job,
    make_program,
    publish,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox: what reached people through Core
TODAY = today_tehran()


async def _referral(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> tuple[dict[str, Any], str]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    return job, code


async def test_destination_management(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    endpoint, received = ats_endpoint(people, status="202")
    as_user("usr_admin")
    hook = (
        await client.post(
            "/v1/ats-connections", json={"name": "وب‌هوک", "kind": "webhook", "endpoint": endpoint}
        )
    ).json()
    mail = (
        await client.post(
            "/v1/ats-connections",
            json={"name": "ایمیل", "kind": "email", "email_to": "HR@Example.com"},
        )
    ).json()
    assert mail["email_to"] == "hr@example.com"
    bad = await client.post(
        "/v1/ats-connections", json={"name": "ایمیل", "kind": "email", "email_to": "nope"}
    )
    assert bad.status_code == 422
    path = f"/v1/ats-connections/{hook['id']}"
    patched = await client.patch(
        path,
        json={"status_mapping": {"Phone Screen": "in_review"}, "name": "ATS"},
        headers={"If-Match": '"1"'},
    )
    assert patched.json()["status_mapping"] == {"Phone Screen": "in_review"}
    rotated = (await client.post(f"{path}/rotate-secret")).json()["secret"]
    assert rotated != hook["secret"]
    tested = (await client.post(f"{path}/test")).json()
    assert tested["ok"] is True
    assert tested["http_status"] == 202
    assert "python" in tested["inbound_signature_example"]
    assert people.core.received(received)[-1]["headers"]["resana-signature"]
    mailed = (await client.post(f"/v1/ats-connections/{mail['id']}/test")).json()
    assert mailed["ok"] is True
    assert people.core.wait_mail(
        "hr@example.com", after=inbox.since, accept=lambda text: "آزمایشی" in text
    )
    assert len((await client.get("/v1/ats-connections")).json()) == 2
    removed = await client.delete(path, params={"pending": "move", "move_to": mail["id"]})
    assert removed.json() == {"pending_handled": 0}
    as_user("usr_recruiter")
    assert (await client.get("/v1/ats-connections")).status_code == 403


async def test_email_and_core_destinations(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    job, code = await _referral(app, client, as_user)
    program_id = job["program_id"]
    as_user("usr_admin")
    mail = (
        await client.post(
            "/v1/ats-connections",
            json={
                "name": "ایمیل",
                "kind": "email",
                "email_to": "hr@example.com",
                "make_default": True,
            },
        )
    ).json()
    first = (await apply_via_link(client, as_user, code))["referral_id"]
    await drain(app)
    # HR's mailbox gets the referral the candidate agreed to share
    email = people.core.wait_mail(
        "hr@example.com", after=inbox.since, accept=lambda text: first in text
    )
    assert "سینا محمدی" in email
    assert "9123456789" in email  # the mobile the candidate confirmed
    # email destinations keep manual status changes
    as_user("usr_admin")
    assert (
        await client.post(f"/v1/referrals/{first}/status", json={"status": "in_review"})
    ).status_code == 200
    # The organisation's ATS (Kadr, which does not run here: the test calls Core as Kadr does)
    # publishes a job on Resana; Moaref hears core.job.published and HR imports it
    org = people.org("org_test")
    people.core.install(org, people.person("usr_admin"), "kadr")
    kadr = httpx.AsyncClient(
        base_url=people.core.platform_url,
        headers={
            "Authorization": f"Bearer {people.core.service_token('kadr', 'platform')}",
            "X-Resana-Org": org,
        },
        timeout=10,
    )
    kadr_job = f"kadr-{uuid.uuid4().hex[:8]}"
    published = await kadr.post(
        "/jobs",
        json={
            "external_id": kadr_job,
            "title": "برنامه‌نویس بک‌اند",
            "description_fa": "طراحی و نگه‌داری سرویس‌های پایتون و پایگاه داده‌ی پستگرس.",
            "city": "تهران",
        },
    )
    assert published.status_code == 201, published.text
    board_job = published.json()["id"]
    first = await from_bus(
        app, people, "core.job.published", lambda e: e["data"]["job_id"] == board_job
    )
    as_user("usr_admin")
    suggestion = next(
        s
        for s in (await client.get("/v1/jobs/suggestions", params={"source": "core"})).json()
        if s["external_ref"] == board_job
    )
    # the suggestion shows the job as Resana's board does: its title, city and page
    assert (suggestion["title"], suggestion["city"]) == ("برنامه‌نویس بک‌اند", "تهران")
    imported = await client.post(
        "/v1/jobs/import",
        json={"source": "core", "program_id": program_id, "suggestion_ids": [suggestion["id"]]},
    )
    assert imported.json()["rows_ok"] == 1
    assert suggestion["details_url"] == published.json()["url"]
    # Core's pipeline: an application with the candidate's grant, then status events
    core = (await client.post("/v1/ats-connections", json={"name": "رسانا", "kind": "core"})).json()
    path = f"/v1/jobs/{suggestion['id']}"
    etag = (await client.get(path)).headers["ETag"]
    opened = await client.patch(
        path,
        json={
            "ats_connection_id": core["id"],
            "status": "open",
            "resume_required": False,
            **({"rule_id": job["rule_id"]} if job["rule_id"] else {}),
        },
        headers={"If-Match": etag},
    )
    assert opened.status_code == 200, opened.text
    second_member = await join_member(
        app,
        client,
        as_user,
        user="usr_member2",
        name="علی رضایی",
        mobile="09120000006",
        code="1002",
    )
    assert second_member["id"]
    as_user("usr_member2")
    code2 = (await client.post("/v1/me/share-links", json={"job_id": suggestion["id"]})).json()[
        "code"
    ]
    second = (await apply_via_link(client, as_user, code2, candidate="usr_neda", name="ندا حسینی"))[
        "referral_id"
    ]
    await drain(app)
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, second)
        assert referral is not None
        assert referral.ats is not None
        application_id = referral.ats["external_ref"]
    as_user("usr_admin")
    assert (await client.get(f"/v1/referrals/{second}")).json()["ats"]["state"] == "delivered"
    # Kadr pauses the job on Resana's board and publishes it again; Moaref's job follows
    paused = await kadr.patch(f"/jobs/{board_job}", json={"status": "paused"})
    assert paused.status_code == 200, paused.text
    await from_bus(app, people, "core.job.updated", lambda e: e["data"]["job_id"] == board_job)
    assert (await client.get(path)).json()["status"] == "paused"
    again = await kadr.patch(f"/jobs/{board_job}", json={"status": "published"})
    assert again.status_code == 200, again.text
    await from_bus(
        app,
        people,
        "core.job.published",
        lambda e: e["data"]["job_id"] == board_job and e["id"] != first["id"],
    )
    assert (await client.get(path)).json()["status"] == "open"
    # Kadr, which owns the job, moves the application at Core; Core tells everyone on the bus
    moved = await kadr.post(f"/applications/{application_id}/status", json={"status": "interview"})
    await kadr.aclose()
    assert moved.status_code == 200, moved.text
    await from_bus(
        app,
        people,
        "core.application.status_changed",
        lambda e: e["data"]["application_id"] == application_id,
    )
    assert (await client.get(f"/v1/referrals/{second}")).json()["status"] == "interviewing"
    # In Kadr the application has its own id; Kadr's stage event names the board's next to it,
    # and its hire event only its own (payloads as Kadr's contracts publish them)
    kadr_application = f"kapp_{uuid.uuid4().hex[:10]}"
    await publish(
        app,
        people,
        "kadr.application.stage_changed",
        {
            "application_id": kadr_application,
            "job_id": kadr_job,
            "from_stage": "مصاحبه‌ی فنی",
            "to_stage": "پیشنهاد کار",
            "stage_category": "offer",
            "core_status": "offer",
            "status": "active",
            "actor": {"type": "user", "id": "kusr_recruiter"},
            "resana_application_id": application_id,
        },
    )
    assert (await client.get(f"/v1/referrals/{second}")).json()["status"] == "offer"
    await publish(
        app,
        people,
        "kadr.candidate.hired",
        {
            "application_id": kadr_application,
            "candidate_id": "kcan_neda",
            "job_id": kadr_job,
            "hired_at": f"{TODAY.isoformat()}T06:30:00Z",
            "source": "referral",
        },
    )
    hired = (await client.get(f"/v1/referrals/{second}")).json()
    assert hired["status"] == "hired"
    assert hired["reward"]["status"] == "pending_probation"
    assert hired["hire_date"] == TODAY.isoformat()
    assert mail["id"]


def _job_event(job_id: str) -> Callable[[dict[str, Any]], bool]:
    return lambda event: bool(event["data"]["job_id"] == job_id)


async def test_board_jobs_close_when_the_product_that_published_them_is_uninstalled(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    program = await make_program(client, as_user)
    org, owner = people.org("org_test"), people.person("usr_admin")
    people.core.install(org, owner, "kadr")
    async with httpx.AsyncClient(
        base_url=people.core.platform_url,
        headers={
            "Authorization": f"Bearer {people.core.service_token('kadr', 'platform')}",
            "X-Resana-Org": org,
        },
        timeout=10,
    ) as kadr:
        board = []
        for title in ("برنامه‌نویس بک‌اند", "طراح محصول"):
            published = await kadr.post(
                "/jobs",
                json={
                    "external_id": f"kadr-{uuid.uuid4().hex[:8]}",
                    "title": title,
                    "description_fa": "شرح وظایف این موقعیت در سامانه‌ی کادر ثبت شده است.",
                    "city": "تهران",
                },
            )
            assert published.status_code == 201, published.text
            board.append(published.json()["id"])
    for job_id in board:
        await from_bus(app, people, "core.job.published", _job_event(job_id))
    as_user("usr_admin")
    suggested = {
        s["external_ref"]: s
        for s in (await client.get("/v1/jobs/suggestions", params={"source": "core"})).json()
    }
    taken = suggested[board[0]]["id"]
    imported = await client.post(
        "/v1/jobs/import",
        json={"source": "core", "program_id": program["id"], "suggestion_ids": [taken]},
    )
    assert imported.json()["rows_ok"] == 1
    core = (await client.post("/v1/ats-connections", json={"name": "رسانا", "kind": "core"})).json()
    path = f"/v1/jobs/{taken}"
    opened = await client.patch(
        path,
        json={"ats_connection_id": core["id"], "status": "open", "resume_required": False},
        headers={"If-Match": (await client.get(path)).headers["ETag"]},
    )
    assert opened.status_code == 200, opened.text
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": taken})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    # the organisation uninstalls Kadr before the referral reaches Resana's board
    people.core.uninstall(org, owner, "kadr")
    try:
        await drain(app)  # Core answers 409 job_not_open: no retries, the job closes here too
        as_user("usr_admin")
        referral = (await client.get(f"/v1/referrals/{referral_id}")).json()
        assert referral["ats"]["state"] == "job_closed"
        assert (await client.get(path)).json()["status"] == "closed"
        async with system_session(app.state.sessionmaker) as session:
            delivery = await session.scalar(
                select(Delivery).where(Delivery.referral_id == referral_id)
            )
            assert delivery is not None
            assert (delivery.status, delivery.last_error) == ("failed", "job_not_open")
        # a friend opening the link now sees that the job is closed, not an error
        as_user("usr_neda", org=None)
        landing = await client.get(f"/v1/public/apply/{code}")
        assert landing.json()["state"] == "job_closed"
        # Core closes both jobs with reason product_uninstalled; the suggestion goes away
        for job_id in board:
            closed = await from_bus(app, people, "core.job.closed", _job_event(job_id))
            assert closed["data"]["reason"] == "product_uninstalled"
        as_user("usr_admin")
        left = (await client.get("/v1/jobs/suggestions", params={"source": "core"})).json()
        assert board[1] not in {s["external_ref"] for s in left}
        assert (await client.get(path)).json()["status"] == "closed"
    finally:
        people.core.install(org, owner, "kadr")  # as the other tests expect it


async def test_more_exports_and_appeal_kinds(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    job, code = await _referral(app, client, as_user)
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_member")
    await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "friend"}
    )
    as_user("usr_admin")
    await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": TODAY.isoformat()},
    )
    reward_id = hired.json()["reward"]["id"]
    for body in (
        {"kind": "rewards", "filters": {"status": "pending_probation"}},
        {"kind": "referrals", "format": "xlsx", "filters": {"status": ["hired"]}},
        *(
            {"kind": "report", "report": name}
            for name in ("overview", "funnel", "members", "rewards", "channels")
        ),
    ):
        created = await client.post("/v1/exports", json=body)
        assert created.status_code == 202, created.text
        await drain(app)
        assert (await client.get(f"/v1/exports/{created.json()['id']}")).json()[
            "status"
        ] == "completed"
    missing = await client.post("/v1/exports", json={"kind": "report"})
    assert missing.status_code == 422
    # an amount appeal holds the reward until HR decides
    as_user("usr_member")
    appeal = await client.post(
        "/v1/me/appeals",
        json={
            "subject": "reward_amount",
            "reward_id": reward_id,
            "body": "مبلغ کمپین لحاظ نشده است.",
        },
    )
    assert appeal.status_code == 201, appeal.text
    as_user("usr_admin")
    held = (await client.get(f"/v1/rewards/{reward_id}")).json()
    assert held["hold"]["kind"] == "open_appeal"
    queue = (await client.get("/v1/appeals", params={"status": "open"})).json()["items"]
    assert [a["id"] for a in queue] == [appeal.json()["id"]]
    decided = await client.post(
        f"/v1/appeals/{appeal.json()['id']}/decide",
        json={"decision": "dismissed", "reason": "قاعده درست اعمال شده"},
    )
    assert decided.json()["status"] == "dismissed"
    assert (await client.get(f"/v1/rewards/{reward_id}")).json()["hold"] is None
    again = await client.post(
        f"/v1/appeals/{appeal.json()['id']}/decide", json={"decision": "upheld", "reason": "دوباره"}
    )
    assert again.status_code == 409
    voided = await client.post(f"/v1/rewards/{reward_id}/void", json={"reason": "استخدام لغو شد"})
    assert voided.json()["status"] == "void"
    assert job["id"]


async def test_relationship_review_and_undo_of_a_hire(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    job, _ = await _referral(app, client, as_user)
    as_user("usr_member")
    referral_id = (
        await client.post(
            "/v1/me/referrals",
            json={
                "job_id": job["id"],
                "candidate": {"name": "سینا محمدی", "mobile": "09123456789"},
                "relationship": "family",
            },
        )
    ).json()["id"]
    from .helpers import invite_token

    token = await invite_token(app, referral_id)
    as_user("usr_sina", org=None)
    await client.post(
        f"/v1/public/invitations/{token}/confirm",
        json={"name": "سینا محمدی", "consent": True, "relationship_incorrect": True},
    )
    as_user("usr_admin")
    queue = {q["kind"] for q in (await client.get("/v1/review-queue")).json()}
    assert {"relationship_flagged", "conflict"} <= queue
    reviewed = await client.post(
        f"/v1/referrals/{referral_id}/relationship-review",
        json={"decision": "dismissed", "reason": "با معرف تماس گرفتیم"},
    )
    assert reviewed.json()["relationship"]["candidate_flagged"] is False
    await client.post(
        f"/v1/referrals/{referral_id}/conflict-review",
        json={"decision": "dismissed", "reason": "خانواده‌ی دور"},
    )
    for target in ("in_review", "interviewing"):
        assert (
            await client.post(f"/v1/referrals/{referral_id}/status", json={"status": target})
        ).status_code == 200
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": TODAY.isoformat()},
    )
    assert hired.json()["reward"] is not None
    undone = await client.post(f"/v1/referrals/{referral_id}/status/undo")
    assert undone.json()["status"] == "interviewing"
    assert undone.json()["reward"] is None
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.scalars(select(Reward))).all() == []


async def test_infected_resume_and_consent_revocation(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    job, code = await _referral(app, client, as_user)
    # the candidate attaches a résumé, stored at Core
    as_user("usr_sina", org=None)
    slot = (
        await client.post(
            f"/v1/public/apply/{code}/resume",
            json={"filename": "cv.pdf", "content_type": "application/pdf", "size": len(PDF)},
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:
        stored = await storage.put(
            slot["upload_url"], content=PDF, headers={"Content-Type": "application/pdf"}
        )
        assert stored.status_code in (200, 201, 204), stored.text
    resume = slot["file_id"]
    referral_id = (await apply_via_link(client, as_user, code, resume_file_id=resume))[
        "referral_id"
    ]
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.resume_file_id == resume
        assert referral.consent is not None
        grant = referral.consent["grant_id"]
    # Core's malware scanner does not run here (CORE_CLAMAV_HOST is unset): its verdict comes
    # over the bus as it does in production, from the test
    await publish(app, people, "core.file.scanned", {"file_id": resume, "verdict": "infected"})
    with pytest.raises(Problem) as gone:  # Moaref deleted the file at Core
        await app.state.platform.file_url(resume)
    assert gone.value.status == 404
    # the grant ends at Core (here Moaref's own client revokes it, as support does on a
    # complaint); Core announces core.consent.revoked and Moaref forgets the shared details
    service = people.core.service_token("moaref-api", "platform")
    async with httpx.AsyncClient(base_url=people.core.platform_url, timeout=10) as core_api:
        revoked = await core_api.delete(
            f"/grants/{grant}", headers={"Authorization": f"Bearer {service}"}
        )
    assert revoked.status_code == 204, revoked.text
    await from_bus(
        app, people, "core.consent.revoked", lambda e: e["data"].get("grant_id") == grant
    )
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.resume_file_id is None
        assert "resume_removed" in referral.flags
        assert referral.status == "withdrawn"
    assert job["id"]


async def test_failed_deliveries_can_be_retried_by_hand(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    job, code = await _referral(app, client, as_user)
    endpoint, received = ats_endpoint(people, status="500,200")  # down at first, then back
    as_user("usr_admin")
    connection = (
        await client.post(
            "/v1/ats-connections",
            json={"name": "خراب", "kind": "webhook", "endpoint": endpoint, "make_default": True},
        )
    ).json()
    await apply_via_link(client, as_user, code)
    await drain(app)
    assert len(people.core.received(received)) == 1
    async with system_session(app.state.sessionmaker) as session:
        delivery = await session.scalar(select(Delivery))
        assert delivery is not None
        await session.execute(update(Delivery).values(status="failed"))
    as_user("usr_admin")
    retried = await client.post(
        f"/v1/ats-connections/{connection['id']}/deliveries/{delivery.id}/retry"
    )
    assert retried.json()["status"] == "pending"
    failed_list = (
        await client.get(
            f"/v1/ats-connections/{connection['id']}/deliveries", params={"status": "pending"}
        )
    ).json()
    assert len(failed_list["items"]) == 1
    await drain(app)
    assert len(people.core.received(received)) == 2
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.scalars(select(Delivery.status))).all() == ["delivered"]
    async with system_session(app.state.sessionmaker) as session:
        from moaref_api.services import sync

        await session.execute(update(Delivery).values(created_at=now() - timedelta(hours=1)))
        assert await sync.refresh_health(session) == 1
    assert job["id"]


async def test_invitation_resume_and_file_ids_from_elsewhere(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    """A job that needs a résumé can be confirmed from an invitation; files that weren't uploaded
    through this organisation's form can neither be attached nor parsed."""
    job, code = await _referral(app, client, as_user)
    as_user("usr_admin")
    current = await client.get(f"/v1/jobs/{job['id']}")
    await client.patch(
        f"/v1/jobs/{job['id']}",
        json={"resume_required": True},
        headers={"If-Match": current.headers["ETag"]},
    )
    as_user("usr_member")
    referral_id = (
        await client.post(
            "/v1/me/referrals",
            json={
                "job_id": job["id"],
                "candidate": {"name": "سینا محمدی", "mobile": "09123456789"},
                "relationship": "former_colleague",
            },
        )
    ).json()["id"]
    from .helpers import invite_token

    token = await invite_token(app, referral_id)
    as_user("usr_sina", org=None)
    without = await client.post(
        f"/v1/public/invitations/{token}/confirm", json={"name": "سینا محمدی", "consent": True}
    )
    assert without.status_code == 422
    assert without.json()["code"] == "file_required"
    foreign = await client.post(
        f"/v1/public/invitations/{token}/confirm",
        json={"name": "سینا محمدی", "consent": True, "resume_file_id": "fil_someone_else"},
    )
    assert foreign.status_code == 422
    assert foreign.json()["code"] == "invalid_file"
    peek = await client.post(
        f"/v1/public/invitations/{token}/resume", json={"file_id": "fil_someone_else"}
    )
    assert peek.status_code == 404
    incomplete = await client.post(f"/v1/public/invitations/{token}/resume", json={})
    assert incomplete.status_code == 422
    slot = (
        await client.post(
            f"/v1/public/invitations/{token}/resume",
            json={"filename": "cv.pdf", "content_type": "application/pdf", "size": len(PDF)},
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:  # straight to Core's storage
        stored = await storage.put(
            slot["upload_url"], content=PDF, headers={"Content-Type": "application/pdf"}
        )
        assert stored.status_code in (200, 201, 204), stored.text
    prefill = await client.post(
        f"/v1/public/invitations/{token}/resume", json={"file_id": slot["file_id"]}
    )
    assert prefill.status_code == 200
    confirmed = await client.post(
        f"/v1/public/invitations/{token}/confirm",
        json={"name": "سینا محمدی", "consent": True, "resume_file_id": slot["file_id"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "submitted"
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.resume_file_id == slot["file_id"]
    assert (
        await client.post(f"/v1/public/apply/{code}/resume", json={"file_id": "fil_x"})
    ).status_code == 404
