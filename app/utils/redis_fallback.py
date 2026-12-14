"""
Redis Fallback & Circuit Breaker System

Provides production-ready graceful degradation when Redis is unavailable.
Features:
- Circuit breaker pattern with automatic recovery
- Fallback implementations for all Redis-dependent features
- Database-backed broker option for Celery
- Health checks and monitoring
- Zero-downtime Redis failure handling
"""

import os
import logging
import threading
import time
from functools import wraps
from typing import Any, Callable, Optional, TypeVar
from datetime import datetime, timedelta

try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    redis = None
    REDIS_AVAILABLE = False

from flask import current_app, has_app_context
from app.extensions import db

logger = logging.getLogger(__name__)

T = TypeVar('T')


class CircuitState:
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Failing, reject calls
    HALF_OPEN = "half_open"  # Testing recovery


class RedisCircuitBreaker:
    """
    Circuit breaker for Redis operations.
    
    Transitions:
    - CLOSED -> OPEN: After `failure_threshold` consecutive failures
    - OPEN -> HALF_OPEN: After `recovery_timeout` seconds
    - HALF_OPEN -> CLOSED: After `success_threshold` consecutive successes
    - HALF_OPEN -> OPEN: On any failure
    """
    
    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout: int = 30,
        success_threshold: int = 2,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.success_threshold = success_threshold
        
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._success_count = 0
        self._last_failure_time: Optional[float] = None
        self._lock = threading.RLock()
        
        # Callbacks
        self.on_open: Optional[Callable[[], None]] = None
        self.on_close: Optional[Callable[[], None]] = None
        self.on_half_open: Optional[Callable[[], None]] = None
    
    @property
    def state(self) -> str:
        with self._lock:
            if self._state == CircuitState.OPEN:
                # Check if we should transition to half-open
                if (self._last_failure_time and 
                    time.time() - self._last_failure_time >= self.recovery_timeout):
                    self._state = CircuitState.HALF_OPEN
                    self._success_count = 0
                    if self.on_half_open:
                        try:
                            self.on_half_open()
                        except Exception:
                            pass
            return self._state
    
    def record_success(self):
        with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._success_count += 1
                if self._success_count >= self.success_threshold:
                    self._state = CircuitState.CLOSED
                    self._failure_count = 0
                    self._success_count = 0
                    if self.on_close:
                        try:
                            self.on_close()
                        except Exception:
                            pass
            elif self._state == CircuitState.CLOSED:
                self._failure_count = 0
    
    def record_failure(self):
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.time()
            
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._success_count = 0
                if self.on_open:
                    try:
                        self.on_open()
                    except Exception:
                        pass
            elif self._state == CircuitState.CLOSED:
                if self._failure_count >= self.failure_threshold:
                    self._state = CircuitState.OPEN
                    if self.on_open:
                        try:
                            self.on_open()
                        except Exception:
                            pass
    
    def can_execute(self) -> bool:
        return self.state != CircuitState.OPEN
    
    def reset(self):
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._success_count = 0
            self._last_failure_time = None


