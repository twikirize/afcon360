"""Contracts for the Redis rate-limiter storage fallback."""

import pytest
from flask import Flask
from flask_limiter import Limiter
from limits.storage import MemoryStorage

from app.utils.resilient_rate_limiter import (
    FallbackRateLimiterStorage,
    install_fallback_storage,
)

pytestmark = pytest.mark.no_database


class _BrokenStorage(MemoryStorage):
    def incr(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def get(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def get_expiry(self, *args, **kwargs):
        raise RuntimeError("redis down")

    def clear(self, *args, **kwargs):
        raise RuntimeError("redis down")


def test_increments_fall_back_to_memory_when_primary_fails():
    storage = FallbackRateLimiterStorage(
        "redis://unused:6379/0",
        primary=_BrokenStorage(),
        fallback=MemoryStorage(),
        circuit_seconds=30,
    )

    assert storage.incr("limits:test", 60) == 1
    assert storage.incr("limits:test", 60) == 2
    assert storage.get("limits:test") == 2
    assert storage.get_expiry("limits:test") > 0

    storage.clear("limits:test")
    assert storage.get("limits:test") == 0


def test_primary_counts_when_healthy():
    primary = MemoryStorage()
    storage = FallbackRateLimiterStorage(
        "redis://unused:6379/0",
        primary=primary,
        fallback=MemoryStorage(),
    )

    assert storage.incr("limits:test", 60) == 1
    assert storage.incr("limits:test", 60) == 2
    assert primary.get("limits:test") == 2


def test_install_replaces_initialised_limiter_storage_and_strategy():
    app = Flask(__name__)
    app.config["RATELIMIT_STORAGE_URI"] = "memory://"
    limiter = Limiter(key_func=lambda: "test-key", strategy="fixed-window")
    limiter.init_app(app)

    storage = install_fallback_storage(
        limiter,
        "redis://unused:6379/0",
        primary=MemoryStorage(),
        fallback=MemoryStorage(),
    )

    strategy = limiter._limiter
    assert strategy is not None
    assert limiter._storage is storage
    assert strategy.storage is storage
