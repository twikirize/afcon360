"""SUPPLY-00: semantic correction (is_online => is_available) + admin override.

Invariant under test: is_online => is_available on every write path.
Override: per-driver go-live bypass stored in driver_metadata, blocked
states absolute, every change audited.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.identity.models.user import User
from app.transport.models import (
    Booking,
    BookingStatus,
    ComplianceStatus,
    DriverProfile,
    DriverVehicleHistory,
    Vehicle,
)
from app.transport.services.assignment_service import AssignmentService
from app.transport.services.provider_service import get_provider_service
from app.utils.exceptions import ValidationError

from tests.test_transport_concurrent_claim import (
    _create_user,
    _create_booking,
    _make_matchable_driver,
    _delete as _delete_base,
)
from tests.conftest import _login_client


def _delete(app, *ids_and_types):
    """Remove test notification audit children before deleting their parents/users."""
    user_ids = [oid for model, oid in ids_and_types if model is User]
    if user_ids:
        from app.notifications.models import Notification, NotificationLog
        with app.app_context():
            notification_ids = [
                row[0]
                for row in db.session.query(Notification.id).filter(
                    Notification.user_id.in_(user_ids)
                ).all()
            ]
            if notification_ids:
                NotificationLog.query.filter(
                    NotificationLog.notification_id.in_(notification_ids)
                ).delete(synchronize_session=False)
                Notification.query.filter(
                    Notification.id.in_(notification_ids)
                ).delete(synchronize_session=False)
            db.session.commit()
    _delete_base(app, *ids_and_types)


def _driver_data(uid):
    """Minimal payload passing validate_driver_registration.

    Required keys (validators.py): full_name, license_number, phone_number,
    email, date_of_birth (YYYY-MM-DD, 18-100), nationality (AFCON code;
    UG is NOT in the set, use KE).
    """
    return {
        'full_name': 'Test Driver',
        'license_number': 'TEST1234',
        'phone_number': '+256700123456',
        # NOTE: email_validator performs a deliverability check; test/example
        # domains are rejected, so use gmail.com (probe-validated).
        'email': f'driver_{uid}@gmail.com',
        'date_of_birth': '1990-01-01',
        'nationality': 'KE',
        # Deliberately differs from nationality: this driver is registered
        # to operate in Uganda, independent of their nationality.
        'operating_country_code': 'UG',
        'languages_spoken': ['en'],
        'vehicle_classes': ['comfort'],
        'service_types': ['on_demand'],
        'operational_zones': ['general'],
        'passenger_capacity': 4,
        'luggage_capacity': 2,
        'emergency_contact_name': 'Test Kin',
        'emergency_contact_phone': '+256700999999',
        'emergency_contact_relationship': 'spouse',
    }


def _make_role_user(app, label, role_name):
    """Create a user holding exactly one global role."""
    from app.identity.models.roles_permission import get_or_create_role
    from app.identity.models.user import UserRole

    uid = uuid.uuid4().hex[:8]
    with app.app_context():
        user = User(
            username=f'{label}_{uid}',
            email=f'{label}_{uid}@test.example.com',
            is_verified=True,
            is_active=True,
        )
        user.set_password('TestPass123!')
        db.session.add(user)
        db.session.flush()
        role = get_or_create_role(role_name)
        db.session.add(UserRole(user_id=user.id, role_id=role.id))
        db.session.commit()
        return user.id


def _driver_code(app, driver_id):
    """Return a driver's public code for API/UI test requests."""
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_id)
        assert driver is not None
        return driver.driver_code


def _admin_override_url(app, driver_id):
    # These focused tests exercise the post-inventory strict TTL mode without
    # mutating a shared fixture or production-like configuration.
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
    return f"/api/transport/drivers/{_driver_code(app, driver_id)}/admin-online-override"


def _admin_page_url(app, endpoint, **values):
    from flask import url_for

    with app.test_request_context():
        return url_for(endpoint, **values)


def _make_verified_registration_profile(app, user_id):
    """Create the canonical verified identity required by driver registration."""
    from datetime import date, datetime, timezone
    from app.profile.models import UserProfile

    with app.app_context():
        user = db.session.get(User, user_id)
        assert user is not None
        phone = f"+2567{uuid.uuid4().int % 10**8:08d}"
        user.phone = phone
        user.phone_verified = True
        user.phone_verified_at = datetime.now(timezone.utc)
        profile = UserProfile(
            user_id=user.public_id,
            full_name=f"Verified Driver {uuid.uuid4().hex[:8]}",
            date_of_birth=date(1990, 1, 1),
            nationality="UG",
            email=user.email,
            phone_number=phone,
            verification_status="verified",
        )
        db.session.add(profile)
        db.session.commit()
        return profile.id


# ============================================================================
# T1: claim + release preserves flags
# ============================================================================
def test_T1_claim_release_preserves_flags(app):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T1")
    pax_id = _create_user(app, "pax_T1")
    bk_id, bk_ref = _create_booking(app, pax_id, "T1")

    AssignmentService.claim(bk_ref, drv_id, veh_id, actor=None)
    AssignmentService.release(bk_id, BookingStatus.COMPLETED)

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is True
        assert drv.is_available is True

    # Claim emits a driver_assigned notification for the passenger; clear
    # notification_logs -> notifications before deleting User rows
    # (FK notifications.user_id, notification_logs.notification_id).
    with app.app_context():
        from app.notifications.models import Notification, NotificationLog
        notif_ids = [
            n.id for n in Notification.query.filter(
                Notification.user_id.in_([user_id, pax_id])
            ).all()
        ]
        if notif_ids:
            NotificationLog.query.filter(
                NotificationLog.notification_id.in_(notif_ids)
            ).delete(synchronize_session=False)
            Notification.query.filter(
                Notification.id.in_(notif_ids)
            ).delete(synchronize_session=False)
            db.session.commit()

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (Booking, bk_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
        (User, pax_id),
    )


