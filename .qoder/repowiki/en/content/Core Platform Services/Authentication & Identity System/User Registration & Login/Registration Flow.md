# Registration Flow

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [register.html](file://templates/register.html)
- [test_mobile_registration_api.py](file://tests/auth/test_mobile_registration_api.py)
- [reistration & user mgt.md](file://Readme's/reistration & user mgt.md)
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
This document explains the complete user registration flow, including both dual-path behaviors:
- Verified path: email OTP verification before account creation.
- Unverified path: immediate account creation when no email is provided and security questions are supplied (subject to owner configuration).

It covers form validation, length constraints, error handling, rate limiting, CSRF token handling, session management, redirect logic, and integration with the pending registration service for verified accounts and the direct registration service for unverified accounts.

## Project Structure
The registration feature spans a small set of focused components:
- Web route that handles GET/POST for the registration form and the OTP verification page.
- Direct registration service for immediate account creation.
- Pending registration service for email-first verification.
- Registration template that renders the form and toggles security question fields based on configuration.

```mermaid
graph TB
Client["Browser"] --> Route["auth.register<br/>GET /register<br/>POST /register"]
Route --> Template["register.html"]
Route --> Validator["validate_registration()"]
Route --> Policy["email_verification_required()"]
Route --> Pending["start_pending_registration()"]
Route --> Direct["register_user()"]
Route --> VerifyRoute["auth.verify_signup<br/>GET/POST /verify-signup"]
VerifyRoute --> PendingVerify["verify_pending_registration()"]
Pending --> OTP["OTPService<br/>send_email_otp_checked()"]
Pending --> Store["Redis store<br/>pending signup payload"]
PendingVerify --> DB["Create User + Profile<br/>+ default role"]
Direct --> DB
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:250-449](file://app/auth/services.py#L250-L449)
- [register.html:34-90](file://templates/register.html#L34-L90)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:250-449](file://app/auth/services.py#L250-L449)
- [register.html:34-90](file://templates/register.html#L34-L90)

## Core Components
- Registration route: parses inputs, enforces length and policy rules, validates input, then branches into verified or unverified paths.
- Direct registration service: creates a user immediately when allowed, sets verification flags, assigns default role, creates profile, emits audit events, and returns a recovery code for no-email accounts.
- Pending registration service: validates email, checks uniqueness, applies per-email and per-IP rate limits, stores a hashed password and OTP hash in Redis, sends an OTP, and later atomically creates the verified user.
- Verification route: reads the pending token from session, verifies OTP with attempt cage, creates the user if valid, cleans up session, and redirects to login.
- Registration template: includes CSRF token, optional phone field, conditional security question section, and client-side validation helpers.

Key responsibilities and boundaries:
- Input parsing and policy gating occur in the route.
- Business validation and persistence live in services.
- Email proof-of-possession and race-safe creation live in the pending registration service.
- UI rendering and client-side UX live in the template.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:250-449](file://app/auth/services.py#L250-L449)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [register.html:34-90](file://templates/register.html#L34-L90)

## Architecture Overview
The system supports two registration modes controlled by an owner toggle:
- Verified path: requires email; OTP proves inbox ownership before any database row is created.
- Unverified path: allows immediate account creation without email when security question and answer are provided.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "auth.register"
participant V as "validate_registration()"
participant P as "start_pending_registration()"
participant O as "OTPService"
participant S as "verify_pending_registration()"
participant D as "register_user()"
U->>R : POST /register {username,password,email?,phone?,security_question?,security_answer?}
R->>V : Validate username/password/email
alt Email required and provided
R->>P : Start pending registration
P->>O : Send 6-digit OTP via email
O-->>P : Delivery result
P-->>R : PendingResult(token,message)
R->>R : Store token in session
R-->>U : Redirect to /verify-signup
U->>R : POST /verify-signup {code}
R->>S : Verify OTP and create user
S-->>R : VerifyResult(user,already_existed)
R-->>U : Redirect to /login
else No email or email not required
R->>D : Create user directly
D-->>R : User (+ recovery_code if no email)
R-->>U : Redirect to /login
end
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:250-449](file://app/auth/services.py#L250-L449)

## Detailed Component Analysis

### Registration Endpoint Implementation
The registration endpoint performs:
- Field extraction and normalization (strip whitespace, coerce None).
- Owner-controlled requirement for email verification.
- Conditional requirement for security question and answer when email is absent.
- Length constraints for username, password, and email.
- Validation through validate_registration.
- Branching to either pending registration or direct registration.
- Session handling for pending token and email.
- Flash messages and redirects.

Input validation rules and constraints:
- Username maximum length enforced.
- Password maximum length enforced.
- Email maximum length enforced when present.
- Security answer minimum length enforced when email is absent.
- validate_registration enforces additional business rules.

Error handling:
- Validation failures flash warnings and re-render the form.
- Backend exceptions during direct registration roll back the transaction and show a generic message.
- Pending registration failures surface friendly messages and suggestions.

Rate limiting:
- The registration route is limited to 10 requests per minute.

CSRF token handling:
- The template includes a hidden csrf_token field submitted with the form.

Session management:
- For verified path, only opaque token and email are stored in session; credentials never enter the session.

Redirect logic:
- Verified path redirects to /verify-signup.
- Successful direct registration redirects to /login.

Practical example flows:
- Verified path: submit email → receive OTP → verify → account created → redirect to login.
- Unverified path: submit without email but with security question/answer → account created → redirect to login with recovery code warning.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [register.html:34-90](file://templates/register.html#L34-L90)

### Form Validation and Security Question Handling
Client-side behavior:
- The template conditionally shows the security question section when email verification is not required.
- JavaScript toggles visibility based on email field interaction and input.
- Bootstrap validation prevents submission when required fields are empty.

Server-side behavior:
- If email is missing, security question and answer become mandatory.
- Security answer must be at least 2 characters.
- validate_registration enforces additional constraints.

Edge cases:
- When email verification is required by policy, the security question section is hidden and email becomes mandatory.
- If the user clears the email after interacting, the security section appears again.

**Section sources**
- [register.html:68-90](file://templates/register.html#L68-L90)
- [register.html:109-146](file://templates/register.html#L109-L146)
- [routes.py:391-414](file://app/auth/routes.py#L391-L414)

### Verified Path: Email OTP Before Account Creation
Flow highlights:
- start_pending_registration validates email syntax and disposable domains, checks uniqueness, applies per-email and per-IP rate limits, hashes the password, stores OTP hash and payload in Redis, and sends a 6-digit OTP.
- The route stores only the opaque token and email in session.
- verify_pending_registration enforces a 6-digit numeric code, tracks attempts, destroys the payload after too many failures, and atomically creates the user on success.
- On success, the pending payload and email index are deleted, session is cleared, and the user is redirected to login.

Security protections:
- Attempt cage: wrong codes increment attempts; exceeding the limit deletes the payload.
- Dual rate limiting: per normalized email and per IP address.
- Rolling TTL with hard ceiling: keep-alive extends while active but cannot exceed the hard lifetime.
- Race-safe creation: concurrent verifications converge on one account using integrity error handling.

Integration points:
- OTPService generates and sends OTPs.
- Redis-backed store persists pending payloads and OTP hashes.
- Database writes happen only after successful OTP verification.

**Section sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)

### Unverified Path: Immediate Account Creation Without Email
Behavior:
- When email is not provided and security question/answer are supplied, register_user creates the user immediately.
- The user is marked active and verified when no email is provided.
- A recovery code is generated and surfaced once to the user.
- Default role assignment and profile creation occur within the same transaction.

Validation and auditing:
- Duplicate username and email checks raise clear errors.
- Forensic audit logs capture attempts, blocks, and completions.

Error handling:
- ValueError exceptions bubble up to the route, which rolls back the session and flashes appropriate messages.

**Section sources**
- [services.py:250-449](file://app/auth/services.py#L250-L449)
- [routes.py:447-492](file://app/auth/routes.py#L447-L492)

### Rate Limiting Protection
Registration route:
- Limited to 10 requests per minute.

Verified path OTP resend:
- Resend endpoint limited to 5 per hour.

Keep-alive endpoint:
- Limited to 60 per hour.

Pending registration internal limits:
- Per-email and per-IP send limits enforced inside start_pending_registration and resend_pending_otp.

**Section sources**
- [routes.py:361-363](file://app/auth/routes.py#L361-L363)
- [routes.py:575-605](file://app/auth/routes.py#L575-L605)
- [routes.py:608-627](file://app/auth/routes.py#L608-L627)
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)

### CSRF Token Handling
- The registration form includes a hidden csrf_token field populated by the server.
- The backend does not perform explicit CSRF validation in the analyzed route; the presence of the token in the form is the primary mechanism shown.

**Section sources**
- [register.html:34-36](file://templates/register.html#L34-L36)

### Session Management During Registration
- Verified path stores only the opaque token and email in session; credentials are never stored in session.
- On successful verification, the token and email are removed from session.
- Expired sessions redirect users back to the registration form.

**Section sources**
- [routes.py:436-444](file://app/auth/routes.py#L436-L444)
- [routes.py:520-572](file://app/auth/routes.py#L520-L572)

### Integration With Services
- Pending registration service integrates with OTPService for OTP generation and delivery, and uses Redis-backed storage for pending payloads.
- Direct registration service integrates with role provisioning, profile creation, audit logging, and notification services.

**Section sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [services.py:250-449](file://app/auth/services.py#L250-L449)

### Practical Examples
- Verified path submission:
  - POST /register with username, password, and email.
  - Response: flash message instructing to check email; redirect to /verify-signup.
  - POST /verify-signup with 6-digit code.
  - Response: flash message indicating account created; redirect to /login.

- Unverified path submission:
  - POST /register with username, password, security question, and security answer.
  - Response: flash message with recovery code; redirect to /login.

- API mobile test expectations:
  - Mobile registration can return a pending status with a registration token when OTP is required.
  - When OTP is not required, canonical register service is used.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [test_mobile_registration_api.py:35-68](file://tests/auth/test_mobile_registration_api.py#L35-L68)

## Dependency Analysis
```mermaid
graph LR
RegisterRoute["auth.register"] --> Validate["validate_registration()"]
RegisterRoute --> Policy["email_verification_required()"]
RegisterRoute --> Pending["start_pending_registration()"]
RegisterRoute --> Direct["register_user()"]
VerifyRoute["auth.verify_signup"] --> PendingVerify["verify_pending_registration()"]
Pending --> OTP["OTPService"]
Pending --> Store["Redis store"]
PendingVerify --> DB["User + UserProfile + UserRole"]
Direct --> DB
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:250-449](file://app/auth/services.py#L250-L449)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:250-449](file://app/auth/services.py#L250-L449)

## Performance Considerations
- Avoid creating database rows until email ownership is proven in the verified path to reduce unnecessary writes and unique-index contention.
- Use Redis-backed pending payloads to keep sensitive data out of the database and enable fast TTL-based expiration.
- Apply dual rate limiting (per email and per IP) to mitigate abuse without overloading the database.
- Keep session payloads minimal (opaque token and email) to avoid leaking credentials and reduce session size.
- Ensure post-commit side effects (notifications, audits) do not fail the registration; wrap them in try/except blocks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Too many verification codes requested:
  - Cause: per-email or per-IP rate limit exceeded.
  - Resolution: wait for the retry window indicated in the message.

- Too many failed attempts:
  - Cause: OTP attempt cage triggered.
  - Resolution: request a new verification code or restart registration.

- Your verification session expired:
  - Cause: pending payload TTL or hard deadline reached.
  - Resolution: restart registration; use keep-alive while actively verifying.

- Invalid or malformed code:
  - Cause: code not 6 digits or not numeric.
  - Resolution: re-enter the code from the email.

- Backend registration error:
  - Cause: exception during direct registration.
  - Resolution: check logs; ensure database connectivity and role/profile creation succeed.

- Recovery code not displayed:
  - Cause: direct registration did not return recovery code attribute.
  - Resolution: fallback generates a placeholder; ensure service returns recovery_code when applicable.

**Section sources**
- [pending_registration.py:122-164](file://app/auth/pending_registration.py#L122-L164)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [routes.py:461-470](file://app/auth/routes.py#L461-L470)
- [routes.py:546-572](file://app/auth/routes.py#L546-L572)

## Conclusion
The registration flow implements a robust dual-path design:
- Verified path ensures inbox ownership before account creation, with strong protections against brute force, duplication, and abuse.
- Unverified path enables immediate account creation when security questions are provided, with recovery code generation and proper auditing.

Together, these components provide secure, configurable, and user-friendly registration experiences with clear validation, error handling, rate limiting, CSRF token inclusion, and careful session management.

[No sources needed since this section summarizes without analyzing specific files]