"""Sends queued notifications through Core ``comms`` (worker side of :mod:`.notify`).

Recipients are resolved at send time: a member's Resana account, everyone
holding a role, or — for candidates and invitations — the contact decrypted from the row at this
moment. Link tokens are re-derived here (:mod:`.tokens`), so no token or contact ever travelled
through the outbox. Suppressed contacts and members who left are skipped.
"""

import hashlib
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import LEVELS
from moaref_api.domain import contacts
from moaref_api.errors import Problem
from moaref_api.models.member import BotConnection, Member, MemberInvitation
from moaref_api.models.program import OrgSettings, ReferableJob
from moaref_api.models.referral import CandidateInvite, Referral
from moaref_api.platform import Platform
from moaref_api.platform.models import Channel, Notification, Recipient
from moaref_api.services import intake, tokens
from moaref_api.services.common import now, unseal
from moaref_api.services.members import invitation_target
from moaref_api.settings import get_settings

log = structlog.get_logger()


def web(path: str) -> str:
    return f"{get_settings().web_origin}{path}"


async def _company(session: AsyncSession, platform: Platform, tenant_id: str) -> str:
    settings = await session.get(OrgSettings, tenant_id)
    return str((await intake.company(platform, settings, tenant_id))["name"])


async def _member_notifications(
    session: AsyncSession,
    member: Member,
    template: str,
    channels: list[str],
    payload: dict[str, Any],
    base: dict[str, Any],
) -> list[Notification]:
    """A member hears from the organisation's bot in the chat they linked (the first messenger the
    notice names), through that connection; when the bot cannot reach them Core falls over to
    their e-mail. In-app, push and e-mail as asked go alongside."""
    if member.status == "left" or not member.resana_user_id:
        return []
    asked: list[Channel] = [c for c in channels if c in {"in_app", "email", "push"}]  # type: ignore[misc]
    out: list[Notification] = []
    for messenger in (c for c in channels if c in ("bale", "telegram")):
        link = member.channel_links.get(messenger) or {}
        connection = await session.get(BotConnection, str(link.get("connection_id") or ""))
        if not link.get("chat_id") or connection is None or connection.revoked_at is not None:
            continue
        bot: Channel = "bale" if messenger == "bale" else "telegram"
        fallback: list[Channel] = [] if "email" in asked else ["email"]
        alongside: list[Channel] = ["in_app"] if "in_app" in asked else []
        out.append(
            Notification(
                recipient=Recipient(
                    user_id=member.resana_user_id,
                    chat_id=str(link["chat_id"]),
                    locale=member.language,
                ),
                template=template,
                data=payload,
                channels=[bot, *fallback, *alongside],
                connection_id=connection.id,
                failover=True,
                **base,
            )
        )
        asked = [c for c in asked if c != "in_app"]  # it went with the bot's
        break
    if asked:
        out.append(
            Notification(
                recipient=Recipient(user_id=member.resana_user_id, locale=member.language),
                template=template,
                data=payload,
                channels=asked,
                **base,
            )
        )
    return out


async def _role_recipients(platform: Platform, org_id: str, ref: str) -> list[str]:
    """Everyone holding ``ref``: an access level (``org:hr`` is owners, admins and programme
    admins) or one role. Organisation roles come with the member list; Moaref's own roles are
    relations in Core's authorisation, asked only for members the list does not settle."""
    wanted = LEVELS.get(ref, frozenset({ref}))
    out = []
    for person in await platform.org_members(org_id):
        if person.role in wanted:
            out.append(person.user_id)
            continue
        for role in sorted(r for r in wanted if r.startswith("moaref_")):
            if await platform.authz_check(
                subject=f"user:{person.user_id}", relation=role, object=f"org:{org_id}"
            ):
                out.append(person.user_id)
                break
    return out


async def build(
    session: AsyncSession, platform: Platform, tenant_id: str, request: dict[str, Any]
) -> list[Notification]:
    template: str = request["template"]
    kind, ref = request["recipient"]["kind"], request["recipient"]["ref"]
    channels: list[str] = list(request.get("channels") or ["in_app"])
    payload: dict[str, Any] = dict(request.get("data") or {})
    base = {
        "org_id": tenant_id,
        "respect_quiet_hours": bool(request.get("quiet_hours", True)),
        "idempotency_key": request.get("idempotency_key"),
    }
    payload.setdefault("company", await _company(session, platform, tenant_id))
    match kind:
        case "member":
            member = await session.get(Member, ref)
            return (
                await _member_notifications(session, member, template, channels, payload, base)
                if member
                else []
            )
        case "user":
            return [
                Notification(
                    recipient=Recipient(user_id=ref),
                    template=template,
                    data=payload,
                    channels=[c for c in channels if c in {"in_app", "email", "push"}]
                    or ["in_app"],
                    **base,
                )
            ]
        case "role":
            return [
                Notification(
                    recipient=Recipient(user_id=user_id),
                    template=template,
                    data=payload,
                    channels=[c for c in channels if c in {"in_app", "email", "push"}]
                    or ["in_app"],
                    **base,
                )
                for user_id in await _role_recipients(platform, tenant_id, ref)
            ]
        case "candidate":
            return await _candidate(session, tenant_id, ref, template, channels, payload, base)
        case "invitation":
            invitation = await session.get(MemberInvitation, ref)
            if invitation is None or invitation.status != "pending":
                return []
            target = invitation_target(invitation)
            if not target:
                return []
            payload["link"] = web(f"/join/{tokens.member_invite(invitation)}")
            payload["expires_at"] = invitation.expires_at.isoformat()
            recipient = (
                Recipient(phone=target) if invitation.channel == "sms" else Recipient(email=target)
            )
            return [
                Notification(
                    recipient=recipient,
                    template=template,
                    data=payload,
                    channels=[invitation.channel],
                    **base,
                )
            ]
    log.warning("notify_unknown_recipient", kind=kind)
    return []