# ============================================================================
# T2: toggle offline preserves available -> (T, F)
# ============================================================================
def test_T2_offline_toggle_preserves_available(app):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T2")

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        result = get_provider_service().set_driver_operational_status(
            driver_id=drv_id,
            user_id=drv.user_id,
            is_online=False,
            is_available=None,
        )
        assert result['success'] is True
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is False
        assert drv.is_available is True

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T3: no vehicle -> online refused, checklist names the vehicle gate
# ============================================================================
def test_T3_online_without_vehicle_refused(app):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T3")

    with app.app_context():
        hist = db.session.get(DriverVehicleHistory, hist_id)
        hist.ended_at = datetime.now(timezone.utc)
        db.session.commit()

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        before_online = drv.is_online
        before_available = drv.is_available

        with pytest.raises(ValidationError) as exc_info:
            get_provider_service().set_driver_operational_status(
                driver_id=drv_id,
                user_id=drv.user_id,
                is_online=True,
                is_available=None,
            )

        err = exc_info.value
        assert err.details, "ValidationError must carry details"
        go_live = err.details.get("go_live")
        assert go_live is not None
        assert go_live["ready"] is False
        vehicle_check = next(
            (c for c in go_live["checks"] if c["key"] == "vehicle"), None
        )
        assert vehicle_check is not None
        assert vehicle_check["ok"] is False

        db.session.expire_all()
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is before_online
        assert drv.is_available is before_available

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T4: unqualified driver cannot go online
# ============================================================================
def test_T4_unqualified_cannot_go_online(app):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T4")

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.is_online = False
        drv.is_available = False
        drv.compliance_status = ComplianceStatus.PENDING_REVIEW
        db.session.commit()

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        with pytest.raises(ValidationError) as exc_info:
            get_provider_service().set_driver_operational_status(
                driver_id=drv_id,
                user_id=drv.user_id,
                is_online=True,
                is_available=None,
            )

        go_live = exc_info.value.details.get("go_live") if exc_info.value.details else None
        assert go_live is not None
        assert go_live["ready"] is False

        db.session.expire_all()
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is False
        assert drv.is_available is False

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T5: admin PUT online-without-available -> 422
# ============================================================================
def test_T5_admin_put_online_without_available_rejected(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T5")

    # This fixture has no administrative override. The test covers only the
    # invariant that an explicit online=True / available=False write is
    # rejected and leaves the persisted driver state and metadata untouched.
    with app.app_context():
        driver_before = db.session.get(DriverProfile, drv_id)
        before_online = bool(driver_before.is_online)
        before_available = bool(driver_before.is_available)
        before_metadata = dict(driver_before.driver_metadata or {})

    resp = admin_client.put(
        f"/api/transport/drivers/{drv_id}",
        json={"is_online": True, "is_available": False},
    )
    assert resp.status_code == 422
    body = resp.get_json()
    assert "available" in body["error"].lower()

    with app.app_context():
        driver_after = db.session.get(DriverProfile, drv_id)
        assert bool(driver_after.is_online) is before_online
        assert bool(driver_after.is_available) is before_available
        assert (driver_after.driver_metadata or {}) == before_metadata

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T6: admin PUT removing available on online driver -> 422
# ============================================================================
def test_T6_admin_put_removing_available_on_online_driver_rejected(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T6")

    resp = admin_client.put(
        f"/api/transport/drivers/{drv_id}",
        json={"is_available": False},
    )
    assert resp.status_code == 422

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_available is True

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T7: register_driver auto_approve=False -> (F, F)
# ============================================================================
def test_T7_register_driver_auto_approve_false_gives_F_F(app, monkeypatch):
    from app.transport.services.settings_service import SettingsService
    monkeypatch.setattr(
        SettingsService,
        "is_feature_enabled",
        staticmethod(lambda key, default=False: False if key in ("auto_approve_providers", "check_criminal_record") else True),
    )

    uid = uuid.uuid4().hex[:8]
    user_id = _create_user(app, f"drv_T7_{uid}")
    from app.profile.models import UserProfile
    profile_id = _make_verified_registration_profile(app, user_id)
    # register_driver carries @require_permission('provider:register');
    # log in as owner in a request context so only the pre-existing
    # idempotency-decorator behavior under test remains.
    from app.identity.models.roles_permission import get_or_create_role
    from app.identity.models.user import UserRole
    with app.app_context():
        owner_role = get_or_create_role('owner', level=1)
        db.session.add(UserRole(user_id=user_id, role_id=owner_role.id))
        db.session.commit()

    from flask_login import login_user
    with app.test_request_context():
        with app.app_context():
            login_user(db.session.get(User, user_id))
            result = get_provider_service().register_driver(
                user_id, _driver_data(uid)
            )
        assert result['success'] is True
        drv_id = result['data']['driver_id']
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is False
        assert drv.is_available is False
        assert drv.compliance_status == ComplianceStatus.PENDING_REVIEW
        assert drv.driver_metadata["operating_country_code"] == "UG"
        assert drv.driver_metadata["operating_country_verified"] is False

    # register_driver creates a provider_participations row for the user;
    # deleting the User would null its user_id via ORM cascade and trip
    # ck_provider_participations_single_subject. Clear it first.
    with app.app_context():
        from app.identity.models.provider_participation import ProviderParticipation
        ProviderParticipation.query.filter_by(user_id=user_id).delete(
            synchronize_session=False
        )
        db.session.commit()

    _delete(app, (DriverProfile, drv_id), (UserProfile, profile_id), (User, user_id))


# ============================================================================
# T8: register_driver auto_approve=True -> (T, F) marketplace pool
# ============================================================================
def test_T8_register_driver_auto_approve_true_gives_T_F(app, monkeypatch):
    from app.transport.services.settings_service import SettingsService
    monkeypatch.setattr(
        SettingsService,
        "is_feature_enabled",
        staticmethod(lambda key, default=False: False if key == "check_criminal_record" else True),
    )

    uid = uuid.uuid4().hex[:8]
    user_id = _create_user(app, f"drv_T8_{uid}")
    from app.profile.models import UserProfile
    profile_id = _make_verified_registration_profile(app, user_id)
    from app.identity.models.roles_permission import get_or_create_role
    from app.identity.models.user import UserRole
    with app.app_context():
        owner_role = get_or_create_role('owner', level=1)
        db.session.add(UserRole(user_id=user_id, role_id=owner_role.id))
        db.session.commit()

    from flask_login import login_user
    with app.test_request_context():
        with app.app_context():
            login_user(db.session.get(User, user_id))
            result = get_provider_service().register_driver(
                user_id, _driver_data(uid)
            )
        assert result['success'] is True
        drv_id = result['data']['driver_id']
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is False
        assert drv.is_available is True
        assert drv.compliance_status == ComplianceStatus.APPROVED

    # See T7: clear participations before deleting the User (check constraint).
    with app.app_context():
        from app.identity.models.provider_participation import ProviderParticipation
        ProviderParticipation.query.filter_by(user_id=user_id).delete(
            synchronize_session=False
        )
        db.session.commit()

    _delete(app, (DriverProfile, drv_id), (UserProfile, profile_id), (User, user_id))


# ============================================================================
# T9: admin enables override -> (T, F) + metadata
# ============================================================================
def test_T9_admin_enables_override_populates_metadata(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T9")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.is_online = False
        drv.is_available = False
        drv.compliance_status = ComplianceStatus.PENDING_REVIEW
        db.session.commit()

    resp = admin_client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": "Test T9 controlled override reason"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["success"] is True
    assert body["driver_code"] == _driver_code(app, drv_id)
    assert "driver_id" not in body
    assert "driver_id" not in body["data"]
    assert "admin_online_override_by" not in body["data"]
    assert body["data"]["is_available"] is True
    assert body["data"]["is_online"] is False

    # Numeric database IDs are not accepted as public API references.
    numeric_id_response = admin_client.post(
        f"/api/transport/drivers/{drv_id}/admin-online-override",
        json={"enabled": False, "reason": "numeric IDs must not resolve"},
    )
    assert numeric_id_response.status_code == 404

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_available is True
        ov = (drv.driver_metadata or {}).get("admin_online_override")
        assert ov and ov["enabled"] is True
        assert ov["reason"] == "Test T9 controlled override reason"
        assert ov["duration_hours"] == 24
        assert ov["grant_id"]
        assert ov["expires_at"]
        assert ov["by"] is not None
        assert ov["at"] is not None
        granted_at = datetime.fromisoformat(ov["granted_at"].replace("Z", "+00:00"))
        expires_at = datetime.fromisoformat(ov["expires_at"].replace("Z", "+00:00"))
        assert granted_at.tzinfo is not None
        assert expires_at - granted_at == timedelta(hours=24)
        assert drv.is_online is False

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T10: override lets driver go online
# ============================================================================
@pytest.mark.parametrize(
    "initial_tier_value",
    [
        pytest.param("pending", id="pending-platform-verification"),
        pytest.param("platform_verified", id="already-platform-verified"),
    ],
)
def test_T10_override_bypasses_only_platform_verification_system_failure(
    app, admin_client, monkeypatch, initial_tier_value
):
    from app.transport.models import VerificationTier
    initial_tier = VerificationTier(initial_tier_value)
    import app.auth.kyc_compliance as kyc_compliance

    monkeypatch.setattr(
        "app.transport.models.get_setting",
        lambda key, default=False: (
            True if key == "require_vehicle_verification_for_go_live" else default
        ),
    )
    # KYC, compliance approval, licence validity/verification and vehicle
    # safety are all satisfied. Only Pamoja's platform-verification tier is
    # awaiting a technical verification result.
    monkeypatch.setattr(
        kyc_compliance,
        "driver_go_live_kyc_qualified",
        lambda user_id: True,
    )

    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T10")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.is_online = False
        drv.is_available = False
        drv.compliance_status = ComplianceStatus.APPROVED
        drv.verification_tier = initial_tier
        drv.license_number = "TEST-LICENCE-001"
        drv.license_expiry = datetime.now(timezone.utc) + timedelta(days=365)
        drv.license_verified = True

        vehicle = db.session.get(Vehicle, veh_id)
        vehicle.status = "active"
        vehicle.insurance_verified = True
        vehicle.insurance_expiry = datetime.now(timezone.utc) + timedelta(days=365)
        vehicle.roadworthiness_certificate = "TEST-ROADWORTHINESS"
        vehicle.roadworthiness_expiry = datetime.now(timezone.utc) + timedelta(days=365)
        db.session.commit()

    override_response = admin_client.post(
        _admin_override_url(app, drv_id),
        json={
            "action": "grant",
            "duration_hours": 72,
            "purpose": "system_verification_failure",
            "reason": "Temporary platform verification service failure",
        },
    )
    assert override_response.status_code == 200, override_response.get_data(as_text=True)

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        result = get_provider_service().set_driver_operational_status(
            driver_id=drv_id,
            user_id=drv.user_id,
            is_online=True,
            is_available=None,
        )
        assert result["success"] is True
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is True
        assert drv.is_available is True
        assert drv.verification_tier == initial_tier

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T11: disable override forces offline when no longer eligible
# ============================================================================
def test_T11_disable_override_forces_offline_if_no_longer_eligible(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T11")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.compliance_status = ComplianceStatus.PENDING_REVIEW
        drv.is_online = True
        drv.is_available = True
        db.session.commit()

    admin_client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": "T11 enabling controlled exception"},
    )
    resp = admin_client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": False, "reason": "T11 revoking controlled exception"},
    )
    assert resp.status_code == 200
    with app.app_context():
        from app.notifications.models import Notification

        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_online is False
        assert drv.is_available is False
        override = drv.driver_metadata["admin_online_override"]
        grantor_id = int(override["by"])
        revocation_notices = [
            row for row in Notification.query.filter(
                Notification.user_id.in_([user_id, grantor_id])
            ).all()
            if isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_revoke"
        ]
        assert {row.user_id for row in revocation_notices} == {user_id, grantor_id}
        assert all("T11 revoking controlled exception" in row.body for row in revocation_notices)

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T12: override on suspended driver refused
# ============================================================================
def test_T12_override_on_suspended_driver_refused(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T12")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.compliance_status = ComplianceStatus.SUSPENDED
        db.session.commit()

    resp = admin_client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": "Override blocked for suspended driver"},
    )
    assert resp.status_code == 422
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        ov = (drv.driver_metadata or {}).get("admin_online_override")
        assert not (ov and ov.get("enabled"))

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )



@pytest.mark.parametrize(
    ("blocked_status", "is_deleted"),
    [
        (ComplianceStatus.SUSPENDED, False),
        (ComplianceStatus.REVOKED, False),
        (ComplianceStatus.BLACKLISTED, False),
        (ComplianceStatus.PENDING_REVIEW, True),
    ],
)
def test_active_override_never_bypasses_deleted_or_blocked_driver(
    app, blocked_status, is_deleted
):
    from app.transport.services.go_live_service import can_go_live

    # _make_matchable_driver prefixes the label with "m_"; keep it
    # short enough for the existing driver_profiles.driver_code VARCHAR(20).
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(
        app, "ovr"
    )
    with app.app_context():
        driver = db.session.get(DriverProfile, drv_id)
        driver.compliance_status = blocked_status
        driver.is_deleted = is_deleted
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "by": 1,
            "at": datetime.now(timezone.utc).isoformat(),
            "reason": "Existing authorized override",
        }
        driver.driver_metadata = metadata
        db.session.commit()

        checklist = can_go_live(driver)
        assert checklist.ready is False
        required_failures = {
            item.key for item in checklist.checks if item.required and not item.ok
        }
        if is_deleted:
            assert "profile" in required_failures
        else:
            assert "blocked" in required_failures

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T13: override audit persists in DB
# ============================================================================
def test_T13_override_audit_persists(app, admin_client):
    from app.audit.comprehensive_audit import DataChangeLog

    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T13")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.is_available = False
        db.session.commit()

    admin_client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": "T13 audit verification controlled"},
    )

    with app.app_context():
        rows = DataChangeLog.query.filter_by(
            entity_type="transport_driver",
            entity_id=str(drv_id),
            operation="driver_admin_online_override_grant",
        ).all()
        assert len(rows) == 1, "durable grant audit row must exist"
        assert rows[0].new_value["driver_code"] == _driver_code(app, drv_id)
        assert rows[0].new_value["duration_hours"] == 24

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T14: non-admin cannot use the override endpoint
# ============================================================================
def test_T14_override_requires_admin(app, client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T14")

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        _login_client(client, drv.user)

    resp = client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": "should fail unauthorized request"},
    )
    # Web-style decorator redirects unauthorized API callers (302) instead
    # of 403; the security property is that no override is written.
    assert resp.status_code in (401, 403, 302)

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        ov = (drv.driver_metadata or {}).get("admin_online_override")
        assert not (ov and ov.get("enabled"))

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T15: transport_admin and admin roles can use the override endpoint
# ============================================================================
@pytest.mark.parametrize("role_name", ["owner", "super_admin", "admin", "transport_admin", "moderator"])
def test_T15_role_can_use_override(app, client, role_name):
    short = {
        "owner": "ow",
        "super_admin": "su",
        "admin": "ad",
        "transport_admin": "ta",
        "moderator": "mo",
    }[role_name]
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, f"T15{short}")
    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        drv.is_available = False
        drv.is_online = False
        drv.compliance_status = ComplianceStatus.PENDING_REVIEW
        db.session.commit()

    role_user_id = _make_role_user(app, f"rl{short}", role_name)
    with app.app_context():
        role_user = db.session.get(User, role_user_id)
        _login_client(client, role_user)

    resp = client.post(
        _admin_override_url(app, drv_id),
        json={"enabled": True, "duration_hours": 24, "purpose": "system_verification_failure", "reason": f"T15 role {role_name} authorization"},
    )
    assert resp.status_code == 200, f"role {role_name} must be accepted"

    with app.app_context():
        drv = db.session.get(DriverProfile, drv_id)
        assert drv.is_available is True

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
        (User, role_user_id),
    )



