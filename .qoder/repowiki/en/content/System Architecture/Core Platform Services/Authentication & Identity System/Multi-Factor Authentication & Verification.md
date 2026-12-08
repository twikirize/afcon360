# Multi-Factor Authentication & Verification

<cite>
**Referenced Files in This Document**
- [otp_service.py](file://app/auth/otp_service.py)
- [email_verification_service.py](file://app/auth/email_verification_service.py)
- [phone_verification.py](file://app/auth/phone_verification.py)
- [services.py](file://app/auth/services.py)
- [security_policy.py](file://app/auth/security_policy.py)
- [user.py](file://app/identity/models/user.py)
- [routes.py](file://app/auth/routes.py)
- [mfa_status.html](file://templates/components/mfa_status.html)
- [mfa_setup.html](file://templates/auth/mfa_setup.html)
- [test_owner_mfa_security.py](file://tests/test_owner_mfa_security.py)
- [test_mfa_secret_encryption.py](file://tests/test_mfa_secret_encryption.py)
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
This document explains the multi-factor authentication and verification system implemented in the application. It covers OTP generation and validation, email verification flows, phone verification processes, TOTP enrollment and backup codes, recovery mechanisms, verification status tracking, expiration handling, retry policies, practical setup flows, verification decorators, and security considerations for sensitive operations.

## Project Structure
The MFA and verification logic is primarily located under the auth module with supporting identity models and templates:
- OTP lifecycle and delivery are centralized in the OTP service.
- Email verification state is managed by a dedicated service that acts as the single source of truth.
- Phone verification orchestrates code issuance and verification across configured transports.
- TOTP secrets and backup codes are stored securely in the identity model.
- Login routes enforce MFA requirements and track session proof.
- Templates render MFA status and setup UIs.

```mermaid
graph TB
subgraph "Auth Layer"
A["auth/services.py"]
B["auth/otp_service.py"]
C["auth/email_verification_service.py"]
D["auth/phone_verification.py"]
E["auth/security_policy.py"]
F["auth/routes.py"]
end
subgraph "Identity Models"
G["identity/models/user.py<br/>MFASecret"]
end
subgraph "UI"
H["templates/components/mfa_status.html"]
I["templates/auth/mfa_setup.html"]
end
A --> B
A --> C
A --> D
A --> E
F --> A
F --> E
B --> G
D --> B
C --> G
H --> A
I --> F
```

**Diagram sources**
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [security_policy.py:60-149](file://app/auth/security_policy.py#L60-L149)
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)
- [mfa_setup.html:154-175](file://templates/auth/mfa_setup.html#L154-L175)

**Section sources**
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [security_policy.py:60-149](file://app/auth/security_policy.py#L60-L149)
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)
- [mfa_setup.html:154-175](file://templates/auth/mfa_setup.html#L154-L175)

## Core Components
- OTPService: Secure OTP generation, hashing, storage, verification, and multi-channel delivery with retries and development fallback behavior.
- EmailVerificationService: Canonical email verification state management and decorators requiring verified email.
- PhoneVerificationService: Orchestrates phone verification code issuance and verification, selecting transport (SMS or email), and moderator assistance features.
- MFASecret: Encrypted TOTP secret storage, backup code generation/storage/verification, and legacy plaintext compatibility.
- Security Policy: Session-based recent MFA proof checks and durable TOTP proof binding to the current secret.
- Auth Services: 2FA verification entry point, method resolution, audit events, and session creation.
- Routes: Enforce MFA during login, set session flags, and integrate device sessions.

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [security_policy.py:60-149](file://app/auth/security_policy.py#L60-L149)
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)

## Architecture Overview
The MFA and verification architecture combines secure OTP handling, canonical email verification state, phone verification orchestration, encrypted TOTP storage, and session-based proof enforcement.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth/routes.py"
participant Svc as "auth/services.py"
participant OTP as "auth/otp_service.py"
participant EmailSvc as "auth/email_verification_service.py"
participant PhoneSvc as "auth/phone_verification.py"
participant Model as "identity/models/user.py"
participant Policy as "auth/security_policy.py"
Client->>Routes : POST /login (username/password + optional mfa_code)
Routes->>Svc : verify_2fa_otp(user_id, otp, ip, ua)
alt MFA enabled and TOTP enrolled
Svc->>OTP : verify_user_2fa(user.id, otp)
OTP-->>Svc : success/failure
else Stored OTP flow
Svc->>OTP : verify_stored_otp(identifier, otp, purpose="2fa_login")
OTP-->>Svc : success/failure
end
Svc->>Svc : start_server_session(user.public_id, ip, ua)
Svc-->>Routes : result
Routes->>Policy : record_totp_proof(user, secret) when TOTP succeeds
Routes->>Routes : set session["mfa_verified"], "mfa_verified_at", "mfa_verified_method"
Routes-->>Client : redirect to dashboard or next_url
```

**Diagram sources**
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [security_policy.py:104-119](file://app/auth/security_policy.py#L104-L119)

## Detailed Component Analysis

### OTP Generation and Validation
OTPService provides cryptographically secure numeric OTP generation, HMAC-SHA256 hashing with a peppered key, hashed storage with TTL, and atomic consumption via compare-and-delete. It supports email and SMS channels, multi-channel delivery with retries, and a development fallback that logs OTPs when mail is unavailable.

Key behaviors:
- Generate secure numeric OTPs with configurable length.
- Hash OTPs before storage; use constant-time comparison on verification.
- Store OTPs keyed by identifier and purpose with TTL.
- Verify OTPs atomically to prevent replay.
- Send emails with magic links and fallback logging in development.
- Send SMS through configured providers; invalidate on failure.
- Multi-channel delivery prioritizes WhatsApp/SMS then email, with per-channel retries.

```mermaid
flowchart TD
Start(["Store OTP"]) --> Validate["Validate inputs"]
Validate --> Hash["Hash OTP with pepper"]
Hash --> SetTTL["Set cache key and TTL"]
SetTTL --> Deliver{"Delivery channel available?"}
Deliver --> |Email| SendEmail["send_email_otp_checked()"]
Deliver --> |SMS| SendSMS["send_sms_otp()"]
Deliver --> |Multi| MultiChannel["send_otp_multi_channel()"]
SendEmail --> Result["Return delivery result"]
SendSMS --> Result
MultiChannel --> Result
Result --> End(["Done"])
```

**Diagram sources**
- [otp_service.py:110-177](file://app/auth/otp_service.py#L110-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

**Section sources**
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

### Email Verification Flows
EmailVerificationService is the single source of truth for email verification. It ensures consistency across derived fields and provides decorators to require verified email.

Key behaviors:
- Canonical check uses timestamp field; booleans are derived.
- Marking verified sets timestamp and derived flags atomically.
- Unverified clears timestamp and derives flags based on other verifications.
- Decorator redirects unverified users to verification options.

```mermaid
flowchart TD
Entry(["Check email verification"]) --> ReadTS["Read email_verified_at"]
ReadTS --> IsVerified{"Timestamp present?"}
IsVerified --> |Yes| Allow["Allow access"]
IsVerified --> |No| Redirect["Redirect to verify_options"]
Allow --> End(["Continue"])
Redirect --> End
```

**Diagram sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [email_verification_service.py:176-191](file://app/auth/email_verification_service.py#L176-L191)

**Section sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [email_verification_service.py:176-191](file://app/auth/email_verification_service.py#L176-L191)

### Phone Verification Processes
PhoneVerificationService coordinates phone verification independently from delivery transport. It enforces email verification prerequisite, persists phone number changes, stores OTPs, selects transport (SMS or email), and verifies codes while updating verification flags.

Key behaviors:
- Requires verified email before initiating phone verification.
- Persists phone number updates atomically.
- Stores OTP keyed by email with purpose and TTL.
- Selects transport based on configuration; falls back to email if SMS unavailable.
- On successful verification, marks user and profile phone verified.

```mermaid
sequenceDiagram
participant User as "User"
participant PhoneSvc as "PhoneVerificationService"
participant OTP as "OTPService"
participant Config as "AuthConfiguration"
participant Provider as "SMSService"
User->>PhoneSvc : request_code(user, profile, phone)
PhoneSvc->>PhoneSvc : validate email_verified
PhoneSvc->>PhoneSvc : persist phone_number if changed
PhoneSvc->>OTP : store_otp(email, otp, purpose="phone_verification", ttl=300)
PhoneSvc->>Config : get_phone_verification_transport()
alt transport == "sms"
PhoneSvc->>Provider : send_message(phone, otp)
Provider-->>PhoneSvc : result
else transport == "email"
PhoneSvc->>OTP : send_email_otp_checked(email, otp, purpose)
OTP-->>PhoneSvc : result
end
PhoneSvc-->>User : result(success, transport, message)
```

**Diagram sources**
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:176-207](file://app/auth/phone_verification.py#L176-L207)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)

**Section sources**
- [phone_verification.py:68-166](file://app/auth/phone_verification.py#L68-L166)
- [phone_verification.py:176-207](file://app/auth/phone_verification.py#L176-L207)

### TOTP Implementation, Backup Codes, and Recovery
TOTP secrets are stored in MFASecret with encryption at rest and backward compatibility for legacy plaintext. Backup codes are generated, encrypted, stored, and consumed once. Recovery allows replacing a lost authenticator using a valid one-time backup code without granting global MFA policy bypass.

Key behaviors:
- Secrets are encrypted using Fernet; reading fails closed on wrong key.
- Legacy plaintext remains readable; upgrade occurs after successful TOTP verification.
- Backup codes are generated and encrypted; verification consumes the code.
- Login with backup code sets session proof method to "backup".
- Replacement requires re-enrollment; old factor remains until new one is proven.

```mermaid
classDiagram
class MFASecret {
+BigInteger user_id
+String mfa_type
+String secret
+Boolean is_active
+Text backup_codes
+String device_name
+DateTime last_used
+set_totp_secret(plaintext)
+get_totp_secret() String
+generate_backup_codes(count) String[]
+store_backup_codes(codes)
+get_backup_codes() String[]
+verify_backup_code(code) bool
}
class SecurityPolicy {
+totp_proof_setting_key(user) String
+totp_proof_matches(user, secret, stored_proof) bool
+record_totp_proof(user, verified_at, secret, commit) void
+recent_session_mfa_proof(max_age_seconds) bool
}
MFASecret --> SecurityPolicy : "used by login/recovery flows"
```

**Diagram sources**
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [security_policy.py:78-149](file://app/auth/security_policy.py#L78-L149)

**Section sources**
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [security_policy.py:78-149](file://app/auth/security_policy.py#L78-L149)
- [test_owner_mfa_security.py:410-481](file://tests/test_owner_mfa_security.py#L410-L481)
- [test_mfa_secret_encryption.py:12-114](file://tests/test_mfa_secret_encryption.py#L12-L114)

### Verification Status Tracking, Expiration Handling, and Retry Policies
- Verification status: EmailVerificationService.is_verified uses timestamp as canonical truth; phone verification updates both user and profile flags.
- Expiration: OTPs have TTLs (e.g., 300 seconds); invalidation occurs on delivery failure or after successful use.
- Retry policies: Email OTP sending retries transient failures with exponential backoff; permanent failures fail fast. Multi-channel delivery retries per channel and falls back to email.

Practical implications:
- Users cannot reuse OTPs; attempts are atomic.
- Delivery failures do not leave live codes; they are invalidated.
- Development mode logs OTPs when mail is unavailable; production never swallows failures silently.

**Section sources**
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

### Practical Examples: MFA Setup Flows and Verification Decorators
- MFA setup UI renders QR code and backup codes; client submits TOTP code to enable MFA.
- After enabling, session tracks MFA verification and method.
- Decorator require_email_verified enforces email verification before accessing protected views.

```mermaid
sequenceDiagram
participant User as "User"
participant UI as "mfa_setup.html"
participant Routes as "auth/routes.py"
participant Svc as "auth/services.py"
participant Model as "identity/models/user.py"
User->>UI : Open MFA setup page
UI->>Routes : GET /mfa/setup
Routes->>Svc : setup_2fa(user_id)
Svc->>Model : generate secret and backup codes
Svc-->>UI : QR code and backup codes
User->>UI : Enter TOTP code
UI->>Routes : POST /mfa/enable (code)
Routes->>Svc : verify_2fa_setup(user_id, otp)
Svc-->>Routes : success
Routes->>Routes : set session["mfa_verified"] = True
Routes-->>User : Redirect to dashboard
```

**Diagram sources**
- [mfa_setup.html:154-175](file://templates/auth/mfa_setup.html#L154-L175)
- [services.py:841-859](file://app/auth/services.py#L841-L859)
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)

**Section sources**
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)
- [mfa_setup.html:154-175](file://templates/auth/mfa_setup.html#L154-L175)
- [email_verification_service.py:176-191](file://app/auth/email_verification_service.py#L176-L191)

### Troubleshooting Common Verification Issues
- Invalid TOTP code: Audit event emitted; no attempt limits in this implementation.
- Invalid stored OTP: Audit event emitted; includes remaining attempts where applicable.
- Email delivery failure: Permanent failures fail fast; transient failures retry with backoff; development fallback logs OTP.
- SMS delivery failure: Invalidation of stored OTP; returns failure with reason.
- Moderator OTP access: Restricted to authorized roles; logs attempts; regenerates OTPs safely.

**Section sources**
- [services.py:772-816](file://app/auth/services.py#L772-L816)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [phone_verification.py:286-376](file://app/auth/phone_verification.py#L286-L376)

## Dependency Analysis
MFA and verification components depend on each other and external services:
- Auth services orchestrate 2FA verification and call OTPService for TOTP or stored OTP.
- PhoneVerificationService depends on OTPService and SMSService; selects transport via configuration.
- EmailVerificationService depends on database and audit service; provides decorators.
- MFASecret depends on encryption utilities; integrates with security policy for durable proof.
- Routes enforce MFA and update session state; integrate with security policy for proof recording.

```mermaid
graph LR
Routes["auth/routes.py"] --> Services["auth/services.py"]
Services --> OTP["auth/otp_service.py"]
Services --> EmailSvc["auth/email_verification_service.py"]
Services --> PhoneSvc["auth/phone_verification.py"]
PhoneSvc --> OTP
PhoneSvc --> SMS["notifications.sms_service"]
EmailSvc --> DB["database"]
MFASecret["identity/models/user.py::MFASecret"] --> Policy["auth/security_policy.py"]
Routes --> Policy
```

**Diagram sources**
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [security_policy.py:60-149](file://app/auth/security_policy.py#L60-L149)

**Section sources**
- [routes.py:1138-1160](file://app/auth/routes.py#L1138-L1160)
- [services.py:743-836](file://app/auth/services.py#L743-L836)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [email_verification_service.py:18-144](file://app/auth/email_verification_service.py#L18-L144)
- [phone_verification.py:22-238](file://app/auth/phone_verification.py#L22-L238)
- [user.py:1102-1193](file://app/identity/models/user.py#L1102-L1193)
- [security_policy.py:60-149](file://app/auth/security_policy.py#L60-L149)

## Performance Considerations
- OTP hashing and constant-time comparison minimize timing side-channels.
- Atomic compare-and-delete prevents OTP replay and reduces contention.
- Exponential backoff for email retries avoids overwhelming SMTP providers.
- Multi-channel delivery retries per channel with bounded attempts.
- Encrypted TOTP secrets add minimal overhead but ensure confidentiality.
- Session-based proof checks avoid repeated heavy operations within short windows.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid TOTP code: Ensure time synchronization and correct secret; audit events log reasons.
- Invalid stored OTP: Check TTL and purpose matching; ensure OTP was not already consumed.
- Email delivery failures: Inspect SMTP credentials and quotas; permanent failures return undeliverable codes.
- SMS delivery failures: Verify provider configuration; OTP is invalidated on failure.
- Moderator OTP access: Confirm role permissions and configuration; logs capture actions.

**Section sources**
- [services.py:772-816](file://app/auth/services.py#L772-L816)
- [otp_service.py:220-400](file://app/auth/otp_service.py#L220-L400)
- [otp_service.py:514-560](file://app/auth/otp_service.py#L514-L560)
- [phone_verification.py:286-376](file://app/auth/phone_verification.py#L286-L376)

## Conclusion
The MFA and verification system provides secure OTP handling, canonical email verification state, flexible phone verification, encrypted TOTP storage, and robust session-based proof enforcement. It balances security with usability through retries, fallbacks, and clear error reporting. Proper configuration and monitoring ensure reliable operation across environments.

[No sources needed since this section summarizes without analyzing specific files]