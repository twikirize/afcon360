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

def test_native_events_list_is_bearer_authenticated_and_server_filtered(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=901, public_id="native-event-user-901")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_list(**kwargs):
        captured.update(kwargs)
        return {"items": [{"public_id": "event-public-1", "name": "AFCON Fan Fest"}], "limit": 10, "offset": 0, "has_more": False}

    monkeypatch.setattr(NativeEventService, "list_events", fake_list)
    response = client.get(
        "/api/mobile/v1/events?q=AFCON&city=Kampala&category=sports&limit=10",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["items"][0]["public_id"] == "event-public-1"
    assert captured["query"] == "AFCON"
    assert captured["city"] == "Kampala"
    assert captured["category"] == "sports"
    assert captured["limit"] == 10

def test_native_event_detail_uses_public_id_and_returns_ticket_availability(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=902, public_id="native-event-user-902")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_detail(public_id):
        captured["public_id"] = public_id
        return {
            "public_id": public_id,
            "name": "AFCON Fan Fest",
            "ticket_availability": [{"ticket_token": "signed-choice", "name": "Free Entry", "price": "0.00", "is_available_now": True}],
        }

    monkeypatch.setattr(NativeEventService, "get_event", fake_detail)
    response = client.get(
        "/api/mobile/v1/events/event-public-902",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert captured["public_id"] == "event-public-902"
    assert response.get_json()["data"]["ticket_availability"][0]["ticket_token"] == "signed-choice"

def test_native_free_ticket_registration_uses_bearer_user_and_signed_ticket(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=903, public_id="native-event-user-903")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_register(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "registration_reference": "ER-AFCONFEST-0000903",
            "ticket_number": "TKT-AFCONFEST-0000903",
            "status": "confirmed",
            "payment_status": "free",
        }

    monkeypatch.setattr(NativeEventService, "register_free_ticket", fake_register)
    response = client.post(
        "/api/mobile/v1/events/event-public-903/registrations",
        json={"ticket_token": "signed-free-ticket-903"},
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 201
    assert captured["owner"] is user
    assert captured["event_public_id"] == "event-public-903"
    assert captured["ticket_token"] == "signed-free-ticket-903"
    assert response.get_json()["data"]["payment_status"] == "free"
    assert "qr_code" not in response.get_json()["data"]

def test_native_event_registration_rejects_missing_ticket_selection(client, monkeypatch):
    user = SimpleNamespace(id=904, public_id="native-event-user-904")
    _authenticated_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/event-public-904/registrations",
        json={},
        headers={"Authorization": "Bearer native-events-test-token"},
    )
    assert response.status_code == 400
    assert response.get_json()["code"] == "ticket_selection_required"

def test_native_event_paid_ticket_is_not_misrepresented_as_purchased(client, monkeypatch):
    from app.events.native_event_service import NativeEventError, NativeEventService

    user = SimpleNamespace(id=905, public_id="native-event-user-905")
    _authenticated_mobile_user(monkeypatch, user)

    def reject_paid(*args, **kwargs):
        raise NativeEventError(
            "paid_ticket_checkout_unavailable",
            "Native paid-ticket checkout is being completed; no Wallet debit has been made.",
            409,
        )

    monkeypatch.setattr(NativeEventService, "register_free_ticket", reject_paid)
    response = client.post(
        "/api/mobile/v1/events/event-public-905/registrations",
        json={"ticket_token": "signed-paid-ticket-905"},
        headers={"Authorization": "Bearer native-events-test-token"},
    )
    assert response.status_code == 409
    assert response.get_json()["code"] == "paid_ticket_checkout_unavailable"
    assert "no Wallet debit has been made" in response.get_json()["message"]

def test_native_event_ticket_history_is_scoped_to_bearer_user(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=906, public_id="native-event-user-906")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_list(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {"items": [{"registration_reference": "ER-EVENT-906"}], "limit": 5, "offset": 10, "total": 16, "has_more": True}

    monkeypatch.setattr(NativeEventService, "list_registrations", fake_list)
    response = client.get(
        "/api/mobile/v1/events/registrations?limit=5&offset=10",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["items"][0]["registration_reference"] == "ER-EVENT-906"
    assert captured["owner"] is user
    assert captured["limit"] == 5
    assert captured["offset"] == 10
    assert response.get_json()["data"]["total"] == 16
    assert response.get_json()["data"]["has_more"] is True
    assert "no-store" in response.headers["Cache-Control"]
    assert "authorization" in {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
    }

def test_native_event_ticket_detail_is_private_and_not_cacheable(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=916, public_id="native-event-user-916")
    _authenticated_mobile_user(monkeypatch, user)
    monkeypatch.setattr(
        NativeEventService,
        "get_registration",
        lambda _owner, reference: {"registration_reference": reference, "status": "confirmed"},
    )

    response = client.get(
        "/api/mobile/v1/events/registrations/ER-PRIVATE-916",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    assert "authorization" in {
        value.strip().lower()
        for value in response.headers.get("Vary", "").split(",")
    }

def test_native_event_ticket_detail_hides_other_users_registrations(client, monkeypatch):
    from app.events.native_event_service import NativeEventError, NativeEventService

    user = SimpleNamespace(id=907, public_id="native-event-user-907")
    _authenticated_mobile_user(monkeypatch, user)

    def not_found(*args, **kwargs):
        raise NativeEventError("registration_not_found", "Ticket registration not found.", 404)

    monkeypatch.setattr(NativeEventService, "get_registration", not_found)
    response = client.get(
        "/api/mobile/v1/events/registrations/ER-OTHER-USER-0001",
        headers={"Authorization": "Bearer native-events-test-token"},
    )
    assert response.status_code == 404
    assert response.get_json()["code"] == "registration_not_found"

def test_native_event_service_rejects_paid_tickets_before_payment_processing(monkeypatch):
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    event = SimpleNamespace(id=904, public_id="event-public-904", status="published")
    ticket = SimpleNamespace(id=905, price=Decimal("25000.00"))
    user = SimpleNamespace(id=906, public_id="native-event-user-906")

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda event, token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        staticmethod(lambda event, ticket_type_id: None),
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-paid-ticket-choice",
        )

    assert exc_info.value.code == "paid_ticket_checkout_unavailable"
    assert exc_info.value.status_code == 409

def test_native_event_access_pass_is_owner_scoped_and_never_cacheable(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=908, public_id="native-event-user-908")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def access_pass(owner, reference):
        captured["owner"] = owner
        captured["reference"] = reference
        return {
            "registration_reference": reference,
            "ticket_number": "TKT-EVENT-908",
            "status": "valid",
            "qr_code": "data:image/png;base64,AA==",
        }

    monkeypatch.setattr(NativeEventService, "get_access_pass", access_pass)
    response = client.get(
        "/api/mobile/v1/events/registrations/ER-EVENT-908/access-pass",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["reference"] == "ER-EVENT-908"
    assert response.get_json()["data"]["status"] == "valid"
    assert "no-store" in response.headers["Cache-Control"]
    assert "Authorization" in {part.strip() for part in response.headers["Vary"].split(",")}

def test_native_event_cancellation_is_owner_scoped(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=909, public_id="native-event-user-909")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def cancel(owner, reference):
        captured["owner"] = owner
        captured["reference"] = reference
        return {
            "registration_reference": reference,
            "status": "cancelled",
            "refund_status": "not_applicable",
            "message": "Your free ticket registration has been cancelled.",
        }

    monkeypatch.setattr(NativeEventService, "cancel_registration", cancel)
    response = client.post(
        "/api/mobile/v1/events/registrations/ER-EVENT-909/cancel",
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert captured["owner"] is user
    assert captured["reference"] == "ER-EVENT-909"
    assert response.get_json()["data"]["refund_status"] == "not_applicable"

def test_native_event_registration_serializer_never_returns_qr_credentials(monkeypatch):
    from datetime import date
    from app.extensions import db
    from app.events.native_event_service import NativeEventService

    event = SimpleNamespace(
        public_id="event-public-910",
        slug="safe-event",
        name="Safe Event",
        description="",
        category="culture",
        city="Kampala",
        country="Uganda",
        venue="City Hall",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 20),
        timezone_name="Africa/Kampala",
        event_metadata={"poster_url": "https://cdn.example.test/events/poster.jpg"},
        currency="UGX",
        featured=False,
        registration_required=True,
        registration_fee=Decimal("0"),
        website=None,
        local_today=lambda: date(2026, 12, 19),
    )
    registration = SimpleNamespace(
        event_id=100,
        user_id=910,
        registration_ref="ER-SAFE-EVENT-00000001",
        ticket_number="TKT-SAFE-EVENT-00000001",
        qr_token="secret-qr-token",
        ticket_type="Free",
        full_name="Attendee",
        status="confirmed",
        payment_status="free",
        registration_fee=Decimal("0"),
        created_at=None,
    )
    monkeypatch.setattr(db.session, "get", lambda model, _identity: event)

    serialized = NativeEventService._serialize_registration(registration, viewer_user_id=910)

    assert "qr_code" not in serialized
    assert "qr_token" not in serialized
    assert serialized["can_cancel"] is True
    assert serialized["event"]["timezone_name"] == "Africa/Kampala"
    assert serialized["event"]["image_url"] == "https://cdn.example.test/events/poster.jpg"

def test_native_access_pass_rejects_cancelled_or_unpaid_registration(monkeypatch):
    from datetime import date
    from app.extensions import db
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService

    class FakeQuery:
        def filter_by(self, **_kwargs):
            return self

        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return SimpleNamespace(
                event_id=101,
                status="cancelled",
                payment_status="free",
                registration_ref="ER-CANCELLED-0001",
                ticket_number="TKT-CANCELLED-0001",
                qr_token="revoked-qr-token",
            )

    event = SimpleNamespace(
        public_id="event-public-911",
        is_deleted=False,
        end_date=date(2026, 12, 22),
        local_today=lambda: date(2026, 12, 19),
    )
    monkeypatch.setattr(EventRegistration, "query", FakeQuery())
    monkeypatch.setattr(db.session, "get", lambda _model, _identity: event)

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.get_access_pass(
            SimpleNamespace(id=911),
            "ER-CANCELLED-0001",
        )

    assert exc_info.value.code == "access_pass_unavailable"
    assert exc_info.value.status_code == 409

def test_native_free_group_registration_uses_bearer_booker_and_signed_ticket(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=912, public_id="native-event-user-912")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def register(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "group_booking_id": "2d2b0065-a4ea-4f2e-8ef9-6fb568b87e27",
            "registrations": [
                {"registration_reference": "ER-GROUP-PRIMARY-912", "attendee_name": "Booker"},
                {"registration_reference": "ER-GROUP-GUEST-912", "attendee_name": "Guest"},
            ],
            "already_processed": False,
        }

    monkeypatch.setattr(NativeEventService, "register_free_ticket", register)
    response = client.post(
        "/api/mobile/v1/events/event-public-912/registrations",
        json={
            "ticket_token": "signed-free-group-ticket-912",
            "group_booking_id": "2d2b0065-a4ea-4f2e-8ef9-6fb568b87e27",
            "group_attendees": [
                {"name": "Guest", "email": "guest912@example.test", "phone": "+256700000912"},
            ],
        },
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 201
    assert captured["owner"] is user
    assert captured["event_public_id"] == "event-public-912"
    assert captured["ticket_token"] == "signed-free-group-ticket-912"
    assert captured["group_booking_id"] == "2d2b0065-a4ea-4f2e-8ef9-6fb568b87e27"
    assert captured["group_attendees"] == [
        {"name": "Guest", "email": "guest912@example.test", "phone": "+256700000912"},
    ]
    assert response.get_json()["data"]["registrations"][1]["registration_reference"] == "ER-GROUP-GUEST-912"

def test_native_free_group_registration_reuses_existing_group_reference_without_duplicates(monkeypatch):
    from app.events.models import Event, EventRegistration
    from app.events.native_event_service import NativeEventService
    from app.events.payment_service import EventPaymentService
    from app.events.services import EventService

    user = SimpleNamespace(id=914, public_id="native-event-user-914", email="booker914@example.test")
    event = SimpleNamespace(id=9140, public_id="event-public-914")
    ticket = SimpleNamespace(id=9141, price=Decimal("0"))

    class FakeEventLockQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return event

    monkeypatch.setattr(Event, "query", FakeEventLockQuery())

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        classmethod(lambda cls, _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        classmethod(lambda cls, _event, _token: ticket),
    )
    monkeypatch.setattr(EventService, "_registration_gate_error", lambda _event, _ticket_id: None)
    monkeypatch.setattr(
        NativeEventService,
        "_serialize_registration",
        staticmethod(lambda row: {"registration_reference": row.registration_ref, "attendee_name": row.full_name}),
    )

    group_id = "c3bfc1b8-c728-46ae-a862-1c1e74241914"
    guest = {"name": "Guest 914", "email": "guest914@example.test"}
    rows = []
    state = {"payment_calls": 0}

    class FakeQuery:
        def __init__(self):
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters.update(kwargs)
            return self

        def order_by(self, *_args):
            return self

        def all(self):
            if self.filters.get("group_booking_id") == group_id:
                return list(rows)
            return []

        def first(self):
            if self.filters.get("group_booking_id") == group_id:
                return rows[0] if rows else None
            return None

    monkeypatch.setattr(EventRegistration, "query", FakeQuery())

    class FakePaymentService:
        def process_ticket_purchase(self, **kwargs):
            state["payment_calls"] += 1
            assert kwargs["user_id"] == user.id
            assert kwargs["group_attendees"][0]["email"] == guest["email"]
            assert kwargs["create_primary_for_payer"] is True
            rows[:] = [
                SimpleNamespace(
                    registration_ref="ER-GROUP-PRIMARY-914",
                    full_name="Booker 914",
                    event_id=event.id,
                    booked_by_user_id=user.id,
                    group_booking_id=group_id,
                    group_index=0,
                    user_id=user.id,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                ),
                SimpleNamespace(
                    registration_ref="ER-GROUP-GUEST-914",
                    full_name=guest["name"],
                    email=guest["email"],
                    event_id=event.id,
                    booked_by_user_id=user.id,
                    group_booking_id=group_id,
                    group_index=1,
                    user_id=None,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                ),
            ]
            return {"success": True, "registrations": [{"registration_ref": row.registration_ref} for row in rows]}

    monkeypatch.setattr(EventPaymentService, "process_ticket_purchase", FakePaymentService().process_ticket_purchase)

    first = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-group-ticket",
        group_attendees=[guest],
        group_booking_id=group_id,
    )
    second = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-group-ticket",
        group_attendees=[guest],
        group_booking_id=group_id,
    )

    assert len(first["registrations"]) == 2
    assert first["booker_registered"] is True
    assert first["already_processed"] is False
    assert len(second["registrations"]) == 2
    assert second["booker_registered"] is True
    assert second["already_processed"] is True
    assert state["payment_calls"] == 1

def test_native_free_group_registration_rejects_booker_email_as_guest(monkeypatch):
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    user = SimpleNamespace(id=915, public_id="native-event-user-915", email="booker915@example.test")
    event = SimpleNamespace(id=9150, public_id="event-public-915")
    ticket = SimpleNamespace(id=9151, price=Decimal("0"))

    monkeypatch.setattr(NativeEventService, "_get_public_event", classmethod(lambda cls, _public_id: event))
    monkeypatch.setattr(NativeEventService, "_load_ticket_token", classmethod(lambda cls, _event, _token: ticket))
    monkeypatch.setattr(EventService, "_registration_gate_error", lambda _event, _ticket_id: None)

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-free-group-ticket",
            group_attendees=[{"name": "Booker", "email": "booker915@example.test"}],
            group_booking_id="c3bfc1b8-c728-46ae-a862-1c1e74241915",
        )

    assert exc_info.value.code == "group_attendee_is_booker"

@pytest.mark.parametrize(
    "email",
    [
        "not-an-email",
        "guest@@example.test",
        "@example.test",
        "guest@example",
        "guest@.example.test",
        "guest@example.test.",
        "guest@exa mple.test",
    ],
)
def test_native_free_group_registration_rejects_malformed_guest_email(monkeypatch, email):
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    user = SimpleNamespace(
        id=917,
        public_id="native-event-user-917",
        email="booker917@example.test",
    )
    event = SimpleNamespace(id=9170, public_id="event-public-917")
    ticket = SimpleNamespace(id=9171, price=Decimal("0"))

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        classmethod(lambda cls, _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        classmethod(lambda cls, _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        lambda _event, _ticket_id: None,
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-free-group-ticket",
            group_attendees=[{"name": "Guest", "email": email}],
            group_booking_id="4f9baf2b-29ed-4855-aee8-61f6d00f0917",
        )

    assert exc_info.value.code == "group_attendee_email_invalid"
    assert exc_info.value.status_code == 400


def test_native_free_group_registration_rejects_oversized_guest_email_before_format_validation(monkeypatch):
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    user = SimpleNamespace(
        id=918,
        public_id="native-event-user-918",
        email="booker918@example.test",
    )
    event = SimpleNamespace(id=9180, public_id="event-public-918")
    ticket = SimpleNamespace(id=9181, price=Decimal("0"))

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        classmethod(lambda cls, _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        classmethod(lambda cls, _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        lambda _event, _ticket_id: None,
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-free-group-ticket",
            group_attendees=[{"name": "Guest", "email": ("a" * 256) + "@example.test"}],
            group_booking_id="f7fcfab3-20be-4a99-9a3b-c66eeb481918",
        )

    assert exc_info.value.code == "group_attendee_details_invalid"
    assert exc_info.value.status_code == 400


def test_native_free_group_registration_adds_guests_when_booker_already_has_ticket(monkeypatch):
    from app.events.models import Event, EventRegistration
    from app.events.native_event_service import NativeEventService
    from app.events.payment_service import EventPaymentService
    from app.events.services import EventService

    user = SimpleNamespace(id=916, public_id="native-event-user-916", email="booker916@example.test")
    event = SimpleNamespace(id=9160, public_id="event-public-916")
    ticket = SimpleNamespace(id=9161, price=Decimal("0"))
    existing_primary = SimpleNamespace(event_id=event.id, user_id=user.id, registration_ref="ER-EXISTING-916")

    class FakeEventLockQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return event

    monkeypatch.setattr(Event, "query", FakeEventLockQuery())

    monkeypatch.setattr(NativeEventService, "_get_public_event", classmethod(lambda cls, _public_id: event))
    monkeypatch.setattr(NativeEventService, "_load_ticket_token", classmethod(lambda cls, _event, _token: ticket))
    monkeypatch.setattr(EventService, "_registration_gate_error", lambda _event, _ticket_id: None)
    monkeypatch.setattr(
        NativeEventService,
        "_serialize_registration",
        staticmethod(lambda row: {"registration_reference": row.registration_ref}),
    )

    group_id = "d97e4d18-5f01-4d9f-8214-6b3e1bbd1916"
    guest = {"name": "Guest 916", "email": "guest916@example.test"}
    rows = []

    class FakeQuery:
        def __init__(self):
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters.update(kwargs)
            return self

        def order_by(self, *_args):
            return self

        def all(self):
            return list(rows) if self.filters.get("group_booking_id") == group_id else []

        def first(self):
            return existing_primary if self.filters.get("user_id") == user.id else None

    monkeypatch.setattr(EventRegistration, "query", FakeQuery())

    calls = {"count": 0}

    class FakePaymentService:
        def process_ticket_purchase(self, **kwargs):
            calls["count"] += 1
            assert kwargs["create_primary_for_payer"] is False
            assert kwargs["quantity"] == 1
            rows[:] = [
                SimpleNamespace(
                    registration_ref="ER-GROUP-GUEST-916",
                    full_name=guest["name"],
                    email=guest["email"],
                    event_id=event.id,
                    booked_by_user_id=user.id,
                    group_booking_id=group_id,
                    group_index=1,
                    user_id=None,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                )
            ]
            return {"success": True, "registrations": [{"registration_ref": rows[0].registration_ref}]}

    monkeypatch.setattr(EventPaymentService, "process_ticket_purchase", FakePaymentService().process_ticket_purchase)

    first = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-group-ticket",
        group_attendees=[guest],
        group_booking_id=group_id,
    )
    second = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-group-ticket",
        group_attendees=[guest],
        group_booking_id=group_id,
    )

    assert len(first["registrations"]) == 1
    assert first["booker_registered"] is False
    assert second["booker_registered"] is False
    assert second["already_processed"] is True
    assert calls["count"] == 1

def test_native_free_group_registration_passes_authenticated_owner_and_attendees(client, monkeypatch):
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=910, public_id="native-event-user-910")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def fake_register(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "group_booking_id": "a7fcdabc-8a3c-4c0e-9a8d-9d3e91a0c0e1",
            "registrations": [
                {"registration_reference": "ER-GROUP-001"},
                {"registration_reference": "ER-GROUP-002"},
            ],
            "booker_registered": False,
            "already_processed": False,
        }

    monkeypatch.setattr(NativeEventService, "register_free_ticket", fake_register)
    attendees = [
        {"name": "Guest One", "email": "guest1@example.test", "phone": "+256700000001"},
        {"name": "Guest Two", "email": "guest2@example.test", "nationality": "UG"},
    ]
    response = client.post(
        "/api/mobile/v1/events/event-public-910/registrations",
        json={
            "ticket_token": "signed-free-ticket-910",
            "group_attendees": attendees,
            "group_booking_id": "a7fcdabc-8a3c-4c0e-9a8d-9d3e91a0c0e1",
        },
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 201
    assert captured["owner"] is user
    assert captured["event_public_id"] == "event-public-910"
    assert captured["ticket_token"] == "signed-free-ticket-910"
    assert captured["group_attendees"] == attendees
    assert captured["group_booking_id"] == "a7fcdabc-8a3c-4c0e-9a8d-9d3e91a0c0e1"
    assert captured["include_booker"] is None
    assert response.get_json()["data"]["booker_registered"] is False
def test_native_free_group_registration_rejects_non_list_attendees(client, monkeypatch):
    user = SimpleNamespace(id=911, public_id="native-event-user-911")
    _authenticated_mobile_user(monkeypatch, user)
    response = client.post(
        "/api/mobile/v1/events/event-public-911/registrations",
        json={
            "ticket_token": "signed-free-ticket-911",
            "group_attendees": {"name": "Guest", "email": "guest@example.test"},
        },
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "invalid_group_attendees"

def test_native_access_pass_rejects_ticket_for_cancelled_event(monkeypatch):
    from datetime import date
    from app.extensions import db
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService

    registration = SimpleNamespace(
        event_id=9160,
        status="confirmed",
        payment_status="free",
        registration_ref="ER-CANCELLED-EVENT-916",
        ticket_number="TKT-CANCELLED-EVENT-916",
        qr_token="still-stored-but-not-valid",
    )

    class FakeQuery:
        def filter_by(self, **_kwargs):
            return self

        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return registration

    event = SimpleNamespace(
        public_id="event-public-916",
        status="cancelled",
        is_deleted=False,
        end_date=date(2026, 12, 24),
        local_today=lambda: date(2026, 12, 19),
    )
    monkeypatch.setattr(EventRegistration, "query", FakeQuery())
    monkeypatch.setattr(db.session, "get", lambda _model, _identity: event)

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.get_access_pass(
            SimpleNamespace(id=916),
            "ER-CANCELLED-EVENT-916",
        )

    assert exc_info.value.code == "access_pass_unavailable"
    assert exc_info.value.status_code == 409

def test_native_registration_history_serializer_omits_qr_and_scopes_free_cancellation(monkeypatch):
    from app.events import native_event_service
    from app.events.native_event_service import NativeEventService
    from app.events.services import EventService

    event = SimpleNamespace(
        id=912,
        public_id="event-public-912",
        slug="afcon-fan-fest",
        name="AFCON Fan Fest",
        description="Supporter event",
        category="sports",
        city="Kampala",
        country="Uganda",
        venue="National Stadium",
        start_date=None,
        end_date=None,
        timezone_name="Africa/Kampala",
        event_metadata={"banner_image": "https://cdn.example.test/fan-fest.jpg"},
        currency="UGX",
        featured=True,
        registration_required=True,
        registration_fee=Decimal("0.00"),
        website=None,
    )
    registration = SimpleNamespace(
        event_id=event.id,
        registration_ref="ER-FAN-FEST-00000912",
        ticket_number="TKT-FAN-FEST-00000912",
        qr_token="private-qr-token",
        ticket_type="Free Entry",
        full_name="Attendee",
        status="confirmed",
        payment_status="free",
        registration_fee=Decimal("0.00"),
        created_at=None,
        user_id=913,
    )

    monkeypatch.setattr(
        EventService,
        "_get_event_model_class",
        staticmethod(lambda: object),
    )
    monkeypatch.setattr(
        native_event_service.db.session,
        "get",
        lambda _model, _event_id: event,
    )

    own = NativeEventService._serialize_registration(registration, viewer_user_id=913)
    other = NativeEventService._serialize_registration(registration, viewer_user_id=914)

    assert "qr_code" not in own
    assert "qr_token" not in own
    assert own["can_cancel"] is True
    assert other["can_cancel"] is False
    assert own["event"]["timezone_name"] == "Africa/Kampala"
    assert own["event"]["image_url"] == "https://cdn.example.test/fan-fest.jpg"
    assert own["event_phase"] == "undated"

def test_native_group_free_registration_is_server_owned_and_idempotent(monkeypatch):
    from app.events import payment_service
    from app.events.native_event_service import NativeEventService
    from app.events.models import Event, EventRegistration
    from app.events.services import EventService

    user = SimpleNamespace(id=920, public_id="native-event-user-920", email="booker@example.test")
    event = SimpleNamespace(id=921, public_id="event-public-921", status="published")
    ticket = SimpleNamespace(id=922, price=Decimal("0.00"))
    group_id = "a7fcdabc-8a3c-4c0e-9a8d-9d3e91a0c0e1"
    attendees = [
        {"name": "Guest One", "email": "guest1@example.test"},
        {"name": "Guest Two", "email": "guest2@example.test"},
    ]
    rows = []
    purchase_calls = []

    class Query:
        def __init__(self, filters):
            self.filters = filters

        def order_by(self, *_args):
            return self

        def all(self):
            if "group_booking_id" in self.filters:
                return list(rows)
            return []

        def first(self):
            return None

    class QueryFactory:
        def filter_by(self, **filters):
            return Query(filters)

    class EventLockQuery:
        def with_for_update(self):
            return self

        def first(self):
            return event

    class EventQueryFactory:
        def filter_by(self, **_filters):
            return EventLockQuery()

    monkeypatch.setattr(EventRegistration, "query", QueryFactory(), raising=False)
    monkeypatch.setattr(Event, "query", EventQueryFactory(), raising=False)
    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_type_id: None),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_serialize_registration",
        staticmethod(lambda row, viewer_user_id=None: {
            "registration_reference": row.registration_ref,
            "attendee_name": row.full_name,
        }),
    )

    class FakeEventPaymentService:
        def process_ticket_purchase(self, **kwargs):
            purchase_calls.append(kwargs)
            assert kwargs["user_id"] == user.id
            assert kwargs["create_primary_for_payer"] is True
            assert kwargs["quantity"] == 1
            assert kwargs["payment_method"] == "wallet"
            assert kwargs["group_booking_id"] == group_id
            assert [item["email"] for item in kwargs["group_attendees"]] == [
                "guest1@example.test",
                "guest2@example.test",
            ]
            rows.extend([
                SimpleNamespace(
                    group_index=0,
                    user_id=user.id,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                    registration_ref="ER-GROUP-BOOKER",
                    full_name="Booker",
                    email=user.email,
                ),
                SimpleNamespace(
                    group_index=1,
                    user_id=None,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                    registration_ref="ER-GROUP-GUEST-1",
                    full_name="Guest One",
                    email="guest1@example.test",
                    phone="",
                    nationality="",
                    id_type=None,
                    id_number="",
                ),
                SimpleNamespace(
                    group_index=2,
                    user_id=None,
                    ticket_type_id=ticket.id,
                    status="confirmed",
                    payment_status="free",
                    registration_ref="ER-GROUP-GUEST-2",
                    full_name="Guest Two",
                    email="guest2@example.test",
                    phone="",
                    nationality="",
                    id_type=None,
                    id_number="",
                ),
            ])
            return {"success": True}

    monkeypatch.setattr(payment_service, "EventPaymentService", FakeEventPaymentService)

    first = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-ticket-921",
        group_attendees=attendees,
        group_booking_id=group_id,
    )
    second = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-free-ticket-921",
        group_attendees=attendees,
        group_booking_id=group_id,
    )

    assert first["booker_registered"] is True
    assert len(first["registrations"]) == 3
    assert second["already_processed"] is True
    assert len(second["registrations"]) == 3
    assert len(purchase_calls) == 1

