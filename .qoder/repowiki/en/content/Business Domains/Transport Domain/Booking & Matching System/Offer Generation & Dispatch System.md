# Offer Generation & Dispatch System

<cite>
**Referenced Files in This Document**
- [offer_service.py](file://app/transport/services/offer_service.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [ride_request_dispatch_service.py](file://app/transport/services/ride_request_dispatch_service.py)
- [notification_service.py](file://app/transport/services/notification_service.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [test_transport_concurrent_claim.py](file://tests/test_transport_concurrent_claim.py)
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
10. [Appendices](#appendices)

## Introduction
The Offer Generation and Dispatch System advertises ride opportunities to top-ranked drivers, persists transient offers in Redis, notifies drivers through the durable inbox system, and converts accepted offers into authoritative bookings via the assignment system. It is designed so that Redis or notification failures degrade safely: a lost offer never corrupts or stalls canonical booking state, and a broken notification path never rolls back dispatch work.

Key guarantees:
- Offers are transient and non-authoritative; ownership transfers only through the assignment claim.
- One offer per driver per booking prevents cross-driver collisions.
- Acceptance is atomic using a Lua script.
- A freshness gate prevents duplicate notifications for repeated matching attempts.
- Expiry is enforced by Redis TTL plus recovery routines.
- Decline and acceptance update durable attempt records and can trigger terminal matching outcomes.

## Project Structure
The offer flow spans four primary services and one API route:
- Matching service discovers ranked drivers and creates transient offers.
- Offer service stores and validates transient offers in Redis.
- Request-first dispatch service persists durable offer attempts and converts them into bookings.
- Notification service delivers best-effort driver alerts to the inbox.
- Driver routes expose accept/decline endpoints backed by request-first dispatch.

```mermaid
graph TB
Matching["MatchingService<br/>discover_and_offer"] --> OfferStore["OfferService<br/>Redis transient offers"]
Matching --> Notify["NotificationService<br/>best-effort inbox alert"]
RequestDispatch["RideRequestDispatchService<br/>durable attempts + conversion"] --> OfferStore
RequestDispatch --> Notify
DriverAPI["Driver Routes<br/>accept / decline"] --> RequestDispatch
RequestDispatch --> Assignment["AssignmentService.claim<br/>authoritative booking"]
```

**Diagram sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [notification_service.py:150-221](file://app/transport/services/notification_service.py#L150-L221)
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)

**Section sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [notification_service.py:150-221](file://app/transport/services/notification_service.py#L150-L221)
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)

## Core Components
- Transient offer store: per-driver Redis hashes with TTL, driver sets, and booking index.
- Matching and discovery: ranked candidate pool, freshness gate, and best-effort notification.
- Durable request-first dispatch: SearchCycle and OfferAttempt rows with deadlines and terminal reasons.
- Atomic acceptance: Lua CAS transitions from offered to accepted and removes stale indices.
- Best-effort notification: durable inbox delivery without blocking business operations.
- Cleanup and sweep: Redis key pruning and Celery continuation-based scanning.

**Section sources**
- [offer_service.py:1-22](file://app/transport/services/offer_service.py#L1-L22)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [offer_service.py:786-840](file://app/transport/services/offer_service.py#L786-L840)
- [offer_service.py:893-929](file://app/transport/services/offer_service.py#L893-L929)
- [offer_service.py:933-1104](file://app/transport/services/offer_service.py#L933-L1104)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:508-526](file://app/transport/services/ride_request_dispatch_service.py#L508-L526)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)
- [notification_service.py:150-221](file://app/transport/services/notification_service.py#L150-L221)

## Architecture Overview
The system has two complementary flows:
- Redis-backed transient offers for immediate driver visibility and fast acceptance gating.
- Durable request-first offers for auditability, retryability, and safe conversion into bookings.

```mermaid
sequenceDiagram
participant Rider as "Rider"
participant Matching as "MatchingService"
participant Redis as "OfferService (Redis)"
participant Inbox as "NotificationService"
participant Driver as "Driver App"
participant Request as "RideRequestDispatchService"
participant Assign as "AssignmentService"
Rider->>Matching : discover_and_offer(booking_id)
Matching->>Matching : rank candidates
Matching->>Redis : create_offer(booking_ref, driver_id, vehicle_id)
Matching->>Inbox : send_driver_notification(new_booking)
Note over Inbox : Best-effort; failure does not undo Redis write
Driver->>Request : start_search(request_public_id)
Request->>Request : insert OfferAttempt (offered)
Request->>Inbox : notify next attempt if advanced
Driver->>Request : accept_offer(request_public_id, driver_id, vehicle_id)
Request->>Assign : claim(booking_reference, driver_id, vehicle_id)
Assign-->>Request : authoritative booking committed
Request-->>Driver : converted status
```

**Diagram sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)
- [notification_service.py:150-221](file://app/transport/services/notification_service.py#L150-L221)

## Detailed Component Analysis

### Offer Service: Transient Store and Lifecycle
Responsibilities:
- Create per-driver offers with TTL and index membership.
- Read current live offers and enrich them for display.
- Atomically accept an offer using a Lua script.
- Decline an offer and record the outcome in a durable ledger.
- Clean up transient keys and sweep stale references.

Key data structures:
- Per-driver offer hash: `transport:offer:{booking_ref}:{driver_id}`
- Driver set: `transport:driver:{driver_id}:offers`
- Booking index: `transport:offer:index:booking:{booking_ref}`

Acceptance contract:
- Only transitions from `offered` to `accepted` when the intended driver owns the offer.
- On success, removes the driver reference from both the driver set and booking index.

Expiry and cleanup:
- TTL enforces primary expiry.
- Sweep prunes stale driver-set entries and orphaned booking indexes.

```mermaid
flowchart TD
Start(["Create Offer"]) --> WriteHash["Write per-driver offer hash<br/>status=offered, expires_at"]
WriteHash --> SetTTL["Set Redis TTL"]
SetTTL --> AddSets["Add booking ref to driver SET<br/>Add driver id to booking INDEX"]
AddSets --> Ledger["Record durable offer attempt (best-effort)"]
Ledger --> End(["Offer created"])
AcceptStart(["Accept Offer"]) --> LuaCAS["Lua CAS: check status==offered AND owner==driver"]
LuaCAS --> Accepted{"Accepted?"}
Accepted --> |Yes| RemoveRefs["Remove driver SET entry<br/>Remove booking INDEX entry"]
RemoveRefs --> ReturnOK["Return accepted=True"]
Accepted --> |No| CheckStatus["Read status or booking-wide offer"]
CheckStatus --> Expired{"Expired or missing?"}
Expired --> |Yes| RaiseExpired["Raise offer_expired"]
Expired --> |No| RaiseConflict["Raise offer_conflict"]
```

**Diagram sources**
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [offer_service.py:786-840](file://app/transport/services/offer_service.py#L786-L840)
- [offer_service.py:893-929](file://app/transport/services/offer_service.py#L893-L929)
- [offer_service.py:933-1104](file://app/transport/services/offer_service.py#L933-L1104)

**Section sources**
- [offer_service.py:1-22](file://app/transport/services/offer_service.py#L1-L22)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [offer_service.py:786-840](file://app/transport/services/offer_service.py#L786-L840)
- [offer_service.py:893-929](file://app/transport/services/offer_service.py#L893-L929)
- [offer_service.py:933-1104](file://app/transport/services/offer_service.py#L933-L1104)

### Matching Service: Discovery, Ranking, and Freshness Gate
Responsibilities:
- Discover available drivers and rank them for a booking.
- Create transient offers for top-ranked candidates.
- Enforce freshness: notify only when no live offer exists for the driver.
- Handle Redis unavailability gracefully and leave the booking rediscoverable.

Freshness logic:
- Before creating an offer, read the existing offer for the driver.
- If already accepted, skip to avoid resetting CAS state.
- If none existed, mark as fresh and send a single notification.

```mermaid
flowchart TD
Entry(["discover_and_offer"]) --> Rank["Rank candidates"]
Rank --> Loop{"For each candidate"}
Loop --> CheckExisting["Check existing offer for driver"]
CheckExisting --> Existing{"Already accepted?"}
Existing --> |Yes| Skip["Skip candidate"]
Existing --> |No| Create["create_offer(booking_ref, driver_id, vehicle_id)"]
Create --> Fresh{"Was there an existing offer?"}
Fresh --> |Yes| Next["Continue loop"]
Fresh --> |No| Notify["Best-effort new_booking notification"]
Notify --> Next
Next --> Loop
Loop --> Done(["Return offers_created, driver_ids"])
```

**Diagram sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [matching_service.py:743-779](file://app/transport/services/matching_service.py#L743-L779)

**Section sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [matching_service.py:743-779](file://app/transport/services/matching_service.py#L743-L779)

### Ride Request Dispatch Service: Durable Attempts and Conversion
Responsibilities:
- Persist durable offer attempts with deadlines and terminal reasons.
- Advance to the next candidate on decline or timeout.
- Convert an accepted offer into a Booking atomically with eligibility checks.
- Provide list and recovery utilities for expired or stalled searches.

State transitions:
- offered -> accepting (on accept)
- offered -> declined (on decline)
- offered -> timed_out (on deadline)
- Cycle statuses: searching -> converting -> completed/expired/cancelled

Conversion safeguards:
- Request must be searching and not yet converted.
- Active attempt must match driver and vehicle.
- Vehicle must still be actively associated with the driver.
- Wallet invoice validation when present.

```mermaid
stateDiagram-v2
[*] --> Searching
Searching --> Offering : "start_search inserts OfferAttempt"
Offering --> Accepting : "accept_offer marks attempt"
Accepting --> Converted : "Booking committed"
Offering --> Declined : "decline_offer advances cycle"
Offering --> TimedOut : "deadline reached"
Declined --> Offering : "advance to next candidate"
TimedOut --> Offering : "advance to next candidate"
Searching --> Expired : "no supply or all rejected"
Converted --> [*]
```

**Diagram sources**
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:508-526](file://app/transport/services/ride_request_dispatch_service.py#L508-L526)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)

**Section sources**
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:508-526](file://app/transport/services/ride_request_dispatch_service.py#L508-L526)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)

### Notification Service: Best-Effort Driver Alerts
Responsibilities:
- Format driver offer pings with public booking reference and locations.
- Deliver durable inbox records via the unified notification path.
- Fail safely: exceptions are logged and do not block dispatch or acceptance.

Contract details:
- New booking ping includes booking_reference, pickup_location, dropoff_location.
- Link targets the driver workspace.
- Internal booking IDs are not sent on this path; only public references.

**Section sources**
- [notification_service.py:150-221](file://app/transport/services/notification_service.py#L150-L221)
- [notification_service.py:327-428](file://app/transport/services/notification_service.py#L327-L428)

### Driver API: Accept and Decline Integration
Responsibilities:
- Validate that the driver has an active offer for the ride.
- Delegate acceptance to request-first dispatch, which then calls assignment claim.
- Return structured errors when no active offer exists.

Flow highlights:
- Query active offer by booking reference and driver.
- If none, return error code indicating offer_unavailable.
- Otherwise, call accept_offer and propagate result.

**Section sources**
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)

## Dependency Analysis
Coupling and integration points:
- MatchingService depends on OfferService for transient storage and NotificationService for alerts.
- RideRequestDispatchService depends on MatchingService for ranking and NotificationService for alerts.
- OfferService uses Redis client and writes to a durable offer ledger in the Booking metadata.
- Driver routes depend on RideRequestDispatchService for acceptance.

External dependencies:
- Redis for transient offers and atomic acceptance.
- Database for durable attempts, cycles, and booking conversion.
- Notification subsystem for durable inbox persistence.

Potential circular imports are avoided by lazy imports inside methods.

```mermaid
graph LR
Matching["MatchingService"] --> Offer["OfferService"]
Matching --> Notify["NotificationService"]
Request["RideRequestDispatchService"] --> Matching
Request --> Notify
DriverAPI["Driver Routes"] --> Request
Offer --> Redis["Redis Client"]
Offer --> DB["Booking Metadata Ledger"]
Request --> Assign["AssignmentService"]
```

**Diagram sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)

**Section sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)

## Performance Considerations
- Redis TTL provides O(1) expiry; sweep uses SCAN to avoid blocking KEYS.
- Lua scripts ensure atomic acceptance without round-trips.
- Matching window and pool size limit candidate volume and reduce churn.
- Enrichment reads authoritative Booking rows once per offer presentation.
- Notification delivery is best-effort and isolated from critical paths.

Recommendations:
- Keep TRANSPORT_OFFER_TTL_SECONDS aligned with driver UI polling cadence.
- Tune TRANSPORT_DISPATCH_MAX_CANDIDATES based on supply density.
- Monitor Redis latency and sweep task duration.
- Track matching window expiry rates and all_rejected vs no_supply ratios.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable during offer creation:
  - Matching logs a warning and leaves the booking rediscoverable.
  - Retry beats will re-dispatch later.
- Offer expired or conflict on accept:
  - Accept returns specific error kinds: offer_expired or offer_conflict.
  - Ensure driver polls for the latest offer and does not reuse stale refs.
- Duplicate notifications:
  - Freshness gate ensures notifications only fire when no live offer existed.
  - Recovery beats do not resend unless a new attempt is created.
- Stale Redis keys:
  - Sweep prunes driver SET and booking INDEX entries lazily.
  - Use sweep_expired_page with cursors for bounded scans.

Validation examples:
- Concurrent claim tests assert offer_conflict on double accept and offer_expired on expired claims.

**Section sources**
- [matching_service.py:353-363](file://app/transport/services/matching_service.py#L353-L363)
- [offer_service.py:786-840](file://app/transport/services/offer_service.py#L786-L840)
- [offer_service.py:933-1104](file://app/transport/services/offer_service.py#L933-L1104)
- [test_transport_concurrent_claim.py:730-757](file://tests/test_transport_concurrent_claim.py#L730-L757)

## Conclusion
The Offer Generation and Dispatch System combines transient Redis-backed offers with durable request-first attempts to provide a robust, scalable, and safe driver matching experience. Atomic acceptance, freshness gating, best-effort notifications, and comprehensive cleanup ensure high availability and resilience under partial failures. The design keeps Redis and notification failures from impacting canonical booking state while preserving auditability and recoverability.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Offer Payload Structures
Transient offer fields stored in Redis:
- booking_reference: string
- driver_id: integer
- vehicle_id: integer
- status: "offered" | "accepted"
- expires_at: Unix timestamp

Enriched offer fields presented to drivers:
- booking_reference
- status
- expires_at
- ttl_remaining
- pickup {text, latitude, longitude}
- destination {text, latitude, longitude}
- fare_estimate {amount, currency}
- ride_class
- service_type
- passenger_count
- passenger {first_name}
- distance_km
- distance_basis
- estimated_duration_minutes
- route_duration_s
- route_provider
- route_identity
- vehicle {license_plate, make, model, vehicle_class}

Durable attempt fields:
- cycle_id
- driver_id
- vehicle_id
- attempt_number
- status: "offered" | "accepting" | "declined" | "timed_out"
- offered_at
- response_deadline
- responded_at
- outcome_detail

**Section sources**
- [offer_service.py:192-243](file://app/transport/services/offer_service.py#L192-L243)
- [offer_service.py:440-621](file://app/transport/services/offer_service.py#L440-L621)
- [ride_request_dispatch_service.py:133-153](file://app/transport/services/ride_request_dispatch_service.py#L133-L153)
- [ride_request_dispatch_service.py:272-330](file://app/transport/services/ride_request_dispatch_service.py#L272-L330)

### API Interactions
- Discover and offer:
  - Input: booking_id, optional max_candidates
  - Output: success flag, offers_created, driver_ids, ranked_count
- Start search:
  - Input: request_public_id
  - Output: status, request_reference, deadline
- List driver offers:
  - Input: driver_id
  - Output: array of enriched offers with expires_at and ttl_remaining
- Decline offer:
  - Input: request_public_id, driver_id
  - Output: boolean success
- Accept offer:
  - Input: request_public_id, driver_id, vehicle_id
  - Output: conversion status or error codes such as offer_expired, offer_unavailable

**Section sources**
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [ride_request_dispatch_service.py:189-270](file://app/transport/services/ride_request_dispatch_service.py#L189-L270)
- [ride_request_dispatch_service.py:272-330](file://app/transport/services/ride_request_dispatch_service.py#L272-L330)
- [ride_request_dispatch_service.py:508-526](file://app/transport/services/ride_request_dispatch_service.py#L508-L526)
- [ride_request_dispatch_service.py:641-800](file://app/transport/services/ride_request_dispatch_service.py#L641-L800)
- [driver_routes.py:818-847](file://app/transport/api/driver_routes.py#L818-L847)