"""Behavioral tests for DRIVER-REVIEW-WORKFLOW-01."""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.extensions import db


def _create_user(db_session, tag, role_names=()):
    from app.identity.models.roles_permission import Role
    from app.identity.models.user import User, UserRole

    token = uuid.uuid4().hex[:10]
    user = User(
        public_id=str(uuid.uuid4()),
        username=f"driver_review_{tag}_{token}",
        email=f"driver_review_{tag}_{token}@example.com",
        is_verified=True,
        is_active=True,
        email_verified=True,
    )
    user.set_password("DriverReviewTest123!")
    db_session.add(user)
    db_session.flush()

    role_refs = []
    for role_name in role_names:
        role = Role.query.filter_by(name=role_name, scope="global").first()
        assert role is not None, f"seeded global role {role_name!r} is required"
        db_session.add(UserRole(user_id=user.id, role_id=role.id))
        role_refs.append(SimpleNamespace(
            role=SimpleNamespace(name=role.name, id=role.id),
            role_id=role.id,
        ))
    # Snapshot public identity and role identifiers before request teardown
    # removes the Flask-scoped session used by these test helpers.
    review_user_id = user.id
    review_public_id = user.public_id
    review_display_name = user.display_name
    db_session.commit()
    # This reference supplies exactly the identity/role surface used by the
    # review service while staying independent of SQLAlchemy session lifetime.
    return SimpleNamespace(
        id=review_user_id,
        public_id=review_public_id,
        display_name=review_display_name,
        is_authenticated=True,
        is_active=True,
        is_deleted=False,
        roles=role_refs,
        _review_user_id=review_user_id,
        _review_public_id=review_public_id,
        _review_display_name=review_display_name,
    )


def _create_driver(db_session, *, status="pending_review", online=False, available=False):
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        VerificationTier,
    )

    owner = _create_user(db_session, "driver")
    token = uuid.uuid4().hex[:8].upper()
    driver = DriverProfile(
        user_id=owner._review_user_id,
        driver_code=f"DRV-REV-{token}",
        verification_tier=(
            VerificationTier.PLATFORM_VERIFIED
            if status in {"approved", "suspended"}
            else VerificationTier.PENDING
        ),
        compliance_status=ComplianceStatus(status),
        is_online=online,
        is_available=available,
        vehicle_classes=["comfort"],
        driver_metadata={},
        max_passenger_capacity=4,
    )
    db_session.add(driver)
    db_session.flush()
    review_driver_id = driver.id
    review_driver_code = driver.driver_code
    db_session.commit()
    # Keep route URLs and assertions independent of the ORM session; the
    # wrapped record remains available only where tests mutate JSON metadata.
    driver_ref = SimpleNamespace(
        id=review_driver_id,
        driver_code=review_driver_code,
        _review_driver_id=review_driver_id,
        _review_driver_code=review_driver_code,
        _record=driver,
    )
    return driver_ref, owner


def _act(app, **kwargs):
    """Execute the service with a request/session context for role resolution."""
    from app.transport.services.driver_review_service import DriverReviewService

    with app.test_request_context():
        return DriverReviewService.act(**kwargs)


def _allow_go_live(monkeypatch):
    import app.transport.services.go_live_service as go_live

    monkeypatch.setattr(
        go_live,
        "can_go_live",
        lambda driver: SimpleNamespace(ready=True, checks=[]),
    )


def _login(client, public_id):
    with client.session_transaction() as session:
        session["_user_id"] = public_id
        session["_fresh"] = True


def test_permission_assigned_to_exact_review_roles(app):
    from app.identity.models.roles_permission import Role

    expected = {
        "owner", "super_admin", "admin", "transport_admin", "moderator",
    }
    with app.app_context():
        permission_roles = {
            role.name
            for role in Role.query.filter_by(scope="global").all()
            if "transport.driver_review" in role.permission_names
        }
        assert permission_roles == expected
        wallet_admin = Role.query.filter_by(
            name="wallet_admin", scope="global"
        ).first()
        if wallet_admin is not None:
            assert "transport.driver_review" not in wallet_admin.permission_names


def test_transport_admin_can_open_review_queue_but_wallet_admin_cannot(
    app, client, db_session
):
    transport_admin = _create_user(db_session, "transport_admin", ["transport_admin"])
    wallet_admin = _create_user(db_session, "wallet_admin", ["wallet_admin"])
    _login(client, transport_admin._review_public_id)
    allowed = client.get("/admin/moderator/transport/drivers")
    assert allowed.status_code not in (401, 403)

    _login(client, wallet_admin._review_public_id)
    denied = client.get("/admin/moderator/transport/drivers")
    assert denied.status_code == 403 or (
        denied.status_code == 302
        and denied.headers.get("Location", "").rstrip("/") in ("", "http:", "https:")
    )


def test_approve_persists_approval_audit_and_driver_notification(
    app, db_session, monkeypatch
):
    from app.notifications.models import Notification
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier
    from app.transport.services.driver_review_service import DriverReviewService
    from app.audit.comprehensive_audit import DataChangeLog

    _allow_go_live(monkeypatch)
    reviewer = _create_user(db_session, "reviewer", ["transport_admin"])
    driver, owner = _create_driver(db_session)

    result = _act(app,
        driver_code=driver._review_driver_code,
        action="approve",
        actor=reviewer,
    )

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert result["success"] is True
    assert reviewed.compliance_status == ComplianceStatus.APPROVED
    assert reviewed.verification_tier == VerificationTier.PLATFORM_VERIFIED
    assert reviewed.is_online is False
    assert reviewed.is_available is False
    assert DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(reviewed.id),
        operation="driver_review_approve",
    ).count() == 1
    notice = Notification.query.filter_by(
        user_id=owner._review_user_id, type="driver_approved", module="transport"
    ).one()
    assert notice.channel == "in_app"
    assert notice.status == "delivered"
    assert notice.context["_driver_review_delivery_channels"] == ["in_app"]
    assert notice.link == "/transport/driver-dashboard"


