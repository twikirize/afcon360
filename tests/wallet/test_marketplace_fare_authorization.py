"""Wallet-owned fare authorization, revisions and integration discovery."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest

from app.extensions import db
from app.wallet.models.marketplace_invoice import (
    MarketplaceInvoiceAuthorization,
    MarketplaceInvoiceRevision,
)
from app.wallet.models.payment_method import PaymentMethodConfig
from app.wallet.services.marketplace_collection_registry import (
    MarketplaceCollectionIntegrationRegistry,
)
from app.wallet.services.marketplace_invoice_service import (
    MarketplaceInvoiceError,
    MarketplaceInvoiceService,
)

pytestmark = pytest.mark.usefixtures("db_session")


def _configure_methods():
    PaymentMethodConfig.initialize_defaults()
    for method_id in ("cash", "wallet"):
        method = PaymentMethodConfig.query.filter_by(method_id=method_id).one()
        method.is_enabled = True
        method.is_active = True
        if "USD" not in {str(item).upper() for item in method.supported_currencies or []}:
            method.supported_currencies = list(method.supported_currencies or []) + ["USD"]
        if "pay_on_completion" not in {
            str(item).lower() for item in method.allowed_timings or []
        }:
            method.allowed_timings = list(method.allowed_timings or []) + ["pay_on_completion"]
    db.session.commit()


def _invoice(payer_id, *, method="cash", amount="25.00"):
    _configure_methods()
    reference = "fare-auth-" + uuid.uuid4().hex
    return MarketplaceInvoiceService.create_invoice(
        idempotency_key="fare-invoice:" + reference,
        service_code="transport",
        service_reference=reference,
        payer_user_id=int(payer_id),
        amount=amount,
        currency="USD",
        payment_method=method,
        settlement_timing="pay_on_completion",
        metadata={"fare_version": "test-v1", "test_only": True},
        commit=True,
    )


def test_cash_fare_authorization_bounds_revisions_and_replays(app, test_user):
    with app.app_context():
        payer = db.session.merge(test_user)
        invoice = _invoice(payer.id, method="cash")
        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="30.00",
            currency="USD",
            idempotency_key="fare-auth:" + uuid.uuid4().hex,
            consent_confirmed=True,
            ttl_seconds=3600,
        )

        assert authorization.authorization_method == "explicit_consent"
        assert authorization.status == "active"
        assert authorization.max_amount == Decimal("30.00")

        revision_key = "fare-revision:" + uuid.uuid4().hex
        revision = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="28.00",
            currency="USD",
            reason_code="fare_variance",
            idempotency_key=revision_key,
        )
        replay = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="28.00",
            currency="USD",
            reason_code="fare_variance",
            idempotency_key=revision_key,
        )

        db.session.refresh(invoice)
        assert revision.id == replay.id
        assert invoice.quoted_amount == Decimal("25.00")
        assert invoice.amount == Decimal("28.00")
        assert revision.previous_amount == Decimal("25.00")
        assert revision.revised_amount == Decimal("28.00")
        assert revision.authorization_id == authorization.id

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.revise_invoice_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                amount="30.01",
                currency="USD",
                reason_code="fare_variance",
                idempotency_key="fare-revision-over-cap:" + uuid.uuid4().hex,
            )
        assert raised.value.code == "authorization_limit_exceeded"


def test_cash_deferred_authorization_requires_explicit_rider_consent(app, test_user):
    with app.app_context():
        payer = db.session.merge(test_user)
        invoice = _invoice(payer.id, method="cash")
        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                maximum_amount="30.00",
                currency="USD",
                idempotency_key="cash-no-consent:" + uuid.uuid4().hex,
                consent_confirmed=False,
            )
        assert raised.value.code == "rider_consent_required"
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 0


def test_wallet_deferred_authorization_verifies_transaction_pin_without_debit(app, test_user):
    from app.wallet.models.transaction import TransactionModel

    with app.app_context():
        payer = db.session.merge(test_user)
        payer.set_transaction_pin("2468", session=db.session)
        db.session.commit()
        invoice = _invoice(payer.id, method="wallet")

        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="35.00",
            currency="USD",
            idempotency_key="wallet-fare-auth:" + uuid.uuid4().hex,
            transaction_pin="2468",
            ttl_seconds=3600,
        )

        assert authorization.authorization_method == "transaction_pin"
        assert authorization.max_amount == Decimal("35.00")
        assert invoice.transaction_id is None
        assert TransactionModel.query.filter_by(
            client_request_id="MARKETPLACE-INVOICE-" + str(invoice.id)
        ).one_or_none() is None


def test_only_invoice_payer_can_authorize_fare(app, test_user):
    from app.identity.models.user import User

    with app.app_context():
        payer = db.session.merge(test_user)
        other = User(
            username="fare_other_" + uuid.uuid4().hex[:10],
            email="fare_other_" + uuid.uuid4().hex[:10] + "@example.test",
            is_verified=True,
            is_active=True,
        )
        other.set_password("TestPass123!")
        db.session.add(other)
        db.session.commit()
        invoice = _invoice(payer.id, method="cash")

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=other.id,
                maximum_amount="30.00",
                currency="USD",
                idempotency_key="wrong-payer:" + uuid.uuid4().hex,
                consent_confirmed=True,
            )
        assert raised.value.code == "access_denied"


def test_downward_fare_correction_is_audited_without_new_consent(app, test_user):
    with app.app_context():
        payer = db.session.merge(test_user)
        invoice = _invoice(payer.id, method="cash")
        revision = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="20.00",
            currency="USD",
            reason_code="fare_correction",
            idempotency_key="fare-downward:" + uuid.uuid4().hex,
        )
        db.session.refresh(invoice)

        assert revision.authorization_id is None
        assert revision.previous_amount == Decimal("25.00")
        assert revision.revised_amount == Decimal("20.00")
        assert invoice.quoted_amount == Decimal("25.00")
        assert invoice.amount == Decimal("20.00")


def test_expired_authorization_cannot_support_upward_fare_revision(app, test_user):
    with app.app_context():
        payer = db.session.merge(test_user)
        invoice = _invoice(payer.id, method="cash")
        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="35.00",
            currency="USD",
            idempotency_key="fare-expiry:" + uuid.uuid4().hex,
            consent_confirmed=True,
        )
        authorization.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.revise_invoice_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                amount="27.00",
                currency="USD",
                reason_code="fare_variance",
                idempotency_key="fare-after-expiry:" + uuid.uuid4().hex,
            )
        assert raised.value.code == "fare_authorization_expired"
        db.session.refresh(invoice)
        assert invoice.amount == Decimal("25.00")


def test_external_method_is_not_discoverable_without_wallet_adapter(app, test_user):
    class Adapter:
        def is_available(self, **_context):
            return True

        def collect_invoice(self, **_context):
            return {"status": "pending", "provider_reference": "test-ref"}

        def verify_collection(self, **_context):
            return False

    with app.app_context():
        payer = db.session.merge(test_user)
        _configure_methods()
        method = PaymentMethodConfig(
            method_id="test_gateway",
            display_name="Test Gateway",
            method_type="digital",
            provider_name="test-gateway",
            country_code="UG",
            is_enabled=True,
            is_active=True,
            supported_currencies=["USD"],
            allowed_timings=["pay_on_completion"],
            marketplace_collection_implemented=True,
            min_amount=0,
            max_amount=1000000,
        )
        db.session.add(method)
        db.session.commit()

        context = {
            "payer_user_id": payer.id,
            "currency": "USD",
            "amount": Decimal("25.00"),
            "settlement_timing": "pay_on_completion",
            "service_country_code": None,
            "payer_country_code": None,
            "service_code": "transport",
        }
        before = MarketplaceInvoiceService.list_available_methods(**context)
        assert "test_gateway" not in {item["code"] for item in before}

        MarketplaceCollectionIntegrationRegistry.register("test_gateway", Adapter())
        try:
            after = MarketplaceInvoiceService.list_available_methods(**context)
            gateway = next(item for item in after if item["code"] == "test_gateway")
            assert gateway["requires_fare_authorization"] is True
            assert gateway["requires_transaction_pin"] is True
        finally:
            MarketplaceCollectionIntegrationRegistry.unregister("test_gateway")


def test_external_invoice_creation_fails_closed_without_registered_adapter(app, test_user):
    with app.app_context():
        payer = db.session.merge(test_user)
        _configure_methods()
        method = PaymentMethodConfig(
            method_id="unregistered_gateway",
            display_name="Unregistered Gateway",
            method_type="digital",
            provider_name="unknown",
            country_code="UG",
            is_enabled=True,
            is_active=True,
            supported_currencies=["USD"],
            allowed_timings=["pay_on_completion"],
            marketplace_collection_implemented=True,
            min_amount=0,
            max_amount=1000000,
        )
        db.session.add(method)
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.create_invoice(
                idempotency_key="unregistered-provider:" + uuid.uuid4().hex,
                service_code="transport",
                service_reference="unregistered-" + uuid.uuid4().hex,
                payer_user_id=payer.id,
                amount="25.00",
                currency="USD",
                payment_method="unregistered_gateway",
                settlement_timing="pay_on_completion",
            )
        assert raised.value.code == "method_not_integrated"