# ============================================================================
# T16: admin driver detail resolves by public driver code only
# ============================================================================
def test_T16_admin_driver_detail_uses_public_code(app, admin_client, monkeypatch):
    # Enable override controls only for this rendering test; production stays gated.
    monkeypatch.setitem(app.config, "TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", True)
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T16")
    driver_code = _driver_code(app, drv_id)

    response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_driver_detail",
            driver_code=driver_code,
        )
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert driver_code in html
    assert "Driver ID" not in html
    assert "User ID" not in html
    assert f"/api/transport/drivers/{driver_code}/admin-online-override" in html
    assert f"/api/transport/drivers/{drv_id}/admin-online-override" not in html

    numeric_id_response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_driver_detail",
            driver_code=str(drv_id),
        )
    )
    assert numeric_id_response.status_code == 404

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


# ============================================================================
# T17: admin vehicle detail uses QR hash and legacy unique plate fallback
# ============================================================================
def test_T17_admin_vehicle_detail_uses_public_reference(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "drv_T17")

    with app.app_context():
        vehicle = db.session.get(Vehicle, veh_id)
        qr_reference = vehicle.generate_qr_code()
        license_plate = vehicle.license_plate
        db.session.commit()

    qr_response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_vehicle_detail",
            vehicle_ref=qr_reference,
        )
    )
    assert qr_response.status_code == 200
    qr_html = qr_response.get_data(as_text=True)
    assert license_plate in qr_html
    assert "Vehicle ID" not in qr_html
    assert "Owner ID" not in qr_html

    plate_response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_vehicle_detail",
            vehicle_ref=license_plate,
        )
    )
    assert plate_response.status_code == 200

    numeric_id_response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_vehicle_detail",
            vehicle_ref=str(veh_id),
        )
    )
    assert numeric_id_response.status_code == 404

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


def test_override_notifications_link_to_public_driver_detail_route(
    app, db_session, monkeypatch
):
    from app.identity.models.user import User
    from app.notifications.models import Notification
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    driver_user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(
        app, "ntc"
    )
    admin_id = _make_role_user(app, "overrideAdmin", "admin")
    driver_code = _driver_code(app, driver_id)
    expected_admin_link = f"/transport/admin/drivers/{driver_code}/detail"

    # The notification inbox write is part of the same transaction as the
    # grant. Skip only the optional post-commit channel dispatcher; verify
    # the persisted, recipient-scoped rows and their canonical public-code link.
    monkeypatch.setattr(
        AdminOnlineOverrideService,
        "_dispatch",
        staticmethod(lambda _notifications: None),
    )

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        actor = db.session.get(User, admin_id)
        AdminOnlineOverrideService.transition(
            driver_code=driver_code,
            action="grant",
            actor=actor,
            reason="Controlled verification exception",
            duration_hours=24,
            purpose="system_verification_failure",
        )

        notices = Notification.query.filter(
            Notification.user_id.in_([driver_user_id, admin_id])
        ).all()
        driver_notices = [
            row for row in notices
            if row.user_id == driver_user_id
            and isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_grant"
        ]
        admin_notices = [
            row for row in notices
            if row.user_id == admin_id
            and isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_grant"
        ]

        assert len(driver_notices) == 1
        assert len(admin_notices) == 1
        assert driver_notices[0].link == "/transport/driver-dashboard"
        assert admin_notices[0].link == expected_admin_link
        assert admin_notices[0].context["driver_code"] == driver_code

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, driver_user_id),
        (User, admin_id),
    )



