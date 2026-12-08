# Unverified Registration Path

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [registration_policy.py](file://app/auth/registration_policy.py)
- [register.html](file://templates/register.html)
- [auth_settings.html](file://templates/admin/owner/auth_settings.html)
- [user.py](file://app/identity/models/user.py)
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
9. [Security Implications](#security-implications)
10. [Conclusion](#conclusion)

## Introduction
This document explains the unverified registration path that allows a new account to be created without email verification when:
- The owner-controlled email verification toggle is disabled, or
- The user provides no email but supplies a security question and answer.

It covers parameter handling, validation rules, recovery code generation for non-email registrations, flash messages, redirect behavior after success, example requests, error handling, and security implications.

## Project Structure
The unverified registration flow spans three layers:
- Route layer: request parsing, policy checks, flash messaging, and redirect.
- Service layer: user creation, security-answer hashing, recovery-code generation, audit events, and notifications.
- Template layer: conditional UI for security question/answer fields based on configuration.

```mermaid
graph TB
Client["Client Browser"] --> RegisterRoute["Auth /register route"]
RegisterRoute --> Policy["email_verification_required()"]
RegisterRoute --> Validator["validate_registration()"]
RegisterRoute --> Service["register_user()"]
Service --> UserModel["User model<br/>security_question / security_answer_hash / recovery_code_hash"]
RegisterRoute --> Flash["Flask flash messages"]
RegisterRoute --> Redirect["Redirect to login"]
Template["register.html"] --> RegisterRoute
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [register.html:68-90](file://templates/register.html#L68-L90)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [register.html:68-90](file://templates/register.html#L68-L90)

## Core Components
- Owner-controlled toggle: `email_verification_required()` reads the live AuthConfiguration row and falls back to Flask config if needed. When false, email is not mandatory.
- Route handler: `/register` enforces minimum input lengths, validates inputs, branches into verified or unverified paths, flashes messages, and redirects to login.
- Service: `register_user()` creates the user, sets verification status, hashes the security answer, generates a one-time recovery code for non-email users, emits audit events, and triggers signup notifications.
- Model: `User.set_security_answer()` stores a salted scrypt hash; `verify_security_answer()` supports legacy upgrades.

Key behaviors:
- If email is provided and required by policy, the route uses pending OTP verification instead of immediate creation.
- If email is not provided, security question and answer are required, with a minimum answer length of 2 characters.
- For non-email registrations, a recovery code is generated and shown once via a warning flash message.
- After successful unverified registration, the user is redirected to the login page.

**Section sources**
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [user.py:381-410](file://app/identity/models/user.py#L381-L410)

## Architecture Overview
The unverified registration path is controlled by the owner’s toggle and enforced at both the route and service layers.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "/register route"
participant P as "email_verification_required()"
participant S as "register_user()"
participant M as "User model"
participant F as "Flash + Redirect"
U->>R : POST username/password/email/security_question/security_answer
R->>P : Check owner toggle
alt Email required and provided
R->>R : Start pending OTP verification
R-->>U : Redirect to verify-signup
else No email or toggle off
R->>R : Validate inputs and security credentials
R->>S : Create user (no email)
S->>M : Hash security answer, set is_verified=True
S->>S : Generate recovery_code for non-email
S-->>R : Return user
R->>F : Flash success or recovery-code warning
R-->>U : Redirect to login
end
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [user.py:381-410](file://app/identity/models/user.py#L381-L410)

## Detailed Component Analysis

### Owner-Controlled Toggle Resolution
- `email_verification_required()` resolves the current requirement from:
  - Live `AuthConfiguration.email_verification_required` row.
  - Flask config `REQUIRE_EMAIL_VERIFICATION` fallback.
  - Default to False if neither is available.
- The Auth Settings page exposes the “Require Email Verification” switch used by owners.

Practical effect:
- When the toggle is disabled, the route does not require an email and proceeds directly to unverified registration.
- When enabled, email is required and the route uses the pending OTP verification flow.

**Section sources**
- [registration_policy.py:16-55](file://app/auth/registration_policy.py#L16-L55)
- [auth_settings.html:394-401](file://templates/admin/owner/auth_settings.html#L394-L401)

### Route Validation and Branching
At `/register`:
- Inputs are trimmed and normalized.
- If email verification is required and no email is provided, a danger flash is shown and the form is re-rendered.
- If no email is provided:
  - Security question is required.
  - Security answer is required.
  - Security answer must be at least 2 characters long.
- Input length limits are enforced for username, password, and optional email.
- Validation function returns user-friendly messages.
- If email is provided and required, the route starts pending registration and redirects to `/verify-signup`.
- Otherwise, it calls `register_user()` and handles exceptions safely.

After successful unverified registration:
- If no email was provided, a warning flash includes the recovery code.
- If email was provided, a success flash indicates the user can log in.
- In all cases, the route redirects to the login page.

Example unverified registration request:
- Method: POST
- Form fields:
  - username
  - password
  - email: empty
  - security_question: selected value
  - security_answer: string with at least 2 characters

Expected outcome:
- Warning flash containing the recovery code.
- Redirect to login.

Error handling examples:
- Missing security question: danger flash instructs to provide it.
- Missing security answer: danger flash instructs to provide it.
- Short security answer: danger flash requires at least 2 characters.
- Invalid inputs: danger flash with validation message.
- Backend exception: rollback, logging, and danger flash indicating temporary unavailability.

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)

### Service-Level Creation and Recovery Code Generation
`register_user()`:
- Logs an attempt and checks for existing username/email.
- When no email is provided:
  - Requires both security question and answer; otherwise raises ValueError.
  - Generates a recovery code using a secure token generator.
  - Stores the hashed security answer via the User model.
  - Sets `is_verified = True` for non-email accounts.
  - Optionally stores a hashed recovery code on the user record.
- Commits the transaction, assigns default role, creates profile, emits audit events, and sends signup notifications.

Important notes:
- Non-email accounts are immediately active and verified.
- The recovery code is attached to the returned object for one-time display in the route.
- Audit logs include flags like `has_security_question` and `email_provided`, but never the raw recovery code.

**Section sources**
- [services.py:246-445](file://app/auth/services.py#L246-L445)

### User Model Security Answer Storage
- `set_security_answer()` normalizes the answer and stores a salted scrypt hash.
- `verify_security_answer()` accepts legacy formats and upgrades them transparently.
- Empty answers raise ValueError.

This ensures stored secrets are protected and compatible with historical records.

**Section sources**
- [user.py:381-410](file://app/identity/models/user.py#L381-L410)

### Template Behavior for Security Question Section
- The template conditionally renders the security question section when email verification is not required.
- JavaScript shows/hides the section based on whether the user interacts with the email field and whether it remains empty.
- The form posts all fields including `security_question` and `security_answer`.

**Section sources**
- [register.html:68-90](file://templates/register.html#L68-L90)
- [register.html:109-146](file://templates/register.html#L109-L146)

## Dependency Analysis
The unverified registration path depends on:
- Policy module for owner-controlled toggle resolution.
- Validators for input normalization and constraints.
- Services for user creation, hashing, and audit emission.
- Templates for conditional UI and client-side behavior.
- User model for secure storage of security answers and optional recovery code hash.

```mermaid
graph LR
A["/register route"] --> B["email_verification_required()"]
A --> C["validate_registration()"]
A --> D["register_user()"]
D --> E["User.set_security_answer()"]
D --> F["Audit events"]
D --> G["Signup notification"]
A --> H["Flash messages"]
A --> I["Redirect to login"]
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [user.py:381-410](file://app/identity/models/user.py#L381-L410)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)

## Performance Considerations
- Rate limiting protects `/register` from abuse.
- Pending OTP verification is bypassed for unverified registrations, avoiding extra IO for email delivery.
- Security answer hashing uses a deliberate slow hash (scrypt), which is appropriate for secrets but should be considered under high load.
- Audit and notification emissions occur after commit to avoid blocking critical writes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing security question: Ensure the form submits `security_question` when email is empty.
- Missing security answer: Ensure the form submits `security_answer` when email is empty.
- Short security answer: Provide at least 2 characters.
- Duplicate username or email: Change the username or use a different email.
- Temporary backend failure: Retry later; the route rolls back and shows a danger flash.

Validation and flash messages are rendered on the register page, so inspect the alert area for precise feedback.

**Section sources**
- [routes.py:391-495](file://app/auth/routes.py#L391-L495)

## Security Implications
- Immediate verification: Non-email accounts are marked verified and active upon registration. This reduces friction but increases risk if the owner disables email verification broadly.
- Security question strength: The minimum answer length is 2 characters. Consider enforcing stronger policies (e.g., longer answers, complexity rules) to mitigate guessability.
- Recovery code exposure: The recovery code is displayed once in a warning flash. Users must save it securely; it acts as a recovery secret.
- Secret storage: Security answers are stored as salted scrypt hashes, protecting against plaintext leakage.
- Audit trail: Registration attempts and outcomes are logged with sensitive details redacted.

Recommendations:
- Keep email verification enabled unless there is a strong operational reason to disable it.
- Enforce stricter security answer requirements.
- Educate users to store the recovery code securely and treat it as a credential.
- Monitor registration spikes and consider additional rate limiting or CAPTCHA for unverified flows.

[No sources needed since this section summarizes security considerations]

## Conclusion
The unverified registration path enables fast onboarding when the owner disables email verification or when users opt out of email by providing a security question and answer. It enforces minimal validation, generates a one-time recovery code for non-email accounts, and redirects users to login after success. While convenient, this pathway lowers the verification barrier and should be used with caution, strong security-answer policies, and clear user guidance about recovery codes.

[No sources needed since this section summarizes without analyzing specific files]