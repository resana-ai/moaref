"""Intake (product doc §3 "receiving referrals and candidate consent", §4 ``moaref-intake``).

Two ways in:

- **Link** — a friend opens a member's personal link, signs in with Resana (SMS code), uploads a
  résumé and consents. The referral is born confirmed.
- **Direct** (portal, bot, MCP) — the member enters a name and mobile; the candidate gets one SMS
  (and at most one reminder) and confirms or declines. Until then only the encrypted name and
  mobile exist, invisible to HR, for at most 14 days. «نه، ممنون» erases them at once and blocks
  messages from this organisation for 12 months.

On confirmation the first-referrer rule decides credit (see :mod:`moaref_api.domain.referrals`),
conflict-of-interest flags are computed, the referral is delivered to the organisation's
destination and the referrer is told — without names.
"""

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.db import SessionMaker, system_session, tenant_session
from moaref_api.domain import contacts
from moaref_api.domain import referrals as rules
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit, emit
from moaref_api.ids import new_id
from moaref_api.models.member import LinkEvent, Member, MemberInvitation, ShareLink
from moaref_api.models.program import OrgSettings, Program, ReferableJob
from moaref_api.models.referral import (
    CandidateInvite,
    ConflictCheck,
    DuplicateDecision,
    PendingUpload,
    Referral,
    ReferralStatusChange,
    Suppression,
)
from moaref_api.platform import Platform
from moaref_api.ratelimit import Counters
from moaref_api.schemas.referrals import (
    ApplyIn,
    ApplyOut,
    CandidateStatusOut,
    DirectReferralIn,
    DirectReferralOut,
    InvitationConfirmIn,
    InvitationOut,
    JobRef,
    LandingOut,
)
from moaref_api.services import programs as program_service
from moaref_api.services import tokens
from moaref_api.services.common import (
    get_or_404,
    next_midnight_tehran,
    now,
    org_settings,
    seal,
    secret,
    start_of_day_tehran,
    unseal,
)
from moaref_api.services.members import unusable_hash
from moaref_api.services.notify import member_channels, queue
from moaref_api.services.tombstones import open_tenant
from moaref_common.crypto import contact_key, token_hash
from moaref_common.money import Money

INVITE_DAYS = 14
REMINDER_AFTER = timedelta(hours=72)
SUPPRESSION_DAYS = 365
PENDING_UPLOAD_HOURS = 24


# --- shared helpers ----------------------------------------------------------------------------


async def company(
    platform: Platform, settings: OrgSettings | None, tenant_id: str
) -> dict[str, Any]:
    org = await platform.get_org(tenant_id)
    branding = (settings.branding if settings else None) or {}
    return {
        "id": tenant_id,
        "name": branding.get("name") or org.name,
        "logo_url": branding.get("logo_url"),
        "accent": branding.get("accent"),
        "welcome": branding.get("welcome"),
    }


def job_public(job: ReferableJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "title": job.title,
        "department": job.department,
        "city": job.city,
        "remote": job.remote,
        "employment_type": job.employment_type,
        "summary": job.summary,
        "details_url": job.details_url,
    }


def consent_text(company_name: str, job_title: str, referrer_name: str | None) -> dict[str, Any]:
    """What the candidate agrees to (product doc §10): who referred them, for which job, what data
    goes where, for how long, and what the referrer sees."""
    return {
        "company": company_name,
        "job": job_title,
        "referrer": referrer_name,
        "data": ["name", "mobile", "email", "resume"],
        "recipient": "hr",
        "retention_months": 12,
        "referrer_sees": "coarse_status_if_allowed",
    }


async def _lock_contacts(session: AsyncSession, tenant_id: str, keys: list[str]) -> None:
    """Serialise confirmations of the same person in one organisation (first-referrer rule)."""
    for key in sorted(keys):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
            {"k": f"{tenant_id}:{key}"},
        )


async def _same_person(session: AsyncSession, referral: Referral) -> list[Referral]:
    """Only the mobile verified at Core says who somebody is. An e-mail is typed, so an equal one
    is a hint for HR (``_suggest_same_email``) and never decides credit."""
    if not referral.mobile_key:
        return []
    return list(
        (
            await session.scalars(
                select(Referral).where(
                    Referral.mobile_key == referral.mobile_key, Referral.id != referral.id
                )
            )
        ).all()
    )


def _candidate(referral: Referral) -> rules.Candidate:
    return rules.Candidate(
        id=referral.id,
        referred_at=referral.referred_at,
        confirmed=referral.confirmed_at is not None,
        status=rules.Status(referral.status),
    )


def record_status(
    session: AsyncSession,
    referral: Referral,
    to: str,
    *,
    source: str,
    actor: str | None,
    reason: str | None = None,
) -> ReferralStatusChange:
    change = ReferralStatusChange(
        id=new_id("rsc"),
        tenant_id=referral.tenant_id,
        referral_id=referral.id,
        from_status=referral.status if referral.status != to else None,
        to_status=to,
        source=source,
        actor=actor,
        reason=reason,
    )
    session.add(change)
    previous = referral.status
    referral.status = to
    referral.status_changed_at = now()
    referral.version += 1
    if to in rules.CLOSED:
        referral.closed_at = referral.closed_at or now()
    if previous != to and to not in rules.UNCONFIRMED and previous not in rules.UNCONFIRMED:
        emit(
            session,
            type="moaref.referral.status_changed",
            subject=referral.id,
            data={
                "referral_id": referral.id,
                "tenant_id": referral.tenant_id,
                "from": previous,
                "to": to,
                "coarse_status": rules.coarse_status(rules.Status(to)).value,
                "source": source,
                "ats_ref": (referral.ats or {}).get("external_ref"),
                "hire_date": referral.hire_date.isoformat() if referral.hire_date else None,
                "actor": {"type": "system" if actor in {None, "system"} else "user", "id": actor},
                "changed_at": now().isoformat(),
            },
            tenant_id=referral.tenant_id,
        )
    return change


