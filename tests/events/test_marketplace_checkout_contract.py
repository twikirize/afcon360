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

    # The PWA and organizer bulk paid-ticket paths must use the invoice service.
    for relative_path in (
        Path("app/events/routes.py"),
        Path("app/events/bulk_upload.py"),
    ):
        source = (root / relative_path).read_text(encoding="utf-8-sig")
        assert "EventPaymentService" not in source, relative_path.as_posix()
        assert "process_ticket_purchase(" not in source, relative_path.as_posix()

    # The bearer-native paid-purchase handler is the paid boundary. Do not scan
    # NativeEventService globally: its free-registration flow intentionally
    # retains the legacy free-ticket registration helper.
    mobile_source = (root / "app/auth/mobile_api.py").read_text(encoding="utf-8-sig")
    purchase_start = mobile_source.index("def mobile_event_purchase_ticket(")
    purchase_end = mobile_source.index(
        '@mobile_api_bp.get("/events/purchases/<string:purchase_reference>")',
        purchase_start,
    )
    paid_purchase_handler = mobile_source[purchase_start:purchase_end]
    assert "EventMarketplaceCheckoutService.create_paid_purchase(" in paid_purchase_handler
    assert "EventPaymentService" not in paid_purchase_handler
    assert "process_ticket_purchase(" not in paid_purchase_handler
    assert "WalletService.withdraw(" not in paid_purchase_handler
    assert "WalletService.transfer(" not in paid_purchase_handler

    confirm_start = mobile_source.index(
        "def mobile_event_confirm_paid_purchase("
    )
    confirm_end = mobile_source.index(
        "# ---------------------------------------------------------------------------",
        confirm_start,
    )
    confirm_handler = mobile_source[confirm_start:confirm_end]
    assert "EventMarketplaceCheckoutService.confirm_paid_purchase(" in confirm_handler
    assert "EventPaymentService" not in confirm_handler
    assert "process_ticket_purchase(" not in confirm_handler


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


def test_paid_purchase_summary_identifies_only_the_actual_booker_and_is_shared_with_recovery():
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    booker = SimpleNamespace(
        registration_ref="ER-BOOKER-001",
        ticket_number="TKT-BOOKER-001",
        full_name="Event Booker",
        user_id=701,
        booked_by_user_id=701,
        status="pending_payment",
        payment_status="pending",
    )
    linked_guest = SimpleNamespace(
        registration_ref="ER-GUEST-001",
        ticket_number="TKT-GUEST-001",
        full_name="Linked Guest",
        user_id=702,
        booked_by_user_id=701,
        status="pending_payment",
        payment_status="pending",
    )
    unlinked_guest = SimpleNamespace(
        registration_ref="ER-GUEST-002",
        ticket_number="TKT-GUEST-002",
        full_name="Unlinked Guest",
        user_id=None,
        booked_by_user_id=701,
        status="pending_payment",
        payment_status="pending",
    )

    assert EventMarketplaceCheckoutService._registration_summary(booker)["is_booker"] is True
    assert EventMarketplaceCheckoutService._registration_summary(linked_guest)["is_booker"] is False
    assert EventMarketplaceCheckoutService._registration_summary(unlinked_guest)["is_booker"] is False

    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    response_start = source.index("def _response(")
    recovery_start = source.index("def get_paid_purchase(")
    expiry_start = source.index("def expire_stale_purchase(")
    response_block = source[response_start:recovery_start]
    recovery_block = source[recovery_start:expiry_start]
    assert "EventMarketplaceCheckoutService._registration_summary(registration)" in response_block
    assert "cls._registration_summary(row)" in recovery_block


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
    assert 'if invoice_status not in {"paid", "refund_pending"}:' in resume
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


