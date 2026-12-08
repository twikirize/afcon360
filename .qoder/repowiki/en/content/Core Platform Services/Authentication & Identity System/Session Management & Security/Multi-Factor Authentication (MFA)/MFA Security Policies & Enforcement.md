# MFA Security Policies & Enforcement

<cite>
**Referenced Files in This Document**
- [security_policy.py](file://app/auth/security_policy.py)
- [decorators.py](file://app/auth/decorators.py)
- [sessions.py](file://app/auth/sessions.py)
- [session_management.py](file://app/auth/session_management.py)
- [routes.py](file://app/auth/routes.py)
- [otp_service.py](file://app/auth/otp_service.py)
- [policy.py](file://app/auth/policy.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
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
10. [Appendices](#appendices)

## Introduction
This document explains the multi-factor authentication (MFA) security policy framework and its enforcement across the application. It covers system-wide authentication requirements, role-based MFA rules, risk-aware activation, session state for MFA proofs, and integration with authorization flows. It also documents audit trail generation, compliance considerations, and relationships with IP restrictions, device trust, and behavioral analysis.

## Project Structure
The MFA subsystem spans authentication routes, security policy readers, decorators, session management, OTP services, and a centralized audit service. The following diagram maps these components to their source files.

```mermaid
graph TB
A["Auth Routes<br/>app/auth/routes.py"] --> B["Security Policy Readers<br/>app/auth/security_policy.py"]
A --> C["OTP Service<br/>app/auth/otp_service.py"]
A --> D["Session Management<br/>app/auth/session_management.py"]
A --> E["Server Sessions<br/>app/auth/sessions.py"]
F["Authorization Decorators<br/>app/auth/decorators.py"] --> G["Policy API<br/>app/auth/policy.py"]
H["Audit Service<br/>app/audit/comprehensive_audit.py"] --> E
H --> A
I["Owner MFA Tests<br/>tests/test_owner_mfa_security.py"] --> A
I --> B
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)
- [test_owner_mfa_security.py:13-338](file://tests/test_owner_mfa_security.py#L13-L338)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)
- [test_owner_mfa_security.py:13-338](file://tests/test_owner_mfa_security.py#L13-L338)

## Core Components
- System-wide owner MFA policy reader that persists configuration and fails closed in production.
- TOTP proof recording and verification bound to the exact secret used.
- Session-scoped MFA proof validation with method tracking and time windows.
- Owner enrollment flow requiring a short-lived pre-auth session and backup code fallback.
- Centralized audit logging for sessions, device sessions, and security events.
- Authorization decorators and policy API for integrating MFA into route-level checks.

Key responsibilities:
- Enforce whether owner login requires MFA based on persisted settings.
- Record and validate recent TOTP possession for high-impact actions.
- Track MFA verification method and timestamp in the browser session.
- Provide server-side session lifecycle and device session tracking with audit trails.
- Log security events and provide reporting hooks for monitoring.

**Section sources**
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

## Architecture Overview
The MFA architecture combines persistent policy, session-bound proof, OTP handling, and audit logging. Owner MFA is enforced at login and sensitive policy changes, while general session integrity and timeouts are handled by session management utilities.

```mermaid
sequenceDiagram
participant Client as "Browser"
participant AuthRoutes as "Auth Routes"
participant SecPolicy as "Security Policy"
participant OTP as "OTP Service"
participant Sess as "Session Manager"
participant Audit as "Audit Service"
Client->>AuthRoutes : POST /login (username/password)
AuthRoutes->>SecPolicy : owner_mfa_required()
alt MFA required
AuthRoutes->>Client : Redirect to /mfa/setup or MFA challenge
Client->>AuthRoutes : Submit MFA code or backup code
AuthRoutes->>OTP : Verify TOTP or backup code
OTP-->>AuthRoutes : Verification result
AuthRoutes->>SecPolicy : record_totp_proof(user, secret)
AuthRoutes->>Sess : Set mfa_verified, mfa_verified_method, mfa_verified_at
AuthRoutes->>Audit : Log security event (session_created/device_session_created)
AuthRoutes-->>Client : 302 to dashboard
else MFA not required
AuthRoutes->>Audit : Log session creation
AuthRoutes-->>Client : 302 to dashboard
end
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:89-116](file://app/auth/session_management.py#L89-L116)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

## Detailed Component Analysis

### System-Wide Owner MFA Policy
- Persistent policy takes precedence over environment bootstrap values.
- Production failures fail closed to prevent password-only privileged access.
- High-impact policy changes require a recent TOTP proof tied to the exact secret.

```mermaid
flowchart TD
Start(["Read Owner MFA Policy"]) --> CheckDB["Attempt to read persisted setting"]
CheckDB --> DBOK{"Database OK?"}
DBOK --> |Yes| UseStored["Use stored boolean value"]
DBOK --> |No| ProdCheck{"Production environment?"}
ProdCheck --> |Yes| FailClosed["Fail closed: require MFA"]
ProdCheck --> |No| UseFallback["Use environment fallback"]
UseStored --> End(["Return effective policy"])
FailClosed --> End
UseFallback --> End
```

**Diagram sources**
- [security_policy.py:14-49](file://app/auth/security_policy.py#L14-L49)

**Section sources**
- [security_policy.py:14-49](file://app/auth/security_policy.py#L14-L49)
- [test_owner_mfa_security.py:13-338](file://tests/test_owner_mfa_security.py#L13-L338)

### TOTP Proof Recording and Validation
- Successful TOTP verification records a fingerprinted proof bound to the exact secret plus an ISO timestamp.
- Validation compares the stored fingerprint against the current secret using constant-time comparison.
- Recent session MFA proof allows backup-code sign-in for recovery flows while keeping global toggles strict.

```mermaid
classDiagram
class SecurityPolicy {
+owner_mfa_required() bool
+recent_owner_totp_proof(max_age_seconds) bool
+totp_proof_setting_key(user) string
+totp_proof_matches(user, secret, stored_proof) bool
+record_totp_proof(user, verified_at, secret, commit) void
+recent_session_mfa_proof(max_age_seconds) bool
}
```

**Diagram sources**
- [security_policy.py:52-149](file://app/auth/security_policy.py#L52-L149)

**Section sources**
- [security_policy.py:52-149](file://app/auth/security_policy.py#L52-L149)

### Owner Enrollment Flow and Backup Codes
- Password-only login for owners under MFA policy yields a short-lived enrollment session.
- Enrollment page enforces replacement protection; replacing an existing authenticator requires a fresh TOTP proof or backup code.
- Backup codes allow recovery without granting a fresh TOTP proof for global policy changes.

```mermaid
sequenceDiagram
participant User as "Owner"
participant Routes as "Auth Routes"
participant SecPolicy as "Security Policy"
participant OTP as "OTP Service"
User->>Routes : POST /login (password only)
Routes->>SecPolicy : owner_mfa_required()
SecPolicy-->>Routes : True
Routes-->>User : 302 to /mfa/setup (pending enrollment session)
User->>Routes : GET /mfa/setup
Routes->>SecPolicy : recent_session_mfa_proof()
alt Replacing existing factor
SecPolicy-->>Routes : False
Routes-->>User : Redirect to login or MFA status
else New enrollment
Routes-->>User : Render setup UI
User->>Routes : POST /mfa/enable (device name)
Routes->>OTP : Generate TOTP seed and backup codes
OTP-->>Routes : QR and codes
Routes-->>User : JSON setup response
end
```

**Diagram sources**
- [routes.py:1842-1869](file://app/auth/routes.py#L1842-L1869)
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)

**Section sources**
- [routes.py:1842-1869](file://app/auth/routes.py#L1842-L1869)
- [test_owner_mfa_security.py:175-481](file://tests/test_owner_mfa_security.py#L175-L481)

### Session Management for MFA State
- Browser session stores `mfa_verified`, `mfa_verified_method`, and `mfa_verified_at`.
- Time-window checks enforce recency for both owner-specific and general session proofs.
- Server sessions and device sessions are created, revoked, and audited with TTLs and sliding expiry.

```mermaid
flowchart TD
Entry(["Request with Session"]) --> CheckFlags{"mfa_verified present?"}
CheckFlags --> |No| Deny["Deny or redirect to login/MFA"]
CheckFlags --> |Yes| CheckMethod{"Method in (totp, backup)?"}
CheckMethod --> |No| Deny
CheckMethod --> |Yes| CheckTimestamp{"mfa_verified_at within window?"}
CheckTimestamp --> |No| Deny
CheckTimestamp --> |Yes| Allow["Allow access"]
```

**Diagram sources**
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)
- [session_management.py:89-116](file://app/auth/session_management.py#L89-L116)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

**Section sources**
- [security_policy.py:123-149](file://app/auth/security_policy.py#L123-L149)
- [session_management.py:89-116](file://app/auth/session_management.py#L89-L116)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)

### OTP Service Integration
- OTP service generates secure random codes, hashes them with HMAC-SHA256, and stores hashed values with TTL.
- Verification uses constant-time comparison and consumes the OTP atomically to prevent replay.
- Multi-channel delivery supports email, SMS, and WhatsApp with retries and dev fallback behavior.

```mermaid
flowchart TD
Gen(["Generate OTP"]) --> Hash["Hash OTP with pepper"]
Hash --> Store["Store hashed OTP with TTL"]
Store --> Deliver["Deliver via configured channels"]
Deliver --> Verify["Verify OTP hash"]
Verify --> Consume["Consume OTP atomically"]
Consume --> Result(["Success/Failure"])
```

**Diagram sources**
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

**Section sources**
- [otp_service.py:34-177](file://app/auth/otp_service.py#L34-L177)
- [otp_service.py:563-738](file://app/auth/otp_service.py#L563-L738)

### Authorization Decorators and Policy API
- Decorators enforce roles, permissions, wallet access, and audit access at route boundaries.
- Policy API centralizes capability checks and owner bypass logic.
- MFA can be integrated by combining these decorators with session MFA flags.

```mermaid
classDiagram
class Decorators {
+require_role(*roles)
+require_org_role(*roles)
+require_permission(permission, org_scoped)
+admin_required()
+owner_only()
+require_wallet_access()
+require_audit_access(required_permission)
}
class PolicyAPI {
+can(user, permission, org_id)
+can_in_context(user, permission, context)
+convenience wrappers...
}
Decorators --> PolicyAPI : "delegates capability checks"
```

**Diagram sources**
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)

**Section sources**
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)

### Audit Trail Generation and Compliance
- Session creation and revocation are logged with user, IP, user agent, and extra data.
- Device sessions log new device detection and revocation reasons.
- Security events use a unified audit service with severity levels and optional alerting.

```mermaid
sequenceDiagram
participant Sess as "Sessions"
participant Audit as "Audit Service"
Sess->>Audit : security(event_type="session_created", ...)
Sess->>Audit : security(event_type="device_session_created", ...)
Sess->>Audit : security(event_type="session_revoked", ...)
Sess->>Audit : security(event_type="all_device_sessions_revoked", ...)
```

**Diagram sources**
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [sessions.py:199-236](file://app/auth/sessions.py#L199-L236)
- [sessions.py:239-270](file://app/auth/sessions.py#L239-L270)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

**Section sources**
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [sessions.py:199-236](file://app/auth/sessions.py#L199-L236)
- [sessions.py:239-270](file://app/auth/sessions.py#L239-L270)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

## Dependency Analysis
- Auth routes depend on security policy for owner MFA decisions and on OTP service for token verification.
- Security policy depends on SystemConfig persistence and session state for proof validation.
- Session management integrates with Flask session and provides rotation, timeout, and integrity checks.
- Audit service is used by session lifecycle functions and can be extended for MFA events.
- Decorators rely on policy API for capability resolution and integrate with auth helpers.

```mermaid
graph LR
Routes["Auth Routes"] --> SecPolicy["Security Policy"]
Routes --> OTP["OTP Service"]
Routes --> SessMgr["Session Management"]
SessMgr --> Audit["Audit Service"]
Decorators["Decorators"] --> PolicyAPI["Policy API"]
SecPolicy --> Audit
```

**Diagram sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

**Section sources**
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [security_policy.py:14-149](file://app/auth/security_policy.py#L14-L149)
- [otp_service.py:22-177](file://app/auth/otp_service.py#L22-L177)
- [session_management.py:15-229](file://app/auth/session_management.py#L15-L229)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)
- [policy.py:52-102](file://app/auth/policy.py#L52-L102)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

## Performance Considerations
- Prefer cached or in-memory OTP storage with TTL to reduce database load during verification bursts.
- Avoid per-request heavy operations; batch audit writes where possible and use connection.execute patterns already present in audit logs.
- Limit database reads in policy checks; persist critical toggles and fail closed only when necessary.
- Rotate sessions periodically but throttle writes to avoid excessive overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If owner MFA policy appears ignored, verify persisted SystemConfig and ensure production fail-closed behavior is active.
- For enrollment loops, confirm that replacing an existing authenticator requires a fresh TOTP proof or backup code.
- If MFA verification fails unexpectedly, check pyotp availability and TOTP secret encryption status.
- For session issues, inspect `mfa_verified`, `mfa_verified_method`, and `mfa_verified_at` values and ensure timestamps are timezone-aware.
- For audit gaps, confirm audit service calls are invoked during session creation/revocation and device session events.

**Section sources**
- [security_policy.py:14-49](file://app/auth/security_policy.py#L14-L49)
- [routes.py:33-103](file://app/auth/routes.py#L33-L103)
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)

## Conclusion
The MFA security framework enforces system-wide owner MFA through persistent policy, tight session-bound proof validation, and robust OTP handling. Enforcement occurs at authentication boundaries and sensitive policy changes, with comprehensive audit trails supporting compliance and monitoring. Integrating with authorization decorators and policy APIs ensures consistent, fail-closed security across the application.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Configuration Examples
- Enable owner MFA globally by persisting the security toggle; tests demonstrate overriding process config with database values.
- Require recent TOTP proof for high-impact changes by checking session flags and timestamps before allowing policy updates.
- Integrate MFA into custom routes by combining `@login_required` with session checks and decorator-based role/permission guards.

**Section sources**
- [test_owner_mfa_security.py:13-338](file://tests/test_owner_mfa_security.py#L13-L338)
- [security_policy.py:52-149](file://app/auth/security_policy.py#L52-L149)
- [decorators.py:260-544](file://app/auth/decorators.py#L260-L544)

### Relationship with Other Security Features
- IP restrictions and device trust: device fingerprints and session metadata enable correlation with IP/user-agent changes; session integrity checks warn on mismatches.
- Behavioral analysis: audit events capture session lifecycle and security incidents; thresholds and alerts can be wired to external monitoring systems.
- KYC and risk tiers: session timeout policies can adapt to KYC tier calculations for shorter lifetimes under higher risk.

**Section sources**
- [session_management.py:24-44](file://app/auth/session_management.py#L24-L44)
- [session_management.py:117-138](file://app/auth/session_management.py#L117-L138)
- [comprehensive_audit.py:524-639](file://app/audit/comprehensive_audit.py#L524-L639)