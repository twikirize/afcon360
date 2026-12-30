"""Wallet owns marketplace invoice state; Transport keeps references/status only."""
from decimal import Decimal
from types import SimpleNamespace
import uuid

import pytest

from app.extensions import db
from app.wallet.models.marketplace_invoice import MarketplaceInvoice
from app.wallet.services.marketplace_invoice_service import (
    MarketplaceInvoiceError,
    MarketplaceInvoiceService,
)

pytestmark = pytest.mark.usefixtures("db_session")


def _configure_wallet_methods(currency="USD"):
    from app.wallet.models.payment_method import PaymentMethodConfig

    PaymentMethodConfig.initialize_defaults()
    for method_id in ("cash", "wallet"):
        method = PaymentMethodConfig.query.filter_by(method_id=method_id).first()
        assert method is not None
        method.is_enabled = True
        method.is_active = True
        currencies = list(method.supported_currencies or [])
        if currency not in {str(value).upper() for value in currencies}:
            currencies.append(currency)
        method.supported_currencies = currencies
        timings = list(method.allowed_timings or [])
        if "pay_on_completion" not in timings:
            timings.append("pay_on_completion")
        method.allowed_timings = timings
    db.session.commit()


def _ensure_wallet_payer_account(payer_id, currency="USD"):
    """Wallet invoice tests must seed the account required by the real checkout contract."""
    from app.wallet.models.ledger import AccountModel

    account = AccountModel.query.filter_by(
        user_id=int(payer_id),
        owner_type="user",
        account_type="user_wallet",
        currency=str(currency).upper(),
    ).first()
    if account is None:
        account = AccountModel(
            user_id=int(payer_id),
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"Test Wallet {currency.upper()} {int(payer_id)}",
            status="active",
            currency=str(currency).upper(),
            is_frozen=False,
            daily_volume=Decimal("0"),
            monthly_volume=Decimal("0"),
            verified=True,
        )
        db.session.add(account)
        db.session.flush()
    return account


def _create_invoice(payer_id, *, method="cash", amount="25.00", reference=None):
    if str(method).strip().lower() == "wallet":
        _ensure_wallet_payer_account(payer_id, "USD")
    reference = reference or "ride-" + uuid.uuid4().hex
    return MarketplaceInvoiceService.create_invoice(
        idempotency_key="test-invoice:" + reference,
        service_code="transport",
        service_reference=reference,
        payer_user_id=payer_id,
        amount=amount,
        currency="USD",
        payment_method=method,
        settlement_timing="pay_on_completion",
        metadata={"test_only": True},
        commit=True,
    )


def test_fare_authorization_blocks_new_consent_before_pin_when_attempt_is_unresolved(
    app, test_user, monkeypatch
):
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import (
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )

    with app.app_context():
        payer = db.session.merge(test_user)
        payer_id = payer.id
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()
        _configure_wallet_methods()
        invoice = _create_invoice(payer_id, method="wallet", amount="25.00")

        class InProgressAttemptQuery:
            def filter(self, *_args):
                return self

            def with_for_update(self):
                return self

            def first(self):
                return SimpleNamespace(status="pending")

        monkeypatch.setattr(
            MarketplacePaymentAttempt,
            "query",
            InProgressAttemptQuery(),
            raising=False,
        )
        monkeypatch.setattr(
            User,
            "verify_transaction_pin",
            lambda *_args, **_kwargs: pytest.fail(
                "An unresolved collection must be rejected before PIN verification"
            ),
        )

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer_id,
                maximum_amount="30.00",
                currency="USD",
                idempotency_key="blocked-fare-auth:" + str(invoice.id),
                transaction_pin="4826",
            )

        assert raised.value.code == "payment_attempt_in_progress"
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 0
        db.session.rollback()


def test_invoice_is_idempotent_and_creation_does_not_move_money(app, test_user):
    from app.wallet.models.transaction import TransactionModel

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        reference = "ride-" + uuid.uuid4().hex
        key = "test-invoice:" + reference
        first = MarketplaceInvoiceService.create_invoice(
            idempotency_key=key,
            service_code="transport",
            service_reference=reference,
            payer_user_id=payer_id,
            amount="25.00",
            currency="USD",
            payment_method="cash",
            settlement_timing="pay_on_completion",
            commit=True,
        )
        second = MarketplaceInvoiceService.create_invoice(
            idempotency_key=key,
            service_code="transport",
            service_reference=reference,
            payer_user_id=payer_id,
            amount="25.00",
            currency="USD",
            payment_method="cash",
            settlement_timing="pay_on_completion",
            commit=True,
        )

        assert first.id == second.id
        assert second.status == "pending"
        assert second.transaction_id is None
        assert TransactionModel.query.filter_by(
            client_request_id="MARKETPLACE-INVOICE-" + str(first.id)
        ).one_or_none() is None


def test_concurrent_invoice_creation_converges_on_one_wallet_invoice(
    app, test_user, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()

    reference = "ride-concurrent-" + uuid.uuid4().hex
    idempotency_key = "test-invoice:" + reference
    barrier = Barrier(2)
    original_method_config = MarketplaceInvoiceService._method_config

    def synchronize_after_validation(method_id, **kwargs):
        result = original_method_config(method_id, **kwargs)
        barrier.wait(timeout=15)
        return result

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "_method_config",
        staticmethod(synchronize_after_validation),
    )

    def create_in_worker(_):
        with app.app_context():
            try:
                invoice = MarketplaceInvoiceService.create_invoice(
                    idempotency_key=idempotency_key,
                    service_code="transport",
                    service_reference=reference,
                    payer_user_id=payer_id,
                    amount="25.00",
                    currency="USD",
                    payment_method="cash",
                    settlement_timing="pay_on_completion",
                    metadata={"test_only": True},
                    commit=True,
                )
                return str(invoice.id)
            finally:
                db.session.remove()

    with ThreadPoolExecutor(max_workers=2) as pool:
        invoice_ids = list(pool.map(create_in_worker, (1, 2)))

    assert invoice_ids[0] == invoice_ids[1]
    with app.app_context():
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
            service_reference=reference,
        ).count() == 1


