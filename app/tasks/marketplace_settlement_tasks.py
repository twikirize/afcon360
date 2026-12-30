"""Periodic Wallet marketplace beneficiary payout release."""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="wallet.release_due_marketplace_settlements")
def release_due_marketplace_settlements(limit=100):
    """Release due provider payable lines from service escrow into beneficiary Wallets."""
    from app.wallet.services.marketplace_settlement_service import MarketplaceSettlementService

    result = MarketplaceSettlementService.release_due_settlements(limit=limit)
    logger.info("Marketplace settlement release sweep: %s", result)
    return result


@shared_task(name="wallet.reconcile_unsettled_transport_invoices")
def reconcile_unsettled_transport_invoices(limit=100):
    """Recover a settlement record if ride collection committed before settlement posting."""
    from app.transport.models import Booking
    from app.wallet.models.marketplace_invoice import MarketplaceInvoice
    from app.wallet.models.marketplace_settlement import MarketplaceSettlement
    from app.wallet.services.marketplace_settlement_service import MarketplaceSettlementService

    invoices = (
        MarketplaceInvoice.query.outerjoin(
            MarketplaceSettlement,
            MarketplaceSettlement.invoice_id == MarketplaceInvoice.id,
        )
        .filter(
            MarketplaceInvoice.service_code == "transport",
            MarketplaceInvoice.status.in_(("paid", "cash_received")),
            MarketplaceSettlement.id.is_(None),
        )
        .order_by(MarketplaceInvoice.created_at.asc())
        .limit(max(1, min(int(limit), 500)))
        .all()
    )
    created = 0
    skipped = 0
    for invoice in invoices:
        booking = Booking.query.filter_by(
            booking_reference=invoice.service_reference,
            is_deleted=False,
        ).first()
        metadata = booking.booking_metadata if booking and isinstance(booking.booking_metadata, dict) else {}
        driver_profile_id = metadata.get("completed_by_driver_profile_id")
        vehicle_id = metadata.get("completed_vehicle_id")
        if not driver_profile_id:
            skipped += 1
            continue
        try:
            MarketplaceSettlementService.settle_transport_invoice(
                invoice_id=invoice.id,
                driver_profile_id=int(driver_profile_id),
                vehicle_id=int(vehicle_id) if vehicle_id else None,
            )
            created += 1
        except Exception:
            logger.exception("Could not settle Transport invoice %s", invoice.id)
    return {"created": created, "skipped": skipped, "checked": len(invoices)}
