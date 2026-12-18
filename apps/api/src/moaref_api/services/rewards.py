"""Rewards, points and the leaderboard (product doc §3 "rewards, points and payroll", §4
``moaref-rewards``).

A reward is created when a primary-credit referral is hired, snapshotting its rule and campaign.
It falls due at the end of probation (from the contract, Pazira or the rule), HR confirms both
people still work there, and a *different* person — never the referrer nor whoever confirmed
employment — approves it. Open appeals, unreviewed conflicts or a relationship the candidate
flagged keep it on hold and out of payroll.
"""

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import rewards as domain
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit, emit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import Program, ReferableJob, RewardRule
from moaref_api.models.referral import Appeal, ConflictCheck, Referral
from moaref_api.models.reward import LeaderboardEntry, PointsEntry, Reward, RewardEvent
from moaref_api.services import programs as program_service
from moaref_api.services.common import TEHRAN, get_or_404, now, today_tehran
from moaref_api.services.notify import member_channels, queue
from moaref_common.jalali import to_gregorian, to_jalali


def set_hold(reward: Reward, kind: str, by: str, reason: str | None = None) -> None:
    reward.hold = {
        "active": True,
        "kind": kind,
        "reason": reason or kind,
        "set_by": by,
        "set_at": now().isoformat(),
    }
    reward.version += 1


def hold_active(reward: Reward) -> bool:
    return bool(reward.hold and reward.hold.get("active"))


async def transition(
    session: AsyncSession,
    reward: Reward,
    target: str,
    *,
    actor_type: str,
    actor_id: str | None,
    reason: str | None = None,
    amount_before: int | None = None,
    amount_after: int | None = None,
) -> None:
    current = domain.RewardStatus(reward.status)
    if not domain.can_move(current, domain.RewardStatus(target)):
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
            target=target,
        )
    session.add(
        RewardEvent(
            id=new_id("rwe"),
            tenant_id=reward.tenant_id,
            reward_id=reward.id,
            from_status=reward.status,
            to_status=target,
            actor_type=actor_type,
            actor_id=actor_id,
            reason=reason,
            amount_before_irr=amount_before,
            amount_after_irr=amount_after,
        )
    )
    reward.status = target
    reward.version += 1


async def award_points(
    session: AsyncSession, referral: Referral, member: Member, reason: str
) -> int:
    """One entry per referral and milestone (unique), never for clicks."""
    rule = None
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is not None and reward.rule_id:
        rule = await session.get(RewardRule, reward.rule_id)
    if rule is None:
        job = await session.get(ReferableJob, referral.job_id)
        if job is not None:
            found, _ = await program_service.compute_reward(session, job, referral.referred_at)
            rule = await session.get(RewardRule, found.id) if found else None
    points = domain.points_for(domain.PointsReason(reason), rule.points if rule else None)
    if points <= 0:
        return 0
    await session.execute(
        insert(PointsEntry)
        .values(
            id=new_id("pts"),
            tenant_id=referral.tenant_id,
            member_id=member.id,
            referral_id=referral.id,
            reason=reason,
            points=points,
            at=now(),
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "referral_id", "reason"],
            # the literal predicate of uq_points_milestone (a bound parameter would not match it)
            index_where=text("reason <> 'adjustment'"),
        )
    )
    return points


