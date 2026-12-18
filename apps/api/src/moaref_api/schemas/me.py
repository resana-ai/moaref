from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from moaref_api.schemas.common import MAX_INT, Me
from moaref_common.money import Money


class ProgramMembership(BaseModel):
    id: str
    name: str
    status: str
    terms_version: int
    accepted: bool
    terms_url: str | None
    leaderboard_enabled: bool
    direct_referral_enabled: bool


class MemberSelf(BaseModel):
    id: str
    name: str
    department: str | None
    employee_code: str | None
    status: str
    joined_at: datetime | None


class Preferences(BaseModel):
    show_name_on_links: bool = False
    leaderboard_opt_in: bool = False
    channels: list[Literal["bale", "telegram", "in_app", "email", "push"]] = Field(
        default_factory=list
    )
    language: Literal["fa", "en"] = "fa"


class MeOut(Me):
    """The caller in this organisation: HR roles for the panel and, for referrers, their
    membership, terms, connected bots and today's direct-referral allowance."""

    roles: list[str]
    member: MemberSelf | None = None
    programs: list[ProgramMembership] = Field(default_factory=list)
    channels: dict[str, bool] = Field(default_factory=dict)
    bots: list[Literal["bale", "telegram"]] = Field(
        default_factory=list, description="Messengers whose bot the organisation connected"
    )
    preferences: Preferences | None = None
    daily_direct_remaining: int | None = None


class TermsAcceptIn(BaseModel):
    program_id: str
    version: int = Field(ge=1, le=MAX_INT)


class CampaignBrief(BaseModel):
    id: str
    name: str
    ends_at: datetime
    multiplier: str | None
    bonus: Money | None


class LinkBrief(BaseModel):
    id: str
    url: str
    code: str


class MyJobOut(BaseModel):
    job_id: str
    program_id: str
    title: str
    department: str | None
    city: str | None
    remote: bool
    employment_type: str
    summary: str | None
    details_url: str | None
    reward: Money | None
    campaign: CampaignBrief | None
    my_link: LinkBrief | None


class ShareLinkIn(BaseModel):
    job_id: str
    campaign_id: str | None = None
    show_name: bool | None = Field(None, description="Default: the member's preference")


class LinkStats(BaseModel):
    clicks: int
    unique_visitors: int
    form_starts: int
    referrals: int
    hires: int
    by_channel: dict[str, int]


class ShareLinkOut(BaseModel):
    id: str
    job_id: str
    job_title: str
    campaign_id: str | None
    code: str
    url: str
    card_urls: dict[str, str]
    qr_url: str
    share_text_fa: str
    share_intents: dict[str, str]
    show_name: bool
    revoked_at: datetime | None
    created_at: datetime
    stats: LinkStats | None = None


class CardOut(BaseModel):
    square_url: str
    story_url: str
    qr_url: str
    share_text_fa: str


class PointsRow(BaseModel):
    reason: str
    points: int
    referral_id: str | None
    note: str | None
    at: datetime


class RewardReceipt(BaseModel):
    """Only the referrer's own figures and safe next steps, never the internal hold note."""

    milestone: Literal["hire", "probation", "hr_date"]
    base: Money | None
    multiplier: str | None
    bonus: Money | None
    calculated: Money | None
    blocker: (
        Literal[
            "appeal",
            "relationship",
            "review",
            "probation",
            "confirmation",
            "approval",
            "payroll",
            "payment",
        ]
        | None
    )


class MyReward(BaseModel):
    id: str
    referral_id: str
    job_title: str | None
    status: str
    amount: Money
    eligible_at: date
    on_hold: bool
    paid_at: datetime | None
    reason: str | None
    receipt: RewardReceipt
    can_appeal_rejection: bool = False


class MyRewardsOut(BaseModel):
    rewards: list[MyReward]
    points_total: int
    points: list[PointsRow]
    totals: dict[str, Money]


class ChannelLinkIn(BaseModel):
    channel: Literal["bale", "telegram"]


class ChannelLinkOut(BaseModel):
    channel: str
    deep_link: str
    expires_at: datetime
