from decimal import Decimal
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


def _seed_matchable_rider_quote_supply(app, latitude=0.3136, longitude=32.5811):
    """Native fare discovery must be tested against actual dispatchable supply."""
    import uuid
    from datetime import datetime, timezone
    from app.extensions import db
    from app.identity.models.user import User
    from app.transport.models import (
        ComplianceStatus,
        DriverProfile,
        DriverVehicleHistory,
        Vehicle,
        VerificationTier,
    )
    from app.transport.services.tracking_service import TrackingService

    with app.app_context():
        suffix = uuid.uuid4().hex[:8]
        user = User(
            username=f"native_supply_{suffix}",
            email=f"native_supply_{suffix}@test.example.com",
            is_active=True,
        )
        user.set_password("TestPassword123!")
        db.session.add(user)
        db.session.flush()
        driver = DriverProfile(
            user_id=user.id,
            driver_code=f"NATIVE-{suffix.upper()}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True,
            is_online=True,
            is_available=True,
            max_passenger_capacity=4,
            vehicle_classes=["comfort"],
            service_types=["on_demand"],
        )
        db.session.add(driver)
        db.session.flush()
        TrackingService.update_location(
            "driver", driver.id,
            {"latitude": latitude, "longitude": longitude},
        )
        vehicle = Vehicle(
            owner_type="driver",
            owner_id=driver.id,
            license_plate=f"UG-NATIVE-{suffix.upper()}",
            make="Toyota",
            model="Corolla",
            year=2022,
            vehicle_type="sedan",
            vehicle_class="comfort",
            passenger_capacity=4,
            luggage_capacity=2,
            status="active",
            is_available=True,
            is_reserved=False,
        )
        db.session.add(vehicle)
        db.session.flush()
        db.session.add(DriverVehicleHistory(
            driver_id=driver.id,
            vehicle_id=vehicle.id,
            assignment_reason="test_native_ride_options",
            started_at=datetime.now(timezone.utc),
            ended_at=None,
        ))
        db.session.commit()


def test_native_ride_options_returns_the_same_geo_road_quote(client, monkeypatch):
    _seed_matchable_rider_quote_supply(client.application)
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
        # My Trips columns: rider_trip_row() reads these for the route line.
        pickup_address="Kampala City",
        dropoff_address="Entebbe Airport",
        pickup_time=datetime(2026, 12, 20, 10, 30, tzinfo=timezone.utc),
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
    # My Trips parity: the same route, pickup moment and money the web panel
    # prints for the same Booking, from one shared projection (rider_trip_row).
    assert items[1]["pickup_location"] == "Kampala City"
    assert items[1]["dropoff_location"] == "Entebbe Airport"
    assert items[1]["pickup_time"] == "2026-12-20T10:30:00+00:00"


