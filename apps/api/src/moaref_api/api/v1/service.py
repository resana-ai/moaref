"""Service and operations routes (product doc §6 "service and operations"), and the internal
calls of ``moaref-share`` (not part of the public API)."""

import hmac
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from moaref_api.db import SessionMaker, system_session, tenant_session
from moaref_api.deps import PlatformDep, get_sessionmaker
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.member import LinkEvent, Member, ShareLink
from moaref_api.models.ops import Activity, AtsConnection, Delivery
from moaref_api.models.platform import OutboxEvent
from moaref_api.models.program import Campaign, OrgSettings, Program, ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.security import Principal, require_scope
from moaref_api.services import campaigns, intake, me, privacy
from moaref_api.services.common import get_or_404, now
from moaref_api.settings import get_settings

router = APIRouter(route_class=IdempotentRoute)
internal = APIRouter(prefix="/internal", include_in_schema=False)

Sessions = Annotated[SessionMaker, Depends(get_sessionmaker)]
OPS_READ = require_scope("moaref.ops:read")
OPS_WRITE = require_scope("moaref.ops:write")


class ReasonIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class PurgeIn(ReasonIn):
    second_approver: str = Field(min_length=3, max_length=80, description="Another ops person's id")


@router.get(
    "/ops/tenants/{tenant_id}/health",
    tags=["ops"],
    summary="Queues, deliveries and connections — no PII",
)
async def tenant_health(
    tenant_id: str, sessionmaker: Sessions, principal: Annotated[Principal, Depends(OPS_READ)]
) -> dict[str, Any]:
    async with system_session(sessionmaker) as session:
        deliveries = dict(
            (
                await session.execute(
                    select(Delivery.status, func.count())
                    .where(Delivery.tenant_id == tenant_id)
                    .group_by(Delivery.status)
                )
            ).all()
        )
        connections = [
            {"id": c.id, "kind": c.kind, "health": c.health, "last_success_at": c.last_success_at}
            for c in (
                await session.scalars(
                    select(AtsConnection).where(AtsConnection.tenant_id == tenant_id)
                )
            ).all()
        ]
        backlog = await session.scalar(
            select(func.count()).select_from(OutboxEvent).where(OutboxEvent.published_at.is_(None))
        )
        pending_candidates = await session.scalar(
            select(func.count())
            .select_from(Referral)
            .where(Referral.tenant_id == tenant_id, Referral.status == "pending_candidate")
        )
        audit(
            session,
            tenant_id=tenant_id,
            actor=f"ops:{principal.sub}",
            action="ops.health_viewed",
            target=tenant_id,
        )
    return {
        "tenant_id": tenant_id,
        "deliveries": {k: int(v) for k, v in deliveries.items()},
        "connections": connections,
        "outbox_backlog": int(backlog or 0),
        "pending_candidates": int(pending_candidates or 0),
        "at": now(),
    }


@router.get("/ops/dsr/{dsr_id}", tags=["ops"], summary="How a DSR was processed here")
async def dsr_status(
    dsr_id: str, sessionmaker: Sessions, principal: Annotated[Principal, Depends(OPS_READ)]
) -> dict[str, Any]:
    async with system_session(sessionmaker) as session:
        rows = (
            await session.scalars(
                select(Activity).where(Activity.target == dsr_id).order_by(Activity.at)
            )
        ).all()
    return {
        "dsr_id": dsr_id,
        "processed": bool(rows),
        "entries": [
            {"tenant_id": a.tenant_id, "action": a.action, "details": a.details, "at": a.at}
            for a in rows
        ],
    }


@router.post(
    "/ops/share-links/{code}/block", tags=["ops"], summary="Block an abused link, with a reason"
)
async def block_link(
    code: str,
    data: ReasonIn,
    sessionmaker: Sessions,
    principal: Annotated[Principal, Depends(OPS_WRITE)],
) -> dict[str, Any]:
    async with system_session(sessionmaker) as session:
        link = await session.scalar(
            select(ShareLink).where(ShareLink.code == code).with_for_update()
        )
        if link is None:
            raise Problem(404, "not-found", "Not found")
        await me.revoke_link(session, link, by="ops", actor_id=f"ops:{principal.sub}")
        link.flagged = True
        audit(
            session,
            tenant_id=link.tenant_id,
            actor=f"ops:{principal.sub}",
            action="ops.link_blocked",
            target=link.id,
            details={"reason_length": len(data.reason)},
        )
        return {"link_id": link.id, "blocked": True}


