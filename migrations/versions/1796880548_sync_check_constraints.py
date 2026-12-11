"""Add vehicle clarification notification type.

Revision ID: 1796880548
Revises: 8e362148b8495339
Create Date: 2026-12-10 08:29:08

This revision is retained because the test database has recorded it as applied.
"""
from alembic import op


revision = "1796880548"
down_revision = "8e362148b8495339"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        "ck_notifications_type", "notifications",
        type_="check", if_exists=True
    )
    op.create_check_constraint(
        "ck_notifications_type",
        "notifications",
        "type IN (${sqlList(finalTypeValues)})",
    )


def downgrade():
    raise RuntimeError(
        "Revision 1796880548 adds vehicle_clarification_requested to a live "
        "notification constraint. Downgrading could reject persisted notifications. "
        "Use a reviewed forward migration instead."
    )
