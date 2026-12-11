#!/usr/bin/env python3
"""
verify_transport_notifications.py

DEVELOPMENT-ONLY — DO NOT SHIP IN PRODUCTION

One-shot verification probe for the transport driver notification system.
Covers plan section G items 1-9 against the real request stack and the real
database. Snapshot/restore with an atexit net leaves the probe rows and the
notifications it created exactly as it found them.

Usage:
    .venv\\Scripts\\python.exe verify_transport_notifications.py
"""
from __future__ import annotations

import atexit
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

# Ensure the app package is importable when running from the repo root.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FLASK_ENV", "testing")
os.environ.setdefault("APP_ENV", "local")

from app import create_app
from app.extensions import db

app = create_app()

# ---------------------------------------------------------------------------
# Probe targets. These are the only driver/vehicle rows in the local test
# database; the probe asserts on them and restores them afterwards.
# ---------------------------------------------------------------------------
DRIVER_ID = 1
VEHICLE_ID = 1

_snapshot = {}
_restored = False
_failures = []


def _fail(msg):
    _failures.append(msg)
    print(f"  FAIL {msg}")


def _ok(msg):
    print(f"  OK {msg}")


# ---------------------------------------------------------------------------
# Snapshot / restore
# ---------------------------------------------------------------------------
def _max_notification_id():
    from app.notifications.models import Notification
    row = db.session.query(db.func.max(Notification.id)).scalar()
    return int(row or 0)


def _snapshot_probe_rows():
    global _snapshot
    with app.app_context():
        from app.transport.models import DriverProfile, Vehicle
        driver = db.session.get(DriverProfile, DRIVER_ID)
        vehicle = db.session.get(Vehicle, VEHICLE_ID)
        if driver is None or vehicle is None:
            print(f"SNAPSHOT_FAILED driver={driver is not None} vehicle={vehicle is not None}")
            return
        _snapshot = {
            "driver_id": DRIVER_ID,
            "vehicle_id": VEHICLE_ID,
            "driver_compliance_status": driver.compliance_status,
            "driver_verification_tier": driver.verification_tier,
            "driver_license_verified": driver.license_verified,
            "driver_license_verified_at": driver.license_verified_at,
            "driver_license_verified_by": driver.license_verified_by,
            "driver_license_expiry": driver.license_expiry,
            "driver_is_online": driver.is_online,
            # Preserve NULL exactly. `dict(x or {})` would turn a NULL blob
            # into {} on restore, so a driver that started with no metadata
            # ends the run with an empty object instead of the NULL it had.
            "driver_metadata": (dict(driver.driver_metadata)
                                if driver.driver_metadata is not None else None),
            "vehicle_status": vehicle.status,
            "vehicle_insurance_verified": vehicle.insurance_verified,
            "vehicle_is_available": vehicle.is_available,
            "max_notification_id": _max_notification_id(),
        }
        print(f"SNAPSHOT_OK driver={DRIVER_ID} vehicle={VEHICLE_ID} "
              f"max_notification_id={_snapshot['max_notification_id']}")


