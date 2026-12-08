# Health & Discovery API

<cite>
**Referenced Files in This Document**
- [health.py](file://app/api/health.py)
- [discovery.py](file://app/api/discovery.py)
- [__init__.py](file://app/__init__.py)
- [module_toggle_service.py](file://app/utils/module_toggle_service.py)
- [network.py](file://app/utils/network.py)
- [extensions.py](file://app/extensions.py)
- [routes.py](file://app/monitor/routes.py)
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
This document specifies the Health and Discovery APIs used for system health monitoring, dependency readiness checks, module status enumeration, and development-time service discovery. It covers HTTP methods, URL patterns, response schemas, security constraints, and operational guidance for production environments.

## Project Structure
The Health and Discovery endpoints are implemented as Flask blueprints and registered during application startup:
- Health endpoints live under /api/health with liveness (/ping), readiness (/ready), and module status (/modules).
- Discovery endpoints live under /api/v1/discovery and are enabled only in development or testing contexts.

```mermaid
graph TB
A["Flask App"] --> B["Health Blueprint<br/>/api/health"]
A --> C["Discovery Blueprint<br/>/api/v1/discovery (dev only)"]
B --> D["Database Check"]
B --> E["Redis Check"]
B --> F["Module Toggle Service"]
C --> G["Network Helpers"]
```

**Diagram sources**
- [__init__.py:1970-2000](file://app/__init__.py#L1970-L2000)
- [health.py:8-97](file://app/api/health.py#L8-L97)
- [discovery.py:10-54](file://app/api/discovery.py#L10-L54)

**Section sources**
- [__init__.py:1970-2000](file://app/__init__.py#L1970-L2000)

## Core Components
- Liveness endpoint: lightweight process check for orchestrators.
- Readiness endpoint: verifies database and Redis availability and returns a clear ready/not_ready signal.
- Module status endpoint: enumerates feature flags for core modules and their active state.
- Development discovery endpoint: returns LAN/USB/production endpoints for mobile auto-discovery.

Key implementation references:
- Health blueprint and routes: [health.py](file://app/api/health.py)
- Discovery blueprint and routes: [discovery.py](file://app/api/discovery.py)
- Application registration and environment gating: [__init__.py](file://app/__init__.py)
- Module toggle service: [module_toggle_service.py](file://app/utils/module_toggle_service.py)
- Network helpers for discovery: [network.py](file://app/utils/network.py)
- Shared extensions (rate limiter, redis client): [extensions.py](file://app/extensions.py)

**Section sources**
- [health.py:1-97](file://app/api/health.py#L1-L97)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [__init__.py:1970-2000](file://app/__init__.py#L1970-L2000)
- [module_toggle_service.py:1-113](file://app/utils/module_toggle_service.py#L1-L113)
- [network.py:1-99](file://app/utils/network.py#L1-L99)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)

## Architecture Overview
The health and discovery subsystem integrates with shared infrastructure:
- Database connectivity is probed via SQLAlchemy.
- Redis connectivity is probed via the lazy Redis client.
- Module flags are read from a database-backed toggle service.
- Discovery uses network utilities to enumerate LAN addresses and server binding.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Health as "Health Blueprint"
participant DB as "SQLAlchemy"
participant Redis as "Redis Client"
participant Modules as "ModuleToggleService"
Client->>Health : GET /api/health/ready
Health->>DB : SELECT 1
DB-->>Health : ok or error
alt Redis available
Health->>Redis : ping()
Redis-->>Health : pong
else Redis unavailable
Health-->>Client : not_ready (503)
end
Health-->>Client : {status : "ready"|"not_ready"}
```

**Diagram sources**
- [health.py:26-72](file://app/api/health.py#L26-L72)
- [extensions.py:72-108](file://app/extensions.py#L72-L108)

## Detailed Component Analysis

### Health Endpoints

#### GET /api/health/ping
- Purpose: Lightweight liveness probe for Docker/Nginx.
- Authentication: None.
- Rate limiting: Exempted.
- Response schema:
  - 200 OK: {"status": "ok"}

Operational notes:
- Intended for container orchestration and reverse proxy health checks.
- Does not validate dependencies.

**Section sources**
- [health.py:11-21](file://app/api/health.py#L11-L21)

#### GET /api/health/ready
- Purpose: Dependency readiness check.
- Authentication: None.
- Rate limiting: Exempted.
- Behavior:
  - Probes database connectivity.
  - Probes Redis if available; otherwise reports disabled.
  - Determines production mode from app config.
  - Honors REDIS_REQUIRED configuration.
- Response schema:
  - 200 OK when ready: {"status": "ready"}
  - 503 Service Unavailable when not ready: {"status": "not_ready"}

Configuration:
- REDIS_REQUIRED defaults to true in production-like environments unless overridden.

Security:
- The response intentionally omits internal details; logs contain diagnostic information.

**Section sources**
- [health.py:26-72](file://app/api/health.py#L26-L72)

#### GET /api/health/modules
- Purpose: Enumerate module feature flags and statuses.
- Authentication: Required (flask_login).
- Authorization: App owner or super_admin role required; otherwise 403.
- Behavior:
  - Iterates known modules and queries ModuleToggleService.is_enabled().
  - Returns per-module enabled flag, status string, and endpoint path when enabled.
- Response schema:
  - 200 OK:
    - modules: object keyed by module name
      - enabled: boolean
      - status: "active" | "disabled"
      - endpoint: string or null
    - total_modules: integer
    - enabled_count: integer

Feature flag source:
- Flags are persisted in SystemConfig under MODULE_FLAGS and merged with app config defaults.

**Section sources**
- [health.py:75-97](file://app/api/health.py#L75-L97)
- [module_toggle_service.py:19-86](file://app/utils/module_toggle_service.py#L19-L86)

### Discovery Endpoint

#### GET /api/v1/discovery/endpoints
- Purpose: Provide dynamic endpoint list for mobile auto-discovery in development.
- Authentication: None.
- Availability: Only registered when APP_ENV or FLASK_ENV indicates local/development/testing/phone-preview and not deployed runtime.
- Behavior:
  - Resolves scheme/port/SSL from environment.
  - Detects LAN IPv4 addresses.
  - Includes production, LAN, and USB endpoints with priorities.
- Response schema:
  - 200 OK:
    - endpoints: array of objects
      - url: string
      - type: "production" | "lan" | "usb"
      - priority: integer
    - default: string

Environment gating:
- Registration logic ensures this endpoint is not exposed in production deployments.

**Section sources**
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [network.py:11-99](file://app/utils/network.py#L11-L99)
- [__init__.py:1976-2000](file://app/__init__.py#L1976-L2000)

### Monitoring Dashboard Integration
- Owner/Super Admin dashboard at /monitor renders environment-aware metrics and Socket.IO status.
- Not part of the public health API but complements operational visibility.

**Section sources**
- [routes.py:12-37](file://app/monitor/routes.py#L12-L37)

## Dependency Analysis
The health and discovery components depend on shared services and configuration:
- Database: SQLAlchemy session used for readiness probing.
- Redis: Lazy client used for readiness probing and shared rate limiting.
- Module toggles: Database-backed SystemConfig values merged into app config.
- Network helpers: LAN address detection and server binding resolution.

```mermaid
graph LR
H["/api/health/*"] --> S["SQLAlchemy"]
H --> R["LazyRedis"]
H --> M["ModuleToggleService"]
D["/api/v1/discovery/*"] --> N["Network Helpers"]
A["App Startup"] --> H
A --> D
```

**Diagram sources**
- [health.py:1-97](file://app/api/health.py#L1-L97)
- [discovery.py:1-55](file://app/api/discovery.py#L1-L55)
- [module_toggle_service.py:1-113](file://app/utils/module_toggle_service.py#L1-L113)
- [network.py:1-99](file://app/utils/network.py#L1-L99)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)
- [__init__.py:1970-2000](file://app/__init__.py#L1970-L2000)

**Section sources**
- [extensions.py:1-108](file://app/extensions.py#L1-L108)
- [module_toggle_service.py:1-113](file://app/utils/module_toggle_service.py#L1-L113)
- [network.py:1-99](file://app/utils/network.py#L1-L99)

## Performance Considerations
- Keep polling intervals conservative for /api/health/ready to avoid unnecessary load.
- Use /api/health/ping for high-frequency liveness checks; use /api/health/ready for readiness decisions.
- Avoid exposing /api/v1/discovery in production; it is intentionally gated behind environment checks.
- Ensure REDIS_REQUIRED aligns with deployment needs; disabling Redis requirement can reduce readiness failures in constrained environments.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Readiness returns not_ready:
  - Verify database connectivity and credentials.
  - Confirm Redis is reachable or set REDIS_REQUIRED=false if appropriate.
  - Inspect application logs for warnings emitted during readiness checks.
- Unauthorized on /api/health/modules:
  - Authenticate as an app owner or super_admin user.
- Discovery endpoint missing:
  - Ensure APP_ENV or FLASK_ENV is set to a development value and not deployed runtime.
- High latency on readiness:
  - Tune Redis connection timeouts and socket options in the lazy client configuration.

**Section sources**
- [health.py:26-72](file://app/api/health.py#L26-L72)
- [extensions.py:72-108](file://app/extensions.py#L72-L108)
- [__init__.py:1976-2000](file://app/__init__.py#L1976-L2000)

## Conclusion
The Health and Discovery APIs provide essential signals for orchestration, client bootstrapping, and operational awareness. Use /api/health/ping for liveness, /api/health/ready for dependency readiness, and /api/health/modules for feature flag enumeration. Restrict /api/v1/discovery to development contexts and integrate these endpoints into your monitoring and alerting pipelines for robust production operations.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Reference Summary

- GET /api/health/ping
  - Auth: None
  - Rate limit: Exempt
  - Response: {"status": "ok"}

- GET /api/health/ready
  - Auth: None
  - Rate limit: Exempt
  - Response: {"status": "ready"} (200) or {"status": "not_ready"} (503)

- GET /api/health/modules
  - Auth: Required
  - Role: App owner or super_admin
  - Response:
    - modules: { [moduleName]: { enabled: boolean, status: "active"|"disabled", endpoint: string|null } }
    - total_modules: number
    - enabled_count: number

- GET /api/v1/discovery/endpoints (development only)
  - Auth: None
  - Response:
    - endpoints: [{ url: string, type: "production"|"lan"|"usb", priority: number }]
    - default: string

[No sources needed since this section aggregates previously analyzed endpoints]