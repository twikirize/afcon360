# Authentication & Identity System

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [decorators.py](file://app/auth/decorators.py)
- [services.py](file://app/auth/services.py)
- [tokens.py](file://app/auth/tokens.py)
- [session_management.py](file://app/auth/session_management.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [context.py](file://app/auth/context.py)
- [policy.py](file://app/auth/policy.py)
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
This document explains the authentication and identity system for user registration, login, session management, email and phone verification, OTP flows, MFA setup, role-based access control, organization workspace context switching, JWT-style signed tokens, security decorators, CSRF protection, rate limiting, brute-force prevention, and account deletion workflows. It focuses on how Flask-Login integrates with application services, how authorization is enforced through decorators and policy checks, and how workspaces are resolved per user.

## Project Structure
The authentication subsystem lives under `app/auth` and is organized into thin route handlers, service orchestration, token utilities, OTP storage and delivery, session helpers, email verification state, phone verification coordination, context resolution, and authorization policy.

```mermaid
graph TB
subgraph "Auth Routes"
R["auth/routes.py"]
end
subgraph "Auth Services"
S["auth/services.py"]
T["auth/tokens.py"]
O["auth/otp_service.py"]
P["auth/phone_verification.py"]
E["auth/email_verification_service.py"]
SM["auth/session_management.py"]
end
subgraph "Authorization"
D["auth/decorators.py"]
C["auth/context.py"]
POL["auth/policy.py"]
end
R --> S
R --> D
R --> C
R --> E
R --> P
S --> T
S --> O
S --> SM
P --> O
D --> POL
D --> C
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [otp_service.py:1-800](file://app/auth/otp_service.py#L1-L800)
- [phone_verification.py:1-443](file://app/auth/phone_verification.py#L1-L443)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1-800](file://app/auth/context.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [otp_service.py:1-800](file://app/auth/otp_service.py#L1-L800)
- [phone_verification.py:1-443](file://app/auth/phone_verification.py#L1-L443)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1-800](file://app/auth/context.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

## Core Components
- Registration and signup verification: routes accept form data, validate inputs, enforce owner-controlled email verification requirements, create pending registrations, and finalize accounts after OTP confirmation.
- Login and MFA: credentials are verified, failed attempts are tracked, lockout logic is applied, and MFA (TOTP or SMS OTP) is required when enabled.
- Email verification: magic-link and code-based verification use purpose-bound signed tokens and a canonical timestamp source of truth.
- Phone verification: owner-configurable transport (SMS or email fallback), hashed OTP storage, and verification flags updated atomically.
- Session management: secure creation, rotation, integrity validation, timeout handling, and server-side session tracking.
- Authorization: decorators enforce roles, org-scoped roles, permissions, admin/owner-only access, wallet access, audit access, and profile completion.
- Context switching: canonical resolution of personal, platform, organization, event, driver, and accommodation host contexts with safe URL mapping.
- Tokens: purpose-bound, time-limited signed tokens for email verification and password reset.

**Section sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [email_verification_service.py:18-164](file://app/auth/email_verification_service.py#L18-L164)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [decorators.py:53-544](file://app/auth/decorators.py#L53-L544)
- [context.py:19-800](file://app/auth/context.py#L19-L800)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)

## Architecture Overview
The auth layer separates concerns across routes, services, and policy. Routes handle HTTP concerns and delegate to services; services orchestrate domain operations and emit audit events; policy and decorators centralize authorization decisions. Context resolution provides a unified workspace model that drives navigation and permission scoping.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth/routes.py"
participant Services as "auth/services.py"
participant Tokens as "auth/tokens.py"
participant OTP as "auth/otp_service.py"
participant Policy as "auth/policy.py"
participant Context as "auth/context.py"
Client->>Routes : POST /register
Routes->>Services : register_user(...)
Services-->>Routes : User created or pending
Routes->>Tokens : generate_email_token(...)
Tokens-->>Routes : Signed token
Routes->>OTP : send_email_otp_checked(...)
OTP-->>Routes : Delivery result
Client->>Routes : GET /verify-signup
Routes->>Services : verify_pending_registration(...)
Services-->>Routes : Account created or error
Client->>Routes : POST /login
Routes->>Services : authenticate_user(...)
Services->>OTP : get_user_mfa_method(...)
Services-->>Routes : AuthResult + payload
Routes->>Context : resolve_default_context(user)
Context-->>Routes : Workspace landing URL
Routes->>Policy : can(user, permission)
Policy-->>Routes : True/False
```

**Diagram sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [context.py:746-800](file://app/auth/context.py#L746-L800)
- [policy.py:52-103](file://app/auth/policy.py#L52-L103)

## Detailed Component Analysis

### Registration and Signup Verification
Registration enforces input length limits, optional email requirement based on configuration, and security question fallback when no email is provided. When email verification is required, a pending registration record is created and an OTP is sent via email. The verification endpoint finalizes the account only after OTP success.

```mermaid
flowchart TD
Start([Register Entry]) --> Validate["Validate username/password/email/security fields"]
Validate --> CheckEmailReq{"Email verification required?"}
CheckEmailReq --> |Yes| Pending["Create pending registration<br/>Store token in session"]
Pending --> SendOTP["Send OTP via email"]
SendOTP --> RedirectVerify["Redirect to verify-signup"]
CheckEmailReq --> |No| CreateAccount["Create user, assign default role,<br/>create profile"]
CreateAccount --> Success(["Redirect to login"])
RedirectVerify --> VerifyPOST["Submit 6-digit code"]
VerifyPOST --> VerifyCheck{"Code valid?"}
VerifyCheck --> |Yes| Finalize["Finalize account and mark verified"]
Finalize --> Success
VerifyCheck --> |No| Retry["Show remaining attempts"]
```

**Diagram sources**
- [routes.py:361-627](file://app/auth/routes.py#L361-L627)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

**Section sources**
- [routes.py:361-627](file://app/auth/routes.py#L361-L627)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

### Login, Brute-Force Prevention, and MFA
Login validates credentials, tracks failed attempts, applies temporary lockouts, resets counters on success, and enforces MFA when enabled. For TOTP, the client supplies a current code; for SMS, an OTP is generated and stored. Successful login creates a server session and resolves the default workspace.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth/routes.py"
participant Services as "auth/services.py"
participant OTP as "auth/otp_service.py"
participant Sessions as "auth/services.py"
participant Context as "auth/context.py"
Client->>Routes : POST /login
Routes->>Services : authenticate_user(identifier, password)
Services->>Services : Check inactive/locked/bad password
alt MFA enabled
Services->>OTP : get_user_mfa_method(user_id)
alt TOTP
Services-->>Routes : MFA_REQUIRED + method
else SMS
Services->>OTP : store_otp(..., purpose="2fa_login")
Services-->>Routes : MFA_REQUIRED + method
end
else No MFA
Services->>Sessions : start_server_session(user.public_id, ip, ua)
Services-->>Routes : SUCCESS + session_id
end
Routes->>Context : resolve_default_context(user)
Context-->>Routes : Landing URL
```

**Diagram sources**
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)
- [context.py:746-800](file://app/auth/context.py#L746-L800)

**Section sources**
- [services.py:180-223](file://app/auth/services.py#L180-L223)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)
- [context.py:746-800](file://app/auth/context.py#L746-L800)

### Email Verification and Password Reset Tokens
Email verification uses purpose-bound signed tokens with optional nonces and expiry. A canonical service ensures consistent read/write of verification state. Password reset tokens include issuance time to compare against last reset timestamps.

```mermaid
flowchart TD
A["generate_email_token(uid, nonce)"] --> B["URLSafeTimedSerializer.dumps(payload)"]
B --> C["verify_email_token(token, max_age)"]
C --> D{"purpose == 'verify'?"}
D --> |Yes| E["Return payload"]
D --> |No| F["Return None"]
G["verify_email(token)"] --> H["Load user by uid"]
H --> I["Nonce check if present"]
I --> J["Mark verified via EmailVerificationService"]
J --> K["Emit user.verified"]
```

**Diagram sources**
- [tokens.py:17-44](file://app/auth/tokens.py#L17-L44)
- [email_verification_service.py:18-164](file://app/auth/email_verification_service.py#L18-L164)
- [services.py:543-582](file://app/auth/services.py#L543-L582)

**Section sources**
- [tokens.py:1-44](file://app/auth/tokens.py#L1-L44)
- [email_verification_service.py:18-164](file://app/auth/email_verification_service.py#L18-L164)
- [services.py:543-582](file://app/auth/services.py#L543-L582)

### Phone Verification Flow
Phone verification supports owner-selected transport (SMS or email). OTPs are hashed and stored with TTL. On success, both user and profile verification flags are updated atomically. Moderators can regenerate codes securely when enabled.

```mermaid
flowchart TD
Start([Request Code]) --> Validate["Validate phone and verified email"]
Validate --> StoreOTP["Generate OTP and store hashed OTP with TTL"]
StoreOTP --> Transport{"Transport = SMS?"}
Transport --> |Yes| SendSMS["Send SMS via provider"]
Transport --> |No| SendEmail["Send email OTP with link"]
SendSMS --> Result["Delivery result"]
SendEmail --> Result
Result --> Verify["Submit code"]
Verify --> Check["Verify hashed OTP"]
Check --> Update["Set phone_verified flags on user/profile"]
Update --> Done([Success])
```

**Diagram sources**
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)
- [otp_service.py:110-176](file://app/auth/otp_service.py#L110-L176)

**Section sources**
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)
- [otp_service.py:110-176](file://app/auth/otp_service.py#L110-L176)

### Session Management and Security
Session creation includes metadata, timeouts, integrity checks, and rotation. Server sessions are tracked and revoked on sensitive actions like password changes. Session fixation is mitigated by rotating the session ID post-login.

```mermaid
classDiagram
class SessionManager {
+get_session_timeout(user) int
+is_session_expired() bool
+should_rotate_session() bool
+rotate_session_id() void
+create_secure_session(user, remember_me) void
+validate_session_integrity() bool
+invalidate_session(reason) void
}
```

**Diagram sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)

**Section sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [services.py:611-646](file://app/auth/services.py#L611-L646)

### Role-Based Access Control and Authorization Decorators
Decorators provide layered authorization: global roles, org-scoped roles, capability permissions, admin/owner-only gates, wallet access, audit access, and profile completion. They log denials and integrate with Flask-Login and policy checks.

```mermaid
classDiagram
class Decorators {
+require_role(*roles)
+require_org_role(*roles)
+require_permission(permission, org_scoped)
+admin_required
+owner_only
+require_wallet_access
+require_audit_access(required_permission)
+require_verified
+require_profile_completion
+require_moderator_role
+require_admin_or_moderator
+require_super_admin_or_admin
+can_moderate_content(content_type)
}
class Policy {
+can(user, permission, org_id)
+can_in_context(user, permission, context)
}
Decorators --> Policy : "delegates permission checks"
```

**Diagram sources**
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-103](file://app/auth/policy.py#L52-L103)

**Section sources**
- [decorators.py:53-544](file://app/auth/decorators.py#L53-L544)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

### Organization Workspace Management and Context Switching
Context resolution computes eligible workspaces from global roles, organization memberships, event roles, driver profiles, and host capabilities. It maps each context to a workspace URL and supports request-local overrides without mutating session state. Default context selection prefers privileged platform roles when available.

```mermaid
flowchart TD
A["get_available_contexts(user)"] --> B["Personal"]
A --> C["Platform (global roles)"]
A --> D["Organisation (memberships)"]
A --> E["Event (roles + ownership)"]
A --> F["Driver (profile)"]
A --> G["Accommodation Host (identity + org)"]
H["resolve_default_context(user)"] --> I["Pick highest-priority context"]
I --> J["workspace_url"]
```

**Diagram sources**
- [context.py:308-610](file://app/auth/context.py#L308-L610)
- [context.py:746-800](file://app/auth/context.py#L746-L800)

**Section sources**
- [context.py:19-800](file://app/auth/context.py#L19-L800)

### OTP Service and Storage
OTP generation uses cryptographically secure randomness. Stored values are HMAC-SHA256 hashes keyed by a pepper. Verification performs constant-time comparison and atomic consumption to prevent replay. Multi-channel delivery supports email, SMS, and WhatsApp with retries and dev fallback behavior.

```mermaid
flowchart TD
Gen["generate_otp(length)"] --> Hash["_hash_otp(otp)"]
Hash --> Store["store_otp(identifier, otp_hash, purpose, ttl)"]
Store --> Deliver["send_email_otp_checked(...) or send_sms_otp(...)"]
Deliver --> Verify["verify_otp(identifier, otp, purpose)"]
Verify --> Compare["verify_otp_hash(otp, stored_hash)"]
Compare --> Consume["store_compare_and_delete(cache_key, stored_hash)"]
```

**Diagram sources**
- [otp_service.py:34-176](file://app/auth/otp_service.py#L34-L176)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)

**Section sources**
- [otp_service.py:34-176](file://app/auth/otp_service.py#L34-L176)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)

### Security Decorators and Route Protection Examples
- Protect routes with `@login_required` followed by `@require_role`, `@require_org_role`, or `@require_permission`.
- Use `@admin_required` or `@owner_only` for sensitive administrative endpoints.
- Enforce wallet module availability and capability with `@require_wallet_access`.
- Gate audit views with `@require_audit_access`.
- Require verified accounts or completed profiles using `@require_verified` and `@require_profile_completion`.

**Section sources**
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)

### CSRF Protection, Rate Limiting, and Brute-Force Prevention
- CSRF tokens are generated and stored in the session for forms.
- Rate limiting is applied at route level using Flask-Limiter decorators.
- Brute-force prevention tracks failed login attempts, increments counters, and locks accounts temporarily until cooldown expires.

**Section sources**
- [routes.py:346-354](file://app/auth/routes.py#L346-L354)
- [routes.py:361-363](file://app/auth/routes.py#L361-L363)
- [services.py:180-223](file://app/auth/services.py#L180-L223)

### Account Deletion Workflows
Account deletion is coordinated by dedicated services and guarded by deletion authorization to ensure compliance and auditability. Deletion guards authorize hard deletes within transactions, and related sessions are revoked where applicable.

**Section sources**
- [services.py:699-740](file://app/auth/services.py#L699-L740)

## Dependency Analysis
The auth subsystem depends on identity models, notification channels, cache-backed OTP storage, and policy helpers. Dependencies are intentionally lazy-loaded to avoid circular imports and to keep the auth package independent of feature modules.

```mermaid
graph LR
Routes["auth/routes.py"] --> Services["auth/services.py"]
Routes --> Decorators["auth/decorators.py"]
Routes --> Context["auth/context.py"]
Routes --> EmailSvc["auth/email_verification_service.py"]
Routes --> PhoneSvc["auth/phone_verification.py"]
Services --> Tokens["auth/tokens.py"]
Services --> OTP["auth/otp_service.py"]
Services --> Sessions["auth/services.py (server sessions)"]
PhoneSvc --> OTP
Decorators --> Policy["auth/policy.py"]
Decorators --> Context
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [otp_service.py:1-800](file://app/auth/otp_service.py#L1-L800)
- [phone_verification.py:1-443](file://app/auth/phone_verification.py#L1-L443)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1-800](file://app/auth/context.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [otp_service.py:1-800](file://app/auth/otp_service.py#L1-L800)
- [phone_verification.py:1-443](file://app/auth/phone_verification.py#L1-L443)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1-800](file://app/auth/context.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

## Performance Considerations
- Lazy imports reduce startup cost and avoid circular dependencies.
- OTP hashing and constant-time comparisons minimize timing side-channels.
- Rate limiting protects high-risk endpoints from abuse.
- Session rotation and integrity checks add minimal overhead while improving security posture.
- Context resolution queries live assignments once per request and caches results in session/request-local storage.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Registration fails due to missing security answer when email is not provided: ensure either email is supplied or security question and answer meet minimum length requirements.
- Signup OTP never arrives: check mail configuration; development mode logs OTPs and auto-verify links.
- Phone verification stuck: confirm email is verified first; review transport configuration and provider settings; moderators can regenerate codes when enabled.
- Login returns MFA required: verify TOTP secret enrollment or ensure SMS OTP was delivered and consumed.
- Session invalidation after password change: all sessions are revoked; require re-authentication.
- Permission denied despite role: verify active context and org-scoped permissions; ensure role rows are live and not deleted.

**Section sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)
- [services.py:611-646](file://app/auth/services.py#L611-L646)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)

## Conclusion
The authentication and identity system combines robust registration and verification flows, secure session handling, purpose-bound tokens, OTP storage and delivery, MFA enforcement, and centralized authorization via decorators and policy checks. Workspace context resolution unifies multi-role and multi-organization access patterns. Security controls such as CSRF tokens, rate limiting, and brute-force prevention protect critical endpoints. The design emphasizes fail-closed policies, auditability, and clear separation between routes, services, and policy.