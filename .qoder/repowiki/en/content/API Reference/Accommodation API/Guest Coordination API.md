# Guest Coordination API

<cite>
**Referenced Files in This Document**
- [guest_management.py](file://app/events/guest_management.py)
- [guest_coordination_service.py](file://app/events/guest_coordination_service.py)
- [special_request.py](file://app/accommodation/models/special_request.py)
- [special_request_service.py](file://app/accommodation/services/special_request_service.py)
- [routes.py](file://app/accommodation/routes.py)
- [guest_dashboard_service.py](file://app/accommodation/services/guest_dashboard_service.py)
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
This document provides comprehensive API documentation for guest coordination endpoints that support event-scoped guest management, journey aggregation, and communication. It covers:
- HTTP methods and URL patterns for guest registration, profile updates, archiving, linking accounts, merging duplicates, bulk import, notification, and group operations.
- Request/response schemas for identity verification fields (full_name, email, phone, nationality), contact information handling, and preference storage via special requests.
- Guest dashboard functionality, booking history access, and self-service capabilities exposed through accommodation routes and services.
- Practical client implementation examples for guest onboarding flows, request submission workflows, and notification preferences.
- Privacy controls, data retention policies, and consent management considerations for guest communications.

The design emphasizes account-independent guest identities scoped to an event, granular permissions per action, and provider-agnostic journey views.

## Project Structure
Guest coordination spans two primary areas:
- Event-level guest management and coordination service under app/events.
- Accommodation-side guest dashboard, special requests, and related models/services under app/accommodation.

```mermaid
graph TB
subgraph "Events Module"
GM["guest_management.py<br/>Blueprint: event_guest_management"]
GCS["guest_coordination_service.py<br/>GuestCoordinationService"]
end
subgraph "Accommodation Module"
AR["routes.py<br/>Guest Dashboard Route"]
GDS["guest_dashboard_service.py<br/>GuestDashboardService"]
SRM["special_request.py<br/>BookingSpecialRequest"]
SRS["special_request_service.py<br/>SpecialRequestService"]
end
GM --> GCS
AR --> GDS
GDS --> SRM
GDS --> SRS
```

**Diagram sources**
- [guest_management.py:1-100](file://app/events/guest_management.py#L1-L100)
- [guest_coordination_service.py:1-120](file://app/events/guest_coordination_service.py#L1-L120)
- [routes.py:4166-4175](file://app/accommodation/routes.py#L4166-L4175)
- [guest_dashboard_service.py:1-40](file://app/accommodation/services/guest_dashboard_service.py#L1-L40)
- [special_request.py:1-61](file://app/accommodation/models/special_request.py#L1-L61)
- [special_request_service.py:1-47](file://app/accommodation/services/special_request_service.py#L1-L47)

**Section sources**
- [guest_management.py:1-120](file://app/events/guest_management.py#L1-L120)
- [guest_coordination_service.py:1-120](file://app/events/guest_coordination_service.py#L1-L120)
- [routes.py:4166-4175](file://app/accommodation/routes.py#L4166-L4175)
- [guest_dashboard_service.py:1-40](file://app/accommodation/services/guest_dashboard_service.py#L1-L40)
- [special_request.py:1-61](file://app/accommodation/models/special_request.py#L1-L61)
- [special_request_service.py:1-47](file://app/accommodation/services/special_request_service.py#L1-L47)

## Core Components
- Guest Management Blueprint: Provides REST endpoints for creating, editing, archiving, importing guests; linking/merging accounts; viewing the guest journey; notifying individuals or groups; and managing event groups with members and VIP flags.
- Guest Coordination Service: Centralizes event-scoped coordination logic, including assignment validation, module availability checks, dashboard aggregation, and journey derivation across accommodation and transport modules.
- Special Requests Model and Service: Stores host-actionable special requests tied to bookings and optional guest registrations, with source tracking and status lifecycle.
- Guest Dashboard Routes and Services: Expose a guest-facing dashboard endpoint and aggregate booking history and self-service actions.

Key responsibilities:
- Identity and contact fields: full_name, email, phone, nationality.
- Permissions: Granular per-action checks (e.g., guest.create, guest.edit, notify.guest).
- Audit trail: Best-effort forensic audit logging for mutations.
- Provider boundaries: Events owns coordination; Accommodation/Transport own inventory and eligibility.

**Section sources**
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)
- [guest_coordination_service.py:192-337](file://app/events/guest_coordination_service.py#L192-L337)
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [routes.py:4166-4175](file://app/accommodation/routes.py#L4166-L4175)
- [guest_dashboard_service.py:25-60](file://app/accommodation/services/guest_dashboard_service.py#L25-L60)

## Architecture Overview
The guest coordination architecture separates concerns between event orchestration and provider-specific modules:

```mermaid
sequenceDiagram
participant Client as "Client App"
participant GM as "guest_management.py"
participant GCS as "GuestCoordinationService"
participant DB as "Database"
participant Notif as "NotificationService"
Client->>GM : POST /{event_ref}/guests
GM->>DB : Insert EventGuest
DB-->>GM : guest_ref
GM-->>Client : {success, guest_ref, full_name, email}
Client->>GM : GET /{event_ref}/guests/{guest_ref}/journey
GM->>GCS : guest_journey(event, actor, registration_ref)
GCS->>DB : Query EventRegistration + Assignments
GCS-->>GM : Journey payload
GM-->>Client : {success, participation, capabilities, exceptions}
Client->>GM : POST /{event_ref}/guests/{guest_ref}/notify
GM->>Notif : send(title, message, channels)
Notif-->>GM : result
GM-->>Client : {success, result}
```

**Diagram sources**
- [guest_management.py:135-172](file://app/events/guest_management.py#L135-L172)
- [guest_management.py:379-410](file://app/events/guest_management.py#L379-L410)
- [guest_management.py:417-460](file://app/events/guest_management.py#L417-L460)
- [guest_coordination_service.py:304-337](file://app/events/guest_coordination_service.py#L304-L337)

## Detailed Component Analysis

### Guest Registration and Profile Endpoints
- Create guest: POST /{event_ref}/guests
  - Required fields: full_name, email
  - Optional fields: phone, nationality
  - Response: success, guest_ref, full_name, email
- Edit guest: PUT /{event_ref}/guests/{guest_ref}
  - Updatable fields: full_name, email, phone, nationality
  - Response: success, guest_ref, changed boolean
- Archive guest: POST /{event_ref}/guests/{guest_ref}/archive
  - Soft-deletes guest from active list
  - Response: success, guest_ref, archived boolean
- Bulk import: POST /{event_ref}/guests/import
  - Accepts JSON {"csv": "..."} or multipart file upload with key file
  - Columns: full_name, email, phone, nationality
  - Response: success, succeeded, failed, errors (limited)
- Link guest account: POST /{event_ref}/guests/{guest_ref}/link
  - Body: create_account (boolean), email (optional)
  - Links or creates attendee user and sets guest.user_id
  - Response: success, guest_ref, user_id
- Merge guest into existing user: POST /{event_ref}/guests/{guest_ref}/merge
  - Body: target_user_id or target_email
  - Re-points event-scoped registrations to target user
  - Response: success, guest_ref, user_id

Parameter specifications:
- Identity verification fields: full_name (string, required), email (string, required), phone (string, optional), nationality (string, optional).
- Contact handling: trimmed strings; empty phone/nationality stored as NULL.
- Permission gating: guest.create, guest.edit, guest.archive, guest.import, guest.link_account, guest.merge.

Error handling:
- Validation errors return code INVALID_GUEST or INVALID_IMPORT with descriptive messages.
- Database failures rollback and return code GUEST_CREATE_FAILED/GUEST_EDIT_FAILED/GUEST_ARCHIVE_FAILED/GUEST_IMPORT_FAILED.

Audit trail:
- Best-effort forensic audit logs for create/edit/archive/import/link/merge actions.

**Section sources**
- [guest_management.py:135-231](file://app/events/guest_management.py#L135-L231)
- [guest_management.py:233-327](file://app/events/guest_management.py#L233-L327)
- [guest_management.py:329-373](file://app/events/guest_management.py#L329-L373)

### Guest Journey Endpoint
- Get guest journey: GET /{event_ref}/guests/{guest_ref}/journey
  - Aggregates participation details and capability statuses (accommodation, transport, wallet, tourism, notifications).
  - Returns registration_ref, participation (status, name, email, phone, qr_ref), capabilities, exceptions.
  - If no registration exists, returns unregistered capability statuses.

Permission gating: journey.view.

Provider integration:
- Delegates to GuestCoordinationService.guest_journey which queries EventRegistration and EventAssignment and composes a provider-agnostic view.

**Section sources**
- [guest_management.py:379-410](file://app/events/guest_management.py#L379-L410)
- [guest_coordination_service.py:304-337](file://app/events/guest_coordination_service.py#L304-L337)

### Communication Channels and Notifications
- Notify individual guest: POST /{event_ref}/guests/{guest_ref}/notify
  - Body: title (default "Event notification"), message (required)
  - Delivery channels: email always; in_app if guest has user_id
  - Response: success, result (per-guest delivery outcome)
- Bulk notify: POST /{event_ref}/guests/notify
  - Body: title, message, guest_refs (optional)
  - If guest_refs provided, targets those guests; otherwise broadcasts to all non-deleted guests linked to the event
  - Response: success, succeeded, failed, results (limited)

Best-effort delivery:
- Notification failures are logged and do not abort the request; partial successes return 207 when any failure occurs.

Consent and privacy:
- In-app channel is only used when a guest is linked to a user account; email delivery uses guest.email.
- Ensure compliance with local regulations and organizational consent policies before bulk notifications.

**Section sources**
- [guest_management.py:417-505](file://app/events/guest_management.py#L417-L505)

### Special Requests and Preference Storage
- Data model: BookingSpecialRequest stores request_text, request_type, source, status, and links to booking and optional guest_registration.
- Service: SpecialRequestService.add_request validates text, enforces allowed sources, and persists the request.
- Sources include checkout, confirmation_prompt, dashboard, guest_self_registration.

Usage patterns:
- Clients can submit special requests during booking confirmation or via the guest dashboard.
- Hosts can review and respond using host_response_note and responded_by_user_id.

Privacy considerations:
- Store minimal necessary personal data; avoid embedding sensitive PII in request_text unless required.
- Respect data retention policies by archiving or purging old requests according to organizational policy.

**Section sources**
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)

### Guest Dashboard and Self-Service Capabilities
- Guest dashboard route: GET /guest/dashboard
  - Uses GuestDashboardService.get_dashboard_data(current_user.id) to render guest-facing summary and actions.
- Self-service capabilities:
  - View booking history and current assignments.
  - Submit special requests via supported sources.
  - Manage notification preferences where applicable.

Implementation notes:
- The dashboard aggregates data for the authenticated user and may redirect based on state transitions.
- Ensure CSRF protection and session context for guest-facing pages.

**Section sources**
- [routes.py:4166-4175](file://app/accommodation/routes.py#L4166-L4175)
- [guest_dashboard_service.py:25-60](file://app/accommodation/services/guest_dashboard_service.py#L25-L60)

### Group Operations and Bulk Assignment
- Create/list/get/edit/delete groups: POST/GET/PUT/DELETE /{event_ref}/groups[/<group_ref>]
  - Manage delegation/VIP groups scoped to an event.
- Add/remove members: POST /{event_ref}/groups/<group_ref>/members, DELETE /{event_ref}/groups/<group_ref>/members/<member_id>
  - Deduplication and reactivation of soft-deleted memberships.
- Bulk assign: POST /{event_ref}/groups/<group_ref>/bulk-assign
  - Capability: accommodation or transport; booking_ref required
  - Delegates to GuestCoordinationService.assign_accommodation or assign_transport per member
- VIP management: POST /{event_ref}/groups/<group_ref>/vip
  - Set is_vip flag for selected members or all members

Permissions:
- group.create, group.view, group.edit, group.bulk_assign, group.vip_manage.

**Section sources**
- [guest_management.py:612-961](file://app/events/guest_management.py#L612-L961)

## Dependency Analysis
Guest coordination depends on:
- Event models: EventGuest, EventRegistration, EventAssignment, EventGroup, EventGroupMember.
- Accommodation models: AccommodationBooking, BookingSpecialRequest.
- Transport models: Booking (for transport assignments).
- Notification service: NotificationService for multi-channel delivery.
- Forensic audit: ForensicAuditService for best-effort audit logging.

Coupling and cohesion:
- guest_management.py orchestrates HTTP endpoints and delegates business rules to GuestCoordinationService.
- GuestCoordinationService maintains clear boundaries: it does not own inventory but validates event scope and coordinates assignments.
- Special requests are isolated within accommodation, decoupled from event coordination.

Potential circular dependencies:
- Local imports are used to avoid cycles at module load (e.g., User, AccommodationBooking, Transport Booking).

External integrations:
- NotificationService.send for email/in_app delivery.
- AccommodationCoordinationContract and TransportCoordinationContract for slot release and passenger release.

```mermaid
classDiagram
class GuestManagement {
+create_guest()
+edit_guest()
+archive_guest()
+import_guests()
+link_guest_account()
+merge_guest()
+guest_journey()
+notify_guest()
+notify_bulk()
}
class GuestCoordinationService {
+dashboard()
+guest_journey()
+assign_accommodation()
+assign_transport()
+bulk_assign()
}
class SpecialRequestService {
+add_request()
+get_for_booking()
}
class BookingSpecialRequest {
+booking_id
+guest_registration_id
+request_type
+request_text
+source
+status
}
GuestManagement --> GuestCoordinationService : "delegates"
GuestCoordinationService --> BookingSpecialRequest : "reads/writes via accommodation"
SpecialRequestService --> BookingSpecialRequest : "persists"
```

**Diagram sources**
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)
- [guest_coordination_service.py:192-337](file://app/events/guest_coordination_service.py#L192-L337)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)

**Section sources**
- [guest_management.py:1-120](file://app/events/guest_management.py#L1-L120)
- [guest_coordination_service.py:1-120](file://app/events/guest_coordination_service.py#L1-L120)
- [special_request_service.py:1-47](file://app/accommodation/services/special_request_service.py#L1-L47)
- [special_request.py:1-61](file://app/accommodation/models/special_request.py#L1-L61)

## Performance Considerations
- Pagination: Dashboard supports page and per_page parameters with enforced bounds (page >= 1, per_page <= 100).
- Bulk operations:
  - Import accepts CSV payloads; limit error reporting to first 20 rows.
  - Bulk notify caps results returned to 50 entries.
  - Bulk assignment limits to 100 attendees per request.
- Database efficiency:
  - Joined loads for accommodation and transport summaries reduce N+1 queries.
  - Indexes on special requests (booking_id, status) optimize lookup and filtering.
- Best-effort side effects:
  - Audit logging and notification delivery should not block core transactions; failures are logged and do not fail the request.

Recommendations:
- Use pagination for large lists.
- Batch small operations where possible; respect bulk limits.
- Monitor audit and notification queues for backpressure.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid guest fields: Ensure full_name and email are present and non-empty; trim whitespace.
- Import failures: Validate CSV columns; check row-level errors in response.errors.
- Notification failures: Check guest.email presence and user linkage; inspect logs for delivery errors.
- Journey errors: Confirm registration status is confirmed; verify event scope and module availability.
- Group operations: Ensure group_ref resolves; handle MEMBER_EXISTS conflicts; validate capability values.

Error codes:
- EVENT_GUEST_FORBIDDEN, INVALID_GUEST, GUEST_CREATE_FAILED, GUEST_EDIT_FAILED, GUEST_ARCHIVE_FAILED, GUEST_IMPORT_FAILED, GUEST_LINK_FAILED, GUEST_MERGE_FAILED, REGISTRATION_NOT_FOUND, INVALID_NOTIFY, INVALID_CAPABILITY, INVALID_BOOKING, MEMBER_ADD_FAILED, MEMBER_REMOVE_FAILED, VIP_UPDATE_FAILED.

Audit and diagnostics:
- Forensic audit attempts are logged even if completion fails; use correlation_id for tracing.
- Logging includes actor_public_id and entity identifiers for traceability.

**Section sources**
- [guest_management.py:66-107](file://app/events/guest_management.py#L66-L107)
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)
- [guest_management.py:612-961](file://app/events/guest_management.py#L612-L961)

## Conclusion
The Guest Coordination API provides a robust, permission-gated framework for managing event-scoped guest identities, aggregating journeys across providers, and enabling communication and self-service. By separating event orchestration from provider-specific logic, the system ensures clear ownership boundaries, consistent validation, and extensibility. Clients should adhere to parameter constraints, handle error codes, and respect privacy and consent requirements when implementing onboarding, request submission, and notification workflows.

[No sources needed since this section summarizes without analyzing specific files]