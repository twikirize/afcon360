# System Monitoring & Health

<cite>
**Referenced Files in This Document**
- [health.py](file://app/api/health.py)
- [monitoring.py](file://app/utils/monitoring.py)
- [metrics_service.py](file://app/events/metrics_service.py)
- [metrics.py](file://app/media/metrics.py)
- [monitor.html](file://templates/monitor.html)
- [backup_service.py](file://app/backup/backup_service.py)
- [backup_tasks.py](file://app/tasks/backup_tasks.py)
- [__init__.py](file://app/notifications/__init__.py)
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
This document explains the system monitoring and health capabilities implemented in the application. It covers:
- Real-time operational oversight through a live dashboard
- Health endpoints for liveness, readiness, and module status
- Performance metrics collection and reporting
- Alerting foundations via the notification subsystem
- Log aggregation and analysis support
- Capacity planning inputs from event and transport analytics
- Backup verification and disaster recovery readiness
- Integration points for external monitoring services and exportable reports

The goal is to help operators monitor system status, detect degradation early, investigate issues efficiently, and maintain reliable backups with verified integrity.

## Project Structure
Monitoring-related functionality spans several modules:
- API health endpoints under app/api
- Shared monitoring utilities under app/utils
- Event metrics service under app/events
- Prometheus-style media metrics under app/media
- Live monitoring UI template under templates
- Backup and disaster recovery engine under app/backup with scheduled tasks under app/tasks
- Notification system foundation under app/notifications

```mermaid
graph TB
subgraph "API Layer"
H["Health Endpoints<br/>app/api/health.py"]
end
subgraph "Observability Utilities"
M["Monitoring Utilities<br/>app/utils/monitoring.py"]
PM["Prometheus Media Metrics<br/>app/media/metrics.py"]
end
subgraph "Analytics & Reporting"
EMS["Event Metrics Service<br/>app/events/metrics_service.py"]
end
subgraph "Live Dashboard"
UI["Monitor Template<br/>templates/monitor.html"]
end
subgraph "Backup & DR"
BS["Backup Service<br/>app/backup/backup_service.py"]
BT["Backup Tasks<br/>app/tasks/backup_tasks.py"]
end
subgraph "Alerting Foundation"
N["Notification Package<br/>app/notifications/__init__.py"]
end
H --> M
H --> EMS
UI --> H
UI --> M
EMS --> PM
BS --> BT
N --> H
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

## Core Components
- Health endpoints provide lightweight liveness checks, dependency readiness, and module availability.
- Monitoring utilities offer structured logging, span-like context management, circuit breaker patterns, and request-scoped context tracking.
- Event metrics service aggregates registrations, revenue, check-in rates, geographic distribution, and organizer/system-wide KPIs.
- Media metrics expose Prometheus counters, histograms, and gauges for processing throughput and queue depth.
- Live monitor template renders real-time throughput, error rates, inventory levels, and a live event feed using Socket.IO.
- Backup service implements database dumps, file/config snapshots, SHA-256 checksums, off-site replication, and restore verification.
- Scheduled backup tasks integrate with Celery beat for automated runs and on-demand triggers.
- Notification package provides a unified event backbone and delivery primitives that can be used for alerting.

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

## Architecture Overview
The monitoring architecture combines HTTP health probes, structured observability utilities, business metrics, a live dashboard, and robust backup/restore workflows. Alerts are grounded by the notification subsystem, while Prometheus metrics enable integration with external monitoring stacks.

```mermaid
sequenceDiagram
participant Probe as "External Probe / Load Balancer"
participant Health as "Health Endpoints<br/>app/api/health.py"
participant DB as "Database"
participant Redis as "Redis (optional)"
participant Module as "Module Toggle Service"
participant UI as "Monitor UI<br/>templates/monitor.html"
participant Events as "Event Metrics Service<br/>app/events/metrics_service.py"
participant Media as "Media Metrics<br/>app/media/metrics.py"
participant Backup as "Backup Service<br/>app/backup/backup_service.py"
participant Tasks as "Backup Tasks<br/>app/tasks/backup_tasks.py"
participant Notify as "Notification Package<br/>app/notifications/__init__.py"
Probe->>Health : GET /api/health/ping
Health-->>Probe : 200 {status : ok}
Probe->>Health : GET /api/health/ready
Health->>DB : SELECT 1
DB-->>Health : OK or error
alt Redis required
Health->>Redis : ping()
Redis-->>Health : OK or error
end
Health-->>Probe : 200 ready or 503 not_ready
UI->>Events : Fetch event metrics
Events-->>UI : Registrations, revenue, check-in rate
UI->>Media : Read Prometheus metrics
Media-->>UI : Counters/histograms/gauges
Tasks->>Backup : Create scheduled backup
Backup-->>Tasks : Record + checksum + optional offsite upload
Notify-->>UI : Alert events (via event backbone)
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

## Detailed Component Analysis

### Health Endpoints
The health blueprint exposes three endpoints:
- Liveness probe: returns a simple success response without dependencies.
- Readiness probe: validates database connectivity and optionally Redis; returns 200 when ready, 503 otherwise. The response is intentionally opaque for security.
- Module health: requires authentication and returns enabled/disabled status for core modules.

```mermaid
flowchart TD
Start(["Request"]) --> Type{"Endpoint"}
Type --> |/ping| Ping["Return {status: 'ok'}"]
Type --> |/ready| Ready["Check DB<br/>Optionally check Redis"]
Ready --> DepOK{"All required deps OK?"}
DepOK --> |Yes| ReadyOK["Return {status: 'ready'} 200"]
DepOK --> |No| ReadyNot["Return {status: 'not_ready'} 503"]
Type --> |/modules| Modules["Require login<br/>Enumerate module toggles"]
Modules --> ModResp["Return module statuses"]
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)

### Monitoring Utilities
The monitoring utilities provide:
- A context manager for operation timing and structured logging
- Span-compatible methods for compatibility with tracing systems
- Decorators for endpoint and operation tracking
- A simple circuit breaker decorator to protect downstream calls
- Thread-local request context helpers
- Lightweight funnel event tracking with optional structlog integration

```mermaid
classDiagram
class MonitorContext {
+string operation_name
+dict tags
+float start_time
+bool success
+__enter__()
+__exit__(exc_type, exc_val, exc_tb)
+set_status(status, description)
+set_attribute(key, value)
+end()
}
class MonitoringHelpers {
+monitor_endpoint(name)
+record_metric(name, value, tags)
+start_span(operation_name, **kwargs)
+track_operation(name)
+with_circuit_breaker(failure_threshold, reset_timeout, expected_exceptions)
+get_request_context()
+set_request_context(data)
+track_booking_funnel_event(event_name, properties)
}
MonitoringHelpers --> MonitorContext : "creates"
```

**Diagram sources**
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)

**Section sources**
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)

### Event Metrics Service
The event metrics service computes:
- Per-event metrics: daily registration trends, payment breakdowns, ticket type revenue, geographic distribution, waitlist counts, and check-in rates
- Organizer metrics: aggregated registrations, revenue, checked-in counts, and top events
- System-wide metrics: total events, registrations, revenue, check-ins, status/category breakdowns, and daily creation trends
- Revenue metrics: daily revenue, transaction counts, average transaction value, and category-level revenue

Timezone-aware queries ensure consistent reporting across time zones.

```mermaid
flowchart TD
Input(["Event/Organizer/System Request"]) --> Zone["Resolve Report Timezone"]
Zone --> Queries["Aggregate Registrations, Payments,<br/>Check-ins, Categories"]
Queries --> Transform["Convert to Dictionaries"]
Transform --> Output(["Metrics Payload"])
```

**Diagram sources**
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)

**Section sources**
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)

### Media Metrics
Prometheus metrics are exposed for media processing:
- Counter for total processing attempts by status
- Histogram for processing duration buckets
- Gauge for current queue size

These metrics can be scraped by Prometheus and visualized in dashboards.

**Section sources**
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)

### Live Monitoring Dashboard
The monitor template renders:
- Environment badges and connection state
- Key performance indicators: total requests, reserved/sold/sold-out/errors, and per-second rates
- Live event feed with timestamps and status
- Inventory levels per ticket type
- Throughput chart showing request and failure rates over a rolling window

It connects via Socket.IO when enabled and updates charts and logs in real time.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Socket as "Socket.IO Client"
participant Server as "Server Events"
participant Chart as "Chart.js"
Browser->>Socket : Initialize connection
Socket-->>Browser : connect / disconnect / error
Server-->>Socket : reservation_event payload
Socket->>Browser : onEvent(payload)
Browser->>Chart : Update datasets (req/s, fail/s)
Browser->>Browser : Append log row, update inventory list
```

**Diagram sources**
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)

**Section sources**
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)

### Backup Verification and Disaster Recovery Readiness
The backup system ensures:
- Database dumps via pg_dump with timeouts and environment-based credentials
- File and configuration backups
- SHA-256 checksums for local artifacts
- Optional off-site replication to OCI Object Storage with size and metadata verification
- Restore download with strict validation of bucket, object key, size, and checksum
- Progress tracking with cancellation support and Socket.IO updates
- Retention policies and scheduling via Celery beat

```mermaid
flowchart TD
Trigger(["Scheduled or On-Demand"]) --> Create["Create Backup Record"]
Create --> Dump["Run pg_dump / tar.gz"]
Dump --> Checksum["Compute SHA-256"]
Checksum --> Offsite{"Off-site Enabled?"}
Offsite --> |Yes| Upload["Upload to OCI Bucket"]
Upload --> Verify["Verify Size + Metadata + Content Hash"]
Offsite --> |No| Finalize["Finalize Local Record"]
Verify --> Finalize
Finalize --> Complete["Mark COMPLETED"]
Fail(["Failure"]) --> FailState["Mark FAILED + Error Message"]
```

**Diagram sources**
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)

**Section sources**
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)

### Alerting System Foundations
The notification package provides:
- Unified event backbone for publishing domain events
- Policy engine and audience targeting
- Delivery channels and asynchronous task execution
- Aggregation and logging primitives

While a dedicated incident management system is planned, these components form the foundation for alert routing and notifications.

**Section sources**
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

## Dependency Analysis
Key relationships:
- Health endpoints depend on SQLAlchemy session and optional Redis client
- Monitoring utilities are framework-agnostic and used across services
- Event metrics service depends on models and timezone policy utilities
- Media metrics rely on Prometheus client library
- Backup service orchestrates subprocess calls and optional S3-compatible storage
- Scheduled tasks coordinate with Celery beat and system configuration

```mermaid
graph LR
Health["Health Endpoints"] --> DB["SQLAlchemy Session"]
Health --> Redis["Redis Client"]
Health --> ModuleToggle["Module Toggle Service"]
Utils["Monitoring Utilities"] --> Logging["Structured Logging"]
MetricsSvc["Event Metrics Service"] --> Models["Event Models"]
MetricsSvc --> TZ["Timezone Policy"]
MediaMetrics["Media Metrics"] --> Prometheus["Prometheus Client"]
BackupSvc["Backup Service"] --> PGTools["pg_dump / psql"]
BackupSvc --> OCI["OCI Object Storage"]
Tasks["Backup Tasks"] --> Beat["Celery Beat"]
Tasks --> BackupSvc
Notify["Notification Package"] --> EventBus["Event Backbone"]
```

**Diagram sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

## Performance Considerations
- Use the liveness endpoint for container orchestration and the readiness endpoint for dependency validation before serving traffic.
- Keep the readiness response minimal and avoid exposing sensitive details externally.
- Prefer structured logging and span attributes for correlation IDs and tags to aid debugging.
- Use the circuit breaker pattern around external calls to prevent cascading failures.
- For high-volume metrics, prefer Prometheus histograms and gauges for efficient scraping.
- In the live dashboard, limit retained log entries and chart windows to control memory usage.
- Schedule backups during low-traffic windows and enforce timeouts to avoid blocking workers.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Readiness returning not_ready: verify database connectivity and whether Redis is required; inspect server logs for warnings.
- Module health unauthorized: ensure the caller has appropriate roles; only app owners and super admins can access module status.
- Live dashboard disconnected: confirm Socket.IO initialization and that realtime streaming is enabled.
- Backup failures: check tool availability (pg_dump/psql), database credentials, disk space, and off-site configuration; review progress details and error messages.
- Prometheus metrics missing: ensure the media metrics module is imported and the scrape endpoint is configured.

**Section sources**
- [health.py:1-98](file://app/api/health.py#L1-L98)
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)

## Conclusion
The application provides a solid foundation for system monitoring and health:
- Clear liveness and readiness checks
- Structured observability utilities
- Business-focused event metrics
- Prometheus-ready media metrics
- A live dashboard for real-time insights
- Robust backup and restore with integrity verification
- An extensible notification backbone for alerting

Operators should combine these tools with external monitoring and alerting platforms to achieve comprehensive coverage, actionable insights, and resilient operations.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Monitoring Dashboard Capabilities
- Displays environment context and connection state
- Shows request totals, reserved/sold/sold-out/error counts
- Computes per-second throughput and failure rates
- Renders live event feed and inventory levels
- Updates charts with rolling windows

**Section sources**
- [monitor.html:1-221](file://templates/monitor.html#L1-L221)

### Performance Metrics Collection
- Response times and error rates via structured logging and span attributes
- Business KPIs via event metrics service
- Resource utilization via Prometheus counters, histograms, and gauges

**Section sources**
- [monitoring.py:1-231](file://app/utils/monitoring.py#L1-L231)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)

### Alerting System
- Event-driven notification backbone supports policy-based routing and multi-channel delivery
- Future incident management is planned to formalize grouping, severity, and investigation workflows

**Section sources**
- [__init__.py:1-144](file://app/notifications/__init__.py#L1-L144)

### Capacity Planning Inputs
- Event metrics provide registration trends, revenue, and check-in rates
- Transport analytics include trip performance and demand distributions
- These inputs inform scaling decisions and resource provisioning

**Section sources**
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)

### Backup Verification and Disaster Recovery
- Automated scheduled and on-demand backups
- SHA-256 checksums and off-site replication with verification
- Restore downloads validated against recorded metadata and content hashes
- Progress tracking and cancellation support

**Section sources**
- [backup_service.py:1-800](file://app/backup/backup_service.py#L1-L800)
- [backup_tasks.py:1-117](file://app/tasks/backup_tasks.py#L1-L117)

### External Monitoring Integration and Export
- Prometheus metrics for media processing
- Structured logs suitable for log aggregators
- Event metrics payloads suitable for export and compliance reporting

**Section sources**
- [metrics.py:1-21](file://app/media/metrics.py#L1-L21)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)