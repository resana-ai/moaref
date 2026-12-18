from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from moaref_api.schemas.common import PlausibleDate, PlausibleDatetime
from moaref_common.money import Money, MoneyIn

Exclusion = Literal["job_recruiter", "hiring_manager"]


class EligibleScope(BaseModel):
    all: bool = True
    departments: list[str] = Field(default_factory=list)


def default_exclusions() -> list[Exclusion]:
    return ["job_recruiter", "hiring_manager"]


class ProgramIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    eligible_scope: EligibleScope = Field(default_factory=EligibleScope)
    exclusions: list[Exclusion] = Field(default_factory=default_exclusions)
    ownership_days: int = Field(365, ge=90, le=730)
    left_referrer_policy: Literal["pay", "void", "hr_decides"] = "hr_decides"
    referrer_visibility: Literal["hr_only", "hiring_team"] = "hr_only"
    direct_referral_enabled: bool = True
    link_carry_over: bool = True
    leaderboard_enabled: bool = True
    panel_exclusion_attested: bool = False
    valid_from: PlausibleDate | None = None
    valid_to: PlausibleDate | None = None
    default_reward: MoneyIn | None = Field(
        None, description="Creates the default reward rule (0 = points-only program)"
    )
    default_probation_days: int = Field(90, ge=0, le=365)


class ProgramPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    eligible_scope: EligibleScope | None = None
    exclusions: list[Exclusion] | None = None
    ownership_days: int | None = Field(None, ge=90, le=730)
    left_referrer_policy: Literal["pay", "void", "hr_decides"] | None = None
    referrer_visibility: Literal["hr_only", "hiring_team"] | None = None
    direct_referral_enabled: bool | None = None
    link_carry_over: bool | None = None
    leaderboard_enabled: bool | None = None
    panel_exclusion_attested: bool | None = None
    valid_from: PlausibleDate | None = None
    valid_to: PlausibleDate | None = None


class ProgramOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    status: Literal["draft", "active", "paused", "archived"]
    eligible_scope: EligibleScope
    exclusions: list[str]
    default_rule_id: str | None
    ownership_days: int
    left_referrer_policy: str
    referrer_visibility: str
    direct_referral_enabled: bool
    link_carry_over: bool
    leaderboard_enabled: bool
    panel_exclusion_attested: bool
    terms_version: int
    valid_from: date | None
    valid_to: date | None
    created_at: datetime
    updated_at: datetime
    version: int
    open_jobs: int = 0
    members_accepted: int = 0


class DuplicateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class Points(BaseModel):
    confirmed: int = Field(1, ge=0, le=100)
    interview: int = Field(3, ge=0, le=100)
    hired: int = Field(10, ge=0, le=100)
    passed: int = Field(5, ge=0, le=100)


class RuleIn(BaseModel):
    scope: Literal["default", "department", "job"] = "default"
    department: str | None = Field(None, max_length=120)
    job_id: str | None = None
    amount: MoneyIn
    requires_probation: bool = True
    default_probation_days: int = Field(90, ge=0, le=365)
    both_employed_required: bool = True
    points: Points = Field(default_factory=Points)


class RulePatch(BaseModel):
    amount: MoneyIn | None = None
    requires_probation: bool | None = None
    default_probation_days: int | None = Field(None, ge=0, le=365)
    both_employed_required: bool | None = None
    points: Points | None = None


class RuleOut(BaseModel):
    id: str
    program_id: str
    scope: str
    department: str | None
    job_id: str | None
    amount: Money
    requires_probation: bool
    default_probation_days: int
    both_employed_required: bool
    points: dict[str, int]
    version: int
    rewards: int = 0
    amount_warning: Literal["too_low", "too_high"] | None = Field(
        None, description="The amount is unusual: it may miss a unit or be in Rials"
    )


class PreviewIn(BaseModel):
    job_id: str
    at: PlausibleDatetime | None = Field(
        None, description="Hypothetical referral time; default now"
    )


class PreviewOut(BaseModel):
    job_id: str
    rule_id: str | None
    rule_scope: str | None
    base: Money | None
    amount: Money | None
    campaign_id: str | None
    multiplier: str | None
    bonus: Money | None
    overlapping_campaign_ids: list[str]
    warning: str | None = None


class TermsIn(BaseModel):
    body_md: str = Field(min_length=20, max_length=20_000)
    change_summary: str | None = Field(None, max_length=500)
    requires_reacceptance: bool = False


class TermsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    program_id: str
    version: int
    body_md: str
    change_summary: str | None
    requires_reacceptance: bool
    published_by: str
    published_at: datetime


class TermsDiff(BaseModel):
    program_id: str
    version: int
    against: int
    diff: list[str]


class AcceptanceOut(BaseModel):
    member_id: str
    name: str
    department: str | None
    accepted_version: int | None
    accepted_at: datetime | None
    current: bool
