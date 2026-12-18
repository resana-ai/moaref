"""The organisation's Bale or Telegram bot through Resana Core (ADR 0016).

HR connects the bot at Core as themselves (``POST /connections``, kind ``messenger_bot``): Core
checks the token with the messenger, keeps it, takes the bot's updates and delivers each one to
``POST /v1/hooks/messenger``, signed with a ``resana-hook+jwt`` for audience ``moaref``. Moaref:

- verifies the token against Core's keys (issuer, audience, type), the body's SHA-256 against the
  ``body_sha256`` claim, and what the body says against the other claims;
- handles each ``(connection_id, update_id)`` once (Core delivers at least once);
- answers a button press through ``/connectors/{id}/callback-answers`` and replies to the chat
  through ``/connectors/{id}/replies``, keyed by the update, so a redelivery never replies twice.

Moaref never holds a bot token and writes only to chats Core delivered to it.
"""

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import anyio
import jwt
import structlog
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.db import SessionMaker, tenant_session
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.models.member import BotConnection, BotUpdate, Member
from moaref_api.platform import Platform
from moaref_api.ratelimit import Counters, KeyValue
from moaref_api.security import is_hook_token, signing_key
from moaref_api.services import bot, me, tombstones
from moaref_api.services.common import now
from moaref_api.settings import get_settings

log = structlog.get_logger()

PROVIDERS = ("bale", "telegram")
CORE_SUBJECT = "resana-core"
PURPOSE = "messenger.update"
TOKEN_TYPE = "messenger_update"  # noqa: S105 - a claim value, not a secret
# Core keeps an update's delivery row 7 days, so a redelivery never comes later than that
KEEP_UPDATES = timedelta(days=8)
PING_WAIT_SECONDS = 15.0


def _refuse(reason: str) -> Problem:
    log.warning("messenger_hook_refused", reason=reason)
    return Problem(401, "invalid-token", "Invalid or expired token")


def check_delivery(header: dict[str, Any], claims: dict[str, Any], body: bytes) -> dict[str, Any]:
    """The delivery Core signed, once the claims and the body agree (else 401).

    ``header`` and ``claims`` are the verified token's; ``body`` the exact bytes received."""
    if not is_hook_token(header):
        raise _refuse("typ")
    if (claims.get("sub"), claims.get("token_type"), claims.get("purpose")) != (
        CORE_SUBJECT,
        TOKEN_TYPE,
        PURPOSE,
    ):
        raise _refuse("claims")
    digest = hashlib.sha256(body).hexdigest()
    if not hmac.compare_digest(str(claims.get("body_sha256", "")), digest):
        raise _refuse("body_sha256")
    try:
        delivery = json.loads(body)
    except ValueError:
        raise _refuse("json") from None
    if not isinstance(delivery, dict):
        raise _refuse("json")
    kind = str(delivery.get("type") or "")
    expected = {"org_id": claims.get("org_id"), "id": claims.get("delivery_id"), "type": kind}
    if kind == "update":
        expected |= {
            "connection_id": claims.get("connection_id"),
            "update_id": claims.get("update_id"),
        }
    if claims.get("type") != kind or any(
        delivery.get(field) != value or value is None for field, value in expected.items()
    ):
        raise _refuse("mismatch")
    return delivery


