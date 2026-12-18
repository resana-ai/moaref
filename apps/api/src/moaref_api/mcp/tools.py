"""Moaref's MCP tools (product doc §6 "MCP tools"); ADR 0018.

Every tool mirrors a REST endpoint with the same scope and rules, declares its authority class (in
:data:`CATALOG`, the manifest's ``tools:`` and its MCP annotations) and the JSON schema of its
answer.

- ``read`` tools are never held. ``write`` tools change Moaref's own data; ``outward`` tools reach
  people (an SMS to a candidate, a message to the members, a post in a channel). An agent's
  ``write`` and ``outward`` calls go by Core's ``/policies/check``: allowed, a person's approval
  first (``pending_approval``), or refused. The person themself is never held.
- Reward approval, payroll export and duplicate decisions have no tool (they would be
  ``critical``): they need a person in ``moaref-web``.
- ``refer_candidate`` also takes a person found on a web page (the browser companion's panel) when
  ``MOAREF_COMPANION_TOOLS`` is on: without a phone it answers ``link_to_send`` (ADR 0020).
"""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any, Literal, NotRequired, TypedDict, cast

from mcp.server.mcpserver import Context, MCPServer
from pydantic import Field, ValidationError
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import select

from moaref_api.access import LEVELS, ROLES, Actor, enrol_from_core, member_of
from moaref_api.db import tenant_session
from moaref_api.domain import contacts, money
from moaref_api.domain import links as link_rules
from moaref_api.domain import referrals as rules
from moaref_api.errors import Problem
from moaref_api.mcp import (
    Authority,
    Clearance,
    Proposal,
    ToolDeps,
    ToolError,
    annotations,
    authenticate,
    gate,
    permit,
    record_call,
    settle,
)
from moaref_api.mcp import actions as page_actions
from moaref_api.mcp.catalog import ACTIONS, STEPS
from moaref_api.mcp.rows import Rows, RowsFrom
from moaref_api.models.member import Member, ShareLink
from moaref_api.models.ops import AtsConnection
from moaref_api.models.program import Campaign, Program, ReferableJob
from moaref_api.models.referral import Appeal, Referral
from moaref_api.models.reward import Reward
from moaref_api.pagination import paginate, total_of
from moaref_api.ratelimit import Counters, KeyValue, MemoryCounters, MemoryKeyValue, limit
from moaref_api.schemas.jobs import CampaignIn
from moaref_api.schemas.me import MyRewardsOut, ShareLinkIn
from moaref_api.schemas.referrals import CandidateIn, DirectReferralIn
from moaref_api.schemas.rewards import LeaderboardOut, RewardForecast
from moaref_api.security import Principal
from moaref_api.services import (
    campaigns,
    forecast,
    intake,
    me,
    programs,
    reports,
    review,
    rewards,
    sharing,
    sync,
)
from moaref_api.services.bot import RELATIONSHIPS
from moaref_api.services.common import get_or_404, now
from moaref_api.services.members import in_scope
from moaref_api.settings import get_settings
from moaref_common.money import Money
from moaref_common.persian import to_persian_digits

# name → (authority, scope); the manifest's ``tools:`` and the README's MCP table say the same.
CATALOG: dict[str, tuple[Authority, str]] = {
    "search_records": (Authority.READ, "moaref.jobs:read"),
    "list_referable_jobs": (Authority.READ, "moaref.me:read"),
    "refer_candidate": (Authority.OUTWARD, "moaref.me:write"),
    "get_my_referrals": (Authority.READ, "moaref.me:read"),
    "get_share_link": (Authority.WRITE, "moaref.me:write"),
    "list_referrals": (Authority.READ, "moaref.referrals:read"),
    "get_my_rewards": (Authority.READ, "moaref.me:read"),
    "get_leaderboard": (Authority.READ, "moaref.me:read"),
    "get_referral_timeline": (Authority.READ, "moaref.me:read"),
    "list_my_share_links": (Authority.READ, "moaref.me:read"),
    "list_campaigns": (Authority.READ, "moaref.campaigns:read"),
    "list_programs": (Authority.READ, "moaref.programs:read"),
    "get_referral_report": (Authority.READ, "moaref.reports:read"),
    "list_rewards": (Authority.READ, "moaref.rewards:read"),
    "list_appeals": (Authority.READ, "moaref.referrals:read"),
    "get_sync_health": (Authority.READ, "moaref.ats:read"),
    "get_reward_forecast": (Authority.READ, "moaref.rewards:read"),
    "cancel_my_referral": (Authority.WRITE, "moaref.me:write"),
    "add_referral_note": (Authority.WRITE, "moaref.referrals:write"),
    "assign_reviewer": (Authority.WRITE, "moaref.referrals:write"),
    "create_campaign": (Authority.WRITE, "moaref.campaigns:write"),
    "announce_campaign": (Authority.OUTWARD, "moaref.campaigns:write"),
    "share_job": (Authority.OUTWARD, "moaref.me:write"),
    "open_person_step": (Authority.READ, "moaref.me:read"),
    **{name: (Authority(action.kind), action.scope) for name, action in ACTIONS.items()},
}
RECRUITER_RELATIONS = tuple(sorted(LEVELS["org:recruiter"]))
REPORTS: dict[str, tuple[str, ...]] = {
    "overview": ("org:recruiter",),
    "funnel": ("org:recruiter",),
    "members": ("org:recruiter",),
    "rewards": ("org:hr", "org:approver"),
    "campaigns": ("org:hr",),
    "channels": ("org:hr",),
}
REWARD_STATUSES = (
    "pending_probation",
    "eligible",
    "approved",
    "rejected",
    "exported",
    "paid",
    "void",
)
SOURCES = ("kadr", "core", "fori")  # products whose jobs arrive as referral suggestions
_fallback_counters = MemoryCounters()
_fallback_kv = MemoryKeyValue()

Relationship = Literal["former_colleague", "friend", "classmate", "family", "acquaintance", "other"]
Limit = Annotated[int, Field(ge=1, le=50, description="Page size")]
RELATIONSHIPS_EN = {
    "former_colleague": "former colleague",
    "friend": "friend",
    "classmate": "classmate",
    "family": "family",
    "acquaintance": "acquaintance",
    "other": "other",
}
REFER = "moaref.refer_candidate"
SHARE = "moaref.get_share_link"
SHARE_JOB = "moaref.share_job"
CANCEL = "moaref.cancel_my_referral"
NOTE = "moaref.add_referral_note"
ASSIGN = "moaref.assign_reviewer"
CREATE_CAMPAIGN = "moaref.create_campaign"
ANNOUNCE = "moaref.announce_campaign"


# ---- answers (each tool's outputSchema) ---------------------------------------------------------


class Amount(TypedDict):
    """Whole Rials, and the same amount the way people say it (toman)."""

    in_words: str
    amount: int
    currency: str


class CampaignBrief(TypedDict):
    id: str
    name: str
    ends_at: str
    multiplier: str | None


class ReferableJobItem(TypedDict):
    job_id: str
    title: str
    department: str | None
    city: str | None
    employment_type: str | None
    reward: Amount | None
    campaign: CampaignBrief | None
    my_link_url: str | None
    details_url: str


class ReferableJobs(TypedDict):
    """Jobs open for referral; ``next_cursor`` pages on."""

    items: list[ReferableJobItem]
    next_cursor: str | None


class Referred(TypedDict):
    """``invited``: the candidate got one SMS. ``pending_approval``: a person decides first.
    ``link_to_send`` (browser companion only): no phone, so the user's own link for that person,
    marked with where they were found; nothing was sent."""

    status: Literal["invited", "pending_approval", "link_to_send"]
    referral_id: NotRequired[str]
    invite_expires_at: NotRequired[str]
    daily_direct_remaining: NotRequired[int]
    approval_id: NotRequired[str]
    reason: NotRequired[str]
    link_id: NotRequired[str]
    url: NotRequired[str]
    short_code: NotRequired[str]
    card_urls: NotRequired[dict[str, str]]
    qr_url: NotRequired[str]
    share_text_fa: NotRequired[str]
    channel: NotRequired[str | None]
    intent_url: NotRequired[str | None]


class RewardStatus(TypedDict):
    status: str | None
    amount: Amount | None


class MyReferral(TypedDict):
    referral_id: str
    job_title: str
    candidate_display_name: str | None
    coarse_status: str
    reward: RewardStatus | None
    points: int
    referred_at: str


class MyReferrals(TypedDict):
    """The caller's own referrals, coarse status only."""

    items: list[MyReferral]
    next_cursor: str | None


class ShareLinkAnswer(TypedDict):
    """``ready``: the caller's personal link for a job (the same one every time); with a channel
    the address and the text carry it. ``pending_approval``: the person decides first."""

    status: Literal["ready", "pending_approval"]
    link_id: NotRequired[str]
    url: NotRequired[str]
    short_code: NotRequired[str]
    card_urls: NotRequired[dict[str, str]]
    qr_url: NotRequired[str]
    share_text_fa: NotRequired[str]
    channel: NotRequired[str | None]
    intent_url: NotRequired[str | None]
    approval_id: NotRequired[str]


