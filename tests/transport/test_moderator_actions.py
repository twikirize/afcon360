"""T-10 behavioral proof: moderate_action writes real columns / delegates.

The old body wrote verification_status / verified_at / rejection_reason,
none of which are columns on Vehicle or DriverProfile, so approve/reject
committed nothing (with a success flash). The fix (Option B, ratified):

- vehicle approve/reject writes real columns directly (item.status ->
  'active' / 'rejected'), with hasattr guards for verified_at /
  rejection_reason (matching the admin moderator twin).
- driver approve/reject delegates to
  ProviderService.update_driver_status (same implementation the admin
  approve routes use).
- The Booking branch is unchanged by design.

provider.py's update_vehicle_status permission gate is NOT touched in this
node; vehicle does not delegate to it.
"""
import uuid
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("db_session")


def _moderator_public_id(app, db_session):
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole

    uid = uuid.uuid4().hex[:8]
    mod = User(
        username=f"mod_{uid}",
        email=f"mod_{uid}@example.com",
        is_verified=True,
        is_active=True,
    )
    mod.set_password("TestPass123!")
    db_session.add(mod)
    db_session.flush()
    # Moderator role only: require_moderator passes it, and the moderate
    # endpoints are public past the coarse before_request gate (2a), so
    # no admin role is needed to reach moderate_action.
    role = Role.query.filter_by(name="moderator").first()
    if role is None:
        role = Role(name="moderator", scope="global")
        db_session.add(role)
        db_session.flush()
    db_session.add(UserRole(user_id=mod.id, role_id=role.id))
    db_session.commit()
    return mod.public_id


