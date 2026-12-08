# Session Management & Security

<cite>
**Referenced Files in This Document**
- [session_management.py](file://app/auth/session_management.py)
- [sessions.py](file://app/auth/sessions.py)
- [decorators.py](file://app/auth/decorators.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [security.py](file://app/utils/security.py)
- [__init__.py](file://app/__init__.py)
- [config.py](file://app/config.py)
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
This document explains the session management and security mechanisms for the application, focusing on Flask-Login integration, server-side session storage, CSRF protection, secure cookie configuration, role-based access control, MFA setup and verification, session rotation after authentication, logout procedures, and concurrent session management. It provides practical examples of protected routes, session middleware, and security policy enforcement with diagrams that map directly to source files.

## Project Structure
The session and security logic is primarily implemented under app/auth, with supporting utilities and application-wide hooks:

- app/auth/session_management.py — Secure session lifecycle, timeout, rotation, integrity checks, and a session validation decorator.
- app/auth/sessions.py — Server-side session records, device sessions, revocation helpers, and sliding expiry touch.
- app/auth/decorators.py — Route-level authorization decorators (role, org-role, permission, admin/owner/wallet/audit guards).
- app/auth/security_policy.py — Owner MFA policy reader and TOTP proof freshness checks.
- app/auth/routes.py — Authentication routes including MFA verification, owner MFA enrollment, and session fixation prevention.
- app/auth/services.py — Auth services, audit emission, 2FA verification flow, and server session creation.
- app/utils/security.py — CSRF validation helper and token generation utilities.
- app/__init__.py — Application bootstrap, CSP nonce injection, CSRF error handling, and device session sliding expiry hook.
- app/config.py — Session store type, cookie flags, and lifetime settings.

```mermaid
graph TB
A["Flask App<br/>app/__init__.py"] --> B["Auth Routes<br/>app/auth/routes.py"]
A --> C["Session Middleware<br/>app/auth/session_management.py"]
A --> D["Device Session Hooks<br/>app/auth/sessions.py"]
A --> E["Security Policy<br/>app/auth/security_policy.py"]
A --> F["CSRF Utilities<br/>app/utils/security.py"]
A --> G["Config<br/>app/config.py"]
B --> H["Auth Services<br/>app/auth/services.py"]
B --> I["Decorators<br/>app/auth/decorators.py"]
H --> J["Server Sessions<br/>app/auth/sessions.py"]
```

**Diagram sources**
- [__init__.py:3051-3092](file://app/__init__.py#L3051-L3092)
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [config.py:316-322](file://app/config.py#L316-L322)

**Section sources**
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [routes.py:1-200](file://app/auth/routes.py#L1-L200)
- [services.py:1-200](file://app/auth/services.py#L1-L200)
- [security.py:350-549](file://app/utils/security.py#L350-L549)
- [__init__.py:3050-3249](file://app/__init__.py#L3050-L3249)
- [config.py:316-322](file://app/config.py#L316-L322)

## Core Components
- Secure session manager with timeout, rotation, and integrity checks.
- Server-side session persistence and device session tracking with revocation and sliding expiry.
- Authorization decorators enforcing global roles, org-scoped roles, permissions, and feature gates.
- Owner MFA policy enforcement and TOTP proof freshness checks.
- CSRF validation and CSP nonce injection.
- Application hooks for device session sliding expiry and CSRF error handling.

**Section sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [__init__.py:3051-3092](file://app/__init__.py#L3051-L3092)

## Architecture Overview
The system combines Flask-Login with custom session management and server-side session records. After successful authentication, a server session record is created and stored in the database; device sessions are tracked separately with sliding expiry. CSRF tokens are validated via flask_wtf, and CSP nonces are injected per request. Role-based and permission-based decorators protect routes. Owner MFA policy is enforced centrally and can require recent TOTP proofs for sensitive operations.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask App<br/>app/__init__.py"
participant AuthRoutes as "Auth Routes<br/>app/auth/routes.py"
participant Services as "Auth Services<br/>app/auth/services.py"
participant Sessions as "Server Sessions<br/>app/auth/sessions.py"
participant SecPolicy as "Security Policy<br/>app/auth/security_policy.py"
participant Utils as "CSRF Utils<br/>app/utils/security.py"
Client->>Flask : POST /auth/login
Flask->>AuthRoutes : route handler
AuthRoutes->>Services : authenticate(identifier, password)
Services->>Sessions : start_server_session(user.public_id, ip, ua)
Sessions-->>Services : session_id
Services-->>AuthRoutes : success + session_id
AuthRoutes->>AuthRoutes : _rotate_session_id()
AuthRoutes-->>Client : redirect to dashboard
Client->>Flask : GET /protected
Flask->>Utils : validate_csrf(token)
Utils-->>Flask : valid
Flask->>SecPolicy : owner_mfa_required()
SecPolicy-->>Flask : true/false
Flask->>AuthRoutes : decorated view
AuthRoutes-->>Client : response
```

**Diagram sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [services.py:778-836](file://app/auth/services.py#L778-L836)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [security.py:370-397](file://app/utils/security.py#L370-L397)
- [__init__.py:3051-3092](file://app/__init__.py#L3051-L3092)

## Detailed Component Analysis

### Secure Session Lifecycle and Rotation
- Creation: create_secure_session initializes metadata such as creation time, last rotation, session ID, user agent hash, IP address, timeout minutes, and authentication flags.
- Expiration: is_session_expired compares session_created_at against configured SESSION_TIMEOUT_MINUTES.
- Rotation: should_rotate_session and rotate_session_id enforce periodic rotation to mitigate session fixation and hijacking.
- Integrity: validate_session_integrity checks user agent consistency and logs IP changes without immediate invalidation for mobile users.
- Time remaining: get_session_time_remaining returns expiration status and warning thresholds.
- Invalidation: invalidate_session clears session data; invalidate_all_user_sessions is a placeholder requiring Redis or DB-backed session store.

```mermaid
flowchart TD
Start(["Request"]) --> CheckAuth["Check 'authenticated' flag"]
CheckAuth --> |Missing| RedirectLogin["Redirect to login"]
CheckAuth --> |Present| CheckExpired{"is_session_expired?"}
CheckExpired --> |Yes| InvalidateAndRedirect["Invalidate session<br/>and redirect"]
CheckExpired --> |No| CheckIntegrity{"validate_session_integrity?"}
CheckIntegrity --> |Fail| InvalidateAndRedirect
CheckIntegrity --> |Pass| RotateCheck{"should_rotate_session?"}
RotateCheck --> |Yes| Rotate["rotate_session_id()"]
RotateCheck --> |No| Proceed["Proceed to route"]
Rotate --> Proceed
Proceed --> End(["Response"])
```

**Diagram sources**
- [session_management.py:46-88](file://app/auth/session_management.py#L46-L88)
- [session_management.py:117-166](file://app/auth/session_management.py#L117-L166)
- [session_management.py:175-209](file://app/auth/session_management.py#L175-L209)

**Section sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)

### Server-Side Session Storage and Device Sessions
- ServerSession model stores session_id, user_id, ip_address, user_agent, expires_at, and revocation state.
- start_server_session creates a server session record and audits creation.
- revoke_session and revoke_all_sessions_for_user manage revocation and auditing.
- Device sessions track long-lived login state with fingerprinting, absolute caps, and sliding expiry via touch_device_session.
- Revoke helpers log revocation events and update timestamps.

```mermaid
classDiagram
class ServerSession {
+string session_id
+string user_id
+string ip_address
+string user_agent
+datetime expires_at
+boolean is_revoked
}
class DeviceSession {
+string session_id
+integer user_id
+string device_id
+string ip
+string user_agent
+datetime expires_at
+datetime revoked_at
+string revoked_reason
}
class SessionsAPI {
+start_server_session(public_user_id, ip, ua, ttl_hours) string
+revoke_session(session_id, revoked_by_user_id) bool
+revoke_all_sessions_for_user(public_user_id) void
+start_device_session(user, ip, ua, ttl_days, device_id, device_name) string?
+revoke_device_session(session_id, user_id, reason) bool
+revoke_all_device_sessions_for_user(user_id, reason) int
+touch_device_session(session_id) bool
}
SessionsAPI --> ServerSession : "creates/revokes"
SessionsAPI --> DeviceSession : "creates/revokes/touches"
```

**Diagram sources**
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)

**Section sources**
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)

### CSRF Token Generation and Validation
- CSRF validation uses flask_wtf.validate_csrf, reading tokens from form fields, headers, or cookies.
- Application-level CSRF error handling maps exceptions to structured JSON responses and redirects to login when needed.
- CSP nonce injection ensures per-request nonces for inline scripts.

```mermaid
flowchart TD
Req["Incoming Request"] --> MethodCheck{"Method is POST/PUT/PATCH/DELETE?"}
MethodCheck --> |No| Skip["Skip CSRF check"]
MethodCheck --> |Yes| ExtractToken["Extract csrf_token from form/header/cookie"]
ExtractToken --> Validate["flask_wtf.validate_csrf(token)"]
Validate --> |Valid| Allow["Allow request"]
Validate --> |Invalid| HandleError["Map to error code<br/>and redirect if needed"]
```

**Diagram sources**
- [security.py:370-397](file://app/utils/security.py#L370-L397)
- [__init__.py:3034-3049](file://app/__init__.py#L3034-L3049)
- [__init__.py:3051-3066](file://app/__init__.py#L3051-L3066)

**Section sources**
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [__init__.py:3034-3066](file://app/__init__.py#L3034-L3066)

### Session Fixation Prevention and Secure Cookie Configuration
- Session fixation prevention: _rotate_session_id regenerates the Flask session SID after successful authentication to prevent pre-login attacker-supplied session IDs from persisting.
- Secure cookies: SESSION_COOKIE_HTTPONLY is enabled; SESSION_COOKIE_SAMESITE defaults to Strict; SESSION_TYPE is Redis; PERMANENT_SESSION_LIFETIME is set.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Auth as "Auth Routes<br/>_rotate_session_id()"
participant Flask as "Flask Session Interface"
Client->>Auth : POST /auth/login (credentials)
Auth->>Auth : verify credentials
Auth->>Flask : interface.regenerate(session)
Flask-->>Auth : new session SID
Auth-->>Client : redirect to dashboard
```

**Diagram sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [config.py:316-322](file://app/config.py#L316-L322)

**Section sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [config.py:316-322](file://app/config.py#L316-L322)

### Security Decorators for Route Protection and RBAC
- require_role enforces global roles with fallback to dynamic transport permissions; owner/super_admin bypass checks.
- require_org_role enforces org-scoped roles and aborts if org_id is missing.
- require_permission checks capability strings with optional org scoping.
- admin_required and owner_only restrict access to privileged roles.
- require_wallet_access checks module enablement and wallet.view permission.
- require_audit_access enforces auditor/compliance roles or specific permissions.
- require_verified and require_profile_completion gate features based on verification and profile completion.

```mermaid
flowchart TD
Entry(["Route Entry"]) --> ResolveUser["_get_current_user()"]
ResolveUser --> HasUser{"User present?"}
HasUser --> |No| Deny["Flash + redirect to login"]
HasUser --> |Yes| ApplyDecorators["Apply @require_role/@require_org_role/@require_permission/etc."]
ApplyDecorators --> CheckResult{"All checks pass?"}
CheckResult --> |No| Abort403["Abort 403 with flash"]
CheckResult --> |Yes| ExecuteView["Execute view function"]
```

**Diagram sources**
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)

**Section sources**
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)

### MFA Setup and Verification
- MFA verification supports TOTP and backup codes; it updates last_used and records TOTP proof bound to the exact secret.
- Owner MFA policy is read from SystemConfig with production fail-closed behavior.
- Recent TOTP proof checks ensure high-impact actions require fresh authenticator codes.
- Mobile MFA challenges are stored in Redis with TTL and support SMS placeholders.

```mermaid
sequenceDiagram
participant User as "User"
participant Routes as "Auth Routes<br/>_verify_mfa_token"
participant Policy as "Security Policy<br/>recent_owner_totp_proof"
participant Store as "SystemConfig"
User->>Routes : Submit TOTP/backup code
Routes->>Routes : Verify TOTP or backup code
Routes->>Store : record_totp_proof(secret, verified_at)
Routes-->>User : success
User->>Policy : Check recent_owner_totp_proof()
Policy->>Store : Read mfa_totp_verified : {user.public_id}
Policy-->>User : true/false
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:52-101](file://app/auth/security_policy.py#L52-L101)
- [security_policy.py:104-119](file://app/auth/security_policy.py#L104-L119)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [services.py:778-836](file://app/auth/services.py#L778-L836)

### Session Rotation After Authentication and Logout Procedures
- After successful authentication, _rotate_session_id regenerates the session SID to prevent fixation.
- Logout procedures revoke server sessions and device sessions, clear session keys, and redirect to login.
- Mobile logout revokes both device and server sessions and marks mobile session as revoked.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Auth as "Auth Routes<br/>logout"
participant Svc as "Auth Services<br/>revoke_session"
participant Dev as "Sessions API<br/>revoke_device_session"
Client->>Auth : POST /auth/logout
Auth->>Svc : revoke_session(server_session_id)
Auth->>Dev : revoke_device_session(device_session_id, reason="logout")
Auth->>Auth : Clear session keys
Auth-->>Client : redirect to login
```

**Diagram sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [services.py:1-200](file://app/auth/services.py#L1-L200)
- [sessions.py:62-110](file://app/auth/sessions.py#L62-L110)

**Section sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [services.py:1-200](file://app/auth/services.py#L1-L200)
- [sessions.py:62-110](file://app/auth/sessions.py#L62-L110)

### Concurrent Session Management
- Server sessions are persisted with unique IDs and revocation flags; all sessions for a user can be revoked.
- Device sessions include sliding expiry with throttled touches and absolute caps; revocation supports single or all-device revocation.
- Application hook touch_device_session extends device sessions on authenticated requests, throttled to ~1/hour.

```mermaid
flowchart TD
AuthReq["Authenticated Request"] --> TouchHook["before_request touch_device_session()"]
TouchHook --> ThrottleCheck{"Last touch > 1 hour ago?"}
ThrottleCheck --> |No| NoUpdate["No DB write"]
ThrottleCheck --> |Yes| ExtendExpiry["Extend expires_at up to 90-day cap"]
ExtendExpiry --> Commit["Commit session update"]
NoUpdate --> Continue["Continue request"]
Commit --> Continue
```

**Diagram sources**
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)
- [__init__.py:3068-3092](file://app/__init__.py#L3068-L3092)

**Section sources**
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)
- [__init__.py:3068-3092](file://app/__init__.py#L3068-L3092)

## Dependency Analysis
- SessionManager depends on Flask session, current_app, request, and uuid/hashlib; integrates with KYC tier calculation for dynamic timeouts.
- ServerSession and device session functions depend on SQLAlchemy models and audit service for logging.
- Decorators depend on Flask-Login current_user, g.current_user, and policy helpers for role and permission checks.
- Security policy reads SystemConfig and validates TOTP proof timestamps.
- CSRF validation delegates to flask_wtf; application handles errors and injects CSP nonces.
- Config sets session store type, cookie flags, and lifetime.

```mermaid
graph TB
SM["SessionManager<br/>session_management.py"] --> FL["Flask session/request"]
SM --> KYC["KYC tier calc"]
SS["ServerSession<br/>sessions.py"] --> DB["SQLAlchemy"]
SS --> AUD["AuditService"]
DEC["Decorators<br/>decorators.py"] --> FLLOGIN["Flask-Login"]
DEC --> POL["Policy helpers"]
SP["Security Policy<br/>security_policy.py"] --> SYS["SystemConfig"]
CSRF["CSRF Utils<br/>security.py"] --> WTF["flask_wtf"]
APP["App Bootstrap<br/>__init__.py"] --> CSRF
APP --> TOUCH["touch_device_session"]
CFG["Config<br/>config.py"] --> APP
```

**Diagram sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [__init__.py:3051-3092](file://app/__init__.py#L3051-L3092)
- [config.py:316-322](file://app/config.py#L316-L322)

**Section sources**
- [session_management.py:15-230](file://app/auth/session_management.py#L15-L230)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:53-800](file://app/auth/decorators.py#L53-L800)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [security.py:358-397](file://app/utils/security.py#L358-L397)
- [__init__.py:3051-3092](file://app/__init__.py#L3051-L3092)
- [config.py:316-322](file://app/config.py#L316-L322)

## Performance Considerations
- Session rotation and integrity checks are lightweight but should be applied judiciously; rotation occurs periodically based on session age.
- Device session touching is throttled to avoid frequent writes; absolute caps prevent unbounded extension.
- CSRF validation delegates to flask_wtf; ensure tokens are refreshed for long-lived pages to avoid expiry rejections.
- Owner MFA policy reads SystemConfig; caching at the application level reduces DB load.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- CSRF failures: Map exceptions to structured error codes and redirect to login; ensure tokens are refreshed via /api/csrf-token when needed.
- Session fixation: Confirm _rotate_session_id is called after successful authentication; verify session_interface.regenerate is available.
- MFA issues: Ensure pyotp is installed; verify TOTP secrets are encrypted after first successful use; check recent TOTP proof timestamps for high-impact actions.
- Concurrent sessions: Use revoke_session and revoke_device_session to terminate sessions; monitor audit logs for revocation events.

**Section sources**
- [__init__.py:3034-3049](file://app/__init__.py#L3034-L3049)
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [sessions.py:62-110](file://app/auth/sessions.py#L62-L110)

## Conclusion
The application implements robust session management and security mechanisms: secure session creation and rotation, server-side session persistence, CSRF validation, secure cookie configuration, role-based and permission-based route protection, MFA setup and verification, and comprehensive logout and session revocation procedures. These components work together to prevent session fixation and hijacking, enforce security policies, and support concurrent session management with sliding expiry and audit trails.

[No sources needed since this section summarizes without analyzing specific files]