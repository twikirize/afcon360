"""Wallet-owned registry for verified marketplace collection integrations.

Adapters are registered by Wallet integration modules, not marketplace
service modules. An adapter must expose:
  * is_available(**invoice_context) -> bool
  * collect_invoice(invoice_id=..., request_id=...) -> mapping

The adapter must create/verify the canonical Wallet transaction and finalize
the invoice through MarketplaceInvoiceService.complete_payment_attempt().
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
