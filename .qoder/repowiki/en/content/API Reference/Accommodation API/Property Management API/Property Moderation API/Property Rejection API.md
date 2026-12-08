# Property Rejection API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [decorators.py](file://app/auth/decorators.py)
- [property.py](file://app/accommodation/models/property.py)
- [moderation.py](file://app/accommodation/models/moderation.py)
- [properties.html](file://templates/accommodation/admin/properties.html)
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
This document provides detailed API documentation for the property rejection workflow used by moderators and administrators. It focuses on the endpoint that rejects a property, explains how it transitions the property state, documents required inputs and responses, and clarifies role-based access controls. It also describes the effects of rejection on booking availability and public visibility, host notifications, and audit trail behavior for compliance.

The rejection endpoint is implemented as a form-backed route that delegates to a moderation service. The service enforces state machine rules, persists audit history, and notifies the property owner.

## Project Structure
Property moderation endpoints are registered under the accommodation blueprint. The reject endpoint is defined in the accommodation routes file and uses a shared moderation service for business logic. Role checks are enforced through decorators from the authentication module. Templates provide UI actions that submit POST requests to these endpoints.

```mermaid
graph TB
Client["Moderator or Admin Client"] --> Route["Accommodation Reject Route<br/>POST /moderate/property/{id}/reject"]
Route --> Service["ModerationService.reject_property()"]
Service --> DB["Property and Moderation History"]
Service --> Notify["NotificationService.send()"]
Route --> Redirect["Redirect to Admin Properties Page"]
```

**Diagram sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)

## Core Components
- Endpoint: `POST /moderate/property/{property_id}/reject`
- Handler: `moderate_property_reject` in the accommodation routes
- Business logic: `ModerationService.reject_property`
- Access control: `@login_required` and `@require_role('admin', 'moderator', 'owner', 'accommodation_admin')`
- Audit trail: `PropertyModerationHistory` records action, previous/new status, moderator, reason, and notes
- Host notification: `NotificationService.send` with type `property_rejected`

Key behaviors:
- Only properties in reviewable states can be rejected.
- Rejection sets the property status to draft and verification status to rejected.
- A mandatory reason is captured; notes are optional.
- An audit record is created before committing changes.
- The owner receives a rejection notification.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:84-104](file://app/accommodation/services/moderation_service.py#L84-L104)
- [moderation_service.py:107-126](file://app/accommodation/services/moderation_service.py#L107-L126)

## Architecture Overview
The rejection flow integrates routing, authorization, service logic, persistence, and notifications.

```mermaid
sequenceDiagram
participant Moderator as "Moderator UI"
participant Route as "Accommodation Reject Route"
participant Auth as "Auth Decorators"
participant Service as "ModerationService"
participant DB as "Property + Moderation History"
participant Notify as "NotificationService"
Moderator->>Route : POST /moderate/property/{id}/reject (reason, notes)
Route->>Auth : @login_required + @require_role(...)
Auth-->>Route : Authorized
Route->>Service : reject_property(id, user_id, reason, notes)
Service->>DB : Load Property
Service->>Service : Validate transition to rejected/draft
Service->>DB : Update status=_draft_, verification_status=_rejected_
Service->>DB : Create PropertyModerationHistory
Service->>Notify : Send property_rejected notification
Notify-->>Service : Acknowledge
Service-->>Route : success/error
Route-->>Moderator : Flash message + redirect to admin properties
```

**Diagram sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [decorators.py:689-712](file://app/auth/decorators.py#L689-L712)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:84-104](file://app/accommodation/services/moderation_service.py#L84-L104)
- [moderation_service.py:107-126](file://app/accommodation/services/moderation_service.py#L107-L126)

## Detailed Component Analysis

### HTTP Endpoint Specification
- Method: POST
- URL pattern: `/moderate/property/{property_id}/reject`
- Authentication: Required (`@login_required`)
- Authorization: Requires one of the roles `admin`, `moderator`, `owner`, or `accommodation_admin`
- Request body: Form-encoded fields
  - `reason`: Required string explaining why the property is rejected
  - `notes`: Optional string for additional context
- Response:
  - Success: Flash message “Property rejected.” and redirect to the admin properties page
  - Failure: Flash message with error details and redirect to the admin properties page

Notes:
- The endpoint does not return JSON; it returns an HTML redirect after flashing a message.
- The handler reads `reason` and `notes` from the request form.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)

### State Machine Transition
Rejection enforces strict state transitions:
- Allowed source states: `pending_review`, `under_review`, `submitted`
- Target state: `draft`
- Verification status: set to `rejected`
- Additional fields:
  - `verification_notes` stores the rejection reason
  - Audit entry records action `rejected`, previous/new status, moderator ID, reason, and notes

Transition validation prevents invalid operations such as rejecting already published or archived properties.

```mermaid
flowchart TD
Start(["Reject Request"]) --> Load["Load Property by ID"]
Load --> Exists{"Property exists?"}
Exists -- No --> Error["Return error: Property not found."]
Exists -- Yes --> CheckState{"Status in {pending_review, under_review, submitted}?"}
CheckState -- No --> ErrorState["Return error: Only reviewable properties can be rejected."]
CheckState -- Yes --> Validate["Validate transition to rejected/draft"]
Validate --> Valid{"Valid transition?"}
Valid -- No --> ErrorTrans["Return error: Invalid transition."]
Valid -- Yes --> Update["Set status=draft, verification_status=rejected,<br/>verification_notes=reason"]
Update --> Audit["Create PropertyModerationHistory"]
Audit --> Commit["Commit transaction"]
Commit --> Notify["Send property_rejected notification to owner"]
Notify --> Done(["Success: Redirect to admin properties"])
Error --> Done
ErrorState --> Done
ErrorTrans --> Done
```

**Diagram sources**
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)

### Role-Based Access Controls
Access is controlled by decorators:
- `@login_required` ensures the caller is authenticated
- `@require_role('admin', 'moderator', 'owner', 'accommodation_admin')` restricts the action to authorized roles

The decorator implementation validates global roles and aborts with a flash message and redirect if unauthorized.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [decorators.py:689-712](file://app/auth/decorators.py#L689-L712)

### Mandatory Reason Requirements
- The `reason` field is read from the form and persisted into `verification_notes`.
- The service requires the property to be in a reviewable state before allowing rejection.
- While the route does not perform explicit server-side validation of empty reasons, the business logic expects a reason to be present for meaningful audit and notification content.

For compliance, always include a clear reason when rejecting a property.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)

### Effects on Booking Availability and Public Visibility
- Rejection moves the property to `draft` and sets verification status to `rejected`.
- Published or active properties remain unaffected by rejection; they must be suspended separately to stop bookings and hide from public listings.
- Suspension is a distinct action that sets `status=suspended`, marks `is_active=False`, and records a suspension reason.

Implications:
- Rejection alone does not immediately suspend an already live property.
- To prevent new bookings and remove public visibility, use the suspend action on active/published/approved properties.

**Section sources**
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)

### Host Notification Process
When a property is rejected:
- The service determines the owner ID (individual or organization primary contact).
- It sends a `property_rejected` notification via email, SMS, and in-app channels.
- The notification includes the property title and rejection reason.

If notification delivery fails, the service logs the error without failing the rejection operation.

**Section sources**
- [moderation_service.py:280-291](file://app/accommodation/services/moderation_service.py#L280-L291)
- [moderation_service.py:107-126](file://app/accommodation/services/moderation_service.py#L107-L126)

### Audit Trail Documentation
Every rejection creates a moderation history record containing:
- Action: `rejected`
- Previous status and new status
- Moderator ID who performed the action
- Reason and optional notes

This supports compliance audits and traceability of moderation decisions.

**Section sources**
- [moderation_service.py:84-104](file://app/accommodation/services/moderation_service.py#L84-L104)
- [moderation_service.py:268-276](file://app/accommodation/services/moderation_service.py#L268-L276)

### Practical Rejection Workflow Examples
- Review a submitted property in the moderation queue.
- Provide a clear rejection reason and optional notes.
- Submit the rejection form to `POST /moderate/property/{property_id}/reject`.
- Confirm the redirect and flash message indicating success.
- Verify the property status changed to `draft` and verification status to `rejected`.
- Check the moderation history for the rejection record.
- Ensure the host received a `property_rejected` notification.

If the property was already live:
- Use the suspend action to stop bookings and hide the listing.
- After addressing issues, reinstate the property to `pending_review` for re-evaluation.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)
- [moderation_service.py:397-439](file://app/accommodation/services/moderation_service.py#L397-L439)

### Related Endpoints and UI Integration
- The admin properties template contains a reject action that submits to the same endpoint path.
- Other moderation endpoints include request-changes, suspend, reinstate, archive, and restore.

**Section sources**
- [properties.html:608](file://templates/accommodation/admin/properties.html#L608)
- [routes.py:200-269](file://app/accommodation/routes.py#L200-L269)

## Dependency Analysis
The rejection feature depends on several modules:
- Routes depend on auth decorators for authentication and role checks.
- The service depends on the Property model, moderation history model, and notification service.
- The service enforces valid transitions using a central transition map.

```mermaid
graph LR
Routes["accommodation/routes.py"] --> Decorators["auth/decorators.py"]
Routes --> Service["accommodation/services/moderation_service.py"]
Service --> PropertyModel["accommodation/models/property.py"]
Service --> ModerationModel["accommodation/models/moderation.py"]
Service --> Notification["notifications/services.py"]
```

**Diagram sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [decorators.py:689-712](file://app/auth/decorators.py#L689-L712)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:1-126](file://app/accommodation/services/moderation_service.py#L1-L126)

## Performance Considerations
- The rejection operation performs a single property load, a few field updates, one audit insert, and a notification call.
- Notifications are sent asynchronously via channels but may incur I/O latency; failures are logged and do not block the transaction.
- For high-volume moderation, batch operations should be considered at the service layer if needed.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Unauthorized access: Ensure the user has one of the required roles (`admin`, `moderator`, `owner`, `accommodation_admin`).
- Invalid state: Only properties in `pending_review`, `under_review`, or `submitted` can be rejected.
- Missing reason: Include a clear reason in the form payload to ensure meaningful audit and notification content.
- Live property not hidden: Use the suspend action to stop bookings and remove public visibility; rejection alone does not suspend live properties.
- Notification failures: Check notification service logs; failures are recorded but do not prevent rejection.

**Section sources**
- [routes.py:187-198](file://app/accommodation/routes.py#L187-L198)
- [moderation_service.py:243-291](file://app/accommodation/services/moderation_service.py#L243-L291)
- [moderation_service.py:345-394](file://app/accommodation/services/moderation_service.py#L345-L394)

## Conclusion
The property rejection endpoint provides a secure, auditable way to reject reviewable properties. It enforces role-based access, validates state transitions, persists comprehensive audit records, and notifies hosts. For live properties requiring immediate removal from search results and booking availability, use the separate suspend action. Always include a clear rejection reason to support compliance and host communication.

[No sources needed since this section summarizes without analyzing specific files]