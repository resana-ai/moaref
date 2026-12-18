"""Privacy by code (product doc §5 "retention and deletion", §10).

- ``core.dsr.requested``: export or erase a person's data across organisations, reported back to
  Core within 72 hours. Rewards stay as payroll records; the person's name leaves them.
- The candidate's status page: export their data or erase it, after an SMS code.
- Retention: unhired referrals lose their personal data ``retention_months`` after closing;
  unconfirmed résumé uploads go after 24 hours; click events after 13 months.
- ``core.consent.revoked``: the referral is withdrawn and destinations are told.
"""

import json
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.db import SessionMaker, tenant_session
from moaref_api.domain import contacts
from moaref_api.events.aside import answer
from moaref_api.events.outbox import audit
from moaref_api.models.member import LinkEvent, Member, MemberInvitation, ShareLink
from moaref_api.models.program import ReferableJob
from moaref_api.models.referral import Appeal, CandidateInvite, PendingUpload, Referral
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.platform.paths import segment
from moaref_api.services import intake
from moaref_api.services.common import get_or_404, now, secret, unseal, unseal_text
from moaref_api.services.members import unusable_hash
from moaref_api.settings import get_settings

# Core's data-subject request kinds, and ``erase`` for core.user.deleted, to what Moaref does
DSR_KINDS = {"access": "export", "delete": "erase", "erase": "erase"}

ERASED_NAME = "عضو حذف‌شده"
LINK_EVENT_MONTHS = 13


def referral_export(referral: Referral, job: ReferableJob | None) -> dict[str, Any]:
    data = unseal(referral.tenant_id, referral.candidate_enc) or {}
    return {
        "referral_id": referral.id,
        "organisation": referral.tenant_id,
        "job": job.title if job else None,
        "status": referral.status,
        "referred_at": referral.referred_at.isoformat(),
        "confirmed_at": referral.confirmed_at.isoformat() if referral.confirmed_at else None,
        "name": data.get("name"),
        "mobile": data.get("mobile"),
        "email": data.get("email"),
        "resume_on_file": bool(referral.resume_file_id),
        "relationship_declared_by_referrer": (referral.relationship or {}).get("kind"),
        "referrer_can_see_status": referral.referrer_can_see_status,
        "consent": referral.consent,
    }


async def erase_referral(
    session: AsyncSession, platform: Platform, referral: Referral, *, actor: str, reason: str
) -> None:
    """Withdraw if still open, then remove everything that identifies the candidate."""
    if not referral.anonymized:
        await intake.withdraw(session, platform, referral, actor=actor, reason=reason)
        if referral.resume_file_id:
            await platform.delete_file(referral.resume_file_id)
        intake.purge_candidate(referral)
        referral.mobile_key = referral.email_key = None
        referral.candidate_resana_user_id = None
        referral.status_token_hash = unusable_hash()
        invite = await session.get(CandidateInvite, referral.id)
        if invite is not None:
            await session.delete(invite)
        audit(
            session,
            tenant_id=referral.tenant_id,
            actor=actor,
            action="referral.erase",
            target=referral.id,
            details={"reason": reason},
        )


def erase_member(member: Member) -> None:
    """The member's name leaves every record; financial rows keep only their ids."""
    member.name = ERASED_NAME
    member.name_search = ""
    member.employee_code = None
    member.resana_user_id = None
    member.channel_links, member.channels = {}, []
    member.leaderboard_opt_in = member.show_name_on_links = False
    if member.status in {"active", "invited", "suspended"}:
        member.status, member.left_at = "left", now()
    member.version += 1


