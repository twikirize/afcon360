"""Pin resumable upload chunks to provider object versions.

Revision ID: 20261231103000
Revises: 20261230214500
Create Date: 2026-12-31
"""
from alembic import op
import sqlalchemy as sa


revision = "20261231103000"
down_revision = "20261230214500"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "media_upload_chunks",
        sa.Column("storage_version_id", sa.String(length=255), nullable=True),
    )


def downgrade():
    bind = op.get_bind()
    has_version_ids = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM media_upload_chunks "
            "WHERE storage_version_id IS NOT NULL)"
        )
    ).scalar()
    if has_version_ids:
        raise RuntimeError(
            "Refusing to downgrade chunk object-version identity while upload "
            "chunks still reference provider versions."
        )
    op.drop_column("media_upload_chunks", "storage_version_id")
