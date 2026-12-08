# Security Policies & Protection

<cite>
**Referenced Files in This Document**
- [password_policy.py](file://app/auth/password_policy.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [decorators.py](file://app/auth/decorators.py)
- [validators.py](file://app/auth/validators.py)
- [rate_limiting.py](file://app/utils/rate_limiting.py)
- [security.py](file://app/utils/security.py)
- [core_validators.py](file://app/core/validators.py)
- [__init__.py](file://app/__init__.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [test_driver_location_csrf_refresh.py](file://tests/test_driver_location_csrf_refresh.py)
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
This document explains the security policies and protection mechanisms implemented across the application. It covers password policies, complexity requirements, hashing algorithms, rate limiting, brute-force protection, account lockout, input validation, SQL injection prevention, XSS protection, data sanitization, security decorators, custom validators, and security middleware. It also includes best practices, vulnerability scanning guidance, and incident response procedures.

## Project Structure
Security-related functionality is distributed across authentication utilities, shared security helpers, route-level decorators, validators, and application bootstrap code that configures headers and CSRF behavior.

```mermaid
graph TB
subgraph "Auth Layer"
A1["auth/password_policy.py"]
A2["auth/security_policy.py"]
A3["auth/decorators.py"]
A4["auth/validators.py"]
A5["auth/mobile_api.py"]
end
subgraph "Shared Utilities"
U1["utils/security.py"]
U2["utils/rate_limiting.py"]
U3["core/validators.py"]
end
subgraph "App Bootstrap"
B1["app/__init__.py"]
end
subgraph "Tests"
T1["tests/test_driver_location_csrf_refresh.py"]
end
A1 --> U1
A2 --> U1
A3 --> U1
A3 --> U2
A4 --> U1
A5 --> U1
B1 --> U1
B1 --> U2
T1 --> B1
```

**Diagram sources**
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)
- [security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)
- [security.py:1-573](file://app/utils/security.py#L1-L573)
- [core_validators.py:1-121](file://app/core/validators.py#L1-L121)
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [mobile_api.py:3122-3144](file://app/auth/mobile_api.py#L3122-L3144)
- [test_driver_location_csrf_refresh.py:64-122](file://tests/test_driver_location_csrf_refresh.py#L64-L122)

**Section sources**
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)
- [security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [validators.py:1-63](file://app/auth/validators.py#L1-L63)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)
- [security.py:1-573](file://app/utils/security.py#L1-L573)
- [core_validators.py:1-121](file://app/core/validators.py#L1-L121)
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [mobile_api.py:3122-3144](file://app/auth/mobile_api.py#L3122-L3144)
- [test_driver_location_csrf_refresh.py:64-122](file://tests/test_driver_location_csrf_refresh.py#L64-L122)

## Core Components
- Password policy enforcement with complexity rules, expiration checks, and a decorator to prompt users when passwords are expired or nearing expiry.
- Centralized security policy readers for owner MFA requirements and recent TOTP proof verification.
- Rate limiter implementation with per-endpoint and per-method configuration, plus HTTP headers for clients.
- Shared security utilities for encryption, hashing, token generation, CSRF validation, input sanitization, and permission decorators.
- Route-level authorization decorators enforcing roles, permissions, org-scoped roles, audit access, wallet access, and moderation capabilities.
- Input validators for coordinates and typed setting values.
- Application bootstrap configuring Content Security Policy (CSP), CSRF error handling, nonce injection, and session touch behavior.
- Mobile PIN flow including lockout checks and attempt counters.

**Section sources**
- [password_policy.py:14-156](file://app/auth/password_policy.py#L14-L156)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [rate_limiting.py:18-188](file://app/utils/rate_limiting.py#L18-L188)
- [security.py:19-573](file://app/utils/security.py#L19-L573)
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)
- [core_validators.py:29-121](file://app/core/validators.py#L29-L121)
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [mobile_api.py:3122-3144](file://app/auth/mobile_api.py#L3122-L3144)

## Architecture Overview
The security architecture layers protections at multiple points:
- Request entry: CSP headers, CSRF validation, and optional rate limiting.
- Route layer: Role, permission, org-scoped role, and feature-gated decorators.
- Business logic: Strong password validation, secure hashing, encrypted fields, and input normalization.
- Session and identity: Owner MFA policy, recent TOTP proof, and fresh user loading for sensitive operations.
- Mobile flows: PIN lockout and attempt tracking.

```mermaid
sequenceDiagram
participant Client as "Client"
participant App as "Flask App (__init__.py)"
participant Decorator as "Route Decorators"
participant Utils as "Security Utilities"
participant Auth as "Auth Validators / Policy"
participant DB as "Database"
Client->>App : HTTP Request
App->>App : Set CSP nonce and headers
App->>App : Validate CSRF (if applicable)
App->>Decorator : Apply @require_role/@require_permission/etc.
Decorator->>DB : Load user/roles/permissions
DB-->>Decorator : User context
Decorator->>Utils : Optional rate limit check
Utils-->>Decorator : Allowed/Denied + Headers
Decorator->>Auth : Validate inputs/passwords/MFA
Auth->>DB : Query policies/settings
DB-->>Auth : Results
Auth-->>Decorator : Decision
Decorator-->>Client : Response with headers
```

**Diagram sources**
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [rate_limiting.py:106-170](file://app/utils/rate_limiting.py#L106-L170)
- [security.py:318-397](file://app/utils/security.py#L318-L397)
- [validators.py:8-48](file://app/auth/validators.py#L8-L48)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)

## Detailed Component Analysis

### Password Policies and Complexity
- PasswordPolicy enforces minimum length, maximum length, uppercase/lowercase/digit/special character requirements, forbidden patterns and sequences, and user-info-based checks. It also supports password expiration checks and generates human-readable requirements text.
- The enforce_password_policy decorator inspects the current session, loads the user, checks expiration, and redirects to change-password when needed.

```mermaid
flowchart TD
Start(["Password Validation Entry"]) --> Length["Check min/max length"]
Length --> Classes["Check required character classes"]
Classes --> Patterns["Check forbidden patterns and sequences"]
Patterns --> UserInfo{"User info provided?"}
UserInfo --> |Yes| CompareUserInfo["Reject if contains email/username/phone"]
UserInfo --> |No| Result["Return validity and errors"]
CompareUserInfo --> Result
```

**Diagram sources**
- [password_policy.py:36-85](file://app/auth/password_policy.py#L36-L85)

**Section sources**
- [password_policy.py:14-156](file://app/auth/password_policy.py#L14-L156)

### Hashing Algorithms and Secure Storage
- PBKDF2-HMAC-SHA512 with configurable salt and iterations is used for field hashing.
- Dedicated functions exist for generating and verifying passwords, masking sensitive data, and generating secure tokens and API keys.
- Encryption uses Fernet with an environment-provided key; deployment-time guards ensure keys are configured in production.

```mermaid
classDiagram
class SecurityUtils {
+hash_field(data, salt) tuple
+verify_password(password, hashed, salt_encoded) bool
+encrypt_field(data) string
+decrypt_field(encrypted) string
+generate_secure_token(length) string
+validate_csrf(token) bool
+sanitize_input(input_str, allowed_chars) string
}
```

**Diagram sources**
- [security.py:215-237](file://app/utils/security.py#L215-L237)
- [security.py:481-512](file://app/utils/security.py#L481-L512)
- [security.py:175-213](file://app/utils/security.py#L175-L213)
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [security.py:318-356](file://app/utils/security.py#L318-L356)

**Section sources**
- [security.py:19-159](file://app/utils/security.py#L19-L159)
- [security.py:175-237](file://app/utils/security.py#L175-L237)
- [security.py:318-397](file://app/utils/security.py#L318-L397)
- [security.py:481-512](file://app/utils/security.py#L481-L512)

### Rate Limiting and Brute Force Protection
- RateLimiter provides windowed request counting with configurable identifiers and returns remaining quota and reset time.
- The rate_limit decorator applies limits per endpoint or method, raises a structured error on exceedance, and attaches standard X-RateLimit-* headers.
- A placeholder decorator exists in auth decorators for Flask-Limiter integration.

```mermaid
flowchart TD
Enter(["Request"]) --> BuildKey["Build rate limit key"]
BuildKey --> CheckWindow{"Window expired?"}
CheckWindow --> |Yes| ResetCount["Reset count to 1"]
CheckWindow --> |No| CountCheck{"Count >= max?"}
CountCheck --> |Yes| Deny["Deny and set Retry-After"]
CountCheck --> |No| Allow["Allow and increment count"]
ResetCount --> Allow
Allow --> Headers["Attach X-RateLimit-* headers"]
Deny --> Headers
Headers --> Exit(["Response"])
```

**Diagram sources**
- [rate_limiting.py:18-101](file://app/utils/rate_limiting.py#L18-L101)
- [rate_limiting.py:106-170](file://app/utils/rate_limiting.py#L106-L170)

**Section sources**
- [rate_limiting.py:18-188](file://app/utils/rate_limiting.py#L18-L188)
- [decorators.py:595-620](file://app/auth/decorators.py#L595-L620)

### Account Lockout and PIN Security
- Mobile PIN verification enforces lockout by checking locked_until timestamps and failed attempts. On failure, it persists counters; on success, it proceeds. If no PIN is set, it falls back to password verification.

```mermaid
sequenceDiagram
participant Client as "Mobile Client"
participant API as "mobile_api.py"
participant DB as "User Model"
Client->>API : Submit current_pin or password
API->>DB : Load user with row lock
DB-->>API : User record
API->>API : Check locked_until > now?
alt Locked
API-->>Client : 423 pin_locked
else Not Locked
API->>DB : verify_transaction_pin(current_pin)
alt Invalid
API->>DB : Increment failed attempts
API-->>Client : 403 invalid/locked
else Valid
API-->>Client : Proceed
end
end
```

**Diagram sources**
- [mobile_api.py:3122-3144](file://app/auth/mobile_api.py#L3122-L3144)

**Section sources**
- [mobile_api.py:3122-3144](file://app/auth/mobile_api.py#L3122-L3144)

### Input Validation, SQL Injection Prevention, and Data Sanitization
- sanitize_input removes null bytes, control characters, HTML tags, and basic SQL injection patterns. It can restrict to an allowlist of characters.
- Core validators normalize typed settings and validate coordinates using existing transport validators.

```mermaid
flowchart TD
In(["Input String"]) --> StripNull["Remove null bytes"]
StripNull --> StripCtrl["Strip control chars"]
StripCtrl --> StripHTML["Remove HTML tags"]
StripHTML --> SQLFilter["Remove SQL keywords/comments/terminators"]
SQLFilter --> Allowlist{"Allowed chars specified?"}
Allowlist --> |Yes| FilterAllowed["Filter to allowed chars"]
Allowlist --> |No| Return["Return stripped string"]
FilterAllowed --> Return
```

**Diagram sources**
- [security.py:318-356](file://app/utils/security.py#L318-L356)
- [core_validators.py:29-121](file://app/core/validators.py#L29-L121)

**Section sources**
- [security.py:318-356](file://app/utils/security.py#L318-L356)
- [core_validators.py:29-121](file://app/core/validators.py#L29-L121)

### XSS Protection and Content Security Policy
- CSP is enforced via per-request nonces injected into templates and headers. Strict mode toggles stricter directives while report-only logs violations. Attribute handlers remain permitted only where explicitly allowed.
- Tests assert CSRF token refresh behavior and rejection of expired tokens.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant App as "Flask App"
participant Template as "Jinja Templates"
App->>App : Generate per-request nonce
App->>Template : Inject csp_nonce
Template-->>Browser : Render page with nonce in script-src
App-->>Browser : Response with CSP header (nonce-bound)
Note over Browser,App : Inline scripts without nonce are blocked in strict mode
```

**Diagram sources**
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3051-3066](file://app/__init__.py#L3051-L3066)
- [test_driver_location_csrf_refresh.py:64-122](file://tests/test_driver_location_csrf_refresh.py#L64-L122)

**Section sources**
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)
- [test_driver_location_csrf_refresh.py:64-122](file://tests/test_driver_location_csrf_refresh.py#L64-L122)

### Security Middleware and CSRF Handling
- CSRF validation utility integrates with Flask-WTF and supports token retrieval from form, header, or cookie.
- Application-level error handling maps CSRF exceptions to structured JSON responses and clears sessions on expiration.

```mermaid
flowchart TD
Req(["Incoming Request"]) --> HasToken{"CSRF token present?"}
HasToken --> |No| Missing["Raise ValidationError 'missing'"]
HasToken --> |Yes| Validate["Validate against secret"]
Validate --> |Invalid| ExpiredOrInvalid["Map to 'expired'/'invalid'"]
Validate --> |Valid| Continue["Proceed to handler"]
ExpiredOrInvalid --> HandleError["Return structured error JSON"]
```

**Diagram sources**
- [security.py:370-397](file://app/utils/security.py#L370-L397)
- [__init__.py:3034-3049](file://app/__init__.py#L3034-L3049)

**Section sources**
- [security.py:370-397](file://app/utils/security.py#L370-L397)
- [__init__.py:3034-3049](file://app/__init__.py#L3034-L3049)

### Security Decorators and Custom Validators
- Authorization decorators enforce login, role, org-scoped role, permission, admin, owner-only, wallet access, audit access, verified status, profile completion, and moderation capabilities. They log denied access and flash messages consistently.
- Registration and password validators enforce username constraints, reserved names, password strength, and email validation pipeline.

```mermaid
classDiagram
class AuthDecorators {
+require_role(*roles)
+require_org_role(*roles)
+require_permission(permission, org_scoped)
+admin_required()
+owner_only()
+require_wallet_access()
+require_audit_access(required_permission)
+require_verified()
+require_profile_completion()
+require_moderator_role()
+can_moderate_content(content_type)
}
class AuthValidators {
+validate_password_strength(password)
+validate_registration(username, password, email)
+validate_security_answer(answer)
}
AuthDecorators --> AuthValidators : "uses during registration flows"
```

**Diagram sources**
- [decorators.py:260-800](file://app/auth/decorators.py#L260-L800)
- [validators.py:8-63](file://app/auth/validators.py#L8-L63)

**Section sources**
- [decorators.py:260-800](file://app/auth/decorators.py#L260-L800)
- [validators.py:8-63](file://app/auth/validators.py#L8-L63)

### Owner MFA and Recent Proof Requirements
- owner_mfa_required reads persisted SystemConfig with fallback to environment and fails closed in production if storage is unavailable.
- recent_owner_totp_proof and recent_session_mfa_proof enforce time-bounded MFA proofs stored in session, with separate semantics for TOTP vs backup codes.
- TOTP proof fingerprinting ensures the recorded proof matches the exact secret used.

```mermaid
flowchart TD
Start(["Owner Policy Check"]) --> ReadConfig["Read SystemConfig REQUIRE_OWNER_MFA"]
ReadConfig --> Stored{"Stored value present?"}
Stored --> |No| UseFallback["Use environment fallback"]
Stored --> |Yes| ParseValue["Parse boolean value"]
UseFallback --> Decide["Return effective policy"]
ParseValue --> Decide
Decide --> ProdCheck{"Production and read failed?"}
ProdCheck --> |Yes| FailClosed["Fail closed (require MFA)"]
ProdCheck --> |No| LogAndFallback["Log exception and use fallback"]
```

**Diagram sources**
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [security_policy.py:52-74](file://app/auth/security_policy.py#L52-L74)
- [security_policy.py:78-101](file://app/auth/security_policy.py#L78-L101)
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)

**Section sources**
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)

## Dependency Analysis
- Password policy depends on Werkzeug hashing and Flask session/context.
- Security utilities depend on cryptography libraries and Flask context; they provide encryption, hashing, token generation, and CSRF validation.
- Rate limiting is independent but integrated via decorators and response headers.
- Authorization decorators depend on Flask-Login, database session, and helper modules for roles and permissions.
- Application bootstrap wires CSP, CSRF error mapping, and nonce injection.

```mermaid
graph LR
PP["password_policy.py"] --> WZ["Werkzeug hash"]
PP --> FL["Flask session/context"]
SEC["security.py"] --> CRYPTO["cryptography"]
SEC --> FL
RL["rate_limiting.py"] --> DEC["decorators.py"]
DEC --> FL
DEC --> DB["DB session"]
APP["app/__init__.py"] --> FL
APP --> SEC
APP --> RL
```

**Diagram sources**
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)
- [security.py:1-573](file://app/utils/security.py#L1-L573)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

**Section sources**
- [password_policy.py:1-156](file://app/auth/password_policy.py#L1-L156)
- [security.py:1-573](file://app/utils/security.py#L1-L573)
- [rate_limiting.py:1-188](file://app/utils/rate_limiting.py#L1-L188)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [__init__.py:1005-1029](file://app/__init__.py#L1005-L1029)
- [__init__.py:3034-3071](file://app/__init__.py#L3034-L3071)

## Performance Considerations
- Rate limiting uses in-memory store suitable for development; production should use Redis-backed storage to avoid process-local limits and ensure cross-worker consistency.
- PBKDF2 iterations are high; ensure CPU capacity and consider tuning based on hardware benchmarks.
- CSP nonce generation and header injection add minimal overhead per request.
- Fresh user loading for sensitive operations adds DB round-trips; cache judiciously and keep hot paths efficient.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- CSRF failures:
  - Map exceptions to structured JSON with codes such as csrf_expired, csrf_missing, and csrf_invalid.
  - Ensure client-side code refreshes tokens via the dedicated endpoint and includes headers correctly.
- Rate limit exceeded:
  - Inspect X-RateLimit-Remaining and Retry-After headers; adjust limits per endpoint sensitivity.
- Owner MFA policy issues:
  - Verify SystemConfig persistence and environment variables; confirm fail-closed behavior in production.
- Password policy prompts:
  - Confirm enforce_password_policy is applied to sensitive routes and that password_changed_at is updated after changes.

**Section sources**
- [__init__.py:3034-3049](file://app/__init__.py#L3034-L3049)
- [rate_limiting.py:78-101](file://app/utils/rate_limiting.py#L78-L101)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [password_policy.py:128-156](file://app/auth/password_policy.py#L128-L156)

## Conclusion
The application implements layered security controls spanning password policies, strong hashing, rate limiting, account lockout, input sanitization, CSRF validation, and CSP enforcement. Route-level decorators centralize authorization, while shared utilities provide reusable cryptographic and validation primitives. For production hardening, ensure Redis-backed rate limiting, robust secret management, and continuous testing of CSP and CSRF behaviors. Regular vulnerability scanning and incident response playbooks should complement these technical controls.

[No sources needed since this section summarizes without analyzing specific files]