def _mod_client(client, public_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = public_id
        sess["_fresh"] = True
    return client


def _vehicle(db_session, status="pending"):
    from app.transport.models import Vehicle

    uid = uuid.uuid4().hex[:8].upper()
    v = Vehicle(
        owner_type="driver",
        owner_id=1,
        license_plate=f"UG{uid}",
        make="Test",
        model="Model",
        year=2023,
        vehicle_type="Sedan",
        vehicle_class="comfort",
        passenger_capacity=4,
        current_location={"latitude": 1.2, "longitude": 3.4},
        status=status,
    )
    db_session.add(v)
    db_session.flush()
    db_session.commit()
    return v


def _driver(db_session, *, status="pending_review", online=False, available=False):
    from app.identity.models.user import User
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier

    uid = uuid.uuid4().hex[:8]
    user = User(
        username=f"drv_{uid}",
        email=f"drv_{uid}@example.com",
        is_verified=True,
        is_active=True,
    )
    user.set_password("TestPass123!")
    db_session.add(user)
    db_session.flush()
    profile = DriverProfile(
        user_id=user.id,
        driver_code=f"MD-{uid[:6].upper()}",
        verification_tier=(
            VerificationTier.PLATFORM_VERIFIED
            if status in {"approved", "suspended"}
            else VerificationTier.PENDING
        ),
        compliance_status=ComplianceStatus(status),
        is_active=True,
        is_online=online,
        is_available=available,
        vehicle_classes=["comfort"],
    )
    db_session.add(profile)
    db_session.flush()
    db_session.commit()
    return profile


def _booking(db_session):
    from datetime import datetime, timedelta, timezone

    from app.identity.models.user import User
    from app.transport.models import (
        Booking,
        ProviderType,
        ServiceType,
    )

    uid = uuid.uuid4().hex[:8]
    booker = User(
        username=f"bkr_{uid}",
        email=f"bkr_{uid}@example.com",
        is_verified=True,
        is_active=True,
    )
    booker.set_password("TestPass123!")
    db_session.add(booker)
    db_session.flush()
    booking = Booking(
        user_id=booker.id,
        provider_type=ProviderType.INDIVIDUAL_DRIVER,
        service_type=ServiceType.ON_DEMAND,
        pickup_location={"latitude": 1.2, "longitude": 3.4},
        dropoff_location={"latitude": 5.6, "longitude": 7.8},
        pickup_time=datetime.now(timezone.utc) + timedelta(hours=2),
        passenger_count=1,
        base_price=100.00,
        currency="USD",
        status="pending_payment",
    )
    db_session.add(booking)
    db_session.flush()
    db_session.commit()
    return booking


def test_moderate_vehicle_writes_status_directly(app, client, db_session):
    from app.transport.models import Vehicle

    vehicle = _vehicle(db_session, status="pending")
    vid = vehicle.id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/vehicle/{vid}/approve", follow_redirects=False
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "active"

    resp = _authed.post(
        f"/transport/moderate/vehicle/{vid}/reject",
        data={"reason": "duplicate listing"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "rejected"


def test_moderate_driver_approve_delegates_to_service(
    app, client, db_session, monkeypatch
):
    import app.transport.services.go_live_service as go_live
    from app.transport.models import ComplianceStatus, DriverProfile
    monkeypatch.setattr(
        go_live, "can_go_live",
        lambda driver: SimpleNamespace(ready=True, checks=[]),
    )

    profile = _driver(db_session)
    pid = profile.id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/driver/{pid}/approve", follow_redirects=False
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert (
        db_session.get(DriverProfile, pid).compliance_status
        == ComplianceStatus.APPROVED
    )


def test_moderate_booking_approve_unchanged(app, client, db_session):
    from app.transport.models import Booking, BookingStatus

    booking = _booking(db_session)
    bid = booking.id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/booking/{bid}/approve", follow_redirects=False
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Booking, bid).status == BookingStatus.CONFIRMED


# --- BL-19 (reconciled): rejection reason required, not yet persisted ---
#
# Vehicle has no rejection_reason column and
# ProviderService.update_driver_status has no reason parameter, so the
# required reason cannot be stored on the model (authoritative
# persistence is deferred schema work). The moderator must still supply
# it: the reason is required, and it is captured in the audit trail so
# it is never silently discarded. Booking (cancellation_reason) and
# flag (create_flag) paths persist the reason and are unchanged.


def test_bl19_vehicle_reject_requires_reason(app, client, db_session):
    from unittest.mock import patch

    import app.admin.moderator.routes as twin_mod
    from app.transport.models import Vehicle

    vid = _vehicle(db_session, status="pending").id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/vehicle/{vid}/reject",
        data={},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "pending"

    with patch.object(
        twin_mod, "_audit_moderation_reason", autospec=True
    ) as mock_audit:
        resp = _authed.post(
            f"/transport/moderate/vehicle/{vid}/reject",
            data={"reason": "duplicate listing"},
            follow_redirects=False,
        )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "rejected"
    mock_audit.assert_called_once_with(
        "vehicle", vid, "duplicate listing"
    )


def test_bl19_driver_reject_requires_reason(app, client, db_session):
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.models import ComplianceStatus, DriverProfile

    pid = _driver(db_session).id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/driver/{pid}/reject",
        data={},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert (
        db_session.get(DriverProfile, pid).compliance_status
        == ComplianceStatus.PENDING_REVIEW
    )

    resp = _authed.post(
        f"/transport/moderate/driver/{pid}/reject",
        data={"reason": "expired licence"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    reviewed = db_session.get(DriverProfile, pid)
    assert reviewed.compliance_status == ComplianceStatus.REVOKED
    audit = DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(pid),
        operation="driver_review_reject",
    ).one()
    assert audit.new_value["reason"] == "expired licence"


def test_bl19_reject_forms_require_reason_field(app, client, db_session):
    # BL-17/18: transport.moderate* detail pages are retired onto the
    # canonical admin views. Legacy URLs stay guarded and redirect.
    vid = _vehicle(db_session, status="pending").id
    driver = _driver(db_session)
    pid = driver.id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.get(f"/transport/moderate/vehicle/{vid}")
    assert resp.status_code == 302
    assert resp.headers.get("Location", "").endswith(
        f"/admin/moderator/transport/vehicle/{vid}"
    )

    resp = _authed.get(f"/transport/moderate/driver/{pid}")
    assert resp.status_code == 302
    assert resp.headers.get("Location", "").endswith(
        f"/admin/moderator/transport/driver/{driver.driver_code}"
    )

    resp = _authed.get("/transport/moderate")
    assert resp.status_code == 302
    assert resp.headers.get("Location", "").endswith(
        "/admin/moderator/transport"
    )


def test_bl19_booking_reject_still_requires_and_persists_reason(
    app, client, db_session
):
    from app.transport.models import Booking, BookingStatus

    booking = _booking(db_session)
    bid = booking.id
    _authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _authed.post(
        f"/transport/moderate/booking/{bid}/reject",
        data={},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Booking, bid).status != BookingStatus.CANCELLED

    resp = _authed.post(
        f"/transport/moderate/booking/{bid}/reject",
        data={"reason": "duplicate request"},
        follow_redirects=False,
    )
    assert resp.status_code == 302
    db_session.expire_all()
    rejected = db_session.get(Booking, bid)
    assert rejected.status == BookingStatus.CANCELLED
    assert rejected.cancellation_reason == "duplicate request"


# --- BL-17/18: canonical admin twin (admin.moderator.transport_*) ---
#
# The twin is the nav-linked canonical surface. These tests prove it
# actually performs every verb before the transport.moderate* surface
# is retired onto it: approve (merged semantics), reject (required +
# audit-captured), suspend (real flags + audit-captured), flag, and
# guards. Twin URLs live under /admin/moderator/transport/.


def _plain_public_id(app, db_session):
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole

    uid = uuid.uuid4().hex[:8]
    user = User(
        username=f"plain_{uid}",
        email=f"plain_{uid}@example.com",
        is_verified=True,
        is_active=True,
    )
    user.set_password("TestPass123!")
    db_session.add(user)
    db_session.flush()
    role = Role.query.filter_by(name="user").first()
    if role is None:
        role = Role(name="user", scope="global")
        db_session.add(role)
        db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=role.id))
    db_session.commit()
    return user.public_id


def _twin(poster, entity_type, entity_id, action, **kw):
    return poster.post(
        f"/admin/moderator/transport/action/{entity_type}/{entity_id}/{action}",
        follow_redirects=False,
        **kw,
    )


def test_twin_guards_deny_plain_user(app, client, db_session):
    from app.transport.models import Vehicle

    vid = _vehicle(db_session, status="pending").id
    authed = _mod_client(client, _plain_public_id(app, db_session))

    # Twin denial: require_role aborts 403; the admin blueprint 403
    # handler redirects non-admins to index. Safe = redirect + no
    # mutation (proven below). Transport surface aborts bare 403.
    resp = _twin(authed, "vehicle", vid, "approve")
    assert resp.status_code == 302
    assert resp.headers.get("Location") == "/"
    assert (
        authed.post(
            f"/transport/moderate/vehicle/{vid}/approve",
            follow_redirects=False,
        ).status_code
        == 403
    )
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "pending"


def test_twin_vehicle_approve(app, client, db_session):
    from app.transport.models import Vehicle

    vid = _vehicle(db_session, status="pending").id
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _twin(authed, "vehicle", vid, "approve")
    assert resp.status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "active"


def test_twin_driver_approve_merged(app, client, db_session, monkeypatch):
    import app.transport.services.go_live_service as go_live
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier

    monkeypatch.setattr(
        go_live, "can_go_live",
        lambda driver: SimpleNamespace(ready=True, checks=[]),
    )
    pid = _driver(db_session).id
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _twin(authed, "driver", pid, "approve")
    assert resp.status_code == 302
    db_session.expire_all()
    approved = db_session.get(DriverProfile, pid)
    assert approved.compliance_status == ComplianceStatus.APPROVED
    assert approved.verification_tier == VerificationTier.PLATFORM_VERIFIED


def test_twin_reject_requires_reason_and_audits(app, client, db_session):
    from unittest.mock import patch

    import app.admin.moderator.routes as twin_mod
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.models import DriverProfile, Vehicle

    vid = _vehicle(db_session, status="pending").id
    pid = _driver(db_session).id
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    assert _twin(authed, "vehicle", vid, "reject", data={}).status_code == 302
    assert _twin(authed, "driver", pid, "reject", data={}).status_code == 302
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "pending"

    with patch.object(
        twin_mod, "_audit_moderation_reason", autospec=True
    ) as mock_audit:
        assert (
            _twin(
                authed, "vehicle", vid, "reject",
                data={"reason": "stolen plates"},
            ).status_code
            == 302
        )
        assert (
            _twin(
                authed, "driver", pid, "reject",
                data={"reason": "fake licence"},
            ).status_code
            == 302
        )
    db_session.expire_all()
    assert db_session.get(Vehicle, vid).status == "rejected"
    assert mock_audit.call_count == 1
    assert mock_audit.call_args_list[0].args[2] == "stolen plates"
    driver_audit = DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(pid),
        operation="driver_review_reject",
    ).one()
    assert driver_audit.new_value["reason"] == "fake licence"


