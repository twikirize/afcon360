"""Create encrypted native User FCM device registrations.

Revision ID: 20261229010000
Revises: 20261214010000
Create Date: 2026-12-29
"""
from alembic import op
import sqlalchemy as sa


revision = "20261229010000"
down_revision = "20261214010000"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notification_push_devices",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("device_id", sa.String(length=128), nullable=False),
        sa.Column("platform", sa.String(length=16), server_default="android", nullable=False),
        sa.Column("provider", sa.String(length=16), server_default="fcm", nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_encrypted", sa.Text(), nullable=False),
        sa.Column("device_name", sa.String(length=100), nullable=True),
        sa.Column("app_version", sa.String(length=32), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_registered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("platform IN ('android')", name="ck_notification_push_devices_platform"),
        sa.CheckConstraint("provider IN ('fcm')", name="ck_notification_push_devices_provider"),
    )
    op.create_index(
        "uq_notification_push_devices_token_hash",
        "notification_push_devices",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_notification_push_devices_user_id",
        "notification_push_devices",
        ["user_id"],
    )
    op.create_index(
        "idx_notification_push_devices_user_provider_active",
        "notification_push_devices",
        ["user_id", "provider", "is_active"],
    )
    op.create_index(
        "idx_notification_push_devices_installation",
        "notification_push_devices",
        ["user_id", "device_id", "is_active"],
    )
    op.create_index(
        "ix_notification_push_devices_is_active",
        "notification_push_devices",
        ["is_active"],
    )


def downgrade():
    op.drop_index("ix_notification_push_devices_is_active", table_name="notification_push_devices")
    op.drop_index("idx_notification_push_devices_installation", table_name="notification_push_devices")
    op.drop_index("idx_notification_push_devices_user_provider_active", table_name="notification_push_devices")
    op.drop_index("ix_notification_push_devices_user_id", table_name="notification_push_devices")
    op.drop_index("uq_notification_push_devices_token_hash", table_name="notification_push_devices")
    op.drop_table("notification_push_devices")
