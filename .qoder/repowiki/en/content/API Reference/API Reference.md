# API Reference

<cite>
**Referenced Files in This Document**
- [health.py](file://app/api/health.py)
- [discovery.py](file://app/api/discovery.py)
- [__init__.py](file://app/__init__.py)
- [routes.py](file://app/routes.py)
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
This document provides an authoritative reference for the Pamoja platform’s RESTful endpoints and real-time communication interfaces. It covers authentication, accommodation, transport, wallet, and events domains; WebSocket APIs for live updates, driver tracking, and booking status changes; API versioning and deprecation policies; client implementation patterns; security considerations; debugging and monitoring; and health check and discovery mechanisms.

Where applicable, this guide maps behavior to concrete source files so you can trace implementation details directly.

## Project Structure
The API surface is organized by domain modules under app/, with shared infrastructure (extensions, configuration, rate limiting, Redis, logging) initialized in the application factory. Health and discovery utilities are exposed as dedicated blueprints under app/api/.

```mermaid
graph TB
subgraph "API Layer"
H["Health Blueprint<br/>/api/health"]
D["Discovery Blueprint<br/>/api/v1/discovery"]
end
subgraph "Domain Modules"
A["Auth"]
ACC["Accommodation"]
T["Transport"]
W["Wallet"]
E["Events"]
end
subgraph "Shared Infrastructure"
CFG["Config & Environment"]
EXT["Extensions: DB, Redis, Limiter, Cache"]
LOG["Logging & Redaction"]
end
H --> EXT
D --> EXT
A --> EXT
ACC --> EXT
T --> EXT
W --> EXT
E --> EXT
CFG --> EXT
LOG --> EXT
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:545-800](file://app/__init__.py#L545-L800)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:545-800](file://app/__init__.py#L545-L800)
- [routes.py:1-72](file://app/routes.py#L1-L72)

## Core Components
- Health endpoints provide liveness and readiness checks plus module status reporting.
- Discovery endpoint returns development-only LAN and USB server endpoints for mobile auto-detection.
- Application factory initializes extensions, environment validation, Redis availability, rate limiting storage, and optional observability integrations.

Key responsibilities:
- Health: lightweight ping, dependency readiness, and authenticated module health.
- Discovery: resolve binding and enumerate endpoints for local/mobile clients.
- App bootstrap: validate secrets, database URL, Redis, configure cache and limiter, log startup state, and prepare Socket.IO runtime mode.

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:545-800](file://app/__init__.py#L545-L800)

## Architecture Overview
The platform exposes REST endpoints per domain and a small set of cross-cutting API utilities. Realtime features use Socket.IO with conditional Redis queue support depending on async mode and monkey-patching state.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask App"
participant Health as "Health Blueprint"
participant Ext as "Extensions (DB, Redis, Limiter)"
participant Module as "Domain Module"
Client->>Flask : GET /api/health/ping
Flask->>Health : route handler
Health-->>Client : {"status" : "ok"}
Client->>Flask : GET /api/health/ready
Flask->>Ext : SELECT 1, redis.ping()
Ext-->>Flask : component states
Flask-->>Client : {"status" : "ready|not_ready"}
Client->>Flask : GET /api/health/modules
Flask->>Module : ModuleToggleService.is_enabled(...)
Module-->>Flask : enabled flags
Flask-->>Client : {modules : [...], total_modules, enabled_count}
```

**Diagram sources**
- [health.py:11-98](file://app/api/health.py#L11-L98)
- [__init__.py:720-786](file://app/__init__.py#L720-L786)

## Detailed Component Analysis

### Health Endpoints
- GET /api/health/ping
  - Purpose: Liveness probe for Docker/Nginx. No auth required. Exempt from global rate limit.
  - Response: {"status": "ok"}
  - Status: 200

- GET /api/health/ready
  - Purpose: Readiness check verifying database and Redis availability.
  - Behavior:
    - Database: attempts SELECT 1; marks unavailable on error.
    - Redis: checks REDIS_AVAILABLE; pings if available; marks unavailable otherwise.
    - Production mode detection based on APP_ENV/FLASK_ENV and TESTING flag.
    - REDIS_REQUIRED defaults to production_mode unless overridden.
  - Response: {"status": "ready" | "not_ready"}
  - Status: 200 or 503

- GET /api/health/modules
  - Purpose: Report enabled/disabled modules for monitoring.
  - Auth: Requires login; restricted to app owner or super_admin.
  - Response: {modules:{[module]:{enabled,status,endpoint}}, total_modules, enabled_count}
  - Status: 200 or 403

```mermaid
flowchart TD
Start(["Request /api/health/ready"]) --> CheckDB["Attempt SELECT 1"]
CheckDB --> DBOK{"Database OK?"}
DBOK --> |No| SetDBUnavail["Set database_state = unavailable"]
DBOK --> |Yes| CheckRedis["Check REDIS_AVAILABLE and ping"]
SetDBUnavail --> CheckRedis
CheckRedis --> RedisOK{"Redis OK or not required?"}
RedisOK --> |No| SetRedisUnavail["Set redis_state = unavailable"]
RedisOK --> |Yes| EnvEval["Evaluate production_mode and REDIS_REQUIRED"]
SetRedisUnavail --> EnvEval
EnvEval --> Decide["dependencies_ready = database ok AND (redis ok OR not required)"]
Decide --> Return["Return ready/not_ready with 200/503"]
```

**Diagram sources**
- [health.py:26-72](file://app/api/health.py#L26-L72)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)

### Discovery Endpoint
- GET /api/v1/discovery/endpoints
  - Purpose: Development-only endpoint returning LAN IPs and preferred URLs for mobile auto-discovery.
  - Behavior:
    - Resolves scheme, port, SSL from environment via resolve_server_binding().
    - Detects LAN IPv4 addresses.
    - Returns ordered list including production, LAN, and USB reverse tunnel entries.
  - Response: {endpoints:[{url,type,priority}], default:"https://www.pamoja.space"}
  - Note: Must not be registered in deployed runtime.

```mermaid
flowchart TD
Start(["GET /api/v1/discovery/endpoints"]) --> Resolve["resolve_server_binding()"]
Resolve --> Scan["detect_lan_ipv4s()"]
Scan --> Build["Build endpoints list:<br/>production + lan + usb"]
Build --> Respond["Return JSON with endpoints and default"]
```

**Diagram sources**
- [discovery.py:13-54](file://app/api/discovery.py#L13-L54)

**Section sources**
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)

### Authentication and Authorization
- Session-based authentication is used across protected routes.
- Role checks:
  - App owner and super_admin roles gate sensitive operations such as module health.
- CSRF protection is integrated via Flask-WTF CSRF.
- Rate limiting is applied globally except where explicitly exempted (e.g., /api/health/ping).

Implementation notes:
- Login-required decorators protect endpoints that require identity.
- Global limiter storage uses memory in development and Redis in production.

**Section sources**
- [health.py:75-98](file://app/api/health.py#L75-L98)
- [__init__.py:759-786](file://app/__init__.py#L759-L786)

### Accommodation Domain
- The accommodation module contains models, services, state machines, and sockets for booking workflows.
- Realtime updates are supported through a dedicated sockets module.
- Routes are defined within the accommodation package and registered during application bootstrap.

For exact endpoints, refer to the accommodation routes file and its socket handlers.

**Section sources**
- [routes.py:1-72](file://app/routes.py#L1-L72)

### Transport Domain
- Transport includes API controllers, services, listeners, and event integration points.
- Driver tracking and booking lifecycle updates are coordinated via services and listeners.
- Realtime capabilities integrate with the platform’s Socket.IO layer.

For exact endpoints, refer to the transport API directory and service implementations.

**Section sources**
- [routes.py:1-72](file://app/routes.py#L1-L72)

### Wallet Domain
- Wallet provides payment flows, escrow, and account management.
- Security and fraud prevention are documented in wallet architecture and security guides.
- Middleware enforces authorization and transaction integrity.

For exact endpoints, refer to the wallet API and routes.

**Section sources**
- [routes.py:1-72](file://app/routes.py#L1-L72)

### Events Domain
- Events manages registration, inventory, assignments, and guest coordination.
- Integration with accommodation and payments is handled via services and signals.
- Realtime updates may be emitted for booking status changes.

For exact endpoints, refer to the events API and routes.

**Section sources**
- [routes.py:1-72](file://app/routes.py#L1-L72)

### WebSocket APIs
- Socket.IO is conditionally enabled based on CLI invocation, environment variables, and SystemConfig.
- Async mode selection prefers explicit settings, then auto-detects drivers (eventlet, gevent_uwsgi, gevent, threading).
- Redis queue usage is gated by whether the selected async mode has monkey-patched sockets; otherwise, it falls back to in-memory single-process manager.

Connection handling:
- If running as a bare CLI invocation, Socket.IO is disabled.
- Environment variable SOCKETIO_ENABLED overrides persisted config when present.
- In production-like environments without Redis, Socket.IO remains functional using in-memory mode.

Realtime interaction patterns:
- Live updates, driver tracking, and booking status changes are emitted through namespaces and channels managed by domain-specific socket modules.

```mermaid
flowchart TD
Boot["Application boot"] --> CLI{"Bare CLI invocation?"}
CLI --> |Yes| Disable["Disable Socket.IO"]
CLI --> |No| EnvCheck["Read SOCKETIO_ENABLED env"]
EnvCheck --> Mode["Resolve async_mode"]
Mode --> Queue{"Queue allowed?"}
Queue --> |Yes| RedisQ["Use Redis message queue"]
Queue --> |No| MemQ["Use in-memory queue"]
RedisQ --> Ready["Socket.IO ready"]
MemQ --> Ready
```

**Diagram sources**
- [__init__.py:254-280](file://app/__init__.py#L254-L280)
- [__init__.py:376-432](file://app/__init__.py#L376-L432)

**Section sources**
- [__init__.py:254-280](file://app/__init__.py#L254-L280)
- [__init__.py:376-432](file://app/__init__.py#L376-L432)

## Dependency Analysis
- Health and discovery blueprints depend on shared extensions:
  - Database session for readiness checks.
  - Redis client for caching, sessions, and rate limiting.
  - Limiter for request throttling.
- Application factory wires:
  - Config loading and environment validation.
  - Encryption key and secret key guards.
  - Database URI validation and fallbacks.
  - Redis availability and cache configuration.
  - Rate limiter storage selection (memory vs Redis).
  - Optional Sentry integration for observability.

```mermaid
graph LR
A["Health Blueprint"] --> EX["Extensions"]
B["Discovery Blueprint"] --> EX
C["App Factory"] --> EX
EX --> DB["SQLAlchemy"]
EX --> RD["Redis"]
EX --> LM["Rate Limiter"]
EX --> CA["Cache"]
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:720-786](file://app/__init__.py#L720-L786)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:720-786](file://app/__init__.py#L720-L786)

## Performance Considerations
- Use /api/health/ping for frequent liveness probes; it is exempt from rate limits.
- Prefer /api/health/ready for deployment orchestration readiness checks; avoid polling too frequently to reduce load.
- Keep discovery endpoint usage limited to development; it is not intended for production.
- Monitor Redis connectivity; failures in production cause startup errors to prevent silent fallbacks.
- Leverage in-memory Socket.IO queue only for single-process scenarios; enable Redis queue when using multi-worker deployments with proper async mode and monkey-patching.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Health checks:
  - If /api/health/ready returns not_ready, inspect database connectivity and Redis availability logs.
  - Ensure REDIS_REQUIRED aligns with deployment expectations; override via configuration if necessary.
- Discovery:
  - Confirm resolve_server_binding() reflects correct host/port/SSL settings.
  - Verify LAN IP detection works in your network environment.
- Authentication:
  - Confirm CSRF tokens are included for state-changing requests.
  - Validate role requirements for protected endpoints.
- Rate limiting:
  - Check limiter storage URI; development uses memory, production uses Redis.
  - Review exemptions for critical endpoints like health ping.

**Section sources**
- [health.py:26-72](file://app/api/health.py#L26-L72)
- [discovery.py:28-54](file://app/api/discovery.py#L28-L54)
- [__init__.py:759-786](file://app/__init__.py#L759-L786)

## Conclusion
The Pamoja platform exposes a clear set of health and discovery endpoints alongside domain-specific APIs. The application factory ensures robust initialization, environment validation, and safe fallbacks. Realtime capabilities are configurable and resilient, adapting to deployment constraints. Consumers should rely on health checks for orchestration, respect rate limits and authentication requirements, and implement retry logic with exponential backoff for transient failures.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Versioning and Deprecation Policies
- Versioning:
  - Discovery endpoints are prefixed with /api/v1/.
  - Health endpoints are unversioned utility routes.
- Deprecation:
  - Discovery is marked development-only and must not ship in production.
  - Introduce new versions under distinct prefixes when evolving contracts.
- Backward compatibility:
  - Avoid breaking changes to existing response schemas.
  - Add fields incrementally and mark deprecated fields before removal.

**Section sources**
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)

### Security Considerations
- CSRF protection is enabled via Flask-WTF CSRF.
- Input validation is enforced at route and service layers.
- Output sanitization is handled by serializers and templates.
- Authorization checks enforce role-based access for sensitive endpoints.
- Secrets and encryption keys are validated at startup; production fails closed if misconfigured.

**Section sources**
- [__init__.py:635-676](file://app/__init__.py#L635-L676)
- [health.py:75-98](file://app/api/health.py#L75-L98)

### Debugging Tools and Monitoring
- Logging:
  - Structured request logs include id, user, method, route, status, bytes, duration, and DB time.
  - Startup banner prints resolved environment and dependencies.
- Observability:
  - Optional Sentry integration can be enabled via configuration.
- Metrics:
  - Use /api/health/modules to monitor module toggles and status.

**Section sources**
- [__init__.py:144-207](file://app/__init__.py#L144-L207)
- [__init__.py:503-542](file://app/__init__.py#L503-L542)
- [health.py:75-98](file://app/api/health.py#L75-L98)

### Practical Client Implementation Examples
- Authentication flow:
  - Obtain session via login endpoint; include CSRF token for subsequent writes.
  - Refresh tokens or re-authenticate on 401 responses.
- Data serialization:
  - Parse JSON responses consistently; handle nulls and missing fields gracefully.
- Error handling:
  - Retry on 429 with backoff; handle 503 from readiness checks by waiting.
  - Log structured errors with request IDs for tracing.
- Retry logic:
  - Implement exponential backoff with jitter for transient failures.
  - Cap retries and fail fast on persistent errors.

[No sources needed since this section provides general guidance]