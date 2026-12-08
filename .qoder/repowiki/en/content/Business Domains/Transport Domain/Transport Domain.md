# Transport Domain

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [routes.py](file://app/transport/routes.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [fare_service.py](file://app/transport/services/fare_service.py)
- [assignment_service.py](file://app/transport/services/assignment_service.py)
- [booking_service.py](file://app/transport/services/booking_service.py)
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
This document explains the Transport domain with a focus on driver and vehicle management, booking lifecycle, matching algorithms, real-time tracking, fare calculation, payment integration, and analytics. It maps the data models, services, and API endpoints that implement these capabilities and shows how they integrate with the Wallet system and the Events domain for event transportation coordination.

## Project Structure
The Transport domain is organized into:
- Data models defining drivers, vehicles, bookings, ride requests, search cycles, offer attempts, passengers, and related entities.
- Services implementing matching, assignment, tracking, fare calculation, payments, and operational workflows.
- REST API routes exposing booking operations, driver management, vehicle management, analytics, and status endpoints.
- Integration points to Geo (location), Wallet (payments), and Events (event transportation).

```mermaid
graph TB
subgraph "Transport Models"
M1["DriverProfile"]
M2["Vehicle"]
M3["Booking"]
M4["RideRequest / SearchCycle / OfferAttempt"]
M5["TransportPassenger"]
end
subgraph "Transport Services"
S1["MatchingService"]
S2["AssignmentService"]
S3["TrackingService"]
S4["FareService"]
S5["BookingService"]
end
subgraph "API Routes"
R1["BookingRoutes"]
R2["DriverRoutes"]
R3["Public Routes"]
end
subgraph "External Domains"
E1["Geo Realtime"]
E2["Wallet"]
E3["Events"]
end
R1 --> S5
R1 --> S2
R1 --> S4
R2 --> S3
R3 --> S1
S1 --> S2
S2 --> S5
S3 --> E1
S5 --> E2
M3 --> E3
```

**Diagram sources**
- [models.py:187-344](file://app/transport/models.py#L187-L344)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:910-1189](file://app/transport/models.py#L910-L1189)
- [models.py:1338-1519](file://app/transport/models.py#L1338-L1519)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)

**Section sources**
- [models.py:187-344](file://app/transport/models.py#L187-L344)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:910-1189](file://app/transport/models.py#L910-L1189)
- [models.py:1338-1519](file://app/transport/models.py#L1338-L1519)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)

## Core Components
- DriverProfile: identity, verification tier, compliance status, performance metrics, availability, location snapshot, and relationships to owned vehicles and driving history.
- Vehicle: specifications, capacity, insurance, maintenance, current location, and ownership by driver or organization.
- Booking: trip details, pricing, payment status, assignment, event linkage, and lifecycle state machine.
- RideRequest/SearchCycle/OfferAttempt: durable pre-booking request, matching window, and per-driver transient offers.
- TransportPassenger: participant linked to a booking, optionally accountless until claim/link.

Key responsibilities:
- MatchingService discovers candidates, ranks them, creates transient offers, and detects terminal no-match outcomes.
- AssignmentService claims assignments atomically and enforces lifecycle transitions.
- TrackingService persists canonical locations, publishes realtime events, and computes ETA/polyline helpers.
- FareService provides canonical estimate and final fare math with versioned tables.
- BookingService owns status transitions and conversion from RideRequest to Booking.

**Section sources**
- [models.py:187-344](file://app/transport/models.py#L187-L344)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:910-1189](file://app/transport/models.py#L910-L1189)
- [models.py:1338-1519](file://app/transport/models.py#L1338-L1519)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [assignment_service.py:717-754](file://app/transport/services/assignment_service.py#L717-L754)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_service.py:193-218](file://app/transport/services/booking_service.py#L193-L218)

## Architecture Overview
The Transport domain follows a service-oriented architecture with clear boundaries:
- API layer exposes REST endpoints for riders, drivers, and admins.
- Service layer encapsulates business logic: matching, assignment, tracking, fares, and booking lifecycle.
- Model layer defines persistent entities and constraints.
- External integrations: Geo for realtime location, Wallet for payments, Events for event transportation coordination.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant API as "BookingRoutes"
participant Match as "MatchingService"
participant Assign as "AssignmentService"
participant Book as "BookingService"
participant Track as "TrackingService"
participant Geo as "Geo Realtime"
participant Wallet as "Wallet"
Rider->>API : POST /api/transport/bookings
API->>Book : Create Booking (canonical fields)
API->>Match : discover_and_offer(booking_id)
Match-->>API : offers_created + driver_ids
API->>Assign : claim(booking_ref, driver_id, vehicle_id)
Assign-->>API : assigned status
API-->>Rider : {booking, driver_display}
Rider->>Track : update_location(driver_id, payload)
Track->>Geo : publish_location_event(...)
Track-->>Rider : success
Rider->>API : GET /api/transport/bookings/{ref}
API-->>Rider : booking + driver_display + route
Rider->>API : POST settle-wallet (completed trip)
API->>Wallet : process_payment(wallet)
Wallet-->>API : captured
API-->>Rider : settlement result
```

**Diagram sources**
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [matching_service.py:279-373](file://app/transport/services/matching_service.py#L279-L373)
- [assignment_service.py:717-754](file://app/transport/services/assignment_service.py#L717-L754)
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)

## Detailed Component Analysis

### Driver Model and Management
DriverProfile tracks verification tier, compliance status, license and police clearance flags, reliability/safety scores, acceptance/cancellation rates, languages, vehicle classes, service types, zones, online/availability flags, last location, and financial aggregates. It also maintains relationships to owned vehicles, driving history, organizations, and marketplace applications.

```mermaid
classDiagram
class DriverProfile {
+BigInteger user_id
+String driver_code
+VerificationTier verification_tier
+ComplianceStatus compliance_status
+Boolean license_verified
+Boolean police_clearance_verified
+Integer reliability_score
+Integer safety_score
+Numeric average_rating
+Boolean is_online
+Boolean is_available
+JSONB last_location
+DateTime location_updated_at
+owned_vehicles()
+current_assignment()
+current_vehicle()
}
class Vehicle {
+BigInteger id
+String license_plate
+String make
+String model
+Integer year
+VehicleClass vehicle_class
+Integer passenger_capacity
+JSONB current_location
+Boolean is_available
+BigInteger current_booking_id
+driving_history()
+current_driver()
}
DriverProfile "1" o-- "many" Vehicle : "owned_vehicles"
```

**Diagram sources**
- [models.py:187-344](file://app/transport/models.py#L187-L344)
- [models.py:589-800](file://app/transport/models.py#L589-L800)

Driver management APIs:
- List, create, update, soft-delete drivers with filtering, sorting, pagination.
- Verification actions: verify license, police clearance, update tier/compliance.
- Location endpoint: authenticated driver updates canonical location via TrackingService; admin can read last known location.

**Section sources**
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)
- [models.py:187-344](file://app/transport/models.py#L187-L344)

### Vehicle Model and Fleet Operations
Vehicle captures specifications, capacity, insurance, roadworthiness, features, current location, QR/verification codes, maintenance records, and operational status. Ownership supports both individual drivers and organizations. Relationships include driving history and marketplace listings.

Fleet operations:
- Owner/admin CRUD through vehicle routes.
- Availability queries used by matching and public endpoints.
- Maintenance and inspection dates stored for compliance.

**Section sources**
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [routes.py:380-408](file://app/transport/routes.py#L380-L408)

### Booking Lifecycle and Matching Algorithm
The booking lifecycle spans:
- Request creation (RideRequest) -> matching window (SearchCycle) -> transient offers (OfferAttempt) -> canonical Booking on successful claim.
- Status transitions enforced by BookingService and AssignmentService.
- Terminal matching failure reasons are tracked without touching cancellation state.

Matching algorithm highlights:
- Candidate discovery uses available drivers filtered by service type, passenger count, zone, and vehicle class.
- Ranking considers proximity, exact vehicle class match, rating, acceptance rate, and service eligibility.
- Offers are transient; ownership transfers exclusively through AssignmentService.claim.
- Terminal detection checks pool exhaustion and window expiry, setting no_match_reason accordingly.

```mermaid
flowchart TD
Start(["Create RideRequest"]) --> Cycle["Create SearchCycle"]
Cycle --> Discover["Discover candidates"]
Discover --> Rank["Rank drivers"]
Rank --> Offer["Create transient offers"]
Offer --> Accept{"Driver accepts?"}
Accept --> |Yes| Claim["AssignmentService.claim"]
Claim --> Convert["Convert to Booking"]
Convert --> Track["TrackingService.update_location"]
Track --> Complete(["Trip completion"])
Accept --> |No| Retry{"Retry or exhaust?"}
Retry --> |Retry| Cycle
Retry --> |Exhaust| NoMatch["Mark NO_MATCH reason"]
```

**Diagram sources**
- [models.py:1338-1519](file://app/transport/models.py#L1338-L1519)
- [matching_service.py:279-483](file://app/transport/services/matching_service.py#L279-L483)
- [assignment_service.py:717-754](file://app/transport/services/assignment_service.py#L717-L754)
- [booking_service.py:193-218](file://app/transport/services/booking_service.py#L193-L218)

APIs:
- Booking list/create/detail/status/assign/payment endpoints.
- Rider wallet settlement retry for completed trips using Wallet.

**Section sources**
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [matching_service.py:279-483](file://app/transport/services/matching_service.py#L279-L483)
- [assignment_service.py:717-754](file://app/transport/services/assignment_service.py#L717-L754)
- [booking_service.py:193-218](file://app/transport/services/booking_service.py#L193-L218)

### Real-Time Tracking and Communication
TrackingService:
- Validates and stores canonical location payloads in Redis with TTL and database fallback.
- Persists authoritative observations and publishes realtime events via Geo.
- Provides booking tracking aggregation and rider authorization decision for live streams.

Communication:
- Drivers publish location updates; riders subscribe to streaming endpoints.
- Public nearby drivers and availability endpoints expose aggregated supply.

```mermaid
sequenceDiagram
participant Driver as "Driver App"
participant API as "DriverLocationResource"
participant TS as "TrackingService"
participant GEO as "Geo Realtime"
participant Rider as "Rider App"
Driver->>API : POST /drivers/{id}/location
API->>TS : update_location('driver', id, payload)
TS->>GEO : publish_location_event(...)
TS-->>API : success
API-->>Driver : 204
Rider->>GEO : stream booking/{ref}/location
GEO-->>Rider : SSE events with driver position
```

**Diagram sources**
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [routes.py:613-649](file://app/transport/routes.py#L613-L649)

**Section sources**
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)
- [routes.py:613-649](file://app/transport/routes.py#L613-L649)

### Fare Calculation, Payment Processing, and Ratings
Fare calculation:
- Canonical engine computes estimates and final fares using versioned tables, base fares, distance rate, class multipliers, surge hours, and minimum fare floor.
- Estimate path returns full breakdown and version metadata; final path applies tolls, parking, promotions, and floor.

Payment processing:
- Admin reconciliation endpoint creates pending payment records only; captures must come from verified settlement paths (Wallet ledger or post-trip cash receipt).
- Rider wallet settlement retry validates trip completion, method, currency, amount, and calls PaymentService.

Ratings:
- DriverProfile stores average rating and distribution; Booking has a one-to-one Rating relationship.

**Section sources**
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_routes.py:558-800](file://app/transport/api/booking_routes.py#L558-L800)
- [models.py:187-344](file://app/transport/models.py#L187-L344)
- [models.py:910-1189](file://app/transport/models.py#L910-L1189)

### Integration Points: Wallet and Events
- Wallet: Rider wallet settlement retries call PaymentService with derived amount/currency/method; insufficient balance and unavailable service cases return explicit error codes.
- Events: TransportPassenger includes cross-module references to EventAssignment and Accommodation bookings; Events coordinates transport seats without directly mutating transport tables.

**Section sources**
- [booking_routes.py:717-800](file://app/transport/api/booking_routes.py#L717-L800)
- [models.py:1525-1600](file://app/transport/models.py#L1525-L1600)

## Dependency Analysis
- MatchingService depends on availability service, geo interfaces, tracking service, and offer service.
- AssignmentService enforces atomic claims and lifecycle transitions; interacts with Booking and Vehicle models.
- TrackingService integrates Redis, DB, and Geo realtime publication.
- FareService reads configuration from TransportSetting and exposes versioned table resolution.
- API routes depend on services for validation, business logic, and persistence.

```mermaid
graph LR
BR["BookingRoutes"] --> BS["BookingService"]
BR --> AS["AssignmentService"]
BR --> FS["FareService"]
DR["DriverRoutes"] --> TS["TrackingService"]
PR["Public Routes"] --> MS["MatchingService"]
MS --> AV["AvailabilityService"]
MS --> OS["OfferService"]
TS --> GEO["Geo Realtime"]
BS --> DB["Database"]
AS --> DB
FS --> CFG["TransportSetting"]
```

**Diagram sources**
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)

**Section sources**
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_routes.py:101-800](file://app/transport/api/booking_routes.py#L101-L800)
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)

## Performance Considerations
- Indexes on driver profiles, vehicles, bookings, ride requests, search cycles, and offer attempts optimize common queries and enforce uniqueness constraints.
- Redis-backed location storage with TTL reduces DB load and enables fast realtime reads; DB fallback ensures resilience.
- Matching pools and offer timeouts are configurable; candidate ranking avoids repeated SQL by grouping by class once per snapshot.
- Fare tables are versioned and validated; resolve_tables caches effective versions at a moment.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Matching never terminates: check scheduled_not_due_reason, pool exhaustion, and window expiry; ensure offers are created and accepted/declined correctly.
- Assignment race conditions: use AssignmentService.claim; concurrent claims yield typed errors; ensure booking is not already assigned or terminal.
- Location not updating: validate coordinates and ranges; confirm driver is online; check Redis availability and DB commit; inspect observation persistence.
- Fare mismatch between estimate and final: verify input distance, class multiplier, surge hour, and minimum fare floor; ensure versioned tables are valid.
- Payment reconciliation failures: ensure booking is pending, method/currency/amount match, and no duplicate record exists; use verified settlement paths.

**Section sources**
- [matching_service.py:396-483](file://app/transport/services/matching_service.py#L396-L483)
- [assignment_service.py:717-754](file://app/transport/services/assignment_service.py#L717-L754)
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [fare_service.py:371-473](file://app/transport/services/fare_service.py#L371-L473)
- [booking_routes.py:558-800](file://app/transport/api/booking_routes.py#L558-L800)

## Conclusion
The Transport domain provides a robust, production-ready foundation for driver and vehicle management, booking lifecycle, matching, real-time tracking, and fare/payment operations. Clear separation of concerns across models, services, and routes, combined with strong constraints and integration points, ensures reliable fleet operations and seamless coordination with Wallet and Events.

[No sources needed since this section summarizes without analyzing specific files]