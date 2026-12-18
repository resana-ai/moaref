"""What a referrer does in the portal, the bots and MCP (product doc §3 "bot and employee portal").

A referrer sees their own links (aggregate numbers, never who opened them), their referrals as a
coarse status — and only if the candidate allowed it — their rewards and points. Never a
résumé, a contact, an offer or a rejection reason.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Any
from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import links as link_rules
from moaref_api.domain import referrals as rules
from moaref_api.domain.search import matches
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import BotConnection, ChannelLinkToken, LinkEvent, Member, ShareLink
from moaref_api.models.program import Campaign, Program, ReferableJob, TermsAcceptance
from moaref_api.models.referral import Appeal, DuplicateDecision, Referral, ReferralStatusChange
from moaref_api.models.reward import LeaderboardEntry, PointsEntry, Reward, RewardEvent
from moaref_api.pagination import paginate
from moaref_api.platform import Platform
from moaref_api.ratelimit import Counters
from moaref_api.schemas.me import (
    CampaignBrief,
    CardOut,
    ChannelLinkOut,
    LinkBrief,
    LinkStats,
    MemberSelf,
    MyJobOut,
    MyReward,
    MyRewardsOut,
    PointsRow,
    Preferences,
    ProgramMembership,
    RewardReceipt,
    ShareLinkIn,
    ShareLinkOut,
)
from moaref_api.schemas.referrals import JobRef, MyAppeal, MyReferralOut
from moaref_api.schemas.rewards import LeaderboardOut, LeaderboardRow
from moaref_api.services import intake
from moaref_api.services import programs as program_service
from moaref_api.services import rewards as reward_service
from moaref_api.services.appeals import APPEAL_DAYS, review_target
from moaref_api.services.common import (
    get_or_404,
    money,
    now,
    org_settings,
    start_of_day_tehran,
    today_tehran,
    unseal_text,
)
from moaref_api.services.members import in_scope
from moaref_api.settings import get_settings
from moaref_common.crypto import token_hash
from moaref_common.money import Money

CHANNEL_LINK_MINUTES = 15


# --- overview, terms and preferences ----------------------------------------------------------


def member_self(member: Member) -> MemberSelf:
    return MemberSelf(
        id=member.id,
        name=member.name,
        department=member.department,
        employee_code=member.employee_code,
        status=member.status,
        joined_at=member.joined_at,
    )


def preferences(member: Member) -> Preferences:
    return Preferences(
        show_name_on_links=member.show_name_on_links,
        leaderboard_opt_in=member.leaderboard_opt_in,
        channels=list(member.channels),
        language=member.language,
    )


async def memberships(session: AsyncSession, member: Member) -> list[ProgramMembership]:
    programs = (
        await session.scalars(
            select(Program)
            .where(Program.status.in_(("active", "paused")))
            .order_by(Program.created_at)
        )
    ).all()
    out = []
    for program in programs:
        if not in_scope(program, member):
            continue
        accepted = await program_service.accepted_current(session, member.id, program)
        out.append(
            ProgramMembership(
                id=program.id,
                name=program.name,
                status=program.status,
                terms_version=program.terms_version,
                accepted=accepted,
                terms_url=(
                    f"/terms/{program.id}/{program.terms_version}"
                    if program.terms_version
                    else None
                ),
                leaderboard_enabled=program.leaderboard_enabled,
                direct_referral_enabled=program.direct_referral_enabled,
            )
        )
    return out


async def direct_remaining(session: AsyncSession, counters: Counters, member: Member) -> int:
    settings = await org_settings(session, member.tenant_id)
    used = await counters.get(
        f"direct:{member.tenant_id}:{member.id}:{start_of_day_tehran().date()}"
    )
    return max(settings.daily_direct_limit - used, 0)


async def accept_terms(
    session: AsyncSession, member: Member, program_id: str, version: int, *, channel: str = "web"
) -> TermsAcceptance:
    program = await get_or_404(session, Program, program_id)
    if not in_scope(program, member):
        raise Problem(404, "not-found", "Not found")
    if version != program.terms_version:
        raise Problem(
            409, "conflict", "Accept the current version", current_version=program.terms_version
        )
    existing = await session.scalar(
        select(TermsAcceptance).where(
            TermsAcceptance.member_id == member.id,
            TermsAcceptance.program_id == program.id,
            TermsAcceptance.version == version,
        )
    )
    if existing is not None:
        return existing
    acceptance = TermsAcceptance(
        id=new_id("tac"),
        tenant_id=member.tenant_id,
        member_id=member.id,
        program_id=program.id,
        version=version,
        channel=channel,
    )
    session.add(acceptance)
    audit(
        session,
        tenant_id=member.tenant_id,
        actor=member.resana_user_id or member.id,
        action="terms.accept",
        target=program.id,
        details={"version": version, "channel": channel},
    )
    return acceptance


def set_preferences(member: Member, data: Preferences) -> Member:
    member.show_name_on_links = data.show_name_on_links
    member.leaderboard_opt_in = data.leaderboard_opt_in
    member.channels = list(data.channels)
    member.language = data.language
    member.version += 1
    return member


# --- jobs and links ---------------------------------------------------------------------------


def link_url(code: str, channel: str | None = None) -> str:
    base = f"{get_settings().share_origin}/r/{code}"
    return f"{base}?s={channel}" if channel else base


def share_intents(text: str, url: str) -> dict[str, str]:
    """Share buttons; the ``s`` parameter only counts the channel, it identifies no one."""
    message = quote(text)
    return {
        "bale": f"https://ble.ir/share/url?url={quote(url + '?s=bale')}&text={message}",
        "telegram": f"https://t.me/share/url?url={quote(url + '?s=telegram')}&text={message}",
        "whatsapp": f"https://wa.me/?text={quote(text.replace(url, url + '?s=whatsapp'))}",
        "linkedin": "https://www.linkedin.com/sharing/share-offsite/?url="
        + quote(url + "?s=linkedin", safe=""),
        "copy": text,
    }


async def company_name(platform: Platform, session: AsyncSession, tenant_id: str) -> str:
    settings = await org_settings(session, tenant_id)
    return str((await intake.company(platform, settings, tenant_id))["name"])


async def link_out(
    session: AsyncSession,
    platform: Platform,
    link: ShareLink,
    job: ReferableJob,
    *,
    with_stats: bool = False,
) -> ShareLinkOut:
    url = link_url(link.code)
    text = link_rules.share_text(
        job_title=job.title, company=await company_name(platform, session, link.tenant_id), url=url
    )
    origin = get_settings().share_origin
    return ShareLinkOut(
        id=link.id,
        job_id=job.id,
        job_title=job.title,
        campaign_id=link.campaign_id,
        code=link.code,
        url=url,
        card_urls={
            "square": f"{origin}/c/{link.id}/square.png?v={link.card_template_version}",
            "story": f"{origin}/c/{link.id}/story.png?v={link.card_template_version}",
        },
        qr_url=f"{origin}/q/{link.code}.svg",
        share_text_fa=text,
        share_intents=share_intents(text, url),
        show_name=link.show_name,
        revoked_at=link.revoked_at,
        created_at=link.created_at,
        stats=await link_stats(session, link) if with_stats else None,
    )


async def link_stats(session: AsyncSession, link: ShareLink) -> LinkStats:
    """Aggregates only: the referrer never learns who opened the link."""
    counts = dict(
        (
            await session.execute(
                select(LinkEvent.kind, func.count())
                .where(LinkEvent.link_id == link.id)
                .group_by(LinkEvent.kind)
            )
        ).all()
    )
    unique = await session.scalar(
        select(func.count(func.distinct(LinkEvent.visitor_hash))).where(
            LinkEvent.link_id == link.id, LinkEvent.kind == "click"
        )
    )
    channels: dict[str, int] = {}
    for channel, count in (
        await session.execute(
            select(LinkEvent.channel, func.count())
            .where(LinkEvent.link_id == link.id, LinkEvent.kind == "click")
            .group_by(LinkEvent.channel)
        )
    ).all():
        channels[channel or "direct"] = channels.get(channel or "direct", 0) + int(count)
    referrals = await session.scalar(
        select(func.count())
        .select_from(Referral)
        .where(Referral.link_id == link.id, Referral.confirmed_at.is_not(None))
    )
    hires = await session.scalar(
        select(func.count())
        .select_from(Referral)
        .where(Referral.link_id == link.id, Referral.status == "hired")
    )
    return LinkStats(
        clicks=int(counts.get("click", 0)),
        unique_visitors=int(unique or 0),
        form_starts=int(counts.get("form_start", 0)),
        referrals=int(referrals or 0),
        hires=int(hires or 0),
        by_channel=channels,
    )


async def active_campaign(session: AsyncSession, job: ReferableJob) -> Campaign | None:
    _, snapshot = await program_service.compute_reward(session, job, now())
    if snapshot is None or snapshot.campaign_id is None:
        return None
    return await session.get(Campaign, snapshot.campaign_id)


async def get_or_create_link(
    session: AsyncSession, platform: Platform, member: Member, data: ShareLinkIn
) -> tuple[ShareLink, ReferableJob, bool]:
    """One active link per (member, job, campaign); asking again returns the same link."""
    job = await get_or_404(session, ReferableJob, data.job_id)
    await intake.ensure_can_refer(session, member, job, direct=False)
    campaign_id = data.campaign_id
    if campaign_id is None:
        campaign = await active_campaign(session, job)
        campaign_id = campaign.id if campaign else None
    elif (
        campaign := await session.get(Campaign, campaign_id)
    ) is None or job.id not in campaign.job_ids:
        raise Problem(422, "validation-error", "Invalid input", detail="campaign_id")
    stmt = select(ShareLink).where(
        ShareLink.member_id == member.id,
        ShareLink.job_id == job.id,
        ShareLink.revoked_at.is_(None),
        ShareLink.campaign_id.is_(None)
        if campaign_id is None
        else ShareLink.campaign_id == campaign_id,
    )
    existing = await session.scalar(stmt)
    if existing is not None:
        return existing, job, False
    for _ in range(5):
        link = ShareLink(
            id=new_id("lnk"),
            tenant_id=member.tenant_id,
            member_id=member.id,
            job_id=job.id,
            campaign_id=campaign_id,
            code=link_rules.new_code(),
            show_name=member.show_name_on_links if data.show_name is None else data.show_name,
            created_at=now(),
        )
        try:
            async with session.begin_nested():
                session.add(link)
                await session.flush()
        except IntegrityError:
            existing = await session.scalar(stmt)
            if existing is not None:  # a concurrent request made it first
                return existing, job, False
            continue  # code collision: draw again
        audit(
            session,
            tenant_id=member.tenant_id,
            actor=member.resana_user_id or member.id,
            action="link.create",
            target=link.id,
            details={"job_id": job.id},
        )
        return link, job, True
    raise Problem(503, "upstream-unavailable", "Try again")


async def revoke_link(
    session: AsyncSession, link: ShareLink, *, by: str, actor_id: str
) -> ShareLink:
    """Revoking never touches referrals already made through the link."""
    if link.revoked_at is None:
        link.revoked_at, link.revoked_by = now(), by
        audit(
            session,
            tenant_id=link.tenant_id,
            actor=actor_id,
            action="link.revoke",
            target=link.id,
            details={"by": by},
        )
    return link


async def own_link(session: AsyncSession, member: Member, link_id: str) -> ShareLink:
    link = await get_or_404(session, ShareLink, link_id)
    if link.member_id != member.id:
        raise Problem(404, "not-found", "Not found")
    return link


async def card(session: AsyncSession, platform: Platform, link: ShareLink) -> CardOut:
    job = await get_or_404(session, ReferableJob, link.job_id)
    out = await link_out(session, platform, link, job)
    return CardOut(
        square_url=out.card_urls["square"],
        story_url=out.card_urls["story"],
        qr_url=out.qr_url,
        share_text_fa=out.share_text_fa,
    )


async def jobs(
    session: AsyncSession,
    member: Member,
    *,
    query: str | None = None,
    department: str | None = None,
    city: str | None = None,
    campaign_only: bool = False,
    limit: int = 20,
    cursor: str | None = None,
) -> tuple[list[MyJobOut], str | None]:
    """Open jobs of the programs the member belongs to, with today's reward and campaign."""
    programs = [
        p
        for p in (await session.scalars(select(Program).where(Program.status == "active"))).all()
        if in_scope(p, member)
    ]
    if not programs:
        return [], None
    stmt = (
        select(ReferableJob)
        .where(ReferableJob.status == "open", ReferableJob.program_id.in_([p.id for p in programs]))
        .order_by(ReferableJob.created_at.desc(), ReferableJob.id.desc())
    )
    rows = list((await session.scalars(stmt)).all())
    if query:
        rows = [j for j in rows if matches(query, j.search or j.title)]
    if department:
        rows = [j for j in rows if matches(department, j.department or "")]
    if city:
        rows = [j for j in rows if matches(city, j.city or "")]
    start = 0
    if cursor:
        try:
            start = max(int(cursor), 0)
        except ValueError as exc:
            raise Problem(400, "invalid-cursor", "Invalid cursor") from exc
    # Compute rewards only for the page we will send. Campaign filtering needs
    # the reward snapshot before it can decide which rows belong on that page.
    more = None
    if not campaign_only:
        more = str(start + limit) if start + limit < len(rows) else None
        rows = rows[start : start + limit]
    if not rows:
        return [], None
    links = {
        link.job_id: link
        for link in (
            await session.scalars(
                select(ShareLink).where(
                    ShareLink.member_id == member.id,
                    ShareLink.revoked_at.is_(None),
                    ShareLink.job_id.in_([job.id for job in rows]),
                )
            )
        ).all()
    }
    out: list[MyJobOut] = []
    for job in rows:
        _, snapshot = await program_service.compute_reward(session, job, now())
        campaign = (
            await session.get(Campaign, snapshot.campaign_id)
            if snapshot and snapshot.campaign_id
            else None
        )
        if campaign_only and campaign is None:
            continue
        link = links.get(job.id)
        out.append(
            MyJobOut(
                job_id=job.id,
                program_id=job.program_id,
                title=job.title,
                department=job.department,
                city=job.city,
                remote=job.remote,
                employment_type=job.employment_type,
                summary=job.summary,
                details_url=job.details_url,
                reward=money(snapshot.amount_irr) if snapshot else None,
                campaign=(
                    CampaignBrief(
                        id=campaign.id,
                        name=campaign.name,
                        ends_at=campaign.ends_at,
                        multiplier=str(campaign.multiplier)
                        if campaign.multiplier is not None
                        else None,
                        bonus=money(campaign.bonus_irr),
                    )
                    if campaign
                    else None
                ),
                my_link=LinkBrief(id=link.id, url=link_url(link.code), code=link.code)
                if link
                else None,
            )
        )
    if not campaign_only:
        return out, more
    page = out[start : start + limit]
    next_cursor = str(start + limit) if start + limit < len(out) else None
    return page, next_cursor