async def on_hired(
    session: AsyncSession,
    referral: Referral,
    *,
    hire_date: date,
    probation_end: date | None,
    source: str = "hr_date",
) -> Reward | None:
    """Create the reward of a hired primary-credit referral."""
    if referral.credit != "primary":
        return None
    existing = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if existing is not None:
        return existing
    job = await get_or_404(session, ReferableJob, referral.job_id)
    program = await get_or_404(session, Program, referral.program_id)
    member = await get_or_404(session, Member, referral.referrer_member_id)
    rule, snapshot = await program_service.compute_reward(session, job, referral.referred_at)
    if rule is None or snapshot is None:
        return None
    reward = Reward(
        id=new_id("rwd"),
        tenant_id=referral.tenant_id,
        referral_id=referral.id,
        member_id=member.id,
        program_id=program.id,
        rule_id=rule.id,
        campaign_id=snapshot.campaign_id,
        amount_irr=snapshot.amount_irr,
        amount_snapshot=snapshot.as_json(),
        status="pending_probation",
        hire_date=hire_date,
        eligible_at=domain.eligible_on(hire_date, rule, probation_end),
        eligibility_source=source if probation_end else "rule",
    )
    session.add(reward)
    session.add(
        RewardEvent(
            id=new_id("rwe"),
            tenant_id=reward.tenant_id,
            reward_id=reward.id,
            from_status=None,
            to_status="pending_probation",
            actor_type="system",
            actor_id=None,
            reason=None,
            amount_after_irr=reward.amount_irr,
        )
    )
    excluded = (
        "job_recruiter" in program.exclusions
        and member.resana_user_id
        and member.resana_user_id == job.recruiter_user_id
    ) or (
        "hiring_manager" in program.exclusions
        and member.resana_user_id
        and member.resana_user_id == job.hiring_manager_user_id
    )
    await session.flush()
    if excluded:
        await transition(
            session, reward, "void", actor_type="system", actor_id=None, reason="program_exclusion"
        )
        reward.reason = "program_exclusion"
        return reward
    await refresh_hold(session, reward, referral)
    return reward


async def refresh_hold(
    session: AsyncSession, reward: Reward, referral: Referral | None = None
) -> None:
    """System holds follow their causes: open appeal, unreviewed conflict, flagged or missing
    relationship. Manual holds and departures stay until HR releases them."""
    if reward.status in {"paid", "void", "exported"}:
        return
    if (
        hold_active(reward)
        and reward.hold
        and reward.hold.get("kind") in {"manual", "referrer_left", "candidate_withdrew"}
    ):
        return
    referral = referral or await session.get(Referral, reward.referral_id)
    if referral is None:
        return
    kind = None
    open_appeal = await session.scalar(
        select(func.count())
        .select_from(Appeal)
        .where(
            Appeal.status == "open",
            (Appeal.reward_id == reward.id) | (Appeal.referral_id == referral.id),
        )
    )
    check = await session.get(ConflictCheck, referral.id)
    relationship = referral.relationship or {}
    if open_appeal:
        kind = domain.HoldReason.APPEAL.value
    elif (
        check is not None
        and check.flags
        and (check.review_state == "pending" or check.panel_exclusion == "pending")
    ):
        kind = domain.HoldReason.CONFLICT.value
    elif relationship.get("candidate_flagged"):
        kind = domain.HoldReason.RELATIONSHIP.value
    elif not relationship.get("kind"):
        kind = "relationship_missing"
    if kind:
        if not hold_active(reward) or (reward.hold or {}).get("kind") != kind:
            set_hold(reward, kind, "system")
    elif hold_active(reward):
        reward.hold = {
            **(reward.hold or {}),
            "active": False,
            "released_at": now().isoformat(),
            "released_by": "system",
        }
        reward.version += 1


