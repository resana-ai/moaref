"""Aggregate fairness monitoring: no group smaller than ten people is ever shown.

Moaref collects no sensitive attributes (gender, age, ethnicity, religion, marital status); these
signals use only referral facts: the referral share of hires per team, the kinship share and how
concentrated referrals are among the most active referrers.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MIN_GROUP = 10
TEAM_SHARE_WARNING = 0.5


@dataclass(frozen=True, slots=True)
class TeamShare:
    team: str
    hires: int
    referral_hires: int

    @property
    def share(self) -> float:
        return self.referral_hires / self.hires if self.hires else 0.0

    @property
    def warning(self) -> bool:
        return self.hires >= MIN_GROUP and self.share > TEAM_SHARE_WARNING


def visible(count: int) -> bool:
    return count >= MIN_GROUP


def team_shares(hires: Mapping[str, int], referral_hires: Mapping[str, int]) -> list[TeamShare]:
    """Per-team share of hires that came from referrals; small teams are left out entirely."""
    return [
        TeamShare(team, total, referral_hires.get(team, 0))
        for team, total in sorted(hires.items())
        if visible(total)
    ]


def top_decile_concentration(referrals_per_referrer: Sequence[int]) -> float | None:
    """Share of all referrals made by the top 10% of referrers (None below ten referrers)."""
    counts = sorted((c for c in referrals_per_referrer if c > 0), reverse=True)
    if len(counts) < MIN_GROUP:
        return None
    top = max(1, len(counts) // 10)
    total = sum(counts)
    return sum(counts[:top]) / total if total else None


def ratio(part: int, whole: int) -> float | None:
    """A share that is only reported when the whole is a large enough group."""
    return part / whole if visible(whole) else None
