# Architecture Overview

<cite>
**Referenced Files in This Document**
- [app/__init__.py](file://app/__init__.py)
- [app/config.py](file://app/config.py)
- [app/extensions.py](file://app/extensions.py)
- [app/celery_app.py](file://app/celery_app.py)
- [README.md](file://README.md)
- [app/core/model_registry.py](file://app/core/model_registry.py)
- [app/identity/models/roles_permission.py](file://app/identity/models/roles_permission.py)
- [app/auth/__init__.py](file://app/auth/__init__.py)
- [app/transport/api/__init__.py](file://app/transport/api/__init__.py)
- [app/notifications/events/outbox.py](file://app/notifications/events/outbox.py)
- [app/notifications/events/tasks.py](file://app/notifications/events/tasks.py)
- [app/notifications/_notification_implement.md](file://app/notifications/_notification_implement.md)
- [app/event_accommodation/__init__.py](file://app/event_accommodation/__init__.py)
- [app/transport/services/payment_methods.py](file://app/transport/services/payment_methods.py)
- [app/wallet/api/wallet_api.py](file://app/wallet/api/wallet_api.py)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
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
Pamoja is a modular Flask application that composes independent business domains into customer journeys while preserving strict domain ownership. The platform uses an application factory, centralized blueprint registration, layered configuration, shared identity and context, asynchronous task processing, and a transactional event backbone. Domains such as Accommodation, Transport, Tourism, Wallet, and Events remain reusable outside event workflows, but can be composed through documented service boundaries, shared identity/context, public references, notifications, and wallet/payment references.

## Project Structure
The repository follows a feature-oriented layout under `app/`. Core bootstrap logic lives in `app/__init__.py`, configuration in `app/config.py`, shared extensions in `app/extensions.py`, and Celery worker setup in `app/celery_app.py`. Domain modules are grouped by capability:

- Identity and authentication: `app/identity`, `app/auth`
- Platform foundations: `app/core`, `app/utils`, `app/models`
- Business domains: `app/accommodation`, `app/transport`, `app/tourism`, `app/wallet`, `app/events`, `app/event_accommodation`
- Cross-cutting services: `app/notifications`, `app/media`, `app/geo`, `app/admin`, `app/kyc`
- Infrastructure wiring: `app/celery_app.py`, `app/extensions.py`, `app/config.py`

```mermaid
graph TB
Client["Client Browser or Mobile App"] --> Flask["Flask Application Factory<br/>create_app()"]
Flask --> Blueprints["Central Blueprint Registration"]
Blueprints --> AuthBP["Auth & Onboarding"]
Blueprints --> IdentityBP["Identity & Organization"]
Blueprints --> AdminBP["Admin Console"]
Blueprints --> DomainAPIs["Domain APIs"]
DomainAPIs --> TransportAPI["Transport API"]
DomainAPIs --> WalletAPI["Wallet API"]
DomainAPIs --> EventAPI["Events API"]
DomainAPIs --> AccommodationAPI["Accommodation API"]
DomainAPIs --> TourismAPI["Tourism API"]
Flask --> Extensions["Shared Extensions<br/>DB, Cache, Limiter, Mail, Socket.IO"]
Flask --> Context["Identity & Operating Context"]
Context --> Policy["Authorization & Roles"]
Extensions --> PostgreSQL["PostgreSQL"]
Extensions --> Redis["Redis"]
Flask --> Celery["Celery Workers"]
Celery --> Tasks["Background Tasks"]
Tasks --> Notifications["Notifications & Events"]
Notifications --> Outbox["Transactional Outbox"]
Outbox --> EventBus["Event Bus / Streams"]
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:1-780](file://app/config.py#L1-L780)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

## Core Components
- Application factory: `create_app()` builds the Flask app, loads layered configuration, initializes extensions, registers blueprints, sets request lifecycle hooks, and wires observability and security headers.
- Configuration: `app/config.py` provides layered `.env` loading, environment-specific overrides, production validation, module flags, wallet features, rate limiting, session settings, and media/storage options.
- Shared extensions: `app/extensions.py` centralizes SQLAlchemy, migrations, login manager, CSRF, mail, limiter, cache, Socket.IO, and a lazy Redis client.
- Model registry: `app/core/model_registry.py` ensures deterministic model loading before ORM initialization to prevent relationship resolution failures.
- Celery worker: `app/celery_app.py` configures broker/backend, periodic tasks, queue routing, cross-platform worker pools, and Flask application context binding for background tasks.

Key responsibilities:
- Bootstrap order: configuration → extensions → models → blueprints → deferred startup work.
- Request lifecycle: correlation ID, structured logging, identity context loading, transaction cleanup, error handling, and CSP/security headers.
- Module isolation: optional imports with fallbacks, feature flags, and safe URL generation for disabled modules.

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/__init__.py:912-1206](file://app/__init__.py#L912-L1206)
- [app/__init__.py:1368-1587](file://app/__init__.py#L1368-L1587)
- [app/__init__.py:1595-2000](file://app/__init__.py#L1595-L2000)
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-780](file://app/config.py#L230-L780)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/core/model_registry.py:1-38](file://app/core/model_registry.py#L1-L38)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

## Architecture Overview
The Pamoja architecture separates concerns across layers:

- Presentation layer: Flask routes and blueprints expose web and API endpoints.
- Domain layer: Each business domain owns its models, services, state transitions, and policies.
- Integration layer: Notifications, events, payments, and external providers are integrated via adapters and documented boundaries.
- Infrastructure layer: PostgreSQL stores durable data; Redis provides caching, sessions, rate limiting, and message transport; Celery executes background tasks and scheduled jobs.

```mermaid
graph TB
subgraph "Presentation"
Routes["Flask Routes & Blueprints"]
Security["CSRF, CSP, HSTS, Permissions-Policy"]
end
subgraph "Platform Foundations"
Identity["Identity & Authentication"]
Context["Operating Context Resolver"]
Policy["Global & Org Authorization"]
Serializers["Model Serialization"]
end
subgraph "Business Domains"
Accommodation["Accommodation"]
Transport["Transport"]
Tourism["Tourism"]
Wallet["Wallet & Payments"]
Events["Events"]
EventAccommodation["Event-Accommodation Bridge"]
end
subgraph "Integration"
Notifications["Notifications"]
EventsBackbone["Event Backbone & Outbox"]
Geo["Geo Services"]
Media["Media Storage"]
end
subgraph "Infrastructure"
Postgres["PostgreSQL"]
Redis["Redis"]
Celery["Celery Workers"]
end
Routes --> Security
Routes --> Identity
Routes --> Context
Routes --> Policy
Routes --> Serializers
Identity --> Context
Context --> Policy
Accommodation --> Notifications
Transport --> Notifications
Tourism --> Notifications
Wallet --> Notifications
Events --> Notifications
EventAccommodation --> Accommodation
EventAccommodation --> Transport
Notifications --> EventsBackbone
EventsBackbone --> Celery
Celery --> Notifications
Accommodation --> Postgres
Transport --> Postgres
Tourism --> Postgres
Wallet --> Postgres
Events --> Postgres
EventAccommodation --> Postgres
Accommodation --> Redis
Transport --> Redis
Wallet --> Redis
Events --> Redis
Notifications --> Redis
Geo --> Postgres
Media --> Postgres
```

**Diagram sources**
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)
- [app/notifications/events/outbox.py:57-105](file://app/notifications/events/outbox.py#L57-L105)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [app/transport/api/__init__.py:1-35](file://app/transport/api/__init__.py#L1-L35)
- [app/event_accommodation/__init__.py:1-14](file://app/event_accommodation/__init__.py#L1-L14)

## Detailed Component Analysis

### Application Factory and Centralized Blueprint Registration
The application factory creates the Flask instance, validates configuration, initializes extensions, registers all blueprints, and installs request/response middleware. Blueprint registration is centralized and defensive:

- Core blueprints (auth, onboarding, admin, user, events, theme, KYC, profile, placeholder) are registered first.
- Optional blueprints (organization, compliance, auditor, support, moderator) are resolved lazily with import fallbacks.
- Feature-based blueprints (tourism, geo, transport, accommodation, feed, event-accommodation, wallet, notifications, event backbone, health, discovery) are imported conditionally and registered with appropriate prefixes.
- API blueprints (wallet, FX, webhooks, admin API, media, mobile API) are registered together; mobile API is exempt from cookie-CSRF because it uses bearer tokens.
- Template helpers, context processors, and utility processors inject module flags, links, CSRF tokens, and wallet status safely.

```mermaid
flowchart TD
Start(["create_app()"]) --> Config["Load Layered Configuration"]
Config --> Extensions["Initialize Extensions<br/>DB, Migrate, Login, CSRF, Limiter, Cache, Mail, Socket.IO"]
Extensions --> Models["Register All Models"]
Models --> Blueprints["Register Core Blueprints"]
Blueprints --> Optional["Resolve Optional Blueprints"]
Optional --> Feature["Register Feature Blueprints"]
Feature --> APIS["Register API Blueprints"]
APIS --> Middleware["Install Request/Response Middleware"]
Middleware --> Deferred["Deferred Startup Work"]
Deferred --> Ready(["App Ready"])
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)

### Layered Architecture and Domain Boundaries
Domains own their business rules, routes, services, data, and state transitions. Composition occurs through documented service boundaries:

- Accommodation owns property availability, reservations, rooms, and stay assignments.
- Transport owns journeys, vehicles, drivers, bookings, dispatch, and movement assignments.
- Events owns event and attendee relationships and can link participants to enabled Accommodation or Transport workflows.
- Wallet owns financial transactions and ledger state; payment method certification delegates to Wallet.
- Tourism remains independently usable and can be composed into journeys without requiring an event.

```mermaid
graph LR
User["Authenticated User"] --> Context["Operating Context"]
Context --> Policy["Authorization Policy"]
Policy --> Accommodation["Accommodation Service"]
Policy --> Transport["Transport Service"]
Policy --> Events["Events Service"]
Policy --> Wallet["Wallet Service"]
Events --> EventAccommodation["Event-Accommodation Bridge"]
EventAccommodation --> Accommodation
EventAccommodation --> Transport
Transport --> PaymentMethods["Payment Method Certification"]
PaymentMethods --> Wallet
```

**Diagram sources**
- [README.md:100-112](file://README.md#L100-L112)
- [app/transport/services/payment_methods.py:62-110](file://app/transport/services/payment_methods.py#L62-L110)
- [app/event_accommodation/__init__.py:1-14](file://app/event_accommodation/__init__.py#L1-L14)

**Section sources**
- [README.md:100-112](file://README.md#L100-L112)
- [app/transport/services/payment_methods.py:62-110](file://app/transport/services/payment_methods.py#L62-L110)
- [app/event_accommodation/__init__.py:1-14](file://app/event_accommodation/__init__.py#L1-L14)

### Data Flow From Client Requests Through Routes to Services and Database
A typical request flow:

1. Client sends HTTP request to a Flask route.
2. Before-request hooks set correlation ID, load identity context, and ensure a clean database transaction.
3. Route handler invokes domain services.
4. Domain services perform authorization checks against global and organization roles.
5. Services persist changes using SQLAlchemy within the scoped session.
6. After-response pipeline logs metrics, applies security headers, and returns JSON or rendered templates.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask Route"
participant Context as "Identity Context"
participant Policy as "Authorization Policy"
participant Service as "Domain Service"
participant DB as "PostgreSQL"
participant Response as "After-Request Pipeline"
Client->>Flask : HTTP Request
Flask->>Context : Load actor & effective user
Context-->>Flask : RequestContext populated
Flask->>Policy : Check role/permission
Policy-->>Flask : Authorized or denied
Flask->>Service : Execute business operation
Service->>DB : Persist changes
DB-->>Service : Success/Failure
Service-->>Flask : Result
Flask->>Response : Apply logging & security headers
Response-->>Client : HTTP Response
```

**Diagram sources**
- [app/__init__.py:912-1206](file://app/__init__.py#L912-L1206)
- [app/__init__.py:1368-1587](file://app/__init__.py#L1368-L1587)

**Section sources**
- [app/__init__.py:912-1206](file://app/__init__.py#L912-L1206)
- [app/__init__.py:1368-1587](file://app/__init__.py#L1368-L1587)

### Integration Patterns Between Domains
Composition patterns include:

- Service boundaries: Transport delegates payment method certification to Wallet rather than duplicating wallet logic.
- Public references: Domains communicate via stable public identifiers and documented APIs.
- Notifications: Domains emit domain events; notifications orchestrate delivery through policy and channels.
- Event backbone: Transactional outbox persists events atomically; Celery relays them to the event bus.
- Event-accommodation bridge: Coordinates event-scoped accommodation opportunities without collapsing domain ownership.

```mermaid
flowchart TD
Domain["Domain Service"] --> Emit["Emit Domain Event"]
Emit --> Outbox["Outbox Row"]
Outbox --> Commit["Commit Transaction"]
Commit --> Relay["Celery Relay Task"]
Relay --> Bus["Event Bus / Streams"]
Bus --> Notification["Notification Orchestrator"]
Notification --> Policy["Policy Engine"]
Policy --> Channels["Email / SMS / Push"]
```

**Diagram sources**
- [app/notifications/events/outbox.py:57-105](file://app/notifications/events/outbox.py#L57-L105)
- [app/notifications/events/tasks.py:74-108](file://app/notifications/events/tasks.py#L74-L108)
- [app/notifications/_notification_implement.md:886-934](file://app/notifications/_notification_implement.md#L886-L934)

**Section sources**
- [app/transport/services/payment_methods.py:62-110](file://app/transport/services/payment_methods.py#L62-L110)
- [app/notifications/events/outbox.py:57-105](file://app/notifications/events/outbox.py#L57-L105)
- [app/notifications/events/tasks.py:74-108](file://app/notifications/events/tasks.py#L74-L108)
- [app/notifications/_notification_implement.md:886-934](file://app/notifications/_notification_implement.md#L886-L934)
- [app/event_accommodation/__init__.py:1-14](file://app/event_accommodation/__init__.py#L1-L14)

### Infrastructure Layer With PostgreSQL, Redis, and Celery
- PostgreSQL: Stores all durable domain data; connection pooling, timeouts, and UTC enforcement are configured centrally.
- Redis: Provides caching, sessions, rate limiting, and message transport; availability is validated at startup and used for Socket.IO when supported.
- Celery: Executes background tasks and scheduled jobs; queue routing isolates critical, default, and bulk workloads; periodic tasks cover webhooks, reminders, recovery sweeps, backups, and event backbone maintenance.

```mermaid
graph TB
App["Flask App"] --> Postgres["PostgreSQL"]
App --> Redis["Redis"]
App --> Celery["Celery Broker"]
Celery --> Worker["Worker Processes"]
Worker --> Tasks["Task Modules"]
Tasks --> Postgres
Tasks --> Redis
```

**Diagram sources**
- [app/config.py:263-307](file://app/config.py#L263-L307)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

**Section sources**
- [app/config.py:263-307](file://app/config.py#L263-L307)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [app/celery_app.py:69-341](file://app/celery_app.py#L69-L341)

### Security Model: Authentication, Authorization, and Organization Context
- Authentication: Flask-Login manages sessions; identity context loader resolves actor and effective user per request; owner MFA enforcement can revoke existing sessions when policy changes.
- Authorization: Global roles and permissions live in identity models; organization membership and roles provide scoped authority; `policy.can()` distinguishes global vs org-scoped checks.
- Organization context: Unified identity and operating context specification defines Personal and Organisation contexts; selection is read-only and revalidated per protected operation; stale selections fall back safely.

```mermaid
classDiagram
class User {
+public_id
+is_authenticated()
+is_app_owner()
}
class Role {
+name
+scope
+level
}
class Permission {
+name
}
class OrganisationMember {
+user_id
+organisation_id
+is_active()
}
class RequestContext {
+set_actor(user)
+set_effective_user(user)
+get_actor()
+get_effective_user()
}
User --> Role : "has global roles"
OrganisationMember --> Role : "scoped roles"
RequestContext --> User : "resolves current user"
```

**Diagram sources**
- [app/identity/models/roles_permission.py:32-71](file://app/identity/models/roles_permission.py#L32-L71)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:52-79](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L52-L79)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:225-317](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L225-L317)

**Section sources**
- [app/auth/__init__.py:1-11](file://app/auth/__init__.py#L1-L11)
- [app/identity/models/roles_permission.py:32-71](file://app/identity/models/roles_permission.py#L32-L71)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:52-79](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L52-L79)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:225-317](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L225-L317)

### Modular Design Principles
- Reusable domains: Accommodation, Transport, Wallet, Identity, KYC, and Tourism must remain useful outside tournament or event workflows.
- Isolated tournament logic: Sports brackets, rosters, formats, and schedules belong in event-scoped integration code.
- Optional event context: General booking, property, fleet, wallet, or identity workflows must not require an event unless explicitly required.
- Organization and tenant boundaries: Resolve canonical identity and organization context server-side; verify roles and scope reads/writes accordingly.
- Canonical ownership: Use owning domain services and state transitions; avoid duplicate business logic across modules.
- Provider adapters: Country rules, currencies, payment providers, and messaging providers should use explicit configuration or adapters.

**Section sources**
- [README.md:151-161](file://README.md#L151-L161)

## Dependency Analysis
Blueprint and module dependencies are intentionally loose:

- Core blueprints depend only on shared extensions and identity context.
- Feature blueprints are imported conditionally and register themselves with safe fallbacks.
- API blueprints are grouped and exempt where necessary (mobile bearer-only).
- Domain services depend on infrastructure (DB, Redis) and may delegate to other domains through documented service boundaries.

```mermaid
graph TB
Core["Core Blueprints"] --> Identity["Identity & Auth"]
Core --> Admin["Admin Console"]
Feature["Feature Blueprints"] --> Geo["Geo"]
Feature --> Transport["Transport"]
Feature --> Accommodation["Accommodation"]
Feature --> Tourism["Tourism"]
Feature --> Wallet["Wallet"]
Feature --> Events["Events"]
API["API Blueprints"] --> WalletAPI["Wallet API"]
API --> TransportAPI["Transport API"]
API --> Media["Media API"]
API --> Mobile["Mobile API"]
```

**Diagram sources**
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)
- [app/transport/api/__init__.py:1-35](file://app/transport/api/__init__.py#L1-L35)

**Section sources**
- [app/__init__.py:1669-2000](file://app/__init__.py#L1669-L2000)
- [app/transport/api/__init__.py:1-35](file://app/transport/api/__init__.py#L1-L35)

## Performance Considerations
- Deep lazy loading: Domain models and blueprints are imported lazily to keep startup time low.
- Deferred startup: Blocking database operations (rate limit defaults, catalogue seeding, schema validation) run on first request in background threads.
- Connection reuse: Shared Redis client and connection reuse reduce overhead.
- Query timing: SQLAlchemy event listeners track per-request database latency.
- Caching: Redis-backed cache is configured when available; SimpleCache is used locally.
- Rate limiting: Fixed-window strategy with per-user keys; exemptions for high-frequency authenticated endpoints.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Redis unavailable: In deployed environments, startup fails closed if Redis is unreachable; local development falls back to SimpleCache and filesystem sessions.
- Session detachment: Stale `g._login_user` or `g._cached_user` objects cause `DetachedInstanceError`; identity context loader prunes stale entries and forces fresh reload.
- Failed transactions: `teardown_request` rolls back inactive sessions; error handlers log to audit and reset session state safely.
- CSP strict mode: Owner-controlled flag is cached and refreshed via Redis pub/sub; CLI one-shots disable Socket.IO to avoid blocking on Redis.
- Missing blueprints: Optional blueprints are resolved with import fallbacks; templates use `_safe_url` to avoid build errors when endpoints are missing.

**Section sources**
- [app/__init__.py:720-777](file://app/__init__.py#L720-L777)
- [app/__init__.py:1368-1587](file://app/__init__.py#L1368-L1587)
- [app/__init__.py:1595-2000](file://app/__init__.py#L1595-L2000)

## Conclusion
Pamoja’s architecture balances modularity and composition. The application factory centralizes bootstrap and blueprint registration while domain code remains grouped by module. Shared identity, context, and authorization provide a secure foundation for independent business domains. Data flows cleanly from client requests through Flask routes to domain services and database operations, with asynchronous processing and transactional events enabling reliable integrations. The result is a platform where domains stay reusable outside event workflows, yet compose into connected customer journeys through documented service boundaries.

[No sources needed since this section summarizes without analyzing specific files]