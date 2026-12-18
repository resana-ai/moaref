"""Payroll batches and column mappings (product doc §3 "rewards, points and payroll").

A batch gathers approved rewards with no active hold for one Jalali month. Exporting renders the
file with the organisation's mapping and fixes its checksum; exporting again returns the same
file. Reopening (before "paid") creates a new batch version; "paid" closes the batch, with
per-reward exceptions that roll over to the next month.
"""

import base64
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import payroll as files
from moaref_api.domain import rewards as domain
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit, emit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import OrgSettings
from moaref_api.models.reward import PayrollBatch, PayrollMapping, Reward
from moaref_api.platform import Platform
from moaref_api.schemas.rewards import (
    FileUrlOut,
    MappingPreviewOut,
    PayrollBatchOut,
    PayrollMappingIn,
    PayrollMappingOut,
    PayrollMappingPatch,
)
from moaref_api.services import rewards as reward_service
from moaref_api.services.common import get_or_404, now, org_settings, today_tehran
from moaref_api.services.notify import member_channels, queue
from moaref_common.jalali import to_jalali
from moaref_common.money import Money

MAX_REWARDS = 2_000
FILE_URL_SECONDS = 900
DESCRIPTION = "پاداش معرفی"


def mapping_of(row: PayrollMapping | dict[str, Any] | None) -> files.Mapping:
    if row is None:
        return files.Mapping()
    data = row if isinstance(row, dict) else mapping_json(row)
    return files.Mapping(
        format=files.FileFormat(data["format"]),
        encoding=files.Encoding(data["encoding"]),
        amount_unit=files.AmountUnit(data["amount_unit"]),
        date_format=str(data["date_format"]),
        payroll_item_code=str(data.get("payroll_item_code") or ""),
        columns=tuple(
            files.Column(files.Source(c["source"]), str(c["header"])) for c in data["columns"]
        ),
    )


def mapping_json(row: PayrollMapping) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "format": row.format,
        "encoding": row.encoding,
        "amount_unit": row.amount_unit,
        "date_format": row.date_format,
        "columns": row.columns,
        "payroll_item_code": row.payroll_item_code,
    }


def mapping_out(row: PayrollMapping) -> PayrollMappingOut:
    return PayrollMappingOut(
        id=row.id,
        name=row.name,
        format=row.format,
        encoding=row.encoding,
        amount_unit=row.amount_unit,
        date_format=row.date_format,
        columns=row.columns,
        payroll_item_code=row.payroll_item_code,
        version=row.version,
    )


async def create_mapping(
    session: AsyncSession, actor: Actor, data: PayrollMappingIn
) -> PayrollMapping:
    row = PayrollMapping(
        id=new_id("pmap"),
        tenant_id=actor.org_id,
        name=data.name,
        format=data.format,
        encoding=data.encoding,
        amount_unit=data.amount_unit,
        date_format=data.date_format,
        columns=[c.model_dump() for c in data.columns],
        payroll_item_code=data.payroll_item_code,
    )
    session.add(row)
    settings = await org_settings(session, actor.org_id)
    if settings.payroll_mapping_id is None:
        settings.payroll_mapping_id = row.id
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="payroll.mapping_create",
        target=row.id,
    )
    return row


def patch_mapping(row: PayrollMapping, patch: PayrollMappingPatch) -> None:
    for key, value in patch.model_dump(exclude_unset=True).items():
        if value is None:
            continue
        if key == "columns":
            value = [c if isinstance(c, dict) else c.model_dump() for c in value]
        setattr(row, key, value)
    row.version += 1


async def delete_mapping(session: AsyncSession, actor: Actor, row: PayrollMapping) -> None:
    used = await session.scalar(
        select(func.count()).select_from(PayrollBatch).where(PayrollBatch.mapping_id == row.id)
    )
    settings = await session.get(OrgSettings, row.tenant_id)
    if used or (settings is not None and settings.payroll_mapping_id == row.id):
        raise Problem(409, "conflict", "This mapping is in use")
    await session.delete(row)
    audit(
        session,
        tenant_id=row.tenant_id,
        actor=actor.user_id,
        action="payroll.mapping_delete",
        target=row.id,
    )


def preview(row: PayrollMapping) -> MappingPreviewOut:
    """Three made-up rows rendered exactly as the real file would be."""
    mapping = mapping_of(row)
    period = files.period_of(today_tehran())
    content = files.render(files.sample_lines(), mapping, period)
    return MappingPreviewOut(
        rows=files.rows(files.sample_lines(), mapping, period),
        file_name=f"sample-{period}.{mapping.format.value}",
        content_base64=base64.b64encode(content).decode(),
    )


