"""Prepare shorter alerts while both app versions can write locations."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    # Allow new code to omit the obsolete name until old workers are drained.
    op.alter_column("location", "display_name", server_default="")
    for field in ("morning_lead", "evening_lead"):
        op.alter_column("commute_preference", field, server_default="3")
        op.create_check_constraint(
            f"ck_{field}", "commute_preference", f"{field} between 1 and 180"
        )
        op.execute(f"UPDATE commute_preference SET {field}=3 WHERE {field}=30")


def downgrade() -> None:
    # Don't overwrite a user's current choices when reverting the schema.
    for field in ("morning_lead", "evening_lead"):
        op.drop_constraint(f"ck_{field}", "commute_preference", type_="check")
        op.alter_column("commute_preference", field, server_default="30")
    op.alter_column("location", "display_name", server_default=None)
