# Email OTP Verification

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [email.py](file://app/auth/email.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [otp_store.py](file://app/auth/otp_store.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [test_phone_verification.py](file://tests/test_phone_verification.py)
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
This document provides comprehensive API documentation for the email OTP verification system centered on POST /verify-email. It explains the 6-digit numeric code format validation, rate limiting (10 per hour), and fresh user requirement. It also documents the end-to-end verification flow including code generation, delivery via email, validation process, and session updates. Request/response schemas are provided for both GET (form rendering) and POST (code submission). Error responses for invalid codes, expired codes, and rate limiting are described. Practical examples for automated testing and integration with notification systems are included, along with security considerations such as code reuse prevention, timing attack protection, and audit logging.

## Project Structure
The email OTP verification feature spans several modules:
- Route handlers for GET and POST on /verify-email
- Email OTP send and verify logic
- OTP service for secure generation, hashing, storage, and verification
- TTL-aware store abstraction backed by Redis or an in-memory fallback
- Single source of truth for email verification state
- Tests that exercise the phone verification path which reuses the same OTP mechanisms

```mermaid
graph TB
Client["Client"] --> Routes["Flask Auth Routes<br/>GET/POST /verify-email"]
Routes --> EmailMod["Email Module<br/>send_verification_email / verify_email_code"]
EmailMod --> OTPService["OTP Service<br/>generate_otp / store_otp / verify_otp"]
OTPService --> Store["TTL Store<br/>Redis or Memory Fallback"]
EmailMod --> EVS["EmailVerificationService<br/>mark_verified / is_verified"]
EmailMod --> Notify["Notification System<br/>EmailHandler"]
```

**Diagram sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:25-133](file://app/auth/email.py#L25-L133)
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:25-133](file://app/auth/email.py#L25-L133)
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

## Core Components
- Flask route handler for /verify-email:
  - GET renders a form to enter the 6-digit code.
  - POST validates the submitted code, calls verification logic, updates session, and redirects.
- Email module:
  - Generates and stores a hashed OTP for the user’s email.
  - Sends the OTP via the notification system.
  - Verifies the code and marks the user’s email as verified using the single source of truth service.
- OTP service:
  - Securely generates numeric OTPs.
  - Hashes OTPs before storage.
  - Stores hashed OTPs with purpose and TTL.
  - Verifies OTPs atomically to prevent reuse.
- TTL store:
  - Provides atomic operations (set/get/delete/increment/ttl/compare-and-delete).
  - Backed by Redis when available; falls back to thread-safe memory store.
- Email verification service:
  - Canonical state management for email verification.
  - Ensures consistent fields and emits audit logs on changes.

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:25-133](file://app/auth/email.py#L25-L133)
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

## Architecture Overview
The /verify-email endpoint orchestrates OTP-based email verification for authenticated users. The GET method renders a form; the POST method validates the 6-digit code, verifies it against stored hashes, and upon success marks the email as verified and updates the session. Rate limiting protects against abuse, and a fresh-user requirement ensures sensitive flows are protected from session fixation.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes<br/>/verify-email"
participant E as "Email Module"
participant O as "OTP Service"
participant S as "TTL Store"
participant N as "Notification System"
participant V as "EmailVerificationService"
C->>R : GET /verify-email
R-->>C : Render form (auth/verify_email.html)
C->>R : POST /verify-email {code}
R->>E : verify_email_code(user_id, code)
E->>O : verify_otp(identifier=email, otp=code, purpose="email_verification")
O->>S : get hash for key "otp : {email} : email_verification"
S-->>O : stored_hash or None
O->>O : compare hashes (constant-time)
O->>S : compare_and_delete(key, stored_hash)
S-->>O : consumed?
O-->>E : (success, message)
alt success
E->>V : mark_verified(user)
V-->>E : changed?
E-->>R : (True, "Email verified successfully")
R->>R : session["email_verified"] = True
R-->>C : Redirect (referrer or index)
else failure
E-->>R : (False, reason)
R-->>C : Flash error and redirect
end
```

**Diagram sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:83-133](file://app/auth/email.py#L83-L133)
- [otp_service.py:142-177](file://app/auth/otp_service.py#L142-L177)
- [otp_store.py:284-315](file://app/auth/otp_store.py#L284-L315)
- [email_verification_service.py:50-92](file://app/auth/email_verification_service.py#L50-L92)

## Detailed Component Analysis

### Endpoint: GET /verify-email
- Purpose: Render the email OTP entry form for authenticated users.
- Authentication: Requires login.
- Fresh user requirement: Enforced by decorator to mitigate session fixation risks.
- Behavior:
  - Resolves current user and email.
  - If redirected due to unverified email, automatically sends a new verification email and flashes info.
  - Renders template with email context.

Request
- Method: GET
- Headers: Cookie (session), Authorization if applicable
- Body: None

Response
- Status: 200
- Content-Type: text/html
- Body: HTML form for entering the 6-digit code

Security
- @login_required
- @require_fresh_user

Rate Limiting
- Not applied to GET beyond general application limits

**Section sources**
- [routes.py:652-679](file://app/auth/routes.py#L652-L679)

### Endpoint: POST /verify-email
- Purpose: Validate the submitted 6-digit OTP and update verification status.
- Authentication: Requires login.
- Fresh user requirement: Enforced by decorator.
- Validation:
  - Code must be exactly 6 digits.
- Rate Limiting:
  - 10 requests per hour per client (decorator).
- Flow:
  - Validates code format.
  - Calls verify_email_code to check OTP against stored hash.
  - On success:
    - Marks email verified via EmailVerificationService.
    - Updates session["email_verified"] = True.
    - Optionally resumes phone verification step if present in session.
  - On failure:
    - Flashes error message and redirects.

Request
- Method: POST
- Headers: Cookie (session), CSRF token if required by form
- Form Fields:
  - code: string, exactly 6 digits

Response
- Success:
  - Status: 302
  - Location: referrer or index
  - Session: email_verified = True
- Failure:
  - Status: 302
  - Flash: error message
  - Session: unchanged

Error Responses
- Invalid code:
  - Message: "Please enter a valid 6-digit code."
  - Action: Flash and redirect
- Expired or not found OTP:
  - Message: "OTP not found or expired"
  - Action: Flash and redirect
- Already used OTP:
  - Message: "OTP has already been used or replaced"
  - Action: Flash and redirect
- Rate limited:
  - HTTP 429 (Flask-Limiter default)
  - Retry-After header may be set by limiter

Session Updates
- On success: session["email_verified"] = True
- Optional resume: if session contains post_email_verification_redirect, redirect there after success

**Section sources**
- [routes.py:681-702](file://app/auth/routes.py#L681-L702)

### OTP Generation and Delivery
- Generation:
  - 6-digit numeric OTP generated securely using secrets.
- Storage:
  - OTP is hashed with HMAC-SHA256 keyed by application secret (pepper).
  - Stored under key "otp:{identifier}:{purpose}" with TTL.
- Delivery:
  - Notification system constructs a high-priority email with subject and body containing the OTP and optional verification link.
  - Retries transient failures with exponential backoff.
  - Permanent failures fail fast without retries.
  - Development fallback logs OTP when mail server is unavailable.

Delivery Result
- success: boolean
- message: human-readable message
- code: "sent", "dev_fallback", "undeliverable", "delivery_failed"
- dev_fallback: boolean (development mode only)

**Section sources**
- [otp_service.py:34-54](file://app/auth/otp_service.py#L34-L54)
- [otp_service.py:77-107](file://app/auth/otp_service.py#L77-L107)
- [otp_service.py:110-140](file://app/auth/otp_service.py#L110-L140)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

### OTP Verification Logic
- Identifier:
  - For email verification, identifier is the user’s email address.
- Purpose:
  - "email_verification"
- Verification:
  - Retrieve stored hash.
  - Constant-time comparison.
  - Atomic consume via compare_and_delete to prevent reuse.
- Outcome:
  - Success: returns True and consumes the OTP.
  - Failure: returns False with descriptive message.

Complexity
- Time: O(1) for cache lookup and constant-time comparison.
- Space: O(1) per OTP record.

**Section sources**
- [email.py:83-133](file://app/auth/email.py#L83-L133)
- [otp_service.py:142-177](file://app/auth/otp_service.py#L142-L177)

### Email Verification State Management
- Source of Truth:
  - email_verified_at timestamp is canonical.
- Mark Verified:
  - Sets email_verified_at, email_verified, and is_verified atomically.
  - Emits audit log via AuditService.
- Idempotency:
  - Already verified returns False (no change).

Audit Logging
- Operation: email_verified
- Old/New Values: timestamps recorded
- Changed By: user.id

**Section sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

### Rate Limiting Details
- Endpoint: /verify-email
- Policy: 10 per hour
- Enforcement: Flask-Limiter decorator
- Impact: Excess requests receive HTTP 429

Additional Limits
- Resend verification endpoint: 5 per hour
- Signup verification endpoints have their own limits

**Section sources**
- [routes.py:652-656](file://app/auth/routes.py#L652-L656)
- [routes.py:779-800](file://app/auth/routes.py#L779-L800)

### Automated Testing Approaches
- Unit tests can mock OTPService methods to control OTP generation, storage, and delivery outcomes.
- Integration tests can assert:
  - GET renders the form.
  - POST with invalid code shows error flash.
  - POST with valid code updates session and redirects.
  - Rate limiting triggers 429 on excessive requests.
- Example patterns:
  - Mock generate_otp to return deterministic values.
  - Mock store_otp to simulate successful storage.
  - Mock send_email_otp_checked to simulate delivery success/failure.
  - Assert session flags and redirect targets.

Practical Examples
- Verify failed email delivery invalidates stored OTP.
- Verify successful code submission resumes phone verification gate when requested.

**Section sources**
- [test_phone_verification.py:108-165](file://tests/test_phone_verification.py#L108-L165)
- [test_phone_verification.py:446-467](file://tests/test_phone_verification.py#L446-L467)

### Integration with Notification Systems
- EmailHandler delivers notifications with OTP and optional verification link.
- Context includes OTP, verification_link, expires_in_minutes, and purpose.
- Priority is set to high for verification emails.
- Dev fallback logs OTP when SMTP is unavailable in non-production.

Operational Notes
- Transient failures are retried with exponential backoff.
- Permanent failures short-circuit retries and surface actionable messages.
- Delivery failure spikes trigger critical alerts for ops.

**Section sources**
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

### Security Considerations
- Code Reuse Prevention:
  - Atomic consume via compare_and_delete ensures OTP cannot be reused.
- Timing Attack Protection:
  - Constant-time comparison using hmac.compare_digest.
- Fresh User Requirement:
  - require_fresh_user decorator prevents session fixation across authentication transitions.
- Audit Logging:
  - Email verification changes emit structured audit records.
- Secret Management:
  - OTP hashes keyed by application secret (pepper) to prevent offline brute force.

**Section sources**
- [otp_service.py:77-107](file://app/auth/otp_service.py#L77-L107)
- [email_verification_service.py:50-92](file://app/auth/email_verification_service.py#L50-L92)
- [routes.py:652-656](file://app/auth/routes.py#L652-L656)

## Dependency Analysis
The following diagram maps dependencies between core components involved in email OTP verification.

```mermaid
graph LR
Routes["Auth Routes<br/>/verify-email"] --> EmailMod["Email Module"]
EmailMod --> OTPService["OTP Service"]
OTPService --> Store["TTL Store"]
EmailMod --> EVS["EmailVerificationService"]
EmailMod --> Notify["Notification System"]
```

**Diagram sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:25-133](file://app/auth/email.py#L25-L133)
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email.py:25-133](file://app/auth/email.py#L25-L133)
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

## Performance Considerations
- Cache-backed OTP storage ensures O(1) lookups and atomic consumption.
- Redis preferred for shared state across processes; memory fallback available for local development.
- Exponential backoff for transient email delivery failures reduces load on providers.
- Rate limiting protects backend resources and mitigates abuse.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common Issues and Resolutions
- Invalid code:
  - Ensure code is exactly 6 digits.
  - Check form validation and client-side constraints.
- Expired code:
  - OTP TTL may have elapsed; request a new code.
  - Confirm resend endpoint respects its own rate limit.
- Delivery failures:
  - Check SMTP configuration and provider quotas.
  - Review critical alerts for delivery failure spikes.
- Rate limiting:
  - Respect Retry-After header and reduce request frequency.
- Session issues:
  - Ensure session cookie is present and valid.
  - Verify fresh user requirement is satisfied.

Operational Checks
- Inspect logs for OTP delivery errors and dev fallback messages.
- Validate Redis availability for production OTP storage.
- Monitor audit logs for email verification changes.

**Section sources**
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [email.py:25-133](file://app/auth/email.py#L25-L133)

## Conclusion
The /verify-email endpoint implements a robust, secure, and auditable email OTP verification flow. It enforces strict input validation, rate limiting, and fresh user requirements while leveraging hashed OTP storage and atomic consumption to prevent reuse. The single source of truth for email verification state ensures consistency across the application. With clear error handling, operational logging, and practical testing strategies, the system integrates cleanly with notification services and supports reliable production deployments.