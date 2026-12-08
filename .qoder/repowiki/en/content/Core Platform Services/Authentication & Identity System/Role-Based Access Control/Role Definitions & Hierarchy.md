# Role Definitions & Hierarchy

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [roles_permission.py](file://app/identity/models/roles_permission.py)
- [user.py](file://app/identity/models/user.py)
- [context.py](file://app/auth/context.py)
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
This document explains the RBAC role definitions, hierarchy, and permission mapping used across the platform. It covers:
- Global roles (owner, super_admin, admin, auditor, compliance_officer, moderator, support, event_admin, transport_admin, wallet_admin, accommodation_admin, tourism_admin, user)
- Organization-scoped roles (org_owner, org_admin, org_member, finance_manager)
- Permission arrays per role
- The level-based privilege system that determines escalation and inheritance patterns
- Database schema elements for roles and permissions
- Examples of role constants and how they are structured

## Project Structure
The RBAC implementation is centered around:
- Role constants and runtime assignment utilities
- Role, Permission, and RolePermission models
- User helpers for checking global and organization roles
- Context resolution that uses role levels to prioritize platform workspaces

```mermaid
graph TB
subgraph "Auth Layer"
R["app/auth/roles.py<br/>Role constants + assign/revoke"]
C["app/auth/context.py<br/>Context priority by Role.level"]
end
subgraph "Identity Models"
RP["app/identity/models/roles_permission.py<br/>Role / Permission / RolePermission"]
U["app/identity/models/user.py<br/>User role checks"]
end
R --> RP
C --> RP
U --> RP
```

**Diagram sources**
- [roles.py:38-111](file://app/auth/roles.py#L38-L111)
- [roles_permission.py:274-370](file://app/identity/models/roles_permission.py#L274-L370)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

**Section sources**
- [roles.py:1-111](file://app/auth/roles.py#L1-L111)
- [roles_permission.py:1-23](file://app/identity/models/roles_permission.py#L1-L23)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

## Core Components
- Role constants and permission mappings are defined centrally for global and organization scopes.
- The Role model stores name, scope, level, and description; it exposes permission_names and has_permission helpers.
- Permission is a dot-namespaced capability string with many-to-many links via RolePermission.
- User provides helper methods to check global and organization roles.
- Context resolution prioritizes platform contexts using Role.level.

Key responsibilities:
- Define canonical role names and their permissions
- Provide idempotent assignment and revocation functions
- Enforce data integrity and caching considerations on permission changes
- Expose context-aware authorization based on active context and role levels

**Section sources**
- [roles.py:38-111](file://app/auth/roles.py#L38-L111)
- [roles_permission.py:274-370](file://app/identity/models/roles_permission.py#L274-L370)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

## Architecture Overview
The RBAC architecture separates concerns into:
- Role definition and permission mapping (roles.py)
- Data models for roles and permissions (roles_permission.py)
- User-level role checks (user.py)
- Context resolution and privilege ranking (context.py)

```mermaid
classDiagram
class Role {
+string name
+string scope
+BigInteger level
+string description
+permission_names() Set~string~
+has_permission(name) bool
+grant_permission(permission)
+revoke_permission(permission)
}
class Permission {
+string name
+role_names() Set~string~
+assigned_to(role) bool
}
class RolePermission {
+BigInteger role_id
+BigInteger permission_id
}
class User {
+has_global_role(*role_names) bool
+has_org_role(org_id, *role_names) bool
+is_org_owner(org_id) bool
}
Role "1" --> "*" RolePermission : "links"
Permission "1" --> "*" RolePermission : "links"
User --> Role : "checks via UserRole/OrgUserRole"
```

**Diagram sources**
- [roles_permission.py:274-370](file://app/identity/models/roles_permission.py#L274-L370)
- [roles_permission.py:383-418](file://app/identity/models/roles_permission.py#L383-L418)
- [roles_permission.py:425-467](file://app/identity/models/roles_permission.py#L425-L467)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)

## Detailed Component Analysis

### Global Roles and Permissions
Global roles are declared as constants and mapped to explicit permission arrays. These define what each role can do at the platform level.

- owner: highest privilege; includes audit and AML capabilities plus system administration and impersonation
- super_admin: full system admin except ownership transfer; includes audit, AML review, events management/approval/analytics
- admin: manages regular users and organizations; includes audit, content, events management/approval/analytics
- auditor: read-only audit access
- compliance_officer: AML review and resolution
- moderator: content moderation and audit read
- support: support tickets, user view, audit read
- event_admin: event management, approval, analytics, staff/tickets management, export, check-in
- transport_admin: transport management and analytics
- wallet_admin: wallet management, transactions view, approvals
- accommodation_admin: accommodation management and approvals
- tourism_admin: tourism management and content management
- user: default end-user with no admin permissions

These mappings are centralized and should be updated only through the canonical role-permission mechanisms.

**Section sources**
- [roles.py:38-111](file://app/auth/roles.py#L38-L111)

### Organization-Scoped Roles and Permissions
Organization roles are scoped to a specific organization and include:
- org_owner: owns the organization; grants broad org-level event capabilities
- org_admin: manages org events and analytics
- org_member: base membership role
- finance_manager: financial visibility within the org

Assignment and revocation of org roles are handled by dedicated functions that ensure the target user is a member and provision the OrgRole if needed.

**Section sources**
- [roles.py:53-111](file://app/auth/roles.py#L53-L111)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [roles.py:468-548](file://app/auth/roles.py#L468-L548)

### Role Level System and Privilege Escalation
- Lower numeric level means higher privilege (owner = 1).
- Levels are stored on the Role model and indexed for efficient queries.
- Platform context selection ranks available contexts by Role.level so the most privileged platform persona is chosen first.
- The level validation ensures non-negative values and proper scoping.

```mermaid
flowchart TD
Start(["Resolve Default Context"]) --> GetAvailable["Get Available Contexts"]
GetAvailable --> FilterPlatform{"Has Platform Context?"}
FilterPlatform --> |Yes| RankByLevel["Sort by Role.level ascending"]
RankByLevel --> SelectHighest["Select Highest Priority (lowest level)"]
FilterPlatform --> |No| Fallback["Fallback to Personal or other contexts"]
SelectHighest --> End(["Return Descriptor + Landing URL"])
Fallback --> End
```

**Diagram sources**
- [context.py:727-743](file://app/auth/context.py#L727-L743)
- [context.py:746-777](file://app/auth/context.py#L746-L777)

**Section sources**
- [roles_permission.py:274-301](file://app/identity/models/roles_permission.py#L274-L301)
- [roles_permission.py:474-485](file://app/identity/models/roles_permission.py#L474-L485)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

### Permission Mapping and Inheritance Patterns
- Permissions are dot-namespaced strings (resource.action), e.g., "events.manage".
- Each role carries an explicit set of permissions; there is no automatic inheritance beyond the explicit mapping.
- The Role model exposes permission_names and has_permission for direct checks.
- When permissions change, caches are cleared for affected users/members to prevent stale privileges.

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant Roles as "roles.py"
participant Models as "roles_permission.py"
participant Cache as "Cache"
Admin->>Roles : assign_permission_to_role(role, permission)
Roles->>Models : create/link RolePermission
Models->>Models : validate uniqueness
Models->>Cache : clear_permission_cache_for_role(role)
Models-->>Roles : link created
Roles-->>Admin : success
```

**Diagram sources**
- [roles_permission.py:144-183](file://app/identity/models/roles_permission.py#L144-L183)
- [roles_permission.py:225-267](file://app/identity/models/roles_permission.py#L225-L267)

**Section sources**
- [roles_permission.py:112-141](file://app/identity/models/roles_permission.py#L112-L141)
- [roles_permission.py:144-183](file://app/identity/models/roles_permission.py#L144-L183)
- [roles_permission.py:225-267](file://app/identity/models/roles_permission.py#L225-L267)

### Database Schema Elements
- roles table: name, scope, level, description, id, timestamps, soft delete flags
- permissions table: name (unique), description
- role_permissions table: role_id, permission_id with unique constraint and indexes
- Unique constraints and indexes enforce integrity and optimize queries by level/scope and role/permission relationships

```mermaid
erDiagram
ROLES {
bigint id PK
varchar name
varchar scope
bigint level
text description
boolean is_deleted
timestamp deleted_at
timestamp created_at
timestamp updated_at
}
PERMISSIONS {
bigint id PK
varchar name UK
text description
}
ROLE_PERMISSIONS {
bigint role_id FK
bigint permission_id FK
}
ROLES ||--o{ ROLE_PERMISSIONS : "has"
PERMISSIONS ||--o{ ROLE_PERMISSIONS : "has"
```

**Diagram sources**
- [roles_permission.py:274-301](file://app/identity/models/roles_permission.py#L274-L301)
- [roles_permission.py:383-418](file://app/identity/models/roles_permission.py#L383-L418)
- [roles_permission.py:425-467](file://app/identity/models/roles_permission.py#L425-L467)

**Section sources**
- [roles_permission.py:274-301](file://app/identity/models/roles_permission.py#L274-L301)
- [roles_permission.py:383-418](file://app/identity/models/roles_permission.py#L383-L418)
- [roles_permission.py:425-467](file://app/identity/models/roles_permission.py#L425-L467)

### Runtime Assignment and Revocation
- Global roles are assigned/revoked via dedicated functions that log changes and guard against removing the last owner.
- Organization roles require the user to be a member; provisioning occurs on demand if OrgRole instances are missing.
- All mutations are transactional and audit-logged.

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant Roles as "roles.py"
participant DB as "Database"
participant Audit as "AuditLog/DataChangeLog"
Admin->>Roles : assign_global_role(user_id, role_name)
Roles->>DB : insert UserRole
Roles->>Audit : log assign_role
Roles-->>Admin : UserRole instance
Admin->>Roles : revoke_global_role(user_id, role_name)
Roles->>DB : delete UserRole
Roles->>Audit : log revoke_role
Roles-->>Admin : True/False
```

**Diagram sources**
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

**Section sources**
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

### User Helpers and Context-Aware Checks
- User.has_global_role delegates to helpers that respect the active global role context.
- User.has_org_role and is_org_owner provide organization-scoped checks.
- Context resolution uses Role.level to determine the highest-priority platform workspace.

**Section sources**
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

## Dependency Analysis
- roles.py depends on identity models (Role, UserRole, OrgRole, OrgUserRole, OrganisationMember) and utility services for transactions and deletion guards.
- roles_permission.py defines core models and factory helpers used throughout the app.
- user.py integrates with helpers and audit services for role checks and logging.
- context.py resolves effective permissions and prioritizes contexts using Role.level.

```mermaid
graph LR
A["app/auth/roles.py"] --> B["app/identity/models/roles_permission.py"]
A --> C["app/identity/models/user.py"]
D["app/auth/context.py"] --> B
C --> B
```

**Diagram sources**
- [roles.py:24-29](file://app/auth/roles.py#L24-L29)
- [roles_permission.py:274-370](file://app/identity/models/roles_permission.py#L274-L370)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

**Section sources**
- [roles.py:24-29](file://app/auth/roles.py#L24-L29)
- [roles_permission.py:274-370](file://app/identity/models/roles_permission.py#L274-L370)
- [user.py:517-569](file://app/identity/models/user.py#L517-L569)
- [context.py:727-743](file://app/auth/context.py#L727-L743)

## Performance Considerations
- Permission lookups use direct SQL queries to avoid lazy-loading pitfalls and ensure correctness on detached objects.
- Indexes on role level/scope and role/permission relationships optimize common queries.
- Cache invalidation is triggered when permissions are removed from roles to prevent stale privileges.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Role not found: Ensure roles are seeded; the lookup raises a descriptive error if a role does not exist.
- Cannot revoke last owner: The system prevents revoking the owner role when only one owner remains.
- Missing org role provisioning: Assigning an org role triggers on-demand provisioning; verify the organization exists and the user is a member.
- Stale permissions after revocation: Permission cache clearing is invoked on removal; if issues persist, re-check cache keys and ensure the correct role scope is targeted.

**Section sources**
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [roles_permission.py:225-267](file://app/identity/models/roles_permission.py#L225-L267)

## Conclusion
The RBAC system centralizes role definitions, permissions, and hierarchy through well-defined models and utilities. Global roles are explicitly mapped to permissions, while organization roles are scoped per organization. The level-based system drives privilege escalation and context prioritization. Assignment and revocation are idempotent, auditable, and guarded to maintain security and consistency.

[No sources needed since this section summarizes without analyzing specific files]