class HrReferral(TypedDict):
    referral_id: str
    job_title: str | None
    status: str
    days_in_status: int
    relationship_kind: str | None
    flags: list[str]
    duplicate_state: str | None
    sync_state: str | None
    web_url: str


class HrReferrals(TypedDict):
    """Confirmed referrals for HR, without the candidate's name or contacts."""

    items: list[HrReferral]
    total: int
    next_cursor: str | None


class ReferralTimeline(TypedDict):
    """One of the caller's own referrals step by step (never résumé, contact or offer)."""

    referral_id: str
    job_title: str
    candidate_display_name: str | None
    mode: str
    coarse_status: str
    needs_relationship: bool
    reward: RewardStatus | None
    points: int
    referred_at: str
    timeline: list[dict[str, Any]]
    can_cancel: bool
    can_appeal: list[str]


class MyShareLink(TypedDict):
    link_id: str
    job_id: str
    job_title: str | None
    url: str
    campaign_id: str | None
    revoked: bool
    created_at: str
    stats: dict[str, Any] | None


class MyShareLinks(TypedDict):
    items: list[MyShareLink]
    rows_shown: str | None
    more: str | None


class CampaignItem(TypedDict):
    campaign_id: str
    program_id: str
    name: str
    job_ids: list[str]
    multiplier: str | None
    bonus: Amount | None
    starts_at: str
    ends_at: str
    status: str
    announced_at: str | None
    overlaps: list[str]


class Campaigns(TypedDict):
    items: list[CampaignItem]
    next_cursor: str | None


class ProgramItem(TypedDict):
    program_id: str
    name: str
    status: str
    ownership_days: int
    direct_referral_enabled: bool
    leaderboard_enabled: bool
    terms_version: int
    valid_from: str | None
    valid_to: str | None
    open_jobs: int


class Programs(TypedDict):
    items: list[ProgramItem]
    next_cursor: str | None


class RewardItem(TypedDict):
    reward_id: str
    status: str
    amount: Amount
    job_title: str | None
    referral_id: str
    member_id: str
    hire_date: str
    eligible_at: str
    employment_confirmed: bool
    on_hold: bool
    hold_reason: str | None
    attention: Any
    web_url: str


class Rewards(TypedDict):
    """Rewards for HR and approvers; never anything about the candidate beyond the job title."""

    items: list[RewardItem]
    next_cursor: str | None


class AppealItem(TypedDict):
    appeal_id: str
    subject: str
    status: str
    referral_id: str | None
    reward_id: str | None
    member_id: str
    waiting_days: int
    decided_at: str | None
    web_url: str


class Appeals(TypedDict):
    items: list[AppealItem]
    next_cursor: str | None


class Destination(TypedDict):
    connection_id: str
    name: str
    kind: str
    health: str
    last_success_at: str | None
    last_error: str | None
    pending_deliveries: int


class SyncHealth(TypedDict):
    items: list[Destination]
    failing: list[str]


class Cancelled(TypedDict):
    status: Literal["cancelled", "pending_approval"]
    referral_id: NotRequired[str]
    coarse_status: NotRequired[str]
    cancelled: NotRequired[bool]
    approval_id: NotRequired[str]


class NoteAdded(TypedDict):
    status: Literal["added", "pending_approval"]
    note_id: NotRequired[str]
    referral_id: NotRequired[str]
    created_at: NotRequired[str]
    approval_id: NotRequired[str]


class ReviewerAssigned(TypedDict):
    status: Literal["assigned", "pending_approval"]
    referral_id: NotRequired[str]
    reviewer_user_id: NotRequired[str | None]
    approval_id: NotRequired[str]


class CampaignCreated(TypedDict):
    """``created``: nobody is told until ``announce_campaign``."""

    status: Literal["created", "pending_approval"]
    campaign: NotRequired[CampaignItem]
    approval_id: NotRequired[str]


class CampaignAnnounced(TypedDict):
    """``announced``: queued for the members the campaign names. ``too_soon``: ``next_allowed_at``
    says when it may be again. ``pending_approval``: a person decides first; ``recipients`` is how
    many members would hear."""

    status: Literal["announced", "not_sent", "too_soon", "pending_approval"]
    campaign_id: NotRequired[str]
    recipients: NotRequired[int]
    next_allowed_at: NotRequired[str]
    approval_id: NotRequired[str]


class JobShared(TypedDict):
    status: Literal["shared", "pending_approval"]
    job_id: NotRequired[str]
    channel: NotRequired[str]
    url: NotRequired[str]
    post_url: NotRequired[str | None]
    message_id: NotRequired[str | None]
    approval_id: NotRequired[str]


class RewardForecastAnswer(RewardForecast):
    web_url: str


# ---- every call: who, may they, how often, and the audit trail -----------------------------------


def _counters(deps: ToolDeps) -> Counters:
    return getattr(deps.state, "counters", None) or _fallback_counters


def _kv(deps: ToolDeps) -> KeyValue:
    return getattr(deps.state, "kv", None) or _fallback_kv


@dataclass
class _Call:
    principal: Principal
    outcome: str = "ok"
    details: dict[str, Any] = field(default_factory=dict)

    def answer[T](self, result: T) -> T:
        fields = cast(Mapping[str, Any], result)
        status = fields.get("status")
        if status in ("pending_approval", "requires_human"):
            self.outcome = status
        for key in ("referral_id", "approval_id", "link_id", "campaign_id", "note_id"):
            if fields.get(key):
                self.details[key] = fields[key]
        return result


@asynccontextmanager
async def _tool(
    ctx: Context, deps: ToolDeps, name: str, relations: tuple[str, ...] = ("member",)
) -> AsyncIterator[_Call]:
    """Authenticate, then audit the call however it ends: scope and relation, the MCP rate limit
    (60 a minute per agent, else per person) and the active organisation."""
    authority, scope = CATALOG[name]
    principal = await authenticate(ctx, deps)
    call = _Call(principal)
    try:
        await _admit(deps, principal, scope, relations)
        yield call
    except ToolError as exc:
        call.outcome = exc.slug
        raise
    except Exception:
        call.outcome = "error"
        raise
    finally:
        await record_call(
            deps,
            principal,
            tool=name,
            authority=authority,
            outcome=call.outcome,
            details=call.details,
        )


async def _admit(
    deps: ToolDeps, principal: Principal, scope: str, relations: tuple[str, ...]
) -> None:
    await permit(deps, principal, scope=scope, relations=relations)
    try:
        await limit(
            _counters(deps),
            f"mcp:{principal.agent or principal.sub}",
            allowed=60,
            window_seconds=60,
        )
    except Problem as exc:
        raise ToolError(exc.slug, exc.title) from exc
    if principal.org_id is None:
        raise ToolError("org-required", "Organization header required")


async def _member(session: Any, deps: ToolDeps, principal: Principal) -> Member:
    """The caller's membership of the referral program; with ``MOAREF_ORG_MEMBERS_JOIN`` a person
    Core knows as a member of the organisation joins on first use."""
    member = await member_of(session, principal.sub)
    if member is None:
        member = await enrol_from_core(session, deps.platform, principal)
    if member is None or member.status != "active":
        raise ToolError("member-inactive", "Your membership is not active")
    return member


def _held_by(*levels: str) -> tuple[str, ...]:
    """Core roles that satisfy any of the levels; ``employee`` is any member of the organisation."""
    held: set[str] = set()
    for level in levels:
        held |= {"member"} if level == "employee" else set(LEVELS[level])
    return tuple(sorted(held))


async def _actor(session: Any, deps: ToolDeps, principal: Principal, *levels: str) -> Actor:
    """The caller as the REST endpoints see them: their roles in Core and, for ``employee``,
    their membership of the referral program."""
    roles = frozenset(
        [
            role
            for role in ROLES
            if await deps.platform.authz_check(
                subject=principal.subject, relation=role, object=f"org:{principal.org_id}"
            )
        ]
    )
    member = None
    if "employee" in levels:
        member = await member_of(session, principal.sub)
        if member is None:
            member = await enrol_from_core(session, deps.platform, principal)
    actor = Actor(principal=principal, roles=roles, member=member)
    actor.levels = frozenset(level for level in levels if actor.has(level))
    if not actor.levels:
        if "employee" in levels and member is not None:
            raise ToolError("member-inactive", "Your membership is not active")
        raise ToolError("forbidden", "Not allowed")
    return actor


async def _job_id(session: Any, job_id: str) -> str:
    """Moaref's own job id, or the id of the same job in Kadr, Core or Fori (agents working
    across products hold those ids)."""
    if await session.get(ReferableJob, job_id) is not None:
        return job_id
    found = await session.scalar(
        select(ReferableJob.id)
        .where(ReferableJob.external_ref == job_id, ReferableJob.source.in_(SOURCES))
        .order_by(ReferableJob.created_at.desc())
        .limit(1)
    )
    return str(found) if found else job_id


def _a_day(value: str | None, name: str) -> date | None:
    if value is None:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise ToolError("validation-error", f"{name} must be YYYY-MM-DD") from exc
    if not 2000 <= day.year <= 2100:
        raise ToolError("validation-error", f"{name} is out of range")
    return day


