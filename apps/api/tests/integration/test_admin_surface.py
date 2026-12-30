"""The HR panel's administrative surface: programs, rules, jobs, campaigns, members, payroll
mappings, reports, settings, webhooks, activity and operations."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select, update

from moaref_api.db import system_session
from moaref_api.models.member import Member, MemberInvitation
from moaref_api.models.program import Campaign
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.services import campaigns as campaign_service
from moaref_api.services import housekeeping, payroll, privacy, reports
from moaref_api.services import rewards as reward_service
from moaref_api.services.common import now, today_tehran

from .helpers import REWARD, apply_via_link, drain, join_member, make_job, make_program, publish

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox: what reached people through Core
TODAY = today_tehran()
PHONE = "09123456789"  # usr_sina's verified mobile at Core
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


async def _etag(client: AsyncClient, path: str) -> dict[str, str]:
    return {"If-Match": (await client.get(path)).headers["ETag"]}


async def test_programs_rules_and_terms(app: FastAPI, client: AsyncClient, as_user: AsUser) -> None:
    as_user("usr_admin")
    draft = (await client.post("/v1/programs", json={"name": "پیش‌نویس"})).json()
    assert (await client.post(f"/v1/programs/{draft['id']}/activate")).json()[
        "code"
    ] == "terms_required"
    program = await make_program(client, as_user)
    listed = (await client.get("/v1/programs", params={"status": "active"})).json()["items"]
    assert [p["id"] for p in listed] == [program["id"]]
    path = f"/v1/programs/{program['id']}"
    patched = await client.patch(
        path, json={"ownership_days": 180}, headers=await _etag(client, path)
    )
    assert patched.json()["ownership_days"] == 180
    # rules: department and job rules take precedence over the default
    job = await make_job(client, as_user, program["id"])
    dept_rule = await client.post(
        f"{path}/reward-rules",
        json={"scope": "department", "department": "فنی", "amount": {"amount": 200_000_000}},
    )
    assert dept_rule.status_code == 201, dept_rule.text
    preview = (await client.post(f"{path}/reward-preview", json={"job_id": job["id"]})).json()
    assert preview["amount"]["amount"] == 200_000_000
    assert preview["rule_scope"] == "department"
    rule_path = f"/v1/reward-rules/{dept_rule.json()['id']}"
    changed = await client.patch(
        rule_path, json={"amount": {"amount": 250_000_000}}, headers={"If-Match": '"1"'}
    )
    assert changed.json()["amount"]["amount"] == 250_000_000
    rules = (await client.get(f"{path}/reward-rules")).json()
    assert {r["scope"] for r in rules} == {"default", "department"}
    assert (await client.delete(rule_path)).status_code == 204
    # terms history and acceptance view
    terms = (await client.get(f"{path}/terms")).json()
    assert [t["version"] for t in terms] == [1]
    assert (await client.get(f"{path}/terms/1")).json()["body_md"].startswith("## قوانین")
    assert (await client.get(f"{path}/terms/1/diff")).status_code == 422
    await join_member(app, client, as_user)
    as_user("usr_admin")
    acceptances = (await client.get(f"{path}/acceptances")).json()
    assert acceptances[0]["current"] is True
    # duplicate for next year, pause and archive (open jobs block archiving)
    copy = (await client.post(f"{path}/duplicate", json={"name": "برنامه‌ی ۱۴۰۶"})).json()
    assert copy["status"] == "draft"
    assert copy["terms_version"] == 1
    assert (await client.post(f"{path}/pause")).json()["status"] == "paused"
    assert (await client.post(f"{path}/archive")).json()["code"] == "open_jobs"
    as_user("usr_member")
    assert (await client.get("/v1/programs")).status_code == 200
    as_user("usr_recruiter")
    assert (
        await client.patch(path, json={"name": "x"}, headers={"If-Match": "*"})
    ).status_code == 403


async def test_jobs_admin(
    app: FastAPI, client: AsyncClient, as_user: AsUser, platform: Platform, people: Any
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    other = await make_job(
        client, as_user, program["id"], title="انباردار", department="عملیات", status="draft"
    )
    as_user("usr_recruiter")
    assert {j["id"] for j in (await client.get("/v1/jobs")).json()["items"]} == {
        job["id"],
        other["id"],
    }
    assert [
        j["id"] for j in (await client.get("/v1/jobs", params={"q": "anbardar"})).json()["items"]
    ] == [other["id"]]
    assert (await client.get("/v1/jobs", params={"status": "open", "city": "تهران"})).json()[
        "items"
    ][0]["id"] == job["id"]
    path = f"/v1/jobs/{job['id']}"
    patched = await client.patch(
        path, json={"summary": "کار با Kotlin"}, headers=await _etag(client, path)
    )
    assert patched.json()["summary"] == "کار با Kotlin"
    preview = (await client.get(f"{path}/preview")).json()
    assert preview["consent"]["recipient"] == "hr"
    stats = (await client.get(f"{path}/stats")).json()
    assert stats["confirmed"] == 0
    bulk_preview = await client.post(
        "/v1/jobs/bulk",
        json={"job_ids": [job["id"], "rjob_missing"], "action": "close", "preview": True},
    )
    assert [i["ok"] for i in bulk_preview.json()["items"]] == [True, False]
    closed = await client.post("/v1/jobs/bulk", json={"job_ids": [job["id"]], "action": "close"})
    assert closed.json()["items"][0]["ok"]
    assert (await client.delete(f"/v1/jobs/{other['id']}")).status_code == 204
    # Kadr suggestions arrive by event and become draft jobs when HR accepts them
    from moaref_api.events.consumer import handle
    from moaref_api.events.handlers import HANDLERS
    from moaref_common.cloudevents import dumps, make_event

    opened = make_event(
        type="kadr.job.published",
        source="kadr",
        subject="kj_1",
        tenant_id=people.org("org_test"),
        data={"job_id": "kj_1", "title": "کارشناس فروش", "city": "تهران"},
    )
    assert await handle(app.state.sessionmaker, platform, HANDLERS, dumps(opened))
    suggestions = (await client.get("/v1/jobs/suggestions", params={"source": "kadr"})).json()
    assert [s["title"] for s in suggestions] == ["کارشناس فروش"]
    imported = await client.post(
        "/v1/jobs/import",
        json={
            "source": "kadr",
            "program_id": program["id"],
            "suggestion_ids": [suggestions[0]["id"]],
        },
    )
    assert imported.json()["rows_ok"] == 1
    closing = make_event(
        type="kadr.job.closed",
        source="kadr",
        subject="kj_1",
        tenant_id=people.org("org_test"),
        data={"job_id": "kj_1"},
    )
    await handle(app.state.sessionmaker, platform, HANDLERS, dumps(closing))
    assert (await client.get(f"/v1/jobs/{suggestions[0]['id']}")).json()["status"] == "closed"
    # CSV import of jobs
    raw = "عنوان,شهر\nصندوقدار,کرج\n".encode()
    file_id = await platform.upload_bytes(
        content=raw,
        filename="j.csv",
        content_type="text/csv",
        purpose="import",
        org_id=people.org("org_test"),
    )
    started = await client.post(
        "/v1/jobs/import", json={"program_id": program["id"], "file_id": file_id, "dry_run": False}
    )
    await drain(app)
    finished = (await client.get(f"/v1/jobs/import/{started.json()['id']}")).json()
    assert finished["status"] == "completed"
    assert finished["rows_ok"] == 1


async def test_campaign_lifecycle(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_admin")
    body = {
        "program_id": program["id"],
        "name": "کمپین پاییز",
        "job_ids": [job["id"]],
        "bonus": {"amount": 50_000_000},
        "starts_at": (now() + timedelta(days=1)).isoformat(),
        "ends_at": (now() + timedelta(days=10)).isoformat(),
    }
    scheduled = (await client.post("/v1/campaigns", json=body)).json()
    assert scheduled["status"] == "scheduled"
    path = f"/v1/campaigns/{scheduled['id']}"
    patched = await client.patch(
        path, json={"name": "کمپین پاییز ۱۴۰۵"}, headers=await _etag(client, path)
    )
    assert patched.json()["name"] == "کمپین پاییز ۱۴۰۵"
    assert (await client.delete(path)).status_code == 204
    running = (
        await client.post(
            "/v1/campaigns", json={**body, "starts_at": (now() - timedelta(hours=1)).isoformat()}
        )
    ).json()
    path = f"/v1/campaigns/{running['id']}"
    sent_now = (await client.post(f"{path}/announce", json={"confirm": True})).json()
    assert sent_now["sent"] is True
    again = await client.post(f"{path}/announce", json={"confirm": True})
    assert again.json()["sent"] is False or again.status_code == 409
    await drain(app)
    assert inbox.notified("usr_member", "moaref.campaign_started")
    as_user("usr_member")
    assert [c["id"] for c in (await client.get("/v1/campaigns")).json()["items"]] == [running["id"]]
    as_user("usr_admin")
    # the 48-hour reminder reaches members without a link in the campaign
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(
            update(Campaign)
            .where(Campaign.id == running["id"])
            .values(ends_at=now() + timedelta(hours=10))
        )
        await campaign_service.tick(session)
    await drain(app)
    stats = (await client.get(f"{path}/stats")).json()
    assert stats["campaign_id"] == running["id"]
    ended = await client.post(f"{path}/end", json={"reason": "بودجه تمام شد"})
    assert ended.json()["status"] == "ended"
    report = (await client.get("/v1/reports/campaigns")).json()
    assert report[0]["campaign"]["id"] == running["id"]


async def test_members_admin(app: FastAPI, client: AsyncClient, as_user: AsUser) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    member = await join_member(app, client, as_user)
    as_user("usr_admin")
    invited = (
        await client.post("/v1/members", json={"name": "ندا حسینی", "email": "neda@example.com"})
    ).json()
    assert invited["status"] == "invited"
    assert (await client.post(f"/v1/members/{invited['id']}/resend-invite")).status_code == 200
    bulk = await client.post(
        "/v1/members/bulk",
        json={"member_ids": [invited["id"]], "action": "set_department", "department": "مالی"},
    )
    assert bulk.json()["items"][0]["ok"]
    path = f"/v1/members/{member['id']}"
    suspended = await client.post(f"{path}/suspend", json={"reason": "بررسی تخلف"})
    assert suspended.json()["status"] == "suspended"
    as_user("usr_member")
    assert (await client.get("/v1/me/jobs")).json()["code"] == "member_inactive"
    as_user("usr_admin")
    assert (await client.post(f"{path}/reinstate")).json()["status"] == "active"
    adjusted = await client.post(
        f"{path}/points-adjustments", json={"points": 7, "note": "معرفی عالی در رویداد"}
    )
    assert adjusted.json()["points"] == 7
    assert (
        await client.get("/v1/members", params={"status": "active", "department": "فروش"})
    ).json()["items"][0]["id"] == member["id"]
    # invite links limited to company domains
    link = (
        await client.post(
            "/v1/invite-links", json={"allowed_domains": ["@Example.com"], "expires_in_days": 7}
        )
    ).json()
    token = link["url"].rsplit("/", 1)[1]
    assert (await client.get("/v1/invite-links")).json()[0]["url"] is None
    as_user("usr_member2")
    refused = await client.post("/v1/members/join", json={"token": token})
    assert refused.status_code == 403  # no email in this domain
    as_user("usr_admin")
    assert (await client.delete(f"/v1/invite-links/{link['id']}")).status_code == 204
    # leaving: links revoked, open rewards follow the program's policy
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": TODAY.isoformat()},
    )
    left = await client.patch(path, json={"status": "left"}, headers=await _etag(client, path))
    assert left.json()["status"] == "left"
    reward = (await client.get("/v1/rewards")).json()["items"][0]
    assert reward["attention"] == "referrer_left"
    landing = (await client.get(f"/v1/public/apply/{code}")).json()
    assert landing["state"] == "link_inactive"
    # expired invitations
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(update(MemberInvitation).values(expires_at=now() - timedelta(days=1)))
        assert await housekeeping.expire_member_invites(session) >= 1


async def test_payroll_mappings_reopen_and_exceptions(
    app: FastAPI, client: AsyncClient, as_user: AsUser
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
    reward_ids = []
    for user, candidate, name in (
        ("usr_member", "usr_sina", "سینا محمدی"),
        ("usr_member2", "usr_neda", "ندا حسینی"),
    ):
        as_user(user)
        code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
        referral_id = (await apply_via_link(client, as_user, code, candidate=candidate, name=name))[
            "referral_id"
        ]
        as_user(user)
        await client.post(
            f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "friend"}
        )
        as_user("usr_admin")
        await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
        hired = await client.post(
            f"/v1/referrals/{referral_id}/status",
            json={"status": "hired", "hire_date": TODAY.isoformat()},
        )
        reward_ids.append(hired.json()["reward"]["id"])
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(update(Reward).values(eligible_at=TODAY - timedelta(days=1)))
        assert await reward_service.due_scan(session) == 2
    as_user("usr_recruiter")
    confirmed = await client.post(
        "/v1/rewards/bulk-confirm-employment", json={"reward_ids": reward_ids}
    )
    assert all(i["ok"] for i in confirmed.json()["items"])
    as_user("usr_approver")
    approved = await client.post("/v1/rewards/bulk-approve", json={"reward_ids": reward_ids})
    assert all(i["ok"] for i in approved.json()["items"])
    as_user("usr_admin")
    mapping = await client.post(
        "/v1/payroll-mappings",
        json={
            "name": "حقوق‌افزار",
            "format": "xlsx",
            "amount_unit": "IRT",
            "columns": [
                {"source": "employee_code", "header": "کد"},
                {"source": "amount", "header": "مبلغ"},
            ],
            "payroll_item_code": "R-12",
        },
    )
    assert mapping.status_code == 201, mapping.text
    mapping_id = mapping.json()["id"]
    preview = (await client.post(f"/v1/payroll-mappings/{mapping_id}/preview")).json()
    assert preview["rows"][0] == ["کد", "مبلغ"]
    assert len(preview["rows"]) == 4
    m_path = f"/v1/payroll-mappings/{mapping_id}"
    renamed = await client.patch(m_path, json={"name": "سپیدار"}, headers={"If-Match": '"1"'})
    assert renamed.json()["name"] == "سپیدار"
    assert [m["id"] for m in (await client.get("/v1/payroll-mappings")).json()] == [mapping_id]
    batch = (await client.post("/v1/payroll-batches", json={"mapping_id": mapping_id})).json()
    assert batch["total"]["amount"] == 2 * REWARD
    b_path = f"/v1/payroll-batches/{batch['id']}"
    removed = await client.patch(
        b_path, json={"remove_reward_ids": [reward_ids[1]]}, headers=await _etag(client, b_path)
    )
    assert removed.json()["rewards"] == 1
    readded = await client.patch(
        b_path, json={"add_reward_ids": [reward_ids[1]]}, headers=await _etag(client, b_path)
    )
    assert readded.json()["total"]["amount"] == 2 * REWARD
    exported = (await client.post(f"{b_path}/export")).json()
    locked = await client.patch(
        b_path, json={"remove_reward_ids": [reward_ids[0]]}, headers=await _etag(client, b_path)
    )
    assert locked.json()["code"] == "payroll_batch_locked"
    reopened = (await client.post(f"{b_path}/reopen")).json()
    assert reopened["batch_version"] == 2
    assert reopened["status"] == "draft"
    assert (await client.delete(m_path)).json()["code"] == "conflict"  # in use
    second = (await client.post(f"/v1/payroll-batches/{reopened['id']}/export")).json()
    assert second["checksum"] == exported["checksum"]  # same rewards, same file
    paid = (
        await client.post(
            f"/v1/payroll-batches/{reopened['id']}/mark-paid",
            json={"except_reward_ids": [reward_ids[1]]},
        )
    ).json()
    assert paid["paid_exceptions"] == [reward_ids[1]]
    assert (await client.get(f"/v1/rewards/{reward_ids[1]}")).json()["status"] == "approved"
    assert len((await client.get("/v1/payroll-batches")).json()["items"]) == 2
    as_user("usr_approver")
    assert (
        (await client.get(f"/v1/payroll-batches/{reopened['id']}/file"))
        .json()["file_name"]
        .endswith(".xlsx")
    )
    async with system_session(app.state.sessionmaker) as session:
        assert await payroll.cutoff(session) >= 0
    # the leaderboard counts only members who opted in
    as_user("usr_member")
    await client.put(
        "/v1/me/preferences",
        json={
            "leaderboard_opt_in": True,
            "show_name_on_links": True,
            "channels": ["in_app"],
            "language": "fa",
        },
    )
    async with system_session(app.state.sessionmaker) as session:
        assert await reward_service.refresh_leaderboard(session) > 0
    board = (await client.get("/v1/leaderboard", params={"period": "all"})).json()
    assert [r["name"] for r in board["rows"]] == ["رضا کریمی"]
    assert board["opted_in"] is True


async def test_reports_hiring_stats_views_and_settings(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    await apply_via_link(client, as_user, code, channel="telegram")
    as_user("usr_admin")
    overview = (await client.get("/v1/reports/overview")).json()
    assert overview["confirmed"] == 1
    assert overview["referral_share_of_hires"] is None  # unknown, not zero
    funnel = (await client.get("/v1/reports/funnel", params={"program_id": program["id"]})).json()
    assert {s["step"]: s["count"] for s in funnel["steps"]}["confirmed"] == 1
    assert (await client.get("/v1/reports/members")).json()["hidden_groups"] == 1  # one member < 10
    assert (await client.get("/v1/reports/fairness")).json()["notes"] == [
        "team_shares_need_hiring_stats"
    ]
    assert (await client.get("/v1/reports/rewards")).status_code == 200
    channels = (await client.get("/v1/reports/channels")).json()["rows"]
    assert {r["channel"] for r in channels} == {"telegram"}
    stat = await client.put(
        "/v1/hiring-stats/1405-07", json={"total_hires": 12, "by_department": {"فنی": 5}}
    )
    assert stat.json()["total_hires"] == 12
    assert (
        await client.put("/v1/hiring-stats/1405-13", json={"total_hires": 1})
    ).status_code == 422
    assert [s["period"] for s in (await client.get("/v1/hiring-stats")).json()] == ["1405-07"]
    async with system_session(app.state.sessionmaker) as session:
        assert await reports.hiring_stats_reminder(session) >= 0
    as_user("usr_recruiter")
    recruiter_view = (await client.get("/v1/reports/overview")).json()
    assert recruiter_view["cost_per_hire"] is None
    view = (
        await client.post(
            "/v1/saved-views",
            json={"name": "راکدها", "resource": "referrals", "filters": {"sort": "days_in_status"}},
        )
    ).json()
    assert [v["id"] for v in (await client.get("/v1/saved-views")).json()] == [view["id"]]
    assert (await client.delete(f"/v1/saved-views/{view['id']}")).status_code == 204
    as_user("usr_admin")
    settings = await client.get("/v1/settings")
    branded = await client.patch(
        "/v1/settings",
        json={
            "branding": {"accent": "#8B5CF6", "welcome": "به تیم ما بپیوندید"},
            "hr_digest": "instant",
        },
        headers={"If-Match": settings.headers["ETag"]},
    )
    assert branded.json()["branding"]["accent"] == "#8B5CF6"
    wrong = await client.patch(
        "/v1/settings",
        json={"branding": {"script": "x"}},
        headers={"If-Match": branded.headers["ETag"]},
    )
    assert wrong.status_code == 422
    landing = (await client.get(f"/v1/public/apply/{code}")).json()
    assert landing["company"]["accent"] == "#8B5CF6"
    # customer webhooks live in Core integrations
    hook = (
        await client.post(
            "/v1/webhooks",
            json={"url": people.core.hook_url, "events": ["moaref.reward.paid"]},
        )
    ).json()
    assert hook["secret"]
    h_path = f"/v1/webhooks/{hook['id']}"
    assert (await client.get(h_path)).json()["secret"] is None
    rejected = await client.patch(h_path, json={"events": ["moaref.unknown"]})
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "validation_error"
    assert (await client.get(h_path)).json()["events"] == ["moaref.reward.paid"]
    assert (await client.patch(h_path, json={"active": False})).json()["active"] is False
    assert (await client.post(f"{h_path}/test")).json()["status"] == "delivered"
    # the customer's endpoint got Core's signed test delivery
    assert people.core.received("/moaref-hook")[-1]["headers"].get("resana-signature")
    assert (await client.post(f"{h_path}/rotate-secret")).json()["secret"]
    assert len((await client.get(f"{h_path}/deliveries")).json()) == 1
    assert len((await client.get("/v1/webhooks")).json()) == 1
    assert (await client.delete(h_path)).status_code == 204
    activity = (await client.get("/v1/activity", params={"action": "settings."})).json()["items"]
    assert activity[0]["action"] == "settings.update"


async def test_overview_median_skips_start_dates_before_the_referral(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": (TODAY - timedelta(days=30)).isoformat()},
    )
    assert hired.status_code == 200
    overview = (await client.get("/v1/reports/overview")).json()
    assert overview["hires"] == 1
    assert overview["median_days_to_hire"] is None  # a typo, not a negative wait
    async with system_session(app.state.sessionmaker) as session:
        await session.execute(
            update(Referral)
            .where(Referral.id == referral_id)
            .values(referred_at=reports.at_midnight(TODAY - timedelta(days=40)))
        )
    assert (await client.get("/v1/reports/overview")).json()["median_days_to_hire"] == 10


async def test_referral_review_tools(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code, relationship_incorrect=False))[
        "referral_id"
    ]
    as_user("usr_recruiter")
    note = await client.post(f"/v1/referrals/{referral_id}/notes", json={"body": "تماس گرفته شد"})
    assert note.status_code == 201
    assert [n["body"] for n in (await client.get(f"/v1/referrals/{referral_id}/notes")).json()] == [
        "تماس گرفته شد"
    ]
    assigned = await client.post(
        f"/v1/referrals/{referral_id}/assign", json={"user_id": people.uid("usr_recruiter")}
    )
    assert assigned.json()["review_owner_user_id"] == people.uid("usr_recruiter")
    mine = (
        await client.get("/v1/referrals", params={"review_owner": "me", "sort": "days_in_status"})
    ).json()
    assert [r["id"] for r in mine["items"]] == [referral_id]
    bulk = await client.post(
        "/v1/referrals/bulk",
        json={"referral_ids": [referral_id, "ref_x"], "action": "status", "status": "in_review"},
    )
    assert [i["ok"] for i in bulk.json()["items"]] == [True, False]
    resent = await client.post(f"/v1/referrals/{referral_id}/resend")
    assert resent.status_code == 200
    # a recruiter cannot decide duplicates; a program admin can, with a reason
    assert (
        await client.post(
            f"/v1/referrals/{referral_id}/duplicate-decision",
            json={"outcome": "duplicate", "reason": "x" * 20},
        )
    ).status_code == 403
    as_user("usr_admin")
    short = await client.post(
        f"/v1/referrals/{referral_id}/duplicate-decision",
        json={"outcome": "duplicate", "reason": "کوتاه"},
    )
    assert short.status_code == 422
    decided = await client.post(
        f"/v1/referrals/{referral_id}/duplicate-decision",
        json={"outcome": "not_duplicate", "reason": "شماره‌ها متفاوت‌اند و نام هم فرق دارد."},
    )
    assert decided.json()["duplicate_state"] == "decided"
    # a hiring manager sees only their own jobs
    as_user("usr_manager")
    assert (await client.get("/v1/referrals")).json()["items"] == []
    assert (await client.get(f"/v1/referrals/{referral_id}")).status_code == 404
    as_user("usr_admin")
    path = f"/v1/jobs/{job['id']}"
    await client.patch(
        path,
        json={"hiring_manager_user_id": people.uid("usr_manager")},
        headers=await _etag(client, path),
    )
    as_user("usr_manager")
    seen = (await client.get(f"/v1/referrals/{referral_id}")).json()
    assert "mobile" not in seen["candidate"]
    assert seen["referrer"] is None  # hr_only visibility
    assert (await client.get(f"/v1/jobs/{job['id']}/stats")).status_code == 200


async def test_events_from_core_and_pazira(
    app: FastAPI, client: AsyncClient, as_user: AsUser, platform: Platform, people: Any
) -> None:
    from moaref_api.events.consumer import handle
    from moaref_api.events.handlers import HANDLERS
    from moaref_common.cloudevents import dumps, make_event

    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_admin")
    await client.post(f"/v1/referrals/{referral_id}/status", json={"status": "in_review"})
    await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": TODAY.isoformat()},
    )
    async with system_session(app.state.sessionmaker) as session:
        assert await housekeeping.report_usage(session, platform) == 1
    usage = people.core.entitlements(people.org("org_test"))["usage"]
    assert usage, usage  # Core recorded the day's active members

    async def deliver(event_type: str, data: dict[str, Any]) -> None:
        event = make_event(
            type=event_type, source="core", subject="x", data=data, tenant_id=people.org("org_test")
        )
        await handle(app.state.sessionmaker, platform, HANDLERS, dumps(event))

    # Pazira (which does not run here) publishes as its contracts say; the hire came from
    # Moaref's HR status, so Pazira names the person, not an application
    org = people.org("org_test")
    await publish(
        app,
        people,
        "pazira.probation.ended",
        {
            "new_hire_id": "nh_sina",
            "tenant_id": org,
            "resana_user_id": people.uid("usr_sina"),
            "outcome": "passed",
            "ended_at": "2026-12-01T09:00:00Z",
        },
    )
    reward = (await client.get("/v1/rewards")).json()["items"][0]
    assert reward["eligible_at"] == "2026-12-01"
    assert reward["eligibility_source"] == "pazira"
    await publish(
        app,
        people,
        "pazira.new_hire.withdrawn",
        {
            "new_hire_id": "nh_sina",
            "tenant_id": org,
            "resana_user_id": people.uid("usr_sina"),
            "stage": "before_start",
            "reason": "no_show",
            "withdrawn_at": "2026-12-02T08:00:00Z",
        },
    )
    assert (await client.get(f"/v1/rewards/{reward['id']}")).json()[
        "attention"
    ] == "candidate_withdrew"
    await deliver("core.contact.unsubscribed", {"phone": "+989351112233"})
    await deliver("core.entitlement.changed", {"plan": "growth"})
    await deliver("core.file.scanned", {"file_id": "fil_unknown", "verdict": "clean"})
    await deliver("core.member.removed", {"user_id": people.uid("usr_member")})
    async with system_session(app.state.sessionmaker) as session:
        member = await session.scalar(
            select(Member).where(Member.resana_user_id == people.uid("usr_member"))
        )
        assert member is not None
        assert member.status == "left"
    await deliver("core.user.deleted", {"user_id": people.uid("usr_sina")})
    async with system_session(app.state.sessionmaker) as session:
        referral = await session.get(Referral, referral_id)
        assert referral is not None
        assert referral.anonymized
    # retention and consent revocation run as scheduled jobs / events
    async with system_session(app.state.sessionmaker) as session:
        assert await privacy.retention(session, platform) >= 0
        assert await housekeeping.stale_referrals(session) >= 0
        assert await housekeeping.report_usage(session, platform) == 0  # nobody active any more


async def test_candidate_status_page_actions(
    app: FastAPI, client: AsyncClient, as_user: AsUser, inbox: Inbox
) -> None:
    from .helpers import status_token

    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"], resume_required=True)
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    as_user("usr_sina", org=None)
    missing = await client.post(
        f"/v1/public/apply/{code}", json={"name": "سینا محمدی", "consent": True}
    )
    assert missing.json()["code"] == "file_required"
    upload = (
        await client.post(
            f"/v1/public/apply/{code}/resume",
            json={"filename": "cv.pdf", "content_type": "application/pdf", "size": len(PDF)},
        )
    ).json()
    async with httpx.AsyncClient(timeout=10) as storage:  # straight to Core's storage
        stored = await storage.put(
            upload["upload_url"], content=PDF, headers={"Content-Type": "application/pdf"}
        )
        assert stored.status_code in (200, 201, 204), stored.text
    fields = (
        await client.post(f"/v1/public/apply/{code}/resume", json={"file_id": upload["file_id"]})
    ).json()
    assert fields["file_id"] == upload["file_id"], fields
    applied = await client.post(
        f"/v1/public/apply/{code}",
        json={
            "name": "سینا محمدی",
            "consent": True,
            "resume_file_id": upload["file_id"],
            "referrer_can_see_status": False,
        },
    )
    assert applied.status_code == 200, applied.text
    referral_id = applied.json()["referral_id"]
    as_user("usr_admin")
    resume = await client.get(f"/v1/referrals/{referral_id}/resume-url")
    assert resume.status_code == 200, resume.text
    assert resume.json()["expires_in"] == 60
    viewed = (await client.get("/v1/activity", params={"action": "referral.resume_viewed"})).json()[
        "items"
    ]
    assert len(viewed) == 1
    as_user("usr_member")  # the candidate chose not to share progress with the referrer
    assert (await client.get(f"/v1/me/referrals/{referral_id}")).json()["coarse_status"] == "hidden"
    token = await status_token(app, referral_id)
    as_user("usr_sina", org=None)
    otp = (await client.post(f"/v1/public/referrals/{token}/otp")).json()
    shared = await client.patch(
        f"/v1/public/referrals/{token}/preferences",
        json={
            "otp_id": otp["otp_id"],
            "code": inbox.code(PHONE),
            "referrer_can_see_status": True,
        },
    )
    assert shared.json()["referrer_can_see_status"] is True
    otp = (await client.post(f"/v1/public/referrals/{token}/otp")).json()
    exported = await client.post(
        f"/v1/public/referrals/{token}/data-request",
        json={"otp_id": otp["otp_id"], "code": inbox.code(PHONE), "kind": "export"},
    )
    assert exported.json()["download_url"]
    otp = (await client.post(f"/v1/public/referrals/{token}/otp")).json()
    erased = await client.post(
        f"/v1/public/referrals/{token}/data-request",
        json={"otp_id": otp["otp_id"], "code": inbox.code(PHONE), "kind": "erase"},
    )
    assert erased.json()["erased"] is True
    assert (await client.get(f"/v1/public/referrals/{token}")).status_code == 410


async def test_ops_routes(app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    org = people.org("org_test")
    as_user("usr_ops", org=None, scopes=frozenset({"moaref.ops:read", "moaref.ops:write"}))
    health = (await client.get(f"/v1/ops/tenants/{org}/health")).json()
    assert health["tenant_id"] == org
    blocked = await client.post(
        f"/v1/ops/share-links/{code}/block", json={"reason": "کلیک انبوه از یک منبع"}
    )
    assert blocked.json()["blocked"] is True
    same = await client.post(
        f"/v1/ops/referrals/{referral_id}/purge",
        json={"reason": "دستور قضایی شماره ۱۲", "second_approver": people.uid("usr_ops")},
    )
    assert same.status_code == 403
    purged = await client.post(
        f"/v1/ops/referrals/{referral_id}/purge",
        json={"reason": "دستور قضایی شماره ۱۲", "second_approver": people.uid("usr_ops2")},
    )
    assert purged.json()["purged"] is True
    dsr = (await client.get("/v1/ops/dsr/dsr_none")).json()
    assert dsr["processed"] is False
    as_user("usr_admin")
    assert (await client.get(f"/v1/ops/tenants/{org}/health")).status_code == 403
    # Core does not give an ops scope to someone who is not Resana staff
    as_user("usr_admin", org=None, scopes=frozenset({"moaref.ops:read"}))
    assert (await client.get(f"/v1/ops/tenants/{org}/health")).status_code == 403