async def hiring_manager_department(session: AsyncSession, job: ReferableJob) -> str | None:
    if not job.hiring_manager_user_id:
        return None
    manager = await session.scalar(
        select(Member).where(Member.resana_user_id == job.hiring_manager_user_id)
    )
    return manager.department if manager else None


async def compute_flags(
    session: AsyncSession, referral: Referral, job: ReferableJob, member: Member
) -> list[str]:
    flags = rules.conflict_flags(
        relationship=(referral.relationship or {}).get("kind"),
        referrer_user_id=member.resana_user_id,
        referrer_department=member.department,
        hiring_manager_user_id=job.hiring_manager_user_id,
        hiring_manager_department=await hiring_manager_department(session, job),
    )
    return [f.value for f in flags]


async def refresh_conflict(
    session: AsyncSession, referral: Referral, job: ReferableJob, member: Member, program: Program
) -> None:
    flags = await compute_flags(session, referral, job, member)
    referral.flags = flags
    check = await session.get(ConflictCheck, referral.id)
    if not flags:
        if check is not None and check.review_state == "pending":
            check.flags = []
        return
    if check is None:
        check = ConflictCheck(
            referral_id=referral.id,
            tenant_id=referral.tenant_id,
            flags=flags,
            review_state="pending",
            panel_exclusion="ats_enforced"
            if job.ats_connection_id and await _is_kadr(session, job)
            else "pending",
        )
        session.add(check)
    elif set(flags) != set(check.flags):
        check.flags, check.review_state = flags, "pending"
    if program.panel_exclusion_attested and check.panel_exclusion == "pending":
        check.panel_exclusion = "program_attested"


async def _is_kadr(session: AsyncSession, job: ReferableJob) -> bool:
    from moaref_api.models.ops import AtsConnection

    connection = (
        await session.get(AtsConnection, job.ats_connection_id) if job.ats_connection_id else None
    )
    return connection is not None and connection.kind == "kadr"


async def recompute_flags_for_job(session: AsyncSession, job: ReferableJob) -> None:
    """A new hiring manager re-evaluates the flags of every open referral of the job."""
    program = await get_or_404(session, Program, job.program_id)
    for referral in (
        await session.scalars(
            select(Referral).where(
                Referral.job_id == job.id, Referral.status.in_(tuple(rules.OPEN))
            )
        )
    ).all():
        member = await session.get(Member, referral.referrer_member_id)
        if member is not None:
            await refresh_conflict(session, referral, job, member, program)


async def is_suppressed(session: AsyncSession, tenant_id: str, key: str | None) -> bool:
    if key is None:
        return False
    row = await session.get(Suppression, {"contact_key": key, "tenant_id": tenant_id})
    return row is not None and row.until > now()


async def _is_member_contact(session: AsyncSession, key: str | None) -> bool:
    """A number that belongs to an active member cannot be referred (they work here)."""
    if key is None:
        return False
    found = await session.scalar(
        select(func.count())
        .select_from(MemberInvitation)
        .join(Member, Member.id == MemberInvitation.member_id)
        .where(MemberInvitation.target_hmac == key, Member.status == "active")
    )
    return bool(found)


def mobile_key_of(tenant_id: str, mobile_e164: str) -> str:
    return contact_key(secret(), tenant_id, f"tel:{mobile_e164}")


def _member_contact_key(tenant_id: str, mobile_e164: str) -> str:
    # invitations store HMAC of the bare value (see services.members.invite)
    return contact_key(secret(), tenant_id, mobile_e164)


# --- eligibility ------------------------------------------------------------------------------


async def ensure_can_refer(
    session: AsyncSession, member: Member, job: ReferableJob, *, direct: bool
) -> Program:
    """terms-not-accepted · member-inactive · job-not-referable (paused program, closed job, out of
    scope) — the checks shared by links, direct referrals and MCP."""
    if member.status != "active":
        raise Problem(
            403, "member-inactive", "Your membership is not active", current_status=member.status
        )
    program = await get_or_404(session, Program, job.program_id)
    if program.status != "active" or job.status != "open":
        raise Problem(409, "job-not-referable", "This job cannot take referrals right now")
    from moaref_api.services.members import in_scope

    if not in_scope(program, member):
        raise Problem(
            409,
            "job-not-referable",
            "This job cannot take referrals right now",
            detail="out of scope",
        )
    if direct and not program.direct_referral_enabled:
        raise Problem(
            409,
            "job-not-referable",
            "This job cannot take referrals right now",
            detail="direct referrals off",
        )
    if not await program_service.accepted_current(session, member.id, program):
        raise Problem(
            403,
            "terms-not-accepted",
            "Accept the current program terms to continue",
            terms_url=f"/terms/{program.id}/{program.terms_version}",
            program_id=program.id,
        )
    return program


