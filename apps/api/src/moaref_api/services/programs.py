"""Programs, reward rules and versioned terms (product doc §3 "program and rules")."""

import difflib
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import money as amounts
from moaref_api.domain import rewards as reward_rules
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import (
    Campaign,
    Program,
    ReferableJob,
    RewardRule,
    TermsAcceptance,
    TermsVersion,
)
from moaref_api.models.reward import Reward
from moaref_api.platform import Platform
from moaref_api.schemas.programs import (
    AcceptanceOut,
    PreviewOut,
    ProgramIn,
    ProgramOut,
    ProgramPatch,
    RuleIn,
    RuleOut,
    RulePatch,
    TermsIn,
)
from moaref_api.services.common import changes, count_of, enforce_limit, get_or_404, money, now
from moaref_api.services.notify import queue
from moaref_api.settings import get_settings
from moaref_common.money import Money


async def program_out(session: AsyncSession, program: Program) -> ProgramOut:
    open_jobs = await session.scalar(
        count_of(ReferableJob, ReferableJob.program_id == program.id, ReferableJob.status == "open")
    )
    accepted = await session.scalar(
        count_of(
            TermsAcceptance,
            TermsAcceptance.program_id == program.id,
            TermsAcceptance.version == program.terms_version,
        )
    )
    out = ProgramOut.model_validate(program)
    out.open_jobs = int(open_jobs or 0)
    out.members_accepted = int(accepted or 0)
    return out


async def create_program(
    session: AsyncSession, platform: Platform, actor: Actor, data: ProgramIn
) -> Program:
    await enforce_limit(
        session,
        platform,
        actor.org_id,
        limit_key="programs",
        count_stmt=count_of(Program, Program.status != "archived"),
    )
    program = Program(
        id=new_id("prg"),
        tenant_id=actor.org_id,
        name=data.name.strip(),
        eligible_scope=data.eligible_scope.model_dump(),
        exclusions=list(data.exclusions),
        ownership_days=data.ownership_days,
        left_referrer_policy=data.left_referrer_policy,
        referrer_visibility=data.referrer_visibility,
        direct_referral_enabled=data.direct_referral_enabled,
        link_carry_over=data.link_carry_over,
        leaderboard_enabled=data.leaderboard_enabled,
        panel_exclusion_attested=data.panel_exclusion_attested,
        valid_from=data.valid_from,
        valid_to=data.valid_to,
        created_by=actor.user_id,
        status="draft",
        terms_version=0,
    )
    session.add(program)
    if data.default_reward is not None:
        rule = RewardRule(
            id=new_id("rule"),
            tenant_id=actor.org_id,
            program_id=program.id,
            scope="default",
            amount_irr=data.default_reward.amount,
            default_probation_days=data.default_probation_days,
            points=dict(reward_rules.DEFAULT_POINTS),
        )
        session.add(rule)
        program.default_rule_id = rule.id
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="program.create",
        target=program.id,
    )
    await session.flush()
    return program


def apply_patch(program: Program, patch: ProgramPatch) -> None:
    for field, value in changes(patch, frozenset({"valid_from", "valid_to"})).items():
        setattr(program, field, value)
    program.version += 1


async def set_status(session: AsyncSession, actor: Actor, program: Program, target: str) -> Program:
    if target == "active":
        if program.terms_version < 1:
            raise Problem(409, "terms-required", "Publish the program terms before activating it")
        if program.status == "archived":
            raise Problem(409, "invalid-transition", "Archived programs cannot be reactivated")
    if target == "paused" and program.status != "active":
        raise Problem(409, "invalid-transition", "Only an active program can be paused")
    if target == "archived":
        open_jobs = await session.scalar(
            count_of(
                ReferableJob, ReferableJob.program_id == program.id, ReferableJob.status == "open"
            )
        )
        if open_jobs:
            raise Problem(409, "open-jobs", "The program still has open jobs", open_jobs=open_jobs)
    previous = program.status
    program.status = target
    program.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action=f"program.{target}",
        target=program.id,
        details={"from": previous},
    )
    return program


