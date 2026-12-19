from decimal import Decimal
from types import SimpleNamespace


def _authenticated_mobile_user(monkeypatch, user):
    from app.auth import mobile_api

    monkeypatch.setattr(
        mobile_api,
        "require_mobile_context",
        lambda expected_client=None: ({"user": user}, None),
    )


def test_marketplace_invoice_methods_are_returned_by_wallet_for_payer(client, monkeypatch):
    from app.auth import mobile_api
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user = SimpleNamespace(id=8801, public_id="wallet-marketplace-payer")
    invoice = SimpleNamespace(
        id="invoice-8801",
        payer_user_id=user.id,
        service_code="events",
        service_reference="event-ticket-8801",
        amount=Decimal("50000.00"),
        currency="UGX",
        settlement_timing="pay_now",
        service_country_code="UG",
        payer_country_code="UG",
        outstanding_amount=Decimal("50000.00"),
    )
    captured = {}

    _authenticated_mobile_user(monkeypatch, user)
    monkeypatch.setattr(
        mobile_api,
        "_native_marketplace_invoice_for_payer",
        lambda invoice_id, payer_user_id: invoice,
    )

    def available_methods(**kwargs):
        captured.update(kwargs)
        return [{
            "code": "wallet",
            "label": "AFCON360 Wallet",
            "requires_transaction_pin": True,
        }]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(available_methods),
    )

    response = client.get(
        "/api/mobile/v1/wallet/marketplace/invoices/invoice-8801/methods",
        headers={"Authorization": "Bearer native-test-token"},
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["methods"][0]["code"] == "wallet"
    assert captured == {
        "payer_user_id": user.id,
        "currency": "UGX",
        "amount": Decimal("50000.00"),
        "settlement_timing": "pay_now",
        "service_country_code": "UG",
        "payer_country_code": "UG",
        "service_code": "events",
    }


def test_marketplace_invoice_payment_is_collected_inside_wallet(client, monkeypatch):
    from app.auth import mobile_api
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user = SimpleNamespace(id=8802, public_id="wallet-marketplace-payer-2")
    captured = {}

    _authenticated_mobile_user(monkeypatch, user)

    def collect(**kwargs):
        captured.update(kwargs)
        return {
            "invoice_id": "invoice-8802",
            "status": "paid",
            "transaction_id": "canonical-wallet-transaction",
            "outstanding_amount": "0.00",
        }

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(collect),
    )

    response = client.post(
        "/api/mobile/v1/wallet/marketplace/invoices/invoice-8802/pay",
        json={"payment_method": "wallet", "pin": "1234", "amount": "25000.00"},
        headers={
            "Authorization": "Bearer native-test-token",
            "X-Idempotency-Key": "wallet-marketplace-pay-8802",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["status"] == "paid"
    assert captured == {
        "invoice_id": "invoice-8802",
        "payer_user_id": user.id,
        "pin": "1234",
        "idempotency_key": "wallet-marketplace-pay-8802",
        "amount": "25000.00",
    }
    assert "pin" not in response.get_json()["data"]


def test_marketplace_invoice_api_does_not_claim_unimplemented_provider_payment(client, monkeypatch):
    from app.auth import mobile_api
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user = SimpleNamespace(id=8803, public_id="wallet-marketplace-payer-3")
    _authenticated_mobile_user(monkeypatch, user)

    def must_not_collect(**kwargs):
        raise AssertionError("Unimplemented provider method must never reach collection")

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(must_not_collect),
    )

    response = client.post(
        "/api/mobile/v1/wallet/marketplace/invoices/invoice-8803/pay",
        json={"payment_method": "mobile_money_mtn_ug", "pin": "1234"},
        headers={
            "Authorization": "Bearer native-test-token",
            "X-Idempotency-Key": "wallet-marketplace-provider-8803",
        },
    )

    assert response.status_code == 409
    assert response.get_json()["code"] == "method_not_integrated"


def test_marketplace_invoice_api_requires_wallet_pin_before_collection(client, monkeypatch):
    from app.auth import mobile_api
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    user = SimpleNamespace(id=8804, public_id="wallet-marketplace-payer-4")
    _authenticated_mobile_user(monkeypatch, user)

    def must_not_collect(**kwargs):
        raise AssertionError("Collection must not run without a client PIN")

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "collect_now_with_wallet_balance",
        staticmethod(must_not_collect),
    )

    response = client.post(
        "/api/mobile/v1/wallet/marketplace/invoices/invoice-8804/pay",
        json={"payment_method": "wallet"},
        headers={
            "Authorization": "Bearer native-test-token",
            "X-Idempotency-Key": "wallet-marketplace-pin-8804",
        },
    )

    assert response.status_code == 403
    assert response.get_json()["code"] == "transaction_pin_required"