async def _subject_referrals(
    session: AsyncSession,
    tenant_id: str,
    *,
    user_id: str | None,
    phones: list[str],
    emails: list[str],
) -> list[Referral]:
    conditions = []
    if user_id:
        conditions.append(Referral.candidate_resana_user_id == user_id)
    for phone in phones:
        mobile = contacts.normalize_mobile(phone)
        keys = contacts.contact_keys(secret(), tenant_id, mobile, None) if mobile else None
        if keys is not None and keys.mobile:
            conditions.append(Referral.mobile_key == keys.mobile)
    for email in emails:
        keys = contacts.contact_keys(secret(), tenant_id, None, contacts.normalize_email(email))
        if keys.email:
            conditions.append(Referral.email_key == keys.email)
    if not conditions:
        return []
    return list(
        (
            await session.scalars(
                select(Referral).where(Referral.tenant_id == tenant_id, or_(*conditions))
            )
        ).all()
    )


async def on_dsr(
    session: AsyncSession, platform: Platform, event: dict[str, Any], *, report: bool = True
) -> dict[str, Any]:
    """Export or erase one person's data in every organisation that holds it (system session:
    every query below names its tenant explicitly)."""
    data = event["data"]
    # Core asks for ``access`` (an export) or ``delete``; core.user.deleted arrives as ``erase``
    kind = DSR_KINDS.get(str(data.get("kind")), "export")
    expected = data.get("products", [get_settings().oidc_audience])
    if (
        (report and segment(data.get("dsr_id")) is None)
        or not isinstance(expected, list)
        or get_settings().oidc_audience not in expected
    ):
        return {"kind": kind, "referrals": 0, "memberships": 0, "skipped": True}
    subject = data.get("subject") or {}
    if isinstance(subject, str):  # "user:usr_…"
        subject = {"user_id": subject.removeprefix("user:")}
    user_id = subject.get("user_id")
    phones = [str(p) for p in subject.get("phones") or [] if p]
    emails = [str(e) for e in subject.get("emails") or [] if e]
    tenants = set((await session.scalars(select(Referral.tenant_id).distinct())).all())
    if user_id:
        tenants |= set(
            (
                await session.scalars(
                    select(Member.tenant_id).where(Member.resana_user_id == user_id)
                )
            ).all()
        )
    found: dict[str, Any] = {"referrals": [], "memberships": []}
    for tenant_id in sorted(tenants):
        referrals = await _subject_referrals(
            session, tenant_id, user_id=user_id, phones=phones, emails=emails
        )
        members = (
            (
                await session.scalars(
                    select(Member).where(
                        Member.tenant_id == tenant_id, Member.resana_user_id == user_id
                    )
                )
            ).all()
            if user_id
            else []
        )
        for referral in referrals:
            job = await session.get(ReferableJob, referral.job_id)
            found["referrals"].append(referral_export(referral, job))
            if kind == "erase":
                await erase_referral(session, platform, referral, actor="dsr", reason="dsr")
        for member in members:
            rewards = (
                await session.scalars(select(Reward).where(Reward.member_id == member.id))
            ).all()
            links = (
                await session.scalars(select(ShareLink.id).where(ShareLink.member_id == member.id))
            ).all()
            appeals = (
                await session.scalars(
                    select(Appeal).where(
                        Appeal.tenant_id == tenant_id, Appeal.member_id == member.id
                    )
                )
            ).all()
            found["memberships"].append(
                {
                    "organisation": tenant_id,
                    "member_id": member.id,
                    "name": member.name,
                    "department": member.department,
                    "status": member.status,
                    "links": len(links),
                    "appeals": [
                        {
                            "id": appeal.id,
                            "subject": appeal.subject,
                            "body": appeal.body,
                            "supporting_info": unseal_text(tenant_id, appeal.supporting_info_enc),
                            "status": appeal.status,
                            "reason": appeal.reason,
                        }
                        for appeal in appeals
                    ]
                    if kind == "export"
                    else [],
                    "rewards": [
                        {"id": r.id, "status": r.status, "amount_irr": r.amount_irr}
                        for r in rewards
                    ],
                }
            )
            if kind == "erase":
                erase_member(member)
                # Preserve the ledger status and decision linkage without free-form personal data.
                for appeal in appeals:
                    appeal.body = ERASED_NAME
                    appeal.supporting_info_enc = None
                    appeal.reason = ERASED_NAME if appeal.reason else None
                await session.execute(
                    delete(MemberInvitation).where(MemberInvitation.member_id == member.id)
                )
        if referrals or members:
            audit(
                session,
                tenant_id=tenant_id,
                actor="dsr",
                action=f"dsr.{kind}",
                target=str(data.get("dsr_id") or "user_deleted"),
                details={"referrals": len(referrals), "memberships": len(members)},
            )
    if report and data.get("dsr_id"):
        export_file_id = None
        if kind == "export":
            export_file_id = await platform.upload_bytes(
                content=json.dumps(found, ensure_ascii=False, indent=2).encode(),
                filename=f"moaref-{data['dsr_id']}.json",
                content_type="application/json",
                purpose="dsr_export",
                org_id=None,
            )
        await answer(
            session,
            platform,
            dsr_id=str(data["dsr_id"]),
            status="completed",
            summary={
                "counts": {
                    "referrals": len(found["referrals"]),
                    "memberships": len(found["memberships"]),
                }
            },
            export_file_id=export_file_id,
        )
    return {
        "kind": kind,
        "referrals": len(found["referrals"]),
        "memberships": len(found["memberships"]),
    }