def test_invoice_terms_cannot_be_changed_by_reusing_an_idempotency_key(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        invoice = _create_invoice(payer_id, method="cash")
        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.create_invoice(
                idempotency_key=invoice.idempotency_key,
                service_code="transport",
                service_reference=invoice.service_reference,
                payer_user_id=payer_id,
                amount="26.00",
                currency="USD",
                payment_method="cash",
                settlement_timing="pay_on_completion",
            )
        assert raised.value.code == "invoice_idempotency_conflict"
        db.session.rollback()


def test_cash_invoice_stays_unpaid_until_wallet_records_driver_receipt(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        invoice = _create_invoice(payer_id, method="cash", amount="25.00")
        fare_authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            maximum_amount="25.00",
            currency="USD",
            idempotency_key="test-cash-fare-auth:" + str(invoice.id),
            consent_confirmed=True,
        )
        due = MarketplaceInvoiceService.settle_after_completion(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            service_code="transport",
            service_reference=invoice.service_reference,
            amount="25.00",
            currency="USD",
            request_id="test-trip-complete",
        )
        assert due["status"] == "due"
        invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert invoice.status == "due"
        assert invoice.transaction_id is None

        receipt = MarketplaceInvoiceService.confirm_cash_receipt(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            service_code="transport",
            service_reference=invoice.service_reference,
            amount="25.00",
            currency="USD",
            driver_user_id=payer_id,
            driver_profile_id=987654,
            driver_code="TEST-DRIVER",
        )
        assert receipt["status"] == "cash_received"
        assert receipt["receipt_number"].startswith("TRC-")
        invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert invoice.status == "cash_received"
        assert invoice.transaction_id is None
        assert invoice.receipt_metadata["collection_channel"] == "direct_cash_to_driver"
        assert invoice.receipt_metadata["receipt_type"] == "transport_driver_cash_receipt"
        assert invoice.receipt_metadata["receipt_number"] == receipt["receipt_number"]
        from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
        consumed_authorization = db.session.get(
            MarketplaceInvoiceAuthorization, fare_authorization.id
        )
        assert consumed_authorization.status == "consumed"
        assert consumed_authorization.consumed_at is not None

        replay = MarketplaceInvoiceService.confirm_cash_receipt(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            service_code="transport",
            service_reference=invoice.service_reference,
            amount="25.00",
            currency="USD",
            driver_user_id=payer_id,
            driver_profile_id=987654,
            driver_code="TEST-DRIVER",
        )
        assert replay["already_processed"] is True
        assert replay["receipt_number"] == receipt["receipt_number"]
        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.confirm_cash_receipt(
                invoice_id=invoice.id,
                payer_user_id=payer_id,
                service_code="transport",
                service_reference=invoice.service_reference,
                amount="25.00",
                currency="USD",
                driver_user_id=payer_id,
                driver_profile_id=987655,
                driver_code="OTHER-DRIVER",
            )
        assert raised.value.code == "cash_already_confirmed"


def test_wallet_transfer_replay_returns_committed_transaction_before_balance_checks(
    app, test_user, monkeypatch
):
    """A post-transfer crash must not turn an already-paid invoice into insufficient funds."""
    from app.identity.models.user import User
    from app.wallet.exceptions import DuplicateTransactionError
    from app.wallet.models.transaction import TransactionStatus, TransactionType
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        source_id = uuid.uuid4()
        escrow_id = uuid.uuid4()
        transaction_id = uuid.uuid4()
        metadata = {
            "marketplace_invoice_id": str(uuid.uuid4()),
            "service_code": "transport",
            "service_reference": "ride-idempotent-replay",
            "escrow_account_id": str(escrow_id),
            "escrow_service_type": "transport",
            "request_id": "first-attempt",
        }
        source = SimpleNamespace(
            id=source_id, user_id=payer_id, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        escrow = SimpleNamespace(
            id=escrow_id, user_id=987650, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        existing = SimpleNamespace(
            id=transaction_id,
            tx_type=TransactionType.TRANSFER.value,
            status=TransactionStatus.COMPLETED.value,
            amount=Decimal("25.00"),
            currency="USD",
            user_id=payer_id,
            recipient_user_id=escrow.user_id,
            tx_metadata=metadata,
        )

        monkeypatch.setattr(
            User,
            "get_by_private_id",
            staticmethod(lambda user_id: SimpleNamespace(transaction_pin_hash=None)),
        )
        service = WalletService()
        service._validate_currency = lambda currency: None
        service._check_transaction_limit = lambda *args, **kwargs: pytest.fail(
            "a committed idempotent replay must not be blocked by a changed limit"
        )
        service.account_repo.get_by_id = lambda account_id, for_update=False: {
            str(source_id): source,
            str(escrow_id): escrow,
        }.get(str(account_id))
        service.tx_repo.get_by_client_request_id = lambda key: existing
        service.ledger_repo.get_balance = lambda account_id, currency: (
            Decimal("0.00") if str(account_id) == str(source_id) else Decimal("25.00")
        )
        service._check_daily_limit = lambda *args, **kwargs: pytest.fail(
            "completed idempotent replay must not re-check daily limits"
        )
        service._check_monthly_limit = lambda *args, **kwargs: pytest.fail(
            "completed idempotent replay must not re-check monthly limits"
        )
        service._check_kyc_limits = lambda *args, **kwargs: pytest.fail(
            "completed idempotent replay must not re-run collection eligibility"
        )
        service._check_fraud_risk = lambda *args, **kwargs: pytest.fail(
            "completed idempotent replay must not re-run collection eligibility"
        )

        result = service.transfer(
            from_account_id=str(source_id),
            to_account_id=str(escrow_id),
            amount=Decimal("25.00"),
            currency="USD",
            client_request_id="MARKETPLACE-INVOICE-REPLAY",
            metadata={**metadata, "request_id": "retry-attempt"},
            system_initiated=True,
        )
        assert result["status"] == "success"
        assert result["already_processed"] is True
        assert result["transaction_id"] == str(transaction_id)
        assert result["new_balance_from"] == "0.00"
        assert result["new_balance_to"] == "25.00"


def test_wallet_transfer_rejects_invoice_mismatch_when_insert_race_wins_late(
    app, test_user, monkeypatch
):
    """The late ON CONFLICT path must validate terms just like an early replay."""
    from app.identity.models.user import User
    from app.wallet.exceptions import DuplicateTransactionError
    from app.wallet.models.transaction import TransactionStatus, TransactionType
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        source_id, escrow_id = uuid.uuid4(), uuid.uuid4()
        source = SimpleNamespace(
            id=source_id, user_id=payer_id, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        escrow = SimpleNamespace(
            id=escrow_id, user_id=987650, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        existing = SimpleNamespace(
            id=uuid.uuid4(),
            tx_type=TransactionType.TRANSFER.value,
            status=TransactionStatus.COMPLETED.value,
            amount=Decimal("25.00"),
            currency="USD",
            user_id=payer_id,
            recipient_user_id=escrow.user_id,
            tx_metadata={
                "marketplace_invoice_id": str(uuid.uuid4()),
                "service_code": "transport",
                "service_reference": "ride-winner",
                "escrow_account_id": str(escrow_id),
                "escrow_service_type": "transport",
                "settlement_timing": "pay_on_completion",
            },
        )
        monkeypatch.setattr(
            User,
            "get_by_private_id",
            staticmethod(lambda user_id: SimpleNamespace(transaction_pin_hash=None)),
        )
        service = WalletService()
        service._validate_currency = lambda currency: None
        service._check_transaction_limit = lambda *args, **kwargs: None
        service.account_repo.get_by_id = lambda account_id, for_update=False: {
            str(source_id): source,
            str(escrow_id): escrow,
        }.get(str(account_id))
        # Simulate the first lookup missing a concurrently inserted transaction;
        # get_or_create then returns the winner's already-completed transaction.
        service.tx_repo.get_by_client_request_id = lambda key: None
        service.tx_repo.get_or_create = lambda **kwargs: existing
        service.ledger_repo.get_balance = lambda account_id, currency: Decimal("100.00")
        service._check_daily_limit = lambda *args, **kwargs: None
        service._check_monthly_limit = lambda *args, **kwargs: None
        service._check_kyc_limits = lambda *args, **kwargs: None
        service._check_fraud_risk = lambda *args, **kwargs: None

        with pytest.raises(DuplicateTransactionError):
            service.transfer(
                from_account_id=str(source_id),
                to_account_id=str(escrow_id),
                amount=Decimal("25.00"),
                currency="USD",
                client_request_id="MARKETPLACE-INVOICE-RACE",
                metadata={
                    "marketplace_invoice_id": str(uuid.uuid4()),
                    "service_code": "transport",
                    "service_reference": "ride-other",
                    "escrow_account_id": str(escrow_id),
                    "escrow_service_type": "transport",
                    "settlement_timing": "pay_on_completion",
                },
                system_initiated=True,
            )


def test_wallet_transfer_idempotency_key_cannot_be_reused_for_another_invoice(
    app, test_user, monkeypatch
):
    from app.identity.models.user import User
    from app.wallet.exceptions import DuplicateTransactionError
    from app.wallet.models.transaction import TransactionStatus, TransactionType
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        source_id, escrow_id = uuid.uuid4(), uuid.uuid4()
        source = SimpleNamespace(
            id=source_id, user_id=payer_id, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        escrow = SimpleNamespace(
            id=escrow_id, user_id=987650, currency="USD", is_frozen=False,
            frozen_reason=None,
        )
        existing = SimpleNamespace(
            id=uuid.uuid4(),
            tx_type=TransactionType.TRANSFER.value,
            status=TransactionStatus.COMPLETED.value,
            amount=Decimal("25.00"),
            currency="USD",
            user_id=payer_id,
            recipient_user_id=escrow.user_id,
            tx_metadata={
                "marketplace_invoice_id": str(uuid.uuid4()),
                "service_code": "transport",
                "service_reference": "ride-original",
                "escrow_account_id": str(escrow_id),
                "escrow_service_type": "transport",
            },
        )
        monkeypatch.setattr(
            User,
            "get_by_private_id",
            staticmethod(lambda user_id: SimpleNamespace(transaction_pin_hash=None)),
        )
        service = WalletService()
        service._validate_currency = lambda currency: None
        service.account_repo.get_by_id = lambda account_id, for_update=False: {
            str(source_id): source,
            str(escrow_id): escrow,
        }.get(str(account_id))
        service.tx_repo.get_by_client_request_id = lambda key: existing
        with pytest.raises(DuplicateTransactionError):
            service.transfer(
                from_account_id=str(source_id),
                to_account_id=str(escrow_id),
                amount=Decimal("25.00"),
                currency="USD",
                client_request_id="MARKETPLACE-INVOICE-REPLAY",
                metadata={
                    "marketplace_invoice_id": str(uuid.uuid4()),
                    "service_code": "transport",
                    "service_reference": "ride-another",
                    "escrow_account_id": str(escrow_id),
                    "escrow_service_type": "transport",
                },
                system_initiated=True,
            )


def test_wallet_collection_fails_closed_without_transport_escrow(app, test_user, monkeypatch):
    from app.wallet.repositories.account_repository import AccountRepository
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_wallet_account_available",
            staticmethod(lambda _user_id, _currency: True),
        )
        invoice = _create_invoice(payer_id, method="wallet", amount="25.00")
        from app.identity.models.user import User
        payer = db.session.get(User, payer_id)
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()
        MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            maximum_amount="30.00",
            currency="USD",
            idempotency_key="no-escrow-fare-auth:" + str(invoice.id),
            transaction_pin="4826",
        )
        account = SimpleNamespace(
            id=uuid.uuid4(), currency="USD", status="active",
            is_frozen=False, owner_type="user",
        )
        monkeypatch.setattr(
            AccountRepository,
            "get_by_user_id",
            lambda self, user_id, currency="USD", for_update=False: account,
        )

        def no_escrow(_currency):
            raise MarketplaceInvoiceError(
                "transport_escrow_unavailable",
                "Transport Wallet escrow is not configured for this currency.",
            )

        monkeypatch.setattr(
            MarketplaceInvoiceService, "_get_service_escrow_account",
            staticmethod(lambda service_code, currency: no_escrow(currency)),
        )
        transfer_calls = []
        monkeypatch.setattr(
            WalletService, "transfer",
            lambda *args, **kwargs: transfer_calls.append(kwargs),
        )

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.settle_after_completion(
                invoice_id=invoice.id,
                payer_user_id=payer_id,
                service_code="transport",
                service_reference=invoice.service_reference,
                amount="25.00",
                currency="USD",
                request_id="test-no-escrow",
            )

        assert raised.value.code == "transport_escrow_unavailable"
        assert transfer_calls == []
        invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert invoice.status == "due"
        assert invoice.transaction_id is None


def test_configured_but_unintegrated_provider_fails_closed(app, test_user):
    with app.app_context():
        # Clean up any leftover invoices from other tests
        MarketplaceInvoice.query.filter_by(service_code="transport").delete(synchronize_session=False)
        db.session.commit()
        
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        # The provider is enabled for its ordinary Wallet flows but its
        # marketplace collection path is deliberately not implemented.
        from app.wallet.models.payment_method import PaymentMethodConfig
        provider = PaymentMethodConfig.query.filter_by(
            method_id="mobile_money_mtn_ug"
        ).first()
        assert provider is not None
        provider.is_enabled = True
        provider.is_active = True
        provider.marketplace_collection_implemented = False
        provider.supported_currencies = list(
            set(provider.supported_currencies or []) | {"USD"}
        )
        provider.allowed_timings = list(
            set(provider.allowed_timings or []) | {"pay_on_completion"}
        )
        db.session.commit()
        with pytest.raises(MarketplaceInvoiceError) as raised:
            _create_invoice(payer_id, method="mobile_money_mtn_ug")
        assert raised.value.code == "method_not_integrated"
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
        ).count() == 0


def test_wallet_invoice_is_paid_only_after_canonical_completed_transaction(
    app, test_user, monkeypatch
):
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.repositories.account_repository import AccountRepository
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_wallet_account_available",
            staticmethod(lambda _user_id, _currency: True),
        )
        invoice = _create_invoice(
            payer_id, method="wallet", amount="25.00"
        )
        from app.identity.models.user import User
        payer = db.session.get(User, payer_id)
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()
        fare_authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            maximum_amount="30.00",
            currency="USD",
            idempotency_key="wallet-settlement-fare-auth:" + str(invoice.id),
            transaction_pin="4826",
        )
        account = SimpleNamespace(
            id=uuid.uuid4(), currency="USD", status="active",
            is_frozen=False, owner_type="user",
        )
        from app.identity.models.user import User
        escrow_user = User(
            email=f"escrow-{uuid.uuid4().hex[:8]}@example.com",
            username=f"escrow-{uuid.uuid4().hex[:8]}",
            password_hash="not-a-real-hash",
            email_verified=True,
            phone_verified=True,
            kyc_level=2,
            is_active=True,
        )
        db.session.add(escrow_user)
        db.session.commit()
        from app.wallet.models.ledger import AccountModel
        escrow = AccountModel(
            id=uuid.uuid4(),
            user_id=escrow_user.id,
            owner_type="platform",
            platform_account=True,
            account_type="escrow",
            account_name="Transport test escrow",
            currency="USD",
            status="active",
            is_frozen=False,
            extra_data={"service_type": "transport"},
        )
        db.session.add(escrow)
        db.session.commit()
        monkeypatch.setattr(
            AccountRepository,
            "get_by_user_id",
            lambda self, user_id, currency="USD", for_update=False: account,
        )
        monkeypatch.setattr(
            MarketplaceInvoiceService, "_get_service_escrow_account",
            staticmethod(lambda service_code, currency: escrow),
        )
        calls = []
        transaction_id = uuid.uuid4()

        def fake_transfer(
            self, *, from_account_id, to_account_id, amount, currency,
            client_request_id, note, metadata, system_initiated,
        ):
            calls.append({
                "from_account_id": from_account_id,
                "to_account_id": to_account_id,
                "amount": amount,
                "currency": currency,
                "client_request_id": client_request_id,
                "note": note,
                "metadata": metadata,
                "system_initiated": system_initiated,
            })
            tx = TransactionModel(
                id=transaction_id,
                client_request_id=client_request_id,
                tx_type="transfer",
                status="completed",
                amount=Decimal("25.00"),
                currency="USD",
                user_id=payer_id,
                recipient_user_id=escrow.user_id,
                tx_metadata=metadata,
            )
            db.session.add(tx)
            db.session.commit()
            return {
                "status": "success",
                "transaction_id": str(transaction_id),
                "amount": "25.00",
                "currency": "USD",
            }

        monkeypatch.setattr(WalletService, "transfer", fake_transfer)
        first = MarketplaceInvoiceService.settle_after_completion(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            service_code="transport",
            service_reference=invoice.service_reference,
            amount="25.00",
            currency="USD",
            request_id="test-wallet-settlement",
        )
        assert first["status"] == "paid"
        assert first["transaction_id"] == str(transaction_id)
        from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
        db.session.refresh(fare_authorization)
        assert fare_authorization.status == "consumed"
        assert fare_authorization.consumed_at is not None
        assert len(calls) == 1
        transfer = calls[0]
        assert transfer["from_account_id"] == str(account.id)
        assert transfer["to_account_id"] == str(escrow.id)
        assert transfer["amount"] == Decimal("25.00")
        assert transfer["currency"] == "USD"
        assert transfer["client_request_id"].startswith("MARKETPLACE-ATTEMPT-")
        assert transfer["note"] == f"Transport marketplace invoice {invoice.service_reference}"
        assert transfer["system_initiated"] is True
        assert transfer["metadata"]["marketplace_invoice_id"] == str(invoice.id)
        assert transfer["metadata"]["service_code"] == "transport"
        assert transfer["metadata"]["service_reference"] == invoice.service_reference
        assert transfer["metadata"]["settlement_timing"] == "pay_on_completion"
        assert transfer["metadata"]["payment_attempt_id"]
        assert transfer["metadata"]["escrow_account_id"] == str(escrow.id)
        assert transfer["metadata"]["fare_authorization_id"] == str(fare_authorization.id)
        from app.wallet.models.marketplace_invoice import MarketplaceAllocation, MarketplacePaymentAttempt
        assert MarketplacePaymentAttempt.query.filter_by(invoice_id=invoice.id).count() == 1
        assert MarketplaceAllocation.query.filter_by(invoice_id=invoice.id).count() == 1

        replay = MarketplaceInvoiceService.settle_after_completion(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            service_code="transport",
            service_reference=invoice.service_reference,
            amount="25.00",
            currency="USD",
            request_id="test-wallet-settlement-retry",
        )
        assert replay["already_processed"] is True
        assert len(calls) == 1
        db.session.refresh(fare_authorization)
        assert fare_authorization.status == "consumed"


def test_completed_transport_booking_settles_one_wallet_invoice_once(
    app, test_user, monkeypatch
):
    """Transport delegates one final charge to Wallet; a retry is read-only."""
    from datetime import datetime, timezone

    from app.identity.models.user import User
    from app.transport.models import (
        Booking,
        BookingPayment,
        BookingStatus,
        Currency,
        PaymentStatus,
        ProviderType,
        ServiceType,
    )
    from app.transport.services.payment_service import PaymentService
    from app.wallet.models.marketplace_invoice import (
        MarketplaceAllocation,
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.wallet.repositories.account_repository import AccountRepository
    from app.wallet.services.wallet_service import WalletService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        booking = Booking(
            user_id=payer_id,
            provider_type=ProviderType.INDIVIDUAL_DRIVER,
            service_type=ServiceType.ON_DEMAND,
            pickup_location={"address": "Pickup"},
            dropoff_location={"address": "Destination"},
            pickup_time=datetime.now(timezone.utc),
            passenger_count=1,
            base_price=25,
            subtotal=25,
            total_amount=25,
            final_price=25,
            currency=Currency.USD,
            payment_method="wallet",
            payment_status=PaymentStatus.PENDING,
            status=BookingStatus.COMPLETED,
        )
        db.session.add(booking)
        db.session.flush()
        booking_reference = booking.booking_reference
        invoice = _create_invoice(
            payer_id,
            method="wallet",
            amount="25.00",
            reference=booking_reference,
        )
        booking.booking_metadata = {
            "wallet_invoice_id": str(invoice.id),
            "payment_timing": "pay_on_completion",
        }
        payment_record = BookingPayment(
            booking_id=booking.id,
            payment_reference="PAYTEST" + uuid.uuid4().hex[:10].upper(),
            amount=Decimal("25.00"),
            currency=Currency.USD,
            payment_method="wallet",
            payment_status=PaymentStatus.PENDING,
            wallet_invoice_id=invoice.id,
        )
        db.session.add(payment_record)

        payer = db.session.get(User, payer_id)
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()

        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer_id,
            maximum_amount="30.00",
            currency="USD",
            idempotency_key="transport-final-fare-auth:" + str(invoice.id),
            transaction_pin="4826",
        )

        account = SimpleNamespace(
            id=uuid.uuid4(),
            currency="USD",
            status="active",
            is_frozen=False,
            owner_type="user",
        )
        escrow_user = User(
            email=f"transport-escrow-{uuid.uuid4().hex[:8]}@example.com",
            username=f"transport_escrow_{uuid.uuid4().hex[:8]}",
            password_hash="not-a-real-hash",
            email_verified=True,
            phone_verified=True,
            kyc_level=2,
            is_active=True,
        )
        db.session.add(escrow_user)
        db.session.commit()
        from app.wallet.models.ledger import AccountModel
        escrow = AccountModel(
            id=uuid.uuid4(),
            user_id=escrow_user.id,
            owner_type="platform",
            platform_account=True,
            account_type="escrow",
            account_name="Transport completed-booking test escrow",
            currency="USD",
            status="active",
            is_frozen=False,
            extra_data={"service_type": "transport"},
        )
        db.session.add(escrow)
        db.session.commit()
        monkeypatch.setattr(
            AccountRepository,
            "get_by_user_id",
            lambda self, user_id, currency="USD", for_update=False: account,
        )
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_get_service_escrow_account",
            staticmethod(lambda service_code, currency: escrow),
        )

        transfers = []
        wallet_transaction_id = uuid.uuid4()

        def fake_transfer(
            self,
            *,
            from_account_id,
            to_account_id,
            amount,
            currency,
            client_request_id,
            note,
            metadata,
            system_initiated,
        ):
            transfers.append({
                "from_account_id": from_account_id,
                "to_account_id": to_account_id,
                "amount": amount,
                "currency": currency,
                "client_request_id": client_request_id,
                "metadata": metadata,
            })
            db.session.add(TransactionModel(
                id=wallet_transaction_id,
                client_request_id=client_request_id,
                tx_type="transfer",
                status="completed",
                amount=Decimal("25.00"),
                currency="USD",
                user_id=payer_id,
                recipient_user_id=escrow.user_id,
                tx_metadata=metadata,
            ))
            db.session.commit()
            return {
                "status": "success",
                "transaction_id": str(wallet_transaction_id),
                "amount": "25.00",
                "currency": "USD",
            }

        monkeypatch.setattr(WalletService, "transfer", fake_transfer)
        monkeypatch.setattr(
            PaymentService,
            "_validate_payment_method",
            staticmethod(lambda booking, method: None),
        )
        monkeypatch.setattr(
            PaymentService,
            "_record_transport_beneficiary_settlement",
            staticmethod(lambda booking, invoice_id: None),
        )

        request_id = "trip-complete:" + booking_reference
        first = PaymentService.process_payment(
            booking.id,
            {
                "amount": "25.00",
                "currency": "USD",
                "payment_method": "wallet",
            },
            request_id=request_id,
        )
        assert first["success"] is True
        assert first["data"]["payment_status"] == "captured"
        # Transport's public result exposes payment status/reference; the
        # canonical transaction ID remains on the persisted Wallet-linked rows.
        assert len(transfers) == 1
        assert transfers[0]["client_request_id"].startswith(
            "MARKETPLACE-ATTEMPT-"
        )

        replay = PaymentService.process_payment(
            booking.id,
            {
                "amount": "25.00",
                "currency": "USD",
                "payment_method": "wallet",
            },
            request_id=request_id,
        )
        assert replay["success"] is True
        assert replay["data"]["payment_status"] == "captured"
        assert replay["data"]["idempotent_replay"] is True
        assert len(transfers) == 1

        db.session.expire_all()
        persisted_booking = db.session.get(Booking, booking.id)
        persisted_invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        persisted_payment = BookingPayment.query.filter_by(
            booking_id=booking.id
        ).one()
        persisted_authorization = db.session.get(
            MarketplaceInvoiceAuthorization,
            authorization.id,
        )
        assert persisted_booking.status == BookingStatus.COMPLETED.value
        assert persisted_booking.payment_status == PaymentStatus.CAPTURED.value
        assert persisted_booking.wallet_transaction_id == str(wallet_transaction_id)
        assert persisted_invoice.status == "paid"
        assert persisted_invoice.transaction_id == wallet_transaction_id
        assert persisted_payment.wallet_invoice_id == invoice.id
        assert persisted_payment.payment_status == PaymentStatus.CAPTURED
        assert persisted_payment.wallet_txn_id == str(wallet_transaction_id)
        assert persisted_authorization.status == "consumed"
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
            service_reference=booking_reference,
        ).count() == 1
        assert MarketplaceAllocation.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        assert MarketplacePaymentAttempt.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        assert TransactionModel.query.filter_by(
            client_request_id=transfers[0]["client_request_id"]
        ).count() == 1


