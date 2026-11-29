from types import SimpleNamespace

import pytest


def _authenticated_mobile_user(monkeypatch, user):
    from app.auth import mobile_api

    monkeypatch.setattr(
        mobile_api,
        "require_mobile_context",
        lambda expected_client=None: ({"user": user}, None),
    )


def _booking_payload(*, service_type="airport_departure", booking_mode="scheduled"):
    return {
        "idempotency_key": "native-booking-parity-0001",
        "pickup": {
            "latitude": 0.3136,
            "longitude": 32.5811,
            "address": "Kampala City",
        },
        "dropoff": {
            "latitude": 0.0464,
            "longitude": 32.4435,
            "address": "Entebbe Airport",
        },
        "pickup_source": "search",
        "dropoff_source": "search",
        "pickup_geocode": {
            "label": "Kampala City",
            "latitude": 0.3136,
            "longitude": 32.5811,
            "provider": "nominatim",
            "osm_type": "relation",
            "osm_id": 123,
        },
        "dropoff_geocode": {
            "label": "Entebbe Airport",
            "latitude": 0.0464,
            "longitude": 32.4435,
            "provider": "nominatim",
            "osm_type": "relation",
            "osm_id": 456,
        },
        "service_type": service_type,
        "vehicle_class": "comfort",
        "passenger_count": 1,
        "booking_mode": booking_mode,
        "pickup_time": "2026-12-20T10:30",
        "payment_method": "cash",
        "currency": "USD",
        "fare_quote_token": "signed-fare-quote",
        "confirmed_fare_amount": "45.00",
    }


def _prepare_booking_gate(monkeypatch, user):
    from app.profile import models as profile_models
    from app.auth import kyc_compliance
    from app.transport.services import payment_methods

    _authenticated_mobile_user(monkeypatch, user)
    monkeypatch.setattr(
        profile_models,
        "get_profile_by_user",
        lambda authenticated_user: SimpleNamespace(profile_completed=True)
        if authenticated_user is user else None,
    )
    monkeypatch.setattr(
        kyc_compliance,
        "calculate_kyc_tier",
        lambda user_id: {"tier": 2, "missing_requirements": []},
    )
    monkeypatch.setattr(
        payment_methods,
        "get_available_transport_payment_methods",
        lambda user_id: [{
            "code": "cash",
            "label": "Cash",
            "enabled": True,
            "status": "ready",
        }],
    )


def test_native_ride_options_returns_the_same_geo_road_quote(client, monkeypatch):
    from app.geo.interfaces import GeoPoint, RouteResult
    from app.transport.services import road_distance_service

    class _Provider:
        def route(self, origin, destination, profile="auto"):
            return RouteResult(
                distance_m=18420.0,
                duration_s=1681.0,
                geometry=[
                    GeoPoint(0.3136, 32.5811),
                    GeoPoint(0.20, 32.52),
                    GeoPoint(0.0464, 32.4435),
                ],
                provider="test-native-routing-provider",
                resolved=True,
            )

    monkeypatch.setattr(
        road_distance_service, "get_routing_service", lambda: _Provider()
    )
    response = client.post(
        "/api/mobile/v1/transport/ride-options",
        json={
            "service_type": "on_demand",
            "currency": "USD",
            "pickup_latitude": 0.3136,
            "pickup_longitude": 32.5811,
            "dropoff_latitude": 0.0464,
            "dropoff_longitude": 32.4435,
        },
    )

    assert response.status_code == 200, response.get_data(as_text=True)
    body = response.get_json()
    assert body["success"] is True
    data = body["data"]
    assert data["distance_basis"] == "road_network"
    assert data["distance_km"] == 18.42
    assert data["duration_s"] == 1681.0
    assert data["duration_minutes"] == 29
    assert data["route_provider"] == "test-native-routing-provider"
    assert len(data["route_geometry"]) == 3
    assert data["options"]
    quote = data["options"][0]["quote_token"]
    assert isinstance(quote, str) and quote
    assert data["options"][0]["fare_total"] > 0

    from app.transport.services.fare_quote_service import (
        load_fare_quote,
        road_measurements_from_quote,
    )
    with client.application.app_context():
        route_facts = road_measurements_from_quote(load_fare_quote(quote))
    assert route_facts["route_identity"] == data["route_identity"]
    assert route_facts["route_geometry"] == data["route_geometry"]
    assert route_facts["distance_km"] == pytest.approx(data["distance_km"])
    assert route_facts["route_duration_s"] == pytest.approx(data["duration_s"])


