# Login & Session Management

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [sessions.py](file://app/auth/sessions.py)
- [session_management.py](file://app/auth/session_management.py)
- [tokens.py](file://app/auth/tokens.py)
- [mobile_tokens.py](file://app/auth/mobile_tokens.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [otp_store.py](file://app/auth/otp_store.py)
- [rate_limiting.py](file://app/utils/rate_limiting.py)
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
This document provides comprehensive API documentation for login and session management endpoints, including standard username/password authentication, MFA verification with TOTP tokens and backup codes, JWT-like opaque token handling for native clients, and session lifecycle controls. It explains token generation, refresh mechanisms, session fixation prevention through session ID rotation, security headers, error responses, rate limiting, brute-force protection, logout procedures, debugging approaches, and performance optimization tips for high-traffic scenarios.

## Project Structure
The authentication subsystem is organized around Flask blueprints and modular services:
- Authentication routes define HTTP endpoints for registration, login, MFA, email/phone verification, and related flows.
- Session utilities manage server-side sessions, device sessions, revocation, and sliding expiry.
- Token modules provide purpose-bound signed tokens and opaque mobile access/refresh tokens backed by Redis.
- OTP services handle secure OTP generation, storage, delivery, and verification across channels.
- Rate limiting utilities protect sensitive endpoints from abuse.

```mermaid
graph TB
subgraph "Auth Routes"
R["auth/routes.py"]
end
subgraph "Session Layer"
S["auth/sessions.py"]
SM["auth/session_management.py"]
end
subgraph "Token Layer"
T["auth/tokens.py"]
MT["auth/mobile_tokens.py"]
end
subgraph "OTP Layer"
O["auth/otp_service.py"]
OS["auth/otp_store.py"]
end
subgraph "Rate Limiting"
RL["utils/rate_limiting.py"]
end
R --> S
R --> SM
R --> T
R --> MT
R --> O
O --> OS
R --> RL
```

**Diagram sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [sessions.py:1-120](file://app/auth/sessions.py#L1-L120)
- [session_management.py:1-120](file://app/auth/session_management.py#L1-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:1-120](file://app/auth/mobile_tokens.py#L1-L120)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [otp_store.py:1-120](file://app/auth/otp_store.py#L1-L120)
- [rate_limiting.py:1-120](file://app/utils/rate_limiting.py#L1-L120)

**Section sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [sessions.py:1-120](file://app/auth/sessions.py#L1-L120)
- [session_management.py:1-120](file://app/auth/session_management.py#L1-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:1-120](file://app/auth/mobile_tokens.py#L1-L120)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [otp_store.py:1-120](file://app/auth/otp_store.py#L1-L120)
- [rate_limiting.py:1-120](file://app/utils/rate_limiting.py#L1-L120)

## Core Components
- Authentication routes: Registration, signup verification, email/phone verification, login, logout, MFA helpers, CSRF token generation, and dashboard routing logic.
- Server and device sessions: Creation, revocation, sliding expiry, audit logging, and device fingerprinting.
- Tokens: Purpose-bound signed tokens (email verification/reset) and opaque mobile access/refresh tokens with Redis-backed state.
- OTP service: Secure OTP generation, HMAC hashing, TTL-aware storage, multi-channel delivery, and atomic consumption.
- Rate limiting: In-process limiter with decorator support and response headers.

Key responsibilities:
- Enforce input validation, constant-time delays, and safe redirects.
- Prevent session fixation via session ID rotation after successful authentication.
- Provide robust MFA verification for TOTP and backup codes.
- Ensure tokens are short-lived, revocable, and tied to active device/server sessions.
- Protect endpoints with rate limits and return informative errors.

**Section sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [sessions.py:10-120](file://app/auth/sessions.py#L10-L120)
- [session_management.py:15-120](file://app/auth/session_management.py#L15-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:55-120](file://app/auth/mobile_tokens.py#L55-L120)
- [otp_service.py:22-120](file://app/auth/otp_service.py#L22-L120)
- [otp_store.py:160-230](file://app/auth/otp_store.py#L160-L230)
- [rate_limiting.py:18-120](file://app/utils/rate_limiting.py#L18-L120)

## Architecture Overview
The authentication flow combines browser-based and native client patterns:
- Browser login uses form submissions, CSRF tokens, and session cookies with rotation on success.
- Native clients use opaque bearer tokens; access tokens are short-lived and refreshed via a rotating refresh token stored in Redis.
- MFA verification supports TOTP and backup codes, with audit trails and transparent secret encryption upgrades.
- OTPs are hashed, TTL-scoped, and consumed atomically to prevent replay.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Auth as "auth/routes.py"
participant Sessions as "auth/sessions.py"
participant Mobile as "auth/mobile_tokens.py"
participant OTP as "auth/otp_service.py"
participant Store as "auth/otp_store.py"
Client->>Auth : POST /login (username, password)
Auth->>Auth : validate inputs, CSRF, rate limit
Auth->>Sessions : start_server_session(...)
Sessions-->>Auth : server_session_id
Auth->>Mobile : issue_mobile_tokens(..., server_session_id)
Mobile-->>Auth : access_token, refresh_token
Auth-->>Client : {access_token, refresh_token}
Client->>Mobile : GET /api/resource (Bearer access_token)
Mobile->>Mobile : load_mobile_bearer_context()
Mobile-->>Client : resource data or 401
Client->>Mobile : POST /refresh (refresh_token)
Mobile->>Mobile : rotate_mobile_refresh_token(...)
Mobile-->>Client : new_access_token, new_refresh_token
Client->>Auth : POST /mfa (totp_code or backup_code)
Auth->>Auth : _verify_mfa_token(...)
Auth-->>Client : success or error
```

**Diagram sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [mobile_tokens.py:55-120](file://app/auth/mobile_tokens.py#L55-L120)
- [mobile_tokens.py:152-198](file://app/auth/mobile_tokens.py#L152-L198)
- [mobile_tokens.py:200-245](file://app/auth/mobile_tokens.py#L200-L245)
- [otp_service.py:110-176](file://app/auth/otp_service.py#L110-L176)
- [otp_store.py:160-230](file://app/auth/otp_store.py#L160-L230)

## Detailed Component Analysis

### Authentication Routes
Responsibilities:
- Registration and signup verification with optional email OTP.
- Email and phone verification flows using OTP codes.
- Login helper functions, MFA verification for TOTP and backup codes, and session fixation prevention via session ID rotation.
- CSRF token generation and dashboard routing based on roles and context.

Key behaviors:
- MFA verification checks for an active TOTP secret, supports backup codes, records proof, and rotates session IDs post-authentication.
- Session fixation prevention calls session interface regeneration when available.
- Dashboard routing selects the highest-privilege role target and handles special contexts like driver profiles.

```mermaid
flowchart TD
Start(["Login Request"]) --> Validate["Validate Inputs<br/>Username/Password"]
Validate --> Valid{"Valid?"}
Valid --> |No| Error["Return Invalid Credentials Error"]
Valid --> |Yes| CreateSession["Create Server Session"]
CreateSession --> IssueTokens["Issue Mobile Access/Refresh Tokens"]
IssueTokens --> RotateSID["Rotate Session ID"]
RotateSID --> Success["Return Tokens + Redirect"]
```

**Diagram sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [mobile_tokens.py:55-120](file://app/auth/mobile_tokens.py#L55-L120)

**Section sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [routes.py:346-354](file://app/auth/routes.py#L346-L354)
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-702](file://app/auth/routes.py#L635-L702)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)

### Session Management
Responsibilities:
- Server sessions: creation, revocation, and audit logging.
- Device sessions: creation, revocation, sliding expiry, and device fingerprinting.
- Session manager: timeout calculation, integrity checks, rotation, and invalidation.

Key behaviors:
- Server sessions store user public ID, IP, user agent, and expiration; revocation audits events.
- Device sessions include absolute caps and sliding expiry updates throttled by time since last touch.
- Session manager enforces timeouts, rotates session IDs periodically, validates user agent consistency, and logs warnings on IP changes.

```mermaid
classDiagram
class ServerSession {
+string session_id
+string user_id
+string ip_address
+string user_agent
+datetime expires_at
+boolean is_revoked
+start_server_session(public_user_id, ip, ua, ttl_hours) string
+revoke_session(session_id, revoked_by_user_id) bool
+revoke_all_sessions_for_user(public_user_id) void
}
class DeviceSession {
+string session_id
+int user_id
+string device_id
+string ip
+string user_agent
+datetime expires_at
+datetime revoked_at
+string revoked_reason
+start_device_session(user, ip, ua, ttl_days, device_id, device_name) string
+revoke_device_session(session_id, user_id, reason) bool
+revoke_all_device_sessions_for_user(user_id, reason) int
+touch_device_session(session_id) bool
}
class SessionManager {
+get_session_timeout(user) int
+is_session_expired() bool
+should_rotate_session() bool
+rotate_session_id() void
+create_secure_session(user, remember_me) void
+validate_session_integrity() bool
+get_session_time_remaining() dict
+invalidate_session(reason) void
+invalidate_all_user_sessions(user_id) void
}
ServerSession <.. DeviceSession : "complementary session types"
SessionManager ..> ServerSession : "uses"
SessionManager ..> DeviceSession : "uses"
```

**Diagram sources**
- [sessions.py:10-120](file://app/auth/sessions.py#L10-L120)
- [sessions.py:120-306](file://app/auth/sessions.py#L120-L306)
- [session_management.py:15-120](file://app/auth/session_management.py#L15-L120)

**Section sources**
- [sessions.py:10-120](file://app/auth/sessions.py#L10-L120)
- [sessions.py:120-306](file://app/auth/sessions.py#L120-L306)
- [session_management.py:15-120](file://app/auth/session_management.py#L15-L120)
- [session_management.py:174-230](file://app/auth/session_management.py#L174-L230)

### Tokens and Refresh Mechanisms
Responsibilities:
- Purpose-bound signed tokens for email verification and password reset.
- Opaque native access and refresh tokens with Redis-backed state, revocation lists, and atomic refresh rotation.

Key behaviors:
- Signed tokens embed purpose and issuance time; verification enforces max age and purpose constraints.
- Mobile tokens include user public ID, session IDs, client/device metadata, and issued timestamp.
- Refresh rotation consumes the old refresh token once, stores a replacement, and maintains session key sets for bulk revocation.
- Bearer context loading validates token type, session validity, device session expiry, server session status, and user activity.

```mermaid
sequenceDiagram
participant Client as "Native Client"
participant Mobile as "auth/mobile_tokens.py"
participant Redis as "Redis"
participant DB as "Identity DB"
Client->>Mobile : POST /refresh (refresh_token)
Mobile->>Redis : read refresh record
Mobile->>DB : resolve device/session/user
DB-->>Mobile : valid if active
Mobile->>Redis : rotate refresh token (atomic Lua)
Redis-->>Mobile : result code
Mobile-->>Client : new_access_token, new_refresh_token
```

**Diagram sources**
- [tokens.py:17-44](file://app/auth/tokens.py#L17-L44)
- [mobile_tokens.py:55-120](file://app/auth/mobile_tokens.py#L55-L120)
- [mobile_tokens.py:152-198](file://app/auth/mobile_tokens.py#L152-L198)
- [mobile_tokens.py:200-245](file://app/auth/mobile_tokens.py#L200-L245)

**Section sources**
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:55-120](file://app/auth/mobile_tokens.py#L55-L120)
- [mobile_tokens.py:152-198](file://app/auth/mobile_tokens.py#L152-L198)
- [mobile_tokens.py:200-245](file://app/auth/mobile_tokens.py#L200-L245)

### OTP Service and Storage
Responsibilities:
- Secure OTP generation, HMAC hashing, TTL-aware storage, and atomic consumption.
- Multi-channel delivery (email, SMS, WhatsApp) with retries, permanent failure detection, and development fallback logging.
- Atomic compare-and-delete ensures single-use semantics across concurrent workers.

Key behaviors:
- OTPs are hashed with a peppered HMAC before storage; verification uses constant-time comparison.
- Storage layer prefers Redis with thread-safe in-memory fallback; required mode fails closed when Redis is unavailable.
- Delivery includes retry with exponential backoff, alerts on spikes, and dev fallback that logs OTPs safely.

```mermaid
flowchart TD
Gen["Generate OTP"] --> Hash["Hash OTP with Pepper"]
Hash --> Store["Store Hashed OTP with TTL"]
Store --> Deliver["Deliver via Channels"]
Deliver --> Verify["Verify OTP (compare hash)"]
Verify --> Consume["Atomic Compare-and-Delete"]
Consume --> Done["Success"]
Deliver --> Fail["Delivery Failed"]
Fail --> Retry{"Retry Allowed?"}
Retry --> |Yes| Deliver
Retry --> |No| Alert["Alert Failure Spike"]
```

**Diagram sources**
- [otp_service.py:34-120](file://app/auth/otp_service.py#L34-L120)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:160-230](file://app/auth/otp_store.py#L160-L230)
- [otp_store.py:284-315](file://app/auth/otp_store.py#L284-L315)

**Section sources**
- [otp_service.py:34-120](file://app/auth/otp_service.py#L34-L120)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:160-230](file://app/auth/otp_store.py#L160-L230)
- [otp_store.py:284-315](file://app/auth/otp_store.py#L284-L315)

### Rate Limiting and Brute Force Protection
Responsibilities:
- Decorator-based rate limiting with configurable windows and per-endpoint buckets.
- Response headers expose limits, remaining requests, and reset times.
- Endpoints apply specific limits (e.g., registration, verification, resend).

Key behaviors:
- Default identifier uses IP address; custom identifiers can partition buckets by authenticated actor.
- When exceeded, raises a structured error with retry guidance; headers included for client backoff.

**Section sources**
- [rate_limiting.py:18-120](file://app/utils/rate_limiting.py#L18-L120)
- [rate_limiting.py:104-170](file://app/utils/rate_limiting.py#L104-L170)
- [routes.py:361-363](file://app/auth/routes.py#L361-L363)
- [routes.py:502-504](file://app/auth/routes.py#L502-L504)
- [routes.py:575-577](file://app/auth/routes.py#L575-L577)
- [routes.py:608-610](file://app/auth/routes.py#L608-L610)
- [routes.py:635-637](file://app/auth/routes.py#L635-L637)
- [routes.py:652-655](file://app/auth/routes.py#L652-L655)
- [routes.py:708-711](file://app/auth/routes.py#L708-L711)
- [routes.py:779-782](file://app/auth/routes.py#L779-L782)

## Dependency Analysis
Authentication routes depend on session utilities, token modules, OTP services, and rate limiting. Session utilities depend on database models and audit services. Mobile token handling depends on Redis and identity sessions. OTP services depend on the TTL-aware store which abstracts Redis and memory fallback.

```mermaid
graph LR
Routes["auth/routes.py"] --> Sessions["auth/sessions.py"]
Routes --> Tokens["auth/tokens.py"]
Routes --> Mobile["auth/mobile_tokens.py"]
Routes --> OTP["auth/otp_service.py"]
Routes --> RL["utils/rate_limiting.py"]
OTP --> Store["auth/otp_store.py"]
Mobile --> Redis["Redis"]
Sessions --> DB["Database"]
```

**Diagram sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [sessions.py:1-120](file://app/auth/sessions.py#L1-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:1-120](file://app/auth/mobile_tokens.py#L1-L120)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [otp_store.py:1-120](file://app/auth/otp_store.py#L1-L120)
- [rate_limiting.py:1-120](file://app/utils/rate_limiting.py#L1-L120)

**Section sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [sessions.py:1-120](file://app/auth/sessions.py#L1-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [mobile_tokens.py:1-120](file://app/auth/mobile_tokens.py#L1-L120)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [otp_store.py:1-120](file://app/auth/otp_store.py#L1-L120)
- [rate_limiting.py:1-120](file://app/utils/rate_limiting.py#L1-L120)

## Performance Considerations
- Prefer Redis-backed OTP storage and mobile token state in production; the store module falls back to memory only when Redis is not required.
- Use sliding expiry for device sessions to reduce write frequency; touches are throttled to once per hour.
- Apply rate limits at endpoints to protect against brute force and mitigate denial-of-service risks.
- Keep access tokens short-lived and rotate refresh tokens atomically to minimize exposure and reduce Redis churn.
- Audit operations should be wrapped in try/except blocks to avoid blocking critical auth paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and diagnostics:
- Invalid credentials: Ensure inputs are validated and CSRF tokens present; check rate limit headers for throttling.
- Expired sessions: Verify session timestamps and timeouts; ensure session ID rotation occurs post-authentication.
- MFA failures: Confirm active TOTP enrollment, correct window tolerance, and backup code format; inspect audit logs for TOTP proofs.
- OTP delivery failures: Check SMTP/SendGrid configuration; review delivery failure alerts and dev fallback logs.
- Redis dependency: If required Redis is unavailable, auth-state writes/read may fail closed; verify REDIS_REQUIRED settings.

Actionable steps:
- Inspect response headers for X-RateLimit-* and Retry-After.
- Review audit events for session creation/revocation and new sign-in notifications.
- Enable debug OTP logging in development to surface codes without sending emails.

**Section sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [sessions.py:19-120](file://app/auth/sessions.py#L19-L120)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:160-230](file://app/auth/otp_store.py#L160-L230)
- [rate_limiting.py:78-120](file://app/utils/rate_limiting.py#L78-L120)

## Conclusion
The authentication and session management system provides robust, secure flows for both browser and native clients. It enforces strong session hygiene, supports MFA with TOTP and backup codes, and manages tokens with short lifetimes and atomic refresh rotation. Rate limiting and audit logging help defend against abuse while providing actionable diagnostics. For high-traffic deployments, rely on Redis-backed storage, sliding expiry, and careful rate-limit configuration to maintain performance and security.

[No sources needed since this section summarizes without analyzing specific files]