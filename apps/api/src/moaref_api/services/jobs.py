"""Referable jobs (product doc §3 "referable jobs"): manual, CSV and suggestions from Kadr/Core."""

from collections import Counter
from datetime import timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import referrals as rules
from moaref_api.domain.csv_import import error_file, parse_jobs
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import LinkEvent, ShareLink
from moaref_api.models.ops import ImportJob
from moaref_api.models.program import Program, ReferableJob, RewardRule
from moaref_api.models.referral import Referral
from moaref_api.platform import Platform
from moaref_api.schemas.jobs import BulkItem, BulkOut, JobBulkIn, JobIn, JobOut, JobPatch, JobStats
from moaref_api.services import programs as program_service
from moaref_api.services.common import changes, count_of, enforce_limit, get_or_404, now
from moaref_api.services.notify import queue
from moaref_common.money import Money
from moaref_common.persian import normalize_text

log = structlog.get_logger()

JOB_STATUSES = {
    "draft": {"open"},
    "open": {"paused", "closed"},
    "paused": {"open", "closed"},
    "closed": set(),
}
# fields an edit may empty with null (on the others null leaves the value as it is)
CLEARABLE = frozenset(
    {
        "department",
        "city",
        "summary",
        "details_url",
        "hiring_manager_user_id",
        "recruiter_user_id",
        "rule_id",
        "ats_connection_id",
    }
)


def search_text(job: ReferableJob) -> str:
    return normalize_text(" ".join(filter(None, [job.title, job.department, job.city]))).casefold()


async def job_out(session: AsyncSession, job: ReferableJob, *, with_counts: bool = True) -> JobOut:
    out = JobOut.model_validate(job)
    _, snapshot = await program_service.compute_reward(session, job, now())
    if snapshot is not None:
        out.reward = Money(amount=snapshot.amount_irr)
        out.campaign_id = snapshot.campaign_id
    if with_counts:
        out.active_links = int(
            await session.scalar(
                count_of(ShareLink, ShareLink.job_id == job.id, ShareLink.revoked_at.is_(None))
            )
            or 0
        )
        out.open_referrals = int(
            await session.scalar(
                count_of(
                    Referral, Referral.job_id == job.id, Referral.status.in_(tuple(rules.OPEN))
                )
            )
            or 0
        )
    return out


async def _ensure_program(session: AsyncSession, program_id: str) -> Program:
    program = await get_or_404(session, Program, program_id)
    if program.status == "archived":
        raise Problem(409, "invalid-transition", "The program is archived")
    return program


async def _open_limit(
    session: AsyncSession, platform: Platform, org_id: str, adding: int = 1
) -> None:
    await enforce_limit(
        session,
        platform,
        org_id,
        limit_key="open_jobs",
        count_stmt=count_of(ReferableJob, ReferableJob.status == "open"),
        adding=adding,
    )


async def create_job(
    session: AsyncSession, platform: Platform, actor: Actor, data: JobIn
) -> ReferableJob:
    program = await _ensure_program(session, data.program_id)
    if data.status == "open":
        await _open_limit(session, platform, actor.org_id)
    job = ReferableJob(
        id=new_id("rjob"),
        tenant_id=actor.org_id,
        program_id=program.id,
        source="manual",
        title=normalize_text(data.title),
        department=normalize_text(data.department) if data.department else None,
        city=normalize_text(data.city) if data.city else None,
        remote=data.remote,
        employment_type=data.employment_type,
        summary=normalize_text(data.summary) if data.summary else None,
        details_url=data.details_url,
        hiring_manager_user_id=data.hiring_manager_user_id,
        recruiter_user_id=data.recruiter_user_id or actor.user_id,
        rule_id=data.rule_id,
        ats_connection_id=data.ats_connection_id,
        resume_required=data.resume_required,
        status=data.status,
    )
    job.search = search_text(job)
    session.add(job)
    if data.custom_reward is not None:
        rule = RewardRule(
            id=new_id("rule"),
            tenant_id=actor.org_id,
            program_id=program.id,
            scope="job",
            job_id=job.id,
            amount_irr=data.custom_reward.amount,
            points={},
        )
        session.add(rule)
        job.rule_id = rule.id
    audit(session, tenant_id=actor.org_id, actor=actor.user_id, action="job.create", target=job.id)
    await session.flush()
    return job


