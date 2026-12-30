from decimal import Decimal
import pytest
from types import SimpleNamespace
import uuid

from app.wallet.models.marketplace_invoice import MarketplaceInvoice
from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService


def test_invoice_outstanding_amount_counts_positive_refund_allocations_as_refunds():
    invoice = SimpleNamespace(
        amount=Decimal("100.00"),
        status="partially_refunded",
        is_fully_paid=False,
        allocations=[
            SimpleNamespace(
                amount=Decimal("100.00"),
                allocation_metadata={"type": "payment"},
            ),
            SimpleNamespace(
                amount=Decimal("25.00"),
                allocation_metadata={"type": "refund"},
            ),
        ],
    )

    assert MarketplaceInvoice.outstanding_amount.fget(invoice) == Decimal("25.00")


def test_invoice_status_becomes_partially_refunded_for_positive_refund_allocation():
    invoice = SimpleNamespace(
        amount=Decimal("100.00"),
        status="paid",
        paid_at=None,
        allocations=[
            SimpleNamespace(
                amount=Decimal("100.00"),
                allocation_metadata={"type": "payment"},
            ),
            SimpleNamespace(
                amount=Decimal("25.00"),
                allocation_metadata={"type": "refund"},
            ),
        ],
    )

    MarketplaceInvoiceService.update_invoice_status_from_allocations(invoice)

    assert invoice.status == "partially_refunded"


def test_invoice_status_becomes_refunded_when_all_collected_funds_are_refunded():
    invoice = SimpleNamespace(
        amount=Decimal("100.00"),
        status="paid",
        paid_at=None,
        allocations=[
            SimpleNamespace(
                amount=Decimal("100.00"),
                allocation_metadata={"type": "payment"},
            ),
            SimpleNamespace(
                amount=Decimal("100.00"),
                allocation_metadata={"type": "refund"},
            ),
        ],
    )

    MarketplaceInvoiceService.update_invoice_status_from_allocations(invoice)

    assert invoice.status == "refunded"


def test_invoice_status_returns_paid_after_refund_is_fully_recollected():
    invoice = SimpleNamespace(
        amount=Decimal("100.00"),
        status="partially_refunded",
        paid_at=None,
        allocations=[
            SimpleNamespace(
                amount=Decimal("100.00"),
                allocation_metadata={"type": "payment"},
            ),
            SimpleNamespace(
                amount=Decimal("25.00"),
                allocation_metadata={"type": "refund"},
            ),
            SimpleNamespace(
                amount=Decimal("25.00"),
                allocation_metadata={"type": "payment"},
            ),
        ],
    )

    MarketplaceInvoiceService.update_invoice_status_from_allocations(invoice)

    assert invoice.status == "paid"


def test_service_invoice_policy_allows_partial_payment_at_or_above_minimum():
    invoice = SimpleNamespace(
        outstanding_amount=Decimal("100.00"),
        invoice_metadata={
            "collection_policy": {
                "allow_partial_payment": True,
                "minimum_payment_amount": "25.00",
            }
        },
    )

    assert MarketplaceInvoiceService._validated_collection_amount(
        invoice, "25.00"
    ) == Decimal("25.00")


