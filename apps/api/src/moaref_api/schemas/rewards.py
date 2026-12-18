from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from moaref_api.schemas.common import JalaliMonth, PlausibleDate
from moaref_common.money import Money, MoneyIn

RewardStatus = Literal[
    "pending_probation", "eligible", "approved", "rejected", "exported", "paid", "void"
]


class RewardOut(BaseModel):
    id: str
    status: RewardStatus
    referral_id: str
    member_id: str
    referrer_name: str | None
    job_title: str | None
    program_id: str
    amount: Money
    amount_snapshot: dict[str, object]
    hire_date: date
    eligible_at: date
    eligibility_source: str
    employment_confirmed_by: str | None
    employment_confirmed_at: datetime | None
    approved_by: str | None
    approved_at: datetime | None
    reason: str | None
    payroll_batch_id: str | None
    hold: dict[str, object] | None
    attention: str | None
    version: int
    created_at: datetime


class RewardDetail(RewardOut):
    history: list[dict[str, object]]
    flags: list[str]
    panel_exclusion: str | None
    relationship: dict[str, object] | None


class ForecastSum(BaseModel):
    """How many rewards and how much money."""

    count: int
    amount: Money


class ForecastMonth(BaseModel):
    month: str = Field(description="Jalali month, e.g. 1405-08", examples=["1405-08"])
    starts_on: date
    ends_on: date
    current: bool
    paid: ForecastSum = Field(description="Paid in this month")
    expected: ForecastSum = Field(description="Probation ends in this month and nothing holds it")
    on_hold: ForecastSum = Field(description="Probation ends in this month, but a hold is active")


class RewardForecast(BaseModel):
    """Rewards that exist, placed in time; nothing is estimated."""

    today: date
    months: list[ForecastMonth]
    pipeline: dict[Literal["eligible", "approved", "exported"], ForecastSum] = Field(
        description="Past probation and not paid yet: owed now"
    )
    upcoming: ForecastSum = Field(description="Still in probation, due inside the window")
    overdue: ForecastSum = Field(description="Probation ended; employment is not confirmed yet")
    on_hold: ForecastSum = Field(description="Still in probation with an active hold")
    later: ForecastSum = Field(description="Due after the last month shown")
    paid_this_year: ForecastSum


class RewardPatch(BaseModel):
    amount: MoneyIn | None = None
    eligible_at: PlausibleDate | None = None
    reason: str = Field(min_length=3, max_length=1000)


class NoteIn(BaseModel):
    note: str | None = Field(None, max_length=1000)


class ConfirmEmploymentIn(BaseModel):
    both_employed: bool = True
    note: str | None = Field(None, max_length=1000)


class DecisionReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


class BulkRewardsIn(BaseModel):
    reward_ids: list[str] = Field(min_length=1, max_length=50)
    note: str | None = Field(None, max_length=1000)


class BulkResult(BaseModel):
    id: str
    ok: bool
    problem: str | None = None
    status: str | None = None


class BulkRewardsOut(BaseModel):
    items: list[BulkResult]


class PayrollBatchIn(BaseModel):
    period: JalaliMonth | None = Field(None, description="Jalali month; default: current")
    mapping_id: str | None = None


class PayrollBatchPatch(BaseModel):
    add_reward_ids: list[str] = Field(default_factory=list, max_length=2000)
    remove_reward_ids: list[str] = Field(default_factory=list, max_length=2000)
    mapping_id: str | None = None


class PayrollBatchOut(BaseModel):
    id: str
    period: str
    period_label: str
    batch_version: int
    status: Literal["draft", "exported", "paid", "reopened"]
    reward_ids: list[str]
    rewards: int
    total: Money
    mapping_id: str | None
    file_name: str | None
    checksum: str | None
    exported_by: str | None
    exported_at: datetime | None
    paid_at: datetime | None
    paid_exceptions: list[str]
    version: int
    created_at: datetime
    lines: list[dict[str, object]] = Field(default_factory=list)


class MarkPaidIn(BaseModel):
    except_reward_ids: list[str] = Field(default_factory=list, max_length=2000)


class FileUrlOut(BaseModel):
    url: str
    expires_in: int
    checksum: str | None = None
    file_name: str | None = None


class MappingColumn(BaseModel):
    source: Literal[
        "employee_code",
        "referrer_name",
        "amount",
        "payroll_item_code",
        "description",
        "period",
        "reward_id",
        "hire_date",
    ]
    header: str = Field(min_length=1, max_length=60)


class PayrollMappingIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    format: Literal["csv", "xlsx"] = "csv"
    encoding: Literal["utf8_bom", "windows_1256"] = "utf8_bom"
    amount_unit: Literal["IRR", "IRT"] = "IRR"
    date_format: Literal["jalali", "gregorian"] = "jalali"
    columns: list[MappingColumn] = Field(min_length=1, max_length=12)
    payroll_item_code: str = Field("", max_length=40)


class PayrollMappingPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    format: Literal["csv", "xlsx"] | None = None
    encoding: Literal["utf8_bom", "windows_1256"] | None = None
    amount_unit: Literal["IRR", "IRT"] | None = None
    date_format: Literal["jalali", "gregorian"] | None = None
    columns: list[MappingColumn] | None = Field(None, min_length=1, max_length=12)
    payroll_item_code: str | None = Field(None, max_length=40)


class PayrollMappingOut(BaseModel):
    id: str
    name: str
    format: str
    encoding: str
    amount_unit: str
    date_format: str
    columns: list[dict[str, str]]
    payroll_item_code: str
    version: int


class MappingPreviewOut(BaseModel):
    rows: list[list[str]]
    file_name: str
    content_base64: str


class PointsAdjustIn(BaseModel):
    points: int = Field(ge=-100, le=100)
    note: str = Field(min_length=3, max_length=300)


class LeaderboardRow(BaseModel):
    rank: int
    member_id: str
    name: str
    department: str | None
    points: int
    me: bool = False


class LeaderboardOut(BaseModel):
    period: str
    rows: list[LeaderboardRow]
    my_rank: int | None
    my_points: int
    opted_in: bool
