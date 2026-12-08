# Development Rules & Guidelines

<cite>
**Referenced Files in This Document**
- [.pre-commit-config.yaml](file://.pre-commit-config.yaml)
- [app/models/base.py](file://app/models/base.py)
- [app/utils/id_guard.py](file://app/utils/id_guard.py)
- [app/utils/module_guard.py](file://app/utils/module_guard.py)
- [app/utils/idempotency.py](file://app/utils/idempotency.py)
- [app/Documentation/CSP_POLICY.md](file://app/Documentation/CSP_POLICY.md)
- [tests/test_ui_20_csp.py](file://tests/test_ui_20_csp.py)
- [app/utils/database_timezone.py](file://app/utils/database_timezone.py)
- [tests/test_database_timezone_policy.py](file://tests/test_database_timezone_policy.py)
- [app/core/context.py](file://app/core/context.py)
- [app/tournament/routes.py](file://app/tournament/routes.py)
- [app/events/services.py](file://app/events/services.py)
- [app/auth/ownership.py](file://app/auth/ownership.py)
- [app/utils/module_switch.py](file://app/utils/module_switch.py)
- [app/geo/interfaces.py](file://app/geo/interfaces.py)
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
This document establishes the development rules and guidelines for the Pamoja platform. It codifies domain-agnostic practices, core invariants, coding standards, quality gates, testing expectations, code review norms, contribution workflows, and how these rules align with the platform’s modular architecture. The goal is to make consistent behavior predictable across teams while keeping specialized domains such as events and tournaments isolated and safe to evolve.

## Project Structure
The repository follows a feature-oriented layout where each major capability lives under `app/<feature>` with its own models, services, routes, and utilities. Cross-cutting concerns are centralized under `app/utils`, `app/core`, and shared documentation. Tests live under `tests/` and mirror important runtime contracts.

```mermaid
graph TB
A["app (Flask application)"] --> B["Domain modules<br/>events, transport, accommodation, wallet, geo, admin, auth"]
A --> C["Shared infrastructure<br/>utils, core, models.base"]
A --> D["Configuration and boot<br/>extensions, config, celery_app"]
E["Tests"] --> F["CSP enforcement tests"]
E --> G["Database timezone policy tests"]
H["Pre-commit hooks"] --> I[".pre-commit-config.yaml"]
J["Documentation"] --> K["CSP_POLICY.md"]
```

**Diagram sources**
- [.pre-commit-config.yaml:1-9](file://.pre-commit-config.yaml#L1-L9)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)

**Section sources**
- [.pre-commit-config.yaml:1-9](file://.pre-commit-config.yaml#L1-L9)

## Core Components
This section summarizes the foundational components that enforce the platform’s development rules.

- Base model and soft deletes: All domain models should inherit from the base model to gain automatic timestamps, soft-delete fields, and ID validation hooks.
- Dual ID system: Internal foreign keys use BIGINT; public identifiers are UUID strings validated at runtime.
- Module guards: Optional modules must be gated behind module flags so disabled features degrade gracefully.
- Idempotency: Wallet and event operations must be idempotent to prevent duplicate processing.
- CSP nonce policy: Inline scripts require per-request nonces; report-only mode measures inline-style debt.
- Timezone-aware UTC: PostgreSQL sessions must operate in UTC; time conversions are explicit and fail-closed.
- Workspace context: Request-scoped identity distinguishes actor from effective user for impersonation-safe auditing.
- Ownership preservation: Organization ownership transfers are atomic and audited.
- Adapter pattern: External providers are abstracted via interfaces to keep domain logic stable.

**Section sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)
- [app/core/context.py:1-40](file://app/core/context.py#L1-L40)
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

## Architecture Overview
The platform uses a modular Flask application with clear boundaries between domain modules and shared infrastructure. Domain modules depend on stable interfaces rather than concrete provider implementations. Optional modules are registered and guarded by configuration flags. Security headers and CSP policies are applied centrally, and database session policies ensure UTC consistency.

```mermaid
graph TB
subgraph "Platform"
Boot["Application bootstrap<br/>extensions, config"]
Routes["Route registration<br/>blueprints"]
Modules["Feature modules<br/>events, transport, accommodation,<br/>wallet, geo, admin, auth"]
Utils["Shared utilities<br/>id_guard, module_guard,<br/>idempotency, database_timezone"]
Docs["Policy docs<br/>CSP_POLICY.md"]
Tests["Automated proofs<br/>CSP, timezone policy"]
end
Boot --> Routes
Routes --> Modules
Modules --> Utils
Docs --> Tests
Tests --> Boot
```

**Diagram sources**
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)

## Detailed Component Analysis

### Domain-Agnostic Development Rules
- Build reusable domain capabilities: Encapsulate cross-domain logic in services and utilities under `app/utils` or `app/core`. Avoid importing heavy domain modules at import time to prevent circular dependencies.
- Keep tournament logic isolated: Tournament routes delegate to lazy-loaded services and gate access through module flags.
- Treat Events as optional context: Event-related data may be referenced but should not drive unrelated domain decisions unless explicitly bridged.
- Enforce organization and tenant boundaries: Authorization checks must verify organization membership and roles before mutating org-scoped resources.
- Preserve canonical ownership: Ownership changes must validate current owner, revoke old assignment, assign new role, and audit the action.
- Use adapters for external variation: Provider-specific behavior must be implemented behind interfaces defined in domain-neutral contracts.
- Prove capability before marketing it: New features must have automated tests proving their contract before being exposed publicly.

```mermaid
flowchart TD
Start(["New capability request"]) --> Design["Design service + interface"]
Design --> Implement["Implement adapter behind interface"]
Implement --> Test["Write automated tests"]
Test --> Gate{"Module flag required?"}
Gate --> |Yes| Guard["Add module guard on routes"]
Gate --> |No| Proceed["Proceed"]
Guard --> Proceed
Proceed --> Review["Code review with CSP/timezone checks"]
Review --> Deploy["Deploy behind feature flag"]
Deploy --> Market["Market only after proof"]
```

**Section sources**
- [app/tournament/routes.py:1-36](file://app/tournament/routes.py#L1-L36)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

### Invariants and Enforcement

#### BaseModel inheritance and soft-delete filtering
- All models should inherit from the base model to receive BIGINT primary keys, automatic timestamps, soft-delete fields, and ID validation hooks.
- Soft delete sets `is_deleted=True` and records `deleted_at`; restore clears both.
- Queries must filter out soft-deleted rows unless explicitly including them.

```mermaid
classDiagram
class BaseModel {
+BigInteger id
+Boolean is_deleted
+DateTime deleted_at
+DateTime created_at
+DateTime updated_at
+soft_delete()
+restore()
+save()
}
class TimestampMixin {
+DateTime created_at
+DateTime updated_at
}
BaseModel --|> TimestampMixin : "inherits"
```

**Diagram sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)

**Section sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)

#### BigInteger internal foreign keys with UUID/string public identifiers
- Internal relationships use BIGINT (`id`) for performance and referential integrity.
- Public-facing identifiers are UUID strings (`public_id`) used in APIs, URLs, and sessions.
- Runtime IDGuard validates assignments:
  - Foreign keys ending in `_id` default to BIGINT unless listed as string exceptions.
  - String exceptions reference `users.public_id` or other UUID columns.
  - Public IDs must match UUID patterns; violations raise errors in development.

```mermaid
flowchart TD
Assign["Assign _id field"] --> CheckType{"Column type?"}
CheckType --> |String/Text| ValidateUUID["Validate UUID format"]
CheckType --> |BigInteger| ValidateInt["Validate positive integer"]
ValidateUUID --> Result{"Valid?"}
ValidateInt --> Result
Result --> |Yes| Accept["Accept assignment"]
Result --> |No| Violation["Log violation and raise in dev"]
```

**Diagram sources**
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/models/base.py:84-146](file://app/models/base.py#L84-L146)

**Section sources**
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/models/base.py:84-146](file://app/models/base.py#L84-L146)

#### Module guards on gated routes
- Optional modules must be enabled via `MODULE_FLAGS`.
- Decorator `require_module_enabled` returns a 404 with a disabled template when a module is off.
- Safe URL building falls back to `/module-disabled/<module>` or `#` for missing endpoints.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Tournament route"
participant Guard as "require_module_enabled"
participant Template as "module_disabled.html"
Client->>Route : GET /tournament/
Route->>Guard : check module_enabled("tournament")
alt Module disabled
Guard-->>Route : return 404 with disabled template
Route-->>Client : 404 module_disabled.html
else Module enabled
Guard-->>Route : proceed
Route-->>Client : Render tournament home
end
```

**Diagram sources**
- [app/tournament/routes.py:1-36](file://app/tournament/routes.py#L1-L36)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)

**Section sources**
- [app/tournament/routes.py:1-36](file://app/tournament/routes.py#L1-L36)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/utils/module_switch.py:1-3](file://app/utils/module_switch.py#L1-L3)

#### Idempotency requirements for wallet and event operations
- Use `@idempotent_request` with a stable key strategy:
  - Header-based `Idempotency-Key` for legacy flows.
  - Namespace-based generation excluding service instance for method calls.
  - Custom callable for complex keys.
- Store successful results and optionally errors; respect TTL.
- Event registration uses Redis fast guard with DB uniqueness fallback.

```mermaid
flowchart TD
Start(["Request arrives"]) --> Key{"Idempotency-Key present?"}
Key --> |No| Execute["Execute operation"]
Key --> |Yes| Lookup["Lookup cached result"]
Lookup --> Found{"Found and valid?"}
Found --> |Yes| ReturnCached["Return cached result"]
Found --> |No| Execute
Execute --> Success{"Status < 400 or store_errors?"}
Success --> |Yes| Cache["Cache result"]
Success --> |No| SkipCache["Skip cache"]
Cache --> End(["Done"])
SkipCache --> End
ReturnCached --> End
```

**Diagram sources**
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/events/services.py:73-116](file://app/events/services.py#L73-L116)

**Section sources**
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/events/services.py:73-116](file://app/events/services.py#L73-L116)

#### CSP nonce policy compliance
- Enforced policy blocks inline scripts without matching nonce; inline event handlers are always blocked.
- Report-only policy measures inline-style debt without blocking.
- Nonce must be generated per request and injected consistently into templates.
- Automated tests assert header presence, nonce uniqueness, allowlist drift, and reporting endpoint behavior.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant App as "Flask app"
participant Template as "Jinja template"
Browser->>App : GET page
App->>App : set_csp_nonce()
App-->>Template : inject csp_nonce
Template-->>App : render with nonce="{{ csp_nonce }}"
App-->>Browser : Response with Content-Security-Policy
Note over Browser,App : Inline scripts without nonce are blocked
```

**Diagram sources**
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)

**Section sources**
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)

#### Timezone-aware UTC timestamps
- PostgreSQL sessions must run in UTC; any deviation raises an error.
- Application connections override client defaults to ensure UTC.
- Tests verify raw client sees regional default while app engine sees UTC, and that migrations do not leave implicit transactions open.

```mermaid
flowchart TD
Connect["Open DB connection"] --> Check["SHOW TimeZone"]
Check --> IsUTC{"Is UTC?"}
IsUTC --> |Yes| Proceed["Proceed with UTC semantics"]
IsUTC --> |No| Fail["Raise RuntimeError"]
```

**Diagram sources**
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)

**Section sources**
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)

#### Workspace context behavior
- Request-scoped context stores both actor and effective user.
- Actor is the authenticated user; effective user is impersonated target or actor.
- Services should read effective user for authorization and actor for auditing.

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
- [app/core/context.py:1-40](file://app/core/context.py#L1-L40)

**Section sources**
- [app/core/context.py:1-40](file://app/core/context.py#L1-L40)

#### Preserving canonical ownership
- Ownership transfer validates current owner, ensures role exists, revokes old record, assigns new record, and logs the change.
- Only one `org_owner` should exist per organization at any time.

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant Service as "Ownership service"
participant DB as "Database"
Admin->>Service : transfer_ownership(org_id, from_member, to_member, performed_by)
Service->>DB : get_org_owner(org_id)
DB-->>Service : current owner record
Service->>DB : revoke current owner
Service->>DB : assign new owner role
Service-->>Admin : success with audit log
```

**Diagram sources**
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)

**Section sources**
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)

#### Using adapters for external variation
- Geo domain defines value objects and provider seams (routing, geocoding, tiles).
- Providers implement these interfaces; domain logic depends only on contracts.
- This keeps routing and mapping providers swappable without changing domain services.

```mermaid
classDiagram
class RoutingProvider {
<<abstract>>
+route(origin, destination, profile) RouteResult
+matrix(origins, destinations) List[List[RouteResult]]
}
class GeocodingProvider {
<<abstract>>
+geocode(query, limit) List[GeocodeResult]
+reverse(point) GeocodeResult
}
class TileProvider {
<<abstract>>
+tile_url(layer) str
+is_available() bool
}
class RouteResult {
+distance_m
+duration_s
+geometry
+provider
+resolved
}
class GeocodeResult {
+latitude
+longitude
+display_name
+raw
+provider
+resolved
}
RoutingProvider --> RouteResult : "returns"
GeocodingProvider --> GeocodeResult : "returns"
```

**Diagram sources**
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

**Section sources**
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

### Coding Standards and Naming Conventions
- Model properties must not shadow column names; computed fields use suffixes like `_flag`, `_status`, `_computed`.
- Column names are the source of truth; properties derive values.
- Use snake_case for Python variables and functions; PascalCase for classes.
- Keep imports lazy to avoid circular dependencies; import domain models inside methods when needed.
- Prefer enums for status fields and sanitize inputs before persistence.

**Section sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)

### File Organization Patterns
- Feature modules organize files by responsibility: `models`, `services`, `routes`, `utils`, `state_machine`.
- Shared utilities live under `app/utils`; core abstractions under `app/core`.
- Documentation for security policies resides under `app/Documentation`.
- Tests mirror critical runtime contracts and live under `tests`.

**Section sources**
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)

### Commit Message Guidelines
- Use concise subject lines describing the change and affected module.
- Include rationale for security-sensitive changes (CSP, timezone, ownership).
- Reference related nodes or issues when applicable.
- Ensure commit messages reflect whether a change affects module flags, provider adapters, or public APIs.

### Pre-commit Hooks and Automated Quality Checks
- Configure pre-commit hooks for whitespace, file endings, YAML validation, and large file checks.
- Run CSP and timezone policy tests as part of CI to prevent regressions.
- Add linters and type checkers aligned with project conventions.

**Section sources**
- [.pre-commit-config.yaml:1-9](file://.pre-commit-config.yaml#L1-L9)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)

### Testing Requirements
- Every new capability must include automated tests proving its contract.
- CSP tests assert enforced and report-only policies, nonce propagation, allowlist drift, and reporting endpoint behavior.
- Timezone tests assert UTC enforcement, transaction safety, and Docker compose defaults.
- Idempotency tests should cover key generation, caching, TTL expiration, and error handling.

**Section sources**
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)

### Code Review Processes
- Reviewers must verify:
  - Models inherit from base and use soft-delete filters.
  - ID assignments comply with IDGuard rules.
  - Optional modules are gated with module guards.
  - Idempotency decorators are applied to write operations.
  - CSP nonce usage matches policy and tests pass.
  - Timezone conversions use UTC and fail-closed helpers.
  - Ownership transfers are atomic and audited.
  - External providers are behind interfaces.

### Contribution Workflows
- Fork and branch per feature; keep branches small and focused.
- Add tests alongside implementation; ensure all automated checks pass.
- Open pull requests with clear descriptions and references to relevant nodes.
- For security-sensitive changes, update documentation and tests together.

### Relationship to Modular Architecture Principles
- These rules reinforce modularity by isolating domain logic, enforcing stable interfaces, gating optional features, and centralizing cross-cutting concerns.
- Adapters decouple providers from domains, enabling safe evolution.
- Module guards ensure disabled features do not crash navigation or routes.
- CSP and timezone policies provide platform-wide guarantees independent of domain modules.

## Dependency Analysis
The following diagram shows key dependencies among core components.

```mermaid
graph LR
Base["BaseModel"] --> Guard["IDGuard"]
Guard --> Session["Session checks"]
ModuleGuard["ModuleGuard"] --> Routes["Routes"]
Idempotency["Idempotency"] --> Services["Services"]
CSP["CSP Policy"] --> Tests["CSP Tests"]
TZ["Timezone Policy"] --> TZTests["Timezone Tests"]
Context["RequestContext"] --> Auth["Auth flows"]
Ownership["Ownership"] --> Org["Org roles"]
Interfaces["Geo interfaces"] --> Providers["Providers"]
```

**Diagram sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)
- [app/core/context.py:1-40](file://app/core/context.py#L1-L40)
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

**Section sources**
- [app/models/base.py:1-185](file://app/models/base.py#L1-L185)
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [tests/test_ui_20_csp.py:1-489](file://tests/test_ui_20_csp.py#L1-L489)
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [tests/test_database_timezone_policy.py:1-84](file://tests/test_database_timezone_policy.py#L1-L84)
- [app/core/context.py:1-40](file://app/core/context.py#L1-L40)
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)
- [app/geo/interfaces.py:1-109](file://app/geo/interfaces.py#L1-L109)

## Performance Considerations
- Use lazy imports to reduce startup cost and avoid circular dependencies.
- Cache presentation-only data (e.g., event availability) with singleflight to prevent stampedes.
- Prefer BIGINT foreign keys for performance; expose UUIDs only at API boundaries.
- Keep CSP and timezone checks lightweight; they run per request or connection.
- Avoid heavy computations in hot paths; move to background tasks where appropriate.

## Troubleshooting Guide
- ID violations: Check IDGuard logs and stack traces; ensure foreign keys are integers or UUID strings as expected.
- Module disabled pages: Verify `MODULE_FLAGS` and ensure routes use `require_module_enabled`.
- CSP violations: Inspect DevTools and `/csp-report`; add nonce to inline scripts or migrate to static assets.
- Timezone errors: Confirm PostgreSQL session is UTC; use `assert_postgresql_utc_session` helpers.
- Idempotency misses: Ensure clients send `Idempotency-Key`; verify TTL and cache storage.
- Ownership failures: Validate current owner and role seeding; check audit logs.

**Section sources**
- [app/utils/id_guard.py:1-419](file://app/utils/id_guard.py#L1-L419)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/Documentation/CSP_POLICY.md:1-307](file://app/Documentation/CSP_POLICY.md#L1-L307)
- [app/utils/database_timezone.py:1-49](file://app/utils/database_timezone.py#L1-L49)
- [app/utils/idempotency.py:1-228](file://app/utils/idempotency.py#L1-L228)
- [app/auth/ownership.py:1-95](file://app/auth/ownership.py#L1-L95)

## Conclusion
These development rules and guidelines codify the platform’s modular architecture principles: isolation, stability, and safety. By enforcing base model conventions, dual ID validation, module guards, idempotency, CSP nonce compliance, UTC timezone policies, workspace context clarity, canonical ownership, and adapter-based provider abstraction, the team can build reliable capabilities and market them only after proving their contracts through automated tests. Consistent coding standards, pre-commit hooks, and rigorous code reviews complete the workflow, ensuring predictable behavior across the entire Pamoja platform.