# Role-Based Access Control (RBAC)

<cite>
**Referenced Files in This Document**
- [roles.py](file://app/auth/roles.py)
- [decorators.py](file://app/auth/decorators.py)
- [policy.py](file://app/auth/policy.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [seed_roles.py](file://scripts/seed_roles.py)
- [admin_decorators.py](file://app/admin/decorators.py)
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
This document explains the role-based access control system, including role hierarchy, permission inheritance, and policy evaluation. It covers role assignment workflows, permission checking decorators, dynamic authorization, built-in roles, custom role creation, organization-specific permissions, role switching, audit logging for access changes, and troubleshooting guidance. The goal is to make the RBAC system understandable and usable by both technical and non-technical readers.

## Project Structure
The RBAC implementation spans several modules:
- Role definitions and assignment/revoke utilities live under app/auth/roles.py.
- Route-level authorization decorators are defined in app/auth/decorators.py.
- Centralized policy evaluation is implemented in app/auth/policy.py.
- Audit logging for role changes is handled in app/audit/comprehensive_audit.py.
- Seed script for provisioning roles and permissions is scripts/seed_roles.py.
- Admin emergency access decorators are provided in app/admin/decorators.py.

```mermaid
graph TB
subgraph "Auth"
R["app/auth/roles.py"]
D["app/auth/decorators.py"]
P["app/auth/policy.py"]
end
subgraph "Audit"
A["app/audit/comprehensive_audit.py"]
end
subgraph "Admin"
AD["app/admin/decorators.py"]
end
S["scripts/seed_roles.py"]
D --> P
D --> R
R --> A
AD --> D
S --> R
```

**Diagram sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Core Components
- Role constants and mappings: Global and organization-scoped role names and their associated permissions are declared centrally.
- Assignment and revocation: Functions assign or revoke global and org-scoped roles with idempotency and audit logging.
- Policy engine: A single entry point evaluates permissions against roles and scopes.
- Decorators: Route-level guards enforce roles, org roles, and granular permissions; they also support dynamic transport permissions as a fallback.
- Audit trail: Role mutations are recorded in both data change logs and canonical audit logs.
- Seeding: A script provisions roles and permissions consistently across environments.

Key responsibilities:
- app/auth/roles.py: Role constants, role-to-permission mapping, assignment/revoke APIs, and audit logging helpers.
- app/auth/decorators.py: require_role, require_org_role, require_permission, admin_required, owner_only, and others.
- app/auth/policy.py: can(user, permission, org_id=None), plus convenience wrappers.
- app/audit/comprehensive_audit.py: DataChangeLog and AuditLog integration for role changes.
- scripts/seed_roles.py: Idempotent seeding of roles and permissions.
- app/admin/decorators.py: Emergency access decorators that complement normal role checks.

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Architecture Overview
The RBAC architecture enforces least privilege through layered checks:
- Role hierarchy determines effective privileges when multiple roles apply.
- Permission inheritance flows from roles to capabilities via a central policy function.
- Organization scoping ensures permissions are evaluated within the correct tenant context.
- Dynamic authorization allows temporary grants without altering global roles.
- Audit logging captures all role mutations and access denials.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Flask Route"
participant Decorator as "require_* decorator"
participant Policy as "policy.can()"
participant Helpers as "auth.helpers"
participant DB as "Database"
participant Audit as "AuditService/DataChangeLog"
Client->>Route : HTTP request
Route->>Decorator : Apply @require_role/@require_permission
Decorator->>Helpers : Resolve current user and roles
Decorator->>Policy : can(user, permission, org_id?)
Policy->>DB : Query role_permissions / memberships
DB-->>Policy : Permissions result
Policy-->>Decorator : True/False
alt Authorized
Decorator-->>Route : Continue
Route-->>Client : Response
else Denied
Decorator->>Audit : Log denial (optional)
Decorator-->>Client : 403
end
```

**Diagram sources**
- [decorators.py:260-435](file://app/auth/decorators.py#L260-L435)
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)

## Detailed Component Analysis

### Role Hierarchy and Built-in Roles
- Global roles include platform-wide administrative and operational roles such as owner, super_admin, admin, auditor, compliance_officer, moderator, support, event_admin, transport_admin, wallet_admin, accommodation_admin, tourism_admin, and user.
- Organization roles include org_owner, org_admin, org_member, and finance_manager.
- Each role maps to a set of dot-namespaced permissions (e.g., events.manage, wallet.manage).
- Owner bypass is enforced at the policy layer so owners have unconditional access.

Role hierarchy used by highest-role resolution:
- owner > super_admin > admin > org_admin > moderator > support > user

Built-in role-to-permission mapping is centralized and should be updated via seeding rather than ad-hoc edits.

Practical example references:
- See role constants and ROLE_PERMISSIONS mapping in the role module.
- See highest-role resolution logic in the decorator module.

**Section sources**
- [roles.py:38-111](file://app/auth/roles.py#L38-L111)
- [decorators.py:130-199](file://app/auth/decorators.py#L130-L199)

### Permission Inheritance and Policy Evaluation
- The central policy function is the single entry point for permission checks.
- If org_id is provided, checks are scoped to that organization; otherwise, only global permissions are considered.
- Unknown permissions fail closed (return False).
- Convenience wrappers exist for common checks like users.manage, wallet.manage, content.moderate, etc.

Evaluation flow:
- Owner bypass is checked first.
- Global vs org-scoped check is selected based on org_id.
- Underlying helpers resolve permissions from the database.

```mermaid
flowchart TD
Start(["can(user, permission, org_id)"]) --> CheckOwner{"Is user owner?"}
CheckOwner --> |Yes| Allow["Return True"]
CheckOwner --> |No| ScopeCheck{"org_id provided?"}
ScopeCheck --> |No| Global["has_global_permission(user, permission)"]
ScopeCheck --> |Yes| Org["has_org_permission(user, org_id, permission)"]
Global --> Result["Return boolean"]
Org --> Result
```

**Diagram sources**
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)

**Section sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

### Role Assignment Workflows
Global role assignment:
- Assigns a global role to a user if not already assigned (idempotent).
- Validates role existence and logs the change.
- Revocation protects the last remaining owner and uses an authorized-deletion flag to satisfy DB triggers.

Organization role assignment:
- Requires the user to be a member of the organization.
- Resolves per-organization OrgRole instances and provisions them on demand if missing.
- Enforces organizational boundaries and logs assignments.

Both assignment and revocation functions wrap operations in transactions and log changes to audit trails.

```mermaid
flowchart TD
AStart(["assign_global_role(user_id, role_name)"]) --> FindRole["Find Role by name/scope"]
FindRole --> Exists{"Already assigned?"}
Exists --> |Yes| ReturnExisting["Return existing UserRole"]
Exists --> |No| CreateUR["Create UserRole in transaction"]
CreateUR --> LogAssign["Log role change (DataChangeLog + AuditLog)"]
LogAssign --> ReturnNew["Return new UserRole"]
BStart(["assign_org_role(user_id, org_id, role_name)"]) --> MemberCheck{"User is member?"}
MemberCheck --> |No| ErrorMember["Raise ValueError"]
MemberCheck --> |Yes| ResolveOrgRole["Resolve OrgRole (provision if needed)"]
ResolveOrgRole --> Boundary{"Belongs to org?"}
Boundary --> |No| ErrorBoundary["Raise ValueError"]
Boundary --> |Yes| Idempotent{"Already assigned?"}
Idempotent --> |Yes| ReturnExistingOrg["Return existing OrgUserRole"]
Idempotent --> |No| CreateOrgUR["Create OrgUserRole in transaction"]
CreateOrgUR --> LogOrg["Log org role assignment"]
LogOrg --> ReturnNewOrg["Return new OrgUserRole"]
```

**Diagram sources**
- [roles.py:168-211](file://app/auth/roles.py#L168-L211)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)

**Section sources**
- [roles.py:168-211](file://app/auth/roles.py#L168-L211)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)

### Permission Checking Decorators
Decorators provide route-level enforcement:
- require_role(*roles): Checks global roles; supports dynamic transport permissions as a fallback for certain routes.
- require_org_role(*roles): Checks org-scoped roles; requires org_id parameter.
- require_permission(permission, org_scoped=False): Delegates to policy.can() for fine-grained checks.
- admin_required, owner_only, require_wallet_access, require_audit_access, moderation helpers, and verification/profile completion guards.

Denial handling:
- Logs denied attempts with contextual metadata.
- Flashes user-friendly messages and aborts with 403 or redirects to login.

Dynamic authorization:
- For require_role, if traditional role checks fail, the decorator falls back to checking active transport permissions granted via a dedicated endpoint.

```mermaid
sequenceDiagram
participant View as "View Function"
participant ReqRole as "@require_role"
participant Helpers as "helpers.has_global_role"
participant DynPerm as "TransportPermission"
participant Policy as "policy.can"
View->>ReqRole : Decorated call
ReqRole->>Helpers : has_global_role(user, *roles)
alt Not authorized
ReqRole->>DynPerm : get_active_by_user(user.id)
alt Has dynamic perms
ReqRole-->>View : Allow (fallback)
else No dynamic perms
ReqRole-->>View : Abort 403
end
else Authorized
ReqRole-->>View : Continue
end
Note over View,Policy : Other decorators delegate to policy.can() for granular checks
```

**Diagram sources**
- [decorators.py:260-335](file://app/auth/decorators.py#L260-L335)
- [decorators.py:398-435](file://app/auth/decorators.py#L398-L435)

**Section sources**
- [decorators.py:260-335](file://app/auth/decorators.py#L260-L335)
- [decorators.py:398-435](file://app/auth/decorators.py#L398-L435)

### Dynamic Authorization and Fallbacks
- require_role integrates a fallback path using TransportPermission.get_active_by_user to allow access when explicit dynamic grants exist.
- This enables owners to grant transport access to specific users without changing global roles.
- Logging distinguishes between standard role checks and dynamic fallback usage.

**Section sources**
- [decorators.py:260-335](file://app/auth/decorators.py#L260-L335)

### Custom Role Creation and Seeding
- Roles and permissions are provisioned via a seed script that delegates to the canonical seed function.
- The seed process is idempotent and safe to run repeatedly.
- After seeding, roles become available for assignment and policy evaluation.

Operational steps:
- Run the seed script to ensure roles and permissions exist before assigning them.
- Use the assignment functions to link roles to users or organization members.

**Section sources**
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)

### Organization-Specific Permissions
- Organization roles are resolved per organization and must belong to the target organization.
- Assignment automatically provisions missing OrgRole instances for the organization.
- Revoke functions return False gracefully if the role was not provisioned or not assigned.

Best practices:
- Always add users as organization members before assigning org roles.
- Validate org_id in routes using require_org_role.

**Section sources**
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [roles.py:468-548](file://app/auth/roles.py#L468-L548)

### Role Switching and Active Persona
- Highest role resolution respects an active persona stored in session state when present.
- If no active persona is set, it falls back to the actual highest assigned role.
- This enables temporary role switching during a session while preserving security.

Implementation notes:
- get_highest_role reads active persona first, then resolves roles from the user’s relationships.
- Session keys related to context and roles are cleared on forced logout scenarios.

**Section sources**
- [decorators.py:130-199](file://app/auth/decorators.py#L130-L199)

### Audit Logging for Access Changes
- All role mutations are logged to both DataChangeLog and the canonical AuditLog.
- Assignments record the role appearing; revocations record the role disappearing.
- Denials are logged with user, endpoint, IP, and required roles for traceability.
- AuditService provides unified methods for financial, API, data access, security, and data change logs.

Operational guidance:
- Inspect audit logs for role management actions to verify who changed what and when.
- Use the role management audit query to retrieve recent changes.

**Section sources**
- [roles.py:274-334](file://app/auth/roles.py#L274-L334)
- [comprehensive_audit.py:425-517](file://app/audit/comprehensive_audit.py#L425-L517)
- [comprehensive_audit.py:642-800](file://app/audit/comprehensive_audit.py#L642-L800)

### Emergency Access and Admin Decorators
- Admin decorators support emergency access that can bypass normal role restrictions during critical incidents.
- They validate action-specific permissions and log usage with full context.
- Owner-only actions can be performed via emergency access with full privileges.

Use cases:
- Incident response where immediate access is required.
- Maintaining strict audit trails even during emergency overrides.

**Section sources**
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Dependency Analysis
The RBAC components depend on each other as follows:
- Decorators depend on helpers and policy for checks and on audit for denials.
- Policy depends on helpers for permission resolution and owner detection.
- Role assignment functions depend on identity models and audit services.
- Seeding populates roles and permissions consumed by policy and decorators.

```mermaid
graph LR
D["decorators.py"] --> P["policy.py"]
D --> R["roles.py"]
P --> H["helpers (implicit)"]
R --> A["comprehensive_audit.py"]
S["seed_roles.py"] --> R
AD["admin_decorators.py"] --> D
```

**Diagram sources**
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

**Section sources**
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [comprehensive_audit.py:1-800](file://app/audit/comprehensive_audit.py#L1-L800)
- [seed_roles.py:1-28](file://scripts/seed_roles.py#L1-L28)
- [admin_decorators.py:1-159](file://app/admin/decorators.py#L1-L159)

## Performance Considerations
- Prefer using policy.can() for permission checks to avoid duplicated logic.
- Ensure users are attached to the session before accessing relationships to prevent detached instance errors.
- Avoid excessive role queries in tight loops; cache where appropriate and rely on helpers that load necessary relationships.
- Use org-scoped checks explicitly to prevent accidental reliance on stale context.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Role not found error:
  - Cause: Attempting to assign a role that does not exist.
  - Resolution: Run the seed script to provision roles and permissions.
- Cannot revoke owner role:
  - Cause: Preventing removal of the last remaining owner.
  - Resolution: Add another owner before revoking.
- Org role assignment fails:
  - Cause: User not a member or OrgRole not provisioned.
  - Resolution: Add user as member; assignment provisions OrgRole on demand.
- Permission denied unexpectedly:
  - Cause: Missing permission in role mapping or org scoping mismatch.
  - Resolution: Verify role-to-permission mapping and ensure org_id is provided for org-scoped checks.
- Audit logs missing:
  - Cause: Canonical audit write failure or incorrect parameters.
  - Resolution: Inspect warnings and ensure AuditLog.log_instance is called with proper changes and actor fields.

Operational tips:
- Use require_fresh_user for sensitive operations to ensure up-to-date user state.
- Review deny logs for endpoints and required roles to pinpoint misconfigurations.
- Validate emergency access usage logs during incident response.

**Section sources**
- [roles.py:118-131](file://app/auth/roles.py#L118-L131)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [decorators.py:85-124](file://app/auth/decorators.py#L85-L124)
- [decorators.py:234-254](file://app/auth/decorators.py#L234-L254)
- [comprehensive_audit.py:642-800](file://app/audit/comprehensive_audit.py#L642-L800)

## Conclusion
The RBAC system provides a robust, auditable, and scalable approach to access control. Role hierarchy and permission inheritance are enforced through a central policy engine, while decorators offer convenient, consistent route-level protection. Organization scoping and dynamic authorization enable flexible, tenant-aware controls. Seeding ensures consistency across environments, and comprehensive audit logging supports compliance and incident investigation. Following the best practices and troubleshooting guidance will help maintain secure and predictable authorization behavior.