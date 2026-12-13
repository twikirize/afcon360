"""
Redis cache backend with a process-local fallback.

The production cache is Redis, but a Redis outage must not turn every cached
read/write into a request-thread block or a hard failure. ``FallbackRedisCache``
keeps the Redis backend as the source of truth while maintaining a bounded
in-process ``SimpleCache`` mirror:

* writes go to both stores, so the fallback already has the last value when
  Redis disappears;
* reads prefer Redis and fall back to the mirror on error or while the cache
  circuit is open;
* a short circuit (default 15s) stops every request paying the Redis socket
  timeout during an outage;
* the fallback is per Gunicorn worker, so cache values can briefly diverge
  between workers during an outage. That is acceptable for cache data; durable
  state belongs in the database, not the cache.
"""

from __future__ import annotations

import logging
import threading
import time

from flask_caching.backends.base import BaseCache
from flask_caching.backends.rediscache import RedisCache
from flask_caching.backends.simplecache import SimpleCache

logger = logging.getLogger(__name__)

REDIS_SOCKET_TIMEOUT = 0.35
DEFAULT_CIRCUIT_SECONDS = 15.0


class FallbackRedisCache(BaseCache):
    """Flask-Caching backend that degrades to an in-process cache."""

    def __init__(
        self,
        primary: RedisCache | None,
        fallback: SimpleCache,
        *,
        key_prefix: str | None = None,
        circuit_seconds: float = DEFAULT_CIRCUIT_SECONDS,
    ):
        default_timeout = getattr(primary, "default_timeout", None) or 300
        super().__init__(default_timeout=default_timeout)
        self.primary = primary
        self.fallback = fallback
        self.key_prefix = key_prefix or ""
        self._circuit_seconds = circuit_seconds
        self._down_until = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @classmethod
    def factory(cls, app, config, args, kwargs):
        default_timeout = config.get("CACHE_DEFAULT_TIMEOUT", 300)
        key_prefix = config.get("CACHE_KEY_PREFIX")
        redis_url = config.get("CACHE_REDIS_URL")

        primary = None
        if redis_url:
            try:
                from redis import Redis

                client = Redis.from_url(
                    redis_url,
                    decode_responses=False,
                    socket_connect_timeout=REDIS_SOCKET_TIMEOUT,
                    socket_timeout=REDIS_SOCKET_TIMEOUT,
                    socket_keepalive=True,
                )
                primary = RedisCache(
                    host=client,
                    default_timeout=default_timeout,
                    key_prefix=key_prefix,
                )
            except Exception:
                logger.warning(
                    "Redis cache backend could not be constructed; "
                    "using process-local cache only",
                    exc_info=True,
                )

        fallback = SimpleCache(
            threshold=config.get("CACHE_THRESHOLD", 1000),
            default_timeout=default_timeout,
        )
        return cls(primary, fallback, key_prefix=key_prefix)

    # ------------------------------------------------------------------
    def _available(self) -> bool:
        return self.primary is not None and time.monotonic() >= self._down_until

    def _mark_down(self, exc: Exception | None = None) -> None:
        # ``noeviction`` rejects writes at maxmemory while reads still work.
        # Do not open the read circuit for an OOM write: the cache mirror has
        # the value and existing Redis entries remain readable.
        if exc is not None and "OOM" in str(exc):
            logger.warning(
                "Redis cache memory full (OOM); keeping reads on Redis and "
                "using the local mirror for this write: %s",
                exc,
            )
            return

        with self._lock:
            self._down_until = max(
                self._down_until, time.monotonic() + self._circuit_seconds
            )
        if exc is not None:
            logger.warning("Redis cache unavailable; using local fallback: %s", exc)

    def _mark_up(self) -> None:
        with self._lock:
            self._down_until = 0.0

    # ------------------------------------------------------------------
    def get(self, key):
        if self._available():
            try:
                value = self.primary.get(key)
                self._mark_up()
                if value is not None:
                    return value
            except Exception as exc:
                self._mark_down(exc)
        return self.fallback.get(key)

    def set(self, key, value, timeout=None, **kwargs):
        fallback_result = False
        try:
            fallback_result = self.fallback.set(key, value, timeout=timeout)
        except Exception:
            logger.warning("Local cache mirror write failed", exc_info=True)

        if not self._available():
            return fallback_result
        try:
            result = self.primary.set(key, value, timeout=timeout, **kwargs)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return fallback_result

    def add(self, key, value, timeout=None, **kwargs):
        # The mirror is best-effort; Redis remains authoritative while healthy.
        fallback_result = True
        try:
            fallback_result = self.fallback.add(key, value, timeout=timeout)
        except Exception:
            logger.warning("Local cache mirror add failed", exc_info=True)

        if not self._available():
            return fallback_result
        try:
            result = self.primary.add(key, value, timeout=timeout, **kwargs)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return fallback_result

    def delete(self, key):
        fallback_result = False
        try:
            fallback_result = self.fallback.delete(key)
        except Exception:
            logger.warning("Local cache mirror delete failed", exc_info=True)

        if not self._available():
            return fallback_result
        try:
            result = self.primary.delete(key)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return fallback_result

    def has(self, key):
        if self._available():
            try:
                value = self.primary.has(key)
                self._mark_up()
                return value
            except Exception as exc:
                self._mark_down(exc)
        return self.fallback.has(key)

    def get_many(self, *keys):
        keys = list(keys)
        if self._available():
            try:
                values = self.primary.get_many(*keys)
                self._mark_up()
                if all(value is not None for value in values):
                    return values
                return [
                    value if value is not None else self.fallback.get(key)
                    for key, value in zip(keys, values)
                ]
            except Exception as exc:
                self._mark_down(exc)
        return [self.fallback.get(key) for key in keys]

    def set_many(self, mapping, timeout=None, **kwargs):
        fallback_result = False
        try:
            fallback_result = self.fallback.set_many(mapping, timeout=timeout)
        except Exception:
            logger.warning("Local cache mirror set_many failed", exc_info=True)

        if not self._available():
            return fallback_result
        try:
            result = self.primary.set_many(mapping, timeout=timeout, **kwargs)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return fallback_result

    def delete_many(self, *keys):
        try:
            self.fallback.delete_many(*keys)
        except Exception:
            logger.warning("Local cache mirror delete_many failed", exc_info=True)

        if not self._available():
            return False
        try:
            result = self.primary.delete_many(*keys)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return False

    def clear(self):
        try:
            self.fallback.clear()
        except Exception:
            logger.warning("Local cache mirror clear failed", exc_info=True)

        if not self._available():
            return False
        try:
            result = self.primary.clear()
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            return False

    def inc(self, key, delta=1):
        if not self._available():
            value = self.fallback.get(key) or 0
            value += delta
            self.fallback.set(key, value)
            return value
        try:
            result = self.primary.inc(key, delta)
            self._mark_up()
            return result
        except Exception as exc:
            self._mark_down(exc)
            value = self.fallback.get(key) or 0
            value += delta
            self.fallback.set(key, value)
            return value

    def dec(self, key, delta=1):
        return self.inc(key, -delta)

    def get_dict(self, *keys):
        values = self.get_many(*keys)
        return dict(zip(keys, values))
