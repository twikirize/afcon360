# Membership Lifecycle Management

<cite>
**Referenced Files in This Document**
- [organisation_member.py](file://app/identity/models/organisation_member.py)
- [helpers.py](file://app/auth/helpers.py)
- [account_deletion_service.py](file://app/auth/account_deletion_service.py)
- [routes.py](file://app/admin/routes.py)
- [forensic_audit.py](file://app/audit/forensic_audit.py)
- [user_roles.py](file://app/identity/services/user_roles.py)
- [c4b306c2ed73_tz_unify_01.py](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py)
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
This document explains the membership lifecycle management for organisation members, covering creation, activation, authorization checks, soft deletion, and restoration. It details how the is_active flag influences access, how soft_delete and restore operate on memberships, and how these operations integrate with user account management, auditing, and compliance requirements. Practical workflows for member activation/deactivation, bulk operations, and data retention are included.

## Project Structure
Membership-related functionality spans models, helpers, admin routes, services, audit utilities, and migrations:
- Models define the membership entity, role assignments, and permission overrides.
- Helpers provide active membership lookup and authorization checks.
- Admin routes expose activation/deactivation and bulk operations.
- Account deletion service deactivates memberships during account closure.
- Audit utilities record forensic events for sensitive actions.
- Migrations standardize timezones and add indexes for performance and integrity.

```mermaid
graph TB
subgraph "Identity"
OM["OrganisationMember<br/>is_active, soft_delete, restore"]
OUR["OrgUserRole"]
ORP["OrgRolePermission"]
OMP["OrgMemberPermission"]
end
subgraph "Auth"
H["auth.helpers<br/>get_org_member,<br/>has_org_role,<br/>has_org_permission"]
end
subgraph "Admin"
AR["admin.routes<br/>activate_user,<br/>deactivate_user,<br/>bulk_activate_users,<br/>bulk_deactivate_users"]
end
subgraph "Account Closure"
ADS["account_deletion_service<br/>deactivate active memberships"]
end
subgraph "Audit"
FA["forensic_audit<br/>log_attempt/log_complete"]
end
subgraph "Migrations"
MIG["timezone unification<br/>and index changes"]
end
OM --> OUR
OM --> OMP
OUR --> ORP
H --> OM
AR --> OM
ADS --> OM
FA --> AR
MIG --> OM
```

**Diagram sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [c4b306c2ed73_tz_unify_01.py:958-987](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py#L958-L987)

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [c4b306c2ed73_tz_unify_01.py:958-987](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py#L958-L987)

## Core Components
- OrganisationMember: The central membership entity linking a User to an Organisation. It includes:
  - is_active flag controlling membership activity.
  - soft_delete and restore methods for soft lifecycle transitions.
  - Relationships to roles and direct permissions.
  - Unique constraint ensuring one membership per user-org pair.
  - Indexes optimizing queries by organisation and active status.
- Authorization helpers: Provide active membership lookup and permission checks that consider role-based and direct grants/denies.
- Admin routes: Expose activation/deactivation endpoints and bulk operations for users; these affect user-level is_active but also integrate with membership flows via account closure.
- Account deletion service: Deactivates all active memberships when closing an account.
- Audit utilities: Record attempt vs completion timestamps for compliance-sensitive actions.
- Services: Load RBAC roles for users across organisations.

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [user_roles.py:12-58](file://app/identity/services/user_roles.py#L12-L58)

## Architecture Overview
The membership lifecycle integrates model state, authorization checks, administrative operations, and audit logging:

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "admin.routes"
participant Model as "OrganisationMember"
participant Auth as "auth.helpers"
participant Audit as "forensic_audit"
participant Service as "account_deletion_service"
Admin->>Routes : POST /users/<id>/activate or deactivate
Routes->>Model : Update user.is_active (or membership flags)
Routes->>Audit : log_attempt(action, user_id)
Routes->>Routes : Commit transaction
Routes->>Audit : log_complete(action, user_id)
Note over Routes,Audit : Attempt vs completion tracked for compliance
Admin->>Service : Trigger account closure
Service->>Model : Query active memberships for user
Service->>Model : Set is_active = False for each
Service->>Audit : log_attempt("deactivate_memberships")
Service->>Service : Commit
Service->>Audit : log_complete("deactivate_memberships")
```

**Diagram sources**
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)

## Detailed Component Analysis

### OrganisationMember Model
- Purpose: Links a User to an Organisation and manages membership lifecycle.
- Key fields:
  - is_active: Boolean indicating membership activity.
  - meta: JSON metadata for flexible state.
  - is_deleted, deleted_at: Soft delete markers inherited from base model usage.
- Constraints and indexes:
  - UniqueConstraint(user_id, organisation_id) prevents duplicate memberships.
  - Index(organisation_id, is_active) optimizes active membership queries.
  - Index(user_id) supports fast lookups by user.
- Relationships:
  - roles: OrgUserRole assignments.
  - direct_permissions: OrgMemberPermission overrides.
- Computed properties:
  - effective_permissions: Aggregates role-based and direct permissions, with org_owner special handling.
  - has_permission(permission_name): Checks effective set.
  - invalidate_permission_cache(): Clears cached effective permissions after changes.
- Lifecycle methods:
  - soft_delete(): Marks membership as deleted and sets timestamp.
  - restore(): Re-enables membership by clearing soft-delete markers.

```mermaid
classDiagram
class OrganisationMember {
+BigInteger user_id
+BigInteger organisation_id
+String job_title
+Boolean is_active
+JSON meta
+effective_permissions() set~str~
+has_permission(permission_name) bool
+invalidate_permission_cache() void
+soft_delete() void
+restore() void
}
class OrgUserRole {
+BigInteger organisation_member_id
+BigInteger role_id
+BigInteger assigned_by
+DateTime assigned_at
}
class OrgRolePermission {
+BigInteger org_role_id
+BigInteger permission_id
}
class OrgMemberPermission {
+BigInteger member_id
+BigInteger permission_id
+Boolean granted
+BigInteger granted_by
+DateTime granted_at
}
OrganisationMember "1" o-- "*" OrgUserRole : "roles"
OrganisationMember "1" o-- "*" OrgMemberPermission : "direct_permissions"
OrgUserRole --> OrgRolePermission : "via role"
```

**Diagram sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [organisation_member.py:170-197](file://app/identity/models/organisation_member.py#L170-L197)
- [organisation_member.py:269-292](file://app/identity/models/organisation_member.py#L269-L292)
- [organisation_member.py:299-333](file://app/identity/models/organisation_member.py#L299-L333)

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [organisation_member.py:170-197](file://app/identity/models/organisation_member.py#L170-L197)
- [organisation_member.py:269-292](file://app/identity/models/organisation_member.py#L269-L292)
- [organisation_member.py:299-333](file://app/identity/models/organisation_member.py#L299-L333)

### Authorization and Active Membership Checks
- get_org_member(user, org_id): Returns the active membership if present and not soft-deleted.
- has_org_role(user, org_id, *role_names): Checks if user holds any named roles within the org; platform owners bypass checks.
- has_org_permission(user, org_id, permission_name): Evaluates direct grants/denies first, then role-based permissions; platform owners bypass checks.

```mermaid
flowchart TD
Start([Authorization Check]) --> GetUser["Load user and org context"]
GetUser --> OwnerCheck{"Is platform owner?"}
OwnerCheck --> |Yes| AllowAll["Allow access"]
OwnerCheck --> |No| FindMember["Find active membership in org"]
FindMember --> MemberFound{"Membership exists and not soft-deleted?"}
MemberFound --> |No| Deny["Deny access"]
MemberFound --> |Yes| DirectOverrides["Check direct grants/denies"]
DirectOverrides --> DirectMatch{"Direct match found?"}
DirectMatch --> |Yes| ApplyDirect["Apply direct decision"]
DirectMatch --> |No| RolePermissions["Query role-based permissions"]
RolePermissions --> RoleMatch{"Role matches permission?"}
RoleMatch --> |Yes| Allow["Allow access"]
RoleMatch --> |No| Deny
ApplyDirect --> End([Exit])
Allow --> End
Deny --> End
```

**Diagram sources**
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)

**Section sources**
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)

### Admin Activation/Deactivation and Bulk Operations
- activate_user(user_id): Sets user.is_active = True.
- deactivate_user(user_id): Sets user.is_active = False.
- bulk_activate_users(): Iterates selected users and sets is_active = True where needed.
- bulk_deactivate_users(): Iterates selected users and sets is_active = False where needed.

These endpoints use session commits and error handling with rollback. They do not directly modify membership is_active but affect user-level activation which can influence downstream membership workflows.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "admin.routes"
participant DB as "Database"
participant Audit as "forensic_audit"
Admin->>Routes : POST /users/bulk-activate
Routes->>DB : Select user_ids
Routes->>DB : Update is_active = True
Routes->>Audit : log_attempt("bulk_activate")
Routes->>DB : Commit
Routes->>Audit : log_complete("bulk_activate")
Routes-->>Admin : Success message
```

**Diagram sources**
- [routes.py:689-748](file://app/admin/routes.py#L689-L748)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)

**Section sources**
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)

### Account Closure and Membership Deactivation
During account closure, the service:
- Queries all active memberships for the user.
- Sets is_active = False for each membership.
- Logs attempt and completion for compliance.

```mermaid
sequenceDiagram
participant Service as "account_deletion_service"
participant DB as "Database"
participant Audit as "forensic_audit"
Service->>DB : Query active memberships for user
DB-->>Service : List of memberships
Service->>DB : Set is_active = False for each
Service->>Audit : log_attempt("deactivate_memberships")
Service->>DB : Commit
Service->>Audit : log_complete("deactivate_memberships")
```

**Diagram sources**
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)

**Section sources**
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)

### Compliance and Data Retention
- Timezone unification: Migrations ensure consistent timezone-aware timestamps across tables, including membership-related ones.
- Audit trail: Forensic audit logs attempt vs completion timestamps for compliance with regulatory requirements.
- Data retention: Soft delete markers (is_deleted, deleted_at) preserve historical records while excluding them from active views.

**Section sources**
- [c4b306c2ed73_tz_unify_01.py:958-987](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py#L958-L987)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)

## Dependency Analysis
Membership components depend on:
- Base model for common lifecycle fields.
- Role and permission models for authorization resolution.
- Auth helpers for active membership and permission checks.
- Admin routes for operational controls.
- Account deletion service for lifecycle integration.
- Audit utilities for compliance logging.
- Migrations for schema consistency and performance.

```mermaid
graph LR
OM["OrganisationMember"] --> AUTH["auth.helpers"]
OM --> ADMIN["admin.routes"]
OM --> ADS["account_deletion_service"]
AUTH --> PERM["roles & permissions"]
ADMIN --> AUDIT["forensic_audit"]
ADS --> AUDIT
MIG["migrations"] --> OM
```

**Diagram sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [c4b306c2ed73_tz_unify_01.py:958-987](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py#L958-L987)

**Section sources**
- [organisation_member.py:38-163](file://app/identity/models/organisation_member.py#L38-L163)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)
- [forensic_audit.py:39-48](file://app/audit/forensic_audit.py#L39-L48)
- [c4b306c2ed73_tz_unify_01.py:958-987](file://migrations/_preserved_h3a_chain_20261104/versions/c4b306c2ed73_tz_unify_01.py#L958-L987)

## Performance Considerations
- Indexes:
  - ix_org_member_active on (organisation_id, is_active) accelerates active membership queries.
  - Index on user_id supports fast user-centric lookups.
- Lazy loading caution:
  - Permission resolution uses FK columns directly to avoid N+1 lazy loads.
- Transactional services:
  - load_user_roles wraps queries in transactions to ensure consistency.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Membership not found:
  - Ensure the membership is not soft-deleted; check is_deleted and deleted_at.
  - Verify unique constraint (user_id, organisation_id) was satisfied during creation.
- Authorization failures:
  - Confirm direct grants/denies do not override role permissions unexpectedly.
  - Validate platform owner bypass logic if applicable.
- Bulk operations errors:
  - Inspect session rollback behavior and ensure valid user_ids are provided.
  - Check audit logs for attempt vs completion mismatches.
- Account closure side effects:
  - Review membership deactivation steps and ensure all active memberships are processed.

**Section sources**
- [organisation_member.py:151-157](file://app/identity/models/organisation_member.py#L151-L157)
- [helpers.py:433-553](file://app/auth/helpers.py#L433-L553)
- [routes.py:350-748](file://app/admin/routes.py#L350-L748)
- [account_deletion_service.py:701-715](file://app/auth/account_deletion_service.py#L701-L715)

## Conclusion
Membership lifecycle management in this system combines robust model design, precise authorization checks, administrative controls, and comprehensive auditing. The is_active flag governs membership activity, while soft_delete and restore enable reversible lifecycle transitions. Integration with user account management ensures consistent state across the platform. Proper indexing and transactional services support performance and reliability. Compliance requirements are met through timezone-unified timestamps and forensic audit trails.

[No sources needed since this section summarizes without analyzing specific files]