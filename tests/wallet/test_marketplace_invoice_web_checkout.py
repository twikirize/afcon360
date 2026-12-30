from decimal import Decimal
import pytest
from types import SimpleNamespace
import uuid

from sqlalchemy import inspect as sa_inspect
from sqlalchemy.exc import NoInspectionAvailable


def _user_id(user):
    """Read an ORM identity without refreshing a detached fixture object."""
    try:
        identity = sa_inspect(user).identity
    except NoInspectionAvailable:
        identity = None
    if identity:
        return int(identity[0])
    return int(user.id)


def _invoice(user, *, status="pending", metadata=None):
    return SimpleNamespace(
        id=uuid.uuid4(),
        payer_user_id=_user_id(user),
        service_code="events",
        service_reference="event-purchase-web-001",
        amount=Decimal("50000.00"),
        currency="UGX",
        status=status,
        outstanding_amount=Decimal("50000.00"),
        settlement_timing="pay_now",
        service_country_code="UG",
        payer_country_code="UG",
        invoice_metadata=metadata or {},
    )


def _wallet_method():
    return [{
        "code": "wallet",
        "label": "AFCON360 Wallet",
        "description": "Pay from your UGX Wallet balance.",
        "requires_transaction_pin": True,
        "transaction_pin_configured": True,
    }]


def test_marketplace_web_checkout_hides_an_invoice_from_another_payer(
    authenticated_client, test_user, monkeypatch
):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user_id = _user_id(test_user)
    invoice = _invoice(SimpleNamespace(id=user_id + 100000))
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: pytest.fail("A foreign payer must not reach method lookup")),
    )

    response = authenticated_client.get(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout"
    )

    assert response.status_code == 404


def test_marketplace_web_checkout_redirects_only_after_wallet_confirms_full_payment(
    app, authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user_id = _user_id(test_user)
    with app.app_context():
        user = db.session.get(User, user_id)
        user.transaction_pin_hash = "configured-pin-hash"
        db.session.commit()

    invoice = _invoice(
        SimpleNamespace(id=user_id),
        metadata={"success_return_url": "/events/wallet-return/event-purchase-web-001"},
    )
    captured = {}

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: _wallet_method()),
    )

    def collect(**kwargs):
        captured.update(kwargs)
        return {
            "invoice_id": str(invoice.id),
            "status": "paid",
            "outstanding_amount": "0.00",
        }

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(collect),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_service_financial_outcome",
        staticmethod(lambda **_kwargs: {
            "invoice_id": str(invoice.id),
            "service_code": "events",
            "service_reference": invoice.service_reference,
            "status": "paid",
            "currency": "UGX",
            "invoice_amount": "50000.00",
            "amount_collected": "50000.00",
            "amount_refunded": "0.00",
            "net_collected_amount": "50000.00",
            "outstanding_amount": "0.00",
            "paid_at": "2026-12-21T05:00:00+00:00",
        }),
    )

    response = authenticated_client.post(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout",
        data={
            "payment_method": "wallet",
            "pin": "1234",
            "idempotency_key": "web-wallet-event-pay-001",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/events/wallet-return/event-purchase-web-001"
    )
    assert captured == {
        "invoice_id": invoice.id,
        "payer_user_id": user_id,
        "pin": "1234",
        "idempotency_key": "web-wallet-event-pay-001",
    }
    assert "pin" not in response.get_data(as_text=True)


def test_marketplace_web_checkout_does_not_redirect_for_partial_or_pending_payment(
    app, authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user_id = _user_id(test_user)
    with app.app_context():
        user = db.session.get(User, user_id)
        user.transaction_pin_hash = "configured-pin-hash"
        db.session.commit()

    invoice = _invoice(
        SimpleNamespace(id=user_id),
        metadata={"success_return_url": "/events/wallet-return/must-not-be-used"},
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: _wallet_method()),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(lambda **_kwargs: {"invoice_id": str(invoice.id), "status": "partially_paid"}),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_service_financial_outcome",
        staticmethod(lambda **_kwargs: {
            "status": "partially_paid",
            "invoice_amount": "50000.00",
            "amount_collected": "20000.00",
            "amount_refunded": "0.00",
            "net_collected_amount": "20000.00",
            "outstanding_amount": "30000.00",
        }),
    )

    response = authenticated_client.post(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout",
        data={
            "payment_method": "wallet",
            "pin": "1234",
            "idempotency_key": "web-wallet-event-partial-01",
        },
    )

    assert response.status_code == 200
    assert "must-not-be-used" not in response.get_data(as_text=True)
    assert "Outstanding balance: 30000.00 UGX" in response.get_data(as_text=True)


def test_marketplace_web_checkout_fails_closed_when_wallet_has_no_supported_method(
    authenticated_client, test_user, monkeypatch
):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice = _invoice(SimpleNamespace(id=_user_id(test_user)))
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: []),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(lambda **_kwargs: pytest.fail("No supported method must not collect")),
    )

    response = authenticated_client.get(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout"
    )

    assert response.status_code == 200
    assert "Wallet collection is not currently available" in response.get_data(as_text=True)


