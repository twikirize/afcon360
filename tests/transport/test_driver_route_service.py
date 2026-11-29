"""Assignment authorization and integrity tests for Driver passenger routes."""

from types import SimpleNamespace

import pytest

from app.utils.enums import BookingStatus
from app.utils.exceptions import ServiceUnavailableError


PICKUP = {"latitude": 0.313600, "longitude": 32.581100}
DROPOFF = {"latitude": 0.320000, "longitude": 32.590000}
GEOMETRY = [
    {"latitude": 0.313600, "longitude": 32.581100},
    {"latitude": 0.317000, "longitude": 32.586000},
    {"latitude": 0.320000, "longitude": 32.590000},
]


class _BookingQuery:
    def __init__(self, booking):
        self.booking = booking
        self.criteria = []

    def filter(self, *criteria):
        self.criteria.extend(criteria)
        return self

    def first(self):
        return self.booking


def _booking_with_signed_route(distance_km=8.75, stored_distance=None):
    from app.transport.services.fare_quote_service import build_route_snapshot

    snapshot = build_route_snapshot(
        pickup=PICKUP,
        dropoff=DROPOFF,
        distance_km=distance_km,
        route_duration_s=1260.0,
        route_provider="test-routing-provider",
        route_geometry=GEOMETRY,
    )
    return SimpleNamespace(
        booking_reference="TR-ROUTE-ASSIGNED",
        assigned_driver_id=902,
        is_deleted=False,
        status=BookingStatus.ASSIGNED,
        pickup_location=PICKUP,
        dropoff_location=DROPOFF,
        estimated_distance_km=(distance_km if stored_distance is None else stored_distance),
        estimated_duration_minutes=21,
        booking_metadata={
            "distance_basis": "road_network",
            "distance_km": snapshot["distance_km"],
            "route_duration_s": snapshot["route_duration_s"],
            "route_provider": snapshot["route_provider"],
            "route_geometry_polyline": snapshot["route_geometry_polyline"],
            "route_identity": snapshot["route_identity"],
        },
    )


def test_driver_route_is_limited_to_authenticated_assignment(app, monkeypatch):
    from app.transport.models import Booking
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    query = _BookingQuery(booking)
    with app.app_context():
        monkeypatch.setattr(Booking, "query", query)
        result = DriverRouteService.get_assigned_passenger_route(
            902, "TR-ROUTE-ASSIGNED"
        )

    assert result["booking_reference"] == "TR-ROUTE-ASSIGNED"
    assert result["distance_basis"] == "road_network"
    assert result["distance_km"] == pytest.approx(8.75)
    assert result["route_duration_s"] == pytest.approx(1260.0)
    assert result["estimated_duration_minutes"] == 21
    assert result["route_provider"] == "test-routing-provider"
    assert result["route_geometry"] == GEOMETRY
    assert result["route_identity"] == booking.booking_metadata["route_identity"]

    compiled = [criterion.compile().params for criterion in query.criteria]
    assert any(902 in params.values() for params in compiled)
    assert any("TR-ROUTE-ASSIGNED" in params.values() for params in compiled)


def test_other_driver_assignment_is_indistinguishable_from_missing_trip(app, monkeypatch):
    from app.transport.models import Booking
    from app.transport.services.driver_route_service import DriverRouteService

    query = _BookingQuery(None)
    with app.app_context():
        monkeypatch.setattr(Booking, "query", query)
        result = DriverRouteService.get_assigned_passenger_route(
            903, "TR-ROUTE-ASSIGNED"
        )

    assert result is None
    compiled = [criterion.compile().params for criterion in query.criteria]
    assert any(903 in params.values() for params in compiled)


def test_corrupt_route_identity_fails_closed(app, monkeypatch):
    from app.transport.models import Booking
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    booking.booking_metadata["route_identity"] = "0" * 64
    with app.app_context():
        monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
        with pytest.raises(ServiceUnavailableError):
            DriverRouteService.get_assigned_passenger_route(
                902, "TR-ROUTE-ASSIGNED"
            )


