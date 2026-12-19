from decimal import Decimal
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
