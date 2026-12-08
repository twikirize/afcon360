# Property Archive & Restore API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [property.py](file://app/accommodation/models/property.py)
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
This document provides detailed API documentation for property archiving and restoration endpoints used by moderators and administrators. It covers:
- The archive endpoint that soft-deletes a property while preserving historical data.
- The restore endpoint that returns an archived property to draft state so hosts can edit and resubmit.
- Required parameters, validation rules, response behavior, and audit logging.
- State transitions between archived and draft states.
- Data retention policies and recovery procedures.
- Practical examples for bulk archival operations, compliance-related archiving, and regulatory restoration workflows.

The endpoints are implemented as form-based POST routes under the accommodation blueprint. They delegate business logic to a moderation service that enforces state machine transitions, writes audit records, and notifies property owners.

## Project Structure
The relevant implementation is split across three files:
- Route handlers define URL patterns and HTTP method constraints.
- A moderation service implements the archive and restore business logic.
- The property model defines soft-delete fields and helper methods used during lifecycle changes.

```mermaid
graph TB
Client["Client or Admin UI"] --> Routes["Accommodation Routes<br/>POST /moderate/property/{id}/archive<br/>POST /moderate/property/{id}/restore"]
Routes --> Service["ModerationService<br/>archive_property()<br/>restore_archived_property()"]
Service --> Model["Property Model<br/>soft_delete()/restore()<br/>archived_* fields"]
Service --> Audit["Audit Logging<br/>_log_action()"]
Service --> Notify["Owner Notification<br/>_send_notification()"]
```

**Diagram sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)
- [property.py:488-499](file://app/accommodation/models/property.py#L488-L499)

**Section sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)
- [property.py:290-295](file://app/accommodation/models/property.py#L290-L295)
- [property.py:488-499](file://app/accommodation/models/property.py#L488-L499)

## Core Components
- POST /moderate/property/{property_id}/archive
  - Purpose: Soft-delete a property by transitioning it to archived status.
  - Authentication: Requires login and one of admin, moderator, owner, or accommodation_admin roles.
  - Request body: Form fields reason (required) and notes (optional).
  - Behavior: Validates existence, checks transition validity, sets archived metadata, logs action, commits transaction, and notifies owner.
  - Response: Redirects to the admin properties page with flash messages indicating success or error.

- POST /moderate/property/{property_id}/restore
  - Purpose: Restore an archived property back to draft state.
  - Authentication: Same role requirements as archive.
  - Request body: Form field notes (optional).
  - Behavior: Validates existence, ensures current status is archived, validates transition to draft, clears soft-delete flags, logs action, commits transaction, and notifies owner.
  - Response: Redirects to the admin properties page with flash messages indicating success or error.

Key behaviors enforced by the moderation service:
- Existence check for the property.
- Status guard preventing duplicate archive or invalid restore.
- Transition validation via internal state machine helpers.
- Audit logging of previous and new status, moderator identity, and optional notes.
- Owner notification on successful archive or restore.

**Section sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)

## Architecture Overview
The archive and restore flows follow a consistent request-to-service pattern:
- The route handler receives the property ID and form data.
- It calls the moderation service with the moderator’s user ID.
- The service performs validation, updates the property record, logs the action, and sends notifications.
- The route redirects back to the admin properties view with user feedback.

```mermaid
sequenceDiagram
participant Client as "Admin Client"
participant Routes as "Accommodation Routes"
participant Service as "ModerationService"
participant DB as "Database"
participant Audit as "Audit Log"
participant Notify as "Notification System"
Client->>Routes : POST /moderate/property/{id}/archive {reason, notes}
Routes->>Service : archive_property(id, moderator_id, reason, notes)
Service->>DB : Load Property
Service->>Service : Validate status and transition
Service->>DB : Update status, soft-delete flags, archived metadata
Service->>Audit : _log_action(action='archived', ...)
Service->>Notify : _send_notification(type='property_archived')
Service-->>Routes : success/error
Routes-->>Client : Redirect with flash message
Client->>Routes : POST /moderate/property/{id}/restore {notes}
Routes->>Service : restore_archived_property(id, moderator_id, notes)
Service->>DB : Load Property
Service->>Service : Validate archived status and transition to draft
Service->>DB : Clear soft-delete flags, reset archived metadata
Service->>Audit : _log_action(action='restored', ...)
Service->>Notify : _send_notification(type='property_restored')
Service-->>Routes : success/error
Routes-->>Client : Redirect with flash message
```

**Diagram sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)

## Detailed Component Analysis

