"""Accounts Core erased and organisations their owners closed (Core contract, "Account erasure").

A tombstone is written before (or in the same transaction as) the erasure or closure it records.
Everything that could bring the person or the organisation back checks it: a token issued before
the erasure, a public link, a replayed or late event, a scheduled job.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, delete, exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from moaref_api.db import SessionMaker
from moaref_api.errors import Problem
from moaref_api.models.platform import ClosedOrg, ErasedUser
from moaref_api.services.common import now

# events still handled for a closed organisation: its own closure and the jobs Core closed with it,
# and what a person's erasure asks of every organisation
STILL_HANDLED = frozenset(
    {"core.org.closed", "core.job.closed", "core.user.deleted", "core.dsr.requested"}
)


def _when(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return now()


async def record_erased(
    session: AsyncSession, user_id: str, erased_at: Any, counts: dict[str, int] | None = None
) -> bool:
    """True the first time; a replay keeps the first record."""
    stored = await session.scalar(
        insert(ErasedUser)
        .values(user_id=user_id, erased_at=_when(erased_at), counts=counts or {})
        .on_conflict_do_nothing()
        .returning(ErasedUser.user_id)
    )
    return stored is not None


async def record_closed(session: AsyncSession, tenant_id: str, closed_at: Any) -> bool:
    stored = await session.scalar(
        insert(ClosedOrg)
        .values(tenant_id=tenant_id, closed_at=_when(closed_at))
        .on_conflict_do_nothing()
        .returning(ClosedOrg.tenant_id)
    )
    return stored is not None


async def is_erased(session: AsyncSession, user_id: str | None) -> bool:
    if not user_id:
        return False
    return bool(await session.scalar(select(exists().where(ErasedUser.user_id == user_id))))


async def is_closed(session: AsyncSession, tenant_id: str | None) -> bool:
    if not tenant_id:
        return False
    return bool(await session.scalar(select(exists().where(ClosedOrg.tenant_id == tenant_id))))


def open_tenant(column: InstrumentedAttribute[str]) -> ColumnElement[bool]:
    """A filter for system-wide queries: rows of organisations that are not closed."""
    return column.not_in(select(ClosedOrg.tenant_id))


async def refuse_gone(sessionmaker: SessionMaker, sub: str, org_id: str | None) -> None:
    """A token of an account Core erased is refused as at Core (401); a closed organisation
    answers 404 to everyone, as Core does."""
    async with sessionmaker() as session:
        erased, closed = (
            await session.execute(
                select(
                    exists().where(ErasedUser.user_id == sub),
                    exists().where(ClosedOrg.tenant_id == (org_id or "")),
                )
            )
        ).one()
    if erased:
        raise Problem(401, "invalid-token", "Invalid token", detail="this account was erased")
    if closed:
        raise Problem(404, "org-closed", "This organisation is closed")


async def close_org(session: AsyncSession, tenant_id: str) -> dict[str, int]:
    """What stops when an organisation closes (system session, every query names the tenant):
    referable jobs close and suggestions go, share and invite links stop working, campaigns end,
    pending ATS deliveries are cancelled and the bots are let go. Nothing is announced."""
    from moaref_api.events.outbox import audit
    from moaref_api.models.member import BotConnection, InviteLink, ShareLink
    from moaref_api.models.ops import Delivery
    from moaref_api.models.program import Campaign, Program, ReferableJob

    moment = now()
    counts: dict[str, int] = {}

    async def change(name: str, statement: Any) -> None:
        result = await session.execute(statement)
        counts[name] = int(result.rowcount or 0)  # type: ignore[attr-defined]

    await change(
        "suggestions",
        delete(ReferableJob).where(
            ReferableJob.tenant_id == tenant_id, ReferableJob.status == "suggested"
        ),
    )
    await change(
        "jobs",
        update(ReferableJob)
        .where(ReferableJob.tenant_id == tenant_id, ReferableJob.status != "closed")
        .values(status="closed", version=ReferableJob.version + 1),
    )
    await change(
        "programs",
        update(Program)
        .where(Program.tenant_id == tenant_id, Program.status == "active")
        .values(status="paused", version=Program.version + 1),
    )
    await change(
        "campaigns",
        update(Campaign)
        .where(Campaign.tenant_id == tenant_id, Campaign.status.not_in(("cancelled", "ended")))
        .values(status="cancelled", version=Campaign.version + 1),
    )
    await change(
        "share_links",
        update(ShareLink)
        .where(ShareLink.tenant_id == tenant_id, ShareLink.revoked_at.is_(None))
        .values(revoked_at=moment),
    )
    await change(
        "invite_links",
        update(InviteLink)
        .where(InviteLink.tenant_id == tenant_id, InviteLink.revoked_at.is_(None))
        .values(revoked_at=moment),
    )
    await change(
        "bots",
        update(BotConnection)
        .where(BotConnection.tenant_id == tenant_id, BotConnection.revoked_at.is_(None))
        .values(revoked_at=moment),
    )
    await change(
        "deliveries",
        update(Delivery)
        .where(Delivery.tenant_id == tenant_id, Delivery.status == "pending")
        .values(status="cancelled"),
    )
    audit(
        session,
        tenant_id=tenant_id,
        actor="core",
        action="org.closed",
        target=tenant_id,
        details=counts,
    )
    return counts
