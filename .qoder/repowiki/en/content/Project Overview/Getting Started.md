# Getting Started

<cite>
**Referenced Files in This Document**
- [README.md](file://README.md)
- [env.example](file://env.example)
- [requirements.txt](file://requirements.txt)
- [docker-compose.yml](file://docker-compose.yml)
- [Dockerfile](file://Dockerfile)
- [app.py](file://app.py)
- [app/config.py](file://app/config.py)
- [migrations/alembic.ini](file://migrations/alembic.ini)
- [scripts/create_migration.py](file://scripts/create_migration.py)
- [scripts/generate_migration.py](file://scripts/generate_migration.py)
- [scripts/sync_check_constraints.py](file://scripts/sync_check_constraints.py)
- [docker-entrypoint.sh](file://docker-entrypoint.sh)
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
This guide helps new developers set up a working local environment for the Pamoja platform. It explains prerequisites, virtual environment setup, dependency installation, environment configuration, database migrations, running the Flask development server, Celery worker and beat processes, Docker Compose usage, common commands, and troubleshooting guidance. The goal is to make the relationship between the web application, PostgreSQL, Redis, and background workers clear while keeping steps practical for newcomers.

Pamoja is a modular multi-domain platform that uses Flask, SQLAlchemy, Alembic, PostgreSQL, Redis, and Celery. Local development can run either directly on your machine or through Docker Compose.

**Section sources**
- [README.md:192-203](file://README.md#L192-L203)
- [README.md:204-244](file://README.md#L204-L244)
- [README.md:245-314](file://README.md#L245-L314)

## Project Structure
At a high level, the repository contains:
- Application code under `app/`
- Configuration and environment templates at the root
- Python dependencies in `requirements.txt`
- Database migrations under `migrations/`
- Docker Compose and Dockerfile for containerized services
- Scripts for migration generation and maintenance tasks

```mermaid
graph TB
Developer["Developer Machine"] --> Venv["Python Virtual Environment"]
Developer --> Docker["Docker Compose"]
Venv --> FlaskApp["Flask App<br/>app.py + app.create_app"]
FlaskApp --> DB["PostgreSQL"]
FlaskApp --> Redis["Redis"]
FlaskApp --> CeleryWorker["Celery Worker"]
FlaskApp --> CeleryBeat["Celery Beat"]
Docker --> ComposeDB["Compose PostgreSQL"]
Docker --> ComposeRedis["Compose Redis"]
Docker --> ComposeWeb["Compose Web"]
Docker --> ComposeCelery["Compose Celery"]
ComposeWeb --> ComposeDB
ComposeWeb --> ComposeRedis
ComposeCelery --> ComposeRedis
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [app.py:32-43](file://app.py#L32-L43)
- [app/config.py:263-306](file://app/config.py#L263-L306)

**Section sources**
- [README.md:61-99](file://README.md#L61-L99)
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)

## Core Components
The local environment depends on these core components:
- Python 3.10+
- PostgreSQL
- Redis
- Flask development server
- Celery worker and beat
- Docker Compose (optional but recommended for consistent service setup)

Key files:
- `requirements.txt` lists all Python dependencies.
- `env.example` provides environment variable defaults.
- `app/config.py` loads layered `.env` files and builds application configuration.
- `app.py` creates the Flask application and starts the server.
- `docker-compose.yml` defines PostgreSQL, Redis, web, Celery worker, Celery beat, and Nginx services.
- `migrations/alembic.ini` configures Alembic migration paths and logging.

**Section sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [env.example:1-150](file://env.example#L1-L150)
- [app/config.py:1-210](file://app/config.py#L1-L210)
- [app.py:1-43](file://app.py#L1-L43)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)

## Architecture Overview
Pamoja runs as a Flask web application backed by PostgreSQL and Redis. Background jobs are handled by Celery using Redis as both broker and result backend. Docker Compose can start all required services together.

```mermaid
graph TB
subgraph "Local Development"
Flask["Flask App"]
Worker["Celery Worker"]
Beat["Celery Beat"]
Postgres["PostgreSQL"]
Redis["Redis"]
end
Flask --> Postgres
Flask --> Redis
Worker --> Redis
Beat --> Redis
```

**Diagram sources**
- [app/config.py:300-306](file://app/config.py#L300-L306)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)

## Detailed Component Analysis

### Prerequisites
Before installing anything, ensure your machine has:
- Python 3.10 or newer
- A running PostgreSQL instance
- A running Redis instance

If you prefer containers, Docker Compose will start PostgreSQL and Redis automatically.

**Section sources**
- [README.md:204-211](file://README.md#L204-L211)
- [docker-compose.yml:27-83](file://docker-compose.yml#L27-L83)

### Step-by-step Installation Using a Virtual Environment
Use a virtual environment to isolate project dependencies.

1. Create and activate a virtual environment.
2. Upgrade pip.
3. Install dependencies from `requirements.txt`.
4. Copy `env.example` to `.env`.
5. Fill in required values such as database credentials, Redis URL, and secret keys.

For Windows PowerShell, use the documented commands. For Unix-like shells, adapt the activation command accordingly.

**Section sources**
- [README.md:213-225](file://README.md#L213-L225)
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [env.example:1-150](file://env.example#L1-L150)

### Environment Configuration
Environment variables are loaded in layers:
1. Base `.env`
2. `.env.{APP_ENV}` based on `APP_ENV`
3. Existing process environment variables always win

Common settings include:
- `APP_ENV`, `FLASK_ENV`, `DEBUG`, `LOG_LEVEL`
- `SECRET_KEY`, `ENCRYPTION_KEY`, `MFA_ENCRYPTION_KEY`
- `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS`, `DATABASE_URL`
- `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- Mail, SMS, payment provider, storage, backup, monitoring, and compliance flags

Never commit secrets. Use `.env.local` or `.env.docker` for overrides.

**Section sources**
- [app/config.py:1-210](file://app/config.py#L1-L210)
- [app/config.py:230-306](file://app/config.py#L230-L306)
- [env.example:1-150](file://env.example#L1-L150)

### Running the Flask Development Server
Start the Flask development server after configuring `.env`.

For local development:
- Set `APP_ENV=local`
- Set `FLASK_ENV=development`
- Run the Flask application

The entry point is the factory function created by the application, and `app.py` launches it with optional TLS support for local development.

**Section sources**
- [README.md:245-258](file://README.md#L245-L258)
- [app.py:32-43](file://app.py#L32-L43)
- [app.py:60-168](file://app.py#L60-L168)

### Running Celery Worker and Beat
Background tasks require a running Redis instance and correct Celery configuration.

Start:
- Celery worker
- Celery beat

On Windows, the worker defaults to a threads pool; Linux defaults to prefork. You can override pool and concurrency through environment variables when needed. Running worker and beat together is intended for development only.

**Section sources**
- [README.md:259-268](file://README.md#L259-L268)
- [app/config.py:300-306](file://app/config.py#L300-L306)
- [docker-entrypoint.sh:91-101](file://docker-entrypoint.sh#L91-L101)

### Docker Compose Setup
Docker Compose starts:
- PostgreSQL 15
- Redis 7
- Flask web service
- Celery worker
- Celery beat
- Nginx reverse proxy

Use non-destructive commands first. Do not remove volumes unless you intentionally want to delete persisted data.

**Section sources**
- [README.md:270-284](file://README.md#L270-L284)
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)
- [Dockerfile:1-46](file://Dockerfile#L1-L46)

### Database Migrations
Database schema changes are managed with Alembic and Flask-Migrate.

Recommended workflow:
1. Inspect current revision and heads.
2. Review migration state.
3. Generate a migration only after reviewing model changes.
4. Apply the migration explicitly.

Do not run migrations automatically. Always review generated migration files before upgrading.

**Section sources**
- [README.md:227-244](file://README.md#L227-L244)
- [README.md:647-748](file://README.md#L647-L748)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [scripts/create_migration.py:40-88](file://scripts/create_migration.py#L40-L88)
- [scripts/generate_migration.py:31-52](file://scripts/generate_migration.py#L31-L52)
- [scripts/sync_check_constraints.py:1871-1933](file://scripts/sync_check_constraints.py#L1871-L1933)

### Testing
Tests must run against a dedicated migrated PostgreSQL database. SQLite fallbacks and raw SQL tests are not supported. Set `TEST_DATABASE_URL` before running pytest.

Run:
- All tests
- Notification tests
- Specific test modules

A project verification script can also be used to check database health.

**Section sources**
- [README.md:286-314](file://README.md#L286-L314)
- [app/config.py:701-753](file://app/config.py#L701-L753)

## Dependency Analysis
The application depends on:
- Flask and related extensions
- SQLAlchemy and Flask-SQLAlchemy
- Alembic and Flask-Migrate
- PostgreSQL driver
- Redis client
- Celery and Kombu
- Pytest and testing helpers
- Optional integrations for email, SMS, payments, media, and observability

```mermaid
graph LR
App["Flask App"] --> FlaskExt["Flask Extensions"]
App --> SQLAlchemy["SQLAlchemy"]
App --> Alembic["Alembic / Flask-Migrate"]
App --> RedisClient["Redis Client"]
App --> CeleryLib["Celery / Kombu"]
App --> Tests["Pytest Suite"]
SQLAlchemy --> PostgreSQL["PostgreSQL"]
RedisClient --> RedisService["Redis"]
CeleryLib --> RedisService
```

**Diagram sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [app/config.py:263-306](file://app/config.py#L263-L306)

**Section sources**
- [requirements.txt:1-128](file://requirements.txt#L1-L128)
- [app/config.py:263-306](file://app/config.py#L263-L306)

## Performance Considerations
- Keep Redis available for sessions, rate limiting, caching, and Celery transport.
- Tune connection pool settings if you see connection exhaustion.
- Use appropriate Celery worker pool and concurrency for your workload.
- Avoid enabling debug mode in production.
- Monitor health endpoints and logs during startup.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

### Database Connectivity Issues
Symptoms:
- Application fails to connect to PostgreSQL
- Migration commands fail
- Test suite cannot reach the database

Checks:
- Confirm `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASS` are correct.
- Confirm `DATABASE_URL` is set if you rely on it.
- Ensure PostgreSQL is running and accessible.
- Verify the configured database exists.
- Check that the test database is separate from production.

**Section sources**
- [app/config.py:263-298](file://app/config.py#L263-L298)
- [app/config.py:701-722](file://app/config.py#L701-L722)
- [README.md:286-314](file://README.md#L286-L314)

### Redis Availability Issues
Symptoms:
- Sessions fail
- Rate limiting fails
- Celery worker cannot connect
- Real-time features do not work

Checks:
- Confirm `REDIS_URL` is correct.
- Confirm Redis is running on the expected host and port.
- If using Docker Compose, confirm the Redis service is healthy.
- Remember that passwords containing special characters must be percent-encoded in the Redis URL.

**Section sources**
- [app/config.py:300-306](file://app/config.py#L300-L306)
- [docker-compose.yml:55-83](file://docker-compose.yml#L55-L83)

### Migration Problems
Symptoms:
- Multiple Alembic heads
- Migration generation fails
- Schema drift between models and database

Checks:
- Inspect current revision and heads.
- Review generated migration files before applying.
- Use explicit upgrade commands.
- For CHECK constraint synchronization, generate and review the migration file before upgrading.

**Section sources**
- [README.md:227-244](file://README.md#L227-L244)
- [README.md:647-748](file://README.md#L647-L748)
- [migrations/alembic.ini:1-54](file://migrations/alembic.ini#L1-L54)
- [scripts/create_migration.py:40-88](file://scripts/create_migration.py#L40-L88)
- [scripts/generate_migration.py:31-52](file://scripts/generate_migration.py#L31-L52)
- [scripts/sync_check_constraints.py:1871-1933](file://scripts/sync_check_constraints.py#L1871-L1933)

### Service Startup Failures
Symptoms:
- Flask server does not start
- Celery worker exits immediately
- Docker Compose services fail health checks

Checks:
- Confirm environment variables are loaded correctly.
- Check logs for missing required production variables.
- Ensure PostgreSQL and Redis are healthy before starting dependent services.
- For Docker Compose, inspect service logs and health status.

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [app/config.py:607-679](file://app/config.py#L607-L679)
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)

## Conclusion
You now have the essential steps to set up Pamoja locally: install Python dependencies, configure environment variables, run database migrations, start the Flask server, launch Celery worker and beat, and optionally use Docker Compose for a complete service stack. When issues arise, verify database connectivity, Redis availability, migration state, and environment configuration. Use the provided commands and troubleshooting sections to diagnose and resolve common setup problems.

[No sources needed since this section summarizes without analyzing specific files]