# --- direct referrals (portal, bot, MCP) --------------------------------------------------------


async def direct_referral(
    session: AsyncSession,
    platform: Platform,
    counters: Counters,
    member: Member,
    data: DirectReferralIn,
    *,
    mode: str = "direct",
    actor_id: str,
    agent: str | None = None,
    run_id: str | None = None,
) -> DirectReferralOut:
    """``actor_id`` is the referrer; ``agent`` (and its ``run_id``) when an agent acted for them."""
    job = await get_or_404(session, ReferableJob, data.job_id)
    program = await ensure_can_refer(session, member, job, direct=True)
    if data.relationship is None:
        raise Problem(422, "relationship-required", "Declare your relationship with this person")
    settings = await org_settings(session, member.tenant_id)
    day_key = f"direct:{member.tenant_id}:{member.id}:{start_of_day_tehran().date()}"
    attempts = await counters.incr(day_key, 26 * 3600)
    if attempts > settings.daily_direct_limit:
        retry = int((next_midnight_tehran() - now()).total_seconds())
        raise Problem(
            429,
            "daily-referral-limit",
            "Daily direct referral limit reached",
            retry_after=retry,
            limit=settings.daily_direct_limit,
        )
    remaining = max(settings.daily_direct_limit - attempts, 0)
    name = contacts.normalize_name(data.candidate.name)
    mobile = contacts.normalize_mobile(data.candidate.mobile)
    if not contacts.valid_name(name):
        raise Problem(422, "validation-error", "Invalid input", detail="candidate name")
    if mobile is None:
        raise Problem(422, "validation-error", "Invalid input", detail="candidate mobile")
    keys = contacts.contact_keys(secret(), member.tenant_id, mobile, None)
    if (
        await is_suppressed(session, member.tenant_id, keys.mobile)
        or await _is_member_contact(session, _member_contact_key(member.tenant_id, mobile))
        or not contacts.sms_reachable(mobile)
    ):
        raise Problem(409, "candidate-not-referable", "This person cannot be referred")
    await _lock_contacts(session, member.tenant_id, keys.values())
    existing = list(
        (await session.scalars(select(Referral).where(Referral.mobile_key == keys.mobile))).all()
    )
    if rules.blocks_new_direct_referral(
        [_candidate(r) for r in existing if r.status in {"pending_candidate"} or r.confirmed_at],
        now=now(),
        ownership_days=program.ownership_days,
    ):
        raise Problem(
            409, "already-referred", "Already referred; credit goes to the first referrer"
        )
    referred_at = now()
    _, snapshot = await program_service.compute_reward(session, job, referred_at)
    referral = Referral(
        id=new_id("ref"),
        tenant_id=member.tenant_id,
        program_id=program.id,
        job_id=job.id,
        referrer_member_id=member.id,
        mode=mode,
        campaign_id=snapshot.campaign_id if snapshot else None,
        candidate_enc=seal(member.tenant_id, {"name": name, "mobile": mobile, "email": None}),
        candidate_display=contacts.display_name(name),
        name_index=contacts.name_index(secret(), member.tenant_id, name),
        mobile_key=keys.mobile,
        relationship={
            "kind": data.relationship,
            "note": data.relationship_note,
            "declared_at": referred_at.isoformat(),
            "candidate_flagged": False,
        },
        endorsement_enc=seal(member.tenant_id, data.endorsement) if data.endorsement else None,
        status="pending_candidate",
        referred_at=referred_at,
        status_changed_at=referred_at,
        flags=[],
    )
    session.add(referral)
    invite = CandidateInvite(
        referral_id=referral.id,
        tenant_id=member.tenant_id,
        token_hash=unusable_hash(),
        sent_at=referred_at,
        expires_at=referred_at + timedelta(days=INVITE_DAYS),
    )
    invite.token_hash = token_hash(tokens.candidate_invite(invite))
    session.add(invite)
    session.add(
        ReferralStatusChange(
            id=new_id("rsc"),
            tenant_id=member.tenant_id,
            referral_id=referral.id,
            from_status=None,
            to_status="pending_candidate",
            source="system",
            actor=actor_id,
        )
    )
    queue(
        session,
        tenant_id=member.tenant_id,
        template="moaref.candidate_invite",
        recipient="candidate",
        ref=referral.id,
        channels=["sms"],
        data={"referral_id": referral.id},
        key=f"cand_invite:{referral.id}",
        quiet_hours=True,
    )
    audit(
        session,
        tenant_id=member.tenant_id,
        actor=actor_id,
        agent=agent,
        action="referral.direct",
        target=referral.id,
        details={"mode": mode, **({"run_id": run_id} if run_id else {})},
    )
    await session.flush()
    return DirectReferralOut(
        id=referral.id,
        status="pending_candidate",
        job=JobRef(id=job.id, title=job.title),
        candidate={
            "display_name": referral.candidate_display or "",
            "mobile_masked": contacts.mask_mobile(mobile),
        },
        invite={"channel": "sms", "expires_at": invite.expires_at},
        reward_preview={
            "amount": Money(amount=snapshot.amount_irr),
            "campaign_id": snapshot.campaign_id,
        }
        if snapshot
        else None,
        daily_direct_remaining=remaining,
    )


