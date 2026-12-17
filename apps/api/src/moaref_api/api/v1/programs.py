"""Programs, reward rules and versioned terms (product doc §6 "programs, rules and terms")."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Response, status
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import HR_READ, HR_WRITE
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.deps import PlatformDep, TenantDB
from moaref_api.errors import Problem, problem_responses
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.program import Program, RewardRule, TermsVersion
from moaref_api.pagination import Cursor, Limit, Page, paginate
from moaref_api.schemas.common import MAX_INT
from moaref_api.schemas.programs import (
    AcceptanceOut,
    DuplicateIn,
    PreviewIn,
    PreviewOut,
    ProgramIn,
    ProgramOut,
    ProgramPatch,
    RuleIn,
    RuleOut,
    RulePatch,
    TermsDiff,
    TermsIn,
    TermsOut,
)
from moaref_api.services import programs as service
from moaref_api.services.common import get_or_404
from moaref_api.services.members import in_scope

router = APIRouter(tags=["programs"], route_class=IdempotentRoute)

HR = requires("moaref.programs:write", "org:hr")
HR_VIEW = requires("moaref.programs:read", "org:hr")
LIST = requires("moaref.programs:read", "org:hr", "org:recruiter", "employee")
TERMS_READ = requires("moaref.programs:read", "org:hr", "employee")
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]
Version = Annotated[int, Path(ge=1, le=MAX_INT)]


@router.get("/programs", summary="Programs", dependencies=[HR_READ])
async def list_programs(
    session: TenantDB,
    actor: Annotated[Actor, Depends(LIST)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> Page[ProgramOut]:
    stmt = select(Program)
    if status_filter:
        stmt = stmt.where(Program.status == status_filter)
    rows, next_cursor = await paginate(
        session, stmt, created_at=Program.created_at, id_=Program.id, limit=limit, cursor=cursor
    )
    if not (actor.is_hr or actor.is_recruiter):  # a referrer sees only their own programs
        rows = [p for p in rows if actor.member is not None and in_scope(p, actor.member)]
    return Page(
        items=[await service.program_out(session, p) for p in rows], next_cursor=next_cursor
    )


@router.post(
    "/programs",
    status_code=status.HTTP_201_CREATED,
    summary="Create a program (draft) with an optional default reward rule",
    dependencies=[HR_WRITE],
)
async def create_program(
    data: ProgramIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
) -> ProgramOut:
    program = await service.create_program(session, platform, actor, data)
    set_etag(response, program.version)
    return await service.program_out(session, program)


@router.get("/programs/{program_id}", summary="A program with its rules and terms version")
async def get_program(
    program_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_VIEW)],
    response: Response,
) -> ProgramOut:
    program = await get_or_404(session, Program, program_id)
    set_etag(response, program.version)
    return await service.program_out(session, program)


@router.patch(
    "/programs/{program_id}",
    summary="Edit a program (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_program(
    program_id: str,
    patch: ProgramPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
    if_match: IfMatch = None,
) -> ProgramOut:
    program = await get_or_404(session, Program, program_id, lock=True)
    check_if_match(if_match, program.version)
    service.apply_patch(program, patch)
    set_etag(response, program.version)
    return await service.program_out(session, program)


async def _status(session: TenantDB, actor: Actor, program_id: str, target: str) -> ProgramOut:
    program = await get_or_404(session, Program, program_id, lock=True)
    await service.set_status(session, actor, program, target)
    return await service.program_out(session, program)


@router.post(
    "/programs/{program_id}/activate",
    summary="Activate (needs published terms)",
    dependencies=[HR_WRITE],
)
async def activate_program(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> ProgramOut:
    return await _status(session, actor, program_id, "active")


@router.post(
    "/programs/{program_id}/pause",
    summary="Pause: links show a paused page",
    dependencies=[HR_WRITE],
)
async def pause_program(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> ProgramOut:
    return await _status(session, actor, program_id, "paused")


@router.post(
    "/programs/{program_id}/archive", summary="Archive (no open jobs)", dependencies=[HR_WRITE]
)
async def archive_program(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> ProgramOut:
    return await _status(session, actor, program_id, "archived")


@router.post(
    "/programs/{program_id}/duplicate",
    status_code=status.HTTP_201_CREATED,
    summary="Copy a program with its rules and terms, e.g. for a new year",
    dependencies=[HR_WRITE],
)
async def duplicate_program(
    program_id: str, data: DuplicateIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> ProgramOut:
    source = await get_or_404(session, Program, program_id)
    copy = await service.duplicate_program(session, actor, source, data.name)
    return await service.program_out(session, copy)


# --- reward rules -------------------------------------------------------------------------


@router.get("/programs/{program_id}/reward-rules", summary="Reward rules of a program")
async def list_rules(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> list[RuleOut]:
    await get_or_404(session, Program, program_id)
    return [
        await service.rule_out(session, r) for r in await service.program_rules(session, program_id)
    ]


@router.post(
    "/programs/{program_id}/reward-rules",
    status_code=status.HTTP_201_CREATED,
    summary="Add a rule: default, department or job",
    dependencies=[HR_WRITE],
)
async def create_rule(
    program_id: str,
    data: RuleIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
) -> RuleOut:
    program = await get_or_404(session, Program, program_id)
    rule = await service.create_rule(session, actor, program, data)
    set_etag(response, rule.version)
    return await service.rule_out(session, rule)


@router.patch(
    "/reward-rules/{rule_id}",
    summary="Edit a rule; only future rewards change (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_rule(
    rule_id: str,
    patch: RulePatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR)],
    response: Response,
    if_match: IfMatch = None,
) -> RuleOut:
    rule = await get_or_404(session, RewardRule, rule_id, lock=True)
    check_if_match(if_match, rule.version)
    service.patch_rule(rule, patch)
    set_etag(response, rule.version)
    return await service.rule_out(session, rule)


@router.delete(
    "/reward-rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a rule no reward used",
    dependencies=[HR_WRITE],
)
async def delete_rule(
    rule_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> None:
    rule = await get_or_404(session, RewardRule, rule_id, lock=True)
    await service.delete_rule(session, actor, rule)


@router.post(
    "/programs/{program_id}/reward-preview", summary="What a referral of a job made at a date earns"
)
async def reward_preview(
    program_id: str, data: PreviewIn, session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> PreviewOut:
    program = await get_or_404(session, Program, program_id)
    return await service.preview(session, program, data.job_id, data.at)


# --- terms ----------------------------------------------------------------------------------


def _terms_out(terms: TermsVersion) -> TermsOut:
    return TermsOut.model_validate(terms)


@router.get("/programs/{program_id}/terms", summary="Published versions of the terms")
async def list_terms(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(TERMS_READ)]
) -> list[TermsOut]:
    await get_or_404(session, Program, program_id)
    rows = (
        await session.scalars(
            select(TermsVersion)
            .where(TermsVersion.program_id == program_id)
            .order_by(TermsVersion.version.desc())
        )
    ).all()
    return [_terms_out(t) for t in rows]


@router.post(
    "/programs/{program_id}/terms",
    status_code=status.HTTP_201_CREATED,
    summary="Publish a new version (immutable); members may have to accept it again",
    dependencies=[HR_WRITE],
)
async def publish_terms(
    program_id: str, data: TermsIn, session: TenantDB, actor: Annotated[Actor, Depends(HR)]
) -> TermsOut:
    program = await get_or_404(session, Program, program_id, lock=True)
    return _terms_out(await service.publish_terms(session, actor, program, data))


@router.get("/programs/{program_id}/terms/{version}", summary="One version of the terms")
async def get_terms(
    program_id: str,
    version: Version,
    session: TenantDB,
    actor: Annotated[Actor, Depends(TERMS_READ)],
) -> TermsOut:
    return _terms_out(await service.get_terms(session, program_id, version))


@router.get(
    "/programs/{program_id}/terms/{version}/diff", summary="Changes against another version"
)
async def terms_diff(
    program_id: str,
    version: Version,
    session: TenantDB,
    actor: Annotated[Actor, Depends(TERMS_READ)],
    against: Annotated[int | None, Query(ge=1, le=MAX_INT)] = None,
) -> TermsDiff:
    new = await service.get_terms(session, program_id, version)
    base = against if against is not None else version - 1
    if base < 1 or base == version:
        raise Problem(422, "validation-error", "Invalid input", detail="against")
    old = await service.get_terms(session, program_id, base)
    return TermsDiff(
        program_id=program_id, version=version, against=base, diff=service.terms_diff(old, new)
    )


@router.get("/programs/{program_id}/acceptances", summary="Who accepted which version")
async def acceptances(
    program_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR_VIEW)]
) -> list[AcceptanceOut]:
    program = await get_or_404(session, Program, program_id)
    return await service.acceptances(session, program)