def test_stale_unpaid_event_purchase_cancels_wallet_invoice_before_expiring_rows(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    now = datetime.now(timezone.utc)
    invoice = SimpleNamespace(
        id="wallet-invoice-stale-001",
        created_at=now - timedelta(hours=3),
        payer_user_id=930,
        status="pending",
    )
    registration = SimpleNamespace(
        status="pending_payment",
        payment_status="pending",
        notes=None,
    )
    calls = {"cancel_invoice_id": None, "commit": 0, "rollback": 0}

    class RegistrationQuery:
        def filter_by(self, **kwargs):
            assert kwargs == {
                "booked_by_user_id": 930,
                "group_booking_id": "EVP-STALE-930",
                "status": "pending_payment",
                "payment_status": "pending",
            }
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [registration]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda *_args, **_kwargs: invoice),
    )

    def cancel(invoice_id, **kwargs):
        calls["cancel_invoice_id"] = invoice_id
        assert kwargs["reason"]
        return {"invoice_id": invoice_id, "status": "cancelled"}

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "cancel_unpaid_invoice",
        staticmethod(cancel),
    )
    monkeypatch.setattr(EventRegistration, "query", RegistrationQuery(), raising=False)

    from app.extensions import db
    monkeypatch.setattr(
        db.session,
        "commit",
        lambda: calls.__setitem__("commit", calls["commit"] + 1),
    )
    monkeypatch.setattr(
        db.session,
        "rollback",
        lambda: calls.__setitem__("rollback", calls["rollback"] + 1),
    )

    result = EventMarketplaceCheckoutService.expire_stale_purchase(
        "EVP-STALE-930",
        cutoff_time=now - timedelta(hours=2),
    )

    assert result["status"] == "expired"
    assert calls["cancel_invoice_id"] == invoice.id
    assert calls["commit"] == 1
    assert registration.status == "expired"
    assert registration.payment_status == "expired"
    assert "Wallet invoice cancelled" in registration.notes


def test_stale_paid_event_purchase_is_sent_to_normal_entitlement_confirmation(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.extensions import db

    now = datetime.now(timezone.utc)
    invoice = SimpleNamespace(
        id="wallet-invoice-paid-001",
        created_at=now - timedelta(hours=3),
        payer_user_id=931,
        status="paid",
    )
    payer = SimpleNamespace(id=931)
    captured = {"confirmed": None, "cancelled": False}

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda *_args, **_kwargs: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "cancel_unpaid_invoice",
        staticmethod(lambda *_args, **_kwargs: captured.__setitem__("cancelled", True)),
    )
    monkeypatch.setattr(db.session, "rollback", lambda: None)
    monkeypatch.setattr(db.session, "get", lambda _model, user_id: payer if user_id == 931 else None)

    def confirm(owner, reference, *, invoice_id=None):
        captured["confirmed"] = (owner, reference, invoice_id)
        return {"status": "confirmed", "already_processed": False}

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "confirm_paid_purchase",
        classmethod(lambda cls, owner, reference, *, invoice_id=None: confirm(
            owner, reference, invoice_id=invoice_id
        )),
    )

    result = EventMarketplaceCheckoutService.expire_stale_purchase(
        "EVP-PAID-931",
        cutoff_time=now - timedelta(hours=2),
    )

    assert result["status"] == "confirmed"
    assert captured["confirmed"] == (payer, "EVP-PAID-931", invoice.id)
    assert captured["cancelled"] is False


def test_pending_registration_reaper_excludes_wallet_purchase_records_from_capacity_release():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "tasks.py").read_text()
    legacy_start = source.index("def expire_pending_registrations(")
    legacy_end = source.index("def process_waitlist_auto_conversion", legacy_start)
    legacy_reaper = source[legacy_start:legacy_end]

    assert "EventRegistration.group_booking_id.is_(None)" in legacy_reaper
    assert '~EventRegistration.group_booking_id.like("EVP-%")' in legacy_reaper
    assert "EventMarketplaceCheckoutService.expire_stale_purchase(" not in legacy_reaper
    assert "capacity_released" in legacy_reaper

    wallet_start = source.index("def expire_stale_wallet_ticket_purchases(")
    wallet_reaper = source[wallet_start:]
    assert 'EventRegistration.group_booking_id.like("EVP-%")' in wallet_reaper
    assert "EventMarketplaceCheckoutService.expire_stale_purchase(" in wallet_reaper
    assert "after_purchase_reference" in wallet_reaper
    assert "continuation_queued" in wallet_reaper

    celery = (root / "app" / "celery_app.py").read_text(encoding="utf-8-sig")
    assert '"task": "events.expire_stale_wallet_ticket_purchases"' in celery


