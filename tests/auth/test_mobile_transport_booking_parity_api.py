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
        ride_request_id=request_row.id,
        is_deleted=False,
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

        def options(self, *options):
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
    cycle = SimpleNamespace(
        ride_request_id=request_row.id,
        is_deleted=False,
        cycle_number=1,
        status="converted",
        terminal_reason=None,
    )
    booking_row = SimpleNamespace(
        id=7701,
        user_id=user.id,
        ride_request_id=89,
        is_deleted=False,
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
        payment_status=SimpleNamespace(value="captured"),
        booking_metadata={
            "wallet_invoice_id": "wallet-invoice-native-test",
            "wallet_invoice_status": "cash_received",
            "completed_by_driver_profile_id": "902",
            "cash_receipt": {
                "receipt_type": "transport_driver_cash_receipt",
                "receipt_number": "TRC-" + "C" * 32,
                "receipt_issued_at": "2026-12-10T13:30:00+00:00",
                "booking_reference": "TR2612107VB8QK",
                "confirmed_by_driver_profile_id": 902,
                "confirmed_by_driver_code": "DRV-1",
                "confirmed_at": "2026-12-10T13:30:00+00:00",
                "amount": "36.72",
                "currency": "USD",
                "wallet_invoice_id": "wallet-invoice-native-test",
                "collection_channel": "direct_cash_to_driver",
                "collected_by": "driver",
                "driver_user_id": 501,
            },
        },
        rating=None,
    )

    class FakeFeedQuery:
        """Serve the request, cycle, linked Booking and Booking-first bulk reads."""

        def __init__(self, first_row, list_rows):
            self.first_row = first_row
            self.list_rows = list_rows
            self.filter_by_values = {}

        def filter_by(self, **kwargs):
            self.filter_by_values = kwargs
            return self

        def filter(self, *criteria):
            return self

        def options(self, *options):
            return self

        def order_by(self, *criteria):
            return self

        def limit(self, value):
            return self

        def all(self):
            if "ride_request_id" in self.filter_by_values:
                return self.list_rows
            if getattr(self.first_row, "ride_request_id", None) is not None:
                return [self.first_row]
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
    assert item["cash_receipt"]["receipt_number"] == "TRC-" + "C" * 32
    assert item["cash_receipt"]["booking_reference"] == "TR2612107VB8QK"
    assert item["cash_receipt"]["paid_to"] == "driver"
    assert "wallet_invoice_id" not in item["cash_receipt"]
    assert "driver_user_id" not in item["cash_receipt"]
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

def _fake_events_wallet_invoice_purchase(already_processed=False):
    return {
        "purchase_reference": "EVP-NATIVE-9801",
        "wallet_invoice_id": "wallet-invoice-9801",
        "event_public_id": "EVT-PUBLIC-71",
        "event_name": "Native Event 71",
        "checkout_url": "/wallet/marketplace/invoices/wallet-invoice-9801/checkout",
        "amount": "50000.00",
        "currency": "UGX",
        "payment_status": "pending",
        "booker_already_registered": False,
        "registrations": [{
            "registration_reference": "REG-PUBLIC-71",
            "ticket_number": "TKT-PUBLIC-71",
            "attendee_name": "Native User",
            "status": "pending_payment",
            "payment_status": "pending",
        }],
        "already_processed": already_processed,
    }


def test_mobile_paid_event_purchase_creates_wallet_invoice_without_collecting_payment(
    client, monkeypatch, request
):
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticated_mobile_user(monkeypatch, user)
    event, ticket, _registration = _event_purchase_fakes(monkeypatch, request)
    captured = {}

    def create(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return _fake_events_wallet_invoice_purchase()

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "create_paid_purchase",
        staticmethod(create),
    )
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "idempotency_key": "native-event-purchase-9801-001",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 202, response.get_data(as_text=True)
    body = response.get_json()["data"]
    assert body["purchase_reference"] == "EVP-NATIVE-9801"
    assert body["wallet_invoice_id"] == "wallet-invoice-9801"
    assert body["payment_owner"] == "wallet"
    assert body["status"] == "pending_payment"
    assert body["wallet_pay_endpoint"].endswith("/wallet-invoice-9801/pay")
    assert body["events_confirmation_endpoint"].endswith("/EVP-NATIVE-9801/confirm")
    assert body["registrations"][0]["status"] == "pending_payment"
    assert "qr_code" not in body["registrations"][0]
    assert captured["owner"] is user
    assert captured["event_public_id"] == event.public_id
    assert captured["ticket_type_id"] == ticket.id
    assert captured["request_key"] == "native-event-purchase-9801-001"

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


def test_mobile_paid_event_purchase_rejects_payment_method_outside_wallet(client, monkeypatch):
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
    assert response.get_json()["code"] == "wallet_owns_payment_authorization"

