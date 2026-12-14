"""
Redis-backed server-side sessions with a filesystem fallback.

Production sessions live in Redis because two Gunicorn workers must share login
state. A Redis outage must not sign every user out or block requests on a
multi-second socket timeout. This interface:

* writes every session to both Redis and a local filesystem store;
* reads Redis first and falls back to the filesystem copy on error or while the
  sessions circuit is open;
* deletes from both stores.

The filesystem store is per-container, so it preserves sessions for all workers
inside one web container. It does not share sessions across containers; the
deployment keeps a single web container, so that is the intended boundary.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import time

from cachelib.file import FileSystemCache
from flask_session._utils import total_seconds
from flask_session.redis import RedisSessionInterface

logger = logging.getLogger(__name__)

DEFAULT_CIRCUIT_SECONDS = 30.0


class ResilientRedisSessionInterface(RedisSessionInterface):
    """Redis sessions with dual-write and a filesystem read fallback."""

    def __init__(
        self,
        app,
        client,
        *,
        cache_dir: str | None = None,
        threshold: int = 20000,
        mode: int = 0o600,
        circuit_seconds: float = DEFAULT_CIRCUIT_SECONDS,
        **kwargs,
    ):
        super().__init__(app, client=client, **kwargs)
        directory = cache_dir or os.path.join(
            tempfile.gettempdir(), "afcon360_sessions"
        )
        os.makedirs(directory, exist_ok=True)
        self._fallback = FileSystemCache(
            cache_dir=directory,
            threshold=threshold,
            mode=mode,
            default_timeout=total_seconds(app.permanent_session_lifetime),
        )
        self._circuit_seconds = circuit_seconds
        self._down_until = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def _redis_available(self) -> bool:
        return time.monotonic() >= self._down_until

    def _mark_down(self, exc: Exception | None = None) -> None:
        with self._lock:
            self._down_until = max(
                self._down_until, time.monotonic() + self._circuit_seconds
            )
        if exc is not None:
            logger.warning(
                "Redis session store unavailable; using filesystem fallback: %s",
                exc,
            )

    def _mark_up(self) -> None:
        with self._lock:
            self._down_until = 0.0

    # ------------------------------------------------------------------
    def _retrieve_session_data(self, store_id: str):
        if self._redis_available():
            try:
                data = super()._retrieve_session_data(store_id)
                self._mark_up()
                if data is not None:
                    return data
            except Exception as exc:
                self._mark_down(exc)
        return self._fallback.get(store_id)

    def _delete_session(self, store_id: str) -> None:
        try:
            self._fallback.delete(store_id)
        except Exception:
            logger.warning("Filesystem session delete failed", exc_info=True)

        if not self._redis_available():
            return
        try:
            super()._delete_session(store_id)
            self._mark_up()
        except Exception as exc:
            self._mark_down(exc)

    def _upsert_session(self, session_lifetime, session, store_id: str) -> None:
        # Keep the filesystem copy current before touching Redis so a failure
        # mid-write still leaves a usable session behind.
        try:
            self._fallback.set(
                store_id,
                dict(session),
                timeout=total_seconds(session_lifetime),
            )
        except Exception:
            logger.warning("Filesystem session mirror write failed", exc_info=True)

        if not self._redis_available():
            return
        try:
            super()._upsert_session(session_lifetime, session, store_id)
            self._mark_up()
        except Exception as exc:
            self._mark_down(exc)
