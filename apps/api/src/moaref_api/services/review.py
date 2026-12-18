"""HR review of confirmed referrals (product doc §3 "reviewing referrals and conflicts of
interest").

HR only ever sees referrals the candidate confirmed. Status changes come from the destination
(ATS webhook, Kadr/Core events, CSV import) or, without an ATS, from HR by hand — with a
10-minute undo as long as the referrer has not been told. Flagged referrals cannot move past
``in_review`` until HR has reviewed the flags and recorded how the referrer is kept off the panel.
"""

from collections import deque
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Select, delete, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import contacts
from moaref_api.domain import referrals as rules
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.ops import AtsConnection
from moaref_api.models.program import Program, ReferableJob
from moaref_api.models.referral import (
    ConflictCheck,
    DuplicateDecision,
    Referral,
    ReferralNote,
    ReferralStatusChange,
)
from moaref_api.models.reward import PointsEntry, Reward, RewardEvent
from moaref_api.pagination import paginate, total_of
from moaref_api.platform import Platform
from moaref_api.schemas.referrals import (
    DuplicateDecisionIn,
    JobRef,
    NoteOut,
    QueueItem,
    ReferralBulkIn,
    ReferralDetail,
    ReferralListItem,
    StatusChangeIn,
)
from moaref_api.schemas.rewards import BulkResult, BulkRewardsOut
from moaref_api.services import intake
from moaref_api.services import rewards as reward_service
from moaref_api.services.common import (
    get_or_404,
    money,
    now,
    org_settings,
    seal,
    secret,
    today_tehran,
    unseal,
    unseal_text,
)
from moaref_api.services.notify import member_channels, queue

UNDO_WINDOW = timedelta(minutes=10)
# destinations whose status HR maintains by hand; others report it themselves
MANUAL_DESTINATIONS = frozenset({"none", "email", "csv"})


# --- applying a status, whoever reports it -------------------------------------------------


def path_to(current: rules.Status, target: rules.Status) -> list[rules.Status] | None:
    """Shortest legal path, so an ATS that jumps from "applied" to "interview" still lands there
    through ``in_review`` (each step recorded)."""
    if current == target:
        return []
    seen = {current}
    queue_: deque[tuple[rules.Status, list[rules.Status]]] = deque([(current, [])])
    while queue_:
        state, path = queue_.popleft()
        for nxt in sorted(rules.TRANSITIONS[state]):
            if nxt in seen:
                continue
            if nxt == target:
                return [*path, nxt]
            seen.add(nxt)
            queue_.append((nxt, [*path, nxt]))
    return None


def blocked(check: ConflictCheck | None) -> bool:
    if check is None:
        return False
    reviewed = check.review_state in {"confirmed", "dismissed"}
    if check.review_state == "dismissed":
        return False
    return rules.blocks_progress(check.flags, reviewed, check.panel_exclusion)


async def apply_status(
    session: AsyncSession,
    referral: Referral,
    target: str,
    *,
    source: str,
    actor_id: str,
    reason: str | None = None,
    hire_date: date | None = None,
    probation_end: date | None = None,
    eligibility_source: str = "hr_date",
) -> list[ReferralStatusChange]:
    """Move a confirmed referral to ``target`` (via intermediate steps) with every side effect:
    points for quality milestones, the reward on ``hired``, retention on closing."""
    current = rules.Status(referral.status)
    goal = rules.Status(target)
    steps = path_to(current, goal)
    if steps is None:
        raise Problem(
            409, "invalid-transition", "This status change is not possible", current=current.value
        )
    changes = []
    for step in steps:
        changes.append(
            intake.record_status(
                session,
                referral,
                step.value,
                source=source,
                actor=actor_id,
                reason=reason if step == goal else None,
            )
        )
        await _after(session, referral, step, hire_date, probation_end, eligibility_source)
    return changes


