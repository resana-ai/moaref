"""Reports, monthly hiring numbers, exports and saved views (product doc §6 "reports and
exports")."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import HR_READ, HR_WRITE
from moaref_api.deps import PlatformDep, TenantDB
from moaref_api.errors import Problem
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.ops import ExportJob, HiringStat, SavedView
from moaref_api.models.program import Campaign
from moaref_api.schemas.common import JalaliMonth, PlausibleDate
from moaref_api.schemas.reports import (
    ChannelsReport,
    ExportIn,
    ExportOut,
    Fairness,
    Funnel,
    HiringStatIn,
    HiringStatOut,
    MembersReport,
    Overview,
    RewardsReport,
    SavedViewIn,
    SavedViewOut,
)
from moaref_api.services import campaigns as campaign_service
from moaref_api.services import exports as export_service
from moaref_api.services import reports as service
from moaref_api.services.common import get_or_404

router = APIRouter(tags=["reports"], dependencies=[HR_READ], route_class=IdempotentRoute)

RECRUITER = requires("moaref.reports:read", "org:recruiter")
HR = requires("moaref.reports:read", "org:hr")
REWARDS = requires("moaref.reports:read", "org:hr", "org:approver")
HR_STATS = requires("moaref.reports:read", "org:hr")
EXPORTS = requires("moaref.reports:read", "org:hr")
VIEWS = requires("moaref.reports:read", "org:recruiter")
From = Annotated[
    PlausibleDate | None,
    Query(alias="from", description="Start day (Gregorian ISO; the UI picks Jalali)"),
]
To = Annotated[PlausibleDate | None, Query(alias="to")]


@router.get("/reports/overview", summary="Referrals, hires, participation, share of hires and cost")
async def overview(
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER)],
    date_from: From = None,
    date_to: To = None,
    program_id: str | None = None,
    department: str | None = None,
) -> Overview:
    start, end = service.window(date_from, date_to)
    out = await service.overview(
        session, start=start, end=end, program_id=program_id, department=department
    )
    if not actor.is_hr:  # recruiters see reports without reward money
        out.reward_cost = out.reward_cost.model_copy(update={"amount": 0})
        out.cost_per_hire = None
    return out


@router.get("/reports/funnel", summary="Clicks → form starts → referrals → confirmed → stages")
async def funnel(
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER)],
    date_from: From = None,
    date_to: To = None,
    program_id: str | None = None,
    job_id: str | None = None,
) -> Funnel:
    start, end = service.window(date_from, date_to)
    return await service.funnel(session, start=start, end=end, program_id=program_id, job_id=job_id)


@router.get("/reports/members", summary="Participation by department (groups under 10 hidden)")
async def members(
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER)],
    date_from: From = None,
    date_to: To = None,
) -> MembersReport:
    start, end = service.window(date_from, date_to)
    return await service.members_report(session, start=start, end=end)


@router.get(
    "/reports/fairness", summary="Team shares, kinship share and concentration — aggregates only"
)
async def fairness(
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    date_from: From = None,
    date_to: To = None,
) -> Fairness:
    start, end = service.window(date_from, date_to)
    return await service.fairness_report(session, start=start, end=end)


@router.get("/reports/rewards", summary="Rewards by status and cost per hire")
async def rewards(
    session: TenantDB,
    actor: Annotated[Actor, Depends(REWARDS)],
    date_from: From = None,
    date_to: To = None,
) -> RewardsReport:
    start, end = service.window(date_from, date_to)
    return await service.rewards_report(session, start=start, end=end)


@router.get("/reports/campaigns", summary="Campaigns against their baseline")
async def campaigns(
    session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> list[dict[str, object]]:
    rows = (
        await session.scalars(
            select(Campaign)
            .where(Campaign.status.in_(("active", "ended")))
            .order_by(Campaign.starts_at.desc(), Campaign.id.desc())
            .limit(50)
        )
    ).all()
    return [
        {
            "campaign": await campaign_service.campaign_out(session, c),
            "stats": await campaign_service.stats(session, c),
        }
        for c in rows
    ]


@router.get("/reports/channels", summary="Share channels: clicks, referrals, hires")
async def channels(
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    date_from: From = None,
    date_to: To = None,
) -> ChannelsReport:
    start, end = service.window(date_from, date_to)
    return await service.channels_report(session, start=start, end=end)


@router.get("/hiring-stats", tags=["reports"], summary="Monthly hiring numbers entered by HR")
async def list_hiring_stats(
    session: TenantDB, actor: Annotated[Actor, Depends(HR_STATS)]
) -> list[HiringStatOut]:
    rows = (await session.scalars(select(HiringStat).order_by(HiringStat.period.desc()))).all()
    return [service.stat_out(s) for s in rows]


@router.put(
    "/hiring-stats/{period}",
    tags=["reports"],
    summary="Total hires of a Jalali month (organisations without a connected ATS)",
    dependencies=[HR_WRITE],
)
async def put_hiring_stat(
    period: Annotated[JalaliMonth, Path(description="Jalali month, e.g. 1405-08")],
    data: HiringStatIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_STATS)],
) -> HiringStatOut:
    return service.stat_out(await service.put_hiring_stat(session, actor, period, data))


@router.post(
    "/exports",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["exports"],
    summary="Export asynchronously; candidate contacts only with a reason",
    dependencies=[HR_WRITE],
)
async def create_export(
    data: ExportIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(EXPORTS)],
) -> ExportOut:
    job = await export_service.create(session, platform, actor, data)
    return await export_service.export_out(platform, job, with_url=False)


@router.get(
    "/exports/{export_id}",
    tags=["exports"],
    summary="Status and a 15-minute link (only for its creator)",
)
async def get_export(
    export_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(EXPORTS)],
) -> ExportOut:
    job = await get_or_404(session, ExportJob, export_id)
    if job.requested_by != actor.user_id:
        raise Problem(404, "not-found", "Not found")
    return await export_service.export_out(platform, job, with_url=True)


@router.get("/saved-views", tags=["saved-views"], summary="My saved views")
async def list_views(
    session: TenantDB, actor: Annotated[Actor, Depends(VIEWS)]
) -> list[SavedViewOut]:
    rows = (
        await session.scalars(
            select(SavedView)
            .where(SavedView.user_id == actor.user_id)
            .order_by(SavedView.created_at)
        )
    ).all()
    return [export_service.view_out(v) for v in rows]


@router.post(
    "/saved-views", status_code=status.HTTP_201_CREATED, tags=["saved-views"], summary="Save a view"
)
async def save_view(
    data: SavedViewIn, session: TenantDB, actor: Annotated[Actor, Depends(VIEWS)]
) -> SavedViewOut:
    return export_service.view_out(await export_service.save_view(session, actor, data))


@router.delete(
    "/saved-views/{view_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["saved-views"],
    summary="Delete a view",
)
async def delete_view(
    view_id: str, session: TenantDB, actor: Annotated[Actor, Depends(VIEWS)]
) -> None:
    view = await get_or_404(session, SavedView, view_id)
    if view.user_id != actor.user_id:
        raise Problem(404, "not-found", "Not found")
    await session.delete(view)
