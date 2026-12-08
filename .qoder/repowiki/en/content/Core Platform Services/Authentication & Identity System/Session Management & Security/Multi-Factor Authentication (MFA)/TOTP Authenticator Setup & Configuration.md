# TOTP Authenticator Setup & Configuration

<cite>
**Referenced Files in This Document**
- [app/identity/models/user.py](file://app\identity\models\user.py)
- [app/auth/routes.py](file://app\auth\routes.py)
- [app/auth/security_policy.py](file://app\auth\security_policy.py)
- [templates/auth/mfa_setup.html](file://templates\auth\mfa_setup.html)
- [tests/test_owner_mfa_security.py](file://tests\test_owner_mfa_security.py)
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
This document explains the complete TOTP authenticator enrollment workflow, including secret generation, QR code creation, backup codes, and verification. It also documents the `MFASecret` model, security policies for enrollment, API endpoints, error handling, integration with popular authenticator apps, and troubleshooting guidance. The goal is to help developers and operators understand how TOTP setup works end-to-end while maintaining strong security guarantees.

## Project Structure
The TOTP enrollment flow spans several modules:
- Model layer: `MFASecret` stores encrypted secrets, device metadata, backup codes, and timestamps.
- Route layer: Flask routes render the setup page, generate credentials, and confirm enrollment.
- Security policy: Session-based recent proof checks and persistent TOTP proof fingerprints.
- Frontend template: Renders QR code, manual key, backup codes, and confirmation form.
- Tests: Validate owner-only enrollment, session behavior, and post-enrollment login requirements.

```mermaid
graph TB
Client["Browser or Mobile Client"] --> SetupPage["GET /mfa/setup"]
SetupPage --> EnableEndpoint["POST /mfa/enable"]
EnableEndpoint --> ConfirmEndpoint["POST /mfa/confirm"]
ConfirmEndpoint --> StatusPage["GET /mfa/status"]
EnableEndpoint --> MFASecretModel["MFASecret (encrypted storage)"]
ConfirmEndpoint --> MFASecretModel
ConfirmEndpoint --> SecurityPolicy["Recent MFA proof and TOTP fingerprint"]
```

**Diagram sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

**Section sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)
- [templates/auth/mfa_setup.html:1-176](file://templates\auth\mfa_setup.html#L1-L176)

## Core Components
- `MFASecret`: Encrypted TOTP secret storage, backup codes management, device tracking, and last-used timestamp.
- Enrollment routes: `/mfa/setup`, `/mfa/enable`, `/mfa/confirm`, `/mfa/status`.
- Security policy: Recent session MFA proof validation and TOTP proof fingerprinting.
- Frontend template: QR code display, manual key entry, backup codes rendering, and confirmation submission.

Key responsibilities:
- Generate a cryptographically random Base32 TOTP secret.
- Produce a provisioning URI and QR code image for mobile apps.
- Store pending enrollment material as Fernet-encrypted JSON in the server-side session.
- Verify a live TOTP code before persisting an active `MFASecret` row.
- Enforce recent MFA proof when replacing an existing authenticator.

**Section sources**
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)
- [templates/auth/mfa_setup.html:1-176](file://templates\auth\mfa_setup.html#L1-L176)

## Architecture Overview
The enrollment architecture separates sensitive material from persistence until possession is proven:
- Step 1: User visits `/mfa/setup`. If an active TOTP factor exists, recent proof is required to replace it.
- Step 2: POST `/mfa/enable` generates a new secret, backup codes, provisioning URI, and QR code. Pending data is stored as encrypted JSON in the server-side session.
- Step 3: POST `/mfa/confirm` validates a live TOTP code against the pending secret. On success, it persists an active `MFASecret`, records backup codes, updates timestamps, sets session flags, and enables MFA on the user record.
- Step 4: GET `/mfa/status` shows enrollment status without exposing secrets.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Routes as "Flask Auth Routes"
participant Policy as "Security Policy"
participant Model as "MFASecret Model"
participant DB as "Database"
Browser->>Routes : GET /mfa/setup
Routes->>Policy : Check recent MFA proof if replacing
Policy-->>Routes : Allow or redirect
Routes-->>Browser : Render setup page
Browser->>Routes : POST /mfa/enable {device_name}
Routes->>Routes : Generate secret, backup codes, provisioning URI, QR
Routes->>Routes : Store pending enrollment (Fernet JSON) in session
Routes-->>Browser : {qr_code, secret, backup_codes, expires_in}
Browser->>Routes : POST /mfa/confirm {code}
Routes->>Routes : Load pending enrollment, validate expiry and ownership
Routes->>Routes : pyotp.TOTP(secret).verify(code, valid_window=1)
alt Valid code
Routes->>Model : Create or update MFASecret, set_totp_secret()
Routes->>Model : store_backup_codes(), update last_used
Routes->>Policy : record_totp_proof(user, verified_at, secret)
Routes->>DB : Commit MFASecret and user.mfa_enabled = True
Routes-->>Browser : {success, next_url}
else Invalid code
Routes-->>Browser : {success : false, error}
end
```

**Diagram sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

## Detailed Component Analysis

### MFASecret Model Structure
The `MFASecret` model provides secure storage and lifecycle management for TOTP factors:
- Fields:
  - `user_id`: Foreign key to the owning user.
  - `mfa_type`: Enumerated type; includes `totp`.
  - `secret`: Encrypted TOTP secret prefixed with `enc:v1:`.
  - `is_active`: Boolean flag indicating whether the factor is currently active.
  - `backup_codes`: Encrypted JSON list of one-time backup codes.
  - `device_name`: Human-readable label for the authenticator device.
  - `last_used`: Timestamp updated on successful verification or backup code use.
  - `created_at`: Creation timestamp.
- Methods:
  - `set_totp_secret(plaintext_secret)`: Encrypts and stores the TOTP secret using Fernet.
  - `get_totp_secret()`: Decrypts the stored secret; supports legacy plaintext values but fails closed on invalid ciphertext.
  - `generate_backup_codes(count)`: Produces randomized hex codes.
  - `store_backup_codes(codes)`: Encrypts and persists backup codes.
  - `get_backup_codes()`: Decrypts and returns backup codes.
  - `verify_backup_code(code)`: Validates and consumes a single-use backup code.

Complexity considerations:
- Encryption/decryption operations are constant time relative to secret length.
- Backup code operations are O(n) for search/remove within the list; typical count is small (e.g., 10).

Error handling:
- Empty or malformed secrets raise clear errors.
- Decryption failures fail closed and never treat corrupted ciphertext as plaintext.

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
+DateTime created_at
+set_totp_secret(plaintext_secret) void
+get_totp_secret() string
+totp_secret_is_encrypted bool
+generate_backup_codes(count) string[]
+store_backup_codes(codes) void
+get_backup_codes() string[]
+verify_backup_code(code) bool
}
```

**Diagram sources**
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)

**Section sources**
- [app/identity/models/user.py:1100-1200](file://app\identity\models\user.py#L1100-L1200)

### Enrollment Workflow and Security Policies
Enrollment is gated by identity resolution and recent proof requirements:
- Identity resolution:
  - Authenticated users can enroll directly.
  - Owners who have only provided their password receive a short-lived enrollment session tied to their public ID and expiration timestamp.
- Replacement protection:
  - If an active TOTP factor exists, recent session MFA proof is required to proceed with replacement.
  - For pre-authenticated owners, lack of recent proof redirects to login.
- Pending enrollment storage:
  - Secret, device name, backup codes, and expiration are stored as Fernet-encrypted JSON in the server-side session.
  - Legacy plaintext session keys are explicitly removed.
- Verification:
  - A live TOTP code must be validated against the pending secret with a small valid window.
  - On success, the system creates or updates `MFASecret`, encrypts the secret at rest, stores backup codes, updates `last_used`, records a TOTP proof fingerprint, and marks the user’s MFA enabled.
- Post-enforcement:
  - For non-pre-authenticated flows, session flags mark MFA verification method and timestamp.
  - For pre-authenticated owners, temporary session markers are cleared and the user must sign in again with both factors.

```mermaid
flowchart TD
Start(["Start Enrollment"]) --> ResolveIdentity["Resolve authenticated user or short-lived owner session"]
ResolveIdentity --> HasActive{"Existing active TOTP?"}
HasActive --> |Yes| RequireProof["Require recent session MFA proof"]
RequireProof --> ProofOK{"Proof valid?"}
ProofOK --> |No| RedirectLogin["Redirect to login or status"]
ProofOK --> |Yes| Proceed["Proceed to generate credentials"]
HasActive --> |No| Proceed
Proceed --> Generate["Generate secret, backup codes, provisioning URI, QR"]
Generate --> StorePending["Store pending enrollment (encrypted JSON) in session"]
StorePending --> Confirm["User submits current TOTP code"]
Confirm --> ValidateCode{"pyotp verify(code, valid_window=1)"}
ValidateCode --> |Invalid| Error["Return error response"]
ValidateCode --> |Valid| Persist["Persist MFASecret, backup codes, timestamps"]
Persist --> RecordProof["Record TOTP proof fingerprint"]
RecordProof --> EnableMFA["Set user.mfa_enabled = True"]
EnableMFA --> ClearPending["Clear pending enrollment and session markers"]
ClearPending --> End(["Enrollment Complete"])
```

**Diagram sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

**Section sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

### API Endpoints and Error Handling
Endpoints involved in TOTP enrollment:
- `GET /mfa/setup`: Renders the setup page. Requires authentication or a valid short-lived owner enrollment session. If replacing an existing factor, recent proof is enforced.
- `POST /mfa/enable`: Generates a new TOTP secret, backup codes, provisioning URI, and QR code. Stores pending enrollment securely in the session. Returns QR data URI, secret, backup codes, and expiration.
- `POST /mfa/confirm`: Verifies a live TOTP code against the pending secret. On success, persists `MFASecret`, records backup codes, updates timestamps, records TOTP proof, and enables MFA. Returns success message and next URL.
- `GET /mfa/status`: Displays enrollment status without exposing secrets.

Error handling highlights:
- Missing or expired enrollment session returns 401 or 400 with descriptive messages.
- Invalid TOTP code returns 400 with guidance to enter the current app code.
- Replacing an existing factor without recent proof returns 403 with instructions to sign in again.
- Corrupted pending enrollment triggers a warning log and requires re-starting setup.

Practical examples:
- Generating QR code:
  - Call `POST /mfa/enable` with `device_name`.
  - Use the returned `qr_code` data URI in your frontend image element.
  - Optionally display `secret` for manual entry into apps like Google Authenticator or Authy.
- Confirming enrollment:
  - Submit `POST /mfa/confirm` with `{ "code": "<current 6-digit>" }`.
  - On success, navigate to `next_url` (typically `/mfa/status`).

Integration with authenticator apps:
- Provisioning URI uses issuer name and account identifier derived from the user’s email or public ID.
- Apps such as Google Authenticator, Microsoft Authenticator, and Authy support standard TOTP URIs and will accept the generated QR code or manual key.

**Section sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [templates/auth/mfa_setup.html:1-176](file://templates\auth\mfa_setup.html#L1-L176)
- [tests/test_owner_mfa_security.py:160-359](file://tests\test_owner_mfa_security.py#L160-L359)

### Frontend Template Behavior
The setup template orchestrates the user experience:
- Displays warnings for pre-authenticated owners and replacement scenarios.
- Submits device name to `/mfa/enable` and renders QR code, manual key, and backup codes.
- Collects the current six-digit code and posts it to `/mfa/confirm`.
- Shows inline alerts for success and error states.

CSRF protection:
- Includes CSRF token input and sends `X-CSRFToken` header with requests.

Accessibility:
- Uses `aria-live` regions for dynamic messages.
- Provides numeric input mode and pattern constraints for the code field.

**Section sources**
- [templates/auth/mfa_setup.html:1-176](file://templates\auth\mfa_setup.html#L1-L176)

### Owner-Only Enrollment Flow
Owners requiring MFA receive a limited enrollment session after providing their password:
- Login redirects to `/mfa/setup` without setting `_user_id`; instead, `pending_owner_mfa_setup_user` and expiration are stored.
- Setup page enforces that owner access remains disabled until TOTP enrollment completes.
- After successful confirmation, temporary session markers are cleared and the owner must sign in again with both password and TOTP code.

Test coverage confirms:
- Short-lived enrollment session semantics.
- No active `MFASecret` row before proof.
- Successful activation after verifying a live TOTP code.
- Post-enrollment login challenge requiring both factors.

**Section sources**
- [tests/test_owner_mfa_security.py:160-359](file://tests\test_owner_mfa_security.py#L160-L359)
- [app/auth/routes.py:1806-1834](file://app\auth\routes.py#L1806-L1834)

## Dependency Analysis
The enrollment flow depends on:
- Cryptographic utilities for Fernet encryption/decryption.
- TOTP library (`pyotp`) for secret generation, provisioning URI, and code verification.
- QR code library (`qrcode`) for generating PNG images.
- Database ORM for `MFASecret` and `User` persistence.
- System configuration for storing TOTP proof fingerprints.

Coupling and cohesion:
- Routes encapsulate enrollment orchestration and delegate cryptographic and persistence tasks to models and utilities.
- `MFASecret` centralizes secret and backup code handling, improving cohesion.
- Security policy functions provide reusable checks for recent proof and proof matching.

Potential circular dependencies:
- Local imports inside route handlers avoid eager loading cycles between auth, identity, and security modules.

External integrations:
- Authenticator apps rely on standard TOTP provisioning URIs; no custom protocol is required.

```mermaid
graph TB
Routes["Auth Routes"] --> PyTOTP["pyotp"]
Routes --> QR["qrcode"]
Routes --> Fernet["Fernet (utils.security)"]
Routes --> MFASecret["MFASecret Model"]
Routes --> SystemConfig["SystemConfig"]
MFASecret --> Fernet
SystemConfig --> SecurityPolicy["Security Policy"]
```

**Diagram sources**
- [app/auth/routes.py:1873-1934](file://app\auth\routes.py#L1873-L1934)
- [app/identity/models/user.py:1123-1183](file://app\identity\models\user.py#L1123-L1183)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

**Section sources**
- [app/auth/routes.py:1873-1934](file://app\auth\routes.py#L1873-L1934)
- [app/identity/models/user.py:1123-1183](file://app\identity\models\user.py#L1123-L1183)
- [app/auth/security_policy.py:78-149](file://app\auth\security_policy.py#L78-L149)

## Performance Considerations
- QR code generation is CPU-bound but infrequent; consider caching per enrollment attempt rather than globally.
- TOTP verification uses a small valid window to reduce timing attacks and network drift issues.
- Fernet encryption/decryption overhead is minimal compared to I/O; batch operations where possible.
- Rate limiting protects enrollment endpoints from abuse; tune limits based on expected traffic patterns.
- Avoid logging secrets or backup codes; ensure logs redact sensitive fields.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid TOTP code:
  - Ensure the authenticator app displays the current 6-digit code.
  - Confirm time synchronization on the device.
  - Retry within the valid window; stale codes are rejected.
- Enrollment session expired:
  - Restart setup by visiting `/mfa/setup` and calling `/mfa/enable` again.
  - Pending enrollment is short-lived; do not delay confirmation.
- Cannot replace existing authenticator:
  - Sign in again using the current authenticator code or a one-time backup code to establish recent proof.
- Backup code usage:
  - Each backup code is single-use; once consumed, it cannot be reused.
  - Regenerate backup codes by re-enrolling and completing confirmation.
- Secret regeneration:
  - To rotate secrets, initiate replacement enrollment; the old factor remains active until the new one is confirmed.
- Migration from legacy methods:
  - Legacy plaintext secrets remain readable; they are encrypted on disk only after a successful TOTP verification.
  - Ensure all users migrate by completing TOTP enrollment; deletion services clean up inactive rows and backup codes.

Operational checks:
- Verify rate limiters are configured for `/mfa/enable` and `/mfa/confirm`.
- Inspect session storage for encrypted pending enrollment tokens.
- Confirm `MFASecret.is_active` transitions from false to true only after successful confirmation.

**Section sources**
- [app/auth/routes.py:1836-2035](file://app\auth\routes.py#L1836-L2035)
- [app/identity/models/user.py:1123-1193](file://app\identity\models\user.py#L1123-L1193)
- [tests/test_owner_mfa_security.py:160-359](file://tests\test_owner_mfa_security.py#L160-L359)

## Conclusion
The TOTP enrollment workflow balances usability and security by deferring persistence until possession is proven. Secrets are encrypted at rest, backup codes are managed securely, and replacement flows require recent proof to prevent unauthorized changes. The API surface is straightforward, integrates seamlessly with standard authenticator apps, and includes robust error handling. Operators should monitor rate limits, session hygiene, and audit logs to maintain a secure enrollment experience.

[No sources needed since this section summarizes without analyzing specific files]