async def duplicate_program(
    session: AsyncSession, actor: Actor, source: Program, name: str
) -> Program:
    """Copy a program with its rules and the latest terms (as version 1) — e.g. «برنامه‌ی ۱۴۰۶»."""
    copy = Program(
        id=new_id("prg"),
        tenant_id=actor.org_id,
        name=name.strip(),
        status="draft",
        eligible_scope=dict(source.eligible_scope),
        exclusions=list(source.exclusions),
        ownership_days=source.ownership_days,
        left_referrer_policy=source.left_referrer_policy,
        referrer_visibility=source.referrer_visibility,
        direct_referral_enabled=source.direct_referral_enabled,
        link_carry_over=source.link_carry_over,
        leaderboard_enabled=source.leaderboard_enabled,
        panel_exclusion_attested=source.panel_exclusion_attested,
        terms_version=0,
        created_by=actor.user_id,
    )
    session.add(copy)
    rules = (
        await session.scalars(select(RewardRule).where(RewardRule.program_id == source.id))
    ).all()
    for rule in rules:
        if rule.scope == "job":
            continue  # job rules belong to the old program's jobs
        new_rule = RewardRule(
            id=new_id("rule"),
            tenant_id=actor.org_id,
            program_id=copy.id,
            scope=rule.scope,
            department=rule.department,
            amount_irr=rule.amount_irr,
            requires_probation=rule.requires_probation,
            default_probation_days=rule.default_probation_days,
            both_employed_required=rule.both_employed_required,
            points=dict(rule.points),
        )
        session.add(new_rule)
        if rule.id == source.default_rule_id:
            copy.default_rule_id = new_rule.id
    latest = await latest_terms(session, source.id)
    if latest is not None:
        session.add(
            TermsVersion(
                id=new_id("trm"),
                tenant_id=actor.org_id,
                program_id=copy.id,
                version=1,
                body_md=latest.body_md,
                change_summary=f"copied from {source.name}",
                requires_reacceptance=True,
                published_by=actor.user_id,
            )
        )
        copy.terms_version = 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="program.duplicate",
        target=copy.id,
        details={"source": source.id},
    )
    await session.flush()
    return copy


# --- rules -------------------------------------------------------------------------------------


