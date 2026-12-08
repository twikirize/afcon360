# Booking & Matching System

<cite>
**Referenced Files in This Document**
- [booking_service.py](file://app/transport/services/booking_service.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [offer_service.py](file://app/transport/services/offer_service.py)
- [reservation_service.py](file://app/transport/services/reservation_service.py)
- [assignment_service.py](file://app/transport/services/assignment_service.py)
- [ride_request_service.py](file://app/transport/services/ride_request_service.py)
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
This document explains the Booking and Matching System for ride requests, covering the full lifecycle from request creation through driver matching, offer distribution, reservation state management, assignment finalization, cancellation policy enforcement, refund recording, and dispute handling. It focuses on:
- Ride request service that validates inputs and initiates booking creation.
- Matching service that ranks drivers by proximity, availability, ratings, capacity, and vehicle class compatibility.
- Offer system that advertises matches to qualified drivers with TTL-based timeouts and durable decline/offered ledgers.
- Reservation service that manages reservation states and supply/capacity guarantees.
- Assignment service that atomically claims a driver/vehicle pair and releases resources at terminal transitions.
- Cancellation policies, refund recording, and no-match/dispute workflows.

## Project Structure
The transport module organizes lifecycle logic into focused services under `app/transport/services`:
- `BookingService` handles booking creation, validation, fare quoting, and cancellation policy.
- `MatchingService` discovers candidates, ranks them, and drives the dispatch loop.
- `OfferService` provides transient Redis-backed offers with atomic accept/decline and sweep utilities.
- `TransportReservationService` manages reservations, supply coverage, capacity consumption, and obligation transitions.
- `AssignmentService` is the single authority for claim and release, including no-match closure.
- `RideRequestService` normalizes incoming ride requests before delegating to booking creation.

```mermaid
graph TB
subgraph "Transport Services"
RRS["RideRequestService"]
BS["BookingService"]
MS["MatchingService"]
OS["OfferService"]
RS["TransportReservationService"]
AS["AssignmentService"]
end
RRS --> BS
BS --> MS
MS --> OS
MS --> AS
BS --> AS
RS --> AS
```

**Diagram sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

**Section sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

## Core Components
- Ride Request Service: Normalizes and validates ride requests, reuses shared booking validators, and delegates to booking creation.
- Booking Service: Validates canonical locations, enforces service-area rules, loads signed road-route quotes, computes estimates, checks payment eligibility, creates bookings, records lifecycle events, and applies cancellation policies.
- Matching Service: Discovers available drivers, filters by geofencing and eligibility, ranks by proximity/rating/acceptance/class/capacity, and orchestrates offer creation and outcome detection.
- Offer Service: Creates transient per-driver offers, supports atomic accept via Lua CAS, records durable offered/declined ledger entries, and sweeps stale references.
- Reservation Service: Creates reservations with idempotency, evaluates policy, locks specific vehicles when required, verifies continuous supply coverage and capacity, materializes lines, and advances obligation states.
- Assignment Service: Claims CONFIRMED bookings atomically (driver + vehicle), enforces authorization and conflict guards, releases resources on terminal transitions, and closes pre-trip assignments as NO_MATCH.

**Section sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

## Architecture Overview
The system separates concerns across services while maintaining strict ownership boundaries:
- Booking creation is authoritative; it persists canonical location snapshots, signed route facts, and fare metadata.
- Matching is non-authoritative for assignment; it only proposes candidates and creates transient offers.
- Offers are transient and never override assignment state; ownership transfers exclusively through AssignmentService.claim.
- Reservations manage supply and obligations independently of trip execution.
- Assignment is the single authority for claiming and releasing resources, ensuring consistency across all paths.

```mermaid
sequenceDiagram
participant Client as "Client"
participant RRS as "RideRequestService"
participant BS as "BookingService"
participant MS as "MatchingService"
participant OS as "OfferService"
participant AS as "AssignmentService"
Client->>RRS : Create ride request
RRS->>BS : Validate + create booking
BS-->>Client : Booking created (PENDING_PAYMENT)
Client->>MS : discover_and_offer(booking_id)
MS->>OS : create_offer(booking_ref, driver_id, vehicle_id)
OS-->>MS : Offer created (offered, ttl)
Client->>OS : accept_offer(booking_ref, driver_id)
OS-->>AS : Atomic accept -> claim
AS-->>Client : ASSIGNED (driver + vehicle)
```

**Diagram sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:193-243](file://app/transport/services/offer_service.py#L193-L243)
- [offer_service.py:787-840](file://app/transport/services/offer_service.py#L787-L840)
- [assignment_service.py:109-413](file://app/transport/services/assignment_service.py#L109-L413)

## Detailed Component Analysis

### Ride Request Service
Purpose:
- Normalize incoming ride requests and reuse shared booking validation.
- Ensure consistent pickup time authority and mode handling before delegation.

Key behaviors:
- Requires idempotency key and validates core fields using shared booking validator.
- Normalizes pickup_time based on booking_mode and passes validated view to booking creation.

```mermaid
flowchart TD
Start(["Ride request received"]) --> Validate["Validate idempotency_key and fields"]
Validate --> ModeCheck{"Mode = scheduled?"}
ModeCheck --> |Yes| UsePickupTime["Use client pickup_time"]
ModeCheck --> |No| UseServerTime["Use server timestamp"]
UsePickupTime --> Delegate["Delegate to BookingService.create_booking"]
UseServerTime --> Delegate
Delegate --> End(["Booking creation result"])
```

**Diagram sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)

**Section sources**
- [ride_request_service.py:238-267](file://app/transport/services/ride_request_service.py#L238-L267)

### Booking Service
Responsibilities:
- Enforce canonical geographic contract for pickup/dropoff coordinates.
- Build canonical location snapshots with provenance evidence.
- Enforce service-area policy and validate signed road-route quote.
- Compute estimate, verify currency, check payment method eligibility.
- Persist booking with metadata (route facts, distance basis, schedule).
- Record lifecycle events and emit notifications.
- Apply cancellation policy and record refunds/credits without touching wallet directly.

Important details:
- Coordinates must use latitude/longitude; lat/lng keys are rejected.
- Text-only endpoints are rejected at creation; both sides must resolve to coordinates.
- Service area enforcement occurs at the write boundary.
- Fare quote token is mandatory; quoted_at is frozen reference time.
- Instant rides ignore client pickup_time; scheduled rides require timezone-aware pickup_time with minimum lead time.
- Pre-creation matchability check ensures selected vehicle class has supply.

Cancellation policy highlights:
- Stage-aware fees: PENDING_PAYMENT/CONFIRMED typically zero; post-assignment may incur fees.
- Safety categories waive fees.
- Driver credit computed for late rider cancellations when applicable.
- Metadata records fee tier, percentage, refund estimate, and initiation source.

```mermaid
flowchart TD
A(["create_booking"]) --> B["Sanitize + idempotency dedupe"]
B --> C["validate_booking_request"]
C --> D["Resolve canonical coordinates"]
D --> E["Build canonical location snapshots"]
E --> F["Enforce service area trip"]
F --> G["Load signed road-quote + validate"]
G --> H["Compute estimate + currency check"]
H --> I["Payment method eligibility"]
I --> J{"Mode instant or scheduled?"}
J --> |Instant| K["pickup_time = now (UTC)"]
J --> |Scheduled| L["Resolve local pickup_time + lead time"]
K --> M["Matchable candidates check"]
L --> M
M --> N["Persist Booking + lifecycle events"]
N --> O["Return booking data"]
```

**Diagram sources**
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)

**Section sources**
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [booking_service.py:997-1200](file://app/transport/services/booking_service.py#L997-L1200)

### Matching Service
Responsibilities:
- Discover active candidate pool filtered by service type, passenger count, zone, and vehicle class.
- Filter out drivers without fresh canonical locations and outside pickup area.
- Rank by proximity bands, exact vehicle class match, rating, acceptance rate, and service eligibility.
- Drive dispatch loop: create transient offers for top-ranked candidates, handle failures gracefully.
- Detect terminal matching outcomes: all_rejected vs no_supply based on window expiry and offer history.

Algorithm summary:
- Freshness cutoff uses tracking TTL; only drivers with valid canonical coordinates pass.
- Geofencing enabled? Check driver against pickup area; exclude unsupported.
- Eligibility gates: requested class must equal actual assigned class; profile classes and service types must include the request; passenger capacity constraints enforced.
- Score components: proximity (bands), exact class match (+25), rating (scaled), acceptance rate (scaled), service eligibility (+10).
- Minimum score threshold; sort descending; select top N for offers.

Dispatch loop:
- Scheduled rides gated by lead window.
- For each candidate, skip if already accepted; create transient offer; notify driver for fresh offers.
- On Redis failure, degrade safely and leave booking CONFIRMED/unassigned for rediscovery.

Outcome detection:
- Pool exhausted fast path: declined distinct drivers >= pool size -> all_rejected immediately.
- Window expiry: zero offers ever -> no_supply; any offered -> all_rejected.

```mermaid
flowchart TD
S(["discover_and_offer"]) --> G["scheduled_not_due_reason?"]
G --> |Not due| Exit1["Return not_due"]
G --> |Due| P["_ranked_candidates()"]
P --> Q{"Ranked > 0?"}
Q --> |No| Exit2["Return no_suitable_drivers"]
Q --> |Yes| Loop["For each candidate up to max_candidates"]
Loop --> Check["Existing accepted? Skip"]
Check --> Create["create_offer(booking_ref, driver_id, vehicle_id)"]
Create --> Notify["Best-effort new offer notification"]
Notify --> Next["Next candidate"]
Next --> Loop
Loop --> Done["Return offers_created + driver_ids"]
```

**Diagram sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [matching_service.py:485-635](file://app/transport/services/matching_service.py#L485-L635)
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)

**Section sources**
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)

### Offer Service
Responsibilities:
- Provide transient per-driver offer storage in Redis with TTL.
- Support atomic accept via Lua CAS; reject expired/conflict offers.
- Record durable offered/declined ledger entries in booking metadata (admin-visible only).
- Clean up offers after successful claim, cancellation, or release.
- Sweep stale driver SET and booking index references.

Key operations:
- create_offer: writes per-driver hash, driver SET, booking index; records ledger entry.
- accept_offer: Lua script checks expected status and owner; updates to accepted and removes from indices.
- decline_offer: Lua script withdraws offer; records ledger; triggers terminal check.
- cleanup_offer: scoped or booking-wide removal of transient structures.
- sweep_expired_page: bounded SCAN pages with lock to prune stale refs.

```mermaid
sequenceDiagram
participant MS as "MatchingService"
participant OS as "OfferService"
participant DB as "Database"
MS->>OS : create_offer(ref, driver_id, vehicle_id)
OS->>DB : record_offer_ledger(ref, driver_id, "offered")
OS-->>MS : Offer created
Note over OS : TTL-based expiration
MS->>OS : get_offer(ref, driver_id)
OS-->>MS : Offer or None
```

**Diagram sources**
- [offer_service.py:193-243](file://app/transport/services/offer_service.py#L193-L243)
- [offer_service.py:245-320](file://app/transport/services/offer_service.py#L245-L320)
- [offer_service.py:787-840](file://app/transport/services/offer_service.py#L787-L840)
- [offer_service.py:842-891](file://app/transport/services/offer_service.py#L842-L891)
- [offer_service.py:893-929](file://app/transport/services/offer_service.py#L893-L929)
- [offer_service.py:933-1100](file://app/transport/services/offer_service.py#L933-L1100)

**Section sources**
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)

### Reservation Service
Responsibilities:
- Create reservations with idempotency and policy evaluation.
- Lock specific vehicles when required; prove ownership and eligibility.
- Verify continuous supply coverage and sufficient capacity per slice.
- Materialize reservation lines and transition states (DRAFT -> HELD -> RESERVED).
- Apply obligation events (deposit/paid) and promote to RESERVED when obligations satisfied.
- Cancel reservations with proper locking and line state updates.

Key invariants:
- Idempotency key uniqueness per user.
- Specific-mode requires exact vehicle list and overlap guard.
- Continuous coverage across [window_start, window_end).
- Capacity accounting per overlapping supply slice.

```mermaid
flowchart TD
A(["create_reservation"]) --> V["Validate inputs + idempotency"]
V --> P["Policy evaluation"]
P --> M{"Mode = specific?"}
M --> |Yes| L["Lock vehicles + prove ownership + overlap guard"]
M --> |No| C["Supply coverage + capacity check"]
L --> C
C --> H["Persist DRAFT header"]
H --> ML["Materialise lines"]
ML --> T["Transition DRAFT -> HELD"]
T --> O{"Obligation satisfies RESERVED?"}
O --> |Yes| R["Transition HELD -> RESERVED"]
O --> |No| Hold["Stay HELD"]
```

**Diagram sources**
- [reservation_service.py:83-285](file://app/transport/services/reservation_service.py#L83-L285)
- [reservation_service.py:385-453](file://app/transport/services/reservation_service.py#L385-L453)
- [reservation_service.py:458-574](file://app/transport/services/reservation_service.py#L458-L574)
- [reservation_service.py:579-627](file://app/transport/services/reservation_service.py#L579-L627)
- [reservation_service.py:632-747](file://app/transport/services/reservation_service.py#L632-L747)
- [reservation_service.py:752-814](file://app/transport/services/reservation_service.py#L752-L814)

**Section sources**
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)

### Assignment Service
Responsibilities:
- Single authority for claim (atomic driver+vehicle assignment) and release (resource-freeing terminal transitions).
- Enforce booking state gate, driver readiness, vehicle authorization, and reverse active-booking conflicts.
- Capture ACTUAL_END lifecycle event on completion using closest GEO observation.
- Close pre-trip assignments as NO_MATCH with reason and resource release.

Claim flow:
- Acquire driver row lock; verify active vehicle assignment; authorize vehicle source.
- Re-check matchability unless forced; update booking to ASSIGNED atomically.
- Guard driver engagement and vehicle engagement; mark vehicle unavailable.
- Audit, invalidate read cache, notify passenger, clean transient offers.

Release flow:
- Transition to terminal status; clear assignment; free vehicle if no other active booking holds it.
- Capture ACTUAL_END on COMPLETED; clean transient offers; audit.

No-match closure:
- Only pre-trip assignment states eligible; set NO_MATCH with reason; clear assignment timestamps; free vehicle; audit.

```mermaid
sequenceDiagram
participant OS as "OfferService"
participant AS as "AssignmentService"
participant DB as "Database"
OS->>AS : claim(booking_ref, driver_id, vehicle_id)
AS->>DB : SELECT FOR UPDATE driver + history
AS->>DB : Update Booking -> ASSIGNED
AS->>DB : Mark Vehicle unavailable
AS-->>OS : Claim success
Note over AS,DB : Release on terminal transitions
```

**Diagram sources**
- [assignment_service.py:109-413](file://app/transport/services/assignment_service.py#L109-L413)
- [assignment_service.py:500-655](file://app/transport/services/assignment_service.py#L500-L655)
- [assignment_service.py:657-819](file://app/transport/services/assignment_service.py#L657-L819)

**Section sources**
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

## Dependency Analysis
- BookingService depends on MatchingService for pre-creation matchability checks and on AssignmentService for post-assignment cancellations.
- MatchingService depends on OfferService for transient offers and on AssignmentService for legacy assign delegation.
- OfferService depends on AssignmentService errors and calls back to MatchingService for terminal checks on decline.
- ReservationService depends on state machine and policy evaluator; does not depend on trip execution services.
- AssignmentService depends on AvailabilityService for authorization and on MatchingService for matchability re-checks.

```mermaid
graph LR
BS["BookingService"] --> MS["MatchingService"]
BS --> AS["AssignmentService"]
MS --> OS["OfferService"]
MS --> AS
OS --> AS
RS["ReservationService"] --> SM["State Machine"]
RS --> PE["Policy Evaluator"]
AS --> AV["AvailabilityService"]
AS --> MS
```

**Diagram sources**
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

**Section sources**
- [booking_service.py:327-895](file://app/transport/services/booking_service.py#L327-L895)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [offer_service.py:140-1104](file://app/transport/services/offer_service.py#L140-L1104)
- [reservation_service.py:60-877](file://app/transport/services/reservation_service.py#L60-L877)
- [assignment_service.py:103-824](file://app/transport/services/assignment_service.py#L103-L824)

## Performance Considerations
- Matching window and pool size are configurable; default 3-minute window and pool of 5 drivers.
- Offer TTL is configurable; default 300 seconds; can be overridden via configuration.
- Redis-backed offers provide low-latency advertising; sweep tasks prune stale references incrementally.
- Booking read cache reduces repeated queries; invalidated on assignment/release.
- Supply coverage and capacity checks use deterministic ordering and row locks to avoid deadlocks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- No suitable drivers: ensure drivers have fresh canonical locations, are within pickup area, and meet class/service/capacity requirements.
- Offer expired/conflict: driver attempted to accept an offer that was already accepted or withdrawn; retry discovery.
- Booking cannot be cancelled: verify current status is in cancellable set; post-trip requires support process.
- Reservation conflict: overlapping supply declaration or vehicle window conflict; adjust windows or quantities.
- Dispatch claim failed: driver offline/busy, vehicle not active, or authorization expired; force flag admin-only.

**Section sources**
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)
- [offer_service.py:787-840](file://app/transport/services/offer_service.py#L787-L840)
- [booking_service.py:997-1200](file://app/transport/services/booking_service.py#L997-L1200)
- [reservation_service.py:385-453](file://app/transport/services/reservation_service.py#L385-L453)
- [assignment_service.py:109-413](file://app/transport/services/assignment_service.py#L109-L413)

## Conclusion
The Booking and Matching System enforces strong boundaries between request validation, matching, offers, reservations, and assignments. It prioritizes safety (canonical locations, signed quotes, service-area enforcement), correctness (atomic claims, terminal guards, continuous supply coverage), and resilience (degraded Redis behavior, idempotent retries, durable ledgers). Cancellation policies and no-match flows provide clear operator signals and preserve auditability without bypassing assignment authority.

[No sources needed since this section summarizes without analyzing specific files]