def test_T19_admin_can_set_audited_driver_payout_policy_for_future_trips(app, admin_client):
    from app.wallet.models.audit import AuditLogModel

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "drv_T19")
    driver_code = _driver_code(app, driver_id)
    detail_url = _admin_page_url(
        app,
        "transport_admin.admin_driver_detail",
        driver_code=driver_code,
    )
    response = admin_client.get(detail_url)
    assert response.status_code == 200
    assert b"Driver Payout Policy" in response.data
    assert b"Weekly" in response.data

    save_url = _admin_page_url(
        app,
        "transport_admin.admin_update_driver_payout_policy",
        driver_code=driver_code,
    )
    response = admin_client.post(
        save_url,
        data={
            "payout_schedule": "deferred",
            "payout_delay_days": "30",
            "reason": "Approved fleet cashflow policy",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"policy saved" in response.data.lower()

    with app.app_context():
        driver = DriverProfile.query.filter_by(driver_code=driver_code).one()
        metadata = dict(driver.driver_metadata or {})
        assert metadata["payout_schedule"] == "deferred"
        assert metadata["payout_delay_days"] == 30
        assert metadata["payout_policy_updated_by"] is not None
        assert metadata["payout_policy_reason"] == "Approved fleet cashflow policy"
        audit = AuditLogModel.query.filter_by(
            action="transport_driver_payout_policy_updated"
        ).one()
        assert audit.after_state["payout_schedule"] == "deferred"
        assert audit.after_state["payout_delay_days"] == 30
        assert audit.after_state["effective_from"] == "trips_started_after_this_change"

    response = admin_client.post(
        save_url,
        data={
            "payout_schedule": "deferred",
            "payout_delay_days": "0",
            "reason": "Invalid deferred period",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        driver = DriverProfile.query.filter_by(driver_code=driver_code).one()
        metadata = dict(driver.driver_metadata or {})
        assert metadata["payout_schedule"] == "deferred"
        assert metadata["payout_delay_days"] == 30
        assert AuditLogModel.query.filter_by(
            action="transport_driver_payout_policy_updated"
        ).count() == 1

    response = admin_client.put(
        f"/api/transport/drivers/{driver_id}",
        json={"payout_schedule": "instant"},
    )
    assert response.status_code == 403
    with app.app_context():
        driver = DriverProfile.query.filter_by(driver_code=driver_code).one()
        assert (driver.driver_metadata or {}).get("payout_schedule") == "deferred"

    from app.identity.models.user import User, UserRole
    from app.identity.models.roles_permission import get_or_create_role
    from tests.conftest import _login_client
    with app.app_context():
        restricted_admin = User(
            username=f"transport_admin_no_finance_{uuid.uuid4().hex[:8]}",
            email=f"transport_admin_no_finance_{uuid.uuid4().hex[:8]}@example.test",
            is_verified=True,
            is_active=True,
        )
        restricted_admin.set_password("TestPass123!")
        db.session.add(restricted_admin)
        db.session.flush()
        admin_role = get_or_create_role("admin")
        db.session.add(UserRole(user_id=restricted_admin.id, role_id=admin_role.id))
        db.session.commit()
    _login_client(admin_client, restricted_admin)
    response = admin_client.get(detail_url)
    assert response.status_code == 200
    assert b"Read-only payout policy." in response.data
    assert b"Current schedule" in response.data
    assert b'id="payoutSchedule"' not in response.data
    response = admin_client.post(
        save_url,
        data={
            "payout_schedule": "instant",
            "reason": "Unauthorized general admin change",
        },
    )
    assert response.status_code == 403
    with app.app_context():
        driver = DriverProfile.query.filter_by(driver_code=driver_code).one()
        assert (driver.driver_metadata or {}).get("payout_schedule") == "deferred"

    # Wallet Admin can inspect the policy but cannot change Transport's
    # payout timing or use the operational online-override control.
    wallet_admin_user = User(
        username=f"wallet_admin_{uuid.uuid4().hex[:8]}",
        email=f"wallet_admin_{uuid.uuid4().hex[:8]}@example.test",
        is_verified=True,
        is_active=True,
    )
    wallet_admin_user.set_password("TestPass123!")
    with app.app_context():
        db.session.add(wallet_admin_user)
        db.session.flush()
        wallet_admin_role = get_or_create_role("wallet_admin")
        db.session.add(UserRole(user_id=wallet_admin_user.id, role_id=wallet_admin_role.id))
        db.session.commit()
    _login_client(admin_client, wallet_admin_user)
    response = admin_client.get(detail_url)
    assert response.status_code == 200
    assert b"Driver Payout Policy" in response.data
    assert b"Current schedule" in response.data
    assert b"Deferred" in response.data
    assert b'id="payoutSchedule"' not in response.data
    assert b"Save payout policy" not in response.data
    assert b'id="ovToggleBtn"' not in response.data
    response = admin_client.post(
        save_url,
        data={
            "payout_schedule": "weekly",
            "reason": "Wallet Admin attempted to change Transport payout timing",
        },
    )
    assert response.status_code == 403
    with app.app_context():
        driver = DriverProfile.query.filter_by(driver_code=driver_code).one()
        assert (driver.driver_metadata or {}).get("payout_schedule") == "deferred"
        assert AuditLogModel.query.filter_by(
            action="transport_driver_payout_policy_updated"
        ).count() == 1

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


# ============================================================================
# T18-T22: time-bound override authorization, expiry, and dispatch gates
# ============================================================================

def test_T18_wallet_admin_cannot_manage_override_even_directly(app, client):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
    )

    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "ovrT18")
    role_user_id = _make_role_user(app, "walletOnly", "wallet_admin")
    with app.app_context():
        wallet_user = db.session.get(User, role_user_id)
        _login_client(client, wallet_user)

        with pytest.raises(OverrideAuthorizationError):
            AdminOnlineOverrideService.transition(
                driver_code=_driver_code(app, drv_id),
                action="grant",
                actor=wallet_user,
                reason="Unauthorized direct service attempt",
                duration_hours=24,
            )

    response = client.post(
        _admin_override_url(app, drv_id),
        json={
            "action": "grant",
            "duration_hours": 24,
            "reason": "Unauthorized wallet-only grant attempt",
        },
    )
    assert response.status_code == 403
    with app.app_context():
        driver = db.session.get(DriverProfile, drv_id)
        override = (driver.driver_metadata or {}).get("admin_online_override")
        assert not (override and override.get("enabled"))

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
        (User, role_user_id),
    )


def test_T19_reason_and_duration_are_validated_server_side(app, admin_client):
    user_id, drv_id, veh_id, hist_id = _make_matchable_driver(app, "ovrT19")
    bad_reason = admin_client.post(
        _admin_override_url(app, drv_id),
        json={"action": "grant", "duration_hours": 24, "purpose": "system_verification_failure", "reason": "   "},
    )
    assert bad_reason.status_code == 422

    bad_duration = admin_client.post(
        _admin_override_url(app, drv_id),
        json={"action": "grant", "duration_hours": 25, "purpose": "system_verification_failure", "reason": "A meaningful reason for the exception"},
    )
    assert bad_duration.status_code == 422

    arbitrary_expiry = admin_client.post(
        _admin_override_url(app, drv_id),
        json={
            "action": "grant",
            "duration_hours": 168,
            "purpose": "system_verification_failure",
            "reason": "A meaningful reason for the exception",
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        },
    )
    # The API ignores no caller-supplied expiry: it must reject it.
    assert arbitrary_expiry.status_code == 422

    with app.app_context():
        driver = db.session.get(DriverProfile, drv_id)
        override = (driver.driver_metadata or {}).get("admin_online_override")
        assert not (override and override.get("enabled"))

    _delete(
        app,
        (DriverVehicleHistory, hist_id),
        (DriverProfile, drv_id),
        (Vehicle, veh_id),
        (User, user_id),
    )


def test_T20_expired_override_is_not_active_or_available_supply(app):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    from app.transport.services.availability_service import available_candidates

    _user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT20")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)
    expired_at = granted_at + timedelta(hours=24)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-expired-{uuid.uuid4().hex}",
            "by": 1,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only expired override record",
            "duration_hours": 24,
            "expires_at": expired_at.isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
        }
        driver.driver_metadata = metadata
        db.session.commit()

        driver = db.session.get(DriverProfile, driver_id)
        assert AdminOnlineOverrideService.is_active(driver, now=now) is False
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver, now=now) is True

        candidates = available_candidates(service_type="on_demand", passenger_count=1)
        assert all(int(item["driver_id"]) != int(driver_id) for item in candidates)

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, _user_id),
    )


def test_T21_expiry_worker_forces_offline_and_notifies_driver_and_grantor(app):
    from app.audit.comprehensive_audit import DataChangeLog
    from app.notifications.models import Notification
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT21")
    grantor_id = _make_role_user(app, "ttlGrantor", "super_admin")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)
    grant_id = f"test-expiry-{uuid.uuid4().hex}"

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": grant_id,
            "by": grantor_id,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only expired override worker case",
            "duration_hours": 24,
            "expires_at": (granted_at + timedelta(hours=24)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
        }
        driver.driver_metadata = metadata
        db.session.commit()

        result = AdminOnlineOverrideService.run_expiry_sweep(now=now)
        assert result["expired"] >= 1, result

        driver = db.session.get(DriverProfile, driver_id)
        override = driver.driver_metadata["admin_online_override"]
        assert override["enabled"] is False
        assert override["expired_at"]
        assert driver.is_online is False
        assert driver.is_available is False

        audit_rows = DataChangeLog.query.filter_by(
            entity_type="transport_driver",
            entity_id=str(driver_id),
            operation="driver_admin_online_override_expire",
        ).all()
        assert len(audit_rows) == 1
        assert audit_rows[0].new_value["actor_type"] == "system"

        notices = Notification.query.filter(
            Notification.user_id.in_([user_id, grantor_id])
        ).all()
        expiry_notices = [
            row for row in notices
            if isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_expire"
        ]
        assert {row.user_id for row in expiry_notices} == {user_id, grantor_id}

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, grantor_id),
    )


def test_T22_force_claim_cannot_bypass_expired_override(app):
    from app.transport.services.assignment_service import DispatchClaimError

    passenger_id = _create_user(app, "paxExpiredOverride")
    driver_user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(
        app, "ovrT22"
    )
    owner_id = _make_role_user(app, "ttlForceOwner", "owner")
    booking_id, booking_ref = _create_booking(app, passenger_id, "expiredOverride")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-force-expired-{uuid.uuid4().hex}",
            "by": owner_id,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only expired override force-claim case",
            "duration_hours": 24,
            "expires_at": (granted_at + timedelta(hours=24)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
        }
        driver.driver_metadata = metadata
        db.session.commit()
        owner = db.session.get(User, owner_id)

        with pytest.raises(DispatchClaimError) as caught:
            AssignmentService.claim(
                booking_ref,
                driver_id,
                vehicle_id,
                actor=owner,
                force=True,
            )
        assert caught.value.kind == "driver_unavailable"
        booking = db.session.get(Booking, booking_id)
        assert booking.assigned_driver_id is None
        assert booking.assigned_vehicle_id is None

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (Booking, booking_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, passenger_id),
        (User, driver_user_id),
        (User, owner_id),
    )