def test_service_invoice_policy_rejects_partial_payment_below_minimum():
    import pytest
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError

    invoice = SimpleNamespace(
        outstanding_amount=Decimal("100.00"),
        invoice_metadata={
            "collection_policy": {
                "allow_partial_payment": True,
                "minimum_payment_amount": "25.00",
            }
        },
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService._validated_collection_amount(invoice, "20.00")

    assert exc.value.code == "partial_payment_below_minimum"


def test_service_invoice_policy_rejects_partial_payment_when_not_authorized():
    import pytest
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError

    invoice = SimpleNamespace(
        outstanding_amount=Decimal("100.00"),
        invoice_metadata={"collection_policy": {"allow_partial_payment": False}},
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService._validated_collection_amount(invoice, "20.00")

    assert exc.value.code == "partial_payment_not_allowed"


def test_marketplace_checkout_does_not_advertise_transport_cash_to_events(monkeypatch):
    from app.wallet.models.payment_method import PaymentMethodConfig

    cash_method = SimpleNamespace(
        method_id="cash",
        marketplace_collection_implemented=True,
        allowed_timings=["pay_on_arrival"],
        country_code="UG",
        min_amount=Decimal("0"),
        max_amount=None,
        display_name="Cash",
        provider_name="afcon360",
        supports_currency=lambda currency: True,
    )

    class FakeQuery:
        def filter_by(self, **kwargs):
            return self

        def all(self):
            return [cash_method]

    monkeypatch.setattr(PaymentMethodConfig, "query", FakeQuery())

    methods = MarketplaceInvoiceService.list_available_methods(
        payer_user_id=101,
        currency="UGX",
        amount="50000.00",
        settlement_timing="pay_on_arrival",
        service_country_code="UG",
        service_code="events",
    )

    assert methods == []


def test_marketplace_attempt_blocks_a_second_concurrent_collection_key(monkeypatch):
    import pytest
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError

    in_progress = SimpleNamespace(status="created")

    class FakeAttempts:
        def filter(self, expression):
            return self

        def first(self):
            return in_progress

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="due",
        currency="UGX",
        amount=Decimal("100.00"),
        outstanding_amount=Decimal("100.00"),
        payment_attempts=FakeAttempts(),
    )

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        classmethod(lambda cls, invoice_id, for_update=False: invoice),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.create_payment_attempt(
            invoice_id=invoice.id,
            amount="100.00",
            currency="UGX",
            payment_method="wallet",
            idempotency_key="different-checkout-key",
        )

    assert exc.value.code == "payment_attempt_in_progress"


def test_refund_pending_invoice_only_allows_same_idempotency_request():
    import pytest
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError

    invoice = SimpleNamespace(
        status="refund_pending",
        invoice_metadata={
            "pending_refund": {
                "idempotency_key": "refund-request-001",
                "amount": "25.00",
                "currency": "UGX",
                "reason": "Cancelled event",
                "initiated_by_user_id": 77,
                "original_transaction_id": None,
                "previous_status": "paid",
            }
        },
    )

    metadata, pending = MarketplaceInvoiceService._validate_refund_state(
        invoice,
        idempotency_key="refund-request-001",
        amount=Decimal("25.00"),
        currency="UGX",
        reason="Cancelled event",
        initiated_by_user_id=77,
        original_transaction_id=None,
    )
    assert metadata["pending_refund"] == pending

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService._validate_refund_state(
            invoice,
            idempotency_key="different-refund-request",
            amount=Decimal("25.00"),
            currency="UGX",
            reason="Cancelled event",
            initiated_by_user_id=77,
            original_transaction_id=None,
        )

    assert exc.value.code == "refund_in_progress"


def test_service_financial_outcome_contains_facts_but_hides_payment_rail(monkeypatch):
    from datetime import datetime, timezone

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        service_code="events",
        service_reference="ticket-order-42",
        status="partially_refunded",
        currency="UGX",
        amount=Decimal("100.00"),
        allocations=[
            SimpleNamespace(
                amount=Decimal("60.00"),
                allocation_metadata={"type": "payment", "payment_method": "wallet"},
            ),
            SimpleNamespace(
                amount=Decimal("10.00"),
                allocation_metadata={"type": "refund"},
            ),
        ],
        transaction_id=None,
        paid_at=datetime.now(timezone.utc),
        payment_method="wallet",
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda service_code, service_reference: invoice),
    )

    outcome = MarketplaceInvoiceService.get_service_financial_outcome(
        service_code="events",
        service_reference="ticket-order-42",
    )

    assert outcome == {
        "invoice_id": str(invoice.id),
        "service_code": "events",
        "service_reference": "ticket-order-42",
        "status": "partially_refunded",
        "currency": "UGX",
        "invoice_amount": "100.00",
        "amount_collected": "60.00",
        "amount_refunded": "10.00",
        "net_collected_amount": "50.00",
        "outstanding_amount": "50.00",
        "paid_at": invoice.paid_at.isoformat(),
    }
    assert "payment_method" not in outcome
    assert "provider" not in outcome
    assert "transaction_id" not in outcome



