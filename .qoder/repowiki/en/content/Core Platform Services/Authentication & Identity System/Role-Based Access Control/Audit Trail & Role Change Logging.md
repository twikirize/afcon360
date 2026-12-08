# Audit Trail & Role Change Logging

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [models.py](file://app/audit/models.py)
- [test_audit_log_import.py](file://tests/test_audit_log_import.py)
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
10. [Appendices](#appendices)

## Introduction
This document explains the audit trail that tracks role assignment and revocation changes. It covers how role mutations are recorded into both `data_change_logs` and `audit_logs`, how `_log_role_change` implements dual logging, what structured context is captured, and how to use the forensic capabilities for compliance and security reviews.

The system records:
- Who performed the change (`changed_by`).
- What changed (`assign_role` or `revoke_role`).
- Which user was affected (`user_id`).
- Which role was involved (`role_name`).
- When it happened (`created_at`).
- Optional extra context (`extra_data`).

It also shows how the canonical audit reader reconstructs old/new roles from the stored `changes` structure so admin surfaces can display a clear before/after view.

## Project Structure
Role mutation lives under the authentication module, while audit persistence lives under the audit module. The canonical audit model is imported lazily by the role module to avoid circular imports at startup.

```mermaid
graph TB
A["app/auth/roles.py<br/>assign_global_role / revoke_global_role"] --> B["_log_role_change"]
B --> C["DataChangeLog.log_change<br/>table data_change_logs"]
B --> D["AuditLog.log_instance<br/>table audit_logs"]
D --> E["app/audit/models.py<br/>AuditLog class"]
C --> F["app/audit/comprehensive_audit.py<br/>DataChangeLog class"]
G["app/audit/comprehensive_audit.py<br/>AuditService.get_role_management_audit_log"] --> E
```

**Diagram sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:727-809](file://app/audit/comprehensive_audit.py#L727-L809)
- [models.py:31-169](file://app/audit/models.py#L31-L169)

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [comprehensive_audit.py:1-823](file://app/audit/comprehensive_audit.py#L1-L823)
- [models.py:1-182](file://app/audit/models.py#L1-L182)

## Core Components
- Role mutation entry points:
  - `assign_global_role`: creates a global role assignment and logs an `assign_role` operation.
  - `revoke_global_role`: removes a global role assignment and logs a `revoke_role` operation.
- Dual audit writer:
  - `_log_role_change`: writes to `data_change_logs` and `audit_logs`.
- Canonical audit model:
  - `AuditLog` with `meta` JSON and read-only aliases such as `changes`, `target_type`, `target_id`, `actor`.
- Data change log:
  - `DataChangeLog` with sanitized `old_value`/`new_value` and `extra_data`.
- Admin query surface:
  - `AuditService.get_role_management_audit_log` reads both legacy meta keys and the canonical `changes` structure to present old/new roles.

**Section sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:727-809](file://app/audit/comprehensive_audit.py#L727-L809)
- [models.py:31-169](file://app/audit/models.py#L31-L169)

## Architecture Overview
The role mutation flow ensures two complementary trails:

- Forensic delta trail (`data_change_logs`):
  - Stores entity type, entity id, operation, sanitized old/new values, actor, and extra metadata.
- Canonical structured trail (`audit_logs`):
  - Stores action, target resource, actor, IP/user agent, and structured `meta` plus `changes`.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Roles as "assign_global_role / revoke_global_role"
participant Logger as "_log_role_change"
participant DCL as "DataChangeLog"
participant AL as "AuditLog"
participant DB as "Database"
Caller->>Roles : "Assign or revoke role"
Roles->>DB : "Persist UserRole / delete UserRole"
Roles->>Logger : "Log role change"
Logger->>DCL : "log_change(entity_type='user_role', operation, new_value={'role' : name}, changed_by, extra_data)"
DCL-->>DB : "INSERT data_change_logs"
Logger->>AL : "log_instance(action=operation, target=User, actor=User, changes={role : [old,new]}, meta=extra_data)"
AL-->>DB : "INSERT audit_logs"
Roles-->>Caller : "Return result"
```

**Diagram sources**
- [roles.py:168-271](file://app/auth/roles.py#L168-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [models.py:144-169](file://app/audit/models.py#L144-L169)

## Detailed Component Analysis

### Role Mutation Entry Points
- `assign_global_role(user_id, role_name, assigned_by_id)`:
  - Resolves the global role.
  - Creates a `UserRole` if not already assigned.
  - Calls `_log_role_change(operation="assign_role", extra_data={"action": "assign_global_role"})`.
- `revoke_global_role(user_id, role_name, revoked_by_id)`:
  - Guards against removing the last owner.
  - Deletes the `UserRole`.
  - Calls `_log_role_change(operation="revoke_role", extra_data={"action": "revoke_global_role"})`.

These functions ensure every mutation has a corresponding audit record even if the canonical audit write fails; the `data_change_logs` write is not wrapped in the try block that protects the canonical audit write.

**Section sources**
- [roles.py:168-211](file://app/auth/roles.py#L168-L211)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)

### _log_role_change Implementation
`_log_role_change` performs two writes:

- `data_change_logs`:
  - `entity_type = "user_role"`
  - `entity_id = str(user_id)`
  - `operation = "assign_role"` or `"revoke_role"`
  - `old_value = None`
  - `new_value = {"role": role_name}`
  - `changed_by`
  - `extra_data`
- `audit_logs`:
  - Uses `AuditLog.log_instance(...)` with:
    - `action = operation`
    - `target = User(user_id)`
    - `actor = User(changed_by)` when available
    - `changes = {"role": [old, new]}` where:
      - For `revoke_role`: `[role_name, None]`
      - For `assign_role`: `[None, role_name]`
    - `meta = extra_data`
    - `db_session=db.session`

If the canonical audit write raises an exception, it is logged as a warning but does not break the role mutation. The `data_change_logs` write happens first and outside the try block.

```mermaid
flowchart TD
Start(["_log_role_change"]) --> WriteDCL["Write data_change_logs<br/>entity_type=user_role<br/>operation=assign/revoke<br/>new_value={'role': name}"]
WriteDCL --> TryCanonical{"Try canonical AuditLog.write?"}
TryCanonical --> |Success| Done(["Done"])
TryCanonical --> |Exception| Warn["Log warning<br/>Do not break mutation"] --> Done
```

**Diagram sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

**Section sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)

### Structured Audit Context
The canonical audit entry stores rich context:

- `user_id`: actor performing the change.
- `resource_type`: derived from the target ORM class (e.g., `User`).
- `resource_id`: target user’s public id or numeric id.
- `ip_address` / `user_agent`: optional request context.
- `meta`: caller-provided structured details (for role changes, this is `extra_data`).
- `changes`: canonical diff field folded into `meta["changes"]`; for role changes it holds `{"role": [old, new]}`.

Read-time aliases provide ergonomic access:
- `actor` ↔ `user`
- `actor_id` ↔ `user_id`
- `target_type` ↔ `resource_type`
- `target_id` ↔ `resource_id`
- `changes` ↔ `meta["changes"]`
- `correlation_id` ↔ `meta["correlation_id"]`

**Section sources**
- [models.py:31-169](file://app/audit/models.py#L31-L169)

### Data Change Log Schema and Sanitization
`DataChangeLog.log_change` inserts into `data_change_logs` with:
- `public_id`
- `entity_type`
- `entity_id`
- `operation`
- `old_value`
- `new_value`
- `changed_by`
- `ip_address`
- `user_agent`
- `extra_data`

Sensitive fields are sanitized:
- Keys containing `password` or `secret` become `[REDACTED]`.
- Account numbers longer than four characters are truncated after the first four digits.

**Section sources**
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)

### Admin Query Surface for Role Changes
`AuditService.get_role_management_audit_log` reads `audit_logs` entries with actions including `role_change`, `assign_role`, and `revoke_role`. It reconstructs:

- Target user via:
  - Legacy `meta.target_user_id`, or
  - `resource_id` resolved by `public_id`, then numeric fallback.
- Performed-by user via:
  - `user_id`, or
  - `actor` alias.
- Old/new roles via:
  - Legacy `meta.old_role` / `meta.new_role`, or
  - Merged `meta.changes.role = [old, new]`.

This dual compatibility ensures both legacy writers and the canonical `changes` writer render correctly on admin surfaces.

**Section sources**
- [comprehensive_audit.py:727-809](file://app/audit/comprehensive_audit.py#L727-L809)

### Test Coverage for Role Change Logging
Tests verify:
- Successful construction and persistence of a role change audit entry.
- Correct mapping of `action`, `resource_type`, `resource_id`, `user_id`, and `meta` fields.
- Persistence failure handling returns `None` and triggers rollback.

**Section sources**
- [test_audit_log_import.py:52-97](file://tests/test_audit_log_import.py#L52-L97)

## Dependency Analysis
Key dependencies and coupling:

- `app/auth/roles.py` depends on:
  - `app.audit.comprehensive_audit.DataChangeLog`
  - `app.audit.models.AuditLog`
  - `app.identity.models.user.User`
- `app/audit/comprehensive_audit.py` defines:
  - `DataChangeLog`
  - `AuditService` (including role management readers)
- `app/audit/models.py` defines:
  - `AuditLog` with canonical writer methods and read-time aliases

```mermaid
classDiagram
class AuditLog {
+BigInteger user_id
+String action
+String resource_type
+String resource_id
+JSON meta
+log(...)
+log_instance(...)
+recent_audits(...)
+actor
+actor_id
+target_type
+target_id
+changes
+correlation_id
}
class DataChangeLog {
+String public_id
+String entity_type
+String entity_id
+String operation
+JSON old_value
+JSON new_value
+BigInteger changed_by
+String ip_address
+String user_agent
+JSON extra_data
+log_change(...)
}
class AuditService {
+financial(...)
+api_call(...)
+data_access(...)
+security(...)
+data_change(...)
+log_role_change(...)
+log_role_management_action(...)
+get_recent_role_changes(...)
+get_role_management_audit_log(...)
+moderator_view(...)
}
AuditService --> AuditLog : "reads/writes"
AuditService --> DataChangeLog : "reads/writes"
```

**Diagram sources**
- [models.py:31-182](file://app/audit/models.py#L31-L182)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)

**Section sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:524-823](file://app/audit/comprehensive_audit.py#L524-L823)
- [models.py:31-182](file://app/audit/models.py#L31-L182)

## Performance Considerations
- Direct INSERT for `DataChangeLog` avoids ORM autoflush warnings during flush events.
- `AuditLog.log()` does not commit; callers own transaction boundaries.
- Lazy imports prevent circular import overhead at module load time.
- Indexes on `data_change_logs` support queries by `entity_type`, `entity_id`, `changed_by`, and `created_at`.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Missing role seed:
  - If role resolution fails, run the role seeding command referenced by the role lookup helper.
- Last-owner protection:
  - Revoking the last owner role raises an error; add another owner first.
- Canonical audit write failures:
  - Warnings are logged; the `data_change_logs` row remains intact. Investigate database connectivity or schema mismatches.
- Inconsistent old/new roles in admin UI:
  - Ensure `changes.role` contains exactly two elements `[old, new]`. Legacy `meta.old_role`/`meta.new_role` are fallbacks.

**Section sources**
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:727-809](file://app/audit/comprehensive_audit.py#L727-L809)

## Conclusion
The audit trail for role assignments and revocations is implemented through a robust dual-write pattern:

- `data_change_logs` captures a forensic delta with sanitized values and extra context.
- `audit_logs` captures a canonical structured record with `meta` and `changes`, enabling reliable reconstruction of before/after state.

Admin surfaces read both legacy and canonical formats, ensuring backward compatibility while encouraging future writers to use the canonical `changes` structure.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Example Audit Log Queries and Reporting
Use these patterns to build compliance and security reports:

- Recent role changes:
  - Filter `audit_logs.action IN ('role_change', 'assign_role', 'revoke_role')`.
  - Order by `created_at DESC`.
  - Join or resolve `user_id` to actor and `resource_id` to target user.
- Reconstruct old/new roles:
  - Read `meta.old_role`/`meta.new_role` if present.
  - Otherwise parse `meta.changes.role` as `[old, new]`.
- Forensic delta trail:
  - Query `data_change_logs.entity_type = 'user_role'`.
  - Filter by `operation IN ('assign_role', 'revoke_role')`.
  - Use `changed_by`, `created_at`, and `extra_data` for attribution and context.
- Time-bounded reporting:
  - Add `created_at BETWEEN ...` filters for date ranges.
- Actor-centric reporting:
  - Filter by `audit_logs.user_id` or `data_change_logs.changed_by`.

[No sources needed since this section provides general guidance]