def test_driver_review_notification_honours_current_external_opt_ins(
    app, db_session, monkeypatch
):
    from app.notifications.delivery import deliver_driver_review_notification
    from app.notifications.models import (
        Notification,
        UserNotificationPreference,
    )
    from app.notifications.services import NotificationService
    from app.transport.services.driver_review_service import DriverReviewService

    recipient = _create_user(db_session, "notification_opt_in")
    db_session.add_all([
        UserNotificationPreference(
            user_id=recipient.id,
            notification_type="driver_approved",
            channel="in_app",
            enabled=False,
        ),
        UserNotificationPreference(
            user_id=recipient.id,
            notification_type="driver_approved",
            channel="email",
            enabled=True,
        ),
        UserNotificationPreference(
            user_id=recipient.id,
            notification_type="driver_approved",
            channel="push",
            enabled=False,
        ),
    ])
    db_session.flush()

    notice = DriverReviewService._add_in_app_notification(
        user_id=recipient.id,
        notification_type="driver_approved",
        title="Driver application approved",
        message="Your driver application was approved.",
        link="/transport/driver-dashboard",
        idempotency_key=f"driver-review-test:{recipient.id}:approved",
        data={"driver_code": "DRV-REVIEW-OPT-IN"},
    )
    db_session.commit()

    captured = {}

    def record_send(**kwargs):
        captured.update(kwargs)
        return Notification.query.filter_by(id=notice.id).one()

    monkeypatch.setattr(NotificationService, "send", record_send)
    deliver_driver_review_notification(notice.id)

    assert captured["channels"] == ["in_app", "email"]
    assert notice.context["_driver_review_delivery_channels"] == [
        "in_app", "email",
    ]


def test_in_app_driver_review_notification_survives_in_app_preference_opt_out(
    app, db_session, monkeypatch
):
    from app.notifications.delivery import deliver_driver_review_notification
    from app.notifications.models import Notification, NotificationStatus, UserNotificationPreference
    from app.notifications.services import NotificationService
    from app.transport.services.driver_review_service import DriverReviewService

    recipient = _create_user(db_session, "mandatory_in_app")
    db_session.add(UserNotificationPreference(
        user_id=recipient.id,
        notification_type="driver_rejected",
        channel="in_app",
        enabled=False,
    ))
    db_session.flush()
    notice = DriverReviewService._add_in_app_notification(
        user_id=recipient.id,
        notification_type="driver_rejected",
        title="Driver application decision",
        message="Your application requires attention.",
        link="/transport/driver-dashboard",
        idempotency_key=f"driver-review-test:{recipient.id}:rejected",
        data={"driver_code": "DRV-REVIEW-IN-APP"},
    )
    db_session.commit()

    def unexpected_send(**kwargs):
        raise AssertionError("in-app-only review notice must not use preference-gated delivery")

    monkeypatch.setattr(NotificationService, "send", unexpected_send)
    delivered = deliver_driver_review_notification(notice.id)

    db_session.refresh(notice)
    assert delivered.id == notice.id
    assert notice.status == NotificationStatus.DELIVERED
    assert notice.is_read is False


def test_reject_requires_reason_and_persists_revocation(
    app, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "reviewer", ["moderator"])
    driver, _ = _create_driver(db_session)

    from app.utils.exceptions import ValidationError
    with pytest.raises(ValidationError):
        _act(app,
            driver_code=driver._review_driver_code,
            action="reject",
            actor=reviewer,
        )

    db_session.expire_all()
    assert DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one().compliance_status == ComplianceStatus.PENDING_REVIEW

    _act(app,
        driver_code=driver._review_driver_code,
        action="reject",
        actor=reviewer,
        reason="The submitted licence evidence is invalid.",
    )
    db_session.expire_all()
    rejected = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert rejected.compliance_status == ComplianceStatus.REVOKED
    assert rejected.driver_metadata["driver_review"]["rejection"]["reason"].startswith(
        "The submitted licence"
    )


def test_clarification_keeps_application_pending_and_notifies_driver(
    app, db_session
):
    from app.notifications.models import Notification
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "reviewer", ["moderator"])
    driver, owner = _create_driver(db_session)

    _act(app,
        driver_code=driver._review_driver_code,
        action="request_clarification",
        actor=reviewer,
        reason="Upload a clearer front image of the driving permit.",
    )

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    request_data = reviewed.driver_metadata["driver_review"]["clarification"]
    assert reviewed.compliance_status == ComplianceStatus.PENDING_REVIEW
    assert request_data["open"] is True
    assert "clearer front image" in request_data["message"]
    assert Notification.query.filter_by(
        user_id=owner._review_user_id,
        type="driver_clarification_requested",
        module="transport",
    ).count() == 1


def test_rejection_closes_existing_clarification_request(app, db_session):
    from app.transport.models import ComplianceStatus, DriverProfile

    reviewer = _create_user(db_session, "reject_after_clarification", ["admin"])
    driver, _ = _create_driver(db_session)

    _act(
        app,
        driver_code=driver._review_driver_code,
        action="request_clarification",
        actor=reviewer,
        reason="Please provide a clearer licence image.",
    )
    _act(
        app,
        driver_code=driver._review_driver_code,
        action="reject",
        actor=reviewer,
        reason="The requested evidence was not supplied.",
    )

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    clarification = reviewed.driver_metadata["driver_review"]["clarification"]
    assert reviewed.compliance_status == ComplianceStatus.REVOKED
    assert clarification["open"] is False
    assert clarification["close_reason"] == "application_rejected"
    assert clarification["closed_by"] == reviewer._review_user_id


def test_suspend_takes_driver_offline_and_reinstate_keeps_driver_offline(
    app, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "reviewer", ["admin"])
    driver, _ = _create_driver(
        db_session, status="approved", online=True, available=True
    )

    _act(app,
        driver_code=driver._review_driver_code,
        action="suspend",
        actor=reviewer,
        reason="A safety incident requires temporary suspension.",
    )
    db_session.expire_all()
    suspended = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert suspended.compliance_status == ComplianceStatus.SUSPENDED
    assert suspended.is_online is False
    assert suspended.is_available is False

    _allow_go_live(monkeypatch)
    _act(app,
        driver_code=driver._review_driver_code,
        action="reinstate",
        actor=reviewer,
        reason="The investigation is complete and the account is cleared.",
    )
    db_session.expire_all()
    reinstated = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert reinstated.compliance_status == ComplianceStatus.APPROVED
    assert reinstated.is_online is False
    assert reinstated.is_available is False


