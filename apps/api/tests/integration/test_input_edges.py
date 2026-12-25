"""Requests that fuzzing the running stack with Schemathesis (CI's e2e job) found ending in a 500 or
an undocumented answer, each pinned down here: text PostgreSQL cannot store, far-off dates, huge
numbers, impossible Jalali months, null in a partial update, a taken employee code, a reason of the
full length, an empty id and a web address whose host does not parse."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response

from moaref_api.services.common import now

from .helpers import apply_via_link, join_member, make_job, make_program

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
JSON = {"Content-Type": "application/json"}


def _issues(response: Response) -> list[tuple[list[str | int], str]]:
    assert response.status_code == 422, response.text
    assert response.headers["content-type"] == "application/problem+json"
    return [(issue["loc"], issue["type"]) for issue in response.json()["errors"]]


async def _etag(client: AsyncClient, path: str) -> dict[str, str]:
    return {"If-Match": (await client.get(path)).headers["ETag"]}


async def _reward(app: FastAPI, client: AsyncClient, as_user: AsUser) -> dict[str, Any]:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    code = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()["code"]
    referral_id = (await apply_via_link(client, as_user, code))["referral_id"]
    as_user("usr_member")
    await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "friend"}
    )
    as_user("usr_admin")
    for body in ({"status": "in_review"}, {"status": "hired", "hire_date": "2026-09-01"}):
        changed = await client.post(f"/v1/referrals/{referral_id}/status", json=body)
        assert changed.status_code == 200, changed.text
    return dict(changed.json()["reward"])


async def test_text_postgres_cannot_store_is_refused(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    await join_member(app, client, as_user)
    as_user("usr_admin")
    member = (await client.get("/v1/members")).json()["items"][0]
    # a text column, a JSONB column and a query parameter: each failed inside PostgreSQL
    note = await client.post(
        f"/v1/members/{member['id']}/points-adjustments", json={"points": 5, "note": "D\x00j"}
    )
    assert _issues(note) == [(["body", "note"], "null_character")]
    mapping = await client.post(
        "/v1/payroll-mappings",
        content='{"name": "حقوق", "columns": [{"source": "amount", "header": "\\ud83d"}]}',
        headers=JSON,
    )
    assert _issues(mapping) == [(["body", "columns", 0, "header"], "unpaired_surrogate")]
    assert _issues(await client.get("/v1/members", params={"department": "\x00"})) == [
        (["query", "department"], "null_character")
    ]
    assert (await client.get(f"/v1/members/{member['id']}")).json()["points"] == 0


async def test_dates_outside_1900_to_2100_are_invalid_input(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    for report in ("overview", "funnel", "members", "fairness", "rewards", "channels"):
        far = await client.get(f"/v1/reports/{report}", params={"from": "0001-01-01"})
        assert _issues(far) == [(["query", "from"], "date_out_of_range")], report
        late = await client.get(f"/v1/reports/{report}", params={"to": "9999-12-31"})
        assert _issues(late) == [(["query", "to"], "date_out_of_range")], report
        assert (
            await client.get(f"/v1/reports/{report}", params={"to": "2100-12-31"})
        ).status_code == 200
    referrals = await client.get("/v1/referrals", params={"created_from": "0001-01-01"})
    assert _issues(referrals) == [(["query", "created_from"], "date_out_of_range")]
    rewards = await client.get("/v1/rewards", params={"due_before": "9999-12-31"})
    assert _issues(rewards) == [(["query", "due_before"], "date_out_of_range")]
    campaign = {
        "program_id": program["id"],
        "name": "کمپین",
        "job_ids": [job["id"]],
        "bonus": {"amount": 1_000},
        "starts_at": "0001-01-01T00:00:00+03:30",
        "ends_at": (now() + timedelta(days=3)).isoformat(),
    }
    assert _issues(await client.post("/v1/campaigns", json=campaign)) == [
        (["body", "starts_at"], "date_out_of_range")
    ]
    naive = {**campaign, "starts_at": "2026-10-22T10:00:00"}  # compared with aware times
    assert _issues(await client.post("/v1/campaigns", json=naive)) == [
        (["body", "starts_at"], "timezone_aware")
    ]
    preview = await client.post(
        f"/v1/programs/{program['id']}/reward-preview",
        json={"job_id": job["id"], "at": "9999-12-31T23:59:59Z"},
    )
    assert _issues(preview) == [(["body", "at"], "date_out_of_range")]


async def test_numbers_beyond_their_columns_are_invalid_input(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    terms = f"/v1/programs/{program['id']}/terms"
    assert _issues(await client.get(f"{terms}/3141089461516641280")) == [
        (["path", "version"], "less_than_equal")
    ]
    assert _issues(await client.get(f"{terms}/1/diff", params={"against": 2**31})) == [
        (["query", "against"], "less_than_equal")
    ]
    assert (await client.get(f"{terms}/1")).status_code == 200
    rule = await client.post(
        f"/v1/programs/{program['id']}/reward-rules",
        json={"scope": "department", "department": "فنی", "amount": {"amount": 10**20}},
    )
    assert _issues(rule) == [(["body", "amount", "amount"], "less_than_equal")]
    negative = await client.put(
        "/v1/hiring-stats/1405-07", json={"total_hires": 3, "by_department": {"فنی": -5}}
    )
    assert _issues(negative) == [(["body", "by_department", "فنی"], "greater_than_equal")]


async def test_payroll_and_hiring_months_are_real_jalali_months(
    client: AsyncClient, as_user: AsUser
) -> None:
    as_user("usr_admin")
    for period in ("1096-48", "1405-00", "0000-01", "9999-12"):
        batch = await client.post("/v1/payroll-batches", json={"period": period})
        assert batch.status_code == 422, period
        stat = await client.put(f"/v1/hiring-stats/{period}", json={"total_hires": 1})
        assert stat.status_code == 422, period
    # longer than the column, and digits int() reads but the stored month would not match
    for period in ("+1405-01", "1405-001", "۱۴۰۵-۰۱"):
        assert (
            await client.put(f"/v1/hiring-stats/{period}", json={"total_hires": 1})
        ).status_code == 422, period
    created = await client.post("/v1/payroll-batches", json={"period": "1405-08"})
    assert created.status_code == 201, created.text
    assert created.json()["period_label"] == "آبان 1405"
    assert [b["period"] for b in (await client.get("/v1/payroll-batches")).json()["items"]] == [
        "1405-08"
    ]


async def test_null_in_a_partial_update_keeps_what_cannot_be_empty(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"], department="فنی")
    path = f"/v1/programs/{program['id']}"
    kept = await client.patch(
        path,
        json={"name": None, "leaderboard_enabled": None, "ownership_days": 180, "valid_to": None},
        headers=await _etag(client, path),
    )
    assert kept.status_code == 200, kept.text
    assert (kept.json()["name"], kept.json()["leaderboard_enabled"]) == (program["name"], True)
    assert kept.json()["ownership_days"] == 180
    default = next(r for r in (await client.get(f"{path}/reward-rules")).json() if r["id"])
    rule = await client.patch(
        f"/v1/reward-rules/{default['id']}",
        json={"amount": None, "requires_probation": None, "default_probation_days": 30},
        headers={"If-Match": f'"{default["version"]}"'},
    )
    assert rule.status_code == 200, rule.text
    assert (rule.json()["requires_probation"], rule.json()["default_probation_days"]) == (True, 30)
    job_path = f"/v1/jobs/{job['id']}"
    edited = await client.patch(
        job_path,
        json={"title": None, "remote": None, "employment_type": None, "department": None},
        headers=await _etag(client, job_path),
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == job["title"]
    assert edited.json()["department"] is None  # a field that may be empty is cleared
    settings = await client.patch(
        "/v1/settings",
        json={"daily_direct_limit": None, "hr_digest": None, "branding": None},
        headers=await _etag(client, "/v1/settings"),
    )
    assert settings.status_code == 200, settings.text
    assert (settings.json()["daily_direct_limit"], settings.json()["hr_digest"]) == (10, "daily")
    campaign = (
        await client.post(
            "/v1/campaigns",
            json={
                "program_id": program["id"],
                "name": "کمپین",
                "job_ids": [job["id"]],
                "bonus": {"amount": 1_000},
                "starts_at": (now() + timedelta(days=1)).isoformat(),
                "ends_at": (now() + timedelta(days=3)).isoformat(),
            },
        )
    ).json()
    campaign_path = f"/v1/campaigns/{campaign['id']}"
    moved = await client.patch(
        campaign_path,
        json={"name": None, "job_ids": None, "ends_at": None, "channels": None},
        headers=await _etag(client, campaign_path),
    )
    assert moved.status_code == 200, moved.text
    assert (moved.json()["name"], moved.json()["ends_at"]) == (
        campaign["name"],
        campaign["ends_at"],
    )


async def test_an_employee_code_belongs_to_one_member(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    await join_member(app, client, as_user, code="1001")
    await join_member(
        app,
        client,
        as_user,
        user="usr_member2",
        name="علی رضایی",
        mobile="09120000006",
        code="1002",
    )
    as_user("usr_admin")
    by_code = {m["employee_code"]: m for m in (await client.get("/v1/members")).json()["items"]}
    path = f"/v1/members/{by_code['1002']['id']}"
    taken = await client.patch(
        path, json={"employee_code": "۱۰۰۱"}, headers=await _etag(client, path)
    )
    assert taken.status_code == 409, taken.text
    assert taken.json()["code"] == "conflict"
    cleared = await client.patch(
        path, json={"employee_code": ""}, headers=await _etag(client, path)
    )
    assert cleared.json()["employee_code"] is None
    path = f"/v1/members/{by_code['1001']['id']}"
    cleared = await client.patch(
        path, json={"employee_code": ""}, headers=await _etag(client, path)
    )
    assert cleared.status_code == 200, cleared.text  # two members without a code is fine


async def test_a_hold_reason_of_the_full_length_fits(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    reward = await _reward(app, client, as_user)
    # the reward's history keeps the reason behind a prefix, in a column of the same length
    held = await client.post(f"/v1/rewards/{reward['id']}/hold", json={"reason": "۰" * 1000})
    assert held.status_code == 200, held.text
    assert held.json()["history"][-1]["reason"].startswith("hold: ۰")


async def test_an_empty_id_is_not_found(client: AsyncClient, as_user: AsUser) -> None:
    as_user("usr_admin")
    # an id taken from a response can be empty: the item route, not a redirect to the list
    for method, path in (
        ("DELETE", "/v1/jobs/"),
        ("GET", "/v1/ats-connections/"),
        ("PATCH", "/v1/programs/"),
        ("POST", "/v1/me/share-links/"),
    ):
        response = await client.request(method, path)
        assert response.status_code == 404, f"{method} {path}: {response.status_code}"
        assert response.headers["content-type"] == "application/problem+json"
    assert (await client.get("/v1/jobs")).status_code == 200


async def test_web_addresses_need_a_host_that_parses(client: AsyncClient, as_user: AsUser) -> None:
    program = await make_program(client, as_user)
    # an unbalanced bracket, a host that is no address and a slash NFKC makes of "／": each was
    # stored, then broke whatever split the address again (a page's link, the fuzzer itself)
    job = {"program_id": program["id"], "title": "انباردار"}
    for url in ("http://[::1", "https://[jobs]/1", "https://jobs.example／1"):
        broken = await client.post("/v1/jobs", json={**job, "details_url": url})
        assert _issues(broken) == [(["body", "details_url"], "url_parsing")], url
    made = await client.post("/v1/jobs", json={**job, "details_url": "https://jobs.example.com/1"})
    assert made.status_code == 201, made.text
    hook = {"url": "https://[hooks.example.com/moaref", "events": ["moaref.reward.paid"]}
    assert _issues(await client.post("/v1/webhooks", json=hook)) == [
        (["body", "url"], "url_parsing")
    ]
    ats = {"name": "کادر", "kind": "webhook", "endpoint": "https://ats.example]/in"}
    assert _issues(await client.post("/v1/ats-connections", json=ats)) == [
        (["body", "endpoint"], "url_parsing")
    ]