async def update_job(
    session: AsyncSession, platform: Platform, actor: Actor, job: ReferableJob, patch: JobPatch
) -> ReferableJob:
    values = changes(patch, CLEARABLE)
    status = values.pop("status", None)
    manager_changed = (
        "hiring_manager_user_id" in values
        and values["hiring_manager_user_id"] != job.hiring_manager_user_id
    )
    if "program_id" in values and values["program_id"] != job.program_id:
        await _ensure_program(session, values["program_id"])
    for field, value in values.items():
        if field in {"title", "department", "city", "summary"} and value:
            value = normalize_text(value)
        setattr(job, field, value)
    job.search = search_text(job)
    if status and status != job.status:
        await change_status(session, platform, actor, job, status)
    job.version += 1
    if manager_changed:
        from moaref_api.services import intake

        await intake.recompute_flags_for_job(session, job)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="job.update",
        target=job.id,
        details={"fields": sorted(values)},
    )
    return job


async def change_status(
    session: AsyncSession, platform: Platform, actor: Actor, job: ReferableJob, target: str
) -> None:
    if target not in JOB_STATUSES.get(job.status, set()):
        raise Problem(
            409,
            "invalid-transition",
            "This status change is not allowed",
            current=job.status,
            target=target,
        )
    if target == "open":
        await _open_limit(session, platform, actor.org_id)
    job.status = target
    if target == "closed":
        await _notify_link_holders(session, actor.org_id, job)


async def _notify_link_holders(session: AsyncSession, tenant_id: str, job: ReferableJob) -> None:
    """«این موقعیت بسته شد؛ لینک شما به آگهی‌های باز دیگر می‌رود»."""
    holders = (
        await session.scalars(
            select(ShareLink.member_id)
            .where(ShareLink.job_id == job.id, ShareLink.revoked_at.is_(None))
            .distinct()
        )
    ).all()
    for member_id in holders:
        queue(
            session,
            tenant_id=tenant_id,
            template="moaref.job_closed",
            recipient="member",
            ref=member_id,
            channels=["bale", "telegram", "in_app"],
            data={"job_id": job.id},
            key=f"job_closed:{job.id}:{member_id}",
        )


async def delete_job(session: AsyncSession, actor: Actor, job: ReferableJob) -> None:
    if job.status not in {"draft", "suggested"}:
        raise Problem(409, "invalid-transition", "Only draft jobs can be deleted")
    if await session.scalar(
        count_of(ShareLink, ShareLink.job_id == job.id)
    ) or await session.scalar(count_of(Referral, Referral.job_id == job.id)):
        raise Problem(409, "conflict", "The job has links or referrals")
    await session.delete(job)
    audit(session, tenant_id=actor.org_id, actor=actor.user_id, action="job.delete", target=job.id)


async def bulk(session: AsyncSession, platform: Platform, actor: Actor, data: JobBulkIn) -> BulkOut:
    if data.action == "set_program" and not data.program_id:
        raise Problem(422, "validation-error", "Invalid input", detail="program_id required")
    items: list[BulkItem] = []
    for job_id in data.job_ids:
        job = await session.scalar(
            select(ReferableJob).where(ReferableJob.id == job_id).with_for_update()
        )
        if job is None:
            items.append(BulkItem(id=job_id, ok=False, problem="not-found"))
            continue
        links = int(
            await session.scalar(
                count_of(ShareLink, ShareLink.job_id == job.id, ShareLink.revoked_at.is_(None))
            )
            or 0
        )
        open_refs = int(
            await session.scalar(
                count_of(
                    Referral, Referral.job_id == job.id, Referral.status.in_(tuple(rules.OPEN))
                )
            )
            or 0
        )
        if data.preview:
            items.append(BulkItem(id=job.id, ok=True, active_links=links, open_referrals=open_refs))
            continue
        try:
            async with session.begin_nested():
                if data.action in {"close", "pause", "open"}:
                    target = {"close": "closed", "pause": "paused", "open": "open"}[data.action]
                    await change_status(session, platform, actor, job, target)
                elif data.action == "set_rule":
                    if data.rule_id:
                        await get_or_404(session, RewardRule, data.rule_id)
                    job.rule_id = data.rule_id
                else:
                    await _ensure_program(session, str(data.program_id))
                    job.program_id = str(data.program_id)
                job.version += 1
            items.append(BulkItem(id=job.id, ok=True, active_links=links, open_referrals=open_refs))
        except Problem as exc:
            items.append(BulkItem(id=job.id, ok=False, problem=exc.slug))
    if not data.preview:
        audit(
            session,
            tenant_id=actor.org_id,
            actor=actor.user_id,
            action=f"job.bulk.{data.action}",
            target=actor.org_id,
            details={"count": len(data.job_ids)},
        )
    return BulkOut(items=items, preview=data.preview)


