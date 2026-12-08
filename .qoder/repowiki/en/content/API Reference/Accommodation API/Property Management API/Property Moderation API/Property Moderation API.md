# Property Moderation API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [property.py](file://app/accommodation/models/property.py)
- [moderation.py](file://app/accommodation/models/moderation.py)
- [moderation_queue.py](file://app/admin/admin_services/moderation_queue.py)
- [moderation.py](file://app/admin/models/moderation.py)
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
This document provides comprehensive API documentation for property moderation endpoints in the accommodation module. It covers the complete moderation workflow including approve, reject, request changes, suspend, reinstate, archive, and restore operations. For each endpoint, it specifies HTTP methods, URL patterns, required parameters (reason, notes), and response formats. It also details state transitions in the property status machine, how moderation actions affect visibility and booking availability, role-based access controls, practical workflows, audit trail generation, notification triggers, bulk moderation considerations, and moderation history tracking.

## Project Structure
The property moderation system is implemented across several modules:
- Routes define HTTP endpoints for moderation actions and admin views.
- A dedicated service encapsulates business logic, validation, notifications, and audit logging.
- Models define the property entity and moderation history.
- An enterprise queue system supports scalable moderation with priority handling and SLA monitoring.

```mermaid
graph TB
subgraph "Accommodation Module"
R["Routes<br/>Moderation Endpoints"]
S["Service<br/>ModerationService"]
M1["Property Model"]
M2["Moderation History Model"]
end
subgraph "Admin Queue System"
Q["ModerationQueue<br/>Priority & SLA"]
CM["ContentFlag / Submission Models"]
end
R --> S
S --> M1
S --> M2
R --> M1
R --> M2
Q --> CM
```

**Diagram sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:14-127](file://app/accommodation/services/moderation_service.py#L14-L127)
- [property.py:61-137](file://app/accommodation/models/property.py#L61-L137)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)
- [moderation.py:68-170](file://app/admin/models/moderation.py#L68-L170)

**Section sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:14-127](file://app/accommodation/services/moderation_service.py#L14-L127)
- [property.py:61-137](file://app/accommodation/models/property.py#L61-L137)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)
- [moderation.py:68-170](file://app/admin/models/moderation.py#L68-L170)

## Core Components
- ModerationService: Centralizes all moderation actions, validates transitions, updates property fields, logs audit history, and sends notifications to owners.
- Property model: Holds status, verification flags, visibility, and archive metadata used by moderation flows.
- ModerationHistory model: Records every moderation action with previous/new status, reason, moderator, and notes.
- Admin routes: Provide HTTP endpoints for moderation actions and admin views, enforcing roles and redirecting on success/failure.
- Enterprise moderation queue: Supports prioritized processing, SLA monitoring, auto-moderation, and load balancing for large-scale moderation workloads.

Key responsibilities:
- Validate current status and allowed transitions.
- Update property fields (status, visibility, active flags).
- Persist audit entries.
- Notify owners via email/SMS/in-app channels.
- Expose query helpers for pending counts and history retrieval.

**Section sources**
- [moderation_service.py:14-127](file://app/accommodation/services/moderation_service.py#L14-L127)
- [property.py:248-295](file://app/accommodation/models/property.py#L248-L295)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)

## Architecture Overview
The moderation architecture follows a layered approach:
- HTTP layer (Flask routes) handles authentication, authorization, and form parsing.
- Service layer enforces business rules, performs DB updates, and triggers notifications.
- Data layer persists property states and moderation history.
- Optional queue layer integrates with enterprise moderation queues for high-volume scenarios.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Accommodation Routes"
participant Service as "ModerationService"
participant DB as "Property + History"
participant Notify as "NotificationService"
Client->>Route : POST /moderate/property/{id}/approve
Route->>Service : approve_property(id, moderator_id, notes)
Service->>DB : Validate transition + update status
Service->>DB : Log moderation history
Service->>Notify : Send owner notification
DB-->>Service : Commit result
Service-->>Route : Success/Failure
Route-->>Client : Redirect with flash message
```

**Diagram sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)

## Detailed Component Analysis

### HTTP Endpoints and Workflows
All moderation endpoints are protected by login and role checks. Required parameters include reason and/or notes depending on the action. Responses are redirects with flash messages indicating success or error.

- Approve
  - Method: POST
  - URL: /moderate/property/{property_id}/approve
  - Parameters: notes (optional)
  - Behavior: Moves property to approved; sets verification flags; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Reject
  - Method: POST
  - URL: /moderate/property/{property_id}/reject
  - Parameters: reason (required), notes (optional)
  - Behavior: Moves property to draft; sets verification_status to rejected; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Request Changes
  - Method: POST
  - URL: /moderate/property/{property_id}/request-changes
  - Parameters: changes (required), notes (optional)
  - Behavior: Moves property to needs_information; stores moderation_notes; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Suspend
  - Method: POST
  - URL: /moderate/property/{property_id}/suspend
  - Parameters: reason (required), notes (optional)
  - Behavior: Moves property to suspended; sets is_active=False; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Reinstate
  - Method: POST
  - URL: /moderate/property/{property_id}/reinstate
  - Parameters: notes (optional)
  - Behavior: Moves property from suspended to pending_review; clears suspension_reason; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Archive
  - Method: POST
  - URL: /moderate/property/{property_id}/archive
  - Parameters: reason (required), notes (optional)
  - Behavior: Soft-deletes property; sets archived_reason/timestamps; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Restore
  - Method: POST
  - URL: /moderate/property/{property_id}/restore
  - Parameters: notes (optional)
  - Behavior: Restores archived property to draft; clears soft-delete flags; logs action; notifies owner.
  - Role: admin, moderator, owner, accommodation_admin

- Host Publish
  - Method: POST
  - URL: /host/property/{property_id}/publish
  - Parameters: none (notes set internally)
  - Behavior: Host publishes an approved property; sets published_at; logs action; notifies owner.
  - Role: host (owner of the property)

Notes:
- All moderation endpoints require login and one of the specified roles.
- Flash messages provide user feedback; errors are returned via redirection.
- Audit trails are created for every action via moderation history.

**Section sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:131-566](file://app/accommodation/services/moderation_service.py#L131-L566)

### State Machine and Transitions
The property status machine defines valid transitions and display names. Actions enforce these rules and update related fields such as visibility and activity.

Valid transitions:
- draft → submitted, archived
- submitted → under_review, approved, needs_information, rejected, archived
- pending_review → under_review, approved, needs_information, rejected, archived
- under_review → approved, needs_information, rejected, archived
- approved → published, suspended, archived
- needs_information → submitted, archived
- published → suspended, archived
- active → suspended, archived
- suspended → pending_review, archived
- archived → draft

Visibility and booking impact:
- Approved properties are verified but not publicly visible until published.
- Published properties become publicly visible and active, enabling bookings.
- Suspended properties are inactive and not visible; bookings are blocked.
- Archived properties are soft-deleted and hidden; they can be restored to draft.

```mermaid
flowchart TD
Start([Start]) --> Draft["draft"]
Draft --> Submitted["submitted"]
Submitted --> UnderReview["under_review"]
UnderReview --> Approved["approved"]
Approved --> Published["published"]
Approved --> Suspended["suspended"]
Published --> Suspended
Suspended --> PendingReview["pending_review"]
PendingReview --> UnderReview
UnderReview --> NeedsInfo["needs_information"]
NeedsInfo --> Submitted
Any["Any non-archived"] --> Archived["archived"]
Archived --> Draft
```

**Diagram sources**
- [moderation_service.py:20-47](file://app/accommodation/services/moderation_service.py#L20-L47)
- [property.py:61-137](file://app/accommodation/models/property.py#L61-L137)

**Section sources**
- [moderation_service.py:20-47](file://app/accommodation/services/moderation_service.py#L20-L47)
- [property.py:248-295](file://app/accommodation/models/property.py#L248-L295)

### Audit Trail and Notifications
Every moderation action creates a moderation history record capturing:
- Action type (approved, rejected, changes_requested, suspended, reinstated, archived, restored, published)
- Previous and new status
- Reason and notes
- Moderator ID

Notifications are sent to the property owner via multiple channels (email, SMS, in-app) with contextual titles and messages. Errors in notification delivery are logged without failing the moderation transaction.

```mermaid
classDiagram
class Property {
+string status
+boolean is_publicly_visible
+boolean is_active
+string verification_status
+datetime verified_at
+text verification_notes
+text moderation_notes
+text suspension_reason
+text archived_reason
+datetime archived_at
+int archived_by
}
class PropertyModerationHistory {
+int property_id
+string action
+string previous_status
+string new_status
+text reason
+int moderated_by
+text notes
}
class ModerationService {
+approve_property()
+reject_property()
+request_changes()
+suspend_property()
+reinstate_property()
+archive_property()
+restore_archived_property()
+get_moderation_history()
}
PropertyModerationHistory --> Property : "links to"
ModerationService --> Property : "updates"
ModerationService --> PropertyModerationHistory : "creates"
```

**Diagram sources**
- [property.py:248-295](file://app/accommodation/models/property.py#L248-L295)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [moderation_service.py:84-127](file://app/accommodation/services/moderation_service.py#L84-L127)

**Section sources**
- [moderation_service.py:84-127](file://app/accommodation/services/moderation_service.py#L84-L127)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)

### Practical Moderation Workflows
- Approve then Publish:
  - Moderator approves a submitted/under_review/pending_review property.
  - Owner or moderator publishes the approved property to make it live.
  - Property becomes publicly visible and available for bookings.

- Request Changes:
  - Moderator requests changes; property moves to needs_information.
  - Owner updates listing and resubmits for review.

- Suspend and Reinstate:
  - Moderator suspends an active/published/approved property due to policy violations.
  - Later, moderator reinstates the property back to pending_review for re-evaluation.

- Archive and Restore:
  - Moderator archives a property with a reason; property is soft-deleted and hidden.
  - Moderator restores the property to draft so the owner can edit and resubmit.

Audit trail and notifications ensure transparency and accountability throughout each workflow.

**Section sources**
- [moderation_service.py:131-566](file://app/accommodation/services/moderation_service.py#L131-L566)
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)

### Bulk Moderation Operations
Bulk moderation is not directly exposed by the accommodation moderation endpoints. However, the enterprise moderation queue supports scalable moderation workflows:
- Priority-based queuing with risk scoring and SLA thresholds.
- Auto-processing for high-confidence AI detections.
- Load balancing across teams and moderators.

For bulk operations, integrate with the unified moderation queue and use its APIs to process multiple items efficiently.

**Section sources**
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)
- [moderation.py:68-170](file://app/admin/models/moderation.py#L68-L170)

### Moderation History Tracking
Moderation history is tracked per property and includes timestamps, actions, statuses, reasons, and moderator IDs. Query methods allow retrieving full history for auditing and reporting.

**Section sources**
- [moderation_service.py:592-596](file://app/accommodation/services/moderation_service.py#L592-L596)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)

## Dependency Analysis
The moderation system depends on:
- Flask routes for HTTP handling and role enforcement.
- ModerationService for business logic and side effects.
- Property and ModerationHistory models for persistence.
- NotificationService for owner alerts.
- Optional enterprise queue for high-volume moderation.

```mermaid
graph LR
Routes["Accommodation Routes"] --> Service["ModerationService"]
Service --> PropertyModel["Property Model"]
Service --> HistoryModel["ModerationHistory Model"]
Service --> Notify["NotificationService"]
Routes --> PropertyModel
Routes --> HistoryModel
Queue["ModerationQueue"] --> Flags["ContentFlag / Submission Models"]
```

**Diagram sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:14-127](file://app/accommodation/services/moderation_service.py#L14-L127)
- [property.py:248-295](file://app/accommodation/models/property.py#L248-L295)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)
- [moderation.py:68-170](file://app/admin/models/moderation.py#L68-L170)

**Section sources**
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)
- [moderation_service.py:14-127](file://app/accommodation/services/moderation_service.py#L14-L127)
- [property.py:248-295](file://app/accommodation/models/property.py#L248-L295)
- [moderation.py:5-17](file://app/accommodation/models/moderation.py#L5-L17)
- [moderation_queue.py:47-185](file://app/admin/admin_services/moderation_queue.py#L47-L185)
- [moderation.py:68-170](file://app/admin/models/moderation.py#L68-L170)

## Performance Considerations
- Use pagination for moderation queries to avoid heavy loads.
- Leverage indexes on status, visibility, and verification fields for efficient filtering.
- Offload notifications to async channels where possible to reduce request latency.
- Integrate with the enterprise queue for high-volume moderation to distribute workload and enforce SLAs.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid transition: Ensure the property is in a reviewable state before approving/rejecting/requesting changes.
- Missing reason: Archive requires a reason; provide a meaningful explanation.
- Visibility not updating: Confirm publish action sets is_publicly_visible and is_active.
- Notification failures: Check notification service configuration and log errors without blocking moderation.

**Section sources**
- [moderation_service.py:131-566](file://app/accommodation/services/moderation_service.py#L131-L566)
- [routes.py:150-269](file://app/accommodation/routes.py#L150-L269)

## Conclusion
The property moderation API provides a robust, auditable, and secure workflow for managing accommodation listings. It enforces strict state transitions, maintains comprehensive audit trails, and ensures appropriate visibility and booking availability. Role-based access controls protect sensitive operations, while optional enterprise queue integration supports scalable moderation at platform scale.

[No sources needed since this section summarizes without analyzing specific files]