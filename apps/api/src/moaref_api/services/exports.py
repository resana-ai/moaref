"""Asynchronous exports and saved views (product doc §3 "reports, exports and shared behaviour").

Exports run in the worker. A candidate's contact details are included only when asked for
explicitly, with a recorded reason. Files are downloadable for 15 minutes at a time by the person
who asked, and deleted after 24 hours.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import payroll as tables
from moaref_api.domain import referrals as rules
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit, emit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.ops import ExportJob, ImportJob, JobCreationReceipt, SavedView
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.schemas.reports import ExportIn, ExportOut, SavedViewIn, SavedViewOut
from moaref_api.services import reports, review
from moaref_api.services.common import (
    count_of,
    enforce_limit,
    now,
    start_of_day_tehran,
    unseal,
)

INTERNAL_JOBS = "moaref-int.jobs.requested"
FILE_HOURS = 24
URL_SECONDS = 900
MAX_CONCURRENT = 2
MAX_ROWS = 50_000


async def create(
    session: AsyncSession, platform: Platform, actor: Actor, data: ExportIn
) -> ExportJob:
    if data.include_contact and len((data.reason or "").strip()) < 10:
        raise Problem(422, "reason-required", "A reason is required", min_length=10)
    if data.kind == "report" and data.report is None:
        raise Problem(422, "validation-error", "Invalid input", detail="report is required")
    running = await session.scalar(
        count_of(
            ExportJob, ExportJob.status.in_(("queued", "running")), ExportJob.kind != "ats_csv"
        )
    )
    if (running or 0) >= MAX_CONCURRENT:
        raise Problem(429, "rate-limited", "Too many requests", retry_after=60)
    await enforce_limit(
        session,
        platform,
        actor.org_id,
        limit_key="exports_per_day",
        count_stmt=count_of(
            ExportJob, ExportJob.created_at >= start_of_day_tehran(), ExportJob.kind != "ats_csv"
        ),
    )
    job = ExportJob(
        id=new_id("exp"),
        tenant_id=actor.org_id,
        kind=data.kind,
        format=data.format,
        filters={**data.filters, **({"report": data.report} if data.report else {})},
        include_contact=data.include_contact,
        reason=data.reason,
        rows=0,
        status="queued",
        requested_by=actor.user_id,
        created_at=now(),
    )
    session.add(job)
    emit(
        session,
        type=INTERNAL_JOBS,
        subject=job.id,
        data={"kind": "export", "id": job.id},
        tenant_id=actor.org_id,
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        agent=actor.principal.agent,
        action="export.create",
        target=job.id,
        details={"kind": data.kind, "include_contact": data.include_contact},
    )
    return job


async def export_out(platform: Platform, job: ExportJob, *, with_url: bool) -> ExportOut:
    expired = job.expires_at is not None and job.expires_at <= now()
    status = (
        "expired" if expired or (job.status == "completed" and job.file_id is None) else job.status
    )
    url = (
        await platform.file_url(job.file_id, ttl_seconds=URL_SECONDS)
        if with_url and status == "completed" and job.file_id
        else None
    )
    return ExportOut(
        id=job.id,
        kind=job.kind,
        format=job.format,
        status=status,
        rows=job.rows,
        include_contact=job.include_contact,
        created_at=job.created_at,
        expires_at=job.expires_at,
        download_url=url,
    )


async def _referral_rows(session: AsyncSession, job: ExportJob) -> list[list[str]]:
    filters = dict(job.filters)
    stmt = review.filtered(
        select(Referral).where(Referral.confirmed_at.is_not(None)), job.tenant_id, filters
    ).order_by(Referral.referred_at.desc())
    rows = (await session.scalars(stmt.limit(MAX_ROWS))).all()
    jobs = {j.id: j for j in (await session.scalars(select(ReferableJob))).all()}
    members = {m.id: m for m in (await session.scalars(select(Member))).all()}
    head = [
        "referral_id", "status", "coarse_status", "job", "department", "mode", "relationship",
        "flags", "duplicate_state", "credit", "referrer", "referred_at", "confirmed_at",
        "hire_date",
    ]  # fmt: skip
    if job.include_contact:
        head += ["candidate_name", "candidate_mobile", "candidate_email"]
    table = [head]
    for r in rows:
        j = jobs.get(r.job_id)
        m = members.get(r.referrer_member_id)
        line = [
            r.id,
            r.status,
            rules.coarse_status(rules.Status(r.status)).value,
            j.title if j else "",
            (j.department or "") if j else "",
            r.mode,
            (r.relationship or {}).get("kind") or "",
            " ".join(r.flags),
            r.duplicate_state,
            r.credit or "",
            m.name if m else "",
            r.referred_at.isoformat(),
            r.confirmed_at.isoformat() if r.confirmed_at else "",
            r.hire_date.isoformat() if r.hire_date else "",
        ]
        if job.include_contact:
            data = unseal(r.tenant_id, r.candidate_enc) or {}
            line += [
                str(data.get("name") or ""),
                str(data.get("mobile") or ""),
                str(data.get("email") or ""),
            ]
        table.append(line)
    return table


async def _reward_rows(session: AsyncSession, job: ExportJob) -> list[list[str]]:
    stmt = select(Reward, Member).join(Member, Member.id == Reward.member_id)
    if job.filters.get("status"):
        stmt = stmt.where(Reward.status == job.filters["status"])
    if job.filters.get("program_id"):
        stmt = stmt.where(Reward.program_id == job.filters["program_id"])
    rows = (await session.execute(stmt.order_by(Reward.created_at.desc()).limit(MAX_ROWS))).all()
    table = [[
        "reward_id", "status", "amount_irr", "referrer", "employee_code", "hire_date",
        "eligible_at", "approved_at", "paid_at", "payroll_batch_id", "on_hold",
    ]]  # fmt: skip
    for reward, member in rows:
        table.append(
            [
                reward.id,
                reward.status,
                str(reward.amount_irr),
                member.name,
                member.employee_code or "",
                reward.hire_date.isoformat(),
                reward.eligible_at.isoformat(),
                reward.approved_at.isoformat() if reward.approved_at else "",
                reward.paid_at.isoformat() if reward.paid_at else "",
                reward.payroll_batch_id or "",
                "yes" if reward.hold and reward.hold.get("active") else "no",
            ]
        )
    return table


async def _member_rows(session: AsyncSession, job: ExportJob) -> list[list[str]]:
    members = (await session.scalars(select(Member).order_by(Member.name).limit(MAX_ROWS))).all()
    counts = dict(
        (
            await session.execute(
                select(Referral.referrer_member_id, func.count())
                .where(Referral.confirmed_at.is_not(None))
                .group_by(Referral.referrer_member_id)
            )
        ).all()
    )
    hires = dict(
        (
            await session.execute(
                select(Referral.referrer_member_id, func.count())
                .where(Referral.status == "hired")
                .group_by(Referral.referrer_member_id)
            )
        ).all()
    )
    table = [
        [
            "member_id",
            "name",
            "employee_code",
            "department",
            "status",
            "joined_at",
            "referrals",
            "hires",
        ]
    ]
    table.extend(
        [
            m.id,
            m.name,
            m.employee_code or "",
            m.department or "",
            m.status,
            m.joined_at.isoformat() if m.joined_at else "",
            str(counts.get(m.id, 0)),
            str(hires.get(m.id, 0)),
        ]
        for m in members
    )
    return table


async def _report_rows(session: AsyncSession, job: ExportJob) -> list[list[str]]:
    start, end = reports.window(None, None)
    name = job.filters.get("report")
    data: Any
    match name:
        case "funnel":
            data = await reports.funnel(session, start=start, end=end, program_id=None, job_id=None)
            return [["step", "count"], *[[s.step, str(s.count)] for s in data.steps]]
        case "members":
            data = await reports.members_report(session, start=start, end=end)
            return [
                ["department", "members", "referring_members", "referrals", "hires"],
                *[
                    [
                        r.department,
                        str(r.members),
                        str(r.referring_members),
                        str(r.referrals),
                        str(r.hires),
                    ]
                    for r in data.rows
                ],
            ]
        case "rewards":
            data = await reports.rewards_report(session, start=start, end=end)
            return [
                ["status", "count", "amount_irr"],
                *[
                    [k, str(data.counts.get(k, 0)), str(v.amount)]
                    for k, v in data.by_status.items()
                ],
            ]
        case "channels":
            data = await reports.channels_report(session, start=start, end=end)
            return [
                ["channel", "clicks", "referrals", "hires"],
                *[[r.channel, str(r.clicks), str(r.referrals), str(r.hires)] for r in data.rows],
            ]
        case _:
            data = await reports.overview(
                session, start=start, end=end, program_id=None, department=None
            )
            return [
                ["metric", "value"],
                *[
                    [k, str(v.amount if hasattr(v, "amount") else v)]
                    for k, v in data.model_dump().items()
                ],
            ]


async def run(session: AsyncSession, platform: Platform, job: ExportJob) -> ExportJob:
    """Worker side; the session is bound to the export's tenant."""
    if job.status not in {"queued", "running"}:
        return job
    job.status = "running"
    builders = {
        "referrals": _referral_rows,
        "rewards": _reward_rows,
        "members": _member_rows,
        "report": _report_rows,
    }
    table = await builders[job.kind](session, job)
    content = tables.xlsx(table) if job.format == "xlsx" else tables.csv_bytes(table)
    name = f"moaref-{job.kind}-{now().date().isoformat()}.{job.format}"
    job.file_id = await platform.upload_bytes(
        content=content,
        filename=name,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            if job.format == "xlsx"
            else "text/csv"
        ),
        purpose="export",
        org_id=job.tenant_id,
    )
    job.rows = len(table) - 1
    job.status, job.expires_at = "completed", now() + timedelta(hours=FILE_HOURS)
    return job


