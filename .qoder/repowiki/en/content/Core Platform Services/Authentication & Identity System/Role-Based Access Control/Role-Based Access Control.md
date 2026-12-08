# Role-Based Access Control

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [context.py](file://app/auth/context.py)
- [seed_roles.py](file://app/auth/seed_roles.py)
- [routes.py](file://app/admin/routes.py)
- [decorators.py](file://app/admin/decorators.py)
- [models.py](file://app/admin/models.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)
- [test_auth_require_role.py](file://tests/test_auth_require_role.py)
- [test_transport_decorator_role_required.py](file://tests/test_transport_decorator_role_required.py)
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
This document explains the role-based access control (RBAC) system for user roles, permissions, and authorization patterns. It covers the role hierarchy (owner, admin, moderator, support, and specialized roles such as event_manager, transport_admin, wallet_admin), permission inheritance, role assignment, and dynamic permission checking. It also documents the decorator-based authorization system used to protect routes and API endpoints, organization-level permissions, workspace context switching, and cross-platform access control. Practical examples include role definitions, permission checks, and decorators, along with guidance on role escalation, permission caching, and audit logging for access attempts.

## Project Structure
The RBAC system spans several modules:
- Authentication and roles: app/auth
- Admin and owner subsystems: app/admin
- Core utilities and transport-specific permissions: app/core
- Audit logging: app/audit
- Tests validating decorators and policies: tests

```mermaid
graph TB
subgraph "Auth"
A_Roles["roles.py"]
A_Dec["decorators.py"]
A_Pol["policy.py"]
A_Own["ownership.py"]
A_Ctx["context.py"]
A_Seed["seed_roles.py"]
end
subgraph "Admin"
M_Dec["decorators.py"]
M_Routes["routes.py"]
M_Models["models.py"]
end
subgraph "Core"
C_TP["transport_permissions.py"]
end
subgraph "Audit"
AU_CA["comprehensive_audit.py"]
AU_U["user.py"]
end
A_Roles --> A_Dec
A_Pol --> A_Dec
A_Own --> A_Dec
A_Ctx --> A_Dec
A_Seed --> A_Roles
A_Dec --> M_Dec
M_Dec --> M_Routes
M_Dec --> M_Models
A_Dec --> C_TP
A_Dec --> AU_CA
AU_CA --> AU_U
```

**Diagram sources**
- [roles.py](file://app/auth/roles.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [context.py](file://app/auth/context.py)
- [seed_roles.py](file://app/auth/seed_roles.py)
- [decorators.py](file://app/admin/decorators.py)
- [routes.py](file://app/admin/routes.py)
- [models.py](file://app/admin/models.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)

**Section sources**
- [roles.py](file://app/auth/roles.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [context.py](file://app/auth/context.py)
- [seed_roles.py](file://app/auth/seed_roles.py)
- [decorators.py](file://app/admin/decorators.py)
- [routes.py](file://app/admin/routes.py)
- [models.py](file://app/admin/models.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)

## Core Components
- Roles and permissions model: central registry of roles, their capabilities, and inheritance rules.
- Authorization decorators: reusable guards that enforce role and permission requirements at route boundaries.
- Policy engine: evaluates permissions against current context (organization, workspace, resource ownership).
- Ownership and context: resolves the active identity, organization, and workspace for each request.
- Seed data: initial role definitions and default assignments for a fresh environment.
- Cross-module integration: admin and core modules use shared decorators and policies; transport module adds domain-specific permissions.
- Audit logging: records authorization decisions and access attempts for compliance and forensics.

Key responsibilities:
- Define roles and their capability sets.
- Provide decorators to protect routes and API endpoints.
- Evaluate permissions dynamically based on context and ownership.
- Support organization-scoped permissions and workspace context switching.
- Integrate with audit subsystem to log access decisions.

**Section sources**
- [roles.py](file://app/auth/roles.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [context.py](file://app/auth/context.py)
- [seed_roles.py](file://app/auth/seed_roles.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)

## Architecture Overview
The RBAC architecture centers around a policy-driven evaluation pipeline:
- Request enters a protected route guarded by an authorization decorator.
- The decorator loads the current user’s roles and capabilities from the auth layer.
- The policy engine computes effective permissions using inheritance and context (organization/workspace).
- Ownership checks validate resource-level access when required.
- Domain-specific permissions (e.g., transport) are layered on top.
- All decisions are logged via the audit subsystem.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Protected Route"
participant Decorator as "auth.decorators"
participant Policy as "auth.policy"
participant Context as "auth.context"
participant Ownership as "auth.ownership"
participant Transport as "core.transport_permissions"
participant Audit as "audit.comprehensive_audit"
Client->>Route : HTTP Request
Route->>Decorator : Apply @require_* / @has_permission
Decorator->>Context : Resolve current user and org/workspace
Decorator->>Policy : Evaluate permissions (roles + inheritance)
Policy-->>Decorator : Effective permissions
Decorator->>Ownership : Check resource ownership if needed
Ownership-->>Decorator : Ownership result
Decorator->>Transport : Apply domain-specific checks (optional)
Transport-->>Decorator : Domain check result
Decorator->>Audit : Log decision (allow/deny)
Audit-->>Decorator : Acknowledgement
Decorator-->>Route : Proceed or reject
Route-->>Client : Response
```

**Diagram sources**
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

## Detailed Component Analysis

### Roles and Permission Model
- Purpose: Define roles (owner, admin, moderator, support, event_manager, transport_admin, wallet_admin) and their capabilities.
- Inheritance: Higher-level roles inherit capabilities from lower-level roles where applicable.
- Dynamic checks: Capabilities can be evaluated against the current context to determine effective permissions.

```mermaid
classDiagram
class Role {
+string name
+set~string~ capabilities
+bool inherits_from(other)
+set~string~ get_effective_capabilities(context)
}
class OwnerRole {
+get_effective_capabilities(context)
}
class AdminRole {
+get_effective_capabilities(context)
}
class ModeratorRole {
+get_effective_capabilities(context)
}
class SupportRole {
+get_effective_capabilities(context)
}
class EventManagerRole {
+get_effective_capabilities(context)
}
class TransportAdminRole {
+get_effective_capabilities(context)
}
class WalletAdminRole {
+get_effective_capabilities(context)
}
OwnerRole --|> Role
AdminRole --|> Role
ModeratorRole --|> Role
SupportRole --|> Role
EventManagerRole --|> Role
TransportAdminRole --|> Role
WalletAdminRole --|> Role
```

**Diagram sources**
- [roles.py](file://app/auth/roles.py)

**Section sources**
- [roles.py](file://app/auth/roles.py)

### Authorization Decorators
- Purpose: Protect routes and API endpoints by enforcing role and permission requirements.
- Behavior:
  - Validate authentication state.
  - Load roles and compute effective permissions.
  - Enforce minimum role levels and specific capabilities.
  - Optionally require ownership of the target resource.
  - Log allow/deny decisions.

```mermaid
flowchart TD
Start(["Request"]) --> AuthCheck["Authenticate user"]
AuthCheck --> HasUser{"User present?"}
HasUser --> |No| Deny["Return 401 Unauthorized"]
HasUser --> |Yes| LoadRoles["Load roles and capabilities"]
LoadRoles --> ComputePerm["Compute effective permissions<br/>with inheritance and context"]
ComputePerm --> CheckRole["Check required role level"]
CheckRole --> RoleOK{"Role OK?"}
RoleOK --> |No| Deny
RoleOK --> CheckCap["Check required capabilities"]
CheckCap --> CapOK{"Capabilities OK?"}
CapOK --> |No| Deny
CapOK --> OwnershipCheck["Optional ownership validation"]
OwnershipCheck --> OwnOK{"Ownership OK?"}
OwnOK --> |No| Deny
OwnOK --> DomainCheck["Domain-specific checks (e.g., transport)"]
DomainCheck --> DomainOK{"Domain OK?"}
DomainOK --> |No| Deny
DomainOK --> LogDecision["Log decision to audit"]
LogDecision --> Allow["Proceed to handler"]
Deny --> End(["Exit"])
Allow --> End
```

**Diagram sources**
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

**Section sources**
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

### Organization-Level Permissions and Workspace Context Switching
- Organization scope: Permissions can be scoped to an organization, ensuring users only act within their assigned org boundaries.
- Workspace context: Requests may switch workspace context; effective permissions are recalculated per workspace.
- Integration points:
  - Context resolution reads the active organization and workspace from the request/session.
  - Policy evaluation uses this context to filter capabilities.
  - Ownership checks ensure resource belongs to the active organization/workspace.

```mermaid
flowchart TD
Enter(["Enter route"]) --> ResolveCtx["Resolve org/workspace context"]
ResolveCtx --> FilterCaps["Filter capabilities by org/workspace"]
FilterCaps --> EvalPerm["Evaluate effective permissions"]
EvalPerm --> Decision{"Allowed?"}
Decision --> |Yes| Proceed["Continue"]
Decision --> |No| Reject["Reject with reason"]
```

**Diagram sources**
- [context.py](file://app/auth/context.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)

**Section sources**
- [context.py](file://app/auth/context.py)
- [policy.py](file://app/auth/policy.py)
- [ownership.py](file://app/auth/ownership.py)

### Cross-Platform Access Control
- Web and mobile clients share the same authorization logic through decorators and policy evaluation.
- Mobile tokens and sessions are validated before role/permission checks.
- Consistent behavior across platforms ensures uniform security posture.

```mermaid
graph LR
Web["Web Client"] --> Decorator["Authorization Decorator"]
Mobile["Mobile Client"] --> Decorator
Decorator --> Policy["Policy Engine"]
Policy --> Roles["Role Registry"]
Policy --> Context["Org/Workspace Context"]
Policy --> Ownership["Ownership Checks"]
Decorator --> Audit["Audit Logger"]
```

**Diagram sources**
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

**Section sources**
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

### Role Assignment and Seed Data
- Initial roles and default assignments are provided via seed scripts to bootstrap environments.
- Administrators can assign roles to users and organizations through admin interfaces.
- Role changes propagate to effective permissions on subsequent requests.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "admin.routes"
participant Models as "admin.models"
participant Roles as "auth.roles"
participant Audit as "audit.comprehensive_audit"
Admin->>Routes : Assign role to user/org
Routes->>Models : Persist assignment
Models->>Roles : Update role registry/cache
Routes->>Audit : Log assignment action
Audit-->>Routes : Acknowledgement
Routes-->>Admin : Success response
```

**Diagram sources**
- [routes.py](file://app/admin/routes.py)
- [models.py](file://app/admin/models.py)
- [roles.py](file://app/auth/roles.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

**Section sources**
- [seed_roles.py](file://app/auth/seed_roles.py)
- [routes.py](file://app/admin/routes.py)
- [models.py](file://app/admin/models.py)
- [roles.py](file://app/auth/roles.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)

### Domain-Specific Permissions (Transport)
- Transport module defines additional permissions for roles like transport_admin.
- These permissions are layered on top of base RBAC checks during route protection.
- Ensures domain operations (e.g., ride management) are restricted to authorized roles.

```mermaid
flowchart TD
Base["Base RBAC Check"] --> Transport["Transport Permission Layer"]
Transport --> Result{"Allowed?"}
Result --> |Yes| Continue["Proceed"]
Result --> |No| Block["Block request"]
```

**Diagram sources**
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [decorators.py](file://app/auth/decorators.py)

**Section sources**
- [transport_permissions.py](file://app/core/transport_permissions.py)
- [decorators.py](file://app/auth/decorators.py)

### Audit Logging for Access Attempts
- Every authorization decision is recorded with relevant context (user, org/workspace, resource, outcome).
- Supports forensic analysis and compliance reporting.
- Integrates with comprehensive audit services.

```mermaid
flowchart TD
Decision["Allow/Deny"] --> Record["Record entry"]
Record --> Fields["User, Org, Workspace, Resource, Outcome"]
Fields --> Store["Persist to audit store"]
Store --> Report["Generate reports/alerts"]
```

**Diagram sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)

**Section sources**
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/audit/user.py)

## Dependency Analysis
- The authorization decorators depend on roles, policy, context, and ownership modules.
- Admin decorators reuse auth decorators for consistent enforcement.
- Transport permissions extend base checks with domain-specific rules.
- Audit logging is invoked by decorators and admin routes to record decisions and administrative actions.

```mermaid
graph TB
Dec["auth.decorators"] --> Rol["auth.roles"]
Dec --> Pol["auth.policy"]
Dec --> Ctx["auth.context"]
Dec --> Own["auth.ownership"]
Dec --> Aud["audit.comprehensive_audit"]
AdminDec["admin.decorators"] --> Dec
AdminRoutes["admin.routes"] --> AdminDec
TP["core.transport_permissions"] --> Dec
```

**Diagram sources**
- [decorators.py](file://app/auth/decorators.py)
- [roles.py](file://app/auth/roles.py)
- [policy.py](file://app/auth/policy.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [decorators.py](file://app/admin/decorators.py)
- [routes.py](file://app/admin/routes.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)

**Section sources**
- [decorators.py](file://app/auth/decorators.py)
- [roles.py](file://app/auth/roles.py)
- [policy.py](file://app/auth/policy.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [decorators.py](file://app/admin/decorators.py)
- [routes.py](file://app/admin/routes.py)
- [transport_permissions.py](file://app/core/transport_permissions.py)

## Performance Considerations
- Cache role and capability lookups to reduce repeated database queries.
- Precompute effective permissions per session where feasible.
- Minimize ownership checks by narrowing resource scope early.
- Use lightweight policy evaluations for high-throughput endpoints.
- Batch audit writes to avoid blocking hot paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing role assignment: Ensure roles are seeded and assigned to users/orgs; verify seed script execution.
- Permission not inherited: Confirm inheritance rules in role definitions and recompute effective permissions.
- Workspace mismatch: Validate context resolution and ensure org/workspace are set correctly in requests.
- Ownership failures: Verify resource ownership metadata and org scoping.
- Audit gaps: Confirm decorators invoke audit logging and that audit storage is configured.

Validation references:
- Tests demonstrate decorator usage and role requirement enforcement.
- Transport decorator tests confirm domain-specific checks.

**Section sources**
- [seed_roles.py](file://app/auth/seed_roles.py)
- [roles.py](file://app/auth/roles.py)
- [context.py](file://app/auth/context.py)
- [ownership.py](file://app/auth/ownership.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [test_auth_require_role.py](file://tests/test_auth_require_role.py)
- [test_transport_decorator_role_required.py](file://tests/test_transport_decorator_role_required.py)

## Conclusion
The RBAC system provides a robust, extensible foundation for securing the application across web and mobile platforms. By combining role hierarchies, dynamic permission evaluation, organization-scoped contexts, and domain-specific layers, it supports complex operational needs while maintaining clear audit trails. Proper seeding, assignment, and caching strategies ensure reliable performance and compliance.

[No sources needed since this section summarizes without analyzing specific files]