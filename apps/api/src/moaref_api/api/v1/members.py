"""Members and invitations (product doc §6 "members and invitations")."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import func, select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import BULK, HR_READ, HR_WRITE
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.db import SessionMaker
from moaref_api.deps import PlatformDep, TenantDB, get_sessionmaker
from moaref_api.errors import Problem, problem_responses
from moaref_api.events.outbox import audit, emit
from moaref_api.idempotency import IdempotentRoute
from moaref_api.ids import new_id
from moaref_api.models.member import InviteLink, Member, MemberInvitation, ShareLink
from moaref_api.models.ops import ImportJob
from moaref_api.models.program import Program
from moaref_api.models.referral import Referral
from moaref_api.models.reward import PointsEntry
from moaref_api.pagination import Cursor, Limit, Page, exact_text, paginate, search_page, total_of
from moaref_api.schemas.jobs import ImportJobOut
from moaref_api.schemas.members import (
    InviteLinkIn,
    InviteLinkOut,
    JoinIn,
    JoinOut,
    MemberBulkIn,
    MemberImportIn,
    MemberIn,
    MemberOut,
    MemberPatch,
    ReasonIn,
)
from moaref_api.schemas.rewards import BulkResult, BulkRewardsOut, PointsAdjustIn
from moaref_api.security import CurrentPrincipal
from moaref_api.services import members as service
from moaref_api.services import programs as program_service
from moaref_api.services.common import get_or_404, now
from moaref_api.services.exports import INTERNAL_JOBS
from moaref_api.settings import get_settings
from moaref_common.persian import normalize_text, to_latin_digits

router = APIRouter(tags=["members"], route_class=IdempotentRoute)

HR = requires("moaref.members:write", "org:hr")
HR_VIEW = requires("moaref.members:read", "org:hr")
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]


async def members_out(session: TenantDB, rows: Sequence[Member]) -> list[MemberOut]:
    ids = [m.id for m in rows]
    if not ids:
        return []

    async def grouped(stmt: object) -> dict[str, int]:
        return {k: int(v) for k, v in (await session.execute(stmt)).all()}  # type: ignore[call-overload]

    links = await grouped(
        select(ShareLink.member_id, func.count())
        .where(ShareLink.member_id.in_(ids), ShareLink.revoked_at.is_(None))
        .group_by(ShareLink.member_id)
    )
    referrals = await grouped(
        select(Referral.referrer_member_id, func.count())
        .where(Referral.referrer_member_id.in_(ids), Referral.confirmed_at.is_not(None))
        .group_by(Referral.referrer_member_id)
    )
    hires = await grouped(
        select(Referral.referrer_member_id, func.count())
        .where(Referral.referrer_member_id.in_(ids), Referral.status == "hired")
        .group_by(Referral.referrer_member_id)
    )
    points = await grouped(
        select(PointsEntry.member_id, func.sum(PointsEntry.points))
        .where(PointsEntry.member_id.in_(ids))
        .group_by(PointsEntry.member_id)
    )
    invitations = {
        i.member_id: i
        for i in (
            await session.scalars(
                select(MemberInvitation)
                .where(MemberInvitation.member_id.in_(ids))
                .order_by(MemberInvitation.created_at)
            )
        ).all()
    }
    programs = (await session.scalars(select(Program).where(Program.status == "active"))).all()
    out = []
    for m in rows:
        current = True
        for program in programs:
            if service.in_scope(program, m) and not await program_service.accepted_current(
                session, m.id, program
            ):
                current = False
                break
        invitation = invitations.get(m.id)
        out.append(
            MemberOut(
                id=m.id,
                name=m.name,
                employee_code=m.employee_code,
                department=m.department,
                status=m.status,
                resana_user_id=m.resana_user_id,
                joined_at=m.joined_at,
                left_at=m.left_at,
                suspension=m.suspension,
                bots=sorted(k for k, v in (m.channel_links or {}).items() if v),
                terms_current=current and bool(programs),
                invite=(
                    {
                        "channel": invitation.channel,
                        "status": invitation.status,
                        "sent_count": invitation.sent_count,
                        "expires_at": invitation.expires_at,
                    }
                    if invitation and m.status == "invited"
                    else None
                ),
                links=links.get(m.id, 0),
                referrals=referrals.get(m.id, 0),
                hires=hires.get(m.id, 0),
                points=points.get(m.id, 0),
                version=m.version,
                created_at=m.created_at,
            )
        )
    return out


@router.get("/members", summary="Members with their numbers", dependencies=[HR_READ])
async def list_members(
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    department: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[MemberOut]:
    stmt = select(Member)
    if status_filter:
        stmt = stmt.where(Member.status == status_filter)
    if department:
        stmt = stmt.where(exact_text(Member.department, department))
    if q:
        shown, following, total = await search_page(
            session,
            stmt,
            query=q,
            fields=(Member.name, Member.employee_code, Member.department),
            created_at=Member.created_at,
            id_=Member.id,
            limit=limit,
            cursor=cursor,
        )
        return Page(items=await members_out(session, shown), next_cursor=following, total=total)
    total = await total_of(session, stmt)
    rows, next_cursor = await paginate(
        session, stmt, created_at=Member.created_at, id_=Member.id, limit=limit, cursor=cursor
    )
    return Page(items=await members_out(session, rows), next_cursor=next_cursor, total=total)


@router.post(
    "/members",
    status_code=status.HTTP_201_CREATED,
    summary="Invite one member (SMS or email)",
    dependencies=[HR_WRITE],
)
async def invite_member(
    data: MemberIn, session: TenantDB, platform: PlatformDep, actor: Annotated[Actor, Depends(HR)]
) -> MemberOut:
    member = await service.invite(session, platform, actor, data)
    return (await members_out(session, [member]))[0]


@router.post(
    "/members/import",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Invite from CSV (up to 5,000 rows; dry run first)",
    dependencies=[HR_WRITE],
)
async def import_members(
    data: MemberImportIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> ImportJobOut:
    job = ImportJob(
        id=new_id("imp"),
        tenant_id=actor.org_id,
        kind="members",
        file_id=data.file_id,
        dry_run=data.dry_run,
        send_invites=data.send_invites,
        created_by=actor.user_id,
        created_at=now(),
        errors=[],
    )
    session.add(job)
    emit(
        session,
        type=INTERNAL_JOBS,
        subject=job.id,
        data={"kind": "members", "id": job.id},
        tenant_id=actor.org_id,
    )
    await session.flush()
    return ImportJobOut.model_validate(job)


@router.get("/members/import/{import_id}", summary="Import status and error file")
async def get_member_import(
    import_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> ImportJobOut:
    job = await get_or_404(session, ImportJob, import_id)
    if job.kind != "members":
        raise Problem(404, "not-found", "Not found")
    return ImportJobOut.model_validate(job)


@router.post(
    "/members/bulk",
    summary="Resend invites, move department or deactivate many members",
    dependencies=[BULK],
)
async def bulk_members(
    data: MemberBulkIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> BulkRewardsOut:
    results = []
    for member_id in dict.fromkeys(data.member_ids):
        try:
            async with session.begin_nested():
                member = await get_or_404(session, Member, member_id, lock=True)
                match data.action:
                    case "resend_invite":
                        await service.resend(session, actor, member)
                    case "set_department":
                        member.department = (
                            normalize_text(data.department) if data.department else None
                        )
                        member.version += 1
                    case "deactivate":
                        await service.mark_left(session, member, actor_id=actor.user_id)
                results.append(BulkResult(id=member_id, ok=True, status=member.status))
        except Problem as exc:
            results.append(BulkResult(id=member_id, ok=False, problem=exc.slug))
    return BulkRewardsOut(items=results)


@router.post(
    "/members/join",
    summary="Join with an invitation token or a domain link, after Sign in with Resana",
    responses=problem_responses(410),
)
async def join(
    data: JoinIn,
    principal: CurrentPrincipal,
    platform: PlatformDep,
    sessionmaker: Annotated[SessionMaker, Depends(get_sessionmaker)],
) -> JoinOut:
    if principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    return await service.join(sessionmaker, platform, principal.sub, data.token)


@router.get("/members/{member_id}", summary="A member")
async def get_member(
    member_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)], response: Response
) -> MemberOut:
    member = await get_or_404(session, Member, member_id)
    set_etag(response, member.version)
    return (await members_out(session, [member]))[0]


@router.patch(
    "/members/{member_id}",
    summary="Change department or code, or mark as left (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_member(
    member_id: str,
    patch: MemberPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
    if_match: IfMatch = None,
) -> MemberOut:
    member = await get_or_404(session, Member, member_id, lock=True)
    check_if_match(if_match, member.version)
    values = patch.model_dump(exclude_unset=True)
    if "department" in values:
        member.department = normalize_text(values["department"]) if values["department"] else None
    if "employee_code" in values:
        code = to_latin_digits(values["employee_code"] or "").strip() or None  # as on invite
        taken = select(Member.id).where(Member.employee_code == code, Member.id != member.id)
        if code and await session.scalar(taken):
            raise Problem(409, "conflict", "Another member has this employee code")
        member.employee_code = code
        member.name_search = service.search_key(member.name, member.employee_code)
    member.version += 1
    if values.get("status") == "left":
        await service.mark_left(session, member, actor_id=actor.user_id)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="member.update",
        target=member.id,
    )
    set_etag(response, member.version)
    return (await members_out(session, [member]))[0]


@router.post(
    "/members/{member_id}/resend-invite",
    summary="Send the invitation again (at most 3 times)",
    dependencies=[HR_WRITE],
)
async def resend_invite(
    member_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> MemberOut:
    member = await get_or_404(session, Member, member_id, lock=True)
    await service.resend(session, actor, member)
    return (await members_out(session, [member]))[0]


@router.post(
    "/members/{member_id}/suspend", summary="Suspend with a reason", dependencies=[HR_WRITE]
)
async def suspend_member(
    member_id: str, data: ReasonIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> MemberOut:
    member = await get_or_404(session, Member, member_id, lock=True)
    await service.suspend(session, actor, member, data.reason)
    return (await members_out(session, [member]))[0]


@router.post("/members/{member_id}/reinstate", summary="Lift a suspension", dependencies=[HR_WRITE])
async def reinstate_member(
    member_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> MemberOut:
    member = await get_or_404(session, Member, member_id, lock=True)
    await service.reinstate(session, actor, member)
    return (await members_out(session, [member]))[0]


@router.post(
    "/members/{member_id}/points-adjustments",
    status_code=status.HTTP_201_CREATED,
    summary="Adjust points by hand, with a reason (append-only ledger)",
    dependencies=[HR_WRITE],
)
async def adjust_points(
    member_id: str, data: PointsAdjustIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> MemberOut:
    member = await get_or_404(session, Member, member_id)
    session.add(
        PointsEntry(
            id=new_id("pts"),
            tenant_id=actor.org_id,
            member_id=member.id,
            referral_id=None,
            reason="adjustment",
            points=data.points,
            note=data.note,
            at=now(),
        )
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="points.adjust",
        target=member.id,
        details={"points": data.points},
    )
    await session.flush()
    return (await members_out(session, [member]))[0]


# --- invite links ----------------------------------------------------------------------------


def _link_out(link: InviteLink, token: str | None = None) -> InviteLinkOut:
    return InviteLinkOut(
        id=link.id,
        allowed_domains=link.allowed_domains,
        expires_at=link.expires_at,
        max_uses=link.max_uses,
        uses=link.uses,
        revoked_at=link.revoked_at,
        created_at=link.created_at,
        url=f"{get_settings().web_origin}/join/{token}" if token else None,
    )


@router.get("/invite-links", summary="Join links limited to company email domains")
async def list_invite_links(
    session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> list[InviteLinkOut]:
    rows = (await session.scalars(select(InviteLink).order_by(InviteLink.created_at.desc()))).all()
    return [_link_out(link) for link in rows]


@router.post(
    "/invite-links",
    status_code=status.HTTP_201_CREATED,
    summary="Create a join link (URL shown once)",
    dependencies=[HR_WRITE],
)
async def create_invite_link(
    data: InviteLinkIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> InviteLinkOut:
    link, token = await service.create_invite_link(session, actor, data)
    return _link_out(link, token)


@router.delete(
    "/invite-links/{link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a join link",
    dependencies=[HR_WRITE],
)
async def revoke_invite_link(
    link_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> None:
    link = await get_or_404(session, InviteLink, link_id, lock=True)
    if link.revoked_at is None:
        link.revoked_at = now()
        audit(
            session,
            tenant_id=actor.org_id,
            actor=actor.user_id,
            action="invite_link.revoke",
            target=link.id,
        )
