"""Reactions to Core, Kadr, Fori and Pazira events, and to Moaref's own internal queues.

Every handler runs in a system session inside :func:`moaref_api.events.consumer.handle`, which
records the CloudEvent id first — a redelivered event changes nothing twice. Handlers name the
tenant in every query (``tenantid`` of the event).
"""

from datetime import date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.domain import contacts
from moaref_api.events.consumer import Handler
from moaref_api.models.member import Member
from moaref_api.models.ops import AtsConnection, Delivery, ExportJob, ImportJob
from moaref_api.models.platform import ErasedUser
from moaref_api.models.referral import PendingUpload, Referral, Suppression
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.services import (
    exports,
    intake,
    jobs,
    members,
    partners,
    privacy,
    sender,
    sync,
    tombstones,
)
from moaref_api.services import rewards as reward_service
from moaref_api.services.common import TEHRAN, now
from moaref_api.settings import get_settings

log = structlog.get_logger()

TOPICS = [
    "core.dsr",
    "core.member",
    "core.consent",
    "core.user",
    "core.org",
    "core.entitlement",
    "core.application",
    "core.file",
    "core.job",
    "core.contact",
    "moaref-int.notify",
    "moaref-int.delivery",
    "moaref-int.jobs",
]

# partners' topics, each behind its MOAREF_CONNECT_* switch (the product runs alone without them)
PARTNER_TOPICS = {
    "kadr": ["kadr.application", "kadr.job", "kadr.candidate"],
    "fori": ["fori.application", "fori.candidate"],
    "pazira": ["pazira.probation", "pazira.new_hire"],
}


def connected(partner: str) -> bool:
    return bool(getattr(get_settings(), f"connect_{partner}", False))


def topics() -> list[str]:
    """What the consumer subscribes to: Core's and Moaref's own, and each connected partner's."""
    return TOPICS + [t for p, names in PARTNER_TOPICS.items() if connected(p) for t in names]


def accepted(event_type: str) -> bool:
    """False for a partner's event while that partner is switched off."""
    partner = event_type.split(".", 1)[0]
    return partner not in PARTNER_TOPICS or connected(partner)


def _tenant(event: dict[str, Any]) -> str | None:
    value = event.get("tenantid") or event["data"].get("org_id") or event["data"].get("tenant_id")
    return str(value) if value else None


