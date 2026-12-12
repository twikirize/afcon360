"""
Redis Health Check & Monitoring Endpoints

Adds /api/health/redis endpoint for monitoring Redis fallback status.
"""

from flask import Blueprint, jsonify, current_app
from datetime import datetime

from app.utils.redis_fallback import redis_fallback

redis_health_bp = Blueprint('redis_health', __name__, url_prefix='/api/health')


@redis_health_bp.route('/redis')
def redis_health():
    """
    Redis fallback health check endpoint.
    
    Returns:
    - 200: Redis fully available
    - 503: Redis unavailable, fallbacks active
    
    Response includes circuit breaker states and fallback status.
    """
    status = redis_fallback.get_status()
    status.update({
        'redis_configured': bool(current_app.config.get('REDIS_URL')),
        'timestamp': datetime.utcnow().isoformat() + 'Z',
        'environment': current_app.config.get('APP_ENV', 'unknown'),
    })
    
    # Determine overall health
    critical_circuits = ['cache', 'sessions', 'rate_limit', 'celery_broker']
    all_healthy = all(
        status['circuits'].get(c, {}).get('state') == 'closed' 
        for c in critical_circuits
    )
    
    http_status = 200 if all_healthy else 503
    
    # Add human-readable summary
    status['summary'] = {
        'redis_healthy': all_healthy,
        'fallbacks_active': any(
            status['circuits'].get(c, {}).get('state') != 'closed' 
            for c in critical_circuits
        ),
        'degraded_mode': not all_healthy,
    }
    
    return jsonify(status), http_status


@redis_health_bp.route('/redis/circuits')
def redis_circuits():
    """Detailed circuit breaker status."""
    status = redis_fallback.get_status()
    return jsonify(status)


@redis_health_bp.route('/redis/test')
def redis_test():
    """Test Redis connectivity and fallback."""
    from app.extensions import redis_client
    from app.utils.redis_fallback import redis_fallback
    
    results = {}
    
    # Test direct Redis connection
    if redis_client._url:
        try:
            client = redis_client.client
            start = datetime.utcnow()
            client.ping()
            latency = (datetime.utcnow() - start).total_seconds() * 1000
            results['direct_redis'] = {
                'status': 'ok',
                'latency_ms': round(latency, 2),
            }
            redis_fallback.circuit_breakers['general'].record_success()
        except Exception as e:
            results['direct_redis'] = {
                'status': 'failed',
                'error': str(e),
            }
            redis_fallback.circuit_breakers['general'].record_failure()
    else:
        results['direct_redis'] = {'status': 'not_configured'}
    
    # Test fallback cache
    try:
        fallback_cache = redis_fallback.get_fallback_cache()
        fallback_cache.set('health_test', 'ok', timeout=10)
        value = fallback_cache.get('health_test')
        results['fallback_cache'] = {
            'status': 'ok' if value == 'ok' else 'failed',
        }
    except Exception as e:
        results['fallback_cache'] = {'status': 'failed', 'error': str(e)}
    
    # Test database broker
    try:
        from app.utils.celery_db_broker import get_database_broker
        db_broker = get_database_broker(current_app)
        db_broker.publish('health_test', {'test': 'ok'})
        messages = db_broker.consume('health_test')
        results['database_broker'] = {
            'status': 'ok' if messages else 'empty',
            'messages_received': len(messages),
        }
    except Exception as e:
        results['database_broker'] = {'status': 'failed', 'error': str(e)}
    
    return jsonify({
        'tests': results,
        'circuits': redis_fallback.get_status()['circuits'],
        'timestamp': datetime.utcnow().isoformat() + 'Z',
    })


@redis_health_bp.route('/redis/reset-circuits', methods=['POST'])
def reset_circuits():
    """Manually reset all circuit breakers (admin only)."""
    # In production, add authentication check here
    redis_fallback.reset_all()
    return jsonify({
        'status': 'ok',
        'message': 'All circuit breakers reset',
        'timestamp': datetime.utcnow().isoformat() + 'Z',
    })


# Add reset_all method to RedisFallbackManager
def reset_all(self):
    """Reset all circuit breakers."""
    for cb in self.circuit_breakers.values():
        cb.reset()
    self._redis_available = True
    self._last_health_check = 0

# Monkey-patch the method
from app.utils.redis_fallback import RedisFallbackManager
RedisFallbackManager.reset_all = reset_all