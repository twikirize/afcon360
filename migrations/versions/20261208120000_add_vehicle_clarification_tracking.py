"""Add vehicle clarification and resubmission tracking fields.

Revision ID: 20261208120000
Revises: ad4beae8a459
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa


revision = "20261208120000"
down_revision = "ad4beae8a459"
branch_labels = None
depends_on = None


def upgrade():
    # These fields were added to the Vehicle ORM model for the clarification
    # / resubmission workflow. Keep the database schema aligned with that model.
    op.add_column(
        "transport_vehicles",
        sa.Column("clarification_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "transport_vehicles",
        sa.Column(
            "clarification_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "transport_vehicles",
        sa.Column("clarification_requested_by", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_transport_vehicles_clarification_requested_by_users",
        "transport_vehicles",
        "users",
        ["clarification_requested_by"],
        ["id"],
    )


def downgrade():
    op.drop_constraint(
        "fk_transport_vehicles_clarification_requested_by_users",
        "transport_vehicles",
        type_="foreignkey",
    )
    op.drop_column("transport_vehicles", "clarification_requested_by")
    op.drop_column("transport_vehicles", "clarification_requested_at")
    op.drop_column("transport_vehicles", "clarification_reason")
