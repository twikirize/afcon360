# Events & Gatherings Domain

<cite>
**Referenced Files in This Document**
- [models.py](file://app/events/models.py)
- [services.py](file://app/events/services.py)
- [routes.py](file://app/events/routes.py)
- [scanner.html](file://templates/events/organizer/scanner.html)
- [attendees.html](file://templates/events/organizer/attendees.html)
- [analytics.html](file://templates/events/organizer/analytics.html)
- [events_hub.html](file://templates/events/events_hub.html)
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
This document describes the Events and Gatherings domain with a focus on event lifecycle management, registration and ticketing, attendee coordination, check-in operations, organizer dashboards, accommodation integration, API endpoints, and scalability for large events. The domain is implemented as a Flask module under `app/events`, with models defining the data schema, services encapsulating business logic, routes exposing HTTP endpoints, and templates rendering user interfaces.

## Project Structure
The Events module follows a layered structure:
- Models define entities such as Event, TicketType, EventRegistration, Waitlist, EventRole, EventAssignment, EventGuest, and related audit tables.
- Services implement business rules including availability checks, registration workflows, QR code generation, check-in validation, and dashboard metrics.
- Routes expose public, attendee, organizer, and administrative endpoints.
- Templates provide UIs for scanning tickets, viewing attendees, analytics, and hub dashboards.

```mermaid
graph TB
subgraph "Flask Module"
R["Routes<br/>HTTP entry points"]
S["Services<br/>Business logic"]
M["Models<br/>Data schema"]
T["Templates<br/>UI views"]
end
subgraph "External Modules"
W["Wallet / Payments"]
A["Accommodation"]
I["Identity / Users"]
C["Redis / Cache"]
end
R --> S
S --> M
S --> W
S --> A
S --> I
S --> C
R --> T
```

**Diagram sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [models.py:140-220](file://app/events/models.py#L140-L220)

**Section sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [models.py:140-220](file://app/events/models.py#L140-L220)

## Core Components
- Event model: represents an event with organizer relationships, venue information, capacity, scheduling, moderation, and ownership transfer.
- TicketType model: defines pricing tiers, capacity, availability windows, and sold-out status.
- EventRegistration model: records attendee enrollment, ticket type, payment status, QR token, group booking fields, and check-in state.
- EventAssignment and EventGuest: coordinate attendees and guests across accommodations, transport, meals, and groups.
- EventRole and OrganizerProfile: manage staff permissions and organizer capabilities.
- Waitlist and DiscountCode: support waitlisting and promotional pricing.

Key responsibilities:
- Lifecycle transitions are validated and logged via moderation logs.
- Registration gates enforce availability, deadlines, and capacity.
- QR tokens are HMAC-signed to prevent tampering.
- Group bookings and third-party registrations are supported with deduplication and ordering.

**Section sources**
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [models.py:556-645](file://app/events/models.py#L556-L645)
- [models.py:654-847](file://app/events/models.py#L654-L847)
- [models.py:853-965](file://app/events/models.py#L853-L965)
- [models.py:971-1069](file://app/events/models.py#L971-L1069)
- [models.py:1076-1186](file://app/events/models.py#L1076-L1186)
- [models.py:1192-1245](file://app/events/models.py#L1192-L1245)
- [models.py:1251-1336](file://app/events/models.py#L1251-L1336)

## Architecture Overview
The system exposes HTTP endpoints that route through Flask to service methods. Services orchestrate database transactions, Redis-backed idempotency and caching, inventory reservation, payment processing, and QR code generation. Templates render dashboards and scanner UIs.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes"
participant Service as "EventService"
participant DB as "PostgreSQL"
participant Redis as "Redis Cache"
participant Wallet as "Wallet/Payments"
Client->>Routes : POST /api/<identifier>/register
Routes->>Service : register_for_event(...)
Service->>DB : Validate event + ticket types
Service->>Redis : Idempotency check (optional)
Service->>DB : Check availability + capacity
Service->>Wallet : Process payment (if paid)
Wallet-->>Service : Payment result
Service->>DB : Create registration + QR token
Service-->>Routes : Registration + QR
Routes-->>Client : JSON or redirect
```

**Diagram sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1481-1600](file://app/events/services.py#L1481-L1600)

## Detailed Component Analysis

### Event Model and Lifecycle
The Event model stores core event metadata, venue timezone, scheduling, capacity, and moderation fields. It supports:
- Creator vs owner separation with immutable creator and mutable current owner.
- Status transitions enforced by allowed transitions and moderation logs.
- Soft delete (ARCHIVED) and admin removal (DELETED).
- Ownership transfer requests and logs.

```mermaid
classDiagram
class Event {
+public_id
+slug
+name
+venue
+timezone_name
+start_date
+end_date
+max_capacity
+status
+organizer_id
+current_owner_type
+current_owner_id
+transition_to(new_status, actor_id)
+soft_delete(user_id, reason)
+admin_remove(admin_id, reason)
}
class EventModerationLog {
+event_id
+user_id
+action
+from_status
+to_status
+reason
}
class EventTransferRequest {
+event_id
+requested_by_id
+status
+approve(approver_id)
}
Event "1" --> "*" EventModerationLog : "logs"
Event "1" --> "*" EventTransferRequest : "transfers"
```

**Diagram sources**
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [models.py:1016-1069](file://app/events/models.py#L1016-L1069)
- [models.py:971-1010](file://app/events/models.py#L971-L1010)

**Section sources**
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [models.py:971-1069](file://app/events/models.py#L971-L1069)

### Ticket Types and Pricing Tiers
TicketType defines per-event pricing tiers with capacity, availability windows, and sold-out detection. Capacity changes are delegated to atomic inventory primitives to avoid race conditions.

```mermaid
flowchart TD
Start(["Create TicketType"]) --> SetCapacity["Set capacity and available_seats"]
SetCapacity --> AvailabilityWindow{"available_from <= now <= available_until?"}
AvailabilityWindow --> |Yes| Active["is_active = True"]
AvailabilityWindow --> |No| Inactive["is_active = False"]
Active --> SoldOutCheck{"capacity > 0 AND remaining == 0?"}
SoldOutCheck --> |Yes| SoldOut["is_sold_out_flag = True"]
SoldOutCheck --> |No| Available["is_sold_out_flag = False"]
Inactive --> SoldOutCheck
```

**Diagram sources**
- [models.py:556-645](file://app/events/models.py#L556-L645)

**Section sources**
- [models.py:556-645](file://app/events/models.py#L556-L645)

### Registration Model and Attendee Enrollment
EventRegistration captures attendee details, ticket type, payment status, QR token, group booking identifiers, and check-in timestamps. It enforces uniqueness constraints and indexes for performance.

Key behaviors:
- Unique registration_ref, ticket_number, qr_token.
- Support for self, third-party, and group bookings.
- Deduplication by email and user_id where applicable.
- QR token generation includes HMAC signature for security.

```mermaid
classDiagram
class EventRegistration {
+registration_ref
+ticket_number
+qr_token
+full_name
+email
+phone
+nationality
+ticket_type_id
+payment_status
+status
+checked_in_at
+booked_by_user_id
+group_booking_id
+group_index
+generate_refs(event_slug, sequence)
}
class TicketType {
+id
+name
+price
+capacity
+available_from
+available_until
+is_active
}
EventRegistration --> TicketType : "belongs to"
```

**Diagram sources**
- [models.py:654-847](file://app/events/models.py#L654-L847)
- [models.py:556-645](file://app/events/models.py#L556-L645)

**Section sources**
- [models.py:654-847](file://app/events/models.py#L654-L847)

### QR Code Generation, Barcode Scanning, and Access Control
QR codes are generated from signed tokens containing registration references. Check-in validates the signature, lookup by registration reference, expiration, and duplicate check-in.

```mermaid
sequenceDiagram
participant Scanner as "Scanner UI"
participant Routes as "API Check-in"
participant Service as "EventService.check_in_attendee"
participant DB as "Registrations"
Scanner->>Routes : POST {qr_token, event_id}
Routes->>Service : validate_and_checkin(qr_token, user_id)
Service->>Service : Verify HMAC signature
Service->>DB : Lookup registration by registration_ref
Service->>Service : Check event end date and status
Service->>DB : Update checked_in_at and status
Service-->>Routes : Success + attendee info
Routes-->>Scanner : Valid / Failed response
```

**Diagram sources**
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [scanner.html:122-169](file://templates/events/organizer/scanner.html#L122-L169)

**Section sources**
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [scanner.html:122-169](file://templates/events/organizer/scanner.html#L122-L169)

### Organizer Dashboard, Attendee Lists, Analytics, and Reporting
Organizer dashboards display event stats, recent activity, and attendee lists. Attendee pages show grouped registrations, booker names, and statistics. Export functionality provides CSV downloads.

```mermaid
flowchart TD
A["Organizer Dashboard"] --> B["Event Stats"]
A --> C["Recent Registrations"]
A --> D["Recent Check-ins"]
B --> E["Total Registrations"]
B --> F["Checked-in Count"]
B --> G["Revenue"]
C --> H["Attendee List"]
H --> I["Group Size"]
H --> J["Booker Names"]
H --> K["Export CSV"]
```

**Diagram sources**
- [routes.py:297-316](file://app/events/routes.py#L297-L316)
- [routes.py:1175-1236](file://app/events/routes.py#L1175-L1236)
- [routes.py:595-632](file://app/events/routes.py#L595-L632)
- [events_hub.html:781-801](file://templates/events/events_hub.html#L781-L801)
- [events_hub.html:908-957](file://templates/events/events_hub.html#L908-L957)
- [attendees.html:1-38](file://templates/events/organizer/attendees.html#L1-L38)
- [analytics.html:1-35](file://templates/events/organizer/analytics.html#L1-L35)

**Section sources**
- [routes.py:297-316](file://app/events/routes.py#L297-L316)
- [routes.py:1175-1236](file://app/events/routes.py#L1175-L1236)
- [routes.py:595-632](file://app/events/routes.py#L595-L632)
- [events_hub.html:781-801](file://templates/events/events_hub.html#L781-L801)
- [events_hub.html:908-957](file://templates/events/events_hub.html#L908-L957)
- [attendees.html:1-38](file://templates/events/organizer/attendees.html#L1-L38)
- [analytics.html:1-35](file://templates/events/organizer/analytics.html#L1-L35)

### Accommodation Integration and Transport Coordination
Event cancellation triggers accommodation booking cancellations with refunds according to policy. Assignments link attendees to accommodations, transport, meals, and community hosts.

```mermaid
flowchart TD
CancelEvent["Cancel Event"] --> FindBookings["Find linked Accommodation Bookings"]
FindBookings --> CancelBooking["Cancel Booking with Refund Policy"]
CancelBooking --> LogResult["Log success/failure"]
Assignments["EventAssignments"] --> Acc["Accommodation Booking ID"]
Assignments --> Trans["Transport Booking ID"]
Assignments --> Meal["Meal Booking ID"]
```

**Diagram sources**
- [services.py:682-717](file://app/events/services.py#L682-L717)
- [models.py:1141-1186](file://app/events/models.py#L1141-L1186)

**Section sources**
- [services.py:682-717](file://app/events/services.py#L682-L717)
- [models.py:1141-1186](file://app/events/models.py#L1141-L1186)

### API Endpoints Summary
- Event creation and editing: `/create`, `/<identifier>/edit`
- Registration: `/<identifier>/register`
- Confirmation: `/registration-confirmation/<reg_ref>`
- Check-in: `/api/checkin`
- Check-in stats: `/api/<event_slug>/checkin-stats`
- Attendee export: `/<identifier>/export`
- Moderation: `/<identifier>/approve`, `reject`, `suspend`, `reactivate`, `pause`, `resume`, `delete`

These endpoints integrate with services for validation, availability, payments, and QR handling.

**Section sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [routes.py:1112-1172](file://app/events/routes.py#L1112-L1172)
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [routes.py:1350-1570](file://app/events/routes.py#L1350-L1570)

## Dependency Analysis
The Events module depends on:
- Identity/User models for organizer, attendee, and staff roles.
- Wallet/Payment services for paid registrations.
- Accommodation services for booking cancellations and assignment links.
- Redis for idempotency guards and availability cache.
- Inventory primitives for atomic capacity decrements.

```mermaid
graph LR
Events["Events Module"] --> Identity["Identity/Users"]
Events --> Wallet["Wallet/Payments"]
Events --> Accommodation["Accommodation"]
Events --> Redis["Redis Cache"]
Events --> Inventory["Inventory Primitives"]
```

**Diagram sources**
- [services.py:73-116](file://app/events/services.py#L73-L116)
- [services.py:1481-1600](file://app/events/services.py#L1481-L1600)
- [services.py:682-717](file://app/events/services.py#L682-L717)

**Section sources**
- [services.py:73-116](file://app/events/services.py#L73-L116)
- [services.py:1481-1600](file://app/events/services.py#L1481-L1600)
- [services.py:682-717](file://app/events/services.py#L682-L717)

## Performance Considerations
- Use Redis-backed singleflight and idempotency to prevent stampedes during sale opens.
- Avoid N+1 queries by using optimized service methods and preloading where needed.
- Leverage database indexes on frequently queried columns (event status, dates, registration status).
- Batch operations for group registrations and bulk exports.
- Rate limiting on high-frequency endpoints like check-in.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate registration attempts: rely on Redis idempotency and database unique constraints; return existing registration when detected.
- Sold-out errors: ensure inventory decrement is atomic and handle ReservationInventoryError gracefully.
- Invalid QR codes: verify HMAC signature and payload format; reject tampered tokens.
- Timezone misconfiguration: require IANA timezone for venue-local deadlines; fail closed if unresolved.
- Permission errors: enforce event owner and staff role checks before check-in and moderation actions.

**Section sources**
- [services.py:73-116](file://app/events/services.py#L73-L116)
- [services.py:1481-1600](file://app/events/services.py#L1481-L1600)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [routes.py:502-552](file://app/events/routes.py#L502-L552)

## Conclusion
The Events and Gatherings domain provides a robust foundation for managing event lifecycles, registrations, ticketing, attendee coordination, and real-time check-ins. It integrates with accommodation and transport services, supports scalable operations through caching and atomic inventory control, and offers comprehensive dashboards and reporting for organizers. Proper use of models, services, and routes ensures secure, auditable, and performant event management at scale.

[No sources needed since this section summarizes without analyzing specific files]