def test_native_quote_to_request_persists_the_exact_route_identity(
    app, client, db_session, monkeypatch
):
    """Exercise native quote -> fare confirmation -> request using real DB services."""
    import uuid

    from app.extensions import db
    from app.identity.models.user import User
    from app.profile.models import UserProfile
    from app.geo import service_areas
    from app.geo.interfaces import GeoPoint, RouteResult
    from app.transport.services import road_distance_service
    from app.transport.services import ride_request_dispatch_service
    from app.transport.models import Booking, RideRequest
    from app.wallet.models.payment_method import PaymentMethodConfig
    from app.transport.services.fare_quote_service import (
        load_fare_quote,
        road_measurements_from_quote,
    )

    suffix = uuid.uuid4().hex[:12]
    with app.app_context():
        rider = User(
            username=f"native_route_{suffix}",
            email=f"native_route_{suffix}@test.example.com",
            is_active=True,
            is_verified=True,
        )
        rider.set_password("TestPassword123!")
        db.session.add(rider)
        db.session.flush()
        rider_id = rider.id
        rider_public_id = str(rider.public_id)
        db.session.add(UserProfile(
            user_id=rider_public_id,
            full_name="Native Route Test Rider",
            profile_completed=True,
        ))
        db.session.commit()
        from app.profile.models import get_profile_by_user
        saved_profile = get_profile_by_user(rider)
        assert saved_profile is not None and saved_profile.profile_completed
        PaymentMethodConfig.initialize_defaults()
        # Keep identity fields loaded before this app context closes. The
        # bearer test principal is detached when the context is removed.
        db.session.refresh(rider)

    # Use the real persisted User ORM object and its completed canonical
    # UserProfile. Only canonical KYC tier and the Wallet method catalogue are
    # controlled test inputs; bearer identity lookup, quote signing, request
    # persistence and Wallet invoice creation remain real.
    _authenticated_mobile_user(monkeypatch, rider)
    from app.auth import kyc_compliance
    monkeypatch.setattr(
        kyc_compliance,
        "calculate_kyc_tier",
        lambda _user_id: {"tier": 2, "missing_requirements": []},
    )
    from app.transport.services import payment_methods
    monkeypatch.setattr(
        payment_methods,
        "get_available_transport_payment_methods",
        lambda user_id, **_kwargs: [{
            "code": "cash",
            "label": "Cash",
            "enabled": True,
            "status": "ready",
        }],
    )

    monkeypatch.setattr(
        service_areas,
        "assess_service_area_trip",
        lambda *_args, **_kwargs: {"supported": True},
    )
    monkeypatch.setattr(
        service_areas,
        "enforce_service_area_trip",
        lambda *_args, **_kwargs: {"supported": True},
    )

    class _Provider:
        def route(self, origin, destination, profile="auto"):
            return RouteResult(
                distance_m=18420.0,
                duration_s=1681.0,
                geometry=[
                    GeoPoint(0.3136, 32.5811),
                    GeoPoint(0.20, 32.52),
                    GeoPoint(0.0464, 32.4435),
                ],
                provider="test-native-route-continuity-provider",
                resolved=True,
            )

    monkeypatch.setattr(
        road_distance_service, "get_routing_service", lambda: _Provider()
    )
    dispatched = []
    monkeypatch.setattr(
        ride_request_dispatch_service.RideRequestDispatchService,
        "start_search",
        lambda request_public_id: dispatched.append(request_public_id),
    )

    pickup = {
        "latitude": 0.3136,
        "longitude": 32.5811,
        "address": "Kampala City",
    }
    dropoff = {
        "latitude": 0.0464,
        "longitude": 32.4435,
        "address": "Entebbe Airport",
    }

    quote_response = client.post(
        "/api/mobile/v1/transport/ride-options",
        json={
            "service_type": "on_demand",
            "currency": "USD",
            "pickup_latitude": pickup["latitude"],
            "pickup_longitude": pickup["longitude"],
            "dropoff_latitude": dropoff["latitude"],
            "dropoff_longitude": dropoff["longitude"],
        },
    )
    assert quote_response.status_code == 200, quote_response.get_data(as_text=True)
    quote_body = quote_response.get_json()
    assert quote_body["success"] is True
    quote_data = quote_body["data"]
    assert quote_data["distance_basis"] == "road_network"
    assert quote_data["distance_km"] == pytest.approx(18.42)
    assert quote_data["duration_s"] == pytest.approx(1681.0)
    assert quote_data["route_provider"] == "test-native-route-continuity-provider"
    assert len(quote_data["route_geometry"]) == 3
    assert quote_data["route_identity"]

    assert quote_data["options"]
    selected = quote_data["options"][0]
    with app.app_context():
        quote_facts = road_measurements_from_quote(
            load_fare_quote(selected["quote_token"])
        )
    assert quote_facts["route_identity"] == quote_data["route_identity"]
    assert quote_facts["route_geometry"] == quote_data["route_geometry"]

    idempotency_key = f"native-route-{uuid.uuid4().hex}"
    request_response = client.post(
        "/api/mobile/v1/transport/ride-requests",
        headers={"Authorization": "Bearer native-test-token"},
        json={
            "idempotency_key": idempotency_key,
            "pickup": pickup,
            "dropoff": dropoff,
            "pickup_source": "search",
            "dropoff_source": "search",
            "pickup_geocode": {
                "label": pickup["address"],
                "latitude": pickup["latitude"],
                "longitude": pickup["longitude"],
                "provider": "test-native-route-continuity-geocoder",
                "osm_type": "node",
                "osm_id": 92746001,
            },
            "dropoff_geocode": {
                "label": dropoff["address"],
                "latitude": dropoff["latitude"],
                "longitude": dropoff["longitude"],
                "provider": "test-native-route-continuity-geocoder",
                "osm_type": "node",
                "osm_id": 92746002,
            },
            "service_type": "on_demand",
            "vehicle_class": selected["vehicle_class"],
            "passenger_count": 1,
            "booking_mode": "instant",
            "payment_method": "cash",
            "currency": selected["currency"],
            "fare_quote_token": selected["quote_token"],
            "confirmed_fare_amount": str(selected["fare_total"]),
        },
    )
    assert request_response.status_code == 201, request_response.get_data(as_text=True)
    request_body = request_response.get_json()
    assert request_body["success"] is True
    assert request_body["dispatch_pending"] is False
    assert request_body["data"]["status"] == "searching"

    with app.app_context():
        saved_request = RideRequest.query.filter_by(
            user_id=rider_id,
            idempotency_key=idempotency_key,
            is_deleted=False,
        ).one()
        saved_public_id = saved_request.public_id
        metadata = saved_request.request_metadata or {}
        assert request_body["data"]["request_id"] == saved_public_id
        assert metadata["distance_basis"] == "road_network"
        assert metadata["distance_km"] == pytest.approx(quote_facts["distance_km"])
        assert metadata["route_duration_s"] == pytest.approx(quote_facts["route_duration_s"])
        assert metadata["route_provider"] == quote_facts["route_provider"]
        assert metadata["route_geometry_polyline"] == quote_facts["route_geometry_polyline"]
        assert metadata["route_identity"] == quote_facts["route_identity"]
        assert Booking.query.filter_by(
            user_id=rider_id, is_deleted=False
        ).count() == 0

    assert dispatched == [saved_public_id]


