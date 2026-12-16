"""Keep optional encrypted appeal evidence and a stable target date."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("appeals", sa.Column("supporting_info_enc", sa.Text(), nullable=True))
    op.add_column("appeals", sa.Column("review_due_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("appeals", "review_due_on")
    op.drop_column("appeals", "supporting_info_enc")
