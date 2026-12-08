# Assignment & Claim Processing

<cite>
**Referenced Files in This Document**
- [assignment_service.py](file://app/transport/services/assignment_service.py)
- [models.py](file://app/transport/models.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [payment_service.py](file://app/transport/services/payment_service.py)
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [dashboard_routes.py](file://app/transport/api/dashboard_routes.py)
- [test_transport_concurrent_claim.py](file://tests/test_transport_concurrent_claim.py)
- [d2-atomic-dispatch-claim.md](file://docs/transport/d2-atomic-dispatch-claim.md)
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
This document explains the Assignment and Claim Processing system that atomically transfers booking ownership from the platform to an individual driver. It covers the claim mechanism with database-level locking, assignment validation, administrative force assignment, state management, wallet integration for payment completion, error handling, cleanup and reassignment triggers, monitoring, and example API interactions. The canonical boundary is a single service that guarantees exclusive ownership through guarded SQL updates inside transactions.

## Project Structure
The assignment flow spans transport services, models, API routes, and tests:
- Canonical service: `AssignmentService` in `assignment_service.py`
- Domain models: `Booking`, `DriverProfile`, `Vehicle`, `DriverVehicleHistory`, enums in `models.py`
- Matching eligibility: `MatchingService` in `matching_service.py`
- API entry points: booking and driver routes
- Payment settlement: `PaymentService` in `payment_service.py`
- Tracking authorization: `tracking_service.py`
- Monitoring metrics: `dashboard_routes.py`
- Concurrency contracts: `test_transport_concurrent_claim.py`
- Design contract: `d2-atomic-dispatch-claim.md`

```mermaid
graph TB
Client["Client App"] --> BookingAPI["Booking Routes<br/>booking_routes.py"]
Client --> DriverAPI["Driver Routes<br/>driver_routes.py"]
BookingAPI --> Matching["Matching Service<br/>matching_service.py"]
BookingAPI --> Assignment["AssignmentService<br/>assignment_service.py"]
DriverAPI --> Assignment
Assignment --> Models["Transport Models<br/>models.py"]
Assignment --> Offer["Offer Service (cleanup)"]
Assignment --> Notify["Notification Service"]
Assignment --> Audit["Audit Log"]
Models --> Wallet["Wallet / Payment Service<br/>payment_service.py"]
DriverAPI --> Payment["Payment Service<br/>payment_service.py"]
Dashboard["Dashboard Routes<br/>dashboard_routes.py"] --> Metrics["Metrics & Counts"]
```

**Diagram sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [models.py:187-391](file://app/transport/models.py#L187-L391)
- [matching_service.py:683-720](file://app/transport/services/matching_service.py#L683-L720)
- [booking_routes.py:717-804](file://app/transport/api/booking_routes.py#L717-L804)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)
- [payment_service.py:170-217](file://app/transport/services/payment_service.py#L170-L217)
- [dashboard_routes.py:69-98](file://app/transport/api/dashboard_routes.py#L69-L98)

**Section sources**
- [assignment_service.py:1-131](file://app/transport/services/assignment_service.py#L1-L131)
- [models.py:187-391](file://app/transport/models.py#L187-L391)
- [d2-atomic-dispatch-claim.md:27-46](file://docs/transport/d2-atomic-dispatch-claim.md#L27-L46)

## Core Components
- AssignmentService: canonical claim/release/no-match operations with atomicity and audit trails.
- Transport models: Booking, DriverProfile, Vehicle, DriverVehicleHistory, and status enums.
- MatchingService: eligibility checks for driver/vehicle against trip requirements.
- API routes: booking and driver endpoints that call into AssignmentService and PaymentService.
- PaymentService: completes payments after trip completion, including wallet settlement.
- TrackingService: authorizes tracking based on active assignment states.
- DashboardRoutes: operational metrics and counts used for monitoring.

Key responsibilities:
- Exclusive ownership via row locks and conditional UPDATEs.
- Validation of driver eligibility, vehicle availability, and booking state compatibility.
- Administrative force assignment with strict authorization checks.
- State transitions with terminal release semantics and idempotency.
- Cleanup of transient offer state and read-cache invalidation.
- Integration with notifications and audit logging.

**Section sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [assignment_service.py:657-819](file://app/transport/services/assignment_service.py#L657-L819)
- [models.py:187-391](file://app/transport/models.py#L187-L391)
- [matching_service.py:683-720](file://app/transport/services/matching_service.py#L683-L720)
- [tracking_service.py:356-380](file://app/transport/services/tracking_service.py#L356-L380)
- [dashboard_routes.py:69-98](file://app/transport/api/dashboard_routes.py#L69-L98)

## Architecture Overview
The system enforces a single authority for assignment lifecycle:
- Drivers accept offers or admins assign bookings; both paths converge on AssignmentService.
- Claim performs multiple guarded updates within one transaction:
  - Lock driver row and verify current active vehicle assignment.
  - Validate vehicle source authorization.
  - Optionally validate matching eligibility unless forced by admin.
  - Update booking to ASSIGNED only if CONFIRMED and unassigned.
  - Ensure driver not busy on another active booking.
  - Ensure vehicle active and not engaged elsewhere.
- Release transitions to terminal statuses and frees resources safely, preventing clobbering of newer claims.
- No-match closes pre-trip assignments without cancellation effects.
- Post-claim notifications and offer cleanup run best-effort outside the authoritative transaction.

```mermaid
sequenceDiagram
participant Client as "Client"
participant BookingAPI as "Booking API"
participant Matching as "MatchingService"
participant Assignment as "AssignmentService"
participant DB as "Database"
participant Offer as "OfferService"
participant Notify as "NotificationService"
Client->>BookingAPI : "POST assign driver to booking"
BookingAPI->>Matching : "matchable candidates"
Matching-->>BookingAPI : "eligibility result"
BookingAPI->>Assignment : "claim(booking_ref, driver_id, vehicle_id, actor, force)"
Assignment->>DB : "LOCK driver + history rows"
Assignment->>DB : "validate vehicle authorization"
Assignment->>DB : "UPDATE booking -> ASSIGNED"
Assignment->>DB : "guard driver not busy"
Assignment->>DB : "guard vehicle active and free"
Assignment->>Offer : "cleanup_offer(booking_ref, driver_id)"
Assignment->>Notify : "send driver_assigned"
Assignment-->>BookingAPI : "result {booking_id, status, driver_id, vehicle_id}"
BookingAPI-->>Client : "success response"
```

**Diagram sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [matching_service.py:683-720](file://app/transport/services/matching_service.py#L683-L720)
- [booking_routes.py:717-804](file://app/transport/api/booking_routes.py#L717-L804)

## Detailed Component Analysis

### AssignmentService: Claim
Claim provides atomic transfer of booking ownership to a specific driver and vehicle pair:
- Authorization: force claims require admin/super_admin/owner roles.
- Precondition checks:
  - Booking exists and is CONFIRMED and unassigned.
  - Driver exists and holds exactly one active DriverVehicleHistory row matching the requested vehicle.
  - Vehicle source authorization is active.
  - Matching eligibility verified unless force is true.
  - Driver compliance approved and not online-only when not forced; driver not busy on another active booking.
  - Vehicle active, not reserved, not available-only when not forced; vehicle not engaged elsewhere.
- Transactional updates:
  - Booking updated to ASSIGNED with assigned_driver_id and assigned_vehicle_id.
  - Vehicle set to unavailable.
- Post-commit actions:
  - Read cache invalidation.
  - Best-effort notification to passenger.
  - Best-effort offer cleanup.

```mermaid
flowchart TD
Start(["Claim Entry"]) --> CheckForce["Check force and actor role"]
CheckForce --> LoadBooking["Load booking by reference"]
LoadBooking --> BookingFound{"Booking found?"}
BookingFound --> |No| ErrUnavailable["Raise booking_unavailable"]
BookingFound --> |Yes| LockDriver["Lock driver row"]
LockDriver --> DriverFound{"Driver found?"}
DriverFound --> |No| ErrDriver["Raise driver_unavailable"]
DriverFound --> |Yes| LockHistory["Lock active driver-vehicle history"]
LockHistory --> HistoryValid{"Exactly one match?"}
HistoryValid --> |No| ErrVehicle["Raise vehicle_unavailable"]
HistoryValid --> |Yes| AuthVehicle["Validate vehicle source authorization"]
AuthVehicle --> MatchCheck{"Force or matchable?"}
MatchCheck --> |No| ErrMatch["Raise driver_unavailable (not matchable)"]
MatchCheck --> |Yes| UpdateBooking["UPDATE booking -> ASSIGNED"]
UpdateBooking --> BookingUpdated{"Rowcount == 1?"}
BookingUpdated --> |No| ErrBooking["Raise booking_unavailable"]
BookingUpdated --> GuardDriver["Guard driver not busy and compliant"]
GuardDriver --> DriverOK{"Driver OK?"}
DriverOK --> |No| ErrDriverBusy["Raise driver_unavailable"]
DriverOK --> GuardVehicle["Guard vehicle active and free"]
GuardVehicle --> VehicleOK{"Vehicle OK?"}
VehicleOK --> |No| ErrVehicleBusy["Raise vehicle_unavailable"]
VehicleOK --> Commit["Commit and invalidate cache"]
Commit --> Notify["Best-effort notify passenger"]
Notify --> Cleanup["Best-effort offer cleanup"]
Cleanup --> Return(["Return claim result"])
```

**Diagram sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)

**Section sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [d2-atomic-dispatch-claim.md:27-46](file://docs/transport/d2-atomic-dispatch-claim.md#L27-L46)

### AssignmentService: Release and No-Match
Release transitions a booking to a terminal status and releases resources safely:
- Terminal statuses: completed, cancelled, no_show.
- If booking has an active assignment, transition clears assignment pointers and sets terminal status.
- Reverse guard prevents freeing resources if another active booking already claimed them.
- For COMPLETED, captures ACTUAL_END lifecycle event referencing closest location observation.
- Best-effort offer cleanup runs after commit.

No-match closes pre-trip assignments:
- Only ASSIGNED, DRIVER_EN_ROUTE, PICKUP_ARRIVED are eligible.
- Writes no_match_reason atomically with status change.
- Clears assignment pointers and resets timestamps.
- Releases vehicle if applicable under reverse guard.

```mermaid
flowchart TD
ReleaseStart(["Release Entry"]) --> ValidateTerminal["Validate terminal status"]
ValidateTerminal --> LoadBooking["Load booking"]
LoadBooking --> HasAssignment{"Has active assignment?"}
HasAssignment --> |Yes| Transition["UPDATE booking -> terminal + clear pointers"]
Transition --> CompletedCheck{"Terminal == COMPLETED?"}
CompletedCheck --> |Yes| CaptureEnd["Capture ACTUAL_END lifecycle event"]
CompletedCheck --> |No| ReleaseVehicle["Release vehicle if applicable"]
ReleaseVehicle --> CommitRelease["Commit and invalidate cache"]
HasAssignment --> |No| SimpleTransition["UPDATE booking -> terminal"]
SimpleTransition --> CommitRelease
CommitRelease --> CleanupOffer["Best-effort offer cleanup"]
CleanupOffer --> ReleaseReturn(["Return release result"])
NoMatchStart(["No-Match Entry"]) --> ValidateReason["Validate reason"]
ValidateReason --> LoadBookingNM["Load booking with lock"]
LoadBookingNM --> AlreadyNoMatch{"Already NO_MATCH?"}
AlreadyNoMatch --> |Yes| ReplayReturn(["Return replayed result"])
AlreadyNoMatch --> |No| EligibleCheck{"Eligible pre-trip state?"}
EligibleCheck --> |No| ErrState["Raise invalid_state"]
EligibleCheck --> TransitionNM["UPDATE booking -> NO_MATCH + clear pointers"]
TransitionNM --> ReleaseVehicleNM["Release vehicle if applicable"]
ReleaseVehicleNM --> CommitNM["Commit and invalidate cache"]
CommitNM --> CleanupOfferNM["Best-effort offer cleanup"]
CleanupOfferNM --> NoMatchReturn(["Return no-match result"])
```

**Diagram sources**
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [assignment_service.py:657-819](file://app/transport/services/assignment_service.py#L657-L819)

**Section sources**
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [assignment_service.py:657-819](file://app/transport/services/assignment_service.py#L657-L819)

### Data Model Relationships
The assignment process interacts with core transport entities:
- Booking: stores status, assignment pointers, timestamps, metadata.
- DriverProfile: verification tier, compliance status, online/availability flags, workload counters.
- Vehicle: ownership, class, capacity, maintenance, availability/reserved flags, current booking pointer.
- DriverVehicleHistory: tracks active and past driver-vehicle relationships; used to enforce exact active assignment.

```mermaid
classDiagram
class Booking {
+id
+booking_reference
+status
+assigned_driver_id
+assigned_vehicle_id
+driver_assigned_at
+booking_metadata
}
class DriverProfile {
+id
+user_id
+driver_code
+verification_tier
+compliance_status
+is_online
+is_available
+max_concurrent_bookings
}
class Vehicle {
+id
+license_plate
+status
+is_available
+is_reserved
+current_booking_id
}
class DriverVehicleHistory {
+id
+driver_id
+vehicle_id
+started_at
+ended_at
+is_deleted
}
Booking --> DriverProfile : "assigned_driver_id"
Booking --> Vehicle : "assigned_vehicle_id"
DriverProfile --> DriverVehicleHistory : "active/past assignments"
Vehicle --> DriverVehicleHistory : "active/past assignments"
```

**Diagram sources**
- [models.py:187-391](file://app/transport/models.py#L187-L391)
- [models.py:589-798](file://app/transport/models.py#L589-L798)

**Section sources**
- [models.py:187-391](file://app/transport/models.py#L187-L391)
- [models.py:589-798](file://app/transport/models.py#L589-L798)

### API Interactions and Examples
- Driver acceptance path:
  - Route validates driver role and calls AssignmentService.claim with force=False.
  - Returns success with booking_id, driver_id, vehicle_id, and new status.
- Admin force assignment path:
  - Route requires admin role and may pass force=True.
  - Enforces stricter authorization checks before claiming.
- Rider wallet settlement retry:
  - Endpoint allows owner-scoped retry for completed trips with pending wallet payment.
  - Delegates to PaymentService.process_payment with derived amount/currency/method.

Example request/response structures:
- Assign driver to booking:
  - Request: POST /api/transport/bookings/{booking_reference}/assign
  - Body: { "driver_id": int, "vehicle_id": int, "force": bool? }
  - Response: { "success": true, "data": { "booking_id": int, "booking_reference": string, "status": "assigned", "driver_id": int, "vehicle_id": int, "force": bool } }
- Settle rider wallet payment:
  - Request: POST /api/transport/rides/{booking_reference}/payment/settle-wallet
  - Body: empty (amount/currency/method derived from booking)
  - Response: { "success": true, "data": { "booking_reference": string, "payment_status": "captured", "idempotent_replay": bool } }

**Section sources**
- [matching_service.py:683-720](file://app/transport/services/matching_service.py#L683-L720)
- [booking_routes.py:717-804](file://app/transport/api/booking_routes.py#L717-L804)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)

### Wallet Integration for Trip Completion
After trip completion, payment processing depends on method:
- Cash: creates pending payment record; requires receipt confirmation later.
- Wallet: settles via MarketplaceInvoiceService.settle_after_completion; ensures paid status and transaction ID.
- Errors:
  - Insufficient funds returns validation error mapped to user-friendly message.
  - Service unavailable returns temporary failure while trip remains completed.

```mermaid
sequenceDiagram
participant DriverAPI as "Driver API"
participant Payment as "PaymentService"
participant Wallet as "MarketplaceInvoiceService"
participant DB as "Database"
DriverAPI->>Payment : "process_payment(booking_id, payload)"
alt cash
Payment->>DB : "create pending payment record"
Payment-->>DriverAPI : "success with pending status"
else wallet
Payment->>Wallet : "settle_after_completion(invoice, payer, amount, currency)"
Wallet-->>Payment : "settlement {status, transaction_id}"
Payment->>DB : "update booking payment fields"
Payment-->>DriverAPI : "success with captured status"
end
```

**Diagram sources**
- [payment_service.py:170-217](file://app/transport/services/payment_service.py#L170-L217)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)

**Section sources**
- [payment_service.py:170-217](file://app/transport/services/payment_service.py#L170-L217)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)

### Monitoring and Metrics
Operational metrics include:
- Available vehicles count.
- Active scheduled routes.
- Active ride requests and unsuccessful searches over time windows.
- Completed unpaid trips for reconciliation.

These metrics support monitoring assignment success rates, failure patterns, and system performance.

**Section sources**
- [dashboard_routes.py:69-98](file://app/transport/api/dashboard_routes.py#L69-L98)

### Error Handling and Concurrency Contracts
Typed errors:
- booking_unavailable: booking not found, already assigned, or not claimable.
- driver_unavailable: driver missing, offline/busy, unapproved, or not matchable.
- vehicle_unavailable: vehicle missing, inactive, busy, or unauthorized.
- unauthorized: non-admin attempted force claim.
- invalid_state: terminal release not allowed or wrong state transitions.

Concurrency protections:
- Row-level locks on driver and history rows.
- Conditional UPDATEs ensure exactly one successful claim per booking.
- Reverse guards prevent releasing resources claimed by another active booking.
- Idempotent release and repeated claim rejection.

Tests cover:
- Two drivers racing for one booking.
- One driver racing for two bookings.
- One vehicle racing for two bookings.
- Cancel-vs-claim races.
- Late release safety.
- Double release and repeated claim rejection.
- Force-by-non-admin rejection.
- Soft-delete rejection.
- Stall recovery.

**Section sources**
- [assignment_service.py:58-71](file://app/transport/services/assignment_service.py#L58-L71)
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [test_transport_concurrent_claim.py:1-19](file://tests/test_transport_concurrent_claim.py#L1-L19)
- [test_transport_concurrent_claim.py:646-674](file://tests/test_transport_concurrent_claim.py#L646-L674)

### Cleanup Processes and Automatic Reassignment Triggers
- Offer cleanup:
  - After claim and release, transient offer state is cleaned best-effort.
  - Non-authoritative cleanup never rolls back committed changes.
- Read cache invalidation:
  - Booking read cache is invalidated after assignment writes.
- Location lifecycle events:
  - ACTUAL_END captured on COMPLETED transition with freshness metadata.
- Reassignment triggers:
  - Driver-cancelled pre-trip assignments become NO_MATCH, prompting riders to search again.
  - Terminal releases free resources for future claims.

**Section sources**
- [assignment_service.py:355-413](file://app/transport/services/assignment_service.py#L355-L413)
- [assignment_service.py:617-655](file://app/transport/services/assignment_service.py#L617-L655)
- [assignment_service.py:657-819](file://app/transport/services/assignment_service.py#L657-L819)

## Dependency Analysis
AssignmentService depends on:
- Transport models for data access and constraints.
- MatchingService for eligibility checks.
- OfferService for transient state cleanup.
- NotificationService for best-effort passenger notifications.
- Audit utilities for logging.

API routes depend on:
- Authentication and role decorators.
- AssignmentService for claim/release.
- PaymentService for settlement.

```mermaid
graph LR
Assignment["AssignmentService"] --> Models["Models"]
Assignment --> Matching["MatchingService"]
Assignment --> Offer["OfferService"]
Assignment --> Notify["NotificationService"]
Assignment --> Audit["Audit"]
BookingAPI["Booking API"] --> Assignment
DriverAPI["Driver API"] --> Assignment
DriverAPI --> Payment["PaymentService"]
Dashboard["Dashboard API"] --> Metrics["Metrics"]
```

**Diagram sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [booking_routes.py:717-804](file://app/transport/api/booking_routes.py#L717-L804)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)
- [dashboard_routes.py:69-98](file://app/transport/api/dashboard_routes.py#L69-L98)

**Section sources**
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [booking_routes.py:717-804](file://app/transport/api/booking_routes.py#L717-L804)
- [driver_routes.py:1227-1251](file://app/transport/api/driver_routes.py#L1227-L1251)
- [dashboard_routes.py:69-98](file://app/transport/api/dashboard_routes.py#L69-L98)

## Performance Considerations
- Use row-level locks to avoid race conditions during claim/release.
- Conditional UPDATEs minimize contention and ensure atomicity.
- Best-effort side effects (notifications, offer cleanup) do not block authoritative transactions.
- Read cache invalidation keeps subsequent reads consistent without expensive scans.
- Metrics queries use indexed filters for fast dashboard responses.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Concurrent claim conflicts:
  - Symptom: DispatchClaimError with kind booking_unavailable.
  - Resolution: Retry after first claim succeeds; ensure client handles idempotency.
- Invalid state transitions:
  - Symptom: DispatchClaimError with kind invalid_state.
  - Resolution: Verify booking status is within allowed sets before calling release or no-match.
- Permission violations:
  - Symptom: DispatchClaimError with kind unauthorized for force claims.
  - Resolution: Require admin/super_admin/owner role before passing force=True.
- Driver or vehicle busy:
  - Symptom: DispatchClaimError with kind driver_unavailable or vehicle_unavailable.
  - Resolution: Check ACTIVE_ASSIGNMENT_STATUSES and resource engagement; wait or reassign.
- Wallet settlement failures:
  - Symptom: ValidationError insufficient_funds or ServiceUnavailableError.
  - Resolution: Prompt rider to add funds or retry later; log and monitor.

**Section sources**
- [assignment_service.py:58-71](file://app/transport/services/assignment_service.py#L58-L71)
- [assignment_service.py:103-413](file://app/transport/services/assignment_service.py#L103-L413)
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [payment_service.py:170-217](file://app/transport/services/payment_service.py#L170-L217)

## Conclusion
The Assignment and Claim Processing system provides a robust, atomic mechanism for transferring booking ownership to drivers. Through database-level locking, transaction boundaries, and strict validation, it guarantees exclusive ownership and safe state transitions. Administrative force assignment is secured with role checks, while cleanup processes and lifecycle events maintain consistency. Integration with the wallet system ensures reliable payment settlement upon trip completion. Monitoring and comprehensive error handling support operational visibility and resilience.

[No sources needed since this section summarizes without analyzing specific files]