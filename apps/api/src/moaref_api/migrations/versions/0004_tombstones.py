"""Tombstones of accounts Core erased and organisations their owners closed.

``core.user.deleted`` writes ``erased_users`` before Moaref erases the person, in the same
transaction; ``core.org.closed`` writes ``closed_orgs``. Neither is tenant-scoped: they are read
before any organisation is selected (a token's subject, a public link's organisation).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 08:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "erased_users",
        sa.Column("user_id", sa.String(length=80), nullable=False),
        sa.Column("erased_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("counts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "closed_orgs",
        sa.Column("tenant_id", sa.String(length=40), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id"),
    )


def downgrade() -> None:
    op.drop_table("closed_orgs")
    op.drop_table("erased_users")
