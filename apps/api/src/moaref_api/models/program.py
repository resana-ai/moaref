"""Programs, reward rules, versioned terms, organisation settings, referable jobs and campaigns."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, TenantMixin, TimestampMixin, VersionMixin, utcnow


class OrgSettings(TenantMixin, VersionMixin, Base):
    """Organisation-level settings (product doc §3 "settings"); one row per tenant."""

    __tablename__ = "org_settings"

    tenant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    daily_direct_limit: Mapped[int] = mapped_column(Integer, default=10)
    default_ats_connection_id: Mapped[str | None] = mapped_column(String(40))
    payroll_cutoff_day: Mapped[int] = mapped_column(Integer, default=20)
    payroll_mapping_id: Mapped[str | None] = mapped_column(String(40))
    stale_referral_days: Mapped[int] = mapped_column(Integer, default=5)
    retention_months: Mapped[int] = mapped_column(Integer, default=12)
    branding: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    hr_digest: Mapped[str] = mapped_column(String(10), default="daily")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Program(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "programs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="draft")
    eligible_scope: Mapped[dict[str, Any]] = mapped_column(JSONB, default=lambda: {"all": True})
    exclusions: Mapped[list[str]] = mapped_column(
        JSONB, default=lambda: ["job_recruiter", "hiring_manager"]
    )
    default_rule_id: Mapped[str | None] = mapped_column(String(40))
    ownership_days: Mapped[int] = mapped_column(Integer, default=365)
    left_referrer_policy: Mapped[str] = mapped_column(String(16), default="hr_decides")
    referrer_visibility: Mapped[str] = mapped_column(String(16), default="hr_only")
    direct_referral_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    link_carry_over: Mapped[bool] = mapped_column(Boolean, default=True)
    leaderboard_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    panel_exclusion_attested: Mapped[bool] = mapped_column(Boolean, default=False)
    terms_version: Mapped[int] = mapped_column(Integer, default=0)  # 0 = nothing published yet
    valid_from: Mapped[date | None]
    valid_to: Mapped[date | None]
    created_by: Mapped[str | None] = mapped_column(String(80))


class RewardRule(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "reward_rules"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    program_id: Mapped[str] = mapped_column(String(40), index=True)
    scope: Mapped[str] = mapped_column(String(16), default="default")
    department: Mapped[str | None] = mapped_column(String(120))
    job_id: Mapped[str | None] = mapped_column(String(40))
    amount_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    requires_probation: Mapped[bool] = mapped_column(Boolean, default=True)
    default_probation_days: Mapped[int] = mapped_column(Integer, default=90)
    both_employed_required: Mapped[bool] = mapped_column(Boolean, default=True)
    points: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)


class TermsVersion(TenantMixin, Base):
    """Published terms are immutable; a new version can require re-acceptance."""

    __tablename__ = "terms_versions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    program_id: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    body_md: Mapped[str] = mapped_column(Text)
    change_summary: Mapped[str | None] = mapped_column(String(500))
    requires_reacceptance: Mapped[bool] = mapped_column(Boolean, default=False)
    published_by: Mapped[str] = mapped_column(String(80))
    published_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (UniqueConstraint("program_id", "version", name="uq_terms_version"),)


class TermsAcceptance(TenantMixin, Base):
    __tablename__ = "terms_acceptances"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40))
    program_id: Mapped[str] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(16), default="web")
    accepted_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        UniqueConstraint("member_id", "program_id", "version", name="uq_terms_acceptance"),
    )


class ReferableJob(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "referable_jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    program_id: Mapped[str] = mapped_column(String(40), index=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")
    external_ref: Mapped[str | None] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120))
    department: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(80))
    remote: Mapped[bool] = mapped_column(Boolean, default=False)
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    summary: Mapped[str | None] = mapped_column(String(600))
    details_url: Mapped[str | None] = mapped_column(String(500))
    hiring_manager_user_id: Mapped[str | None] = mapped_column(String(80))
    recruiter_user_id: Mapped[str | None] = mapped_column(String(80))
    rule_id: Mapped[str | None] = mapped_column(String(40))
    ats_connection_id: Mapped[str | None] = mapped_column(String(40))
    resume_required: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    search: Mapped[str] = mapped_column(Text, default="")  # normalised title/department/city

    __table_args__ = (
        Index("ix_jobs_tenant_status", "tenant_id", "status"),
        Index(
            "uq_jobs_external",
            "tenant_id",
            "source",
            "external_ref",
            unique=True,
            postgresql_where="external_ref IS NOT NULL",
        ),
    )


class Campaign(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    program_id: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(120))
    job_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    multiplier: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    bonus_irr: Mapped[int | None] = mapped_column(BigInteger)
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    announcement: Mapped[str | None] = mapped_column(String(500))
    channels: Mapped[list[str]] = mapped_column(JSONB, default=lambda: ["bale", "in_app"])
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    announced_at: Mapped[datetime | None]
    reminder_sent_at: Mapped[datetime | None]
    ended_reason: Mapped[str | None] = mapped_column(String(300))