# --- my referrals -----------------------------------------------------------------------------


def _coarse(referral: Referral) -> rules.Coarse:
    return rules.referrer_view(rules.Status(referral.status), referral.referrer_can_see_status)


async def my_referral(
    session: AsyncSession, referral: Referral, *, with_timeline: bool
) -> MyReferralOut:
    job = await session.get(ReferableJob, referral.job_id)
    reward = await session.scalar(
        select(Reward).where(
            Reward.referral_id == referral.id, Reward.member_id == referral.referrer_member_id
        )
    )
    points = await session.scalar(
        select(func.coalesce(func.sum(PointsEntry.points), 0)).where(
            PointsEntry.referral_id == referral.id,
            PointsEntry.member_id == referral.referrer_member_id,
        )
    )
    timeline: list[dict[str, Any]] = []
    if with_timeline:
        changes = (
            await session.scalars(
                select(ReferralStatusChange)
                .where(
                    ReferralStatusChange.referral_id == referral.id,
                    ReferralStatusChange.undone.is_(False),
                )
                .order_by(ReferralStatusChange.at)
            )
        ).all()
        last = None
        for change in changes:
            coarse = rules.referrer_view(
                rules.Status(change.to_status), referral.referrer_can_see_status
            )
            if coarse in {rules.Coarse.HIDDEN} or coarse == last:
                continue
            if change.source == "hr" and not change.notified:
                continue  # HR may still undo it
            timeline.append({"coarse_status": coarse.value, "at": change.at})
            last = coarse
    can_appeal: list[str] = []
    appeals = (
        await session.scalars(
            select(Appeal)
            .where(
                Appeal.member_id == referral.referrer_member_id,
                (Appeal.referral_id == referral.id)
                | (Appeal.reward_id == (reward.id if reward else "")),
            )
            .order_by(Appeal.created_at.desc())
        )
    ).all()
    used = {a.decision_ref for a in appeals}
    cutoff = now() - timedelta(days=APPEAL_DAYS)
    if referral.credit != rules.Credit.PRIMARY.value:
        decision = await session.scalar(
            select(DuplicateDecision)
            .where(
                DuplicateDecision.referral_id == referral.id,
                DuplicateDecision.outcome != "suggested",
            )
            .order_by(DuplicateDecision.created_at.desc(), DuplicateDecision.id.desc())
            .limit(1)
        )
        if decision and decision.created_at >= cutoff and f"credit:{decision.id}" not in used:
            can_appeal.append("credit")
    elif reward is not None:
        if await _rejections(session, [reward]):
            can_appeal.append("reward_rejection")
        if (
            reward.status not in {"paid", "void"}
            and reward.updated_at >= cutoff
            and f"amount:{reward.id}:{reward.amount_irr}" not in used
        ):
            can_appeal.append("reward_amount")
    return MyReferralOut(
        id=referral.id,
        job=JobRef(id=referral.job_id, title=job.title if job else ""),
        candidate_display_name=referral.candidate_display,
        mode=referral.mode,
        coarse_status=_coarse(referral).value,
        relationship=(referral.relationship or {}).get("kind"),
        needs_relationship=referral.mode == "link"
        and not (referral.relationship or {}).get("kind"),
        credit=referral.credit,
        reward=(
            {"id": reward.id, "status": reward.status, "amount": Money(amount=reward.amount_irr)}
            if reward is not None and referral.credit == rules.Credit.PRIMARY.value
            else None
        ),
        points=int(points or 0),
        referred_at=referral.referred_at,
        timeline=timeline,
        can_cancel=referral.status == rules.Status.PENDING_CANDIDATE.value
        and referral.mode != "link",
        can_appeal=can_appeal,
        appeals=[
            MyAppeal(
                id=appeal.id,
                subject=appeal.subject,
                status=appeal.status,
                created_at=appeal.created_at,
                review_due_on=review_target(appeal),
                decided_at=appeal.decided_at,
                reason=appeal.reason,
                body=appeal.body,
                supporting_info=unseal_text(appeal.tenant_id, appeal.supporting_info_enc),
            )
            for appeal in appeals
        ]
        if with_timeline
        else [],
    )


