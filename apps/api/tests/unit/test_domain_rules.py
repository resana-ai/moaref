"""Referral and reward rules, including the property-based guarantees of the acceptance list:
the first referrer wins regardless of confirmation order, and campaigns never stack."""

import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moaref_api.domain import fairness, rewards
from moaref_api.domain import referrals as rules

T0 = datetime(2026, 10, 1, 8, 0, tzinfo=UTC)


# --- first referrer ----------------------------------------------------------------------------

candidates = st.lists(
    st.tuples(
        st.integers(min_value=0, max_value=400),  # days after T0 when referred
        st.booleans(),  # confirmed by the candidate
        st.sampled_from(list(rules.Status)),
    ),
    min_size=1,
    max_size=8,
)


@given(candidates, st.randoms())
def test_first_referrer_does_not_depend_on_order(
    raw: list[tuple[int, bool, rules.Status]], rnd: random.Random
) -> None:
    items = [
        rules.Candidate(
            id=f"ref_{i:03d}", referred_at=T0 + timedelta(days=d), confirmed=c, status=s
        )
        for i, (d, c, s) in enumerate(raw)
    ]
    now = T0 + timedelta(days=420)
    expected = rules.primary_referral(items, now=now, ownership_days=365)
    shuffled = list(items)
    rnd.shuffle(shuffled)
    assert rules.primary_referral(shuffled, now=now, ownership_days=365) == expected
    window = timedelta(days=365)
    eligible = [
        r
        for r in items
        if r.confirmed and r.status not in rules.UNCONFIRMED and now - r.referred_at <= window
    ]
    if expected is None:
        assert not eligible
    else:
        winner = next(r for r in items if r.id == expected)
        assert all((winner.referred_at, winner.id) <= (r.referred_at, r.id) for r in eligible)


def test_pending_invitation_blocks_a_second_direct_referral() -> None:
    pending = rules.Candidate("ref_1", T0, confirmed=False, status=rules.Status.PENDING_CANDIDATE)
    old = rules.Candidate(
        "ref_2", T0 - timedelta(days=500), confirmed=True, status=rules.Status.SUBMITTED
    )
    now = T0 + timedelta(days=1)
    assert rules.blocks_new_direct_referral([pending], now=now, ownership_days=365)
    assert not rules.blocks_new_direct_referral([old], now=now, ownership_days=365)


def test_referrer_never_sees_the_offer_and_sees_only_what_is_allowed() -> None:
    assert rules.coarse_status(rules.Status.OFFER) == rules.Coarse.INTERVIEWING
    assert rules.referrer_view(rules.Status.OFFER, False) == rules.Coarse.HIDDEN
    assert rules.referrer_view(rules.Status.NOT_SELECTED, False) == rules.Coarse.CLOSED
    assert (
        rules.referrer_view(rules.Status.PENDING_CANDIDATE, False) == rules.Coarse.PENDING_CANDIDATE
    )


def test_conflict_flags() -> None:
    flags = rules.conflict_flags(
        relationship="family",
        referrer_user_id="usr_a",
        referrer_department="فروش",
        hiring_manager_user_id="usr_a",
        hiring_manager_department="فروش",
    )
    assert flags == [rules.Flag.FAMILY, rules.Flag.HIRING_MANAGER]
    same_team = rules.conflict_flags(
        relationship="friend",
        referrer_user_id="usr_a",
        referrer_department="فروش",
        hiring_manager_user_id="usr_b",
        hiring_manager_department="فروش ",
    )
    assert same_team == [rules.Flag.SAME_TEAM]
    assert rules.blocks_progress(["family"], flags_reviewed=False, panel_exclusion="pending")
    assert rules.blocks_progress(["family"], flags_reviewed=True, panel_exclusion="pending")
    assert not rules.blocks_progress(
        ["family"], flags_reviewed=True, panel_exclusion="hr_confirmed"
    )
    assert not rules.blocks_progress([], flags_reviewed=False, panel_exclusion="pending")


def test_transitions() -> None:
    assert rules.can_transition(rules.Status.SUBMITTED, rules.Status.IN_REVIEW)
    assert not rules.can_transition(rules.Status.HIRED, rules.Status.IN_REVIEW)
    assert not rules.can_transition(rules.Status.SUBMITTED, rules.Status.HIRED)


# --- rewards and campaigns ---------------------------------------------------------------------

RULES = [
    rewards.Rule("rule_default", rewards.RuleScope.DEFAULT, 100_000_000),
    rewards.Rule("rule_dept", rewards.RuleScope.DEPARTMENT, 150_000_000, department="فنی"),
    rewards.Rule("rule_job", rewards.RuleScope.JOB, 300_000_000, job_id="rjob_1"),
]


def test_rule_precedence() -> None:
    assert rewards.resolve_rule(RULES, job_id="rjob_1", department="فنی").id == "rule_job"  # type: ignore[union-attr]
    assert rewards.resolve_rule(RULES, job_id="rjob_2", department="فني").id == "rule_dept"  # type: ignore[union-attr]
    assert rewards.resolve_rule(RULES, job_id="rjob_2", department=None).id == "rule_default"  # type: ignore[union-attr]
    assert rewards.resolve_rule([], job_id="rjob_2", department=None) is None


