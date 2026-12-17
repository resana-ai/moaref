"""Who may do what (product doc §3 "roles and permissions", §6 "access in the tables").

Levels map to organisation roles and product relations held in Core's authorisation (OpenFGA):

| level          | holds                                                        |
|----------------|--------------------------------------------------------------|
| ``org:admin``  | ``owner``, ``admin``                                         |
| ``org:hr``     | ``org:admin`` + ``moaref_program_admin``                     |
| ``org:recruiter`` | ``org:hr`` + ``recruiter``                                |
| ``org:approver`` | ``moaref_reward_approver`` only — owners must hold it explicitly |
| ``org:manager`` | ``hiring_manager`` (their own jobs only; routes filter)      |
| ``employee``   | an active member of the referral program in this organisation |

Every route declares a scope and the levels it accepts; the resolved :class:`Actor` carries the
roles so handlers can narrow what they return (e.g. a hiring manager sees resumes, not contacts).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.deps import TenantDB
from moaref_api.domain.contacts import normalize_name
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.platform import Platform, get_platform
from moaref_api.security import CurrentPrincipal, Principal
from moaref_api.settings import get_settings

ROLES = (
    "owner",
    "admin",
    "moaref_program_admin",
    "recruiter",
    "moaref_reward_approver",
    "hiring_manager",
    "member",
)
LEVELS: dict[str, frozenset[str]] = {
    "org:admin": frozenset({"owner", "admin"}),
    "org:hr": frozenset({"owner", "admin", "moaref_program_admin"}),
    "org:recruiter": frozenset({"owner", "admin", "moaref_program_admin", "recruiter"}),
    "org:approver": frozenset({"moaref_reward_approver"}),
    "org:manager": frozenset({"hiring_manager"}),
}


@dataclass(slots=True)
class Actor:
    principal: Principal
    roles: frozenset[str]
    member: Member | None = None
    levels: frozenset[str] = field(default_factory=frozenset)

    @property
    def user_id(self) -> str:
        return self.principal.sub

    @property
    def org_id(self) -> str:
        if self.principal.org_id is None:
            raise Problem(400, "org-required", "Organization header required")
        return self.principal.org_id

    def has(self, level: str) -> bool:
        if level == "employee":
            return self.member is not None and self.member.status == "active"
        return bool(self.roles & LEVELS[level])

    @property
    def is_hr(self) -> bool:
        return self.has("org:hr")

    @property
    def is_recruiter(self) -> bool:
        return self.has("org:recruiter")

    @property
    def manager_only(self) -> bool:
        """A hiring manager without a recruiting role: limited to their own jobs and no contacts."""
        return self.has("org:manager") and not self.is_recruiter


async def resolve_roles(
    request: Request, platform: Platform, principal: Principal
) -> frozenset[str]:
    cached: frozenset[str] | None = getattr(request.state, "roles", None)
    if cached is not None:
        return cached
    if principal.org_id is None:
        raise Problem(400, "org-required", "Organization header required")
    held = frozenset(
        [
            role
            for role in ROLES
            if await platform.authz_check(
                subject=principal.subject,
                relation=role,
                object=f"org:{principal.org_id}",
                fresh=request.method not in {"GET", "HEAD", "OPTIONS"},
            )
        ]
    )
    request.state.roles = held
    return held


async def member_of(session: AsyncSession, user_id: str) -> Member | None:
    return await session.scalar(select(Member).where(Member.resana_user_id == user_id))


async def enrol_from_core(
    session: AsyncSession, platform: Platform, principal: Principal
) -> Member | None:
    """On the Resana Hire Stack, someone Core knows as a member of the organisation joins the
    referral program the first time they use it, without an invitation."""
    org_id = principal.org_id
    if not get_settings().org_members_join or org_id is None:
        return None
    if not await platform.authz_check(
        subject=principal.subject, relation="member", object=f"org:{org_id}"
    ):
        return None
    user = await platform.get_user(principal.sub)
    name = normalize_name(user.name or user.email or "") or principal.sub
    member = Member(
        id=new_id("mem"),
        tenant_id=org_id,
        resana_user_id=principal.sub,
        name=name,
        status="active",
        channel_links={},
        channels=[],
        language=user.locale,
        name_search=" ".join(normalize_name(name).casefold().split()),
        joined_at=datetime.now(UTC),
    )
    session.add(member)
    await session.flush()
    await platform.authz_write(
        subject=principal.subject, relation="moaref_referrer", object=f"org:{org_id}"
    )
    audit(
        session,
        tenant_id=org_id,
        actor=principal.sub,
        action="member.join",
        target=member.id,
        agent=principal.agent,
        details={"via": "resana-org"},
    )
    return member


def requires(scope: str, *levels: str, human_only: bool = False) -> Callable[..., Awaitable[Actor]]:
    """Dependency: the token has ``scope`` and the caller holds any of ``levels``."""

    async def dependency(
        request: Request,
        principal: CurrentPrincipal,
        platform: Annotated[Platform, Depends(get_platform)],
        session: TenantDB,
    ) -> Actor:
        if scope not in principal.scopes:
            raise Problem(403, "insufficient-scope", "Missing scope", required_scope=scope)
        if human_only and principal.is_agent:
            raise Problem(403, "requires-human", "Only a person can do this")
        roles = await resolve_roles(request, platform, principal)
        member = await member_of(session, principal.sub) if "employee" in levels else None
        if member is None and "employee" in levels:
            member = await enrol_from_core(session, platform, principal)
        actor = Actor(principal=principal, roles=roles, member=member)
        actor.levels = frozenset(level for level in levels if actor.has(level))
        if not actor.levels:
            if "employee" in levels and member is not None:
                raise Problem(403, "member-inactive", "Your membership is not active")
            raise Problem(403, "forbidden", "Not allowed", required=list(levels))
        return actor

    # the MCP tools that follow this route check the same rule before they ask a person
    dependency.__dict__["rule"] = {"scope": scope, "levels": levels, "human_only": human_only}
    return dependency
