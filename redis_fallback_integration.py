"""
Redis Fallback Integration for app/__init__.py

This file shows the exact changes needed to integrate the Redis fallback system
into the main application factory. Apply these changes to app/__init__.py.

CHANGES SUMMARY:
1. Add imports for redis_fallback and celery_db_broker
2. Initialize redis_fallback manager after Redis client configuration
3. Add fallback logic for cache, sessions, rate limiting
4. Add Celery database broker fallback when Redis circuit is open
5. Add health check endpoint for Redis fallback status
"""

# ============================================================================
# 1. ADD IMPORTS (after existing imports, around line 60)
# ============================================================================

# Add these imports:
from app.utils.redis_fallback import redis_fallback, CircuitState
from app.utils.celery_db_broker import get_database_broker, DatabaseBrokerTransport

# ============================================================================
# 2. INITIALIZE REDIS FALLBACK MANAGER (after Redis client configuration, around line 770)
# ============================================================================

# After this block:
#     if REDIS_AVAILABLE:
#         try:
#             redis_client.configure(redis_url)
#             redis_runtime_client = redis_client.client
#             redis_runtime_client.ping()
#             ...
#         except Exception as exc:
#             ...

# ADD THIS:
# Initialize Redis fallback manager with the configured client
if REDIS_AVAILABLE and redis_runtime_client:
    redis_fallback.circuit_breakers['general'].record_success()
    # Set up callbacks to log circuit state changes
    for name, cb in redis_fallback.circuit_breakers.items():
        cb.on_open = lambda n=name: logger.warning(f"Redis circuit OPEN for {n} - fallback active")
        cb.on_close = lambda n=name: logger.info(f"Redis circuit CLOSED for {n} - recovered")
        cb.on_half_open = lambda n=name: logger.info(f"Redis circuit HALF_OPEN for {n} - testing")
else:
    # Redis not available at startup - mark all circuits as open
    for cb in redis_fallback.circuit_breakers.values():
        cb._state = CircuitState.OPEN
    logger.warning("Redis unavailable at startup - all circuits OPEN, fallbacks active")

# ============================================================================
# 3. UPDATE CACHE INITIALIZATION WITH FALLBACK (around line 873)
# ============================================================================

# REPLACE this block:
# if _redis_available_for_cache:
#     cache.init_app(app, config={"CACHE_TYPE": "RedisCache", "CACHE_REDIS_URL": redis_url})
# else:
#     cache.init_app(app, config={"CACHE_TYPE": "SimpleCache"})

# WITH THIS:
# Initialize cache with Redis fallback support
if _redis_available_for_cache:
    cache.init_app(app, config={"CACHE_TYPE": "RedisCache", "CACHE_REDIS_URL": redis_url})
    # Wrap cache operations with fallback
    _original_cache_get = cache.get
    _original_cache_set = cache.set
    _original_cache_delete = cache.delete
    
    def cache_get_with_fallback(key):
        return redis_fallback.execute_with_fallback(
            'cache',
            lambda: _original_cache_get(key),
            lambda: redis_fallback.get_fallback_cache().get(key)
        )
    
    def cache_set_with_fallback(key, value, timeout=None):
        return redis_fallback.execute_with_fallback(
            'cache',
            lambda: _original_cache_set(key, value, timeout=timeout),
            lambda: redis_fallback.get_fallback_cache().set(key, value, timeout=timeout)
        )
    
    def cache_delete_with_fallback(key):
        return redis_fallback.execute_with_fallback(
            'cache',
            lambda: _original_cache_delete(key),
            lambda: redis_fallback.get_fallback_cache().delete(key)
        )
    
    cache.get = cache_get_with_fallback
    cache.set = cache_set_with_fallback
    cache.delete = cache_delete_with_fallback
else:
    cache.init_app(app, config={"CACHE_TYPE": "SimpleCache"})

# ============================================================================
# 4. UPDATE SESSION INITIALIZATION WITH FALLBACK (around line 864)
# ============================================================================

# REPLACE this block:
# if REDIS_AVAILABLE and redis_session_client and FLASK_SESSION_AVAILABLE:
#     app.config["SESSION_TYPE"] = "redis"
#     app.config["SESSION_REDIS"] = redis_session_client
#     Session(app)
# elif FLASK_SESSION_AVAILABLE:
#     app.config["SESSION_TYPE"] = "filesystem"
#     Session(app)
#     logging.warning("Using filesystem sessions - Redis not available")

# WITH THIS:
# Session with Redis fallback
if REDIS_AVAILABLE and redis_session_client and FLASK_SESSION_AVAILABLE:
    app.config["SESSION_TYPE"] = "redis"
    app.config["SESSION_REDIS"] = redis_session_client
    Session(app)
    # Wrap session interface for fallback
    _original_session_interface = app.session_interface
    
    class FallbackSessionInterface(_original_session_interface.__class__):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._fallback_store = redis_fallback.get_fallback_session_store()
        
        def get_session(self, *args, **kwargs):
            return redis_fallback.execute_with_fallback(
                'sessions',
                lambda: super().get_session(*args, **kwargs),
                lambda: self._fallback_store.get(kwargs.get('sid'))
            )
        
        def save_session(self, *args, **kwargs):
            return redis_fallback.execute_with_fallback(
                'sessions',
                lambda: super().save_session(*args, **kwargs),
                lambda: self._fallback_store.set(kwargs.get('session').sid, dict(kwargs.get('session')))
            )
        
        def delete_session(self, *args, **kwargs):
            return redis_fallback.execute_with_fallback(
                'sessions',
                lambda: super().delete_session(*args, **kwargs),
                lambda: self._fallback_store.delete(kwargs.get('sid'))
            )
    
    app.session_interface = FallbackSessionInterface()
