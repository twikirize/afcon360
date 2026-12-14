"""Add database-enforced notification idempotency.

Revision ID: 20261214010000
Revises: 20261208220000
Create Date: 2026-12-14
"""
from alembic import op
import sqlalchemy as sa


revision = "20261214010000"
down_revision = "20261208220000"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "notifications",
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_notifications_idempotency_key",
        "notifications",
        ["idempotency_key"],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_notifications_idempotency_key",
        table_name="notifications",
    )
    op.drop_column("notifications", "idempotency_key")
