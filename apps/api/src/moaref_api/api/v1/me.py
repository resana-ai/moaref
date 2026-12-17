"""The caller, and everything a referrer does (product doc §6 "referrer: portal, bot and MCP")."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import select

from moaref_api.access import ROLES, Actor, member_of, requires, resolve_roles
from moaref_api.api.v1.limits import EMPLOYEE, per_user
from moaref_api.deps import DraftsDep, PlatformDep, TenantDB
from moaref_api.errors import Problem
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.member import ShareLink
from moaref_api.models.program import ReferableJob
from moaref_api.pagination import Cursor, Limit, Page
from moaref_api.ratelimit import counters
from moaref_api.schemas.common import OrgOut
from moaref_api.schemas.drafts import DraftIn, ShareDraftsOut
from moaref_api.schemas.me import (
    CardOut,
    ChannelLinkIn,
    ChannelLinkOut,
    MeOut,
    MyJobOut,
    MyRewardsOut,
    Preferences,
    ShareLinkIn,
    ShareLinkOut,
    TermsAcceptIn,
)
from moaref_api.schemas.referrals import (
    AppealIn,
    AppealOut,
    DirectReferralIn,
    DirectReferralOut,
    MyReferralOut,
    RelationshipIn,
)
from moaref_api.schemas.rewards import LeaderboardOut
from moaref_api.security import CurrentPrincipal
from moaref_api.services import appeals as appeal_service
from moaref_api.services import drafts as draft_service
from moaref_api.services import intake, me, messenger
from moaref_api.services.common import get_or_404

router = APIRouter(tags=["me"], dependencies=[EMPLOYEE], route_class=IdempotentRoute)

READ = requires("moaref.me:read", "employee")
WRITE = requires("moaref.me:write", "employee")
WRITE_HUMAN = requires("moaref.me:write", "employee", human_only=True)


@router.get("/me", summary="The caller: organisations, HR roles, membership, terms and bots")
async def get_me(
    request: Request, principal: CurrentPrincipal, platform: PlatformDep, session: TenantDB
) -> MeOut:
    user = await platform.get_user(principal.sub)
    org_id = principal.org_id or (user.orgs[0].id if user.orgs else None)
    roles: list[str] = []
    out = MeOut(
        id=user.id,
        name=user.name,
        org_id=org_id,
        orgs=[OrgOut(id=o.id, name=o.name, role=o.role) for o in user.orgs],
        relations=[],
        scopes=sorted(principal.scopes),
        is_agent=principal.is_agent,
        roles=[],
    )
    if principal.org_id is None:
        return out
    roles = sorted(await resolve_roles(request, platform, principal), key=ROLES.index)
    out.roles = out.relations = roles
    member = await member_of(session, principal.sub)
    if member is not None:
        out.member = me.member_self(member)
        out.preferences = me.preferences(member)
        out.channels = {c: bool((member.channel_links or {}).get(c)) for c in ("bale", "telegram")}
        out.bots = [b.provider for b in await messenger.live(session)]  # type: ignore[misc]
        if member.status == "active":
            out.programs = await me.memberships(session, member)
            out.daily_direct_remaining = await me.direct_remaining(
                session, counters(request), member
            )
    return out


@router.post("/me/terms/accept", summary="Accept the current terms of a program")
async def accept_terms(
    data: TermsAcceptIn,
    session: TenantDB,
    request: Request,
    actor: Annotated[Actor, Depends(WRITE_HUMAN)],
) -> MeOut:
    member = me.actor_member(actor)
    await me.accept_terms(session, member, data.program_id, data.version)
    await session.flush()
    platform = request.app.state.platform
    return await get_me(request, actor.principal, platform, session)


@router.get("/me/jobs", summary="Referable jobs with today's reward, campaign and my link")
async def my_jobs(
    session: TenantDB,
    actor: Annotated[Actor, Depends(READ)],
    limit: Limit = 20,
    cursor: Cursor = None,
    q: Annotated[str | None, Query(max_length=100, description="Persian or Finglish")] = None,
    department: str | None = None,
    city: str | None = None,
    campaign_only: bool = False,
) -> Page[MyJobOut]:
    member = me.actor_member(actor)
    items, next_cursor = await me.jobs(
        session,
        member,
        query=q,
        department=department,
        city=city,
        campaign_only=campaign_only,
        limit=limit,
        cursor=cursor,
    )
    return Page(items=items, next_cursor=next_cursor)


@router.post(
    "/me/share-links",
    summary="My link for a job (asking again returns the same link)",
    responses={201: {"description": "A new link"}},
)
async def create_share_link(
    data: ShareLinkIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(WRITE)],
    response: Response,
) -> ShareLinkOut:
    member = me.actor_member(actor)
    link, job, created = await me.get_or_create_link(session, platform, member, data)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return await me.link_out(session, platform, link, job)


@router.get("/me/share-links", summary="My links")
async def list_share_links(
    session: TenantDB, platform: PlatformDep, actor: Annotated[Actor, Depends(READ)]
) -> list[ShareLinkOut]:
    member = me.actor_member(actor)
    links = (
        await session.scalars(
            select(ShareLink)
            .where(ShareLink.member_id == member.id)
            .order_by(ShareLink.created_at.desc())
            .limit(100)
        )
    ).all()
    out = []
    for link in links:
        job = await session.get(ReferableJob, link.job_id)
        if job is not None:
            out.append(await me.link_out(session, platform, link, job))
    return out


@router.get(
    "/me/share-links/{link_id}", summary="A link with aggregate numbers (never who opened it)"
)
async def get_share_link(
    link_id: str, session: TenantDB, platform: PlatformDep, actor: Annotated[Actor, Depends(READ)]
) -> ShareLinkOut:
    link = await me.own_link(session, me.actor_member(actor), link_id)
    job = await get_or_404(session, ReferableJob, link.job_id)
    return await me.link_out(session, platform, link, job, with_stats=True)


@router.delete(
    "/me/share-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke my link"
)
async def revoke_share_link(
    link_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> None:
    link = await me.own_link(session, me.actor_member(actor), link_id)
    await me.revoke_link(session, link, by="member", actor_id=actor.user_id)


@router.get("/me/share-links/{link_id}/card", summary="Square and story cards, QR and ready text")
async def share_card(
    link_id: str, session: TenantDB, platform: PlatformDep, actor: Annotated[Actor, Depends(READ)]
) -> CardOut:
    link = await me.own_link(session, me.actor_member(actor), link_id)
    return await me.card(session, platform, link)


@router.post(
    "/me/share-links/{link_id}/drafts",
    summary="Share messages for my link: AI drafts checked against the job, or ready-made texts",
    dependencies=[Depends(per_user("ai-drafts", 10))],
)
async def share_drafts(
    link_id: str,
    data: DraftIn,
    session: TenantDB,
    platform: PlatformDep,
    drafts: DraftsDep,
    actor: Annotated[Actor, Depends(READ)],
) -> ShareDraftsOut:
    """Three messages (friendly, professional, short) of at most 200 characters, to send with the
    link. Each is drafted from the job's own facts by Resana's AI layer when it can, and only if
    it passes the rules (no number, date or link the job does not have, no words about who a
    person is, the job title named); otherwise it is the ready-made text. Nothing is sent."""
    link = await me.own_link(session, me.actor_member(actor), link_id)
    return await draft_service.share_messages(session, platform, drafts, link, locale=data.locale)


@router.get("/me/referrals", summary="My referrals as a coarse status")
async def my_referrals(
    session: TenantDB,
    actor: Annotated[Actor, Depends(READ)],
    limit: Limit = 20,
    cursor: Cursor = None,
    coarse_status: Annotated[
        str | None,
        Query(
            alias="status",
            pattern="^(pending_candidate|received|in_review|interviewing|hired|closed)$",
        ),
    ] = None,
    job_id: str | None = None,
) -> Page[MyReferralOut]:
    items, next_cursor = await me.my_referrals(
        session,
        me.actor_member(actor),
        coarse=coarse_status,
        job_id=job_id,
        limit=limit,
        cursor=cursor,
    )
    return Page(items=items, next_cursor=next_cursor)


@router.post(
    "/me/referrals",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Refer someone directly: one SMS; HR sees nothing until they confirm",
)
async def direct_referral(
    data: DirectReferralIn,
    session: TenantDB,
    platform: PlatformDep,
    request: Request,
    actor: Annotated[Actor, Depends(WRITE_HUMAN)],
) -> DirectReferralOut:
    member = me.actor_member(actor)
    return await intake.direct_referral(
        session, platform, counters(request), member, data, mode="direct", actor_id=actor.user_id
    )


@router.get("/me/referrals/{referral_id}", summary="Timeline of a referral and its reward")
async def my_referral(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(READ)]
) -> MyReferralOut:
    referral = await me.own_referral(session, me.actor_member(actor), referral_id)
    return await me.my_referral(session, referral, with_timeline=True)


@router.post(
    "/me/referrals/{referral_id}/relationship", summary="Declare the relationship (link referrals)"
)
async def declare_relationship(
    referral_id: str,
    data: RelationshipIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
) -> MyReferralOut:
    member = me.actor_member(actor)
    referral = await me.own_referral(session, member, referral_id, lock=True)
    await me.declare_relationship(session, member, referral, data.relationship, data.note)
    return await me.my_referral(session, referral, with_timeline=True)


@router.post(
    "/me/referrals/{referral_id}/cancel",
    summary="Cancel a direct referral before the candidate confirms; their data is erased at once",
)
async def cancel_referral(
    referral_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> MyReferralOut:
    member = me.actor_member(actor)
    referral = await me.own_referral(session, member, referral_id, lock=True)
    await intake.cancel_direct(session, member, referral)
    return await me.my_referral(session, referral, with_timeline=True)


@router.post(
    "/me/appeals", status_code=status.HTTP_201_CREATED, summary="Appeal a credit or reward decision"
)
async def create_appeal(
    data: AppealIn, session: TenantDB, actor: Annotated[Actor, Depends(WRITE_HUMAN)]
) -> AppealOut:
    appeal = await appeal_service.create(session, me.actor_member(actor), data)
    return appeal_service.appeal_out(appeal)


@router.get("/me/rewards", summary="My rewards and points")
async def my_rewards(session: TenantDB, actor: Annotated[Actor, Depends(READ)]) -> MyRewardsOut:
    return await me.my_rewards(session, me.actor_member(actor))


@router.get("/leaderboard", summary="Leaderboard of members who opted in")
async def leaderboard(
    session: TenantDB,
    actor: Annotated[Actor, Depends(READ)],
    period: Annotated[str, Query(pattern="^(month|quarter|all)$")] = "month",
) -> LeaderboardOut:
    return await me.leaderboard(session, me.actor_member(actor), period)


@router.get("/me/preferences", summary="My preferences")
async def get_preferences(actor: Annotated[Actor, Depends(READ)]) -> Preferences:
    return me.preferences(me.actor_member(actor))


@router.put("/me/preferences", summary="Name on links, leaderboard, channels and language")
async def put_preferences(
    data: Preferences, actor: Annotated[Actor, Depends(WRITE)]
) -> Preferences:
    return me.preferences(me.set_preferences(me.actor_member(actor), data))


@router.post(
    "/me/channel-links",
    status_code=status.HTTP_201_CREATED,
    summary="Deep link that connects Bale or Telegram",
)
async def create_channel_link(
    data: ChannelLinkIn, session: TenantDB, actor: Annotated[Actor, Depends(WRITE_HUMAN)]
) -> ChannelLinkOut:
    return await me.channel_link(session, me.actor_member(actor), data.channel)


@router.delete(
    "/me/channel-links/{channel}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect a bot",
)
async def delete_channel_link(channel: str, actor: Annotated[Actor, Depends(WRITE)]) -> None:
    if channel not in {"bale", "telegram"}:
        raise Problem(404, "not-found", "Not found")
    me.unlink_channel(me.actor_member(actor), channel)
