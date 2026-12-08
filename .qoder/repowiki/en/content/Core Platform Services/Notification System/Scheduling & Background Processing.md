# Scheduling & Background Processing

<cite>
**Referenced Files in This Document**
- [celery_app.py](file://app/celery_app.py)
- [tasks.py](file://app/notifications/tasks.py)
- [models.py](file://app/notifications/models.py)
- [services.py](file://app/notifications/services.py)
- [delivery.py](file://app/notifications/delivery.py)
- [preferences.py](file://app/notifications/preferences.py)
- [utils.py](file://app/notifications/utils.py)
- [accommodation_reminders.py](file://app/tasks/accommodation_reminders.py)
- [events/__init__.py](file://app/noti fications/events/__init__.py)
- [test_scheduled_notification_delivery.py](file://tests/noti fications/test_scheduled_notification_delivery.py)
- [test_celery_small_batch_contracts.py](file://tests/test_celery_small_batch_contracts.py)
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
This document explains the notification scheduling and background processing system. It covers delayed delivery, recurring reminders, conditional delivery based on user preferences and business rules, Celery integration for asynchronous delivery, task queue routing, priority handling, failure recovery, bulk scheduling, worker scaling, and monitoring. The design separates scheduling from delivery: scheduled rows are created with a future time, a Beat-driven scheduler dispatches due rows into small bounded batches, and workers deliver through channel handlers while tracking per-channel delivery state.

## Project Structure
The notification subsystem lives under `app/notifications`, with Celery configuration at `app/celery_app.py` and domain-specific scheduled tasks under `app/tasks`. Key responsibilities:

- Celery application factory: broker/backend wiring, pool selection, beat schedule, queue routing, and Flask context binding.
- Notification models: unified notification record, per-channel delivery records, templates, preferences, logs, and aggregators.
- Notification service: delivery-zone policy, handler registry, template rendering, fallback channels, and preference enforcement.
- Celery tasks: single delivery, bulk fan-out, reminder scheduling, cleanup, failed-resend, and test email delivery.
- Delivery helpers: context-free functions used by tasks to avoid cross-thread ORM session issues.
- Preferences service: per-user, per-type, per-channel opt-in/opt-out control.
- Accommodation reminder tasks: recurring reminders around check-in deadlines and no-show detection.
- Platform event backbone: outbox-based durable events that feed consumers including notification policy evaluation.

```mermaid
graph TB
subgraph "Scheduling"
BEAT["Celery Beat"]
SCHEDULER["schedule_reminders_task"]
end
subgraph "Queues"
QUEUE_BULK["bulk queue"]
QUEUE_DEFAULT["default queue"]
QUEUE_CRITICAL["critical queue"]
end
subgraph "Workers"
DELIVERY["send_notification_task"]
BULK["send_bulk_task"]
CLEANUP["cleanup_old_notifications_task"]
RESEND["resend_failed_task"]
end
subgraph "Domain"
SERVICE["NotificationService.send"]
HANDLERS["Channel Handlers"]
MODELS["Notification + NotificationDelivery"]
PREFS["PreferenceService"]
end
BEAT --> SCHEDULER
SCHEDULER --> QUEUE_BULK
QUEUE_BULK --> DELIVERY
QUEUE_BULK --> BULK
QUEUE_BULK --> CLEANUP
QUEUE_BULK --> RESEND
DELIVERY --> SERVICE
BULK --> DELIVERY
SERVICE --> PREFS
SERVICE --> HANDLERS
SERVICE --> MODELS
```

**Diagram sources**
- [celery_app.py:99-233](file://app/celery_app.py#L99-L233)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)

**Section sources**
- [celery_app.py:31-341](file://app/celery_app.py#L31-L341)
- [tasks.py:1-427](file://app/notifications/tasks.py#L1-L427)
- [models.py:1-627](file://app/notifications/models.py#L1-L627)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [preferences.py:1-154](file://app/notifications/preferences.py#L1-L154)
- [delivery.py:1-37](file://app/notifications/delivery.py#L1-L37)
- [utils.py:1-14](file://app/notifications/utils.py#L1-L14)
- [accommodation_reminders.py:1-653](file://app/tasks/accommodation_reminders.py#L1-L653)
- [events/__init__.py:1-159](file://app/noti fications/events/__init__.py#L1-L159)

## Core Components
- Celery app factory configures broker/backend, periodic schedules, queue routing, and worker defaults. It binds every task to a Flask app context lazily so tasks can access DB and services without constructing the app eagerly.
- Notification model stores one logical message with scheduling metadata (`scheduled_for`, `attempts`, `last_attempt_at`) and status transitions. Per-channel delivery is tracked separately via `NotificationDelivery`.
- Notification service centralizes delivery-zone policy, handler resolution, preference checks, fallback channels, and in-place updates for scheduled rows.
- Celery tasks implement:
  - Single delivery with retry/backoff and idempotent status checks.
  - Bulk fan-out queuing.
  - Scheduled reminder sweep with bounded pages and continuation chaining.
  - Cleanup of old read notifications and logs.
  - Resend of failed notifications.
- Preferences service enforces per-user, per-type, per-channel opt-in behavior.
- Accommodation reminder tasks demonstrate recurring schedules with cursor pagination and deduplication.

**Section sources**
- [celery_app.py:69-341](file://app/celery_app.py#L69-L341)
- [models.py:202-535](file://app/notifications/models.py#L202-L535)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [tasks.py:28-427](file://app/notifications/tasks.py#L28-L427)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [accommodation_reminders.py:31-653](file://app/tasks/accommodation_reminders.py#L31-L653)

## Architecture Overview
The system uses a transactional outbox pattern for durable event emission, then relays events into Redis Streams where decoupled consumers evaluate policies and trigger notifications. For direct scheduling, Beat periodically dispatches due notifications into bounded batches; workers deliver them asynchronously with retries and per-channel tracking.

```mermaid
sequenceDiagram
participant Domain as "Domain Service"
participant Outbox as "OutboxEvent"
participant Relay as "OutboxRelay (Beat)"
participant Bus as "Redis Streams"
participant Consumer as "NotificationConsumer"
participant Policy as "PolicyEngine"
participant Service as "NotificationService"
participant Handler as "Channel Handler"
participant DB as "Notification + Delivery"
Domain->>Outbox : "emit_event(...)"
Note over Outbox : "Same DB transaction as business change"
Relay->>Bus : "relay_outbox()"
Bus-->>Consumer : "poll stream"
Consumer->>Policy : "evaluate audience/policy"
Policy-->>Consumer : "deliver or suppress"
Consumer->>Service : "send(user_id, type, title, body, channels, ...)"
Service->>DB : "create/update Notification"
Service->>Handler : "deliver(notification, recipient)"
Handler-->>Service : "success/failure"
Service->>DB : "update NotificationDelivery status"
```

**Diagram sources**
- [events/__init__.py:14-47](file://app/noti fications/events/__init__.py#L14-L47)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [models.py:414-535](file://app/notifications/models.py#L414-L535)

## Detailed Component Analysis

### Celery Integration and Worker Configuration
- Broker/backend and timezone settings are configured centrally.
- Pool selection defaults to `threads` on Windows and `prefork` elsewhere, with environment overrides.
- Concurrency defaults depend on pool; `worker_prefetch_multiplier=1` limits reservation backlogs.
- Task time limits, soft time limits, result expiry, and child recycling are set for production safety.
- Queue routing assigns critical work to `critical`, events to `default`, and notifications/accommodation/media/backup to `bulk`. A catch-all routes unknown modules to `default`.
- Beat schedule includes notification sweeps: schedule reminders, resend failed, cleanup old, plus platform event backbone tasks. Each numeric interval sets an `expires` option smaller than its interval to prevent stale queued ticks.

```mermaid
flowchart TD
Start(["Worker startup"]) --> Pool["Select pool<br/>threads (Windows) / prefork (Linux/macOS)"]
Pool --> Concurrency["Set concurrency<br/>env override supported"]
Concurrency --> Routes["Apply task_routes<br/>critical/default/bulk"]
Routes --> Limits["Set time limits,<br/>prefetch multiplier, child recycle"]
Limits --> Beat["Register beat_schedule<br/>with expires < interval"]
Beat --> Ready(["Ready to consume queues"])
```

**Diagram sources**
- [celery_app.py:37-67](file://app/celery_app.py#L37-L67)
- [celery_app.py:99-233](file://app/celery_app.py#L99-L233)
- [celery_app.py:247-299](file://app/celery_app.py#L247-L299)

**Section sources**
- [celery_app.py:31-341](file://app/celery_app.py#L31-L341)
- [test_celery_small_batch_contracts.py:13-35](file://tests/test_celery_small_batch_contracts.py#L13-L35)

### One-Time Delayed Delivery
- A caller creates a `Notification` row with `scheduled_for` in the future.
- The scheduled reminder task selects due rows, dispatches each into a delivery task with a short expiration, and updates `last_attempt_at` to avoid starvation.
- The delivery task checks status, defers if still early, increments attempts, and calls the service to deliver. On failure, it retries with exponential backoff and marks failures when appropriate.

```mermaid
flowchart TD
Create(["Create Notification<br/>scheduled_for > now"]) --> BeatTick["Beat tick runs schedule_reminders_task"]
BeatTick --> Select["Query PENDING rows<br/>scheduled_for <= now<br/>and last_attempt_at cutoff"]
Select --> Dispatch["apply_async(send_notification_task)<br/>expires=55s"]
Dispatch --> Update["Update last_attempt_at"]
Update --> Worker["Worker executes send_notification_task"]
Worker --> Check{"status == DELIVERED/CANCELLED?"}
Check --> |Yes| Skip["Skip"]
Check --> |No| Defer{"scheduled_for > now?"}
Defer --> |Yes| Retry["Retry after delay"]
Defer --> |No| Deliver["NotificationService.send(...)"]
Deliver --> Result{"Success?"}
Result --> |Yes| MarkDelivered["Mark delivered"]
Result --> |No| Backoff["Retry with backoff"]
```

**Diagram sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [services.py:358-532](file://app/notifications/services.py#L358-L532)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)

**Section sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [services.py:358-532](file://app/notifications/services.py#L358-L532)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)

### Recurring Schedules and Conditional Delivery
- Recurring reminders are implemented as Beat-scheduled tasks that page through candidates using stable cursors and deduplicate via keys stored in notification context.
- Example: accommodation registration reminders at 72h, 48h, 24h before check-in, plus post-booking nudges. Each category has its own cursor and dedupe key.
- Conditional delivery is enforced by:
  - User preferences via `PreferenceService.is_allowed`.
  - Delivery-zone policy that keeps `in_app` always for internal users and adds external channels only when opted in or forced.
  - Module attribution ensuring correct dashboard filtering and links.

```mermaid
flowchart TD
Schedule["Beat schedule: accommodation reminders"] --> Page["Page bookings by check-in window"]
Page --> Dedupe["Check dedupe key in context"]
Dedupe --> Send["NotificationService.send(...)<br/>channels=['in_app','email']"]
Send --> Pref["PreferenceService.is_allowed"]
Pref --> Zone["_resolve_delivery_zone"]
Zone --> Deliver["Handlers deliver per channel"]
Deliver --> Next["Queue continuation with next cursor"]
```

**Diagram sources**
- [accommodation_reminders.py:31-199](file://app/tasks/accommodation_reminders.py#L31-L199)
- [services.py:204-279](file://app/notifications/services.py#L204-L279)
- [preferences.py:58-78](file://app/notifications/preferences.py#L58-L78)

**Section sources**
- [accommodation_reminders.py:31-653](file://app/tasks/accommodation_reminders.py#L31-L653)
- [services.py:204-279](file://app/notifications/services.py#L204-L279)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)

### Task Queue Management and Priority Handling
- Queues:
  - `critical`: transport and wallet tasks.
  - `default`: events backbone periodic sweeps.
  - `bulk`: notifications, accommodation, media, backup.
- Priority:
  - Tasks use standard Celery semantics; the codebase does not define custom priority fields beyond a `priority` string on `Notification`.
  - Routing provides coarse-grained isolation; dedicated workers can be started per queue for hard isolation on larger hosts.
- Expiry and backpressure:
  - Every numeric beat interval sets `expires` less than the interval to drop stale queued invocations.
  - `worker_prefetch_multiplier=1` reduces reservation capture.

**Section sources**
- [celery_app.py:247-299](file://app/celery_app.py#L247-L299)
- [celery_app.py:235-246](file://app/celery_app.py#L235-L246)
- [test_celery_small_batch_contracts.py:13-35](file://tests/test_celery_small_batch_contracts.py#L13-L35)

### Failure Recovery and Retry Mechanisms
- Delivery task retries with exponential backoff using `calculate_backoff`.
- Failed deliveries update `Notification.status` and `error_message`; per-channel outcomes are recorded in `NotificationDelivery`.
- Beat tasks:
  - `resend_failed` requeues failed notifications up to a limit.
  - `schedule_reminders` uses `last_attempt_at` cutoff to avoid starving later rows.
  - `cleanup_old` archives soft-deleted read notifications and deletes old logs.

```mermaid
flowchart TD
Fail["Delivery fails"] --> Log["Log error + mark failed"]
Log --> Retry["Retry with backoff"]
Retry --> Max{"Max retries exceeded?"}
Max --> |No| Requeue["Requeue task"]
Max --> |Yes| DeadLetter["Dead-letter tracking<br/>Notification.dead_letter"]
DeadLetter --> Monitor["Resend failed task scans"]
```

**Diagram sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:363-378](file://app/notifications/tasks.py#L363-L378)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [models.py:414-535](file://app/notifications/models.py#L414-L535)

**Section sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:363-378](file://app/notifications/tasks.py#L363-L378)
- [utils.py:7-13](file://app/notifications/utils.py#L7-L13)
- [models.py:202-535](file://app/notifications/models.py#L202-L535)

### Practical Examples

#### Scheduling a One-Time Reminder
- Create a `Notification` with `scheduled_for` in the future.
- The Beat-driven `schedule_reminders_task` will pick it up when due and dispatch `send_notification_task`.
- The delivery task defers if still early, otherwise delivers via `NotificationService.send`.

**Section sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [services.py:358-532](file://app/notifications/services.py#L358-L532)

#### Setting Up Recurring Reminders
- Use a Beat-scheduled task like `accommodation.send_registration_reminders` with batch size and cursor parameters.
- Each iteration pages through candidates, deduplicates via context keys, sends notifications, and queues the next page.

**Section sources**
- [accommodation_reminders.py:31-199](file://app/tasks/accommodation_reminders.py#L31-L199)

#### Monitoring Task Execution
- Inspect `Notification.status`, `attempts`, `last_error`, and `NotificationDelivery` per-channel statuses.
- Use `notifications.resend_failed` to reattempt failures and `notifications.cleanup_old` to archive/read history.
- Verify Beat schedule health and queue depths via platform monitoring tools.

**Section sources**
- [models.py:202-535](file://app/notifications/models.py#L202-L535)
- [tasks.py:363-378](file://app/notifications/tasks.py#L363-L378)

## Dependency Analysis
- Celery app imports task modules and registers them in `include`.
- Notification tasks depend on Flask app context, SQLAlchemy session, and `NotificationService`.
- `NotificationService` depends on channel handlers, preference service, and models.
- Accommodation reminder tasks depend on booking models and state machine utilities.

```mermaid
graph LR
CELERY["celery_app.py"] --> TASKS["notifications/tasks.py"]
TASKS --> SERVICE["notifications/services.py"]
SERVICE --> MODELS["notifications/models.py"]
SERVICE --> PREFS["notifications/preferences.py"]
SERVICE --> HANDLERS["channel_handlers"]
ACC_REM["tasks/accommodation_reminders.py"] --> SERVICE
ACC_REM --> MODELS
```

**Diagram sources**
- [celery_app.py:76-94](file://app/celery_app.py#L76-L94)
- [tasks.py:1-22](file://app/notifications/tasks.py#L1-L22)
- [services.py:1-33](file://app/notifications/services.py#L1-L33)
- [accommodation_reminders.py:1-28](file://app/tasks/accommodation_reminders.py#L1-L28)

**Section sources**
- [celery_app.py:76-94](file://app/celery_app.py#L76-L94)
- [tasks.py:1-22](file://app/notifications/tasks.py#L1-L22)
- [services.py:1-33](file://app/notifications/services.py#L1-L33)
- [accommodation_reminders.py:1-28](file://app/tasks/accommodation_reminders.py#L1-L28)

## Performance Considerations
- Batch sizing:
  - `schedule_reminders_task` caps batch size and chains continuation tasks to avoid long-running invocations.
  - Accommodation reminder tasks cap batch sizes and advance cursors to ensure progress.
- Worker scaling:
  - Dedicated workers per queue provide hard isolation on larger hosts; constrained hosts share queues with concurrency=1 and prefetch=1.
  - Environment variables allow overriding pool and concurrency without code changes.
- Timeouts and retries:
  - Global task time limits and soft time limits protect workers.
  - Exponential backoff prevents thundering herds on transient failures.
- Storage hygiene:
  - `cleanup_old_notifications_task` archives read notifications and deletes old logs in bounded batches.
- Monitoring:
  - Track `Notification.attempts`, `last_attempt_at`, and `NotificationDelivery` metrics to detect stuck or failing deliveries.

**Section sources**
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [accommodation_reminders.py:31-199](file://app/tasks/accommodation_reminders.py#L31-L199)
- [celery_app.py:247-299](file://app/celery_app.py#L247-L299)
- [tasks.py:282-360](file://app/notifications/tasks.py#L282-L360)

## Troubleshooting Guide
- Notifications not sent:
  - Verify `Notification.status` is `PENDING` and `scheduled_for <= now`.
  - Check `last_attempt_at` cutoff logic in the scheduler; rows recently attempted are skipped until their broker message expires.
  - Ensure `PreferenceService.is_allowed` returns True for the requested channels.
- Duplicate inbox entries:
  - When delivering a scheduled row, pass `existing_notification` so the service updates the original row instead of creating a duplicate.
- Stuck workers:
  - Confirm `worker_prefetch_multiplier=1` and `worker_max_tasks_per_child` recycling are active.
  - Validate that beat intervals have `expires` set below their interval.
- Failed deliveries:
  - Inspect `Notification.error_message` and `NotificationDelivery.error` for provider-side codes.
  - Use `notifications.resend_failed` to reattempt within limits.

**Section sources**
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [services.py:358-532](file://app/notifications/services.py#L358-L532)
- [preferences.py:58-78](file://app/notifications/preferences.py#L58-L78)
- [test_scheduled_notification_delivery.py:30-86](file://tests/noti fications/test_scheduled_notification_delivery.py#L30-L86)

## Conclusion
The notification scheduling system combines durable event emission, Beat-driven scheduling, bounded batch processing, and robust retry mechanisms. It supports one-time delays, recurring reminders, and conditional delivery governed by user preferences and delivery-zone policy. Queue routing and worker configuration provide scalable execution paths, while per-channel delivery tracking and cleanup tasks ensure observability and operational hygiene.