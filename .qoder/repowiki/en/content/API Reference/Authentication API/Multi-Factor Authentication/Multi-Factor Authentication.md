# Multi-Factor Authentication

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [user.py](file://app/identity/models/user.py)
- [security_policy.py](file://app/auth/security_policy.py)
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
This document provides detailed API documentation for multi-factor authentication endpoints focused on TOTP enrollment, verification, backup code generation and usage, and owner account MFA enforcement. It explains the MFA secret lifecycle, time-based one-time password algorithm integration, backup code security, request/response schemas, error responses, integration patterns, mobile app compatibility, automated testing guidance, and security considerations including encryption, timing-safe comparisons, and audit logging.

## Project Structure
The MFA implementation spans authentication routes, identity models, and security policy utilities:
- Authentication routes define login flows, MFA setup, enablement, confirmation, status, and helper functions for pending enrollment sessions.
- Identity models define the MFA secret storage model with encrypted TOTP secrets, backup codes, device metadata, and validation helpers.
- Security policy utilities record and validate durable TOTP proof bound to a specific secret and enforce recent session-based MFA checks.

```mermaid
graph TB
Client["Client or Mobile App"] --> AuthRoutes["Authentication Routes<br/>TOTP setup, enable, confirm, status"]
AuthRoutes --> MFAModel["MFASecret Model<br/>Encrypted TOTP secret,<br/>backup codes, device info"]
AuthRoutes --> Policy["Security Policy<br/>TOTP proof recording,<br/>recent session checks"]
MFAModel --> Crypto["Fernet Encryption<br/>Secrets and backup codes"]
Policy --> SystemConfig["System Config Store<br/>Durable TOTP proof"]
```

**Diagram sources**
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

**Section sources**
- [routes.py:1-200](file://app/auth/routes.py#L1-L200)
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

## Core Components
- Authentication routes provide:
  - Login flow that enforces MFA when required and supports TOTP and backup code verification.
  - MFA setup page resolution for authenticated users or short-lived owner enrollment sessions.
  - MFA enablement endpoint generating TOTP credentials, QR provisioning URI, and backup codes without persisting them until confirmed.
  - MFA confirmation endpoint validating TOTP possession, encrypting and storing secrets, activating factors, and updating user flags.
  - MFA status endpoint returning enrolled factors without exposing secrets.
- MFASecret model provides:
  - Encrypted TOTP secret storage with legacy plaintext compatibility and transparent upgrade after successful verification.
  - Backup code generation, encrypted storage, retrieval, and single-use consumption.
  - Validation constraints for supported MFA types.
- Security policy utilities provide:
  - Durable TOTP proof recording bound to the exact secret fingerprint.
  - Recent session MFA proof checks allowing backup-code recovery while requiring fresh TOTP for sensitive operations.

**Section sources**
- [routes.py:33-104](file://app/auth/routes.py#L33-L104)
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

## Architecture Overview
The MFA architecture separates enrollment from activation:
- Enrollment generates ephemeral credentials stored only in an encrypted server-side session payload.
- Confirmation validates a live TOTP code, persists encrypted secrets, stores backup codes, updates last-used timestamps, records durable TOTP proof, and activates the factor.
- Owner accounts may require mandatory TOTP enrollment; backup codes can recover access but do not count as fresh TOTP proof for global policy toggles.

```mermaid
sequenceDiagram
participant User as "User"
participant Browser as "Browser"
participant Auth as "Auth Routes"
participant Model as "MFASecret Model"
participant Policy as "Security Policy"
User->>Browser : "POST /login (username/password)"
Browser->>Auth : "Login Request"
Auth->>Auth : "Check owner MFA requirement"
Auth-->>Browser : "Redirect to /mfa/setup if required"
User->>Browser : "GET /mfa/setup"
Browser->>Auth : "Setup Request"
Auth-->>Browser : "Render Setup Page"
User->>Browser : "POST /mfa/enable (device_name)"
Browser->>Auth : "Enable Request"
Auth->>Auth : "Generate TOTP secret + backup codes"
Auth->>Auth : "Store encrypted pending enrollment"
Auth-->>Browser : "{qr_code, secret, backup_codes, expires_in}"
User->>Browser : "Scan QR in authenticator app"
User->>Browser : "POST /mfa/confirm (code)"
Browser->>Auth : "Confirm Request"
Auth->>Model : "Persist encrypted secret + backup codes"
Auth->>Policy : "Record durable TOTP proof"
Auth-->>Browser : "{success, message, next_url}"
```

**Diagram sources**
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

## Detailed Component Analysis

### MFA Setup Endpoint
- Purpose: Render the TOTP enrollment UI for authenticated users or owners with a short-lived enrollment session.
- Behavior:
  - Resolves target user via current session or pending owner enrollment.
  - Detects existing active TOTP factor; requires recent MFA proof to replace it.
  - Renders setup template with context indicating pre-authenticated owner and replacement state.

Request:
- Method: GET
- Path: /mfa/setup
- Headers: Session cookie with valid auth or pending owner enrollment.

Response:
- Status: 200 HTML page
- Content: Setup form with instructions to verify the authenticator.

Error Responses:
- 302 Redirect to login when no valid enrollment identity exists.

**Section sources**
- [routes.py:1836-1870](file://app/auth/routes.py#L1836-L1870)

### MFA Enable Endpoint
- Purpose: Generate pending TOTP credentials and backup codes without marking MFA enabled.
- Behavior:
  - Validates enrollment identity and freshness.
  - Checks for existing active TOTP factor; requires recent MFA proof to replace.
  - Generates random Base32 TOTP secret and backup codes.
  - Stores encrypted pending enrollment payload with expiration.
  - Returns QR provisioning URI, secret, backup codes, and expiry window.

Request:
- Method: POST
- Path: /mfa/enable
- Form Fields:
  - device_name: string up to 100 characters.

Response JSON:
- success: boolean
- qr_code: base64 PNG data URI
- secret: Base32 TOTP secret
- backup_codes: array of 10 uppercase hex strings
- expires_in: integer seconds (600)

Error Responses:
- 401 Unauthorized: enrollment expired or session not fresh.
- 403 Forbidden: replacing existing factor without recent MFA proof.

Rate Limiting:
- 5 requests per hour.

**Section sources**
- [routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)

### MFA Confirm Endpoint
- Purpose: Verify TOTP possession, persist encrypted secrets, activate factor, and update user flags.
- Behavior:
  - Validates enrollment identity and freshness.
  - Loads and decrypts pending enrollment payload; rejects expired or mismatched payloads.
  - Verifies TOTP code with a valid window of 1.
  - Creates or updates MFASecret record, sets device name, marks active, stores backup codes, updates last_used.
  - Records durable TOTP proof bound to the verified secret.
  - Sets user.mfa_enabled and session MFA verification flags unless this is a pre-auth owner flow.
  - Clears pending enrollment and returns next URL.

Request:
- Method: POST
- Path: /mfa/confirm
- JSON Body or Form Field:
  - code: string TOTP code.

Response JSON:
- success: boolean
- message: string
- next_url: string redirect path

Error Responses:
- 401 Unauthorized: enrollment expired or session not fresh.
- 400 Bad Request: missing/expired enrollment payload or invalid TOTP code.

Rate Limiting:
- 5 requests per 5 minutes.

**Section sources**
- [routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)

### MFA Status Endpoint
- Purpose: Display enrolled MFA factors without exposing secrets.
- Behavior:
  - Requires login.
  - Queries all MFASecret records for the current user.
  - Renders status template with non-sensitive factor metadata.

Request:
- Method: GET
- Path: /mfa/status
- Headers: Session cookie with valid auth.

Response:
- Status: 200 HTML page
- Content: Non-sensitive MFA status view.

**Section sources**
- [routes.py:2029-2035](file://app/auth/routes.py#L2029-L2035)

### Login Flow and MFA Verification
- Purpose: Enforce MFA during login for users and owners, support TOTP and backup codes, and set session verification flags.
- Behavior:
  - Authenticates credentials.
  - For owners, enforces mandatory TOTP enrollment when configured; redirects to setup if missing.
  - Presents MFA challenge form when required.
  - Verifies submitted TOTP or backup code using helper function.
  - On success, sets session flags indicating method ("totp" or "backup") and timestamp.
  - Starts server session and proceeds to dashboard routing.

Request:
- Method: POST
- Path: /login
- Form Fields:
  - username: string
  - password: string
  - mfa_code: optional string (TOTP or 8-character backup code)

Response:
- Status: 302 Redirect to dashboard or MFA setup depending on policy.
- Form: When MFA is required, renders login template with require_mfa flag.

Error Responses:
- Invalid MFA code: re-renders login form with warning.
- Account locked: informs remaining lockout duration.

**Section sources**
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:33-104](file://app/auth/routes.py#L33-L104)

### MFASecret Data Model
- Purpose: Store encrypted TOTP secrets, backup codes, device metadata, and timestamps.
- Key Attributes:
  - user_id: foreign key to user.
  - mfa_type: enum-like string restricted to "totp", "sms", "webauthn".
  - secret: encrypted TOTP secret with prefix marker.
  - is_active: boolean flag.
  - backup_codes: encrypted JSON list of one-time codes.
  - device_name: human-readable label.
  - last_used: timestamp of last verification.
  - created_at: creation timestamp.

Methods:
- set_totp_secret: encrypts plaintext secret using Fernet and writes prefixed token.
- get_totp_secret: decrypts stored token or returns legacy plaintext; fails closed on decryption errors.
- totp_secret_is_encrypted: property indicating encryption state.
- generate_backup_codes: creates N random uppercase hex codes.
- store_backup_codes: encrypts JSON list of codes.
- get_backup_codes: decrypts and returns codes.
- verify_backup_code: consumes a code atomically and updates last_used.

Constraints:
- Unique constraint on (user_id, mfa_type).

**Section sources**
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)

### Security Policy Utilities
- Purpose: Record and validate durable TOTP proof bound to a specific secret and enforce recent session MFA checks.
- Functions:
  - totp_proof_matches: compares stored proof fingerprint against provided secret using HMAC compare_digest.
  - record_totp_proof: persists fingerprint and ISO timestamp into system configuration.
  - recent_session_mfa_proof: checks session flags and verifies recency within a configurable window.

Behavior:
- Proof is bound to the exact secret fingerprint, preventing reuse across rotated secrets.
- Recent session check allows backup-code recovery while requiring fresh TOTP for sensitive operations.

**Section sources**
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

### Class Diagram: MFASecret and Related Logic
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
+get_totp_secret() String
+totp_secret_is_encrypted bool
+generate_backup_codes(count) String[]
+store_backup_codes(codes) void
+get_backup_codes() String[]
+verify_backup_code(code) bool
}
class SecurityPolicy {
+totp_proof_matches(user, secret, stored_proof) bool
+record_totp_proof(user, verified_at, secret, commit) void
+recent_session_mfa_proof(max_age_seconds) bool
}
MFASecret --> SecurityPolicy : "used by login and confirm flows"
```

**Diagram sources**
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

### Sequence Diagram: Backup Code Recovery and Replacement
```mermaid
sequenceDiagram
participant User as "Owner User"
participant Auth as "Auth Routes"
participant Model as "MFASecret Model"
participant Policy as "Security Policy"
User->>Auth : "POST /login (username/password/mfa_code=backup)"
Auth->>Model : "verify_backup_code(code)"
Model-->>Auth : "True (consumed)"
Auth->>Policy : "record_totp_proof (not used for global toggle)"
Auth-->>User : "302 Redirect with mfa_verified_method=backup"
User->>Auth : "POST /mfa/enable (device_name)"
Auth->>Model : "generate new TOTP secret + backup codes"
Auth->>Auth : "store encrypted pending enrollment"
Auth-->>User : "{qr_code, secret, backup_codes, expires_in}"
User->>Auth : "POST /mfa/confirm (new TOTP code)"
Auth->>Model : "persist encrypted secret + backup codes"
Auth->>Policy : "record_totp_proof bound to new secret"
Auth-->>User : "{success, message, next_url}"
```

**Diagram sources**
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

### Flowchart: TOTP Verification Algorithm
```mermaid
flowchart TD
Start(["Function Entry"]) --> LoadSecret["Load Active TOTP Secret"]
LoadSecret --> IsBackup{"Is 8-char Backup Code?"}
IsBackup --> |Yes| VerifyBackup["Verify Backup Code"]
VerifyBackup --> BackupValid{"Code Valid?"}
BackupValid --> |Yes| ConsumeBackup["Consume Code and Update Last Used"]
BackupValid --> |No| ReturnFalse["Return False"]
IsBackup --> |No| DecryptSecret["Decrypt TOTP Secret"]
DecryptSecret --> ComputeTOTP["Compute TOTP with Valid Window"]
ComputeTOTP --> TOTPValid{"Code Matches?"}
TOTPValid --> |Yes| EncryptLegacy["Encrypt Legacy Plaintext Secret"]
EncryptLegacy --> RecordProof["Record Durable TOTP Proof"]
RecordProof --> UpdateLastUsed["Update Last Used Timestamp"]
UpdateLastUsed --> ReturnTrue["Return True"]
TOTPValid --> |No| ReturnFalse
ReturnFalse --> End(["Function Exit"])
ReturnTrue --> End
```

**Diagram sources**
- [routes.py:33-104](file://app/auth/routes.py#L33-L104)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

## Dependency Analysis
- Authentication routes depend on:
  - MFASecret model for secret storage and backup code operations.
  - Security policy utilities for durable proof recording and recent session checks.
  - Flask session for pending enrollment payloads and verification flags.
  - pyotp for TOTP generation and verification.
  - qrcode for provisioning QR image generation.
- MFASecret depends on:
  - Fernet encryption utility for secrets and backup codes.
  - System configuration store indirectly through security policy for durable proof.
- Security policy depends on:
  - System configuration store for persistent proof values.
  - HMAC compare_digest for timing-safe fingerprint comparison.

```mermaid
graph LR
Routes["Auth Routes"] --> Model["MFASecret Model"]
Routes --> Policy["Security Policy"]
Routes --> PyOTP["pyotp"]
Routes --> QR["qrcode"]
Model --> Fernet["Fernet Encryption"]
Policy --> SysCfg["System Config"]
```

**Diagram sources**
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

**Section sources**
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [user.py:1102-1204](file://app/identity/models/user.py#L1102-L1204)
- [security_policy.py:80-149](file://app/auth/security_policy.py#L80-L149)

## Performance Considerations
- Rate limiting protects MFA endpoints from abuse:
  - Enable: 5 per hour.
  - Confirm: 5 per 5 minutes.
  - Setup: 10 per hour.
- TOTP verification uses a small valid window (±1 time step), reducing computation and exposure.
- Backup code verification performs atomic removal and update, avoiding race conditions.
- Encrypted secret reads are lazy; legacy plaintext upgrades occur only after successful verification.
- Durable TOTP proof is stored once per successful verification, minimizing repeated cryptographic work.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid TOTP code:
  - Ensure the authenticator app is synchronized and the code is current.
  - Check rate limits and retry after cooldown.
- Expired enrollment:
  - Re-initiate setup; pending enrollment has a short lifetime.
- Missing encryption key:
  - Ensure ENCRYPTION_KEY is configured; decryption failures fail closed.
- Owner MFA policy:
  - If mandatory MFA is enforced, ensure TOTP is enrolled and verified; backup codes allow recovery but do not satisfy global policy toggles.
- Audit logs:
  - Review warnings for failed MFA verification and decryption errors.

**Section sources**
- [routes.py:940-1139](file://app/auth/routes.py#L940-L1139)
- [routes.py:1760-2050](file://app/auth/routes.py#L1760-L2050)
- [test_mfa_secret_encryption.py:1-114](file://tests/test_mfa_secret_encryption.py#L1-L114)

## Conclusion
The MFA implementation provides secure TOTP enrollment and verification with encrypted secret storage, one-time backup codes, and durable proof binding to specific secrets. Owner accounts can enforce mandatory TOTP, while backup codes offer controlled recovery without weakening global policy requirements. The design emphasizes fail-closed behavior, rate limiting, and clear separation between enrollment and activation, supporting robust integration with mobile authenticator apps and automated testing.

[No sources needed since this section summarizes without analyzing specific files]