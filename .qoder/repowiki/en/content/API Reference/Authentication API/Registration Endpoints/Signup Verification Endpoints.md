# Signup Verification Endpoints

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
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
This document provides comprehensive API documentation for the signup verification endpoints that complete a user registration flow using a 6-digit OTP code. It covers:

- GET/POST `/verify-signup` for OTP verification and account creation.
- POST `/verify-signup/resend` for resending OTP codes with JSON response support.
- POST `/verify-signup/keep-alive` for extending the pending registration TTL while the user is actively verifying.

It explains the verification workflow from OTP submission to account creation, including success/failure handling, remaining attempts tracking, session cleanup, rate limiting, and security considerations. Practical examples and mobile client integration patterns are included.

## Project Structure
The signup verification logic spans three primary files:

- `app/auth/routes.py`: Web routes for `/verify-signup`, `/verify-signup/resend`, and `/verify-signup/keep-alive`.
- `app/auth/pending_registration.py`: Core service functions for starting, resending, keeping alive, and verifying pending registrations.
- `app/auth/mobile_api.py`: Mobile-specific verification and resend endpoints that reuse the same core service.

```mermaid
graph TB
Client["Client (Browser or Mobile App)"] --> WebRoutes["Web Routes<br/>GET/POST /verify-signup<br/>POST /verify-signup/resend<br/>POST /verify-signup/keep-alive"]
WebRoutes --> PendingService["Pending Registration Service<br/>verify_pending_registration()<br/>restart_pending_registration()<br/>touch_pending_registration()"]
PendingService --> Store["OTP Store (Redis)<br/>store_get/set/delete/ttl"]
PendingService --> OTPService["OTP Service<br/>hash_otp(), verify_otp_hash()"]
PendingService --> DB["Database<br/>User, UserProfile, Roles"]
MobileAPI["Mobile API<br/>POST /auth/register/verify<br/>POST /auth/register/resend"] --> PendingService
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [mobile_api.py:481-544](file://app/auth/mobile_api.py#L481-L544)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [mobile_api.py:481-544](file://app/auth/mobile_api.py#L481-L544)

## Core Components
- `/verify-signup` (GET/POST): Renders the verification page on GET and verifies the submitted OTP on POST. On success, it creates the verified user and clears the pending session.
- `/verify-signup/resend` (POST): Resends a fresh OTP for the current pending registration token. Supports both HTML redirects and JSON responses.
- `/verify-signup/keep-alive` (POST): Extends the pending registration TTL while the user is actively typing or focusing the verification input.

Key service functions:
- `verify_pending_registration(token, otp, ip, user_agent)`: Validates OTP, enforces attempt limits, and atomically creates the user if valid.
- `restart_pending_registration(token, ip)`: Resends OTP for an existing pending registration.
- `touch_pending_registration(token)`: Extends TTL up to a hard ceiling.

Rate limiting:
- `/verify-signup` POST: 20 per hour.
- `/verify-signup/resend` POST: 5 per hour.
- `/verify-signup/keep-alive` POST: 60 per hour.

Security:
- OTP stored as hash; never exposed in payloads.
- Attempt cage destroys payload after too many failures.
- Rolling TTL with hard lifetime ceiling prevents indefinite sessions.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)

## Architecture Overview
The verification flow uses a pending registration stored in Redis until OTP verification succeeds. The web routes coordinate between the browser session, the pending registration service, and the database.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Routes as "Auth Routes"
participant Service as "Pending Registration Service"
participant Store as "OTP Store"
participant DB as "Database"
Browser->>Routes : GET /verify-signup
Routes->>Service : get_pending_registration(token)
Service-->>Routes : payload (safe fields)
Routes-->>Browser : render verification form
Browser->>Routes : POST /verify-signup {code}
Routes->>Service : verify_pending_registration(token, code, ip, ua)
Service->>Store : store_get(key)
Store-->>Service : payload
Service->>Service : validate OTP format and attempt cage
alt OTP valid
Service->>DB : create User + UserProfile + Role
DB-->>Service : user
Service->>Store : delete pending keys
Service-->>Routes : VerifyResult(success=True, user)
Routes-->>Browser : redirect to login
else OTP invalid/expired
Service-->>Routes : VerifyResult(success=False, code, remaining_attempts)
Routes-->>Browser : flash error or redirect
end
```

**Diagram sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

## Detailed Component Analysis

