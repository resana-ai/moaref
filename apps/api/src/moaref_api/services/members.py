"""Members and invitations (product doc §3 "members and invitations").

A member is an employee who can refer people. HR invites by SMS or email (or a link limited to the
company's email domains); the employee joins with Sign in with Resana, which adds them to the
organisation with the light ``member`` role plus the ``moaref_referrer`` relation.
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.db import SessionMaker, system_session, tenant_session
from moaref_api.domain.contacts import (
    normalize_email,
    normalize_mobile,
    normalize_name,
    sms_reachable,
)
from moaref_api.domain.csv_import import error_file, parse_members
from moaref_api.domain.links import new_token
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import InviteLink, Member, MemberInvitation, ShareLink
from moaref_api.models.ops import ImportJob
from moaref_api.models.program import Program
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.schemas.members import InviteLinkIn, JoinOut, MemberIn
from moaref_api.services import tokens
from moaref_api.services.common import count_of, enforce_limit, now, seal, secret, unseal
from moaref_api.services.notify import queue
from moaref_common.crypto import contact_key, token_hash
from moaref_common.persian import normalize_text, to_latin_digits

INVITE_DAYS = 30
MAX_SENDS = 3


def search_key(name: str, code: str | None) -> str:
    return " ".join(filter(None, [normalize_name(name).casefold(), code or ""]))


def unusable_hash() -> str:
    """A hash no token matches: retires a link (declined invitation, erased referral)."""
    return token_hash(new_token())


async def invite(
    session: AsyncSession,
    platform: Platform,
    actor: Actor,
    data: MemberIn,
    *,
    import_job_id: str | None = None,
) -> Member:
    """Create (or reuse) an ``invited`` member and queue one invitation."""
    mobile = normalize_mobile(data.mobile) if data.mobile else None
    email = normalize_email(data.email)
    if data.mobile and mobile is None:
        raise Problem(422, "validation-error", "Invalid input", detail="invalid mobile")
    if mobile is None and email is None:
        raise Problem(422, "validation-error", "Invalid input", detail="mobile or email required")
    code = to_latin_digits(data.employee_code).strip() if data.employee_code else None
    member = (
        await session.scalar(select(Member).where(Member.employee_code == code)) if code else None
    )
    if member is None:
        await enforce_limit(
            session,
            platform,
            actor.org_id,
            limit_key="members",
            count_stmt=count_of(Member, Member.status.in_(("active", "invited"))),
        )
        name = normalize_name(data.name)
        member = Member(
            id=new_id("mem"),
            tenant_id=actor.org_id,
            name=name,
            employee_code=code,
            department=normalize_text(data.department) if data.department else None,
            status="invited",
            channel_links={},
            channels=[],
            name_search=search_key(name, code),
        )
        session.add(member)
    elif member.status == "active":
        return member
    if not data.send_invite:
        await session.flush()
        return member
    channel = "sms" if mobile and sms_reachable(mobile) else "email"
    target = mobile if channel == "sms" else email
    if target is None:
        raise Problem(422, "validation-error", "Invalid input", detail="no reachable contact")
    invitation = MemberInvitation(
        id=new_id("inv"),
        tenant_id=actor.org_id,
        member_id=member.id,
        channel=channel,
        target_hmac=contact_key(secret(), actor.org_id, target),
        target_enc=seal(actor.org_id, target),
        token_hash=unusable_hash(),
        expires_at=now() + timedelta(days=INVITE_DAYS),
        import_job_id=import_job_id,
        sent_count=1,
    )
    invitation.token_hash = token_hash(tokens.member_invite(invitation))
    session.add(invitation)
    queue(
        session,
        tenant_id=actor.org_id,
        template="moaref.member_invite",
        recipient="invitation",
        ref=invitation.id,
        channels=[channel],
        data={"member_id": member.id},
        key=f"invite:{invitation.id}:1",
        quiet_hours=True,
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="member.invite",
        target=member.id,
        details={"channel": channel},
    )
    await session.flush()
    return member


async def resend(session: AsyncSession, actor: Actor, member: Member) -> None:
    if member.status != "invited":
        raise Problem(409, "invalid-transition", "The member has already joined")
    invitation = await session.scalar(
        select(MemberInvitation)
        .where(
            MemberInvitation.member_id == member.id,
            MemberInvitation.status.in_(("pending", "expired")),
        )
        .order_by(MemberInvitation.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if invitation is None:
        raise Problem(409, "conflict", "No invitation to resend")
    if invitation.sent_count >= MAX_SENDS:
        raise Problem(409, "conflict", "Invitation already sent three times", max_sends=MAX_SENDS)
    invitation.sent_count += 1
    invitation.token_hash = token_hash(tokens.member_invite(invitation))
    invitation.status = "pending"
    invitation.expires_at = now() + timedelta(days=INVITE_DAYS)
    queue(
        session,
        tenant_id=actor.org_id,
        template="moaref.member_invite",
        recipient="invitation",
        ref=invitation.id,
        channels=[invitation.channel],
        data={"member_id": member.id},
        key=f"invite:{invitation.id}:{invitation.sent_count}",
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="member.resend_invite",
        target=member.id,
    )


async def _program_ids_to_accept(session: AsyncSession, member: Member) -> list[str]:
    from moaref_api.services.programs import accepted_current

    programs = (await session.scalars(select(Program).where(Program.status == "active"))).all()
    return [
        p.id
        for p in programs
        if in_scope(p, member) and not await accepted_current(session, member.id, p)
    ]


def in_scope(program: Program, member: Member) -> bool:
    scope = program.eligible_scope or {"all": True}
    if scope.get("all", True):
        return True
    return normalize_text(member.department or "").casefold() in {
        normalize_text(d).casefold() for d in scope.get("departments", [])
    }


async def join(sessionmaker: SessionMaker, platform: Platform, user_id: str, token: str) -> JoinOut:
    """Redeem an invitation token or a domain-limited invite link after Sign in with Resana."""
    digest = token_hash(token)
    async with system_session(sessionmaker) as lookup:
        invitation = await lookup.scalar(
            select(MemberInvitation).where(MemberInvitation.token_hash == digest)
        )
        link = (
            None
            if invitation
            else await lookup.scalar(select(InviteLink).where(InviteLink.token_hash == digest))
        )
        tenant_id = invitation.tenant_id if invitation else link.tenant_id if link else None
    if tenant_id is None:
        raise Problem(410, "link-expired", "This link is no longer active")
    user = await platform.get_user(user_id)
    async with tenant_session(sessionmaker, tenant_id) as session:
        existing = await session.scalar(select(Member).where(Member.resana_user_id == user_id))
        if invitation is not None:
            invitation = await session.get(MemberInvitation, invitation.id, with_for_update=True)
            if (
                invitation is None
                or invitation.status != "pending"
                or invitation.expires_at < now()
            ):
                raise Problem(410, "link-expired", "This link is no longer active")
            member = await session.get(Member, invitation.member_id, with_for_update=True)
            if member is None:
                raise Problem(410, "link-expired", "This link is no longer active")
            if existing is not None and existing.id != member.id:
                raise Problem(409, "conflict", "This account is already a member")
            invitation.status = "accepted"
            invitation.target_enc = ""
        else:
            link = await session.get(InviteLink, link.id, with_for_update=True) if link else None
            if link is None:
                raise Problem(410, "link-expired", "This link is no longer active")
            if (
                link.revoked_at
                or link.expires_at < now()
                or (link.max_uses and link.uses >= link.max_uses)
            ):
                raise Problem(410, "link-expired", "This link is no longer active")
            domain = (user.email or "").rsplit("@", 1)[-1].lower()
            if not user.email or domain not in {
                d.lower().lstrip("@") for d in link.allowed_domains
            }:
                raise Problem(403, "forbidden", "Not allowed", detail="email domain not allowed")
            link.uses += 1
            member = existing or Member(
                id=new_id("mem"),
                tenant_id=tenant_id,
                name=normalize_name(user.name),
                status="invited",
                channel_links={},
                channels=[],
                name_search=search_key(user.name, None),
            )
            if existing is None:
                session.add(member)
        if member.status in {"left", "suspended"}:
            raise Problem(403, "member-inactive", "Your membership is not active")
        member.resana_user_id = user_id
        member.status = "active"
        member.joined_at = member.joined_at or now()
        member.version += 1
        await session.flush()
        for relation in ("member", "moaref_referrer"):
            await platform.authz_write(
                subject=f"user:{user_id}", relation=relation, object=f"org:{tenant_id}"
            )
        audit(session, tenant_id=tenant_id, actor=user_id, action="member.join", target=member.id)
        to_accept = await _program_ids_to_accept(session, member)
        return JoinOut(
            org_id=tenant_id,
            member_id=member.id,
            status=member.status,
            programs_to_accept=to_accept,
        )


async def suspend(session: AsyncSession, actor: Actor, member: Member, reason: str) -> Member:
    if member.status != "active":
        raise Problem(409, "invalid-transition", "Only active members can be suspended")
    member.status = "suspended"
    member.suspension = {"reason": reason, "by": actor.user_id, "at": now().isoformat()}
    member.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="member.suspend",
        target=member.id,
    )
    return member


async def reinstate(session: AsyncSession, actor: Actor, member: Member) -> Member:
    if member.status != "suspended":
        raise Problem(409, "invalid-transition", "The member is not suspended")
    member.status = "active"
    member.suspension = None
    member.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="member.reinstate",
        target=member.id,
    )
    return member


async def mark_left(session: AsyncSession, member: Member, *, actor_id: str) -> None:
    """Revoke links and apply the program's ``left_referrer_policy`` to open rewards."""
    if member.status == "left":
        return
    member.status, member.left_at = "left", now()
    member.version += 1
    for link in (
        await session.scalars(
            select(ShareLink).where(
                ShareLink.member_id == member.id, ShareLink.revoked_at.is_(None)
            )
        )
    ).all():
        link.revoked_at, link.revoked_by = now(), "system"
    rewards = (
        await session.scalars(
            select(Reward).where(
                Reward.member_id == member.id,
                Reward.status.in_(("pending_probation", "eligible", "approved")),
            )
        )
    ).all()
    from moaref_api.services import rewards as reward_service

    for reward in rewards:
        program = await session.get(Program, reward.program_id)
        policy = program.left_referrer_policy if program else "hr_decides"
        if policy == "void":
            await reward_service.transition(
                session,
                reward,
                "void",
                actor_type="system",
                actor_id=actor_id,
                reason="referrer_left",
            )
        elif policy == "hr_decides":
            reward_service.set_hold(reward, "referrer_left", actor_id)
            reward.attention = "referrer_left"
            queue(
                session,
                tenant_id=member.tenant_id,
                template="moaref.member_left_with_reward",
                recipient="role",
                ref="org:hr",
                channels=["in_app"],
                data={"reward_id": reward.id},
                key=f"left:{reward.id}",
            )
    audit(
        session, tenant_id=member.tenant_id, actor=actor_id, action="member.left", target=member.id
    )


