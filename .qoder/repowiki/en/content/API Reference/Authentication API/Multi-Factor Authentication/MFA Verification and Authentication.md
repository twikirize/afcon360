# MFA Verification and Authentication

<cite>
**Referenced Files in This Document**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/security_policy.py](file://app/auth/security_policy.py)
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
10. [Appendices](#appendices)

## Introduction

This document explains the multi-factor authentication and MFA verification behavior implemented for the application. It focuses on:

- TOTP verification using `pyotp`.
- Time-window validation and code expiration handling.
- The session-based MFA proof system that tracks recent successful verifications.
- The 300-second timeout policy used by `recent_session_mfa_proof`.
- Verification flows for login, authenticator setup, replacement, confirmation, and sensitive operations.
- Request and response contracts for MFA-related endpoints.
- Error responses for invalid codes, expired secrets, and insufficient permissions.
- The relationship between MFA status and administrative privileges, especially for owner accounts.
- Automated testing approaches and mobile app compatibility considerations.

The goal is to make the MFA subsystem understandable for both developers and security reviewers without requiring deep familiarity with the rest of the codebase.

## Project Structure

MFA logic is primarily implemented under the authentication module:

- `app/auth/routes.py` defines HTTP routes for registration, login, email/phone verification, MFA enrollment, MFA confirmation, MFA status, and owner MFA enforcement.
- `app/auth/security_policy.py` centralizes owner-MFA policy decisions, TOTP proof recording, and session-based proof checks.
- Tests under `tests/test_owner_mfa_security.py` validate owner MFA behavior, including recent proof requirements and session state.

```mermaid
graph TB
Client["Client or Mobile App"] --> AuthRoutes["Authentication Routes<br/>app/auth/routes.py"]
AuthRoutes --> SecurityPolicy["Security Policy<br/>app/auth/security_policy.py"]
AuthRoutes --> MFASecret["MFASecret Model<br/>Identity Layer"]
AuthRoutes --> SystemConfig["SystemConfig Store"]
AuthRoutes --> Session["Flask Session"]
SecurityPolicy --> SystemConfig
SecurityPolicy --> Session
AuthRoutes --> PyOTP["pyotp Library"]
```

**Diagram sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1873-2026](file://app/auth/routes.py#L1873-L2026)
- [app/auth/security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [app/auth/security_policy.py:52-148](file://app/auth/security_policy.py#L52-L148)

**Section sources**
- [app/auth/routes.py:1-103](file://app/auth/routes.py#L1-L103)
- [app/auth/security_policy.py:1-148](file://app/auth/security_policy.py#L1-L148)

## Core Components

### TOTP Verification Helper

The `_verify_mfa_token` helper performs owner login MFA verification. Its responsibilities include:

- Loading an active TOTP secret for the user.
- Accepting backup codes when appropriate.
- Verifying a TOTP code using `pyotp.TOTP.verify(token, valid_window=1)`.
- Transparently encrypting historical plaintext secrets after a successful verification.
- Recording a persistent TOTP proof bound to the exact verified secret.
- Logging critical errors if `pyotp` cannot be imported.

```mermaid
flowchart TD
Start["_verify_mfa_token(user, token, backup_code)"] --> HasToken{"Token provided?"}
HasToken --> |No| ReturnFalse["Return False"]
HasToken --> |Yes| LoadSecret["Load active TOTP MFASecret"]
LoadSecret --> SecretExists{"Active TOTP secret exists?"}
SecretExists --> |No| ReturnFalse
SecretExists --> |Yes| IsBackup{"Backup code or 8-character code?"}
IsBackup --> |Yes| VerifyBackup["Verify backup code"]
VerifyBackup --> BackupOK{"Backup valid?"}
BackupOK --> |Yes| UpdateLastUsed["Update last_used and commit"]
BackupOK --> |No| ReturnFalse
IsBackup --> |No| VerifyTOTP["Create pyotp.TOTP and verify with valid_window=1"]
VerifyTOTP --> TOTPOK{"Code valid within time window?"}
TOTPOK --> |No| ReturnFalse
TOTPOK --> |Yes| EncryptIfNeeded["Encrypt plaintext secret if needed"]
EncryptIfNeeded --> RecordProof["Record TOTP proof bound to verified secret"]
RecordProof --> Commit["Commit database transaction"]
Commit --> ReturnTrue["Return True"]
```

**Diagram sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)

**Section sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)

### Owner MFA Policy

Owner MFA is treated as a system-wide policy. The policy reader:

- Uses an environment fallback when no persisted setting exists.
- Reads a persisted `REQUIRE_OWNER_MFA` value from `SystemConfig`.
- Fails closed in production when the persisted setting cannot be read.
- Returns a boolean indicating whether owner login requires MFA.

**Section sources**
- [app/auth/security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

### TOTP Proof Persistence

After a successful TOTP verification, the system records a non-secret proof containing:

- A SHA-256 fingerprint of the verified TOTP secret.
- An ISO-format UTC timestamp.
- A stable key derived from the user’s public ID.

This allows later checks to confirm that a recorded proof belongs to the exact secret that was verified.

**Section sources**
- [app/auth/security_policy.py:78-119](file://app/auth/security_policy.py#L78-L119)

### Recent Session MFA Proof

`recent_session_mfa_proof(max_age_seconds=300)` determines whether the current Flask session recently passed an enrolled MFA factor. It accepts:

- `mfa_verified = True`.
- `mfa_verified_method` equal to `"totp"` or `"backup"`.
- A valid, timezone-aware or naive `mfa_verified_at` timestamp.
- An age between zero and `max_age_seconds`, defaulting to 300 seconds.

This function enables workflows where a user who signed in with a one-time backup code can replace a lost authenticator, while stricter owner-only policy changes still require a fresh TOTP proof.

**Section sources**
- [app/auth/security_policy.py:123-148](file://app/auth/security_policy.py#L123-L148)

## Architecture Overview

The MFA architecture separates three concerns:

1. **Verification algorithm**: `pyotp.TOTP.verify` validates the submitted code against the stored secret with a small time window.
2. **Session proof tracking**: Flask session fields record whether MFA was verified, which method was used, and when.
3. **Persistent proof binding**: A `SystemConfig` entry binds the last successful TOTP proof to the exact secret fingerprint.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "auth.routes"
participant MFASecret as "MFASecret Model"
participant PyOTP as "pyotp.TOTP"
participant Policy as "security_policy"
participant DB as "Database"
Client->>Routes : Submit MFA code during login or setup
Routes->>MFASecret : Load active TOTP secret
MFASecret-->>Routes : Plaintext secret or backup codes
Routes->>PyOTP : Create TOTP and verify(code, valid_window=1)
PyOTP-->>Routes : Valid or invalid
alt Valid TOTP
Routes->>MFASecret : Update last_used
Routes->>Policy : record_totp_proof(user, verified_at, secret)
Policy->>DB : Persist fingerprint and timestamp
Routes->>DB : Commit transaction
Routes->>Client : Success
else Invalid or Expired
Routes->>Client : Error response
end
```

**Diagram sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)
- [app/auth/security_policy.py:104-119](file://app/auth/security_policy.py#L104-L119)

## Detailed Component Analysis

### Login MFA Flow

During owner login, the route:

1. Checks whether owner MFA is enforced.
2. If MFA is required, verifies either a backup code or a TOTP code.
3. On success, sets `mfa_verified`, `mfa_verified_at`, and `mfa_verified_method` in the session.
4. Records a persistent TOTP proof bound to the verified secret.

```mermaid
sequenceDiagram
participant User as "User"
participant LoginRoute as "Login Route"
participant VerifyHelper as "_verify_mfa_token"
participant Session as "Flask Session"
participant Policy as "security_policy"
User->>LoginRoute : Username, password, optional MFA code
LoginRoute->>LoginRoute : Check owner MFA policy
alt MFA Required
LoginRoute->>VerifyHelper : Verify MFA code
VerifyHelper->>VerifyHelper : Validate backup code or TOTP
VerifyHelper-->>LoginRoute : Success or failure
alt Success
LoginRoute->>Session : Set mfa_verified, mfa_verified_at, mfa_verified_method
LoginRoute->>Policy : record_totp_proof(...)
LoginRoute-->>User : Redirect to dashboard
else Failure
LoginRoute-->>User : Show invalid code error
end
else MFA Not Required
LoginRoute-->>User : Proceed without MFA
end
```

**Diagram sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1002-1004](file://app/auth/routes.py#L1002-L1004)
- [app/auth/security_policy.py:104-119](file://app/auth/security_policy.py#L104-L119)

**Section sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1002-1004](file://app/auth/routes.py#L1002-L1004)

### Authenticator Setup and Confirmation

The MFA setup flow generates pending credentials, displays a QR code, and requires a live TOTP code before activation. Replacement of an existing authenticator requires a recent session MFA proof.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Setup as "mfa_setup"
participant Enable as "mfa_enable"
participant Confirm as "mfa_confirm"
participant Policy as "security_policy"
participant DB as "Database"
Client->>Setup : GET /mfa/setup
Setup->>Setup : Check existing TOTP enrollment
Setup->>Policy : recent_session_mfa_proof()
Policy-->>Setup : True or False
Setup-->>Client : Render setup page
Client->>Enable : POST /mfa/enable
Enable->>Enable : Generate secret and backup codes
Enable->>Client : Return QR code and pending expiry
Client->>Confirm : POST /mfa/confirm with code
Confirm->>Confirm : Verify TOTP with valid_window=1
alt Existing enrollment being replaced
Confirm->>Policy : recent_session_mfa_proof()
Policy-->>Confirm : True or False
end
Confirm->>DB : Persist MFASecret and backup codes
Confirm->>Client : Success with next_url
```

**Diagram sources**
- [app/auth/routes.py:1840-1866](file://app/auth/routes.py#L1840-L1866)
- [app/auth/routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)
- [app/auth/routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)
- [app/auth/security_policy.py:123-148](file://app/auth/security_policy.py#L123-L148)

**Section sources**
- [app/auth/routes.py:1840-1866](file://app/auth/routes.py#L1840-L1866)
- [app/auth/routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)
- [app/auth/routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)

### Sensitive Operations Requiring Recent MFA Proof

Several sensitive operations check `recent_session_mfa_proof()` before allowing changes. These include replacing an existing authenticator and confirming replacement of an active enrollment. When the recent proof is missing, the server returns a permission-style error rather than silently allowing the change.

```mermaid
flowchart TD
Start["Sensitive Operation"] --> CheckAuth{"User authenticated?"}
CheckAuth --> |No| Deny["Deny Access"]
CheckAuth --> |Yes| CheckRecent["Check recent_session_mfa_proof()"]
CheckRecent --> RecentValid{"Within 300 seconds?"}
RecentValid --> |Yes| Allow["Allow Operation"]
RecentValid --> |No| RequireReauth["Require Re-authentication"]
RequireReauth --> Deny
```

**Diagram sources**
- [app/auth/routes.py:1851-1859](file://app/auth/routes.py#L1851-L1859)
- [app/auth/routes.py:1893-1898](file://app/auth/routes.py#L1893-L1898)
- [app/auth/routes.py:1975-1980](file://app/auth/routes.py#L1975-L1980)
- [app/auth/security_policy.py:123-148](file://app/auth/security_policy.py#L123-L148)

**Section sources**
- [app/auth/routes.py:1851-1859](file://app/auth/routes.py#L1851-L1859)
- [app/auth/routes.py:1893-1898](file://app/auth/routes.py#L1893-L1898)
- [app/auth/routes.py:1975-1980](file://app/auth/routes.py#L1975-L1980)
- [app/auth/security_policy.py:123-148](file://app/auth/security_policy.py#L123-L148)

### Request and Response Schemas

#### MFA Enable

| Field | Type | Required | Description |
|---|---|---:|---|
| `device_name` | string | No | Device label used for the new TOTP enrollment. Defaults to `Primary Device` and is truncated to 100 characters. |
| `success` | boolean | Yes | Whether pending TOTP credentials were generated. |
| `qr_code` | string | Conditional | Base64 PNG data URI when successful. |
| `secret` | string | Conditional | Pending TOTP secret. |
| `backup_codes` | array | Conditional | Generated backup codes. |
| `expires_in` | integer | Conditional | Seconds until the pending enrollment expires. |
| `error` | string | Conditional | Reason for failure, such as expired sign-in or owner enrollment session. |

#### MFA Confirm

| Field | Type | Required | Description |
|---|---|---:|---|
| `code` | string | Yes | Current TOTP code from the authenticator app. |
| `success` | boolean | Yes | Whether the authenticator was verified and activated. |
| `message` | string | Conditional | Human-readable result message. |
| `next_url` | string | Conditional | URL to navigate to after successful activation. |
| `error` | string | Conditional | Reason for failure, such as invalid code, expired setup, or missing recent MFA proof. |

#### MFA Status

The MFA status endpoint renders enrollment information without exposing authenticator secrets. It returns HTML rendered from the MFA status template.

#### Login MFA

Login MFA is not a standalone JSON API; it integrates into the login flow. On success, the session receives:

- `mfa_verified`: `True`.
- `mfa_verified_at`: ISO-format UTC timestamp.
- `mfa_verified_method`: `"totp"` for a live TOTP code or `"backup"` for a backup code.

**Section sources**
- [app/auth/routes.py:1873-1934](file://app/auth/routes.py#L1873-L1934)
- [app/auth/routes.py:1937-2026](file://app/auth/routes.py#L1937-L2026)
- [app/auth/routes.py:2029-2035](file://app/auth/routes.py#L2029-L2035)
- [app/auth/routes.py:1002-1004](file://app/auth/routes.py#L1002-L1004)

### Error Responses

| Scenario | Behavior | Typical Response Shape |
|---|---|---|
| Invalid TOTP code | Verification fails; setup or confirmation does not persist changes. | `{"success": false, "error": "..."}` |
| Expired pending enrollment | Setup payload is rejected. | `{"success": false, "error": "Authenticator setup expired. Start again."}` |
| Missing recent MFA proof during replacement | Change is denied even if the submitted code is valid. | `{"success": false, "error": "Your recent MFA verification has expired. Sign in again before replacing the authenticator."}` |
| Missing or expired owner enrollment session | Enrollment endpoints reject the request. | `{"success": false, "error": "Sign-in or owner enrollment session expired."}` |
| Missing `pyotp` dependency | MFA verification logs a critical error and returns failure instead of falling back to a custom algorithm. | Internal failure path; no private fallback is used. |

**Section sources**
- [app/auth/routes.py:97-103](file://app/auth/routes.py#L97-L103)
- [app/auth/routes.py:1883-1886](file://app/auth/routes.py#L1883-L1886)
- [app/auth/routes.py:1893-1898](file://app/auth/routes.py#L1893-L1898)
- [app/auth/routes.py:1943-1947](file://app/auth/routes.py#L1943-L1947)
- [app/auth/routes.py:1954-1963](file://app/auth/routes.py#L1954-L1963)
- [app/auth/routes.py:1967-1968](file://app/auth/routes.py#L1967-L1968)
- [app/auth/routes.py:1975-1980](file://app/auth/routes.py#L1975-L1980)

### Relationship Between MFA Status and Administrative Privileges

Owner accounts are subject to enhanced security controls:

- Owner MFA can be enforced through a system-wide policy.
- The policy defaults to the configured environment value but prefers a persisted `REQUIRE_OWNER_MFA` setting.
- In production, inability to read the persisted setting fails closed, preventing silent downgrade to password-only owner login.
- High-impact owner policy changes require a recent TOTP proof, not just any MFA method.
- Backup codes allow sign-in and account recovery, but they do not satisfy the stricter requirement for changing platform-wide MFA settings.

```mermaid
stateDiagram-v2
[*] --> Unauthenticated
Unauthenticated --> PasswordVerified : "Password accepted"
PasswordVerified --> MFARequired : "Owner MFA enforced"
PasswordVerified --> Dashboard : "Owner MFA not enforced"
MFARequired --> MFAVerified : "TOTP or backup code accepted"
MFAVerified --> Dashboard : "Proceed with session"
MFAVerified --> SensitiveOperation : "Recent TOTP proof for high-impact changes"
SensitiveOperation --> Dashboard : "Change applied"
MFARequired --> Unauthenticated : "Invalid code or expired session"
```

**Diagram sources**
- [app/auth/security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [app/auth/security_policy.py:52-74](file://app/auth/security_policy.py#L52-L74)
- [app/auth/routes.py:1002-1004](file://app/auth/routes.py#L1002-L1004)

**Section sources**
- [app/auth/security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)
- [app/auth/security_policy.py:52-74](file://app/auth/security_policy.py#L52-L74)

### Automated Testing Approaches

Tests should cover:

- Successful TOTP verification with a valid code.
- Rejection of invalid codes.
- Rejection of codes outside the allowed time window.
- Backup code acceptance and marking of `mfa_verified_method` as `"backup"`.
- Recent TOTP proof requirement for sensitive owner operations.
- Rejection when `mfa_verified_method` is `"backup"` but a fresh TOTP proof is required.
- Rejection when `mfa_verified_at` is older than the allowed maximum age.
- Persistent TOTP proof binding to the exact verified secret.

A representative test pattern validates that:

- A recent TOTP proof returns true.
- A backup-method proof returns false for strict TOTP-only checks.
- An old timestamp returns false even when the method is correct.

**Section sources**
- [tests/test_owner_mfa_security.py:509-521](file://tests/test_owner_mfa_security.py#L509-L521)

### Mobile App Compatibility Considerations

Mobile apps interacting with these endpoints should:

- Send the current TOTP code immediately after generating it from the authenticator app.
- Handle `valid_window=1` by retrying only once if the code is slightly out of sync.
- Respect `expires_in` for pending enrollment sessions.
- Treat `success: false` responses as failures and prompt the user to re-enter the code.
- Preserve session cookies so `mfa_verified`, `mfa_verified_at`, and `mfa_verified_method` remain available for subsequent requests.
- Avoid caching TOTP codes across requests.
- Display clear error messages for invalid codes, expired setups, and missing recent proofs.
- Support QR code rendering for initial setup when the backend returns a base64 PNG data URI.

[No sources needed since this section provides general guidance]

## Dependency Analysis

The MFA subsystem depends on several internal and external components:

- `pyotp` for standard TOTP generation and verification.
- Flask session storage for temporary MFA proof state.
- `SystemConfig` for persistent, non-secret TOTP proof binding.
- `MFASecret` model for storing encrypted secrets and backup codes.
- Owner MFA policy for enforcing privileged login requirements.

```mermaid
graph LR
Routes["auth.routes"] --> PyOTP["pyotp"]
Routes --> Session["Flask Session"]
Routes --> MFASecret["MFASecret"]
Routes --> SystemConfig["SystemConfig"]
SecurityPolicy["security_policy"] --> SystemConfig
SecurityPolicy --> Session
Routes --> SecurityPolicy
```

**Diagram sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1873-2026](file://app/auth/routes.py#L1873-L2026)
- [app/auth/security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

**Section sources**
- [app/auth/routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [app/auth/routes.py:1873-2026](file://app/auth/routes.py#L1873-L2026)
- [app/auth/security_policy.py:78-148](file://app/auth/security_policy.py#L78-L148)

## Performance Considerations

- TOTP verification uses a small time window (`valid_window=1`) to balance usability and security.
- Database writes occur only after successful verification to avoid unnecessary persistence.
- Persistent TOTP proof storage uses a non-secret fingerprint and timestamp, avoiding repeated secret comparisons.
- Session-based proof checks are lightweight and rely on in-process memory.
- Rate limiting is applied to sensitive endpoints such as MFA enable and confirm.
- Cryptographic operations use constant-time comparison for proof fingerprints.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

| Symptom | Likely Cause | Recommended Action |
|---|---|---|
| TOTP code always rejected | Clock drift or wrong secret | Regenerate QR code and ensure device time is synchronized. |
| Setup expires immediately | Pending enrollment timed out | Restart `/mfa/enable` and complete `/mfa/confirm` within the displayed expiry window. |
| Replacement blocked after valid code | Recent MFA proof expired | Re-authenticate with TOTP or backup code to refresh `mfa_verified_at`. |
| Owner policy change blocked | Strict TOTP-only proof required | Use a live TOTP code, not a backup code, for high-impact changes. |
| MFA unavailable due to missing library | `pyotp` import failure | Install `pyotp` and restart the application. Do not implement a private fallback. |

**Section sources**
- [app/auth/routes.py:97-103](file://app/auth/routes.py#L97-L103)
- [app/auth/routes.py:1954-1963](file://app/auth/routes.py#L1954-L1963)
- [app/auth/routes.py:1975-1980](file://app/auth/routes.py#L1975-L1980)
- [app/auth/security_policy.py:14-48](file://app/auth/security_policy.py#L14-L48)

## Conclusion

The MFA subsystem implements a secure, standards-compliant TOTP verification flow backed by `pyotp`. It combines short-lived session proof tracking with persistent, non-secret proof binding to support both convenience and strong security guarantees. Owner accounts receive enhanced protection through a configurable system-wide policy, strict recent-TOTP requirements for high-impact changes, and fail-closed behavior when policy configuration cannot be read. Endpoints return structured JSON responses for setup and confirmation flows, while login integrates MFA into the broader authentication lifecycle. Automated tests should validate time-window behavior, backup code handling, recent proof enforcement, and persistent proof binding.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Key Implementation Paths

- TOTP verification helper: `app/auth/routes.py`
- Owner MFA policy and session proof functions: `app/auth/security_policy.py`
- MFA setup, enable, confirm, and status routes: `app/auth/routes.py`
- Owner MFA security tests: `tests/test_owner_mfa_security.py`

[No sources needed since this section lists paths already referenced above]