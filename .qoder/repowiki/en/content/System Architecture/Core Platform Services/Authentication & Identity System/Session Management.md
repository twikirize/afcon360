# Session Management

<cite>
**Referenced Files in This Document**
- [session_management.py](file://app/auth/session_management.py)
- [sessions.py](file://app/auth/sessions.py)
- [decorators.py](file://app/auth/decorators.py)
- [mobile_tokens.py](file://app/auth/mobile_tokens.py)
- [tokens.py](file://app/auth/tokens.py)
- [config.py](file://app/config.py)
- [__init__.py](file://app/__init__.py)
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
This document explains the session management system used by the application. It covers the session lifecycle, token generation and validation, storage mechanisms, security measures, decorators for protecting routes, cleanup processes, concurrent session handling, CSRF protection, session fixation prevention, timeout policies, and scaling strategies for distributed environments. The goal is to make the design understandable for both technical and non-technical readers while providing precise references to the codebase.

## Project Structure
The session subsystem spans several modules:
- Browser sessions and rotation logic live under app/auth/session_management.py.
- Durable server-side session records and device sessions are defined in app/auth/sessions.py.
- Route-level authorization and fresh-user checks are implemented in app/auth/decorators.py.
- Native mobile access/refresh tokens and revocation are handled in app/auth/mobile_tokens.py.
- Purpose-bound signed tokens (email verification, password reset) are in app/auth/tokens.py.
- Application configuration for sessions, cookies, and CSRF is in app/config.py.
- Global request hooks, CSP nonce injection, and device-session sliding expiry are in app/__init__.py.

```mermaid
graph TB
A["Browser Client"] --> B["Flask App<br/>app/__init__.py"]
B --> C["Session Manager<br/>app/auth/session_management.py"]
B --> D["Auth Decorators<br/>app/auth/decorators.py"]
B --> E["Server Sessions & Device Sessions<br/>app/auth/sessions.py"]
B --> F["Mobile Tokens (Redis)<br/>app/auth/mobile_tokens.py"]
B --> G["Signed Tokens (Email/Reset)<br/>app/auth/tokens.py"]
B --> H["Config (Sessions, Cookies, CSRF)<br/>app/config.py"]
E --> I["PostgreSQL"]
F --> J["Redis"]
```

**Diagram sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [config.py:316-326](file://app/config.py#L316-L326)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

**Section sources**
- [session_management.py:1-229](file://app/auth/session_management.py#L1-L229)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [config.py:316-326](file://app/config.py#L316-L326)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Core Components
- SessionManager: Provides secure browser session creation, integrity checks, rotation, expiration, and time-remaining calculations.
- ServerSession and Device Session: Durable records in PostgreSQL for server-side session revocation and long-lived device sessions with sliding expiry.
- Mobile Token Service: Issues short-lived access tokens and rotating refresh tokens stored in Redis; validates against user, device, and server sessions.
- Signed Tokens: Purpose-bound, time-limited tokens for email verification and password reset using a signed serializer.
- Auth Decorators: Enforce authentication, role/permission checks, and ensure fresh user data from the database.
- Configuration: Centralizes session storage type, cookie flags, CSRF settings, and environment-specific overrides.

Key responsibilities:
- Lifecycle: Create, validate, rotate, extend, and invalidate sessions.
- Security: Hash user agent, check IP changes, enforce timeouts, prevent fixation via rotation, and audit sensitive actions.
- Storage: Flask session backed by Redis; durable records in PostgreSQL; Redis for mobile tokens and revocation lists.
- Protection: CSRF enabled with configurable headers and time limits; CSP nonce per request.

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)
- [config.py:316-326](file://app/config.py#L316-L326)

## Architecture Overview
The system supports two primary flows:
- Web browser sessions: Managed by SessionManager with Redis-backed Flask sessions and PostgreSQL-backed durable records for revocation and device sessions.
- Native mobile sessions: Access and refresh tokens stored in Redis, validated against PostgreSQL device and server sessions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask App"
participant SM as "SessionManager"
participant DB as "PostgreSQL"
participant Redis as "Redis"
Client->>Flask : Login / Protected Request
Flask->>SM : create_secure_session(user)
SM->>DB : start_server_session(public_user_id)
SM-->>Flask : session metadata + server_session_id
Flask->>Redis : store mobile tokens (if native)
Flask-->>Client : Set-Cookie + Response
Note over Client,Flask : Subsequent requests
Client->>Flask : Request with Cookie
Flask->>SM : require_valid_session()
SM->>SM : is_session_expired(), should_rotate_session()
SM->>DB : touch_device_session(session_id)
SM-->>Flask : Valid or redirect to login
```

**Diagram sources**
- [session_management.py:89-229](file://app/auth/session_management.py#L89-L229)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

## Detailed Component Analysis

### SessionManager and Browser Session Lifecycle
SessionManager handles:
- Timeout calculation based on user role and KYC tier.
- Expiration checks and rotation intervals.
- Rotation that clears and rebuilds session data with new timestamps and IDs.
- Integrity checks including user agent hashing and optional IP change warnings.
- Time remaining computation and warning flags.

```mermaid
flowchart TD
Start(["Request"]) --> CheckAuth{"Authenticated?"}
CheckAuth --> |No| RedirectLogin["Redirect to login"]
CheckAuth --> |Yes| CheckExpired{"Expired?"}
CheckExpired --> |Yes| Invalidate["Invalidate session"]
Invalidate --> RedirectLogin
CheckExpired --> |No| CheckIntegrity{"Integrity OK?"}
CheckIntegrity --> |No| Invalidate
CheckIntegrity --> |Yes| RotateCheck{"Should rotate?"}
RotateCheck --> |Yes| Rotate["Rotate session ID"]
RotateCheck --> |No| Proceed["Proceed to route"]
Rotate --> Proceed
```

**Diagram sources**
- [session_management.py:175-229](file://app/auth/session_management.py#L175-L229)

Security measures:
- Session fixation prevention via rotation on creation and periodic rotation.
- User agent hash comparison to detect client changes.
- IP change logging without immediate invalidation to support mobile users.
- Remember-me extended timeout capped at maximum.

Timeout policies:
- Default 30 minutes; max 120 minutes for trusted users.
- Shorter 15-minute timeout for low KYC tiers.
- Configurable SESSION_TIMEOUT_MINUTES.

Cleanup and rotation:
- Periodic rotation every 15 minutes.
- Sliding expiry for device sessions via touch_device_session throttled to ~1 hour.

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)

### Server Sessions and Device Sessions
Durable records:
- ServerSession: Tracks session_id, user_id, ip_address, user_agent, expires_at, and revocation status.
- Device Session: Tracks session_id, user_id, device fingerprint, ip, user_agent, expires_at, revoked_at, and reason.

Operations:
- start_server_session: Creates record, audits creation, returns session id even if persistence fails (non-fatal).
- revoke_session: Marks a specific server session revoked and audits.
- revoke_all_sessions_for_user: Revokes all active server sessions for a user.
- start_device_session: Creates device session with absolute cap of 90 days, audits creation, and notifies on new device.
- revoke_device_session: Revokes a single device session and audits.
- revoke_all_device_sessions_for_user: Revokes all active device sessions and audits.
- touch_device_session: Extends expiry up to 90-day cap, throttled to avoid frequent writes.

```mermaid
classDiagram
class ServerSession {
+string session_id
+string user_id
+string ip_address
+string user_agent
+datetime expires_at
+boolean is_revoked
}
class DeviceSession {
+string session_id
+bigint user_id
+string device_id
+string ip
+string user_agent
+datetime expires_at
+datetime revoked_at
+string revoked_reason
}
class SessionsAPI {
+start_server_session(public_user_id, ip, ua, ttl_hours) string
+revoke_session(session_id, revoked_by_user_id) bool
+revoke_all_sessions_for_user(public_user_id) void
+start_device_session(user, ip, ua, ttl_days, device_id, device_name) string?
+revoke_device_session(session_id, user_id, reason) bool
+revoke_all_device_sessions_for_user(user_id, reason) int
+touch_device_session(session_id) bool
}
SessionsAPI --> ServerSession : "creates/revokes"
SessionsAPI --> DeviceSession : "creates/revokes/touches"
```

**Diagram sources**
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)

Audit integration:
- All session operations emit audit events via AuditService.security, capturing extra_data such as session_id, TTL, and reasons.

Concurrency and durability:
- Database transactions with rollback on failure.
- Non-fatal fallbacks for audit failures to avoid blocking core flows.

**Section sources**
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)

### Mobile Token Generation and Validation
Native clients receive:
- Short-lived access token (10 minutes).
- Rotating refresh token (30 days).

Storage:
- Tokens stored in Redis with hashed keys and session sets for revocation.
- Access and refresh records include user_public_id, session_id, server_session_id, client, device_id, issued_at.

Validation:
- load_mobile_bearer_context reads access token from Authorization header, resolves record, and validates against device and server sessions in PostgreSQL.
- _resolve_record ensures user exists, is active, not deleted, and matches device session user_id.

Rotation:
- rotate_mobile_refresh_token uses a Lua script to atomically consume old refresh token, mark used, store new refresh token, update session set, and handle revocation/replay cases.

Revocation:
- mark_mobile_session_revoked deletes all tokens for a session and marks session revoked in Redis with TTL.

```mermaid
sequenceDiagram
participant Client as "Native Client"
participant API as "Mobile API"
participant Redis as "Redis"
participant DB as "PostgreSQL"
Client->>API : POST /auth/login (credentials)
API->>DB : start_server_session()
API->>DB : start_device_session()
API->>Redis : issue_mobile_tokens(access, refresh)
API-->>Client : {access_token, refresh_token, expires_in}
Client->>API : GET /protected (Authorization : Bearer access_token)
API->>Redis : load access record
API->>DB : resolve device + server sessions
API-->>Client : Response or 401
Client->>API : POST /refresh (refresh_token)
API->>Redis : rotate_mobile_refresh_token(Lua)
API-->>Client : New refresh_token
```

**Diagram sources**
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)

**Section sources**
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)

### Signed Tokens for Email Verification and Password Reset
Purpose-bound tokens:
- generate_email_token includes uid, purpose=verify, iat, optional nonce.
- verify_email_token validates purpose and age.
- generate_reset_token includes uid, purpose=reset, iat.
- verify_reset_token validates purpose and age.

Security:
- Fail-closed on missing or weak SECRET_KEY and SECURITY_SALT.
- URLSafeTimedSerializer enforces signature and expiration.

**Section sources**
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)

### Route-Level Authentication and Fresh User Checks
Decorators:
- require_fresh_user: Ensures user data is loaded from the database; forces logout and clears session if user is missing or inactive.
- require_role, require_org_role, require_permission: Enforce global and org-scoped roles and permissions.
- admin_required, owner_only, require_wallet_access: Specialized guards for sensitive areas.

Fresh user flow:
- Loads user from DB, checks is_active, logs potential hijacking if missing, revokes server session, logs out, clears sensitive session keys, flashes message, redirects to login.

```mermaid
flowchart TD
Start(["Route Entry"]) --> LoadUser["Load fresh user from DB"]
LoadUser --> Found{"User found and active?"}
Found --> |No| RevokeSession["Revoke server session"]
RevokeSession --> Logout["logout_user()"]
Logout --> ClearKeys["Clear sensitive session keys"]
ClearKeys --> FlashMsg["Flash 'session invalid'"]
FlashMsg --> RedirectLogin["Redirect to login"]
Found --> |Yes| Continue["Continue to route handler"]
```

**Diagram sources**
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)

**Section sources**
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)

### CSRF Protection and CSP Nonce
CSRF:
- Enabled by default with configurable secret key, time limit, strict SSL, headers, field name, and methods.
- Testing config disables CSRF for unit tests.

CSP:
- Per-request nonce generated and injected into templates via context processor.

Global hooks:
- before_request handlers set CSP nonce and touch device session for sliding expiry.

**Section sources**
- [config.py:469-477](file://app/config.py#L469-L477)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Dependency Analysis
Components depend on:
- Flask session and request context for browser sessions.
- PostgreSQL for durable server and device session records.
- Redis for mobile tokens, revocation lists, and atomic operations.
- AuditService for security event logging.
- Configuration for session storage type, cookie flags, and CSRF settings.

```mermaid
graph LR
SM["SessionManager"] --> DB["PostgreSQL"]
SM --> Redis["Redis"]
Sessions["Sessions API"] --> DB
Mobile["Mobile Tokens"] --> Redis
Mobile --> DB
Decorators["Auth Decorators"] --> DB
Config["Config"] --> SM
Config --> Sessions
Config --> Mobile
```

**Diagram sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)
- [config.py:316-326](file://app/config.py#L316-L326)

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [decorators.py:53-124](file://app/auth/decorators.py#L53-L124)
- [config.py:316-326](file://app/config.py#L316-L326)

## Performance Considerations
- Redis-backed Flask sessions reduce memory pressure and enable horizontal scaling.
- Device session sliding expiry throttles writes to ~1 hour to minimize DB load.
- Mobile token rotation uses Lua scripts for atomic operations, reducing race conditions and extra round-trips.
- Audit calls are wrapped in try/except to avoid blocking critical paths when auditing fails.
- Configuration allows tuning pool sizes, timeouts, and isolation levels for database connections.

Recommendations:
- Monitor Redis latency and connection pools.
- Use separate Redis databases for analytics vs sessions/cache to avoid contention.
- Ensure CSRF time limits align with expected user interaction patterns.
- Keep SESSION_COOKIE_SECURE and SESSION_COOKIE_SAMESITE configured appropriately for production.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Session expired:
  - Symptom: Redirect to login with flash message.
  - Cause: is_session_expired returned true or integrity violation detected.
  - Action: Verify SESSION_TIMEOUT_MINUTES and remember-me behavior; check user agent/IP consistency.

- CSRF token missing or invalid:
  - Symptom: 400 error with code csrf_missing or csrf_invalid.
  - Cause: Missing or expired CSRF token.
  - Action: Ensure WTF_CSRF_ENABLED and headers are configured; refresh token endpoint available.

- Mobile token rejected:
  - Symptom: 401 mobile_auth_required.
  - Cause: Invalid or revoked token; device/server session expired.
  - Action: Rotate refresh token; verify device and server sessions in PostgreSQL; check Redis revocation list.

- Fresh user check fails:
  - Symptom: Forced logout and session cleared.
  - Cause: User not found or inactive in DB.
  - Action: Re-authenticate; ensure server session revocation occurs.

Operational tips:
- Inspect audit logs for session_created, session_revoked, device_session_created, device_session_revoked, and all_device_sessions_revoked events.
- Validate Redis connectivity; OTP and mobile token features fail closed when Redis is unavailable.
- Review configuration for SESSION_TYPE, SESSION_REDIS_URL, and cookie flags.

**Section sources**
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [mobile_tokens.py:152-197](file://app/auth/mobile_tokens.py#L152-L197)
- [decorators.py:85-124](file://app/auth/decorators.py#L85-L124)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

## Conclusion
The session management system combines secure browser sessions, durable server/device records, and robust mobile token handling. It enforces strong security through rotation, integrity checks, CSRF protection, and comprehensive auditing. With Redis-backed storage and PostgreSQL-backed durability, it scales horizontally while maintaining safety. Proper configuration and monitoring ensure reliable operation across environments.

[No sources needed since this section summarizes without analyzing specific files]