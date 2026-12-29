"""Remove write-only profile fields and index only pending deliveries."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.drop_column("location", "display_name")
    op.drop_column("commuter", "created_at")
    op.drop_column("commuter", "updated_at")
    op.create_index(
        "ix_notification_pending",
        "notification",
        ["scheduled_for"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_index("ix_notification_due", table_name="notification")


def downgrade() -> None:
    # Restore compatibility. Exact old labels and timestamps require the archive.
    op.add_column(
        "location", sa.Column("display_name", sa.String(160), nullable=False, server_default="")
    )
    for field in ("created_at", "updated_at"):
        op.add_column(
            "commuter",
            sa.Column(
                field, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
            ),
        )
    op.create_index("ix_notification_due", "notification", ["status", "scheduled_for"])
    op.drop_index("ix_notification_pending", table_name="notification")