# --- batches -----------------------------------------------------------------------------


async def _lines(session: AsyncSession, reward_ids: list[str]) -> list[tuple[Reward, Member]]:
    if not reward_ids:
        return []
    rows = (
        await session.execute(
            select(Reward, Member)
            .join(Member, Member.id == Reward.member_id)
            .where(Reward.id.in_(reward_ids))
        )
    ).all()
    return list(rows)


async def batch_out(
    session: AsyncSession, batch: PayrollBatch, *, with_lines: bool = False
) -> PayrollBatchOut:
    lines: list[dict[str, Any]] = []
    if with_lines:
        for reward, member in await _lines(session, list(batch.reward_ids)):
            lines.append(
                {
                    "reward_id": reward.id,
                    "member_id": member.id,
                    "referrer_name": member.name,
                    "employee_code": member.employee_code,
                    "amount": Money(amount=reward.amount_irr),
                    "status": reward.status,
                    "hire_date": reward.hire_date,
                }
            )
    return PayrollBatchOut(
        id=batch.id,
        period=batch.period,
        period_label=files.period_label(batch.period),
        batch_version=batch.batch_version,
        status=batch.status,
        reward_ids=list(batch.reward_ids),
        rewards=len(batch.reward_ids),
        total=Money(amount=batch.total_irr),
        mapping_id=batch.mapping_id,
        file_name=batch.file_name,
        checksum=batch.checksum,
        exported_by=batch.exported_by,
        exported_at=batch.exported_at,
        paid_at=batch.paid_at,
        paid_exceptions=list(batch.paid_exceptions),
        version=batch.version,
        created_at=batch.created_at,
        lines=lines,
    )


def _locked(batch: PayrollBatch) -> None:
    if batch.status != "draft":
        raise Problem(
            409,
            "payroll-batch-locked",
            "Reopen the batch before changing it",
            current_status=batch.status,
        )


async def _payable(
    session: AsyncSession, reward_ids: list[str] | None, *, limit: int
) -> list[Reward]:
    stmt = select(Reward).where(Reward.status == "approved", Reward.payroll_batch_id.is_(None))
    if reward_ids is not None:
        stmt = stmt.where(Reward.id.in_(reward_ids))
    rows = (
        await session.scalars(
            stmt.order_by(Reward.approved_at, Reward.id).limit(limit).with_for_update()
        )
    ).all()
    return [
        r
        for r in rows
        if domain.payable(domain.RewardStatus(r.status), reward_service.hold_active(r))
    ]


async def create_batch(
    session: AsyncSession,
    *,
    tenant_id: str,
    actor_id: str,
    period: str | None,
    mapping_id: str | None,
) -> PayrollBatch:
    period = period or files.period_of(today_tehran())
    draft = await session.scalar(
        select(PayrollBatch).where(PayrollBatch.period == period, PayrollBatch.status == "draft")
    )
    if draft is not None:
        raise Problem(
            409, "conflict", "A draft batch for this month already exists", batch_id=draft.id
        )
    version = int(
        await session.scalar(
            select(func.coalesce(func.max(PayrollBatch.batch_version), 0)).where(
                PayrollBatch.period == period
            )
        )
        or 0
    )
    settings = await org_settings(session, tenant_id)
    mapping_id = mapping_id or settings.payroll_mapping_id
    if mapping_id is not None:
        await get_or_404(session, PayrollMapping, mapping_id)
    batch = PayrollBatch(
        id=new_id("pbat"),
        tenant_id=tenant_id,
        period=period,
        batch_version=version + 1,
        reward_ids=[],
        mapping_id=mapping_id,
        status="draft",
    )
    session.add(batch)
    await session.flush()
    rewards = await _payable(session, None, limit=MAX_REWARDS)
    for reward in rewards:
        reward.payroll_batch_id = batch.id
    batch.reward_ids = [r.id for r in rewards]
    batch.total_irr = domain.batch_total(r.amount_irr for r in rewards)
    audit(
        session,
        tenant_id=tenant_id,
        actor=actor_id,
        action="payroll.batch_create",
        target=batch.id,
        details={"period": period, "rewards": len(rewards)},
    )
    return batch


