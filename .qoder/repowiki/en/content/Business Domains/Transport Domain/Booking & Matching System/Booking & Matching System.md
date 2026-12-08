# Booking & Matching System

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [booking_service.py](file://app/transport/services/booking_service.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [ride_request_dispatch_service.py](file://app/transport/services/ride_request_dispatch_service.py)
- [ride_options_routes.py](file://app/transport/api/ride_options_routes.py)
- [payment_service.py](file://app/transport/services/payment_service.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [test_transport_booking_route_path.py](file://tests/test_transport_booking_route_path.py)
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
This document explains the Booking and Matching System for on-demand ride hailing. It covers the full lifecycle from a rider’s request through driver matching, offer generation, assignment, completion, cancellation, reassignment, and fallback behavior. It also documents integration points with the Wallet system for payment processing and the notification system for real-time updates to drivers and passengers.

The design separates pre-Booking matching (RideRequest and SearchCycle) from canonical Booking state management. Matching is bounded by a fixed window and pool size, uses a deterministic ranking algorithm, and persists durable offers so that driver acceptance can be processed atomically into a Booking.

## Project Structure
The relevant transport subsystem lives under `app/transport`. The most important files for this document are:
- Data models and lifecycle vocabularies: `app/transport/models.py`
- Booking lifecycle and status transitions: `app/transport/services/booking_service.py`
- Driver discovery and ranking: `app/transport/services/matching_service.py`
- Request-first dispatch, offers, and conversion: `app/transport/services/ride_request_dispatch_service.py`
- Fare discovery and supply-by-class routing: `app/transport/api/ride_options_routes.py`
- Payment settlement and wallet integration: `app/transport/services/payment_service.py`, `app/transport/api/booking_routes.py`
- End-to-end acceptance test confirming conversion: `tests/test_transport_booking_route_path.py`

```mermaid
graph TB
Rider["Rider App"] --> API["Transport API"]
API --> RRDS["RideRequestDispatchService"]
API --> BOS["BookingService"]
RRDS --> MS["MatchingService"]
MS --> Avail["Availability Service"]
RRDS --> DB[("PostgreSQL")]
BOS --> DB
API --> Pay["PaymentService"]
Pay --> Wallet["Wallet / Marketplace Invoice"]
RRDS --> Notify["NotificationService"]
MS --> Notify
```

**Diagram sources**
- [ride_request_dispatch_service.py:1-250](file://app/transport/services/ride_request_dispatch_service.py#L1-L250)
- [matching_service.py:1-250](file://app/transport/services/matching_service.py#L1-L250)
- [booking_service.py:170-369](file://app/transport/services/booking_service.py#L170-L369)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)
- [booking_routes.py:741-773](file://app/transport/api/booking_routes.py#L741-L773)

**Section sources**
- [models.py:1322-1450](file://app/transport/models.py#L1322-L1450)
- [ride_request_dispatch_service.py:1-250](file://app/transport/services/ride_request_dispatch_service.py#L1-L250)
- [matching_service.py:1-250](file://app/transport/services/matching_service.py#L1-L250)
- [booking_service.py:170-369](file://app/transport/services/booking_service.py#L170-L369)

## Core Components
- RideRequest and SearchCycle represent the pre-Booking matching lifecycle. A RideRequest holds trip facts, fare estimate metadata, and lifecycle status; a SearchCycle represents one matching window with an immutable ranked candidate pool and terminal reasons.
- MatchingService discovers eligible drivers, enforces service-type and vehicle-class compatibility, computes proximity-based scores, and returns ranked candidates.
- RideRequestDispatchService creates durable offers, manages per-offer timeouts, advances to the next candidate, closes expired windows, and converts a successful driver acceptance into a canonical Booking.
- BookingService defines the canonical Booking status machine and transition rules, including the NO_MATCH terminal matching-failure state and its manual retry edge back to CONFIRMED.
- PaymentService integrates with the Wallet system to settle completed rides when Wallet is selected.

**Section sources**
- [models.py:1322-1450](file://app/transport/models.py#L1322-L1450)
- [matching_service.py:114-202](file://app/transport/services/matching_service.py#L114-L202)
- [ride_request_dispatch_service.py:110-270](file://app/transport/services/ride_request_dispatch_service.py#L110-L270)
- [booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)

## Architecture Overview
The system follows a request-first architecture:
- A rider creates a RideRequest with pickup/dropoff, service type, passenger count, and optional scheduled pickup time.
- Matching begins inside a bounded window. The first ranked candidate receives a durable offer with a response deadline.
- If the driver accepts within the deadline, the system atomically creates a Booking, links it to the RideRequest and SearchCycle, and transitions states accordingly.
- If no driver accepts, the cycle expires with a terminal reason (no_supply or all_rejected). The rider may retry, which opens a new SearchCycle.
- After assignment, the Booking proceeds through standard lifecycle states until completion. Wallet payments are settled at completion.

```mermaid
sequenceDiagram
participant R as "Rider"
participant API as "Transport API"
participant RR as "RideRequestDispatchService"
participant MS as "MatchingService"
participant DB as "PostgreSQL"
participant N as "NotificationService"
participant P as "PaymentService"
participant W as "Wallet"
R->>API : Create RideRequest
API->>RR : start_search(public_id)
RR->>MS : _ranked_candidates(proxy)
MS-->>RR : ranked pool
RR->>DB : Insert OfferAttempt + update SearchCycle
RR->>N : notify driver (best-effort)
RR-->>API : offered + deadline
Note over RR,DB : Driver accepts within deadline
API->>RR : accept_offer(reference, driver_id, vehicle_id)
RR->>DB : Convert to Booking + link cycle
RR-->>API : assigned + booking_reference
Note over API,P,W : Trip completion with Wallet
API->>P : process_payment(booking_id, wallet)
P->>W : settle_after_completion(...)
W-->>P : paid + transaction_id
P-->>API : captured
```

**Diagram sources**
- [ride_request_dispatch_service.py:188-270](file://app/transport/services/ride_request_dispatch_service.py#L188-L270)
- [ride_request_dispatch_service.py:332-379](file://app/transport/services/ride_request_dispatch_service.py#L332-L379)
- [matching_service.py:114-202](file://app/transport/services/matching_service.py#L114-L202)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)
- [test_transport_booking_route_path.py:523-549](file://tests/test_transport_booking_route_path.py#L523-L549)

## Detailed Component Analysis

### Booking Lifecycle and Status Transitions
The canonical Booking lifecycle is enforced server-side through a single source of truth for allowed transitions. Key behaviors:
- DRAFT → PENDING_PAYMENT → CONFIRMED → ASSIGNED → DRIVER_EN_ROUTE → PICKUP_ARRIVED → IN_PROGRESS → COMPLETED.
- CANCELLED and NO_SHOW are terminal. DISPUTED can resolve to COMPLETED or CANCELLED.
- MATCH-01 adds NO_MATCH as a terminal matching-failure state reachable from CONFIRMED. The only outbound edge is NO_MATCH → CONFIRMED via manual “Try again” retry_matching.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> PENDING_PAYMENT
DRAFT --> CANCELLED
PENDING_PAYMENT --> CONFIRMED
PENDING_PAYMENT --> CANCELLED
CONFIRMED --> ASSIGNED
CONFIRMED --> NO_MATCH
CONFIRMED --> CANCELLED
ASSIGNED --> DRIVER_EN_ROUTE
ASSIGNED --> CANCELLED
DRIVER_EN_ROUTE --> PICKUP_ARRIVED
DRIVER_EN_ROUTE --> CANCELLED
PICKUP_ARRIVED --> IN_PROGRESS
PICKUP_ARRIVED --> NO_SHOW
IN_PROGRESS --> COMPLETED
IN_PROGRESS --> DISPUTED
DISPUTED --> COMPLETED
DISPUTED --> CANCELLED
NO_MATCH --> CONFIRMED
```

**Diagram sources**
- [booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)

**Section sources**
- [booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)

### Pre-Booking Matching: RideRequest and SearchCycle
- RideRequest stores trip facts, fare estimate metadata, and lifecycle status. Its statuses include searching, converting, converted, and cancelled.
- SearchCycle represents one matching window with statuses searching, converting, completed, expired, and cancelled. Terminal reasons are no_supply and all_rejected.
- Active cycles are constrained by a partial unique index so only one active cycle exists per request. Retries create a new cycle number and key.

```mermaid
classDiagram
class RideRequest {
+public_id
+user_id
+idempotency_key
+pickup_location
+dropoff_location
+service_type
+vehicle_class
+passenger_count
+fare_estimate_amount
+currency_code
+payment_method
+status
+request_metadata
}
class SearchCycle {
+ride_request_id
+cycle_number
+cycle_key
+status
+started_at
+deadline
+completed_at
+terminal_reason
+cycle_metadata
}
class OfferAttempt {
+cycle_id
+driver_id
+vehicle_id
+attempt_number
+candidate_rank
+status
+offered_at
+response_deadline
+responded_at
+outcome_detail
}
RideRequest "1" o-- "*" SearchCycle : "cycles"
SearchCycle "1" o-- "*" OfferAttempt : "attempts"
```

**Diagram sources**
- [models.py:1322-1450](file://app/transport/models.py#L1322-L1450)

**Section sources**
- [models.py:1322-1450](file://app/transport/models.py#L1322-L1450)

### Matching Algorithm and Candidate Ranking
Matching evaluates eligibility and ranks candidates using:
- Eligibility filters: service type, exact assigned vehicle class, profile vehicle classes, passenger capacity, and service area support.
- Scoring factors: proximity bands, exact vehicle class match, driver rating, acceptance rate, and required service-type eligibility.
- Estimated arrival time derived from distance.

```mermaid
flowchart TD
Start(["Start matching"]) --> Pool["Discover available candidates"]
Pool --> Filter{"Eligible?"}
Filter --> |No| NextCand["Next candidate"]
Filter --> |Yes| Score["Compute score<br/>proximity + class + rating + acceptance + eligibility"]
Score --> Threshold{"Score >= 40?"}
Threshold --> |No| NextCand
Threshold --> |Yes| Rank["Add to ranked list"]
NextCand --> More{"More candidates?"}
More --> |Yes| Filter
More --> |No| Sort["Sort by score descending"]
Sort --> Return(["Return ranked candidates"])
```

**Diagram sources**
- [matching_service.py:550-635](file://app/transport/services/matching_service.py#L550-L635)

**Section sources**
- [matching_service.py:114-202](file://app/transport/services/matching_service.py#L114-L202)
- [matching_service.py:550-635](file://app/transport/services/matching_service.py#L550-L635)

### Ride Request Flow: Geocoding, Fare Estimation, and Offer Generation
- Geocoding and route measurement are captured in request metadata (distance basis, provider, geometry, duration).
- Fare estimation is stored alongside the request and later used during offer display and acceptance.
- Offer generation snapshots the top-ranked candidates (bounded by pool size), inserts a durable OfferAttempt, sets a response deadline, and notifies the driver.

```mermaid
flowchart TD
Req(["Create RideRequest"]) --> Geo["Geocode + measure route"]
Geo --> Meta["Persist request_metadata<br/>distance_km, route_provider,<br/>route_geometry_polyline, etc."]
Meta --> Estimate["Store fare_estimate_amount + currency"]
Estimate --> Cycle["Open SearchCycle"]
Cycle --> Rank["Snapshot ranked pool"]
Rank --> Offer["Insert OfferAttempt + deadline"]
Offer --> Notify["Notify driver (best-effort)"]
Notify --> Wait["Await driver response"]
```

**Diagram sources**
- [ride_request_dispatch_service.py:110-270](file://app/transport/services/ride_request_dispatch_service.py#L110-L270)
- [ride_request_service.py:501-527](file://app/transport/services/ride_request_service.py#L501-L527)

**Section sources**
- [ride_request_dispatch_service.py:110-270](file://app/transport/services/ride_request_dispatch_service.py#L110-L270)
- [ride_request_service.py:501-527](file://app/transport/services/ride_request_service.py#L501-L527)

### Assignment Process and Conversion
- When a driver accepts within the offer deadline, the system converts the RideRequest into a canonical Booking, links the SearchCycle, and transitions the request to converted.
- The resulting Booking is ASSIGNED with the accepted driver and vehicle. Tests confirm the request status becomes converted, the cycle completes, and the Booking reflects the assignment.

```mermaid
sequenceDiagram
participant API as "Transport API"
participant RR as "RideRequestDispatchService"
participant DB as "PostgreSQL"
participant Test as "Acceptance Test"
API->>RR : accept_offer(reference, driver_id, vehicle_id)
RR->>DB : Create Booking + set ASSIGNED
RR->>DB : Set request.status = converted
RR->>DB : Mark SearchCycle completed
RR-->>API : result with booking_reference
Test->>DB : Assert request.converted_at set
Test->>DB : Assert cycle.completed
Test->>DB : Assert Booking.ASSIGNED + assigned_driver_id + assigned_vehicle_id
```

**Diagram sources**
- [ride_request_dispatch_service.py:332-379](file://app/transport/services/ride_request_dispatch_service.py#L332-L379)
- [test_transport_booking_route_path.py:523-549](file://tests/test_transport_booking_route_path.py#L523-L549)

**Section sources**
- [test_transport_booking_route_path.py:523-549](file://tests/test_transport_booking_route_path.py#L523-L549)
- [ride_request_dispatch_service.py:332-379](file://app/transport/services/ride_request_dispatch_service.py#L332-L379)

### Cancellation Policies and Reassignment Logic
- Before conversion, a rider can cancel a searching request. Active offers are withdrawn, the cycle is cancelled, and the request is marked cancelled.
- After conversion, cancellation moves through the Booking lifecycle (e.g., CONFIRMED → CANCELLED).
- Reassignment logic: if an offer times out or is declined, the cycle advances to the next ranked candidate. If no eligible candidates remain, the cycle expires with terminal reason all_rejected or no_supply.

```mermaid
flowchart TD
Cancel(["Cancel searching request"]) --> Lock["Lock request + cycle"]
Lock --> Offers{"Active offers?"}
Offers --> |Yes| Withdraw["Mark attempts withdrawn"]
Offers --> |No| Skip["Skip"]
Withdraw --> Close["Set cycle.cancelled + terminal_reason"]
Skip --> Close
Close --> Req["Set request.cancelled"]
```

**Diagram sources**
- [ride_request_dispatch_service.py:454-500](file://app/transport/services/ride_request_dispatch_service.py#L454-L500)

**Section sources**
- [ride_request_dispatch_service.py:454-500](file://app/transport/services/ride_request_dispatch_service.py#L454-L500)

### Fallback Mechanisms and No-Match Scenarios
- If no eligible drivers exist, the cycle expires with terminal reason no_supply.
- If all offered drivers reject or time out, the cycle expires with terminal reason all_rejected.
- The Booking status machine exposes NO_MATCH as a terminal matching-failure state. Riders may manually reopen via retry_matching, which transitions NO_MATCH → CONFIRMED.

**Section sources**
- [models.py:1322-1450](file://app/transport/models.py#L1322-L1450)
- [booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [ride_request_dispatch_service.py:155-186](file://app/transport/services/ride_request_dispatch_service.py#L155-L186)

### Real-Time Matching Updates, Driver Notifications, and Passenger Communication
- Driver notifications are sent best-effort when an offer is created. Failures do not roll back durable offer creation; drivers can still discover offers via polling endpoints.
- Matching constants define a 3-minute matching window, a pool of five drivers per cycle, and a 25-second per-offer timeout.
- Passenger communication occurs through Booking lifecycle events and status synchronization after assignment.

**Section sources**
- [ride_request_dispatch_service.py:110-131](file://app/transport/services/ride_request_dispatch_service.py#L110-L131)
- [matching_service.py:41-53](file://app/transport/services/matching_service.py#L41-L53)

### Integration Points: Wallet and Notification System
- For trips selecting Wallet, completion triggers settlement through the marketplace invoice service. Insufficient funds raise a validation error; other failures raise service unavailable errors.
- Successful settlement returns a transaction ID and marks payment captured.
- Notifications are integrated via NotificationService for driver offer delivery and post-assignment updates.

**Section sources**
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)
- [booking_routes.py:741-773](file://app/transport/api/booking_routes.py#L741-L773)
- [ride_request_dispatch_service.py:110-131](file://app/transport/services/ride_request_dispatch_service.py#L110-L131)

### Edge Cases
- No-match scenarios: handled by terminal reasons on SearchCycle and NO_MATCH on Booking.
- Driver rejection handling: timed-out or declined offers advance to the next candidate; exhaustion leads to expiry.
- Service area restrictions: eligibility checks filter out unsupported areas before scoring.
- Scheduled rides: dispatch is gated by a lead window; rides outside the window are not dispatched early.

**Section sources**
- [matching_service.py:550-635](file://app/transport/services/matching_service.py#L550-L635)
- [matching_service.py:74-95](file://app/transport/services/matching_service.py#L74-L95)
- [ride_request_dispatch_service.py:155-186](file://app/transport/services/ride_request_dispatch_service.py#L155-L186)

## Dependency Analysis
Key dependencies and coupling:
- RideRequestDispatchService depends on MatchingService for candidate discovery and ranking, and on NotificationService for driver notifications.
- MatchingService depends on availability services and GEO utilities for distance calculations.
- PaymentService depends on the Wallet module via marketplace invoice settlement.
- BookingService owns the canonical status machine and is referenced across routes and tests.

```mermaid
graph LR
RRDS["RideRequestDispatchService"] --> MS["MatchingService"]
RRDS --> NS["NotificationService"]
MS --> Avail["Availability Service"]
MS --> GEO["GEO Utilities"]
Pay["PaymentService"] --> WAL["Wallet / Marketplace Invoice"]
BOS["BookingService"] --> STATUS["Status Machine"]
```

**Diagram sources**
- [ride_request_dispatch_service.py:1-250](file://app/transport/services/ride_request_dispatch_service.py#L1-L250)
- [matching_service.py:1-250](file://app/transport/services/matching_service.py#L1-L250)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)
- [booking_service.py:170-369](file://app/transport/services/booking_service.py#L170-L369)

**Section sources**
- [ride_request_dispatch_service.py:1-250](file://app/transport/services/ride_request_dispatch_service.py#L1-L250)
- [matching_service.py:1-250](file://app/transport/services/matching_service.py#L1-L250)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)
- [booking_service.py:170-369](file://app/transport/services/booking_service.py#L170-L369)

## Performance Considerations
- Matching window and pool size are bounded (3 minutes, 5 drivers) to limit database reads and offer churn.
- Candidate ranking uses a single availability read plus in-memory ranking per class during fare discovery to avoid repeated queries.
- Proximity scoring uses straight-line distance in meters from GEO utilities, converted to kilometers for the Transport contract.
- Best-effort notifications decouple delivery from durable offer persistence, improving resilience under load.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- No eligible drivers: verify service type, vehicle class, passenger capacity, and service area support. Check matching logs for no_supply terminal reason.
- Driver did not receive offer: check notification logs; offers remain discoverable via polling even if notifications fail.
- Acceptance race conditions: ensure idempotent calls to accept_offer; the system serializes acceptance via row locks and unique constraints.
- Wallet settlement failures: insufficient funds return validation errors; other failures indicate service unavailability. Confirm wallet balance and retry after resolution.

**Section sources**
- [ride_request_dispatch_service.py:155-186](file://app/transport/services/ride_request_dispatch_service.py#L155-L186)
- [ride_request_dispatch_service.py:110-131](file://app/transport/services/ride_request_dispatch_service.py#L110-L131)
- [payment_service.py:191-217](file://app/transport/services/payment_service.py#L191-L217)

## Conclusion
The Booking and Matching System implements a robust, request-first architecture with durable matching history, bounded search windows, and atomic conversion to canonical Bookings. Matching evaluates eligibility and ranks candidates deterministically, while assignment guarantees are enforced through database-level constraints. Cancellations, reassignments, and fallbacks are clearly modeled, and integrations with Wallet and notifications provide end-to-end operational visibility.