def test_missing_legacy_route_snapshot_fails_closed(app, monkeypatch):
    from app.transport.models import Booking
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    booking.booking_metadata.pop("route_geometry_polyline")
    with app.app_context():
        monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
        with pytest.raises(ServiceUnavailableError):
            DriverRouteService.get_assigned_passenger_route(
                902, "TR-ROUTE-ASSIGNED"
            )


def test_driver_route_allows_only_booking_column_rounding_difference(app, monkeypatch):
    from app.transport.models import Booking
    from app.transport.services.driver_route_service import DriverRouteService

    # The JSONB snapshot is exact to six decimals; Booking.estimated_distance_km
    # is NUMERIC(8, 2) and stores the rounded representation.
    booking = _booking_with_signed_route(distance_km=8.754, stored_distance=8.75)
    with app.app_context():
        monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
        result = DriverRouteService.get_assigned_passenger_route(
            902, "TR-ROUTE-ASSIGNED"
        )

    assert result["distance_km"] == pytest.approx(8.754)


def test_driver_to_pickup_route_uses_fresh_assigned_driver_location(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.transport.models import Booking, DriverProfile
    from app.transport.services import road_distance_service
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    query = _BookingQuery(booking)
    driver = SimpleNamespace(
        id=902,
        is_deleted=False,
        last_location={"latitude": 0.310000, "longitude": 32.570000},
        location_updated_at=datetime.now(timezone.utc) - timedelta(seconds=20),
    )

    class _DriverQuery:
        def filter(self, *criteria):
            self.criteria = criteria
            return self

        def first(self):
            return driver

    monkeypatch.setattr(Booking, "query", query)
    monkeypatch.setattr(DriverProfile, "query", _DriverQuery())
    observed = {}

    def _route(origin, destination):
        observed["origin"] = origin
        observed["destination"] = destination
        return {
            "distance_km": 2.345,
            "duration_s": 420.0,
            "provider": "test-routing-provider",
            "geometry": [
                {"latitude": 0.310000, "longitude": 32.570000},
                {"latitude": 0.311000, "longitude": 32.575000},
                {"latitude": 0.313600, "longitude": 32.581100},
            ],
            "distance_basis": "road_network",
        }

    monkeypatch.setattr(road_distance_service, "measure_road_route", _route)
    with app.app_context():
        result = DriverRouteService.get_driver_to_pickup_route(
            902, "TR-ROUTE-ASSIGNED"
        )

    assert observed["origin"] == driver.last_location
    assert observed["destination"] == PICKUP
    assert result["route_type"] == "driver_to_pickup"
    assert result["distance_basis"] == "driver_to_pickup_road_network"
    assert result["distance_km"] == pytest.approx(2.345)
    assert result["pickup_eta_seconds"] == pytest.approx(420.0)
    assert result["pickup_eta_minutes"] == 7
    assert result["route_duration_s"] == pytest.approx(420.0)
    assert result["route_geometry"][0] == {"latitude": 0.31, "longitude": 32.57}
    assert result["route_identity"]
    status_params = [
        params for criterion in query.criteria
        for params in [criterion.compile().params]
        if any("status" in key for key in params)
    ]
    assert status_params
    status_values = {
        item
        for params in status_params
        for value in params.values()
        for item in (value if isinstance(value, (list, tuple, set)) else [value])
    }
    assert BookingStatus.ASSIGNED.value in status_values
    assert BookingStatus.DRIVER_EN_ROUTE.value in status_values
    assert BookingStatus.PICKUP_ARRIVED.value not in status_values
    assert BookingStatus.IN_PROGRESS.value not in status_values


def test_driver_to_pickup_route_rejects_stale_server_location(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.transport.models import Booking, DriverProfile
    from app.transport.services import road_distance_service
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
    driver = SimpleNamespace(
        id=902,
        is_deleted=False,
        last_location={"latitude": 0.310000, "longitude": 32.570000},
        location_updated_at=datetime.now(timezone.utc) - timedelta(minutes=6),
    )

    class _DriverQuery:
        def filter(self, *criteria):
            return self

        def first(self):
            return driver

    monkeypatch.setattr(DriverProfile, "query", _DriverQuery())

    def _must_not_route(*_args, **_kwargs):
        pytest.fail("A stale Driver location must not reach the routing provider")

    monkeypatch.setattr(road_distance_service, "measure_road_route", _must_not_route)
    with app.app_context():
        with pytest.raises(ServiceUnavailableError, match="stale"):
            DriverRouteService.get_driver_to_pickup_route(
                902, "TR-ROUTE-ASSIGNED"
            )


def test_driver_to_pickup_route_fails_closed_for_invalid_stored_driver_location(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.transport.models import Booking, DriverProfile
    from app.transport.services import road_distance_service
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
    driver = SimpleNamespace(
        id=902,
        is_deleted=False,
        last_location={"latitude": None, "longitude": 32.570000},
        location_updated_at=datetime.now(timezone.utc) - timedelta(seconds=10),
    )

    class _DriverQuery:
        def filter(self, *criteria):
            return self

        def first(self):
            return driver

    monkeypatch.setattr(DriverProfile, "query", _DriverQuery())
    monkeypatch.setattr(
        road_distance_service,
        "measure_road_route",
        lambda *_args, **_kwargs: pytest.fail("Invalid stored GPS must not route"),
    )

    with app.app_context():
        with pytest.raises(ServiceUnavailableError, match="could not be verified"):
            DriverRouteService.get_driver_to_pickup_route(
                902, "TR-ROUTE-ASSIGNED"
            )


def test_driver_to_pickup_route_fails_closed_for_unbounded_provider_geometry(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.transport.models import Booking, DriverProfile
    from app.transport.services import road_distance_service
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
    driver = SimpleNamespace(
        id=902,
        is_deleted=False,
        last_location={"latitude": 0.310000, "longitude": 32.570000},
        location_updated_at=datetime.now(timezone.utc) - timedelta(seconds=10),
    )

    class _DriverQuery:
        def filter(self, *criteria):
            return self

        def first(self):
            return driver

    monkeypatch.setattr(DriverProfile, "query", _DriverQuery())
    monkeypatch.setattr(
        road_distance_service,
        "measure_road_route",
        lambda *_args, **_kwargs: {
            "distance_km": 2.345,
            "duration_s": 420.0,
            "provider": "test-routing-provider",
            "geometry": [{"latitude": 0.31, "longitude": 32.57}],
        },
    )

    with app.app_context():
        with pytest.raises(ServiceUnavailableError, match="could not be verified"):
            DriverRouteService.get_driver_to_pickup_route(
                902, "TR-ROUTE-ASSIGNED"
            )


def test_driver_to_pickup_route_fails_closed_when_geo_provider_fails(app, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from app.transport.models import Booking, DriverProfile
    from app.transport.services import road_distance_service
    from app.transport.services.driver_route_service import DriverRouteService

    booking = _booking_with_signed_route()
    monkeypatch.setattr(Booking, "query", _BookingQuery(booking))
    driver = SimpleNamespace(
        id=902,
        is_deleted=False,
        last_location={"latitude": 0.310000, "longitude": 32.570000},
        location_updated_at=datetime.now(timezone.utc) - timedelta(seconds=10),
    )

    class _DriverQuery:
        def filter(self, *criteria):
            return self

        def first(self):
            return driver

    monkeypatch.setattr(DriverProfile, "query", _DriverQuery())

    def _provider_fails(*_args, **_kwargs):
        raise ServiceUnavailableError("routing provider unavailable")

    monkeypatch.setattr(road_distance_service, "measure_road_route", _provider_fails)
    with app.app_context():
        with pytest.raises(ServiceUnavailableError, match="routing provider"):
            DriverRouteService.get_driver_to_pickup_route(
                902, "TR-ROUTE-ASSIGNED"
            )