def test_native_group_registration_rejects_invalid_group_reference_before_payment(monkeypatch):
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    event = SimpleNamespace(id=923, public_id="event-public-923", status="published")
    ticket = SimpleNamespace(id=924, price=Decimal("0.00"))
    user = SimpleNamespace(id=925, public_id="native-event-user-925", email="booker@example.test")

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_type_id: None),
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-free-ticket-923",
            group_attendees=[{"name": "Guest", "email": "guest@example.test"}],
            group_booking_id="not-a-uuid",
        )

    assert exc_info.value.code == "group_booking_id_required"

@pytest.mark.parametrize(
    ("registration_status", "payment_status"),
    [
        ("pending_payment", "pending"),
        ("confirmed", "pending"),
        ("confirmed", "failed"),
        ("cancelled", "free"),
        ("expired", "paid"),
        ("checked_in", "paid"),
    ],
)
def test_native_access_pass_rejects_non_entry_eligible_registration(
    monkeypatch, registration_status, payment_status
):
    from datetime import date
    from app.events import native_event_service
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.models import EventRegistration
    from app.events.services import EventService

    user = SimpleNamespace(id=930, public_id="native-event-user-930")
    event = SimpleNamespace(
        id=931,
        public_id="event-public-931",
        name="AFCON Fan Fest",
        status="published",
        is_deleted=False,
        start_date=None,
        end_date=None,
        timezone_name="Africa/Kampala",
        local_today=lambda: date.today(),
    )
    registration = SimpleNamespace(
        event_id=event.id,
        registration_ref="ER-ACCESS-PASS-INVALID",
        ticket_number="TKT-ACCESS-PASS-INVALID",
        qr_token="must-not-be-returned",
        status=registration_status,
        payment_status=payment_status,
    )

    class FakeQuery:
        def filter_by(self, **_filters):
            return self

        def filter(self, *_expressions):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return registration

    monkeypatch.setattr(EventRegistration, "query", FakeQuery(), raising=False)
    monkeypatch.setattr(EventService, "_get_event_model_class", staticmethod(lambda: object))
    monkeypatch.setattr(native_event_service.db.session, "get", lambda _model, _id: event)
    monkeypatch.setattr(
        EventService,
        "_generate_qr_code",
        classmethod(lambda _cls, *_args: pytest.fail("Invalid registration must not generate a QR")),
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.get_access_pass(user, registration.registration_ref)

    assert exc_info.value.code == "access_pass_unavailable"

def test_native_event_phase_uses_the_venue_local_calendar_day():
    from datetime import date
    from app.events.native_event_service import NativeEventService

    today = date(2026, 12, 19)
    venue_today = lambda: today

    assert NativeEventService._event_phase(SimpleNamespace(
        status="published",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 21),
        local_today=venue_today,
    )) == "upcoming"
    assert NativeEventService._event_phase(SimpleNamespace(
        status="published",
        start_date=date(2026, 12, 19),
        end_date=date(2026, 12, 20),
        local_today=venue_today,
    )) == "in_progress"
    assert NativeEventService._event_phase(SimpleNamespace(
        status="published",
        start_date=date(2026, 12, 18),
        end_date=date(2026, 12, 18),
        local_today=venue_today,
    )) == "past"
    assert NativeEventService._event_phase(SimpleNamespace(
        status="completed",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 21),
        local_today=venue_today,
    )) == "past"
    assert NativeEventService._event_phase(SimpleNamespace(
        status="cancelled",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 21),
        local_today=venue_today,
    )) == "cancelled"

