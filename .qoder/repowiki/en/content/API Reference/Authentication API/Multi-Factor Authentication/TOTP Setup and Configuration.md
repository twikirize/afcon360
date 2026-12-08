# TOTP Setup and Configuration

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [user.py](file://app/identity/models/user.py)
- [security_policy.py](file://app/auth/security_policy.py)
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
This document explains how Time-based One-Time Password multi-factor authentication is enrolled, verified, and activated in the application. It covers:
- The MFA enrollment workflow from login through QR code generation, secret management, backup codes, and authenticator app integration.
- The pending credential process where TOTP credentials are generated but not immediately active until a valid code is verified.
- The `MFASecret` model structure, Fernet encryption of TOTP secrets and backup codes, and legacy plaintext compatibility.
- Request and response schemas for `/mfa/setup`, `/mfa/enable`, and `/mfa/confirm`.
- Error handling for invalid codes, expired sessions, and permission requirements.
- Practical guidance for integrating with Google Authenticator, Microsoft Authenticator, and Authy.
- Security considerations including secret encryption, timing-safe comparisons, session freshness, and audit logging of setup attempts.

## Project Structure
The TOTP enrollment flow spans Flask routes, an identity model, security policy helpers, and a browser template:
- Routes handle enrollment pages, pending credential generation, and final confirmation.
- The `MFASecret` model stores encrypted TOTP secrets and backup codes.
- Security policy records and validates recent TOTP possession.
- The template renders QR codes, manual keys, backup codes, and verification input.

```mermaid
graph TB
Browser["Browser<br/>auth/mfa_setup.html"] --> SetupRoute["Flask Route<br/>/mfa/setup"]
SetupRoute --> EnableRoute["Flask Route<br/>POST /mfa/enable"]
EnableRoute --> ConfirmRoute["Flask Route<br/>POST /mfa/confirm"]
EnableRoute --> MFASecretModel["Identity Model<br/>MFASecret"]
ConfirmRoute --> MFASecretModel
ConfirmRoute --> SecurityPolicy["Security Policy<br/>record_totp_proof, totp_proof_matches"]
MFASecretModel --> Encryption["Fernet Encryption<br/>TOTP secret + backup codes"]
SecurityPolicy --> SystemConfig["SystemConfig<br/>TOTP proof fingerprint"]
```

**Diagram sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)
- [mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)

**Section sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)
- [mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)

## Core Components
- **MFA Enrollment Routes**: Provide the setup page, generate pending TOTP credentials, and finalize activation after successful verification.
- **MFASecret Model**: Stores per-user TOTP secrets and backup codes, encrypting them at rest using Fernet and supporting legacy plaintext values.
- **Security Policy**: Records and verifies recent TOTP possession, enabling replacement flows and global policy checks.
- **Setup Template**: Renders QR codes, manual setup keys, backup codes, and collects the six-digit verification code.

Key responsibilities:
- Enforce short-lived enrollment sessions and server-side pending state.
- Generate provisioning URIs compatible with standard TOTP apps.
- Encrypt secrets and backup codes; fail closed on decryption errors.
- Require fresh authentication or recent MFA proof when replacing existing factors.

**Section sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)
- [mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)

## Architecture Overview
The TOTP enrollment architecture follows a three-step sequence:
1. **Setup Page**: Validates the user’s identity and shows the enrollment UI.
2. **Enable Credentials**: Generates a random TOTP secret, creates backup codes, and stores them as pending, encrypted data in the server-side session. Returns a QR code and manual key.
3. **Confirm Verification**: Validates the current TOTP code against the pending secret, persists and activates the factor, records a TOTP proof bound to the exact secret, and clears the pending enrollment.

```mermaid
sequenceDiagram
participant User as "User"
participant Browser as "Browser"
participant Setup as "GET /mfa/setup"
participant Enable as "POST /mfa/enable"
participant Confirm as "POST /mfa/confirm"
participant Model as "MFASecret"
participant Policy as "Security Policy"
User->>Browser : Open setup page
Browser->>Setup : Request enrollment page
Setup-->>Browser : Render mfa_setup.html
Browser->>Enable : Submit device name
Enable->>Enable : Generate TOTP secret and backup codes
Enable->>Enable : Store pending enrollment (encrypted)
Enable-->>Browser : QR code, secret, backup codes, expires_in
Browser->>Confirm : Submit 6-digit code
Confirm->>Confirm : Validate pending enrollment and expiry
Confirm->>Model : Persist and activate MFASecret
Confirm->>Policy : Record TOTP proof bound to secret
Confirm-->>Browser : Success message and next URL
```

