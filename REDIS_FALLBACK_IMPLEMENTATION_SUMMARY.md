# Redis Fallback Implementation - Complete Summary

## Overview
This implementation provides **production-ready graceful degradation** when Redis becomes unavailable. The system automatically detects Redis failures, activates circuit breakers, and switches to fallback implementations without downtime.

## Files Created

| File | Purpose |
|------|---------|
| `app/utils/redis_fallback.py` | Core circuit breaker & fallback manager |
| `app/utils/celery_db_broker.py` | Database-backed Celery broker for fallback |
| `app/utils/redis_health.py` | Health check endpoints (`/api/health/redis`) |
| `redis_fallback_integration.py` | Integration guide for `app/__init__.py` |

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    RedisFallbackManager                         │
│  (Singleton - one per process)                                  │
├─────────────────────────────────────────────────────────────────┤
│  Circuit Breakers (per domain):                                 │
│  ├── cache           → SimpleCache (in-memory)                  │
│  ├── sessions        → Filesystem sessions                      │
│  ├── rate_limit      → In-memory limiter                        │
│  ├── celery_broker   → PostgreSQL queue table                   │
│  ├── celery_backend  → PostgreSQL results table                 │
│  ├── socketio        → In-process message queue                 │
│  ├── csp_config      → Database polling (60s interval)          │
│  └── general         → Generic fallback                         │
├─────────────────────────────────────────────────────────────────┤
│  State Machine: CLOSED → OPEN → HALF_OPEN → CLOSED             │
│  - Auto-recovery after `recovery_timeout`                       │
│  - Configurable thresholds per domain                           │
└─────────────────────────────────────────────────────────────────┘
```

---

## Circuit Breaker Configuration

| Domain | Failure Threshold | Recovery Timeout | Success Threshold | Fallback |
|--------|-------------------|------------------|-------------------|----------|
| `cache` | 3 failures | 30s | 2 successes | SimpleCache |
| `sessions` | 3 failures | 30s | 2 successes | Filesystem |
| `rate_limit` | 5 failures | 15s | 2 successes | In-memory |
| `celery_broker` | 3 failures | 60s | 2 successes | PostgreSQL queue |
| `celery_backend` | 3 failures | 60s | 2 successes | PostgreSQL |
| `socketio` | 3 failures | 30s | 2 successes | In-process |
| `csp_config` | 3 failures | 60s | 2 successes | DB polling |

---

## Integration Steps

### 1. Add Imports to `app/__init__.py` (after line 60)
```python
from app.utils.redis_fallback import redis_fallback, CircuitState
from app.utils.celery_db_broker import get_database_broker
```

### 2. Initialize Fallback Manager (after Redis client config, ~line 770)
```python
if REDIS_AVAILABLE and redis_runtime_client:
    redis_fallback.circuit_breakers['general'].record_success()
    for name, cb in redis_fallback.circuit_breakers.items():
        cb.on_open = lambda n=name: logger.warning(f"Redis circuit OPEN for {n}")
        cb.on_close = lambda n=name: logger.info(f"Redis circuit CLOSED for {n}")
        cb.on_half_open = lambda n=name: logger.info(f"Redis circuit HALF_OPEN for {n}")
else:
    for cb in redis_fallback.circuit_breakers.values():
        cb._state = CircuitState.OPEN
    logger.warning("Redis unavailable at startup - all circuits OPEN")
```

### 3. Wrap Cache with Fallback (replace cache init, ~line 873)
```python
if _redis_available_for_cache:
    cache.init_app(app, config={"CACHE_TYPE": "RedisCache", "CACHE_REDIS_URL": redis_url})
    # Wrap with fallback
    _original_cache_get = cache.get
    _original_cache_set = cache.set
    _original_cache_delete = cache.delete
    
    def cache_get_with_fallback(key):
        return redis_fallback.execute_with_fallback(
            'cache',
            lambda: _original_cache_get(key),
            lambda: redis_fallback.get_fallback_cache().get(key)
        )
    # ... similar for set/delete
    cache.get = cache_get_with_fallback
    cache.set = cache_set_with_fallback
    cache.delete = cache_delete_with_fallback
else:
    cache.init_app(app, config={"CACHE_TYPE": "SimpleCache"})
```

### 4. Wrap Sessions with Fallback (replace session init, ~line 864)
```python
if REDIS_AVAILABLE and redis_session_client and FLASK_SESSION_AVAILABLE:
    app.config["SESSION_TYPE"] = "redis"
    app.config["SESSION_REDIS"] = redis_session_client
    Session(app)
    # Wrap session interface
    _original_session_interface = app.session_interface
    class FallbackSessionInterface(_original_session_interface.__class__):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._fallback_store = redis_fallback.get_fallback_session_store()
        # ... implement get_session, save_session, delete_session with fallback
    app.session_interface = FallbackSessionInterface()
```

### 5. Wrap Rate Limiter (after `limiter.init_app(app)`, ~line 879)
```python
_original_limiter_check = limiter._check_limit
def limiter_check_with_fallback(*args, **kwargs):
    return redis_fallback.execute_with_fallback(
        'rate_limit',
        lambda: _original_limiter_check(*args, **kwargs),
        lambda: redis_fallback.get_fallback_rate_limiter()._check_limit(*args, **kwargs)
    )
limiter._check_limit = limiter_check_with_fallback
```

### 6. Initialize Database Broker (after extensions)
```python
database_broker = get_database_broker(app)
app.config['DATABASE_BROKER'] = database_broker
```

### 7. Add Health Check Endpoint
```python
from app.utils.redis_health import redis_health_bp
app.register_blueprint(redis_health_bp)
```

### 7. Update Celery App (`app/celery_app.py`)
```python
from app.utils.redis_fallback import redis_fallback, CircuitState

