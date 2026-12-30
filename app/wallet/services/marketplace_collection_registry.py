"""Wallet-owned registry for verified marketplace collection integrations.

Adapters are registered by Wallet integration modules, not marketplace
service modules. An adapter must expose:
  * is_available(**invoice_context) -> bool
  * collect_invoice(invoice_id=..., attempt_id=..., idempotency_key=..., ...) -> mapping
  * verify_collection(invoice=..., attempt=..., transaction=..., ...) -> bool
  * verify_terminal_outcome(invoice=..., attempt=..., status=..., ...) -> bool

A provider attempt is not terminal merely because a callback or caller says
failed/cancelled/expired. The adapter must independently verify that outcome
with the provider before Wallet releases the invoice for a new attempt.
The adapter must create/verify the canonical Wallet transaction and finalize
the invoice through MarketplaceInvoiceService.complete_payment_attempt().
The registry is process-local. Every web/API/worker process that performs
marketplace discovery or collection must register the same adapter during app
startup. Do not register adapters from Transport, Accommodation, Events or
Tourism code, and do not register a method until its provider callback,
idempotency and reconciliation path is tested.
"""
from threading import RLock
from typing import Any, Dict, Optional


class MarketplaceCollectionIntegrationRegistry:
    _integrations: Dict[str, Any] = {}
    _lock = RLock()

    @classmethod
    def register(cls, method_id: str, adapter: Any, *, replace: bool = False) -> None:
        key = str(method_id or "").strip().lower()
        if not key or key in {"wallet", "cash"}:
            raise ValueError("A non-empty external marketplace method id is required")
        if not callable(getattr(adapter, "is_available", None)):
            raise TypeError("Marketplace collection adapter must implement is_available")
        if not callable(getattr(adapter, "collect_invoice", None)):
            raise TypeError("Marketplace collection adapter must implement collect_invoice")
        if not callable(getattr(adapter, "verify_collection", None)):
            raise TypeError(
                "Marketplace collection adapter must implement verify_collection"
            )
        if not callable(getattr(adapter, "verify_terminal_outcome", None)):
            raise TypeError(
                "Marketplace collection adapter must implement verify_terminal_outcome"
            )
        with cls._lock:
            if key in cls._integrations and not replace:
                raise ValueError(f"Marketplace collection integration already registered: {key}")
            cls._integrations[key] = adapter

    @classmethod
    def unregister(cls, method_id: str) -> None:
        key = str(method_id or "").strip().lower()
        with cls._lock:
            cls._integrations.pop(key, None)

    @classmethod
    def get(cls, method_id: str) -> Optional[Any]:
        key = str(method_id or "").strip().lower()
        with cls._lock:
            return cls._integrations.get(key)

    @classmethod
    def is_registered(cls, method_id: str) -> bool:
        return cls.get(method_id) is not None

    @classmethod
    def registered_method_ids(cls):
        with cls._lock:
            return tuple(sorted(cls._integrations))