def _restore_probe_rows():
    global _restored
    if _restored or not _snapshot:
        return
    _restored = True
    with app.app_context():
        from app.transport.models import DriverProfile, Vehicle
        from app.notifications.models import Notification, NotificationModule

        driver = db.session.get(DriverProfile, _snapshot["driver_id"])
        vehicle = db.session.get(Vehicle, _snapshot["vehicle_id"])
        if driver is not None:
            driver.compliance_status = _snapshot["driver_compliance_status"]
            driver.verification_tier = _snapshot["driver_verification_tier"]
            driver.license_verified = _snapshot["driver_license_verified"]
            driver.license_verified_at = _snapshot["driver_license_verified_at"]
            driver.license_verified_by = _snapshot["driver_license_verified_by"]
            driver.license_expiry = _snapshot["driver_license_expiry"]
            driver.is_online = _snapshot["driver_is_online"]
            driver.driver_metadata = _snapshot["driver_metadata"]
        if vehicle is not None:
            vehicle.status = _snapshot["vehicle_status"]
            vehicle.insurance_verified = _snapshot["vehicle_insurance_verified"]
            vehicle.is_available = _snapshot["vehicle_is_available"]

        # Remove every notification this probe created so repeated runs do
        # not accumulate inbox rows. `notifications` is referenced by FK from
        # notification_logs, notification_deliveries and messages, and
        # self-references through parent_id, so those have to be cleared first.
        # Without this the bulk DELETE raises a ForeignKeyViolation, the commit
        # never happens, and the driver/vehicle column restore above is lost
        # too -- which is exactly how the first run left probe values behind.
        cutoff = _snapshot["max_notification_id"]
        Notification.query.filter(Notification.id > cutoff).update(
            {"parent_id": None}, synchronize_session=False
        )
        for child in ("notification_logs", "notification_deliveries", "messages"):
            db.session.execute(
                db.text(f"DELETE FROM {child} WHERE notification_id > :cutoff"),
                {"cutoff": cutoff},
            )
        deleted = (
            Notification.query
            .filter(Notification.id > cutoff)
            .filter(Notification.module == NotificationModule.TRANSPORT.value)
            .delete(synchronize_session=False)
        )
        db.session.commit()
        print(f"RESTORE_OK notifications_removed={deleted}")


atexit.register(_restore_probe_rows)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _get_driver():
    from app.transport.models import DriverProfile
    return db.session.get(DriverProfile, DRIVER_ID)


def _get_vehicle():
    from app.transport.models import Vehicle
    return db.session.get(Vehicle, VEHICLE_ID)


def _count_notifications(user_id=None, ntype=None):
    from app.notifications.models import Notification, NotificationModule
    q = Notification.query.filter_by(module=NotificationModule.TRANSPORT.value)
    if user_id is not None:
        q = q.filter(Notification.user_id == user_id)
    if ntype is not None:
        q = q.filter(Notification.type == ntype)
    return q.count()


def _latest(user_id, ntype):
    from app.notifications.models import Notification, NotificationModule
    return (
        Notification.query
        .filter_by(module=NotificationModule.TRANSPORT.value)
        .filter(Notification.user_id == user_id)
        .filter(Notification.type == ntype)
        .order_by(Notification.id.desc())
        .first()
    )


def _assert_emitted(user_id, expected_type, expected_body_substr="",
                    expected_link=""):
    """Assert the newest row of ``expected_type`` carries the right payload."""
    n = _latest(user_id, expected_type)
    if n is None:
        _fail(f"no notification of type={expected_type} for user_id={user_id}")
        return False
    ok = True
    if expected_body_substr and expected_body_substr not in (n.body or ""):
        _fail(f"type={expected_type} body={n.body!r} missing {expected_body_substr!r}")
        ok = False
    if expected_link and n.link != expected_link:
        _fail(f"type={expected_type} link={n.link!r} expected={expected_link!r}")
        ok = False
    if ok:
        _ok(f"type={expected_type} user_id={n.user_id}")
    return ok


def _clear_expiry_marker(driver):
    metadata = dict(driver.driver_metadata or {})
    notices = dict(metadata.get("expiry_notices") or {})
    notices.pop(f"license:{driver.id}", None)
    metadata["expiry_notices"] = notices
    driver.driver_metadata = metadata
    db.session.commit()


