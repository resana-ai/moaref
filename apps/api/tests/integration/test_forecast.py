"""The reward forecast: rewards that exist, placed in Jalali months — paid, owed now, coming due —
with the part a hold stops; who may read it; and the MCP tool that reads the same thing."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.services.common import today_tehran
from moaref_common.jalali import add_months, month_bounds, to_jalali

from .helpers import REWARD, apply_via_link, join_member, make_job, make_program

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
NOTHING = {"count": 0, "amount": {"amount": 0, "currency": "IRR"}}


def one(amount: int = REWARD) -> dict[str, Any]:
    return {"count": 1, "amount": {"amount": amount, "currency": "IRR"}}


async def hire(app: FastAPI, client: AsyncClient, as_user: AsUser) -> tuple[str, dict[str, Any]]:
    """A referral that went all the way to a hire today: its reward waits for probation."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    as_user("usr_member")
    link = (await client.post("/v1/me/share-links", json={"job_id": job["id"]})).json()
    referral_id = (await apply_via_link(client, as_user, link["code"], channel="bale"))[
        "referral_id"
    ]
    as_user("usr_admin")
    for target in ("in_review", "interviewing"):
        moved = await client.post(f"/v1/referrals/{referral_id}/status", json={"status": target})
        assert moved.status_code == 200, moved.text
    hired = await client.post(
        f"/v1/referrals/{referral_id}/status",
        json={"status": "hired", "hire_date": today_tehran().isoformat()},
    )
    assert hired.status_code == 200, hired.text
    return referral_id, hired.json()["reward"]


async def amend(client: AsyncClient, reward_id: str, **changes: Any) -> None:
    current = await client.get(f"/v1/rewards/{reward_id}")
    changed = await client.patch(
        f"/v1/rewards/{reward_id}",
        json={**changes, "reason": "قرارداد"},
        headers={"If-Match": current.headers["ETag"]},
    )
    assert changed.status_code == 200, changed.text