### Archive Endpoint
- URL: /moderate/property/{property_id}/archive
- Method: POST
- Authentication: Login required; roles admin, moderator, owner, accommodation_admin
- Request fields:
  - reason: Required string; defaults to “Archived by moderator” if missing.
  - notes: Optional string; stored in audit log.
- Validation:
  - Property must exist.
  - Property must not already be archived.
  - Transition to archived must be valid per state machine.
  - Reason must be non-empty after trimming whitespace.
- Side effects:
  - Sets status to archived.
  - Marks is_active false and is_publicly_visible false.
  - Sets is_deleted true and deleted_at timestamp.
  - Records archived_reason, archived_at, and archived_by.
  - Logs action with previous and new status.
  - Notifies owner with type property_archived.
- Response:
  - Redirects to admin properties page with success or error flash message.

```mermaid
flowchart TD
Start(["Archive Request"]) --> CheckExists["Check property exists"]
CheckExists --> Exists{"Exists?"}
Exists --> |No| ReturnError["Return error: not found"]
Exists --> |Yes| CheckStatus["Check status != archived"]
CheckStatus --> Already{"Already archived?"}
Already --> |Yes| ReturnError2["Return error: already archived"]
Already --> |No| ValidateTransition["Validate transition to archived"]
ValidateTransition --> Valid{"Valid?"}
Valid --> |No| ReturnError3["Return error: invalid transition"]
Valid --> |Yes| ValidateReason["Validate reason non-empty"]
ValidateReason --> ReasonOK{"Reason provided?"}
ReasonOK --> |No| ReturnError4["Return error: reason required"]
ReasonOK --> |Yes| UpdateRecord["Update status, soft-delete flags, archived metadata"]
UpdateRecord --> LogAction["Log action archived"]
LogAction --> Commit["Commit transaction"]
Commit --> NotifyOwner["Notify owner property_archived"]
NotifyOwner --> End(["Redirect with flash"])
```

