from decimal import Decimal


def test_transport_displays_only_methods_returned_by_wallet(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = {}
    wallet_response = [
        {
            "code": "cash",
            "label": "Cash",
            "category": "offline",
            "default": True,
            "description": "Pay the driver after the trip.",
            "metadata": {"currency": "UGX", "settlement_timing": "pay_on_completion"},
        },
        {
            "code": "wallet",
            "label": "Pamoja Wallet",
            "category": "digital",
            "default": False,
            "description": "Collect from Wallet after the trip.",
            "metadata": {"currency": "UGX", "settlement_timing": "pay_on_completion"},
        },
        {
            "code": "mobile_money_mtn_ug",
            "label": "MTN Mobile Money",
            "category": "mobile_money",
            "default": False,
            "description": "Wallet-certified MTN marketplace collection.",
            "metadata": {"currency": "UGX", "settlement_timing": "pay_on_completion"},
        },
    ]

    def wallet_methods(**kwargs):
        seen.update(kwargs)
        return wallet_response

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(wallet_methods),
    )

    methods = payment_methods.get_available_transport_payment_methods(
        user_id=123,
        currency_code="ugx",
        amount="25000.00",
        payment_timing="pay_on_completion",
        service_country_code="ug",
        payer_country_code="ke",
    )

    assert seen == {
        "payer_user_id": 123,
        "currency": "UGX",
        "amount": Decimal("25000.00"),
        "settlement_timing": "pay_on_completion",
        "service_country_code": "UG",
        "payer_country_code": "KE",
        "service_code": "transport",
    }
    assert [method["code"] for method in methods] == [
        "cash",
        "wallet",
        "mobile_money_mtn_ug",
    ]
    assert all(method["status"] == "ready" for method in methods)
    assert methods[0]["is_default"] is True
    assert methods[2]["gateway"] is None


def test_transport_fails_closed_when_wallet_availability_fails(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    def unavailable(**kwargs):
        raise RuntimeError("Wallet marketplace availability unavailable")

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(unavailable),
    )

    assert payment_methods.get_available_transport_payment_methods(
        user_id=123,
        currency_code="UGX",
        amount="25000",
    ) == []


def test_transport_rejects_invalid_quote_before_asking_wallet(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    called = {"value": False}

    def wallet_methods(**kwargs):
        called["value"] = True
        return [{"code": "cash", "label": "Cash"}]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(wallet_methods),
    )

    assert payment_methods.get_available_transport_payment_methods(
        user_id=123,
        currency_code="UGX",
        amount="-1",
    ) == []
    assert called["value"] is False


def test_anonymous_transport_options_are_also_wallet_owned(monkeypatch):
    from app.transport.services import payment_methods
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    seen = {}

    def wallet_methods(**kwargs):
        seen.update(kwargs)
        return [{"code": "cash", "label": "Cash", "category": "offline"}]

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "list_available_methods",
        staticmethod(wallet_methods),
    )

    methods = payment_methods.get_available_transport_payment_methods(
        user_id=None,
        currency_code="USD",
        amount=25,
    )

    assert seen["payer_user_id"] is None
    assert seen["service_code"] == "transport"
    assert [method["code"] for method in methods] == ["cash"]
