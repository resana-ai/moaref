"""Referable jobs and campaigns (product doc §6 "referable jobs", "campaigns"), plus file uploads
for CSV imports."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import BULK, HR_READ, HR_WRITE, per_user
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.deps import DraftsDep, PlatformDep, TenantDB
from moaref_api.errors import Problem, problem_responses
from moaref_api.events.outbox import emit
from moaref_api.idempotency import IdempotentRoute, database_receipt
from moaref_api.ids import new_id
from moaref_api.job_receipts import create_once
from moaref_api.models.ops import ImportJob
from moaref_api.models.program import Campaign, OrgSettings, Program, ReferableJob
from moaref_api.pagination import Cursor, Limit, Page, exact_text, paginate, search_page, total_of
from moaref_api.schemas.drafts import AnnouncementDraftIn, AnnouncementDraftOut
from moaref_api.schemas.jobs import (
    AnnounceIn,
    AnnounceOut,
    BulkOut,
    CampaignIn,
    CampaignOut,
    CampaignPatch,
    CampaignStats,
    EndIn,
    ImportJobOut,
    JobBulkIn,
    JobImportIn,
    JobIn,
    JobOut,
    JobPatch,
    JobStats,
    UploadIn,
    UploadOut,
)
from moaref_api.services import campaigns as campaign_service
from moaref_api.services import drafts as draft_service
from moaref_api.services import intake
from moaref_api.services import jobs as service
from moaref_api.services.common import get_or_404, now
from moaref_api.services.exports import INTERNAL_JOBS

router = APIRouter(route_class=IdempotentRoute)

RECRUITER = requires("moaref.jobs:write", "org:recruiter")
RECRUITER_VIEW = requires("moaref.jobs:read", "org:recruiter")
STATS = requires("moaref.jobs:read", "org:recruiter", "org:manager")
HR_CAMPAIGNS = requires("moaref.campaigns:write", "org:hr")
CAMPAIGNS_VIEW = requires("moaref.campaigns:read", "org:hr", "employee")
UPLOAD = requires("moaref.jobs:write", "org:recruiter", "org:hr")
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]


@router.post(
    "/uploads",
    status_code=status.HTTP_201_CREATED,
    tags=["imports"],
    summary="Upload URL for a CSV file (members, jobs or ATS statuses)",
    dependencies=[HR_WRITE],
)
async def create_upload(
    data: UploadIn, platform: PlatformDep, actor: Annotated[Actor, Depends(UPLOAD)]
) -> UploadOut:
    if data.content_type not in {"text/csv", "application/vnd.ms-excel", "text/plain"}:
        raise Problem(422, "invalid-file", "This file type is not accepted")
    upload = await platform.create_upload(
        filename=data.filename,
        # Windows names a .csv "application/vnd.ms-excel"; declared as CSV, Core reads Excel's
        # Windows-1256 and UTF-16 files and stores them as UTF-8
        content_type="text/plain" if data.content_type == "text/plain" else "text/csv",
        size=data.size,
        purpose="import",
        org_id=actor.org_id,
    )
    return UploadOut(
        file_id=upload.file_id, upload_url=upload.upload_url, expires_at=upload.expires_at
    )


# --- jobs ---------------------------------------------------------------------------------


@router.get("/jobs", tags=["jobs"], summary="Referable jobs", dependencies=[HR_READ])
async def list_jobs(
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    program_id: str | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    department: str | None = None,
    city: str | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Persian or Finglish")] = None,
) -> Page[JobOut]:
    stmt = select(ReferableJob).where(ReferableJob.status != "suggested")
    if program_id:
        stmt = stmt.where(ReferableJob.program_id == program_id)
    if status_filter:
        stmt = stmt.where(ReferableJob.status == status_filter)
    if department:
        stmt = stmt.where(exact_text(ReferableJob.department, department))
    if city:
        stmt = stmt.where(exact_text(ReferableJob.city, city))
    if q:
        shown, following, total = await search_page(
            session,
            stmt,
            query=q,
            fields=(ReferableJob.title, ReferableJob.department, ReferableJob.city),
            created_at=ReferableJob.created_at,
            id_=ReferableJob.id,
            limit=limit,
            cursor=cursor,
        )
        return Page(
            items=[await service.job_out(session, j) for j in shown],
            next_cursor=following,
            total=total,
        )
    total = await total_of(session, stmt)
    rows, next_cursor = await paginate(
        session,
        stmt,
        created_at=ReferableJob.created_at,
        id_=ReferableJob.id,
        limit=limit,
        cursor=cursor,
    )
    return Page(
        items=[await service.job_out(session, j) for j in rows],
        next_cursor=next_cursor,
        total=total,
    )


@router.post(
    "/jobs",
    status_code=status.HTTP_201_CREATED,
    tags=["jobs"],
    summary="Create a job",
    dependencies=[HR_WRITE],
)
@database_receipt
async def create_job(
    request: Request,
    data: JobIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(RECRUITER)],
    response: Response,
) -> JobOut:
    return await create_once(request, response, session, platform, actor, data)


@router.get(
    "/jobs/suggestions",
    tags=["jobs"],
    dependencies=[HR_READ],
    summary="Open Kadr, Core or Fori jobs not yet referable",
    description="Search titles, departments and cities before paging. The response remains an "
    "array. Continue using X-Next-Cursor with the same filters. X-Total-Count includes only "
    "visible suggestions that match.",
    responses={
        200: {
            "headers": {
                "X-Next-Cursor": {"schema": {"type": "string"}},
                "X-Total-Count": {"schema": {"type": "integer"}},
            }
        }
    },
)
async def job_suggestions(
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER_VIEW)],
    response: Response,
    source: Annotated[str | None, Query(pattern="^(kadr|core|fori)$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
    cursor: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    rows_from: Annotated[int | None, Query(ge=1, le=1_000_000)] = None,
) -> list[JobOut]:
    if cursor and rows_from is not None:
        raise Problem(422, "validation-error", "Choose cursor or rows_from")
    stmt = select(ReferableJob).where(
        ReferableJob.tenant_id == actor.org_id,
        ReferableJob.status == "suggested",
    )
    if source:
        stmt = stmt.where(ReferableJob.source == source)
    if q and q.strip():
        rows, following, total = await search_page(
            session,
            stmt,
            query=q.strip(),
            fields=(ReferableJob.title, ReferableJob.department, ReferableJob.city),
            created_at=ReferableJob.created_at,
            id_=ReferableJob.id,
            limit=limit,
            cursor=str(rows_from - 1) if rows_from is not None else cursor,
        )
    else:
        total = await total_of(session, stmt.with_only_columns(ReferableJob.id))
        if rows_from is not None:
            stmt = stmt.offset(rows_from - 1)
        rows, following = await paginate(
            session,
            stmt,
            created_at=ReferableJob.created_at,
            id_=ReferableJob.id,
            limit=limit,
            cursor=cursor,
        )
    response.headers["X-Total-Count"] = str(total)
    if following:
        response.headers["X-Next-Cursor"] = following
    # A suggestion has no program or referrals. Resolve rewards only after HR imports it.
    return [JobOut.model_validate(job) for job in rows]


@router.post(
    "/jobs/import",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["jobs"],
    summary="Import from CSV (dry run first) or accept Kadr/Core/Fori suggestions",
    dependencies=[HR_WRITE],
)
async def import_jobs(
    data: JobImportIn, session: TenantDB, actor: Annotated[Actor, Depends(RECRUITER)]
) -> ImportJobOut:
    await get_or_404(session, Program, data.program_id, lock=data.source != "csv")
    preview = data.dry_run if data.source == "csv" or "dry_run" in data.model_fields_set else False
    job = ImportJob(
        id=new_id("imp"),
        tenant_id=actor.org_id,
        kind="jobs",
        program_id=data.program_id,
        file_id=data.file_id,
        dry_run=preview,
        created_by=actor.user_id,
        created_at=now(),
        errors=[],
    )
    session.add(job)
    if data.source == "csv":
        if not data.file_id:
            raise Problem(422, "file-required", "Upload the file first", field="file_id")
        emit(
            session,
            type=INTERNAL_JOBS,
            subject=job.id,
            data={"kind": "jobs", "id": job.id},
            tenant_id=actor.org_id,
        )
    else:
        accepted = await service.import_suggestions(
            session,
            actor,
            data.program_id,
            data.suggestion_ids,
            source=data.source,
            versions=data.suggestion_versions,
            preview=preview,
        )
        job.rows_total, job.rows_ok = len(data.suggestion_ids), len(accepted)
        job.rows_failed = job.rows_total - job.rows_ok
        job.status, job.finished_at = "completed", now()
    await session.flush()
    return ImportJobOut.model_validate(job)


@router.get("/jobs/import/{import_id}", tags=["jobs"], summary="Import status and error file")
async def get_job_import(
    import_id: str, session: TenantDB, actor: Annotated[Actor, Depends(RECRUITER_VIEW)]
) -> ImportJobOut:
    job = await get_or_404(session, ImportJob, import_id)
    if job.kind != "jobs":
        raise Problem(404, "not-found", "Not found")
    return ImportJobOut.model_validate(job)


@router.post(
    "/jobs/bulk",
    tags=["jobs"],
    summary="Close, pause, open or re-rule many jobs",
    dependencies=[BULK],
)
async def bulk_jobs(
    data: JobBulkIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(RECRUITER)],
) -> BulkOut:
    return await service.bulk(session, platform, actor, data)


@router.get("/jobs/{job_id}", tags=["jobs"], summary="A job with its reward and counts")
async def get_job(
    job_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(RECRUITER_VIEW)],
    response: Response,
) -> JobOut:
    job = await get_or_404(session, ReferableJob, job_id)
    set_etag(response, job.version)
    return await service.job_out(session, job)


@router.patch(
    "/jobs/{job_id}",
    tags=["jobs"],
    summary="Edit, close or re-open a job (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_job(
    job_id: str,
    patch: JobPatch,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(RECRUITER)],
    response: Response,
    if_match: IfMatch = None,
) -> JobOut:
    job = await get_or_404(session, ReferableJob, job_id, lock=True)
    check_if_match(if_match, job.version)
    job = await service.update_job(session, platform, actor, job, patch)
    set_etag(response, job.version)
    return await service.job_out(session, job)


@router.delete(
    "/jobs/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["jobs"],
    summary="Delete a draft job",
    dependencies=[HR_WRITE],
)
async def delete_job(
    job_id: str, session: TenantDB, actor: Annotated[Actor, Depends(RECRUITER)]
) -> None:
    job = await get_or_404(session, ReferableJob, job_id, lock=True)
    await service.delete_job(session, actor, job)


@router.get(
    "/jobs/{job_id}/stats",
    tags=["jobs"],
    summary="Clicks, form starts, referrals and stages — no names",
)
async def job_stats(
    job_id: str, session: TenantDB, actor: Annotated[Actor, Depends(STATS)]
) -> JobStats:
    job = await get_or_404(session, ReferableJob, job_id)
    if not actor.is_recruiter and job.hiring_manager_user_id != actor.user_id:
        raise Problem(404, "not-found", "Not found")
    return await service.stats(session, job)


@router.get(
    "/jobs/{job_id}/preview",
    tags=["jobs"],
    summary="The referral page and card as candidates see them",
)
async def job_preview(
    job_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(RECRUITER_VIEW)],
) -> dict[str, Any]:
    job = await get_or_404(session, ReferableJob, job_id)
    info = await intake.company(
        platform, await session.get(OrgSettings, actor.org_id), actor.org_id
    )
    return {
        "company": info,
        "job": intake.job_public(job),
        "resume_required": job.resume_required,
        "consent": intake.consent_text(str(info["name"]), job.title, None),
    }


# --- campaigns ------------------------------------------------------------------------------


@router.get("/campaigns", tags=["campaigns"], summary="Campaigns (members see the active ones)")
async def list_campaigns(
    session: TenantDB,
    actor: Annotated[Actor, Depends(CAMPAIGNS_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    program_id: str | None = None,
) -> Page[CampaignOut]:
    stmt = select(Campaign)
    if program_id:
        stmt = stmt.where(Campaign.program_id == program_id)
    if not actor.is_hr:
        stmt = stmt.where(campaign_service.active_window())
    rows, next_cursor = await paginate(
        session, stmt, created_at=Campaign.created_at, id_=Campaign.id, limit=limit, cursor=cursor
    )
    return Page(
        items=[await campaign_service.campaign_out(session, c) for c in rows],
        next_cursor=next_cursor,
    )


@router.post(
    "/campaigns",
    status_code=status.HTTP_201_CREATED,
    tags=["campaigns"],
    summary="Create a campaign (multiplier or bonus; overlapping campaigns never stack)",
    dependencies=[HR_WRITE],
)
async def create_campaign(
    data: CampaignIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(HR_CAMPAIGNS)],
    response: Response,
) -> CampaignOut:
    campaign = await campaign_service.create(session, platform, actor, data)
    set_etag(response, campaign.version)
    return await campaign_service.campaign_out(session, campaign)


@router.get("/campaigns/{campaign_id}", tags=["campaigns"], summary="A campaign")
async def get_campaign(
    campaign_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(CAMPAIGNS_VIEW)],
    response: Response,
) -> CampaignOut:
    campaign = await get_or_404(session, Campaign, campaign_id)
    if not actor.is_hr and campaign_service.status_for(campaign) != "active":
        raise Problem(404, "not-found", "Not found")
    set_etag(response, campaign.version)
    return await campaign_service.campaign_out(session, campaign)


@router.patch(
    "/campaigns/{campaign_id}",
    tags=["campaigns"],
    summary="Edit a campaign (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_campaign(
    campaign_id: str,
    patch: CampaignPatch,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(HR_CAMPAIGNS)],
    response: Response,
    if_match: IfMatch = None,
) -> CampaignOut:
    campaign = await get_or_404(session, Campaign, campaign_id, lock=True)
    check_if_match(if_match, campaign.version)
    campaign = await campaign_service.update(session, platform, actor, campaign, patch)
    set_etag(response, campaign.version)
    return await campaign_service.campaign_out(session, campaign)


@router.delete(
    "/campaigns/{campaign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["campaigns"],
    summary="Delete a scheduled campaign",
    dependencies=[HR_WRITE],
)
async def delete_campaign(
    campaign_id: str, session: TenantDB, actor: Annotated[Actor, Depends(HR_CAMPAIGNS)]
) -> None:
    campaign = await get_or_404(session, Campaign, campaign_id, lock=True)
    await campaign_service.delete(session, actor, campaign)


@router.post(
    "/campaigns/{campaign_id}/announcement-draft",
    tags=["campaigns"],
    summary="Draft the announcement from the campaign's facts; HR edits it and saves it",
    dependencies=[Depends(per_user("ai-drafts", 10))],
)
async def announcement_draft(
    campaign_id: str,
    data: AnnouncementDraftIn,
    session: TenantDB,
    drafts: DraftsDep,
    actor: Annotated[Actor, Depends(HR_CAMPAIGNS)],
) -> AnnouncementDraftOut:
    """At most 500 characters naming the campaign's jobs, dates and reward change exactly as they
    are stored. Resana's AI layer drafts it when it can and the draft passes the rules (no number,
    date or link the campaign does not have, no words about who a person is); otherwise it is the
    ready-made text. Nothing is saved or sent: HR puts the text in the campaign's announcement."""
    campaign = await get_or_404(session, Campaign, campaign_id)
    return await draft_service.campaign_announcement(
        session, drafts, campaign, locale=data.locale, tone=data.tone
    )