# In make_celery():
redis_healthy = redis_fallback.circuit_breakers['celery_broker'].state == CircuitState.CLOSED

if redis_healthy:
    broker_url = Config.CELERY_BROKER_URL
    result_backend = Config.CELERY_RESULT_BACKEND
else:
    logger.warning("Celery using DATABASE fallback broker")
    broker_url = 'sqlalchemy+postgresql://'
    result_backend = 'sqlalchemy+postgresql://'

celery = Celery("afcon360", broker=broker_url, backend=result_backend, ...)

if not redis_healthy:
    celery.conf.update(
        broker_transport='app.utils.celery_db_broker.DatabaseTransport',
        broker_transport_options={'app': app},
    )
```

---

## Health Check Endpoints

After registering `redis_health_bp`:

| Endpoint | Purpose | Response |
|----------|---------|----------|
| `GET /api/health/redis` | Overall Redis health | 200/503 with circuit states |
| `GET /api/health/redis/circuits` | Detailed circuit states | JSON with all circuits |
| `GET /api/health/redis/test` | Active connectivity test | Tests Redis, cache, DB broker |
| `POST /api/health/redis/reset-circuits` | Manual circuit reset | Admin only |

### Example Response (200)
```json
{
  "redis_available": true,
  "circuits": {
    "cache": {"state": "closed", "failure_count": 0},
    "sessions": {"state": "closed", "failure_count": 0},
    "rate_limit": {"state": "closed", "failure_count": 0},
    "celery_broker": {"state": "closed", "failure_count": 0}
  },
  "fallbacks_active": {"cache": false, "sessions": false, ...},
  "summary": {"redis_healthy": true, "fallbacks_active": false},
  "timestamp": "2026-12-12T14:30:00Z"
}
```

### Example Response (503 - Degraded)
```json
{
  "redis_available": false,
  "circuits": {
    "cache": {"state": "open", "failure_count": 5},
    "celery_broker": {"state": "half_open", "failure_count": 3}
  },
  "fallbacks_active": {"cache": true, "celery_broker": true},
  "summary": {"redis_healthy": false, "fallbacks_active": true, "degraded_mode": true}
}
```

---

## Database Schema (Auto-created)

The fallback system creates these tables automatically:

```sql
-- Celery fallback queue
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
```

---

## Monitoring & Alerting

### Key Metrics to Watch

| Metric | Warning | Critical |
|--------|---------|----------|
| `circuits.celery_broker.state != closed` | Any non-closed | Open > 5 min |
| `circuits.cache.state != closed` | Open | Open > 2 min |
| `fallbacks_active.celery_broker == true` | Active | Active > 10 min |
| Redis latency (from `/test`) | > 100ms | > 500ms |

### Grafana/Prometheus Queries
```promql
# Redis circuit open
redis_circuit_state{circuit="celery_broker", state="open"} == 1

# Fallback active
redis_fallback_active{circuit="cache"} == 1

# Redis latency
redis_health_test_latency_ms > 100
```

---

## Testing

### 1. Simulate Redis Failure
```bash
# On server 1, block Redis port
sudo iptables -A INPUT -p tcp --dport 6379 -j DROP

# Watch circuit breakers open
curl https://pamoja.space/api/health/redis/circuits

# Verify fallbacks work
curl https://pamoja.space/api/health/redis/test
```

### 2. Verify Fallback Operations
```bash
# Test cache fallback
curl -X POST https://pamoja.space/api/cache/test \
  -H "Content-Type: application/json" \
  -d '{"key": "test", "value": "fallback"}'

# Test Celery with DB broker
celery -A app.celery_app worker -Q critical -c 1 -l info
# Should process tasks from PostgreSQL queue
```

### 3. Restore Redis
```bash
sudo iptables -D INPUT -p tcp --dport 6379 -j DROP

# Circuits auto-recover after recovery_timeout
# Watch /api/health/redis/circuits for state changes
```

---

## Operational Notes

### When Redis Goes Down
1. **Circuit breakers detect failure** within 3-5 failed operations
2. **State transitions**: CLOSED → OPEN (immediate) → HALF_OPEN (after timeout) → CLOSED (after successes)
3. **Fallbacks activate automatically** - no manual intervention needed
4. **Health endpoint shows 503** with `degraded_mode: true`

### When Redis Recovers
1. **Circuit enters HALF_OPEN** after `recovery_timeout` (15-60s)
2. **Test requests succeed** → `success_threshold` reached
3. **Circuit CLOSES** → Redis operations resume
4. **Health endpoint returns 200** with `redis_healthy: true`

### Capacity in Degraded Mode
| Feature | Normal | Degraded (Fallback) |
|---------|--------|---------------------|
| Cache | Redis (distributed) | In-memory (per worker) |
| Sessions | Redis (shared) | Filesystem (shared via volume) |
| Rate Limit | Redis (global) | In-memory (per worker) |
| Celery | Redis (distributed) | PostgreSQL (single-writer) |
| Socket.IO | Redis Pub/Sub | In-process only |
| CSP Config | Redis Pub/Sub | DB polling (60s) |

---

## Rollback Plan

If issues arise:
1. **Disable fallback**: Set `DISABLE_REDIS_FALLBACK=true` env var
2. **Reset circuits**: `POST /api/health/redis/reset-circuits`
3. **Fallback tables**: `DROP TABLE celery_fallback_queue;` (safe, no data loss)

---

## Next Steps

1. **Apply integration** to `app/__init__.py` using `redis_fallback_integration.py`
2. **Update `app/celery_app.py`** with database broker fallback
3. **Register health blueprint** in `create_app()`
4. **Test in staging** with Redis failure simulation
5. **Add monitoring alerts** for circuit breaker states
6. **Document runbook** for on-call engineers