# ---------------------------------------------------------------------------
# G.1 - every driver and vehicle action emits exactly one correct row
# ---------------------------------------------------------------------------
def test_driver_review_notifications():
    print("\n=== G.1 driver review notifications ===")
    from app.transport.services import driver_notify

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return
    uid = driver.user_id

    actions = [
        ("approve", "driver_approved", "probe approve reason"),
        ("reject", "driver_rejected", "probe reject reason"),
        ("clarify", "driver_clarification_requested", "probe clarify reason"),
        ("verify_licence", "driver_license_verified", ""),
        ("unverify_licence", "driver_license_unverified", "probe unverify reason"),
        ("set_tier", "driver_certification_changed", "probe tier reason"),
    ]
    for action, expected_type, reason in actions:
        before = _count_notifications(uid, expected_type)
        result = driver_notify.notify_review_decision(driver, action, reason)
        db.session.commit()
        after = _count_notifications(uid, expected_type)
        if not result.get("success"):
            _fail(f"{action} send failed: {result}")
            continue
        if after - before != 1:
            _fail(f"{action} emitted {after - before} rows, expected exactly 1")
        _assert_emitted(uid, expected_type,
                        expected_body_substr=reason[:12] if reason else "",
                        expected_link="/transport/driver/go-live-checklist")


def test_vehicle_review_notifications():
    print("\n=== G.1 vehicle review notifications ===")
    from app.transport.services import driver_notify
    from app.transport.routes import _vehicle_linked_driver

    vehicle = _get_vehicle()
    if vehicle is None:
        _fail("probe vehicle row missing")
        return
    linked = _vehicle_linked_driver(vehicle)
    if linked is None:
        _fail("probe vehicle has no linked driver")
        return
    uid = linked.user_id

    actions = [
        ("approve", "vehicle_approved", ""),
        ("reject", "vehicle_rejected", "probe vehicle reject reason"),
        ("suspend", "vehicle_suspended", "probe vehicle suspend reason"),
        ("clarify", "vehicle_clarification_requested", "probe vehicle clarify reason"),
        ("reactivate", "vehicle_approved", ""),
    ]
    for action, expected_type, reason in actions:
        before = _count_notifications(uid, expected_type)
        result = driver_notify.notify_vehicle_decision(vehicle, linked, action, reason)
        db.session.commit()
        after = _count_notifications(uid, expected_type)
        if not result.get("success"):
            _fail(f"vehicle {action} send failed: {result}")
            continue
        if after - before != 1:
            _fail(f"vehicle {action} emitted {after - before} rows, expected exactly 1")
        _assert_emitted(uid, expected_type,
                        expected_body_substr=reason[:12] if reason else "",
                        expected_link="/transport/driver/go-live-checklist")


# ---------------------------------------------------------------------------
# G.2 - the recipient is users.id, never DriverProfile.id
# ---------------------------------------------------------------------------
def test_recipient_is_user_id_not_profile_id():
    print("\n=== G.2 recipient identity ===")
    from app.notifications.models import Notification, NotificationModule
    from app.transport.services import driver_notify

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return
    if driver.id == driver.user_id:
        _fail(f"ambiguous probe row: DriverProfile.id == user_id == {driver.id}")
        return

    marker = "probe recipient identity marker"
    result = driver_notify.notify_review_decision(driver, "approve", marker)
    db.session.commit()
    if not result.get("success"):
        _fail(f"emit failed: {result}")
        return

    wrong = (
        Notification.query
        .filter_by(module=NotificationModule.TRANSPORT.value)
        .filter(Notification.user_id == driver.id)
        .filter(Notification.body.like(f"%{marker}%"))
        .count()
    )
    right = (
        Notification.query
        .filter_by(module=NotificationModule.TRANSPORT.value)
        .filter(Notification.user_id == driver.user_id)
        .filter(Notification.body.like(f"%{marker}%"))
        .count()
    )
    if wrong != 0:
        _fail(f"notification visible under DriverProfile.id={driver.id} ({wrong} rows)")
    elif right != 1:
        _fail(f"expected exactly 1 row under users.id={driver.user_id}, got {right}")
    else:
        _ok(f"visible under users.id={driver.user_id}, "
            f"invisible under DriverProfile.id={driver.id}")


