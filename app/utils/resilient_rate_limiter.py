"""Rate-limit storage with a Redis primary and in-memory fallback.

Flask-Limiter creates its storage during ``Limiter.init_app``. Replacing that
storage afterwards is the supported way to keep rate limiting available when
Redis is temporarily unreachable without changing the global limiter setup.

The circuit breaker marks Redis down for ``circuit_seconds`` after a failure so
requests do not pay a connection timeout on every attempt. Counters written to
the fallback are process-local; that is a deliberate availability trade-off
over failing requests.
"""

from __future__ import annotations

import logging
import threading
import time

from limits.storage import MemoryStorage, RedisStorage, Storage

logger = logging.getLogger(__name__)

DEFAULT_CIRCUIT_SECONDS = 15.0


class FallbackRateLimiterStorage(Storage):
    """Use Redis when healthy, otherwise count in process memory."""

    def __init__(
        self,
        primary_uri: str | None,
        fallback_uri: str = "memory://",
        *,
        circuit_seconds: float = DEFAULT_CIRCUIT_SECONDS,
        primary: Storage | None = None,
        fallback: Storage | None = None,
        **options,
    ) -> None:
        super().__init__(uri=primary_uri)
        self.primary_uri = primary_uri
        self.fallback_uri = fallback_uri
        self.circuit_seconds = max(float(circuit_seconds), 0.0)
        self._lock = threading.Lock()
        self._down_until = 0.0
        self._primary: Storage | None = primary
        self._fallback: Storage = fallback if fallback is not None else MemoryStorage()

        if self._primary is None and primary_uri:
            try:
                candidate = RedisStorage(primary_uri, **options)
                if not candidate.check():
                    raise RuntimeError("Redis health check failed")
                self._primary = candidate
            except Exception as exc:  # noqa: BLE001 - availability boundary
                logger.warning(
                    "Rate limiter Redis storage unavailable; using in-memory fallback: %s",
                    exc,
                )
                self._primary = None
                self._down_until = time.monotonic() + self.circuit_seconds

    @property
    def base_exceptions(self) -> tuple[type[Exception], ...]:
        return (Exception,)

    def _available(self) -> bool:
        return self._primary is not None and time.monotonic() >= self._down_until

    def _mark_down(self, exc: Exception) -> None:
        with self._lock:
            self._down_until = max(
                self._down_until, time.monotonic() + self.circuit_seconds
            )
        logger.warning(
            "Rate limiter Redis unavailable; using in-memory fallback: %s", exc
        )

    def _mark_up(self) -> None:
        with self._lock:
            self._down_until = 0.0

    def incr(self, key: str, expiry: int, amount: int = 1) -> int:
        fallback = self._fallback
        fallback_result = fallback.incr(key, expiry, amount)
        primary = self._primary
        if primary is None or not self._available():
            return int(fallback_result)
        try:
            result = primary.incr(key, expiry, amount)
            self._mark_up()
            return int(result)
        except Exception as exc:  # noqa: BLE001 - fall back on any backend error
            self._mark_down(exc)
            return int(fallback_result)

    def get(self, key: str) -> int:
        fallback = self._fallback
        primary = self._primary
        if primary is None or not self._available():
            return int(fallback.get(key) or 0)
        try:
            return int(primary.get(key) or 0)
        except Exception as exc:  # noqa: BLE001
            self._mark_down(exc)
            return int(fallback.get(key) or 0)

    def get_expiry(self, key: str) -> float:
        fallback = self._fallback
        primary = self._primary
        if primary is None or not self._available():
            return float(fallback.get_expiry(key))
        try:
            return float(primary.get_expiry(key))
        except Exception as exc:  # noqa: BLE001
            self._mark_down(exc)
            return float(fallback.get_expiry(key))

    def clear(self, key: str) -> None:
        self._fallback.clear(key)
        primary = self._primary
        if primary is None or not self._available():
            return
        try:
            primary.clear(key)
            self._mark_up()
        except Exception as exc:  # noqa: BLE001
            self._mark_down(exc)

    def check(self) -> bool:
        primary = self._primary
        if primary is not None and self._available():
            try:
                if primary.check():
                    return True
            except Exception:  # noqa: BLE001
                pass
        try:
            return bool(self._fallback.check())
        except Exception:  # noqa: BLE001
            return False

    def reset(self) -> None:
        if self._primary is not None:
            try:
                self._primary.reset()
            except Exception:  # noqa: BLE001
                pass
        self._fallback.reset()
        self._mark_up()


def create_fallback_rate_limiter_storage(
    redis_uri: str,
    fallback_uri: str = "memory://",
    **options,
) -> FallbackRateLimiterStorage:
    """Build the Redis-primary storage used by the application limiter."""
    return FallbackRateLimiterStorage(redis_uri, fallback_uri, **options)


def install_fallback_storage(
    limiter,
    redis_uri: str,
    fallback_uri: str = "memory://",
    **options,
) -> FallbackRateLimiterStorage:
    """Replace an initialised limiter's storage with the fallback storage.

    ``Limiter.init_app`` builds the storage and the strategy object, so both
    must be updated after initialisation for the fallback to take effect.
    """
    storage = create_fallback_rate_limiter_storage(redis_uri, fallback_uri, **options)
    limiter._storage = storage  # noqa: SLF001 - required by Flask-Limiter API
    active_strategy = getattr(limiter, "_limiter", None)
    if active_strategy is not None and hasattr(active_strategy, "storage"):
        active_strategy.storage = storage
    return storage