def test_native_scheduled_airport_booking_uses_booking_service_without_early_dispatch(
    client, monkeypatch
):
    from app.transport.services import booking_service

    user = SimpleNamespace(id=9801)
    _prepare_booking_gate(monkeypatch, user)
    captured = {}
    service_calls = {"transition": 0}

    class FakeBookingService:
        def create_booking(self, owner_id, payload):
            captured["owner_id"] = owner_id
            captured["payload"] = payload
            return {
                "success": True,
                "data": {
                    "booking_id": 771,
                    "booking_reference": "AF360-SCHEDULED-9801",
                    "booking_mode": "scheduled",
                    "pickup_time": "2026-12-20T07:30:00+00:00",
                    "status": "pending_payment",
                },
            }

        def transition_status(self, *args, **kwargs):
            service_calls["transition"] += 1
            raise AssertionError("Scheduled rides must not be confirmed/dispatched immediately")

    monkeypatch.setattr(booking_service, "get_booking_service", lambda: FakeBookingService())

    response = client.post(
        "/api/mobile/v1/transport/bookings",
        json=_booking_payload(service_type="airport_departure", booking_mode="scheduled"),
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body["success"] is True
    assert body["booking_kind"] == "booking"
    assert body["booking_reference"] == "AF360-SCHEDULED-9801"
    assert body["data"]["booking_mode"] == "scheduled"
    assert "booking_id" not in body["data"]
    assert body["dispatch_pending"] is False
    assert captured["owner_id"] == user.id
    assert captured["payload"]["service_type"] == "airport_departure"
    assert captured["payload"]["booking_mode"] == "scheduled"
    assert captured["payload"]["pickup_time"] == "2026-12-20T10:30"
    assert captured["payload"]["pickup_latitude"] == 0.3136
    assert captured["payload"]["dropoff_longitude"] == 32.4435
    assert captured["payload"]["pickup_address"] == "Kampala City"
    assert captured["payload"]["dropoff_address"] == "Entebbe Airport"
    assert captured["payload"]["pickup_geocode"]["provider"] == "nominatim"
    assert service_calls["transition"] == 0


def test_native_booking_rejects_missing_road_fare_quote(client, monkeypatch):
    user = SimpleNamespace(id=9810)
    _prepare_booking_gate(monkeypatch, user)
    payload = _booking_payload(service_type="airport_departure", booking_mode="scheduled")
    payload.pop("fare_quote_token")
    payload.pop("confirmed_fare_amount")

    response = client.post(
        "/api/mobile/v1/transport/bookings",
        json=payload,
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "fare_quote_required"


def test_native_instant_airport_booking_uses_website_cash_dispatch_path(
    client, monkeypatch
):
    from app.transport.models import BookingStatus
    from app.transport.services import booking_service
    from app.transport.services.matching_service import MatchingService

    user = SimpleNamespace(id=9802)
    _prepare_booking_gate(monkeypatch, user)
    service_calls = {}
    matching_calls = []

    class FakeBookingService:
        def create_booking(self, owner_id, payload):
            return {
                "success": True,
                "data": {
                    "booking_id": 772,
                    "booking_reference": "AF360-AIRPORT-9802",
                    "booking_mode": "instant",
                    "pickup_time": "2026-11-12T10:00:00+00:00",
                    "status": "pending_payment",
                },
            }

        def transition_status(self, booking_id, status, **kwargs):
            service_calls.update(
                booking_id=booking_id,
                status=status,
                reason=kwargs.get("reason"),
                initiated_by=kwargs.get("initiated_by"),
                actor=kwargs.get("actor"),
            )

    monkeypatch.setattr(booking_service, "get_booking_service", lambda: FakeBookingService())
    monkeypatch.setattr(
        MatchingService,
        "discover_and_offer",
        lambda booking_id: matching_calls.append(booking_id) or {"offers_created": 1},
    )

    response = client.post(
        "/api/mobile/v1/transport/bookings",
        json=_booking_payload(service_type="airport_departure", booking_mode="instant"),
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 201
    assert response.get_json()["booking_reference"] == "AF360-AIRPORT-9802"
    assert service_calls["booking_id"] == 772
    assert service_calls["status"] == BookingStatus.CONFIRMED
    assert service_calls["reason"] == "cash_confirm"
    assert service_calls["initiated_by"] == "rider"
    assert service_calls["actor"] is user
    assert matching_calls == [772]


def test_native_instant_on_demand_booking_endpoint_rejects_wrong_lifecycle(client, monkeypatch):
    from app.transport.services import booking_service

    user = SimpleNamespace(id=9803)
    _prepare_booking_gate(monkeypatch, user)
    monkeypatch.setattr(
        booking_service,
        "get_booking_service",
        lambda: (_ for _ in ()).throw(AssertionError("Wrong service for instant Quick Ride")),
    )

    response = client.post(
        "/api/mobile/v1/transport/bookings",
        json=_booking_payload(service_type="on_demand", booking_mode="instant"),
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 409
    assert response.get_json()["code"] == "use_ride_request"


def test_native_scheduled_booking_requires_pickup_time(client, monkeypatch):
    user = SimpleNamespace(id=9804)
    _prepare_booking_gate(monkeypatch, user)
    payload = _booking_payload(service_type="on_demand", booking_mode="scheduled")
    payload["pickup_time"] = None

    response = client.post(
        "/api/mobile/v1/transport/bookings",
        json=payload,
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "scheduled_pickup_time_required"

def test_native_booking_tracking_uses_authenticated_bearer_user(client, monkeypatch):
    from flask import jsonify
    from flask_login import current_user
    from app.transport.api import booking_routes

    user = SimpleNamespace(id=9805)
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    class FakeBookingDetailResource:
        def get(self, booking_reference):
            captured["reference"] = booking_reference
            captured["user"] = current_user._get_current_object()
            return jsonify({
                "success": True,
                "data": {
                    "booking": {
                        "booking_reference": booking_reference,
                        "status": "pending_payment",
                    },
                    "driver_display": None,
                },
            }), 200

    monkeypatch.setattr(
        booking_routes,
        "BookingDetailResource",
        FakeBookingDetailResource,
    )

    response = client.get(
        "/api/mobile/v1/transport/bookings/AF360-SCHEDULED-9805",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["booking"]["booking_reference"] == "AF360-SCHEDULED-9805"
    assert captured["reference"] == "AF360-SCHEDULED-9805"
    assert captured["user"] is user

def test_native_activity_combines_request_first_and_booking_first_trips(app, client, monkeypatch):
    from datetime import datetime, timezone
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.transport.services import ride_request_service

    user = SimpleNamespace(id=9806)
    _authenticated_mobile_user(monkeypatch, user)
    request_row = SimpleNamespace(
        id=88,
        public_id="RIDE-REQUEST-9806",
        status="searching",
        created_at=datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc),
    )
    cycle = SimpleNamespace(
        cycle_number=1,
        status="searching",
        terminal_reason=None,
    )
    booking_row = SimpleNamespace(
        user_id=user.id,
        is_deleted=False,
        ride_request_id=None,
        booking_reference="AF360-SCHEDULED-9806",
        status="pending_payment",
        final_price=125000,
        total_amount=125000,
        base_price=125000,
        currency=SimpleNamespace(value="UGX"),
        booking_metadata={"booking_mode": "scheduled"},
        pickup_mode="scheduled",
        service_type=SimpleNamespace(value="airport_departure"),
        assigned_driver_id=None,
        created_at=datetime(2026, 11, 12, 8, 0, tzinfo=timezone.utc),
    )

    class FakeQuery:
        def __init__(self, rows):
            self.rows = rows
            self.first_calls = 0
            self.limit_value = None

        def filter_by(self, **kwargs):
            return self

        def filter(self, *criteria):
            assert criteria
            return self

        def order_by(self, *criteria):
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        def all(self):
            return self.rows

        def first(self):
            self.first_calls += 1
            return self.rows[0] if self.rows else None

    with app.app_context():
        monkeypatch.setattr(RideRequest, "query", FakeQuery([request_row]))
        monkeypatch.setattr(SearchCycle, "query", FakeQuery([cycle]))
        monkeypatch.setattr(Booking, "query", FakeQuery([booking_row]))
    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda _request, _cycle: {
            "request_id": "RIDE-REQUEST-9806",
            "status": "searching",
            "created_at": request_row.created_at.isoformat(),
            "fare_estimate": {"amount": 42.5, "currency": "USD"},
        },
    )

    response = client.get(
        "/api/mobile/v1/activity",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    items = response.get_json()["data"]["items"]
    assert [item["kind"] for item in items] == ["request", "booking"]
    assert items[0]["booking_reference"] == "RIDE-REQUEST-9806"
    assert items[1]["request_id"] == "AF360-SCHEDULED-9806"
    assert items[1]["booking_reference"] == "AF360-SCHEDULED-9806"
    assert items[1]["status"] == "pending_payment"
    assert items[1]["booking_mode"] == "scheduled"
    assert items[1]["service_type"] == "airport_departure"
    assert items[1]["fare_estimate"] == {"amount": 125000.0, "currency": "UGX"}
    assert "booking_id" not in items[1]
