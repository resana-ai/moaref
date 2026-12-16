"""Tables every Resana product has: the transactional outbox, the consumer de-duplication log, and
the tombstones of erased accounts and closed organisations (no tenant scope: checked before one is
set)."""

from datetime import datetime

from sqlalchemy import Index, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, utcnow


class OutboxEvent(Base):
    """Written in the same transaction as the change; the relay publishes it (handbook §6.7)."""

    __tablename__ = "outbox"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # CloudEvents id (evt_…)
    topic: Mapped[str] = mapped_column(String(120))  # e.g. moaref.thing or core.audit.ingest
    key: Mapped[str] = mapped_column(String(80))  # partition key = entity id
    payload: Mapped[bytes] = mapped_column(LargeBinary)  # structured CloudEvent JSON, ids only
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    # set aside (``events.aside``): "deletion" (about a person's data) or "entry"
    refused: Mapped[str | None] = mapped_column(String(20), default=None)

    __table_args__ = (
        Index("ix_outbox_unpublished", "created_at", postgresql_where="published_at IS NULL"),
        Index("ix_outbox_refused", "refused", postgresql_where="refused IS NOT NULL"),
    )


class ProcessedEvent(Base):
    """``INSERT … ON CONFLICT DO NOTHING`` makes every consumer idempotent."""

    __tablename__ = "processed_events"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    consumer: Mapped[str] = mapped_column(String(80), primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(default=utcnow)


class ErasedUser(Base):
    """Core erased this Resana account (``core.user.deleted``). Written before the erasure, in the
    same transaction: replays, retries, late events and old tokens never bring the person back."""

    __tablename__ = "erased_users"

    user_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    erased_at: Mapped[datetime]
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow)
    counts: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)


class ClosedOrg(Base):
    """An owner closed the organisation at Core (``core.org.closed``): Moaref stops serving it."""

    __tablename__ = "closed_orgs"

    tenant_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    closed_at: Mapped[datetime]
    recorded_at: Mapped[datetime] = mapped_column(default=utcnow)