async def _after(
    session: AsyncSession,
    referral: Referral,
    status: rules.Status,
    hire_date: date | None,
    probation_end: date | None,
    eligibility_source: str,
) -> None:
    member = await session.get(Member, referral.referrer_member_id)
    primary = referral.credit == rules.Credit.PRIMARY.value
    if status == rules.Status.INTERVIEWING and primary and member is not None:
        await reward_service.award_points(session, referral, member, "interview")
    if status == rules.Status.HIRED:
        referral.hire_date = hire_date or today_tehran()
        if primary and member is not None:
            await reward_service.award_points(session, referral, member, "hired")
            await reward_service.on_hired(
                session,
                referral,
                hire_date=referral.hire_date,
                probation_end=probation_end,
                source=eligibility_source,
            )
    if status in rules.CLOSED and status != rules.Status.HIRED:
        settings = await org_settings(session, referral.tenant_id)
        referral.retention_until = now() + timedelta(days=30 * settings.retention_months)


async def destination_kind(session: AsyncSession, referral: Referral) -> str:
    ats = referral.ats or {}
    if ats.get("connection_id"):
        connection = await session.get(AtsConnection, ats["connection_id"])
        if connection is not None:
            if connection.health == "failing" or ats.get("state") == "failed":
                return "none"  # the ATS is silent: HR may step in
            return connection.kind
    return str(ats.get("kind") or "none")


async def change_status(
    session: AsyncSession, actor: Actor, referral: Referral, data: StatusChangeIn
) -> list[ReferralStatusChange]:
    if referral.status in rules.UNCONFIRMED:
        raise Problem(404, "not-found", "Not found")
    if await destination_kind(session, referral) not in MANUAL_DESTINATIONS:
        raise Problem(
            409, "invalid-transition", "This referral's status comes from the connected ATS"
        )
    target = rules.Status(data.status)
    if target in rules.REASON_REQUIRED and not (data.reason or "").strip():
        raise Problem(422, "reason-required", "A reason is required")
    if target in rules.BEYOND_REVIEW and blocked(await session.get(ConflictCheck, referral.id)):
        raise Problem(
            409,
            "panel-exclusion-required",
            "Review the conflict flags and record the referrer's panel exclusion first",
        )
    if target == rules.Status.HIRED and data.hire_date is None:
        raise Problem(422, "validation-error", "Invalid input", detail="hire_date is required")
    changes = await apply_status(
        session,
        referral,
        target.value,
        source="hr",
        actor_id=actor.user_id,
        reason=data.reason,
        hire_date=data.hire_date,
        probation_end=data.probation_end,
    )
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        agent=actor.principal.agent,
        action="referral.status",
        target=referral.id,
        details={"to": target.value},
    )
    return changes


async def last_change(session: AsyncSession, referral: Referral) -> ReferralStatusChange | None:
    return await session.scalar(
        select(ReferralStatusChange)
        .where(ReferralStatusChange.referral_id == referral.id)
        .order_by(ReferralStatusChange.at.desc(), ReferralStatusChange.id.desc())
        .limit(1)
    )


def undoable(change: ReferralStatusChange | None, at: datetime | None = None) -> bool:
    return (
        change is not None
        and change.source == "hr"
        and not change.notified
        and not change.undone
        and change.from_status is not None
        and (at or now()) - change.at <= UNDO_WINDOW
    )


async def undo(session: AsyncSession, actor: Actor, referral: Referral) -> ReferralStatusChange:
    """Revert HR's last change within 10 minutes, before the referrer hears about it."""
    change = await last_change(session, referral)
    if change is None or not undoable(change):
        raise Problem(409, "undo-expired", "This change can no longer be undone")
    previous = str(change.from_status)
    undone_status = change.to_status
    if undone_status == rules.Status.HIRED.value:
        reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
        if reward is not None and reward.status != "pending_probation":
            raise Problem(409, "undo-expired", "This change can no longer be undone")
        if reward is not None:
            await session.execute(delete(RewardEvent).where(RewardEvent.reward_id == reward.id))
            await session.delete(reward)
        referral.hire_date = None
    if undone_status in {"hired", "interviewing"}:
        # the milestone never happened: it leaves the ledger with the change that made it
        await session.execute(
            delete(PointsEntry).where(
                PointsEntry.referral_id == referral.id,
                PointsEntry.reason == ("hired" if undone_status == "hired" else "interview"),
                PointsEntry.at >= change.at,
            )
        )
    revert = intake.record_status(
        session, referral, previous, source="hr", actor=actor.user_id, reason="undo"
    )
    if referral.status not in rules.CLOSED:
        referral.closed_at = None
        referral.retention_until = None
    change.undone = revert.undone = True
    change.notified = revert.notified = True
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.status_undo",
        target=referral.id,
        details={"undone": undone_status},
    )
    return revert