async def on_dsr_requested(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Export or erase a person's data in this product, then report back to Core."""
    result = await privacy.on_dsr(session, platform, event)
    log.info("dsr_processed", **result)


async def on_user_deleted(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """Core erased the account: the tombstone first (same transaction), then everything Moaref
    keeps on that person in every organisation. Core's ``core.dsr.requested`` that comes with it
    gets the answer (counts only) on ``/dsr/{id}/result``."""
    data = event["data"]
    user_id = data.get("user_id")
    if not user_id:
        return
    first = await tombstones.record_erased(session, str(user_id), data.get("erased_at"))
    erase = {"data": {"kind": "erase", "subject": {"user_id": str(user_id)}}}
    result = await privacy.on_dsr(session, platform, erase, report=False)
    if first:
        erased = await session.get(ErasedUser, str(user_id))
        if erased is not None:
            erased.counts = {k: int(result[k]) for k in ("referrals", "memberships")}


async def on_org_closed(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """The owner closed the organisation at Core: Moaref stops serving it. Its rows stay for the
    audit trail and payroll records; nothing goes out for it any more."""
    tenant_id = _tenant(event)
    if not tenant_id:
        return
    if await tombstones.record_closed(session, tenant_id, event["data"].get("closed_at")):
        await tombstones.close_org(session, tenant_id)  # once: a re-announcement changes nothing


async def on_member_removed(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Someone left the organisation: links stop, open rewards follow ``left_referrer_policy``."""
    tenant_id, user_id = _tenant(event), event["data"].get("user_id")
    if not tenant_id or not user_id:
        return
    member = await session.scalar(
        select(Member).where(Member.tenant_id == tenant_id, Member.resana_user_id == user_id)
    )
    if member is not None:
        await members.mark_left(session, member, actor_id="system")


async def on_consent_revoked(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    await privacy.on_consent_revoked(session, platform, event)


async def on_entitlement_changed(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    # entitlements are read from Core on each limited action; nothing is cached here
    log.info("entitlement_changed", org_id=_tenant(event))


async def _referral_by_application(
    session: AsyncSession, tenant_id: str, application_id: str
) -> Referral | None:
    return await session.scalar(
        select(Referral).where(
            Referral.tenant_id == tenant_id, Referral.ats["external_ref"].astext == application_id
        )
    )


async def on_application_status(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Kadr or Core reports a stage for an application Moaref created."""
    data, tenant_id = event["data"], _tenant(event)
    application_id = data.get("application_id")
    if not tenant_id or not application_id:
        return
    referral = (
        await _partner_referral(session, tenant_id, "kadr", data)
        if event["type"].startswith("kadr.")
        else await _referral_by_application(session, tenant_id, str(application_id))
    )
    if referral is None:
        return
    connection = (
        await session.get(AtsConnection, (referral.ats or {}).get("connection_id"))
        if (referral.ats or {}).get("connection_id")
        else None
    )
    hired = event["type"].endswith(".hired")
    # Kadr names the Resana status of its stage (core_status) next to its own stage name
    stage = (
        "hired"
        if hired
        else str(
            data.get("core_status")
            or data.get("to_stage")
            or data.get("stage")
            or data.get("status")
            or ""
        )
    )
    if stage:
        source = "kadr" if event["type"].startswith("kadr.") else "core"
        await sync.apply_external(
            session,
            connection,
            referral,
            stage,
            source=source,
            at_date=data.get("hire_date") or data.get("hired_at") or data.get("date"),
        )


def _source(event: dict[str, Any]) -> str:
    return "kadr" if event["type"].startswith("kadr.") else "core"


async def _shown(platform: Platform, event: dict[str, Any]) -> dict[str, Any] | None:
    """The job's title, city and public page: in the event, or (an event from before Core put them
    there) the board's own copy from ``GET /jobs/{id}``; None when the job is no longer there."""
    data: dict[str, Any] = event["data"]
    if data.get("title") or _source(event) != "core":
        return data
    return await platform.get_job(str(data["job_id"]))


async def on_job_opened(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    data, tenant_id = event["data"], _tenant(event)
    if not tenant_id or not data.get("job_id"):
        return
    shown = await _shown(platform, event)
    if not shown or not shown.get("title"):
        return
    ref = str(data["job_id"])
    known = await jobs.update_from_source(
        session,
        platform,
        tenant_id=tenant_id,
        source=_source(event),
        external_ref=ref,
        status="published",
        title=shown["title"],
        city=shown.get("city"),
        details_url=shown.get("url"),
    )
    if known is not None:
        return  # published again after a pause
    await jobs.suggest_from_source(
        session,
        tenant_id=tenant_id,
        source=_source(event),
        external_ref=ref,
        title=str(shown["title"]),
        department=data.get("department"),
        city=shown.get("city"),
        details_url=shown.get("url"),
    )


async def on_job_updated(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    data, tenant_id = event["data"], _tenant(event)
    if not tenant_id or not data.get("job_id"):
        return
    shown = await _shown(platform, event) or {}
    await jobs.update_from_source(
        session,
        platform,
        tenant_id=tenant_id,
        source=_source(event),
        external_ref=str(data["job_id"]),
        status=str(data.get("status") or shown.get("status") or ""),
        title=shown.get("title"),
        city=shown.get("city"),
        details_url=shown.get("url"),
    )


async def on_job_closed(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """``reason: org_closed`` (Core closes the organisation's jobs just before it announces the
    closure): the job closes without telling link holders, who belong to a closed organisation."""
    data, tenant_id = event["data"], _tenant(event)
    if not tenant_id or not data.get("job_id"):
        return
    await jobs.close_from_source(
        session,
        tenant_id=tenant_id,
        source=_source(event),
        external_ref=str(data["job_id"]),
        notify=data.get("reason") != "org_closed",
    )


async def _hired_referral(
    session: AsyncSession, tenant_id: str, data: dict[str, Any]
) -> Referral | None:
    """Pazira names the hire by ``source_ref`` ``{product, ref_id}``: the application in the
    product that hired (Kadr, Fori, Resana's board), which is where Moaref delivered the referral.
    Without it, the hired candidate's Resana account."""
    source = data.get("source_ref")
    user_id = data.get("resana_user_id")
    query = select(Referral).where(Referral.tenant_id == tenant_id, Referral.status == "hired")
    if isinstance(source, dict) and source.get("ref_id"):
        ref, product = str(source["ref_id"]), str(source.get("product") or "")
        if product not in {"core", "kadr", "fori", "niroo"}:
            return None
        direct = and_(
            Referral.ats["kind"].astext == product, Referral.ats["external_ref"].astext == ref
        )
        query = query.where(or_(direct, Referral.ats[f"{product}_application_id"].astext == ref))
    elif source is None and user_id:
        query = query.where(Referral.candidate_resana_user_id == str(user_id))
    else:
        return None
    # Never pick the latest hire of a returning employee. HR resolves ambiguous rewards.
    found = (await session.scalars(query.with_for_update())).all()
    if len(found) > 1:
        rewards = await session.scalars(
            select(Reward)
            .where(
                Reward.tenant_id == tenant_id,
                Reward.referral_id.in_([r.id for r in found]),
                Reward.status == "pending_probation",
            )
            .with_for_update()
        )
        for reward in rewards:
            if not reward_service.hold_active(reward):
                reward.attention = "ambiguous_hire"
                reward_service.set_hold(reward, "manual", "pazira", "ambiguous hire")
        return None
    referral = found[0] if found else None
    if referral and user_id and referral.candidate_resana_user_id not in (None, str(user_id)):
        return None
    return referral


def _probation_result(data: dict[str, Any]) -> tuple[str, date] | None:
    """A malformed event is never evidence of a passed probation."""
    outcome = data.get("outcome")
    if outcome not in ("passed", "not_passed", "left"):
        return None
    try:
        ended = datetime.fromisoformat(str(data.get("ended_at") or ""))
    except ValueError:
        return None
    if ended.tzinfo is None:
        return None
    return str(outcome), ended.astimezone(TEHRAN).date()


async def on_probation_ended(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Pazira knows the real probation end from the contract: ``passed`` makes the reward due
    (HR still confirms employment); ``not_passed`` or ``left`` holds it for HR to void."""
    data, tenant_id = event["data"], _tenant(event)
    result = _probation_result(data)
    if not tenant_id or data.get("tenant_id") != tenant_id or result is None:
        log.warning("invalid_probation_event", tenant_id=tenant_id)
        return
    referral = await _hired_referral(session, tenant_id, data)
    if referral is None:
        log.info("probation_unmatched", tenant_id=tenant_id)
        return
    reward = await session.scalar(
        select(Reward)
        .where(Reward.tenant_id == tenant_id, Reward.referral_id == referral.id)
        .with_for_update()
    )
    if reward is None or reward.status != "pending_probation":
        return
    outcome, ended = result
    if reward.eligibility_source == "pazira" and ended < reward.eligible_at:
        return
    reward.eligible_at = ended
    reward.eligibility_source = "pazira"
    if outcome != "passed":
        reward.attention = f"probation_{outcome}"[:30]
        reward_service.set_hold(reward, "manual", "pazira", f"probation {outcome}")
    reward.version += 1


async def on_new_hire_withdrawn(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """The person will not start (Pazira says at which stage and why, in general terms): the
    reward is flagged for HR's decision."""
    data, tenant_id = event["data"], _tenant(event)
    if not tenant_id or data.get("tenant_id") != tenant_id:
        return
    referral = await _hired_referral(session, tenant_id, data)
    if referral is not None:
        await reward_service.on_withdrawn(session, referral)


async def _partner_referral(
    session: AsyncSession, tenant_id: str, partner: str, data: dict[str, Any]
) -> Referral | None:
    """The referral behind a Kadr or Fori application: by that product's application id once
    known, else by the application on Resana's board Moaref delivered it to
    (``resana_application_id``), else by ``referral_ref`` when HR invited the friend there with
    Moaref's referral id. The product's own id is kept on the referral
    (``ats.<partner>_application_id``) so that its later events, which carry only that id, find
    it."""
    key = f"{partner}_application_id"
    application_id = str(data.get("application_id") or "")
    found = (
        await session.scalar(
            select(Referral).where(
                Referral.tenant_id == tenant_id, Referral.ats[key].astext == application_id
            )
        )
        if application_id
        else None
    )
    if found is None and data.get("resana_application_id"):
        found = await _referral_by_application(
            session, tenant_id, str(data["resana_application_id"])
        )
    if found is None and application_id:  # Moaref delivered to the product itself
        found = await _referral_by_application(session, tenant_id, application_id)
    if found is None and data.get("referral_ref"):
        named = await session.get(Referral, str(data["referral_ref"]))
        found = named if named is not None and named.tenant_id == tenant_id else None
    known = (found.ats or {}).get(key) if found is not None else None
    if found is not None and application_id and known != application_id:
        found.ats = {**(found.ats or {}), key: application_id}
    return found


async def on_fori_application(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """``fori.application.received``: a referred friend's application reached a branch."""
    tenant_id = _tenant(event)
    if tenant_id:
        await _partner_referral(session, tenant_id, "fori", event["data"])


async def on_fori_status(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """``fori.application.status_changed``; ``hired`` waits for ``fori.candidate.hired``, which
    brings the offer and the hand-over."""
    data, tenant_id = event["data"], _tenant(event)
    status = str(data.get("status") or "")
    if not tenant_id or not status or status == "hired":
        return
    referral = await _partner_referral(session, tenant_id, "fori", data)
    if referral is not None:
        await sync.apply_external(session, None, referral, status, source="fori")


async def on_fori_hired(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """``fori.candidate.hired``: hired, with the first working day from Fori's hires (a
    cross-product token, ``fori.hires:read``); the day of the accepted offer when Fori does not
    say. The probation, and so the reward, count from that day."""
    data, tenant_id = event["data"], _tenant(event)
    if not tenant_id or not data.get("application_id"):
        return
    referral = await _partner_referral(session, tenant_id, "fori", data)
    if referral is None:
        return
    hired_on = (
        datetime.fromisoformat(str(data["hired_at"]).replace("Z", "+00:00")).astimezone(TEHRAN)
        if data.get("hired_at")
        else now().astimezone(TEHRAN)
    ).date()
    start = await partners.fori_start_date(
        platform,
        tenant_id=tenant_id,
        application_id=str(data["application_id"]),
        since=hired_on,
    )
    if referral.status == "hired":
        if start is not None:
            await reward_service.move_hire_date(session, referral, start)
        return
    await sync.apply_external(
        session, None, referral, "hired", source="fori", at_date=(start or hired_on).isoformat()
    )


async def on_file_scanned(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    """An infected résumé is removed; the referral stays, without the file."""
    data = event["data"]
    if data.get("verdict") not in {"infected", "malicious"}:
        return
    file_id = str(data.get("file_id"))
    pending = await session.scalar(select(PendingUpload).where(PendingUpload.file_id == file_id))
    if pending is not None:
        await session.delete(pending)
    for referral in (
        await session.scalars(select(Referral).where(Referral.resume_file_id == file_id))
    ).all():
        referral.resume_file_id, referral.extraction = None, None
        referral.flags = sorted({*referral.flags, "resume_removed"})
    await platform.delete_file(file_id)


async def on_contact_unsubscribed(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Mirror Core's opt-out so Moaref refuses before trying to message the number again."""
    data, tenant_id = event["data"], _tenant(event)
    mobile = contacts.normalize_mobile(str(data.get("phone") or ""))
    if not tenant_id or mobile is None:
        return
    key = intake.mobile_key_of(tenant_id, mobile)
    row = await session.get(Suppression, {"contact_key": key, "tenant_id": tenant_id})
    until = now() + timedelta(days=intake.SUPPRESSION_DAYS)
    if row is None:
        session.add(
            Suppression(contact_key=key, tenant_id=tenant_id, until=until, reason="unsubscribed")
        )
    else:
        row.until = max(row.until, until)


async def on_notify(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    await sender.send(session, platform, event)


async def on_delivery(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> None:
    delivery = await session.get(Delivery, event["data"]["delivery_id"], with_for_update=True)
    if delivery is not None and delivery.status == "pending" and delivery.next_attempt_at <= now():
        await sync.deliver(session, platform, sync.http_client(), delivery)


async def on_job_requested(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> None:
    """Imports and exports requested from the API, run here so requests stay fast."""
    kind, row_id = event["data"]["kind"], event["data"]["id"]
    if kind == "export":
        export = await session.get(ExportJob, row_id)
        if export is not None:
            await exports.run(session, platform, export)
        return
    imported = await session.get(ImportJob, row_id)
    if imported is None or imported.status not in {"queued", "running"}:
        return
    imported.status = "running"
    match imported.kind:
        case "members":
            await members.run_member_import(session, platform, imported)
        case "jobs":
            await jobs.run_job_import(session, platform, imported)
        case "ats_status":
            await sync.run_status_import(session, platform, imported)


HANDLERS: dict[str, Handler] = {
    "core.dsr.requested": on_dsr_requested,
    "core.user.deleted": on_user_deleted,
    "core.org.closed": on_org_closed,
    "core.member.removed": on_member_removed,
    "core.consent.revoked": on_consent_revoked,
    "core.entitlement.changed": on_entitlement_changed,
    "core.application.status_changed": on_application_status,
    "core.file.scanned": on_file_scanned,
    "core.contact.unsubscribed": on_contact_unsubscribed,
    "core.job.published": on_job_opened,
    "core.job.updated": on_job_updated,
    "core.job.closed": on_job_closed,
    "kadr.application.stage_changed": on_application_status,
    "kadr.candidate.hired": on_application_status,
    "kadr.job.published": on_job_opened,
    "kadr.job.closed": on_job_closed,
    "fori.application.received": on_fori_application,
    "fori.application.status_changed": on_fori_status,
    "fori.candidate.hired": on_fori_hired,
    "pazira.probation.ended": on_probation_ended,
    "pazira.new_hire.withdrawn": on_new_hire_withdrawn,
    "moaref-int.notify.requested": on_notify,
    "moaref-int.delivery.requested": on_delivery,
    "moaref-int.jobs.requested": on_job_requested,
}