def test_transport_cash_financial_outcome_includes_safe_driver_receipt(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    import uuid

    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice_id = uuid.uuid4()
    confirmed_at = datetime(2026, 12, 30, 9, 15, tzinfo=timezone.utc)
    invoice = SimpleNamespace(
        id=invoice_id,
        service_code="transport",
        service_reference="RIDE-CASH-RECEIPT-01",
        status="cash_received",
        currency="UGX",
        amount=Decimal("100000.00"),
        paid_at=None,
        cash_received_at=confirmed_at,
        transaction_id=None,
        receipt_metadata={
            "receipt_type": "transport_driver_cash_receipt",
            "receipt_number": "TRC-" + invoice_id.hex.upper(),
            "receipt_issued_at": confirmed_at.isoformat(),
            "driver_user_id": 501,
            "driver_profile_id": 601,
            "driver_code": "DRV-RECEIPT-01",
            "confirmed_at": confirmed_at.isoformat(),
            "collection_channel": "direct_cash_to_driver",
        },
        allocations=[],
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )

    outcome = MarketplaceInvoiceService.get_service_financial_outcome(
        service_code="transport",
        service_reference=invoice.service_reference,
        invoice_id=invoice.id,
    )

    receipt = outcome["cash_receipt"]
    assert receipt == {
        "receipt_type": "transport_driver_cash_receipt",
        "receipt_number": "TRC-" + invoice_id.hex.upper(),
        "receipt_issued_at": confirmed_at.isoformat(),
        "booking_reference": invoice.service_reference,
        "amount": "100000.00",
        "currency": "UGX",
        "driver_code": "DRV-RECEIPT-01",
        "confirmed_at": confirmed_at.isoformat(),
        "collection_channel": "direct_cash_to_driver",
        "collected_by": "driver",
        "paid_to": "driver",
    }
    assert "driver_user_id" not in receipt
    assert "driver_profile_id" not in receipt


def test_service_financial_outcome_rejects_an_invoice_from_another_service(monkeypatch):
    import pytest
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        service_code="transport",
        service_reference="booking-ref-1",
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "find_invoice",
        staticmethod(lambda service_code, service_reference: invoice),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.get_service_financial_outcome(
            service_code="events",
            service_reference="booking-ref-1",
        )

    assert exc.value.code == "invoice_not_found"


def test_cancel_unpaid_marketplace_invoice_is_wallet_owned_and_idempotent(monkeypatch):
    from types import SimpleNamespace
    from app.extensions import db
    from app.wallet.models.marketplace_invoice import MarketplacePaymentAttempt
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="pending",
        amount=Decimal("50000.00"),
        outstanding_amount=Decimal("50000.00"),
        cancelled_at=None,
        receipt_metadata={},
    )
    calls = {"commits": 0, "flushes": 0, "queries": 0}

    class NoActiveAttempts:
        def filter(self, *_args, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            calls["queries"] += 1
            return None

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(MarketplacePaymentAttempt, "query", NoActiveAttempts(), raising=False)
    monkeypatch.setattr(db.session, "flush", lambda: calls.__setitem__("flushes", calls["flushes"] + 1))
    monkeypatch.setattr(db.session, "commit", lambda: calls.__setitem__("commits", calls["commits"] + 1))

    result = MarketplaceInvoiceService.cancel_unpaid_invoice(
        invoice.id,
        reason="Event purchase expired",
    )

    assert result == {
        "invoice_id": str(invoice.id),
        "status": "cancelled",
        "already_processed": False,
    }
    assert invoice.status == "cancelled"
    assert invoice.cancelled_at is not None
    assert invoice.receipt_metadata["cancellation"]["reason"] == "Event purchase expired"
    assert calls == {"commits": 1, "flushes": 1, "queries": 2}

    # A replay must not mutate the cancelled invoice or create a second audit entry.
    replay = MarketplaceInvoiceService.cancel_unpaid_invoice(
        invoice.id,
        reason="retry",
    )
    assert replay["already_processed"] is True
    assert calls == {"commits": 1, "flushes": 1, "queries": 2}


def test_cancel_unpaid_marketplace_invoice_refuses_active_payment_attempt(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.models.marketplace_invoice import MarketplacePaymentAttempt
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="pending",
        amount=Decimal("50000.00"),
        outstanding_amount=Decimal("50000.00"),
    )
    active_attempt = SimpleNamespace(status="pending")

    class ActiveAttemptQuery:
        def filter(self, *_args, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return active_attempt

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(MarketplacePaymentAttempt, "query", ActiveAttemptQuery(), raising=False)

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.cancel_unpaid_invoice(
            invoice.id,
            reason="Event purchase expired",
        )

    assert exc.value.code == "invoice_attempt_in_progress"
    assert invoice.status == "pending"


def test_cancel_unpaid_marketplace_invoice_refuses_allocated_funds(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="pending",
        amount=Decimal("50000.00"),
        outstanding_amount=Decimal("25000.00"),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.cancel_unpaid_invoice(
            invoice.id,
            reason="Event purchase expired",
        )

    assert exc.value.code == "invoice_funds_already_collected"
    assert invoice.status == "pending"


def test_cancel_unpaid_marketplace_invoice_refuses_non_payable_paid_state(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="paid",
        amount=Decimal("50000.00"),
        outstanding_amount=Decimal("0.00"),
    )
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.cancel_unpaid_invoice(
            invoice.id,
            reason="Event purchase expired",
        )

    assert exc.value.code == "invoice_not_cancellable"
    assert invoice.status == "paid"


def test_cancel_unpaid_marketplace_invoice_refuses_succeeded_unreconciled_attempt(monkeypatch):
    from types import SimpleNamespace
    from app.wallet.models.marketplace_invoice import MarketplacePaymentAttempt
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        status="pending",
        amount=Decimal("50000.00"),
        outstanding_amount=Decimal("50000.00"),
    )
    succeeded_attempt = SimpleNamespace(status="succeeded")
    query_calls = {"count": 0}

    class AttemptQuery:
        def __init__(self, attempt):
            self.attempt = attempt

        def filter(self, *_args, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            query_calls["count"] += 1
            # The first query checks created/pending/requires_action attempts;
            # the second checks succeeded attempts awaiting allocation recovery.
            return None if query_calls["count"] == 1 else self.attempt

    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        staticmethod(lambda _invoice_id, for_update=False: invoice),
    )
    monkeypatch.setattr(
        MarketplacePaymentAttempt,
        "query",
        AttemptQuery(succeeded_attempt),
        raising=False,
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.cancel_unpaid_invoice(
            invoice.id,
            reason="Event purchase expired",
        )

    assert exc.value.code == "invoice_funds_already_collected"
    assert invoice.status == "pending"
    assert query_calls["count"] == 2


def _fare_authorization_user_id(user):
    """Read the persistent identity even when a shared fixture is detached."""
    from sqlalchemy import inspect as sa_inspect

    identity = sa_inspect(user).identity
    return int(identity[0]) if identity else int(user.id)


def _new_fare_authorization_invoice(user_id, payment_method):
    from app.extensions import db

    suffix = uuid.uuid4().hex
    invoice = MarketplaceInvoice(
        id=uuid.uuid4(),
        idempotency_key=f"fare-auth-invoice-{suffix}",
        service_code="transport",
        service_reference=f"fare-auth-{suffix}",
        payer_user_id=int(user_id),
        quoted_amount=Decimal("100.00"),
        amount=Decimal("100.00"),
        currency="UGX",
        payment_method=payment_method,
        settlement_timing="pay_on_completion",
        status="pending",
        invoice_metadata={},
    )
    db.session.add(invoice)
    db.session.flush()
    return invoice


def test_fare_authorization_verifies_real_transaction_pin_and_is_idempotent(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import (
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        auth = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-pin-valid-001",
            transaction_pin="4826",
            authorization_metadata={"source": "fare_authorization_test"},
        )
        db.session.refresh(invoice)

        assert auth.authorization_method == "transaction_pin"
        assert auth.status == "active"
        assert auth.max_amount == Decimal("140.00")
        assert auth.currency == "UGX"
        assert auth.expires_at > auth.authorized_at
        assert "transaction_pin" not in auth.authorization_metadata
        assert "4826" not in str(auth.authorization_metadata)
        # Consent is not a reservation or a collection.
        assert invoice.status == "pending"
        assert invoice.transaction_id is None
        assert MarketplacePaymentAttempt.query.filter_by(invoice_id=invoice.id).count() == 0

        replay = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-pin-valid-001",
            # A lost HTTP response may be replayed with the same idempotency
            # key and terms; it must return the original consent, not create
            # a duplicate or require the PIN to be transmitted again.
        )
        assert replay.id == auth.id
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1


def test_invalid_fare_authorization_pin_persists_lockout_counter_without_consent(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                maximum_amount="120.00",
                currency="UGX",
                idempotency_key="fare-auth-pin-invalid-001",
                transaction_pin="0000",
            )

        assert exc.value.code == "transaction_pin_invalid"
        db.session.refresh(payer)
        assert payer.transaction_pin_failed_attempts == 1
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 0


def test_cash_fare_authorization_requires_explicit_consent_and_no_pin(
    app, db_session, test_user
):
    from app.extensions import db
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        invoice = _new_fare_authorization_invoice(_fare_authorization_user_id(test_user), "cash")
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=_fare_authorization_user_id(test_user),
                maximum_amount="120.00",
                currency="UGX",
                idempotency_key="fare-auth-cash-no-consent-001",
                consent_confirmed=False,
            )
        assert exc.value.code == "rider_consent_required"

        auth = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=_fare_authorization_user_id(test_user),
            maximum_amount="120.00",
            currency="UGX",
            idempotency_key="fare-auth-cash-consented-001",
            consent_confirmed=True,
        )
        assert auth.authorization_method == "explicit_consent"
        assert auth.status == "active"
        assert auth.max_amount == Decimal("120.00")
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        assert invoice.status == "pending"
        assert invoice.transaction_id is None


def test_fare_revision_cannot_exceed_authorized_ceiling_but_allows_downward_correction(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceRevision
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-cap-authorization-001",
            transaction_pin="4826",
        )
        upward = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="130.00",
            currency="UGX",
            reason_code="fare_variance",
            idempotency_key="fare-auth-cap-revision-001",
        )
        assert upward is not None
        assert upward.authorization_id is not None
        db.session.refresh(invoice)
        assert invoice.amount == Decimal("130.00")

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.revise_invoice_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                amount="145.00",
                currency="UGX",
                reason_code="fare_variance",
                idempotency_key="fare-auth-cap-revision-over-limit",
            )
        assert exc.value.code == "authorization_limit_exceeded"
        db.session.refresh(invoice)
        assert invoice.amount == Decimal("130.00")
        assert MarketplaceInvoiceRevision.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1

        downward = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="120.00",
            currency="UGX",
            reason_code="fare_correction",
            idempotency_key="fare-auth-cap-revision-downward",
        )
        assert downward is not None
        assert downward.authorization_id is None
        db.session.refresh(invoice)
        assert invoice.quoted_amount == Decimal("100.00")
        assert invoice.amount == Decimal("120.00")