async def create_invite_link(
    session: AsyncSession, actor: Actor, data: InviteLinkIn
) -> tuple[InviteLink, str]:
    token = new_token()
    link = InviteLink(
        id=new_id("ivl"),
        tenant_id=actor.org_id,
        token_hash=token_hash(token),
        allowed_domains=[d.lower().lstrip("@").strip() for d in data.allowed_domains],
        expires_at=now() + timedelta(days=data.expires_in_days),
        max_uses=data.max_uses,
        created_by=actor.user_id,
    )
    session.add(link)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="invite_link.create",
        target=link.id,
    )
    await session.flush()
    return link, token


async def run_member_import(session: AsyncSession, platform: Platform, job: ImportJob) -> ImportJob:
    """Dry run validates only; a real run invites every valid row (merging duplicates)."""
    try:
        parsed = parse_members(await platform.file_text(job.file_id) if job.file_id else "")
    except ValueError as exc:  # not text, too many rows, malformed
        job.status, job.errors, job.finished_at = (
            "failed",
            [{"row": 0, "field": "file", "message": str(exc)[:200]}],
            now(),
        )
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
            content=error_file(parsed, ["name", "mobile", "email", "employee_code", "department"]),
            filename=f"{job.id}-errors.csv",
            content_type="text/csv",
            purpose="import_errors",
            org_id=job.tenant_id,
        )
    if not job.dry_run:
        from moaref_api.access import Actor
        from moaref_api.security import Principal

        actor = Actor(
            principal=Principal(sub=job.created_by, scopes=frozenset(), org_id=job.tenant_id),
            roles=frozenset({"admin"}),
        )
        for row in parsed.rows:
            data = MemberIn(
                name=row["name"],
                mobile=row["mobile"],
                email=row["email"],
                employee_code=row["employee_code"],
                department=row["department"],
                send_invite=job.send_invites,
            )
            try:
                async with session.begin_nested():
                    await invite(session, platform, actor, data, import_job_id=job.id)
            except Problem as exc:
                job.rows_ok -= 1
                job.rows_failed += 1
                job.errors = [*job.errors, {"row": 0, "field": "row", "message": exc.slug}]
    job.status, job.finished_at = "completed", now()
    return job


def invitation_target(invitation: MemberInvitation) -> str | None:
    value = unseal(invitation.tenant_id, invitation.target_enc) if invitation.target_enc else None
    return str(value) if value else None
