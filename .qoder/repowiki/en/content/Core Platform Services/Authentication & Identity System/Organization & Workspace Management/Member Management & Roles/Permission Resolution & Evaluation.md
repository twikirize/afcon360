# Permission Resolution & Evaluation

<cite>
**Referenced Files in This Document**
- [organisation_member.py](file://app/identity/models/organisation_member.py)
- [context.py](file://app/auth/context.py)
- [helpers.py](file://app/auth/helpers.py)
- [organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [ownership.py](file://app/auth/ownership.py)
- [decorators.py](file://app/auth/decorators.py)
- [__init__.py](file://app/__init__.py)
- [test_org_permission_read_path.py](file://tests/test_org_permission_read_path.py)
- [test_org_creation_rbac_4b1.py](file://tests/test_org_creation_rbac_4b1.py)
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
This document explains how the application resolves and evaluates permissions for an organization context, with a focus on:
- The `effective_permissions` property and its resolution order.
- How role-based permissions, direct grants, and direct denies interact.
- Why the `org_owner` role receives all `org.*` permissions unconditionally.
- The `has_permission` method and its usage across helpers, services, and decorators.
- Caching behavior and cache invalidation.
- Performance characteristics and best practices for permission design.
- The relationship between global `Permission` models and org-specific role permissions.

## Project Structure
The permission system spans several modules:
- Identity membership and role-permission models define the canonical data model.
- Auth context resolves effective permissions per request context.
- Helpers provide legacy-style predicate functions that mirror the same semantics.
- Organization permission service exposes higher-level capability checks.
- Ownership utilities enforce single-owner semantics.
- Decorators gate routes by required roles or permissions.
- Tests validate the exact precedence rules.

```mermaid
graph TB
A["OrganisationMember<br/>effective_permissions"] --> B["OrgUserRole → OrgRole → OrgRolePermission → Permission"]
A --> C["OrgMemberPermission<br/>direct grant/deny"]
D["auth.context.resolve_effective_permissions"] --> A
E["auth.helpers.has_org_permission"] --> A
F["identity.services.organization_permissions.OrganizationPermissionService"] --> A
G["auth.decorators.require_org_role"] --> D
H["auth.ownership.get_org_owner"] --> B
```

**Diagram sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [organization_permissions.py:15-71](file://app/identity/services/organization_permissions.py#L15-L71)
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [ownership.py:20-70](file://app/auth/ownership.py#L20-L70)

**Section sources**
- [organisation_member.py:1-334](file://app/identity/models/organisation_member.py#L1-L334)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [organization_permissions.py:1-388](file://app/identity/services/organization_permissions.py#L1-L388)
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [ownership.py:1-90](file://app/auth/ownership.py#L1-L90)

## Core Components
- `OrganisationMember.effective_permissions`: Computes the final set of permission names for a member within an organization. It combines role-based permissions, applies direct grants and denies, and then grants all `org.*` permissions to any member holding the `org_owner` role.
- `OrganisationMember.has_permission`: Simple lookup against `effective_permissions`.
- `auth.context.resolve_effective_permissions`: Resolves permissions for the active context at request time, delegating to `OrganisationMember.effective_permissions` for organization contexts.
- `auth.helpers.has_org_permission`: Legacy-style helper that mirrors the same precedence: direct deny/grant first, then role-based via `org_role_permissions`.
- `OrganizationPermissionService`: Higher-level API used by business logic to check capabilities such as module access and role-based operations.
- `auth.decorators.require_org_role`: Route decorator enforcing required org-scoped roles.
- `auth.ownership.get_org_owner`: Utility to locate the current owner assignment for an organization.

Key responsibilities:
- Data model: `OrganisationMember`, `OrgUserRole`, `OrgRole`, `OrgRolePermission`, `OrgMemberPermission`.
- Global permissions live in the `Permission` table; org roles reference them through `OrgRolePermission`.
- Direct overrides are stored per member in `OrgMemberPermission`.

**Section sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)
- [organisation_member.py:170-333](file://app/identity/models/organisation_member.py#L170-L333)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [organization_permissions.py:15-71](file://app/identity/services/organization_permissions.py#L15-L71)
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [ownership.py:20-70](file://app/auth/ownership.py#L20-L70)

## Architecture Overview
At runtime, permission evaluation flows from the request context into the identity model layer:

```mermaid
sequenceDiagram
participant Client as "Client"
participant Context as "auth.context.resolve_effective_permissions"
participant Member as "OrganisationMember"
participant Roles as "OrgRole / OrgRolePermission"
participant Direct as "OrgMemberPermission"
participant Perm as "Permission"
Client->>Context : Request with active context
Context->>Context : Determine context type (ORGANISATION)
Context->>Member : Load OrganisationMember(user_id, organisation_id)
alt Has membership
Context->>Member : Access effective_permissions
Member->>Roles : Collect role-based permission names
Member->>Direct : Collect direct grants/denies
Member->>Perm : Resolve permission IDs to names
Member->>Member : Apply direct overrides
Member->>Member : If org_owner present, add all org.* permissions
Member-->>Context : Set of permission names
Context-->>Client : Effective permissions for authorization
else No membership
Context-->>Client : Empty set
end
```

**Diagram sources**
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)

## Detailed Component Analysis

### Effective Permissions Resolution Order
`OrganisationMember.effective_permissions` implements a deterministic precedence:
1. Role-based permissions: union of all `OrgRole.permission_names` for the member’s `OrgUserRole` assignments.
2. Direct grants: `OrgMemberPermission.granted = True` adds the permission name.
3. Direct denies: `OrgMemberPermission.granted = False` removes the permission name even if granted by a role.
4. Owner override: Any member with the `org_owner` role receives every permission whose name starts with `org.`.

```mermaid
flowchart TD
Start(["Start effective_permissions"]) --> RolePerms["Collect role-based permission names"]
RolePerms --> DirectCheck{"Any direct grants/denies?"}
DirectCheck --> |Yes| ResolveNames["Resolve permission IDs to names"]
ResolveNames --> ApplyDirect["Apply grants and denies"]
ApplyDirect --> OwnerCheck{"Has org_owner role?"}
DirectCheck --> |No| OwnerCheck
OwnerCheck --> |Yes| AddAllOrg["Add all org.* permissions"]
OwnerCheck --> |No| ReturnSet["Return computed set"]
AddAllOrg --> ReturnSet
ReturnSet --> End(["End"])
```

**Diagram sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)

Practical implications:
- Direct denies win over role grants for the same permission.
- Direct grants can add permissions not covered by roles.
- `org_owner` is a super-role for the `org.*` namespace; it cannot be overridden by direct denies for `org.*` because the owner step runs last and adds all `org.*` names.

**Section sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)
- [test_org_permission_read_path.py:253-316](file://tests/test_org_permission_read_path.py#L253-L316)

### has_permission Method Usage
`has_permission(permission_name)` returns whether the permission name is present in `effective_permissions`. It is used by:
- `OrganizationPermissionService.has_permission`, which delegates to `membership.has_permission` when available.
- `auth.context.resolve_effective_permissions`, which reads `effective_permissions` directly for organization contexts.
- `auth.helpers.has_org_permission`, which uses a separate but semantically equivalent path that checks direct overrides first and then role-based permissions.

```mermaid
classDiagram
class OrganisationMember {
+effective_permissions() set~str~
+has_permission(permission_name) bool
+invalidate_permission_cache() void
}
class OrganizationPermissionService {
+has_permission(user, organization, permission) bool
+get_user_permissions(user, organization) set~str~
}
class ContextResolver {
+resolve_effective_permissions(user, context) set~str~
}
class Helpers {
+has_org_permission(user, org_id, permission_name) bool
}
OrganizationPermissionService --> OrganisationMember : "delegates"
ContextResolver --> OrganisationMember : "reads effective_permissions"
Helpers --> OrganisationMember : "mirrors semantics"
```

**Diagram sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)
- [organization_permissions.py:15-71](file://app/identity/services/organization_permissions.py#L15-L71)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)

**Section sources**
- [organisation_member.py:136-147](file://app/identity/models/organisation_member.py#L136-L147)
- [organization_permissions.py:15-71](file://app/identity/services/organization_permissions.py#L15-L71)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)

### org_owner Unconditional Access to org.* Permissions
If any `OrgUserRole` for the member references a role named `org_owner`, the resolver adds every permission whose name begins with `org.`. This ensures owners have full control over organization-scoped capabilities regardless of explicit role-to-permission mappings.

```mermaid
flowchart TD
CheckOwner["Does member have org_owner role?"] --> |Yes| AddOrgPerms["Add all Permission.name starting with 'org.'"]
CheckOwner --> |No| Skip["Skip owner override"]
AddOrgPerms --> Merge["Merge into effective set"]
Skip --> Merge
```

**Diagram sources**
- [organisation_member.py:126-133](file://app/identity/models/organisation_member.py#L126-L133)

**Section sources**
- [organisation_member.py:126-133](file://app/identity/models/organisation_member.py#L126-L133)
- [test_org_creation_rbac_4b1.py:599-612](file://tests/test_org_creation_rbac_4b1.py#L599-L612)

### Relationship Between Global Permission Models and Org-Specific Role Permissions
- Global permissions are defined in the `Permission` table.
- Org-specific roles are defined in `org_roles` and link to global permissions via `org_role_permissions`.
- `OrgRole.permission_names` queries `Permission` through `OrgRolePermission` to return the names granted to that role.
- Direct overrides are stored in `org_member_permissions` and apply per member.

```mermaid
erDiagram
PERMISSIONS {
bigint id PK
string name UK
}
ORG_ROLES {
bigint id PK
string name
bigint organisation_id FK
string template_name
}
ORG_ROLE_PERMISSIONS {
bigint org_role_id FK
bigint permission_id FK
}
ORGANISATION_MEMBERS {
bigint id PK
bigint user_id FK
bigint organisation_id FK
}
ORG_USER_ROLES {
bigint organisation_member_id FK
bigint role_id FK
}
ORG_MEMBER_PERMISSIONS {
bigint member_id FK
bigint permission_id FK
boolean granted
}
ORG_ROLES ||--o{ ORG_ROLE_PERMISSIONS : "grants"
PERMISSIONS ||--o{ ORG_ROLE_PERMISSIONS : "target"
ORGANISATION_MEMBERS ||--o{ ORG_USER_ROLES : "assigned"
ORG_ROLES ||--o{ ORG_USER_ROLES : "referenced"
ORGANISATION_MEMBERS ||--o{ ORG_MEMBER_PERMISSIONS : "direct overrides"
PERMISSIONS ||--o{ ORG_MEMBER_PERMISSIONS : "target"
```

**Diagram sources**
- [organisation_member.py:170-333](file://app/identity/models/organisation_member.py#L170-L333)

**Section sources**
- [organisation_member.py:204-256](file://app/identity/models/organisation_member.py#L204-L256)
- [organisation_member.py:269-333](file://app/identity/models/organisation_member.py#L269-L333)

### Practical Examples of Permission Checking
- Direct grant example: A member without a role gets a specific permission via `OrgMemberPermission.granted = True`.
- Direct deny example: An admin role grants a permission, but a direct deny removes it for that member.
- No membership: Non-members receive no permissions.
- Owner effective permissions: After creation, the owner’s `effective_permissions` include expected `org.*` permissions.

These behaviors are validated by tests that assert:
- Direct grants enable permissions not present in the role.
- Direct denies remove permissions granted by roles.
- Non-members get no permissions.
- Owner effective permissions reflect persisted permissions.

**Section sources**
- [test_org_permission_read_path.py:253-316](file://tests/test_org_permission_read_path.py#L253-L316)
- [test_org_permission_read_path.py:323-330](file://tests/test_org_permission_read_path.py#L323-L330)
- [test_org_creation_rbac_4b1.py:599-612](file://tests/test_org_creation_rbac_4b1.py#L599-L612)

### Caching Mechanisms and Cache Invalidation
- `effective_permissions` is decorated with `cached_property`, so the result is cached on the instance after first computation.
- `invalidate_permission_cache()` clears the cached value by removing the attribute from the instance dictionary. Call this whenever `OrgUserRole` or `OrgMemberPermission` changes for the member.
- `auth.context.resolve_effectffective_permissions` does not cache results in the session; it recomputes per request using the member’s cached property.

Best practice:
- Always call `invalidate_permission_cache()` after mutating role assignments or direct permissions.
- Avoid repeatedly constructing new `OrganisationMember` instances in tight loops; reuse objects where possible to benefit from caching.

**Section sources**
- [organisation_member.py:86-147](file://app/identity/models/organisation_member.py#L86-L147)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

### Decorators and Route-Level Checks
- `require_org_role(*roles)` enforces that the active context includes one of the specified org-scoped roles.
- `can_in_context(permission, context)` returns true if the resolved effective permissions contain the wildcard `*` or the requested permission.
- `resolve_effective_permissions` centralizes context-aware resolution and delegates to `OrganisationMember.effective_permissions` for organization contexts.

```mermaid
sequenceDiagram
participant View as "Flask View"
participant Decorator as "require_org_role"
participant Context as "resolve_effective_permissions"
participant Member as "OrganisationMember"
View->>Decorator : Protected route call
Decorator->>Context : Get effective permissions for active context
Context->>Member : Read effective_permissions
Member-->>Context : Set of permission names
Context-->>Decorator : Permissions
Decorator->>View : Proceed if role allowed
```

**Diagram sources**
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

**Section sources**
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

## Dependency Analysis
The permission subsystem depends on:
- Identity models for membership, roles, and permissions.
- Auth context for resolving permissions per request.
- Helpers for backward-compatible predicates.
- Services for high-level capability checks.
- Decorators for route protection.
- Ownership utilities for owner management.

```mermaid
graph LR
Identity["Identity Models"] --> Context["Auth Context"]
Identity --> Helpers["Auth Helpers"]
Identity --> Service["OrganizationPermissionService"]
Context --> Decorators["Route Decorators"]
Helpers --> Decorators
Service --> Decorators
Ownership["Ownership Utilities"] --> Identity
```

**Diagram sources**
- [organisation_member.py:1-334](file://app/identity/models/organisation_member.py#L1-L334)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [organization_permissions.py:1-388](file://app/identity/services/organization_permissions.py#L1-L388)
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [ownership.py:20-70](file://app/auth/ownership.py#L20-L70)

**Section sources**
- [organisation_member.py:1-334](file://app/identity/models/organisation_member.py#L1-L334)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [organization_permissions.py:1-388](file://app/identity/services/organization_permissions.py#L1-L388)
- [decorators.py:342-378](file://app/auth/decorators.py#L342-L378)
- [ownership.py:20-70](file://app/auth/ownership.py#L20-L70)

## Performance Considerations
- Use `cached_property` on `effective_permissions` to avoid repeated computation within a request lifecycle.
- Prefer reading `permission_id` columns and bulk-resolving permission names rather than lazy-loading relationships to prevent N+1 queries.
- Keep direct overrides minimal; they increase query complexity and should be reserved for exceptional cases.
- For bulk operations, batch permission lookups and avoid per-member loops that trigger multiple DB calls.
- When mutating roles or direct permissions, always invalidate caches to ensure correctness.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Unexpected denial despite role assignment:
  - Check for a direct deny entry in `org_member_permissions` for the same permission.
  - Verify `has_org_permission` and `effective_permissions` agree on precedence.
- Owner not receiving expected permissions:
  - Confirm the member has the `org_owner` role assigned.
  - Ensure `effective_permissions` includes `org.*` permissions.
- Stale permissions after updates:
  - Ensure `invalidate_permission_cache()` is called after role or direct permission changes.
  - Re-check `effective_permissions` after cache invalidation.

**Section sources**
- [organisation_member.py:140-147](file://app/identity/models/organisation_member.py#L140-L147)
- [helpers.py:500-553](file://app/auth/helpers.py#L500-L553)
- [test_org_permission_read_path.py:253-316](file://tests/test_org_permission_read_path.py#L253-L316)

## Conclusion
The permission system centers on `OrganisationMember.effective_permissions`, which deterministically merges role-based permissions, direct grants, and direct denies, and then grants all `org.*` permissions to members with the `org_owner` role. `has_permission` provides a simple interface for checking permissions, while `resolve_effective_permissions` integrates this logic into the request context. Caching via `cached_property` improves performance, and `invalidate_permission_cache` ensures consistency after mutations. Design permissions around clear role definitions, minimize direct overrides, and rely on the canonical `org.*` namespace for organization-scoped capabilities.

[No sources needed since this section summarizes without analyzing specific files]