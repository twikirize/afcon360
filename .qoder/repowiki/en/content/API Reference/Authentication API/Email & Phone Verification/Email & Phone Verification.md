# Email & Phone Verification

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [test_email_verification_routes.py](file://tests/test_email_verification_routes.py)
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
This document provides detailed API documentation for email and phone verification endpoints. It covers:
- Token-based email verification via GET /verify
- OTP-based email verification via POST /verify-email
- Phone verification using 6-digit OTP codes delivered via SMS or email fallback
- Code format, expiration handling, retry limits, error responses, and success behavior
- Practical workflows, automated testing approaches, notification integration, security considerations, and the relationship between verification status and account capabilities

## Project Structure
The verification features are implemented under the authentication module with clear separation of concerns:
- Routes handle HTTP entry points, input validation, rate limiting, and user-facing redirects
- Services encapsulate business logic for email and phone verification
- OTP storage, generation, and delivery orchestration live in a shared OTP service
- Tests validate endpoint behavior, transport selection, and failure paths

```mermaid
graph TB
Client["Client"] --> Routes["Auth Routes<br/>GET/POST /verify-email<br/>GET/POST /verify-phone"]
Routes --> EmailSvc["EmailVerificationService"]
Routes --> PhoneSvc["PhoneVerificationService"]
PhoneSvc --> OTP["OTPService"]
OTP --> EmailDelivery["Email Delivery"]
OTP --> SMSService["SMS Provider"]
EmailSvc --> Audit["Audit Logging"]
```

**Diagram sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

**Section sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

## Core Components
- Auth routes expose verification endpoints with rate limiting and fresh-user guards
- EmailVerificationService is the single source of truth for email verification state
- PhoneVerificationService coordinates phone verification across transports (SMS or email fallback)
- OTPService manages OTP generation, secure storage, multi-channel delivery, and verification

Key responsibilities:
- Input validation and flash messaging for user feedback
- Transport selection based on configuration and availability
- Secure OTP lifecycle: generate, store, deliver, verify, invalidate
- Consistent audit logging for sensitive operations

**Section sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

## Architecture Overview
The verification architecture separates routing, business logic, and OTP infrastructure to ensure clarity, testability, and security.

```mermaid
sequenceDiagram
participant User as "User"
participant Browser as "Browser"
participant Routes as "Auth Routes"
participant EmailSvc as "EmailVerificationService"
participant PhoneSvc as "PhoneVerificationService"
participant OTP as "OTPService"
participant Email as "Email Delivery"
participant SMS as "SMS Provider"
Note over User,Browser : Token-based email verification
User->>Browser : Clicks "Verify" link
Browser->>Routes : GET /verify?token=...
Routes->>Routes : verify_email(token)
alt Valid token
Routes-->>Browser : Redirect to login with success message
else Invalid/expired
Routes-->>Browser : Redirect to login with danger message
end
Note over User,Browser : OTP-based email verification
User->>Browser : Opens /verify-email
Browser->>Routes : GET /verify-email
Routes-->>Browser : Renders code-entry form
User->>Browser : Submits 6-digit code
Browser->>Routes : POST /verify-email {code}
Routes->>OTP : verify_otp(identifier=user.id, otp=code)
OTP-->>Routes : success/message
alt Success
Routes->>EmailSvc : mark_verified(user)
Routes-->>Browser : Redirect with success
else Failure
Routes-->>Browser : Redirect with danger message
end
Note over User,Browser : Phone verification
User->>Browser : Opens /verify-phone
Browser->>Routes : GET /verify-phone
Routes-->>Browser : Renders code-entry form
User->>Browser : Submits 6-digit code
Browser->>Routes : POST /verify-phone {code}
Routes->>PhoneSvc : verify_code(user, profile, code)
PhoneSvc->>OTP : verify_otp(identifier=email, otp=code)
OTP-->>PhoneSvc : success/message
alt Success
PhoneSvc->>PhoneSvc : set phone_verified flags
Routes-->>Browser : Redirect to account overview
else Failure
Routes-->>Browser : Redirect with danger message
end
```

**Diagram sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

## Detailed Component Analysis

### Email Verification Endpoints

#### GET /verify (Token-based)
- Purpose: Validate a one-time token embedded in an email link and complete email verification without requiring a code entry step.
- Behavior:
  - Validates the token length and signature
  - On success, marks the user’s email verified and redirects to login with a success message
  - On invalid/expired token, redirects to login with a danger message
- Security:
  - Token is truncated before verification to mitigate oversized inputs
  - No sensitive data is returned; only redirect and flash messages

Request
- Method: GET
- Path: /verify
- Query parameters:
  - token: string (required)

Response
- Status: 302 redirect to login
- Flash messages:
  - Success: "Email verified. You can now log in."
  - Danger: "Invalid or expired verification link."

**Section sources**
- [routes.py:640-647](file://app/auth/routes.py#L640-L647)

#### POST /verify-email (OTP-based)
- Purpose: Verify email using a 6-digit numeric OTP code delivered by email.
- Behavior:
  - GET renders a code-entry form and optionally auto-sends a new verification email when redirected from login due to unverified email
  - POST validates the code format (exactly 6 digits), verifies it against stored OTP, updates session and user state, and handles resume flow from phone onboarding
- Validation:
  - Code must be present, exactly 6 characters, and all digits
- Rate limiting:
  - 10 requests per hour per client
- Fresh user guard:
  - Requires a fresh authenticated user context

Request
- Method: GET
  - Renders code-entry form
- Method: POST
  - Form fields:
    - code: string (required, 6-digit numeric)

Response
- Status: 302 redirect
- Flash messages:
  - Success: "Email verified successfully" (message from OTP verification)
  - Danger: "Please enter a valid 6-digit code." or OTP verification message
- Session update:
  - Sets email_verified flag on success
  - Resumes phone onboarding if post_email_verification_redirect is present

Error Responses
- Invalid/expired code:
  - Flash danger message with reason from OTP verification
  - Redirect to referrer or index

Success Callbacks
- Updates session["email_verified"]
- Optionally resumes phone onboarding redirect

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [test_email_verification_routes.py:44-58](file://tests/test_email_verification_routes.py#L44-L58)

### Phone Verification Endpoints

#### POST /send-phone-verification (Send OTP)
- Purpose: Send a phone-verification OTP through the owner-selected transport (SMS or email fallback).
- Behavior:
  - If a new phone number is provided and differs from the profile, updates profile and user phone before sending
  - Generates a 6-digit OTP, stores it securely, then delivers via configured transport
  - If SMS is disabled globally, falls back to email even if SMS was selected
  - On delivery failure, invalidates the stored OTP to prevent unusable codes
- Rate limiting:
  - 5 requests per hour per client

Request
- Method: POST
  - Form fields:
    - phone_number: string (optional; used to update profile/user phone if different)

Response
- JSON-like dict keys (internal service contract):
  - success: boolean
  - message: string
  - code: string (error code when applicable)
  - transport: string ("sms" or "email")
  - dev_fallback: boolean (development mode indicator)

Error Codes
- missing_phone: "Please provide a phone number."
- missing_email: "No email address found on your account."
- email_not_verified: "Verify your account email before verifying your phone number."
- storage_failed: "Failed to generate verification code. Please try again."
- sms_unavailable: "SMS verification is not configured..."
- sms_delivery_failed: "SMS delivery failed..."

**Section sources**
- [routes.py:828-839](file://app/auth/routes.py#L828-L839)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:175-207](file://app/auth/phone_verification.py#L175-L207)
- [test_phone_verification.py:108-164](file://tests/test_phone_verification.py#L108-L164)
- [test_phone_verification.py:166-227](file://tests/test_phone_verification.py#L166-L227)
- [test_phone_verification.py:231-261](file://tests/test_phone_verification.py#L231-L261)

#### GET /verify-phone (Code Entry)
- Purpose: Render the phone verification code-entry form and display current verification status.
- Behavior:
  - Displays phone number, email, email verification status, phone verification status, and whether a code has been sent
  - Determines default transport from configuration; defaults to email if unavailable
- Rate limiting:
  - 10 requests per hour per client
- Fresh user guard:
  - Requires a fresh authenticated user context

Request
- Method: GET

Response
- Renders template with:
  - phone_number
  - email
  - email_verified
  - phone_verified
  - phone_code_sent
  - phone_verification_transport

**Section sources**
- [routes.py:708-745](file://app/auth/routes.py#L708-L745)

#### POST /verify-phone (OTP-based)
- Purpose: Verify phone number using the 6-digit OTP code delivered via SMS or email fallback.
- Behavior:
  - Validates code format (exactly 6 digits)
  - Verifies OTP against stored record keyed by user email
  - On success, sets phone_verified flags on both user and profile, updates session, and redirects to account overview
  - On failure, flashes a danger message indicating invalid or expired code
- Rate limiting:
  - 10 requests per hour per client
- Fresh user guard:
  - Requires a fresh authenticated user context

Request
- Method: POST
  - Form fields:
    - code: string (required, 6-digit numeric)

Response
- Status: 302 redirect
- Flash messages:
  - Success: "Phone number verified successfully!" or interim email-based verification notice
  - Danger: "Invalid or expired verification code: {message}"
- Session update:
  - Sets session["phone_verified"] = True
  - Clears session["phone_verification_code_sent"]

Error Responses
- Invalid/expired code:
  - Flash danger message with reason from OTP verification
  - Redirect to referrer or index

Success Callbacks
- Updates user.phone_verified and user.phone_verified_at
- Updates profile.phone_verified
- Redirects to account overview

**Section sources**
- [routes.py:747-777](file://app/auth/routes.py#L747-L777)
- [phone_verification.py:209-239](file://app/auth/phone_verification.py#L209-L239)
- [test_phone_verification.py:56-106](file://tests/test_phone_verification.py#L56-L106)

### OTP Code Format, Expiration, and Retry Limits
- Code format:
  - 6-digit numeric codes generated by OTPService.generate_otp(length=6)
- Expiration:
  - Phone verification OTP TTL: 300 seconds (5 minutes)
  - Channel verification email OTP TTL: 600 seconds (10 minutes)
  - Multi-channel delivery TTL: 300 seconds (5 minutes)
- Retry limits:
  - Route-level rate limiting:
    - /verify-email: 10 per hour
    - /verify-phone: 10 per hour
    - /send-phone-verification: 5 per hour
  - Multi-channel delivery retries:
    - attempts_per_channel derived from max_retries (default 2), clamped between 1 and 3
    - Deliberate sleep between attempts to reduce provider pressure

**Section sources**
- [phone_verification.py:18-19](file://app/auth/phone_verification.py#L18-L19)
- [pending_registration.py:726-737](file://app/auth/pending_registration.py#L726-L737)
- [otp_service.py:609-623](file://app/auth/otp_service.py#L609-L623)
- [otp_service.py:625-630](file://app/auth/otp_service.py#L625-L630)
- [routes.py:652-655](file://app/auth/routes.py#L652-L655)
- [routes.py:708-711](file://app/auth/routes.py#L708-L711)
- [routes.py:828-831](file://app/auth/routes.py#L828-L831)

### Request/Response Schemas

#### GET /verify
- Query parameters:
  - token: string (required)
- Response:
  - 302 redirect to login
  - Flash messages indicate success or failure

#### POST /verify-email
- Form fields:
  - code: string (required, 6-digit numeric)
- Response:
  - 302 redirect
  - Flash messages:
    - Success: OTP verification message
    - Danger: "Please enter a valid 6-digit code." or OTP verification message

#### POST /send-phone-verification
- Form fields:
  - phone_number: string (optional)
- Response:
  - Dict-like result:
    - success: boolean
    - message: string
    - code: string (error code)
    - transport: string ("sms" or "email")
    - dev_fallback: boolean

#### POST /verify-phone
- Form fields:
  - code: string (required, 6-digit numeric)
- Response:
  - 302 redirect
  - Flash messages:
    - Success: "Phone number verified successfully!" or interim email-based verification notice
    - Danger: "Invalid or expired verification code: {message}"

**Section sources**
- [routes.py:640-647](file://app/auth/routes.py#L640-L647)
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [routes.py:828-839](file://app/auth/routes.py#L828-L839)

### Error Handling and Edge Cases
- Invalid/expired codes:
  - Both email and phone verification endpoints return danger flash messages and redirect
- Missing required parameters:
  - Email verification requires a 6-digit code
  - Phone verification requires a valid email and, for SMS transport, a configured provider
- Delivery failures:
  - Phone verification invalidates stored OTP on delivery failure to prevent unusable codes
  - Multi-channel delivery logs last_error and may fall back to development mode in controlled environments
- Profile updates:
  - Phone verification request_code updates profile and user phone atomically; rollback on failure returns a specific error code

**Section sources**
- [routes.py:681-702](file://app/auth/routes.py#L681-L702)
- [routes.py:747-777](file://app/auth/routes.py#L747-L777)
- [phone_verification.py:92-107](file://app/auth/phone_verification.py#L92-L107)
- [phone_verification.py:148-150](file://app/auth/phone_verification.py#L148-L150)
- [otp_service.py:723-738](file://app/auth/otp_service.py#L723-L738)

### Success Callbacks and State Changes
- Email verification:
  - Sets session["email_verified"] = True
  - Optionally resumes phone onboarding via session["post_email_verification_redirect"]
- Phone verification:
  - Sets user.phone_verified = True and user.phone_verified_at = now
  - Sets profile.phone_verified = True
  - Sets session["phone_verified"] = True

**Section sources**
- [routes.py:690-702](file://app/auth/routes.py#L690-L702)
- [routes.py:762-773](file://app/auth/routes.py#L762-L773)
- [phone_verification.py:227-236](file://app/auth/phone_verification.py#L227-L236)

### Automated Testing Approaches
- Email verification route tests:
  - Ensure GET /verify-email does not return 405
  - Ensure POST /verify-email without code is handled gracefully
- Phone verification tests:
  - Verify successful code submission updates user and profile flags
  - Verify invalid code keeps both identity layers unverified
  - Verify transport selection and fallback behavior
  - Verify failed email delivery invalidates stored phone code
  - Verify saved SMS choice routes to email when global SMS switch is off

**Section sources**
- [test_email_verification_routes.py:44-58](file://tests/test_email_verification_routes.py#L44-L58)
- [test_phone_verification.py:56-106](file://tests/test_phone_verification.py#L56-L106)
- [test_phone_verification.py:108-164](file://tests/test_phone_verification.py#L108-L164)
- [test_phone_verification.py:166-227](file://tests/test_phone_verification.py#L166-L227)
- [test_phone_verification.py:231-261](file://tests/test_phone_verification.py#L231-L261)

### Integration with Notification Systems
- Email delivery:
  - OTPService.send_email_otp_checked integrates with the notification system for email OTP delivery
- SMS delivery:
  - PhoneVerificationService._send_sms_code uses SMSService with a configured provider
- Multi-channel delivery:
  - OTPService.send_otp_multi_channel orchestrates WhatsApp, SMS, and email channels with retries and fallbacks
  - Respects global SMS delivery switch and channel availability

**Section sources**
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)
- [phone_verification.py:175-207](file://app/auth/phone_verification.py#L175-L207)

### Security Considerations
- Timing attacks:
  - OTP verification should use constant-time comparison at the storage layer to avoid timing side channels
- Code reuse prevention:
  - OTPs are consumed on successful verification and invalidated on delivery failure
  - Store only keyed hashes; never send an OTP unless the same identifier that the verifier will use has a successful, expiring record
- Audit logging:
  - Email verification marks include audit entries for data changes
  - Phone verification includes forensic audit logs for moderator OTP access and verification attempts
- Rate limiting:
  - Route-level limits protect against brute-force attempts
- Fresh user guard:
  - Requires a fresh authenticated user context to prevent session fixation risks

**Section sources**
- [email_verification_service.py:74-92](file://app/auth/email_verification_service.py#L74-L92)
- [phone_verification.py:42-57](file://app/auth/phone_verification.py#L42-L57)
- [otp_service.py:609-623](file://app/auth/otp_service.py#L609-L623)
- [routes.py:652-655](file://app/auth/routes.py#L652-L655)
- [routes.py:708-711](file://app/auth/routes.py#L708-L711)
- [routes.py:828-831](file://app/auth/routes.py#L828-L831)

### Relationship Between Verification Status and Account Capabilities
- Email verification:
  - Canonical timestamp email_verified_at determines verification state
  - EmailVerificationService.is_verified() is the single source of truth
  - mark_verified() sets email_verified_at, email_verified, and is_verified atomically
- Phone verification:
  - Sets user.phone_verified and user.phone_verified_at
  - Updates profile.phone_verified
  - Interim email-based phone verification does not independently prove possession of the phone handset
- Capability gating:
  - require_email_verified decorator enforces email verification for protected flows
  - Pending registration flow gates phone verification until email is verified

**Section sources**
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [email_verification_service.py:176-191](file://app/auth/email_verification_service.py#L176-L191)
- [phone_verification.py:209-239](file://app/auth/phone_verification.py#L209-L239)
- [pending_registration.py:739-748](file://app/auth/pending_registration.py#L739-L748)

## Dependency Analysis
The verification subsystem depends on several internal services and configurations:

```mermaid
graph LR
Routes["Auth Routes"] --> EmailSvc["EmailVerificationService"]
Routes --> PhoneSvc["PhoneVerificationService"]
PhoneSvc --> OTP["OTPService"]
OTP --> EmailDelivery["Email Delivery"]
OTP --> SMSService["SMSService"]
PhoneSvc --> Config["AuthConfiguration"]
EmailSvc --> Audit["AuditService"]
```

**Diagram sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

**Section sources**
- [routes.py:640-839](file://app/auth/routes.py#L640-L839)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [phone_verification.py:22-239](file://app/auth/phone_verification.py#L22-L239)
- [otp_service.py:560-759](file://app/auth/otp_service.py#L560-L759)

## Performance Considerations
- Rate limiting reduces abuse and protects downstream providers
- Multi-channel delivery retries are bounded and include deliberate sleeps to avoid provider throttling
- OTP storage precedes external delivery to prevent orphaned codes
- Audit logging is wrapped in try/except blocks to avoid impacting main flows

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or expired code:
  - Ensure the code is exactly 6 digits and submitted within TTL
  - Check rate limit counters and resend if necessary
- Delivery failures:
  - For SMS, verify provider configuration and global SMS switch
  - For email, check notification settings and SMTP configuration
- Profile update failures:
  - Phone verification request_code rolls back on DB errors; retry after resolving underlying issues
- Development fallback:
  - In controlled environments, OTP may be logged for debugging; ensure this is disabled in production

**Section sources**
- [routes.py:681-702](file://app/auth/routes.py#L681-L702)
- [routes.py:747-777](file://app/auth/routes.py#L747-L777)
- [phone_verification.py:148-150](file://app/auth/phone_verification.py#L148-L150)
- [otp_service.py:709-738](file://app/auth/otp_service.py#L709-L738)

## Conclusion
The email and phone verification system provides robust, secure, and configurable flows for validating user contact information. It enforces strict code formats, expiration policies, and retry limits while integrating seamlessly with email and SMS notification systems. The design ensures consistent verification state management, comprehensive audit logging, and clear error handling to support reliable user experiences and operational visibility.

[No sources needed since this section summarizes without analyzing specific files]