campaign_strategy = st.lists(
    st.tuples(
        st.integers(min_value=-30, max_value=30),  # start offset (days)
        st.integers(min_value=1, max_value=30),  # length (days)
        st.one_of(
            st.decimals(min_value=Decimal(1), max_value=Decimal(5), places=2).map(
                lambda d: ("x", d)
            ),
            st.integers(min_value=0, max_value=500_000_000).map(lambda b: ("+", b)),
        ),
        st.booleans(),  # covers the job
    ),
    max_size=6,
)


@given(
    campaign_strategy,
    st.integers(min_value=-40, max_value=40),
    st.integers(min_value=0, max_value=10**9),
)
def test_campaigns_never_stack(raw, offset: int, base: int) -> None:  # type: ignore[no-untyped-def]
    rule = rewards.Rule("rule", rewards.RuleScope.DEFAULT, base)
    campaigns = [
        rewards.Campaign(
            id=f"cmp_{i}",
            job_ids=frozenset({"rjob_1"} if covers else {"rjob_2"}),
            starts_at=T0 + timedelta(days=start),
            ends_at=T0 + timedelta(days=start + length),
            multiplier=boost[1] if boost[0] == "x" else None,
            bonus_irr=boost[1] if boost[0] == "+" else None,
        )
        for i, (start, length, boost, covers) in enumerate(raw)
    ]
    referred_at = T0 + timedelta(days=offset)
    snapshot = rewards.compute(rule, campaigns, job_id="rjob_1", referred_at=referred_at)
    active = [c for c in campaigns if c.covers("rjob_1", referred_at)]
    candidates = [base] + [c.apply(base) for c in active]
    assert snapshot.amount_irr == (max(c.apply(base) for c in active) if active else base)
    assert snapshot.amount_irr <= max(candidates)
    # never more than the best single campaign: no stacking
    if active:
        assert snapshot.campaign_id in {c.id for c in active}
        assert set(snapshot.overlapping_campaign_ids) == {c.id for c in active} - {
            snapshot.campaign_id
        }


def test_campaign_is_judged_at_referral_time_not_hire_time() -> None:
    campaign = rewards.Campaign(
        "cmp_1", frozenset({"rjob_1"}), T0, T0 + timedelta(days=7), multiplier=Decimal(2)
    )
    rule = rewards.Rule("rule", rewards.RuleScope.DEFAULT, 150_000_000)
    during = rewards.compute(rule, [campaign], job_id="rjob_1", referred_at=T0 + timedelta(days=1))
    after = rewards.compute(rule, [campaign], job_id="rjob_1", referred_at=T0 + timedelta(days=8))
    assert during.amount_irr == 300_000_000
    assert after.amount_irr == 150_000_000


def test_eligibility_and_segregation_of_duties() -> None:
    rule = rewards.Rule("rule", rewards.RuleScope.DEFAULT, 1, default_probation_days=90)
    hired = date(2026, 10, 1)
    assert rewards.eligible_on(hired, rule, None) == date(2026, 12, 30)
    assert rewards.eligible_on(hired, rule, date(2026, 12, 1)) == date(2026, 12, 1)
    no_probation = rewards.Rule("r2", rewards.RuleScope.DEFAULT, 1, requires_probation=False)
    assert rewards.eligible_on(hired, no_probation, None) == hired
    conflict = rewards.approval_conflict
    assert conflict(approver_user_id="a", referrer_user_id="a", employment_confirmed_by=None) == (
        rewards.ApprovalConflict.REFERRER
    )
    assert conflict(approver_user_id="b", referrer_user_id="a", employment_confirmed_by="b") == (
        rewards.ApprovalConflict.EMPLOYMENT_CONFIRMER
    )
    assert conflict(approver_user_id="c", referrer_user_id="a", employment_confirmed_by="b") is None
    assert rewards.payable(rewards.RewardStatus.APPROVED, hold_active=False)
    assert not rewards.payable(rewards.RewardStatus.APPROVED, hold_active=True)
    assert not rewards.can_move(rewards.RewardStatus.PAID, rewards.RewardStatus.VOID)


@pytest.mark.parametrize(
    ("reason", "points"),
    [("confirmed", 1), ("interview", 3), ("hired", 10), ("passed_probation", 5), ("adjustment", 0)],
)
def test_points_only_for_quality_milestones(reason: str, points: int) -> None:
    assert rewards.points_for(rewards.PointsReason(reason), None) == points


# --- fairness ------------------------------------------------------------------------------------


def test_small_groups_are_never_shown() -> None:
    shares = fairness.team_shares({"فروش": 12, "مالی": 3}, {"فروش": 7, "مالی": 3})
    assert [s.team for s in shares] == ["فروش"]
    assert shares[0].warning
    assert fairness.ratio(3, 9) is None
    assert fairness.top_decile_concentration([1] * 9) is None
    assert fairness.top_decile_concentration([10, *([1] * 9)]) == pytest.approx(10 / 19)
