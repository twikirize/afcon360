"""Periodic Wallet marketplace beneficiary payout release."""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="wallet.release_due_marketplace_settlements")
def release_due_marketplace_settlements(limit=100):
    """Release due provider payable lines from service escrow into beneficiary Wallets."""
    from app.wallet.models.marketplace_settlement import MarketplaceSettlement
    from app.wallet.services.marketplace_settlement_service import MarketplaceSettlementService

    max_items = max(1, min(int(limit), 500))
    settlements = (
        MarketplaceSettlement.query
        .filter(
            MarketplaceSettlement.collection_method != "cash",
            MarketplaceSettlement.status.in_(("pending", "partially_released")),
        )
        .order_by(
            MarketplaceSettlement.created_at.asc(),
            MarketplaceSettlement.id.asc(),
        )
        .limit(max_items)
        .all()
    )
    commission_retried = 0
    commission_failed = 0
    for settlement in settlements:
        try:
            MarketplaceSettlementService._post_platform_commission(settlement)
            commission_retried += 1
        except Exception:
            from app.extensions import db
            db.session.rollback()
            commission_failed += 1
            logger.exception(
                "Marketplace commission transfer retry failed for settlement %s",
                settlement.id,
            )

    result = MarketplaceSettlementService.release_due_settlements(limit=max_items)
    result.update({
        "commission_settlements_checked": len(settlements),
        "commission_retried": commission_retried,
        "commission_failed": commission_failed,
    })
    logger.info("Marketplace settlement release sweep: %s", result)
    return result


@shared_task(name="wallet.reconcile_unsettled_transport_invoices")
def reconcile_unsettled_transport_invoices(limit=100):
    """Recover a settlement record if ride collection committed before settlement posting."""
    from app.transport.models import Booking, RideRequest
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
        # Request-first invoices are keyed by RideRequest.public_id;
        # legacy Booking-first invoices are keyed by Booking.booking_reference.
        booking = Booking.query.filter_by(
            booking_reference=invoice.service_reference,
            is_deleted=False,
        ).first()
        if booking is None:
            ride_request = RideRequest.query.filter_by(
                public_id=invoice.service_reference,
                is_deleted=False,
            ).first()
            if ride_request is not None:
                booking = (
                    Booking.query.filter_by(
                        ride_request_id=ride_request.id,
                        is_deleted=False,
                    )
                    .order_by(Booking.created_at.desc(), Booking.id.desc())
                    .first()
                )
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
                policy_snapshot=(
                    metadata.get("transport_settlement_policy_snapshot")
                    if isinstance(metadata.get("transport_settlement_policy_snapshot"), dict)
                    else None
                ),
            )
            created += 1
        except Exception:
            from app.extensions import db
            db.session.rollback()
            logger.exception("Could not settle Transport invoice %s", invoice.id)
    return {"created": created, "skipped": skipped, "checked": len(invoices)}

@shared_task(name="wallet.recover_transport_cash_owner_shares")
def recover_transport_cash_owner_shares(limit=100):
    """Collect trip-start-authorized cash owner shares from funded driver Wallets."""
    from app.wallet.services.marketplace_settlement_service import (
        MarketplaceSettlementService,
    )

    result = MarketplaceSettlementService.recover_cash_owner_shares_from_wallet(
        limit=max(1, min(int(limit), 500))
    )
    logger.info("Transport cash vehicle-owner Wallet recovery sweep: %s", result)
    return result

