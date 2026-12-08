# Email Token Verification

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [tokens.py](file://app/auth/tokens.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [test_email_verification_magic_link.py](file://tests/test_email_verification_magic_link.py)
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
This document provides detailed API documentation for the legacy email token-based verification endpoint GET /verify. It explains how the token parameter is validated, the enforced maximum token length, and how the endpoint integrates with the verify_email service to mark a user’s email as verified. It also documents security measures including rate limiting, token expiration handling, and invalid token responses. Request/response examples illustrate successful verification redirects to the login page and error handling for expired or invalid tokens. Finally, it clarifies the relationship between this legacy method and the newer OTP-based verification system and addresses security considerations such as timing attacks and token storage practices.

## Project Structure
The legacy verification flow spans three primary modules:
- Route handler for GET /verify
- Service layer that validates signed tokens and updates verification state
- Token utilities that generate and verify signed, time-limited tokens

```mermaid
graph TB
Client["Client Browser"] --> Route["GET /verify<br/>auth.verify()"]
Route --> Service["verify_email(token)<br/>app.auth.services"]
Service --> Tokens["verify_email_token()<br/>app.auth.tokens"]
Service --> EVS["EmailVerificationService<br/>mark_verified()"]
Service --> DB["User Model<br/>email_verified_at"]
Route --> Login["Redirect to Login Page"]
```

**Diagram sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [tokens.py:20-35](file://app/auth/tokens.py#L20-L35)
- [email_verification_service.py:51-92](file://app/auth/email_verification_service.py#L51-L92)

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)

## Core Components
- Legacy verification route: GET /verify
  - Accepts a query parameter token
  - Enforces a maximum token length of 128 characters by truncating input
  - Applies a rate limit of 30 requests per hour
  - On success, flashes a success message and redirects to the login page
  - On failure (missing/invalid/expired token), flashes an error message and redirects to the login page

- Token validation and expiry
  - Tokens are signed using URLSafeTimedSerializer with environment-provided secrets
  - Purpose-bound payload includes uid, purpose=verify, and iat timestamp
  - Expiry is enforced via max_age; default EMAIL_VERIFY_EXPIRY is 3600 seconds

- verify_email service integration
  - Verifies token signature and expiry
  - Resolves user by public_id from token payload
  - Optionally checks nonce if present on the user record
  - Uses EmailVerificationService to atomically set canonical verification timestamp and derived flags
  - Emits audit event user.verified and commits the transaction

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [email_verification_service.py:51-92](file://app/auth/email_verification_service.py#L51-L92)

## Architecture Overview
The legacy verification endpoint is a thin HTTP entry point that delegates all security-sensitive logic to the services and token layers. The flow ensures that only valid, non-expired tokens for existing users can mark an email as verified.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "GET /verify (auth.verify)"
participant S as "verify_email (services)"
participant T as "verify_email_token (tokens)"
participant U as "User Model"
participant V as "EmailVerificationService"
C->>R : GET /verify?token=<token>
R->>R : Truncate token to 128 chars
R->>S : verify_email(token)
S->>T : verify_email_token(token, max_age=3600)
T-->>S : {uid, purpose="verify", iat} or None
alt Valid token
S->>U : Query User by public_id
U-->>S : User or None
alt User exists and not already verified
S->>V : mark_verified(user)
V-->>S : True
S->>S : Emit audit event user.verified
S-->>R : True
R-->>C : Flash success + Redirect to login
else Already verified or no user
S-->>R : False
R-->>C : Flash error + Redirect to login
end
else Invalid/expired token
S-->>R : False
R-->>C : Flash error + Redirect to login
end
```

**Diagram sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [tokens.py:20-35](file://app/auth/tokens.py#L20-L35)
- [email_verification_service.py:51-92](file://app/auth/email_verification_service.py#L51-L92)

## Detailed Component Analysis

### Legacy Endpoint: GET /verify
- Path: /verify
- Method: GET
- Parameters:
  - token (query string): Signed email verification token
- Rate Limiting: 30 requests per hour
- Behavior:
  - If token is missing or verify_email returns False, flash “Invalid or expired verification link.” and redirect to login
  - If token is valid and verification succeeds, flash “Email verified. You can now log in.” and redirect to login

Request Examples
- Successful verification
  - Request: GET /verify?token=<valid-token>
  - Response: 302 Redirect to login with success flash message
- Expired or invalid token
  - Request: GET /verify?token=<expired-or-invalid-token>
  - Response: 302 Redirect to login with error flash message

Security Notes
- Token length is truncated to 128 characters before processing
- Rate limiting protects against brute-force attempts
- No sensitive data is returned; only redirect and flash messages

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)

### Token Utilities: app/auth/tokens.py
- Signing mechanism: URLSafeTimedSerializer with SECRET_KEY and SECURITY_SALT from environment
- Token generation:
  - generate_email_token(uid, nonce=None) produces a signed payload with uid, purpose="verify", and iat
- Token verification:
  - verify_email_token(token, max_age) decodes and enforces max_age; rejects tokens whose purpose is not "verify"
- Security posture:
  - Fails closed if secrets are missing or weak
  - Purpose binding prevents reuse across flows

Complexity and Performance
- Serialization/deserialization is O(n) in token size; typical tokens are small
- Constant-time comparison is handled by itsdangerous internals

**Section sources**
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)

### Verify Email Service: app/auth/services.py
- verify_email(token) performs:
  - Token decoding and expiry check via verify_email_token
  - User lookup by public_id
  - Optional nonce check against user.email_verify_nonce
  - Idempotent verification via EmailVerificationService.is_verified
  - Atomic update of canonical timestamp and derived flags
  - Audit event emission and transaction commit

Error Handling
- Returns False for malformed tokens, expired tokens, unknown users, or already-verified accounts

Auditability
- Emits user.verified event with user context and verification timestamp

**Section sources**
- [services.py:543-582](file://app/auth/services.py#L543-L582)

### Email Verification Service: app/auth/email_verification_service.py
- Single source of truth for email verification state
- Canonical field: email_verified_at timestamp
- Derived fields: email_verified, is_verified kept in sync
- mark_verified(user) sets canonical timestamp and derived flags atomically
- is_verified(user) returns True only when timestamp is not None

Consistency Guarantees
- All writes go through mark_verified
- All reads go through is_verified or property wrappers

**Section sources**
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)

### Tests: test_email_verification_magic_link.py
- Validates token round-trip behavior including purpose and nonce preservation
- Confirms max_age enforcement (negative max_age invalidates token)
- Ensures verify_email rejects bad tokens and tokens for non-existent users
- Verifies email template renders magic-link URL and accurate TTL

**Section sources**
- [test_email_verification_magic_link.py:1-54](file://tests/test_email_verification_magic_link.py#L1-L54)

## Dependency Analysis
The legacy verification endpoint depends on:
- Flask request/response and limiter for rate limiting
- itsdangerous for secure token signing and expiry
- SQLAlchemy User model for persistence
- EmailVerificationService for consistent state management
- Audit logging for compliance

```mermaid
graph LR
A["GET /verify (routes.py)"] --> B["verify_email (services.py)"]
B --> C["verify_email_token (tokens.py)"]
B --> D["EmailVerificationService (email_verification_service.py)"]
B --> E["User Model (DB)"]
A --> F["Flask Limiter"]
```

**Diagram sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [tokens.py:20-35](file://app/auth/tokens.py#L20-L35)
- [email_verification_service.py:51-92](file://app/auth/email_verification_service.py#L51-L92)

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)

## Performance Considerations
- Token operations are lightweight; main cost is database lookup and session commit
- Rate limiting at 30/hour mitigates abuse without impacting legitimate users
- Avoid logging raw tokens; use hash hints where necessary for diagnostics
- Ensure SECRET_KEY and SECURITY_SALT are strong and rotated periodically

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or expired token
  - Cause: Malformed token, exceeded max_age, or token issued before password reset
  - Resolution: Regenerate verification link; ensure client uses current link within TTL
- Unknown user
  - Cause: Token references a deleted or never-created account
  - Resolution: Re-send verification email after account creation
- Already verified
  - Cause: Token reused after successful verification
  - Resolution: Treat as success path; no further action required
- Rate limit exceeded
  - Cause: Too many requests to /verify within an hour
  - Resolution: Wait for window to reset; investigate potential abuse

Operational tips:
- Monitor audit events for user.verified and failed attempts
- Validate environment secrets to prevent runtime failures
- Use tests to confirm token round-trip and expiry behavior

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [services.py:543-582](file://app/auth/services.py#L543-L582)
- [test_email_verification_magic_link.py:1-54](file://tests/test_email_verification_magic_link.py#L1-L54)

## Conclusion
The legacy GET /verify endpoint provides a simple, secure, and auditable way to verify email addresses using signed, time-limited tokens. It enforces token length limits, applies rate limiting, handles expiration gracefully, and integrates tightly with the verify_email service and EmailVerificationService to maintain consistent verification state. While functional, this legacy flow is superseded by the newer OTP-based verification system, which offers stronger controls and improved user experience. For long-term security, prefer OTP-based flows, avoid storing raw tokens, and continuously monitor audit logs for anomalies.

[No sources needed since this section summarizes without analyzing specific files]