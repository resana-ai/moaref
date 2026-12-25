"""The MVP acceptance flows end to end against PostgreSQL 18 with RLS (product doc §11)."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from moaref_api import worker
from moaref_api.db import system_session
from moaref_api.models.platform import OutboxEvent
from moaref_api.models.referral import Referral, Suppression
from moaref_api.models.reward import PointsEntry, Reward
from moaref_api.services.common import today_tehran
from moaref_common.cloudevents import loads

from .helpers import (
    REWARD,
    apply_via_link,
    drain,
    invite_token,
    join_member,
    make_job,
    make_program,
    status_token,
)

TODAY = today_tehran()
pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox: what reached people through Core


async def _events(app: FastAPI, event_type: str) -> list[dict[str, Any]]:
    async with system_session(app.state.sessionmaker) as session:
        rows = (await session.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at))).all()
    events = [loads(r.payload) for r in rows]
    return [e for e in events if e["type"] == event_type]


async def test_link_referral_to_paid_reward(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)

    # the referrer's personal link; asking again returns the same link
    as_user("usr_member")
    first = await client.post("/v1/me/share-links", json={"job_id": job["id"]})
    assert first.status_code == 201, first.text
    again = await client.post("/v1/me/share-links", json={"job_id": job["id"]})
    assert again.status_code == 200
    link = first.json()
    assert again.json()["id"] == link["id"]
    assert link["url"].endswith(f"/r/{link['code']}")
    assert "برنامه‌نویس اندروید" in link["share_text_fa"]
    jobs = (await client.get("/v1/me/jobs")).json()["items"]
    assert jobs[0]["reward"] == {"amount": REWARD, "currency": "IRR"}
    assert jobs[0]["my_link"]["id"] == link["id"]

    # the friend opens the page, signs in with Resana and applies with consent
    landing = await client.get(f"/v1/public/apply/{link['code']}")
    assert landing.json()["state"] == "open"
    assert landing.json()["referrer_name"] is None  # the referrer did not allow their name
    applied = await apply_via_link(client, as_user, link["code"], channel="bale")
    assert applied["status"] == "submitted"
    referral_id = applied["referral_id"]

    # HR sees the confirmed referral with the candidate's name and contact
    as_user("usr_admin")
    listed = (await client.get("/v1/referrals")).json()["items"]
    assert [r["id"] for r in listed] == [referral_id]
    assert listed[0]["candidate"]["name"] == "سینا محمدی"
    detail = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert detail["candidate"]["mobile"] == "+989123456789"
    assert detail["ats"]["state"] == "board"

    # the referrer sees a coarse status and declares the relationship
    as_user("usr_member")
    mine = (await client.get(f"/v1/me/referrals/{referral_id}")).json()
    assert mine["coarse_status"] == "received"
    assert mine["needs_relationship"] is True
    declared = await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "former_colleague"}
    )
    assert declared.status_code == 200, declared.text

    # HR moves it along by hand (no ATS): review → interview → hired
    as_user("usr_admin")
    for target in ("in_review", "interviewing"):
        moved = await client.post(f"/v1/referrals/{referral_id}/status", json={"status": target})
        assert moved.status_code == 200, moved.text
    missing_date = await client.post(
        f"/v1/referrals/{referral_id}/status", json={"status": "hired"}
    )
    assert missing_date.status_code == 422
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": TODAY.isoformat()},
    )
    assert hired.status_code == 200, hired.text
    reward = hired.json()["reward"]
    assert reward["status"] == "pending_probation"
    assert reward["amount"] == {"amount": REWARD, "currency": "IRR"}

    # the due date arrives (HR enters the contract's probation end), employment is confirmed
    current = await client.get(f"/v1/rewards/{reward['id']}")
    amended = await client.patch(
        f"/v1/rewards/{reward['id']}",
        json={
            "eligible_at": (TODAY - timedelta(days=1)).isoformat(),
            "reason": "از قرارداد",
        },
        headers={"If-Match": current.headers["ETag"]},
    )
    assert amended.status_code == 200, amended.text
    stale = await client.patch(
        f"/v1/rewards/{reward['id']}",
        json={"reason": "نسخه‌ی کهنه"},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert stale.status_code == 412
    confirmed = await client.post(f"/v1/rewards/{reward['id']}/confirm-employment", json={})
    assert confirmed.json()["status"] == "eligible"

    # segregation of duties: only an approver, never whoever confirmed employment, never an agent
    forbidden = await client.post(f"/v1/rewards/{reward['id']}/approve", json={})
    assert forbidden.status_code == 403
    as_user("usr_approver", agent="agent:niroo")
    by_agent = await client.post(f"/v1/rewards/{reward['id']}/approve", json={})
    assert by_agent.json()["code"] == "requires_human"
    as_user("usr_approver")
    approved = await client.post(
        f"/v1/rewards/{reward['id']}/approve", json={"note": "اشتغال هر دو نفر تأیید شد."}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_by"] == people.uid("usr_approver")

    # payroll: draft, export (same checksum twice), mark paid
    as_user("usr_admin")
    batch = await client.post("/v1/payroll-batches", json={})
    assert batch.status_code == 201, batch.text
    batch_id = batch.json()["id"]
    assert batch.json()["reward_ids"] == [reward["id"]]
    exported = await client.post(f"/v1/payroll-batches/{batch_id}/export")
    assert exported.status_code == 200, exported.text
    again_exported = await client.post(f"/v1/payroll-batches/{batch_id}/export")
    assert again_exported.json()["checksum"] == exported.json()["checksum"]
    file_url = (await client.get(f"/v1/payroll-batches/{batch_id}/file")).json()
    assert file_url["expires_in"] == 900
    paid = await client.post(f"/v1/payroll-batches/{batch_id}/mark-paid", json={})
    assert paid.json()["status"] == "paid"
    final = (await client.get(f"/v1/rewards/{reward['id']}")).json()
    assert final["status"] == "paid"
    assert [h["to"] for h in final["history"]] == [
        "pending_probation", "pending_probation", "eligible", "approved", "exported", "paid",
    ]  # fmt: skip

    # points for quality milestones only: confirmed 1 + interview 3 + hired 10 + passed 5
    async with system_session(app.state.sessionmaker) as session:
        points = (await session.scalars(select(PointsEntry.points))).all()
    assert sorted(points) == [1, 3, 5, 10]

    # public events carry ids only
    paid_events = await _events(app, "moaref.reward.paid")
    assert paid_events[0]["data"]["payroll_batch_id"] == batch_id
    submitted = (await _events(app, "moaref.referral.submitted"))[0]["data"]
    assert submitted["candidate_resana_user_id"] == people.uid("usr_sina")
    assert not {"name", "mobile", "email", "resume"} & set(submitted)

    # the referrer heard about it — without the candidate's details
    await drain(app)
    assert inbox.notified("usr_member", "moaref.reward_paid")
    as_user("usr_member")
    rewards = (await client.get("/v1/me/rewards")).json()
    assert rewards["points_total"] == 19
    assert rewards["rewards"][0]["status"] == "paid"


async def test_direct_referral_invitation_confirm_and_withdraw(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    no_relationship = await client.post(
        "/v1/me/referrals",
        json={"job_id": job["id"], "candidate": {"name": "سینا محمدی", "mobile": "۰۹۱۲ ۳۴۵ ۶۷۸۹"}},
    )
    assert no_relationship.json()["code"] == "relationship_required"
    created = await client.post(
        "/v1/me/referrals",
        json={
            "job_id": job["id"],
            "candidate": {"name": "سینا محمدی", "mobile": "۰۹۱۲ ۳۴۵ ۶۷۸۹"},
            "relationship": "former_colleague",
            "endorsement": "دو سال در تیم اندروید با هم کار کردیم.",
        },
    )
    assert created.status_code == 202, created.text
    body = created.json()
    assert body["candidate"] == {"display_name": "سینا م.", "mobile_masked": "0912***6789"}
    assert body["daily_direct_remaining"] == 9  # invalid input is refused before counting
    referral_id = body["id"]

    # nothing reaches HR before the candidate confirms
    as_user("usr_admin")
    assert (await client.get("/v1/referrals")).json()["items"] == []
    assert (await client.get(f"/v1/referrals/{referral_id}")).status_code == 404

    # one SMS with a single-use link
    await drain(app)
    token = await invite_token(app, referral_id)
    assert inbox.wait_text("09123456789", r"/i/([A-Za-z0-9_.\-]+)") == token
    assert len([text for text in inbox.texts("09123456789") if "/i/" in text]) == 1

    as_user("usr_sina", org=None)
    invitation = (await client.get(f"/v1/public/invitations/{token}")).json()
    assert invitation["state"] == "pending"
    assert invitation["referrer_name"] == "رضا کریمی"
    as_user("usr_neda", org=None)  # someone else cannot confirm it
    wrong = await client.post(
        f"/v1/public/invitations/{token}/confirm", json={"name": "ندا", "consent": True}
    )
    assert wrong.status_code == 403
    as_user("usr_sina", org=None)
    confirmed = await client.post(
        f"/v1/public/invitations/{token}/confirm", json={"name": "سینا محمدی", "consent": True}
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "submitted"
    await drain(app)
    status_link = await status_token(app, referral_id)
    # the candidate gets the link to their status page; the referrer hears it was confirmed
    assert inbox.wait_text("09123456789", r"/s/([A-Za-z0-9_.\-]+)") == status_link
    assert inbox.notified("usr_member", "moaref.referral_confirmed_referrer")

    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.consent is not None
        grant_id = referral.consent["grant_id"]
    assert people.core.grant(grant_id)["valid"] is True

    # the candidate's status page, and withdrawal with an SMS code
    page = (await client.get(f"/v1/public/referrals/{status_link}")).json()
    assert page["shared"]["mobile"] == "0912***6789"
    otp = (await client.post(f"/v1/public/referrals/{status_link}/otp")).json()
    code = inbox.code("09123456789")  # Core texts the code to the candidate
    bad = await client.post(
        f"/v1/public/referrals/{status_link}/withdraw",
        json={"otp_id": otp["otp_id"], "code": "000000" if code != "000000" else "111111"},
    )
    assert bad.status_code == 403
    withdrawn = await client.post(
        f"/v1/public/referrals/{status_link}/withdraw",
        json={"otp_id": otp["otp_id"], "code": code},
    )
    assert withdrawn.json()["status"] == "withdrawn", withdrawn.text
    # the consent grant at Core ends with the withdrawal
    assert people.core.grant(grant_id)["valid"] is False


async def test_decline_erases_and_suppresses(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    body = {
        "job_id": job["id"],
        "candidate": {"name": "سینا محمدی", "mobile": "09123456789"},
        "relationship": "friend",
    }
    referral_id = (await client.post("/v1/me/referrals", json=body)).json()["id"]
    token = await invite_token(app, referral_id)
    as_user("usr_sina", org=None)
    assert (await client.post(f"/v1/public/invitations/{token}/decline")).status_code == 200
    assert (await client.get(f"/v1/public/invitations/{token}")).status_code == 410
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.status == "declined"
        assert referral.candidate_enc is None
        assert referral.anonymized
        assert (await session.scalars(select(Suppression))).first() is not None
    as_user("usr_member")
    again = await client.post("/v1/me/referrals", json=body)
    assert again.json()["code"] == "candidate_not_referable"
    await drain(app)
    assert inbox.notified("usr_member", "moaref.referral_not_done")
    mine = (await client.get(f"/v1/me/referrals/{referral_id}")).json()
    assert mine["coarse_status"] == "closed"
    assert mine["candidate_display_name"] is None


async def test_first_referrer_wins_and_duplicates_are_told(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    await join_member(
        app,
        client,
        as_user,
        user="usr_member2",
        name="علی رضایی",
        mobile="09120000006",
        code="1002",
    )
    codes = []
    for user in ("usr_member", "usr_member2"):
        as_user(user)
        codes.append(
            (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
        )
    first = await apply_via_link(client, as_user, codes[0])
    second = await apply_via_link(client, as_user, codes[1])
    assert first["status"] == "submitted"
    assert second["status"] == "duplicate"
    async with system_session(app.state.sessionmaker) as session:
        credits = dict((await session.execute(select(Referral.id, Referral.credit))).all())
    assert credits == {first["referral_id"]: "primary", second["referral_id"]: "secondary"}
    await drain(app)
    assert len(inbox.notified("usr_member2", "moaref.already_referred")) == 1
    assert not inbox.notified("usr_member", "moaref.already_referred")
    # a direct referral of someone already referred is refused before any SMS
    as_user("usr_member2")
    refused = await client.post(
        "/v1/me/referrals",
        json={
            "job_id": job["id"],
            "candidate": {"name": "سینا", "mobile": "09123456789"},
            "relationship": "friend",
        },
    )
    assert refused.json()["code"] == "already_referred"
    # the later referrer may appeal the credit decision once
    appeal = await client.post(
        "/v1/me/appeals",
        json={
            "subject": "credit",
            "referral_id": second["referral_id"],
            "body": "من زودتر به او گفته بودم.",
        },
    )
    assert appeal.status_code == 201, appeal.text
    twice = await client.post(
        "/v1/me/appeals",
        json={
            "subject": "credit",
            "referral_id": second["referral_id"],
            "body": "دوباره اعتراض دارم.",
        },
    )
    assert twice.json()["code"] == "appeal_not_allowed"


async def test_a_typed_email_never_decides_who_referred_first(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    email = "sina.m@example.com"
    first = await apply_via_link(client, as_user, code, email=email)
    second = await apply_via_link(
        client, as_user, code, candidate="usr_neda", name="ندا حسینی", email=email
    )
    assert first["status"] == second["status"] == "submitted"
    async with system_session(app.state.sessionmaker) as session:
        rows = {r.id: r for r in (await session.scalars(select(Referral))).all()}
    one, two = rows[first["referral_id"]], rows[second["referral_id"]]
    assert (one.status, one.credit, one.duplicate_state) == ("submitted", "primary", "none")
    assert (two.status, two.credit, two.duplicate_state) == ("submitted", "primary", "suggested")


async def test_daily_direct_limit_counts_every_attempt(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_admin")
    current = await client.get("/v1/settings")
    patched = await client.patch(
        "/v1/settings",
        json={"daily_direct_limit": 2},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert patched.status_code == 200, patched.text
    as_user("usr_member")
    statuses = []
    for mobile in ("09121111111", "09122222222", "09123333333"):
        response = await client.post(
            "/v1/me/referrals",
            json={
                "job_id": job["id"],
                "candidate": {"name": "دوست من", "mobile": mobile},
                "relationship": "friend",
            },
        )
        statuses.append(response.status_code)
    assert statuses == [202, 202, 429]
    assert "Retry-After" in response.headers


async def test_terms_must_be_accepted_before_referring(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user, accept=False)
    as_user("usr_member")
    refused = await client.post("/v1/me/share-links", json={"job_id": job["id"]})
    assert refused.status_code == 403
    assert refused.json()["code"] == "terms_not_accepted"
    assert refused.json()["terms_url"] == f"/terms/{program['id']}/1"


async def test_conflict_flags_block_progress_until_reviewed(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    program = await make_program(client, as_user)
    # the referrer is the job's hiring manager
    job = await make_job(
        client, as_user, program["id"], hiring_manager_user_id=people.uid("usr_member")
    )
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    detail = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert detail["flags"] == ["hiring_manager"]
    queue = (await client.get("/v1/review-queue")).json()
    assert {(q["kind"], q["referral_id"]) for q in queue} >= {("conflict", referral_id)}
    await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    blocked = await client.post(
        f"/v1/referrals/{referral_id}/status", json={"status": "interviewing"}
    )
    assert blocked.json()["code"] == "panel_exclusion_required"
    reviewed = await client.post(
        f"/v1/referrals/{referral_id}/conflict-review",
        json={"decision": "confirmed", "reason": "بررسی شد"},
    )
    assert reviewed.status_code == 200
    excluded = await client.post(
        f"/v1/referrals/{referral_id}/panel-exclusion", json={"method": "hr_confirmed"}
    )
    assert excluded.json()["conflict"]["blocks_progress"] is False
    moved = await client.post(
        f"/v1/referrals/{referral_id}/status", json={"status": "interviewing"}
    )
    assert moved.status_code == 200, moved.text


async def test_undo_within_ten_minutes_before_the_referrer_hears(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    changed = await client.post(
        f"/v1/referrals/{referral_id}/status", json={"status": "not_selected", "reason": "اشتباه"}
    )
    assert changed.json()["can_undo"] is True
    undone = await client.post(f"/v1/referrals/{referral_id}/status/undo")
    assert undone.json()["status"] == "submitted"
    assert undone.json()["can_undo"] is False
    await drain(app)
    await worker.notify_once(app.state.sessionmaker, app.state.platform)
    await drain(app)
    assert not inbox.notified("usr_member", "moaref.referral_status")


async def test_rls_keeps_organisations_apart(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    await make_job(client, as_user, program["id"])
    as_user("usr_other", org="org_other")
    other = client.headers.copy()
    other["X-Resana-Org"] = "org_other"
    assert (await client.get("/v1/jobs", headers=other)).json()["items"] == []
    assert (await client.get(f"/v1/programs/{program['id']}", headers=other)).status_code == 404


async def test_reward_holds_follow_appeals_and_flags(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    for target in ("in_review", "hired"):
        body: dict[str, Any] = {"status": target}
        if target == "hired":
            body["hire_date"] = TODAY.isoformat()
        assert (
            await client.post(f"/v1/referrals/{referral_id}/status", json=body)
        ).status_code == 200
    reward = (await client.get("/v1/rewards")).json()["items"][0]
    # no relationship declared yet → held
    assert reward["hold"]["kind"] == "relationship_missing"
    as_user("usr_member")
    await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "friend"}
    )
    as_user("usr_admin")
    assert (await client.get(f"/v1/rewards/{reward['id']}")).json()["hold"] is None
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(
            update(Reward)
            .where(Reward.id == reward["id"])
            .values(eligible_at=TODAY - timedelta(days=1))
        )
    await client.post(f"/v1/rewards/{reward['id']}/confirm-employment", json={})
    held = await client.post(f"/v1/rewards/{reward['id']}/hold", json={"reason": "بررسی بیشتر"})
    assert held.json()["hold"]["kind"] == "manual"
    as_user("usr_approver")
    refused = await client.post(f"/v1/rewards/{reward['id']}/approve", json={})
    assert refused.json()["code"] == "reward_not_eligible"
    as_user("usr_admin")
    await client.post(f"/v1/rewards/{reward['id']}/release")
    as_user("usr_approver")
    rejected = await client.post(
        f"/v1/rewards/{reward['id']}/reject", json={"reason": "شرایط برقرار نیست"}
    )
    assert rejected.json()["status"] == "rejected"
    as_user("usr_member")
    appeal = await client.post(
        "/v1/me/appeals",
        json={
            "subject": "reward_rejection",
            "reward_id": reward["id"],
            "body": "شرایط برقرار بود.",
        },
    )
    assert appeal.status_code == 201
    as_user("usr_admin")
    decided = await client.post(
        f"/v1/appeals/{appeal.json()['id']}/decide",
        json={"decision": "upheld", "reason": "حق با معرف است"},
    )
    assert decided.json()["status"] == "upheld"
    assert (await client.get(f"/v1/rewards/{reward['id']}")).json()["status"] == "eligible"