def test_marketplace_invoice_original_quoted_amount_is_database_immutable(
    app, db_session, test_user
):
    from sqlalchemy.exc import IntegrityError
    from app.extensions import db

    with app.app_context():
        invoice = _new_fare_authorization_invoice(_fare_authorization_user_id(test_user), "wallet")
        db.session.commit()
        invoice_id = invoice.id

        invoice.quoted_amount = Decimal("101.00")
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

        persisted = db.session.get(MarketplaceInvoice, invoice_id)
        assert persisted.quoted_amount == Decimal("100.00")
        assert persisted.amount == Decimal("100.00")

        # The current obligation is also guarded: callers cannot update it
        # directly without first appending the matching fare revision.
        persisted.amount = Decimal("101.00")
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

        persisted = db.session.get(MarketplaceInvoice, invoice_id)
        assert persisted.quoted_amount == Decimal("100.00")
        assert persisted.amount == Decimal("100.00")


def test_marketplace_invoice_fare_revisions_are_database_append_only(
    app, db_session, test_user
):
    from sqlalchemy.exc import IntegrityError
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import (
        MarketplaceInvoiceRevision,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-append-only-auth",
            transaction_pin="4826",
        )
        revision = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="130.00",
            currency="UGX",
            reason_code="fare_variance",
            idempotency_key="fare-auth-append-only-revision",
        )
        revision_id = revision.id

        stored = db.session.get(MarketplaceInvoiceRevision, revision_id)
        stored.revision_metadata = {"tampered": True}
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

        stored = db.session.get(MarketplaceInvoiceRevision, revision_id)
        assert stored is not None
        assert stored.revision_metadata == {}
        assert stored.revised_amount == Decimal("130.00")

        db.session.delete(stored)
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

        assert MarketplaceInvoiceRevision.query.filter_by(
            id=revision_id
        ).count() == 1


