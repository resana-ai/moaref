"""Scheduled upkeep of invitations, stale referrals and usage metering (system sessions)."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.domain import referrals as rules
from moaref_api.models.member import InviteLink, Member, MemberInvitation
from moaref_api.models.program import OrgSettings
from moaref_api.models.referral import CandidateInvite, Referral
from moaref_api.platform import Platform
from moaref_api.services import intake
from moaref_api.services.common import now, today_tehran
from moaref_api.services.members import unusable_hash
from moaref_api.services.notify import member_channels, queue
from moaref_api.services.tombstones import open_tenant


async def expire_candidate_invites(session: AsyncSession) -> int:
    """Hourly: unconfirmed direct referrals older than 14 days → ``expired``, data erased."""
    rows = (
        await session.scalars(
            select(Referral)
            .join(CandidateInvite, CandidateInvite.referral_id == Referral.id)
            .where(Referral.status == "pending_candidate", CandidateInvite.expires_at <= now())
            .limit(1000)
            .with_for_update(of=Referral, skip_locked=True)
        )
    ).all()
    for referral in rows:
        intake.purge_candidate(referral)
        intake.record_status(session, referral, "expired", source="system", actor="system")
        invite = await session.get(CandidateInvite, referral.id)
        if invite is not None:
            invite.token_hash = unusable_hash()
        member = await session.get(Member, referral.referrer_member_id)
        if member is not None:
            queue(
                session,
                tenant_id=referral.tenant_id,
                template="moaref.referral_not_done",
                recipient="member",
                ref=member.id,
                channels=member_channels(member.channel_links),
                data={"referral_id": referral.id},
                key=f"not_done:{referral.id}",
            )
    return len(rows)


async def remind_candidates(session: AsyncSession) -> int:
    """The single reminder, 72 hours after the invitation (comms holds it past quiet hours)."""
    rows = (
        await session.scalars(
            select(CandidateInvite)
            .join(Referral, Referral.id == CandidateInvite.referral_id)
            .where(
                Referral.status == "pending_candidate",
                CandidateInvite.reminder_sent_at.is_(None),
                CandidateInvite.sent_at <= now() - intake.REMINDER_AFTER,
                CandidateInvite.expires_at > now(),
            )
            .limit(1000)
            .with_for_update(of=CandidateInvite, skip_locked=True)
        )
    ).all()
    for invite in rows:
        invite.reminder_sent_at = now()
        queue(
            session,
            tenant_id=invite.tenant_id,
            template="moaref.candidate_reminder",
            recipient="candidate",
            ref=invite.referral_id,
            channels=["sms"],
            data={"referral_id": invite.referral_id},
            key=f"cand_reminder:{invite.referral_id}",
        )
    return len(rows)


async def expire_member_invites(session: AsyncSession) -> int:
    """Daily: invitations and invite links past their date expire (HR may resend)."""
    invitations = (
        await session.scalars(
            select(MemberInvitation).where(
                MemberInvitation.status == "pending", MemberInvitation.expires_at <= now()
            )
        )
    ).all()
    for invitation in invitations:
        invitation.status = "expired"
    links = (
        await session.scalars(
            select(InviteLink).where(
                InviteLink.revoked_at.is_(None), InviteLink.expires_at <= now()
            )
        )
    ).all()
    for link in links:
        link.revoked_at = now()
    return len(invitations) + len(links)


async def stale_referrals(session: AsyncSession) -> int:
    """09:00: tell each reviewer how many referrals waited longer than ``stale_referral_days``
    working days; Saturdays the program admins get the weekly summary."""
    sent = 0
    for settings in (await session.scalars(select(OrgSettings))).all():
        # working days ≈ calendar days × 7/5 (Friday off, Thursday half-day ignored)
        cutoff = now() - timedelta(days=round(settings.stale_referral_days * 7 / 5))
        rows = (
            await session.execute(
                select(Referral.review_owner_user_id, func.count())
                .where(
                    Referral.tenant_id == settings.tenant_id,
                    Referral.status.in_(tuple(rules.OPEN)),
                    Referral.status_changed_at <= cutoff,
                )
                .group_by(Referral.review_owner_user_id)
            )
        ).all()
        today = today_tehran()
        total = 0
        for owner, count in rows:
            total += count
            if owner:
                queue(
                    session,
                    tenant_id=settings.tenant_id,
                    template="moaref.stale_referrals",
                    recipient="user",
                    ref=owner,
                    channels=["in_app", "email"],
                    data={"count": count},
                    key=f"stale:{settings.tenant_id}:{owner}:{today}",
                )
                sent += 1
        if total and today.weekday() == 5:
            queue(
                session,
                tenant_id=settings.tenant_id,
                template="moaref.stale_weekly",
                recipient="role",
                ref="org:hr",
                channels=["email"],
                data={"count": total},
                key=f"stale_weekly:{settings.tenant_id}:{today}",
            )
            sent += 1
    return sent


async def report_usage(session: AsyncSession, platform: Platform) -> int:
    """02:00: active members per organisation for per-member billing (idempotent per day); a
    closed organisation is billed no more."""
    day = today_tehran().isoformat()
    rows = (
        await session.execute(
            select(Member.tenant_id, func.count())
            .where(Member.status == "active", open_tenant(Member.tenant_id))
            .group_by(Member.tenant_id)
        )
    ).all()
    for tenant_id, count in rows:
        await platform.report_usage(
            org_id=tenant_id,
            metric="moaref.active_members",
            quantity=int(count),
            idempotency_key=f"moaref-active-members:{tenant_id}:{day}",
        )
    return len(rows)
