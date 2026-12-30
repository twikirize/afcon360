from types import SimpleNamespace

import pytest


def _authenticated_mobile_user(monkeypatch, user):
    from app.auth import mobile_api

    monkeypatch.setattr(
        mobile_api,
        "require_mobile_context",
        lambda expected_client=None: ({"user": user}, None),
    )


def test_native_accommodation_property_search_uses_bearer_user(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=801, public_id="native-accom-user-801")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_list(**kwargs):
        captured.update(kwargs)
        return {"items": [{"public_id": "property-public-1", "title": "Kampala Stay"}], "limit": 10, "offset": 0, "has_more": False}

    monkeypatch.setattr(NativeAccommodationService, "list_properties", fake_list)
    response = client.get(
        "/api/mobile/v1/accommodation/properties?q=Kampala&city=Kampala&limit=10",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["items"][0]["public_id"] == "property-public-1"
    assert captured["query"] == "Kampala"
    assert captured["city"] == "Kampala"
    assert captured["limit"] == 10


def test_native_accommodation_quote_is_bound_to_authenticated_user(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=802, public_id="native-accom-user-802")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_quote(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "quote_id": "quote-802",
            "quote_token": "signed-quote-802",
            "total": "250000.00",
            "currency": "UGX",
            "wallet_payment_available": True,
        }

    monkeypatch.setattr(NativeAccommodationService, "quote_booking", fake_quote)
    response = client.post(
        "/api/mobile/v1/accommodation/quotes",
        json={
            "property_public_id": "property-public-1",
            "check_in": "2026-12-10",
            "check_out": "2026-12-12",
            "num_guests": 2,
            "rooms_requested": 1,
            "room_type_token": "signed-room-choice-123",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["quote_token"] == "signed-quote-802"
    assert captured["owner"] is user
    assert captured["property_public_id"] == "property-public-1"
    assert captured["room_type_token"] == "signed-room-choice-123"


def test_native_accommodation_booking_requires_pin_and_uses_server_quote(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=803, public_id="native-accom-user-803")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_confirm(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "booking_reference": "ACCOM-NATIVE-803",
            "status": "confirmed",
            "payment_status": "paid",
            "amount": "250000.00",
            "currency": "UGX",
        }

    monkeypatch.setattr(NativeAccommodationService, "confirm_wallet_booking", fake_confirm)

    missing_pin = client.post(
        "/api/mobile/v1/accommodation/bookings",
        json={"quote_token": "signed-quote-803"},
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert missing_pin.status_code == 400

    response = client.post(
        "/api/mobile/v1/accommodation/bookings",
        json={"quote_token": "signed-quote-803", "pin": "1234", "special_requests": "Late arrival"},
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert response.status_code == 201
    assert response.get_json()["data"]["booking_reference"] == "ACCOM-NATIVE-803"
    assert captured["owner"] is user
    assert captured["quote_token"] == "signed-quote-803"
    assert captured["pin"] == "1234"
    assert captured["special_requests"] == "Late arrival"


def test_native_accommodation_booking_history_is_scoped_to_bearer_user(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=804, public_id="native-accom-user-804")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_list(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {"items": [{"booking_reference": "ACCOM-804"}], "limit": 5, "offset": 10, "total": 16, "has_more": True}

    monkeypatch.setattr(NativeAccommodationService, "list_bookings", fake_list)
    response = client.get(
        "/api/mobile/v1/accommodation/bookings?limit=5&offset=10",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["items"][0]["booking_reference"] == "ACCOM-804"
    assert captured["owner"] is user
    assert captured["limit"] == 5
    assert captured["offset"] == 10
    assert response.get_json()["data"]["total"] == 16
    assert response.get_json()["data"]["has_more"] is True


def test_native_accommodation_cancel_requires_idempotency_key(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=805, public_id="native-accom-user-805")
    _authenticated_mobile_user(monkeypatch, user)
    called = {}

    def fake_cancel(owner, reference, **kwargs):
        called.update(owner=owner, reference=reference, **kwargs)
        return {
            "booking": {"booking_reference": reference, "status": "cancelled"},
            "cancellation_message": "Booking cancelled.",
            "refund": None,
        }

    monkeypatch.setattr(NativeAccommodationService, "cancel_booking", fake_cancel)
    missing_key = client.post(
        "/api/mobile/v1/accommodation/bookings/ACCOM-805/cancel",
        json={"reason": "Plans changed"},
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert missing_key.status_code == 400

    response = client.post(
        "/api/mobile/v1/accommodation/bookings/ACCOM-805/cancel",
        json={"reason": "Plans changed"},
        headers={
            "Authorization": "Bearer native-test-token",
            "Idempotency-Key": "accom-cancel-805-0001",
        },
    )
    assert response.status_code == 200
    assert response.get_json()["data"]["booking"]["status"] == "cancelled"
    assert called["owner"] is user
    assert called["reference"] == "ACCOM-805"
    assert called["idempotency_key"] == "accom-cancel-805-0001"


def test_native_accommodation_errors_use_safe_api_contract(client, monkeypatch):
    from app.accommodation.services.native_booking_service import (
        NativeAccommodationError,
        NativeAccommodationService,
    )

    user = SimpleNamespace(id=806, public_id="native-accom-user-806")
    _authenticated_mobile_user(monkeypatch, user)

    def fail(*args, **kwargs):
        raise NativeAccommodationError("property_unavailable", "This property cannot be booked.", 404)

    monkeypatch.setattr(NativeAccommodationService, "get_property", fail)
    response = client.get(
        "/api/mobile/v1/accommodation/properties/not-a-public-property",
        headers={"Authorization": "Bearer native-test-token"},
    )
    assert response.status_code == 404
    assert response.get_json()["code"] == "property_unavailable"
    assert "id" not in response.get_json()

def test_native_accommodation_search_forwards_full_pwa_filter_contract(client, monkeypatch):
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    captured = {}

    def fake_list(**kwargs):
        captured.update(kwargs)
        return {"items": [], "limit": kwargs["limit"], "offset": kwargs["offset"], "has_more": False}

    monkeypatch.setattr(NativeAccommodationService, "list_properties", fake_list)
    response = client.get(
        "/api/mobile/v1/accommodation/properties"
        "?q=Kampala&city=Kampala&country=UG&property_type=hotel"
        "&listing_type=entire_place&min_price=100&max_price=900"
        "&min_rating=4&sort_by=price_asc&check_in=2026-12-22"
        "&check_out=2026-12-25&num_guests=4&rooms_requested=2"
        "&amenity=wifi&amenity=pool&limit=15&offset=30"
    )

    assert response.status_code == 200
    assert captured["property_type"] == "hotel"
    assert captured["listing_type"] == "entire_place"
    assert captured["min_price"] == "100"
    assert captured["max_price"] == "900"
    assert captured["min_rating"] == "4"
    assert captured["sort_by"] == "price_asc"
    assert captured["check_in"] == "2026-12-22"
    assert captured["check_out"] == "2026-12-25"
    assert captured["num_guests"] == 4
    assert captured["rooms_requested"] == 2
    assert captured["amenities"] == ["wifi", "pool"]
    assert captured["limit"] == 15
    assert captured["offset"] == 30


def test_native_accommodation_destination_suggestions_return_safe_items(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    captured = {}
    def fake_destinations(**kwargs):
        captured.update(kwargs)
        return {"items": [{"city": "Kampala", "country": "UG", "label": "Kampala, UG", "property_count": 4}], "limit": 5}

    monkeypatch.setattr(MobileAccommodationGuestService, "list_destinations", fake_destinations)
    response = client.get("/api/mobile/v1/accommodation/destinations?q=Kamp&limit=5")

    assert response.status_code == 200
    assert response.get_json()["data"]["items"][0]["city"] == "Kampala"
    assert captured == {"query": "Kamp", "limit": 5}
    assert "id" not in response.get_json()["data"]["items"][0]


def test_native_accommodation_availability_uses_server_dates_and_counts(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    captured = {}
    def fake_availability(public_id, **kwargs):
        captured.update(property_public_id=public_id, **kwargs)
        return {"property_public_id": public_id, "available": True, "room_types": []}

    monkeypatch.setattr(MobileAccommodationGuestService, "get_availability", fake_availability)
    response = client.get(
        "/api/mobile/v1/accommodation/properties/property-public-12/availability"
        "?check_in=2026-12-22&check_out=2026-12-25&num_guests=3&rooms_requested=2"
    )

    assert response.status_code == 200
    assert captured == {
        "property_public_id": "property-public-12",
        "check_in": "2026-12-22",
        "check_out": "2026-12-25",
        "num_guests": 3,
        "rooms_requested": 2,
    }


def test_native_accommodation_payment_options_require_user_bearer(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    user = SimpleNamespace(id=807, public_id="native-accom-user-807")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}
    def fake_options(public_id, **kwargs):
        captured.update(user=user, property_public_id=public_id, **kwargs)
        return {"property_public_id": public_id, "payment_methods": [], "allowed_timings": ["pay_now"]}

    monkeypatch.setattr(MobileAccommodationGuestService, "get_payment_options", fake_options)
    response = client.get(
        "/api/mobile/v1/accommodation/properties/property-public-13/payment-options?amount=250000",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["user"] is user
    assert captured["property_public_id"] == "property-public-13"
    assert captured["amount"] == "250000"


def test_native_accommodation_dashboard_is_bound_to_bearer_user(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    user = SimpleNamespace(id=808, public_id="native-accom-user-808")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}
    def fake_dashboard(owner):
        captured["owner"] = owner
        return {"stats": {"upcoming_count": 1}, "upcoming": []}

    monkeypatch.setattr(MobileAccommodationGuestService, "get_dashboard", fake_dashboard)
    response = client.get(
        "/api/mobile/v1/accommodation/dashboard",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert response.get_json()["data"]["stats"]["upcoming_count"] == 1


def test_native_accommodation_guest_amendment_uses_public_booking_reference(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    user = SimpleNamespace(id=809, public_id="native-accom-user-809")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}
    def fake_amendment(owner, reference, data):
        captured.update(owner=owner, reference=reference, data=data)
        return {"booking_reference": reference, "status": "pending"}

    monkeypatch.setattr(MobileAccommodationGuestService, "create_amendment", fake_amendment)
    response = client.post(
        "/api/mobile/v1/accommodation/bookings/ACC-202612190001-ABCD/amendments",
        json={"amendment_type": "dates", "requested_check_in": "2026-12-28", "requested_check_out": "2026-12-30"},
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 201
    assert captured["owner"] is user
    assert captured["reference"] == "ACC-202612190001-ABCD"
    assert captured["data"]["amendment_type"] == "dates"


def test_native_accommodation_checkin_uses_existing_state_machine_adapter(client, monkeypatch):
    from app.accommodation.services.mobile_guest_service import MobileAccommodationGuestService

    user = SimpleNamespace(id=810, public_id="native-accom-user-810")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}
    def fake_transition(owner, reference, **kwargs):
        captured.update(owner=owner, reference=reference, **kwargs)
        return {"booking_reference": reference, "status": "checked_in"}

    monkeypatch.setattr(MobileAccommodationGuestService, "transition_stay", fake_transition)
    response = client.post(
        "/api/mobile/v1/accommodation/bookings/ACC-810/check-in",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["reference"] == "ACC-810"
    assert captured["action"] == "check_in"



def test_native_accommodation_booking_history_service_returns_participant_scoped_total(
    monkeypatch,
):
    from app.accommodation.models.booking import AccommodationBooking
    from app.accommodation.services.booking_service import BookingService
    from app.accommodation.services.native_booking_service import NativeAccommodationService

    user = SimpleNamespace(id=919)
    rows = [SimpleNamespace(booking_reference="ACCOM-919-A")]

    class CountQuery:
        def __init__(self):
            self.criteria = []

        def filter(self, *criteria):
            self.criteria.extend(criteria)
            return self

        def count(self):
            return 9

    query = CountQuery()
    monkeypatch.setattr(AccommodationBooking, "query", query)
    monkeypatch.setattr(BookingService, "get_user_bookings", staticmethod(
        lambda user_id, limit, offset: rows
    ))
    monkeypatch.setattr(
        NativeAccommodationService,
        "_serialize_booking",
        staticmethod(lambda row: {"booking_reference": row.booking_reference}),
    )

    result = NativeAccommodationService.list_bookings(user, limit=2, offset=4)

    assert result["total"] == 9
    assert result["limit"] == 2
    assert result["offset"] == 4
    assert result["has_more"] is False
    assert result["items"] == [{"booking_reference": "ACCOM-919-A"}]
    assert len(query.criteria) == 2
