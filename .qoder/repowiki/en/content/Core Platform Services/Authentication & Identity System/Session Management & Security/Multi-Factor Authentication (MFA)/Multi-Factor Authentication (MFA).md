# Multi-Factor Authentication (MFA)

<cite>
**Referenced Files in This Document**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/otp_service.py](file://app/auth/otp_service.py)
- [app/auth/otp_store.py](file://app/auth/otp_store.py)
- [app/auth/security_policy.py](file://app/auth/security_policy.py)
- [app/identity/models/user.py](file://app/identity/models/user.py)
- [templates/auth/mfa_setup.html](file://templates/auth/mfa_setup.html)
- [templates/components/mfa_status.html](file://templates/components/mfa_status.html)
- [tests/test_owner_mfa_security.py](file://tests/test_owner_mfa_security.py)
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
This document explains the Multi-Factor Authentication implementation with a focus on OTP generation, verification, and user enrollment workflows. It covers TOTP configuration, QR code generation, backup codes management, SMS and email-based factors, security policies for MFA enforcement, login flows, device trust, fallback methods, rate limiting, brute-force protection, secure secret storage, and compliance considerations.

## Project Structure
The MFA feature spans authentication routes, OTP services, persistent models, security policy helpers, templates, and tests:
- Routes handle enrollment, confirmation, status, and policy checks.
- OTP service provides secure OTP generation, hashing, storage, verification, and multi-channel delivery.
- OTP store abstracts Redis-backed or in-memory TTL storage with atomic operations.
- Security policy enforces owner MFA requirements and recent proof checks.
- User model stores encrypted TOTP secrets and backup codes.
- Templates render setup UI and status pages.
- Tests validate policy overrides, enrollment flow, and recovery behavior.

```mermaid
graph TB
Client["Browser / Mobile Client"] --> Routes["Auth Routes<br/>mfa/setup, mfa/enable, mfa/confirm"]
Routes --> Policy["Security Policy<br/>owner_mfa_required, recent_session_mfa_proof"]
Routes --> Model["User Model<br/>MFASecret"]
Routes --> OTPService["OTP Service<br/>generate, store, verify, send"]
OTPService --> OTPStore["OTP Store<br/>Redis or Memory TTL"]
Model --> Crypto["Fernet Encryption<br/>TOTP secret, backup codes"]
Routes --> Template["Templates<br/>mfa_setup.html, mfa_status.html"]
Tests["Owner MFA Security Tests"] --> Routes
Tests --> Policy
Tests --> Model
```

**Diagram sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [templates/components/mfa_status.html:53-158](file://templates/components/mfa_status.html#L53-L158)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

**Section sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [templates/components/mfa_status.html:53-158](file://templates/components/mfa_status.html#L53-L158)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

## Core Components
- Auth routes implement MFA enrollment and confirmation endpoints with CSRF protection and rate limiting.
- OTP service generates cryptographically secure numeric OTPs, hashes them with HMAC-SHA256, stores hashed values with TTL, verifies using constant-time comparison, and delivers via email/SMS/WhatsApp with retries and dev fallback.
- OTP store provides Redis-backed or in-memory TTL storage with atomic compare-and-delete to prevent replay.
- Security policy enforces platform-wide owner MFA requirement and requires recent TOTP proof for high-impact changes.
- User model stores encrypted TOTP secrets and backup codes, supports legacy plaintext migration, and exposes helper methods for encryption and verification.
- Templates provide user-facing setup and status UIs, including QR code display, manual key entry, backup code presentation, and modal controls.
- Tests validate persisted policy override, enrollment flow, replacement rules, and backup-code recovery semantics.

**Section sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [templates/components/mfa_status.html:53-158](file://templates/components/mfa_status.html#L53-L158)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

## Architecture Overview
The MFA architecture separates concerns across HTTP routes, OTP logic, persistence, and policy enforcement:
- Enrollment flow: user requests setup, server generates pending TOTP credentials and QR code, user scans app and submits current code, server verifies and persists encrypted secret plus backup codes.
- Verification flow: login may require password plus TOTP or backup code; session flags track method and timestamp; policy checks gate sensitive actions.
- Delivery flow: OTPs are stored as hashed values with TTL; multi-channel delivery uses configured providers with retries and dev fallback.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Routes as "Auth Routes"
participant Policy as "Security Policy"
participant Model as "User Model"
participant OTPS as "OTP Service"
participant Store as "OTP Store"
participant Email as "Email Handler"
participant SMS as "SMS Provider"
Browser->>Routes : GET /mfa/setup
Routes->>Policy : Check recent MFA proof if replacing
Routes-->>Browser : Render setup page
Browser->>Routes : POST /mfa/enable (device_name)
Routes->>OTPS : Generate OTP (numeric)
Routes->>Model : Generate backup codes
Routes->>Store : store_otp(identifier, hash, purpose, ttl)
Routes-->>Browser : QR code + secret + backup_codes + expires_in
Browser->>Routes : POST /mfa/confirm (code)
Routes->>OTPS : Verify TOTP code against pending secret
alt Valid code
Routes->>Model : Persist MFASecret (encrypted secret + backup codes)
Routes->>Policy : record_totp_proof(user, verified_at, secret)
Routes-->>Browser : success + next_url
else Invalid/expired
Routes-->>Browser : error + start again
end
Note over OTPS,Store : OTP delivery path
Browser->>Routes : Request OTP (email/sms)
Routes->>OTPS : send_email_otp_checked / send_sms_otp
OTPS->>Store : store_otp(hashed, ttl)
OTPS->>Email : deliver notification
OTPS->>SMS : deliver notification
OTPS-->>Routes : delivery result (success/failure/dev_fallback)
```

**Diagram sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)

## Detailed Component Analysis

### MFA Enrollment and Confirmation Flow
The enrollment process is split into two steps:
- Generate pending credentials: The server creates a random TOTP secret, generates backup codes, stores them temporarily in the server-side session, and returns a QR code and provisioning URI for the authenticator app.
- Confirm possession: The user submits a current six-digit code; the server validates it against the pending secret, then persists an encrypted MFASecret record and backup codes, records TOTP proof, and marks MFA enabled.

Rate limiting protects both endpoints. Replacement of an existing factor requires recent session MFA proof unless the user is completing preauth owner enrollment.

```mermaid
flowchart TD
Start(["Start Enrollment"]) --> LoadSetup["Render /mfa/setup"]
LoadSetup --> EnableRequest["POST /mfa/enable"]
EnableRequest --> ValidateIdentity{"Valid identity?"}
ValidateIdentity --> |No| Error401["Return 401 expired session"]
ValidateIdentity --> |Yes| GenSecret["Generate TOTP secret + backup codes"]
GenSecret --> StorePending["Store pending enrollment in session"]
StorePending --> ReturnQR["Return QR code, secret, backup_codes, expires_in"]
ReturnQR --> ConfirmRequest["POST /mfa/confirm (code)"]
ConfirmRequest --> ValidateCode{"Valid TOTP code?"}
ValidateCode --> |No| Error400["Return 400 invalid/expired"]
ValidateCode --> |Yes| Persist["Persist MFASecret (encrypted) + backup codes"]
Persist --> RecordProof["Record TOTP proof bound to secret"]
RecordProof --> MarkEnabled["Mark user.mfa_enabled = True"]
MarkEnabled --> Done(["Complete"])
```

**Diagram sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)

**Section sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)

### OTP Generation, Storage, and Verification
The OTP service implements secure numeric OTP generation, keyed hashing, TTL-aware storage, and constant-time verification:
- Generation: Cryptographically secure digits with minimum length validation.
- Hashing: HMAC-SHA256 keyed by application pepper (configurable).
- Storage: Hashed value stored under a purpose-scoped key with TTL; atomic consumption prevents replay.
- Verification: Retrieves stored hash, compares using constant-time comparison, consumes atomically on success.

Multi-channel delivery includes email and SMS/WhatsApp with retry/backoff, permanent failure detection, and development fallback logging.

```mermaid
classDiagram
class OTPService {
+generate_otp(length) string
+hash_otp(otp) string
+verify_otp_hash(otp, expected_hash) bool
+store_otp(identifier, otp, purpose, ttl) bool
+verify_otp(identifier, otp, purpose) (bool, string)
+send_email_otp_checked(email, otp, purpose, user_id, max_retries, expires_in_minutes) dict
+send_sms_otp(phone, otp, internal_user_id) (bool, string)
+verify_sms_otp(phone, otp, internal_user_id) bool
+send_otp_multi_channel(identifier, otp, purpose, channels, user_id, email, phone, max_retries) dict
}
class OTPStore {
+store_set(key, value, ttl) bool
+store_get(key) Any
+store_delete(key) bool
+store_incr(key, ttl) int
+store_ttl(key) int
+store_expire(key, ttl) bool
+store_compare_and_delete(key, expected_value) bool
}
OTPService --> OTPStore : "uses"
```

**Diagram sources**
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)

**Section sources**
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)

### Secure Storage of Secrets and Backup Codes
The MFASecret model encrypts TOTP secrets at rest using Fernet and stores backup codes as encrypted JSON:
- Encryption prefix distinguishes legacy plaintext from encrypted values.
- Decryption fails closed on invalid ciphertext.
- Backup codes are generated securely and stored encrypted; retrieval decrypts safely.
- Verification removes used backup codes and updates last_used timestamp.

```mermaid
classDiagram
class MFASecret {
+user_id
+mfa_type
+secret
+is_active
+backup_codes
+device_name
+last_used
+created_at
+set_totp_secret(plaintext_secret) void
+get_totp_secret() string
+totp_secret_is_encrypted bool
+generate_backup_codes(count) string[]
+store_backup_codes(backup_codes) void
+get_backup_codes() string[]
+verify_backup_code(code) bool
}
MFASecret --> Crypto : "Fernet encryption"
```

**Diagram sources**
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)

**Section sources**
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)

### Security Policies and Enforcement
Security policy enforces platform-wide owner MFA and step-up requirements:
- owner_mfa_required reads persisted SystemConfig with environment fallback; production failures fail closed.
- recent_owner_totp_proof requires a fresh TOTP proof for high-impact policy changes; backup codes do not satisfy this stricter check.
- recent_session_mfa_proof allows backup-code recovery for replacement while keeping global policy toggle strict.
- TOTP proof is recorded per user with a fingerprint bound to the exact secret and timestamp.

```mermaid
flowchart TD
PolicyCheck["owner_mfa_required()"] --> ReadConfig["Read SystemConfig.REQUIRE_OWNER_MFA"]
ReadConfig --> EnvFallback{"Env fallback needed?"}
EnvFallback --> |Yes| UseFallback["Use bootstrap config"]
EnvFallback --> |No| UseStored["Use persisted value"]
UseStored --> ProdFailClosed{"Production DB read failed?"}
ProdFailClosed --> |Yes| FailClosed["Return True (fail closed)"]
ProdFailClosed --> |No| Result["Return effective boolean"]
StepUp["recent_owner_totp_proof(max_age_seconds)"] --> SessionCheck{"Session has mfa_verified_method == 'totp'?"}
SessionCheck --> |No| Deny["Return False"]
SessionCheck --> |Yes| AgeCheck{"Verified within window?"}
AgeCheck --> |No| Deny
AgeCheck --> |Yes| Allow["Return True"]
```

**Diagram sources**
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)

**Section sources**
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)

### User Interface and Templates
The setup template guides users through scanning QR codes, entering manual keys, saving backup codes, and verifying the authenticator:
- Displays QR image and manual secret.
- Renders backup codes in a grid.
- Submits confirmation via JSON payload with CSRF token.
- Status component shows active MFA state, manage/disable buttons, and backup code regeneration.

```mermaid
flowchart TD
SetupPage["GET /mfa/setup"] --> Form["Form with device_name + csrf_token"]
Form --> SubmitEnable["POST /mfa/enable"]
SubmitEnable --> ShowEnrollment["Show QR, secret, backup_codes"]
ShowEnrollment --> ConfirmSubmit["POST /mfa/confirm (JSON code)"]
ConfirmSubmit --> Success["Redirect to next_url"]
ConfirmSubmit --> Error["Show error message"]
```

**Diagram sources**
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [templates/components/mfa_status.html:53-158](file://templates/components/mfa_status.html#L53-L158)

**Section sources**
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [templates/components/mfa_status.html:53-158](file://templates/components/mfa_status.html#L53-L158)

### Practical Examples and Workflows
- MFA-enabled login flow: Password authentication may redirect to MFA challenge; upon successful TOTP or backup code verification, session flags mark method and timestamp; subsequent sensitive actions can require recent proof.
- Device trust management: Session-level flags indicate recent MFA verification; replacement of authenticator requires recent proof unless completing preauth owner enrollment.
- Fallback authentication methods: Backup codes provide one-time recovery; SMS/email OTPs provide alternative verification channels with delivery fallbacks.

**Section sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

## Dependency Analysis
Key dependencies and relationships:
- Routes depend on security policy for enforcement and on user model for persistence.
- OTP service depends on OTP store for TTL and atomic operations.
- User model depends on Fernet encryption utilities for secrets and backup codes.
- Templates depend on routes for data and CSRF tokens.
- Tests depend on routes, policy, and model to validate behavior.

```mermaid
graph TB
Routes["Auth Routes"] --> Policy["Security Policy"]
Routes --> Model["User Model (MFASecret)"]
Routes --> Template["Templates"]
Routes --> OTPS["OTP Service"]
OTPS --> Store["OTP Store"]
Model --> Crypto["Fernet Encryption"]
Tests["Owner MFA Security Tests"] --> Routes
Tests --> Policy
Tests --> Model
```

**Diagram sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

**Section sources**
- [app/auth/routes.py:1800-2050](file://app/auth/routes.py#L1800-L2050)
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/otp_store.py:1-315](file://app/auth/otp_store.py#L1-L315)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [app/identity/models/user.py:1100-1204](file://app/identity/models/user.py#L1100-L1204)
- [templates/auth/mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

## Performance Considerations
- OTP hashing and constant-time comparison avoid timing leaks during verification.
- TTL-aware storage ensures short-lived OTPs reduce exposure and memory pressure.
- Atomic compare-and-delete prevents concurrent replay and race conditions.
- Rate limiting on enrollment and confirmation endpoints mitigates brute-force attempts.
- Multi-channel delivery uses retries with exponential backoff and permanent failure detection to minimize unnecessary load.
- Redis-backed store with in-memory fallback balances performance and resilience; required Redis mode fails closed when unavailable.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Enrollment session expired: Ensure the user completes setup within the configured window; re-initiate enrollment.
- Invalid TOTP code: Verify time synchronization between client and server; confirm the code matches the current time window.
- Backup code reuse: Backup codes are single-use; regenerate if all codes are consumed.
- Delivery failures: Check SMTP/SendGrid credentials and quotas; review dev fallback logs in development environments.
- Policy enforcement failures: Verify persisted REQUIRE_OWNER_MFA setting and ensure recent TOTP proof for high-impact changes.

**Section sources**
- [app/auth/otp_service.py:1-820](file://app/auth/otp_service.py#L1-L820)
- [app/auth/security_policy.py:1-149](file://app/auth/security_policy.py#L1-L149)
- [tests/test_owner_mfa_security.py:1-521](file://tests/test_owner_mfa_security.py#L1-L521)

## Conclusion
The MFA implementation provides a robust, secure workflow for TOTP enrollment, OTP generation and verification, and multi-channel delivery. Security policies enforce platform-wide requirements and step-up checks, while encrypted storage and atomic operations protect secrets and prevent replay. Rate limiting and delivery resilience enhance usability and safety. The system aligns with best practices for modern authentication standards and offers clear paths for troubleshooting and operational monitoring.

[No sources needed since this section summarizes without analyzing specific files]