def _fake_external_marketplace_method(method_id):
    return SimpleNamespace(
        method_id=method_id,
        marketplace_collection_implemented=True,
        allowed_timings=["pay_on_completion"],
        country_code="UG",
        min_amount=Decimal("0.00"),
        max_amount=Decimal("100000.00"),
        display_name="Test External Mobile Money",
        provider_name="test-provider",
        method_type="mobile_money",
        supports_currency=lambda currency: str(currency).upper() == "UGX",
    )


def test_external_marketplace_method_is_hidden_and_invoice_rejected_without_wallet_adapter(
    monkeypatch
):
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice
    from app.wallet.models.payment_method import PaymentMethodConfig
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    method_id = "test_external_" + uuid.uuid4().hex[:12]
    config = _fake_external_marketplace_method(method_id)

    class ConfigQuery:
        def filter_by(self, **_kwargs):
            return self

        def all(self):
            return [config]

    class EmptyInvoiceQuery:
        def filter_by(self, **_kwargs):
            return self

        def first(self):
            return None

    monkeypatch.setattr(PaymentMethodConfig, "query", ConfigQuery())
    monkeypatch.setattr(MarketplaceInvoice, "query", EmptyInvoiceQuery())

    assert not MarketplaceCollectionIntegrationRegistry.is_registered(method_id)
    available = MarketplaceInvoiceService.list_available_methods(
        payer_user_id=None,
        currency="UGX",
        amount="25000.00",
        settlement_timing="pay_on_completion",
        service_country_code="UG",
        payer_country_code="UG",
        service_code="transport",
    )
    assert all(method["code"] != method_id for method in available)

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.create_invoice(
            idempotency_key="unregistered-marketplace-" + uuid.uuid4().hex,
            service_code="transport",
            service_reference="ride-unregistered-" + uuid.uuid4().hex,
            payer_user_id=501,
            amount="25000.00",
            currency="UGX",
            payment_method=method_id,
            settlement_timing="pay_on_completion",
        )
    assert exc.value.code == "method_not_integrated"