def test_transport_reuses_ride_request_invoice_without_rewriting_immutable_terms(
    app, test_user, monkeypatch
):
    """Settlement must reuse the request-time invoice, not recreate booking terms."""
    from types import SimpleNamespace
    from app.transport.services.payment_service import PaymentService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        ride_request_reference = "ride-request-" + uuid.uuid4().hex
        booking_reference = "BOOK-" + uuid.uuid4().hex
        invoice = _create_invoice(
            payer_id,
            method="wallet",
            amount="25.00",
            reference=ride_request_reference,
        )

        ride_request = SimpleNamespace(
            id=7001,
            public_id=ride_request_reference,
            user_id=payer_id,
            request_metadata={"wallet_invoice_id": str(invoice.id)},
            fare_estimate_amount=Decimal("25.00"),
            currency_code="USD",
            payment_method="wallet",
        )
        booking = SimpleNamespace(
            user_id=payer_id,
            booking_reference=booking_reference,
            currency="USD",
            ride_request_id=ride_request.id,
            ride_request=ride_request,
            booking_metadata={"wallet_invoice_id": str(invoice.id)},
        )
        payment_record = SimpleNamespace(
            wallet_invoice_id=None,
            payment_method_details={"created_at_request": True},
        )

        # The live session is used only to accept the transport-side references;
        # these SimpleNamespace objects deliberately avoid creating unrelated rows.
        session = db.session()
        monkeypatch.setattr(session, "add", lambda _row, **_kwargs: None)
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "create_invoice",
            lambda *args, **kwargs: pytest.fail(
                "an existing Wallet invoice must never be recreated with booking terms"
            ),
        )

        reused = PaymentService._ensure_wallet_invoice_for_booking(
            booking,
            payment_record,
            Decimal("25.00"),
            "wallet",
        )

        assert reused.id == invoice.id
        assert reused.service_reference == ride_request_reference
        assert reused.amount == Decimal("25.00")
        assert payment_record.wallet_invoice_id == invoice.id
        assert booking.booking_metadata["wallet_invoice_id"] == str(invoice.id)
        assert MarketplaceInvoice.query.filter_by(
            service_code="transport",
            service_reference=ride_request_reference,
        ).count() == 1


