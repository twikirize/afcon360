"""
Redis Health Check & Monitoring Endpoints

Adds /api/health/redis endpoint for monitoring Redis fallback status.

The endpoint performs a live, short-timeout ping. Circuit-breaker state alone
is not health: a breaker can still be closed for up to its failure threshold
while Redis is already unreachable. A live ping is the only truthful signal.
"""

import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify
from flask_login import current_user, login_required

from app.utils.redis_fallback import redis_fallback

redis_health_bp = Blueprint('redis_health', __name__, url_prefix='/api/health')


def _live_ping():
    """Ping Redis with the short-timeout client; never raise to the caller."""
    from app.extensions import redis_client

    client = redis_client.optional_cache_client
    if client is None:
        return False, None
    started = time.perf_counter()
    try:
        client.ping()
    except Exception:
        return False, None
    return True, round((time.perf_counter() - started) * 1000, 2)


def _is_privileged() -> bool:
    try:
        return bool(
            current_user.is_authenticated
            and (
                current_user.is_app_owner()
                or current_user.has_global_role('super_admin')
            )
        )
    except Exception:
        return False


@redis_health_bp.route('/redis')
def redis_health():
    """
    Redis health check endpoint.

    Returns:
    - 200: Redis responds to a live ping
    - 503: Redis is unavailable; cache/session/rate-limit fallbacks active
    """
    live, latency_ms = _live_ping()
    status = redis_fallback.get_status()
    status.update({
        'redis_configured': bool(current_app.config.get('REDIS_URL')),
        'live_ping': {'ok': live, 'latency_ms': latency_ms},
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'environment': current_app.config.get('APP_ENV', 'unknown'),
    })

    critical_circuits = ['cache', 'sessions', 'rate_limit', 'celery_broker']
    circuits_closed = all(
        status['circuits'].get(c, {}).get('state') == 'closed'
        for c in critical_circuits
    )
    healthy = bool(live and circuits_closed)

    status['summary'] = {
        'redis_healthy': healthy,
        'fallbacks_active': not healthy,
        'degraded_mode': not healthy,
    }

    return jsonify(status), (200 if healthy else 503)


@redis_health_bp.route('/redis/circuits')
def redis_circuits():
    """Detailed circuit breaker status (no connection details)."""
    return jsonify(redis_fallback.get_status())


@redis_health_bp.route('/redis/test')
def redis_test():
    """Read-only Redis connectivity and local fallback cache test."""
    live, latency_ms = _live_ping()
    results = {
        'direct_redis': {
            'status': 'ok' if live else 'failed',
            'latency_ms': latency_ms,
        }
    }

    try:
        fallback_cache = redis_fallback.get_fallback_cache()
        fallback_cache.set('health_test', 'ok', timeout=10)
        value = fallback_cache.get('health_test')
        results['fallback_cache'] = {
            'status': 'ok' if value == 'ok' else 'failed',
        }
    except Exception as exc:
        results['fallback_cache'] = {
            'status': 'failed',
            'error_type': type(exc).__name__,
        }

    return jsonify({
        'tests': results,
        'circuits': redis_fallback.get_status()['circuits'],
        'timestamp': datetime.now(timezone.utc).isoformat(),
    }), (200 if live else 503)


@redis_health_bp.route('/redis/reset-circuits', methods=['POST'])
@login_required
def reset_circuits():
    """Reset all circuit breakers (platform owner / super admin only)."""
    if not _is_privileged():
        return jsonify({'error': 'Unauthorized'}), 403

    redis_fallback.reset_all()
    return jsonify({
        'status': 'ok',
        'message': 'All circuit breakers reset',
        'timestamp': datetime.now(timezone.utc).isoformat(),
    })