# --- duplicates, conflicts, assignment and notes --------------------------------------------


async def decide_duplicate(
    session: AsyncSession, actor: Actor, referral: Referral, data: DuplicateDecisionIn
) -> DuplicateDecision:
    """Only a person (``moaref_program_admin``) decides; both referrers are told, without names."""
    if actor.principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    matched = (
        await get_or_404(session, Referral, data.matched_referral_id)
        if data.matched_referral_id
        else None
    )
    if matched is not None and matched.id == referral.id:
        raise Problem(422, "validation-error", "Invalid input", detail="matched_referral_id")
    match data.outcome:
        case "duplicate":
            # with no match: the candidate had applied directly before the referral
            referral.credit = rules.Credit.SECONDARY.value if matched else rules.Credit.NONE.value
            if referral.status != rules.Status.DUPLICATE.value:
                if not rules.can_transition(rules.Status(referral.status), rules.Status.DUPLICATE):
                    raise Problem(409, "invalid-transition", "This status change is not possible")
                intake.record_status(
                    session, referral, "duplicate", source="hr", actor=actor.user_id
                )
            await _void_open_reward(session, actor, referral, "duplicate_decision")
        case "not_duplicate":
            if referral.status == rules.Status.DUPLICATE.value:
                intake.record_status(
                    session, referral, "submitted", source="hr", actor=actor.user_id
                )
            if referral.credit != rules.Credit.PRIMARY.value and matched is None:
                referral.credit = rules.Credit.PRIMARY.value
        case "credit_this":
            referral.credit = rules.Credit.PRIMARY.value
            if referral.status == rules.Status.DUPLICATE.value:
                intake.record_status(
                    session, referral, "submitted", source="hr", actor=actor.user_id
                )
            if matched is not None and matched.credit == rules.Credit.PRIMARY.value:
                matched.credit = rules.Credit.SECONDARY.value
                matched.version += 1
                await _void_open_reward(session, actor, matched, "credit_override")
            if referral.status == rules.Status.HIRED.value and referral.hire_date:
                await reward_service.on_hired(
                    session, referral, hire_date=referral.hire_date, probation_end=None
                )
    referral.duplicate_state = "decided"
    referral.version += 1
    decision = DuplicateDecision(
        id=new_id("dup"),
        tenant_id=referral.tenant_id,
        referral_id=referral.id,
        matched_referral_id=matched.id if matched else None,
        signals=[],
        outcome=data.outcome,
        decided_by=actor.user_id,
        reason=data.reason,
    )
    session.add(decision)
    for affected in {r.referrer_member_id for r in (referral, matched) if r is not None}:
        member = await session.get(Member, affected)
        if member is not None:
            queue(
                session,
                tenant_id=referral.tenant_id,
                template="moaref.credit_decided",
                recipient="member",
                ref=member.id,
                channels=member_channels(member.channel_links),
                data={"decision_id": decision.id},
                key=f"credit:{decision.id}:{member.id}",
            )
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.duplicate_decision",
        target=referral.id,
        details={"outcome": data.outcome, "decision_id": decision.id},
    )
    return decision


async def _void_open_reward(
    session: AsyncSession, actor: Actor, referral: Referral, reason: str
) -> None:
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is not None and reward.status in {"pending_probation", "eligible", "approved"}:
        await reward_service.transition(
            session, reward, "void", actor_type="user", actor_id=actor.user_id, reason=reason
        )
        reward.reason = reason


