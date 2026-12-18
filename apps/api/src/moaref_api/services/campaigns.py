"""Campaigns (product doc §3 "campaigns"): a window, jobs and a multiplier or bonus.

Overlapping campaigns never add up: for each referral the one that pays most wins, judged at the
moment of the referral. Announcing always previews the audience first and needs ``confirm``.
"""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import Member, ShareLink
from moaref_api.models.program import Campaign, Program, ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.schemas.jobs import (
    AnnounceOut,
    CampaignIn,
    CampaignOut,
    CampaignPatch,
    CampaignStats,
)
from moaref_api.services.common import changes, count_of, get_or_404, money, now
from moaref_api.services.notify import member_channels, queue
from moaref_api.services.programs import reward_warning

ANNOUNCE_EVERY = timedelta(hours=24)
REMINDER_BEFORE_END = timedelta(hours=48)


def status_for(campaign: Campaign) -> str:
    if campaign.status in {"cancelled", "ended"}:
        return campaign.status
    current = now()
    if current >= campaign.ends_at:
        return "ended"
    return "active" if current >= campaign.starts_at else "scheduled"


async def overlaps(session: AsyncSession, campaign: Campaign) -> list[str]:
    others = (
        await session.scalars(
            select(Campaign).where(
                Campaign.program_id == campaign.program_id,
                Campaign.id != campaign.id,
                Campaign.status.in_(("scheduled", "active")),
                Campaign.starts_at < campaign.ends_at,
                Campaign.ends_at > campaign.starts_at,
            )
        )
    ).all()
    jobs = set(campaign.job_ids)
    return sorted(c.id for c in others if jobs & set(c.job_ids))


async def campaign_out(session: AsyncSession, campaign: Campaign) -> CampaignOut:
    return CampaignOut(
        id=campaign.id,
        program_id=campaign.program_id,
        name=campaign.name,
        job_ids=list(campaign.job_ids),
        multiplier=str(campaign.multiplier) if campaign.multiplier is not None else None,
        bonus=money(campaign.bonus_irr),
        starts_at=campaign.starts_at,
        ends_at=campaign.ends_at,
        announcement=campaign.announcement,
        channels=list(campaign.channels),
        status=status_for(campaign),
        announced_at=campaign.announced_at,
        ended_reason=campaign.ended_reason,
        version=campaign.version,
        created_at=campaign.created_at,
        overlaps=await overlaps(session, campaign),
        bonus_warning=reward_warning(campaign.bonus_irr),
    )


async def _check_jobs(session: AsyncSession, program_id: str, job_ids: list[str]) -> None:
    found = set(
        (
            await session.scalars(
                select(ReferableJob.id).where(
                    ReferableJob.id.in_(job_ids), ReferableJob.program_id == program_id
                )
            )
        ).all()
    )
    missing = sorted(set(job_ids) - found)
    if missing:
        raise Problem(
            422, "validation-error", "Invalid input", detail="jobs not in program", job_ids=missing
        )


def active_window() -> ColumnElement[bool]:
    """Members see the current window even if the periodic status update is late."""
    current = now()
    return and_(
        Campaign.status.in_(("scheduled", "active")),
        Campaign.starts_at <= current,
        Campaign.ends_at > current,
    )


async def _reserve_window(
    session: AsyncSession,
    platform: Platform,
    tenant: str,
    start: datetime,
    end: datetime,
    *,
    editing: str | None = None,
) -> None:
    """Limit simultaneous campaigns, including windows scheduled for the future."""
    cap = (await platform.entitlements(tenant)).limit("active_campaigns")
    if cap < 0:
        return
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:what, 0))"),
        {"what": f"moaref-active_campaigns:{tenant}"},
    )
    start = max(start, now())
    if end <= start:
        return
    stmt = select(Campaign.starts_at, Campaign.ends_at).where(
        Campaign.tenant_id == tenant,
        Campaign.status.in_(("scheduled", "active")),
        Campaign.starts_at < end,
        Campaign.ends_at > start,
    )
    if editing:
        stmt = stmt.where(Campaign.id != editing)
    # Endpoints at the same time release a seat before the next campaign starts.
    events = [(start, 1)]
    for begin, finish in await session.execute(stmt):
        events.extend(((max(start, begin), 1), (min(end, finish), -1)))
    active = 0
    for _, delta in sorted(events):
        active += delta
        if active > cap:
            raise Problem(
                403,
                "plan-limit-reached",
                "Plan limit reached",
                limit="active_campaigns",
                allowed=cap,
            )