class RedisFallbackManager:
    """
    Central manager for Redis fallback operations.
    
    Provides:
    - Circuit breakers per Redis usage domain
    - Fallback implementations
    - Health status reporting
    - Automatic recovery
    """
    
    _instance: Optional['RedisFallbackManager'] = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        
        # Circuit breakers per domain
        self.circuit_breakers = {
            'cache': RedisCircuitBreaker('cache', failure_threshold=3, recovery_timeout=30),
            'sessions': RedisCircuitBreaker('sessions', failure_threshold=3, recovery_timeout=30),
            'rate_limit': RedisCircuitBreaker('rate_limit', failure_threshold=5, recovery_timeout=15),
            'celery_broker': RedisCircuitBreaker('celery_broker', failure_threshold=3, recovery_timeout=60),
            'celery_backend': RedisCircuitBreaker('celery_backend', failure_threshold=3, recovery_timeout=60),
            'socketio': RedisCircuitBreaker('socketio', failure_threshold=3, recovery_timeout=30),
            'csp_config': RedisCircuitBreaker('csp_config', failure_threshold=3, recovery_timeout=60),
            'general': RedisCircuitBreaker('general', failure_threshold=5, recovery_timeout=30),
        }
        
        # Fallback state
        self._redis_available = False
        self._last_health_check = 0
        self._health_check_interval = 10  # seconds
        self._health_check_lock = threading.Lock()
        
        # Fallback implementations
        self._cache_fallback = None
        self._session_fallback = None
        self._rate_limit_fallback = None
        
        # Setup callbacks
        for name, cb in self.circuit_breakers.items():
            cb.on_open = lambda n=name: self._on_circuit_open(n)
            cb.on_close = lambda n=name: self._on_circuit_close(n)
            cb.on_half_open = lambda n=name: self._on_circuit_half_open(n)
    
    def _on_circuit_open(self, name: str):
        logger.warning(f"Redis circuit breaker OPEN for {name} - activating fallback")
        self._redis_available = False
    
    def _on_circuit_close(self, name: str):
        logger.info(f"Redis circuit breaker CLOSED for {name} - Redis recovered")
        # Check if all critical circuits are closed
        critical = ['cache', 'sessions', 'rate_limit', 'celery_broker']
        if all(self.circuit_breakers[c].state == CircuitState.CLOSED for c in critical):
            self._redis_available = True
    
    def _on_circuit_half_open(self, name: str):
        logger.info(f"Redis circuit breaker HALF_OPEN for {name} - testing recovery")
    
    def check_redis_health(self, force: bool = False) -> bool:
        """
        Check Redis health with caching to avoid excessive checks.
        """
        now = time.time()
        with self._health_check_lock:
            if not force and (now - self._last_health_check) < self._health_check_interval:
                return self._redis_available
            
            self._last_health_check = now
            
            if not REDIS_AVAILABLE:
                self._redis_available = False
                return False
            
            try:
                from app.extensions import redis_client
                if redis_client._url:
                    client = redis_client.client
                    client.ping()
                    self._redis_available = True
                    return True
            except Exception as e:
                logger.debug(f"Redis health check failed: {e}")
            
            self._redis_available = False
            return False
    
    def is_healthy(self) -> bool:
        """Quick health check without pinging Redis."""
        return self._redis_available
    
    def execute_with_fallback(
        self,
        domain: str,
        operation: Callable[[], T],
        fallback: Callable[[], T],
        *,
        raise_on_failure: bool = False
    ) -> T:
        """
        Execute operation with circuit breaker and fallback.
        
        Args:
            domain: Circuit breaker domain name
            operation: Primary Redis operation
            fallback: Fallback function when circuit is open or operation fails
            raise_on_failure: If True, re-raise exception after fallback
        
        Returns:
            Result of operation or fallback
        """
        cb = self.circuit_breakers.get(domain, self.circuit_breakers['general'])
        
        if not cb.can_execute():
            logger.debug(f"Circuit open for {domain}, using fallback")
            return fallback()
        
        try:
            result = operation()
            cb.record_success()
            return result
        except Exception as e:
            cb.record_failure()
            logger.warning(f"Redis operation failed for {domain}: {e}, using fallback")
            try:
                return fallback()
            except Exception as fallback_error:
                logger.error(f"Fallback also failed for {domain}: {fallback_error}")
                if raise_on_failure:
                    raise
                # Return a safe default
                return self._get_safe_default(domain)
    
    def _get_safe_default(self, domain: str) -> Any:
        """Return safe default for domain when both primary and fallback fail."""
        defaults = {
            'cache': None,
            'sessions': {},
            'rate_limit': True,  # Allow request
            'celery_broker': None,
            'celery_backend': None,
            'socketio': None,
            'csp_config': False,
            'general': None,
        }
        return defaults.get(domain, None)
    
    def get_fallback_cache(self):
        """Get or create fallback cache implementation."""
        if self._cache_fallback is None:
            from flask_caching.backends.simplecache import SimpleCache
            self._cache_fallback = SimpleCache()
        return self._cache_fallback
    
    def get_fallback_session_store(self):
        """Get or create fallback session store."""
        if self._session_fallback is None:
            import tempfile
            import os
            
            class FilesystemSessionStore:
                def __init__(self):
                    self.path = os.path.join(tempfile.gettempdir(), 'afcon360_sessions')
                    os.makedirs(self.path, exist_ok=True)
                
                def _get_file(self, sid):
                    return os.path.join(self.path, f'session_{sid}')
                
                def get(self, sid):
                    try:
                        with open(self._get_file(sid), 'rb') as f:
                            import pickle
                            return pickle.load(f)
                    except Exception:
                        return None
                
                def set(self, sid, data, timeout=None):
                    try:
                        with open(self._get_file(sid), 'wb') as f:
                            import pickle
                            pickle.dump(data, f)
                        return True
                    except Exception:
                        return False
                
                def delete(self, sid):
                    try:
                        os.remove(self._get_file(sid))
                    except Exception:
                        pass
                
                def cleanup(self):
                    pass
            
            self._session_fallback = FilesystemSessionStore()
        return self._session_fallback
    
    def get_fallback_rate_limiter(self):
        """Get or create fallback rate limiter (in-memory)."""
        if self._rate_limit_fallback is None:
            from flask_limiter.util import get_remote_address
            from flask_limiter import Limiter
            
            self._rate_limit_fallback = Limiter(
                key_func=get_remote_address,
                default_limits=["2000 per day", "500 per hour"],
                storage_uri="memory://",
                strategy="fixed-window",
            )
        return self._rate_limit_fallback
    
    def reset_all(self) -> None:
        """Reset every circuit breaker and re-enable optimistic health."""
        for cb in self.circuit_breakers.values():
            cb.reset()
        self._redis_available = True
        self._last_health_check = 0

    def get_status(self) -> dict:
        """Get comprehensive status for monitoring."""
        return {
            'redis_available': self._redis_available,
            'circuits': {
                name: {
                    'state': cb.state,
                    'failure_count': cb._failure_count,
                    'success_count': cb._success_count,
                }
                for name, cb in self.circuit_breakers.items()
            },
            'fallbacks_active': {
                'cache': self.circuit_breakers['cache'].state != CircuitState.CLOSED,
                'sessions': self.circuit_breakers['sessions'].state != CircuitState.CLOSED,
                'rate_limit': self.circuit_breakers['rate_limit'].state != CircuitState.CLOSED,
                'celery_broker': self.circuit_breakers['celery_broker'].state != CircuitState.CLOSED,
            }
        }


