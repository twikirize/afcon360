# Session Management

<cite>
**Referenced Files in This Document**
- [session_management.py](file://app/auth/session_management.py)
- [sessions.py](file://app/auth/sessions.py)
- [mobile_tokens.py](file://app/auth/mobile_tokens.py)
- [tokens.py](file://app/auth/tokens.py)
- [__init__.py](file://app/__init__.py)
- [account_deletion_service.py](file://app/auth/account_deletion_service.py)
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
This document provides detailed API and implementation documentation for session management across browser sessions, server-side device sessions, and mobile bearer tokens. It covers session creation, renewal, termination, ID rotation, fixation prevention, concurrent session handling, token lifecycle, persistence options, timeout configuration, cleanup procedures, security considerations, debugging approaches, and performance optimization strategies.

## Project Structure
Session functionality is implemented across several focused modules:
- Browser session manager with timeout, rotation, and integrity checks
- Server-side device sessions stored in the database
- Mobile access/refresh tokens stored in Redis with atomic rotation
- Purpose-bound signed tokens for email verification and password reset
- Application bootstrap hooks for CSRF protection, CSP nonces, and sliding device-session expiry

```mermaid
graph TB
subgraph "Browser"
A["Flask Session<br/>SessionManager"]
end
subgraph "Application"
B["Server Sessions<br/>ServerSession"]
C["Device Sessions<br/>Identity Session"]
D["Mobile Tokens<br/>Redis Access + Refresh"]
E["Signed Tokens<br/>Email / Reset"]
F["App Bootstrap Hooks<br/>CSRF + CSP + Touch Device"]
end
A --> B
A --> C
A --> F
C --> D
B --> D
E --> A
```

**Diagram sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-305](file://app/auth/sessions.py#L10-L305)
- [mobile_tokens.py:15-281](file://app/auth/mobile_tokens.py#L15-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

**Section sources**
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Core Components
- Browser session manager:
  - Creates secure sessions with metadata (creation time, last rotation, user agent hash, IP, timeout).
  - Enforces expiration, rotates session IDs periodically, validates integrity, and supports invalidation.
- Server sessions:
  - Persistent records with TTL, revocation, and audit logging.
- Device sessions:
  - Long-lived per-device tracking with sliding expiry capped at an absolute maximum.
- Mobile tokens:
  - Short-lived access tokens and rotating refresh tokens backed by Redis with atomic operations.
- Signed tokens:
  - Purpose-bound, time-limited tokens for email verification and password reset.

Key responsibilities:
- Creation: initialize metadata, set timeouts, record fingerprints, and persist where required.
- Renewal: rotate session IDs, extend device sessions via sliding expiry, and refresh mobile tokens atomically.
- Termination: revoke server/device sessions, clear browser sessions, and invalidate mobile tokens.

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-305](file://app/auth/sessions.py#L10-L305)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [tokens.py:17-44](file://app/auth/tokens.py#L17-L44)

## Architecture Overview
The system combines three layers of session state:
- Browser-level Flask session managed by SessionManager
- Database-backed server and device sessions for durable tracking and revocation
- Redis-backed opaque mobile tokens for high-performance native clients

```mermaid
sequenceDiagram
participant Client as "Client"
participant App as "Flask App"
participant SM as "SessionManager"
participant DB as "Database"
participant Redis as "Redis"
Client->>App : "POST /login"
App->>SM : "create_secure_session(user)"
SM-->>App : "Flask session created"
App->>DB : "start_server_session(public_user_id)"
DB-->>App : "server_session_id"
App->>DB : "start_device_session(user)"
DB-->>App : "device_session_id"
App->>Redis : "issue_mobile_tokens(...)"
Redis-->>App : "access_token + refresh_token"
App-->>Client : "Set cookies + redirect"
Note over Client,App : "Subsequent requests validate Flask session,<br/>touch device session, and use mobile tokens when applicable."
```

**Diagram sources**
- [session_management.py:89-116](file://app/auth/session_management.py#L89-L116)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

## Detailed Component Analysis

### Browser Session Manager
Responsibilities:
- Compute per-user timeout based on role and KYC tier.
- Create secure sessions with metadata and flags.
- Check expiration, rotate session IDs, validate integrity, and provide remaining-time hints.
- Provide middleware to enforce valid sessions and optional rotation.

Security behaviors:
- Rotates session ID after a configurable interval to mitigate fixation.
- Stores user-agent hash and logs warnings on mismatch.
- Logs IP changes without immediate invalidation to support mobile users.

Timeout behavior:
- Reads SESSION_TIMEOUT_MINUTES from application config; falls back to defaults.
- Supports warning window before expiration.

```mermaid
flowchart TD
Start(["Request enters route"]) --> CheckAuth{"Authenticated?"}
CheckAuth --> |No| Redirect["Redirect to login"]
CheckAuth --> |Yes| Expired{"Session expired?"}
Expired --> |Yes| Invalidate["Invalidate session"] --> Redirect
Expired --> |No| Integrity{"Integrity OK?"}
Integrity --> |No| Invalidate2["Invalidate session"] --> Redirect
Integrity --> |Yes| Rotate{"Should rotate?"}
Rotate --> |Yes| DoRotate["Rotate session ID"]
Rotate --> |No| Continue["Proceed to handler"]
DoRotate --> Continue
```

**Diagram sources**
- [session_management.py:46-87](file://app/auth/session_management.py#L46-L87)
- [session_management.py:117-138](file://app/auth/session_management.py#L117-L138)
- [session_management.py:175-209](file://app/auth/session_management.py#L175-L209)

Practical usage patterns:
- Protect routes with require_valid_session decorator.
- Use check_session_timeout to set UI warnings and auto-expire logic.
- Call create_secure_session after successful authentication.
- Call invalidate_session on logout or security events.

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)

### Server Sessions
Responsibilities:
- Create persistent server sessions with TTL and audit logging.
- Revoke individual or all server sessions for a user.
- Support revocation reasons and audit trails.

Data model highlights:
- Unique session identifier, user reference, IP, user agent, expiry, revocation flag.

Concurrency and safety:
- Uses database transactions with rollback on failure.
- Audit failures are logged but do not block session creation.

Cleanup:
- Revocation marks sessions inactive; client-side tokens can be invalidated separately.

**Section sources**
- [sessions.py:10-110](file://app/auth/sessions.py#L10-L110)

### Device Sessions
Responsibilities:
- Create long-lived device sessions with fingerprinting and absolute expiry cap.
- Detect new devices and emit additional audit events.
- Revoke single or all device sessions with reason tracking.
- Sliding expiry extension throttled to avoid excessive writes.

Sliding expiry rules:
- Extends up to 30 days per touch, capped at 90 days from creation.
- Throttles updates if last touch was within one hour.

```mermaid
flowchart TD
TouchStart(["Touch device session"]) --> Load["Load device session"]
Load --> Found{"Found and active?"}
Found --> |No| EndFalse["Return False"]
Found --> |Yes| Throttle{"Last touch > 1h ago?"}
Throttle --> |No| EndFalse
Throttle --> |Yes| NewExpiry["Compute new expiry (now+30d, cap 90d)"]
NewExpiry --> Extend{"New expiry > current?"}
Extend --> |No| EndFalse
Extend --> |Yes| Commit["Update expires_at"] --> EndTrue["Return True"]
```

**Diagram sources**
- [sessions.py:273-305](file://app/auth/sessions.py#L273-L305)

**Section sources**
- [sessions.py:113-196](file://app/auth/sessions.py#L113-L196)
- [sessions.py:199-270](file://app/auth/sessions.py#L199-L270)
- [sessions.py:273-305](file://app/auth/sessions.py#L273-L305)

### Mobile Tokens
Responsibilities:
- Issue short-lived access tokens and rotating refresh tokens.
- Store tokens in Redis using SHA-256 digests as keys.
- Validate bearer tokens against user, device session, and server session.
- Perform atomic refresh-token rotation with replay detection.
- Invalidate all tokens for a device session.

Lifecycle:
- Access token TTL is short; refresh token TTL is longer.
- Rotation deletes old refresh key, stores used marker, and registers new refresh key under the same session.
- Replay detection uses a “used” marker keyed by the original refresh token.

```mermaid
sequenceDiagram
participant Client as "Native Client"
participant API as "Mobile API"
participant Redis as "Redis"
participant DB as "Database"
Client->>API : "POST /auth/refresh"
API->>Redis : "load refresh token"
Redis-->>API : "record"
API->>DB : "resolve device + server sessions"
DB-->>API : "valid context"
API->>Redis : "rotate_mobile_refresh_token(old, new)"
Redis-->>API : "rotation status"
alt Success
API->>Redis : "store_rotated_access_token(new)"
API-->>Client : "new access + refresh tokens"
else Replay detected
API->>DB : "revoke device + server sessions"
API-->>Client : "401 reuse detected"
end
```

**Diagram sources**
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)
- [mobile_tokens.py:98-149](file://app/auth/mobile_tokens.py#L98-L149)
- [mobile_tokens.py:200-255](file://app/auth/mobile_tokens.py#L200-L255)

Concurrent session handling:
- Each device session maintains a set of associated token keys in Redis.
- Revocation clears all token keys and sets a revoked-session marker with TTL.

**Section sources**
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)

### Signed Tokens
Purpose:
- Generate and verify purpose-bound, time-limited tokens for email verification and password reset.

Behavior:
- Fail-closed if secrets are missing or weak.
- Verifier enforces max age and purpose constraints.

Storage strategy:
- Tokens are returned to clients; server only verifies them. No durable storage is required beyond verifying timestamps and purpose.

**Section sources**
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)

### Application Bootstrap Hooks
CSRF protection:
- Converts CSRF errors into structured JSON responses and clears the session on CSRF failure.

CSP nonce injection:
- Generates per-request CSP nonce and injects it into templates to prevent XSS.

Sliding device session expiry:
- Before request hook calls touch_device_session for authenticated requests, throttling writes.

**Section sources**
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Dependency Analysis
High-level dependencies:
- SessionManager depends on Flask session, request, and app config.
- Server and device sessions depend on SQLAlchemy models and audit service.
- Mobile tokens depend on Redis and identity models.
- Signed tokens depend on itsdangerous serializer and environment secrets.

```mermaid
graph LR
SM["SessionManager"] --> Flask["Flask session/request/config"]
SM --> KYC["KYC tier lookup"]
SS["ServerSession"] --> DB["SQLAlchemy"]
DS["DeviceSession"] --> DB
MT["MobileTokens"] --> Redis["Redis"]
MT --> DS
MT --> SS
ST["SignedTokens"] --> Env["Environment secrets"]
App["App Bootstrap"] --> CSRF["CSRF handling"]
App --> CSP["CSP nonce"]
App --> Touch["Touch device session"]
```

**Diagram sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-305](file://app/auth/sessions.py#L10-L305)
- [mobile_tokens.py:15-281](file://app/auth/mobile_tokens.py#L15-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

**Section sources**
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-305](file://app/auth/sessions.py#L10-L305)
- [mobile_tokens.py:15-281](file://app/auth/mobile_tokens.py#L15-L281)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Performance Considerations
- Prefer Redis-backed mobile tokens for high-throughput native clients; they avoid repeated database queries for bearer validation.
- Use sliding device session expiry with throttling to minimize database writes during frequent requests.
- Rotate session IDs periodically to balance security and overhead; adjust rotation interval based on traffic patterns.
- Keep access tokens short-lived to reduce exposure windows; rely on refresh rotation for continuity.
- Avoid storing sensitive data in Flask sessions; store only identifiers and minimal metadata.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and diagnostics:
- CSRF failures:
  - Inspect structured error codes for missing, expired, or invalid CSRF tokens.
  - Ensure session is cleared and user redirected on CSRF failure.
- Session fixation or hijacking:
  - Verify session rotation occurs after login and periodically thereafter.
  - Check user-agent hash mismatches and log warnings.
- Token replay:
  - Confirm refresh-token rotation returns replay detection and triggers full session revocation.
- Expiration confusion:
  - Differentiate between Flask session timeout, device session sliding expiry, and mobile token TTLs.
- Cleanup after account deletion:
  - Ensure device and server sessions are revoked and mobile tokens are cleared.

Operational tips:
- Log revocation reasons and audit events for forensic analysis.
- Monitor Redis connectivity; mobile token features fail closed if Redis is unavailable.
- Use structured error responses to guide clients toward token refresh or re-authentication flows.

**Section sources**
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [mobile_tokens.py:200-281](file://app/auth/mobile_tokens.py#L200-L281)
- [account_deletion_service.py:374-406](file://app/auth/account_deletion_service.py#L374-L406)

## Conclusion
The session management subsystem integrates browser sessions, durable device/server sessions, and high-performance mobile tokens. It enforces strong security through rotation, integrity checks, revocation, and audit logging. Configuration-driven timeouts, sliding expiry, and atomic token rotation provide both safety and scalability. For production deployments, ensure Redis availability, configure secrets securely, and tune timeouts and rotation intervals according to risk and traffic profiles.

[No sources needed since this section summarizes without analyzing specific files]