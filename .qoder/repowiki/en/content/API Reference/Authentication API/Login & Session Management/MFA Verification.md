# MFA Verification

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/auth/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [mfa_setup.html](file://templates/auth/mfa_setup.html)
- [mfa_status.html](file://templates/components/mfa_status.html)
- [test_owner_mfa_security.py](file://tests/test_owner_mfa_security.py)
- [identity_verification_service.py](file://app/wallet/services/identity_verification_service.py)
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
This document provides comprehensive API documentation for Multi-Factor Authentication (MFA) verification endpoints with a focus on TOTP token verification, backup code support, enrollment flows, and session continuation after successful verification. It explains how clients should integrate authenticator apps, use backup codes, handle errors such as expired or invalid codes, and follow security best practices including time-based validation and bypass prevention.

## Project Structure
The MFA feature spans authentication routes, mobile API endpoints, templates for setup and status, and supporting services:

- Authentication routes define the core MFA helper, login enforcement, enrollment generation, confirmation, and status views.
- Mobile API exposes a native app MFA verification endpoint that validates TOTP or SMS challenges.
- Templates provide user-facing setup, QR provisioning, backup code display, and status management.
- Tests validate enrollment, backup code recovery, replacement workflows, and session behavior.
- Wallet identity verification service includes an MFA verification helper used by higher-level services.

```mermaid
graph TB
Client["Client App"] --> WebRoutes["Flask Auth Routes<br/>TOTP verify, enable, confirm, status"]
Client --> MobileAPI["Native Mobile API<br/>POST /auth/mfa/verify"]
WebRoutes --> Helper["_verify_mfa_token()"]
MobileAPI --> Helper
Helper --> MFASecret["MFASecret Model<br/>TOTP secret + backup codes"]
WebRoutes --> Templates["Auth Templates<br/>Setup, Confirm, Status"]
MobileAPI --> Session["Server Session Creation"]
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)

## Core Components
- TOTP verification helper: Validates current TOTP codes and one-time backup codes, records proof, and encrypts historical plaintext secrets after successful verification.
- Login MFA enforcement: Requires TOTP for owners when policy is enabled; supports backup code recovery and sets session flags to continue login.
- Enrollment flow: Generates TOTP secret, QR code, and backup codes; stores pending enrollment securely; requires a valid TOTP code to activate.
- Backup code management: One-time use codes stored alongside the active TOTP secret; rotation supported via regeneration.
- Mobile MFA verification: Native app challenge-response flow using short-lived challenge tokens, TOTP or SMS verification, and server session creation.

Key responsibilities:
- Time-windowed TOTP validation with a small drift window.
- Backup code detection by length and explicit flagging.
- Session continuity via `mfa_verified`, `mfa_verified_at`, and `mfa_verified_method`.
- Owner-only enrollment gating and re-authentication requirements for factor replacement.

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)

## Architecture Overview
The MFA architecture separates concerns across routes, helpers, models, and templates:

- Routes orchestrate login MFA checks, enrollment generation, confirmation, and status rendering.
- The `_verify_mfa_token` helper centralizes TOTP and backup code logic, interacting with `MFASecret` and recording proofs.
- Mobile API uses a challenge token mechanism to bind client requests to users and methods, then delegates verification to the same helper.
- Templates render setup instructions, QR provisioning, backup code lists, and status controls.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Web as "Auth Routes"
participant Helper as "_verify_mfa_token"
participant Model as "MFASecret"
participant Session as "Session Store"
Client->>Web : "POST /login (username/password)"
Web->>Web : "Check owner MFA policy"
alt MFA required
Web->>Client : "Render login with mfa_code field"
Client->>Web : "POST /login (mfa_code)"
Web->>Helper : "Verify TOTP or backup code"
Helper->>Model : "Load active TOTP secret"
Model-->>Helper : "Secret + backup codes"
Helper-->>Web : "True/False"
alt Success
Web->>Session : "Set mfa_verified, method, at"
Web->>Session : "Start server session"
Web-->>Client : "Redirect to dashboard"
else Failure
Web-->>Client : "Flash error, re-render login"
end
else Not required
Web-->>Client : "Proceed with normal login"
end
```

**Diagram sources**
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)

## Detailed Component Analysis

### TOTP Token Verification Flow
- Endpoint usage:
  - Web login form submits `mfa_code` along with credentials.
  - Native mobile app calls `POST /auth/mfa/verify` with `challenge_token` and `code`.
- Parameter specifications:
  - `mfa_code`: 6-digit TOTP from authenticator app or 8-character one-time backup code.
  - `challenge_token`: Short-lived token binding the request to a specific user and MFA type.
- Validation rules:
  - TOTP validated against active `MFASecret` with a small time window.
  - Backup codes are case-insensitive and consumed once.
- Session continuation:
  - On success, set `mfa_verified`, `mfa_verified_at`, and `mfa_verified_method` (`totp` or `backup`).
  - Start server session and redirect to appropriate dashboard.

```mermaid
flowchart TD
Start(["Receive MFA Code"]) --> ValidateInput["Validate input length/format"]
ValidateInput --> CheckChallenge{"Mobile challenge present?"}
CheckChallenge --> |Yes| LoadChallenge["Load challenge data"]
CheckChallenge --> |No| SkipChallenge["Skip challenge check"]
LoadChallenge --> ResolveUser["Resolve user from challenge"]
ResolveUser --> Eligible{"Login eligible?"}
Eligible --> |No| ReturnError["Return eligibility error"]
Eligible --> |Yes| VerifyMethod{"MFA type"}
SkipChallenge --> VerifyMethod
VerifyMethod --> |TOTP| VerifyTOTP["Verify TOTP with window"]
VerifyMethod --> |SMS| VerifySMS["Verify stored OTP"]
VerifyTOTP --> TOTPOK{"Valid?"}
TOTPOK --> |Yes| RecordProof["Record TOTP proof + encrypt secret"]
TOTPOK --> |No| FailTOTP["Fail: invalid/expired"]
VerifySMS --> SMSPass{"Valid?"}
SMSPass --> |Yes| CreateSession["Create server session"]
SMSPass --> |No| FailSMS["Fail: invalid/expired"]
RecordProof --> CreateSession
CreateSession --> Continue(["Continue login/dashboard"])
FailTOTP --> End(["End"])
FailSMS --> End
ReturnError --> End
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)

### GET /verify-mfa Endpoint
- Purpose:
  - The repository does not expose a dedicated `GET /verify-mfa` endpoint for standalone TOTP verification.
  - MFA verification is integrated into the login flow and the native mobile verification endpoint.
- Recommended approach:
  - Use the web login flow to submit `mfa_code` after credentials.
  - Use the native mobile endpoint `POST /auth/mfa/verify` with a challenge token for app-to-server verification.

**Section sources**
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)

### MFA Setup Process
- Steps:
  1. User navigates to `/mfa/setup`.
  2. POST to `/mfa/enable` with optional device name generates:
     - TOTP secret.
     - QR code image.
     - Backup codes list.
  3. Pending enrollment is stored securely in the session as ciphertext.
  4. User scans QR or enters manual key in authenticator app.
  5. POST to `/mfa/confirm` with current 6-digit code activates MFA.
- Security:
  - No active MFA record exists until a valid TOTP code is confirmed.
  - Plaintext secret is never persisted; only encrypted forms are stored.
  - Owner-only enrollment requires password-verified provisional session.

```mermaid
sequenceDiagram
participant User as "User"
participant Setup as "GET /mfa/setup"
participant Enable as "POST /mfa/enable"
participant Confirm as "POST /mfa/confirm"
participant Model as "MFASecret"
participant Session as "Session Store"
User->>Setup : "Open setup page"
Setup-->>User : "Form with device_name"
User->>Enable : "Submit device_name"
Enable->>Session : "Store pending enrollment (encrypted)"
Enable-->>User : "QR code, secret, backup_codes"
User->>Confirm : "Submit current TOTP code"
Confirm->>Model : "Create/Update active TOTP secret"
Confirm->>Session : "Clear pending enrollment"
Confirm-->>User : "Success + next_url"
```

**Diagram sources**
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)

**Section sources**
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [test_owner_mfa_security.py:182-237](file://tests/test_owner_mfa_security.py#L182-L237)

### Secret Generation and QR Provisioning
- Secret generation:
  - Server-side TOTP secret created during `/mfa/enable`.
  - QR code provided as base64-encoded PNG data URL.
  - Manual setup key exposed for apps that do not support QR scanning.
- Storage:
  - Pending enrollment stored in session as Fernet ciphertext.
  - Active secret stored in `MFASecret` model and encrypted after first successful verification.

**Section sources**
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [test_owner_mfa_security.py:198-215](file://tests/test_owner_mfa_security.py#L198-L215)

### Recovery Code Management
- Backup codes:
  - Generated as a list of one-time codes during enrollment.
  - Stored alongside the active TOTP secret.
  - Consumed upon successful use; last-used timestamp updated.
- Rotation:
  - Regeneration replaces existing codes; old codes become invalid.
  - UI exposes regenerate action for backup codes.

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)
- [test_owner_mfa_security.py:410-481](file://tests/test_owner_mfa_security.py#L410-L481)

### Error Handling
Common errors and responses:
- Invalid TOTP code:
  - Returns failure with message indicating invalid or expired code.
  - For web login, flashes error and re-renders login form.
  - For mobile, returns 401 with structured error.
- Expired challenge:
  - Mobile endpoint returns 401 when challenge is expired or already used.
- MFA enrollment requirement:
  - Owners without active TOTP are redirected to setup; login blocked until enrollment completes.
- Backup code misuse:
  - Using an already-consumed backup code fails verification.

Best practices:
- Always enforce time-windowed TOTP validation.
- Treat backup codes as single-use and rotate them after loss.
- Do not allow fallback to unsupported methods for owner accounts.

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [test_owner_mfa_security.py:227-237](file://tests/test_owner_mfa_security.py#L227-L237)

### Client Implementation Examples
- TOTP app integration:
  - Scan QR code or enter manual key in authenticator app.
  - Submit current 6-digit code via web login form or mobile endpoint.
- Backup code usage:
  - Enter 8-character backup code when authenticator is unavailable.
  - Backup code sets `mfa_verified_method` to `backup`.
- Fallback mechanisms:
  - If TOTP fails, retry with fresh code within time window.
  - For mobile, request a new challenge if expired.
  - For web, re-enter credentials and code; ensure session flags are set correctly.

Security considerations:
- Enforce time-based validation with small drift window.
- Rotate backup codes after compromise.
- Prevent MFA bypass by requiring TOTP for owners when policy is enabled.

**Section sources**
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)

## Dependency Analysis
- Route dependencies:
  - `_verify_mfa_token` depends on `MFASecret` model and `pyotp` library.
  - Login flow depends on owner MFA policy and session utilities.
- Mobile API dependencies:
  - Challenge store and server session creation.
  - Delegates to `_verify_mfa_token` for TOTP and `otp_service` for SMS.
- Template dependencies:
  - Setup template posts to `/mfa/enable` and `/mfa/confirm`.
  - Status template displays backup codes and manage actions.

```mermaid
graph LR
Routes["auth/routes.py"] --> Helper["_verify_mfa_token"]
Routes --> Models["MFASecret"]
Routes --> Sessions["Session Utilities"]
Mobile["auth/mobile_api.py"] --> Helper
Mobile --> Sessions
Templates["templates/auth/mfa_setup.html"] --> Routes
TemplatesStatus["templates/components/mfa_status.html"] --> Routes
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:1838-2026](file://app/auth/routes.py#L1838-L2026)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [mfa_setup.html:33-157](file://templates/auth/mfa_setup.html#L33-L157)
- [mfa_status.html:53-118](file://templates/components/mfa_status.html#L53-L118)

## Performance Considerations
- TOTP verification is lightweight and stateless except for secret retrieval and backup code lookup.
- Limit rate limiting on mobile MFA verification to prevent brute-force attempts.
- Avoid unnecessary database writes; encrypt historical secrets only after successful verification.
- Use short-lived challenge tokens to minimize exposure and reduce storage overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or expired TOTP code:
  - Ensure device clock synchronization.
  - Retry within the valid window; request a new code if necessary.
- Expired mobile challenge:
  - Request a new challenge token from the client app.
- MFA enrollment requirement:
  - Complete setup and verification before proceeding with login.
- Backup code issues:
  - Confirm code is unused and matches the generated list.
  - Regenerate backup codes if compromised.

Operational tips:
- Inspect session flags `mfa_verified`, `mfa_verified_at`, and `mfa_verified_method`.
- Log verification failures with user context and IP for auditing.
- Validate owner MFA policy settings and active TOTP enrollment.

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [routes.py:950-1200](file://app/auth/routes.py#L950-L1200)
- [mobile_api.py:623-680](file://app/auth/mobile_api.py#L623-L680)
- [test_owner_mfa_security.py:227-237](file://tests/test_owner_mfa_security.py#L227-L237)

## Conclusion
The MFA system centers on robust TOTP verification, secure enrollment, and reliable backup code recovery. Clients should integrate authenticator apps, handle errors gracefully, and respect time-based validation windows. Owner accounts enforce mandatory TOTP when policy is enabled, preventing bypass through unsupported methods. The mobile API complements web flows with challenge-bound verification and server session establishment. Following these guidelines ensures secure, consistent, and user-friendly MFA experiences.

[No sources needed since this section summarizes without analyzing specific files]