def test_wallet_backed_event_reaper_pages_only_wallet_owned_invoice_references():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "tasks.py").read_text()
    start = source.index("def expire_stale_wallet_ticket_purchases(")
    reaper = source[start:]
    assert "EventRegistration.payment_status == EventRegistration.PAYMENT_PENDING" in reaper
    assert "EventRegistration.status == EventRegistration.STATUS_PENDING_PAYMENT" in reaper
    assert 'EventRegistration.group_booking_id.like("EVP-%")' in reaper
    assert "EventRegistration.group_booking_id > cursor" in reaper
    assert "MarketplaceInvoiceService" not in reaper
    assert "EventMarketplaceCheckoutService.expire_stale_purchase(" in reaper


def test_wallet_event_expiry_cancels_invoice_before_expiring_registration_rows():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    start = source.index("def expire_stale_purchase")
    end = source.index("def confirm_paid_purchase", start)
    method = source[start:end]
    assert 'if status == "paid":' in method
    assert "cls.confirm_paid_purchase(" in method
    assert "MarketplaceInvoiceService.cancel_unpaid_invoice(" in method
    assert 'if status != "cancelled":' in method
    assert 'status="pending_payment"' in method
    assert 'payment_status="pending"' in method
    assert 'row.status = EventRegistration.STATUS_EXPIRED' in method
    assert "release_capacity(" not in method


def test_celery_schedules_dedicated_wallet_event_invoice_expiry():
    root = Path(__file__).resolve().parents[2]
    celery = (root / "app" / "celery_app.py").read_text()
    tasks = (root / "app" / "events" / "tasks.py").read_text()
    assert '"expire-stale-wallet-event-purchases"' in celery
    assert '"task": "events.expire_stale_wallet_ticket_purchases"' in celery
    assert '"schedule": 300.0' in celery
    task_start = tasks.index('name="events.expire_stale_wallet_ticket_purchases"')
    task = tasks[task_start:]
    assert "timedelta(hours=2)" in task
    assert 'EventRegistration.group_booking_id.like("EVP-%")' in task
    assert "after_purchase_reference" in task
    assert "EventMarketplaceCheckoutService.expire_stale_purchase(" in task
    assert "self.apply_async(" in task


def test_payer_recovery_allows_read_only_refund_pending_verification():
    root = Path(__file__).resolve().parents[2]
    source = (root / "app" / "events" / "marketplace_checkout_service.py").read_text()
    start = source.index("def get_paid_purchase")
    end = source.index("def confirm_paid_purchase", start)
    method = source[start:end]
    assert '"refund_pending"' in method
    assert 'if invoice_status not in {"paid", "refund_pending"}:' in method
    assert '"partially_refunded"' in method
    assert '"purchase_closed"' in method
    assert '"payment_owner": "wallet"' in method


def test_wallet_confirmed_full_refund_revokes_paid_event_rows():
    from types import SimpleNamespace
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    pending = SimpleNamespace(status="pending_payment", payment_status="pending", notes=None)
    expired = SimpleNamespace(status="expired", payment_status="expired", notes="Expired by checkout reaper.")
    confirmed = SimpleNamespace(status="confirmed", payment_status="paid", notes="Wallet invoice paid.")
    cancelled = SimpleNamespace(status="cancelled", payment_status="pending", notes=None)

    EventMarketplaceCheckoutService._mark_registrations_refunded(
        [pending, expired, confirmed, cancelled],
        "Wallet confirmed a full refund.",
    )

    assert pending.status == "cancelled"
    assert pending.payment_status == "refunded"
    assert expired.status == "expired"
    assert expired.payment_status == "refunded"
    assert confirmed.status == "cancelled"
    assert confirmed.payment_status == "refunded"
    assert cancelled.status == "cancelled"
    assert cancelled.payment_status == "refunded"
    assert all("Wallet confirmed a full refund." in row.notes for row in [pending, expired, confirmed, cancelled])


