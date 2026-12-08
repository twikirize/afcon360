# Notification System

<cite>
**Referenced Files in This Document**
- [README.md](file://app/notiﬁcations/README.md)
- [models.py](file://app/notiﬁcations/models.py)
- [services.py](file://app/notiﬁcations/services.py)
- [tasks.py](file://app/notiﬁcations/tasks.py)
- [preferences.py](file://app/notiﬁcations/preferences.py)
- [template_loader.py](file://app/notiﬁcations/template_loader.py)
- [email.py](file://app/notiﬁcations/channel_handlers/email.py)
- [sms.py](file://app/notiﬁcations/channel_handlers/sms.py)
- [push.py](file://app/notiﬁcations/channel_handlers/push.py)
- [in_app.py](file://app/notiﬁcations/channel_handlers/in_app.py)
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
The AFCON360 Notification System is a multi-channel communication platform that delivers notifications across email, SMS, push, and in-app messaging. It combines a durable event backbone with a delivery layer that enforces user preferences, templates, retry logic, and per-channel tracking. External providers such as Twilio (SMS), SendGrid/SMTP (email), and Firebase Cloud Messaging (push) are integrated through pluggable channel handlers and aggregator configuration. The system supports scheduling, bulk dispatch, dead-letter handling, and comprehensive monitoring endpoints for both the event backbone and notification delivery.

## Project Structure
The notification subsystem lives under `app/notifications` and is organized into:
- Models and enumerations for notifications, templates, preferences, logs, and per-channel delivery records
- A central service orchestrating delivery, policy resolution, and module attribution
- Celery tasks for async delivery, scheduled reminders, cleanup, and retries
- Channel handlers implementing validation and delivery for each channel
- Template loader for Jinja2 rendering
- Preferences service for opt-in/opt-out control
- README documenting architecture, APIs, and operational guidance

```mermaid
graph TB
subgraph "Notification Layer"
S["NotificationService"]
M["Models<br/>Notification, Template,<br/>Preferences, Delivery"]
T["TemplateLoader"]
P["PreferenceService"]
end
subgraph "Channel Handlers"
EH["EmailHandler"]
SMH["SmsHandler"]
PH["PushHandler"]
IH["InAppHandler"]
end
subgraph "Async & Scheduling"
TK["Celery Tasks"]
end
S --> M
S --> T
S --> P
S --> EH
S --> SMH
S --> PH
S --> IH
TK --> S
```

**Diagram sources**
- [services.py:61-85](file://app/notiﬁcations/services.py#L61-L85)
- [models.py:202-535](file://app/notiﬁcations/models.py#L202-L535)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)
- [email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)
- [tasks.py:28-115](file://app/notiﬁcations/tasks.py#L28-L115)

**Section sources**
- [README.md:1-800](file://app/notiﬁcations/README.md#L1-L800)

## Core Components
- Notification models define types, channels, modules, statuses, templates, preferences, logs, and per-channel delivery state.
- NotificationService centralizes sending, multi-channel dispatch, domain helpers, delivery-zone policy, and fallback routing.
- Celery tasks provide async delivery, scheduled reminders, cleanup, and resend workflows.
- Channel handlers implement recipient validation and provider-specific delivery for email, SMS, push, and in-app.
- TemplateLoader renders Jinja2 templates for email and text formats.
- PreferenceService manages per-user, per-type, per-channel opt-in/opt-out behavior.

Key responsibilities:
- Enforce user preferences before external delivery
- Attribute notifications to business modules
- Track per-channel delivery lifecycle independently from the logical notification
- Provide retry and backoff for failed deliveries
- Support scheduled reminders and bulk processing

**Section sources**
- [models.py:40-535](file://app/notiﬁcations/models.py#L40-L535)
- [services.py:61-567](file://app/notiﬁcations/services.py#L61-L567)
- [tasks.py:28-379](file://app/notiﬁcations/tasks.py#L28-L379)
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)

## Architecture Overview
The system separates durable events from delivery concerns. Domain services publish facts via an outbox-backed event pipeline; consumers route them through a policy engine into the notification service, which resolves channels, applies preferences, and delegates to channel handlers. Per-channel delivery records capture independent outcomes, while append-only logs record every attempt.

```mermaid
sequenceDiagram
participant Domain as "Domain Service"
participant Outbox as "Transactional Outbox"
participant Bus as "Redis Streams Bus"
participant Consumer as "NotificationConsumer"
participant Policy as "PolicyEngine"
participant Service as "NotificationService"
participant Handler as "ChannelHandler"
participant Provider as "External Provider"
Domain->>Outbox : emit_event(...)
Outbox-->>Bus : relay task publishes
Bus-->>Consumer : consume task dispatches
Consumer->>Policy : evaluate policy
Policy-->>Consumer : channels + audience
Consumer->>Service : send(...)
Service->>Service : resolve delivery zone + preferences
Service->>Handler : deliver(notification, recipient)
Handler->>Provider : send via provider
Provider-->>Handler : ack / error
Handler-->>Service : result
Service-->>Consumer : status + logs
```

**Diagram sources**
- [README.md:111-129](file://app/notiﬁcations/README.md#L111-L129)
- [services.py:204-279](file://app/notiﬁcations/services.py#L204-L279)
- [tasks.py:28-115](file://app/notiﬁcations/tasks.py#L28-L115)

## Detailed Component Analysis

### Notification Service
The central entry point for all notification flows. Responsibilities include:
- Normalizing notification type and channels
- Resolving originating module and admin links
- Applying delivery-zone policy to decide internal vs external channels
- Checking user preferences before external delivery
- Creating or updating notification rows
- Iterating channels, invoking handlers, logging results, and updating status
- Supporting multi-channel dispatch and domain-specific helpers (wallet, booking, transport, event, review, KYC)

```mermaid
flowchart TD
Start(["send()"]) --> Normalize["Normalize type/channels"]
Normalize --> ResolveZone["Resolve delivery zone"]
ResolveZone --> CheckPrefs{"User prefers any channel?"}
CheckPrefs --> |No| Suppress["Suppress and return None"]
CheckPrefs --> |Yes| Upsert["Upsert Notification row"]
Upsert --> LoopChannels["For each channel"]
LoopChannels --> Validate["Validate recipient"]
Validate --> Deliver["Call handler.deliver()"]
Deliver --> Success{"Success?"}
Success --> |Yes| LogOk["Log success + update status"]
Success --> |No| Fallback["Try fallback if configured"]
Fallback --> Deliver
LogOk --> NextChannel["Next channel"]
NextChannel --> Done(["Commit and return"])
Suppress --> End(["Exit"])
```

**Diagram sources**
- [services.py:281-532](file://app/notiﬁcations/services.py#L281-L532)

**Section sources**
- [services.py:61-567](file://app/notiﬁcations/services.py#L61-L567)

### Channel Handler Architecture
Each channel implements a consistent interface:
- validate_recipient(recipient): returns boolean
- deliver(notification, recipient): returns result dict with success, codes, and provider metadata

Handlers:
- EmailHandler: validates email, renders template, sends via SMTP transport
- SmsHandler: validates phone length, returns provider-style result
- PushHandler: validates user_id, returns provider-style result
- InAppHandler: validates user_id, stores inbox record

```mermaid
classDiagram
class BaseChannelHandler {
+channel_name
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class EmailHandler {
+channel_name = "email"
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class SmsHandler {
+channel_name = "sms"
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class PushHandler {
+channel_name = "push"
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class InAppHandler {
+channel_name = "in_app"
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
BaseChannelHandler <|-- EmailHandler
BaseChannelHandler <|-- SmsHandler
BaseChannelHandler <|-- PushHandler
BaseChannelHandler <|-- InAppHandler
```

**Diagram sources**
- [email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)

**Section sources**
- [email.py:7-96](file://app/notiﬁcations/channel_handlers/email.py#L7-L96)
- [sms.py:7-24](file://app/notiﬁcations/channel_handlers/sms.py#L7-L24)
- [push.py:7-23](file://app/notiﬁcations/channel_handlers/push.py#L7-L23)
- [in_app.py:7-23](file://app/notiﬁcations/channel_handlers/in_app.py#L7-L23)

### Template Management System
Templates are stored per type and channel and rendered using a shared Jinja2 environment. The loader resolves templates by channel/type path and falls back gracefully when files are missing.

```mermaid
flowchart TD
Load["Load template by channel/type"] --> Render["Render with context"]
Render --> Success{"Rendered?"}
Success --> |Yes| Output["Return rendered string"]
Success --> |No| Fallback["Fallback interpolation"]
Fallback --> Output
```

**Diagram sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-378](file://app/notiﬁcations/models.py#L357-L378)

**Section sources**
- [template_loader.py:8-27](file://app/notiﬁcations/template_loader.py#L8-L27)
- [models.py:357-378](file://app/notiﬁcations/models.py#L357-L378)

### User Preferences and Compliance
Preferences enforce opt-in/opt-out at the per-user, per-type, per-channel level. Default behavior allows notifications unless explicitly disabled. Bulk operations and channel-wide toggles are supported.

```mermaid
flowchart TD
Start(["is_allowed(user_id, type, channels)"]) --> Iterate["Iterate channels"]
Iterate --> Found{"Preference exists?"}
Found --> |Yes| Enabled{"Enabled?"}
Enabled --> |Yes| Allow["Return True"]
Enabled --> |No| Next["Next channel"]
Found --> |No| DefaultAllow["Default allow"]
Next --> Iterate
Iterate --> AllDone{"All checked?"}
AllDone --> HasAnyPref{"Any pref for type?"}
HasAnyPref --> |No| Allow
HasAnyPref --> |Yes| Deny["Return False"]
```

**Diagram sources**
- [preferences.py:58-78](file://app/notiﬁcations/preferences.py#L58-L78)

**Section sources**
- [preferences.py:12-154](file://app/notiﬁcations/preferences.py#L12-L154)

### Notification Scheduling and Retry Logic
Celery tasks handle:
- Single notification delivery with exponential backoff
- Bulk dispatch queuing
- Scheduled reminders with bounded batches and continuation
- Cleanup of old logs and soft-deletion of read notifications
- Resend of failed notifications

```mermaid
sequenceDiagram
participant Beat as "Celery Beat"
participant Task as "schedule_reminders_task"
participant DB as "Notifications"
participant Worker as "send_notification_task"
participant Service as "NotificationService"
Beat->>Task : run periodically
Task->>DB : query due + pending
DB-->>Task : batch of notifications
loop For each
Task->>Worker : apply_async(expires=55)
Worker->>Service : send(existing_notification)
Service-->>Worker : status
Worker->>DB : update attempts/status
end
```

**Diagram sources**
- [tasks.py:177-279](file://app/notiﬁcations/tasks.py#L177-L279)
- [tasks.py:28-115](file://app/notiﬁcations/tasks.py#L28-L115)

**Section sources**
- [tasks.py:28-379](file://app/notiﬁcations/tasks.py#L28-L379)

### Integration with External Providers
- Email: delivered via SMTP transport; templates rendered before sending; provider accepted logged
- SMS: validated and dispatched via Twilio/Africa’s Talking (handler returns provider-style result)
- Push: validated and dispatched via Firebase Cloud Messaging (handler returns provider-style result)
- Aggregators: configurable gateways with priority ordering; secrets encrypted at rest

Practical examples:
- Sending single and multi-channel notifications
- Wallet, booking, transport, event, review, and KYC helper methods
- Admin settings and aggregator test endpoints

**Section sources**
- [README.md:459-466](file://app/notiﬁcations/README.md#L459-L466)
- [README.md:728-739](file://app/notiﬁcations/README.md#L728-L739)
- [email.py:61-96](file://app/notiﬁcations/channel_handlers/email.py#L61-L96)
- [sms.py:14-24](file://app/notiﬁcations/channel_handlers/sms.py#L14-L24)
- [push.py:13-23](file://app/notiﬁcations/channel_handlers/push.py#L13-L23)

### Fallback Mechanisms
- Email fallback: OCI email can fall back to standard email channel on failure
- Channel-level fallback: unknown or custom channels degrade safely
- Graceful degradation: Redis down, staging failures, consumer crashes do not block publication

**Section sources**
- [services.py:450-516](file://app/notiﬁcations/services.py#L450-L516)
- [README.md:357-365](file://app/notiﬁcations/README.md#L357-L365)

## Dependency Analysis
High-level dependencies:
- NotificationService depends on models, template loader, preference service, and channel handlers
- Celery tasks depend on NotificationService and models
- Channel handlers depend on template loader and provider transports
- Preferences service depends on models and database session

```mermaid
graph LR
Services["NotificationService"] --> Models["Models"]
Services --> Templates["TemplateLoader"]
Services --> Pref["PreferenceService"]
Services --> EH["EmailHandler"]
Services --> SMH["SmsHandler"]
Services --> PH["PushHandler"]
Services --> IH["InAppHandler"]
Tasks["Celery Tasks"] --> Services
EH --> Templates
```

**Diagram sources**
- [services.py:20-32](file://app/notiﬁcations/services.py#L20-L32)
- [tasks.py:16-20](file://app/notiﬁcations/tasks.py#L16-L20)
- [email.py:31-39](file://app/notiﬁcations/channel_handlers/email.py#L31-L39)

**Section sources**
- [services.py:20-32](file://app/notiﬁcations/services.py#L20-L32)
- [tasks.py:16-20](file://app/notiﬁcations/tasks.py#L16-L20)

## Performance Considerations
- Use Celery workers and beat scheduler for asynchronous delivery and scheduled reminders
- Bounded batch sizes prevent long-running tasks and starvation
- Exponential backoff reduces load during transient failures
- Prefer in-app delivery for internal users; external channels only when opted in or forced
- Avoid heavy template rendering in hot paths; rely on cached environments
- Monitor queue depths and DLQ counts via provided endpoints

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid recipients: ensure email contains “@” and phone meets minimum length
- Preference suppression: verify user preferences for the notification type and channel
- Template rendering errors: confirm template files exist for the channel/type; fallback will render a safe message
- Provider failures: check response codes and error codes; use resend_failed task and admin dead-letter inspection
- Scheduling delays: ensure Celery beat and workers are running; check last_attempt_at and scheduled_for fields

Operational tips:
- Use admin endpoints to inspect providers, toggle channels, and test aggregators
- Inspect dead-letter queues for both notification and event levels
- Trace journeys using correlation IDs and event tracing endpoints

**Section sources**
- [email.py:10-22](file://app/notiﬁcations/channel_handlers/email.py#L10-L22)
- [sms.py:10-12](file://app/notiﬁcations/channel_handlers/sms.py#L10-L12)
- [push.py:10-11](file://app/notiﬁcations/channel_handlers/push.py#L10-L11)
- [tasks.py:363-379](file://app/notiﬁcations/tasks.py#L363-L379)
- [README.md:623-631](file://app/notiﬁcations/README.md#L623-L631)

## Conclusion
The AFCON360 Notification System provides a robust, multi-channel delivery platform with clear separation between durable events and delivery concerns. It enforces user preferences, supports scheduling and retries, tracks per-channel outcomes, and integrates with external providers through pluggable handlers. With comprehensive admin endpoints, dead-letter handling, and tracing capabilities, it offers reliable observability and operational control for production-grade communication needs.

[No sources needed since this section summarizes without analyzing specific files]