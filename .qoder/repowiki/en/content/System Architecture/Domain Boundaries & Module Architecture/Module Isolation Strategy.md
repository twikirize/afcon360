# Module Isolation Strategy

<cite>
**Referenced Files in This Document**
- [app/__init__.py](file://app/__init__.py)
- [app/config.py](file://app/config.py)
- [app/utils/module_guard.py](file://app/utils/module_guard.py)
- [app/utils/module_toggle_service.py](file://app/utils/module_toggle_service.py)
- [app/middleware/reload_modules.py](file://app/middleware/reload_modules.py)
- [Readme's/MODULE_ISOLATION_IMPLEMENTATION_REPORT.md](file://Readme's/MODULE_ISOLATION_IMPLEMENTATION_REPORT.md)
- [Readme's/MODULE_ISOLATION_AUDIT.md](file://Readme's/MODULE_ISOLATION_AUDIT.md)
- [Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md](file://Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md)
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
This document explains Pamoja’s module isolation strategy: how business domains are kept strictly separated, how modules can be activated or deactivated at runtime, and how cross-domain integration remains safe and observable. It covers the feature flag system (MODULE_REGISTRY and MODULE_FLAGS), lazy loading patterns, dependency injection for cross-domain services, inter-domain communication protocols, data isolation strategies, testing approaches, deployment considerations, and practical examples for adding new modules and implementing safe integrations.

## Project Structure
The module isolation strategy is implemented across a small set of focused components:
- Configuration layer defines default flags and environment-driven toggles.
- A service layer persists overrides to the database and merges them into app config.
- Middleware refreshes flags per request for instant effect.
- Utilities provide safe URL generation, import helpers, blueprint retrieval, and decorators.
- The application factory wires everything together and conditionally registers blueprints.

```mermaid
graph TB
subgraph "Configuration"
CFG["Config.MODULE_FLAGS<br/>Environment variables"]
end
subgraph "Runtime"
MTS["ModuleToggleService<br/>(DB-backed flags)"]
MW["ModuleReloadMiddleware<br/>(before_request)"]
MG["module_guard<br/>(safe_url, module_enabled,<br/>require_module_enabled)"]
end
subgraph "Application Factory"
APP["create_app()<br/>blueprint registration"]
end
CFG --> MTS
MTS --> MW
MW --> APP
APP --> MG
MG --> APP
```

**Diagram sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

## Core Components
- Feature flags and registry
  - Default flags are defined in configuration and can be overridden via environment variables.
  - The MODULE_REGISTRY enumerates optional domain modules that should be treated as feature-gated.
- Database-backed toggle service
  - Loads stored overrides from SystemConfig and merges them into app.config.MODULE_FLAGS.
  - Provides methods to read, write, and merge flags with defaults.
- Request middleware
  - Refreshes merged flags before each request so changes take effect immediately without restarts.
- Safe utilities
  - safe_url() returns a disabled-module route or '#' when endpoints are missing.
  - module_enabled() reads effective flags from app.config.
  - require_module_enabled() decorates routes to return a friendly disabled page.
  - get_module_blueprint() and safe_import() support conditional imports and blueprint resolution.

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_guard.py:11-120](file://app/utils/module_guard.py#L11-L120)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)

## Architecture Overview
The runtime flow ensures that module state is authoritative, persisted, and instantly effective:
- Defaults come from Config.MODULE_FLAGS.
- ModuleToggleService merges DB overrides into app.config.MODULE_FLAGS.
- Middleware refreshes flags on every request.
- Route handlers and templates use safe utilities to avoid crashes when modules are disabled.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Flask as "Flask App"
participant MW as "ModuleReloadMiddleware"
participant Svc as "ModuleToggleService"
participant DB as "SystemConfig"
participant Guard as "module_guard"
participant BP as "Blueprints"
Client->>Flask : HTTP Request
Flask->>MW : before_request
MW->>Svc : load_overrides_into_app()
Svc->>DB : fetch stored MODULE_FLAGS
DB-->>Svc : JSON dict
Svc->>Flask : update app.config.MODULE_FLAGS
Flask->>Guard : module_enabled(module)
Guard->>Flask : read app.config.MODULE_FLAGS
Flask->>BP : resolve routes/blueprints
BP-->>Client : Response
```

**Diagram sources**
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [app/utils/module_toggle_service.py:63-113](file://app/utils/module_toggle_service.py#L63-L113)
- [app/utils/module_guard.py:60-71](file://app/utils/module_guard.py#L60-L71)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

## Detailed Component Analysis

### Feature Flag System: MODULE_REGISTRY and MODULE_FLAGS
- MODULE_REGISTRY lists optional modules whose URLs and blueprints are gated.
- MODULE_FLAGS provides default booleans derived from environment variables.
- TestingConfig supplies an explicit override set for tests.

```mermaid
flowchart TD
Start(["Startup"]) --> LoadCfg["Load Config.MODULE_FLAGS"]
LoadCfg --> MergeDB["Merge DB overrides via ModuleToggleService"]
MergeDB --> ApplyEnv["Apply env-derived defaults"]
ApplyEnv --> Ready(["Effective flags in app.config"])
```

**Diagram sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:63-79](file://app/utils/module_toggle_service.py#L63-L79)

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_guard.py:54-58](file://app/utils/module_guard.py#L54-L58)

### Lazy Loading Mechanism
- Blueprints are registered conditionally based on effective flags.
- safe_import() and get_module_blueprint() allow importing only when needed.
- Templates and routes use safe_url() to avoid building URLs for disabled modules.

```mermaid
flowchart TD
Entry(["App startup / route call"]) --> CheckFlag{"module_enabled(module)?"}
CheckFlag --> |No| Skip["Skip import / blueprint registration"]
CheckFlag --> |Yes| Import["Import module / register blueprint"]
Import --> Use["Use blueprint safely"]
Skip --> Use
```

**Diagram sources**
- [app/utils/module_guard.py:98-111](file://app/utils/module_guard.py#L98-L111)
- [app/utils/module_guard.py:11-52](file://app/utils/module_guard.py#L11-L52)

**Section sources**
- [app/utils/module_guard.py:98-111](file://app/utils/module_guard.py#L98-L111)
- [app/utils/module_guard.py:11-52](file://app/utils/module_guard.py#L11-L52)

### Dependency Injection Patterns for Cross-Domain Services
- Cross-domain access should go through well-defined services rather than direct imports.
- The module guard exposes get_module_blueprint() to retrieve optional blueprints safely.
- For service-level coupling, prefer passing dependencies explicitly or using a central container; do not import sibling modules directly.

Guidelines:
- Define interfaces (e.g., protocol-like classes) for cross-domain services.
- Provide implementations behind feature gates.
- Inject dependencies into consumers instead of hard-coding imports.

[No sources needed since this section provides general guidance]

### Inter-Domain Communication Protocols
- Service contracts: define typed interfaces for cross-domain operations.
- Event-driven messaging: publish domain events and subscribe via listeners; keep event schemas stable.
- API boundaries: expose REST endpoints under module-specific prefixes; gate with require_module_enabled().

Best practices:
- Keep payloads versioned and backward compatible.
- Validate inputs at boundaries.
- Log and audit cross-domain calls.

[No sources needed since this section provides general guidance]

### Data Isolation Strategies
- Each domain owns its schema and access patterns.
- Avoid shared mutable state between modules; use explicit repositories/services.
- When sharing data is necessary, use stable contracts and migrations owned by the owning domain.

[No sources needed since this section provides general guidance]

### Testing Approach
- Unit tests for isolated domains should mock cross-domain services.
- Integration tests should validate module enablement paths and disabled fallbacks.
- Ensure test fixtures restore any persisted MODULE_FLAGS to avoid DB pollution.

Practical tips:
- Snapshot and restore SystemConfig rows around tests that toggle flags.
- Assert both enabled and disabled behaviors.
- Verify safe_url() returns expected values for disabled modules.

[No sources needed since this section provides general guidance]

### Deployment Considerations
- Control defaults via environment variables in .env.{APP_ENV}.
- Persist runtime overrides via the admin API or database-backed service.
- Monitor health endpoints to confirm effective flags.

Operational notes:
- Changes take effect immediately due to middleware refresh.
- Audit logs capture who changed flags.
- Health endpoint reports current status.

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md:131-145](file://Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md#L131-L145)

### Examples

#### Adding a New Module
Steps:
1. Add the module name to MODULE_REGISTRY if it should be gated.
2. Add a default flag to Config.MODULE_FLAGS (or TestingConfig).
3. Register the blueprint conditionally in create_app() based on effective flags.
4. Use safe_url() in templates and require_module_enabled() on routes.
5. Expose a widget loader or dashboard component that checks module_enabled().

References:
- Registry and safe utilities: [app/utils/module_guard.py:54-58](file://app/utils/module_guard.py#L54-L58), [app/utils/module_guard.py:11-52](file://app/utils/module_guard.py#L11-L52)
- Default flags: [app/config.py:341-354](file://app/config.py#L341-L354)
- App wiring: [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

**Section sources**
- [app/utils/module_guard.py:54-58](file://app/utils/module_guard.py#L54-L58)
- [app/utils/module_guard.py:11-52](file://app/utils/module_guard.py#L11-L52)
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

#### Configuring Module Dependencies
- Declare dependencies as service interfaces.
- Gate dependent features behind their own flags.
- Resolve dependencies lazily inside service constructors or factories.

[No sources needed since this section provides general guidance]

#### Implementing Safe Cross-Domain Integrations
- Use require_module_enabled() to protect entry points.
- Wrap cross-domain calls in try/except and return graceful fallbacks.
- Publish domain events instead of calling sibling services directly.

[No sources needed since this section provides general guidance]

## Dependency Analysis
High-level relationships among core components:

```mermaid
classDiagram
class Config {
+MODULE_FLAGS : Dict[str,bool]
}
class ModuleToggleService {
+get_flags() Dict
+load_overrides_into_app() void
+is_enabled(module) bool
+set_flag(module,enabled) Dict
}
class ModuleReloadMiddleware {
+before_request() void
}
class ModuleGuard {
+safe_url(endpoint) str
+module_enabled(name) bool
+require_module_enabled(name) decorator
+get_module_blueprint(name) Blueprint
}
class AppFactory {
+create_app() Flask
}
Config --> ModuleToggleService : "provides defaults"
ModuleToggleService --> AppFactory : "updates app.config"
ModuleReloadMiddleware --> ModuleToggleService : "refreshes flags"
ModuleGuard --> AppFactory : "reads flags"
AppFactory --> ModuleGuard : "uses utilities"
```

**Diagram sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- [app/utils/module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)

## Performance Considerations
- Startup performance: lazy imports and conditional blueprint registration reduce cold start time.
- Runtime overhead: per-request flag refresh is lightweight; static assets bypass refresh.
- Caching: flags are merged into app.config and read in-process; no repeated parsing.
- Observability: startup logs show module registration status and middleware initialization.

Recommendations:
- Keep MODULE_REGISTRY minimal and accurate.
- Avoid heavy work in before_request beyond flag refresh.
- Prefer service-layer caching for expensive cross-domain reads.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Disabled module links crash: ensure templates use safe_url() and navigation uses module_enabled().
- Flags not taking effect: verify middleware is initialized and requests are not hitting /static/.
- Tests polluting DB: snapshot and restore SystemConfig rows around tests that change flags.
- Missing blueprint: confirm module is enabled and blueprint registration path exists.

Validation references:
- Implementation report confirms safe URL behavior and template safety.
- Integration report verifies middleware and API blueprints.
- Audit highlights risks of direct url_for() usage and inconsistent registration.

**Section sources**
- [Readme's/MODULE_ISOLATION_IMPLEMENTATION_REPORT.md:121-127](file://Readme's/MODULE_ISOLATION_IMPLEMENTATION_REPORT.md#L121-L127)
- [Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md:158-170](file://Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md#L158-L170)
- [Readme's/MODULE_ISOLATION_AUDIT.md:133-145](file://Readme's/MODULE_ISOLATION_AUDIT.md#L133-L145)

## Conclusion
Pamoja’s module isolation strategy combines a clear feature flag system, database-backed runtime control, and safe utilities to maintain strict domain boundaries while enabling controlled integration. The approach minimizes startup cost, prevents crashes when modules are disabled, and provides operational visibility and control. Following the guidelines here will help teams add modules safely, configure dependencies cleanly, and implement robust cross-domain integrations.

## Appendices

### Quick Reference: Key Paths
- Feature flags defaults: [app/config.py:341-354](file://app/config.py#L341-L354)
- Registry and safe utilities: [app/utils/module_guard.py:11-120](file://app/utils/module_guard.py#L11-L120)
- Toggle service: [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- Instant toggle middleware: [app/middleware/reload_modules.py:1-19](file://app/middleware/reload_modules.py#L1-L19)
- App factory wiring: [app/__init__.py:545-800](file://app/__init__.py#L545-L800)