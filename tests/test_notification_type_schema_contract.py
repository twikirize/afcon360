"""Regression contract for the canonical notification type vocabulary.

The NotificationType enum drives both application validation and the
notifications CHECK constraint. Keep the complete vocabulary fixed and aligned
with the deployed forward migration contract.
"""

import re

import pytest

pytestmark = pytest.mark.no_database


def test_notification_type_vocabulary_and_check_metadata_match_exactly():
    from sqlalchemy import CheckConstraint

    from app.notifications.models import Notification, NotificationType

    expected_values = {
        "property_submitted",
        "property_approved",
        "property_rejected",
        "property_changes_requested",
        "property_suspended",
        "property_reinstated",
        "property_archived",
        "property_restored",
        "booking_confirmed",
        "booking_pending",
        "third_party_booking",
        "booking_cancelled",
        "booking_pending_approval",
        "booking_approved",
        "booking_rejected",
        "booking_payment_received_pending_approval",
        "review_received",
        "accommodation_complaint_opened",
        "booking_expired",
        "booking_no_show",
        "event_accommodation_assigned",
        "event_accommodation_cancelled",
        "verification_email",
        "password_reset",
        "login_alert",
        "booking_update",
        "driver_assigned",
        "driver_approved",
        "driver_rejected",
        "driver_clarification_requested",
        "driver_suspended",
        "driver_reinstated",
        "driver_certification_changed",
        "driver_license_verified",
        "driver_license_unverified",
        "driver_license_expiring",
        "driver_license_expired",
        "driver_eligible",
        "driver_not_eligible",
        "vehicle_approved",
        "vehicle_rejected",
        "vehicle_suspended",
        "vehicle_clarification_requested",
        "vehicle_document_expiring",
        "event_registered",
        "event_reminder",
        "event_staff_added",
        "event_staff_removed",
        "event_staff_updated",
        "deposit_confirmed",
        "withdrawal_completed",
        "transaction_completed",
        "payment_received",
        "system_alert",
        "platform_announcement",
        "internal_message",
        "internal_reply",
        "admin_notification",
        "signup_notification",
        "transaction_notification",
        "message_notification",
        "compliance_case_created",
        "compliance_case_assigned",
        "compliance_case_updated",
        "compliance_case_escalated",
        "compliance_case_resolved",
    }
    enum_values = {item.value for item in NotificationType}

    assert len(enum_values) == 66
    assert enum_values == expected_values

    type_constraint = next(
        constraint
        for constraint in Notification.__table__.constraints
        if isinstance(constraint, CheckConstraint)
        and constraint.name == "ck_notifications_type"
    )
    metadata_values = set(re.findall(r"'([^']+)'", str(type_constraint.sqltext)))
    assert metadata_values == expected_values