async def cancel_direct(session: AsyncSession, member: Member, referral: Referral) -> None:
    """The referrer withdraws a direct referral before the candidate confirms; data goes at once."""
    if referral.referrer_member_id != member.id:
        raise Problem(404, "not-found", "Not found")
    if referral.status != "pending_candidate":
        raise Problem(409, "invalid-transition", "Only unconfirmed referrals can be cancelled")
    purge_candidate(referral)
    record_status(
        session,
        referral,
        "withdrawn",
        source="system",
        actor=member.resana_user_id,
        reason="cancelled_by_referrer",
    )
    invite = await session.get(CandidateInvite, referral.id)
    if invite is not None:
        await session.delete(invite)


def purge_candidate(referral: Referral) -> None:
    """Erase everything that identifies the candidate; keep only the statistical row."""
    referral.candidate_enc = None
    referral.candidate_display = None
    referral.name_index = []
    referral.endorsement_enc = None
    referral.extraction = None
    referral.resume_file_id = None
    referral.anonymized = True


# --- public: landing page and link apply ------------------------------------------------------


async def _link_context(sessionmaker: SessionMaker, code: str) -> tuple[str, str]:
    async with system_session(sessionmaker) as session:
        row = (
            await session.execute(
                select(ShareLink.tenant_id, ShareLink.id).where(
                    ShareLink.code == code, open_tenant(ShareLink.tenant_id)
                )
            )
        ).first()
    if row is None:
        raise Problem(410, "link-expired", "This link is no longer active")
    return row[0], row[1]


async def landing(sessionmaker: SessionMaker, platform: Platform, code: str) -> LandingOut:
    tenant_id, link_id = await _link_context(sessionmaker, code)
    async with tenant_session(sessionmaker, tenant_id) as session:
        link = await get_or_404(session, ShareLink, link_id)
        member = await get_or_404(session, Member, link.member_id)
        job = await get_or_404(session, ReferableJob, link.job_id)
        program = await get_or_404(session, Program, job.program_id)
        settings = await session.get(OrgSettings, tenant_id)
        info = await company(platform, settings, tenant_id)
        referrer = member.name if link.show_name else None
        if link.revoked_at or member.status != "active":
            return LandingOut(
                state="link_inactive",
                company=info,
                job=None,
                referrer_name=None,
                alternatives=await _alternatives(session, program.id),
            )
        if program.status != "active":
            return LandingOut(
                state="program_paused", company=info, job=job_public(job), referrer_name=referrer
            )
        if job.status != "open":
            return LandingOut(
                state="job_closed",
                company=info,
                job=job_public(job),
                referrer_name=referrer,
                alternatives=await _alternatives(session, program.id)
                if program.link_carry_over
                else [],
            )
        return LandingOut(
            state="open",
            company=info,
            job=job_public(job),
            referrer_name=referrer,
            resume_required=job.resume_required,
            consent=consent_text(str(info["name"]), job.title, referrer),
        )


async def _alternatives(session: AsyncSession, program_id: str) -> list[dict[str, Any]]:
    jobs = (
        await session.scalars(
            select(ReferableJob)
            .where(ReferableJob.program_id == program_id, ReferableJob.status == "open")
            .order_by(ReferableJob.title)
            .limit(20)
        )
    ).all()
    return [job_public(j) for j in jobs]


async def track(
    session: AsyncSession,
    link_id: str,
    kind: str,
    *,
    visitor: str | None = None,
    ua: str | None = None,
    channel: str | None = None,
) -> None:
    link = await session.get(ShareLink, link_id)
    if link is not None:
        session.add(
            LinkEvent(
                tenant_id=link.tenant_id,
                link_id=link_id,
                kind=kind,
                visitor_hash=visitor,
                ua_class=ua,
                channel=channel,
            )
        )


async def resume_upload(
    sessionmaker: SessionMaker,
    platform: Platform,
    code: str,
    *,
    filename: str,
    content_type: str,
    size: int,
) -> tuple[str, Any]:
    tenant_id, link_id = await _link_context(sessionmaker, code)
    upload = await platform.create_upload(
        filename=filename,
        content_type=content_type,
        size=size,
        purpose="resume_pending",
        org_id=tenant_id,
    )
    async with tenant_session(sessionmaker, tenant_id) as session:
        session.add(PendingUpload(tenant_id=tenant_id, file_id=upload.file_id, link_id=link_id))
        await track(session, link_id, "form_start")
    return upload.file_id, upload


async def invitation_resume_upload(
    sessionmaker: SessionMaker,
    platform: Platform,
    token: str,
    *,
    filename: str,
    content_type: str,
    size: int,
) -> tuple[str, Any]:
    """Résumé upload for a direct-referral invitation (the job may require one)."""
    tenant_id, _ = await _invite_context(sessionmaker, token)
    upload = await platform.create_upload(
        filename=filename,
        content_type=content_type,
        size=size,
        purpose="resume_pending",
        org_id=tenant_id,
    )
    async with tenant_session(sessionmaker, tenant_id) as session:
        session.add(PendingUpload(tenant_id=tenant_id, file_id=upload.file_id, link_id=None))
    return upload.file_id, upload


async def pending_prefill(
    sessionmaker: SessionMaker, platform: Platform, tenant_id: str, file_id: str
) -> dict[str, Any] | None:
    """Pre-fill from a résumé, but only one uploaded through this organisation's own form."""
    async with tenant_session(sessionmaker, tenant_id) as session:
        if await session.get(PendingUpload, file_id) is None:
            raise Problem(404, "not-found", "Not found")
    return await prefill(platform, file_id)


