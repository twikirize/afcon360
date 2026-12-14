"""
app/utils/caching.py
Redis-only caching with SHA256 keys.

Fixed vulnerabilities:
- Removed in-memory _cache_store (not distributed)
- Never cache balance reads (always derive from ledger)
- Replaced MD5 with SHA256 for cache keys
"""

import json
import hashlib
import time
from functools import wraps
from typing import Any, Optional, Callable
import logging
import secrets

logger = logging.getLogger(__name__)


def _redis_cache_client():
    """Return the short-timeout optional Redis client, or None."""
    from app.extensions import redis_client

    return getattr(redis_client, "optional_cache_client", redis_client)


def get_cached(key: str, default: Any = None) -> Any:
    """
    Get value from Redis cache.
    
    Args:
        key: Cache key
        default: Default value if not found
        
    Returns:
        Cached value or default
    """
    try:
        client = _redis_cache_client()
        if client is None:
            return default
        value = client.get(key)
        if value:
            return json.loads(value)
    except Exception as e:
        logger.warning(f"Cache get error for key {key}: {e}")
    
    return default


def set_cached(key: str, value: Any, ttl: int = 300) -> bool:
    """
    Set value in Redis cache with TTL.
    
    Args:
        key: Cache key
        value: Value to cache
        ttl: Time to live in seconds
        
    Returns:
        True if successful, False otherwise
    """
    try:
        client = _redis_cache_client()
        if client is None:
            return False
        client.setex(key, ttl, json.dumps(value))
        return True
    except Exception as e:
        logger.error(f"Cache set error for key {key}: {e}")
        return False


def delete_cached(key: str) -> bool:
    """
    Delete value from Redis cache.
    
    Args:
        key: Cache key
        
    Returns:
        True if successful, False otherwise
    """
    try:
        client = _redis_cache_client()
        if client is None:
            return False
        client.delete(key)
        return True
    except Exception as e:
        logger.warning(f"Cache delete error for key {key}: {e}")
        return False


def invalidate_cache_pattern(pattern: str) -> int:
    """
    Invalidate cache keys matching pattern.
    
    Args:
        pattern: Pattern to match
        
    Returns:
        Number of keys invalidated
    """
    try:
        client = _redis_cache_client()
        if client is None:
            return 0
        keys = client.keys(f"*{pattern}*")
        if keys:
            count = client.delete(*keys)
            logger.info(f"Invalidated {count} cache keys matching pattern: {pattern}")
            return count
    except Exception as e:
        logger.warning(f"Cache pattern invalidation error: {e}")
    
    return 0


def generate_cache_key(func_name: str, *args, **kwargs) -> str:
    """
    Generate cache key from function name and arguments.
    
    Uses SHA256 instead of MD5 for better security.
    
    Args:
        func_name: Function name
        *args: Positional arguments
        **kwargs: Keyword arguments
        
    Returns:
        Cache key string
    """
    key_parts = [func_name]

    # Add args
    for arg in args:
        try:
            key_parts.append(str(arg))
        except:
            key_parts.append(repr(arg))

    # Add kwargs
    for k, v in sorted(kwargs.items()):
        try:
            key_parts.append(f"{k}:{v}")
        except:
            key_parts.append(f"{k}:{repr(v)}")

    key_string = "|".join(key_parts)
    # Use SHA256 instead of MD5
    return f"cache:{hashlib.sha256(key_string.encode()).hexdigest()}"


def cached_query(ttl: int = 300, key_prefix: str = ""):
    """
    Decorator for caching query results.
    
    WARNING: Never use this for balance queries.
    Balances must always be derived from ledger.
    
    Args:
        ttl: Time to live in seconds
        key_prefix: Prefix for cache key
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Generate cache key
            cache_key = f"{key_prefix}:{generate_cache_key(func.__name__, *args, **kwargs)}"

            # Try to get from cache
            cached_result = get_cached(cache_key)
            if cached_result is not None:
                logger.debug(f"Cache hit for {func.__name__}")
                return cached_result

            # Execute function and cache result
            result = func(*args, **kwargs)
            set_cached(cache_key, result, ttl)
            logger.debug(f"Cache miss for {func.__name__}, cached result")

            return result

        return wrapper

    return decorator


def cache_invalidate_on_change(invalidate_patterns: list):
    """
    Decorator to invalidate cache when function modifies data.
    
    Args:
        invalidate_patterns: List of patterns to invalidate
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            result = func(*args, **kwargs)

            # Invalidate cache patterns
            for pattern in invalidate_patterns:
                invalidated = invalidate_cache_pattern(pattern)
                if invalidated:
                    logger.info(f"Invalidated cache for pattern: {pattern}")

            return result

        return wrapper

    return decorator


def clear_cache():
    """Clear all cache from Redis."""
    try:
        client = _redis_cache_client()
        if client is None:
            logger.warning("Redis cache clear skipped; shared Redis unavailable")
            return
        client.flushdb()
        logger.info("Cache cleared")
    except Exception as e:
        logger.error(f"Cache clear error: {e}")


def with_cache_lock(key: str, ttl: int = 10):
    """
    Decorator to provide best-effort cache locking.

    Redis is an optimization for duplicate work, not the source of truth. If
    Redis is unavailable or another worker owns the lock, preserve the legacy
    fail-open behavior and execute the wrapped function exactly once. Only
    release a lock when this invocation acquired its unique token.
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            lock_key = f"lock:{key}"
            lock_token = secrets.token_urlsafe(24)
            client = None
            acquired = False

            try:
                client = _redis_cache_client()
                if client is not None:
                    acquired = bool(
                        client.set(lock_key, lock_token, nx=True, ex=ttl)
                    )
                if not acquired:
                    logger.warning(
                        "Could not acquire cache lock for key: %s; proceeding without it",
                        key,
                    )
            except Exception as exc:
                logger.warning(
                    "Cache lock unavailable for key %s; proceeding without it: %s",
                    key,
                    type(exc).__name__,
                )

            try:
                # Never retry the business function just because its own
                # execution raised; Redis failure must not duplicate side effects.
                return func(*args, **kwargs)
            finally:
                if acquired and client is not None:
                    try:
                        client.eval(
                            "if redis.call('get', KEYS[1]) == ARGV[1] "
                            "then return redis.call('del', KEYS[1]) "
                            "else return 0 end",
                            1,
                            lock_key,
                            lock_token,
                        )
                    except Exception:
                        logger.debug(
                            "Cache lock release deferred to TTL for key %s",
                            key,
                            exc_info=True,
                        )

        return wrapper

    return decorator

# ===== ACCOMMODATION-SPECIFIC CACHE HELPERS =====

def cache_property_detail(property_id: int, timeout: int = 300):
    """Decorator: cache property detail for 5 min, auto-keyed by ID."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            key = f'property_detail:{property_id}'
            result = get_cached(key)
            if result is None:
                result = f(*args, **kwargs)
                set_cached(key, result, timeout=timeout)
            return result
        return wrapper
    return decorator


def invalidate_property_cache(property_id: int):
    """Call whenever a property is updated/approved/rejected."""
    client = _redis_cache_client()
    if client is None:
        return
    try:
        client.delete(f'property_detail:{property_id}')
        client.delete_many(
            f'property_urgency:{property_id}',
            f'property_reviews:{property_id}',
        )
    except Exception:
        logger.warning("Property cache invalidation skipped", exc_info=True)


def get_or_set(key: str, fn, timeout: int = 300):
    """Generic read-through cache. Uses existing cache object."""
    result = get_cached(key)
    if result is None:
        result = fn()
        if result is not None:
            set_cached(key, result, timeout=timeout)
    return result