def test_T23_suspended_driver_is_excluded_by_real_available_supply_query(app):
    from app.transport.services.availability_service import available_candidates

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT23")
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_id)
        driver.compliance_status = ComplianceStatus.SUSPENDED
        driver.is_online = True
        driver.is_available = True
        db.session.commit()

        candidates = available_candidates(
            service_type="on_demand",
            passenger_count=1,
        )
        assert all(int(row["driver_id"]) != int(driver_id) for row in candidates)

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_T24_expired_override_is_rejected_by_event_assignment_contract(app):
    from types import SimpleNamespace
    from app.transport.services.coordination_contract import (
        TransportCoordinationContract,
        TransportCoordinationContractError,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT24")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        vehicle = db.session.get(Vehicle, vehicle_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-event-expired-{uuid.uuid4().hex}",
            "by": user_id,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only expired event assignment guard",
            "duration_hours": 24,
            "expires_at": (granted_at + timedelta(hours=24)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
        }
        driver.driver_metadata = metadata
        db.session.commit()

        booking = SimpleNamespace(
            id=987654321,
            status="confirmed",
            driver=driver,
            vehicle=vehicle,
            assigned_driver_id=driver_id,
            assigned_vehicle_id=vehicle_id,
            passenger_count=1,
        )
        with pytest.raises(TransportCoordinationContractError) as caught:
            TransportCoordinationContract._validate_booking(booking)
        assert caught.value.code == "DRIVER_UNAVAILABLE"

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_event_certified_legacy_tier_cannot_qualify_event_transport(app):
    from types import SimpleNamespace
    from app.transport.models import VerificationTier
    from app.transport.services.coordination_contract import (
        TransportCoordinationContract,
        TransportCoordinationContractError,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "evt")
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_id)
        vehicle = db.session.get(Vehicle, vehicle_id)
        driver.verification_tier = VerificationTier.EVENT_CERTIFIED
        driver.compliance_status = ComplianceStatus.APPROVED
        driver.is_online = True
        driver.is_available = True
        driver.driver_metadata = {}
        db.session.commit()

        booking = SimpleNamespace(
            id=987654322,
            status="confirmed",
            driver=driver,
            vehicle=vehicle,
            assigned_driver_id=driver_id,
            assigned_vehicle_id=vehicle_id,
            passenger_count=1,
        )
        with pytest.raises(TransportCoordinationContractError) as caught:
            TransportCoordinationContract._validate_booking(booking)
        assert caught.value.code == "DRIVER_NOT_PLATFORM_VERIFIED"

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_T25_24_hour_warning_is_once_only_for_72_hour_grant(app):
    from app.notifications.models import Notification
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT25")
    grantor_id = _make_role_user(app, "ttlReminderGrantor", "super_admin")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=49)
    expires_at = granted_at + timedelta(hours=72)
    grant_id = f"test-reminder-{uuid.uuid4().hex}"

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": grant_id,
            "by": grantor_id,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only 72-hour grant approaching expiry",
            "duration_hours": 72,
            "expires_at": expires_at.isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
        }
        driver.driver_metadata = metadata
        db.session.commit()

        first = AdminOnlineOverrideService.run_expiry_sweep(now=now)
        assert first["reminders"] >= 1, first
        driver = db.session.get(DriverProfile, driver_id)
        sent_at = driver.driver_metadata["admin_online_override"].get(
            "reminder_24h_sent_at"
        )
        assert sent_at

        second = AdminOnlineOverrideService.run_expiry_sweep(
            now=now + timedelta(minutes=2)
        )
        assert second["reminders"] == 0, second

        notices = Notification.query.filter(
            Notification.user_id.in_([user_id, grantor_id])
        ).all()
        reminder_notices = [
            row for row in notices
            if isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_reminder_24h"
            and row.context.get("grant_id") == grant_id
        ]
        assert {row.user_id for row in reminder_notices} == {user_id, grantor_id}
        assert len(reminder_notices) == 2

        # Reminder lifecycle events belong in the immutable ledger as well as
        # the generic notification/audit mirror.
        from app.transport.models import TransportAdminOverrideEvent
        reminder_events = TransportAdminOverrideEvent.query.filter_by(
            driver_id=driver_id,
            event_type="reminder_24h",
            grant_id=grant_id,
        ).count()
        assert reminder_events == 1

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, grantor_id),
    )


def test_T26_legacy_inventory_is_read_only_and_transition_is_idempotent(app):
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT26")
    actor_id = _make_role_user(app, "ttlLegacyOwner", "super_admin")
    original_grant_at = datetime.now(timezone.utc) - timedelta(days=40)
    original_reason = "Original approved legacy override for continuity"
    original_first_used = original_grant_at + timedelta(days=1)
    cutover_at = datetime.now(timezone.utc)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "by": actor_id,
            "at": original_grant_at.isoformat(),
            "reason": original_reason,
            "first_used_at": original_first_used.isoformat(),
        }
        driver.driver_metadata = metadata
        db.session.commit()

        actor = db.session.get(User, actor_id)
        inventory = AdminOnlineOverrideService.inventory_legacy_overrides(actor=actor)
        assert inventory["read_only"] is True
        assert inventory["counts"]["legacy_indefinite"] >= 1
        item = next(row for row in inventory["items"] if row["driver_code"] == _driver_code(app, driver_id))
        assert item["category"] == "legacy_indefinite"
        assert item["current_online"] is True
        assert item["current_available"] is True

        before = db.session.get(DriverProfile, driver_id).driver_metadata["admin_online_override"].copy()
        dry_run = AdminOnlineOverrideService.transition_legacy_overrides(
            driver_codes=[_driver_code(app, driver_id)],
            actor=actor,
            grace_hours=168,
            apply=False,
            now=cutover_at,
        )
        assert dry_run["dry_run"] is True
        assert dry_run["items"][0]["status"] == "planned"
        unchanged = db.session.get(DriverProfile, driver_id)
        assert unchanged.driver_metadata["admin_online_override"] == before
        assert unchanged.is_online is True
        assert unchanged.is_available is True

        applied = AdminOnlineOverrideService.transition_legacy_overrides(
            driver_codes=[_driver_code(app, driver_id)],
            actor=actor,
            approval_reference="HUMAN-APPROVAL-OVERRIDE-TRANSITION-01",
            transition_reason="Approved one-time transition of selected legacy grants.",
            grace_hours=168,
            apply=True,
            now=cutover_at,
        )
        assert applied["applied"] is True
        assert applied["items"][0]["status"] == "converted"

        db.session.expire_all()
        transitioned_driver = db.session.get(DriverProfile, driver_id)
        transitioned = transitioned_driver.driver_metadata["admin_online_override"]
        transition_grant_id = transitioned["grant_id"]
        transition_expiry = transitioned["expires_at"]
        assert transitioned["legacy_transition"] is True
        assert transitioned["by"] == actor_id
        assert transitioned["at"] == original_grant_at.isoformat()
        assert transitioned["reason"] == original_reason
        assert transitioned["granted_at"] == cutover_at.isoformat()
        assert transitioned["first_used_at"] == original_first_used.isoformat()
        assert datetime.fromisoformat(transition_expiry) - cutover_at == timedelta(hours=168)
        assert transitioned_driver.is_online is True
        assert transitioned_driver.is_available is True

        audit_count_before = DataChangeLog.query.filter_by(
            entity_type="transport_driver",
            entity_id=str(driver_id),
            operation="driver_admin_online_override_legacy_transition",
        ).count()
        assert audit_count_before == 1

        repeated = AdminOnlineOverrideService.transition_legacy_overrides(
            driver_codes=[_driver_code(app, driver_id)],
            actor=actor,
            approval_reference="HUMAN-APPROVAL-OVERRIDE-TRANSITION-01",
            transition_reason="Approved one-time transition of selected legacy grants.",
            grace_hours=168,
            apply=True,
            now=cutover_at + timedelta(hours=12),
        )
        assert repeated["items"][0]["status"] == "already_transitioned"
        db.session.expire_all()
        after_repeat = db.session.get(DriverProfile, driver_id).driver_metadata["admin_online_override"]
        assert after_repeat["grant_id"] == transition_grant_id
        assert after_repeat["expires_at"] == transition_expiry
        audit_count_after = DataChangeLog.query.filter_by(
            entity_type="transport_driver",
            entity_id=str(driver_id),
            operation="driver_admin_online_override_legacy_transition",
        ).count()
        assert audit_count_after == 1

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, actor_id),
    )