async def verify(authorization: str | None, body: bytes) -> dict[str, Any]:
    """Verify Core's ``Authorization: Bearer <resana-hook+jwt>`` for ``body``."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _refuse("missing")
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if not is_hook_token(header):
            raise _refuse("typ")
        claims: dict[str, Any] = jwt.decode(
            token,
            await signing_key(token),
            algorithms=["RS256", "ES256"],
            audience=settings.oidc_audience,
            issuer=str(settings.oidc_issuer).rstrip("/"),
            options={"require": ["exp", "iss", "aud", "jti", "body_sha256"]},
        )
    except (jwt.PyJWTError, jwt.PyJWKClientError) as exc:
        raise _refuse(type(exc).__name__) from exc
    return check_delivery(header, claims, body)


@dataclass(frozen=True, slots=True)
class Said:
    """What a person did in a private chat with the bot."""

    chat_id: str
    text: str = ""
    callback: str = ""
    callback_query_id: str | None = None
    contact: str | None = None  # the phone number of a contact card


def said(update: dict[str, Any]) -> Said | None:
    """A message (text or a contact card) or a button press in a private chat; anything else
    (groups, channels, edits, people joining) is not a conversation with the bot."""
    query = update.get("callback_query")
    if isinstance(query, dict):
        chat = (query.get("message") or {}).get("chat") or {}
        if chat.get("type") != "private" or chat.get("id") is None or not query.get("id"):
            return None
        return Said(
            chat_id=str(chat["id"]),
            callback=str(query.get("data") or ""),
            callback_query_id=str(query["id"]),
        )
    message = update.get("message")
    if not isinstance(message, dict):
        return None
    chat = message.get("chat") or {}
    if chat.get("type") != "private" or chat.get("id") is None:
        return None
    contact = message.get("contact") or {}
    return Said(
        chat_id=str(chat["id"]),
        text=str(message.get("text") or ""),
        contact=str(contact["phone_number"]) if contact.get("phone_number") else None,
    )


def core_buttons(buttons: list[list[dict[str, str]]]) -> list[list[dict[str, str]]]:
    """The conversation's ``{text, data}`` buttons as Core's inline keyboard."""
    return [[{"text": b["text"][:64], "callback_data": b["data"]} for b in row] for row in buttons]


async def take(
    session: AsyncSession, *, tenant_id: str, connection_id: str, update_id: int
) -> bool:
    """True the first time an update arrives, False for a redelivery."""
    taken = await session.scalar(
        insert(BotUpdate)
        .values(tenant_id=tenant_id, connection_id=connection_id, update_id=update_id)
        .on_conflict_do_nothing()
        .returning(BotUpdate.update_id)
    )
    return taken is not None


async def forget_updates(session: AsyncSession) -> int:
    """Daily (system session): updates older than any redelivery."""
    result = await session.execute(
        delete(BotUpdate).where(BotUpdate.received_at < now() - KEEP_UPDATES)
    )
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


async def receive(
    sessionmaker: SessionMaker,
    platform: Platform,
    kv: KeyValue,
    counters: Counters,
    delivery: dict[str, Any],
) -> dict[str, Any]:
    """Handle one verified ``update`` delivery once: answer a press, run the conversation, reply."""
    tenant_id, connection_id = str(delivery["org_id"]), str(delivery["connection_id"])
    update_id, provider = int(delivery["update_id"]), str(delivery.get("provider") or "")
    async with tenant_session(sessionmaker, tenant_id) as session:
        if await tombstones.is_closed(session, tenant_id):
            return {"ok": True, "ignored": True}
        if not await take(
            session, tenant_id=tenant_id, connection_id=connection_id, update_id=update_id
        ):
            return {"ok": True, "duplicate": True}
    message = said(delivery.get("update") or {})
    if message is None or provider not in PROVIDERS:
        return {"ok": True, "ignored": True}
    try:
        if message.callback_query_id:
            try:
                await platform.answer_callback(
                    org_id=tenant_id,
                    connection_id=connection_id,
                    callback_query_id=message.callback_query_id,
                )
            except Problem as exc:  # a late answer only leaves a spinner; the reply still goes
                log.warning("bot_callback_answer_failed", status=exc.status)
        out = await bot.handle(
            sessionmaker,
            platform,
            kv,
            counters,
            tenant_id=tenant_id,
            connection_id=connection_id,
            message={
                "channel": provider,
                "chat_id": message.chat_id,
                "text": message.text,
                "callback": message.callback,
                "contact": {"phone": message.contact} if message.contact else None,
            },
        )
        await platform.bot_reply(
            org_id=tenant_id,
            connection_id=connection_id,
            update_id=update_id,
            text=out["text"],
            buttons=core_buttons(out["buttons"]) or None,
            key=f"moaref-reply:{connection_id}:{update_id}",
        )
    except BaseException:
        # not handled: let Core's retry bring it again
        async with tenant_session(sessionmaker, tenant_id) as session:
            await session.execute(
                delete(BotUpdate).where(
                    BotUpdate.connection_id == connection_id, BotUpdate.update_id == update_id
                )
            )
        raise
    return {"ok": True}


# --- connecting the bot (HR settings) -----------------------------------------------------


async def live(session: AsyncSession) -> list[BotConnection]:
    return list(
        (
            await session.scalars(
                select(BotConnection)
                .where(BotConnection.revoked_at.is_(None))
                .order_by(BotConnection.provider)
            )
        ).all()
    )


async def connect(
    session: AsyncSession, platform: Platform, actor: Actor, *, provider: str, bot_token: str
) -> BotConnection:
    """Connect the organisation's bot at Core as the person; one bot per messenger."""
    if any(c.provider == provider for c in await live(session)):
        raise Problem(409, "conflict", "Disconnect the current bot of this messenger first")
    made = await platform.connect_bot(
        user_token=actor.principal.token,
        org_id=actor.org_id,
        provider=provider,
        bot_token=bot_token,
    )
    config = made.get("config") or {}
    row = BotConnection(
        id=str(made["id"]),
        tenant_id=actor.org_id,
        provider=provider,
        bot_username=str(config.get("bot_username") or ""),
        title=config.get("title"),
        connected_by=actor.user_id,
    )
    session.add(row)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="bot.connect",
        target=row.id,
        details={"provider": provider},
    )
    return row


async def disconnect(
    session: AsyncSession, platform: Platform, actor: Actor, connection_id: str
) -> None:
    """Disconnect at Core, and unlink the members' chats with that bot."""
    row = await session.get(BotConnection, connection_id, with_for_update=True)
    if row is None or row.revoked_at is not None:
        raise Problem(404, "not-found", "Not found")
    try:
        await platform.disconnect_bot(
            user_token=actor.principal.token, org_id=actor.org_id, connection_id=connection_id
        )
    except Problem as exc:
        if exc.status != 404:  # already gone at Core
            raise
    row.revoked_at = now()
    members = await session.scalars(
        select(Member).where(
            Member.channel_links[row.provider]["connection_id"].astext == connection_id
        )
    )
    for member in members:
        me.unlink_channel(member, row.provider)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="bot.disconnect",
        target=connection_id,
        details={"provider": row.provider},
    )


async def ping(platform: Platform, actor: Actor) -> dict[str, Any]:
    """Core's test delivery to Moaref's hook, and how it went (waits up to 15 seconds)."""
    started = await platform.ping_hook(user_token=actor.principal.token, org_id=actor.org_id)
    state = started
    with anyio.move_on_after(PING_WAIT_SECONDS):
        while state.get("status") == "pending":
            await anyio.sleep(0.5)
            state = await platform.hook_ping(
                user_token=actor.principal.token, org_id=actor.org_id, ping_id=str(started["id"])
            )
    return {
        "id": str(started["id"]),
        "status": str(state.get("status") or "pending"),
        "response_status": state.get("response_status"),
        "error": state.get("error"),
    }
