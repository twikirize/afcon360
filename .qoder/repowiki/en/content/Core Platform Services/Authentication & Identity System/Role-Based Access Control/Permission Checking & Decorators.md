# Permission Checking & Decorators

<cite>
**Referenced Files in This Document**
- [app/auth/decorators.py](file://app/auth/decorators.py)
- [app/auth/helpers.py](file://app/auth/helpers.py)
- [app/auth/policy.py](file://app/auth/policy.py)
- [app/admin/decorators.py](file://app/admin/decorators.py)
- [app/transport/decorator.py](file://app/transport/decorator.py)
- [tests/test_auth_require_role.py](file://tests/test_auth_require_role.py)
- [tests/test_transport_admin_permission_authority.py](file://tests/test_transport_admin_permission_authority.py)
- [tests/test_bl23_transport_permission_guards.py](file://tests/test_bl23_transport_permission_guards.py)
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
This document explains the decorator-based authorization system used to protect Flask routes and API endpoints. It covers:
- Role-based checks via @require_role and related helpers
- Organization-scoped role checks via @require_org_role
- Fine-grained permission checks via @require_permission and the central policy engine
- Dynamic transport permissions via @transport_permission_required
- Session-aware context switching for multi-role users
- Integration with Flask-Login, session state, and cross-platform access control patterns
- Examples of usage, custom logic, and handling unauthorized access

The goal is to help developers understand how runtime authorization works, how roles and permissions are evaluated, and how to extend or customize the system safely.

## Project Structure
Authorization-related code is primarily located under app/auth, with additional decorators in app/admin and app/transport. The core policy engine lives in app/auth/policy.py, while helper functions for role and permission evaluation live in app/auth/helpers.py. Tests validate behavior across scenarios such as anonymous access, ordinary user denial, and authorized grant holders.

```mermaid
graph TB
subgraph "Auth Core"
DEC["app/auth/decorators.py"]
POL["app/auth/policy.py"]
HEL["app/auth/helpers.py"]
end
subgraph "Admin Module"
ADM_DEC["app/admin/decorators.py"]
end
subgraph "Transport Module"
TRP_DEC["app/transport/decorator.py"]
end
subgraph "Tests"
T1["tests/test_auth_require_role.py"]
T2["tests/test_transport_admin_permission_authority.py"]
T3["tests/test_bl23_transport_permission_guards.py"]
end
DEC --> POL
DEC --> HEL
ADM_DEC --> DEC
TRP_DEC --> HEL
T1 --> DEC
T2 --> POL
T3 --> DEC
```

**Diagram sources**
- [app/auth/decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [app/auth/policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [app/auth/helpers.py:1-250](file://app/auth/helpers.py#L1-L250)
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)
- [app/transport/decorator.py:1-134](file://app/transport/decorator.py#L1-L134)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)
- [tests/test_transport_admin_permission_authority.py:318-357](file://tests/test_transport_admin_permission_authority.py#L318-L357)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

**Section sources**
- [app/auth/decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [app/auth/policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [app/auth/helpers.py:1-250](file://app/auth/helpers.py#L1-L250)
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)
- [app/transport/decorator.py:1-134](file://app/transport/decorator.py#L1-L134)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)
- [tests/test_transport_admin_permission_authority.py:318-357](file://tests/test_transport_admin_permission_authority.py#L318-L357)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

## Core Components
- @require_role(*roles): Enforces global role membership; includes fallback to dynamic transport permissions when traditional role check fails. Owner and super admin bypass normal checks.
- @require_org_role(*roles): Enforces organization-scoped role membership using org_id from route parameters. Platform owners bypass this check.
- @require_permission(permission, org_scoped=False): Delegates to the central policy engine can(user, permission, org_id=...) for fine-grained capability checks.
- @admin_required, @owner_only, @require_wallet_access, @require_audit_access: Convenience decorators that combine role and permission checks for common administrative and feature-gated flows.
- @transport_permission_required(*permissions, role_filter=None): Checks dynamic per-user transport permissions granted by owner/super admin, with optional role filtering.
- Policy engine (can): Central entry point for permission checks; enforces owner bypass, fail-closed semantics, and explicit org scoping.
- Helpers (has_global_role, has_org_role, highest_role, etc.): Stateless utilities that inspect loaded relationships and respect active global role context stored in session.

Key behaviors:
- Session-based current user resolution via Flask-Login or g.current_user.
- Owner bypass enforced centrally in helpers and policy.
- Active global role context respected where applicable.
- Denial paths log access denied events and flash messages before aborting 403 or redirecting to login.

**Section sources**
- [app/auth/decorators.py:256-335](file://app/auth/decorators.py#L256-L335)
- [app/auth/decorators.py:338-391](file://app/auth/decorators.py#L338-L391)
- [app/auth/decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [app/auth/decorators.py:438-511](file://app/auth/decorators.py#L438-L511)
- [app/auth/decorators.py:514-544](file://app/auth/decorators.py#L514-L544)
- [app/auth/decorators.py:547-588](file://app/auth/decorators.py#L547-L588)
- [app/auth/decorators.py:809-952](file://app/auth/decorators.py#L809-L952)
- [app/auth/policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [app/auth/helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [app/auth/helpers.py:448-475](file://app/auth/helpers.py#L448-L475)

## Architecture Overview
The authorization flow integrates decorators, helpers, and the policy engine to enforce role and permission checks at request time.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask Route"
participant Dec as "Decorator Wrapper"
participant Helper as "auth.helpers"
participant Policy as "auth.policy.can"
participant DB as "Database"
Client->>Flask : HTTP Request
Flask->>Dec : Invoke decorated view
Dec->>Dec : Resolve current user (Flask-Login/g)
alt Global role check (@require_role)
Dec->>Helper : has_global_role(user, *roles)
Helper-->>Dec : True/False
opt Fallback to dynamic transport perms
Dec->>DB : TransportPermission.get_active_by_user()
DB-->>Dec : Grants list
end
else Org role check (@require_org_role)
Dec->>Helper : has_org_role(user, org_id, *roles)
Helper-->>Dec : True/False
else Permission check (@require_permission)
Dec->>Policy : can(user, permission, org_id=?)
Policy->>Helper : has_global_permission / has_org_permission
Helper->>DB : Query role_permissions / org memberships
DB-->>Helper : Results
Helper-->>Policy : True/False
Policy-->>Dec : True/False
end
Dec-->>Flask : Allow or Abort(403)/Redirect
Flask-->>Client : Response
```

**Diagram sources**
- [app/auth/decorators.py:256-335](file://app/auth/decorators.py#L256-L335)
- [app/auth/decorators.py:338-391](file://app/auth/decorators.py#L338-L391)
- [app/auth/decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [app/auth/policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [app/auth/helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [app/auth/helpers.py:448-475](file://app/auth/helpers.py#L448-L475)

## Detailed Component Analysis

### @require_role
Enforces that the current user holds any of the specified global roles. If the traditional role check fails, it falls back to checking dynamic transport permissions. Owner and super admin bypass normal checks.

```mermaid
flowchart TD
Start(["@require_role wrapper"]) --> GetUser["Resolve current user"]
GetUser --> HasUser{"User present?"}
HasUser --> |No| Redirect["Flash + redirect to login"]
HasUser --> |Yes| MergeUser["Merge user into session"]
MergeUser --> CheckRole["has_global_role(user, *roles)"]
CheckRole --> RoleOK{"Role OK?"}
RoleOK --> |Yes| Allow["Allow route execution"]
RoleOK --> |No| BypassCheck{"Owner/Super Admin?"}
BypassCheck --> |Yes| Allow
BypassCheck --> |No| DynPerms["TransportPermission.get_active_by_user(user.id)"]
DynPerms --> HasDyn{"Any dynamic perms?"}
HasDyn --> |No| Deny["Log denied + Flash + Abort 403"]
HasDyn --> |Yes| LogFallback["Log fallback + Allow"]
```

**Diagram sources**
- [app/auth/decorators.py:256-335](file://app/auth/decorators.py#L256-L335)

**Section sources**
- [app/auth/decorators.py:256-335](file://app/auth/decorators.py#L256-L335)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)

### @require_org_role
Enforces organization-scoped role membership. Requires org_id from route parameters; platform owners bypass this check.

```mermaid
flowchart TD
StartOrg(["@require_org_role wrapper"]) --> GetUserOrg["Resolve current user"]
GetUserOrg --> HasUserOrg{"User present?"}
HasUserOrg --> |No| RedirectOrg["Flash + redirect to login"]
HasUserOrg --> |Yes| GetOrgId["Extract org_id from kwargs"]
GetOrgId --> OrgIdPresent{"org_id present?"}
OrgIdPresent --> |No| Abort500["Abort 500 (misuse)"]
OrgIdPresent --> |Yes| MergeUserOrg["Merge user into session"]
MergeUserOrg --> CheckOrgRole["has_org_role(user, org_id, *roles)"]
CheckOrgRole --> OrgRoleOK{"Org role OK?"}
OrgRoleOK --> |Yes| AllowOrg["Allow route execution"]
OrgRoleOK --> |No| DenyOrg["Log denied + Flash + Abort 403"]
```

**Diagram sources**
- [app/auth/decorators.py:338-391](file://app/auth/decorators.py#L338-L391)
- [app/auth/helpers.py:448-475](file://app/auth/helpers.py#L448-L475)

**Section sources**
- [app/auth/decorators.py:338-391](file://app/auth/decorators.py#L338-L391)
- [app/auth/helpers.py:448-475](file://app/auth/helpers.py#L448-L475)

### @require_permission
Delegates to the central policy engine can(user, permission, org_id=...). Supports org-scoped checks when org_scoped=True.

```mermaid
sequenceDiagram
participant View as "View Function"
participant ReqPerm as "@require_permission"
participant Policy as "policy.can"
participant Helpers as "helpers.has_*_permission"
participant DB as "Database"
View->>ReqPerm : Call decorated function
ReqPerm->>Policy : can(user, permission, org_id=?)
Policy->>Helpers : has_global_permission or has_org_permission
Helpers->>DB : Query role_permissions / org memberships
DB-->>Helpers : Results
Helpers-->>Policy : True/False
Policy-->>ReqPerm : True/False
alt Denied
ReqPerm->>ReqPerm : Log denied + Flash + Abort 403
else Allowed
ReqPerm-->>View : Continue execution
end
```

**Diagram sources**
- [app/auth/decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [app/auth/policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [app/auth/helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [app/auth/helpers.py:448-475](file://app/auth/helpers.py#L448-L475)

**Section sources**
- [app/auth/decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [app/auth/policy.py:52-90](file://app/auth/policy.py#L52-L90)

### @transport_permission_required
Checks dynamic per-user transport permissions granted by owner/super admin. Supports role filtering and OR logic across grants.

```mermaid
flowchart TD
StartTP(["@transport_permission_required wrapper"]) --> GetUserTP["Resolve current user"]
GetUserTP --> HasUserTP{"User present?"}
HasUserTP --> |No| RedirectTP["Flash + redirect to login"]
HasUserTP --> |Yes| BypassTP{"Owner/Super Admin?"}
BypassTP --> |Yes| AllowTP["Allow route execution"]
BypassTP --> |No| FetchGrants["TransportPermission.get_active_by_user(user.id)"]
FetchGrants --> HasGrants{"Any grants?"}
HasGrants --> |No| DenyTP["Log denied + Flash + Abort 403"]
HasGrants --> |Yes| FilterOrAll{"role_filter set?"}
FilterOrAll --> |Yes| MatchRole["Match grants by role_filter"]
MatchRole --> CheckPerms["Map requested names to grant flags"]
CheckPerms --> PermsOK{"Any requested perm matched?"}
PermsOK --> |No| DenyTP
PermsOK --> |Yes| AllowTP
FilterOrAll --> |No| CheckAll["Check across all grants (OR logic)"]
CheckAll --> PermsOK
```

**Diagram sources**
- [app/auth/decorators.py:809-952](file://app/auth/decorators.py#L809-L952)

**Section sources**
- [app/auth/decorators.py:809-952](file://app/auth/decorators.py#L809-L952)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

### Admin emergency access decorators
Provide emergency access pathways that bypass normal role checks while maintaining audit trails.

```mermaid
classDiagram
class RequireEmergencyAccessOrRole {
+decorator(f)
+requires_normal_roles_or_emergency()
}
class EmergencyAccessRequired {
+decorator(f)
+requires_emergency_only()
}
class OwnerOrEmergencyAccessRequired {
+decorator(f)
+requires_owner_or_full_emergency()
}
RequireEmergencyAccessOrRole --> "uses" EmergencyAccess
EmergencyAccessRequired --> "uses" EmergencyAccess
OwnerOrEmergencyAccessRequired --> "uses" EmergencyAccess
```

**Diagram sources**
- [app/admin/decorators.py:14-82](file://app/admin/decorators.py#L14-L82)
- [app/admin/decorators.py:85-117](file://app/admin/decorators.py#L85-L117)
- [app/admin/decorators.py:120-159](file://app/admin/decorators.py#L120-L159)

**Section sources**
- [app/admin/decorators.py:14-82](file://app/admin/decorators.py#L14-L82)
- [app/admin/decorators.py:85-117](file://app/admin/decorators.py#L85-L117)
- [app/admin/decorators.py:120-159](file://app/admin/decorators.py#L120-L159)

### Transport module decorators
Module enablement and role checks specific to the transport module.

```mermaid
flowchart TD
StartTM(["@module_enabled_required"]) --> ReadFlags["Read MODULE_FLAGS config"]
ReadFlags --> Enabled{"Module enabled?"}
Enabled --> |No| AuthCheck{"Authenticated?"}
AuthCheck --> |Yes| AdminCheck{"Has admin role?"}
AdminCheck --> |Yes| RedirectAdmin["Redirect to admin dashboard"]
AdminCheck --> |No| RedirectIndex["Redirect to index"]
AuthCheck --> |No| Abort404["Abort 404"]
Enabled --> |Yes| AllowTM["Allow route execution"]
```

**Diagram sources**
- [app/transport/decorator.py:12-44](file://app/transport/decorator.py#L12-L44)

**Section sources**
- [app/transport/decorator.py:12-44](file://app/transport/decorator.py#L12-L44)

## Dependency Analysis
Decorators depend on helpers and policy for role and permission evaluation. Tests validate behavior across anonymous, ordinary, and authorized scenarios.

```mermaid
graph LR
DEC["app/auth/decorators.py"] --> HEL["app/auth/helpers.py"]
DEC --> POL["app/auth/policy.py"]
ADM_DEC["app/admin/decorators.py"] --> DEC
TRP_DEC["app/transport/decorator.py"] --> HEL
T1["tests/test_auth_require_role.py"] --> DEC
T2["tests/test_transport_admin_permission_authority.py"] --> POL
T3["tests/test_bl23_transport_permission_guards.py"] --> DEC
```

**Diagram sources**
- [app/auth/decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [app/auth/helpers.py:1-250](file://app/auth/helpers.py#L1-L250)
- [app/auth/policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)
- [app/transport/decorator.py:1-134](file://app/transport/decorator.py#L1-L134)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)
- [tests/test_transport_admin_permission_authority.py:318-357](file://tests/test_transport_admin_permission_authority.py#L318-L357)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

**Section sources**
- [app/auth/decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [app/auth/helpers.py:1-250](file://app/auth/helpers.py#L1-L250)
- [app/auth/policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [app/admin/decorators.py:1-159](file://app/admin/decorators.py#L1-L159)
- [app/transport/decorator.py:1-134](file://app/transport/decorator.py#L1-L134)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)
- [tests/test_transport_admin_permission_authority.py:318-357](file://tests/test_transport_admin_permission_authority.py#L318-L357)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

## Performance Considerations
- Prefer loading relationships eagerly where possible to avoid detached instance errors during role checks.
- Use merge(user, load=False) to attach objects to the session without reloading, reducing overhead.
- Permission checks always query the database to ensure security-critical accuracy; avoid caching unless explicitly invalidated on revocation.
- Owner bypass is checked once in the policy layer to minimize repeated evaluations.
- For high-throughput endpoints, consider precomputing role sets or using service-layer caches with strict invalidation policies.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Anonymous access redirected to login: Ensure @login_required is stacked above authorization decorators.
- Detached instance errors: Merge user into session before accessing relationships; use fresh user retrieval for sensitive operations.
- Stale active role context: Clear stale session keys when the selected role is no longer held by the user.
- Unauthorized access responses: Review logs for access_denied reasons; verify required roles/permissions exist and are assigned correctly.
- Transport permission denials: Confirm dynamic grants exist for the user and match requested permission names; check role_filter if used.

**Section sources**
- [app/auth/decorators.py:234-254](file://app/auth/decorators.py#L234-L254)
- [app/auth/helpers.py:174-184](file://app/auth/helpers.py#L174-L184)
- [tests/test_auth_require_role.py:1-27](file://tests/test_auth_require_role.py#L1-L27)
- [tests/test_bl23_transport_permission_guards.py:1-83](file://tests/test_bl23_transport_permission_guards.py#L1-L83)

## Conclusion
The decorator-based authorization system provides a robust, layered approach to protecting routes and APIs:
- Role-based checks via @require_role and @require_org_role
- Fine-grained capabilities via @require_permission backed by a central policy engine
- Dynamic transport permissions via @transport_permission_required
- Session-aware context switching for multi-role users
- Comprehensive logging and clear denial paths

Adhering to stacking order, leveraging helpers and policy, and validating through tests ensures secure and maintainable access control across the application.

[No sources needed since this section summarizes without analyzing specific files]