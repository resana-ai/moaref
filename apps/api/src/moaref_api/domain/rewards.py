"""Reward rules, campaigns and the reward lifecycle.

Amounts are integer Rials. A reward snapshots its rule and campaign when it is created: editing a
rule later changes only future rewards. Overlapping campaigns never stack — the one that pays the
most for the referral wins — and the moment that counts is when the referral was made
(``referred_at``), not when the person was hired.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum


class RuleScope(StrEnum):
    DEFAULT = "default"
    DEPARTMENT = "department"
    JOB = "job"


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    scope: RuleScope
    amount_irr: int
    department: str | None = None
    job_id: str | None = None
    requires_probation: bool = True
    default_probation_days: int = 90
    both_employed_required: bool = True
    points: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Campaign:
    id: str
    job_ids: frozenset[str]
    starts_at: datetime
    ends_at: datetime
    multiplier: Decimal | None = None
    bonus_irr: int | None = None
    cancelled: bool = False

    def covers(self, job_id: str, at: datetime) -> bool:
        return not self.cancelled and job_id in self.job_ids and self.starts_at <= at < self.ends_at

    def apply(self, base_irr: int) -> int:
        if self.multiplier is not None:
            return int((Decimal(base_irr) * self.multiplier).quantize(Decimal(1), ROUND_HALF_UP))
        return base_irr + (self.bonus_irr or 0)


@dataclass(frozen=True, slots=True)
class Snapshot:
    rule_id: str
    base_irr: int
    amount_irr: int
    campaign_id: str | None = None
    multiplier: Decimal | None = None
    bonus_irr: int | None = None
    overlapping_campaign_ids: tuple[str, ...] = ()

    def as_json(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "base_irr": self.base_irr,
            "amount_irr": self.amount_irr,
            "campaign_id": self.campaign_id,
            "multiplier": str(self.multiplier) if self.multiplier is not None else None,
            "bonus_irr": self.bonus_irr,
            "overlapping_campaign_ids": list(self.overlapping_campaign_ids),
        }


def _norm(text: str | None) -> str:
    from moaref_common.persian import normalize_text

    return normalize_text(text or "").casefold()


def resolve_rule(rules: Iterable[Rule], *, job_id: str, department: str | None) -> Rule | None:
    """Precedence: the job's own rule → its department's rule → the program default."""
    by_scope: dict[RuleScope, list[Rule]] = {scope: [] for scope in RuleScope}
    for rule in rules:
        by_scope[rule.scope].append(rule)
    for rule in by_scope[RuleScope.JOB]:
        if rule.job_id == job_id:
            return rule
    if department:
        for rule in by_scope[RuleScope.DEPARTMENT]:
            if _norm(rule.department) == _norm(department):
                return rule
    return by_scope[RuleScope.DEFAULT][0] if by_scope[RuleScope.DEFAULT] else None


def compute(
    rule: Rule, campaigns: Sequence[Campaign], *, job_id: str, referred_at: datetime
) -> Snapshot:
    """The reward for a referral of ``job_id`` made at ``referred_at``."""
    active = [c for c in campaigns if c.covers(job_id, referred_at)]
    base = rule.amount_irr
    if not active:
        return Snapshot(rule_id=rule.id, base_irr=base, amount_irr=base)
    best = max(active, key=lambda c: (c.apply(base), c.starts_at, c.id))
    return Snapshot(
        rule_id=rule.id,
        base_irr=base,
        amount_irr=best.apply(base),
        campaign_id=best.id,
        multiplier=best.multiplier,
        bonus_irr=best.bonus_irr,
        overlapping_campaign_ids=tuple(sorted(c.id for c in active if c.id != best.id)),
    )


def eligible_on(hire_date: date, rule: Rule, contract_probation_end: date | None) -> date:
    """When the reward falls due: the probation end from the contract (or Pazira), else the
    rule's probation length; immediately when the rule does not require probation."""
    if not rule.requires_probation:
        return hire_date
    if contract_probation_end is not None:
        return contract_probation_end
    return hire_date + timedelta(days=rule.default_probation_days)


class RewardStatus(StrEnum):
    PENDING_PROBATION = "pending_probation"
    ELIGIBLE = "eligible"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPORTED = "exported"
    PAID = "paid"
    VOID = "void"


R = RewardStatus
REWARD_TRANSITIONS: dict[RewardStatus, frozenset[RewardStatus]] = {
    R.PENDING_PROBATION: frozenset({R.ELIGIBLE, R.VOID}),
    R.ELIGIBLE: frozenset({R.APPROVED, R.REJECTED, R.VOID}),
    R.REJECTED: frozenset({R.ELIGIBLE}),  # appeal upheld
    R.APPROVED: frozenset({R.VOID, R.EXPORTED}),
    R.EXPORTED: frozenset({R.APPROVED, R.PAID}),  # reopened batch / marked paid
    R.PAID: frozenset(),
    R.VOID: frozenset(),
}


def can_move(current: RewardStatus, target: RewardStatus) -> bool:
    return target in REWARD_TRANSITIONS[current]


class ApprovalConflict(StrEnum):
    REFERRER = "referrer"
    EMPLOYMENT_CONFIRMER = "employment_confirmer"


def approval_conflict(
    *, approver_user_id: str, referrer_user_id: str | None, employment_confirmed_by: str | None
) -> ApprovalConflict | None:
    """Segregation of duties: approver ≠ referrer ≠ the person who confirmed employment."""
    if referrer_user_id and approver_user_id == referrer_user_id:
        return ApprovalConflict.REFERRER
    if employment_confirmed_by and approver_user_id == employment_confirmed_by:
        return ApprovalConflict.EMPLOYMENT_CONFIRMER
    return None


class HoldReason(StrEnum):
    APPEAL = "open_appeal"
    CONFLICT = "unreviewed_conflict"
    RELATIONSHIP = "relationship_flagged"
    LEFT = "referrer_left"
    WITHDRAWN = "candidate_withdrew"
    MANUAL = "manual"


def payable(status: RewardStatus, hold_active: bool) -> bool:
    """Only approved rewards without an active hold enter a payroll batch."""
    return status == RewardStatus.APPROVED and not hold_active


class PointsReason(StrEnum):
    CONFIRMED = "confirmed"
    INTERVIEW = "interview"
    HIRED = "hired"
    PASSED_PROBATION = "passed_probation"
    ADJUSTMENT = "adjustment"


DEFAULT_POINTS: dict[str, int] = {"confirmed": 1, "interview": 3, "hired": 10, "passed": 5}


def points_for(reason: PointsReason, rule_points: dict[str, int] | None) -> int:
    """Points only for quality milestones — never for clicks."""
    key = "passed" if reason == PointsReason.PASSED_PROBATION else reason.value
    table = {**DEFAULT_POINTS, **(rule_points or {})}
    return table.get(key, 0)


def batch_total(amounts: Iterable[int]) -> int:
    return sum(amounts)