async def my_referrals(
    session: AsyncSession,
    member: Member,
    *,
    coarse: str | None,
    job_id: str | None,
    limit: int,
    cursor: str | None,
) -> tuple[list[MyReferralOut], str | None]:
    stmt = select(Referral).where(Referral.referrer_member_id == member.id)
    if job_id:
        stmt = stmt.where(Referral.job_id == job_id)
    if coarse:
        statuses = [s.value for s in rules.Status if rules.coarse_status(s).value == coarse]
        stmt = stmt.where(Referral.status.in_(statuses))
    rows, next_cursor = await paginate(
        session, stmt, created_at=Referral.created_at, id_=Referral.id, limit=limit, cursor=cursor
    )
    return [await my_referral(session, r, with_timeline=False) for r in rows], next_cursor


async def own_referral(
    session: AsyncSession, member: Member, referral_id: str, *, lock: bool = False
) -> Referral:
    referral = await get_or_404(session, Referral, referral_id, lock=lock)
    if referral.referrer_member_id != member.id:
        raise Problem(404, "not-found", "Not found")
    return referral


async def declare_relationship(
    session: AsyncSession, member: Member, referral: Referral, kind: str, note: str | None
) -> Referral:
    """For link referrals the referrer declares the relationship after the candidate applies."""
    if referral.status in rules.UNCONFIRMED:
        raise Problem(409, "conflict", "The candidate has not confirmed yet")
    current = referral.relationship or {}
    referral.relationship = {
        **current,
        "kind": kind,
        "note": note,
        "declared_at": now().isoformat(),
        "candidate_flagged": bool(current.get("candidate_flagged")),
    }
    referral.version += 1
    job = await get_or_404(session, ReferableJob, referral.job_id)
    program = await get_or_404(session, Program, referral.program_id)
    await intake.refresh_conflict(session, referral, job, member, program)
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is not None:
        await reward_service.refresh_hold(session, reward, referral)
    return referral


