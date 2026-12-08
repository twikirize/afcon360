# Development Guidelines & Contributing

<cite>
**Referenced Files in This Document**
- [README.md](file://README.md)
- [AGENTS.md](file://AGENTS.md)
- [AGENTS_BRANCH_RULES.md](file://AGENTS_BRANCH_RULES.md)
- [rules/agent-governance-rules.md](file://rules/agent-governance-rules.md)
- [rules/code-mode-rules.md](file://rules/code-mode-rules.md)
- [rules/global-rules.md](file://rules/global-rules.md)
- [app/utils/enums.py](file://app/utils/enums.py)
- [scripts/migrate_enums_to_strings.py](file://scripts/migrate_enums_to_strings.py)
- [BACKLOG.md](file://BACKLOG.md)
- [IMPLEMENTATION_LOG.md](file://IMPLEMENTATION_LOG.md)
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
This document provides development guidelines and contributing instructions for the Pamoja platform. It focuses on maintaining code quality, architectural consistency, domain isolation, safe database evolution, feature gating, testing, release discipline, and end-to-end workflow from idea to deployment.

Pamoja is a modular multi-domain platform. Domains such as Accommodation, Transport, Wallet, Identity, KYC, Tourism, Events, and shared services must remain independently useful while composing into coherent journeys. Tournament logic belongs in `app/tournament` or an explicitly scoped integration; it must not leak into core domains.

The repository currently uses AFCON360 identifiers as technical history. Pamoja is the public product brand. Do not rename packages, databases, migrations, environment variables, containers, or historical documents unless separately authorized.

**Section sources**
- [README.md:1-37](file://README.md#L1-L37)
- [README.md:61-125](file://README.md#L61-L125)
- [README.md:151-191](file://README.md#L151-L191)
- [AGENTS.md:1-18](file://AGENTS.md#L1-L18)

## Project Structure
The application follows Flask’s application-factory pattern with blueprints registered centrally. Domain code is grouped by module under `app/`. Persistence uses SQLAlchemy with PostgreSQL as the supported backend. Redis supports caching, sessions, rate limiting, and Celery transport where configured. Celery handles background work such as webhooks, media processing, notifications, accommodation tasks, and backups.

```mermaid
graph TB
Client["Web / API / Mobile Clients"] --> App["Flask Application Factory<br/>Blueprints Registered"]
App --> Auth["Auth & Identity Context"]
App --> Domains["Domain Modules"]
Domains --> Accommodation["Accommodation"]
Domains --> Transport["Transport"]
Domains --> Wallet["Wallet & Payments"]
Domains --> Identity["Identity & KYC"]
Domains --> Events["Events"]
Domains --> Tournament["Tournament"]
Domains --> Shared["Notifications / Media / Audit / Admin"]
Shared --> DB[("PostgreSQL")]
Shared --> Cache[("Redis")]
Shared --> Workers["Celery Worker / Beat"]
```

**Diagram sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:126-148](file://README.md#L126-L148)

**Section sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:126-148](file://README.md#L126-L148)
- [README.md:192-203](file://README.md#L192-L203)

## Core Components
- **Application entry point:** The factory in `app.create_app` and the repository launcher register blueprints and initialize shared infrastructure.
- **Domain modules:** Each domain owns routes, services, models, state transitions, and tests. Composition happens through documented boundaries, not shared mutable ownership.
- **Shared foundations:** Authentication, identity, organization context, audit, compliance, notifications, media, admin tools, and utilities are shared platform capabilities.
- **Background processing:** Celery workers and beat handle asynchronous jobs.
- **Persistence:** PostgreSQL is the only supported application and test database. Alembic/Flask-Migrate manages schema evolution.

Contributors must treat every new capability as a bounded domain or integration rather than extending unrelated modules.

**Section sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:126-148](file://README.md#L126-L148)
- [README.md:192-203](file://README.md#L192-L203)

## Architecture Overview
The intended architecture separates shared platform foundations from independently owned business domains. Events and tournament operations are supported capabilities but are not the root of the platform. Financial ownership lives in Wallet. Identity and organization context are shared foundations, but organization context alone is not authorization.

```mermaid
graph TB
subgraph "Platform Foundations"
Auth["Auth & Identity"]
Org["Organization Context"]
Audit["Audit & Compliance"]
Notify["Notifications"]
Media["Media"]
Admin["Admin Tools"]
end
subgraph "Business Domains"
Acc["Accommodation"]
Trans["Transport"]
Wallet["Wallet"]
Event["Events"]
Tour["Tourism"]
Tourn["Tournament"]
end
subgraph "Infrastructure"
PG[("PostgreSQL")]
RD[("Redis")]
Cel["Celery"]
end
Auth --> Acc
Auth --> Trans
Auth --> Wallet
Auth --> Event
Org --> Acc
Org --> Trans
Org --> Wallet
Event --> Acc
Event --> Trans
Tourn --> Event
Acc --> Wallet
Trans --> Wallet
Acc --> Notify
Trans --> Notify
Wallet --> Audit
Notify --> Cel
Media --> Cel
Acc --> PG
Trans --> PG
Wallet --> PG
Event --> PG
Auth --> RD
Notify --> RD
```

**Diagram sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:116-125](file://README.md#L116-L125)
- [README.md:126-148](file://README.md#L126-L148)

## Detailed Component Analysis

### Coding Standards and Naming Conventions
- Use Python 3.10+ with Flask, SQLAlchemy 2.0+, Alembic, Redis, Celery, Pytest, and Bootstrap/Jinja templates.
- Keep changes focused. Fix root causes in model/source files instead of patching migrations.
- Preserve existing relationships and backref names to avoid startup crashes.
- New models must inherit from the approved base class. Do not modify shared base classes without approval.
- Foreign keys use BigInteger internal references; public identifiers are UUID/string.
- Prefer String columns with named CHECK constraints over new PostgreSQL enum types.
- All timestamps must be timezone-aware UTC end to end. Never create naive timestamps.
- Frontend behavior must comply with CSP nonce policy; prefer external JavaScript modules over inline handlers.

**Section sources**
- [README.md:192-203](file://README.md#L192-L203)
- [README.md:163-191](file://README.md#L163-L191)
- [rules/code-mode-rules.md:1-47](file://rules/code-mode-rules.md#L1-L47)

### Domain-Agnostic Rules
- Build reusable domain capabilities. Accommodation, Transport, Wallet, Identity, KYC, and Tourism must remain useful outside event or tournament workflows.
- Keep tournament logic isolated in `app/tournament` or an explicitly event-scoped integration.
- Treat Events as optional context. General booking, property, fleet, wallet, or identity workflows must not require an event unless their contract explicitly requires one.
- Enforce organization and tenant boundaries server-side. A client-supplied organization ID is data, not authority.
- Preserve canonical ownership. Use owning domain services and state transitions.
- Use adapters for country rules, currencies, payment providers, messaging providers, and regional differences.
- Prove capability before marketing it. Passing unit tests or mock integrations are not production readiness evidence.

**Section sources**
- [README.md:151-161](file://README.md#L151-L161)
- [README.md:100-125](file://README.md#L100-L125)

### Branch Strategy and Pull Request Process
- Website/backend canonical branch: `main`.
- Native app line: `feat/native-mobile-apps-20261104` and designated app-only follow-up branches.
- Never merge native app source or build workflows into `main`.
- A GitHub workflow enforces native app branch boundary checks for PRs targeting `main`.
- Repository protection should require pull requests, disallow direct pushes, force pushes, and branch deletion on protected branches.
- For the separate React Native User app checkout, use its own working branch and target its integration baseline via PR. That document is archived scope and does not govern this backend repository.

```mermaid
flowchart TD
Start["Feature Idea"] --> Branch["Create Feature Branch"]
Branch --> Implement["Implement Narrow Change"]
Implement --> Test["Run Targeted Tests"]
Test --> PR["Open Pull Request"]
PR --> Boundary{"Targets main?"}
Boundary --> |Yes| NativeCheck["Native Branch Boundary Check"]
Boundary --> |No| Review["Code Review"]
NativeCheck --> Review
Review --> Approve["Required Approvals"]
Approve --> Merge["Merge After Green Checks"]
Merge --> Deploy["Deployment Workflow"]
```

**Diagram sources**
- [AGENTS.md:751-793](file://AGENTS.md#L751-L793)
- [AGENTS_BRANCH_RULES.md:1-167](file://AGENTS_BRANCH_RULES.md#L1-L167)

**Section sources**
- [AGENTS.md:751-793](file://AGENTS.md#L751-L793)
- [AGENTS_BRANCH_RULES.md:1-167](file://AGENTS_BRANCH_RULES.md#L1-L167)

### Code Review Requirements and Agent Governance
- Classify tasks as TRIVIAL, LOCAL, BEHAVIORAL, ARCHITECTURAL, or HIGH_RISK.
- Load proportional context and verification effort.
- Every change produces a concise completion report. Behavioral, architectural, migration, security, identity, and high-risk work require comprehensive fields.
- Agents must not run migrations, modify wallet/KYC code, touch shared base models, or bypass governance without explicit authorization.
- Development-only components must be labeled, inventoried, excluded from production artifacts, and fail-closed at runtime.

```mermaid
flowchart TD
Task["Task Received"] --> Classify["Classify Risk"]
Classify --> Context["Load Minimal Relevant Context"]
Context --> Trace["Trace Current Implementation"]
Trace --> Plan["Plan Minimal Change"]
Plan --> Verify["Verify Behavior and Boundaries"]
Verify --> Report["Produce Completion Report"]
Report --> Gate{"Gate Decision"}
Gate --> |PASS| Record["Record Evidence"]
Gate --> |FAIL| Rework["Rework or Block"]
Gate --> |BLOCKED| Escalate["Escalate Missing Authority"]
```

**Diagram sources**
- [rules/agent-governance-rules.md:1-68](file://rules/agent-governance-rules.md#L1-L68)
- [AGENTS.md:24-33](file://AGENTS.md#L24-L33)
- [AGENTS.md:84-99](file://AGENTS.md#L84-L99)

**Section sources**
- [rules/agent-governance-rules.md:1-68](file://rules/agent-governance-rules.md#L1-L68)
- [rules/code-mode-rules.md:1-47](file://rules/code-mode-rules.md#L1-L47)
- [AGENTS.md:24-33](file://AGENTS.md#L24-L33)
- [AGENTS.md:84-99](file://AGENTS.md#L84-L99)

### Database Conventions
- Use PostgreSQL as the only supported application and test database.
- Use Alembic/Flask-Migrate for schema management.
- New installations start from the consolidated V1 baseline; future changes become ordinary incremental revisions.
- All timestamp columns must be timezone-aware UTC.
- Prefer String columns with named CHECK constraints for enum-like values.
- Enum definitions live in `app/utils/enums.py`. Real PG enums are managed there; planned or catalogued enums are tracked separately.
- CHECK constraint synchronization generates migrations but never applies them automatically.
- Inspect existing tables, columns, defaults, nullability, constraints, and enum labels before changing models.
- Distinguish Python defaults from database defaults.
- Never assume an empty table or that existing rows already satisfy new constraints.
- Migration governance requires reviewing generated migrations and applying them through the authorized upgrade process.

```mermaid
flowchart TD
ModelChange["Model or Column Change"] --> Inspect["Inspect Existing Schema & Data"]
Inspect --> Decide["Choose String + CHECK or Managed PG Enum"]
Decide --> Generate["Generate Alembic Migration"]
Generate --> Review["Review Generated Migration"]
Review --> Upgrade["Authorized Upgrade"]
Upgrade --> Verify["Verify Schema, Timestamps, Constraints"]
```

**Diagram sources**
- [README.md:558-635](file://README.md#L558-L635)
- [README.md:647-749](file://README.md#L647-L749)
- [app/utils/enums.py:1195-1220](file://app/utils/enums.py#L1195-L1220)
- [scripts/migrate_enums_to_strings.py:138-223](file://scripts/migrate_enums_to_strings.py#L138-L223)

**Section sources**
- [README.md:558-635](file://README.md#L558-L635)
- [README.md:647-749](file://README.md#L647-L749)
- [app/utils/enums.py:1195-1220](file://app/utils/enums.py#L1195-L1220)
- [scripts/migrate_enums_to_strings.py:138-223](file://scripts/migrate_enums_to_strings.py#L138-L223)

### Feature Flags, Module Guards, and Lazy Loading
- The platform uses a database-backed module flag system controlled by Owner and Super Admin roles.
- The lookup helper is `module_enabled('name')`, backed by `SystemConfig` with key `MODULE_FLAGS`.
- Middleware refreshes configuration from the database per request.
- Templates use `{% if module_enabled('name') %}` for consistent gating.
- Disabled modules must not break navigation, API registration, or widget loading.
- The module isolation integration includes REST endpoints, health monitoring, template helpers, and widget isolation.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Module Route"
participant Guard as "module_enabled()"
participant Config as "SystemConfig MODULE_FLAGS"
participant Template as "Jinja Template"
Client->>Routes : Request
Routes->>Guard : Check module_enabled(name)
Guard->>Config : Read current flag
Config-->>Guard : Enabled or disabled
alt Enabled
Routes-->>Client : Normal response
else Disabled
Routes-->>Client : Graceful disabled response
end
Template->>Guard : Render conditional UI
Guard-->>Template : Boolean result
```

**Diagram sources**
- [IMPLEMENTATION_LOG.md:10-28](file://IMPLEMENTATION_LOG.md#L10-L28)
- [Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md:213-252](file://Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md#L213-L252)

**Section sources**
- [IMPLEMENTATION_LOG.md:10-28](file://IMPLEMENTATION_LOG.md#L10-L28)
- [Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md:213-252](file://Readme's/MODULE_ISOLATION_INTEGRATION_REPORT.md#L213-L252)

### Testing Requirements
- Tests must run against a dedicated, migrated PostgreSQL database.
- SQLite, embedded fallbacks, raw SQL strings, and ad-hoc test-time schema creation are not supported.
- Set `TEST_DATABASE_URL` before running pytest.
- Run targeted suites first, then broaden validation.
- Health endpoint: `GET /api/health/ping`.
- Success requires exit code `0` and expected verification output.
- Failing tests must not be hidden with skip flags or weakened assertions.

```mermaid
flowchart TD
Setup["Set TEST_DATABASE_URL"] --> Migrate["Ensure PostgreSQL Schema Is Migrated"]
Migrate --> RunSuite["Run Targeted Pytest Suite"]
RunSuite --> Result{"Tests Pass?"}
Result --> |Yes| Expand["Expand to Related Suites"]
Result --> |No| Investigate["Investigate Without Skipping"]
Expand --> VerifyHealth["Verify Health Endpoint"]
VerifyHealth --> Done["Ready for Review"]
```

**Diagram sources**
- [README.md:286-314](file://README.md#L286-L314)

**Section sources**
- [README.md:286-314](file://README.md#L286-L314)

### Debugging, Logging, and Error Handling
- Use structured investigation: Understand → Map → Trace → Prove → Minimal Change → Verify → Gate → Record.
- Collect verifiable evidence including commands, exit codes, logs, and database outcomes.
- Avoid printing credentials. Redact connection strings and secrets.
- For database authentication, use pgpass and verify connectivity without exposing passwords.
- For browser verification, use both Playwright MCP for interactive investigation and Playwright Test for repeatable automation when required.
- Always distinguish expected business errors from unexpected application failures.

**Section sources**
- [AGENTS.md:24-33](file://AGENTS.md#L24-L33)
- [AGENTS.md:393-432](file://AGENTS.md#L393-L432)
- [AGENTS.md:435-469](file://AGENTS.md#L435-L469)

### Backlog Management, Issue Triage, and Prioritization
- `BACKLOG.md` records deferred, blocked, and review-required work.
- Future operational incident concepts must not replace the engineering backlog.
- Operational incidents capture runtime failures; confirmed engineering defects become backlog items after investigation.
- High-risk proposals require specification, design, authorization, and phased implementation.
- Do not implement future systems until authorized nodes exist.

**Section sources**
- [BACKLOG.md:1980-1998](file://BACKLOG.md#L1980-L1998)
- [README.md:546-556](file://README.md#L546-L556)

### Documentation and Release Notes
- Maintain authoritative documentation under `app/Documentation`, `docs/`, and `Readme's/`.
- Include implementation reports, contracts, specifications, and verification evidence.
- Before any production release, prove artifact exclusion of development-only paths.
- Record manual steps, migration impact, risks, verification commands, and residual risk.
- Release notes should summarize behavioral changes, migration requirements, configuration changes, and known limitations.

**Section sources**
- [README.md:546-556](file://README.md#L546-L556)
- [AGENTS.md:101-178](file://AGENTS.md#L101-L178)

### End-to-End Development Workflow
1. Understand the product, domain, and governing specification.
2. Map affected modules, dependencies, ownership, and contracts.
3. Trace current implementation and tests.
4. Prove behavior and failure paths.
5. Make minimal, focused changes.
6. Verify with targeted tests and database-backed verification.
7. Gate through code review, branch-boundary checks, and approvals.
8. Record evidence, migration impact, manual steps, and residual risk.
9. Proceed only when all gates pass.

```mermaid
flowchart TD
A["Conception"] --> B["Specification & Contract"]
B --> C["Implementation"]
C --> D["Testing Against PostgreSQL"]
D --> E["Code Review & Branch Checks"]
E --> F{"Approved?"}
F --> |Yes| G["Migration Review"]
F --> |No| H["Rework"]
G --> I["Release Notes & Evidence"]
I --> J["Deployment"]
```

**Diagram sources**
- [AGENTS.md:24-33](file://AGENTS.md#L24-L33)
- [AGENTS.md:101-178](file://AGENTS.md#L101-L178)
- [README.md:286-314](file://README.md#L286-L314)

## Dependency Analysis
The platform depends on Flask, SQLAlchemy, PostgreSQL, Redis, Celery, Jinja templates, and Bootstrap. Domain modules depend on shared identity, organization context, audit, notifications, and media services. Wallet is the canonical financial owner. Events may compose other domains but must not own their ledger or inventory state.

```mermaid
graph LR
Flask["Flask App"] --> SQLAlchemy["SQLAlchemy"]
SQLAlchemy --> Postgres[("PostgreSQL")]
Flask --> Redis[("Redis")]
Flask --> Celery["Celery"]
DomainA["Accommodation"] --> Wallet["Wallet"]
DomainB["Transport"] --> Wallet
DomainC["Events"] --> DomainA
DomainC --> DomainB
Shared["Audit / Notifications / Media"] --> Celery
```

**Diagram sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:116-125](file://README.md#L116-L125)
- [README.md:126-148](file://README.md#L126-L148)

**Section sources**
- [README.md:61-99](file://README.md#L61-L99)
- [README.md:116-125](file://README.md#L116-L125)
- [README.md:126-148](file://README.md#L126-L148)

## Performance Considerations
- Socket.IO currently uses threading mode due to synchronous Flask application behavior and Redis queue requirements.
- Connection ceiling is approximately 300–500 concurrent connections in threading mode.
- gevent migration requires explicit authorization, verified cross-worker delivery, aligned worker configuration, and connection monitoring.
- Background processing should use Celery for heavy or asynchronous work.
- Avoid unnecessary imports and eager loading in hot paths.
- Use module guards and lazy loading patterns to disable unused features without breaking the application.

**Section sources**
- [README.md:750-771](file://README.md#L750-L771)

## Troubleshooting Guide
- Confirm the active migration head, current revision, and connected database before troubleshooting schema issues.
- Verify UTC session timezone and timestamp awareness when investigating time-related problems.
- Use `flask db heads`, `flask db current`, `flask db history`, and `flask db check` for migration diagnostics.
- For database authentication, verify pgpass path, permissions, host field matching, and passwordless DSN usage.
- For module toggles, inspect `SystemConfig` key `MODULE_FLAGS`, middleware refresh behavior, and template guard usage.
- For enum mismatches, compare PostgreSQL type names and labels with model declarations.
- For test failures, ensure `TEST_DATABASE_URL` points to a migrated PostgreSQL database and do not weaken assertions.

**Section sources**
- [README.md:647-749](file://README.md#L647-L749)
- [AGENTS.md:435-469](file://AGENTS.md#L435-L469)
- [IMPLEMENTATION_LOG.md:10-28](file://IMPLEMENTATION_LOG.md#L10-L28)
- [README.md:558-635](file://README.md#L558-L635)

## Conclusion
Pamoja’s development guidelines emphasize domain isolation, safe database evolution, strict branch and PR governance, proportional verification, and production-ready release discipline. Contributors should extend the platform by adding bounded capabilities, preserving canonical ownership, enforcing organization boundaries, using feature flags, writing database-backed tests, and documenting evidence. High-risk areas such as wallet, identity, authentication, security, compliance, and migrations require explicit authorization and comprehensive proof before closure.

## Appendices

### Quick Reference Checklist
- Identify owning domain and contract.
- Classify task risk.
- Inspect current code, tests, and database state.
- Make minimal focused changes.
- Add tests against PostgreSQL.
- Review generated migrations.
- Update documentation and release notes.
- Record residual risk and follow-ups.

**Section sources**
- [AGENTS.md:24-33](file://AGENTS.md#L24-L33)
- [rules/code-mode-rules.md:1-47](file://rules/code-mode-rules.md#L1-L47)
- [README.md:286-314](file://README.md#L286-L314)