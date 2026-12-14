"""Socket.IO Redis manager that drops ephemeral broadcasts during an outage.

Flask-SocketIO's default ``RedisManager`` retries a failed publish twice and
logs an error for every emitted event. During a Redis outage, high-frequency GPS
and ride events can therefore stall worker threads and flood the logs.

This manager keeps Redis as the cross-worker transport while healthy, but opens
a short circuit on failure. Ephemeral broadcasts are dropped during that window
instead of blocking or logging per event. The client is expected to fall back to
HTTP polling for active ride/event state.
"""

from __future__ import annotations

import logging
import threading
import time

from socketio import RedisManager

logger = logging.getLogger(__name__)

DEFAULT_CIRCUIT_SECONDS = 30.0
DEFAULT_SOCKET_TIMEOUT = 0.5


class ResilientRedisManager(RedisManager):
    """Redis pub/sub manager with fail-fast publish and bounded logging."""

    def __init__(
        self,
        url: str,
        *,
        circuit_seconds: float = DEFAULT_CIRCUIT_SECONDS,
        redis_options: dict | None = None,
        **kwargs,
    ):
        options = dict(redis_options or {})
        options.setdefault("socket_connect_timeout", DEFAULT_SOCKET_TIMEOUT)
        options.setdefault("socket_timeout", DEFAULT_SOCKET_TIMEOUT)
        options.setdefault("socket_keepalive", True)
        options.setdefault("health_check_interval", 0)
        super().__init__(url, redis_options=options, **kwargs)
        self._circuit_seconds = circuit_seconds
        self._down_until = 0.0
        self._lock = threading.Lock()

    def _available(self) -> bool:
        return time.monotonic() >= self._down_until

    def _mark_down(self, exc: Exception) -> None:
        now = time.monotonic()
        with self._lock:
            was_available = now >= self._down_until
            self._down_until = max(self._down_until, now + self._circuit_seconds)
        if was_available:
            logger.warning(
                "Socket.IO Redis unavailable; dropping ephemeral broadcasts "
                "for %ss (exception_type=%s)",
                self._circuit_seconds,
                type(exc).__name__,
            )

    def _mark_up(self) -> None:
        with self._lock:
            was_down = self._down_until > 0
            self._down_until = 0.0
        if was_down:
            logger.info("Socket.IO Redis pub/sub recovered")

    def _publish(self, data):
        if not self._available():
            return None
        try:
            if not self.connected:
                self._redis_connect()
            result = self.redis.publish(self.channel, self.json.dumps(data))
            self._mark_up()
            return result
        except Exception as exc:
            self.connected = False
            self._mark_down(exc)
            return None

    def _redis_listen_with_retries(self):
        retry_sleep = 1
        subscribed = False
        while True:
            if not self._available():
                time.sleep(min(retry_sleep, 5))
                continue
            try:
                if not subscribed:
                    self._redis_connect()
                    self.pubsub.subscribe(self.channel)
                    subscribed = True
                    self._mark_up()
                yield from self.pubsub.listen()
            except Exception as exc:
                subscribed = False
                self.connected = False
                self._mark_down(exc)
                time.sleep(retry_sleep)
                retry_sleep = min(retry_sleep * 2, 60)
