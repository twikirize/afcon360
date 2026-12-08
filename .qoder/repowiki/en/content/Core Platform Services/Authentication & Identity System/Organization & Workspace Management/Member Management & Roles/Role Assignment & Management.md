# Role Assignment & Management

<cite>
**Referenced Files in This Document**
- [organisation_member.py](file://app/identity/models/organisation_member.py)
- [roles_permission.py](file://app/identity/models/roles_permission.py)
- [organisation_role_provisioning.py](file://app/identity/services/organisation_role_provisioning.py)
- [organization_registration.py](file://app/identity/services/organization_registration.py)
- [roles.py](file://app/auth/roles.py)
- [test_assign_revoke_org_role.py](file://tests/test_assign_revoke_org_role.py)
- [test_organisation_role_provisioning.py](file://tests/test_organisation_role_provisioning.py)
- [test_org_permission_read_path.py](file://tests/test_org_permission_read_path.py)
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
This document explains the role assignment system for organizations, focusing on how roles are defined, provisioned, assigned to members, and resolved into effective permissions. It covers:
- The OrgUserRole model and its relationship to per-organization OrgRole definitions.
- How roles are assigned to organization members, including idempotent single-role assignment and patterns for multiple roles per member.
- The role template system that links org-specific roles to global templates from seed_roles.py.
- Permission resolution order, including direct permission overrides and special handling for org_owner.
- Validation, conflict resolution, and audit trails for role changes.
- Practical examples and diagrams derived from the codebase.

## Project Structure
The role assignment system spans models, services, and tests:
- Models define membership, org-scoped roles, role-permission links, and direct member permissions.
- Services provide provisioning of org roles from global templates and assignment/revoke operations.
- Tests validate boundary enforcement, idempotency, multi-role support, and permission read paths.

```mermaid
graph TB
subgraph "Identity Models"
OM["OrganisationMember"]
OUR["OrgUserRole"]
OR["OrgRole"]
ORP["OrgRolePermission"]
OMP["OrgMemberPermission"]
end
subgraph "Global Roles & Permissions"
R["Role (scope='org')"]
P["Permission"]
end
subgraph "Services"
PROV["provision_organisation_roles"]
ASSIGN["assign_org_role / revoke_org_role"]
REG["add_org_member"]
end
OM --> OUR
OUR --> OR
OR --> ORP
ORP --> P
OM --> OMP
OMP --> P
R --> P
PROV --> OR
PROV --> ORP
ASSIGN --> OUR
ASSIGN --> OR
REG --> OM
REG --> OUR
```

**Diagram sources**
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [roles_permission.py:32-71](file://app/identity/models/roles_permission.py#L32-L71)
- [organisation_role_provisioning.py:1-240](file://app/identity/services/organisation_role_provisioning.py#L1-L240)
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [organization_registration.py:282-312](file://app/identity/services/organization_registration.py#L282-L312)

**Section sources**
- [organisation_member.py:1-334](file://app/identity/models/organisation_member.py#L1-L334)
- [organisation_role_provisioning.py:1-240](file://app/identity/services/organisation_role_provisioning.py#L1-L240)
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [organization_registration.py:282-312](file://app/identity/services/organization_registration.py#L282-L312)

## Core Components
- OrganisationMember: Links a User to an Organisation and holds multiple role assignments and direct permission grants/denies.
- OrgUserRole: Assigns an OrgRole to an OrganisationMember; supports multiple roles per member within the same organisation.
- OrgRole: Per-organisation role definition created from global templates; stores template_name linking back to seed templates.
- OrgRolePermission: Many-to-many link between OrgRole and global Permission.
- OrgMemberPermission: Direct per-member grant or deny that overrides role-based permissions.
- Provisioning service: Creates OrgRole instances and copies permissions from global Role(scope="org") definitions.
- Assignment service: Resolves OrgRole per organisation, enforces boundaries, and creates idempotent assignments with audit logs.

Key responsibilities:
- Provisioning ensures org-scoped roles exist and have correct permission links without mutating global definitions.
- Assignment resolves the correct per-org OrgRole instance, validates ownership, and records who performed the action.
- Effective permissions combine role-based permissions with direct grants/denies and special org_owner behavior.

**Section sources**
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)
- [organisation_role_provisioning.py:1-240](file://app/identity/services/organisation_role_provisioning.py#L1-L240)
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)

## Architecture Overview
The architecture separates global role definitions from per-organization role instances and uses a strict permission chain:

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant Reg as "organization_registration.add_org_member"
participant Prov as "provision_organisation_roles"
participant Auth as "auth.roles.assign_org_role"
participant DB as "Database"
Admin->>Reg : Add user to org with role_name
Reg->>DB : Create OrganisationMember
Reg-->>Admin : Membership created
Admin->>Auth : assign_org_role(user_id, org_id, role_name)
Auth->>Prov : Provision OrgRole if missing (on-demand)
Prov->>DB : Create OrgRole + OrgRolePermission links
Auth->>DB : Resolve OrgRole by (org_id, name)
Auth->>DB : Create OrgUserRole (idempotent)
Auth-->>Admin : Assignment result + audit log
```

**Diagram sources**
- [organization_registration.py:282-312](file://app/identity/services/organization_registration.py#L282-L312)
- [organisation_role_provisioning.py:119-239](file://app/identity/services/organisation_role_provisioning.py#L119-L239)
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)

## Detailed Component Analysis

### OrgUserRole and OrgRole Relationship
- OrgUserRole.role_id references org_roles.id, not global roles.id.
- Each OrganisationMember can hold multiple OrgUserRole rows, enabling multiple roles per member within the same organisation.
- OrgRole stores template_name to link back to global templates from seed_roles.py.

```mermaid
classDiagram
class OrganisationMember {
+user_id
+organisation_id
+is_active
+meta
+effective_permissions() set[str]
+has_permission(permission_name) bool
}
class OrgUserRole {
+organisation_member_id
+role_id
+assigned_by
+assigned_at
}
class OrgRole {
+name
+organisation_id
+description
+template_name
+permission_names() set[str]
}
class OrgRolePermission {
+org_role_id
+permission_id
}
class OrgMemberPermission {
+member_id
+permission_id
+granted
+granted_by
+granted_at
}
OrganisationMember "1" o-- "*" OrgUserRole : "has many"
OrgUserRole "*" --> "1" OrgRole : "role_id -> org_roles.id"
OrgRole "1" o-- "*" OrgRolePermission : "links to permissions"
OrganisationMember "1" o-- "*" OrgMemberPermission : "direct grants/denies"
```

**Diagram sources**
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)

**Section sources**
- [organisation_member.py:166-262](file://app/identity/models/organisation_member.py#L166-L262)
- [organisation_member.py:269-334](file://app/identity/models/organisation_member.py#L269-L334)

### Role Template System and Provisioning
- Global Role(scope="org") defines permission sets via Permission names.
- Provisioning creates per-organisation OrgRole instances and copies permission links into OrgRolePermission.
- Provisioning is idempotent and atomic; it never mutates global Role/Permission definitions.

```mermaid
flowchart TD
Start(["Start provisioning"]) --> CheckOrg["Validate persisted Organisation"]
CheckOrg --> Templates["Load ORG_ROLE_TEMPLATES"]
Templates --> ForEach["For each template_name"]
ForEach --> ResolveGlobal["Resolve global Role(scope='org')"]
ResolveGlobal --> Found{"Global role exists?"}
Found -- No --> Skip["Log warning and skip template"]
Found -- Yes --> FindOrCreate["Find or create OrgRole (org_id, name)"]
FindOrCreate --> CopyPerms["Copy permission names to OrgRolePermission"]
CopyPerms --> Next["Next template"]
Skip --> Next
Next --> End(["Return results summary"])
```

**Diagram sources**
- [organisation_role_provisioning.py:119-239](file://app/identity/services/organisation_role_provisioning.py#L119-L239)

**Section sources**
- [organisation_role_provisioning.py:1-240](file://app/identity/services/organisation_role_provisioning.py#L1-L240)
- [test_organisation_role_provisioning.py:115-170](file://tests/test_organisation_role_provisioning.py#L115-L170)

### Role Assignment and Revoke Operations
- assign_org_role resolves the per-organisation OrgRole instance, enforces organisational boundary, and creates an idempotent OrgUserRole assignment.
- On-demand provisioning occurs when the requested OrgRole does not yet exist for the target organisation.
- revoke_org_role removes the OrgUserRole assignment and logs the action.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Auth as "auth.roles.assign_org_role"
participant Prov as "provision_organisation_roles"
participant DB as "Database"
Caller->>Auth : assign_org_role(user_id, org_id, role_name)
Auth->>DB : Lookup OrganisationMember(user_id, org_id)
Auth->>Prov : Provision OrgRole if missing (on-demand)
Auth->>DB : Resolve OrgRole(org_id, role_name)
Auth->>DB : Check existing OrgUserRole(member_id, role_id)
Auth->>DB : Create OrgUserRole (idempotent)
Auth-->>Caller : Return assignment + audit log
```

**Diagram sources**
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [organisation_role_provisioning.py:119-239](file://app/identity/services/organisation_role_provisioning.py#L119-L239)

**Section sources**
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [test_assign_revoke_org_role.py:153-255](file://tests/test_assign_revoke_org_role.py#L153-L255)

### Permission Resolution Order and Direct Overrides
- Effective permissions are computed per member:
  1. Role-based permissions from OrgRole → OrgRolePermission.
  2. Direct grants (OrgMemberPermission.granted = True).
  3. Direct denies (OrgMemberPermission.granted = False) remove permissions even if granted by roles.
- Special case: org_owner receives all org.* permissions unconditionally.

```mermaid
flowchart TD
Start(["Compute effective_permissions"]) --> RolePerms["Collect role-based permissions"]
RolePerms --> DirectGrants["Apply direct grants"]
DirectGrants --> DirectDenies["Apply direct denies (remove)"]
DirectDenies --> OwnerCheck{"Has org_owner role?"}
OwnerCheck -- Yes --> AddOrgPerms["Add all org.* permissions"]
OwnerCheck -- No --> Done(["Return final set"])
AddOrgPerms --> Done
```

**Diagram sources**
- [organisation_member.py:86-148](file://app/identity/models/organisation_member.py#L86-L148)

**Section sources**
- [organisation_member.py:86-148](file://app/identity/models/organisation_member.py#L86-L148)
- [test_org_permission_read_path.py:201-243](file://tests/test_org_permission_read_path.py#L201-L243)

### Bulk Assignment Patterns
- Multiple roles per member: Call assign_org_role once per role; the unique constraint prevents duplicates and returns existing assignments idempotently.
- Bulk provisioning: Use provision_organisation_roles with a subset of roles to pre-create OrgRole instances before assigning them.
- Registration helper: add_org_member creates membership and assigns a role; ensure OrgRole exists (via provisioning) before assignment.

Practical usage patterns:
- Pre-provision roles for an organisation using provision_organisation_roles(organisation, roles={"org_admin", "finance_manager"}).
- Assign multiple roles to a member by calling assign_org_role for each role_name.
- Validate that org_role_ids reference org_roles.id and not global roles.id.

**Section sources**
- [organisation_role_provisioning.py:119-239](file://app/identity/services/organisation_role_provisioning.py#L119-L239)
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [organization_registration.py:282-312](file://app/identity/services/organization_registration.py#L282-L312)
- [test_assign_revoke_org_role.py:227-255](file://tests/test_assign_revoke_org_role.py#L227-L255)

### Role Validation, Conflict Resolution, and Audit Trails
- Validation:
  - Organisation boundary enforced: OrgRole must belong to the target organisation; otherwise ValueError is raised.
  - FK invariant: OrgUserRole.role_id always references org_roles.id; tests verify no cross-reference to global roles.id.
- Conflict resolution:
  - Idempotent assignment: Duplicate assignments return existing OrgUserRole without creating duplicates.
  - Direct denies override role-based permissions; use sparingly for exceptional cases.
- Audit trails:
  - Assignment and revocation log structured events with user_id, org_id, org_role_id, role_name, and actor IDs.

**Section sources**
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [test_assign_revoke_org_role.py:153-255](file://tests/test_assign_revoke_org_role.py#L153-L255)
- [test_org_permission_read_path.py:201-243](file://tests/test_org_permission_read_path.py#L201-L243)

## Dependency Analysis
The system has clear separation between global role definitions and per-organization role instances, with explicit permission linkage.

```mermaid
graph LR
R["Role (scope='org')"] --> P["Permission"]
OR["OrgRole"] --> ORP["OrgRolePermission"]
ORP --> P
OM["OrganisationMember"] --> OUR["OrgUserRole"]
OUR --> OR
OM --> OMP["OrgMemberPermission"]
OMP --> P
```

**Diagram sources**
- [roles_permission.py:32-71](file://app/identity/models/roles_permission.py#L32-L71)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)

**Section sources**
- [roles_permission.py:32-71](file://app/identity/models/roles_permission.py#L32-L71)
- [organisation_member.py:38-334](file://app/identity/models/organisation_member.py#L38-L334)

## Performance Considerations
- Avoid lazy-loading relationships in hot paths; models query directly by FK to prevent N+1 queries.
- Cache effective_permissions per member and invalidate after role/permission changes.
- Provisioning runs atomically; prefer commit=False when invoked inside an outer transaction to avoid premature commits.
- Use bulk provisioning with a subset of roles to minimize unnecessary work during on-demand assignment.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- OrgRole not found during assignment:
  - Ensure provision_organisation_roles has been called for the target organisation or rely on on-demand provisioning in assign_org_role.
- Cross-organisation role misuse:
  - Verify that OrgRole belongs to the target organisation; assignment raises ValueError if mismatched.
- Permission not resolving:
  - Confirm that OrgRolePermission links exist for the OrgRole and that Permission names match global definitions.
- Direct deny unexpectedly removing permission:
  - Review OrgMemberPermission entries; direct denies override role-based permissions.

**Section sources**
- [roles.py:400-548](file://app/auth/roles.py#L400-L548)
- [organisation_member.py:86-148](file://app/identity/models/organisation_member.py#L86-L148)
- [test_org_permission_read_path.py:201-243](file://tests/test_org_permission_read_path.py#L201-L243)

## Conclusion
The role assignment system cleanly separates global role definitions from per-organization role instances, ensuring strong organizational boundaries and predictable permission resolution. Provisioning is idempotent and atomic, assignment is safe and auditable, and effective permissions combine role-based grants with direct overrides while honoring org_owner privileges. Following the patterns described here enables robust, scalable role management across organizations.