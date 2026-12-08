# Data Flow & Integration Patterns

<cite>
**Referenced Files in This Document**
- [app.py](file://app.py)
- [app/__init__.py](file://app/__init__.py)
- [app/extensions.py](file://app/extensions.py)
- [app/celery_app.py](file://app/celery_app.py)
- [app/realtime.py](file://app/realtime.py)
- [app/utils/caching.py](file://app/utils/caching.py)
- [app/utils/async_fallback.py](file://app/utils/async_fallback.py)
- [app/notifications/dispatch.py](file://app/notifications/dispatch.py)
- [app/geo/realtime.py](file://app/geo/realtime.py)
- [scripts/ci/redis_socketio_runtime_smoke.py](file://scripts/ci/redis_socketio_runtime_smoke.py)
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

## Introduction
This document explains how data flows through the Pamoja platform from request entry to persistence and real-time updates. It focuses on:
- Application factory pattern for Flask app creation, extension initialization, and blueprint/module registration.
- Service layer patterns that encapsulate validation, transactions, and external integrations.
- Background task processing with Celery for long-running operations, email delivery, and scheduled jobs.
- Real-time communication using Socket.IO for live updates, driver tracking, and notification broadcasting.
- Database interaction patterns with SQLAlchemy ORM, Alembic migrations, and UTC timezone enforcement.
- Error handling strategies, retry mechanisms, and resilience patterns for external service calls.
- Caching with Redis, query optimization techniques, and performance monitoring.

## Project Structure
The application is organized by feature modules under `app/`, with shared infrastructure in core utilities and extensions. The entry point creates the Flask application, initializes extensions, configures logging, security headers, rate limiting, caching, and optional real-time features.

```mermaid
graph TB
A["app.py<br/>Process entry"] --> B["app/__init__.py<br/>create_app()"]
B --> C["app/extensions.py<br/>db, migrate, login_manager,<br/>csrf, limiter, cache, mail,<br/>socketio, redis_client"]
B --> D["app/celery_app.py<br/>Celery factory + beat schedule"]
B --> E["app/realtime.py<br/>Socket.IO runtime control"]
B --> F["app/utils/caching.py<br/>Redis helpers + decorators"]
B --> G["app/notifications/dispatch.py<br/>Async dispatch fallback"]
B --> H["app/geo/realtime.py<br/>SSE pub/sub loop"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)
- [app/realtime.py:13-68](file://app/realtime.py#L13-L68)
- [app/utils/caching.py:54-103](file://app/utils/caching.py#L54-L103)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)
- [app/geo/realtime.py:212-243](file://app/geo/realtime.py#L212-L243)

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)

## Core Components
- Application factory: `create_app()` builds the Flask app, loads layered configuration, validates secrets, initializes extensions (SQLAlchemy, Migrate, Login, CSRF, Limiter, Cache, Mail, Socket.IO), registers namespaces, and wires request lifecycle hooks.
- Extensions: Shared singletons for database, migrations, authentication, CSRF protection, rate limiting, caching, email, and real-time messaging.
- Celery worker factory: Configures broker/backend, includes task modules, sets Beat schedules, queue routing, time limits, and binds a Flask context to tasks.
- Realtime control: Detects CLI-only invocations, resolves effective Socket.IO enablement, and avoids blocking Redis message queue when not needed.
- Caching utilities: Redis-backed get/set/delete/pattern invalidation, decorator-based caching and locking.
- Async dispatch: Tries Celery first, falls back to background thread or inline execution depending on environment.

**Section sources**
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-336](file://app/celery_app.py#L69-L336)
- [app/realtime.py:13-96](file://app/realtime.py#L13-L96)
- [app/utils/caching.py:54-268](file://app/utils/caching.py#L54-L268)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)

## Architecture Overview
The platform uses a layered architecture:
- HTTP entry via Flask (WSGI) or Socket.IO server.
- Request pipeline: correlation ID, identity context, transaction guard, rate limiting, error handling, security headers.
- Services: business logic with validation, transactions, and external integrations.
- Persistence: SQLAlchemy ORM with PostgreSQL; Alembic manages schema changes.
- Background work: Celery workers execute long-running tasks and periodic jobs.
- Real-time: Socket.IO for live updates; SSE for streaming events; Redis pub/sub where applicable.
- Caching: Redis-backed cache with pattern invalidation and distributed locks.

```mermaid
graph TB
Client["Client / Mobile / Browser"] --> WSGI["Flask App<br/>app.py"]
WSGI --> Factory["Application Factory<br/>create_app()"]
Factory --> Ext["Extensions<br/>db, migrate, login, csrf,<br/>limiter, cache, mail, socketio"]
Factory --> Routes["Routes / Blueprints"]
Routes --> Services["Service Layer"]
Services --> DB["PostgreSQL<br/>SQLAlchemy ORM"]
Services --> Cache["Redis Cache"]
Services --> Celery["Celery Broker/Backend"]
Celery --> Workers["Workers + Beat"]
Workers --> DB
Workers --> Cache
Realtime["Socket.IO / SSE"] --> Factory
Realtime --> Cache
Realtime --> DB
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-336](file://app/celery_app.py#L69-L336)
- [app/realtime.py:13-96](file://app/realtime.py#L13-L96)
- [app/utils/caching.py:54-268](file://app/utils/caching.py#L54-L268)

## Detailed Component Analysis

### Application Factory Pattern
`create_app()` performs:
- Configuration loading and secret validation.
- Extension initialization order: Sentry (optional), sessions/cache/limiter, database model registration, SQLAlchemy init, Socket.IO init (conditional), Migrate, Login, CSRF, Mail, compression, namespace registration.
- Request lifecycle hooks: correlation ID, structured logging, CSP/security headers, error handlers, identity context loader, transaction guards, teardown cleanup.
- Deferred startup: moves blocking DB reads off the critical path.

```mermaid
flowchart TD
Start(["create_app()"]) --> LoadCfg["Load layered config<br/>and validate secrets"]
LoadCfg --> InitExt["Init extensions:<br/>cache, limiter, db, socketio,<br/>migrate, login, csrf, mail"]
InitExt --> RegisterModels["Register models<br/>and bind SQLAlchemy events"]
RegisterModels --> HookPipeline["Install before/after_request<br/>and teardown hooks"]
HookPipeline --> Namespaces["Register Socket.IO namespaces"]
Namespaces --> Ready(["App ready"])
```

**Diagram sources**
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/__init__.py:839-1275](file://app/__init__.py#L839-L1275)
- [app/__init__.py:1276-1599](file://app/__init__.py#L1276-L1599)

**Section sources**
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/__init__.py:839-1275](file://app/__init__.py#L839-L1275)
- [app/__init__.py:1276-1599](file://app/__init__.py#L1276-L1599)

### Service Layer Pattern
Services encapsulate business logic, perform validation, manage transactions, and integrate external systems. They are invoked by routes/blueprints and may delegate to:
- Database via SQLAlchemy ORM.
- Caching via Redis helpers.
- Background tasks via Celery or async fallback.
- Notifications via the dispatch helper.

```mermaid
sequenceDiagram
participant Route as "Route / Blueprint"
participant Service as "Service Layer"
participant DB as "SQLAlchemy ORM"
participant Cache as "Redis Cache"
participant Celery as "Celery Task"
participant Notify as "Notification Dispatch"
Route->>Service : Call business method
Service->>DB : Validate and persist entities
Service->>Cache : Read/write cached data
alt Long-running or email
Service->>Celery : Enqueue task
Service-->>Route : Return immediate response
else Synchronous
Service-->>Route : Return result
end
Service->>Notify : Send notifications (async)
```

[No diagram sources since this diagram shows conceptual workflow, not actual code structure]

### Background Task Processing with Celery
Celery is configured with:
- Broker and backend URLs from configuration.
- Included task modules across wallet, accommodation, media, notifications, events, transport, backup, and account closure.
- Beat schedule for periodic sweeps, reminders, retries, health snapshots, and recovery tasks.
- Queue routing for critical vs bulk workloads.
- Timeouts, acks-late, and child recycling for stability.
- Flask context binding so tasks can access app context lazily.

```mermaid
flowchart TD
A["make_celery(app)"] --> B["Create Celery instance<br/>with broker/backend"]
B --> C["Include task modules"]
C --> D["Define Beat schedule"]
D --> E["Set timeouts, serializers, queues"]
E --> F["Bind ContextTask for Flask app context"]
F --> G["celery_app = make_celery()"]
```

**Diagram sources**
- [app/celery_app.py:69-336](file://app/celery_app.py#L69-L336)

**Section sources**
- [app/celery_app.py:69-336](file://app/celery_app.py#L69-L336)

### Real-Time Communication with Socket.IO and SSE
Runtime controls:
- CLI detection prevents initializing Socket.IO for one-shot commands.
- Effective Socket.IO enablement respects environment and persisted settings.
- Message queue usage is gated by async mode compatibility; otherwise runs single-process.
- SSE pub/sub loop yields non-blocking frames and heartbeats.

```mermaid
sequenceDiagram
participant App as "Flask App"
participant RT as "Realtime Control"
participant SIO as "Socket.IO Server"
participant Redis as "Redis Pub/Sub"
participant SSE as "SSE Stream"
App->>RT : Check CLI and enabled flag
RT-->>App : Resolve Socket.IO state
App->>SIO : Initialize with optional message_queue
SIO->>Redis : Subscribe/Publish (if allowed)
SSE->>Redis : next_message(timeout=0)
SSE-->>Client : Yield frames and heartbeats
```

**Diagram sources**
- [app/realtime.py:13-96](file://app/realtime.py#L13-L96)
- [app/__init__.py:1234-1283](file://app/__init__.py#L1234-L1283)
- [app/geo/realtime.py:212-243](file://app/geo/realtime.py#L212-L243)
- [scripts/ci/redis_socketio_runtime_smoke.py:158-193](file://scripts/ci/redis_socketio_runtime_smoke.py#L158-L193)

**Section sources**
- [app/realtime.py:13-96](file://app/realtime.py#L13-L96)
- [app/__init__.py:1234-1283](file://app/__init__.py#L1234-L1283)
- [app/geo/realtime.py:212-243](file://app/geo/realtime.py#L212-L243)
- [scripts/ci/redis_socketio_runtime_smoke.py:158-193](file://scripts/ci/redis_socketio_runtime_smoke.py#L158-L193)

### Database Interaction Patterns
- SQLAlchemy ORM is initialized after model registration.
- PostgreSQL UTC enforcement is asserted on new connections.
- Query timing is instrumented per request.
- Transaction lifecycle ensures clean rollback and removal at request boundaries.
- Alembic is initialized with the app and db for migrations.

```mermaid
flowchart TD
A["Model Registration"] --> B["db.init_app(app)"]
B --> C["Engine Events:<br/>connect (UTC assert),<br/>before/after cursor execute,<br/>handle_error"]
C --> D["Before Request:<br/>ensure_clean_transaction()<br/>expire_all()"]
D --> E["After Request:<br/>rollback(), remove()"]
E --> F["Migrate.init_app(app, db)"]
```

**Diagram sources**
- [app/__init__.py:1208-1233](file://app/__init__.py#L1208-L1233)
- [app/__init__.py:1477-1587](file://app/__init__.py#L1477-L1587)
- [app/__init__.py:1264-1267](file://app/__init__.py#L1264-L1267)

**Section sources**
- [app/__init__.py:1208-1233](file://app/__init__.py#L1208-L1233)
- [app/__init__.py:1477-1587](file://app/__init__.py#L1477-L1587)
- [app/__init__.py:1264-1267](file://app/__init__.py#L1264-L1267)

### Error Handling, Retry, and Resilience
- Global exception handler logs errors, rolls back failed transactions, records audit log, and returns JSON for API routes.
- Rate limit breaches return HTTP 429 explicitly.
- Async fallback tries Celery first, then background thread, ensuring requests remain responsive.
- Notification dispatch prefers Celery, falls back to background thread if unavailable.

```mermaid
flowchart TD
A["Request Handler"] --> B{"Exception?"}
B --> |Yes| C["Rollback session"]
C --> D["Log to console/file"]
D --> E["AuditLog.log()"]
E --> F{"API route?"}
F --> |Yes| G["JSON error response"]
F --> |No| H["Render error template"]
B --> |No| I["Normal response"]
```

**Diagram sources**
- [app/__init__.py:1121-1206](file://app/__init__.py#L1121-L1206)
- [app/utils/async_fallback.py:130-207](file://app/utils/async_fallback.py#L130-L207)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)

**Section sources**
- [app/__init__.py:1121-1206](file://app/__init__.py#L1121-L1206)
- [app/utils/async_fallback.py:130-207](file://app/utils/async_fallback.py#L130-L207)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)

### Caching Strategies with Redis
- Lazy Redis client configured after app config is loaded.
- Cache helpers provide set/get/delete/pattern invalidation.
- Decorators support function-level caching and lock acquisition.
- Cache type selected based on Redis availability; SimpleCache fallback in local development.

```mermaid
flowchart TD
A["LazyRedis.configure(url)"] --> B["client property<br/>creates and pings Redis"]
B --> C["get_cached(key)"]
C --> D{"Hit?"}
D --> |Yes| E["Return value"]
D --> |No| F["set_cached(key, value, ttl)"]
F --> G["invalidate_cache_pattern(pattern)"]
G --> H["clear_cache()"]
```

**Diagram sources**
- [app/extensions.py:72-108](file://app/extensions.py#L72-L108)
- [app/utils/caching.py:54-268](file://app/utils/caching.py#L54-L268)
- [app/__init__.py:720-754](file://app/__init__.py#L720-L754)

**Section sources**
- [app/extensions.py:72-108](file://app/extensions.py#L72-L108)
- [app/utils/caching.py:54-268](file://app/utils/caching.py#L54-L268)
- [app/__init__.py:720-754](file://app/__init__.py#L720-L754)

## Dependency Analysis
Key dependencies and relationships:
- `app.py` imports `create_app` and starts Socket.IO server.
- `app/__init__.py` depends on `app.extensions` for shared singletons and on `app.utils.caching` for Redis helpers.
- `app/celery_app.py` depends on `app.config` for broker/backend URLs and includes task modules.
- `app/realtime.py` provides runtime checks used by `app/__init__.py`.
- `app/notifications/dispatch.py` integrates Celery and background threads.
- `app/geo/realtime.py` implements SSE pub/sub loop.

```mermaid
graph LR
Entry["app.py"] --> Factory["app/__init__.py"]
Factory --> Ext["app/extensions.py"]
Factory --> Cache["app/utils/caching.py"]
Factory --> Celery["app/celery_app.py"]
Factory --> RT["app/realtime.py"]
Factory --> Dispatch["app/notifications/dispatch.py"]
Factory --> GeoRT["app/geo/realtime.py"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)
- [app/realtime.py:13-68](file://app/realtime.py#L13-L68)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)
- [app/geo/realtime.py:212-243](file://app/geo/realtime.py#L212-L243)

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-838](file://app/__init__.py#L545-L838)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)
- [app/realtime.py:13-68](file://app/realtime.py#L13-L68)
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)
- [app/geo/realtime.py:212-243](file://app/geo/realtime.py#L212-L243)

## Performance Considerations
- Query timing instrumentation tracks per-request database latency.
- Structured request logging captures duration and DB time without iterating streamed responses.
- Caching reduces repeated DB reads; pattern invalidation keeps caches consistent.
- Celery workers use appropriate pools and concurrency; timeouts prevent long stalls.
- Rate limiting protects high-frequency endpoints while exempting heartbeat routes.
- Socket.IO message queue is disabled when async mode requires monkey-patching; single-process mode remains functional.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable: App refuses to start in deployed environments; local dev falls back to SimpleCache. Verify `REDIS_URL` and connectivity.
- Socket.IO disabled: CLI invocations disable Socket.IO automatically; check `SOCKETIO_ENABLED` and async mode compatibility.
- Session storage: In production, Redis sessions are required; ensure Flask-Session and Redis are available.
- Error logging: Global exception handler rolls back failed transactions and records audit logs; inspect audit tables and logs.
- Rate limiting: Ensure exemptions for heartbeat endpoints; verify 429 responses for throttled clients.

**Section sources**
- [app/__init__.py:720-754](file://app/__init__.py#L720-L754)
- [app/__init__.py:1234-1283](file://app/__init__.py#L1234-L1283)
- [app/__init__.py:1121-1206](file://app/__init__.py#L1121-L1206)

## Conclusion
Pamoja’s data flow integrates Flask’s application factory, robust service layering, Celery-based background processing, and real-time communication via Socket.IO and SSE. Persistence is handled through SQLAlchemy with strict UTC enforcement and Alembic migrations. Resilience is achieved through careful error handling, retries, and fallbacks. Caching and query instrumentation improve performance, while structured logging and audit trails aid observability.