async def link_tenant(sessionmaker: SessionMaker, code: str) -> str:
    return (await _link_context(sessionmaker, code))[0]


async def invite_tenant(sessionmaker: SessionMaker, token: str) -> str:
    return (await _invite_context(sessionmaker, token))[0]


async def prefill(platform: Platform, file_id: str) -> dict[str, Any] | None:
    """Résumé parsing only pre-fills the form the candidate reviews; failure never blocks. The
    file stays at Core (``retain``): it is the résumé HR opens, and Core deletes an unretained
    file as soon as it has parsed it."""
    try:
        parsed = await platform.parse_document(file_id=file_id, kind="resume", retain=True)
    except Problem:
        return None
    return dict(parsed.get("fields") or {})


async def apply(
    sessionmaker: SessionMaker, platform: Platform, candidate_user_id: str, code: str, data: ApplyIn
) -> ApplyOut:
    tenant_id, link_id = await _link_context(sessionmaker, code)
    user = await platform.get_user(candidate_user_id)
    mobile = contacts.normalize_mobile(user.phone or "")
    if mobile is None:
        raise Problem(
            403, "forbidden", "Not allowed", detail="a verified mobile number is required"
        )
    async with tenant_session(sessionmaker, tenant_id) as session:
        link = await get_or_404(session, ShareLink, link_id)
        member = await get_or_404(session, Member, link.member_id)
        job = await get_or_404(session, ReferableJob, link.job_id)
        program = await get_or_404(session, Program, job.program_id)
        if link.revoked_at or member.status != "active":
            raise Problem(410, "link-expired", "This link is no longer active")
        if member.resana_user_id == candidate_user_id:
            raise Problem(409, "candidate-not-referable", "This person cannot be referred")
        if data.job_id and data.job_id != job.id:
            if job.status == "open" or not program.link_carry_over:
                raise Problem(409, "job-not-referable", "This job cannot take referrals right now")
            job = await get_or_404(session, ReferableJob, data.job_id)
            if job.program_id != program.id:
                raise Problem(409, "job-not-referable", "This job cannot take referrals right now")
        if program.status != "active" or job.status != "open":
            raise Problem(409, "job-not-referable", "This job cannot take referrals right now")
        if job.resume_required and not data.resume_file_id:
            raise Problem(422, "file-required", "Upload the file first", field="resume_file_id")
        email = contacts.normalize_email(data.email)
        if data.email and email is None:
            raise Problem(422, "validation-error", "Invalid input", detail="email")
        name = contacts.normalize_name(data.name)
        if not contacts.valid_name(name):
            raise Problem(422, "validation-error", "Invalid input", detail="name")
        referred_at = now()
        # a link names no one: the referral of this person happens when they apply through it
        _, snapshot = await program_service.compute_reward(session, job, referred_at)
        referral = Referral(
            id=new_id("ref"),
            tenant_id=tenant_id,
            program_id=program.id,
            job_id=job.id,
            referrer_member_id=member.id,
            link_id=link.id,
            campaign_id=snapshot.campaign_id if snapshot else None,
            mode="link",
            status="pending_candidate",
            referred_at=referred_at,
            status_changed_at=referred_at,
            flags=[],
            share_channel=(data.channel or None),
        )
        session.add(referral)
        await session.flush()
        await finalize(
            session,
            platform,
            referral,
            job=job,
            program=program,
            member=member,
            candidate_user_id=candidate_user_id,
            name=name,
            mobile=mobile,
            email=email,
            resume_file_id=data.resume_file_id,
            referrer_can_see_status=data.referrer_can_see_status,
        )
        await track(session, link.id, "confirm")
        return ApplyOut(
            referral_id=referral.id, status=referral.status, job=JobRef(id=job.id, title=job.title)
        )