def test_native_activity_routes_converted_request_to_booking(app, client, monkeypatch):
    """A converted request IS the Booking the web ride page serves.

    Before this parity fix the app kept opening the request tracker for a trip
    the website shows as /transport/rides/<booking_reference>, so the rider
    landed on a different record with a different section set.
    """
    from datetime import datetime, timezone
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.transport.services import ride_request_service

    user = SimpleNamespace(id=9807)
    _authenticated_mobile_user(monkeypatch, user)
    request_row = SimpleNamespace(
        id=89,
        public_id="RIDE-REQUEST-9807",
        status="converted",
        created_at=datetime(2026, 12, 10, 13, 20, tzinfo=timezone.utc),
    )
    cycle = SimpleNamespace(cycle_number=1, status="converted", terminal_reason=None)
    booking_row = SimpleNamespace(
        id=7701,
        booking_reference="TR2612107VB8QK",
        status=SimpleNamespace(value="completed"),
        service_type=SimpleNamespace(value="on_demand"),
        created_at=datetime(2026, 12, 10, 13, 20, tzinfo=timezone.utc),
        pickup_time=datetime(2026, 12, 10, 13, 20, tzinfo=timezone.utc),
        pickup_address="K & A Glass Mart",
        dropoff_address="20 Kampala Road, Kampala, Uganda",
        final_price=36.72,
        currency=SimpleNamespace(value="USD"),
        driver=SimpleNamespace(driver_code="DRV-1", average_rating=4.5, user=None),
        vehicle=SimpleNamespace(make="Toyota", model="Corolla", license_plate="UGX123A"),
        payment_method="cash",
        payment_status=SimpleNamespace(value="pending"),
        rating=None,
    )

    class FakeFeedQuery:
        """Booking.query serves both the converted lookup and the booking-first list."""

        def __init__(self, first_row, list_rows):
            self.first_row = first_row
            self.list_rows = list_rows

        def filter_by(self, **kwargs):
            return self

        def filter(self, *criteria):
            return self

        def order_by(self, *criteria):
            return self

        def limit(self, value):
            return self

        def all(self):
            return self.list_rows

        def first(self):
            return self.first_row

    with app.app_context():
        # The request pass lists RideRequest rows via .all(); the cycle lookup
        # takes .first(); the Booking double must serve the converted lookup
        # (.first()) while listing nothing in the booking-first pass (.all()),
        # so the converted trip can only come from the request side.
        monkeypatch.setattr(RideRequest, "query", FakeFeedQuery(request_row, [request_row]))
        monkeypatch.setattr(SearchCycle, "query", FakeFeedQuery(cycle, [cycle]))
        monkeypatch.setattr(Booking, "query", FakeFeedQuery(booking_row, []))
    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda _request, _cycle: {
            "request_id": "RIDE-REQUEST-9807",
            "status": "converted",
            "created_at": request_row.created_at.isoformat(),
            "fare_estimate": {"amount": 30.0, "currency": "USD"},
        },
    )

    response = client.get(
        "/api/mobile/v1/activity",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    items = response.get_json()["data"]["items"]
    converted = [item for item in items if item["request_id"] == "RIDE-REQUEST-9807"]
    assert len(converted) == 1
    item = converted[0]
    assert item["kind"] == "booking"
    assert item["booking_reference"] == "TR2612107VB8QK"
    assert item["booking_status"] == "completed"
    assert item["pickup_location"] == "K & A Glass Mart"
    assert item["dropoff_location"] == "20 Kampala Road, Kampala, Uganda"
    assert item["pickup_time"] == "2026-12-10T13:20:00+00:00"
    assert item["service_type"] == "on_demand"
    # A priced booking supersedes the pre-match estimate the request carried.
    assert item["fare_estimate"] == {"amount": 36.72, "currency": "USD"}
    assert item["rated"] is False
    assert "booking_id" not in item
    # The trip appears exactly once: the converted request owns the Booking row.
    assert len([row for row in items if row["booking_reference"] == "TR2612107VB8QK"]) == 1


def test_native_rating_submit_delegates_to_canonical_resource(client, monkeypatch):
    from flask import jsonify, request
    from flask_login import current_user
    from app.transport.api import booking_routes

    user = SimpleNamespace(id=9808)
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    class FakeRiderBookingRatingResource:
        def post(self, booking_reference):
            captured["reference"] = booking_reference
            captured["user"] = current_user._get_current_object()
            captured["json"] = request.get_json(silent=True)
            return jsonify({
                "success": True,
                "data": {
                    "booking_reference": booking_reference,
                    "rating": {"overall_rating": 5, "felt_safe": True},
                    "safety_review_required": False,
                },
            }), 201

    monkeypatch.setattr(
        booking_routes,
        "RiderBookingRatingResource",
        FakeRiderBookingRatingResource,
    )

    response = client.post(
        "/api/mobile/v1/transport/rides/TR2612107VB8QK/rating",
        json={"overall_rating": 5, "felt_safe": True, "review_text": "Safe drive."},
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 201
    assert response.get_json()["data"]["rating"]["overall_rating"] == 5
    assert captured["reference"] == "TR2612107VB8QK"
    assert captured["user"] is user
    assert captured["json"]["felt_safe"] is True


class _EventFirstQuery:
    def __init__(self, row, existing_by_key=None):
        self.row = row
        self.existing_by_key = existing_by_key
        self.filters = None

    def filter_by(self, **kwargs):
        self.filters = kwargs
        return self

    def first(self):
        if self.filters and "group_booking_id" in self.filters:
            return self.existing_by_key
        if self.filters and "registration_ref" in self.filters:
            return self.row
        return None


def _event_purchase_fakes(monkeypatch, request, existing_by_key=None):
    from app.events import native_event_service, services
    from app.events.models import EventRegistration

    event = SimpleNamespace(id=71, public_id="EVT-PUBLIC-71")
    ticket = SimpleNamespace(id=19, price=Decimal("50000"), currency="UGX")
    registration = SimpleNamespace(
        registration_ref="REG-PUBLIC-71",
        ticket_type_id=ticket.id,
        event_id=event.id,
        booked_by_user_id=9801,
        group_booking_id="native-event-purchase-9801-001",
    )
    monkeypatch.setattr(
        native_event_service.NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        native_event_service.NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        native_event_service.NativeEventService,
        "_serialize_registration",
        staticmethod(lambda _registration: {"registration_reference": "REG-PUBLIC-71"}),
    )
    monkeypatch.setattr(
        services.EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_id: None),
    )
    query_override = _EventFirstQuery(
        registration, existing_by_key=existing_by_key
    )
    own_query_descriptor = EventRegistration.__dict__.get("query")
    if own_query_descriptor is None:
        original_query_descriptor = next(
            base.__dict__["query"]
            for base in EventRegistration.__mro__
            if "query" in base.__dict__
        )

    class _StaticQueryDescriptor:
        def __get__(self, instance, owner):
            return query_override

    type.__setattr__(
        EventRegistration, "query", _StaticQueryDescriptor()
    )

    def restore_query_descriptor():
        if own_query_descriptor is None:
            type.__delattr__(EventRegistration, "query")
        else:
            type.__setattr__(
                EventRegistration, "query", own_query_descriptor
            )

    request.addfinalizer(restore_query_descriptor)
    return event, ticket, registration


def test_event_purchase_key_is_closed_after_wallet_refund(monkeypatch):
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService
    from app.wallet.models.transaction import TransactionStatus

    requested = []

    class FakeTransactionRepository:
        def get_by_client_request_id(self, client_request_id):
            requested.append(client_request_id)
            return SimpleNamespace(status=TransactionStatus.COMPLETED)

    class FakeWallet:
        def __init__(self):
            self.tx_repo = FakeTransactionRepository()

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)

    assert EventPaymentService._purchase_was_compensated(
        9801, "TKT-STABLE-PURCHASE-KEY"
    ) is True
    assert requested == [
        "EVT-PAY-REFUND-TKT-STABLE-PURCHASE-KEY-9801"
    ]