def test_native_access_pass_issues_qr_only_for_owner_confirmed_paid_registration_on_published_event(monkeypatch):
    from datetime import date
    from app.extensions import db
    from app.events.constants import EventStatus
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventService
    from app.events.services import EventService

    registration = SimpleNamespace(
        event_id=9200,
        registration_ref="ER-PAID-920",
        ticket_number="TKT-PAID-920",
        status="confirmed",
        payment_status="paid",
        qr_token="stored-qr-token",
    )

    class FakeQuery:
        def filter_by(self, **kwargs):
            assert kwargs == {"registration_ref": "ER-PAID-920"}
            return self

        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return registration

    event = SimpleNamespace(
        status=EventStatus.PUBLISHED,
        is_deleted=False,
        name="Published Event",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 20),
        timezone_name="Africa/Kampala",
        local_today=lambda: date(2026, 12, 19),
    )
    monkeypatch.setattr(EventRegistration, "query", FakeQuery())
    monkeypatch.setattr(db.session, "get", lambda _model, _identity: event)
    monkeypatch.setattr(
        EventService,
        "_generate_qr_code",
        staticmethod(lambda token, reference: f"qr:{token}:{reference}"),
    )

    result = NativeEventService.get_access_pass(
        SimpleNamespace(id=920),
        "ER-PAID-920",
    )

    assert result["status"] == "valid"
    assert result["qr_code"] == "qr:stored-qr-token:ER-PAID-920"
    assert result["timezone_name"] == "Africa/Kampala"

