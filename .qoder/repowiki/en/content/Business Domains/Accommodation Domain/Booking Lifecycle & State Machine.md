# Booking Lifecycle & State Machine

<cite>
**Referenced Files in This Document**
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [routes.py](file://app/accommodation/routes.py)
- [cancellation_policy.py](file://app/accommodation/models/cancellation_policy.py)
- [catalog_data.py](file://app/accommodation/catalog_data.py)
- [room.py](file://app/accommodation/models/room.py)
- [test_accommodation_booking.py](file://tests/test_accommodation_booking.py)
- [test_accommodation_physical_room_assignment.py](file://tests/test_accommodation_physical_room_assignment.py)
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
This document explains the complete booking lifecycle and state machines for accommodation bookings, including:
- The BookingState machine covering DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN, CHECKED_OUT, CLOSED, CANCELLED, NO_SHOW, EXPIRED, and REFUNDED.
- The PaymentState machine covering UNPAID, PENDING, PROCESSING, PARTIALLY_PAID, PAID, FAILED, REFUND_PENDING, REFUNDED, PARTIAL_REFUND, and CANCELLED.
- The end-to-end booking creation flow with availability checks, guest registration, payment processing, and confirmation.
- Cancellation policies, refund calculations, and penalty enforcement.
- Booking modification (date changes, guest updates, special requests).
- Check-in/check-out workflows with room assignment and key handover processes.
- Conflict resolution, overbooking prevention, and inventory synchronization.

## Project Structure
The booking lifecycle is implemented across models, services, and state machines under the accommodation module:
- Models define enums, booking entities, and policy snapshots.
- Services orchestrate creation, modification, cancellation, and check-in/out flows.
- State machines enforce valid transitions and audit history.

```mermaid
graph TB
subgraph "Accommodation Module"
A["Booking Model<br/>AccommodationBooking"]
B["Booking Status Enum<br/>AccommodationBookingStatus"]
C["Payment Status Enum<br/>AccommodationPaymentStatus"]
D["BookingStateMachine"]
E["PaymentStateMachine"]
F["BookingService"]
G["CancellationPolicy"]
H["Room / RoomBooking"]
end
A --> B
A --> C
F --> D
F --> E
F --> G
F --> H
D --> B
E --> C
```

**Diagram sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking_states.py:26-87](file://app/accommodation/state_machine/booking_states.py#L26-L87)
- [payment_states.py:28-105](file://app/accommodation/state_machine/payment_states.py#L28-L105)
- [booking_service.py:150-228](file://app/accommodation/services/booking_service.py#L150-L228)
- [cancellation_policy.py:331-360](file://app/accommodation/models/cancellation_policy.py#L331-L360)
- [room.py:284-299](file://app/accommodation/models/room.py#L284-L299)

**Section sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking_states.py:26-87](file://app/accommodation/state_machine/booking_states.py#L26-L87)
- [payment_states.py:28-105](file://app/accommodation/state_machine/payment_states.py#L28-L105)
- [booking_service.py:150-228](file://app/accommodation/services/booking_service.py#L150-L228)

## Core Components
- AccommodationBooking model stores all booking data, statuses, payment fields, deadlines, and policy snapshots.
- AccommodationBookingStatus defines the booking lifecycle states.
- AccommodationPaymentStatus defines financial lifecycle states.
- BookingStateMachine enforces valid booking transitions and computed readiness for check-in.
- PaymentStateMachine enforces valid payment transitions and provides helpers to initiate, process, and refund payments.
- BookingService orchestrates creation, modification, cancellation, and integration with availability, pricing, and notifications.

Key responsibilities:
- Availability and inventory locking during creation.
- Determining booking flow type (instant vs host approval).
- Guest profile updates and payment ledger record creation.
- Policy-based cancellation quoting and refunds.
- Check-in/out with physical room assignment and release.

**Section sources**
- [booking.py:107-343](file://app/accommodation/models/booking.py#L107-L343)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [payment_states.py:28-452](file://app/accommodation/state_machine/payment_states.py#L28-L452)
- [booking_service.py:232-665](file://app/accommodation/services/booking_service.py#L232-L665)

## Architecture Overview
The system separates booking lifecycle from payment lifecycle while coordinating them through service methods and state machines.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Routes"
participant Service as "BookingService"
participant Avail as "AvailabilityService"
participant Pricing as "PricingService"
participant SM as "BookingStateMachine"
participant PM as "PaymentStateMachine"
participant DB as "Database"
Client->>Routes : POST create booking
Routes->>Service : create_booking(...)
Service->>DB : advisory lock on property
Service->>Avail : check range availability + row locks
Service->>Pricing : calculate totals
Service->>SM : transition DRAFT → HELD
alt Host approval required
Service->>SM : transition HELD → PENDING_APPROVAL
else Instant book
Service->>SM : transition HELD → PENDING_PAYMENT
end
Service->>PM : initiate payment (PENDING)
Service->>DB : commit booking + payment event
Note over Service,DB : Notifications sent after commit
```

**Diagram sources**
- [routes.py:2225-2254](file://app/accommodation/routes.py#L2225-L2254)
- [booking_service.py:232-665](file://app/accommodation/services/booking_service.py#L232-L665)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)
- [payment_states.py:257-301](file://app/accommodation/state_machine/payment_states.py#L257-L301)

## Detailed Component Analysis

### Booking State Machine
The BookingStateMachine manages the booking lifecycle independently from payment. It validates transitions, records history, and computes readiness for check-in based on status, date, and registration requirements.

Key behaviors:
- Valid transitions include DRAFT→HELD→PENDING_PAYMENT/PENDING_APPROVAL→CONFIRMED→CHECKED_IN→CHECKED_OUT→CLOSED, plus CANCELLED, NO_SHOW, EXPIRED, and REFUNDED terminal paths.
- Computed READY_FOR_CHECKIN logic ensures CONFIRMED status, check-in date reached, and registration satisfied; payment policy checks are handled by the service layer before calling this machine.
- Refund transitions require a positive refund amount.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> HELD
HELD --> PENDING_PAYMENT
HELD --> PENDING_APPROVAL
HELD --> EXPIRED
HELD --> CANCELLED
PENDING_PAYMENT --> CONFIRMED
PENDING_PAYMENT --> CANCELLED
PENDING_PAYMENT --> EXPIRED
PENDING_APPROVAL --> CONFIRMED
PENDING_APPROVAL --> CANCELLED
CONFIRMED --> CHECKED_IN
CONFIRMED --> CANCELLED
CONFIRMED --> NO_SHOW
CHECKED_IN --> CHECKED_OUT
CHECKED_IN --> CANCELLED
CHECKED_OUT --> CLOSED
CANCELLED --> REFUNDED
EXPIRED --> [*]
NO_SHOW --> [*]
CLOSED --> [*]
REFUNDED --> [*]
```

**Diagram sources**
- [booking_states.py:37-87](file://app/accommodation/state_machine/booking_states.py#L37-L87)

**Section sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)

### Payment State Machine
The PaymentStateMachine tracks financial reality independently from booking approval or confirmation. It supports partial payments, failures, and refunds.

Key behaviors:
- Valid transitions include UNPAID→PENDING→PROCESSING→PAID, with branches for PARTIALLY_PAID, FAILED, REFUND_PENDING, REFUNDED, PARTIAL_REFUND, and CANCELLED.
- Helpers provide initiation, processing, paid/partially paid marking, failure handling, and refund initiation/completion.

```mermaid
stateDiagram-v2
[*] --> UNPAID
UNPAID --> PENDING
UNPAID --> PARTIALLY_PAID
UNPAID --> PAID
UNPAID --> CANCELLED
PENDING --> PROCESSING
PENDING --> PARTIALLY_PAID
PENDING --> PAID
PENDING --> FAILED
PENDING --> CANCELLED
PROCESSING --> PARTIALLY_PAID
PROCESSING --> PAID
PROCESSING --> FAILED
PROCESSING --> CANCELLED
PARTIALLY_PAID --> PENDING
PARTIALLY_PAID --> PAID
PARTIALLY_PAID --> FAILED
PARTIALLY_PAID --> REFUND_PENDING
PARTIALLY_PAID --> CANCELLED
PAID --> REFUND_PENDING
PAID --> PARTIAL_REFUND
PAID --> REFUNDED
FAILED --> UNPAID
FAILED --> PENDING
FAILED --> CANCELLED
REFUND_PENDING --> REFUNDED
REFUND_PENDING --> PARTIAL_REFUND
REFUND_PENDING --> PAID
PARTIAL_REFUND --> REFUND_PENDING
PARTIAL_REFUND --> REFUNDED
CANCELLED --> [*]
REFUNDED --> [*]
```

**Diagram sources**
- [payment_states.py:55-105](file://app/accommodation/state_machine/payment_states.py#L55-L105)

**Section sources**
- [payment_states.py:28-452](file://app/accommodation/state_machine/payment_states.py#L28-L452)

### Booking Creation Flow
The creation flow includes:
- Advisory locking on property to serialize concurrent attempts.
- Basic validation and idempotency checks.
- Occupancy validation against room capacity.
- Anti-abuse checks (optional).
- Availability checks with row-level locking and unit/date blocking.
- Price calculation.
- Booking persistence in DRAFT, then transition to HELD.
- Flow determination (instant vs host approval) and subsequent transitions.
- Guest profile update and payment ledger record creation.
- Notification dispatch.

```mermaid
flowchart TD
Start(["Create Booking"]) --> Lock["Advisory lock on property"]
Lock --> Validate["Basic validation + idempotency"]
Validate --> Occupancy["Occupancy validation"]
Occupancy --> Abuse{"Anti-abuse enabled?"}
Abuse --> |Yes| AbuseChecks["Run abuse checks"]
Abuse --> |No| AvailCheck
AbuseChecks --> AvailCheck["Availability check + row locks"]
AvailCheck --> Pricing["Calculate pricing"]
Pricing --> Create["Persist DRAFT booking"]
Create --> Hold["Transition DRAFT → HELD"]
Hold --> FlowType{"Flow type"}
FlowType --> |Host approval| PendingApproval["Transition → PENDING_APPROVAL"]
FlowType --> |Instant| PendingPayment["Transition → PENDING_PAYMENT"]
PendingApproval --> Commit["Commit + notify"]
PendingPayment --> InitPay["Initiate payment (PENDING)"]
InitPay --> Commit
Commit --> End(["Booking created"])
```

**Diagram sources**
- [booking_service.py:232-665](file://app/accommodation/services/booking_service.py#L232-L665)
- [routes.py:2225-2254](file://app/accommodation/routes.py#L2225-L2254)

**Section sources**
- [booking_service.py:232-665](file://app/accommodation/services/booking_service.py#L232-L665)
- [routes.py:2225-2254](file://app/accommodation/routes.py#L2225-L2254)

### Cancellation Policies, Refunds, and Penalties
Cancellation outcomes are determined by an effective policy snapshot captured at booking time, falling back to legacy resolution when needed. Phases include pre-checkin, mid-stay, and no-show.

Key behaviors:
- Effective policy precedence: immutable snapshot > property-specific override > system default.
- Quote computation returns allowed flag, phase, refundable base, refund amount, fine, nights remaining, and days until check-in.
- Legacy fallback applies tiered rules (flexible, moderate, strict, super_strict, no_show).
- Catalog data defines standard policy types and parameters.

```mermaid
flowchart TD
Start(["Cancel Request"]) --> StatusCheck{"Status cancellable?"}
StatusCheck --> |No| Deny["Deny cancellation"]
StatusCheck --> |Yes| Resolve["Resolve effective policy"]
Resolve --> Phase{"Phase"}
Phase --> |Pre-checkin| PreCalc["Compute refundable base & refund %"]
Phase --> |Mid-stay| MidCalc["Pro-rata refund for unused nights"]
Phase --> |No-show| NoShow["Apply no-show penalty"]
PreCalc --> Outcome["Return quote (allowed/refund/fine)"]
MidCalc --> Outcome
NoShow --> Outcome
Outcome --> Apply{"Allowed?"}
Apply --> |Yes| Transition["Transition to CANCELLED + set refund_amount"]
Apply --> |No| Deny
```

**Diagram sources**
- [booking.py:525-682](file://app/accommodation/models/booking.py#L525-L682)
- [cancellation_policy.py:331-360](file://app/accommodation/models/cancellation_policy.py#L331-L360)
- [catalog_data.py:120-168](file://app/accommodation/catalog_data.py#L120-L168)

**Section sources**
- [booking.py:525-682](file://app/accommodation/models/booking.py#L525-L682)
- [cancellation_policy.py:331-360](file://app/accommodation/models/cancellation_policy.py#L331-L360)
- [catalog_data.py:120-168](file://app/accommodation/catalog_data.py#L120-L168)

### Booking Modification Process
Date modifications are restricted to authorized users and require:
- Authority checks (host or admin roles).
- Status constraints (must be CONFIRMED or CHECKED_IN).
- Property timezone-aware date validation.
- Min/max stay enforcement.
- Availability checks excluding current booking blocks.
- Atomic release of old inventory blocks and creation of new ones.
- Optional price adjustments and guest notifications.

Guest updates and special requests are persisted on the booking model and can be updated via service methods that validate authority and business rules.

**Section sources**
- [booking_service.py:690-800](file://app/accommodation/services/booking_service.py#L690-L800)
- [booking.py:107-343](file://app/accommodation/models/booking.py#L107-L343)

### Check-in/Check-out Workflow
Check-in requires:
- CONFIRMED status.
- Check-in date reached at property timezone.
- Registration satisfied (soft deadline allows late registration with warnings).
- Physical room assignment with conflict checks and atomic locking.

Check-out releases assigned rooms and updates statuses.

```mermaid
sequenceDiagram
participant Frontend as "Frontend"
participant Service as "BookingService"
participant SM as "BookingStateMachine"
participant Room as "Room/RoomBooking"
participant DB as "Database"
Frontend->>Service : request check-in
Service->>SM : compute READY_FOR_CHECKIN
Service->>DB : lock candidate rooms
Service->>Room : assign rooms (filter by property/type/availability)
Room-->>Service : assignments created
Service->>SM : transition CONFIRMED → CHECKED_IN
Service->>DB : persist timestamps + flags
Note over Service,DB : Key handover recorded
```

**Diagram sources**
- [booking_states.py:160-186](file://app/accommodation/state_machine/booking_states.py#L160-L186)
- [room.py:284-299](file://app/accommodation/models/room.py#L284-L299)
- [test_accommodation_physical_room_assignment.py:18-50](file://tests/test_accommodation_physical_room_assignment.py#L18-L50)

**Section sources**
- [booking_states.py:160-186](file://app/accommodation/state_machine/booking_states.py#L160-L186)
- [room.py:284-299](file://app/accommodation/models/room.py#L284-L299)
- [test_accommodation_physical_room_assignment.py:18-50](file://tests/test_accommodation_physical_room_assignment.py#L18-L50)

### Conflict Resolution, Overbooking Prevention, and Inventory Synchronization
- Advisory locks on property serialize concurrent booking attempts.
- Row-level locks on inventory rows prevent double-booking of the last available unit.
- Availability checks use both unit-based blocking (InventoryBlock) and date-based blocking (BlockedDate).
- Temporary holds convert to booked upon successful creation; failed attempts release holds.
- Anti-abuse checks limit holds per user and property and enforce rate limits.

**Section sources**
- [booking_service.py:288-421](file://app/accommodation/services/booking_service.py#L288-L421)
- [booking_service.py:510-568](file://app/accommodation/services/booking_service.py#L510-L568)

## Dependency Analysis
The booking lifecycle depends on:
- Models for status enums and policy snapshots.
- State machines for transition validation and history.
- Services for orchestration, availability, pricing, and notifications.
- Tests validating transitions and physical room assignment contracts.

```mermaid
graph LR
BookingModel["AccommodationBooking"] --> BookingEnum["AccommodationBookingStatus"]
BookingModel --> PaymentEnum["AccommodationPaymentStatus"]
BookingService --> BookingStateMachine
BookingService --> PaymentStateMachine
BookingService --> AvailabilityService
BookingService --> PricingService
BookingService --> CancellationPolicy
BookingService --> RoomModels["Room / RoomBooking"]
Tests["Test Suite"] --> BookingStateMachine
Tests --> RoomModels
```

**Diagram sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking_states.py:26-87](file://app/accommodation/state_machine/booking_states.py#L26-L87)
- [payment_states.py:28-105](file://app/accommodation/state_machine/payment_states.py#L28-L105)
- [booking_service.py:150-228](file://app/accommodation/services/booking_service.py#L150-L228)
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)
- [test_accommodation_physical_room_assignment.py:18-50](file://tests/test_accommodation_physical_room_assignment.py#L18-L50)

**Section sources**
- [booking.py:49-80](file://app/accommodation/models/booking.py#L49-L80)
- [booking_states.py:26-87](file://app/accommodation/state_machine/booking_states.py#L26-L87)
- [payment_states.py:28-105](file://app/accommodation/state_machine/payment_states.py#L28-L105)
- [booking_service.py:150-228](file://app/accommodation/services/booking_service.py#L150-L228)
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)
- [test_accommodation_physical_room_assignment.py:18-50](file://tests/test_accommodation_physical_room_assignment.py#L18-L50)

## Performance Considerations
- Use advisory locks to serialize high-contention operations like booking creation.
- Prefer row-level locks on inventory tables to avoid race conditions.
- Keep availability checks efficient by filtering on indexed columns (property_id, dates).
- Avoid unnecessary reloads of mutable policies; rely on immutable policy snapshots where possible.
- Batch database writes and minimize round-trips during creation and modification.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid state transitions: Ensure transitions follow the defined state machines; service layers must call state machines for all status changes.
- Payment transition errors: Verify current payment state and target state validity; use helper methods to mark processing, paid, partially paid, failed, or refund initiated.
- Check-in blocked due to registration: Confirm guest registrations are completed or skipped; soft deadlines allow late registration but log warnings.
- Cancellation denied: Review effective policy snapshot and phase; ensure status is cancellable and policy permits the requested action.
- Overbooking detected: Inspect inventory blocks and temporary holds; verify row locks and availability checks were applied.

**Section sources**
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)
- [payment_states.py:171-255](file://app/accommodation/state_machine/payment_states.py#L171-L255)
- [booking.py:486-520](file://app/accommodation/models/booking.py#L486-L520)
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)

## Conclusion
The accommodation booking system implements robust, auditable state machines for both booking and payment lifecycles. Creation flows integrate availability, pricing, and policy-driven decisions, while cancellation and refund logic honor immutable snapshots and phase-based rules. Check-in/out workflows enforce registration requirements and physical room assignment with conflict checks. Together, these components provide a reliable foundation for managing complex booking scenarios while preventing overbooking and ensuring consistent financial tracking.

[No sources needed since this section summarizes without analyzing specific files]