# Organization & Workspace Management

<cite>
**Referenced Files in This Document**
- [app/auth/context.py](file://app/auth/context.py)
- [app/core/context.py](file://app/core/context.py)
- [app/identity/models/organisation.py](file://app/identity/models/organisation.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)
- [tests/test_auth_context.py](file://tests/test_auth_context.py)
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
This document explains organization and workspace management with a focus on multi-tenant boundaries, member lifecycle, role assignment, and context switching across Personal, Organisation, Event, Driver, Accommodation Host, and Platform workspaces. It covers how organizations are created, members are added and assigned roles, and how users switch between workspaces while preserving data isolation and cross-context permissions. Security considerations such as organization-scoped permissions, request-local context overrides, and session-based active context selection are included.

## Project Structure
Organization and workspace capabilities span identity models, services, forms, routes, and the canonical context resolver:

- Identity models define organization identity, classification, and capability metadata.
- Registration and permission services implement membership creation, role provisioning, and permission evaluation.
- Forms validate user input for registration, settings, and member management.
- Routes expose HTTP endpoints for organization dashboards, member management, and role changes.
- The auth context module provides canonical context types, available contexts, validation, switching, and default resolution.
- Tests verify navigation behavior, session state, and admin remediation flows.

```mermaid
graph TB
subgraph "Identity Layer"
ORG["Organisation model"]
TYPES["OrganizationType<br/>RolePermission mappings"]
end
subgraph "Services"
REG["OrganizationRegistrationService"]
PERM["OrganizationPermissionService"]
end
subgraph "Forms"
FORMS["OrganizationRegistrationForm<br/>OrganizationMemberForm"]
end
subgraph "Routes"
ID_ROUTES["Identity routes (org_bp)"]
ONBOARD["Onboarding routes"]
end
subgraph "Context"
CTX["auth.context.ContextResolver"]
CORE_CTX["core.RequestContext"]
end
ORG --> PERM
TYPES --> PERM
REG --> ORG
PERM --> ORG
FORMS --> ID_ROUTES
ID_ROUTES --> REG
ID_ROUTES --> PERM
ONBOARD --> REG
CTX --> ID_ROUTES
CORE_CTX --> ID_ROUTES
```

**Diagram sources**
- [app/identity/models/organisation.py](file://app/identity/models/organisation.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [app/auth/context.py](file://app/auth/context.py)
- [app/core/context.py](file://app/core/context.py)

**Section sources**
- [app/identity/models/organisation.py](file://app/identity/models/organisation.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [app/auth/context.py](file://app/auth/context.py)
- [app/core/context.py](file://app/core/context.py)

## Core Components
- Context types and descriptors define Personal, Organisation, Event, Driver, Accommodation Host, and Platform workspaces.
- Available contexts are computed from live memberships, event roles, driver profiles, host eligibility, and global platform roles.
- Validation ensures requested contexts match current assignments; switching stores only canonical keys in the session.
- Request-local context allows URL-driven workspace entry without changing saved session preferences.
- Organization registration creates an organisation, provisions canonical roles, and assigns the creator as org_owner.
- Member addition creates a membership and per-org role assignment idempotently.
- Permission evaluation is organization-scoped and uses canonical role names plus direct grants/denials.

**Section sources**
- [app/auth/context.py](file://app/auth/context.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/identity/routes.py](file://app/identity/routes.py)

## Architecture Overview
The system separates concerns into identity, services, forms, routes, and context resolution:

```mermaid
sequenceDiagram
participant Client as "Browser"
participant Routes as "Identity routes"
participant RegSvc as "OrganizationRegistrationService"
participant PermSvc as "OrganizationPermissionService"
participant DB as "Database"
participant Ctx as "auth.context"
Client->>Routes : POST /org/<slug>/members
Routes->>RegSvc : add_org_member(org, user, role_name)
RegSvc->>DB : Create OrganisationMember + OrgUserRole
DB-->>RegSvc : Success
RegSvc-->>Routes : Membership row
Routes->>PermSvc : get_organization_hierarchy(org)
PermSvc->>DB : Query members + roles
DB-->>PermSvc : Hierarchy data
PermSvc-->>Routes : Hierarchy
Routes-->>Client : Redirect to members page
Note over Ctx,Routes : Active context stored via session keys after switch
```

**Diagram sources**
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/auth/context.py](file://app/auth/context.py)

## Detailed Component Analysis

### Context Types and Descriptors
Contexts represent operating scopes:
- Personal: baseline user workspace.
- Organisation: scoped by org public_id and role.
- Event: scoped by event public_id and role or ownership.
- Driver: participation context gated by non-blocked DriverProfile.
- Accommodation Host: individual or org-host context.
- Platform: global persona based on platform roles.

Descriptors carry type, public_id, label, role, workspace_url, and permission lookup metadata.

```mermaid
classDiagram
class ContextType {
+PERSONAL
+ORGANISATION
+EVENT
+DRIVER
+ACCOMMODATION_HOST
+PLATFORM
}
class ContextRequest {
+type
+public_id
+role
+next
+from_value(value)
}
class ContextDescriptor {
+type
+public_id
+label
+role
+workspace_url
+permission_lookup_metadata
+to_dict()
}
ContextRequest --> ContextType : "uses"
ContextDescriptor --> ContextType : "uses"
```

**Diagram sources**
- [app/auth/context.py](file://app/auth/context.py)

**Section sources**
- [app/auth/context.py](file://app/auth/context.py)

### Available Context Resolution
Available contexts are built from:
- Global platform roles (scope=global).
- Organisation memberships with live roles.
- Event roles and ownership (individual or organization-owned events).
- Driver profile presence and non-blocked compliance state.
- Host eligibility and org-host permissions.

Deduplication prevents duplicate entries for the same type/public_id/role triple.

```mermaid
flowchart TD
Start(["Resolve available contexts"]) --> CheckUser["Check live user"]
CheckUser --> |Not live| ReturnEmpty["Return []"]
CheckUser --> |Live| BuildPersonal["Add personal context"]
BuildPersonal --> AddGlobal["Scan global platform roles"]
AddGlobal --> AddOrg["Scan organisation memberships"]
AddOrg --> AddEvent["Scan event roles + ownership"]
AddEvent --> AddDriver["Scan driver profile"]
AddDriver --> AddHost["Scan host eligibility"]
AddHost --> Dedupe["Deduplicate by (type, public_id, role)"]
Dedupe --> End(["Return filtered list"])
```

**Diagram sources**
- [app/auth/context.py](file://app/auth/context.py)

**Section sources**
- [app/auth/context.py](file://app/auth/context.py)

### Context Switching Mechanism
Switching validates the requested context against live assignments and persists only canonical session keys:
- active_context_type
- active_context_id
- active_role

URL-driven entry can set a request-local override without modifying the session. Default landing prioritizes Platform > Personal, with additional workspace types available through explicit switching.

```mermaid
sequenceDiagram
participant UI as "Context Switcher"
participant API as "/switch-context"
participant Ctx as "auth.context.switch_context"
participant Session as "Flask session"
UI->>API : POST {type, public_id, role}
API->>Ctx : validate_context(user, payload)
Ctx-->>API : ContextDescriptor or None
alt Valid
API->>Session : Set active_context_type/id/role
API-->>UI : 302 to workspace_url
else Invalid
API-->>UI : Raise ContextSwitchError
end
```

**Diagram sources**
- [app/auth/context.py](file://app/auth/context.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)

**Section sources**
- [app/auth/context.py](file://app/auth/context.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)

### Organization Creation and Classification
Organization creation captures legal identity, jurisdiction, contact details, and classification. Classification is server-side validated against a canonical catalogue; category derivation is not accepted from clients. Capability metadata describes potential provider/consumer needs but does not grant authorization.

```mermaid
flowchart TD
Start(["Register organization"]) --> Validate["Validate form fields"]
Validate --> Classify["Validate org type code server-side"]
Classify --> DeriveCategory["Derive category (server-only)"]
DeriveCategory --> Persist["Persist Organisation row"]
Persist --> ProvisionRoles["Provision canonical OrgRole rows"]
ProvisionRoles --> AssignOwner["Assign creator as org_owner"]
AssignOwner --> Complete(["Redirect to org dashboard"])
```

**Diagram sources**
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/models/organisation.py](file://app/identity/models/organisation.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)

**Section sources**
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/models/organisation.py](file://app/identity/models/organisation.py)
- [app/identity/models/organization_types.py](file://app/identity/models/organization_types.py)

### Member Invitation and Role Assignment
Adding a member creates:
- OrganisationMember linking user and organisation.
- OrgUserRole assigning a per-org canonical role.

The operation is idempotent for both membership and role assignment. Only canonical role names are assignable; org_owner requires elevated authority.

```mermaid
sequenceDiagram
participant Admin as "Org Admin"
participant Route as "Members route"
participant Reg as "OrganizationRegistrationService"
participant Perm as "OrganizationPermissionService"
participant DB as "Database"
Admin->>Route : POST /org/<slug>/members {user_email, role}
Route->>Route : Enforce org.members.manage
Route->>Reg : add_org_member(org, user, role_name)
Reg->>DB : Upsert OrganisationMember + OrgUserRole
DB-->>Reg : Success
Route->>Perm : get_organization_hierarchy(org)
Perm->>DB : Query members + roles
DB-->>Perm : Hierarchy
Perm-->>Route : Hierarchy
Route-->>Admin : Redirect to members page
```

**Diagram sources**
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)

**Section sources**
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [tests/test_org_admin_remediation_http.py](file://tests/test_org_admin_remediation_http.py)

### Onboarding Flow and Immediate Context Switch
The onboarding wizard collects organization type and capabilities, then commits the organization and switches the active context to the newly created organization.

```mermaid
flowchart TD
Start(["Onboarding choose organisation"]) --> Capture["Capture org_type + capabilities"]
Capture --> Step1["Collect legal/contact info"]
Step1 --> Step2["Upload registration document"]
Step2 --> Commit["_commit_organisation_onboarding"]
Commit --> Switch["Set session current_context = organization"]
Switch --> Dashboard["Redirect to org dashboard"]
```

**Diagram sources**
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)

**Section sources**
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)

### Data Isolation and Cross-Context Permissions
- Organization-scoped permissions are evaluated against the active membership and canonical role names.
- Direct grants/denials can override role-derived permissions at the member level.
- Legacy role IDs must not be used to query global role_permissions; org-specific role permissions are resolved via org_role_permissions.
- Context validation ensures that only eligible contexts can be selected; ambiguous workspaces require explicit public_id.

```mermaid
flowchart TD
Start(["Permission check"]) --> ResolveMember["Resolve active membership"]
ResolveMember --> HasPerm{"Has permission?"}
HasPerm --> |Yes| Allow["Allow access"]
HasPerm --> |No| Deny["Deny access"]
Note at End["Direct grants/denials take precedence"]
```

**Diagram sources**
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [tests/test_org_permission_read_path.py](file://tests/test_org_permission_read_path.py)

**Section sources**
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [tests/test_org_permission_read_path.py](file://tests/test_org_permission_read_path.py)

### Request-Scoped Identity vs Effective User
The core request context distinguishes the real actor from the effective user (impersonation target), ensuring auditability and correct authorization decisions.

```mermaid
classDiagram
class RequestContext {
+set_actor(user)
+set_effective_user(user)
+get_actor()
+get_effective_user()
}
```

**Diagram sources**
- [app/core/context.py](file://app/core/context.py)

**Section sources**
- [app/core/context.py](file://app/core/context.py)

## Dependency Analysis
Key dependencies:
- Identity routes depend on forms, registration service, and permission service.
- Context resolver depends on live database-backed memberships, event roles, driver profiles, and platform roles.
- Tests assert navigation follows active context and session keys remain canonical.

```mermaid
graph LR
Forms["organization_forms.py"] --> Routes["identity/routes.py"]
Reg["organization_registration.py"] --> Routes
Perm["organization_permissions.py"] --> Routes
Ctx["auth/context.py"] --> Routes
Tests["test_stage4b9_context_switch_nav_e2e.py"] --> Ctx
```

**Diagram sources**
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/auth/context.py](file://app/auth/context.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)

**Section sources**
- [app/forms/organization_forms.py](file://app/forms/organization_forms.py)
- [app/identity/routes.py](file://app/identity/routes.py)
- [app/identity/services/organization_registration.py](file://app/identity/services/organization_registration.py)
- [app/identity/services/organization_permissions.py](file://app/identity/services/organization_permissions.py)
- [app/auth/context.py](file://app/auth/context.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)

## Performance Considerations
- Context resolution queries memberships, event roles, driver profiles, and platform roles lazily to avoid import order issues and reduce overhead when modules are unavailable.
- Deduplication by (type, public_id, role) prevents redundant context items.
- Workspace URLs are computed once per descriptor and cached in the descriptor object.
- Permission hierarchy queries filter by active and non-deleted memberships to minimize result sets.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Ambiguous workspace resolution: When multiple drivers exist without a specific public_id, resolve_request_context returns None; callers must supply the target public_id or let the user choose via the switcher.
- Stale legacy context keys: If session contains legacy keys like current_context="organization" or internal org PKs, the resolver falls back to Personal unless explicitly re-switched to the canonical organization context.
- Non-member access: Requests to org members pages without org.members.view redirect to the org dashboard with a flash message.
- Duplicate member addition: Idempotent constraints prevent duplicate memberships; attempts to add an existing member are rejected gracefully.
- Inactive users: Adding inactive users to an organization is rejected.

**Section sources**
- [tests/test_auth_context.py](file://tests/test_auth_context.py)
- [tests/test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)
- [tests/test_org_admin_remediation_http.py](file://tests/test_org_admin_remediation_http.py)

## Conclusion
Organization and workspace management in this system enforces clear multi-tenant boundaries through organization-scoped memberships and roles, canonical context descriptors, and strict validation during switching. Members are added idempotently with per-org role assignments, and permissions are evaluated using canonical role names plus direct grants/denials. Context switching preserves data isolation by storing only canonical session keys and supports request-local overrides for URL-driven workspace entry. Security is reinforced by live database-backed validation, fail-closed permission checks, and careful handling of legacy identifiers.