def test_event_purchase_key_is_not_closed_without_completed_refund(monkeypatch):
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService

    class FakeTransactionRepository:
        def get_by_client_request_id(self, client_request_id):
            return None

    class FakeWallet:
        def __init__(self):
            self.tx_repo = FakeTransactionRepository()

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)

    assert EventPaymentService._purchase_was_compensated(
        9801, "TKT-STABLE-PURCHASE-KEY"
    ) is False


def test_event_ticket_refund_reuses_idempotent_wallet_credit(monkeypatch):
    from app.audit.comprehensive_audit import AuditService
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService

    deposit_calls = []

    class FakeWallet:
        account_repo = SimpleNamespace(
            get_by_user_id=lambda user_id, currency: SimpleNamespace(id="WALLET-9801")
        )

        def deposit(self, **kwargs):
            deposit_calls.append(kwargs)
            return {"status": "success", "transaction_id": "REFUND-TXN-9801"}

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)
    monkeypatch.setattr(
        AuditService, "financial", staticmethod(lambda **kwargs: None)
    )

    service = EventPaymentService()
    for _ in range(2):
        result = service._refund_payment(
            user_id=9801,
            amount=Decimal("50000"),
            currency="UGX",
            original_payment_ref="WALLET-PAYMENT-9801",
            reason="Registration failed",
            audit_transaction_id="TKT-STABLE-PURCHASE-KEY",
        )
        assert result["success"] is True

    assert len(deposit_calls) == 2
    assert deposit_calls[0]["client_request_id"] == (
        "EVT-PAY-REFUND-TKT-STABLE-PURCHASE-KEY-9801"
    )
    assert deposit_calls[1]["client_request_id"] == deposit_calls[0]["client_request_id"]


