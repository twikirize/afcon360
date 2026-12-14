"""Focused fail-closed tests for Transport's canonical road-measurement boundary."""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from app.geo.interfaces import GeoPoint, RouteResult
from app.transport.services import road_distance_service
from app.utils.exceptions import ServiceUnavailableError, ValidationError


PICKUP = {"latitude": 0.3136, "longitude": 32.5811}
DROPOFF = {"latitude": 0.3476, "longitude": 32.5825}
VALID_GEOMETRY = [
    GeoPoint(0.3136, 32.5811),
    GeoPoint(0.3300, 32.5818),
    GeoPoint(0.3476, 32.5825),
]


def _route_result(**overrides):
    values = {
        "distance_m": 12_345.678,
        "duration_s": 987.654,
        "geometry": VALID_GEOMETRY,
        "provider": "valhalla",
        "resolved": True,
    }
    values.update(overrides)
    return RouteResult(**values)


def _install_provider(monkeypatch, *, result=None, error=None):
    class Provider:
        def route(self, origin, destination, profile="auto"):
            assert origin == GeoPoint(PICKUP["latitude"], PICKUP["longitude"])
            assert destination == GeoPoint(DROPOFF["latitude"], DROPOFF["longitude"])
            assert profile == "auto"
            if error is not None:
                raise error
            return result

    monkeypatch.setattr(
        road_distance_service, "get_routing_service", lambda: Provider()
    )


def _measure():
    return road_distance_service.measure_road_route(PICKUP, DROPOFF)


def test_success_normalizes_authoritative_road_measurements(monkeypatch):
    _install_provider(monkeypatch, result=_route_result(provider=" valhalla "))

    result = _measure()

    assert result == {
        "distance_m": 12_345.678,
        "distance_km": 12.345678,
        "duration_s": 987.654,
        "duration_minutes": 17,
        "provider": "valhalla",
        "distance_basis": "road_network",
        "geometry": [
            {"latitude": 0.3136, "longitude": 32.5811},
            {"latitude": 0.33, "longitude": 32.5818},
            {"latitude": 0.3476, "longitude": 32.5825},
        ],
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("distance_m", None),
        ("distance_m", -1.0),
        ("distance_m", math.nan),
        ("distance_m", math.inf),
        ("distance_m", True),
        ("distance_m", "not-a-distance"),
        ("duration_s", None),
        ("duration_s", -1.0),
        ("duration_s", math.nan),
        ("duration_s", math.inf),
        ("duration_s", False),
        ("duration_s", "not-a-duration"),
    ],
)
def test_invalid_distance_or_duration_fails_closed(monkeypatch, field, value):
    _install_provider(monkeypatch, result=_route_result(**{field: value}))

    with pytest.raises(ServiceUnavailableError) as raised:
        _measure()

    assert raised.value.code == "ROUTING_UNAVAILABLE"
    assert raised.value.service_name == "road_routing"


@pytest.mark.parametrize(
    "result",
    [
        _route_result(resolved=False),
        _route_result(provider=""),
        _route_result(provider="unresolved"),
        _route_result(geometry=[]),
        _route_result(geometry=[GeoPoint(91.0, 32.5)]),
        _route_result(geometry=[GeoPoint(0.3, 181.0)]),
        _route_result(geometry=[GeoPoint(math.nan, 32.5)]),
        _route_result(geometry=[SimpleNamespace(latitude=0.3, longitude=None)]),
    ],
)
def test_unresolved_or_invalid_provider_geometry_fails_closed(monkeypatch, result):
    _install_provider(monkeypatch, result=result)

    with pytest.raises(ServiceUnavailableError) as raised:
        _measure()

    assert raised.value.code == "ROUTING_UNAVAILABLE"
    assert raised.value.service_name == "road_routing"


@pytest.mark.parametrize("error", [TimeoutError("provider timed out"), ConnectionError("provider offline")])
def test_provider_timeout_or_transport_failure_maps_to_routing_unavailable(
    monkeypatch, error
):
    _install_provider(monkeypatch, error=error)

    with pytest.raises(ServiceUnavailableError) as raised:
        _measure()

    assert raised.value.code == "ROUTING_UNAVAILABLE"
    assert raised.value.service_name == "road_routing"
    # Provider-specific error text and URLs must not be exposed to callers.
    assert str(error) not in raised.value.message


def test_invalid_pickup_is_rejected_before_provider_io(monkeypatch):
    class Provider:
        def route(self, *_args, **_kwargs):
            pytest.fail("invalid coordinates must be rejected before routing")

    monkeypatch.setattr(
        road_distance_service, "get_routing_service", lambda: Provider()
    )

    with pytest.raises(ValidationError) as raised:
        road_distance_service.measure_road_route(
            {"latitude": 91.0, "longitude": 32.5811}, DROPOFF
        )

    assert raised.value.field == "pickup"
