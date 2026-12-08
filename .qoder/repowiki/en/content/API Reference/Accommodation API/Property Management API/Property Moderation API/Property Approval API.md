# Property Approval API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [property.py](file://app/accommodation/models/property.py)
- [moderation.py](file://app/accommodation/models/moderation.py)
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
This document provides detailed API documentation for the property approval endpoint that transitions a property from pending_review to approved and sets verification fields accordingly. It covers HTTP methods, URL patterns, required parameters, response behavior, state machine transitions, role-based access controls, audit trail generation, and notification triggers when properties become publicly visible.

## Project Structure
The property approval flow is implemented across:
- Route handler for moderation actions
- Moderation service implementing business logic and side effects
- Property model defining status and verification fields
- Moderation history model capturing audit trails

```mermaid
graph TB
Client["Client"] --> Route["Moderate Approve Route<br/>POST /moderate/property/{property_id}/approve"]
Route --> Service["ModerationService.approve_property()"]
Service --> Model["Property (status, verification fields)"]
Service --> History["PropertyModerationHistory (audit trail)"]
Service --> Notify["NotificationService (owner notification)"]
```

**Diagram sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

**Section sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

## Core Components
- Route: POST /moderate/property/{property_id}/approve
  - Requires login and one of roles: admin, moderator, owner, accommodation_admin
  - Accepts form field notes
  - Calls ModerationService.approve_property(property_id, current_user.id, notes)
  - Redirects with flash messages on success or error

- ModerationService.approve_property
  - Validates property existence and reviewable states
  - Enforces valid transition to approved
  - Updates status, verification flags, timestamps, and verifier identity
  - Creates audit trail entry
  - Sends notification to property owner

- Property model
  - Status enum includes pending_review, under_review, submitted, approved, published, active, suspended, archived
  - Verification status enum includes unverified, pending, verified, rejected
  - Fields updated by approval include is_verified, verification_status, verified_at, verified_by

- Moderation history model
  - Records action, previous/new status, reason, moderated_by, notes

**Section sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

## Architecture Overview
The approval workflow integrates route-level authorization, service-level validation and mutation, and side effects like notifications and audit logging.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Moderate Approve Route"
participant Service as "ModerationService"
participant DB as "Property Model"
participant Audit as "Moderation History"
participant Notify as "NotificationService"
Client->>Route : POST /moderate/property/{id}/approve {notes}
Route->>Route : @login_required + @require_role(admin|moderator|owner|accommodation_admin)
Route->>Service : approve_property(id, user_id, notes)
Service->>DB : Load Property
Service->>Service : Validate reviewable states and transition
Service->>DB : Update status=approved, verification fields
Service->>Audit : Create audit record
Service->>Notify : Send property_approved to owner
Service-->>Route : (success, None)
Route-->>Client : Redirect with flash message
```

**Diagram sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

## Detailed Component Analysis

### Endpoint Specification
- Method: POST
- URL: /moderate/property/{property_id}/approve
- Authentication: Required (login)
- Authorization: Roles admin, moderator, owner, accommodation_admin
- Request body: Form-encoded data including notes field
- Behavior:
  - Validates property exists and is in a reviewable state
  - Transitions status to approved
  - Sets verification fields (is_verified, verification_status, verified_at, verified_by)
  - Creates an audit trail entry
  - Notifies the property owner
  - Redirects to admin properties page with flash messages

**Section sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)

### State Machine Transition
- Allowed source states for approval: pending_review, under_review, submitted
- Target state: approved
- Side effects:
  - is_verified = True
  - verification_status = verified
  - verified_at = current UTC time
  - verified_by = moderator id
  - Audit entry created with action 'approved'
  - Notification sent to owner

```mermaid
flowchart TD
Start(["Start"]) --> CheckExists["Check property exists"]
CheckExists --> Exists{"Exists?"}
Exists --> |No| NotFound["Return error: not found"]
Exists --> |Yes| CheckState["Check reviewable states<br/>pending_review/under_review/submitted"]
CheckState --> Valid{"Valid state?"}
Valid --> |No| InvalidState["Return error: invalid state"]
Valid --> |Yes| Transition["Set status=approved<br/>verification fields updated"]
Transition --> Audit["Create audit record"]
Audit --> Notify["Send notification to owner"]
Notify --> End(["End"])
NotFound --> End
InvalidState --> End
```

**Diagram sources**
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)

### Role-Based Access Controls
- The route enforces login and requires at least one of the following roles:
  - admin
  - moderator
  - owner
  - accommodation_admin
- These roles are checked before invoking the service method.

**Section sources**
- [routes.py:126-136](file://app/accommodation/routes.py#L126-L136)

### Audit Trail Generation
- On successful approval, a moderation history record is created with:
  - property_id
  - action = 'approved'
  - previous_status
  - new_status = 'approved'
  - moderated_by = moderator id
  - notes = provided notes

**Section sources**
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

### Notification Triggers
- After approval, the system sends a notification to the property owner:
  - Type: property_approved
  - Title: Property Approved
  - Message: Indicates approval and instructs to publish to make it live
- Notifications are delivered via configured channels (email, sms, in_app).

**Section sources**
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)

### Visibility Changes and Public Publication
- Approval alone does not make the property publicly visible; it sets status to approved and verification fields.
- To become publicly visible, the property must be published:
  - Status changes to published
  - is_publicly_visible set to True
  - is_active set to True
  - published_at timestamp recorded
  - Owner notified that the property is now live

```mermaid
flowchart TD
Approve["Approve (status=approved)"] --> Publish["Publish (status=published)"]
Publish --> Visible["is_publicly_visible=True<br/>is_active=True<br/>published_at set"]
Visible --> NotifyOwner["Notify owner: property is live"]
```

**Diagram sources**
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)

**Section sources**
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)

### Practical Examples
- Approval workflow:
  - Submit a property in pending_review
  - Call POST /moderate/property/{id}/approve with notes
  - System updates status to approved, sets verification fields, logs audit, notifies owner
- Publication workflow:
  - Once approved, call POST /moderate/property/{id}/publish
  - System checks readiness, updates status to published, sets visibility flags, logs audit, notifies owner

**Section sources**
- [routes.py:126-148](file://app/accommodation/routes.py#L126-L148)
- [moderation_service.py:131-240](file://app/accommodation/services/moderation_service.py#L131-L240)

## Dependency Analysis
- Route depends on:
  - Authentication and role decorators
  - ModerationService for business logic
- ModerationService depends on:
  - Property model for state and verification fields
  - Moderation history model for audit trail
  - NotificationService for owner notifications
- Property model defines:
  - Status enum values and constraints
  - Verification status enum values and constraints

```mermaid
classDiagram
class ModerationService {
+approve_property(property_id, moderator_id, notes) Tuple[bool, str]
+publish_property(property_id, moderator_id, notes) Tuple[bool, str]
+_log_action(...)
+_send_notification(...)
}
class Property {
+status : string
+is_verified : boolean
+verification_status : string
+verified_at : datetime
+verified_by : int
}
class PropertyModerationHistory {
+property_id : int
+action : string
+previous_status : string
+new_status : string
+reason : string
+moderated_by : int
+notes : string
}
ModerationService --> Property : "updates"
ModerationService --> PropertyModerationHistory : "creates"
```

**Diagram sources**
- [moderation_service.py:131-240](file://app/accommodation/services/moderation_service.py#L131-L240)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

**Section sources**
- [moderation_service.py:131-240](file://app/accommodation/services/moderation_service.py#L131-L240)
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

## Performance Considerations
- Validation and transition checks are lightweight and operate on single-row loads.
- Audit logging and notifications are synchronous within the request; ensure notification delivery is robust and non-blocking where possible.
- Avoid excessive queries by loading only necessary fields and leveraging indexes defined on status and verification fields.

## Troubleshooting Guide
- Common errors:
  - Property not found: Ensure property_id exists and is accessible.
  - Invalid state: Confirm property is in pending_review, under_review, or submitted before approving.
  - Unauthorized: Verify current user has one of the required roles.
- Debugging steps:
  - Inspect moderation history entries for the property to confirm actions and reasons.
  - Check notification logs to verify owner notifications were sent.
  - Review property fields after approval to ensure verification flags and timestamps are set correctly.

**Section sources**
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [moderation.py:5-18](file://app/accommodation/models/moderation.py#L5-L18)

## Conclusion
The property approval endpoint provides a secure, auditable, and notification-enabled mechanism to transition properties from pending_review to approved. It enforces role-based access, validates state transitions, updates verification fields, and records comprehensive audit trails. Publication is a separate step that makes properties publicly visible and triggers additional notifications.