def test_wallet_return_url_rejects_external_and_protocol_relative_redirects():
    from app.wallet.routes import _safe_wallet_return_url

    assert _safe_wallet_return_url("/events/payment-return") == "/events/payment-return"
    assert _safe_wallet_return_url("https://attacker.example/collect") is None
    assert _safe_wallet_return_url("//attacker.example/collect") is None
    assert _safe_wallet_return_url("/%2f%2fattacker.example/collect") is None
    assert _safe_wallet_return_url("/\\\\attacker.example/collect") is None


def test_marketplace_web_checkout_closes_partially_refunded_invoice(
    authenticated_client, test_user, monkeypatch
):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice = _invoice(
        test_user,
        status="partially_refunded",
        metadata={"cancel_return_url": "/events/wallet/cancel/EVP-PARTIAL-REFUND"},
    )
    invoice.outstanding_amount = Decimal("10000.00")

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: pytest.fail("A partially refunded invoice must not be payable again")),
    )

    response = authenticated_client.get(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/events/wallet/cancel/EVP-PARTIAL-REFUND"
    )


def test_marketplace_web_checkout_routes_refund_pending_invoice_to_service_verification(
    authenticated_client, test_user, monkeypatch
):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice = _invoice(
        test_user,
        status="refund_pending",
        metadata={
            "success_return_url": "/events/wallet/return/EVP-REFUND-PENDING",
            "cancel_return_url": "/events/wallet/cancel/EVP-REFUND-PENDING",
        },
    )
    invoice.outstanding_amount = Decimal("10000.00")
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(lambda **_kwargs: pytest.fail("A refund-pending invoice must not be collected again")),
    )

    response = authenticated_client.get(
        f"/wallet/marketplace/invoices/{invoice.id}/checkout",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/events/wallet/return/EVP-REFUND-PENDING"
    )
    with authenticated_client.session_transaction() as session:
        flashes = session.get("_flashes", [])
    assert any("Do not pay again" in message for _category, message in flashes)


def test_marketplace_web_fare_authorization_post_uses_wallet_and_returns_consent_only(
    authenticated_client, test_user, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user_id = _user_id(test_user)
    invoice = _invoice(SimpleNamespace(id=user_id))
    invoice.service_code = "transport"
    invoice.service_reference = "web-fare-auth-request-001"
    invoice.quoted_amount = Decimal("50000.00")
    invoice.payment_method = "wallet"
    invoice.invoice_metadata = {"fare_version": "fare-v7", "fare_policy_digest": "a" * 64}
    expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    authorization = SimpleNamespace(
        id=uuid.uuid4(),
        max_amount=Decimal("65000.00"),
        currency="UGX",
        pricing_policy_version="fare-v7",
        pricing_policy_digest="a" * 64,
        status="active",
        authorization_method="transaction_pin",
        expires_at=expires_at,
    )
    captured = {}

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )

    def authorize(**kwargs):
        captured.update(kwargs)
        return authorization

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "authorize_fare_amount",
        staticmethod(authorize),
    )

    response = authenticated_client.post(
        f"/api/wallet/marketplace/invoices/{invoice.id}/authorize-fare",
        json={
            "maximum_amount": "65000.00",
            "currency": "UGX",
            "transaction_pin": "4826",
            "ttl_seconds": 3600,
        },
        headers={"Idempotency-Key": "web-fare-auth-request-001"},
    )

    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()["data"]
    assert data["authorization_id"] == str(authorization.id)
    assert data["invoice_id"] == str(invoice.id)
    assert data["maximum_amount"] == "65000.00"
    assert data["authorization_method"] == "transaction_pin"
    assert data["funds_reserved"] is False
    assert data["payment_collected"] is False
    assert "4826" not in response.get_data(as_text=True)
    assert captured["payer_user_id"] == user_id
    assert captured["transaction_pin"] == "4826"
    assert captured["idempotency_key"] == "web-fare-auth-request-001"
    assert captured["pricing_policy_version"] == "fare-v7"
    assert captured["pricing_policy_digest"] == "a" * 64


