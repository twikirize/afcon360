# Member Management & Roles

<cite>
**Referenced Files in This Document**
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/auth/roles.py](file://app/auth/roles.py)
- [app/identity/models/organisation_member.py](file://app/identity/models/organisation_member.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)
- [app/admin/route_modules/org_admin.py](file://app/admin/route_modules/org_admin.py)
- [app/audit/comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [tests/test_org_admin_remediation_http.py](file://tests/test_org_admin_remediation_http.py)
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
This document explains organization membership management and role assignment across the platform. It covers the membership lifecycle (invitation, acceptance, role assignment, removal), the role-based access control model with predefined roles and custom role definitions, permission inheritance, role scoping, and cross-role authorization checks. Practical workflows for member invitations, bulk role assignments, and permission auditing are included, along with state management, activity tracking, compliance considerations, API endpoints, and integration patterns with external identity systems.

## Project Structure
Organization membership and roles span several modules:
- Identity routes expose HTTP endpoints for managing members, changing roles, removing members, and organization settings.
- Organization permission services implement RBAC checks, role resolution, and hierarchy helpers.
- Registration service creates memberships and assigns per-organization roles.
- Auth roles module provides global and organization-scoped role assignment utilities and audit logging.
- Models define membership, role assignments, and direct permissions.
- Admin route modules provide administrative operations for org members.
- Audit utilities record role changes and support compliance reporting.
- Forms define canonical role choices used by UIs.
- Tests validate gates, escalation prevention, owner immutability, and self-leave behavior.

```mermaid
graph TB
Client["Client / Admin UI"] --> Routes["Identity Routes<br/>org_bp"]
Routes --> RegSvc["Organization Registration Service"]
Routes --> PermSvc["Organization Permission Service"]
Routes --> AuthRoles["Auth Roles Module"]
RegSvc --> Models["OrganisationMember / OrgUserRole / OrgMemberPermission"]
AuthRoles --> Models
PermSvc --> Models
AdminRoutes["Admin Route Modules"] --> Models
Audit["Comprehensive Audit"] --> Models
```

**Diagram sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)
- [app/admin/route_modules/org_admin.py:295-307](file://app/admin/route_modules/org_admin.py#L295-L307)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)
- [app/admin/route_modules/org_admin.py:295-307](file://app/admin/route_modules/org_admin.py#L295-L307)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

## Core Components
- Membership model and relationships:
  - OrganisationMember links users to organizations and tracks active/deleted states.
  - OrgUserRole binds a member to an organization-scoped OrgRole instance.
  - OrgMemberPermission allows direct per-member permission overrides.
- Role resolution and permissions:
  - OrganizationPermissionService resolves effective roles and permissions from assignments or legacy fallbacks.
  - Predefined roles include org_owner, org_admin, org_manager, staff roles, viewer, guest; custom roles can be defined via organization-scoped OrgRole instances.
- Assignment and revocation:
  - assign_org_role ensures membership exists, provisions per-org roles if needed, enforces organizational boundaries, and records audit logs.
  - revoke_role removes global roles with safeguards against stripping the last owner.
- Lifecycle endpoints:
  - Add member, change role, remove member, and settings endpoints enforce gates and protections.

**Section sources**
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/auth/roles.py:230-429](file://app/auth/roles.py#L230-L429)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)

## Architecture Overview
The system uses a layered approach:
- HTTP layer (routes) validates requests, enforces membership context, and delegates to services.
- Services encapsulate business logic for membership creation, role assignment, and permission checks.
- Models persist membership, role assignments, and permissions.
- Audit subsystem records changes for compliance and forensics.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant Routes as "Identity Routes"
participant RegSvc as "Registration Service"
participant PermSvc as "Permission Service"
participant DB as "Database"
participant Audit as "Audit System"
Admin->>Routes : POST add member / change role / remove
Routes->>RegSvc : add_org_member(...)
RegSvc->>DB : create OrganisationMember + OrgUserRole
Routes->>PermSvc : has_permission(...)
PermSvc->>DB : resolve membership + roles
Routes->>Audit : log_instance(...)
DB-->>Routes : success
Routes-->>Admin : redirect / JSON response
```

**Diagram sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

## Detailed Component Analysis

### Membership Lifecycle: Invitation, Acceptance, Role Assignment, Removal
- Invitation and acceptance:
  - The invitation workflow is gated by organization settings allowing invites.
  - Acceptance typically involves creating an OrganisationMember and assigning an initial role.
- Role assignment:
  - assign_org_role enforces membership existence, provisions per-org roles on demand, and records audit entries.
  - Idempotency prevents duplicate assignments.
- Removal:
  - Remove endpoint performs soft-delete, purges role assignments and direct permissions, and protects org_owner from removal.
  - Self-leave is allowed for non-owner members.

```mermaid
flowchart TD
Start(["Start"]) --> Invite["Invite Member<br/>Check allow_member_invites"]
Invite --> CreateMembership["Create OrganisationMember"]
CreateMembership --> AssignRole["Assign OrgRole via assign_org_role"]
AssignRole --> AuditLog["Record assign_role audit"]
AuditLog --> Active["Member Active"]
Active --> ChangeRole{"Change Role?"}
ChangeRole --> |Yes| UpdateRole["Update OrgUserRole"]
UpdateRole --> AuditLog2["Record role_change audit"]
AuditLog2 --> Active
ChangeRole --> |No| RemoveCheck{"Remove or Leave?"}
RemoveCheck --> |Self-Leave| SoftDelete["Soft-delete membership"]
SoftDelete --> Purge["Purge OrgUserRole + OrgMemberPermission"]
Purge --> End(["End"])
RemoveCheck --> |Org Admin Remove| ProtectOwner{"Target is Owner?"}
ProtectOwner --> |Yes| Deny["Deny removal"]
Deny --> End
ProtectOwner --> |No| SoftDelete
```

**Diagram sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)

### Role-Based Access Control: Predefined Roles and Custom Definitions
- Predefined roles:
  - org_owner, org_admin, org_manager, dispatcher, project_manager, finance_manager, transport_manager, hr_manager, org_member, org_guest.
- Custom roles:
  - Organization-scoped OrgRole instances can be provisioned and referenced by name.
- Permission mapping:
  - get_role_permissions maps roles to canonical permission names.
  - Effective permissions derive from assigned roles and optional direct overrides.

```mermaid
classDiagram
class OrganisationMember {
+id
+user_id
+organisation_id
+is_active
+is_deleted
+has_permission(permission)
+effective_permissions
}
class OrgUserRole {
+id
+organisation_member_id
+role_id
+assigned_by
}
class OrgMemberPermission {
+id
+member_id
+permission
}
class OrgRole {
+id
+organisation_id
+name
}
OrganisationMember "1" o-- "*" OrgUserRole : "assigns"
OrgUserRole "*" o-- "1" OrgRole : "references"
OrganisationMember "1" o-- "*" OrgMemberPermission : "overrides"
```

**Diagram sources**
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)

**Section sources**
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)

### Permission Inheritance, Role Scoping, and Cross-Role Authorization Checks
- Inheritance:
  - Permissions are inherited through assigned roles; direct overrides extend capabilities.
- Scoping:
  - OrgRole instances are scoped to specific organisations; cross-org references are rejected.
- Authorization checks:
  - OrganizationPermissionService provides granular checks (e.g., manage staff, events, accommodation, transport, tourism, wallet, reports, settings).
  - Hierarchy helpers determine owner/admin/manager status and guard add/remove operations.

```mermaid
flowchart TD
CheckStart["Authorization Check"] --> ResolveMembership["Resolve OrganisationMember"]
ResolveMembership --> ResolveRoles["Resolve OrgUserRole assignments"]
ResolveRoles --> MapPermissions["Map to canonical permissions"]
MapPermissions --> ApplyOverrides["Apply direct permission overrides"]
ApplyOverrides --> Decision{"Has required permission?"}
Decision --> |Yes| Allow["Allow action"]
Decision --> |No| Deny["Deny action"]
```

**Diagram sources**
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/identity/models/organisation_member.py:38-299](file://app/identity/models/organisation_member.py#L38-L299)

**Section sources**
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)

### API Endpoints for Membership Operations
- Change role:
  - Endpoint updates OrgUserRole and invalidates caches; logs errors and redirects.
- Remove member:
  - Endpoint enforces org.members.manage or self-leave, protects org_owner, purges residual authority, and performs soft-delete.
- Settings:
  - Endpoint manages organization-level flags including allow_member_invites and KYC configuration.

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant Routes as "Identity Routes"
participant DB as "Database"
participant Cache as "Permission Cache"
Admin->>Routes : POST change role
Routes->>DB : update OrgUserRole
Routes->>Cache : invalidate_permission_cache()
Routes-->>Admin : redirect to members page
Admin->>Routes : POST remove member
Routes->>DB : purge OrgUserRole + OrgMemberPermission
Routes->>DB : soft-delete membership
Routes->>Cache : invalidate_permission_cache()
Routes-->>Admin : redirect to members page
```

**Diagram sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)

### Integration Patterns with External Identity Systems
- External identities can be linked to local users before membership creation.
- Membership creation accepts user identifiers and associates them with organisation memberships.
- Role provisioning relies on per-organization OrgRole instances; ensure external systems supply canonical role names that match provisioned templates.

[No sources needed since this section provides general guidance]

### Practical Examples: Invitation Workflows, Bulk Assignments, Permission Auditing
- Invitation workflow:
  - Validate allow_member_invites setting, create membership, assign initial role, record audit entry.
- Bulk role assignments:
  - Iterate over target members and call assign_org_role per assignment; rely on idempotency and unique constraints.
- Permission auditing:
  - Use comprehensive audit utilities to query role_change, assign_role, revoke_role actions for compliance reports.

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/auth/roles.py:230-429](file://app/auth/roles.py#L230-L429)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

## Dependency Analysis
Key dependencies:
- Identity routes depend on registration service, permission service, and auth roles module.
- Registration service depends on models for membership and role assignments.
- Permission service depends on models and role-to-permission mappings.
- Audit subsystem depends on data change logs and audit log writers.

```mermaid
graph TB
Routes["Identity Routes"] --> RegSvc["Registration Service"]
Routes --> PermSvc["Permission Service"]
Routes --> AuthRoles["Auth Roles Module"]
RegSvc --> Models["Models"]
PermSvc --> Models
AuthRoles --> Models
Audit["Audit System"] --> Models
```

**Diagram sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/identity/services/organization_registration.py:282-338](file://app/identity/services/organization_registration.py#L282-L338)
- [app/identity/services/organization_permissions.py:15-200](file://app/identity/services/organization_permissions.py#L15-L200)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

## Performance Considerations
- Membership queries filter by active and non-deleted states to reduce result sets.
- Permission resolution prefers cached effective permissions when available.
- Role assignment is idempotent to avoid redundant writes.
- Audit writes are decoupled where possible to prevent blocking critical paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Cannot remove org_owner:
  - The system explicitly protects org_owner from removal; only self-removal is permitted.
- Role not found during assignment:
  - Ensure per-organization OrgRole instances are provisioned; assign_org_role provisions on demand but requires valid role names.
- Permission cache stale after role changes:
  - Invalidate permission cache after role updates to reflect new effective permissions.
- Audit gaps:
  - Verify audit logging calls for assign_role and revoke_role; check comprehensive audit queries for role_change actions.

**Section sources**
- [app/identity/routes.py:580-668](file://app/identity/routes.py#L580-L668)
- [app/auth/roles.py:340-429](file://app/auth/roles.py#L340-L429)
- [app/audit/comprehensive_audit.py:702-735](file://app/audit/comprehensive_audit.py#L702-L735)

## Conclusion
Organization membership and roles are implemented with clear separation of concerns: routes handle HTTP gating, services encapsulate business logic, models persist relationships, and audit captures compliance-critical changes. Predefined and custom roles enable flexible scoping, while permission inheritance and direct overrides provide fine-grained control. The documented workflows, endpoints, and troubleshooting guidance support robust operational management and secure integration with external identity systems.