async def stats(session: AsyncSession, job: ReferableJob) -> JobStats:
    link_ids = select(ShareLink.id).where(ShareLink.job_id == job.id)
    clicks = await session.scalar(
        select(func.count(func.distinct(LinkEvent.visitor_hash))).where(
            LinkEvent.link_id.in_(link_ids), LinkEvent.kind == "click"
        )
    )
    starts = await session.scalar(
        count_of(LinkEvent, LinkEvent.link_id.in_(link_ids), LinkEvent.kind == "form_start")
    )
    by_status = Counter(
        dict(
            (
                await session.execute(
                    select(Referral.status, func.count())
                    .where(
                        Referral.job_id == job.id, Referral.status.in_(tuple(rules.VISIBLE_TO_HR))
                    )
                    .group_by(Referral.status)
                )
            ).all()
        )
    )
    channels = dict(
        (
            await session.execute(
                select(Referral.share_channel, func.count())
                .where(
                    Referral.job_id == job.id,
                    Referral.share_channel.is_not(None),
                    Referral.status.in_(tuple(rules.VISIBLE_TO_HR)),
                )
                .group_by(Referral.share_channel)
            )
        ).all()
    )
    return JobStats(
        job_id=job.id,
        unique_clicks=int(clicks or 0),
        form_starts=int(starts or 0),
        confirmed=sum(by_status.values()),
        in_review=by_status["in_review"],
        interviewing=by_status["interviewing"] + by_status["offer"],
        hired=by_status["hired"],
        not_selected=by_status["not_selected"],
        by_channel={str(k): int(v) for k, v in channels.items()},
    )


# --- imports -----------------------------------------------------------------------------------


async def run_job_import(session: AsyncSession, platform: Platform, job: ImportJob) -> ImportJob:
    """Validate (dry run) or import a CSV of jobs; invalid rows come back in an error file."""
    try:
        parsed = parse_jobs(await platform.file_text(job.file_id) if job.file_id else "")
    except ValueError as exc:  # not text, too many rows, malformed
        job.status, job.errors = "failed", [{"row": 0, "field": "file", "message": str(exc)[:200]}]
        job.finished_at = now()
        return job
    job.rows_total, job.rows_ok, job.rows_failed = (
        parsed.total,
        len(parsed.rows),
        len(parsed.failed_rows),
    )
    job.errors = [
        {"row": e.row, "field": e.field, "message": e.message} for e in parsed.errors[:500]
    ]
    if parsed.errors:
        job.error_file_id = await platform.upload_bytes(
            content=error_file(
                parsed,
                [
                    "title",
                    "department",
                    "city",
                    "employment_type",
                    "summary",
                    "details_url",
                    "resume_required",
                ],
            ),
            filename=f"{job.id}-errors.csv",
            content_type="text/csv",
            purpose="import_errors",
            org_id=job.tenant_id,
        )
    if not job.dry_run and job.program_id:
        for row in parsed.rows:
            record = ReferableJob(
                id=new_id("rjob"),
                tenant_id=job.tenant_id,
                program_id=job.program_id,
                source="csv",
                status="draft",
                **row,
            )
            record.search = search_text(record)
            session.add(record)
    job.status, job.finished_at = "completed", now()
    return job


