# Matching Algorithms & Driver Selection

<cite>
**Referenced Files in This Document**
- [matching_service.py](file://app/transport/services/matching_service.py)
- [availability_service.py](file://app/transport/services/availability_service.py)
- [ride_request_dispatch_service.py](file://app/transport/services/ride_request_dispatch_service.py)
- [service_areas.py](file://app/geo/service_areas.py)
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [extensions.py](file://app/extensions.py)
- [caching.py](file://app/utils/caching.py)
- [singleflight.py](file://app/utils/singleflight.py)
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
This document explains the intelligent matching system that connects passengers with drivers. It covers candidate discovery, driver ranking, geofencing integration, matching windows and pool limits, scheduled ride dispatch timing, no-match detection, fallback and retry logic, and performance optimizations including caching and real-time updates. The goal is to make the matching pipeline clear for both technical and non-technical readers while remaining grounded in the actual implementation.

## Project Structure
The matching system spans several services:
- Candidate discovery reads canonical availability from a single source.
- Ranking filters and scores candidates using distance, vehicle class, ratings, acceptance rate, and service eligibility.
- Geofencing validates pickup/dropoff areas and driver proximity to supported zones.
- Dispatch orchestrates offers, timeouts, retries, and recovery.
- Tracking provides fresh location data used by discovery and ranking.

```mermaid
graph TB
subgraph "Transport Matching"
MS["MatchingService"]
AS["AvailabilityService"]
RS["RideRequestDispatchService"]
TS["TrackingService"]
end
subgraph "Geography"
SA["Service Areas (geofencing)"]
end
subgraph "Infrastructure"
EXT["Extensions (cache/redis)"]
CF["Caching Utilities"]
SF["Singleflight"]
end
MS --> AS
MS --> SA
MS --> TS
RS --> MS
RS --> SA
TS --> EXT
AS --> EXT
MS --> EXT
CF --> EXT
SF --> EXT
```

**Diagram sources**
- [matching_service.py:115-142](file://app/transport/services/matching_service.py#L115-L142)
- [availability_service.py:182-422](file://app/transport/services/availability_service.py#L182-L422)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [service_areas.py:423-494](file://app/geo/service_areas.py#L423-L494)
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [extensions.py:65-84](file://app/extensions.py#L65-L84)
- [caching.py:189-233](file://app/utils/caching.py#L189-L233)
- [singleflight.py:20-34](file://app/utils/singleflight.py#L20-L34)

**Section sources**
- [matching_service.py:1-793](file://app/transport/services/matching_service.py#L1-L793)
- [availability_service.py:1-536](file://app/transport/services/availability_service.py#L1-L536)
- [ride_request_dispatch_service.py:1-915](file://app/transport/services/ride_request_dispatch_service.py#L1-L915)
- [service_areas.py:294-599](file://app/geo/service_areas.py#L294-L599)
- [tracking_service.py:1-534](file://app/transport/services/tracking_service.py#L1-L534)
- [extensions.py:44-84](file://app/extensions.py#L44-L84)
- [caching.py:189-233](file://app/utils/caching.py#L189-L233)
- [singleflight.py:1-34](file://app/utils/singleflight.py#L1-L34)

## Core Components
- MatchingService: Central orchestration for discovery, ranking, offer creation, window management, and terminal no-match detection.
- AvailabilityService: Canonical read-only query for currently available driver/vehicle pairs based on status, freshness, capacity, and commercial authority.
- RideRequestDispatchService: Durable request-first dispatch loop that creates offers, enforces deadlines, advances through ranked candidates, and recovers expired or stuck searches.
- Service Areas (geofencing): Validates pickup/dropoff locations and driver-to-pickup area support; returns human-readable reasons for unsupported areas.
- TrackingService: Real-time location persistence, Redis-backed TTL, and durable history for freshness checks during matching.

Key configuration constants:
- Matching window: 180 seconds per attempt.
- Pool size: 5 drivers per cycle.
- Offer timeout: 25 seconds per offer response deadline.
- Scheduled lead time: configurable, default 30 minutes before pickup.

**Section sources**
- [matching_service.py:41-54](file://app/transport/services/matching_service.py#L41-L54)
- [ride_request_dispatch_service.py:24-25](file://app/transport/services/ride_request_dispatch_service.py#L24-L25)
- [tracking_service.py:51-52](file://app/transport/services/tracking_service.py#L51-L52)

## Architecture Overview
The matching pipeline proceeds as follows:
1. Discovery: AvailabilityService returns eligible driver/vehicle pairs filtered by service type, passenger capacity, vehicle class, and operational zone.
2. Ranking: MatchingService filters further by geofencing and eligibility, computes match scores, and sorts candidates.
3. Offer: RideRequestDispatchService persists an immutable snapshot of up to five ranked candidates, issues the first offer, and sets a 25-second response deadline.
4. Timeout/Retry: If declined or timed out, the next candidate is offered; if all are exhausted or none exist, the cycle closes with a terminal reason.
5. No-Match Detection: MatchingService.check_matching_outcome determines whether to mark no_supply or all_rejected when the window expires or pool is exhausted.
6. Scheduled Dispatch: For scheduled rides, MatchingService gates entry into matching until within the configured lead window before pickup.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant Dispatch as "RideRequestDispatchService"
participant Match as "MatchingService"
participant Avail as "AvailabilityService"
participant Geo as "Service Areas"
participant Track as "TrackingService"
Rider->>Dispatch : start_search(request_id)
Dispatch->>Match : _ranked_candidates(proxy)
Match->>Avail : available_candidates(service_type, passenger_count, vehicle_class, zone)
Avail-->>Match : candidate list
Match->>Geo : assess_driver_for_pickup_area(...)
Geo-->>Match : supported?
Match->>Track : use LOCATION_TTL_SECONDS freshness
Track-->>Match : fresh locations
Match-->>Dispatch : ranked pool (<=5)
Dispatch->>Dispatch : persist first offer + 25s deadline
Dispatch-->>Rider : offered + deadline
Note over Dispatch,Rider : On decline/timeout, advance to next candidate
Dispatch->>Match : check_matching_outcome()
Match-->>Dispatch : terminal or continue
```

**Diagram sources**
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [matching_service.py:115-142](file://app/transport/services/matching_service.py#L115-L142)
- [availability_service.py:182-422](file://app/transport/services/availability_service.py#L182-L422)
- [service_areas.py:423-494](file://app/geo/service_areas.py#L423-L494)
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)

## Detailed Component Analysis

### Candidate Discovery
- AvailabilityService builds a canonical, read-only candidate set:
  - Active, non-deleted vehicles linked to exactly one active DriverVehicleHistory row.
  - Drivers online, available, approved, with fresh location observations within the TTL.
  - Neither driver nor vehicle engaged elsewhere.
  - Commercial authority validated: driver-owned, user-owned, organization capability with membership, or marketplace contract.
  - Filters by service type, passenger capacity, vehicle class, and operational zone.
- MatchingService._ranked_candidates wraps this discovery and passes it to the ranker.

Complexity considerations:
- Single large SQL statement with existence subqueries and joins; O(N) scan over eligible rows after DB filtering.
- Candidate construction is linear in returned rows.

Optimization opportunities:
- Ensure indexes on assignment tables, compliance status, and location_updated_at.
- Use singleflight for expensive COUNT queries if exposed via public APIs.

**Section sources**
- [availability_service.py:182-422](file://app/transport/services/availability_service.py#L182-L422)
- [matching_service.py:115-142](file://app/transport/services/matching_service.py#L115-L142)

### Driver Ranking Algorithm
MatchingService._rank_drivers_for_booking applies strict eligibility and scoring:
- Eligibility gates:
  - Fresh canonical location required.
  - Geofencing enabled: driver must be in a supported area relative to pickup.
  - Exact assigned vehicle class must match requested class (if specified).
  - Driver must opt into the service type.
  - Vehicle and driver passenger capacities must accommodate party size.
- Scoring components:
  - Proximity bands: <5 km (+30), <10 km (+20), <15 km (+10).
  - Exact vehicle class match bonus (+25).
  - Driver rating scaled (+4 per rating point).
  - Acceptance rate scaled (+15 at 100%).
  - Service-type eligibility bonus (+10).
- Minimum score threshold: 40.
- Estimated arrival time heuristic: distance_km * 2 + 5 minutes.

```mermaid
flowchart TD
Start(["Ranking Entry"]) --> FreshLoc["Validate fresh canonical location"]
FreshLoc --> |Invalid| Skip["Skip driver"]
FreshLoc --> |Valid| GeoCheck{"Geofencing enabled?"}
GeoCheck --> |Yes| AreaCheck["assess_driver_for_pickup_area"]
AreaCheck --> |Not supported| Skip
AreaCheck --> |Supported| ClassGate["Exact vehicle class match?"]
GeoCheck --> |No| ClassGate
ClassGate --> |No| Skip
ClassGate --> |Yes| ServiceGate["Driver opted into service type?"]
ServiceGate --> |No| Skip
ServiceGate --> |Yes| CapacityGate["Passenger capacity OK?"]
CapacityGate --> |No| Skip
CapacityGate --> |Yes| Score["Compute score:<br/>proximity + class + rating + acceptance + service"]
Score --> Threshold{"Score >= 40?"}
Threshold --> |No| Skip
Threshold --> |Yes| Add["Add to ranked list with ETA"]
Add --> Sort["Sort by score descending"]
Sort --> End(["Ranked Candidates"])
Skip --> End
```

**Diagram sources**
- [matching_service.py:485-635](file://app/transport/services/matching_service.py#L485-L635)
- [service_areas.py:423-494](file://app/geo/service_areas.py#L423-L494)

**Section sources**
- [matching_service.py:485-635](file://app/transport/services/matching_service.py#L485-L635)

### Geofencing Integration
- assess_driver_for_pickup_area compares driver and pickup coordinates against active service areas.
- If geofencing is disabled, drivers are considered supported.
- When enabled, only drivers whose area intersects the pickup’s area are allowed.
- assess_service_area_trip validates pickup and dropoff share an active area or allow cross-area routing if configured.

Error messaging:
- Human-friendly messages explain unsupported places or cross-area restrictions.

**Section sources**
- [service_areas.py:294-494](file://app/geo/service_areas.py#L294-L494)

### Matching Window, Pool Size, and Offer Timeout
- Matching window: 180 seconds per matching attempt.
- Pool size: 5 drivers per cycle.
- Offer timeout: 25 seconds per offer response deadline.
- These values can be overridden via configuration keys where applicable.

Behavior:
- First call snapshots the ranked pool; later retries/recoveries advance through the snapshot rather than re-ranking immediately.
- Declined or timed-out offers trigger advancement to the next candidate.
- If pool is exhausted or empty, the cycle closes with a terminal reason.

**Section sources**
- [matching_service.py:41-54](file://app/transport/services/matching_service.py#L41-L54)
- [ride_request_dispatch_service.py:24-25](file://app/transport/services/ride_request_dispatch_service.py#L24-L25)
- [ride_request_dispatch_service.py:225-270](file://app/transport/services/ride_request_dispatch_service.py#L225-L270)

### Scheduled Ride Dispatch Logic
- Scheduled rides enter matching only within a lead window before pickup.
- Default lead time: 30 minutes; configurable via TRANSPORT_SCHEDULED_DISPATCH_LEAD_MINUTES.
- If pickup_time is unset or not due, matching is blocked with a specific reason.

Flow:
- Gate function returns None when scheduling allows entry, otherwise a reason string.
- discover_and_offer and check_matching_outcome respect this gate.

**Section sources**
- [matching_service.py:51-64](file://app/transport/services/matching_service.py#L51-L64)
- [matching_service.py:74-95](file://app/transport/services/matching_service.py#L74-L95)
- [matching_service.py:301-307](file://app/transport/services/matching_service.py#L301-L307)

### No-Match Detection System
Two terminal reasons:
- no_supply: zero offers ever created and window expired.
- all_rejected: pool exhausted (declined distinct drivers >= pool size) or window expired with any offered attempts.

Idempotent detection:
- check_matching_outcome safely replays without rewriting NO_MATCH rows.
- Fast path for all_rejected when live offer is absent and pool-size bar reached.
- Window expiry path distinguishes between no offers vs. offered attempts.

**Section sources**
- [matching_service.py:31-35](file://app/transport/services/matching_service.py#L31-L35)
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)

### Fallback Mechanisms, Retry Logic, and Recovery
- Offer lifecycle:
  - start_search creates the first durable offer with a 25-second deadline.
  - decline_offer or timeout advances to the next candidate.
  - If no candidate remains, cycle closes with all_rejected or no_supply.
- Recovery:
  - recover_expired scans stale offers and closed cycles, advancing or closing them under request locks.
  - Requests with no first offer are retried via start_search.
- Safety:
  - Integrity errors during offer insertion fall back to reading existing active attempts.
  - Notification failures degrade gracefully; the durable attempt remains authoritative.

```mermaid
stateDiagram-v2
[*] --> Searching
Searching --> Offered : "first offer created"
Offered --> Accepted : "driver accepts"
Offered --> TimedOut : "deadline elapsed"
Offered --> Declined : "driver declines"
TimedOut --> OfferingNext : "advance to next candidate"
Declined --> OfferingNext
OfferingNext --> Offered : "next offer"
OfferingNext --> Expired : "no candidates left"
Expired --> Closed : "terminal reason set"
Accepted --> [*]
Closed --> [*]
```

**Diagram sources**
- [ride_request_dispatch_service.py:156-186](file://app/transport/services/ride_request_dispatch_service.py#L156-L186)
- [ride_request_dispatch_service.py:251-270](file://app/transport/services/ride_request_dispatch_service.py#L251-L270)
- [ride_request_dispatch_service.py:332-379](file://app/transport/services/ride_request_dispatch_service.py#L332-L379)
- [ride_request_dispatch_service.py:529-639](file://app/transport/services/ride_request_dispatch_service.py#L529-L639)

**Section sources**
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:332-379](file://app/transport/services/ride_request_dispatch_service.py#L332-L379)
- [ride_request_dispatch_service.py:529-639](file://app/transport/services/ride_request_dispatch_service.py#L529-L639)

### Real-Time Updates and Location Freshness
- TrackingService writes canonical locations to Redis with a 300-second TTL and persists to the database.
- Matching uses LOCATION_TTL_SECONDS to exclude stale locations.
- Redis failure degrades to database fallback; realtime publication is best-effort.

**Section sources**
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [matching_service.py:489-491](file://app/transport/services/matching_service.py#L489-L491)

## Dependency Analysis
- MatchingService depends on:
  - AvailabilityService for candidate discovery.
  - Service Areas for geofencing validation.
  - TrackingService for location freshness.
  - OfferService and AssignmentService for offer lifecycle and claim (external to this document but referenced).
- RideRequestDispatchService depends on:
  - MatchingService for ranking and window/pool constants.
  - Database models for SearchCycle and OfferAttempt durability.
- Infrastructure dependencies:
  - Extensions provide cache and Redis client.
  - Caching utilities and singleflight protect hot paths.

```mermaid
graph LR
MS["MatchingService"] --> AS["AvailabilityService"]
MS --> SA["Service Areas"]
MS --> TS["TrackingService"]
RS["RideRequestDispatchService"] --> MS
TS --> EXT["Redis/Cache"]
AS --> EXT
MS --> EXT
CF["Caching Utils"] --> EXT
SF["Singleflight"] --> EXT
```

**Diagram sources**
- [matching_service.py:115-142](file://app/transport/services/matching_service.py#L115-L142)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [extensions.py:65-84](file://app/extensions.py#L65-L84)
- [caching.py:189-233](file://app/utils/caching.py#L189-L233)
- [singleflight.py:20-34](file://app/utils/singleflight.py#L20-L34)

**Section sources**
- [matching_service.py:1-793](file://app/transport/services/matching_service.py#L1-L793)
- [ride_request_dispatch_service.py:1-915](file://app/transport/services/ride_request_dispatch_service.py#L1-L915)
- [tracking_service.py:1-534](file://app/transport/services/tracking_service.py#L1-L534)
- [extensions.py:44-84](file://app/extensions.py#L44-L84)
- [caching.py:189-233](file://app/utils/caching.py#L189-L233)
- [singleflight.py:1-34](file://app/utils/singleflight.py#L1-L34)

## Performance Considerations
- Candidate discovery is a single canonical query; ensure appropriate indexes on:
  - DriverProfile (compliance_status, is_online, is_available, location_updated_at).
  - DriverVehicleHistory (ended_at, is_deleted).
  - Vehicle (status, is_available, is_reserved, passenger_capacity).
- Ranking is O(N) over discovered candidates; keep N bounded by DB filters and pool size.
- Geofencing checks are per-driver; consider pre-filtering by operational zones where possible.
- Redis-backed location TTL reduces DB pressure; ensure TTL aligns across TrackingService and MatchingService.
- Caching and singleflight:
  - Use singleflight_json for expensive read paths to avoid stampedes.
  - Cache invalidation patterns should target transport-related keys.
- Monitoring:
  - Endpoint monitoring and metrics recording help track driver_matched and location_updated events.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- No suitable drivers found:
  - Verify service type, vehicle class, and passenger capacity constraints.
  - Check geofencing configuration and active areas.
  - Confirm driver location freshness and online/available/approved status.
- All offers declined or timed out:
  - Review offer deadlines and driver responsiveness.
  - Inspect recovery logs for expired offers and advanced attempts.
- Scheduled rides not entering matching:
  - Ensure pickup_time is set and within the lead window.
  - Validate TRANSPORT_SCHEDULED_DISPATCH_LEAD_MINUTES configuration.
- Redis unavailability:
  - Location updates still persist to the database; matching falls back to DB timestamps.
  - Notifications degrade gracefully; offers remain durable.

Operational checks:
- Use check_matching_outcome to determine terminal reasons without side effects.
- Use recover_expired to process stale offers and closed cycles.
- Monitor metrics for driver_matched and location_updated.

**Section sources**
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)
- [ride_request_dispatch_service.py:529-639](file://app/transport/services/ride_request_dispatch_service.py#L529-L639)
- [tracking_service.py:111-121](file://app/transport/services/tracking_service.py#L111-L121)

## Conclusion
The matching system combines robust candidate discovery, strict eligibility, multi-criteria ranking, and durable offer lifecycle management. Geofencing ensures geographic validity, while matching windows, pool sizes, and offer timeouts enforce predictable behavior. Scheduled dispatch respects lead times, and no-match detection provides clear terminal states. Recovery and retry mechanisms maintain resilience, and caching plus real-time tracking optimize performance and responsiveness.

[No sources needed since this section summarizes without analyzing specific files]