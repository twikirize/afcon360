# Booking Lifecycle API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [routes_accommodation.py](file://app/events/routes_accommodation.py)
- [test_accommodation_lifecycle_verification.py](file://tests/test_accommodation_lifecycle_verification.py)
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
This document provides comprehensive API documentation for the accommodation booking lifecycle. It covers HTTP methods, URL patterns, request and response schemas, validation rules, pricing calculations, payment processing integration points, and the complete booking state machine from creation through confirmation, check-in, check-out, and cancellation. It also includes practical client implementation guidance for workflows, real-time status updates, conflict resolution, concurrency handling, idempotency requirements, and rollback mechanisms for failed transactions.

## Project Structure
The accommodation booking system is implemented as a Flask module with:
- Routes that expose REST endpoints for checkout options, event coordination, and administrative operations.
- A robust domain model for bookings, including statuses, payments, policies, and audit fields.
- A state machine governing valid transitions between booking states.
- Event-driven coordination routes for assigning attendees to hotel bookings.

```mermaid
graph TB
Client["Client App"] --> AccRoutes["Accommodation Routes<br/>app/accommodation/routes.py"]
Client --> EventRoutes["Event Accommodation Routes<br/>app/events/routes_accommodation.py"]
AccRoutes --> BookingModel["Booking Model<br/>app/accommodation/models/booking.py"]
AccRoutes --> StateMachine["Booking State Machine<br/>app/accommodation/state_machine/booking_states.py"]
EventRoutes --> CoordinationService["Guest Coordination Service"]
CoordinationService --> BookingModel
```

**Diagram sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:141-205](file://app/events/routes_accommodation.py#L141-L205)
- [booking.py:107-344](file://app/accommodation/models/booking.py#L107-L344)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

**Section sources**
- [routes.py:1-800](file://app/accommodation/routes.py#L1-L800)
- [routes_accommodation.py:1-273](file://app/events/routes_accommodation.py#L1-L273)
- [booking.py:1-800](file://app/accommodation/models/booking.py#L1-L800)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Core Components
- Booking model defines identifiers, relationships, pricing snapshots, payment tracking, cancellation policy snapshots, guest identity, group bookings, room assignment, and timestamps for lifecycle events.
- State machine enforces valid transitions across DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN, CHECKED_OUT, CLOSED, CANCELLED, NO_SHOW, EXPIRED, REFUNDED.
- Payment option endpoint returns enabled payment methods and property-specific capabilities based on amount and policy.
- Event accommodation routes provide inventory listing, assign/unassign attendees to hotel bookings, and bulk assignment via CSV.

Key responsibilities:
- Validation and enforcement of date ranges, guest counts, and room requests via database constraints and computed properties.
- Pricing calculation and totals computation at booking creation/update.
- Payment method discovery and policy-based eligibility.
- Idempotent operations via unique idempotency keys.
- Robust cancellation quoting using policy snapshots or fallback legacy logic.

**Section sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking.py:107-344](file://app/accommodation/models/booking.py#L107-L344)
- [booking.py:465-520](file://app/accommodation/models/booking.py#L465-L520)
- [booking.py:593-682](file://app/accommodation/models/booking.py#L593-L682)
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:71-138](file://app/events/routes_accommodation.py#L71-L138)
- [routes_accommodation.py:141-205](file://app/events/routes_accommodation.py#L141-L205)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Architecture Overview
The booking lifecycle integrates three layers:
- API layer: Flask routes exposing checkout options, event coordination, and admin utilities.
- Domain layer: Booking model encapsulating business rules, pricing, cancellations, and policy snapshots.
- State management: Explicit transition table ensuring only legal state changes occur.

```mermaid
sequenceDiagram
participant Client as "Client"
participant AccAPI as "Accommodation API"
participant Policy as "PaymentPolicyService"
participant Booking as "AccommodationBooking"
participant State as "BookingStateMachine"
Client->>AccAPI : GET /api/checkout/payment-options?property_id=&amount=
AccAPI->>Policy : get_allowed_options(property_id, amount)
Policy-->>AccAPI : {methods, limits, fees}
AccAPI-->>Client : {success, options}
Client->>AccAPI : POST /api/<slug>/accommodation/assign
AccAPI->>Booking : create/lookup booking by booking_ref
Booking->>State : validate transition (held→pending_payment/pending_approval)
State-->>Booking : allowed
Booking-->>AccAPI : assignment result
AccAPI-->>Client : {success, assignment_ref, status}
```

**Diagram sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:141-205](file://app/events/routes_accommodation.py#L141-L205)
- [booking.py:486-520](file://app/accommodation/models/booking.py#L486-L520)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Detailed Component Analysis

### Checkout Payment Options
- Method: GET
- Path: /api/checkout/payment-options
- Query parameters:
  - property_id: integer, required
  - amount: decimal string, optional; validated and coerced
- Response schema:
  - success: boolean
  - options: object containing enabled payment methods and property-specific capabilities
- Error handling:
  - Missing property_id → 400
  - Invalid amount → 400
  - Internal error → 500 with error message

Implementation notes:
- Uses PaymentPolicyService.get_allowed_options to compute eligible methods and limits.
- Rate-limited to 30 requests per minute.

**Section sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)

### Event Accommodation Inventory
- Method: GET
- Path: /api/<slug>/accommodation/inventory
- Authorization: login_required; organizer permission enforced
- Response schema:
  - success: boolean
  - inventory: object
    - hotels: array of booking summaries including property_ref, property_name, room_type, check_in, check_out, max_guests, nightly_rate, is_assigned, payment_timing, payment_status, amount_paid, amount_due
- Filtering:
  - Only non-deleted bookings with statuses held, confirmed, pending, pending_approval are included
  - Additional filter for checked_in/checked_out or future check_out dates
- Payment info lookup:
  - Latest payment record per booking determines payment_status and amounts

**Section sources**
- [routes_accommodation.py:71-138](file://app/events/routes_accommodation.py#L71-L138)

### Assign Attendee to Hotel Booking
- Method: POST
- Path: /api/<slug>/accommodation/assign
- Authorization: login_required; organizer permission enforced
- Request body:
  - registration_ref: string, required
  - booking_ref: string, required (alias inventory_ref or inventory_id accepted)
  - inventory_type: string, default 'hotel'
- Response schema:
  - success: boolean
  - assignment_ref: string
  - registration_ref: string
  - status: string
- Error handling:
  - Missing fields → 400 with INVALID_EVENT_RESOURCE
  - CoordinationError → 400 with code and message

Workflow:
- Validates organizer permissions
- Resolves registration and booking references
- Delegates to GuestCoordinationService.assign_accommodation
- Rolls back DB session on errors

**Section sources**
- [routes_accommodation.py:141-171](file://app/events/routes_accommodation.py#L141-L171)

### Unassign Attendee from Hotel Booking
- Method: POST
- Path: /api/<slug>/accommodation/unassign
- Authorization: login_required; cancel capability enforced
- Request body:
  - registration_ref: string, required
  - attendee_id: legacy field, optional numeric ID
- Response schema:
  - success: boolean
  - registration_ref: string
  - status: string
- Error handling:
  - Missing registration_ref → 400 with INVALID_EVENT_REGISTRATION
  - CoordinationError → 400 with code and message

Workflow:
- Validates organizer cancel capability
- Supports legacy attendee_id mapping to registration_ref
- Delegates to GuestCoordinationService.cancel with context 'accommodation'
- Rolls back DB session on errors

**Section sources**
- [routes_accommodation.py:174-205](file://app/events/routes_accommodation.py#L174-L205)

### Bulk Assign Attendees to Hotel Bookings
- Method: POST
- Path: /api/<slug>/accommodation/bulk-assign
- Authorization: login_required; organizer permission enforced
- Input:
  - file: multipart/form-data CSV with columns attendee_email, booking_ref, inventory_type
  - Max rows processed: 100
- Processing:
  - Parses CSV, skips invalid rows
  - Looks up confirmed EventRegistration by email
  - Builds list of assignments and calls GuestCoordinationService.bulk_assign
- Response:
  - success: boolean
  - Per-row results aggregated into result object
  - HTTP 207 if partial failures occur

**Section sources**
- [routes_accommodation.py:208-246](file://app/events/routes_accommodation.py#L208-L246)

### Booking Model: Data Contract and Business Rules
- Identifiers:
  - booking_reference: unique string
  - idempotency_key: unique string for idempotent operations
- Relationships:
  - property_id, room_type_id, guest_user_id, host_user_id, booked_by_user_id, booking_owner_id, primary_guest_id
- Dates and counts:
  - check_in, check_out, num_nights, num_guests, rooms_requested
- Pricing snapshot:
  - nightly_rate, cleaning_fee, service_fee, taxes, total_amount, currency
- Payment:
  - payment_method, payment_status, wallet_txn_id, paid_at
- Refund:
  - refund_amount, refunded_at
- Status:
  - status enum with new and legacy values
- Cancellation/approval:
  - cancelled_at, cancelled_by_user_id, cancellation_reason
  - host_approved_at, host_rejected_at, host_rejection_reason, approval_reason, approved_by_user_id
- Guest snapshot:
  - guest_name, guest_email, guest_phone, special_requests, host_message
- Context:
  - context_type, context_id, context_metadata
- Event orchestration:
  - event_id, event_participation_id
- Check-in/out tracking:
  - checked_in_at, checked_out_at, expires_at
  - hold_expires_at, approval_deadline, registration_deadline
- Owner identity:
  - booking_owner_id, owner_claimed_at, owner_email, claim_token_hash
- Multi-guest/third-party:
  - primary_guest fields, booking_type, group_booking_id, group_size, room_number
- Room assignment:
  - assigned_room_id, checked_in_by, checked_out_by, is_checked_in, is_checked_out
- Payment timing and amounts:
  - payment_timing, booking_flow_type, amount_paid, amount_due, deposit_amount, balance_due_date
- Security deposit:
  - security_deposit_amount, security_deposit_held, security_deposit_released_at
- Payment guarantee:
  - payment_guaranteed, guarantee_type
- Policy snapshot:
  - policy_snapshot JSON for immutable cancellation rules

Constraints and validations:
- Database-level checks enforce check_out > check_in, positive guests/rooms/nights, non-negative totals/deposit.
- Computed properties determine readiness for check-in, registration deadlines, and guest registration completeness.

Core methods:
- generate_reference: creates unique booking reference
- calculate_nights: computes nights from check_in/check_out
- calculate_totals: computes total_amount from components
- mark_paid: sets payment status and timestamp
- confirm: transitions to CONFIRMED via state machine
- cancel: validates cancellability, transitions to CANCELLED, records metadata, handles refunds

Cancellation quote engine:
- Resolves effective policy from snapshot, then property policy, then legacy fallback
- Determines phase (pre_checkin, mid_stay, no_show)
- Computes refundable_base, refund, fine, and messages
- Enforces permission rules based on user type (guest/host/platform)

**Section sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking.py:107-344](file://app/accommodation/models/booking.py#L107-L344)
- [booking.py:349-461](file://app/accommodation/models/booking.py#L349-L461)
- [booking.py:465-520](file://app/accommodation/models/booking.py#L465-L520)
- [booking.py:525-682](file://app/accommodation/models/booking.py#L525-L682)
- [booking.py:684-800](file://app/accommodation/models/booking.py#L684-L800)

### Booking State Machine
Valid transitions:
- DRAFT → HELD, CANCELLED
- HELD → PENDING_PAYMENT, PENDING_APPROVAL, EXPIRED, CANCELLED
- PENDING_PAYMENT → CONFIRMED, CANCELLED, EXPIRED
- PENDING_APPROVAL → CONFIRMED, CANCELLED
- CONFIRMED → CHECKED_IN, CANCELLED, NO_SHOW
- CHECKED_IN → CHECKED_OUT, CANCELLED
- CHECKED_OUT → CLOSED
- CANCELLED → terminal (no further transitions)

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> HELD : "hold reservation"
DRAFT --> CANCELLED : "cancel draft"
HELD --> PENDING_PAYMENT : "initiate payment"
HELD --> PENDING_APPROVAL : "await host approval"
HELD --> EXPIRED : "hold expired"
HELD --> CANCELLED : "cancel held"
PENDING_PAYMENT --> CONFIRMED : "payment successful"
PENDING_PAYMENT --> CANCELLED : "cancel pending payment"
PENDING_PAYMENT --> EXPIRED : "payment timeout"
PENDING_APPROVAL --> CONFIRMED : "host approves"
PENDING_APPROVAL --> CANCELLED : "host rejects/cancel"
CONFIRMED --> CHECKED_IN : "check-in"
CONFIRMED --> CANCELLED : "cancel confirmed"
CONFIRMED --> NO_SHOW : "no show"
CHECKED_IN --> CHECKED_OUT : "check-out"
CHECKED_IN --> CANCELLED : "cancel during stay"
CHECKED_OUT --> CLOSED : "close booking"
```

**Diagram sources**
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

**Section sources**
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

### Practical Client Implementation Examples

#### Booking Creation Workflow
- Step 1: Retrieve payment options for the property and amount.
- Step 2: Validate date range and guest count against property policies and database constraints.
- Step 3: Create booking with idempotency_key to prevent duplicate submissions.
- Step 4: Transition to HELD or PENDING_PAYMENT depending on payment flow.
- Step 5: Complete payment; upon success, transition to CONFIRMED.
- Step 6: Handle host approval path if applicable (PENDING_APPROVAL → CONFIRMED).

Notes:
- Use idempotency_key for all write operations to ensure safe retries.
- Respect rate limits on payment options endpoint.
- On failure, roll back transaction and return detailed error codes.

#### Real-Time Status Updates
- Poll or subscribe to status changes after assign/unassign operations.
- Display payment_status alongside booking status to inform users of payment progress.
- Show registration deadline warnings when registration_needs_attention is true.

#### Conflict Resolution
- If concurrent holds occur, rely on database constraints and state machine validation to reject invalid transitions.
- Implement retry with exponential backoff for transient OperationalError conditions.
- Use inventory endpoint to reconcile current availability before finalizing payment.

#### Concurrency Handling and Rollback
- Wrap multi-step flows in transactions; rollback on any step failure.
- Leverage unique constraints on booking_reference and idempotency_key to avoid duplicates.
- For bulk assignments, process in batches and report partial successes with 207 status.

[No sources needed since this section provides conceptual guidance]

## Dependency Analysis
The booking lifecycle depends on:
- Payment policy service for method eligibility and limits.
- Guest coordination service for event-to-booking assignment.
- State machine for enforcing legal transitions.
- Database constraints for data integrity and conflict prevention.

```mermaid
graph LR
PaymentOptions["GET /api/checkout/payment-options"] --> PolicySvc["PaymentPolicyService"]
Assign["POST /api/<slug>/accommodation/assign"] --> CoordSvc["GuestCoordinationService"]
Unassign["POST /api/<slug>/accommodation/unassign"] --> CoordSvc
BulkAssign["POST /api/<slug>/accommodation/bulk-assign"] --> CoordSvc
CoordSvc --> BookingModel["AccommodationBooking"]
BookingModel --> StateMachine["BookingStateMachine"]
```

**Diagram sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:141-246](file://app/events/routes_accommodation.py#L141-L246)
- [booking.py:486-520](file://app/accommodation/models/booking.py#L486-L520)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

**Section sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:141-246](file://app/events/routes_accommodation.py#L141-L246)
- [booking.py:486-520](file://app/accommodation/models/booking.py#L486-L520)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Performance Considerations
- Rate limiting on payment options endpoint prevents abuse.
- Database indexes on booking dates, status, and context improve query performance for inventory and analytics.
- Avoid heavy computations in hot paths; delegate to services and cache where appropriate.
- Batch operations should be limited to reasonable sizes (e.g., 100 rows) to maintain responsiveness.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing or invalid parameters:
  - Ensure property_id and amount are provided for payment options.
  - Provide registration_ref and booking_ref for assign/unassign.
- Permission errors:
  - Verify organizer roles and capabilities for event accommodation routes.
- Concurrency conflicts:
  - Retry with backoff on OperationalError; ensure idempotency_key is set.
- Cancellation quotes:
  - Confirm policy snapshot exists; otherwise, legacy fallback applies.
  - Check user type permissions for host/platform cancellations.

Validation examples:
- Date range must satisfy check_out > check_in.
- Guest count must be >= 1; rooms_requested >= 1; num_nights >= 1.
- Total amount and security deposit must be non-negative.

**Section sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes_accommodation.py:141-246](file://app/events/routes_accommodation.py#L141-L246)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [booking.py:593-682](file://app/accommodation/models/booking.py#L593-L682)

## Conclusion
The accommodation booking lifecycle is governed by clear contracts and robust safeguards:
- Well-defined API endpoints for payment options and event coordination.
- A comprehensive booking model with strict constraints and rich metadata.
- An explicit state machine ensuring only valid transitions occur.
- Strong support for idempotency, concurrency control, and policy-driven cancellations.

Clients should implement careful validation, idempotent writes, and resilient retry strategies to achieve reliable booking workflows.

[No sources needed since this section summarizes without analyzing specific files]