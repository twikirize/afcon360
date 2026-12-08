# Signup Verification Flow

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [test_pending_registration_expiry.py](file://tests/auth/test_pending_registration_expiry.py)
- [test_mobile_registration_api.py](file://tests/auth/test_mobile_registration_api.py)
- [test_registration_phone_persistence.py](file://tests/test_registration_phone_persistence.py)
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
This document explains the signup verification flow that uses a pending registration system to hold account creation until OTP verification succeeds. It covers three endpoints:
- POST /verify-signup
- POST /verify-signup/resend
- POST /verify-signup/keep-alive

It documents the 6-digit code format, expiration handling, retry limits, request/response schemas, error handling for expired sessions, success flows that create verified accounts, and the keep-alive mechanism that extends verification TTL during active user engagement. Practical client-side patterns and automated testing strategies are included, along with security considerations such as session management, rate limiting, and preventing premature account creation.

## Project Structure
The signup verification feature spans two primary modules:
- HTTP routes under app/auth/routes.py define the public endpoints and orchestrate the flow.
- The pending registration service under app/auth/pending_registration.py implements OTP generation, storage, validation, attempt caging, rate limiting, and account creation on successful verification.

```mermaid
graph TB
Client["Client App"] --> Routes["Flask Auth Routes<br/>POST /verify-signup<br/>POST /verify-signup/resend<br/>POST /verify-signup/keep-alive"]
Routes --> Pending["Pending Registration Service<br/>start/restart/touch/verify"]
Pending --> Store["OTP Store (Redis-like)<br/>store_get/set/delete/ttl"]
Pending --> OTP["OTP Service<br/>generate/hash/verify/send"]
Pending --> DB["Database<br/>User creation on verify"]
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:185-402](file://app/auth/pending_registration.py#L185-L402)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:1-22](file://app/auth/pending_registration.py#L1-L22)

## Core Components
- Pending registration payload: Holds username, email, phone, password hash, OTP hash, timestamps, and metadata in Redis while no User row exists.
- OTP lifecycle: 6-digit codes generated, hashed, stored, and verified; attempts tracked and capped.
- Rate limiting: Per-email and per-IP counters prevent abuse across resend and start operations.
- Keep-alive: Rolling TTL extension while the user is actively verifying, bounded by a hard lifetime ceiling.
- Account creation: Only occurs after successful OTP verification; concurrent verifications converge safely.

Key behaviors:
- Code format: Exactly 6 digits.
- Expiration: Two-tier TTLs — rolling OTP TTL and a fixed hard deadline set at start.
- Retry limits: Attempt cage destroys payload after too many wrong codes; resend limited by per-email/IP windows.
- Success path: On valid OTP, the User record is created and marked verified; session tokens are cleared.

**Section sources**
- [pending_registration.py:51-57](file://app/auth/pending_registration.py#L51-L57)
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:309-402](file://app/auth/pending_registration.py#L309-L402)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

## Architecture Overview
The verification flow ensures that no account exists until OTP verification succeeds. The route layer validates inputs, enforces endpoint-level rate limits, and delegates business logic to the pending registration service.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant S as "Pending Registration Service"
participant O as "OTP Service"
participant ST as "OTP Store"
participant DB as "Database"
Note over C,R : POST /verify-signup
C->>R : {code} + session token
R->>S : verify_pending_registration(token, code, ip, ua)
S->>ST : store_get(pending key)
ST-->>S : payload or null
alt Expired or missing
S-->>R : VerifyResult{success=false, code="expired"}
R-->>C : Redirect to register
else Malformed code
S-->>R : VerifyResult{success=false, code="malformed", remaining_attempts}
R-->>C : Re-render verify page with message
else Wrong code
S->>ST : Increment attempts
alt Attempts exhausted
S->>ST : store_delete(key)
S-->>R : VerifyResult{success=false, code="too_many_attempts"}
R-->>C : Redirect to register
else
S-->>R : VerifyResult{success=false, code="invalid_code", remaining_attempts}
R-->>C : Re-render verify page
end
else Valid code
S->>DB : Create User (verified)
DB-->>S : User object
S-->>R : VerifyResult{success=true, user, already_existed}
R-->>C : Redirect to login with success flash
end
```

**Diagram sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

## Detailed Component Analysis

### Endpoint: POST /verify-signup
Purpose:
- Accept the 6-digit OTP from the user.
- Validate the pending registration session.
- Enforce malformed input checks, attempt caging, and expiration.
- On success, create the verified User and redirect to login.

Request schema:
- Form fields:
  - code: string, exactly 6 digits.
- Headers:
  - User-Agent: optional, logged for audit.
- Session:
  - pending_registration_token: opaque token issued at registration start.

Response behavior:
- Success:
  - Status: 302 redirect to login.
  - Flash messages indicate success or that the email was already verified.
- Failure:
  - Expired or too many attempts:
    - Status: 302 redirect to register.
    - Flash message warns about expiration or excessive attempts.
  - Malformed or invalid code:
    - Status: 200 re-render of verify page.
    - Includes remaining attempts count.

Error handling:
- Expired session: clears pending tokens and redirects to register.
- Too many attempts: destroys pending payload and redirects to register.
- Malformed code: returns remaining attempts without destroying payload.

Security:
- Endpoint-level limiter caps POST requests per hour.
- No credentials stored in session; only opaque token.
- Attempt cage prevents brute force by destroying payload after max attempts.

**Section sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

### Endpoint: POST /verify-signup/resend
Purpose:
- Resend a fresh OTP for an existing pending registration.
- Support JSON responses for client-side silent resync.

Request schema:
- Headers:
  - Accept: application/json or Content-Type: application/json to receive JSON.
- Session:
  - pending_registration_token: required.

Response schema (JSON):
- Fields:
  - success: boolean
  - message: string
  - code: string (e.g., "expired", "rate_limited_email", "rate_limited_ip")
  - retry_after: integer seconds when rate limited
  - debug_otp: string (dev-only fallback)

Status codes:
- 200 on success.
- 400 when session missing or payload expired.
- 429 when rate limited (client should honor retry_after).

Behavior:
- Validates token existence and payload freshness against hard deadline.
- Resets attempts to zero for the new code.
- Applies per-email and per-IP rate limits.
- Emits a new OTP via OTPService and updates TTL within hard ceiling.

Edge cases:
- Expired session: returns success=false with code="expired".
- Delivery failure: returns success=false with delivery-specific code/message.

**Section sources**
- [routes.py:575-605](file://app/auth/routes.py#L575-L605)
- [pending_registration.py:309-402](file://app/auth/pending_registration.py#L309-L402)

### Endpoint: POST /verify-signup/keep-alive
Purpose:
- Extend the pending-registration TTL while the user is actively verifying.
- Prevent timeouts mid-entry up to a hard lifetime ceiling.

Request schema:
- Session:
  - pending_registration_token: required.

Response schema (JSON):
- Fields:
  - success: boolean
  - expires_in: integer seconds left

Behavior:
- If token missing: returns success=false with code="no_session".
- Otherwise, extends expires_at within hard_expires_at and returns seconds_left.

Rate limiting:
- Endpoint-level limiter caps keep-alive calls per hour.

Use case:
- Client triggers keep-alive on focus/typing events to maintain an engaged session.

**Section sources**
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)

### Pending Registration Service
Responsibilities:
- Start: validate email, check uniqueness, enforce rate limits, generate OTP, store payload, send OTP.
- Resend: issue fresh OTP without extending hard deadline; reset attempts.
- Touch: extend rolling TTL within hard ceiling.
- Verify: validate 6-digit code, enforce attempt cage, create User atomically.

Data structures:
- PendingResult: outcome for start/resend with fields like success, token, message, code, retry_after, email, debug_otp.
- VerifyResult: outcome for verify with fields like success, user, message, code, remaining_attempts, already_existed.

Complexity and performance:
- All operations are Redis-backed for low-latency access.
- Attempt caging and rate limiting protect resources.
- Hard deadline prevents indefinite extension of registration capability.

Concurrency safety:
- Atomic creation tolerates duplicate verifications; parallel attempts converge on one account.

**Section sources**
- [pending_registration.py:91-116](file://app/auth/pending_registration.py#L91-L116)
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:309-402](file://app/auth/pending_registration.py#L309-L402)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

### Request/Response Schemas Summary
- POST /verify-signup
  - Request: form code (6 digits), session token.
  - Response: 302 redirect on success; 200 re-render on malformed/invalid; 302 redirect to register on expired/too_many_attempts.
- POST /verify-signup/resend
  - Request: session token; optional JSON accept header.
  - Response: JSON {success, message, code, retry_after, debug_otp}; status 200/400/429.
- POST /verify-signup/keep-alive
  - Request: session token.
  - Response: JSON {success, expires_in}; status 200/400.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)

## Dependency Analysis
The verification flow depends on:
- Flask auth routes for HTTP entry points and session handling.
- Pending registration service for OTP lifecycle and account creation gating.
- OTP store for Redis-backed persistence and TTL management.
- OTP service for generation, hashing, verification, and email delivery.
- Database for creating the verified User record upon success.

```mermaid
classDiagram
class AuthRoutes {
+verify_signup()
+resend_signup_otp()
+signup_keep_alive()
}
class PendingRegistrationService {
+start_pending_registration(...)
+restart_pending_registration(...)
+touch_pending_registration(...)
+verify_pending_registration(...)
}
class OTPStore {
+store_get()
+store_set()
+store_delete()
+store_ttl()
}
class OTPService {
+generate_otp(length)
+hash_otp(value)
+verify_otp_hash(otp, hash)
+send_email_otp_checked(...)
}
class Database {
+create_user(...)
}
AuthRoutes --> PendingRegistrationService : "delegates"
PendingRegistrationService --> OTPStore : "persists"
PendingRegistrationService --> OTPService : "uses"
PendingRegistrationService --> Database : "creates on verify"
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:185-402](file://app/auth/pending_registration.py#L185-L402)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)
- [pending_registration.py:473-521](file://app/auth/pending_registration.py#L473-L521)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:1-22](file://app/auth/pending_registration.py#L1-L22)

## Performance Considerations
- Use Redis-backed store for low-latency OTP and pending payload operations.
- Keep keep-alive calls lightweight; they only update TTL within hard ceiling.
- Avoid unnecessary database reads; uniqueness checks are pre-checks backed by constraints.
- Respect rate limits to reduce load from abusive clients.
- Log minimal sensitive data; avoid logging OTPs except in dev fallback.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Expired session:
  - Symptom: Redirect to register with warning.
  - Cause: Hard deadline reached or payload deleted due to expiration.
  - Resolution: Restart registration flow.
- Too many attempts:
  - Symptom: Redirect to register with danger message.
  - Cause: Attempt cage destroyed payload after max failed codes.
  - Resolution: Restart registration flow.
- Malformed code:
  - Symptom: Re-render verify page with message.
  - Cause: Code not exactly 6 digits.
  - Resolution: Ensure client sends 6-digit numeric code.
- Rate limited:
  - Symptom: Resend returns 429 with retry_after.
  - Cause: Per-email or per-IP limit exceeded.
  - Resolution: Honor retry_after and back off.

Testing strategies:
- Verify expiry behavior and index cleanup on resend.
- Confirm resend does not extend original hard expiry.
- Assert mobile API verify path invokes pending registration service with correct parameters.
- Ensure phone data persists correctly without marking phone verified during email verification.

**Section sources**
- [test_pending_registration_expiry.py:1-65](file://tests/auth/test_pending_registration_expiry.py#L1-L65)
- [test_mobile_registration_api.py:78-102](file://tests/auth/test_mobile_registration_api.py#L78-L102)
- [test_registration_phone_persistence.py:38-60](file://tests/test_registration_phone_persistence.py#L38-L60)

## Conclusion
The signup verification flow enforces strict controls to prevent premature account creation. OTP verification gates User creation, while attempt caging, dual rate limiting, and hard deadlines protect against abuse. The keep-alive mechanism improves UX by extending TTL during active engagement, bounded by a fixed ceiling. Clients should handle JSON responses for resend, respect retry_after, and ensure 6-digit code submission. Automated tests validate expiry, resend behavior, mobile API integration, and phone persistence correctness.

[No sources needed since this section summarizes without analyzing specific files]