"""Wallet-owned marketplace beneficiary settlement and payout lifecycle.

The service never invents collection: it only distributes a verified Wallet
invoice or records an authenticated Transport cash receipt. Electronic
beneficiary amounts remain represented as liabilities against the service
escrow until their configured release time. Cash amounts never enter escrow.
"""
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from sqlalchemy import and_

from app.extensions import db
from app.wallet.models.ledger import AccountModel
from app.wallet.models.marketplace_invoice import MarketplaceInvoice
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
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )

        escrow = MarketplaceInvoiceService._get_service_escrow_account("transport", currency)
        marker = {"purpose": "marketplace_commission", "service_type": "transport"}
        account = AccountModel.query.filter(
            AccountModel.owner_type == "platform",
            AccountModel.platform_account.is_(True),
            AccountModel.account_type == "revenue",
            AccountModel.currency == str(currency).upper(),
            AccountModel.status == "active",
            AccountModel.is_frozen.is_(False),
            AccountModel.extra_data.contains(marker),
        ).first()
        if account is None:
            account = AccountModel(
                user_id=int(escrow.user_id),
                owner_type="platform",
                platform_account=True,
                account_type="revenue",
                account_name=f"Transport Commission {str(currency).upper()}",
                account_description="Wallet-owned Transport marketplace commission revenue subledger.",
                currency=str(currency).upper(),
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
        account = AccountModel.query.filter_by(
            user_id=int(user_id),
            owner_type="user",
            currency=str(currency).upper(),
            account_type="user_wallet",
        ).filter(
            AccountModel.status == "active",
            AccountModel.is_frozen.is_(False),
        ).first()
        if account is None:
            account = AccountModel(
                user_id=int(user_id),
                owner_type="user",
                platform_account=False,
                account_type="user_wallet",
                account_name=f"Wallet {str(currency).upper()} {int(user_id)}",
                currency=str(currency).upper(),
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
        existing = MarketplaceSettlement.query.filter_by(invoice_id=invoice.id).first()
        if existing is not None:
            if not is_cash:
                cls._post_platform_commission(existing)
                cls.release_due_settlements(limit=100, settlement_id=existing.id)
            return cls._serialize(existing)

        rate = profile.commission_rate
        rate = Decimal(str(rate if rate is not None else "15.00"))
        owner_user_id = None
        driver_share_pct = Decimal("100")
        contract_snapshot = None
        if vehicle_id is not None:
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
                if contract_status == "active" and contract_type == "revenue_split":
                    owner_user_id = int(contract.owner_id)
                    driver_share_pct = Decimal(str(contract.driver_revenue_share_pct))
                    contract_snapshot = {
                        "contract_id": int(contract.id),
                        "contract_type": contract_type,
                        "driver_revenue_share_pct": str(driver_share_pct),
                        "owner_user_id": owner_user_id,
                        "calculation_base": "provider_net_after_platform_commission",
                    }

        split = calculate_transport_distribution(
            invoice.amount,
            rate,
            driver_share_pct,
        )
        schedule = str(
            payout_schedule
            or (profile.driver_metadata or {}).get("payout_schedule")
            or "weekly"
        ).lower()
        now = datetime.now(timezone.utc)
        release_at = cls._release_at(schedule, now, release_delay_days)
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
            status="cash_commission_due" if is_cash and split["commission_amount"] > 0 else (
                "cash_recorded" if is_cash else "pending"
            ),
            policy_snapshot={
                "driver_profile_id": int(profile.id),
                "driver_user_id": int(profile.user_id),
                "vehicle_id": int(vehicle_id) if vehicle_id is not None else None,
                "platform_commission_rate": str(split["commission_rate"]),
                "driver_revenue_share_pct": str(split["driver_revenue_share_pct"]),
                "contract": contract_snapshot,
                "release_at": release_at.isoformat() if release_at else None,
                "rounding": "ROUND_HALF_UP to 0.01; remainder assigned to vehicle owner",
            },
        )
        db.session.add(settlement)
        db.session.flush()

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
        db.session.add(MarketplaceSettlementLine(
            settlement_id=settlement.id,
            line_key=f"driver:{int(profile.user_id)}",
            line_type="driver_earnings",
            beneficiary_user_id=int(profile.user_id),
            debtor_user_id=int(profile.user_id) if is_cash and owner_user_id else None,
            amount=split["driver_amount"],
            currency=invoice.currency,
            status="cash_collected" if is_cash else "pending",
            release_at=None if is_cash else release_at,
            metadata_json={"driver_profile_id": int(profile.id)},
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

    @classmethod
    def _post_platform_commission(cls, settlement: MarketplaceSettlement):
        line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_key="platform_commission",
        ).first()
        if line is None or line.status == "paid" or line.status == "receivable":
            return
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )
        from app.wallet.services.wallet_service import WalletService

        escrow = MarketplaceInvoiceService._get_service_escrow_account(
            settlement.service_code, settlement.currency
        )
        revenue = cls._platform_revenue_account(settlement.currency)
        result = WalletService().transfer(
            from_account_id=str(escrow.id),
            to_account_id=str(revenue.id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            client_request_id=f"MKT-COMMISSION-{settlement.id}",
            note=f"Marketplace commission for {settlement.service_reference}",
            metadata={
                "marketplace_settlement_id": str(settlement.id),
                "marketplace_invoice_id": str(settlement.invoice_id),
                "service_code": settlement.service_code,
                "service_reference": settlement.service_reference,
                "settlement_line_id": str(line.id),
                "settlement_line_type": "platform_commission",
            },
            system_initiated=True,
        )
        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceSettlementError("Wallet could not verify the commission transfer.")
        line.wallet_transaction_id = result["transaction_id"]
        line.status = "paid"
        line.paid_at = datetime.now(timezone.utc)
        db.session.add(line)
        db.session.commit()

    @classmethod
    def _release_line(cls, line: MarketplaceSettlementLine):
        if line.status != "pending" or line.release_at is None:
            return False
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )
        from app.wallet.services.wallet_service import WalletService

        escrow = MarketplaceInvoiceService._get_service_escrow_account(
            line.settlement.service_code, line.currency
        )
        beneficiary = cls._user_wallet(int(line.beneficiary_user_id), line.currency)
        result = WalletService().transfer(
            from_account_id=str(escrow.id),
            to_account_id=str(beneficiary.id),
            amount=Decimal(str(line.amount)),
            currency=line.currency,
            client_request_id=f"MKT-BENEFICIARY-{line.id}",
            note=f"Marketplace earnings release for {line.settlement.service_reference}",
            metadata={
                "marketplace_settlement_id": str(line.settlement_id),
                "marketplace_invoice_id": str(line.settlement.invoice_id),
                "service_code": line.settlement.service_code,
                "service_reference": line.settlement.service_reference,
                "settlement_line_id": str(line.id),
                "settlement_line_type": line.line_type,
            },
            system_initiated=True,
        )
        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceSettlementError("Wallet could not verify the beneficiary payout.")
        line.wallet_transaction_id = result["transaction_id"]
        line.status = "paid"
        line.paid_at = datetime.now(timezone.utc)
        db.session.add(line)
        db.session.commit()
        cls._refresh_status(line.settlement_id)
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
        if provider_lines and all(line.status == "paid" for line in provider_lines):
            settlement.status = "released"
            settlement.completed_at = datetime.now(timezone.utc)
        elif any(line.status == "paid" for line in provider_lines):
            settlement.status = "partially_released"
        else:
            settlement.status = "pending"
        db.session.add(settlement)
        db.session.commit()

    @classmethod
    def pay_cash_commission(
        cls, *, invoice_id: Any, driver_user_id: int, pin: str
    ) -> Dict[str, Any]:
        settlement = MarketplaceSettlement.query.filter_by(invoice_id=invoice_id).first()
        if settlement is None or settlement.collection_method != "cash":
            raise MarketplaceSettlementError("No Transport cash settlement exists for this invoice.")
        line = MarketplaceSettlementLine.query.filter_by(
            settlement_id=settlement.id,
            line_key="platform_commission",
            debtor_user_id=int(driver_user_id),
        ).with_for_update().first()
        if line is None or line.status != "receivable":
            raise MarketplaceSettlementError("There is no outstanding commission for this cash ride.")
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
        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceSettlementError("Wallet could not verify the cash commission payment.")
        line.wallet_transaction_id = result["transaction_id"]
        line.status = "paid"
        line.paid_at = datetime.now(timezone.utc)
        db.session.add(line)
        settlement.status = (
            "cash_recorded"
            if not MarketplaceSettlementLine.query.filter_by(
                settlement_id=settlement.id, status="receivable"
            ).count()
            else "cash_commission_due"
        )
        db.session.add(settlement)
        db.session.commit()
        return {"invoice_id": str(invoice_id), "commission_paid": str(line.amount), "status": line.status}

    @classmethod
    def get_user_summary(cls, user_id: int) -> Dict[str, Any]:
        from sqlalchemy import func

        cls.release_due_settlements(limit=100)
        lines = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.beneficiary_user_id == int(user_id)
        ).all()
        pending = {}
        released = {}
        cash_collected = {}
        for line in lines:
            code = str(line.currency).upper()
            bucket = pending if line.status == "pending" else (
                released if line.status == "paid" else (
                    cash_collected if line.status == "cash_collected" else None
                )
            )
            if bucket is not None:
                bucket[code] = bucket.get(code, Decimal("0")) + Decimal(str(line.amount))
        commission_due = {}
        due_lines = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.debtor_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "platform_commission",
            MarketplaceSettlementLine.status == "receivable",
        ).all()
        for line in due_lines:
            code = str(line.currency).upper()
            commission_due[code] = commission_due.get(code, Decimal("0")) + Decimal(str(line.amount))
        owner_cash_due = {}
        owner_debt_lines = MarketplaceSettlementLine.query.filter(
            MarketplaceSettlementLine.debtor_user_id == int(user_id),
            MarketplaceSettlementLine.line_type == "vehicle_owner_earnings",
            MarketplaceSettlementLine.status == "cash_due_from_driver",
        ).all()
        for line in owner_debt_lines:
            code = str(line.currency).upper()
            owner_cash_due[code] = owner_cash_due.get(code, Decimal("0")) + Decimal(str(line.amount))
        return {
            "pending_settlement": {k: str(v.quantize(_CENT)) for k, v in pending.items()},
            "released_to_wallet": {k: str(v.quantize(_CENT)) for k, v in released.items()},
            "cash_collected_by_driver": {k: str(v.quantize(_CENT)) for k, v in cash_collected.items()},
            "cash_commission_due": {k: str(v.quantize(_CENT)) for k, v in commission_due.items()},
            "cash_vehicle_owner_due": {k: str(v.quantize(_CENT)) for k, v in owner_cash_due.items()},
            "withdrawal_source": "the driver's ordinary Wallet balance; withdrawal is a separate Wallet operation",
        }

    @staticmethod
    def _serialize(settlement: MarketplaceSettlement):
        return {
            "settlement_id": str(settlement.id),
            "invoice_id": str(settlement.invoice_id),
            "service_code": settlement.service_code,
            "gross_amount": str(settlement.gross_amount),
            "commission_amount": str(settlement.commission_amount),
            "provider_net_amount": str(settlement.provider_net_amount),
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