async def _candidate(
    session: AsyncSession,
    tenant_id: str,
    referral_id: str,
    template: str,
    channels: list[str],
    payload: dict[str, Any],
    base: dict[str, Any],
) -> list[Notification]:
    referral = await session.get(Referral, referral_id)
    if referral is None or referral.anonymized:
        return []
    data = unseal(tenant_id, referral.candidate_enc) or {}
    mobile, email = data.get("mobile"), data.get("email")
    if await intake.is_suppressed(session, tenant_id, referral.mobile_key):
        return []
    job = await session.get(ReferableJob, referral.job_id)
    member = await session.get(Member, referral.referrer_member_id)
    payload.update(
        job_title=job.title if job else None,
        referrer_name=member.name if member else None,
        candidate_name=data.get("name"),
    )
    if template in {"moaref.candidate_invite", "moaref.candidate_reminder"}:
        invite = await session.get(CandidateInvite, referral.id)
        if invite is None or referral.status != "pending_candidate":
            return []
        payload["link"] = web(f"/i/{tokens.candidate_invite(invite)}")
        payload["decline_link"] = payload["link"] + "?decline=1"
        payload["expires_at"] = invite.expires_at.isoformat()
    elif referral.confirmed_at is not None:
        payload["status_link"] = web(f"/s/{tokens.candidate_status(referral)}")
    wanted = []
    if "sms" in channels and mobile and contacts.sms_reachable(str(mobile)):
        wanted.append(("sms", Recipient(phone=str(mobile))))
    if ("email" in channels or not wanted) and email:
        wanted.append(("email", Recipient(email=str(email))))
    return [
        Notification(
            recipient=recipient, template=template, data=payload, channels=[channel], **base
        )
        for channel, recipient in wanted
    ]


def message_key(base: str, notification: Notification) -> str:
    """The ``Idempotency-Key`` of one message of a fan-out: ``{base}:{recipient}:{channels}``.

    Core answers a reused key with the first answer, whatever the body, so a key two people
    share reaches one of them, and a key numbered by position reaches whoever sorts there on a
    redelivery. The recipient is the Resana user, else a hash of the contact (no phone number,
    e-mail or chat id in a header); Core keeps keys up to 200 characters."""
    to = notification.recipient
    who = (
        to.user_id
        or "c"
        + hashlib.sha256(
            f"{to.phone or ''}|{to.email or ''}|{to.chat_id or ''}".encode()
        ).hexdigest()[:24]
    )
    key = f"{base}:{who}:{'+'.join(sorted(notification.channels))}"
    return key if len(key) <= 200 else "h:" + hashlib.sha256(key.encode()).hexdigest()


async def _notify(platform: Platform, notification: Notification, base_key: str | None) -> None:
    keyed = (
        notification.model_copy(update={"idempotency_key": message_key(base_key, notification)})
        if base_key
        else notification
    )
    try:
        await platform.notify(keyed)
    except Problem as exc:
        # Core refused the bot part (the connection is gone, or the chat never reached the bot):
        # the person still gets the rest
        refused = getattr(exc, "upstream_status", None) or exc.status
        if notification.connection_id is None or refused not in (403, 404, 422):
            raise
        log.warning("notify_bot_refused", status=refused, template=notification.template)
        rest = [c for c in notification.channels if c not in ("bale", "telegram")]
        if rest:
            await _notify(
                platform,
                notification.model_copy(
                    update={
                        "channels": rest,
                        "connection_id": None,
                        "failover": False,
                        "recipient": notification.recipient.model_copy(update={"chat_id": None}),
                    }
                ),
                base_key,
            )


async def send(session: AsyncSession, platform: Platform, event: dict[str, Any]) -> int:
    """Handle one ``moaref-int.notify.requested`` event (system session)."""
    tenant_id = event.get("tenantid")
    if not tenant_id:
        return 0
    notifications = await build(session, platform, str(tenant_id), event["data"])
    # one key per recipient and channels of this event: a redelivered event sends nothing twice
    base_key = event["data"].get("idempotency_key") or event.get("id")
    for notification in notifications:
        await _notify(platform, notification, str(base_key) if base_key else None)
    if event["data"]["template"] == "moaref.candidate_reminder":
        invite = await session.get(CandidateInvite, event["data"]["recipient"]["ref"])
        if invite is not None:
            invite.reminder_sent_at = invite.reminder_sent_at or now()
    return len(notifications)
