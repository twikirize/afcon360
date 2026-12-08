# Login & Authentication

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [decorators.py](file://app/auth/decorators.py)
- [sessions.py](file://app/auth/sessions.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [login.html](file://templates/login.html)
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
This document explains the complete login and authentication flow from credential validation to session establishment, including password checks, user lookup, MFA verification for owners, CSRF protection, post-login redirect logic based on roles and context, role-based access control decorators, and session fixation prevention. It also covers brute-force protections, secure OTP handling, and integration with the dashboard routing system for multi-role users.

## Project Structure
The authentication subsystem is centered around Flask routes, service functions, decorators, and session utilities:
- Routes define the login endpoint, MFA challenge handling, and post-login redirects.
- Services implement credential validation, lockout tracking, MFA branching, and server session creation.
- Decorators enforce role-based access and fresh-user checks.
- Sessions manage long-lived device sessions and revocation.
- OTP service provides secure storage and constant-time verification for SMS-based flows.
- The login template renders the form, CSRF token, honeypot field, and optional MFA code input.

```mermaid
graph TB
Client["Browser"] --> Route["auth.login route"]
Route --> Service["authenticate_user()"]
Service --> DB["User / Role / Profile tables"]
Service --> Session["start_server_session()"]
Route --> MFA["_verify_mfa_token()"]
Route --> Redirect["_dashboard_for_user()"]
Route --> CSRF["CSRF token"]
Route --> Rate["IP rate limit (Redis)"]
Route --> Audit["Audit events"]
```

**Diagram sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [otp_service.py:143-176](file://app/auth/otp_service.py#L143-L176)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [otp_service.py:1-800](file://app/auth/otp_service.py#L1-L800)
- [login.html:1-593](file://templates/login.html#L1-L593)

## Core Components
- Login route: Accepts username/email and password, enforces CSRF and honeypot, applies IP-based rate limiting, calls authentication service, handles MFA challenges for owners, creates a server session, and computes the post-login redirect.
- Authentication service: Looks up the user by username or email, validates password, tracks failed attempts and lockouts, branches into MFA when required, and creates a server session on success.
- MFA verification: Validates TOTP codes and backup codes; supports SMS OTP via OTP service where applicable.
- Post-login redirect: Chooses the dashboard URL based on active workspace context, owner status, organization context, and role hierarchy.
- Session management: Creates server sessions and device sessions, supports revocation, and rotates session IDs to prevent fixation.
- Access control decorators: Enforce global roles, org-scoped roles, permissions, admin/owner-only access, and profile completion requirements.

**Section sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [decorators.py:260-335](file://app/auth/decorators.py#L260-L335)

## Architecture Overview
The login flow integrates multiple layers:
- HTTP layer: Form submission, CSRF token inclusion, honeypot detection, flash messages, and redirects.
- Security layer: Constant-time delays, IP rate limiting, account lockout, MFA enforcement, and session fixation prevention.
- Identity layer: User lookup, password verification, role resolution, and profile context.
- Session layer: Server session creation, device session creation, and revocation.
- Routing layer: Dashboard selection based on canonical context, owner status, and role hierarchy.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant AuthRoute as "auth.login"
participant AuthService as "authenticate_user()"
participant MFA as "_verify_mfa_token()"
participant Sess as "start_server_session()"
participant Redirect as "_dashboard_for_user()"
Browser->>AuthRoute : POST /login (username, password, csrf_token)
AuthRoute->>AuthRoute : Validate inputs, honeypot, IP rate limit
AuthRoute->>AuthService : authenticate_user(identifier, password, ip, ua)
AuthService-->>AuthRoute : AuthResult + payload
alt MFA_REQUIRED
AuthRoute->>MFA : Verify MFA code (TOTP/backup/SMS)
MFA-->>AuthRoute : Verified or error
AuthRoute->>Sess : start_server_session(user.public_id, ip, ua)
Sess-->>AuthRoute : session_id
else SUCCESS
AuthRoute->>Sess : start_server_session(user.public_id, ip, ua)
Sess-->>AuthRoute : session_id
end
AuthRoute->>Redirect : _dashboard_for_user(user)
Redirect-->>AuthRoute : target_url
AuthRoute-->>Browser : 302 Redirect to target_url
```

**Diagram sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

## Detailed Component Analysis

### Login Endpoint Implementation
The login endpoint performs:
- Input normalization and length limits for username/email and password.
- Honeypot detection to identify bots early.
- IP-based rate limiting using Redis to throttle repeated attempts.
- Credential validation through the authentication service.
- MFA challenge handling for owners, including mandatory TOTP setup redirection when required.
- Server session creation upon successful authentication or MFA verification.
- Post-login redirect computation based on active context, owner status, organization context, and role hierarchy.

Security measures include:
- CSRF token embedded in the form and validated server-side.
- Constant-time delay helper to mitigate timing attacks.
- Account lockout after repeated failures.
- Session ID rotation after successful authentication to prevent fixation.

Practical example:
- A browser submits the login form with username/email, password, and CSRF token.
- If MFA is required, the same form re-submits with an MFA code.
- On success, the server sets session markers, creates a server session, and redirects to the appropriate dashboard.

**Section sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [login.html:405-480](file://templates/login.html#L405-L480)

### Password Validation and User Lookup
Credential validation:
- The authentication service looks up the user by username or email.
- Password verification uses the user model’s secure hashing method.
- Failed attempts increment a counter and can lock the account temporarily.
- Successful attempts reset the failed counter and update last login timestamp.

Brute force protection:
- IP-based rate limiting prevents rapid successive attempts.
- Account lockout triggers after a threshold of failed attempts.
- Constant-time delays add uniform latency to reduce timing side channels.

**Section sources**
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [routes.py:920-955](file://app/auth/routes.py#L920-L955)

### MFA Verification for Owners
Owner MFA enforcement:
- When MFA is required, owners must have an active TOTP secret; otherwise, they are redirected to set up MFA.
- The login flow supports both TOTP codes and 8-character backup codes.
- MFA verification updates session markers indicating verification time and method.

SMS OTP support:
- For non-TOTP methods, the OTP service stores hashed codes and verifies them atomically.
- Verification consumes the stored hash to prevent replay.

**Section sources**
- [routes.py:956-1009](file://app/auth/routes.py#L956-L1009)
- [otp_service.py:143-176](file://app/auth/otp_service.py#L143-L176)

### Session Creation and CSRF Protection
Session creation:
- A server session is created with a unique ID, user public ID, IP, user agent, and TTL.
- Device sessions are created for long-lived tracking, with sliding expiry and absolute caps.
- Revocation endpoints allow single-session or all-sessions invalidation.

CSRF protection:
- The login form includes a hidden CSRF token generated per session.
- The token is stored in the session and included in every POST request.

Session fixation prevention:
- After successful authentication, the session ID is rotated to invalidate any pre-login SID.

**Section sources**
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [routes.py:346-354](file://app/auth/routes.py#L346-L354)
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)

### Post-Login Redirect Logic
Redirect decision process:
- Canonical active context is checked first; if a workspace URL exists, it takes precedence.
- Owner accounts are routed to the owner dashboard.
- Organization context in the session directs users to the org dashboard.
- System admin roles route to the super admin dashboard.
- Specialized roles (event manager, transport admin, wallet admin, etc.) map to their dashboards.
- Driver profiles with platform verification trigger driver context setup and redirect to the driver dashboard.
- Default fallback is the user dashboard.

Multi-role context switching:
- Active persona can be selected via session variables, influencing highest role resolution and redirect targets.

**Section sources**
- [routes.py:159-340](file://app/auth/routes.py#L159-L340)
- [decorators.py:130-199](file://app/auth/decorators.py#L130-L199)

### Authentication Decorators and Role-Based Access Control
Role-based decorators:
- require_role enforces global roles and falls back to dynamic transport permissions when needed.
- require_org_role enforces org-scoped roles.
- require_permission enforces capability-based permissions.
- admin_required and owner_only restrict sensitive routes.
- require_profile_completion redirects incomplete profiles to completion flow.

Fresh user validation:
- require_fresh_user reloads the user from the database and forces logout if the session belongs to a deleted or inactive user.

Logging and denial handling:
- Access denied events are logged with user context and endpoint details.

**Section sources**
- [decorators.py:260-335](file://app/auth/decorators.py#L260-L335)
- [decorators.py:342-391](file://app/auth/decorators.py#L342-L391)
- [decorators.py:398-435](file://app/auth/decorators.py#L398-L435)
- [decorators.py:442-479](file://app/auth/decorators.py#L442-L479)
- [decorators.py:486-511](file://app/auth/decorators.py#L486-L511)
- [decorators.py:85-124](file://app/auth/decorators.py#L85-L124)

### Practical Examples
- Login form submission:
  - Fields: username/email, password, CSRF token, optional MFA code.
  - Response: Flash messages for errors, redirect to dashboard on success.
- Authentication responses:
  - Success: Server session created, redirect to computed dashboard.
  - MFA required: Render login form again with MFA prompt.
  - Locked: Flash message with remaining lockout time.
- Redirect scenarios:
  - Owner without MFA: Redirect to MFA setup.
  - Organization context: Redirect to org dashboard.
  - Driver profile verified: Establish driver context and redirect to driver dashboard.

[No sources needed since this section summarizes behavior described above]

## Dependency Analysis
The login flow depends on:
- Flask request/session infrastructure for CSRF and state.
- Redis for IP rate limiting and OTP storage.
- Database for user, role, profile, and session records.
- OTP service for secure code generation, storage, and verification.
- Audit service for logging authentication events and session lifecycle.

```mermaid
graph TB
Routes["auth.routes"] --> Services["auth.services"]
Routes --> Sessions["auth.sessions"]
Routes --> OTP["auth.otp_service"]
Services --> DB["Identity models"]
Services --> Audit["Audit service"]
Routes --> Rate["Redis rate limiter"]
Routes --> CSRF["Flask session CSRF"]
Routes --> Redirect["Dashboard resolver"]
```

**Diagram sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [otp_service.py:143-176](file://app/auth/otp_service.py#L143-L176)

**Section sources**
- [routes.py:894-1160](file://app/auth/routes.py#L894-L1160)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [otp_service.py:143-176](file://app/auth/otp_service.py#L143-L176)

## Performance Considerations
- Constant-time delays add minimal overhead while reducing timing attack surface.
- IP rate limiting offloads brute-force mitigation to Redis, avoiding heavy DB queries on repeated attempts.
- Account lockout reduces unnecessary password hashing and DB writes during attacks.
- Session ID rotation occurs once per successful login, minimizing impact.
- OTP verification uses constant-time comparison and atomic consume-on-success semantics to avoid extra work.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid credentials:
  - Ensure username/email matches an active user and password is correct.
  - Check for account lockout due to too many failed attempts.
- MFA verification failed:
  - Confirm TOTP code is current or use an 8-character backup code.
  - For SMS, ensure OTP was delivered and not expired.
- Redirect loops:
  - Verify active context and role assignments.
  - Ensure owner MFA setup is completed when required.
- CSRF errors:
  - Confirm the form includes the CSRF token and the session is valid.
- Session fixation warnings:
  - Ensure session ID rotation is applied after successful authentication.

**Section sources**
- [routes.py:956-1009](file://app/auth/routes.py#L956-L1009)
- [routes.py:138-153](file://app/auth/routes.py#L138-L153)
- [services.py:477-537](file://app/auth/services.py#L477-L537)

## Conclusion
The login and authentication system combines robust credential validation, MFA enforcement for owners, secure session handling, and role-aware redirects. Security measures such as CSRF protection, constant-time delays, brute-force mitigation, and session fixation prevention ensure a strong foundation. The architecture cleanly separates concerns across routes, services, decorators, and session utilities, enabling maintainable and auditable authentication flows.

[No sources needed since this section summarizes without analyzing specific files]