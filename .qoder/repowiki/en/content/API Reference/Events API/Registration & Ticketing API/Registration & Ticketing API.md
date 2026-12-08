# Registration & Ticketing API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [services.py](file://app/events/services.py)
- [models.py](file://app/events/models.py)
- [constants.py](file://app/events/constants.py)
- [payment_service.py](file://app/events/payment_service.py)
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
This document provides detailed API documentation for event registration and ticketing endpoints. It covers HTTP methods, URL patterns, request/response schemas, attendee registration fields, ticket type selection, group bookings, payment processing, state transitions, capacity validation, waitlist handling, idempotency, concurrency safeguards, and practical client implementation examples for individual and group flows.

## Project Structure
The registration and ticketing functionality is implemented under the events module:
- Routes define public and authenticated endpoints for registration and related operations.
- Services implement business logic including registration, inventory management, discounts, and waitlist handling.
- Models define data structures for events, registrations, ticket types, and waitlist entries.
- Constants define status enums, booking types, and group size limits.
- Payment service integrates with wallet/ledger to record paid registrations.

```mermaid
graph TB
Client["Client App"] --> Routes["Flask Routes<br/>app/events/routes.py"]
Routes --> Service["EventService<br/>app/events/services.py"]
Service --> Models["Models<br/>app/events/models.py"]
Service --> Constants["Constants<br/>app/events/constants.py"]
Service --> Inventory["Inventory Decrement<br/>decrement_capacity()"]
Service --> Payment["Payment Service<br/>app/events/payment_service.py"]
Models --> DB[("PostgreSQL")]
Inventory --> DB
Payment --> DB
```

**Diagram sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

**Section sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

## Core Components
- EventRegistration model stores attendee details, ticket info, payment status, booking context (self/third_party/group), and group metadata.
- Waitlist model supports waiting for availability with position tracking and conversion lifecycle.
- BookingType enum defines SELF, THIRD_PARTY, GROUP.
- EventStatus and RegistrationAvailability enums govern event lifecycle and registration window states.
- EventService.register_for_event_optimistic implements optimistic concurrency control, idempotency, discount application, capacity decrement, and QR generation.
- EventService.add_to_waitlist handles adding users to the waitlist.
- Payment service creates paid registrations and records ledger references.

Key responsibilities:
- Route layer validates inputs, enforces booking_type, checks duplicates, and orchestrates group registration.
- Service layer performs gate checks, discount validation, capacity reservation, registration creation, and QR code generation.
- Models provide schema and constraints; constants define enums and limits.

**Section sources**
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [models.py:853-889](file://app/events/models.py#L853-L889)
- [constants.py:198-206](file://app/events/constants.py#L198-L206)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

## Architecture Overview
The registration flow uses a layered architecture:
- Flask routes accept JSON or form payloads, validate booking_type, enforce group size limits, and call services.
- Services encapsulate business rules: gate checks, discount codes, capacity reservation, duplicate prevention, and QR generation.
- Models persist registrations and waitlist entries.
- Inventory decrement ensures atomic capacity reservation.
- Payment service integrates with wallet/ledger for paid tickets.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Flask Route<br/>routes.py"
participant S as "EventService<br/>services.py"
participant I as "Inventory<br/>decrement_capacity()"
participant M as "Models<br/>models.py"
participant P as "Payment Service<br/>payment_service.py"
C->>R : POST /api/event/<public_id>/register
R->>S : register_for_event_optimistic(...)
S->>S : Gate checks + discount validation
S->>I : decrement_capacity(ticket_type_id, 1)
I-->>S : success or ReservationInventoryError
S->>M : Create EventRegistration
S->>S : Generate QR token
S-->>R : {registration_ref, qr_code}
R-->>C : 200 OK or error
Note over S,P : For paid events, payment_service creates paid registration
```

**Diagram sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

## Detailed Component Analysis

### Registration Endpoints
- Endpoint: POST /api/event/<public_id>/register
- Accepts JSON or form data.
- Validates event existence, expiration, and registration gates.
- Supports booking_type values: self, third_party, group.
- Enforces group size limit via MAX_INLINE_GROUP_SIZE.
- Returns registration_ref and qr_code on success.

Request schema (JSON):
- full_name: string (attendee name)
- email: string (lowercased)
- phone: string (optional)
- nationality: string (optional)
- id_number: string (optional)
- id_type: string (default "national_id")
- ticket_type_id: integer (optional; selects ticket tier)
- discount_code: string (optional)
- booking_type: string ("self", "third_party", "group")
- group_attendees_data: string (JSON array of attendees for group)
- group_label: string (optional)
- idempotency_key: string (optional; prevents duplicates)

Response schema:
- success: boolean
- registration_ref: string (ER-{SLUG}-{SEQ})
- qr_code: string (signed token payload)
- redirect: string (confirmation page URL)
- errors: array (for partial failures in group flows)

Group flow specifics:
- If booking_type=group, server generates group_booking_id and processes primary registrant plus additional attendees.
- Pre-checks duplicates by email within the same event.
- Applies per-seat discount if provided.
- Returns partial success with errors when some attendees fail.

Idempotency:
- Optional idempotency_key prevents duplicate registrations.
- If key exists and registration already processed, returns existing registration reference.

Capacity and sold-out:
- Capacity decrement occurs atomically; failure raises SoldOutException.
- Route returns appropriate error for sold-out scenarios.

Gate checks:
- Event must be published and within registration window.
- Ticket type must be active and valid for the event.

**Section sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)

### Attendee Registration Fields
Fields stored in EventRegistration:
- full_name: string
- email: string (lowercased)
- phone: string
- nationality: string
- id_number: string
- id_type: string (default "national_id")
- ticket_type: string (name)
- ticket_number: string (TKT-{SLUG}-{SEQ})
- qr_token: string (signed payload)
- registration_fee: numeric
- payment_status: string ("free" or "pending"/"paid")
- status: string ("confirmed" or "pending_payment")
- booked_by_user_id: integer (FK to users.id)
- booking_type: string ("self", "third_party", "group")
- group_booking_id: string (UUID)
- group_index: integer
- group_label: string
- attendee_user_id: integer (FK to users.id)

These fields support individual and group registrations, track who booked, and enable QR-based entry.

**Section sources**
- [models.py:750-770](file://app/events/models.py#L750-L770)

### Ticket Type Selection
- If ticket_type_id is provided, the service fetches an active ticket type for the event.
- If not provided, the cheapest active ticket type is selected.
- If no active ticket types exist but the event has paid tiers or registration fee, registration is blocked.
- Free events create a temporary free ticket type if none exists.

Discount codes:
- Discount code is validated against the event and ticket type.
- Applied per seat; final price cannot go below zero.

**Section sources**
- [services.py:1524-1565](file://app/events/services.py#L1524-L1565)

### Group Bookings
- Server enforces MAX_INLINE_GROUP_SIZE (25).
- Generates group_booking_id and assigns group_index per attendee.
- Primary registrant is registered first; additional attendees are processed sequentially.
- Duplicate emails within the group are rejected.
- Errors are aggregated and returned alongside successful registrations.

Flow highlights:
- Pre-checks existing primary registration.
- Uses third_party booking_type for additional attendees.
- Stores group_label and group_index for traceability.

**Section sources**
- [routes.py:751-910](file://app/events/routes.py#L751-L910)
- [constants.py:320-322](file://app/events/constants.py#L320-L322)

### Payment Processing
- Paid events require payment integration.
- Payment service creates EventRegistration with payment_status set to "paid" and status "confirmed".
- Records wallet_txn_id linking to ledger transaction.
- Unit price override can be applied for specific cases.

Integration points:
- Payment reference is passed into registration creation.
- Free registrations bypass payment and set payment_status "free".

**Section sources**
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

### State Machine Transitions
Event lifecycle states and allowed transitions are defined centrally:
- DRAFT → PENDING_APPROVAL → APPROVED → PUBLISHED → COMPLETED → ARCHIVED
- Additional operational states: SUSPENDED, PAUSED, CANCELLED, DELETED
- Validation function enforces permitted transitions.

Registration availability states:
- NOT_OPEN, OPEN, CLOSED, SOLD_OUT, EXPIRED

Registration status:
- Free tickets: status "confirmed", payment_status "free"
- Paid tickets: status "pending_payment" until payment completes, then "confirmed"

Waitlist status:
- pending → converted (with timestamps and notification flags)

```mermaid
stateDiagram-v2
[*] --> Draft
Draft --> PendingApproval : submit
PendingApproval --> Approved : approve
PendingApproval --> Rejected : reject
Approved --> Published : publish
Published --> Suspended : suspend
Published --> Paused : pause
Published --> Completed : end_date passes
Published --> Cancelled : cancel
Suspended --> Published : resume
Paused --> Published : resume
Completed --> Archived : archive
Cancelled --> Archived : archive
Archived --> Deleted : hard_remove
Rejected --> Draft : edit
Rejected --> Archived : archive
Rejected --> Deleted : hard_remove
```

**Diagram sources**
- [constants.py:93-123](file://app/events/constants.py#L93-L123)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

**Section sources**
- [constants.py:93-123](file://app/events/constants.py#L93-L123)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

### Capacity Validation and Waitlist Handling
- Capacity is decremented atomically during registration; failure raises SoldOutException.
- If sold out, clients receive an error indicating tickets are unavailable.
- Waitlist allows users to join when capacity is unavailable; position is assigned based on current max position.
- Waitlist entries track notifications and conversion timestamps.

```mermaid
flowchart TD
Start(["Register Request"]) --> GateCheck["Gate Check<br/>event status + window"]
GateCheck --> GateOK{"Gate OK?"}
GateOK --> |No| ReturnError["Return 410 Error"]
GateOK --> |Yes| SelectTicket["Select Ticket Type"]
SelectTicket --> ApplyDiscount["Apply Discount Code"]
ApplyDiscount --> DecCap["Decrement Capacity"]
DecCap --> CapOK{"Capacity Available?"}
CapOK --> |No| SoldOut["Raise SoldOutException"]
CapOK --> |Yes| CreateReg["Create EventRegistration"]
CreateReg --> GenQR["Generate QR Token"]
GenQR --> Commit["Commit Transaction"]
Commit --> ReturnSuccess["Return registration_ref + qr_code"]
SoldOut --> ReturnError
```

**Diagram sources**
- [services.py:1590-1628](file://app/events/services.py#L1590-L1628)
- [services.py:1647-1687](file://app/events/services.py#L1647-L1687)

**Section sources**
- [services.py:1590-1628](file://app/events/services.py#L1590-L1628)
- [services.py:1647-1687](file://app/events/services.py#L1647-L1687)

### Idempotency Requirements
- Clients may supply idempotency_key to prevent duplicate registrations.
- Service checks key and returns existing registration if already processed.
- If key not provided, service generates one from user_id, event slug, and data hash.

Implementation notes:
- Duplicate detection includes checking existing registration for the attendee or booker depending on booking_type.
- Ensures safe retries without creating multiple registrations.

**Section sources**
- [services.py:1493-1513](file://app/events/services.py#L1493-L1513)
- [services.py:1574-1589](file://app/events/services.py#L1574-L1589)

### Concurrency Handling for High-Demand Events
- Optimistic concurrency with REPEATABLE_READ isolation and retry loop.
- Atomic capacity decrement prevents overselling.
- Rollback on serialization failures and exponential backoff retries.
- Group registration batches attendees while preserving atomicity per attendee.

Best practices:
- Use idempotency_key for client-side retries.
- Handle SoldOutException gracefully and offer waitlist option.
- Respect MAX_INLINE_GROUP_SIZE and use bulk upload for larger groups.

**Section sources**
- [services.py:1480-1644](file://app/events/services.py#L1480-L1644)
- [routes.py:751-910](file://app/events/routes.py#L751-L910)

### Practical Client Implementation Examples

Individual registration flow:
- Send POST /api/event/<public_id>/register with full_name, email, phone, nationality, ticket_type_id, booking_type=self.
- Include idempotency_key to handle retries.
- On success, store registration_ref and qr_code; redirect to confirmation page.

Group registration flow:
- Set booking_type=group and include group_attendees_data as JSON array with name, email, phone, nationality.
- Optionally provide group_label.
- Server returns partial results with errors; display per-attendee status.

Payment method integration:
- For paid events, ensure payment is completed before calling registration or pass payment_reference via payment service.
- Payment service sets payment_status="paid" and links wallet_txn_id.

Real-time availability updates:
- After successful registration, availability changes; clients should refresh event context or poll availability endpoint.
- Use QR code for check-in at venue.

Error scenarios:
- Sold-out events return SoldOutException; present waitlist option.
- Expired events return 410 with message.
- Duplicate registrations return existing registration reference when idempotency_key used.

**Section sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

## Dependency Analysis
- Routes depend on EventService for business logic.
- Services depend on Models for persistence and Constants for enums.
- Inventory decrement interacts with database to reserve capacity.
- Payment service depends on ledger models and transactions.

```mermaid
graph LR
Routes["routes.py"] --> Services["services.py"]
Services --> Models["models.py"]
Services --> Constants["constants.py"]
Services --> Inventory["inventory.py"]
Services --> Payment["payment_service.py"]
Models --> DB[("PostgreSQL")]
Inventory --> DB
Payment --> DB
```

**Diagram sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

**Section sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)
- [models.py:750-770](file://app/events/models.py#L750-L770)
- [constants.py:301-322](file://app/events/constants.py#L301-L322)
- [payment_service.py:575-606](file://app/events/payment_service.py#L575-L606)

## Performance Considerations
- Use idempotency_key to avoid duplicate work on retries.
- Batch group registrations carefully; respect MAX_INLINE_GROUP_SIZE.
- Leverage atomic capacity decrement to prevent overselling.
- Cache event context where possible; invalidate after registration.
- Monitor Redis-backed rate limiter availability; fallback allows requests when Redis is down.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Sold-out events: Handle SoldOutException; offer waitlist enrollment.
- Expired events: Return 410 with clear message; disable registration UI.
- Duplicate registrations: Use idempotency_key; return existing registration_ref.
- Invalid ticket type: Validate ticket_type_id against event; return 400.
- Group size exceeded: Enforce MAX_INLINE_GROUP_SIZE; guide to bulk upload.
- Payment failures: Ensure payment_reference is valid; verify wallet_txn_id linkage.

Debugging tips:
- Log registration attempts and errors in service layer.
- Inspect group_attendees_data parsing and per-attendee errors.
- Verify gate checks and discount code validation.

**Section sources**
- [routes.py:700-950](file://app/events/routes.py#L700-L950)
- [services.py:1480-1720](file://app/events/services.py#L1480-L1720)

## Conclusion
The registration and ticketing system provides robust APIs for individual and group bookings, with strong guarantees around capacity, idempotency, and concurrency. Clients should implement retries with idempotency keys, handle sold-out and expired scenarios gracefully, and integrate payment flows for paid events. The layered architecture ensures clear separation of concerns and maintainable evolution of features.

[No sources needed since this section summarizes without analyzing specific files]