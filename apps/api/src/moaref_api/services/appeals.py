"""Referrer appeals (product doc §3 "duplicates, first referrer and appeals").

A referrer may appeal a credit decision, a rejected reward or a reward amount — once per
decision, within 30 days. The related reward is held until HR decides, with a reason.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.referral import Appeal, DuplicateDecision, Referral
from moaref_api.models.reward import Reward, RewardEvent
from moaref_api.schemas.referrals import AppealIn, AppealOut, DuplicateDecisionIn
from moaref_api.services import review
from moaref_api.services import rewards as reward_service
from moaref_api.services.common import get_or_404, now, seal, today_tehran, unseal_text
from moaref_api.services.notify import member_channels, queue
from moaref_api.settings import get_settings

APPEAL_DAYS = 30


def appeal_out(appeal: Appeal) -> AppealOut:
    return AppealOut(
        id=appeal.id,
        member_id=appeal.member_id,
        subject=appeal.subject,
        referral_id=appeal.referral_id,
        reward_id=appeal.reward_id,
        body=appeal.body,
        supporting_info=unseal_text(appeal.tenant_id, appeal.supporting_info_enc),
        review_due_on=review_target(appeal),
        status=appeal.status,
        reason=appeal.reason,
        decided_by=appeal.decided_by,
        decided_at=appeal.decided_at,
        created_at=appeal.created_at,
    )


def review_target(appeal: Appeal) -> date | None:
    if appeal.status != "open":
        return None
    return appeal.review_due_on or today_tehran(appeal.created_at) + timedelta(
        days=get_settings().appeal_review_days
    )


def _within_window(decided_at: object) -> None:
    if isinstance(decided_at, datetime) and now() - decided_at > timedelta(days=APPEAL_DAYS):
        raise Problem(409, "appeal-not-allowed", "Appeals are possible within 30 days")


async def create(session: AsyncSession, member: Member, data: AppealIn) -> Appeal:
    referral: Referral | None = None
    reward: Reward | None = None
    match data.subject:
        case "credit":
            if not data.referral_id:
                raise Problem(422, "validation-error", "Invalid input", detail="referral_id")
            referral = await get_or_404(session, Referral, data.referral_id, lock=True)
            if referral.referrer_member_id != member.id:
                raise Problem(404, "not-found", "Not found")
            decision = await session.scalar(
                select(DuplicateDecision)
                .where(
                    DuplicateDecision.referral_id == referral.id,
                    DuplicateDecision.outcome.in_(("duplicate", "credit_this", "not_duplicate")),
                )
                .order_by(DuplicateDecision.created_at.desc(), DuplicateDecision.id.desc())
                .limit(1)
            )
            if decision is None or referral.credit == "primary":
                raise Problem(409, "appeal-not-allowed", "There is no decision to appeal")
            _within_window(decision.created_at)
            decision_ref = f"credit:{decision.id}"
        case "reward_rejection" | "reward_amount":
            if not data.reward_id:
                raise Problem(422, "validation-error", "Invalid input", detail="reward_id")
            reward = await get_or_404(session, Reward, data.reward_id, lock=True)
            if reward.member_id != member.id or (
                data.referral_id and data.referral_id != reward.referral_id
            ):
                raise Problem(404, "not-found", "Not found")
            if data.subject == "reward_rejection":
                if reward.status != "rejected":
                    raise Problem(409, "appeal-not-allowed", "There is no decision to appeal")
                event = await session.scalar(
                    select(RewardEvent)
                    .where(RewardEvent.reward_id == reward.id, RewardEvent.to_status == "rejected")
                    .order_by(RewardEvent.at.desc(), RewardEvent.id.desc())
                    .limit(1)
                )
                _within_window(event.at if event else reward.updated_at)
                decision_ref = f"rejection:{event.id if event else reward.id}"
            else:
                if reward.status in {"paid", "void"}:
                    raise Problem(409, "appeal-not-allowed", "There is no decision to appeal")
                _within_window(reward.updated_at)
                decision_ref = f"amount:{reward.id}:{reward.amount_irr}"
            referral = await session.get(Referral, reward.referral_id)
    exists = await session.scalar(select(Appeal.id).where(Appeal.decision_ref == decision_ref))
    if exists is not None:
        raise Problem(409, "appeal-not-allowed", "This decision has already been appealed")
    appeal = Appeal(
        id=new_id("apl"),
        tenant_id=member.tenant_id,
        member_id=member.id,
        subject=data.subject,
        referral_id=referral.id if referral else None,
        reward_id=reward.id if reward else None,
        body=data.body,
        supporting_info_enc=seal(member.tenant_id, data.supporting_info.strip())
        if data.supporting_info and data.supporting_info.strip()
        else None,
        review_due_on=today_tehran() + timedelta(days=get_settings().appeal_review_days),
        status="open",
        decision_ref=decision_ref,
    )
    session.add(appeal)
    await session.flush()
    held = reward or (
        await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
        if referral
        else None
    )
    if held is not None:
        await reward_service.refresh_hold(session, held)
    queue(
        session,
        tenant_id=member.tenant_id,
        template="moaref.appeal_new",
        recipient="role",
        ref="org:hr",
        channels=["in_app", "email"],
        data={"appeal_id": appeal.id, "subject": data.subject},
        key=f"appeal:{appeal.id}",
    )
    audit(
        session,
        tenant_id=member.tenant_id,
        actor=member.resana_user_id or member.id,
        action="appeal.create",
        target=appeal.id,
        details={"subject": data.subject},
    )
    return appeal


async def decide(
    session: AsyncSession, actor: Actor, appeal: Appeal, decision: str, reason: str
) -> Appeal:
    if appeal.status != "open":
        raise Problem(409, "conflict", "This appeal has already been decided")
    member = await get_or_404(session, Member, appeal.member_id)
    if member.resana_user_id and member.resana_user_id == actor.user_id:
        raise Problem(403, "approver-conflict", "You cannot decide your own appeal")
    appeal.status, appeal.reason = decision, reason
    appeal.decided_by, appeal.decided_at = actor.user_id, now()
    reward = await session.get(Reward, appeal.reward_id) if appeal.reward_id else None
    if not reward and appeal.referral_id:
        reward = await session.scalar(
            select(Reward).where(Reward.referral_id == appeal.referral_id)
        )
    if decision == "upheld":
        if appeal.subject == "credit" and appeal.referral_id:
            referral = await get_or_404(session, Referral, appeal.referral_id, lock=True)
            await review.decide_duplicate(
                session,
                actor,
                referral,
                DuplicateDecisionIn(
                    outcome="credit_this",
                    reason=f"appeal {appeal.id} upheld: {reason}"[:1000].ljust(20, "."),
                    matched_referral_id=await _current_primary(session, referral),
                ),
            )
            reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
        elif appeal.subject == "reward_rejection" and reward is not None:
            await reward_service.appeal_upheld(session, actor, reward)
        elif appeal.subject == "reward_amount" and reward is not None:
            reward.attention = "appeal_amount_upheld"  # HR amends the amount with its reason
    await session.flush()
    if reward is not None:
        await reward_service.refresh_hold(session, reward)
    queue(
        session,
        tenant_id=appeal.tenant_id,
        template="moaref.appeal_decided",
        recipient="member",
        ref=member.id,
        channels=member_channels(member.channel_links),
        data={"appeal_id": appeal.id, "decision": decision},
        key=f"appeal_decided:{appeal.id}",
    )
    audit(
        session,
        tenant_id=appeal.tenant_id,
        actor=actor.user_id,
        action="appeal.decide",
        target=appeal.id,
        details={"decision": decision},
    )
    return appeal


async def _current_primary(session: AsyncSession, referral: Referral) -> str | None:
    if not referral.mobile_key:  # a typed e-mail does not say who somebody is
        return None
    return await session.scalar(
        select(Referral.id)
        .where(
            Referral.mobile_key == referral.mobile_key,
            Referral.id != referral.id,
            Referral.credit == "primary",
        )
        .limit(1)
    )