async def patch_batch(
    session: AsyncSession,
    actor: Actor,
    batch: PayrollBatch,
    *,
    add: list[str],
    remove: list[str],
    mapping_id: str | None,
) -> PayrollBatch:
    _locked(batch)
    ids = list(batch.reward_ids)
    if remove:
        for reward in (await session.scalars(select(Reward).where(Reward.id.in_(remove)))).all():
            if reward.payroll_batch_id == batch.id:
                reward.payroll_batch_id = None
        ids = [i for i in ids if i not in set(remove)]
    if add:
        room = MAX_REWARDS - len(ids)
        added = await _payable(session, add, limit=max(room, 0))
        missing = set(add) - {r.id for r in added} - set(ids)
        if missing:
            raise Problem(
                409,
                "reward-not-eligible",
                "Some rewards cannot be paid in this batch",
                reward_ids=sorted(missing),
            )
        for reward in added:
            reward.payroll_batch_id = batch.id
        ids += [r.id for r in added]
    if mapping_id is not None:
        await get_or_404(session, PayrollMapping, mapping_id)
        batch.mapping_id = mapping_id
    batch.reward_ids = ids
    rewards = await _lines(session, ids)
    batch.total_irr = domain.batch_total(r.amount_irr for r, _ in rewards)
    batch.version += 1
    audit(
        session,
        tenant_id=batch.tenant_id,
        actor=actor.user_id,
        action="payroll.batch_update",
        target=batch.id,
    )
    return batch


async def export(
    session: AsyncSession, platform: Platform, actor: Actor, batch: PayrollBatch
) -> PayrollBatch:
    """Human only. The file is deterministic; exporting an exported batch changes nothing."""
    if actor.principal.is_agent:
        raise Problem(403, "requires-human", "Only a person can do this")
    if batch.status in {"exported", "paid"}:
        return batch
    _locked(batch)
    if not batch.reward_ids:
        raise Problem(409, "conflict", "The batch is empty")
    mapping_row = await session.get(PayrollMapping, batch.mapping_id) if batch.mapping_id else None
    snapshot = mapping_json(mapping_row) if mapping_row else None
    mapping = mapping_of(snapshot)
    pairs = await _lines(session, list(batch.reward_ids))
    for reward, _ in pairs:
        if reward_service.hold_active(reward) or reward.status != "approved":
            raise Problem(
                409,
                "reward-not-eligible",
                "A reward in the batch is no longer payable",
                reward_id=reward.id,
            )
    lines = [
        files.Line(
            reward_id=reward.id,
            employee_code=member.employee_code or "",
            referrer_name=member.name,
            amount_irr=reward.amount_irr,
            hire_date=reward.hire_date,
            description=f"{DESCRIPTION} {files.period_label(batch.period)}",
        )
        for reward, member in pairs
    ]
    content = files.render(lines, mapping, batch.period)
    name = f"moaref-payroll-{batch.period}-v{batch.batch_version}.{mapping.format.value}"
    content_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if mapping.format == files.FileFormat.XLSX
        else "text/csv"
    )
    batch.file_id = await platform.upload_bytes(
        content=content,
        filename=name,
        content_type=content_type,
        purpose="payroll",
        org_id=batch.tenant_id,
    )
    batch.file_name, batch.checksum = name, files.checksum(content)
    batch.mapping_snapshot = snapshot
    batch.status, batch.exported_by, batch.exported_at = "exported", actor.user_id, now()
    batch.version += 1
    for reward, _ in pairs:
        await reward_service.transition(
            session,
            reward,
            "exported",
            actor_type="user",
            actor_id=actor.user_id,
            reason=f"batch {batch.id}",
        )
    emit(
        session,
        type="moaref.payroll_batch.exported",
        subject=batch.id,
        tenant_id=batch.tenant_id,
        data={
            "payroll_batch_id": batch.id,
            "tenant_id": batch.tenant_id,
            "period": batch.period,
            "version": batch.batch_version,
            "reward_count": len(pairs),
            "file_sha256": batch.checksum,
            "exported_at": now().isoformat(),
        },
    )
    queue(
        session,
        tenant_id=batch.tenant_id,
        template="moaref.payroll_ready",
        recipient="role",
        ref="org:hr",
        channels=["in_app", "email"],
        data={"batch_id": batch.id},
        key=f"payroll_ready:{batch.id}",
    )
    audit(
        session,
        tenant_id=batch.tenant_id,
        actor=actor.user_id,
        action="payroll.export",
        target=batch.id,
        details={"checksum": batch.checksum, "rewards": len(pairs)},
    )
    return batch


