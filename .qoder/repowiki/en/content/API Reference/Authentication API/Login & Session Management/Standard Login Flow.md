# Standard Login Flow

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [login.html](file://templates/login.html)
- [decorators.py](file://app/auth/decorators.py)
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
This document describes the standard username/password login flow for the web application. It focuses on the POST /login endpoint, including request parameters, server-side validation, CSRF protection, rate limiting, MFA handling, session creation, and role-based dashboard routing after successful authentication. It also explains error responses for invalid credentials, account lockout, and brute-force mitigation, along with security considerations such as password hashing, session fixation prevention, and progressive delays.

## Project Structure
The login flow is implemented across a small set of focused files:
- The Flask route handler for GET/POST /login lives in the authentication blueprint.
- Credential verification, result enumeration, audit emission, and account lockout logic live in the authentication service layer.
- The login page template renders the form, includes the CSRF token, and supports optional MFA fields.
- Role-based redirect logic determines the post-login destination based on user roles and context.

```mermaid
graph TB
Client["Browser"] --> Route["Flask Route<br/>POST /login"]
Route --> Service["Authentication Service<br/>authenticate_user()"]
Service --> DB["User Store"]
Route --> Session["Session Management"]
Route --> Redirect["Role-Based Redirect<br/>_dashboard_for_user()"]
Template["Login Template<br/>login.html"] --> Route
```

**Diagram sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)
- [login.html:405-480](file://templates/login.html#L405-L480)

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)
- [login.html:405-480](file://templates/login.html#L405-L480)

## Core Components
- POST /login route: Accepts username/email and password, enforces CSRF, applies rate limits, performs credential checks, handles MFA, creates sessions, and redirects to the appropriate dashboard.
- Authentication service: Validates credentials, returns standardized results (success, not found, inactive, locked, invalid credentials, MFA required), records failed attempts, and emits audit events.
- Login template: Renders the login form, includes CSRF token, supports optional MFA code input, and shows conditional messages.
- Role-based redirect: Determines the landing URL by evaluating active context, owner status, organization membership, and role hierarchy.

Key responsibilities:
- Input sanitization and length limits.
- Honeypot field detection to deter bots.
- IP-based attempt tracking and progressive delay.
- Account lockout messaging and recovery guidance.
- Owner MFA enforcement and enrollment gating.
- Email verification gating when configured.
- Device and server session creation.
- Secure session ID rotation after login.

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)
- [login.html:405-480](file://templates/login.html#L405-L480)

## Architecture Overview
The login flow integrates multiple layers:
- HTTP layer: Flask blueprint defines GET/POST /login with rate limiting decorators.
- Validation layer: Request parsing, CSRF token presence, honeypot check, and input trimming.
- Authentication layer: authenticate_user validates credentials, updates failure counters, and returns an AuthResult.
- Security layer: Redis-based IP attempt tracking, progressive delays, constant-time delays on errors, and session fixation prevention via session ID rotation.
- Post-authentication layer: Owner MFA enforcement, email verification gating, device/server session creation, and role-based redirect.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Flask as "Flask Route<br/>POST /login"
participant Service as "Auth Service<br/>authenticate_user()"
participant Redis as "Redis Rate Limit"
participant Session as "Session Store"
participant Redirect as "Redirect Logic"
Browser->>Flask : POST /login (username, password, csrf_token)
Flask->>Flask : Validate CSRF, trim inputs, honeypot check
Flask->>Redis : Get IP attempt counter
alt Attempts >= 3
Flask-->>Browser : Render login with captcha hint
else
Flask->>Service : authenticate_user(identifier, password, ip, ua)
Service-->>Flask : (AuthResult, payload)
alt MFA_REQUIRED
Flask->>Flask : Prompt MFA or verify code
Flask->>Session : Create server session if verified
else SUCCESS
Flask->>Session : login_user + device/session setup
Flask->>Redirect : Resolve dashboard URL
Flask-->>Browser : 302 Redirect
else LOCKED/INVALID/NOT_FOUND/INACTIVE
Flask->>Redis : Increment attempt counter
Flask-->>Browser : Render login with flash message
end
end
```

**Diagram sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)

## Detailed Component Analysis

### POST /login Endpoint
- Method and path: POST /login
- Request parameters:
  - username: string, trimmed, max 64 characters
  - email: string, trimmed, max 64 characters
  - identifier: derived from username or email
  - password: string, max 128 characters
  - csrf_token: hidden field included by the template
  - website: honeypot field; if present, treated as bot behavior
- Response behavior:
  - On success: sets session data, logs in user, creates device/server sessions, rotates session ID, and redirects to the resolved dashboard.
  - On MFA required: prompts for MFA code; verifies TOTP or backup code; upon success, proceeds to session creation.
  - On lockout: displays remaining time or generic lockout message.
  - On invalid credentials: increments IP attempt counter, applies progressive delay, and flashes remaining attempts or security check requirement.
  - On not found/inactive: flashes appropriate messages without revealing extra details.

Security controls:
- CSRF token required by the form.
- Honeypot field to detect automated submissions.
- IP-based rate limiting using Redis with progressive delays.
- Constant-time delay on certain error paths.
- Session ID rotation after successful login to prevent fixation.

Error responses:
- Flash messages are rendered back into the login template; no JSON body is returned for this web endpoint.
- Captcha hint is shown when IP attempts reach threshold.

Client implementation notes:
- Submit the form via POST with username/email, password, and csrf_token.
- If MFA is required, include mfa_code in the same submission.
- Handle redirects to the resolved dashboard; do not rely on JSON payloads.

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [login.html:405-480](file://templates/login.html#L405-L480)

### Authentication Service: authenticate_user
- Purpose: Centralizes credential validation, failure counting, lockout checks, and audit event emission.
- Inputs: identifier (username or email), password, optional IP and user agent.
- Outputs: tuple of (AuthResult, payload).
- AuthResult values:
  - success
  - not_found
  - inactive
  - locked
  - invalid_credentials
  - mfa_required
- Side effects:
  - Records failed login attempts and may lock the account after threshold.
  - Emits audit events for failed auth, lockouts, MFA requirements, and successful authentication.

Complexity:
- Database lookup and password comparison dominate runtime; complexity is O(1) per lookup plus hashing cost.
- Lockout checks involve datetime comparisons and optional helper methods.

Optimization opportunities:
- Ensure password hashing uses a strong, configurable algorithm.
- Cache frequently accessed user attributes only when safe.
- Avoid repeated Redis calls by batching where possible.

**Section sources**
- [services.py:451-520](file://app/auth/services.py#L451-L520)
- [services.py:112-174](file://app/auth/services.py#L112-L174)
- [services.py:180-223](file://app/auth/services.py#L180-L223)

### Login Template: CSRF and Form Behavior
- Includes a hidden csrf_token field generated server-side.
- Provides username/email and password inputs with validation hints.
- Optionally shows MFA code input when require_mfa is true.
- Displays captcha placeholder when security checks are triggered.
- Uses Bootstrap classes and theme variables for consistent styling.

Practical client integration:
- Ensure the form posts to /login with all required fields.
- Preserve csrf_token across requests.
- If MFA is required, add mfa_code to the submission.
- Show flash messages returned by the server.

**Section sources**
- [login.html:405-480](file://templates/login.html#L405-L480)

### Role-Based Dashboard Routing
- After successful login, the system resolves the landing URL:
  - Active workspace context takes precedence if available.
  - Owner accounts are routed to the owner dashboard.
  - Organization context can be selected if present.
  - System admin and org admin roles map to respective dashboards.
  - Specialized roles (moderator, support, transport admin, wallet admin, etc.) map to their dashboards.
  - Driver profiles with platform verification may establish a driver context automatically if eligible.
  - Default fan dashboard is used as fallback.

Security considerations:
- Safe URL validation prevents open redirects.
- Context resolution failures fall back gracefully to ensure users are not blocked.

**Section sources**
- [routes.py:159-340](file://app/auth/routes.py#L159-L340)
- [routes.py:1276-1309](file://app/auth/routes.py#L1276-L1309)

## Dependency Analysis
The login flow depends on:
- Flask Blueprint and request/session utilities.
- Authentication services for credential validation and audit emission.
- Redis for IP-based attempt tracking and rate limiting.
- Session management for server and device sessions.
- Role and context resolution for post-login routing.

```mermaid
graph LR
Routes["auth/routes.py<br/>POST /login"] --> Services["auth/services.py<br/>authenticate_user()"]
Routes --> Sessions["auth/sessions.py<br/>start_server_session/start_device_session"]
Routes --> Context["auth/context.py<br/>resolve_default_context"]
Routes --> Templates["templates/login.html"]
Services --> Audit["audit models/hooks"]
Routes --> Redis["Redis<br/>IP attempt counter"]
```

**Diagram sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-520](file://app/auth/services.py#L451-L520)

## Performance Considerations
- Rate limiting and progressive delays protect against brute force but increase latency under attack; tune thresholds based on traffic patterns.
- Password hashing dominates CPU usage; ensure hardware-appropriate settings.
- Redis operations should be resilient; fallbacks allow login to proceed even if Redis is unavailable, at reduced security.
- Session creation and context resolution are lightweight; avoid heavy queries during login.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid credentials:
  - Cause: Wrong username/email or password.
  - Effect: Flash message with remaining attempts; IP attempt counter incremented; progressive delay applied.
  - Resolution: Verify credentials; wait for cooldown if captcha is shown.
- Account locked:
  - Cause: Too many failed attempts within the window.
  - Effect: Flash message indicating lockout duration.
  - Resolution: Wait until unlock time passes; contact support if necessary.
- MFA required:
  - Cause: User has MFA enabled or owner MFA is enforced.
  - Effect: Login prompts for MFA code; verification must succeed before session creation.
  - Resolution: Enter current TOTP code or valid backup code.
- Email verification required:
  - Cause: Configuration requires email verification.
  - Effect: Login succeeds but redirects to verification page.
  - Resolution: Complete email verification.
- Session fixation prevention:
  - Mechanism: Session ID rotation after successful login.
  - Impact: Prevents pre-login attacker-supplied SID from persisting.

**Section sources**
- [routes.py:920-941](file://app/auth/routes.py#L920-L941)
- [routes.py:1011-1039](file://app/auth/routes.py#L1011-L1039)
- [routes.py:1054-1114](file://app/auth/routes.py#L1054-L1114)
- [routes.py:1192-1193](file://app/auth/routes.py#L1192-L1193)
- [routes.py:1308-1309](file://app/auth/routes.py#L1308-L1309)

## Conclusion
The standard login flow combines robust input validation, CSRF protection, rate limiting, progressive delays, MFA enforcement, and secure session management to deliver a safe and user-friendly authentication experience. Role-based routing ensures users land on the correct dashboard while maintaining strict security boundaries. Clients should submit forms with CSRF tokens, handle redirects, and respect MFA and verification requirements.

[No sources needed since this section summarizes without analyzing specific files]