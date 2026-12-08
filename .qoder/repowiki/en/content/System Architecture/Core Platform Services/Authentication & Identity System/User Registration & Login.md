# User Registration & Login

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [registration_policy.py](file://app/auth/registration_policy.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [password_policy.py](file://app/auth/password_policy.py)
- [sessions.py](file://app/auth/sessions.py)
- [validators.py](file://app/auth/validators.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
- [email.py](file://app/auth/email.py)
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
This document explains the user registration and login functionality, including email verification, phone verification, password validation, account activation, credential validation, session creation, and multi-factor authentication (MFA). It also covers registration policies, validation rules, error handling, security measures such as rate limiting and brute-force protection, and practical examples for forms, decorators, and workflows. The goal is to make these flows understandable for both developers and non-technical readers while remaining grounded in the actual codebase.

## Project Structure
The authentication subsystem is organized around Flask blueprints and services:
- Routes handle HTTP endpoints for register, verify-signup, verify-email, verify-phone, login, logout, and recovery.
- Services implement business logic for registration, authentication, OTP, and session management.
- Policies define owner-controlled toggles like whether email verification is required.
- Email and phone verification services coordinate OTP generation, storage, delivery, and verification.
- Password policy enforces complexity requirements.
- Sessions manage server sessions and device sessions with audit logging.

```mermaid
graph TB
subgraph "HTTP Layer"
R["auth routes<br/>register / verify-signup / verify-email / verify-phone / login"]
end
subgraph "Auth Services"
S["services.py<br/>register_user / authenticate_user / verify_email"]
P["pending_registration.py<br/>start_pending_registration / verify_pending_registration"]
E["email.py<br/>send_verification_email / verify_email_code"]
PV["phone_verification.py<br/>PhoneVerificationService"]
PS["password_policy.py<br/>PasswordPolicy"]
VS["validators.py<br/>validate_registration"]
RP["registration_policy.py<br/>email_verification_required"]
SV["sessions.py<br/>start_server_session / start_device_session"]
EVS["email_verification_service.py<br/>EmailVerificationService"]
end
R --> RP
R --> VS
R --> S
R --> P
R --> E
R --> PV
R --> SV
S --> EVS
E --> EVS
PV --> EVS
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)
- [validators.py:18-48](file://app/auth/validators.py#L18-L48)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)
- [validators.py:18-48](file://app/auth/validators.py#L18-L48)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)

## Core Components
- Registration route orchestrates input validation, owner-controlled email verification requirement, pending OTP flow, or direct account creation when email verification is disabled.
- Pending registration service stores a hashed payload in Redis, sends an OTP, and atomically creates the user on successful verification with attempt limits and dual rate limiting.
- Email verification service provides a single source of truth for email verification state and exposes helpers/decorators.
- Phone verification service coordinates OTP delivery via SMS or email based on configuration, updates phone verification flags, and supports moderator assistance flows.
- Authentication service validates credentials, enforces lockout, handles MFA, and creates server/device sessions.
- Session utilities create and revoke server and device sessions with audit logging.
- Validators and password policy enforce username, email, and password rules.
- Registration policy centralizes whether email verification is required.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [validators.py:18-48](file://app/auth/validators.py#L18-L48)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)

## Architecture Overview
The system separates concerns across HTTP routes, services, and persistence/session layers. Registration can proceed through two paths:
- Verified path: prove inbox via OTP before creating any database row.
- Unverified path: create account immediately if email verification is not required by policy.

Login performs credential checks, optional MFA challenge, session creation, and post-login redirects based on roles and context.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth routes"
participant Policy as "registration_policy"
participant Pending as "pending_registration"
participant EmailSvc as "email verification service"
participant AuthSvc as "services"
participant Sessions as "sessions"
Note over Client,Routes : Registration
Client->>Routes : POST /register
Routes->>Policy : email_verification_required()
alt Email verification required
Routes->>Pending : start_pending_registration(...)
Pending-->>Routes : token + message
Routes->>Client : redirect to /verify-signup
Client->>Routes : POST /verify-signup (code)
Routes->>Pending : verify_pending_registration(token, code)
Pending-->>Routes : user created
Routes->>Client : redirect to /login
else No email verification
Routes->>AuthSvc : register_user(...)
AuthSvc-->>Routes : user
Routes->>Client : redirect to /login
end
Note over Client,Routes : Login
Client->>Routes : POST /login
Routes->>AuthSvc : authenticate_user(identifier, password)
alt MFA required
Routes->>Routes : _verify_mfa_token(user, mfa_code)
Routes->>Sessions : start_server_session(...)
Routes->>Client : redirect to dashboard
else Success
Routes->>Sessions : start_server_session(...)
Routes->>Client : redirect to dashboard
end
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-572](file://app/auth/routes.py#L502-L572)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

## Detailed Component Analysis

### Registration Flow
- Input validation:
  - Username length and allowed characters.
  - Password strength (minimum length and character categories).
  - Email normalization and validation pipeline (syntax, disposable domains, MX check).
- Owner-controlled policy:
  - If email verification is required, the flow uses pending registration; otherwise, it proceeds directly to account creation.
- Verified path:
  - Hash password, store payload in Redis under a random token, send OTP via email, and require OTP verification before creating the user.
  - Rate limiting per email and IP, attempt cage for OTP, rolling TTL with keep-alive, and race-safe creation.
- Unverified path:
  - Create user, assign default role, create profile, set verification flags according to policy, and log audit events.

```mermaid
flowchart TD
Start(["POST /register"]) --> Validate["Validate inputs<br/>username, password, email"]
Validate --> Policy{"Email verification required?"}
Policy --> |Yes| Pending["Start pending registration<br/>store payload + OTP"]
Pending --> SendOTP["Send OTP via email"]
SendOTP --> RedirectVerify["Redirect to /verify-signup"]
RedirectVerify --> VerifyCode["POST /verify-signup (code)"]
VerifyCode --> CheckAttempts{"Attempts < limit?"}
CheckAttempts --> |No| DestroyPayload["Destroy payload<br/>expired/too many attempts"]
DestroyPayload --> EndFail(["Return to /register"])
CheckAttempts --> |Yes| CreateUser["Create verified user<br/>roles + profile"]
CreateUser --> SuccessReg(["Redirect to /login"])
Policy --> |No| DirectCreate["Directly create user<br/>assign role + profile"]
DirectCreate --> SuccessReg
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [validators.py:18-48](file://app/auth/validators.py#L18-L48)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

### Email Verification (Existing Accounts)
- Resend verification email generates and stores a 6-digit OTP, then delivers via email.
- Verification endpoint validates the code, marks the email verified using the canonical service, and updates session state.
- A decorator ensures views requiring verified email redirect appropriately.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth routes"
participant Email as "email.py"
participant EVS as "email_verification_service"
Client->>Routes : GET /verify-email
Routes->>Email : send_verification_email(user)
Email-->>Routes : success/failure
Client->>Routes : POST /verify-email (code)
Routes->>Email : verify_email_code(user_id, code)
Email->>EVS : mark_verified(user)
EVS-->>Email : changed?
Email-->>Routes : success/message
Routes->>Client : redirect
```

**Diagram sources**
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [email.py:83-133](file://app/auth/email.py#L83-L133)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)

**Section sources**
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [email.py:83-133](file://app/auth/email.py#L83-L133)
- [email_verification_service.py:18-92](file://app/auth/email_verification_service.py#L18-L92)
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)

### Phone Verification
- Requesting a code validates that the user has an email and that email is verified, persists OTP, and delivers via SMS or email depending on configuration.
- Verifying the code updates phone verification flags on both user and profile.
- Moderator assistance allows generating a new OTP and notifying moderators when enabled.

```mermaid
flowchart TD
Start(["POST /send-phone-verification"]) --> Validate["Check email + phone presence"]
Validate --> Deliver{"Transport = SMS?"}
Deliver --> |Yes| SendSMS["Send SMS OTP"]
Deliver --> |No| SendEmail["Send Email OTP"]
SendSMS --> UpdateUI["Set 'code sent' flag"]
SendEmail --> UpdateUI
UpdateUI --> Verify["POST /verify-phone (code)"]
Verify --> CheckEmailVerified{"Email verified?"}
CheckEmailVerified --> |No| Error["Error: verify email first"]
CheckEmailVerified --> |Yes| ConsumeOTP["Consume OTP"]
ConsumeOTP --> SetFlags["Set phone_verified flags"]
SetFlags --> Done(["Redirect to account overview"])
```

**Diagram sources**
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:210-238](file://app/auth/phone_verification.py#L210-L238)

**Section sources**
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:210-238](file://app/auth/phone_verification.py#L210-L238)

### Login Process and MFA
- Login enforces rate limiting, honeypot detection, progressive delays, and IP-based counters.
- Credential validation returns structured results: not found, inactive, locked, invalid credentials, MFA required, or success.
- MFA flow:
  - For owners, mandatory TOTP enrollment may be enforced; otherwise, standard MFA challenge is presented.
  - On success, server session and device session are created, and session data is rotated to prevent fixation.
- Post-login:
  - Enforce email verification if required by configuration.
  - Resolve default context and redirect to appropriate dashboard.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth routes"
participant AuthSvc as "services"
participant MFA as "_verify_mfa_token"
participant Sessions as "sessions"
Client->>Routes : POST /login
Routes->>AuthSvc : authenticate_user(identifier, password)
alt MFA required
Routes->>Routes : render MFA form
Client->>Routes : POST /login (mfa_code)
Routes->>MFA : verify MFA token
MFA-->>Routes : verified?
Routes->>Sessions : start_server_session(...)
Routes->>Client : redirect to dashboard
else Success
Routes->>Sessions : start_server_session(...)
Routes->>Client : redirect to dashboard
end
```

**Diagram sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

**Section sources**
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

### Password Validation and Policy
- Registration validators enforce minimum length and category requirements.
- Password policy defines complexity rules, forbidden patterns, and expiration checks.
- Recovery without email uses security question verification and resets password securely.

```mermaid
flowchart TD
Start(["Password input"]) --> Length["Min length check"]
Length --> Categories["Uppercase/Lowercase/Digit/Special"]
Categories --> Forbidden["Forbidden patterns/sequences"]
Forbidden --> UserInfo["Check against user info"]
UserInfo --> Result{"Valid?"}
Result --> |Yes| Accept["Accept password"]
Result --> |No| Reject["Return errors"]
```

**Diagram sources**
- [validators.py:8-15](file://app/auth/validators.py#L8-L15)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)

**Section sources**
- [validators.py:8-15](file://app/auth/validators.py#L8-L15)
- [password_policy.py:14-85](file://app/auth/password_policy.py#L14-L85)

### Account Activation and Deactivation
- Deactivate account sets active flag to false and logs out the user.
- Activate/deactivate operations emit audit events and update session state accordingly.

**Section sources**
- [routes.py:810-821](file://app/auth/routes.py#L810-L821)
- [services.py:1069-1091](file://app/auth/services.py#L1069-L1091)

## Dependency Analysis
Key dependencies and relationships:
- Routes depend on services, policies, and session utilities.
- Pending registration depends on OTP service and Redis-backed store.
- Email verification depends on OTP service and canonical verification service.
- Phone verification depends on OTP service and configuration model.
- Authentication depends on OTP service and session utilities.

```mermaid
graph LR
Routes["auth routes"] --> Services["services"]
Routes --> Pending["pending_registration"]
Routes --> Email["email"]
Routes --> Phone["phone_verification"]
Routes --> Sessions["sessions"]
Services --> EmailV["email_verification_service"]
Email --> EmailV
Phone --> EmailV
Pending --> OTP["otp_service"]
Email --> OTP
Phone --> OTP
Services --> OTP
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

## Performance Considerations
- Rate limiting at multiple layers:
  - Route-level limits for register, verify-signup, resend, and login.
  - Per-email and per-IP limits for signup OTPs.
  - IP-based counters with progressive delays and captcha triggers.
- Redis-backed OTP storage and TTL management reduce DB load and enable fast verification.
- Rolling TTL for pending registrations keeps engaged users from timing out mid-entry.
- Audit logging is decoupled from critical paths to avoid blocking.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate emails:
  - Pre-check returns a friendly message; DB constraint is the backstop.
  - In pending registration, duplicate detection prevents creation and suggests logging in.
- Invalid credentials:
  - Login shows remaining attempts and locks accounts after threshold.
  - Progressive delay and captcha appear after repeated failures.
- Verification timeouts:
  - Pending registration uses hard lifetime ceiling; resends refresh OTP but not lifetime.
  - Keep-alive endpoint extends TTL while user is actively verifying.
- Email delivery failures:
  - OTP storage is invalidated on failed send; user is prompted to retry.
- Phone verification blocked due to unverified email:
  - Ensure email is verified before initiating phone verification.

**Section sources**
- [pending_registration.py:185-306](file://app/auth/pending_registration.py#L185-L306)
- [pending_registration.py:473-566](file://app/auth/pending_registration.py#L473-L566)
- [routes.py:890-1357](file://app/auth/routes.py#L890-L1357)
- [email.py:25-80](file://app/auth/email.py#L25-L80)
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)

## Conclusion
The registration and login system combines robust validation, owner-controlled policies, OTP-based verification, and secure session management. Security measures include rate limiting, attempt cages, progressive delays, and MFA enforcement. Email and phone verification use a single source of truth and configurable delivery transports. The flows are designed to be resilient against duplicates, invalid credentials, and verification timeouts while providing clear user feedback and audit trails.

[No sources needed since this section summarizes without analyzing specific files]