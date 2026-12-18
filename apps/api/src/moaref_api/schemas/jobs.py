from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moaref_api.schemas.common import LinkHost, PlausibleDatetime
from moaref_common.money import Money, MoneyIn

EmploymentType = Literal["full_time", "part_time", "contract", "internship", "remote"]
# the job's own page, linked from where members share it
DetailsUrl = Annotated[str, Field(max_length=500, pattern=r"^https?://"), LinkHost]
JobStatus = Literal["draft", "open", "paused", "closed", "suggested"]


class JobIn(BaseModel):
    program_id: str
    title: str = Field(min_length=2, max_length=120)
    department: str | None = Field(None, max_length=120)
    city: str | None = Field(None, max_length=80)
    remote: bool = False
    employment_type: EmploymentType = "full_time"
    summary: str | None = Field(None, max_length=600)
    details_url: DetailsUrl | None = None
    hiring_manager_user_id: str | None = None
    recruiter_user_id: str | None = None
    rule_id: str | None = None
    custom_reward: MoneyIn | None = Field(None, description="Creates a job-level reward rule")
    ats_connection_id: str | None = None
    resume_required: bool = True
    status: Literal["draft", "open"] = "draft"


class JobPatch(BaseModel):
    program_id: str | None = None
    title: str | None = Field(None, min_length=2, max_length=120)
    department: str | None = Field(None, max_length=120)
    city: str | None = Field(None, max_length=80)
    remote: bool | None = None
    employment_type: EmploymentType | None = None
    summary: str | None = Field(None, max_length=600)
    details_url: DetailsUrl | None = None
    hiring_manager_user_id: str | None = None
    recruiter_user_id: str | None = None
    rule_id: str | None = None
    ats_connection_id: str | None = None
    resume_required: bool | None = None
    status: Literal["draft", "open", "paused", "closed"] | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    program_id: str
    source: str
    external_ref: str | None
    title: str
    department: str | None
    city: str | None
    remote: bool
    employment_type: str
    summary: str | None
    details_url: str | None
    hiring_manager_user_id: str | None
    recruiter_user_id: str | None
    rule_id: str | None
    ats_connection_id: str | None
    resume_required: bool
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    version: int
    reward: Money | None = None
    campaign_id: str | None = None
    active_links: int = 0
    open_referrals: int = 0


class JobBulkIn(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal["close", "pause", "open", "set_rule", "set_program"]
    rule_id: str | None = None
    program_id: str | None = None
    preview: bool = False


class BulkItem(BaseModel):
    id: str
    ok: bool
    problem: str | None = None
    active_links: int | None = None
    open_referrals: int | None = None


class BulkOut(BaseModel):
    items: list[BulkItem]
    preview: bool = False


class JobImportIn(BaseModel):
    source: Literal["csv", "kadr", "core", "fori"] = "csv"
    program_id: str
    file_id: str | None = None
    suggestion_ids: list[str] = Field(default_factory=list, max_length=500)
    suggestion_versions: dict[str, Annotated[int, Field(ge=1, strict=True)]] | None = Field(
        None, max_length=500, description="Versions seen for the full set of selected IDs."
    )
    dry_run: bool = Field(
        True,
        description="True checks the selection without creating drafts. If omitted, CSV "
        "defaults to preview and partner suggestions retain the original draft import behavior.",
    )

    @model_validator(mode="after")
    def chosen_jobs(self) -> JobImportIn:
        if self.source == "csv":
            if self.suggestion_ids or self.suggestion_versions is not None:
                raise ValueError("CSV imports cannot contain suggestions")
            return self
        selected = set(self.suggestion_ids)
        if self.file_id is not None or not selected or len(selected) != len(self.suggestion_ids):
            raise ValueError("Choose distinct suggestions from one source")
        if self.suggestion_versions is not None and self.suggestion_versions.keys() != selected:
            raise ValueError("Provide the version of every selected suggestion")
        return self


class ImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    status: str
    dry_run: bool
    rows_total: int
    rows_ok: int
    rows_failed: int
    errors: list[dict[str, object]]
    error_file_id: str | None
    created_at: datetime
    finished_at: datetime | None


class UploadIn(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    content_type: str = Field("text/csv", max_length=100)
    size: int = Field(gt=0, le=10 * 1024 * 1024)


class UploadOut(BaseModel):
    file_id: str
    upload_url: str
    expires_at: datetime


class JobStats(BaseModel):
    job_id: str
    unique_clicks: int
    form_starts: int
    confirmed: int
    in_review: int
    interviewing: int
    hired: int
    not_selected: int
    by_channel: dict[str, int]


AnnounceChannel = Literal["bale", "telegram", "push", "in_app", "email"]


def default_channels() -> list[AnnounceChannel]:
    return ["bale", "telegram", "in_app"]


class CampaignIn(BaseModel):
    program_id: str
    name: str = Field(min_length=2, max_length=120)
    job_ids: list[str] = Field(min_length=1, max_length=200)
    multiplier: Decimal | None = Field(None, ge=1, le=5, decimal_places=2)
    bonus: MoneyIn | None = None
    starts_at: PlausibleDatetime
    ends_at: PlausibleDatetime
    announcement: str | None = Field(None, max_length=500)
    channels: list[AnnounceChannel] = Field(default_factory=default_channels)

    @model_validator(mode="after")
    def _one_boost(self) -> CampaignIn:
        if (self.multiplier is None) == (self.bonus is None):
            raise ValueError("set exactly one of multiplier or bonus")
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class CampaignPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    job_ids: list[str] | None = Field(None, min_length=1, max_length=200)
    multiplier: Decimal | None = Field(None, ge=1, le=5, decimal_places=2)
    bonus: MoneyIn | None = None
    starts_at: PlausibleDatetime | None = None
    ends_at: PlausibleDatetime | None = None
    announcement: str | None = Field(None, max_length=500)
    channels: list[AnnounceChannel] | None = None


class CampaignOut(BaseModel):
    id: str
    program_id: str
    name: str
    job_ids: list[str]
    multiplier: str | None
    bonus: Money | None
    starts_at: datetime
    ends_at: datetime
    announcement: str | None
    channels: list[str]
    status: Literal["scheduled", "active", "ended", "cancelled"]
    announced_at: datetime | None
    ended_reason: str | None
    version: int
    created_at: datetime
    overlaps: list[str] = Field(default_factory=list)
    bonus_warning: Literal["too_low", "too_high"] | None = Field(
        None, description="The bonus is unusual: it may miss a unit or be in Rials"
    )


class EndIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AnnounceIn(BaseModel):
    confirm: bool = False


class AnnounceOut(BaseModel):
    recipients: int
    sent: bool
    next_allowed_at: datetime | None = None


class CampaignStats(BaseModel):
    campaign_id: str
    links: int
    referrals: int
    hires: int
    baseline_links_per_week: float
    baseline_referrals_per_week: float
    baseline_hires_per_week: float
    weeks: float
    extra_reward_per_hire: Money | None
