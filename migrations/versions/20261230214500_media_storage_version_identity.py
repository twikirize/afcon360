"""Record immutable provider object-version identities on media rows.

Revision ID: 20261230214500
Revises: 20261230203200
Create Date: 2026-12-30
"""
from alembic import op
import sqlalchemy as sa


revision = "20261230214500"
down_revision = "20261230203200"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "media",
        sa.Column("storage_version_id", sa.String(length=255), nullable=True),
    )


def downgrade():
    op.drop_column("media", "storage_version_id")
