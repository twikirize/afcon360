# In-App Notification Handler

<cite>
**Referenced Files in This Document**
- [in_app.py](file://app/notifications/channel_handlers/in_app.py)
- [__init__.py](file://app/notifications/channel_handlers/__init__.py)
- [models.py](file://app/notifications/models.py)
- [notification.py](file://app/models/notification.py)
- [services.py](file://app/notifications/services.py)
- [routes.py](file://app/notifications/routes.py)
- [notification_bell.html](file://templates/components/notification_bell.html)
- [driver_alerts.js](file://static/js/modules/transport/driver_alerts.js)
- [notifications-store.js](file://static/js/global/notifications-store.js)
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
This document explains the in-app notification handler used to deliver internal application notifications. It covers how notifications are created, stored, delivered through the in-app channel, and displayed in the user interface. It also documents user preference handling, priority and queuing behavior, database schema for storage and retrieval, and performance considerations for high-volume scenarios.

## Project Structure
The in-app notification feature spans several layers:
- Channel handler that validates recipients and records delivery results
- Notification service that creates records, enforces preferences, and dispatches channels
- Database models defining notification storage, per-channel delivery state, and user preferences
- REST API routes for inbox listing, unread counts, mark-read operations, and preference management
- Frontend components for polling unread counts, displaying badges, and rendering system banners

```mermaid
graph TB
subgraph "Backend"
S["NotificationService<br/>create + dispatch"]
H["InAppHandler<br/>validate + deliver"]
M["Models<br/>Notification / Delivery / Preferences"]
R["Routes<br/>Inbox + Preferences"]
end
subgraph "Frontend"
B["notification_bell.html<br/>system banner"]
D["driver_alerts.js<br/>badge + poll"]
N["notifications-store.js<br/>shared poller"]
end
S --> H
S --> M
R --> S
R --> M
D --> R
B --> R
N --> R
```

**Diagram sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)

**Section sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)

## Core Components
- InAppHandler: Validates recipient presence and returns a successful delivery result for in-app notifications.
- NotificationService: Creates or updates notification records, resolves effective channels (including dual delivery), checks user preferences, and invokes channel handlers.
- Models: Define the central notification record, per-channel delivery tracking, templates, and user preferences.
- Routes: Provide endpoints for listing notifications, unread counts, marking read/unread, toggling importance, bulk read, soft delete, and managing preferences.
- Frontend: Polls unread counts, paints module-scoped badges, and shows OS-level banners when unread count increases.

**Section sources**
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)

## Architecture Overview
The in-app notification flow is:
1. A caller requests a notification via NotificationService.send with target user_id, type, title, message, optional link, and channels.
2. The service resolves effective channels using delivery-zone policy and user preferences.
3. For each channel, it looks up the corresponding handler and calls validate_recipient followed by deliver.
4. InAppHandler logs the delivery and returns success; the service marks the notification as delivered and logs the attempt.
5. The frontend polls the unread-count endpoint and displays badges; on increase, it triggers a system banner.

```mermaid
sequenceDiagram
participant Caller as "Caller"
participant Service as "NotificationService"
participant DB as "Database"
participant Handler as "InAppHandler"
participant API as "REST API"
participant UI as "Frontend"
Caller->>Service : send(user_id, type, title, message, channels)
Service->>DB : create/update Notification row
Service->>Service : resolve channels + check preferences
Service->>Handler : validate_recipient(recipient)
Handler-->>Service : true
Service->>Handler : deliver(notification, recipient)
Handler-->>Service : {success : true, external_id}
Service->>DB : mark_delivered() + log attempt
UI->>API : GET /api/notifications/unread-count
API-->>UI : {unread_count, unread_by_module}
UI->>UI : paint badge + trigger banner if increased
```

**Diagram sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [routes.py:105-139](file://app/notifications/routes.py#L105-L139)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)

## Detailed Component Analysis

### InAppHandler Implementation
- Channel name: in_app
- Recipient validation: requires user_id
- Delivery: logs the intended recipient and subject, then returns a success payload including an external_id derived from the notification id

```mermaid
classDiagram
class BaseChannelHandler {
+channel_name : string
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
class InAppHandler {
+channel_name : string
+validate_recipient(recipient) bool
+deliver(notification, recipient) dict
}
BaseChannelHandler <|-- InAppHandler
```

**Diagram sources**
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)

**Section sources**
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)

### Notification Creation and Dispatch Flow
- NotificationService.send:
  - Normalizes notification_type and defaults channels to in_app
  - Resolves effective channels based on delivery-zone policy and user preferences
  - Creates or updates a Notification row with subject, body, context, priority, link, and status
  - Iterates over channels, validates recipients, invokes handlers, logs attempts, and updates status

```mermaid
flowchart TD
Start(["send(...)"]) --> Normalize["Normalize type + default channels"]
Normalize --> Resolve["Resolve effective channels<br/>delivery-zone + preferences"]
Resolve --> CreateOrUpdate["Create or update Notification row"]
CreateOrUpdate --> LoopChannels{"For each channel"}
LoopChannels --> Validate["validate_recipient(recipient)"]
Validate --> |false| Skip["Skip channel"]
Validate --> |true| Deliver["handler.deliver(notification, recipient)"]
Deliver --> Log["Log attempt + collect result"]
Log --> Next{"More channels?"}
Next --> |Yes| LoopChannels
Next --> |No| UpdateStatus["Mark delivered if all succeeded"]
UpdateStatus --> End(["Return Notification"])
```

**Diagram sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)

**Section sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)

### User Preference Management
- Preferences are checked before delivery; if a user opted out for a given type and channel, the notification is suppressed.
- Effective channel resolution keeps in_app for internal users and adds external channels only when allowed or forced (dual delivery).
- REST endpoints allow reading and updating preferences, including per-type/channel toggles and bulk updates.

Key behaviors:
- Preference check short-circuits delivery when disabled
- Dual delivery enabled by passing both in_app and external channels
- Bulk update endpoint accepts arrays of preference objects

**Section sources**
- [services.py:234-280](file://app/notifications/services.py#L234-L280)
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)

### Real-time Delivery Through WebSocket Connections
- The current in-app handler does not push messages directly over WebSockets; instead, it persists the notification and returns a success result.
- Real-time visibility is achieved by:
  - Frontend polling the unread-count endpoint
  - Shared poller coordinating intervals and backoff
  - Badge painting and banner triggering when unread count increases

```mermaid
sequenceDiagram
participant FE as "Frontend"
participant Store as "NotificationStore"
participant API as "/api/notifications/unread-count"
participant UI as "Bell UI"
Store->>API : GET ?by_module=true
API-->>Store : {unread_count, unread_by_module}
Store-->>FE : notify subscribers
FE->>UI : paint badges
UI->>UI : if unread increased -> show banner
```

**Diagram sources**
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)
- [routes.py:105-139](file://app/notifications/routes.py#L105-L139)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

**Section sources**
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)
- [routes.py:105-139](file://app/notifications/routes.py#L105-L139)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)

### Notification Queuing and Priority Handling
- Notifications are persisted with a PENDING status and can be scheduled via existing_notification reuse; the scheduler updates lifecycle state without duplicating rows.
- Priority is stored on the notification record and can influence display and processing order.
- Per-channel delivery uses a separate delivery record with retry fields and timestamps.

Practical implications:
- High-priority notifications can be surfaced earlier in lists or processed first by consumers
- Retry and failure tracking are captured per channel

**Section sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [models.py:433-535](file://app/notifications/models.py#L433-L535)

### Database Schema for Storing In-App Notifications and Retrieval Patterns
- Central notification table includes user_id, type, module, channel, subject, body, priority, status, link, and read flags.
- Indexes support efficient queries for unread counts, module scoping, and sorting by creation time.
- Per-channel delivery table tracks independent outcomes, retries, provider details, and correlation ids.
- User preferences table stores opt-in/opt-out per type and channel.

Retrieval patterns:
- List notifications filtered by user, unread flag, type, and module with pagination
- Unread count endpoint supports module scoping and ETag caching
- Mark-read and mark-unread endpoints update status and timestamps

```mermaid
erDiagram
NOTIFICATIONS {
bigint id PK
bigint user_id FK
string type
string module
string channel
text subject
text body
string priority
string status
boolean is_read
datetime read_at
string link
json context
string external_id
datetime created_at
}
NOTIFICATION_DELIVERIES {
bigint id PK
bigint notification_id FK
string channel
string status
int attempts
datetime queued_at
datetime sent_at
datetime delivered_at
string error
}
USER_NOTIFICATION_PREFERENCES {
bigint id PK
bigint user_id FK
string notification_type
string channel
boolean enabled
}
NOTIFICATIONS ||--o{ NOTIFICATION_DELIVERIES : "has many deliveries"
USERS ||--o{ NOTIFICATIONS : "receives"
USERS ||--o{ USER_NOTIFICATION_PREFERENCES : "owns"
```

**Diagram sources**
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)
- [models.py:433-535](file://app/notifications/models.py#L433-L535)

**Section sources**
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)
- [models.py:433-535](file://app/notifications/models.py#L433-L535)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)

### Practical Examples

#### Creating an In-App Notification
- Use NotificationService.send with user_id, notification_type, title, message, and channels=['in_app'].
- Optionally include link for deep navigation and priority='high' for prominence.
- The service creates a Notification row, checks preferences, and delivers via InAppHandler.

Reference paths:
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)

#### Displaying Notifications in the UI
- Poll /api/notifications/unread-count with by_module=true to get counts and module breakdown.
- Paint badges per module and update watermarks to avoid ringing on initial load.
- On unread count increase, trigger a system banner using the bell component.

Reference paths:
- [routes.py:105-139](file://app/notifications/routes.py#L105-L139)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)

#### Marking Notifications as Read
- Call POST /api/notifications/{id}/read to mark a single notification read.
- Call POST /api/notifications/read-all to mark all notifications read.
- The service updates is_read, read_at, and status accordingly.

Reference paths:
- [routes.py:142-175](file://app/notifications/routes.py#L142-L175)
- [models.py:272-282](file://app/notifications/models.py#L272-L282)

**Section sources**
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [routes.py:105-175](file://app/notifications/routes.py#L105-L175)
- [driver_alerts.js:489-561](file://static/js/modules/transport/driver_alerts.js#L489-L561)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [notifications-store.js:1-42](file://static/js/global/notifications-store.js#L1-L42)
- [models.py:272-282](file://app/notifications/models.py#L272-L282)

## Dependency Analysis
- InAppHandler depends on BaseChannelHandler contract and logs delivery results.
- NotificationService orchestrates model persistence, preference checks, and handler invocation.
- Routes depend on NotificationService and models for inbox and preference operations.
- Frontend modules depend on REST endpoints and shared store for consistent polling.

```mermaid
graph LR
I["InAppHandler"] --> B["BaseChannelHandler"]
S["NotificationService"] --> I
S --> M["Models"]
R["Routes"] --> S
R --> M
F["Frontend Modules"] --> R
```

**Diagram sources**
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)

**Section sources**
- [__init__.py:1-35](file://app/notifications/channel_handlers/__init__.py#L1-L35)
- [in_app.py:1-23](file://app/notifications/channel_handlers/in_app.py#L1-L23)
- [services.py:281-520](file://app/notifications/services.py#L281-L520)
- [models.py:202-355](file://app/notifications/models.py#L202-L355)
- [routes.py:49-187](file://app/notifications/routes.py#L49-L187)

## Performance Considerations
- Prefer module-scoped queries and indexes already defined on user_id, module, is_read, and created_at to keep list and unread-count queries fast.
- Use ETag and conditional requests on unread-count to reduce bandwidth and server load.
- Share a single poller (NotificationStore) across modules to avoid duplicate requests.
- Backoff strategy prevents thundering herds; exponential backoff caps at a reasonable interval.
- Avoid unnecessary re-renders by comparing unread counts against a baseline watermark before triggering banners.
- For high-volume scenarios:
  - Batch mark-read operations where possible
  - Limit limit parameter to safe maximum values
  - Ensure background workers handle retries and dead-letter inspection efficiently

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If in-app notifications do not appear:
  - Verify the user has not opted out for the notification type/channel via preferences
  - Confirm the notification was created with correct user_id and channel
  - Check that the unread-count endpoint returns expected counts
- If banners do not sound:
  - Ensure permission is granted and the constructor path is available; fallback to service worker when blocked
  - Confirm tag and renotify settings so the OS re-alerts on updates
- If mark-read fails:
  - Ensure the notification belongs to the current user
  - Verify the route returns updated unread_count after marking read

**Section sources**
- [routes.py:105-175](file://app/notifications/routes.py#L105-L175)
- [notification_bell.html:219-249](file://templates/components/notification_bell.html#L219-L249)
- [services.py:281-520](file://app/notifications/services.py#L281-L520)

## Conclusion
The in-app notification handler integrates cleanly with the broader notification system. It validates recipients, persists notifications, respects user preferences, and exposes simple APIs for the frontend to poll and render updates. With proper indexing, shared polling, and careful preference enforcement, the system scales well under high volume while keeping the user experience responsive and informative.