async def record_panel_exclusion(
    session: AsyncSession, actor: Actor, referral: Referral, method: str, note: str | None
) -> ConflictCheck:
    check = await session.get(ConflictCheck, referral.id)
    if check is None:
        check = ConflictCheck(
            referral_id=referral.id, tenant_id=referral.tenant_id, flags=list(referral.flags)
        )
        session.add(check)
    check.panel_exclusion, check.confirmed_by = method, actor.user_id
    if note:
        check.review_reason = check.review_reason or note
    await _refresh_reward(session, referral)
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.panel_exclusion",
        target=referral.id,
        details={"method": method},
    )
    return check


async def review_conflict(
    session: AsyncSession, actor: Actor, referral: Referral, decision: str, reason: str
) -> ConflictCheck:
    check = await session.get(ConflictCheck, referral.id)
    if check is None or not check.flags:
        raise Problem(409, "conflict", "This referral has no conflict flags")
    check.review_state, check.review_reason, check.reviewed_by = decision, reason, actor.user_id
    if decision == "dismissed" and check.panel_exclusion == "pending":
        check.panel_exclusion = "not_needed"
    await _refresh_reward(session, referral)
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.conflict_review",
        target=referral.id,
        details={"decision": decision},
    )
    return check


async def _refresh_reward(session: AsyncSession, referral: Referral) -> None:
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    if reward is not None:
        await reward_service.refresh_hold(session, reward, referral)


async def assign(
    session: AsyncSession, actor: Actor, referral: Referral, user_id: str | None
) -> Referral:
    referral.review_owner_user_id = user_id
    referral.version += 1
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.assign",
        target=referral.id,
    )
    return referral


async def add_note(session: AsyncSession, actor: Actor, referral: Referral, body: str) -> NoteOut:
    note = ReferralNote(
        id=new_id("note"),
        tenant_id=referral.tenant_id,
        referral_id=referral.id,
        author_user_id=actor.user_id,
        body_enc=seal(referral.tenant_id, body),
        created_at=now(),
    )
    session.add(note)
    return NoteOut(id=note.id, author_user_id=actor.user_id, body=body, created_at=note.created_at)


async def notes(session: AsyncSession, referral: Referral) -> list[NoteOut]:
    rows = (
        await session.scalars(
            select(ReferralNote)
            .where(ReferralNote.referral_id == referral.id)
            .order_by(ReferralNote.created_at)
        )
    ).all()
    return [
        NoteOut(
            id=n.id,
            author_user_id=n.author_user_id,
            body=unseal_text(n.tenant_id, n.body_enc) or "",
            created_at=n.created_at,
        )
        for n in rows
    ]


async def resend(session: AsyncSession, actor: Actor, referral: Referral) -> None:
    from moaref_api.services import sync as sync_service

    if referral.status in rules.UNCONFIRMED or referral.credit != rules.Credit.PRIMARY.value:
        raise Problem(409, "conflict", "Only confirmed primary referrals are delivered")
    job = await get_or_404(session, ReferableJob, referral.job_id)
    await sync_service.enqueue(session, referral, job, kind="create", force=True)
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.resend",
        target=referral.id,
    )


async def bulk(session: AsyncSession, actor: Actor, data: ReferralBulkIn) -> BulkRewardsOut:
    """Up to 100 referrals, each in its own savepoint with its own result."""
    if data.action == "status" and data.status is None:
        raise Problem(422, "validation-error", "Invalid input", detail="status is required")
    results: list[BulkResult] = []
    for referral_id in dict.fromkeys(data.referral_ids):
        try:
            async with session.begin_nested():
                referral = await get_or_404(session, Referral, referral_id, lock=True)
                await ensure_visible(session, actor, referral)
                match data.action:
                    case "status":
                        await change_status(
                            session,
                            actor,
                            referral,
                            StatusChangeIn(status=data.status or "in_review", reason=data.reason),
                        )
                    case "resend":
                        await resend(session, actor, referral)
                    case "assign":
                        await assign(session, actor, referral, data.user_id)
                results.append(BulkResult(id=referral_id, ok=True, status=referral.status))
        except Problem as exc:
            results.append(BulkResult(id=referral_id, ok=False, problem=exc.slug))
    return BulkRewardsOut(items=results)


