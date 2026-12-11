"""Daily transport document expiry notification contract."""
from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.transport.models import DriverProfile, Vehicle
from app.tasks.transport_expiry import _expiry_notice, run_document_expiry_sweep
from tests.transport.test_driver_console import _make_ready, _seed_driver

pytestmark = pytest.mark.usefixtures("db_session")


def _capture_notifications(monkeypatch, results=None):
    from app.notifications.services import NotificationService

    calls = []
    queued = list(results or [object()])

    def send(**kwargs):
        calls.append(kwargs)
        return queued.pop(0) if queued else object()

    monkeypatch.setattr(NotificationService, "send", staticmethod(send))
    return calls


def test_expiry_notice_distinguishes_upcoming_expired_and_vehicle_expired():
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    upcoming = _expiry_notice(
        now + timedelta(days=10), now, 30, document_kind="license"
    )
    expired = _expiry_notice(
        now - timedelta(days=1), now, 30, document_kind="license"
    )
    expired_vehicle = _expiry_notice(
        now - timedelta(days=1), now, 30, document_kind="insurance"
    )

    assert upcoming == (
        "driver_license_expiring",
        "expiring:2026-12-21",
        "normal",
    )
    assert expired == (
        "driver_license_expired",
        "expired:2026-12-10",
        "high",
    )
    # The event vocabulary has no vehicle_document_expired type; don't send a
    # misleading "expiring soon" notice after the vehicle document has lapsed.
    assert expired_vehicle is None


def test_driver_license_notice_is_deduplicated_for_same_expiry_date(
    app, monkeypatch, db_session
):
    driver = _seed_driver(app)
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    calls = _capture_notifications(monkeypatch)
    monkeypatch.setattr("app.tasks.transport_expiry._get_alert_days", lambda: 30)

    with app.app_context():
        profile = db.session.get(DriverProfile, driver.driver_profile_id)
        profile.license_expiry = now + timedelta(days=10)
        db.session.commit()

        first = run_document_expiry_sweep(now=now)
        assert first["license_expiring"] == 1
        assert len(calls) == 1
        assert calls[0]["notification_type"].value == "driver_license_expiring"
        assert calls[0]["module"].value == "transport"

        db.session.expire_all()
        profile = db.session.get(DriverProfile, driver.driver_profile_id)
        assert profile.driver_metadata["expiry_notices"][
            f"license:{driver.driver_profile_id}"
        ] == "expiring:2026-12-21"

        second = run_document_expiry_sweep(now=now)
        assert second["license_expiring"] == 0
        assert len(calls) == 1


def test_failed_or_suppressed_notice_does_not_advance_dedupe_marker(
    app, monkeypatch, db_session
):
    driver = _seed_driver(app)
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    calls = _capture_notifications(monkeypatch, results=[None, object()])
    monkeypatch.setattr("app.tasks.transport_expiry._get_alert_days", lambda: 30)

    with app.app_context():
        profile = db.session.get(DriverProfile, driver.driver_profile_id)
        profile.license_expiry = now + timedelta(days=5)
        db.session.commit()

        first = run_document_expiry_sweep(now=now)
        assert first["errors"] == 1
        db.session.expire_all()
        profile = db.session.get(DriverProfile, driver.driver_profile_id)
        assert "expiry_notices" not in (profile.driver_metadata or {})

        second = run_document_expiry_sweep(now=now)
        assert second["license_expiring"] == 1
        assert len(calls) == 2


def test_expired_driver_license_uses_hard_stop_notification(
    app, monkeypatch, db_session
):
    driver = _seed_driver(app)
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    calls = _capture_notifications(monkeypatch)
    monkeypatch.setattr("app.tasks.transport_expiry._get_alert_days", lambda: 30)

    with app.app_context():
        profile = db.session.get(DriverProfile, driver.driver_profile_id)
        profile.license_expiry = now - timedelta(days=2)
        db.session.commit()

        result = run_document_expiry_sweep(now=now)
        assert result["license_expired"] == 1
        assert calls[0]["notification_type"].value == "driver_license_expired"
        assert calls[0]["priority"] == "high"


def test_active_vehicle_document_expiry_notifies_assigned_driver(
    app, monkeypatch, db_session
):
    driver = _seed_driver(app)
    vehicle_id = _make_ready(app, driver)
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    calls = _capture_notifications(monkeypatch)
    monkeypatch.setattr("app.tasks.transport_expiry._get_alert_days", lambda: 30)

    with app.app_context():
        vehicle = db.session.get(Vehicle, vehicle_id)
        vehicle.insurance_expiry = now + timedelta(days=8)
        vehicle.roadworthiness_expiry = now + timedelta(days=90)
        db.session.commit()

        result = run_document_expiry_sweep(now=now)
        assert result["vehicle_document_expiring"] == 1
        assert len(calls) == 1
        assert calls[0]["notification_type"].value == "vehicle_document_expiring"
        assert calls[0]["data"]["vehicle_id"] == vehicle_id
        assert calls[0]["data"]["document_kind"] == "insurance"


def test_expired_vehicle_document_is_not_mislabeled_as_expiring_soon(
    app, monkeypatch, db_session
):
    driver = _seed_driver(app)
    vehicle_id = _make_ready(app, driver)
    now = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)
    calls = _capture_notifications(monkeypatch)
    monkeypatch.setattr("app.tasks.transport_expiry._get_alert_days", lambda: 30)

    with app.app_context():
        vehicle = db.session.get(Vehicle, vehicle_id)
        vehicle.insurance_expiry = now - timedelta(days=1)
        vehicle.roadworthiness_expiry = now + timedelta(days=90)
        db.session.commit()

        result = run_document_expiry_sweep(now=now)
        assert result["vehicle_document_expiring"] == 0
        assert calls == []
