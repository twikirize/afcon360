# Verification System

<cite>
**Referenced Files in This Document**
- [otp_service.py](file://app/auth/otp_service.py)
- [otp_store.py](file://app/auth/otp_store.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [routes.py](file://app/auth/routes.py)
- [pending_registration.py](file://app/auth/pending_registration.py)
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
This document explains the OTP-based verification system used for signup, email, and phone verification. It covers how codes are generated, stored securely, delivered through owner-selected transports, validated with replay protection, and consumed to create or update account state. It also documents legacy token-based email verification, retry and expiration handling, rate limiting, session keep-alive, and security measures such as constant-time delays and hashed OTP storage.

## Project Structure
The verification logic is implemented across a small set of focused modules:
- OTP generation, hashing, storage, delivery, and multi-channel fallback live in the OTP service.
- A TTL-aware store abstracts Redis with an in-memory fallback for local development and tests.
- Email verification state is centralized behind a canonical service.
- Phone verification orchestrates transport selection (SMS or email fallback) and updates identity flags.
- Auth routes expose endpoints for signup verification, email verification, phone verification, resend, and keep-alive.
- Pending registration manages pre-account OTP sessions, attempt limits, and hard deadlines.

```mermaid
graph TB
Client["Client / Browser"] --> Routes["Auth Routes<br/>signup, verify-email, verify-phone"]
Routes --> Pending["Pending Registration<br/>session + OTP hash"]
Routes --> EmailSvc["Email Verification Service<br/>canonical state"]
Routes --> PhoneSvc["Phone Verification Service<br/>transport orchestration"]
Routes --> OTP["OTP Service<br/>generate, hash, store, deliver"]
OTP --> Store["TTL Store<br/>Redis or Memory"]
OTP --> EmailDeliver["Email Delivery<br/>SMTP/SendGrid"]
OTP --> SMSDeliver["SMS Delivery<br/>Twilio/Africa's Talking"]
PhoneSvc --> SMSService["SMSService<br/>configured provider"]
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-777](file://app/auth/routes.py#L635-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-777](file://app/auth/routes.py#L635-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)

## Core Components
- OTPService: Generates secure numeric OTPs, hashes them with a keyed HMAC, stores only hashes with TTL, verifies using constant-time comparison, and delivers via email or SMS with retries and dev fallback.
- TTL Store: Provides atomic SET/GET/DELETE/INCR/TTL/EXPIRE and compare-and-delete semantics over Redis with a thread-safe in-memory fallback.
- EmailVerificationService: Canonical source of truth for email verification status; ensures derived fields stay consistent.
- PhoneVerificationService: Orchestrates phone verification by selecting owner-configured transport (SMS or email), storing OTP under the user’s email, and updating phone verification flags atomically.
- Pending Registration: Manages pre-account OTP sessions, attempt caging, hard deadlines, and resends.
- Auth Routes: Expose endpoints for signup verification, email verification (legacy token and OTP), phone verification, resend, and keep-alive.

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-777](file://app/auth/routes.py#L635-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)

## Architecture Overview
The verification flows share a common OTP lifecycle: generate → hash → store with TTL → deliver → validate → consume. Email verification supports both legacy signed-token links and modern OTP entry. Phone verification uses owner-selected transport and falls back to email when SMS is unavailable. Signup verification defers account creation until OTP validation succeeds.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Auth Routes"
participant P as "Pending Registration"
participant O as "OTP Service"
participant S as "TTL Store"
participant E as "Email Delivery"
participant M as "SMS Provider"
Note over U,R : Signup flow
U->>R : POST /register
R->>P : start_pending_registration()
P->>O : generate_otp()
P->>S : store_set(token_payload, ttl)
P->>O : send_email_otp_checked(purpose=signup_verification)
O->>E : deliver(verification code + link)
E-->>O : success/failure
O-->>P : result
P-->>R : pending token + debug info
U->>R : GET /verify-signup
R-->>U : form with expires_in
U->>R : POST /verify-signup(code)
R->>P : verify_pending_registration(token, code)
P->>O : verify_otp_hash()
O->>S : store_get("otp : ...")
S-->>O : stored_hash
O-->>P : match?
P-->>R : success -> create account
R-->>U : redirect to login
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)

## Detailed Component Analysis

### OTP Generation, Storage, and Validation
- Secure generation: Cryptographically secure random digits with minimum length enforcement.
- Hashing: HMAC-SHA256 keyed by application secret; never stores plaintext OTPs.
- Storage: Keyed by identifier and purpose with TTL; compare-and-delete ensures one-time use even under concurrency.
- Verification: Constant-time comparison against stored hash; returns clear messages for missing/expired/invalid/reused codes.
- Delivery: Email delivery includes magic-link and 6-digit code; SMS delivery sends plain code; multi-channel fallback tries configured channels before falling back to email.

```mermaid
flowchart TD
Start(["Verify OTP"]) --> CheckParams["Validate identifier, otp, purpose"]
CheckParams --> GetHash["store_get('otp:{identifier}:{purpose}')"]
GetHash --> Found{"Hash found?"}
Found -- "No" --> Expired["Return 'OTP not found or expired'"]
Found -- "Yes" --> Compare["hmac.compare_digest(stored_hash, hash(user_input))"]
Compare --> Match{"Match?"}
Match -- "No" --> Invalid["Return 'Invalid OTP'"]
Match -- "Yes" --> Consume["store_compare_and_delete(key, stored_hash)"]
Consume --> Consumed{"Consumed?"}
Consumed -- "No" --> Reused["Return 'OTP has already been used or replaced'"]
Consumed -- "Yes" --> Success["Return 'OTP verified successfully'"]
```

**Diagram sources**
- [otp_service.py:142-177](file://app/auth/otp_service.py#L142-L177)
- [otp_store.py:284-315](file://app/auth/otp_store.py#L284-L315)

**Section sources**
- [otp_service.py:34-108](file://app/auth/otp_service.py#L34-L108)
- [otp_service.py:110-177](file://app/auth/otp_service.py#L110-L177)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)

### Email Verification: Legacy Token and Modern OTP
- Legacy token path: Signed single-use token validates via a dedicated route and marks the email verified.
- Modern OTP path: OTP entry form validates a 6-digit code; on success, canonical service sets timestamp and derived flags consistently.
- Resend: Rate-limited endpoint triggers a new OTP and optional auto-send when redirected from login due to unverified email.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Auth Routes"
participant ES as "EmailVerificationService"
participant O as "OTP Service"
participant D as "Email Delivery"
C->>R : GET /verify?token=...
R->>R : verify_email(token)
R-->>C : redirect to login
C->>R : GET /verify-email
R-->>C : render form
C->>R : POST /verify-email(code)
R->>O : verify_code(user_id, code)
O->>D : send_verification_email()
D-->>O : success
O-->>R : success
R->>ES : mark_verified(user)
R-->>C : redirect
```

**Diagram sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email_verification_service.py:51-92](file://app/auth/email_verification_service.py#L51-L92)

**Section sources**
- [routes.py:635-646](file://app/auth/routes.py#L635-L646)
- [routes.py:652-702](file://app/auth/routes.py#L652-L702)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)

### Phone Verification: Owner-Selected Transport
- Request: Validates email presence and verification, optionally persists new phone number, generates OTP, stores hashed OTP under the user’s email, then selects transport based on configuration.
- Delivery: If SMS is enabled and configured, uses SMSService; otherwise sends OTP to the verified email.
- Verify: Validates OTP, consumes it, and sets phone verification flags atomically.

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Auth Routes"
participant PV as "PhoneVerificationService"
participant O as "OTP Service"
participant S as "TTL Store"
participant SM as "SMSService"
participant EM as "Email Delivery"
U->>R : POST /send-phone-verification(phone_number?)
R->>PV : request_code(user, profile, phone)
PV->>O : generate_otp()
PV->>S : store_otp(email, otp_hash, purpose="phone_verification", ttl=300)
alt SMS enabled and provider available
PV->>SM : send_message(phone, message)
SM-->>PV : success/failure
else Fallback to email
PV->>EM : send_email_otp_checked(purpose="phone_verification")
EM-->>PV : success/failure
end
PV-->>R : result with transport
U->>R : POST /verify-phone(code)
R->>PV : verify_code(user, profile, code)
PV->>O : verify_otp(email, code, purpose="phone_verification")
O->>S : store_compare_and_delete(...)
S-->>O : consumed?
O-->>PV : success
PV->>DB : set phone_verified flags
PV-->>R : success
R-->>U : redirect to account overview
```

**Diagram sources**
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)

**Section sources**
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)

### Signup Verification Flow
- Registration: When email verification is required, creates a pending registration payload with a hard deadline and indexes by email hash.
- OTP Delivery: Sends a verification email containing the 6-digit code and a magic link.
- Verification: Validates the 6-digit code against the stored hash, enforces attempt limits, and destroys the payload after too many failures. On success, creates the account and redirects to login.
- Keep-Alive: Extends the pending registration TTL while the user is actively verifying.

```mermaid
flowchart TD
Reg["POST /register"] --> Pending["start_pending_registration()<br/>store payload + index"]
Pending --> Deliver["send_email_otp_checked(purpose='signup_verification')"]
Deliver --> Form["GET /verify-signup<br/>render form with expires_in"]
Form --> Submit["POST /verify-signup(code)"]
Submit --> Validate["verify_pending_registration(token, code)<br/>attempt cage + hard deadline"]
Validate --> |Success| Create["Create account<br/>redirect to login"]
Validate --> |Expired/Too Many Attempts| Destroy["Destroy payload<br/>redirect to register"]
Form --> KeepAlive["POST /verify-signup/keep-alive<br/>touch_pending_registration(token)"]
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)
- [pending_registration.py:483-521](file://app/auth/pending_registration.py#L483-L521)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [pending_registration.py:260-296](file://app/auth/pending_registration.py#L260-L296)
- [pending_registration.py:483-521](file://app/auth/pending_registration.py#L483-L521)

### OTP Storage, Expiration, Retry Limits, and Security
- Storage: Only hashed OTPs are stored; keys include identifier and purpose; TTL enforced at store layer.
- Expiration: TTL-aware store returns -2 for missing and -1 for no expiry; OTP verification treats missing/expired as failure.
- Retry Limits:
  - Login attempts use IP-based counters and progressive delays.
  - Signup OTP uses an attempt cage that destroys the payload after maximum attempts.
  - Resend endpoints are rate-limited per hour.
- Security:
  - Constant-time comparison for OTP hashes.
  - Constant-time delay helper for sensitive operations.
  - Atomic consumption prevents replay across concurrent workers.
  - Dev fallback logs OTPs only when explicitly allowed and never swallows production delivery failures.

```mermaid
classDiagram
class OTPService {
+generate_otp(length) str
+hash_otp(otp) str
+verify_otp_hash(otp, expected_hash) bool
+store_otp(identifier, otp, purpose, ttl) bool
+verify_otp(identifier, otp, purpose) (bool, str)
+send_email_otp_checked(email, otp, purpose, user_id, max_retries, expires_in_minutes) dict
+send_sms_otp(phone, otp, internal_user_id) (bool, str)
+verify_sms_otp(phone, otp, internal_user_id) bool
+send_otp_multi_channel(identifier, otp, purpose, channels, user_id, email, phone, max_retries) dict
}
class TTLStore {
+store_set(key, value, ttl) bool
+store_get(key) Any
+store_delete(key) bool
+store_incr(key, ttl) int
+store_ttl(key) int
+store_expire(key, ttl) bool
+store_compare_and_delete(key, expected_value) bool
}
OTPService --> TTLStore : "uses"
```

**Diagram sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [routes.py:346-349](file://app/auth/routes.py#L346-L349)
- [routes.py:890-941](file://app/auth/routes.py#L890-L941)
- [pending_registration.py:483-521](file://app/auth/pending_registration.py#L483-L521)

### Practical Endpoints and Error Handling
- Signup verification:
  - GET/POST /verify-signup: Renders form and validates code; handles expired and too-many-attempts cases.
  - POST /verify-signup/resend: Returns JSON with retry_after and debug OTP when applicable.
  - POST /verify-signup/keep-alive: Extends pending registration TTL.
- Email verification:
  - GET /verify: Legacy token-based verification.
  - GET/POST /verify-email: OTP-based verification; auto-sends on redirect from login if required.
  - GET /resend-verification: Resends verification email with rate limit.
- Phone verification:
  - POST /send-phone-verification: Sends OTP via owner-selected transport; updates UI state accordingly.
  - GET/POST /verify-phone: Validates OTP and updates phone verification flags.

Common error scenarios:
- Missing or malformed OTP: Return validation errors and re-render forms.
- Expired OTP: Redirect to register or show warning.
- Too many attempts: Destroy pending payload and require restart.
- Delivery failure: Provide user-friendly messages; in production, do not pretend success; alert ops on spikes.
- Unverified email gating: Require email verification before phone verification.

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-702](file://app/auth/routes.py#L635-L702)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [phone_verification.py:68-238](file://app/auth/phone_verification.py#L68-L238)

## Dependency Analysis
- Routes depend on services for business logic and on OTP service for code lifecycle.
- OTP service depends on TTL store for atomic operations and on notification channels for delivery.
- Phone verification depends on auth configuration for transport selection and on SMSService for SMS delivery.
- Email verification service centralizes state changes to avoid inconsistencies.

```mermaid
graph LR
Routes["Auth Routes"] --> Pending["Pending Registration"]
Routes --> EmailSvc["EmailVerificationService"]
Routes --> PhoneSvc["PhoneVerificationService"]
Routes --> OTP["OTPService"]
OTP --> Store["TTL Store"]
OTP --> EmailDel["Email Delivery"]
OTP --> SMSDel["SMS Delivery"]
PhoneSvc --> SMSSvc["SMSService"]
PhoneSvc --> AuthCfg["AuthConfiguration"]
```

**Diagram sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-777](file://app/auth/routes.py#L635-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)

**Section sources**
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-777](file://app/auth/routes.py#L635-L777)
- [routes.py:828-878](file://app/auth/routes.py#L828-L878)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:562-738](file://app/auth/otp_service.py#L562-L738)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)

## Performance Considerations
- Use Redis-backed TTL store in production for cross-process safety; memory fallback is safe for local development but not shared across workers.
- Prefer compare-and-delete for OTP consumption to avoid race conditions.
- Limit retries for email delivery and use exponential backoff to reduce provider load.
- Apply rate limits on all verification endpoints to prevent abuse.
- Avoid blocking I/O in hot paths; rely on asynchronous providers where possible.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- OTP not found or expired: Ensure TTL store is reachable and keys are not purged prematurely; check TTL values and Redis connectivity.
- Delivery failures: Inspect SMTP/SendGrid credentials and quotas; review failure spike alerts; confirm dev fallback is disabled in production.
- Too many attempts: Pending registration payloads are destroyed after maximum failed attempts; instruct users to restart registration.
- Session timeouts: Use keep-alive endpoint during active verification to extend TTL up to the hard deadline.
- Login brute force: Monitor IP-based counters and progressive delays; ensure Redis is available for accurate counting.

**Section sources**
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_store.py:164-315](file://app/auth/otp_store.py#L164-L315)
- [pending_registration.py:483-521](file://app/auth/pending_registration.py#L483-L521)
- [routes.py:890-941](file://app/auth/routes.py#L890-L941)

## Conclusion
The verification system provides a secure, extensible foundation for OTP-based signup, email, and phone verification. It centralizes OTP lifecycle management, enforces strict storage and validation policies, supports owner-selected delivery transports, and integrates robust rate limiting and session controls. The design balances usability with strong security guarantees, including hashed storage, constant-time comparisons, atomic consumption, and clear error handling.

[No sources needed since this section summarizes without analyzing specific files]