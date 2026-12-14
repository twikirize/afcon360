"""Tests for signed route-snapshot continuity in fare quotes."""

from datetime import datetime

import pytest

from app.utils.exceptions import ValidationError


PICKUP = {"latitude": 0.313600, "longitude": 32.581100}
DROPOFF = {"latitude": 0.320000, "longitude": 32.590000}
ROUTE_GEOMETRY = [
    {"latitude": 0.3136004, "longitude": 32.5811004},
    {"latitude": 0.3170002, "longitude": 32.5860002},
    {"latitude": 0.3200004, "longitude": 32.5900004},
]


def _issue_quote(geometry=ROUTE_GEOMETRY):
    from app.transport.services.fare_quote_service import issue_fare_quote

    return issue_fare_quote(
        service_type="on_demand",
        vehicle_class="comfort",
        currency="USD",
        amount="12500.00",
        fare_version="route-snapshot-test-v1",
        pickup=PICKUP,
        dropoff=DROPOFF,
        distance_km=8.75,
        route_duration_s=1260.0,
        route_provider="test-routing-provider",
        route_geometry=geometry,
        quoted_at=datetime(2026, 11, 29, 12, 0, 0),
    )


def test_signed_quote_round_trips_canonical_route_snapshot(app):
    from app.transport.services.fare_quote_service import (
        load_fare_quote,
        road_measurements_from_quote,
    )

    with app.app_context():
        token = _issue_quote()
        quote = load_fare_quote(token)
        route = road_measurements_from_quote(quote)

    assert quote["v"] == 3
    assert len(route["route_identity"]) == 64
    assert route["route_geometry"] == [
        {"latitude": 0.313600, "longitude": 32.581100},
        {"latitude": 0.317000, "longitude": 32.586000},
        {"latitude": 0.320000, "longitude": 32.590000},
    ]
    assert route["distance_km"] == pytest.approx(8.75)
    assert route["route_duration_s"] == pytest.approx(1260.0)
    assert route["route_provider"] == "test-routing-provider"


def test_route_identity_changes_when_geometry_changes(app):
    from app.transport.services.fare_quote_service import (
        load_fare_quote,
        road_measurements_from_quote,
    )

    alternative = [
        ROUTE_GEOMETRY[0],
        {"latitude": 0.315000, "longitude": 32.588000},
        ROUTE_GEOMETRY[-1],
    ]
    with app.app_context():
        first = road_measurements_from_quote(load_fare_quote(_issue_quote()))
        second = road_measurements_from_quote(load_fare_quote(_issue_quote(alternative)))

    assert first["route_identity"] != second["route_identity"]


def test_quote_rejects_invalid_geometry(app):
    with app.app_context():
        with pytest.raises(ValidationError):
            _issue_quote([
                ROUTE_GEOMETRY[0],
                {"latitude": float("nan"), "longitude": 32.586000},
            ])


def test_quote_rejects_geometry_above_point_limit(app):
    from app.transport.services.fare_quote_service import MAX_ROUTE_GEOMETRY_POINTS

    geometry = [
        {"latitude": 0.313600, "longitude": 32.581100}
        for _ in range(MAX_ROUTE_GEOMETRY_POINTS + 1)
    ]
    with app.app_context():
        with pytest.raises(ValidationError):
            _issue_quote(geometry)


def test_quote_rejects_snapshot_changed_without_matching_identity(app):
    from app.transport.services.fare_quote_service import (
        _serializer,
        _encode_route_geometry,
        load_fare_quote,
    )

    with app.app_context():
        original = _serializer().loads(_issue_quote())
        original["route_geometry_polyline"] = _encode_route_geometry([
            ROUTE_GEOMETRY[0],
            {"latitude": 0.316000, "longitude": 32.587000},
            ROUTE_GEOMETRY[-1],
        ])
        forged = _serializer().dumps(original)

        with pytest.raises(ValidationError, match="route identity"):
            load_fare_quote(forged)
