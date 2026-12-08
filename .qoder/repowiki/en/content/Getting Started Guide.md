# Getting Started Guide

<cite>
**Referenced Files in This Document**
- [README.md](file://README.md)
- [env.example](file://env.example)
- [docker-compose.yml](file://docker-compose.yml)
- [requirements.txt](file://requirements.txt)
- [app.py](file://app.py)
- [config.py](file://config.py)
- [app/config.py](file://app/config.py)
- [migrations/alembic.ini](file://migrations/alembic.ini)
- [tests/postgres_contract.py](file://tests/postgres_contract.py)
- [scripts/reset_test_db.py](file://scripts/reset_test_db.py)
- [scripts/setup_test_db_schema.py](file://scripts/setup_test_db_schema.py)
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
This guide helps developers set up the Pamoja platform locally. It covers prerequisites, virtual environment setup, dependency installation, environment configuration from `env.example`, database migration execution, Flask development server startup, Docker Compose deployment, and testing against a dedicated PostgreSQL database. The goal is to get a working local instance quickly while keeping production-grade practices such as explicit migrations, isolated test databases, and secure environment handling.

Pamoja is a modular multi-domain platform built with Flask, SQLAlchemy, PostgreSQL, Redis, and Celery. Local development uses Python 3.10+, PostgreSQL, and optionally Redis for sessions, rate limiting, caching, and background tasks.

## Project Structure
At a high level:
- Application code lives under `app/`.
- Configuration is layered through `.env` and `APP_ENV`.
- Database schema changes are managed by Alembic under `migrations/`.
- Containerized services are defined in `docker-compose.yml`.
- Tests live under `tests/` and require a dedicated migrated PostgreSQL database.
- Entry points include `app.py` for local development and `gunicorn` or `celery` commands for containerized roles.

```mermaid
graph TB
Dev["Developer Machine"] --> Venv["Python Virtual Environment"]
Dev --> EnvFile[".env / .env.local"]
Venv --> App["Flask Application<br/>app.create_app()"]
App --> DB["PostgreSQL 15"]
App --> Redis["Redis 7"]
Dev --> Docker["Docker Compose"]
Docker --> Web["Gunicorn Web Service"]
Docker --> Worker["Celery Worker"]
Docker --> Beat["Celery Beat"]
Web --> DB
Web --> Redis
Worker --> Redis
Beat --> Redis
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [app.py:32-43](file://app.py#L32-L43)
- [app/config.py:230-307](file://app/config.py#L230-L307)

**Section sources**
- [README.md:192-330](file://README.md#L192-L330)
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)

## Core Components
- **Application entry point:** `app.py` creates the Flask application using `create_app()` and starts Socket.IO with optional local TLS support.
- **Configuration:** `app/config.py` loads layered `.env` files based on `APP_ENV`, builds database URLs, configures Redis, Celery, sessions, rate limiting, module flags, email, and validation rules.
- **Database migrations:** Alembic is configured via `migrations/alembic.ini` and driven through Flask-Migrate commands.
- **Container stack:** `docker-compose.yml` defines PostgreSQL 15, Redis 7, Gunicorn web service, Celery worker, Celery beat, and Nginx.
- **Testing contract:** `tests/postgres_contract.py` enforces that tests run against a dedicated migrated PostgreSQL database and validates schema state.

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-307](file://app/config.py#L230-L307)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [tests/postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)

## Architecture Overview
The platform follows Flask’s application-factory pattern. Configuration is resolved before the app is created, and extensions such as SQLAlchemy, Redis-backed sessions, and Celery are wired into the application context. Background jobs use Celery with Redis as broker and result backend.

```mermaid
sequenceDiagram
participant Dev as "Developer"
participant Shell as "Shell / PowerShell"
participant Flask as "Flask App<br/>app.create_app()"
participant Config as "Config Layer<br/>.env + APP_ENV"
participant DB as "PostgreSQL"
participant Redis as "Redis"
participant Celery as "Celery Worker/Beat"
Dev->>Shell : Set APP_ENV and FLASK_ENV
Shell->>Config : Load .env and .env.APP_ENV
Shell->>Flask : Start Flask or gunicorn/celery
Flask->>Config : Resolve DATABASE_URL, REDIS_URL, CELERY_*
Flask->>DB : Connect with UTC session options
Flask->>Redis : Initialize sessions/cache/rate limits
Celery->>Redis : Use broker/result backend
Flask-->>Dev : Health endpoint available
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:263-307](file://app/config.py#L263-L307)
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)

## Detailed Component Analysis

### Prerequisites
- Python 3.10 or newer.
- PostgreSQL when using the PostgreSQL configuration.
- Redis for sessions, rate limiting, caching, and Celery transport unless deliberately disabled for a limited local run.

These requirements are documented in the project README and reflected in the container images and dependencies.

**Section sources**
- [README.md:192-211](file://README.md#L192-L211)
- [docker-compose.yml:30-83](file://docker-compose.yml#L30-L83)
- [requirements.txt:1-128](file://requirements.txt#L1-L128)

### Local Setup Using a Virtual Environment
Create and activate a virtual environment, upgrade pip, install dependencies, and copy the example environment file. On Windows PowerShell, use the documented commands. After copying `env.example` to `.env`, fill in real local values without committing secrets.

Key steps:
- Create virtual environment.
- Activate it.
- Install requirements.
- Copy `env.example` to `.env`.
- Configure `APP_ENV`, `FLASK_ENV`, database credentials, and Redis URL.

**Section sources**
- [README.md:204-243](file://README.md#L204-L243)
- [env.example:1-150](file://env.example#L1-L150)

### Environment Configuration Patterns
Environment variables are loaded in layers:
1. Base `.env`.
2. `.env.{APP_ENV}` such as `.env.local` or `.env.docker`.
3. Values already present in the process environment always win over both file layers.

Important variables include:
- `APP_ENV`, `FLASK_ENV`, `DEBUG`, `LOG_LEVEL`.
- `SECRET_KEY`, `ENCRYPTION_KEY`, `MFA_ENCRYPTION_KEY`.
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`, `DATABASE_URL`.
- `REDIS_URL`, `DISABLE_REDIS`, Celery broker and result settings.
- Mail, SMS, payment provider, storage, backup, monitoring, and compliance keys.
- Wallet and compliance toggles such as `WALLET_ENABLED`, `AML_ENABLED`, `KYC_REQUIRED`, and `TRAVEL_RULE_ENABLED`.

The configuration class also validates required production variables when running in production mode.

```mermaid
flowchart TD
Start(["Process Start"]) --> Snapshot["Snapshot existing os.environ"]
Snapshot --> LoadBase["Load base .env"]
LoadBase --> CheckAppEnv{"APP_ENV file exists?"}
CheckAppEnv --> |Yes| ApplyOverrides["Apply .env.APP_ENV overrides<br/>except preexisting keys"]
CheckAppEnv --> |No| WarnMissing["Warn about missing .env.APP_ENV"]
ApplyOverrides --> BuildConfig["Build Config class"]
WarnMissing --> BuildConfig
BuildConfig --> Validate{"Production mode?"}
Validate --> |Yes| CheckSecrets["Validate required secrets"]
Validate --> |No| Ready["Ready"]
CheckSecrets --> Ready
```

**Diagram sources**
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-307](file://app/config.py#L230-L307)
- [app/config.py:607-681](file://app/config.py#L607-L681)

**Section sources**
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:230-307](file://app/config.py#L230-L307)
- [app/config.py:607-681](file://app/config.py#L607-L681)
- [env.example:1-150](file://env.example#L1-L150)

### Database Migration Execution
Migrations are intentionally not run automatically. Before running them, inspect the current revision and head. Then apply reviewed migrations explicitly.

Recommended workflow:
- Set `APP_ENV=testing` and `FLASK_ENV=testing` for isolated test database behavior.
- Run `flask db current` and `flask db heads`.
- Run `flask db upgrade` after reviewing migration state.
- Use `flask db migrate` only as an explicitly reviewed developer operation.

Alembic is configured under `migrations/alembic.ini`, and Flask-Migrate drives these commands through the application factory.

**Section sources**
- [README.md:227-243](file://README.md#L227-L243)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [app.py:32-43](file://app.py#L32-L43)

### Flask Development Server Startup
Start the Flask development server with appropriate environment variables. The launcher resolves the application factory, logs startup information, and starts Socket.IO.

For local development:
- Set `APP_ENV=local` and `FLASK_ENV=development`.
- Run `flask run`.
- Confirm the health endpoint at `/api/health/ping`.

The launcher supports optional local TLS modes and dynamic public base URL detection for LAN access during development.

**Section sources**
- [README.md:245-257](file://README.md#L245-L257)
- [app.py:32-43](file://app.py#L32-L43)
- [app.py:60-168](file://app.py#L60-L168)

### Docker Compose Deployment
Use Docker Compose to start PostgreSQL 15, Redis 7, the Gunicorn web service, Celery worker, Celery beat, and Nginx. Supply required environment values before starting containers.

Common commands:
- Start services in detached mode.
- Inspect running services.
- Follow web logs.

Do not remove volumes unless you intend to destroy persisted database and Redis data.

```mermaid
graph TB
Compose["docker compose"] --> DB["PostgreSQL 15"]
Compose --> Cache["Redis 7"]
Compose --> Web["Gunicorn Web"]
Compose --> Worker["Celery Worker"]
Compose --> Beat["Celery Beat"]
Compose --> Proxy["Nginx"]
Web --> DB
Web --> Cache
Worker --> Cache
Beat --> Cache
Proxy --> Web
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

**Section sources**
- [README.md:270-284](file://README.md#L270-L284)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

### Testing Setup Against Dedicated PostgreSQL Databases
Tests must run against a dedicated, migrated PostgreSQL database. SQLite or embedded fallbacks are not supported. Set `TEST_DATABASE_URL` before running pytest. The shared fixture fails fast if PostgreSQL is unavailable or the schema is stale.

Steps:
- Ensure a dedicated PostgreSQL database ending in `_test` exists.
- Apply Alembic migrations to that database.
- Set `TEST_DATABASE_URL` to the dedicated test database.
- Run pytest or targeted test modules.

The contract checks enforce:
- PostgreSQL backend.
- Database name ends with `_test`.
- Exactly one Alembic head.
- Required tables and columns exist.
- Database revision matches repository head.

Helper scripts can reset or provision test database schemas when needed.

**Section sources**
- [README.md:286-314](file://README.md#L286-L314)
- [tests/postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)
- [scripts/reset_test_db.py:66-101](file://scripts/reset_test_db.py#L66-L101)
- [scripts/setup_test_db_schema.py:39-105](file://scripts/setup_test_db_schema.py#L39-L105)

### Verification Steps
After setup:
- Confirm the health endpoint responds.
- Verify the active database and migration head.
- Confirm Redis connectivity where enabled.
- Run a small subset of tests against the dedicated test database.

Health endpoint: `GET /api/health/ping`.

**Section sources**
- [README.md:314-314](file://README.md#L314-L314)
- [tests/postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)

## Dependency Analysis
The runtime depends on Flask, SQLAlchemy, psycopg2-binary, Redis, Celery, Alembic, Flask-Migrate, and supporting libraries. Docker Compose orchestrates PostgreSQL 15 and Redis 7 alongside the application services.

```mermaid
graph LR
App["Flask App"] --> SQLAlchemy["SQLAlchemy"]
App --> RedisLib["redis"]
App --> CeleryLib["celery"]
App --> Alembic["alembic"]
App --> Migrate["flask-migrate"]
App --> PostgresDriver["psycopg2-binary"]
PostgresDriver --> PG["PostgreSQL 15"]
RedisLib --> R["Redis 7"]
CeleryLib --> R
```

**Diagram sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [docker-compose.yml:30-83](file://docker-compose.yml#L30-L83)

**Section sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [docker-compose.yml:30-83](file://docker-compose.yml#L30-L83)

## Performance Considerations
- Use a dedicated PostgreSQL instance for tests; avoid shared or production databases.
- Keep migrations explicit and reviewed before applying.
- Tune connection pool settings through environment variables when scaling locally.
- For containerized runs, adjust Gunicorn workers and threads according to CPU and memory limits.
- Monitor Redis memory policy and persistence settings defined in the compose file.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- **Missing `.env` or wrong `APP_ENV`:** Ensure `.env` exists and `APP_ENV` matches your intended layer. The configuration loader warns when `.env.{APP_ENV}` is missing.
- **Database connection failures:** Verify `DATABASE_URL` or `DB_*` variables, ensure PostgreSQL is running, and confirm credentials.
- **Migration head mismatch:** Run `flask db heads` and `flask db current`; apply `flask db upgrade` only after reviewing generated migrations.
- **Test failures due to stale schema:** Ensure `TEST_DATABASE_URL` points to a migrated `_test` database and that Alembic revisions match repository head.
- **Redis authentication errors:** If `REDIS_PASSWORD` is used, ensure the URL encodes special characters correctly and matches the Redis service configuration.
- **Docker volume loss:** Avoid `docker compose down -v` unless you intentionally want to remove database and Redis volumes.

**Section sources**
- [app/config.py:138-210](file://app/config.py#L138-L210)
- [app/config.py:263-307](file://app/config.py#L263-L307)
- [tests/postgres_contract.py:28-134](file://tests/postgres_contract.py#L28-L134)
- [docker-compose.yml:58-83](file://docker-compose.yml#L58-L83)
- [README.md:270-284](file://README.md#L270-L284)

## Conclusion
You now have the essential steps to set up Pamoja locally: install Python and dependencies, configure environment variables, run migrations, start the Flask development server, deploy with Docker Compose, and run tests against a dedicated PostgreSQL database. Follow the verification steps and troubleshooting guidance to resolve common setup issues. For production readiness, review configuration validation, migration hygiene, and container resource limits.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Quick Command Reference
- Create and activate virtual environment (Windows PowerShell):
  - `py -3 -m venv .venv`
  - `& .venv\Scripts\Activate.ps1`
- Install dependencies:
  - `pip install -r requirements.txt`
- Copy environment template:
  - `Copy-Item env.example .env`
- Inspect and apply migrations:
  - `$env:APP_ENV = "testing"`
  - `$env:FLASK_ENV = "testing"`
  - `flask --app 'app:create_app()' db current`
  - `flask --app 'app:create_app()' db heads`
  - `flask --app 'app:create_app()' db upgrade`
- Start Flask development server:
  - `$env:APP_ENV = "local"`
  - `$env:FLASK_ENV = "development"`
  - `flask run`
- Start Docker Compose stack:
  - `docker compose up -d`
  - `docker compose ps`
  - `docker compose logs -f web`
- Run tests:
  - `pytest`
  - `pytest tests\notifications`
  - `pytest tests\test_accommodation_checkout_processes.py`

**Section sources**
- [README.md:213-314](file://README.md#L213-L314)