# ---------------------------------------------------------------------------
# G.3 - eligibility flip emits once; re-save silent; flip back emits opposite
# ---------------------------------------------------------------------------
def test_eligibility_transition():
    print("\n=== G.3 eligibility transition ===")
    from app.transport.services import driver_notify

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return

    metadata = dict(driver.driver_metadata or {})
    metadata.pop("go_live_notice", None)
    driver.driver_metadata = metadata
    db.session.commit()

    r1 = driver_notify.record_eligibility_transition(driver)
    db.session.commit()
    print(f"  first observation: emitted={r1.get('emitted')} ready={r1.get('ready')}")
    if r1.get("emitted") is not None:
        _fail("first observation must not emit (there is no flip to report)")

    r2 = driver_notify.record_eligibility_transition(driver)
    db.session.commit()
    if r2.get("emitted") is not None:
        _fail("re-save with identical state must not emit")
    else:
        _ok("re-save emitted nothing")

    # Flip the REAL gate, not the stored marker. record_eligibility_transition
    # re-reads can_go_live(), so writing the opposite value into go_live_notice
    # only faked a transition the driver never had: the live gate still said
    # ready, the emitter correctly reported driver_eligible, and the assertion
    # expected the opposite. Revoking operator licence verification is a
    # genuine gate failure.
    from app.transport.services.go_live_service import can_go_live

    driver.license_verified = False
    db.session.commit()
    if can_go_live(driver).ready:
        _fail("probe could not make the driver ineligible (licence gate still passes)")
        driver.license_verified = _snapshot["driver_license_verified"]
        db.session.commit()
        return

    r3 = driver_notify.record_eligibility_transition(driver)
    db.session.commit()
    expected = "driver_not_eligible"
    if r3.get("emitted") != expected:
        _fail(f"flip emitted={r3.get('emitted')} expected={expected}")
    else:
        _ok(f"flip emitted {expected}")

    driver.license_verified = _snapshot["driver_license_verified"]
    db.session.commit()


# ---------------------------------------------------------------------------
# G.5 - metadata NULL and metadata occupied by another key
# ---------------------------------------------------------------------------
def test_eligibility_metadata_variants():
    print("\n=== G.5 metadata variants ===")
    from app.transport.services import driver_notify

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return

    driver.driver_metadata = None
    db.session.commit()
    r = driver_notify.record_eligibility_transition(driver)
    db.session.commit()
    if not r.get("success"):
        _fail(f"NULL driver_metadata failed: {r}")
    else:
        _ok("NULL driver_metadata handled")

    driver.driver_metadata = {"unrelated_key": {"a": 1}, "another": [1, 2, 3]}
    db.session.commit()
    r = driver_notify.record_eligibility_transition(driver)
    db.session.commit()
    stored = dict(driver.driver_metadata or {})
    if "unrelated_key" not in stored or "another" not in stored:
        _fail("existing metadata keys were clobbered")
    else:
        _ok("occupied metadata preserved")
    if not r.get("success"):
        _fail(f"occupied metadata failed: {r}")


