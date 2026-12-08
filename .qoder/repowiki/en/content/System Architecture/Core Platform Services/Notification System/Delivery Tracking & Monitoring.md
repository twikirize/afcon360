# Delivery Tracking & Monitoring

<cite>
**Referenced Files in This Document**
- [delivery.py](file://app/notifications/delivery.py)
- [dispatch.py](file://app/notifications/dispatch.py)
- [models.py](file://app/notifications/models.py)
- [routes.py](file://app/notifications/routes.py)
- [services.py](file://app/notifications/services.py)
- [tasks.py](file://app/notifications/tasks.py)
- [listeners.py](file://app/notifications/listeners.py)
- [utils.py](file://app/notifications/utils.py)
- [preferences.py](file://app/notifications/preferences.py)
- [celery_app.py](file://app/celery_app.py)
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
9. [Compliance, Audit, and Reporting](#compliance-audit-and-reporting)
10. [Conclusion](#conclusion)

## Introduction
This document explains how AFCON360 tracks notification delivery, monitors outcomes, retries failures, and provides operational visibility for high-throughput scenarios. It covers:
- Delivery status tracking across channels
- Retry mechanisms and backoff
- Failure handling and dead-letter inspection
- Monitoring endpoints and logging strategies
- Practical queries for debugging failed notifications
- Rate limiting, queue management, and performance monitoring
- Compliance logging, audit trails, and reporting capabilities

## Project Structure
The notification subsystem is organized around a small set of focused modules:
- Models define the canonical notification lifecycle, per-channel delivery state, templates, preferences, logs, and aggregator configuration.
- Services implement delivery policy, channel routing, retry helpers, and administrative operations.
- Tasks provide Celery-based asynchronous delivery, scheduling, cleanup, and resend workflows.
- Dispatch selects between Celery workers, background threads, or inline execution during tests.
- Listeners connect domain signals to notification creation.
- Routes expose REST endpoints for inbox, preferences, admin settings, dead-letter inspection, and broadcast.
- Utilities provide exponential backoff and idempotency helpers.
- Preferences service enforces user opt-in/opt-out behavior.

```mermaid
graph TB
subgraph "Request Path"
L["Listeners"] --> D["Dispatch"]
D --> T["Celery Tasks"]
D --> S["NotificationService"]
end
subgraph "Delivery"
S --> H["Channel Handlers"]
H --> M["Models<br/>Notification / NotificationDelivery / NotificationLog"]
end
subgraph "Operations"
R["Routes"] --> S
R --> M
R --> T
end
subgraph "Scheduling"
C["Celery App Queues"] --> T
end
```

**Diagram sources**
- [listeners.py:21-330](file://app/notifications/listeners.py#L21-L330)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [models.py:202-535](file://app/notifications/models.py#L202-L535)
- [routes.py:42-800](file://app/notifications/routes.py#L42-L800)
- [celery_app.py:274-295](file://app/celery_app.py#L274-L295)

**Section sources**
- [delivery.py:1-37](file://app/notifications/delivery.py#L1-L37)
- [dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [models.py:1-627](file://app/notifications/models.py#L1-L627)
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [tasks.py:1-427](file://app/notifications/tasks.py#L1-L427)
- [listeners.py:1-330](file://app/notifications/listeners.py#L1-L330)
- [utils.py:1-14](file://app/notifications/utils.py#L1-L14)
- [preferences.py:1-154](file://app/notifications/preferences.py#L1-L154)
- [celery_app.py:274-295](file://app/celery_app.py#L274-L295)

## Core Components
- Notification model: central record with lifecycle status, timestamps, attempts, error fields, and module/type/channel metadata.
- NotificationDelivery model: per-channel delivery state including provider details, retry counters, next retry time, and correlation identifiers.
- NotificationLog: append-only per-attempt audit trail capturing safe diagnostic fields.
- NotificationService: unified send pipeline, delivery-zone policy, handler dispatch, fallback logic, and resend workflow.
- Celery tasks: single-notification delivery, bulk dispatch, scheduled reminders, cleanup, resend, and email test task.
- Dispatch: runtime capability detection (Celery worker availability), background-thread fallback, and test-mode inline execution.
- Listeners: signal-to-notification wiring for account, KYC, wallet, property, booking, event, transport, and messaging events.
- Routes: inbox, unread counts, read/unread toggles, preferences, internal messages, admin communication settings, dead-letter inspection, resend, and broadcast.
- Utilities: exponential backoff calculation and idempotency key generation.
- Preferences: per-user, per-type, per-channel enable/disable enforcement.

**Section sources**
- [models.py:192-535](file://app/notifications/models.py#L192-L535)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [listeners.py:21-330](file://app/notifications/listeners.py#L21-L330)
- [routes.py:42-800](file://app/notifications/routes.py#L42-L800)
- [utils.py:1-14](file://app/notifications/utils.py#L1-L14)
- [preferences.py:1-154](file://app/notifications/preferences.py#L1-L154)

## Architecture Overview
The system uses a hybrid delivery strategy that adapts to runtime conditions:
- Domain events emit signals handled by listeners.
- Listeners call NotificationService or dispatch_notification.
- Dispatch chooses Celery enqueue when a worker is available; otherwise it runs delivery in a background thread with its own app context and DB session.
- Celery tasks load the Flask app context, fetch the notification row, and invoke NotificationService.send.
- NotificationService applies delivery-zone policy, resolves handlers, delivers via chosen channels, records logs, and updates statuses.
- Admin routes expose dead-letter inspection and resend operations.

```mermaid
sequenceDiagram
participant Domain as "Domain Event"
participant Listener as "Listener"
participant Dispatch as "Dispatch"
participant Celery as "Celery Worker"
participant Task as "send_notification_task"
participant Service as "NotificationService"
participant Handler as "Channel Handler"
participant DB as "Database"
Domain->>Listener : Signal emitted
Listener->>Dispatch : dispatch_notification(deliver, celery_task, kwargs)
alt Celery worker available
Dispatch->>Celery : enqueue task
Celery->>Task : execute
Task->>DB : fetch Notification
Task->>Service : send(existing_notification=...)
Service->>Handler : deliver(notification, recipient)
Handler-->>Service : result {success, error_code, response_code}
Service->>DB : log delivery + update status
Service-->>Task : Notification
Task-->>Celery : completion
else No worker
Dispatch->>Service : deliver inline in background thread
Service->>Handler : deliver(notification, recipient)
Handler-->>Service : result
Service->>DB : log delivery + update status
end
```

**Diagram sources**
- [listeners.py:67-108](file://app/notifications/listeners.py#L67-L108)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [models.py:202-535](file://app/notifications/models.py#L202-L535)

## Detailed Component Analysis

### Delivery Status Tracking
- NotificationStatus captures logical message lifecycle: pending, sent, delivered, failed, read, cancelled.
- DeliveryStatus captures per-channel fate: queued, sending, accepted, delivered, bounced, failed, suppressed, read.
- NotificationDelivery stores per-channel outcome, provider identity, provider message ID, attempt count, max attempts, next retry timestamp, response code, error text, and correlation ID.
- NotificationLog provides an append-only per-attempt record with safe diagnostics.

```mermaid
classDiagram
class Notification {
+id
+user_id
+type
+module
+channel
+status
+attempts
+last_error
+external_id
+scheduled_for
+sent_at
+delivered_at
+mark_sent()
+mark_delivered()
+mark_failed(error)
+increment_attempts()
}
class NotificationDelivery {
+notification_id
+channel
+status
+provider
+provider_message_id
+recipient
+attempts
+max_attempts
+next_retry_at
+response_code
+error
+queued_at
+sent_at
+delivered_at
+read_at
+correlation_id
+mark_accepted(...)
+mark_delivered()
+mark_failed(error, response_code)
+mark_suppressed(reason)
}
class NotificationLog {
+notification_id
+channel
+status
+response_code
+response_body
+attempted_at
}
Notification "1" o-- "*" NotificationDelivery : "per-channel outcomes"
Notification "1" o-- "*" NotificationLog : "append-only audit trail"
```

**Diagram sources**
- [models.py:192-535](file://app/notifications/models.py#L192-L535)

**Section sources**
- [models.py:192-535](file://app/notifications/models.py#L192-L535)

### Retry Mechanisms and Backoff
- Exponential backoff helper computes delay based on attempt number.
- Celery task retries with configurable max retries and default delay; it also defers scheduled notifications until their scheduled time.
- Resend workflow selects failed rows within retry limits, advances last_attempt_at, schedules re-delivery, and persists both successes and failures.

```mermaid
flowchart TD
Start(["Resend Failed"]) --> Query["Query FAILED notifications<br/>with attempts < max_retries"]
Query --> ForEach{"For each notification"}
ForEach --> |Yes| Advance["Increment attempts,<br/>set PENDING,<br/>schedule_for = now"]
Advance --> Deliver["Deliver via handler"]
Deliver --> Success{"Success?"}
Success --> |Yes| MarkDelivered["Mark DELIVERED,<br/>log success"]
Success --> |No| MarkFailed["Mark FAILED,<br/>log failure"]
ForEach --> |No| Commit["Commit changes"]
MarkDelivered --> Commit
MarkFailed --> Commit
Commit --> End(["Done"])
```

**Diagram sources**
- [utils.py:7-9](file://app/notifications/utils.py#L7-L9)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:961-1033](file://app/notifications/services.py#L961-L1033)

**Section sources**
- [utils.py:1-14](file://app/notifications/utils.py#L1-L14)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:961-1033](file://app/notifications/services.py#L961-L1033)

### Failure Handling Patterns
- Channel-level failures are logged with sanitized error codes and response codes.
- Fallback channels can be attempted (e.g., OCI email falls back to SMTP).
- If all channels fail, NotificationStatus becomes FAILED; if in-app was included, status may remain SENT while external channels failed.
- Dead-letter inspection endpoint lists recent failed notifications.
- Resend endpoint triggers bounded retry with backoff.

```mermaid
flowchart TD
Attempt["Attempt channel delivery"] --> Result{"Result"}
Result --> |Success| LogOk["Log success,<br/>update status"]
Result --> |Failure| Fallback{"Fallback available?"}
Fallback --> |Yes| TryNext["Try next channel"]
Fallback --> |No| LogFail["Log failure,<br/>sanitize error"]
LogFail --> AllChannelsExhausted{"All channels exhausted?"}
AllChannelsExhausted --> |Yes| SetFailed["Set FAILED,<br/>persist error"]
AllChannelsExhausted --> |No| Continue["Continue loop"]
LogOk --> Done(["Complete"])
SetFailed --> Done
```

**Diagram sources**
- [services.py:417-532](file://app/notifications/services.py#L417-L532)
- [routes.py:693-718](file://app/notifications/routes.py#L693-L718)

**Section sources**
- [services.py:417-532](file://app/notifications/services.py#L417-L532)
- [routes.py:693-718](file://app/notifications/routes.py#L693-L718)

### Monitoring Endpoints
Key endpoints for observability and troubleshooting:
- Inbox listing with filters and pagination
- Unread badge count with optional per-module breakdown and ETag caching
- Read/unread toggles and mark-all-read
- User preferences retrieval and bulk updates
- Internal messaging list, send, read, archive
- Admin communication settings (providers/aggregators) with redacted secrets
- Aggregator test endpoint
- Email provider settings read/save/test/status
- Dead-letter queue inspection
- Resend failed notifications
- Broadcast announcements

Practical usage examples:
- Query unread counts scoped by module for dashboards.
- Inspect dead-letter queue for recent failures.
- Trigger resend of failed notifications.
- Test email provider asynchronously and poll task status.

**Section sources**
- [routes.py:42-800](file://app/notifications/routes.py#L42-L800)

### Logging Strategies
- Delivery logs capture safe diagnostics: sanitized error codes, response codes, and minimal body summaries.
- Logs are persisted per attempt for auditability.
- Exceptions during delivery raise structured warnings/errors and persist failure states.
- Background thread fallback logs Celery enqueue failures and continues delivery.

Operational guidance:
- Use NotificationLog for per-attempt forensics.
- Correlate Notification.external_id and NotificationDelivery.correlation_id to trace domain events.
- Monitor logs for repeated error codes and response codes to identify provider issues.

**Section sources**
- [services.py:1035-1065](file://app/notifications/services.py#L1035-L1065)
- [dispatch.py:55-66](file://app/notifications/dispatch.py#L55-L66)

### Queue Management and Scheduling
- Celery queues segregate work: critical (transport/wallet), default (events), bulk (notifications/accommodation/media/backup).
- Scheduled reminders task batches due notifications, updates last_attempt_at to prevent starvation, and chains continuation tasks.
- Cleanup task archives old read notifications and deletes old logs in bounded batches.

High-throughput considerations:
- Bulk tasks enqueue individual delivery tasks to avoid long-running worker invocations.
- Batch sizes are bounded and continuation is queued to keep workers responsive.
- With_for_update(skip_locked=True) prevents concurrent resends from colliding.

**Section sources**
- [celery_app.py:274-295](file://app/celery_app.py#L274-L295)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [tasks.py:282-360](file://app/notifications/tasks.py#L282-L360)
- [services.py:961-1033](file://app/notifications/services.py#L961-L1033)

### Performance Monitoring
- Scheduled reminder task emits timing metrics for app initialization, query, dispatch, and commit phases.
- Unread-count endpoint supports ETag and short cache-control to reduce polling overhead.
- Background thread fallback avoids blocking HTTP responses when Celery is unavailable.

Recommendations:
- Track timing logs from schedule_reminders_task to detect slow DB queries or broker latency.
- Use ETag responses to minimize redundant polling.
- Monitor Celery queue depths and worker availability to ensure timely delivery.

**Section sources**
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [routes.py:105-139](file://app/notifications/routes.py#L105-L139)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)

## Dependency Analysis
- Listeners depend on signals and NotificationService; they do not hold ORM instances across threads.
- Dispatch depends on async_fallback utilities and Celery task references.
- Tasks depend on Flask app context, NotificationService, and models.
- Services depend on channel handlers, preferences, and models.
- Routes depend on services, models, and tasks for admin operations.
- Celery app config maps task names to queues for segregation.

```mermaid
graph LR
L["Listeners"] --> S["NotificationService"]
L --> D["Dispatch"]
D --> T["Tasks"]
T --> S
S --> H["Handlers"]
S --> M["Models"]
R["Routes"] --> S
R --> M
R --> T
C["Celery Queues"] --> T
```

**Diagram sources**
- [listeners.py:21-330](file://app/notifications/listeners.py#L21-L330)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [routes.py:42-800](file://app/notifications/routes.py#L42-L800)
- [celery_app.py:274-295](file://app/celery_app.py#L274-L295)

**Section sources**
- [listeners.py:21-330](file://app/notifications/listeners.py#L21-L330)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [routes.py:42-800](file://app/notifications/routes.py#L42-L800)
- [celery_app.py:274-295](file://app/celery_app.py#L274-L295)

## Performance Considerations
- Avoid blocking request threads with large fan-outs; use dispatch_notification to offload work.
- Prefer Celery workers for production; background thread fallback ensures delivery without dropping messages.
- Use bounded batch sizes for scheduled reminders and cleanup to prevent worker saturation.
- Leverage ETag caching on unread-count to reduce polling overhead.
- Apply exponential backoff for retries to avoid overwhelming providers.
- Use with_for_update(skip_locked=True) to prevent concurrent resend collisions.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Notifications stuck in PENDING: check scheduled_for and last_attempt_at; ensure Celery worker is consuming the bulk queue.
- Repeated FAILED status: inspect NotificationLog for sanitized error codes and response codes; verify provider credentials via admin settings.
- Missing external delivery: confirm user preferences allow the channel; review delivery-zone policy and force_external usage.
- High retry volume: adjust max_retries and base_delay; monitor backoff calculations.
- Slow dashboard polling: rely on ETag and cache-control headers; reduce polling frequency.

Operational steps:
- Use GET /api/notifications/admin/dead-letter to list recent failures.
- Use POST /api/notifications/admin/resend-failed to trigger bounded retries.
- Use GET /api/notifications/admin/email-provider/test/<task_id> to poll asynchronous email test results.
- Review logs for Celery enqueue failures and background thread fallback warnings.

**Section sources**
- [routes.py:693-718](file://app/notifications/routes.py#L693-L718)
- [routes.py:633-687](file://app/notifications/routes.py#L633-L687)
- [services.py:961-1033](file://app/notifications/services.py#L961-L1033)
- [dispatch.py:55-66](file://app/notifications/dispatch.py#L55-L66)

## Compliance, Audit, and Reporting
- NotificationLog provides append-only per-attempt records suitable for compliance audits.
- NotificationDelivery includes correlation_id to trace deliveries back to originating domain events.
- CommunicationSettings stores provider configurations securely; secrets are redacted in API responses.
- Aggregator configuration supports multiple providers per channel with priority ordering.
- Broadcast announcements include sender_id and role targeting for accountability.

Reporting capabilities:
- Aggregate failed vs delivered counts by channel and module using Notification and NotificationDelivery.
- Export NotificationLog entries for forensic analysis.
- Use admin endpoints to toggle provider settings and test connectivity before production changes.

**Section sources**
- [models.py:397-583](file://app/notifications/models.py#L397-L583)
- [routes.py:316-439](file://app/notifications/routes.py#L316-L439)
- [services.py:1407-1464](file://app/notifications/services.py#L1407-L1464)

## Conclusion
AFCON360’s notification subsystem provides robust delivery tracking, resilient retry mechanisms, and comprehensive operational visibility. The hybrid dispatch strategy ensures fast responses while maintaining reliable delivery through Celery workers or background threads. Per-channel delivery state, append-only logs, and admin endpoints support effective troubleshooting, compliance auditing, and high-throughput performance monitoring.

[No sources needed since this section summarizes without analyzing specific files]