def test_external_marketplace_discovery_requires_adapter_eligibility_for_exact_context(
    monkeypatch
):
    from app.wallet.models.payment_method import PaymentMethodConfig
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    method_id = "test_external_" + uuid.uuid4().hex[:12]
    config = _fake_external_marketplace_method(method_id)

    class ConfigQuery:
        def filter_by(self, **_kwargs):
            return self

        def all(self):
            return [config]

    class Adapter:
        available = False

        def __init__(self):
            self.contexts = []

        def is_available(self, **context):
            self.contexts.append(context)
            return self.available

        def collect_invoice(self, **_kwargs):
            raise AssertionError("Discovery must never initiate a collection")

        def verify_collection(self, **_kwargs):
            return False

        def verify_terminal_outcome(self, **_kwargs):
            return False

    adapter = Adapter()
    monkeypatch.setattr(PaymentMethodConfig, "query", ConfigQuery())
    MarketplaceCollectionIntegrationRegistry.unregister(method_id)
    MarketplaceCollectionIntegrationRegistry.register(method_id, adapter)
    try:
        context = {
            "payer_user_id": 777,
            "currency": "UGX",
            "amount": Decimal("25000.00"),
            "settlement_timing": "pay_on_completion",
            "service_country_code": "UG",
            "payer_country_code": "KE",
            "service_code": "transport",
        }
        hidden = MarketplaceInvoiceService.list_available_methods(**context)
        assert all(method["code"] != method_id for method in hidden)
        assert adapter.contexts[-1] == context

        adapter.available = True
        visible = MarketplaceInvoiceService.list_available_methods(**context)
        selected = [method for method in visible if method["code"] == method_id]
        assert len(selected) == 1
        assert selected[0]["requires_fare_authorization"] is True
        assert selected[0]["requires_transaction_pin"] is True
        assert selected[0]["metadata"] == {
            "currency": "UGX",
            "settlement_timing": "pay_on_completion",
            "service_country_code": "UG",
            "payer_country_code": "KE",
        }
        # Discovery is a read-only capability check, never a charge attempt.
        assert MarketplaceCollectionIntegrationRegistry.is_registered(method_id)
    finally:
        MarketplaceCollectionIntegrationRegistry.unregister(method_id)


def test_fare_authorization_renewal_revokes_prior_active_consent(
    app, db_session, test_user
):
    from datetime import datetime, timezone
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        first = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="130.00",
            currency="UGX",
            idempotency_key="fare-auth-renew-first-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )
        second = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="150.00",
            currency="UGX",
            idempotency_key="fare-auth-renew-second-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )

        db.session.refresh(first)
        assert first.status == "revoked"
        assert first.revoked_at is not None
        assert second.status == "active"
        assert second.max_amount == Decimal("150.00")
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id, status="active"
        ).count() == 1
        assert MarketplaceInvoiceService.require_fare_authorization(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="150.00",
            required_method="transaction_pin",
        ).id == second.id


def test_expired_fare_authorization_is_persisted_and_cannot_unlock_trip_start(
    app, db_session, test_user
):
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        authorization = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-expiry-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )
        authorization.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.require_fare_authorization(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                amount="100.00",
                required_method="transaction_pin",
            )
        assert exc.value.code == "fare_authorization_expired"

        db.session.refresh(authorization)
        assert authorization.status == "expired"
        assert authorization.consumed_at is None
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id, status="active"
        ).count() == 0
        persisted = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert persisted.status == "pending"
        assert persisted.transaction_id is None