def test_event_mobile_money_purchase_debits_wallet_after_provider_deposit(monkeypatch):
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService

    calls = []

    class FakeWallet:
        account_repo = SimpleNamespace(
            get_by_user_id=lambda user_id, currency: SimpleNamespace(id="WALLET-9801")
        )

    class FakeMobileMoneyService:
        def __init__(self, operator, country):
            calls.append(("provider", operator, country))

        def process_deposit(self, user_id, amount, currency, phone, idempotency_key):
            calls.append((
                "deposit",
                user_id,
                amount,
                currency,
                phone,
                idempotency_key,
            ))
            return {
                "success": True,
                "provider_reference": "MM-PROVIDER-9801",
            }

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)
    monkeypatch.setattr(
        payment_service, "MobileMoneyService", FakeMobileMoneyService
    )

    service = EventPaymentService()

    def settle_from_wallet(
        user_id,
        amount,
        currency,
        audit_transaction_id,
        payment_method="wallet",
        payment_provider="afcon360_wallet",
    ):
        calls.append((
            "settle",
            user_id,
            amount,
            currency,
            audit_transaction_id,
            payment_method,
            payment_provider,
        ))
        return {
            "success": True,
            "payment_reference": "WALLET-DEBIT-9801",
            "amount": float(amount),
        }

    monkeypatch.setattr(service, "_process_wallet_payment", settle_from_wallet)
    result = service._process_mobile_money_payment(
        9801,
        Decimal("50000"),
        "UGX",
        "mtn",
        "+256700000001",
        "TKT-STABLE-PURCHASE-KEY",
    )

    assert result["success"] is True
    assert result["payment_reference"] == "WALLET-DEBIT-9801"
    assert result["mobile_money_provider_reference"] == "MM-PROVIDER-9801"
    assert calls == [
        ("provider", "mtn", "UG"),
        (
            "deposit",
            9801,
            Decimal("50000"),
            "UGX",
            "+256700000001",
            "TKT-STABLE-PURCHASE-KEY",
        ),
        (
            "settle",
            9801,
            Decimal("50000"),
            "UGX",
            "TKT-STABLE-PURCHASE-KEY",
            "mobile_money",
            "mtn_UG",
        ),
    ]


