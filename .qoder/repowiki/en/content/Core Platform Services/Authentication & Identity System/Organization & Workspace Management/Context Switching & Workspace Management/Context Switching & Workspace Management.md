# Context Switching & Workspace Management

<cite>
**Referenced Files in This Document**
- [context.py](file://app/auth/context.py)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
- [workspace_context_switcher.html](file://templates/components/workspace_context_switcher.html)
- [base_user_dashboard.html](file://templates/user/base_user_dashboard.html)
- [__init__.py](file://app/__init__.py)
- [routes.py](file://app/accommodation/routes.py)
- [test_auth_context.py](file://tests/test_auth_context.py)
- [test_stage4b9_context_switch_nav_e2e.py](file://tests/test_stage4b9_context_switch_nav_e2e.py)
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
This document explains how the application resolves and switches operating contexts so a single authenticated user can navigate seamlessly between personal, organization, event, driver, accommodation host, and platform workspaces. It covers the context resolution mechanism, the `ContextDescriptor` system, validation rules, session-based persistence, workspace URL generation, automatic default selection, cross-context security, and the UI integration points used by templates and tests.

The core contract is that one authenticated identity remains unchanged while the current session selects an eligible workspace. Context switching never creates or modifies permanent assignments, ownership, bookings, or permissions. Every protected operation revalidates authority against live data.

## Project Structure
Context switching is implemented as a canonical layer under authentication:

- The resolver lives in `app/auth/context.py`.
- Templates consume normalized context data through `active_context`, `available_contexts`, and related helpers.
- The switcher component renders CSRF-protected forms that submit to the authentication route.
- Domain routes such as accommodation use the active context for safe redirects and workspace entry.
- Tests validate public identifiers, workspace URLs, request-local overrides, and navigation behavior.

```mermaid
graph TB
User["Authenticated User"] --> Resolver["Context Resolver<br/>app/auth/context.py"]
Resolver --> Personal["Personal Context"]
Resolver --> Organisation["Organisation Context"]
Resolver --> Event["Event Context"]
Resolver --> Driver["Driver Context"]
Resolver --> Host["Accommodation Host Context"]
Resolver --> Platform["Platform Context"]
Resolver --> Session["Flask Session<br/>active_context_type / active_context_id / active_role"]
Resolver --> WorkspaceURL["Workspace URL Resolution"]
Template["Templates<br/>base_user_dashboard.html"] --> Resolver
Switcher["Switcher Component<br/>workspace_context_switcher.html"] --> AuthenticationRoute["Authentication Route"]
AuthenticationRoute --> Resolver
AccommodationRoutes["Accommodation Routes<br/>app/accommodation/routes.py"] --> Resolver
```

**Diagram sources**
- [context.py:19-201](file://app/auth/context.py#L19-L201)
- [context.py:587-820](file://app/auth/context.py#L587-L820)
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [base_user_dashboard.html:111-120](file://templates/user/base_user_dashboard.html#L111-L120)
- [routes.py:4556-4716](file://app/accommodation/routes.py#L4556-L4716)

**Section sources**
- [context.py:1-201](file://app/auth/context.py#L1-L201)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:1-446](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L1-L446)

## Core Components
The context subsystem centers on a small set of types and functions:

| Component | Responsibility |
|---|---|
| `ContextType` | Enumerates supported operating contexts: personal, organisation, event, driver, accommodation_host, platform. |
| `ContextRequest` | Normalizes browser or programmatic input into a validated request shape. |
| `ContextDescriptor` | Immutable, template-safe representation of an eligible context with label, role, workspace URL, and server-side permission metadata. |
| `get_available_contexts(user)` | Builds all currently eligible descriptors from live database-backed assignments. |
| `validate_context(user, requested)` | Fails closed when type, identifier, role, assignment, or resource state is invalid. |
| `switch_context(user, requested)` | Writes only the minimal canonical session keys after successful validation. |
| `get_active_context(user)` | Returns the selected descriptor after fresh validation; falls back to Personal when stale. |
| `resolve_request_context(user, context_type, ...)` | Establishes a request-local context without changing the shared session. |
| `resolve_default_context(user)` | Selects the highest-priority eligible context for automatic login routing. |
| `resolve_effective_permissions(user, context)` | Resolves capabilities per context at request time. |
| `can_in_context(user, permission, context)` | Fail-closed predicate for context-aware authorization checks. |

Session state is intentionally minimal:

| Session Key | Purpose |
|---|---|
| `active_context_type` | Selected context type. |
| `active_context_id` | Selected public identifier. |
| `active_role` | Selected role label where applicable. |

No permissions, assignments, internal IDs, or resource snapshots are stored in the session.

**Section sources**
- [context.py:19-104](file://app/auth/context.py#L19-L104)
- [context.py:28-92](file://app/auth/context.py#L28-L92)
- [context.py:587-820](file://app/auth/context.py#L587-L820)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:336-349](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L336-L349)

## Architecture Overview
The architecture separates three concerns:

1. Eligibility discovery: each domain adapter reads live assignments and lifecycle state.
2. Validation and persistence: requests are validated before any session write.
3. Request-time policy: effective permissions are resolved per context for every protected operation.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Template as "Template"
participant Switcher as "Context Switcher Component"
participant AuthRoute as "Authentication Route"
participant Resolver as "Context Resolver"
participant Session as "Flask Session"
participant Policy as "Policy Layer"
Browser->>Template : "Render dashboard"
Template->>Resolver : "Get available contexts"
Resolver-->>Template : "Normalized descriptors"
Template->>Switcher : "Render switcher menu"
Browser->>Switcher : "Submit POST with type, public_id, role, csrf_token"
Switcher->>AuthRoute : "POST /switch-context"
AuthRoute->>Resolver : "Validate and switch context"
Resolver->>Resolver : "Check live assignments and lifecycle"
Resolver->>Session : "Write active_context_type, active_context_id, active_role"
Resolver-->>AuthRoute : "Selected descriptor and workspace_url"
AuthRoute-->>Browser : "Redirect or JSON response"
Browser->>Policy : "Protected request"
Policy->>Resolver : "Resolve effective permissions"
Resolver-->>Policy : "Permission set for active context"
Policy-->>Browser : "Allow or deny"
```

**Diagram sources**
- [context.py:587-820](file://app/auth/context.py#L587-L820)
- [context.py:823-892](file://app/auth/context.py#L823-L892)
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)

## Detailed Component Analysis

### Context Descriptor System
`ContextDescriptor` is a frozen dataclass representing a safe boundary value. It exposes:

- `type`: the operating context.
- `public_id`: the existing public identifier for the resource.
- `label`: user-facing name.
- `role`: optional role label.
- `workspace_url`: canonical landing page.
- `permission_lookup_metadata`: server-only metadata used for permission resolution.

It also provides `to_dict()` and a compatibility `id` alias that always returns the public identifier. Internal numeric IDs must never be exposed through templates, URLs, audit details intended for users, or API responses.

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
+id
+to_dict()
+__getitem__(key)
}
ContextRequest --> ContextType : "normalizes"
ContextDescriptor --> ContextType : "uses"
```

**Diagram sources**
- [context.py:19-92](file://app/auth/context.py#L19-L92)

**Section sources**
- [context.py:28-92](file://app/auth/context.py#L28-L92)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:201-228](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L201-L228)

### Context Resolution Mechanism
Eligible contexts are built by dedicated adapters:

| Adapter | Source | Eligibility Rules |
|---|---|---|
| Personal | Authenticated active user | User exists, is authenticated, active, and not deleted. |
| Platform | Global roles | Live global role; excludes provider participation roles. |
| Organisation | Membership and roles | Active membership; live organisation; active role. |
| Event | EventRole, individual owner, organization owner | Active role; live event; not suspended, deactivated, deleted, or archived. |
| Driver | DriverProfile | Profile not deleted or blocked; workspace entry does not require go-live approval. |
| Accommodation Host | Identity service and memberships | Individual or eligible organisation host; active and not suspended. |

`get_available_contexts(user)` returns them in a stable order: personal first, then global, organisation, event, driver, and host. Duplicate entries are removed by `(type, public_id, role)`.

```mermaid
flowchart TD
Start(["Resolve Available Contexts"]) --> CheckUser["Is user live?"]
CheckUser --> |No| ReturnEmpty["Return empty list"]
CheckUser --> |Yes| AddPersonal["Add Personal context"]
AddPersonal --> AddGlobal["Add Platform contexts from global roles"]
AddGlobal --> AddOrg["Add Organisation contexts from memberships"]
AddOrg --> AddEvent["Add Event contexts from roles and ownership"]
AddEvent --> AddDriver["Add Driver context if profile is live"]
AddDriver --> AddHost["Add Host contexts for individual or eligible organisation"]
AddHost --> Deduplicate["Remove duplicate (type, public_id, role)"]
Deduplicate --> ReturnList["Return ordered descriptor list"]
```

**Diagram sources**
- [context.py:587-610](file://app/auth/context.py#L587-L610)
- [context.py:308-584](file://app/auth/context.py#L308-L584)

**Section sources**
- [context.py:308-610](file://app/auth/context.py#L308-L610)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:186-200](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L186-L200)

### Context Validation and Session-Based Persistence
Validation is fail-closed:

- Unknown context type fails.
- Malformed or missing public identifier fails.
- Role mismatch fails when a role is requested.
- Assignment, ownership, or resource lifecycle check failure fails.
- Invalid or revoked selection clears the session context and returns Personal.

`switch_context(user, requested)` writes only the three canonical session keys after successful validation. `get_active_context(user)` revalidates the stored selection on every call and falls back to Personal when it cannot be resolved.

```mermaid
flowchart TD
Request(["Requested Context"]) --> Normalize["Normalize ContextRequest"]
Normalize --> Validate["Validate type, public_id, role"]
Validate --> Assignments{"Live assignment exists?"}
Assignments --> |No| Reject["Reject or clear selection"]
Assignments --> |Yes| Persist["Write active_context_type,<br/>active_context_id, active_role"]
Persist --> ReturnDescriptor["Return ContextDescriptor"]
Reject --> PersonalFallback["Return Personal context"]
```

**Diagram sources**
- [context.py:613-656](file://app/auth/context.py#L613-L656)
- [context.py:780-820](file://app/auth/context.py#L780-L820)

**Section sources**
- [context.py:613-656](file://app/auth/context.py#L613-L656)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:229-259](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L229-L259)

### Workspace URL Resolution
`_workspace_url(context_type, public_id, role)` maps a context to its canonical landing endpoint:

| Context | Primary Endpoint | Notes |
|---|---|---|
| Personal | `user.dashboard` | No public ID. |
| Organisation | `org.org_dashboard` | Uses organisation slug derived from `org_id`. |
| Event | `events.organizer_dashboard` | Uses event public identifier. |
| Driver | `transport.driver_dashboard` | Driver workspace entry. |
| Accommodation Host | `accommodation.host_dashboard` | Host workspace entry. |
| Platform | Role-specific admin dashboards | Falls back to super admin dashboard. |

For organisations, `_organisation_public_id_to_slug(public_id)` prefers the canonical slug and falls back to the public identifier when necessary. For events, the dashboard endpoint receives the public identifier.

```mermaid
flowchart TD
Input(["Context Type + Public ID + Role"]) --> IsPlatform{"Is Platform?"}
IsPlatform --> |Yes| MapRole["Map role to admin dashboard endpoint"]
IsPlatform --> |No| MapContext["Map context to workspace endpoint"]
MapContext --> OrgCheck{"Is Organisation?"}
OrgCheck --> |Yes| Slugify["Convert org_id to slug"]
OrgCheck --> |No| EventCheck{"Is Event?"}
EventCheck --> |Yes| UseIdentifier["Use event public identifier"]
EventCheck --> |No| BuildValues["Build endpoint values"]
Slugify --> BuildValues
UseIdentifier --> BuildValues
BuildValues --> TryEndpoint["Try registered endpoint"]
MapRole --> TryEndpoint
TryEndpoint --> Success{"URL resolvable?"}
Success --> |Yes| ReturnURL["Return workspace URL"]
Success --> |No| Fallback["Return None"]
```

**Diagram sources**
- [context.py:128-201](file://app/auth/context.py#L128-L201)

**Section sources**
- [context.py:128-201](file://app/auth/context.py#L128-L201)
- [test_auth_context.py:121-149](file://tests/test_auth_context.py#L121-L149)

### Context Priority Ranking and Automatic Selection
Automatic login uses `CONTEXT_PRIORITY`, which ranks platform contexts above personal. When multiple platform personas exist, they are sorted by role level, with owner ranked highest. If no resolvable landing URL exists for a priority, the resolver scans lower priorities.

`resolve_default_context(user)` returns the first eligible descriptor and its landing URL. It never raises; callers fall back to their own dashboard resolver when both values are `None`.

```mermaid
flowchart TD
Start(["Resolve Default Context"]) --> GetAvailable["Get available contexts"]
GetAvailable --> HasAny{"Any context?"}
HasAny --> |No| ReturnNone["Return None, None"]
HasAny --> |Yes| ScanPriority["Scan CONTEXT_PRIORITY"]
ScanPriority --> PlatformCheck{"Platform matches?"}
PlatformCheck --> |Yes| RankRoles["Sort by role level"]
PlatformCheck --> |No| PickFirst["Pick first match"]
RankRoles --> Landing["Resolve landing URL"]
PickFirst --> Landing
Landing --> Valid{"Landing URL valid?"}
Valid --> |Yes| ReturnDescriptor["Return descriptor and URL"]
Valid --> |No| LowerPriority["Try next priority"]
LowerPriority --> ScanPriority
```

**Diagram sources**
- [context.py:728-777](file://app/auth/context.py#L728-L777)

**Section sources**
- [context.py:728-777](file://app/auth/context.py#L728-L777)

### Programmatic Context Resolution
Programmatic flows should use the resolver instead of manipulating legacy session keys directly:

- Use `validate_context(user, requested)` to test eligibility without side effects.
- Use `switch_context(user, requested)` to persist a validated selection.
- Use `set_request_context(user, requested)` for request-local overrides that do not change the shared session.
- Use `resolve_request_context(user, context_type, public_id=..., role=...)` for unambiguous workspace targeting.
- Use `get_active_context(user)` for read access during request processing.
- Use `clear_active_context()` to reset to Personal safely.

Ambiguous workspace types are deliberately not guessed. Callers must supply the target public ID or let the user choose from the switcher.

**Section sources**
- [context.py:648-721](file://app/auth/context.py#L648-L721)
- [context.py:665-721](file://app/auth/context.py#L665-L721)

### Practical Context Switching Flows

#### URL-Based Context Targeting
A deep link can establish a validated request-local context after the route verifies ownership or membership. The override is stored on Flask's request-local `g` object and does not rewrite the session-wide selection. This prevents one tab’s deep link from changing another tab’s active workspace.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Workspace Route"
participant Resolver as "Context Resolver"
participant G as "Request g Object"
participant View as "View Function"
Client->>Route : "GET /host/dashboard"
Route->>Resolver : "get_active_context(current_user)"
alt Active context is not host
Route->>Resolver : "resolve_request_context(user, ACCOMMODATION_HOST)"
Resolver->>Resolver : "Find exactly one live host assignment"
Resolver->>G : "Store request-local descriptor"
Resolver-->>Route : "Descriptor or None"
end
Route->>View : "Proceed with validated context"
```

**Diagram sources**
- [routes.py:4692-4716](file://app/accommodation/routes.py#L4692-L4716)
- [context.py:665-721](file://app/auth/context.py#L665-L721)

**Section sources**
- [routes.py:4556-4716](file://app/accommodation/routes.py#L4556-L4716)
- [context.py:665-721](file://app/auth/context.py#L665-L721)

#### Context Switcher UI Integration
The switcher component renders an “Operating as” control with CSRF-protected forms. Each option submits `type`, optional `public_id`, `role`, and `csrf_token` to `auth.switch_context`. The selected option shows a “Current · Set across tabs” indicator because the form updates the shared Flask session.

Templates receive `active_context` and `available_contexts` from context processors. The shell and base dashboard templates integrate the component rather than duplicating role-link logic.

```mermaid
flowchart TD
Render["Template renders dashboard"] --> Inject["Context processor injects active_context and available_contexts"]
Inject --> Switcher["Render workspace_context_switcher.html"]
Switcher --> Forms["CSRF-protected POST forms"]
Forms --> Submit["POST auth.switch_context"]
Submit --> Validate["Server validates and persists selection"]
Validate --> Redirect["Redirect to selected.workspace_url"]
Redirect --> Reload["Reload dashboard with new active context"]
```

**Diagram sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [__init__.py:2633-2671](file://app/__init__.py#L2633-L2671)
- [base_user_dashboard.html:111-120](file://templates/user/base_user_dashboard.html#L111-L120)

**Section sources**
- [workspace_context_switcher.html:1-27](file://templates/components/workspace_context_switcher.html#L1-L27)
- [__init__.py:2633-2671](file://app/__init__.py#L2633-L2671)
- [test_stage4b9_context_switch_nav_e2e.py:173-200](file://tests/test_stage4b9_context_switch_nav_e2e.py#L173-L200)

### Security Considerations

| Concern | Implementation |
|---|---|
| Context validation | All requests pass through `validate_context`, which normalizes input and checks live assignments. |
| Cross-context permissions | `resolve_effective_permissions` and `can_in_context` resolve capabilities per context at request time. |
| Session isolation | Only `active_context_type`, `active_context_id`, and `active_role` are persisted. No permissions or internal IDs are stored. |
| Request-local overrides | `set_request_context` stores the descriptor on `g` for the current request only. |
| Stale selection handling | `get_active_context` revalidates on every call and clears invalid selections to Personal. |
| Open redirect prevention | Safe redirects use same-origin allowlists; arbitrary `next` values are not trusted. |
| Domain guards | Existing domain ownership and policy checks remain authoritative. Context selection does not replace them. |

The specification explicitly states that context switching is not authentication switching, role assignment, impersonation, or a permission snapshot. A forged organisation, event, property, vehicle, driver, role, or redirect value cannot establish authority because it is resolved against the authenticated user's live assignments.

**Section sources**
- [context.py:613-656](file://app/auth/context.py#L613-L656)
- [context.py:823-892](file://app/auth/context.py#L823-L892)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:238-259](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L238-L259)
- [UNIFIED_IDENTITY_CONTEXT_SPEC.md:401-421](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L401-L421)

## Dependency Analysis
The resolver depends on domain models through lazy imports to avoid circular dependencies. Permission resolution delegates to existing global, organisation, event, transport, and accommodation policy services.

```mermaid
graph LR
ContextModule["app/auth/context.py"] --> PersonalAdapter["_personal_context"]
ContextModule --> GlobalAdapter["_global_contexts"]
ContextModule --> OrgAdapter["_organisation_contexts"]
ContextModule --> EventAdapter["_event_contexts"]
ContextModule --> DriverAdapter["_driver_contexts"]
ContextModule --> HostAdapter["_host_contexts"]
ContextModule --> WorkspaceURL["_workspace_url"]
ContextModule --> Policy["resolve_effective_permissions"]
Templates["Templates"] --> ContextModule
Switcher["Switcher Component"] --> AuthRoute["Authentication Route"]
AuthRoute --> ContextModule
```

**Diagram sources**
- [context.py:204-584](file://app/auth/context.py#L204-L584)
- [context.py:823-892](file://app/auth/context.py#L823-L892)

**Section sources**
- [context.py:204-584](file://app/auth/context.py#L204-L584)
- [context.py:823-892](file://app/auth/context.py#L823-L892)

## Performance Considerations
- Lazy imports prevent heavy domain modules from loading during auth initialization.
- `get_available_contexts` performs database queries once per call; avoid calling it repeatedly inside tight loops.
- `resolve_effective_permissions` resolves permissions per request and does not cache results in session.
- Workspace URL resolution uses Flask’s `url_for` with fallback handling to avoid rendering errors.
- Tests verify that workspace URLs target registered dashboards and never expose internal primary keys.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

| Symptom | Likely Cause | Resolution |
|---|---|---|
| Switch rejected with invalid context | Missing or malformed public ID, unknown type, or role mismatch | Verify `ContextRequest.from_value` normalization and submitted fields. |
| Navigation still shows Personal after switch | Session keys not written or stale selection cleared | Confirm `switch_context` wrote `active_context_type`, `active_context_id`, and `active_role`. |
| Deep link does not select workspace | Ambiguous workspace type or missing exact public ID | Supply the exact `public_id`; ambiguous types return `None`. |
| Host dashboard redirects unexpectedly | Active context is not `accommodation_host` and request-local resolution failed | Ensure the user has a live host assignment and required membership permissions. |
| Template shows no switcher options | `available_contexts` is empty or only one context exists | Confirm `get_available_contexts` returns more than one descriptor. |
| Internal ID appears in URL | Legacy slug conversion or endpoint mapping issue | Verify `_organisation_public_id_to_slug` and workspace endpoint mapping. |

**Section sources**
- [context.py:613-656](file://app/auth/context.py#L613-L656)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [routes.py:4556-4716](file://app/accommodation/routes.py#L4556-L4716)
- [test_auth_context.py:121-149](file://tests/test_auth_context.py#L121-L149)

## Conclusion
Context switching provides a secure, session-scoped way for one authenticated user to operate across personal, organization, event, driver, accommodation host, and platform workspaces. The resolver normalizes inputs, validates against live assignments, persists only minimal selection keys, and resolves effective permissions per request. Workspace URLs are generated from registered endpoints using public identifiers, and the UI integrates through a CSRF-protected switcher component. Security relies on fail-closed validation, request-local overrides, and strict separation between context selection and domain authority.

[No sources needed since this section summarizes without analyzing specific files]