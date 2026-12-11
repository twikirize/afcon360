"""Regression contract for the canonical notification type vocabulary.

The NotificationType enum drives both application validation and the
notifications CHECK constraint. Keep the enum and generated metadata aligned
with the deployed forward migration vocabulary.
"""

import re

import pytest

pytestmark = pytest.mark.no_database


def test_notification_type_enum_contains_driver_and_vehicle_lifecycle_values():
    from sqlalchemy import CheckConstraint

    from app.notifications.models import Notification, NotificationType

    expected_lifecycle_values = {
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
    }
    enum_values = {item.value for item in NotificationType}

    assert expected_lifecycle_values <= enum_values

    type_constraint = next(
        constraint
        for constraint in Notification.__table__.constraints
        if isinstance(constraint, CheckConstraint)
        and constraint.name == "ck_notifications_type"
    )
    metadata_values = set(re.findall(r"'([^']+)'", str(type_constraint.sqltext)))
    assert metadata_values == enum_values
