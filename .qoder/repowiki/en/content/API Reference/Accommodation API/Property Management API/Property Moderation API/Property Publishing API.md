# Property Publishing API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [readiness_service.py](file://app/accommodation/services/readiness_service.py)
- [property.py](file://app/accommodation/models/property.py)
- [test_accommodation_property_lifecycle.py](file://tests/test_accommodation_property_lifecycle.py)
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
This document provides detailed API documentation for property publishing endpoints that make approved properties publicly visible and bookable. It covers the dual publishing paths for moderators and hosts, required parameters, readiness checks, response behavior, and practical workflows including SEO optimization when properties go live.

## Project Structure
The property publishing feature is implemented within the accommodation module:
- HTTP routes are defined in the accommodation routes file.
- Business logic for publishing lives in a dedicated moderation service.
- Readiness validation is performed by a readiness service before any publish action.
- The property model defines status fields and public visibility flags used during publishing.

```mermaid
graph TB
Client["Client (Admin UI / Host UI)"] --> Routes["Accommodation Routes<br/>/moderate/property/{id}/publish<br/>/host/property/{id}/publish"]
Routes --> ModerationService["ModerationService.publish_property()"]
ModerationService --> ReadinessService["AccommodationReadinessService.check_readiness()"]
ModerationService --> DB["Property Model & Audit History"]
ReadinessService --> RoomTypes["RoomType Relationships"]
```

**Diagram sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

**Section sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

## Core Components
- Accommodation Routes: Define two POST endpoints for publishing:
  - Moderator path: /moderate/property/{property_id}/publish
  - Host path: /host/property/{property_id}/publish
- ModerationService.publish_property(): Central business method that enforces state transitions, runs readiness checks, updates property status to published, sets public visibility, logs audit history, and notifies owners.
- AccommodationReadinessService.check_readiness(): Validates address, photos, pricing, capacity, cancellation policy, status, and room type configuration before allowing publication.
- Property Model: Holds status, visibility flags, and relationships to room types; exposes methods like can_be_booked() and is_publicly_viewable().

Key responsibilities:
- Route handlers validate authentication and role or ownership.
- ModerationService ensures only approved properties can be published and applies canonical transition rules.
- ReadinessService returns actionable failure reasons when prerequisites are missing.
- Property model updates reflect public visibility and active state upon successful publish.

**Section sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

## Architecture Overview
The publishing flow has two entry points with different permission levels but shares the same core business logic and readiness validation.

```mermaid
sequenceDiagram
participant Admin as "Admin/Moderator"
participant Host as "Host"
participant Routes as "Accommodation Routes"
participant Service as "ModerationService"
participant Readiness as "AccommodationReadinessService"
participant DB as "Property + Audit History"
Note over Admin,Host : Two distinct entry points
Admin->>Routes : POST /moderate/property/{id}/publish {notes}
Host->>Routes : POST /host/property/{id}/publish
Routes->>Routes : Validate login, role/ownership
Routes->>Service : publish_property(id, user_id, notes)
Service->>DB : Load property, check status == 'approved'
Service->>Readiness : check_readiness(property)
Readiness-->>Service : (can_book, failures)
alt Ready
Service->>DB : Update status='published', is_publicly_visible=True, is_active=True
Service->>DB : Log moderation history
Service-->>Routes : success
Routes-->>Admin : Redirect with success flash
Routes-->>Host : Redirect with success flash
else Not ready
Service-->>Routes : failure with reasons
Routes-->>Admin : Redirect with error flash
Routes-->>Host : Redirect to edit listing with errors
end
```

**Diagram sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)

## Detailed Component Analysis

### Endpoint: /moderate/property/{property_id}/publish
- Method: POST
- URL pattern: /moderate/property/{property_id}/publish
- Authentication: Required (login_required)
- Authorization: Requires admin, moderator, owner, or accommodation_admin roles
- Request body: Form field notes (optional string)
- Behavior:
  - Loads the property by internal id
  - Calls ModerationService.publish_property(property_id, current_user.id, notes)
  - On success: flashes success message and redirects to admin properties page
  - On failure: flashes error message and redirects to admin properties page
- Response format:
  - HTTP redirect (302) to admin properties page with flash messages
  - No JSON payload; client should handle redirects and display flash feedback

Practical example:
- A moderator submits the form with notes explaining approval rationale. If the property is approved and passes readiness checks, it becomes publicly visible and bookable.

**Section sources**
- [routes.py:138-148](file://app/accommodation/routes.py#L138-L148)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)

### Endpoint: /host/property/{property_id}/publish
- Method: POST
- URL pattern: /host/property/{property_id}/publish
- Authentication: Required (login_required)
- Authorization: Host must own or manage the property via identity service
- Request body: None required beyond route parameter
- Behavior:
  - Ensures host identity exists
  - Verifies ownership/management of the property
  - Checks property status is 'approved'
  - Runs AccommodationReadinessService.check_readiness(property)
  - If not ready: flashes failure reasons and redirects to host edit listing
  - If ready: calls ModerationService.publish_property(property_id, current_user.id, 'Host published')
  - On success: flashes success and redirects to host dashboard
- Response format:
  - HTTP redirect (302) to host dashboard or edit listing with flash messages
  - No JSON payload; client should handle redirects and display flash feedback

Practical example:
- A host clicks “Publish” after their property is approved. If all readiness checks pass, the property becomes live and publicly visible.

**Section sources**
- [routes.py:150-185](file://app/accommodation/routes.py#L150-L185)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)

### Readiness Validation Rules
Before publishing, the system validates operational prerequisites:
- Address completeness: street, city, country must be present
- Photos: at least one main image or gallery image
- Pricing: base price per night must be set and greater than zero
- Capacity: max guests must be at least 1
- Policies: cancellation policy must be configured
- Status: property cannot be suspended, archived, or rejected
- Room types: at least one active room type with valid configuration (max_guests >= 1, base_price_per_night > 0, total_units >= 1)

If any check fails, the endpoint returns a failure reason list and does not change the property status.

```mermaid
flowchart TD
Start(["Start Publish"]) --> LoadProp["Load Property"]
LoadProp --> CheckStatus{"Status == 'approved'?"}
CheckStatus --> |No| FailStatus["Return failure: not approved"]
CheckStatus --> |Yes| RunChecks["Run Readiness Checks"]
RunChecks --> Address{"Address complete?"}
Address --> |No| FailAddr["Add failure: incomplete address"]
Address --> |Yes| Photos{"Photos present?"}
Photos --> |No| FailPhotos["Add failure: no photos"]
Photos --> |Yes| Price{"Base price > 0?"}
Price --> |No| FailPrice["Add failure: invalid price"]
Price --> |Yes| Guests{"Max guests >= 1?"}
Guests --> |No| FailGuests["Add failure: invalid capacity"]
Guests --> |Yes| Policy{"Cancellation policy set?"}
Policy --> |No| FailPolicy["Add failure: missing policy"]
Policy --> |Yes| RoomTypes{"Active room types configured?"}
RoomTypes --> |No| FailRooms["Add failure: no active room types"]
RoomTypes --> |Yes| Success["Set status='published'<br/>is_publicly_visible=True<br/>is_active=True"]
FailAddr --> ReturnFail["Return failures"]
FailPhotos --> ReturnFail
FailPrice --> ReturnFail
FailGuests --> ReturnFail
FailPolicy --> ReturnFail
FailRooms --> ReturnFail
Success --> End(["End"])
ReturnFail --> End
```

**Diagram sources**
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)

**Section sources**
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)

### Dual Publishing Paths and Permission Levels
- Moderator path:
  - Protected by role-based access control (admin, moderator, owner, accommodation_admin)
  - Accepts optional notes field for audit context
  - Directly triggers ModerationService.publish_property()
- Host path:
  - Protected by login and ownership/management verification via identity service
  - Enforces property status == 'approved'
  - Runs readiness checks prior to calling ModerationService.publish_property()
  - Uses a fixed note value ('Host published') for audit context

Both paths share the same core business logic and outcome:
- Transition from 'approved' to 'published'
- Set is_publicly_visible = True
- Set is_active = True
- Record moderation history
- Notify property owner

**Section sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)