def test_reinstatement_fails_closed_when_go_live_checks_fail(
    app, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService
    from app.utils.exceptions import ValidationError

    reviewer = _create_user(db_session, "reviewer", ["admin"])
    driver, _ = _create_driver(db_session, status="suspended")

    import app.transport.services.go_live_service as go_live
    monkeypatch.setattr(
        go_live,
        "can_go_live",
        lambda profile: SimpleNamespace(
            ready=False,
            checks=[SimpleNamespace(
                key="licence", required=True, ok=False,
                hint="Licence verification is incomplete.",
            )],
        ),
    )

    with pytest.raises(ValidationError):
        _act(app,
            driver_code=driver._review_driver_code,
            action="reinstate",
            actor=reviewer,
            reason="Investigation completed.",
        )

    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert unchanged.compliance_status == ComplianceStatus.SUSPENDED
    assert unchanged.is_online is False


def test_flag_creates_content_flag_without_changing_driver_status(
    app, db_session
):
    from app.admin.models.moderation import ContentFlag
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "reviewer", ["moderator"])
    driver, _ = _create_driver(db_session)

    result = _act(app,
        driver_code=driver._review_driver_code,
        action="flag",
        actor=reviewer,
        reason="Possible duplicate identity evidence.",
        priority="high",
    )

    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    flag = ContentFlag.query.filter_by(
        entity_type="transport_driver", entity_id=driver._review_driver_id
    ).one()
    assert result["flag_id"] == flag.id
    assert flag.reason == "Possible duplicate identity evidence."
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW

    from app.audit.comprehensive_audit import DataChangeLog
    flag_audit = DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(driver._review_driver_id),
        operation="driver_review_flag",
    ).one()
    assert flag_audit.new_value["priority"] == "high"


def test_repeated_open_driver_flag_is_rejected_without_duplicate_audit(
    app, db_session
):
    from app.admin.models.moderation import ContentFlag
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.services.driver_review_service import DriverReviewService
    from app.utils.exceptions import ValidationError

    reviewer = _create_user(db_session, "duplicate_flag_reviewer", ["moderator"])
    driver, _ = _create_driver(db_session)
    reason = "The submitted identity evidence may be duplicated."

    _act(
        app,
        driver_code=driver._review_driver_code,
        action="flag",
        actor=reviewer,
        reason=reason,
        priority="high",
    )
    with pytest.raises(ValidationError, match="open follow-up flag"):
        _act(
            app,
            driver_code=driver._review_driver_code,
            action="flag",
            actor=reviewer,
            reason=reason,
            priority="high",
        )

    assert ContentFlag.query.filter_by(
        entity_type="transport_driver",
        entity_id=driver._review_driver_id,
        category="driver_review",
        reason=reason,
        status="open",
    ).count() == 1
    assert DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(driver._review_driver_id),
        operation="driver_review_flag",
    ).count() == 1


