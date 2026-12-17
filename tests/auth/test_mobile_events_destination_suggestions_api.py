"""Native paid-event purchase and rider destination-suggestion contracts."""

from decimal import Decimal
from types import SimpleNamespace


def _authenticate_mobile_user(monkeypatch, user):
    from app.auth import mobile_api

    monkeypatch.setattr(
        mobile_api,
        "require_mobile_context",
        lambda expected_client=None: ({"user": user}, None),
    )


class _FirstQuery:
    def __init__(self, row):
        self.row = row
        self.filters = None

    def filter_by(self, **kwargs):
        self.filters = kwargs
        return self

    def first(self):
        return self.row


def _event_purchase_fakes(monkeypatch, user):
    from app.events import native_event_service, payment_service, services
    from app.events.models import EventRegistration

    event = SimpleNamespace(id=71, public_id="EVT-PUBLIC-71")
    ticket = SimpleNamespace(id=19, price=Decimal("50000"), currency="UGX")
    registration = SimpleNamespace(registration_ref="REG-PUBLIC-71")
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
        staticmethod(lambda _registration: {"registration_ref": "REG-PUBLIC-71"}),
    )
    monkeypatch.setattr(
        services.EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_id: None),
    )
    monkeypatch.setattr(
        EventRegistration,
        "query",
        _FirstQuery(registration),
        raising=False,
    )
    return event, ticket, registration


def test_mobile_paid_event_wallet_purchase_uses_event_payment_service(
    client, monkeypatch
):
    from app.auth import mobile_api
    from app.events.payment_service import EventPaymentService

    user = SimpleNamespace(id=9801, public_id="USER-PUBLIC-9801")
    _authenticate_mobile_user(monkeypatch, user)
    event, ticket, _registration = _event_purchase_fakes(monkeypatch, user)
    captured = {}

    def purchase(self, **kwargs):
        captured.update(kwargs)
        return {
            "success": True,
            "registrations": [{"registration_ref": "REG-PUBLIC-71"}],
        }

    monkeypatch.setattr(EventPaymentService, "process_ticket_purchase", purchase)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={
            "ticket_token": "signed-ticket-token",
            "payment_method": "wallet",
            "idempotency_key": "native-event-purchase-9801-001",
        },
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 201, response.get_data(as_text=True)
    body = response.get_json()
    assert body["success"] is True
    assert body["data"]["registration_ref"] == "REG-PUBLIC-71"
    assert captured["user_id"] == user.id
    assert captured["event_id"] == event.id
    assert captured["ticket_type_id"] == ticket.id
    assert captured["quantity"] == 1
    assert captured["payment_method"] == "wallet"
    assert captured["group_booking_id"] == "native-event-purchase-9801-001"


def test_mobile_paid_event_purchase_rejects_missing_idempotency_key(client, monkeypatch):
    from app.auth import mobile_api

    user = SimpleNamespace(id=9802, public_id="USER-PUBLIC-9802")
    _authenticate_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/EVT-PUBLIC-71/purchase",
        json={"ticket_token": "signed-ticket-token", "payment_method": "wallet"},
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "idempotency_key_required"


def test_mobile_paid_event_purchase_rejects_unknown_payment_method(client, monkeypatch):
    user = SimpleNamespace(id=9803, public_id="USER-PUBLIC-9803")
    _authenticate_mobile_user(monkeypatch, user)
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
    from app.auth import mobile_api
    from app.transport.services import destination_suggestion_service

    user = SimpleNamespace(id=9804)
    _authenticate_mobile_user(monkeypatch, user)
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
    assert response.headers["Vary"] == "Authorization"


def test_mobile_destination_suggestions_reject_invalid_coordinate_pair(
    client, monkeypatch
):
    user = SimpleNamespace(id=9805)
    _authenticate_mobile_user(monkeypatch, user)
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
