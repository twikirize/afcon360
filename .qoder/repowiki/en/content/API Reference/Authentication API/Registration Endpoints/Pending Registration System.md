# Pending Registration System

<cite>
**Referenced Files in This Document**
- [pending_registration.py](file://app/auth/pending_registration.py)
- [otp_store.py](file://app/auth/otp_store.py)
- [routes.py](file://app/auth/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [test_pending_registration_expiry.py](file://tests/auth/test_pending_registration_expiry.py)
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
This document explains the pending registration system that proves an email inbox before creating a user account. It focuses on token creation, storage, expiration handling, cleanup, and security controls such as IP tracking, user agent logging, and rate limiting. It also documents the lifecycle from start to verification, including resend, keep-alive TTL extension, and retrieval helpers used by both web and mobile endpoints.

## Project Structure
The pending registration feature is implemented primarily under the authentication module and integrates with OTP storage, routes, and mobile API entry points.

```mermaid
graph TB
subgraph "Auth Module"
PR["pending_registration.py"]
OS["otp_store.py"]
RT["auth/routes.py"]
MA["auth/mobile_api.py"]
end
subgraph "External Services"
REDIS["Redis / Memory Fallback"]
EMAIL["Email Delivery"]
DB[("User Database")]
end
RT --> PR
MA --> PR
PR --> OS
OS --> REDIS
PR --> EMAIL
PR --> DB
```

**Diagram sources**
- [pending_registration.py:1-800](file://app/auth/pending_registration.py#L1-L800)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [routes.py:350-650](file://app/auth/routes.py#L350-L650)
- [mobile_api.py:400-599](file://app/auth/mobile_api.py#L400-L599)

**Section sources**
- [pending_registration.py:1-800](file://app/auth/pending_registration.py#L1-L800)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [routes.py:350-650](file://app/auth/routes.py#L350-L650)
- [mobile_api.py:400-599](file://app/auth/mobile_api.py#L400-L599)

## Core Components
- Token generation and payload construction occur during start_pending_registration. The function validates input, enforces rate limits, hashes the password, stores the pending payload in Redis under a random token, indexes it by normalized email, and sends a 6-digit OTP. No database row is created at this stage.
- Storage uses otp_store, which provides atomic operations over Redis with a thread-safe in-memory fallback for local development or tests.
- Expiration and cleanup are handled through TTLs, hard deadlines, attempt caging, and index deletion.
- Resend restarts OTP delivery without extending the hard deadline.
- Keep-alive extends the rolling TTL while the user is actively verifying, bounded by the hard ceiling.
- Retrieval helpers expose safe payloads without secrets.

**Section sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_store.py:164-274](file://app/auth/otp_store.py#L164-L274)

## Architecture Overview
The flow begins at either the web registration route or the mobile registration endpoint. Both call into the pending registration service, which returns an opaque token. The client then verifies the OTP via the appropriate endpoint. On success, the user record is created atomically and the pending state is cleaned up.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Web as "Web Routes"
participant Mobile as "Mobile API"
participant Service as "Pending Registration Service"
participant Store as "OTP Store (Redis/Memory)"
participant Email as "Email Delivery"
participant DB as "User Database"
Client->>Web : POST /register
Web->>Service : start_pending_registration(...)
Service->>Store : store_set(token, payload, ttl)
Service->>Store : store_set(email_index, token, ttl)
Service->>Email : send_email_otp_checked(...)
Email-->>Service : delivery result
Service-->>Web : PendingResult(token, message)
Web-->>Client : redirect to verify page
Client->>Mobile : POST /auth/register
Mobile->>Service : start_pending_registration(...)
Service-->>Mobile : PendingResult(token, message)
Mobile-->>Client : {registration_token, expires_in}
Client->>Web : POST /verify-signup
Web->>Service : verify_pending_registration(token, code, ip, ua)
Service->>Store : store_get(token)
Service->>DB : create User + UserProfile
Service->>Store : delete(token), delete(email_index)
Service-->>Web : VerifyResult(user)
Web-->>Client : login redirect
Client->>Mobile : POST /auth/register/verify
Mobile->>Service : verify_pending_registration(token, code, ip, ua)
Service-->>Mobile : VerifyResult(user)
Mobile-->>Client : {success, already_existed}
Client->>Web : POST /verify-signup/resend
Web->>Service : restart_pending_registration(token, ip)
Service->>Store : store_get(token)
Service->>Store : store_set(token, updated_payload, ttl)
Service->>Email : send_email_otp_checked(...)
Service-->>Web : PendingResult(token, message)
Client->>Web : POST /verify-signup/keep-alive
Web->>Service : touch_pending_registration(token)
Service->>Store : store_set(token, payload, new_ttl)
Service-->>Web : {extended, seconds_left}
```

**Diagram sources**
- [routes.py:361-445](file://app/auth/routes.py#L361-L445)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [mobile_api.py:400-544](file://app/auth/mobile_api.py#L400-L544)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:309-417](file://app/auth/pending_registration.py#L309-L417)
- [pending_registration.py:424-461](file://app/auth/pending_registration.py#L424-L461)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

## Detailed Component Analysis

### start_pending_registration
Responsibilities:
- Validate email syntax, role constraints, disposable domains, and MX records.
- Pre-check uniqueness against existing users.
- Enforce dual rate limiting per normalized email hash and per client IP.
- Generate a secure URL-safe token and a 6-digit OTP; hash the OTP.
- Hash the password and build a payload containing username, email, phone, full name, timestamps, IP, user agent, and extra metadata.
- Persist the payload under a token key and index by normalized email.
- Send the OTP via email delivery; if delivery fails, delete the payload and return a failure result.
- Return a PendingResult carrying the token and optional debug OTP when dev fallback is active.

Security notes:
- Password is hashed before storage; plaintext never enters Redis.
- IP and user agent are recorded for auditability.
- Rate limiting protects both email and IP channels.

Expiration and TTL:
- TTL comes from configuration with a default of 600 seconds.
- Hard lifetime caps extensions at a configurable maximum.

Storage details:
- Uses otp_store.store_set for atomic writes with TTL.
- Maintains an email index mapping normalized email hash to token.

Error handling:
- Returns structured results for validation failures, uniqueness conflicts, rate limits, store failures, and delivery failures.

**Section sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_store.py:164-183](file://app/auth/otp_store.py#L164-L183)

### Token Generation and Storage Mechanisms
Token generation:
- A cryptographically secure URL-safe token is generated using secrets.token_urlsafe(32).

Storage mechanisms:
- Payload stored under key "pending_signup:{token}" with TTL.
- Email index stored under key "pending_signup_email:{sha256(normalized_email)}" pointing to the token.
- Rate limit counters stored under "rate:signup:email:{email_hash}" and "rate:signup:ip:{ip}".

TTL behavior:
- TTL is applied at write time.
- Rolling TTL can be extended via touch_pending_registration up to the hard ceiling.

Fallback behavior:
- If Redis is unavailable and required by configuration, writes fail closed.
- Otherwise, a thread-safe in-memory store is used for local development and tests.

**Section sources**
- [pending_registration.py:238-278](file://app/auth/pending_registration.py#L238-L278)
- [otp_store.py:164-274](file://app/auth/otp_store.py#L164-L274)

### Restarting Pending Registration (Resend OTP)
Behavior:
- Validates the token exists and is not past its hard deadline.
- Computes a fresh TTL capped by the original hard deadline.
- Resets attempts to zero and regenerates the OTP hash.
- Applies rate limiting again.
- Persists the updated payload and resends the OTP.
- Returns a PendingResult indicating success or specific error codes.

Cleanup:
- Deletes the token and email index when expired.

Rate limiting:
- Per-email and per-IP checks apply to resends as well.

**Section sources**
- [pending_registration.py:309-417](file://app/auth/pending_registration.py#L309-L417)
- [routes.py:575-605](file://app/auth/routes.py#L575-L605)
- [mobile_api.py:520-544](file://app/auth/mobile_api.py#L520-L544)

### Touching Pending Registration (Extend TTL)
Purpose:
- Extend the pending registration while the user is actively verifying.

Logic:
- Reads the payload and computes the remaining hard deadline.
- Adds a configured keepalive extension, clamped to the hard ceiling.
- Updates the payload’s expires_at and sets a new TTL.
- Returns whether the extension succeeded and how many seconds remain.

Edge cases:
- Returns False and current TTL when the payload is missing or past the hard deadline.

**Section sources**
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)

### Getting Pending Registration Data
Purpose:
- Retrieve non-secret fields for UI display and client-side decisions.

Safety:
- Removes password_hash and otp_hash from the returned payload.

Usage:
- Used by the verification page to show the target email and expiry countdown.

**Section sources**
- [pending_registration.py:453-461](file://app/auth/pending_registration.py#L453-L461)
- [routes.py:511-534](file://app/auth/routes.py#L511-L534)

### Verification and Account Creation
Verification steps:
- Retrieves the payload and validates the OTP format.
- Enforces an attempt cage; after too many failed attempts, deletes the payload.
- On success, creates the User and UserProfile atomically.
- Handles concurrent verifications gracefully by catching IntegrityError and resolving to the existing row.
- Emits audit events and sends signup notifications; failures here do not roll back the successful registration.

Cleanup:
- Deletes the token and email index after successful verification.

Status mapping:
- Web routes map codes like "expired" and "too_many_attempts" to redirects and flash messages.
- Mobile API maps codes to HTTP status codes such as 410, 429, 503, and 409.

**Section sources**
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [pending_registration.py:569-712](file://app/auth/pending_registration.py#L569-L712)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [mobile_api.py:481-517](file://app/auth/mobile_api.py#L481-L517)

### Security Measures
- IP tracking: IP address is captured during start and verification flows and persisted in the payload for auditability.
- User agent logging: Captured and stored alongside the payload and emitted in audit events.
- Rate limiting: Dual enforcement per normalized email hash and per client IP with configurable windows and limits.
- Attempt cage: Limits wrong OTP attempts and destroys the payload upon reaching the threshold.
- Hard lifetime ceiling: Prevents indefinite extension of the registration capability across resends and keep-alives.
- Secret handling: Password and OTP are hashed before storage; only tokens and safe fields are exposed.

**Section sources**
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

### Endpoints and Integration Patterns
Web endpoints:
- POST /register: Starts pending registration when email verification is required; stores token in session and redirects to verification.
- GET/POST /verify-signup: Renders verification form and processes OTP submission; handles errors and redirects.
- POST /verify-signup/resend: Resends OTP for the session token; supports JSON responses.
- POST /verify-signup/keep-alive: Extends TTL while the user is active.

Mobile endpoints:
- POST /auth/register: Starts pending registration for native clients; returns registration_token and expires_in.
- POST /auth/register/verify: Verifies OTP and returns success or mapped error codes.
- POST /auth/register/resend: Resends OTP for the provided token.

Integration patterns:
- Web routes use session-based tokens; mobile APIs pass tokens explicitly in JSON payloads.
- Both paths converge on the same service functions for consistency.

**Section sources**
- [routes.py:361-445](file://app/auth/routes.py#L361-L445)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [mobile_api.py:400-544](file://app/auth/mobile_api.py#L400-L544)

### Lifecycle Flowchart
```mermaid
flowchart TD
Start(["Start Registration"]) --> Validate["Validate Email and Uniqueness"]
Validate --> RateCheck{"Rate Limited?"}
RateCheck --> |Yes| ReturnLimit["Return Rate Limit Result"]
RateCheck --> |No| BuildPayload["Build Payload and Hash Password"]
BuildPayload --> StoreToken["Store Token and Email Index"]
StoreToken --> SendOTP["Send OTP via Email"]
SendOTP --> DeliveryOK{"Delivery Success?"}
DeliveryOK --> |No| CleanupFailed["Delete Token and Return Failure"]
DeliveryOK --> |Yes| Ready(["Pending Registration Ready"])
Ready --> Verify{"Verify OTP"}
Verify --> |Invalid| Attempts{"Attempts Left?"}
Attempts --> |Yes| UpdateAttempts["Increment Attempts and Retry"]
Attempts --> |No| Destroy["Destroy Payload"]
Verify --> |Valid| CreateAccount["Create User and Profile"]
CreateAccount --> CleanupSuccess["Delete Token and Index"]
CleanupSuccess --> Done(["Account Created"])
```

**Diagram sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:309-417](file://app/auth/pending_registration.py#L309-L417)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

## Dependency Analysis
The pending registration service depends on:
- OTP store for atomic key/value operations with TTL semantics.
- Email validation and delivery services for inbox proof and OTP transport.
- Identity models for pre-checks and final account creation.
- Audit and notification services for post-commit side effects.

```mermaid
graph LR
PR["pending_registration.py"] --> OS["otp_store.py"]
PR --> EV["email_validation.py"]
PR --> OD["otp_service.py"]
PR --> UM["identity.models.user"]
PR --> AUD["audit services"]
PR --> NOTIF["notification services"]
OS --> REDIS["Redis / Memory"]
```

**Diagram sources**
- [pending_registration.py:1-800](file://app/auth/pending_registration.py#L1-L800)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)

**Section sources**
- [pending_registration.py:1-800](file://app/auth/pending_registration.py#L1-L800)
- [otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)

## Performance Considerations
- Use Redis for shared state across processes; the memory fallback is intended for local development and tests.
- Avoid unnecessary reads by caching the token in the client session or memory for short-lived flows.
- Keep TTLs reasonable; rolling extensions should respect the hard ceiling to prevent unbounded growth.
- Ensure email delivery failures trigger immediate cleanup to avoid orphaned tokens.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Expired token on resend: The system deletes the token and email index when the hard deadline passes. Clients should prompt the user to start registration again.
- Rate limited: Both email and IP channels enforce limits. Respect the retry_after value and back off accordingly.
- Delivery failure: The payload is deleted when email delivery fails; clients should surface a friendly error and allow retries after a delay.
- Too many attempts: The payload is destroyed after exceeding the attempt threshold; require a fresh registration.
- Concurrent verification: IntegrityError is caught and resolved to the existing user; clients should treat this as success.

Evidence from tests:
- Resend rejects expired registrations and removes both the token and email index.
- Resend does not extend the original hard deadline and resets attempts.

**Section sources**
- [test_pending_registration_expiry.py:1-65](file://tests/auth/test_pending_registration_expiry.py#L1-L65)
- [pending_registration.py:309-417](file://app/auth/pending_registration.py#L309-L417)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

## Conclusion
The pending registration system provides a secure, rate-limited, and TTL-managed workflow for proving an email inbox before creating an account. Tokens are generated securely, stored with strict TTLs, and indexed for efficient lookup. Resend and keep-alive operations preserve security boundaries by respecting hard deadlines and attempt caging. Integration points for web and mobile clients ensure consistent behavior across platforms. Proper error handling and cleanup guarantee that no sensitive data persists beyond its intended lifetime.

[No sources needed since this section summarizes without analyzing specific files]