# --- reading ---------------------------------------------------------------------------------


async def ensure_visible(session: AsyncSession, actor: Actor, referral: Referral) -> None:
    """404 for anything the caller may not see: unconfirmed referrals, other managers' jobs."""
    if referral.status in rules.UNCONFIRMED:
        raise Problem(404, "not-found", "Not found")
    if actor.is_recruiter:
        return
    if actor.has("org:manager"):
        job = await session.get(ReferableJob, referral.job_id)
        if job is not None and job.hiring_manager_user_id == actor.user_id:
            return
    if actor.has("org:approver"):
        has_reward = await session.scalar(
            select(func.count()).select_from(Reward).where(Reward.referral_id == referral.id)
        )
        if has_reward:
            return
    raise Problem(404, "not-found", "Not found")


def scope_query(stmt: Select[Any], actor: Actor) -> Select[Any]:
    stmt = stmt.where(Referral.confirmed_at.is_not(None))
    if actor.is_recruiter:
        return stmt
    if actor.has("org:manager"):
        return stmt.where(
            Referral.job_id.in_(
                select(ReferableJob.id).where(ReferableJob.hiring_manager_user_id == actor.user_id)
            )
        )
    return stmt.where(Referral.id.in_(select(Reward.referral_id)))


COARSE_TO_STATUSES: dict[str, tuple[str, ...]] = {
    "received": ("submitted",),
    "in_review": ("in_review",),
    "interviewing": ("interviewing", "offer"),
    "hired": ("hired",),
    "closed": ("not_selected", "withdrawn", "duplicate"),
}


def filtered(stmt: Select[Any], tenant_id: str, filters: dict[str, Any]) -> Select[Any]:
    conditions: list[Any] = []
    if filters.get("status"):
        conditions.append(Referral.status.in_(filters["status"]))
    if filters.get("coarse_status"):
        conditions.append(Referral.status.in_(COARSE_TO_STATUSES.get(filters["coarse_status"], ())))
    conditions.extend(
        getattr(Referral, key) == filters[key]
        for key in ("job_id", "program_id", "campaign_id", "duplicate_state", "referrer_member_id")
        if filters.get(key)
    )
    if filters.get("relationship"):
        conditions.append(Referral.relationship["kind"].astext == filters["relationship"])
    if filters.get("flag"):
        conditions.append(Referral.flags.contains([filters["flag"]]))
    if filters.get("review_owner") == "none":
        conditions.append(Referral.review_owner_user_id.is_(None))
    elif filters.get("review_owner"):
        conditions.append(Referral.review_owner_user_id == filters["review_owner"])
    if filters.get("created_from"):
        conditions.append(Referral.referred_at >= filters["created_from"])
    if filters.get("created_to"):
        conditions.append(Referral.referred_at < filters["created_to"])
    if filters.get("sync_state"):
        conditions.append(Referral.ats["state"].astext == filters["sync_state"])
    if filters.get("q"):
        words = contacts.name_tokens(filters["q"])
        if not words and filters["q"].strip():
            # An input with no searchable words must not reveal the whole queue.
            conditions.append(false())
        # Match each complete name token. An initial alef can be typed either way.
        # Reuse the existing tenant-specific index, including historical spellings.
        for word in words:
            alternatives = [word]
            if word.startswith(("آ", "ا")):
                alternatives.append(("ا" if word.startswith("آ") else "آ") + word[1:])
            conditions.append(
                or_(
                    *(
                        Referral.name_index.contains(
                            contacts.query_index(secret(), tenant_id, variant)
                        )
                        for variant in alternatives
                    )
                )
            )
    if filters.get("waiting_more_than_days"):
        cutoff = now() - timedelta(days=int(filters["waiting_more_than_days"]))
        conditions.append(Referral.status_changed_at < cutoff)
        conditions.append(Referral.status.in_(tuple(rules.OPEN)))
    return stmt.where(*conditions)