def test_transport_rejects_wallet_invoice_not_linked_to_originating_ride_request(
    app, test_user, monkeypatch
):
    """A booking must not settle another request's invoice even from copied metadata."""
    from types import SimpleNamespace
    from app.transport.services.payment_service import PaymentService

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        invoice_reference = "ride-request-invoice-" + uuid.uuid4().hex
        wrong_booking_reference = "BOOK-" + uuid.uuid4().hex
        invoice = _create_invoice(
            payer_id,
            method="wallet",
            amount="25.00",
            reference=invoice_reference,
        )
        ride_request = SimpleNamespace(
            id=7002,
            public_id="different-request-" + uuid.uuid4().hex,
            user_id=payer_id,
            request_metadata={"wallet_invoice_id": str(invoice.id)},
            fare_estimate_amount=Decimal("25.00"),
            currency_code="USD",
            payment_method="wallet",
        )
        booking = SimpleNamespace(
            user_id=payer_id,
            booking_reference=wrong_booking_reference,
            currency="USD",
            ride_request_id=ride_request.id,
            ride_request=ride_request,
            booking_metadata={"wallet_invoice_id": str(invoice.id)},
        )
        payment_record = SimpleNamespace(
            wallet_invoice_id=None,
            payment_method_details={},
        )
        session = db.session()
        monkeypatch.setattr(session, "add", lambda _row, **_kwargs: None)

        with pytest.raises(MarketplaceInvoiceError) as raised:
            PaymentService._ensure_wallet_invoice_for_booking(
                booking,
                payment_record,
                Decimal("25.00"),
                "wallet",
            )
        assert raised.value.code == "invoice_context_mismatch"


