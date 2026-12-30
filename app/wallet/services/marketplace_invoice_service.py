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
from app.wallet.services.marketplace_collection_registry import (
    MarketplaceCollectionIntegrationRegistry,
)
from app.wallet.models.marketplace_invoice import (
    MarketplaceInvoice,
    MarketplacePaymentAttempt,
    MarketplaceAllocation,
    MarketplaceInvoiceAuthorization,
    MarketplaceInvoiceRevision,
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
        if service_country_code and method_id != "wallet":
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
    def _get_service_escrow_account(service_code: str, currency: str):
        """Resolve an explicitly configured service escrow; never create one at checkout."""
        from app.wallet.models.ledger import AccountModel, AccountType

        code = str(service_code or "").strip().lower()
        supported_services = {"transport", "accommodation", "events", "tourism"}
        if code not in supported_services:
            raise MarketplaceInvoiceError(
                "service_escrow_unsupported",
                "Wallet marketplace settlement is not configured for this service.",
            )

        normalized_currency = _currency(currency)
        account = AccountModel.query.filter(
            AccountModel.platform_account.is_(True),
            AccountModel.owner_type == "platform",
            AccountModel.account_type == AccountType.ESCROW.value,
            AccountModel.currency == normalized_currency,
            AccountModel.status == "active",
            AccountModel.is_frozen.is_(False),
            AccountModel.extra_data.contains({"service_type": code}),
        ).first()
        if account is None:
            raise MarketplaceInvoiceError(
                "service_escrow_unavailable",
                f"Wallet {code} escrow is not configured for {normalized_currency}. Payment remains pending.",
            )
        return account

    @staticmethod
    def _get_transport_escrow_account(currency: str):
        """Backward-compatible Transport escrow resolver."""
        return MarketplaceInvoiceService._get_service_escrow_account(
            "transport", currency
        )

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
        service_code: str = "transport",
    ) -> List[Dict[str, Any]]:
        """List only methods Wallet can actually settle for these invoice terms.

        Payer country is carried as context for future provider eligibility;
        it is intentionally not inferred from nationality. At present only
        Wallet balance and cash have implemented marketplace settlement paths.
        """
        try:
            normalized_currency = _currency(currency)
            timing = str(settlement_timing or "").strip().lower()
            service = str(service_code or "transport").strip().lower()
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
                adapter = MarketplaceCollectionIntegrationRegistry.get(method_id)
                if method_id not in {"wallet", "cash"} and adapter is None:
                    # A flag alone is not an integration. Wallet must register
                    # a tested collection adapter before a provider is discoverable.
                    continue
                if adapter is not None:
                    try:
                        if adapter.is_available(
                            payer_user_id=payer_user_id,
                            currency=normalized_currency,
                            amount=quote_amount,
                            settlement_timing=timing,
                            service_country_code=service_country_code,
                            payer_country_code=payer_country_code,
                            service_code=service,
                        ) is not True:
                            continue
                    except Exception:
                        logger.exception(
                            "Marketplace integration eligibility failed for %s",
                            method_id,
                        )
                        continue
                if not config.marketplace_collection_implemented:
                    continue
                if method_id == "cash" and service != "transport":
                    # Current cash receipt confirmation is driver/Transport
                    # specific; do not advertise it to other marketplace services.
                    continue
                if not config.supports_currency(normalized_currency):
                    continue
                if timing not in {
                    str(item).strip().lower()
                    for item in (config.allowed_timings or [])
                }:
                    continue
                if (
                    service_country_code
                    and method_id != "wallet"
                    and str(config.country_code or "").upper() != str(service_country_code).upper()
                ):
                    continue
                if quote_amount is not None:
                    minimum = Decimal(str(config.min_amount or 0))
                    maximum = Decimal(str(config.max_amount)) if config.max_amount is not None else None
                    if quote_amount < minimum or (maximum is not None and quote_amount > maximum):
                        continue
                if method_id == "wallet":
                    if not cls._wallet_account_available(
                        payer_user_id, normalized_currency
                    ):
                        continue
                    try:
                        cls._get_service_escrow_account(service, normalized_currency)
                    except MarketplaceInvoiceError:
                        continue
                requires_fare_authorization = timing == "pay_on_completion"
                requires_transaction_pin = (
                    method_id == "wallet"
                    and timing in {"pay_now", "deposit", "pay_on_arrival"}
                ) or (
                    requires_fare_authorization and method_id != "cash"
                )
                transaction_pin_configured = (
                    cls._wallet_requires_transaction_pin(payer_user_id)
                    if method_id != "cash"
                    else None
                )
                category = (
                    "offline" if method_id == "cash"
                    else "digital" if method_id == "wallet"
                    else str(config.method_type or "digital").strip().lower()
                )
                if method_id == "cash" and requires_fare_authorization:
                    description = (
                        "Explicitly confirm the maximum cash fare with the rider. "
                        "The driver cannot raise it above that amount without renewed consent."
                    )
                elif requires_fare_authorization:
                    description = (
                        "Authorize a visible maximum fare with your Wallet transaction PIN. "
                        "The payment is collected only after the trip; no funds are reserved now. "
                        "A fare above the maximum requires renewed consent."
                        if transaction_pin_configured
                        else "Set a Wallet transaction PIN, then authorize a visible maximum fare. "
                             "The payment is collected only after the trip; no funds are reserved now."
                    )
                elif method_id == "wallet":
                    description = (
                        (
                            "Set up your Wallet transaction PIN before continuing. "
                            if not transaction_pin_configured
                            else "Wallet will request your transaction PIN. "
                        )
                        + f"Pay from your {normalized_currency} Wallet balance."
                    )
                    description += " No automatic currency conversion is performed."
                elif method_id == "cash":
                    description = f"Pay the driver in cash in {normalized_currency}."
                else:
                    description = str(
                        getattr(config, "description", None)
                        or f"Pay through Wallet's registered {config.provider_name} integration in {normalized_currency}."
                    )
                available.append({
                    "code": method_id,
                    "label": config.display_name,
                    "default": method_id == "cash",
                    "category": category,
                    "gateway": config.provider_name if config.provider_name != "afcon360" else None,
                    "description": description,
                    "requires_transaction_pin": requires_transaction_pin,
                    "transaction_pin_configured": transaction_pin_configured,
                    "requires_fare_authorization": requires_fare_authorization,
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

    @classmethod
    def cancel_unpaid_invoice(
        cls,
        invoice_id: Any,
        *,
        reason: str,
        initiated_by_user_id: Optional[int] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Cancel an unpaid obligation without moving or compensating money.

        This is a Wallet-owned lifecycle transition for service-authorized
        expiry/cancellation. It refuses to cancel paid, allocated, partially
        collected or actively-processing invoices.
        """
        invoice = cls.get_invoice(invoice_id, for_update=True)
        status = str(invoice.status or "").strip().lower()
        if status in {"cancelled", "failed", "refunded"}:
            return {
                "invoice_id": str(invoice.id),
                "status": status,
                "already_processed": True,
            }
        if status not in {"pending", "due"}:
            raise MarketplaceInvoiceError(
                "invoice_not_cancellable",
                "This Wallet invoice has a collection or settlement state that cannot be cancelled as unpaid.",
            )

        total = _money(invoice.amount)
        outstanding = Decimal(str(invoice.outstanding_amount or 0)).quantize(_MONEY_QUANTUM)
        if outstanding < total:
            raise MarketplaceInvoiceError(
                "invoice_funds_already_collected",
                "Wallet cannot cancel an invoice after funds have been allocated.",
            )

        active_attempt = MarketplacePaymentAttempt.query.filter(
            MarketplacePaymentAttempt.invoice_id == invoice.id,
            MarketplacePaymentAttempt.status.in_(
                ("created", "pending", "requires_action")
            ),
        ).with_for_update().first()
        if active_attempt is not None:
            raise MarketplaceInvoiceError(
                "invoice_attempt_in_progress",
                "Wallet cannot cancel this invoice while a payment attempt is still active.",
            )

        # A succeeded attempt should have its canonical transaction allocation
        # committed in the same transaction. If that invariant is ever broken,
        # fail closed rather than cancel an invoice whose money trail needs
        # reconciliation.
        succeeded_attempt = MarketplacePaymentAttempt.query.filter(
            MarketplacePaymentAttempt.invoice_id == invoice.id,
            MarketplacePaymentAttempt.status == "succeeded",
        ).with_for_update().first()
        if succeeded_attempt is not None:
            raise MarketplaceInvoiceError(
                "invoice_funds_already_collected",
                "Wallet has a successful payment attempt that requires reconciliation before invoice expiry.",
            )

        now = datetime.now(timezone.utc)
        invoice.status = "cancelled"
        invoice.cancelled_at = now
        receipt_metadata = (
            dict(invoice.receipt_metadata)
            if isinstance(invoice.receipt_metadata, dict)
            else {}
        )
        receipt_metadata["cancellation"] = {
            "reason": str(reason or "cancelled by service")[:255],
            "initiated_by_user_id": (
                int(initiated_by_user_id)
                if initiated_by_user_id is not None
                else None
            ),
            "cancelled_at": now.isoformat(),
        }
        invoice.receipt_metadata = receipt_metadata
        db.session.flush()
        if commit:
            db.session.commit()
        return {
            "invoice_id": str(invoice.id),
            "status": "cancelled",
            "already_processed": False,
        }

    @classmethod
    def get_service_financial_outcome(
        cls,
        *,
        service_code: str,
        service_reference: str,
        invoice_id: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Return the financial facts a marketplace service needs for fulfilment.

        This deliberately omits payment methods, providers, PIN details, wallet
        account identifiers and transaction internals. The service remains the
        authority for its own fulfilment/entitlement policy.
        """
        code = str(service_code or "").strip().lower()
        reference = str(service_reference or "").strip()
        if not code or not reference:
            raise MarketplaceInvoiceError(
                "invalid_service_reference",
                "A service code and reference are required.",
            )

        if invoice_id is not None:
            invoice = cls.get_invoice(invoice_id, for_update=False)
            if (
                invoice.service_code != code
                or invoice.service_reference != reference
            ):
                raise MarketplaceInvoiceError(
                    "invoice_not_found",
                    "Wallet invoice not found for this service reference.",
                )
        else:
            invoice = cls.find_invoice(code, reference)
            if invoice is None:
                raise MarketplaceInvoiceError(
                    "invoice_not_found",
                    "Wallet invoice not found for this service reference.",
                )

        # Revalidate the returned row even when the repository lookup is
        # expected to scope by service. This keeps the service boundary fail
        # closed if a future query/refactor or test double returns a foreign
        # marketplace invoice.
        if (
            str(invoice.service_code or "").strip().lower() != code
            or str(invoice.service_reference or "").strip() != reference
        ):
            raise MarketplaceInvoiceError(
                "invoice_not_found",
                "Wallet invoice not found for this service reference.",
            )

        allocations = (
            invoice.allocations.all()
            if hasattr(invoice.allocations, "all")
            else list(invoice.allocations)
        )
        amount_collected = Decimal("0")
        amount_refunded = Decimal("0")
        for allocation in allocations:
            allocated_amount = Decimal(str(allocation.amount or 0))
            allocation_metadata = (
                allocation.allocation_metadata
                if isinstance(allocation.allocation_metadata, dict)
                else {}
            )
            if allocation_metadata.get("type") == "refund":
                amount_refunded += allocated_amount
            else:
                amount_collected += allocated_amount

        if not allocations and invoice.transaction_id:
            # Older Transport invoices may have a canonical transaction/status
            # but predate marketplace allocation rows. Preserve their payment
            # outcome without changing the ledger source of truth.
            from app.wallet.models.transaction import TransactionModel

            legacy_transaction = db.session.get(
                TransactionModel, invoice.transaction_id
            )
            if (
                legacy_transaction is not None
                and _status_value(legacy_transaction.status) == "completed"
                and str(legacy_transaction.currency).upper() == str(invoice.currency).upper()
            ):
                amount_collected = min(
                    Decimal(str(legacy_transaction.amount)),
                    Decimal(str(invoice.amount)),
                )

        if invoice.status == "cash_received":
            amount_collected = Decimal(str(invoice.amount))
        net_collected = max(amount_collected - amount_refunded, Decimal("0"))
        outstanding = max(
            Decimal(str(invoice.amount)) - net_collected,
            Decimal("0"),
        )
        outcome = {
            "invoice_id": str(invoice.id),
            "service_code": code,
            "service_reference": reference,
            "status": str(invoice.status),
            "currency": str(invoice.currency),
            "invoice_amount": str(invoice.amount),
            "amount_collected": str(amount_collected),
            "amount_refunded": str(amount_refunded),
            "net_collected_amount": str(net_collected),
            "outstanding_amount": str(outstanding),
            "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else None,
        }
        if code == "transport" and invoice.status == "cash_received":
            receipt = (
                invoice.receipt_metadata
                if isinstance(invoice.receipt_metadata, dict) else {}
            )
            if receipt.get("collection_channel") == "direct_cash_to_driver":
                receipt_number = receipt.get("receipt_number")
                if not receipt_number:
                    receipt_number = "TRC-" + uuid.UUID(str(invoice.id)).hex.upper()
                cash_received_at = getattr(invoice, "cash_received_at", None)
                confirmed_at = (
                    receipt.get("confirmed_at")
                    or (cash_received_at.isoformat() if cash_received_at else None)
                )
                outcome["cash_receipt"] = {
                    "receipt_type": receipt.get("receipt_type") or "transport_driver_cash_receipt",
                    "receipt_number": str(receipt_number),
                    "receipt_issued_at": receipt.get("receipt_issued_at") or confirmed_at,
                    "booking_reference": reference,
                    "amount": str(invoice.amount),
                    "currency": str(invoice.currency),
                    "driver_code": receipt.get("driver_code"),
                    "confirmed_at": confirmed_at,
                    "collection_channel": "direct_cash_to_driver",
                    "collected_by": "driver",
                    "paid_to": "driver",
                }
        return outcome

    @staticmethod
    def _immutable_terms_match(
        invoice: MarketplaceInvoice,
        *,
        service_code: str,
        service_reference: str,
        payer_user_id: int,
        amount: Decimal,
        currency: str,
        payment_method: Optional[str],
        settlement_timing: str,
        service_country_code: Optional[str],
        payer_country_code: Optional[str],
    ) -> bool:
        return (
            invoice.service_code == service_code
            and invoice.service_reference == service_reference
            and int(invoice.payer_user_id) == int(payer_user_id)
            and Decimal(str(getattr(invoice, "quoted_amount", None) or invoice.amount)).quantize(_MONEY_QUANTUM) == amount
            and str(invoice.currency).upper() == currency
            and (
                payment_method is None
                or str(invoice.payment_method).lower() == payment_method
            )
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
        payment_method: Optional[str] = None,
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
        method = str(payment_method or "").strip().lower() or None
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

        if (
            method is not None
            and method not in {"wallet", "cash"}
            and not MarketplaceCollectionIntegrationRegistry.is_registered(method)
        ):
            raise MarketplaceInvoiceError(
                "method_not_integrated",
                "Wallet has no registered marketplace collection integration for this method.",
            )
        if method == "cash" and code != "transport":
            raise MarketplaceInvoiceError(
                "method_unavailable",
                "Direct cash receipt is not yet configured for this marketplace service.",
            )

        if method is not None:
            cls._method_config(
                method,
                currency=normalized_currency,
                amount=normalized_amount,
                settlement_timing=timing,
                service_country_code=service_country,
            )
            if method not in {"wallet", "cash"}:
                adapter = MarketplaceCollectionIntegrationRegistry.get(method)
                if adapter is None:
                    raise MarketplaceInvoiceError(
                        "method_not_integrated",
                        "Wallet has no registered marketplace collection integration for this method.",
                    )
                try:
                    available = adapter.is_available(
                        payer_user_id=int(payer_user_id),
                        currency=normalized_currency,
                        amount=normalized_amount,
                        settlement_timing=timing,
                        service_country_code=service_country,
                        payer_country_code=payer_country,
                        service_code=code,
                    )
                except Exception as exc:
                    logger.exception(
                        "Wallet integration eligibility failed during invoice creation for %s",
                        method,
                    )
                    raise MarketplaceInvoiceError(
                        "method_unavailable",
                        "Wallet could not verify this payment method for the invoice.",
                    ) from exc
                if available is not True:
                    raise MarketplaceInvoiceError(
                        "method_unavailable",
                        "This Wallet integration is not available for the invoice context.",
                    )
            if method == "wallet" and not cls._wallet_account_available(
                payer_user_id, normalized_currency
            ):
                raise MarketplaceInvoiceError(
                    "wallet_account_missing",
                    "A Wallet account in the quoted currency is required for this payment method.",
                )
        now = datetime.now(timezone.utc)
        invoice_id = uuid.uuid4()
        insert_stmt = pg_insert(MarketplaceInvoice).values(
            id=invoice_id,
            idempotency_key=key,
            service_code=code,
            service_reference=reference,
            payer_user_id=int(payer_user_id),
            quoted_amount=normalized_amount,
            amount=normalized_amount,
            currency=normalized_currency,
            payment_method=method or "unselected",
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
    def authorize_fare_amount(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        maximum_amount: Any,
        currency: str,
        idempotency_key: str,
        transaction_pin: Optional[str] = None,
        consent_confirmed: bool = False,
        pricing_policy_version: Optional[str] = None,
        pricing_policy_digest: Optional[str] = None,
        authorization_metadata: Optional[Dict[str, Any]] = None,
        ttl_seconds: int = 86400,
        commit: bool = True,
    ) -> MarketplaceInvoiceAuthorization:
        """Record rider-approved maximum fare without reserving or moving funds."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        key = str(idempotency_key or "").strip()
        if not key or len(key) > 255:
            raise MarketplaceInvoiceError(
                "invalid_idempotency_key", "Fare authorization idempotency key is invalid"
            )
        if int(invoice.payer_user_id) != int(payer_user_id):
            raise MarketplaceInvoiceError(
                "access_denied", "Only the invoice payer may authorize its fare"
            )
        if invoice.status not in {"pending", "due"}:
            raise MarketplaceInvoiceError(
                "invoice_not_authorizable", "This invoice can no longer receive a fare authorization"
            )

        normalized_currency = _currency(currency)
        maximum = _money(maximum_amount)
        if normalized_currency != str(invoice.currency).upper():
            raise MarketplaceInvoiceError(
                "currency_mismatch", "Fare authorization currency must match the Wallet invoice"
            )
        quoted = Decimal(str(getattr(invoice, "quoted_amount", None) or invoice.amount)).quantize(
            _MONEY_QUANTUM
        )
        current = Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM)
        if maximum < max(quoted, current):
            raise MarketplaceInvoiceError(
                "authorization_below_quote",
                "The authorized maximum cannot be lower than the confirmed fare",
            )

        existing = MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id, idempotency_key=key
        ).first()
        method = "explicit_consent" if str(invoice.payment_method).lower() == "cash" else "transaction_pin"
        if existing is not None:
            if (
                Decimal(str(existing.max_amount)).quantize(_MONEY_QUANTUM) != maximum
                or str(existing.currency).upper() != normalized_currency
                or existing.authorization_method != method
            ):
                raise MarketplaceInvoiceError(
                    "authorization_idempotency_conflict",
                    "This fare authorization key was already used with different terms",
                )
            return existing

        # Reject a replacement authorization before asking the rider to
        # re-enter or process a transaction PIN when a provider collection is
        # already unresolved. The invoice row lock above serializes this check
        # with attempt creation, so a second consent cannot race a live charge.
        unresolved_attempt = MarketplacePaymentAttempt.query.filter(
            MarketplacePaymentAttempt.invoice_id == invoice.id,
            MarketplacePaymentAttempt.status.in_(("created", "pending", "requires_action")),
        ).with_for_update().first()
        if unresolved_attempt is not None:
            raise MarketplaceInvoiceError(
                "payment_attempt_in_progress",
                "The rider cannot replace fare authorization while a payment attempt is unresolved.",
            )

        if method == "transaction_pin":
            if not isinstance(transaction_pin, str) or not transaction_pin.isdigit() or len(transaction_pin) not in (4, 5, 6):
                raise MarketplaceInvoiceError(
                    "transaction_pin_required", "Enter your Wallet transaction PIN to authorize this fare"
                )
            from app.identity.models.user import User

            # User has joined-eager relationships to optional organisation,
            # role and verification rows. Lock only the payer row; otherwise
            # PostgreSQL rejects FOR UPDATE against the nullable side of
            # those outer joins.
            from sqlalchemy.orm import lazyload

            payer = (
                User.query.options(lazyload("*"))
                .filter_by(id=int(payer_user_id))
                .with_for_update(of=User)
                .first()
            )
            if payer is None:
                raise MarketplaceInvoiceError("payer_not_found", "The invoice payer could not be verified")
            if not payer.transaction_pin_hash:
                raise MarketplaceInvoiceError(
                    "transaction_pin_not_set",
                    "Set up a Wallet transaction PIN before authorizing the maximum fare.",
                )
            if not payer.verify_transaction_pin(transaction_pin, session=db.session):
                # Persist failed-attempt counters and lockout state. Never store or log the PIN.
                db.session.commit()
                raise MarketplaceInvoiceError(
                    "transaction_pin_invalid",
                    "Wallet could not verify the transaction PIN. No fare authorization was created",
                )
        elif consent_confirmed is not True:
            raise MarketplaceInvoiceError(
                "rider_consent_required",
                "The rider must explicitly confirm the maximum cash fare",
            )

        try:
            ttl = int(ttl_seconds)
        except (TypeError, ValueError):
            ttl = 86400
        ttl = min(max(ttl, 300), 172800)
        now = datetime.now(timezone.utc)

        active = MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id, status="active"
        ).with_for_update().first()
        if active is not None:
            if active.expires_at <= now:
                active.status = "expired"
            else:
                active.status = "revoked"
                active.revoked_at = now
            db.session.add(active)

        digest = str(pricing_policy_digest or "").strip().lower() or None
        if digest is not None and not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise MarketplaceInvoiceError(
                "pricing_policy_invalid", "Fare pricing policy digest is invalid"
            )
        policy_version = str(pricing_policy_version or "").strip()[:64] or None
        authorization = MarketplaceInvoiceAuthorization(
            invoice_id=invoice.id,
            payer_user_id=int(payer_user_id),
            max_amount=maximum,
            currency=normalized_currency,
            authorization_method=method,
            status="active",
            idempotency_key=key,
            pricing_policy_version=policy_version,
            pricing_policy_digest=digest,
            authorization_metadata=dict(authorization_metadata or {}),
            authorized_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        db.session.add(authorization)
        db.session.flush()
        from app.wallet.models.audit import AuditLogModel
        db.session.add(AuditLogModel(
            actor_id=int(payer_user_id),
            action="marketplace_fare_authorized",
            description="Rider authorized a bounded maximum fare for a marketplace invoice.",
            before_state={"invoice_id": str(invoice.id), "status": invoice.status},
            after_state={
                "invoice_id": str(invoice.id),
                "authorization_id": str(authorization.id),
                "max_amount": str(maximum),
                "currency": normalized_currency,
                "expires_at": authorization.expires_at.isoformat(),
                "authorization_method": method,
                "funds_reserved": False,
            },
            request_id=key[:100],
        ))
        if commit:
            db.session.commit()
        return authorization

    @classmethod
    def revise_invoice_amount(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        amount: Any,
        currency: str,
        reason_code: str,
        idempotency_key: str,
        revision_metadata: Optional[Dict[str, Any]] = None,
        commit: bool = True,
    ) -> Optional[MarketplaceInvoiceRevision]:
        """Apply one authorized fare change, preserving an append-only audit trail."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        key = str(idempotency_key or "").strip()
        reason = str(reason_code or "").strip().lower()
        allowed_reasons = {
            "fare_variance",
            "destination_change",
            "additional_stop",
            "toll",
            "parking",
            "promotion",
            "emergency_reroute",
            "safety_detour",
            "fare_correction",
        }
        if not key or len(key) > 255:
            raise MarketplaceInvoiceError(
                "invalid_idempotency_key", "Fare revision idempotency key is invalid"
            )
        if reason not in allowed_reasons:
            raise MarketplaceInvoiceError(
                "fare_revision_reason_invalid", "The fare revision reason is not supported"
            )
        if int(invoice.payer_user_id) != int(payer_user_id):
            raise MarketplaceInvoiceError(
                "access_denied", "The fare revision payer does not match the invoice"
            )
        if normalized_currency != str(invoice.currency).upper():
            raise MarketplaceInvoiceError(
                "currency_mismatch", "Fare revision currency must match the Wallet invoice"
            )

        replay = MarketplaceInvoiceRevision.query.filter_by(
            invoice_id=invoice.id, idempotency_key=key
        ).first()
        if replay is not None:
            if (
                Decimal(str(replay.revised_amount)).quantize(_MONEY_QUANTUM) != normalized_amount
                or replay.reason_code != reason
            ):
                raise MarketplaceInvoiceError(
                    "revision_idempotency_conflict",
                    "This fare revision key was already used with different terms",
                )
            return replay

        current = Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM)
        if current == normalized_amount:
            return None
        if invoice.status not in {"pending", "due"}:
            raise MarketplaceInvoiceError(
                "invoice_not_revisable", "A settled or cancelled invoice cannot be repriced"
            )
        if invoice.transaction_id is not None:
            raise MarketplaceInvoiceError(
                "invoice_collection_started", "A Wallet transaction already exists for this invoice"
            )

        active_attempt = MarketplacePaymentAttempt.query.filter(
            MarketplacePaymentAttempt.invoice_id == invoice.id,
            MarketplacePaymentAttempt.status.in_(("created", "pending", "requires_action")),
        ).with_for_update().first()
        if active_attempt is not None:
            raise MarketplaceInvoiceError(
                "payment_attempt_in_progress",
                "The invoice cannot change while a payment attempt is unresolved",
            )
        existing_allocation = MarketplaceAllocation.query.filter_by(
            invoice_id=invoice.id
        ).first()
        if existing_allocation is not None:
            raise MarketplaceInvoiceError(
                "invoice_collection_started",
                "An invoice with payment allocations cannot be repriced",
            )

        quoted_amount = Decimal(
            str(getattr(invoice, "quoted_amount", None) or invoice.amount)
        ).quantize(_MONEY_QUANTUM)
        authorization = None
        if normalized_amount > current and normalized_amount > quoted_amount:
            authorization = cls._require_active_fare_authorization(
                invoice,
                normalized_amount,
                required_method=(
                    "explicit_consent"
                    if str(invoice.payment_method).lower() == "cash"
                    else "transaction_pin"
                ),
                commit_expiry=commit,
            )
        now = datetime.now(timezone.utc)
        latest_number = db.session.query(
            func.max(MarketplaceInvoiceRevision.revision_number)
        ).filter(
            MarketplaceInvoiceRevision.invoice_id == invoice.id
        ).scalar() or 0
        revision = MarketplaceInvoiceRevision(
            invoice_id=invoice.id,
            authorization_id=authorization.id if authorization is not None else None,
            revision_number=int(latest_number) + 1,
            previous_amount=current,
            revised_amount=normalized_amount,
            currency=normalized_currency,
            reason_code=reason,
            idempotency_key=key,
            revision_metadata=dict(revision_metadata or {}),
            created_at=now,
        )
        # Insert the append-only audit row first. The database trigger on
        # invoice.amount then requires this exact previous/revised pair in
        # the same transaction before accepting the obligation change.
        db.session.add(revision)
        db.session.flush()
        invoice.amount = normalized_amount
        invoice.updated_at = now
        db.session.add(invoice)
        db.session.flush()
        from app.wallet.models.audit import AuditLogModel
        db.session.add(AuditLogModel(
            actor_id=int(payer_user_id),
            action="marketplace_fare_revised",
            description="Wallet applied a fare revision within the rider's active authorization.",
            before_state={
                "invoice_id": str(invoice.id),
                "amount": str(current),
                "currency": normalized_currency,
            },
            after_state={
                "invoice_id": str(invoice.id),
                "revision_id": str(revision.id),
                "amount": str(normalized_amount),
                "currency": normalized_currency,
                "reason_code": reason,
                "authorization_id": (
                    str(authorization.id) if authorization is not None else None
                ),
            },
            request_id=key[:100],
        ))
        if commit:
            db.session.commit()
        return revision

    @classmethod
    def _require_active_fare_authorization(
        cls,
        invoice: MarketplaceInvoice,
        amount: Any,
        *,
        required_method: Optional[str] = None,
        commit_expiry: bool = True,
    ) -> MarketplaceInvoiceAuthorization:
        """Require current payer consent before deferred digital collection."""
        normalized_amount = _money(amount)
        authorization = MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice.id,
            payer_user_id=int(invoice.payer_user_id),
            status="active",
        ).with_for_update().first()
        if authorization is None:
            raise MarketplaceInvoiceError(
                "fare_authorization_required",
                "The rider must authorize a maximum fare in Wallet before deferred collection.",
            )
        if authorization.expires_at <= datetime.now(timezone.utc):
            authorization.status = "expired"
            db.session.add(authorization)
            if commit_expiry:
                db.session.commit()
            else:
                db.session.flush()
            raise MarketplaceInvoiceError(
                "fare_authorization_expired",
                "The rider's fare authorization expired. Ask them to authorize again.",
            )
        if str(authorization.currency).upper() != str(invoice.currency).upper():
            raise MarketplaceInvoiceError(
                "authorization_currency_mismatch",
                "The rider's authorization currency does not match the Wallet invoice.",
            )
        if normalized_amount > Decimal(str(authorization.max_amount)).quantize(
            _MONEY_QUANTUM
        ):
            raise MarketplaceInvoiceError(
                "authorization_limit_exceeded",
                "The invoice amount exceeds the rider-approved maximum.",
            )
        if (
            required_method is not None
            and authorization.authorization_method != required_method
        ):
            raise MarketplaceInvoiceError(
                "authorization_method_mismatch",
                "The rider authorization method does not match the selected payment method.",
            )
        return authorization

    @classmethod
    def require_fare_authorization(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        amount: Any,
        required_method: str,
    ) -> MarketplaceInvoiceAuthorization:
        """Public cross-module guard for trip start and deferred collection."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        if int(invoice.payer_user_id) != int(payer_user_id):
            raise MarketplaceInvoiceError(
                "access_denied",
                "The requested fare authorization does not belong to this rider.",
            )
        return cls._require_active_fare_authorization(
            invoice,
            amount,
            required_method=required_method,
        )

    @classmethod
    def _authorization_for_attempt(
        cls,
        invoice: MarketplaceInvoice,
        attempt: MarketplacePaymentAttempt,
        *,
        required_method: str = "transaction_pin",
    ) -> MarketplaceInvoiceAuthorization:
        """Resolve consent under which this already-created attempt was initiated.

        A provider callback may arrive after the consent TTL. It remains valid
        only when the attempt itself was created within the authorization window.
        This permits reconciliation without permitting a new post-expiry charge.
        """
        metadata = (
            attempt.attempt_metadata
            if isinstance(attempt.attempt_metadata, dict)
            else {}
        )
        raw_id = metadata.get("fare_authorization_id")
        try:
            authorization_id = uuid.UUID(str(raw_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError(
                "authorization_attempt_mismatch",
                "The payment attempt has no valid rider fare authorization.",
            ) from exc
        authorization = MarketplaceInvoiceAuthorization.query.filter_by(
            id=authorization_id,
            invoice_id=invoice.id,
            payer_user_id=int(invoice.payer_user_id),
        ).first()
        if authorization is None:
            raise MarketplaceInvoiceError(
                "authorization_attempt_mismatch",
                "The payment attempt is not linked to this invoice payer's authorization.",
            )
        attempt_created = attempt.created_at
        if attempt_created.tzinfo is None or attempt_created.utcoffset() is None:
            attempt_created = attempt_created.replace(tzinfo=timezone.utc)
        authorized_at = authorization.authorized_at
        if authorized_at.tzinfo is None or authorized_at.utcoffset() is None:
            authorized_at = authorized_at.replace(tzinfo=timezone.utc)
        expires_at = authorization.expires_at
        if expires_at.tzinfo is None or expires_at.utcoffset() is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        revoked_at = authorization.revoked_at
        if revoked_at is not None and (
            revoked_at.tzinfo is None or revoked_at.utcoffset() is None
        ):
            revoked_at = revoked_at.replace(tzinfo=timezone.utc)
        if (
            authorization.authorization_method != required_method
            or str(authorization.currency).upper() != str(invoice.currency).upper()
            or Decimal(str(authorization.max_amount)).quantize(_MONEY_QUANTUM)
                < Decimal(str(attempt.amount)).quantize(_MONEY_QUANTUM)
            or attempt_created < authorized_at
            or attempt_created > expires_at
            or (revoked_at is not None and revoked_at <= attempt_created)
        ):
            raise MarketplaceInvoiceError(
                "authorization_attempt_mismatch",
                "The payment attempt was not initiated within the rider-authorized amount and validity window.",
            )
        return authorization

    @classmethod
    def _consume_active_fare_authorization(cls, invoice_id: Any) -> None:
        authorization = MarketplaceInvoiceAuthorization.query.filter_by(
            invoice_id=invoice_id, status="active"
        ).with_for_update().first()
        if authorization is not None:
            authorization.status = "consumed"
            authorization.consumed_at = datetime.now(timezone.utc)
            db.session.add(authorization)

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
        fare_revision_reason: str = "fare_variance",
        fare_revision_idempotency_key: Optional[str] = None,
        revision_metadata: Optional[Dict[str, Any]] = None,
        commit: bool = True,
    ) -> MarketplaceInvoice:
        """Record completion, applying only a rider-authorized fare revision."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        if (
            invoice.service_code != str(service_code or "").strip().lower()
            or invoice.service_reference != str(service_reference or "").strip()
            or int(invoice.payer_user_id) != int(payer_user_id)
            or str(invoice.currency).upper() != normalized_currency
        ):
            raise MarketplaceInvoiceError(
                "invoice_context_mismatch",
                "The settlement details do not match the confirmed Wallet invoice.",
            )
        current_amount = Decimal(str(invoice.amount)).quantize(_MONEY_QUANTUM)
        if current_amount != normalized_amount:
            reason = str(fare_revision_reason or "fare_variance").strip().lower()
            revision_key = str(fare_revision_idempotency_key or "").strip()
            if not revision_key:
                revision_key = (
                    f"fare-completion:{invoice.id}:{reason}:{format(normalized_amount, '.2f')}"
                )
            cls.revise_invoice_amount(
                invoice_id=invoice.id,
                payer_user_id=payer_user_id,
                amount=normalized_amount,
                currency=normalized_currency,
                reason_code=reason,
                idempotency_key=revision_key,
                revision_metadata=revision_metadata,
                commit=False,
            )
            invoice = cls.get_invoice(invoice.id, for_update=True)
        cls._validate_context(
            invoice,
            service_code=service_code,
            service_reference=service_reference,
            payer_user_id=payer_user_id,
            amount=normalized_amount,
            currency=normalized_currency,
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
        """Settle a completed service through its Wallet-owned method adapter.

        External adapters must verify provider outcomes and finalize through
        Wallet's canonical payment-attempt/transaction/allocation path. A
        configuration flag without a registered adapter is never sufficient.
        """
        invoice = cls.mark_due_after_completion(
            invoice_id=invoice_id,
            payer_user_id=payer_user_id,
            service_code=service_code,
            service_reference=service_reference,
            amount=amount,
            currency=currency,
            fare_revision_reason="fare_variance",
            fare_revision_idempotency_key=(
                f"fare-completion:{invoice_id}:{request_id or 'completion'}:"
                f"{format(_money(amount), '.2f')}"
            ),
            revision_metadata={"request_id": request_id} if request_id else {},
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
        if invoice.payment_method != "wallet":
            adapter = MarketplaceCollectionIntegrationRegistry.get(invoice.payment_method)
            if adapter is None:
                raise MarketplaceInvoiceError(
                    "method_not_integrated",
                    f"Wallet has no registered marketplace collection integration for {invoice.payment_method}.",
                )
            config = cls._method_config(
                invoice.payment_method,
                currency=invoice.currency,
                amount=invoice.outstanding_amount,
                settlement_timing=invoice.settlement_timing,
                service_country_code=invoice.service_country_code,
            )
            attempt_key = (
                f"marketplace-collection:{invoice.id}:"
                f"{format(invoice.outstanding_amount, '.2f')}:"
                f"{invoice.currency}:{invoice.payment_method}:completion-v1"
            )[:255]
            existing_attempt = MarketplacePaymentAttempt.query.filter_by(
                invoice_id=invoice.id,
                idempotency_key=attempt_key,
            ).first()
            fare_authorization = None
            if str(invoice.settlement_timing).lower() == "pay_on_completion":
                if existing_attempt is not None:
                    fare_authorization = cls._authorization_for_attempt(
                        invoice,
                        existing_attempt,
                        required_method="transaction_pin",
                    )
                else:
                    fare_authorization = cls._require_active_fare_authorization(
                        invoice,
                        invoice.outstanding_amount,
                        required_method="transaction_pin",
                    )
            attempt = cls.create_payment_attempt(
                invoice_id=invoice.id,
                amount=invoice.outstanding_amount,
                currency=invoice.currency,
                payment_method=invoice.payment_method,
                provider_name=config.provider_name,
                idempotency_key=attempt_key,
                attempt_metadata={
                    "request_id": request_id,
                    "service_code": invoice.service_code,
                    "service_reference": invoice.service_reference,
                    "fare_authorization_id": (
                        str(fare_authorization.id) if fare_authorization else None
                    ),
                    "fare_authorized_max_amount": (
                        str(fare_authorization.max_amount) if fare_authorization else None
                    ),
                },
                commit=True,
            )
            if attempt.status == "succeeded":
                raise MarketplaceInvoiceError(
                    "attempt_invoice_reconciliation_required",
                    "A prior provider attempt succeeded but its invoice is not marked paid. Reconcile before any new collection.",
                )
            if attempt.status in {"failed", "cancelled", "expired"}:
                raise MarketplaceInvoiceError(
                    "payment_attempt_terminal",
                    "The previous provider attempt has a final unsuccessful status. Start a new explicitly identified retry after reviewing its result.",
                )
            try:
                outcome = adapter.collect_invoice(
                    invoice_id=str(invoice.id),
                    attempt_id=str(attempt.id),
                    amount=str(attempt.amount),
                    currency=attempt.currency,
                    idempotency_key=attempt.idempotency_key,
                    provider_reference=attempt.provider_reference,
                    request_id=request_id,
                )
            except Exception as exc:
                logger.exception(
                    "Wallet marketplace adapter failed for invoice %s (%s)",
                    invoice.id,
                    invoice.payment_method,
                )
                raise MarketplaceInvoiceError(
                    "settlement_unavailable",
                    "Wallet could not confirm collection. Check the existing attempt before retrying.",
                ) from exc
            invoice = cls.get_invoice(invoice.id, for_update=True)
            if invoice.status in _SETTLED_STATES:
                if invoice.status != "paid" or invoice.transaction_id is None:
                    raise MarketplaceInvoiceError(
                        "settlement_unverified",
                        "Wallet integration returned a settled state without a canonical transaction.",
                    )
                return {
                    "invoice_id": str(invoice.id),
                    "status": "paid",
                    "transaction_id": str(invoice.transaction_id),
                    "provider_reference": invoice.provider_reference,
                    "already_processed": bool((outcome or {}).get("already_processed")),
                }
            attempt = MarketplacePaymentAttempt.query.filter_by(
                id=attempt.id
            ).first()
            if attempt is not None and attempt.status in {"failed", "cancelled", "expired"}:
                raise MarketplaceInvoiceError(
                    "payment_attempt_terminal",
                    "The provider attempt ended without collection. A new explicit retry is required.",
                )
            if not isinstance(outcome, dict) or outcome.get("status") not in {
                "pending", "requires_action"
            }:
                raise MarketplaceInvoiceError(
                    "settlement_unverified",
                    "Wallet integration did not return a verified marketplace outcome.",
                )
            if attempt is None:
                raise MarketplaceInvoiceError(
                    "attempt_not_found",
                    "Wallet could not reload the original collection attempt.",
                )
            provider_reference = outcome.get("provider_reference")
            if provider_reference is not None:
                provider_reference = str(provider_reference).strip()
                if not provider_reference or len(provider_reference) > 255:
                    raise MarketplaceInvoiceError(
                        "provider_reference_invalid",
                        "Wallet integration returned an invalid provider reference.",
                    )
                if (
                    attempt.provider_reference
                    and attempt.provider_reference != provider_reference
                ):
                    raise MarketplaceInvoiceError(
                        "provider_reference_conflict",
                        "The existing payment attempt has a different provider reference; reconcile it before continuing.",
                    )
                attempt.provider_reference = provider_reference
            attempt.status = outcome["status"]
            attempt.updated_at = datetime.now(timezone.utc)
            safe_action = outcome.get("action")
            if isinstance(safe_action, dict):
                # Only retain fields intended for client continuation. Never
                # persist raw provider payloads, credentials or callback data.
                attempt_metadata = (
                    dict(attempt.attempt_metadata)
                    if isinstance(attempt.attempt_metadata, dict)
                    else {}
                )
                action_payload = {}
                for key in ("type", "url", "reference", "expires_at", "message"):
                    value = safe_action.get(key)
                    if isinstance(value, (str, int, float, bool)) or value is None:
                        action_payload[key] = value
                attempt_metadata["client_action"] = action_payload
                attempt.attempt_metadata = attempt_metadata
            db.session.add(attempt)
            db.session.commit()
            return {
                "invoice_id": str(invoice.id),
                "status": outcome["status"],
                "transaction_id": None,
                "provider_reference": attempt.provider_reference,
                "attempt_id": str(attempt.id),
                "requires_action": outcome["status"] == "requires_action",
            }

        from app.wallet.exceptions import (
            InsufficientBalanceError,
            TransactionPINError,
            WalletNotFoundError,
        )
        from app.wallet.models.transaction import TransactionModel
        from app.wallet.services.wallet_service import WalletService

        collection_amount = Decimal(str(invoice.outstanding_amount)).quantize(
            _MONEY_QUANTUM
        )
        if collection_amount <= Decimal("0"):
            raise MarketplaceInvoiceError(
                "invoice_no_outstanding_balance",
                "This ride invoice has no outstanding amount to collect.",
            )

        attempt_key = (
            f"transport-deferred-wallet:{invoice.id}:"
            f"{format(collection_amount, '.2f')}:{invoice.currency}:v1"
        )[:255]
        existing_attempt = MarketplacePaymentAttempt.query.filter_by(
            invoice_id=invoice.id,
            idempotency_key=attempt_key,
        ).first()

        # A legacy direct transfer can have committed before the old code
        # marked its invoice paid. Never issue a second debit to retrofit that
        # transaction; keep it in an explicit reconciliation state.
        legacy_transaction = TransactionModel.query.filter_by(
            client_request_id="MARKETPLACE-INVOICE-" + str(invoice.id)
        ).first()
        if legacy_transaction is not None and existing_attempt is None:
            raise MarketplaceInvoiceError(
                "legacy_collection_reconciliation_required",
                "A previous Wallet transfer exists without the canonical payment attempt and allocation. Reconcile that transaction before any further collection.",
            )

        if str(invoice.settlement_timing).lower() == "pay_on_completion":
            if existing_attempt is not None:
                fare_authorization = cls._authorization_for_attempt(
                    invoice,
                    existing_attempt,
                    required_method="transaction_pin",
                )
            else:
                fare_authorization = cls._require_active_fare_authorization(
                    invoice,
                    collection_amount,
                    required_method="transaction_pin",
                )
        else:
            fare_authorization = None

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

        escrow = cls._get_service_escrow_account(
            invoice.service_code, invoice.currency
        )
        if (
            _status_value(escrow.status) != "active"
            or bool(escrow.is_frozen)
            or str(escrow.currency).upper() != invoice.currency
            or _status_value(escrow.owner_type) != "platform"
            or not bool(escrow.platform_account)
            or _status_value(escrow.account_type) != "escrow"
        ):
            raise MarketplaceInvoiceError(
                "escrow_unavailable",
                "The configured service escrow is not active for this invoice.",
            )

        attempt = cls.create_payment_attempt(
            invoice_id=invoice.id,
            amount=collection_amount,
            currency=invoice.currency,
            payment_method="wallet",
            provider_name="afcon360",
            idempotency_key=attempt_key,
            attempt_metadata={
                "request_id": request_id,
                "service_code": invoice.service_code,
                "service_reference": invoice.service_reference,
                "escrow_account_id": str(escrow.id),
                "escrow_service_type": invoice.service_code,
                "fare_authorization_id": (
                    str(fare_authorization.id) if fare_authorization else None
                ),
                "fare_authorized_max_amount": (
                    str(fare_authorization.max_amount) if fare_authorization else None
                ),
            },
            commit=True,
        )
        if attempt.status == "succeeded":
            raise MarketplaceInvoiceError(
                "attempt_invoice_reconciliation_required",
                "A prior Wallet attempt succeeded but the invoice is not fully settled. Reconcile its canonical allocation before retrying.",
            )
        if attempt.status in {"failed", "cancelled", "expired"}:
            raise MarketplaceInvoiceError(
                "payment_attempt_terminal",
                "The previous Wallet collection attempt has a definitive unsuccessful result. An explicit new retry is required.",
            )
        if attempt.status not in {"created", "pending", "requires_action"}:
            raise MarketplaceInvoiceError(
                "payment_attempt_state_invalid",
                "The Wallet collection attempt is not in a payable state.",
            )

        attempt_metadata = (
            dict(attempt.attempt_metadata)
            if isinstance(attempt.attempt_metadata, dict)
            else {}
        )
        transfer_request_id = str(
            attempt_metadata.get("wallet_transfer_request_id")
            or ("MARKETPLACE-ATTEMPT-" + str(attempt.id))
        )
        attempt_metadata.update({
            "request_id": request_id,
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
            "wallet_transfer_request_id": transfer_request_id,
            "fare_authorization_id": (
                str(fare_authorization.id) if fare_authorization else None
            ),
            "fare_authorized_max_amount": (
                str(fare_authorization.max_amount) if fare_authorization else None
            ),
        })
        attempt.attempt_metadata = attempt_metadata
        db.session.add(attempt)
        db.session.commit()

        transfer_metadata = {
            "marketplace_invoice_id": str(invoice.id),
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "settlement_timing": invoice.settlement_timing,
            "payment_attempt_id": str(attempt.id),
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
            "fare_authorization_id": (
                str(fare_authorization.id) if fare_authorization else None
            ),
            "fare_authorized_max_amount": (
                str(fare_authorization.max_amount) if fare_authorization else None
            ),
            "request_id": request_id,
        }

        try:
            # The rider authorized the maximum fare at trip start. This is
            # the one deferred collection; do not request another PIN at drop-off.
            result = wallet_service.transfer(
                from_account_id=str(account.id),
                to_account_id=str(escrow.id),
                amount=collection_amount,
                currency=invoice.currency,
                client_request_id=transfer_request_id,
                note=f"Transport marketplace invoice {invoice.service_reference}",
                metadata=transfer_metadata,
                system_initiated=True,
            )
        except InsufficientBalanceError as exc:
            cls.complete_payment_attempt(
                attempt_id=attempt.id,
                status="failed",
                error_code="insufficient_funds",
                error_message="The rider Wallet balance is insufficient.",
            )
            raise MarketplaceInvoiceError(
                "insufficient_funds",
                "The rider's Wallet balance is too low to settle this completed ride.",
            ) from exc
        except WalletNotFoundError as exc:
            cls.complete_payment_attempt(
                attempt_id=attempt.id,
                status="failed",
                error_code="wallet_account_missing",
                error_message="A payer or Transport escrow Wallet account could not be found.",
            )
            raise MarketplaceInvoiceError(
                "wallet_account_missing",
                "The payer or Transport escrow Wallet account could not be found.",
            ) from exc
        except TransactionPINError as exc:
            logger.exception(
                "Unexpected Wallet PIN rejection for authorized deferred invoice %s",
                invoice.id,
            )
            raise MarketplaceInvoiceError(
                "deferred_authorization_rejected",
                "Wallet could not honor the existing rider fare authorization; no new PIN was requested.",
            ) from exc
        except Exception as exc:
            # The transfer may have committed before a lost response. Keep
            # the same attempt and request ID open for reconciliation.
            logger.exception(
                "Deferred Wallet collection is awaiting reconciliation for invoice %s",
                invoice.id,
            )
            raise MarketplaceInvoiceError(
                "settlement_awaiting_reconciliation",
                "Wallet could not confirm the result yet. Reconcile this same attempt before retrying.",
            ) from exc

        if (
            not isinstance(result, dict)
            or result.get("status") != "success"
            or not result.get("transaction_id")
        ):
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet did not return a completed transaction reference. Keep the same attempt for reconciliation.",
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
                != collection_amount
            or str(transaction.currency).upper() != invoice.currency
            or transaction.user_id is None
            or int(transaction.user_id) != int(invoice.payer_user_id)
            or transaction.recipient_user_id is None
            or int(transaction.recipient_user_id) != int(escrow.user_id)
            or str(transaction.client_request_id or "") != transfer_request_id
            or not isinstance(tx_metadata, dict)
            or tx_metadata.get("marketplace_invoice_id") != str(invoice.id)
            or tx_metadata.get("service_code") != invoice.service_code
            or tx_metadata.get("service_reference") != invoice.service_reference
            or tx_metadata.get("settlement_timing") != invoice.settlement_timing
            or tx_metadata.get("payment_attempt_id") != str(attempt.id)
            or tx_metadata.get("escrow_account_id") != str(escrow.id)
            or tx_metadata.get("escrow_service_type") != invoice.service_code
            or (
                fare_authorization is not None
                and tx_metadata.get("fare_authorization_id") != str(fare_authorization.id)
            )
        ):
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet's canonical transaction does not match this rider, fare authorization, payment attempt and service escrow.",
            )

        completion = cls.complete_payment_attempt(
            attempt_id=attempt.id,
            transaction_id=transaction_id,
            provider_reference=str(transaction_id),
            status="succeeded",
            commit=True,
        )
        invoice = cls.get_invoice(invoice.id)
        if invoice.status != "paid" or invoice.transaction_id != transaction_id:
            raise MarketplaceInvoiceError(
                "settlement_allocation_incomplete",
                "The Wallet attempt was collected but the ride invoice is not fully allocated. Reconcile before fulfilling the ride.",
            )
        invoice_metadata = (
            dict(invoice.invoice_metadata)
            if isinstance(invoice.invoice_metadata, dict)
            else {}
        )
        invoice_metadata["settlement_request_id"] = request_id
        invoice.invoice_metadata = invoice_metadata
        db.session.add(invoice)
        db.session.commit()
        return {
            "invoice_id": str(invoice.id),
            "status": "paid",
            "transaction_id": str(transaction_id),
            "attempt_id": str(attempt.id),
            "attempt_status": completion["status"],
            "already_processed": bool(result.get("already_processed", False)),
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
                receipt_number = str(
                    receipt.get("receipt_number")
                    or ("TRC-" + uuid.UUID(str(invoice.id)).hex.upper())
                )
                if not receipt.get("receipt_number"):
                    receipt["receipt_type"] = "transport_driver_cash_receipt"
                    receipt["receipt_number"] = receipt_number
                    receipt["receipt_issued_at"] = (
                        receipt.get("confirmed_at")
                        or invoice.cash_received_at.isoformat()
                        if invoice.cash_received_at else datetime.now(timezone.utc).isoformat()
                    )
                    receipt["collection_channel"] = "direct_cash_to_driver"
                    invoice.receipt_metadata = receipt
                    db.session.add(invoice)
                    if commit:
                        db.session.commit()
                return {
                    "invoice_id": str(invoice.id),
                    "status": "cash_received",
                    "receipt_number": receipt_number,
                    "amount": str(invoice.amount),
                    "currency": invoice.currency,
                    "driver_code": receipt.get("driver_code"),
                    "confirmed_at": receipt.get("confirmed_at"),
                    "collection_channel": "direct_cash_to_driver",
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

        # Keep the authorization invariant inside Wallet itself. The driver
        # start gate is an earlier UX/safety control, not a substitute for
        # re-validating rider consent at the final cash-receipt boundary.
        cls._require_active_fare_authorization(
            invoice,
            invoice.amount,
            required_method="explicit_consent",
        )

        now = datetime.now(timezone.utc)
        invoice.status = "cash_received"
        cls._consume_active_fare_authorization(invoice.id)
        invoice.cash_received_at = now
        invoice.cash_received_by_user_id = int(driver_user_id)
        receipt_number = "TRC-" + uuid.UUID(str(invoice.id)).hex.upper()
        invoice.receipt_metadata = {
            "receipt_type": "transport_driver_cash_receipt",
            "receipt_number": receipt_number,
            "receipt_issued_at": now.isoformat(),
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
                "service_code": invoice.service_code,
                "service_reference": invoice.service_reference,
                "status": "cash_received",
                "receipt_number": receipt_number,
                "driver_user_id": int(driver_user_id),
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
            "receipt_number": receipt_number,
            "receipt_type": "transport_driver_cash_receipt",
            "amount": str(invoice.amount),
            "currency": invoice.currency,
            "driver_code": str(driver_code or "")[:100] or None,
            "confirmed_at": now.isoformat(),
            "collection_channel": "direct_cash_to_driver",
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
        from app.identity.models.user import User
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
                            requestor.has_global_role('admin') or
                            requestor.has_global_role('wallet_admin') or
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
        # Cash is physically collected by the assigned driver. It is not a
        # Wallet-ledger escrow deposit and must not be represented as one.
        is_cash_collection = (
            str(invoice.payment_method or "").strip().lower() == "cash"
        )
        platform_party = {
            "escrow_account_id": (
                None
                if is_cash_collection
                else str(
                    cls._get_service_escrow_account(
                        invoice.service_code, invoice.currency
                    ).id
                )
            ),
            "service_type": invoice.service_code,
            "settlement_channel": (
                "direct_cash_to_driver"
                if is_cash_collection
                else "service_escrow"
            ),
        }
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
                "platform": platform_party,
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
        from app.wallet.models.ledger import AccountModel, AccountOwnerType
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
            accounts = AccountModel.query.filter_by(
                user_id=user_id,
                owner_type=AccountOwnerType.USER.value,
            ).all()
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
                "escrow_account_id": str(
                    cls._get_service_escrow_account(invoice.service_code, invoice.currency).id
                ),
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
        """Return all canonical collection and refund transfers allocated to the invoice."""
        from app.wallet.models.transaction import TransactionModel

        trail = {"entries": []}
        seen_transaction_ids = set()
        for allocation in invoice.allocations.all():
            txn = db.session.get(TransactionModel, allocation.transaction_id)
            if txn is None or str(txn.id) in seen_transaction_ids:
                continue
            seen_transaction_ids.add(str(txn.id))
            metadata = (
                allocation.allocation_metadata
                if isinstance(allocation.allocation_metadata, dict)
                else {}
            )
            allocation_type = str(metadata.get("type") or "payment").lower()
            trail["entries"].append({
                "transaction_id": str(txn.id),
                "type": "refund" if allocation_type == "refund" else txn.tx_type,
                "status": txn.status,
                "amount": str(allocation.amount),
                "currency": allocation.currency,
                "user_id": txn.user_id,
                "recipient_user_id": txn.recipient_user_id,
                "client_request_id": txn.client_request_id,
                "completed_at": txn.completed_at.isoformat() if txn.completed_at else None,
                "tx_metadata": txn.tx_metadata,
                "allocation_metadata": metadata,
            })

        # Preserve visibility for legacy Transport invoices that have a
        # canonical transaction reference but no MarketplaceAllocation row.
        if invoice.transaction_id and str(invoice.transaction_id) not in seen_transaction_ids:
            txn = db.session.get(TransactionModel, invoice.transaction_id)
            if txn is not None:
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

        return trail

    @staticmethod
    def _certificate_checksum(invoice: MarketplaceInvoice) -> str:
        """Tamper-evident hash of payment facts and the full receipt record."""
        import hashlib
        import json

        def _iso(value):
            return value.isoformat() if hasattr(value, "isoformat") else value

        receipt_metadata = (
            invoice.receipt_metadata
            if isinstance(invoice.receipt_metadata, dict)
            else {}
        )
        facts = {
            "invoice_id": str(invoice.id),
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "payer_user_id": invoice.payer_user_id,
            "amount": str(invoice.amount),
            "currency": invoice.currency,
            "payment_method": invoice.payment_method,
            "status": invoice.status,
            "paid_at": _iso(invoice.paid_at),
            "transaction_id": str(invoice.transaction_id) if invoice.transaction_id else None,
            "cash_received_at": _iso(getattr(invoice, "cash_received_at", None)),
            "cash_received_by_user_id": getattr(
                invoice, "cash_received_by_user_id", None
            ),
            "receipt_metadata": receipt_metadata,
        }
        canonical = json.dumps(
            facts,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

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
        attempt_metadata: Optional[Dict[str, Any]] = None,
        commit: bool = True,
    ) -> MarketplacePaymentAttempt:
        """Create or replay one idempotent collection attempt for an invoice."""
        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        method = str(payment_method or "").strip().lower()
        key = str(idempotency_key or "").strip() or None

        if key:
            existing_attempt = MarketplacePaymentAttempt.query.filter_by(
                invoice_id=invoice.id,
                idempotency_key=key,
            ).first()
            if existing_attempt is not None:
                if (
                    Decimal(str(existing_attempt.amount)).quantize(_MONEY_QUANTUM)
                    != normalized_amount
                    or str(existing_attempt.currency).upper() != normalized_currency
                    or str(existing_attempt.payment_method).lower() != method
                ):
                    raise MarketplaceInvoiceError(
                        "attempt_idempotency_conflict",
                        "This payment attempt key was already used with different payment details.",
                    )
                return existing_attempt

        if invoice.status in _SETTLED_STATES:
            raise MarketplaceInvoiceError(
                "invoice_already_settled",
                "This invoice is already settled.",
            )
        in_progress_attempt = invoice.payment_attempts.filter(
            MarketplacePaymentAttempt.status.in_(("created", "pending", "requires_action"))
        ).first()
        if in_progress_attempt is not None:
            raise MarketplaceInvoiceError(
                "payment_attempt_in_progress",
                "A Wallet collection attempt is already in progress. Retry it with the same idempotency key or check its status.",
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
        if invoice.payment_method not in {method, "unselected"}:
            raise MarketplaceInvoiceError(
                "method_mismatch",
                "The payment attempt method does not match the selected Wallet invoice method.",
            )
        if method == "cash":
            raise MarketplaceInvoiceError(
                "cash_receipt_required",
                "Cash collection is confirmed by the service's authorized receipt workflow, not a digital payment attempt.",
            )
        if method != "wallet":
            adapter = MarketplaceCollectionIntegrationRegistry.get(method)
            if adapter is None:
                raise MarketplaceInvoiceError(
                    "method_not_integrated",
                    "Wallet has no registered marketplace collection adapter for this method.",
                )
            config = cls._method_config(
                method,
                currency=normalized_currency,
                amount=normalized_amount,
                settlement_timing=str(invoice.settlement_timing).lower(),
                service_country_code=invoice.service_country_code,
            )
            try:
                available = adapter.is_available(
                    payer_user_id=invoice.payer_user_id,
                    currency=normalized_currency,
                    amount=normalized_amount,
                    settlement_timing=invoice.settlement_timing,
                    service_country_code=invoice.service_country_code,
                    payer_country_code=invoice.payer_country_code,
                    service_code=invoice.service_code,
                )
            except Exception as exc:
                logger.exception("Wallet integration eligibility failed for %s", method)
                raise MarketplaceInvoiceError(
                    "method_unavailable",
                    "Wallet could not verify this payment integration's availability.",
                ) from exc
            if available is not True:
                raise MarketplaceInvoiceError(
                    "method_unavailable",
                    "This Wallet payment integration is not available for this invoice.",
                )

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
            idempotency_key=key,
            attempt_metadata=dict(attempt_metadata or {}),
        )
        db.session.add(attempt)
        db.session.flush()

        invoice.payment_method = method
        if invoice.status == "pending" and invoice.settlement_timing in {
            "pay_now", "deposit", "pay_on_arrival"
        }:
            invoice.status = "due"
            invoice.due_at = datetime.now(timezone.utc)
        elif invoice.status == "due" and invoice.outstanding_amount < invoice.amount:
            invoice.status = "partially_paid"

        if commit:
            db.session.commit()
        return attempt

    @classmethod
    def complete_payment_attempt(
        cls,
        *,
        attempt_id: Any,
        transaction_id: Any = None,
        provider_reference: Optional[str] = None,
        status: str = "succeeded",
        error_code: Optional[str] = None,
        error_message: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Complete an attempt only after Wallet verifies its canonical outcome."""
        try:
            parsed_attempt_id = uuid.UUID(str(attempt_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError("attempt_not_found", "Payment attempt not found") from exc

        attempt = MarketplacePaymentAttempt.query.filter_by(
            id=parsed_attempt_id
        ).with_for_update().first()
        if attempt is None:
            raise MarketplaceInvoiceError("attempt_not_found", "Payment attempt not found")

        normalized_status = str(status or "").strip().lower()
        if normalized_status not in {
            "succeeded", "pending", "requires_action", "failed", "cancelled", "expired"
        }:
            raise MarketplaceInvoiceError(
                "attempt_status_invalid",
                "The payment attempt status is invalid.",
            )

        if attempt.status not in {"created", "pending", "requires_action"}:
            if attempt.status == normalized_status:
                if normalized_status == "succeeded":
                    attempt_metadata = (
                        attempt.attempt_metadata
                        if isinstance(attempt.attempt_metadata, dict)
                        else {}
                    )
                    if str(attempt_metadata.get("canonical_transaction_id") or "") != str(transaction_id or ""):
                        raise MarketplaceInvoiceError(
                            "attempt_completion_conflict",
                            "This payment attempt was already completed using a different Wallet transaction.",
                        )
                return {
                    "attempt_id": str(attempt.id),
                    "status": attempt.status,
                    "invoice_status": attempt.invoice.status,
                    "already_processed": True,
                }
            raise MarketplaceInvoiceError(
                "attempt_already_completed",
                "This payment attempt has already been completed.",
            )

        invoice = cls.get_invoice(attempt.invoice_id, for_update=True)
        method = str(attempt.payment_method or "").strip().lower()
        if normalized_status in {"failed", "cancelled", "expired"} and method != "wallet":
            # Terminal external outcomes release the invoice for another
            # attempt. Do not trust a callback status or client-supplied error
            # string alone: Wallet requires an adapter's independent provider
            # verification that no collection succeeded and the outcome is
            # definitive. Ambiguous results must remain pending/reconcilable.
            adapter = MarketplaceCollectionIntegrationRegistry.get(method)
            verifier = getattr(adapter, "verify_terminal_outcome", None)
            if adapter is None or not callable(verifier):
                raise MarketplaceInvoiceError(
                    "provider_outcome_verification_unavailable",
                    "Wallet cannot verify a definitive provider outcome. Keep this attempt open and reconcile it before retrying.",
                )
            try:
                verified_terminal = verifier(
                    invoice=invoice,
                    attempt=attempt,
                    status=normalized_status,
                    provider_reference=provider_reference or attempt.provider_reference,
                )
            except Exception as exc:
                logger.exception(
                    "Wallet terminal provider outcome verification failed for attempt %s",
                    attempt.id,
                )
                raise MarketplaceInvoiceError(
                    "provider_outcome_verification_unavailable",
                    "Wallet could not verify the provider's terminal outcome. Reconcile the same attempt before retrying.",
                ) from exc
            if verified_terminal is not True:
                raise MarketplaceInvoiceError(
                    "provider_outcome_unverified",
                    "The provider has not confirmed a definitive terminal outcome. This attempt remains open for reconciliation.",
                )
        if normalized_status == "succeeded":
            method = str(attempt.payment_method or "").strip().lower()
            adapter = None
            if method != "wallet":
                adapter = MarketplaceCollectionIntegrationRegistry.get(method)
                if adapter is None:
                    raise MarketplaceInvoiceError(
                        "provider_collection_not_integrated",
                        "Wallet has no registered and verifiable marketplace integration for this provider.",
                    )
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
            if _status_value(transaction.tx_type) != "transfer":
                raise MarketplaceInvoiceError("transaction_type_mismatch", "Marketplace collection must use a Wallet transfer")
            if Decimal(str(transaction.amount)).quantize(_MONEY_QUANTUM) != attempt.amount:
                raise MarketplaceInvoiceError("amount_mismatch", "Transaction amount does not match attempt amount")
            if str(transaction.currency).upper() != attempt.currency:
                raise MarketplaceInvoiceError("currency_mismatch", "Transaction currency does not match attempt currency")

            metadata = attempt.attempt_metadata if isinstance(attempt.attempt_metadata, dict) else {}
            if method == "wallet":
                from app.wallet.models.ledger import AccountModel

                escrow_id = metadata.get("escrow_account_id")
                transfer_request_id = metadata.get("wallet_transfer_request_id")
                try:
                    parsed_escrow_id = uuid.UUID(str(escrow_id))
                except (ValueError, TypeError, AttributeError) as exc:
                    raise MarketplaceInvoiceError("escrow_missing", "The invoice escrow reference is invalid.") from exc
                escrow = AccountModel.query.filter_by(id=parsed_escrow_id).first()
                tx_metadata = transaction.tx_metadata if isinstance(transaction.tx_metadata, dict) else {}
                expected_metadata = {
                    "marketplace_invoice_id": str(invoice.id),
                    "service_code": invoice.service_code,
                    "service_reference": invoice.service_reference,
                    "settlement_timing": invoice.settlement_timing,
                    "payment_attempt_id": str(attempt.id),
                    "escrow_account_id": str(escrow.id) if escrow else None,
                    "escrow_service_type": invoice.service_code,
                }
                if (
                    escrow is None
                    or _status_value(escrow.status) != "active"
                    or bool(escrow.is_frozen)
                    or transaction.user_id is None
                    or int(transaction.user_id) != int(invoice.payer_user_id)
                    or transaction.recipient_user_id is None
                    or escrow.user_id is None
                    or int(transaction.recipient_user_id) != int(escrow.user_id)
                    or str(transaction.client_request_id or "") != str(transfer_request_id or "")
                    or any(tx_metadata.get(key) != value for key, value in expected_metadata.items())
                ):
                    raise MarketplaceInvoiceError(
                        "transaction_invoice_mismatch",
                        "Wallet's canonical transaction does not match this invoice and payment attempt.",
                    )
            else:
                # The adapter verifies the provider callback/reference against
                # its own gateway and this Wallet transaction. Wallet still
                # checks core ledger facts and invoice/attempt linkage.
                from app.wallet.models.ledger import AccountModel

                fare_authorization = None
                if str(invoice.settlement_timing).lower() == "pay_on_completion":
                    fare_authorization = cls._authorization_for_attempt(
                        invoice,
                        attempt,
                        required_method="transaction_pin",
                    )
                    if Decimal(str(attempt.amount)).quantize(_MONEY_QUANTUM) > Decimal(
                        str(fare_authorization.max_amount)
                    ).quantize(_MONEY_QUANTUM):
                        raise MarketplaceInvoiceError(
                            "authorization_limit_exceeded",
                            "The provider attempt exceeds the rider-approved maximum.",
                        )

                try:
                    escrow = cls._get_service_escrow_account(
                        invoice.service_code, invoice.currency
                    )
                except MarketplaceInvoiceError:
                    raise
                tx_metadata = (
                    transaction.tx_metadata
                    if isinstance(transaction.tx_metadata, dict)
                    else {}
                )
                expected_metadata = {
                    "marketplace_invoice_id": str(invoice.id),
                    "service_code": invoice.service_code,
                    "service_reference": invoice.service_reference,
                    "settlement_timing": invoice.settlement_timing,
                    "payment_attempt_id": str(attempt.id),
                    "escrow_account_id": str(escrow.id),
                    "escrow_service_type": invoice.service_code,
                }
                if fare_authorization is not None:
                    expected_metadata["fare_authorization_id"] = str(
                        fare_authorization.id
                    )
                try:
                    verified = adapter.verify_collection(
                        invoice=invoice,
                        attempt=attempt,
                        transaction=transaction,
                        provider_reference=provider_reference or attempt.provider_reference,
                    )
                except Exception as exc:
                    logger.exception(
                        "Wallet provider verification failed for attempt %s",
                        attempt.id,
                    )
                    raise MarketplaceInvoiceError(
                        "provider_verification_unavailable",
                        "Wallet could not verify the provider collection.",
                    ) from exc
                if (
                    verified is not True
                    or _status_value(escrow.status) != "active"
                    or bool(escrow.is_frozen)
                    or transaction.recipient_user_id is None
                    or escrow.user_id is None
                    or int(transaction.recipient_user_id) != int(escrow.user_id)
                    or any(tx_metadata.get(key) != value for key, value in expected_metadata.items())
                ):
                    raise MarketplaceInvoiceError(
                        "transaction_invoice_mismatch",
                        "The provider outcome or canonical Wallet transaction does not match this invoice.",
                    )

            allocation = MarketplaceAllocation(
                transaction_id=parsed_txn_id,
                invoice_id=invoice.id,
                amount=attempt.amount,
                currency=attempt.currency,
                allocation_metadata={
                    "type": "payment",
                    "payment_attempt_id": str(attempt.id),
                    "payment_method": attempt.payment_method,
                },
            )
            db.session.add(allocation)
            db.session.flush()

            attempt.status = "succeeded"
            attempt_meta = dict(attempt.attempt_metadata or {})
            attempt_meta["canonical_transaction_id"] = str(parsed_txn_id)
            attempt.attempt_metadata = attempt_meta
            attempt.completed_at = datetime.now(timezone.utc)
            if provider_reference:
                attempt.provider_reference = provider_reference
            invoice.payment_method = attempt.payment_method
            cls.update_invoice_status_from_allocations(invoice)
            if invoice.status == "paid":
                cls._consume_active_fare_authorization(invoice.id)
                invoice.transaction_id = parsed_txn_id
                invoice.provider_reference = provider_reference or str(parsed_txn_id)
        else:
            attempt.status = normalized_status
            attempt.error_code = error_code
            attempt.error_message = error_message
            if normalized_status in {"failed", "cancelled", "expired"}:
                attempt.completed_at = datetime.now(timezone.utc)
                if method != "wallet":
                    attempt_metadata = dict(attempt.attempt_metadata or {})
                    attempt_metadata["provider_terminal_outcome_verification"] = {
                        "status": normalized_status,
                        "verified": True,
                        "verified_at": datetime.now(timezone.utc).isoformat(),
                    }
                    attempt.attempt_metadata = attempt_metadata
            if provider_reference:
                attempt.provider_reference = provider_reference

        if commit:
            db.session.commit()

        return {
            "attempt_id": str(attempt.id),
            "status": attempt.status,
            "invoice_status": invoice.status,
        }

    @classmethod
    def _validated_collection_amount(
        cls,
        invoice: MarketplaceInvoice,
        requested_amount: Optional[Any] = None,
    ) -> Decimal:
        """Validate the Wallet collection amount against the invoice's service policy.

        The service module owns whether partial/deposit payment is permitted and
        records that decision in invoice_metadata.collection_policy. Wallet
        enforces that explicit instruction but never decides ticket eligibility.
        """
        outstanding = invoice.outstanding_amount
        amount = outstanding if requested_amount is None else _money(requested_amount)
        if amount > outstanding:
            raise MarketplaceInvoiceError(
                "amount_exceeds_outstanding",
                "The requested payment exceeds the invoice's outstanding balance.",
            )
        if amount < outstanding:
            metadata = (
                invoice.invoice_metadata
                if isinstance(invoice.invoice_metadata, dict)
                else {}
            )
            policy = metadata.get("collection_policy")
            policy = policy if isinstance(policy, dict) else {}
            if policy.get("allow_partial_payment") is not True:
                raise MarketplaceInvoiceError(
                    "partial_payment_not_allowed",
                    "This invoice requires full payment.",
                )
            minimum = policy.get("minimum_payment_amount")
            if minimum is not None and amount < _money(minimum):
                raise MarketplaceInvoiceError(
                    "partial_payment_below_minimum",
                    "The requested payment is below the service's minimum permitted instalment.",
                )
        return amount

    @classmethod
    def collect_now_with_wallet_balance(
        cls,
        *,
        invoice_id: Any,
        payer_user_id: int,
        pin: str,
        idempotency_key: str,
        amount: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Collect a pay-now marketplace invoice from Wallet balance with payer PIN.

        The Wallet transfer is the canonical money movement. The invoice is
        marked paid only after the completed transfer is verified against the
        payer, service escrow, invoice, and idempotent payment attempt.
        """
        key = str(idempotency_key or "").strip()
        if not key or len(key) < 8 or len(key) > 255:
            raise MarketplaceInvoiceError(
                "invalid_idempotency_key",
                "A valid payment attempt idempotency key is required.",
            )
        if not isinstance(pin, str) or not pin.strip():
            raise MarketplaceInvoiceError(
                "transaction_pin_required",
                "Enter your Wallet transaction PIN to continue.",
            )
        if not cls._wallet_requires_transaction_pin(payer_user_id):
            raise MarketplaceInvoiceError(
                "transaction_pin_setup_required",
                "Set a Wallet transaction PIN before making marketplace payments.",
            )

        invoice = cls.get_invoice(invoice_id, for_update=True)
        if int(invoice.payer_user_id) != int(payer_user_id):
            raise MarketplaceInvoiceError(
                "invoice_access_denied",
                "This invoice does not belong to the authenticated payer.",
            )
        if invoice.settlement_timing not in {"pay_now", "deposit", "pay_on_arrival"}:
            raise MarketplaceInvoiceError(
                "invoice_not_payable_now",
                "This invoice is not configured for payer-present checkout.",
            )
        if invoice.status in _SETTLED_STATES:
            return {
                "invoice_id": str(invoice.id),
                "status": invoice.status,
                "transaction_id": str(invoice.transaction_id) if invoice.transaction_id else None,
                "already_processed": True,
                "outstanding_amount": str(invoice.outstanding_amount),
            }
        if invoice.status not in {"pending", "due", "partially_paid", "partially_refunded"}:
            raise MarketplaceInvoiceError(
                "invoice_not_payable",
                "This invoice cannot be paid in its current state.",
            )

        # Reconcile an existing idempotency key before re-evaluating the
        # current outstanding balance. A successful partial payment changes
        # that balance, but its original request must still replay safely.
        existing_attempt = MarketplacePaymentAttempt.query.filter_by(
            invoice_id=invoice.id,
            idempotency_key=key,
        ).first()
        if existing_attempt is not None:
            if str(existing_attempt.payment_method or "").lower() != "wallet":
                raise MarketplaceInvoiceError(
                    "attempt_idempotency_conflict",
                    "This idempotency key belongs to a different payment method.",
                )
            if amount is not None and _money(amount) != Decimal(
                str(existing_attempt.amount)
            ).quantize(_MONEY_QUANTUM):
                raise MarketplaceInvoiceError(
                    "attempt_idempotency_conflict",
                    "This idempotency key was already used with a different amount.",
                )
            if existing_attempt.status == "succeeded":
                attempt_metadata = (
                    existing_attempt.attempt_metadata
                    if isinstance(existing_attempt.attempt_metadata, dict)
                    else {}
                )
                current_invoice = cls.get_invoice(invoice.id)
                return {
                    "invoice_id": str(current_invoice.id),
                    "attempt_id": str(existing_attempt.id),
                    "status": current_invoice.status,
                    "transaction_id": attempt_metadata.get("canonical_transaction_id"),
                    "already_processed": True,
                    "outstanding_amount": str(current_invoice.outstanding_amount),
                }
            if existing_attempt.status != "created":
                raise MarketplaceInvoiceError(
                    "attempt_not_retriable",
                    "This payment attempt has already failed or closed. Start a new attempt with a new idempotency key.",
                )
            collection_amount = Decimal(str(existing_attempt.amount)).quantize(
                _MONEY_QUANTUM
            )
        else:
            collection_amount = cls._validated_collection_amount(invoice, amount)

        if collection_amount <= Decimal("0"):
            raise MarketplaceInvoiceError(
                "invoice_no_outstanding_balance",
                "This invoice has no remaining amount to collect.",
            )
        if collection_amount > invoice.outstanding_amount:
            raise MarketplaceInvoiceError(
                "attempt_reconciliation_required",
                "The outstanding invoice balance changed while this payment attempt was unresolved. Reconcile the previous attempt before retrying.",
            )
        cls._method_config(
            "wallet",
            currency=invoice.currency,
            amount=collection_amount,
            settlement_timing=invoice.settlement_timing,
            service_country_code=invoice.service_country_code,
        )

        from app.wallet.exceptions import (
            InsufficientBalanceError,
            TransactionPINError,
            WalletNotFoundError,
        )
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
        escrow = cls._get_service_escrow_account(invoice.service_code, invoice.currency)

        attempt_metadata = {
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
        }
        attempt = cls.create_payment_attempt(
            invoice_id=invoice.id,
            amount=collection_amount,
            currency=invoice.currency,
            payment_method="wallet",
            provider_name="afcon360",
            idempotency_key=key,
            attempt_metadata=attempt_metadata,
            commit=True,
        )
        transfer_request_id = "MARKETPLACE-ATTEMPT-" + str(attempt.id)
        attempt_meta = dict(attempt.attempt_metadata or {})
        attempt_meta.update({
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
            "wallet_transfer_request_id": transfer_request_id,
        })
        attempt.attempt_metadata = attempt_meta
        db.session.commit()

        if attempt.status == "succeeded":
            current_invoice = cls.get_invoice(invoice.id)
            return {
                "invoice_id": str(current_invoice.id),
                "attempt_id": str(attempt.id),
                "status": current_invoice.status,
                "transaction_id": str(current_invoice.transaction_id) if current_invoice.transaction_id else None,
                "already_processed": True,
                "outstanding_amount": str(current_invoice.outstanding_amount),
            }
        if attempt.status != "created":
            raise MarketplaceInvoiceError(
                "attempt_not_retriable",
                "This payment attempt has already failed or closed. Start a new attempt with a new idempotency key.",
            )

        transfer_metadata = {
            "marketplace_invoice_id": str(invoice.id),
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "settlement_timing": invoice.settlement_timing,
            "payment_attempt_id": str(attempt.id),
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
        }
        try:
            result = wallet_service.transfer(
                from_account_id=str(account.id),
                to_account_id=str(escrow.id),
                amount=collection_amount,
                currency=invoice.currency,
                client_request_id=transfer_request_id,
                note=f"Marketplace invoice {invoice.service_reference}",
                metadata=transfer_metadata,
                pin=pin.strip(),
                system_initiated=False,
                authorized_user_id=int(payer_user_id),
            )
        except TransactionPINError as exc:
            cls.complete_payment_attempt(
                attempt_id=attempt.id,
                transaction_id=None,
                status="failed",
                error_code="transaction_pin_invalid",
                error_message="Wallet transaction PIN authorization failed.",
            )
            raise MarketplaceInvoiceError(
                "transaction_pin_invalid",
                "Wallet transaction PIN authorization failed. Check the PIN and start a new payment attempt.",
            ) from exc
        except InsufficientBalanceError as exc:
            cls.complete_payment_attempt(
                attempt_id=attempt.id,
                transaction_id=None,
                status="failed",
                error_code="insufficient_funds",
                error_message="Wallet balance is insufficient.",
            )
            raise MarketplaceInvoiceError(
                "insufficient_funds",
                "Your Wallet balance is too low to pay this invoice.",
            ) from exc
        except WalletNotFoundError as exc:
            cls.complete_payment_attempt(
                attempt_id=attempt.id,
                transaction_id=None,
                status="failed",
                error_code="wallet_account_missing",
                error_message="A payer or escrow Wallet account could not be found.",
            )
            raise MarketplaceInvoiceError(
                "wallet_account_missing",
                "The payer or service escrow Wallet account could not be found.",
            ) from exc
        except Exception as exc:
            # The transfer may have committed before a network/response failure.
            # Leave the attempt open so a retry reuses the same Wallet request ID.
            logger.exception(
                "Wallet marketplace pay-now collection is awaiting reconciliation for invoice %s",
                invoice.id,
            )
            raise MarketplaceInvoiceError(
                "settlement_awaiting_reconciliation",
                "Wallet could not confirm the result yet. Retry with the same payment attempt key to reconcile safely.",
            ) from exc

        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceInvoiceError(
                "settlement_unverified",
                "Wallet did not return a completed transaction reference.",
            )

        completion = cls.complete_payment_attempt(
            attempt_id=attempt.id,
            transaction_id=result["transaction_id"],
            provider_reference=str(result["transaction_id"]),
            status="succeeded",
            commit=True,
        )
        current_invoice = cls.get_invoice(invoice.id)
        return {
            "invoice_id": str(current_invoice.id),
            "attempt_id": str(attempt.id),
            "status": current_invoice.status,
            "transaction_id": str(result["transaction_id"]),
            "attempt_status": completion["status"],
            "already_processed": bool(result.get("already_processed", False)),
            "outstanding_amount": str(current_invoice.outstanding_amount),
        }

    @staticmethod
    def _validate_refund_state(
        invoice: MarketplaceInvoice,
        *,
        idempotency_key: str,
        amount: Decimal,
        currency: str,
        reason: str,
        initiated_by_user_id: int,
        original_transaction_id: Optional[Any],
    ):
        """Ensure only the exact pending refund can resume an invoice."""
        invoice_metadata = (
            invoice.invoice_metadata
            if isinstance(invoice.invoice_metadata, dict)
            else {}
        )
        pending_refund = invoice_metadata.get("pending_refund")
        pending_refund = pending_refund if isinstance(pending_refund, dict) else None

        if invoice.status == "refund_pending":
            expected = {
                "idempotency_key": idempotency_key,
                "amount": str(amount),
                "currency": currency,
                "reason": str(reason or "")[:255],
                "initiated_by_user_id": int(initiated_by_user_id),
                "original_transaction_id": (
                    str(original_transaction_id) if original_transaction_id else None
                ),
            }
            if not pending_refund or any(
                pending_refund.get(field) != value
                for field, value in expected.items()
            ):
                raise MarketplaceInvoiceError(
                    "refund_in_progress",
                    "Another refund is already being processed for this invoice. Retry only the original refund request.",
                )
        elif invoice.status not in {"paid", "partially_paid", "partially_refunded"}:
            raise MarketplaceInvoiceError(
                "invoice_not_refundable",
                "This invoice cannot be refunded in its current state.",
            )

        return invoice_metadata, pending_refund

    @classmethod
    def process_refund(
        cls,
        *,
        invoice_id: Any,
        amount: Any,
        currency: str,
        reason: str,
        initiated_by_user_id: int,
        idempotency_key: str,
        original_transaction_id: Optional[Any] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Refund a Wallet-collected invoice through its configured service escrow.

        Provider and direct-cash refunds remain disabled until Wallet has a
        verified refund lifecycle for those collection rails.
        """
        key = str(idempotency_key or "").strip()
        if not key or len(key) < 8 or len(key) > 255:
            raise MarketplaceInvoiceError(
                "invalid_idempotency_key",
                "A valid refund idempotency key is required.",
            )

        invoice = cls.get_invoice(invoice_id, for_update=True)
        normalized_amount = _money(amount)
        normalized_currency = _currency(currency)
        if invoice.payment_method != "wallet":
            raise MarketplaceInvoiceError(
                "refund_rail_unsupported",
                "Wallet can only refund this invoice after the selected payment rail has a verified Wallet refund integration.",
            )
        if normalized_currency != invoice.currency:
            raise MarketplaceInvoiceError(
                "currency_mismatch",
                "Refund currency must match invoice currency.",
            )

        import hashlib
        from app.wallet.models.transaction import TransactionModel
        from app.wallet.models.ledger import AccountModel
        from app.wallet.services.wallet_service import WalletService
        from app.wallet.exceptions import InsufficientBalanceError, WalletNotFoundError

        escrow = cls._get_service_escrow_account(invoice.service_code, invoice.currency)
        refund_key = "MARKETPLACE-REFUND-" + str(invoice.id) + "-" + hashlib.sha256(
            key.encode("utf-8")
        ).hexdigest()[:32]

        # Resolve an already committed refund before checking the invoice's
        # current refundable balance. This makes a retry after a completed
        # full refund return the same result rather than fail as "not refundable".
        existing_transaction = TransactionModel.query.filter_by(
            client_request_id=refund_key
        ).first()
        if existing_transaction is not None:
            tx_metadata = (
                existing_transaction.tx_metadata
                if isinstance(existing_transaction.tx_metadata, dict)
                else {}
            )
            if (
                _status_value(existing_transaction.status) != "completed"
                or _status_value(existing_transaction.tx_type) != "transfer"
                or Decimal(str(existing_transaction.amount)).quantize(_MONEY_QUANTUM) != normalized_amount
                or str(existing_transaction.currency).upper() != invoice.currency
                or existing_transaction.user_id is None
                or int(existing_transaction.user_id) != int(escrow.user_id or 0)
                or existing_transaction.recipient_user_id is None
                or int(existing_transaction.recipient_user_id) != int(invoice.payer_user_id)
                or tx_metadata.get("marketplace_invoice_id") != str(invoice.id)
                or tx_metadata.get("service_code") != invoice.service_code
                or tx_metadata.get("service_reference") != invoice.service_reference
                or tx_metadata.get("escrow_account_id") != str(escrow.id)
                or tx_metadata.get("escrow_service_type") != invoice.service_code
                or tx_metadata.get("refund_idempotency_key") != key
                or tx_metadata.get("refund_reason") != str(reason or "")[:255]
                or tx_metadata.get("original_transaction_id")
                != (str(original_transaction_id) if original_transaction_id else None)
                or int(tx_metadata.get("refund_initiated_by_user_id") or 0)
                != int(initiated_by_user_id)
            ):
                raise MarketplaceInvoiceError(
                    "refund_idempotency_conflict",
                    "This refund key is already associated with different financial details.",
                )

            existing_allocation = MarketplaceAllocation.query.filter_by(
                transaction_id=existing_transaction.id,
                invoice_id=invoice.id,
            ).first()
            if existing_allocation is None:
                db.session.add(MarketplaceAllocation(
                    transaction_id=existing_transaction.id,
                    invoice_id=invoice.id,
                    amount=normalized_amount,
                    currency=invoice.currency,
                    allocation_metadata={
                        "type": "refund",
                        "reason": str(reason or "")[:255],
                        "refund_idempotency_key": key,
                        "initiated_by_user_id": int(initiated_by_user_id),
                        "original_transaction_id": str(original_transaction_id) if original_transaction_id else None,
                    },
                ))
                db.session.flush()
            elif (
                Decimal(str(existing_allocation.amount)).quantize(_MONEY_QUANTUM) != normalized_amount
                or not isinstance(existing_allocation.allocation_metadata, dict)
                or existing_allocation.allocation_metadata.get("type") != "refund"
                or existing_allocation.allocation_metadata.get("refund_idempotency_key") != key
            ):
                raise MarketplaceInvoiceError(
                    "refund_idempotency_conflict",
                    "The refund transaction is already allocated with different invoice details.",
                )

            invoice_metadata = dict(invoice.invoice_metadata or {})
            invoice_metadata.pop("pending_refund", None)
            invoice.invoice_metadata = invoice_metadata
            cls.update_invoice_status_from_allocations(invoice)
            # The escrow transfer is already committed in WalletService.
            # Persist its invoice allocation before reporting refund success.
            db.session.commit()
            return {
                "invoice_id": str(invoice.id),
                "status": invoice.status,
                "refunded_amount": str(normalized_amount),
                "refund_transaction_id": str(existing_transaction.id),
                "already_processed": True,
            }

        invoice_metadata, pending_refund = cls._validate_refund_state(
            invoice,
            idempotency_key=key,
            amount=normalized_amount,
            currency=normalized_currency,
            reason=reason,
            initiated_by_user_id=initiated_by_user_id,
            original_transaction_id=original_transaction_id,
        )

        collected = Decimal("0")
        refunded = Decimal("0")
        for allocation in invoice.allocations:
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
        refundable = max(collected - refunded, Decimal("0"))
        if normalized_amount > refundable:
            raise MarketplaceInvoiceError(
                "refund_exceeds_eligible",
                "Refund amount exceeds the amount actually collected and not already refunded.",
            )

        if original_transaction_id is not None:
            try:
                original_id = uuid.UUID(str(original_transaction_id))
            except (ValueError, TypeError, AttributeError) as exc:
                raise MarketplaceInvoiceError(
                    "original_transaction_invalid",
                    "The original payment transaction reference is invalid.",
                ) from exc
            original_allocation = MarketplaceAllocation.query.filter_by(
                transaction_id=original_id,
                invoice_id=invoice.id,
            ).first()
            if (
                original_allocation is None
                or (
                    isinstance(original_allocation.allocation_metadata, dict)
                    and original_allocation.allocation_metadata.get("type") == "refund"
                )
            ):
                raise MarketplaceInvoiceError(
                    "original_transaction_mismatch",
                    "The referenced transaction is not a payment allocation for this invoice.",
                )

        wallet_service = WalletService()
        payer_account = wallet_service.account_repo.get_by_user_id(
            invoice.payer_user_id, invoice.currency
        )
        if (
            payer_account is None
            or str(payer_account.currency).upper() != invoice.currency
            or _status_value(payer_account.status) != "active"
            or bool(payer_account.is_frozen)
            or _status_value(payer_account.owner_type) != "user"
        ):
            raise MarketplaceInvoiceError(
                "payer_wallet_missing",
                "The payer Wallet account is not available for this refund.",
            )

        previous_invoice_status = (
            pending_refund.get("previous_status")
            if pending_refund
            else invoice.status
        )
        if invoice.status != "refund_pending":
            invoice.status = "refund_pending"
            invoice.invoice_metadata = {
                **invoice_metadata,
                "pending_refund": {
                    "idempotency_key": key,
                    "amount": str(normalized_amount),
                    "currency": normalized_currency,
                    "reason": str(reason or "")[:255],
                    "initiated_by_user_id": int(initiated_by_user_id),
                    "original_transaction_id": str(original_transaction_id) if original_transaction_id else None,
                    "previous_status": previous_invoice_status,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                },
            }
            # WalletService.transfer opens its own transaction and rolls back
            # caller-side reads. Persist this per-invoice refund gate first so
            # a different idempotency key cannot race against the same balance.
            db.session.commit()

        refund_metadata = {
            "marketplace_invoice_id": str(invoice.id),
            "service_code": invoice.service_code,
            "service_reference": invoice.service_reference,
            "settlement_timing": invoice.settlement_timing,
            "escrow_account_id": str(escrow.id),
            "escrow_service_type": invoice.service_code,
            "marketplace_refund": True,
            "refund_idempotency_key": key,
            "refund_reason": str(reason or "")[:255],
            "refund_initiated_by_user_id": int(initiated_by_user_id),
            "original_transaction_id": str(original_transaction_id) if original_transaction_id else None,
        }
        try:
            result = wallet_service.transfer(
                from_account_id=str(escrow.id),
                to_account_id=str(payer_account.id),
                amount=normalized_amount,
                currency=invoice.currency,
                client_request_id=refund_key,
                note=f"Marketplace refund for {invoice.service_reference}",
                metadata=refund_metadata,
                system_initiated=True,
            )
        except InsufficientBalanceError as exc:
            invoice = cls.get_invoice(invoice_id, for_update=True)
            invoice_metadata = dict(invoice.invoice_metadata or {})
            pending_refund = invoice_metadata.get("pending_refund") or {}
            if pending_refund.get("idempotency_key") == key:
                invoice_metadata.pop("pending_refund", None)
                invoice.invoice_metadata = invoice_metadata
                invoice.status = previous_invoice_status
                db.session.commit()
            raise MarketplaceInvoiceError(
                "escrow_insufficient_funds",
                "Service escrow has insufficient funds for this refund.",
            ) from exc
        except WalletNotFoundError as exc:
            invoice = cls.get_invoice(invoice_id, for_update=True)
            invoice_metadata = dict(invoice.invoice_metadata or {})
            pending_refund = invoice_metadata.get("pending_refund") or {}
            if pending_refund.get("idempotency_key") == key:
                invoice_metadata.pop("pending_refund", None)
                invoice.invoice_metadata = invoice_metadata
                invoice.status = previous_invoice_status
                db.session.commit()
            raise MarketplaceInvoiceError(
                "escrow_missing",
                "The service escrow account could not be found.",
            ) from exc
        except Exception as exc:
            logger.exception("Wallet refund failed for marketplace invoice %s", invoice.id)
            raise MarketplaceInvoiceError(
                "refund_unavailable",
                "Wallet could not complete the refund. Retry with the same refund idempotency key.",
            ) from exc

        if not isinstance(result, dict) or result.get("status") != "success" or not result.get("transaction_id"):
            raise MarketplaceInvoiceError(
                "refund_unverified",
                "Wallet did not return a completed refund transaction.",
            )
        try:
            refund_txn_id = uuid.UUID(str(result["transaction_id"]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise MarketplaceInvoiceError(
                "refund_unverified",
                "Wallet returned an invalid refund transaction reference.",
            ) from exc

        transaction = TransactionModel.query.filter_by(id=refund_txn_id).first()
        tx_metadata = (
            transaction.tx_metadata
            if transaction is not None and isinstance(transaction.tx_metadata, dict)
            else {}
        )
        if (
            transaction is None
            or _status_value(transaction.status) != "completed"
            or _status_value(transaction.tx_type) != "transfer"
            or Decimal(str(transaction.amount)).quantize(_MONEY_QUANTUM) != normalized_amount
            or str(transaction.currency).upper() != invoice.currency
            or transaction.user_id is None
            or int(transaction.user_id) != int(escrow.user_id or 0)
            or transaction.recipient_user_id is None
            or int(transaction.recipient_user_id) != int(invoice.payer_user_id)
            or str(transaction.client_request_id or "") != refund_key
            or tx_metadata.get("marketplace_invoice_id") != str(invoice.id)
            or tx_metadata.get("service_code") != invoice.service_code
            or tx_metadata.get("service_reference") != invoice.service_reference
            or tx_metadata.get("escrow_account_id") != str(escrow.id)
            or tx_metadata.get("escrow_service_type") != invoice.service_code
            or tx_metadata.get("refund_idempotency_key") != key
            or tx_metadata.get("refund_reason") != str(reason or "")[:255]
            or tx_metadata.get("original_transaction_id")
            != (str(original_transaction_id) if original_transaction_id else None)
            or int(tx_metadata.get("refund_initiated_by_user_id") or 0)
            != int(initiated_by_user_id)
        ):
            raise MarketplaceInvoiceError(
                "refund_unverified",
                "Wallet's canonical refund transaction does not match this invoice.",
            )

        db.session.add(MarketplaceAllocation(
            transaction_id=refund_txn_id,
            invoice_id=invoice.id,
            amount=normalized_amount,
            currency=invoice.currency,
            allocation_metadata={
                "type": "refund",
                "reason": str(reason or "")[:255],
                "refund_idempotency_key": key,
                "initiated_by_user_id": int(initiated_by_user_id),
                "original_transaction_id": str(original_transaction_id) if original_transaction_id else None,
            },
        ))
        db.session.flush()

        invoice_metadata = dict(invoice.invoice_metadata or {})
        invoice_metadata.pop("pending_refund", None)
        invoice.invoice_metadata = {
            **invoice_metadata,
            "last_refund": {
                "amount": str(normalized_amount),
                "reason": str(reason or "")[:255],
                "initiated_by": int(initiated_by_user_id),
                "idempotency_key": key,
                "at": datetime.now(timezone.utc).isoformat(),
            },
        }
        cls.update_invoice_status_from_allocations(invoice)
        # The escrow transfer is already committed in WalletService.
        # Persist the corresponding positive refund allocation before reporting success.
        db.session.commit()

        return {
            "invoice_id": str(invoice.id),
            "status": invoice.status,
            "refunded_amount": str(normalized_amount),
            "refund_transaction_id": str(refund_txn_id),
            "already_processed": bool(result.get("already_processed", False)),
        }

    @classmethod
    def update_invoice_status_from_allocations(cls, invoice: MarketplaceInvoice) -> None:
        """Recalculate invoice state from positive payment/refund allocations."""
        paid = Decimal("0")
        refunded = Decimal("0")
        for allocation in invoice.allocations:
            amount = Decimal(str(allocation.amount or 0))
            metadata = (
                allocation.allocation_metadata
                if isinstance(allocation.allocation_metadata, dict)
                else {}
            )
            if metadata.get("type") == "refund":
                refunded += amount
            else:
                paid += amount

        net_paid = max(paid - refunded, Decimal("0"))
        if net_paid >= Decimal(str(invoice.amount)):
            invoice.status = "paid"
            if not invoice.paid_at:
                invoice.paid_at = datetime.now(timezone.utc)
        elif refunded > 0 and net_paid <= Decimal("0"):
            invoice.status = "refunded"
        elif refunded > 0:
            invoice.status = "partially_refunded"
        elif net_paid > 0:
            invoice.status = "partially_paid"
        elif invoice.status in {"paid", "partially_paid", "partially_refunded"}:
            invoice.status = "due"
