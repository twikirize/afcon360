from decimal import Decimal
from types import SimpleNamespace
from pathlib import Path

import pytest


def test_paid_ticket_amount_must_be_positive_and_money_safe():
    from app.events.marketplace_checkout_service import _amount, EventMarketplaceCheckoutError

    assert _amount("25000") == Decimal("25000.00")
    with pytest.raises(EventMarketplaceCheckoutError) as zero:
        _amount("0")
    assert zero.value.code == "not_a_paid_ticket"
    with pytest.raises(EventMarketplaceCheckoutError) as malformed:
        _amount("not-money")
    assert malformed.value.code == "ticket_price_invalid"


def test_paid_guest_email_cannot_reuse_the_payer_identity(monkeypatch):
    from app.profile.services import canonical_identity
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )

    user = SimpleNamespace(id=928, email="payer928@example.test", username="payer928")
    monkeypatch.setattr(
        canonical_identity,
        "get_canonical_identity",
        lambda _user: SimpleNamespace(
            email="payer928@example.test",
            full_name="Payer 928",
            phone=None,
            nationality=None,
        ),
    )

    with pytest.raises(EventMarketplaceCheckoutError) as exc:
        EventMarketplaceCheckoutService._normalize(
            user,
            [{"name": "Payer again", "email": "payer928@example.test"}],
            include_booker=False,
        )
    assert exc.value.code == "duplicate_attendee_email"


def test_paid_guest_identification_type_requires_a_number(monkeypatch):
    from app.profile.services import canonical_identity
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )

    user = SimpleNamespace(id=929, email="payer929@example.test", username="payer929")
    monkeypatch.setattr(
        canonical_identity,
        "get_canonical_identity",
        lambda _user: SimpleNamespace(
            email="payer929@example.test",
            full_name="Payer 929",
            phone=None,
            nationality=None,
        ),
    )

    with pytest.raises(EventMarketplaceCheckoutError) as exc:
        EventMarketplaceCheckoutService._normalize(
            user,
            [{
                "name": "Guest 929",
                "email": "guest929@example.test",
                "id_type": "passport",
                "id_number": "",
            }],
            include_booker=False,
        )
    assert exc.value.code == "attendee_identity_incomplete"


def test_paid_purchase_and_confirmation_never_delegate_payment_to_legacy_events_service():
    root = Path(__file__).resolve().parents[2]
    paths = [
        root / "app" / "events" / "routes.py",
        root / "app" / "events" / "bulk_upload.py",
        root / "app" / "auth" / "mobile_api.py",
        root / "app" / "events" / "native_event_service.py",
    ]
    for path in paths:
        source = path.read_text(encoding="utf-8-sig")
        assert "process_ticket_purchase(" not in source, path.as_posix()
        assert "EventPaymentService" not in source, path.as_posix()


def test_paid_ticket_confirmation_requires_wallet_reconciliation_and_events_inventory_gate():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    assert "get_service_financial_outcome(" in source
    assert 'outcome.get("status") != "paid"' in source
    assert "net < total" in source
    assert "due > 0" in source
    assert "decrement_capacity(" in source
    assert "_refund_unfulfillable(" in source
    assert 'registration_ref="TMP-" + uuid.uuid4().hex' in source
    assert 'ticket_number="TMP-" + uuid.uuid4().hex' in source
    assert 'qr_token="TMP-" + uuid.uuid4().hex' in source
    assert "reg.generate_refs(event.slug)" in source
    assert 'status="pending_payment"' in source
    assert 'row.status = "confirmed"' in source


def test_pending_paid_ticket_confirmation_page_does_not_issue_qr_credentials():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "routes.py").read_text()
    gate = source.index('if registration.status != "confirmed" or registration.payment_status not in {"free", "paid"}:')
    qr = source.index("qr_code = EventService._generate_qr_code", gate)
    assert gate < qr


def test_paid_purchase_replays_invoice_before_applying_existing_booker_deduplication():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    fingerprint = source.index("fingerprint = _digest(fingerprint_payload)")
    invoice_lookup = source.index("existing_invoice = MarketplaceInvoiceService.find_invoice")
    booker_deduplication = source.index("existing_booker_registration = EventRegistration.query.filter_by")
    assert fingerprint < invoice_lookup < booker_deduplication
    assert 'expected_count = int(' in source
    assert 'metadata.get("attendee_count")' in source
    assert 'existing_booker_registration.status == "pending_payment"' in source
    assert 'rows = [row for row in rows if row["kind"] != "booker"]' in source


def test_native_purchase_response_includes_only_the_confirmed_booker_identity():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "native_event_service.py").read_text()
    assert '"is_booker": bool(' in source
    assert "registration.booked_by_user_id" in source
    assert "registration.user_id" in source