async def list_referrals(
    session: AsyncSession,
    actor: Actor,
    filters: dict[str, Any],
    *,
    sort: str,
    limit: int,
    cursor: str | None,
) -> tuple[list[ReferralListItem], str | None, int]:
    stmt = filtered(scope_query(select(Referral), actor), actor.org_id, filters)
    total = await total_of(session, stmt)
    if sort == "days_in_status":
        rows, next_cursor = await paginate(
            session,
            stmt,
            created_at=Referral.status_changed_at,
            id_=Referral.id,
            limit=limit,
            cursor=cursor,
            ascending=True,
        )
    else:
        rows, next_cursor = await paginate(
            session,
            stmt,
            created_at=Referral.created_at,
            id_=Referral.id,
            limit=limit,
            cursor=cursor,
        )
    return await items(session, actor, list(rows)), next_cursor, total


async def items(
    session: AsyncSession, actor: Actor, rows: list[Referral]
) -> list[ReferralListItem]:
    jobs = await _by_id(session, ReferableJob, {r.job_id for r in rows})
    members = await _by_id(session, Member, {r.referrer_member_id for r in rows})
    programs = await _by_id(session, Program, {r.program_id for r in rows})
    return [
        _item(
            actor,
            r,
            jobs.get(r.job_id),
            members.get(r.referrer_member_id),
            programs.get(r.program_id),
        )
        for r in rows
    ]


async def _by_id[M](session: AsyncSession, model: type[M], ids: set[str]) -> dict[str, M]:
    if not ids:
        return {}
    found = (await session.scalars(select(model).where(model.id.in_(ids)))).all()  # type: ignore[attr-defined]
    return {row.id: row for row in found}  # type: ignore[attr-defined]


def _referrer_visible(actor: Actor, program: Program | None) -> bool:
    if actor.is_recruiter or actor.has("org:approver"):
        return True
    return program is not None and program.referrer_visibility == "hiring_team"


def _candidate_view(actor: Actor, referral: Referral, *, detail: bool) -> dict[str, Any]:
    data = unseal(referral.tenant_id, referral.candidate_enc) or {}
    view: dict[str, Any] = {"has_resume": bool(referral.resume_file_id)}
    if referral.anonymized:
        return {**view, "name": None, "anonymized": True}
    if actor.is_recruiter:
        view["name"] = data.get("name")
        if detail:
            view["mobile"], view["email"] = data.get("mobile"), data.get("email")
    elif actor.has("org:manager"):
        view["name"] = data.get("name")  # résumé yes, contact never
    else:
        view["name"] = referral.candidate_display
        view["has_resume"] = False
    return view


def _item(
    actor: Actor,
    referral: Referral,
    job: ReferableJob | None,
    member: Member | None,
    program: Program | None,
) -> ReferralListItem:
    relationship = referral.relationship or {}
    ats = referral.ats or None
    return ReferralListItem(
        id=referral.id,
        status=referral.status,
        coarse_status=rules.coarse_status(rules.Status(referral.status)).value,
        job=JobRef(id=referral.job_id, title=job.title if job else ""),
        candidate=_candidate_view(actor, referral, detail=False),
        referrer=(
            {"member_id": member.id, "name": member.name}
            if member is not None and _referrer_visible(actor, program)
            else None
        ),
        mode=referral.mode,
        relationship=(
            {
                "kind": relationship.get("kind"),
                "candidate_flagged": bool(relationship.get("candidate_flagged")),
            }
            if relationship
            else None
        ),
        flags=list(referral.flags),
        duplicate_state=referral.duplicate_state,
        review_owner_user_id=referral.review_owner_user_id,
        ats=(
            {
                "connection_id": ats.get("connection_id"),
                "kind": ats.get("kind"),
                "state": ats.get("state"),
                "synced_at": ats.get("synced_at"),
            }
            if ats
            else None
        ),
        referred_at=referral.referred_at,
        confirmed_at=referral.confirmed_at,
        days_in_status=max((now() - referral.status_changed_at).days, 0),
    )


