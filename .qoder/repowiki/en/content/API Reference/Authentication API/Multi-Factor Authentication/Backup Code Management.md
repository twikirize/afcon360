# Backup Code Management

<cite>
**Referenced Files in This Document**
- [user.py](file://app/identity/models/user.py)
- [services.py](file://app/auth/services.py)
- [routes.py](file://app/auth/routes.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [mfa_status.html](file://templates/components/mfa_status.html)
- [test_owner_mfa_security.py](file://tests/test_owner_mfa_security.py)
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
This document explains how backup codes are generated, stored, and consumed within the MFA system. It focuses on secure one-time use code generation, encrypted storage, verification with consumption tracking, and the user experience for recovery scenarios. The goal is to help developers and operators understand the lifecycle, security properties, API surface, and edge cases such as code exhaustion and regeneration policies.

## Project Structure
Backup code functionality spans several layers:
- Identity model layer defines backup code generation, storage, retrieval, and verification.
- Auth services expose higher-level operations used by routes.
- Auth routes orchestrate enrollment, confirmation, and status display.
- Templates render backup codes and provide UI actions.
- Tests validate security behavior during enrollment and replacement flows.

```mermaid
graph TB
subgraph "Identity Layer"
MFASecret["MFASecret<br/>generate_backup_codes()<br/>store_backup_codes()<br/>get_backup_codes()<br/>verify_backup_code()"]
end
subgraph "Auth Services"
SvcGen["generate_backup_codes(user_id)"]
SvcVerify["verify_backup_code(user_id, code)"]
SvcHas["has_backup_codes(user_id)"]
end
subgraph "Auth Routes"
REnable["POST /mfa/enable"]
RConfirm["POST /mfa/confirm"]
RStatus["GET /mfa/status"]
end
subgraph "UI"
Template["mfa_status.html<br/>Display & Regenerate"]
end
MFASecret --> SvcGen
MFASecret --> SvcVerify
MFASecret --> SvcHas
REnable --> SvcGen
RConfirm --> MFASecret
RStatus --> Template
Template --> MFASecret
```

**Diagram sources**
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

**Section sources**
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

## Core Components
- MFASecret methods implement the core backup code lifecycle:
  - generate_backup_codes(count): creates secure random codes.
  - store_backup_codes(codes): persists an encrypted list of codes.
  - get_backup_codes(): decrypts and returns available codes.
  - verify_backup_code(code): validates a code and consumes it atomically.
- Auth services wrap identity logic for routes:
  - generate_backup_codes(user_id): delegates to OTP service or identity model.
  - verify_backup_code(user_id, code): verifies and consumes via OTP service.
  - has_backup_codes(user_id): checks availability.
- Auth routes coordinate enrollment and confirmation:
  - POST /mfa/enable: generates TOTP secret and backup codes; stores pending enrollment.
  - POST /mfa/confirm: validates TOTP possession, persists MFASecret, stores backup codes, and activates MFA.
  - GET /mfa/status: renders MFA status including backup codes.
- UI template displays backup codes and supports regeneration.

**Section sources**
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

## Architecture Overview
The backup code flow integrates identity models, auth services, and routes. During enrollment, backup codes are generated and returned to the client while being persisted only after successful TOTP proof. Verification consumes codes atomically and updates usage metadata.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Auth Routes"
participant Service as "Auth Services"
participant Model as "MFASecret"
participant DB as "Database"
Client->>Routes : POST /mfa/enable (device_name)
Routes->>Model : generate_backup_codes(count=10)
Model-->>Routes : List[str] backup_codes
Routes->>Routes : Store pending enrollment (secret, codes, TTL)
Routes-->>Client : {qr_code, secret, backup_codes, expires_in}
Client->>Routes : POST /mfa/confirm (code)
Routes->>Routes : Verify TOTP code
alt Valid TOTP
Routes->>Model : store_backup_codes(pending.backup_codes)
Model->>DB : Persist encrypted backup_codes
Routes->>DB : Activate MFASecret, set last_used
Routes-->>Client : success + next_url
else Invalid TOTP
Routes-->>Client : error
end
```

**Diagram sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)

## Detailed Component Analysis

### MFASecret Backup Code Lifecycle
- Generation:
  - Uses cryptographically secure randomness to produce hex tokens.
  - Default count is 10; callers can specify a different count.
- Storage:
  - Serializes the list of codes and encrypts them using Fernet before persistence.
  - Decryption is performed on read; errors return an empty list.
- Verification:
  - Loads decrypted codes, checks membership, removes the matched code, re-encrypts and saves the updated list.
  - Updates last_used timestamp on successful consumption.

```mermaid
flowchart TD
Start(["verify_backup_code(code)"]) --> Load["Load decrypted backup codes"]
Load --> Found{"Code present?"}
Found --> |No| Fail["Return False"]
Found --> |Yes| Remove["Remove code from list"]
Remove --> Save["Re-encrypt and save updated codes"]
Save --> Update["Set last_used = now(UTC)"]
Update --> Success["Return True"]
```

**Diagram sources**
- [user.py:1185-1193](file://app/identity/models/user.py#L1185-L1193)

**Section sources**
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)

### Auth Services Wrapper
- generate_backup_codes(user_id):
  - Resolves user by public_id and delegates to OTP service for regeneration.
- verify_backup_code(user_id, code):
  - Resolves user and delegates verification to OTP service.
- has_backup_codes(user_id):
  - Checks availability through OTP service.

These wrappers centralize user resolution and keep route handlers focused on HTTP concerns.

**Section sources**
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)

### Auth Routes for Enrollment and Confirmation
- POST /mfa/enable:
  - Generates TOTP secret and backup codes.
  - Stores pending enrollment with expiration.
  - Returns QR code, secret, backup codes, and expiry to the client.
- POST /mfa/confirm:
  - Validates TOTP code with a small valid window.
  - Persists MFASecret, stores backup codes, sets last_used, records TOTP proof, and enables MFA.
  - Handles pre-auth owner flows and session flags.
- GET /mfa/status:
  - Renders MFA status page that includes backup codes.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Enable as "POST /mfa/enable"
participant Confirm as "POST /mfa/confirm"
participant Status as "GET /mfa/status"
participant Model as "MFASecret"
Client->>Enable : device_name
Enable->>Model : generate_backup_codes()
Enable-->>Client : qr_code, secret, backup_codes, expires_in
Client->>Confirm : code
Confirm->>Confirm : verify TOTP
Confirm->>Model : store_backup_codes(pending.codes)
Confirm-->>Client : success + next_url
Client->>Status : authenticated
Status-->>Client : mfa_status.html with backup codes
```

**Diagram sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)

**Section sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)

### UI Components and User Experience
- The MFA status component retrieves active MFA data and displays backup codes when available.
- Users can regenerate backup codes via a button that triggers regeneration.
- A warning informs users that each code is single-use and should be saved securely.

```mermaid
flowchart TD
UStart(["Open MFA Status"]) --> CheckMFA{"MFA enabled?"}
CheckMFA --> |No| Prompt["Prompt to enable MFA"]
CheckMFA --> |Yes| ShowCodes["Render backup codes"]
ShowCodes --> Action{"User clicks Regenerate?"}
Action --> |Yes| Regen["Regenerate backup codes"]
Action --> |No| End(["Done"])
Regen --> Refresh["Refresh displayed codes"]
Refresh --> End
```

**Diagram sources**
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

**Section sources**
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

### Security Measures
- Random code generation uses cryptographically secure randomness.
- Backup codes are serialized and encrypted at rest using Fernet.
- Verification performs constant-time membership check semantics by removing the code atomically and updating timestamps.
- Enrollment requires proving possession of a TOTP code before persisting backup codes, preventing unauthorized storage.
- Rate limiting is applied to critical endpoints to mitigate brute force attempts.

**Section sources**
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [routes.py:1937-1939](file://app/auth/routes.py#L1937-L1939)

### API Endpoints Summary
- POST /mfa/enable
  - Purpose: Generate TOTP secret and backup codes; return QR and codes.
  - Request: form field device_name.
  - Response: JSON with success, qr_code, secret, backup_codes, expires_in.
- POST /mfa/confirm
  - Purpose: Validate TOTP, persist MFASecret, store backup codes, activate MFA.
  - Request: JSON or form field code.
  - Response: JSON with success and next_url or error message.
- GET /mfa/status
  - Purpose: Render MFA status including backup codes.
  - Response: HTML page with MFA state and backup codes.

**Section sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)

### Edge Cases and Policies
- Code exhaustion:
  - If all codes are consumed, verify_backup_code returns False; no further use is possible until regeneration.
- Regeneration policy:
  - Regenerating replaces the current set; existing unused codes become invalid because the stored list changes.
- Audit trail:
  - last_used is updated on successful consumption; additional audit logging may be integrated via existing audit services where applicable.
- Brute force protection:
  - Endpoint rate limiting reduces repeated verification attempts.

**Section sources**
- [user.py:1185-1193](file://app/identity/models/user.py#L1185-L1193)
- [routes.py:1937-1939](file://app/auth/routes.py#L1937-L1939)

## Dependency Analysis
Backup code functionality depends on:
- Cryptographic utilities for encryption and hashing.
- Database persistence for MFASecret records.
- Auth routes for orchestrating enrollment and confirmation.
- Templates for rendering UI.

```mermaid
graph LR
Routes["auth/routes.py"] --> Services["auth/services.py"]
Services --> Model["identity/models/user.py"]
Model --> Crypto["utils/security.py (Fernet)"]
Routes --> Template["templates/components/mfa_status.html"]
```

**Diagram sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

**Section sources**
- [routes.py:1900-2026](file://app/auth/routes.py#L1900-L2026)
- [services.py:974-1002](file://app/auth/services.py#L974-L1002)
- [user.py:1162-1193](file://app/identity/models/user.py#L1162-L1193)
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)

## Performance Considerations
- Encryption overhead:
  - Each verification reads, decrypts, modifies, and re-encrypts the backup codes list. Keep code counts reasonable (default 10).
- Database writes:
  - Consumption triggers a write; batch operations are not needed due to low frequency.
- Rate limiting:
  - Enforced on confirm endpoint to limit verification attempts.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Symptom: Backup codes not displayed.
  - Ensure MFA is enabled and backup codes exist; the template conditionally renders codes only when present.
- Symptom: Verification fails repeatedly.
  - Check rate limiting on confirm endpoint and ensure correct code format; backup codes are case-insensitive but must match exactly after normalization.
- Symptom: Codes exhausted unexpectedly.
  - Regenerate backup codes; note that regeneration replaces the current set and invalidates remaining unused codes.
- Symptom: Enrollment fails after password-only login.
  - Enrollment requires proving TOTP possession; tests confirm that password alone does not grant replacement access.

**Section sources**
- [mfa_status.html:64-92](file://templates/components/mfa_status.html#L64-L92)
- [routes.py:1937-1939](file://app/auth/routes.py#L1937-L1939)
- [test_owner_mfa_security.py:410-446](file://tests/test_owner_mfa_security.py#L410-L446)

## Conclusion
Backup codes provide a secure, single-use recovery mechanism for MFA. The implementation emphasizes cryptographic randomness, encrypted storage, atomic consumption, and strict enrollment controls. Operators should monitor code exhaustion, enforce regeneration policies, and rely on rate limiting to protect against brute force attacks. The UI offers clear feedback and regeneration capabilities to support user recovery workflows.