# --- rewards, points and the leaderboard -----------------------------------------------------


def reward_receipt(reward: Reward) -> RewardReceipt:
    snapshot = reward.amount_snapshot
    receipt = RewardReceipt(
        milestone="hr_date"
        if reward.eligibility_source == "hr_date"
        else "probation"
        if reward.eligible_at > reward.hire_date
        else "hire",
        base=money(snapshot.get("base_irr")),
        multiplier=snapshot.get("multiplier"),
        bonus=money(snapshot.get("bonus_irr")),
        calculated=money(snapshot.get("amount_irr")),
        blocker=None,
    )
    if reward.status in {"paid", "void"}:
        return receipt
    if reward.hold and reward.hold.get("active"):
        kind = reward.hold.get("kind")
        # Never expose the internal hold reason, employee status, or candidate flags.
        receipt.blocker = (
            "appeal"
            if kind == "open_appeal"
            else "relationship"
            if kind == "relationship_missing"
            else "review"
        )
    elif reward.attention:
        receipt.blocker = "review"
    elif reward.status == "pending_probation":
        receipt.blocker = "probation" if reward.eligible_at > today_tehran() else "confirmation"
    elif reward.status == "eligible":
        receipt.blocker = "approval"
    elif reward.status == "approved":
        receipt.blocker = "payroll"
    elif reward.status == "exported":
        receipt.blocker = "payment"
    return receipt