# ---------------------------------------------------------------------------
# G.4 - expiry sweep respects both thresholds and the per-bucket throttle
# ---------------------------------------------------------------------------
def test_expiry_sweep():
    print("\n=== G.4 expiry sweep ===")
    from app.tasks.transport_expiry import document_expiry_sweep

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return
    uid = driver.user_id

    # --- inside the alert window -> DRIVER_LICENSE_EXPIRING ---
    driver.license_expiry = datetime.now(timezone.utc) + timedelta(days=15)
    _clear_expiry_marker(driver)
    before = _count_notifications(uid, "driver_license_expiring")
    document_expiry_sweep()
    after = _count_notifications(uid, "driver_license_expiring")
    if after - before != 1:
        _fail(f"expiring-soon emitted {after - before}, expected exactly 1")
    else:
        _ok("expiring-soon emitted driver_license_expiring")

    before2 = _count_notifications(uid, "driver_license_expiring")
    document_expiry_sweep()
    after2 = _count_notifications(uid, "driver_license_expiring")
    if after2 != before2:
        _fail("per-bucket throttle did not prevent re-notification")
    else:
        _ok("throttle held on re-run")

    # --- already lapsed -> DRIVER_LICENSE_EXPIRED ---
    driver.license_expiry = datetime.now(timezone.utc) - timedelta(days=1)
    _clear_expiry_marker(driver)
    before3 = _count_notifications(uid, "driver_license_expired")
    document_expiry_sweep()
    after3 = _count_notifications(uid, "driver_license_expired")
    if after3 - before3 != 1:
        _fail(f"expired emitted {after3 - before3}, expected exactly 1")
    else:
        _ok("expired emitted driver_license_expired")


# ---------------------------------------------------------------------------
# G.6 - a notification failure must not undo the decision or its audit row
# ---------------------------------------------------------------------------
def test_failure_isolation():
    print("\n=== G.6 failure isolation ===")
    from app.notifications.services import NotificationService
    from app.transport.routes import _apply_driver_review

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return

    # _record_review_decision writes current_user.id into the audit row, so a
    # bare test_request_context() is anonymous, raises AttributeError, and the
    # review is rolled back before the notification is ever attempted. That
    # reads as a failure-isolation bug when it is really a missing operator
    # session, so sign a real user in first.
    from flask_login import login_user
    from app.identity.models.user import User

    operator = db.session.get(User, driver.user_id)
    if operator is None:
        _fail("no user row available to act as the review operator")
        return

    reason = "probe failure isolation reason"
    with app.test_request_context():
        login_user(operator)
        with patch.object(NotificationService, "send",
                          side_effect=RuntimeError("probe send failure")):
            ok, message = _apply_driver_review(driver, "clarify", reason)

    if not ok:
        _fail(f"review decision was rolled back by the notification failure: {message}")
        return
    _ok(f"decision survived: {message}")

    # Leaving test_request_context() runs Flask's teardown, which removes the
    # scoped session and detaches every instance loaded inside it. Touching
    # driver.id afterwards raises "not bound to a Session" and both audit
    # lookups below silently report zero rows, so re-read the row first.
    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing after the review")
        return

    audit_found = 0
    try:
        from app.audit.models import AuditLog
        audit_found += (
            AuditLog.query
            .filter(AuditLog.resource_type == "driver")
            .filter(AuditLog.resource_id == str(driver.id))
            .filter(AuditLog.action == "driver_clarification_requested")
            .count()
        )
    except Exception as exc:
        print(f"  (AuditLog unavailable: {exc})")
    try:
        from app.audit.comprehensive_audit import DataChangeLog
        audit_found += (
            DataChangeLog.query
            .filter(DataChangeLog.entity_type == "transport_driver")
            .filter(DataChangeLog.entity_id == str(driver.id))
            .count()
        )
    except Exception as exc:
        print(f"  (DataChangeLog unavailable: {exc})")

    if audit_found == 0:
        _fail("no audit row survived the notification failure")
    else:
        _ok(f"audit trail intact ({audit_found} row(s))")