def test_invoice_amount_guard_cannot_reuse_a_historical_matching_revision(
    app, db_session, test_user
):
    from sqlalchemy.exc import IntegrityError
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()

        MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="150.00",
            currency="UGX",
            idempotency_key="fare-auth-historical-replay-auth-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )
        first = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="130.00",
            currency="UGX",
            reason_code="fare_variance",
            idempotency_key="fare-auth-historical-replay-up-" + uuid.uuid4().hex,
        )
        second = MarketplaceInvoiceService.revise_invoice_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            amount="100.00",
            currency="UGX",
            reason_code="fare_correction",
            idempotency_key="fare-auth-historical-replay-down-" + uuid.uuid4().hex,
        )

        assert first.db_transaction_id != second.db_transaction_id
        persisted = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert persisted.amount == Decimal("100.00")

        # The old 100 -> 130 revision exists, but a new transaction cannot
        # reuse it to make the same unaudited amount change a second time.
        persisted.amount = Decimal("130.00")
        with pytest.raises(IntegrityError):
            db.session.flush()
        db.session.rollback()

        persisted = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert persisted.amount == Decimal("100.00")


def test_fare_authorization_rejects_currency_mismatch_without_creating_consent(
    app, db_session, test_user
):
    from app.extensions import db
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer_id = _fare_authorization_user_id(test_user)
        invoice = _new_fare_authorization_invoice(payer_id, "wallet")
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer_id,
                maximum_amount="140.00",
                currency="USD",
                idempotency_key="fare-auth-currency-mismatch-" + uuid.uuid4().hex,
                transaction_pin="4826",
            )
        assert exc.value.code == "currency_mismatch"
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 0


def test_fare_authorization_gate_rejects_wrong_selected_payment_method(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()
        MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-method-match-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.require_fare_authorization(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                amount="100.00",
                required_method="explicit_consent",
            )
        assert exc.value.code == "authorization_method_mismatch"


def test_fare_authorization_idempotency_key_cannot_be_reused_with_changed_terms(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import MarketplaceInvoiceAuthorization
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()
        key = "fare-auth-changed-terms-" + uuid.uuid4().hex

        original = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key=key,
            transaction_pin="4826",
        )
        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                maximum_amount="145.00",
                currency="UGX",
                idempotency_key=key,
            )
        assert exc.value.code == "authorization_idempotency_conflict"
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id
        ).count() == 1
        persisted = MarketplaceInvoiceService.get_invoice(invoice.id)
        assert persisted.amount == Decimal("100.00")
        assert original.status == "active"