async def candidate_request(
    sessionmaker: SessionMaker, platform: Platform, token: str, kind: str
) -> dict[str, Any]:
    """From the candidate's status page (after the SMS code)."""
    tenant_id, referral_id = await intake.status_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        job = await session.get(ReferableJob, referral.job_id)
        if kind == "export":
            payload = referral_export(referral, job)
            payload["endorsement_present"] = bool(unseal_text(tenant_id, referral.endorsement_enc))
            file_id = await platform.upload_bytes(
                content=json.dumps(payload, ensure_ascii=False, indent=2).encode(),
                filename=f"moaref-{referral.id}.json",
                content_type="application/json",
                purpose="dsr_export",
                org_id=tenant_id,
            )
            audit(
                session,
                tenant_id=tenant_id,
                actor="candidate",
                action="referral.data_export",
                target=referral.id,
            )
            return {
                "kind": "export",
                "download_url": await platform.file_url(file_id, ttl_seconds=900),
            }
        await erase_referral(
            session, platform, referral, actor="candidate", reason="candidate_request"
        )
        return {"kind": "erase", "erased": True}


async def on_consent_revoked(
    session: AsyncSession, platform: Platform, event: dict[str, Any]
) -> int:
    grant_id = event["data"].get("grant_id")
    if not grant_id:
        return 0
    referrals = (
        await session.scalars(
            select(Referral).where(Referral.consent["grant_id"].astext == str(grant_id))
        )
    ).all()
    for referral in referrals:
        await intake.withdraw(
            session, platform, referral, actor="candidate", reason="consent_revoked"
        )
    return len(referrals)


async def retention(session: AsyncSession, platform: Platform) -> int:
    """03:00 Tehran, system session over all tenants."""
    handled = 0
    expired = (
        await session.scalars(
            select(Referral)
            .where(
                Referral.retention_until <= now(),
                Referral.anonymized.is_(False),
                Referral.status != "hired",
            )
            .limit(1000)
        )
    ).all()
    for referral in expired:
        if referral.resume_file_id:
            await platform.delete_file(referral.resume_file_id)
        intake.purge_candidate(referral)
        referral.mobile_key = referral.email_key = None
        referral.candidate_resana_user_id = None
        handled += 1
    stale = (
        await session.scalars(
            select(PendingUpload).where(
                PendingUpload.created_at <= now() - timedelta(hours=intake.PENDING_UPLOAD_HOURS)
            )
        )
    ).all()
    for upload in stale:
        await platform.delete_file(upload.file_id)
        await session.delete(upload)
        handled += 1
    result = await session.execute(
        delete(LinkEvent).where(LinkEvent.at <= now() - timedelta(days=30 * LINK_EVENT_MONTHS))
    )
    return handled + int(getattr(result, "rowcount", 0) or 0)
