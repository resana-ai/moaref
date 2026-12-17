"""Referral lifecycle, what a referrer may see, conflict-of-interest flags and the first-referrer
rule.

Pure functions: the services load rows, call these, and persist the outcome.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class Status(StrEnum):
    PENDING_CANDIDATE = "pending_candidate"
    DECLINED = "declined"
    EXPIRED = "expired"
    SUBMITTED = "submitted"
    IN_REVIEW = "in_review"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    HIRED = "hired"
    NOT_SELECTED = "not_selected"
    WITHDRAWN = "withdrawn"
    DUPLICATE = "duplicate"


class Coarse(StrEnum):
    """What a referrer sees (only if the candidate allowed it): never the offer or the reason."""

    PENDING_CANDIDATE = "pending_candidate"
    RECEIVED = "received"
    IN_REVIEW = "in_review"
    INTERVIEWING = "interviewing"
    HIRED = "hired"
    CLOSED = "closed"
    HIDDEN = "hidden"


S = Status
TRANSITIONS: dict[Status, frozenset[Status]] = {
    S.PENDING_CANDIDATE: frozenset({S.SUBMITTED, S.DECLINED, S.EXPIRED, S.DUPLICATE}),
    S.SUBMITTED: frozenset({S.DUPLICATE, S.IN_REVIEW, S.WITHDRAWN, S.NOT_SELECTED}),
    S.DUPLICATE: frozenset({S.SUBMITTED}),
    S.IN_REVIEW: frozenset({S.INTERVIEWING, S.NOT_SELECTED, S.WITHDRAWN, S.HIRED, S.OFFER}),
    S.INTERVIEWING: frozenset({S.OFFER, S.NOT_SELECTED, S.WITHDRAWN, S.HIRED}),
    S.OFFER: frozenset({S.HIRED, S.NOT_SELECTED, S.WITHDRAWN}),
    S.HIRED: frozenset(),
    S.NOT_SELECTED: frozenset(),
    S.WITHDRAWN: frozenset(),
    S.DECLINED: frozenset(),
    S.EXPIRED: frozenset(),
}
UNCONFIRMED = frozenset({S.PENDING_CANDIDATE, S.DECLINED, S.EXPIRED})
VISIBLE_TO_HR = frozenset(Status) - UNCONFIRMED
OPEN = frozenset({S.SUBMITTED, S.IN_REVIEW, S.INTERVIEWING, S.OFFER})
CLOSED = frozenset({S.HIRED, S.NOT_SELECTED, S.WITHDRAWN, S.DECLINED, S.EXPIRED, S.DUPLICATE})
REASON_REQUIRED = frozenset({S.NOT_SELECTED, S.WITHDRAWN})
# Statuses an HR person may set by hand (destinations none/email/csv, or when the ATS is silent).
MANUAL_TARGETS = frozenset({S.IN_REVIEW, S.INTERVIEWING, S.OFFER, S.HIRED, S.NOT_SELECTED})
BEYOND_REVIEW = frozenset({S.INTERVIEWING, S.OFFER, S.HIRED})

_COARSE: dict[Status, Coarse] = {
    S.PENDING_CANDIDATE: Coarse.PENDING_CANDIDATE,
    S.SUBMITTED: Coarse.RECEIVED,
    S.IN_REVIEW: Coarse.IN_REVIEW,
    S.INTERVIEWING: Coarse.INTERVIEWING,
    S.OFFER: Coarse.INTERVIEWING,  # the offer stage is never shown to the referrer
    S.HIRED: Coarse.HIRED,
}


def can_transition(current: Status, target: Status) -> bool:
    return target in TRANSITIONS[current]


def coarse_status(status: Status) -> Coarse:
    return _COARSE.get(status, Coarse.CLOSED)


def referrer_view(status: Status, candidate_allows: bool) -> Coarse:
    """The referrer always learns "pending" and "closed"; progress only with the candidate's OK."""
    coarse = coarse_status(status)
    if coarse in {Coarse.PENDING_CANDIDATE, Coarse.CLOSED} or candidate_allows:
        return coarse
    return Coarse.HIDDEN


class Relationship(StrEnum):
    FORMER_COLLEAGUE = "former_colleague"
    FRIEND = "friend"
    CLASSMATE = "classmate"
    FAMILY = "family"
    ACQUAINTANCE = "acquaintance"
    OTHER = "other"


class Flag(StrEnum):
    FAMILY = "family"
    HIRING_MANAGER = "hiring_manager"
    SAME_TEAM = "same_team"


def conflict_flags(
    *,
    relationship: str | None,
    referrer_user_id: str | None,
    referrer_department: str | None,
    hiring_manager_user_id: str | None,
    hiring_manager_department: str | None,
) -> list[Flag]:
    """Automatic flags for HR: kinship, referrer = hiring manager, same team as the manager."""
    flags: list[Flag] = []
    if relationship == Relationship.FAMILY:
        flags.append(Flag.FAMILY)
    if referrer_user_id and hiring_manager_user_id and referrer_user_id == hiring_manager_user_id:
        flags.append(Flag.HIRING_MANAGER)
    elif (
        referrer_department
        and hiring_manager_department
        and _same(referrer_department, hiring_manager_department)
    ):
        flags.append(Flag.SAME_TEAM)
    return flags


def _same(a: str, b: str) -> bool:
    from moaref_common.persian import normalize_text

    return normalize_text(a).casefold() == normalize_text(b).casefold()


def blocks_progress(flags: Sequence[str], flags_reviewed: bool, panel_exclusion: str) -> bool:
    """A flagged referral cannot pass ``in_review`` (nor earn an approvable reward) until HR has
    reviewed the flags and recorded how the referrer is kept off the evaluation panel."""
    if not flags:
        return False
    return not flags_reviewed or panel_exclusion == "pending"


# --- first referrer -------------------------------------------------------------------------


class Credit(StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Candidate:
    """One referral of the same person (same mobile or email key) inside the organisation."""

    id: str
    referred_at: datetime
    confirmed: bool
    status: Status


def within_ownership(referred_at: datetime, now: datetime, ownership_days: int) -> bool:
    return now - referred_at <= timedelta(days=ownership_days)


def primary_referral(
    referrals: Iterable[Candidate], *, now: datetime, ownership_days: int
) -> str | None:
    """Credit belongs to the referral the referrer registered first among those the candidate
    confirmed, inside the ownership window. Ties break on the id (time-ordered), so the outcome
    never depends on the order in which candidates confirm."""
    eligible = [
        r
        for r in referrals
        if r.confirmed
        and r.status not in UNCONFIRMED
        and within_ownership(r.referred_at, now, ownership_days)
    ]
    if not eligible:
        return None
    return min(eligible, key=lambda r: (r.referred_at, r.id)).id


def blocks_new_direct_referral(
    existing: Iterable[Candidate], *, now: datetime, ownership_days: int
) -> bool:
    """A direct referral of someone already referred here is refused before any SMS is sent:
    either a confirmed referral in the ownership window, or an invitation still pending."""
    for r in existing:
        if r.status == Status.PENDING_CANDIDATE:
            return True
        if (
            r.confirmed
            and r.status not in UNCONFIRMED
            and within_ownership(r.referred_at, now, ownership_days)
        ):
            return True
    return False