async def create(
    session: AsyncSession, platform: Platform, actor: Actor, data: CampaignIn
) -> Campaign:
    await get_or_404(session, Program, data.program_id)
    await _check_jobs(session, data.program_id, data.job_ids)
    if data.ends_at <= now():
        raise Problem(422, "validation-error", "Invalid input", detail="campaign already over")
    await _reserve_window(session, platform, actor.org_id, data.starts_at, data.ends_at)
    campaign = Campaign(
        id=new_id("cmp"),
        tenant_id=actor.org_id,
        program_id=data.program_id,
        name=data.name.strip(),
        job_ids=list(dict.fromkeys(data.job_ids)),
        multiplier=data.multiplier,
        bonus_irr=data.bonus.amount if data.bonus else None,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        announcement=data.announcement,
        channels=list(data.channels),
    )
    campaign.status = status_for(campaign)
    session.add(campaign)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="campaign.create",
        target=campaign.id,
    )
    await session.flush()
    return campaign


async def update(
    session: AsyncSession,
    platform: Platform,
    actor: Actor,
    campaign: Campaign,
    patch: CampaignPatch,
) -> Campaign:
    state = status_for(campaign)
    values = changes(patch, frozenset({"multiplier", "bonus", "announcement"}))
    if state in {"ended", "cancelled"}:
        raise Problem(409, "invalid-transition", "The campaign is over")
    if state == "active" and set(values) - {"ends_at", "announcement", "name", "channels"}:
        raise Problem(
            409,
            "invalid-transition",
            "Only the end, name and text of a running campaign can change",
        )
    if "job_ids" in values:
        await _check_jobs(session, campaign.program_id, values["job_ids"])
    start = values.get("starts_at", campaign.starts_at)
    end = values.get("ends_at", campaign.ends_at)
    if end <= start:
        raise Problem(
            422, "validation-error", "Invalid input", detail="ends_at must be after starts_at"
        )
    if start < campaign.starts_at or end > campaign.ends_at:
        await _reserve_window(session, platform, actor.org_id, start, end, editing=campaign.id)
    if "multiplier" in values or "bonus" in values:
        multiplier = values.get(
            "multiplier", campaign.multiplier if "bonus" not in values else None
        )
        bonus = patch.bonus.amount if patch.bonus else None
        if (multiplier is None) == (bonus is None):
            raise Problem(
                422,
                "validation-error",
                "Invalid input",
                detail="set exactly one of multiplier or bonus",
            )
        campaign.multiplier, campaign.bonus_irr = multiplier, bonus
    for field in ("name", "job_ids", "starts_at", "ends_at", "announcement", "channels"):
        if field in values:
            setattr(campaign, field, values[field])
    campaign.status = status_for(campaign)
    campaign.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="campaign.update",
        target=campaign.id,
        details={"fields": sorted(values)},
    )
    return campaign


async def end_early(
    session: AsyncSession, actor: Actor, campaign: Campaign, reason: str
) -> Campaign:
    if status_for(campaign) not in {"scheduled", "active"}:
        raise Problem(409, "invalid-transition", "The campaign is over")
    if status_for(campaign) == "scheduled":
        campaign.status = "cancelled"
    else:
        campaign.status, campaign.ends_at = "ended", now()
    campaign.ended_reason = reason
    campaign.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="campaign.end",
        target=campaign.id,
    )
    return campaign


async def delete(session: AsyncSession, actor: Actor, campaign: Campaign) -> None:
    if status_for(campaign) != "scheduled":
        raise Problem(409, "invalid-transition", "Only scheduled campaigns can be deleted")
    await session.delete(campaign)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="campaign.delete",
        target=campaign.id,
    )


async def audience(session: AsyncSession, campaign: Campaign) -> list[Member]:
    program = await get_or_404(session, Program, campaign.program_id)
    members = (await session.scalars(select(Member).where(Member.status == "active"))).all()
    scope = program.eligible_scope or {"all": True}
    if scope.get("all", True):
        return list(members)
    departments = {d.casefold() for d in scope.get("departments", [])}
    return [m for m in members if (m.department or "").casefold() in departments]