def _tool_meta(name: str, title: str, description: str, *, idempotent: bool) -> dict[str, Any]:
    authority = CATALOG[name][0]
    return {
        "name": name,
        "title": title,
        "description": f"{description}\n\nAuthority class: {authority} (scope {CATALOG[name][1]}).",
        "annotations": annotations(authority, title, idempotent=idempotent),
        "structured_output": True,
    }


def register(server: MCPServer[Any], deps: ToolDeps) -> None:
    for action in ACTIONS.values():
        page_actions.register(server, deps, action)

    @server.tool(
        **_tool_meta(
            "open_person_step",
            "Page for a person's step",
            "Get the page where a person does what no assistant may: "
            + ", ".join(STEPS)
            + ". Nothing is changed. record_id is the id of the referral, reward, batch, "
            "program, job or campaign, where the step is about one.",
            idempotent=True,
        )
    )
    async def open_person_step(
        ctx: Context, step: str, record_id: str | None = None
    ) -> dict[str, Any]:
        return await page_actions.person_step(deps, ctx, step, record_id)

    @server.tool(
        **_tool_meta(
            "search_records",
            "Find a referral job",
            "Search the organization's referral jobs visible to a recruiter.",
            idempotent=True,
        )
    )
    async def search_records(
        ctx: Context,
        q: Annotated[str, Field(min_length=2, max_length=80)],
        limit: Annotated[int, Field(ge=1, le=20)] = 6,
    ) -> dict[str, Any]:
        from moaref_api.api.v1.jobs import list_jobs

        async with _tool(ctx, deps, "search_records", RECRUITER_RELATIONS) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, "org:recruiter")
                page = await list_jobs(session, actor, limit=limit, q=q)
                base = get_settings().web_origin
                return {
                    "total": page.total,
                    "items": [
                        {
                            "id": row.id,
                            "kind": "referral_job",
                            "title": row.title,
                            "note": row.city or "",
                            "url": f"{base}/jobs/{row.id}",
                        }
                        for row in page.items
                    ],
                }

    @server.tool(
        **_tool_meta(
            "list_referable_jobs",
            "Referable jobs",
            "Jobs of the user's organisation open for referral, with today's reward and active "
            "campaign. Query in Persian or Finglish.",
            idempotent=True,
        )
    )
    async def list_referable_jobs(
        ctx: Context,
        query: str | None = None,
        department: str | None = None,
        city: str | None = None,
        campaign_only: bool = False,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> ReferableJobs:
        async with _tool(ctx, deps, "list_referable_jobs") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                try:
                    rows, next_cursor = await me.jobs(
                        session,
                        member,
                        query=query,
                        department=department,
                        city=city,
                        campaign_only=campaign_only,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            web = get_settings().web_origin
            answer: ReferableJobs = {
                "items": [
                    {
                        "job_id": j.job_id,
                        "title": j.title,
                        "department": j.department,
                        "city": j.city,
                        "employment_type": j.employment_type,
                        "reward": _amount(j.reward),
                        "campaign": (
                            {
                                "id": j.campaign.id,
                                "name": j.campaign.name,
                                "ends_at": j.campaign.ends_at.isoformat(),
                                "multiplier": j.campaign.multiplier,
                            }
                            if j.campaign
                            else None
                        ),
                        "my_link_url": j.my_link.url if j.my_link else None,
                        "details_url": j.details_url or f"{web}/me/jobs/{j.job_id}",
                    }
                    for j in rows
                ],
                "next_cursor": next_cursor,
            }
            return call.answer(answer)

    refer_meta = _tool_meta(
        "refer_candidate",
        "Refer someone",
        "Refer someone for a job in the user's own name: the candidate gets one SMS and "
        "decides. Nothing reaches the employer until the candidate confirms. relationship is "
        "required. job_id is Moaref's job id or the id of the same job in Kadr, Core or Fori. "
        "An agent may get pending_approval: the employee approves in Resana, then the same "
        "call (same arguments, same idempotency_key) runs once."
        + (
            " A person found on a web page is given as name, phone, email, profile_url and note; "
            "without a phone no SMS can go out, so the answer is status link_to_send with the "
            "user's own link for that person, marked with where they were found."
            if get_settings().companion_tools
            else ""
        ),
        idempotent=False,
    )

    async def refer(
        ctx: Context,
        job_id: str,
        candidate_name: str | None,
        candidate_mobile: str | None,
        relationship: Relationship | None,
        relationship_note: str | None,
        endorsement: str | None,
        idempotency_key: str | None,
        profile_url: str | None = None,
    ) -> Referred:
        async with _tool(ctx, deps, "refer_candidate") as call:
            principal = call.principal
            name = contacts.normalize_name((candidate_name or "").strip())
            if not name:
                raise ToolError("validation-error", "the person's name is required")
            if not (candidate_mobile or "").strip():
                return call.answer(
                    cast(Referred, await _link_to_send(deps, call, job_id, profile_url))
                )
            if relationship is None:
                raise ToolError(
                    "relationship-required", "Declare your relationship with this person"
                )
            mobile_in = cast(str, candidate_mobile).strip()
            cache_key = f"mcp-refer:{principal.sub}:{idempotency_key}" if idempotency_key else None
            if cache_key and (done := await _kv(deps).get_json(cache_key)) is not None:
                return call.answer(cast(Referred, done))

            def referral(note: str | None, words: str | None, job: str) -> DirectReferralIn:
                try:
                    return DirectReferralIn(
                        job_id=job,
                        candidate=CandidateIn(name=name, mobile=mobile_in),
                        relationship=relationship,
                        relationship_note=note,
                        endorsement=words,
                    )
                except ValueError as exc:
                    raise ToolError("validation-error", str(exc)[:200]) from exc

            referral(relationship_note, endorsement, job_id)
            mobile = contacts.normalize_mobile(mobile_in)
            if mobile is None:
                raise ToolError("validation-error", "candidate_mobile is not a phone number")
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                job_id = await _job_id(session, job_id)
                job = await session.get(ReferableJob, job_id)
                if job is None:
                    raise ToolError("job-not-referable", "This job is not open for referral")
                proposal = None
                if principal.agent is not None:
                    member = await _member(session, deps, principal)
                    remaining = await me.direct_remaining(session, _counters(deps), member)
                    proposal = Proposal(
                        fixed={
                            "job_id": job_id,
                            "candidate_name": name,
                            "candidate_mobile": mobile,
                            "relationship": relationship,
                            "idempotency_key": idempotency_key,
                        },
                        # the card names the candidate by initials and a masked number only: Core
                        # shows it to owners and admins too, and the fingerprint binds the rest
                        shown={
                            "candidate_name": contacts.initials(name),
                            "candidate_mobile": contacts.mask_mobile(mobile),
                        },
                        editable={
                            "relationship_note": relationship_note,
                            "endorsement": endorsement,
                        },
                        title=f"معرفی {contacts.initials(name)} برای «{job.title}»",
                        summary=_referral_card(
                            contacts.initials(name),
                            contacts.mask_mobile(mobile),
                            relationship,
                            job.title,
                            remaining,
                        ),
                    )
            cleared = await gate(
                deps,
                principal,
                authority=Authority.OUTWARD,
                action=REFER,
                proposal=proposal,
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(Referred, cleared))
            data = referral(
                cleared.edits.get("relationship_note", relationship_note),
                cleared.edits.get("endorsement", endorsement),
                job_id,
            )
            facts = {"job_id": job_id, "relationship": relationship}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    member = await _member(session, deps, principal)
                    out = await intake.direct_referral(
                        session,
                        deps.platform,
                        _counters(deps),
                        member,
                        data,
                        mode="mcp",
                        actor_id=principal.sub,
                        agent=principal.agent,
                        run_id=principal.run_id,
                    )
            except (Problem, ToolError) as exc:
                await settle(
                    deps,
                    principal,
                    authority=Authority.OUTWARD,
                    action=REFER,
                    clearance=cleared,
                    ok=False,
                    input=facts,
                    output={"error": getattr(exc, "slug", "error")},
                )
                if isinstance(exc, Problem):
                    raise ToolError(exc.slug, exc.title) from exc
                raise
            result: Referred = {
                "status": "invited",
                "referral_id": out.id,
                "invite_expires_at": str(out.invite["expires_at"]),
                "daily_direct_remaining": out.daily_direct_remaining,
            }
            await settle(
                deps,
                principal,
                authority=Authority.OUTWARD,
                action=REFER,
                clearance=cleared,
                ok=True,
                input=facts,
                output={"status": "invited", "referral_id": out.id},
            )
            if cache_key:
                await _kv(deps).set_json(cache_key, dict(result), 24 * 3600)
            return call.answer(result)

    if get_settings().companion_tools:

        @server.tool(**refer_meta)
        async def refer_candidate(
            ctx: Context,
            job_id: str,
            candidate_name: str | None = None,
            candidate_mobile: str | None = None,
            relationship: Relationship | None = None,
            relationship_note: Annotated[str | None, Field(max_length=200)] = None,
            endorsement: Annotated[
                str | None, Field(max_length=1000, description="For HR only, never the candidate")
            ] = None,
            idempotency_key: Annotated[str | None, Field(max_length=200)] = None,
            name: str | None = None,
            phone: str | None = None,
            email: str | None = None,
            profile_url: str | None = None,
            note: str | None = None,
        ) -> Referred:
            return await refer(
                ctx,
                job_id,
                candidate_name or name,
                candidate_mobile or phone,
                relationship,
                relationship_note,
                endorsement or note,
                idempotency_key,
                profile_url,
            )

    else:

        @server.tool(**refer_meta)
        async def refer_candidate(  # type: ignore[misc]
            ctx: Context,
            job_id: Annotated[str, Field(description="A referable job (list_referable_jobs)")],
            candidate_name: Annotated[str, Field(min_length=2, max_length=80)],
            candidate_mobile: Annotated[
                str, Field(min_length=6, max_length=32, description="Any Iranian format")
            ],
            relationship: Relationship,
            relationship_note: Annotated[str | None, Field(max_length=200)] = None,
            endorsement: Annotated[
                str | None, Field(max_length=1000, description="For HR only, never the candidate")
            ] = None,
            idempotency_key: Annotated[
                str | None,
                Field(max_length=200, description="The same key returns the same result"),
            ] = None,
        ) -> Referred:
            return await refer(
                ctx,
                job_id,
                candidate_name,
                candidate_mobile,
                relationship,
                relationship_note,
                endorsement,
                idempotency_key,
            )

    @server.tool(
        **_tool_meta(
            "get_my_referrals",
            "My referrals",
            "The user's own referrals with their coarse status and reward. Never résumés, "
            "contacts, offers or rejection reasons; `hidden` when the candidate did not allow "
            "updates.",
            idempotent=True,
        )
    )
    async def get_my_referrals(
        ctx: Context,
        status: Literal[
            "pending_candidate", "received", "in_review", "interviewing", "hired", "closed"
        ]
        | None = None,
        job_id: str | None = None,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> MyReferrals:
        async with _tool(ctx, deps, "get_my_referrals") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                try:
                    rows, next_cursor = await me.my_referrals(
                        session,
                        member,
                        coarse=status,
                        job_id=job_id,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            answer: MyReferrals = {
                "items": [
                    {
                        "referral_id": r.id,
                        "job_title": r.job.title,
                        "candidate_display_name": r.candidate_display_name,
                        "coarse_status": r.coarse_status,
                        "reward": _reward(r.reward),
                        "points": r.points,
                        "referred_at": r.referred_at.isoformat(),
                    }
                    for r in rows
                ],
                "next_cursor": next_cursor,
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "get_share_link",
            "My share link",
            "The user's personal short link, cards, QR code and a ready Persian text for a job. "
            "Asking again returns the same link. It sends nothing to anyone. job_id is Moaref's "
            "job id or the id of the same job in Kadr, Core or Fori. With channel (bale, "
            "telegram, whatsapp, linkedin, instagram, sms, email, copy, qr, story) the url and "
            "the text are ready to send there and clicks are counted for that channel. An agent "
            "may get pending_approval.",
            idempotent=True,
        )
    )
    async def get_share_link(
        ctx: Context,
        job_id: str,
        campaign_id: str | None = None,
        show_name: bool | None = None,
        channel: str | None = None,
    ) -> ShareLinkAnswer:
        async with _tool(ctx, deps, "get_share_link") as call:
            principal = call.principal
            if channel is not None and channel not in link_rules.SHARE_CHANNELS:
                raise ToolError(
                    "validation-error",
                    f"channel is one of {', '.join(link_rules.SHARE_CHANNELS)}",
                )
            asked = {"job_id": job_id, "campaign_id": campaign_id, "show_name": show_name}
            cleared = await gate(
                deps,
                principal,
                authority=Authority.WRITE,
                action=SHARE,
                proposal=Proposal(
                    fixed={**asked, "channel": channel},
                    title="لینک معرفی شخصی برای یک آگهی",
                    summary={
                        "fa": "یک دستیار می‌خواهد لینک معرفی شخصی شما را برای این آگهی بسازد. "
                        "چیزی برای کسی فرستاده نمی‌شود.",
                        "en": "An assistant wants to make your personal referral link for this "
                        "job. Nothing is sent to anyone.",
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(ShareLinkAnswer, cleared))
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    member = await _member(session, deps, principal)
                    job_id = await _job_id(session, job_id)
                    link, job, _ = await me.get_or_create_link(
                        session,
                        deps.platform,
                        member,
                        ShareLinkIn(job_id=job_id, campaign_id=campaign_id, show_name=show_name),
                    )
                    out = await me.link_out(session, deps.platform, link, job)
            except Problem as exc:
                raise ToolError(exc.slug, exc.title) from exc
            result = cast(ShareLinkAnswer, {"status": "ready", **_ready(out, channel)})
            await settle(
                deps,
                principal,
                authority=Authority.WRITE,
                action=SHARE,
                clearance=cleared,
                ok=True,
                input={"job_id": job_id},
                output={"link_id": out.id},
            )
            return call.answer(result)

    @server.tool(
        **_tool_meta(
            "list_referrals",
            "Referrals to review",
            "Confirmed referrals for HR (recruiter and above): status, flags and days waiting — "
            "never names, contacts, résumés or endorsements. Decisions happen in moaref-web.",
            idempotent=True,
        )
    )
    async def list_referrals(
        ctx: Context,
        status: list[str] | None = None,
        job_id: str | None = None,
        waiting_more_than_days: int | None = None,
        sync_state: Literal["board", "pending", "delivered", "failed"] | None = None,
        flags: list[Literal["conflict", "duplicate_suggested", "relationship_flagged"]]
        | None = None,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> HrReferrals:
        async with _tool(ctx, deps, "list_referrals", RECRUITER_RELATIONS) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                if status and not set(status).issubset(rules.VISIBLE_TO_HR):
                    raise ToolError("validation-error", "Select a confirmed referral status")
                filters: dict[str, Any] = {
                    "status": status,
                    "sync_state": sync_state,
                    "job_id": job_id,
                    "waiting_more_than_days": waiting_more_than_days,
                }
                stmt = review.filtered(
                    select(Referral).where(Referral.confirmed_at.is_not(None)),
                    str(principal.org_id),
                    filters,
                )
                wanted = set(flags or [])
                if "duplicate_suggested" in wanted:
                    stmt = stmt.where(Referral.duplicate_state == "suggested")
                if "relationship_flagged" in wanted:
                    stmt = stmt.where(Referral.relationship["candidate_flagged"].astext == "true")
                if "conflict" in wanted:
                    stmt = stmt.where(
                        Referral.flags.contains(["family"])
                        | Referral.flags.contains(["hiring_manager"])
                        | Referral.flags.contains(["same_team"])
                    )
                total = await total_of(session, stmt)
                rows, next_cursor = await paginate(
                    session,
                    stmt,
                    created_at=Referral.created_at,
                    id_=Referral.id,
                    limit=max(1, min(limit, 50)),
                    cursor=cursor,
                )
                titles = {
                    j.id: j.title
                    for j in (
                        await session.scalars(
                            select(ReferableJob).where(
                                ReferableJob.id.in_({r.job_id for r in rows})
                            )
                        )
                    ).all()
                }
            web = get_settings().web_origin
            answer: HrReferrals = {
                "total": total,
                "items": [
                    {
                        "referral_id": r.id,
                        "job_title": titles.get(r.job_id),
                        "status": r.status,
                        "days_in_status": max((now() - r.status_changed_at).days, 0),
                        "relationship_kind": (r.relationship or {}).get("kind"),
                        "flags": list(r.flags),
                        "duplicate_state": r.duplicate_state,
                        "sync_state": (r.ats or {}).get("state"),
                        "web_url": f"{web}/referrals/{r.id}",
                    }
                    for r in rows
                ],
                "next_cursor": next_cursor,
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "get_my_rewards",
            "My rewards",
            "The user's own rewards with status, amount and the day each becomes payable, "
            "their points and totals by status. Never anything about the candidate beyond the "
            "job title.",
            idempotent=True,
        )
    )
    async def get_my_rewards(ctx: Context) -> MyRewardsOut:
        async with _tool(ctx, deps, "get_my_rewards") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                return await me.my_rewards(session, member)

    @server.tool(
        **_tool_meta(
            "get_leaderboard",
            "Leaderboard",
            "The points leaderboard of members who chose to appear on it, for this month, "
            "this quarter or all time, with the user's own rank. Points only.",
            idempotent=True,
        )
    )
    async def get_leaderboard(
        ctx: Context, period: Literal["month", "quarter", "all"] = "month"
    ) -> LeaderboardOut:
        async with _tool(ctx, deps, "get_leaderboard") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                return await me.leaderboard(session, member, period)

    @server.tool(
        **_tool_meta(
            "get_referral_timeline",
            "Referral timeline",
            "One of the user's own referrals step by step: when it was sent, confirmed and "
            "moved, its coarse status and its reward, and whether it can still be cancelled "
            "or appealed. Never the résumé, the contact, the offer or a rejection reason.",
            idempotent=True,
        )
    )
    async def get_referral_timeline(ctx: Context, referral_id: str) -> ReferralTimeline:
        async with _tool(ctx, deps, "get_referral_timeline") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                try:
                    referral = await me.own_referral(session, member, referral_id)
                    out = await me.my_referral(session, referral, with_timeline=True)
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            answer: ReferralTimeline = {
                "referral_id": out.id,
                "job_title": out.job.title,
                "candidate_display_name": out.candidate_display_name,
                "mode": out.mode,
                "coarse_status": out.coarse_status,
                "needs_relationship": out.needs_relationship,
                "reward": _reward(out.reward),
                "points": out.points,
                "referred_at": out.referred_at.isoformat(),
                "timeline": [
                    {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in step.items()}
                    for step in out.timeline
                ],
                "can_cancel": out.can_cancel,
                "can_appeal": out.can_appeal,
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "list_my_share_links",
            "My share links",
            "The user's personal links for the jobs they shared, with the clicks, form "
            "starts and referrals each brought. Revoked links are marked.",
            idempotent=True,
        )
    )
    async def list_my_share_links(
        ctx: Context, limit: Limit = 20, rows_from: RowsFrom = 1
    ) -> MyShareLinks:
        async with _tool(ctx, deps, "list_my_share_links") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                links = (
                    await session.scalars(
                        select(ShareLink)
                        .where(ShareLink.member_id == member.id)
                        .order_by(ShareLink.created_at.desc())
                    )
                ).all()
                view = Rows(rows_from, max(1, min(limit, 50)))
                items: list[MyShareLink] = []
                for link in view.cut("items", list(links)):
                    job = await session.get(ReferableJob, link.job_id)
                    if job is None:
                        continue
                    out = await me.link_out(session, deps.platform, link, job, with_stats=True)
                    items.append(
                        {
                            "link_id": out.id,
                            "job_id": out.job_id,
                            "job_title": out.job_title,
                            "url": out.url,
                            "campaign_id": out.campaign_id,
                            "revoked": out.revoked_at is not None,
                            "created_at": out.created_at.isoformat(),
                            "stats": out.stats.model_dump(mode="json") if out.stats else None,
                        }
                    )
            answer: MyShareLinks = {
                "items": items,
                "rows_shown": view.seen.get("items"),
                "more": view.told().get("more"),
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "list_campaigns",
            "Campaigns",
            "Referral campaigns: the jobs they cover, the multiplier or bonus, the dates and "
            "the status. Members see the active ones; HR sees scheduled and ended ones too.",
            idempotent=True,
        )
    )
    async def list_campaigns(
        ctx: Context, program_id: str | None = None, limit: Limit = 20, cursor: str | None = None
    ) -> Campaigns:
        async with _tool(ctx, deps, "list_campaigns", _held_by("org:hr", "employee")) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, "org:hr", "employee")
                stmt = select(Campaign)
                if program_id:
                    stmt = stmt.where(Campaign.program_id == program_id)
                if not actor.is_hr:
                    stmt = stmt.where(campaigns.active_window())
                try:
                    rows, next_cursor = await paginate(
                        session,
                        stmt,
                        created_at=Campaign.created_at,
                        id_=Campaign.id,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
                items = [_campaign(await campaigns.campaign_out(session, c)) for c in rows]
            answer: Campaigns = {"items": items, "next_cursor": next_cursor}
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "list_programs",
            "Programs",
            "The company's referral programs: status, who may refer, how long a referrer "
            "keeps the credit, whether direct referrals and the leaderboard are on, the terms "
            "version and how many jobs are open in each. create_campaign takes a program id.",
            idempotent=True,
        )
    )
    async def list_programs(
        ctx: Context,
        status: Literal["draft", "active", "paused", "archived"] | None = None,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> Programs:
        levels = ("org:hr", "org:recruiter", "employee")
        async with _tool(ctx, deps, "list_programs", _held_by(*levels)) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, *levels)
                stmt = select(Program)
                if status:
                    stmt = stmt.where(Program.status == status)
                try:
                    rows, next_cursor = await paginate(
                        session,
                        stmt,
                        created_at=Program.created_at,
                        id_=Program.id,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
                if not (actor.is_hr or actor.is_recruiter):
                    rows = [
                        p for p in rows if actor.member is not None and in_scope(p, actor.member)
                    ]
                items: list[ProgramItem] = []
                for row in rows:
                    out = await programs.program_out(session, row)
                    items.append(
                        {
                            "program_id": out.id,
                            "name": out.name,
                            "status": out.status,
                            "ownership_days": out.ownership_days,
                            "direct_referral_enabled": out.direct_referral_enabled,
                            "leaderboard_enabled": out.leaderboard_enabled,
                            "terms_version": out.terms_version,
                            "valid_from": out.valid_from.isoformat() if out.valid_from else None,
                            "valid_to": out.valid_to.isoformat() if out.valid_to else None,
                            "open_jobs": out.open_jobs,
                        }
                    )
            listed: Programs = {"items": items, "next_cursor": next_cursor}
            return call.answer(listed)

    @server.tool(
        **_tool_meta(
            "get_referral_report",
            "Referral report",
            "One of the referral reports. name: overview (referrals, hires, participation, "
            "share of hires, cost), funnel (clicks to hires), members (participation by "
            "department; groups under ten are hidden), rewards (by status, cost per hire), "
            "campaigns (each against its eight weeks before) or channels (clicks, referrals "
            "and hires per share channel). Recruiters get the first three, without reward "
            "money; the rest is for HR. Dates are YYYY-MM-DD; the default is the last 90 days.",
            idempotent=True,
        )
    )
    async def get_referral_report(
        ctx: Context,
        name: Literal["overview", "funnel", "members", "rewards", "campaigns", "channels"] = (
            "overview"
        ),
        from_date: str | None = None,
        to_date: str | None = None,
        program_id: str | None = None,
        department: str | None = None,
        job_id: str | None = None,
        rows_from: RowsFrom = 1,
    ) -> dict[str, Any]:
        levels = REPORTS[name]
        async with _tool(ctx, deps, "get_referral_report", _held_by(*levels)) as call:
            principal = call.principal
            start, end = reports.window(_a_day(from_date, "from_date"), _a_day(to_date, "to_date"))
            if end <= start:
                raise ToolError("validation-error", "to_date must be after from_date")
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, *levels)
                if name == "overview":
                    overview = await reports.overview(
                        session,
                        start=start,
                        end=end,
                        program_id=program_id,
                        department=department,
                    )
                    if not actor.is_hr:
                        overview.reward_cost = overview.reward_cost.model_copy(update={"amount": 0})
                        overview.cost_per_hire = None
                    data = overview.model_dump(mode="json")
                elif name == "funnel":
                    data = (
                        await reports.funnel(
                            session, start=start, end=end, program_id=program_id, job_id=job_id
                        )
                    ).model_dump(mode="json")
                elif name == "members":
                    data = (await reports.members_report(session, start=start, end=end)).model_dump(
                        mode="json"
                    )
                elif name == "rewards":
                    data = (await reports.rewards_report(session, start=start, end=end)).model_dump(
                        mode="json"
                    )
                elif name == "channels":
                    data = (
                        await reports.channels_report(session, start=start, end=end)
                    ).model_dump(mode="json")
                else:
                    rows = (
                        await session.scalars(
                            select(Campaign)
                            .where(Campaign.status.in_(("active", "ended")))
                            .order_by(Campaign.starts_at.desc())
                        )
                    ).all()
                    view = Rows(rows_from, 50)
                    data = {
                        "items": [
                            {
                                "campaign": _campaign(await campaigns.campaign_out(session, c)),
                                "stats": (await campaigns.stats(session, c)).model_dump(
                                    mode="json"
                                ),
                            }
                            for c in view.cut("items", list(rows))
                        ],
                        **view.told(),
                    }
            return {"name": name, "from": start.isoformat(), "to": end.isoformat(), **data}

    @server.tool(
        **_tool_meta(
            "list_rewards",
            "Rewards",
            "Rewards for HR and reward approvers: status (pending_probation, eligible, "
            "approved, rejected, exported, paid, void), amount, the job, the day each becomes "
            "payable, a hold with its reason (an open appeal, an unreviewed conflict, a missing "
            "or flagged relationship) and what needs attention. Approving, rejecting and payroll "
            "export have no tool: they need a person in moaref-web.",
            idempotent=True,
        )
    )
    async def list_rewards(
        ctx: Context,
        status: str | None = None,
        due_before: str | None = None,
        on_hold: bool | None = None,
        program_id: str | None = None,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> Rewards:
        levels = ("org:hr", "org:approver")
        async with _tool(ctx, deps, "list_rewards", _held_by(*levels)) as call:
            principal = call.principal
            if status is not None and status not in REWARD_STATUSES:
                raise ToolError("validation-error", "Unknown reward status")
            due = _a_day(due_before, "due_before")
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                await _actor(session, deps, principal, *levels)
                stmt = select(Reward)
                if status:
                    stmt = stmt.where(Reward.status == status)
                if due:
                    stmt = stmt.where(Reward.eligible_at <= due)
                if program_id:
                    stmt = stmt.where(Reward.program_id == program_id)
                if on_hold is not None:
                    active = Reward.hold["active"].astext == "true"
                    stmt = stmt.where(active if on_hold else ~active | Reward.hold.is_(None))
                try:
                    rows, next_cursor = await paginate(
                        session,
                        stmt,
                        created_at=Reward.created_at,
                        id_=Reward.id,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
                titles: dict[str, str | None] = {}
                for reward in rows:
                    referral = await session.get(Referral, reward.referral_id)
                    job = await session.get(ReferableJob, referral.job_id) if referral else None
                    titles[reward.id] = job.title if job else None
            web = get_settings().web_origin
            answer: Rewards = {
                "items": [
                    {
                        "reward_id": r.id,
                        "status": r.status,
                        "amount": _said(r.amount_irr),
                        "job_title": titles.get(r.id),
                        "referral_id": r.referral_id,
                        "member_id": r.member_id,
                        "hire_date": r.hire_date.isoformat(),
                        "eligible_at": r.eligible_at.isoformat(),
                        "employment_confirmed": r.employment_confirmed_at is not None,
                        "on_hold": rewards.hold_active(r),
                        "hold_reason": (
                            (r.hold or {}).get("kind") if rewards.hold_active(r) else None
                        ),
                        "attention": r.attention,
                        "web_url": f"{web}/rewards/{r.id}",
                    }
                    for r in rows
                ],
                "next_cursor": next_cursor,
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "list_appeals",
            "Appeals",
            "Appeals referrers raised about a credit or a reward decision, with their status "
            "(open, upheld, dismissed). HR only; deciding one needs a person in moaref-web.",
            idempotent=True,
        )
    )
    async def list_appeals(
        ctx: Context,
        status: Literal["open", "upheld", "dismissed"] | None = None,
        limit: Limit = 20,
        cursor: str | None = None,
    ) -> Appeals:
        async with _tool(ctx, deps, "list_appeals", _held_by("org:hr")) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                await _actor(session, deps, principal, "org:hr")
                stmt = select(Appeal)
                if status:
                    stmt = stmt.where(Appeal.status == status)
                try:
                    rows, next_cursor = await paginate(
                        session,
                        stmt,
                        created_at=Appeal.created_at,
                        id_=Appeal.id,
                        limit=max(1, min(limit, 50)),
                        cursor=cursor,
                    )
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            web = get_settings().web_origin
            answer: Appeals = {
                "items": [
                    {
                        "appeal_id": a.id,
                        "subject": a.subject,
                        "status": a.status,
                        "referral_id": a.referral_id,
                        "reward_id": a.reward_id,
                        "member_id": a.member_id,
                        "waiting_days": max((now() - a.created_at).days, 0),
                        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
                        "web_url": f"{web}/appeals",
                    }
                    for a in rows
                ],
                "next_cursor": next_cursor,
            }
            return call.answer(answer)

    @server.tool(
        **_tool_meta(
            "get_sync_health",
            "Sync health",
            "Where confirmed referrals are delivered (Kadr, another ATS, email) and whether "
            "each destination is healthy: the last success, the last error and how many "
            "deliveries wait. health is unknown, healthy, degraded or failing. For admins and "
            "HR. Never a secret.",
            idempotent=True,
        )
    )
    async def get_sync_health(ctx: Context) -> SyncHealth:
        levels = ("org:admin", "org:hr")
        async with _tool(ctx, deps, "get_sync_health", _held_by(*levels)) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                await _actor(session, deps, principal, *levels)
                rows = (
                    await session.scalars(select(AtsConnection).order_by(AtsConnection.created_at))
                ).all()
                items: list[Destination] = [
                    {
                        "connection_id": c.id,
                        "name": c.name,
                        "kind": c.kind,
                        "health": c.health,
                        "last_success_at": (
                            c.last_success_at.isoformat() if c.last_success_at else None
                        ),
                        "last_error": c.last_error,
                        "pending_deliveries": await sync.pending_count(session, c.id),
                    }
                    for c in rows
                ]
            health: SyncHealth = {
                "items": items,
                "failing": [i["name"] for i in items if i["health"] == "failing"],
            }
            return call.answer(health)

    @server.tool(
        **_tool_meta(
            "get_reward_forecast",
            "Reward forecast",
            "Reward money in time, by Jalali month, for HR and reward approvers: what was paid "
            "in the last months, what probation ending in each coming month makes payable "
            "(expected) and how much of it a hold stops (on_hold), and the pipeline owed now "
            "(eligible, approved, exported). overdue is probation that ended without anyone "
            "confirming employment. Every figure is a reward that exists; nothing is estimated. "
            "months_ahead is 1 to 12 (default 6), months_back 0 to 12 (default 3).",
            idempotent=True,
        )
    )
    async def get_reward_forecast(
        ctx: Context,
        months_ahead: int = 6,
        months_back: int = 3,
        program_id: str | None = None,
    ) -> RewardForecastAnswer:
        levels = ("org:hr", "org:approver")
        async with _tool(ctx, deps, "get_reward_forecast", _held_by(*levels)) as call:
            principal = call.principal
            if not 1 <= months_ahead <= forecast.MAX_AHEAD:
                raise ToolError("validation-error", f"months_ahead is 1 to {forecast.MAX_AHEAD}")
            if not 0 <= months_back <= forecast.MAX_BACK:
                raise ToolError("validation-error", f"months_back is 0 to {forecast.MAX_BACK}")
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                await _actor(session, deps, principal, *levels)
                data = await forecast.build(
                    session, ahead=months_ahead, back=months_back, program_id=program_id
                )
            return RewardForecastAnswer(
                **data.model_dump(), web_url=f"{get_settings().web_origin}/rewards/forecast"
            )

    @server.tool(
        **_tool_meta(
            "cancel_my_referral",
            "Cancel my referral",
            "Cancel one of the user's own direct referrals before the candidate confirms it. "
            "The candidate's data is erased at once. A confirmed referral cannot be cancelled "
            "here: the candidate withdraws it themselves. An agent may get pending_approval.",
            idempotent=False,
        )
    )
    async def cancel_my_referral(ctx: Context, referral_id: str) -> Cancelled:
        async with _tool(ctx, deps, "cancel_my_referral") as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                member = await _member(session, deps, principal)
                try:
                    await me.own_referral(session, member, referral_id)
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            cleared = await gate(
                deps,
                principal,
                authority=Authority.WRITE,
                action=CANCEL,
                proposal=Proposal(
                    fixed={"referral_id": referral_id},
                    title="لغو یکی از معرفی‌های شما",
                    summary={
                        "fa": "یک دستیار می‌خواهد یکی از معرفی‌های شما را پیش از تأیید کاندید "
                        "لغو کند؛ اطلاعات کاندید همان لحظه پاک می‌شود.",
                        "en": "An assistant wants to cancel one of your referrals before the "
                        "candidate confirms it; the candidate's details are erased at once.",
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(Cancelled, cleared))
            facts = {"referral_id": referral_id}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    member = await _member(session, deps, principal)
                    referral = await me.own_referral(session, member, referral_id, lock=True)
                    await intake.cancel_direct(session, member, referral)
                    out = await me.my_referral(session, referral, with_timeline=False)
            except Problem as exc:
                await _failed(deps, principal, Authority.WRITE, CANCEL, cleared, facts, exc)
                raise ToolError(exc.slug, exc.title) from exc
            result: Cancelled = {
                "status": "cancelled",
                "referral_id": out.id,
                "coarse_status": out.coarse_status,
                "cancelled": True,
            }
            await settle(
                deps,
                principal,
                authority=Authority.WRITE,
                action=CANCEL,
                clearance=cleared,
                ok=True,
                input=facts,
                output={"referral_id": out.id},
            )
            return call.answer(result)

    @server.tool(
        **_tool_meta(
            "add_referral_note",
            "Note on a referral",
            "Add an internal HR note to a referral (stored encrypted, never shown to the "
            "referrer or the candidate). For recruiters and above. An agent may get "
            "pending_approval; the person may edit the note before approving.",
            idempotent=False,
        )
    )
    async def add_referral_note(ctx: Context, referral_id: str, body: str) -> NoteAdded:
        async with _tool(ctx, deps, "add_referral_note", RECRUITER_RELATIONS) as call:
            principal = call.principal
            text = body.strip()
            if not 1 <= len(text) <= 2000:
                raise ToolError("validation-error", "A note is 1 to 2000 characters")
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, "org:recruiter")
                try:
                    referral = await get_or_404(session, Referral, referral_id)
                    await review.ensure_visible(session, actor, referral)
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            cleared = await gate(
                deps,
                principal,
                authority=Authority.WRITE,
                action=NOTE,
                proposal=Proposal(
                    fixed={"referral_id": referral_id},
                    editable={"body": text},
                    title="یادداشت داخلی برای یک معرفی",
                    summary={
                        "fa": "یک دستیار می‌خواهد یک یادداشت داخلی منابع انسانی به یک معرفی "
                        "اضافه کند. معرف و کاندید آن را نمی‌بینند.",
                        "en": "An assistant wants to add an internal HR note to a referral. The "
                        "referrer and the candidate never see it.",
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(NoteAdded, cleared))
            text = str(cleared.edits.get("body", text)).strip()[:2000] or text
            facts = {"referral_id": referral_id}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    actor = await _actor(session, deps, principal, "org:recruiter")
                    referral = await get_or_404(session, Referral, referral_id)
                    await review.ensure_visible(session, actor, referral)
                    note = await review.add_note(session, actor, referral, text)
            except Problem as exc:
                await _failed(deps, principal, Authority.WRITE, NOTE, cleared, facts, exc)
                raise ToolError(exc.slug, exc.title) from exc
            await settle(
                deps,
                principal,
                authority=Authority.WRITE,
                action=NOTE,
                clearance=cleared,
                ok=True,
                input=facts,
                output={"note_id": note.id},
            )
            added: NoteAdded = {
                "status": "added",
                "note_id": note.id,
                "referral_id": referral_id,
                "created_at": note.created_at.isoformat(),
            }
            return call.answer(added)

    @server.tool(
        **_tool_meta(
            "assign_reviewer",
            "Assign a reviewer",
            "Set who reviews a referral: a user id, or nothing to clear it. For recruiters "
            "and above. The decision on the referral stays with that person. An agent may get "
            "pending_approval.",
            idempotent=True,
        )
    )
    async def assign_reviewer(
        ctx: Context, referral_id: str, user_id: str | None = None
    ) -> ReviewerAssigned:
        async with _tool(ctx, deps, "assign_reviewer", RECRUITER_RELATIONS) as call:
            principal = call.principal
            reviewer = (user_id or "").strip()[:80] or None
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, "org:recruiter")
                try:
                    referral = await get_or_404(session, Referral, referral_id)
                    await review.ensure_visible(session, actor, referral)
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
            cleared = await gate(
                deps,
                principal,
                authority=Authority.WRITE,
                action=ASSIGN,
                proposal=Proposal(
                    fixed={"referral_id": referral_id, "user_id": reviewer},
                    title="تعیین بررسی‌کننده‌ی یک معرفی",
                    summary={
                        "fa": "یک دستیار می‌خواهد بررسی‌کننده‌ی یک معرفی را عوض کند. "
                        "تصمیم درباره‌ی معرفی همچنان با خود بررسی‌کننده است.",
                        "en": "An assistant wants to change who reviews a referral. The decision "
                        "stays with the reviewer.",
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(ReviewerAssigned, cleared))
            facts = {"referral_id": referral_id}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    actor = await _actor(session, deps, principal, "org:recruiter")
                    referral = await get_or_404(session, Referral, referral_id, lock=True)
                    await review.ensure_visible(session, actor, referral)
                    await review.assign(session, actor, referral, reviewer)
            except Problem as exc:
                await _failed(deps, principal, Authority.WRITE, ASSIGN, cleared, facts, exc)
                raise ToolError(exc.slug, exc.title) from exc
            await settle(
                deps,
                principal,
                authority=Authority.WRITE,
                action=ASSIGN,
                clearance=cleared,
                ok=True,
                input=facts,
                output=facts,
            )
            assigned: ReviewerAssigned = {
                "status": "assigned",
                "referral_id": referral_id,
                "reviewer_user_id": reviewer,
            }
            return call.answer(assigned)

    @server.tool(
        **_tool_meta(
            "create_campaign",
            "Create a campaign",
            "Create a referral campaign for some jobs of a program: either a multiplier (1 "
            "to 5) or a bonus on top of the normal reward, between two moments. bonus_toman is "
            "for each hire in whole toman (5 million toman is 5000000); the answer repeats it "
            "in words: tell the person those words. "
            "Nobody is told until announce_campaign. Overlapping campaigns never stack. HR "
            "only. An agent may get pending_approval.",
            idempotent=False,
        )
    )
    async def create_campaign(
        ctx: Context,
        program_id: str,
        name: str,
        job_ids: list[str],
        starts_at: str,
        ends_at: str,
        multiplier: float | None = None,
        bonus_toman: Annotated[
            money.Toman | None,
            Field(description="Extra for each hire in whole toman: 5 million toman is 5000000."),
        ] = None,
        bonus_irr: SkipJsonSchema[int | None] = None,
        announcement: str | None = None,
    ) -> CampaignCreated:
        async with _tool(ctx, deps, "create_campaign", _held_by("org:hr")) as call:
            principal = call.principal
            try:
                bonus_irr = money.bonus_rials(bonus_toman, bonus_irr)
                if bonus_irr is not None:
                    limits = {"reward": get_settings().reward_limits_toman}
                    money.ensure_plausible(bonus_irr // money.RIALS, "reward", limits)
            except money.ImplausiblePayError as exc:
                raise ToolError("validation-error", str(exc)) from exc
            try:
                data = CampaignIn.model_validate(
                    {
                        "program_id": program_id,
                        "name": name,
                        "job_ids": job_ids,
                        "starts_at": starts_at,
                        "ends_at": ends_at,
                        "multiplier": str(multiplier) if multiplier is not None else None,
                        "bonus": {"amount": bonus_irr} if bonus_irr is not None else None,
                        "announcement": announcement,
                    }
                )
            except ValidationError as exc:
                first = exc.errors()[0]
                where = ".".join(str(part) for part in first.get("loc", ())) or "campaign"
                raise ToolError("validation-error", f"{where}: {first.get('msg')}") from exc
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                await _actor(session, deps, principal, "org:hr")
                data.job_ids = [await _job_id(session, job) for job in data.job_ids]
            bonus = money.amount_in_words((bonus_irr or 0) // money.RIALS, "reward")
            times = f"×{data.multiplier}"
            reward = {
                "fa": times if data.multiplier else f"{bonus['fa']}، افزون بر پاداش",
                "en": times if data.multiplier else f"{bonus['en']} on top of the reward",
            }
            cleared = await gate(
                deps,
                principal,
                authority=Authority.WRITE,
                action=CREATE_CAMPAIGN,
                proposal=Proposal(
                    fixed={
                        "program_id": data.program_id,
                        "name": data.name,
                        "job_ids": data.job_ids,
                        "starts_at": starts_at,
                        "ends_at": ends_at,
                        "multiplier": None if data.multiplier is None else str(data.multiplier),
                        "bonus_irr": bonus_irr,
                    },
                    editable={"announcement": announcement},
                    title=f"کمپین معرفی «{data.name}»",
                    summary={
                        "fa": f"یک دستیار می‌خواهد کمپین «{data.name}» ({reward['fa']}) را برای "
                        f"{to_persian_digits(str(len(data.job_ids)))} آگهی بسازد. تا اعلام "
                        "کمپین کسی خبردار نمی‌شود.",
                        "en": f"An assistant wants to create the campaign “{data.name}” "
                        f"({reward['en']}) for {len(data.job_ids)} job(s). Nobody is told until "
                        "it is announced.",
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(CampaignCreated, cleared))
            if "announcement" in cleared.edits:
                data.announcement = cleared.edits["announcement"]
            facts = {"program_id": data.program_id}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    actor = await _actor(session, deps, principal, "org:hr")
                    campaign = await campaigns.create(session, deps.platform, actor, data)
                    out = await campaigns.campaign_out(session, campaign)
            except Problem as exc:
                await _failed(
                    deps, principal, Authority.WRITE, CREATE_CAMPAIGN, cleared, facts, exc
                )
                raise ToolError(exc.slug, exc.title) from exc
            await settle(
                deps,
                principal,
                authority=Authority.WRITE,
                action=CREATE_CAMPAIGN,
                clearance=cleared,
                ok=True,
                input=facts,
                output={"campaign_id": out.id},
            )
            created: CampaignCreated = {"status": "created", "campaign": _campaign(out)}
            return call.answer(created)

    @server.tool(
        **_tool_meta(
            "announce_campaign",
            "Announce a campaign",
            "Tell the members a campaign is on, through the channels the campaign names. "
            "Authority: outward — an agent may get pending_approval instead, with the number "
            "of members who would hear. A campaign is announced at most once in a while; "
            "next_allowed_at says when it may be again. HR only.",
            idempotent=False,
        )
    )
    async def announce_campaign(ctx: Context, campaign_id: str) -> CampaignAnnounced:
        async with _tool(ctx, deps, "announce_campaign", _held_by("org:hr")) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                actor = await _actor(session, deps, principal, "org:hr")
                try:
                    campaign = await get_or_404(session, Campaign, campaign_id)
                    preview = await campaigns.announce(session, actor, campaign, False)
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
                if preview.next_allowed_at is not None:
                    too_soon: CampaignAnnounced = {
                        "status": "too_soon",
                        "recipients": preview.recipients,
                        "next_allowed_at": preview.next_allowed_at.isoformat(),
                    }
                    return call.answer(too_soon)
                heard = to_persian_digits(str(preview.recipients))
                cleared = await gate(
                    deps,
                    principal,
                    authority=Authority.OUTWARD,
                    action=ANNOUNCE,
                    proposal=Proposal(
                        fixed={"campaign_id": campaign.id},
                        title=f"اعلام کمپین «{campaign.name}»",
                        summary={
                            "fa": f"یک دستیار می‌خواهد کمپین «{campaign.name}» را به "
                            f"{heard} عضو اعلام کند.",
                            "en": f"An assistant wants to tell {preview.recipients} members "
                            f"about the campaign “{campaign.name}”.",
                        },
                    ),
                )
            if not isinstance(cleared, Clearance):
                return call.answer(
                    cast(CampaignAnnounced, {**cleared, "recipients": preview.recipients})
                )
            facts = {"campaign_id": campaign_id}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    actor = await _actor(session, deps, principal, "org:hr")
                    campaign = await get_or_404(session, Campaign, campaign_id, lock=True)
                    sent = await campaigns.announce(session, actor, campaign, True)
            except Problem as exc:
                await _failed(deps, principal, Authority.OUTWARD, ANNOUNCE, cleared, facts, exc)
                raise ToolError(exc.slug, exc.title) from exc
            status: Literal["announced", "not_sent"] = "announced" if sent.sent else "not_sent"
            await settle(
                deps,
                principal,
                authority=Authority.OUTWARD,
                action=ANNOUNCE,
                clearance=cleared,
                ok=sent.sent,
                input=facts,
                output={"status": status, "recipients": sent.recipients},
            )
            told: CampaignAnnounced = {
                "status": status,
                "campaign_id": campaign_id,
                "recipients": sent.recipients,
            }
            return call.answer(told)

    @server.tool(
        **_tool_meta(
            "share_job",
            "Share a job",
            "Share a job where people already are, with nothing to copy. channel linkedin "
            "publishes a post on the user's own LinkedIn with their personal link (they must "
            "have connected LinkedIn in Resana); channel telegram or bale has the company's bot "
            "tell the company channel the job is open for referral (HR only). Once a day per "
            "job and channel. An agent may get pending_approval.",
            idempotent=False,
        )
    )
    async def share_job(
        ctx: Context,
        job_id: str,
        channel: Literal["linkedin", "telegram", "bale"],
        text: str | None = None,
    ) -> JobShared:
        company = channel in sharing.COMPANY_CHANNELS
        relations = _held_by("org:hr") if company else ("member",)
        async with _tool(ctx, deps, "share_job", relations) as call:
            principal = call.principal
            async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                try:
                    job = await get_or_404(session, ReferableJob, await _job_id(session, job_id))
                except Problem as exc:
                    raise ToolError(exc.slug, exc.title) from exc
                job_ref, job_title = job.id, job.title
            cleared = await gate(
                deps,
                principal,
                authority=Authority.OUTWARD,
                action=SHARE_JOB,
                proposal=Proposal(
                    fixed={"job_id": job_ref, "channel": channel},
                    editable={"text": text} if not company else {},
                    title=f"اشتراک «{job_title}» در {_CHANNELS_FA[channel]}",
                    summary={
                        "fa": f"یک دستیار می‌خواهد آگهی «{job_title}» را در "
                        f"{_CHANNELS_FA[channel]} "
                        + ("برای همه‌ی اعضای کانال" if company else "با لینک شخصی شما")
                        + " منتشر کند.",
                        "en": f"An assistant wants to post “{job_title}” on "
                        f"{channel.title()} "
                        + ("for the company channel." if company else "with your personal link."),
                    },
                ),
            )
            if not isinstance(cleared, Clearance):
                return call.answer(cast(JobShared, cleared))
            words = cleared.edits.get("text", text)
            facts = {"job_id": job_ref, "channel": channel}
            try:
                async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
                    job = await get_or_404(session, ReferableJob, job_ref)
                    if company:
                        actor = await _actor(session, deps, principal, "org:hr")
                        shared = await sharing.to_company_channel(
                            session,
                            deps.platform,
                            tenant_id=actor.org_id,
                            actor_id=actor.user_id,
                            job=job,
                            provider=channel,
                        )
                    else:
                        member = await _member(session, deps, principal)
                        link, job, _ = await me.get_or_create_link(
                            session, deps.platform, member, ShareLinkIn(job_id=job.id)
                        )
                        shared = await sharing.as_member(
                            session, deps.platform, member, link, job, text=words
                        )
            except Problem as exc:
                await _failed(deps, principal, Authority.OUTWARD, SHARE_JOB, cleared, facts, exc)
                raise ToolError(exc.slug, exc.title) from exc
            await settle(
                deps,
                principal,
                authority=Authority.OUTWARD,
                action=SHARE_JOB,
                clearance=cleared,
                ok=True,
                input=facts,
                output={"status": "shared", **facts},
            )
            return call.answer(cast(JobShared, {"status": "shared", "job_id": job_ref, **shared}))


_CHANNELS_FA = {"linkedin": "لینکدین", "telegram": "تلگرام", "bale": "بله"}


async def _failed(
    deps: ToolDeps,
    principal: Principal,
    authority: Authority,
    action: str,
    cleared: Clearance,
    facts: dict[str, Any],
    exc: Problem,
) -> None:
    """The approved call failed: the person's approval says so (Core keeps the outcome)."""
    await settle(
        deps,
        principal,
        authority=authority,
        action=action,
        clearance=cleared,
        ok=False,
        input=facts,
        output={"error": exc.slug},
    )


def _referral_card(
    initials: str, masked: str, relationship: str, job_title: str, remaining: int
) -> dict[str, str]:
    """What the employee reads before approving an agent's referral (product doc §6)."""
    return {
        "fa": (
            f"یک دستیار می‌خواهد از طرف شما {initials} ({masked}) را برای «{job_title}» معرفی کند. "
            f"رابطه: {RELATIONSHIPS.get(relationship, relationship)}. "
            "او یک پیامک با لینک دیدن جزئیات، تأیید یا رد معرفی می‌گیرد. "
            "اطلاعات تا تأیید خود کاندید به منابع انسانی نمی‌رسد. "
            f"سهمیه‌ی باقی‌مانده‌ی امروز: {to_persian_digits(str(remaining))}."
        ),
        "en": (
            f"An assistant wants to refer {initials} ({masked}) for “{job_title}” in your name. "
            f"Relationship: {RELATIONSHIPS_EN.get(relationship, relationship)}. "
            "They get one SMS with a link to see the details, confirm or decline. "
            "Nothing reaches HR until the candidate confirms. "
            f"Direct referrals left today: {remaining}."
        ),
    }


def _ready(out: Any, channel: str | None) -> dict[str, Any]:
    """A share link as a tool answers it; with a channel, the address and the text carry it."""
    url = f"{out.url}?s={channel}" if channel else out.url
    return {
        "link_id": out.id,
        "url": url,
        "short_code": out.code,
        "card_urls": out.card_urls,
        "qr_url": out.qr_url,
        "share_text_fa": out.share_text_fa.replace(out.url, url),
        "channel": channel,
        "intent_url": out.share_intents.get(channel) if channel and channel != "copy" else None,
    }


async def _link_to_send(
    deps: ToolDeps, call: _Call, job_id: str, profile_url: str | None
) -> dict[str, Any]:
    """The browser companion found a person with no phone: no invitation by SMS, so the user's own
    link for this job, marked with the place the person was found, to be sent to them there.
    Nothing about the person is kept. Making the link is a ``write``: an agent's call goes by the
    same policy as ``get_share_link``."""
    principal = call.principal
    channel = sharing.channel_of(profile_url)
    async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
        job_id = await _job_id(session, job_id)
    cleared = await gate(
        deps,
        principal,
        authority=Authority.WRITE,
        action=SHARE,
        proposal=Proposal(
            fixed={"job_id": job_id, "campaign_id": None, "show_name": None, "channel": channel},
            title="لینک معرفی شخصی برای یک آگهی",
            summary={
                "fa": "یک دستیار می‌خواهد لینک معرفی شخصی شما را برای این آگهی بسازد. "
                "چیزی برای کسی فرستاده نمی‌شود.",
                "en": "An assistant wants to make your personal referral link for this job. "
                "Nothing is sent to anyone.",
            },
        ),
    )
    if not isinstance(cleared, Clearance):
        return cleared
    try:
        async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
            member = await _member(session, deps, principal)
            link, job, _ = await me.get_or_create_link(
                session, deps.platform, member, ShareLinkIn(job_id=job_id)
            )
            out = await me.link_out(session, deps.platform, link, job)
    except Problem as exc:
        raise ToolError(exc.slug, exc.title) from exc
    await settle(
        deps,
        principal,
        authority=Authority.WRITE,
        action=SHARE,
        clearance=cleared,
        ok=True,
        input={"job_id": job_id},
        output={"link_id": out.id},
    )
    return {"status": "link_to_send", "reason": "no_phone", **_ready(out, channel)}


def _amount(value: object) -> Amount | None:
    if isinstance(value, Money):
        return _said(value.amount, value.currency)
    if isinstance(value, dict) and "amount" in value:
        return _said(int(value["amount"]), str(value.get("currency", "IRR")))
    return None


def _said(amount: int, currency: str = "IRR") -> Amount:
    words = money.amount_in_words(amount // money.RIALS)["fa"]
    return {"in_words": words, "amount": amount, "currency": currency}


def _reward(reward: dict[str, object] | None) -> RewardStatus | None:
    if not reward:
        return None
    status = reward.get("status")
    return {"status": str(status) if status else None, "amount": _amount(reward.get("amount"))}


def _campaign(out: Any) -> CampaignItem:
    return {
        "campaign_id": out.id,
        "program_id": out.program_id,
        "name": out.name,
        "job_ids": out.job_ids,
        "multiplier": out.multiplier,
        "bonus": _amount(out.bonus),
        "starts_at": out.starts_at.isoformat(),
        "ends_at": out.ends_at.isoformat(),
        "status": out.status,
        "announced_at": out.announced_at.isoformat() if out.announced_at else None,
        "overlaps": list(out.overlaps),
    }
