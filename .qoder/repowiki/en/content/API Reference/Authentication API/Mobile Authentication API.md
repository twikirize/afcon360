# Mobile Authentication API

<cite>
**Referenced Files in This Document**
- [mobile_api.py](file://app/auth/mobile_api.py)
- [mobile_tokens.py](file://app/auth/mobile_tokens.py)
- [mobile_password_reset.py](file://app/auth/mobile_password_reset.py)
- [test_mobile_registration_api.py](file://tests/auth/test_mobile_registration_api.py)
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
This document describes the mobile-specific authentication subsystem for AFCON360. It covers bearer token issuance and refresh, device registration, platform-aware login eligibility, MFA flows including native SMS verification, email-based password reset, logout, account deletion, and identity introspection. It also explains how mobile sessions relate to server sessions and Identity device sessions, how tokens are persisted in Redis, and how errors should be handled by mobile clients.

The mobile API is a versioned bearer-only interface under `/api/mobile/v1`. It does not rely on browser cookies and explicitly pins the authenticated user per request when a valid access token is present.

## Project Structure
The mobile authentication surface is implemented as a Flask Blueprint with dedicated helpers and token utilities:

- `app/auth/mobile_api.py` defines the mobile endpoints, validation, rate limiting, MFA handling, session completion, and error responses.
- `app/auth/mobile_tokens.py` implements opaque access/refresh token storage, revocation, replay protection, and context loading.
- `app/auth/mobile_password_reset.py` provides enumeration-safe password reset using shared OTP and signed-token services.
- `tests/auth/test_mobile_registration_api.py` demonstrates expected request/response contracts for registration and login.

```mermaid
graph TB
Client["Mobile Client"]
BP["Flask Blueprint<br/>/api/mobile/v1"]
Login["POST /auth/login"]
Register["POST /auth/register"]
Verify["POST /auth/register/verify"]
Resend["POST /auth/register/resend"]
ResetReq["POST /auth/password-reset/request"]
ResetConfirm["POST /auth/password-reset/confirm"]
MFACode["POST /auth/mfa/verify"]
Refresh["POST /auth/refresh"]
Logout["POST /auth/logout"]
Me["GET /auth/me"]
Tokens["Token Utilities<br/>issue_mobile_tokens<br/>rotate_mobile_refresh_token<br/>load_mobile_bearer_context"]
Sessions["Session Services<br/>start_device_session<br/>start_server_session<br/>touch_device_session"]
OTP["OTP Service<br/>store_otp<br/>send_email_otp_checked"]
DB[("Identity Sessions")]
Redis[("Redis Token Store")]
Client --> BP
BP --> Login
BP --> Register
BP --> Verify
BP --> Resend
BP --> ResetReq
BP --> ResetConfirm
BP --> MFACode
BP --> Refresh
BP --> Logout
BP --> Me
Login --> Tokens
MFACode --> Tokens
Refresh --> Tokens
Login --> Sessions
MFACode --> Sessions
ResetReq --> OTP
ResetConfirm --> OTP
Tokens --> Redis
Tokens --> DB
```

**Diagram sources**
- [mobile_api.py:262-804](file://app/auth/mobile_api.py#L262-L804)
- [mobile_tokens.py:55-281](file://app/auth/mobile_tokens.py#L55-L281)
- [mobile_password_reset.py:33-147](file://app/auth/mobile_password_reset.py#L33-L147)

**Section sources**
- [mobile_api.py:1-804](file://app/auth/mobile_api.py#L1-L804)
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)

## Core Components
- Mobile API blueprint: Versioned routes under `/api/mobile/v1`, JSON requests, consistent `{success, code?, message?, data?}` responses, and per-endpoint rate limits.
- Bearer token loader: Extracts `Authorization: Bearer <token>`, validates it against Redis, revalidates against Identity device sessions, server sessions, and user state.
- Token manager: Issues short-lived access tokens and rotating refresh tokens, stores them atomically in Redis, and supports safe rotation and revocation.
- Password reset service: Enumeration-safe email-code flow that never reveals whether an account exists or its deliverability.
- Session bridge: Connects web-style server sessions to Identity device sessions and persists durable revocation records.

Key behaviors:
- Native clients must send `client` as `"user"` or `"driver"`.
- Device registration requires a stable `device_id` between 8 and 128 characters.
- Access tokens expire quickly; refresh tokens rotate once and detect reuse.
- MFA challenges are one-time and stored briefly in Redis.
- All sensitive operations log without exposing secrets or PII.

**Section sources**
- [mobile_api.py:35-258](file://app/auth/mobile_api.py#L35-L258)
- [mobile_tokens.py:17-198](file://app/auth/mobile_tokens.py#L17-L198)
- [mobile_password_reset.py:14-147](file://app/auth/mobile_password_reset.py#L14-L147)

## Architecture Overview
The mobile authentication architecture separates three concerns:

1. **Request validation and routing**: The mobile API validates inputs, enforces client type, applies rate limits, and delegates business logic to shared auth services.
2. **Credential lifecycle**: Access and refresh tokens are opaque secrets stored in Redis. Revocation uses both Redis keys and Identity device-session rows.
3. **Session synchronization**: A successful login creates a server session and an Identity device session. The server session expiry is aligned with the device session so refresh remains valid.

```mermaid
sequenceDiagram
participant App as "Mobile App"
participant API as "mobile_api.py"
participant Auth as "authenticate_user()"
participant Sess as "Session Services"
participant Tok as "mobile_tokens.py"
participant Redis as "Redis"
participant DB as "Identity Sessions"
App->>API : POST /api/mobile/v1/auth/login
API->>Auth : identifier + password + ip + user_agent
Auth-->>API : SUCCESS or MFA_REQUIRED
alt MFA required
API->>App : 202 mfa_required + challenge_token
App->>API : POST /api/mobile/v1/auth/mfa/verify
API->>Sess : start_server_session()
Sess-->>API : server_session_id
API->>Sess : start_device_session()
Sess-->>API : device_session_id
API->>Tok : issue_mobile_tokens()
Tok->>Redis : store access + refresh
Tok->>DB : link session metadata
API-->>App : 200 access_token + refresh_token
else No MFA
API->>Sess : start_device_session()
Sess-->>API : device_session_id
API->>Tok : issue_mobile_tokens()
Tok->>Redis : store access + refresh
Tok->>DB : link session metadata
API-->>App : 200 access_token + refresh_token
end
```

**Diagram sources**
- [mobile_api.py:262-379](file://app/auth/mobile_api.py#L262-L379)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mobile_tokens.py:55-95](file://app/auth/mobile_tokens.py#L55-L95)

## Detailed Component Analysis

### Mobile Login
- Endpoint: `POST /api/mobile/v1/auth/login`
- Purpose: Authenticate a mobile client, enforce eligibility, handle MFA, and return bearer credentials.
- Request fields:
  - `identifier`: username, email, or normalized identifier.
  - `password`: string password.
  - `client`: `"user"` or `"driver"`.
  - `device_id`: stable installation identifier (8–128 characters).
  - `device_name`: human-readable device name.
- Behavior:
  - Validates input length and format.
  - Calls shared authentication service.
  - Enforces active account, optional email verification, driver profile requirement, and owner MFA enrollment.
  - For MFA-required accounts, returns a one-time challenge and optionally starts native SMS MFA.
  - On success, creates a device session, aligns server session expiry, issues access and refresh tokens, and persists revocation metadata.

```mermaid
flowchart TD
Start(["POST /auth/login"]) --> Validate["Validate identifier, password, client, device_id"]
Validate --> Auth["Call authenticate_user()"]
Auth --> Result{"Result"}
Result --> |MFA_REQUIRED| Eligibility["_verify_login_eligibility()"]
Eligibility --> Eligible{"Eligible?"}
Eligible --> |No| ReturnError["Return eligibility error"]
Eligible --> |Yes| Challenge["Create MFA challenge and store in Redis"]
Challenge --> ReturnChallenge["Return 202 with challenge_token"]
Result --> |SUCCESS| Eligibility2["_verify_login_eligibility()"]
Eligibility2 --> Eligible2{"Eligible?"}
Eligible2 --> |No| RevokeProvisional["Revoke provisional server session"]
RevokeProvisional --> ReturnError2["Return eligibility error"]
Eligible2 --> |Yes| Complete["Start device session, align server session, issue tokens"]
Complete --> ReturnTokens["Return 200 with access_token and refresh_token"]
```

**Diagram sources**
- [mobile_api.py:262-379](file://app/auth/mobile_api.py#L262-L379)

**Section sources**
- [mobile_api.py:262-379](file://app/auth/mobile_api.py#L262-L379)

### Mobile Registration
- Endpoints:
  - `POST /api/mobile/v1/auth/register`
  - `POST /api/mobile/v1/auth/register/verify`
  - `POST /api/mobile/v1/auth/register/resend`
- Purpose: Create accounts through the canonical registration pipeline, support pending OTP verification, and resend codes safely.
- Request fields:
  - `username`, `email`, `password`, optional `full_name`.
  - Verification: `registration_token` and `code`.
  - Resend: `registration_token`.
- Behavior:
  - Enforces signup policy and input validation.
  - When email verification is required, creates a pending registration and returns a short-lived token.
  - Verification consumes the OTP and either creates the account or reports conflicts.
  - Resend restarts the pending registration with retry-after semantics.

```mermaid
sequenceDiagram
participant App as "Mobile App"
participant API as "mobile_api.py"
participant Pending as "Pending Registration"
participant Email as "Email OTP"
App->>API : POST /auth/register
API->>API : validate fields + signup policy
alt Verification required
API->>Pending : start_pending_registration()
Pending-->>API : token + message
API-->>App : 202 registration_pending + token
App->>API : POST /auth/register/verify
API->>Pending : verify_pending_registration(token, code)
Pending-->>API : success or conflict
API-->>App : 200 or error
else Immediate
API->>Pending : register_user()
Pending-->>API : user
API-->>App : 201 created
end
```

**Diagram sources**
- [mobile_api.py:382-544](file://app/auth/mobile_api.py#L382-L544)

**Section sources**
- [mobile_api.py:382-544](file://app/auth/mobile_api.py#L382-L544)
- [test_mobile_registration_api.py:106-170](file://tests/auth/test_mobile_registration_api.py#L106-L170)

### Password Reset
- Endpoints:
  - `POST /api/mobile/v1/auth/password-reset/request`
  - `POST /api/mobile/v1/auth/password-reset/confirm`
- Purpose: Provide enumeration-safe password reset optimized for mobile devices.
- Request fields:
  - Request: `identifier`.
  - Confirm: `identifier`, `code`, `new_password`, `confirm_password`.
- Behavior:
  - Request generates a short-lived OTP and sends it via the shared email OTP service.
  - Confirm validates the OTP, checks attempts, enforces password strength, updates the password, and revives all device sessions.
  - Errors never reveal whether the account exists or whether email delivery succeeded.

```mermaid
flowchart TD
Req(["POST /auth/password-reset/request"]) --> Find["Find user by username or email"]
Find --> Exists{"Active user with email?"}
Exists --> |No| GenericOK["Return generic success"]
Exists --> |Yes| Generate["Generate OTP and store securely"]
Generate --> Send["Send email OTP"]
Send --> DoneReq["Return generic success"]
Confirm(["POST /auth/password-reset/confirm"]) --> Validate["Validate identifier, code, passwords"]
Validate --> Attempts["Check attempt counter"]
Attempts --> Verify["Verify OTP hash"]
Verify --> Update["Update password via signed-token service"]
Update --> Revoke["Revoke all device sessions"]
Revoke --> DoneConfirm["Return success"]
```

**Diagram sources**
- [mobile_api.py:547-620](file://app/auth/mobile_api.py#L547-L620)
- [mobile_password_reset.py:33-147](file://app/auth/mobile_password_reset.py#L33-L147)

**Section sources**
- [mobile_api.py:547-620](file://app/auth/mobile_api.py#L547-L620)
- [mobile_password_reset.py:33-147](file://app/auth/mobile_password_reset.py#L33-L147)

### MFA Verification
- Endpoint: `POST /api/mobile/v1/auth/mfa/verify`
- Purpose: Complete sign-in after returning a challenge from login.
- Request fields:
  - `challenge_token`: one-time value returned by login.
  - `code`: TOTP code or SMS code.
- Behavior:
  - Consumes the challenge atomically.
  - Verifies TOTP or SMS OTP.
  - Starts a server session, creates a device session, and issues tokens.
  - Returns eligibility errors if the account is inactive, unverified, missing driver profile, or requires owner MFA enrollment.

```mermaid
sequenceDiagram
participant App as "Mobile App"
participant API as "mobile_api.py"
participant Challenge as "Redis Challenge"
participant OTP as "OTP Service"
participant Sess as "Session Services"
participant Tok as "mobile_tokens.py"
App->>API : POST /auth/mfa/verify
API->>Challenge : pop_mobile_mfa_challenge()
Challenge-->>API : user_public_id + mfa_type
alt TOTP
API->>OTP : _verify_mfa_token(user, code)
OTP-->>API : verified
else SMS
API->>OTP : verify_otp(user_id, code, purpose="2fa_login")
OTP-->>API : verified
end
API->>Sess : start_server_session()
Sess-->>API : server_session_id
API->>Sess : start_device_session()
Sess-->>API : device_session_id
API->>Tok : issue_mobile_tokens()
Tok-->>API : access + refresh
API-->>App : 200 credentials
```

**Diagram sources**
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mobile_tokens.py:271-281](file://app/auth/mobile_tokens.py#L271-L281)

**Section sources**
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)

### Token Refresh
- Endpoint: `POST /api/mobile/v1/auth/refresh`
- Purpose: Rotate access and refresh tokens while preserving the device session.
- Request fields:
  - `refresh_token`: current refresh credential.
- Behavior:
  - Detects replay and revocation.
  - Touches the device session sliding expiry.
  - Aligns server session expiry with the device session.
  - Atomically rotates the refresh token and issues a new access token.

```mermaid
flowchart TD
Start(["POST /auth/refresh"]) --> Load["Load refresh record from Redis"]
Load --> Valid{"Valid refresh?"}
Valid --> |No| Replay{"Used marker present?"}
Replay --> |Yes| Revoke["Revoke device and server sessions"]
Revoke --> ErrorReuse["Return refresh_reuse_detected"]
Replay --> |No| ErrorInvalid["Return refresh_invalid"]
Valid --> |Yes| Resolve["_resolve_record()"]
Resolve --> Exists{"Device and server sessions exist?"}
Exists --> |No| ErrorExpired["Return refresh_invalid"]
Exists --> |Yes| Touch["touch_device_session()"]
Touch --> Align["Align server session expiry"]
Align --> Rotate["rotate_mobile_refresh_token()"]
Rotate --> Status{"Rotation status"}
Status --> |Replay| RevokeRace["Revoke sessions after racing replay"]
RevokeRace --> ErrorReuse
Status --> |Success| Issue["Store rotated access token"]
Issue --> Return["Return new access and refresh tokens"]
```

**Diagram sources**
- [mobile_api.py:683-777](file://app/auth/mobile_api.py#L683-L777)
- [mobile_tokens.py:200-255](file://app/auth/mobile_tokens.py#L200-L255)

**Section sources**
- [mobile_api.py:683-777](file://app/auth/mobile_api.py#L683-L777)
- [mobile_tokens.py:200-255](file://app/auth/mobile_tokens.py#L200-L255)

### Logout and Account Deletion
- Endpoints:
  - `POST /api/mobile/v1/auth/logout`
  - `POST /api/mobile/v1/auth/account-deletion`
- Purpose: Revoke device sessions and initiate account closure.
- Behavior:
  - Logout revokes the device session, server session, and marks the mobile session revoked in Redis.
  - Account deletion delegates to the shared account-closure service and returns structured errors.

**Section sources**
- [mobile_api.py:780-839](file://app/auth/mobile_api.py#L780-L839)

### Identity Introspection
- Endpoint: `GET /api/mobile/v1/auth/me`
- Purpose: Return the authenticated user's public identity, verification state, MFA flag, client type, and available contexts.
- Behavior:
  - Requires a valid bearer token.
  - Resolves available contexts through the identity context service.
  - Returns structured user data suitable for mobile UI initialization.

**Section sources**
- [mobile_api.py:842-872](file://app/auth/mobile_api.py#L842-L872)

### Mobile Token Management Internals
- Functions:
  - `issue_mobile_tokens`: Creates access and refresh records and links them to a session key.
  - `load_mobile_bearer_context`: Loads and validates bearer tokens without falling back to cookies.
  - `require_mobile_context`: Enforces bearer presence and optional client mismatch.
  - `rotate_mobile_refresh_token`: Atomic Lua script ensures single-use refresh rotation.
  - `mark_mobile_session_revoked`: Invalidates all tokens for a device session.
  - `pop_mobile_mfa_challenge`: One-time consumption of MFA challenges.

```mermaid
classDiagram
class MobileTokens {
+ACCESS_TTL_SECONDS
+REFRESH_TTL_SECONDS
+SESSION_REVOKE_TTL_SECONDS
+issue_mobile_tokens(user_public_id, session_id, server_session_id, client, device_id) dict
+load_mobile_bearer_context(req) dict
+require_mobile_context(expected_client) tuple
+rotate_mobile_refresh_token(refresh_token, new_refresh_token, refresh_record) int
+store_rotated_access_token(access_token, record) void
+mark_mobile_session_revoked(session_id) void
+pop_mobile_mfa_challenge(challenge_token) dict
}
class RedisKeys {
+_token_key(kind, token) str
+_session_key(session_id) str
+_revoked_key(session_id) str
}
class SessionValidation {
+_resolve_record(record) dict
}
MobileTokens --> RedisKeys : "uses"
MobileTokens --> SessionValidation : "revalidates"
```

**Diagram sources**
- [mobile_tokens.py:17-281](file://app/auth/mobile_tokens.py#L17-L281)

**Section sources**
- [mobile_tokens.py:17-281](file://app/auth/mobile_tokens.py#L17-L281)

## Dependency Analysis
The mobile authentication layer depends on:

- Shared authentication service for credential verification and MFA method selection.
- Session services for server and device session creation, touching, and revocation.
- OTP service for generating, storing, verifying, and sending OTPs.
- Identity models for user, device session, and server session persistence.
- Redis for token storage, revocation markers, and one-time challenges.

```mermaid
graph LR
MobileAPI["mobile_api.py"]
Tokens["mobile_tokens.py"]
Reset["mobile_password_reset.py"]
AuthSvc["auth.services.authenticate_user"]
SessSvc["auth.sessions"]
OTP["auth.otp_service"]
Identity["identity.models.user"]
Redis["Redis"]
MobileAPI --> Tokens
MobileAPI --> Reset
MobileAPI --> AuthSvc
MobileAPI --> SessSvc
Reset --> OTP
Tokens --> Identity
Tokens --> Redis
SessSvc --> Identity
```

**Diagram sources**
- [mobile_api.py:1-804](file://app/auth/mobile_api.py#L1-L804)
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)

**Section sources**
- [mobile_api.py:1-804](file://app/auth/mobile_api.py#L1-L804)
- [mobile_tokens.py:1-281](file://app/auth/mobile_tokens.py#L1-L281)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)

## Performance Considerations
- Rate limiting protects login, registration, password reset, and MFA endpoints.
- Access tokens have a short TTL to reduce exposure window.
- Refresh tokens rotate once and use atomic Redis scripts to prevent race conditions.
- Device session touch during refresh extends sliding expiry efficiently.
- Redis-backed token lookup avoids repeated database queries for bearer validation.

Recommendations:
- Cache only non-sensitive configuration values.
- Use exponential backoff for transient network failures.
- Persist refresh tokens securely on the device and avoid logging them.
- Prefer background refresh before access token expiry.

## Troubleshooting Guide
Common mobile authentication errors and their meanings:

- `invalid_credentials`: Username/email or password is invalid, or the account is locked.
- `account_inactive`: Account is inactive or deleted.
- `email_verification_required`: Email verification is required before mobile sign-in.
- `driver_profile_required`: Driver login requires a driver profile.
- `owner_mfa_enrollment_required`: Privileged account requires authenticator enrollment.
- `mfa_method_unsupported`: MFA method is not supported by native sign-in.
- `sms_mfa_phone_unverified`: Phone number is not verified.
- `sms_mfa_phone_invalid`: Phone number is not in E.164 format.
- `sms_mfa_rate_limited`: Too many SMS MFA requests recently.
- `sms_mfa_unavailable`: SMS provider is not configured or unavailable.
- `sms_mfa_delivery_failed`: SMS delivery failed.
- `session_storage_unavailable`: Server or device session could not be established.
- `refresh_invalid`: Refresh token is invalid, expired, or revoked.
- `refresh_reuse_detected`: Old refresh token was reused; device session revoked.
- `password_reset_input_invalid`: Missing or malformed reset fields.
- `password_reset_password_invalid`: New password is invalid.
- `password_reset_password_mismatch`: Passwords do not match.
- `password_reset_rejected`: OTP verification failed.
- `password_reset_unavailable`: Unexpected failure during confirmation.
- `invalid_mfa_challenge`: Challenge expired or already used.
- `mfa_verification_failed`: TOTP or SMS code is invalid or expired.
- `logout_failed`: Device session revocation failed.
- `mobile_auth_required`: Missing or invalid bearer token.
- `mobile_client_mismatch`: Session client does not match endpoint expectation.

Operational guidance:
- Always treat `success: false` responses as terminal for the current action.
- Retry only idempotent read operations; use idempotency keys for write operations.
- On `refresh_reuse_detected`, force reauthentication.
- On `session_storage_unavailable`, fall back to graceful degradation and prompt relogin.
- Log only hashed identifiers and never include full tokens or OTPs.

**Section sources**
- [mobile_api.py:36-91](file://app/auth/mobile_api.py#L36-L91)
- [mobile_api.py:262-804](file://app/auth/mobile_api.py#L262-L804)
- [mobile_tokens.py:152-198](file://app/auth/mobile_tokens.py#L152-L198)
- [mobile_password_reset.py:85-147](file://app/auth/mobile_password_reset.py#L85-L147)

## Conclusion
The mobile authentication API provides a secure, bearer-only interface tailored for native clients. It integrates tightly with shared authentication, OTP, and session services while maintaining strict token lifecycle controls in Redis. Clients should implement robust refresh handling, offline fallbacks, and clear error presentation. Device binding, session alignment, and enumeration-safe password reset ensure strong security posture across mobile platforms.