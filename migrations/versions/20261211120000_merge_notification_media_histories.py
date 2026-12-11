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
import re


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

    def allowed_values(name):
        return set(re.findall(r"'([^']+)'", constraints[name]))

    expected_channels = {"in_app", "email", "sms", "push", "webhook"}
    if allowed_values("ck_notifications_channel") != expected_channels:
        _fail("notification channel CHECK values do not match the canonical five channels")

    expected_modules = {
        "accommodation", "transport", "events", "wallet", "tourism", "tournament",
        "identity", "kyc", "account", "messaging", "compliance", "system",
    }
    if allowed_values("ck_notifications_module") != expected_modules:
        _fail("notification module CHECK values do not match the canonical module set")

    expected_statuses = {"pending", "sent", "delivered", "failed", "read", "cancelled"}
    if allowed_values("ck_notifications_status") != expected_statuses:
        _fail("notification status CHECK values do not match the canonical status set")

    expected_types = {"property_submitted", "property_approved", "property_rejected", "property_changes_requested", "property_suspended", "property_reinstated", "property_archived", "property_restored", "booking_confirmed", "booking_pending", "third_party_booking", "booking_cancelled", "booking_pending_approval", "booking_approved", "booking_rejected", "booking_payment_received_pending_approval", "review_received", "accommodation_complaint_opened", "booking_expired", "booking_no_show", "event_accommodation_assigned", "event_accommodation_cancelled", "verification_email", "password_reset", "login_alert", "booking_update", "driver_assigned", "driver_approved", "driver_rejected", "driver_clarification_requested", "driver_suspended", "driver_reinstated", "driver_certification_changed", "driver_license_verified", "driver_license_unverified", "driver_license_expiring", "driver_license_expired", "driver_eligible", "driver_not_eligible", "vehicle_approved", "vehicle_rejected", "vehicle_suspended", "vehicle_clarification_requested", "vehicle_document_expiring", "event_registered", "event_reminder", "event_staff_added", "event_staff_removed", "event_staff_updated", "deposit_confirmed", "withdrawal_completed", "transaction_completed", "payment_received", "system_alert", "platform_announcement", "internal_message", "internal_reply", "admin_notification", "signup_notification", "transaction_notification", "message_notification", "compliance_case_created", "compliance_case_assigned", "compliance_case_updated", "compliance_case_escalated", "compliance_case_resolved"}
    if allowed_values("ck_notifications_type") != expected_types:
        missing = sorted(expected_types - allowed_values("ck_notifications_type"))
        unexpected = sorted(allowed_values("ck_notifications_type") - expected_types)
        _fail(
            "notification type CHECK vocabulary drifted; "
            f"missing={missing}, unexpected={unexpected}"
        )

    invoice_rows = bind.execute(
        sa.text(
            "SELECT conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint "
            "WHERE conrelid = 'public.wallet_marketplace_invoices'::regclass "
            "AND conname IN ('ck_marketplace_invoice_status_valid', "
            "'ck_marketplace_invoice_timing_valid')"
        )
    ).fetchall()
    invoice_constraints = {row[0]: row[1] for row in invoice_rows}
    if set(invoice_constraints) != {
        "ck_marketplace_invoice_status_valid",
        "ck_marketplace_invoice_timing_valid",
    }:
        _fail("wallet marketplace invoice CHECK constraints are missing")

    invoice_statuses = set(re.findall(
        r"'([^']+)'", invoice_constraints["ck_marketplace_invoice_status_valid"]
    ))
    expected_invoice_statuses = {
        "pending", "due", "paid", "cash_received", "failed", "cancelled",
        "refunded", "partially_paid", "partially_refunded", "refund_pending",
    }
    if invoice_statuses != expected_invoice_statuses:
        _fail("wallet marketplace invoice status CHECK vocabulary is not canonical")

    invoice_timings = set(re.findall(
        r"'([^']+)'", invoice_constraints["ck_marketplace_invoice_timing_valid"]
    ))
    if invoice_timings != {
        "pay_on_completion", "pay_now", "deposit", "pay_on_arrival"
    }:
        _fail("wallet marketplace invoice timing CHECK vocabulary is not canonical")


def downgrade():
    # A merge revision has no schema state of its own.
    pass