def test_decision_rolls_back_when_required_notification_persistence_fails(
    app, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    _allow_go_live(monkeypatch)
    reviewer = _create_user(db_session, "reviewer", ["transport_admin"])
    driver, _ = _create_driver(db_session)

    def fail_notification(cls, **kwargs):
        raise RuntimeError("in-app inbox unavailable")

    monkeypatch.setattr(
        DriverReviewService, "_add_in_app_notification", classmethod(fail_notification)
    )
    with pytest.raises(RuntimeError, match="in-app inbox unavailable"):
        _act(app,
            driver_code=driver._review_driver_code,
            action="approve",
            actor=reviewer,
        )

    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW


def test_registration_reviewer_alerts_target_permission_holders_only(
    app, db_session
):
    from app.notifications.models import Notification
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer_a = _create_user(db_session, "reviewer_a", ["transport_admin"])
    reviewer_b = _create_user(db_session, "reviewer_b", ["moderator"])
    wallet_user = _create_user(db_session, "wallet_reviewer", ["wallet_admin"])
    driver, _ = _create_driver(db_session)

    pending = DriverReviewService.add_submission_reviewer_notifications(driver._record)
    db_session.flush()
    # The logical submission key is recipient-scoped and makes repeated
    # registration signals safe before the caller commits.
    repeated = DriverReviewService.add_submission_reviewer_notifications(driver._record)
    db_session.flush()

    rows = [
        row for row in Notification.query.filter(
            Notification.type == "admin_notification",
            Notification.module == "transport",
        ).all()
        if (row.context or {}).get("event") == "driver_review_submitted"
    ]
    notified_ids = {row.user_id for row in rows}
    assert len(pending) >= 2
    assert repeated == []
    assert reviewer_a._review_user_id in notified_ids
    assert reviewer_b._review_user_id in notified_ids
    assert wallet_user._review_user_id not in notified_ids
    assert all(row.link.endswith(driver._review_driver_code) for row in rows)


@pytest.mark.parametrize(
    "role_name",
    ["owner", "super_admin", "admin", "transport_admin", "moderator"],
)
@pytest.mark.parametrize(
    "action",
    ["approve", "reject", "request_clarification", "suspend", "reinstate", "flag"],
)
def test_every_review_role_can_execute_every_review_action(
    app, db_session, monkeypatch, role_name, action
):
    from app.transport.services.driver_review_service import DriverReviewService

    if action in {"approve", "reinstate"}:
        _allow_go_live(monkeypatch)

    reviewer = _create_user(db_session, f"{role_name}_{action}", [role_name])
    initial_status = "suspended" if action == "reinstate" else (
        "approved" if action == "suspend" else "pending_review"
    )
    driver, _ = _create_driver(
        db_session,
        status=initial_status,
        online=action == "suspend",
        available=action == "suspend",
    )
    reason = None if action == "approve" else f"Role matrix proof for {action}."

    result = _act(
        app,
        driver_code=driver._review_driver_code,
        action=action,
        actor=reviewer,
        reason=reason,
    )
    assert result["success"] is True
    assert result["action"] == action


@pytest.mark.parametrize(
    "role_name",
    ["wallet_admin", "user"],
)
@pytest.mark.parametrize(
    "action",
    ["approve", "reject", "request_clarification", "suspend", "reinstate", "flag"],
)
def test_roles_without_driver_review_permission_are_denied(
    app, db_session, role_name, action
):
    from app.transport.services.driver_review_service import (
        DriverReviewAuthorizationError,
    )

    reviewer_roles = [] if role_name == "user" else [role_name]
    reviewer = _create_user(db_session, f"denied_{role_name}_{action}", reviewer_roles)
    driver, _ = _create_driver(
        db_session,
        status="suspended" if action == "reinstate" else (
            "approved" if action == "suspend" else "pending_review"
        ),
    )
    reason = None if action == "approve" else "Not authorized."
    with pytest.raises(DriverReviewAuthorizationError):
        _act(
            app,
            driver_code=driver._review_driver_code,
            action=action,
            actor=reviewer,
            reason=reason,
        )


@pytest.mark.parametrize(
    ("action", "initial_status"),
    [
        ("approve", "pending_review"),
        ("reject", "pending_review"),
        ("request_clarification", "pending_review"),
        ("suspend", "approved"),
        ("reinstate", "suspended"),
    ],
)
def test_lifecycle_review_preserves_separate_operational_online_override(
    app, db_session, monkeypatch, action, initial_status
):
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    if action in {"approve", "reinstate"}:
        _allow_go_live(monkeypatch)

    reviewer = _create_user(db_session, f"preserve_override_{action}", ["moderator"])
    driver, owner = _create_driver(
        db_session,
        status=initial_status,
        online=action == "suspend",
        available=action == "suspend",
    )
    profile = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    metadata = dict(profile.driver_metadata or {})
    metadata["admin_online_override"] = {
        "enabled": True,
        "by": owner.id,
        "at": "2026-12-31T00:00:00+00:00",
        "reason": "Legacy operational exception",
    }
    profile.driver_metadata = metadata
    db_session.commit()

    _act(
        app,
        driver_code=driver._review_driver_code,
        action=action,
        actor=reviewer,
        reason=None if action == "approve" else f"Review reason for {action}.",
    )

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert reviewed.driver_metadata["admin_online_override"] == {
        "enabled": True,
        "by": owner.id,
        "at": "2026-12-31T00:00:00+00:00",
        "reason": "Legacy operational exception",
    }
    # Review decisions must leave supply offline without mutating the
    # independently controlled operational override.
    assert reviewed.is_online is False
    assert reviewed.is_available is False


@pytest.mark.parametrize(
    ("use_override", "initial_tier_value", "expected_tier_value"),
    [
        pytest.param(False, "pending", "platform_verified", id="original-normal-approval-flow"),
        pytest.param(True, "platform_verified", "platform_verified", id="override-driver-already-platform-verified"),
        pytest.param(True, "pending", "pending", id="override-only-waives-platform-tier"),
    ],
)
def test_review_approval_uses_original_flow_with_or_without_scoped_override(
    app, client, db_session, monkeypatch,
    use_override, initial_tier_value, expected_tier_value,
):
    from datetime import datetime, timedelta, timezone
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        VerificationTier,
    )
    import app.auth.kyc_compliance as kyc_compliance
    from app.transport.services.go_live_service import can_go_live
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )

    # Run the real checklist in both branches. The only simulated dependency is
    # the canonical KYC authority, so these tests exercise the real override,
    # licence, compliance and platform-tier decisions.
    monkeypatch.setitem(app.config, "TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED", True)
    monkeypatch.setattr(
        kyc_compliance, "driver_go_live_kyc_qualified", lambda user_id: True
    )
    reviewer = _create_user(db_session, "override_review_matrix", ["admin"])
    driver, _owner = _create_driver(db_session)
    with app.app_context():
        profile = db_session.get(DriverProfile, driver._review_driver_id)
        profile.verification_tier = VerificationTier(initial_tier_value)
        profile.service_types = ["stadium_shuttle"]  # This review test is not a vehicle-onboarding test.
        profile.license_number = "TEST-REVIEW-LICENCE"
        profile.license_expiry = datetime.now(timezone.utc) + timedelta(days=365)
        profile.license_verified = True
        db_session.commit()
    _login(client, reviewer._review_public_id)

    grant_id = None
    if use_override:
        override_response = client.post(
            f"/api/transport/drivers/{driver._review_driver_code}/admin-online-override",
            json={
                "action": "grant",
                "duration_hours": 24,
                "purpose": "system_verification_failure",
                "reason": "Temporary platform verification system failure during review",
            },
        )
        assert override_response.status_code == 200, override_response.get_data(as_text=True)
        grant_data = override_response.get_json()["data"]
        assert grant_data["status"] == "active"
        assert grant_data["purpose"] == "system_verification_failure"
        grant_id = grant_data["grant_id"]

    # Preflight exactly the projected state the approval service evaluates.
    # Without an override, the original flow promotes the tier before checking;
    # with an override, the persisted tier must remain whatever it actually was.
    with app.app_context():
        db_session.expire_all()
        profile = db_session.get(DriverProfile, driver._review_driver_id)
        profile.compliance_status = ComplianceStatus.APPROVED
        if not use_override:
            profile.verification_tier = VerificationTier.PLATFORM_VERIFIED
        checklist = can_go_live(profile)
        required_failures = [
            {"key": item.key, "hint": item.hint}
            for item in checklist.checks
            if item.required and not item.ok
        ]
        assert not required_failures, {
            "required_failures": required_failures,
            "override_active": AdminOnlineOverrideService.is_active(profile),
            "tier": str(profile.verification_tier),
            "service_types": profile.service_types,
        }
        if use_override:
            assert AdminOnlineOverrideService.is_active(profile) is True
        else:
            assert AdminOnlineOverrideService.is_active(profile) is False
        db_session.rollback()

    _act(
        app,
        driver_code=driver._review_driver_code,
        action="approve",
        actor=reviewer,
    )

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert reviewed.compliance_status == ComplianceStatus.APPROVED
    assert reviewed.verification_tier == VerificationTier(expected_tier_value)
    assert reviewed.is_online is False
    assert reviewed.is_available is False
    stored_override = (reviewed.driver_metadata or {}).get("admin_online_override", {})
    if use_override:
        assert stored_override["enabled"] is True
        assert stored_override["grant_id"] == grant_id
        assert stored_override["purpose"] == "system_verification_failure"
    else:
        assert not stored_override.get("enabled", False)