async def reopen(session: AsyncSession, actor: Actor, batch: PayrollBatch) -> PayrollBatch:
    """Before "paid" only: the exported file stays as it was; a new draft version takes over."""
    if batch.status != "exported":
        raise Problem(409, "payroll-batch-locked", "Only an exported, unpaid batch can be reopened")
    batch.status = "reopened"
    batch.version += 1
    successor = PayrollBatch(
        id=new_id("pbat"),
        tenant_id=batch.tenant_id,
        period=batch.period,
        batch_version=batch.batch_version + 1,
        reward_ids=list(batch.reward_ids),
        total_irr=batch.total_irr,
        mapping_id=batch.mapping_id,
        status="draft",
    )
    session.add(successor)
    await session.flush()
    for reward, _ in await _lines(session, list(batch.reward_ids)):
        await reward_service.transition(
            session,
            reward,
            "approved",
            actor_type="user",
            actor_id=actor.user_id,
            reason=f"batch {batch.id} reopened",
        )
        reward.payroll_batch_id = successor.id
    audit(
        session,
        tenant_id=batch.tenant_id,
        actor=actor.user_id,
        action="payroll.reopen",
        target=batch.id,
        details={"new_batch_id": successor.id},
    )
    return successor


async def mark_paid(
    session: AsyncSession, actor: Actor, batch: PayrollBatch, except_ids: list[str]
) -> PayrollBatch:
    if batch.status != "exported":
        raise Problem(
            409,
            "payroll-batch-locked",
            "Only an exported batch can be marked paid",
            current_status=batch.status,
        )
    exceptions = set(except_ids) & set(batch.reward_ids)
    paid_on = now()
    for reward, member in await _lines(session, list(batch.reward_ids)):
        if reward.id in exceptions:
            await reward_service.transition(
                session,
                reward,
                "approved",
                actor_type="user",
                actor_id=actor.user_id,
                reason=f"not paid in batch {batch.id}",
            )
            reward.payroll_batch_id = None  # rolls over to the next month
            continue
        await reward_service.transition(
            session,
            reward,
            "paid",
            actor_type="user",
            actor_id=actor.user_id,
            reason=f"batch {batch.id}",
        )
        reward.paid_at = paid_on
        emit(
            session,
            type="moaref.reward.paid",
            subject=reward.id,
            tenant_id=reward.tenant_id,
            data={
                "reward_id": reward.id,
                "tenant_id": reward.tenant_id,
                "referral_id": reward.referral_id,
                "payroll_batch_id": batch.id,
                "period": batch.period,
                "marked_paid_at": paid_on.isoformat(),
            },
        )
        queue(
            session,
            tenant_id=reward.tenant_id,
            template="moaref.reward_paid",
            recipient="member",
            ref=member.id,
            channels=member_channels(member.channel_links),
            data={"reward_id": reward.id, "period": batch.period},
            key=f"paid:{reward.id}",
        )
    batch.status, batch.paid_at = "paid", paid_on
    batch.paid_exceptions = sorted(exceptions)
    batch.version += 1
    audit(
        session,
        tenant_id=batch.tenant_id,
        actor=actor.user_id,
        action="payroll.mark_paid",
        target=batch.id,
        details={"exceptions": len(exceptions)},
    )
    return batch


async def file_url(platform: Platform, batch: PayrollBatch) -> FileUrlOut:
    if batch.file_id is None:
        raise Problem(409, "conflict", "The batch has not been exported yet")
    return FileUrlOut(
        url=await platform.file_url(batch.file_id, ttl_seconds=FILE_URL_SECONDS),
        expires_in=FILE_URL_SECONDS,
        checksum=batch.checksum,
        file_name=batch.file_name,
    )


async def cutoff(session: AsyncSession, *, today: date | None = None) -> int:
    """On each organisation's ``payroll_cutoff_day`` of the Jalali month: a draft batch of the
    approved rewards with no hold (system session, all tenants)."""
    day = today or today_tehran()
    jalali_day = to_jalali(day).day
    period = files.period_of(day)
    made = 0
    for settings in (
        await session.scalars(
            select(OrgSettings).where(OrgSettings.payroll_cutoff_day == jalali_day)
        )
    ).all():
        exists = await session.scalar(
            select(func.count())
            .select_from(PayrollBatch)
            .where(PayrollBatch.tenant_id == settings.tenant_id, PayrollBatch.period == period)
        )
        payable = await session.scalar(
            select(func.count())
            .select_from(Reward)
            .where(
                Reward.tenant_id == settings.tenant_id,
                Reward.status == "approved",
                Reward.payroll_batch_id.is_(None),
            )
        )
        if exists or not payable:
            continue
        await create_batch(
            session, tenant_id=settings.tenant_id, actor_id="system", period=period, mapping_id=None
        )
        queue(
            session,
            tenant_id=settings.tenant_id,
            template="moaref.payroll_draft",
            recipient="role",
            ref="org:hr",
            channels=["in_app", "email"],
            data={"period": period},
            key=f"payroll_draft:{settings.tenant_id}:{period}",
        )
        made += 1
    return made
