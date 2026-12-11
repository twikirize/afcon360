"""Driver self-location endpoint never accepts a client-selected profile id."""
from datetime import datetime, timezone

import pytest

from app.extensions import db
from app.transport.models import DriverProfile
from tests.test_transport_restful_auth import _create_driver, _owner_id_in_context

pytestmark = pytest.mark.usefixtures("db_session")


def _set_online(app, driver_id):
    with app.app_context():
        profile = db.session.get(DriverProfile, driver_id)
        assert profile is not None
        profile.is_online = True
        db.session.commit()


def test_anonymous_self_location_post_returns_401(app, client, db_session):
    response = client.post(
        "/api/transport/drivers/me/location",
        json={"latitude": 0.35, "longitude": 32.5},
    )
    assert response.status_code == 401, response.get_data(as_text=True)
    body = response.get_json()
    assert body and body.get("success") is False


def test_self_location_resolves_authenticated_driver_and_ignores_supplied_id(
    app, authenticated_client, test_user, monkeypatch, db_session
):
    owner_id = _owner_id_in_context(app, test_user)
    _, own_driver_id = _create_driver(app, "selfloc", owner_id=owner_id)
    _, other_driver_id = _create_driver(app, "otherloc")
    _set_online(app, own_driver_id)

    calls = []

    class TrackingServiceStub:
        def update_location(self, entity_type, entity_id, payload):
            calls.append((entity_type, entity_id, payload))
            return {"success": True}

    monkeypatch.setattr(
        "app.transport.services.tracking_service.get_tracking_service",
        lambda: TrackingServiceStub(),
    )

    response = authenticated_client.post(
        "/api/transport/drivers/me/location",
        json={
            "latitude": 0.35,
            "longitude": 32.5,
            # Must be ignored: identity is resolved from the authenticated user.
            "driver_id": other_driver_id,
        },
    )

    assert response.status_code == 204, response.get_data(as_text=True)
    assert response.data == b""
    assert len(calls) == 1
    entity_type, entity_id, payload = calls[0]
    assert entity_type == "driver"
    assert entity_id == own_driver_id
    assert entity_id != other_driver_id
    assert payload["latitude"] == pytest.approx(0.35)
    assert payload["longitude"] == pytest.approx(32.5)

    with app.app_context():
        profile = db.session.get(DriverProfile, own_driver_id)
        assert profile.last_seen_at is not None
        assert profile.last_seen_at <= datetime.now(timezone.utc)


def test_user_without_driver_profile_cannot_publish_any_driver_location(
    app, authenticated_client, db_session
):
    response = authenticated_client.post(
        "/api/transport/drivers/me/location",
        json={"latitude": 0.35, "longitude": 32.5},
    )
    assert response.status_code == 404, response.get_data(as_text=True)


def test_self_location_get_is_not_a_profile_lookup(app, authenticated_client, db_session):
    response = authenticated_client.get("/api/transport/drivers/me/location")
    assert response.status_code == 405, response.get_data(as_text=True)
