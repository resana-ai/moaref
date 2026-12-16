"""Rewards, their append-only history, payroll batches and mappings, points and the leaderboard."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, TenantMixin, TimestampMixin, VersionMixin, utcnow


class Reward(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "rewards"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    referral_id: Mapped[str] = mapped_column(String(40), unique=True)
    member_id: Mapped[str] = mapped_column(String(40), index=True)
    program_id: Mapped[str] = mapped_column(String(40))
    rule_id: Mapped[str | None] = mapped_column(String(40))
    campaign_id: Mapped[str | None] = mapped_column(String(40))
    amount_irr: Mapped[int] = mapped_column(BigInteger)
    amount_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending_probation")
    hire_date: Mapped[date]
    eligible_at: Mapped[date]
    eligibility_source: Mapped[str] = mapped_column(String(10), default="rule")
    employment_confirmed_by: Mapped[str | None] = mapped_column(String(80))
    employment_confirmed_at: Mapped[datetime | None]
    approved_by: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(String(1000))
    payroll_batch_id: Mapped[str | None] = mapped_column(String(40))
    hold: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    attention: Mapped[str | None] = mapped_column(String(30))  # flagged for an HR decision
    paid_at: Mapped[datetime | None]

    __table_args__ = (Index("ix_rewards_due", "tenant_id", "status", "eligible_at"),)


class RewardEvent(TenantMixin, Base):
    __tablename__ = "reward_events"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    reward_id: Mapped[str] = mapped_column(String(40), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    actor_type: Mapped[str] = mapped_column(String(10))  # user | agent | system
    actor_id: Mapped[str | None] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(String(1000))
    amount_before_irr: Mapped[int | None] = mapped_column(BigInteger)
    amount_after_irr: Mapped[int | None] = mapped_column(BigInteger)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class PayrollMapping(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "payroll_mappings"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    format: Mapped[str] = mapped_column(String(4), default="csv")
    encoding: Mapped[str] = mapped_column(String(14), default="utf8_bom")
    amount_unit: Mapped[str] = mapped_column(String(3), default="IRR")
    date_format: Mapped[str] = mapped_column(String(10), default="jalali")
    columns: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    payroll_item_code: Mapped[str] = mapped_column(String(40), default="")


class PayrollBatch(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "payroll_batches"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    period: Mapped[str] = mapped_column(String(7))  # Jalali month, 1405-08
    batch_version: Mapped[int] = mapped_column(Integer, default=1)
    reward_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    total_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    mapping_id: Mapped[str | None] = mapped_column(String(40))
    mapping_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    file_id: Mapped[str | None] = mapped_column(String(80))
    file_name: Mapped[str | None] = mapped_column(String(120))
    checksum: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default="draft")
    exported_by: Mapped[str | None] = mapped_column(String(80))
    exported_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    paid_exceptions: Mapped[list[str]] = mapped_column(JSONB, default=list)

    __table_args__ = (
        UniqueConstraint("tenant_id", "period", "batch_version", name="uq_payroll_batch"),
    )


class PointsEntry(TenantMixin, Base):
    """Append-only points ledger: quality milestones and reasoned adjustments only."""

    __tablename__ = "points_entries"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40), index=True)
    referral_id: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(20))
    points: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(String(300))
    at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        Index(
            "uq_points_milestone",
            "tenant_id",
            "referral_id",
            "reason",
            unique=True,
            postgresql_where="reason <> 'adjustment'",
        ),
    )


class LeaderboardEntry(TenantMixin, Base):
    """Refreshed every five minutes from the ledger; only members who opted in appear."""

    __tablename__ = "leaderboard_entries"

    tenant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    period: Mapped[str] = mapped_column(String(16), primary_key=True)  # month:1405-08 | all
    member_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    points: Mapped[int] = mapped_column(Integer)
    rank: Mapped[int] = mapped_column(Integer)
    refreshed_at: Mapped[datetime] = mapped_column(default=utcnow)