# Global instance
redis_fallback = RedisFallbackManager()


def with_redis_fallback(domain: str, fallback_return: Any = None):
    """
    Decorator for functions that use Redis with automatic fallback.
    
    Usage:
        @with_redis_fallback('cache', fallback_return=None)
        def get_cached_data(key):
            return redis_client.get(key)
    """
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T:
            def operation():
                return func(*args, **kwargs)
            
            def fallback():
                return fallback_return
            
            return redis_fallback.execute_with_fallback(
                domain, operation, fallback, raise_on_failure=False
            )
        return wrapper
    return decorator


class DatabaseBackedBroker:
    """
    Database-backed message broker for Celery fallback.
    
    Uses PostgreSQL as a message queue when Redis is unavailable.
    Implements basic broker interface for Celery.
    
    Note: This is a simplified implementation for emergency fallback only.
    Not recommended for high-throughput production use.
    """
    
    def __init__(self, app=None):
        self.app = app
        self._queue_table_created = False
    
    def init_app(self, app):
        self.app = app
        with app.app_context():
            self._ensure_queue_table()
    
    def _ensure_queue_table(self):
        """Create queue table if not exists."""
        if self._queue_table_created:
            return
        
        try:
            from sqlalchemy import text
            db.session.execute(text("""
                CREATE TABLE IF NOT EXISTS celery_fallback_queue (
                    id BIGSERIAL PRIMARY KEY,
                    queue_name VARCHAR(255) NOT NULL,
                    message_body TEXT NOT NULL,
                    priority INTEGER DEFAULT 0,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    expires_at TIMESTAMP WITH TIME ZONE,
                    processed BOOLEAN DEFAULT FALSE,
                    worker_id VARCHAR(255)
                );
                CREATE INDEX IF NOT EXISTS idx_celery_queue_name 
                ON celery_fallback_queue(queue_name, processed, created_at);
            """))
            db.session.commit()
            self._queue_table_created = True
            logger.info("Created Celery fallback queue table")
        except Exception as e:
            logger.error(f"Failed to create fallback queue table: {e}")
            db.session.rollback()
    
    def publish(self, queue: str, message: dict, priority: int = 0, ttl: int = None):
        """Publish message to queue."""
        try:
            from sqlalchemy import text
            expires_at = None
            if ttl:
                expires_at = datetime.utcnow() + timedelta(seconds=ttl)
            
            db.session.execute(text("""
                INSERT INTO celery_fallback_queue (queue_name, message_body, priority, expires_at)
                VALUES (:queue, :message, :priority, :expires_at)
            """), {
                'queue': queue,
                'message': str(message),
                'priority': priority,
                'expires_at': expires_at,
            })
            db.session.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to publish to fallback queue: {e}")
            db.session.rollback()
            return False
    
    def consume(self, queue: str, worker_id: str = None, limit: int = 10):
        """Consume messages from queue."""
        try:
            from sqlalchemy import text
            if not worker_id:
                import socket
                worker_id = socket.gethostname()
            
            result = db.session.execute(text("""
                UPDATE celery_fallback_queue
                SET processed = TRUE, worker_id = :worker_id
                WHERE id IN (
                    SELECT id FROM celery_fallback_queue
                    WHERE queue_name = :queue
                      AND processed = FALSE
                      AND (expires_at IS NULL OR expires_at > NOW())
                    ORDER BY priority DESC, created_at ASC
                    LIMIT :limit
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING id, message_body, priority, created_at
            """), {
                'queue': queue,
                'worker_id': worker_id,
                'limit': limit,
            })
            db.session.commit()
            
            messages = []
            for row in result:
                import json
                try:
                    msg = json.loads(row.message_body)
                except Exception:
                    msg = row.message_body
                messages.append({
                    'id': row.id,
                    'body': msg,
                    'priority': row.priority,
                    'created_at': row.created_at,
                })
            return messages
        except Exception as e:
            logger.error(f"Failed to consume from fallback queue: {e}")
            db.session.rollback()
            return []
    
    def ack(self, message_ids: list):
        """Acknowledge processed messages (already marked in consume)."""
        # Messages are already marked as processed in consume
        pass
    
    def get_queue_stats(self) -> dict:
        """Get queue statistics."""
        try:
            from sqlalchemy import text
            result = db.session.execute(text("""
                SELECT queue_name, 
                       COUNT(*) FILTER (WHERE processed = FALSE) as pending,
                       COUNT(*) FILTER (WHERE processed = TRUE) as processed
                FROM celery_fallback_queue
                WHERE expires_at IS NULL OR expires_at > NOW()
                GROUP BY queue_name
            """))
            return {row.queue_name: {'pending': row.pending, 'processed': row.processed} for row in result}
        except Exception:
            return {}


