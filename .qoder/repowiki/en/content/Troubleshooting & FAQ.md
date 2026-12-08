# Troubleshooting & FAQ

<cite>
**Referenced Files in This Document**
- [README.md](file://README.md)
- [app.py](file://app.py)
- [docker-compose.yml](file://docker-compose.yml)
- [Dockerfile.production](file://Dockerfile.production)
- [app/config.py](file://app/config.py)
- [app/extensions.py](file://app/extensions.py)
- [app/celery_app.py](file://app/celery_app.py)
- [app/__init__.py](file://app/__init__.py)
- [app/api/health.py](file://app/api/health.py)
- [app/utils/database_timezone.py](file://app/utils/database_timezone.py)
- [app/utils/db_retry.py](file://app/utils/db_retry.py)
- [scripts/ci/redis_socketio_runtime_smoke.py](file://scripts/ci/redis_socketio_runtime_smoke.py)
- [BACKLOG.md](file://BACKLOG.md)
</cite>

## Table of Contents
1. [Introduction](#introduction)
2. [Project Structure](#project-structure)
3. [Core Components](#core-components)
4. [Architecture Overview](#architecture-overview)
5. [Detailed Component Analysis](#detailed-component-analysis)
6. [Dependency Analysis](#dependency-analysis)
7. [Performance Considerations](#performance-considerations)
8. [Troubleshooting Guide](#troubleshooting-guide)
9. [Conclusion](#conclusion)
10. [Appendices](#appendices)

## Introduction
This document is a practical troubleshooting and FAQ guide for the Pamoja platform. It focuses on diagnosing and resolving common setup, runtime, performance, and operational issues across Flask, PostgreSQL, Redis, Celery, Docker, background tasks, and real-time features. It also provides monitoring guidance, escalation paths, known limitations, and references to repository scripts and configuration that support diagnosis.

The platform uses:
- Flask application factory with layered environment configuration
- PostgreSQL as the primary database
- Redis for caching, sessions, rate limiting, Celery transport, and optional Socket.IO messaging
- Celery workers and beat scheduler for background jobs
- Docker Compose services for local and containerized operations

## Project Structure
Pamoja organizes its code by domain modules under `app`, with shared infrastructure such as configuration, extensions, Celery app, health endpoints, utilities, and production console streaming. Operational artifacts include Docker Compose, production Dockerfile, CI smoke tests, and documentation.

```mermaid
graph TB
A["Flask App<br/>app/__init__.py"] --> B["Configuration<br/>app/config.py"]
A --> C["Extensions<br/>app/extensions.py"]
A --> D["Health API<br/>app/api/health.py"]
A --> E["Celery App<br/>app/celery_app.py"]
A --> F["Database Timezone Guard<br/>app/utils/database_timezone.py"]
A --> G["DB Retry Utilities<br/>app/utils/db_retry.py"]
H["Docker Compose<br/>docker-compose.yml"] --> I["PostgreSQL"]
H --> J["Redis"]
H --> K["Web (Gunicorn)<br/>app.py"]
H --> L["Celery Worker"]
H --> M["Celery Beat"]
N["Production Dockerfile<br/>Dockerfile.production"] --> K
O["CI Smoke Test<br/>scripts/ci/redis_socketio_runtime_smoke.py"] --> J
O --> D
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-340](file://app/config.py#L230-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [app/utils/database_timezone.py:30-48](file://app/utils/database_timezone.py#L30-L48)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)

**Section sources**
- [README.md:61-203](file://README.md#L61-L203)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)

## Core Components
- Application entry point and startup logging are handled by `app.py` and `app/__init__.py`. The factory loads layered `.env` files, validates secrets, configures SQLAlchemy, Redis, rate limiting, caching, and Socket.IO.
- Configuration lives in `app/config.py`, including database URLs, Redis URLs, session storage, rate limits, module flags, and production validation.
- Extensions (`app/extensions.py`) initialize SQLAlchemy, migrations, login manager, CSRF, mail, limiter, cache, and a lazy Redis client.
- Health endpoints (`app/api/health.py`) provide liveness (`/api/health/ping`) and readiness (`/api/health/ready`) checks used by Docker and Nginx.
- Celery app (`app/celery_app.py`) configures broker/backend, periodic schedules, queue routing, worker pool defaults, and task context binding.
- Database timezone enforcement (`app/utils/database_timezone.py`) asserts UTC on new connections.
- DB retry utilities (`app/utils/db_retry.py`) handle deadlocks and transient errors with exponential backoff.

**Section sources**
- [app.py:1-168](file://app.py#L1-L168)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-340](file://app/config.py#L230-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [app/utils/database_timezone.py:30-48](file://app/utils/database_timezone.py#L30-L48)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)

## Architecture Overview
The runtime stack consists of:
- Web process (Flask/Gunicorn or dev server)
- PostgreSQL database
- Redis store for cache, sessions, rate limiting, Celery broker/backend, and optional Socket.IO message queue
- Celery worker(s) and beat scheduler
- Optional Nginx reverse proxy

```mermaid
graph TB
subgraph "Runtime"
W["Web Process<br/>Flask + Gunicorn"]
PG["PostgreSQL"]
R["Redis"]
CW["Celery Worker"]
CB["Celery Beat"]
NG["Nginx (optional)"]
end
NG --> W
W --> PG
W --> R
CW --> R
CB --> R
W --> |Socket.IO| R
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

## Detailed Component Analysis

### Setup Issues: Python Dependencies, PostgreSQL, Redis, Docker
Symptoms and resolutions:
- Python dependency conflicts
  - Ensure Python 3.10+ and install from `requirements.txt`. Use an isolated virtual environment.
  - Validate environment selection via `APP_ENV` and `FLASK_ENV`; layered `.env` loading is controlled by `app/config.py`.
- PostgreSQL connection failures
  - Verify `DATABASE_URL` or `DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASS`.
  - Confirm the database is reachable and schema is migrated. Use Alembic commands documented in README.
  - Check UTC enforcement; new connections assert UTC via `app/utils/database_timezone.py`.
- Redis connectivity problems
  - Confirm `REDIS_URL` and that Redis is running.
  - In deployed environments, Redis is required; startup will fail if unavailable.
  - Use the CI smoke test to validate Redis-backed sessions, rate limiting, Socket.IO fanout, and Celery broker connectivity.
- Docker container failures
  - Inspect service logs with `docker compose logs -f <service>`.
  - Ensure healthchecks pass: `/api/health/ping` and `/api/health/ready`.
  - Production image installs system dependencies including `netcat-openbsd` for readiness checks.

```mermaid
flowchart TD
Start(["Start Services"]) --> Env["Load .env layers<br/>app/config.py"]
Env --> DB["Validate DATABASE_URL<br/>app/config.py"]
DB --> PGCheck{"PostgreSQL reachable?"}
PGCheck --> |No| FixPG["Fix credentials / network / migration"]
PGCheck --> |Yes| RedisCheck{"Redis reachable?"}
RedisCheck --> |No| FixRedis["Fix REDIS_URL / network / auth"]
RedisCheck --> |Yes| Health["Run health checks<br/>/api/health/ping, /api/health/ready"]
Health --> OK["Services ready"]
FixPG --> Health
FixRedis --> Health
```

**Diagram sources**
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

**Section sources**
- [README.md:204-314](file://README.md#L204-L314)
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/utils/database_timezone.py:30-48](file://app/utils/database_timezone.py#L30-L48)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)

### Runtime Errors: Flask, Database Queries, Background Tasks, Real-Time
Common symptoms and diagnostics:
- Flask application errors
  - Startup logs print resolved environment, database URI source, Redis status, host/port.
  - If Redis is required but unreachable, startup fails closed in deployed mode.
- Database query failures
  - Deadlocks and transient errors are retried automatically using `app/utils/db_retry.py`.
  - Connection-level issues may be masked by retries; inspect logs for retry warnings and final exceptions.
- Background task issues
  - Celery worker pool defaults differ by platform; Windows uses threads, Linux/macOS uses prefork.
  - Periodic tasks are scheduled in `app/celery_app.py`; check queue routing and task timeouts.
  - Broker connection retry on startup prevents immediate failure when Redis is not yet up.
- Real-time communication problems
  - Socket.IO runs single-process unless a monkey-patched gevent event loop is configured.
  - Cross-worker emit fan-out requires a Redis message queue; without it, emits reach only the originating worker.
  - The CI smoke test verifies Redis-backed Socket.IO manager and cross-instance fanout.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Web as "Flask Web"
participant DB as "PostgreSQL"
participant Cache as "Redis"
participant Celery as "Celery Worker"
Client->>Web : HTTP Request
Web->>DB : Query (retry_on_deadlock)
DB-->>Web : Result or Error
Web->>Cache : Session/Rate Limit/Cache
alt Task Required
Web->>Celery : Enqueue Task
Celery->>Cache : Read Broker/Backend
Celery-->>Web : Task Result (async)
end
Web-->>Client : Response
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)

### Performance Troubleshooting: Slow Queries, Memory Leaks, Resource Utilization
Techniques:
- Slow queries
  - Per-request DB timing is tracked in `app/__init__.py` SQLA events; look for high `db_ms` values in structured request logs.
  - Use `flask db check` and review model vs database drift.
  - Apply `@retry_on_deadlock` where appropriate to avoid cascading failures under contention.
- Memory leaks
  - Celery worker recycles children after a fixed number of tasks; tune `worker_max_tasks_per_child` and concurrency.
  - Monitor Redis memory usage; ensure `maxmemory` and eviction policy are appropriate.
- Resource utilization
  - Docker Compose sets CPU/memory limits per service; adjust based on observed load.
  - Tune Gunicorn workers/threads and Celery pool/concurrency for your workload.

```mermaid
flowchart TD
QStart(["Request Start"]) --> SQLA["SQLA Before Cursor Execute"]
SQLA --> Exec["Execute Query"]
Exec --> SQLAEnd["SQLA After Cursor Execute"]
SQLAEnd --> Log["Log db_ms"]
Log --> Perf{"Slow?"}
Perf --> |Yes| Analyze["Analyze query plan / indexes"]
Perf --> |No| Done(["Response"])
Analyze --> Tune["Tune query / add index / reduce scope"]
Tune --> Done
```

**Diagram sources**
- [app/__init__.py:118-143](file://app/__init__.py#L118-L143)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

**Section sources**
- [app/__init__.py:118-143](file://app/__init__.py#L118-L143)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

### Monitoring Dashboards, Alerts, Incident Workflows
Monitoring and alerting:
- Liveness: `/api/health/ping` returns `{"status": "ok"}`.
- Readiness: `/api/health/ready` reports database and Redis state; returns 503 when dependencies are not ready.
- Module health: `/api/health/modules` lists enabled/disabled modules for admin users.
- Frontend console tracker captures page-load performance and error events.
- Production console streaming integrates Celery worker lifecycle and task retries into logs.

Operational workflow:
- Investigate readiness failures first (database/Redis).
- Review structured request logs for slow DB calls and errors.
- Inspect Celery queues and task logs for stuck or failing jobs.
- For real-time issues, verify Socket.IO async mode and Redis message queue availability.

**Section sources**
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/production_console/streaming.py:365-404](file://app/production_console/streaming.py#L365-L404)
- [static/js/global/frontend-console-tracker.js:447-478](file://static/js/global/frontend-console-tracker.js#L447-L478)

## Dependency Analysis
Key runtime dependencies and their roles:
- PostgreSQL: primary persistence; UTC enforced at connection time.
- Redis: cache, sessions, rate limiting, Celery broker/backend, optional Socket.IO message queue.
- Celery: background processing and periodic scheduling.
- Flask extensions: SQLAlchemy, Migrate, LoginManager, CSRFProtect, Limiter, Cache, Mail, SocketIO.

```mermaid
classDiagram
class Config {
+SQLALCHEMY_DATABASE_URI
+REDIS_URL
+CELERY_BROKER_URL
+CELERY_RESULT_BACKEND
+validate_for_production()
}
class Extensions {
+db
+migrate
+login_manager
+csrf
+limiter
+cache
+mail
+socketio
+redis_client
}
class HealthAPI {
+ping()
+ready()
+module_health()
}
class CeleryApp {
+make_celery(app)
+beat_schedule
+task_routes
}
Config --> Extensions : "provides URLs/settings"
Extensions --> HealthAPI : "used by routes"
Extensions --> CeleryApp : "broker/backend"
```

**Diagram sources**
- [app/config.py:230-340](file://app/config.py#L230-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

**Section sources**
- [app/config.py:230-340](file://app/config.py#L230-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

## Performance Considerations
- Prefer indexed queries and avoid N+1 patterns; use ORM relationships carefully.
- Tune Celery concurrency and pool type per platform; prefer threads on Windows and prefork on Linux/macOS.
- Keep Redis memory bounded; monitor eviction behavior and key TTLs.
- Use structured request logs to identify slow endpoints and DB-heavy requests.
- Avoid heavy work in request handlers; offload to Celery tasks where possible.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

### Common Setup Problems
- Python dependency conflicts
  - Install from `requirements.txt` in a fresh virtual environment.
  - Confirm `APP_ENV` and `FLASK_ENV` before starting; layered `.env` loading is controlled by `app/config.py`.
- PostgreSQL connection issues
  - Validate `DATABASE_URL` or component variables.
  - Ensure migrations are applied; use Alembic commands documented in README.
  - Confirm UTC enforcement; new connections assert UTC via `app/utils/database_timezone.py`.
- Redis connectivity problems
  - Verify `REDIS_URL` and Redis service health.
  - In deployed mode, Redis is required; startup fails closed if unavailable.
  - Run `scripts/ci/redis_socketio_runtime_smoke.py` to validate Redis-backed features.
- Docker container failures
  - Inspect logs: `docker compose logs -f web`, `celery`, `celery-beat`, `nginx`.
  - Confirm health endpoints respond: `/api/health/ping`, `/api/health/ready`.
  - Ensure production image includes required tools (`netcat-openbsd`).

**Section sources**
- [README.md:204-314](file://README.md#L204-L314)
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/utils/database_timezone.py:30-48](file://app/utils/database_timezone.py#L30-L48)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)

### Runtime Error Diagnosis
- Flask application errors
  - Review startup logs printed by `app/__init__.py` for environment, DB URI source, Redis status, host/port.
  - If Redis is required and unavailable, startup raises a clear error in deployed mode.
- Database query failures
  - Look for retry warnings and final exceptions from `app/utils/db_retry.py`.
  - Ensure transactions are rolled back on failure; the decorator handles rollback before retry.
- Background task issues
  - Check Celery worker pool and concurrency settings; defaults vary by platform.
  - Inspect periodic schedule and queue routing in `app/celery_app.py`.
  - Broker connection retry on startup helps during Redis restarts.
- Real-time communication problems
  - Socket.IO runs single-process unless gevent monkey-patching is configured.
  - Cross-worker emit fan-out requires Redis message queue; without it, emits are process-local.
  - Use the CI smoke test to confirm Redis-backed Socket.IO manager and fanout.

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/utils/db_retry.py:1-131](file://app/utils/db_retry.py#L1-L131)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)

### Performance Troubleshooting Techniques
- Slow query identification
  - Use per-request DB timing captured in `app/__init__.py` SQLA events.
  - Correlate high `db_ms` with endpoint routes and parameters.
- Memory leak detection
  - Monitor Celery worker child recycling and Redis memory usage.
  - Tune `worker_max_tasks_per_child` and concurrency to prevent unbounded growth.
- Resource utilization monitoring
  - Adjust Docker resource limits per service.
  - Tune Gunicorn workers/threads and Celery pool/concurrency for workload characteristics.

**Section sources**
- [app/__init__.py:118-143](file://app/__init__.py#L118-L143)
- [app/celery_app.py:247-299](file://app/celery_app.py#L247-L299)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

### Debugging Tools and Scripts
- Database inspection
  - Use Alembic commands: `flask db heads`, `current`, `history`, `check`, `upgrade`.
  - Validate UTC session timezone and schema parity.
- Log analysis
  - Structured request logs include `id`, `user`, `method`, `route`, `status`, `bytes`, `dur_ms`, `db_ms`.
  - Production console streaming integrates Celery worker lifecycle and task retries.
- System health checks
  - `/api/health/ping` for liveness.
  - `/api/health/ready` for dependency readiness.
  - `/api/health/modules` for module enablement status.

**Section sources**
- [README.md:647-749](file://README.md#L647-L749)
- [app/__init__.py:184-208](file://app/__init__.py#L184-L208)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/production_console/streaming.py:365-404](file://app/production_console/streaming.py#L365-L404)

### Known Limitations, Workarounds, and Planned Fixes
- Socket.IO cross-worker emit fan-out
  - Current decision: threading mode without monkey-patching; cross-worker push is process-local.
  - Backlog item documents deferred optimization and preconditions for gevent migration.
- Production readiness
  - Some modules and integrations are not fully production-proven; review module-specific implementation and tests before release.

**Section sources**
- [BACKLOG.md:205-214](file://BACKLOG.md#L205-L214)
- [README.md:774-780](file://README.md#L774-L780)

### Operational Issues: Backup Failures, Migration Problems, Deployment Rollbacks
- Backup failures
  - Validate backup archives and permissions; ensure offsite credentials are configured when enabled.
  - Use read-only checks to verify archive readability before attempting restore.
- Migration problems
  - Inspect active chain and target revision; never hand-patch generated migrations.
  - For timestamp changes, ensure legacy data provenance is classified and conversions are explicit.
- Deployment rollbacks
  - Follow authorized incident procedure: stop workers, preserve evidence, verify databases, rename resources carefully, update configuration, restart, and verify functionality.

**Section sources**
- [README.md:331-545](file://README.md#L331-L545)
- [README.md:647-749](file://README.md#L647-L749)

### Step-by-Step Resolution Procedures
- Resolve Redis connectivity
  1. Confirm `REDIS_URL` and Redis service health.
  2. Run `scripts/ci/redis_socketio_runtime_smoke.py` to validate sessions, rate limiting, Socket.IO fanout, and Celery broker.
  3. If deployed, ensure Redis is reachable; startup fails closed otherwise.
- Diagnose database readiness
  1. Call `/api/health/ready` and inspect response.
  2. Check logs for “database unavailable” warnings.
  3. Validate Alembic head/current and run `flask db check`.
- Investigate background task backlog
  1. Inspect Celery queues and task logs.
  2. Verify periodic schedule entries and queue routing.
  3. Adjust concurrency and pool type per platform.
- Fix real-time delivery gaps
  1. Confirm Socket.IO async mode and Redis message queue availability.
  2. Without queue, expect single-process behavior; cross-worker push is limited.
  3. Plan gevent migration only after meeting documented preconditions.

**Section sources**
- [scripts/ci/redis_socketio_runtime_smoke.py:132-248](file://scripts/ci/redis_socketio_runtime_smoke.py#L132-L248)
- [app/api/health.py:1-98](file://app/api/health.py#L1-L98)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [BACKLOG.md:205-214](file://BACKLOG.md#L205-L214)

### Escalation Paths and Support Contacts
- Escalation path
  - Level 1: Operator reviews logs, health endpoints, and basic configuration.
  - Level 2: Engineer analyzes DB queries, Celery queues, and Redis metrics.
  - Level 3: Architect evaluates scaling, migration strategy, and real-time architecture decisions.
- Contact information
  - Use internal incident channels and operator approvals for production changes.
  - Reference BACKLOG items and module documentation for ownership and area assignments.

[No sources needed since this section provides general guidance]

## Conclusion
This guide consolidates diagnostic procedures for Pamoja’s core components: Flask, PostgreSQL, Redis, Celery, and Docker. Use health endpoints, structured logs, Alembic commands, and CI smoke tests to triage issues quickly. For real-time and background processing, understand current limitations and planned optimizations. Always follow authorized operational procedures for backups, migrations, and rollbacks.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Appendix A: Quick Reference Commands
- Local setup and migrations
  - Create virtual environment and install dependencies.
  - Set `APP_ENV` and `FLASK_ENV`; run Alembic commands to inspect and upgrade.
- Running services
  - Start Flask dev server or Gunicorn.
  - Start Celery worker and beat.
  - Use Docker Compose to manage services and inspect logs.

**Section sources**
- [README.md:204-314](file://README.md#L204-L314)

### Appendix B: Configuration Keys for Troubleshooting
- Database: `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`
- Redis: `REDIS_URL`, `DISABLE_REDIS`
- Sessions: `SESSION_TYPE`, `SESSION_REDIS_URL`, `SESSION_COOKIE_SECURE`
- Rate limiting: `RATELIMIT_STORAGE_URI`, `RATELIMIT_DEFAULT`
- Celery: `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- Socket.IO: `SOCKETIO_ASYNC_MODE`, `SOCKETIO_MESSAGE_QUEUE`, `SOCKETIO_ENABLED`

**Section sources**
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)