"""Make resumable media uploads independent of Redis.

Revision ID: 20261208220000
Revises: 20261208120000
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa


revision = "20261208220000"
down_revision = "20261208120000"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "media",
        sa.Column("processing_enqueued_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "media_upload_sessions",
        sa.Column("public_id", sa.String(length=64), nullable=False),
        sa.Column("module", sa.String(length=50), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column(
            "content_type",
            sa.String(length=100),
            server_default="application/octet-stream",
            nullable=False,
        ),
        sa.Column("total_size", sa.Integer(), nullable=False),
        sa.Column("total_chunks", sa.Integer(), nullable=False),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=False),
        sa.Column(
            "status", sa.String(length=20),
            server_default="uploading", nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("media_public_id", sa.String(length=64), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("public_id", name="uq_media_upload_sessions_public_id"),
    )
    op.create_index(
        "ix_media_upload_sessions_owner_status_expiry",
        "media_upload_sessions",
        ["uploaded_by", "status", "expires_at"],
    )
    op.create_index(
        "ix_media_upload_sessions_status_expiry",
        "media_upload_sessions",
        ["status", "expires_at"],
    )
    op.create_index(
        "ix_media_upload_sessions_media_public_id",
        "media_upload_sessions",
        ["media_public_id"],
    )
    op.create_index(
        "ix_media_upload_sessions_created_at",
        "media_upload_sessions",
        ["created_at"],
    )
    op.create_index(
        "ix_media_upload_sessions_updated_at",
        "media_upload_sessions",
        ["updated_at"],
    )
    op.create_index(
        "ix_media_upload_sessions_is_deleted",
        "media_upload_sessions",
        ["is_deleted"],
    )

    op.create_table(
        "media_upload_chunks",
        sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["media_upload_sessions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "session_id", "chunk_index",
            name="uq_media_upload_chunks_session_index",
        ),
    )
    op.create_index(
        "ix_media_upload_chunks_created_at",
        "media_upload_chunks",
        ["created_at"],
    )
    op.create_index(
        "ix_media_upload_chunks_updated_at",
        "media_upload_chunks",
        ["updated_at"],
    )
    op.create_index(
        "ix_media_upload_chunks_is_deleted",
        "media_upload_chunks",
        ["is_deleted"],
    )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # A downgrade must never discard resumable-upload state or a queued-work
    # marker. Require an explicitly empty feature footprint before dropping.
    for table in ("media_upload_chunks", "media_upload_sessions"):
        if inspector.has_table(table):
            has_rows = bind.execute(
                sa.text(f'SELECT EXISTS (SELECT 1 FROM "{table}" LIMIT 1)')
            ).scalar()
            if has_rows:
                raise RuntimeError(
                    f"Refusing to downgrade media upload resilience: {table} "
                    "contains data. Export/reconcile that data through a reviewed "
                    "forward migration instead."
                )

    if inspector.has_table("media") and any(
        column["name"] == "processing_enqueued_at"
        for column in inspector.get_columns("media")
    ):
        has_enqueued = bind.execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM media "
                "WHERE processing_enqueued_at IS NOT NULL)"
            )
        ).scalar()
        if has_enqueued:
            raise RuntimeError(
                "Refusing to drop media.processing_enqueued_at while queued "
                "processing markers exist."
            )

    if inspector.has_table("media_upload_chunks"):
        for index_name in (
            "ix_media_upload_chunks_is_deleted",
            "ix_media_upload_chunks_updated_at",
            "ix_media_upload_chunks_created_at",
        ):
            op.drop_index(index_name, table_name="media_upload_chunks")
        op.drop_table("media_upload_chunks")

    if inspector.has_table("media_upload_sessions"):
        for index_name in (
            "ix_media_upload_sessions_is_deleted",
            "ix_media_upload_sessions_updated_at",
            "ix_media_upload_sessions_created_at",
            "ix_media_upload_sessions_media_public_id",
            "ix_media_upload_sessions_status_expiry",
            "ix_media_upload_sessions_owner_status_expiry",
        ):
            op.drop_index(index_name, table_name="media_upload_sessions")
        op.drop_table("media_upload_sessions")

    if inspector.has_table("media") and any(
        column["name"] == "processing_enqueued_at"
        for column in inspector.get_columns("media")
    ):
        op.drop_column("media", "processing_enqueued_at")