async def confirm_employment(
    session: AsyncSession, actor: Actor, reward: Reward, *, both_employed: bool, note: str | None
) -> Reward:
    if reward.status != "pending_probation":
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
        )
    if today_tehran() < reward.eligible_at:
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            detail="before eligible_at",
            eligible_at=reward.eligible_at.isoformat(),
        )
    referral = await get_or_404(session, Referral, reward.referral_id)
    member = await get_or_404(session, Member, reward.member_id)
    rule = await session.get(RewardRule, reward.rule_id) if reward.rule_id else None
    reward.employment_confirmed_by, reward.employment_confirmed_at = actor.user_id, now()
    if not both_employed and (rule is None or rule.both_employed_required):
        await transition(
            session,
            reward,
            "void",
            actor_type="user",
            actor_id=actor.user_id,
            reason=note or "not_both_employed",
        )
        reward.reason = note or "not_both_employed"
    else:
        await transition(
            session, reward, "eligible", actor_type="user", actor_id=actor.user_id, reason=note
        )
        await award_points(session, referral, member, "passed_probation")
        queue(
            session,
            tenant_id=reward.tenant_id,
            template="moaref.reward_eligible",
            recipient="role",
            ref="moaref_reward_approver",
            channels=["in_app", "email"],
            data={"reward_id": reward.id},
            key=f"eligible:{reward.id}",
        )
    await refresh_hold(session, reward, referral)
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.confirm_employment",
        target=reward.id,
        details={"both_employed": both_employed},
    )
    return reward


async def approve(session: AsyncSession, actor: Actor, reward: Reward, note: str | None) -> Reward:
    if actor.principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    member = await get_or_404(session, Member, reward.member_id)
    conflict = domain.approval_conflict(
        approver_user_id=actor.user_id,
        referrer_user_id=member.resana_user_id,
        employment_confirmed_by=reward.employment_confirmed_by,
    )
    if conflict is not None:
        raise Problem(
            403,
            "approver-conflict",
            "The approver cannot be the referrer or the person who confirmed employment",
            conflict=conflict.value,
        )
    referral = await get_or_404(session, Referral, reward.referral_id)
    await refresh_hold(session, reward, referral)
    check = await session.get(ConflictCheck, referral.id)
    if (
        check is not None
        and check.flags
        and (check.review_state == "pending" or check.panel_exclusion == "pending")
    ):
        raise Problem(
            409,
            "panel-exclusion-required",
            "Review the conflict flags and record the referrer's panel exclusion first",
        )
    if reward.status != "eligible" or hold_active(reward):
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
            hold=(reward.hold or {}).get("kind"),
        )
    await transition(
        session, reward, "approved", actor_type="user", actor_id=actor.user_id, reason=note
    )
    reward.approved_by, reward.approved_at = actor.user_id, now()
    emit(
        session,
        type="moaref.reward.approved",
        subject=reward.id,
        tenant_id=reward.tenant_id,
        data={
            "reward_id": reward.id,
            "tenant_id": reward.tenant_id,
            "referral_id": reward.referral_id,
            "referrer_user_id": member.resana_user_id,
            "program_id": reward.program_id,
            "approved_at": now().isoformat(),
        },
    )
    queue(
        session,
        tenant_id=reward.tenant_id,
        template="moaref.reward_approved",
        recipient="member",
        ref=member.id,
        channels=member_channels(member.channel_links),
        data={"reward_id": reward.id},
        key=f"approved:{reward.id}",
    )
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.approve",
        target=reward.id,
    )
    return reward


async def reject(session: AsyncSession, actor: Actor, reward: Reward, reason: str) -> Reward:
    if actor.principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    member = await get_or_404(session, Member, reward.member_id)
    if domain.approval_conflict(
        approver_user_id=actor.user_id,
        referrer_user_id=member.resana_user_id,
        employment_confirmed_by=None,
    ):
        raise Problem(
            403,
            "approver-conflict",
            "The approver cannot be the referrer or the person who confirmed employment",
        )
    if reward.status != "eligible":
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
        )
    await transition(
        session, reward, "rejected", actor_type="user", actor_id=actor.user_id, reason=reason
    )
    reward.reason = reason
    queue(
        session,
        tenant_id=reward.tenant_id,
        template="moaref.reward_rejected",
        recipient="member",
        ref=member.id,
        channels=member_channels(member.channel_links),
        data={"reward_id": reward.id},
        key=f"rejected:{reward.id}",
    )
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.reject",
        target=reward.id,
    )
    return reward


