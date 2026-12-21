"""
Wallet-owned marketplace invoice/payment-intent contract.

Transport and other marketplace modules may create an obligation and report
service lifecycle facts. They must not debit wallets, call provider gateways,
record cash as received, or mark an invoice paid directly.
"""
import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.extensions import db
from app.wallet.models.marketplace_invoice import (
    MarketplaceInvoice,
    MarketplacePaymentAttempt,
    MarketplaceAllocation,
)

logger = logging.getLogger(__name__)

# Wallet-owned integration capability registry.
# A configured method becomes available for marketplace settlement when
# its PaymentMethodConfig.marketplace_collection_implemented = True.
# This replaces the hardcoded _MARKETPLACE_COLLECTION_METHODS set.
_SUPPORTED_SETTLEMENT_TIMINGS = frozenset({"pay_on_completion", "pay_now", "deposit", "pay_on_arrival"})
_MONEY_QUANTUM = Decimal("0.01")
_SETTLED_STATES = frozenset({"paid", "cash_received"})


class MarketplaceInvoiceError(Exception):
    """Stable, safe error from the Wallet marketplace invoice boundary."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _money(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(
            _MONEY_QUANTUM, rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise MarketplaceInvoiceError("invalid_amount", "Invoice amount is invalid") from exc
    if not amount.is_finite() or amount <= 0:
        raise MarketplaceInvoiceError("invalid_amount", "Invoice amount must be greater than zero")
    return amount


def _currency(value: Any) -> str:
    result = str(value or "").strip().upper()
    if not result or len(result) > 10 or not result.isalpha():
        raise MarketplaceInvoiceError("invalid_currency", "Invoice currency is invalid")
    return result


def _status_value(value: Any) -> str:
    return str(getattr(value, "value", value) or "").strip().lower()


class MarketplaceInvoiceService:
    """Wallet boundary for marketplace collection, receipt and settlement."""

    @staticmethod
    def _method_config(
        method_id: str,
        *,
        currency: str,
        amount: Decimal,
        settlement_timing: str,
        service_country_code: Optional[str] = None,
    ):
        from app.wallet.models.payment_method import PaymentMethodConfig

        method_id = str(method_id or "").strip().lower()
        config = PaymentMethodConfig.query.filter_by(
            method_id=method_id,
            is_enabled=True,
            is_active=True,
        ).first()
        if config is None:
            raise MarketplaceInvoiceError(
                "method_unavailable",
                "This payment method is not enabled in Wallet configuration.",
            )
        if not config.marketplace_collection_implemented:
            raise MarketplaceInvoiceError(
                "method_not_integrated",
                "This payment method does not have marketplace collection implemented.",
            )
        config = PaymentMethodConfig.query.filter_by(
            method_id=method_id,
            is_enabled=True,
            is_active=True,
        ).first()
        if config is None:
            raise MarketplaceInvoiceError(
                "method_unavailable",
                "This payment method is not enabled in Wallet configuration.",
            )
        if not config.supports_currency(currency):
            raise MarketplaceInvoiceError(
                "currency_not_supported",
                "Wallet has not enabled this payment method for the quoted currency.",
            )
        timings = {
            str(item).strip().lower()
            for item in (config.allowed_timings or [])
        }
        if settlement_timing not in timings:
            raise MarketplaceInvoiceError(
                "timing_not_supported",
                "Wallet has not enabled this payment method for pay-on-completion.",
            )
        if service_country_code:
            service_country_code = str(service_country_code).strip().upper()
            if config.country_code and str(config.country_code).upper() != service_country_code:
                raise MarketplaceInvoiceError(
                    "market_not_supported",
                    "This payment method is not configured for the service market.",
                )
        minimum = Decimal(str(config.min_amount or 0))
        maximum = Decimal(str(config.max_amount)) if config.max_amount is not None else None
        if amount < minimum or (maximum is not None and amount > maximum):
            raise MarketplaceInvoiceError(
                "amount_out_of_range",
                "The quoted amount is outside the configured limits for this payment method.",
            )
        return config

    @staticmethod
    def _wallet_account_available(payer_user_id: Optional[int], currency: str) -> bool:
        if payer_user_id is None:
            return False
        from app.wallet.models.ledger import AccountModel

        accounts = AccountModel.query.filter_by(
            user_id=payer_user_id,
            owner_type="user",
            currency=currency,
        ).all()
        return any(
            _status_value(account.status) == "active"
            and not bool(account.is_frozen)
            for account in accounts
        )

    @staticmethod
    def _wallet_requires_transaction_pin(payer_user_id: Optional[int]) -> bool:
        """Whether deferred wallet payment would bypass an existing PIN prompt."""
        if payer_user_id is None:
            return True
        try:
            from app.identity.models.user import User

            payer = User.query.filter_by(id=int(payer_user_id)).first()
            # Fail closed if the payer cannot be loaded. A missing user should
            # not make an unauthenticated wallet method appear selectable.
            return payer is None or bool(payer.transaction_pin_hash)
        except Exception:
            logger.exception("Could not verify transaction-PIN eligibility for Wallet marketplace payment")
            return True

    @staticmethod
    def _get_transport_escrow_account(currency: str):
        """Resolve a configured Transport escrow account; never create one at checkout."""
        from app.wallet.models.ledger import AccountModel, AccountType

        account = AccountModel.query.filter(
            AccountModel.platform_account.is_(True),
            AccountModel.owner_type == "platform",
            AccountModel.account_type == AccountType.ESCROW.value,
            AccountModel.currency == currency,
            AccountModel.status == "active",
            AccountModel.is_frozen.is_(False),
            AccountModel.extra_data.contains({"service_type": "transport"}),
        ).first()
        if account is None:
            raise MarketplaceInvoiceError(
                "transport_escrow_unavailable",
                "Transport Wallet escrow is not configured for this currency. Payment remains pending.",
            )
        return account

    @classmethod
    def list_available_methods(
        cls,
        *,
        payer_user_id: Optional[int],
        currency: str,
        amount: Optional[Any] = None,
        settlement_timing: str = "pay_on_completion",
        service_country_code: Optional[str] = None,
        payer_country_code: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """List only methods Wallet can actually settle for these invoice terms.

        Payer country is carried as context for future provider eligibility;
        it is intentionally not inferred from nationality. At present only
        Wallet balance and cash have implemented marketplace settlement paths.
        """
        try:
            normalized_currency = _currency(currency)
            timing = str(settlement_timing or "").strip().lower()
            if timing not in _SUPPORTED_SETTLEMENT_TIMINGS:
                return []
            quote_amount = _money(amount) if amount is not None else None

            from app.wallet.models.payment_method import PaymentMethodConfig

            configs = PaymentMethodConfig.query.filter_by(
                is_enabled=True, is_active=True,
            ).all()
            available = []
            for config in configs:
                method_id = str(config.method_id or "").strip().lower()
                if not config.marketplace_collection_implemented:
                    continue
                if not config.supports_currency(normalized_currency):
                    continue
                if timing not in {
                    str(item).strip().lower()
                    for item in (config.allowed_timings or [])
                }:
                    continue
                if service_country_code and str(config.country_code or "").upper() != str(service_country_code).upper():
                    continue
                if quote_amount is not None:
                    minimum = Decimal(str(config.min_amount or 0))
                    maximum = Decimal(str(config.max_amount)) if config.max_amount is not None else None
                    if quote_amount < minimum or (maximum is not None and quote_amount > maximum):
                        continue
                if method_id == "wallet" and not cls._wallet_account_available(
                    payer_user_id, normalized_currency
                ):
                    continue
                if method_id == "wallet" and cls._wallet_requires_transaction_pin(
                    payer_user_id
                ):
                    # There is no rider pre-authorization UI for an end-of-trip
                    # transfer in this increment. Don't offer a method that
                    # Wallet would later reject because the account requires PIN.
                    continue

                category = {
                    "cash": "offline",
                    "wallet": "digital",
                }.get(method_id, "digital")
                description = (
                    f"Pay from your {normalized_currency} Wallet balance at trip end. "
                    "No automatic currency conversion is performed."
                    if method_id == "wallet"
                    else f"Pay the driver directly in {normalized_currency} after the trip."
                )
                available.append({
                    "code": method_id,
                    "label": config.display_name,
                    "default": method_id == "cash",
                    "category": category,
                    "gateway": config.provider_name if config.provider_name != "afcon360" else None,
                    "description": description,
                    "metadata": {
                        "currency": normalized_currency,
                        "settlement_timing": timing,
                        "service_country_code": service_country_code,
                        "payer_country_code": payer_country_code,
                    },
                })
            available.sort(key=lambda item: (not item["default"], item["label"].lower()))
            return available
        except MarketplaceInvoiceError:
            return []
        except Exception:
            # Configuration problems must hide methods, never cause a fallback
            # to a transport-owned catalogue or pretend cash is available.
            logger.exception("Wallet marketplace method eligibility failed closed")
            return []

    @staticmethod
    def get_invoice(invoice_id: Any, *, for_update: bool = False) -> MarketplaceInvoice:
        try:
            parsed_id = uuid.UUID(str(invoice_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError("invoice_not_found", "Wallet invoice not found") from exc
        query = MarketplaceInvoice.query.filter_by(id=parsed_id)
        if for_update:
            query = query.with_for_update()
        invoice = query.first()
        if invoice is None:
            raise MarketplaceInvoiceError("invoice_not_found", "Wallet invoice not found")
        return invoice

    @staticmethod
    def find_invoice(
        service_code: str,
        service_reference: str,
        *,
        for_update: bool = False,
    ) -> Optional[MarketplaceInvoice]:
        query = MarketplaceInvoice.query.filter_by(
            service_code=str(service_code or "").strip().lower(),
            service_reference=str(service_reference or "").strip(),
        )
        if for_update:
            query = query.with_for_update()
        return query.first()

    @staticmethod
    def _immutable_terms_match(
        invoice: MarketplaceInvoice,
        *,
        service_code: str,
        service_reference: str,
        payer_user_id: int,
        amount: Decimal,
        currency: str,
        payment_method: str,
        settlement_timing: str,
        service_country_code: Optional[str],
        payer_country_code: Optional[str],
    ) -> bool:
        return (
            invoice.service_code == service_code
            and invoice.service_reference == service_reference
            and int(invoice.payer_user_id) == int(payer_user_id)
            and Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM) == amount
            and str(invoice.currency).upper() == currency
            and str(invoice.payment_method).lower() == payment_method
            and str(invoice.settlement_timing).lower() == settlement_timing
            and invoice.service_country_code == service_country_code
            and invoice.payer_country_code == payer_country_code
        )

    @classmethod
    def create_invoice(
        cls,
        *,
        idempotency_key: str,
        service_code: str,
        service_reference: str,
        payer_user_id: int,
        amount: Any,
        currency: str,
        payment_method: str,
        settlement_timing: str = "pay_on_completion",
        service_country_code: Optional[str] = None,
        payer_country_code: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        commit: bool = True,
    ) -> MarketplaceInvoice:
        """Create or replay one Wallet-owned invoice without moving money."""
        key = str(idempotency_key or "").strip()
        code = str(service_code or "").strip().lower()
        reference = str(service_reference or "").strip()
        method = str(payment_method or "").strip().lower()
        timing = str(settlement_timing or "").strip().lower()
        normalized_currency = _currency(currency)
        normalized_amount = _money(amount)
        service_country = (
            str(service_country_code).strip().upper() if service_country_code else None
        )
        payer_country = (
            str(payer_country_code).strip().upper() if payer_country_code else None
        )
        if not key or len(key) > 255:
            raise MarketplaceInvoiceError("invalid_idempotency_key", "Wallet invoice idempotency key is invalid")
        if not code or len(code) > 50 or not reference or len(reference) > 255:
            raise MarketplaceInvoiceError("invalid_service_reference", "Marketplace service reference is invalid")
        if payer_user_id is None:
            raise MarketplaceInvoiceError("payer_required", "A payer is required for this invoice")
        if timing not in _SUPPORTED_SETTLEMENT_TIMINGS:
            raise MarketplaceInvoiceError("timing_not_supported", "Wallet does not support this settlement timing")

        existing = MarketplaceInvoice.query.filter_by(idempotency_key=key).first()
        if existing is None:
            existing = MarketplaceInvoice.query.filter_by(
                service_code=code, service_reference=reference,
            ).first()
        if existing is not None:
            if not cls._immutable_terms_match(
                existing,
                service_code=code,
                service_reference=reference,
                payer_user_id=payer_user_id,
                amount=normalized_amount,
                currency=normalized_currency,
                payment_method=method,
                settlement_timing=timing,
                service_country_code=service_country,
                payer_country_code=payer_country,
            ):
                raise MarketplaceInvoiceError(
                    "invoice_idempotency_conflict",
                    "This marketplace reference already has a Wallet invoice with different terms.",
                )
            return existing

        cls._method_config(
            method,
            currency=normalized_currency,
            amount=normalized_amount,
            settlement_timing=timing,
            service_country_code=service_country,
        )
        if method == "wallet" and not cls._wallet_account_available(
            payer_user_id, normalized_currency
        ):
            raise MarketplaceInvoiceError(
                "wallet_account_missing",
                "A Wallet account in the quoted currency is required for this payment method.",
            )
        if method == "wallet" and cls._wallet_requires_transaction_pin(payer_user_id):
            raise MarketplaceInvoiceError(
                "wallet_pin_authorization_unavailable",
                "Wallet payment with a configured transaction PIN needs rider pre-authorization, which is not yet available. Choose another available method.",
            )

        now = datetime.now(timezone.utc)
        invoice_id = uuid.uuid4()
        insert_stmt = pg_insert(MarketplaceInvoice).values(
            id=invoice_id,
            idempotency_key=key,
            service_code=code,
            service_reference=reference,
            payer_user_id=int(payer_user_id),
            amount=normalized_amount,
            currency=normalized_currency,
            payment_method=method,
            settlement_timing=timing,
            service_country_code=service_country,
            payer_country_code=payer_country,
            status="pending",
            transaction_id=None,
            provider_reference=None,
            cash_received_by_user_id=None,
            invoice_metadata=dict(metadata or {}),
            receipt_metadata={},
            created_at=now,
            updated_at=now,
        ).on_conflict_do_nothing().returning(MarketplaceInvoice.id)
        inserted_id = db.session.execute(insert_stmt).scalar_one_or_none()

        if inserted_id is not None:
            invoice = cls.get_invoice(inserted_id)
        else:
            # PostgreSQL waits for a concurrent conflicting insert to commit,
            # then returns no row here. Resolve the winner in the same transaction
            # instead of leaking IntegrityError or creating a second invoice.
            invoice = MarketplaceInvoice.query.filter_by(
                idempotency_key=key,
            ).first()
            if invoice is None:
                invoice = MarketplaceInvoice.query.filter_by(
                    service_code=code,
                    service_reference=reference,
                ).first()
            if invoice is None:
                raise MarketplaceInvoiceError(
                    "invoice_conflict_unresolved",
                    "Wallet could not resolve a concurrent invoice request. Retry safely.",
                )
            if not cls._immutable_terms_match(
                invoice,
                service_code=code,
                service_reference=reference,
                payer_user_id=payer_user_id,
                amount=normalized_amount,
                currency=normalized_currency,
                payment_method=method,
                settlement_timing=timing,
                service_country_code=service_country,
                payer_country_code=payer_country,
            ):
                raise MarketplaceInvoiceError(
                    "invoice_idempotency_conflict",
                    "This marketplace reference already has a Wallet invoice with different terms.",
                )

        if commit:
            db.session.commit()
        return invoice

    @classmethod
    def _validate_context(
        cls,
        invoice: MarketplaceInvoice,
        *,
        service_code: str,
        service_reference: str,
        payer_user_id: int,
        amount: Any,
        currency: str,
    ) -> None:
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        if (
            invoice.service_code != str(service_code or "").strip().lower()
            or invoice.service_reference != str(service_reference or "").strip()
            or int(invoice.payer_user_id) != int(payer_user_id)
            or Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM) != normalized_amount
            or str(invoice.currency).upper() != normalized_currency
        ):
            raise MarketplaceInvoiceError(
                "invoice_context_mismatch",
                "The settlement details do not match the confirmed Wallet invoice.",
            )

    @classmethod
    def mark_due_after_completion(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        service_code: str,
        service_reference: str,
        amount: Any,
        currency: str,
        commit: bool = True,
    ) -> MarketplaceInvoice:
        """Record the service-completion fact. This does not mean it was paid."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        cls._validate_context(
            invoice,
            service_code=service_code,
            service_reference=service_reference,
            payer_user_id=payer_user_id,
            amount=amount,
            currency=currency,
        )
        if invoice.status == "pending":
            invoice.status = "due"
            invoice.due_at = datetime.now(timezone.utc)
            db.session.add(invoice)
            if commit:
                db.session.commit()
            return invoice
        if invoice.status in {"due", "paid", "cash_received"}:
            return invoice
        raise MarketplaceInvoiceError(
            "invoice_not_payable",
            "This Wallet invoice is not payable in its current state.",
        )

    @classmethod
    def settle_after_completion(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        service_code: str,
        service_reference: str,
        amount: Any,
        currency: str,
        request_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Settle a completed service through Wallet, idempotently.

        At present this executes the Wallet-balance collection path only. Other
        digital methods remain unavailable until Wallet has a real provider
        initiation, verification, and callback lifecycle for marketplace invoices.
        """
        invoice = cls.mark_due_after_completion(
            invoice_id=invoice_id,
            payer_user_id=payer_user_id,
            service_code=service_code,
            service_reference=service_reference,
            amount=amount,
            currency=currency,
        )
        if invoice.status in _SETTLED_STATES:
            return {
                "invoice_id": str(invoice.id),
                "status": invoice.status,
                "transaction_id": str(invoice.transaction_id) if invoice.transaction_id else None,
                "already_processed": True,
            }
        if invoice.payment_method == "cash":
            return {
                "invoice_id": str(invoice.id),
                "status": "due",
                "transaction_id": None,
                "requires_cash_receipt_confirmation": True,
            }
        # For other methods (wallet, mobile_money_*, flutterwave, etc.),
        # settlement implementation must exist. The config flag
        # marketplace_collection_implemented guarantees the method was
        # vetted, but the actual settlement logic lives here per method.
        if invoice.payment_method == "wallet":
            # existing wallet settlement logic continues below
            pass
        else:
            raise MarketplaceInvoiceError(
                "method_not_integrated",
                f"Marketplace settlement for {invoice.payment_method} is not yet implemented.",
            )

        from app.wallet.exceptions import (
            InsufficientBalanceError,
            TransactionPINError,
            WalletNotFoundError,
        )
        from app.wallet.models.transaction import TransactionModel
        from app.wallet.services.wallet_service import WalletService

        wallet_service = WalletService()
        account = wallet_service.account_repo.get_by_user_id(
            invoice.payer_user_id, invoice.currency
        )
        if account is None or str(account.currency).upper() != invoice.currency:
            raise MarketplaceInvoiceError(
                "wallet_account_missing",
                "No Wallet account exists in the invoice currency.",
            )
        if (
            _status_value(account.status) != "active"
            or bool(account.is_frozen)
            or _status_value(account.owner_type) != "user"
        ):
            raise MarketplaceInvoiceError(
                "wallet_account_unavailable",
                "The payer Wallet account is not active for this payment.",
            )

        # Collection must have a real destination inside Wallet's ledger.
        # A debit-only withdraw is not marketplace settlement: that would make
        # the invoice appear paid without holding the fare for later payout.
        escrow = cls._get_transport_escrow_account(invoice.currency)
        wallet_key = "MARKETPLACE-INVOICE-" + str(invoice.id)
        transfer_metadata = {
            "marketplace_invoice_id": str(invoice.id),
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "settlement_timing": invoice.settlement_timing,
            "request_id": request_id,
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": "transport",
        }
        try:
            result = wallet_service.transfer(
                from_account_id=str(account.id),
                to_account_id=str(escrow.id),
                amount=Decimal(str(invoice.amount)),
                currency=invoice.currency,
                client_request_id=wallet_key,
                note=f"Transport marketplace invoice {invoice.service_reference}",
                metadata=transfer_metadata,
                system_initiated=True,
            )
        except TransactionPINError as exc:
            # Never bypass Wallet's transaction-PIN controls for a deferred
            # marketplace transfer. A future rider pre-authorization step must
            # provide the explicit Wallet authorization before this can settle.
            raise MarketplaceInvoiceError(
                "transaction_pin_required",
                "Wallet requires transaction PIN authorization. This invoice remains due; no payment was confirmed.",
            ) from exc
        except InsufficientBalanceError as exc:
            raise MarketplaceInvoiceError(
                "insufficient_funds",
                "Your Wallet balance is too low. Add funds, then retry payment.",
            ) from exc
        except WalletNotFoundError as exc:
            raise MarketplaceInvoiceError(
                "wallet_account_missing",
                "The payer or Transport escrow Wallet account could not be found.",
            ) from exc
        except Exception as exc:
            logger.exception("Wallet collection failed for marketplace invoice %s", invoice.id)
            raise MarketplaceInvoiceError(
                "settlement_unavailable",
                "Wallet could not complete settlement. The invoice remains due and can be retried.",
            ) from exc

        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet did not return a completed transaction reference.",
            )
        try:
            transaction_id = uuid.UUID(str(result["transaction_id"]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet returned an invalid transaction reference.",
            ) from exc

        transaction = TransactionModel.query.filter_by(id=transaction_id).first()
        tx_metadata = transaction.tx_metadata if transaction is not None else {}
        if (
            transaction is None
            or _status_value(transaction.status) != "completed"
            or _status_value(transaction.tx_type) != "transfer"
            or Decimal(str(transaction.amount)).quantize(_MONEY_QUANTUM)
            != Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM)
            or str(transaction.currency).upper() != invoice.currency
            or transaction.user_id is None
            or int(transaction.user_id) != int(invoice.payer_user_id)
            or transaction.recipient_user_id is None
            or int(transaction.recipient_user_id) != int(escrow.user_id)
            or not isinstance(tx_metadata, dict)
            or tx_metadata.get("marketplace_invoice_id") != str(invoice.id)
            or tx_metadata.get("escrow_account_id") != str(escrow.id)
        ):
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet's canonical transaction does not match this invoice.",
            )

        # Wallet transfer commits the canonical double-entry transaction before
        # returning. Re-lock the invoice and mark it paid only after verifying
        # the transaction, payer, invoice, and configured Transport escrow destination.
        invoice = cls.get_invoice(invoice.id, for_update=True)
        if invoice.status == "paid":
            if invoice.transaction_id != transaction_id:
                raise MarketplaceInvoiceError(
                    "invoice_already_paid",
                    "This invoice has already been settled by a different transaction.",
                )
            return {
                "invoice_id": str(invoice.id),
                "status": "paid",
                "transaction_id": str(invoice.transaction_id),
                "already_processed": True,
            }
        if invoice.status != "due":
            raise MarketplaceInvoiceError(
                "invoice_state_changed",
                "The Wallet invoice changed state during settlement; reconcile before retrying.",
            )
        invoice.status = "paid"
        invoice.transaction_id = transaction_id
        invoice.provider_reference = str(transaction_id)
        invoice.paid_at = datetime.now(timezone.utc)
        invoice.invoice_metadata = {
            **(invoice.invoice_metadata or {}),
            "settlement_request_id": request_id,
        }
        db.session.add(invoice)
        db.session.commit()
        return {
            "invoice_id": str(invoice.id),
            "status": "paid",
            "transaction_id": str(transaction_id),
            "already_processed": False,
        }

    @classmethod
    def confirm_cash_receipt(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        service_code: str,
        service_reference: str,
        amount: Any,
        currency: str,
        driver_user_id: int,
        driver_profile_id: int,
        driver_code: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Wallet-owned receipt record for cash collected directly by a driver."""
        from app.wallet.models.audit import AuditLogModel

        invoice = cls.get_invoice(invoice_id, for_update=True)
        cls._validate_context(
            invoice,
            service_code=service_code,
            service_reference=service_reference,
            payer_user_id=payer_user_id,
            amount=amount,
            currency=currency,
        )
        if invoice.payment_method != "cash":
            raise MarketplaceInvoiceError(
                "method_mismatch",
                "This invoice did not select cash payment.",
            )

        receipt = dict(invoice.receipt_metadata or {})
        if invoice.status == "cash_received":
            if int(receipt.get("driver_profile_id") or -1) == int(driver_profile_id):
                return {
                    "invoice_id": str(invoice.id),
                    "status": "cash_received",
                    "already_processed": True,
                }
            raise MarketplaceInvoiceError(
                "cash_already_confirmed",
                "Cash receipt has already been confirmed for this invoice.",
            )
        if invoice.status != "due":
            raise MarketplaceInvoiceError(
                "invoice_not_due",
                "Cash can be confirmed only after Wallet records the completed trip as due.",
            )

        now = datetime.now(timezone.utc)
        invoice.status = "cash_received"
        invoice.cash_received_at = now
        invoice.cash_received_by_user_id = int(driver_user_id)
        invoice.receipt_metadata = {
            "driver_user_id": int(driver_user_id),
            "driver_profile_id": int(driver_profile_id),
            "driver_code": str(driver_code or "")[:100] or None,
            "confirmed_at": now.isoformat(),
            "amount": str(invoice.amount),
            "currency": invoice.currency,
            "service_reference": invoice.service_reference,
            "collection_channel": "direct_cash_to_driver",
        }
        db.session.add(AuditLogModel(
            actor_id=int(driver_user_id),
            action="marketplace_cash_receipt_confirmed",
            description="Driver confirmed direct cash receipt for a completed marketplace service.",
            before_state={"invoice_id": str(invoice.id), "status": "due"},
            after_state={
                "invoice_id": str(invoice.id),
                "status": "cash_received",
                "driver_profile_id": int(driver_profile_id),
                "amount": str(invoice.amount),
                "currency": invoice.currency,
            },
            request_id=invoice.idempotency_key[:100],
        ))
        if commit:
            db.session.commit()
        return {
            "invoice_id": str(invoice.id),
            "status": "cash_received",
            "already_processed": False,
        }


    @classmethod
    def record_external_cash_receipt(
        cls,
        *,
        invoice_id: Any,
        amount: Any,
        currency: str,
        collector_user_id: int,
        collection_point: str,
        received_at: Any,
        authorize_collector: Any,
        receipt_number: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Record cash physically received by an authorized Events cashier.

        The Wallet API supplies a server-side authorize_collector callback.
        The callback must resolve the event and collection point from
        server-owned state and prove that the collector is currently assigned
        to receive cash there. Client-supplied IDs are never authorization.

        This records an external receipt, not a Wallet transaction. It leaves
        transaction_id and payment allocations untouched. The invoice row
        lock serializes receipt retries for this invoice; a PostgreSQL
        transaction advisory lock serializes receipt-number uniqueness across
        invoices without adding a schema migration.

        Callback interface:
            authorize_collector(
                invoice_id, service_code, service_reference, invoice_metadata,
                collector_user_id, collection_point
            ) -> bool
        """
        from app.wallet.models.audit import AuditLogModel
        from app.notifications.events import EventType, emit_event

        invoice = cls.get_invoice(invoice_id, for_update=True)
        service_code = str(invoice.service_code or "").strip().lower()
        if service_code != "events":
            raise MarketplaceInvoiceError(
                "invalid_invoice_service",
                "External host cash receipts are currently supported for Events invoices only.",
            )
        invoice_payment_method = str(invoice.payment_method or "").strip().lower()
        if invoice_payment_method not in {"cash", "unselected"}:
            raise MarketplaceInvoiceError(
                "cash_method_required",
                "A host cash receipt is valid only for a Cash or unselected Wallet invoice.",
            )

        try:
            collector_id = int(collector_user_id)
        except (TypeError, ValueError) as exc:
            raise MarketplaceInvoiceError(
                "invalid_collector",
                "A valid authenticated cashier is required.",
            ) from exc
        if isinstance(collector_user_id, bool) or collector_id <= 0:
            raise MarketplaceInvoiceError(
                "invalid_collector",
                "A valid authenticated cashier is required.",
            )

        point_id = str(collection_point or "").strip()
        if not point_id or len(point_id) > 255:
            raise MarketplaceInvoiceError(
                "invalid_collection_point",
                "A valid event collection point is required.",
            )

        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        if normalized_currency != str(invoice.currency or "").strip().upper():
            raise MarketplaceInvoiceError(
                "currency_mismatch",
                "The receipt currency does not match the Wallet invoice.",
            )

        timestamp_text = str(received_at or "").strip()
        try:
            parsed_received_at = datetime.fromisoformat(
                timestamp_text.replace("Z", "+00:00")
            )
        except (TypeError, ValueError) as exc:
            raise MarketplaceInvoiceError(
                "invalid_timestamp",
                "Provide the time cash was physically received as an ISO-8601 timestamp.",
            ) from exc
        if parsed_received_at.tzinfo is None or parsed_received_at.utcoffset() is None:
            raise MarketplaceInvoiceError(
                "invalid_timestamp",
                "The cash receipt timestamp must include a timezone.",
            )
        received_at_utc = parsed_received_at.astimezone(timezone.utc)
        recorded_at = datetime.now(timezone.utc)
        if received_at_utc > recorded_at + timedelta(minutes=5):
            raise MarketplaceInvoiceError(
                "invalid_timestamp",
                "The cash receipt timestamp cannot be in the future.",
            )
        invoice_created_at = invoice.created_at
        if invoice_created_at is not None:
            if invoice_created_at.tzinfo is None or invoice_created_at.utcoffset() is None:
                raise MarketplaceInvoiceError(
                    "invoice_timestamp_invalid",
                    "The Wallet invoice creation timestamp is invalid.",
                )
            invoice_created_at_utc = invoice_created_at.astimezone(timezone.utc)
            if received_at_utc < invoice_created_at_utc - timedelta(minutes=5):
                raise MarketplaceInvoiceError(
                    "invalid_timestamp",
                    "The cash receipt timestamp cannot predate the Wallet invoice.",
                )

        supplied_receipt_number = str(receipt_number or "").strip() or None
        if supplied_receipt_number and (
            len(supplied_receipt_number) > 100
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,99}", supplied_receipt_number) is None
        ):
            raise MarketplaceInvoiceError(
                "invalid_receipt_number",
                "The receipt number contains unsupported characters or is too long.",
            )

        idempotency_key = hashlib.sha256(
            (
                f"{invoice.id}|{collector_id}|"
                f"{received_at_utc.isoformat()}"
            ).encode("utf-8")
        ).hexdigest()

        # The domain adapter is deliberately supplied by Events. Wallet does
        # not infer event ownership, staff roles, or collection-point scope.
        if not callable(authorize_collector):
            raise MarketplaceInvoiceError(
                "cashier_authorization_unavailable",
                "Events cashier authorization is not available; no receipt was recorded.",
            )
        try:
            authorized = authorize_collector(
                invoice_id=str(invoice.id),
                service_code=service_code,
                service_reference=str(invoice.service_reference),
                invoice_metadata=dict(invoice.invoice_metadata or {}),
                collector_user_id=collector_id,
                collection_point=point_id,
            )
        except Exception as exc:
            logger.exception("Events cashier authorization failed for Wallet invoice %s", invoice.id)
            raise MarketplaceInvoiceError(
                "cashier_authorization_unavailable",
                "Events cashier authorization could not be verified.",
            ) from exc
        if authorized is not True:
            raise MarketplaceInvoiceError(
                "collector_unauthorized",
                "This user is not authorized to receive cash for this event at this collection point.",
            )

        current_receipt = dict(invoice.receipt_metadata or {})
        if _status_value(invoice.status) == "cash_received":
            try:
                existing_amount = Decimal(str(current_receipt.get("amount") or "0")).quantize(_MONEY_QUANTUM)
            except Exception:
                existing_amount = None
            try:
                existing_collector_id = int(current_receipt.get("collector_user_id") or -1)
            except (TypeError, ValueError):
                existing_collector_id = -1
            replay_matches = (
                current_receipt.get("collection_channel") == "external_cash_to_host"
                and current_receipt.get("idempotency_key") == idempotency_key
                and existing_collector_id == collector_id
                and str(current_receipt.get("collection_point") or "") == point_id
                and str(current_receipt.get("received_at") or "") == received_at_utc.isoformat()
                and existing_amount == normalized_amount
                and str(current_receipt.get("currency") or "").upper() == normalized_currency
                and (
                    supplied_receipt_number is None
                    or supplied_receipt_number == str(current_receipt.get("receipt_number") or "")
                )
            )
            if replay_matches:
                return {
                    "invoice_id": str(invoice.id),
                    "status": "cash_received",
                    "receipt_number": str(current_receipt.get("receipt_number")),
                    "amount": str(normalized_amount),
                    "currency": normalized_currency,
                    "collector_id": collector_id,
                    "collection_point": point_id,
                    "timestamp": received_at_utc.isoformat(),
                    "already_processed": True,
                }
            raise MarketplaceInvoiceError(
                "duplicate_receipt",
                "A different cash receipt has already been recorded for this invoice.",
            )

        before_status = _status_value(invoice.status)
        if before_status not in {"pending", "due"} or invoice.transaction_id is not None:
            raise MarketplaceInvoiceError(
                "invoice_not_eligible",
                "This invoice is not in a state that permits an external cash receipt.",
            )

        # Calculate the true outstanding obligation using positive allocations:
        # refund allocations reduce net collected funds rather than increasing
        # the amount already paid.
        allocations = (
            invoice.allocations.all()
            if hasattr(invoice.allocations, "all")
            else list(invoice.allocations or [])
        )
        collected = Decimal("0")
        refunded = Decimal("0")
        for allocation in allocations:
            allocation_amount = Decimal(str(allocation.amount or 0))
            metadata = (
                allocation.allocation_metadata
                if isinstance(allocation.allocation_metadata, dict)
                else {}
            )
            if metadata.get("type") == "refund":
                refunded += allocation_amount
            else:
                collected += allocation_amount
        invoice_total = Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM)
        outstanding = max(
            invoice_total - collected + refunded,
            Decimal("0"),
        ).quantize(_MONEY_QUANTUM)
        if outstanding <= 0 or normalized_amount != outstanding:
            raise MarketplaceInvoiceError(
                "amount_mismatch",
                "The cash amount must exactly match the invoice's outstanding total.",
            )

        resolved_receipt_number = supplied_receipt_number or (
            "PWR-" + uuid.uuid4().hex.upper()
        )
        # Serialize duplicate-number checks across different invoice rows.
        db.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:receipt_number, 0))"),
            {"receipt_number": resolved_receipt_number},
        )
        receipt_number_owner = MarketplaceInvoice.query.filter(
            func.jsonb_extract_path_text(
                MarketplaceInvoice.receipt_metadata, "receipt_number"
            ) == resolved_receipt_number,
            MarketplaceInvoice.id != invoice.id,
        ).first()
        if receipt_number_owner is not None:
            raise MarketplaceInvoiceError(
                "receipt_number_conflict",
                "This receipt number has already been used.",
            )

        receipt_data = {
            **current_receipt,
            "receipt_type": "external_cash_receipt",
            "collection_channel": "external_cash_to_host",
            "invoice_id": str(invoice.id),
            "service_code": service_code,
            "service_reference": str(invoice.service_reference),
            "amount": str(normalized_amount),
            "currency": normalized_currency,
            "collector_user_id": collector_id,
            "collection_point": point_id,
            "received_at": received_at_utc.isoformat(),
            "recorded_at": recorded_at.isoformat(),
            "receipt_number": resolved_receipt_number,
            "idempotency_key": idempotency_key,
        }

        invoice.status = "cash_received"
        invoice.cash_received_at = received_at_utc
        invoice.cash_received_by_user_id = collector_id
        invoice.receipt_metadata = receipt_data
        db.session.add(invoice)
        db.session.add(AuditLogModel(
            actor_id=collector_id,
            action="marketplace_external_cash_receipt_recorded",
            description="Authorized Events cashier recorded cash physically received by the event host.",
            before_state={
                "invoice_id": str(invoice.id),
                "status": before_status,
                "outstanding_amount": str(outstanding),
            },
            after_state={
                "invoice_id": str(invoice.id),
                "status": "cash_received",
                "receipt_number": resolved_receipt_number,
                "amount": str(normalized_amount),
                "currency": normalized_currency,
                "collector_user_id": collector_id,
                "collection_point": point_id,
                "received_at": received_at_utc.isoformat(),
            },
            request_id=idempotency_key[:100],
            audit_metadata={"receipt_type": "external_cash_receipt"},
        ))

        event_envelope = emit_event(
            EventType.CASH_RECEIPT_RECORDED,
            payload={
                "invoice_id": str(invoice.id),
                "service_code": service_code,
                "service_reference": str(invoice.service_reference),
                "amount": str(normalized_amount),
                "currency": normalized_currency,
                "collector_id": collector_id,
                "collection_point": point_id,
                "timestamp": received_at_utc.isoformat(),
                "receipt_number": resolved_receipt_number,
            },
            aggregate_type="marketplace_invoice",
            aggregate_id=str(invoice.id),
            actor_type="user",
            actor_id=collector_id,
            session=db.session,
        )
        if event_envelope is None:
            raise MarketplaceInvoiceError(
                "cash_receipt_event_failed",
                "The cash receipt event could not be recorded; retry without issuing a ticket.",
            )

        if commit:
            db.session.commit()
        return {
            "invoice_id": str(invoice.id),
            "status": "cash_received",
            "receipt_number": resolved_receipt_number,
            "amount": str(normalized_amount),
            "currency": normalized_currency,
            "collector_id": collector_id,
            "collection_point": point_id,
            "timestamp": received_at_utc.isoformat(),
            "already_processed": False,
        }

    @classmethod
    def get_payment_certificate(cls, invoice_id: Any, *, requesting_user_id: Optional[int] = None, requestor_role: Optional[str] = None) -> Dict[str, Any]:
        """
        Authoritative payment certificate — everything any party needs to prove
        what was paid, to whom, how, when, and why.
        
        Access control:
        - Payer (invoice.payer_user_id) → full certificate
        - Payee (cash_received_by_user_id or driver linked via service_reference) → full certificate
        - Platform admin/owner/super_admin/finance → full certificate
        - Third-party auditor (explicit scope) → full certificate
        - Others → 403
        """
        invoice = cls.get_invoice(invoice_id, for_update=False)
        
        # ---- Access Control ----
        allowed = False
        requestor = None
        if requesting_user_id:
            requestor = db.session.get(User, requesting_user_id)
            if requestor:
                # Payer
                if invoice.payer_user_id == requesting_user_id:
                    allowed = True
                # Payee (cash receipt)
                elif invoice.cash_received_by_user_id == requesting_user_id:
                    allowed = True
                # Payee (assigned transport driver). Transport invoices may
                # reference either the Booking or its originating RideRequest.
                elif cls._transport_assigned_driver_user_id(invoice) == requesting_user_id:
                    allowed = True
                # Platform roles
                elif hasattr(requestor, 'has_global_role'):
                    try:
                        if (requestor.has_global_role('owner') or 
                            requestor.has_global_role('super_admin') or
                            requestor.has_global_role('finance') or
                            requestor.has_global_role('auditor')):
                            allowed = True
                    except Exception:
                        pass
        
        if not allowed:
            raise MarketplaceInvoiceError(
                "access_denied",
                "You are not authorized to view this payment certificate."
            )
        
        # ---- Build Certificate ----
        cert = {
            "certificate_id": f"PAY-CERT-{invoice.id}",
            "issued_at": datetime.now(timezone.utc).isoformat(),
            "version": 1,
            
            # -- Core Payment Facts --
            "payment": {
                "invoice_id": str(invoice.id),
                "service_code": invoice.service_code,
                "service_reference": invoice.service_reference,
                "amount": str(invoice.amount),
                "currency": invoice.currency,
                "payment_method": invoice.payment_method,
                "settlement_timing": invoice.settlement_timing,
                "status": invoice.status,
                "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else None,
                "created_at": invoice.created_at.isoformat(),
                "due_at": invoice.due_at.isoformat() if invoice.due_at else None,
            },
            
            # -- Parties --
            "parties": {
                "payer": cls._serialize_user(invoice.payer_user_id, include_wallet=True),
                "payee": cls._resolve_payee(invoice),
                "platform": {
                    "escrow_account_id": str(cls._get_transport_escrow_account(invoice.currency).id),
                    "service_type": invoice.service_code,
                },
            },
            
            # -- Method-Specific Details --
            "method_details": cls._method_details(invoice),
            
            # -- Transaction & Ledger --
            "ledger": cls._ledger_trail(invoice),
            
            # -- Attempts & Allocations --
            "attempts": [
                {
                    "attempt_number": a.attempt_number,
                    "status": a.status,
                    "amount": str(a.amount),
                    "currency": a.currency,
                    "provider_name": a.provider_name,
                    "provider_reference": a.provider_reference,
                    "created_at": a.created_at.isoformat(),
                    "completed_at": a.completed_at.isoformat() if a.completed_at else None,
                    "error_code": a.error_code,
                    "error_message": a.error_message,
                }
                for a in invoice.payment_attempts.order_by(MarketplacePaymentAttempt.attempt_number).all()
            ],
            "allocations": [
                {
                    "transaction_id": str(a.transaction_id),
                    "amount": str(a.amount),
                    "currency": a.currency,
                    "created_at": a.created_at.isoformat(),
                    "allocation_metadata": a.allocation_metadata,
                }
                for a in invoice.allocations.all()
            ],
            
            # -- Why / Context --
            "context": {
                "service_country_code": invoice.service_country_code,
                "payer_country_code": invoice.payer_country_code,
                "invoice_metadata": invoice.invoice_metadata,
                "receipt_metadata": invoice.receipt_metadata,
                "idempotency_key": invoice.idempotency_key,
            },
            
            # -- Audit / Verification --
            "verification": {
                "canonical_transaction_id": str(invoice.transaction_id) if invoice.transaction_id else None,
                "wallet_verified": invoice.status in {"paid", "cash_received", "partially_paid", "partially_refunded", "refunded"},
                "checksum": cls._certificate_checksum(invoice),
            },
        }
        
        return {
            "success": True,
            "data": cert,
        }

    @staticmethod
    def _serialize_user(user_id: int, include_wallet: bool = False) -> Dict[str, Any]:
        from app.identity.models.user import User
        from app.wallet.models.ledger import AccountModel
        from app.utils.enums import Currency
        
        user = db.session.get(User, user_id)
        if not user:
            return {"user_id": user_id, "error": "user_not_found"}
        
        data = {
            "user_id": user.id,
            "public_id": str(user.public_id),
            "name": getattr(user, "display_name", None) or getattr(user, "username", None) or user.email or "Unknown",
            "email": user.email,
            "phone": user.phone,
        }
        if include_wallet:
            accounts = AccountModel.query.filter_by(user_id=user_id, is_deleted=False).all()
            data["wallet_accounts"] = [
                {"account_id": str(a.id), "currency": str(a.currency), "status": a.status}
                for a in accounts
            ]
        return data

    @classmethod
    def _transport_assigned_driver_user_id(cls, invoice: MarketplaceInvoice) -> Optional[int]:
        """Resolve the assigned driver's account for either Transport invoice key.

        Existing invoices can be keyed to a booking reference or to the public
        ID of the ride request that produced the booking. Only an assigned
        DriverProfile can view the certificate; a request without a booking or
        assigned driver grants no access.
        """
        if invoice.service_code != "transport":
            return None

        from app.transport.models import Booking, DriverProfile, RideRequest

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
                booking = Booking.query.filter_by(
                    ride_request_id=ride_request.id,
                    is_deleted=False,
                ).first()

        if booking is None or not booking.assigned_driver_id:
            return None
        driver_profile = db.session.get(DriverProfile, booking.assigned_driver_id)
        if driver_profile is None or bool(getattr(driver_profile, "is_deleted", False)):
            return None
        return int(driver_profile.user_id)

    @classmethod
    def _resolve_payee(cls, invoice: MarketplaceInvoice) -> Dict[str, Any]:
        """Best-effort resolution of the payee (driver/host/provider)."""
        # 1. Cash receipt directly records driver
        if invoice.cash_received_by_user_id:
            driver = cls._serialize_user(invoice.cash_received_by_user_id)
            driver["source"] = "cash_receipt"
            return driver

        # 2. Resolve the assigned Transport driver from either supported key.
        driver_user_id = cls._transport_assigned_driver_user_id(invoice)
        if driver_user_id is not None:
            driver = cls._serialize_user(driver_user_id)
            driver["source"] = "assigned_driver"
            return driver

        # 3. Accommodation/Events: service_reference = booking_id / registration_id
        #    (implement per module as needed)
        
        return {"resolved": False, "note": "Payee resolution requires module-specific lookup"}

    @classmethod
    def _method_details(cls, invoice: MarketplaceInvoice) -> Dict[str, Any]:
        """Method-specific extra fields."""
        method = invoice.payment_method
        base = {"method": method}
        
        if method == "cash":
            base.update({
                "collection_type": "offline",
                "collected_by": invoice.receipt_metadata.get("driver_code"),
                "collection_channel": invoice.receipt_metadata.get("collection_channel"),
                "confirmed_at": invoice.receipt_metadata.get("confirmed_at"),
            })
        elif method == "wallet":
            base.update({
                "collection_type": "digital",
                "escrow_account_id": str(cls._get_transport_escrow_account(invoice.currency).id),
                "requires_payout": True,  # separate driver payout flow
            })
        elif method.startswith("mobile_money_"):
            base.update({
                "collection_type": "digital",
                "provider": method.replace("mobile_money_", ""),
                "requires_callback_verification": True,
            })
        elif method in {"flutterwave", "paystack", "paypal"}:
            base.update({
                "collection_type": "digital",
                "gateway": method,
                "requires_webhook_verification": True,
            })
        return base

    @classmethod
    def _ledger_trail(cls, invoice: MarketplaceInvoice) -> Dict[str, Any]:
        """Full ledger trail for this payment."""
        from app.wallet.models.transaction import TransactionModel
        
        trail = {"entries": []}
        
        if invoice.transaction_id:
            txn = db.session.get(TransactionModel, invoice.transaction_id)
            if txn:
                trail["entries"].append({
                    "transaction_id": str(txn.id),
                    "type": txn.tx_type,
                    "status": txn.status,
                    "amount": str(txn.amount),
                    "currency": str(txn.currency),
                    "user_id": txn.user_id,
                    "recipient_user_id": txn.recipient_user_id,
                    "client_request_id": txn.client_request_id,
                    "completed_at": txn.completed_at.isoformat() if txn.completed_at else None,
                    "tx_metadata": txn.tx_metadata,
                })
        
        # Include refund transactions (negative allocations)
        for alloc in invoice.allocations:
            if alloc.amount < 0:
                txn = db.session.get(TransactionModel, alloc.transaction_id)
                if txn:
                    trail["entries"].append({
                        "transaction_id": str(txn.id),
                        "type": "refund",
                        "status": txn.status,
                        "amount": str(abs(alloc.amount)),
                        "currency": alloc.currency,
                        "user_id": txn.user_id,
                        "recipient_user_id": txn.recipient_user_id,
                        "client_request_id": txn.client_request_id,
                        "completed_at": txn.completed_at.isoformat() if txn.completed_at else None,
                        "tx_metadata": txn.tx_metadata,
                    })
        
        return trail

    @staticmethod
    def _certificate_checksum(invoice: MarketplaceInvoice) -> str:
        """Tamper-evident hash of the immutable payment facts."""
        import hashlib
        data = f"{invoice.id}|{invoice.service_code}|{invoice.service_reference}|{invoice.payer_user_id}|{invoice.amount}|{invoice.currency}|{invoice.payment_method}|{invoice.status}|{invoice.paid_at}"
        return hashlib.sha256(data.encode()).hexdigest()[:16]

    @classmethod
    def create_payment_attempt(
        cls,
        *,
        invoice_id: Any,
        amount: Any,
        currency: str,
        payment_method: str,
        provider_name: Optional[str] = None,
        provider_reference: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        commit: bool = True,
    ) -> MarketplacePaymentAttempt:
        """Create a new payment attempt record for an invoice."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        method = str(payment_method or "").strip().lower()

        if invoice.status in _SETTLED_STATES:
            raise MarketplaceInvoiceError(
                "invoice_already_settled",
                "This invoice is already settled.",
            )
        if normalized_currency != invoice.currency:
            raise MarketplaceInvoiceError(
                "currency_mismatch",
                "Payment amount currency must match invoice currency.",
            )
        if normalized_amount > invoice.outstanding_amount:
            raise MarketplaceInvoiceError(
                "amount_exceeds_outstanding",
                "Payment amount exceeds remaining balance.",
            )

        # Determine attempt number
        last_attempt = invoice.payment_attempts.order_by(
            MarketplacePaymentAttempt.attempt_number.desc()
        ).first()
        attempt_number = (last_attempt.attempt_number + 1) if last_attempt else 1

        attempt = MarketplacePaymentAttempt(
            invoice_id=invoice.id,
            attempt_number=attempt_number,
            amount=normalized_amount,
            currency=normalized_currency,
            payment_method=method,
            provider_name=provider_name,
            provider_reference=provider_reference,
            status="created",
            idempotency_key=idempotency_key,
        )
        db.session.add(attempt)
        db.session.flush()

        # Update invoice status to partially_paid if there are previous partial payments
        if invoice.status == "due" and invoice.outstanding_amount < invoice.amount:
            invoice.status = "partially_paid"
        elif invoice.status == "pending":
            # For pay_now/deposit, mark as due immediately
            if invoice.settlement_timing in {"pay_now", "deposit", "pay_on_arrival"}:
                invoice.status = "due"
                invoice.due_at = datetime.now(timezone.utc)

        if commit:
            db.session.commit()
        return attempt

    @classmethod
    def complete_payment_attempt(
        cls,
        *,
        attempt_id: Any,
        transaction_id: Any,
        provider_reference: Optional[str] = None,
        status: str = "succeeded",
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Mark a payment attempt as completed and create allocation."""
        try:
            parsed_attempt_id = uuid.UUID(str(attempt_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError("attempt_not_found", "Payment attempt not found") from exc

        attempt = MarketplacePaymentAttempt.query.filter_by(id=parsed_attempt_id).with_for_update().first()
        if attempt is None:
            raise MarketplaceInvoiceError("attempt_not_found", "Payment attempt not found")

        if attempt.status not in {"created", "pending", "requires_action"}:
            raise MarketplaceInvoiceError(
                "attempt_already_completed",
                "This payment attempt has already been completed.",
            )

        if status == "succeeded":
            # Verify the transaction exists and matches
            try:
                parsed_txn_id = uuid.UUID(str(transaction_id))
            except (ValueError, TypeError, AttributeError) as exc:
                raise MarketplaceInvoiceError("invalid_transaction", "Invalid transaction ID") from exc

            from app.wallet.models.transaction import TransactionModel
            transaction = TransactionModel.query.filter_by(id=parsed_txn_id).first()
            if transaction is None:
                raise MarketplaceInvoiceError("transaction_not_found", "Wallet transaction not found")
            if _status_value(transaction.status) != "completed":
                raise MarketplaceInvoiceError("transaction_not_completed", "Transaction is not completed")
            if Decimal(str(transaction.amount)).quantize(_MONEY_QUANTUM) != attempt.amount:
                raise MarketplaceInvoiceError("amount_mismatch", "Transaction amount does not match attempt amount")
            if str(transaction.currency).upper() != attempt.currency:
                raise MarketplaceInvoiceError("currency_mismatch", "Transaction currency does not match attempt currency")

            # Create allocation linking transaction to invoice
            allocation = MarketplaceAllocation(
                transaction_id=parsed_txn_id,
                invoice_id=attempt.invoice_id,
                amount=attempt.amount,
                currency=attempt.currency,
            )
            db.session.add(allocation)

            attempt.status = "succeeded"
            attempt.completed_at = datetime.now(timezone.utc)
            if provider_reference:
                attempt.provider_reference = provider_reference

            # Update invoice status based on allocations
            invoice = attempt.invoice
            paid_amount = sum(
                Decimal(str(a.amount)) for a in invoice.allocations
            ) + attempt.amount
            if paid_amount >= invoice.amount:
                invoice.status = "paid"
                invoice.paid_at = datetime.now(timezone.utc)
                invoice.transaction_id = parsed_txn_id
            else:
                invoice.status = "partially_paid"

        else:
            attempt.status = status
            attempt.error_code = error_code
            attempt.error_message = error_message
            attempt.completed_at = datetime.now(timezone.utc)
            if provider_reference:
                attempt.provider_reference = provider_reference

        if commit:
            db.session.commit()

        return {
            "attempt_id": str(attempt.id),
            "status": attempt.status,
            "invoice_status": attempt.invoice.status,
        }

    @classmethod
    def process_refund(
        cls,
        *,
        invoice_id: Any,
        amount: Any,
        currency: str,
        reason: str,
        initiated_by_user_id: int,
        original_transaction_id: Optional[Any] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Process a refund for a marketplace invoice."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)

        if invoice.status not in {"paid", "partially_paid", "cash_received"}:
            raise MarketplaceInvoiceError(
                "invoice_not_refundable",
                "This invoice cannot be refunded in its current state.",
            )
        if normalized_currency != invoice.currency:
            raise MarketplaceInvoiceError(
                "currency_mismatch",
                "Refund currency must match invoice currency.",
            )

        # Calculate eligible refund amount
        if invoice.status == "cash_received":
            # Cash refunds are handled differently - mark as partially_refunded
            eligible = invoice.amount
        else:
            eligible = invoice.outstanding_amount + sum(
                Decimal(str(a.amount)) for a in invoice.allocations
            )
        if normalized_amount > eligible:
            raise MarketplaceInvoiceError(
                "refund_exceeds_eligible",
                "Refund amount exceeds eligible amount.",
            )

        # For wallet payments, process through Wallet service
        if invoice.payment_method == "wallet" and invoice.status != "cash_received":
            from app.wallet.services.wallet_service import WalletService
            from app.wallet.exceptions import InsufficientBalanceError, WalletNotFoundError

            wallet_service = WalletService()
            # Refund goes back to payer's wallet
            payer_account = wallet_service.account_repo.get_by_user_id(
                invoice.payer_user_id, invoice.currency
            )
            if payer_account is None:
                raise MarketplaceInvoiceError(
                    "payer_wallet_missing",
                    "Payer Wallet account not found for refund.",
                )

            # Source is the escrow account
            escrow = cls._get_transport_escrow_account(invoice.currency)
            wallet_key = f"MARKETPLACE-REFUND-{invoice.id}-{uuid.uuid4().hex[:8]}"
            try:
                result = wallet_service.transfer(
                    from_account_id=str(escrow.id),
                    to_account_id=str(payer_account.id),
                    amount=normalized_amount,
                    currency=invoice.currency,
                    client_request_id=wallet_key,
                    note=f"Marketplace refund for {invoice.service_reference}",
                    metadata={
                        "marketplace_invoice_id": str(invoice.id),
                        "refund_reason": reason,
                        "original_transaction_id": str(original_transaction_id) if original_transaction_id else None,
                    },
                    system_initiated=True,
                )
            except InsufficientBalanceError as exc:
                raise MarketplaceInvoiceError(
                    "escrow_insufficient_funds",
                    "Escrow account has insufficient funds for refund.",
                ) from exc
            except WalletNotFoundError as exc:
                raise MarketplaceInvoiceError(
                    "escrow_missing",
                    "Escrow account not found for refund.",
                ) from exc
            except Exception as exc:
                logger.exception("Wallet refund failed for marketplace invoice %s", invoice.id)
                raise MarketplaceInvoiceError(
                    "refund_unavailable",
                    "Wallet could not process refund.",
                ) from exc

            if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
                raise MarketplaceInvoiceError("refund_unverified", "Wallet refund did not complete.")

            try:
                refund_txn_id = uuid.UUID(str(result["transaction_id"]))
            except (ValueError, TypeError, AttributeError) as exc:
                raise MarketplaceInvoiceError("refund_unverified", "Invalid refund transaction reference.") from exc

            # Create a negative allocation for the refund
            refund_allocation = MarketplaceAllocation(
                transaction_id=refund_txn_id,
                invoice_id=invoice.id,
                amount=-normalized_amount,
                currency=invoice.currency,
                allocation_metadata={"type": "refund", "reason": reason},
            )
            db.session.add(refund_allocation)

        # Update invoice status
        remaining_paid = sum(
            Decimal(str(a.amount)) for a in invoice.allocations if a.amount > 0
        ) - sum(
            abs(Decimal(str(a.amount))) for a in invoice.allocations if a.amount < 0
        )

        if remaining_paid <= Decimal("0"):
            invoice.status = "refunded"
            invoice.cancelled_at = datetime.now(timezone.utc)
        elif remaining_paid < invoice.amount:
            invoice.status = "partially_refunded"
        else:
            invoice.status = "paid"

        invoice.invoice_metadata = {
            **(invoice.invoice_metadata or {}),
            "last_refund": {
                "amount": str(normalized_amount),
                "reason": reason,
                "initiated_by": initiated_by_user_id,
                "at": datetime.now(timezone.utc).isoformat(),
            },
        }

        if commit:
            db.session.commit()

        return {
            "invoice_id": str(invoice.id),
            "status": invoice.status,
            "refunded_amount": str(normalized_amount),
        }

    @classmethod
    def update_invoice_status_from_allocations(cls, invoice: MarketplaceInvoice) -> None:
        """Recalculate invoice status based on current allocations."""
        paid = sum(Decimal(str(a.amount)) for a in invoice.allocations if a.amount > 0)
        refunded = sum(abs(Decimal(str(a.amount))) for a in invoice.allocations if a.amount < 0)
        net_paid = paid - refunded

        if net_paid <= Decimal("0"):
            if invoice.status in {"paid", "partially_paid", "partially_refunded"}:
                invoice.status = "refunded"
        elif net_paid >= invoice.amount:
            if invoice.status != "paid":
                invoice.status = "paid"
                if not invoice.paid_at:
                    invoice.paid_at = datetime.now(timezone.utc)
        else:
            if invoice.status in {"paid", "refunded"}:
                invoice.status = "partially_paid" if net_paid > 0 else "due"
            elif invoice.status == "due" and net_paid > 0:
                invoice.status = "partially_paid"
