# Booking Status Transitions

<cite>
**Referenced Files in This Document**
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [test_accommodation_booking.py](file://tests/test_accommodation_booking.py)
- [report.md](file://report.md)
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
This document explains the accommodation booking status transition system, including the complete state machine, valid transitions, trigger events, audit logging, and metadata tracking. It focuses on how bookings move through states such as DRAFT, HELD, PENDING_APPROVAL, PENDING_PAYMENT, CONFIRMED, CHECKED_IN, CHECKED_OUT, CANCELLED, NO_SHOW, EXPIRED, CLOSED, and REFUNDED. It also documents practical flows, error handling, and debugging techniques for investigating booking lifecycle issues.

## Project Structure
The booking state machine lives under the accommodation module:
- State definitions and enum values are defined in the booking model.
- The state machine implementation is isolated in a dedicated file.
- Services orchestrate transitions during creation, confirmation, check-in, check-out, and cancellation.
- Tests validate selected transitions and invalid-transition behavior.

```mermaid
graph TB
subgraph "Accommodation Module"
M["Booking Model<br/>Status Enum + History"]
SM["BookingStateMachine<br/>Validation + History"]
Svc["BookingService<br/>Create / Confirm / Check-In / Check-Out / Cancel"]
T["Tests<br/>Transition Coverage"]
end
M --> SM
Svc --> SM
T --> SM
```

**Diagram sources**
- [booking.py:49-68](file://app/accommodation/models/booking.py#L49-L68)
- [booking.py:832-854](file://app/accommodation/models/booking.py#L832-L854)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1002-1151](file://app/accommodation/services/booking_service.py#L1002-L1151)
- [booking_service.py:1157-1244](file://app/accommodation/services/booking_service.py#L1157-L1244)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)

**Section sources**
- [booking.py:49-68](file://app/accommodation/models/booking.py#L49-L68)
- [booking.py:832-854](file://app/accommodation/models/booking.py#L832-L854)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1002-1151](file://app/accommodation/services/booking_service.py#L1002-L1151)
- [booking_service.py:1157-1244](file://app/accommodation/services/booking_service.py#L1157-L1244)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)

## Core Components
- AccommodationBookingStatus defines all stored booking states and legacy compatibility values.
- BookingStateMachine enforces allowed transitions, computes readiness for check-in, validates refund eligibility, and records an immutable history entry with trigger and metadata.
- BookingService orchestrates business workflows that call the state machine at appropriate points (create, confirm, check-in, check-out, cancel).
- BookingStatusHistory stores from/to status, actor, trigger, timestamp, and change_metadata for full auditability.

Key responsibilities:
- Validation: Only allowed transitions proceed; otherwise InvalidStateTransition is raised.
- Computed gates: Check-in requires CONFIRMED, local check-in date reached, and registration satisfaction.
- Refund gate: Transition to REFUNDED requires a positive refund amount.
- Audit trail: Every transition writes a history row with trigger and metadata.

**Section sources**
- [booking.py:49-68](file://app/accommodation/models/booking.py#L49-L68)
- [booking.py:832-854](file://app/accommodation/models/booking.py#L832-L854)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)

## Architecture Overview
The booking lifecycle is governed by a strict state machine. Payment state is handled separately by a payment state machine; policy evaluation bridges them before booking transitions that require payment or host approval.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> HELD : "booking_created"
HELD --> PENDING_PAYMENT : "awaiting_payment"
HELD --> PENDING_APPROVAL : "host_approval_required"
HELD --> EXPIRED : "hold_expired"
HELD --> CANCELLED : "cancellation_initiated"
PENDING_PAYMENT --> CONFIRMED : "payment_confirmed"
PENDING_PAYMENT --> CANCELLED : "cancellation_initiated"
PENDING_PAYMENT --> EXPIRED : "payment_timeout"
PENDING_APPROVAL --> CONFIRMED : "host_approved"
PENDING_APPROVAL --> CANCELLED : "cancellation_initiated"
CONFIRMED --> CHECKED_IN : "checkin_completed"
CONFIRMED --> CANCELLED : "cancellation_initiated"
CONFIRMED --> NO_SHOW : "no_show_recorded"
CHECKED_IN --> CHECKED_OUT : "checkout_completed"
CHECKED_IN --> CANCELLED : "cancellation_initiated"
CHECKED_OUT --> CLOSED : "stay_closed"
CANCELLED --> REFUNDED : "refund_completed"
EXPIRED --> [*]
NO_SHOW --> [*]
CLOSED --> [*]
REFUNDED --> [*]
```

**Diagram sources**
- [booking_states.py:37-87](file://app/accommodation/state_machine/booking_states.py#L37-L87)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)

## Detailed Component Analysis

### Booking State Machine Implementation
The state machine centralizes validation and history recording:
- VALID_TRANSITIONS enumerates allowed next states per current state.
- can_transition() checks the matrix and applies computed rules for CHECKED_IN and REFUNDED.
- transition() raises InvalidStateTransition when invalid, then persists a BookingStatusHistory record with trigger and metadata, updates the booking status, and logs the event.

Important behaviors:
- CHECKED_IN requires CONFIRMED, property-local check-in date reached, and registration satisfaction.
- REFUNDED requires a positive refund_amount.
- Legacy states (PENDING, PAYMENT_PARTIAL) remain supported for backward compatibility.

```mermaid
flowchart TD
Start(["transition(booking, new_status, ...)"]) --> Validate{"can_transition()?"}
Validate --> |No| Raise["Raise InvalidStateTransition"]
Validate --> |Yes| Record["Create BookingStatusHistory<br/>with trigger + metadata"]
Record --> Apply["Set booking.status = new_status"]
Apply --> Log["Log transition details"]
Log --> End(["Return updated booking"])
```

**Diagram sources**
- [booking_states.py:90-115](file://app/accommodation/state_machine/booking_states.py#L90-L115)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)

**Section sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)

### Trigger Events and Service Orchestration
Services emit meaningful triggers and attach metadata for each transition:
- booking_created: initial hold and flow routing.
- host_approval_required: when host approval is needed.
- booking_confirmed: after successful payment and policy evaluation.
- guest_check_in / guest_check_out: physical stay lifecycle.
- booking_cancelled: cancellation initiation.

Examples:
- Create booking: transitions DRAFT → HELD, then either PENDING_APPROVAL or PENDING_PAYMENT depending on booking_flow_type.
- Confirm booking: evaluates policy, marks payment paid, then transitions to CONFIRMED with rich metadata.
- Check-in: validates readiness via state machine and policy evaluator, assigns rooms, transitions to CHECKED_IN.
- Check-out: validates current state, releases rooms, transitions to CHECKED_OUT.
- Cancel: releases blocks, transitions to CANCELLED, records cancellation outcome and refund workflow snapshot.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "BookingService"
participant Policy as "Policy Evaluator"
participant SM as "BookingStateMachine"
participant DB as "DB Session"
Client->>Service : create_booking(...)
Service->>SM : transition(DRAFT -> HELD, trigger="booking_created")
alt approval required
Service->>SM : transition(HELD -> PENDING_APPROVAL, trigger="host_approval_required")
else instant book
Service->>SM : transition(HELD -> PENDING_PAYMENT, trigger="booking_created")
end
Client->>Service : confirm_booking(wallet_txn_id)
Service->>Policy : can_confirm(payment_being_made=True)
Policy-->>Service : allowed?
Service->>SM : transition(PENDING_* -> CONFIRMED, trigger="booking_confirmed", metadata={...})
Client->>Service : check_in(...)
Service->>SM : _can_check_in()
Service->>SM : transition(CONFIRMED -> CHECKED_IN, trigger="guest_check_in")
Client->>Service : check_out(...)
Service->>SM : transition(CHECKED_IN -> CHECKED_OUT, trigger="guest_check_out")
Client->>Service : cancel_booking(...)
Service->>SM : transition(... -> CANCELLED, trigger="booking_cancelled")
```

**Diagram sources**
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1002-1151](file://app/accommodation/services/booking_service.py#L1002-L1151)
- [booking_service.py:1157-1244](file://app/accommodation/services/booking_service.py#L1157-L1244)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)

**Section sources**
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1002-1151](file://app/accommodation/services/booking_service.py#L1002-L1151)
- [booking_service.py:1157-1244](file://app/accommodation/services/booking_service.py#L1157-L1244)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)

### Practical Booking Flow Examples
- Instant booking flow: DRAFT → HELD → PENDING_PAYMENT → CONFIRMED → CHECKED_IN → CHECKED_OUT → CLOSED.
- Host-approval flow: DRAFT → HELD → PENDING_APPROVAL → CONFIRMED → CHECKED_IN → CHECKED_OUT → CLOSED.
- Cancellation flow: any cancellable state → CANCELLED → (optional) REFUNDED after funds move.
- No-show flow: CONFIRMED → NO_SHOW when guest does not arrive.

These flows are enforced by the state machine’s transition matrix and service-level guards.

**Section sources**
- [booking_states.py:37-87](file://app/accommodation/state_machine/booking_states.py#L37-L87)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)

### Error Handling for Invalid Transitions
- InvalidStateTransition is raised when a requested transition is not permitted by the state machine.
- Services catch this exception during confirmation and other critical paths, roll back the session, log the error, and return a user-facing message.
- Tests assert that invalid transitions raise the expected exception.

Operational guidance:
- Always route status changes through BookingStateMachine.transition().
- Inspect the exception message to identify the source and target states.
- Review BookingStatusHistory rows to reconstruct the actual sequence of transitions.

**Section sources**
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)
- [booking_service.py:1417-1426](file://app/accommodation/services/booking_service.py#L1417-L1426)
- [test_accommodation_booking.py:370-379](file://tests/test_accommodation_booking.py#L370-L379)

### Debugging Tools for Booking Lifecycle Issues
- Inspect BookingStatusHistory rows to see from_status, to_status, changed_by, trigger, and change_metadata.
- Use the computed properties on the booking model to diagnose readiness:
  - is_ready_for_checkin: combines status, payment status, check-in date, and guest registration requirements.
  - check_in_date_reached and registration_deadline_passed help explain check-in gating.
- Review logs emitted by transition() and service methods for detailed context.

Recommended steps:
1. Query the last few BookingStatusHistory entries for the booking reference.
2. Verify the trigger and reason fields match expectations.
3. Check is_ready_for_checkin and related flags if check-in fails.
4. Re-run the failing service method in a controlled environment to reproduce the InvalidStateTransition.

**Section sources**
- [booking.py:370-405](file://app/accommodation/models/booking.py#L370-L405)
- [booking.py:408-445](file://app/accommodation/models/booking.py#L408-L445)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)

## Dependency Analysis
The following diagram shows how components depend on each other during booking operations.

```mermaid
graph LR
BookingModel["AccommodationBooking<br/>(status, enums, helpers)"]
HistoryModel["BookingStatusHistory<br/>(audit trail)"]
StateMachine["BookingStateMachine<br/>(VALID_TRANSITIONS, can_transition, transition)"]
BookingSvc["BookingService<br/>(create, confirm, check_in, check_out, cancel)"]
BookingSvc --> StateMachine
StateMachine --> BookingModel
StateMachine --> HistoryModel
```

**Diagram sources**
- [booking.py:49-68](file://app/accommodation/models/booking.py#L49-L68)
- [booking.py:832-854](file://app/accommodation/models/booking.py#L832-L854)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)

**Section sources**
- [booking.py:49-68](file://app/accommodation/models/booking.py#L49-L68)
- [booking.py:832-854](file://app/accommodation/models/booking.py#L832-L854)
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [booking_service.py:570-617](file://app/accommodation/services/booking_service.py#L570-L617)
- [booking_service.py:1250-1426](file://app/accommodation/services/booking_service.py#L1250-L1426)

## Performance Considerations
- State validation is O(1) lookup in VALID_TRANSITIONS plus minimal computed checks for CHECKED_IN and REFUNDED.
- History insertion is a single lightweight row write per transition.
- Avoid direct status mutations outside the state machine to prevent redundant work and inconsistent histories.
- Prefer service methods that batch side effects (availability updates, room assignments, notifications) around a single transactional commit.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- InvalidStateTransition during confirmation:
  - Cause: requested transition not allowed or policy/payment prerequisites not met.
  - Action: verify current status, payment state, and policy decision; inspect history trigger and metadata.
- Check-in blocked:
  - Cause: not CONFIRMED, check-in date not reached, or registration incomplete.
  - Action: use is_ready_for_checkin and related flags to diagnose; ensure registration deadlines are respected.
- Cancellation failures:
  - Cause: policy disallows cancellation or insufficient authorization.
  - Action: review get_cancellation_quote output and authorized actor set; confirm cancellation quote and refund workflow snapshot.

Operational tips:
- Always call BookingStateMachine.transition() instead of directly setting booking.status.
- Capture old_status before transition when evaluating post-transition policies.
- Use the audit trail to reconstruct timelines and identify where transitions diverged from expected flows.

**Section sources**
- [booking_states.py:90-115](file://app/accommodation/state_machine/booking_states.py#L90-L115)
- [booking_service.py:1417-1426](file://app/accommodation/services/booking_service.py#L1417-L1426)
- [booking_service.py:1636-1829](file://app/accommodation/services/booking_service.py#L1636-L1829)
- [report.md:334-349](file://report.md#L334-L349)

## Conclusion
The accommodation booking state machine provides a robust, auditable foundation for managing booking lifecycles. By enforcing strict transitions, computing readiness conditions, and recording comprehensive history with triggers and metadata, it ensures predictable behavior across creation, approval, payment, check-in, check-out, cancellation, and closure. Services should always route status changes through the state machine to maintain consistency and enable effective troubleshooting.