def test_native_access_pass_rejects_published_event_without_dates(monkeypatch):
    from datetime import date
    from app.extensions import db
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    user = SimpleNamespace(id=924, public_id="native-event-user-924")
    registration = SimpleNamespace(
        event_id=9240,
        registration_ref="ER-UNDATED-924",
        ticket_number="TKT-UNDATED-924",
        status="confirmed",
        payment_status="paid",
        qr_token="must-not-be-issued",
    )

    class FakeQuery:
        def filter_by(self, **_kwargs):
            return self

        def filter(self, *_args):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return registration

    event = SimpleNamespace(
        status="published",
        is_deleted=False,
        name="Undated Published Event",
        start_date=None,
        end_date=None,
        timezone_name="Africa/Kampala",
        local_today=lambda: date.today(),
    )
    monkeypatch.setattr(EventRegistration, "query", FakeQuery())
    monkeypatch.setattr(EventService, "_get_event_model_class", staticmethod(lambda: object))
    monkeypatch.setattr(db.session, "get", lambda _model, _identity: event)
    monkeypatch.setattr(
        EventService,
        "_generate_qr_code",
        staticmethod(lambda *_args: pytest.fail("An undated event must not issue an access pass")),
    )

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.get_access_pass(user, registration.registration_ref)

    assert exc_info.value.code == "access_pass_unavailable"
    assert exc_info.value.status_code == 409