def reward_warning(amount_irr: int | None) -> amounts.PayWarning | None:
    """A person may mean it, so the page only warns. 0 is a points-only program."""
    limits = {"reward": get_settings().reward_limits_toman}
    return amounts.warning(amount_irr // amounts.RIALS, "reward", limits) if amount_irr else None


async def rule_out(session: AsyncSession, rule: RewardRule) -> RuleOut:
    used = await session.scalar(count_of(Reward, Reward.rule_id == rule.id))
    return RuleOut(
        id=rule.id,
        program_id=rule.program_id,
        scope=rule.scope,
        department=rule.department,
        job_id=rule.job_id,
        amount=Money(amount=rule.amount_irr),
        requires_probation=rule.requires_probation,
        default_probation_days=rule.default_probation_days,
        both_employed_required=rule.both_employed_required,
        points=dict(rule.points),
        version=rule.version,
        rewards=int(used or 0),
        amount_warning=reward_warning(rule.amount_irr),
    )


async def create_rule(
    session: AsyncSession, actor: Actor, program: Program, data: RuleIn
) -> RewardRule:
    if data.scope == "department" and not data.department:
        raise Problem(422, "validation-error", "Invalid input", detail="department required")
    if data.scope == "job":
        if not data.job_id:
            raise Problem(422, "validation-error", "Invalid input", detail="job_id required")
        await get_or_404(session, ReferableJob, data.job_id)
    if data.scope == "default" and program.default_rule_id:
        raise Problem(409, "conflict", "The program already has a default rule")
    rule = RewardRule(
        id=new_id("rule"),
        tenant_id=actor.org_id,
        program_id=program.id,
        scope=data.scope,
        department=data.department,
        job_id=data.job_id,
        amount_irr=data.amount.amount,
        requires_probation=data.requires_probation,
        default_probation_days=data.default_probation_days,
        both_employed_required=data.both_employed_required,
        points=data.points.model_dump(),
    )
    session.add(rule)
    if data.scope == "default":
        program.default_rule_id = rule.id
        program.version += 1
    audit(
        session, tenant_id=actor.org_id, actor=actor.user_id, action="rule.create", target=rule.id
    )
    await session.flush()
    return rule


def patch_rule(rule: RewardRule, patch: RulePatch) -> None:
    """Edits apply to future rewards only: every reward snapshots its rule when it is created."""
    values = changes(patch)
    if patch.amount is not None:
        rule.amount_irr = patch.amount.amount
    for field in ("requires_probation", "default_probation_days", "both_employed_required"):
        if field in values:
            setattr(rule, field, values[field])
    if patch.points is not None:
        rule.points = patch.points.model_dump()
    rule.version += 1


async def delete_rule(session: AsyncSession, actor: Actor, rule: RewardRule) -> None:
    if await session.scalar(count_of(Reward, Reward.rule_id == rule.id)):
        raise Problem(409, "rule-in-use", "The rule has rewards and cannot be deleted")
    program = await get_or_404(session, Program, rule.program_id)
    if program.default_rule_id == rule.id:
        program.default_rule_id = None
        program.version += 1
    await session.delete(rule)
    audit(
        session, tenant_id=actor.org_id, actor=actor.user_id, action="rule.delete", target=rule.id
    )


async def program_rules(session: AsyncSession, program_id: str) -> Sequence[RewardRule]:
    return (
        await session.scalars(select(RewardRule).where(RewardRule.program_id == program_id))
    ).all()


def to_domain_rule(rule: RewardRule) -> reward_rules.Rule:
    return reward_rules.Rule(
        id=rule.id,
        scope=reward_rules.RuleScope(rule.scope),
        amount_irr=rule.amount_irr,
        department=rule.department,
        job_id=rule.job_id,
        requires_probation=rule.requires_probation,
        default_probation_days=rule.default_probation_days,
        both_employed_required=rule.both_employed_required,
        points=dict(rule.points),
    )


def to_domain_campaign(campaign: Campaign) -> reward_rules.Campaign:
    return reward_rules.Campaign(
        id=campaign.id,
        job_ids=frozenset(campaign.job_ids),
        starts_at=campaign.starts_at,
        ends_at=campaign.ends_at,
        multiplier=campaign.multiplier,
        bonus_irr=campaign.bonus_irr,
        cancelled=campaign.status == "cancelled",
    )


async def compute_reward(
    session: AsyncSession, job: ReferableJob, at: datetime
) -> tuple[reward_rules.Rule | None, reward_rules.Snapshot | None]:
    """The reward a referral of ``job`` made at ``at`` earns (job rule → department → default)."""
    rules = [to_domain_rule(r) for r in await program_rules(session, job.program_id)]
    if job.rule_id:
        rule = next((r for r in rules if r.id == job.rule_id), None)
    else:
        rule = reward_rules.resolve_rule(rules, job_id=job.id, department=job.department)
    if rule is None:
        return None, None
    campaigns = (
        await session.scalars(
            select(Campaign).where(
                Campaign.program_id == job.program_id,
                Campaign.status.in_(("scheduled", "active", "ended")),
            )
        )
    ).all()
    snapshot = reward_rules.compute(
        rule, [to_domain_campaign(c) for c in campaigns], job_id=job.id, referred_at=at
    )
    return rule, snapshot


async def preview(
    session: AsyncSession, program: Program, job_id: str, at: datetime | None
) -> PreviewOut:
    job = await get_or_404(session, ReferableJob, job_id)
    if job.program_id != program.id:
        raise Problem(422, "validation-error", "Invalid input", detail="job is not in this program")
    rule, snapshot = await compute_reward(session, job, at or now())
    if rule is None or snapshot is None:
        return PreviewOut(
            job_id=job.id,
            rule_id=None,
            rule_scope=None,
            base=None,
            amount=None,
            campaign_id=None,
            multiplier=None,
            bonus=None,
            overlapping_campaign_ids=[],
            warning="no_rule",
        )
    return PreviewOut(
        job_id=job.id,
        rule_id=rule.id,
        rule_scope=rule.scope.value,
        base=Money(amount=snapshot.base_irr),
        amount=Money(amount=snapshot.amount_irr),
        campaign_id=snapshot.campaign_id,
        multiplier=str(snapshot.multiplier) if snapshot.multiplier is not None else None,
        bonus=money(snapshot.bonus_irr),
        overlapping_campaign_ids=list(snapshot.overlapping_campaign_ids),
        warning="overlapping_campaigns" if snapshot.overlapping_campaign_ids else None,
    )


# --- terms -------------------------------------------------------------------------------------


async def latest_terms(session: AsyncSession, program_id: str) -> TermsVersion | None:
    return await session.scalar(
        select(TermsVersion)
        .where(TermsVersion.program_id == program_id)
        .order_by(TermsVersion.version.desc())
        .limit(1)
    )


async def get_terms(session: AsyncSession, program_id: str, version: int) -> TermsVersion:
    row = await session.scalar(
        select(TermsVersion).where(
            TermsVersion.program_id == program_id, TermsVersion.version == version
        )
    )
    if row is None:
        raise Problem(404, "not-found", "Not found")
    return row


async def publish_terms(
    session: AsyncSession, actor: Actor, program: Program, data: TermsIn
) -> TermsVersion:
    """Publish a new immutable version. With ``requires_reacceptance`` members cannot create
    links or referrals until they accept it; earlier referrals keep the version of their time."""
    version = program.terms_version + 1
    terms = TermsVersion(
        id=new_id("trm"),
        tenant_id=actor.org_id,
        program_id=program.id,
        version=version,
        body_md=data.body_md.strip(),
        change_summary=data.change_summary,
        requires_reacceptance=data.requires_reacceptance or version == 1,
        published_by=actor.user_id,
    )
    session.add(terms)
    program.terms_version = version
    program.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="terms.publish",
        target=program.id,
        details={"version": version},
    )
    if version > 1:
        members = (await session.scalars(select(Member.id).where(Member.status == "active"))).all()
        for member_id in members:
            queue(
                session,
                tenant_id=actor.org_id,
                template="moaref.terms_published",
                recipient="member",
                ref=member_id,
                channels=["bale", "telegram", "in_app"],
                data={
                    "program_id": program.id,
                    "version": version,
                    "reaccept": terms.requires_reacceptance,
                },
                key=f"terms:{program.id}:{version}:{member_id}",
            )
    await session.flush()
    return terms


