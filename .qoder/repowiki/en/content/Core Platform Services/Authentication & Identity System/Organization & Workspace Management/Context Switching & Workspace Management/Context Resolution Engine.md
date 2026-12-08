# Context Resolution Engine

<cite>
**Referenced Files in This Document**
- [context.py](file://app/auth/context.py)
- [test_auth_context.py](file://tests/test_auth_context.py)
- [test_driver_context_recovery.py](file://tests/test_driver_context_recovery.py)
- [test_nav_follows_active_context.py](file://tests/test_nav_follows_active_context.py)
- [test_stage4b8_context_switch_e2e_proof.py](file://tests/test_stage4b8_context_switch_e2e_proof.py)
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
This document explains the context resolution engine that determines and validates operating contexts for authenticated users. It covers:
- The `ContextDescriptor` dataclass structure
- The `ContextType` enumeration values
- The `ContextRequest` normalization process
- The resolution algorithms for personal, global, organisation, event, driver, and host contexts
- Validation logic through `validate_context`
- Session-based persistence using `_SESSION_KEYS`
- Priority ranking via `CONTEXT_PRIORITY`
- Practical flows including URL-based targeting and programmatic resolution
- Security considerations such as cross-context permission validation and session isolation

The engine is designed to be fail-closed, database-backed, and request-scoped where appropriate, ensuring that a user’s identity never changes during context switching and that only eligible assignments become active.

## Project Structure
The context resolution engine lives primarily under the authentication module, with tests validating behavior across unit, integration, and end-to-end scenarios.

```mermaid
graph TB
A["app/auth/context.py"] --> B["ContextType enum"]
A --> C["ContextRequest normalizer"]
A --> D["ContextDescriptor model"]
A --> E["_personal_context"]
A --> F["_global_contexts"]
A --> G["_organisation_contexts"]
A --> H["_event_contexts"]
A --> I["_driver_contexts"]
A --> J["_host_contexts"]
A --> K["validate_context"]
A --> L["switch_context / set_request_context"]
A --> M["get_active_context"]
A --> N["resolve_effective_permissions"]
A --> O["active_context_required decorators"]
```

**Diagram sources**
- [context.py:19-25](file://app/auth/context.py#L19-L25)
- [context.py:28-61](file://app/auth/context.py#L28-L61)
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:204-212](file://app/auth/context.py#L204-L212)
- [context.py:308-332](file://app/auth/context.py#L308-L332)
- [context.py:335-366](file://app/auth/context.py#L335-L366)
- [context.py:369-493](file://app/auth/context.py#L369-L493)
- [context.py:496-527](file://app/auth/context.py#L496-L527)
- [context.py:530-584](file://app/auth/context.py#L530-L584)
- [context.py:613-632](file://app/auth/context.py#L613-L632)
- [context.py:635-656](file://app/auth/context.py#L635-L656)
- [context.py:665-682](file://app/auth/context.py#L665-L682)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [context.py:895-959](file://app/auth/context.py#L895-L959)

**Section sources**
- [context.py:1-1103](file://app/auth/context.py#L1-L1103)

## Core Components
- `ContextType`: Enumeration defining supported operating contexts: personal, organisation, event, driver, accommodation_host, platform.
- `ContextRequest`: Normalized input accepted by the resolver, supporting aliases and optional role/next fields.
- `ContextDescriptor`: Safe representation of an eligible context, including label, workspace URL, and metadata used for permission lookups.
- `_SESSION_KEYS`: Canonical session keys for active context selection.
- `validate_context`: Validates a requested context against live assignments and returns a descriptor or None.
- `switch_context`: Persists validated context into session safely.
- `set_request_context`: Sets a request-local context without mutating session.
- `get_active_context`: Resolves the effective context from session or request-local override.
- `resolve_effective_permissions`: Computes permissions scoped to the active context.
- `active_context_required`, `workspace_context_entry_required`, `event_owner_context_required`, `event_hub_context_required`: Decorators enforcing context requirements on routes.

**Section sources**
- [context.py:19-25](file://app/auth/context.py#L19-L25)
- [context.py:28-61](file://app/auth/context.py#L28-L61)
- [context.py:64-92](file://app/auth/context.py#L64-L92)
- [context.py:98-104](file://app/auth/context.py#L98-L104)
- [context.py:613-632](file://app/auth/context.py#L613-L632)
- [context.py:635-656](file://app/auth/context.py#L635-L656)
- [context.py:665-682](file://app/auth/context.py#L665-L682)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [context.py:895-959](file://app/auth/context.py#L895-L959)

## Architecture Overview
The engine resolves contexts by scanning available assignments for the current user, validating requests against those assignments, and persisting selections securely. It supports both session-wide selection and request-local overrides for URL-driven entry points.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Flask Route"
participant Resolver as "validate_context"
participant Session as "Flask Session"
participant DB as "Database"
participant Perm as "Permission Resolver"
Client->>Route : POST /switch-context {type, id/public_id, role}
Route->>Resolver : validate_context(user, request)
Resolver->>DB : Query memberships/roles/events/driver/host
DB-->>Resolver : Live assignments
Resolver-->>Route : ContextDescriptor or None
alt Valid
Route->>Session : Write active_context_type/id/role
Route-->>Client : 200 {success, redirect}
else Invalid
Route-->>Client : 400 {success=false}
end
Note over Client,Perm : Later requests use get_active_context + resolve_effective_permissions
```

**Diagram sources**
- [context.py:613-632](file://app/auth/context.py#L613-L632)
- [context.py:635-656](file://app/auth/context.py#L635-L656)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

## Detailed Component Analysis

### ContextType Enumeration
Supported values:
- personal
- organisation
- event
- driver
- accommodation_host
- platform

These types define the scope of the operating context and influence workspace URLs, permission resolution, and default routing.

**Section sources**
- [context.py:19-25](file://app/auth/context.py#L19-L25)

### ContextRequest Normalization
`ContextRequest.from_value` accepts mappings and normalizes:
- type (with aliases like individual→personal, organization→organisation)
- public_id (from id or public_id)
- role (trimmed string or None)
- next (optional redirect target)

Invalid inputs raise ValueError; unsupported types are rejected early.

```mermaid
flowchart TD
Start(["Input Mapping"]) --> CheckType["Normalize 'type' with aliases"]
CheckType --> ValidateType{"Valid ContextType?"}
ValidateType --> |No| Error["Raise ValueError"]
ValidateType --> |Yes| NormalizeId["Normalize 'public_id' from 'id'/'public_id'"]
NormalizeId --> TrimRole["Trim 'role' if present"]
TrimRole --> Build["Build ContextRequest(type, public_id, role, next)"]
Build --> End(["Normalized Request"])
```

**Diagram sources**
- [context.py:37-61](file://app/auth/context.py#L37-L61)

**Section sources**
- [context.py:37-61](file://app/auth/context.py#L37-L61)

### ContextDescriptor Dataclass
Represents an eligible context with:
- type
- public_id
- label
- role
- workspace_url
- permission_lookup_metadata (internal, not serialized)

Provides dict-like access and serialization via `to_dict`.

**Section sources**
- [context.py:64-92](file://app/auth/context.py#L64-L92)

### Resolution Algorithms

#### Personal Context
Always available for live users; no public_id; role is “user”.

**Section sources**
- [context.py:204-212](file://app/auth/context.py#L204-L212)

#### Global Contexts
Scans global roles scoped to “global”, excluding provider participation roles (“independent_driver”, “independent_host”). Produces platform contexts with labels derived from role names.

**Section sources**
- [context.py:308-332](file://app/auth/context.py#L308-L332)

#### Organisation Contexts
Iterates memberships, checks live status, ensures public_id exists, and includes roles per membership. Builds descriptors with organisation metadata.

**Section sources**
- [context.py:335-366](file://app/auth/context.py#L335-L366)

#### Event Contexts
Combines three sources:
1. EventRole assignments
2. Individual canonical ownership
3. Organization-owned events where user has org_owner/org_admin

Deduplicates by event id and filters blocked states.

**Section sources**
- [context.py:369-493](file://app/auth/context.py#L369-L493)

#### Driver Contexts
Loads driver profile, blocks certain compliance states, and creates a driver context if a public identifier exists. Workspace access is participation-only; operational go-live gates are enforced elsewhere.

**Section sources**
- [context.py:496-527](file://app/auth/context.py#L496-L527)

#### Host Contexts
Checks can_host capability and profile state, plus organisational hosting permissions. Creates host contexts for eligible users and organisations.

**Section sources**
- [context.py:530-584](file://app/auth/context.py#L530-L584)

### Validation Logic: validate_context
- Rejects non-live users
- Normalizes request via `ContextRequest.from_value`
- For personal: ensures no public_id and role is None or “user”
- Otherwise matches against available contexts by type, public_id, and optional role
- Returns descriptor or None

**Section sources**
- [context.py:613-632](file://app/auth/context.py#L613-L632)

### Session-Based Persistence
Keys stored:
- active_context_type
- active_context_id
- active_role

`switch_context` writes these after successful validation. `clear_active_context` resets to personal.

**Section sources**
- [context.py:98-104](file://app/auth/context.py#L98-L104)
- [context.py:635-656](file://app/auth/context.py#L635-L656)

### Priority Ranking: CONTEXT_PRIORITY
Priority tuple defines preference order:
- platform
- personal

`resolve_default_context` scans priorities and selects the first eligible context, sorting multiple platform contexts by role level.

**Section sources**
- [context.py:728-731](file://app/auth/context.py#L728-L731)
- [context.py:746-777](file://app/auth/context.py#L746-L777)

### URL-Based Context Targeting
`set_request_context` sets a request-local context on Flask’s `g` object without modifying session. `resolve_request_context` enforces exactly one match for unambiguous workspace entry.

**Section sources**
- [context.py:665-682](file://app/auth/context.py#L665-L682)
- [context.py:685-721](file://app/auth/context.py#L685-L721)

### Programmatic Context Resolution Patterns
- `get_available_contexts(user)` returns all eligible contexts in stable order
- `get_active_context(user)` resolves session or request-local context
- `resolve_effective_permissions(user, context)` computes scoped permissions
- Decorators enforce required contexts on routes

**Section sources**
- [context.py:587-610](file://app/auth/context.py#L587-L610)
- [context.py:780-820](file://app/auth/context.py#L780-L820)
- [context.py:823-879](file://app/auth/context.py#L823-L879)
- [context.py:895-959](file://app/auth/context.py#L895-L959)

### Practical Examples

#### Context Switch Flow
A client posts a switch request; the server validates against live assignments, persists selection, and returns a redirect. Subsequent requests read the active context from session and compute permissions accordingly.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Auth as "Auth Route"
participant Ctx as "context.switch_context"
participant Sess as "Session"
participant Next as "Redirect Target"
Client->>Auth : POST /switch-context {type, id, role}
Auth->>Ctx : validate_context(user, payload)
Ctx-->>Auth : ContextDescriptor or raises
Auth->>Sess : Write active_context_type/id/role
Auth-->>Client : 200 {redirect}
Client->>Next : GET dashboard
Next->>Sess : Read active context
Next-->>Client : Render with scoped permissions
```

**Diagram sources**
- [context.py:635-656](file://app/auth/context.py#L635-L656)
- [context.py:780-820](file://app/auth/context.py#L780-L820)

#### URL-Based Driver Workspace Entry
A bookmarked driver dashboard URL resolves a request-local context without changing session. Operational go-live remains gated independently.

**Section sources**
- [test_driver_context_recovery.py:53-98](file://tests/test_driver_context_recovery.py#L53-L98)
- [test_driver_context_recovery.py:112-156](file://tests/test_driver_context_recovery.py#L112-L156)

#### Navigation Follows Active Context
Navigation must reflect the canonical active context even when legacy keys exist. Tests prove that Personal selection overrides stale organisation keys.

**Section sources**
- [test_nav_follows_active_context.py:141-172](file://tests/test_nav_follows_active_context.py#L141-L172)
- [test_nav_follows_active_context.py:174-194](file://tests/test_nav_follows_active_context.py#L174-L194)

### Security Considerations

#### Cross-Context Permissions Validation
- `resolve_effective_permissions` computes permissions based on context type:
  - Personal: global roles and permissions
  - Platform: role-specific permissions
  - Organisation: membership-based effective permissions
  - Event: event role permissions
  - Driver/Host: fixed capability sets
- Fail-closed predicates ensure missing permissions deny access.

**Section sources**
- [context.py:823-879](file://app/auth/context.py#L823-L879)

#### Session Isolation Mechanisms
- Only canonical keys are written during switch; legacy keys remain but do not override canonical selection.
- Request-local context is isolated per request and does not leak across tabs.
- Foreign or forged contexts are rejected without altering session state.

**Section sources**
- [context.py:635-656](file://app/auth/context.py#L635-L656)
- [context.py:665-682](file://app/auth/context.py#L665-L682)
- [test_stage4b8_context_switch_e2e_proof.py:291-326](file://tests/test_stage4b8_context_switch_e2e_proof.py#L291-L326)

## Dependency Analysis
The context engine depends on:
- Flask request/session/g objects
- Identity models (Organisation, OrganisationMember, User)
- Event models (Event, EventRole)
- Transport models (DriverProfile)
- Accommodation services (AccommodationIdentityService)
- Permission models (Role, Permission, RolePermission)

It uses lazy imports to avoid import-order coupling and provides fallbacks when models are unavailable.

```mermaid
graph TB
Ctx["context.py"] --> Id["identity.models.*"]
Ctx --> Ev["events.models.*"]
Ctx --> Tr["transport.models.*"]
Ctx --> Ac["accommodation.services.identity_service"]
Ctx --> Perm["identity.models.roles_permission"]
Ctx --> Fl["flask.request/session/g"]
```

**Diagram sources**
- [context.py:223-282](file://app/auth/context.py#L223-L282)
- [context.py:379-493](file://app/auth/context.py#L379-L493)
- [context.py:530-584](file://app/auth/context.py#L530-L584)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

**Section sources**
- [context.py:223-282](file://app/auth/context.py#L223-L282)
- [context.py:379-493](file://app/auth/context.py#L379-L493)
- [context.py:530-584](file://app/auth/context.py#L530-L584)
- [context.py:823-879](file://app/auth/context.py#L823-L879)

## Performance Considerations
- Lazy imports prevent heavy module loading at startup.
- Database queries are guarded with try/except to return None gracefully when interfaces are unavailable.
- Deduplication by event id avoids redundant descriptors.
- Permission resolution is computed at request time and not cached in session, ensuring freshness.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid context switch: Ensure the requested type, public_id, and role match an assigned context.
- Stale navigation: Verify canonical session keys (`active_context_type`, `active_context_id`, `active_role`) override legacy keys.
- Driver workspace access: Confirm driver profile exists and is not blocked; operational go-live is separate from workspace entry.
- Event hub access: Requires coordination authority; verify event ownership or org admin role.

**Section sources**
- [test_auth_context.py:214-225](file://tests/test_auth_context.py#L214-L225)
- [test_nav_follows_active_context.py:141-172](file://tests/test_nav_follows_active_context.py#L141-L172)
- [test_driver_context_recovery.py:76-98](file://tests/test_driver_context_recovery.py#L76-L98)

## Conclusion
The context resolution engine provides a robust, secure, and flexible mechanism for determining and validating operating contexts. It normalizes inputs, validates against live assignments, persists selections safely, and enforces context-aware permissions. URL-based targeting and programmatic APIs support diverse usage patterns while maintaining strict security boundaries and session isolation.

[No sources needed since this section summarizes without analyzing specific files]