def test_native_group_booker_cannot_cancel_another_attendees_free_ticket(monkeypatch):
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService

    captured = {}

    class FakeQuery:
        def filter_by(self, **kwargs):
            captured.update(kwargs)
            return self

        def with_for_update(self):
            return self

        def first(self):
            return None

    monkeypatch.setattr(EventRegistration, "query", FakeQuery())

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.cancel_registration(
            SimpleNamespace(id=921),
            "ER-GROUP-GUEST-921",
        )

    assert captured == {
        "registration_ref": "ER-GROUP-GUEST-921",
        "user_id": 921,
    }
    assert exc_info.value.code == "registration_not_found"
    assert exc_info.value.status_code == 404

def test_native_paid_ticket_cancellation_does_not_claim_or_attempt_a_refund(monkeypatch):
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventError, NativeEventService

    registration = SimpleNamespace(
        registration_ref="ER-PAID-CANCEL-922",
        user_id=922,
        status="confirmed",
        payment_status="paid",
    )

    class FakeQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return registration

    monkeypatch.setattr(EventRegistration, "query", FakeQuery())

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.cancel_registration(
            SimpleNamespace(id=922),
            "ER-PAID-CANCEL-922",
        )

    assert exc_info.value.code == "paid_cancellation_unavailable"
    assert exc_info.value.status_code == 409

