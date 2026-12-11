"""Transport fare discovery tests.

Only classes with a current dispatchable Driver/vehicle candidate receive
signed quotes. The public response contains aggregated counts/capacity only;
quote discovery remains side-effect-free and does not start matching.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.transport.models import (
    ComplianceStatus,
    DriverProfile,
    DriverVehicleHistory,
    Vehicle,
    VehicleClass,
    VerificationTier,
)
from app.transport.services.fare_service import FARE_VERSION, calculate_estimate


@pytest.fixture(autouse=True)
def _configured_test_road_provider(monkeypatch):
    """Keep fare endpoint tests deterministic and independent of live Valhalla."""
    from app.geo.interfaces import GeoPoint, RouteResult
    from app.transport.services import road_distance_service

    class _Provider:
        def route(self, origin, destination, profile="auto"):
            return RouteResult(
                distance_m=12345.0,
                duration_s=987.6,
                geometry=[
                    GeoPoint(0.3136, 32.5811),
                    GeoPoint(0.3170, 32.5860),
                    GeoPoint(0.32, 32.59),
                ],
                provider="test-routing-provider",
                resolved=True,
            )

    monkeypatch.setattr(
        road_distance_service, "get_routing_service", lambda: _Provider()
    )


def _priced_vehicle_classes(app):
    from app.transport.services import fare_service

    with app.app_context():
        tables, _, _ = fare_service.resolve_tables(at=datetime.now(timezone.utc))
    configured = set((tables.get("class_multipliers") or {}).keys())
    return {
        str(vc.value) for vc in VehicleClass
        if str(vc.value) in configured
    }

def _seed_driver(db_session, *, vehicle_class="comfort",
                 is_available=True, driver_location=None, keep_online=None):
    """Create a unique user + fully-eligible DriverProfile.

    ``keep_online`` marks drivers that must stay online when the test
    isolates the fleet (see ``_isolate_online_fleet``). Returns driver_id.
    """
    from app.identity.models.user import User

    uid = uuid.uuid4().hex[:8]
    user = User(username=f"ro_{uid}", email=f"ro_{uid}@test.example.com",
                is_active=True)
    user.set_password("TestPassword123!")
    db_session.add(user)
    db_session.flush()

    dp = DriverProfile(
        user_id=user.id,
        driver_code=f"RO-{uuid.uuid4().hex[:6].upper()}",
        verification_tier=VerificationTier.PLATFORM_VERIFIED,
        compliance_status=ComplianceStatus.APPROVED,
        is_active=True, is_online=True, is_available=is_available,
        max_passenger_capacity=4, vehicle_classes=[vehicle_class],
        service_types=["on_demand"],
    )
    db_session.add(dp)
    db_session.flush()

    if keep_online is not None:
        keep_online.add(dp.id)
    if driver_location is not None:
        from app.transport.services.tracking_service import TrackingService
        TrackingService.update_location("driver", dp.id, driver_location)
    return dp.id


def _seed_vehicle(db_session, driver_id, *, vehicle_class="comfort",
                  status="active", current_location=None,
                  is_reserved=False, passenger_capacity=4):
    v = Vehicle(
        owner_type="driver",
        owner_id=driver_id,
        license_plate=f"UG{uuid.uuid4().hex[:8].upper()}",
        make="Test",
        model="Model",
        year=2023,
        vehicle_type="Sedan",
        vehicle_class=vehicle_class,
        passenger_capacity=passenger_capacity,
        luggage_capacity=2,
        is_available=True,
        is_reserved=is_reserved,
        status=status,
        current_location=current_location,
    )
    db_session.add(v)
    db_session.flush()

    history = DriverVehicleHistory(
        driver_id=driver_id,
        vehicle_id=v.id,
        assignment_reason="test_ride_options",
        started_at=datetime.now(timezone.utc),
        ended_at=None,
    )
    db_session.add(history)
    db_session.flush()
    return v.id


def _seed_matchable_pair(db_session, *, vehicle_class="comfort", passenger_count=1,
                         is_reserved=False, vehicle_passenger_capacity=4):
    """Create one fresh, online, approved Driver with its actual assigned car."""
    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session,
        vehicle_class=vehicle_class,
        driver_location=location,
    )
    vehicle_id = _seed_vehicle(
        db_session,
        driver_id,
        vehicle_class=vehicle_class,
        current_location=location,
        is_reserved=is_reserved,
        passenger_capacity=vehicle_passenger_capacity,
    )
    return driver_id, vehicle_id


class _OnlineFleetIsolation:
    """Deterministic fleet control for the shared test DB.

    Ride options count vehicles of online, approved, fresh drivers. Other
    suites leave such drivers behind, so a raw count can be polluted.
    Snapshot current online statuses, take everyone except ``keep_ids``
    offline, and restore afterwards — even on assertion failure.
    """

    def __init__(self, keep_ids):
        from app.extensions import db
        self._snapshot = [
            (d.id, d.is_online)
            for d in DriverProfile.query.filter(DriverProfile.is_online.is_(True)).all()
        ]
        keep = list(keep_ids or [])
        if keep:
            (DriverProfile.query.filter(
                DriverProfile.is_online.is_(True),
                DriverProfile.id.notin_(keep)).update(
                {DriverProfile.is_online: False}))
        else:
            (DriverProfile.query.filter(
                DriverProfile.is_online.is_(True)).update(
                {DriverProfile.is_online: False}))
        db.session.commit()

    def restore(self):
        from app.extensions import db
        for did, online in self._snapshot:
            d = db.session.get(DriverProfile, did)
            if d is not None and d.is_online is not online:
                d.is_online = online
        db.session.commit()


@pytest.fixture
def matchable_supply(db_session):
    driver_id, vehicle_id = _seed_matchable_pair(db_session)
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        yield driver_id, vehicle_id
    finally:
        isolation.restore()


def test_ride_options_returns_no_supply_without_routing(app, anonymous_client, monkeypatch):
    # Isolate the fleet so other tests cannot make this no-supply case pass
    # or fail depending on test order.
    with app.app_context():
        isolation = _OnlineFleetIsolation(set())
    try:
        body = {
            "pickup_latitude": 0.3136,
            "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.32,
            "dropoff_longitude": 32.59,
        }
        from app.transport.services import road_distance_service
        monkeypatch.setattr(
            road_distance_service, "measure_road_route",
            lambda *args, **kwargs: pytest.fail(
                "routing must not run when no class is matchable"
            ),
        )
        resp = anonymous_client.post("/api/transport/ride-options", json=body)
        assert resp.status_code == 409
        payload = resp.get_json()
        assert payload["success"] is False
        assert payload["code"] == "NO_SUPPLY"
        assert "currently available" in payload["error"].lower()
    finally:
        with app.app_context():
            isolation.restore()


def test_fare_quote_never_creates_request_search_or_booking(
        app, anonymous_client, matchable_supply):
    from app.transport.models import Booking, OfferAttempt, RideRequest, SearchCycle

    def counts():
        with app.app_context():
            return (
                Booking.query.count(),
                RideRequest.query.count(),
                SearchCycle.query.count(),
                OfferAttempt.query.count(),
            )

    before = counts()
    response = anonymous_client.post(
        "/api/transport/ride-options",
        json={
            "service_type": "on_demand",
            "currency": "USD",
            "pickup_latitude": 0.3136,
            "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.32,
            "dropoff_longitude": 32.59,
        },
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    after = counts()
    assert after == before, "pricing alone must not persist a ride or start a search"


def test_ride_options_rejects_unknown_currency(app, anonymous_client):
    resp = anonymous_client.post("/api/transport/ride-options",
                                 json={"currency": "GIL"})
    assert resp.status_code == 400


def test_ride_options_returns_only_matchable_class_and_group(
        app, anonymous_client, matchable_supply):
    body = {
        "service_type": "on_demand",
        "currency": "USD",
        "passenger_count": 1,
        "pickup_latitude": 0.3136,
        "pickup_longitude": 32.5811,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    response = anonymous_client.post("/api/transport/ride-options", json=body)
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()["data"]
    assert data["distance_basis"] == "road_network"
    assert data["distance_km"] == pytest.approx(12.345)
    assert {option["vehicle_class"] for option in data["options"]} == {"comfort"}
    comfort = data["options"][0]
    assert comfort["vehicle_group"] == "ordinary"
    assert comfort["vehicle_group_label"] == "Ordinary"
    assert comfort["available_count"] == 1
    assert comfort["capacity"] == {"min": 4, "max": 4}
    assert comfort["luggage"] == {"min": 2, "max": 2}
    assert comfort["availability_status"] == "current_supply_snapshot"
    assert "quote_token" in comfort
    from app.transport.services.fare_quote_service import load_fare_quote
    with app.app_context():
        quote = load_fare_quote(comfort["quote_token"])
    assert quote["vehicle_class"] == "comfort"
    assert quote["distance_basis"] == "road_network"
    assert quote["route_duration_s"] == pytest.approx(987.6)
    assert quote["route_provider"] == "test-routing-provider"
    blob = __import__("json").dumps(data)
    assert "driver_id" not in blob and "vehicle_id" not in blob


def test_ride_options_excludes_reserved_vehicle(app, anonymous_client, db_session):
    driver_id, _vehicle_id = _seed_matchable_pair(
        db_session, is_reserved=True
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        response = anonymous_client.post(
            "/api/transport/ride-options",
            json={
                "service_type": "on_demand",
                "passenger_count": 1,
                "pickup_latitude": 0.3136,
                "pickup_longitude": 32.5811,
                "dropoff_latitude": 0.32,
                "dropoff_longitude": 32.59,
            },
        )
        assert response.status_code == 409
        assert response.get_json()["code"] == "NO_SUPPLY"
    finally:
        isolation.restore()


def test_new_driver_profile_does_not_default_to_comfort(app, db_session):
    """Registration must not assign a vehicle class to the profile.

    The assigned Vehicle is the only class authority; a new profile that
    omits vehicle_classes must store an empty list, not an implicit Comfort.
    """
    from app.identity.models.user import User

    uid = uuid.uuid4().hex[:8]
    user = User(
        username=f"ro_def_{uid}",
        email=f"ro_def_{uid}@test.example.com",
        is_active=True,
    )
    user.set_password("TestPassword123!")
    db_session.add(user)
    db_session.flush()

    profile = DriverProfile(
        user_id=user.id,
        driver_code=f"RO-{uuid.uuid4().hex[:6].upper()}",
        verification_tier=VerificationTier.PLATFORM_VERIFIED,
        compliance_status=ComplianceStatus.APPROVED,
        is_active=True,
        is_online=False,
        is_available=False,
        max_passenger_capacity=4,
        service_types=["on_demand"],
    )
    db_session.add(profile)
    db_session.flush()
    assert profile.vehicle_classes == []


def test_ride_options_uses_assigned_vehicle_class_not_profile_declaration(
        app, anonymous_client, db_session):
    """The assigned vehicle's class controls supply and fare.

    Profile declares Comfort, the assigned vehicle is Premium. The Rider
    must receive Premium at the existing Premium fare. The profile
    declaration must neither veto nor relabel the assigned vehicle.
    """
    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="comfort", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="premium",
        current_location=location,
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        response = anonymous_client.post(
            "/api/transport/ride-options",
            json={
                "service_type": "on_demand",
                "passenger_count": 1,
                "pickup_latitude": 0.3136,
                "pickup_longitude": 32.5811,
                "dropoff_latitude": 0.32,
                "dropoff_longitude": 32.59,
            },
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        data = response.get_json()["data"]
        assert {option["vehicle_class"] for option in data["options"]} == {
            "premium"
        }

        from app.transport.services.fare_quote_service import (
            load_fare_quote, money_amount,
        )
        with app.app_context():
            quote = load_fare_quote(data["options"][0]["quote_token"])
            expected = calculate_estimate(
                service_type="on_demand",
                vehicle_class="premium",
                distance_km=data["distance_km"],
                at=datetime.fromisoformat(quote["quoted_at"]),
            )
        assert quote["vehicle_class"] == "premium"
        assert money_amount(quote["amount"]) == money_amount(expected["total"])
    finally:
        isolation.restore()


def test_ride_options_does_not_admit_profile_class_without_actual_vehicle(
        app, anonymous_client, db_session):
    """Profile declares Premium, the assigned vehicle is Comfort.

    The driver must be offered as Comfort only. The profile declaration
    must not manufacture Premium supply.
    """
    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="premium", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="comfort",
        current_location=location,
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        response = anonymous_client.post(
            "/api/transport/ride-options",
            json={
                "service_type": "on_demand",
                "passenger_count": 1,
                "pickup_latitude": 0.3136,
                "pickup_longitude": 32.5811,
                "dropoff_latitude": 0.32,
                "dropoff_longitude": 32.59,
            },
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        data = response.get_json()["data"]
        assert {option["vehicle_class"] for option in data["options"]} == {
            "comfort"
        }
    finally:
        isolation.restore()


def test_class_specific_dispatch_uses_assigned_vehicle_class(
        app, db_session):
    """Dispatch accepts the driver for the assigned class only."""
    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="comfort", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="premium",
        current_location=location,
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        from app.transport.services.matching_service import MatchingService

        premium = MatchingService.matchable_candidates_for_trip(
            pickup_location=location,
            service_type="on_demand",
            vehicle_class="premium",
            passenger_count=1,
        )
        comfort = MatchingService.matchable_candidates_for_trip(
            pickup_location=location,
            service_type="on_demand",
            vehicle_class="comfort",
            passenger_count=1,
        )
        assert driver_id in [candidate["driver_id"] for candidate in premium]
        assert driver_id not in [candidate["driver_id"] for candidate in comfort]
    finally:
        isolation.restore()


def test_legacy_nearby_drivers_uses_assigned_vehicle_class(
        app, anonymous_client, db_session):
    """The legacy class-filtered pool follows the assigned vehicle class."""
    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="comfort", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="premium",
        current_location=location,
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        premium = anonymous_client.get(
            "/transport/api/drivers/nearby",
            query_string={"vehicle_class": "premium"},
        )
        assert premium.status_code == 200, premium.get_data(as_text=True)
        premium_ids = [
            item["driver_id"] for item in premium.get_json()["drivers"]
        ]
        assert driver_id in premium_ids

        comfort = anonymous_client.get(
            "/transport/api/drivers/nearby",
            query_string={"vehicle_class": "comfort"},
        )
        assert comfort.status_code == 200, comfort.get_data(as_text=True)
        comfort_ids = [
            item["driver_id"] for item in comfort.get_json()["drivers"]
        ]
        assert driver_id not in comfort_ids
    finally:
        isolation.restore()


def test_get_available_drivers_filters_by_assigned_vehicle_class(
        app, db_session):
    """The pool selector uses the assigned class, not the profile declaration."""
    from app.transport.services.provider_service import ProviderService

    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="comfort", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="premium",
        current_location=location,
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        with app.app_context():
            service = ProviderService()
            premium = service.get_available_drivers(vehicle_class="premium")
            comfort = service.get_available_drivers(vehicle_class="comfort")

        assert driver_id in [entry["driver_id"] for entry in premium]
        assert driver_id not in [entry["driver_id"] for entry in comfort]

        premium_entry = next(
            entry for entry in premium if entry["driver_id"] == driver_id
        )
        assert premium_entry["vehicle"]["vehicle_class"] == "premium"
        declared = [
            str(getattr(item, "value", item))
            for item in premium_entry["vehicle_classes"]
        ]
        assert declared == ["comfort"]
    finally:
        isolation.restore()


def test_ride_options_still_excludes_stale_location(app, anonymous_client,
                                                    db_session):
    """A profile/vehicle class fix must not bypass location freshness."""
    from app.extensions import db

    location = {"latitude": 0.3136, "longitude": 32.5811}
    driver_id = _seed_driver(
        db_session, vehicle_class="comfort", driver_location=location
    )
    _seed_vehicle(
        db_session, driver_id, vehicle_class="premium",
        current_location=location,
    )
    driver = db.session.get(DriverProfile, driver_id)
    driver.location_updated_at = datetime.now(timezone.utc) - timedelta(
        minutes=10
    )
    db.session.commit()

    isolation = _OnlineFleetIsolation({driver_id})
    try:
        response = anonymous_client.post(
            "/api/transport/ride-options",
            json={
                "service_type": "on_demand",
                "passenger_count": 1,
                "pickup_latitude": 0.3136,
                "pickup_longitude": 32.5811,
                "dropoff_latitude": 0.32,
                "dropoff_longitude": 32.59,
            },
        )
        assert response.status_code == 409
        assert response.get_json()["code"] == "NO_SUPPLY"
    finally:
        isolation.restore()


def test_ride_options_excludes_party_larger_than_real_vehicle_capacity(
        app, anonymous_client, db_session):
    driver_id, _vehicle_id = _seed_matchable_pair(
        db_session, vehicle_passenger_capacity=4
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        response = anonymous_client.post(
            "/api/transport/ride-options",
            json={
                "service_type": "on_demand",
                "passenger_count": 5,
                "pickup_latitude": 0.3136,
                "pickup_longitude": 32.5811,
                "dropoff_latitude": 0.32,
                "dropoff_longitude": 32.59,
            },
        )
        assert response.status_code == 409
        assert response.get_json()["code"] == "NO_SUPPLY"
    finally:
        isolation.restore()


def test_ride_options_fails_closed_when_road_routing_is_unavailable(
        app, anonymous_client, monkeypatch, matchable_supply):
    from app.geo.interfaces import RouteResult
    from app.transport.services import road_distance_service

    class _UnavailableProvider:
        def route(self, origin, destination, profile="auto"):
            return RouteResult(
                distance_m=None, duration_s=None, geometry=[],
                provider="unresolved", resolved=False,
            )

    monkeypatch.setattr(
        road_distance_service, "get_routing_service",
        lambda: _UnavailableProvider(),
    )
    response = anonymous_client.post(
        "/api/transport/ride-options",
        json={
            "pickup_latitude": 0.3136, "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.32, "dropoff_longitude": 32.59,
        },
    )
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["code"] == "ROUTING_UNAVAILABLE"
    assert payload["success"] is False
    assert payload["error"] == (
        "We could not confirm the road route for this journey, so no price can be "
        "shown yet. Please try again in a moment."
    )


def test_ride_options_missing_pickup_coords(app, anonymous_client):
    body = {
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Missing coordinate" in payload["error"]


def test_ride_options_missing_dropoff_coords(app, anonymous_client):
    body = {
        "pickup_latitude": 0.3136,
        "pickup_longitude": 32.5811,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Missing coordinate" in payload["error"]


def test_ride_options_partial_pickup_coords(app, anonymous_client):
    body = {
        "pickup_latitude": 0.3136,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Missing coordinate" in payload["error"]


def test_ride_options_invalid_non_numeric(app, anonymous_client):
    body = {
        "pickup_latitude": "abc",
        "pickup_longitude": 32.5811,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Invalid coordinate" in payload["error"]


def test_ride_options_out_of_range_latitude(app, anonymous_client):
    body = {
        "pickup_latitude": 999.0,
        "pickup_longitude": 32.5811,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Invalid latitude" in payload["error"]


def test_ride_options_invalid_longitude(app, anonymous_client):
    body = {
        "pickup_latitude": 0.3136,
        "pickup_longitude": 200.0,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 400
    payload = resp.get_json()
    assert payload["success"] is False
    assert "Invalid longitude" in payload["error"]


def test_ride_options_valid_coordinates(app, anonymous_client, matchable_supply):
    body = {
        "pickup_latitude": 0.3136,
        "pickup_longitude": 32.5811,
        "dropoff_latitude": 0.32,
        "dropoff_longitude": 32.59,
    }
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["success"] is True
    data = payload["data"]
    assert data["distance_basis"] == "road_network"
    assert data["distance_km"] is not None
    assert isinstance(data["options"], list)



def test_ride_options_excludes_vip_when_only_ordinary_supply_exists(
        app, anonymous_client, db_session):
    driver_id, _vehicle_id = _seed_matchable_pair(
        db_session, vehicle_class="economy"
    )
    isolation = _OnlineFleetIsolation({driver_id})
    try:
        body = {
            "service_type": "on_demand",
            "currency": "USD",
            "pickup_latitude": 0.3136,
            "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.32,
            "dropoff_longitude": 32.59,
        }
        response = anonymous_client.post("/api/transport/ride-options", json=body)
        assert response.status_code == 200, response.get_data(as_text=True)
        options = response.get_json()["data"]["options"]
        assert {o["vehicle_class"] for o in options} == {"economy"}
        assert {o["vehicle_group"] for o in options} == {"ordinary"}
        assert all(o["vehicle_group"] != "vip" for o in options)
    finally:
        isolation.restore()


def test_ride_options_distance_has_no_preconfirmation_eta(
        app, anonymous_client, matchable_supply):
    body = {"service_type": "on_demand",
            "pickup_latitude": 0.3136, "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.32, "dropoff_longitude": 32.59}
    resp = anonymous_client.post("/api/transport/ride-options", json=body)
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["distance_basis"] == "road_network"
    expected_km = 12.345
    assert data["distance_km"] == pytest.approx(expected_km)
    assert data["duration_s"] == pytest.approx(987.6)
    assert data["duration_minutes"] == 17
    assert data["route_provider"] == "test-routing-provider"
    comfort = next(o for o in data["options"]
                   if o["vehicle_class"] == "comfort")
    assert comfort["quote_token"]
    assert "eta_minutes" not in comfort and "eta_basis" not in comfort



def test_ride_options_rejects_trip_outside_active_transport_area(
        app, anonymous_client, monkeypatch):
    settings = {
        "version": 1,
        "enabled": True,
        "allow_cross_area_routes": False,
        "areas": [{
            "id": "kampala-core",
            "name": "Kampala Core",
            "active": True,
            "services": ["transport"],
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [32.5, 0.3], [32.7, 0.3], [32.7, 0.5],
                    [32.5, 0.5], [32.5, 0.3],
                ]],
            },
        }],
    }
    monkeypatch.setattr(
        "app.geo.service_areas.get_service_area_config",
        lambda: settings,
    )
    monkeypatch.setattr(
        "app.transport.services.road_distance_service.measure_road_route",
        lambda *args, **kwargs: pytest.fail(
            "service-area rejection must happen before road routing"
        ),
    )

    response = anonymous_client.post(
        "/api/transport/ride-options",
        json={
            "service_type": "on_demand",
            "currency": "USD",
            "pickup_latitude": 0.8,
            "pickup_longitude": 32.6,
            "dropoff_latitude": 0.4,
            "dropoff_longitude": 32.6,
        },
    )

    assert response.status_code == 422
    payload = response.get_json()
    assert payload["success"] is False
    assert payload["code"] == "OUTSIDE_SERVICE_AREA"
    assert "pickup" in payload["error"].lower()