async def finalize(
    session: AsyncSession,
    platform: Platform,
    referral: Referral,
    *,
    job: ReferableJob,
    program: Program,
    member: Member,
    candidate_user_id: str,
    name: str,
    mobile: str,
    email: str | None,
    resume_file_id: str | None,
    referrer_can_see_status: bool,
    relationship_incorrect: bool = False,
) -> None:
    """Candidate confirmed: grant, first-referrer rule, flags, delivery, events, notifications."""
    tenant_id = referral.tenant_id
    keys = contacts.contact_keys(secret(), tenant_id, mobile, email)
    await _lock_contacts(session, tenant_id, keys.values())
    grant_id = await platform.create_grant(
        subject=f"user:{candidate_user_id}",
        audience=f"org:{tenant_id}",
        purpose="referral",
        data=["name", "mobile", "email", "resume"]
        if resume_file_id
        else ["name", "mobile", "email"],
        key=f"referral:{referral.id}",  # one grant per confirmed referral, retries included
    )
    referral.candidate_enc = seal(tenant_id, {"name": name, "mobile": mobile, "email": email})
    referral.candidate_display = contacts.display_name(name)
    referral.name_index = contacts.name_index(secret(), tenant_id, name)
    referral.mobile_key, referral.email_key = keys.mobile, keys.email
    referral.candidate_resana_user_id = candidate_user_id
    referral.consent = {
        "grant_id": grant_id,
        "confirmed_at": now().isoformat(),
        "pool_opt_in": False,
    }
    referral.referrer_can_see_status = referrer_can_see_status
    referral.confirmed_at = now()
    referral.status_token_hash = token_hash(tokens.candidate_status(referral))
    if resume_file_id:
        # only a résumé uploaded through this organisation's form can be attached
        pending = await session.get(PendingUpload, resume_file_id)
        if pending is None:
            raise Problem(422, "invalid-file", "This file can't be used", field="resume_file_id")
        await session.delete(pending)
        referral.resume_file_id = resume_file_id
        referral.extraction = await prefill(platform, resume_file_id)
    if relationship_incorrect and referral.relationship:
        referral.relationship = {**referral.relationship, "candidate_flagged": True}
    invite = await session.get(CandidateInvite, referral.id)
    if invite is not None:
        await session.delete(invite)

    others = await _same_person(session, referral)
    record_status(session, referral, "submitted", source="candidate", actor=candidate_user_id)
    candidates = [_candidate(r) for r in others] + [_candidate(referral)]
    primary = rules.primary_referral(candidates, now=now(), ownership_days=program.ownership_days)
    if primary == referral.id:
        referral.credit = rules.Credit.PRIMARY.value
        for other in others:
            if other.credit == rules.Credit.PRIMARY.value:
                await _demote(session, other, referral)
    else:
        referral.credit = rules.Credit.SECONDARY.value
        record_status(
            session,
            referral,
            "duplicate",
            source="system",
            actor="system",
            reason="first_referrer_rule",
        )
        referral.duplicate_state = "decided"
        session.add(
            DuplicateDecision(
                id=new_id("dup"),
                tenant_id=tenant_id,
                referral_id=referral.id,
                matched_referral_id=primary,
                signals=_signals(referral, others),
                outcome="duplicate",
                decided_by="system",
                reason="first_referrer_rule",
            )
        )
        queue(
            session,
            tenant_id=tenant_id,
            template="moaref.already_referred",
            recipient="member",
            ref=member.id,
            channels=member_channels(member.channel_links),
            data={"referral_id": referral.id},
            key=f"dup:{referral.id}",
        )
    if not await _suggest_same_email(session, referral):
        await _suggest_similar(session, referral, name)
    await refresh_conflict(session, referral, job, member, program)
    emit(
        session,
        type="moaref.referral.submitted",
        subject=referral.id,
        data={
            "referral_id": referral.id,
            "tenant_id": tenant_id,
            "program_id": program.id,
            "job_ref": {"source": job.source, "id": job.external_ref or job.id},
            "campaign_id": referral.campaign_id,
            "referrer_user_id": member.resana_user_id,
            "mode": referral.mode,
            "relationship_kind": (referral.relationship or {}).get("kind"),
            "candidate_resana_user_id": candidate_user_id,
            "consent_grant_id": grant_id,
            "credit": referral.credit,
            "submitted_at": now().isoformat(),
        },
        tenant_id=tenant_id,
    )
    if referral.credit == rules.Credit.PRIMARY.value:
        from moaref_api.services import rewards as reward_service
        from moaref_api.services import sync as sync_service

        await sync_service.enqueue(session, referral, job, kind="create")
        await reward_service.award_points(session, referral, member, "confirmed")
        queue(
            session,
            tenant_id=tenant_id,
            template="moaref.referral_confirmed_referrer",
            recipient="member",
            ref=member.id,
            channels=member_channels(member.channel_links),
            data={"referral_id": referral.id, "needs_relationship": referral.relationship is None},
            key=f"confirmed_ref:{referral.id}",
        )
        settings = await org_settings(session, tenant_id)
        if settings.hr_digest == "instant":
            queue(
                session,
                tenant_id=tenant_id,
                template="moaref.new_referral",
                recipient="role",
                ref="org:hr",
                channels=["in_app", "email"],
                data={"referral_id": referral.id},
                key=f"new_ref:{referral.id}",
            )
    queue(
        session,
        tenant_id=tenant_id,
        template="moaref.candidate_confirmed",
        recipient="candidate",
        ref=referral.id,
        channels=["sms", "email"] if email else ["sms"],
        data={"referral_id": referral.id},
        key=f"cand_confirmed:{referral.id}",
        quiet_hours=False,
    )
    audit(
        session,
        tenant_id=tenant_id,
        actor=candidate_user_id,
        action="referral.confirm",
        target=referral.id,
        details={"credit": referral.credit},
    )


def _signals(referral: Referral, others: list[Referral]) -> list[str]:
    signals = []
    if referral.mobile_key and any(o.mobile_key == referral.mobile_key for o in others):
        signals.append("mobile")
    if referral.email_key and any(o.email_key == referral.email_key for o in others):
        signals.append("email")
    return signals


async def _demote(session: AsyncSession, current: Referral, winner: Referral) -> None:
    """An earlier-registered referral was confirmed later: it takes the credit. A referral still
    early in review steps aside; one further along goes to HR as a suggested duplicate instead."""
    if current.status in {"submitted", "in_review"}:
        current.credit = rules.Credit.SECONDARY.value
        current.duplicate_state = "decided"
        record_status(
            session,
            current,
            "duplicate",
            source="system",
            actor="system",
            reason="first_referrer_rule",
        )
        session.add(
            DuplicateDecision(
                id=new_id("dup"),
                tenant_id=current.tenant_id,
                referral_id=current.id,
                matched_referral_id=winner.id,
                signals=["mobile"],
                outcome="duplicate",
                decided_by="system",
                reason="earlier_referral_confirmed",
            )
        )
        member = await session.get(Member, current.referrer_member_id)
        if member is not None:
            queue(
                session,
                tenant_id=current.tenant_id,
                template="moaref.already_referred",
                recipient="member",
                ref=member.id,
                channels=member_channels(member.channel_links),
                data={"referral_id": current.id},
                key=f"dup:{current.id}",
            )
    else:
        winner.duplicate_state = "suggested"
        session.add(
            DuplicateDecision(
                id=new_id("dup"),
                tenant_id=current.tenant_id,
                referral_id=winner.id,
                matched_referral_id=current.id,
                signals=["mobile"],
                outcome="suggested",
                decided_by="system",
                reason="credit_conflict_needs_hr",
            )
        )