def test_native_third_party_free_registration_creates_guest_only_and_replays_safely(monkeypatch):
    from app.events import payment_service
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.models import Event, EventRegistration
    from app.events.services import EventService

    user = SimpleNamespace(id=950, public_id="native-event-user-950", email="booker@example.test")
    event = SimpleNamespace(id=951, public_id="event-public-951", status="published")
    ticket = SimpleNamespace(id=952, price=Decimal("0.00"))
    booking_id = "b7bca155-4d64-4baf-8ee7-b9c743e72a11"
    attendees = [{
        "name": "Guest Attendee",
        "email": "guest@example.test",
        "id_type": "passport",
        "id_number": "P1234567",
    }]
    rows = []
    purchase_calls = []

    class RegistrationQuery:
        def __init__(self, filters):
            self.filters = filters

        def order_by(self, *_args):
            return self

        def all(self):
            return [
                row for row in rows
                if all(getattr(row, key, None) == value for key, value in self.filters.items())
            ]

        def first(self):
            matches = self.all()
            return matches[0] if matches else None

    class RegistrationQueryFactory:
        def filter_by(self, **filters):
            return RegistrationQuery(filters)

    class EventLockQuery:
        def with_for_update(self):
            return self

        def first(self):
            return event

    class EventQueryFactory:
        def filter_by(self, **_filters):
            return EventLockQuery()

    monkeypatch.setattr(EventRegistration, "query", RegistrationQueryFactory(), raising=False)
    monkeypatch.setattr(Event, "query", EventQueryFactory(), raising=False)
    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_id: None),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_serialize_registration",
        staticmethod(lambda row, viewer_user_id=None: {
            "registration_reference": row.registration_ref,
            "attendee_name": row.full_name,
        }),
    )

    class FakeEventPaymentService:
        def process_ticket_purchase(self, **kwargs):
            purchase_calls.append(kwargs)
            assert kwargs["user_id"] == user.id
            assert kwargs["quantity"] == 1
            assert kwargs["create_primary_for_payer"] is False
            assert kwargs["group_booking_id"] == booking_id
            assert kwargs["group_attendees"][0]["email"] == "guest@example.test"
            assert kwargs["group_attendees"][0]["id_type"] == "passport"
            assert kwargs["group_attendees"][0]["id_number"] == "P1234567"
            rows.append(SimpleNamespace(
                event_id=event.id,
                booked_by_user_id=user.id,
                group_booking_id=booking_id,
                group_index=1,
                user_id=None,
                ticket_type_id=ticket.id,
                status="confirmed",
                payment_status="free",
                registration_ref="ER-THIRD-PARTY-950",
                full_name="Guest Attendee",
                email="guest@example.test",
                phone="",
                nationality="",
                id_type="passport",
                id_number="P1234567",
            ))
            return {"success": True}

    monkeypatch.setattr(payment_service, "EventPaymentService", FakeEventPaymentService)

    first = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-third-party-ticket-951",
        group_attendees=attendees,
        group_booking_id=booking_id,
        include_booker=False,
    )
    replay = NativeEventService.register_free_ticket(
        user,
        event_public_id=event.public_id,
        ticket_token="signed-third-party-ticket-951",
        group_attendees=attendees,
        group_booking_id=booking_id,
        include_booker=False,
    )

    assert first["booker_registered"] is False
    assert len(first["registrations"]) == 1
    assert first["registrations"][0]["attendee_name"] == "Guest Attendee"
    assert replay["already_processed"] is True
    assert replay["booker_registered"] is False
    assert len(purchase_calls) == 1

    with pytest.raises(NativeEventError) as conflict:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-third-party-ticket-951",
            group_attendees=[{
                "name": "Guest Attendee",
                "email": "guest@example.test",
                "id_type": "national_id",
                "id_number": "UG-ALT-950",
            }],
            group_booking_id=booking_id,
            include_booker=False,
        )
    assert conflict.value.code == "group_booking_key_conflict"
    assert len(purchase_calls) == 1

