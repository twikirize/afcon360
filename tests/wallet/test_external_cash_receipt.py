from datetime import datetime, timezone
from decimal import Decimal
import uuid

import pytest

from app.extensions import db
from app.wallet.models.audit import AuditLogModel
from app.wallet.models.marketplace_invoice import MarketplaceInvoice
from app.wallet.models.payment_method import PaymentMethodConfig
from app.wallet.services.marketplace_invoice_service import (
    MarketplaceInvoiceError,
    MarketplaceInvoiceService,
)


pytestmark = pytest.mark.usefixtures("db_session")


def _create_event_invoice(payer_user_id, *, amount="50000.00", collection_point="gate-a"):
    PaymentMethodConfig.initialize_defaults()
    cash = PaymentMethodConfig.query.filter_by(method_id="cash").one()
    cash.is_enabled = True
    cash.is_active = True
    cash.marketplace_collection_implemented = True
    cash.supported_currencies = list({
        str(value).upper() for value in (cash.supported_currencies or [])
    } | {"UGX"})
    cash.allowed_timings = list({
        str(value).strip().lower() for value in (cash.allowed_timings or [])
    } | {"pay_now"})
    db.session.commit()

    reference = "event-ticket-" + uuid.uuid4().hex
    invoice = MarketplaceInvoiceService.create_invoice(
        idempotency_key="cash-receipt-test:" + reference,
        service_code="events",
        service_reference=reference,
        payer_user_id=int(payer_user_id),
        amount=amount,
        currency="UGX",
        payment_method="cash",
        settlement_timing="pay_now",
        metadata={
            "event_public_id": "event-" + uuid.uuid4().hex,
            "cash_collection_point_id": collection_point,
        },
        commit=True,
    )
    return invoice


def _authorize(collector_id, collection_point):
    def authorize(**context):
        return (
            context["collector_user_id"] == int(collector_id)
            and context["collection_point"] == collection_point
            and context["invoice_metadata"].get("cash_collection_point_id") == collection_point
        )
    return authorize


def _record(invoice, collector_id, *, amount="50000.00", timestamp=None,
            collection_point="gate-a", authorize=None, receipt_number=None):
    timestamp = timestamp or datetime.now(timezone.utc).isoformat()
    return MarketplaceInvoiceService.record_external_cash_receipt(
        invoice_id=invoice.id,
        amount=amount,
        currency="UGX",
        collector_user_id=collector_id,
        collection_point=collection_point,
        received_at=timestamp,
        receipt_number=receipt_number,
        authorize_collector=authorize or _authorize(collector_id, collection_point),
    )


def test_external_cash_receipt_records_receipt_audit_and_transactional_event(app, test_user):
    from app.notifications.events.models import DomainEvent, OutboxEvent

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)

        result = _record(invoice, payer_id)

        stored = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert result["status"] == "cash_received"
        assert result["already_processed"] is False
        assert result["receipt_number"].startswith("PWR-")
        assert stored.status == "cash_received"
        assert stored.cash_received_by_user_id == payer_id
        assert stored.cash_received_at is not None
        assert stored.transaction_id is None
        assert stored.receipt_metadata["collection_channel"] == "external_cash_to_host"
        assert stored.receipt_metadata["collection_point"] == "gate-a"
        assert stored.receipt_metadata["receipt_number"] == result["receipt_number"]
        assert stored.allocations.count() == 0

        assert AuditLogModel.query.filter_by(
            action="marketplace_external_cash_receipt_recorded"
        ).count() == 1
        assert DomainEvent.query.filter_by(
            event_type="cash_receipt.recorded",
            aggregate_id=str(invoice.id),
        ).count() == 1
        assert OutboxEvent.query.filter_by(
            event_type="cash_receipt.recorded",
        ).count() == 1


def test_external_cash_receipt_identical_replay_returns_same_receipt_without_duplicate_event(
    app, test_user
):
    from app.notifications.events.models import DomainEvent, OutboxEvent

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)
        timestamp = datetime.now(timezone.utc).isoformat()
        authorize = _authorize(payer_id, "gate-a")

        first = _record(
            invoice, payer_id, timestamp=timestamp, authorize=authorize
        )
        replay = _record(
            invoice, payer_id, timestamp=timestamp, authorize=authorize
        )

        assert first["receipt_number"] == replay["receipt_number"]
        assert replay["already_processed"] is True
        assert AuditLogModel.query.filter_by(
            action="marketplace_external_cash_receipt_recorded"
        ).count() == 1
        assert DomainEvent.query.filter_by(event_type="cash_receipt.recorded").count() == 1
        assert OutboxEvent.query.filter_by(event_type="cash_receipt.recorded").count() == 1


def test_external_cash_receipt_rejects_amount_that_does_not_match_outstanding(
    app, test_user
):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(invoice, payer_id, amount="49999.99")

        assert raised.value.code == "amount_mismatch"
        db.session.rollback()
        stored = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert stored.status == "pending"
        assert stored.receipt_metadata == {}
        assert stored.transaction_id is None


def test_external_cash_receipt_rejects_unauthorized_collector(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(
                invoice,
                payer_id,
                authorize=lambda **_context: False,
            )

        assert raised.value.code == "collector_unauthorized"
        db.session.rollback()
        stored = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert stored.status == "pending"
        assert stored.receipt_metadata == {}


def test_external_cash_receipt_cannot_predate_invoice(app, test_user):
    from datetime import timedelta

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)
        timestamp = (invoice.created_at - timedelta(days=1)).isoformat()

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(invoice, payer_id, timestamp=timestamp)

        assert raised.value.code == "invalid_timestamp"
        db.session.rollback()
        assert MarketplaceInvoiceService.get_invoice(invoice.id).status == "pending"