### GET/POST /verify-signup
- Purpose: Confirm the 6-digit code emailed during registration. The user record is created only here once the OTP proves the address is reachable.
- Behavior:
  - GET: Renders the verification template with email and expiration countdown. If no pending session exists, redirects to registration.
  - POST: Validates the submitted code via `verify_pending_registration`. Handles success, malformed code, expired session, and too many attempts. Cleans up session on success or failure when session is invalid.
- Rate limit: 20 per hour on POST.

```mermaid
flowchart TD
Start(["Request /verify-signup"]) --> Method{"Method?"}
Method --> |GET| CheckSession["Check pending_registration_token"]
CheckSession --> SessionOK{"Session valid?"}
SessionOK --> |No| RedirectReg["Redirect to register"]
SessionOK --> |Yes| RenderForm["Render verification form<br/>email, expires_in"]
Method --> |POST| ValidateCode["Validate code length/format"]
ValidateCode --> CallVerify["Call verify_pending_registration(token, code, ip, ua)"]
CallVerify --> Result{"Result.success?"}
Result --> |No| HandleError["Flash error<br/>remaining_attempts if available"]
HandleError --> MaybeRedirect{"Expired or too_many_attempts?"}
MaybeRedirect --> |Yes| ClearSession["Clear session tokens"]
ClearSession --> RedirectReg
MaybeRedirect --> |No| RenderForm
Result --> |Yes| CreateAccount["Account created<br/>session cleared"]
CreateAccount --> RedirectLogin["Redirect to login"]
```

**Diagram sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

**Section sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

### POST /verify-signup/resend
- Purpose: Send a fresh signup OTP for the current pending registration token. Supports silent resync on the client side.
- Behavior:
  - Detects JSON requests and returns structured JSON with success, message, code, retry_after, and optional debug_otp.
  - For HTML flows, flashes messages and redirects appropriately.
  - Uses `restart_pending_registration(token, ip)` internally.