def test_mobile_paid_event_wallet_purchase_uses_server_authorised_events_service(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def purchase(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "status": "completed",
            "already_processed": False,
            "registration": {
                "registration_reference": "ER-NATIVE-PAID-9801",
                "ticket_number": "TKT-NATIVE-PAID-9801",
                "status": "confirmed",
                "payment_status": "paid",
            },
        }

    monkeypatch.setattr(NativeEventService, "purchase_paid_ticket", purchase)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "payment_method": "wallet",
            "idempotency_key": "native-event-purchase-9801-001",
            "transaction_pin": "1234",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["event_public_id"] == "EVT-PUBLIC-71"
    assert captured["ticket_token"] == "signed-ticket-token"
    assert captured["payment_method"] == "wallet"
    assert captured["transaction_pin"] == "1234"
    assert captured["idempotency_key"] == "native-event-purchase-9801-001"
    assert response.get_json()["data"]["registration"]["payment_status"] == "paid"
    assert "1234" not in response.get_data(as_text=True)

def test_mobile_paid_event_purchase_rejects_missing_idempotency_key(client, monkeypatch):
    user = SimpleNamespace(id=9802, public_id="USER-PUBLIC-9802")
    _authenticated_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={"ticket_token": "signed-ticket-token", "payment_method": "wallet"},
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "idempotency_key_required"


def test_mobile_paid_event_purchase_rejects_unknown_payment_method(client, monkeypatch):
    user = SimpleNamespace(id=9803, public_id="USER-PUBLIC-9803")
    _authenticated_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "payment_method": "cash",
            "idempotency_key": "native-event-purchase-9803-001",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "unsupported_payment_method"


def test_mobile_destination_suggestions_are_owner_scoped_and_not_cacheable(
    client, monkeypatch
):
    from app.transport.services import destination_suggestion_service

    user = SimpleNamespace(id=9804)
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def suggestions(**kwargs):
        captured.update(kwargs)
        return {
            "success": True,
            "state": "available",
            "suggestions": [{
                "label": "Entebbe Airport",
                "latitude": 0.0464,
                "longitude": 32.4435,
                "reason": "frequent",
                "trip_count": 3,
            }],
            "groups": {"frequent": "available"},
        }

    monkeypatch.setattr(
        destination_suggestion_service,
        "get_destination_suggestions",
        suggestions,
    )
    response = client.get(
        "/api/mobile/v1/transport/destination-suggestions?lat=0.3136&lon=32.5811",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["suggestions"][0]["label"] == "Entebbe Airport"
    assert captured["user_id"] == user.id
    assert captured["anchor"] == {"latitude": 0.3136, "longitude": 32.5811}
    assert response.headers["Cache-Control"] == "private, no-store, max-age=0"
    vary_headers = {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
    }
    assert "authorization" in vary_headers


def test_mobile_destination_suggestions_reject_invalid_coordinate_pair(
    client, monkeypatch
):
    user = SimpleNamespace(id=9805)
    _authenticated_mobile_user(monkeypatch, user)
    from app.transport.services import destination_suggestion_service

    monkeypatch.setattr(
        destination_suggestion_service,
        "get_destination_suggestions",
        lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("Invalid coordinates must be rejected before service access")
        ),
    )
    response = client.get(
        "/api/mobile/v1/transport/destination-suggestions?lat=95&lon=32.5",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "invalid_coordinates"


def test_mobile_paid_event_mobile_money_is_rejected_before_payment_service(client, monkeypatch):
    from app.events.native_event_service import NativeEventService
    from app.events.payment_service import EventPaymentService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticated_mobile_user(monkeypatch, user)

    def must_not_purchase(*args, **kwargs):
        raise AssertionError("Native Events must not initiate Mobile Money collection")

    monkeypatch.setattr(NativeEventService, "purchase_paid_ticket", must_not_purchase)
    monkeypatch.setattr(EventPaymentService, "process_ticket_purchase", must_not_purchase)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "payment_method": "mobile_money",
            "mobile_money_operator": "MTN",
            "mobile_money_phone": "+256700000006",
            "idempotency_key": "native-event-purchase-9801-001",
            "transaction_pin": "1234",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 409
    assert response.get_json()["code"] == "payment_method_unavailable"
    assert "no mobile money collection was started" in response.get_json()["message"].lower()

def test_mobile_paid_event_purchase_retries_reuse_the_same_intent_key(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticated_mobile_user(monkeypatch, user)
    received = []

    def purchase(owner, **kwargs):
        received.append((owner, kwargs["idempotency_key"]))
        return {
            "status": "completed",
            "already_processed": len(received) > 1,
            "registration": {
                "registration_reference": "ER-NATIVE-PAID-RETRY-9801",
                "ticket_number": "TKT-NATIVE-PAID-RETRY-9801",
                "status": "confirmed",
                "payment_status": "paid",
            },
        }

    monkeypatch.setattr(NativeEventService, "purchase_paid_ticket", purchase)
    payload = {
        "ticket_token": "signed-ticket-token",
        "payment_method": "wallet",
        "idempotency_key": "native-event-purchase-9801-same-intent",
        "transaction_pin": "1234",
    }
    headers = {"Authorization": "Bearer native-test-token"}

    first = client.post("/api/mobile/v1/events/EVT-PUBLIC-71/purchase", json=payload, headers=headers)
    second = client.post("/api/mobile/v1/events/EVT-PUBLIC-71/purchase", json=payload, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert received == [
        (user, "native-event-purchase-9801-same-intent"),
        (user, "native-event-purchase-9801-same-intent"),
    ]



def test_mobile_event_payment_readiness_uses_events_service_and_is_not_cacheable(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=9810, public_id="USER-PUBLIC-9810")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def readiness(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "event_public_id": kwargs["event_public_id"],
            "ticket_name": "Gold",
            "amount": "50000",
            "currency": "UGX",
            "payment_methods": [
                {"code": "wallet", "label": "Pamoja Wallet", "status": "ready", "status_message": "Ready"},
                {"code": "mobile_money", "label": "Mobile Money", "status": "unavailable", "status_message": "Not available"},
            ],
        }

    monkeypatch.setattr(NativeEventService, "get_paid_ticket_payment_methods", readiness)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/payment-methods",
        json={"ticket_token": "signed-ticket-token"},
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["event_public_id"] == "EVT-PUBLIC-71"
    assert captured["ticket_token"] == "signed-ticket-token"
    assert "no-store" in response.headers["Cache-Control"]
    assert "Authorization" in response.headers["Vary"]


def test_mobile_event_purchase_status_is_owner_scoped_and_not_cacheable(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=9811, public_id="USER-PUBLIC-9811")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def status(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {"status": "reconciliation_required", "message": "Do not pay again."}

    monkeypatch.setattr(NativeEventService, "get_paid_ticket_purchase_status", status)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase-status",
        json={
            "ticket_token": "signed-ticket-token",
            "idempotency_key": "native-event-purchase-9811-intent",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["idempotency_key"] == "native-event-purchase-9811-intent"
    assert response.get_json()["data"]["status"] == "reconciliation_required"
    assert "no-store" in response.headers["Cache-Control"]


def test_native_event_wallet_purchase_key_rejects_changed_payload_before_debit(monkeypatch):
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService

    existing = SimpleNamespace(
        id="WALLET-TXN-9801",
        user_id=9801,
        amount=Decimal("25000.00"),
        currency="UGX",
        status="completed",
        tx_metadata={
            "purchase_payload_fingerprint": "original-payload-fingerprint",
            "payment_reference": "WALLET-ORIGINAL-9801",
        },
    )
    calls = []

    class FakeWallet:
        account_repo = SimpleNamespace(
            get_by_user_id=lambda _user_id, _currency: SimpleNamespace(id="WALLET-9801")
        )
        tx_repo = SimpleNamespace(
            get_by_client_request_id=lambda request_id: calls.append(("lookup", request_id)) or existing
        )

        def withdraw(self, **kwargs):
            calls.append(("withdraw", kwargs))
            raise AssertionError("Changed payload must be rejected before Wallet debit")

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)
    result = EventPaymentService()._process_wallet_payment(
        user_id=9801,
        amount=Decimal("25000.00"),
        currency="UGX",
        audit_transaction_id="TKT-CHANGED-PAYLOAD",
        wallet_client_request_id="NATIVE-EVENT-STABLE-KEY",
        purchase_payload_fingerprint="different-payload-fingerprint",
    )

    assert result["success"] is False
    assert result["code"] == "idempotency_key_conflict"
    assert calls == [("lookup", "NATIVE-EVENT-STABLE-KEY")]


def test_native_event_wallet_completed_purchase_replay_does_not_debit_again(monkeypatch):
    from app.events import payment_service
    from app.events.payment_service import EventPaymentService

    existing = SimpleNamespace(
        id="WALLET-TXN-9802",
        user_id=9802,
        amount=Decimal("25000.00"),
        currency="UGX",
        status="completed",
        tx_metadata={
            "purchase_payload_fingerprint": "same-payload-fingerprint",
            "payment_reference": "WALLET-COMPLETED-9802",
        },
    )
    calls = []

    class FakeWallet:
        account_repo = SimpleNamespace(
            get_by_user_id=lambda _user_id, _currency: SimpleNamespace(id="WALLET-9802")
        )
        tx_repo = SimpleNamespace(
            get_by_client_request_id=lambda request_id: calls.append(("lookup", request_id)) or existing
        )

        def withdraw(self, **kwargs):
            calls.append(("withdraw", kwargs))
            raise AssertionError("A completed purchase replay must not debit again")

    monkeypatch.setattr(payment_service, "WalletService", FakeWallet)
    result = EventPaymentService()._process_wallet_payment(
        user_id=9802,
        amount=Decimal("25000.00"),
        currency="UGX",
        audit_transaction_id="TKT-COMPLETED-REPLAY",
        wallet_client_request_id="NATIVE-EVENT-COMPLETED-KEY",
        purchase_payload_fingerprint="same-payload-fingerprint",
    )

    assert result["success"] is True
    assert result["already_processed"] is True
    assert result["payment_reference"] == "WALLET-COMPLETED-9802"
    assert calls == [("lookup", "NATIVE-EVENT-COMPLETED-KEY")]