# ---------------------------------------------------------------------------
# G.7 - the panel excludes probe-prefixed reasons and keeps a real one
# ---------------------------------------------------------------------------
def test_panel_filter():
    print("\n=== G.7 panel filter ===")
    from app.transport.routes import _driver_enforcement_history
    from app.audit.models import AuditLog

    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return

    probe_reason = "probe harness seed"
    real_reason = "real operator decision"
    # audit_logs.user_id is a real FK into users; seeding an id that does not
    # exist dies on commit and takes the whole G.7 section down with it. The
    # driver's own user is guaranteed to be present.
    # Pre-existing rows are deliberately NOT deleted: this node's decision is to
    # leave audit rows and filter them in the panel, so the probe must not
    # destroy real history. Both seeds are stamped now so they sort above
    # anything already there.
    now = datetime.now(timezone.utc)
    db.session.add(AuditLog(action="driver_suspended", resource_type="driver",
                            resource_id=str(driver.id), user_id=driver.user_id,
                            created_at=now,
                            meta={"details": {"reason": probe_reason}}))
    db.session.add(AuditLog(action="driver_rejected", resource_type="driver",
                            resource_id=str(driver.id), user_id=driver.user_id,
                            created_at=now,
                            meta={"details": {"reason": real_reason}}))
    db.session.commit()

    notices = _driver_enforcement_history(driver)
    if any(n["reason"] == probe_reason for n in notices):
        _fail("probe row was not filtered out of the panel")
    else:
        _ok("probe row filtered")
    if any(n["reason"] == real_reason for n in notices):
        _ok("real row still present")
    else:
        _fail("real row missing from the panel")


# ---------------------------------------------------------------------------
# G.8 - every new type value survives a real INSERT (rolled back)
# ---------------------------------------------------------------------------
def test_new_type_values():
    print("\n=== G.8 new type values ===")
    from app.notifications.models import Notification, NotificationModule, NotificationType

    new_types = [
        "driver_approved", "driver_rejected", "driver_clarification_requested",
        "driver_suspended", "driver_reinstated", "driver_certification_changed",
        "driver_license_verified", "driver_license_unverified",
        "driver_license_expiring", "driver_license_expired",
        "driver_eligible", "driver_not_eligible",
        "vehicle_approved", "vehicle_rejected", "vehicle_suspended",
        "vehicle_clarification_requested", "vehicle_document_expiring",
    ]
    driver = _get_driver()
    if driver is None:
        _fail("probe driver row missing")
        return

    for type_value in new_types:
        try:
            n = Notification(user_id=driver.user_id,
                             type=NotificationType(type_value),
                             module=NotificationModule.TRANSPORT.value,
                             body="probe")
            db.session.add(n)
            db.session.flush()
            db.session.delete(n)
            db.session.flush()
            _ok(type_value)
        except Exception as exc:
            _fail(f"{type_value}: {exc}")
            db.session.rollback()
            return
    db.session.rollback()


# ---------------------------------------------------------------------------
# G.9 - Jinja compile on every touched template
# ---------------------------------------------------------------------------
def test_jinja_compile():
    print("\n=== G.9 Jinja compile ===")
    from jinja2 import TemplateSyntaxError

    for path in ["templates/transport/driver/go_live_checklist.html"]:
        full_path = os.path.join(os.path.dirname(__file__), path)
        try:
            with open(full_path, "r", encoding="utf-8") as f:
                app.jinja_env.parse(f.read())
            _ok(path)
        except TemplateSyntaxError as exc:
            _fail(f"{path}: {exc}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    print("verify_transport_notifications.py")
    print("=" * 60)
    _snapshot_probe_rows()
    if not _snapshot:
        print("TRANSPORT_NOTIFICATIONS_VERIFY_FAILED (could not snapshot probe rows)")
        sys.exit(1)
    try:
        with app.app_context():
            test_driver_review_notifications()
            test_vehicle_review_notifications()
            test_recipient_is_user_id_not_profile_id()
            test_eligibility_transition()
            test_eligibility_metadata_variants()
            test_expiry_sweep()
            test_failure_isolation()
            test_panel_filter()
            test_new_type_values()
            test_jinja_compile()
    finally:
        _restore_probe_rows()
    print("\n" + "=" * 60)
    if _failures:
        print(f"TRANSPORT_NOTIFICATIONS_VERIFY_FAILED ({len(_failures)} failure(s))")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    print("TRANSPORT_NOTIFICATIONS_VERIFY_OK")


if __name__ == "__main__":
    main()
