"""Reports (product doc §3 "reports, exports and shared behaviour").

Every number is an aggregate; no group smaller than ten people is shown. The referral share of
hires stays "unknown" — never zero — until total hires come from a connected ATS or HR enters
them for the month.
"""

import statistics
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import fairness
from moaref_api.domain import payroll as files
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import LinkEvent, Member, ShareLink
from moaref_api.models.ops import AtsConnection, HiringStat
from moaref_api.models.program import OrgSettings, ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.schemas.reports import (
    ChannelRow,
    ChannelsReport,
    DepartmentRow,
    Fairness,
    Funnel,
    FunnelStep,
    HiringStatIn,
    HiringStatOut,
    MembersReport,
    Overview,
    RewardsReport,
)
from moaref_api.services.common import TEHRAN, now, today_tehran
from moaref_api.services.notify import queue
from moaref_common.jalali import month_bounds
from moaref_common.money import Money


def at_midnight(day: date) -> datetime:
    """Start of a day in Tehran, as an aware datetime."""
    return datetime.combine(day, datetime.min.time(), TEHRAN)


def window(date_from: date | None, date_to: date | None) -> tuple[datetime, datetime]:
    """Default: the last 90 days."""
    end = at_midnight(date_to) + timedelta(days=1) if date_to else now()
    start = at_midnight(date_from) if date_from else end - timedelta(days=90)
    return start, end


def _referrals(
    start: datetime, end: datetime, program_id: str | None, department: str | None
) -> Select[Any]:
    stmt = select(Referral).where(Referral.referred_at >= start, Referral.referred_at < end)
    if program_id:
        stmt = stmt.where(Referral.program_id == program_id)
    if department:
        stmt = stmt.where(
            Referral.job_id.in_(
                select(ReferableJob.id).where(ReferableJob.department == department)
            )
        )
    return stmt