@pytest.mark.parametrize(
    "role_name",
    ["owner", "super_admin", "admin", "transport_admin", "moderator"],
)
def test_each_review_role_can_load_queue_and_driver_detail(
    app, client, db_session, role_name
):
    reviewer = _create_user(db_session, f"route_read_{role_name}", [role_name])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    queue_response = client.get("/admin/moderator/transport/drivers")
    detail_response = client.get(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}"
    )

    assert queue_response.status_code == 200
    assert detail_response.status_code == 200
    if role_name == "transport_admin":
        assert b"Transport Reviewer" in queue_response.data
        assert b"Driver Reviews" in queue_response.data
        assert b"Events" not in queue_response.data
        assert b"Operational Details" in detail_response.data
    elif role_name == "moderator":
        assert b"Operational Details" not in detail_response.data


@pytest.mark.parametrize(
    "role_name",
    ["owner", "super_admin", "admin", "transport_admin", "moderator"],
)
@pytest.mark.parametrize(
    "action",
    ["approve", "reject", "request_clarification", "suspend", "reinstate", "flag"],
)
def test_each_review_role_can_execute_every_review_action_route(
    app, client, db_session, monkeypatch, role_name, action
):
    from app.admin.models.moderation import ContentFlag
    from app.transport.models import ComplianceStatus, DriverProfile

    if action in {"approve", "reinstate"}:
        _allow_go_live(monkeypatch)

    reviewer = _create_user(
        db_session, f"route_action_{role_name}_{action}", [role_name]
    )
    initial_status = (
        "suspended" if action == "reinstate"
        else "approved" if action == "suspend"
        else "pending_review"
    )
    driver, _ = _create_driver(
        db_session,
        status=initial_status,
        online=action == "suspend",
        available=action == "suspend",
    )
    _login(client, reviewer._review_public_id)

    response = client.post(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}/review/{action}",
        data={
            "reason": "" if action == "approve" else f"Route proof: {action}.",
            "priority": "high",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    expected_status = {
        "approve": ComplianceStatus.APPROVED,
        "reject": ComplianceStatus.REVOKED,
        "request_clarification": ComplianceStatus.PENDING_REVIEW,
        "suspend": ComplianceStatus.SUSPENDED,
        "reinstate": ComplianceStatus.APPROVED,
        "flag": ComplianceStatus.PENDING_REVIEW,
    }[action]
    assert reviewed.compliance_status == expected_status
    if action == "flag":
        assert ContentFlag.query.filter_by(
            entity_type="transport_driver",
            entity_id=driver._review_driver_id,
            reason="Route proof: flag.",
        ).count() == 1


@pytest.mark.parametrize("role_name", ["wallet_admin", "user", "independent_driver"])
def test_non_review_roles_cannot_read_driver_queue_or_detail(
    app, client, db_session, role_name
):
    reviewer = _create_user(db_session, f"route_denied_{role_name}", [role_name])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    queue_response = client.get("/admin/moderator/transport/drivers")
    detail_response = client.get(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}"
    )
    action_response = client.post(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}/review/flag",
        data={"reason": "This user must not flag drivers."},
    )

    # The nested admin blueprint deliberately turns authorization
    # aborts into a redirect to the public landing page for non-admin roles.
    # Never treat a redirect to login or another protected admin page as denial.
    for response in (queue_response, detail_response, action_response):
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/")


def test_unauthenticated_user_cannot_read_or_mutate_driver_review(
    client, db_session
):
    driver, _ = _create_driver(db_session)

    responses = [
        client.get("/admin/moderator/transport/drivers"),
        client.get(
            f"/admin/moderator/transport/driver/{driver._review_driver_code}"
        ),
        client.post(
            f"/admin/moderator/transport/driver/{driver._review_driver_code}/review/flag",
            data={"reason": "Unauthenticated flag attempt."},
        ),
    ]
    assert all(response.status_code == 302 for response in responses)


def test_active_organisation_scope_blocks_cross_organisation_detail_and_action(
    app, client, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "route_cross_tenant", ["transport_admin"])
    driver, _ = _create_driver(db_session)
    monkeypatch.setattr(
        DriverReviewService,
        "_active_organisation_id",
        staticmethod(lambda actor: 9001),
    )
    _login(client, reviewer._review_public_id)

    detail_response = client.get(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}"
    )
    action_response = client.post(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}/review/flag",
        data={"reason": "Cross-organisation flag attempt."},
    )
    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()

    # Scoped detail is concealed as not-found; admin blueprint normalizes
    # both 403 and 404 responses to the public landing page.
    assert detail_response.status_code == 302
    assert detail_response.headers["Location"].endswith("/")
    assert action_response.status_code == 302
    assert action_response.headers["Location"].endswith("/")
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW


def test_driver_review_routes_are_unavailable_when_transport_module_disabled(
    app, client, db_session
):
    reviewer = _create_user(db_session, "module_disabled", ["transport_admin"])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)
    app.config.setdefault("MODULE_FLAGS", {})["transport"] = False

    responses = [
        client.get("/admin/moderator/transport/drivers"),
        client.get(
            f"/admin/moderator/transport/driver/{driver._review_driver_code}"
        ),
        client.post(
            f"/admin/moderator/transport/driver/{driver._review_driver_code}/review/flag",
            data={"reason": "Transport module is disabled."},
        ),
    ]
    assert all(response.status_code in (302, 404) for response in responses)


def test_transport_admin_can_use_legacy_driver_actions_without_vehicle_moderation(
    app, client, db_session
):
    from app.admin.models.moderation import ContentFlag

    reviewer = _create_user(db_session, "legacy_transport_admin", ["transport_admin"])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    paths = [
        f"/admin/moderator/transport/action/driver/{driver._review_driver_id}/flag",
        f"/transport/moderate/driver/{driver._review_driver_id}/flag",
    ]
    for index, path in enumerate(paths, start=1):
        response = client.post(
            path,
            data={
                "reason": f"Legacy driver action regression {index}.",
                "priority": "medium",
            },
            follow_redirects=False,
        )
        assert response.status_code == 302

    assert ContentFlag.query.filter_by(
        entity_type="transport_driver",
        entity_id=driver._review_driver_id,
        category="driver_review",
    ).count() == 2

    # The capability is driver-review-specific; it must not grant the old
    # moderator-only vehicle/booking actions.
    denied_vehicle_action = client.post(
        "/admin/moderator/transport/action/vehicle/1/approve",
        follow_redirects=False,
    )
    assert denied_vehicle_action.status_code == 302
    assert denied_vehicle_action.headers["Location"].endswith("/")


