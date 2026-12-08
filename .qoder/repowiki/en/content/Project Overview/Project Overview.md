# Project Overview

<cite>
**Referenced Files in This Document**
- [README.md](file://README.md)
- [app.py](file://app.py)
- [app/__init__.py](file://app/__init__.py)
- [app/config.py](file://app/config.py)
- [app/extensions.py](file://app/extensions.py)
- [requirements.txt](file://requirements.txt)
- [app/wallet/WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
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

Pamoja is a modular, multi-domain operations and commerce platform for people, service providers, organizations, and operations teams. It coordinates movement, accommodation, experiences, payments, identity, and events as connected capabilities rather than isolated features.

The product is not simply a booking website. A booking website usually centers one merchant or one event and treats other services as optional extras. Pamoja instead provides independently owned domains that can be composed into customer journeys while preserving strict ownership boundaries. A property owner should manage inventory without an event being the source of truth. A transport provider should operate vehicles, drivers, and assignments without requiring tournament logic. Wallet owns financial state. Identity and authorization are shared foundations. Events may provide context, but they are not mandatory for every transaction.

AFCON 2027 in East Africa is an initial flagship use case and proving context. It supplies a demanding regional scenario for coordinating travel, stays, experiences, payments, identity, and event-related services across Kenya, Tanzania, and Uganda. That market does not define the permanent scope of Pamoja. The same underlying capabilities should be reusable for other events, organizations, communities, service marketplaces, business operations, and broader regional or international contexts.

For newcomers, the clearest distinction is:

| Concept | Simple booking website | Pamoja platform |
|---|---|---|
| Primary focus | One merchant or one event | Multiple independent domains |
| Identity | Often per site or per merchant | Shared identity and organization context |
| Payments | Merchant checkout | Canonical wallet ledger with audit and reconciliation |
| Operations | Booking confirmation | Movement, accommodation, events, notifications, media, compliance, and administration |
| Composition | Usually linear | Domains compose through documented boundaries |
| Ownership | Centralized application state | Strict domain ownership with cross-module contracts |
| Reuse | Limited to one brand or event | Reusable across events, organizations, and markets |

For experienced developers, the important technical facts are:

- The application uses Flask's application-factory pattern in `app/__init__.py`.
- Blueprints are registered centrally while domain code remains grouped by module.
- SQLAlchemy and Flask-Migrate manage persistence against PostgreSQL.
- Redis supports caching, sessions, rate limiting, Celery transport, and Socket.IO where configured.
- Celery handles background work such as webhooks, media processing, notifications, accommodation tasks, and backups.
- Independent domains include Accommodation, Transport, Wallet, Identity, KYC, Tourism, Events, and Tournament.
- Composition must not collapse domain ownership or create competing sources of truth.

**Section sources**
- [README.md:1-37](file://README.md#L1-L37)
- [README.md:61-125](file://README.md#L61-L125)
- [README.md:126-162](file://README.md#L126-L162)
- [README.md:192-203](file://README.md#L192-L203)

## Project Structure

At a high level, the repository contains:

- An application entry point at `app.py`.
- A Flask application factory at `app/__init__.py`.
- Layered configuration at `app/config.py`.
- Shared extensions at `app/extensions.py`.
- Domain packages under `app/`, including accommodation, transport, wallet, identity, kyc, events, tourism, admin, audit, notifications, media, and others.
- Database migrations under `migrations/`.
- Static assets under `static/` and Jinja templates under `templates/`.
- Tests under `tests/`.
- Operational documentation under `Readme's/` and `docs/`.

```mermaid
graph TB
Entry["app.py<br/>Process entry point"] --> Factory["app/__init__.py<br/>create_app()"]
Factory --> Config["app/config.py<br/>Layered environment config"]
Factory --> Extensions["app/extensions.py<br/>Shared extensions"]
Factory --> Blueprints["Blueprints<br/>Domain route modules"]
Blueprints --> Accommodation["Accommodation"]
Blueprints --> Transport["Transport"]
Blueprints --> Wallet["Wallet"]
Blueprints --> Identity["Identity"]
Blueprints --> Events["Events"]
Blueprints --> Admin["Admin"]
Blueprints --> Notifications["Notifications"]
Blueprints --> Media["Media"]
Extensions --> PostgreSQL["PostgreSQL"]
Extensions --> Redis["Redis"]
Extensions --> Celery["Celery"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/config.py:230-247](file://app/config.py#L230-L247)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)

The project structure reflects a layered approach:

1. **Entry layer:** `app.py` imports `create_app`, initializes logging, resolves development TLS behavior, and starts the server through Socket.IO when appropriate.
2. **Factory layer:** `app/__init__.py.create_app()` builds the Flask application, loads configuration, validates secrets, initializes extensions, registers blueprints, and logs startup state.
3. **Configuration layer:** `app/config.py` loads `.env` and `.env.{APP_ENV}` with explicit precedence rules and exposes class-based configuration for local, docker, prod, and testing environments.
4. **Extension layer:** `app/extensions.py` declares shared infrastructure such as SQLAlchemy, Migrate, LoginManager, CSRF, Limiter, Cache, Mail, SocketIO, and a lazy Redis client.
5. **Domain layer:** Each domain package owns its models, routes, services, utilities, and templates. Cross-domain composition happens through documented contracts, references, and services rather than direct coupling.

**Section sources**
- [app.py:1-43](file://app.py#L1-L43)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-354](file://app/config.py#L230-L354)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)

## Core Components

### Application factory and blueprint organization

The application factory is the single controlled entry point for building the Flask application. It performs these responsibilities:

- Creates the Flask instance with static and template folders.
- Loads layered configuration from `app/config.py`.
- Validates encryption keys, secret keys, database URLs, and Redis availability.
- Initializes shared extensions.
- Registers domain blueprints.
- Logs startup diagnostics.

Blueprint registration keeps domain routes decoupled from the central factory. For example, the wallet blueprint is imported and registered during app initialization, and failures are logged without crashing unrelated modules. This supports deep lazy loading and module isolation.

```mermaid
flowchart TD
Start["Process start"] --> ImportFactory["Import create_app()"]
ImportFactory --> BuildApp["Create Flask instance"]
BuildApp --> LoadConfig["Load layered configuration"]
LoadConfig --> ValidateSecrets["Validate encryption, secret, and database settings"]
ValidateSecrets --> InitExtensions["Initialize extensions"]
InitExtensions --> RegisterBlueprints["Register domain blueprints"]
RegisterBlueprints --> LogStartup["Log startup diagnostics"]
LogStartup --> Ready["Application ready"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/__init__.py:627-787](file://app/__init__.py#L627-L787)
- [app/__init__.py:1904-1923](file://app/__init__.py#L1904-L1923)

**Section sources**
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/__init__.py:627-787](file://app/__init__.py#L627-L787)
- [app/__init__.py:1895-1923](file://app/__init__.py#L1895-L1923)

### Configuration system

Configuration is layered and environment-aware. The active loader snapshots existing environment variables before loading `.env`, then applies `.env.{APP_ENV}` without overriding values already present externally. This prevents a file from silently replacing a shell export, CI variable, or container-level setting.

The main `Config` class exposes application-wide settings, including:

- App name, branding, environment flags, and public base URL.
- Authentication secrets and session policy.
- Database connection options with UTC enforcement.
- Redis URL used for cache, sessions, rate limits, Celery broker, and result backend.
- Module toggles for geo, wallet, tourism, transport, accommodation, tournament, events, agents, and admin.
- Wallet feature flags and limits.
- Email, CSRF, idempotency, audit, observability, media, and storage settings.

A separate `TestingConfig` overrides critical values for tests, including a dedicated test database, disabled CSRF in tests, simple session storage, and enabled module flags.

**Section sources**
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-354](file://app/config.py#L230-L354)
- [app/config.py:356-413](file://app/config.py#L356-L413)
- [app/config.py:479-550](file://app/config.py#L479-L550)
- [app/config.py:607-678](file://app/config.py#L607-L678)
- [app/config.py:701-780](file://app/config.py#L701-L780)

### Shared extensions

Shared extensions are declared once and reused across domains. They include:

- SQLAlchemy and Flask-Migrate for persistence and schema management.
- Flask-Login for authentication context.
- Flask-WTF CSRF protection.
- Flask-Limiter for rate limiting keyed by authenticated user or IP.
- Flask-Caching for cache storage.
- Flask-Mail for email delivery.
- Flask-SocketIO for real-time communication.
- A lazy Redis client that connects only when first used.

Socket.IO is initialized with an async mode resolved from the `SOCKETIO_ASYNC_MODE` environment variable, defaulting to threading. The README documents the current decision to use threading because the synchronous Flask application does not monkey-patch sockets, and gevent would require explicit authorization and verified cross-worker delivery.

**Section sources**
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [README.md:750-771](file://README.md#L750-L771)

### Technology stack

The platform runs on Python 3.10+ with Flask 3.1.2 and SQLAlchemy 2.0.44. PostgreSQL is the supported application database. Redis 7.x supports caching, sessions, rate limiting, Celery broker/backend, and Socket.IO messaging where configured. Celery 5.4.0 handles asynchronous jobs. Socket.IO provides real-time capabilities. Additional supporting libraries include Alembic/Flask-Migrate, Flask-Session, Flask-Limiter, Argon2/passlib, Pydantic, Gunicorn, Docker Compose, pytest, and Bootstrap/Jinja templates.

| Component | Version or role | Purpose |
|---|---:|---|
| Python | 3.10+ | Runtime |
| Flask | 3.1.2 | Web framework and application factory |
| SQLAlchemy | 2.0.44 | ORM and database abstraction |
| PostgreSQL | 15+ | Application and test database |
| Redis | 7.x | Cache, sessions, rate limits, Celery, Socket.IO |
| Celery | 5.4.0 | Background job execution |
| Flask-SocketIO | 5.6.1 | Real-time communication |
| Alembic / Flask-Migrate | 1.17.2 / 4.1.0 | Schema migration |
| Flask-Session | 0.8.0 | Server-side Redis sessions |
| Flask-Limiter | 4.0.0 | Rate limiting |
| Gunicorn | 26.2.0 | Production WSGI server |
| pytest | 9.1.1 | Automated testing |

**Section sources**
- [README.md:192-203](file://README.md#L192-L203)
- [requirements.txt:1-128](file://requirements.txt#L1-L128)

## Architecture Overview

Pamoja is organized around shared platform foundations plus independently owned business domains. Customers, providers, organizations, and operators interact through web, API, and supported clients. Authentication, identity, and context sit above the domains. Accommodation, transport, tourism, wallet, events, and administrative tools compose into journeys. Notifications, media, audit, compliance, and administration support all domains. PostgreSQL, Redis, and Celery form the operational foundation.

```mermaid
graph TB
Users["Customers, Providers,<br/>Organizations, Operators"] --> Clients["Web, API,<br/>Supported Clients"]
Clients --> Auth["Authentication and Identity"]
Auth --> Accommodation["Accommodation"]
Auth --> Transport["Transport"]
Auth --> Tourism["Tourism"]
Accommodation --> Wallet["Wallet"]
Transport --> Wallet
Events["Events"] --> Accommodation
Events --> Transport
Events --> Wallet
Wallet --> Ledger["Canonical Financial Ledger"]
Accommodation --> Notifications["Notifications"]
Transport --> Notifications
Events --> Notifications
Admin["Administration"] --> AllDomains["All Domains"]
Audit["Audit and Compliance"] --> AllDomains
Media["Media"] --> AllDomains
PostgreSQL[("PostgreSQL")] --> AllDomains
Redis[("Redis")] --> AllDomains
Celery[("Celery")] --> AllDomains
```

**Diagram sources**
- [README.md:61-99](file://README.md#L61-L99)
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)

### Product direction versus AFCON 2027

AFCON 2027 is an initial proving context, not the permanent definition of the platform. The platform ambition includes mobility, accommodation, tourism, wallet and payments, identity and trust, events and gatherings, and shared platform services. Event functionality is one supported domain. It is not the mandatory parent of every transaction or workflow.

This distinction matters for both product and engineering decisions:

- A general accommodation booking must remain usable without an event.
- A general transport journey must remain usable without an event.
- Wallet must own money movement independently of events.
- Identity and organization context must remain reusable across domains.
- Event-linked behaviors belong in explicit integration contracts, not in core domain ownership.

**Section sources**
- [README.md:11-37](file://README.md#L11-L37)
- [README.md:61-125](file://README.md#L61-L125)

## Detailed Component Analysis

### Accommodation domain

Accommodation owns properties, rooms, availability, reservations, host operations, guest registration, and reviews. It is a complete business domain, not merely an event booking helper. Its routes, services, models, forms, listeners, and state transitions live under `app/accommodation`.

Accommodation can be composed into a customer journey by:

1. Discovering a property or room type.
2. Checking availability and pricing.
3. Creating a reservation.
4. Linking payment through Wallet.
5. Notifying guests and hosts.
6. Managing check-in, stay, and checkout state.

It must not become responsible for financial settlement. It may store a reference such as `wallet_txn_id`, but Wallet remains the canonical owner of money movement.

**Section sources**
- [README.md:126-148](file://README.md#L126-L148)
- [README.md:100-118](file://README.md#L100-L118)

### Transport domain

Transport owns drivers, vehicles, fleets, routes, bookings, dispatch, incidents, and analytics APIs. It manages movement assignments and operational state. Like Accommodation, it is an independent domain that can participate in a journey without requiring an event or tournament.

A transport journey can be composed by:

1. Capturing origin, destination, and timing requirements.
2. Matching available drivers or offers.
3. Creating a transport assignment.
4. Tracking execution and completion.
5. Recording operational events.
6. Integrating with Wallet for payment and with Notifications for status updates.

**Section sources**
- [README.md:126-148](file://README.md#L126-L148)
- [README.md:100-118](file://README.md#L100-L118)

### Wallet domain

Wallet is the canonical owner of money movement. It manages accounts, transactions, ledger entries, payment integrations, currency and FX workflows, payouts, and reconciliation. Other domains may keep thin references to wallet transactions, but they must not create competing ledgers or decide financial settlement independently.

```mermaid
classDiagram
class WalletModule {
+TransactionModel
+LedgerEntryModel
+AccountModel
+PaymentMethodConfig
+owns_financial_state()
+record_transaction()
+reconcile_ledger()
}
class AccommodationBooking {
+wallet_txn_id
+payment_status
+booking_lifecycle()
}
class TransportBooking {
+wallet_txn_id
+payment_status
+assignment_lifecycle()
}
class EventRegistration {
+wallet_txn_id
+payment_status
+registration_lifecycle()
}
WalletModule <.. AccommodationBooking : "canonical reference"
WalletModule <.. TransportBooking : "canonical reference"
WalletModule <.. EventRegistration : "canonical reference"
```

**Diagram sources**
- [app/wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)

**Section sources**
- [README.md:116-118](file://README.md#L116-L118)
- [app/wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)

### Identity and organization domain

Identity and authorization are shared platform foundations. A person should not need a separate identity for each Pamoja service. Organizations, roles, and permissions determine which workspaces and resources an authenticated user may access.

Organization context is a scoping input, not an automatic permission grant. Every operation must still enforce the user's effective role and permissions. Client-supplied organization identifiers must be validated on the server. Multi-tenant coverage must be verified per module before claiming complete tenant isolation.

**Section sources**
- [README.md:120-125](file://README.md#L120-L125)
- [README.md:151-162](file://README.md#L151-L162)

### Events and tournament domains

Events owns event lifecycle, registrations, ticketing, attendee coordination, and event-specific operations. Tournament is a specialized capability for scheduling, brackets, and tournament-specific rules.

Events may connect people to Accommodation or Transport, but those domains must not require an event record to perform their own work. Event-host guest coordination and event-linked accommodation behavior are documented integration contracts. They do not make Events the owner of general accommodation inventory or booking state.

**Section sources**
- [README.md:98-115](file://README.md#L98-L115)
- [README.md:126-148](file://README.md#L126-L148)

### Practical composition example

A realistic customer journey can combine multiple domains while preserving ownership:

1. A person creates or uses an existing Pamoja identity.
2. They search for accommodation or transport without joining an event.
3. They select a property or journey option.
4. Wallet records the financial transaction and preserves double-entry integrity.
5. Accommodation or Transport owns its own booking or assignment state.
6. Events may link the journey to an event if relevant.
7. Notifications deliver confirmations and updates.
8. Audit and compliance records capture required evidence.

```mermaid
sequenceDiagram
participant Customer as "Customer"
participant Identity as "Identity"
participant Accommodation as "Accommodation"
participant Wallet as "Wallet"
participant Events as "Events"
participant Notifications as "Notifications"
Customer->>Identity : Authenticate
Identity-->>Customer : Authorized context
Customer->>Accommodation : Search and select property
Accommodation-->>Customer : Availability and price
Customer->>Wallet : Create payment transaction
Wallet-->>Accommodation : Transaction reference
Accommodation-->>Customer : Reservation confirmed
Events->>Accommodation : Optional event linkage
Accommodation->>Notifications : Send confirmation
Notifications-->>Customer : Delivery channel update
```

**Diagram sources**
- [README.md:100-118](file://README.md#L100-L118)
- [app/wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)

## Dependency Analysis

The application depends on a small set of runtime services and many internal domain modules. External dependencies include Python, Flask, SQLAlchemy, PostgreSQL, Redis, Celery, and Socket.IO. Internal dependencies follow domain ownership rules:

- Accommodation, Transport, Tourism, Identity, KYC, and Events are independent business domains.
- Wallet is the canonical financial domain.
- Admin, Audit, Compliance, Notifications, and Media are shared platform services.
- Blueprints are registered centrally, but domain code remains grouped by module.
- Cross-domain relationships use references and services rather than direct state coupling.

```mermaid
graph LR
Flask["Flask Application"] --> Extensions["Extensions"]
Extensions --> PostgreSQL[("PostgreSQL")]
Extensions --> Redis[("Redis")]
Extensions --> Celery[("Celery")]
Flask --> Accommodation["Accommodation"]
Flask --> Transport["Transport"]
Flask --> Wallet["Wallet"]
Flask --> Identity["Identity"]
Flask --> Events["Events"]
Flask --> Admin["Admin"]
Flask --> Notifications["Notifications"]
Flask --> Media["Media"]
Accommodation --> Wallet
Transport --> Wallet
Events --> Accommodation
Events --> Transport
Events --> Wallet
```

**Diagram sources**
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/extensions.py:14-32](file://app/extensions.py#L14-L32)
- [README.md:61-99](file://README.md#L61-L99)

**Section sources**
- [app/__init__.py:545-561](file://app/__init__.py#L545-L561)
- [app/extensions.py:1-108](file://app/extensions.py#L1-L108)
- [README.md:61-125](file://README.md#L61-L125)

## Performance Considerations

Performance characteristics depend on deployment mode, infrastructure, and domain workload. Important considerations include:

- PostgreSQL is the only supported application and test database backend.
- Redis is required for deployed runtime features such as cache, sessions, rate limiting, Celery transport, and Socket.IO messaging.
- Socket.IO currently uses threading mode with an estimated ceiling of approximately 300 to 500 concurrent connections.
- Gevent requires explicit authorization, verified cross-worker delivery, aligned Gunicorn worker configuration, and connection monitoring.
- Celery workers and beat should be run separately in production; running them together is intended for development.
- Database migrations must be reviewed and applied explicitly, never automatically by agents.
- Timezone handling is permanently UTC end to end, reducing scheduling and reporting errors.
- Module toggles allow disabling unused domains to reduce startup and runtime overhead.

**Section sources**
- [README.md:192-203](file://README.md#L192-L203)
- [README.md:259-284](file://README.md#L259-L284)
- [README.md:750-771](file://README.md#L750-L771)
- [README.md:647-749](file://README.md#L647-L749)

## Troubleshooting Guide

Common operational issues and their documented guidance include:

| Issue | Guidance |
|---|---|
| Missing production secrets | Startup validation fails closed for required production variables such as database URL, secret key, security salt, and encryption key. |
| Redis unavailable in deployment | Deployed runtime refuses to start with local-state fallbacks for cache, sessions, or rate limiting. |
| Socket.IO connection failures | Threading mode is enforced unless gevent is authorized and verified. Without proper async mode and queue setup, `/socket.io/` connections can fail. |
| Test database drift | Tests must run against a migrated PostgreSQL database. SQLite and embedded fallbacks are not supported. |
| Migration mistakes | Do not run `flask db migrate` unattended. Review generated migrations before upgrading. |
| Owner MFA lost | Use the documented break-glass procedure with backup, read-only verification, transactional change, and immediate re-enrollment. |
| Timezone confusion | All stored timestamps are UTC. Historical naive values have specific provenance rules and must not be converted blindly. |

**Section sources**
- [app/config.py:607-678](file://app/config.py#L607-L678)
- [app/__init__.py:720-777](file://app/__init__.py#L720-L777)
- [README.md:286-314](file://README.md#L286-L314)
- [README.md:331-418](file://README.md#L331-L418)
- [README.md:647-749](file://README.md#L647-L749)
- [README.md:750-771](file://README.md#L750-L771)

## Conclusion

Pamoja is a modular, multi-domain operations and commerce platform. AFCON 2027 is an initial proving context, not the final product boundary. The platform ambition is broader: movement, accommodation, experiences, payments, identity, and coordinated operations should be reusable across events, organizations, communities, and markets.

For newcomers, the essential idea is that Pamoja is more than a booking website. It is a connected ecosystem where domains retain ownership while composing into coherent journeys.

For experienced developers, the essential implementation facts are the Flask application factory, centralized blueprint registration, layered configuration, shared extensions, strict domain ownership, canonical wallet ownership, and explicit cross-module contracts. Independent domains like Accommodation, Transport, Wallet, Identity, and Events can be composed into customer journeys while maintaining clear boundaries and auditable state.