async def test_the_forecast_places_every_reward_in_its_month(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    referral_id, reward = await hire(app, client, as_user)
    today = today_tehran()
    this = to_jalali(today)
    due = to_jalali(today + timedelta(days=90))

    forecast = (await client.get("/v1/rewards/forecast")).json()
    assert forecast["today"] == today.isoformat()
    months = forecast["months"]
    assert len(months) == 10
    assert [m["current"] for m in months].index(True) == 3
    assert months[3]["month"] == f"{this.year:04d}-{this.month:02d}"
    first, last = month_bounds(this.year, this.month)
    assert (months[3]["starts_on"], months[3]["ends_on"]) == (first.isoformat(), last.isoformat())
    assert months[0]["month"] == "{:04d}-{:02d}".format(*add_months(this.year, this.month, -3))
    assert months[-1]["month"] == "{:04d}-{:02d}".format(*add_months(this.year, this.month, 6))
    assert [m["starts_on"] for m in months] == sorted(m["starts_on"] for m in months)

    # a new reward waits for the referrer's relationship: it is due in its month, on hold
    by_month = {m["month"]: m for m in months}
    due_month = by_month[f"{due.year:04d}-{due.month:02d}"]
    assert due_month["on_hold"] == one()
    assert due_month["expected"] == NOTHING
    assert forecast["on_hold"] == one()
    assert forecast["upcoming"] == one()
    assert forecast["overdue"] == NOTHING
    assert forecast["later"] == NOTHING
    assert forecast["paid_this_year"] == NOTHING
    assert forecast["pipeline"] == {"eligible": NOTHING, "approved": NOTHING, "exported": NOTHING}

    # the relationship is declared: the hold lifts and the same money is simply expected
    as_user("usr_member")
    declared = await client.post(
        f"/v1/me/referrals/{referral_id}/relationship", json={"relationship": "former_colleague"}
    )
    assert declared.status_code == 200, declared.text
    as_user("usr_admin")
    forecast = (await client.get("/v1/rewards/forecast")).json()
    by_month = {m["month"]: m for m in forecast["months"]}
    assert by_month[f"{due.year:04d}-{due.month:02d}"]["expected"] == one()
    assert forecast["on_hold"] == NOTHING

    # a narrower window leaves it for later; a wider one shows it again
    short = (await client.get("/v1/rewards/forecast", params={"ahead": 1, "back": 0})).json()
    assert len(short["months"]) == 2
    assert short["upcoming"] == NOTHING
    assert short["later"] == one()
    assert (await client.get("/v1/rewards/forecast", params={"program_id": "prg_other"})).json()[
        "upcoming"
    ] == NOTHING

    # probation ended yesterday and nobody confirmed employment: overdue, counted in this month
    await amend(client, reward["id"], eligible_at=(today - timedelta(days=1)).isoformat())
    forecast = (await client.get("/v1/rewards/forecast")).json()
    assert forecast["overdue"] == one()
    assert forecast["months"][3]["expected"] == one()
    assert sum(m["expected"]["count"] for m in forecast["months"]) == 1

    # employment is confirmed: the reward leaves the months and is owed now
    confirmed = await client.post(
        f"/v1/rewards/{reward['id']}/confirm-employment", json={"both_employed": True}
    )
    assert confirmed.status_code == 200, confirmed.text
    forecast = (await client.get("/v1/rewards/forecast")).json()
    assert forecast["pipeline"]["eligible"] == one()
    assert forecast["upcoming"] == NOTHING
    assert forecast["overdue"] == NOTHING
    assert all(m["expected"] == NOTHING for m in forecast["months"])

    # approved, put in a payroll file and paid: it moves along the pipeline and lands in this month
    as_user("usr_approver")
    approved = await client.post(f"/v1/rewards/{reward['id']}/approve", json={"note": "تأیید"})
    assert approved.status_code == 200, approved.text
    assert (await client.get("/v1/rewards/forecast")).json()["pipeline"]["approved"] == one()
    as_user("usr_admin")
    batch = await client.post("/v1/payroll-batches", json={})
    assert batch.status_code == 201, batch.text
    exported = await client.post(f"/v1/payroll-batches/{batch.json()['id']}/export")
    assert exported.status_code == 200, exported.text
    forecast = (await client.get("/v1/rewards/forecast")).json()
    assert forecast["pipeline"] == {"eligible": NOTHING, "approved": NOTHING, "exported": one()}
    paid = await client.post(f"/v1/payroll-batches/{batch.json()['id']}/mark-paid", json={})
    assert paid.status_code == 200, paid.text
    forecast = (await client.get("/v1/rewards/forecast")).json()
    assert forecast["pipeline"]["exported"] == NOTHING
    assert forecast["paid_this_year"] == one()
    assert forecast["months"][3]["paid"] == one()
    assert sum(m["paid"]["count"] for m in forecast["months"]) == 1
    no_history = (await client.get("/v1/rewards/forecast", params={"back": 0})).json()
    assert no_history["months"][0]["paid"] == one()


async def test_the_forecast_is_for_hr_and_approvers_and_has_limits(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    await hire(app, client, as_user)
    as_user("usr_member")
    assert (await client.get("/v1/rewards/forecast")).status_code == 403
    as_user("usr_admin", scopes=frozenset({"moaref.referrals:read"}))
    assert (await client.get("/v1/rewards/forecast")).status_code == 403
    as_user("usr_admin")
    for params in ({"ahead": 0}, {"ahead": 13}, {"back": -1}, {"back": 13}, {"ahead": "soon"}):
        assert (await client.get("/v1/rewards/forecast", params=params)).status_code == 422, params
    widest = (await client.get("/v1/rewards/forecast", params={"ahead": 12, "back": 12})).json()
    assert len(widest["months"]) == 25
    as_user("usr_other", org="org_other")
    elsewhere = await client.get("/v1/rewards/forecast", headers={"X-Resana-Org": "org_other"})
    assert elsewhere.status_code in (200, 403)
    if elsewhere.status_code == 200:
        assert elsewhere.json()["upcoming"] == NOTHING