def test_driver_review_history_shows_actor_name_not_internal_ids(
    app, client, db_session
):
    reviewer = _create_user(db_session, "audit_actor_display", ["moderator"])
    driver, _ = _create_driver(db_session)
    _act(
        app,
        driver_code=driver._review_driver_code,
        action="request_clarification",
        actor=reviewer,
        reason="Please provide a clearer copy of the driving licence.",
    )
    _login(client, reviewer._review_public_id)

    response = client.get(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}"
    )
    assert response.status_code == 200
    assert reviewer._review_display_name.encode() in response.data
    assert b"actor_user_id" not in response.data
    assert b"requested_by" not in response.data
    assert f"by {reviewer._review_user_id}".encode() not in response.data
    assert b"Please provide a clearer copy of the driving licence." in response.data


def test_transport_driver_flag_registry_uses_public_review_url(
    app, db_session
):
    from app.admin.moderator.registry import get_review_url

    driver, _ = _create_driver(db_session)
    expected = (
        "/admin/moderator/transport/driver/"
        f"{driver._review_driver_code}"
    )
    with app.test_request_context():
        assert get_review_url(
            "transport_driver", driver._review_driver_id
        ) == expected
        assert get_review_url(
            "driver", driver._review_driver_id
        ) == expected


def test_driver_review_detail_exposes_flag_priority_options(
    app, client, db_session
):
    reviewer = _create_user(db_session, "flag_priority_reviewer", ["moderator"])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    response = client.get(
        f"/admin/moderator/transport/driver/{driver._review_driver_code}"
    )
    assert response.status_code == 200
    for value in ("low", "normal", "medium", "high", "critical"):
        assert f'value="{value}"'.encode() in response.data


def test_review_audit_failure_rolls_back_driver_decision(app, db_session, monkeypatch):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    _allow_go_live(monkeypatch)
    reviewer = _create_user(db_session, "audit_failure", ["transport_admin"])
    driver, _ = _create_driver(db_session)

    def fail_audit(cls, **kwargs):
        raise RuntimeError("audit store unavailable")

    monkeypatch.setattr(
        DriverReviewService, "_add_review_audit", classmethod(fail_audit)
    )
    with pytest.raises(RuntimeError, match="audit store unavailable"):
        _act(
            app,
            driver_code=driver._review_driver_code,
            action="approve",
            actor=reviewer,
        )

    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(driver_code=driver._review_driver_code).one()
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW


def test_active_organisation_scope_hides_other_fleet_drivers(
    app, db_session, monkeypatch
):
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "org_scoped_reader", ["transport_admin"])
    driver, _ = _create_driver(db_session)

    # The test driver has no association with this selected organisation.
    monkeypatch.setattr(
        DriverReviewService, "_active_organisation_id", staticmethod(lambda actor: 9001)
    )
    visible = DriverReviewService.scope_driver_query(
        DriverProfile.query, reviewer
    ).filter_by(id=driver._review_driver_id).first()
    assert visible is None


def test_active_organisation_scope_allows_matching_driver_action(
    app, db_session, monkeypatch
):
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "org_scoped_actor", ["transport_admin"])
    driver, _ = _create_driver(db_session)

    monkeypatch.setattr(
        DriverReviewService, "_active_organisation_id", staticmethod(lambda actor: 9001)
    )
    monkeypatch.setattr(
        DriverReviewService, "_driver_organisation_ids", staticmethod(lambda profile: {9001})
    )
    result = _act(
        app,
        driver_code=driver._review_driver_code,
        action="request_clarification",
        actor=reviewer,
        reason="Please provide the missing permit expiry date.",
    )
    assert result["success"] is True


def test_pending_status_alias_includes_pending_and_under_review(
    app, client, db_session
):
    from app.transport.models import ComplianceStatus, DriverProfile
    from app.transport.services.provider_service import ProviderService

    reviewer = _create_user(db_session, "pending_queue_reviewer", ["transport_admin"])
    pending, _ = _create_driver(db_session, status="pending_review")
    under_review, _ = _create_driver(db_session, status="under_review")
    clarification, _ = _create_driver(db_session, status="pending_review")
    clarification._record.driver_metadata = {
        "driver_review": {
            "clarification": {
                "open": True,
                "message": "Please upload a clearer licence image.",
            }
        }
    }
    approved, _ = _create_driver(db_session, status="approved")
    db_session.flush()

    page = ProviderService().list_drivers(
        page=1, per_page=100, status="pending_review"
    )
    ids = {item.id for item in page.items}
    assert pending._review_driver_id in ids
    assert under_review._review_driver_id in ids
    assert approved._review_driver_id not in ids

    _login(client, reviewer._review_public_id)
    # The Transport admin dashboard's existing Pending Approval menu still
    # enters through its compatibility route, which must land on the same
    # canonical queue with the normalized pending-review filter.
    dashboard_pending = client.get(
        "/transport/admin/drivers?status=pending",
        follow_redirects=False,
    )
    assert dashboard_pending.status_code == 302
    assert dashboard_pending.headers["Location"].endswith(
        "/admin/moderator/transport/drivers?status=pending_review"
    )

    legacy_pending = client.get(
        "/admin/moderator/transport/drivers?status=pending"
    )
    canonical_pending = client.get(
        "/admin/moderator/transport/drivers?status=pending_review"
    )
    clarification_only = client.get(
        "/admin/moderator/transport/drivers?status=clarification_requested"
    )
    under_review_only = client.get(
        "/admin/moderator/transport/drivers?status=under_review"
    )

    for response in (legacy_pending, canonical_pending):
        assert response.status_code == 200
        for driver in (pending, under_review, clarification):
            assert driver._review_driver_code.encode() in response.data
        assert approved._review_driver_code.encode() not in response.data

    assert clarification_only.status_code == 200
    assert clarification._review_driver_code.encode() in clarification_only.data
    assert b"Awaiting clarification" in clarification_only.data
    assert pending._review_driver_code.encode() not in clarification_only.data
    assert under_review._review_driver_code.encode() not in clarification_only.data
    assert approved._review_driver_code.encode() not in clarification_only.data

    assert under_review_only.status_code == 200
    assert under_review._review_driver_code.encode() in under_review_only.data
    assert pending._review_driver_code.encode() not in under_review_only.data
    assert clarification._review_driver_code.encode() not in under_review_only.data
    assert approved._review_driver_code.encode() not in under_review_only.data


