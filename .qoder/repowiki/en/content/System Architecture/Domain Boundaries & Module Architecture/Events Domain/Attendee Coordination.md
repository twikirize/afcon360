# Attendee Coordination

<cite>
**Referenced Files in This Document**
- [models.py](file://app/events/models.py)
- [services.py](file://app/events/services.py)
- [sale_guard.py](file://app/events/sale_guard.py)
- [qr.py](file://app/utils/qr.py)
- [tasks.py](file://app/events/tasks.py)
- [routes_organizer.py](file://app/events/routes_organizer.py)
- [payment_service.py](file://app/events/payment_service.py)
- [native_event_service.py](file://app/events/native_event_service.py)
- [permissions.py](file://app/events/permissions.py)
- [test_registration_flow.py](file://tests/test_registration_flow.py)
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
This document explains the Attendee Coordination subsystem for event registration, ticket management, and access control. It covers:
- Registration workflows with form validation, payment integration, and confirmation
- Waitlist handling for oversubscribed events with automatic promotion when capacity is released
- Ticket generation with unique identifiers and QR codes, plus verification at entry
- Access control and permission checks for check-in and attendee management
- Attendee profile and registration history views
- Group registrations and bulk operations
- Sale guard system to prevent overbooking and manage high-demand onsales

## Project Structure
Attendee coordination spans several modules under the events domain:
- Data models define Event, TicketType, and EventRegistration entities
- Services implement registration, waitlist, cancellation, discount validation, and dashboards
- Sale guard enforces global/per-event sale modes via Redis-backed flags
- QR utilities generate inline QR images for tickets
- Tasks handle background processing such as waitlist auto-conversion
- Routes expose organizer-facing features like waitlist counts
- Payment service supports third-party and group bookings
- Native event service serializes registration data for mobile clients
- Permissions enforce check-in and management rules

```mermaid
graph TB
subgraph "Events Domain"
M["Models<br/>Event, TicketType, EventRegistration"]
S["Services<br/>Registration, Waitlist, Cancellation"]
SG["Sale Guard<br/>Global/Per-event Modes"]
T["Tasks<br/>Waitlist Auto-conversion"]
R["Routes<br/>Organizer Dashboards"]
P["Permissions<br/>Check-in & Management"]
end
subgraph "Support"
Q["QR Utils<br/>Inline QR Generation"]
PS["Payment Service<br/>Third-party & Group"]
NE["Native Event Service<br/>Mobile Serialization"]
end
M --> S
S --> Q
S --> T
S --> PS
SG --> S
R --> S
P --> S
NE --> S
```

**Diagram sources**
- [models.py:146-800](file://app/events/models.py#L146-L800)
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [routes_organizer.py:83-108](file://app/events/routes_organizer.py#L83-L108)
- [payment_service.py:513-548](file://app/events/payment_service.py#L513-L548)
- [native_event_service.py:237-259](file://app/events/native_event_service.py#L237-L259)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

**Section sources**
- [models.py:146-800](file://app/events/models.py#L146-L800)
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [routes_organizer.py:83-108](file://app/events/routes_organizer.py#L83-L108)
- [payment_service.py:513-548](file://app/events/payment_service.py#L513-L548)
- [native_event_service.py:237-259](file://app/events/native_event_service.py#L237-L259)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

## Core Components
- Event, TicketType, and EventRegistration models provide the core data structures for events, ticket tiers, and attendee records. They include unique constraints, indexes, and helper methods for references and seat management.
- EventService implements registration flows (optimistic and pessimistic), waitlist add, cancellation, discount validation, and dashboard queries.
- SaleGuard provides a feature flag mechanism to block or redirect sales during high demand.
- QR utility generates base64-encoded PNG QR codes suitable for embedding in emails and pages.
- Background tasks convert waitlisted entries into confirmed registrations when capacity becomes available.
- Organizer routes surface pending waitlist counts across events.
- Payment service supports third-party and group booking creation with payment references.
- Native event service serializes registration details for mobile clients.
- Permissions module defines authorization for check-in and registration management.

**Section sources**
- [models.py:146-800](file://app/events/models.py#L146-L800)
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [routes_organizer.py:83-108](file://app/events/routes_organizer.py#L83-L108)
- [payment_service.py:513-548](file://app/events/payment_service.py#L513-L548)
- [native_event_service.py:237-259](file://app/events/native_event_service.py#L237-L259)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

## Architecture Overview
The attendee coordination flow integrates registration, payment, waitlist, and access control:

```mermaid
sequenceDiagram
participant Client as "Client App"
participant Routes as "Event Routes"
participant Guard as "Sale Guard"
participant Service as "EventService"
participant Models as "Event/TicketType/Registration"
participant QR as "QR Utils"
participant Tasks as "Background Tasks"
Client->>Routes : "Register for event"
Routes->>Guard : "Check sale mode"
alt "open"
Guard-->>Routes : "Proceed"
Routes->>Service : "register_for_event(...)"
Service->>Models : "Validate event/ticket type"
Service->>Models : "Decrement capacity / reserve seat"
Service->>Models : "Create EventRegistration"
Service->>QR : "Generate QR code"
QR-->>Service : "Base64 QR image"
Service-->>Routes : "Registration + QR"
Routes-->>Client : "Confirmation"
else "waitlist_only/closed/paused"
Guard-->>Routes : "High demand / unavailable"
Routes-->>Client : "Redirect to waitlist or maintenance message"
end
Note over Tasks : "When capacity is released,<br/>background task promotes waitlist entries."
```

**Diagram sources**
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)

## Detailed Component Analysis

### Registration Workflow
- Entry points accept event identifier, user context, and registration data including ticket type, personal details, and optional group fields.
- The service determines attendee identity based on booking type (self, third-party, group).
- Validation includes event existence, ticket type availability, and duplicate checks by user/email.
- Capacity reservation uses atomic inventory decrement; sold-out conditions raise exceptions that are surfaced to callers.
- On success, a registration record is created with unique references and a QR token; QR code is generated and returned.
- Signals may be emitted to notify downstream systems about successful registration.

```mermaid
flowchart TD
Start(["Start Registration"]) --> ValidateEvent["Validate Event"]
ValidateEvent --> ValidateTicket["Validate Ticket Type"]
ValidateTicket --> CheckDuplicates{"Duplicate User/Email?"}
CheckDuplicates --> |Yes| ErrorDup["Return Duplicate Error"]
CheckDuplicates --> |No| ReserveCapacity["Reserve Seat"]
ReserveCapacity --> SoldOut{"Sold Out?"}
SoldOut --> |Yes| ErrorSoldOut["Return Sold Out Error"]
SoldOut --> |No| CreateReg["Create EventRegistration"]
CreateReg --> GenerateRefs["Generate Refs & QR Token"]
GenerateRefs --> GenQR["Generate QR Code"]
GenQR --> EmitSignals["Emit Registration Signals"]
EmitSignals --> ReturnResult["Return Registration + QR"]
```

**Diagram sources**
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)

**Section sources**
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)

### Form Validation and Payment Integration
- Registration data includes full name, email, phone, nationality, ID number/type, and ticket type selection.
- For paid events, payment status is set to pending until payment completes; free events are immediately confirmed.
- Third-party and group bookings create or link attendee users and track booked_by_user_id, group_booking_id, group_index, and group_label.
- Discount codes can be validated and applied before finalizing registration.

Key behaviors:
- Email normalization and uniqueness checks per event
- Booking type branching for attendee resolution
- Inventory reservation via atomic decrement
- Payment status transitions tied to ticket price

**Section sources**
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)
- [payment_service.py:513-548](file://app/events/payment_service.py#L513-L548)

### Confirmation Workflows
- Successful registration returns a registration dictionary and an inline QR code image.
- Mobile clients receive serialized registration data including registration reference, ticket number, and QR code.
- Events may emit signals to trigger post-registration services (e.g., notifications, service offers).

**Section sources**
- [services.py:2487-2502](file://app/events/services.py#L2487-L2502)
- [native_event_service.py:237-259](file://app/events/native_event_service.py#L237-L259)

### Waitlist System and Automatic Promotion
- When an event is sold out, attendees can be added to a waitlist with position tracking and optional ticket type preference.
- The service ensures no duplicate waitlist entries and assigns positions based on existing pending entries.
- Background tasks periodically promote waitlisted entries to confirmed registrations when capacity is released, using the same registration logic and generating QR codes.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant Service as "EventService"
participant DB as "Database"
participant Task as "Celery Task"
Client->>Service : "Add to waitlist"
Service->>DB : "Insert Waitlist entry"
DB-->>Service : "Position assigned"
Service-->>Client : "Waitlist confirmation"
Note over Task : "On capacity release"
Task->>DB : "Query pending waitlist entries"
Task->>Service : "register_for_event_optimistic(...)"
Service->>DB : "Create Registration + QR"
Task->>DB : "Mark entry converted"
```

**Diagram sources**
- [services.py:1664-1692](file://app/events/services.py#L1664-L1692)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)

**Section sources**
- [services.py:1664-1692](file://app/events/services.py#L1664-L1692)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [test_registration_flow.py:258-291](file://tests/test_registration_flow.py#L258-L291)

### Ticket Generation, Unique Identifiers, and Verification
- Each registration receives:
  - registration_ref: human-readable unique reference
  - ticket_number: unique ticket number
  - qr_token: unique token used to generate QR code
- QR codes are generated as base64 PNG images suitable for embedding in emails and web pages.
- Verification at entry relies on checking registration status, event scope, and permissions.

```mermaid
classDiagram
class Event {
+id
+slug
+name
+start_date
+end_date
}
class TicketType {
+id
+event_id
+name
+price
+capacity
+available_seats
}
class EventRegistration {
+id
+registration_ref
+ticket_number
+qr_token
+event_id
+ticket_type_id
+user_id
+status
+payment_status
}
Event "1" --> "*" EventRegistration : "has many"
TicketType "1" --> "*" EventRegistration : "has many"
```

**Diagram sources**
- [models.py:146-800](file://app/events/models.py#L146-L800)

**Section sources**
- [models.py:654-800](file://app/events/models.py#L654-L800)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)

### Access Control and Check-in
- Check-in requires appropriate permissions scoped to the event.
- Permission checks ensure only authorized users can check in attendees or manage registrations.
- The dispatcher maps action names to specific permission functions, including check-in.

```mermaid
flowchart TD
Request["Check-in Request"] --> Auth["Authenticate User"]
Auth --> Perm["require_event_permission('check_in')"]
Perm --> Allowed{"Authorized?"}
Allowed --> |Yes| UpdateStatus["Set checked_in_at & status"]
Allowed --> |No| Deny["Return Forbidden"]
UpdateStatus --> Done(["Complete"])
Deny --> End(["Exit"])
```

**Diagram sources**
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

**Section sources**
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

### Attendee Profile Management and Registration History
- Attendee dashboards aggregate upcoming and past registrations, attended counts, and total spent.
- Registrations are enriched with assignment data where applicable.
- Queries are optimized to avoid N+1 issues by eager loading events and assignments.

Key capabilities:
- List upcoming and past registrations
- Count attended events
- Sum registration fees
- Include assignment details if present

**Section sources**
- [services.py:2082-2175](file://app/events/services.py#L2082-L2175)

### Group Registrations and Bulk Operations
- Group bookings support multiple attendees under a single group label and index.
- Payment service creates registrations for each attendee with shared group metadata and payment reference.
- Bulk upload endpoints validate mode and permissions, load attendees, and create registrations while preserving group context.

Important considerations:
- Group label and index preserve ordering and grouping semantics
- Third-party bookings link attendee users and track booked_by_user_id
- Errors per attendee are aggregated and raised together

**Section sources**
- [payment_service.py:513-548](file://app/events/payment_service.py#L513-L548)
- [services.py:2334-2508](file://app/events/services.py#L2334-L2508)

### Special Accommodations and Assignments
- Attendees can have assignments linking to accommodation, transport, or meal bookings.
- Assignment creation associates event context and optional managed_by and notes.
- Audit logging captures changes to assignments when available.

**Section sources**
- [services.py:2593-2650](file://app/events/services.py#L2593-L2650)

### Sale Guard System
- Global and per-event sale modes control whether sales proceed, redirect to waitlist, or pause entirely.
- The decorator enforces mode checks on reserve/confirm endpoints and returns standardized responses.
- Modes include open, waitlist_only, paused, and closed.

Operational behavior:
- Redis-backed keys store current mode with TTL
- Fallback to app config when Redis is unavailable
- High demand returns 409 with guidance to join waitlist
- Unavailable sales return 503 with maintenance messaging

**Section sources**
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)

### Organizer Waitlist Management
- Organizer routes compute pending waitlist counts grouped by event.
- Templates display counts and provide navigation to event dashboards.
- A dedicated per-event waitlist view can be integrated later by changing target endpoint.

**Section sources**
- [routes_organizer.py:83-108](file://app/events/routes_organizer.py#L83-L108)

## Dependency Analysis
Attendee coordination depends on:
- Database models for integrity and indexing
- Redis for idempotency and sale mode flags
- Celery for background waitlist conversion
- Wallet/Payment services for transactional payments
- Permissions for access control
- QR utilities for ticket visualization

```mermaid
graph LR
Models["Models"] --> Services["Services"]
Services --> Redis["Redis (Idempotency/Sale Mode)"]
Services --> Celery["Celery (Tasks)"]
Services --> Wallet["Wallet/Payment"]
Services --> Permissions["Permissions"]
Services --> QR["QR Utils"]
Routes["Routes"] --> Services
Native["Native Event Service"] --> Services
```

**Diagram sources**
- [services.py:48-116](file://app/events/services.py#L48-L116)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

**Section sources**
- [services.py:48-116](file://app/events/services.py#L48-L116)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [tasks.py:361-441](file://app/events/tasks.py#L361-L441)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

## Performance Considerations
- Use optimistic registration paths to reduce locking overhead while relying on database uniqueness constraints as fallback.
- Eager load related entities (events, assignments) to avoid N+1 queries in dashboards.
- Leverage PostgreSQL sequences for race-condition-free ticket numbering.
- Cache availability and sale modes in Redis for fast reads.
- Batch background tasks for waitlist conversion with limits and continuation scheduling.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Sold out errors: Ensure capacity is released or enable waitlist promotion; verify inventory decrement calls.
- Duplicate registration errors: Check user/email uniqueness constraints and third-party attendee resolution.
- Sale mode blocking: Inspect Redis keys for global/per-event modes; confirm decorator usage on endpoints.
- QR generation failures: Validate input data and error correction settings; handle empty outputs gracefully.
- Permission denied on check-in: Verify require_event_permission mapping and user roles.

**Section sources**
- [services.py:2503-2508](file://app/events/services.py#L2503-L2508)
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [qr.py:1-58](file://app/utils/qr.py#L1-L58)
- [permissions.py:1180-1328](file://app/events/permissions.py#L1180-L1328)

## Conclusion
The Attendee Coordination subsystem provides robust registration, ticketing, and access control capabilities. It integrates form validation, payment flows, waitlist automation, and secure verification mechanisms. With clear separation of concerns across models, services, guards, and utilities, it supports scalable event operations, group bookings, and organizer management while maintaining strong consistency and performance characteristics.

[No sources needed since this section summarizes without analyzing specific files]