# User Registration & Login

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [register.html](file://templates/register.html)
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
This document explains the complete user registration and login authentication flow, including email verification, phone verification, security questions for no-email accounts, OTP-based verification, session creation, CSRF protection, role-based redirects, rate limiting, input validation, error handling, and security measures such as constant-time delays. It provides practical examples of forms and endpoints and addresses common issues like expired tokens, invalid credentials, and account lockout scenarios.

## Project Structure
The authentication system is implemented under the auth module with clear separation between HTTP routes, business services, OTP utilities, and verification state management:

- Routes handle HTTP requests, input sanitization, rate limiting, CSRF, and redirect logic.
- Services implement core business logic for registration, authentication, email verification, password reset, and 2FA.
- Pending registration stores signup payloads securely in Redis until OTP verification completes.
- OTP service generates, stores, verifies, and delivers OTPs via email or SMS.
- Email verification service centralizes verification state to avoid inconsistencies.

```mermaid
graph TB
Client["Client Browser"] --> Routes["Auth Routes<br/>register, verify-signup, login, verify-email, verify-phone"]
Routes --> Services["Auth Services<br/>register_user, authenticate_user, verify_email"]
Routes --> Pending["Pending Registration<br/>start_pending_registration, verify_pending_registration"]
Routes --> OTP["OTP Service<br/>generate, store, verify, send"]
Routes --> EmailSvc["Email Verification Service<br/>is_verified, mark_verified"]
Services --> DB[("Database")]
Pending --> Cache[("Redis / Cache")]
OTP --> Cache
OTP --> EmailProvider["Email Provider"]
OTP --> SMSProvider["SMS Provider"]
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

## Core Components
- Registration route validates inputs, enforces owner-controlled email verification requirement, supports optional phone, and either starts a pending registration (OTP-first) or creates the user immediately when email verification is disabled.
- Signup OTP verification creates the user only after OTP success, with attempt caging, rolling TTL, and dual rate limiting.
- Login route performs progressive IP-based delays, MFA checks for owners, session creation, device session tracking, KYC context resolution, and role-aware dashboard redirection.
- OTP service provides secure generation, HMAC-SHA256 hashing with peppered keys, constant-time comparison, purpose-scoped storage, and multi-channel delivery with retries and dev fallback.
- Email verification service ensures a single source of truth for verification status using timestamps and derived booleans.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

## Architecture Overview
The authentication architecture separates concerns across routes, services, OTP utilities, and verification state management. The registration flow uses a pending-registration pattern that proves inbox ownership before creating any database row. The login flow integrates MFA enforcement for owners, progressive delays, session rotation, and role-based landing pages.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Auth Routes"
participant S as "Auth Services"
participant P as "Pending Registration"
participant O as "OTP Service"
participant E as "Email Verification Service"
participant DB as "Database"
participant C as "Cache/Redis"
U->>R : POST /register
R->>P : start_pending_registration(username, password, email, ip, ua)
P->>O : generate_otp + hash_otp
P->>C : store payload (token, otp_hash, ttl)
P->>O : send_email_otp_checked(email, otp)
O-->>P : delivery result
P-->>R : PendingResult(token, message)
R->>R : render verify-signup page
U->>R : POST /verify-signup(code)
R->>P : verify_pending_registration(token, code)
P->>DB : create User + UserProfile + UserRole
P-->>R : VerifyResult(user, already_existed)
R-->>U : redirect to login
U->>R : POST /login(identifier, password)
R->>S : authenticate_user(identifier, password)
S->>DB : load User
S->>S : check active, locked, password
S->>S : MFA required? (owner TOTP/SMS)
S-->>R : AuthResult + payload
R->>R : rotate session, set device session
R-->>U : redirect by role/context
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)

## Detailed Component Analysis

### Registration Flow
Registration supports two paths:
- Verified path: When email verification is required, the form triggers a pending registration that stores hashed credentials and an OTP in cache, sends a verification code, and waits for OTP confirmation before creating the user.
- Unverified path: When email verification is disabled, the user is created immediately; if no email is provided, a security question and answer are required and a recovery code is generated.

Key behaviors:
- Input validation includes length limits and validator checks.
- Owner-controlled toggle determines whether email + OTP is mandatory.
- Phone number can be captured but remains unverified unless explicitly verified later.
- Security question and answer are validated and stored securely when email is absent.

```mermaid
flowchart TD
Start(["POST /register"]) --> Validate["Validate inputs<br/>username, password, email, phone"]
Validate --> RequireEmail{"Email verification required?"}
RequireEmail --> |Yes| Pending["start_pending_registration()<br/>hash password, store OTP, send email"]
RequireEmail --> |No| Create["register_user()<br/>create User + Profile + Role"]
Pending --> OTPPage["Render verify-signup page"]
OTPPage --> SubmitCode["POST /verify-signup(code)"]
SubmitCode --> Verify["verify_pending_registration()<br/>attempt cage, rolling TTL"]
Verify --> Created{"Success?"}
Created --> |Yes| Login["Redirect to login"]
Created --> |No| Error["Flash error, remaining attempts"]
Create --> NoEmail{"No email provided?"}
NoEmail --> |Yes| Recovery["Generate recovery code<br/>flash warning"]
NoEmail --> |No| Success["Flash success"]
Recovery --> Login
Success --> Login
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

### Signup OTP Verification
Signup OTP verification ensures the inbox is real before creating the account:
- Attempt cage destroys the payload after too many wrong codes.
- Rolling TTL extends while the user is active, up to a hard ceiling.
- Dual rate limiting protects per normalized email and per client IP.
- On success, the user record is created atomically with race-safe handling.

```mermaid
flowchart TD
Start(["POST /verify-signup"]) --> Load["Load pending token from session"]
Load --> Exists{"Payload exists?"}
Exists --> |No| Expired["Flash expired, redirect register"]
Exists --> |Yes| CheckCode["Validate 6-digit code"]
CheckCode --> Valid{"Correct OTP?"}
Valid --> |No| Cage["Increment attempts<br/>destroy if max reached"]
Cage --> Remaining["Flash remaining attempts"]
Valid --> |Yes| Create["Create verified User<br/>set email_verified_at"]
Create --> Done["Redirect to login"]
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)

### Login Flow
Login handles multiple security layers:
- Honeypot field detection for bots.
- IP-based rate limiting and progressive delays.
- Password validation with failed attempt tracking and account lockout.
- MFA enforcement for owners (TOTP preferred), with backup code support.
- Session rotation and device session creation.
- Email verification enforcement based on configuration.
- Role-based dashboard redirection and context resolution.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Auth Routes"
participant S as "Auth Services"
participant M as "MFA Helper"
participant D as "Dashboard Resolver"
U->>R : POST /login(identifier, password)
R->>R : Honeypot check, IP rate limit, progressive delay
R->>S : authenticate_user(identifier, password)
S->>S : Check active, locked, password
alt MFA Required
S-->>R : MFA_REQUIRED + payload
R->>M : _verify_mfa_token(user, mfa_code)
M-->>R : True/False
R->>R : Set mfa_verified flags, start server session
end
R->>R : Enforce owner MFA policy
R->>R : Enforce email verification if required
R->>D : Resolve default context + role dashboard
R-->>U : Redirect to next_page or dashboard
```

**Diagram sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-537](file://app/auth/services.py#L451-L537)

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-537](file://app/auth/services.py#L451-L537)

### OTP System
The OTP system provides secure generation, storage, verification, and delivery:
- Secure random OTP generation with configurable length.
- HMAC-SHA256 hashing with application secret pepper.
- Constant-time comparison for verification.
- Purpose-scoped storage with TTL and atomic consumption.
- Multi-channel delivery with retries, exponential backoff, and development fallback.

```mermaid
classDiagram
class OTPService {
+generate_otp(length) str
+hash_otp(otp) str
+verify_otp_hash(otp, expected_hash) bool
+store_otp(identifier, otp, purpose, ttl) bool
+verify_otp(identifier, otp, purpose) Tuple[bool, str]
+send_email_otp_checked(email, otp, purpose, user_id, max_retries, expires_in_minutes) Dict
+send_sms_otp(phone, otp, internal_user_id) Tuple[bool, Optional[str]]
+verify_sms_otp(phone, otp, internal_user_id) bool
+get_user_mfa_method(user_id) Optional[str]
}
```

**Diagram sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:788-820](file://app/auth/otp_service.py#L788-L820)

### Email Verification Service
The email verification service centralizes verification state:
- Single source of truth using timestamp `email_verified_at`.
- Derived booleans `email_verified` and `is_verified` kept in sync.
- Idempotent mark operations with audit logging.
- Property patching for template access.

```mermaid
flowchart TD
Start(["Check verification"]) --> Timestamp{"email_verified_at present?"}
Timestamp --> |Yes| Verified["Return True"]
Timestamp --> |No| NotVerified["Return False"]
Start2(["Mark verified"]) --> Already{"Already verified?"}
Already --> |Yes| Skip["Return False (no change)"]
Already --> |No| SetFields["Set email_verified_at, email_verified, is_verified"]
SetFields --> Audit["Audit log data change"]
Audit --> Commit["Commit transaction"]
```

**Diagram sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

**Section sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

### Phone Verification
Phone verification uses the owner-selected transport (SMS or email):
- GET renders the verification form with current phone and email status.
- POST validates the 6-digit code and marks phone verification status.
- Resend endpoint respects rate limits and clears previous UI state.

```mermaid
flowchart TD
Start(["GET /verify-phone"]) --> Render["Render form with phone/email status"]
Start2(["POST /verify-phone"]) --> Validate["Validate 6-digit code"]
Validate --> Verify["PhoneVerificationService.verify_code()"]
Verify --> Success{"Success?"}
Success --> |Yes| Mark["Set phone_verified flag<br/>redirect to profile overview"]
Success --> |No| Error["Flash invalid/expired code"]
```

**Diagram sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)