async def overview(
    session: AsyncSession,
    *,
    start: datetime,
    end: datetime,
    program_id: str | None,
    department: str | None,
) -> Overview:
    rows = (await session.scalars(_referrals(start, end, program_id, department))).all()
    confirmed = [r for r in rows if r.confirmed_at is not None]
    hires = [r for r in confirmed if r.status == "hired"]
    in_progress = [
        r for r in confirmed if r.status in {"submitted", "in_review", "interviewing", "offer"}
    ]
    active_members = int(
        await session.scalar(
            select(func.count()).select_from(Member).where(Member.status == "active")
        )
        or 0
    )
    referring = len({r.referrer_member_id for r in rows})
    # a start date typed before the referral itself is a data-entry mistake, not a negative wait
    days = [
        elapsed
        for r in hires
        if r.hire_date and (elapsed := (r.hire_date - today_tehran(r.referred_at)).days) >= 0
    ]
    # money committed in the period: rewards approved in it, whenever the hire happened
    committed = select(func.coalesce(func.sum(Reward.amount_irr), 0)).where(
        Reward.status.in_(("approved", "exported", "paid")),
        Reward.approved_at >= start,
        Reward.approved_at < end,
    )
    if program_id:
        committed = committed.where(Reward.program_id == program_id)
    if department:
        referrals = (
            select(Referral.id)
            .join(ReferableJob, ReferableJob.id == Referral.job_id)
            .where(ReferableJob.department == department)
        )
        committed = committed.where(Reward.referral_id.in_(referrals))
    cost = int(await session.scalar(committed) or 0)
    total_hires = await total_hires_between(session, start, end)
    return Overview(
        referrals=len(rows),
        confirmed=len(confirmed),
        in_progress=len(in_progress),
        hires=len(hires),
        active_members=active_members,
        referring_members=referring,
        participation=fairness.ratio(referring, active_members),
        referral_share_of_hires=(len(hires) / total_hires if total_hires else None),
        median_days_to_hire=float(statistics.median(days)) if days else None,
        reward_cost=Money(amount=cost),
        cost_per_hire=Money(amount=cost // len(hires)) if hires and cost else None,
    )


async def _covered_stats(
    session: AsyncSession,
    start: datetime,
    end: datetime,
) -> list[HiringStat]:
    """Only complete Tehran calendar months can contribute an HR-entered total."""
    covered = []
    for stat in await session.scalars(select(HiringStat)):
        year, month = (int(x) for x in stat.period.split("-"))
        first, last = month_bounds(year, month)
        if start <= at_midnight(first) and at_midnight(last + timedelta(days=1)) <= end:
            covered.append(stat)
    return covered


async def total_hires_between(session: AsyncSession, start: datetime, end: datetime) -> int | None:
    """Kadr/Core totals are not mirrored here. Without a denominator the share is unknown."""
    return sum(s.total_hires for s in await _covered_stats(session, start, end)) or None


async def funnel(
    session: AsyncSession,
    *,
    start: datetime,
    end: datetime,
    program_id: str | None,
    job_id: str | None,
) -> Funnel:
    link_filter = []
    if job_id:
        link_filter.append(ShareLink.job_id == job_id)
    if program_id:
        link_filter.append(
            ShareLink.job_id.in_(
                select(ReferableJob.id).where(ReferableJob.program_id == program_id)
            )
        )
    events = dict(
        (
            await session.execute(
                select(LinkEvent.kind, func.count())
                .join(ShareLink, ShareLink.id == LinkEvent.link_id)
                .where(LinkEvent.at >= start, LinkEvent.at < end, *link_filter)
                .group_by(LinkEvent.kind)
            )
        ).all()
    )
    stmt = _referrals(start, end, program_id, None)
    if job_id:
        stmt = stmt.where(Referral.job_id == job_id)
    rows = (await session.scalars(stmt)).all()
    confirmed = [r for r in rows if r.confirmed_at]
    reached = {
        "in_review": {"in_review", "interviewing", "offer", "hired"},
        "interviewing": {"interviewing", "offer", "hired"},
        "hired": {"hired"},
    }
    by_mode: dict[str, int] = {}
    for r in confirmed:
        by_mode[r.mode] = by_mode.get(r.mode, 0) + 1
    return Funnel(
        steps=[
            FunnelStep(step="clicks", count=int(events.get("click", 0))),
            FunnelStep(step="form_starts", count=int(events.get("form_start", 0))),
            FunnelStep(step="referrals", count=len(rows)),
            FunnelStep(step="confirmed", count=len(confirmed)),
            *(
                FunnelStep(step=step, count=sum(1 for r in confirmed if r.status in statuses))
                for step, statuses in reached.items()
            ),
        ],
        by_mode=by_mode,
    )


async def members_report(session: AsyncSession, *, start: datetime, end: datetime) -> MembersReport:
    members = (await session.scalars(select(Member).where(Member.status == "active"))).all()
    by_department: dict[str, list[Member]] = {}
    for member in members:
        by_department.setdefault(member.department or "—", []).append(member)
    rows = (await session.scalars(_referrals(start, end, None, None))).all()
    member_department = {m.id: (m.department or "—") for m in members}
    out, hidden = [], 0
    for department, people in sorted(by_department.items()):
        if not fairness.visible(len(people)):
            hidden += 1
            continue
        mine = [r for r in rows if member_department.get(r.referrer_member_id) == department]
        out.append(
            DepartmentRow(
                department=department,
                members=len(people),
                referring_members=len({r.referrer_member_id for r in mine}),
                referrals=len(mine),
                hires=sum(1 for r in mine if r.status == "hired"),
            )
        )
    return MembersReport(rows=out, hidden_groups=hidden)


async def fairness_report(session: AsyncSession, *, start: datetime, end: datetime) -> Fairness:
    rows = [
        r
        for r in (await session.scalars(_referrals(start, end, None, None))).all()
        if r.confirmed_at
    ]
    jobs = {j.id: j for j in (await session.scalars(select(ReferableJob))).all()}
    referral_hires: dict[str, int] = {}
    for r in rows:
        if r.status == "hired":
            team = (jobs[r.job_id].department if r.job_id in jobs else None) or "—"
            referral_hires[team] = referral_hires.get(team, 0) + 1
    hires: dict[str, int] = {}
    for stat in await _covered_stats(session, start, end):
        for team, count in (stat.by_department or {}).items():
            hires[team] = hires.get(team, 0) + int(count)
    shares = fairness.team_shares(hires, referral_hires)
    per_referrer: dict[str, int] = {}
    for r in rows:
        per_referrer[r.referrer_member_id] = per_referrer.get(r.referrer_member_id, 0) + 1
    family = sum(1 for r in rows if (r.relationship or {}).get("kind") == "family")
    notes = []
    if not hires:
        notes.append("team_shares_need_hiring_stats")
    if any(s.warning for s in shares):
        notes.append("team_over_half_referrals")
    return Fairness(
        team_shares=[
            {
                "team": s.team,
                "hires": s.hires,
                "referral_hires": s.referral_hires,
                "share": round(s.share, 3),
                "warning": s.warning,
            }
            for s in shares
        ],
        family_share=fairness.ratio(family, len(rows)),
        top_decile_concentration=fairness.top_decile_concentration(list(per_referrer.values())),
        notes=notes,
    )


async def rewards_report(session: AsyncSession, *, start: datetime, end: datetime) -> RewardsReport:
    rows = (
        await session.execute(
            select(Reward.status, func.count(), func.coalesce(func.sum(Reward.amount_irr), 0))
            .where(Reward.created_at >= start, Reward.created_at < end)
            .group_by(Reward.status)
        )
    ).all()
    year_start = at_midnight(date(today_tehran().year, 1, 1))
    paid = int(
        await session.scalar(
            select(func.coalesce(func.sum(Reward.amount_irr), 0)).where(
                Reward.status == "paid", Reward.paid_at >= year_start
            )
        )
        or 0
    )
    hires = int(
        await session.scalar(
            select(func.count())
            .select_from(Referral)
            .where(
                Referral.status == "hired",
                Referral.referred_at >= start,
                Referral.referred_at < end,
            )
        )
        or 0
    )
    spent = sum(
        int(total) for status, _, total in rows if status in {"approved", "exported", "paid"}
    )
    due = int(
        await session.scalar(
            select(func.count())
            .select_from(Reward)
            .where(
                Reward.status == "pending_probation",
                Reward.eligible_at <= today_tehran() + timedelta(days=30),
            )
        )
        or 0
    )
    return RewardsReport(
        by_status={status: Money(amount=int(total)) for status, _, total in rows},
        counts={status: int(count) for status, count, _ in rows},
        paid_this_year=Money(amount=paid),
        cost_per_hire=Money(amount=spent // hires) if hires and spent else None,
        upcoming_due=due,
    )


async def channels_report(
    session: AsyncSession, *, start: datetime, end: datetime
) -> ChannelsReport:
    clicks: dict[str, int] = {}
    for channel, count in (
        await session.execute(
            select(LinkEvent.channel, func.count())
            .where(LinkEvent.kind == "click", LinkEvent.at >= start, LinkEvent.at < end)
            .group_by(LinkEvent.channel)
        )
    ).all():
        clicks[channel or "direct"] = clicks.get(channel or "direct", 0) + int(count)
    rows = (await session.scalars(_referrals(start, end, None, None))).all()
    channels = set(clicks) | {
        r.share_channel or ("direct" if r.mode == "link" else r.mode) for r in rows
    }
    out = []
    for channel in sorted(channels):
        mine = [
            r
            for r in rows
            if (r.share_channel or ("direct" if r.mode == "link" else r.mode)) == channel
        ]
        out.append(
            ChannelRow(
                channel=channel,
                clicks=int(clicks.get(channel, 0)),
                referrals=sum(1 for r in mine if r.confirmed_at),
                hires=sum(1 for r in mine if r.status == "hired"),
            )
        )
    return ChannelsReport(rows=out)


# --- monthly hiring numbers -----------------------------------------------------------------


def stat_out(stat: HiringStat) -> HiringStatOut:
    return HiringStatOut(
        period=stat.period,
        total_hires=stat.total_hires,
        by_department=stat.by_department,
        entered_by=stat.entered_by,
        entered_at=stat.entered_at,
    )


async def put_hiring_stat(
    session: AsyncSession, actor: Actor, period: str, data: HiringStatIn
) -> HiringStat:
    if sum(data.by_department.values()) > data.total_hires:
        raise Problem(
            422, "validation-error", "Invalid input", detail="departments exceed the total"
        )
    stat = await session.scalar(select(HiringStat).where(HiringStat.period == period))
    if stat is None:
        stat = HiringStat(
            id=new_id("hst"),
            tenant_id=actor.org_id,
            period=period,
            total_hires=0,
            entered_by=actor.user_id,
        )
        session.add(stat)
    stat.total_hires, stat.by_department = data.total_hires, dict(data.by_department)
    stat.entered_by, stat.entered_at = actor.user_id, now()
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="hiring_stats.put",
        target=period,
    )
    return stat


async def hiring_stats_reminder(session: AsyncSession) -> int:
    """First day of each Jalali month: remind organisations without an ATS that reports hires."""
    today = today_tehran()
    if files.period_of(today) == files.period_of(today - timedelta(days=1)):
        return 0
    previous = files.period_of(today - timedelta(days=1))
    sent = 0
    for settings in (await session.scalars(select(OrgSettings))).all():
        has_ats = await session.scalar(
            select(func.count())
            .select_from(AtsConnection)
            .where(
                AtsConnection.tenant_id == settings.tenant_id,
                AtsConnection.kind.in_(("kadr", "core")),
            )
        )
        entered = await session.scalar(
            select(func.count())
            .select_from(HiringStat)
            .where(HiringStat.tenant_id == settings.tenant_id, HiringStat.period == previous)
        )
        if has_ats or entered:
            continue
        queue(
            session,
            tenant_id=settings.tenant_id,
            template="moaref.hiring_stats_reminder",
            recipient="role",
            ref="org:hr",
            channels=["email"],
            data={"period": previous},
            key=f"hiring_stats:{settings.tenant_id}:{previous}",
        )
        sent += 1
    return sent