elif FLASK_SESSION_AVAILABLE:
    app.config["SESSION_TYPE"] = "filesystem"
    Session(app)
    logging.warning("Using filesystem sessions - Redis not available")

# ============================================================================
# 5. UPDATE RATE LIMITER WITH FALLBACK (around line 879)
# ============================================================================

# AFTER: limiter.init_app(app)
# ADD THIS:
# Wrap rate limiter with fallback
_original_limiter_check = limiter._check_limit

def limiter_check_with_fallback(*args, **kwargs):
    return redis_fallback.execute_with_fallback(
        'rate_limit',
        lambda: _original_limiter_check(*args, **kwargs),
        lambda: redis_fallback.get_fallback_rate_limiter()._check_limit(*args, **kwargs)
    )

limiter._check_limit = limiter_check_with_fallback

# ============================================================================
# 6. CELERY DATABASE BROKER FALLBACK (in celery_app.py or create_app)
# ============================================================================

# In create_app, after all extensions initialized, add:
# Initialize database broker for Celery fallback
database_broker = get_database_broker(app)
# Make it available globally
app.config['DATABASE_BROKER'] = database_broker

# ============================================================================
# 7. ADD HEALTH CHECK ENDPOINT (after all routes registered)
# ============================================================================

# Add this route (e.g., after other health checks):
@app.route('/api/health/redis')
def redis_health_check():
    """Redis fallback health check endpoint."""
    from app.utils.redis_fallback import redis_fallback
    status = redis_fallback.get_status()
    status['redis_configured'] = bool(app.config.get('REDIS_URL'))
    status['timestamp'] = datetime.utcnow().isoformat() + 'Z'
    
    http_status = 200 if status['redis_available'] else 503
    return jsonify(status), http_status

# ============================================================================
# 8. CSP CONFIG WITH FALLBACK (around line 363)
# ============================================================================

# REPLACE publish_csp_strict_changed with fallback:
def publish_csp_strict_changed():
    """Notify all workers to re-read the flag. Silent no-op, never raises."""
    redis_fallback.execute_with_fallback(
        'csp_config',
        lambda: _publish_csp_strict_changed_redis(),
        lambda: None  # fallback: workers will read from DB on next request
    )

def _publish_csp_strict_changed_redis():
    from app.extensions import redis_client
    redis_client.publish(CSP_STRICT_CHANNEL, "CSP_STRICT_ENFORCE")

# ============================================================================
# 9. CSP SUBSCRIPTION WITH FALLBACK (around line 380)
# ============================================================================

# REPLACE _subscribe_csp_strict_changes with fallback:
def _subscribe_csp_strict_changes(app):
    """Background watcher with Redis fallback."""
    def _listen_with_fallback():
        while True:
            try:
                redis_fallback.execute_with_fallback(
                    'csp_config',
                    lambda: _listen_redis(app),
                    lambda: _poll_database(app)  # fallback: poll DB periodically
                )
            except Exception:
                pass
            time.sleep(30)  # Wait before retry
    
    import threading
    thread = threading.Thread(target=_listen_with_fallback, daemon=True, name="csp-config-watcher")
    thread.start()

def _listen_redis(app):
    from app.extensions import redis_client
    pubsub = redis_client.pubsub()
    pubsub.subscribe(CSP_STRICT_CHANNEL)
    
    with app.app_context():
        for message in pubsub.listen():
            try:
                if isinstance(message, dict) and message.get("type") == "message":
                    refresh_csp_strict_cache()
            except Exception:
                continue

def _poll_database(app):
    """Fallback: poll database for CSP config changes."""
    with app.app_context():
        refresh_csp_strict_cache()
    time.sleep(60)  # Poll every 60 seconds when Redis is down


# ============================================================================
# 10. CELERY APP UPDATE (in celery_app.py)
# ============================================================================

# In make_celery() function, add fallback broker configuration:
def make_celery(app=None):
    from app.config import Config
    from app.utils.redis_fallback import redis_fallback, CircuitState
    
    # Check if Redis circuit is open for Celery
    redis_healthy = redis_fallback.circuit_breakers['celery_broker'].state == CircuitState.CLOSED
    
    if redis_healthy:
        broker_url = Config.CELERY_BROKER_URL
        result_backend = Config.CELERY_RESULT_BACKEND
    else:
        # Use database fallback broker
        logger.warning("Celery using DATABASE fallback broker (Redis circuit open)")
        broker_url = 'sqlalchemy+postgresql://'
        result_backend = 'sqlalchemy+postgresql://'
    
    celery = Celery(
        "afcon360",
        broker=broker_url,
        backend=result_backend,
        include=[...],  # existing includes
    )
    
    if not redis_healthy:
        # Configure database transport
        celery.conf.update(
            broker_transport='app.utils.celery_db_broker.DatabaseTransport',
            broker_transport_options={'app': app},
        )
    
    # ... rest of existing configuration
    
    return celery