def test_marketplace_web_fare_authorization_read_and_write_hide_foreign_invoice(
    authenticated_client, test_user, monkeypatch
):
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user_id = _user_id(test_user)
    invoice = _invoice(SimpleNamespace(id=user_id + 900000))
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "authorize_fare_amount",
        staticmethod(lambda **_kwargs: pytest.fail("A foreign payer must not authorize this invoice")),
    )

    headers = {"Idempotency-Key": "web-fare-auth-foreign-001"}
    read_response = authenticated_client.get(
        f"/api/wallet/marketplace/invoices/{invoice.id}/fare-authorization"
    )
    write_response = authenticated_client.post(
        f"/api/wallet/marketplace/invoices/{invoice.id}/authorize-fare",
        json={
            "maximum_amount": "65000.00",
            "currency": "UGX",
            "transaction_pin": "4826",
        },
        headers=headers,
    )

    assert read_response.status_code == 404
    assert write_response.status_code == 404
    assert read_response.get_json()["code"] == "invoice_not_found"
    assert write_response.get_json()["code"] == "not_invoice_payer"
    assert "invoice_id" not in read_response.get_json().get("data", {})
    assert "invoice_id" not in write_response.get_json().get("data", {})
    assert str(user_id + 900000) not in read_response.get_data(as_text=True)
    assert str(user_id + 900000) not in write_response.get_data(as_text=True)




def test_wallet_payment_certificate_checksum_covers_cash_receipt_facts():
    from datetime import datetime, timezone
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        service_code="transport",
        service_reference="RIDE-REQUEST-CERT-001",
        payer_user_id=101,
        amount=Decimal("250000.00"),
        currency="UGX",
        payment_method="cash",
        status="cash_received",
        paid_at=None,
        transaction_id=None,
        cash_received_at=datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc),
        cash_received_by_user_id=202,
        receipt_metadata={
            "receipt_type": "transport_driver_cash_receipt",
            "receipt_number": "TRC-" + "E" * 32,
            "confirmed_at": "2026-12-30T09:00:00+00:00",
            "collection_channel": "direct_cash_to_driver",
        },
    )

    original = MarketplaceInvoiceService._certificate_checksum(invoice)
    invoice.receipt_metadata = {
        "collection_channel": "direct_cash_to_driver",
        "confirmed_at": "2026-12-30T09:00:00+00:00",
        "receipt_number": "TRC-" + "E" * 32,
        "receipt_type": "transport_driver_cash_receipt",
    }
    assert MarketplaceInvoiceService._certificate_checksum(invoice) == original

    invoice.receipt_metadata["receipt_number"] = "TRC-" + "F" * 32
    assert MarketplaceInvoiceService._certificate_checksum(invoice) != original


def test_wallet_admin_marketplace_invoice_list_exposes_cash_receipt_identity(
    app, authenticated_client, test_user, monkeypatch
):
    from datetime import datetime, timezone
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice

    user_id = _user_id(test_user)
    monkeypatch.setattr(
        User,
        "has_global_role",
        lambda self, role: role == "wallet_admin",
    )
    receipt_number = "TRC-" + "G" * 32
    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        service_code="transport",
        service_reference="RIDE-REQUEST-ADMIN-001",
        payer_user_id=user_id,
        amount=Decimal("250000.00"),
        currency="UGX",
        payment_method="cash",
        status="cash_received",
        created_at=datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc),
        paid_at=None,
        cash_received_at=datetime(2026, 12, 30, 9, 5, tzinfo=timezone.utc),
        receipt_metadata={
            "receipt_type": "transport_driver_cash_receipt",
            "receipt_number": receipt_number,
            "confirmed_at": "2026-12-30T09:05:00+00:00",
            "collection_channel": "direct_cash_to_driver",
            "driver_code": "DRV-CASH-001",
        },
    )

    class _InvoiceQuery:
        def filter_by(self, **_kwargs):
            return self

        def filter(self, *_criteria):
            return self

        def count(self):
            return 1

        def order_by(self, *_criteria):
            return self

        def offset(self, _value):
            return self

        def limit(self, _value):
            return self

        def all(self):
            return [invoice]

    with app.app_context():
        monkeypatch.setattr(MarketplaceInvoice, "query", _InvoiceQuery())

    response = authenticated_client.get(
        "/api/wallet/marketplace/invoices?service_code=transport&status=cash_received"
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    entry = response.get_json()["data"]["invoices"][0]
    assert entry["invoice_id"] == str(invoice.id)
    assert entry["status"] == "cash_received"
    assert entry["cash_receipt"]["receipt_number"] == receipt_number
    assert entry["cash_receipt"]["collection_channel"] == "direct_cash_to_driver"
    assert entry["cash_received_at"] == invoice.cash_received_at.isoformat()