**Section sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)

### Practical Examples

#### Registration Form
The registration form collects username, password, optional email, optional phone, and security question/answer when email is not provided. It includes client-side validation and conditional rendering based on configuration.

**Section sources**
- [register.html:79-110](file://templates/register.html#L79-L110)

#### Login Endpoint
The login form includes CSRF token, honeypot field, and progressive security checks. It handles MFA challenges and redirects based on roles and contexts.

**Section sources**
- [login.html:388-416](file://templates/login.html#L388-L416)

## Dependency Analysis
The authentication system has clear dependency boundaries:
- Routes depend on services, pending registration, OTP service, and email verification service.
- Services depend on database models, audit logging, and notification services.
- OTP service depends on cache storage and external providers (email/SMS).
- Email verification service provides centralized state management.

```mermaid
graph TB
Routes["Auth Routes"] --> Services["Auth Services"]
Routes --> Pending["Pending Registration"]
Routes --> OTP["OTP Service"]
Routes --> EmailSvc["Email Verification Service"]
Services --> DB[("Database")]
Pending --> Cache[("Cache/Redis")]
OTP --> Cache
OTP --> Providers["Email/SMS Providers"]
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)

## Performance Considerations
- Rate limiting is applied at multiple levels: per-minute for registration, per-hour for OTP resend, per-minute for login attempts, and per-IP progressive delays.
- OTP storage uses Redis-backed cache with TTL management and atomic consumption to prevent replay attacks.
- Database transactions are minimized and optimized with flush operations where appropriate.
- Session rotation prevents fixation attacks and improves security posture.
- Progressive delays scale exponentially with failed attempts to deter brute force attacks.

## Troubleshooting Guide
Common issues and resolutions:
- **Expired tokens**: Pending registration sessions expire based on TTL and hard lifetime. Users must restart registration when expired.
- **Invalid credentials**: Login shows remaining attempts and may trigger security checks after threshold. Account lockout occurs after repeated failures.
- **Account lockout**: Accounts lock after 5 failed attempts for 15 minutes. Users must wait or contact support.
- **OTP delivery failures**: Email OTP uses retry logic with exponential backoff and development fallback. SMS OTP requires provider configuration.
- **MFA verification failures**: Owner accounts require TOTP setup. Backup codes provide recovery options.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [pending_registration.py:309-402](file://app/auth/pending_registration.py#L309-L402)
- [otp_service.py:220-399](file://app/auth/otp_service.py#L220-L399)

## Conclusion
The authentication system provides comprehensive registration and login functionality with robust security measures. The pending registration pattern ensures inbox verification before account creation, while the login flow integrates MFA, progressive delays, and role-based redirects. The OTP system offers secure generation, storage, and multi-channel delivery. Centralized email verification state management prevents inconsistencies. Rate limiting, input validation, and error handling ensure reliable operation under various conditions.