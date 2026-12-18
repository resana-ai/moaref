from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from moaref_api.schemas.common import PlausibleDate
from moaref_common.money import Money

RelationshipKind = Literal[
    "former_colleague", "friend", "classmate", "family", "acquaintance", "other"
]
ReferralStatus = Literal[
    "pending_candidate",
    "declined",
    "expired",
    "submitted",
    "in_review",
    "interviewing",
    "offer",
    "hired",
    "not_selected",
    "withdrawn",
    "duplicate",
]
CoarseStatus = Literal[
    "pending_candidate", "received", "in_review", "interviewing", "hired", "closed", "hidden"
]


class CandidateIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    mobile: str = Field(min_length=6, max_length=32)


class DirectReferralIn(BaseModel):
    job_id: str
    candidate: CandidateIn
    relationship: RelationshipKind | None = None
    relationship_note: str | None = Field(None, max_length=200)
    endorsement: str | None = Field(None, max_length=1000)
    channel: Literal["sms"] = "sms"


class JobRef(BaseModel):
    id: str
    title: str


class DirectReferralOut(BaseModel):
    id: str
    status: ReferralStatus
    job: JobRef
    candidate: dict[str, str]
    invite: dict[str, object]
    reward_preview: dict[str, object] | None
    daily_direct_remaining: int


class RelationshipIn(BaseModel):
    relationship: RelationshipKind
    note: str | None = Field(None, max_length=200)


class MyAppeal(BaseModel):
    """Own appeal receipt. Reviewer identities and internal notes stay private."""

    id: str
    subject: str
    status: Literal["open", "upheld", "dismissed"]
    created_at: datetime
    review_due_on: date | None
    decided_at: datetime | None
    reason: str | None
    body: str
    supporting_info: str | None


class MyReferralOut(BaseModel):
    """What a referrer sees: never the resume, contact, offer or rejection reason."""

    id: str
    job: JobRef
    candidate_display_name: str | None
    mode: str
    coarse_status: CoarseStatus
    relationship: RelationshipKind | None
    needs_relationship: bool
    credit: str | None
    reward: dict[str, object] | None
    points: int
    referred_at: datetime
    timeline: list[dict[str, object]] = Field(default_factory=list)
    can_cancel: bool = False
    can_appeal: list[str] = Field(default_factory=list)
    appeals: list[MyAppeal] = Field(default_factory=list)


class ReferralListItem(BaseModel):
    id: str
    status: ReferralStatus
    coarse_status: CoarseStatus
    job: JobRef
    candidate: dict[str, object]
    referrer: dict[str, object] | None
    mode: str
    relationship: dict[str, object] | None
    flags: list[str]
    duplicate_state: str
    review_owner_user_id: str | None
    ats: dict[str, object] | None
    referred_at: datetime
    confirmed_at: datetime | None
    days_in_status: int


class ReferralDetail(ReferralListItem):
    endorsement: str | None
    has_resume: bool
    extraction: dict[str, object] | None
    conflict: dict[str, object] | None
    history: list[dict[str, object]]
    reward: dict[str, object] | None
    hire_date: date | None
    version: int
    can_undo: bool


class StatusChangeIn(BaseModel):
    status: Literal["in_review", "interviewing", "offer", "hired", "not_selected"]
    reason: str | None = Field(None, max_length=500)
    hire_date: PlausibleDate | None = None
    probation_end: PlausibleDate | None = Field(
        None, description="From the person's contract; overrides the rule"
    )


class DuplicateDecisionIn(BaseModel):
    outcome: Literal["duplicate", "not_duplicate", "credit_this"]
    reason: str = Field(min_length=20, max_length=1000)
    matched_referral_id: str | None = None


class PanelExclusionIn(BaseModel):
    method: Literal["ats_enforced", "program_attested", "hr_confirmed"]
    note: str | None = Field(None, max_length=500)


class ConflictReviewIn(BaseModel):
    decision: Literal["confirmed", "dismissed"]
    reason: str = Field(min_length=3, max_length=1000)


class AssignIn(BaseModel):
    user_id: str | None


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class NoteOut(BaseModel):
    id: str
    author_user_id: str
    body: str
    created_at: datetime