def test_legacy_driver_verification_api_delegates_compliance_to_review_service(
    app, client, db_session, monkeypatch
):
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier

    reviewer = _create_user(db_session, "legacy_api_reviewer", ["transport_admin"])
    driver, _ = _create_driver(db_session)
    _allow_go_live(monkeypatch)
    _login(client, reviewer._review_public_id)

    url = f"/api/transport/drivers/{driver._review_driver_id}/verification"

    # Legacy direct-state requests are no longer allowed to manufacture a
    # pending lifecycle state. The authoritative state remains unchanged.
    unsupported = client.post(
        url,
        json={"action": "update_compliance", "status": "pending_review"},
    )
    assert unsupported.status_code == 400
    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW

    # The supported legacy approval alias now delegates to the canonical
    # review service, including eligibility and the offline invariant.
    approved = client.post(
        url,
        json={"action": "update_compliance", "status": "approved"},
    )
    assert approved.status_code == 200, approved.get_data(as_text=True)
    payload = approved.get_json()
    assert payload["success"] is True
    assert payload["review"]["action"] == "approve"

    db_session.expire_all()
    reviewed = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert reviewed.compliance_status == ComplianceStatus.APPROVED
    assert reviewed.verification_tier == VerificationTier.PLATFORM_VERIFIED
    assert reviewed.is_online is False
    assert reviewed.is_available is False


def test_legacy_driver_verification_api_requires_rejection_reason(
    app, client, db_session
):
    from app.transport.models import ComplianceStatus, DriverProfile

    reviewer = _create_user(db_session, "legacy_api_reject", ["moderator"])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    response = client.post(
        f"/api/transport/drivers/{driver._review_driver_id}/verification",
        json={"action": "update_compliance", "status": "rejected"},
    )
    assert response.status_code == 400
    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW


def test_transport_moderation_dashboard_uses_scoped_driver_review_query(
    app, client, db_session, monkeypatch
):
    from app.identity.models.user import User
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import DriverReviewService

    reviewer = _create_user(db_session, "dashboard_scope_reviewer", ["moderator"])
    allowed, _ = _create_driver(db_session)
    outside, _ = _create_driver(db_session)

    allowed_user = db_session.get(User, allowed._record.user_id)
    outside_user = db_session.get(User, outside._record.user_id)
    assert allowed_user is not None and outside_user is not None
    allowed_email = allowed_user.email
    outside_email = outside_user.email

    monkeypatch.setattr(
        DriverReviewService,
        "scope_driver_query",
        classmethod(
            lambda cls, query, actor: query.filter(
                DriverProfile.id == allowed._review_driver_id
            )
        ),
    )
    _login(client, reviewer._review_public_id)

    response = client.get("/admin/moderator/transport")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert allowed_email in body
    assert outside_email not in body


def test_transport_moderation_dashboard_hides_driver_data_without_review_permission(
    app, client, db_session, monkeypatch
):
    from app.auth import policy
    from app.identity.models.user import User

    reviewer = _create_user(db_session, "dashboard_no_permission", ["moderator"])
    driver, _ = _create_driver(db_session)
    driver_user = db_session.get(User, driver._record.user_id)
    assert driver_user is not None
    driver_email = driver_user.email

    original_can = policy.can

    def deny_driver_review(user, permission, *args, **kwargs):
        if permission == "transport.driver_review":
            return False
        return original_can(user, permission, *args, **kwargs)

    monkeypatch.setattr(policy, "can", deny_driver_review)
    _login(client, reviewer._review_public_id)

    response = client.get("/admin/moderator/transport")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert driver_email not in body
    assert "Review Drivers" not in body


def test_legacy_driver_verification_api_keeps_credential_checks_admin_only(
    app, client, db_session
):
    reviewer = _create_user(db_session, "legacy_api_credential_reviewer", ["transport_admin"])
    driver, _ = _create_driver(db_session)
    _login(client, reviewer._review_public_id)

    response = client.post(
        f"/api/transport/drivers/{driver._review_driver_id}/verification",
        json={"action": "verify_license"},
    )
    assert response.status_code == 403


