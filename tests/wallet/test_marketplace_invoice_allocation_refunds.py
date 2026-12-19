from decimal import Decimal
from types import SimpleNamespace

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