def get_database_backed_broker(app=None):
    """Get or create database-backed broker instance."""
    if not hasattr(get_database_backed_broker, '_instance'):
        get_database_backed_broker._instance = DatabaseBackedBroker(app)
    elif app and not get_database_backed_broker._instance.app:
        get_database_backed_broker._instance.init_app(app)
    return get_database_backed_broker._instance


def create_redis_aware_celery_config(app):
    """
    Create Celery config that automatically falls back to database broker.
    
    Returns config dict with:
    - Primary Redis broker/backend if healthy
    - Database fallback broker/backend if Redis circuit is open
    """
    from app.utils.redis_fallback import redis_fallback
    
    redis_healthy = redis_fallback.circuit_breakers['celery_broker'].state == CircuitState.CLOSED
    
    if redis_healthy:
        return {
            'broker_url': app.config.get('CELERY_BROKER_URL'),
            'result_backend': app.config.get('CELERY_RESULT_BACKEND'),
            'broker_connection_retry_on_startup': True,
            'broker_connection_timeout': 5,
        }
    else:
        # Fallback to database-backed broker
        logger.warning("Celery using DATABASE fallback broker (Redis circuit open)")
        return {
            'broker_url': 'sqlalchemy+postgresql://',  # Will be resolved by custom broker
            'result_backend': 'sqlalchemy+postgresql://',
            'broker_transport': 'app.utils.redis_fallback.DatabaseBackedBroker',
            'broker_transport_options': {'app': app},
        }


# Health check endpoint data
def get_redis_fallback_status():
    """Get status for /health/redis endpoint."""
    return redis_fallback.get_status()