def test_T27_legacy_override_can_be_revoked_before_ttl_cutover(app):
    from app.notifications.models import Notification
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideFeatureDisabledError,
    )

    driver_user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT27")
    actor_id = _make_role_user(app, "legacyRevokeAdmin", "super_admin")
    now = datetime.now(timezone.utc)
    original_at = now - timedelta(days=60)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
        driver = db.session.get(DriverProfile, driver_id)
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "by": actor_id,
            "at": original_at.isoformat(),
            "reason": "Original legacy override reason retained for audit",
        }
        driver.driver_metadata = metadata
        driver.is_online = True
        driver.is_available = True
        db.session.commit()

        actor = db.session.get(User, actor_id)
        with pytest.raises(OverrideFeatureDisabledError):
            AdminOnlineOverrideService.transition(
                driver_code=_driver_code(app, driver_id),
                action="grant",
                actor=actor,
                reason="Attempt to create new grant before cutover",
                duration_hours=24,
            )

        result = AdminOnlineOverrideService.transition(
            driver_code=_driver_code(app, driver_id),
            action="revoke",
            actor=actor,
            reason="Legacy exception revoked during pre-cutover review",
        )
        assert result["data"]["status"] == "revoked"

        db.session.expire_all()
        driver = db.session.get(DriverProfile, driver_id)
        override = driver.driver_metadata["admin_online_override"]
        assert override["enabled"] is False
        assert override["revocation_reason"] == "Legacy exception revoked during pre-cutover review"
        assert override["at"] == original_at.isoformat()
        assert driver.is_online is False
        assert driver.is_available is False

        notices = Notification.query.filter(
            Notification.user_id.in_([driver_user_id, actor_id])
        ).all()
        revoke_notices = [
            row for row in notices
            if isinstance(row.context, dict)
            and row.context.get("event") == "transport_admin_override_revoke"
            and row.context.get("driver_code") == _driver_code(app, driver_id)
        ]
        assert {row.user_id for row in revoke_notices} == {driver_user_id, actor_id}

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, driver_user_id),
        (User, actor_id),
    )




@pytest.mark.parametrize("ttl_flag", [False, True])
def test_T29_finite_grant_expiry_is_enforced_during_flag_rollback(app, ttl_flag):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT29")
    grantor_id = _make_role_user(app, "ttlRollbackGrantor", "super_admin")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = ttl_flag
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-rollback-expired-{uuid.uuid4().hex}",
            "by": grantor_id,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Finite grant expired before the TTL flag was rolled back",
            "purpose": "system_verification_failure",
            "duration_hours": 24,
            "expires_at": (granted_at + timedelta(hours=24)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
        }
        driver.driver_metadata = metadata
        db.session.commit()

        driver = db.session.get(DriverProfile, driver_id)
        assert AdminOnlineOverrideService.is_active(driver, now=now) is False
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver, now=now) is True

        result = AdminOnlineOverrideService.run_expiry_sweep(now=now)
        assert result["expired"] >= 1, result

        db.session.expire_all()
        driver = db.session.get(DriverProfile, driver_id)
        assert driver.driver_metadata["admin_online_override"]["enabled"] is False
        assert driver.is_online is False
        assert driver.is_available is False

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, grantor_id),
    )


def test_pre_ttl_indefinite_legacy_record_remains_compatible_until_transition(app):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "leg")
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
        driver = db.session.get(DriverProfile, driver_id)
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "by": 1,
            "at": datetime.now(timezone.utc).isoformat(),
            "reason": "Existing indefinite override awaiting approved inventory",
        }
        driver.driver_metadata = metadata
        db.session.commit()
        driver = db.session.get(DriverProfile, driver_id)
        assert AdminOnlineOverrideService.is_active(driver) is True
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver) is False

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_system_verification_override_does_not_bypass_kyc_approval_or_licence(
    app, monkeypatch
):
    from app.transport.models import VerificationTier
    from app.transport.services.go_live_service import can_go_live
    import app.auth.kyc_compliance as kyc_compliance

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "scp")
    now = datetime.now(timezone.utc)
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        driver.compliance_status = ComplianceStatus.APPROVED
        driver.verification_tier = VerificationTier.PENDING
        driver.license_number = "TEST-LICENCE-SCOPED"
        driver.license_expiry = now + timedelta(days=365)
        driver.license_verified = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-scoped-{uuid.uuid4().hex}",
            "by": 1,
            "at": now.isoformat(),
            "granted_at": now.isoformat(),
            "reason": "Only platform verification has a temporary system failure",
            "purpose": "system_verification_failure",
            "duration_hours": 72,
            "expires_at": (now + timedelta(hours=72)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
        }
        driver.driver_metadata = metadata
        db.session.commit()

        monkeypatch.setattr(kyc_compliance, "driver_go_live_kyc_qualified", lambda user_id: True)
        assert can_go_live(driver).ready is True

        monkeypatch.setattr(kyc_compliance, "driver_go_live_kyc_qualified", lambda user_id: False)
        checklist = can_go_live(driver)
        assert checklist.ready is False
        assert "kyc" in {item.key for item in checklist.checks if item.required and not item.ok}

        monkeypatch.setattr(kyc_compliance, "driver_go_live_kyc_qualified", lambda user_id: True)
        driver.compliance_status = ComplianceStatus.PENDING_REVIEW
        checklist = can_go_live(driver)
        assert checklist.ready is False
        assert "approval" in {item.key for item in checklist.checks if item.required and not item.ok}

        driver.compliance_status = ComplianceStatus.APPROVED
        driver.license_number = None
        checklist = can_go_live(driver)
        assert checklist.ready is False
        assert "licence" in {item.key for item in checklist.checks if item.required and not item.ok}

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_controlled_testing_override_is_rejected_outside_test_mode(app, admin_client):
    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "tst")
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        app.config["TESTING"] = False

    response = admin_client.post(
        _admin_override_url(app, driver_id),
        json={
            "action": "grant",
            "duration_hours": 24,
            "purpose": "controlled_testing",
            "reason": "Controlled non-production testing only",
        },
    )
    assert response.status_code == 422
    with app.app_context():
        driver = db.session.get(DriverProfile, driver_id)
        assert not (driver.driver_metadata or {}).get("admin_online_override", {}).get("enabled")

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_T28_expired_override_cannot_restore_availability_without_normal_go_live(app):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    from app.transport.services.provider_service import get_provider_service
    from app.utils.exceptions import ValidationError

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT28")
    now = datetime.now(timezone.utc)
    granted_at = now - timedelta(hours=25)

    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = False
        driver.is_available = False
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": False,
            "grant_id": f"test-revoked-{uuid.uuid4().hex}",
            "by": 1,
            "at": granted_at.isoformat(),
            "granted_at": granted_at.isoformat(),
            "reason": "Test-only previously expired administrative exception",
            "duration_hours": 24,
            "expires_at": (granted_at + timedelta(hours=24)).isoformat(),
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
            "purpose": "system_verification_failure",
            "expired_at": now.isoformat(),
        }
        driver.driver_metadata = metadata
        db.session.commit()

        driver = db.session.get(DriverProfile, driver_id)
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver, now=now)

        with pytest.raises(ValidationError, match="Normal go-live reactivation"):
            get_provider_service().set_driver_operational_status(
                driver_id=driver_id,
                user_id=driver.user_id,
                is_available=True,
            )

        db.session.expire_all()
        driver = db.session.get(DriverProfile, driver_id)
        assert driver.is_online is False
        assert driver.is_available is False

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )




def test_T30_admin_driver_detail_displays_kampala_and_utc_expiry(
    app, admin_client, monkeypatch
):
    """Expiry is human-readable and revocation remains available after sealing."""
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    monkeypatch.setitem(app.config, "TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", False)
    monkeypatch.setattr(
        AdminOnlineOverrideService,
        "ttl_enforcement_locked",
        classmethod(lambda cls: True),
    )
    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT30")
    grantor_id = _make_role_user(app, "expiryDisplayGrantor", "super_admin")
    driver_code = _driver_code(app, driver_id)
    granted_at = "2030-02-02T13:30:00+00:00"
    expires_at = "2030-02-03T13:30:00+00:00"

    with app.app_context():
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        metadata = dict(driver.driver_metadata or {})
        metadata["admin_online_override"] = {
            "enabled": True,
            "grant_id": f"test-kampala-expiry-{uuid.uuid4().hex}",
            "by": grantor_id,
            "at": granted_at,
            "granted_at": granted_at,
            "reason": "Display the exact time in the driver's override panel",
            "purpose": "system_verification_failure",
            "duration_hours": 24,
            "expires_at": expires_at,
            "first_used_at": None,
            "previous_grant_id": None,
            "legacy_transition": False,
        }
        driver.driver_metadata = metadata
        db.session.commit()

    response = admin_client.get(
        _admin_page_url(
            app,
            "transport_admin.admin_driver_detail",
            driver_code=driver_code,
        )
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Expires: 3 February 2030, 16:30 EAT" in html
    assert "UTC audit time: 2030-02-03 13:30:00 UTC" in html
    assert expires_at not in html
    assert "Strict expiry enforcement remains permanently locked." in html
    assert 'data-override-action="grant"' not in html
    assert 'data-override-action="renew"' not in html
    assert 'data-override-action="revoke"' in html
    assert "Revoke active override" in html

    with app.app_context():
        assert AdminOnlineOverrideService.ttl_enabled() is True
        assert AdminOnlineOverrideService.ttl_mutations_enabled() is False

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, grantor_id),
    )


