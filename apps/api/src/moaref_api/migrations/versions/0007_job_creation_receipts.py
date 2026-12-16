"""Tenant-local receipts for retried job creation."""

import sqlalchemy as sa
from alembic import op

from moaref_api.migrations.rls import disable_rls, enable_rls

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABLE = "job_creation_receipts"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(40), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("permission_hash", sa.String(64), nullable=False),
        sa.Column("result_hash", sa.String(64), nullable=False),
        sa.Column("job_id", sa.String(40), nullable=False),
        sa.Column("job_version", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_creation_receipts_tenant_id", TABLE, ["tenant_id"])
    op.create_index("ix_job_creation_receipts_expires_at", TABLE, ["expires_at"])
    enable_rls(TABLE)


def downgrade() -> None:
    disable_rls(TABLE)
    op.drop_table(TABLE)
