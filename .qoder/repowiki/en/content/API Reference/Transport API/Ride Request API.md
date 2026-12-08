# Ride Request API

<cite>
**Referenced Files in This Document**
- [ride_request_routes.py](file://app/transport/api/ride_request_routes.py)
- [fare_routes.py](file://app/transport/api/fare_routes.py)
- [ride_options_routes.py](file://app/transport/api/ride_options_routes.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [routes.py](file://app/transport/routes.py)
- [transport.py](file://app/schemas/transport.py)
- [service_areas.py](file://app/geo/service_areas.py)
- [routes.py](file://app/geo/routes.py)
- [fare_service.py](file://app/transport/services/fare_service.py)
- [test_transport_ride_options.py](file://tests/test_transport_ride_options.py)
- [test_transport_fare_engine.py](file://tests/test_transport_fare_engine.py)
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
This document provides comprehensive API documentation for ride request endpoints in the transport module. It covers:
- Creating ride requests that precede bookings
- Estimating fares before submission
- Discovering live ride options with signed quotes
- Converting a ride request into a booking through driver acceptance
- Parameter specifications for locations, passengers, vehicle class, payment method, and scheduling
- Geospatial validation, service-area checks, routing fallbacks, and error responses

The ride request lifecycle is intentionally separated from booking creation: a rider first creates a lightweight ride request, matching occurs, and only upon driver acceptance does an authoritative Booking row exist.

## Project Structure
Ride-request-related functionality spans several focused modules:
- REST resources under `app/transport/api` handle HTTP entry points
- Schemas under `app/schemas/transport.py` mirror validation rules
- Fare logic lives in `app/transport/services/fare_service.py`
- Service-area validation is implemented in `app/geo/service_areas.py`
- Geo provider integration is exposed via `app/geo/routes.py`
- Tests validate contracts and edge cases

```mermaid
graph TB
Client["Client App"] --> FE["Fare Estimate<br/>POST /api/transport/fare/estimate"]
Client --> RO["Ride Options<br/>POST /api/transport/ride-options"]
Client --> RR["Ride Request Create<br/>POST /api/transport/ride-requests"]
Client --> RD["Ride Request Detail<br/>GET /api/transport/ride-requests/:id"]
Client --> BK["Booking Creation<br/>POST /api/transport/bookings"]
FE --> FS["Fare Service<br/>calculate_estimate()"]
RO --> MS["Matching Service<br/>matchable candidates"]
RO --> RS["Road Distance Service<br/>measure_road_route()"]
RO --> FQS["Fare Quote Service<br/>issue_fare_quote()"]
RR --> RRS["Ride Request Service<br/>create_request()"]
RD --> RRS
BK --> BS["Booking Service<br/>create_booking()"]
subgraph "Geospatial"
SA["Service Area Check"]
GEO["Geo Provider Routes"]
end
RO --> SA
FE --> RS
RO --> RS
SA --> GEO
```

**Diagram sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [ride_request_routes.py:27-143](file://app/transport/api/ride_request_routes.py#L27-L143)
- [booking_routes.py:101-233](file://app/transport/api/booking_routes.py#L101-L233)
- [fare_service.py:377-406](file://app/transport/services/fare_service.py#L377-L406)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)
- [routes.py:143-161](file://app/geo/routes.py#L143-L161)

**Section sources**
- [fare_routes.py:1-222](file://app/transport/api/fare_routes.py#L1-L222)
- [ride_options_routes.py:1-369](file://app/transport/api/ride_options_routes.py#L1-L369)
- [ride_request_routes.py:1-143](file://app/transport/api/ride_request_routes.py#L1-L143)
- [booking_routes.py:1-868](file://app/transport/api/booking_routes.py#L1-L868)
- [transport.py:1-232](file://app/schemas/transport.py#L1-L232)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)
- [routes.py:143-161](file://app/geo/routes.py#L143-L161)

## Core Components
- Fare estimation endpoint returns a canonical estimate using the same engine used at booking creation.
- Ride options endpoint discovers matchable vehicle classes, validates geospatial inputs, enforces service areas, measures road routes, and issues short-lived signed fare quotes.
- Ride request creation persists a pre-booking request without creating a Booking; it supports idempotency and KYC/profile gates.
- Ride request detail exposes tracker state, conversion status, and post-conversion booking summary.
- Booking creation consumes a signed quote and validated inputs to create an authoritative Booking.

Key responsibilities:
- Validation: coordinates, currencies, passenger counts, booking modes, service types, vehicle classes
- Pricing: canonical fare engine, surge, distance basis, versioned estimates
- Supply discovery: matchable drivers/vehicles per class and passenger count
- Routing: road network measurement with provider attribution
- Geofencing: service-area support checks before pricing or routing
- Lifecycle: request -> searching -> converted -> booking

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [ride_request_routes.py:27-143](file://app/transport/api/ride_request_routes.py#L27-L143)
- [booking_routes.py:101-233](file://app/transport/api/booking_routes.py#L101-L233)
- [fare_service.py:377-406](file://app/transport/services/fare_service.py#L377-L406)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)

## Architecture Overview
The ride request flow integrates four layers:
- Presentation layer: client sends location, service type, vehicle preferences, and currency
- Validation layer: schemas and validators enforce field types, ranges, and provenance
- Domain layer: fare engine, matching service, and ride request service implement business rules
- Infrastructure layer: geo providers supply routing and service-area geometry

```mermaid
sequenceDiagram
participant C as "Client"
participant FE as "FareEstimateResource"
participant FO as "FareOptionsResource"
participant RR as "RideRequestCreateResource"
participant FS as "FareService"
participant MS as "MatchingService"
participant RS as "RoadDistanceService"
participant SA as "ServiceAreaCheck"
participant B as "BookingService"
C->>FE : POST /api/transport/fare/estimate
FE->>FS : calculate_estimate(service_type, vehicle_class, distance_km)
FS-->>FE : {total, breakdown, version}
FE-->>C : 200 estimate
C->>FO : POST /api/transport/ride-options
FO->>SA : assess_service_area_trip(pickup, dropoff)
SA-->>FO : supported?
FO->>MS : matchable_candidates_by_class_for_trip(...)
MS-->>FO : classes with candidates
FO->>RS : measure_road_route(pickup, dropoff)
RS-->>FO : route(distance, duration, provider, geometry)
FO->>FS : calculate_estimate(..., distance_km)
FS-->>FO : estimate
FO-->>C : 200 options + quote_token
C->>RR : POST /api/transport/ride-requests
RR->>RR : KYC + profile completion
RR-->>C : 201 ride request (searching)
Note over RR,B : Driver acceptance converts request to Booking
```

**Diagram sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [ride_request_routes.py:27-143](file://app/transport/api/ride_request_routes.py#L27-L143)
- [fare_service.py:377-406](file://app/transport/services/fare_service.py#L377-L406)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)

## Detailed Component Analysis

### Fare Estimation Endpoint
- Method: POST
- URL: `/api/transport/fare/estimate`
- Authentication: login required (explicit check inside handler)
- Rate limit: 30 per minute keyed by user or IP

Request body fields:
- `service_type`: string, one of supported values (default `on_demand`)
- `vehicle_class`: string, one of supported classes (default `comfort`)
- `currency`: string, ISO code validated against allowed set
- Optional coordinates:
  - `pickup_latitude`, `pickup_longitude`
  - `dropoff_latitude`, `dropoff_longitude`
  - If any coordinate is supplied, all four are required
- Optional planning input:
  - `estimated_distance_km`: when coordinates are absent, treated as explicit planning input

Response fields:
- `success`: boolean
- `data.currency`: echoed currency
- `data.version`: fare table version
- `data.total`: numeric total
- `data.breakdown`: detailed components
- `data.inputs`: inputs used
- `data.distance_basis`: `road_network`, `explicit_planning_input`, or `planning_default`
- `data.duration_s`, `data.duration_minutes`, `data.route_provider`: present when route resolved
- `data.default_distance_km`: planning default label
- `data.note`: explanation that this is a planning estimate

Error handling:
- Missing authentication: 401
- Unknown currency: 400
- Incomplete coordinates: 400
- Routing unavailable: 503 with code `ROUTING_UNAVAILABLE`
- Invalid estimate parameters: 400

Practical usage:
- Use for pre-submit preview
- Do not persist or use `estimated_distance_km` for booking creation when coordinates are provided
- Always re-quote at confirmation time

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [test_transport_fare_engine.py:186-200](file://tests/test_transport_fare_engine.py#L186-L200)

### Ride Options Endpoint
- Method: POST
- URL: `/api/transport/ride-options`
- Authentication: anonymous allowed; booking still requires auth/KYC
- Rate limit: 30 per minute keyed by user or IP

Request body fields:
- `service_type`: string (default `on_demand`)
- `currency`: string, validated ISO code
- Required coordinates:
  - `pickup_latitude`, `pickup_longitude`
  - `dropoff_latitude`, `dropoff_longitude`
- `passenger_count`: integer 1–100
- `booking_mode`: `instant` or `scheduled`

Processing steps:
1. Validate coordinates using canonical validator
2. Resolve preferred display currency (presentation only)
3. Enforce service-area support before routing
4. Discover matchable vehicle classes based on current supply
5. Measure road route and build route snapshot
6. Calculate estimate per class and issue short-lived signed quote token
7. Aggregate capacity/luggage snapshots and sort options by fare

Response fields:
- `success`: boolean
- `data.service_type`, `data.currency`, `data.home_currency`, `data.display_currency`
- `data.distance_km`, `data.distance_basis`, `data.duration_s`, `data.duration_minutes`
- `data.route_provider`, `data.route_geometry`, `data.route_identity`
- `data.options[]`: each option includes:
  - `vehicle_class`, `display_name`, `vehicle_group`, `vehicle_group_label`
  - `available_count`, `capacity`, `luggage`, `availability_status`
  - `fare_total`, `fare_breakdown`, `fare_version`, `currency`
  - `quote_token`
  - display-only fields derived from home currency
- `data.booking_mode`, `data.passenger_count`, `data.supply_checked_at`
- `data.note`: explains snapshot semantics and no guarantee

Error handling:
- Unknown currency: 400
- Missing coordinate: 400
- Invalid coordinate value/range: 400
- Invalid passenger count: 400 with code `INVALID_PASSENGER_COUNT`
- Invalid booking mode: 400 with code `INVALID_BOOKING_MODE`
- Outside service area: 422 with code `OUTSIDE_SERVICE_AREA`
- No supply: 409 with code `NO_SUPPLY`
- Routing unavailable: 503 with code `ROUTING_UNAVAILABLE`

Practical usage:
- Show live options with signed quotes
- Store `quote_token` and `confirmed_fare_amount` for confirmation
- Re-check class eligibility at confirmation

**Section sources**
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [test_transport_ride_options.py:197-596](file://tests/test_transport_ride_options.py#L197-L596)

### Ride Request Creation Endpoint
- Method: POST
- URL: `/api/transport/ride-requests`
- Authentication: login required, profile completion required, KYC tier 2 required
- Idempotency: duplicate key returns conflict response

Request body fields:
- Fields follow the transport schema contract, including:
  - `pickup_location`, `dropoff_location`
  - `service_type`, `provider_type`
  - `passenger_count`, `luggage_count`
  - `payment_method`, `currency`
  - `vehicle_class`, `preferred_vehicle_class`
  - Optional coordinates and source/geocode evidence
  - Optional `idempotency_key`

Response fields:
- `success`: boolean
- `data`: serialized ride request with cycle info
- `replayed`: boolean indicating idempotent replay
- Status codes:
  - 201 created
  - 200 replayed
  - 409 idempotency conflict
  - 400 validation errors
  - 409 `NO_SUPPLY` when no eligible supply

Lifecycle notes:
- Creates zero Bookings by construction
- Enters search state; conversion happens on driver acceptance

**Section sources**
- [ride_request_routes.py:27-143](file://app/transport/api/ride_request_routes.py#L27-L143)

### Ride Request Detail Endpoint
- Method: GET
- URL: `/api/transport/ride-requests/<request_public_id>`
- Authentication: login required; owner-scoped

Response behavior:
- Returns serialized request and latest cycle
- Includes `converted` flag
- When converted, includes:
  - `booking_reference`
  - `booking_status`
  - `driver` (display name, rating)
  - `vehicle` (make, model, license plate, vehicle class)
  - `payment` (method, status, amount, currency)
- Handles anomalies where conversion lacks a linked Booking

**Section sources**
- [ride_request_routes.py:67-143](file://app/transport/api/ride_request_routes.py#L67-L143)

### Booking Creation Endpoint
- Method: POST
- URL: `/api/transport/bookings`
- Authentication: admin/system path documented here; rider-facing booking uses authenticated flows elsewhere

Request requirements:
- Required fields include user context, service/provider types, locations, counts, and financial totals
- For non-instant mode, `pickup_time` is required
- Locations must be canonicalized through the canonical location snapshot builder

Response:
- 201 created with booking data
- Validation errors return 400
- Internal errors return 500

Payment reconciliation:
- Admin pending payment record creation enforces strict matching of method, currency, and amount
- Cannot mark captured through this endpoint; verified settlement required

Wallet settlement retry:
- Rider endpoint retries wallet settlement after trip completion
- Validates trip status, payment method, and pending state
- Returns specific error codes for insufficient balance or unavailable service

**Section sources**
- [booking_routes.py:101-233](file://app/transport/api/booking_routes.py#L101-L233)
- [booking_routes.py:558-800](file://app/transport/api/booking_routes.py#L558-L800)

### Schema Contract for Transport Requests
The transport schema mirrors service-side validation rules:
- Enum sets for service types, provider types, vehicle classes, currencies
- Coordinate pair validation and geocode evidence constraints
- Passenger and luggage count ranges
- ISO-8601 pickup time validation
- Source keys restricted to GPS, map, search, curated

Important behaviors:
- String preservation: original strings are kept for service re-parsing
- Pairing constraints: latitude/longitude pairs must both be present or absent
- Search source requires geocode evidence
- Special requirements length cap enforced

**Section sources**
- [transport.py:1-232](file://app/schemas/transport.py#L1-L232)

### Geospatial Data Handling and Service Areas
Service-area checks occur early in the ride options flow:
- Point-in-geometry validation supports polygons and multipolygons
- Active areas and service tags determine support
- Cross-area routing can be disabled per service
- Trip assessment returns detailed reason and field-level status

Routing:
- Road distance service measures route and attributes provider
- Unresolved routes produce 503 with `ROUTING_UNAVAILABLE`
- Route geometry and identity are included in options response

Validation utilities:
- Geo provider routes expose service-area check endpoints
- Coordinates normalized and annotated with service-area status

**Section sources**
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)
- [routes.py:143-161](file://app/geo/routes.py#L143-L161)
- [ride_options_routes.py:167-242](file://app/transport/api/ride_options_routes.py#L167-L242)

### Fare Engine and Pricing Flow
The canonical fare engine computes:
- Base fare by service type
- Distance charge by rate per kilometer
- Class multiplier by vehicle class
- Surge multiplier by hour
- Total as `(base + distance_charge) * class_multiplier * surge`

Properties:
- Deterministic given inputs and reference time
- Versioned tables enable auditability
- Consistent between preview and final fare

Usage:
- Preview endpoint calls the same function
- Booking creation stores version and applied surge
- Currency is attached by callers; engine remains currency-agnostic

**Section sources**
- [fare_service.py:377-406](file://app/transport/services/fare_service.py#L377-L406)
- [test_transport_fare_engine.py:151-184](file://tests/test_transport_fare_engine.py#L151-L184)

## Dependency Analysis
```mermaid
graph LR
FR["FareRoutes"] --> FService["FareService"]
RO["RideOptionsRoutes"] --> FService
RO --> MService["MatchingService"]
RO --> RDS["RoadDistanceService"]
RO --> FQS["FareQuoteService"]
RR["RideRequestRoutes"] --> RRS["RideRequestService"]
BR["BookingRoutes"] --> BService["BookingService"]
RO --> SA["ServiceAreas"]
FR --> SA
SA --> GEO["GeoProvider"]
```

**Diagram sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [ride_request_routes.py:27-143](file://app/transport/api/ride_request_routes.py#L27-L143)
- [booking_routes.py:101-233](file://app/transport/api/booking_routes.py#L101-L233)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)

**Section sources**
- [fare_routes.py:1-222](file://app/transport/api/fare_routes.py#L1-L222)
- [ride_options_routes.py:1-369](file://app/transport/api/ride_options_routes.py#L1-L369)
- [ride_request_routes.py:1-143](file://app/transport/api/ride_request_routes.py#L1-L143)
- [booking_routes.py:1-868](file://app/transport/api/booking_routes.py#L1-L868)
- [service_areas.py:299-461](file://app/geo/service_areas.py#L299-L461)

## Performance Considerations
- Rate limiting protects estimate and options endpoints from abuse
- Service-area checks run before expensive routing calls
- Matching queries filter by pool, area, and ranking before quoting
- Route measurement is cached at provider level where possible
- Display currency conversion is presentation-only and should not affect signed amounts
- Avoid repeated routing calls by caching route identity in UI when appropriate

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common errors and resolutions:
- 401 Authentication required: ensure login session is active for estimate and ride request endpoints
- 400 Invalid coordinate: verify all four coordinates are present and numeric within valid ranges
- 400 Unknown currency: use an allowed currency code
- 400 Invalid passenger count: integer between 1 and 100
- 400 Invalid booking mode: `instant` or `scheduled`
- 422 Outside service area: adjust pickup/dropoff to supported areas or enable cross-area routing if permitted
- 409 No supply: reduce passenger count, change pickup location, or retry later
- 503 Routing unavailable: retry after provider recovery; do not fall back to straight-line distance

Debugging tips:
- Inspect `distance_basis` to confirm whether road network or planning input was used
- Compare `fare_version` across estimate and booking metadata
- Use ride request detail to track conversion and terminal reasons
- Validate service-area configuration and geometry validity

**Section sources**
- [fare_routes.py:92-121](file://app/transport/api/fare_routes.py#L92-L121)
- [ride_options_routes.py:102-165](file://app/transport/api/ride_options_routes.py#L102-L165)
- [ride_options_routes.py:167-242](file://app/transport/api/ride_options_routes.py#L167-L242)
- [ride_request_routes.py:38-66](file://app/transport/api/ride_request_routes.py#L38-L66)

## Conclusion
The ride request API separates discovery, estimation, and commitment:
- Estimates provide transparent, versioned previews
- Options deliver live supply snapshots with signed quotes
- Requests capture intent without committing to a booking
- Conversion occurs atomically on driver acceptance

Clients should:
- Validate coordinates and service areas early
- Use canonical fare engine outputs consistently
- Store quote tokens and confirmed amounts for confirmation
- Handle error codes explicitly and surface actionable messages
- Respect snapshot semantics and re-check eligibility at confirmation

[No sources needed since this section summarizes without analyzing specific files]