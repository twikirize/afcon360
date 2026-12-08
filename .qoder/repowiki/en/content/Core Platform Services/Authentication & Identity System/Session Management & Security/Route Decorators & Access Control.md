# Route Decorators & Access Control

<cite>
**Referenced Files in This Document**
- [policy.py](file://app/auth/policy.py)
- [helpers.py](file://app/auth/helpers.py)
- [roles.py](file://app/auth/roles.py)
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
This document explains the route decorator hierarchy and access control mechanisms used to enforce role-based authorization and permission checking across the application. It covers:

- The decorator chain from authentication through role, permission, and business logic checks.
- The policy evaluation system that resolves permissions based on roles, organizational context, and resource ownership.
- Integration with Flask’s routing layer and how decorators intercept requests before view functions execute.
- Practical patterns for protecting endpoints, implementing fine-grained permissions, and handling authorization failures.
- Performance considerations such as decorator chaining, caching strategies, and optimization for high-traffic scenarios.

The goal is to make the authorization model understandable for both developers and non-technical stakeholders while remaining precise enough for implementation guidance.

## Project Structure
The authorization subsystem is organized around a small set of focused modules:

- Policy API: central entry point for permission checks.
- Helpers: stateless role and permission utilities, including owner bypass and active role context.
- Roles: runtime assignment and revocation of global and organization-scoped roles.
- Context: canonical operating-context resolution and request-local workspace selection.

```mermaid
graph TB
subgraph "Auth Subsystem"
POL["Policy API<br/>policy.can()"]
HLP["Helpers<br/>role/permission checks"]
ROL["Roles<br/>assign/revoke roles"]
CTX["Context<br/>workspace resolution"]
end
subgraph "Flask Layer"
DEC["Decorators<br/>@login_required/@role_required/@permission_required"]
RT["Routes<br/>endpoint handlers"]
end
DEC --> POL
DEC --> HLP
DEC --> CTX
POL --> HLP
HLP --> ROL
CTX --> HLP
DEC --> RT
```

**Diagram sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

**Section sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

## Core Components
- Policy API: provides a single public function to check permissions globally or scoped to an organization. It enforces fail-closed semantics and delegates to helpers for actual checks.
- Helpers: implement role and permission checks, owner bypass, active role context, and organization-scoped membership and permissions.
- Roles: provide idempotent assignment and revocation of global and organization roles, with audit logging and safeguards (e.g., preventing removal of the last owner).
- Context: resolves the user’s active operating context (personal, platform, organization, event, driver, accommodation host), validates requested contexts, and exposes decorators to require specific contexts.

Key responsibilities:
- Authentication gate: ensure a live authenticated user exists before any authorization logic runs.
- Role gate: verify required roles are present, respecting active role context.
- Permission gate: evaluate dot-namespaced capabilities against database-backed role-permission mappings.
- Context gate: ensure the correct workspace is active or can be resolved for the current request.

**Section sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

## Architecture Overview
The authorization flow integrates with Flask’s routing via decorators. Each request passes through a layered guardrail:

1. Authentication: @login_required ensures a live, authenticated user.
2. Role requirement: @role_required verifies one or more roles, honoring active role context.
3. Permission requirement: @permission_required evaluates capability strings against DB-backed role permissions.
4. Business logic: custom decorators apply domain-specific rules (ownership, module enablement, KYC tier, etc.).
5. Context enforcement: decorators like active_context_required ensure the selected workspace matches the endpoint’s requirements.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask Router"
participant DecAuth as "@login_required"
participant DecRole as "@role_required"
participant DecPerm as "@permission_required"
participant DecBiz as "Custom Business Decorator"
participant View as "View Function"
Client->>Flask : HTTP Request
Flask->>DecAuth : Intercept
DecAuth-->>Flask : Authenticated User or 401/Redirect
Flask->>DecRole : Check roles
DecRole-->>Flask : Allowed or 403
Flask->>DecPerm : Check permissions
DecPerm-->>Flask : Allowed or 403
Flask->>DecBiz : Apply business rules
DecBiz-->>Flask : Allowed or 403
Flask->>View : Execute handler
View-->>Client : Response
```

**Diagram sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

## Detailed Component Analysis

### Policy API: Central Permission Entry Point
The policy module exposes a single public function to determine whether a user has a given permission. It:

- Returns False for anonymous users.
- Grants unconditional access to the owner role.
- Performs global permission checks when no org_id is provided.
- Delegates to organization-scoped checks when org_id is provided.
- Provides convenience wrappers for common capabilities.

```mermaid
flowchart TD
Start(["can(user, permission, org_id?)"]) --> IsUser{"User present?"}
IsUser --> |No| Deny["Return False"]
IsUser --> |Yes| IsOwner{"Is owner?"}
IsOwner --> |Yes| Allow["Return True"]
IsOwner --> |No| HasOrgId{"org_id provided?"}
HasOrgId --> |No| GlobalCheck["has_global_permission(user, permission)"]
HasOrgId --> |Yes| OrgCheck["has_org_permission(user, org_id, permission)"]
GlobalCheck --> Result["Return boolean"]
OrgCheck --> Result
Deny --> End(["Exit"])
Allow --> End
Result --> End
```

**Diagram sources**
- [policy.py:52-90](file://app/auth/policy.py#L52-L90)

**Section sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)

### Helpers: Role and Permission Utilities
Helpers implement:

- Active role context: session-based filtering so only the selected role participates in checks.
- Owner bypass: owner role short-circuits permission checks without DB queries.
- Global role checks: inspect loaded UserRole relationships; respect active role context.
- Global permission checks: query database to match permission names against role-permission mappings.
- Organization role and permission checks: resolve membership, collect org-role IDs, and evaluate direct grants/denies followed by role-based permissions.

```mermaid
classDiagram
class Helpers {
+get_user_global_roles(user) list
+has_global_role(user, *names) bool
+highest_role(user) string?
+has_global_permission(user, name) bool
+get_org_member(user, org_id) OrganisationMember?
+has_org_role(user, org_id, *names) bool
+has_org_permission(user, org_id, name) bool
}
```

**Diagram sources**
- [helpers.py:94-119](file://app/auth/helpers.py#L94-L119)
- [helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [helpers.py:416-475](file://app/auth/helpers.py#L416-L475)
- [helpers.py:478-553](file://app/auth/helpers.py#L478-L553)

**Section sources**
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)

### Roles: Assignment and Revocation
Roles module provides:

- Constants for global and organization roles.
- Idempotent assign/revoke functions for global roles, with safeguards (e.g., cannot revoke the last owner).
- Idempotent assign/revoke functions for organization roles, with on-demand provisioning of per-organization roles.
- Audit logging for all mutations.

```mermaid
flowchart TD
AssignGlobal["assign_global_role(user_id, role_name)"] --> ResolveRole["Resolve Role (global)"]
ResolveRole --> Exists{"Existing assignment?"}
Exists --> |Yes| ReturnExisting["Return existing UserRole"]
Exists --> |No| CreateTxn["Begin transaction"]
CreateTxn --> Persist["Persist UserRole"]
Persist --> LogAudit["Log DataChangeLog + AuditLog"]
LogAudit --> ReturnNew["Return new UserRole"]
RevokeGlobal["revoke_global_role(user_id, role_name)"] --> CheckOwner["Guard last owner"]
CheckOwner --> FindUR["Find UserRole"]
FindUR --> Exists2{"Found?"}
Exists2 --> |No| ReturnFalse["Return False"]
Exists2 --> |Yes| Txn2["Begin transaction"]
Txn2 --> Delete["Delete UserRole"]
Delete --> LogAudit2["Log changes"]
LogAudit2 --> ReturnTrue["Return True"]
```

**Diagram sources**
- [roles.py:168-210](file://app/auth/roles.py#L168-L210)
- [roles.py:213-271](file://app/auth/roles.py#L213-L271)
- [roles.py:340-465](file://app/auth/roles.py#L340-L465)
- [roles.py:468-548](file://app/auth/roles.py#L468-L548)

**Section sources**
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)

### Context: Operating Context Resolution and Workspace Enforcement
Context module provides:

- Canonical context types and descriptors.
- Discovery of eligible contexts (personal, platform, organization, event, driver, accommodation host).
- Validation and switching of contexts, including request-local overrides that do not mutate session.
- Effective permission resolution per context.
- Decorators to require specific contexts or allow platform alongside a target context.

```mermaid
sequenceDiagram
participant Client as "Client"
participant View as "View Function"
participant Ctx as "Context Decorator"
participant Resolver as "Context Resolver"
participant Session as "Session"
Client->>View : Request
View->>Ctx : Wrapped call
Ctx->>Resolver : get_active_context(current_user)
Resolver-->>Ctx : Descriptor (type, public_id, role)
alt Context mismatch
Ctx-->>Client : 403 or JSON error
else Context matches
Ctx->>View : Proceed
View-->>Client : Response
end
```

**Diagram sources**
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:895-932](file://app/auth/context.py#L895-L932)
- [context.py:935-959](file://app/auth/context.py#L935-L959)

**Section sources**
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

### Decorator Hierarchy and Integration With Flask Routing
While the exact decorator implementations are not included here, the documented behavior shows a consistent pattern:

- @login_required: ensures a live authenticated user; otherwise returns 401 or redirects to login.
- @role_required: checks one or more roles using helpers.has_global_role, honoring active role context.
- @permission_required: checks capability strings using policy.can or helpers.has_global_permission/has_org_permission.
- Custom business decorators: apply domain rules (module enablement, profile completion, KYC tier, ownership).
- Context decorators: active_context_required, active_context_or_platform_required, workspace_context_entry_required, event_owner_context_required, event_hub_context_required.

Integration points:
- Decorators wrap view functions registered with Flask routes.
- They intercept requests before view execution, enforcing auth, roles, permissions, and context.
- Failure paths return appropriate HTTP codes (401 for unauthenticated, 403 for unauthorized).

```mermaid
flowchart TD
Req["Incoming Request"] --> Login["@login_required"]
Login --> |Pass| Role["@role_required"]
Login --> |Fail| E401["401 Unauthorized"]
Role --> |Pass| Perm["@permission_required"]
Role --> |Fail| E403a["403 Forbidden"]
Perm --> |Pass| Biz["Custom Business Decorator(s)"]
Perm --> |Fail| E403b["403 Forbidden"]
Biz --> |Pass| Ctx["Context Decorator(s)"]
Biz --> |Fail| E403c["403 Forbidden"]
Ctx --> |Pass| View["View Function"]
Ctx --> |Fail| E403d["403 Forbidden"]
View --> Resp["Response"]
```

[No sources needed since this diagram shows conceptual workflow, not actual code structure]

## Dependency Analysis
The authorization components have clear dependencies:

- Policy depends on helpers for actual checks.
- Helpers depend on identity models and extensions for DB access.
- Roles depend on identity models and audit services for persistence and logging.
- Context depends on helpers and identity/event/transport/accommodation models for context discovery.

```mermaid
graph LR
POL["policy.py"] --> HLP["helpers.py"]
HLP --> ROL["roles.py"]
CTX["context.py"] --> HLP
CTX --> POL
```

**Diagram sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

**Section sources**
- [policy.py:1-181](file://app/auth/policy.py#L1-L181)
- [helpers.py:1-553](file://app/auth/helpers.py#L1-L553)
- [roles.py:1-548](file://app/auth/roles.py#L1-L548)
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

## Performance Considerations
- Avoid unnecessary DB queries:
  - Owner bypass short-circuits permission checks without querying permissions.
  - Use helpers._get_user_global_role_ids to collect role IDs efficiently before querying permissions.
- Cache where safe:
  - In-memory role lists on the user object are safe for read-only checks; permission checks must always query the DB to reflect current state.
  - Context descriptors can be computed once per request and reused within the same request scope.
- Minimize decorator overhead:
  - Chain decorators judiciously; place cheaper checks first (@login_required, then @role_required, then @permission_required).
  - Use context decorators only where necessary to avoid extra lookups.
- Optimize high-traffic scenarios:
  - Prefer single-query joins for permission checks rather than multiple round-trips.
  - Avoid heavy operations inside decorators; delegate to services and cache results at service boundaries if safe.
  - Use request-local context overrides to prevent repeated session reads/writes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Anonymous requests to protected endpoints:
  - Ensure @login_required is applied; verify unauthorized handling returns 401 or redirects correctly.
- Role checks always failing:
  - Confirm active role context is set appropriately; stale active roles are cleared automatically when revoked.
  - Verify roles are seeded and assigned; use helpers.has_global_role to debug.
- Permission checks returning false unexpectedly:
  - Confirm permissions are granted to roles in the database; helpers.has_global_permission performs DB-backed checks.
  - For org-scoped checks, ensure org_id is valid and membership exists; helpers.has_org_permission evaluates direct grants/denies and role-based permissions.
- Context-related 403 errors:
  - Validate that the active context matches the endpoint’s requirement; use context decorators to enforce workspace type.
  - For URL-driven workspace entry, use set_request_context to select a request-local context without mutating session.

**Section sources**
- [helpers.py:186-235](file://app/auth/helpers.py#L186-L235)
- [helpers.py:286-330](file://app/auth/helpers.py#L286-L330)
- [helpers.py:478-553](file://app/auth/helpers.py#L478-L553)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:895-932](file://app/auth/context.py#L895-L932)

## Conclusion
The authorization system combines a clear decorator hierarchy with a robust policy evaluation engine. Authentication gates ensure a live user, role checks honor active context, and permission checks are database-backed and fail-closed. Context resolution provides flexible workspace scoping, while decorators integrate cleanly with Flask routing. By following the patterns described—owner bypass, efficient role/permission checks, and careful decorator chaining—you can implement secure, performant access control for both web and API endpoints.

[No sources needed since this section summarizes without analyzing specific files]