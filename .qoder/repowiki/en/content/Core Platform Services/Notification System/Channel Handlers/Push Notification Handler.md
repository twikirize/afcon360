# Push Notification Handler

<cite>
**Referenced Files in This Document**
- [push.py](file://app/notifications/channel_handlers/push.py)
- [__init__.py](file://app/notifications/channel_handlers/__init__.py)
- [services.py](file://app/notifications/services.py)
- [models.py](file://app/notifications/models.py)
- [preferences.py](file://app/notifications/preferences.py)
- [routes.py](file://app/notifications/routes.py)
- [tasks.py](file://app/notifications/tasks.py)
- [delivery.py](file://app/notifications/delivery.py)
- [_notification_implement.md](file://app/notifications/_notification_implement.md)
- [README.md](file://app/notifications/README.md)
- [notification_bell.html](file://templates/components/notification_bell.html)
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
This document explains the push notification handler for mobile and web push delivery within the AFCON360 application. It focuses on the `PushHandler` implementation, how notifications are routed through the unified notification service, device token management expectations, payload formatting, and integration points with external push services such as Firebase Cloud Messaging (FCM). It also documents user preference handling, configuration storage for provider credentials, bulk delivery patterns, retry logic, and platform-specific considerations for browser-based Web Push and native app push flows.

## Project Structure
The push notification capability is part of a broader notification subsystem organized by channel handlers, a central service, models, preferences, routes, and Celery tasks. The relevant files include:

- Channel handler registry and base interface
- Push channel handler stub
- Unified notification service that orchestrates delivery
- Models for notifications, per-channel delivery records, and aggregator settings
- Preference service for opt-in/opt-out behavior
- API routes for inbox, preferences, admin settings, dead-letter inspection, and broadcast
- Celery tasks for async delivery, retries, scheduling, and cleanup
- Delivery helpers for background fan-outs
- Documentation describing integrations and future work
- Browser-side notification bell component using Web Notifications and Service Worker fallbacks

```mermaid
graph TB
subgraph "Notification System"
A["NotificationService<br/>send(), _resolve_delivery_zone()"]
B["Channel Handlers Registry<br/>BaseChannelHandler + PushHandler"]
C["Models<br/>Notification, NotificationDelivery,<br/>CommunicationSettings, NotificationAggregator"]
D["Preferences<br/>PreferenceService"]
E["Routes<br/>Inbox, Preferences, Admin Settings"]
F["Tasks<br/>Celery send_notification_task,<br/>schedule_reminders_task,<br/>resend_failed_task"]
G["Web UI<br/>notification_bell.html"]
end
E --> A
A --> D
A --> B
B --> C
F --> A
G --> E
```

**Diagram sources**
- [services.py:61-85](file://app/notifications/services.py#L61-L85)
- [__init__.py:4-22](file://app/notifications/channel_handlers/__init__.py#L4-L22)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [routes.py:42-42](file://app/notifications/routes.py#L42-L42)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

**Section sources**
- [push.py:1-23](file://app/notifications/channel_handlers/push.py#L1-L23)
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [services.py:61-85](file://app/notifications/services.py#L61-L85)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [routes.py:42-42](file://app/notifications/routes.py#L42-L42)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

## Core Components
- PushHandler: Implements the push channel contract with recipient validation and a placeholder delivery result.
- BaseChannelHandler: Abstract base defining validate_recipient and deliver contracts used by all channels.
- NotificationService: Central orchestration including delivery zone policy, handler dispatch, logging, and status updates.
- Models: Notification, NotificationDelivery, CommunicationSettings, NotificationAggregator define data structures and constraints.
- PreferenceService: Per-user, per-type, per-channel opt-in/out control.
- Routes: REST endpoints for inbox, preferences, admin communication settings, aggregator registration, dead-letter inspection, and broadcast.
- Tasks: Celery tasks for async delivery, scheduled reminders, bulk processing, failed resend, and cleanup.
- Delivery helpers: Context-free functions for offloading domain-specific notifications to background workers.
- Web UI: Notification bell uses Web Notifications and falls back to Service Worker showNotification when constructor is blocked.

**Section sources**
- [push.py:1-23](file://app/notifications/channel_handlers/push.py#L1-L23)
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [services.py:61-85](file://app/notifications/services.py#L61-L85)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [routes.py:42-42](file://app/notifications/routes.py#L42-L42)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [delivery.py:1-37](file://app/notifications/delivery.py#L1-L37)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

## Architecture Overview
The push flow integrates with the unified notification system:

- Callers request delivery via NotificationService.send or specialized helpers.
- Delivery zone policy determines which channels apply based on user identity, explicit intent, and preferences.
- The service iterates configured channels, validates recipients, invokes channel handlers, logs outcomes, and updates notification status.
- PushHandler currently returns a successful placeholder response; real FCM/APNS integration is represented by aggregator and settings models and documented integration notes.
- Celery tasks handle asynchronous delivery, retries, scheduled reminders, and cleanup.
- Web UI uses Web Notifications and Service Worker fallbacks for banner display.

```mermaid
sequenceDiagram
participant Client as "Client App / Admin UI"
participant Routes as "Notifications API Routes"
participant Service as "NotificationService"
participant Pref as "PreferenceService"
participant Handler as "PushHandler"
participant DB as "Database"
participant Task as "Celery Tasks"
Client->>Routes : POST /api/notifications/admin/broadcast or module call
Routes->>Service : send(user_id, type, title, message, channels, ...)
Service->>Pref : is_allowed(user_id, type, channels)
Pref-->>Service : allowed?
Service->>DB : create/update Notification row
Service->>Handler : deliver(notification, recipient)
Handler-->>Service : {success, external_id, response_code}
Service->>DB : log delivery, update status
Note over Service,Task : For async paths, tasks invoke send_notification_task
Task->>Service : send(existing_notification=...)
Service->>Handler : deliver(...)
Handler-->>Service : success/failure
Service->>DB : mark_delivered/mark_failed
```

**Diagram sources**
- [routes.py:720-738](file://app/notifications/routes.py#L720-L738)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [preferences.py:59-78](file://app/notifications/preferences.py#L59-L78)
- [push.py:7-23](file://app/notifications/channel_handlers/push.py#L7-L23)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)

## Detailed Component Analysis

### PushHandler Implementation
PushHandler implements the push channel contract:

- Validates recipients by requiring a user_id.
- Logs an informational message indicating FCM push intent.
- Returns a success result with a synthetic external_id and response code.

This is a placeholder implementation intended to integrate with FCM/APNS through the aggregator/settings infrastructure.

```mermaid
classDiagram
class BaseChannelHandler {
+channel_name : str
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class PushHandler {
+channel_name : str = "push"
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
BaseChannelHandler <|-- PushHandler
```

**Diagram sources**
- [__init__.py:4-22](file://app/notifications/channel_handlers/__init__.py#L4-L22)
- [push.py:7-23](file://app/notifications/channel_handlers/push.py#L7-L23)

**Section sources**
- [push.py:1-23](file://app/notifications/channel_handlers/push.py#L1-L23)
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)

### Device Token Management
Device tokens are expected to be associated with users and passed into the push delivery path via the recipient context. Current implementation:

- Recipient validation requires user_id.
- The service constructs a recipient dict containing user_id, email, and phone.
- Real token resolution and refresh handling should occur in the client app and be persisted server-side; the current handler does not fetch tokens from a store.

For production:

- Persist device tokens per user and platform (FCM token, APNs device token).
- On token refresh events from clients, update stored tokens.
- In PushHandler.deliver, resolve the appropriate token(s) for the target user and platform before calling the push gateway.

**Section sources**
- [services.py:436-448](file://app/notifications/services.py#L436-L448)
- [push.py:10-23](file://app/notifications/channel_handlers/push.py#L10-L23)

### Notification Payload Formatting
Payload formatting is currently minimal:

- Subject and body come from the Notification record.
- Context data is available in the Notification.context field.
- External_id is synthesized in PushHandler.deliver.

For FCM/APNS:

- Map subject/body/context into platform-specific payloads.
- Include deep links via Notification.link where applicable.
- Use Notification.priority and module metadata to tailor rich content.

**Section sources**
- [models.py:235-265](file://app/notifications/models.py#L235-L265)
- [push.py:13-23](file://app/notifications/channel_handlers/push.py#L13-L23)
- [services.py:395-412](file://app/notifications/services.py#L395-L412)

### Delivery Through Push Services (FCM/APNS)
Current state:

- PushHandler returns a success placeholder without contacting FCM/APNS.
- Aggregator and communication settings models exist to store provider credentials and enable multi-provider routing.
- Documentation references fcm/apns as supported push providers.

To implement real delivery:

- Configure CommunicationSettings and NotificationAggregator rows for FCM/APNS.
- Extend PushHandler.deliver to call the selected provider using stored credentials.
- Record provider_message_id and provider fields in NotificationDelivery for reconciliation.

```mermaid
flowchart TD
Start(["PushHandler.deliver"]) --> Validate["Validate recipient.user_id"]
Validate --> ResolveToken["Resolve device token(s) for user/platform"]
ResolveToken --> BuildPayload["Build platform-specific payload<br/>subject/body/context/link"]
BuildPayload --> SendProvider["Send via FCM/APNS using stored credentials"]
SendProvider --> Ack{"Provider accepted?"}
Ack --> |Yes| MarkAccepted["Record provider_message_id/provider"]
Ack --> |No| HandleError["Log error, set failure status"]
MarkAccepted --> ReturnSuccess["Return success with external_id"]
HandleError --> ReturnFailure["Return failure with error details"]
```

**Diagram sources**
- [push.py:13-23](file://app/notifications/channel_handlers/push.py#L13-L23)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [README.md:733-733](file://app/notifications/README.md#L733-L733)

**Section sources**
- [push.py:1-23](file://app/notifications/channel_handlers/push.py#L1-L23)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [README.md:733-733](file://app/notifications/README.md#L733-L733)

### Configuration Requirements and Certificate Management
Configuration is managed through:

- CommunicationSettings: per-channel provider settings with encrypted config storage.
- NotificationAggregator: external messaging gateways with provider_type, channels, credentials, webhook_url, priority.
- Admin routes allow upserting settings and aggregators, toggling enabled flags, and testing configurations.

Best practices:

- Store secrets encrypted at rest via the application’s encryption mechanism.
- Redact sensitive fields in API responses.
- Require explicit re-entry of environment-derived credentials when migrating to Owner-managed database rows.
- Use test endpoints to verify provider connectivity before enabling production traffic.

**Section sources**
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [routes.py:316-425](file://app/notifications/routes.py#L316-L425)
- [routes.py:441-478](file://app/notifications/routes.py#L441-L478)
- [routes.py:481-630](file://app/notifications/routes.py#L481-L630)

### Device Registration and Token Refresh Handling
Current implementation does not include a dedicated device registration endpoint or token refresh handler. Recommended approach:

- Client apps register push tokens on login and on token refresh events.
- Server stores tokens keyed by user_id and platform.
- On refresh, replace stale tokens and invalidate unregistered devices.
- When delivering push, select active tokens and handle invalidation gracefully.

**Section sources**
- [push.py:10-23](file://app/notifications/channel_handlers/push.py#L10-L23)
- [services.py:436-448](file://app/notifications/services.py#L436-L448)

### Platform-Specific Notification Formats
Platform differences:

- Web Push: Uses Web Notifications API and Service Worker showNotification fallback.
- Native Push: Requires platform SDKs and device tokens; payloads differ between FCM and APNS.

The notification bell component demonstrates:

- Checking permission and constructing system notifications.
- Falling back to Service Worker showNotification when constructor is blocked.
- Using tags and renotify to ensure OS-level alerts.

**Section sources**
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

### Practical Examples

#### Sending Push Notifications
- Use NotificationService.send with channels including 'push'.
- Ensure user preferences allow push for the notification type.
- Provide link for deep navigation if needed.

Example reference:
- Broadcast endpoint triggers NotificationService.broadcast_announcement with channels including push.

**Section sources**
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [routes.py:720-738](file://app/notifications/routes.py#L720-L738)

#### Handling Device Unregistration
- Remove stored device tokens for the user when they opt out or uninstall.
- Update NotificationDelivery status to suppressed or failed as appropriate.
- Avoid retrying deliveries to unregistered devices.

**Section sources**
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [preferences.py:90-98](file://app/notifications/preferences.py#L90-L98)

#### Managing Notification Preferences
- Users can update per-type, per-channel preferences via API.
- Bulk update and channel-wide toggle are supported.
- Default behavior allows notifications unless explicitly opted out.

**Section sources**
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)

## Dependency Analysis
Key dependencies and relationships:

- NotificationService depends on PreferenceService for policy checks and on channel handlers for delivery.
- PushHandler depends on BaseChannelHandler contract.
- Models provide constraints and relationships for notifications, deliveries, and provider settings.
- Routes expose APIs that depend on NotificationService and PreferenceService.
- Tasks depend on NotificationService and models for async processing.

```mermaid
graph LR
S["NotificationService"] --> P["PreferenceService"]
S --> H["PushHandler"]
H --> B["BaseChannelHandler"]
S --> M["Models<br/>Notification, NotificationDelivery,<br/>CommunicationSettings, NotificationAggregator"]
R["Routes"] --> S
T["Tasks"] --> S
```

**Diagram sources**
- [services.py:61-85](file://app/notifications/services.py#L61-L85)
- [__init__.py:4-22](file://app/notifications/channel_handlers/__init__.py#L4-L22)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [routes.py:42-42](file://app/notifications/routes.py#L42-L42)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)

**Section sources**
- [services.py:61-85](file://app/notifications/services.py#L61-L85)
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [models.py:202-265](file://app/notifications/models.py#L202-L265)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [models.py:537-582](file://app/notifications/models.py#L537-L582)
- [routes.py:42-42](file://app/notifications/routes.py#L42-L42)
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)

## Performance Considerations
- Bulk delivery: Use send_bulk_task to queue multiple notifications concurrently.
- Scheduled reminders: schedule_reminders_task batches due notifications and avoids worker starvation.
- Retry logic: send_notification_task retries with exponential backoff; resend_failed_task resends bounded pages with backoff.
- Cleanup: cleanup_old_notifications_task archives old read notifications and deletes old logs.
- Delivery zone policy reduces unnecessary external channel attempts for internal users.

Recommendations:

- Keep batch sizes reasonable to avoid long-running tasks.
- Monitor NotificationDelivery.status and NotificationLog entries for bottlenecks.
- Use provider priorities and enabled flags to route efficiently.
- Cache frequently accessed user preferences where appropriate.

**Section sources**
- [tasks.py:28-136](file://app/notifications/tasks.py#L28-L136)
- [tasks.py:177-279](file://app/notifications/tasks.py#L177-L279)
- [tasks.py:282-360](file://app/notifications/tasks.py#L282-L360)
- [tasks.py:363-378](file://app/notifications/tasks.py#L363-L378)
- [services.py:204-279](file://app/notifications/services.py#L204-L279)

## Troubleshooting Guide
Common issues and resolutions:

- Push not delivered: Check user preferences for the notification type and channel; ensure push is allowed.
- Provider configuration errors: Verify CommunicationSettings and NotificationAggregator rows; use admin test endpoints.
- Failed deliveries: Inspect NotificationLog and NotificationDelivery status; use resend_failed_task to retry.
- Web notifications not showing: Confirm permission and Service Worker registration; check notification_bell.html fallback logic.

Operational steps:

- Use /api/notifications/admin/dead-letter to inspect failed notifications.
- Use /api/notifications/admin/resend-failed to trigger retries.
- Use /api/notifications/admin/aggregators/<id>/test to validate provider connectivity.

**Section sources**
- [routes.py:693-717](file://app/notifications/routes.py#L693-L717)
- [routes.py:385-438](file://app/notifications/routes.py#L385-L438)
- [tasks.py:363-378](file://app/notifications/tasks.py#L363-L378)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

## Conclusion
The push notification handler is integrated into a robust, multi-channel notification system. While PushHandler currently provides a placeholder delivery result, the surrounding architecture supports full FCM/APNS integration through aggregator and settings models, preference-driven delivery zones, and resilient async processing with retries and cleanup. Implementing real provider calls in PushHandler, persisting device tokens, and leveraging existing admin endpoints will complete the push pipeline for both mobile and web platforms.

## Appendices

### Integration Notes and Future Work
- Documentation references fcm/apns as push providers and outlines a policy engine concept for advanced routing.
- The notification system emphasizes dual-zone delivery (in-system vs external), ensuring internal visibility while respecting user opt-in for external channels.

**Section sources**
- [_notification_implement.md:2130-2191](file://app/notifications/_notification_implement.md#L2130-L2191)
- [README.md:733-733](file://app/notifications/README.md#L733-L733)