async def void(session: AsyncSession, actor: Actor, reward: Reward, reason: str) -> Reward:
    if reward.status not in {"pending_probation", "eligible", "approved"}:
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
        )
    await transition(
        session, reward, "void", actor_type="user", actor_id=actor.user_id, reason=reason
    )
    reward.reason, reward.attention = reason, None
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.void",
        target=reward.id,
    )
    return reward


async def hold(session: AsyncSession, actor: Actor, reward: Reward, reason: str) -> Reward:
    if reward.status in {"paid", "void", "exported"}:
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
        )
    set_hold(reward, "manual", actor.user_id, reason)
    session.add(
        RewardEvent(
            id=new_id("rwe"),
            tenant_id=reward.tenant_id,
            reward_id=reward.id,
            from_status=reward.status,
            to_status=reward.status,
            actor_type="user",
            actor_id=actor.user_id,
            reason=f"hold: {reason}"[:1000],
        )
    )
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.hold",
        target=reward.id,
    )
    return reward


async def release(session: AsyncSession, actor: Actor, reward: Reward) -> Reward:
    if not hold_active(reward):
        raise Problem(409, "conflict", "The reward is not on hold")
    reward.hold = {
        **(reward.hold or {}),
        "active": False,
        "released_by": actor.user_id,
        "released_at": now().isoformat(),
    }
    reward.attention = None
    reward.version += 1
    session.add(
        RewardEvent(
            id=new_id("rwe"),
            tenant_id=reward.tenant_id,
            reward_id=reward.id,
            from_status=reward.status,
            to_status=reward.status,
            actor_type="user",
            actor_id=actor.user_id,
            reason="released",
        )
    )
    await refresh_hold(session, reward)
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.release",
        target=reward.id,
    )
    return reward


async def amend(
    session: AsyncSession,
    actor: Actor,
    reward: Reward,
    *,
    amount_irr: int | None,
    eligible_at: date | None,
    reason: str,
) -> Reward:
    """Before approval only; original and amended values both stay in the history."""
    if reward.status not in {"pending_probation", "eligible"}:
        raise Problem(
            409,
            "reward-not-eligible",
            "The reward is not eligible for this",
            current_status=reward.status,
        )
    before = reward.amount_irr
    if amount_irr is not None:
        reward.amount_irr = amount_irr
    if eligible_at is not None:
        reward.eligible_at, reward.eligibility_source = eligible_at, "hr_date"
    reward.version += 1
    session.add(
        RewardEvent(
            id=new_id("rwe"),
            tenant_id=reward.tenant_id,
            reward_id=reward.id,
            from_status=reward.status,
            to_status=reward.status,
            actor_type="user",
            actor_id=actor.user_id,
            reason=reason,
            amount_before_irr=before,
            amount_after_irr=reward.amount_irr,
        )
    )
    audit(
        session,
        tenant_id=reward.tenant_id,
        actor=actor.user_id,
        action="reward.amend",
        target=reward.id,
    )
    return reward


async def move_hire_date(session: AsyncSession, referral: Referral, start: date) -> None:
    """The hiring product knows the real first day (Fori's hand-over): the probation counts from
    it, unless Pazira already said when probation ended."""
    referral.hire_date = start
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is None or reward.status != "pending_probation" or reward.hire_date == start:
        return
    if reward.eligibility_source == "pazira":
        return
    rule = await session.get(RewardRule, reward.rule_id) if reward.rule_id else None
    if rule is None:
        return
    reward.hire_date = start
    reward.eligible_at = domain.eligible_on(start, program_service.to_domain_rule(rule), None)
    reward.version += 1


async def on_withdrawn(session: AsyncSession, referral: Referral) -> None:
    """A candidate who withdraws before starting flags the open reward for an HR decision."""
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is not None and reward.status in {"pending_probation", "eligible"}:
        set_hold(reward, domain.HoldReason.WITHDRAWN.value, "system")
        reward.attention = "candidate_withdrew"


