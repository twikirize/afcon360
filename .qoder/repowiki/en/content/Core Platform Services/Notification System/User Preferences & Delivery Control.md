# User Preferences & Delivery Control

<cite>
**Referenced Files in This Document**
- [preferences.py](file://app/notifications/preferences.py)
- [routes.py](file://app/notifications/routes.py)
- [services.py](file://app/notifications/services.py)
- [models.py](file://app/notifications/models.py)
- [README.md](file://app/notifications/README.md)
- [_notification_implement.md](file://app/notifications/_notification_implement.md)
- [in_app.py](file://app/notifications/channel_handlers/in_app.py)
- [BACKLOG.md](file://BACKLOG.md)
</cite>

## Table of Contents
1. [Introduction](#introduction)
2. [Project Structure](#project-structure)
3. [Core Components](#core-components)
4. [Architecture Overview](#architecture-overview)
5. [Detailed Component Analysis](#detailed-component-analysis)
6. [Preference Validation Rules and Defaults](#preference-validation-rules-and-defaults)
7. [Delivery Zone Policy](#delivery-zone-policy)
8. [Bulk Preference Operations](#bulk-preference-operations)
9. [Practical Usage Examples](#practical-usage-examples)
10. [Privacy, Audit Logging, and Compliance](#privacy-audit-logging-and-compliance)
11. [Troubleshooting Guide](#troubleshooting-guide)
12. [Conclusion](#conclusion)

## Introduction
This document explains the user notification preferences system with a focus on granular delivery control and opt-in/opt-out behavior. It covers:

- The preference service API for reading, updating, and bulk-managing user notification settings.
- Channel-specific toggles that let users enable or disable entire channels such as email, SMS, push, webhook, and in-app.
- Notification type subscriptions scoped by user, type, and channel.
- The delivery zone policy that determines when external channels fire alongside in-app notifications.
- Preference validation rules, default behaviors, and bulk operations.
- Practical examples for checking preferences, updating them programmatically, and building UI components.
- Privacy considerations, audit logging, and compliance guidance.

The system is designed so that internal users always see messages inside the platform, while external channels are delivered only when explicitly allowed or when dual delivery is requested.

## Project Structure
The notification preferences feature lives under the `app/notifications` package and integrates with Flask routes, SQLAlchemy models, and the central notification service.

```mermaid
graph TB
Client["Client App"]
Routes["Flask Routes<br/>/api/notifications/preferences*"]
Service["PreferenceService"]
Models["UserNotificationPreference<br/>NotificationType<br/>NotificationChannel"]
Delivery["NotificationService._resolve_delivery_zone"]
InApp["InAppHandler"]
Client --> Routes
Routes --> Service
Service --> Models
Delivery --> Service
Delivery --> InApp
```

**Diagram sources**
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [models.py:40-115](file://app/notifications/models.py#L40-L115)
- [services.py:205-279](file://app/notifications/services.py#L205-L279)
- [in_app.py:7-23](file://app/notifications/channel_handlers/in_app.py#L7-L23)

**Section sources**
- [routes.py:1-42](file://app/notifications/routes.py#L1-L42)
- [preferences.py:1-154](file://app/notifications/preferences.py#L1-L154)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

## Core Components
The core components are:

- **PreferenceService**: A static utility class that reads, updates, deletes, and bulk-manages per-user, per-type, per-channel preferences.
- **Flask routes**: REST endpoints under `/api/notifications/preferences` for getting, updating, and toggling channel-wide preferences.
- **Models**: `UserNotificationPreference`, `NotificationType`, and `NotificationChannel` define the data schema and allowed values.
- **Delivery policy**: `NotificationService._resolve_delivery_zone` enforces whether external channels should fire based on user identity, explicit opt-in, and dual-delivery intent.

Key responsibilities:

| Component | Responsibility |
|---|---|
| `PreferenceService.get_preferences` | Returns all preferences for a user. |
| `PreferenceService.get_preference` | Returns one preference by user, type, and channel. |
| `PreferenceService.update_preference` | Creates or updates a single preference. |
| `PreferenceService.set_all_enabled` | Enables or disables every existing preference row for a user. |
| `PreferenceService.is_allowed` | Checks whether any requested channel is enabled; defaults to allowed when no explicit preference exists. |
| `PreferenceService.get_enabled_channels` | Lists enabled channels for a user and notification type. |
| `PreferenceService.delete_preference` | Removes a specific preference row. |
| `PreferenceService.bulk_update` | Applies multiple preference changes in one call. |
| `PreferenceService.set_channel_enabled` | Enables or disables an entire channel across all types, seeding defaults if needed. |
| Flask routes | Expose read, update, and channel toggle endpoints. |
| `NotificationService._resolve_delivery_zone` | Decides final delivery channels using preference checks and dual-delivery rules. |

**Section sources**
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)
- [services.py:205-279](file://app/notifications/services.py#L205-L279)
- [models.py:40-115](file://app/notifications/models.py#L40-L115)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

## Architecture Overview
The preference system sits between the HTTP layer and the persistence layer, and it participates in the delivery decision made by the notification service.

```mermaid
sequenceDiagram
participant UI as "UI Component"
participant API as "Flask Route"
participant PS as "PreferenceService"
participant DB as "Database"
participant NS as "NotificationService"
participant CH as "Channel Handler"
UI->>API : GET /api/notifications/preferences
API->>PS : get_all_for_user(user_id)
PS->>DB : Query user_notification_preferences
DB-->>PS : Preference rows
PS-->>API : Serialized preferences
API-->>UI : {user_id, preferences, channels, types, modules}
UI->>API : PUT /api/notifications/preferences
API->>PS : bulk_update(user_id, items)
PS->>DB : Upsert preference rows
DB-->>PS : Updated rows
PS-->>API : Count of updated items
API-->>UI : {success, updated}
NS->>PS : is_allowed(user_id, notification_type, channels)
PS->>DB : Check explicit preferences
DB-->>PS : Preference result
PS-->>NS : Allowed or suppressed
NS->>CH : Deliver selected channels
```

**Diagram sources**
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)
- [preferences.py:100-154](file://app/notifications/preferences.py#L100-L154)
- [services.py:205-279](file://app/notifications/services.py#L205-L279)
- [in_app.py:7-23](file://app/notifications/channel_handlers/in_app.py#L7-L23)

## Detailed Component Analysis

### PreferenceService
`PreferenceService` provides the business logic for managing notification preferences. It operates on `UserNotificationPreference` records and uses the `NotificationType` and `NotificationChannel` enums for validation at the model level.

Important methods:

- `get_preferences(user_id)` returns all preference rows for a user.
- `get_preference(user_id, notification_type, channel)` returns a single preference or `None`.
- `update_preference(user_id, notification_type, channel, enabled)` creates or updates a preference and commits the session.
- `set_all_enabled(user_id, enabled)` toggles every existing preference row for a user.
- `is_allowed(user_id, notification_type, channels)` implements the default-allowed rule: if no explicit preference exists for a type, the request is allowed; if explicit preferences exist but none are enabled, the request is suppressed.
- `get_enabled_channels(user_id, notification_type)` returns enabled channels for a type.
- `delete_preference(user_id, notification_type, channel)` removes a preference row.
- `get_all_for_user(user_id)` serializes preferences for API responses.
- `bulk_update(user_id, items)` applies multiple preference updates from a list of dictionaries.
- `set_channel_enabled(user_id, channel, enabled)` enables or disables a whole channel, seeding defaults for all known notification types when no rows exist yet.

```mermaid
classDiagram
class PreferenceService {
+get_preferences(user_id) List
+get_preference(user_id, notification_type, channel) Optional
+update_preference(user_id, notification_type, channel, enabled) UserNotificationPreference
+set_all_enabled(user_id, enabled) int
+is_allowed(user_id, notification_type, channels) bool
+get_enabled_channels(user_id, notification_type) List
+delete_preference(user_id, notification_type, channel) bool
+get_all_for_user(user_id) dict[]
+bulk_update(user_id, items) UserNotificationPreference[]
+set_channel_enabled(user_id, channel, enabled) int
}
class UserNotificationPreference {
+int user_id
+string notification_type
+string channel
+bool enabled
}
class NotificationType {
<<enum>>
}
class NotificationChannel {
<<enum>>
}
PreferenceService --> UserNotificationPreference : "reads/writes"
PreferenceService --> NotificationType : "uses enum values"
PreferenceService --> NotificationChannel : "uses enum values"
```

**Diagram sources**
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [models.py:40-115](file://app/notifications/models.py#L40-L115)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

**Section sources**
- [preferences.py:12-154](file://app/notifications/preferences.py#L12-L154)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

### Flask Preference Endpoints
The Flask blueprint exposes three preference-related endpoints:

| Endpoint | Method | Purpose | Request Body | Response |
|---|---|---|---|---|
| `/api/notifications/preferences` | GET | Get current user's preferences | None | `{user_id, preferences, channels, types, modules}` |
| `/api/notifications/preferences` | PUT or POST | Bulk update preferences | Array of `{notification_type, channel, enabled}` | `{success, updated}` |
| `/api/notifications/preferences/channel` | POST | Enable or disable an entire channel | `{channel, enabled}` | `{success, channel, enabled}` |

Validation and behavior:

- The bulk update endpoint requires a JSON array; otherwise it returns a 400 error.
- The channel toggle endpoint validates that the channel value matches a known `NotificationChannel` enum value.
- Both endpoints require authentication via `@login_required`.

**Section sources**
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)

### Data Model
The preference model stores one row per user, notification type, and channel.

| Field | Type | Notes |
|---|---|---|
| `user_id` | BigInteger | Foreign key to users; indexed. |
| `notification_type` | String | Scoped by `NotificationType` enum values. |
| `channel` | String | Scoped by `NotificationChannel` enum values. |
| `enabled` | Boolean | Default `True`; indicates opt-in for this combination. |
| Unique index | `(user_id, notification_type, channel)` | Prevents duplicate preference rows. |

The model also includes helper methods and relationships used elsewhere in the notification subsystem.

**Section sources**
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

## Preference Validation Rules and Defaults
The preference system uses both application-level and database-level validation:

- **Enum validation**: `NotificationType` and `NotificationChannel` are validated through SQLAlchemy validators and CHECK constraints. Invalid values raise errors early.
- **Unique constraint**: The unique index on `(user_id, notification_type, channel)` prevents duplicate preference rows.
- **Default behavior**: When no explicit preference exists for a notification type, `PreferenceService.is_allowed` treats the request as allowed. This means new users receive notifications until they explicitly opt out.
- **Explicit opt-out**: If explicit preferences exist and none are enabled for a type, the request is suppressed.
- **Channel seeding**: `set_channel_enabled` seeds default rows for all known notification types when a user has no rows for a channel yet.

```mermaid
flowchart TD
Start(["Check preference for user, type, channel"]) --> HasPref{"Explicit preference exists?"}
HasPref --> |No| AllowDefault["Allow by default"]
HasPref --> |Yes| Enabled{"enabled == True?"}
Enabled --> |Yes| AllowExplicit["Allow because opted in"]
Enabled --> |No| Suppress["Suppress notification"]
AllowDefault --> End(["Decision"])
AllowExplicit --> End
Suppress --> End
```

**Diagram sources**
- [preferences.py:59-78](file://app/notifications/preferences.py#L59-L78)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

**Section sources**
- [preferences.py:59-78](file://app/notifications/preferences.py#L59-L78)
- [models.py:380-395](file://app/notifications/models.py#L380-L395)

## Delivery Zone Policy
The delivery zone policy decides which channels actually fire for a given notification. It is implemented in `NotificationService._resolve_delivery_zone`.

Rules:

1. `in_app` is always honored for a known internal user.
2. External channels (`email`, `sms`, `push`) fire for an internal user when ANY of:
   - The recipient is external (no `user_id`).
   - The user has explicitly opted into that channel for the notification type.
   - The caller lists the external channel alongside `in_app` (dual-delivery intent), or passes `force_external=True`.
3. `webhook` is treated as always-external because it targets third-party subscribers.

The method returns the final list of channels to deliver on. If no channels remain after filtering, it falls back to `in_app`.

```mermaid
flowchart TD
Start(["Resolve delivery zone"]) --> Split["Split channels into internal and external"]
Split --> NoExternal{"Any external channels?"}
NoExternal --> |No| ReturnOriginal["Return original channels"]
NoExternal --> |Yes| WebhookFilter["Separate webhook from non-webhook external"]
WebhookFilter --> ExternalRecipient{"Recipient is external?"}
ExternalRecipient --> |Yes| ReturnChannels["Return requested channels"]
ExternalRecipient --> |No| DualIntent{"Internal AND non-webhook external present?"}
DualIntent --> |Yes| ForceEffective["effective_force = True"]
DualIntent --> |No| CheckForce{"force_external flag?"}
CheckForce --> |Yes| ForceEffective
CheckForce --> |No| KeepOriginal["effective_force = False"]
ForceEffective --> AllowedExt["Add external channels if forced or opted in"]
KeepOriginal --> AllowedExt
AllowedExt --> AlwaysInApp["Always include in_app"]
AlwaysInApp --> Finalize["Finalize channel list"]
ReturnOriginal --> End(["Final channels"])
ReturnChannels --> End
Finalize --> End
```

**Diagram sources**
- [services.py:205-279](file://app/notifications/services.py#L205-L279)

**Section sources**
- [services.py:205-279](file://app/notifications/services.py#L205-L279)
- [README.md:908-926](file://app/notifications/README.md#L908-L926)
- [_notification_implement.md:1561-1588](file://app/notifications/_notification_implement.md#L1561-L1588)

## Bulk Preference Operations
Bulk operations allow clients to update many preferences in a single request.

- `bulk_update(user_id, items)` accepts a list of dictionaries with keys `notification_type`, `channel`, and optional `enabled`. Items missing required fields are skipped.
- The route `/api/notifications/preferences` accepts either `PUT` or `POST` and returns the number of updated items.
- `set_channel_enabled(user_id, channel, enabled)` enables or disables every preference row for a channel. If no rows exist, it seeds defaults for all known notification types.

Best practices:

- Validate `notification_type` and `channel` before calling `bulk_update`.
- Use `set_channel_enabled` for global channel toggles such as turning off all SMS.
- Prefer `bulk_update` for fine-grained per-type toggles.

**Section sources**
- [preferences.py:113-154](file://app/notifications/preferences.py#L113-L154)
- [routes.py:208-237](file://app/notifications/routes.py#L208-L237)

## Practical Usage Examples

### Checking user preferences
To check whether a user allows a notification type on specific channels:

- Call `PreferenceService.is_allowed(user_id, notification_type, channels)`.
- For UI rendering, call `PreferenceService.get_all_for_user(user_id)` and render each row with its `notification_type`, `channel`, and `enabled` state.
- To show only enabled channels for a type, call `PreferenceService.get_enabled_channels(user_id, notification_type)`.

### Updating preferences programmatically
To update preferences:

- Use `PreferenceService.update_preference(user_id, notification_type, channel, enabled)` for a single change.
- Use `PreferenceService.bulk_update(user_id, items)` for multiple changes.
- Use `PreferenceService.set_channel_enabled(user_id, channel, enabled)` to toggle an entire channel.

### Implementing preference UI components
A typical preference UI should:

1. Load preferences via `GET /api/notifications/preferences`.
2. Render a table grouped by notification type with per-channel toggles.
3. Send bulk updates via `PUT /api/notifications/preferences` with an array of preference objects.
4. Provide a master toggle per channel using `POST /api/notifications/preferences/channel`.
5. Respect the default-allowed behavior: if no preference exists, treat the channel as allowed unless the user explicitly opts out.

**Section sources**
- [routes.py:194-237](file://app/notifications/routes.py#L194-L237)
- [preferences.py:100-154](file://app/notifications/preferences.py#L100-L154)

## Privacy, Audit Logging, and Compliance
Privacy and compliance considerations:

- **Opt-in/opt-out clarity**: Because no explicit preference defaults to allowed, users must be informed that notifications are enabled by default and can opt out at any time.
- **Granular control**: Users can disable entire channels or individual notification types, supporting privacy-sensitive workflows such as marketing or promotional alerts.
- **Audit trail**: The notification subsystem tracks delivery attempts and outcomes through `NotificationLog` and `NotificationDelivery`. While preference changes themselves are not audited by `PreferenceService`, the delivery suppression path logs when a notification is suppressed due to preference opt-out.
- **Data protection**: Avoid storing unnecessary personal data in preference payloads. Use internal user IDs rather than exposing sensitive identifiers in preference responses.
- **Retention and access**: Treat preference rows as user-controlled settings. Ensure access is restricted to the authenticated user and administrative roles where appropriate.

Recommended compliance actions:

- Log preference changes through an application-level audit service if regulatory requirements demand a full history of setting changes.
- Redact sensitive fields in logs and API responses.
- Provide export and deletion paths aligned with data protection regulations.
- Review retention policies for preference rows and related audit logs.

**Section sources**
- [models.py:397-411](file://app/notifications/models.py#L397-L411)
- [models.py:433-521](file://app/notifications/models.py#L433-L521)
- [services.py:350-356](file://app/notifications/services.py#L350-L356)

## Troubleshooting Guide
Common issues and resolutions:

| Symptom | Likely Cause | Resolution |
|---|---|---|
| Duplicate key error on preference insert | Unique index violation on `(user_id, notification_type, channel)` | Ensure bulk updates do not send duplicate rows for the same user, type, and channel. |
| Notification still sent despite opt-out | Missing explicit preference row | Add an explicit preference row with `enabled=False` for the affected type and channel. |
| Channel toggle has no effect | No rows exist for the channel | `set_channel_enabled` seeds defaults; verify the channel value matches `NotificationChannel`. |
| External channel not delivered | Delivery zone policy suppressed it | Confirm the user opted in, dual-delivery intent is present, or `force_external=True` is used. |
| Test suite fails with preference collision | Shared test database contains committed preference rows | Clean shared test data or isolate test sessions to avoid committing conflicting rows. |

**Section sources**
- [BACKLOG.md:1787-1790](file://BACKLOG.md#L1787-L1790)
- [preferences.py:59-78](file://app/notifications/preferences.py#L59-L78)
- [preferences.py:131-154](file://app/notifications/preferences.py#L131-L154)
- [services.py:205-279](file://app/notifications/services.py#L205-L279)

## Conclusion
The notification preferences system provides granular control over how and when users receive notifications. It combines clear opt-in/opt-out semantics with a delivery zone policy that ensures internal visibility while protecting external communication channels. The preference service offers simple APIs for reading, updating, and bulk-managing settings, while the delivery policy enforces consistent behavior across in-app, email, SMS, push, and webhook channels. For production use, pair these capabilities with explicit audit logging of preference changes and align retention and access controls with applicable data protection regulations.