def test_twin_suspend_persists_real_state(app, client, db_session):
    from unittest.mock import patch

    import app.admin.moderator.routes as twin_mod
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.models import ComplianceStatus, DriverProfile, Vehicle

    vid = _vehicle(db_session, status="active").id
    profile = _driver(db_session, status="approved", online=True, available=True)
    pid = profile.id
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    with patch.object(
        twin_mod, "_audit_moderation_reason", autospec=True
    ) as mock_audit:
        assert (
            _twin(
                authed, "vehicle", vid, "suspend",
                data={"reason": "accident"},
            ).status_code
            == 302
        )
        assert (
            _twin(
                authed, "driver", pid, "suspend",
                data={"reason": "reckless"},
            ).status_code
            == 302
        )
    db_session.expire_all()
    suspended = db_session.get(DriverProfile, pid)
    assert db_session.get(Vehicle, vid).is_available is False
    assert suspended.compliance_status == ComplianceStatus.SUSPENDED
    assert suspended.is_online is False
    assert suspended.is_available is False
    assert mock_audit.call_count == 1
    driver_audit = DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(pid),
        operation="driver_review_suspend",
    ).one()
    assert driver_audit.new_value["reason"] == "reckless"


def test_twin_driver_view_renders(app, client, db_session):
    driver = _driver(db_session)
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = authed.get(f"/admin/moderator/transport/driver/{driver.driver_code}")
    assert resp.status_code == 200


