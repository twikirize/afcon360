# Core Platform Services

<cite>
**Referenced Files in This Document**
- [extensions.py](file://app/extensions.py)
- [config.py](file://app/config.py)
- [auth/__init__.py](file://app/auth/__init__.py)
- [auth/services.py](file://app/auth/services.py)
- [auth/roles.py](file://app/auth/roles.py)
- [auth/session_management.py](file://app/auth/session_management.py)
- [auth/sessions.py](file://app/auth/sessions.py)
- [notifications/__init__.py](file://app/notifications/__init__.py)
- [notifications/dispatch.py](file://app/notifications/dispatch.py)
- [notifications/delivery.py](file://app/notifications/delivery.py)
- [wallet/__init__.py](file://app/wallet/__init__.py)
- [utils/caching.py](file://app/utils/caching.py)
- [utils/rate_limiting.py](file://app/utils/rate_limiting.py)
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
This document explains the core platform services that underpin all business domains: authentication and identity, notifications, wallet and payments foundation, and shared extensions such as database connections, Redis caching, rate limiting, CSRF protection, and real-time communication. It focuses on architecture, data flows, security policies, and practical integration patterns with concrete file references.

## Project Structure
The core platform spans several packages:
- Authentication and identity: user registration, login, roles, sessions, and security hooks.
- Notifications: multi-channel delivery, templates, dispatch, and fallbacks.
- Wallet and payments: account management, transaction processing, and escrow foundations.
- Shared extensions: SQLAlchemy, Redis, Flask-Limiter, Flask-Cache, Socket.IO, and CSRF.

```mermaid
graph TB
subgraph "Auth & Identity"
A1["auth/services.py"]
A2["auth/roles.py"]
A3["auth/sessions.py"]
A4["auth/session_management.py"]
end
subgraph "Notifications"
N1["notifications/__init__.py"]
N2["notifications/dispatch.py"]
N3["notifications/delivery.py"]
end
subgraph "Wallet Foundation"
W1["wallet/__init__.py"]
end
subgraph "Shared Extensions"
E1["extensions.py"]
E2["config.py"]
E3["utils/caching.py"]
E4["utils/rate_limiting.py"]
end
A1 --> A2
A1 --> A3
A1 --> A4
N1 --> N2
N2 --> N3
W1 --> E1
E1 --> E2
E1 --> E3
E1 --> E4
```

**Diagram sources**
- [auth/services.py:1-120](file://app/auth/services.py#L1-L120)
- [auth/roles.py:1-120](file://app/auth/roles.py#L1-L120)
- [auth/sessions.py:1-60](file://app/auth/sessions.py#L1-L60)
- [auth/session_management.py:1-60](file://app/auth/session_management.py#L1-L60)
- [notifications/__init__.py:1-60](file://app/notifications/__init__.py#L1-L60)
- [notifications/dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [notifications/delivery.py:1-37](file://app/notifications/delivery.py#L1-L37)
- [wallet/__init__.py:1-13](file://app/wallet/__init__.py#L1-L13)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)
- [config.py:230-340](file://app/config.py#L230-L340)
- [utils/caching.py:1-120](file://app/utils/caching.py#L1-L120)
- [utils/rate_limiting.py:1-120](file://app/utils/rate_limiting.py#L1-L120)

**Section sources**
- [extensions.py:1-108](file://app/extensions.py#L1-L108)
- [config.py:230-340](file://app/config.py#L230-L340)

## Core Components
- Authentication and identity: Registration, login, MFA, role assignment, session lifecycle, and audit emission.
- Notification system: Event-driven dispatch, Celery or background-thread fallback, channel handlers, and template loading.
- Wallet and payments: Account creation, double-entry ledger operations, payment configuration, and escrow foundations.
- Shared extensions: Database (SQLAlchemy), Redis client, Flask-Cache, Flask-Limiter, CSRF, and Socket.IO.

Practical initialization pattern:
- Load layered environment via config.get_config() and validate_for_production().
- Initialize extensions (db, migrate, login_manager, csrf, mail, socketio, limiter, cache, redis_client).
- Register blueprints and modules (auth, notifications, wallet).

**Section sources**
- [config.py:758-780](file://app/config.py#L758-L780)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)

## Architecture Overview
The platform uses a layered approach:
- Auth layer owns identity, credentials, tokens, sessions, and authorization policy.
- Notification layer consumes domain events and delivers via channels with async dispatch.
- Wallet layer provides financial primitives and escrow orchestration.
- Shared extensions provide cross-cutting infrastructure.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes"
participant Auth as "auth/services.py"
participant Roles as "auth/roles.py"
participant Sessions as "auth/sessions.py"
participant Audit as "AuditLog"
participant Notif as "notifications/dispatch.py"
participant Delivery as "notifications/delivery.py"
participant Cache as "utils/caching.py"
participant Limiter as "utils/rate_limiting.py"
Client->>Routes : POST /login
Routes->>Limiter : Check rate limit
Limiter-->>Routes : Allowed + headers
Routes->>Auth : authenticate_user(identifier, password)
Auth->>Roles : Validate roles if needed
Auth->>Sessions : start_server_session(user_id, ip, ua)
Auth->>Audit : Emit user.authenticated
Auth-->>Routes : {user, session_id}
Routes->>Notif : dispatch_notification(deliver_kyc_submitted)
Notif->>Delivery : deliver_kyc_submitted(user_id, kyc_record_id)
Delivery-->>Notif : Done
Routes->>Cache : get_cached(key)
Cache-->>Routes : value or None
```

**Diagram sources**
- [auth/services.py:451-537](file://app/auth/services.py#L451-L537)
- [auth/sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [notifications/dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [notifications/delivery.py:19-37](file://app/notifications/delivery.py#L19-L37)
- [utils/caching.py:21-40](file://app/utils/caching.py#L21-L40)
- [utils/rate_limiting.py:106-170](file://app/utils/rate_limiting.py#L106-L170)

## Detailed Component Analysis

### Authentication and Identity System
Responsibilities:
- User registration with optional email verification and security question fallback.
- Login flow with lockout handling, MFA support, and session creation.
- Role-based access control for global and organization-scoped roles.
- Session management with server-side tracking and device sessions.
- Security policies including audit logging and token handling.

Key behaviors:
- Registration creates a user, assigns default role, creates profile, emits user.created, and triggers signup notification.
- Authentication checks inactive/locked states, records failed attempts, supports TOTP/SMS OTP, and starts server session.
- Role assignment revokes existing sessions to force re-authorization; revocation is guarded by deletion authorization.
- Server sessions are persisted with TTL and revoked on password reset or role changes.

```mermaid
flowchart TD
Start([Register]) --> Validate["Validate inputs<br/>username/email/security answer"]
Validate --> Exists{"Username/Email exists?"}
Exists --> |Yes| Block["Block and log attempt"]
Exists --> |No| Create["Create User + Profile<br/>Assign default role"]
Create --> Verify{"Email provided?"}
Verify --> |Yes| Token["Generate email token"]
Verify --> |No| Skip["Skip email verification"]
Token --> Emit["Emit user.created"]
Skip --> Emit
Emit --> Commit["Commit DB"]
Commit --> Notify["Send signup notification"]
Notify --> End([Done])
Block --> End
```

**Diagram sources**
- [auth/services.py:246-445](file://app/auth/services.py#L246-L445)

```mermaid
sequenceDiagram
participant C as "Client"
participant S as "auth/services.py"
participant R as "auth/roles.py"
participant SS as "auth/sessions.py"
participant A as "AuditLog"
C->>S : authenticate_user(identifier, password)
S->>S : Check active/locked/password
alt MFA required
S->>A : Emit user.mfa_required
S-->>C : MFA_REQUIRED
else Success
S->>SS : start_server_session(public_id, ip, ua)
S->>A : Emit user.authenticated
S-->>C : SUCCESS + session_id
end
```

**Diagram sources**
- [auth/services.py:451-537](file://app/auth/services.py#L451-L537)
- [auth/sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

Role management highlights:
- Global roles include owner, super_admin, admin, auditor, compliance_officer, moderator, support, event_admin, transport_admin, wallet_admin, accommodation_admin, tourism_admin, user.
- Org roles include org_owner, org_admin, org_member, finance_manager.
- Assignment and revocation are idempotent and audited.

```mermaid
classDiagram
class Role {
+string name
+string scope
+int level
}
class UserRole {
+int user_id
+int role_id
+int assigned_by
}
class OrgRole {
+string name
+int organisation_id
}
class OrgUserRole {
+int organisation_member_id
+int role_id
+int assigned_by
}
Role "1" --> "*" UserRole : "assigned to users"
OrgRole "1" --> "*" OrgUserRole : "assigned to org members"
```

**Diagram sources**
- [auth/roles.py:38-111](file://app/auth/roles.py#L38-L111)
- [auth/roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [auth/roles.py:340-465](file://app/auth/roles.py#L340-L465)

Session management:
- Server sessions track session_id, user public_id, IP, UA, expiry, and revocation status.
- Device sessions provide long-lived login tracking with sliding expiry capped at 90 days.
- SessionManager enforces timeout, rotation, integrity checks, and warnings.

```mermaid
flowchart TD
A["Start request"] --> B["Check session exists"]
B --> |No| C["Redirect to login"]
B --> |Yes| D["Check expiration"]
D --> |Expired| E["Invalidate and redirect"]
D --> |Valid| F["Validate integrity (UA/IP)"]
F --> |Violation| G["Invalidate and redirect"]
F --> |OK| H["Rotate session if due"]
H --> I["Proceed"]
```

**Diagram sources**
- [auth/session_management.py:175-209](file://app/auth/session_management.py#L175-L209)

Security policies:
- Audit emission for auth events, password resets, and role changes.
- Tokens for email verification and password reset with expiry and nonce checks.
- Deletion guard authorizes hard deletes for sensitive mutations.

**Section sources**
- [auth/services.py:1-120](file://app/auth/services.py#L1-L120)
- [auth/services.py:246-445](file://app/auth/services.py#L246-L445)
- [auth/services.py:451-537](file://app/auth/services.py#L451-L537)
- [auth/roles.py:38-111](file://app/auth/roles.py#L38-L111)
- [auth/roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [auth/roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [auth/session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [auth/sessions.py:1-306](file://app/auth/sessions.py#L1-L306)

### Notification System
Responsibilities:
- Multi-channel delivery (email, SMS, push) via channel handlers.
- Template management and preference service.
- Async dispatch with Celery worker detection and background-thread fallback.
- Plain delivery functions that re-fetch domain records to avoid ORM context leaks.

Dispatch strategy:
- Tests run inline for determinism.
- If Celery worker answers broker ping, enqueue task.
- Otherwise, run delivery in a daemon thread owning its own app context and DB session.

```mermaid
flowchart TD
Start([Dispatch]) --> Test{"Testing mode?"}
Test --> |Yes| Inline["Run deliver inline"]
Test --> |No| Worker{"Celery worker available?"}
Worker --> |Yes| Enqueue["celery_task.delay(**kwargs)"]
Worker --> |No| Thread["_run_in_thread(deliver, app, kwargs)"]
Inline --> End([Done])
Enqueue --> End
Thread --> End
```

**Diagram sources**
- [notifications/dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)

Delivery functions:
- deliver_kyc_submitted and deliver_kyc_approved re-fetch KycRecord by ID and delegate to NotificationService.

**Section sources**
- [notifications/__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)
- [notifications/dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [notifications/delivery.py:1-37](file://app/notifications/delivery.py#L1-L37)

### Wallet and Payment Foundation
Responsibilities:
- Account management and payment method configuration.
- Transaction processing built on double-entry accounting principles.
- Escrow system for holding funds until conditions are met.

Initialization and exports:
- Exposes wallet blueprint and helper functions like get_or_create_account.
- Integrates with payment method configurations and event preferences.

Integration patterns:
- Use get_or_create_account to ensure per-user accounts exist before transactions.
- Apply feature flags from config.WALLET_FEATURES to gate deposit, withdraw, peer send, refund, and currency conversion.

**Section sources**
- [wallet/__init__.py:1-13](file://app/wallet/__init__.py#L1-L13)
- [config.py:356-379](file://app/config.py#L356-L379)

### Shared Extensions
Responsibilities:
- Database connections and migrations via SQLAlchemy and Flask-Migrate.
- Redis client with lazy configuration and connection validation.
- Rate limiting using Flask-Limiter with per-user key function.
- Caching via Flask-Cache backed by Redis.
- CSRF protection for forms.
- Real-time communication via Socket.IO with configurable async mode and message queue.

Configuration highlights:
- Layered environment loading ensures external env vars always win over .env files.
- Production validation enforces required secrets and keys.
- Session storage configured to Redis with secure cookies.

```mermaid
graph TB
Cfg["config.py<br/>get_config()"] --> Ext["extensions.py<br/>db, migrate, login_manager, csrf,<br/>mail, socketio, limiter, cache, redis_client"]
Ext --> Redis["Redis URL from REDIS_URL"]
Ext --> DB["PostgreSQL URI from DATABASE_URL"]
Ext --> Limiter["Flask-Limiter<br/>key_func=user_or_ip"]
Ext --> Cache["Flask-Cache<br/>SimpleCache -> Redis"]
Ext --> Socket["SocketIO<br/>async_mode + message_queue"]
```

**Diagram sources**
- [config.py:230-340](file://app/config.py#L230-L340)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)

Caching utilities:
- Redis-only caching with SHA256 keys, decorators for read-through and invalidation, and distributed locking helpers.

Rate limiting utilities:
- In-memory RateLimiter with flexible decorator, header injection, and per-endpoint/per-method options.

**Section sources**
- [extensions.py:1-108](file://app/extensions.py#L1-L108)
- [config.py:230-340](file://app/config.py#L230-L340)
- [utils/caching.py:1-294](file://app/utils/caching.py#L1-L294)
- [utils/rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

## Dependency Analysis
- Auth depends on identity models, audit logs, OTP service, and session store.
- Notifications depend on dispatch utilities, Celery availability, and delivery functions.
- Wallet depends on configuration flags and account helpers.
- Shared extensions are foundational and consumed across modules.

```mermaid
graph LR
Auth["auth/services.py"] --> Id["identity.models.user"]
Auth --> Audit["audit.user.AuditLog"]
Auth --> OTP["auth.otp_service"]
Auth --> Sess["auth.sessions"]
Notif["notifications/dispatch.py"] --> Celery["utils.async_fallback.celery_worker_available"]
Notif --> Deliver["notifications/delivery.py"]
Wallet["wallet/__init__.py"] --> Cfg["config.WALLET_FEATURES"]
Ext["extensions.py"] --> All["All modules"]
```

**Diagram sources**
- [auth/services.py:1-120](file://app/auth/services.py#L1-L120)
- [notifications/dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [wallet/__init__.py:1-13](file://app/wallet/__init__.py#L1-L13)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)

**Section sources**
- [auth/services.py:1-120](file://app/auth/services.py#L1-L120)
- [notifications/dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [wallet/__init__.py:1-13](file://app/wallet/__init__.py#L1-L13)
- [extensions.py:1-108](file://app/extensions.py#L1-L108)

## Performance Considerations
- Use Celery when available; otherwise fall back to background threads to keep HTTP responses fast.
- Avoid caching balance reads; derive balances from the ledger to maintain consistency.
- Prefer Redis-backed caches with SHA256 keys and explicit TTLs.
- Configure Flask-Limiter with per-user keys to prevent abuse while preserving performance.
- Tune database pool settings and timeouts via SQLALCHEMY_ENGINE_OPTIONS.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing production secrets: Ensure SECRET_KEY, SECURITY_SALT, REFUND_POLICY_SIGNING_KEY, and encryption keys are set; validate_for_production will fail startup otherwise.
- Redis connectivity: LazyRedis validates connection on first use; check REDIS_URL and network reachability.
- SMTP fallback: Missing MAIL_USERNAME/MAIL_PASSWORD only warns; verify Owner-managed provider via communication settings.
- Session failures: Ensure SESSION_TYPE=redis and SESSION_REDIS_URL point to a reachable Redis instance.
- Rate limiting errors: Inspect X-RateLimit-* headers and adjust limits or identifiers.

**Section sources**
- [config.py:607-681](file://app/config.py#L607-L681)
- [extensions.py:72-108](file://app/extensions.py#L72-L108)
- [utils/rate_limiting.py:78-101](file://app/utils/rate_limiting.py#L78-L101)

## Conclusion
The core platform services provide a robust foundation for identity, notifications, wallet operations, and shared infrastructure. By leveraging layered configuration, secure session management, async notification dispatch, and Redis-backed caching and rate limiting, the system maintains security, scalability, and operational reliability across all business domains.