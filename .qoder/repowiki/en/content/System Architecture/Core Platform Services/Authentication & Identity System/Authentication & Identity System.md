# Authentication & Identity System

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [decorators.py](file://app/auth/decorators.py)
- [services.py](file://app/auth/services.py)
- [tokens.py](file://app/auth/tokens.py)
- [sessions.py](file://app/auth/sessions.py)
- [password_policy.py](file://app/auth/password_policy.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [helpers.py](file://app/auth/helpers.py)
- [policy.py](file://app/auth/policy.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [roles.py](file://app/auth/roles.py)
- [otp_service.py](file://app/auth/otp_service.py)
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
This document explains the authentication and identity system with a focus on user registration, login flows, role-based access control, session management, and security policies. It covers credential validation, token generation, session handling, authorization decorators, user model structure, organization hierarchy, role assignments, permission inheritance, password policies, MFA implementation, email and phone verification, account lifecycle management, CSRF protection, rate limiting, brute-force protection, audit logging, troubleshooting, and performance optimization.

## Project Structure
The authentication subsystem is organized around Flask blueprints, services, helpers, and policy modules:
- Routes handle HTTP endpoints for registration, verification, login, logout, password reset, and MFA.
- Services implement business logic such as registration, authentication, email verification, password reset, and role assignment.
- Decorators enforce route-level authorization (role, org-role, permission, wallet, audit).
- Helpers provide stateless role and permission checks and context utilities.
- Policy centralizes capability resolution and convenience wrappers.
- Security policy reads owner-MFA requirements and recent TOTP proofs.
- Roles define global and organization-scoped roles and their permissions.
- OTP service manages secure one-time codes across channels.
- Tokens generate purpose-bound, time-limited signed tokens.
- Sessions manage server-side sessions and device sessions.

```mermaid
graph TB
Client["Client"] --> AuthRoutes["Auth Routes<br/>register, verify, login, mfa"]
AuthRoutes --> AuthServices["Auth Services<br/>register_user, authenticate_user"]
AuthRoutes --> OTPService["OTP Service"]
AuthRoutes --> EmailVerification["Email Verification Service"]
AuthRoutes --> TokenGen["Token Utilities"]
AuthRoutes --> SessionMgr["Session Manager"]
RoutesDecorators["Route Decorators"] --> Policy["Policy API"]
Policy --> Helpers["Role & Permission Helpers"]
Helpers --> Roles["Roles & Permissions"]
SecurityPolicy["Security Policy"] --> RoutesDecorators
```

**Diagram sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [otp_service.py:22-176](file://app/auth/otp_service.py#L22-L176)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [tokens.py:17-43](file://app/auth/tokens.py#L17-L43)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

**Section sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)
- [otp_service.py:22-176](file://app/auth/otp_service.py#L22-L176)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [tokens.py:17-43](file://app/auth/tokens.py#L17-L43)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

## Core Components
- Registration flow: validates inputs, enforces email verification toggle, supports pending registration with OTP, creates user, assigns default role, and emits audit events.
- Login flow: authenticates credentials, handles lockout, optional MFA (TOTP or SMS), starts server session, and records audit events.
- Email verification: single source of truth via EmailVerificationService; magic-link and code-based verification; resend and keep-alive support.
- Phone verification: OTP-based verification using configured transport; interim behavior documented when SMS delivery is disabled.
- Password reset: token generation and confirmation with session revocation on change.
- Role-based access control: global and org-scoped roles, permission checks, owner bypass, active role context, and dynamic transport permissions fallback.
- Session management: server sessions with TTL, device sessions with sliding expiry, revocation, and audit logging.
- Security policies: owner MFA requirement, recent TOTP proof enforcement, and safe defaults in production.
- Password policy: strength rules, expiration, and helper decorator.

**Section sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [otp_service.py:22-176](file://app/auth/otp_service.py#L22-L176)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [password_policy.py:14-156](file://app/auth/password_policy.py#L14-L156)

## Architecture Overview
The layered architecture separates concerns:
- Presentation layer: Flask routes render templates and JSON responses.
- Authorization layer: decorators enforce login, role, org-role, and permission checks.
- Business logic layer: services orchestrate registration, authentication, verification, and role management.
- Security layer: tokens, OTP, sessions, and security policy ensure secure operations.
- Data layer: models and repositories store users, roles, memberships, sessions, and audit logs.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant S as "Auth Services"
participant O as "OTP Service"
participant E as "Email Verification Service"
participant T as "Tokens"
participant SS as "Sessions"
C->>R : POST /register
R->>S : register_user(...)
S-->>R : User created + default role
R->>E : send verification email (if required)
R-->>C : redirect to verify-signup
C->>R : POST /verify-signup
R->>O : verify_pending_registration(token, code)
O-->>R : success/failure
R-->>C : redirect to login
C->>R : POST /login
R->>S : authenticate_user(identifier, password)
alt MFA required
R->>O : get_user_mfa_method()
O-->>R : totp/sms
R-->>C : prompt MFA
else No MFA
R->>SS : start_server_session(user, ip, ua)
SS-->>R : session_id
R-->>C : redirect to dashboard
end
```

**Diagram sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [tokens.py:17-43](file://app/auth/tokens.py#L17-L43)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)

## Detailed Component Analysis

### Registration Flow
- Input validation and length checks are enforced before creating any database row.
- Owner-controlled email verification toggle determines whether an OTP must be verified before account creation.
- Pending registration stores only opaque tokens in the session; the actual account is created upon successful OTP verification.
- If email is not provided, security question and answer become required, and a recovery code is generated and hashed for storage.
- Default role “user” is assigned, profile is created, and audit events are emitted.

```mermaid
flowchart TD
Start(["POST /register"]) --> Validate["Validate inputs<br/>length, format"]
Validate --> CheckEmailReq{"Email verification required?"}
CheckEmailReq --> |Yes| Pending["Start pending registration<br/>store token in session"]
Pending --> RedirectVerify["Redirect to /verify-signup"]
CheckEmailReq --> |No| CreateAccount["Create user<br/>assign default role<br/>create profile"]
CreateAccount --> Audit["Emit audit event"]
Audit --> Done(["Redirect to login"])
RedirectVerify --> VerifyCode["POST /verify-signup"]
VerifyCode --> Success["Account created and verified"]
Success --> Done
```

**Diagram sources**
- [routes.py:361-572](file://app/auth/routes.py#L361-L572)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

**Section sources**
- [routes.py:361-572](file://app/auth/routes.py#L361-L572)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

### Login and MFA Flow
- Credentials are validated against stored hashes; failed attempts increment counters and can lock accounts.
- On success, if MFA is enabled, the system determines the MFA method (TOTP preferred; SMS fallback).
- For TOTP, the client prompts for a code; for SMS, an OTP is generated and stored.
- Successful MFA verification establishes a server session and emits audit events.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant S as "Auth Services"
participant O as "OTP Service"
participant SS as "Sessions"
C->>R : POST /login
R->>S : authenticate_user(identifier, password)
alt MFA required
R->>O : get_user_mfa_method()
O-->>R : totp or sms
R-->>C : prompt MFA
C->>R : submit MFA code
R->>S : verify_2fa_otp(...)
S->>SS : start_server_session(...)
SS-->>S : session_id
S-->>R : success
R-->>C : redirect to dashboard
else No MFA
R->>SS : start_server_session(...)
SS-->>R : session_id
R-->>C : redirect to dashboard
end
```

**Diagram sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)

**Section sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)

### Email Verification
- Single source of truth: EmailVerificationService.is_verified uses the timestamp field as canonical state.
- Magic-link and code-based verification supported; resend and keep-alive endpoints extend TTL during active use.
- When email verification is initiated from phone onboarding gate, resume that step after verification.

```mermaid
flowchart TD
GET["GET /verify-email"] --> Render["Render code entry form"]
POST["POST /verify-email"] --> Validate["Validate 6-digit code"]
Validate --> Verify["verify_email_code(user_id, code)"]
Verify --> Success{"Success?"}
Success --> |Yes| Update["Mark verified<br/>update session"]
Update --> Resume{"Phone onboarding resume?"}
Resume --> |Yes| RedirectPhone["Redirect to phone verification"]
Resume --> |No| RedirectIndex["Redirect to index/profile"]
Success --> |No| FlashError["Flash error and re-render"]
```

**Diagram sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

**Section sources**
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

### Phone Verification
- OTP-based verification using the owner-selected transport; when SMS is disabled, verification is delivered to the verified email.
- The interim phone verification status is recorded without independently proving handset possession.
- Session flags track code sent and verification completion.

```mermaid
flowchart TD
GET["GET /verify-phone"] --> Render["Render phone verification form"]
POST["POST /verify-phone"] --> Validate["Validate 6-digit code"]
Validate --> Verify["PhoneVerificationService.verify_code(...)"]
Verify --> Success{"Success?"}
Success --> |Yes| Mark["Mark phone_verified<br/>redirect to account overview"]
Success --> |No| Error["Flash invalid/expired message"]
```

**Diagram sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)

**Section sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)

### Password Reset
- Token generation includes purpose and issued-at timestamp; confirmation validates age and resets password.
- All sessions are revoked on password change to force re-authentication.

```mermaid
flowchart TD
Request["request_password_reset(user)"] --> Generate["generate_reset_token(uid)"]
Generate --> Emit["Emit audit event"]
Confirm["confirm_password_reset(token, new_password)"] --> Validate["verify_reset_token(max_age)"]
Validate --> Update["set_password + update timestamp"]
Update --> Revoke["revoke_all_sessions_for_user(uid)"]
Revoke --> EmitDone["Emit audit event"]
```

**Diagram sources**
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)
- [sessions.py:102-110](file://app/auth/sessions.py#L102-L110)

**Section sources**
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [tokens.py:37-43](file://app/auth/tokens.py#L37-L43)
- [sessions.py:102-110](file://app/auth/sessions.py#L102-L110)

### Role-Based Access Control and Authorization Decorators
- Global roles and org-scoped roles are defined with explicit permission mappings.
- Decorators enforce login, role, org-role, permission, wallet, and audit access.
- Owner bypass is centralized in helpers; active role context restricts checks to the selected role.
- Dynamic transport permissions serve as a fallback when traditional role checks fail.

```mermaid
classDiagram
class Decorators {
+require_role(*roles)
+require_org_role(*roles)
+require_permission(permission, org_scoped=False)
+admin_required
+owner_only
+require_wallet_access
+require_audit_access(required_permission="audit.view")
+require_verified
+require_profile_completion
+require_moderator_role
+can_moderate_content(content_type=None)
}
class Policy {
+can(user, permission, org_id=None)
+can_in_context(user, permission, context=None)
+convenience wrappers...
}
class Helpers {
+has_global_role(user, *role_names)
+has_org_role(user, org_id, *role_names)
+highest_role(user)
+is_owner(user)
}
class Roles {
+ROLE_* constants
+ROLE_PERMISSIONS mapping
+assign_global_role(...)
+revoke_global_role(...)
+assign_org_role(...)
+revoke_org_role(...)
}
Decorators --> Policy : "delegates"
Policy --> Helpers : "uses"
Helpers --> Roles : "reads roles/permissions"
```

**Diagram sources**
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)

**Section sources**
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)

### Session Management
- Server sessions have TTL and are audited on creation and revocation.
- Device sessions support sliding expiry capped at 90 days from creation; revocation and bulk revocation are supported.
- Session ID rotation occurs post-login to prevent fixation.

```mermaid
flowchart TD
Login["Successful login"] --> Rotate["Rotate session ID"]
Rotate --> CreateServer["start_server_session(user, ip, ua)"]
CreateServer --> AuditCreate["Audit session_created"]
CreateServer --> StoreSID["Store server_session_id"]
StoreSID --> Use["Authenticated requests"]
Use --> TouchDevice["touch_device_session(session_id)"]
TouchDevice --> ExtendExpiry["Extend expires_at up to cap"]
Logout["Logout / revoke"] --> RevokeServer["revoke_session(server_session_id)"]
RevokeServer --> AuditRevoke["Audit session_revoked"]
```

**Diagram sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

**Section sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

### Security Policies and MFA Enforcement
- Owner MFA requirement is read from persisted SystemConfig with production fail-closed behavior.
- Recent TOTP proof is required for high-impact owner policy changes; backup codes allow sign-in but not policy changes without fresh TOTP.
- Session flags record MFA verification method and timestamp for recent checks.

```mermaid
flowchart TD
ReadPolicy["Read REQUIRE_OWNER_MFA"] --> Persisted{"Persisted value exists?"}
Persisted --> |Yes| UseStored["Use stored boolean"]
Persisted --> |No| Fallback["Use environment fallback"]
UseStored --> Enforce["Enforce MFA for owner login"]
Fallback --> Enforce
HighImpact["High-impact owner action"] --> RecentProof{"Recent TOTP proof?"}
RecentProof --> |Yes| Allow["Allow action"]
RecentProof --> |No| Deny["Deny action"]
```

**Diagram sources**
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [security_policy.py:52-75](file://app/auth/security_policy.py#L52-L75)
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)

**Section sources**
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [security_policy.py:52-75](file://app/auth/security_policy.py#L52-L75)
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)

### Password Policies
- Strong password rules include minimum length, complexity, forbidden patterns and sequences, and user info checks.
- Expiration policy warns and redirects when passwords are near expiry.
- A decorator enforces policy checks on sensitive operations.

```mermaid
flowchart TD
Enter["Enter password"] --> Length["Check min/max length"]
Length --> Complexity["Check uppercase/lowercase/digit/special"]
Complexity --> Forbidden["Check forbidden patterns/sequences"]
Forbidden --> UserInfo["Check against username/email/phone"]
UserInfo --> Valid{"Valid?"}
Valid --> |Yes| Accept["Accept password"]
Valid --> |No| Errors["Return errors"]
Expiry["Check expiration"] --> Warn["Warn if near expiry"]
Warn --> Redirect["Redirect to change password"]
```

**Diagram sources**
- [password_policy.py:14-156](file://app/auth/password_policy.py#L14-L156)

**Section sources**
- [password_policy.py:14-156](file://app/auth/password_policy.py#L14-L156)

## Dependency Analysis
Key dependencies and relationships:
- Routes depend on services, OTP, tokens, sessions, and email verification service.
- Decorators delegate to policy and helpers; helpers read roles and permissions.
- Services emit audit events and interact with sessions and OTP.
- Security policy reads SystemConfig and session state.

```mermaid
graph LR
Routes["auth/routes.py"] --> Services["auth/services.py"]
Routes --> OTP["auth/otp_service.py"]
Routes --> Tokens["auth/tokens.py"]
Routes --> Sessions["auth/sessions.py"]
Routes --> EmailSvc["auth/email_verification_service.py"]
Decorators["auth/decorators.py"] --> Policy["auth/policy.py"]
Policy --> Helpers["auth/helpers.py"]
Helpers --> Roles["auth/roles.py"]
Security["auth/security_policy.py"] --> Routes
```

**Diagram sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [otp_service.py:22-176](file://app/auth/otp_service.py#L22-L176)
- [tokens.py:17-43](file://app/auth/tokens.py#L17-L43)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

**Section sources**
- [routes.py:361-800](file://app/auth/routes.py#L361-L800)
- [services.py:246-537](file://app/auth/services.py#L246-L537)
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)
- [otp_service.py:22-176](file://app/auth/otp_service.py#L22-L176)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [tokens.py:17-43](file://app/auth/tokens.py#L17-L43)
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)
- [security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

## Performance Considerations
- Lazy imports in routes and services reduce startup overhead.
- Merge ORM objects into the current session to avoid detached instance errors and extra queries.
- Use single DB queries for permission checks where possible; helpers query directly for security-critical data.
- Rate limiting is applied at route level via Flask-Limiter; prefer this over custom decorators for consistent enforcement.
- OTP storage uses cache-backed storage with TTL; avoid repeated writes by touching device sessions sparingly.
- Audit logging should not block critical paths; failures are logged but do not break core flows.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Session fixation after login: ensure session ID rotation occurs post-login; check rotate_session_id usage.
- MFA verification failures: confirm pyotp availability and active TOTP secret; inspect audit logs for TOTP proof recording.
- Email verification inconsistencies: always use EmailVerificationService.is_verified; avoid direct field reads.
- Phone verification not sending SMS: verify SMS delivery configuration; interim email-based verification is expected when SMS is disabled.
- Password reset token rejected: ensure token max_age and issued-at comparisons are valid; check last password reset timestamp.
- Role checks failing due to stale context: clear active_global_role when it becomes invalid; helpers auto-clear stale roles.
- Brute force protection: monitor failed_logins and locked_until; ensure audit events capture lockouts.
- CSRF protection: generate and validate CSRF tokens per session; ensure forms include the token.

**Section sources**
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [services.py:588-646](file://app/auth/services.py#L588-L646)
- [helpers.py:174-184](file://app/auth/helpers.py#L174-L184)
- [services.py:198-223](file://app/auth/services.py#L198-L223)
- [routes.py:350-354](file://app/auth/routes.py#L350-L354)

## Conclusion
The authentication and identity system provides a robust, layered approach to securing user accounts and enforcing access controls. Registration and login flows integrate OTP and MFA, while email and phone verification offer flexible onboarding. Role-based and permission-based authorization, combined with owner bypass and active role context, ensures precise control. Session management and security policies protect against common threats, and comprehensive audit logging supports compliance and forensics. Following the troubleshooting guidance and performance recommendations will help maintain a secure and efficient system.

[No sources needed since this section summarizes without analyzing specific files]