async def _suggest_same_email(session: AsyncSession, referral: Referral) -> bool:
    """Same e-mail, another mobile → HR looks; no status, credit or answer changes."""
    if not referral.email_key or referral.duplicate_state == "decided":
        return False
    other = await session.scalar(
        select(Referral)
        .where(
            Referral.email_key == referral.email_key,
            Referral.mobile_key != referral.mobile_key,
            Referral.id != referral.id,
            Referral.confirmed_at.is_not(None),
            Referral.status.notin_(("duplicate", "withdrawn")),
            Referral.anonymized.is_(False),
        )
        .order_by(Referral.referred_at)
        .limit(1)
    )
    if other is None:
        return False
    referral.duplicate_state = "suggested"
    session.add(
        DuplicateDecision(
            id=new_id("dup"),
            tenant_id=referral.tenant_id,
            referral_id=referral.id,
            matched_referral_id=other.id,
            signals=["email"],
            outcome="suggested",
            decided_by="system",
            reason=None,
        )
    )
    return True


async def _suggest_similar(session: AsyncSession, referral: Referral, name: str) -> None:
    """Same job, different contact, similar name → «تکراری احتمالی» for HR; never merged
    automatically."""
    others = (
        await session.scalars(
            select(Referral).where(
                Referral.job_id == referral.job_id,
                Referral.id != referral.id,
                Referral.confirmed_at.is_not(None),
                Referral.status.notin_(("duplicate", "withdrawn")),
                Referral.anonymized.is_(False),
            )
        )
    ).all()
    for other in others:
        if other.mobile_key == referral.mobile_key:
            continue
        data = unseal(other.tenant_id, other.candidate_enc) or {}
        if contacts.similar_names(name, str(data.get("name", ""))):
            referral.duplicate_state = "suggested"
            session.add(
                DuplicateDecision(
                    id=new_id("dup"),
                    tenant_id=referral.tenant_id,
                    referral_id=referral.id,
                    matched_referral_id=other.id,
                    signals=["name_similarity"],
                    outcome="suggested",
                    decided_by="system",
                    reason=None,
                )
            )
            return


# --- public: candidate invitations (direct referrals) ------------------------------------------


async def _invite_context(sessionmaker: SessionMaker, token: str) -> tuple[str, str]:
    async with system_session(sessionmaker) as session:
        row = (
            await session.execute(
                select(CandidateInvite.tenant_id, CandidateInvite.referral_id).where(
                    CandidateInvite.token_hash == token_hash(token),
                    open_tenant(CandidateInvite.tenant_id),
                )
            )
        ).first()
    if row is None:
        raise Problem(410, "link-expired", "This link is no longer active")
    return row[0], row[1]


async def invitation(sessionmaker: SessionMaker, platform: Platform, token: str) -> InvitationOut:
    tenant_id, referral_id = await _invite_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id)
        invite = await get_or_404(session, CandidateInvite, referral_id)
        job = await get_or_404(session, ReferableJob, referral.job_id)
        member = await get_or_404(session, Member, referral.referrer_member_id)
        info = await company(platform, await session.get(OrgSettings, tenant_id), tenant_id)
        state = (
            "pending"
            if referral.status == "pending_candidate" and invite.expires_at > now()
            else "expired"
        )
        data = unseal(tenant_id, referral.candidate_enc) or {}
        return InvitationOut(
            state=state,
            company=info,
            job=job_public(job),
            referrer_name=member.name,
            relationship=(referral.relationship or {}).get("kind"),
            candidate_name=data.get("name"),
            expires_at=invite.expires_at,
            resume_required=job.resume_required,
            consent=consent_text(str(info["name"]), job.title, member.name),
        )


async def confirm_invitation(
    sessionmaker: SessionMaker,
    platform: Platform,
    candidate_user_id: str,
    token: str,
    data: InvitationConfirmIn,
) -> ApplyOut:
    tenant_id, referral_id = await _invite_context(sessionmaker, token)
    user = await platform.get_user(candidate_user_id)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        invite = await get_or_404(session, CandidateInvite, referral_id)
        if referral.status != "pending_candidate" or invite.expires_at <= now():
            raise Problem(410, "link-expired", "This link is no longer active")
        stored = unseal(tenant_id, referral.candidate_enc) or {}
        if contacts.normalize_mobile(user.phone or "") != stored.get("mobile"):
            raise Problem(
                403, "forbidden", "Not allowed", detail="sign in with the invited mobile number"
            )
        job = await get_or_404(session, ReferableJob, referral.job_id)
        program = await get_or_404(session, Program, referral.program_id)
        member = await get_or_404(session, Member, referral.referrer_member_id)
        if job.resume_required and not data.resume_file_id:
            raise Problem(422, "file-required", "Upload the file first", field="resume_file_id")
        email = contacts.normalize_email(data.email)
        name = contacts.normalize_name(data.name)
        await finalize(
            session,
            platform,
            referral,
            job=job,
            program=program,
            member=member,
            candidate_user_id=candidate_user_id,
            name=name,
            mobile=str(stored["mobile"]),
            email=email,
            resume_file_id=data.resume_file_id,
            referrer_can_see_status=data.referrer_can_see_status,
            relationship_incorrect=data.relationship_incorrect,
        )
        return ApplyOut(
            referral_id=referral.id, status=referral.status, job=JobRef(id=job.id, title=job.title)
        )


