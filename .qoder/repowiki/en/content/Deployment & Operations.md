# Deployment & Operations

<cite>
**Referenced Files in This Document**
- [Dockerfile](file://Dockerfile)
- [Dockerfile.production](file://Dockerfile.production)
- [docker-compose.yml](file://docker-compose.yml)
- [.codebuddy/docker-compose.prod.yml](file://.codebuddy/docker-compose.prod.yml)
- [docker-entrypoint.sh](file://docker-entrypoint.sh)
- [docker/nginx/nginx.conf](file://docker/nginx/nginx.conf)
- [docker/nginx/afcon360.conf](file://docker/nginx/afcon360.conf)
- [env.example](file://env.example)
- [app/backup/backup_service.py](file://app/backup/backup_service.py)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md)
- [docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md](file://docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md)
- [app/utils/monitoring.py](file://app/utils/monitoring.py)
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
This document provides production-ready deployment and operations guidance for the Pamoja platform. It focuses on containerization, environment configuration, service dependencies, backup and recovery, monitoring, scaling, maintenance procedures, and security hardening. The guidance is grounded in the repository’s Dockerfiles, Compose files, Nginx configuration, entrypoint script, environment template, backup implementation, and operational documentation.

## Project Structure
The deployment surface includes:
- Application containers built from Python base images with a shared entrypoint that waits for PostgreSQL and Redis, validates required environment variables, runs migrations only on the web role, and starts Gunicorn, Celery workers, or Celery Beat based on `CONTAINER_ROLE`.
- A development/staging stack defined by `docker-compose.yml` that provisions PostgreSQL, Redis, Flask/Gunicorn, Celery worker, Celery Beat, and Nginx as a reverse proxy.
- A production-oriented overlay in `.codebuddy/docker-compose.prod.yml` that sets resource limits and conservative defaults for constrained environments.
- Nginx configuration for static assets, health checks, HTTP proxying, WebSocket support, and error pages.
- An environment template listing secrets, database and Redis settings, backups, email, SMS, monitoring, application, wallet, compliance, logging, and security options.
- Backup logic using `pg_dump`, optional compression, checksums, retention cleanup, and off-site upload with verification.
- Operational procedures for credential rotation and safe restore drills.

```mermaid
graph TB
Client["Client"] --> Nginx["Nginx<br/>Reverse Proxy"]
Nginx --> Web["Flask + Gunicorn<br/>Container Role: web"]
Web --> DB["PostgreSQL"]
Web --> Redis["Redis"]
Worker["Celery Worker<br/>Container Role: celery"] --> Redis
Scheduler["Celery Beat<br/>Container Role: celery-beat"] --> Redis
Web -.-> Logs["/app/logs"]
Web -.-> Uploads["/app/uploads"]
Web -.-> Backups["/app/backups"]
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)

**Section sources**
- [Dockerfile:1-46](file://Dockerfile#L1-L46)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [docker-compose.yml:1-213](file://docker-compose.yml#L1-L213)
- [.codebuddy/docker-compose.prod.yml:1-54](file://.codebuddy/docker-compose.prod.yml#L1-L54)
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)
- [env.example:1-150](file://env.example#L1-L150)

## Core Components
- Container image build:
  - Base images use slim Python distributions.
  - System packages include PostgreSQL client, Redis tools, netcat, curl, and build essentials.
  - Python dependencies are installed before copying application code to leverage layer caching.
  - A non-root user is created and runtime directories are prepared with correct ownership.
  - Healthcheck probes the application health endpoint.
  - Entrypoint script performs dependency readiness checks, environment validation, migration execution (web only), and process selection.

- Service orchestration:
  - PostgreSQL stores application data with UTF-8 encoding and UTC timezone.
  - Redis acts as broker, result backend, and cache with memory limits, eviction policy, persistence, and password protection.
  - Gunicorn serves the Flask application with configurable workers, threads, and timeout.
  - Celery worker consumes background tasks; Celery Beat schedules periodic jobs.
  - Nginx proxies HTTP traffic, serves static assets, supports WebSocket upgrades, and exposes health endpoints.

- Environment configuration:
  - Secrets and keys must be provided through environment files or orchestrator secret management.
  - Database and Redis connection parameters are supplied via environment variables.
  - Logging level and file path are configurable.
  - Monitoring URLs and Grafana credentials are included in the template.

**Section sources**
- [Dockerfile:1-46](file://Dockerfile#L1-L46)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)
- [env.example:1-150](file://env.example#L1-L150)

## Architecture Overview
The platform follows a layered architecture:
- Edge: Nginx terminates external connections, forwards requests to the application, and serves immutable static assets.
- Application: Flask app runs under Gunicorn inside a containerized Python runtime.
- Background processing: Celery workers consume tasks from Redis; Celery Beat schedules recurring jobs.
- Data: PostgreSQL persists relational data; Redis provides messaging, caching, and session storage.

```mermaid
graph TB
subgraph "Edge"
Nginx["Nginx<br/>Ports 80/443"]
end
subgraph "Application Layer"
Web["Web Container<br/>Gunicorn + Flask"]
Worker["Worker Container<br/>Celery"]
Beat["Beat Container<br/>Celery Beat"]
end
subgraph "Data Layer"
PG["PostgreSQL<br/>Volume: postgres_data"]
RD["Redis<br/>Volume: redis_data"]
end
subgraph "Storage"
VLogs["Volume: app_logs"]
VStatic["Bind Mount: ./static"]
end
Client["Clients"] --> Nginx
Nginx --> Web
Web --> PG
Web --> RD
Worker --> RD
Beat --> RD
Web --> VLogs
Web --> VStatic
```

**Diagram sources**
- [docker-compose.yml:25-213](file://docker-compose.yml#L25-L213)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)

## Detailed Component Analysis

### Docker Build and Entrypoint
The container build stages ensure reproducible builds, minimal attack surface, and secure runtime behavior:
- Install system dependencies once and cache them efficiently.
- Copy requirements first to maximize layer cache hits.
- Create a dedicated non-root user and set ownership for runtime directories.
- Expose port 5000 and define a healthcheck probing `/health`.
- Entrypoint script:
  - Waits for PostgreSQL using `pg_isready`.
  - Waits for Redis using netcat connectivity check.
  - Validates critical environment variables and fails fast if missing.
  - Runs migrations only when `CONTAINER_ROLE=web`.
  - Starts Gunicorn, Celery worker, or Celery Beat based on arguments and environment.

```mermaid
flowchart TD
Start(["Container Start"]) --> WaitDB["Wait for PostgreSQL"]
WaitDB --> WaitRedis["Wait for Redis"]
WaitRedis --> ValidateEnv["Validate Required Environment Variables"]
ValidateEnv --> RoleCheck{"Role == web?"}
RoleCheck --> |Yes| Migrate["Run DB Migrations"]
RoleCheck --> |No| SkipMigrate["Skip Migrations"]
Migrate --> SeedRoles["Seed Roles (best-effort)"]
SkipMigrate --> ProcessSelect["Process Selection"]
SeedRoles --> ProcessSelect
ProcessSelect --> Gunicorn["Start Gunicorn"]
ProcessSelect --> Celery["Start Celery Worker"]
ProcessSelect --> Beat["Start Celery Beat"]
Gunicorn --> End(["Running"])
Celery --> End
Beat --> End
```

**Diagram sources**
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)

**Section sources**
- [Dockerfile:1-46](file://Dockerfile#L1-L46)
- [Dockerfile.production:1-48](file://Dockerfile.production#L1-L48)
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)

### Nginx Reverse Proxy and Static Assets
Nginx configuration:
- Global settings enable keepalive and include per-server configurations.
- Upstream points to the Flask service on port 5000.
- Static assets are served directly with long-lived cache headers.
- Health endpoint is proxied without access logs.
- Main location proxies HTTP requests with proper forwarding headers and timeouts.
- WebSocket path enables upgrade headers and extended read timeout.
- Error pages are configured for common server errors.

```mermaid
flowchart TD
Request["Incoming Request"] --> Route{"Path"}
Route --> |/static/*| ServeStatic["Serve /app/static with Cache-Control"]
Route --> |/api/health/ping| ProxyHealth["Proxy to web health endpoint"]
Route --> |/ws/*| WS["Upgrade to WebSocket"]
Route --> |Other| ProxyApp["Proxy to web with headers and timeouts"]
ProxyApp --> Response["Response"]
WS --> Response
ProxyHealth --> Response
ServeStatic --> Response
```

**Diagram sources**
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)

**Section sources**
- [docker/nginx/nginx.conf:1-17](file://docker/nginx/nginx.conf#L1-L17)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)

### Database and Redis Configuration
- PostgreSQL:
  - Image uses Alpine variant with explicit UTC timezone.
  - Volume mounts persist data across restarts.
  - Healthcheck uses `pg_isready` with user and database name resolution from environment.
  - Resource limits constrain CPU and memory.

- Redis:
  - Image uses Alpine variant with append-only file and periodic snapshots.
  - Memory limit and eviction policy protect against unbounded growth.
  - Password authentication enforced via command-line setting.
  - Healthcheck pings Redis with the configured password.

```mermaid
sequenceDiagram
participant App as "Web/Celery"
participant PG as "PostgreSQL"
participant RD as "Redis"
App->>PG : Connect using DB_HOST, DB_USER, DB_PASS, DB_NAME
App->>RD : Connect using REDIS_URL or host/port/password
Note over App,PG : pg_isready ensures startup readiness
Note over App,RD : nc -z ensures connectivity before boot
```

**Diagram sources**
- [docker-compose.yml:25-83](file://docker-compose.yml#L25-L83)
- [docker-entrypoint.sh:1-25](file://docker-entrypoint.sh#L1-L25)

**Section sources**
- [docker-compose.yml:25-83](file://docker-compose.yml#L25-L83)
- [env.example:19-31](file://env.example#L19-L31)

### Gunicorn and Celery Workers
- Gunicorn:
  - Bound to all interfaces on port 5000.
  - Workers, threads, and timeout are controlled by environment variables.
  - Access and error logs are emitted to standard output for container log aggregation.

- Celery:
  - Worker concurrency and prefetch multiplier are configurable.
  - Default queues include critical, default, and bulk families.
  - Task lifetime is bounded by max tasks per child to mitigate memory leaks.
  - Beat scheduler runs periodic jobs and can accept additional arguments.

```mermaid
classDiagram
class WebService {
+bind_port : 5000
+workers : int
+threads : int
+timeout : int
+logs : stdout
}
class CeleryWorker {
+concurrency : int
+prefetch_multiplier : int
+max_tasks_per_child : int
+queues : list
}
class CeleryBeat {
+schedule : cron
+loglevel : string
}
WebService --> Redis : "broker/result/backend"
CeleryWorker --> Redis : "consume tasks"
CeleryBeat --> Redis : "publish scheduled tasks"
```

**Diagram sources**
- [docker-entrypoint.sh:61-101](file://docker-entrypoint.sh#L61-L101)
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)

**Section sources**
- [docker-entrypoint.sh:61-101](file://docker-entrypoint.sh#L61-L101)
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)

### Backup and Recovery Procedures
Backup capabilities:
- Database backups use `pg_dump` with verbose output, clean mode, and optional compression.
- File backups archive templates, static assets, uploads, and logs into compressed archives.
- Config backups capture application configuration artifacts.
- Full backups run database, files, and config steps with progress tracking and failure handling.
- Retention cleanup removes older backups per schedule.
- Off-site uploads verify content integrity using SHA-256 and expected size.

Recovery procedures:
- Local restores target disposable test databases during drills.
- Restore utilities validate object key, checksum, and size before restoring.
- Safe rollout requires persistent backup directories and staged testing before enabling production off-site uploads.

```mermaid
flowchart TD
Start(["Initiate Backup"]) --> DB["Create Database Dump"]
DB --> Files["Archive Files and Logs"]
Files --> Config["Capture Configuration Artifacts"]
Config --> Cleanup["Cleanup Old Backups"]
Cleanup --> Offsite{"Off-site Enabled?"}
Offsite --> |Yes| Upload["Upload Artifact with Checksum"]
Offsite --> |No| Complete["Complete Backup Record"]
Upload --> Verify["Verify SHA-256 and Size"]
Verify --> Complete
Complete --> End(["Backup Finished"])
```

**Diagram sources**
- [app/backup/backup_service.py:836-972](file://app/backup/backup_service.py#L836-L972)
- [app/backup/backup_service.py:974-1172](file://app/backup/backup_service.py#L974-L1172)

Operational drill guidance:
- Confirm persistent backup directory or volume.
- Configure staging bucket and least-privilege identity.
- Validate local backup creation.
- Enable off-site upload in staging and confirm metadata indicates verification success.
- Download and verify artifact using recorded object key, SHA-256, and expected size.
- Restore to a disposable test database with strict confirmation flags.
- Only after successful staging drill should production credentials be added and feature enabled.

**Section sources**
- [app/backup/backup_service.py:836-972](file://app/backup/backup_service.py#L836-L972)
- [app/backup/backup_service.py:974-1172](file://app/backup/backup_service.py#L974-L1172)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md:101-117](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md#L101-L117)

### Production Deployment Strategies
Environment variable management:
- Provide secrets through environment files or orchestrator secret stores.
- Ensure `SECRET_KEY`, `ENCRYPTION_KEY`, and other cryptographic values are stable across nodes and not committed to version control.
- Use distinct values for each environment and rotate according to policy.

Secret rotation:
- Rotate PostgreSQL credentials by updating Compose/runtime configuration and restarting services while preserving volumes.
- Rotate Redis password by coordinating clients and Redis restart within a maintenance window; preserve Redis data volume and verify queue contents remain intact.
- Validate new credentials interactively before promoting to full production.

Configuration best practices:
- Keep `FLASK_ENV=production` and disable debug features.
- Set appropriate logging levels and centralized log paths.
- Enforce owner-managed communication settings where applicable.
- Use resource limits and conservative defaults for constrained environments.

**Section sources**
- [env.example:1-150](file://env.example#L1-L150)
- [docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md:50-63](file://docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md#L50-L63)
- [.codebuddy/docker-compose.prod.yml:1-54](file://.codebuddy/docker-compose.prod.yml#L1-L54)

### Monitoring and Logging Setup
Monitoring utilities:
- Operation context managers record start time, duration, success/failure status, and structured tags.
- Span-compatible methods allow integration with tracing systems without breaking existing callers.
- Errors include duration and error details for faster triage.

Logging:
- Application logs are written to standard output for container log collection.
- Log level and file path are configurable via environment variables.
- Nginx error logs are retained at the configured path.

```mermaid
flowchart TD
OpStart["Operation Start"] --> Track["Record Start Time and Tags"]
Track --> Execute["Execute Business Logic"]
Execute --> Success{"Success?"}
Success --> |Yes| LogOK["Log Completed with Duration"]
Success --> |No| LogErr["Log Error with Duration and Details"]
LogOK --> OpEnd(["Operation End"])
LogErr --> OpEnd
```

**Diagram sources**
- [app/utils/monitoring.py:16-71](file://app/utils/monitoring.py#L16-L71)

**Section sources**
- [app/utils/monitoring.py:1-71](file://app/utils/monitoring.py#L1-L71)
- [env.example:121-126](file://env.example#L121-L126)

### Scaling Considerations
Horizontal scaling:
- Increase Gunicorn workers and threads based on CPU cores and I/O characteristics.
- Scale Celery workers horizontally; ensure Redis broker has sufficient memory and persistence settings.
- Use Nginx upstream configuration to distribute load across multiple web instances.

Load balancing:
- Nginx maintains keepalive connections to the upstream web service.
- Proxy timeouts are tuned for long-running requests and WebSocket sessions.

Database replication:
- PostgreSQL replication is not configured in the current Compose stack; plan separate infrastructure for primary/replica topology.
- Ensure backups and off-site storage are part of the replication strategy.

Capacity planning:
- Apply resource limits for each service to prevent noisy neighbor issues.
- Monitor Redis memory usage and adjust `maxmemory` and eviction policy.
- Tune Celery concurrency and prefetch multiplier to match task profiles.

**Section sources**
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)
- [docker/nginx/afcon360.conf:1-49](file://docker/nginx/afcon360.conf#L1-L49)
- [.codebuddy/docker-compose.prod.yml:1-54](file://.codebuddy/docker-compose.prod.yml#L1-L54)

### Operational Procedures
Maintenance windows:
- Gracefully stop Celery Beat first, then workers with sufficient termination grace periods to complete active tasks.
- Stop web processes last; do not purge Redis queues or delete volumes during rotation.
- Recreate dependent services (e.g., Redis) with updated protected settings while preserving data volumes.

Emergency response:
- Verify health endpoints for Nginx, web, PostgreSQL, and Redis.
- Inspect container logs for dependency readiness failures and environment validation errors.
- Validate environment variables and secrets before restarting services.

Incident management:
- Capture structured logs with operation names, durations, tags, and error details.
- Preserve backup artifacts and off-site metadata for forensic analysis.
- Follow staged restoration drills to validate recovery paths before applying to production.

**Section sources**
- [docker-entrypoint.sh:1-106](file://docker-entrypoint.sh#L1-L106)
- [docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md:50-63](file://docs/operations/PRODUCTION_CREDENTIAL_ROTATION.md#L50-L63)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md:101-117](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md#L101-L117)

### Security Hardening and Compliance Auditing
Hardening practices:
- Run containers as non-root users.
- Enforce Redis password authentication and store it securely.
- Use minimal base images and install only required system packages.
- Disable debug modes and restrict sensitive environment variables.

Vulnerability scanning:
- Scan base images and application layers regularly.
- Pin dependency versions and review advisories.
- Integrate scanning into CI pipelines and block deployments on critical findings.

Compliance auditing:
- Generate compliance reports and track approvals.
- Maintain audit trails for administrative actions.
- Store backups securely and verify integrity before restoration.

**Section sources**
- [Dockerfile:23-38](file://Dockerfile#L23-L38)
- [Dockerfile.production:24-39](file://Dockerfile.production#L24-L39)
- [env.example:1-150](file://env.example#L1-L150)

## Dependency Analysis
Service dependencies and startup order:
- Web depends on healthy PostgreSQL and Redis.
- Celery worker and Beat depend on healthy PostgreSQL and Redis.
- Nginx depends on the web service.
- Entrypoint enforces readiness checks for PostgreSQL and Redis before starting application processes.

```mermaid
graph LR
PG["PostgreSQL"] --> Web["Web"]
RD["Redis"] --> Web
PG --> Worker["Celery Worker"]
RD --> Worker
PG --> Beat["Celery Beat"]
RD --> Beat
Web --> Nginx["Nginx"]
```

**Diagram sources**
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)
- [docker-entrypoint.sh:1-25](file://docker-entrypoint.sh#L1-L25)

**Section sources**
- [docker-compose.yml:84-183](file://docker-compose.yml#L84-L183)
- [docker-entrypoint.sh:1-25](file://docker-entrypoint.sh#L1-L25)

## Performance Considerations
- Tune Gunicorn workers and threads to match available CPU resources and workload type.
- Adjust Celery concurrency and prefetch multiplier based on task duration and queue depth.
- Configure Redis memory limits and eviction policies to avoid out-of-memory conditions.
- Use Nginx keepalive and appropriate proxy timeouts for long-running operations.
- Monitor application metrics and logs to identify bottlenecks and capacity constraints.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing environment variables:
  - The entrypoint validates required variables and exits with an error message listing missing keys.
  - Verify `.env` or orchestrator secret injection contains `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, and `SECURITY_SALT`.

- Database not ready:
  - Entrypoint polls `pg_isready` until the database accepts connections.
  - Confirm `DB_HOST`, `DB_USER`, and `DB_NAME` resolve correctly.

- Redis not reachable:
  - Entrypoint uses netcat connectivity checks against `REDIS_HOST` and `REDIS_PORT`.
  - Ensure Redis password and URL are consistent across services.

- Health check failures:
  - Container healthcheck probes `/health`; Nginx healthcheck verifies root availability.
  - Inspect web logs and Nginx error logs for upstream errors.

- Backup failures:
  - Review backup progress messages and error logs.
  - Validate database credentials and disk space for backup directories.
  - For off-site uploads, verify object key, checksum, and size metadata.

**Section sources**
- [docker-entrypoint.sh:27-42](file://docker-entrypoint.sh#L27-L42)
- [docker-entrypoint.sh:1-25](file://docker-entrypoint.sh#L1-L25)
- [docker-compose.yml:113-118](file://docker-compose.yml#L113-L118)
- [docker-compose.yml:203-207](file://docker-compose.yml#L203-L207)
- [app/backup/backup_service.py:968-972](file://app/backup/backup_service.py#L968-L972)

## Conclusion
The Pamoja platform’s deployment model centers on containerized services orchestrated by Docker Compose, with clear separation between web, background workers, scheduler, and edge proxy. Robust entrypoint logic ensures dependency readiness and environment correctness. Backup and recovery procedures provide integrity-verified artifacts and staged restore drills. Monitoring utilities and structured logging support observability, while scaling and security guidance help maintain production stability and compliance.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Appendix A: Environment Variables Reference
Key categories covered by the environment template:
- Security keys and encryption settings.
- Database connection parameters.
- Redis connection and password.
- Backup directory and off-site storage options.
- Payment provider credentials.
- Email and SMS provider settings.
- Monitoring URLs and Grafana password.
- Application flags, session timeout, and MFA settings.
- Wallet limits and compliance toggles.
- Logging level and file path.
- Password policy and session integrity controls.

**Section sources**
- [env.example:1-150](file://env.example#L1-L150)

### Appendix B: Compose Profiles and Resource Limits
Production overlay defines conservative resource limits and disables Nginx by profile for constrained environments. Adjust limits based on actual workload and node capacity.

**Section sources**
- [.codebuddy/docker-compose.prod.yml:1-54](file://.codebuddy/docker-compose.prod.yml#L1-L54)