@router.post(
    "/campaigns/{campaign_id}/end",
    tags=["campaigns"],
    summary="End early, with a reason",
    dependencies=[HR_WRITE],
)
async def end_campaign(
    campaign_id: str, data: EndIn, session: TenantDB, actor: Annotated[Actor, Depends(HR_CAMPAIGNS)]
) -> CampaignOut:
    campaign = await get_or_404(session, Campaign, campaign_id, lock=True)
    campaign = await campaign_service.end_early(session, actor, campaign, data.reason)
    return await campaign_service.campaign_out(session, campaign)


@router.post(
    "/campaigns/{campaign_id}/announce",
    tags=["campaigns"],
    summary="Without confirm: how many members would hear; with confirm: send",
    dependencies=[HR_WRITE],
)
async def announce_campaign(
    campaign_id: str,
    data: AnnounceIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(HR_CAMPAIGNS)],
) -> AnnounceOut:
    campaign = await get_or_404(session, Campaign, campaign_id, lock=True)
    return await campaign_service.announce(session, actor, campaign, data.confirm)


@router.get(
    "/campaigns/{campaign_id}/stats",
    tags=["campaigns"],
    summary="Effect against the 8 weeks before",
)
async def campaign_stats(
    campaign_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(requires("moaref.campaigns:read", "org:hr"))],
) -> CampaignStats:
    campaign = await get_or_404(session, Campaign, campaign_id)
    return await campaign_service.stats(session, campaign)