def test_T31_database_policy_seal_fences_old_connections_and_is_one_way(
    app, monkeypatch
):
    from hashlib import sha256
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.transport.models import TransportAdminOverridePolicy
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideConflictError,
        OverrideFeatureDisabledError,
    )

    token = "test-only-policy-token-" + ("x" * 48)
    monkeypatch.setitem(app.config, "TRANSPORT_OVERRIDE_POLICY_TOKEN", token)
    monkeypatch.setitem(app.config, "TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", True)
    actor_id = _make_role_user(app, "ttlSealOwner", "owner")
    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT31")
    legacy_user_id, legacy_driver_id, legacy_vehicle_id, legacy_history_id = (
        _make_matchable_driver(app, "ovrT31L")
    )

    try:
        with app.app_context():
            # Force a fresh connection so the SQLAlchemy connect hook loads
            # this test deployment's secret proof before policy activation.
            db.session.remove()
            db.engine.dispose()
            actor = db.session.get(User, actor_id)
            policy = TransportAdminOverridePolicy.query.filter_by(
                singleton_id=AdminOnlineOverrideService.TTL_POLICY_SINGLETON_ID
            ).one()
            assert policy.sealed is False

            driver = db.session.get(DriverProfile, driver_id)
            metadata = dict(driver.driver_metadata or {})
            metadata["admin_online_override"] = {
                "enabled": True,
                "by": actor_id,
                "at": datetime.now(timezone.utc).isoformat(),
                "reason": "Unconverted legacy override must block the permanent seal",
            }
            driver.driver_metadata = metadata
            db.session.commit()

            with pytest.raises(
                OverrideConflictError,
                match="Strict expiry cannot be sealed while",
            ):
                AdminOnlineOverrideService.seal_ttl_enforcement(
                    actor=actor,
                    apply=False,
                )
            policy = TransportAdminOverridePolicy.query.filter_by(singleton_id=1).one()
            assert policy.sealed is False

            # Resolve this test's only dirty override; preview must make no
            # persistent policy change.
            driver = db.session.get(DriverProfile, driver_id)
            driver.driver_metadata = {}
            driver.is_online = False
            driver.is_available = False
            db.session.commit()

            preview = AdminOnlineOverrideService.seal_ttl_enforcement(
                actor=actor,
                apply=False,
            )
            assert preview["read_only"] is True
            assert preview["eligible"] is True
            policy = TransportAdminOverridePolicy.query.filter_by(singleton_id=1).one()
            assert policy.sealed is False

            sealed = AdminOnlineOverrideService.seal_ttl_enforcement(
                actor=actor,
                approval_reference="TEST-APPROVAL-TTL-LOCK-01",
                lock_reason="The reviewed legacy inventory is clean and expiry is permanent.",
                apply=True,
            )
            assert sealed["locked"] is True
            assert sealed["already_locked"] is False
            db.session.expire_all()
            policy = TransportAdminOverridePolicy.query.filter_by(singleton_id=1).one()
            assert policy.sealed is True
            assert policy.sealed_by == actor_id
            assert policy.app_token_hash == sha256(token.encode("utf-8")).hexdigest()

            # An eventless pre-TTL legacy projection written after the seal
            # cannot fall through to the old indefinite-override compatibility path.
            legacy_driver = db.session.get(DriverProfile, legacy_driver_id)
            legacy_driver.driver_metadata = {
                **(legacy_driver.driver_metadata or {}),
                "admin_online_override": {
                    "enabled": True,
                    "by": actor_id,
                    "at": datetime.now(timezone.utc).isoformat(),
                    "reason": "Adversarial eventless legacy projection after seal",
                },
            }
            legacy_driver.is_online = True
            legacy_driver.is_available = True
            with pytest.raises(DBAPIError, match="eventless legacy or malformed override"):
                db.session.commit()
            db.session.rollback()
            legacy_driver = db.session.get(DriverProfile, legacy_driver_id)
            assert legacy_driver.is_online is False
            assert legacy_driver.is_available is False
            assert AdminOnlineOverrideService._latest_override_event(legacy_driver_id) is None

            # Turning off grant creation must not turn off expiry enforcement.
            app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
            assert AdminOnlineOverrideService.ttl_enabled() is True
            assert AdminOnlineOverrideService.ttl_mutations_enabled() is False
            assert AdminOnlineOverrideService.policy_connection_authenticated() is True
            with pytest.raises(OverrideFeatureDisabledError):
                AdminOnlineOverrideService.require_ttl_enabled()

            # Policy state is one-way: ordinary application privileges cannot
            # update it back, delete it or truncate its table.
            with pytest.raises(DBAPIError):
                db.session.execute(text(
                    "UPDATE transport_admin_override_policy "
                    "SET sealed = false, sealed_at = NULL, sealed_by = NULL, "
                    "approval_reference = NULL, lock_reason = NULL, app_token_hash = NULL "
                    "WHERE singleton_id = 1"
                ))
                db.session.commit()
            db.session.rollback()

            with pytest.raises(DBAPIError):
                db.session.execute(text(
                    "DELETE FROM transport_admin_override_policy WHERE singleton_id = 1"
                ))
                db.session.commit()
            db.session.rollback()

            with pytest.raises(DBAPIError):
                db.session.execute(text("TRUNCATE transport_admin_override_policy"))
                db.session.commit()
            db.session.rollback()

            # A custom GUC is not proof by itself. An old/misconfigured build
            # with no correct secret cannot mutate driver profiles after seal.
            with pytest.raises(DBAPIError):
                with db.engine.begin() as connection:
                    connection.execute(
                        text(
                            "SELECT set_config("
                            "'afcon360.transport_override_policy_token', :token, true)"
                        ),
                        {"token": "old-build-with-no-secret"},
                    )
                    connection.execute(
                        text(
                            "UPDATE driver_profiles SET is_online = false "
                            "WHERE id = :driver_id"
                        ),
                        {"driver_id": driver_id},
                    )

            # Correct policy-aware connections remain able to write. This driver
            # has a terminal revoke event, so exercise an unrelated field rather
            # than attempting online activation without normal reactivation.
            driver = db.session.get(DriverProfile, driver_id)
            driver.is_available = False
            db.session.commit()
            assert db.session.get(DriverProfile, driver_id).is_available is False

    finally:
        # The seal is permanent in real use. Only this isolated test database
        # is reset through explicit table-owner recovery so later tests are
        # not left under the test token. There is no application unlock path.
        with app.app_context():
            db.session.remove()
            with db.engine.begin() as connection:
                connection.execute(text(
                    "ALTER TABLE transport_admin_override_policy "
                    "DISABLE TRIGGER trg_transport_admin_override_policy_guard"
                ))
                connection.execute(text(
                    "UPDATE transport_admin_override_policy SET "
                    "sealed = false, sealed_at = NULL, sealed_by = NULL, "
                    "approval_reference = NULL, lock_reason = NULL, "
                    "app_token_hash = NULL, inventory_snapshot = '{}'::jsonb "
                    "WHERE singleton_id = 1"
                ))
                connection.execute(text(
                    "ALTER TABLE transport_admin_override_policy "
                    "ENABLE TRIGGER trg_transport_admin_override_policy_guard"
                ))
                connection.execute(text(
                    'UPDATE driver_profiles SET "metadata" = \'{}\'::jsonb, '
                    "is_online = false, is_available = false "
                    "WHERE id IN (:driver_id, :legacy_driver_id)"
                ), {
                    "driver_id": driver_id,
                    "legacy_driver_id": legacy_driver_id,
                })
            AdminOnlineOverrideService._cache_ttl_enforcement_lock(False)
            db.session.remove()
            db.engine.dispose()

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (DriverVehicleHistory, legacy_history_id),
        (DriverProfile, legacy_driver_id),
        (Vehicle, legacy_vehicle_id),
        (User, legacy_user_id),
        (User, actor_id),
    )


@pytest.mark.parametrize(
    "raw_override",
    [
        pytest.param(
            {"enabled": "false", "by": 1, "at": "2030-01-01T00:00:00+00:00", "reason": "malformed flag value"},
            id="string-false",
        ),
        pytest.param(
            {"enabled": 1, "by": 1, "at": "2030-01-01T00:00:00+00:00", "reason": "malformed integer flag"},
            id="integer-flag",
        ),
        pytest.param(
            {"by": 1, "at": "2030-01-01T00:00:00+00:00", "reason": "missing enabled flag"},
            id="missing-flag",
        ),
        pytest.param("malformed-json-projection", id="non-object-projection"),
    ],
)
def test_T32_malformed_override_projection_never_enters_supply(app, raw_override):
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    from app.transport.services.provider_service import get_provider_service

    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT32")
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        driver.compliance_status = ComplianceStatus.APPROVED
        driver.driver_metadata = {
            **(driver.driver_metadata or {}),
            "admin_online_override": raw_override,
        }
        db.session.commit()
        driver = db.session.get(DriverProfile, driver_id)

        assert AdminOnlineOverrideService.is_active(driver) is False
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver) is True

        pool = get_provider_service().get_available_drivers(limit=500)
        assert driver_id not in {entry["driver_id"] for entry in pool}

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
    )


