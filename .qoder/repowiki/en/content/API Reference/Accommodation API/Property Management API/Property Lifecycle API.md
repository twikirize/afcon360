# Property Lifecycle API

<cite>
**Referenced Files in This Document**
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [readiness_service.py](file://app/accommodation/services/readiness_service.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [test_accommodation_property_lifecycle.py](file://tests/test_accommodation_property_lifecycle.py)
- [test_org_host_production_path.py](file://tests/test_org_host_production_path.py)
- [test_org9_public_boundaries.py](file://tests/test_org9_public_boundaries.py)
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
This document provides detailed API documentation for property lifecycle management endpoints and services. It covers the complete property state machine, transition rules, readiness checks, validation of completeness, automated transitions, host-specific publish workflows, visibility controls, and error handling patterns. The goal is to help developers integrate with or extend the accommodation property lifecycle safely and predictably.

## Project Structure
The property lifecycle is implemented across dedicated service modules and validated by tests:
- Moderation service defines valid transitions and performs moderation actions (approve, reject, request changes, suspend, reinstate, archive, restore).
- Readiness service validates operational prerequisites before publication.
- Host service enforces write boundaries and capability gates when creating properties.
- Tests validate end-to-end flows including readiness failures, publishing, and public visibility boundaries.

```mermaid
graph TB
subgraph "Accommodation Services"
MS["ModerationService"]
RS["AccommodationReadinessService"]
HS["HostService"]
end
subgraph "Models"
P["Property"]
RT["RoomType"]
end
subgraph "Tests"
TPL["test_accommodation_property_lifecycle.py"]
TOH["test_org_host_production_path.py"]
TPB["test_org9_public_boundaries.py"]
end
MS --> P
MS --> RS
RS --> P
RS --> RT
HS --> P
TPL --> MS
TPL --> RS
TOH --> HS
TPB --> P
```

**Diagram sources**
- [moderation_service.py:14-32](file://app/accommodation/services/moderation_service.py#L14-L32)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)
- [test_accommodation_property_lifecycle.py:207-234](file://tests/test_accommodation_property_lifecycle.py#L207-L234)
- [test_org_host_production_path.py:278-301](file://tests/test_org_host_production_path.py#L278-L301)
- [test_org9_public_boundaries.py:112-123](file://tests/test_org9_public_boundaries.py#L112-L123)

**Section sources**
- [moderation_service.py:14-32](file://app/accommodation/services/moderation_service.py#L14-L32)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)
- [test_accommodation_property_lifecycle.py:207-234](file://tests/test_accommodation_property_lifecycle.py#L207-L234)
- [test_org_host_production_path.py:278-301](file://tests/test_org_host_production_path.py#L278-L301)
- [test_org9_public_boundaries.py:112-123](file://tests/test_org9_public_boundaries.py#L112-L123)

## Core Components
- ModerationService: Centralizes all moderation actions, status transition validation, audit logging, and notifications.
- AccommodationReadinessService: Validates that a property meets operational prerequisites before it can be published/bookable.
- HostService: Enforces capability and ownership constraints when creating properties; ensures organization-owned writes are gated correctly.

Key responsibilities:
- Transition enforcement via VALID_TRANSITIONS map and _can_transition helper.
- Readiness checks covering address, images, pricing, capacity, and inventory requirements.
- Visibility flags and verification fields updated during approval/publishing.

**Section sources**
- [moderation_service.py:14-32](file://app/accommodation/services/moderation_service.py#L14-L32)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)

## Architecture Overview
The property lifecycle follows a strict state machine with explicit transitions and readiness gates. Moderation actions drive transitions, while readiness checks ensure only fully prepared properties become publicly visible and bookable.

```mermaid
flowchart TD
DRAFT["DRAFT"] --> SUBMITTED["SUBMITTED"]
SUBMITTED --> UNDER_REVIEW["UNDER_REVIEW"]
UNDER_REVIEW --> APPROVED["APPROVED"]
UNDER_REVIEW --> NEEDS_INFORMATION["NEEDS_INFORMATION"]
NEEDS_INFORMATION --> SUBMITTED
APPROVED --> PUBLISHED["PUBLISHED"]
PUBLISHED --> ACTIVE["ACTIVE"]
ACTIVE --> SUSPENDED["SUSPENDED"]
PUBLISHED --> SUSPENDED
APPROVED --> SUSPENDED
SUSPENDED --> PENDING_REVIEW["PENDING_REVIEW"]
PENDING_REVIEW --> UNDER_REVIEW
PENDING_REVIEW --> APPROVED
PENDING_REVIEW --> NEEDS_INFORMATION
PENDING_REVIEW --> REJECTED["REJECTED"]
REJECTED --> DRAFT
ACTIVE --> ARCHIVED["ARCHIVED"]
PUBLISHED --> ARCHIVED
APPROVED --> ARCHIVED
DRAFT --> ARCHIVED
ARCHIVED --> DRAFT
```

**Diagram sources**
- [moderation_service.py:20-32](file://app/accommodation/services/moderation_service.py#L20-L32)
- [1784923248542-accommodation-architecture-plan.md:86-124](file://.kilo/plans/1784923248542-accommodation-architecture-plan.md#L86-L124)

## Detailed Component Analysis

### ModerationService
Responsibilities:
- Validate and enforce status transitions using VALID_TRANSITIONS.
- Perform moderation actions: approve, publish, reject, request changes, suspend, reinstate, archive, restore.
- Update verification and visibility flags as appropriate.
- Log moderation history and send notifications to owners.

Transition rules:
- draft → submitted, archived
- submitted → under_review, approved, needs_information, rejected, archived
- pending_review → under_review, approved, needs_information, rejected, archived
- under_review → approved, needs_information, rejected, archived
- approved → published, suspended, archived
- needs_information → submitted, archived
- published → suspended, archived
- active → suspended, archived (legacy support)
- suspended → pending_review, archived
- archived → draft

Readiness integration:
- publish_property requires passing AccommodationReadinessService.check_readiness before transitioning to published.

Visibility and verification updates:
- Approve sets is_verified and verification_status to verified.
- Publish sets is_publicly_visible and is_active to True and records published_at.

Error handling:
- Each action returns a tuple indicating success/failure and an optional message.
- Invalid transitions return descriptive messages based on current status.

```mermaid
classDiagram
class ModerationService {
+VALID_TRANSITIONS : dict
+STATUS_DISPLAY : dict
+_get_owner_id(property) int?
+_get_owner_email(property) str?
+_can_transition(property, target_status) (bool,str)
+_log_action(property_id, action, previous_status, new_status, moderator_id, reason, notes) PropertyModerationHistory
+_send_notification(user_id, notification_type, title, message, property_title) void
+approve_property(property_id, moderator_id, notes) (bool,str?)
+publish_property(property_id, moderator_id, notes) (bool,str?)
+reject_property(property_id, moderator_id, reason, notes) (bool,str?)
+request_changes(property_id, moderator_id, changes, notes) (bool,str?)
+suspend_property(property_id, moderator_id, reason, notes) (bool,str?)
+reinstate_property(property_id, moderator_id, notes) (bool,str?)
+archive_property(property_id, moderator_id, reason, notes) (bool,str?)
+restore_archived_property(property_id, moderator_id, notes) (bool,str?)
+get_pending_properties(page, per_page)
+get_pending_count() dict
+get_moderation_history(property_id) list
+get_property_status_display(property_obj) str
+get_property_status_color(property_obj) str
+get_available_actions(property_obj) list
}
```

**Diagram sources**
- [moderation_service.py:14-32](file://app/accommodation/services/moderation_service.py#L14-L32)
- [moderation_service.py:49-81](file://app/accommodation/services/moderation_service.py#L49-L81)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [moderation_service.py:242-291](file://app/accommodation/services/moderation_service.py#L242-L291)
- [moderation_service.py:293-342](file://app/accommodation/services/moderation_service.py#L293-L342)
- [moderation_service.py:344-394](file://app/accommodation/services/moderation_service.py#L344-L394)
- [moderation_service.py:396-445](file://app/accommodation/services/moderation_service.py#L396-L445)
- [moderation_service.py:447-508](file://app/accommodation/services/moderation_service.py#L447-L508)
- [moderation_service.py:510-566](file://app/accommodation/services/moderation_service.py#L510-L566)
- [moderation_service.py:572-661](file://app/accommodation/services/moderation_service.py#L572-L661)

**Section sources**
- [moderation_service.py:20-32](file://app/accommodation/services/moderation_service.py#L20-L32)
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)
- [moderation_service.py:131-182](file://app/accommodation/services/moderation_service.py#L131-L182)
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [moderation_service.py:242-291](file://app/accommodation/services/moderation_service.py#L242-L291)
- [moderation_service.py:293-342](file://app/accommodation/services/moderation_service.py#L293-L342)
- [moderation_service.py:344-394](file://app/accommodation/services/moderation_service.py#L344-L394)
- [moderation_service.py:396-445](file://app/accommodation/services/moderation_service.py#L396-L445)
- [moderation_service.py:447-508](file://app/accommodation/services/moderation_service.py#L447-L508)
- [moderation_service.py:510-566](file://app/accommodation/services/moderation_service.py#L510-L566)
- [moderation_service.py:572-661](file://app/accommodation/services/moderation_service.py#L572-L661)

### AccommodationReadinessService
Responsibilities:
- Validate operational prerequisites before a property becomes publicly bookable.
- Return a boolean plus a list of actionable failure reasons.

Readiness checks include:
- Address completeness (street, city, country).
- Photo presence (main image or gallery).
- Pricing validity (base price > 0).
- Capacity validity (max guests >= 1).
- Inventory requirements (active room types present).

Integration:
- Called by ModerationService.publish_property prior to setting published status and visibility flags.

```mermaid
flowchart TD
Start(["check_readiness(property)"]) --> Addr["Validate address fields"]
Addr --> Photos["Validate main image or gallery"]
Photos --> Price["Validate base_price_per_night > 0"]
Price --> Guests["Validate max_guests >= 1"]
Guests --> Rooms["Validate at least one active RoomType"]
Rooms --> Result{"All checks pass?"}
Result --> |Yes| Ok["Return (True, [])"]
Result --> |No| Fail["Return (False, failure_reasons)"]
```

**Diagram sources**
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [test_accommodation_property_lifecycle.py:225-234](file://tests/test_accommodation_property_lifecycle.py#L225-L234)

**Section sources**
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [test_accommodation_property_lifecycle.py:225-234](file://tests/test_accommodation_property_lifecycle.py#L225-L234)

### HostService
Responsibilities:
- Create properties from validated form data.
- Enforce write-boundary invariants for organization-owned properties:
  - Organization must be accommodation-eligible (can_org_host).
  - Organization’s accommodation provider capability must be ACTIVATED.
- Ensure individual path gating occurs at routes; this service focuses on persistence rules.

```mermaid
sequenceDiagram
participant Client as "Host Client"
participant Route as "Host Routes"
participant HS as "HostService.create_property"
participant DB as "Database"
Client->>Route : POST /accommodation/host/listings/create
Route->>HS : create_property(data, owner_user_id, owner_org_id)
HS->>HS : Validate org eligibility & capability (if org-owned)
HS->>DB : Persist Property row
DB-->>HS : Property id
HS-->>Route : Property object
Route-->>Client : Redirect to property management page
```

**Diagram sources**
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)
- [test_org_host_production_path.py:278-301](file://tests/test_org_host_production_path.py#L278-L301)

**Section sources**
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)
- [test_org_host_production_path.py:278-301](file://tests/test_org_host_production_path.py#L278-L301)

### Host-Specific Publish Workflow
- A property must first be approved by a moderator (status = approved).
- Before publishing, AccommodationReadinessService.check_readiness must succeed.
- On successful publish, the property becomes publicly visible and active.

```mermaid
sequenceDiagram
participant Moderator as "Moderator"
participant MS as "ModerationService"
participant RS as "AccommodationReadinessService"
participant DB as "Database"
Moderator->>MS : publish_property(property_id, moderator_id, notes)
MS->>MS : Validate current status == approved
MS->>RS : check_readiness(property)
RS-->>MS : (can_book, failures)
alt Ready
MS->>DB : Set status=published, is_publicly_visible=True, is_active=True
MS-->>Moderator : Success
else Not ready
MS-->>Moderator : Failure with reasons
end
```

**Diagram sources**
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)

**Section sources**
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)

### Property Readiness and Validation Endpoints
While the repository exposes readiness logic through service methods rather than direct HTTP endpoints, clients should call readiness checks via the moderation workflow or internal APIs that invoke AccommodationReadinessService.check_readiness. Practical usage includes:
- Query readiness before attempting publish.
- Inspect failure reasons to guide hosts to complete missing information.

Example behaviors validated by tests:
- After approval but before adding room types, can_be_booked is False and is_publicly_viewable is False.
- After adding an active room type and publishing, can_be_booked is True and is_publicly_viewable is True.
- Readiness explicitly reports missing active room types.

**Section sources**
- [test_accommodation_property_lifecycle.py:207-234](file://tests/test_accommodation_property_lifecycle.py#L207-L234)

### Property Visibility Controls
Public vs private states are controlled by multiple flags:
- is_publicly_visible: Must be True for guest detail pages and availability queries.
- is_active: Must be True for visibility and booking eligibility.
- verification_status and is_verified: Updated during approval and rejection.
- Status values such as draft, archived, suspended, rejected, unverified, and not_publicly_visible block public access.

Blocked cases validated by tests include:
- Draft, archived, suspended statuses.
- Rejected or unverified verification states.
- Not publicly visible or inactive properties.
- Soft-deleted properties.
- Missing or inactive room types.

**Section sources**
- [test_org9_public_boundaries.py:112-123](file://tests/test_org9_public_boundaries.py#L112-L123)

## Dependency Analysis
- ModerationService depends on:
  - Property model for state and visibility fields.
  - AccommodationReadinessService for publication prerequisites.
  - NotificationService for owner communications.
  - PropertyModerationHistory for audit trails.
- AccommodationReadinessService depends on:
  - Property and RoomType models to validate address, media, pricing, capacity, and inventory.
- HostService depends on:
  - Identity and capability services to enforce organization eligibility and provider capability activation.

```mermaid
graph LR
MS["ModerationService"] --> P["Property"]
MS --> RS["AccommodationReadinessService"]
MS --> NM["NotificationService"]
MS --> PMH["PropertyModerationHistory"]
RS --> P
RS --> RT["RoomType"]
HS["HostService"] --> P
```

**Diagram sources**
- [moderation_service.py:1-11](file://app/accommodation/services/moderation_service.py#L1-L11)
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [readiness_service.py:1-9](file://app/accommodation/services/readiness_service.py#L1-L9)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)

**Section sources**
- [moderation_service.py:1-11](file://app/accommodation/services/moderation_service.py#L1-L11)
- [moderation_service.py:184-240](file://app/accommodation/services/moderation_service.py#L184-L240)
- [readiness_service.py:1-9](file://app/accommodation/services/readiness_service.py#L1-L9)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)

## Performance Considerations
- Keep readiness checks lightweight and deterministic to avoid blocking moderation workflows.
- Cache frequently accessed property metadata if needed, but ensure consistency with database state during publish.
- Use pagination for moderation queues (get_pending_properties) to handle large backlogs efficiently.
- Avoid unnecessary notifications in tight loops; batch where possible.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid transition errors:
  - Cause: Attempting a transition not allowed by VALID_TRANSITIONS.
  - Resolution: Check current status and use get_available_actions to determine permitted next steps.
- Readiness failures:
  - Cause: Missing address, photos, pricing, capacity, or active room types.
  - Resolution: Address each failure reason returned by check_readiness before attempting publish.
- Visibility blocked:
  - Cause: Property not publicly visible, inactive, soft-deleted, or lacking required room types.
  - Resolution: Ensure is_publicly_visible and is_active are True, verify status is published/active, and add active room types.
- Host creation gates:
  - Cause: Organization not eligible or capability not activated.
  - Resolution: Confirm can_org_host and provider capability ACTIVATED before creating organization-owned properties.

**Section sources**
- [moderation_service.py:74-81](file://app/accommodation/services/moderation_service.py#L74-L81)
- [moderation_service.py:572-661](file://app/accommodation/services/moderation_service.py#L572-L661)
- [readiness_service.py:10-35](file://app/accommodation/services/readiness_service.py#L10-L35)
- [test_org9_public_boundaries.py:112-123](file://tests/test_org9_public_boundaries.py#L112-L123)
- [host_service.py:77-102](file://app/accommodation/services/host_service.py#L77-L102)

## Conclusion
The property lifecycle API centers on a robust state machine enforced by ModerationService, with readiness checks ensuring only complete properties become publicly visible and bookable. HostService enforces organizational eligibility and capability gates during creation. Tests validate critical behaviors including readiness failures, publishing outcomes, and public visibility boundaries. Integrators should rely on these services for consistent, auditable, and secure property lifecycle management.

[No sources needed since this section summarizes without analyzing specific files]