**Diagram sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

## Detailed Component Analysis

### MFA Setup Endpoint
- **Purpose**: Render the TOTP enrollment page for authenticated users or password-verified owners awaiting MFA completion.
- **Behavior**:
  - Resolves the target user via a pre-auth owner enrollment session if present.
  - Detects existing active TOTP factors and enforces recent MFA proof before allowing replacement.
  - Renders the setup template with flags indicating pre-auth owner mode and whether an existing factor is being replaced.

```mermaid
flowchart TD
Start(["GET /mfa/setup"]) --> Resolve["Resolve target user or preauth owner"]
Resolve --> HasExisting{"Active TOTP factor exists?"}
HasExisting --> |No| Render["Render mfa_setup.html"]
HasExisting --> |Yes| ProofCheck{"Recent MFA proof?"}
ProofCheck --> |No| Redirect["Redirect to login or status"]
ProofCheck --> |Yes| Render
```

**Diagram sources**
- [routes.py:1836-1866](file://app/auth/routes.py#L1836-L1866)

**Section sources**
- [routes.py:1836-1866](file://app/auth/routes.py#L1836-L1866)

### MFA Enable Endpoint
- **Purpose**: Generate pending TOTP credentials without activating MFA.
- **Behavior**:
  - Requires a valid enrollment identity and fresh session if already authenticated.
  - If an active TOTP factor exists, requires recent MFA proof to proceed with replacement.
  - Generates a random Base32 secret and ten backup codes.
  - Stores pending enrollment data in the server-side session as Fernet-encrypted JSON, including user public ID, secret, device name, backup codes, expiration timestamp, and pre-auth owner flag.
  - Produces a provisioning URI and QR code image for scanning by authenticator apps.
  - Returns success payload containing QR code data URI, secret, backup codes, and expiration seconds.

```mermaid
flowchart TD
Start(["POST /mfa/enable"]) --> Identity["Validate enrollment identity and session freshness"]
Identity --> Existing{"Active TOTP factor?"}
Existing --> |Yes| ProofRequired["Require recent MFA proof"]
Existing --> |No| Generate["Generate secret and backup codes"]
ProofRequired --> Generate
Generate --> Pending["Store pending enrollment (encrypted)"]
Pending --> Provision["Build provisioning URI and QR code"]
Provision --> Response["Return QR, secret, backup codes, expires_in"]
```

**Diagram sources**
- [routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)

**Section sources**
- [routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)

### MFA Confirm Endpoint
- **Purpose**: Verify TOTP possession, persist and activate the authenticator, and record a durable proof bound to the exact secret.
- **Behavior**:
  - Validates enrollment identity and session freshness.
  - Loads and decrypts pending enrollment; rejects missing or corrupted payloads.
  - Checks that the pending enrollment belongs to the same user, has not expired, and matches the pre-auth owner context.
  - Verifies the submitted code against the pending secret with a small time window.
  - Creates or updates the `MFASecret` record, sets it active, stores backup codes, updates last-used timestamp, records TOTP proof, enables MFA on the user, and commits changes.
  - Clears pending enrollment and returns success with a next URL. For pre-auth owners, redirects back to login.

```mermaid
flowchart TD
Start(["POST /mfa/confirm"]) --> Identity["Validate enrollment identity and session freshness"]
Identity --> LoadPending["Load and decrypt pending enrollment"]
LoadPending --> ValidPending{"Valid and unexpired?"}
ValidPending --> |No| Reject["Reject and clear pending"]
ValidPending --> |Yes| VerifyCode["Verify TOTP code"]
VerifyCode --> CodeOK{"Code valid?"}
CodeOK --> |No| Reject
CodeOK --> |Yes| Persist["Persist MFASecret and backup codes"]
Persist --> RecordProof["Record TOTP proof bound to secret"]
RecordProof --> Activate["Enable MFA on user"]
Activate --> ClearPending["Clear pending enrollment"]
ClearPending --> Success["Return success and next URL"]
```

**Diagram sources**
- [routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)

**Section sources**
- [routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)

### MFASecret Model
- **Structure**:
  - `user_id`: Foreign key to the owning user.
  - `mfa_type`: Enumerated type; supports `totp`, `sms`, `webauthn`.
  - `secret`: Encrypted TOTP secret with a prefix marker; supports legacy plaintext for compatibility.
  - `is_active`: Boolean flag marking the factor as active.
  - `backup_codes`: Encrypted JSON array of one-time backup codes.
  - `device_name`: Human-readable label for the authenticator device.
  - `last_used`: Timestamp updated on verification or backup code usage.
  - `created_at`: Creation timestamp.
- **Encryption**:
  - `set_totp_secret` encrypts the plaintext secret using Fernet and prefixes it with a version marker.
  - `get_totp_secret` reads either legacy plaintext or decrypts the stored token; fails closed on decryption errors.
  - `generate_backup_codes` produces randomized hex codes.
  - `store_backup_codes` encrypts the list as JSON.
  - `get_backup_codes` decrypts and parses the list; returns empty list on failure.
  - `verify_backup_code` consumes a code atomically and updates last-used timestamp.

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
+set_totp_secret(plaintext)
+get_totp_secret() String
+totp_secret_is_encrypted bool
+generate_backup_codes(count) String[]
+store_backup_codes(codes)
+get_backup_codes() String[]
+verify_backup_code(code) bool
}
```

**Diagram sources**
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)

**Section sources**
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)

### Security Policy Helpers
- **TOTP Proof Matching**: Compares a stored proof fingerprint against the SHA-256 fingerprint of the provided secret using constant-time comparison to prevent timing attacks.
- **Recording Proof**: Persists a stable key under `mfa_totp_verified:<public_id>` containing the secret fingerprint and UTC timestamp.
- **Recent Session Proof**: Validates that the current session recently passed an enrolled MFA factor, allowing backup-code recovery while keeping global policy switches stricter.

```mermaid
flowchart TD
Start(["TOTP Proof Check"]) --> ComputeFingerprint["Compute SHA-256 fingerprint of secret"]
ComputeFingerprint --> Compare["Constant-time compare with stored fingerprint"]
Compare --> Match{"Match?"}
Match --> |Yes| Allow["Allow action requiring proof"]
Match --> |No| Deny["Deny action"]
```

**Diagram sources**
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

**Section sources**
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

### Setup Template
- **UI Elements**: Device name input, QR code display, manual setup key, backup code grid, and six-digit code input.
- **Client Flow**: Submits device name to `/mfa/enable`, displays returned QR code and backup codes, then submits the code to `/mfa/confirm` via JSON.
- **Error Handling**: Displays messages from server responses and disables buttons during requests.

**Section sources**
- [mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)

## Dependency Analysis
- **Routes depend on**:
  - Identity resolution helpers for pre-auth owner enrollment.
  - `MFASecret` for generating, storing, and verifying TOTP secrets and backup codes.
  - Security policy for recording and validating TOTP proof.
- **Model depends on**:
  - Fernet encryption utilities for secrets and backup codes.
  - JSON serialization for backup codes.
- **Template depends on**:
  - Flask route endpoints and CSRF tokens.
  - Client-side JavaScript for asynchronous requests.

```mermaid
graph LR
Routes["auth/routes.py"] --> Model["identity/models/user.py"]
Routes --> Policy["auth/security_policy.py"]
Template["templates/auth/mfa_setup.html"] --> Routes
Model --> Crypto["utils.security (_get_fernet)"]
Policy --> Config["models/system_config.py"]
```

**Diagram sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

**Section sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

## Performance Considerations
- **Rate Limiting**: Endpoints are rate-limited to reduce brute-force risk:
  - `/mfa/setup`: limited per hour.
  - `/mfa/enable`: limited per hour.
  - `/mfa/confirm`: limited per five minutes.
- **QR Generation**: Uses in-memory PNG generation; avoid excessive calls by caching QR images on the client side after first retrieval.
- **Encryption Overhead**: Fernet operations are lightweight; batch operations should minimize repeated crypto calls.
- **Session Storage**: Pending enrollment is short-lived and encrypted; keep enrollment steps concise to avoid unnecessary session churn.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- **Invalid TOTP Code**:
  - Ensure the device clock is synchronized and the code is entered within the valid window.
  - Re-generate credentials if the pending enrollment has expired.
- **Expired Enrollment Session**:
  - The pending enrollment expires after a fixed interval; start setup again if the timer elapses.
- **Permission Requirements**:
  - Replacing an existing authenticator requires recent MFA proof; sign in again using the current authenticator or a one-time backup code.
  - Pre-auth owner enrollment requires completing MFA before granting access.
- **Decryption Failures**:
  - Missing or incorrect encryption keys cause closed failures; verify environment configuration.
- **Backup Code Usage**:
  - Backup codes are single-use; once consumed, they cannot be reused.

**Section sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)
- [test_owner_mfa_security.py:175-521](file://tests/test_owner_mfa_security.py#L175-L521)
- [test_mfa_secret_encryption.py:1-114](file://tests/test_mfa_secret_encryption.py#L1-L114)

## Conclusion
The TOTP setup and configuration flow enforces secure enrollment through short-lived pending credentials, encrypted storage of secrets and backup codes, and strict verification before activation. The design prevents premature activation, protects sensitive material with Fernet encryption, and binds durable proofs to the exact secret used during verification. Integration with popular authenticator apps is straightforward via provisioning URIs and QR codes, while error handling and rate limiting protect against misuse.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Request and Response Schemas

- **GET /mfa/setup**
  - Purpose: Render the TOTP enrollment page.
  - Response: HTML page with enrollment form and status flags.
  - Errors: Redirects to login if no valid enrollment identity.

- **POST /mfa/enable**
  - Inputs:
    - `device_name`: Optional string, trimmed and capped at 100 characters.
  - Response JSON:
    - `success`: boolean
    - `qr_code`: base64 PNG data URI
    - `secret`: Base32 TOTP secret
    - `backup_codes`: array of strings
    - `expires_in`: integer seconds
  - Errors:
    - 401: Expired enrollment identity or non-fresh session.
    - 403: Existing factor present without recent MFA proof.

- **POST /mfa/confirm**
  - Inputs:
    - `code`: six-digit TOTP code (form field or JSON body).
  - Response JSON:
    - `success`: boolean
    - `message`: human-readable status
    - `next_url`: redirect target
  - Errors:
    - 401: Expired enrollment identity or non-fresh session.
    - 400: Missing or invalid pending enrollment, expired enrollment, or invalid code.
    - 403: Existing factor present without recent MFA proof.

**Section sources**
- [routes.py:1836-2026](file://app/auth/routes.py#L1836-L2026)

### Integrating with Popular Authenticator Apps
- **Google Authenticator**:
  - Scan the returned QR code or manually enter the Base32 secret.
  - Use the issuer name and account identifier embedded in the provisioning URI.
- **Microsoft Authenticator**:
  - Supports standard TOTP provisioning URIs; scan the QR code or enter the secret manually.
- **Authy**:
  - Accepts QR codes and manual entry; ensure the app is configured for TOTP.

Practical tips:
- Keep the device clock synchronized to avoid code drift.
- Save backup codes securely; they are shown only once.
- If the app does not recognize the issuer, use the manual setup key.

**Section sources**
- [mfa_setup.html:1-176](file://templates/auth/mfa_setup.html#L1-L176)
- [routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)

### Security Considerations
- **Secret Encryption**: TOTP secrets and backup codes are encrypted at rest using Fernet; invalid ciphertext fails closed.
- **Timing Attack Prevention**: Secret fingerprint comparison uses constant-time comparison to mitigate timing leaks.
- **Session Freshness**: Changing MFA requires a fresh session when already authenticated.
- **Audit Logging**: Setup attempts and confirmations are logged via route handlers and security policy functions; tests assert behavior around failed and successful flows.
- **Backup Codes**: Single-use and encrypted; consumption updates last-used timestamps.

**Section sources**
- [user.py:1102-1203](file://app/identity/models/user.py#L1102-L1203)
- [security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)
- [test_mfa_secret_encryption.py:1-114](file://tests/test_mfa_secret_encryption.py#L1-L114)
- [test_owner_mfa_security.py:175-521](file://tests/test_owner_mfa_security.py#L175-L521)