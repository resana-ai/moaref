"""ATS sync, privacy guarantees, imports and exports, idempotency and search (MCP: test_mcp.py)."""

import asyncio
import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from moaref_api.db import system_session
from moaref_api.domain import links
from moaref_api.domain import payroll as payroll_files
from moaref_api.events.consumer import handle
from moaref_api.events.handlers import HANDLERS
from moaref_api.models.ops import Delivery, ExportJob
from moaref_api.models.platform import ErasedUser
from moaref_api.models.referral import CandidateInvite, Referral
from moaref_api.services import sync, tokens
from moaref_api.services.common import now
from moaref_api.settings import get_settings
from moaref_api.worker import deliveries_once
from moaref_common.cloudevents import dumps, make_event

from .helpers import (
    apply_via_link,
    ats_endpoint,
    drain,
    from_bus,
    invite_token,
    join_member,
    make_job,
    make_program,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox: what reached people through Core


async def _setup(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> tuple[dict[str, Any], dict[str, Any]]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    return program, job


async def _link_code(
    client: AsyncClient, as_user: AsUser, job_id: str, user: str = "usr_member"
) -> str:
    as_user(user)
    response = await client.post("/v1/me/share-links", json={"job_id": job_id})
    return str(response.json()["code"])


async def test_webhook_destination_is_signed_retried_and_reports_back(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    _, job = await _setup(app, client, as_user)
    endpoint, path = ats_endpoint(people, status="503,200")  # down once, then up
    as_user("usr_admin")
    created = await client.post(
        "/v1/ats-connections",
        json={"name": "ATS ما", "kind": "webhook", "endpoint": endpoint, "make_default": True},
    )
    assert created.status_code == 201, created.text
    connection = created.json()
    secret = connection["secret"]
    assert secret
    assert connection["has_secret"]
    assert (await client.get(f"/v1/ats-connections/{connection['id']}")).json()["secret"] is None

    code = await _link_code(client, as_user, job["id"])
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    await drain(app)  # first attempt: 503
    async with system_session(app.state.sessionmaker) as session:
        delivery = await session.scalar(select(Delivery).where(Delivery.referral_id == referral_id))
        assert delivery is not None
        assert delivery.status == "pending"
        assert delivery.attempts == 1
        await session.execute(update(Delivery).values(next_attempt_at=now()))
    assert await deliveries_once(app.state.sessionmaker, app.state.platform) == 1
    received = people.core.received(path)
    assert len(received) == 2
    request = received[-1]
    content = request["body"].encode()
    assert links.verify(secret, request["headers"]["resana-signature"], content)
    assert request["headers"]["idempotency-key"] == delivery.id
    body = json.loads(content)
    assert body["candidate"]["name"] == "سینا محمدی"
    as_user("usr_admin")
    detail = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert detail["ats"]["state"] == "delivered"
    log = (await client.get(f"/v1/ats-connections/{connection['id']}/deliveries")).json()["items"]
    assert "candidate" not in json.dumps(log, ensure_ascii=False)

    # the ATS reports a stage back, signed; manual changes are refused while it is connected
    manual = await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    assert manual.status_code == 409
    # the ATS answered with its own record id (receiver.py: "<path>#<n>")
    async with system_session(app.state.sessionmaker) as session:
        stored = await session.get(Referral, referral_id)
        assert stored is not None
        assert stored.ats is not None
        assert stored.ats["external_ref"] == f"{path}#2"
    update_body = json.dumps({"external_ref": f"{path}#2", "stage": "Interview"}).encode()
    inbound = await client.post(
        f"/v1/sync/{connection['id']}/status",
        content=update_body,
        headers={
            "Resana-Signature": links.sign(secret, update_body),
            "Content-Type": "application/json",
        },
    )
    assert inbound.status_code == 200, inbound.text
    assert inbound.json()["results"][0]["applied"]
    assert (await client.get(f"/v1/referrals/{referral_id}")).json()["status"] == "interviewing"
    forged = await client.post(
        f"/v1/sync/{connection['id']}/status",
        content=update_body,
        headers={"Resana-Signature": links.sign("wrong", update_body)},
    )
    assert forged.status_code == 401
    assert forged.json()["code"] == "ats_signature_invalid"
    unknown = json.dumps({"referral_id": referral_id, "stage": "Assessment Center 2"}).encode()
    result = await client.post(
        f"/v1/sync/{connection['id']}/status",
        content=unknown,
        headers={"Resana-Signature": links.sign(secret, unknown)},
    )
    assert result.json()["results"][0]["applied"] is False  # interviewing → in_review is impossible

    # the candidate withdraws: the ATS is told
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        await sync.withdraw(session, referral)
    await drain(app)
    told = json.loads(people.core.received(path)[-1]["body"])
    assert told["type"] == "moaref.referral.withdrawn"


async def test_failing_destination_alerts_hr_after_24_hours(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    _, job = await _setup(app, client, as_user)
    endpoint, _ = ats_endpoint(people, status="500")
    as_user("usr_admin")
    await client.post(
        "/v1/ats-connections",
        json={"name": "خراب", "kind": "webhook", "endpoint": endpoint, "make_default": True},
    )
    code = await _link_code(client, as_user, job["id"])
    await apply_via_link(client, as_user, code)
    await drain(app)
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(
            update(Delivery).values(created_at=now() - timedelta(hours=25), next_attempt_at=now())
        )
    await deliveries_once(app.state.sessionmaker, app.state.platform)
    await drain(app)
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.scalars(select(Delivery.status))).all() == ["failed"]
    assert inbox.notified("usr_admin", "moaref.delivery_failed")


async def test_csv_destination_and_status_import(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    platform = app.state.platform
    _, job = await _setup(app, client, as_user)
    as_user("usr_admin")
    connection = (
        await client.post(
            "/v1/ats-connections", json={"name": "فایل", "kind": "csv", "make_default": True}
        )
    ).json()
    code = await _link_code(client, as_user, job["id"])
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    async with system_session(app.state.sessionmaker) as session:
        made = await sync.csv_files_due(session, platform)
    assert made == 1
    as_user("usr_admin")
    files = (await client.get(f"/v1/ats-connections/{connection['id']}/files")).json()
    assert files[0]["rows"] == 1
    async with httpx.AsyncClient(timeout=10) as storage:  # Core's 15-minute link
        content = (await storage.get(files[0]["url"])).raise_for_status().content
    assert content.startswith(b"\xef\xbb\xbf")  # for Excel; Core keeps the bytes as uploaded
    assert "سینا محمدی".encode() in content
    # statuses come back from a CSV: dry run first, nothing changes
    raw = f"referral_id,stage,date\n{referral_id},screening,\nref_unknown,interview,\n".encode()
    file_id = await platform.upload_bytes(
        content=raw,
        filename="s.csv",
        content_type="text/csv",
        purpose="import",
        org_id=people.org("org_test"),
    )
    dry = await client.post(
        f"/v1/ats-connections/{connection['id']}/status-import",
        json={"file_id": file_id, "dry_run": True},
    )
    assert dry.status_code == 202
    await drain(app)
    result = (
        await client.get(f"/v1/ats-connections/{connection['id']}/status-import/{dry.json()['id']}")
    ).json()
    assert result["rows_ok"] == 1
    assert result["rows_failed"] == 1
    assert (await client.get(f"/v1/referrals/{referral_id}")).json()["status"] == "submitted"
    real = await client.post(
        f"/v1/ats-connections/{connection['id']}/status-import",
        json={"file_id": file_id, "dry_run": False},
    )
    await drain(app)
    assert (await client.get(f"/v1/referrals/{referral_id}")).json()["status"] == "in_review"
    assert real.status_code == 202


async def test_nothing_about_an_unconfirmed_candidate_leaves_moaref(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    """Acceptance: before the candidate confirms, no endpoint, export or message reveals them."""
    _, job = await _setup(app, client, as_user)
    as_user("usr_member")
    created = await client.post(
        "/v1/me/referrals",
        json={
            "job_id": job["id"],
            "candidate": {"name": "سینا محمدی", "mobile": "09123456789"},
            "relationship": "friend",
        },
    )
    referral_id = created.json()["id"]
    await drain(app)
    for user in ("usr_admin", "usr_recruiter", "usr_approver", "usr_manager"):
        as_user(user)
        for path in (
            "/v1/referrals",
            f"/v1/referrals/{referral_id}",
            "/v1/review-queue",
            "/v1/reports/overview",
            "/v1/rewards",
        ):
            response = await client.get(path)
            assert "سینا" not in response.text, (user, path)
            assert "9123456789" not in response.text, (user, path)
    as_user("usr_admin")
    export = await client.post(
        "/v1/exports",
        json={"kind": "referrals", "include_contact": True, "reason": "بررسی داخلی تیم"},
    )
    await drain(app)
    async with system_session(app.state.sessionmaker) as session:
        file_id = await session.scalar(
            select(ExportJob.file_id).where(ExportJob.kind == "referrals")
        )
    assert file_id
    async with httpx.AsyncClient(timeout=10) as storage:
        link = await app.state.platform.file_url(file_id, ttl_seconds=60)
        exported = (await storage.get(link)).raise_for_status().content
    assert "سینا".encode() not in exported
    assert export.status_code == 202
    # only the candidate's own SMS mentions them: nothing Core sent anyone else, and no bell
    candidate_box = f"{people.core.e164_digits('09123456789')}@{people.core.sms_domain}"
    sent_out = people.core.everything(after=inbox.since)
    assert any(candidate_box in to for to, _ in sent_out)  # the invitation did go out
    for to, text in sent_out:
        if candidate_box not in to:
            assert "سینا" not in text, to
            assert "9123456789" not in text, to
    for user in ("usr_admin", "usr_recruiter", "usr_approver", "usr_manager", "usr_member"):
        bell = people.core.notifications(people.person(user), people.org("org_test"))
        assert "سینا" not in json.dumps(bell, ensure_ascii=False), user


async def test_unconfirmed_invitations_expire_after_14_days(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    _, job = await _setup(app, client, as_user)
    as_user("usr_member")
    referral_id = (
        await client.post(
            "/v1/me/referrals",
            json={
                "job_id": job["id"],
                "candidate": {"name": "سینا", "mobile": "09123456789"},
                "relationship": "friend",
            },
        )
    ).json()["id"]
    from moaref_api.services import housekeeping

    async with system_session(app.state.sessionmaker) as session:
        await session.execute(
            update(CandidateInvite).values(
                sent_at=now() - timedelta(hours=73), expires_at=now() + timedelta(days=1)
            )
        )
        assert await housekeeping.remind_candidates(session) == 1
        assert await housekeeping.remind_candidates(session) == 0  # only one reminder
        assert await housekeeping.expire_candidate_invites(session) == 0
        await session.execute(
            update(CandidateInvite).values(expires_at=now() - timedelta(seconds=1))
        )
        assert await housekeeping.expire_candidate_invites(session) == 1
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.status == "expired"
        assert referral.candidate_enc is None


async def test_account_deletion_at_core_erases_the_candidate_here(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    """Someone referred with their Resana account deletes it; Core's erasure job tells every
    product (core.user.deleted, then core.dsr.requested) and Moaref answers with counts only."""
    _, job = await _setup(app, client, as_user)
    code = await _link_code(client, as_user, job["id"])
    leaving = await asyncio.to_thread(people.core.sign_up, "usr_leaving", "پرستو رفیعی")
    await asyncio.to_thread(people.core.verify_phone, leaving, "+989121110000")
    referral_id = (
        await apply_via_link(client, as_user, code, candidate="usr_leaving", name="پرستو رفیعی")
    )["referral_id"]
    # the window before erasure is 0 hours in the tests (CORE_DSR_ERASE_AFTER_HOURS)
    dsr_id = await asyncio.to_thread(people.core.request_dsr, leaving, "delete")
    deleted = await from_bus(
        app, people, "core.user.deleted", lambda e: e["data"]["user_id"] == leaving.sub
    )
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.anonymized
        assert referral.mobile_key is None
        assert referral.status == "withdrawn"
        # the tombstone, written in the same transaction, with counts only
        tombstone = await session.get(ErasedUser, leaving.sub)
        assert tombstone is not None
        assert tombstone.counts == {"referrals": 1, "memberships": 0}
    # a token Core issued before the erasure (still unexpired) is refused here, as at Core
    refused = await client.get("/v1/me")
    assert (refused.status_code, refused.json()["code"]) == (401, "invalid_token")
    # the same event again is a duplicate; a second announcement erases nothing new and keeps
    # the first record
    sessionmaker, platform = app.state.sessionmaker, app.state.platform
    assert not await handle(sessionmaker, platform, HANDLERS, dumps(deleted))
    again = make_event(
        type="core.user.deleted", source="core", subject=leaving.sub, data=deleted["data"]
    )
    assert await handle(sessionmaker, platform, HANDLERS, dumps(again))
    async with system_session(app.state.sessionmaker) as session:
        tombstone = await session.get(ErasedUser, leaving.sub)
        assert tombstone is not None
        assert tombstone.counts == {"referrals": 1, "memberships": 0}
    # Core's request names Moaref among the products that answer; the answer has no person in it
    asked = await from_bus(
        app, people, "core.dsr.requested", lambda e: e["data"]["dsr_id"] == dsr_id
    )
    assert "moaref" in asked["data"]["products"]
    assert asked["data"]["kind"] == "delete"


async def test_new_terms_requiring_acceptance_pause_new_referrals(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program, job = await _setup(app, client, as_user)
    as_user("usr_member")
    assert (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).status_code == 201
    as_user("usr_admin")
    published = await client.post(
        f"/v1/programs/{program['id']}/terms",
        json={
            "body_md": "## قوانین تازه\n\nسقف پاداش تغییر کرد و باید دوباره بپذیرید.",
            "requires_reacceptance": True,
        },
    )
    assert published.json()["version"] == 2
    diff = (await client.get(f"/v1/programs/{program['id']}/terms/2/diff")).json()
    assert any(line.startswith("+") for line in diff["diff"])
    as_user("usr_member")
    blocked = await client.post("/v1/me/share-links", json={"job_id": job["id"], "show_name": True})
    assert blocked.json()["code"] == "terms_not_accepted"
    await client.post("/v1/me/terms/accept", json={"program_id": program["id"], "version": 2})
    assert (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).status_code == 200


async def test_campaign_announcement_previews_without_confirm(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program, job = await _setup(app, client, as_user)
    as_user("usr_admin")
    campaign = await client.post(
        "/v1/campaigns",
        json={
            "program_id": program["id"],
            "name": "کمپین اندروید",
            "job_ids": [job["id"]],
            "multiplier": "2",
            "starts_at": (now() - timedelta(hours=1)).isoformat(),
            "ends_at": (now() + timedelta(days=7)).isoformat(),
        },
    )
    assert campaign.status_code == 201, campaign.text
    preview = await client.post(f"/v1/campaigns/{campaign.json()['id']}/announce", json={})
    assert preview.json()["sent"] is False
    assert preview.json()["recipients"] == 1
    await drain(app)
    assert inbox.notified("usr_member", "moaref.campaign_started") == []
    as_user("usr_member")
    jobs = (await client.get("/v1/me/jobs")).json()["items"]
    assert jobs[0]["reward"]["amount"] == 300_000_000
    assert jobs[0]["campaign"]["name"] == "کمپین اندروید"


async def test_member_csv_import_dry_run_writes_nothing(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    as_user("usr_admin")
    text = "نام,موبایل,کد پرسنلی,واحد\nرضا کریمی,09120000005,1001,فروش\nبد,123,1002,فنی\n"
    raw = text.replace("ی", "ي").encode("utf-8-sig")  # Arabic letters, as Excel keyboards type
    upload = (
        await client.post(
            "/v1/uploads",
            json={"filename": "members.csv", "content_type": "text/csv", "size": len(raw)},
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:  # straight to Core's storage
        put = await storage.put(
            upload["upload_url"], content=raw, headers={"Content-Type": "text/csv"}
        )
    assert put.status_code in (200, 201, 204), put.text
    dry = await client.post(
        "/v1/members/import", json={"file_id": upload["file_id"], "dry_run": True}
    )
    await drain(app)
    status = (await client.get(f"/v1/members/import/{dry.json()['id']}")).json()
    assert (status["rows_ok"], status["rows_failed"]) == (1, 1)
    assert status["error_file_id"]
    assert (await client.get("/v1/members")).json()["items"] == []
    real = await client.post(
        "/v1/members/import", json={"file_id": upload["file_id"], "dry_run": False}
    )
    await drain(app)
    members = (await client.get("/v1/members")).json()["items"]
    assert [m["name"] for m in members] == ["رضا کریمی"]
    assert members[0]["invite"]["channel"] == "sms"
    assert real.status_code == 202
    assert inbox.wait_text("09120000005", r"(https?://\S+)")  # the invitation SMS


@pytest.mark.parametrize(
    "encoding", [payroll_files.Encoding.UTF8_BOM, payroll_files.Encoding.WINDOWS_1256]
)
async def test_payroll_files_download_byte_for_byte_with_the_checksum_hr_sees(
    app: FastAPI, people: Any, encoding: payroll_files.Encoding
) -> None:
    platform = app.state.platform
    mapping = payroll_files.Mapping(encoding=encoding)
    content = payroll_files.render(payroll_files.sample_lines(), mapping, "1405-08")
    file_id = await platform.upload_bytes(
        content=content,
        filename="moaref-payroll-1405-08-v1.csv",
        content_type="text/csv",
        purpose="payroll",
        org_id=people.org("org_test"),
    )
    async with httpx.AsyncClient(timeout=10) as storage:
        got = (await storage.get(await platform.file_url(file_id, ttl_seconds=60))).content
    assert payroll_files.checksum(got) == payroll_files.checksum(content)


@pytest.mark.parametrize(
    ("encoding", "browser_type"),
    [
        ("cp1256", "application/vnd.ms-excel"),  # Excel's "CSV" on Persian Windows
        ("utf-16", "text/plain"),  # Excel's "Unicode Text", with its byte-order mark
    ],
)
async def test_excel_files_import_through_core_in_their_own_encoding(
    app: FastAPI, client: AsyncClient, as_user: AsUser, encoding: str, browser_type: str
) -> None:
    as_user("usr_admin")
    text = "نام,موبایل,کد پرسنلی,واحد\nرضا کریمی,09120000005,1001,فروش\nبد,123,1002,فنی\n"
    raw = text.replace("ی", "ي").encode(encoding)
    upload = (
        await client.post(
            "/v1/uploads",
            json={"filename": "members.csv", "content_type": browser_type, "size": len(raw)},
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:  # the browser's PUT, straight to Core
        put = await storage.put(
            upload["upload_url"], content=raw, headers={"Content-Type": browser_type}
        )
    assert put.status_code in (200, 201, 204), put.text
    dry = await client.post(
        "/v1/members/import", json={"file_id": upload["file_id"], "dry_run": True}
    )
    await drain(app)
    status = (await client.get(f"/v1/members/import/{dry.json()['id']}")).json()
    assert (status["rows_ok"], status["rows_failed"]) == (1, 1), status
    assert {e["field"] for e in status["errors"]} >= {"mobile"}


async def test_a_workbook_saved_as_xlsx_fails_the_import_with_a_reason(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    as_user("usr_admin")
    workbook = payroll_files.render(
        payroll_files.sample_lines(),
        payroll_files.Mapping(format=payroll_files.FileFormat.XLSX),
        "1405-08",
    )
    upload = (
        await client.post(
            "/v1/uploads",
            json={
                "filename": "members.xls",
                "content_type": "application/vnd.ms-excel",
                "size": len(workbook),
            },
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:
        put = await storage.put(upload["upload_url"], content=workbook)
    assert put.status_code in (200, 201, 204), put.text
    dry = await client.post(
        "/v1/members/import", json={"file_id": upload["file_id"], "dry_run": True}
    )
    await drain(app)
    status = (await client.get(f"/v1/members/import/{dry.json()['id']}")).json()
    assert status["status"] == "failed", status
    assert status["errors"] == [
        {"row": 0, "field": "file", "message": "the file is not a CSV or text file"}
    ]


async def test_exports_need_a_reason_for_contacts_and_belong_to_their_creator(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    as_user("usr_admin")
    refused = await client.post("/v1/exports", json={"kind": "members", "include_contact": True})
    assert refused.json()["code"] == "reason_required"
    created = await client.post("/v1/exports", json={"kind": "members", "format": "xlsx"})
    assert created.status_code == 202
    await drain(app)
    mine = (await client.get(f"/v1/exports/{created.json()['id']}")).json()
    assert mine["status"] == "completed"
    assert "sig=" in mine["download_url"]  # Core's signed, short-lived link
    activity = (await client.get("/v1/activity", params={"action": "export."})).json()["items"]
    assert activity[0]["action"] == "export.create"
    as_user("usr_other", org="org_test")
    assert (await client.get(f"/v1/exports/{created.json()['id']}")).status_code in {403, 404}


async def test_idempotent_posts_replay_the_same_answer(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    as_user("usr_admin")
    headers = {"Idempotency-Key": "f6b3b9c2-1d7e-4bfa-9d39-55d2d1d0e001"}
    body = {"name": "برنامه‌ی تکراری", "default_reward": {"amount": 1}}
    first = await client.post("/v1/programs", json=body, headers=headers)
    second = await client.post("/v1/programs", json=body, headers=headers)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert second.headers["Idempotent-Replayed"] == "true"
    reused = await client.post("/v1/programs", json={**body, "name": "دیگر"}, headers=headers)
    assert reused.json()["code"] == "idempotency_key_reused"


async def test_name_search_forgives_arabic_letters_zwnj_and_digits(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    _, job = await _setup(app, client, as_user)
    code = await _link_code(client, as_user, job["id"])
    await apply_via_link(client, as_user, code, name="سینا محمدی‌نیا ۲۴")
    as_user("usr_admin")
    for query in ("محمدی‌نیا", "محمدي‌نيا", "سينا", "٢٤", "۲۴", "24"):
        found = (await client.get("/v1/referrals", params={"q": query})).json()["items"]
        assert len(found) == 1, query
    # Single-character tokens are never indexed. An empty predicate must not list everybody.
    for query in ("ندا", "٢", "۲", "2", "۲۵"):
        assert (await client.get("/v1/referrals", params={"q": query})).json()["items"] == []
    members = (await client.get("/v1/members", params={"q": "كريمي"})).json()["items"]
    assert [m["name"] for m in members] == ["رضا کریمی"]


async def test_link_redirect_data_for_moaref_share(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    _, job = await _setup(app, client, as_user)
    code = await _link_code(client, as_user, job["id"])
    assert (await client.get(f"/internal/links/{code}")).status_code == 403
    shared = get_settings().internal_token.get_secret_value()  # moaref-share's
    headers = {"X-Internal-Token": shared}
    accented = {b"X-Internal-Token": (shared[:-1] + "é").encode("latin-1")}
    assert (await client.get(f"/internal/links/{code}", headers=accented)).status_code == 403
    data = (await client.get(f"/internal/links/{code}", headers=headers)).json()
    assert data["active"] is True
    assert data["redirect"].endswith(f"/apply/{code}")
    assert data["referrer_name"] is None
    stored = await client.post(
        "/internal/link-events",
        headers=headers,
        json={
            "events": [
                {
                    "link_id": data["link_id"],
                    "kind": "click",
                    "visitor_hash": "v1",
                    "channel": "bale",
                    "at": now().isoformat(),
                }
            ]
        },
    )
    assert stored.json() == {"stored": 1}
    as_user("usr_member")
    stats = (await client.get(f"/v1/me/share-links/{data['link_id']}")).json()["stats"]
    assert stats["clicks"] == 1
    assert stats["by_channel"] == {"bale": 1}


async def test_tokens_are_derived_not_stored(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    _, job = await _setup(app, client, as_user)
    as_user("usr_member")
    referral_id = (
        await client.post(
            "/v1/me/referrals",
            json={
                "job_id": job["id"],
                "candidate": {"name": "سینا", "mobile": "09123456789"},
                "relationship": "friend",
            },
        )
    ).json()["id"]
    token = await invite_token(app, referral_id)
    async with system_session(app.state.sessionmaker) as session:
        invite = await session.get(CandidateInvite, referral_id)
        assert invite is not None
        assert token not in invite.token_hash
        assert tokens.candidate_invite(invite) == token