### Practical Workflows and Examples

#### Successful Moderator Publish Workflow
- Moderator submits POST /moderate/property/{id}/publish with notes
- System verifies role and loads property
- ModerationService checks status == 'approved' and transition validity
- Readiness checks pass
- Property status becomes 'published', is_publicly_visible and is_active set to True
- Audit history recorded, owner notified
- Admin redirected with success flash

#### Successful Host Publish Workflow
- Host submits POST /host/property/{id}/publish
- System verifies host identity and ownership/management
- Property status must be 'approved'
- Readiness checks pass
- ModerationService publishes property with note 'Host published'
- Host redirected with success flash

#### Readiness Validation Failure Scenarios
- Missing address components: failure includes incomplete address message
- No photos: failure includes requirement for main image or gallery
- Invalid pricing: failure includes base price requirement
- Invalid capacity: failure includes max guests requirement
- Missing cancellation policy: failure includes policy requirement
- Inactive or defective room types: failure includes active room type and unit requirements

These scenarios return failure lists and do not alter property status.

**Section sources**
- [test_accommodation_property_lifecycle.py:138-234](file://tests/test_accommodation_property_lifecycle.py#L138-L234)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)

### Automated SEO Optimization When Properties Go Live
When properties become live, SEO metadata fields are available on the property model:
- meta_title: up to 255 characters
- meta_description: up to 500 characters

These fields are editable through admin and host forms and are persisted on the property. While the publish endpoints themselves do not auto-generate SEO content, they ensure the property is publicly visible and bookable, enabling downstream SEO rendering and indexing based on these fields.

Best practices:
- Ensure meta_title and meta_description are populated before publishing
- Use location and property type in meta_title
- Provide concise, descriptive meta_description

**Section sources**
- [property.py:329-330](file://app/accommodation/models/property.py#L329-L330)
- [routes.py:320-398](file://app/accommodation/routes.py#L320-L398)

## Dependency Analysis
The publishing feature depends on several modules and services:
- Routes depend on authentication decorators and role checks
- ModerationService depends on Property model and PropertyModerationHistory
- ReadinessService depends on Property and RoomType relationships
- Notifications are sent to property owners upon successful publish

```mermaid
classDiagram
class AccommodationRoutes {
+moderate_property_publish(property_id)
+host_publish_property(property_id)
}
class ModerationService {
+publish_property(property_id, moderator_id, notes) Tuple[bool, Optional[str]]
+approve_property(property_id, moderator_id, notes) Tuple[bool, Optional[str]]
}
class AccommodationReadinessService {
+check_readiness(property) Tuple[bool, List[str]]
}
class Property {
+status : str
+is_publicly_visible : bool
+is_active : bool
+meta_title : str
+meta_description : str
+room_types : List[RoomType]
+can_be_booked() bool
+is_publicly_viewable() bool
}
class RoomType {
+name : str
+max_guests : int
+base_price_per_night : Decimal
+total_units : int
+is_active : bool
}
AccommodationRoutes --> ModerationService : "calls"
ModerationService --> AccommodationReadinessService : "validates"
ModerationService --> Property : "updates"
AccommodationReadinessService --> Property : "reads"
AccommodationReadinessService --> RoomType : "validates"
```

**Diagram sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [property.py:329-330](file://app/accommodation/models/property.py#L329-L330)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

**Section sources**
- [routes.py:138-185](file://app/accommodation/routes.py#L138-L185)
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [property.py:329-330](file://app/accommodation/models/property.py#L329-L330)
- [property.py:500-516](file://app/accommodation/models/property.py#L500-L516)

## Performance Considerations
- Readiness checks are lightweight validations against in-memory property attributes and related room types.
- Database writes occur only on successful publish, minimizing write contention.
- Notifications are sent asynchronously via NotificationService and are wrapped in error handling to avoid blocking the publish transaction.
- Avoid excessive retries on read-only readiness checks; rely on single-pass validation.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Property not found: Ensure property_id exists and is accessible to the authenticated user.
- Property not approved: Only properties with status 'approved' can be published.
- Readiness failures: Review failure messages and update address, photos, pricing, capacity, policies, and room types accordingly.
- Ownership mismatch (host path): Verify host identity and ownership/management via identity service.
- Redirect loops: Ensure flash messages are handled correctly by the client and that redirects target the correct pages.

Operational tips:
- Inspect moderation history for audit trail details.
- Use readiness failure lists to guide hosts to fix specific issues.
- Confirm property.is_publicly_visible and is_active are True after successful publish.

**Section sources**
- [moderation_service.py:185-240](file://app/accommodation/services/moderation_service.py#L185-L240)
- [readiness_service.py:14-60](file://app/accommodation/services/readiness_service.py#L14-L60)
- [test_accommodation_property_lifecycle.py:138-234](file://tests/test_accommodation_property_lifecycle.py#L138-L234)

## Conclusion
The property publishing API provides two secure, role-aware endpoints that transition approved properties to a publicly visible and bookable state. Both paths enforce strict readiness validation and maintain comprehensive audit trails. By ensuring address, photos, pricing, capacity, policies, and room types are properly configured, hosts and moderators can reliably publish listings. SEO metadata fields support discoverability once properties go live.

[No sources needed since this section summarizes without analyzing specific files]