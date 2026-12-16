"""ATS connections and deliveries, imports, exports, hiring stats and saved views."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, TenantMixin, TimestampMixin, VersionMixin, utcnow


class JobCreationReceipt(TenantMixin, Base):
    """Only opaque request and authorization digests plus a pointer to the original job."""

    __tablename__ = "job_creation_receipts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    permission_hash: Mapped[str] = mapped_column(String(64))
    result_hash: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str] = mapped_column(String(40))
    job_version: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(index=True)


class AtsConnection(TenantMixin, TimestampMixin, VersionMixin, Base):
    __tablename__ = "ats_connections"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))  # kadr | core | webhook | email | csv | none
    endpoint: Mapped[str | None] = mapped_column(String(500))
    secret_enc: Mapped[str | None] = mapped_column(String(400))
    email_to: Mapped[str | None] = mapped_column(String(200))
    status_mapping: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    schedule: Mapped[str | None] = mapped_column(String(10))  # csv: daily | weekly
    health: Mapped[str] = mapped_column(String(10), default="unknown")
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_success_at: Mapped[datetime | None]


class Delivery(TenantMixin, Base):
    """Per-connection outbox: retried with exponential backoff for 24 hours, then ``failed``."""

    __tablename__ = "deliveries"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    referral_id: Mapped[str] = mapped_column(String(40), index=True)
    connection_id: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10))  # create | update | withdraw
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    last_http_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(500))
    delivered_at: Mapped[datetime | None]
    alerted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (Index("ix_deliveries_due", "status", "next_attempt_at"),)


class HiringStat(TenantMixin, Base):
    __tablename__ = "hiring_stats"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    period: Mapped[str] = mapped_column(String(7))
    total_hires: Mapped[int] = mapped_column(Integer)
    by_department: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    entered_by: Mapped[str] = mapped_column(String(80))
    entered_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (UniqueConstraint("tenant_id", "period", name="uq_hiring_stats"),)


class ImportJob(TenantMixin, Base):
    __tablename__ = "import_jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # members | jobs | ats_status
    connection_id: Mapped[str | None] = mapped_column(String(40))
    program_id: Mapped[str | None] = mapped_column(String(40))
    file_id: Mapped[str | None] = mapped_column(String(80))
    dry_run: Mapped[bool] = mapped_column(Boolean, default=True)
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_failed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    error_file_id: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="queued")
    send_invites: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]


class ExportJob(TenantMixin, Base):
    __tablename__ = "export_jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # referrals | rewards | members | report
    format: Mapped[str] = mapped_column(String(4), default="csv")
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    include_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    file_id: Mapped[str | None] = mapped_column(String(80))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(10), default="queued")
    requested_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SavedView(TenantMixin, Base):
    __tablename__ = "saved_views"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(80))
    resource: Mapped[str] = mapped_column(String(12))
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Activity(TenantMixin, Base):
    """The product's own activity view for ``owner``/``admin`` (product doc §3 "audit").

    Every entry is also sent to Core's tamper-evident audit log; ``details`` holds no personal data.
    """

    __tablename__ = "activity"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    actor: Mapped[str] = mapped_column(String(80))
    agent: Mapped[str | None] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (Index("ix_activity_tenant_at", "tenant_id", "at"),)
