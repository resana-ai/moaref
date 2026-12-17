"""Rewards and payroll batches (product doc §6 "rewards and payroll")."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import BULK, HR_READ, HR_WRITE
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.deps import PlatformDep, TenantDB
from moaref_api.errors import Problem, problem_responses
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.member import Member
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import ConflictCheck, Referral
from moaref_api.models.reward import PayrollBatch, PayrollMapping, Reward, RewardEvent
from moaref_api.pagination import Cursor, Limit, Page, paginate, total_of
from moaref_api.schemas.common import PlausibleDate
from moaref_api.schemas.rewards import (
    BulkResult,
    BulkRewardsIn,
    BulkRewardsOut,
    ConfirmEmploymentIn,
    DecisionReasonIn,
    FileUrlOut,
    MappingPreviewOut,
    MarkPaidIn,
    NoteIn,
    PayrollBatchIn,
    PayrollBatchOut,
    PayrollBatchPatch,
    PayrollMappingIn,
    PayrollMappingOut,
    PayrollMappingPatch,
    RewardDetail,
    RewardForecast,
    RewardOut,
    RewardPatch,
)
from moaref_api.services import forecast as forecast_service
from moaref_api.services import payroll as payroll_service
from moaref_api.services import rewards as service
from moaref_api.services.common import get_or_404
from moaref_common.money import Money

router = APIRouter(route_class=IdempotentRoute)

VIEW = requires("moaref.rewards:read", "org:hr", "org:approver")
HR = requires("moaref.rewards:write", "org:hr")
RECRUITER = requires("moaref.rewards:write", "org:recruiter")
APPROVER = requires("moaref.rewards:write", "org:approver", human_only=True)
PAYROLL_VIEW = requires("moaref.payroll:read", "org:hr", "org:approver")
PAYROLL = requires("moaref.payroll:write", "org:hr")
PAYROLL_HUMAN = requires("moaref.payroll:write", "org:hr", human_only=True)
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]


async def reward_out(session: TenantDB, reward: Reward) -> RewardOut:
    member = await session.get(Member, reward.member_id)
    referral = await session.get(Referral, reward.referral_id)
    job = await session.get(ReferableJob, referral.job_id) if referral else None
    return RewardOut(
        id=reward.id,
        status=reward.status,
        referral_id=reward.referral_id,
        member_id=reward.member_id,
        referrer_name=member.name if member else None,
        job_title=job.title if job else None,
        program_id=reward.program_id,
        amount=Money(amount=reward.amount_irr),
        amount_snapshot=reward.amount_snapshot,
        hire_date=reward.hire_date,
        eligible_at=reward.eligible_at,
        eligibility_source=reward.eligibility_source,
        employment_confirmed_by=reward.employment_confirmed_by,
        employment_confirmed_at=reward.employment_confirmed_at,
        approved_by=reward.approved_by,
        approved_at=reward.approved_at,
        reason=reward.reason,
        payroll_batch_id=reward.payroll_batch_id,
        hold=reward.hold if service.hold_active(reward) else None,
        attention=reward.attention,
        version=reward.version,
        created_at=reward.created_at,
    )


async def reward_detail(session: TenantDB, reward: Reward) -> RewardDetail:
    base = await reward_out(session, reward)
    events = list(
        (
            await session.scalars(
                select(RewardEvent)
                .where(RewardEvent.reward_id == reward.id)
                .order_by(RewardEvent.at, RewardEvent.id)
            )
        ).all()
    )
    referral = await session.get(Referral, reward.referral_id)
    check = await session.get(ConflictCheck, reward.referral_id)
    return RewardDetail(
        **base.model_dump(),
        history=service.history_json(events),
        flags=list(referral.flags) if referral else [],
        panel_exclusion=check.panel_exclusion if check else None,
        relationship=(
            {
                "kind": (referral.relationship or {}).get("kind"),
                "candidate_flagged": bool((referral.relationship or {}).get("candidate_flagged")),
            }
            if referral
            else None
        ),
    )


@router.get("/rewards", tags=["rewards"], summary="Rewards with filters", dependencies=[HR_READ])
async def list_rewards(
    session: TenantDB,
    actor: Annotated[Actor, Depends(VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    due_before: PlausibleDate | None = None,
    program_id: str | None = None,
    member_id: str | None = None,
    on_hold: bool | None = None,
) -> Page[RewardOut]:
    stmt = select(Reward)
    if status_filter:
        stmt = stmt.where(Reward.status == status_filter)
    if due_before:
        stmt = stmt.where(Reward.eligible_at <= due_before)
    if program_id:
        stmt = stmt.where(Reward.program_id == program_id)
    if member_id:
        stmt = stmt.where(Reward.member_id == member_id)
    if on_hold is not None:
        active = Reward.hold["active"].astext == "true"
        stmt = stmt.where(active if on_hold else ~active | Reward.hold.is_(None))
    rows, next_cursor = await paginate(
        session, stmt, created_at=Reward.created_at, id_=Reward.id, limit=limit, cursor=cursor
    )
    total = await total_of(session, stmt)
    return Page(
        items=[await reward_out(session, r) for r in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.get(
    "/rewards/forecast",
    tags=["rewards"],
    summary="What was paid, what is owed now and what comes due, by Jalali month",
    dependencies=[HR_READ],
)
async def reward_forecast(
    session: TenantDB,
    actor: Annotated[Actor, Depends(VIEW)],
    ahead: Annotated[int, Query(ge=1, le=forecast_service.MAX_AHEAD)] = 6,
    back: Annotated[int, Query(ge=0, le=forecast_service.MAX_BACK)] = 3,
    program_id: str | None = None,
) -> RewardForecast:
    return await forecast_service.build(session, ahead=ahead, back=back, program_id=program_id)


@router.post(
    "/rewards/bulk-confirm-employment",
    tags=["rewards"],
    summary="Confirm employment for many due rewards (each checked on its own)",
    dependencies=[BULK],
)
async def bulk_confirm(
    data: BulkRewardsIn, session: TenantDB, actor: Annotated[Actor, Depends(RECRUITER)]
) -> BulkRewardsOut:
    results = []
    for reward_id in dict.fromkeys(data.reward_ids):
        try:
            async with session.begin_nested():
                reward = await get_or_404(session, Reward, reward_id, lock=True)
                await service.confirm_employment(
                    session, actor, reward, both_employed=True, note=data.note
                )
                results.append(BulkResult(id=reward_id, ok=True, status=reward.status))
        except Problem as exc:
            results.append(BulkResult(id=reward_id, ok=False, problem=exc.slug))
    return BulkRewardsOut(items=results)


@router.post(
    "/rewards/bulk-approve",
    tags=["rewards"],
    summary="Approve up to 50 rewards, with segregation of duties checked for each",
    dependencies=[BULK],
)
async def bulk_approve(
    data: BulkRewardsIn, session: TenantDB, actor: Annotated[Actor, Depends(APPROVER)]
) -> BulkRewardsOut:
    results = []
    for reward_id in dict.fromkeys(data.reward_ids):
        try:
            async with session.begin_nested():
                reward = await get_or_404(session, Reward, reward_id, lock=True)
                await service.approve(session, actor, reward, data.note)
                results.append(BulkResult(id=reward_id, ok=True, status=reward.status))
        except Problem as exc:
            results.append(BulkResult(id=reward_id, ok=False, problem=exc.slug))
    return BulkRewardsOut(items=results)


@router.get("/rewards/{reward_id}", tags=["rewards"], summary="Calculation and history")
async def get_reward(
    reward_id: str, session: TenantDB, actor: Annotated[Actor, Depends(VIEW)], response: Response
) -> RewardDetail:
    reward = await get_or_404(session, Reward, reward_id)
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


@router.patch(
    "/rewards/{reward_id}",
    tags=["rewards"],
    summary="Amend amount or due date before approval, with a reason (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def amend_reward(
    reward_id: str,
    patch: RewardPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
    if_match: IfMatch = None,
) -> RewardDetail:
    reward = await get_or_404(session, Reward, reward_id, lock=True)
    check_if_match(if_match, reward.version)
    await service.amend(
        session,
        actor,
        reward,
        amount_irr=patch.amount.amount if patch.amount else None,
        eligible_at=patch.eligible_at,
        reason=patch.reason,
    )
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


async def _act(session: TenantDB, reward_id: str, if_match: str | None) -> Reward:
    reward = await get_or_404(session, Reward, reward_id, lock=True)
    if if_match is not None:
        check_if_match(if_match, reward.version)
    return reward


@router.post(
    "/rewards/{reward_id}/confirm-employment",
    tags=["rewards"],
    summary="Both people still work here on the due date",
    responses=problem_responses(412),
    dependencies=[HR_WRITE],
)
async def confirm_employment(
    reward_id: str,
    data: ConfirmEmploymentIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER)],
    response: Response,
    if_match: IfMatch = None,
) -> RewardDetail:
    reward = await _act(session, reward_id, if_match)
    await service.confirm_employment(
        session, actor, reward, both_employed=data.both_employed, note=data.note
    )
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


@router.post(
    "/rewards/{reward_id}/approve",
    tags=["rewards"],
    summary="Approve — an approver who is neither the referrer nor the employment confirmer",
    responses=problem_responses(412),
    dependencies=[HR_WRITE],
)
async def approve_reward(
    reward_id: str,
    data: NoteIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(APPROVER)],
    response: Response,
    if_match: IfMatch = None,
) -> RewardDetail:
    reward = await _act(session, reward_id, if_match)
    await service.approve(session, actor, reward, data.note)
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


@router.post(
    "/rewards/{reward_id}/reject",
    tags=["rewards"],
    summary="Reject with a reason (appealable)",
    responses=problem_responses(412),
    dependencies=[HR_WRITE],
)
async def reject_reward(
    reward_id: str,
    data: DecisionReasonIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(APPROVER)],
    response: Response,
    if_match: IfMatch = None,
) -> RewardDetail:
    reward = await _act(session, reward_id, if_match)
    await service.reject(session, actor, reward, data.reason)
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


@router.post(
    "/rewards/{reward_id}/void",
    tags=["rewards"],
    summary="Void with a reason",
    responses=problem_responses(412),
    dependencies=[HR_WRITE],
)
async def void_reward(
    reward_id: str,
    data: DecisionReasonIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
    if_match: IfMatch = None,
) -> RewardDetail:
    reward = await _act(session, reward_id, if_match)
    await service.void(session, actor, reward, data.reason)
    set_etag(response, reward.version)
    return await reward_detail(session, reward)


@router.post(
    "/rewards/{reward_id}/hold",
    tags=["rewards"],
    summary="Hold with a reason",
    dependencies=[HR_WRITE],
)
async def hold_reward(
    reward_id: str, data: DecisionReasonIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> RewardDetail:
    reward = await _act(session, reward_id, None)
    await service.hold(session, actor, reward, data.reason)
    return await reward_detail(session, reward)


@router.post(
    "/rewards/{reward_id}/release",
    tags=["rewards"],
    summary="Release a hold",
    dependencies=[HR_WRITE],
)
async def release_reward(
    reward_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> RewardDetail:
    reward = await _act(session, reward_id, None)
    await service.release(session, actor, reward)
    return await reward_detail(session, reward)


# --- payroll ---------------------------------------------------------------------------------


@router.get("/payroll-batches", tags=["payroll"], summary="Payroll batches")
async def list_batches(
    session: TenantDB,
    actor: Annotated[Actor, Depends(PAYROLL_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
) -> Page[PayrollBatchOut]:
    rows, next_cursor = await paginate(
        session,
        select(PayrollBatch),
        created_at=PayrollBatch.created_at,
        id_=PayrollBatch.id,
        limit=limit,
        cursor=cursor,
    )
    return Page(
        items=[await payroll_service.batch_out(session, b) for b in rows], next_cursor=next_cursor
    )


@router.post(
    "/payroll-batches",
    status_code=status.HTTP_201_CREATED,
    tags=["payroll"],
    summary="Draft the month's batch from approved rewards with no hold",
    dependencies=[HR_WRITE],
)
async def create_batch(
    data: PayrollBatchIn, session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL)]
) -> PayrollBatchOut:
    batch = await payroll_service.create_batch(
        session,
        tenant_id=actor.org_id,
        actor_id=actor.user_id,
        period=data.period,
        mapping_id=data.mapping_id,
    )
    return await payroll_service.batch_out(session, batch, with_lines=True)


@router.get("/payroll-batches/{batch_id}", tags=["payroll"], summary="A batch with its lines")
async def get_batch(
    batch_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(PAYROLL_VIEW)],
    response: Response,
) -> PayrollBatchOut:
    batch = await get_or_404(session, PayrollBatch, batch_id)
    set_etag(response, batch.version)
    return await payroll_service.batch_out(session, batch, with_lines=True)


@router.patch(
    "/payroll-batches/{batch_id}",
    tags=["payroll"],
    summary="Add or remove rewards of a draft (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_batch(
    batch_id: str,
    patch: PayrollBatchPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(PAYROLL)],
    response: Response,
    if_match: IfMatch = None,
) -> PayrollBatchOut:
    batch = await get_or_404(session, PayrollBatch, batch_id, lock=True)
    check_if_match(if_match, batch.version)
    await payroll_service.patch_batch(
        session,
        actor,
        batch,
        add=patch.add_reward_ids,
        remove=patch.remove_reward_ids,
        mapping_id=patch.mapping_id,
    )
    set_etag(response, batch.version)
    return await payroll_service.batch_out(session, batch, with_lines=True)


@router.post(
    "/payroll-batches/{batch_id}/export",
    tags=["payroll"],
    summary="Render the file with a checksum (the same batch always gives the same file)",
    dependencies=[HR_WRITE],
)
async def export_batch(
    batch_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(PAYROLL_HUMAN)],
) -> PayrollBatchOut:
    batch = await get_or_404(session, PayrollBatch, batch_id, lock=True)
    await payroll_service.export(session, platform, actor, batch)
    return await payroll_service.batch_out(session, batch, with_lines=True)


@router.post(
    "/payroll-batches/{batch_id}/reopen",
    tags=["payroll"],
    summary="Reopen before payment: a new draft version takes over",
    dependencies=[HR_WRITE],
)
async def reopen_batch(
    batch_id: str, session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL_HUMAN)]
) -> PayrollBatchOut:
    batch = await get_or_404(session, PayrollBatch, batch_id, lock=True)
    successor = await payroll_service.reopen(session, actor, batch)
    return await payroll_service.batch_out(session, successor, with_lines=True)


@router.post(
    "/payroll-batches/{batch_id}/mark-paid",
    tags=["payroll"],
    summary="Payroll ran: mark paid, with per-reward exceptions",
    dependencies=[HR_WRITE],
)
async def mark_paid(
    batch_id: str,
    data: MarkPaidIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(PAYROLL_HUMAN)],
) -> PayrollBatchOut:
    batch = await get_or_404(session, PayrollBatch, batch_id, lock=True)
    await payroll_service.mark_paid(session, actor, batch, data.except_reward_ids)
    return await payroll_service.batch_out(session, batch, with_lines=True)


@router.get(
    "/payroll-batches/{batch_id}/file", tags=["payroll"], summary="15-minute link to the file"
)
async def batch_file(
    batch_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(PAYROLL_VIEW)],
) -> FileUrlOut:
    batch = await get_or_404(session, PayrollBatch, batch_id)
    return await payroll_service.file_url(platform, batch)


@router.get("/payroll-mappings", tags=["payroll"], summary="Column mappings of the payroll file")
async def list_mappings(
    session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL)]
) -> list[PayrollMappingOut]:
    rows = (await session.scalars(select(PayrollMapping).order_by(PayrollMapping.created_at))).all()
    return [payroll_service.mapping_out(m) for m in rows]


@router.post(
    "/payroll-mappings",
    status_code=status.HTTP_201_CREATED,
    tags=["payroll"],
    summary="Add a mapping",
    dependencies=[HR_WRITE],
)
async def create_mapping(
    data: PayrollMappingIn, session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL)]
) -> PayrollMappingOut:
    return payroll_service.mapping_out(await payroll_service.create_mapping(session, actor, data))


@router.patch(
    "/payroll-mappings/{mapping_id}",
    tags=["payroll"],
    summary="Edit a mapping (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_mapping(
    mapping_id: str,
    patch: PayrollMappingPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(PAYROLL)],
    response: Response,
    if_match: IfMatch = None,
) -> PayrollMappingOut:
    row = await get_or_404(session, PayrollMapping, mapping_id, lock=True)
    check_if_match(if_match, row.version)
    payroll_service.patch_mapping(row, patch)
    set_etag(response, row.version)
    return payroll_service.mapping_out(row)


@router.delete(
    "/payroll-mappings/{mapping_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["payroll"],
    summary="Delete an unused mapping",
    dependencies=[HR_WRITE],
)
async def delete_mapping(
    mapping_id: str, session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL)]
) -> None:
    row = await get_or_404(session, PayrollMapping, mapping_id, lock=True)
    await payroll_service.delete_mapping(session, actor, row)


@router.post(
    "/payroll-mappings/{mapping_id}/preview",
    tags=["payroll"],
    summary="A sample file with 3 made-up rows",
)
async def preview_mapping(
    mapping_id: str, session: TenantDB, actor: Annotated[Actor, Depends(PAYROLL)]
) -> MappingPreviewOut:
    row = await get_or_404(session, PayrollMapping, mapping_id)
    return payroll_service.preview(row)