@pytest.mark.parametrize("invoice_key", ["booking_reference", "ride_request_public_id"])
def test_assigned_transport_driver_can_view_certificate_for_either_invoice_key(
    app, test_user, monkeypatch, invoice_key
):
    """A driver may view only the certificate for their assigned transport trip."""
    from types import SimpleNamespace

    from app.identity.models.user import User
    from app.transport.models import (
        Booking,
        ComplianceStatus,
        DriverProfile,
        RideRequest,
        VerificationTier,
    )

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        suffix = uuid.uuid4().hex[:10]
        reference = (
            f"BOOK-{suffix}"
            if invoice_key == "booking_reference"
            else f"rr-{suffix}"
        )
        invoice = _create_invoice(
            payer_id, method="cash", amount="25.00", reference=reference
        )

        driver_user = User(
            username=f"certificate_driver_{suffix}",
            email=f"certificate_driver_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        driver_user.set_password("TestPass123!")
        db.session.add(driver_user)
        db.session.flush()
        driver = DriverProfile(
            user_id=driver_user.id,
            driver_code=f"CERT-{suffix.upper()}",
            verification_tier=VerificationTier.PLATFORM_VERIFIED,
            compliance_status=ComplianceStatus.APPROVED,
            is_active=True,
        )
        db.session.add(driver)
        db.session.commit()
        driver_user_id = driver_user.id
        driver_profile_id = driver.id
        invoice_id = invoice.id

        ride_request = SimpleNamespace(id=70001)
        booking = SimpleNamespace(assigned_driver_id=driver_profile_id)

        class QueryStub:
            def __init__(self, resolver):
                self.resolver = resolver
                self.filters = {}

            def filter_by(self, **filters):
                self.filters = filters
                return self

            def first(self):
                return self.resolver(self.filters)

        if invoice_key == "booking_reference":
            booking_query = QueryStub(
                lambda filters: (
                    booking
                    if filters.get("booking_reference") == reference
                    else None
                )
            )
            ride_request_query = QueryStub(lambda filters: None)
        else:
            booking_query = QueryStub(
                lambda filters: (
                    booking
                    if filters.get("ride_request_id") == ride_request.id
                    else None
                )
            )
            ride_request_query = QueryStub(
                lambda filters: (
                    ride_request
                    if filters.get("public_id") == reference
                    else None
                )
            )

        monkeypatch.setattr(Booking, "query", booking_query)
        monkeypatch.setattr(RideRequest, "query", ride_request_query)
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_method_details",
            staticmethod(lambda invoice: {"method": invoice.payment_method}),
        )
        monkeypatch.setattr(
            MarketplaceInvoiceService,
            "_ledger_trail",
            staticmethod(lambda invoice: {"entries": []}),
        )

        certificate = MarketplaceInvoiceService.get_payment_certificate(
            invoice_id,
            requesting_user_id=driver_user_id,
        )

        assert certificate["success"] is True
        platform_party = certificate["data"]["parties"]["platform"]
        assert platform_party["escrow_account_id"] is None
        assert platform_party["settlement_channel"] == "direct_cash_to_driver"
        assert certificate["data"]["parties"]["payee"]["user_id"] == driver_user_id
        assert certificate["data"]["parties"]["payee"]["name"] == driver_user.username
        assert (
            MarketplaceInvoiceService._transport_assigned_driver_user_id(invoice)
            == driver_user_id
        )

        unrelated_user = User(
            username=f"unrelated_certificate_{suffix}",
            email=f"unrelated_certificate_{suffix}@example.test",
            is_verified=True,
            is_active=True,
        )
        unrelated_user.set_password("TestPass123!")
        db.session.add(unrelated_user)
        db.session.commit()
        with pytest.raises(MarketplaceInvoiceError) as denied:
            MarketplaceInvoiceService.get_payment_certificate(
                invoice_id,
                requesting_user_id=unrelated_user.id,
            )
        assert denied.value.code == "access_denied"