async def cleanup(session: AsyncSession, platform: Platform) -> int:
    """Hourly (system session): remove expired job receipts, export files and import uploads."""
    await session.execute(delete(JobCreationReceipt).where(JobCreationReceipt.expires_at <= now()))
    removed = 0
    for job in (
        await session.scalars(
            select(ExportJob).where(ExportJob.expires_at <= now(), ExportJob.file_id.is_not(None))
        )
    ).all():
        await platform.delete_file(str(job.file_id))
        job.file_id, job.status = None, "expired"
        removed += 1
    cutoff = now() - timedelta(hours=FILE_HOURS)
    for imported in (
        await session.scalars(
            select(ImportJob).where(ImportJob.created_at <= cutoff, ImportJob.file_id.is_not(None))
        )
    ).all():
        for file_id in (imported.file_id, imported.error_file_id):
            if file_id:
                await platform.delete_file(file_id)
        imported.file_id = imported.error_file_id = None
        removed += 1
    return removed


# --- saved views ---------------------------------------------------------------------------


def view_out(view: SavedView) -> SavedViewOut:
    return SavedViewOut(
        id=view.id,
        name=view.name,
        resource=view.resource,
        filters=view.filters,
        created_at=view.created_at,
    )


async def save_view(session: AsyncSession, actor: Actor, data: SavedViewIn) -> SavedView:
    count = await session.scalar(count_of(SavedView, SavedView.user_id == actor.user_id))
    if (count or 0) >= 50:
        raise Problem(409, "conflict", "Too many saved views")
    view = SavedView(
        id=new_id("view"),
        tenant_id=actor.org_id,
        user_id=actor.user_id,
        name=data.name,
        resource=data.resource,
        filters=data.filters,
        created_at=now(),
    )
    session.add(view)
    return view
