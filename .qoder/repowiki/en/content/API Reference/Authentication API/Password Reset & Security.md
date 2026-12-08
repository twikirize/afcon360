# Password Reset & Security

<cite>
**Referenced Files in This Document**
- [tokens.py](file://app/auth/tokens.py)
- [services.py](file://app/auth/services.py)
- [routes.py](file://app/auth/routes.py)
- [mobile_password_reset.py](file://app/auth/mobile_password_reset.py)
- [validators.py](file://app/auth/validators.py)
- [password_policy.py](file://app/auth/password_policy.py)
- [test_mobile_registration_api.py](file://tests/auth/test_mobile_registration_api.py)
- [test_mobile_token_redis.py](file://tests/auth/test_mobile_token_redis.py)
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
This document provides comprehensive API documentation for password reset and security management endpoints. It explains the email-based password reset flow, token generation and verification, password policy enforcement, security question recovery for accounts without email access, error responses, automated testing scenarios, integration with email services, and security considerations such as token expiration, brute-force protection, audit trails, and session invalidation.

## Project Structure
Password reset and security functionality is implemented across several focused modules:
- Token generation and verification utilities
- Web routes for email-based reset and security-question recovery
- Native mobile password reset using short-lived OTP codes
- Centralized service layer handling user lookup, token validation, password updates, session revocation, and audit events
- Password strength validators and a broader policy class
- Tests validating behavior and security properties

```mermaid
graph TB
Client["Client"] --> Routes["Web Routes<br/>email reset + security question"]
Client --> MobileAPI["Mobile API<br/>OTP-based reset"]
Routes --> Services["Auth Services<br/>reset request/confirm"]
MobileAPI --> Services
Services --> Tokens["Token Utilities<br/>generate/verify reset tokens"]
Services --> Sessions["Session Management<br/>revoke sessions"]
Services --> Audit["Audit Logging"]
MobileAPI --> OTPStore["OTP Store<br/>Redis-backed single-use codes"]
MobileAPI --> Validators["Password Validators"]
Services --> Validators
```

**Diagram sources**
- [routes.py:1414-1534](file://app/auth/routes.py#L1414-L1534)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)

**Section sources**
- [routes.py:1414-1534](file://app/auth/routes.py#L1414-L1534)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)

## Core Components
- Email-based password reset:
  - Request endpoint accepts username, issues a signed, time-limited reset token, emits an audit event, and returns the token to the caller for delivery via email.
  - Confirm endpoint verifies the token, enforces token age and issuance-before-last-reset checks, updates the password, timestamps the reset, revokes all server sessions, and emits completion audit events.
- Security question recovery (no email):
  - Two-step web flow validates username, ensures a security question exists, verifies the answer, resets the password, revokes sessions, and emits audit events.
- Native mobile OTP-based reset:
  - Generates a 6-digit code, stores it atomically in Redis-backed store, emails it with a 10-minute TTL, enforces attempt limits, verifies once, then delegates to the canonical reset service to update the password and revoke sessions.
- Password policy and validation:
  - Strength validator enforces minimum length and character categories; a broader policy class defines additional constraints and expiration checks.

Key responsibilities:
- Token lifecycle: generation, verification, purpose scoping, max age, and issuance-time comparison against last reset timestamp.
- Session invalidation: all server sessions revoked on successful password change; device sessions also revoked for native flows.
- Audit trail: every reset request and completion emits structured audit events with safe hints (hash prefixes), never raw tokens.
- Brute-force protection: rate limiting on web routes, per-user attempt counters for OTP, and single-use atomic OTP verification.

**Section sources**
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [routes.py:1414-1534](file://app/auth/routes.py#L1414-L1534)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)

## Architecture Overview
The system separates concerns between HTTP routes, service logic, token utilities, OTP storage, and session management. The mobile flow uses OTPs stored in a shared Redis-backed store to ensure cross-worker consistency and single-use semantics.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Web Routes"
participant S as "Auth Services"
participant T as "Token Utils"
participant SM as "Sessions"
participant A as "Audit"
Note over C,R : Email-based password reset
C->>R : POST /reset/request {username}
R->>S : request_password_reset(user)
S->>T : generate_reset_token(uid)
T-->>S : token
S->>A : emit password.reset.requested
S-->>R : token
R-->>C : success (token delivered by email)
C->>R : POST /reset/confirm {token,new_password}
R->>S : confirm_password_reset(token,password)
S->>T : verify_reset_token(token,max_age)
T-->>S : payload or None
S->>SM : revoke_all_sessions_for_user(uid)
S->>A : emit password.reset.completed
S-->>R : success
R-->>C : success
```

**Diagram sources**
- [routes.py:1414-1431](file://app/auth/routes.py#L1414-L1431)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)

```mermaid
sequenceDiagram
participant M as "Mobile App"
participant MP as "Mobile Reset Service"
participant OS as "OTP Service"
participant RS as "Auth Services"
participant TU as "Token Utils"
participant SS as "Sessions"
Note over M,MP : Native OTP-based password reset
M->>MP : request_mobile_password_reset(identifier)
MP->>OS : generate_otp()
MP->>OS : store_otp(identifier, otp, purpose, ttl)
MP->>OS : send_email_otp_checked(email, otp, purpose, expires_in_minutes)
OS-->>MP : delivery result
MP-->>M : success/failure
M->>MP : confirm_mobile_password_reset(identifier, code, new_password)
MP->>MP : validate_password_strength(new_password)
MP->>OS : hash_otp(code)
MP->>OS : store_compare_and_delete(otp_key, expected_hash)
MP->>TU : generate_reset_token(uid)
MP->>RS : confirm_password_reset(reset_token, new_password)
RS->>SS : revoke_all_sessions_for_user(uid)
MP->>SS : revoke_all_device_sessions_for_user(uid)
MP-->>M : success/failure
```

**Diagram sources**
- [mobile_password_reset.py:33-82](file://app/auth/mobile_password_reset.py#L33-L82)
- [mobile_password_reset.py:85-146](file://app/auth/mobile_password_reset.py#L85-L146)
- [services.py:611-646](file://app/auth/services.py#L611-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)

## Detailed Component Analysis

### Email-Based Password Reset Endpoints
- Request reset:
  - Accepts username, looks up the user, and if an email exists, generates a reset token and emits an audit event.
  - Rate limited to prevent abuse.
  - Returns a generic message to avoid account enumeration.
- Confirm reset:
  - Verifies the token’s signature, purpose, and maximum age.
  - Ensures the token was issued before the user’s last reset timestamp.
  - Updates the password, sets the reset timestamp, revokes all server sessions, and emits a completion audit event.

Parameters:
- Request:
  - username: string, trimmed, capped at 64 characters.
- Confirm:
  - token: signed URL-safe token with purpose “reset” and iat.
  - new_password: must satisfy password strength rules enforced by the service layer.

Error responses:
- Invalid or expired token: service returns failure; client should prompt for a new reset link.
- Policy violations: handled by downstream validators; typically returns a descriptive message.

Security considerations:
- Token lifetime enforced by max_age.
- Issuance-time check prevents reuse of pre-reset tokens after a later reset.
- Audit logs contain only a short hash hint of the token, never the raw value.

```mermaid
flowchart TD
Start(["Confirm Reset Entry"]) --> VerifyToken["Verify token signature, purpose, max_age"]
VerifyToken --> Valid{"Valid?"}
Valid --> |No| FailInvalid["Return failure: invalid/expired token"]
Valid --> |Yes| CheckIAT["Compare iat with user.password_reset_at"]
CheckIAT --> IATOK{"Issued before last reset?"}
IATOK --> |No| FailExpired["Return failure: token too old or superseded"]
IATOK --> |Yes| UpdatePassword["Update password and set password_reset_at"]
UpdatePassword --> RevokeSessions["Revoke all server sessions"]
RevokeSessions --> EmitAudit["Emit password.reset.completed"]
EmitAudit --> Success(["Success"])
```

**Diagram sources**
- [services.py:611-646](file://app/auth/services.py#L611-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)

**Section sources**
- [routes.py:1414-1431](file://app/auth/routes.py#L1414-L1431)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)

### Security Question Recovery (No Email Access)
Two-step web flow:
- Step 1: Username entry
  - Validates input, initiates recovery if the user has a configured security question and no email.
  - Stores recovery_username and attempts in session.
- Step 2: Answer verification and reset
  - Enforces rate limiting and attempt thresholds.
  - Validates answer, new password length and confirmation match.
  - Verifies the security answer, updates the password, revokes all sessions, and emits an audit event.

Parameters:
- Step 1:
  - username: string, trimmed, capped at 64 characters.
- Step 2:
  - answer: non-empty, validated by service.
  - new_password: minimum length enforced in route; stronger rules may be applied by service.
  - confirm_password: must equal new_password.

Error responses:
- Missing or invalid answer: re-render form with guidance.
- Password mismatch or too short: re-render form with guidance.
- Incorrect answer: increment attempts; block after threshold.

Security considerations:
- Rate limiting protects against brute force.
- Attempt counter prevents repeated guessing within a session.
- Session data cleared on success or lockout.

```mermaid
flowchart TD
Start(["Recover Verify Entry"]) --> CheckSession["Check recovery_username in session"]
CheckSession --> HasSession{"Present?"}
HasSession --> |No| Redirect["Redirect to recover"]
HasSession --> |Yes| CheckAttempts["Check recovery_attempts < 5"]
CheckAttempts --> Enough{"Enough attempts left?"}
Enough --> |No| Block["Block and clear session"]
Enough --> |Yes| ValidateInputs["Validate answer, new_password, confirm_password"]
ValidateInputs --> Valid{"All valid?"}
Valid --> |No| RenderForm["Render form with errors"]
Valid --> |Yes| VerifyAnswer["verify_security_answer_and_reset_password"]
VerifyAnswer --> Success{"Success?"}
Success --> |Yes| ClearSession["Clear session and redirect to login"]
Success --> |No| Increment["Increment attempts and render form"]
```

**Diagram sources**
- [routes.py:1437-1534](file://app/auth/routes.py#L1437-L1534)
- [services.py:1007-1064](file://app/auth/services.py#L1007-L1064)

**Section sources**
- [routes.py:1437-1534](file://app/auth/routes.py#L1437-L1534)
- [services.py:1007-1064](file://app/auth/services.py#L1007-L1064)

### Native Mobile Password Reset (OTP-Based)
Flow:
- Request:
  - Finds user by username or email.
  - Requires active, not deleted, and having an email.
  - Generates a 6-digit OTP, stores it with a 10-minute TTL, and sends it via email.
  - If Redis is required but unavailable, refuses the request.
- Confirm:
  - Validates new password strength.
  - Enforces per-user attempt limit.
  - Uses atomic compare-and-delete to verify OTP exactly once.
  - Delegates to canonical reset service to update password, timestamp reset, revoke server sessions, and emit audit events.
  - Also revokes device sessions for accurate state and audit.

Parameters:
- Request:
  - identifier: username or email (case-insensitive).
- Confirm:
  - identifier: same as request.
  - code: 6-digit OTP.
  - new_password: must pass strength validation.

Error responses:
- Delivery failure: invalidate OTP and return failure.
- Too many incorrect codes: invalidate OTP and return failure.
- Invalid or expired code: return failure.
- Policy violation: return descriptive message from validator.

Security considerations:
- Single-use OTP via atomic compare-and-delete.
- Cross-worker consistency ensured by Redis-backed store when required.
- Attempt limiting and TTL protect against brute force.

```mermaid
flowchart TD
Start(["Confirm Mobile Reset Entry"]) --> FindUser["Find user by identifier"]
FindUser --> UserOK{"Active, not deleted, has email?"}
UserOK --> |No| FailUser["Return failure: invalid/expired context"]
UserOK --> |Yes| ValidatePwd["validate_password_strength(new_password)"]
ValidatePwd --> PwdOK{"Valid?"}
PwdOK --> |No| FailPolicy["Return policy message"]
PwdOK --> |Yes| CheckAttempts["store_incr(attempts) <= 5"]
CheckAttempts --> AttemptsOK{"Within limit?"}
AttemptsOK --> |No| Invalidate["Invalidate OTP and attempts"]
AttemptsOK --> |Yes| VerifyOTP["store_compare_and_delete(otp_key, expected_hash)"]
VerifyOTP --> OTPOK{"Verified?"}
OTPOK --> |No| FailCode["Return failure: invalid/expired code"]
OTPOK --> |Yes| DelegateReset["generate_reset_token + confirm_password_reset"]
DelegateReset --> RevokeDevice["revoke_all_device_sessions_for_user"]
RevokeDevice --> Success(["Success"])
```

**Diagram sources**
- [mobile_password_reset.py:85-146](file://app/auth/mobile_password_reset.py#L85-L146)
- [services.py:611-646](file://app/auth/services.py#L611-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)

**Section sources**
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [services.py:611-646](file://app/auth/services.py#L611-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)

### Password Policy Enforcement
Strength validation used by reset flows:
- Minimum length requirement.
- At least three of four categories: uppercase, lowercase, digit, symbol.
- Returns a boolean and a human-readable message.

Broader policy class:
- Configurable min/max length, required character classes, forbidden patterns and sequences, password age, and history checks.
- Provides helper text for UI requirements.
- Includes middleware decorator to enforce expiration checks on sensitive operations.

Note:
- History checking is currently a placeholder; implement with a password history table to fully enforce reuse prevention.

**Section sources**
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)

## Dependency Analysis
The following diagram shows how components depend on each other during password reset and security recovery.

```mermaid
graph LR
Routes["auth/routes.py"] --> Services["auth/services.py"]
Routes --> Tokens["auth/tokens.py"]
Mobile["auth/mobile_password_reset.py"] --> Services
Mobile --> Tokens
Mobile --> Validators["auth/validators.py"]
Services --> Tokens
Services --> Sessions["auth/sessions.py"]
Services --> Audit["audit/user.py"]
Mobile --> OTPStore["auth/otp_store.py"]
```

**Diagram sources**
- [routes.py:1414-1534](file://app/auth/routes.py#L1414-L1534)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)

**Section sources**
- [routes.py:1414-1534](file://app/auth/routes.py#L1414-L1534)
- [mobile_password_reset.py:1-147](file://app/auth/mobile_password_reset.py#L1-L147)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:1-43](file://app/auth/tokens.py#L1-L43)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)

## Performance Considerations
- Token verification is lightweight cryptographic validation with bounded memory usage.
- OTP storage and verification use Redis-backed atomic operations to minimize contention and ensure single-use semantics.
- Session revocation occurs synchronously on successful password changes to fail closed existing sessions immediately.
- Audit logging writes structured events; ensure audit sinks are tuned for throughput under load.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or expired token:
  - Cause: token age exceeded or token superseded by a later reset.
  - Action: prompt the user to request a new reset link.
- Delivery failure for OTP:
  - Cause: email transport error or Redis unavailable when required.
  - Action: log delivery failure, invalidate OTP, and inform the user to retry later.
- Too many incorrect codes:
  - Cause: attempt limit exceeded.
  - Action: invalidate OTP and attempts; require a new code.
- Policy violations:
  - Cause: new password does not meet strength requirements.
  - Action: return the validator’s message and guide the user to comply.
- Security question recovery blocked:
  - Cause: missing answer, password mismatch, or attempt threshold reached.
  - Action: show appropriate messages and allow retry until threshold.

**Section sources**
- [mobile_password_reset.py:33-82](file://app/auth/mobile_password_reset.py#L33-L82)
- [mobile_password_reset.py:85-146](file://app/auth/mobile_password_reset.py#L85-L146)
- [routes.py:1437-1534](file://app/auth/routes.py#L1437-L1534)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)

## Conclusion
The password reset and security management system provides robust, auditable flows for both email-based and security-question recovery, plus a secure native mobile OTP path. Token lifetimes, issuance-time checks, single-use OTPs, attempt limits, and session revocation collectively mitigate common attack vectors. Integrating with email services is straightforward through the OTP service, and tests validate critical behaviors including atomic OTP verification and route registration.

[No sources needed since this section summarizes without analyzing specific files]