async def decline_invitation(
    sessionmaker: SessionMaker, token: str, *, unwanted: bool = False
) -> None:
    """«نه، ممنون»: erase now, suppress messages from this organisation for 12 months."""
    tenant_id, referral_id = await _invite_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        invite = await get_or_404(session, CandidateInvite, referral_id)
        if referral.status != "pending_candidate":
            raise Problem(410, "link-expired", "This link is no longer active")
        if referral.mobile_key:
            existing = await session.get(
                Suppression, {"contact_key": referral.mobile_key, "tenant_id": tenant_id}
            )
            until = now() + timedelta(days=SUPPRESSION_DAYS)
            if existing is None:
                session.add(
                    Suppression(
                        contact_key=referral.mobile_key,
                        tenant_id=tenant_id,
                        until=until,
                        reason="unwanted" if unwanted else "declined",
                    )
                )
            else:
                existing.until = until
        purge_candidate(referral)
        record_status(session, referral, "declined", source="candidate", actor="candidate")
        invite.reported_unwanted = unwanted
        invite.token_hash = unusable_hash()
        member = await session.get(Member, referral.referrer_member_id)
        if member is not None:
            queue(
                session,
                tenant_id=tenant_id,
                template="moaref.referral_not_done",
                recipient="member",
                ref=member.id,
                channels=member_channels(member.channel_links),
                data={"referral_id": referral.id},
                key=f"not_done:{referral.id}",
            )
        audit(
            session,
            tenant_id=tenant_id,
            actor="candidate",
            action="referral.decline",
            target=referral.id,
            details={"unwanted": unwanted},
        )


# --- public: candidate status page ----------------------------------------------------------


async def status_context(sessionmaker: SessionMaker, token: str) -> tuple[str, str]:
    async with system_session(sessionmaker) as session:
        row = (
            await session.execute(
                select(Referral.tenant_id, Referral.id).where(
                    Referral.status_token_hash == token_hash(token),
                    open_tenant(Referral.tenant_id),
                )
            )
        ).first()
    if row is None:
        raise Problem(410, "link-expired", "This link is no longer active")
    return row[0], row[1]


async def candidate_status(
    sessionmaker: SessionMaker, platform: Platform, token: str
) -> CandidateStatusOut:
    tenant_id, referral_id = await status_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id)
        job = await get_or_404(session, ReferableJob, referral.job_id)
        info = await company(platform, await session.get(OrgSettings, tenant_id), tenant_id)
        data = unseal(tenant_id, referral.candidate_enc) or {}
        ats = referral.ats or {}
        return CandidateStatusOut(
            referral_id=referral.id,
            company=info,
            job=JobRef(id=job.id, title=job.title),
            status=referral.status,
            shared={
                "name": data.get("name"),
                "mobile": contacts.mask_mobile(data["mobile"]) if data.get("mobile") else None,
                "email": data.get("email"),
                "resume": bool(referral.resume_file_id),
            },
            destination=ats.get("kind", "board"),
            delivered=ats.get("state") == "delivered",
            referrer_can_see_status=referral.referrer_can_see_status,
            referred_at=referral.referred_at,
        )


async def status_otp(sessionmaker: SessionMaker, platform: Platform, token: str) -> Any:
    tenant_id, referral_id = await status_context(sessionmaker, token)
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id)
        data = unseal(tenant_id, referral.candidate_enc) or {}
    if not data.get("mobile"):
        raise Problem(410, "link-expired", "This link is no longer active")
    return await platform.send_otp(
        destination=str(data["mobile"]),
        purpose="moaref_candidate_action",
        binding=token_hash(token),
    )


async def verify_action(platform: Platform, otp_id: str, code: str) -> None:
    if await platform.verify_otp(otp_id=otp_id, code=code) is None:
        raise Problem(403, "otp-invalid", "Invalid verification code")


async def withdraw(
    session: AsyncSession, platform: Platform, referral: Referral, *, actor: str, reason: str
) -> None:
    """Candidate withdraws (or revokes consent): stop deliveries, tell the destination, close."""
    if referral.status in rules.CLOSED and referral.status != "duplicate":
        return
    grant = (referral.consent or {}).get("grant_id")
    if grant:
        await platform.revoke_grant(str(grant))
    from moaref_api.services import sync as sync_service

    await sync_service.withdraw(session, referral)
    if referral.status not in rules.CLOSED:
        record_status(
            session, referral, "withdrawn", source="candidate", actor=actor, reason=reason
        )
        settings = await org_settings(session, referral.tenant_id)
        referral.retention_until = now() + timedelta(days=30 * settings.retention_months)
    from moaref_api.services import rewards as reward_service

    await reward_service.on_withdrawn(session, referral)