**Diagram sources**
- [moderation_service.py:448-508](file://app/accommodation/services/moderation_service.py#L448-L508)

**Section sources**
- [routes.py:239-252](file://app/accommodation/routes.py#L239-L252)
- [moderation_service.py:448-508](file://app/accommodation/services/moderation_service.py#L448-L508)

### Restore Endpoint
- URL: /moderate/property/{property_id}/restore
- Method: POST
- Authentication: Login required; roles admin, moderator, owner, accommodation_admin
- Request fields:
  - notes: Optional string; stored in audit log.
- Validation:
  - Property must exist.
  - Current status must be archived.
  - Transition to draft must be valid per state machine.
- Side effects:
  - Sets status to draft.
  - Clears is_deleted and deleted_at.
  - Resets is_active to true.
  - Keeps is_publicly_visible false until host edits and resubmits.
  - Clears archived_reason, archived_at, and archived_by.
  - Logs action with previous and new status.
  - Notifies owner with type property_restored.
- Response:
  - Redirects to admin properties page with success or error flash message.

```mermaid
flowchart TD
Start(["Restore Request"]) --> CheckExists["Check property exists"]
CheckExists --> Exists{"Exists?"}
Exists --> |No| ReturnError["Return error: not found"]
Exists --> |Yes| CheckStatus["Check status == archived"]
CheckStatus --> IsArchived{"Is archived?"}
IsArchived --> |No| ReturnError2["Return error: only archived can be restored"]
IsArchived --> |Yes| ValidateTransition["Validate transition to draft"]
ValidateTransition --> Valid{"Valid?"}
Valid --> |No| ReturnError3["Return error: invalid transition"]
Valid --> |Yes| UpdateRecord["Set status draft, clear soft-delete flags, reset archived metadata"]
UpdateRecord --> LogAction["Log action restored"]
LogAction --> Commit["Commit transaction"]
Commit --> NotifyOwner["Notify owner property_restored"]
NotifyOwner --> End(["Redirect with flash"])
```

**Diagram sources**
- [moderation_service.py:511-566](file://app/accommodation/services/moderation_service.py#L511-L566)

**Section sources**
- [routes.py:255-269](file://app/accommodation/routes.py#L255-L269)
- [moderation_service.py:511-566](file://app/accommodation/services/moderation_service.py#L511-L566)

### Data Retention and Soft-Delete Mechanism
- Soft-delete fields:
  - is_deleted: Boolean flag marking deletion.
  - deleted_at: Timestamp when soft-deleted.
  - archived_reason: Text explaining why archived.
  - archived_at: Timestamp when archived.
  - archived_by: User ID who performed the archive.
- Model helpers:
  - soft_delete(): Sets is_deleted true, deleted_at timestamp, status archived, and is_active false.
  - restore(): Sets is_deleted false, deleted_at null, status draft, and is_active true.
- Public visibility:
  - Archived properties set is_publicly_visible false.
  - Restored properties remain not publicly visible until edited and resubmitted.

```mermaid
classDiagram
class Property {
+string status
+boolean is_active
+boolean is_publicly_visible
+boolean is_deleted
+datetime deleted_at
+text archived_reason
+datetime archived_at
+bigint archived_by
+soft_delete()
+restore()
+can_be_booked() bool
+is_publicly_viewable() bool
}
```

**Diagram sources**
- [property.py:290-295](file://app/accommodation/models/property.py#L290-L295)
- [property.py:488-499](file://app/accommodation/models/property.py#L488-L499)

**Section sources**
- [property.py:290-295](file://app/accommodation/models/property.py#L290-L295)
- [property.py:488-499](file://app/accommodation/models/property.py#L488-L499)

### State Machine Transitions
- Archive transition:
  - From any valid pre-archive state to archived.
  - Enforced by internal transition validation.
  - Prevents duplicate archive attempts.
- Restore transition:
  - Only from archived to draft.
  - Enforced by internal transition validation.
  - Ensures only archived properties can be restored.

```mermaid
stateDiagram-v2
[*] --> Draft
Draft --> Submitted : "host submits"
Submitted --> UnderReview : "automated checks pass"
UnderReview --> Approved : "moderator approves"
Approved --> Active : "readiness check passes"
Active --> Suspended : "moderator suspends"
Suspended --> Reinstated : "moderator reinstates"
Active --> Archived : "moderator archives"
UnderReview --> Archived : "moderator archives"
Submitted --> Archived : "moderator archives"
PendingReview --> Archived : "moderator archives"
NeedsInformation --> Archived : "moderator archives"
Archived --> Draft : "moderator restores"
```

[No sources needed since this diagram shows conceptual workflow, not actual code structure]

## Dependency Analysis
- Route dependencies:
  - Both endpoints depend on authentication decorators and role requirements.
  - They call ModerationService methods with moderator_id derived from current_user.id.
- Service dependencies:
  - ModerationService uses database session to load and update Property.
  - It calls internal helpers for owner lookup, action logging, and notifications.
- Model dependencies:
  - Property model includes soft-delete and archived metadata columns.
  - Helper methods support lifecycle transitions.

```mermaid
graph LR
Routes["Accommodation Routes"] --> Service["ModerationService"]
Service --> DB["Database Session"]
Service --> Model["Property Model"]
Service --> Audit["_log_action()"]
Service --> Notify["_send_notification()"]
```

**Diagram sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)

**Section sources**
- [routes.py:239-269](file://app/accommodation/routes.py#L239-L269)
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)

## Performance Considerations
- Single-row database loads and updates minimize overhead.
- Transaction commit occurs once per operation to ensure consistency.
- Notifications are sent after commit to avoid blocking the primary write path.
- Avoid chaining multiple archive/restore calls without checking status to prevent redundant work.
- For bulk operations, consider batching requests and handling rate limits at the client side.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common errors and their causes:
- Property not found:
  - Cause: Invalid or missing property_id.
  - Resolution: Verify the property exists and the ID is correct.
- Already archived:
  - Cause: Attempting to archive an already archived property.
  - Resolution: Use restore first if reprocessing is needed.
- Invalid transition:
  - Cause: State machine does not allow the requested transition.
  - Resolution: Ensure the property is in a valid pre-state before archiving or restoring.
- Missing reason:
  - Cause: Reason field empty or whitespace-only.
  - Resolution: Provide a meaningful reason string.
- Not archived:
  - Cause: Attempting to restore a non-archived property.
  - Resolution: Confirm the property status is archived before restoring.

Operational tips:
- Always include a reason for archival to maintain compliance records.
- Use notes for additional context in both archive and restore actions.
- Monitor audit logs for traceability of moderator actions.
- Notify owners promptly after archive or restore to keep them informed.

**Section sources**
- [moderation_service.py:448-566](file://app/accommodation/services/moderation_service.py#L448-L566)

## Conclusion
The archive and restore endpoints provide a robust mechanism for managing property lifecycles while preserving historical data. They enforce strict validation, maintain audit trails, and notify stakeholders. By following the documented parameters, validation rules, and state transitions, operators can perform compliant archival and restoration workflows suitable for regulatory requirements and operational needs.

[No sources needed since this section summarizes without analyzing specific files]