- Rate limit: 5 per hour.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Auth Routes"
participant Service as "Pending Registration Service"
participant Store as "OTP Store"
participant Email as "Email Delivery"
Client->>Routes : POST /verify-signup/resend {token}
Routes->>Service : restart_pending_registration(token, ip)
Service->>Store : load payload by token
Store-->>Service : payload or None
alt Payload missing/expired
Service-->>Routes : PendingResult(success=False, code="expired")
Routes-->>Client : JSON {success : false, code : "expired"} or redirect
else Valid payload
Service->>Store : update payload with new OTP hash, reset attempts
Service->>Email : send_email_otp_checked(email, otp, purpose="signup_verification")
Email-->>Service : delivery result
Service-->>Routes : PendingResult(success=True, debug_otp?)
Routes-->>Client : JSON {success : true, message,...} or redirect
end
```

**Diagram sources**
- [routes.py:575-605](file://app/auth/routes.py#L575-L605)
- [pending_registration.py:405-417](file://app/auth/pending_registration.py#L405-L417)

**Section sources**
- [routes.py:575-605](file://app/auth/routes.py#L575-L605)
- [pending_registration.py:405-417](file://app/auth/pending_registration.py#L405-L417)

### POST /verify-signup/keep-alive
- Purpose: Extend the pending-registration TTL while the user is actively verifying. Called on focus/typing so engaged users are not timed out mid-entry, up to a hard lifetime ceiling.
- Behavior:
  - Requires a valid `pending_registration_token` in session.
  - Returns JSON with `success` and `expires_in`.
  - Uses `touch_pending_registration(token)` to extend TTL safely.
- Rate limit: 60 per hour.

```mermaid
flowchart TD
Start(["POST /verify-signup/keep-alive"]) --> HasToken{"Has pending_registration_token?"}
HasToken --> |No| Return400["Return {success:false, code:'no_session'}"]
HasToken --> |Yes| Touch["touch_pending_registration(token)"]
Touch --> Extended{"Extended?"}
Extended --> |Yes| ReturnOK["Return {success:true, expires_in:N}"]
Extended --> |No| ReturnFalse["Return {success:false, expires_in:0}"]
```

**Diagram sources**
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)

**Section sources**
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)
- [pending_registration.py:424-450](file://app/auth/pending_registration.py#L424-L450)

### Verification Workflow Details
- OTP validation:
  - Format check ensures exactly 6 digits.
  - Attempt cage increments attempts on failure and destroys payload at max attempts.
  - Successful OTP triggers atomic user creation with role and profile setup.
- Remaining attempts:
  - Returned in `VerifyResult.remaining_attempts` for malformed and invalid OTP cases.
- Session cleanup:
  - On success, `pending_registration_token` and `pending_registration_email` are removed from session.
  - On expired or too many attempts, session tokens are cleared and user redirected to registration.

```mermaid
classDiagram
class VerifyResult {
+bool success
+user
+string message
+string code
+int remaining_attempts
+bool already_existed
}
class PendingResult {
+bool success
+string token
+string message
+string code
+string suggestion
+int retry_after
+string email
+string debug_otp
}
class AuthRoutes {
+verify_signup()
+resend_signup_otp()
+signup_keep_alive()
}
class PendingRegistrationService {
+verify_pending_registration(token, otp, ip, user_agent) VerifyResult
+restart_pending_registration(token, ip) PendingResult
+touch_pending_registration(token) Tuple[bool,int]
}
AuthRoutes --> PendingRegistrationService : "uses"
PendingRegistrationService --> VerifyResult : "returns"
PendingRegistrationService --> PendingResult : "returns"
```

**Diagram sources**
- [pending_registration.py:91-116](file://app/auth/pending_registration.py#L91-L116)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)

**Section sources**
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)

### Practical Examples

- Verify OTP (web form POST):
  - Request: `POST /verify-signup` with form field `code=123456`.
  - Success: Redirects to login with success flash.
  - Failure: Renders verification form again with error flash and `remaining_attempts`.

- Resend OTP (JSON):
  - Request: `POST /verify-signup/resend` with header `Accept: application/json` or JSON body.
  - Response: `{ "success": true/false, "message": "...", "code": "...", "retry_after": N, "debug_otp": "..." }`.

- Keep-alive:
  - Request: `POST /verify-signup/keep-alive`.
  - Response: `{ "success": true/false, "expires_in": N }`.

- Mobile client integration:
  - Use `/auth/register/verify` and `/auth/register/resend` in `mobile_api.py` which call the same service functions.
  - Error mapping:
    - `expired` → 410
    - `too_many_attempts` → 429
    - `creation_failed` → 503
    - `creation_rejected` → 409

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [mobile_api.py:481-544](file://app/auth/mobile_api.py#L481-L544)

## Dependency Analysis
The endpoints depend on:

- Flask session for `pending_registration_token`.
- `pending_registration.py` service functions for OTP lifecycle management.
- `otp_store` for Redis-backed storage operations.
- `otp_service` for OTP hashing and verification.
- Database models for user creation and role assignment.

```mermaid
graph LR
Routes["Auth Routes"] --> Pending["pending_registration.py"]
Pending --> Store["otp_store (Redis)"]
Pending --> OTP["otp_service"]
Pending --> DB["User, UserProfile, Roles"]
Mobile["mobile_api.py"] --> Pending
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [mobile_api.py:481-544](file://app/auth/mobile_api.py#L481-L544)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [mobile_api.py:481-544](file://app/auth/mobile_api.py#L481-L544)

## Performance Considerations
- Rate limiting protects against abuse:
  - `/verify-signup` POST: 20 per hour.
  - `/verify-signup/resend` POST: 5 per hour.
  - `/verify-signup/keep-alive` POST: 60 per hour.
- Internal per-email and per-IP send limits are enforced in `pending_registration.py` to prevent OTP flooding.
- Rolling TTL with keep-alive reduces unnecessary re-sends while keeping sessions responsive.
- Atomic user creation avoids duplicate rows and handles concurrent verifications gracefully.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Expired session:
  - Symptom: `code="expired"` on verify or resend.
  - Action: Redirect user to registration to start a new flow.

- Too many failed attempts:
  - Symptom: `code="too_many_attempts"` with `remaining_attempts=0`.
  - Action: Destroyed payload requires user to request a new OTP and restart verification.

- Malformed OTP:
  - Symptom: `code="malformed"` with `remaining_attempts` provided.
  - Action: Prompt user to enter exactly 6 digits.

- Delivery failure:
  - Symptom: Resend returns `code="delivery_failed"` or similar.
  - Action: Inform user to check email provider settings and retry later.

- Rate limited:
  - Symptom: `retry_after` present in resend response.
  - Action: Respect `Retry-After` header and inform user to wait before retrying.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

## Conclusion
The signup verification endpoints provide a secure, rate-limited, and user-friendly flow for confirming email ownership via OTP. The design ensures that accounts are only created after successful OTP verification, with robust protections against brute force, session expiry, and excessive requests. Mobile clients can integrate seamlessly using the dedicated mobile API endpoints that reuse the same core service logic.

[No sources needed since this section summarizes without analyzing specific files]