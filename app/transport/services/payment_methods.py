"""
Transport's read-only adapter to Wallet's marketplace payment capabilities.

Wallet is the sole authority for marketplace method availability. Transport
passes the transaction context and displays only the methods Wallet confirms
it can collect for those exact invoice terms. Transport does not maintain a
provider catalogue, infer readiness from Wallet top-up support, or decide
whether a payment method is operational.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional


def get_available_transport_payment_methods(
    user_id: Optional[int] = None,
    currency_code: Optional[str] = None,
    amount: Optional[Any] = None,
    payment_timing: str = "pay_on_completion",
    service_country_code: Optional[str] = None,
    payer_country_code: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Return the methods Wallet confirms are available for this Transport quote.

    MarketplaceInvoiceService returns only operational, configured methods
    that satisfy the invoice's currency, amount, country and timing. A returned
    method is therefore selectable; Transport does not re-run Wallet's KYC,
    PIN, balance, provider or integration checks.

    Wallet deliberately owns the meaning of "available". A payment provider
    that supports Wallet deposits but has no marketplace collection lifecycle
    must not appear as a Transport payment option.
    """
    if not currency_code:
        try:
            from app.transport.services.fare_service import CURRENCY_DEFAULT
            currency_code = str(CURRENCY_DEFAULT).strip().upper()
        except Exception:
            return []

    normalized_currency = str(currency_code or "").strip().upper()
    if not normalized_currency:
        return []

    try:
        normalized_amount = (
            Decimal(str(amount)) if amount is not None else None
        )
        if normalized_amount is not None and (
            not normalized_amount.is_finite() or normalized_amount <= 0
        ):
            return []
    except (InvalidOperation, TypeError, ValueError):
        return []

    try:
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceService,
        )

        wallet_methods = MarketplaceInvoiceService.list_available_methods(
            payer_user_id=int(user_id) if user_id is not None else None,
            currency=normalized_currency,
            amount=normalized_amount,
            settlement_timing=str(payment_timing or "pay_on_completion").strip().lower(),
            service_country_code=(
                str(service_country_code).strip().upper()
                if service_country_code else None
            ),
            payer_country_code=(
                str(payer_country_code).strip().upper()
                if payer_country_code else None
            ),
            service_code="transport",
        )
    except Exception:
        # A Wallet outage or configuration error must hide the payment
        # choices. Never fall back to a Transport-owned list or advertise a
        # method based on a different Wallet flow such as top-up/deposit.
        return []

    if not isinstance(wallet_methods, list):
        return []

    available: List[Dict[str, Any]] = []
    seen_codes = set()
    for item in wallet_methods:
        if not isinstance(item, dict):
            continue

        code = str(item.get("code") or "").strip().lower()
        label = str(item.get("label") or "").strip()
        if not code or not label or code in seen_codes:
            continue
        seen_codes.add(code)

        metadata = item.get("metadata")
        normalized_metadata = dict(metadata) if isinstance(metadata, dict) else {}
        # Preserve Wallet's payment requirements for the rider client. In
        # particular, deferred methods require explicit maximum-fare consent.
        normalized_metadata.update({
            "requires_fare_authorization": bool(
                item.get("requires_fare_authorization")
            ),
            "requires_transaction_pin": bool(
                item.get("requires_transaction_pin")
            ),
            "transaction_pin_configured": item.get(
                "transaction_pin_configured"
            ),
        })
        available.append({
            "code": code,
            "label": label,
            "status": "ready",
            "status_message": str(
                item.get("description") or "Available through Wallet"
            ),
            "category": str(item.get("category") or "digital"),
            "is_default": bool(item.get("default", False)),
            "onboarding_url": None,
            "balance": None,
            "gateway": item.get("gateway"),
            "metadata": normalized_metadata,
        })

    return available


def get_transport_payment_options(
    user_id: int,
    currency: str,
    amount: Any,
    settlement_timing: str = "pay_on_completion",
    service_country_code: Optional[str] = None,
    payer_country_code: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Explicit alias for Wallet-certified marketplace availability."""
    return get_available_transport_payment_methods(
        user_id=user_id,
        currency_code=currency,
        amount=amount,
        payment_timing=settlement_timing,
        service_country_code=service_country_code,
        payer_country_code=payer_country_code,
    )


def get_available_payment_methods(
    user_id: Optional[int] = None,
    wallet_currency_code: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Compatibility wrapper; Wallet remains the only source of truth."""
    return get_available_transport_payment_methods(
        user_id=user_id,
        currency_code=wallet_currency_code,
        payment_timing="pay_on_completion",
    )
