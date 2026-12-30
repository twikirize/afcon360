"""Wallet-owned marketplace beneficiary settlement and payout lifecycle.

The service never invents collection: it only distributes a verified Wallet
invoice or records an authenticated Transport cash receipt. Electronic
beneficiary amounts remain represented as liabilities against the service
escrow until their configured release time. Cash amounts never enter escrow.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from sqlalchemy import and_

from app.extensions import db
from app.wallet.models.ledger import AccountModel
from app.wallet.models.marketplace_invoice import (
    MarketplaceAllocation,
    MarketplaceInvoice,
    MarketplacePaymentAttempt,
)
from app.wallet.models.marketplace_settlement import (
    MarketplaceSettlement,
    MarketplaceSettlementLine,
)

logger = logging.getLogger(__name__)
_CENT = Decimal("0.01")
_ALLOWED_SCHEDULES = {"instant", "daily", "weekly", "biweekly", "deferred", "manual"}


class MarketplaceSettlementError(ValueError):
    """Stable error for an invalid or unreconciled settlement instruction."""


def calculate_transport_distribution(
    gross_amount: Any,
    commission_rate: Any,
    driver_revenue_share_pct: Any = None,
) -> Dict[str, Decimal]:
    """Calculate a conserving fare split; vehicle share applies to provider net."""
    gross = Decimal(str(gross_amount)).quantize(_CENT, rounding=ROUND_HALF_UP)
    rate = Decimal(str(commission_rate))
    if gross <= 0 or rate < 0 or rate > 100:
        raise MarketplaceSettlementError("Invalid gross amount or commission rate.")
    commission = (gross * rate / Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)
    provider_net = gross - commission
    share = Decimal("100") if driver_revenue_share_pct is None else Decimal(
        str(driver_revenue_share_pct)
    )
    if share < 0 or share > 100:
        raise MarketplaceSettlementError("Driver revenue share must be between 0 and 100.")
    driver_amount = (provider_net * share / Decimal("100")).quantize(
        _CENT, rounding=ROUND_HALF_UP
    )
    owner_amount = provider_net - driver_amount
    if commission + driver_amount + owner_amount != gross:
        raise MarketplaceSettlementError("Settlement distribution does not conserve the fare.")
    return {
        "gross_amount": gross,
        "commission_rate": rate,
        "commission_amount": commission,
        "provider_net_amount": provider_net,
        "driver_amount": driver_amount,
        "owner_amount": owner_amount,
        "driver_revenue_share_pct": share,
    }


class MarketplaceSettlementService:
    """Post and release Wallet-owned marketplace beneficiary obligations."""

    @staticmethod
    def _release_at(schedule: str, now: datetime, delay_days: Optional[int] = None):
        schedule = str(schedule or "weekly").strip().lower()
        if schedule not in _ALLOWED_SCHEDULES:
            raise MarketplaceSettlementError("Unsupported marketplace payout schedule.")
        if schedule == "instant":
            return now
        if schedule == "daily":
            return now + timedelta(days=1)
        if schedule == "weekly":
            return now + timedelta(days=7)
        if schedule == "biweekly":
            return now + timedelta(days=14)
        if schedule == "deferred":
            if delay_days is None or int(delay_days) < 1 or int(delay_days) > 90:
                raise MarketplaceSettlementError("Deferred payout requires a delay of 1–90 days.")
            return now + timedelta(days=int(delay_days))
        return None  # manual release is an explicit operator action

    @classmethod
    def _platform_revenue_account(cls, currency: str):
        from sqlalchemy import text
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )

        normalized_currency = str(currency).upper()
        escrow = MarketplaceInvoiceService._get_service_escrow_account(
            "transport", normalized_currency
        )
        marker = {"purpose": "marketplace_commission", "service_type": "transport"}

        # Serialize provisioning and inspect held/closed accounts as well.
        # A finance hold must never be bypassed by silently creating a new
        # revenue destination for the same service and currency.
        lock_key = f"wallet-marketplace-revenue:transport:{normalized_currency}"
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": lock_key},
        )
        accounts = (
            AccountModel.query.filter(
                AccountModel.owner_type == "platform",
                AccountModel.platform_account.is_(True),
                AccountModel.account_type == "revenue",
                AccountModel.currency == normalized_currency,
                AccountModel.extra_data.contains(marker),
            )
            .order_by(AccountModel.created_at.asc(), AccountModel.id.asc())
            .with_for_update()
            .all()
        )
        if len(accounts) > 1:
            raise MarketplaceSettlementError(
                "Multiple Transport commission revenue accounts exist for this currency; finance reconciliation is required."
            )
        if accounts:
            account = accounts[0]
            if (
                str(getattr(account.status, "value", account.status)).lower() != "active"
                or bool(account.is_frozen)
            ):
                raise MarketplaceSettlementError(
                    "The Transport commission revenue account is frozen or unavailable; commission remains in escrow."
                )
            return account

        account = AccountModel(
            user_id=int(escrow.user_id),
            owner_type="platform",
            platform_account=True,
            account_type="revenue",
            account_name=f"Transport Commission {normalized_currency}",
            account_description="Wallet-owned Transport marketplace commission revenue subledger.",
            currency=normalized_currency,
            status="active",
            is_frozen=False,
            verified=True,
            extra_data=marker,
        )
        db.session.add(account)
        db.session.commit()
        return account

    @staticmethod
    def _user_wallet(user_id: int, currency: str):
        normalized_currency = str(currency).upper()
        existing_accounts = (
            AccountModel.query.filter_by(
                user_id=int(user_id),
                owner_type="user",
                currency=normalized_currency,
                account_type="user_wallet",
            )
            .order_by(AccountModel.created_at.asc(), AccountModel.id.asc())
            .with_for_update()
            .all()
        )
        if len(existing_accounts) > 1:
            raise MarketplaceSettlementError(
                "The beneficiary has multiple Wallet accounts for this currency; payout requires reconciliation."
            )
        if existing_accounts:
            account = existing_accounts[0]
            if (
                str(getattr(account.status, "value", account.status)).lower() != "active"
                or bool(account.is_frozen)
            ):
                raise MarketplaceSettlementError(
                    "The beneficiary Wallet is frozen or unavailable; earnings remain in escrow."
                )
            return account

        # A missing Wallet may be provisioned for future beneficiary credits,
        # but a frozen/closed account is never bypassed with a fresh account.
        account = AccountModel(
            user_id=int(user_id),
            owner_type="user",
            platform_account=False,
            account_type="user_wallet",
            account_name=f"Wallet {normalized_currency} {int(user_id)}",
            currency=normalized_currency,
            status="active",
            is_frozen=False,
            extra_data={"created_for_marketplace_payout": True},
        )
        db.session.add(account)
        db.session.commit()
        return account

    @classmethod
    def settle_transport_invoice(
        cls,
        *,
        invoice_id: Any,
        driver_profile_id: int,
        vehicle_id: Optional[int] = None,
        payout_schedule: Optional[str] = None,
        release_delay_days: Optional[int] = None,
        policy_snapshot: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Snapshot fare obligations, collect commission, and queue provider payouts.

        Digital collections distribute only after Wallet has marked the invoice
        paid with its canonical transaction. Cash receipts create receivables;
        they do not create ledger movements or counterfeit escrow funds.
        """
        from app.transport.models import DriverProfile, VehicleContract
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )

        invoice = MarketplaceInvoiceService.get_invoice(invoice_id, for_update=True)
        if str(invoice.service_code).lower() != "transport":
            raise MarketplaceSettlementError("Only Transport invoices are accepted here.")
        method = str(invoice.payment_method or "").lower()
        is_cash = method == "cash" and invoice.status == "cash_received"
        is_digital = invoice.status == "paid" and invoice.transaction_id is not None
        if not (is_cash or is_digital):
            raise MarketplaceSettlementError(
                "Settlement requires a verified paid invoice or confirmed physical cash receipt."
            )

        profile = db.session.get(DriverProfile, int(driver_profile_id))
        if profile is None or profile.is_deleted or not profile.user_id:
            raise MarketplaceSettlementError("The completed ride driver could not be resolved.")

        # A paid invoice status alone is not sufficient proof for a beneficiary
        # payout. Every allocation must be backed by its exact successful Wallet
        # attempt and canonical ledger transfer into the Transport escrow.
        if is_digital:
            from app.wallet.models.transaction import TransactionModel

            escrow = MarketplaceInvoiceService._get_service_escrow_account(
                "transport", invoice.currency
            )
            allocations = MarketplaceAllocation.query.filter_by(
                invoice_id=invoice.id
            ).all()
            successful_attempts = MarketplacePaymentAttempt.query.filter_by(
                invoice_id=invoice.id,
                status="succeeded",
            ).all()
            attempt_by_id = {str(attempt.id): attempt for attempt in successful_attempts}
            allocation_total = sum(
                (Decimal(str(row.amount)) for row in allocations),
                Decimal("0"),
            ).quantize(_CENT)
            final_transaction = TransactionModel.query.filter_by(
                id=invoice.transaction_id
            ).first()
            final_allocation = next(
                (
                    row for row in allocations
                    if final_transaction is not None
                    and row.transaction_id == final_transaction.id
                ),
                None,
            )
            all_allocations_verified = bool(allocations)
            for allocation in allocations:
                allocation_metadata = (
                    allocation.allocation_metadata
                    if isinstance(allocation.allocation_metadata, dict) else {}
                )
                attempt = attempt_by_id.get(
                    str(allocation_metadata.get("payment_attempt_id") or "")
                )
                transaction = TransactionModel.query.filter_by(
                    id=allocation.transaction_id
                ).first()
                attempt_metadata = (
                    attempt.attempt_metadata
                    if attempt is not None and isinstance(attempt.attempt_metadata, dict)
                    else {}
                )
                transaction_metadata = (
                    transaction.tx_metadata
                    if transaction is not None and isinstance(transaction.tx_metadata, dict)
                    else {}
                )
                valid_allocation = (
                    attempt is not None
                    and transaction is not None
                    and str(getattr(transaction.status, "value", transaction.status)).lower() == "completed"
                    and str(getattr(transaction.tx_type, "value", transaction.tx_type)).lower() == "transfer"
                    and Decimal(str(transaction.amount)).quantize(_CENT)
                        == Decimal(str(allocation.amount)).quantize(_CENT)
                    and Decimal(str(attempt.amount)).quantize(_CENT)
                        == Decimal(str(allocation.amount)).quantize(_CENT)
                    and str(transaction.currency).upper() == str(invoice.currency).upper()
                    and str(allocation.currency).upper() == str(invoice.currency).upper()
                    and str(attempt.currency).upper() == str(invoice.currency).upper()
                    and int(transaction.user_id or 0) == int(invoice.payer_user_id)
                    and int(transaction.recipient_user_id or 0) == int(escrow.user_id)
                    and str(attempt.payment_method or "").lower()
                        == str(allocation_metadata.get("payment_method") or "").lower()
                    and str(attempt_metadata.get("canonical_transaction_id") or "")
                        == str(transaction.id)
                    and str(transaction_metadata.get("marketplace_invoice_id") or "")
                        == str(invoice.id)
                    and transaction_metadata.get("service_code") == "transport"
                    and transaction_metadata.get("service_reference") == invoice.service_reference
                    and transaction_metadata.get("escrow_account_id") == str(escrow.id)
                    and transaction_metadata.get("payment_attempt_id") == str(attempt.id)
                )
                if not valid_allocation:
                    all_allocations_verified = False
                    break

            if (
                final_transaction is None
                or final_allocation is None
                or not all_allocations_verified
                or allocation_total != Decimal(str(invoice.amount)).quantize(_CENT)
            ):
                raise MarketplaceSettlementError(
                    "The invoice does not have a fully allocated, verified Wallet collection in Hailing escrow."
                )
        else:
            receipt = invoice.receipt_metadata if isinstance(invoice.receipt_metadata, dict) else {}
            try:
                receipt_driver_profile_id = int(receipt.get("driver_profile_id") or 0)
                receipt_driver_user_id = int(invoice.cash_received_by_user_id or 0)
            except (TypeError, ValueError):
                receipt_driver_profile_id = 0
                receipt_driver_user_id = 0
            if (
                receipt_driver_profile_id != int(profile.id)
                or receipt_driver_user_id != int(profile.user_id)
                or receipt.get("collection_channel") != "direct_cash_to_driver"
            ):
                raise MarketplaceSettlementError(
                    "The Wallet cash receipt does not identify this ride's assigned driver."
                )
        existing = MarketplaceSettlement.query.filter_by(invoice_id=invoice.id).first()
        if existing is not None:
            if not is_cash:
                cls._post_platform_commission(existing)
                cls.release_due_settlements(limit=100, settlement_id=existing.id)
            return cls._serialize(existing)

        trip_policy = policy_snapshot if isinstance(policy_snapshot, dict) else {}
        if trip_policy:
            if (
                int(trip_policy.get("driver_profile_id") or 0) != int(profile.id)
                or int(trip_policy.get("driver_user_id") or 0) != int(profile.user_id)
            ):
                raise MarketplaceSettlementError(
                    "The ride-start settlement policy does not match the completing driver."
                )
            snapshot_vehicle_id = trip_policy.get("vehicle_id")
            if (
                vehicle_id is not None
                and snapshot_vehicle_id is not None
                and int(vehicle_id) != int(snapshot_vehicle_id)
            ):
                raise MarketplaceSettlementError(
                    "The ride-start vehicle contract does not match the completed ride."
                )
            vehicle_id = int(snapshot_vehicle_id) if snapshot_vehicle_id is not None else vehicle_id

        rate = (
            trip_policy.get("commission_rate")
            if trip_policy else profile.commission_rate
        )
        rate = Decimal(str(rate if rate is not None else "15.00"))
        if not rate.is_finite() or rate < 0 or rate > 100:
            raise MarketplaceSettlementError(
                "The snapshotted Transport commission rate is invalid."
            )
        owner_user_id = None
        driver_share_pct = Decimal("100")
        contract_snapshot = None
        snapshotted_contract = (
            trip_policy.get("vehicle_contract")
            if isinstance(trip_policy.get("vehicle_contract"), dict) else None
        )
        if snapshotted_contract is not None:
            contract_type = str(snapshotted_contract.get("contract_type") or "").lower()
            contract_status = str(snapshotted_contract.get("status") or "").lower()
            contract_owner_id = int(snapshotted_contract.get("owner_user_id") or 0)
            if (
                contract_status == "active"
                and contract_type == "revenue_split"
                and contract_owner_id
                and contract_owner_id != int(profile.user_id)
            ):
                owner_user_id = contract_owner_id
                driver_share_pct = Decimal(str(
                    snapshotted_contract.get("driver_revenue_share_pct")
                ))
                contract_snapshot = {
                    **snapshotted_contract,
                    "calculation_base": "provider_net_after_platform_commission",
                }
        elif vehicle_id is not None:
            # Legacy booking path without a trip-start snapshot. Use the
            # currently active contract only for old completed rides.
            contract = (
                VehicleContract.query.filter_by(
                    vehicle_id=int(vehicle_id),
                    driver_id=int(profile.id),
                    is_deleted=False,
                )
                .order_by(VehicleContract.start_date.desc())
                .first()
            )
            if contract is not None:
                contract_status = str(getattr(contract.status, "value", contract.status)).lower()
                contract_type = str(getattr(contract.contract_type, "value", contract.contract_type)).lower()
                if (
                    contract_status == "active"
                    and contract_type == "revenue_split"
                    and int(contract.owner_id) != int(profile.user_id)
                ):
                    owner_user_id = int(contract.owner_id)
                    driver_share_pct = Decimal(str(contract.driver_revenue_share_pct))
                    contract_snapshot = {
                        "contract_id": int(contract.id),
                        "contract_type": contract_type,
                        "driver_revenue_share_pct": str(driver_share_pct),
                        "owner_user_id": owner_user_id,
                        "calculation_base": "provider_net_after_platform_commission",
                        "source": "legacy_completion_time_fallback",
                    }

        split = calculate_transport_distribution(
            invoice.amount,
            rate,
            driver_share_pct,
        )

        # Prior cash obligations are recovered only from this driver's share
        # of a later digital ride. The new ride's platform commission and the
        # current vehicle owner's contractual share are never reduced.
        cash_commission_offsets = []
        cash_commission_offset_total = Decimal("0.00")
        cash_owner_share_offsets = []
        cash_owner_share_offset_total = Decimal("0.00")
        driver_amount_after_offsets = split["driver_amount"]

        if is_digital and driver_amount_after_offsets > 0:
            outstanding_cash_commission = (
                MarketplaceSettlementLine.query
                .join(
                    MarketplaceSettlement,
                    MarketplaceSettlement.id == MarketplaceSettlementLine.settlement_id,
                )
                .filter(
                    MarketplaceSettlement.service_code == "transport",
                    MarketplaceSettlement.collection_method == "cash",
                    MarketplaceSettlementLine.debtor_user_id == int(profile.user_id),
                    MarketplaceSettlementLine.line_type == "platform_commission",
                    MarketplaceSettlementLine.currency == str(invoice.currency).upper(),
                    MarketplaceSettlementLine.status == "receivable",
                )
                .order_by(
                    MarketplaceSettlementLine.created_at.asc(),
                    MarketplaceSettlementLine.id.asc(),
                )
                .with_for_update()
                .all()
            )
            for debt_line in outstanding_cash_commission:
                debt_metadata = (
                    debt_line.metadata_json
                    if isinstance(debt_line.metadata_json, dict) else {}
                )
                # An existing digital settlement already reserved this receivable.
                if debt_metadata.get("cash_recovery_reserved_by_settlement_id"):
                    continue
                remaining_driver_share = (
                    split["driver_amount"] - cash_commission_offset_total
                    - cash_owner_share_offset_total
                ).quantize(_CENT)
                if remaining_driver_share <= 0:
                    break
                debt_amount = Decimal(str(debt_line.amount)).quantize(_CENT)
                offset_amount = min(debt_amount, remaining_driver_share).quantize(_CENT)
                if offset_amount <= 0:
                    continue
                cash_commission_offsets.append({
                    "line_id": str(debt_line.id),
                    "invoice_id": str(debt_line.settlement.invoice_id),
                    "settlement_id": str(debt_line.settlement_id),
                    "amount": format(offset_amount, "f"),
                })
                cash_commission_offset_total += offset_amount

            # Pay older unpaid fleet-owner cash shares from the same driver's
            # remaining digital share. Do not touch the current ride's owner
            # allocation, nor a physical handover already awaiting confirmation.
            outstanding_cash_owner_shares = (
                MarketplaceSettlementLine.query
                .join(
                    MarketplaceSettlement,
                    MarketplaceSettlement.id == MarketplaceSettlementLine.settlement_id,
                )
                .filter(
                    MarketplaceSettlement.service_code == "transport",
                    MarketplaceSettlement.collection_method == "cash",
                    MarketplaceSettlementLine.debtor_user_id == int(profile.user_id),
                    MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
                    MarketplaceSettlementLine.currency == str(invoice.currency).upper(),
                    MarketplaceSettlementLine.status == "cash_due_from_driver",
                    MarketplaceSettlementLine.beneficiary_user_id.is_not(None),
                )
                .order_by(
                    MarketplaceSettlementLine.created_at.asc(),
                    MarketplaceSettlementLine.id.asc(),
                )
                .with_for_update()
                .all()
            )
            for debt_line in outstanding_cash_owner_shares:
                debt_metadata = (
                    debt_line.metadata_json
                    if isinstance(debt_line.metadata_json, dict) else {}
                )
                # A handover declaration or another digital ride must be resolved
                # first; never reserve or deduct the same physical cash twice.
                if (
                    debt_metadata.get("cash_recovery_reserved_by_settlement_id")
                    or debt_metadata.get("cash_handover")
                ):
                    continue
                remaining_driver_share = (
                    split["driver_amount"] - cash_commission_offset_total
                    - cash_owner_share_offset_total
                ).quantize(_CENT)
                if remaining_driver_share <= 0:
                    break
                debt_amount = Decimal(str(debt_line.amount)).quantize(_CENT)
                offset_amount = min(debt_amount, remaining_driver_share).quantize(_CENT)
                if offset_amount <= 0:
                    continue
                cash_owner_share_offsets.append({
                    "line_id": str(debt_line.id),
                    "invoice_id": str(debt_line.settlement.invoice_id),
                    "settlement_id": str(debt_line.settlement_id),
                    "beneficiary_user_id": int(debt_line.beneficiary_user_id),
                    "amount": format(offset_amount, "f"),
                })
                cash_owner_share_offset_total += offset_amount

            driver_amount_after_offsets = (
                split["driver_amount"]
                - cash_commission_offset_total
                - cash_owner_share_offset_total
            ).quantize(_CENT)

        payout_policy = profile.driver_metadata if isinstance(profile.driver_metadata, dict) else {}
        schedule = str(
            payout_schedule
            or trip_policy.get("payout_schedule")
            or payout_policy.get("payout_schedule")
            or "weekly"
        ).lower()
        delay_days = (
            release_delay_days
            if release_delay_days is not None
            else trip_policy.get("payout_delay_days")
            if trip_policy.get("payout_delay_days") is not None
            else payout_policy.get("payout_delay_days")
        )
        now = datetime.now(timezone.utc)
        release_at = cls._release_at(schedule, now, delay_days)
        settlement = MarketplaceSettlement(
            invoice_id=invoice.id,
            service_code="transport",
            service_reference=invoice.service_reference,
            collection_method=method,
            currency=str(invoice.currency).upper(),
            gross_amount=split["gross_amount"],
            commission_rate=split["commission_rate"],
            commission_amount=split["commission_amount"],
            provider_net_amount=split["provider_net_amount"],
            payout_schedule=schedule,
            status=(
                "cash_commission_due"
                if is_cash and split["commission_amount"] > 0
                else "cash_owner_share_due"
                if is_cash and owner_user_id is not None and split["owner_amount"] > 0
                else "cash_recorded"
                if is_cash
                else "pending"
            ),
            policy_snapshot={
                "driver_profile_id": int(profile.id),
                "driver_user_id": int(profile.user_id),
                "vehicle_id": int(vehicle_id) if vehicle_id is not None else None,
                "platform_commission_rate": str(split["commission_rate"]),
                "driver_revenue_share_pct": str(split["driver_revenue_share_pct"]),
                "contract": contract_snapshot,
                "release_at": release_at.isoformat() if release_at else None,
                "cash_commission_offset_total": format(cash_commission_offset_total, "f"),
                "cash_commission_offsets": cash_commission_offsets,
                "cash_owner_share_offset_total": format(cash_owner_share_offset_total, "f"),
                "cash_owner_share_offsets": cash_owner_share_offsets,
                "trip_start_snapshot": trip_policy or None,
                "rounding": "ROUND_HALF_UP to 0.01; remainder assigned to vehicle owner",
            },
        )
        db.session.add(settlement)
        db.session.flush()

        for offset in cash_commission_offsets + cash_owner_share_offsets:
            try:
                reserved_line_id = uuid.UUID(str(offset["line_id"]))
            except (KeyError, ValueError, TypeError, AttributeError) as exc:
                raise MarketplaceSettlementError(
                    "Cash recovery contains an invalid original receivable reference."
                ) from exc
            original_line = (
                MarketplaceSettlementLine.query.filter_by(id=reserved_line_id)
                .with_for_update()
                .first()
            )
            original_metadata = (
                dict(original_line.metadata_json)
                if original_line is not None and isinstance(original_line.metadata_json, dict)
                else {}
            )
            expected_status = (
                "receivable"
                if offset in cash_commission_offsets
                else "cash_due_from_driver"
            )
            if (
                original_line is None
                or original_line.status != expected_status
                or int(original_line.debtor_user_id or 0) != int(profile.user_id)
                or str(original_line.currency).upper() != str(invoice.currency).upper()
                or original_metadata.get("cash_recovery_reserved_by_settlement_id")
                or original_metadata.get("cash_handover")
            ):
                raise MarketplaceSettlementError(
                    "The cash receivable changed while its digital recovery was being reserved."
                )
            original_metadata["cash_recovery_reserved_by_settlement_id"] = str(settlement.id)
            original_metadata["cash_recovery_reserved_amount"] = str(offset["amount"])
            original_line.metadata_json = original_metadata
            db.session.add(original_line)

        commission_status = "receivable" if is_cash and split["commission_amount"] > 0 else (
            "paid" if split["commission_amount"] == 0 else "pending"
        )
        if split["commission_amount"] > 0:
            db.session.add(MarketplaceSettlementLine(
                settlement_id=settlement.id,
                line_key="platform_commission",
                line_type="platform_commission",
                debtor_user_id=int(profile.user_id) if is_cash else None,
                amount=split["commission_amount"],
                currency=invoice.currency,
                status=commission_status,
                metadata_json={"rate": str(rate), "collection_method": method},
            ))
        if cash_commission_offset_total > 0:
            db.session.add(MarketplaceSettlementLine(
                settlement_id=settlement.id,
                line_key="cash_commission_recovery",
                line_type="cash_commission_recovery",
                amount=cash_commission_offset_total,
                currency=invoice.currency,
                status="pending",
                metadata_json={
                    "recovered_from_cash_ride_commission": cash_commission_offsets,
                    "collection_method": method,
                },
            ))
        for offset in cash_owner_share_offsets:
            db.session.add(MarketplaceSettlementLine(
                settlement_id=settlement.id,
                line_key=f"cash-owner-recovery:{offset['line_id']}",
                line_type="vehicle_owner_earnings",
                beneficiary_user_id=int(offset["beneficiary_user_id"]),
                amount=Decimal(str(offset["amount"])).quantize(_CENT),
                currency=invoice.currency,
                status="pending",
                release_at=release_at,
                metadata_json={
                    "cash_owner_share_recovery": True,
                    "recovered_from_cash_owner_share": [offset],
                    "collection_method": method,
                },
            ))
        if is_cash or driver_amount_after_offsets > 0:
            db.session.add(MarketplaceSettlementLine(
                settlement_id=settlement.id,
                line_key=f"driver:{int(profile.user_id)}",
                line_type="driver_earnings",
                beneficiary_user_id=int(profile.user_id),
                debtor_user_id=int(profile.user_id) if is_cash and owner_user_id else None,
                amount=split["driver_amount"] if is_cash else driver_amount_after_offsets,
                currency=invoice.currency,
                status="cash_collected" if is_cash else "pending",
                release_at=None if is_cash else release_at,
                metadata_json={
                    "driver_profile_id": int(profile.id),
                    "cash_commission_offset_amount": format(cash_commission_offset_total, "f"),
                    "cash_owner_share_offset_amount": format(cash_owner_share_offset_total, "f"),
                },
            ))
        if owner_user_id is not None and split["owner_amount"] > 0:
            db.session.add(MarketplaceSettlementLine(
                settlement_id=settlement.id,
                line_key=f"vehicle-owner:{owner_user_id}",
                line_type="vehicle_owner_earnings",
                beneficiary_user_id=owner_user_id,
                debtor_user_id=int(profile.user_id) if is_cash else None,
                amount=split["owner_amount"],
                currency=invoice.currency,
                status="cash_due_from_driver" if is_cash else "pending",
                release_at=None if is_cash else release_at,
                metadata_json={"contract": contract_snapshot or {}},
            ))
        db.session.commit()

        if is_digital:
            cls._post_platform_commission(settlement)
            cls.release_due_settlements(limit=100, settlement_id=settlement.id)
        return cls._serialize(MarketplaceSettlement.query.filter_by(id=settlement.id).first())

    @staticmethod
    def _verify_wallet_transfer(
        result: Dict[str, Any],
        *,
        request_id: str,
        sender_user_id: int,
        recipient_user_id: int,
        amount: Decimal,
        currency: str,
        settlement_line_id: Any,
    ):
        """Re-read Wallet's immutable transaction before settling a payable line."""
        import uuid
        from app.wallet.models.transaction import TransactionModel

        if (
            not isinstance(result, dict)
            or result.get("status") != "success"
            or not result.get("transaction_id")
        ):
            raise MarketplaceSettlementError("Wallet did not confirm the financial transfer.")
        try:
            transaction_id = uuid.UUID(str(result["transaction_id"]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceSettlementError("Wallet returned an invalid transaction reference.") from exc
        transaction = TransactionModel.query.filter_by(id=transaction_id).first()
        metadata = (
            transaction.tx_metadata
            if transaction is not None and isinstance(transaction.tx_metadata, dict)
            else {}
        )
        if (
            transaction is None
            or str(getattr(transaction.status, "value", transaction.status)).lower() != "completed"
            or str(getattr(transaction.tx_type, "value", transaction.tx_type)).lower() != "transfer"
            or Decimal(str(transaction.amount)).quantize(_CENT) != Decimal(str(amount)).quantize(_CENT)
            or str(transaction.currency).upper() != str(currency).upper()
            or int(transaction.user_id or 0) != int(sender_user_id)
            or int(transaction.recipient_user_id or 0) != int(recipient_user_id)
            or str(transaction.client_request_id) != str(request_id)
            or metadata.get("settlement_line_id") != str(settlement_line_id)
        ):
            raise MarketplaceSettlementError(
                "Wallet's canonical transfer does not match this settlement obligation."
            )
        return transaction_id

    @classmethod
    def _post_platform_commission(cls, settlement: MarketplaceSettlement):
        """Move current commission and any cash-commission recovery into revenue."""
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )
        from app.wallet.services.wallet_service import WalletService

        lines = (
            MarketplaceSettlementLine.query
            .filter(
                MarketplaceSettlementLine.settlement_id == settlement.id,
                MarketplaceSettlementLine.line_type.in_(
                    ("platform_commission", "cash_commission_recovery")
                ),
                MarketplaceSettlementLine.status == "pending",
            )
            .order_by(MarketplaceSettlementLine.created_at.asc())
            .all()
        )
        for line in lines:
            escrow = MarketplaceInvoiceService._get_service_escrow_account(
                settlement.service_code, settlement.currency
            )
            revenue = cls._platform_revenue_account(settlement.currency)
            request_id = f"MKT-COMMISSION-{line.id}"
            result = WalletService().transfer(
                from_account_id=str(escrow.id),
                to_account_id=str(revenue.id),
                amount=Decimal(str(line.amount)),
                currency=line.currency,
                client_request_id=request_id,
                note=(
                    f"Marketplace commission for {settlement.service_reference}"
                    if line.line_type == "platform_commission"
                    else f"Cash-ride commission recovery for {settlement.service_reference}"
                ),
                metadata={
                    "marketplace_settlement_id": str(settlement.id),
                    "marketplace_invoice_id": str(settlement.invoice_id),
                    "service_code": settlement.service_code,
                    "service_reference": settlement.service_reference,
                    "settlement_line_id": str(line.id),
                    "settlement_line_type": line.line_type,
                    "settlement_purpose": "marketplace_commission",
                },
                system_initiated=True,
                internal_settlement=True,
            )
            transaction_id = cls._verify_wallet_transfer(
                result,
                request_id=request_id,
                sender_user_id=int(escrow.user_id),
                recipient_user_id=int(revenue.user_id),
                amount=Decimal(str(line.amount)),
                currency=line.currency,
                settlement_line_id=line.id,
            )
            line.wallet_transaction_id = transaction_id
            line.status = "paid"
            line.paid_at = datetime.now(timezone.utc)
            db.session.add(line)

            if line.line_type == "cash_commission_recovery":
                line_metadata = (
                    line.metadata_json if isinstance(line.metadata_json, dict) else {}
                )
                offsets = line_metadata.get("recovered_from_cash_ride_commission") or []
                for offset in offsets:
                    try:
                        old_line_id = uuid.UUID(str(offset.get("line_id")))
                        offset_amount = Decimal(str(offset.get("amount"))).quantize(_CENT)
                    except (ValueError, TypeError, AttributeError):
                        raise MarketplaceSettlementError(
                            "Cash commission recovery contains an invalid original receivable reference."
                        )
                    old_line = MarketplaceSettlementLine.query.filter_by(
                        id=old_line_id,
                    ).with_for_update().first()
                    old_line_metadata = (
                        old_line.metadata_json
                        if old_line is not None and isinstance(old_line.metadata_json, dict)
                        else {}
                    )
                    if (
                        old_line is None
                        or old_line.line_type != "platform_commission"
                        or old_line.status != "receivable"
                        or old_line_metadata.get("cash_recovery_reserved_by_settlement_id")
                            != str(settlement.id)
                        or old_line_metadata.get("cash_recovery_reserved_amount")
                            != format(offset_amount, "f")
                        or int(old_line.debtor_user_id or 0)
                            != int(settlement.policy_snapshot.get("driver_user_id") or 0)
                        or str(old_line.currency).upper() != str(line.currency).upper()
                        or offset_amount <= 0
                        or offset_amount > Decimal(str(old_line.amount)).quantize(_CENT)
                    ):
                        raise MarketplaceSettlementError(
                            "The original cash commission receivable no longer matches the recovery allocation."
                        )
                    old_line_amount = Decimal(str(old_line.amount)).quantize(_CENT)
                    old_line.status = (
                        "paid" if offset_amount == old_line_amount else "partially_paid"
                    )
                    old_line.wallet_transaction_id = transaction_id
                    old_line.paid_at = datetime.now(timezone.utc)
                    old_metadata = (
                        dict(old_line.metadata_json)
                        if isinstance(old_line.metadata_json, dict) else {}
                    )
                    old_metadata.pop("cash_recovery_reserved_by_settlement_id", None)
                    old_metadata.pop("cash_recovery_reserved_amount", None)
                    old_metadata["partially_recovered_by_transaction"] = str(transaction_id)
                    old_metadata["recovered_amount"] = format(offset_amount, "f")
                    old_line.metadata_json = old_metadata
                    db.session.add(old_line)
                    if offset_amount < old_line_amount:
                        remainder = (old_line_amount - offset_amount).quantize(_CENT)
                        db.session.add(MarketplaceSettlementLine(
                            settlement_id=old_line.settlement_id,
                            line_key=f"platform_commission_remainder:{uuid.uuid4()}",
                            line_type="platform_commission",
                            debtor_user_id=old_line.debtor_user_id,
                            amount=remainder,
                            currency=old_line.currency,
                            status="receivable",
                            metadata_json={
                                "remainder_of_line_id": str(old_line.id),
                                "partially_recovered_transaction_id": str(transaction_id),
                            },
                        ))
                    cls._refresh_cash_status(old_line.settlement_id, commit=False)

            db.session.commit()

        cls._refresh_status(settlement.id)

    @classmethod
    def _refresh_cash_status(cls, settlement_id, *, commit=True):
        settlement = MarketplaceSettlement.query.filter_by(id=settlement_id).first()
        if settlement is None or settlement.collection_method != "cash":
            return
        open_commission = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="platform_commission",
            status="receivable",
        ).count()
        open_owner_share = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.settlement_id == settlement.id,
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status.in_((
                "cash_due_from_driver", "cash_handover_pending"
            )),
        ).count()
        settlement.status = (
            "cash_commission_due" if open_commission else
            "cash_owner_share_due" if open_owner_share else
            "cash_recorded"
        )
        db.session.add(settlement)
        if commit:
            db.session.commit()

    @classmethod
    def _commission_lines_posted(cls, settlement_id: Any) -> bool:
        """Return true only when all commission obligations for a settlement are posted."""
        commission_lines = (
            MarketplaceSettlementLine.query.filter(
                MarketplaceSettlementLine.settlement_id == settlement_id,
                MarketplaceSettlementLine.line_type.in_(
                    ("platform_commission", "cash_commission_recovery")
                ),
            )
            .all()
        )
        return all(line.status == "paid" for line in commission_lines)

    @classmethod
    def _release_line(cls, line: MarketplaceSettlementLine):
        if line.status != "pending" or line.release_at is None:
            return False

        # Lock the parent settlement while checking its commission obligations.
        # A scheduled or manual payout must never outrun a failed/pending
        # platform commission posting.
        settlement = (
            MarketplaceSettlement.query.filter_by(id=line.settlement_id)
            .with_for_update()
            .first()
        )
        if (
            settlement is None
            or str(settlement.collection_method or "").lower() == "cash"
            or line.line_type not in {"driver_earnings", "vehicle_owner_earnings"}
            or not line.beneficiary_user_id
        ):
            return False
        if not cls._commission_lines_posted(settlement.id):
            logger.info(
                "Beneficiary release for settlement %s remains blocked until commission is posted",
                settlement.id,
            )
            return False

        line_metadata = (
            line.metadata_json if isinstance(line.metadata_json, dict) else {}
        )
        owner_recovery_offsets = (
            line_metadata.get("recovered_from_cash_owner_share") or []
            if line.line_type == "vehicle_owner_earnings" else []
        )
        reserved_owner_lines = []
        for offset in owner_recovery_offsets:
            try:
                old_line_id = uuid.UUID(str(offset.get("line_id")))
                offset_amount = Decimal(str(offset.get("amount"))).quantize(_CENT)
            except (ValueError, TypeError, AttributeError):
                raise MarketplaceSettlementError(
                    "Cash vehicle-owner recovery contains an invalid receivable reference."
                )
            old_line = (
                MarketplaceSettlementLine.query.filter_by(id=old_line_id)
                .with_for_update()
                .first()
            )
            old_metadata = (
                old_line.metadata_json
                if old_line is not None and isinstance(old_line.metadata_json, dict)
                else {}
            )
            if (
                old_line is None
                or old_line.line_type != "vehicle_owner_earnings"
                or old_line.status != "cash_due_from_driver"
                or str(old_line.settlement.collection_method or "").lower() != "cash"
                or old_line.settlement.service_code != "transport"
                or int(old_line.debtor_user_id or 0)
                    != int(settlement.policy_snapshot.get("driver_user_id") or 0)
                or int(old_line.beneficiary_user_id or 0) != int(line.beneficiary_user_id)
                or str(old_line.currency).upper() != str(line.currency).upper()
                or offset_amount <= 0
                or offset_amount > Decimal(str(old_line.amount)).quantize(_CENT)
                or old_metadata.get("cash_recovery_reserved_by_settlement_id")
                    != str(settlement.id)
                or old_metadata.get("cash_recovery_reserved_amount")
                    != format(offset_amount, "f")
            ):
                raise MarketplaceSettlementError(
                    "The reserved cash vehicle-owner receivable no longer matches its recovery allocation."
                )
            reserved_owner_lines.append((old_line, offset_amount))

        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )
        from app.wallet.services.wallet_service import WalletService

        escrow = MarketplaceInvoiceService._get_service_escrow_account(
            settlement.service_code, line.currency
        )
        beneficiary = cls._user_wallet(int(line.beneficiary_user_id), line.currency)
        transfer_metadata = {
            "marketplace_settlement_id": str(settlement.id),
            "marketplace_invoice_id": str(settlement.invoice_id),
            "service_code": settlement.service_code,
            "service_reference": settlement.service_reference,
            "settlement_line_id": str(line.id),
            "settlement_line_type": line.line_type,
            "settlement_purpose": "marketplace_beneficiary_release",
            "beneficiary_user_id": int(beneficiary.user_id),
        }
        if owner_recovery_offsets:
            transfer_metadata["recovered_from_cash_owner_share"] = owner_recovery_offsets
        result = WalletService().transfer(
            from_account_id=str(escrow.id),
            to_account_id=str(beneficiary.id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            client_request_id=f"MKT-BENEFICIARY-{line.id}",
            note=f"Marketplace earnings release for {settlement.service_reference}",
            metadata=transfer_metadata,
            system_initiated=True,
            internal_settlement=True,
        )
        transaction_id = cls._verify_wallet_transfer(
            result,
            request_id=f"MKT-BENEFICIARY-{line.id}",
            sender_user_id=int(escrow.user_id),
            recipient_user_id=int(beneficiary.user_id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            settlement_line_id=line.id,
        )

        now = datetime.now(timezone.utc)
        for old_line, offset_amount in reserved_owner_lines:
            old_amount = Decimal(str(old_line.amount)).quantize(_CENT)
            old_metadata = (
                dict(old_line.metadata_json)
                if isinstance(old_line.metadata_json, dict) else {}
            )
            old_metadata.pop("cash_recovery_reserved_by_settlement_id", None)
            old_metadata.pop("cash_recovery_reserved_amount", None)
            old_metadata["recovered_by_wallet_transaction_id"] = str(transaction_id)
            old_metadata["recovered_amount"] = format(offset_amount, "f")
            old_line.status = (
                "paid" if offset_amount == old_amount else "partially_paid"
            )
            old_line.wallet_transaction_id = transaction_id
            old_line.paid_at = now
            old_line.metadata_json = old_metadata
            db.session.add(old_line)

            if offset_amount < old_amount:
                remainder = (old_amount - offset_amount).quantize(_CENT)
                remainder_key = f"cash-owner-remainder:{line.id}:{old_line.id}"
                existing_remainder = MarketplaceSettlementLine.query.filter_by(
                    settlement_id=old_line.settlement_id,
                    line_key=remainder_key,
                ).first()
                if existing_remainder is None:
                    db.session.add(MarketplaceSettlementLine(
                        settlement_id=old_line.settlement_id,
                        line_key=remainder_key,
                        line_type="vehicle_owner_earnings",
                        beneficiary_user_id=old_line.beneficiary_user_id,
                        debtor_user_id=old_line.debtor_user_id,
                        amount=remainder,
                        currency=old_line.currency,
                        status="cash_due_from_driver",
                        metadata_json={
                            "remainder_of_line_id": str(old_line.id),
                            "partially_recovered_by_transaction_id": str(transaction_id),
                        },
                    ))
                elif Decimal(str(existing_remainder.amount)).quantize(_CENT) != remainder:
                    raise MarketplaceSettlementError(
                        "The remaining cash vehicle-owner receivable does not match its prior recovery."
                    )
            cls._refresh_cash_status(old_line.settlement_id, commit=False)

        line.wallet_transaction_id = transaction_id
        line.status = "paid"
        line.paid_at = now
        db.session.add(line)
        db.session.commit()
        cls._refresh_status(settlement.id)
        return True

    @classmethod
    def release_due_settlements(cls, *, limit: int = 100, settlement_id=None):
        now = datetime.now(timezone.utc)
        query = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.status == "pending",
            MarketplaceSettlementLine.line_type.in_(("driver_earnings", "vehicle_owner_earnings")),
            MarketplaceSettlementLine.release_at.is_not(None),
            MarketplaceSettlementLine.release_at <= now,
        )
        if settlement_id is not None:
            query = query.filter(MarketplaceSettlementLine.settlement_id == settlement_id)
        lines = query.order_by(
            MarketplaceSettlementLine.release_at.asc(),
            MarketplaceSettlementLine.created_at.asc(),
        ).limit(max(1, min(int(limit), 500))).all()
        released = 0
        failed = 0
        for line in lines:
            try:
                if cls._release_line(line):
                    released += 1
            except Exception:
                failed += 1
                logger.exception("Marketplace beneficiary release failed for line %s", line.id)
                db.session.rollback()
        return {"released": released, "failed": failed, "checked": len(lines)}

    @classmethod
    def release_manual_settlement(cls, *, line_id: Any, actor_user_id: int):
        """Release a manually held beneficiary amount after Wallet Admin authorization."""
        from app.auth.policy import can_release_marketplace_settlements
        from app.identity.models.user import User

        actor = db.session.get(User, int(actor_user_id))
        if (
            actor is None
            or not bool(getattr(actor, "is_active", False))
            or not can_release_marketplace_settlements(actor)
        ):
            raise MarketplaceSettlementError(
                "Wallet Admin authorization is required to release marketplace settlements."
            )

        line = MarketplaceSettlementLine.query.filter_by(
            id=line_id,
        ).with_for_update().first()
        if line is None:
            raise MarketplaceSettlementError("Settlement line not found.")
        if line.status != "pending" or line.release_at is not None:
            raise MarketplaceSettlementError("This settlement line is not awaiting manual release.")
        settlement = MarketplaceSettlement.query.filter_by(
            id=line.settlement_id
        ).first()
        if (
            settlement is None
            or settlement.payout_schedule != "manual"
            or line.line_type not in {"driver_earnings", "vehicle_owner_earnings"}
            or not line.beneficiary_user_id
        ):
            raise MarketplaceSettlementError("This line is not eligible for manual beneficiary release.")
        if not cls._commission_lines_posted(settlement.id):
            raise MarketplaceSettlementError(
                "Platform commission must be posted before beneficiary earnings can be released."
            )
        metadata = dict(line.metadata_json or {})
        metadata["manual_release_authorized_by"] = int(actor_user_id)
        metadata["manual_release_authorized_at"] = datetime.now(timezone.utc).isoformat()
        line.metadata_json = metadata
        line.release_at = datetime.now(timezone.utc)
        db.session.add(line)
        db.session.commit()
        try:
            cls._release_line(
                MarketplaceSettlementLine.query.filter_by(id=line.id).first()
            )
        except Exception:
            db.session.rollback()
            retry_line = MarketplaceSettlementLine.query.filter_by(id=line.id).with_for_update().first()
            if retry_line is not None and retry_line.status == "pending":
                retry_line.release_at = None
                retry_metadata = dict(retry_line.metadata_json or {})
                retry_metadata["manual_release_last_error_at"] = datetime.now(timezone.utc).isoformat()
                retry_line.metadata_json = retry_metadata
                db.session.add(retry_line)
                db.session.commit()
            raise
        refreshed = MarketplaceSettlementLine.query.filter_by(id=line.id).first()
        return {
            "settlement_id": str(settlement.id),
            "settlement_line_id": str(line.id),
            "beneficiary_user_id": int(line.beneficiary_user_id),
            "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": refreshed.status if refreshed else "unknown",
            "wallet_transaction_id": (
                str(refreshed.wallet_transaction_id)
                if refreshed and refreshed.wallet_transaction_id else None
            ),
        }

    @classmethod
    def _refresh_status(cls, settlement_id):
        settlement = MarketplaceSettlement.query.filter_by(id=settlement_id).first()
        if settlement is None or settlement.collection_method == "cash":
            return
        lines = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id
        ).all()
        provider_lines = [line for line in lines if line.line_type in {
            "driver_earnings", "vehicle_owner_earnings"
        }]
        commission_lines = [line for line in lines if line.line_type in {
            "platform_commission", "cash_commission_recovery"
        }]
        commissions_complete = all(line.status == "paid" for line in commission_lines)
        if commissions_complete and all(line.status == "paid" for line in provider_lines):
            settlement.status = "released"
            settlement.completed_at = datetime.now(timezone.utc)
        elif any(line.status == "paid" for line in provider_lines):
            settlement.status = "partially_released"
        else:
            settlement.status = "pending"
        db.session.add(settlement)
        db.session.commit()

    @classmethod
    def declare_cash_vehicle_owner_handover(
        cls, *, invoice_id: Any, driver_user_id: int
    ) -> Dict[str, Any]:
        """Record a driver's physical cash handover; owner confirmation is still required."""
        settlement = (
            MarketplaceSettlement.query.filter_by(invoice_id=invoice_id)
            .with_for_update()
            .first()
        )
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError("No Transport cash settlement exists for this invoice.")

        line = (
            MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id,
                line_type="vehicle_owner_earnings",
                debtor_user_id=int(driver_user_id),
            )
            .with_for_update()
            .first()
        )
        if line is None or not line.beneficiary_user_id:
            raise MarketplaceSettlementError("There is no vehicle-owner cash share for this ride.")
        metadata = dict(line.metadata_json or {})
        if metadata.get("cash_recovery_reserved_by_settlement_id"):
            raise MarketplaceSettlementError(
                "This vehicle-owner share is already reserved for recovery from a later digital ride."
            )
        handover = metadata.get("cash_handover") if isinstance(metadata.get("cash_handover"), dict) else {}
        if line.status == "cash_handover_pending":
            if int(handover.get("declared_by_user_id") or 0) != int(driver_user_id):
                raise MarketplaceSettlementError("The pending cash handover does not belong to this driver.")
            return {
                "invoice_id": str(invoice_id),
                "handover_id": str(handover.get("handover_id") or line.id),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
                "status": line.status,
                "already_processed": True,
            }
        if line.status != "cash_due_from_driver":
            raise MarketplaceSettlementError("The vehicle-owner share is not awaiting cash handover.")

        now = datetime.now(timezone.utc)
        handover_id = str(uuid.uuid4())
        metadata["cash_handover"] = {
            "handover_id": handover_id,
            "state": "declared",
            "declared_by_user_id": int(driver_user_id),
            "declared_at": now.isoformat(),
            "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": str(line.currency).upper(),
            "invoice_id": str(settlement.invoice_id),
            "service_reference": settlement.service_reference,
            "owner_user_id": int(line.beneficiary_user_id),
        }
        line.metadata_json = metadata
        line.status = "cash_handover_pending"
        db.session.add(line)

        from app.wallet.models.audit import AuditLogModel
        db.session.add(AuditLogModel(
            actor_id=int(driver_user_id),
            action="marketplace_cash_owner_handover_declared",
            description="Driver declared physical handover of the vehicle-owner share; owner confirmation is pending.",
            before_state={"invoice_id": str(settlement.invoice_id), "line_status": "cash_due_from_driver"},
            after_state={
                "invoice_id": str(settlement.invoice_id),
                "settlement_line_id": str(line.id),
                "line_status": "cash_handover_pending",
                "handover_id": handover_id,
                "owner_user_id": int(line.beneficiary_user_id),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
            },
            request_id=settlement.invoice.idempotency_key[:100],
        ))
        open_commission = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="platform_commission",
            status="receivable",
        ).count()
        settlement.status = (
            "cash_commission_due" if open_commission else "cash_owner_share_due"
        )
        db.session.add(settlement)
        db.session.commit()
        return {
            "invoice_id": str(invoice_id),
            "handover_id": handover_id,
            "owner_user_id": int(line.beneficiary_user_id),
            "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": line.status,
            "already_processed": False,
        }

    @classmethod
    def confirm_cash_vehicle_owner_handover(
        cls, *, invoice_id: Any, owner_user_id: int, handover_id: str
    ) -> Dict[str, Any]:
        """Owner confirms physical receipt; no Wallet transfer is created."""
        requested_handover_id = str(handover_id or "").strip()
        if not requested_handover_id or len(requested_handover_id) > 64:
            raise MarketplaceSettlementError("A valid handover reference is required.")
        settlement = (
            MarketplaceSettlement.query.filter_by(invoice_id=invoice_id)
            .with_for_update()
            .first()
        )
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError("No Transport cash settlement exists for this invoice.")

        line = (
            MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id,
                line_type="vehicle_owner_earnings",
                beneficiary_user_id=int(owner_user_id),
            )
            .with_for_update()
            .first()
        )
        if line is None:
            raise MarketplaceSettlementError("This user is not the vehicle-owner beneficiary for the ride.")
        metadata = dict(line.metadata_json or {})
        stored_handover = metadata.get("cash_handover")
        # JSON columns do not reliably detect nested in-place mutations. Work
        # on a distinct object so owner confirmation is persisted atomically
        # with the cash_collected status and can be replayed idempotently.
        handover = dict(stored_handover) if isinstance(stored_handover, dict) else {}
        if line.status == "cash_collected":
            if (
                handover.get("handover_id") == requested_handover_id
                and handover.get("state") == "owner_confirmed"
                and int(handover.get("confirmed_by_user_id") or 0) == int(owner_user_id)
            ):
                return {
                    "invoice_id": str(invoice_id),
                    "handover_id": str(handover.get("handover_id") or line.id),
                    "amount_received": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                    "currency": line.currency,
                    "status": line.status,
                    "already_processed": True,
                    "wallet_transaction_id": None,
                }
            raise MarketplaceSettlementError("This cash share has already been confirmed.")
        if line.status != "cash_handover_pending" or handover.get("state") != "declared":
            raise MarketplaceSettlementError("There is no declared cash handover awaiting owner confirmation.")
        if handover.get("handover_id") != requested_handover_id:
            raise MarketplaceSettlementError(
                "This handover reference is no longer the active declaration."
            )
        if (
            int(handover.get("owner_user_id") or 0) != int(owner_user_id)
            or int(handover.get("declared_by_user_id") or 0) != int(line.debtor_user_id or 0)
            or Decimal(str(handover.get("amount") or 0)).quantize(_CENT)
                != Decimal(str(line.amount)).quantize(_CENT)
            or str(handover.get("currency") or "").upper() != str(line.currency).upper()
        ):
            raise MarketplaceSettlementError("The declared cash handover does not match the recorded owner share.")

        now = datetime.now(timezone.utc)
        handover["state"] = "owner_confirmed"
        handover["confirmed_by_user_id"] = int(owner_user_id)
        handover["confirmed_at"] = now.isoformat()
        handover["confirmed_amount"] = format(Decimal(str(line.amount)).quantize(_CENT), "f")
        metadata["cash_handover"] = handover
        line.metadata_json = metadata
        # Cash is acknowledged as physically received, not credited to a
        # Wallet. wallet_transaction_id intentionally remains NULL.
        line.status = "cash_collected"
        db.session.add(line)

        from app.wallet.models.audit import AuditLogModel
        db.session.add(AuditLogModel(
            actor_id=int(owner_user_id),
            action="marketplace_cash_owner_handover_confirmed",
            description="Vehicle owner confirmed physical receipt of the driver's cash remittance.",
            before_state={
                "invoice_id": str(settlement.invoice_id),
                "line_status": "cash_handover_pending",
                "handover_id": handover.get("handover_id"),
            },
            after_state={
                "invoice_id": str(settlement.invoice_id),
                "settlement_line_id": str(line.id),
                "line_status": "cash_collected",
                "handover_id": handover.get("handover_id"),
                "driver_user_id": int(line.debtor_user_id),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
                "wallet_transaction_id": None,
            },
            request_id=settlement.invoice.idempotency_key[:100],
        ))
        cls._refresh_cash_status(settlement.id, commit=False)
        db.session.commit()
        return {
            "invoice_id": str(invoice_id),
            "handover_id": str(handover.get("handover_id") or line.id),
            "owner_user_id": int(owner_user_id),
            "amount_received": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": line.status,
            "already_processed": False,
            "wallet_transaction_id": None,
        }

    @classmethod
    def reject_cash_vehicle_owner_handover(
        cls, *, invoice_id: Any, owner_user_id: int, handover_id: str, reason: str
    ) -> Dict[str, Any]:
        """Return an unreceived physical handover to the driver's outstanding debt.

        This records an owner-reported non-receipt. It creates no Wallet transfer
        and does not forgive the share; the original receivable becomes eligible
        for the existing Wallet-payment or future-digital-earnings recovery paths.
        """
        requested_handover_id = str(handover_id or "").strip()
        if not requested_handover_id or len(requested_handover_id) > 64:
            raise MarketplaceSettlementError("A valid handover reference is required.")
        normalized_reason = str(reason or "").strip()
        if not normalized_reason or len(normalized_reason) > 300:
            raise MarketplaceSettlementError(
                "A reason of 1–300 characters is required when cash was not received."
            )

        settlement = (
            MarketplaceSettlement.query.filter_by(invoice_id=invoice_id)
            .with_for_update()
            .first()
        )
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError(
                "No Transport cash settlement exists for this invoice."
            )

        line = (
            MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id,
                line_type="vehicle_owner_earnings",
                beneficiary_user_id=int(owner_user_id),
            )
            .with_for_update()
            .first()
        )
        if line is None:
            raise MarketplaceSettlementError(
                "This user is not the vehicle-owner beneficiary for the ride."
            )

        metadata = dict(line.metadata_json or {})
        history = metadata.get("cash_handover_history")
        history = list(history) if isinstance(history, list) else []
        current_handover = metadata.get("cash_handover")
        handover = (
            dict(current_handover)
            if isinstance(current_handover, dict)
            else {}
        )

        # A retry after a successful rejection is idempotent, but a later
        # driver declaration creates a new current_handover and can be reviewed
        # independently.
        matching_rejection = next(
            (
                item for item in reversed(history)
                if isinstance(item, dict)
                and item.get("handover_id") == requested_handover_id
                and item.get("state") == "rejected"
                and int(item.get("rejected_by_user_id") or 0) == int(owner_user_id)
                and item.get("rejection_reason") == normalized_reason
            ),
            None,
        )
        if matching_rejection is not None:
            return {
                "invoice_id": str(invoice_id),
                "handover_id": requested_handover_id,
                "owner_user_id": int(owner_user_id),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
                "status": line.status,
                "already_processed": True,
                "wallet_transaction_id": None,
            }

        if (
            line.status != "cash_handover_pending"
            or handover.get("state") != "declared"
        ):
            raise MarketplaceSettlementError(
                "There is no declared cash handover awaiting owner review."
            )
        if handover.get("handover_id") != requested_handover_id:
            raise MarketplaceSettlementError(
                "This handover reference is no longer the active declaration."
            )
        if (
            int(handover.get("owner_user_id") or 0) != int(owner_user_id)
            or int(handover.get("declared_by_user_id") or 0)
                != int(line.debtor_user_id or 0)
            or Decimal(str(handover.get("amount") or 0)).quantize(_CENT)
                != Decimal(str(line.amount)).quantize(_CENT)
            or str(handover.get("currency") or "").upper()
                != str(line.currency).upper()
        ):
            raise MarketplaceSettlementError(
                "The declared cash handover does not match the recorded owner share."
            )

        now = datetime.now(timezone.utc)
        rejected_handover = {
            **handover,
            "state": "rejected",
            "rejected_by_user_id": int(owner_user_id),
            "rejected_at": now.isoformat(),
            "rejection_reason": normalized_reason,
        }
        history.append(rejected_handover)
        metadata["cash_handover_history"] = history
        # Remove only the active declaration. Recovery explicitly skips active
        # handovers; retaining a rejected object under this key would incorrectly
        # keep the debt excluded from future digital-earnings recovery.
        metadata.pop("cash_handover", None)

        before_status = line.status
        line.status = "cash_due_from_driver"
        line.metadata_json = metadata
        db.session.add(line)

        from app.wallet.models.audit import AuditLogModel
        db.session.add(AuditLogModel(
            actor_id=int(owner_user_id),
            action="marketplace_cash_owner_handover_rejected",
            description=(
                "Vehicle owner reported that the driver's declared physical cash "
                "handover was not received; the receivable was restored."
            ),
            before_state={
                "invoice_id": str(settlement.invoice_id),
                "settlement_line_id": str(line.id),
                "line_status": before_status,
                "handover_id": handover.get("handover_id"),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
            },
            after_state={
                "invoice_id": str(settlement.invoice_id),
                "settlement_line_id": str(line.id),
                "line_status": "cash_due_from_driver",
                "handover_id": handover.get("handover_id"),
                "owner_user_id": int(owner_user_id),
                "driver_user_id": int(line.debtor_user_id or 0),
                "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
                "currency": line.currency,
                "rejection_reason": normalized_reason,
                "wallet_transaction_id": None,
            },
            request_id=settlement.invoice.idempotency_key[:100],
        ))
        cls._refresh_cash_status(settlement.id, commit=False)
        db.session.commit()
        return {
            "invoice_id": str(invoice_id),
            "handover_id": str(handover.get("handover_id") or line.id),
            "owner_user_id": int(owner_user_id),
            "amount": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": line.status,
            "already_processed": False,
            "wallet_transaction_id": None,
        }

    @classmethod
    def pay_cash_vehicle_owner_share(
        cls, *, invoice_id: Any, driver_user_id: int, pin: str
    ) -> Dict[str, Any]:
        """Remit a cash-collected fleet owner's share to the contract owner Wallet."""
        settlement = MarketplaceSettlement.query.filter_by(invoice_id=invoice_id).first()
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError("No Transport cash settlement exists for this invoice.")
        line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="vehicle_owner_earnings",
            debtor_user_id=int(driver_user_id),
            status="cash_due_from_driver",
        ).with_for_update().first()
        if line is None or not line.beneficiary_user_id:
            raise MarketplaceSettlementError("There is no outstanding fleet-owner share for this cash ride.")
        owner_debt_metadata = (
            line.metadata_json if isinstance(line.metadata_json, dict) else {}
        )
        if owner_debt_metadata.get("cash_recovery_reserved_by_settlement_id"):
            raise MarketplaceSettlementError(
                "This vehicle-owner share is already reserved for recovery from a later digital ride."
            )
        from app.wallet.services.wallet_service import WalletService

        driver_wallet = cls._user_wallet(int(driver_user_id), line.currency)
        owner_wallet = cls._user_wallet(int(line.beneficiary_user_id), line.currency)
        result = WalletService().transfer(
            from_account_id=str(driver_wallet.id),
            to_account_id=str(owner_wallet.id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            client_request_id=f"MKT-CASH-OWNER-SHARE-{line.id}",
            note=f"Vehicle owner cash settlement {settlement.service_reference}",
            metadata={
                "marketplace_settlement_id": str(settlement.id),
                "marketplace_invoice_id": str(settlement.invoice_id),
                "service_code": "transport",
                "settlement_line_id": str(line.id),
                "settlement_line_type": "cash_vehicle_owner_share",
                "vehicle_owner_user_id": int(line.beneficiary_user_id),
            },
            pin=pin,
            authorized_user_id=int(driver_user_id),
        )
        transaction_id = cls._verify_wallet_transfer(
            result,
            request_id=f"MKT-CASH-OWNER-SHARE-{line.id}",
            sender_user_id=int(driver_user_id),
            recipient_user_id=int(owner_wallet.user_id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            settlement_line_id=line.id,
        )
        line.wallet_transaction_id = transaction_id
        line.status = "paid"
        line.paid_at = datetime.now(timezone.utc)
        db.session.add(line)
        open_commission = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="platform_commission",
            status="receivable",
        ).count()
        open_owner_share = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.settlement_id == settlement.id,
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status.in_((
                "cash_due_from_driver", "cash_handover_pending"
            )),
        ).count()
        settlement.status = (
            "cash_commission_due" if open_commission else
            "cash_owner_share_due" if open_owner_share else
            "cash_recorded"
        )
        db.session.add(settlement)
        db.session.commit()
        return {
            "invoice_id": str(invoice_id),
            "owner_user_id": int(line.beneficiary_user_id),
            "owner_share_paid": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": line.status,
        }

    @classmethod
    def pay_cash_commission(
        cls, *, invoice_id: Any, driver_user_id: int, pin: str
    ) -> Dict[str, Any]:
        settlement = MarketplaceSettlement.query.filter_by(invoice_id=invoice_id).first()
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError("No Transport cash settlement exists for this invoice.")
        line = (
            MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id,
                line_type="platform_commission",
                debtor_user_id=int(driver_user_id),
                status="receivable",
            )
            .order_by(
                MarketplaceSettlementLine.created_at.asc(),
                MarketplaceSettlementLine.id.asc(),
            )
            .with_for_update()
            .first()
        )
        if line is None:
            raise MarketplaceSettlementError("There is no outstanding commission for this cash ride.")
        commission_metadata = (
            line.metadata_json if isinstance(line.metadata_json, dict) else {}
        )
        if commission_metadata.get("cash_recovery_reserved_by_settlement_id"):
            raise MarketplaceSettlementError(
                "This cash commission is already reserved for recovery from a later digital ride."
            )
        from app.wallet.services.wallet_service import WalletService

        driver_wallet = cls._user_wallet(int(driver_user_id), line.currency)
        revenue = cls._platform_revenue_account(line.currency)
        result = WalletService().transfer(
            from_account_id=str(driver_wallet.id),
            to_account_id=str(revenue.id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            client_request_id=f"MKT-CASH-COMMISSION-{line.id}",
            note=f"Cash ride commission {settlement.service_reference}",
            metadata={
                "marketplace_settlement_id": str(settlement.id),
                "marketplace_invoice_id": str(settlement.invoice_id),
                "service_code": "transport",
                "settlement_line_id": str(line.id),
                "settlement_line_type": "cash_commission_recovery",
            },
            pin=pin,
            authorized_user_id=int(driver_user_id),
        )
        transaction_id = cls._verify_wallet_transfer(
            result,
            request_id=f"MKT-CASH-COMMISSION-{line.id}",
            sender_user_id=int(driver_user_id),
            recipient_user_id=int(revenue.user_id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            settlement_line_id=line.id,
        )
        line.wallet_transaction_id = transaction_id
        line.status = "paid"
        line.paid_at = datetime.now(timezone.utc)
        db.session.add(line)
        open_commission = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_type="platform_commission",
            status="receivable",
        ).count()
        open_owner_share = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.settlement_id == settlement.id,
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status.in_((
                "cash_due_from_driver", "cash_handover_pending"
            )),
        ).count()
        settlement.status = (
            "cash_commission_due" if open_commission else
            "cash_owner_share_due" if open_owner_share else
            "cash_recorded"
        )
        db.session.add(settlement)
        db.session.commit()
        return {
            "invoice_id": str(invoice_id),
            "commission_paid": format(Decimal(str(line.amount)).quantize(_CENT), "f"),
            "currency": line.currency,
            "status": line.status,
        }

    @classmethod
    def get_user_summary(
        cls, user_id: int, service_code: Optional[str] = None
    ) -> Dict[str, Any]:
        """Read-only earnings and commission position; Celery performs releases.

        When a service code is supplied, every settlement/receivable total is
        scoped to that service. Wallet balance remains the user's full
        currency-specific balance because funds are fungible after release.
        """
        normalized_service = (
            str(service_code).strip().lower() if service_code else None
        )

        def user_settlement_lines(*criteria):
            query = MarketplaceSettlementLine.query.filter(*criteria)
            if normalized_service:
                query = query.join(
                    MarketplaceSettlement,
                    MarketplaceSettlement.id == MarketplaceSettlementLine.settlement_id,
                ).filter(MarketplaceSettlement.service_code == normalized_service)
            return query.all()

        lines = user_settlement_lines(
            MarketplaceSettlementLine.beneficiary_user_id == int(user_id)
        )
        pending = {}
        released = {}
        cash_net_earnings = {}
        for line in lines:
            if line.line_type not in {"driver_earnings", "vehicle_owner_earnings"}:
                continue
            code = str(line.currency).upper()
            amount = Decimal(str(line.amount))
            if line.status == "pending":
                pending[code] = pending.get(code, Decimal("0")) + amount
            elif line.status == "paid":
                released[code] = released.get(code, Decimal("0")) + amount
            elif line.line_type == "driver_earnings" and line.status == "cash_collected":
                cash_net_earnings[code] = (
                    cash_net_earnings.get(code, Decimal("0")) + amount
                )

        # Physical cash is the gross fare the driver confirmed, not the
        # driver's net contract entitlement line after commission/owner share.
        cash_collected = {}
        cash_query = MarketplaceSettlement.query.filter(
            MarketplaceSettlement.collection_method == "cash",
            MarketplaceSettlement.policy_snapshot["driver_user_id"].astext == str(int(user_id)),
        )
        if normalized_service:
            cash_query = cash_query.filter(
                MarketplaceSettlement.service_code == normalized_service
            )
        cash_settlements = cash_query.all()
        for cash_settlement in cash_settlements:
            code = str(cash_settlement.currency).upper()
            cash_collected[code] = (
                cash_collected.get(code, Decimal("0"))
                + Decimal(str(cash_settlement.gross_amount))
            )
        commission_due = {}
        due_lines = user_settlement_lines(
            MarketplaceSettlementLine.debtor_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "platform_commission",
            MarketplaceSettlementLine.status == "receivable",
        )
        cash_commission_items = []
        for line in due_lines:
            code = str(line.currency).upper()
            commission_due[code] = commission_due.get(code, Decimal("0")) + Decimal(str(line.amount))
            cash_commission_items.append({
                "invoice_id": str(line.settlement.invoice_id),
                "service_reference": line.settlement.service_reference,
                "amount": str(Decimal(str(line.amount)).quantize(_CENT)),
                "currency": code,
                "recovery_reserved": bool(
                    (line.metadata_json or {}).get("cash_recovery_reserved_by_settlement_id")
                    if isinstance(line.metadata_json, dict) else False
                ),
            })
        owner_cash_due = {}
        owner_debt_lines = user_settlement_lines(
            MarketplaceSettlementLine.debtor_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status.in_((
                "cash_due_from_driver", "cash_handover_pending"
            )),
        )
        cash_vehicle_owner_items = []
        cash_vehicle_owner_handover_pending_items = []
        cash_vehicle_owner_rejected_handover_items = []
        for line in owner_debt_lines:
            code = str(line.currency).upper()
            owner_cash_due[code] = owner_cash_due.get(code, Decimal("0")) + Decimal(str(line.amount))
            line_metadata = (
                line.metadata_json if isinstance(line.metadata_json, dict) else {}
            )
            handover_history = line_metadata.get("cash_handover_history")
            handover_history = (
                handover_history if isinstance(handover_history, list) else []
            )
            rejected_handovers = [
                item for item in handover_history
                if isinstance(item, dict) and item.get("state") == "rejected"
            ]
            last_rejection = rejected_handovers[-1] if rejected_handovers else None
            cash_vehicle_owner_items.append({
                "invoice_id": str(line.settlement.invoice_id),
                "service_reference": line.settlement.service_reference,
                "amount": str(Decimal(str(line.amount)).quantize(_CENT)),
                "currency": code,
                "owner_user_id": int(line.beneficiary_user_id or 0),
                "status": line.status,
                "recovery_reserved": bool(
                    line_metadata.get("cash_recovery_reserved_by_settlement_id")
                ),
                "last_handover_rejection": (
                    {
                        "handover_id": str(last_rejection.get("handover_id") or ""),
                        "reason": str(last_rejection.get("rejection_reason") or ""),
                        "rejected_at": str(last_rejection.get("rejected_at") or ""),
                    }
                    if last_rejection else None
                ),
            })
            if line.status == "cash_handover_pending":
                handover = (
                    line.metadata_json.get("cash_handover", {})
                    if isinstance(line.metadata_json, dict) else {}
                )
                cash_vehicle_owner_handover_pending_items.append({
                    "invoice_id": str(line.settlement.invoice_id),
                    "service_reference": line.settlement.service_reference,
                    "handover_id": str(handover.get("handover_id") or line.id),
                    "amount": str(Decimal(str(line.amount)).quantize(_CENT)),
                    "currency": str(line.currency).upper(),
                    "owner_user_id": int(line.beneficiary_user_id or 0),
                })
        cash_vehicle_owner_rejected_handover_items = []
        cash_owner_vehicle_share_lines = user_settlement_lines(
            MarketplaceSettlementLine.beneficiary_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
        )
        for line in cash_owner_vehicle_share_lines:
            line_metadata = (
                line.metadata_json if isinstance(line.metadata_json, dict) else {}
            )
            handover_history = line_metadata.get("cash_handover_history")
            if not isinstance(handover_history, list):
                continue
            for rejected in handover_history:
                if not isinstance(rejected, dict) or rejected.get("state") != "rejected":
                    continue
                cash_vehicle_owner_rejected_handover_items.append({
                    "invoice_id": str(line.settlement.invoice_id),
                    "service_reference": line.settlement.service_reference,
                    "handover_id": str(rejected.get("handover_id") or ""),
                    "amount": str(Decimal(str(line.amount)).quantize(_CENT)),
                    "currency": str(line.currency).upper(),
                    "reason": str(rejected.get("rejection_reason") or ""),
                    "rejected_at": str(rejected.get("rejected_at") or ""),
                    "driver_user_id": int(line.debtor_user_id or 0),
                })
        cash_vehicle_owner_received = {}
        cash_owner_received_lines = user_settlement_lines(
            MarketplaceSettlementLine.beneficiary_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status == "cash_collected",
        )
        for line in cash_owner_received_lines:
            code = str(line.currency).upper()
            cash_vehicle_owner_received[code] = (
                cash_vehicle_owner_received.get(code, Decimal("0"))
                + Decimal(str(line.amount))
            )
        cash_vehicle_owner_handover_pending = [
            {
                "invoice_id": str(line.settlement.invoice_id),
                "service_reference": line.settlement.service_reference,
                "handover_id": str(
                    (line.metadata_json or {}).get("cash_handover", {}).get("handover_id")
                    if isinstance(line.metadata_json, dict) else line.id
                ),
                "amount": str(Decimal(str(line.amount)).quantize(_CENT)),
                "currency": str(line.currency).upper(),
                "driver_user_id": int(line.debtor_user_id or 0),
            }
            for line in user_settlement_lines(
                MarketplaceSettlementLine.beneficiary_user_id == int(user_id),
                MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
                MarketplaceSettlementLine.status == "cash_handover_pending",
            )
        ]
        available_wallet_balance = {}
        for account in cls._user_wallet_read_only(int(user_id)):
            code = str(account.currency).upper()
            from app.wallet.services.wallet_service import WalletService
            balance = WalletService().ledger_repo.get_balance(account.id, code)
            available_wallet_balance[code] = str(
                Decimal(str(balance or 0)).quantize(_CENT)
            )
        return {
            "available_wallet_balance": available_wallet_balance,
            "pending_settlement": {k: str(v.quantize(_CENT)) for k, v in pending.items()},
            "released_to_wallet": {k: str(v.quantize(_CENT)) for k, v in released.items()},
            "cash_net_earnings_by_driver": {
                k: str(v.quantize(_CENT)) for k, v in cash_net_earnings.items()
            },
            "cash_collected_by_driver": {k: str(v.quantize(_CENT)) for k, v in cash_collected.items()},
            "cash_commission_due": {k: str(v.quantize(_CENT)) for k, v in commission_due.items()},
            "cash_commission_items": cash_commission_items,
            "cash_vehicle_owner_due": {k: str(v.quantize(_CENT)) for k, v in owner_cash_due.items()},
            "cash_vehicle_owner_items": cash_vehicle_owner_items,
            "cash_vehicle_owner_handover_pending_items": cash_vehicle_owner_handover_pending_items,
            "cash_vehicle_owner_received": {
                k: str(v.quantize(_CENT)) for k, v in cash_vehicle_owner_received.items()
            },
            "cash_vehicle_owner_pending_owner_confirmations": cash_vehicle_owner_handover_pending,
            "cash_vehicle_owner_rejected_handovers": cash_vehicle_owner_rejected_handover_items,
            "withdrawal_source": "the driver's ordinary Wallet balance; withdrawal is a separate Wallet operation",
        }

    @staticmethod
    def _user_wallet_read_only(user_id: int):
        """Return existing active Wallet accounts without creating one on a GET."""
        return AccountModel.query.filter_by(
            user_id=int(user_id),
            owner_type="user",
            account_type="user_wallet",
            status="active",
            is_frozen=False,
        ).all()

    @staticmethod
    def _serialize(settlement: MarketplaceSettlement):
        return {
            "settlement_id": str(settlement.id),
            "invoice_id": str(settlement.invoice_id),
            "service_code": settlement.service_code,
            "gross_amount": format(Decimal(str(settlement.gross_amount)).quantize(_CENT), "f"),
            "commission_amount": format(Decimal(str(settlement.commission_amount)).quantize(_CENT), "f"),
            "provider_net_amount": format(Decimal(str(settlement.provider_net_amount)).quantize(_CENT), "f"),
            "currency": settlement.currency,
            "collection_method": settlement.collection_method,
            "payout_schedule": settlement.payout_schedule,
            "status": settlement.status,
            "lines": [
                {
                    "line_type": line.line_type,
                    "beneficiary_user_id": line.beneficiary_user_id,
                    "debtor_user_id": line.debtor_user_id,
                    "amount": str(line.amount),
                    "currency": line.currency,
                    "status": line.status,
                    "release_at": line.release_at.isoformat() if line.release_at else None,
                    "wallet_transaction_id": str(line.wallet_transaction_id) if line.wallet_transaction_id else None,
                }
                for line in settlement.lines
            ],
        }
