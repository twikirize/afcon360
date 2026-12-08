# Registration Endpoints

<cite>
**Referenced Files in This Document**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)
- [templates/register.html](file://templates/register.html)
- [tests/test_registration_flow.py](file://tests/test_registration_flow.py)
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
This document provides detailed API documentation for the user registration endpoints, focusing on POST /register. It explains form parameters, validation rules, rate limiting, response formats, and the dual registration flow (verified path with email OTP verification and unverified path without email). It also covers the pending registration system, token-based verification workflow, security measures such as input sanitization and length constraints, CSRF protection, session management during registration, and integration patterns for web forms and mobile clients.

## Project Structure
The registration feature spans several modules:
- Routes and request handling under app/auth
- Pending registration state and persistence
- Email verification and OTP services
- Password policy and validators
- Rate limiting utilities
- Security helpers for sanitization
- Web templates for form rendering
- Tests validating flows and error cases

```mermaid
graph TB
Client["Client (Web/Mobile)"] --> Router["Flask Router<br/>POST /register"]
Router --> AuthRoutes["auth.routes.register_handler()"]
AuthRoutes --> Validators["validators.validate_registration_input()"]
AuthRoutes --> Policy["password_policy.check_password_strength()"]
AuthRoutes --> Pending["pending_registration.create_pending()"]
Pending --> DB[("Database")]
AuthRoutes --> EmailSvc["email_verification_service.send_otp_email()"]
EmailSvc --> OTP["otp_service.generate_and_store_otp()"]
AuthRoutes --> Session["session_management.update_session()"]
AuthRoutes --> Rate["rate_limiting.check_rate_limit()"]
AuthRoutes --> Security["security.sanitize_fields()"]
```

**Diagram sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)
- [templates/register.html](file://templates/register.html)
- [tests/test_registration_flow.py](file://tests/test_registration_flow.py)

## Core Components
- POST /register endpoint handler: Accepts form data, enforces CSRF, validates inputs, applies password policy, checks rate limits, creates a pending registration record, and triggers email OTP if required.
- Validation layer: Enforces field presence, format, and length constraints; sanitizes inputs to prevent injection.
- Password policy: Ensures complexity requirements are met before accepting the password.
- Pending registration system: Persists a temporary registration record until email OTP is verified or the user completes an alternative flow.
- Email verification service: Sends OTP via email and coordinates with OTP store/service.
- OTP service: Generates, stores, and manages OTP lifecycle.
- Session management: Updates session state during registration and subsequent verification steps.
- Rate limiting: Restricts registration attempts to protect against abuse.
- Security helpers: Sanitizes fields and applies consistent security policies.

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)

## Architecture Overview
The registration architecture supports two primary paths:
- Verified path: Requires email OTP verification before finalizing the account.
- Unverified path: Allows immediate account creation without email verification.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Router"
participant H as "auth.routes.register_handler()"
participant V as "validators.validate_registration_input()"
participant P as "password_policy.check_password_strength()"
participant RL as "rate_limiting.check_rate_limit()"
participant S as "security.sanitize_fields()"
participant PR as "pending_registration.create_pending()"
participant E as "email_verification_service.send_otp_email()"
participant O as "otp_service.generate_and_store_otp()"
participant SM as "session_management.update_session()"
C->>R : "POST /register"
R->>H : "Dispatch request"
H->>RL : "Check rate limit"
RL-->>H : "Allowed/Denied"
H->>S : "Sanitize fields"
H->>V : "Validate username/email/phone/security fields"
V-->>H : "Valid/Errors"
H->>P : "Check password strength"
P-->>H : "Pass/Fail"
alt "Verified path"
H->>PR : "Create pending registration"
PR-->>H : "Pending ID"
H->>E : "Send OTP email"
E->>O : "Generate and store OTP"
O-->>E : "OTP stored"
E-->>H : "Email sent"
H->>SM : "Update session with pending_id"
H-->>C : "202 Accepted + pending_id"
else "Unverified path"
H->>PR : "Create pending registration"
PR-->>H : "Pending ID"
H->>SM : "Update session with pending_id"
H-->>C : "201 Created + pending_id"
end
```

**Diagram sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)

## Detailed Component Analysis

### POST /register Endpoint
- Method: POST
- Path: /register
- Content-Type: application/x-www-form-urlencoded (web forms), JSON (mobile clients)
- CSRF Protection: Required for web forms; include CSRF token in headers or form data as per session configuration.
- Form Parameters:
  - username: string, required, sanitized, min/max length enforced by validators.
  - password: string, required, validated by password policy.
  - email: string, optional for unverified path; required for verified path; validated format.
  - phone: string, optional; validated format and length.
  - security_question: string, optional; sanitized and length-constrained.
  - security_answer: string, optional; sanitized and hashed before storage.
- Validation Rules:
  - Presence checks for required fields.
  - Format checks for email and phone.
  - Length constraints for all text fields.
  - Input sanitization to remove dangerous characters.
  - Password complexity enforcement.
- Rate Limiting:
  - Max 10 requests per minute per client IP/session.
  - Returns 429 Too Many Requests when exceeded.
- Response Formats:
  - Success (Verified path): 202 Accepted with JSON payload including pending_id and instructions to verify email OTP.
  - Success (Unverified path): 201 Created with JSON payload including pending_id and confirmation that no email verification is required.
  - Error responses: 400 Bad Request with structured errors for validation failures; 429 Too Many Requests for rate limit violations; 403 Forbidden for CSRF failures.

Integration Patterns:
- Web Forms:
  - Include CSRF token in form submission.
  - Submit via POST /register with form-encoded fields.
  - Handle redirects or display messages based on response status.
- Mobile Clients:
  - Send JSON payload with Authorization header if required by session policy.
  - Parse JSON responses and handle pending_id for subsequent verification steps.

Security Measures:
- Input sanitization applied to all text fields.
- Password hashing and strength checks.
- CSRF protection enforced at route level.
- Rate limiting prevents brute-force registration attempts.

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)
- [templates/register.html](file://templates/register.html)

### Dual Registration Flow
- Verified Path:
  - Requires email OTP verification.
  - Creates a pending registration record.
  - Sends OTP via email using the email verification service.
  - Stores OTP via OTP service.
  - Updates session with pending_id.
  - Returns 202 Accepted with pending_id.
- Unverified Path:
  - Does not require email OTP verification.
  - Creates a pending registration record.
  - Updates session with pending_id.
  - Returns 201 Created with pending_id.

```mermaid
flowchart TD
Start(["POST /register"]) --> CheckRate["Check rate limit"]
CheckRate --> |Exceeded| Return429["Return 429 Too Many Requests"]
CheckRate --> |Allowed| Sanitize["Sanitize fields"]
Sanitize --> Validate["Validate inputs"]
Validate --> |Invalid| Return400["Return 400 Bad Request with errors"]
Validate --> |Valid| CheckPassword["Check password strength"]
CheckPassword --> |Weak| Return400
CheckPassword --> |Strong| ChoosePath{"Verified path?"}
ChoosePath --> |Yes| CreatePending["Create pending registration"]
CreatePending --> SendOTP["Send OTP email"]
SendOTP --> StoreOTP["Store OTP"]
StoreOTP --> UpdateSession["Update session with pending_id"]
UpdateSession --> Return202["Return 202 Accepted + pending_id"]
ChoosePath --> |No| CreatePendingUnv["Create pending registration"]
CreatePendingUnv --> UpdateSessionUnv["Update session with pending_id"]
UpdateSessionUnv --> Return201["Return 201 Created + pending_id"]
```

**Diagram sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)

### Pending Registration System
- Purpose: Temporarily holds registration data until email OTP is verified or the user completes an alternative flow.
- Persistence: Stored in database with a unique pending_id.
- Lifecycle:
  - Created upon successful validation and policy checks.
  - Associated with session via pending_id.
  - Finalized after email OTP verification or explicit completion.
- Token-Based Verification:
  - Uses tokens to link verification requests to pending registrations.
  - Tokens are generated and validated during email verification.

```mermaid
classDiagram
class PendingRegistration {
+string pending_id
+string username
+string email
+string phone
+string security_question
+datetime created_at
+boolean verified
+create_pending(data)
+finalize(pending_id)
+get_by_id(pending_id)
}
class EmailVerificationService {
+send_otp_email(email)
+verify_token(token)
}
class OTPService {
+generate_and_store_otp(email)
+validate_otp(email, code)
}
class SessionManagement {
+update_session(pending_id)
+get_pending_id()
}
PendingRegistration --> EmailVerificationService : "uses"
EmailVerificationService --> OTPService : "coordinates"
PendingRegistration --> SessionManagement : "linked via pending_id"
```

**Diagram sources**
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)

**Section sources**
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)

### Security Measures
- Input Sanitization: All text fields are sanitized to prevent injection attacks.
- Length Constraints: Enforced by validators for username, email, phone, security_question, and security_answer.
- Password Policy: Complexity requirements enforced before acceptance.
- CSRF Protection: Required for web forms; enforced at route level.
- Rate Limiting: Protects against brute-force registration attempts.

**Section sources**
- [app/utils/security.py](file://app/utils/security.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)

### Practical Examples
- Registration Request (Web Form):
  - Method: POST
  - URL: /register
  - Headers: CSRF token included.
  - Body: username, password, email, phone, security_question, security_answer.
  - Response: 202 Accepted with pending_id (verified path) or 201 Created with pending_id (unverified path).
- Registration Request (Mobile Client):
  - Method: POST
  - URL: /register
  - Headers: JSON content type; Authorization if required.
  - Body: JSON object with same fields.
  - Response: JSON payload with pending_id and status.

Error Responses:
- 400 Bad Request: Validation failures (missing fields, invalid format, weak password).
- 429 Too Many Requests: Rate limit exceeded.
- 403 Forbidden: CSRF failure.

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [tests/test_registration_flow.py](file://tests/test_registration_flow.py)

### Integration Patterns
- Web Forms:
  - Include CSRF token in form submission.
  - Handle redirects or display messages based on response status.
  - Use pending_id to guide users to email verification page.
- Mobile Clients:
  - Send JSON payload with appropriate headers.
  - Parse JSON responses and handle pending_id for subsequent verification steps.
  - Implement retry logic for rate-limited requests.

**Section sources**
- [templates/register.html](file://templates/register.html)
- [app/auth/routes.py](file://app/auth/routes.py)

## Dependency Analysis
The registration endpoint depends on multiple components:
- Route handler orchestrates validation, policy checks, rate limiting, and pending registration creation.
- Validators and password policy ensure data integrity and security.
- Email verification and OTP services coordinate OTP generation and delivery.
- Session management links pending registrations to user sessions.
- Rate limiting and security utilities enforce protection mechanisms.

```mermaid
graph TB
Routes["auth.routes.register_handler()"] --> Validators["validators.validate_registration_input()"]
Routes --> Policy["password_policy.check_password_strength()"]
Routes --> Rate["rate_limiting.check_rate_limit()"]
Routes --> Security["security.sanitize_fields()"]
Routes --> Pending["pending_registration.create_pending()"]
Pending --> EmailSvc["email_verification_service.send_otp_email()"]
EmailSvc --> OTP["otp_service.generate_and_store_otp()"]
Routes --> Session["session_management.update_session()"]
```

**Diagram sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)

**Section sources**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/validators.py](file://app/auth/validators.py)
- [app/auth/password_policy.py](file://app/auth/password_policy.py)
- [app/utils/rate_limiting.py](file://app/utils/rate_limiting.py)
- [app/utils/security.py](file://app/utils/security.py)
- [app/auth/pending_registration.py](file://app/auth/pending_registration.py)
- [app/auth/email_verification_service.py](file://app/auth/email_verification_service.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/session_management.py](file://app/auth/session_management.py)

## Performance Considerations
- Rate Limiting: Configured to allow 10 requests per minute; monitor and adjust based on traffic patterns.
- Database Operations: Pending registration creation should be optimized to minimize latency.
- Email Delivery: Asynchronous OTP email sending can improve responsiveness.
- Session Management: Efficient session updates to avoid bottlenecks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common Issues:
- Validation Failures: Ensure all required fields are present and valid; check password strength.
- Rate Limit Exceeded: Wait for the rate limit window to reset; implement retry logic.
- CSRF Errors: Verify CSRF token inclusion in web form submissions.
- Email OTP Not Received: Check email service configuration and OTP store.

Debugging Tips:
- Inspect request payloads and response bodies for error details.
- Review logs for validation and policy failures.
- Verify session state and pending_id linkage.

**Section sources**
- [tests/test_registration_flow.py](file://tests/test_registration_flow.py)
- [app/auth/routes.py](file://app/auth/routes.py)

## Conclusion
The POST /register endpoint provides a robust registration mechanism supporting both verified and unverified paths. It enforces strict validation, password policies, rate limiting, and security measures while integrating seamlessly with email OTP verification and session management. Proper integration patterns for web forms and mobile clients ensure a smooth user experience across platforms.

[No sources needed since this section summarizes without analyzing specific files]