def test_mobile_paid_event_purchase_rejects_provider_details_outside_wallet(client, monkeypatch):
    user = SimpleNamespace(id=9804, public_id="USER-PUBLIC-9804")
    _authenticated_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "payment_method": "mobile_money",
            "mobile_money_operator": "MTN",
            "mobile_money_phone": "+256700000006",
            "idempotency_key": "native-event-purchase-9804-001",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "wallet_owns_payment_authorization"

def test_mobile_paid_event_purchase_retry_reuses_existing_wallet_invoice(
    client, monkeypatch, request
):
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticated_mobile_user(monkeypatch, user)
    event, ticket, _registration = _event_purchase_fakes(monkeypatch, request)
    captured = {}

    def replay(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return _fake_events_wallet_invoice_purchase(already_processed=True)

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "create_paid_purchase",
        staticmethod(replay),
    )
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "idempotency_key": "native-event-purchase-9801-001",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    body = response.get_json()["data"]
    assert body["already_processed"] is True
    assert body["wallet_invoice_id"] == "wallet-invoice-9801"
    assert captured["owner"] is user
    assert captured["event_public_id"] == event.public_id
    assert captured["ticket_type_id"] == ticket.id
    assert captured["request_key"] == "native-event-purchase-9801-001"


def test_native_activity_cursor_paginates_merged_sources_without_duplicates(
    app, client, monkeypatch
):
    from datetime import datetime, timezone
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.transport.services import ride_request_service

    user = SimpleNamespace(id=9810)
    _authenticated_mobile_user(monkeypatch, user)

    def request_row(row_id, public_id, created_at):
        return SimpleNamespace(
            id=row_id,
            user_id=user.id,
            is_deleted=False,
            public_id=public_id,
            status="searching",
            created_at=created_at,
        )

    def cycle_row(request_id):
        return SimpleNamespace(
            ride_request_id=request_id,
            is_deleted=False,
            cycle_number=1,
            terminal_reason=None,
        )

    def booking_row(reference, created_at):
        return SimpleNamespace(
            user_id=user.id,
            ride_request_id=None,
            is_deleted=False,
            booking_reference=reference,
            status="confirmed",
            service_type=SimpleNamespace(value="airport_departure"),
            created_at=created_at,
            pickup_time=created_at,
            pickup_address="Kampala City",
            dropoff_address="Entebbe Airport",
            final_price=125000,
            total_amount=125000,
            base_price=125000,
            currency=SimpleNamespace(value="UGX"),
            pickup_mode="scheduled",
            booking_metadata={"booking_mode": "scheduled"},
            assigned_driver_id=None,
            rating=None,
        )

    class FakeQuery:
        def __init__(self, rows):
            self.rows = list(rows)
            self.limit_value = None
            self.filter_by_values = {}

        def filter_by(self, **kwargs):
            self.filter_by_values = kwargs
            return self

        def filter(self, *criteria):
            return self

        def options(self, *options):
            return self

        def order_by(self, *criteria):
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        def all(self):
            return self.rows[:self.limit_value] if self.limit_value else self.rows

    def install_page_queries(requests, bookings):
        with app.app_context():
            monkeypatch.setattr(RideRequest, "query", FakeQuery(requests))
            monkeypatch.setattr(
                SearchCycle,
                "query",
                FakeQuery([cycle_row(row.id) for row in requests]),
            )
            monkeypatch.setattr(Booking, "query", FakeQuery(bookings))

    first_request = request_row(
        98101, "REQUEST-9810-01", datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    )
    second_request = request_row(
        98102, "REQUEST-9810-02", datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)
    )
    first_booking = booking_row(
        "TR261229A", datetime(2026, 12, 29, 9, 30, tzinfo=timezone.utc)
    )
    second_booking = booking_row(
        "TR261229B", datetime(2026, 12, 29, 8, 30, tzinfo=timezone.utc)
    )

    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda request_row, cycle: {
            "request_id": request_row.public_id,
            "status": request_row.status,
            "created_at": request_row.created_at.isoformat(),
            "fare_estimate": {"amount": 45, "currency": "UGX"},
        },
    )

    install_page_queries(
        [first_request, second_request],
        [first_booking, second_booking],
    )
    first_response = client.get(
        "/api/mobile/v1/activity?limit=2",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert first_response.status_code == 200
    first_payload = first_response.get_json()["data"]
    first_refs = [item["booking_reference"] for item in first_payload["items"]]
    assert first_refs == ["REQUEST-9810-01", "TR261229A"]
    assert first_payload["pagination"]["limit"] == 2
    assert first_payload["pagination"]["has_more"] is True
    next_cursor = first_payload["pagination"]["next_cursor"]
    assert isinstance(next_cursor, str) and next_cursor
    assert first_response.headers["Cache-Control"] == "private, no-store, max-age=0"
    vary_headers = {
        value.strip().lower()
        for value in first_response.headers.get("Vary", "").split(",")
    }
    assert "authorization" in vary_headers

    # The next request supplies only rows strictly older than the previous
    # merged boundary, as the database keyset predicates require.
    install_page_queries(
        [second_request],
        [second_booking],
    )
    second_response = client.get(
        "/api/mobile/v1/activity?limit=2&cursor=" + next_cursor,
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert second_response.status_code == 200
    second_payload = second_response.get_json()["data"]
    second_refs = [item["booking_reference"] for item in second_payload["items"]]
    assert second_refs == ["REQUEST-9810-02", "TR261229B"]
    assert second_payload["pagination"]["has_more"] is False
    assert second_payload["pagination"]["next_cursor"] is None
    assert len(set(first_refs + second_refs)) == 4

    # A correctly signed cursor is still bound to the account that requested it.
    _authenticated_mobile_user(monkeypatch, SimpleNamespace(id=9811))
    foreign_response = client.get(
        "/api/mobile/v1/activity?limit=2&cursor=" + next_cursor,
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert foreign_response.status_code == 400
    assert foreign_response.get_json()["code"] == "pagination_cursor_invalid"


@pytest.mark.parametrize("limit", ["0", "-1", "51", "not-a-number"])
def test_native_activity_rejects_invalid_page_limits(client, monkeypatch, limit):
    _authenticated_mobile_user(monkeypatch, SimpleNamespace(id=9812))
    response = client.get(
        f"/api/mobile/v1/activity?limit={limit}",
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert response.status_code == 400
    assert response.get_json()["code"] == "pagination_invalid"


def test_native_activity_cursor_keeps_equal_timestamp_rows_on_next_page(
    app, client, monkeypatch
):
    from datetime import datetime, timezone
    from app.transport.models import Booking, RideRequest, SearchCycle
    from app.transport.services import ride_request_service

    user = SimpleNamespace(id=9820)
    _authenticated_mobile_user(monkeypatch, user)
    same_time = datetime(2026, 12, 29, 11, 0, tzinfo=timezone.utc)
    request_row = SimpleNamespace(
        id=98201,
        user_id=user.id,
        is_deleted=False,
        public_id="REQUEST-9820",
        status="searching",
        created_at=same_time,
    )
    cycle = SimpleNamespace(
        ride_request_id=request_row.id,
        is_deleted=False,
        cycle_number=1,
        terminal_reason=None,
    )
    booking = SimpleNamespace(
        user_id=user.id,
        ride_request_id=None,
        is_deleted=False,
        booking_reference="TR261229SAME",
        status="confirmed",
        service_type=SimpleNamespace(value="airport_departure"),
        created_at=same_time,
        pickup_time=same_time,
        pickup_address="Kampala City",
        dropoff_address="Entebbe Airport",
        final_price=125000,
        total_amount=125000,
        base_price=125000,
        currency=SimpleNamespace(value="UGX"),
        pickup_mode="scheduled",
        booking_metadata={"booking_mode": "scheduled"},
        assigned_driver_id=None,
        rating=None,
    )

    class FakeQuery:
        def __init__(self, rows):
            self.rows = list(rows)
            self.limit_value = None

        def filter_by(self, **kwargs):
            return self

        def filter(self, *criteria):
            return self

        def options(self, *options):
            return self

        def order_by(self, *criteria):
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        def all(self):
            return self.rows[:self.limit_value] if self.limit_value else self.rows

    def install(requests, bookings, cycles):
        with app.app_context():
            monkeypatch.setattr(RideRequest, "query", FakeQuery(requests))
            monkeypatch.setattr(Booking, "query", FakeQuery(bookings))
            monkeypatch.setattr(SearchCycle, "query", FakeQuery(cycles))

    monkeypatch.setattr(
        ride_request_service,
        "serialize_request",
        lambda row, current_cycle: {
            "request_id": row.public_id,
            "status": row.status,
            "created_at": row.created_at.isoformat(),
        },
    )

    install([request_row], [booking], [cycle])
    first = client.get(
        "/api/mobile/v1/activity?limit=1",
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert first.status_code == 200
    first_data = first.get_json()["data"]
    assert first_data["items"][0]["booking_reference"] == "REQUEST-9820"
    assert first_data["pagination"]["has_more"] is True

    # With equal timestamps, the deterministic feed order puts request rows
    # before booking-first rows. The booking must remain eligible after the
    # request cursor rather than being skipped at the timestamp boundary.
    install([], [booking], [])
    second = client.get(
        "/api/mobile/v1/activity?limit=1&cursor="
        + first_data["pagination"]["next_cursor"],
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert second.status_code == 200
    second_data = second.get_json()["data"]
    assert second_data["items"][0]["booking_reference"] == "TR261229SAME"
    assert second_data["pagination"]["has_more"] is False
