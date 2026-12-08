# Driver Matching API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/transport/routes.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [offer_service.py](file://app/transport/services/offer_service.py)
- [assignment_service.py](file://app/transport/services/assignment_service.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [SUPPLY-ELIGIBILITY-v1.md](file://docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md)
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
This document provides comprehensive API documentation for driver matching and assignment endpoints in the transport module. It covers driver search, offer creation, acceptance workflows, and assignment confirmation. It also documents eligibility criteria, distance calculations, availability checks, capacity constraints, matching algorithm parameters, scoring mechanisms, fallback strategies, client implementation examples, concurrency handling, race condition prevention, and performance optimization for high-volume matching scenarios.

## Project Structure
The driver matching system is implemented across several modules:
- Transport routes expose HTTP endpoints for availability, nearby drivers, and driver-facing operations.
- Matching service implements candidate discovery, ranking, offer orchestration, and terminal outcome detection.
- Offer service manages transient Redis-backed offers with per-driver isolation, TTLs, enrichment, and atomic accept/decline semantics.
- Assignment service performs authoritative, transactional claim operations that convert an accepted offer into a confirmed assignment.
- Mobile API exposes driver-scoped assignment views.

```mermaid
graph TB
Client["Client App"] --> Routes["Transport Routes<br/>availability, nearby drivers"]
Routes --> Matching["Matching Service<br/>discover_and_offer, find_driver_for_booking"]
Matching --> Offer["Offer Service<br/>create_offer, get_offer, list_driver_offers"]
Matching --> Availability["Availability Service<br/>available_candidates"]
Client --> DriverRoutes["Driver API Routes<br/>accept, decline"]
DriverRoutes --> Offer
DriverRoutes --> Assignment["Assignment Service<br/>claim"]
Offer --> Redis["Redis Store"]
Assignment --> DB["Database Transactions"]
```

**Diagram sources**
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)
- [matching_service.py:203-373](file://app/transport/services/matching_service.py#L203-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)
- [driver_routes.py:901-927](file://app/transport/api/driver_routes.py#L901-L927)

**Section sources**
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)
- [matching_service.py:203-373](file://app/transport/services/matching_service.py#L203-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)
- [driver_routes.py:901-927](file://app/transport/api/driver_routes.py#L901-L927)

## Core Components
- Transport routes provide public endpoints for vehicle availability and nearby active drivers.
- Matching service orchestrates candidate discovery, eligibility filtering, ranking, offer creation, and terminal outcome detection.
- Offer service persists transient offers per driver with TTLs, indexes, and enrichment; supports atomic accept/decline.
- Assignment service performs authoritative claims with strict guards, row locks, and authorization checks.
- Mobile API exposes driver-scoped assignment and vehicle information.

Key responsibilities:
- Eligibility: service type, passenger capacity, vehicle class, zone, freshness, online status, and authorization.
- Scoring: proximity bands, exact vehicle class match, rating, acceptance rate, service-type eligibility.
- Concurrency: Redis per-driver offer isolation, database row locks, atomic updates, and best-effort notifications.

**Section sources**
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)
- [matching_service.py:115-200](file://app/transport/services/matching_service.py#L115-L200)
- [matching_service.py:588-635](file://app/transport/services/matching_service.py#L588-L635)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)
- [mobile_api.py:1462-1494](file://app/auth/mobile_api.py#L1462-L1494)

## Architecture Overview
The matching architecture separates transient offer state from authoritative assignment state:
- Discovery and ranking compute eligible candidates and produce ranked lists.
- Offers are created per driver with TTLs and indexed by booking reference.
- Acceptance is atomic via Redis CAS; on success, assignment claim runs in a single transaction to update booking state and enforce all guards.
- Terminal outcomes detect pool exhaustion or window expiry without altering cancellation state.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant Routes as "Transport Routes"
participant Matching as "Matching Service"
participant Offer as "Offer Service"
participant DriverAPI as "Driver API Routes"
participant Assignment as "Assignment Service"
participant Redis as "Redis"
participant DB as "Database"
Rider->>Routes : GET /api/availability
Routes-->>Rider : {success, vehicles}
Rider->>Routes : GET /api/drivers/nearby?zone&vehicle_class&limit
Routes->>Matching : get_available_drivers(...)
Matching-->>Routes : drivers[]
Routes-->>Rider : {success, drivers[]}
Rider->>Matching : discover_and_offer(booking_id)
Matching->>Offer : create_offer(booking_ref, driver_id, vehicle_id)
Offer->>Redis : hset + expire + index
Matching-->>Rider : {offers_created, driver_ids}
DriverAPI->>Offer : accept_offer(booking_ref, driver_id)
Offer->>Redis : atomic CAS accept
DriverAPI->>Assignment : claim(booking_ref, driver_id, vehicle_id)
Assignment->>DB : row locks + guarded UPDATE
Assignment-->>DriverAPI : {status, assigned_driver_id, assigned_vehicle_id}
DriverAPI-->>Driver : {success, data}
```

**Diagram sources**
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)
- [driver_routes.py:901-927](file://app/transport/api/driver_routes.py#L901-L927)

## Detailed Component Analysis

### Driver Search Endpoints
- GET /api/availability
  - Purpose: Real-time vehicle availability grouped by class.
  - Response: { success: boolean, vehicles: array }
  - Error: { success: false, error: string }, 500
- GET /api/drivers/nearby
  - Query parameters:
    - zone: string (optional)
    - vehicle_class: string (optional)
    - limit: integer (default 5)
  - Response: { success: boolean, drivers: array }
  - Error: { success: false, error: string }, 500

Eligibility and availability:
- Candidates are filtered by service type, passenger count, vehicle class, and pickup zone.
- Drivers must be online, fresh (location updated within threshold), authorized, and unengaged.
- Capacity constraints ensure passenger_count <= driver_passenger_capacity.

Distance calculation:
- Uses canonical GEO straight-line distance in meters; converted to kilometers for proximity bands.
- Coordinates must be valid latitude/longitude pairs within ranges.

Scoring mechanism:
- Proximity bands: <5 km (+30), <10 km (+20), <15 km (+10).
- Exact assigned vehicle class match (+25).
- Driver average rating scaled (+0..+20).
- Acceptance rate scaled (+0..+15).
- Service-type eligibility (+10).
- Minimum score threshold: 40.
- Estimated arrival time heuristic based on distance.

Fallback strategies:
- Redis failures during offer creation degrade safely; booking remains CONFIRMED/unassigned for rediscovery.
- Terminal outcome detection distinguishes no_supply vs all_rejected without touching cancellation state.

Practical client example:
- Poll /api/drivers/nearby with zone and vehicle_class to surface available drivers.
- Use limit to cap results and reduce load.
- Display estimated arrival times derived from match scores.

**Section sources**
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)
- [matching_service.py:115-200](file://app/transport/services/matching_service.py#L115-L200)
- [matching_service.py:588-635](file://app/transport/services/matching_service.py#L588-L635)
- [matching_service.py:637-670](file://app/transport/services/matching_service.py#L637-L670)
- [SUPPLY-ELIGIBILITY-v1.md:217-237](file://docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md#L217-L237)

### Offer Creation and Discovery
- discover_and_offer(booking_id, max_candidates)
  - Orchestrates rediscovery for CONFIRMED+unassigned bookings.
  - Computes ranked candidates and creates transient offers for top candidates.
  - Returns { success, offers_created, driver_ids, ranked_count }.
  - Handles scheduled dispatch lead window and returns reasons when not due.
  - Best-effort notification to drivers for fresh offers.

Offer persistence:
- Per-driver offer hash with TTL and index membership.
- Enrichment attaches approved driver-visible contract fields.
- Durable ledger records offered/declined outcomes in booking metadata.

Client example:
- After booking confirmation, call discover_and_offer to initiate matching.
- Monitor offers_created and driver_ids to track progress.
- On Redis Unavailable, retry later; do not mark failure.

**Section sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)

### Offer Acceptance Workflow
- POST /api/transport/drivers/me/offers/<booking_reference>/accept
  - Atomic accept via Redis CAS.
  - On success, calls AssignmentService.claim to commit assignment.
  - Returns { success: true, data: {...}, offer: "accepted" }.
  - Errors:
    - 409 DispatchClaimError with kind and message.
    - 503 OfferUnavailableError when Redis is unavailable.

Acceptance guarantees:
- Redis CAS ensures only one driver can accept.
- Assignment claim enforces booking state, driver readiness, vehicle assignment, and authorization.
- Cleanup of offer on claim failure.

Client example:
- Driver polls offers until TTL expires.
- On accept, handle 409/503 errors and retry or notify user.
- After successful claim, show assignment details.

**Section sources**
- [driver_routes.py:901-927](file://app/transport/api/driver_routes.py#L901-L927)
- [offer_service.py:784-788](file://app/transport/services/offer_service.py#L784-L788)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)

### Assignment Confirmation
- AssignmentService.claim(booking_ref, driver_id, vehicle_id, actor=None, force=False, commit=True)
  - Transactional claim with row locks and guarded updates.
  - Guards:
    - Booking CONFIRMED and unassigned.
    - Driver exists and holds current active vehicle assignment.
    - Vehicle source authorization active.
    - Non-force claims re-check matchability rules at claim time.
  - Updates booking status to ASSIGNED and sets assigned_driver_id/assigned_vehicle_id.
  - Raises DispatchClaimError with typed kinds on failure.

Concurrent safety:
- Row-level locks establish total lock order.
- Active assignment verification prevents race between offer acceptance and vehicle claim.
- Admin-only force flag relaxes certain gates but never booking state or ownership guarantees.

Client example:
- After successful offer accept, display assignment confirmation.
- Handle DispatchClaimError codes to inform users about unavailability or conflicts.

**Section sources**
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)

### Driver Self-Service Assignments View
- GET /api/mobile/v1/driver/assignments
  - Requires bearer token for driver role.
  - Returns self-scoped assignments, owned vehicles, switchable vehicles, and history.
  - Excludes internal IDs from serialized output.

Client example:
- Driver app polls this endpoint to refresh assignment and vehicle context.
- Use returned vehicle details to present accurate trip info.

**Section sources**
- [mobile_api.py:1462-1494](file://app/auth/mobile_api.py#L1462-L1494)
- [test_mobile_driver_core_parity_api.py:325-335](file://tests/auth/test_mobile_driver_core_parity_api.py#L325-L335)

### Matching Algorithm Parameters and Fallbacks
- Matching window: configurable via TRANSPORT_MATCHING_WINDOW_SECONDS (default 180 seconds).
- Pool size: configurable via TRANSPORT_DISPATCH_MAX_CANDIDATES (default 5).
- Offer TTL: configurable via TRANSPORT_OFFER_TTL_SECONDS (default 25 seconds).
- Scheduled dispatch lead window: configurable via TRANSPORT_SCHEDULED_DISPATCH_LEAD_MINUTES (default 30 minutes).
- Terminal outcome detection:
  - all_rejected when live offer is None and declined distinct drivers >= pool size.
  - no_supply when window expired with zero offers ever created.

Fidelity and robustness:
- Freshness gate excludes drivers with stale or malformed location data.
- Best-effort notifications avoid undoing committed dispatch work.
- Durable ledger records outcomes for admin visibility.

**Section sources**
- [matching_service.py:41-64](file://app/transport/services/matching_service.py#L41-L64)
- [matching_service.py:375-393](file://app/transport/services/matching_service.py#L375-L393)
- [matching_service.py:396-470](file://app/transport/services/matching_service.py#L396-L470)
- [offer_service.py:246-320](file://app/transport/services/offer_service.py#L246-L320)

## Dependency Analysis
The matching pipeline depends on:
- Availability service for candidate discovery.
- GEO services for distance computation.
- Redis for transient offer state and indexing.
- Database transactions for authoritative assignment.
- Notification service for best-effort driver alerts.

```mermaid
classDiagram
class MatchingService {
+find_driver_for_booking(booking_id) Dict
+discover_and_offer(booking_id, max_candidates) Dict
+check_matching_outcome(booking_id) Dict
+assign_driver_to_booking(booking_id, driver_id, force_assignment) Dict
-_ranked_candidates(booking) Tuple
-_rank_drivers_for_booking(drivers, booking) List
-_calculate_distance(location1, location2) Optional[float]
}
class OfferService {
+create_offer(booking_ref, driver_id, vehicle_id, ttl) Dict
+get_offer(booking_ref, driver_id) Optional[Dict]
+list_driver_offers(driver_id) List[Dict]
+enrich_offer(offer) Dict
+accept_offer(booking_ref, driver_id) Dict
+record_offer_ledger(booking_ref, driver_id, outcome, vehicle_id) bool
}
class AssignmentService {
+claim(booking_ref, driver_id, vehicle_id, actor, force, commit) Dict
}
MatchingService --> OfferService : "creates offers"
MatchingService --> AssignmentService : "delegates legacy assign"
OfferService --> Redis : "persists transient offers"
AssignmentService --> DB : "transactional claim"
```

**Diagram sources**
- [matching_service.py:203-373](file://app/transport/services/matching_service.py#L203-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)

**Section sources**
- [matching_service.py:203-373](file://app/transport/services/matching_service.py#L203-L373)
- [offer_service.py:193-470](file://app/transport/services/offer_service.py#L193-L470)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)

## Performance Considerations
- Candidate discovery uses a single database read for the supply pool; per-class ranking avoids repeated SQL queries.
- Distance computation delegates to canonical GEO functions for efficient haversine math.
- Offer creation writes to Redis with TTLs; index membership enables fast listing and cleanup.
- Claim operations use row locks and guarded updates to prevent races and minimize contention.
- Best-effort notifications decouple dispatch from delivery reliability.
- Configurable windows and pool sizes allow tuning for high-volume scenarios.

Recommendations:
- Tune TRANSPORT_DISPATCH_MAX_CANDIDATES based on expected supply density.
- Adjust TRANSPORT_OFFER_TTL_SECONDS to balance driver response time and offer freshness.
- Cache frequently accessed vehicle classes and zones where appropriate.
- Monitor metrics for driver_matched and driver_assigned to detect bottlenecks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable during offer creation:
  - Symptom: OfferUnavailableError or degraded behavior.
  - Resolution: Retry discover_and_offer; booking remains CONFIRMED/unassigned for rediscovery.
- Driver/vehicle no longer matchable at claim time:
  - Symptom: DispatchClaimError with driver_unavailable or vehicle_unavailable.
  - Resolution: Re-run matching; ensure driver is online, authorized, and holds current vehicle assignment.
- Terminal outcome detection:
  - all_rejected: Declined distinct drivers >= pool size; close immediately.
  - no_supply: Window expired with zero offers; mark terminal without cancellation changes.
- Scheduled rides not entering matching:
  - Symptom: scheduled_not_due reason returned.
  - Resolution: Ensure pickup_time is set and within lead window.

Operational tips:
- Inspect durable offer ledger entries for admin visibility.
- Use check_matching_outcome to determine terminal states safely.
- Validate driver freshness and location validity before scoring.

**Section sources**
- [matching_service.py:396-470](file://app/transport/services/matching_service.py#L396-L470)
- [offer_service.py:246-320](file://app/transport/services/offer_service.py#L246-L320)
- [assignment_service.py:110-289](file://app/transport/services/assignment_service.py#L110-L289)

## Conclusion
The driver matching system provides a robust, scalable pipeline for discovering eligible drivers, creating transient offers, and performing authoritative assignments. It balances performance through efficient candidate discovery and Redis-backed offers while ensuring correctness via transactional claims and strict guards. Clients should implement polling for offers, handle concurrency errors gracefully, and tune configuration parameters for their operational needs.

[No sources needed since this section summarizes without analyzing specific files]