def test_native_third_party_free_registration_rejects_unsupported_id_type_before_payment(monkeypatch):
    from app.events import native_event_service
    from app.events.native_event_service import NativeEventError, NativeEventService
    from app.events.services import EventService

    event = SimpleNamespace(id=983, public_id="event-public-983", status="published")
    ticket = SimpleNamespace(id=984, price=Decimal("0.00"))
    user = SimpleNamespace(id=985, public_id="native-event-user-985", email="booker@example.test")

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventService,
        "_registration_gate_error",
        staticmethod(lambda _event, _ticket_id: None),
    )

    class EventLockQuery:
        def with_for_update(self):
            return self
        def first(self):
            return event
    class EventQuery:
        def filter_by(self, **_filters):
            return EventLockQuery()
    monkeypatch.setattr(native_event_service, "db", native_event_service.db)
    from app.events.models import Event, EventRegistration
    monkeypatch.setattr(Event, "query", EventQuery(), raising=False)

    with pytest.raises(NativeEventError) as exc_info:
        NativeEventService.register_free_ticket(
            user,
            event_public_id=event.public_id,
            ticket_token="signed-third-party-ticket-983",
            group_attendees=[{
                "name": "Guest",
                "email": "guest983@example.test",
                "id_type": "national_pass",
                "id_number": "ID-983",
            }],
            group_booking_id="8fc1cd47-76ad-4c16-85d1-1d4a9e48c9c3",
            include_booker=False,
        )

    assert exc_info.value.code == "group_attendee_id_type_invalid"

def test_event_payment_service_persists_optional_third_party_identity_fields(monkeypatch):
    from app.events import payment_service
    from app.events.models import Event, TicketType
    from app.events.payment_service import EventPaymentService

    created = []

    class FakeRegistration:
        id = 1

        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)
            created.append(self)

        def generate_refs(self, slug, sequence):
            self.registration_ref = f"ER-{slug}-{sequence:08d}"
            self.ticket_number = f"TKT-{slug}-{sequence:08d}"
            self.qr_token = "test-qr-token"

    class FakeCountQuery:
        def filter_by(self, **_kwargs):
            return self

        def scalar(self):
            return 0

    class FakeTicket:
        price = Decimal("0.00")

    class FakeEvent:
        slug = "GUEST-EVENT"

    monkeypatch.setattr(payment_service, "EventRegistration", FakeRegistration)
    monkeypatch.setattr(
        payment_service.db.session,
        "get",
        lambda model, _id: FakeTicket() if model is TicketType else FakeEvent() if model is Event else None,
    )
    monkeypatch.setattr(payment_service.db.session, "query", lambda *_args: FakeCountQuery())
    monkeypatch.setattr(payment_service.db.session, "add", lambda _row: None)
    monkeypatch.setattr(payment_service.db.session, "flush", lambda: None)

    result = EventPaymentService.__new__(EventPaymentService)._create_single_registration(
        user_id=None,
        event_id=990,
        ticket_type_id=991,
        payment_reference=None,
        attendee_data={
            "name": "Guest Attendee",
            "email": "guest@example.test",
            "phone": "+256700000000",
            "nationality": "UG",
            "id_type": "passport",
            "id_number": "P1234567",
        },
        booked_by_user_id=992,
        booking_type="third_party",
        group_booking_id="8fc1cd47-76ad-4c16-85d1-1d4a9e48c9c3",
        group_index=1,
    )

    assert len(created) == 1
    assert created[0].id_type == "passport"
    assert created[0].id_number == "P1234567"
    assert created[0].full_name == "Guest Attendee"
    assert created[0].email == "guest@example.test"
    assert result["registration_ref"] == "ER-GUEST-EVENT-00000001"

