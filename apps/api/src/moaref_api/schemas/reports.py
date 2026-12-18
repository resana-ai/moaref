from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from moaref_api.schemas.common import LinkHost
from moaref_common.money import Money


class Overview(BaseModel):
    referrals: int
    confirmed: int
    in_progress: int
    hires: int
    active_members: int
    referring_members: int
    participation: float | None = Field(description="Share of active members who referred")
    referral_share_of_hires: float | None = Field(
        description="Unknown (null) until total hires come from the ATS or are entered by hand"
    )
    median_days_to_hire: float | None
    reward_cost: Money
    cost_per_hire: Money | None


class FunnelStep(BaseModel):
    step: Literal[
        "clicks", "form_starts", "referrals", "confirmed", "in_review", "interviewing", "hired"
    ]
    count: int


class Funnel(BaseModel):
    steps: list[FunnelStep]
    by_mode: dict[str, int]


class DepartmentRow(BaseModel):
    department: str
    members: int
    referring_members: int
    referrals: int
    hires: int


class MembersReport(BaseModel):
    rows: list[DepartmentRow]
    hidden_groups: int = Field(description="Departments under ten members are not shown")


class Fairness(BaseModel):
    team_shares: list[dict[str, Any]]
    family_share: float | None
    top_decile_concentration: float | None
    notes: list[str]


class RewardsReport(BaseModel):
    by_status: dict[str, Money]
    counts: dict[str, int]
    paid_this_year: Money
    cost_per_hire: Money | None
    upcoming_due: int


class ChannelRow(BaseModel):
    channel: str
    clicks: int
    referrals: int
    hires: int


class ChannelsReport(BaseModel):
    rows: list[ChannelRow]


class HiringStatIn(BaseModel):
    total_hires: int = Field(ge=0, le=100_000)
    by_department: dict[str, Annotated[int, Field(ge=0, le=100_000)]] = Field(default_factory=dict)


class HiringStatOut(BaseModel):
    period: str
    total_hires: int
    by_department: dict[str, int]
    entered_by: str
    entered_at: datetime


class ExportIn(BaseModel):
    kind: Literal["referrals", "rewards", "members", "report"]
    format: Literal["csv", "xlsx"] = "csv"
    filters: dict[str, Any] = Field(default_factory=dict)
    report: Literal["overview", "funnel", "members", "rewards", "channels"] | None = None
    include_contact: bool = False
    reason: str | None = Field(None, max_length=500)


class ExportOut(BaseModel):
    id: str
    kind: str
    format: str
    status: Literal["queued", "running", "completed", "failed", "expired"]
    rows: int
    include_contact: bool
    created_at: datetime
    expires_at: datetime | None
    download_url: str | None = None


class SavedViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    resource: Literal["referrals", "rewards", "jobs", "members"]
    filters: dict[str, Any] = Field(default_factory=dict)


class SavedViewOut(BaseModel):
    id: str
    name: str
    resource: str
    filters: dict[str, Any]
    created_at: datetime


class ActivityOut(BaseModel):
    id: str
    actor: str
    agent: str | None
    action: str
    target: str
    details: dict[str, Any]
    at: datetime


class SettingsOut(BaseModel):
    daily_direct_limit: int
    default_ats_connection_id: str | None
    payroll_cutoff_day: int
    payroll_mapping_id: str | None
    stale_referral_days: int
    retention_months: int
    branding: dict[str, Any]
    hr_digest: Literal["off", "daily", "instant"]
    version: int


class SettingsPatch(BaseModel):
    daily_direct_limit: int | None = Field(None, ge=1, le=10)
    default_ats_connection_id: str | None = None
    payroll_cutoff_day: int | None = Field(None, ge=1, le=29)
    payroll_mapping_id: str | None = None
    stale_referral_days: int | None = Field(None, ge=1, le=30)
    retention_months: int | None = Field(None, ge=6, le=24)
    branding: dict[str, Any] | None = None
    hr_digest: Literal["off", "daily", "instant"] | None = None


class WebhookIn(BaseModel):
    # https to a public host; plain http and private hosts are accepted in dev and test only
    url: Annotated[str, Field(max_length=500, pattern=r"^https?://"), LinkHost]
    events: list[
        Literal[
            "moaref.referral.submitted",
            "moaref.referral.status_changed",
            "moaref.reward.approved",
            "moaref.reward.paid",
            "moaref.payroll_batch.exported",
        ]
    ] = Field(min_length=1)
    description: str | None = Field(None, max_length=200)


class WebhookPatch(BaseModel):
    url: Annotated[str, Field(max_length=500, pattern=r"^https?://"), LinkHost] | None = None
    events: list[str] | None = None
    description: str | None = Field(None, max_length=200)
    active: bool | None = None


class WebhookDeliveryOut(BaseModel):
    """One delivery of an event to a subscription (Core integrations keeps the log)."""

    id: str
    event: str | None = None
    status: Literal["delivered", "failed", "retrying"]
    http_status: int | None = None
    attempts: int = 0
    error: str | None = None
    at: datetime | None = None
    next_attempt_at: datetime | None = None


class WebhookOut(BaseModel):
    id: str
    url: str
    events: list[str]
    description: str | None = None
    active: bool = True
    created_at: datetime | None = None
    secret: str | None = Field(None, description="Shown once, on creation and rotation")
