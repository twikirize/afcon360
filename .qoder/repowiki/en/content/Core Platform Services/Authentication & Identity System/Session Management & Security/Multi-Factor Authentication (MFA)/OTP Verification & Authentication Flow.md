# OTP Verification & Authentication Flow

<cite>
**Referenced Files in This Document**
- [otp_service.py](file://app/auth/otp_service.py)
- [otp_store.py](file://app/auth/otp_store.py)
- [routes.py](file://app/auth/routes.py)
- [sessions.py](file://app/auth/sessions.py)
- [session_management.py](file://app/auth/session_management.py)
- [rate_limiting.py](file://app/utils/rate_limiting.py)
- [services.py](file://app/auth/services.py)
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
This document explains the OTP-based multi-factor authentication (MFA) flow used during login, including time-based verification, stored OTP validation, method selection logic (TOTP vs SMS vs Email), and the verification pipeline with rate limiting, attempt tracking, and audit logging for failed attempts. It also covers fallback mechanisms such as backup codes and emergency access procedures, practical API call examples, error handling patterns, security considerations, and integration with session management and user context propagation after successful MFA verification.

## Project Structure
The OTP/MFA functionality is implemented across several modules:
- OTP generation, hashing, storage, and delivery orchestration live in the OTP service.
- A TTL-aware key/value store provides Redis-backed atomic operations with an in-memory fallback.
- Authentication routes coordinate login, MFA challenges, and post-login redirects.
- Session utilities manage server sessions, device sessions, rotation, and timeouts.
- Rate limiting utilities provide decorators and helpers to throttle endpoints.
- Auth services integrate OTP/TOTP verification into the login workflow.

```mermaid
graph TB
Client["Client"] --> Routes["Auth Routes<br/>login / verify-*"]
Routes --> Services["Auth Services<br/>authenticate_user + MFA helpers"]
Services --> OTPService["OTP Service<br/>generate/store/verify/send"]
OTPService --> Store["TTL Store<br/>Redis or Memory"]
Routes --> Sessions["Session Utilities<br/>server/device sessions"]
Routes --> RateLimit["Rate Limiting<br/>decorators"]
Services --> Audit["Audit Service<br/>failed attempts"]
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

**Section sources**
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)
- [services.py:495-817](file://app/auth/services.py#L495-L817)

## Core Components
- OTPService: Generates secure numeric OTPs, hashes them with a keyed HMAC, stores hashed values with TTL, verifies using constant-time comparison, and sends via multiple channels (email, SMS, WhatsApp). Includes multi-channel fallback and development fallback behavior.
- TTL Store: Provides Redis-backed get/set/delete/increment/ttl/compare-and-delete with thread-safe in-memory fallback. Ensures atomic OTP consumption and consistent TTL semantics.
- Auth Routes: Handle login, signup verification, email/phone verification, and MFA challenge flows. Enforce rate limits, progressive delays, IP-based attempt tracking, and audit logging.
- Auth Services: Integrate TOTP verification and stored OTP verification into the login flow, emit audit events on failures, and return structured results for the route layer.
- Sessions: Manage server sessions and long-lived device sessions, including creation, revocation, fingerprinting, sliding expiry, and audit events.
- Session Management: Provides timeout policies, rotation, integrity checks, and helper decorators for protected endpoints.
- Rate Limiting: Offers decorator-based throttling with configurable windows, per-endpoint buckets, and response headers.

**Section sources**
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

## Architecture Overview
The OTP/MFA architecture separates concerns between OTP lifecycle management, channel delivery, verification, and session establishment. The OTP service centralizes OTP generation, hashing, storage, and verification. The TTL store abstracts Redis and memory backends while preserving atomicity. Routes orchestrate the login and MFA challenge flows, applying rate limits and attempt tracking. Auth services bridge OTP/TOTP verification into the login process and emit audit events. Sessions record server and device sessions with auditing and sliding expiry.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant S as "Auth Services"
participant O as "OTP Service"
participant ST as "TTL Store"
participant CH as "Channel Handlers"
participant SS as "Sessions"
C->>R : POST /login (username/password)
R->>S : authenticate_user(identifier, password)
alt MFA required (TOTP enrolled)
S-->>R : MFA_REQUIRED {mfa_type : "totp"}
R->>C : Challenge TOTP code
C->>R : POST /mfa/verify (totp_code)
R->>S : verify_totp(user, code)
S->>O : verify_totp_secret(...)
O-->>S : success/failure
S-->>R : result
R->>SS : create server/device sessions
R-->>C : Redirect to dashboard
else MFA required (stored OTP)
S-->>R : MFA_REQUIRED {mfa_type : "sms/email"}
R->>O : send_otp_multi_channel(identifier, otp, purpose, channels)
O->>ST : store_otp(hash, ttl)
O->>CH : deliver via selected channel(s)
CH-->>O : delivery result
O-->>R : sent/dev_fallback/delivery_failed
C->>R : POST /mfa/verify (otp_code)
R->>O : verify_otp(identifier, otp, purpose)
O->>ST : compare_and_delete(hash)
O-->>R : success/failure
R->>SS : create server/device sessions
R-->>C : Redirect to dashboard
end
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)

## Detailed Component Analysis

### OTP Service
Responsibilities:
- Generate cryptographically secure numeric OTPs.
- Hash OTPs with HMAC-SHA256 using a pepper derived from app config.
- Store hashed OTPs with TTL; consume atomically via compare-and-delete.
- Verify OTPs using constant-time comparison.
- Send OTPs via email, SMS, or WhatsApp with a configured fallback chain.
- Provide development fallback when mail/SMS providers are unavailable.

Key behaviors:
- Purpose-scoped keys prevent cross-flow reuse.
- Multi-channel delivery respects system configuration and provider availability.
- Delivery failure alerting tracks spikes and emits critical logs.
- Dev fallback logs OTPs and auto-verify links for local development.

```mermaid
flowchart TD
Start(["send_otp_multi_channel"]) --> Validate["Validate identifier/otp/purpose"]
Validate --> BuildChannels["Build channel list from config"]
BuildChannels --> Store["store_otp(identifier, hash, purpose, ttl=300)"]
Store --> |Failed| ReturnStorageFail["Return storage_failed"]
Store --> Iterate["Iterate channels"]
Iterate --> ChannelEmail{"channel == email?"}
ChannelEmail --> |Yes| DeliverEmail["send_email_otp_checked(email, otp, purpose)"]
ChannelEmail --> |No| ChannelSMS{"channel in twilio_sms/twilio_whatsapp?"}
ChannelSMS --> |Yes| DeliverSMS["handler.deliver(phone, otp)"]
ChannelSMS --> |No| NextChannel["Next channel"]
DeliverEmail --> EmailOK{"success?"}
EmailOK --> |Yes| ReturnSent["Return sent (email)"]
EmailOK --> |No| RetryOrNext["Retry or next channel"]
DeliverSMS --> SMSOK{"success?"}
SMSOK --> |Yes| ReturnSentSMS["Return sent (SMS/WhatsApp)"]
SMSOK --> |No| RetryOrNext
RetryOrNext --> NextChannel
NextChannel --> Done{"All channels exhausted?"}
Done --> |Yes| DevFallback{"dev fallback allowed?"}
DevFallback --> |Yes| ReturnDev["Return dev_fallback"]
DevFallback --> |No| Invalidate["invalidate_otp(identifier, purpose)"]
Invalidate --> ReturnDeliveryFail["Return delivery_failed"]
Done --> |No| Iterate
```

**Diagram sources**
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)

**Section sources**
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)

### TTL Store
Responsibilities:
- Provide Redis-backed get/set/delete/increment/ttl/expire/compare-and-delete.
- Fall back to a thread-safe in-memory store when Redis is unavailable.
- Fail closed when Redis is required by application configuration.
- Preserve TTL semantics and windowed counters for rate limiting and OTP lifetimes.

Key behaviors:
- Atomic compare-and-delete ensures single-use OTP consumption.
- INCR preserves original window TTL so rate-limit windows do not extend.
- Encoded JSON values with decode/encode helpers.

```mermaid
classDiagram
class TTLStore {
+store_set(key, value, ttl) bool
+store_get(key) Any
+store_delete(key) bool
+store_incr(key, ttl) int
+store_ttl(key) int
+store_expire(key, ttl) bool
+store_compare_and_delete(key, expected) bool
}
class MemoryStore {
-_data dict
-_lock RLock
+get(key) Any
+set(key, value, ttl) bool
+incr(key, ttl) int
+ttl(key) int
+compare_and_delete(key, expected) bool
}
TTLStore --> MemoryStore : "fallback"
```

**Diagram sources**
- [otp_store.py:31-120](file://app/auth/otp_store.py#L31-L120)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)

**Section sources**
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)

### Auth Routes
Responsibilities:
- Handle registration, signup OTP verification, email/phone verification, and login.
- Enforce rate limits and progressive delays for failed attempts.
- Track IP-based attempts and show CAPTCHA after thresholds.
- Emit audit events for failed logins and MFA failures.
- Set up server and device sessions after successful authentication.

Key behaviors:
- Progressive delay based on IP attempts.
- IP attempt counter with TTL window.
- Constant-time delay helper to mitigate timing attacks.
- Post-login redirect logic selects appropriate dashboard based on roles and context.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant RL as "Rate Limiter"
participant S as "Auth Services"
participant O as "OTP Service"
participant ST as "TTL Store"
participant SS as "Sessions"
C->>R : POST /login
R->>RL : Check rate limit
RL-->>R : allowed/remaining/reset
R->>R : Track IP attempts (Redis)
R->>S : authenticate_user(identifier, password)
alt MFA required
S-->>R : MFA_REQUIRED
R->>O : send_otp_multi_channel(...)
O->>ST : store_otp(...)
O-->>R : sent/dev_fallback
C->>R : POST /mfa/verify (otp)
R->>O : verify_otp(...)
O->>ST : compare_and_delete(...)
O-->>R : success/failure
R->>SS : start_server_session/start_device_session
R-->>C : Redirect to dashboard
else Success without MFA
R->>SS : start_server_session/start_device_session
R-->>C : Redirect to dashboard
end
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)

### Auth Services
Responsibilities:
- Integrate TOTP verification and stored OTP verification into the login flow.
- Emit audit events for failed MFA attempts.
- Return structured results indicating MFA requirement and method.

Key behaviors:
- For TOTP-enrolled users, require TOTP proof; otherwise generate and store OTP for SMS/email fallback.
- On invalid TOTP, emit mfa_failed event and return error.
- On invalid stored OTP, emit mfa_failed event and return error with remaining attempts.

**Section sources**
- [services.py:495-817](file://app/auth/services.py#L495-L817)

### Sessions and Session Management
Responsibilities:
- Create and revoke server sessions and device sessions.
- Fingerprint devices, enforce absolute caps, and support sliding expiry.
- Provide session timeout policies, rotation, integrity checks, and decorators.

Key behaviors:
- Server sessions track public user ID, IP, UA, and expiration.
- Device sessions include fingerprinting, new-device detection, and audit events.
- SessionManager enforces timeouts, rotation intervals, and integrity validation.

**Section sources**
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)

### Rate Limiting
Responsibilities:
- Provide decorator-based rate limiting with configurable windows and identifiers.
- Expose headers for clients to handle retries.

Key behaviors:
- Per-endpoint buckets by default; custom identifier functions supported.
- Reuse decision for response headers to avoid double counting.

**Section sources**
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

## Dependency Analysis
The OTP/MFA flow depends on:
- OTPService for OTP lifecycle and delivery orchestration.
- TTL Store for atomic operations and TTL semantics.
- Auth Routes for request handling, rate limiting, and session setup.
- Auth Services for integrating TOTP and stored OTP verification into login.
- Sessions for server/device session management and auditing.
- Rate Limiting for endpoint throttling.

```mermaid
graph LR
Routes["Auth Routes"] --> Services["Auth Services"]
Services --> OTPService["OTP Service"]
OTPService --> Store["TTL Store"]
Routes --> Sessions["Sessions"]
Routes --> RateLimit["Rate Limiting"]
Services --> Audit["Audit Service"]
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:495-817](file://app/auth/services.py#L495-L817)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)

## Performance Considerations
- Use Redis-backed TTL store in production for shared state across workers; fall back to in-memory only when Redis is unavailable and not required.
- Prefer atomic compare-and-delete for OTP consumption to avoid race conditions under concurrency.
- Apply rate limits at route boundaries to protect against brute force and resource exhaustion.
- Use progressive delays and IP attempt tracking to slow down attackers without blocking legitimate users excessively.
- Keep OTP TTL short (e.g., 300 seconds) to minimize exposure windows.
- Avoid unnecessary writes in session touch paths; use sliding expiry thresholds to reduce database load.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- OTP never verified: Ensure OTP was stored before sending; check TTL store connectivity and that compare-and-delete succeeds.
- Delivery failures: Inspect channel handler responses; permanent failures (5xx) short-circuit retries; dev fallback logs OTPs locally.
- Rate limited: Check X-RateLimit headers and Retry-After; adjust limits if necessary.
- Session issues: Verify server/device session creation and rotation; ensure session integrity checks pass.
- Audit gaps: Confirm audit events are emitted for failed logins and MFA failures.

**Section sources**
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [routes.py:922-1350](file://app/auth/routes.py#L922-L1350)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)

## Conclusion
The OTP/MFA implementation provides a robust, secure, and extensible verification pipeline. It combines time-based TOTP verification with stored OTP validation, supports multi-channel delivery with fallbacks, enforces rate limits and attempt tracking, and integrates with session management and audit logging. By following the documented flows and security practices, teams can maintain strong authentication while ensuring resilience and observability.

[No sources needed since this section summarizes without analyzing specific files]