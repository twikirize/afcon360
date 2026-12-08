# Standard Registration Flow

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [register.html](file://templates/register.html)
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
This document explains the standard user registration flow, focusing on the POST /register endpoint, input validation and sanitization, length constraints, rate limiting, CSRF protection, session handling, and the verified path where email OTP verification is required before account creation. It also covers integration with the pending registration system and how it relates to subsequent email verification flows.

## Project Structure
The registration flow spans a few focused components:
- HTTP route handling for registration and verification endpoints
- Pending registration service that stores pre-verified data securely and issues OTPs
- OTP service responsible for generating, storing, and sending OTPs
- Email verification service providing canonical verification state checks
- Registration template rendering form fields and CSRF token

```mermaid
graph TB
Client["Client Browser"] --> Route["Auth Routes<br/>POST /register"]
Route --> Validator["Input Validation & Length Checks"]
Validator --> Pending["Pending Registration Service"]
Pending --> OTP["OTP Service"]
OTP --> Email["Email Delivery"]
Route --> Session["Flask Session"]
Route --> DB["Database (User, Profile)"]
Route --> VerifyRoute["POST /verify-signup"]
VerifyRoute --> Pending
Pending --> DB
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:1-800](file://app/auth/pending_registration.py#L1-L800)
- [otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [email_verification_service.py:1-205](file://app/auth/email_verification_service.py#L1-L205)
- [register.html:1-205](file://templates/register.html#L1-L205)

## Core Components
- Auth routes: handle GET/POST for /register and /verify-signup, enforce rate limits, manage sessions, and orchestrate the verified vs unverified paths.
- Pending registration service: validates email, enforces per-email and per-IP rate limits, stores hashed password and OTP hash in Redis, sends OTP via email, and atomically creates the User on successful OTP verification.
- OTP service: generates secure numeric OTPs, hashes them with a peppered HMAC, stores them in cache, and delivers OTPs by email with retries and development fallback behavior.
- Email verification service: canonical source of truth for email verification status; used across flows to check if an email is verified.
- Registration template: renders the form, includes CSRF token, and conditionally shows security question fields when email verification is not required.

Key responsibilities:
- Input sanitization and length constraints are enforced early in the route.
- Verified path requires email OTP before any database row is created.
- Unverified path can create an account immediately when owner toggle disables email requirement or when no email is provided along with a security question.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)
- [register.html:34-90](file://templates/register.html#L34-L90)

## Architecture Overview
The registration architecture separates concerns between HTTP routing, validation, OTP issuance, and account creation. The verified path ensures that only users who prove access to their inbox get an account created.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes (/register)"
participant P as "Pending Registration"
participant O as "OTP Service"
participant E as "Email Delivery"
participant S as "Session"
participant V as "Verify Signup (/verify-signup)"
participant D as "Database"
C->>R : POST /register {username,password,email,phone}
R->>R : Sanitize inputs, enforce lengths
R->>P : start_pending_registration(...)
P->>O : generate_otp() + store hashed OTP
O->>E : send_email_otp_checked(...)
E-->>O : delivery result
O-->>P : success/failure
P-->>R : PendingResult(token, message)
R->>S : Store opaque token and email
R-->>C : Redirect to /verify-signup
C->>V : POST /verify-signup {code}
V->>P : verify_pending_registration(token, code)
P->>D : Create User + Profile (atomic)
P-->>V : VerifyResult(success,user)
V-->>C : Redirect to login
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

## Detailed Component Analysis

### POST /register Endpoint
- Method and path: POST /register
- Form parameters:
  - username: string, trimmed
  - password: string
  - email: optional string, trimmed; may be None
  - phone: optional string, trimmed; may be None
  - security_question/security_answer: optional strings, used when email is not provided and email verification is not required
- Validation rules:
  - If email verification is required by owner settings and email is missing, flash an error and re-render.
  - If email is not provided and email verification is not required, require security_question and security_answer with minimum answer length.
  - Enforce maximum lengths: username ≤ 64 chars, password ≤ 128 chars, email ≤ 255 chars.
  - Delegate further validation to validate_registration(username, password, email).
- Rate limiting:
  - The route is limited to 10 requests per minute using the application limiter.
- Verified path:
  - When email is present and email verification is required, call start_pending_registration(...), which validates email syntax/MX/disposable, checks uniqueness, applies per-email and per-IP rate limits, stores hashed password and OTP hash in Redis, and emails a 6-digit OTP. No database row is created at this stage.
  - On success, store opaque token and email in session, then redirect to /verify-signup.
- Unverified path:
  - If email verification is not required or no email is provided with security question, call register_user(...) to create the account directly.
  - Handle ValueError exceptions from backend with rollback and user-friendly messages.
  - Flash success and redirect to login.

CSRF protection:
- The registration template includes a hidden csrf_token field submitted with the form. Ensure your client includes this token in POST requests.

Session management:
- On verified path, session holds only the opaque token and email; credentials are never stored in session.
- After successful verification, tokens are removed from session before redirecting to login.

Practical examples:
- Successful registration (verified path):
  - POST /register with valid username, password, email, optional phone.
  - Response: 302 redirect to /verify-signup after flashing success message.
  - Client must submit OTP code to /verify-signup to complete account creation.
- Error responses for validation failures:
  - Missing email when required: flash “Email is required for registration.”
  - Missing security question/answer when email is absent: flash appropriate messages.
  - Exceeding max length: flash “Input exceeds maximum length.”
  - Backend validation failure: flash returned message from validate_registration.
  - Backend exception: flash “Registration is temporarily unavailable.”

Rate limiting behavior:
- 10 per minute on /register.
- Additional per-email and per-IP limits enforced inside pending registration service.

Integration with pending registration:
- start_pending_registration returns a PendingResult with token and message.
- Session stores token and email; OTP is delivered via email.
- Verification page uses token to retrieve payload and verify OTP.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [register.html:34-90](file://templates/register.html#L34-L90)

### Verified Path: Email OTP Verification
- Endpoint: POST /verify-signup
- Purpose: Confirm the 6-digit code emailed during registration; only then create the account.
- Behavior:
  - GET renders the verification form with email and expiry info.
  - POST verifies the code via verify_pending_registration(token, code, ip, user_agent).
  - On success, remove pending token/email from session, log creation, and redirect to login.
  - On failure:
    - expired or too_many_attempts: clear session and redirect to /register.
    - other errors: render verification form with remaining attempts.
- Resend OTP:
  - POST /verify-signup/resend supports JSON or HTML responses; returns retry_after when rate-limited.
- Keep-alive:
  - POST /verify-signup/keep-alive extends TTL while user is active, up to hard ceiling.

Security considerations:
- Attempt cage: after a configured number of wrong OTPs, the pending payload is destroyed.
- Dual rate limiting: per normalized email and per IP.
- Rolling TTL: active users get grace extensions up to a hard ceiling.
- Race-safe creation: locking and IntegrityError handling ensure one account even under concurrent verifications.

**Section sources**
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [routes.py:575-627](file://app/auth/routes.py#L575-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

### Input Sanitization and Length Constraints
- Sanitization:
  - username, email, phone, security_question, security_answer are trimmed.
  - email may be set to None if empty.
- Length constraints:
  - username max 64 characters
  - password max 128 characters
  - email max 255 characters
- Additional checks:
  - If email is absent and email verification is not required, security_question and security_answer become mandatory, with minimum answer length.

These checks occur before calling validate_registration and before entering the verified or unverified paths.

**Section sources**
- [routes.py:371-414](file://app/auth/routes.py#L371-L414)

### Rate Limiting
- Route-level limit:
  - /register: 10 per minute
- Pending registration service limits:
  - Per-email rate limit (default 3 sends per window)
  - Per-IP rate limit (default 10 sends per window)
  - Window duration configurable (default 900 seconds)
- Verification endpoints:
  - /verify-signup POST: 20 per hour
  - /verify-signup/resend: 5 per hour
  - /verify-signup/keep-alive: 60 per hour

Rate limit violations return descriptive messages and codes (e.g., rate_limited_email, rate_limited_ip) and include retry_after values.

**Section sources**
- [routes.py:361-363](file://app/auth/routes.py#L361-L363)
- [routes.py:502-504](file://app/auth/routes.py#L502-L504)
- [routes.py:575-577](file://app/auth/routes.py#L575-L577)
- [routes.py:608-610](file://app/auth/routes.py#L608-L610)
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)

### CSRF Protection
- The registration form includes a hidden csrf_token field.
- Clients must include this token in POST requests to /register and /verify-signup.
- The template renders the token via a helper; ensure your frontend submits it alongside form data.

**Section sources**
- [register.html:34-36](file://templates/register.html#L34-L36)

### Session Management During Registration
- Verified path:
  - Stores only opaque token and email in session.
  - Removes both after successful verification.
- Unverified path:
  - No special session state beyond normal Flask session behavior.
- Keep-alive:
  - Extends pending registration TTL while user interacts with verification page.

**Section sources**
- [routes.py:436-444](file://app/auth/routes.py#L436-L444)
- [routes.py:559-561](file://app/auth/routes.py#L559-L561)
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)

### Relationship Between Registration and Subsequent Email Verification Flows
- Registration triggers OTP issuance via OTPService.send_email_otp_checked.
- The OTP is hashed and stored; delivery outcome is reported accurately.
- Verification completes the account creation and sets email_verified flags appropriately.
- Post-registration, existing email verification flows (e.g., /verify-email) remain available for already-authenticated users.

**Section sources**
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [pending_registration.py:569-712](file://app/auth/pending_registration.py#L569-L712)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

## Dependency Analysis
The registration flow depends on several services and utilities:

```mermaid
graph LR
A["Auth Routes"] --> B["Pending Registration Service"]
A --> C["OTP Service"]
B --> C
B --> D["Email Verification Service"]
C --> E["Email Delivery"]
A --> F["Flask Session"]
A --> G["Database"]
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

Coupling and cohesion:
- Auth routes coordinate high-level flow but delegate validation and persistence to dedicated services.
- Pending registration encapsulates OTP lifecycle, rate limiting, and atomic account creation.
- OTP service centralizes generation, hashing, storage, and delivery logic.
- Email verification service provides a single source of truth for verification state.

Potential circular dependencies:
- Lazy imports are used throughout to avoid circular imports at module load time.

External integrations:
- Email delivery via notification channel handlers.
- Cache-backed OTP storage and rate limiting counters.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

## Performance Considerations
- Input validation and length checks are lightweight and run early to fail fast.
- Pending registration avoids database writes until OTP verification succeeds, reducing write contention.
- OTP storage and verification use cache-backed operations with TTLs to minimize DB pressure.
- Rate limiting prevents abuse and protects downstream email delivery systems.
- Atomic account creation with IntegrityError handling ensures correctness under concurrency without excessive locking overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Validation failures:
  - Missing email when required: ensure email is provided or disable email requirement via owner settings.
  - Missing security question/answer: provide both when email is absent and email verification is not required.
  - Exceeding max length: trim inputs to meet constraints (username ≤ 64, password ≤ 128, email ≤ 255).
- Rate limiting:
  - If you see “Too many verification codes requested” or “Too many sign-up attempts,” wait for the retry_after window or change IP/email.
- OTP delivery failures:
  - Permanent failures (e.g., undeliverable address) return specific codes; correct the email or use a different address.
  - Transient failures trigger retries; if persistent, check mail server configuration.
- Session expiration:
  - If verification session expires, restart registration to obtain a new token.
- CSRF errors:
  - Ensure the csrf_token from the form is included in POST requests.

**Section sources**
- [routes.py:371-414](file://app/auth/routes.py#L371-L414)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)
- [register.html:34-36](file://templates/register.html#L34-L36)

## Conclusion
The standard registration flow enforces strict input validation, length constraints, and rate limiting while offering a secure verified path that proves email ownership before creating an account. The pending registration system isolates sensitive data in cache, issues OTPs safely, and atomically creates users upon successful verification. CSRF protection and careful session management ensure a robust and secure experience. Integration points with OTP and email verification services provide consistent behavior across flows.

[No sources needed since this section summarizes without analyzing specific files]