class ReferralBulkIn(BaseModel):
    referral_ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal["status", "resend", "assign"]
    status: Literal["in_review", "interviewing", "not_selected"] | None = None
    reason: str | None = Field(None, max_length=500)
    user_id: str | None = None


class ResumeUrlOut(BaseModel):
    url: str
    expires_in: int = 60


class QueueItem(BaseModel):
    kind: Literal["duplicate_suggested", "conflict", "relationship_flagged"]
    referral_id: str
    job: JobRef
    flags: list[str]
    since: datetime


class AppealIn(BaseModel):
    subject: Literal["credit", "reward_rejection", "reward_amount"]
    referral_id: str | None = None
    reward_id: str | None = None
    body: str = Field(min_length=10, max_length=2000)
    supporting_info: str | None = Field(default=None, max_length=4000)


class AppealOut(BaseModel):
    id: str
    member_id: str
    subject: str
    referral_id: str | None
    reward_id: str | None
    body: str
    status: Literal["open", "upheld", "dismissed"]
    reason: str | None
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime
    supporting_info: str | None = None
    review_due_on: date | None = None


class AppealDecisionIn(BaseModel):
    decision: Literal["upheld", "dismissed"]
    reason: str = Field(min_length=3, max_length=1000)


# --- public (candidate) ----------------------------------------------------------------------


class LandingOut(BaseModel):
    state: Literal["open", "job_closed", "program_paused", "link_inactive"]
    company: dict[str, object]
    job: dict[str, object] | None
    referrer_name: str | None
    alternatives: list[dict[str, object]] = Field(default_factory=list)
    resume_required: bool = True
    consent: dict[str, object] | None = None


class ResumeUploadIn(BaseModel):
    filename: str | None = Field(None, max_length=200)
    content_type: (
        Literal[
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "image/jpeg",
            "image/png",
        ]
        | None
    ) = None
    size: int | None = Field(None, gt=0, le=10 * 1024 * 1024)
    file_id: str | None = Field(None, description="After uploading: ask for the pre-filled fields")


class ResumeUploadOut(BaseModel):
    file_id: str
    upload_url: str | None = None
    expires_at: datetime | None = None
    fields: dict[str, object] | None = None
    prefill_available: bool = True


class ApplyIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str | None = Field(None, max_length=200)
    resume_file_id: str | None = None
    job_id: str | None = Field(
        None, description="Another open job of the same program, when the link's job closed"
    )
    consent: Literal[True]
    referrer_can_see_status: bool = True
    channel: str | None = Field(None, max_length=12)


class ApplyOut(BaseModel):
    referral_id: str
    status: ReferralStatus
    job: JobRef


class InvitationOut(BaseModel):
    state: Literal["pending", "confirmed", "declined", "expired", "cancelled"]
    company: dict[str, object]
    job: dict[str, object] | None
    referrer_name: str | None
    relationship: RelationshipKind | None
    candidate_name: str | None
    expires_at: datetime | None
    resume_required: bool
    consent: dict[str, object] | None


class InvitationConfirmIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str | None = Field(None, max_length=200)
    resume_file_id: str | None = None
    consent: Literal[True]
    referrer_can_see_status: bool = True
    relationship_incorrect: bool = False


class CandidateStatusOut(BaseModel):
    referral_id: str
    company: dict[str, object]
    job: JobRef
    status: ReferralStatus
    shared: dict[str, object]
    destination: str
    delivered: bool
    referrer_can_see_status: bool
    referred_at: datetime


class OtpOut(BaseModel):
    otp_id: str
    expires_at: datetime
    destination_masked: str


class OtpProof(BaseModel):
    otp_id: str
    code: str = Field(min_length=4, max_length=8)


class CandidatePreferencesIn(OtpProof):
    referrer_can_see_status: bool


class DataRequestIn(OtpProof):
    kind: Literal["export", "erase"]


class DataRequestOut(BaseModel):
    kind: str
    download_url: str | None = None
    erased: bool = False


class RewardBrief(BaseModel):
    status: str
    amount: Money | None
