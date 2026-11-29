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
