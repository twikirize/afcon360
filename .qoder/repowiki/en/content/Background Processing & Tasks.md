# Background Processing & Tasks

<cite>
**Referenced Files in This Document**
- [celery_app.py](file://app/celery_app.py)
- [tasks.py (notifications)](file://app/notifications/tasks.py)
- [tasks.py (media)](file://app/media/tasks.py)
- [tasks.py (events)](file://app/events/tasks.py)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
- [backup_tasks.py](file://app/tasks/backup_tasks.py)
- [reconcile.py](file://app/tasks/reconcile.py)
- [accommodation_reminders.py](file://app/tasks/accommodation_reminders.py)
- [cleanup.py](file://app/tasks/cleanup.py)
- [transport_recovery.py](file://app/tasks/transport_recovery.py)
- [transport_permission_purge.py](file://app/tasks/transport_permission_purge.py)
- [account_closure.py](file://app/tasks/account_closure.py)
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
This document explains the Pamoja platform’s background processing system built on Celery. It covers application configuration, worker pool selection, task routing, priority handling, retry and failure policies, dead letter queue management, scheduled jobs via Celery Beat, scaling strategies, monitoring approaches, performance tuning, idempotency patterns, debugging techniques, and integration with the main application’s event-driven architecture. The goal is to provide both a high-level understanding and actionable operational guidance for running reliable, scalable background workloads across notification delivery, media processing, webhook processing, accommodation reminders, backup operations, and reconciliation jobs.

## Project Structure
The background processing layer is centered around a single Celery application factory that wires up task modules, Beat schedules, queue routing, and Flask context binding. Task modules are organized by domain:

- Notifications: delivery, scheduling, cleanup, and resend workflows
- Media: image/video/document processing with self-healing and audit trails
- Events: registration QR/email generation, reaper tasks, waitlist conversion, capacity release
- Webhooks: outbound partner webhook dispatch and dead-letter retries
- Accommodation: reminder and booking lifecycle maintenance
- Backup: scheduled backups and disaster recovery checks
- Reconciliation: financial and data reconciliation jobs
- Transport: transient offer index cleanup, dispatch recovery, stall/trip timeout recovery, scheduled route execution, and permission purges
- Account closure: finalization of due closures

```mermaid
graph TB
subgraph "Celery Application"
CA["make_celery()<br/>broker/backend<br/>beat_schedule<br/>task_routes"]
end
subgraph "Task Modules"
N["Notifications<br/>send_notification_task<br/>schedule_reminders_task<br/>cleanup_old_notifications_task<br/>resend_failed_task"]
M["Media<br/>process_media_task<br/>process_pending_media<br/>cleanup_failed_media"]
E["Events<br/>process_event_registration<br/>expire_pending_registrations<br/>process_waitlist_auto_conversion<br/>release_expired_ticket_holds"]
W["Webhooks<br/>outbound dispatch + DLQ retry"]
A["Accommodation<br/>reminders + booking lifecycle"]
B["Backup<br/>scheduled_run"]
R["Reconcile<br/>financial/data reconciliation"]
T["Transport<br/>offer_expiry_sweep<br/>dispatch_recovery<br/>stall_recovery<br/>trip_timeout_recovery<br/>scheduled_route_execution<br/>scheduled_booking_dispatch"]
C["Account Closure<br/>finalize_due_closures"]
end
CA --> N
CA --> M
CA --> E
CA --> W
CA --> A
CA --> B
CA --> R
CA --> T
CA --> C
```

**Diagram sources**
- [celery_app.py:69-336](file://app/celery_app.py#L69-L336)
- [tasks.py (notifications):28-427](file://app/notifications/tasks.py#L28-L427)
- [tasks.py (media):17-394](file://app/media/tasks.py#L17-L394)
- [tasks.py (events):61-596](file://app/events/tasks.py#L61-L596)

**Section sources**
- [celery_app.py:1-341](file://app/celery_app.py#L1-L341)

## Core Components
- Celery application factory: Creates the Celery instance, loads task modules, configures broker/backend, sets timezone, serializers, result backend TTL, time limits, prefetch behavior, and cross-platform worker pool defaults. It also defines Beat schedules and task routes.
- Flask context binding: A custom base Task class ensures each task runs inside a Flask app context lazily, avoiding import cycles and unnecessary startup cost.
- Queue routing: Critical tasks (transport, wallet) go to a dedicated queue; events use default; bulk work (notifications, accommodation, media, backup) uses a bulk queue. Catch-all routes unknown tasks to default.
- Beat schedule: Periodic tasks include webhook processing, expired holds cleanup, accommodation reminders and no-show detection, notification scheduling/resend/cleanup, event backbone relays and webhooks, transport recovery sweeps, scheduled route execution, and backup checks.
- Retry and failure handling: Tasks define max_retries, default_retry_delay, soft/time limits, acks_late, and autoretry/backoff where appropriate. Some tasks implement explicit backoff and continuation queuing to avoid long-running invocations.

Key implementation references:
- Application factory and configuration: [celery_app.py:69-336](file://app/celery_app.py#L69-L336)
- Notification tasks: [tasks.py (notifications):28-427](file://app/notifications/tasks.py#L28-L427)
- Media tasks: [tasks.py (media):17-394](file://app/media/tasks.py#L17-L394)
- Event tasks: [tasks.py (events):61-596](file://app/events/tasks.py#L61-L596)

**Section sources**
- [celery_app.py:69-336](file://app/celery_app.py#L69-L336)
- [tasks.py (notifications):28-427](file://app/notifications/tasks.py#L28-L427)
- [tasks.py (media):17-394](file://app/media/tasks.py#L17-L394)
- [tasks.py (events):61-596](file://app/events/tasks.py#L61-L596)

## Architecture Overview
The background processing architecture separates concerns into queues and workers while sharing a common Celery application. Workers can be scaled per queue or run a shared constrained worker. Beat drives periodic sweeps and maintenance. Tasks interact with the database, storage backends, and external services through domain services and handlers.

```mermaid
graph TB
subgraph "Broker / Backend"
Broker["Redis / Broker"]
Result["Result Backend"]
end
subgraph "Workers"
W1["critical@host<br/>transport/wallet"]
W2["default@host<br/>events"]
W3["bulk@host<br/>notifications/media/backup"]
end
subgraph "Beat Scheduler"
Beat["Celery Beat"]
end
subgraph "Application"
App["Flask App Context"]
end
Beat --> Broker
Broker --> W1
Broker --> W2
Broker --> W3
W1 --> App
W2 --> App
W3 --> App
W1 --> Result
W2 --> Result
W3 --> Result
```

**Diagram sources**
- [celery_app.py:69-336](file://app/celery_app.py#L69-L336)

## Detailed Component Analysis

### Celery Application Configuration and Worker Pooling
- Pool selection: Defaults to threads on Windows and prefork elsewhere; environment variable override supported. Concurrency defaults vary by pool type.
- Timeouts and reliability: Global soft/time limits, acks_late, result expiration, and worker_max_tasks_per_child for child recycling.
- Queue routing: Critical vs default vs bulk queues; catch-all default.
- Flask context: Custom base Task wraps invocation in app context using lazy app retrieval.

```mermaid
flowchart TD
Start(["Worker Startup"]) --> DetectPool["Detect Platform / Env Override"]
DetectPool --> SetConcurrency["Set Concurrency Based on Pool"]
SetConcurrency --> LoadTasks["Load Task Modules"]
LoadTasks --> ConfigureRoutes["Configure task_routes"]
ConfigureRoutes --> ScheduleBeat["Register Beat Schedule"]
ScheduleBeat --> BindContext["Bind Flask Context to Tasks"]
BindContext --> Ready(["Ready to Execute"])
```

**Diagram sources**
- [celery_app.py:37-67](file://app/celery_app.py#L37-L67)
- [celery_app.py:69-336](file://app/celery_app.py#L69-L336)

**Section sources**
- [celery_app.py:37-67](file://app/celery_app.py#L37-L67)
- [celery_app.py:69-336](file://app/celery_app.py#L69-L336)

### Notification Delivery Tasks
- Single delivery: Loads notification record, guards against already delivered/cancelled/scheduled states, increments attempts, delegates to service, handles failures with retries and backoff, updates status, and logs outcomes.
- Bulk fan-out: Queues individual send tasks and aggregates results.
- Scheduling and cleanup: Dispatches due notifications in bounded batches, commits last_attempt_at to prevent starvation, and continues with small follow-up tasks. Cleanup soft-deletes old read notifications and deletes old logs. Resend failed with exponential backoff.

```mermaid
sequenceDiagram
participant Beat as "Celery Beat"
participant Sched as "schedule_reminders_task"
participant DB as "Database"
participant Send as "send_notification_task"
participant Service as "NotificationService"
Beat->>Sched : Run every 60s
Sched->>DB : Query pending due notifications
DB-->>Sched : Batch of rows
loop For each row
Sched->>Send : apply_async(expires=55)
Send->>DB : Get notification
Send->>Service : send(...)
Service-->>Send : result/status
Send->>DB : Update status/attempts
end
Sched->>DB : Commit last_attempt_at
```

**Diagram sources**
- [tasks.py (notifications):177-279](file://app/notifications/tasks.py#L177-L279)
- [tasks.py (notifications):28-115](file://app/notifications/tasks.py#L28-L115)

**Section sources**
- [tasks.py (notifications):28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py (notifications):177-279](file://app/notifications/tasks.py#L177-L279)
- [tasks.py (notifications):282-379](file://app/notifications/tasks.py#L282-L379)

### Media Processing Tasks
- Processing pipeline: Fetches media, determines strategy by type (photo/video/document), extracts metadata, generates variants, updates URLs and dimensions, and audits completion.
- Retry policy: Exponential backoff with jitter, max retries, and classification of retryable errors. Marks permanent failures after threshold.
- Self-healing: Scheduled sweep re-queues stuck pending or processing items older than thresholds, increments attempts, and reports counts.
- Cleanup: Marks old failed items for admin review and prevents duplicate alerts.

```mermaid
flowchart TD
Entry(["process_media_task(media_id)"]) --> Load["Load Media Record"]
Load --> CheckStatus{"Already ready?"}
CheckStatus --> |Yes| Skip["Return ready"]
CheckStatus --> |No| Attempts{"Attempts < max?"}
Attempts --> |No| Fail["Mark failed + return"]
Attempts --> |Yes| Strategy{"Type"}
Strategy --> |Photo| PhotoProc["Fetch raw + ImageProcessor"]
Strategy --> |Video URL| VideoProc["Build embed/thumbnail/watch"]
Strategy --> |Document| DocProc["DocumentProcessor"]
PhotoProc --> Update["Update URLs/dimensions"]
VideoProc --> Update
DocProc --> Update
Update --> Audit["Audit completion"]
Audit --> Done(["Return ready"])
```

**Diagram sources**
- [tasks.py (media):17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py (media):132-207](file://app/media/tasks.py#L132-L207)
- [tasks.py (media):262-350](file://app/media/tasks.py#L262-L350)

**Section sources**
- [tasks.py (media):17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py (media):132-207](file://app/media/tasks.py#L132-L207)
- [tasks.py (media):262-350](file://app/media/tasks.py#L262-L350)
- [tasks.py (media):353-394](file://app/media/tasks.py#L353-L394)

### Events Module Tasks
- Registration confirmation: Idempotent QR generation and email sending; locks rows, skips pending payment, retries with backoff, and logs outcomes.
- Reaper: Expires pending registrations after a cutoff, releases capacity, emits signals, and triggers waitlist auto-conversion. Uses batched pagination with continuations.
- Waitlist conversion: Converts eligible waitlisted entries to confirmed registrations using optimistic registration, marking conversions and committing in batches.
- Capacity release: Explicitly releases seats for expired registrations.
- Ticket hold release: Releases expired holds in ordered pages with continuations.

```mermaid
sequenceDiagram
participant Beat as "Celery Beat"
participant Reaper as "expire_pending_registrations"
participant DB as "Database"
participant Signal as "Signal Bus"
participant WL as "process_waitlist_auto_conversion"
Beat->>Reaper : Run periodically
Reaper->>DB : Lock+query pending payments past cutoff
DB-->>Reaper : Batch of registrations
loop For each
Reaper->>DB : Mark expired + notes
end
Reaper->>Signal : Emit capacity released
Reaper->>WL : Trigger conversion per event/ticket_type
WL->>DB : Convert waitlist entries
DB-->>WL : Success/failure
Reaper->>DB : Commit
```

**Diagram sources**
- [tasks.py (events):233-359](file://app/events/tasks.py#L233-L359)
- [tasks.py (events):361-473](file://app/events/tasks.py#L361-L473)

**Section sources**
- [tasks.py (events):61-231](file://app/events/tasks.py#L61-L231)
- [tasks.py (events):233-359](file://app/events/tasks.py#L233-L359)
- [tasks.py (events):361-473](file://app/events/tasks.py#L361-L473)
- [tasks.py (events):476-521](file://app/events/tasks.py#L476-L521)
- [tasks.py (events):523-596](file://app/events/tasks.py#L523-L596)

### Webhook Processing and Dead Letter Management
- Outbound dispatch: Periodic task pushes queued partner webhooks to HTTPS endpoints.
- Dead letter retry: Periodic task requeues transport-level dead letter rows for retry.
- Health snapshot: Periodic task records queue depth, DLQ size, and provider health metrics.

Operational notes:
- Keep consumer loops decoupled from publication to avoid blocking user-facing latency.
- Use dedicated processes for long-poll consumption when needed.

**Section sources**
- [celery_app.py:138-164](file://app/celery_app.py#L138-L164)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)

### Accommodation Reminders and Booking Lifecycle
- Reminder dispatch: Sends pre-arrival requests and registration reminders on schedule.
- No-show detection: Identifies no-shows based on arrival windows.
- Unapproved booking expiry: Expires bookings that were not approved within time limits.

These tasks are registered in Beat and routed to the bulk queue.

**Section sources**
- [celery_app.py:109-124](file://app/celery_app.py#L109-L124)
- [accommodation_reminders.py](file://app/tasks/accommodation_reminders.py)

### Backup Operations
- Scheduled run: Hourly due-check; actual dump respects configured frequency.
- Disaster recovery: Backups and restore utilities are available for DR drills.

**Section sources**
- [celery_app.py:184-188](file://app/celery_app.py#L184-L188)
- [backup_tasks.py](file://app/tasks/backup_tasks.py)

### Reconciliation Jobs
- Financial and data reconciliation: Ensures consistency between wallets, payments, and event inventory. These jobs should be idempotent and safe to rerun.

**Section sources**
- [reconcile.py](file://app/tasks/reconcile.py)

### Transport Recovery and Maintenance
- Offer expiry sweep: Redis SCAN page-by-page to clean transient offers without blocking.
- Dispatch recovery: Recovers stalled or lost dispatch state.
- Stall and trip timeout recovery: Cancels trips exceeding intelligent timeouts via canonical release path.
- Scheduled route execution: Resolves due scheduled routes into canonical dispatch chain.
- Scheduled booking dispatch: Confirms cash rides and releases them into matching within lead window; matcher gate ensures idempotency.
- Permission purge: Daily revocation of expired transport permissions.

**Section sources**
- [celery_app.py:190-232](file://app/celery_app.py#L190-L232)
- [transport_recovery.py](file://app/tasks/transport_recovery.py)
- [transport_permission_purge.py](file://app/tasks/transport_permission_purge.py)

### Account Closure Finalization
- Hourly job finalizes closures that are due, ensuring consistent state transitions.

**Section sources**
- [celery_app.py:172-176](file://app/celery_app.py#L172-L176)
- [account_closure.py](file://app/tasks/account_closure.py)

## Dependency Analysis
- Task module imports: All task modules are included in the Celery application factory, ensuring they are discoverable by name.
- Queue routing dependencies:
  - transport.* and wallet.* -> critical queue
  - events.* -> default queue
  - notifications.*, accommodation.*, media.*, backup.* -> bulk queue
  - catch-all -> default queue
- Shared infrastructure:
  - Database session via SQLAlchemy
  - Redis for broker, result backend, and optional idempotency keys
  - Storage backends for media
  - External providers (email, SMS, partners) via channel handlers and integrations

```mermaid
graph LR
CA["celery_app.py"] --> NMod["notifications.tasks"]
CA --> MMod["media.tasks"]
CA --> EMod["events.tasks"]
CA --> WMod["tasks.webhook_processor"]
CA --> AMod["tasks.accommodation_reminders"]
CA --> BMod["tasks.backup_tasks"]
CA --> RMod["tasks.reconcile"]
CA --> TRMod["tasks.transport_recovery"]
CA --> TPMod["tasks.transport_permission_purge"]
CA --> ACMod["tasks.account_closure"]
NMod --> DB["SQLAlchemy"]
MMod --> Store["Storage Backend"]
EMod --> DB
WMod --> Ext["Partner Endpoints"]
AMod --> DB
BMod --> DB
RMod --> DB
TRMod --> DB
TPMod --> DB
ACMod --> DB
```

**Diagram sources**
- [celery_app.py:76-94](file://app/celery_app.py#L76-L94)
- [celery_app.py:280-299](file://app/celery_app.py#L280-L299)

**Section sources**
- [celery_app.py:76-94](file://app/celery_app.py#L76-L94)
- [celery_app.py:280-299](file://app/celery_app.py#L280-L299)

## Performance Considerations
- Worker pools and concurrency:
  - Windows defaults to threads for I/O-bound tasks; Linux/macOS defaults to prefork.
  - Environment variables allow overriding pool and concurrency without code changes.
  - Prefetch multiplier set to 1 to reduce reservation capture on constrained hosts.
- Timeouts and limits:
  - Global soft and hard time limits protect long-running tasks.
  - Per-task soft/time limits for events tasks ensure timely cancellation.
- Batch processing and continuations:
  - Notification scheduling, cleanup, events reaper, and ticket hold release use bounded batches with continuation queuing to avoid long invocations.
- Redis SCAN paging:
  - Transport offer expiry sweep uses SCAN page-by-page to avoid server-blocking KEYS scans.
- Child recycling:
  - worker_max_tasks_per_child recycles prefork children regularly to mitigate memory growth.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Stuck or failed tasks:
  - Inspect task logs for retry counts, error codes, and stack traces.
  - For notifications, check last_attempt_at and status fields to identify starvation or repeated failures.
  - For media, verify storage key presence, file availability, and retry thresholds; use the self-healing sweep to recover stuck items.
  - For events, confirm row locks and payment status; re-run reaper and capacity release tasks if necessary.
- Dead letter queue:
  - Use the periodic dead letter retry task to requeue transport-level failures.
  - Monitor health snapshot metrics for queue depth and provider health.
- Worker management:
  - Scale workers per queue (critical, default, bulk) on larger hosts.
  - On constrained hosts, run a single worker subscribed to all queues with concurrency=1 and prefetch=1.
- Debugging techniques:
  - Enable task_track_started and acks_late to observe execution and ensure at-least-once semantics.
  - Use result_expires to keep result backend lean.
  - Validate environment variables for broker/backend URLs and pool/concurrency overrides.

**Section sources**
- [tasks.py (notifications):28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py (media):17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py (events):233-359](file://app/events/tasks.py#L233-L359)
- [celery_app.py:247-271](file://app/celery_app.py#L247-L271)

## Conclusion
The Pamoja background processing system leverages Celery with careful attention to cross-platform worker pooling, queue-based routing, bounded batch processing, and robust retry and failure handling. Scheduled jobs via Beat maintain system health, enforce business rules, and drive asynchronous workflows across notifications, media, events, webhooks, accommodation, backups, reconciliation, and transport. Operational best practices include scaling workers per queue, monitoring queue depths and DLQ sizes, enforcing idempotency, and using self-healing sweeps to recover from transient failures. With these patterns, the platform achieves resilient, high-volume background processing aligned with its event-driven architecture.

[No sources needed since this section summarizes without analyzing specific files]