def terms_diff(old: TermsVersion, new: TermsVersion) -> list[str]:
    return list(
        difflib.unified_diff(
            old.body_md.splitlines(),
            new.body_md.splitlines(),
            fromfile=f"v{old.version}",
            tofile=f"v{new.version}",
            lineterm="",
        )
    )


async def accepted_current(session: AsyncSession, member_id: str, program: Program) -> bool:
    """Has the member accepted the version that is binding now? Versions that did not require
    re-acceptance carry an earlier acceptance forward."""
    if program.terms_version < 1:
        return False
    required = await required_version(session, program)
    accepted = await session.scalar(
        select(func.max(TermsAcceptance.version)).where(
            TermsAcceptance.program_id == program.id, TermsAcceptance.member_id == member_id
        )
    )
    return accepted is not None and accepted >= required


async def required_version(session: AsyncSession, program: Program) -> int:
    """The newest version that demanded re-acceptance (the first version always does)."""
    required = await session.scalar(
        select(func.max(TermsVersion.version)).where(
            TermsVersion.program_id == program.id, TermsVersion.requires_reacceptance.is_(True)
        )
    )
    return int(required or 1)


async def acceptances(session: AsyncSession, program: Program) -> list[AcceptanceOut]:
    members = (
        await session.scalars(
            select(Member).where(Member.status.in_(("active", "invited"))).order_by(Member.name)
        )
    ).all()
    rows = (
        await session.execute(
            select(
                TermsAcceptance.member_id,
                func.max(TermsAcceptance.version),
                func.max(TermsAcceptance.accepted_at),
            )
            .where(TermsAcceptance.program_id == program.id)
            .group_by(TermsAcceptance.member_id)
        )
    ).all()
    latest = {member_id: (version, at) for member_id, version, at in rows}
    required = await required_version(session, program) if program.terms_version else None
    out = []
    for member in members:
        version, at = latest.get(member.id, (None, None))
        out.append(
            AcceptanceOut(
                member_id=member.id,
                name=member.name,
                department=member.department,
                accepted_version=version,
                accepted_at=at,
                current=required is not None and version is not None and version >= required,
            )
        )
    return out
