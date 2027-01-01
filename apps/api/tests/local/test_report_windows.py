from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.db import tenant_session
from moaref_api.ids import new_id
from moaref_api.models.ops import HiringStat
from moaref_api.models.program import Campaign, ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.services.reports import at_midnight
from moaref_common.jalali import month_bounds

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_filtered_overview_uses_approval_window_and_local_hire_dates(
    app: FastAPI, client: AsyncClient
) -> None:
    org = new_id("org")
    first, last = month_bounds(1404, 2)
    async with tenant_session(app.state.sessionmaker, org) as session:
        for program, team, offset, wait, amount in [
            ("spring", "Sales", 1, 0, 100),
            ("spring", "Sales", 2, 1, 200),
            ("spring", "Sales", -3, 1, 300),
            ("spring", "Support", 2, 1, 400),
            ("winter", "Sales", 2, 1, 500),
        ]:
            job_id, ref_id, member_id = new_id("job"), new_id("ref"), new_id("mem")
            day = first + timedelta(days=offset)
            offered = at_midnight(day) + timedelta(hours=23)
            session.add(
                ReferableJob(
                    tenant_id=org, id=job_id, program_id=program, title="Advisor", department=team
                )
            )
            session.add(
                Referral(
                    tenant_id=org,
                    id=ref_id,
                    program_id=program,
                    job_id=job_id,
                    referrer_member_id=member_id,
                    mode="link",
                    status="hired",
                    referred_at=offered,
                    confirmed_at=offered,
                    hire_date=day + timedelta(days=wait),
                )
            )
            session.add(
                Reward(
                    tenant_id=org,
                    id=new_id("rew"),
                    program_id=program,
                    member_id=member_id,
                    referral_id=ref_id,
                    amount_irr=amount,
                    amount_snapshot={},
                    status="approved",
                    approved_at=at_midnight(last),
                    hire_date=day + timedelta(days=wait),
                    eligible_at=last,
                )
            )

    headers = {"Authorization": "Bearer owner", "X-Resana-Org": org}
    window = {"from": first.isoformat(), "to": last.isoformat()}
    endpoint = "/v1/reports/overview"
    filters = {**window, "program_id": "spring", "department": "Sales"}
    response = await client.get(endpoint, headers=headers, params=filters)
    assert response.status_code == 200
    report = response.json()
    assert report["hires"] == 2
    assert report["median_days_to_hire"] == 0.5
    assert report["reward_cost"]["amount"] == 600
    assert report["cost_per_hire"]["amount"] == 300
    all_teams = await client.get(endpoint, headers=headers, params=window)
    assert all_teams.json()["reward_cost"]["amount"] == 1500


async def test_fairness_and_overview_share_the_same_complete_months(
    app: FastAPI, client: AsyncClient
) -> None:
    org = new_id("org")
    async with tenant_session(app.state.sessionmaker, org) as session:
        for month, hires in [(1, 13), (2, 18), (3, 25)]:
            session.add(
                HiringStat(
                    tenant_id=org,
                    id=new_id("hst"),
                    period=f"1404-{month:02d}",
                    total_hires=hires,
                    by_department={"Sales": hires},
                    entered_by="owner",
                )
            )
    first, last = month_bounds(1404, 2)
    headers = {"Authorization": "Bearer owner", "X-Resana-Org": org}
    window = {"from": first.isoformat(), "to": last.isoformat()}
    fairness = "/v1/reports/fairness"
    complete = await client.get(fairness, headers=headers, params=window)
    assert [row["hires"] for row in complete.json()["team_shares"]] == [18]
    window["to"] = (last - timedelta(days=1)).isoformat()
    partial = await client.get(fairness, headers=headers, params=window)
    assert partial.json()["team_shares"] == []
    assert "team_shares_need_hiring_stats" in partial.json()["notes"]
    overview = await client.get("/v1/reports/overview", headers=headers, params=window)
    assert overview.json()["referral_share_of_hires"] is None


async def test_future_campaigns_do_not_displace_campaigns_with_results(
    app: FastAPI, client: AsyncClient
) -> None:
    org = new_id("org")
    now = datetime.now(UTC)
    async with tenant_session(app.state.sessionmaker, org) as session:
        for day in range(-1, 51):
            start = now + timedelta(days=day)
            session.add(
                Campaign(
                    tenant_id=org,
                    id=new_id("cmp"),
                    program_id="spring",
                    name=f"Campaign {day}",
                    job_ids=["advisor"],
                    starts_at=start,
                    ends_at=start + timedelta(days=2),
                    status="scheduled" if day > 0 else "cancelled" if day == 0 else "active",
                )
            )
    headers = {"Authorization": "Bearer owner", "X-Resana-Org": org}
    report = await client.get("/v1/reports/campaigns", headers=headers)
    assert report.status_code == 200
    assert [row["campaign"]["name"] for row in report.json()] == ["Campaign -1"]
