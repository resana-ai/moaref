"""Referrals in the HR panel, the review queue and appeals (product doc §6 "referrals in the HR
panel"). Only referrals the candidate confirmed exist here."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import BULK, HR_READ, HR_WRITE
from moaref_api.deps import PlatformDep, TenantDB
from moaref_api.errors import Problem
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.referral import Appeal, Referral
from moaref_api.pagination import Cursor, Limit, Page, paginate, total_of
from moaref_api.schemas.common import PlausibleDate
from moaref_api.schemas.referrals import (
    AppealDecisionIn,
    AppealOut,
    AssignIn,
    ConflictReviewIn,
    DuplicateDecisionIn,
    NoteIn,
    NoteOut,
    PanelExclusionIn,
    QueueItem,
    ReferralBulkIn,
    ReferralDetail,
    ReferralListItem,
    ReferralStatus,
    RelationshipKind,
    ResumeUrlOut,
    StatusChangeIn,
)
from moaref_api.schemas.rewards import BulkRewardsOut
from moaref_api.services import appeals as appeal_service
from moaref_api.services import review
from moaref_api.services.common import get_or_404
from moaref_api.services.reports import at_midnight

router = APIRouter(tags=["referrals"], route_class=IdempotentRoute)

VIEW = requires("moaref.referrals:read", "org:recruiter", "org:manager", "org:approver")
WRITE = requires("moaref.referrals:write", "org:recruiter")
HR = requires("moaref.referrals:write", "org:hr")
HR_HUMAN = requires("moaref.referrals:write", "org:hr", human_only=True)
HR_VIEW = requires("moaref.referrals:read", "org:hr")


class RelationshipReviewIn(BaseModel):
    decision: str = Field(pattern="^(confirmed|dismissed)$")
    reason: str = Field(min_length=3, max_length=1000)


async def _visible(
    session: TenantDB, actor: Actor, referral_id: str, *, lock: bool = False
) -> Referral:
    referral = await get_or_404(session, Referral, referral_id, lock=lock)
    await review.ensure_visible(session, actor, referral)
    return referral


@router.get("/referrals", summary="Confirmed referrals with filters", dependencies=[HR_READ])
async def list_referrals(
    session: TenantDB,
    actor: Annotated[Actor, Depends(VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[list[ReferralStatus] | None, Query(alias="status")] = None,
    coarse_status: Annotated[
        str | None, Query(pattern="^(received|in_review|interviewing|hired|closed)$")
    ] = None,
    job_id: str | None = None,
    program_id: str | None = None,
    campaign_id: str | None = None,
    relationship: RelationshipKind | None = None,
    flag: Annotated[
        str | None, Query(pattern="^(family|hiring_manager|same_team|resume_removed)$")
    ] = None,
    duplicate_state: Annotated[str | None, Query(pattern="^(none|suggested|decided)$")] = None,
    referrer_member_id: str | None = None,
    review_owner: Annotated[str | None, Query(description="A user id, `me` or `none`")] = None,
    created_from: PlausibleDate | None = None,
    created_to: PlausibleDate | None = None,
    sync_state: Annotated[str | None, Query(pattern="^(board|pending|delivered|failed)$")] = None,
    q: Annotated[
        str | None, Query(max_length=80, description="Candidate name, Persian or Finglish")
    ] = None,
    sort: Annotated[str, Query(pattern="^(-created_at|days_in_status)$")] = "-created_at",
) -> Page[ReferralListItem]:
    filters = {
        "status": status_filter,
        "coarse_status": coarse_status,
        "job_id": job_id,
        "program_id": program_id,
        "campaign_id": campaign_id,
        "relationship": relationship,
        "flag": flag,
        "duplicate_state": duplicate_state,
        "referrer_member_id": referrer_member_id,
        "review_owner": actor.user_id if review_owner == "me" else review_owner,
        "created_from": at_midnight(created_from) if created_from else None,
        "created_to": at_midnight(created_to) + timedelta(days=1) if created_to else None,
        "sync_state": sync_state,
        "q": q if actor.is_recruiter else None,
    }
    items, next_cursor, total = await review.list_referrals(
        session, actor, filters, sort=sort, limit=limit, cursor=cursor
    )
    return Page(items=items, next_cursor=next_cursor, total=total)


@router.get(
    "/review-queue", summary="Possible duplicates, conflict flags and flagged relationships"
)
async def review_queue(
    session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> list[QueueItem]:
    return await review.review_queue(session, actor)


@router.post(
    "/referrals/bulk",
    summary="Status, resend or assignment for up to 100 referrals",
    dependencies=[BULK],
)
async def bulk_referrals(
    data: ReferralBulkIn, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> BulkRewardsOut:
    return await review.bulk(session, actor, data)


@router.get("/referrals/{referral_id}", summary="Details: résumé, relationship, conflicts, history")
async def get_referral(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(VIEW)]
) -> ReferralDetail:
    referral = await get_or_404(session, Referral, referral_id)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/status",
    summary="Change the status by hand (destinations none/email/csv, or a silent ATS)",
    dependencies=[HR_WRITE],
)
async def change_status(
    referral_id: str,
    data: StatusChangeIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.change_status(session, actor, referral, data)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/status/undo",
    summary="Undo the last manual change (10 minutes, before the referrer is told)",
    dependencies=[HR_WRITE],
)
async def undo_status(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.undo(session, actor, referral)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/duplicate-decision",
    summary="Decide a duplicate or override credit — a person, with a reason of 20+ characters",
    dependencies=[HR_WRITE],
)
async def duplicate_decision(
    referral_id: str,
    data: DuplicateDecisionIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_HUMAN)],
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.decide_duplicate(session, actor, referral, data)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/panel-exclusion",
    summary="Record how the referrer is kept off the evaluation panel",
    dependencies=[HR_WRITE],
)
async def panel_exclusion(
    referral_id: str,
    data: PanelExclusionIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.record_panel_exclusion(session, actor, referral, data.method, data.note)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/conflict-review",
    summary="Confirm or dismiss conflict flags",
    dependencies=[HR_WRITE],
)
async def conflict_review(
    referral_id: str,
    data: ConflictReviewIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.review_conflict(session, actor, referral, data.decision, data.reason)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/relationship-review",
    summary="Close a relationship the candidate flagged as wrong",
    dependencies=[HR_WRITE],
)
async def relationship_review(
    referral_id: str,
    data: RelationshipReviewIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.review_relationship(session, actor, referral, data.decision, data.reason)
    return await review.detail(session, actor, referral)


@router.post(
    "/referrals/{referral_id}/resend",
    summary="Deliver to the destination again",
    dependencies=[HR_WRITE],
)
async def resend(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.resend(session, actor, referral)
    return await review.detail(session, actor, referral)


@router.post("/referrals/{referral_id}/assign", summary="Set the reviewer", dependencies=[HR_WRITE])
async def assign(
    referral_id: str, data: AssignIn, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> ReferralDetail:
    referral = await _visible(session, actor, referral_id, lock=True)
    await review.assign(session, actor, referral, data.user_id)
    return await review.detail(session, actor, referral)


@router.get(
    "/referrals/{referral_id}/resume-url",
    summary="60-second link to the résumé; every view is audited",
)
async def resume_url(
    referral_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(VIEW)],
) -> ResumeUrlOut:
    referral = await get_or_404(session, Referral, referral_id)
    return ResumeUrlOut(
        url=await review.resume_url(session, platform, actor, referral), expires_in=60
    )


@router.get("/referrals/{referral_id}/notes", summary="Internal HR notes")
async def list_notes(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> list[NoteOut]:
    referral = await _visible(session, actor, referral_id)
    return await review.notes(session, referral)


@router.post(
    "/referrals/{referral_id}/notes",
    status_code=status.HTTP_201_CREATED,
    summary="Add a note (encrypted)",
    dependencies=[HR_WRITE],
)
async def add_note(
    referral_id: str, data: NoteIn, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> NoteOut:
    referral = await _visible(session, actor, referral_id)
    return await review.add_note(session, actor, referral, data.body)


# --- appeals ---------------------------------------------------------------------------------


@router.get("/appeals", tags=["appeals"], summary="Referrers' appeals")
async def list_appeals(
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[
        str | None, Query(alias="status", pattern="^(open|upheld|dismissed)$")
    ] = None,
) -> Page[AppealOut]:
    stmt = select(Appeal)
    if status_filter:
        stmt = stmt.where(Appeal.status == status_filter)
    rows, next_cursor = await paginate(
        session, stmt, created_at=Appeal.created_at, id_=Appeal.id, limit=limit, cursor=cursor
    )
    total = await total_of(session, stmt)
    return Page(
        items=[appeal_service.appeal_out(a) for a in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.post(
    "/appeals/{appeal_id}/decide",
    tags=["appeals"],
    summary="Uphold or dismiss, with a reason",
    dependencies=[HR_WRITE],
)
async def decide_appeal(
    appeal_id: str,
    data: AppealDecisionIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_HUMAN)],
) -> AppealOut:
    appeal = await get_or_404(session, Appeal, appeal_id, lock=True)
    if appeal.status != "open":
        raise Problem(409, "conflict", "This appeal has already been decided")
    return appeal_service.appeal_out(
        await appeal_service.decide(session, actor, appeal, data.decision, data.reason)
    )