async def appeal_upheld(session: AsyncSession, actor: Actor, reward: Reward) -> None:
    if reward.status == "rejected":
        await transition(
            session,
            reward,
            "eligible",
            actor_type="user",
            actor_id=actor.user_id,
            reason="appeal_upheld",
        )
    await refresh_hold(session, reward)


async def due_scan(session: AsyncSession) -> int:
    """08:00 Tehran: tell HR which rewards fell due today (system session, all tenants)."""
    today = today_tehran()
    rows = (
        await session.execute(
            select(Reward.tenant_id, func.count())
            .where(Reward.status == "pending_probation", Reward.eligible_at <= today)
            .group_by(Reward.tenant_id)
        )
    ).all()
    for tenant_id, count in rows:
        queue(
            session,
            tenant_id=tenant_id,
            template="moaref.rewards_due",
            recipient="role",
            ref="org:hr",
            channels=["in_app", "email"],
            data={"count": count, "date": today.isoformat()},
            key=f"due:{tenant_id}:{today}",
        )
    return sum(count for _, count in rows)


def period_keys(day: date) -> dict[str, str]:
    """Leaderboard periods of a day: its Jalali month and quarter, and all time."""
    j = to_jalali(day)
    return {
        "month": f"month:{j.year:04d}-{j.month:02d}",
        "quarter": f"quarter:{j.year:04d}-{(j.month - 1) // 3 + 1}",
        "all": "all",
    }


def _period_start(key: str) -> date | None:
    if key.startswith("month:"):
        year, month = (int(x) for x in key.removeprefix("month:").split("-"))
        return to_gregorian(year, month, 1)
    if key.startswith("quarter:"):
        year, quarter = (int(x) for x in key.removeprefix("quarter:").split("-"))
        return to_gregorian(year, (quarter - 1) * 3 + 1, 1)
    return None


async def refresh_leaderboard(session: AsyncSession) -> int:
    """Every five minutes: rebuild ranks from the ledger for members who opted in."""
    keys = period_keys(today_tehran())
    written = 0
    tenants = (
        await session.scalars(
            select(Member.tenant_id).where(Member.leaderboard_opt_in.is_(True)).distinct()
        )
    ).all()
    for tenant_id in tenants:
        await session.execute(
            delete(LeaderboardEntry).where(LeaderboardEntry.tenant_id == tenant_id)
        )
        for key in keys.values():
            start = _period_start(key)
            stmt = (
                select(PointsEntry.member_id, func.sum(PointsEntry.points).label("points"))
                .join(Member, Member.id == PointsEntry.member_id)
                .where(
                    Member.tenant_id == tenant_id,
                    Member.leaderboard_opt_in.is_(True),
                    Member.status == "active",
                )
                .group_by(PointsEntry.member_id)
            )
            if start is not None:
                stmt = stmt.where(PointsEntry.at >= start_of_day_tehran_date(start))
            rows = (await session.execute(stmt.order_by(func.sum(PointsEntry.points).desc()))).all()
            rank, last, position = 0, None, 0
            for member_id, points in rows:
                position += 1
                if points != last:
                    rank, last = position, points
                if points <= 0:
                    continue
                session.add(
                    LeaderboardEntry(
                        tenant_id=tenant_id,
                        period=key,
                        member_id=member_id,
                        points=int(points),
                        rank=rank,
                    )
                )
                written += 1
    return written


def start_of_day_tehran_date(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), TEHRAN).astimezone(UTC)


def history_json(events: list[RewardEvent]) -> list[dict[str, Any]]:
    return [
        {
            "from": e.from_status,
            "to": e.to_status,
            "actor_type": e.actor_type,
            "actor_id": e.actor_id,
            "reason": e.reason,
            "amount_before_irr": e.amount_before_irr,
            "amount_after_irr": e.amount_after_irr,
            "at": e.at,
        }
        for e in events
    ]
