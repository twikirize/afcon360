# Technology Stack

<cite>
**Referenced Files in This Document**
- [requirements.txt](file://requirements.txt)
- [app.py](file://app.py)
- [app/config.py](file://app/config.py)
- [app/extensions.py](file://app/extensions.py)
- [app/celery_app.py](file://app/celery_app.py)
- [app/realtime.py](file://app/realtime.py)
- [docker-compose.yml](file://docker-compose.yml)
- [Dockerfile.production](file://Dockerfile.production)
- [migrations/alembic.ini](file://migrations/alembic.ini)
- [docker/nginx/nginx.conf](file://docker/nginx/nginx.conf)
- [templates/base.html](file://templates/base.html)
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
This document describes the complete technology stack powering the Pamoja platform. It explains why each component was chosen, how it fits into the multi-domain architecture, and where it integrates with the application. The stack centers on a modern Python web framework, an enterprise-grade relational database, Redis-backed caching and background processing, real-time communication, secure authentication, containerized deployment, and a responsive frontend built with Bootstrap and Jinja templates. Testing is supported by pytest and Flask test helpers.

## Project Structure
The repository organizes backend modules under `app/`, configuration and environment loading in `app/config.py`, shared extensions in `app/extensions.py`, Celery task wiring in `app/celery_app.py`, and runtime Socket.IO controls in `app/realtime.py`. Deployment is defined through Docker Compose and production Dockerfiles, while Nginx provides reverse proxying. Database migrations live under `migrations/` and are driven by Alembic through Flask-Migrate. Frontend assets and Jinja templates live under `static/` and `templates/`.

```mermaid
graph TB
Client["Browser"] --> Nginx["Nginx Reverse Proxy"]
Nginx --> Gunicorn["Gunicorn + Flask"]
Gunicorn --> SQLAlchemy["SQLAlchemy ORM"]
SQLAlchemy --> PostgreSQL["PostgreSQL 15+"]
Gunicorn --> Redis["Redis 7.x"]
Gunicorn --> SocketIO["Flask-SocketIO"]
Gunicorn --> Celery["Celery Workers"]
Celery --> Redis
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [app.py:156-168](file://app.py#L156-L168)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

**Section sources**
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)

## Core Components
- Python 3.10+ runtime with Flask 3.1.2 as the WSGI application server.
- SQLAlchemy 2.0.44 for object-relational mapping and Alembic via Flask-Migrate for schema migrations.
- PostgreSQL 15+ as the primary relational store.
- Redis 7.x for session storage, rate limiting, caching, Celery broker/backend, and optional Socket.IO message queue.
- Celery 5.4.0 for asynchronous tasks and scheduled jobs.
- Flask-SocketIO 5.6.1 for real-time events.
- Flask-Login for session-based authentication and Argon2 password hashing via argon2-cffi.
- Gunicorn as the production WSGI server.
- Nginx as the reverse proxy and static asset boundary.
- Bootstrap 5 and Jinja templates for the user interface.
- pytest and pytest-flask for unit and integration testing.

**Section sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)
- [app/realtime.py:1-95](file://app/realtime.py#L1-L95)

## Architecture Overview
Pamoja uses a layered architecture:
- Presentation layer: Nginx serves static assets and proxies dynamic requests to Gunicorn.
- Application layer: Flask routes handle HTTP requests, render Jinja templates, enforce CSRF and rate limits, and manage sessions.
- Data layer: SQLAlchemy models map to PostgreSQL tables; Alembic manages migrations.
- Background layer: Celery workers process async tasks using Redis as the broker and result backend.
- Real-time layer: Flask-SocketIO enables event-driven updates, optionally backed by Redis pub/sub when available.
- Caching and security: Redis stores sessions, rate limit counters, and caches; Argon2 hashes passwords securely.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Nginx as "Nginx"
participant Flask as "Flask App"
participant DB as "PostgreSQL"
participant Cache as "Redis"
participant Queue as "Celery Broker"
Browser->>Nginx : HTTP Request
Nginx->>Flask : Proxy to Gunicorn
Flask->>DB : Query via SQLAlchemy
DB-->>Flask : Results
Flask->>Cache : Read/Write Session or Cache
Flask->>Queue : Enqueue Task (optional)
Queue-->>Flask : Task Result (optional)
Flask-->>Nginx : Rendered Response
Nginx-->>Browser : HTML/Assets
```

**Diagram sources**
- [docker-compose.yml:85-124](file://docker-compose.yml#L85-L124)
- [app/config.py:263-340](file://app/config.py#L263-L340)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)

## Detailed Component Analysis

### Python and Flask
- Purpose: Provide the web framework, request lifecycle, routing, template rendering, and extension integration.
- Version compatibility: Python 3.10+ runtime; Flask 3.1.2 with Werkzeug 3.1.3.
- Integration points:
  - Application entry point initializes logging, creates the app, configures template filters and context processors, and runs the Socket.IO server in development.
  - Configuration is loaded from layered `.env` files and environment variables.
  - Extensions such as SQLAlchemy, Migrate, Login, CSRF, Limiter, Cache, Mail, and SocketIO are registered centrally.

```mermaid
flowchart TD
Start(["Process Start"]) --> LoadEnv["Load .env layers"]
LoadEnv --> CreateApp["Create Flask App"]
CreateApp --> RegisterExtensions["Register Extensions"]
RegisterExtensions --> ConfigureSocketIO["Configure Socket.IO"]
ConfigureSocketIO --> RunServer["Run Gunicorn / Dev Server"]
```

**Diagram sources**
- [app.py:1-43](file://app.py#L1-L43)
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)

**Section sources**
- [app.py:1-168](file://app.py#L1-L168)
- [app/config.py:228-340](file://app/config.py#L228-L340)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)

### Database Layer: PostgreSQL and SQLAlchemy
- Purpose: Store domain data with strong consistency and support complex queries across transport, accommodation, events, identity, wallet, and compliance domains.
- Version compatibility: PostgreSQL 15+; SQLAlchemy 2.0.44; psycopg2-binary 2.9.11.
- Integration points:
  - Connection URL and engine options are configured via environment variables, including isolation level, pool sizing, timeouts, and UTC timezone settings.
  - Flask-Migrate wraps Alembic for migration management.
  - Testing configuration isolates a separate test database.

```mermaid
classDiagram
class Config {
+SQLALCHEMY_DATABASE_URI
+SQLALCHEMY_ENGINE_OPTIONS
+validate_for_production()
}
class Extensions {
+db : SQLAlchemy
+migrate : Migrate
}
class Migrations {
+alembic.ini
}
Config --> Extensions : "provides URI and options"
Extensions --> Migrations : "drives Alembic"
```

**Diagram sources**
- [app/config.py:263-298](file://app/config.py#L263-L298)
- [app/extensions.py:14-16](file://app/extensions.py#L14-L16)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)

**Section sources**
- [app/config.py:263-298](file://app/config.py#L263-L298)
- [app/config.py:701-753](file://app/config.py#L701-L753)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)

### Caching, Sessions, and Rate Limiting with Redis
- Purpose: Provide fast session storage, distributed rate limiting, caching, and a reliable broker/backend for Celery.
- Version compatibility: Redis 7.x; Flask-Caching 2.3.1; Flask-Limiter 4.0.0; redis-py 7.1.0.
- Integration points:
  - Sessions are stored in Redis with configurable lifetime and cookie security flags.
  - Rate limiting uses a fixed-window strategy keyed by authenticated user or IP.
  - A lazy Redis client validates connectivity at first use.
  - Celery broker and result backend both default to the same Redis URL.

```mermaid
flowchart TD
App["Flask App"] --> Session["Redis Sessions"]
App --> Limits["Rate Limit Counters"]
App --> Cache["Application Cache"]
App --> Broker["Celery Broker"]
App --> Backend["Celery Result Backend"]
```

**Diagram sources**
- [app/config.py:300-340](file://app/config.py#L300-L340)
- [app/extensions.py:55-108](file://app/extensions.py#L55-L108)
- [app/celery_app.py:76-80](file://app/celery_app.py#L76-L80)

**Section sources**
- [app/config.py:300-340](file://app/config.py#L300-L340)
- [app/extensions.py:55-108](file://app/extensions.py#L55-L108)

### Background Processing with Celery
- Purpose: Offload long-running and periodic work such as webhook processing, reminders, cleanup, backups, and transport recovery tasks.
- Version compatibility: Celery 5.4.0; Kombu 5.6.2; amqp 5.3.1; billiard 4.2.4.
- Integration points:
  - The Celery factory wires task modules, beat schedules, queue routing, and cross-platform worker pools.
  - Tasks run within a Flask application context to access services and models safely.
  - Periodic tasks include event relay, notification scheduling, account closure, and transport dispatch recovery.

```mermaid
sequenceDiagram
participant Web as "Flask Web"
participant Broker as "Redis Broker"
participant Worker as "Celery Worker"
participant AppCtx as "Flask App Context"
Web->>Broker : Enqueue Task
Broker-->>Worker : Dispatch Task
Worker->>AppCtx : Bind Flask Context
Worker->>Worker : Execute Task Logic
Worker-->>Broker : Store Result
```

**Diagram sources**
- [app/celery_app.py:69-94](file://app/celery_app.py#L69-L94)
- [app/celery_app.py:99-233](file://app/celery_app.py#L99-L233)
- [app/celery_app.py:301-336](file://app/celery_app.py#L301-L336)

**Section sources**
- [app/celery_app.py:1-341](file://app/celery_app.py#L1-L341)

### Real-Time Communication with Socket.IO
- Purpose: Enable live updates for dashboards, production console streaming, and module-specific real-time features.
- Version compatibility: Flask-SocketIO 5.6.1; python-engineio 4.13.3; python-socketio 5.16.3.
- Integration points:
  - The dev server runs Socket.IO directly; production relies on Gunicorn and optional Redis message queue.
  - CLI processes detect one-shot invocations and disable Socket.IO initialization to avoid blocking on Redis.
  - Effective enablement respects environment variables and persisted system configuration.

```mermaid
flowchart TD
Start(["Process Start"]) --> DetectCLI{"One-shot CLI?"}
DetectCLI --> |Yes| Disable["Disable Socket.IO"]
DetectCLI --> |No| CheckEnv{"SOCKETIO_ENABLED?"}
CheckEnv --> |False| Disable
CheckEnv --> |True| Init["Initialize Socket.IO"]
Init --> QueueCheck{"Redis Message Queue Available?"}
QueueCheck --> |Yes| UseQueue["Use Redis Pub/Sub"]
QueueCheck --> |No| SingleProc["Single-Process Mode"]
```

**Diagram sources**
- [app/realtime.py:13-95](file://app/realtime.py#L13-L95)
- [app.py:156-168](file://app.py#L156-L168)
- [app/config.py:308-314](file://app/config.py#L308-L314)

**Section sources**
- [app/realtime.py:1-95](file://app/realtime.py#L1-L95)
- [app.py:156-168](file://app.py#L156-L168)

### Authentication and Password Hashing
- Purpose: Secure login, session management, and robust password hashing.
- Version compatibility: Flask-Login 0.6.3; argon2-cffi 25.1.0; passlib 1.7.4.
- Integration points:
  - Flask-Login manages current user and session protection.
  - Password verification supports modern Argon2 hashes and includes legacy fallback handling.
  - Security policy readers centralize owner MFA behavior and fail closed on errors.

```mermaid
classDiagram
class LoginManager {
+login_view
+session_protection
}
class User {
+verify_password(hash, answer)
+record_failed_login(session)
}
class SecurityPolicy {
+owner_mfa_required()
}
LoginManager --> User : "loads current_user"
SecurityPolicy --> User : "enforces policies"
```

**Diagram sources**
- [app/extensions.py:18-22](file://app/extensions.py#L18-L22)
- [app/identity/models/user.py:408-450](file://app/identity/models/user.py#L408-L450)
- [app/auth/security_policy.py:1-39](file://app/auth/security_policy.py#L1-L39)

**Section sources**
- [app/extensions.py:18-22](file://app/extensions.py#L18-L22)
- [app/identity/models/user.py:408-450](file://app/identity/models/user.py#L408-L450)
- [app/auth/security_policy.py:1-39](file://app/auth/security_policy.py#L1-L39)

### Deployment Technologies: Gunicorn, Docker Compose, and Nginx
- Purpose: Containerize services, scale horizontally, and provide a hardened reverse proxy.
- Version compatibility: Gunicorn 26.2.0; Docker Compose v3.9; Nginx Alpine image.
- Integration points:
  - Docker Compose defines PostgreSQL, Redis, Flask web, Celery worker, Celery Beat, and Nginx services with health checks and resource limits.
  - Production Dockerfile installs system dependencies, sets non-root user, and runs migrations via entrypoint.
  - Nginx configuration includes worker connections, keepalive, and includes per-site configs.

```mermaid
graph TB
subgraph "Compose Services"
PG["PostgreSQL 15"]
RD["Redis 7"]
WEB["Flask + Gunicorn"]
CELERY["Celery Worker"]
BEAT["Celery Beat"]
NGINX["Nginx"]
end
NGINX --> WEB
WEB --> PG
WEB --> RD
CELERY --> RD
BEAT --> RD
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)

**Section sources**
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)

### Frontend Technologies: Bootstrap 5, Jinja Templates, and JavaScript Modules
- Purpose: Deliver responsive UIs, theme switching, and interactive behaviors.
- Version compatibility: Bootstrap 5.3.0; Jinja2 3.1.6.
- Integration points:
  - Base template loads Bootstrap CSS, icons, theme styles, and PWA metadata.
  - Template blocks and macros organize page-specific content and scripts.
  - JavaScript modules implement timers, modal interactions, and UI state management.

```mermaid
flowchart TD
Base["base.html"] --> Bootstrap["Bootstrap CSS"]
Base --> Theme["Theme Variables & Components"]
Base --> ModuleStyles["Module Styles"]
Base --> Scripts["JavaScript Modules"]
Base --> PWA["Manifest & Icons"]
```

**Diagram sources**
- [templates/base.html:18-79](file://templates/base.html#L18-L79)
- [templates/base.html:214-292](file://templates/base.html#L214-L292)

**Section sources**
- [templates/base.html:1-800](file://templates/base.html#L1-L800)

### Testing Frameworks: pytest and pytest-flask
- Purpose: Validate application logic, endpoints, and Flask integration.
- Version compatibility: pytest 9.1.1; pytest-flask 1.3.0; coverage 7.13.5.
- Integration points:
  - Test configuration overrides CSRF, sessions, and rate limiting for isolated execution.
  - Tests cover auth flows, transport contracts, notifications, and database schemas.

**Section sources**
- [requirements.txt:88-90](file://requirements.txt#L88-L90)
- [app/config.py:701-753](file://app/config.py#L701-L753)

## Dependency Analysis
The platform’s dependencies form clear boundaries:
- Flask depends on Werkzeug, Jinja2, and extensions.
- SQLAlchemy depends on psycopg2-binary for PostgreSQL.
- Celery depends on Kombu and AMQP, communicating with Redis.
- Flask-SocketIO depends on python-engineio and optionally Redis for cross-process messaging.
- Nginx proxies to Gunicorn, which hosts Flask.

```mermaid
graph LR
Flask["Flask 3.1.2"] --> Werkzeug["Werkzeug 3.1.3"]
Flask --> Jinja2["Jinja2 3.1.6"]
Flask --> SQLAlchemy["SQLAlchemy 2.0.44"]
SQLAlchemy --> Psycopg2["psycopg2-binary 2.9.11"]
Flask --> SocketIO["Flask-SocketIO 5.6.1"]
SocketIO --> EngineIO["python-engineio 4.13.3"]
Flask --> Celery["Celery 5.4.0"]
Celery --> Kombu["Kombu 5.6.2"]
Celery --> Redis["Redis 7.x"]
Flask --> Redis
```

**Diagram sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)

**Section sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)

## Performance Considerations
- Database pooling and timeouts are tuned via engine options to prevent connection exhaustion and long-running transactions.
- Redis memory limits and eviction policies protect against unbounded growth.
- Celery worker pools and concurrency are selected per platform to balance CPU and I/O-bound tasks.
- Rate limiting protects endpoints from abuse and reduces load spikes.
- Static assets are served by Nginx to minimize application overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If Socket.IO fails to start in CLI commands, ensure one-shot detection is working and that `SOCKETIO_ENABLED` is set appropriately.
- If Redis connectivity fails, verify the URL encoding of passwords and that the service is healthy before app startup.
- If migrations fail, confirm PostgreSQL credentials and that Alembic script location points to the correct directory.
- If Nginx returns 502 errors, check that Gunicorn is listening and that upstream configuration matches the Flask port.

**Section sources**
- [app/realtime.py:13-95](file://app/realtime.py#L13-L95)
- [app/extensions.py:71-108](file://app/extensions.py#L71-L108)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)

## Conclusion
Pamoja’s technology stack combines a mature Python web framework, a robust relational database, Redis-powered caching and background processing, real-time communication, secure authentication, and containerized deployment. Each component is version-aligned and integrated through explicit configuration and extension wiring. Together, they support a scalable, multi-domain platform capable of handling transport, accommodation, events, identity, wallet, and compliance workflows with strong operational controls.