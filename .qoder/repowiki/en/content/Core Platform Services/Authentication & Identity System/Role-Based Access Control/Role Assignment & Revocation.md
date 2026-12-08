# Role Assignment & Revocation

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [user.py](file://app/identity/models/user.py)
- [role_management.py](file://app/owner/routes/role_management.py)
- [routes.py](file://app/admin/owner/routes.py)
- [deletion_guard.py](file://app/auth/deletion_guard.py)
- [test_assign_revoke_org_role.py](file://tests/test_assign_revoke_org_role.py)
- [test_organisation_role_provisioning.py](file://tests/test_organisation_role_provisioning.py)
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
This document explains the role assignment and revocation operations used by the platform. It focuses on:
- Platform-wide roles through `assign_global_role` and `revoke_global_role`.
- Organization-scoped roles through `assign_org_role` and `revoke_org_role`.
- Idempotency guarantees, audit logging, transaction boundaries, error handling, and security guards such as preventing owner revocation from the last remaining owner.
- Practical workflows, common use cases, and troubleshooting guidance for failed assignments.

The implementation is centralized in the role service module, with tests validating idempotency, organization isolation, on-demand provisioning, and FK integrity.

## Project Structure
Role mutation logic lives under the authentication subsystem and integrates with identity models and audit services.

```mermaid
graph TB
subgraph "Auth Layer"
R["app/auth/roles.py"]
DG["app/auth/deletion_guard.py"]
end
subgraph "Identity Models"
U["app/identity/models/user.py"]
OM["app/identity/models/organisation_member.py"]
end
subgraph "Audit"
CA["app/audit/comprehensive_audit.py"]
AM["app/audit/models.py"]
end
subgraph "Admin UI"
RM["app/owner/routes/role_management.py"]
AR["app/admin/owner/routes.py"]
end
R --> U
R --> OM
R --> DG
R --> CA
R --> AM
RM --> R
AR --> R
```

**Diagram sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)
- [user.py:611-679](file://app/identity/models/user.py#L611-L679)
- [comprehensive_audit.py:634-823](file://app/audit/comprehensive_audit.py#L634-L823)
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2251-2269](file://app/admin/owner/routes.py#L2251-L2269)

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)

## Core Components
- Global role assignment and revocation operate against `UserRole` rows tied to global `Role` definitions.
- Organization role assignment and revocation operate against `OrgUserRole` rows tied to per-organization `OrgRole` instances.
- All mutations are wrapped in explicit transactions and emit structured audit records.
- Security guards prevent unsafe revocations, including removing the last remaining platform owner.

Key responsibilities:
- Validate inputs and resolve roles safely.
- Enforce membership and organization boundaries.
- Provide idempotent assignment and safe revocation.
- Log changes to both forensic and canonical audit trails.

**Section sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles.py:340-547](file://app/auth/roles.py#L340-L547)

## Architecture Overview
The role service exposes four primary functions that integrate with identity models, deletion guards, and audit services.

```mermaid
sequenceDiagram
participant Admin as "Admin UI / Service"
participant Roles as "roles.py"
participant DB as "Database"
participant Audit as "Audit Services"
Admin->>Roles : assign_global_role(user_id, role_name, assigned_by_id)
Roles->>DB : Resolve global Role
alt Already assigned
Roles-->>Admin : Existing UserRole
else New assignment
Roles->>DB : Begin transaction
Roles->>DB : Insert UserRole
Roles->>Audit : _log_role_change(assign_role)
Roles-->>Admin : New UserRole
end
Admin->>Roles : revoke_global_role(user_id, role_name, revoked_by_id)
Roles->>DB : Resolve global Role
alt Last owner guard
Roles-->>Admin : ValueError (cannot revoke last owner)
else Not assigned
Roles-->>Admin : False
else Valid revocation
Roles->>DB : Begin transaction
Roles->>Roles : authorize_deletion()
Roles->>DB : Delete UserRole
Roles->>Audit : _log_role_change(revoke_role)
Roles-->>Admin : True
end
```

**Diagram sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)

## Detailed Component Analysis

### Global Role Assignment: `assign_global_role`
- Resolves a global `Role` by name and scope.
- Returns an existing `UserRole` if already assigned (idempotent).
- Creates a new `UserRole` inside a transaction and logs the change.

Behavior highlights:
- Input validation: raises `ValueError` when the global role does not exist.
- Idempotency: duplicate calls return the same row without duplication.
- Transaction boundary: insert and audit log occur within a single transaction.
- Audit logging: writes to both DataChangeLog and canonical AuditLog.

```mermaid
flowchart TD
Start(["Call assign_global_role"]) --> Resolve["Resolve global Role by name"]
Resolve --> Exists{"UserRole exists?"}
Exists --> |Yes| ReturnExisting["Return existing UserRole"]
Exists --> |No| TxnBegin["Begin transaction"]
TxnBegin --> Insert["Insert UserRole"]
Insert --> Audit["_log_role_change(assign_role)"]
Audit --> Commit["Commit transaction"]
Commit --> ReturnNew["Return new UserRole"]
```

**Diagram sources**
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

**Section sources**
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

### Global Role Revocation: `revoke_global_role`
- Guards revocation of the `owner` role from the last remaining owner.
- Returns `False` if the user does not hold the role.
- Uses deletion authorization to allow hard delete via database trigger.
- Logs the revocation to both audit trails.

Security and safety:
- Owner guard: prevents leaving the platform without any owner.
- Deletion guard: sets session flag required by the database trigger for hard deletes.
- Transaction boundary: delete and audit log occur atomically.

```mermaid
flowchart TD
Start(["Call revoke_global_role"]) --> Resolve["Resolve global Role by name"]
Resolve --> OwnerGuard{"Role is 'owner'?"}
OwnerGuard --> |Yes| CountOwners["Count owners"]
CountOwners --> EnoughOwners{"More than one owner?"}
EnoughOwners --> |No| Deny["Raise ValueError"]
EnoughOwners --> |Yes| CheckAssignment["Check UserRole exists"]
OwnerGuard --> |No| CheckAssignment
CheckAssignment --> Found{"Found UserRole?"}
Found --> |No| ReturnFalse["Return False"]
Found --> |Yes| TxnBegin["Begin transaction"]
TxnBegin --> Authorize["authorize_deletion(session)"]
Authorize --> Delete["Delete UserRole"]
Delete --> Audit["_log_role_change(revoke_role)"]
Audit --> Commit["Commit transaction"]
Commit --> ReturnTrue["Return True"]
```

**Diagram sources**
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)

**Section sources**
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)

### Organization Role Assignment: `assign_org_role`
- Validates that the user is a member of the target organization.
- Resolves the per-organization `OrgRole` instance; provisions it on demand if missing.
- Enforces organization boundary: the resolved `OrgRole` must belong to the requested organization.
- Idempotent: returns existing `OrgUserRole` if already assigned.
- Logs successful assignment at INFO level.

On-demand provisioning:
- If the requested org role template has not been provisioned for the organization, provisioning is triggered for that specific role.
- After provisioning, the function re-resolves the `OrgRole` before creating the assignment.

```mermaid
flowchart TD
Start(["Call assign_org_role"]) --> MemberCheck{"User is member of org?"}
MemberCheck --> |No| RaiseMember["Raise ValueError"]
MemberCheck --> |Yes| ResolveOrgRole["Resolve OrgRole by (org_id, name)"]
ResolveOrgRole --> Provisioned{"OrgRole exists?"}
Provisioned --> |No| Provision["provision_organisation_roles(org, {name})"]
Provision --> ReResolve["Re-resolve OrgRole"]
ReResolve --> BoundaryCheck["Ensure OrgRole belongs to org"]
Provisioned --> |Yes| BoundaryCheck
BoundaryCheck --> AssignExists{"OrgUserRole exists?"}
AssignExists --> |Yes| ReturnExisting["Return existing OrgUserRole"]
AssignExists --> |No| TxnBegin["Begin transaction"]
TxnBegin --> Insert["Insert OrgUserRole"]
Insert --> LogInfo["log.info('org_role_assigned')"]
LogInfo --> Commit["Commit transaction"]
Commit --> ReturnNew["Return new OrgUserRole"]
```

**Diagram sources**
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)

**Section sources**
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [test_assign_revoke_org_role.py:115-187](file://tests/test_assign_revoke_org_role.py#L115-L187)
- [test_assign_revoke_org_role.py:194-220](file://tests/test_assign_revoke_org_role.py#L194-L220)
- [test_assign_revoke_org_role.py:248-260](file://tests/test_assign_revoke_org_role.py#L248-L260)
- [test_assign_revoke_org_role.py:267-273](file://tests/test_assign_revoke_org_role.py#L267-L273)
- [test_assign_revoke_org_role.py:280-293](file://tests/test_assign_revoke_org_role.py#L280-L293)

### Organization Role Revocation: `revoke_org_role`
- Validates membership and resolves the per-organization `OrgRole`.
- Enforces organization boundary for the resolved role.
- Returns `False` if no assignment exists or the role was not provisioned.
- Deletes the `OrgUserRole` inside a transaction and logs the revocation.

```mermaid
flowchart TD
Start(["Call revoke_org_role"]) --> MemberCheck{"User is member of org?"}
MemberCheck --> |No| ReturnFalse["Return False"]
MemberCheck --> |Yes| ResolveOrgRole["Resolve OrgRole by (org_id, name)"]
ResolveOrgRole --> Exists{"OrgRole exists?"}
Exists --> |No| ReturnFalse
Exists --> |Yes| BoundaryCheck["Ensure OrgRole belongs to org"]
BoundaryCheck --> FindAssignment["Find OrgUserRole"]
FindAssignment --> Found{"Found assignment?"}
Found --> |No| ReturnFalse
Found --> |Yes| TxnBegin["Begin transaction"]
TxnBegin --> Delete["Delete OrgUserRole"]
Delete --> LogInfo["log.info('org_role_revoked')"]
LogInfo --> Commit["Commit transaction"]
Commit --> ReturnTrue["Return True"]
```

**Diagram sources**
- [roles.py:468-547](file://app/auth/roles.py#L468-L547)

**Section sources**
- [roles.py:468-547](file://app/auth/roles.py#L468-L547)
- [test_assign_revoke_org_role.py:317-381](file://tests/test_assign_revoke_org_role.py#L317-L381)

### Audit Logging for Role Changes
- `_log_role_change` writes to:
  - Forensic trail via `DataChangeLog.log_change`.
  - Canonical trail via `AuditLog.log_instance`, using instance-based writer.
- Failures in canonical audit writing are logged but do not break the role mutation.
- The admin role-audit page reads these canonical entries.

```mermaid
flowchart TD
Start(["_log_role_change"]) --> WriteForensic["Write DataChangeLog"]
WriteForensic --> LoadUsers["Load target_user and actor"]
LoadUsers --> BuildChanges["Build changes dict"]
BuildChanges --> WriteCanonical["AuditLog.log_instance(...)"]
WriteCanonical --> Success{"Success?"}
Success --> |Yes| Done(["Done"])
Success --> |No| Warn["log.warning('Canonical audit write failed...')"]
Warn --> Done
```

**Diagram sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:634-823](file://app/audit/comprehensive_audit.py#L634-L823)

**Section sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:634-823](file://app/audit/comprehensive_audit.py#L634-L823)
- [user.py:611-679](file://app/identity/models/user.py#L611-L679)

### Security Guards and Deletion Authorization
- Global role revocation protects the last remaining platform owner.
- Hard deletes require the authorized-deletion session flag set by `authorize_deletion`.
- For privileged deletions (e.g., owner/super_admin), additional verification may be required via `authorize_privileged_deletion_from_form`.

```mermaid
classDiagram
class RolesService {
+assign_global_role(user_id, role_name, assigned_by_id)
+revoke_global_role(user_id, role_name, revoked_by_id)
+assign_org_role(user_id, org_id, role_name, assigned_by_id)
+revoke_org_role(user_id, org_id, role_name, revoked_by_id)
-_get_role(name, scope)
-_log_role_change(user_id, role_name, operation, changed_by, extra_data)
}
class DeletionGuard {
+authorize_deletion(session, actor)
+verify_privileged_actor(session, actor, password)
+require_owner_otp(session, otp)
+authorize_privileged_deletion(session, actor, password, otp)
+authorize_privileged_deletion_from_form(session, actor)
}
class AuditService {
+data_change(entity_type, entity_id, operation, old_value, new_value, changed_by, extra_data)
+log_instance(action, target, actor, changes, meta, db_session)
}
RolesService --> DeletionGuard : "uses for hard delete"
RolesService --> AuditService : "writes audit records"
```

**Diagram sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)
- [comprehensive_audit.py:634-823](file://app/audit/comprehensive_audit.py#L634-L823)

**Section sources**
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)
- [role_management.py:253-277](file://app/owner/routes/role_management.py#L253-L277)
- [routes.py:2251-2269](file://app/admin/owner/routes.py#L2251-L2269)

## Dependency Analysis
- `assign_global_role` and `revoke_global_role` depend on:
  - Global `Role` resolution.
  - `UserRole` persistence.
  - `db_transaction` for atomicity.
  - `_log_role_change` for dual audit trails.
  - `authorize_deletion` for hard-delete permission.
- `assign_org_role` and `revoke_org_role` depend on:
  - `OrganisationMember` membership validation.
  - Per-organization `OrgRole` resolution and optional provisioning.
  - `OrgUserRole` persistence.
  - Structured logging for org role events.

```mermaid
graph LR
A["assign_global_role"] --> B["Global Role lookup"]
A --> C["UserRole table"]
A --> D["db_transaction"]
A --> E["_log_role_change"]
F["revoke_global_role"] --> B
F --> C
F --> D
F --> E
F --> G["authorize_deletion"]
H["assign_org_role"] --> I["OrganisationMember check"]
H --> J["OrgRole resolution"]
H --> K["provision_organisation_roles"]
H --> L["OrgUserRole table"]
H --> M["log.info('org_role_assigned')"]
N["revoke_org_role"] --> I
N --> J
N --> L
N --> O["log.info('org_role_revoked')"]
```

**Diagram sources**
- [roles.py:168-547](file://app/auth/roles.py#L168-L547)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)

**Section sources**
- [roles.py:168-547](file://app/auth/roles.py#L168-L547)

## Performance Considerations
- Lookups are filtered by primary keys and scoped names, minimizing index scans.
- Idempotent checks avoid redundant inserts.
- On-demand provisioning creates only the requested role template, reducing overhead.
- Audit writes are decoupled from core mutation success where possible; canonical audit failures are logged but do not abort role mutations.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Role not found during global assignment or revocation:
  - Cause: Missing seeded global role.
  - Resolution: Seed roles using the documented seed command referenced by the role helper.
  - Evidence: Helper raises `ValueError` when role is missing.

- User is not a member of the organization:
  - Cause: Attempting to assign or revoke an org role without membership.
  - Resolution: Add the user as an organization member first.
  - Behavior: `assign_org_role` raises `ValueError`; `revoke_org_role` returns `False`.

- Organization role not provisioned:
  - Cause: No `OrgRole` instance exists for the requested role.
  - Resolution: `assign_org_role` provisions on demand; `revoke_org_role` returns `False` if unprovisioned.
  - Validation: Tests assert provisioning behavior and idempotency.

- Cannot revoke owner role from the last remaining owner:
  - Cause: Safety guard prevents leaving the platform without any owner.
  - Resolution: Ensure at least two owners exist before revoking.
  - Behavior: `revoke_global_role` raises `ValueError`.

- Hard delete blocked by database trigger:
  - Cause: Deletion requires authorized-deletion session flag.
  - Resolution: Use `authorize_deletion` within the transaction; privileged flows may require OTP verification.
  - Evidence: Deletion guard sets session flag and validates privileged actors.

- Audit entry missing:
  - Cause: Canonical audit write failure.
  - Resolution: Check warnings logged by `_log_role_change`; forensic trail still written.
  - Evidence: Warning message includes operation and user ID.

**Section sources**
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [roles.py:468-547](file://app/auth/roles.py#L468-L547)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [deletion_guard.py:181-221](file://app/auth/deletion_guard.py#L181-L221)
- [test_assign_revoke_org_role.py:115-187](file://tests/test_assign_revoke_org_role.py#L115-L187)
- [test_assign_revoke_org_role.py:248-273](file://tests/test_assign_revoke_org_role.py#L248-L273)
- [test_assign_revoke_org_role.py:317-381](file://tests/test_assign_revoke_org_role.py#L317-L381)

## Conclusion
The role assignment and revocation system provides robust, auditable, and secure operations for both platform-wide and organization-scoped roles. Key properties include:
- Idempotent assignments that avoid duplicates.
- Safe revocations with ownership protection and deletion authorization.
- Clear transaction boundaries ensuring atomicity.
- Dual audit trails for forensic and canonical compliance.
- On-demand provisioning for organization roles with strict boundary enforcement.

These behaviors are validated by focused tests covering membership validation, provisioning, idempotency, and FK integrity.

[No sources needed since this section summarizes without analyzing specific files]