def test_override_assisted_reinstatement_uses_current_active_grant_and_stays_offline(
    app, client, db_session, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from app.transport.models import (
        ComplianceStatus, DriverProfile, VerificationTier,
    )
    import app.auth.kyc_compliance as kyc_compliance

    monkeypatch.setattr(
        kyc_compliance, "driver_go_live_kyc_qualified", lambda user_id: True
    )

    reviewer = _create_user(
        db_session, "override_reinstate_moderator", ["moderator"]
    )
    driver, _owner = _create_driver(
        db_session, status="approved", online=False, available=False
    )
    with app.app_context():
        app.config["TRANSPORT_ADMIN_OVERRIDE_TTL_ENABLED"] = True
        profile = db_session.get(DriverProfile, driver._review_driver_id)
        # Exercise the alternate branch: an active override permits this
        # pending platform tier only; all other approval gates are satisfied.
        profile.verification_tier = VerificationTier.PENDING
        profile.service_types = ["stadium_shuttle"]
        profile.license_number = "TEST-REINSTATE-LICENCE"
        profile.license_expiry = datetime.now(timezone.utc) + timedelta(days=365)
        profile.license_verified = True
        db_session.commit()

    _login(client, reviewer._review_public_id)
    grant = client.post(
        f"/api/transport/drivers/{driver._review_driver_code}/admin-online-override",
        json={
            "action": "grant",
            "duration_hours": 72,
            "purpose": "system_verification_failure",
            "reason": "Temporary system verification failure approved for reinstatement test.",
        },
    )
    assert grant.status_code == 200, grant.get_data(as_text=True)
    grant_data = grant.get_json()["data"]
    assert grant_data["status"] == "active"

    # The grant exists before the separate review suspension. Suspension
    # makes the active predicate false while the driver is blocked; it does
    # not manufacture or erase the independently authorized grant.
    _act(
        app,
        driver_code=driver._review_driver_code,
        action="suspend",
        actor=reviewer,
        reason="Safety review temporarily suspended this driver.",
    )
    db_session.expire_all()
    suspended = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert suspended.compliance_status == ComplianceStatus.SUSPENDED
    assert suspended.is_online is False
    assert suspended.is_available is False
    assert suspended.driver_metadata["admin_online_override"]["grant_id"] == grant_data["grant_id"]

    # DriverReviewService's real go-live authority now sees the same grant
    # as active after the explicit SUSPENDED -> APPROVED transition.
    _act(
        app,
        driver_code=driver._review_driver_code,
        action="reinstate",
        actor=reviewer,
        reason="Investigation completed; reinstatement approved.",
    )
    db_session.expire_all()
    reinstated = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert reinstated.compliance_status == ComplianceStatus.APPROVED
    assert reinstated.verification_tier == VerificationTier.PENDING
    assert reinstated.is_online is False
    assert reinstated.is_available is False
    assert reinstated.driver_metadata["admin_online_override"]["grant_id"] == grant_data["grant_id"]


def test_legacy_event_tier_is_not_platform_verification():
    from app.transport.services.go_live_service import _check_driver_certification

    assert _check_driver_certification(
        SimpleNamespace(verification_tier="platform_verified")
    ) is True
    assert _check_driver_certification(
        SimpleNamespace(verification_tier="event_certified")
    ) is False


def test_driver_review_approval_without_valid_override_rejects_incomplete_eligibility(
    app, db_session, monkeypatch
):
    from app.audit.comprehensive_audit import DataChangeLog
    from app.transport.models import ComplianceStatus, DriverProfile, VerificationTier
    from app.transport.services.driver_review_service import DriverReviewService
    from app.utils.exceptions import ValidationError

    reviewer = _create_user(db_session, "no_override_approval", ["admin"])
    driver, _owner = _create_driver(db_session, status="pending_review")

    import app.transport.services.go_live_service as go_live
    monkeypatch.setattr(
        go_live,
        "can_go_live",
        lambda _profile: SimpleNamespace(
            ready=False,
            checks=[
                SimpleNamespace(
                    key="kyc",
                    label="Identity verification",
                    ok=False,
                    required=True,
                    hint="Identity verification is incomplete.",
                )
            ],
        ),
    )

    with pytest.raises(ValidationError, match="scoped admin override may waive only platform verification"):
        _act(
            app,
            driver_code=driver._review_driver_code,
            action="approve",
            actor=reviewer,
        )

    db_session.expire_all()
    unchanged = DriverProfile.query.filter_by(
        driver_code=driver._review_driver_code
    ).one()
    assert unchanged.compliance_status == ComplianceStatus.PENDING_REVIEW
    assert unchanged.verification_tier == VerificationTier.PENDING
    assert unchanged.is_online is False
    assert unchanged.is_available is False
    assert DataChangeLog.query.filter_by(
        entity_type="transport_driver",
        entity_id=str(driver._review_driver_id),
        operation="driver_review_approve",
    ).count() == 0


def test_driver_review_notification_retries_failed_channel_without_resending_successful_ones(
    app, db_session, monkeypatch
):
    from app.notifications.delivery import deliver_driver_review_notification
    from app.notifications.models import (
        Notification,
        NotificationChannel,
        NotificationStatus,
    )
    from app.notifications.preferences import PreferenceService
    from app.notifications.services import NotificationService
    from app.transport.services.driver_review_service import DriverReviewService

    recipient = _create_user(db_session, "notification_partial_retry", ["independent_driver"])
    with app.app_context():
        notification = DriverReviewService._add_in_app_notification(
            user_id=recipient.id,
            notification_type="system_alert",
            title="Temporary override notice",
            message="A temporary override notice for retry verification.",
            link="/transport/driver-dashboard",
            idempotency_key="override-retry-test:grant-01:user:" + str(recipient.id),
            data={"event": "transport_admin_override_grant"},
        )
        db_session.commit()
        notification_id = notification.id

    class _FakeChannel:
        def __init__(self, failures=0):
            self.failures = failures
            self.calls = 0

        def validate_recipient(self, _recipient):
            return True

        def deliver(self, _notification, _recipient):
            self.calls += 1
            if self.failures:
                self.failures -= 1
                return {"success": False, "error_code": "temporary_provider_error"}
            return {"success": True, "external_id": "test-delivery-" + str(self.calls)}

    email_handler = _FakeChannel()
    push_handler = _FakeChannel(failures=1)
    handlers = dict(NotificationService.HANDLERS)
    handlers["email"] = email_handler
    handlers["push"] = push_handler
    monkeypatch.setattr(NotificationService, "HANDLERS", handlers)
    monkeypatch.setattr(
        PreferenceService,
        "get_enabled_channels",
        lambda *_args, **_kwargs: ["email", "push"],
    )
    monkeypatch.setattr(
        PreferenceService,
        "is_allowed",
        lambda *_args, **_kwargs: True,
    )

    with app.app_context():
        with pytest.raises(RuntimeError, match="channels still failing"):
            deliver_driver_review_notification(notification_id)

        from app.notifications.models import NotificationLog
        first_logs = NotificationLog.query.filter_by(
            notification_id=notification_id
        ).all()
        assert any(row.channel == "email" and row.status == "success" for row in first_logs)
        assert any(row.channel == "push" and row.status == "failure" for row in first_logs)

        delivered = deliver_driver_review_notification(notification_id)
        assert delivered.status == NotificationStatus.DELIVERED
        assert email_handler.calls == 1
        assert push_handler.calls == 2

        latest_logs = (
            NotificationLog.query.filter_by(notification_id=notification_id)
            .order_by(NotificationLog.id.desc())
            .all()
        )
        latest_by_channel = {}
        for row in latest_logs:
            latest_by_channel.setdefault(row.channel, row.status)
        assert latest_by_channel["email"] == "success"
        assert latest_by_channel["push"] == "success"


