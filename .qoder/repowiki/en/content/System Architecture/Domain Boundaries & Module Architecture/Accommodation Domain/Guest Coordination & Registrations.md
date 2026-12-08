# Guest Coordination & Registrations

<cite>
**Referenced Files in This Document**
- [guest_registration.py](file://app/accommodation/models/guest_registration.py)
- [guest_profile.py](file://app/accommodation/models/guest_profile.py)
- [special_request.py](file://app/accommodation/models/special_request.py)
- [special_request_service.py](file://app/accommodation/services/special_request_service.py)
- [routes.py](file://app/accommodation/routes.py)
- [guest_coordination_service.py](file://app/events/guest_coordination_service.py)
- [accommodation_bridge.py](file://app/events/accommodation_bridge.py)
- [guest_management.py](file://app/events/guest_management.py)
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
This document explains how guest coordination and registrations work across the platform, focusing on:
- Registering guests for bookings (individual and group flows).
- The GuestRegistration model that links guests to bookings with personal information and verification status.
- The GuestProfile system for reusable guest preferences and loyalty data.
- Special request handling through a centralized service.
- The end-to-end workflow from booking confirmation to check-in, including guest verification and document collection.
- Host-to-guest communication via the platform messaging system.
- Privacy controls and data retention considerations.

The goal is to make these features understandable for both technical and non-technical readers while providing precise references to the codebase.

## Project Structure
Guest coordination spans two modules:
- Accommodation module: owns guest registration records, profiles, special requests, and host-facing routes.
- Events module: owns event-scoped guest identity, assignments, coordination services, and bridge logic to Accommodation.

```mermaid
graph TB
subgraph "Events Module"
GCS["GuestCoordinationService"]
BRIDGE["AccommodationBridge"]
GM["GuestManagement Routes"]
end
subgraph "Accommodation Module"
GR["GuestRegistration Model"]
GP["GuestProfile Model"]
SR["BookingSpecialRequest Model"]
SRS["SpecialRequestService"]
ROUTES["Accommodation Routes"]
end
GM --> GCS
GCS --> BRIDGE
BRIDGE --> ROUTES
ROUTES --> GR
ROUTES --> SRS
SRS --> SR
GP --> |linked by user| GR
```

**Diagram sources**
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)
- [guest_registration.py:17-166](file://app/accommodation/models/guest_registration.py#L17-L166)
- [guest_profile.py:17-87](file://app/accommodation/models/guest_profile.py#L17-L87)
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)

**Section sources**
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)
- [guest_registration.py:17-166](file://app/accommodation/models/guest_registration.py#L17-L166)
- [guest_profile.py:17-87](file://app/accommodation/models/guest_profile.py#L17-L87)
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)

## Core Components
- GuestRegistration: per-booking guest record with identity fields, documents, verification status, and lifecycle flags.
- GuestProfile: reusable profile for preferences, dietary restrictions, accessibility needs, and loyalty metrics.
- BookingSpecialRequest: centralized special request record linked to a booking and optionally to a guest registration.
- SpecialRequestService: single write/read path for special requests with validation and source tracking.
- GuestCoordinationService: event-scoped assignment orchestration and journey view.
- AccommodationBridge: bridges event assignments into accommodation guest slots and sends completion emails.
- GuestManagement routes: account-independent guest CRUD, linking, merging, and notifications.

Key responsibilities:
- Accommodation owns guest registration rows and special requests.
- Events owns guest identity, assignments, and cross-module coordination.
- Communication uses the notification subsystem for best-effort delivery.

**Section sources**
- [guest_registration.py:17-166](file://app/accommodation/models/guest_registration.py#L17-L166)
- [guest_profile.py:17-87](file://app/accommodation/models/guest_profile.py#L17-L87)
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)

## Architecture Overview
The guest coordination architecture separates concerns between Events and Accommodation:
- Events creates or resolves an EventGuest and EventRegistration, then assigns resources (accommodation/transport).
- Accommodation ensures a guest slot exists for the booking and manages registration details and special requests.
- A bridge layer issues a secure link for guests to complete missing details without requiring an account.

```mermaid
sequenceDiagram
participant Organizer as "Organizer UI"
participant Events as "GuestCoordinationService"
participant Bridge as "AccommodationBridge"
participant Accommodation as "Accommodation Contract"
participant Email as "Notification Service"
Organizer->>Events : Assign accommodation (registration_ref, booking_ref)
Events->>Events : Validate permissions and event scope
Events->>Accommodation : Ensure guest slot exists
Accommodation-->>Events : Slot created / updated
Events->>Bridge : issue_accommodation_for_assignment(...)
Bridge->>Email : Send completion email with token link
Note over Email : Best-effort; failures logged
Events-->>Organizer : Assignment active
```

**Diagram sources**
- [guest_coordination_service.py:749-800](file://app/events/guest_coordination_service.py#L749-L800)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)

## Detailed Component Analysis

### GuestRegistration Model
GuestRegistration tracks per-booking guest identity, documents, verification, and lifecycle state. It supports:
- Primary and secondary guests via relationship_type.
- Optional identity documents and expiry.
- Verification status and audit fields.
- Host override and removal with reasons.
- Cross-module reference to transport bookings.

```mermaid
classDiagram
class GuestRegistration {
+BigInteger booking_id
+BigInteger guest_user_id
+String guest_name
+String guest_email
+String guest_phone
+String relationship_type
+Integer age
+Date date_of_birth
+String nationality
+String id_document_type
+String id_document_number
+String id_document_url
+Date id_document_expiry
+String status
+Boolean is_verified
+DateTime verified_at
+BigInteger verified_by
+Boolean host_override
+Text host_override_reason
+DateTime host_override_at
+BigInteger host_override_by
+BigInteger event_assignment_id
+BigInteger transport_booking_id
+Text notes
+String registration_source
+Boolean is_active
+Boolean is_placeholder
+BigInteger replaces_registration_id
+DateTime removed_at
+BigInteger removed_by_user_id
+Text removed_reason
+String import_batch_id
+mark_completed(verified_by_user_id)
+mark_skipped(reason, overridden_by_user_id)
+remove(removed_by_user_id, reason)
}
```

**Diagram sources**
- [guest_registration.py:17-166](file://app/accommodation/models/guest_registration.py#L17-L166)

**Section sources**
- [guest_registration.py:17-166](file://app/accommodation/models/guest_registration.py#L17-L166)

### GuestProfile System
GuestProfile stores reusable guest preferences and loyalty metrics tied to a User:
- Preferred currency/language.
- Special requests template, dietary restrictions, accessibility needs.
- Loyalty points, total stays, total spent, last stay date.
- Communication preferences and internal notes.

```mermaid
classDiagram
class GuestProfile {
+BigInteger guest_user_id
+String preferred_currency
+String preferred_language
+Text special_requests_template
+Text dietary_restrictions
+Text accessibility_needs
+Integer loyalty_points
+Integer total_stays
+Numeric total_spent
+Date last_stay_date
+Boolean marketing_opt_in
+Boolean sms_notifications
+Boolean email_notifications
+Text internal_notes
+add_stay(nights, amount)
}
```

**Diagram sources**
- [guest_profile.py:17-87](file://app/accommodation/models/guest_profile.py#L17-L87)

**Section sources**
- [guest_profile.py:17-87](file://app/accommodation/models/guest_profile.py#L17-L87)

### SpecialRequest Service and Model
Special requests are centralized and host-actionable:
- BookingSpecialRequest ties a request to a booking and optionally to a guest registration.
- SpecialRequestService validates inputs, enforces allowed sources, and persists requests.

```mermaid
classDiagram
class BookingSpecialRequest {
+BigInteger booking_id
+BigInteger guest_registration_id
+BigInteger requested_by_user_id
+String request_type
+Text request_text
+String source
+String status
+Text host_response_note
+BigInteger responded_by_user_id
+DateTime responded_at
+DateTime created_at
}
class SpecialRequestService {
+add_request(booking_id, request_text, request_type, guest_registration_id, requested_by_user_id, source)
+get_for_booking(booking_id)
}
BookingSpecialRequest --> BookingSpecialRequest : "booked by"
SpecialRequestService --> BookingSpecialRequest : "creates"
```

**Diagram sources**
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)

**Section sources**
- [special_request.py:12-61](file://app/accommodation/models/special_request.py#L12-L61)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)

### Registration Workflow: From Confirmation to Check-In
Guests can register themselves during checkout or later via a dashboard flow. Hosts can override incomplete registrations to allow check-in.

```mermaid
flowchart TD
Start(["Start"]) --> Confirm["Booking confirmed"]
Confirm --> SelfReg{"Guest self-registration?"}
SelfReg --> |Yes| CreateReg["Create GuestRegistration row"]
CreateReg --> AddReq["Optional: add special request"]
AddReq --> Redirect["Redirect to roster or my bookings"]
SelfReg --> |No| HostOverride{"Host override needed?"}
HostOverride --> |Yes| MarkSkipped["Mark registration skipped with reason"]
MarkSkipped --> CheckIn["Allow check-in"]
HostOverride --> |No| Pending["Await guest registration"]
Pending --> CheckIn
Redirect --> End(["End"])
CheckIn --> End
```

**Diagram sources**
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)
- [routes.py:3732-3789](file://app/accommodation/routes.py#L3732-L3789)

**Section sources**
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)
- [routes.py:3732-3789](file://app/accommodation/routes.py#L3732-L3789)

### Event Guest Management and Communication
Event-side guest management provides account-independent operations:
- Create, edit, archive guests.
- Import bulk guests.
- Link or merge guests to accounts.
- Notify individual or bulk guests.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant GM as "GuestManagement Routes"
participant Notif as "NotificationService"
Admin->>GM : POST create_guest(event_ref)
GM->>GM : Validate permissions
GM->>GM : Persist EventGuest
GM-->>Admin : guest_ref
Admin->>GM : POST notify_guest(event_ref, guest_ref)
GM->>Notif : send(title, message, channels)
Notif-->>GM : result
GM-->>Admin : success/failure
```

**Diagram sources**
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)
- [guest_management.py:440-460](file://app/events/guest_management.py#L440-L460)

**Section sources**
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)
- [guest_management.py:440-460](file://app/events/guest_management.py#L440-L460)

### Coordination Between Hosts and Guests
Hosts coordinate guests through:
- Assignments managed by GuestCoordinationService.
- Bridge-generated completion links for guests to finalize registration.
- Notifications sent via NotificationService.

```mermaid
sequenceDiagram
participant Host as "Host Dashboard"
participant GCS as "GuestCoordinationService"
participant BR as "AccommodationBridge"
participant NS as "NotificationService"
Host->>GCS : assign_accommodation(registration_ref, booking_ref)
GCS->>BR : issue_accommodation_for_assignment(...)
BR->>NS : Send completion email with token link
NS-->>BR : Delivery attempted (best effort)
GCS-->>Host : Assignment active
```

**Diagram sources**
- [guest_coordination_service.py:749-800](file://app/events/guest_coordination_service.py#L749-L800)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)

**Section sources**
- [guest_coordination_service.py:749-800](file://app/events/guest_coordination_service.py#L749-L800)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)

## Dependency Analysis
High-level dependencies:
- Events.GuestCoordinationService depends on permissions, audit events, and module availability checks.
- Events.AccommodationBridge depends on AccommodationCoordinationContract and NotificationService.
- Accommodation routes depend on GuestRegistration and SpecialRequestService.
- SpecialRequestService depends on BookingSpecialRequest model.

```mermaid
graph LR
GCS["GuestCoordinationService"] --> PERM["Permissions"]
GCS --> AUDIT["Audit Events"]
GCS --> MOD["Module Flags"]
BR["AccommodationBridge"] --> ACC_CONTRACT["AccommodationCoordinationContract"]
BR --> NOTIFY["NotificationService"]
ROUTES["Accommodation Routes"] --> GR["GuestRegistration"]
ROUTES --> SRS["SpecialRequestService"]
SRS --> SR["BookingSpecialRequest"]
```

**Diagram sources**
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)

**Section sources**
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:45-77](file://app/events/accommodation_bridge.py#L45-L77)
- [routes.py:3610-3652](file://app/accommodation/routes.py#L3610-L3652)
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)

## Performance Considerations
- Use pagination and filtering when listing guests or journeys to avoid large payloads.
- Prefer indexed queries for guest registration lookups (booking_id, guest_user_id, status).
- Keep special request writes lightweight; validate early and fail fast.
- Avoid heavy computations in notification paths; rely on best-effort delivery and logging.
- For bulk operations (imports, notifications), batch commits and limit payload sizes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid request source: ensure source is one of checkout, confirmation_prompt, dashboard, guest_self_registration.
- Missing request text: SpecialRequestService requires non-empty text.
- Permission errors: verify granular permissions for guest.create, guest.edit, guest.archive, guest.import, guest.link_account, guest.merge, journey.view, notify.guest, notify.bulk.
- Assignment failures: check module availability flags and provider capability checks.
- Email delivery: invalid emails are skipped; check logs for exceptions.

**Section sources**
- [special_request_service.py:9-47](file://app/accommodation/services/special_request_service.py#L9-L47)
- [guest_management.py:135-171](file://app/events/guest_management.py#L135-L171)
- [guest_coordination_service.py:99-166](file://app/events/guest_coordination_service.py#L99-L166)
- [accommodation_bridge.py:79-133](file://app/events/accommodation_bridge.py#L79-L133)

## Conclusion
Guest coordination and registrations combine robust models, clear services, and well-defined boundaries between Events and Accommodation. GuestRegistration captures per-booking identity and verification, GuestProfile stores reusable preferences, and SpecialRequestService centralizes request handling. The coordination service orchestrates assignments and triggers bridge actions to ensure guests receive completion links and necessary communications. With proper permissions, validation, and audit trails, the system supports scalable, privacy-conscious guest management across individual and group scenarios.

[No sources needed since this section summarizes without analyzing specific files]