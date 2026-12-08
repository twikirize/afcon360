# Session Lifecycle & State Management

<cite>
**Referenced Files in This Document**
- [session_management.py](file://app/auth/session_management.py)
- [sessions.py](file://app/auth/sessions.py)
- [user.py](file://app/identity/models/user.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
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
This document explains the session lifecycle and state management for server-side sessions, device tracking, and state synchronization. It covers the dual-session architecture: short-lived server sessions for request authorization and long-lived device sessions for persistent authentication across devices. It also documents session creation, renewal, cleanup, automatic expiration handling, device fingerprinting, validation, concurrent session management, graceful logout, and security considerations such as session fixation prevention, timeout policies, and audit logging.

## Project Structure
The session subsystem spans a few focused modules:
- Flask session wrapper with timeout, rotation, and integrity checks
- Server-side session persistence and revocation
- Long-lived device session model and sliding expiry
- Audit service integration for security events
- Mobile API orchestration that ties both sessions together

```mermaid
graph TB
subgraph "Auth Layer"
SM["SessionManager<br/>Timeout, Rotation, Integrity"]
SS["ServerSession<br/>Short-lived server session"]
DS["Device Session (User.Session)<br/>Long-lived device session"]
MS["Mobile API Orchestrator"]
end
subgraph "Identity Layer"
U["User Model"]
end
subgraph "Audit Layer"
AS["AuditService<br/>Security Events"]
end
SM --> SS
MS --> SS
MS --> DS
DS --> U
SS --> AS
DS --> AS
```

**Diagram sources**
- [session_management.py:15-209](file://app/auth/session_management.py#L15-L209)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [user.py:169-170](file://app/identity/models/user.py#L169-L170)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

**Section sources**
- [session_management.py:1-230](file://app/auth/session_management.py#L1-L230)
- [sessions.py:1-306](file://app/auth/sessions.py#L1-L306)
- [user.py:169-170](file://app/identity/models/user.py#L169-L170)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

## Core Components
- SessionManager: Provides secure Flask session helpers including timeout calculation, rotation, integrity checks, and time remaining utilities.
- ServerSession: A database-backed short-lived session record used to authorize requests and support revocation.
- Device Session (User.Session): A long-lived session tied to a user and device fingerprint, supporting sliding expiry and absolute caps.
- AuditService: Centralized security event logging for session lifecycle events.
- Mobile API Orchestrator: Coordinates issuance of tokens and alignment between server and device sessions during login and refresh.

Key responsibilities:
- Create, validate, rotate, and invalidate server sessions
- Create, touch, revoke, and bulk-revoke device sessions
- Enforce timeouts and rotation intervals
- Detect new devices via fingerprinting
- Log all critical session events

**Section sources**
- [session_management.py:15-209](file://app/auth/session_management.py#L15-L209)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

## Architecture Overview
The system uses two complementary session types:
- Short-lived server sessions: Used for immediate request authorization and revocation control. They have a bounded TTL and are persisted in the database.
- Long-lived device sessions: Persisted per device with a stable fingerprint, sliding expiry, and an absolute cap to prevent indefinite access.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant Auth as "Mobile API"
participant Sess as "ServerSession Store"
participant Dev as "Device Session Store"
participant Audit as "AuditService"
Client->>Auth : Login / Request Tokens
Auth->>Sess : start_server_session(...)
Sess-->>Auth : server_session_id
Auth->>Dev : start_device_session(...)
Dev-->>Auth : device_session_id
Auth->>Audit : log "session_created", "device_session_created"
Auth-->>Client : Issue tokens + correlate session IDs
Note over Client,Dev : Subsequent authenticated requests use device session<br/>and align server session expiry on refresh
```

**Diagram sources**
- [sessions.py:19-60](file://app/auth/sessions.py#L19-L60)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

## Detailed Component Analysis

### Server-Side Session Management (Flask + DB)
- Timeout policy: Configurable default and role/KYC-aware adjustments; remember-me can extend within limits.
- Rotation: Periodic ID rotation to mitigate fixation and theft.
- Integrity: User agent hash comparison and optional IP change warnings.
- Invalidation: Manual and expired invalidation; placeholder for global invalidation if using shared store.

```mermaid
flowchart TD
Start(["Request"]) --> CheckAuth{"Authenticated?"}
CheckAuth --> |No| Redirect["Redirect to login"]
CheckAuth --> |Yes| Expired{"Expired?"}
Expired --> |Yes| Invalidate["Invalidate session"] --> Redirect
Expired --> |No| Integrity{"Integrity OK?"}
Integrity --> |No| Invalidate2["Invalidate due to violation"] --> Redirect
Integrity --> |Yes| Rotate{"Rotate needed?"}
Rotate --> |Yes| DoRotate["Rotate session ID"]
Rotate --> |No| Proceed["Continue handler"]
DoRotate --> Proceed
```

**Diagram sources**
- [session_management.py:175-209](file://app/auth/session_management.py#L175-L209)
- [session_management.py:46-87](file://app/auth/session_management.py#L46-L87)
- [session_management.py:117-143](file://app/auth/session_management.py#L117-L143)

**Section sources**
- [session_management.py:15-209](file://app/auth/session_management.py#L15-L209)

### Server Sessions (Short-Lived)
- Creation: Generates a unique session ID, sets TTL, persists metadata, and logs creation.
- Revocation: Marks session revoked and audits the action.
- Bulk revocation: Supports revoking all active server sessions for a user.

```mermaid
classDiagram
class ServerSession {
+string session_id
+string user_id
+string ip_address
+string user_agent
+datetime expires_at
+boolean is_revoked
}
```

**Diagram sources**
- [sessions.py:10-18](file://app/auth/sessions.py#L10-L18)

**Section sources**
- [sessions.py:19-110](file://app/auth/sessions.py#L19-L110)

### Device Sessions (Long-Lived)
- Fingerprinting: Stable hash derived from user agent or explicit device ID.
- Creation: Persists device session with TTL capped at 90 days from creation; detects new devices and emits additional audit events.
- Sliding expiry: Extends expiry up to the absolute cap, throttled by last touch time.
- Revocation: Single and bulk revocation with audit trails.

```mermaid
flowchart TD
Create(["Create Device Session"]) --> Fingerprint["Compute fingerprint"]
Fingerprint --> Cap["Apply 90-day absolute cap"]
Cap --> Persist["Persist device session"]
Persist --> NewDevice{"New device?"}
NewDevice --> |Yes| AuditNew["Audit 'new_signin'"]
NewDevice --> |No| Done["Done"]
AuditNew --> Done
Touch(["Touch Device Session"]) --> Throttle{"Last touch > 1h ago?"}
Throttle --> |No| NoUpdate["No update"]
Throttle --> |Yes| Extend["Extend expiry up to cap"]
Extend --> Commit["Commit"]
```

**Diagram sources**
- [sessions.py:113-117](file://app/auth/sessions.py#L113-L117)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

**Section sources**
- [sessions.py:113-196](file://app/auth/sessions.py#L113-L196)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

### Identity Model Integration (User ↔ Sessions)
- The User model exposes a one-to-many relationship to device sessions.
- Flask-Login uses public_id for session identity, ensuring consistent cross-module behavior.

```mermaid
erDiagram
USER {
bigint id PK
string public_id UK
boolean mfa_enabled
datetime last_login
}
DEVICE_SESSION {
bigint id PK
bigint user_id FK
string session_id UK
string device_id
string ip
string user_agent
datetime expires_at
datetime revoked_at
string revoked_reason
}
SERVER_SESSION {
string session_id PK
string user_id
string ip_address
string user_agent
datetime expires_at
boolean is_revoked
}
USER ||--o{ DEVICE_SESSION : "has many"
```

**Diagram sources**
- [user.py:169-170](file://app/identity/models/user.py#L169-L170)
- [sessions.py:10-18](file://app/auth/sessions.py#L10-L18)
- [sessions.py:120-196](file://app/auth/sessions.py#L120-L196)

**Section sources**
- [user.py:169-170](file://app/identity/models/user.py#L169-L170)
- [sessions.py:10-18](file://app/auth/sessions.py#L10-L18)

### Mobile API Orchestration (Dual-Session Alignment)
- On login: Creates both server and device sessions, issues tokens, and correlates them.
- On refresh: Validates device session, touches it to apply sliding expiry, and aligns server session expiry accordingly.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant API as "Mobile API"
participant Sess as "ServerSession"
participant Dev as "Device Session"
participant Audit as "AuditService"
Client->>API : Refresh token
API->>Dev : Resolve device session
Dev-->>API : Device record
API->>Dev : touch_device_session(session_id)
Dev-->>API : Updated expiry
API->>Sess : Align expires_at
Sess-->>API : Committed
API-->>Client : New tokens
```

**Diagram sources**
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)
- [mobile_api.py:714-739](file://app/auth/mobile_api.py#L714-L739)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

**Section sources**
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)
- [mobile_api.py:714-739](file://app/auth/mobile_api.py#L714-L739)

### Audit Logging for Session Events
- All session lifecycle events are logged through a unified audit service, capturing context like IP, user agent, and extra data.
- Security events include session creation, revocation, device session creation, new sign-in detection, and bulk revocations.

```mermaid
classDiagram
class AuditService {
+financial(**kwargs)
+api_call(**kwargs)
+data_access(**kwargs)
+security(**kwargs)
+data_change(**kwargs)
}
```

**Diagram sources**
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)

**Section sources**
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [sessions.py:32-56](file://app/auth/sessions.py#L32-L56)
- [sessions.py:67-100](file://app/auth/sessions.py#L67-L100)
- [sessions.py:154-189](file://app/auth/sessions.py#L154-L189)
- [sessions.py:213-236](file://app/auth/sessions.py#L213-L236)
- [sessions.py:254-267](file://app/auth/sessions.py#L254-L267)

## Dependency Analysis
- SessionManager depends on Flask session/request and current_app configuration.
- ServerSession and Device Session depend on SQLAlchemy models and the audit service for compliance logging.
- Mobile API orchestrates both session stores and ensures consistency during refresh.

```mermaid
graph LR
SM["SessionManager"] --> Flask["Flask session/request"]
SM --> Config["App config"]
SS["ServerSession"] --> DB["SQLAlchemy"]
DS["Device Session"] --> DB
SS --> Audit["AuditService"]
DS --> Audit
API["Mobile API"] --> SS
API --> DS
API --> Audit
```

**Diagram sources**
- [session_management.py:15-209](file://app/auth/session_management.py#L15-L209)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

**Section sources**
- [session_management.py:15-209](file://app/auth/session_management.py#L15-L209)
- [sessions.py:10-306](file://app/auth/sessions.py#L10-L306)
- [comprehensive_audit.py:524-627](file://app/audit/comprehensive_audit.py#L524-L627)
- [mobile_api.py:178-206](file://app/auth/mobile_api.py#L178-L206)

## Performance Considerations
- Session rotation interval balances security and overhead; adjust based on traffic patterns.
- Device session touch throttling avoids excessive writes; only updates when last touch exceeds a threshold.
- Absolute caps on device session expiry limit storage growth and reduce stale records.
- Audit logging uses direct inserts where appropriate to avoid ORM flush side effects.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Session expired unexpectedly: Verify SESSION_TIMEOUT_MINUTES and KYC-based timeout logic; ensure remember-me is set appropriately.
- Integrity violations: Check user agent changes; consider mobile clients that may vary headers.
- Device session not extending: Confirm touch_device_session is called within throttle window and that the session is not revoked.
- Revocation not taking effect: Ensure revoke calls target active records and that commits succeed; check audit logs for failures.

**Section sources**
- [session_management.py:46-87](file://app/auth/session_management.py#L46-L87)
- [session_management.py:117-143](file://app/auth/session_management.py#L117-L143)
- [sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [sessions.py:199-270](file://app/auth/sessions.py#L199-L270)
- [sessions.py:273-306](file://app/auth/sessions.py#L273-L306)

## Conclusion
The dual-session design separates short-lived server sessions for tight authorization control from long-lived device sessions for persistent, auditable device tracking. Combined with robust timeout policies, periodic rotation, device fingerprinting, and comprehensive audit logging, the system supports secure, scalable, and compliant session lifecycle management. Proper orchestration in the mobile API ensures alignment between both session types during login and refresh flows.

[No sources needed since this section summarizes without analyzing specific files]