async def detail(session: AsyncSession, actor: Actor, referral: Referral) -> ReferralDetail:
    await ensure_visible(session, actor, referral)
    job = await session.get(ReferableJob, referral.job_id)
    member = await session.get(Member, referral.referrer_member_id)
    program = await session.get(Program, referral.program_id)
    base = _item(actor, referral, job, member, program)
    check = await session.get(ConflictCheck, referral.id)
    history = (
        await session.scalars(
            select(ReferralStatusChange)
            .where(ReferralStatusChange.referral_id == referral.id)
            .order_by(ReferralStatusChange.at, ReferralStatusChange.id)
        )
    ).all()
    reward = await session.scalar(select(Reward).where(Reward.referral_id == referral.id))
    endorsement = (
        unseal_text(referral.tenant_id, referral.endorsement_enc)
        if _referrer_visible(actor, program)
        else None
    )
    change = history[-1] if history else None
    return ReferralDetail(
        **{**base.model_dump(), "candidate": _candidate_view(actor, referral, detail=True)},
        endorsement=endorsement,
        has_resume=bool(referral.resume_file_id)
        and (actor.is_recruiter or actor.has("org:manager")),
        extraction=referral.extraction if actor.is_recruiter else None,
        conflict=(
            {
                "flags": check.flags,
                "review_state": check.review_state,
                "review_reason": check.review_reason,
                "panel_exclusion": check.panel_exclusion,
                "blocks_progress": blocked(check),
            }
            if check is not None
            else None
        ),
        history=[
            {
                "from": h.from_status,
                "to": h.to_status,
                "source": h.source,
                "actor": h.actor if actor.is_recruiter else None,
                "reason": h.reason if actor.is_recruiter else None,
                "undone": h.undone,
                "at": h.at,
            }
            for h in history
        ],
        reward=(
            {
                "id": reward.id,
                "status": reward.status,
                "amount": money(reward.amount_irr),
                "eligible_at": reward.eligible_at,
            }
            if reward is not None
            else None
        ),
        hire_date=referral.hire_date,
        version=referral.version,
        can_undo=actor.is_recruiter and undoable(change),
    )


async def resume_url(
    session: AsyncSession, platform: Platform, actor: Actor, referral: Referral
) -> str:
    """60-second link; every view is audited."""
    await ensure_visible(session, actor, referral)
    if not (actor.is_recruiter or actor.has("org:manager")) or not referral.resume_file_id:
        raise Problem(404, "not-found", "Not found")
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        agent=actor.principal.agent,
        action="referral.resume_viewed",
        target=referral.id,
    )
    return await platform.file_url(referral.resume_file_id, ttl_seconds=60)


async def review_queue(session: AsyncSession, actor: Actor) -> list[QueueItem]:
    """Possible duplicates, unreviewed conflict flags and relationships the candidate flagged."""
    out: list[QueueItem] = []
    suggested = (
        await session.scalars(
            select(Referral)
            .where(Referral.duplicate_state == "suggested", Referral.confirmed_at.is_not(None))
            .order_by(Referral.status_changed_at)
            .limit(200)
        )
    ).all()
    conflicted = (
        await session.scalars(
            select(Referral)
            .join(ConflictCheck, ConflictCheck.referral_id == Referral.id)
            .where(
                ConflictCheck.review_state == "pending",
                func.jsonb_array_length(ConflictCheck.flags) > 0,
                Referral.status.in_(tuple(rules.OPEN | {rules.Status.HIRED})),
            )
            .order_by(Referral.confirmed_at)
            .limit(200)
        )
    ).all()
    flagged = (
        await session.scalars(
            select(Referral)
            .where(
                Referral.relationship["candidate_flagged"].astext == "true",
                Referral.relationship["reviewed"].astext.is_(None),
                Referral.confirmed_at.is_not(None),
            )
            .order_by(Referral.confirmed_at)
            .limit(200)
        )
    ).all()
    jobs = await _by_id(
        session, ReferableJob, {r.job_id for r in [*suggested, *conflicted, *flagged]}
    )
    for kind, rows in (
        ("duplicate_suggested", suggested),
        ("conflict", conflicted),
        ("relationship_flagged", flagged),
    ):
        for r in rows:
            job = jobs.get(r.job_id)
            out.append(
                QueueItem(
                    kind=kind,
                    referral_id=r.id,
                    job=JobRef(id=r.job_id, title=job.title if job else ""),
                    flags=list(r.flags),
                    since=r.confirmed_at or r.referred_at,
                )
            )
    return out


