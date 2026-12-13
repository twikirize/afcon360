# app/utils/singleflight.py
"""
Singleflight for hot cache reads.

When many concurrent requests miss the cache for the same key, only ONE
request performs the expensive computation (e.g. availability COUNT queries);
the rest wait for and reuse that single result instead of stampeding the DB.

Redis is only an optimization here. If it is absent or unreachable, compute
inline and preserve the canonical database result.
"""

import json
import logging

from app.extensions import redis_client

logger = logging.getLogger(__name__)


def singleflight_json(cache_key, compute_fn, ttl, *, lock_ttl=5, wait_timeout=2):
    """Return JSON-serialisable data, computing it when cache/lock is unavailable.

    Cache lookup, lock acquisition, and cache write are best-effort. The
    computation is never retried just because a Redis operation failed.
    """
    client = getattr(redis_client, "optional_cache_client", redis_client)
    if client is None:
        return compute_fn()

    try:
        cached = client.get(cache_key)
    except Exception as exc:
        logger.debug("Singleflight cache unavailable; computing inline: %s", exc)
        return compute_fn()

    if cached is not None:
        if isinstance(cached, bytes):
            cached = cached.decode("utf-8")
        return json.loads(cached)

    # A cache miss is not a reason to stall the request indefinitely. If the
    # distributed lock cannot be obtained, duplicate reads are acceptable.
    try:
        lock = client.lock(f"sf:{cache_key}", timeout=lock_ttl)
        acquired = lock.acquire(blocking=True, blocking_timeout=wait_timeout)
    except Exception as exc:
        logger.debug("Singleflight lock unavailable; computing inline: %s", exc)
        return compute_fn()

    if not acquired:
        return compute_fn()

    try:
        try:
            cached = client.get(cache_key)
        except Exception as exc:
            logger.debug("Singleflight recheck failed; computing inline: %s", exc)
            cached = None

        if cached is not None:
            if isinstance(cached, bytes):
                cached = cached.decode("utf-8")
            return json.loads(cached)

        data = compute_fn()
        try:
            client.setex(cache_key, ttl, json.dumps(data))
        except Exception as exc:
            logger.debug("Singleflight cache write skipped: %s", exc)
        return data
    finally:
        try:
            lock.release()
        except Exception:
            # The lock may have expired or Redis may have gone away. Its TTL
            # bounds any abandoned lock; a failed release must not break the
            # database-backed computation.
            logger.debug("Singleflight lock release skipped", exc_info=True)
