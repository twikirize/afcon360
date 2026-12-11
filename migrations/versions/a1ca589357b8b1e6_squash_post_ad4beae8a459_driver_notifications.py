"""Reconcile post-ad4 notification, vehicle and wallet schema.

Revision ID: a1ca589357b8b1e6
Revises: ad4beae8a459
Create Date: 2026-12-09 17:00:00.000000

Compatibility note:
    This revision is part of the deployed historical path recorded by the
    production and test databases. The vehicle clarification columns also
    appear in 20261208120000, so both paths are deliberately idempotent.
    This migration is forward-only: a destructive downgrade cannot determine
    which branch originally created shared columns or whether new data uses
    the expanded constraints.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "a1ca589357b8b1e6"
down_revision = "ad4beae8a459"
branch_labels = None
depends_on = None


def _ensure_column(table, name, column_type, nullable, server_default=None):
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table(table):
        raise RuntimeError(f"Required table {table!r} is missing.")
    columns = {column["name"]: column for column in inspector.get_columns(table)}
    if name not in columns:
        op.add_column(
            table,
            sa.Column(
                name,
                column_type,
                nullable=nullable,
                server_default=server_default,
            ),
        )
        return

    existing = columns[name]
    actual_type = existing["type"].compile(dialect=bind.dialect).upper()
    expected_type = column_type.compile(dialect=bind.dialect).upper()
    if actual_type != expected_type:
        raise RuntimeError(
            f"{table}.{name} has type {actual_type}; expected {expected_type}. "
            "Refusing to mark the migration complete."
        )
    if bool(existing["nullable"]) != bool(nullable):
        raise RuntimeError(
            f"{table}.{name} nullable={existing['nullable']}; "
            f"expected nullable={nullable}. Refusing silent schema drift."
        )


def _ensure_vehicle_clarification_fk():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    matches = []
    conflicts = []
    for fk in inspector.get_foreign_keys("transport_vehicles"):
        if fk.get("constrained_columns") == ["clarification_requested_by"]:
            if (
                fk.get("referred_table") == "users"
                and fk.get("referred_columns") == ["id"]
            ):
                matches.append(fk)
            else:
                conflicts.append(fk)

    if conflicts:
        raise RuntimeError(
            "transport_vehicles.clarification_requested_by has a foreign key "
            "to an unexpected target. Manual review is required."
        )
    if len(matches) > 1:
        raise RuntimeError(
            "Multiple foreign keys exist for clarification_requested_by. "
            "Refusing to guess which one to retain."
        )
    if not matches:
        op.create_foreign_key(
            "fk_transport_vehicles_clarification_requested_by_users",
            "transport_vehicles",
            "users",
            ["clarification_requested_by"],
            ["id"],
        )
        return

    old_name = matches[0].get("name")
    canonical_name = "fk_transport_vehicles_clarification_requested_by_users"
    if not old_name:
        raise RuntimeError(
            "PostgreSQL did not report the existing vehicle clarification FK name."
        )
    if old_name != canonical_name:
        quote = bind.dialect.identifier_preparer.quote
        op.execute(
            sa.text(
                "ALTER TABLE transport_vehicles RENAME CONSTRAINT "
                f"{quote(old_name)} TO {quote(canonical_name)}"
            )
        )


def _ensure_context_jsonb_stage():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"]: column for column in inspector.get_columns("notifications")}
    if "context" not in columns:
        raise RuntimeError("notifications.context is missing.")
    actual_type = columns["context"]["type"].compile(dialect=bind.dialect).upper()
    if actual_type == "TEXT":
        op.alter_column(
            "notifications",
            "context",
            existing_type=sa.Text(),
            type_=postgresql.JSONB(astext_type=sa.Text()),
            existing_nullable=columns["context"]["nullable"],
            postgresql_using="context::jsonb",
        )
    elif actual_type in {"JSON", "JSONB"}:
        return
    else:
        raise RuntimeError(
            f"Unsupported notifications.context type {actual_type}; "
            "expected TEXT, JSON or JSONB."
        )


def upgrade():
    # The mainline vehicle migration and this deployed historical revision
    # share these fields. Ensure, rather than blindly adding, them.
    _ensure_column("transport_vehicles", "clarification_reason", sa.Text(), True)
    _ensure_column(
        "transport_vehicles",
        "clarification_requested_at",
        sa.DateTime(timezone=True),
        True,
    )
    _ensure_column(
        "transport_vehicles",
        "clarification_requested_by",
        sa.BigInteger(),
        True,
    )
    _ensure_vehicle_clarification_fk()

    # Historical databases may have TEXT here; newer baselines may already
    # use JSON or JSONB. Revision 8e normalizes JSONB to JSON.
    _ensure_context_jsonb_stage()

    # ad4beae8a459 defines all six OTP fields. Keep this revision defensive
    # for installations where one or more fields were not present.
    _ensure_column(
        "auth_configurations", "moderator_otp_access_enabled",
        sa.Boolean(), False, sa.text("false")
    )
    _ensure_column(
        "auth_configurations", "moderator_otp_allowed_roles",
        sa.JSON(), False, sa.text("""'["super_admin", "owner"]'""")
    )
    _ensure_column(
        "auth_configurations", "moderator_otp_audit_retention_days",
        sa.Integer(), False, sa.text("90")
    )
    _ensure_column(
        "auth_configurations", "moderator_otp_max_requests_per_hour",
        sa.Integer(), False, sa.text("10")
    )
    _ensure_column(
        "auth_configurations", "moderator_otp_require_reason",
        sa.Boolean(), False, sa.text("true")
    )
    _ensure_column(
        "auth_configurations", "moderator_otp_notify_user",
        sa.Boolean(), False, sa.text("true")
    )

    driver_types = "'property_submitted','property_approved','property_rejected','property_changes_requested','property_suspended','property_reinstated','property_archived','property_restored','booking_confirmed','booking_pending','third_party_booking','booking_cancelled','booking_pending_approval','booking_approved','booking_rejected','booking_payment_received_pending_approval','review_received','accommodation_complaint_opened','booking_expired','booking_no_show','event_accommodation_assigned','event_accommodation_cancelled','verification_email','password_reset','login_alert','booking_update','driver_assigned','driver_approved','driver_rejected','driver_clarification_requested','driver_suspended','driver_reinstated','driver_certification_changed','driver_license_verified','driver_license_unverified','driver_license_expiring','driver_license_expired','driver_eligible','driver_not_eligible','vehicle_approved','vehicle_rejected','vehicle_suspended','vehicle_document_expiring','event_registered','event_reminder','event_staff_added','event_staff_removed','event_staff_updated','deposit_confirmed','withdrawal_completed','transaction_completed','payment_received','system_alert','platform_announcement','internal_message','internal_reply','admin_notification','signup_notification','transaction_notification','message_notification','compliance_case_created','compliance_case_assigned','compliance_case_updated','compliance_case_escalated','compliance_case_resolved'"
    op.drop_constraint(
        "ck_notifications_type", "notifications",
        type_="check", if_exists=True
    )
    op.create_check_constraint(
        "ck_notifications_type",
        "notifications",
        f"type IN ({driver_types})",
    )

    # Keep invoice state vocabularies explicit and deterministic.
    op.drop_constraint(
        "ck_marketplace_invoice_status_valid",
        "wallet_marketplace_invoices",
        type_="check",
        if_exists=True,
    )
    op.create_check_constraint(
        "ck_marketplace_invoice_status_valid",
        "wallet_marketplace_invoices",
        "status IN ('pending', 'due', 'paid', 'cash_received', 'failed', "
        "'cancelled', 'refunded', 'partially_paid', 'partially_refunded', "
        "'refund_pending')",
    )
    op.drop_constraint(
        "ck_marketplace_invoice_timing_valid",
        "wallet_marketplace_invoices",
        type_="check",
        if_exists=True,
    )
    op.create_check_constraint(
        "ck_marketplace_invoice_timing_valid",
        "wallet_marketplace_invoices",
        "settlement_timing IN ('pay_on_completion', 'pay_now', 'deposit', "
        "'pay_on_arrival')",
    )


def downgrade():
    raise RuntimeError(
        "Revision a1ca589357b8b1e6 is a deployed compatibility revision shared "
        "with the mainline vehicle-clarification path. Its historical changes "
        "cannot be safely reversed without risking removal of shared columns, "
        "OTP configuration, notification vocabulary or invoice states. "
        "Use a reviewed forward migration instead."
    )
