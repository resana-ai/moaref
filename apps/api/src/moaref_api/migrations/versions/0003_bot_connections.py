"""The organisation's bot through Core: its connection, and the updates Moaref took.

Bale and Telegram bots are connected at Resana Core (``POST /connections``, kind
``messenger_bot``); Core keeps their tokens and delivers their updates to ``POST
/v1/hooks/messenger``. Both tables are tenant-scoped with FORCE ROW LEVEL SECURITY.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 06:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from moaref_api.migrations.rls import disable_rls, enable_rls

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bot_connections",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("provider", sa.String(length=10), nullable=False),
        sa.Column("bot_username", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=True),
        sa.Column("connected_by", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tenant_id", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_bot_connections_tenant_id"), "bot_connections", ["tenant_id"], unique=False
    )
    op.create_index(
        "uq_bot_connections_live",
        "bot_connections",
        ["tenant_id", "provider"],
        unique=True,
        postgresql_where="revoked_at IS NULL",
    )
    op.create_table(
        "bot_updates",
        sa.Column("connection_id", sa.String(length=40), nullable=False),
        sa.Column("update_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("connection_id", "update_id"),
    )
    op.create_index(
        op.f("ix_bot_updates_received_at"), "bot_updates", ["received_at"], unique=False
    )
    op.create_index(op.f("ix_bot_updates_tenant_id"), "bot_updates", ["tenant_id"], unique=False)
    for table in ("bot_connections", "bot_updates"):
        enable_rls(table)


def downgrade() -> None:
    for table in ("bot_updates", "bot_connections"):
        disable_rls(table)
    op.drop_index(op.f("ix_bot_updates_tenant_id"), table_name="bot_updates")
    op.drop_index(op.f("ix_bot_updates_received_at"), table_name="bot_updates")
    op.drop_table("bot_updates")
    op.drop_index(
        "uq_bot_connections_live",
        table_name="bot_connections",
        postgresql_where="revoked_at IS NULL",
    )
    op.drop_index(op.f("ix_bot_connections_tenant_id"), table_name="bot_connections")
    op.drop_table("bot_connections")