async def import_suggestions(
    session: AsyncSession,
    actor: Actor,
    program_id: str,
    ids: list[str],
    *,
    source: str,
    versions: dict[str, int] | None,
    preview: bool,
) -> list[str]:
    """Accept precisely the suggestions reviewed by HR, as drafts in one program."""
    await _ensure_program(session, program_id)
    jobs = (
        await session.scalars(
            select(ReferableJob)
            .where(
                ReferableJob.tenant_id == actor.org_id,
                ReferableJob.id.in_(ids),
                ReferableJob.source == source,
                ReferableJob.status == "suggested",
            )
            .order_by(ReferableJob.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    if len(jobs) != len(ids) or (
        versions is not None and any(versions.get(job.id) != job.version for job in jobs)
    ):
        raise Problem(409, "suggestions-changed", "Refresh and review the suggestions again")
    accepted = [job.id for job in jobs]
    if preview:
        return accepted
    for job in jobs:
        job.program_id, job.status = program_id, "draft"
        job.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="job.import_suggestions",
        target=program_id,
        details={"count": len(accepted)},
    )
    return accepted


async def _from_source(
    session: AsyncSession, tenant_id: str, source: str, external_ref: str
) -> ReferableJob | None:
    found: ReferableJob | None = await session.scalar(
        select(ReferableJob)
        .where(
            ReferableJob.tenant_id == tenant_id,
            ReferableJob.source == source,
            ReferableJob.external_ref == external_ref,
        )
        .with_for_update()
    )
    return found


async def suggest_from_source(
    session: AsyncSession,
    *,
    tenant_id: str,
    source: str,
    external_ref: str,
    title: str,
    department: str | None = None,
    city: str | None = None,
    details_url: str | None = None,
) -> ReferableJob | None:
    """A job published in Kadr/Core arrives as a suggestion for HR, never as an automatic import,
    with the title, city and public page its event carries."""
    if await _from_source(session, tenant_id, source, external_ref) is not None:
        return None
    job = ReferableJob(
        id=new_id("rjob"),
        tenant_id=tenant_id,
        program_id="",
        source=source,
        external_ref=external_ref,
        title=normalize_text(title),
        department=department,
        city=city,
        details_url=details_url,
        status="suggested",
    )
    job.search = search_text(job)
    session.add(job)
    return job


async def update_from_source(
    session: AsyncSession,
    platform: Platform,
    *,
    tenant_id: str,
    source: str,
    external_ref: str,
    status: str,
    title: str | None = None,
    city: str | None = None,
    details_url: str | None = None,
) -> ReferableJob | None:
    """The source edited, paused or published again a job Moaref knows.

    A suggestion takes the new title, city and page; an imported job keeps HR's wording. A pause
    at the source pauses an open job (its links show the paused page); publishing again reopens a
    job paused that way, while the plan's open-job limit allows."""
    job = await _from_source(session, tenant_id, source, external_ref)
    if job is None or job.status == "closed":
        return None
    if job.status == "suggested":
        before = job.title, job.city, job.details_url
        if title:
            job.title = normalize_text(title)
        job.city = city
        job.details_url = details_url or job.details_url
        job.search = search_text(job)
        if before != (job.title, job.city, job.details_url):
            job.version += 1
        return job
    if status == "paused" and job.status == "open":
        job.status = "paused"
    elif status == "published" and job.status == "paused":
        try:
            await _open_limit(session, platform, tenant_id)
        except Problem:
            log.info("source_job_left_paused", job_id=job.id, reason="open_jobs limit")
            return None
        job.status = "open"
    else:
        return None
    job.version += 1
    return job


async def close_from_source(
    session: AsyncSession,
    *,
    tenant_id: str,
    source: str,
    external_ref: str,
    notify: bool = True,
) -> ReferableJob | None:
    job = await _from_source(session, tenant_id, source, external_ref)
    if job is None or job.status == "closed":
        return None
    if job.status == "suggested":
        await session.delete(job)
        return None
    await close_on_board(session, job, notify=notify)
    return job


async def close_on_board(session: AsyncSession, job: ReferableJob, *, notify: bool = True) -> None:
    """Resana's board closed the job (its ATS closed it, the product that published it was
    uninstalled, the organisation closed): no new referrals, and link holders hear about it,
    unless the whole organisation is closing."""
    if job.status == "closed":
        return
    job.status = "closed"
    job.version += 1
    if notify:
        await _notify_link_holders(session, job.tenant_id, job)


def stale_cutoff(days: int) -> timedelta:
    """Business days approximated as calendar days × 7/5 for the stale-referral reminder."""
    return timedelta(days=round(days * 7 / 5))
