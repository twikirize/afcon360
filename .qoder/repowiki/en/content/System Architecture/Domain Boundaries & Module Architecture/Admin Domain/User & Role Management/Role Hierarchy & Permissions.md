# Role Hierarchy & Permissions

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [helpers.py](file://app/auth/helpers.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [roles_permission.py](file://app/identity/models/roles_permission.py)
- [seed_roles.py](file://app/auth/seed_roles.py)
- [USER_ROLE_MGT.MD](file://Readme's/USER_ROLE_MGT.MD)
- [owner_routes.py](file://app/admin/owner/routes.py)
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
This document explains the platform’s role-based access control system with a focus on:
- The complete global role hierarchy from super_admin down to user, including owner, admin, auditor, compliance_officer, moderator, support, and user.
- The capability-based permission model that provides granular, dot-namespaced permissions across domains.
- Role assignment and revocation through `assign_global_role` and `revoke_global_role`.
- Decorator-based authorization using `@require_role`, `@admin_required`, `@owner_only`, and `@require_permission`.
- Role inheritance behavior and how permissions cascade through roles.
- Common permission checks and custom permission definitions.
- Permission cache invalidation mechanisms and race condition prevention strategies.

## Project Structure
The RBAC implementation spans several modules:
- Role constants, mappings, and runtime assignment/revocation live under `app/auth/roles.py`.
- Stateless helper functions for role and permission checks live under `app/auth/helpers.py`.
- Route-level decorators are defined in `app/auth/decorators.py`.
- Central policy entry point is `app/auth/policy.py`.
- Role-permission data models and helpers are in `app/identity/models/roles_permission.py`.
- Seeding utilities link roles to permissions in `app/auth/seed_roles.py`.
- Owner-only route handling and special-case revocations appear in `app/admin/owner/routes.py`.
- Documentation and role level summaries are in `Readme's/USER_ROLE_MGT.MD`.

```mermaid
graph TB
subgraph "Auth Layer"
A["app/auth/decorators.py"]
B["app/auth/helpers.py"]
C["app/auth/policy.py"]
D["app/auth/roles.py"]
E["app/auth/seed_roles.py"]
end
subgraph "Identity Models"
F["app/identity/models/roles_permission.py"]
end
subgraph "Admin Routes"
G["app/admin/owner/routes.py"]
end
A --> B
A --> C
C --> B
B --> F
D --> F
E --> F
G --> D
```

**Diagram sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)
- [owner_routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [decorators.py:1-975](file://app/auth/decorators.py#L1-L975)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)
- [owner_routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [USER_ROLE_MGT.MD:221-241](file://Readme's/USER_ROLE_MGT.MD#L221-L241)

## Core Components
- Global role constants and default scope are defined centrally.
- Role-to-permission mapping defines which capabilities each role carries.
- Assignment and revocation functions provide idempotent writes with audit logging.
- Helper functions perform stateless checks against loaded relationships or fresh DB queries.
- Policy module exposes a single `can(user, permission, org_id=None)` entry point.
- Decorators enforce route-level authorization and integrate with helpers and policy.

Key responsibilities:
- `app/auth/roles.py`: role constants, role→permission map, assign/revoke APIs, audit logging.
- `app/auth/helpers.py`: role and permission checks, active role context, owner bypass logic.
- `app/auth/policy.py`: centralized `can()` API and convenience wrappers.
- `app/auth/decorators.py`: `@require_role`, `@require_permission`, `@admin_required`, `@owner_only`, etc.
- `app/identity/models/roles_permission.py`: role-permission linking helpers.
- `app/auth/seed_roles.py`: seeding roles, permissions, and links.
- `app/admin/owner/routes.py`: owner-only flows and privileged revocation paths.

**Section sources**
- [roles.py:33-111](file://app/auth/roles.py#L33-L111)
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)
- [owner_routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)

## Architecture Overview
The authorization flow combines role checks and capability checks:
- Decorators call helpers or policy to determine access.
- Helpers check active role context and owner bypass; they query the database for non-owner users.
- Policy centralizes permission resolution and delegates to helpers.
- Roles and permissions are linked via models and seeded at startup.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Flask Route"
participant Decorator as "@require_role / @require_permission"
participant Helpers as "auth.helpers"
participant Policy as "auth.policy.can"
participant DB as "Role/Permission Tables"
Client->>Route : HTTP Request
Route->>Decorator : Apply decorator
Decorator->>Helpers : has_global_role(...) or can(...)
alt Permission check
Helpers->>Policy : can(user, permission, org_id?)
Policy->>Helpers : has_global_permission(...)
Helpers->>DB : Query Role → RolePermission → Permission
DB-->>Helpers : Match or None
Helpers-->>Policy : bool
Policy-->>Decorator : bool
else Role check
Helpers->>DB : Inspect user.roles (or FK columns)
Helpers-->>Decorator : bool
end
Decorator-->>Route : Allow or 403
Route-->>Client : Response
```

**Diagram sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)

## Detailed Component Analysis

### Global Role Hierarchy and Scope Boundaries
- Global roles include: owner, super_admin, admin, auditor, compliance_officer, moderator, support, event_admin, transport_admin, wallet_admin, accommodation_admin, tourism_admin, user.
- Role levels define privilege ordering; lower numeric level means higher privilege.
- Owner satisfies every role and permission check unless an active role context restricts it.
- Auditor and compliance_officer have read-focused scopes; moderators moderate content; support assists users; admins manage regular users; super_admin manages system-wide features; user is the base role.

```mermaid
flowchart TD
Start(["Role Check Entry"]) --> Active{"Active role set?"}
Active --> |Yes| Validate["Validate user still holds active role"]
Validate --> |No| Clear["Clear stale active role"]
Clear --> AllRoles["Check all assigned roles"]
Validate --> |Yes| OwnerActive{"Active role == 'owner'?"}
OwnerActive --> |Yes| Allow["Allow"]
OwnerActive --> |No| Match["Match against requested roles"]
Active --> |No| AllRoles
AllRoles --> OwnerAny{"Any role == 'owner'?"}
OwnerAny --> |Yes| Allow
OwnerAny --> |No| Match
Match --> Result["Return True if match"]
```

**Diagram sources**
- [helpers.py:186-235](file://app/auth/helpers.py#L186-L235)

**Section sources**
- [roles.py:33-111](file://app/auth/roles.py#L33-L111)
- [helpers.py:51-68](file://app/auth/helpers.py#L51-L68)
- [helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [USER_ROLE_MGT.MD:221-241](file://Readme's/USER_ROLE_MGT.MD#L221-L241)

### Capability-Based Permission System
- Permissions are dot-namespaced strings such as `audit.read`, `wallet.manage`, `events.approve`, `content.moderate`.
- Each role maps to a list of permissions.
- The central `can(user, permission, org_id=None)` function enforces fail-closed semantics and owner bypass.
- Org-scoped checks require explicit `org_id`; otherwise only global permissions are evaluated.

```mermaid
classDiagram
class Role {
+id
+name
+scope
+level
}
class Permission {
+id
+name
+description
}
class RolePermission {
+role_id
+permission_id
}
Role "1" --> "*" RolePermission : "links"
Permission "1" --> "*" RolePermission : "linked by"
```

**Diagram sources**
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)

**Section sources**
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)

### Role Assignment and Revocation Mechanisms
- `assign_global_role(user_id, role_name, assigned_by_id=None)` creates a `UserRole` record idempotently and logs the change.
- `revoke_global_role(user_id, role_name, revoked_by_id=None)` removes the role, guards against stripping the last remaining owner, and uses authorized deletion flags for hard deletes.
- Both operations log to dual audit trails: DataChangeLog and canonical AuditLog.

```mermaid
flowchart TD
AssignStart(["Assign Global Role"]) --> Resolve["Resolve Role by name/scope"]
Resolve --> Exists{"Existing UserRole?"}
Exists --> |Yes| ReturnExisting["Return existing UserRole"]
Exists --> |No| BeginTx["Begin transaction"]
BeginTx --> Create["Create UserRole"]
Create --> Log["Log role change (DataChangeLog + AuditLog)"]
Log --> ReturnNew["Return new UserRole"]
RevokeStart(["Revoke Global Role"]) --> ResolveR["Resolve Role by name/scope"]
ResolveR --> LastOwner{"Revoking last owner?"}
LastOwner --> |Yes| RaiseError["Raise ValueError"]
LastOwner --> |No| FindUR["Find UserRole"]
FindUR --> Found{"Found?"}
Found --> |No| ReturnFalse["Return False"]
Found --> |Yes| BeginTxR["Begin transaction"]
BeginTxR --> AuthDel["Authorize deletion flag"]
AuthDel --> Delete["Delete UserRole"]
Delete --> LogR["Log role change"]
LogR --> ReturnTrue["Return True"]
```

**Diagram sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)

**Section sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [owner_routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)

### Decorator-Based Authorization System
- `@require_role(*roles)` aborts 403 if the user lacks any of the named global roles; owner satisfies every check implicitly. It also supports dynamic transport permission fallback for specific cases.
- `@require_permission(permission, org_scoped=False)` aborts 403 if the user lacks the capability; integrates with `can()`.
- `@admin_required` requires admin-level roles (admin, super_admin, owner).
- `@owner_only` restricts to platform owner.
- Additional decorators include `@require_org_role`, `@require_audit_access`, `@require_moderator_role`, and others.

```mermaid
sequenceDiagram
participant View as "View Function"
participant ReqRole as "@require_role"
participant ReqPerm as "@require_permission"
participant Helpers as "auth.helpers"
participant Policy as "auth.policy"
View->>ReqRole : Decorated call
ReqRole->>Helpers : has_global_role(user, *roles)
alt Not allowed
ReqRole-->>View : 403
else Allowed
View->>ReqPerm : Optional permission check
ReqPerm->>Policy : can(user, permission, org_id?)
Policy->>Helpers : has_global_permission(...)
Helpers-->>Policy : bool
Policy-->>ReqPerm : bool
alt Not allowed
ReqPerm-->>View : 403
else Allowed
ReqPerm-->>View : Proceed
end
end
```

**Diagram sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:186-330](file://app/auth/helpers.py#L186-L330)

**Section sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [decorators.py:338-391](file://app/auth/decorators.py#L338-L391)
- [decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [decorators.py:438-511](file://app/auth/decorators.py#L438-L511)

### Role Inheritance and Permission Cascading
- There is no automatic inheritance of permissions by role level; instead, each role explicitly lists its permissions.
- Owner bypass ensures the owner role satisfies every check unless an active role context restricts it.
- Highest role selection respects active role context when present; otherwise, it selects the highest privilege role from the hierarchy.

```mermaid
flowchart TD
CheckEntry(["Permission Check"]) --> OwnerBypass{"User is owner?"}
OwnerBypass --> |Yes| AllowAll["Allow (unless active role context restricts)"]
OwnerBypass --> |No| ResolvePerms["Resolve role IDs (respect active role)"]
ResolvePerms --> QueryDB["Query RolePermission → Permission"]
QueryDB --> Match{"Permission found?"}
Match --> |Yes| Allow["Allow"]
Match --> |No| Deny["Deny"]
```

**Diagram sources**
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [helpers.py:238-256](file://app/auth/helpers.py#L238-L256)

**Section sources**
- [helpers.py:238-256](file://app/auth/helpers.py#L238-L256)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles.py:76-111](file://app/auth/roles.py#L76-L111)

### Common Permission Checks and Custom Definitions
- Use `@require_permission("domain.action")` to gate routes by capability.
- Use `@require_role("role_a", "role_b")` to gate routes by role membership.
- Use `@admin_required` and `@owner_only` for common administrative boundaries.
- Define new permissions via seed scripts and link them to roles using `assign_permission_to_role`.

Examples of usage patterns:
- Gate a route with `@require_permission("wallet.manage")`.
- Gate a route with `@require_role("super_admin", "admin")`.
- Gate sensitive configuration with `@owner_only`.

**Section sources**
- [decorators.py:394-435](file://app/auth/decorators.py#L394-L435)
- [decorators.py:438-511](file://app/auth/decorators.py#L438-L511)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)

### Permission Cache Invalidation and Race Condition Prevention
- Permission checks for non-owner users always query the database directly to avoid stale ORM objects.
- Owner bypass short-circuits without DB queries; active role context is validated and cleared if stale.
- Assignment and revocation use transactions and authorized deletion flags to ensure consistent state changes.
- Dual audit logging ensures traceability even if one writer fails.

```mermaid
flowchart TD
ReadPath(["Read Path"]) --> OwnerCheck{"Owner?"}
OwnerCheck --> |Yes| FastAllow["Fast allow (no DB)"]
OwnerCheck --> |No| DBQuery["DB query for permissions"]
DBQuery --> Result["Return result"]
WritePath(["Write Path"]) --> Tx["Begin transaction"]
Tx --> Mutate["Mutate UserRole/OrgUserRole"]
Mutate --> Audit["Audit write (DataChangeLog + AuditLog)"]
Audit --> Commit["Commit"]
Commit --> Invalidate["Stale caches cleared by design (DB-driven reads)"]
```

**Diagram sources**
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles.py:196-271](file://app/auth/roles.py#L196-L271)

**Section sources**
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles.py:196-271](file://app/auth/roles.py#L196-L271)

## Dependency Analysis
- Decorators depend on helpers and policy for checks.
- Helpers depend on identity models for role-permission resolution.
- Roles module depends on identity models and audit services for mutation and logging.
- Seed script depends on models to create roles, permissions, and links.

```mermaid
graph LR
Decorators["app/auth/decorators.py"] --> Helpers["app/auth/helpers.py"]
Decorators --> Policy["app/auth/policy.py"]
Policy --> Helpers
Helpers --> Models["app/identity/models/roles_permission.py"]
Roles["app/auth/roles.py"] --> Models
Seed["app/auth/seed_roles.py"] --> Models
```

**Diagram sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)

**Section sources**
- [decorators.py:256-511](file://app/auth/decorators.py#L256-L511)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles_permission.py:120-167](file://app/identity/models/roles_permission.py#L120-L167)
- [seed_roles.py:432-467](file://app/auth/seed_roles.py#L432-L467)

## Performance Considerations
- Non-owner permission checks always hit the database to guarantee correctness; this avoids stale state but introduces DB latency.
- Owner bypass avoids DB queries for the highest-privilege role.
- Active role context reduces the effective role set checked, potentially lowering query complexity.
- Assignment and revocation use transactions and minimal logging overhead; audit failures do not break mutations.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If a role is missing, run the seed command to populate roles and permissions.
- If revoking the owner role fails, ensure there is more than one owner.
- If permission checks fail unexpectedly, verify the role-permission links exist and the active role context is correct.
- For audit discrepancies, check both DataChangeLog and canonical AuditLog entries.

**Section sources**
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)
- [roles.py:241-271](file://app/auth/roles.py#L241-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

## Conclusion
The platform’s RBAC system combines explicit role definitions, capability-based permissions, and robust decorators to enforce fine-grained access control. Owner bypass simplifies high-privilege checks while active role context enables scoped operations. Assignment and revocation are safe, auditable, and guarded against dangerous edge cases like removing the last owner. Permission checks are DB-driven for non-owner users to prevent stale state, and the architecture supports clear extension points for new roles and permissions.

[No sources needed since this section summarizes without analyzing specific files]