async def _rejections(session: AsyncSession, rewards: Sequence[Reward]) -> set[str]:
    """Ids with a recent rejection that has not yet been appealed."""
    rejected = {r.id: r for r in rewards if r.status == "rejected"}
    if not rejected:
        return set()
    events = {
        e.reward_id: e
        for e in await session.scalars(
            select(RewardEvent)
            .where(RewardEvent.reward_id.in_(rejected.keys()), RewardEvent.to_status == "rejected")
            .ext(distinct_on(RewardEvent.reward_id))
            .order_by(RewardEvent.reward_id, RewardEvent.at.desc(), RewardEvent.id.desc())
        )
    }
    cutoff = now() - timedelta(days=APPEAL_DAYS)
    refs = {}
    for key, reward in rejected.items():
        event = events.get(key)
        if (event.at if event else reward.updated_at) >= cutoff:
            refs[f"rejection:{event.id if event else key}"] = key
    used = set(
        await session.scalars(
            select(Appeal.decision_ref).where(Appeal.decision_ref.in_(refs.keys()))
        )
    )
    return {key for ref, key in refs.items() if ref not in used}


async def my_rewards(session: AsyncSession, member: Member) -> MyRewardsOut:
    rewards = (
        await session.scalars(
            select(Reward).where(Reward.member_id == member.id).order_by(Reward.created_at.desc())
        )
    ).all()
    job_titles = dict(
        (
            await session.execute(
                select(Referral.id, ReferableJob.title)
                .join(ReferableJob, ReferableJob.id == Referral.job_id)
                .where(
                    Referral.referrer_member_id == member.id,
                    Referral.id.in_([r.referral_id for r in rewards]),
                )
            )
        ).all()
    )
    can_appeal = await _rejections(session, rewards)
    entries = (
        await session.scalars(
            select(PointsEntry)
            .where(PointsEntry.member_id == member.id)
            .order_by(PointsEntry.at.desc())
            .limit(100)
        )
    ).all()
    total = await session.scalar(
        select(func.coalesce(func.sum(PointsEntry.points), 0)).where(
            PointsEntry.member_id == member.id
        )
    )
    totals: dict[str, int] = {}
    for reward in rewards:
        bucket = (
            "paid"
            if reward.status == "paid"
            else "pending"
            if reward.status not in {"void", "rejected"}
            else None
        )
        if bucket:
            totals[bucket] = totals.get(bucket, 0) + reward.amount_irr
    return MyRewardsOut(
        rewards=[
            MyReward(
                id=r.id,
                referral_id=r.referral_id,
                job_title=job_titles.get(r.referral_id),
                receipt=reward_receipt(r),
                can_appeal_rejection=r.id in can_appeal,
                status=r.status,
                amount=Money(amount=r.amount_irr),
                eligible_at=r.eligible_at,
                on_hold=bool(r.hold and r.hold.get("active")),
                paid_at=r.paid_at,
                reason=r.reason if r.status in {"rejected", "void"} else None,
            )
            for r in rewards
        ],
        points_total=int(total or 0),
        points=[
            PointsRow(
                reason=e.reason, points=e.points, referral_id=e.referral_id, note=e.note, at=e.at
            )
            for e in entries
        ],
        totals={k: Money(amount=v) for k, v in totals.items()},
    )


