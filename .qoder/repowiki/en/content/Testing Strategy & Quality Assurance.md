# Testing Strategy & Quality Assurance

<cite>
**Referenced Files in This Document**
- [conftest.py](file://tests/conftest.py)
- [postgres_contract.py](file://tests/postgres_contract.py)
- [isolation.py](file://tests/helpers/isolation.py)
- [locustfile.py](file://loadtest/locustfile.py)
- [POSTGRES_TESTING_CONTRACT.md](file://docs/POSTGRES_TESTING_CONTRACT.md)
- [.pre-commit-config.yaml](file://.pre-commit-config.yaml)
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
This document explains the Pamoja platform testing strategy with a focus on pytest-based unit, integration, end-to-end, and domain-specific test suites for accommodation, transport, wallet, and notifications. It documents the PostgreSQL-only test database contract, session-scoped isolation, fixture management, API and background-task contracts, real-time communication verification, performance testing with Locust, code quality tooling, continuous integration expectations, coverage requirements, debugging techniques, mock strategies, and the behavioral-testing philosophy used across the repository.

## Project Structure
The testing surface is organized under `tests/` with clear separation between shared configuration, helpers, and domain-specific suites:
- Shared configuration and fixtures live at `tests/conftest.py`.
- Database migration and schema validation are centralized in `tests/postgres_contract.py`.
- Row-tracking isolation logic lives in `tests/helpers/isolation.py`.
- Domain-specific suites include:
  - Accommodation tests at the top level of `tests/`.
  - Transport tests under `tests/transport/`.
  - Wallet tests under `tests/wallet/`.
  - Notifications tests under `tests/notifications/`.
- Load testing is implemented under `loadtest/locustfile.py`.

```mermaid
graph TB
subgraph "Test Configuration"
A["tests/conftest.py"]
B["tests/postgres_contract.py"]
C["tests/helpers/isolation.py"]
end
subgraph "Domain Suites"
D["tests/*_accommodation*.py"]
E["tests/transport/*.py"]
F["tests/wallet/*.py"]
G["tests/notifications/*.py"]
end
subgraph "Load Testing"
H["loadtest/locustfile.py"]
end
A --> B
A --> C
D --> A
E --> A
F --> A
G --> A
H --> A
```

**Diagram sources**
- [conftest.py:1-800](file://tests/conftest.py#L1-L800)
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [isolation.py:1-754](file://tests/helpers/isolation.py#L1-L754)
- [locustfile.py:1-100](file://loadtest/locustfile.py#L1-L100)

**Section sources**
- [conftest.py:1-800](file://tests/conftest.py#L1-L800)
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [isolation.py:1-754](file://tests/helpers/isolation.py#L1-L754)
- [locustfile.py:1-100](file://loadtest/locustfile.py#L1-L100)

## Core Components
- Test configuration and isolation:
  - Session-scoped database setup with advisory lock serialization to prevent concurrent access to the test database.
  - Application bootstrap with `TestingConfig`, migration head validation, and canonical seed data.
  - Function-scoped client fixtures for anonymous, authenticated, admin, and host roles.
  - Multi-step journey context for chained workflows within a single test.
  - Autouse fixtures for DB row tracking, config snapshot/restore, cache clearing, and state verification.
- PostgreSQL contract:
  - Fail-fast checks ensuring PostgreSQL dialect, dedicated `_test` database name, connectivity, Alembic head match, required tables/columns, and rejection of model-bootstrap databases.
- Isolation helper:
  - FK graph construction, topological delete ordering, table classification, baseline snapshotting, FK mutation restoration, and per-test cleanup.
- Load testing:
  - Locust script simulating buyers reserving event tickets under concurrency, counting wins vs sold-out outcomes.

**Section sources**
- [conftest.py:1-800](file://tests/conftest.py#L1-L800)
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [isolation.py:1-754](file://tests/helpers/isolation.py#L1-L754)
- [locustfile.py:1-100](file://loadtest/locustfile.py#L1-L100)

## Architecture Overview
The testing architecture enforces strict isolation and deterministic behavior:
- Session lifecycle:
  - Advisory lock acquisition ensures only one pytest session touches the test database at a time.
  - Migration head validation guarantees schema equivalence before any tests run.
  - Canonical seeds (roles, classifications, transport offerings) are applied once per session.
- Per-test lifecycle:
  - Fresh Flask test client without cookies or sessions.
  - Snapshot of existing rows; after each test, rollback uncommitted work, remove identity map, restore FK mutations on pre-existing rows, then delete inserted rows in FK-safe order.
  - Config snapshot/restore prevents cross-test configuration leakage.
  - Cache clearance prevents stale data from leaking between tests.
  - State verification detects leaked auth state, dirty sessions, and unexpected cache keys.

```mermaid
sequenceDiagram
participant Pytest as "pytest session"
participant Setup as "setup_database"
participant App as "Flask app"
participant DB as "PostgreSQL (_test)"
participant Helper as "isolation helpers"
Pytest->>Setup : Acquire advisory lock
Setup->>DB : Validate connectivity and schema
Setup->>App : Create app with TestingConfig
App-->>Setup : Migrated DB verified
Setup-->>Pytest : Session ready
loop For each test
Pytest->>Helper : take_snapshot()
Pytest->>App : Run test with fresh client
App-->>Pytest : Response / assertions
Pytest->>Helper : cleanup_inserted_rows()
Helper->>DB : Restore FK mutations + delete inserted rows
end
Pytest->>Setup : Release advisory lock
```

**Diagram sources**
- [conftest.py:218-382](file://tests/conftest.py#L218-L382)
- [conftest.py:631-700](file://tests/conftest.py#L631-L700)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

## Detailed Component Analysis

### Test Database Setup and Contract
- Dedicated PostgreSQL database:
  - The suite refuses non-PostgreSQL URLs and non-`*_test` database names.
  - Connection must succeed with a simple query equivalent to `SELECT 1`.
- Migration-managed schema:
  - Exactly one Alembic head is required.
  - Required tables (`alembic_version`, `users`) and specific columns must exist.
  - Model-bootstrap marker tables are rejected to ensure migration-equivalence.
- Operational responsibilities:
  - Operators provision and migrate the test database using normal Alembic commands.
  - Pytest never provisions, alters, repairs, or stamps schema.

```mermaid
flowchart TD
Start(["Start pytest"]) --> CheckURL["Validate TEST_DATABASE_URL<br/>PostgreSQL + *_test"]
CheckURL --> Connect["Connect and SELECT 1"]
Connect --> Inspect["Inspect alembic_version and users"]
Inspect --> HeadCheck{"Single Alembic head?"}
HeadCheck --> |No| FailHead["Fail: migration divergence"]
HeadCheck --> |Yes| SchemaOK{"Required tables/columns present?"}
SchemaOK --> |No| FailSchema["Fail: missing schema"]
SchemaOK --> BootstrapMarker{"Model-bootstrap marker absent?"}
BootstrapMarker --> |No| FailBootstrap["Fail: not migration-equivalent"]
BootstrapMarker --> |Yes| Ready(["Session allowed"])
```

**Diagram sources**
- [postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)
- [POSTGRES_TESTING_CONTRACT.md:1-132](file://docs/POSTGRES_TESTING_CONTRACT.md#L1-L132)

**Section sources**
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [POSTGRES_TESTING_CONTRACT.md:1-132](file://docs/POSTGRES_TESTING_CONTRACT.md#L1-L132)

### Fixture Management and Test Isolation
- Session-scoped fixtures:
  - `setup_database`: Acquires advisory lock, validates migration head, seeds canonical data.
  - `app`: Creates Flask app with `TestingConfig`, verifies migrated DB, seeds roles and transport offerings.
- Function-scoped fixtures:
  - `client`: Fresh test client per test with empty session cookie jar.
  - `test_user`, `test_admin`, `test_host`: Create committed users with known passwords and roles.
  - `authenticated_client`, `admin_client`, `host_client`, `anonymous_client`: Convenience clients bound to users.
  - `journey`: Multi-step workflow context sharing a single authenticated session within a test.
- Autouse isolation fixtures:
  - `_isolate_db`: Snapshot baseline, rollback uncommitted work, remove identity map, restore FK mutations, delete inserted rows in FK-safe order.
  - `_isolate_config`: Snapshot and restore `app.config` to prevent cross-test mutation.
  - `_clean_cache`: Clear Flask-Caching and Flask-Login caches before and after each test.
  - `_verify_test_state`: Detect leaked request context, dirty sessions, and unexpected cache keys.

```mermaid
classDiagram
class Conftest {
+setup_database()
+app()
+client()
+test_user()
+test_admin()
+test_host()
+authenticated_client()
+admin_client()
+host_client()
+anonymous_client()
+journey()
+_isolate_db()
+_isolate_config()
+_clean_cache()
+_verify_test_state()
}
class IsolationHelpers {
+build_fk_graph(engine)
+topological_delete_order(fk_graph)
+snapshot_table_rows_readonly(conn, table_name)
+revert_fk_mutations(conn, table_name, snap)
+cleanup_table(session, table_name, snap)
+take_snapshot(session, engine)
+cleanup_inserted_rows(conn, engine, snapshot)
}
Conftest --> IsolationHelpers : "uses"
```

**Diagram sources**
- [conftest.py:389-601](file://tests/conftest.py#L389-L601)
- [conftest.py:631-700](file://tests/conftest.py#L631-L700)
- [isolation.py:81-177](file://tests/helpers/isolation.py#L81-L177)
- [isolation.py:252-316](file://tests/helpers/isolation.py#L252-L316)
- [isolation.py:323-445](file://tests/helpers/isolation.py#L323-L445)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

**Section sources**
- [conftest.py:389-601](file://tests/conftest.py#L389-L601)
- [conftest.py:631-700](file://tests/conftest.py#L631-L700)
- [isolation.py:81-177](file://tests/helpers/isolation.py#L81-L177)
- [isolation.py:252-316](file://tests/helpers/isolation.py#L252-L316)
- [isolation.py:323-445](file://tests/helpers/isolation.py#L323-L445)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

### Domain-Specific Test Suites
- Accommodation:
  - Tests cover availability distance, booking flows, capacity rules, checkout processes, date range rules, physical room assignment, property lifecycle, transaction recovery, and guest coordination.
- Transport:
  - Tests cover marketplace operational flow, driver dashboard, offer contracts, matching races, reservation APIs, ride request creation, road distance service, scheduled route capacity, UI contracts, and wallet invoice boundaries.
- Wallet:
  - Tests cover balance boundary, cancellation refund, atomicity, idempotency, display FX, home currency service, ledger concurrency, payment identity, config transaction boundary, and withdrawal API.
- Notifications:
  - Tests cover accommodation reminders, bell system notifications, custom channel fallback, events, models, scheduled delivery, shared email configuration, SMS adapter, and user controls.

These suites rely on the shared fixtures for DB isolation, authentication, and caching, ensuring consistent behavior across domains.

**Section sources**
- [conftest.py:389-601](file://tests/conftest.py#L389-L601)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

### API Contracts
- HTTP endpoints are tested via function-scoped `client` and role-bound fixtures (`authenticated_client`, `admin_client`, `host_client`).
- Requests use Flask’s test client with explicit JSON payloads and headers where applicable.
- Assertions validate status codes, response bodies, side effects on the database, and cache state.
- End-to-end journeys use the `journey` fixture to chain operations within a single authenticated session.

**Section sources**
- [conftest.py:389-601](file://tests/conftest.py#L389-L601)

### Database Operations Contracts
- All persistence is validated through SQLAlchemy models and expressions; raw SQL strings are discouraged.
- The PostgreSQL contract enforces dialect, connectivity, migration head, required tables/columns, and rejection of model-bootstrap databases.
- Row-tracking isolation ensures committed rows inserted by tests are cleaned up deterministically.

**Section sources**
- [postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

### Background Tasks and Real-Time Communications
- Background tasks are exercised indirectly through service-level tests that assert task execution paths and side effects.
- Real-time communications are validated by tests targeting socket contracts and event-driven behaviors.
- Mock strategies should isolate external services (email, SMS, payment gateways) while preserving behavioral contracts.

[No sources needed since this section provides general guidance]

### Performance and Load Testing with Locust
- The Locust script simulates multiple buyers logging in and reserving event tickets concurrently.
- It counts successful reservations (201), sold-out rejections (409), and errors, providing clear metrics for stress testing critical user flows.
- Environment variables configure event slug, ticket type ID, user count, and password.

```mermaid
sequenceDiagram
participant Locust as "Locust Buyer"
participant App as "Flask App"
participant DB as "PostgreSQL (_test)"
Locust->>App : POST /login
App-->>Locust : Session established
loop Reserve tickets
Locust->>App : POST /events/{slug}/reserve
App->>DB : Check availability and reserve
DB-->>App : Availability result
App-->>Locust : 201 won or 409 sold_out
end
```

**Diagram sources**
- [locustfile.py:1-100](file://loadtest/locustfile.py#L1-L100)

**Section sources**
- [locustfile.py:1-100](file://loadtest/locustfile.py#L1-L100)

### Code Quality Tools and Pre-Commit Hooks
- Pre-commit hooks enforce trailing whitespace, end-of-file fixes, YAML validation, and large file checks.
- Static analysis and automated code review can be integrated into CI pipelines to enforce quality gates.

**Section sources**
- [.pre-commit-config.yaml:1-9](file://.pre-commit-config.yaml#L1-L9)

### Test Coverage Requirements and Continuous Integration
- Coverage thresholds should be enforced in CI to prevent regressions.
- Quality gates include:
  - Successful pytest runs against the migrated PostgreSQL test database.
  - Locust load test results meeting expected win/sold-out ratios.
  - Pre-commit hook compliance.
  - Static analysis passes.

[No sources needed since this section provides general guidance]

### Debugging Techniques and Test Data Management
- Use `TEST_ISOLATION_TIMING` to diagnose slow isolation phases.
- Inspect baseline snapshots and deletion orders when cleanup fails.
- Manage test data explicitly via fixtures; avoid global state.
- Mock external services to isolate behavioral contracts.

**Section sources**
- [conftest.py:619-700](file://tests/conftest.py#L619-L700)
- [isolation.py:53-75](file://tests/helpers/isolation.py#L53-L75)

### Testing Philosophy
- Behavioral contracts over implementation details.
- Edge case coverage for concurrency, idempotency, and failure modes.
- Regression prevention through strict isolation and migration-equivalence checks.

[No sources needed since this section summarizes without analyzing specific files]

## Dependency Analysis
The testing layer depends on:
- Flask application factory and extensions for app context and database access.
- SQLAlchemy for ORM and core queries.
- Alembic for migration head validation.
- PostgreSQL advisory locks for session serialization.
- Flask-Caching and Flask-Login for cache and identity isolation.

```mermaid
graph TB
Pytest["pytest"] --> Conftest["tests/conftest.py"]
Conftest --> PostgresContract["tests/postgres_contract.py"]
Conftest --> Isolation["tests/helpers/isolation.py"]
Conftest --> FlaskApp["Flask app"]
FlaskApp --> SQLAlchemy["SQLAlchemy"]
FlaskApp --> Alembic["Alembic"]
FlaskApp --> Redis["Redis (optional)"]
Conftest --> PostgreSQL["PostgreSQL _test"]
```

**Diagram sources**
- [conftest.py:1-800](file://tests/conftest.py#L1-L800)
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [isolation.py:1-754](file://tests/helpers/isolation.py#L1-L754)

**Section sources**
- [conftest.py:1-800](file://tests/conftest.py#L1-L800)
- [postgres_contract.py:1-134](file://tests/postgres_contract.py#L1-L134)
- [isolation.py:1-754](file://tests/helpers/isolation.py#L1-L754)

## Performance Considerations
- Baseline snapshotting is cached per session to avoid repeated reflection and row scans.
- FK graph and delete order are computed once and validated for safety.
- Cleanup uses batched deletes and optimized predicates to minimize overhead.
- Optional timing diagnostics help identify slow isolation phases.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Non-PostgreSQL URL or non-`*_test` database:
  - Ensure `TEST_DATABASE_URL` points to a PostgreSQL database ending with `_test`.
- Migration divergence:
  - Apply Alembic migrations so the database matches the repository head.
- Missing schema or columns:
  - Provision the schema using `flask db upgrade` against an empty database.
- Advisory lock timeout:
  - Ensure no other pytest session holds the lock; wait or terminate the blocking session.
- Cleanup failures:
  - Enable `TEST_ISOLATION_TIMING` to inspect slow phases and verify FK graph coverage.

**Section sources**
- [postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)
- [conftest.py:218-382](file://tests/conftest.py#L218-L382)
- [isolation.py:594-754](file://tests/helpers/isolation.py#L594-L754)

## Conclusion
The Pamoja platform testing strategy emphasizes strict isolation, migration-managed schema validation, and behavioral contracts across unit, integration, end-to-end, and domain-specific suites. PostgreSQL-only testing with dedicated `_test` databases, comprehensive fixtures, and robust isolation helpers ensure deterministic and reliable results. Load testing with Locust validates critical user flows under concurrency, while pre-commit hooks and CI quality gates maintain code quality. By focusing on edge cases, regression prevention, and clear debugging techniques, the suite supports sustainable development and deployment confidence.