def test_native_paid_ticket_purchase_creates_wallet_invoice_without_handling_pin(client, monkeypatch):
    from app.events.native_event_service import NativeEventService
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    user = SimpleNamespace(
        id=925,
        public_id="native-event-user-925",
        email="payer925@example.test",
    )
    _authenticated_mobile_user(monkeypatch, user)
    event = SimpleNamespace(id=9250, public_id="event-public-925", status="published")
    ticket = SimpleNamespace(id=9251, price=Decimal("25000.00"))
    captured = {}

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )

    def create(owner, **kwargs):
        captured["owner"] = owner
        captured.update(kwargs)
        return {
            "purchase_reference": "EVP-NATIVE-925",
            "wallet_invoice_id": "wallet-invoice-925",
            "event_public_id": "event-public-925",
            "event_name": "Test Event 925",
            "checkout_url": "/wallet/marketplace/invoices/wallet-invoice-925/checkout",
            "amount": "25000.00",
            "currency": "UGX",
            "payment_status": "pending",
            "booker_already_registered": False,
            "registrations": [{
                "registration_reference": "ER-PAID-925",
                "ticket_number": "TKT-PAID-925",
                "status": "pending_payment",
                "payment_status": "pending",
            }],
            "already_processed": False,
        }

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "create_paid_purchase",
        staticmethod(create),
    )

    response = client.post(
        "/api/mobile/v1/events/event-public-925/purchase",
        json={
            "ticket_token": "signed-paid-ticket-925",
            "idempotency_key": "native-paid-purchase-925",
            "include_booker": True,
        },
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    payload = response.get_json()
    assert response.status_code == 202
    assert payload["data"]["payment_owner"] == "wallet"
    assert payload["data"]["wallet_invoice_id"] == "wallet-invoice-925"
    assert payload["data"]["wallet_pay_endpoint"].endswith("/wallet-invoice-925/pay")
    assert payload["data"]["events_confirmation_endpoint"].endswith("/EVP-NATIVE-925/confirm")
    assert payload["data"]["registrations"][0]["status"] == "pending_payment"
    assert "qr_code" not in payload["data"]["registrations"][0]
    assert captured["owner"] is user
    assert captured["request_key"] == "native-paid-purchase-925"


def test_native_paid_ticket_purchase_rejects_pin_at_events_boundary(client, monkeypatch):
    from app.events.native_event_service import NativeEventService
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    user = SimpleNamespace(
        id=926,
        public_id="native-event-user-926",
        email="payer926@example.test",
    )
    _authenticated_mobile_user(monkeypatch, user)
    event = SimpleNamespace(id=9260, public_id="event-public-926")
    ticket = SimpleNamespace(id=9261, price=Decimal("1000.00"))

    monkeypatch.setattr(
        NativeEventService,
        "_get_public_event",
        staticmethod(lambda _public_id: event),
    )
    monkeypatch.setattr(
        NativeEventService,
        "_load_ticket_token",
        staticmethod(lambda _event, _token: ticket),
    )
    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "create_paid_purchase",
        staticmethod(lambda *_args, **_kwargs: pytest.fail("Events must reject PIN before creating a purchase")),
    )

    response = client.post(
        "/api/mobile/v1/events/event-public-926/purchase",
        json={
            "ticket_token": "signed-paid-ticket-926",
            "idempotency_key": "native-paid-purchase-926",
            "pin": "1234",
        },
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 400
    assert response.get_json()["code"] == "wallet_owns_payment_authorization"


def test_native_paid_ticket_confirmation_consumes_events_verified_wallet_outcome(client, monkeypatch):
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    user = SimpleNamespace(id=927, public_id="native-event-user-927")
    _authenticated_mobile_user(monkeypatch, user)
    captured = {}

    def confirm(owner, reference, *, invoice_id=None):
        captured.update(owner=owner, reference=reference, invoice_id=invoice_id)
        return {
            "purchase_reference": reference,
            "status": "confirmed",
            "already_processed": False,
            "registrations": [{
                "registration_reference": "ER-PAID-927",
                "ticket_number": "TKT-PAID-927",
                "status": "confirmed",
                "payment_status": "paid",
            }],
        }

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "confirm_paid_purchase",
        staticmethod(confirm),
    )
    response = client.post(
        "/api/mobile/v1/events/purchases/EVP-NATIVE-927/confirm",
        json={"wallet_invoice_id": "wallet-invoice-927"},
        headers={"Authorization": "Bearer native-events-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["status"] == "confirmed"
    assert captured == {
        "owner": user,
        "reference": "EVP-NATIVE-927",
        "invoice_id": "wallet-invoice-927",
    }



def test_native_event_registration_history_service_returns_owner_scoped_total(monkeypatch):
    from app.events.models import EventRegistration
    from app.events.native_event_service import NativeEventService

    user = SimpleNamespace(id=919, public_id="native-event-user-919")
    rows = [
        SimpleNamespace(registration_ref="ER-EVENT-919-A", event_id=1, created_at=None),
        SimpleNamespace(registration_ref="ER-EVENT-919-B", event_id=1, created_at=None),
        SimpleNamespace(registration_ref="ER-EVENT-919-C", event_id=1, created_at=None),
    ]

    class Query:
        def __init__(self):
            self.criteria = []
            self.offset_value = None
            self.limit_value = None

        def filter(self, *criteria):
            self.criteria.extend(criteria)
            return self

        def count(self):
            return 7

        def order_by(self, *criteria):
            return self

        def offset(self, value):
            self.offset_value = value
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        def all(self):
            return rows

    query = Query()
    monkeypatch.setattr(EventRegistration, "query", query)
    monkeypatch.setattr(
        NativeEventService,
        "_serialize_registration",
        classmethod(lambda cls, row, owner_id: {"registration_reference": row.registration_ref}),
    )

    result = NativeEventService.list_registrations(user, limit=2, offset=4)

    assert result["total"] == 7
    assert result["limit"] == 2
    assert result["offset"] == 4
    assert result["has_more"] is True
    assert result["items"] == [
        {"registration_reference": "ER-EVENT-919-A"},
        {"registration_reference": "ER-EVENT-919-B"},
    ]
    assert len(query.criteria) == 1