def test_stale_refund_pending_event_purchase_retries_same_wallet_refund(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.extensions import db

    now = datetime.now(timezone.utc)
    pending_refund = {
        "idempotency_key": "event-unfulfillable-wallet-invoice-refund-pending-001",
        "reason": "Ticket inventory was exhausted before fulfilment.",
    }
    invoice = SimpleNamespace(
        id="wallet-invoice-refund-pending-001",
        created_at=now - timedelta(hours=3),
        payer_user_id=932,
        status="refund_pending",
        invoice_metadata={"pending_refund": pending_refund},
    )
    payer = SimpleNamespace(id=932)
    registration = SimpleNamespace(id=9320, status="pending_payment", payment_status="pending")
    captured = {}

    class RegistrationQuery:
        def filter_by(self, **kwargs):
            captured["registration_filter"] = kwargs
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [registration]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda *_args, **_kwargs: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(EventRegistration, "query", RegistrationQuery(), raising=False)
    monkeypatch.setattr(db.session, "rollback", lambda: None)
    monkeypatch.setattr(
        db.session,
        "get",
        lambda _model, user_id: payer if user_id == payer.id else None,
    )

    def retry_refund(cls, owner, invoice_arg, rows, reason):
        captured.update(owner=owner, invoice=invoice_arg, rows=rows, reason=reason)
        raise EventMarketplaceCheckoutError(
            "ticket_purchase_refunded",
            "Wallet confirmed the existing full refund.",
            409,
        )

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "_refund_unfulfillable",
        classmethod(retry_refund),
    )

    result = EventMarketplaceCheckoutService.expire_stale_purchase(
        "EVP-REFUND-PENDING-932",
        cutoff_time=now - timedelta(hours=2),
    )

    assert result == {
        "status": "refunded",
        "purchase_reference": "EVP-REFUND-PENDING-932",
    }
    assert captured["owner"] is payer
    assert captured["invoice"] is invoice
    assert captured["rows"] == [registration]
    assert captured["reason"] == pending_refund["reason"]
    assert captured["registration_filter"] == {
        "booked_by_user_id": 932,
        "group_booking_id": "EVP-REFUND-PENDING-932",
    }


def test_paid_purchase_confirmation_resumes_wallet_refund_pending_state(monkeypatch):
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
    from app.extensions import db

    invoice = SimpleNamespace(
        id="wallet-invoice-refund-pending-002",
        payer_user_id=933,
        amount=Decimal("50000.00"),
        currency="UGX",
        invoice_metadata={
            "registration_references": ["ER-REFUND-PENDING-933"],
            "pending_refund": {
                "idempotency_key": "event-unfulfillable-wallet-invoice-refund-pending-002",
                "reason": "Ticket inventory was exhausted before fulfilment.",
            },
        },
    )
    registration = SimpleNamespace(
        registration_ref="ER-REFUND-PENDING-933",
        status="pending_payment",
        payment_status="pending",
    )
    user = SimpleNamespace(id=933)
    captured = {}

    class RegistrationQuery:
        def filter_by(self, **kwargs):
            assert kwargs == {
                "booked_by_user_id": 933,
                "group_booking_id": "EVP-REFUND-PENDING-933",
            }
            return self

        def order_by(self, *_args):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return [registration]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda *_args, **_kwargs: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_service_financial_outcome",
        staticmethod(lambda **_kwargs: {
            "status": "refund_pending",
            "invoice_amount": "50000.00",
            "net_collected_amount": "50000.00",
            "outstanding_amount": "0.00",
            "amount_refunded": "0.00",
        }),
    )
    monkeypatch.setattr(EventRegistration, "query", RegistrationQuery(), raising=False)
    monkeypatch.setattr(db.session, "rollback", lambda: None)

    def retry_refund(cls, owner, invoice_arg, rows, reason):
        captured.update(owner=owner, invoice=invoice_arg, rows=rows, reason=reason)
        raise EventMarketplaceCheckoutError(
            "ticket_purchase_refunded",
            "Wallet confirmed the existing full refund.",
            409,
        )

    monkeypatch.setattr(
        EventMarketplaceCheckoutService,
        "_refund_unfulfillable",
        classmethod(retry_refund),
    )

    with pytest.raises(EventMarketplaceCheckoutError) as exc:
        EventMarketplaceCheckoutService.confirm_paid_purchase(
            user,
            "EVP-REFUND-PENDING-933",
            invoice_id=invoice.id,
        )

    assert exc.value.code == "ticket_purchase_refunded"
    assert captured["owner"] is user
    assert captured["invoice"] is invoice
    assert captured["rows"] == [registration]
    assert captured["reason"] == invoice.invoice_metadata["pending_refund"]["reason"]