@router.post(
    "/ops/referrals/{referral_id}/purge",
    tags=["ops"],
    summary="Immediate erasure by legal order (two people)",
)
async def purge_referral(
    referral_id: str,
    data: PurgeIn,
    sessionmaker: Sessions,
    platform: PlatformDep,
    principal: Annotated[Principal, Depends(OPS_WRITE)],
) -> dict[str, Any]:
    if data.second_approver == principal.sub:
        raise Problem(403, "approver-conflict", "A second person must approve the purge")
    async with system_session(sessionmaker) as lookup:
        tenant_id = await lookup.scalar(
            select(Referral.tenant_id).where(Referral.id == referral_id)
        )
    if tenant_id is None:
        raise Problem(404, "not-found", "Not found")
    async with tenant_session(sessionmaker, tenant_id) as session:
        referral = await get_or_404(session, Referral, referral_id, lock=True)
        await privacy.erase_referral(
            session, platform, referral, actor=f"ops:{principal.sub}", reason="legal_order"
        )
        audit(
            session,
            tenant_id=tenant_id,
            actor=f"ops:{principal.sub}",
            action="ops.referral_purged",
            target=referral_id,
            details={"second_approver": data.second_approver},
        )
    return {"referral_id": referral_id, "purged": True}


# --- moaref-share (internal) -------------------------------------------------------------


def internal_auth(x_internal_token: Annotated[str | None, Header()] = None) -> None:
    expected = get_settings().internal_token.get_secret_value().encode()
    given = (x_internal_token or "").encode()  # bytes: a non-ASCII token is just a wrong one
    if not expected or not given or not hmac.compare_digest(expected, given):
        raise Problem(403, "forbidden", "Not allowed")


class LinkEventIn(BaseModel):
    link_id: str
    kind: str = Field(pattern="^(click|form_start)$")
    visitor_hash: str | None = Field(None, max_length=40)
    ua_class: str | None = Field(None, max_length=10)
    channel: str | None = Field(None, max_length=12)
    at: datetime


class LinkEventsIn(BaseModel):
    events: list[LinkEventIn] = Field(max_length=1000)


async def _card(session: Any, platform: Any, link: ShareLink) -> dict[str, Any]:
    job = await session.get(ReferableJob, link.job_id)
    member = await session.get(Member, link.member_id)
    program = await session.get(Program, job.program_id) if job else None
    settings = await session.get(OrgSettings, link.tenant_id)
    company = await intake.company(platform, settings, link.tenant_id)
    campaign = await session.get(Campaign, link.campaign_id) if link.campaign_id else None
    active = (
        link.revoked_at is None
        and member is not None
        and member.status == "active"
        and job is not None
        and job.status == "open"
        and program is not None
        and program.status == "active"
    )
    origin = get_settings().web_origin
    return {
        "link_id": link.id,
        "code": link.code,
        "tenant_id": link.tenant_id,
        "active": active,
        "redirect": f"{origin}/apply/{link.code}",
        "job": {"title": job.title, "city": job.city, "department": job.department}
        if job
        else None,
        "company": {
            "name": company["name"],
            "logo_url": company.get("logo_url"),
            "accent": company.get("accent"),
        },
        "referrer_name": member.name if member is not None and link.show_name else None,
        "campaign": (
            {
                "name": campaign.name,
                "multiplier": str(campaign.multiplier) if campaign.multiplier else None,
            }
            if campaign is not None and campaigns.status_for(campaign) == "active"
            else None
        ),
        "card_version": link.card_template_version,
        "updated_at": max(
            filter(None, [job.updated_at if job else None, link.created_at])
        ).isoformat(),
    }


@internal.get("/links/{code}", dependencies=[Depends(internal_auth)])
async def link_by_code(code: str, sessionmaker: Sessions, platform: PlatformDep) -> dict[str, Any]:
    async with system_session(sessionmaker) as session:
        link = await session.scalar(select(ShareLink).where(ShareLink.code == code))
        if link is None:
            raise Problem(404, "not-found", "Not found")
        return await _card(session, platform, link)


@internal.get("/cards/{link_id}", dependencies=[Depends(internal_auth)])
async def card_by_link(
    link_id: str, sessionmaker: Sessions, platform: PlatformDep
) -> dict[str, Any]:
    async with system_session(sessionmaker) as session:
        link = await session.get(ShareLink, link_id)
        if link is None:
            raise Problem(404, "not-found", "Not found")
        return await _card(session, platform, link)


@internal.post("/link-events", dependencies=[Depends(internal_auth)])
async def link_events(data: LinkEventsIn, sessionmaker: Sessions) -> dict[str, int]:
    """Click batches from moaref-share (no IPs, no identities: daily-salted hashes only)."""
    async with system_session(sessionmaker) as session:
        ids = {e.link_id for e in data.events}
        tenants = dict(
            (
                await session.execute(
                    select(ShareLink.id, ShareLink.tenant_id).where(ShareLink.id.in_(ids))
                )
            ).all()
        )
        stored = 0
        for event in data.events:
            tenant_id = tenants.get(event.link_id)
            if tenant_id is None:
                continue
            session.add(
                LinkEvent(
                    tenant_id=tenant_id,
                    link_id=event.link_id,
                    kind=event.kind,
                    visitor_hash=event.visitor_hash,
                    ua_class=event.ua_class,
                    channel=event.channel,
                    at=event.at,
                )
            )
            stored += 1
    return {"stored": stored}
