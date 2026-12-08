# Logout & Session Termination

<cite>
**Referenced Files in This Document**
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/auth/sessions.py](file://app/auth/sessions.py)
- [app/auth/mobile_api.py](file://app/auth/mobile_api.py)
- [app/auth/mobile_tokens.py](file://app/auth/mobile_tokens.py)
- [templates/base.html](file://templates/base.html)
- [BACKLOG.md](file://BACKLOG.md)
- [tests/auth/test_mobile_registration_api.py](file://tests/auth/test_mobile_registration_api.py)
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
This document provides comprehensive API documentation for logout and session termination across the application. It focuses on:
- The server-side POST `/logout` endpoint used by web clients.
- The mobile logout flow under `/api/mobile/v1/auth/logout`.
- Server-side session destruction, device session revocation, token invalidation, and Redis cleanup.
- Client-side cleanup procedures, redirect handling, CSRF requirements, and error recovery.
- Security considerations such as complete session revocation, preventing re-authentication loops, and ensuring all access tokens are invalidated.
- Monitoring and logging for logout events, plus troubleshooting common issues.

## Project Structure
Logout functionality spans multiple layers:
- Web authentication routes define a POST-only `/logout` endpoint that clears Flask sessions, revokes server and device sessions, and redirects to login.
- Mobile APIs revoke device sessions, server sessions, and mark sessions revoked in Redis.
- Session utilities manage server sessions and device sessions with audit logging.
- Templates render logout forms using POST + CSRF tokens.
- Backlog notes enforce POST-only behavior and migration of legacy GET anchors.

```mermaid
graph TB
client["Web or Mobile Client"] --> web_logout["POST /logout<br/>Flask route"]
client --> mobile_logout["POST /api/mobile/v1/auth/logout<br/>Mobile API"]
web_logout --> revoke_server["Revoke server session"]
web_logout --> revoke_device["Revoke device session"]
web_logout --> clear_session["Clear Flask session keys"]
web_logout --> redirect_login["Redirect to login page"]
mobile_logout --> revoke_mobile_device["Revoke device session"]
mobile_logout --> revoke_mobile_server["Revoke server session"]
mobile_logout --> mark_revoked["Mark session revoked in Redis"]
revoke_server --> audit["Audit service"]
revoke_device --> audit
mark_revoked --> redis["Redis store"]
```

**Diagram sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)

**Section sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [templates/base.html:406-411](file://templates/base.html#L406-L411)
- [BACKLOG.md:3674-3680](file://BACKLOG.md#L3674-L3680)

## Core Components
- Web logout endpoint:
  - POST `/logout` requires login, revokes server and device sessions, clears sensitive Flask session keys, flashes a message, and redirects to login.
- Mobile logout endpoint:
  - POST `/api/mobile/v1/auth/logout` revokes device session, revokes server session, marks session revoked in Redis, and returns success or error JSON.
- Session utilities:
  - `revoke_session`, `revoke_all_sessions_for_user`, `revoke_device_session`, `revoke_all_device_sessions_for_user`, `touch_device_session`.
- Token management:
  - Mobile tokens issued and rotated via Redis; refresh-token reuse detection triggers revocation.
- Template integration:
  - Logout buttons use POST forms with CSRF tokens.

**Section sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [templates/base.html:406-411](file://templates/base.html#L406-L411)

## Architecture Overview
The logout architecture ensures complete revocation across server sessions, device sessions, and token stores.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Flask as "Flask Auth Route"
participant Sessions as "Session Utilities"
participant Audit as "Audit Service"
participant Redis as "Redis Store"
Browser->>Flask : POST /logout (CSRF)
Flask->>Sessions : revoke_session(server_session_id)
Sessions->>Audit : log session_revoked
Flask->>Sessions : revoke_device_session(device_session_id)
Sessions->>Audit : log device_session_revoked
Flask->>Flask : logout_user()
Flask->>Flask : clear session keys
Flask-->>Browser : 302 Redirect to login
```

**Diagram sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)

## Detailed Component Analysis

### Web Logout Endpoint: POST /logout
- Purpose: End user session, revoke server and device sessions, clear sensitive session data, and redirect to login.
- Security: Requires login; uses CSRF protection via form submission.
- Cleanup:
  - Revokes server session if present.
  - Revokes device session if present.
  - Calls `logout_user()` to terminate Flask-Login state.
  - Clears specific session keys including identifiers, context, and organization data.
  - Flashes informational message and redirects to login.

```mermaid
flowchart TD
Start(["POST /logout"]) --> CheckAuth{"Authenticated?"}
CheckAuth --> |No| Deny["Return 401/redirect to login"]
CheckAuth --> |Yes| RevokeServer["Revoke server session"]
RevokeServer --> RevokeDevice["Revoke device session"]
RevokeDevice --> LogoutUser["logout_user()"]
LogoutUser --> ClearKeys["Clear session keys"]
ClearKeys --> FlashMsg["Flash 'You have been logged out.'"]
FlashMsg --> Redirect["Redirect to auth.login"]
Redirect --> End(["Done"])
```

**Diagram sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)

**Section sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)

### Mobile Logout Endpoint: POST /api/mobile/v1/auth/logout
- Purpose: Revoke mobile device session, server session, and mark session revoked in Redis.
- Behavior:
  - Resolves mobile context and validates bearer token.
  - Revokes device session with reason `mobile_logout`.
  - Revokes server session with `revoked_by_user_id`.
  - Marks session revoked in Redis.
  - Returns JSON success or error response.

```mermaid
sequenceDiagram
participant App as "Mobile App"
participant API as "Mobile API"
participant Sessions as "Session Utilities"
participant Redis as "Redis Store"
App->>API : POST /api/mobile/v1/auth/logout (Bearer)
API->>Sessions : revoke_device_session(session_id, user_id, reason="mobile_logout")
API->>Sessions : revoke_session(server_session_id, revoked_by_user_id=user.id)
API->>Redis : mark_mobile_session_revoked(session_id)
API-->>App : {success : true, data : {revoked : true}}
```

**Diagram sources**
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)

**Section sources**
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [tests/auth/test_mobile_registration_api.py:345-388](file://tests/auth/test_mobile_registration_api.py#L345-L388)

### Session Utilities: Server and Device Sessions
- Server sessions:
  - `start_server_session`: creates server session record and audits creation.
  - `revoke_session`: marks server session revoked and audits revocation.
  - `revoke_all_sessions_for_user`: bulk revocation for security-triggered scenarios.
- Device sessions:
  - `start_device_session`: creates long-lived device session with fingerprinting and auditing.
  - `revoke_device_session`: revokes specific device session and audits.
  - `revoke_all_device_sessions_for_user`: sign-out-everywhere capability.
  - `touch_device_session`: sliding expiry extension up to 90-day cap.

```mermaid
classDiagram
class ServerSession {
+string session_id
+string user_id
+string ip_address
+string user_agent
+datetime expires_at
+bool is_revoked
+start_server_session(public_user_id, ip, ua, ttl_hours) string
+revoke_session(session_id, revoked_by_user_id) bool
+revoke_all_sessions_for_user(public_user_id) void
}
class DeviceSession {
+string session_id
+int user_id
+string device_id
+string ip
+string user_agent
+datetime expires_at
+datetime revoked_at
+string revoked_reason
+start_device_session(user, ip, ua, ttl_days, device_id, device_name) string
+revoke_device_session(session_id, user_id, reason) bool
+revoke_all_device_sessions_for_user(user_id, reason) int
+touch_device_session(session_id) bool
}
ServerSession <.. DeviceSession : "coexist per user"
```

**Diagram sources**
- [app/auth/sessions.py:10-60](file://app/auth/sessions.py#L10-L60)
- [app/auth/sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [app/auth/sessions.py:199-306](file://app/auth/sessions.py#L199-L306)

**Section sources**
- [app/auth/sessions.py:10-60](file://app/auth/sessions.py#L10-L60)
- [app/auth/sessions.py:120-196](file://app/auth/sessions.py#L120-L196)
- [app/auth/sessions.py:199-306](file://app/auth/sessions.py#L199-L306)

### Token Management and Refresh-Token Replay Protection
- Mobile tokens:
  - Issue access and refresh tokens stored in Redis with TTLs.
  - Rotate refresh tokens atomically; detect replay attempts.
  - On replay detection, revoke device and server sessions and mark session revoked.

```mermaid
flowchart TD
Start(["Refresh Token Used"]) --> LoadRecord["Load refresh record from Redis"]
LoadRecord --> Exists{"Record exists?"}
Exists --> |No| Error["Return refresh_invalid"]
Exists --> |Yes| CheckUsed{"Used key exists?"}
CheckUsed --> |Yes| Revoke["Revoke device and server sessions<br/>Mark session revoked"]
Revoke --> ReplayError["Return refresh_reuse_detected"]
CheckUsed --> |No| Resolve["Resolve record against user/device/server"]
Resolve --> Valid{"Valid?"}
Valid --> |No| Error
Valid --> |Yes| Rotate["Rotate refresh token<br/>Issue new access token"]
Rotate --> Success["Return new tokens"]
```

**Diagram sources**
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [app/auth/mobile_api.py:694-760](file://app/auth/mobile_api.py#L694-L760)

**Section sources**
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [app/auth/mobile_api.py:694-760](file://app/auth/mobile_api.py#L694-L760)

### Client-Side Cleanup and Redirect Handling
- Web clients:
  - Use POST forms with CSRF tokens to call `/logout`.
  - After successful logout, redirect to login page.
  - Ensure any local storage tokens are cleared by the client before or after logout.
- Mobile clients:
  - Send Bearer token with logout request.
  - On success, remove stored access and refresh tokens from secure storage.
  - Handle errors gracefully and prompt re-login if needed.

```mermaid
flowchart TD
Start(["Client Logout"]) --> PostForm["POST /logout with CSRF"]
PostForm --> Response{"Response status"}
Response --> |200| ClearLocal["Clear local tokens and cache"]
ClearLocal --> Redirect["Redirect to login"]
Response --> |4xx/5xx| RetryOrError["Retry or show error"]
Redirect --> End(["Logged out"])
RetryOrError --> End
```

**Diagram sources**
- [templates/base.html:406-411](file://templates/base.html#L406-L411)
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)

**Section sources**
- [templates/base.html:406-411](file://templates/base.html#L406-L411)
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)

## Dependency Analysis
Logout flows depend on:
- Flask-Login for session state (`login_required`, `logout_user`).
- Session utilities for server and device session revocation.
- Audit service for logging session lifecycle events.
- Redis for mobile token storage and revocation marking.
- Templates for CSRF-protected logout forms.

```mermaid
graph TB
Routes["auth/routes.py"] --> Sessions["auth/sessions.py"]
Routes --> Login["Flask-Login"]
Routes --> Audit["Audit Service"]
MobileAPI["auth/mobile_api.py"] --> Sessions
MobileAPI --> Tokens["auth/mobile_tokens.py"]
Tokens --> Redis["Redis"]
Templates["templates/base.html"] --> Routes
```

**Diagram sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [templates/base.html:406-411](file://templates/base.html#L406-L411)

**Section sources**
- [app/auth/routes.py:1378-1408](file://app/auth/routes.py#L1378-L1408)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/sessions.py:62-110](file://app/auth/sessions.py#L62-L110)
- [app/auth/mobile_tokens.py:45-95](file://app/auth/mobile_tokens.py#L45-L95)
- [templates/base.html:406-411](file://templates/base.html#L406-L411)

## Performance Considerations
- Logout operations are lightweight but involve database writes for session revocation and Redis operations for mobile tokens.
- Avoid excessive logging in high-throughput paths; audit logs are already scoped to session events.
- Redis TTLs ensure automatic cleanup of tokens; no manual purge required.
- Sliding expiry for device sessions reduces write frequency by touching only when near expiry.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common logout issues and resolutions:
- GET requests to `/logout` return 405:
  - Ensure clients submit POST forms with CSRF tokens. Legacy GET anchors must be migrated.
- Mobile logout fails with 503:
  - Indicates failure to revoke device session; retry logout or check Redis connectivity.
- Refresh-token reuse detected:
  - Device and server sessions are revoked automatically; prompt user to sign in again.
- Session not fully cleared:
  - Verify client-side token removal and browser session storage cleanup.

**Section sources**
- [BACKLOG.md:3674-3680](file://BACKLOG.md#L3674-L3680)
- [app/auth/mobile_api.py:714-804](file://app/auth/mobile_api.py#L714-L804)
- [app/auth/mobile_api.py:694-760](file://app/auth/mobile_api.py#L694-L760)

## Conclusion
The logout and session termination system ensures robust revocation across server sessions, device sessions, and mobile tokens. Web clients must use POST forms with CSRF tokens, while mobile clients rely on bearer tokens and Redis-backed revocation. Proper client-side cleanup and error handling are essential to prevent re-authentication loops and maintain security. Monitoring and auditing provide visibility into logout events for operational insights.

[No sources needed since this section summarizes without analyzing specific files]