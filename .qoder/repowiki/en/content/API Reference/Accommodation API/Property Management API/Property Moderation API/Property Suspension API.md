# Property Suspension API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [property.py](file://app/accommodation/models/property.py)
- [listeners.py](file://app/notifications/listeners.py)
- [services.py](file://app/notifications/services.py)
- [search_service.py](file://app/accommodation/services/search_service.py)
- [native_booking_service.py](file://app/accommodation/services/native_booking_service.py)
- [1784923248542-accommodation-architecture-plan.md](file://.kilo/plans/1784923248542-accommodation-architecture-plan.md)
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
This document provides detailed API documentation for property suspension endpoints, focusing on the suspend_property operation that temporarily removes properties from public visibility while preserving data integrity. It specifies HTTP methods, URL patterns, required parameters, response behavior, state transitions, and their impact on bookings, search results, and user access. It also covers role-based access controls, mandatory reason documentation, practical workflows, automated notifications to hosts, and reinstatement procedures.

## Project Structure
The property suspension feature spans several modules:
- Routes define the moderation endpoint and enforce roles.
- Moderation service implements business logic, validation, persistence, audit logging, and notifications.
- Notification subsystem emits signals and delivers messages to hosts.
- Search and booking services respect property visibility flags.
- Architecture plan documents lifecycle states and transitions.

```mermaid
graph TB
Client["Client (Admin/Moderator UI)"] --> Route["Moderation Route<br/>POST /moderate/property/{id}/suspend"]
Route --> Service["ModerationService.suspend_property()"]
Service --> DB["Property Model<br/>status, is_active, verification_status,<br/>suspension_reason, is_publicly_visible"]
Service --> Audit["PropertyModerationHistory"]
Service --> Signal["Signal: property_suspended"]
Signal --> Listener["Notification Listener"]
Listener --> NotifSvc["NotificationService.notify_property_suspended()"]
NotifSvc --> Host["Host Notifications<br/>email, in_app"]
Search["Search Service"] -.->|"filters by is_publicly_visible"| DB
Booking["Native Booking Service"] -.->|"requires is_publicly_visible"| DB
```

**Diagram sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

**Section sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

## Core Components
- Suspend endpoint route: POST /moderate/property/{property_id}/suspend
  - Requires login and one of the roles: admin, moderator, owner, accommodation_admin.
  - Accepts form fields: reason (required), notes (optional).
  - On success, redirects with a success flash; on failure, redirects with an error flash.
- Moderation service:
  - Validates property existence and current status.
  - Enforces transition rules via _can_transition.
  - Updates property fields: status to suspended, is_active to False, verification_status to rejected, suspension_reason set to provided reason.
  - Logs action to moderation history.
  - Commits transaction.
  - Emits notification to property owner.
- Notification system:
  - Listens for property_suspended signal.
  - Sends high-priority notifications to the host via email and in-app channels.
- Visibility and search:
  - Public search filters by is_publicly_visible = True.
  - Suspended properties are not publicly visible and thus excluded from search results.
- Booking implications:
  - Native booking service requires is_publicly_visible = True for new bookings.
  - Existing bookings remain intact; suspension does not delete or cancel them.

**Section sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

## Architecture Overview
The suspension workflow integrates routing, business logic, persistence, auditing, and notifications. The sequence below shows the end-to-end flow from client request to host notification.

```mermaid
sequenceDiagram
participant Client as "Admin/Moderator UI"
participant Route as "Moderation Route"
participant Service as "ModerationService"
participant DB as "Property Model"
participant Audit as "Moderation History"
participant Signal as "property_suspended Signal"
participant Listener as "Notification Listener"
participant Notif as "NotificationService"
Client->>Route : POST /moderate/property/{id}/suspend {reason, notes}
Route->>Service : suspend_property(id, user.id, reason, notes)
Service->>DB : Load property by id
Service->>Service : Validate status and transition
Service->>DB : Update status=suspended, is_active=False,<br/>verification_status=rejected, suspension_reason=reason
Service->>Audit : Log action (suspended)
Service->>DB : Commit transaction
Service->>Signal : Emit property_suspended(property, reason)
Signal->>Listener : Notify listener
Listener->>Notif : notify_property_suspended(property, reason)
Notif-->>Client : Host receives email/in_app notification
```

**Diagram sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)

## Detailed Component Analysis

### Suspend Endpoint Specification
- Method: POST
- URL pattern: /moderate/property/{property_id}/suspend
- Authentication: Required (login_required)
- Roles: admin, moderator, owner, accommodation_admin
- Request body (form-encoded):
  - reason: string, required. Mandatory reason documentation for compliance and audit trail.
  - notes: string, optional. Additional context for moderators.
- Response behavior:
  - Success: Redirect to admin properties page with a success flash message.
  - Failure: Redirect to admin properties page with an error flash message containing the service-provided error text.

Practical example:
- Submitting a POST request with reason="Policy violation" and notes="Duplicate listing detected" will suspend the property if it is currently active/published/approved and passes transition checks.

**Section sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)

### Business Logic and State Machine
- Validation:
  - Property must exist.
  - Current status must be one of active, published, approved.
  - Transition to suspended must be allowed by _can_transition.
- State changes:
  - status → suspended
  - is_active → False
  - verification_status → rejected
  - suspension_reason ← reason
- Audit:
  - A moderation history entry records action, previous/new status, moderator, reason, and notes.
- Persistence:
  - Transaction commit ensures atomicity of all updates.
- Notifications:
  - Owner receives a high-priority notification indicating suspension and reason.

```mermaid
flowchart TD
Start(["Suspend Entry"]) --> FindProp["Find Property by ID"]
FindProp --> Exists{"Property exists?"}
Exists --> |No| ErrNotFound["Return 'Property not found'"]
Exists --> |Yes| CheckStatus["Check current status in {active,published,approved}"]
CheckStatus --> StatusOK{"Valid status?"}
StatusOK --> |No| ErrStatus["Return invalid status error"]
StatusOK --> |Yes| CanTrans["_can_transition(target='suspended')"]
CanTrans --> TransOK{"Transition valid?"}
TransOK --> |No| ErrTrans["Return transition error"]
TransOK --> |Yes| Update["Set status=suspended,<br/>is_active=False,<br/>verification_status=rejected,<br/>suspension_reason=reason"]
Update --> Log["Log moderation history"]
Log --> Commit["Commit transaction"]
Commit --> Notify["Emit property_suspended signal"]
Notify --> End(["Done"])
ErrNotFound --> End
ErrStatus --> End
ErrTrans --> End
```

**Diagram sources**
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)

**Section sources**
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)

### Impact on Search Results and User Access
- Search results:
  - Public search queries filter by is_publicly_visible = True.
  - Suspended properties are not publicly visible and therefore do not appear in search results.
- User access:
  - Direct detail pages and booking flows check is_publicly_visible before allowing interactions.
  - Existing bookings remain unaffected; suspension does not alter booking records.

```mermaid
flowchart TD
SearchReq["Public Search Request"] --> Filter["Filter Properties where is_publicly_visible=True"]
Filter --> Results["Return only visible properties"]
DetailReq["Detail Page Request"] --> CheckVisible["Check is_publicly_visible"]
CheckVisible --> |True| Show["Show property details"]
CheckVisible --> |False| Hide["Hide property from public view"]
BookingReq["New Booking Request"] --> Bookable["Check is_publicly_visible and can_be_booked"]
Bookable --> |True| Allow["Allow booking"]
Bookable --> |False| Deny["Deny booking"]
```

**Diagram sources**
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

**Section sources**
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

### Automated Notifications to Hosts
- Signal emission:
  - After committing the suspension, the service emits a property_suspended signal carrying the property and reason.
- Listener handling:
  - The notification listener subscribes to property_suspended and invokes NotificationService.notify_property_suspended.
- Delivery:
  - High-priority notifications are sent to the host via email and in_app channels, including the property title and reason.

```mermaid
sequenceDiagram
participant Service as "ModerationService"
participant Signal as "property_suspended"
participant Listener as "Notification Listener"
participant Notif as "NotificationService"
participant Host as "Host"
Service->>Signal : Emit property_suspended(property, reason)
Signal->>Listener : Dispatch event
Listener->>Notif : notify_property_suspended(property, reason)
Notif-->>Host : Email + In-app notification
```

**Diagram sources**
- [moderation_service.py:383-391](file://app/accommodation/services/moderation_service.py#L383-L391)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)

**Section sources**
- [moderation_service.py:383-391](file://app/accommodation/services/moderation_service.py#L383-L391)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)

### Reinstatement Procedures
- Endpoint: POST /moderate/property/{property_id}/reinstate
- Behavior:
  - Only applies to properties currently in suspended status.
  - Updates status to pending_review, sets is_active to True, resets verification_status to pending, clears suspension_reason.
  - Logs action as reinstated and notifies the owner that the property is under review.

```mermaid
flowchart TD
Start(["Reinstate Entry"]) --> FindProp["Find Property by ID"]
FindProp --> Exists{"Property exists?"}
Exists --> |No| ErrNotFound["Return 'Property not found'"]
Exists --> |Yes| CheckStatus["Check status == suspended"]
CheckStatus --> StatusOK{"Valid status?"}
StatusOK --> |No| ErrStatus["Return invalid status error"]
StatusOK --> |Yes| CanTrans["_can_transition(target='pending_review')"]
CanTrans --> TransOK{"Transition valid?"}
TransOK --> |No| ErrTrans["Return transition error"]
TransOK --> |Yes| Update["Set status=pending_review,<br/>is_active=True,<br/>verification_status=pending,<br/>suspension_reason=None"]
Update --> Log["Log moderation history"]
Log --> Commit["Commit transaction"]
Commit --> Notify["Notify owner: under review"]
Notify --> End(["Done"])
ErrNotFound --> End
ErrStatus --> End
ErrTrans --> End
```

**Diagram sources**
- [moderation_service.py:397-445](file://app/accommodation/services/moderation_service.py#L397-L445)

**Section sources**
- [moderation_service.py:397-445](file://app/accommodation/services/moderation_service.py#L397-L445)

### Practical Workflows
- Suspend workflow:
  - Admin/moderator submits POST /moderate/property/{id}/suspend with reason and optional notes.
  - System validates and suspends the property, hides it from public search, and notifies the host.
  - Existing bookings remain intact.
- Reinstatement workflow:
  - Admin/moderator submits POST /moderate/property/{id}/reinstate.
  - System moves property back to pending_review, re-enables activity flag, and notifies the host.

[No sources needed since this section summarizes previously analyzed files]

## Dependency Analysis
The following diagram maps key dependencies between components involved in suspension and reinstatement.

```mermaid
graph TB
Route["Routes<br/>accommodation/route.py"] --> Service["ModerationService<br/>services/moderation_service.py"]
Service --> Model["Property Model<br/>models/property.py"]
Service --> Audit["Moderation History"]
Service --> Signal["property_suspended Signal"]
Signal --> Listener["Notification Listener<br/>notifications/listeners.py"]
Listener --> NotifSvc["NotificationService<br/>notifications/services.py"]
Search["Search Service<br/>services/search_service.py"] --> Model
Booking["Native Booking Service<br/>services/native_booking_service.py"] --> Model
```

**Diagram sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

**Section sources**
- [routes.py:213-224](file://app/accommodation/routes.py#L213-L224)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [property.py:256](file://app/accommodation/models/property.py#L256)
- [listeners.py:174-181](file://app/notifications/listeners.py#L174-L181)
- [services.py:1522-1531](file://app/notifications/services.py#L1522-L1531)
- [search_service.py:96](file://app/accommodation/services/search_service.py#L96)
- [native_booking_service.py:157](file://app/accommodation/services/native_booking_service.py#L157)

## Performance Considerations
- Database operations are wrapped in a single transaction to ensure consistency during suspension.
- Notification delivery is decoupled via signals and listeners, minimizing request latency.
- Search filtering uses a boolean flag (is_publicly_visible), which is efficient for query performance.
- Avoid excessive logging in hot paths; keep audit entries concise and structured.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Property not found:
  - Ensure the property_id exists and is accessible to the authenticated user’s role.
- Invalid status for suspension:
  - Only properties in active, published, or approved statuses can be suspended. Verify current status before attempting suspension.
- Transition not allowed:
  - The target status must be permitted by the state machine. Review VALID_TRANSITIONS and current status.
- Missing reason:
  - Reason is mandatory for suspension. Provide a clear, documented reason to satisfy compliance requirements.
- Notification failures:
  - If host notifications fail, check notification service configuration and channel availability. Errors are logged but do not block suspension.

**Section sources**
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)

## Conclusion
The property suspension API provides a robust mechanism to temporarily remove properties from public visibility while preserving data integrity. It enforces strict role-based access, requires mandatory reason documentation, and integrates seamlessly with search and booking systems through visibility flags. Automated notifications keep hosts informed, and reinstatement procedures allow controlled re-entry into the review pipeline.

[No sources needed since this section summarizes without analyzing specific files]