def _fake_external_attempt_service(monkeypatch, *, method="test_external", status="created"):
    from types import SimpleNamespace
    from app.wallet.models.marketplace_invoice import MarketplacePaymentAttempt
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    attempt = SimpleNamespace(
        id=uuid.uuid4(),
        invoice_id=uuid.uuid4(),
        status=status,
        payment_method=method,
        attempt_metadata={},
        provider_reference="provider-ref-001",
        error_code=None,
        error_message=None,
        completed_at=None,
        invoice=None,
    )
    invoice = SimpleNamespace(id=attempt.invoice_id, status="due")
    attempt.invoice = invoice

    class AttemptQuery:
        def filter_by(self, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return attempt

    monkeypatch.setattr(MarketplacePaymentAttempt, "query", AttemptQuery())
    monkeypatch.setattr(
        MarketplaceInvoiceService,
        "get_invoice",
        classmethod(lambda cls, invoice_id, for_update=False: invoice),
    )
    return attempt, invoice


def test_external_terminal_attempt_cannot_be_marked_without_registered_verifier(
    monkeypatch
):
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    attempt, _invoice = _fake_external_attempt_service(monkeypatch)
    monkeypatch.setattr(
        MarketplaceCollectionIntegrationRegistry,
        "get",
        classmethod(lambda cls, method_id: None),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.complete_payment_attempt(
            attempt_id=attempt.id,
            status="failed",
            error_code="PROVIDER_DECLINED",
            commit=False,
        )
    assert exc.value.code == "provider_outcome_verification_unavailable"
    assert attempt.status == "created"
    assert attempt.completed_at is None


def test_external_terminal_attempt_requires_definitive_provider_verification(
    monkeypatch
):
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    attempt, _invoice = _fake_external_attempt_service(monkeypatch)

    class Adapter:
        def verify_terminal_outcome(self, **_kwargs):
            return False

    monkeypatch.setattr(
        MarketplaceCollectionIntegrationRegistry,
        "get",
        classmethod(lambda cls, method_id: Adapter()),
    )

    with pytest.raises(MarketplaceInvoiceError) as exc:
        MarketplaceInvoiceService.complete_payment_attempt(
            attempt_id=attempt.id,
            status="failed",
            error_code="PROVIDER_TIMEOUT",
            commit=False,
        )
    assert exc.value.code == "provider_outcome_unverified"
    assert attempt.status == "created"
    assert attempt.completed_at is None


def test_verified_external_terminal_attempt_records_provider_proof(
    monkeypatch
):
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    attempt, invoice = _fake_external_attempt_service(monkeypatch)
    received = {}

    class Adapter:
        def verify_terminal_outcome(self, **kwargs):
            received.update(kwargs)
            return True

    monkeypatch.setattr(
        MarketplaceCollectionIntegrationRegistry,
        "get",
        classmethod(lambda cls, method_id: Adapter()),
    )

    result = MarketplaceInvoiceService.complete_payment_attempt(
        attempt_id=attempt.id,
        status="failed",
        error_code="PROVIDER_DECLINED",
        provider_reference="provider-ref-final",
        commit=False,
    )
    assert result["status"] == "failed"
    assert invoice.status == "due"
    assert received["invoice"] is invoice
    assert received["attempt"] is attempt
    assert received["status"] == "failed"
    assert received["provider_reference"] == "provider-ref-final"
    assert attempt.status == "failed"
    assert attempt.completed_at is not None
    assert attempt.provider_reference == "provider-ref-final"
    assert attempt.attempt_metadata["provider_terminal_outcome_verification"]["verified"] is True
    assert attempt.attempt_metadata["provider_terminal_outcome_verification"]["status"] == "failed"


def test_external_pending_attempt_does_not_require_terminal_verification(
    monkeypatch
):
    from app.wallet.services.marketplace_collection_registry import (
        MarketplaceCollectionIntegrationRegistry,
    )
    from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService

    attempt, invoice = _fake_external_attempt_service(monkeypatch)
    calls = []

    class Adapter:
        def verify_terminal_outcome(self, **_kwargs):
            calls.append(True)
            return False

    monkeypatch.setattr(
        MarketplaceCollectionIntegrationRegistry,
        "get",
        classmethod(lambda cls, method_id: Adapter()),
    )

    result = MarketplaceInvoiceService.complete_payment_attempt(
        attempt_id=attempt.id,
        status="pending",
        error_code="PROVIDER_TIMEOUT",
        commit=False,
    )
    assert result["status"] == "pending"
    assert attempt.status == "pending"
    assert attempt.completed_at is None
    assert calls == []
    assert invoice.status == "due"


def test_fare_authorization_cannot_be_replaced_while_payment_attempt_is_unresolved(
    app, db_session, test_user
):
    from app.extensions import db
    from app.identity.models.user import User
    from app.wallet.models.marketplace_invoice import (
        MarketplaceInvoiceAuthorization,
        MarketplacePaymentAttempt,
    )
    from app.wallet.services.marketplace_invoice_service import (
        MarketplaceInvoiceError,
        MarketplaceInvoiceService,
    )

    with app.app_context():
        payer = db.session.get(User, _fare_authorization_user_id(test_user))
        payer.set_transaction_pin("4826", session=db.session)
        invoice = _new_fare_authorization_invoice(payer.id, "wallet")
        db.session.commit()
        active = MarketplaceInvoiceService.authorize_fare_amount(
            invoice_id=invoice.id,
            payer_user_id=payer.id,
            maximum_amount="140.00",
            currency="UGX",
            idempotency_key="fare-auth-unresolved-original-" + uuid.uuid4().hex,
            transaction_pin="4826",
        )
        attempt = MarketplacePaymentAttempt(
            invoice_id=invoice.id,
            attempt_number=1,
            amount=Decimal("100.00"),
            currency="UGX",
            payment_method="wallet",
            status="pending",
            idempotency_key="fare-auth-unresolved-attempt-" + uuid.uuid4().hex,
            attempt_metadata={},
        )
        db.session.add(attempt)
        db.session.commit()

        with pytest.raises(MarketplaceInvoiceError) as exc:
            MarketplaceInvoiceService.authorize_fare_amount(
                invoice_id=invoice.id,
                payer_user_id=payer.id,
                maximum_amount="160.00",
                currency="UGX",
                idempotency_key="fare-auth-unresolved-replacement-" + uuid.uuid4().hex,
                transaction_pin="4826",
            )
        assert exc.value.code == "payment_attempt_in_progress"

        db.session.refresh(active)
        assert active.status == "active"
        assert active.max_amount == Decimal("140.00")
        assert MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id, status="active"
        ).count() == 1
        persisted_attempt = db.session.get(MarketplacePaymentAttempt, attempt.id)
        assert persisted_attempt.status == "pending"

