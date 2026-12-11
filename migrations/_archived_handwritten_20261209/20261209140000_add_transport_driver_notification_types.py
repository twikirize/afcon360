"""Widen ck_notifications_type for transport driver review lifecycle

Revision ID: 20261209140000
Revises: 896134d073fb
Create Date: 2026-12-09 14:00:00.000000

The transport review console emits one notification per driver/vehicle
decision (driver_approved, driver_rejected, driver_clarification_requested,
driver_suspended, driver_reinstated, driver_certification_changed,
driver_license_verified, driver_license_unverified, driver_license_expiring,
driver_license_expired, driver_eligible, driver_not_eligible,
vehicle_approved, vehicle_rejected, vehicle_suspended,
vehicle_document_expiring). The existing 49-value list covered booking,
accommodation, auth, events, wallet, compliance-case and messaging
types only; the new 16 values are added to the Transport block of
NotificationType (app/notifications/models.py) and the CHECK constraint
is regenerated from the enum by _notification_type_check().

This migration is intentionally narrow: it only replaces
ck_notifications_type. No other table is touched, no existing row is
modified, and the downgrade restores the previous 49-value list.
"""
from alembic import op


revision = '20261209140000'
down_revision = '896134d073fb'
branch_labels = None
depends_on = None


_NEW_VALUES = (
    # Accommodation
    'property_submitted', 'property_approved', 'property_rejected',
    'property_changes_requested', 'property_suspended', 'property_reinstated',
    'property_archived', 'property_restored',
    'booking_confirmed', 'booking_pending', 'third_party_booking',
    'booking_cancelled', 'booking_pending_approval', 'booking_approved',
    'booking_rejected', 'booking_payment_received_pending_approval',
    'review_received', 'accommodation_complaint_opened',
    'booking_expired', 'booking_no_show',
    'event_accommodation_assigned', 'event_accommodation_cancelled',
    # Auth
    'verification_email', 'password_reset', 'login_alert',
    # Transport (legacy)
    'booking_update', 'driver_assigned',
    # Transport - driver review, eligibility and document lifecycle
    'driver_approved', 'driver_rejected',
    'driver_clarification_requested',
    'driver_suspended', 'driver_reinstated',
    'driver_certification_changed',
    'driver_license_verified', 'driver_license_unverified',
    'driver_license_expiring', 'driver_license_expired',
    'driver_eligible', 'driver_not_eligible',
    # Transport - vehicle review and document lifecycle
    'vehicle_approved', 'vehicle_rejected', 'vehicle_suspended',
    'vehicle_document_expiring',
    # Events
    'event_registered', 'event_reminder',
    'event_staff_added', 'event_staff_removed', 'event_staff_updated',
    # Wallet
    'deposit_confirmed', 'withdrawal_completed',
    'transaction_completed', 'payment_received',
    # System
    'system_alert', 'platform_announcement',
    # Internal messaging
    'internal_message', 'internal_reply',
    'admin_notification', 'signup_notification',
    'transaction_notification', 'message_notification',
    # Compliance case lifecycle
    'compliance_case_created', 'compliance_case_assigned',
    'compliance_case_updated', 'compliance_case_escalated',
    'compliance_case_resolved',
)

# The previous 49-value list, used by the downgrade.
_OLD_VALUES = tuple(v for v in _NEW_VALUES if not v.startswith('driver_')
                   or v in ('driver_assigned',))
# The tuple above would miss the 16 new driver_* values; build it
# explicitly to keep the downgrade deterministic.
_OLD_VALUES = (
    'property_submitted', 'property_approved', 'property_rejected',
    'property_changes_requested', 'property_suspended', 'property_reinstated',
    'property_archived', 'property_restored',
    'booking_confirmed', 'booking_pending', 'third_party_booking',
    'booking_cancelled', 'booking_pending_approval', 'booking_approved',
    'booking_rejected', 'booking_payment_received_pending_approval',
    'review_received', 'accommodation_complaint_opened',
    'booking_expired', 'booking_no_show',
    'event_accommodation_assigned', 'event_accommodation_cancelled',
    'verification_email', 'password_reset', 'login_alert',
    'booking_update', 'driver_assigned',
    'event_registered', 'event_reminder',
    'event_staff_added', 'event_staff_removed', 'event_staff_updated',
    'deposit_confirmed', 'withdrawal_completed',
    'transaction_completed', 'payment_received',
    'system_alert', 'platform_announcement',
    'internal_message', 'internal_reply',
    'admin_notification', 'signup_notification',
    'transaction_notification', 'message_notification',
    'compliance_case_created', 'compliance_case_assigned',
    'compliance_case_updated', 'compliance_case_escalated',
    'compliance_case_resolved',
)


def _in_clause(values):
    return ",".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.execute(
        "ALTER TABLE notifications DROP CONSTRAINT IF EXISTS ck_notifications_type"
    )
    op.execute(
        "ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
        f"CHECK (type IN ({_in_clause(_NEW_VALUES)}))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE notifications DROP CONSTRAINT IF EXISTS ck_notifications_type"
    )
    op.execute(
        "ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
        f"CHECK (type IN ({_in_clause(_OLD_VALUES)}))"
    )