async def review_relationship(
    session: AsyncSession, actor: Actor, referral: Referral, decision: str, reason: str
) -> Referral:
    """HR closes the "relationship flagged by the candidate" item; the reward hold follows."""
    relationship = dict(referral.relationship or {})
    relationship["reviewed"] = {"decision": decision, "by": actor.user_id, "at": now().isoformat()}
    if decision == "dismissed":
        relationship["candidate_flagged"] = False
    referral.relationship = relationship
    referral.version += 1
    await _refresh_reward(session, referral)
    audit(
        session,
        tenant_id=referral.tenant_id,
        actor=actor.user_id,
        action="referral.relationship_review",
        target=referral.id,
        details={"decision": decision, "reason_length": len(reason)},
    )
    return referral


# --- telling referrers --------------------------------------------------------------------------


async def notify_status_changes(session: AsyncSession, *, at: datetime | None = None) -> int:
    """Worker loop (system session): tell referrers about coarse status changes HR can no longer
    undo — only when the candidate allowed it; more than 3 at once become one summary."""
    moment = at or now()
    pending = (
        await session.scalars(
            select(ReferralStatusChange)
            .where(ReferralStatusChange.notified.is_(False))
            .order_by(ReferralStatusChange.at)
            .limit(500)
            .with_for_update(skip_locked=True)
        )
    ).all()
    by_member: dict[tuple[str, str], list[tuple[Referral, str]]] = {}
    handled = 0
    for change in pending:
        if change.source == "hr" and not change.undone and moment - change.at < UNDO_WINDOW:
            continue
        change.notified = True
        handled += 1
        if change.undone or change.from_status is None:
            continue
        previous = rules.Status(change.from_status)
        current = rules.Status(change.to_status)
        if previous in rules.UNCONFIRMED or current in rules.UNCONFIRMED:
            continue
        before, after = rules.coarse_status(previous), rules.coarse_status(current)
        if before == after or current == rules.Status.DUPLICATE:
            continue
        referral = await session.get(Referral, change.referral_id)
        if referral is None or referral.credit != rules.Credit.PRIMARY.value:
            continue
        view = rules.referrer_view(current, referral.referrer_can_see_status)
        if view == rules.Coarse.HIDDEN:
            continue
        by_member.setdefault((referral.tenant_id, referral.referrer_member_id), []).append(
            (referral, view.value)
        )
    for (tenant_id, member_id), updates in by_member.items():
        member = await session.get(Member, member_id)
        if member is None or member.status != "active":
            continue
        channels = member_channels(member.channel_links)
        if len(updates) > 3:
            queue(
                session,
                tenant_id=tenant_id,
                template="moaref.referral_status_digest",
                recipient="member",
                ref=member.id,
                channels=channels,
                data={"updates": [{"referral_id": r.id, "coarse_status": v} for r, v in updates]},
                key=f"digest:{member.id}:{moment.isoformat()}",
            )
            continue
        for referral, coarse in updates:
            queue(
                session,
                tenant_id=tenant_id,
                template="moaref.referral_status",
                recipient="member",
                ref=member.id,
                channels=channels,
                data={"referral_id": referral.id, "coarse_status": coarse},
                key=f"status:{referral.id}:{coarse}",
            )
    return handled
