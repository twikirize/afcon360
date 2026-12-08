# System Architecture

<cite>
**Referenced Files in This Document**
- [app.py](file://app.py)
- [app/__init__.py](file://app/__init__.py)
- [app/config.py](file://app/config.py)
- [app/extensions.py](file://app/extensions.py)
- [app/celery_app.py](file://app/celery_app.py)
- [app/routes.py](file://app/routes.py)
- [app/realtime.py](file://app/realtime.py)
- [app/notifications/dispatch.py](file://app/notifications/dispatch.py)
- [app/notifications/tasks.py](file://app/notifications/tasks.py)
- [app/events/tasks.py](file://app/events/tasks.py)
- [app/auth/context.py](file://app/auth/context.py)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
- [docs/architecture/PLATFORM_TIME_ARCHITECTURE.md](file://docs/architecture/PLATFORM_TIME_ARCHITECTURE.md)
- [migrations\versions\20261107120000_add_explicit_timezones.py](file://migrations\versions\20261107120000_add_explicit_timezones.py)
- [templates\monitor.html](file://templates/monitor.html)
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

Pamoja is a multi-domain platform that combines accommodation, transport, wallet, identity, KYC, events, tourism, and administrative tools under one application. Its architecture is intentionally modular: shared platform foundations provide authentication, authorization, caching, rate limiting, audit logging, notifications, background processing, and real-time streaming, while independently owned business domains retain control over their models, services, routes, and state transitions.

The system uses a Flask application factory to assemble the runtime environment, register domain blueprints, initialize extensions, and enforce deployment-mode safety. PostgreSQL with SQLAlchemy stores persistent data, Redis provides caching, sessions, rate limits, Celery broker, result backend, and optional Socket.IO messaging, and Celery workers execute background jobs. Socket.IO enables live monitoring and event-driven user experiences when enabled by configuration or owner settings.

This document explains how the high-level design supports independent domain ownership, how components interact through the application factory and service layer, and how cross-cutting concerns such as security, timezone handling, audit trails, and compliance are enforced. It also covers infrastructure requirements, scalability considerations for concurrent connections, and deployment topology.

## Project Structure

The repository follows a layered, module-oriented structure:

- `app` contains the Flask application, configuration, extensions, domain modules, shared utilities, and documentation.
- Domain modules include `accommodation`, `transport`, `wallet`, `identity`, `kyc`, `events`, `tourism`, `tournament`, `geo`, `media`, `notifications`, and `admin`.
- Cross-cutting concerns live in `auth`, `audit`, `compliance`, `notifications`, `utils`, and `models`.
- Background work is defined under `tasks`, `celery_app`, and domain-specific task modules.
- Real-time features use `extensions.socketio`, `realtime`, and production console namespaces.
- Configuration is centralized in `config.py` with layered `.env` loading and environment-specific overrides.
- Migrations live under `migrations`, including explicit timezone enforcement migrations.

```mermaid
graph TB
Entry["app.py<br/>Process entry point"] --> Factory["app/__init__.py<br/>create_app()"]
Factory --> Config["app/config.py<br/>Layered configuration"]
Factory --> Extensions["app/extensions.py<br/>DB, cache, limiter, mail, socketio"]
Factory --> Blueprints["Blueprint registration<br/>domains + APIs"]
Blueprints --> Accommodation["Accommodation"]
Blueprints --> Transport["Transport"]
Blueprints --> Wallet["Wallet"]
Blueprints --> Identity["Identity"]
Blueprints --> KYC["KYC"]
Blueprints --> Events["Events"]
Blueprints --> Tourism["Tourism"]
Blueprints --> Admin["Admin"]
Extensions --> PostgreSQL["PostgreSQL"]
Extensions --> Redis["Redis"]
Extensions --> SocketIO["Socket.IO"]
Factory --> Celery["app/celery_app.py<br/>Celery worker config"]
Celery --> Tasks["Background tasks"]
Factory --> Notifications["Notifications"]
Factory --> Audit["Audit & Compliance"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/config.py:230-354](file://app/config.py#L230-L354)
- [app/extensions.py:14-108](file://app/extensions.py#L14-L108)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

**Section sources**
- [app.py:1-168](file://app.py#L1-L168)
- [app/__init__.py:1-180](file://app/__init__.py#L1-L180)
- [app/config.py:1-210](file://app/config.py#L1-L210)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)

## Core Components

### Application Factory

The application factory creates the Flask instance, loads layered configuration, validates secrets, initializes extensions, registers blueprints, wires CLI commands, and enforces deployment-mode constraints. It centralizes startup behavior so tests, development servers, and production workers share the same assembly logic.

Key responsibilities include:

- Loading `.env` and `.env.{APP_ENV}` with strict precedence rules.
- Validating encryption keys, secret keys, database URLs, and Redis availability.
- Selecting Redis-backed cache, session storage, and rate limiting in deployed environments.
- Registering domain blueprints with safe import guards.
- Enabling or disabling Socket.IO based on CLI detection, environment variables, and persisted settings.
- Logging startup diagnostics without exposing credentials.

**Section sources**
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)

### Configuration Layer

Configuration is loaded in two layers: base `.env` and environment-specific `.env.{APP_ENV}`. External process or container environment variables always win over file values. The `Config` class exposes database, Redis, session, rate limiting, module flags, wallet features, email, CSRF, audit, observability, media storage, and reporting timezone settings.

Important behaviors:

- Production validation fails closed if required secrets or database URLs are missing.
- Database engine options force UTC timezones, lock timeouts, statement timeouts, and idle transaction timeouts.
- Redis is treated as a shared production dependency; local development may fall back to SimpleCache when Redis is unavailable.
- Module flags act as startup defaults but can be overridden by the database-backed toggle service.
- Reporting timezones default to UTC unless explicitly configured per domain.

**Section sources**
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-354](file://app/config.py#L230-L354)
- [app/config.py:607-681](file://app/config.py#L607-L681)

### Extensions and Shared Infrastructure

Extensions define shared infrastructure used across domains:

- SQLAlchemy and Alembic migrations manage PostgreSQL schema evolution.
- Flask-Login manages authenticated user context.
- CSRFProtect protects form-based requests.
- Flask-Limiter applies fixed-window rate limits keyed by authenticated user or IP.
- Flask-Caching starts as SimpleCache and is replaced by RedisCache in deployed mode.
- Flask-Mail handles outbound email.
- Flask-SocketIO provides WebSocket support with configurable async mode and optional message queue.
- A lazy Redis client ensures connection reuse and validates connectivity after configuration.

**Section sources**
- [app/extensions.py:14-108](file://app/extensions.py#L14-L108)

### Blueprint Registration and Domain Boundaries

Domain modules expose Flask blueprints. The factory imports each blueprint inside try/except blocks so a disabled or broken module does not prevent the rest of the application from starting. Domains registered include tournament, tourism, geo, transport, accommodation, feed, event accommodation, events, wallet, notifications, API endpoints, admin interfaces, and health checks.

This pattern preserves domain boundaries while allowing the platform to own integration points such as authentication, audit logging, correlation IDs, and production console streaming.

**Section sources**
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)
- [app/routes.py:40-71](file://app/routes.py#L40-L71)

### Background Processing with Celery

Celery is configured through a factory that selects an appropriate worker pool per platform, includes task modules, defines periodic schedules, routes tasks to queues, and binds every task to a Flask application context.

Important characteristics:

- Windows defaults to threads; Linux/macOS defaults to prefork.
- Critical tasks such as transport and wallet routing use dedicated queues.
- Bulk tasks such as notifications, accommodation, media, and backups use bulk queues.
- Beat schedules cover webhook processing, booking holds, reminders, event outbox relay, dead-letter retry, backup checks, and transport recovery.
- Task execution respects time limits, retries, JSON serialization, and UTC scheduling.

**Section sources**
- [app/celery_app.py:37-94](file://app/celery_app.py#L37-L94)
- [app/celery_app.py:99-233](file://app/celery_app.py#L99-L233)
- [app/celery_app.py:247-341](file://app/celery_app.py#L247-L341)

### Real-Time Features with Socket.IO

Socket.IO is initialized in extensions and driven by configuration. The effective switch considers bare CLI invocations, environment variables, and persisted system configuration. In deployed processes, gevent or eventlet drivers require monkey patching before a Redis message queue can be used; otherwise Socket.IO falls back to an in-memory single-process manager.

The production console and monitor templates conditionally enable live updates and display connection status. When disabled, pages show a clear offline indicator instead of failing silently.

**Section sources**
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)
- [app/__init__.py:254-280](file://app/__init__.py#L254-L280)
- [app/__init__.py:376-432](file://app/__init__.py#L376-L432)
- [templates/monitor.html:106-119](file://templates/monitor.html#L106-L119)

## Architecture Overview

The platform follows a microservices-inspired modular architecture inside a single deployable application. Shared platform foundations provide cross-cutting capabilities, while business domains encapsulate their own models, services, routes, and state machines.

```mermaid
graph TB
Client["Browser / Mobile / Admin UI"] --> ReverseProxy["Reverse Proxy"]
ReverseProxy --> WebWorkers["Flask Workers"]
WebWorkers --> Auth["Authentication & Authorization"]
WebWorkers --> Context["Unified Identity Context"]
WebWorkers --> Domains["Business Domains"]
Domains --> Accommodation["Accommodation"]
Domains --> Transport["Transport"]
Domains --> Wallet["Wallet"]
Domains --> Identity["Identity"]
Domains --> KYC["KYC"]
Domains --> Events["Events"]
Domains --> Tourism["Tourism"]
Domains --> Admin["Admin Tools"]
Domains --> PlatformServices["Shared Services"]
PlatformServices --> Cache["Redis Cache"]
PlatformServices --> Sessions["Redis Sessions"]
PlatformServices --> RateLimit["Redis Rate Limits"]
PlatformServices --> Queue["Celery Broker"]
PlatformServices --> DB["PostgreSQL"]
Queue --> Workers["Celery Workers"]
Workers --> BackgroundJobs["Notifications, Webhooks, Cleanup, Recovery"]
WebWorkers --> Realtime["Socket.IO"]
Realtime --> LiveConsole["Production Console"]
```

**Diagram sources**
- [app.py:156-168](file://app.py#L156-L168)
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/config.py:283-325](file://app/config.py#L283-L325)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

## Detailed Component Analysis

### Application Factory Flow

The application factory performs a deterministic startup sequence:

1. Create the Flask instance with static and template folders.
2. Replace the Jinja loader with an encoding-safe loader.
3. Load layered configuration and register log redaction mappings.
4. Validate encryption key, secret key, and database URL.
5. Configure Redis for cache, sessions, and rate limiting.
6. Log resolved startup configuration.
7. Initialize optional observability integrations.
8. Register blueprints, listeners, CLI commands, and production console components.

```mermaid
flowchart TD
Start(["create_app()"]) --> CreateApp["Create Flask instance"]
CreateApp --> LoadConfig["Load layered configuration"]
LoadConfig --> ValidateSecrets["Validate encryption, secret, and database configuration"]
ValidateSecrets --> ConfigureRedis["Configure Redis cache, sessions, and rate limits"]
ConfigureRedis --> LogStartup["Log resolved environment and endpoints"]
LogStartup --> RegisterBlueprints["Register domain and API blueprints"]
RegisterBlueprints --> RegisterListeners["Register event listeners and notification listeners"]
RegisterListeners --> RegisterCLI["Register CLI commands"]
RegisterCLI --> Ready(["Application ready"])
```

**Diagram sources**
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)

**Section sources**
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)

### Domain Blueprint Registration

Each domain registers its blueprint during application startup. Import failures are caught and logged so a missing or disabled module does not crash the entire application. Transport and geo modules receive initialization hooks before blueprint registration. API blueprints such as wallet, foreign exchange, webhooks, admin, media, and mobile endpoints are registered together.

```mermaid
sequenceDiagram
participant Entry as "app.py"
participant Factory as "create_app()"
participant Registry as "Blueprint registry"
participant Domain as "Domain module"
participant App as "Flask app"
Entry->>Factory : create_app()
Factory->>Registry : import domain blueprint
Registry->>Domain : load routes and services
Domain-->>Registry : blueprint object
Registry->>App : register_blueprint(domain_bp)
App-->>Entry : all domains registered
```

**Diagram sources**
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)
- [app/routes.py:40-71](file://app/routes.py#L40-L71)

**Section sources**
- [app/__init__.py:1800-2100](file://app/__init__.py#L1800-L2100)

### Unified Identity Context and Organization Workspace

The unified identity context contract separates the human user from operating contexts. A single Flask-Login principal can operate in a personal workspace or an organization workspace. The selected context affects navigation and policy lookup but never replaces domain ownership, booking ownership, guest identity, service delegation, or wallet ledger authorization.

Organization membership remains the source of truth. Switching contexts reads active memberships, live roles, and organization lifecycle state without mutating role assignments or creating memberships. Effective permissions are resolved from the database on each protected operation.

```mermaid
classDiagram
class User {
+id
+email
+is_authenticated()
+get_id()
}
class Organisation {
+id
+org_id
+is_active
+is_operational
}
class OrganisationMember {
+user_id
+organisation_id
+is_active
+is_deleted
}
class OrgUserRole {
+membership_id
+role_id
}
class ContextDescriptor {
+type
+public_id
+label
+role
+workspace_url
}
User "1" --> "*" OrganisationMember : "belongs to"
Organisation "1" --> "*" OrganisationMember : "has members"
OrganisationMember "1" --> "*" OrgUserRole : "has role assignments"
OrganisationMember --> ContextDescriptor : "resolves available contexts"
```

**Diagram sources**
- [app/auth/context.py:320-351](file://app/auth/context.py#L320-L351)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:69-90](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L69-L90)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:238-290](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L238-L290)

**Section sources**
- [app/auth/context.py:320-351](file://app/auth/context.py#L320-L351)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:69-90](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L69-L90)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:238-290](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L238-L290)

### Notification Dispatch and Background Processing

Notification delivery prefers Celery when a worker is available, falls back to a background thread when enqueueing fails, and runs synchronously in tests. Event-related background tasks include registration processing, pending registration expiration, and scheduled cleanup. Notification tasks include individual delivery, bulk processing, retry with exponential backoff, and failure marking.

```mermaid
sequenceDiagram
participant Domain as "Domain Service"
participant Dispatcher as "dispatch_notification()"
participant Celery as "Celery Broker"
participant Worker as "Celery Worker"
participant Channel as "Channel Handler"
participant Store as "Database"
Domain->>Dispatcher : deliver(notification_kwargs)
alt Celery available
Dispatcher->>Celery : enqueue task
Celery-->>Dispatcher : queued
else Celery unavailable
Dispatcher->>Dispatcher : run in background thread
end
Worker->>Worker : resolve Flask app context
Worker->>Store : load notification
Worker->>Channel : dispatch by channel type
Channel-->>Worker : delivery result
Worker->>Store : update status or mark failed
```

**Diagram sources**
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)
- [app/notifications/tasks.py:94-126](file://app/notifications/tasks.py#L94-L126)
- [app/events/tasks.py:61-89](file://app/events/tasks.py#L61-L89)

**Section sources**
- [app/notifications/dispatch.py:36-65](file://app/notifications/dispatch.py#L36-L65)
- [app/notifications/tasks.py:94-126](file://app/notifications/tasks.py#L94-L126)
- [app/events/tasks.py:61-89](file://app/events/tasks.py#L61-L89)

### Timezone Handling and UTC Enforcement

UTC is the permanent database and application storage standard. All timestamp columns use timezone-aware types, and PostgreSQL connections are forced to UTC through SQLAlchemy connect arguments. New connections are validated at startup to fail closed if they are not UTC. Business calendars do not use UTC implicitly; each KYC jurisdiction, property, venue, pickup location, and report declares its governing IANA timezone.

Migration safeguards add explicit IANA timezone columns to compliance jurisdictions and normalize legacy values. Display conversion happens only at presentation or scheduling boundaries.

```mermaid
flowchart TD
Connection["SQLAlchemy connects to PostgreSQL"] --> EngineOptions["Engine options set timezone=UTC"]
EngineOptions --> AssertUTC["Connection assertion verifies UTC"]
AssertUTC --> Persist["Persist aware UTC timestamps"]
Persist --> BusinessCalendar["Business calendar resolves IANA timezone"]
BusinessCalendar --> Presentation["Presentation converts to viewer timezone"]
Presentation --> Report["Reports use configured report timezone"]
```

**Diagram sources**
- [app/config.py:283-298](file://app/config.py#L283-L298)
- [app/__init__.py:108-116](file://app/__init__.py#L108-L116)
- [docs/architecture/PLATFORM_TIME_ARCHITECTURE.md:40-51](file://docs/architecture/PLATFORM_TIME_ARCHITECTURE.md#L40-L51)
- [migrations\versions\20261107120000_add_explicit_timezones.py:16-47](file://migrations\versions\20261107120000_add_explicit_timezones.py#L16-L47)

**Section sources**
- [app/config.py:283-298](file://app/config.py#L283-L298)
- [app/__init__.py:108-116](file://app/__init__.py#L108-L116)
- [docs/architecture/PLATFORM_TIME_ARCHITECTURE.md:40-51](file://docs/architecture/PLATFORM_TIME_ARCHITECTURE.md#L40-L51)
- [migrations\versions\20261107120000_add_explicit_timezones.py:16-47](file://migrations\versions\20261107120000_add_explicit_timezones.py#L16-L47)

### Security Policies and Audit Trails

Security policies include CSRF protection, secure session cookies, secret key validation, encryption key validation, log redaction, and deployment-mode checks. Audit and compliance services record actions, generate reports, and expose auditor routes. Logs can be filtered by service name and status, and exports are exposed through admin interfaces.

Compliance report creation logs forensic audit entries, preserving operator identity, resource type, and resource identifier. Audit retention and log level settings are configurable through admin compliance screens.

**Section sources**
- [app/config.py:469-488](file://app/config.py#L469-L488)
- [app/config.py:607-681](file://app/config.py#L607-L681)
- [app/admin/compliance/services.py:733-774](file://app/admin/compliance/services.py#L733-L774)
- [app/admin/auditor/routes.py:168-204](file://app/admin/auditor/routes.py#L168-L204)

## Dependency Analysis

The application has clear dependency direction:

- Entry point depends on the application factory.
- Application factory depends on configuration, extensions, and domain blueprints.
- Domain modules depend on shared services, audit, auth, notifications, and database.
- Background tasks depend on Celery, Redis, and Flask application context.
- Real-time features depend on Socket.IO and optional Redis message queue.

```mermaid
graph LR
Entry["app.py"] --> Factory["app/__init__.py"]
Factory --> Config["app/config.py"]
Factory --> Extensions["app/extensions.py"]
Factory --> Domains["Domain blueprints"]
Domains --> Services["Domain services"]
Services --> DB["PostgreSQL"]
Services --> Cache["Redis"]
Services --> Queue["Celery"]
Queue --> Workers["Celery workers"]
Factory --> Realtime["Socket.IO"]
Realtime --> Console["Production console"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/config.py:230-354](file://app/config.py#L230-L354)
- [app/extensions.py:14-108](file://app/extensions.py#L14-L108)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-787](file://app/__init__.py#L545-L787)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

## Performance Considerations

Concurrent connection and throughput performance depends on several coordinated settings:

- PostgreSQL connection pooling uses `pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, and `pool_pre_ping`.
- Statement timeout, lock timeout, and idle transaction timeout protect long-running queries and stale transactions.
- Redis-backed cache, sessions, and rate limiting avoid per-process memory fragmentation and enable horizontal scaling.
- Celery worker pool selection adapts to platform; concurrency can be tuned via environment variables.
- Task queues separate critical work from bulk work.
- Socket.IO message queue is disabled when the async driver is not properly monkey patched, preventing connection failures under gevent or eventlet.
- Startup Redis probes fail closed in deployed environments to avoid silent fallback to local-only state.

Recommended operational practices:

- Keep Redis reachable in production; do not allow silent fallback to filesystem sessions or in-memory caches.
- Tune Celery concurrency and worker pool based on host memory and task profile.
- Monitor queue depth, dead letters, and task retry counts.
- Use UTC consistently for persistence and scheduling.
- Enable audit retention and log redaction in production.
- Rotate secrets independently from application secret keys where required.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

Common startup and runtime issues include:

- Missing or invalid encryption key, secret key, or database URL.
- Unreachable Redis in deployed mode.
- Flask-Session missing in deployed mode.
- Socket.IO disabled because of bare CLI invocation or unsupported async driver.
- Timezone mismatch on new PostgreSQL connections.
- Disabled modules causing route resolution warnings.
- Celery worker pool failures on unsupported platforms.

Diagnostic steps:

1. Check startup logs printed by `create_app()` for resolved database, Redis, debug mode, host, and port.
2. Verify `APP_ENV` and `FLASK_ENV` match intended deployment mode.
3. Confirm Redis URL is reachable and percent-encoded correctly when passwords contain special characters.
4. Ensure `SOCKETIO_ENABLED` matches expected behavior and that gevent/eventlet are properly configured if using a Redis message queue.
5. Confirm PostgreSQL connections assert UTC.
6. Inspect Celery worker pool and concurrency environment variables.
7. Review audit logs and compliance reports for operator actions.

**Section sources**
- [app/__init__.py:503-543](file://app/__init__.py#L503-L543)
- [app/__init__.py:720-776](file://app/__init__.py#L720-L776)
- [app/__init__.py:254-280](file://app/__init__.py#L254-L280)
- [app/config.py:607-681](file://app/config.py#L607-L681)
- [app/celery_app.py:37-67](file://app/celery_app.py#L37-L67)

## Conclusion

Pamoja’s architecture balances modularity with operational cohesion. The Flask application factory centralizes startup, configuration, extension initialization, and blueprint registration. Shared platform foundations provide authentication, authorization, caching, sessions, rate limiting, audit logging, notifications, background processing, and real-time streaming. Independent business domains retain ownership of their models, services, routes, and state transitions.

Technical decisions favor predictable deployment behavior: PostgreSQL with SQLAlchemy and UTC enforcement, Redis for distributed state, Celery for background work, and Socket.IO for real-time features when safely enabled. Multi-tenant operations are supported through a unified identity context and organization workspace model that keeps navigation and policy lookup separate from domain ownership and financial authorization.

For production readiness, operators should ensure Redis is reachable, configure Celery workers appropriately, enforce UTC timezones, enable audit retention, rotate secrets securely, and validate module flags through the dashboard rather than relying solely on startup defaults.

[No sources needed since this section summarizes without analyzing specific files]