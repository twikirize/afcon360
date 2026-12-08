# Phone OTP Verification

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [config_model.py](file://app/auth/config_model.py)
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
This document describes the phone number OTP verification flow exposed by `POST /verify-phone`. It explains:
- The 6-digit numeric code validation rules.
- Rate limiting and authentication requirements.
- Dual delivery mechanism supporting SMS or email fallback based on `AuthConfiguration`.
- Request/response behavior, error handling for invalid/expired codes, and success callbacks.
- Integration with `PhoneVerificationService` and configuration options for transport selection.
- Testing guidance for SMS versus email scenarios and edge cases such as missing phone numbers.
- Security considerations including transport selection logic and interim verification status handling.

## Project Structure
The phone verification feature spans the authentication routes, a dedicated orchestration service, shared OTP storage and delivery utilities, and owner-managed configuration.

```mermaid
graph TB
Client["Client App"]
Routes["auth.verify_phone<br/>Flask route"]
Service["PhoneVerificationService"]
Config["AuthConfiguration"]
OTP["OTPService"]
Email["Email Delivery"]
SMS["SMS Provider"]
DB["User + Profile Records"]
Client --> Routes
Routes --> Service
Service --> Config
Service --> OTP
OTP --> Email
Service --> SMS
Service --> DB
```

**Diagram sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [otp_service.py:109-176](file://app/auth/otp_service.py#L109-L176)
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)

**Section sources**
- [routes.py:708-878](file://app/auth/routes.py#L708-L878)
- [phone_verification.py:1-238](file://app/auth/phone_verification.py#L1-L238)
- [otp_service.py:109-176](file://app/auth/otp_service.py#L109-L176)
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)

## Core Components
- `auth.verify_phone` route handles GET rendering and POST verification.
- `PhoneVerificationService.request_code` generates and delivers OTPs through the selected transport.
- `PhoneVerificationService.verify_code` validates the submitted code and updates both user and profile verification flags.
- `OTPService` provides secure generation, hashed storage, verification, and email delivery with retries and dev fallback.
- `AuthConfiguration` exposes the owner-selected phone verification transport and SMS provider resolution.

Key responsibilities:
- Route-level input validation, rate limiting, and session state management.
- Service-level transport selection, persistence, and delivery coordination.
- OTP lifecycle security via hashing, TTL, purpose scoping, and atomic consumption.
- Configuration-driven transport selection with global SMS kill switch enforcement.

**Section sources**
- [routes.py:708-878](file://app/auth/routes.py#L708-L878)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [otp_service.py:109-176](file://app/auth/otp_service.py#L109-L176)
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)

## Architecture Overview
The endpoint enforces authentication, validates the 6-digit code, delegates to `PhoneVerificationService`, and updates identity layers only after successful OTP verification. Transport selection is governed by `AuthConfiguration`, which respects the global SMS master switch.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "auth.verify_phone"
participant S as "PhoneVerificationService"
participant A as "AuthConfiguration"
participant O as "OTPService"
participant E as "Email Delivery"
participant M as "SMS Provider"
participant D as "Database"
C->>R : POST /verify-phone {code}
R->>R : Validate 6-digit numeric code
R->>S : verify_code(user, profile, code)
S->>O : verify_otp(identifier=email, otp=code, purpose="phone_verification")
O-->>S : (success, message)
alt Success
S->>D : Set user.phone_verified, user.phone_verified_at, profile.phone_verified
S-->>R : True, message
R->>R : Update session["phone_verified"]
R-->>C : 302 redirect to account overview
else Failure
S-->>R : False, message
R-->>C : Flash error and redirect back
end
```

**Diagram sources**
- [routes.py:747-777](file://app/auth/routes.py#L747-L777)
- [phone_verification.py:210-238](file://app/auth/phone_verification.py#L210-L238)
- [otp_service.py:142-176](file://app/auth/otp_service.py#L142-L176)

## Detailed Component Analysis

### Endpoint: POST /verify-phone
- Authentication: Requires login via `@login_required`.
- Rate limiting: Enforced at 10 requests per hour via `@limiter.limit("10 per hour")`.
- Freshness guard: Uses `@require_fresh_user`.
- Input validation: Accepts form field `code`; must be exactly 6 digits; otherwise flashes an error and redirects.
- Success behavior: On success, sets `session["phone_verified"] = True`, clears `phone_verification_code_sent`, and redirects to the account overview.
- Error behavior: Flashes “Invalid or expired verification code” with the underlying message and redirects back.

Request schema:
- Content-Type: `application/x-www-form-urlencoded`
- Body fields:
  - `code`: string, required, exactly 6 digits, numeric only.

Response behavior:
- HTTP 302 redirect to account overview on success.
- HTTP 302 redirect back to referrer or index on failure with flash messages.

Security notes:
- OTP verification uses hashed storage and purpose-scoped keys to prevent cross-flow reuse.
- Interim verification status is stored in the session while canonical name collection remains in profile/KYC flows.

**Section sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [otp_service.py:142-176](file://app/auth/otp_service.py#L142-L176)

### Code Generation and Delivery: POST /send-phone-verification
- Authentication: Requires login.
- Rate limiting: 5 requests per hour.
- Behavior:
  - Resolves phone number from form or profile/user record.
  - Validates presence of email address.
  - Calls `PhoneVerificationService.request_code`.
  - Sets `session["phone_verification_code_sent"]` on success.
  - Displays transport-specific flash messages and optional development debug OTP.

Request schema:
- Content-Type: `application/x-www-form-urlencoded`
- Body fields:
  - `phone_number`: string, optional; if missing, falls back to profile or user phone.

Response behavior:
- HTTP 302 redirect back to referrer or `/verify-phone`.
- Flash messages indicate success or failure.

Edge case handling:
- Missing phone number: Falls back to profile/user phone; if still missing, flashes an error and redirects.
- Missing email: Flashes an error and redirects.

**Section sources**
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)

### PhoneVerificationService
Responsibilities:
- Validate prerequisites: phone number present, email present, email verified.
- Persist phone changes to profile and user when provided value differs.
- Generate a 6-digit OTP and store it hashed under purpose `phone_verification`.
- Select transport using `AuthConfiguration.get_phone_verification_transport()`.
- Deliver via SMS provider or email; invalidate stored OTP on delivery failure.
- Verify code and update both user and profile verification flags atomically.

Transport selection:
- If configured transport is `sms` and global SMS delivery is enabled, use SMS provider resolved by country prefix.
- Otherwise, deliver via email using `OTPService.send_email_otp_checked`.

Error handling:
- Missing phone/email returns structured failures.
- Storage failure returns structured failure.
- Delivery failure invalidates stored OTP and returns structured failure.
- Database commit failure rolls back and returns structured failure.

Success callback:
- Updates `user.phone_verified`, `user.phone_verified_at`, and `profile.phone_verified`.
- Returns `(True, message)` to the route for session update and redirect.

```mermaid
flowchart TD
Start(["request_code"]) --> CheckPhone["Validate phone_number"]
CheckPhone --> |Missing| FailPhone["Return missing_phone"]
CheckPhone --> CheckEmail["Validate email"]
CheckEmail --> |Missing| FailEmail["Return missing_email"]
CheckEmail --> CheckVerified["Check email_verified or is_verified"]
CheckVerified --> |Not verified| FailNotVerified["Return email_not_verified"]
CheckVerified --> Persist["Persist phone changes if needed"]
Persist --> GenOTP["Generate 6-digit OTP"]
GenOTP --> Store["Store hashed OTP with purpose 'phone_verification'"]
Store --> |Failed| FailStorage["Return storage_failed"]
Store --> Select["Select transport via AuthConfiguration"]
Select --> |SMS| SendSMS["Send via SMSService"]
Select --> |Email| SendEmail["Send via OTPService email"]
SendSMS --> |Failed| Invalidate["Invalidate stored OTP"]
SendEmail --> |Failed| Invalidate
SendSMS --> Done(["Return result"])
SendEmail --> Done
Invalidate --> Done
```

**Diagram sources**
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:175-207](file://app/auth/phone_verification.py#L175-L207)
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)

**Section sources**
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)

### OTPService
Key behaviors relevant to phone verification:
- Generates cryptographically secure numeric OTPs.
- Stores hashed OTPs under purpose-scoped cache keys with TTL.
- Verifies OTPs with constant-time comparison and atomic consume-on-success semantics.
- Sends email OTPs with retry/backoff, permanent failure detection, and development fallback logging.
- Provides multi-channel delivery utilities used elsewhere; phone verification uses email-checked delivery or direct SMS provider integration.

Security characteristics:
- OTPs are never stored in plaintext.
- Purpose scoping prevents reuse across flows.
- Atomic delete on successful verification prevents replay.

**Section sources**
- [otp_service.py:34-54](file://app/auth/otp_service.py#L34-L54)
- [otp_service.py:109-176](file://app/auth/otp_service.py#L109-L176)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

### AuthConfiguration
Transport selection and SMS routing:
- `get_phone_verification_transport()` returns `sms` only if configured and global SMS delivery is enabled; otherwise defaults to `email`.
- `set_phone_verification_transport()` validates allowed values and enforces global SMS switch.
- `get_sms_provider_for_phone()` resolves provider by phone prefix and active system settings.
- `get_active_sms_provider()` selects Twilio or Africa’s Talking based on preference, region, and enabled flags.

Owner-controlled settings:
- `otp_channels` includes `phone_verification.transport`.
- Global SMS master switch is read from application config.

**Section sources**
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)
- [config_model.py:148-215](file://app/auth/config_model.py#L148-L215)

## Dependency Analysis
High-level dependencies:
- Route depends on `PhoneVerificationService`, `AuthConfiguration`, and `EmailVerificationService`.
- `PhoneVerificationService` depends on `OTPService`, `AuthConfiguration`, `SMSService`, and database session.
- `OTPService` depends on cache store and email handler.
- `AuthConfiguration` reads from database and application config.

```mermaid
graph LR
Routes["auth.verify_phone"] --> Service["PhoneVerificationService"]
Service --> Config["AuthConfiguration"]
Service --> OTP["OTPService"]
Service --> SMS["SMSService"]
OTP --> Email["EmailHandler"]
Service --> DB["User + Profile"]
```

**Diagram sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [config_model.py:123-147](file://app/auth/config_model.py#L123-L147)

**Section sources**
- [routes.py:708-878](file://app/auth/routes.py#L708-L878)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [config_model.py:123-215](file://app/auth/config_model.py#L123-L215)

## Performance Considerations
- OTP storage and verification operate against a Redis-backed cache with in-memory fallback; ensure Redis availability for low-latency operations.
- Email delivery retries with exponential backoff; transient SMTP errors may add latency.
- SMS provider calls are synchronous within the request path; configure provider timeouts appropriately.
- Rate limiting protects endpoints from abuse; tune limits according to operational needs.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or expired code:
  - Ensure the submitted code is exactly 6 digits.
  - Confirm the OTP has not been consumed or expired.
  - Re-request a new code via `/send-phone-verification`.
- Missing phone number:
  - Provide `phone_number` in the send request or ensure profile/user phone is set.
  - The route will fall back to profile/user phone; if still missing, an error is flashed.
- Missing email:
  - Phone verification requires a verified email address; update the account email and verify it first.
- Delivery failures:
  - Email: Check SMTP/SendGrid configuration; production failures do not silently succeed.
  - SMS: Ensure global SMS delivery is enabled and a provider is configured; transport selection respects the global switch.
- Session state:
  - After success, `session["phone_verified"]` is set; clear stale markers on resend attempts.

Operational checks:
- Verify `AuthConfiguration.otp_channels.phone_verification.transport` and global `SMS_DELIVERY_ENABLED`.
- Inspect logs for OTP delivery failures and provider errors.
- Use tests to validate transport selection and delivery paths.

**Section sources**
- [routes.py:747-777](file://app/auth/routes.py#L747-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

## Conclusion
The `/verify-phone` endpoint provides a secure, configurable phone verification flow that integrates tightly with OTP storage, email delivery, and optional SMS providers. Transport selection is owner-controlled but always respects the global SMS master switch. Validation, rate limiting, and session-based success callbacks ensure a robust user experience while maintaining strong security properties through hashed OTP storage, purpose scoping, and atomic consumption.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Reference Summary
- Endpoint: `POST /verify-phone`
  - Authentication: Required (`@login_required`)
  - Rate limit: 10 per hour
  - Input: `code` (string, exactly 6 digits, numeric)
  - Success: HTTP 302 to account overview; session flag `phone_verified` set
  - Failure: Flash error and redirect back
- Endpoint: `POST /send-phone-verification`
  - Authentication: Required
  - Rate limit: 5 per hour
  - Input: `phone_number` (optional; falls back to profile/user)
  - Success: Flash success; optional dev OTP shown
  - Failure: Flash error and redirect back

**Section sources**
- [routes.py:708-878](file://app/auth/routes.py#L708-L878)

### Testing Scenarios
- Valid code submission updates both user and profile verification flags and redirects to account overview.
- Invalid code leaves both identity layers unverified.
- Default transport is email when no SMS provider is configured.
- Owner-selected SMS transport uses configured provider when global SMS is enabled.
- Saved SMS choice routes to email when global SMS switch is off.
- Email-not-verified blocks phone code generation.
- Legacy channel verification sends code to verified email and verifies phone.
- GET page prefilling uses user phone when profile copy is missing.
- Resend email from phone gate opens email code page and resumes phone verification.

**Section sources**
- [test_phone_verification.py:56-106](file://tests/test_phone_verification.py#L56-L106)
- [test_phone_verification.py:108-158](file://tests/test_phone_verification.py#L108-L158)
- [test_phone_verification.py:160-263](file://tests/test_phone_verification.py#L160-L263)
- [test_phone_verification.py:266-349](file://tests/test_phone_verification.py#L266-L349)
- [test_phone_verification.py:393-468](file://tests/test_phone_verification.py#L393-L468)