def test_external_cash_receipt_requires_timezone_aware_timestamp(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(invoice, payer_id, timestamp="2026-12-21T09:30:00")

        assert raised.value.code == "invalid_timestamp"
        db.session.rollback()
        assert MarketplaceInvoiceService.get_invoice(invoice.id).status == "pending"


def test_external_cash_receipt_number_cannot_be_reused_for_another_invoice(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        first_invoice = _create_event_invoice(payer_id)
        second_invoice = _create_event_invoice(payer_id)
        receipt_number = "HOST-RECEIPT-2026-001"

        first = _record(
            first_invoice,
            payer_id,
            receipt_number=receipt_number,
        )
        assert first["receipt_number"] == receipt_number

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(
                second_invoice,
                payer_id,
                receipt_number=receipt_number,
            )

        assert raised.value.code == "receipt_number_conflict"
        db.session.rollback()
        assert MarketplaceInvoiceService.get_invoice(second_invoice.id).status == "pending"


def test_external_cash_receipt_requires_server_side_events_authorizer(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.record_external_cash_receipt(
                invoice_id=invoice.id,
                amount="50000.00",
                currency="UGX",
                collector_user_id=payer_id,
                collection_point="gate-a",
                received_at=datetime.now(timezone.utc).isoformat(),
                authorize_collector=None,
            )

        assert raised.value.code == "cashier_authorization_unavailable"


def test_wallet_cash_receipt_api_requires_session_identity_and_events_authorizer(
    app, authenticated_client, test_user, monkeypatch
):
    from flask_wtf import csrf as csrf_module

    monkeypatch.setattr(csrf_module, "validate_csrf", lambda _token: None)
    with app.app_context():
        collector_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(collector_id)
        invoice_id = str(invoice.id)
        app.extensions["pamoja_cash_receipt_authorizer"] = _authorize(
            collector_id, "gate-a"
        )

    response = authenticated_client.post(
        "/api/wallet/cash-receipts",
        json={
            "invoice_id": invoice_id,
            "amount": "50000.00",
            "currency": "UGX",
            "collector_id": collector_id,
            "collection_point": "gate-a",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert response.status_code == 201
    body = response.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "cash_received"
    assert body["data"]["receipt_number"].startswith("PWR-")


def test_external_cash_receipt_does_not_override_wallet_selected_method(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)
        invoice.payment_method = "wallet"
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as raised:
            _record(invoice, payer_id)

        assert raised.value.code == "cash_method_required"
        db.session.rollback()
        stored = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert stored.status == "pending"
        assert stored.payment_method == "wallet"
        assert stored.receipt_metadata == {}


def test_external_cash_receipt_can_fulfil_unselected_wallet_invoice_without_changing_method(
    app, test_user
):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(payer_id)
        invoice.payment_method = "unselected"
        db.session.commit()

        result = _record(invoice, payer_id)

        stored = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert result["status"] == "cash_received"
        assert stored.status == "cash_received"
        assert stored.payment_method == "unselected"
        assert stored.transaction_id is None
        assert stored.receipt_metadata["collection_channel"] == "external_cash_to_host"


def test_wallet_cash_receipt_api_rejects_forged_collector_id(
    app, authenticated_client, test_user, monkeypatch
):
    from flask_wtf import csrf as csrf_module

    monkeypatch.setattr(csrf_module, "validate_csrf", lambda _token: None)
    with app.app_context():
        collector_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(collector_id)
        invoice_id = str(invoice.id)
        app.extensions["pamoja_cash_receipt_authorizer"] = _authorize(
            collector_id, "gate-a"
        )

    response = authenticated_client.post(
        "/api/wallet/cash-receipts",
        json={
            "invoice_id": invoice_id,
            "amount": "50000.00",
            "currency": "UGX",
            "collector_id": collector_id + 1000,
            "collection_point": "gate-a",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert response.status_code == 403
    assert response.get_json()["code"] == "collector_mismatch"




def test_wallet_cash_receipt_api_fails_closed_without_events_authorizer(
    app, authenticated_client, test_user, monkeypatch
):
    from flask_wtf import csrf as csrf_module

    monkeypatch.setattr(csrf_module, "validate_csrf", lambda _token: None)
    with app.app_context():
        collector_id = db.session.merge(test_user).id
        invoice = _create_event_invoice(collector_id)
        invoice_id = str(invoice.id)
        app.extensions.pop("pamoja_cash_receipt_authorizer", None)

    response = authenticated_client.post(
        "/api/wallet/cash-receipts",
        json={
            "invoice_id": invoice_id,
            "amount": "50000.00",
            "currency": "UGX",
            "collector_id": collector_id,
            "collection_point": "gate-a",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert response.status_code == 503
    assert response.get_json()["code"] == "cashier_authorization_unavailable"
    with app.app_context():
        stored = MarketplaceInvoiceService.get_invoice(invoice_id)
        assert stored.status == "pending"
        assert stored.receipt_metadata == {}


def test_wallet_cash_receipt_api_rejects_missing_required_fields(
    app, authenticated_client, monkeypatch
):
    from flask_wtf import csrf as csrf_module

    monkeypatch.setattr(csrf_module, "validate_csrf", lambda _token: None)
    response = authenticated_client.post(
        "/api/wallet/cash-receipts",
        json={"invoice_id": "not-used"},
        headers={"X-CSRF-Token": "test-csrf"},
    )
    assert response.status_code == 400
    body = response.get_json()
    assert body["code"] == "missing_fields"
    assert set(body["fields"]) == {
        "amount",
        "currency",
        "collector_id",
        "collection_point",
        "timestamp",
    }