def test_wallet_cash_receipt_rejects_missing_rider_fare_authorization(app, test_user):
    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        invoice = _create_invoice(payer_id, method="cash", amount="25.00")
        invoice.status = "due"
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as raised:
            MarketplaceInvoiceService.confirm_cash_receipt(
                invoice_id=invoice.id,
                payer_user_id=payer_id,
                service_code="transport",
                service_reference=invoice.service_reference,
                amount="25.00",
                currency="USD",
                driver_user_id=payer_id,
                driver_profile_id=987656,
                driver_code="TEST-DRIVER-NO-CONSENT",
            )

        assert raised.value.code == "fare_authorization_required"
        invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert invoice.status == "due"
        assert invoice.cash_received_at is None
        assert invoice.transaction_id is None


def test_authorized_wallet_ride_can_start_without_collecting_funds(app):
    from tests.test_geo_rider_tracking import (
        _seed_booking,
        _seed_driver,
        _seed_owner,
    )
    from app.identity.models.user import User
    from app.transport.models import Booking, BookingStatus, Currency, DriverProfile
    from app.wallet.models.marketplace_invoice import (
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )
    from app.wallet.models.transaction import TransactionModel
    from app.transport.api.driver_routes import _execute_driver_trip_action

    rider_id = _seed_owner(app, "fare_auth_start_allowed")
    driver_profile_id, _driver_code = _seed_driver(app, prefix="FARESTART")
    _booking_id, booking_reference = _seed_booking(
        app, rider_id, BookingStatus.ASSIGNED, driver_profile_id
    )

    with app.app_context():
        _configure_wallet_methods()
        booking = Booking.query.filter_by(
            booking_reference=booking_reference,
            is_deleted=False,
        ).one()
        booking.status = BookingStatus.PICKUP_ARRIVED
        booking.payment_method = "wallet"
        booking.currency = Currency.USD
        invoice = _create_invoice(
            rider_id,
            method="wallet",
            amount="25.00",
            reference=booking_reference,
        )
        booking.booking_metadata = {
            "wallet_invoice_id": str(invoice.id),
            "payment_timing": "pay_on_completion",
        }
        payer = db.session.get(User, rider_id)
        payer.set_transaction_pin("4826", session=db.session)
        db.session.commit()

        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=rider_id,
            maximum_amount="30.00",
            currency="USD",
            idempotency_key="authorized-start:" + str(invoice.id),
            transaction_pin="4826",
        )
        profile = db.session.get(DriverProfile, driver_profile_id)

        result, status = _execute_driver_trip_action(
            booking,
            profile=profile,
            action="start",
            actor=None,
        )

        assert status == 200, result
        assert result["success"] is True
        assert result["data"]["status"] == BookingStatus.IN_PROGRESS.value

        db.session.expire_all()
        persisted_booking = db.session.get(Booking, _booking_id)
        persisted_invoice = MarketplaceInvoiceService.get_invoice(invoice.id)
        persisted_authorization = db.session.get(
            MarketplaceInvoiceAuthorization, authorization.id
        )
        assert persisted_booking.status == BookingStatus.IN_PROGRESS.value
        assert persisted_invoice.status == "pending"
        assert persisted_invoice.transaction_id is None
        assert persisted_authorization.status == "active"
        assert persisted_authorization.consumed_at is None
        assert MarketplacePaymentAttempt.query.filter_by(
            invoice_id=invoice.id
        ).count() == 0
        assert TransactionModel.query.filter_by(
            client_request_id="MARKETPLACE-INVOICE-" + str(invoice.id)
        ).one_or_none() is None


