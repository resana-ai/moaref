"""Referrals and everything decided about them: history, duplicates, conflicts, invites, notes,
appeals."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, TenantMixin, TimestampMixin, VersionMixin, utcnow


class Referral(TenantMixin, TimestampMixin, VersionMixin, Base):
    """Candidate contact data is encrypted (``candidate_enc``) and searchable only through keyed
    hashes. Until the candidate confirms (``pending_candidate``) nothing about them reaches HR."""

    __tablename__ = "referrals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    program_id: Mapped[str] = mapped_column(String(40))
    job_id: Mapped[str] = mapped_column(String(40))
    referrer_member_id: Mapped[str] = mapped_column(String(40), index=True)
    link_id: Mapped[str | None] = mapped_column(String(40))
    campaign_id: Mapped[str | None] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(8))  # link | direct | mcp
    candidate_enc: Mapped[str | None] = mapped_column(Text)  # {"name","mobile","email"} AES-GCM
    candidate_display: Mapped[str | None] = mapped_column(String(80))  # «سینا م.»
    name_index: Mapped[list[str]] = mapped_column(JSONB, default=list)
    mobile_key: Mapped[str | None] = mapped_column(String(64))
    email_key: Mapped[str | None] = mapped_column(String(64))
    candidate_resana_user_id: Mapped[str | None] = mapped_column(String(80))
    resume_file_id: Mapped[str | None] = mapped_column(String(80))
    extraction: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    relationship: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    endorsement_enc: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    referrer_can_see_status: Mapped[bool] = mapped_column(Boolean, default=True)
    consent: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    credit: Mapped[str | None] = mapped_column(String(10))
    ats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    duplicate_state: Mapped[str] = mapped_column(String(10), default="none")
    review_owner_user_id: Mapped[str | None] = mapped_column(String(80))
    share_channel: Mapped[str | None] = mapped_column(String(12))
    status_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    referred_at: Mapped[datetime] = mapped_column(default=utcnow)
    confirmed_at: Mapped[datetime | None]
    status_changed_at: Mapped[datetime] = mapped_column(default=utcnow)
    closed_at: Mapped[datetime | None]
    hire_date: Mapped[date | None]
    retention_until: Mapped[datetime | None]
    anonymized: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        Index("ix_referrals_mobile_key", "tenant_id", "mobile_key", "referred_at"),
        Index("ix_referrals_email_key", "tenant_id", "email_key", "referred_at"),
        Index("ix_referrals_status_job", "tenant_id", "status", "job_id"),
        Index("ix_referrals_owner", "tenant_id", "review_owner_user_id", "status"),
        Index("ix_referrals_name_index", "name_index", postgresql_using="gin"),
    )


class ReferralStatusChange(TenantMixin, Base):
    __tablename__ = "referral_status_changes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    referral_id: Mapped[str] = mapped_column(String(40), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(10))  # ats | hr | candidate | system
    actor: Mapped[str | None] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(String(500))
    notified: Mapped[bool] = mapped_column(Boolean, default=False)
    undone: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(default=utcnow)

    # the worker tells referrers about changes HR can no longer undo (10 minutes)
    __table_args__ = (
        Index("ix_status_changes_unnotified", "at", postgresql_where="notified = false"),
    )


class DuplicateDecision(TenantMixin, Base):
    __tablename__ = "duplicate_decisions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    referral_id: Mapped[str] = mapped_column(String(40), index=True)
    matched_referral_id: Mapped[str | None] = mapped_column(String(40))
    signals: Mapped[list[str]] = mapped_column(JSONB, default=list)
    outcome: Mapped[str] = mapped_column(String(16))  # duplicate | not_duplicate | suggested
    decided_by: Mapped[str] = mapped_column(String(80))  # user id or "system"
    reason: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class ConflictCheck(TenantMixin, Base):
    __tablename__ = "conflict_checks"

    referral_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    review_state: Mapped[str] = mapped_column(String(10), default="pending")
    review_reason: Mapped[str | None] = mapped_column(String(1000))
    reviewed_by: Mapped[str | None] = mapped_column(String(80))
    panel_exclusion: Mapped[str] = mapped_column(String(18), default="pending")
    confirmed_by: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class CandidateInvite(TenantMixin, Base):
    __tablename__ = "candidate_invites"

    referral_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    channel: Mapped[str] = mapped_column(String(8), default="sms")
    sent_at: Mapped[datetime] = mapped_column(default=utcnow)
    reminder_sent_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    delivery_status: Mapped[str] = mapped_column(String(12), default="queued")
    reported_unwanted: Mapped[bool] = mapped_column(Boolean, default=False)


class ReferralNote(TenantMixin, Base):
    __tablename__ = "referral_notes"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    referral_id: Mapped[str] = mapped_column(String(40), index=True)
    author_user_id: Mapped[str] = mapped_column(String(80))
    body_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Appeal(TenantMixin, TimestampMixin, Base):
    __tablename__ = "appeals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40), index=True)
    subject: Mapped[str] = mapped_column(String(20))  # credit | reward_rejection | reward_amount
    referral_id: Mapped[str | None] = mapped_column(String(40))
    reward_id: Mapped[str | None] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(String(2000))
    supporting_info_enc: Mapped[str | None] = mapped_column(Text)
    review_due_on: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(10), default="open")
    decided_by: Mapped[str | None] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(String(1000))
    decided_at: Mapped[datetime | None]
    decision_ref: Mapped[str] = mapped_column(String(80))  # one appeal per decision

    __table_args__ = (Index("uq_appeals_decision", "tenant_id", "decision_ref", unique=True),)


class Suppression(TenantMixin, Base):
    """«نه، ممنون»: no message from this organisation to this contact for 12 months. Core's
    ``comms`` enforces it for every product; this mirror lets Moaref refuse before sending."""

    __tablename__ = "suppressions"

    contact_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    until: Mapped[datetime]
    reason: Mapped[str] = mapped_column(String(20))


class PendingUpload(TenantMixin, Base):
    """A résumé uploaded before the candidate confirmed: deleted after 24 hours unless used."""

    __tablename__ = "pending_uploads"

    file_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    link_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
