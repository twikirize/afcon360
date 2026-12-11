"""Merge deployed notification/OTP history with media resilience.

Revision ID: 20261211120000
Revises: 1796880548, 20261208220000
Create Date: 2026-12-11

This merge point also acts as a schema gate. Alembic will not mark the
revision complete unless the expected production/test convergence contract
is satisfied. It performs no DDL and changes no application data.
"""
from alembic import op
import sqlalchemy as sa


revision = "20261211120000"
down_revision = ("1796880548", "20261208220000")
branch_labels = None
depends_on = None


def _fail(message):
    raise RuntimeError(
        "AFCON360 migration convergence check failed: " + message
    )


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    required_columns = {
        "notifications": {
            "context": "JSON",
        },
        "transport_vehicles": {
            "clarification_reason": "TEXT",
            "clarification_requested_at": "TIMESTAMP WITH TIME ZONE",
            "clarification_requested_by": "BIGINT",
        },
        "auth_configurations": {
            "moderator_otp_access_enabled": "BOOLEAN",
            "moderator_otp_allowed_roles": "JSON",
            "moderator_otp_audit_retention_days": "INTEGER",
            "moderator_otp_max_requests_per_hour": "INTEGER",
            "moderator_otp_notify_user": "BOOLEAN",
            "moderator_otp_require_reason": "BOOLEAN",
        },
        "media": {
            "processing_enqueued_at": "TIMESTAMP WITH TIME ZONE",
        },
        "media_upload_sessions": {
            "public_id": "VARCHAR(64)",
            "uploaded_by": "BIGINT",
            "status": "VARCHAR(20)",
            "expires_at": "TIMESTAMP WITH TIME ZONE",
        },
        "media_upload_chunks": {
            "session_id": "BIGINT",
            "chunk_index": "INTEGER",
            "storage_key": "VARCHAR(500)",
            "sha256_hash": "VARCHAR(64)",
        },
    }

    for table, columns in required_columns.items():
        if not inspector.has_table(table):
            _fail(f"required table {table!r} is missing")
        actual_columns = {
            column["name"]: column
            for column in inspector.get_columns(table)
        }
        for name, expected_type in columns.items():
            column = actual_columns.get(name)
            if column is None:
                _fail(f"required column {table}.{name} is missing")
            actual_type = column["type"].compile(dialect=bind.dialect).upper()
            if actual_type != expected_type:
                _fail(
                    f"{table}.{name} has type {actual_type}; "
                    f"expected {expected_type}"
                )

    # Exactly one FK must protect the vehicle clarification requester.
    vehicle_fks = [
        fk for fk in inspector.get_foreign_keys("transport_vehicles")
        if fk.get("constrained_columns") == ["clarification_requested_by"]
        and fk.get("referred_table") == "users"
        and fk.get("referred_columns") == ["id"]
    ]
    if len(vehicle_fks) != 1 or vehicle_fks[0].get("name") != (
        "fk_transport_vehicles_clarification_requested_by_users"
    ):
        _fail(
            "transport_vehicles clarification requester FK is missing, duplicated, "
            "or not using the canonical name"
        )

    constraint_rows = bind.execute(
        sa.text(
            "SELECT conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint "
            "WHERE conrelid = 'public.notifications'::regclass "
            "AND conname IN ('ck_notifications_channel', 'ck_notifications_module', "
            "'ck_notifications_status', 'ck_notifications_type')"
        )
    ).fetchall()
    constraints = {row[0]: row[1] for row in constraint_rows}
    expected_names = {
        "ck_notifications_channel",
        "ck_notifications_module",
        "ck_notifications_status",
        "ck_notifications_type",
    }
    if set(constraints) != expected_names:
        _fail("one or more required notifications CHECK constraints are missing")

    channel_sql = constraints["ck_notifications_channel"]
    for value in ("in_app", "email", "sms", "push", "webhook"):
        if f"'{value}'" not in channel_sql:
            _fail(f"notification channel constraint is missing {value!r}")
    if "'oci_email'" in channel_sql:
        _fail("retired notification channel oci_email is still permitted")

    type_sql = constraints["ck_notifications_type"]
    for value in (
        "driver_approved",
        "driver_clarification_requested",
        "vehicle_approved",
        "vehicle_clarification_requested",
    ):
        if f"'{value}'" not in type_sql:
            _fail(f"notification type constraint is missing {value!r}")

    invoice_constraints = bind.execute(
        sa.text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'public.wallet_marketplace_invoices'::regclass "
            "AND conname IN ('ck_marketplace_invoice_status_valid', "
            "'ck_marketplace_invoice_timing_valid')"
        )
    ).fetchall()
    invoice_names = {row[0] for row in invoice_constraints}
    if invoice_names != {
        "ck_marketplace_invoice_status_valid",
        "ck_marketplace_invoice_timing_valid",
    }:
        _fail("wallet marketplace invoice CHECK constraints are missing")


def downgrade():
    # A merge revision has no schema state of its own.
    pass
