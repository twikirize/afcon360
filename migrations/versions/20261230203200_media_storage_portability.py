"""Add immutable media-storage location identities.

Revision ID: 20261230203200
Revises: 20261230120000
Create Date: 2026-12-30
"""
from alembic import op
import sqlalchemy as sa


revision = "20261230203200"
down_revision = "20261230120000"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "media_storage_locations",
        sa.Column("location_key", sa.String(length=64), nullable=False),
        sa.Column("backend", sa.String(length=20), nullable=False),
        sa.Column("local_root", sa.String(length=1000), nullable=True),
        sa.Column("local_url_prefix", sa.String(length=500), nullable=True),
        sa.Column("oci_namespace", sa.String(length=255), nullable=True),
        sa.Column("oci_bucket", sa.String(length=255), nullable=True),
        sa.Column("oci_endpoint", sa.String(length=1000), nullable=True),
        sa.Column("oci_region", sa.String(length=100), nullable=True),
        sa.Column("cdn_base_url", sa.String(length=1000), nullable=True),
        sa.Column("credentials_profile", sa.String(length=100), nullable=True),
        sa.Column("is_legacy", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("location_key", name="uq_media_storage_locations_location_key"),
    )
    op.create_index(
        "ix_media_storage_locations_backend",
        "media_storage_locations",
        ["backend"],
    )
    for column in ("is_deleted", "created_at", "updated_at"):
        op.create_index(
            f"ix_media_storage_locations_{column}",
            "media_storage_locations",
            [column],
        )

    for table in (
        "media",
        "media_upload_sessions",
        "media_upload_chunks",
        "accommodation_photos",
    ):
        op.add_column(
            table,
            sa.Column("storage_location_key", sa.String(length=64), nullable=True),
        )
        op.create_index(
            f"ix_{table}_storage_location_key",
            table,
            ["storage_location_key"],
        )
        op.create_foreign_key(
            f"fk_{table}_storage_location_key",
            table,
            "media_storage_locations",
            ["storage_location_key"],
            ["location_key"],
            ondelete="RESTRICT",
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = (
        "accommodation_photos",
        "media_upload_chunks",
        "media_upload_sessions",
        "media",
    )
    for table in tables:
        if inspector.has_table(table):
            has_references = bind.execute(
                sa.text(
                    f'SELECT EXISTS (SELECT 1 FROM "{table}" '
                    "WHERE storage_location_key IS NOT NULL)"
                )
            ).scalar()
            if has_references:
                raise RuntimeError(
                    f"Refusing to downgrade media storage portability: {table} "
                    "contains location identities."
                )

    for table in tables:
        op.drop_constraint(
            f"fk_{table}_storage_location_key", table, type_="foreignkey"
        )
        op.drop_index(f"ix_{table}_storage_location_key", table_name=table)
        op.drop_column(table, "storage_location_key")

    op.drop_index(
        "ix_media_storage_locations_backend",
        table_name="media_storage_locations",
    )
    op.drop_table("media_storage_locations")