async def announce(
    session: AsyncSession, actor: Actor, campaign: Campaign, confirm: bool
) -> AnnounceOut:
    if status_for(campaign) not in {"scheduled", "active"}:
        raise Problem(409, "invalid-transition", "The campaign is over")
    recipients = await audience(session, campaign)
    if campaign.announced_at and now() - campaign.announced_at < ANNOUNCE_EVERY:
        return AnnounceOut(
            recipients=len(recipients),
            sent=False,
            next_allowed_at=campaign.announced_at + ANNOUNCE_EVERY,
        )
    if not confirm:
        return AnnounceOut(recipients=len(recipients), sent=False)
    for member in recipients:
        queue(
            session,
            tenant_id=actor.org_id,
            template="moaref.campaign_started",
            recipient="member",
            ref=member.id,
            channels=member_channels(member.channel_links, list(campaign.channels)),
            data={"campaign_id": campaign.id},
            key=f"campaign:{campaign.id}:{member.id}:{now().date()}",
        )
    campaign.announced_at = now()
    campaign.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="campaign.announce",
        target=campaign.id,
        details={"recipients": len(recipients)},
    )
    return AnnounceOut(recipients=len(recipients), sent=True)


async def tick(session: AsyncSession) -> int:
    """Every minute: move campaigns between states and send the single 48-hour reminder to
    members in scope who have not made a link in the campaign yet (system session)."""
    changed = 0
    for campaign in (
        await session.scalars(
            select(Campaign)
            .where(Campaign.status.in_(("scheduled", "active")))
            .with_for_update(skip_locked=True)
        )
    ).all():
        state = status_for(campaign)
        if state != campaign.status:
            campaign.status = state
            changed += 1
        if (
            state == "active"
            and campaign.announced_at
            and campaign.reminder_sent_at is None
            and campaign.ends_at - now() <= REMINDER_BEFORE_END
        ):
            linked = set(
                (
                    await session.scalars(
                        select(ShareLink.member_id).where(ShareLink.campaign_id == campaign.id)
                    )
                ).all()
            )
            for member in await audience(session, campaign):
                if member.id in linked:
                    continue
                queue(
                    session,
                    tenant_id=campaign.tenant_id,
                    template="moaref.campaign_ending",
                    recipient="member",
                    ref=member.id,
                    channels=member_channels(member.channel_links, ["bale", "telegram", "push"]),
                    data={"campaign_id": campaign.id},
                    key=f"campaign_end:{campaign.id}:{member.id}",
                )
            campaign.reminder_sent_at = now()
            changed += 1
    return changed


async def stats(session: AsyncSession, campaign: Campaign) -> CampaignStats:
    """Links, referrals and hires in the window against the average of the 8 weeks before."""
    start, end = campaign.starts_at, min(campaign.ends_at, now())
    weeks = max((end - start).total_seconds() / (7 * 24 * 3600), 1 / 7)
    base_start = start - timedelta(weeks=8)
    jobs = list(campaign.job_ids)

    async def counts(lo: object, hi: object) -> tuple[int, int, int]:
        links = await session.scalar(
            count_of(
                ShareLink,
                ShareLink.job_id.in_(jobs),
                ShareLink.created_at >= lo,
                ShareLink.created_at < hi,
            )
        )
        refs = await session.scalar(
            count_of(
                Referral,
                Referral.job_id.in_(jobs),
                Referral.confirmed_at.is_not(None),
                Referral.referred_at >= lo,
                Referral.referred_at < hi,
            )
        )
        hires = await session.scalar(
            count_of(
                Referral,
                Referral.job_id.in_(jobs),
                Referral.status == "hired",
                Referral.referred_at >= lo,
                Referral.referred_at < hi,
            )
        )
        return int(links or 0), int(refs or 0), int(hires or 0)

    links, refs, hires = await counts(start, end)
    b_links, b_refs, b_hires = await counts(base_start, start)
    extra = await session.scalar(
        select(
            func.sum(
                Reward.amount_irr
                - func.cast(Reward.amount_snapshot["base_irr"].astext, Reward.amount_irr.type)
            )
        ).where(Reward.campaign_id == campaign.id, Reward.status != "void")
    )
    return CampaignStats(
        campaign_id=campaign.id,
        links=links,
        referrals=refs,
        hires=hires,
        baseline_links_per_week=round(b_links / 8, 2),
        baseline_referrals_per_week=round(b_refs / 8, 2),
        baseline_hires_per_week=round(b_hires / 8, 2),
        weeks=round(weeks, 2),
        extra_reward_per_hire=money(int(extra) // hires) if extra and hires else None,
    )