def test_driver_start_is_rejected_until_wallet_has_bounded_fare_authorization(
    app, test_user
):
    from types import SimpleNamespace
    from app.transport.api.driver_routes import _execute_driver_trip_action

    with app.app_context():
        payer_id = db.session.merge(test_user).id
        _configure_wallet_methods()
        invoice = _create_invoice(
            payer_id,
            method="wallet",
            amount="25.00",
            reference="ride-start-auth-" + uuid.uuid4().hex,
        )

        booking = SimpleNamespace(
            id=uuid.uuid4(),
            user_id=payer_id,
            booking_reference="TR-FARE-AUTH-START-001",
            currency="USD",
            booking_metadata={
                "wallet_invoice_id": str(invoice.id),
                "payment_timing": "pay_on_completion",
                "ride_request_public_id": invoice.service_reference,
            },
            assigned_driver_id=987654,
        )

        result, status = _execute_driver_trip_action(
            booking,
            profile=None,
            action="start",
            actor=None,
        )

        assert status == 409
        assert result["success"] is False
        assert result["code"] == "fare_authorization_required"
        persisted = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert persisted.status == "pending"
        assert persisted.transaction_id is None


def test_assigned_rider_page_refreshes_current_wallet_fare_authorization(
    app, client
):
    from tests.test_geo_rider_tracking import (
        _rider_client,
        _seed_booking,
        _seed_driver,
        _seed_owner,
    )
    from app.extensions import db
    from app.transport.models import Booking, BookingStatus

    rider_id = _seed_owner(app, "fare_auth_assigned_page")
    driver_profile_id, _driver_code = _seed_driver(app, prefix="FAREPAGE")
    _booking_id, booking_reference = _seed_booking(
        app, rider_id, BookingStatus.ASSIGNED, driver_profile_id
    )

    with app.app_context():
        _configure_wallet_methods()
        invoice = _create_invoice(
            rider_id,
            method="wallet",
            amount="10.00",
            reference=booking_reference,
        )
        booking = Booking.query.filter_by(
            booking_reference=booking_reference,
            is_deleted=False,
        ).one()
        booking.payment_method = "wallet"
        booking.booking_metadata = {
            "wallet_invoice_id": str(invoice.id),
            "payment_timing": "pay_on_completion",
        }
        db.session.commit()
        invoice_id = invoice.id

    _rider_client(app, client, rider_id)
    response = client.get(f"/transport/rides/{booking_reference}")
    assert response.status_code == 200, response.get_data(as_text=True)
    html = response.get_data(as_text=True)

    assert 'id="bookingFareAuthorization"' in html
    assert f"/api/wallet/marketplace/invoices/{invoice_id}/fare-authorization" in html
    assert f"/api/wallet/marketplace/invoices/{invoice_id}/authorize-fare" in html
    # Prove the assigned page re-reads Wallet's authoritative state, rather
    # than relying on the state captured when the HTML was rendered.
    assert "fetch(panel.getAttribute('data-status-url')" in html
    assert "data.authorized === true" in html
    assert "Your previous Wallet fare authorization has expired" in html

