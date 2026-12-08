# Session Context Persistence

<cite>
**Referenced Files in This Document**
- [app/auth/context.py](file://app/auth/context.py)
- [app/auth/routes.py](file://app/auth/routes.py)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
- [app/Documentation/NAV_REDESIGN_PASS_6.md](file://app/Documentation/NAV_REDESIGN_PASS_6.md)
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
This document explains session-based context persistence for the application’s active operating context. It covers how the system stores and retrieves the current context across requests, defines the canonical session keys, documents the functions responsible for clearing, switching, and resolving context, and details the request-local override mechanism used by workspace entry points. Security considerations such as validation before persistence and session fixation prevention are included.

## Project Structure
The relevant implementation is centered around:
- Canonical context resolution and persistence helpers in `app/auth/context.py`.
- HTTP endpoints that accept context switch requests in `app/auth/routes.py`.
- Contract documentation describing the canonical session keys in `app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md`.
- Navigation behavior notes in `app/Documentation/NAV_REDESIGN_PASS_6.md`.

```mermaid
graph TB
Client["Browser / Client"] --> SwitchRoute["POST /switch-context<br/>app/auth/routes.py"]
SwitchRoute --> SwitchContext["switch_context()<br/>app/auth/context.py"]
SwitchContext --> Validate["validate_context()<br/>app/auth/context.py"]
SwitchContext --> Persist["Write _SESSION_KEYS<br/>session['active_context_type']<br/>session['active_context_id']<br/>session['active_role']"]
Client --> GetActive["get_active_context()<br/>app/auth/context.py"]
GetActive --> ResolveSession["Read _SESSION_KEYS<br/>Validate against live data"]
GetActive --> RequestOverride["Resolve g._afcon360_request_context<br/>request-local override"]
```

**Diagram sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/auth/context.py:613-632](file://app/auth/context.py#L613-L632)
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)

**Section sources**
- [app/auth/context.py:1-105](file://app/auth/context.py#L1-L105)
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:341-343](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L341-L343)

## Core Components
- Canonical session keys: `_SESSION_KEYS` includes `active_context_type`, `active_context_id`, and `active_role`. These are the only persistent fields written during a context switch.
- Data types:
  - `active_context_type`: string enum value from `ContextType` (e.g., `personal`, `organisation`, `event`, `driver`, `accommodation_host`, `platform`).
  - `active_context_id`: optional public identifier string; may be `None` for personal or platform contexts where no scoped ID applies.
  - `active_role`: optional role string associated with the selected context (e.g., `user`, `owner`, `org_admin`, `driver`).
- Validation rules:
  - The requested context must match an eligible descriptor returned by `get_available_contexts(user)`.
  - For `personal`, `public_id` must be `None` and `role` must be `None` or `"user"`.
  - Legacy fallback keys (`current_context`, `current_org_id`) are read-only compatibility paths and are never written by the canonical path.
- Persistence:
  - Only the three canonical keys are written to the session by `switch_context()`.
  - `clear_active_context()` removes only these keys and returns the Personal context descriptor.
- Retrieval:
  - `get_active_context(user)` reads the canonical keys, validates them against live data, falls back to legacy keys when present, and returns Personal if invalid or absent.
- Request-local override:
  - `set_request_context(user, requested)` validates and stores a per-request descriptor on Flask’s `g._afcon360_request_context`, scoped by the user’s public identity key.
  - `resolve_request_context(user, context_type, *, public_id=None, role=None)` finds exactly one matching live assignment and sets the request-local override via `set_request_context()`.

**Section sources**
- [app/auth/context.py:98-105](file://app/auth/context.py#L98-L105)
- [app/auth/context.py:613-632](file://app/auth/context.py#L613-L632)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/auth/context.py:659-721](file://app/auth/context.py#L659-L721)
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:341-343](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L341-L343)

## Architecture Overview
The context persistence architecture separates three concerns:
- Selection and validation: `validate_context()` ensures the requested context is eligible for the authenticated user.
- Persistence: `switch_context()` writes only canonical keys to the session.
- Resolution: `get_active_context()` revalidates stored keys at request time and honors request-local overrides.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Route as "auth.switch_context()"
participant Resolver as "context.switch_context()"
participant Validator as "context.validate_context()"
participant Session as "Flask session"
participant Reader as "context.get_active_context()"
Browser->>Route : POST /switch-context {type, public_id, role}
Route->>Resolver : switch_context(user, payload)
Resolver->>Validator : validate_context(user, payload)
Validator-->>Resolver : ContextDescriptor or None
alt Valid
Resolver->>Session : write active_context_type/id/role
Resolver-->>Route : ContextDescriptor
Route-->>Browser : redirect or JSON response
else Invalid
Resolver-->>Route : raise ContextSwitchError
Route-->>Browser : error response
end
Note over Reader : On subsequent requests
Reader->>Session : read active_context_type/id/role
Reader->>Validator : validate_context(user, stored)
alt Valid
Reader-->>Reader : return ContextDescriptor
else Invalid
Reader->>Reader : clear_active_context()
Reader-->>Reader : return Personal descriptor
end
```

**Diagram sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/auth/context.py:613-632](file://app/auth/context.py#L613-L632)
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)

## Detailed Component Analysis

### Session Keys and Data Types
- `_SESSION_KEYS = ("active_context_type", "active_context_id", "active_role")`.
- `active_context_type`:
  - Type: string from `ContextType`.
  - Values: `personal`, `organisation`, `event`, `driver`, `accommodation_host`, `platform`.
- `active_context_id`:
  - Type: optional string.
  - Meaning: public identifier for the scoped resource (e.g., organisation slug/public_id, event public_id, driver public_id). May be `None` for personal/platform contexts.
- `active_role`:
  - Type: optional string.
  - Meaning: role label associated with the selected context (e.g., `user`, `owner`, `org_admin`, `driver`).

Validation and normalization:
- `ContextRequest.from_value()` normalizes input aliases (`individual → personal`, `organization → organisation`) and coerces `id`/`public_id` into a string or `None`.
- `validate_context()` enforces eligibility by comparing against `get_available_contexts(user)`.

Persistence contract:
- `switch_context()` writes only the three canonical keys.
- `clear_active_context()` removes only these keys and returns Personal.

**Section sources**
- [app/auth/context.py:28-61](file://app/auth/context.py#L28-L61)
- [app/auth/context.py:98-105](file://app/auth/context.py#L98-L105)
- [app/auth/context.py:613-632](file://app/auth/context.py#L613-L632)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:341-343](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L341-L343)

### clear_active_context
Purpose:
- Reset the active context to Personal by removing only the canonical session keys.

Behavior:
- Pops `active_context_type`, `active_context_id`, and `active_role` from the session.
- Returns a Personal `ContextDescriptor` with a computed workspace URL.

Use cases:
- After logout, all session keys including context keys are cleared explicitly.
- When `get_active_context()` detects stale or invalid stored context, it calls `clear_active_context()` and returns Personal.

```mermaid
flowchart TD
Start(["clear_active_context()"]) --> PopKeys["Pop active_context_type,<br/>active_context_id,<br/>active_role"]
PopKeys --> ReturnPersonal["Return Personal ContextDescriptor"]
ReturnPersonal --> End(["Done"])
```

**Diagram sources**
- [app/auth/context.py:635-645](file://app/auth/context.py#L635-L645)

**Section sources**
- [app/auth/context.py:635-645](file://app/auth/context.py#L635-L645)
- [app/auth/routes.py:1381-1411](file://app/auth/routes.py#L1381-L1411)

### switch_context
Purpose:
- Validate and persist an eligible context without modifying user assignments.

Behavior:
- Calls `validate_context(user, requested)`.
- If valid, writes `active_context_type`, `active_context_id`, and `active_role` to the session.
- Raises `ContextSwitchError` if the requested context is invalid or not assigned.

HTTP integration:
- `POST /switch-context` accepts form or JSON payloads, validates CSRF, normalizes via `ContextRequest.from_value`, persists through `switch_context()`, and redirects or returns JSON.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "auth.switch_context()"
participant Ctx as "context.switch_context()"
participant Val as "context.validate_context()"
participant Sess as "Flask session"
Client->>Route : POST /switch-context
Route->>Ctx : switch_context(user, normalized_payload)
Ctx->>Val : validate_context(user, payload)
Val-->>Ctx : ContextDescriptor or None
alt Valid
Ctx->>Sess : write active_context_type/id/role
Ctx-->>Route : ContextDescriptor
Route-->>Client : redirect or JSON
else Invalid
Ctx-->>Route : raise ContextSwitchError
Route-->>Client : error
end
```

**Diagram sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:648-656](file://app/auth/context.py#L648-L656)
- [app/auth/context.py:613-632](file://app/auth/context.py#L613-L632)

**Section sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:648-656](file://app/auth/context.py#L648-L656)

### get_active_context
Purpose:
- Retrieve the current context after fresh database-backed validation.

Behavior:
- If the user is not live, returns Personal.
- Honors request-local override stored under `g._afcon360_request_context` if it matches the current user’s identity key.
- Reads canonical keys from the session.
- Falls back to legacy keys (`current_context`, `current_org_id`) for read-only compatibility; legacy values are never written by the canonical path.
- Re-validates the stored request; if invalid, clears the session context and returns Personal.

```mermaid
flowchart TD
Start(["get_active_context(user)"]) --> LiveCheck{"User live?"}
LiveCheck --> |No| Personal["Return Personal descriptor"]
LiveCheck --> |Yes| ReqOverride{"Has request-local override<br/>for this user?"}
ReqOverride --> |Yes| ReturnOverride["Return request-local descriptor"]
ReqOverride --> |No| ReadSession["Read active_context_type/id/role"]
ReadSession --> HasType{"active_context_type present?"}
HasType --> |No| LegacyFallback["Try legacy current_context/current_org_id"]
LegacyFallback --> LegacyValid{"Legacy valid?"}
LegacyValid --> |Yes| ReturnLegacy["Return legacy descriptor"]
LegacyValid --> |No| Personal
HasType --> |Yes| BuildRequest["Build request dict from session"]
BuildRequest --> ValidateStored["validate_context(user, stored)"]
ValidateStored --> StoredValid{"Valid?"}
StoredValid --> |Yes| ReturnStored["Return descriptor"]
StoredValid --> |No| ClearAndPersonal["clear_active_context()<br/>return Personal"]
```

**Diagram sources**
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)

**Section sources**
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)

### Request-local context override: set_request_context and resolve_request_context
Purpose:
- Provide a validated, request-scoped context without mutating the session. Used by workspace entry points and decorators.

Key behaviors:
- `set_request_context(user, requested)`:
  - Requires an active request context and a live user.
  - Validates via `validate_context()`.
  - Stores `(user_key, descriptor)` on `g._afcon360_request_context`, where `user_key` is derived from the user’s public identity.
- `resolve_request_context(user, context_type, *, public_id=None, role=None)`:
  - Finds exactly one matching live assignment for the given type and optional filters.
  - Sets the request-local override via `set_request_context()`.

Usage patterns:
- Workspace landing pages use `workspace_context_entry_required()` to attempt `resolve_request_context()` when the active context does not match the required type.
- Event owner decorator uses `set_request_context()` to scope the current request to a specific event without changing the session.

```mermaid
sequenceDiagram
participant View as "Workspace view"
participant Decorator as "workspace_context_entry_required()"
participant Resolver as "resolve_request_context()"
participant Setter as "set_request_context()"
participant G as "Flask g"
View->>Decorator : wrapped(*args, **kwargs)
Decorator->>Decorator : get_active_context(current_user)
alt Active type != required
Decorator->>Resolver : resolve_request_context(user, required_type)
Resolver->>Setter : set_request_context(user, normalized)
Setter->>G : g._afcon360_request_context = (user_key, descriptor)
Setter-->>Resolver : descriptor
Resolver-->>Decorator : descriptor
end
Decorator-->>View : proceed or 403
```

**Diagram sources**
- [app/auth/context.py:665-682](file://app/auth/context.py#L665-L682)
- [app/auth/context.py:685-721](file://app/auth/context.py#L685-L721)
- [app/auth/context.py:935-959](file://app/auth/context.py#L935-L959)

**Section sources**
- [app/auth/context.py:659-721](file://app/auth/context.py#L659-L721)
- [app/auth/context.py:935-959](file://app/auth/context.py#L935-L959)

### Practical Examples

#### Context switching workflow
- A user submits a POST to `/switch-context` with `{type, public_id, role}`.
- The route normalizes the payload using `ContextRequest.from_value()`.
- `switch_context()` validates against `get_available_contexts(user)` and persists only the canonical keys.
- The client is redirected to the resolved workspace URL or receives a JSON response.

References:
- Endpoint definition and CSRF note: `app/auth/routes.py:1552-1569`.
- Normalization and validation: `app/auth/context.py:28-61`, `app/auth/context.py:613-632`.
- Persistence: `app/auth/context.py:648-656`.

#### Session cleanup procedures
- Logout clears all session data, including the canonical context keys.
- Stale context is automatically cleared by `get_active_context()` when validation fails.

References:
- Logout cleanup: `app/auth/routes.py:1381-1411`.
- Automatic clearance on invalid stored context: `app/auth/context.py:780-820`.

#### Request-scoped context overrides
- A workspace landing page attempts to resolve a single live assignment via `resolve_request_context()`.
- If successful, `set_request_context()` stores the descriptor on `g._afcon360_request_context` scoped to the current user.
- Subsequent reads via `get_active_context()` honor the request-local override for that request only.

References:
- Resolution and storage: `app/auth/context.py:665-721`.
- Decorator usage: `app/auth/context.py:935-959`.

## Dependency Analysis
- `app/auth/context.py` is the central module for context resolution, validation, persistence, and request-local scoping.
- `app/auth/routes.py` exposes the HTTP endpoint that triggers persistence.
- `app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md` documents the canonical session keys.
- `app/Documentation/NAV_REDESIGN_PASS_6.md` references navigation behavior tied to context switching.

```mermaid
graph LR
Routes["app/auth/routes.py"] --> Context["app/auth/context.py"]
DocsSpec["app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md"] --> Context
DocsNav["app/Documentation/NAV_REDESIGN_PASS_6.md"] --> Routes
```

**Diagram sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:341-343](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L341-L343)
- [app/Documentation/NAV_REDESIGN_PASS_6.md:574-580](file://app/Documentation/NAV_REDESIGN_PASS_6.md#L574-L580)

**Section sources**
- [app/auth/routes.py:1552-1569](file://app/auth/routes.py#L1552-L1569)
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:341-343](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L341-L343)
- [app/Documentation/NAV_REDESIGN_PASS_6.md:574-580](file://app/Documentation/NAV_REDESIGN_PASS_6.md#L574-L580)

## Performance Considerations
- Validation always queries live data through `get_available_contexts(user)` and model-specific loaders; avoid caching results in the session.
- `resolve_effective_permissions()` resolves capabilities at request time and should not be memoized in session state.
- Prefer request-local overrides for workspace entry to avoid unnecessary session writes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Stale context after permission changes:
  - `get_active_context()` will detect invalid stored context and call `clear_active_context()`, returning Personal. Ensure protected routes rely on `get_active_context()` rather than raw session reads.
- Context switch rejected:
  - `switch_context()` raises `ContextSwitchError` when `validate_context()` returns `None`. Verify the payload matches an available context and that `public_id`/`role` align with the descriptor.
- Request-local override not applied:
  - Confirm `has_request_context()` is true and the user is live. Ensure `resolve_request_context()` finds exactly one match; ambiguous matches return `None`.
- Logout did not clear context:
  - Verify the logout handler clears `active_context_type`, `active_context_id`, and `active_role`.

**Section sources**
- [app/auth/context.py:635-656](file://app/auth/context.py#L635-L656)
- [app/auth/context.py:780-820](file://app/auth/context.py#L780-L820)
- [app/auth/routes.py:1381-1411](file://app/auth/routes.py#L1381-L1411)

## Conclusion
The session-based context persistence layer enforces a strict contract:
- Only canonical keys (`active_context_type`, `active_context_id`, `active_role`) are persisted.
- All stored values are revalidated on every request.
- Request-local overrides provide safe, per-request scoping without altering the session.
- Cleanup occurs on logout and when stored context becomes invalid.

This design minimizes risk by validating before persistence, failing closed on invalid state, and avoiding session fixation by never trusting unvalidated inputs and by clearing sensitive keys on logout.

[No sources needed since this section summarizes without analyzing specific files]