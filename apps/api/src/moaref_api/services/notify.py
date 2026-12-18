"""Notifications are queued in the outbox (``moaref-int.notify``) inside the business transaction
and sent by the worker through Core ``comms`` after commit — never for a rolled-back change.

Queued events carry ids and enums only. The worker resolves recipients when it sends: a member's
Resana user id, or — for candidates — the contact decrypted from the referral at that moment, so
no phone number or email ever travels through Kafka.
"""

from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.events.outbox import emit

INTERNAL_NOTIFY = "moaref-int.notify.requested"

RecipientKind = Literal["member", "user", "candidate", "role", "invitation"]


def queue(
    session: AsyncSession,
    *,
    tenant_id: str,
    template: str,
    recipient: RecipientKind,
    ref: str,
    channels: list[str],
    data: dict[str, Any] | None = None,
    key: str | None = None,
    quiet_hours: bool = True,
) -> None:
    """``ref`` is the member id, user id, referral id, role name or invitation id. Messages to
    one recipient share a partition (``ref``), so they leave in order; ``key`` de-duplicates."""
    emit(
        session,
        type=INTERNAL_NOTIFY,
        subject=ref[:80],
        data={
            "template": template,
            "recipient": {"kind": recipient, "ref": ref},
            "channels": channels,
            "data": data or {},
            "quiet_hours": quiet_hours,
            "idempotency_key": key,
        },
        tenant_id=tenant_id,
    )


def member_channels(channel_links: dict[str, Any], preferred: list[str] | None = None) -> list[str]:
    """A member hears from the bot they connected (Bale first), plus in-app."""
    linked = [c for c in ("bale", "telegram") if channel_links.get(c)]
    chosen = [c for c in (preferred or linked) if c in linked or c in {"in_app", "email", "push"}]
    return [*chosen, "in_app"] if "in_app" not in chosen else chosen
