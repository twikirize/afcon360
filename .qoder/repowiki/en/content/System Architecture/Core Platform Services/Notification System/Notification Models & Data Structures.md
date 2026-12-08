# Notification Models & Data Structures

<cite>
**Referenced Files in This Document**
- [app/models/notification.py](file://app/models/notification.py)
- [app/notifications/models.py](file://app/notifications/models.py)
- [app/notifications/services.py](file://app/notifications/services.py)
- [app/notifications/tasks.py](file://app/notifications/tasks.py)
- [migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py)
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
This document describes the notification data models and their database schema, entity relationships, lifecycle management, audit trail tracking, migration strategy, query patterns, retention policies, indexing strategies, and performance considerations for high-volume notification processing. It focuses on the canonical models: Notification, NotificationDelivery, NotificationLog, plus supporting entities such as NotificationTemplate, UserNotificationPreference, CommunicationSettings, NotificationAggregator, and Message.

## Project Structure
The notification system is implemented under app/notifications with a consolidated model file that also re-exports legacy symbols for backward compatibility. The core schema lives in SQLAlchemy models and is materialized by migrations.

```mermaid
graph TB
subgraph "Models"
N["Notification"]
ND["NotificationDelivery"]
NL["NotificationLog"]
NT["NotificationTemplate"]
UNP["UserNotificationPreference"]
CS["CommunicationSettings"]
NA["NotificationAggregator"]
MSG["Message"]
end
subgraph "Services & Tasks"
SVC["NotificationService"]
TASKS["Celery Tasks"]
end
N --> ND
N --> NL
N --> NT
N --> UNP
N --> MSG
CS --> ND
NA --> ND
SVC --> N
SVC --> ND
SVC --> NL
TASKS --> N
TASKS --> ND
TASKS --> NL
```

**Diagram sources**
- [app/notifications/models.py:202-627](file://app/notifications/models.py#L202-L627)
- [app/notifications/services.py:61-800](file://app/notifications/services.py#L61-L800)
- [app/notifications/tasks.py:28-427](file://app/notifications/tasks.py#L28-L427)

**Section sources**
- [app/models/notification.py:1-32](file://app/models/notification.py#L1-L32)
- [app/notifications/models.py:1-627](file://app/notifications/models.py#L1-L627)

## Core Components
- Notification: Central record for each logical message across modules and channels. Includes fields for type, module, channel, context, status, scheduling, read state, and delivery metadata.
- NotificationDelivery: Per-channel delivery state for a single Notification, enabling independent outcomes per channel (queued, accepted, delivered, bounced, failed, suppressed, read).
- NotificationLog: Append-only audit trail for each delivery attempt, capturing channel, status, response codes, and timestamps.
- Supporting models: NotificationTemplate, UserNotificationPreference, CommunicationSettings, NotificationAggregator, Message.

Key enums:
- NotificationType: Domain-specific notification types (accommodation, transport, events, wallet, account, messaging, compliance, system).
- NotificationChannel: Delivery channels (in_app, email, sms, push, webhook).
- NotificationModule: Originating business module attribution.
- NotificationStatus: High-level lifecycle states (pending, sent, delivered, failed, read, cancelled).
- DeliveryStatus: Per-channel delivery lifecycle states (queued, sending, accepted, delivered, bounced, failed, suppressed, read).

**Section sources**
- [app/notifications/models.py:40-200](file://app/notifications/models.py#L40-L200)
- [app/notifications/models.py:202-355](file://app/notifications/models.py#L202-L355)
- [app/notifications/models.py:357-431](file://app/notifications/models.py#L357-L431)
- [app/notifications/models.py:433-535](file://app/notifications/models.py#L433-L535)
- [app/notifications/models.py:537-627](file://app/notifications/models.py#L537-L627)

## Architecture Overview
The notification architecture separates logical messages from per-channel delivery outcomes. A single Notification can be fanned out to multiple channels; each channel has its own delivery record and audit log. Services orchestrate delivery, while Celery tasks handle async delivery, retries, scheduling, and cleanup.

```mermaid
sequenceDiagram
participant Caller as "Caller Service"
participant Svc as "NotificationService"
participant DB as "Database"
participant Task as "Celery Worker"
participant Handler as "Channel Handler"
Caller->>Svc : send(user_id, type, title, message, channels, ...)
Svc->>DB : Create Notification row
Svc->>DB : Resolve channels via policy
loop For each channel
Svc->>Handler : deliver(notification, recipient)
Handler-->>Svc : result(success|failure)
Svc->>DB : Log attempt (NotificationLog)
end
Svc->>DB : Update Notification status
Note over Svc,DB : Optional async path via Celery
Task->>DB : Fetch pending/scheduled Notification
Task->>Svc : send(existing_notification=...)
Svc->>Handler : deliver(...)
Handler-->>Svc : result
Svc->>DB : Update Notification + NotificationDelivery
```

**Diagram sources**
- [app/notifications/services.py:282-532](file://app/notifications/services.py#L282-L532)
- [app/notifications/tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [app/notifications/models.py:202-355](file://app/notifications/models.py#L202-L355)
- [app/notifications/models.py:433-535](file://app/notifications/models.py#L433-L535)

## Detailed Component Analysis

### Entity Relationship Model
The following diagram shows the primary relationships among notification-related tables.

```mermaid
erDiagram
NOTIFICATIONS {
bigint id PK
bigint user_id FK
string email
string phone
string type
string module
string channel
bigint template_id FK
json context
string subject
text body
string priority
string status
timestamp scheduled_for
timestamp sent_at
timestamp delivered_at
bigint attempts
text last_error
string external_id
bigint parent_id FK
boolean is_read
timestamp read_at
boolean is_important
text error_message
string link
boolean dead_letter
timestamp last_attempt_at
}
NOTIFICATION_DELIVERIES {
bigint id PK
bigint notification_id FK
string channel
string status
string provider
string provider_message_id
string recipient
int attempts
int max_attempts
timestamp next_retry_at
int response_code
text error
timestamp queued_at
timestamp sent_at
timestamp delivered_at
timestamp read_at
string correlation_id
}
NOTIFICATION_LOGS {
bigint id PK
bigint notification_id FK
string channel
string status
bigint response_code
text response_body
timestamp attempted_at
}
NOTIFICATION_TEMPLATES {
bigint id PK
string type
string channel
string subject
text body_template
text html_template
string default_priority
boolean is_active
}
USER_NOTIFICATION_PREFERENCES {
bigint id PK
bigint user_id FK
string notification_type
string channel
boolean enabled
}
COMMUNICATION_SETTINGS {
bigint id PK
string key UK
string channel
string provider
boolean enabled
json config
text description
bigint updated_by
}
NOTIFICATION_AGGREGATORS {
bigint id PK
string name UK
string provider_type
json channels
boolean enabled
json credentials
string webhook_url
int priority
bigint updated_by
}
MESSAGES {
bigint id PK
bigint sender_id FK
bigint recipient_id FK
string subject
text body
string message_type
string direction
bigint parent_id FK
boolean is_read
timestamp read_at
boolean archived
timestamp archived_at
string priority
bigint notification_id FK
}
NOTIFICATIONS ||--o{ NOTIFICATION_DELIVERIES : "one-to-many"
NOTIFICATIONS ||--o{ NOTIFICATION_LOGS : "one-to-many"
NOTIFICATIONS ||--o{ MESSAGES : "optional linkage"
NOTIFICATIONS ||--o| NOTIFICATION_TEMPLATES : "template_id FK"
NOTIFICATIONS ||--o| NOTIFICATIONS : "parent_id FK"
USER_NOTIFICATION_PREFERENCES }o--|| NOTIFICATIONS : "policy filter"
COMMUNICATION_SETTINGS }o--|| NOTIFICATION_DELIVERIES : "provider selection"
NOTIFICATION_AGGREGATORS }o--|| NOTIFICATION_DELIVERIES : "gateway routing"
```

**Diagram sources**
- [app/notifications/models.py:202-627](file://app/notifications/models.py#L202-L627)
- [migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py:920-1218](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py#L920-L1218)

### Notification Lifecycle Management
- Status transitions are enforced both at the application level (via validators) and at the database level (CHECK constraints).
- Methods on Notification encapsulate lifecycle transitions: mark_sent, mark_delivered, mark_failed, mark_read, mark_unread.
- DeliveryStatus provides per-channel lifecycle semantics distinct from NotificationStatus.

```mermaid
stateDiagram-v2
[*] --> Pending
Pending --> Sent : "mark_sent()"
Sent --> Delivered : "mark_delivered()"
Sent --> Failed : "mark_failed(error)"
Delivered --> Read : "mark_read()"
Read --> Delivered : "mark_unread()"
Pending --> Cancelled : "cancel()"
Failed --> Pending : "retry"
```

**Diagram sources**
- [app/notifications/models.py:192-200](file://app/notifications/models.py#L192-L200)
- [app/notifications/models.py:272-305](file://app/notifications/models.py#L272-L305)

### Audit Trail Tracking
- NotificationLog records every delivery attempt with channel, status, response code, and timestamp.
- NotificationDelivery tracks current authoritative state per channel, including provider details, retry counters, and timestamps.
- Cleanup task archives old logs and soft-deletes old read notifications.

```mermaid
flowchart TD
Start(["Start Cleanup"]) --> Cutoff["Compute cutoff = now - days"]
Cutoff --> OldRead["Find read notifications older than cutoff"]
OldRead --> SoftDelete["Soft-delete old read notifications"]
SoftDelete --> OldLogs["Find logs older than cutoff"]
OldLogs --> DeleteLogs["Delete old logs"]
DeleteLogs --> Commit["Commit changes"]
Commit --> Continue{"More rows?"}
Continue --> |Yes| ScheduleNext["Schedule next batch"]
Continue --> |No| End(["End"])
```

**Diagram sources**
- [app/notifications/tasks.py:282-360](file://app/notifications/tasks.py#L282-L360)

### Database Schema Details
- notifications: central table with CHECK constraints on status, channel, module, and type; indexes for common queries; optional parent_id for threading; read flags and timestamps.
- notification_deliveries: per-channel delivery state with CHECK constraints on channel and status; indexes for status, channel+status, retry scheduling, and provider_message_id reconciliation.
- notification_logs: append-only per-attempt audit entries linked to notifications.
- notification_templates: reusable templates keyed by type and channel.
- user_notification_preferences: per-user opt-in/out per type and channel.
- communication_settings: provider configuration per channel.
- notification_aggregators: gateway registry with priority ordering.
- messages: internal messaging with optional linkage to notifications.

**Section sources**
- [app/notifications/models.py:202-355](file://app/notifications/models.py#L202-L355)
- [app/notifications/models.py:357-431](file://app/notifications/models.py#L357-L431)
- [app/notifications/models.py:433-535](file://app/notifications/models.py#L433-L535)
- [app/notifications/models.py:537-627](file://app/notifications/models.py#L537-L627)
- [migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py:920-1218](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py#L920-L1218)

### Migration Strategy
- The retired baseline migration includes DDL for all notification-related tables, including CHECK constraints and indexes.
- Current models define constraints and indexes declaratively; ensure migrations reflect these definitions when evolving the schema.
- When adding new channels or statuses, update both enum values and CHECK constraints consistently.

**Section sources**
- [migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py:920-1218](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py#L920-L1218)
- [app/notifications/models.py:217-232](file://app/notifications/models.py#L217-L232)
- [app/notifications/models.py:455-463](file://app/notifications/models.py#L455-L463)

### Query Patterns for Retrieval and Reporting
Common retrieval patterns include:
- Unread notifications for a user: filter by user_id and is_read=false.
- Module-scoped unread counts: group by module with filters on user_id and is_read.
- Scheduled reminders: filter by scheduled_for <= now and status=pending, ordered by last_attempt_at and scheduled_for.
- Retry scheduling: find deliveries with status indicating retry eligibility and next_retry_at <= now.
- Provider reconciliation: lookup by provider_message_id to match async webhooks.

Indexes support these patterns:
- idx_notifications_user_status, idx_notifications_user_module, idx_notifications_user_read_module
- idx_notif_deliveries_channel_status, idx_notif_deliveries_retry
- idx_comm_settings_key, idx_agg_provider_type

**Section sources**
- [app/notifications/models.py:208-216](file://app/notifications/models.py#L208-L216)
- [app/notifications/models.py:450-454](file://app/notifications/models.py#L450-L454)
- [app/notifications/models.py:544-547](file://app/notifications/models.py#L544-L547)
- [app/notifications/models.py:567-570](file://app/notifications/models.py#L567-L570)
- [app/notifications/tasks.py:198-220](file://app/notifications/tasks.py#L198-L220)

### Data Retention Policies
- Read notifications older than a configurable number of days are soft-deleted in batches.
- Notification logs older than the same threshold are purged in batches.
- Cleanup runs periodically via Celery Beat and schedules continuation batches when thresholds are met.

**Section sources**
- [app/notifications/tasks.py:282-360](file://app/notifications/tasks.py#L282-L360)

### Indexing Strategies
- Notifications: composite indexes for user+is_read, user+type, created_at, status, user+module+is_read, user+is_read+module.
- Deliveries: indexes for notification_id, status, channel+status, status+next_retry_at, provider_message_id, correlation_id.
- Templates, preferences, settings, aggregators: targeted indexes for lookups and filtering.

**Section sources**
- [app/notifications/models.py:208-216](file://app/notifications/models.py#L208-L216)
- [app/notifications/models.py:450-454](file://app/notifications/models.py#L450-L454)
- [app/notifications/models.py:389-391](file://app/notifications/models.py#L389-L391)
- [app/notifications/models.py:544-547](file://app/notifications/models.py#L544-L547)
- [app/notifications/models.py:567-570](file://app/notifications/models.py#L567-L570)

### Performance Considerations
- Use batched operations for scheduled dispatch and cleanup to avoid long-running transactions.
- Prefer indexed columns for frequent filters (user_id, is_read, module, status, channel, next_retry_at).
- Keep large payloads (context, response_body) minimal; consider truncation or offloading to object storage if needed.
- Leverage provider_message_id for fast reconciliation of asynchronous provider callbacks.
- Apply backoff and retry limits to prevent runaway retries.

[No sources needed since this section provides general guidance]

## Dependency Analysis
The notification service depends on channel handlers and domain models, while tasks coordinate async work and maintenance. Models depend on base classes and extensions for DB integration.

```mermaid
graph LR
SVC["NotificationService"] --> CH["Channel Handlers"]
SVC --> MOD["Domain Models"]
TASKS["Celery Tasks"] --> SVC
TASKS --> DB["SQLAlchemy Session"]
MOD["Notification, Delivery, Log, ..."] --> EXT["Extensions / BaseModel"]
```

**Diagram sources**
- [app/notifications/services.py:61-800](file://app/notifications/services.py#L61-L800)
- [app/notifications/tasks.py:28-427](file://app/notifications/tasks.py#L28-L427)
- [app/notifications/models.py:1-13](file://app/notifications/models.py#L1-L13)

**Section sources**
- [app/notifications/services.py:61-800](file://app/notifications/services.py#L61-L800)
- [app/notifications/tasks.py:28-427](file://app/notifications/tasks.py#L28-L427)
- [app/notifications/models.py:1-13](file://app/notifications/models.py#L1-L13)

## Performance Considerations
- Batched scheduling and cleanup reduce lock contention and transaction size.
- Composite indexes accelerate common dashboard and reporting queries.
- Provider reconciliation via provider_message_id avoids full-table scans.
- Application-level validation prevents invalid states early, reducing costly rollbacks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If a notification remains stuck in pending, verify scheduled_for and last_attempt_at; ensure Celery worker is running and beat schedule is active.
- For delivery failures, inspect NotificationLog for channel-specific errors and response codes; check CommunicationSettings and NotificationAggregator configuration.
- If a channel is not delivering, confirm user preferences allow the channel for the given notification type; review delivery zone policy logic.
- For reconciliation issues, use provider_message_id to trace provider callbacks back to the correct delivery record.

**Section sources**
- [app/notifications/tasks.py:28-115](file://app/notifications/tasks.py#L28-L115)
- [app/notifications/services.py:204-279](file://app/notifications/services.py#L204-L279)
- [app/notifications/models.py:496-515](file://app/notifications/models.py#L496-L515)

## Conclusion
The notification subsystem uses a clear separation between logical messages and per-channel delivery outcomes, with robust audit trails, explicit lifecycle management, and strong database constraints. Indexing and batched operations support high-volume processing, while retention policies keep storage manageable. Consistent enums and CHECK constraints ensure data integrity across modules and channels.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Enums Reference
- NotificationType: comprehensive list of domain-specific types across accommodation, transport, events, wallet, account, messaging, compliance, and system.
- NotificationChannel: in_app, email, sms, push, webhook.
- NotificationModule: accommodation, transport, events, wallet, tourism, tournament, identity, kyc, account, messaging, compliance, system.
- NotificationStatus: pending, sent, delivered, failed, read, cancelled.
- DeliveryStatus: queued, sending, accepted, delivered, bounced, failed, suppressed, read.

**Section sources**
- [app/notifications/models.py:40-200](file://app/notifications/models.py#L40-L200)
- [app/notifications/models.py:414-431](file://app/notifications/models.py#L414-L431)