def test_T33_stripped_finite_projection_cannot_be_reclassified_as_legacy(app):
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.models import TransportAdminOverrideEvent
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideConflictError,
    )

    actor_id = _make_role_user(app, "projectionAuditOwner", "super_admin")
    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT33")
    now = datetime.now(timezone.utc)
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = False
        actor = db.session.get(User, actor_id)
        driver = db.session.get(DriverProfile, driver_id)
        driver.is_online = True
        driver.is_available = True
        driver.is_online = True
        driver.is_available = True
        grant_id = f"finite-ledger-{uuid.uuid4().hex}"
        expires_at = now + timedelta(hours=24)
        driver.driver_metadata = {
            **(driver.driver_metadata or {}),
            "admin_online_override": {
                "enabled": True,
                "grant_id": grant_id,
                "by": actor_id,
                "at": now.isoformat(),
                "granted_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
                "duration_hours": 24,
                "purpose": "system_verification_failure",
                "reason": "Original finite grant evidence retained in append-only ledger",
            },
        }
        db.session.commit()
        # The DB trigger, not a Python helper, records all app versions.
        ledger_event = (
            TransportAdminOverrideEvent.query
            .filter_by(driver_id=driver_id, event_type="grant")
            .order_by(TransportAdminOverrideEvent.id.desc())
            .first()
        )
        assert ledger_event is not None

        # The append-only ledger must reject direct application INSERTs too.
        # Otherwise a caller could forge normal_reactivation and clear the
        # reactivation gate without passing the go-live authority.
        with pytest.raises(
            DBAPIError,
            match="may only be appended by the driver metadata capture trigger",
        ):
            db.session.execute(
                text("""
                    INSERT INTO transport_admin_override_events (
                        event_uuid, driver_id, event_type, event_at, payload
                    ) VALUES (
                        :event_uuid, :driver_id, 'normal_reactivation',
                        :event_at, '{}'::jsonb
                    )
                """),
                {
                    "event_uuid": str(uuid.uuid4()),
                    "driver_id": driver_id,
                    "event_at": now,
                },
            )
            db.session.commit()
        db.session.rollback()

        # Prove the generic audit table is not the source of truth: deleting
        # its mirrored row must not erase the immutable Transport event.
        DataChangeLog.query.filter_by(
            entity_type="transport_driver",
            entity_id=str(driver_id),
            operation="driver_admin_online_override_grant",
        ).delete(synchronize_session=False)
        db.session.commit()
        assert AdminOnlineOverrideService._finite_grant_audit_exists(driver_id) is True

        # Direct mutation and truncation of the dedicated ledger are rejected.
        with pytest.raises(DBAPIError):
            db.session.execute(
                text(
                    "UPDATE transport_admin_override_events "
                    "SET reason = 'tampered' WHERE id = :event_id"
                ),
                {"event_id": ledger_event.id},
            )
            db.session.commit()
        db.session.rollback()
        with pytest.raises(DBAPIError):
            db.session.execute(
                text(
                    "DELETE FROM transport_admin_override_events WHERE id = :event_id"
                ),
                {"event_id": ledger_event.id},
            )
            db.session.commit()
        db.session.rollback()
        with pytest.raises(DBAPIError):
            db.session.execute(text("TRUNCATE transport_admin_override_events"))
            db.session.commit()
        db.session.rollback()

        driver = db.session.get(DriverProfile, driver_id)
        # Remove finite JSON projection fields while leaving enabled=true.
        # The DB trigger appends a revoke event and forces the driver offline;
        # the earlier grant event remains as the durable evidence.
        driver.driver_metadata = {
            **(driver.driver_metadata or {}),
            "admin_online_override": {
                "enabled": True,
                "by": actor_id,
                "at": now.isoformat(),
                "reason": "Projection stripped after an earlier finite grant",
            },
        }
        db.session.commit()
        driver = db.session.get(DriverProfile, driver_id)
        assert driver.is_online is False
        assert driver.is_available is False
        assert AdminOnlineOverrideService._finite_grant_audit_exists(driver_id) is True

        # Even while the legacy feature flag is OFF, retained grant audit
        # evidence prevents the stripped projection from being considered active.
        assert AdminOnlineOverrideService.is_active(driver) is False
        assert AdminOnlineOverrideService.requires_normal_reactivation(driver) is True

        inventory = AdminOnlineOverrideService.inventory_legacy_overrides(actor=actor)
        item = next(x for x in inventory["items"] if x["driver_code"] == driver.driver_code)
        assert item["category"] == "malformed_timebound"
        assert item["metadata_error"] == "finite_grant_audit_without_finite_current_projection"
        assert inventory["counts"]["audit_projection_mismatch"] >= 1

        with pytest.raises(OverrideConflictError, match="finite-grant evidence"):
            AdminOnlineOverrideService.transition_legacy_overrides(
                driver_codes=[driver.driver_code],
                actor=actor,
                approval_reference="TEST-APPROVAL-NO-FALSE-LEGACY",
                transition_reason="Prevent damaged finite grant from being treated as indefinite",
                apply=True,
            )

        # Expiry worker also terminates an enabled record with stripped finite
        # metadata when the append-only grant audit proves it was time-bound.
        current = db.session.get(DriverProfile, driver_id)
        expired, _notices = AdminOnlineOverrideService._expire_one(
            current,
            now=now + timedelta(minutes=1),
        )
        assert expired is True
        assert current.is_online is False
        assert current.is_available is False
        assert current.driver_metadata["admin_online_override"]["enabled"] is False
        assert current.driver_metadata["admin_online_override"]["expiry_failure_reason"] == (
            "finite_grant_audit_without_finite_current_projection"
        )
        db.session.commit()

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, actor_id),
    )



def test_T34_seal_requires_owner_role_and_high_entropy_policy_token(app, monkeypatch):
    from app.transport.models import TransportAdminOverridePolicy
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
        OverrideConflictError,
    )

    monkeypatch.setitem(app.config, "TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", True)
    monkeypatch.setitem(app.config, "TRANSPORT_OVERRIDE_POLICY_TOKEN", "short-token")
    admin_id = _make_role_user(app, "sealOrdinaryAdmin", "admin")
    owner_id = _make_role_user(app, "sealHighEntropyOwner", "owner")

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
        admin = db.session.get(User, admin_id)
        owner = db.session.get(User, owner_id)

        with pytest.raises(OverrideAuthorizationError, match="global owner or super_admin"):
            AdminOnlineOverrideService.seal_ttl_enforcement(
                actor=admin,
                apply=False,
            )

        with pytest.raises(OverrideConflictError, match="at least 32 bytes"):
            AdminOnlineOverrideService.seal_ttl_enforcement(
                actor=owner,
                apply=False,
            )

        policy = TransportAdminOverridePolicy.query.filter_by(singleton_id=1).one()
        assert policy.sealed is False

    _delete(
        app,
        (User, admin_id),
        (User, owner_id),
    )

def test_T36_inventory_finds_immutable_history_when_entire_projection_is_missing(app):
    from app.transport.models import TransportAdminOverrideEvent
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    actor_id = _make_role_user(app, "missingProjectionAuditor", "super_admin")
    user_id, driver_id, vehicle_id, history_id = _make_matchable_driver(app, "ovrT36")
    now = datetime.now(timezone.utc)

    with app.app_context():
        actor = db.session.get(User, actor_id)
        driver = db.session.get(DriverProfile, driver_id)
        driver.driver_metadata = {
            **(driver.driver_metadata or {}),
            "admin_online_override": {
                "enabled": True,
                "grant_id": f"missing-projection-{uuid.uuid4().hex}",
                "by": actor_id,
                "at": now.isoformat(),
                "granted_at": now.isoformat(),
                "duration_hours": 24,
                "expires_at": (now + timedelta(hours=24)).isoformat(),
                "purpose": "system_verification_failure",
                "reason": "Historical grant used to prove the inventory path",
            },
        }
        db.session.commit()
        assert TransportAdminOverrideEvent.query.filter_by(
            driver_id=driver_id, event_type="grant"
        ).first() is not None

        # Remove the complete JSON projection, not merely its finite fields.
        driver = db.session.get(DriverProfile, driver_id)
        driver.driver_metadata = {
            key: value
            for key, value in (driver.driver_metadata or {}).items()
            if key != "admin_online_override"
        }
        db.session.commit()

        inventory = AdminOnlineOverrideService.inventory_legacy_overrides(actor=actor)
        item = next(
            row for row in inventory["items"]
            if row["driver_code"] == driver.driver_code
        )
        assert item["category"] == "malformed_override_metadata"
        assert item["metadata_error"] == (
            "override_projection_missing_with_immutable_history"
        )
        assert inventory["counts"]["history_without_projection"] >= 1
        assert inventory["counts"]["audit_projection_mismatch"] >= 1
        assert inventory["counts"]["malformed_override_metadata"] >= 1

    _delete(
        app,
        (DriverVehicleHistory, history_id),
        (DriverProfile, driver_id),
        (Vehicle, vehicle_id),
        (User, user_id),
        (User, actor_id),
    )



def test_T35_unreadable_override_history_fails_closed_for_supply(app, monkeypatch):
    from types import SimpleNamespace
    from app.transport.services import admin_online_override_service as override_module
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    # Simulate the immutable event ledger being unavailable while the driver
    # projection has been stripped. An unknown history state must not be
    # mistaken for a clean driver with no prior override.
    driver = SimpleNamespace(
        id=987654321,
        is_deleted=False,
        compliance_status=ComplianceStatus.APPROVED,
        driver_metadata={},
    )
    monkeypatch.setattr(
        AdminOnlineOverrideService,
        "_latest_override_event",
        staticmethod(lambda driver_id: override_module._OVERRIDE_HISTORY_UNAVAILABLE),
    )

    assert AdminOnlineOverrideService.requires_normal_reactivation(driver) is True
