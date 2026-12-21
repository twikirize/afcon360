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


def test_pwa_pending_ticket_resume_redirects_to_the_same_wallet_invoice(
    authenticated_client, monkeypatch
):
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    captured = {}

    def get_purchase(owner, reference):
        captured["owner_id"] = owner.id
        captured["reference"] = reference
        return {
            "purchase_reference": reference,
            "wallet_invoice_id": "00000000-0000-4000-8000-000000000289",
        }

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "get_paid_purchase",
        staticmethod(get_purchase),
    )
    response = authenticated_client.get(
        "/events/wallet/resume/EVP-PWA-RECOVERY-289",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/wallet/marketplace/invoices/00000000-0000-4000-8000-000000000289/checkout"
    )
    assert captured["reference"] == "EVP-PWA-RECOVERY-289"


def test_pwa_attendee_dashboard_lists_payer_owned_guest_invoices_for_recovery():
    root = Path(__file__).resolve().parents[2]
    service = (root / "app" / "events" / "services.py").read_text()
    route = (root / "app" / "events" / "routes.py").read_text()
    template = (root / "templates" / "events" / "attendee" / "my_registrations.html").read_text()

    assert "Registration.user_id == int(user_id)" in service
    assert "Registration.booked_by_user_id == int(user_id)" in service
    assert 'reg_dict["is_purchase_owner"] = bool(' in service
    assert 'reg_dict["purchase_reference"] =' in service
    assert 'def marketplace_payment_resume(purchase_reference):' in route
    assert '"wallet.marketplace_invoice_checkout"' in route
    assert 'purchase["wallet_invoice_id"]' in route
    assert "reg.status == 'pending_payment'" in template
    assert "reg.is_purchase_owner" in template
    assert "events.marketplace_payment_resume" in template
    assert "View QR Code" in template


def test_pwa_dashboard_does_not_offer_resume_or_qr_for_unowned_pending_registrations():
    root = Path(__file__).resolve().parents[2]
    template = (root / "templates" / "events" / "attendee" / "my_registrations.html").read_text()
    assert "reg.purchase_reference and reg.is_purchase_owner" in template
    assert "reg.status in ['confirmed', 'checked_in', 'attended'] and reg.payment_status in ['free', 'paid']" in template


def test_unpaid_wallet_invoice_cannot_resume_after_event_registration_closes():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    method_start = source.index("def get_paid_purchase")
    method_end = source.index("def confirm_paid_purchase", method_start)
    resume = source[method_start:method_end]
    assert 'str(invoice.status or "").lower() != "paid"' in resume
    assert "EventService._registration_gate_error(event, ticket.id)" in resume
    assert '"purchase_closed"' in resume
    assert "This unpaid invoice cannot be resumed." in resume


def test_pwa_register_resolves_one_ticket_server_side_and_rejects_ambiguous_tiers():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "routes.py").read_text()
    single_tier = source.index('if len(active_tiers) == 1:')
    multiple_tiers = source.index('elif len(active_tiers) > 1:', single_tier)
    selection_required = source.index('"ticket_selection_required"', multiple_tiers)
    paid_classification = source.index("selected_ticket_is_paid = bool(", selection_required)
    assert single_tier < multiple_tiers < selection_required < paid_classification
    assert 'data["ticket_type_id"] = int(active_tiers[0].id)' in source
    assert "Select a ticket type before registering." in source


def test_pwa_group_booker_toggle_is_submitted_and_verified_against_canonical_identity():
    root = Path(__file__).resolve().parents[2]
    template = (root / "templates" / "events" / "attendee" / "register.html").read_text()
    routes = (root / "app" / "events" / "routes.py").read_text()

    assert 'name="include_booker" id="include_booker" value="false"' in template
    assert "bookerInput.value = bookerIncluded ? 'true' : 'false'" in template
    assert 'include_booker = str(data.get("include_booker") or "").strip().lower()' in routes
    assert "get_canonical_identity(current_user)" in routes
    assert '"booker_identity_mismatch"' in routes
    assert '"booker_inclusion_mismatch"' in routes
    assert 'include_booker=include_booker' in routes


def test_pwa_free_group_does_not_create_the_booker_when_the_toggle_is_off():
    root = Path(__file__).resolve().parents[2]
    routes = (root / "app" / "events" / "routes.py").read_text()
    assert "if include_booker and not existing_primary:" in routes
    assert "elif existing_primary is not None:" in routes
    assert "next_group_index = 1 if include_booker and not existing_primary else 0" in routes