async def leaderboard(session: AsyncSession, member: Member | None, period: str) -> LeaderboardOut:
    """Only members who opted in, only points; never a candidate's name."""
    keys = reward_service.period_keys(today_tehran())
    key = keys.get(period, "all")
    rows = (
        await session.execute(
            select(LeaderboardEntry, Member)
            .join(Member, Member.id == LeaderboardEntry.member_id)
            .where(LeaderboardEntry.period == key)
            .order_by(LeaderboardEntry.rank, Member.name)
            .limit(50)
        )
    ).all()
    mine = None
    if member is not None:
        mine = await session.scalar(
            select(LeaderboardEntry).where(
                LeaderboardEntry.period == key, LeaderboardEntry.member_id == member.id
            )
        )
    my_points = 0
    if member is not None:
        my_points = int(
            await session.scalar(
                select(func.coalesce(func.sum(PointsEntry.points), 0)).where(
                    PointsEntry.member_id == member.id
                )
            )
            or 0
        )
    return LeaderboardOut(
        period=key,
        rows=[
            LeaderboardRow(
                rank=entry.rank,
                member_id=m.id,
                name=m.name,
                department=m.department,
                points=entry.points,
                me=member is not None and m.id == member.id,
            )
            for entry, m in rows
        ],
        my_rank=mine.rank if mine else None,
        my_points=mine.points if mine else my_points,
        opted_in=bool(member and member.leaderboard_opt_in),
    )


