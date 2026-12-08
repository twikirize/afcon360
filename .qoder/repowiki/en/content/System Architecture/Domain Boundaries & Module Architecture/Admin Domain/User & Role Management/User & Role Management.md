# User & Role Management

<cite>
**Referenced Files in This Document**
- [USER_ROLE_MGT.MD](file://Readme's/USER_ROLE_MGT.MD)
- [roles.py](file://app/auth/roles.py)
- [role_management.py](file://app/owner/routes/role_management.py)
- [routes.py](file://app/admin/owner/routes.py)
- [emergency_access.py](file://app/admin/models/emergency_access.py)
- [README.md](file://README.md)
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
This document explains the administrative interface for account oversight, permission assignment, and access control. It covers the role hierarchy, user management workflows, role assignment and revocation (including bulk operations), capability-based permissions with domain-specific restrictions, common administrative tasks, security measures such as tenure protections, break-glass emergency access, and canary account monitoring, plus permission cache invalidation and race condition prevention.

## Project Structure
The user and role management surface spans several modules:
- Global roles and services live under app/auth/roles.py.
- Owner-level role management routes are implemented in app/owner/routes/role_management.py.
- Admin owner routes that perform role revocations are in app/admin/owner/routes.py.
- Emergency access model and utilities are in app/admin/models/emergency_access.py.
- Operational guidance for break-glass procedures is in README.md.
- A consolidated overview of the role matrix and operational rules is in Readme's/USER_ROLE_MGT.MD.

```mermaid
graph TB
subgraph "Auth Core"
R["app/auth/roles.py"]
end
subgraph "Owner UI"
OR["app/owner/routes/role_management.py"]
end
subgraph "Admin UI"
AR["app/admin/owner/routes.py"]
end
subgraph "Emergency Access"
EA["app/admin/models/emergency_access.py"]
end
subgraph "Docs"
D1["Readme's/USER_ROLE_MGT.MD"]
D2["README.md"]
end
OR --> R
AR --> R
AR --> EA
OR --> EA
D1 --> R
D1 --> OR
D1 --> AR
D2 --> EA
```

**Diagram sources**
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)
- [USER_ROLE_MGT.MD:1-485](file://Readme's/USER_ROLE_MGT.MD#L1-L485)
- [README.md:331-341](file://README.md#L331-L341)

**Section sources**
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)
- [USER_ROLE_MGT.MD:1-485](file://Readme's/USER_ROLE_MGT.MD#L1-L485)
- [README.md:331-341](file://README.md#L331-L341)

## Core Components
- Role hierarchy and levels define who can manage users and roles. The documented hierarchy includes owner, super_admin, admin, auditor, compliance_officer, moderator, support, and user, each with distinct capabilities and scope boundaries.
- Global role assignment and revocation are performed via service functions that log changes to both forensic and canonical audit trails.
- Owner/super_admin role revocations require privileged deletion authorization; other roles use standard revoke flows.
- Emergency access provides time-bound, ticketed, and action-scoped elevated privileges with automatic expiration and revocation logging.

Key responsibilities:
- app/auth/roles.py: assign/revoke global roles, idempotency, audit logging.
- app/owner/routes/role_management.py: owner UI for role revocation, privileged deletion guard, audit logging.
- app/admin/owner/routes.py: admin-side revocation paths, privileged deletion guard, dual logging.
- app/admin/models/emergency_access.py: emergency access lifecycle, validity checks, action scoping, revocation, auto-expiration.

**Section sources**
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)
- [USER_ROLE_MGT.MD:1-485](file://Readme's/USER_ROLE_MGT.MD#L1-L485)

## Architecture Overview
The system enforces a layered authorization model:
- Owner bypasses all checks and controls both user management and role definitions.
- Super Admin manages users and most roles but cannot delete owners or create/delete role definitions.
- Admin manages regular users and limited role assignments.
- Auditor and Compliance Officer have read-only or compliance-focused scopes.
- Moderator and Support have restricted write capabilities.
- User can only manage their own account.

```mermaid
classDiagram
class Owner {
+full_control_users()
+full_control_roles()
}
class SuperAdmin {
+manage_all_users()
+assign_revoke_any_role_except_owner()
+view_audit_logs()
}
class Admin {
+manage_regular_users()
+assign_revoke_moderator_support_user()
}
class Auditor {
+view_all_logs()
+export_reports()
}
class ComplianceOfficer {
+review_aml_flags()
+approve_reject_kyc()
}
class Moderator {
+suspend_users_content_violations()
}
class Support {
+view_profiles()
}
class User {
+manage_own_account()
}
Owner <|-- SuperAdmin : "delegates"
SuperAdmin <|-- Admin : "delegates"
Admin <|-- Moderator : "delegates"
Admin <|-- Support : "delegates"
Owner <|-- Auditor : "delegates"
Owner <|-- ComplianceOfficer : "delegates"
```

[No sources needed since this diagram shows conceptual hierarchy]

## Detailed Component Analysis

### Role Hierarchy and Permission Matrix
- The documented hierarchy defines explicit levels and boundaries for owner, super_admin, admin, auditor, compliance_officer, moderator, support, and user.
- Manage Users vs Manage Roles is separated:
  - Manage Users targets individual accounts (activate, deactivate, suspend, delete, verify, impersonate).
  - Manage Roles targets permission templates (create, edit, delete role definitions; assign/revoke permissions; assign/revoke roles to users).

Operational rules:
- Owner has full control over both users and roles.
- Super Admin can manage all users and assign/revoke any role except owner; cannot create/delete role definitions.
- Admin can manage regular users and assign/revoke moderator, support, user roles only.
- Moderator can suspend users for content violations but cannot delete or activate.
- Support is read-only for profiles.
- Auditor is read-only for logs and reports.
- Compliance Officer reviews AML flags and KYC documents without general user management.

Common administrative tasks:
- Promote/demote users within allowed boundaries.
- Assign organizational roles where permitted by scope.
- Suspend protected or at-risk accounts with reason and audit trail.

**Section sources**
- [USER_ROLE_MGT.MD:1-485](file://Readme's/USER_ROLE_MGT.MD#L1-L485)

### Global Role Assignment and Revocation Service
- Assigning a global role is idempotent and returns an existing UserRole if already assigned.
- Revoking a global role prevents removing the last remaining owner and uses authorized-deletion session flag to unblock DB triggers during the transaction.
- All role mutations log to both DataChangeLog and AuditLog, ensuring forensic and canonical trails.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Service as "roles.assign_global_role / revoke_global_role"
participant DB as "Database"
participant Audit as "AuditService/DataChangeLog"
Admin->>Service : assign_global_role(user_id, role_name, assigned_by_id)
Service->>DB : find existing UserRole
alt exists
Service-->>Admin : return existing UserRole
else not exists
Service->>DB : insert UserRole
Service->>Audit : log_instance(action="assign_role")
Service-->>Admin : return new UserRole
end
Admin->>Service : revoke_global_role(user_id, role_name, revoked_by_id)
Service->>DB : check last owner constraint
Service->>DB : authorize_deletion(session)
Service->>DB : delete UserRole
Service->>Audit : log_instance(action="revoke_role")
Service-->>Admin : success
```

**Diagram sources**
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)

**Section sources**
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)

### Owner Role Management Routes
- The owner route performs role revocation with safeguards:
  - Prevents revoking owner from the last remaining owner.
  - Requires privileged deletion authorization for owner/super_admin roles.
  - Logs revocation via AuditService.data_change.

```mermaid
flowchart TD
Start(["Revoke Role Request"]) --> CheckRole["Check target role name"]
CheckRole --> IsOwner{"Is role 'owner'?"}
IsOwner --> |Yes| CountOwners["Count remaining owners"]
CountOwners --> EnoughOwners{"More than one owner?"}
EnoughOwners --> |No| Block["Block revocation"]
EnoughOwners --> |Yes| Proceed["Proceed"]
IsOwner --> |No| Proceed
Proceed --> Privileged{"Is role 'owner' or 'super_admin'?"}
Privileged --> |Yes| AuthPriv["authorize_privileged_deletion_from_form"]
Privileged --> |No| Standard["Standard revoke path"]
AuthPriv --> Delete["Delete UserRole"]
Standard --> Delete
Delete --> Log["AuditService.data_change(revoke_role)"]
Log --> End(["Done"])
Block --> End
```

**Diagram sources**
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)

**Section sources**
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)

### Admin Owner Routes for Role Revocation
- Admin owner routes mirror owner safeguards:
  - For owner/super_admin roles, requires privileged deletion authorization.
  - Uses AuditService.data_change for revocation logging.
  - For other roles, delegates to the standard revoke service.

```mermaid
sequenceDiagram
participant AdminUI as "Admin Owner UI"
participant Route as "admin.owner.routes"
participant Guard as "deletion_guard"
participant Service as "auth.roles.revoke_global_role"
participant Audit as "AuditService"
AdminUI->>Route : POST revoke role
Route->>Guard : authorize_privileged_deletion_from_form (if owner/super_admin)
alt privileged role
Route->>DB : delete UserRole
Route->>Audit : data_change(operation="revoke_role")
else standard role
Route->>Service : revoke_global_role(...)
Service->>Audit : log_instance(action="revoke_role")
end
Route-->>AdminUI : redirect/dashboard
```

**Diagram sources**
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)

**Section sources**
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)

### Emergency Access (Break-Glass)
- EmergencyAccess supports:
  - Ticketing and incident type capture.
  - Access level scoping (full, read_only, limited with allowed_actions).
  - Expiration enforcement and usage tracking.
  - Revocation with audit logging.
  - Auto-expiration checks.

```mermaid
stateDiagram-v2
[*] --> Granted
Granted --> Valid : "is_active=true and not expired"
Valid --> Used : "first action performed"
Used --> Valid : "still within expiry"
Valid --> Expired : "expires_at reached"
Valid --> Revoked : "revoke(reason)"
Expired --> [*]
Revoked --> [*]
```

**Diagram sources**
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)

**Section sources**
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)
- [README.md:331-341](file://README.md#L331-L341)

### Tenure-Based Protections and Canary Accounts
- Tenure-based protections are recommended to prevent destructive actions on recently created accounts or newly promoted admins.
- Protected accounts should be flagged to restrict deletions to owner-only or require security operations approval.
- Canary accounts should trigger alerts when modified to detect tampering.

These are design recommendations to harden the system beyond current implementation.

**Section sources**
- [USER_ROLE_MGT.MD:286-399](file://Readme's/USER_ROLE_MGT.MD#L286-L399)

### Permission Cache Invalidation and Race Condition Prevention
- A known risk is stale permission caches after role or permission changes.
- Recommended fix: invalidate caches for affected users when roles or permissions change, and ensure consistent cache clearing across all mutation paths.
- Use centralized cache invalidation hooks tied to role/permission mutations to prevent race conditions.

**Section sources**
- [USER_ROLE_MGT.MD:325-365](file://Readme's/USER_ROLE_MGT.MD#L325-L365)

## Dependency Analysis
- Owner and Admin UI routes depend on auth roles service for assignment/revocation and on deletion guards for privileged operations.
- Audit logging depends on comprehensive audit service and data change log models.
- Emergency access depends on datetime/timezone handling and audit service for revocation events.

```mermaid
graph LR
OR["owner/routes/role_management.py"] --> RS["auth/roles.py"]
AR["admin/owner/routes.py"] --> RS
AR --> DG["auth/deletion_guard.py"]
OR --> DG
RS --> AUD["audit/comprehensive_audit.py"]
AR --> AUD
EA["admin/models/emergency_access.py"] --> AUD
```

**Diagram sources**
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)

**Section sources**
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [roles.py:174-321](file://app/auth/roles.py#L174-L321)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)

## Performance Considerations
- Prefer service-layer role mutations to centralize validation, auditing, and cache invalidation.
- Avoid repeated database queries for role existence checks; leverage idempotent assignment.
- Batch operations should wrap multiple mutations in transactions to maintain consistency.
- Cache invalidation must be immediate and targeted to affected user sets to avoid broad invalidation storms.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Cannot revoke owner role: Ensure more than one owner exists before revoking.
- Privileged deletion required: For owner/super_admin roles, complete the privileged deletion flow before proceeding.
- Audit entries missing: Confirm AuditService calls are executed after successful mutations.
- Emergency access not expiring: Verify expires_at calculation and auto-expire checks.
- Break-glass procedure: Follow the documented steps to temporarily remove Owner MFA factors only when normal recovery is unavailable.

**Section sources**
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2227-2253](file://app/admin/owner/routes.py#L2227-L2253)
- [emergency_access.py:132-203](file://app/admin/models/emergency_access.py#L132-L203)
- [README.md:331-341](file://README.md#L331-L341)

## Conclusion
The system implements a clear role hierarchy and robust role mutation flows with strong audit trails and privileged deletion guards. To reach enterprise-grade resilience, adopt tenure-based protections, canary account monitoring, mandatory break-glass procedures with ticketing and time limits, and consistent permission cache invalidation. These enhancements will close identified gaps and align the platform with best practices used by large-scale platforms.

[No sources needed since this section summarizes without analyzing specific files]