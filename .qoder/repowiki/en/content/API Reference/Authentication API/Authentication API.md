# Authentication API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [tokens.py](file://app/auth/tokens.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [session_management.py](file://app/auth/session_management.py)
- [mobile_tokens.py](file://app/auth/mobile_tokens.py)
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
This document provides comprehensive API documentation for the authentication subsystem. It covers both browser-based and native mobile flows, including registration, login, logout, password reset, email verification, phone verification, OTP management, session handling, JWT-style token issuance and refresh, CSRF protection, input validation, authorization checks, rate limiting, security headers, debugging approaches, and performance optimization tips.

The authentication system exposes two transport surfaces:
- Browser routes under the `auth` blueprint for HTML forms and redirects.
- Versioned bearer-only endpoints under `/api/mobile/v1` for native clients.

Both surfaces share core services for user validation, OTP storage and verification, email verification state, and device/server session management.

## Project Structure
Authentication logic is primarily implemented under `app/auth`:
- `routes.py` defines browser authentication routes such as register, verify-signup, verify-email, verify-phone, login, logout, and password recovery.
- `mobile_api.py` defines the versioned native API for login, register, MFA, refresh, logout, and account operations.
- `tokens.py` provides purpose-bound signed tokens for email verification and password reset.
- `email_verification_service.py` centralizes email verification state and helpers.
- `otp_service.py` implements secure OTP generation, hashing, storage, delivery, and verification.
- `session_management.py` provides secure session creation, rotation, integrity checks, and timeout utilities.
- `mobile_tokens.py` manages short-lived access tokens and rotating refresh tokens backed by Redis.

```mermaid
graph TB
subgraph "Browser Routes"
BR["app/auth/routes.py"]
end
subgraph "Native Mobile API"
MA["app/auth/mobile_api.py"]
MT["app/auth/mobile_tokens.py"]
end
subgraph "Shared Services"
TS["app/auth/tokens.py"]
EVS["app/auth/email_verification_service.py"]
OPS["app/auth/otp_service.py"]
SM["app/auth/session_management.py"]
end
BR --> EVS
BR --> OPS
BR --> SM
MA --> MT
MA --> OPS
MA --> EVS
MA --> TS
MA --> SM
```

**Diagram sources**
- [routes.py:1-100](file://app/auth/routes.py#L1-L100)
- [mobile_api.py:1-120](file://app/auth/mobile_api.py#L1-L120)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [email_verification_service.py:1-100](file://app/auth/email_verification_service.py#L1-L100)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [session_management.py:1-120](file://app/auth/session_management.py#L1-L120)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

**Section sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [mobile_api.py:1-120](file://app/auth/mobile_api.py#L1-L120)

## Core Components
- Browser authentication routes handle form submissions, CSRF tokens, rate limiting, MFA challenges, owner enforcement, email verification gating, and post-login context resolution.
- Native mobile API enforces bearer-token authentication, validates client identity, issues access and refresh tokens, supports MFA via TOTP or SMS, and revokes sessions on logout.
- Token utilities provide purpose-bound signed tokens for email verification and password reset with strict secret requirements.
- Email verification service ensures a single source of truth for verification timestamps and derived flags.
- OTP service generates secure codes, stores hashed values with TTL, verifies using constant-time comparison, and delivers through configured channels with retries and dev fallbacks.
- Session management creates secure sessions, rotates IDs, validates integrity, and handles timeouts.
- Mobile token module persists access and refresh records in Redis, rotates refresh tokens atomically, and resolves canonical sessions.

**Section sources**
- [routes.py:350-495](file://app/auth/routes.py#L350-L495)
- [mobile_api.py:242-380](file://app/auth/mobile_api.py#L242-L380)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:15-166](file://app/auth/session_management.py#L15-L166)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

## Architecture Overview
The authentication architecture separates concerns across browser and native transports while sharing core services. Browser flows rely on Flask sessions, CSRF tokens, and templates; native flows use bearer tokens, Redis-backed sessions, and atomic refresh rotation.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant AuthRoutes as "Browser Routes"
participant MobileAPI as "Mobile API"
participant OTP as "OTP Service"
participant Tokens as "Token Utilities"
participant Sessions as "Session Management"
participant Redis as "Redis Store"
Client->>AuthRoutes : POST /register
AuthRoutes->>OTP : Generate and store OTP (if required)
AuthRoutes-->>Client : Redirect to verify-signup
Client->>AuthRoutes : POST /verify-signup
AuthRoutes->>OTP : Verify OTP
AuthRoutes-->>Client : Redirect to login
Client->>AuthRoutes : POST /login
AuthRoutes->>Sessions : Start server/device session
AuthRoutes-->>Client : Redirect to dashboard or MFA challenge
Client->>MobileAPI : POST /api/mobile/v1/auth/login
MobileAPI->>OTP : Validate eligibility and start MFA if needed
MobileAPI->>Tokens : Issue access + refresh tokens
MobileAPI->>Redis : Persist token records
MobileAPI-->>Client : Bearer credentials
Client->>MobileAPI : POST /api/mobile/v1/auth/refresh
MobileAPI->>Redis : Rotate refresh token atomically
MobileAPI-->>Client : New access + refresh tokens
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:890-1358](file://app/auth/routes.py#L890-L1358)
- [mobile_api.py:262-380](file://app/auth/mobile_api.py#L262-L380)
- [mobile_api.py:683-777](file://app/auth/mobile_api.py#L683-L777)
- [otp_service.py:110-177](file://app/auth/otp_service.py#L110-L177)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

## Detailed Component Analysis

### Registration
- Browser registration accepts username, password, optional email, optional phone, and optional security question/answer when email is not provided.
- Owner-controlled policy may require email verification before account creation. When enabled, a pending registration record is created and an OTP is sent; the account is only created after successful OTP verification.
- Input length limits are enforced. Validation delegates to shared validators. Rate limiting protects against abuse.

Request schema (browser form):
- Fields: `username`, `password`, `email`, `phone`, `security_question`, `security_answer`.
- Validation rules:
  - Username max 64 characters.
  - Password max 128 characters.
  - Email max 255 characters.
  - Security answer min 2 characters when email is absent.
- Error responses: Flash messages rendered back into the registration template.
- Rate limit: 10 requests per minute.

Response behavior:
- If email verification is required, redirect to `/verify-signup` with a pending token stored in the session.
- Otherwise, create the account and redirect to login.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)

### Signup Email Verification (OTP)
- The `/verify-signup` endpoint confirms the 6-digit code emailed during registration. The user record is created only upon success.
- GET renders the verification form; POST validates the submitted code.
- Resend and keep-alive endpoints support client-side UX while preserving strict rate limits.

Request schema:
- Form fields: `code` (6 digits).
- Session requirement: `pending_registration_token` must exist.

Error responses:
- Expired or too many attempts clear the pending token and redirect to registration.
- Invalid code re-renders the verification form with remaining attempts.

Rate limits:
- POST `/verify-signup`: 20 per hour.
- POST `/verify-signup/resend`: 5 per hour.
- POST `/verify-signup/keep-alive`: 60 per hour.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)

### Legacy Email Verification Link
- The `/verify` endpoint validates a signed token and marks the email verified.
- Token generation and verification are handled by purpose-bound signed tokens.

Security:
- Token includes user ID, purpose, and timestamp; verification enforces purpose and max age.

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [tokens.py:17-44](file://app/auth/tokens.py#L17-L44)

### Email Verification Code Flow
- The `/verify-email` endpoint allows authenticated users to verify their email using a 6-digit OTP.
- GET renders the code-entry form; POST validates the code and updates session state.
- If redirected from login due to unverified email, a new verification email is sent automatically.

Authorization:
- Requires login and fresh user check.

Validation:
- Code must be exactly 6 digits.

Rate limit:
- 10 per hour.

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)

### Phone Verification
- The `/verify-phone` endpoint verifies a phone number using the owner-selected OTP delivery transport.
- GET renders the verification form with phone number, email, and transport info; POST validates the code.
- When SMS is disabled, the OTP is delivered to the already-verified account email as an interim step.

Authorization:
- Requires login and fresh user check.

Validation:
- Code must be exactly 6 digits.

Rate limit:
- 10 per hour.

Resend:
- `/send-phone-verification` sends a new code through the configured transport and updates UI state accordingly.

**Section sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)

### Login (Browser)
- The `/login` endpoint authenticates users, enforces IP-based rate limiting, progressive delays, and MFA challenges.
- Honeypot field detection triggers additional delay and captcha rendering.
- Owner accounts may require TOTP enrollment and verification before completing login.
- Email verification gating can allow login but redirect to verification.

Request schema (form):
- Fields: `username` or `email`, `password`, optional `mfa_code`, optional `remember`.
- Validation:
  - Identifier trimmed and limited to 64 characters.
  - Password limited to 128 characters.
  - Honeypot field `website` must be empty.

Error responses:
- Locked accounts show lockout messages.
- Invalid credentials show attempt counts and potential captcha requirement.

Rate limits:
- POST: 5 per minute.
- GET: 30 per minute.
- Additional IP-based limit: 3 per 15 minutes.

Post-login behavior:
- Starts server and device sessions.
- Resolves default context and redirects to appropriate dashboard.
- Rotates session ID to prevent fixation.

**Section sources**
- [routes.py:890-1358](file://app/auth/routes.py#L890-L1358)

### Logout (Browser)
- The `/logout` endpoint revokes server and device sessions, clears sensitive session keys, and logs out the user.

Authorization:
- Requires login.

Behavior:
- Revokes sessions even if individual revocations fail.
- Clears context-related session keys.

**Section sources**
- [routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)

### Password Reset (Browser)
- The `/reset/request` endpoint initiates a password reset for existing accounts with registered emails.
- Enumeration-safe messaging avoids revealing whether an account exists.

Rate limit:
- 10 per hour.

Recovery without email:
- Two-step flow using a security question:
  - `/recover` collects username.
  - `/recover/verify` validates answer and resets password with attempt limits.

**Section sources**
- [routes.py:1415-1431](file://app/auth/routes.py#L1415-L1431)
- [routes.py:1437-1542](file://app/auth/routes.py#L1437-L1542)

### Native Mobile Authentication
- The `/api/mobile/v1/auth/login` endpoint accepts identifier, password, client type, and device metadata.
- Eligibility checks include account status, email verification requirement, driver profile requirement, and owner MFA enrollment.
- MFA challenge is issued for TOTP or SMS; SMS requires a verified E.164 phone and configured provider.
- On success, device and server sessions are established, and access plus refresh tokens are issued.

Request schema (JSON):
- Fields: `identifier`, `password`, `client` (`user` or `driver`), `device_id`, `device_name`.
- Validation:
  - Identifier max 255 characters.
  - Password string and max 128 characters.
  - Device ID length between 8 and 128 characters.

Error responses:
- Account inactive, email verification required, driver profile missing, owner MFA enrollment required, MFA method unsupported, session storage unavailable.

Rate limit:
- 5 per minute per remote address.

**Section sources**
- [mobile_api.py:262-380](file://app/auth/mobile_api.py#L262-L380)

### Native Mobile Registration
- The `/api/mobile/v1/auth/register` endpoint creates an account using the same validation and policy as the web flow.
- If email verification is required, a pending registration token is returned; the client must call `/auth/register/verify` with the OTP.

Request schema (JSON):
- Fields: `username`, `email`, `password`, `full_name`.
- Validation:
  - Username and email required.
  - Length limits enforced.
  - Policy check for email/password signup allowance.

Error responses:
- Registration fields required, input too long, signup disabled, validation failed, conflict, unavailable.

Rate limit:
- 10 per minute per remote address.

Verification:
- `/api/mobile/v1/auth/register/verify` consumes the registration token and OTP.
- `/api/mobile/v1/auth/register/resend` restarts the pending registration.

**Section sources**
- [mobile_api.py:382-544](file://app/auth/mobile_api.py#L382-L544)

### Native Mobile Password Reset
- `/api/mobile/v1/auth/password-reset/request` starts an enumeration-safe reset code flow.
- `/api/mobile/v1/auth/password-reset/confirm` consumes the code and sets the new password, revoking prior sessions.

Request schema (JSON):
- Request: `identifier`.
- Confirm: `identifier`, `code` (6 digits), `new_password`, `confirm_password`.

Rate limits:
- Request: 10 per hour per remote address.
- Confirm: 5 per hour keyed by identifier digest.

**Section sources**
- [mobile_api.py:547-620](file://app/auth/mobile_api.py#L547-L620)

### Native Mobile MFA Verification
- `/api/mobile/v1/auth/mfa/verify` completes the MFA challenge started by login.
- Supports TOTP and SMS; TOTP uses backup codes for 8-character inputs.
- On success, a server session is started and device tokens are issued.

Request schema (JSON):
- Fields: `challenge_token`, `code`.

Error responses:
- Invalid challenge, expired challenge, method unsupported, session storage unavailable.

Rate limit:
- 5 per minute per remote address.

**Section sources**
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)

### Native Mobile Refresh
- `/api/mobile/v1/auth/refresh` rotates refresh tokens atomically and returns new access and refresh tokens.
- Reuse of an old refresh token revokes associated device and server sessions.

Request schema (JSON):
- Field: `refresh_token`.

Error responses:
- Invalid refresh, reuse detected, device session expired or revoked.

Rate limit:
- 20 per minute per remote address.

**Section sources**
- [mobile_api.py:683-777](file://app/auth/mobile_api.py#L683-L777)

### Native Mobile Logout
- `/api/mobile/v1/auth/logout` revokes device and server sessions and marks the mobile session as revoked.

Authorization:
- Requires valid bearer context.

**Section sources**
- [mobile_api.py:780-804](file://app/auth/mobile_api.py#L780-L804)

### OTP Management
- OTPService generates secure numeric codes, stores hashed values with TTL, verifies using constant-time comparison, and delivers via configured channels.
- Delivery includes retry with exponential backoff, permanent failure detection, and development fallback logging.
- Multi-channel delivery supports WhatsApp, SMS, and email based on configuration.

Key behaviors:
- Hashing uses HMAC-SHA256 with a pepper derived from application secrets.
- Storage keys include identifier and purpose to prevent cross-flow reuse.
- Verification consumes the exact stored hash atomically to prevent replay.

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

### Email Verification State
- EmailVerificationService provides a single source of truth for verification status based on the `email_verified_at` timestamp.
- Marking verified updates derived flags and audits changes.
- Unverifying clears timestamps and derives flags conservatively.

Usage:
- All code paths should read via `is_verified()` and write via `mark_verified()`.

**Section sources**
- [email_verification_service.py:18-145](file://app/auth/email_verification_service.py#L18-L145)

### Session Handling
- Browser sessions include metadata such as creation time, last rotation, user agent hash, IP, timeout minutes, and authentication flags.
- Session rotation occurs periodically and on sensitive transitions.
- Integrity checks validate user agent consistency and log IP changes without immediate invalidation for mobile users.
- Timeout warnings are computed and stored for client-side UX.

Native sessions:
- Device sessions persist in the database with expiry aligned to server sessions.
- Server sessions act as durable revocation records.
- Access and refresh tokens are stored in Redis with atomic rotation.

**Section sources**
- [session_management.py:15-166](file://app/auth/session_management.py#L15-L166)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)
- [mobile_tokens.py:214-257](file://app/auth/mobile_tokens.py#L214-L257)

### CSRF Protection and Authorization Checks
- Browser routes rely on application-wide CSRF protection; context switching explicitly notes that Flask-WTF rejects missing or invalid tokens before execution.
- Authorization decorators enforce login, fresh user checks, and role requirements where applicable.
- Native endpoints use bearer tokens and `_bearer_required` to pin `current_user` to the token owner.

**Section sources**
- [routes.py:1549-1560](file://app/auth/routes.py#L1549-L1560)
- [mobile_api.py:242-257](file://app/auth/mobile_api.py#L242-L257)

### Practical Client Implementation Examples
- Browser registration flow:
  - Submit registration form to `/register`.
  - If email verification is required, submit OTP to `/verify-signup`.
  - After verification, log in at `/login`.
- Native mobile flow:
  - Call `/api/mobile/v1/auth/login` with identifier, password, client, and device metadata.
  - If MFA is required, call `/api/mobile/v1/auth/mfa/verify` with the challenge token and code.
  - Store access and refresh tokens securely; attach `Authorization: Bearer <access_token>` to subsequent requests.
  - Use `/api/mobile/v1/auth/refresh` to rotate refresh tokens before expiration.
  - Call `/api/mobile/v1/auth/logout` to revoke sessions.

Token storage recommendations:
- Store refresh tokens in secure storage (e.g., OS keychain or encrypted app storage).
- Attach access tokens to request headers; do not log them.
- Handle refresh token reuse by prompting re-authentication.

Error handling patterns:
- Display user-friendly messages for validation errors and rate limits.
- Retry transient failures with backoff for OTP delivery and network calls.
- Revoke sessions on logout and on refresh token reuse detection.

[No sources needed since this section provides general guidance]

## Dependency Analysis
Authentication components depend on shared services for OTP, email verification state, token utilities, and session management. Native flows additionally depend on Redis for token persistence and atomic rotation.

```mermaid
graph LR
R["routes.py"] --> O["otp_service.py"]
R --> E["email_verification_service.py"]
R --> S["session_management.py"]
M["mobile_api.py"] --> O
M --> E
M --> T["tokens.py"]
M --> S
M --> MT["mobile_tokens.py"]
```

**Diagram sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [mobile_api.py:1-120](file://app/auth/mobile_api.py#L1-L120)
- [otp_service.py:1-120](file://app/auth/otp_service.py#L1-L120)
- [email_verification_service.py:1-100](file://app/auth/email_verification_service.py#L1-L100)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [session_management.py:1-120](file://app/auth/session_management.py#L1-L120)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

**Section sources**
- [routes.py:1-120](file://app/auth/routes.py#L1-L120)
- [mobile_api.py:1-120](file://app/auth/mobile_api.py#L1-L120)

## Performance Considerations
- Rate limiting is applied at route level to protect high-risk endpoints such as login, registration, and OTP resend.
- Progressive delays and IP-based counters mitigate brute-force attacks on login.
- OTP delivery retries use exponential backoff to reduce load on external providers.
- Redis-backed token storage enables fast lookups and atomic rotations.
- Session rotation intervals balance security and performance; avoid excessive rotation on high-traffic pages.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and debugging approaches:
- OTP delivery failures:
  - Check SMTP/SendGrid configuration and quotas.
  - Review dev fallback logs for generated codes in non-production environments.
  - Inspect permanent failure markers such as recipient rejected or unknown user.
- MFA challenges:
  - Ensure TOTP secret is enrolled and active for owners.
  - Verify SMS provider configuration and phone number format.
  - Confirm challenge token is present and not expired.
- Refresh token reuse:
  - Detect reuse by monitoring `refresh_reuse_detected` responses.
  - Revoke device and server sessions immediately upon reuse.
- Session integrity:
  - Validate user agent hash and IP changes in logs.
  - Rotate session IDs after authentication transitions.

**Section sources**
- [otp_service.py:205-400](file://app/auth/otp_service.py#L205-L400)
- [mobile_api.py:683-777](file://app/auth/mobile_api.py#L683-L777)
- [session_management.py:117-166](file://app/auth/session_management.py#L117-L166)

## Conclusion
The authentication subsystem provides robust browser and native flows with strong security controls. Registration and login enforce input validation, rate limiting, and MFA where required. Email and phone verification leverage secure OTP storage and delivery. Native clients receive short-lived access tokens and rotating refresh tokens managed in Redis. Session handling includes rotation, integrity checks, and timeout management. Operators should monitor OTP delivery health, MFA enrollment, and refresh token reuse to maintain a secure and performant authentication experience.

[No sources needed since this section summarizes without analyzing specific files]