def test_paid_ticket_creation_subtracts_existing_pending_wallet_invoice_soft_holds(monkeypatch):
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    from app.extensions import db
    from app.events.models import Event
    monkeypatch.setattr(db.session, "get", lambda _model, _id: SimpleNamespace(max_capacity=0))
    ticket = SimpleNamespace(id=9401, capacity=3, available_seats=2)
    captured = {}

    class PendingRegistrationQuery:
        def filter_by(self, **kwargs):
            captured["filters"] = kwargs
            return self

        def filter(self, *_args):
            return self

        def count(self):
            return 2

    monkeypatch.setattr(
        EventRegistration,
        "query",
        PendingRegistrationQuery(),
        raising=False,
    )

    available = EventMarketplaceCheckoutService._available_paid_ticket_capacity(
        ticket,
        event_id=9400,
    )

    assert available == 0
    assert captured["filters"] == {
        "event_id": 9400,
        "ticket_type_id": 9401,
        "status": EventRegistration.STATUS_PENDING_PAYMENT,
        "payment_status": EventRegistration.PAYMENT_PENDING,
    }


def test_paid_ticket_creation_recomputes_capacity_when_cached_seats_are_null(monkeypatch):
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    from app.extensions import db
    monkeypatch.setattr(db.session, "get", lambda _model, _id: SimpleNamespace(max_capacity=0))
    calls = {"sync": 0, "query": 0}
    ticket = SimpleNamespace(
        id=9411,
        capacity=5,
        available_seats=None,
    )

    def sync():
        calls["sync"] += 1
        ticket.available_seats = 1

    ticket._sync_available_seats = sync

    class PendingRegistrationQuery:
        def filter_by(self, **_kwargs):
            calls["query"] += 1
            return self

        def count(self):
            return 100

    monkeypatch.setattr(
        EventRegistration,
        "query",
        PendingRegistrationQuery(),
        raising=False,
    )

    available = EventMarketplaceCheckoutService._available_paid_ticket_capacity(
        ticket,
        event_id=9410,
    )

    assert available == 1
    assert calls == {"sync": 1, "query": 0}


def test_unlimited_paid_ticket_capacity_does_not_create_soft_hold_count_queries(monkeypatch):
    from types import SimpleNamespace
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    from app.extensions import db
    monkeypatch.setattr(db.session, "get", lambda _model, _id: SimpleNamespace(max_capacity=0))

    class NoQuery:
        def filter_by(self, **_kwargs):
            raise AssertionError("Unlimited ticket tiers without an Event cap must not query capacity reservations")

    monkeypatch.setattr(EventRegistration, "query", NoQuery(), raising=False)
    ticket = SimpleNamespace(id=9421, capacity=0, available_seats=0)

    assert EventMarketplaceCheckoutService._available_paid_ticket_capacity(
        ticket,
        event_id=9420,
    ) is None


def test_paid_ticket_creation_counts_pending_invoices_against_event_wide_capacity(monkeypatch):
    from types import SimpleNamespace
    from app.extensions import db
    from app.events.models import EventRegistration
    from app.events.marketplace_checkout_service import EventMarketplaceCheckoutService

    monkeypatch.setattr(
        db.session,
        "get",
        lambda _model, _id: SimpleNamespace(max_capacity=10),
    )
    ticket = SimpleNamespace(id=9431, capacity=0, available_seats=0)

    class EventCapacityQuery:
        def __init__(self):
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters = kwargs
            return self

        def filter(self, *_args):
            return self

        def count(self):
            if self.filters.get("status") == EventRegistration.STATUS_PENDING_PAYMENT:
                return 2
            return 7

    monkeypatch.setattr(
        EventRegistration,
        "query",
        EventCapacityQuery(),
        raising=False,
    )

    available = EventMarketplaceCheckoutService._available_paid_ticket_capacity(
        ticket,
        event_id=9430,
    )

    assert available == 1


