"""Per-commuter holiday preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.add_column(
        "commute_preference",
        sa.Column("holiday_policy", sa.String(16), nullable=False, server_default="national"),
    )


def downgrade() -> None:
    op.drop_column("commute_preference", "holiday_policy")