def test_twin_driver_search(app, client, db_session):
    _driver(db_session)
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = authed.get("/admin/moderator/transport/drivers?search=BL22")
    assert resp.status_code == 200


def test_twin_reject_forms_have_reason(app, client, db_session):
    vid = _vehicle(db_session, status="pending").id
    driver = _driver(db_session)
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = authed.get(f"/admin/moderator/transport/vehicle/{vid}")
    assert resp.status_code == 200
    assert b"Rejection Reason" in resp.data

    resp = authed.get(f"/admin/moderator/transport/driver/{driver.driver_code}")
    assert resp.status_code == 200
    assert b"Rejection Reason" in resp.data


def test_twin_flag(app, client, db_session):
    vid = _vehicle(db_session, status="pending").id
    authed = _mod_client(client, _moderator_public_id(app, db_session))

    resp = _twin(
        authed, "vehicle", vid, "flag",
        data={"reason": "needs review", "priority": "high"},
    )
    assert resp.status_code == 302

def test_twin_vehicle_clarification_uses_nullable_fields_without_invalid_status(
    app, client, db_session
):
    """The clarification state must not exceed Vehicle.status VARCHAR(20)."""
    from app.identity.models.user import User
    from app.transport.models import Vehicle

    vid = _vehicle(db_session, status="pending").id
    moderator_public_id = _moderator_public_id(app, db_session)
    moderator = User.query.filter_by(public_id=moderator_public_id).one()
    authed = _mod_client(client, moderator_public_id)

    resp = _twin(
        authed,
        "vehicle",
        vid,
        "request_clarification",
        data={"reason": "Upload current insurance evidence"},
    )
    assert resp.status_code == 302

    db_session.expire_all()
    vehicle = db_session.get(Vehicle, vid)
    assert vehicle.status == "pending"
    assert vehicle.clarification_reason == "Upload current insurance evidence"
    assert vehicle.clarification_requested_at is not None
    assert vehicle.clarification_requested_by == moderator.id

    rejected = _twin(
        authed,
        "vehicle",
        vid,
        "reject",
        data={"reason": "Insurance evidence was not supplied"},
    )
    assert rejected.status_code == 302
    db_session.expire_all()
    vehicle = db_session.get(Vehicle, vid)
    assert vehicle.status == "rejected"
    assert vehicle.clarification_reason is None
    assert vehicle.clarification_requested_at is None
    assert vehicle.clarification_requested_by is None



def test_driver_verification_page_receives_selected_driver_context(
    app, client, db_session
):
    """The verification template must receive a live DriverProfile, not only its id."""
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole

    profile = _driver(db_session)
    admin_uid = uuid.uuid4().hex[:8]
    admin = User(
        username=f"admin_verify_{admin_uid}",
        email=f"admin_verify_{admin_uid}@example.com",
        is_verified=True,
        is_active=True,
    )
    admin.set_password("TestPass123!")
    db_session.add(admin)
    db_session.flush()

    admin_role = Role.query.filter_by(name="admin").first()
    if admin_role is None:
        admin_role = Role(name="admin", scope="global")
        db_session.add(admin_role)
        db_session.flush()
    db_session.add(UserRole(user_id=admin.id, role_id=admin_role.id))
    db_session.commit()

    authed = _mod_client(client, admin.public_id)
    response = authed.get(
        f"/transport/drivers/{profile.id}/verification",
        follow_redirects=False,
    )

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Driver Verification" in html
    assert profile.driver_code in html