# --- bots ----------------------------------------------------------------------------------


DEEP_LINKS = {
    "bale": "https://ble.ir/{bot}?start={token}",
    "telegram": "https://t.me/{bot}?start={token}",
}


async def channel_link(session: AsyncSession, member: Member, channel: str) -> ChannelLinkOut:
    """``start=<token>`` deep link to the organisation's own bot (connected at Core); the token is
    single-use and lives 15 minutes."""
    raw = link_rules.new_token(24)
    expires = now() + timedelta(minutes=CHANNEL_LINK_MINUTES)
    session.add(
        ChannelLinkToken(
            id=new_id("clt"),
            tenant_id=member.tenant_id,
            member_id=member.id,
            channel=channel,
            token_hash=token_hash(raw),
            expires_at=expires,
        )
    )
    bot = await session.scalar(
        select(BotConnection).where(
            BotConnection.provider == channel, BotConnection.revoked_at.is_(None)
        )
    )
    if bot is None or not bot.bot_username:
        raise Problem(409, "bot-not-connected", "Your organisation has not connected this bot")
    deep = DEEP_LINKS[channel].format(bot=bot.bot_username, token=raw)
    return ChannelLinkOut(channel=channel, deep_link=deep, expires_at=expires)


def unlink_channel(member: Member, channel: str) -> Member:
    links = dict(member.channel_links)
    links.pop(channel, None)
    member.channel_links = links
    member.channels = [c for c in member.channels if c != channel]
    member.version += 1
    return member


def actor_member(actor: Actor) -> Member:
    if actor.member is None or actor.member.status != "active":
        raise Problem(403, "member-inactive", "Your membership is not active")
    return actor.member
