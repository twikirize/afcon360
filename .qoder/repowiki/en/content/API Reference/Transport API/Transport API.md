# Transport API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/transport/routes.py)
- [api_routes.py](file://app/transport/api/routes.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [fare_routes.py](file://app/transport/api/fare_routes.py)
- [ride_options_routes.py](file://app/transport/api/ride_options_routes.py)
- [route_preview_routes.py](file://app/transport/api/route_preview_routes.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [reservation_routes.py](file://app/transport/api/reservation_routes.py)
- [ride_request_routes.py](file://app/transport/api/ride_request_routes.py)
- [models.py](file://app/transport/models.py)
- [transport_schemas.py](file://app/schemas/transport.py)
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
This document provides comprehensive API documentation for the transport domain endpoints covering ride requests, driver matching, booking management, vehicle operations, and fleet administration. It specifies HTTP methods, URL patterns, request/response schemas, parameter constraints, real-time location updates, driver assignment flows, payment integration points, geospatial handling, and scalability considerations for high-volume ride matching.

## Project Structure
The transport module exposes both legacy Flask routes and a modern REST API surface registered through a central resource registry. Core responsibilities are split across dedicated route modules:

- Public health, status, fare estimate, availability, and nearby drivers live in the legacy route file.
- The REST API is registered centrally and then implemented by feature-specific resources under `app/transport/api`.
- Schemas enforce input validation rules mirrored from service logic.
- Domain models define entities such as bookings, drivers, vehicles, and reservations.

```mermaid
graph TB
Client["Client App"] --> Legacy["Legacy Flask Routes<br/>Health, Status, Estimate, Availability"]
Client --> REST["REST API Registry<br/>Central Resource Registration"]
REST --> BookingRes["Booking Resources"]
REST --> DriverRes["Driver Resources"]
REST --> VehicleRes["Vehicle Resources"]
REST --> FareRes["Fare & Ride Options"]
REST --> RoutePreviewRes["Route Preview"]
REST --> ReservationRes["Reservation Resources"]
REST --> RequestRes["Ride Request Resources"]
BookingRes --> Models["Transport Models"]
DriverRes --> Models
VehicleRes --> Models
FareRes --> Models
RoutePreviewRes --> GeoRouting["Geo Routing Service"]
ReservationRes --> Models
RequestRes --> Models
```

**Diagram sources**
- [api_routes.py:12-267](file://app/transport/api/routes.py#L12-L267)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [route_preview_routes.py:149-205](file://app/transport/api/route_preview_routes.py#L149-L205)
- [reservation_routes.py:58-151](file://app/transport/api/reservation_routes.py#L58-L151)
- [ride_request_routes.py:27-142](file://app/transport/api/ride_request_routes.py#L27-L142)

**Section sources**
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [api_routes.py:12-267](file://app/transport/api/routes.py#L12-L267)

## Core Components
- Health and status endpoints provide module enablement and service readiness.
- Fare estimation and ride options expose canonical pricing with supply-aware quotes.
- Booking lifecycle supports listing, creation (admin/system), detail retrieval, status transitions, assignment, payments, and route association.
- Driver resources support listing, verification, location publishing, offers, trip lifecycle, and go-live controls.
- Vehicle resources manage registration, maintenance, assignment history, and marketplace applications.
- Reservations handle windowed capacity commitments with idempotent creation and cancellation.
- Ride requests implement a pre-booking discovery and matching phase that converts to a durable booking upon acceptance.

Key schema enforcement:
- Booking inputs validate service type, provider type, currency, vehicle class, passenger/luggage counts, ISO pickup time, coordinate pairs, source evidence, and special requirements length.

**Section sources**
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [reservation_routes.py:58-151](file://app/transport/api/reservation_routes.py#L58-L151)
- [ride_request_routes.py:27-142](file://app/transport/api/ride_request_routes.py#L27-L142)
- [transport_schemas.py:69-231](file://app/schemas/transport.py#L69-L231)

## Architecture Overview
The transport API follows a layered design:

- Entry layer: Flask routes and REST resources register endpoints and enforce authentication, role checks, and rate limits.
- Validation layer: Pydantic schemas and validators ensure request integrity before business logic runs.
- Service layer: Domain services implement matching, dispatch, routing, fare calculation, and settlement.
- Persistence layer: SQLAlchemy models represent bookings, drivers, vehicles, and reservations.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant API as "Transport REST API"
participant Schema as "Booking Schema"
participant Service as "Booking Service"
participant DB as "Database"
Rider->>API : POST /bookings (create)
API->>Schema : Validate payload
Schema-->>API : Validated fields
API->>Service : create_booking(...)
Service->>DB : Insert Booking row
DB-->>Service : Persisted entity
Service-->>API : Result with reference
API-->>Rider : {success, data}
```

**Diagram sources**
- [booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [transport_schemas.py:69-231](file://app/schemas/transport.py#L69-L231)

## Detailed Component Analysis

### Ride Requests
Ride requests implement a pre-booking discovery and matching phase. They do not create Bookings directly; conversion happens after driver acceptance or system dispatch.

- Create ride request
  - Method: POST
  - Path: `/api/transport/ride-requests`
  - Auth: login required, profile completion, KYC tier 2
  - Request body: ride request parameters (service type, locations, passenger count, etc.)
  - Response: serialized request with cycle metadata; returns 201 on creation and 200 when replayed
  - Errors: idempotency conflict (409), validation errors (400 or 409 for NO_SUPPLY)

- Get ride request detail
  - Method: GET
  - Path: `/api/transport/ride-requests/{request_public_id}`
  - Auth: login required
  - Response: serialized request plus search cycle, terminal reason, and converted state with optional booking, driver, vehicle, and payment summary

Practical client flow:
- Client creates a ride request and polls the detail endpoint until conversion.
- On conversion, the client reads the linked booking status and assigned driver/vehicle details.

```mermaid
flowchart TD
Start(["Create Ride Request"]) --> Validate["Validate Inputs"]
Validate --> |Valid| Create["Persist Request + Cycle"]
Validate --> |Invalid| Error400["Return Validation Error"]
Create --> Poll["Poll Detail Endpoint"]
Poll --> Converted{"Converted?"}
Converted --> |No| Wait["Wait and Retry"]
Converted --> |Yes| ReadBooking["Read Linked Booking Data"]
ReadBooking --> End(["Complete"])
Wait --> Poll
```

**Diagram sources**
- [ride_request_routes.py:27-142](file://app/transport/api/ride_request_routes.py#L27-L142)

**Section sources**
- [ride_request_routes.py:27-142](file://app/transport/api/ride_request_routes.py#L27-L142)

### Fare Estimation and Ride Options
Fare estimation uses the canonical fare engine. Ride options return live, signed quotes only for classes with matchable supply.

- Fare estimate
  - Method: POST
  - Path: `/api/transport/fare/estimate`
  - Auth: manual auth check returns 401 if unauthenticated
  - Request body: service_type, vehicle_class, optional coordinates or estimated_distance_km, currency
  - Response: total, breakdown, version, inputs, distance basis, duration, route provider, default distance note
  - Errors: unknown currency (400), routing unavailable (503), invalid parameters (400)

- Ride options
  - Method: POST
  - Path: `/api/transport/ride-options`
  - Rate limit: 30 per minute keyed by user or IP
  - Request body: service_type, currency, all four coordinates, passenger_count, booking_mode
  - Response: options array with vehicle_class, display_name, group, capacities, available_count, fare_total, quote_token, route geometry, and notes
  - Errors: missing coordinate (400), invalid passenger count (400), outside service area (422), no supply (409), routing unavailable (503)

Geospatial handling:
- Coordinates validated via canonical validator before float conversion.
- Road route measurement used when coordinates are provided; explicit planning distances remain advisory.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Options as "RideOptionsResource"
participant Geo as "Road Distance Service"
participant Quote as "Fare Quote Service"
participant Engine as "Fare Engine"
Client->>Options : POST ride-options
Options->>Geo : measure_road_route(pickup, dropoff)
Geo-->>Options : route(distance, duration, provider)
Options->>Engine : calculate_estimate(service_type, vehicle_class, distance_km)
Engine-->>Options : estimate(total, breakdown, version)
Options->>Quote : issue_fare_quote(...)
Quote-->>Options : quote_token
Options-->>Client : options with quote tokens
```

**Diagram sources**
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)

### Booking Management
Bookings support admin/system creation, listing with filters, detail retrieval with ownership checks, status transitions, assignment via canonical dispatch, payments, and route association.

- List bookings
  - Method: GET
  - Path: `/api/transport/bookings`
  - Auth: admin required
  - Query params: status, payment_status, service_type, provider_type, user_type, min/max price, date range, driver_id, vehicle_id, search
  - Response: paginated items with totals and navigation flags

- Create booking (admin/system)
  - Method: POST
  - Path: `/api/transport/bookings`
  - Auth: admin required
  - Request body: user_id, service_type, provider_type, pickup_location, dropoff_location, passenger_count, base_price/subtotal/total_amount/final_price, optional pickup_time for scheduled mode
  - Response: created booking with generated reference

- Get booking detail
  - Method: GET
  - Path: `/api/transport/bookings/{booking_reference}`
  - Auth: login required; owner or admin
  - Response: booking, driver card, vehicle, route, payments, incidents, rating; rider view strips internal IDs and offer internals

- Transition booking status
  - Method: POST
  - Path: `/api/transport/bookings/{booking_id}/status`
  - Auth: admin required
  - Request body: status, optional reason
  - Response: updated booking; may include release info from canonical dispatch

- Assign driver and vehicle
  - Method: POST
  - Path: `/api/transport/bookings/{booking_id}/assign`
  - Auth: admin required
  - Request body: driver_id, optional vehicle_id, optional force
  - Response: success with result; typed 409 on concurrent claim/cancellation

- Payments
  - List payments: GET `/api/transport/bookings/{booking_id}/payments`
  - Create pending reconciliation record: POST `/api/transport/bookings/{booking_id}/payments`
  - Rider wallet settlement retry: POST `/api/transport/rides/{booking_reference}/payment/settle-wallet`

- Route association
  - GET `/api/transport/bookings/{booking_id}/route`

Practical client flow:
- Admin/system creates a booking with canonical location snapshots.
- Driver accepts an offer or admin assigns via canonical dispatch.
- Payment is reconciled through verified settlement paths; riders can retry wallet settlement post-completion.

```mermaid
sequenceDiagram
participant Admin as "Admin Client"
participant API as "Booking API"
participant Dispatch as "Assignment Service"
participant DB as "Database"
Admin->>API : POST /bookings (create)
API->>DB : Insert Booking
DB-->>API : Created row
Admin->>API : POST /bookings/{id}/assign
API->>Dispatch : claim(booking_reference, driver_id, vehicle_id)
Dispatch->>DB : Atomic assignment
DB-->>Dispatch : Success
Dispatch-->>API : Result
API-->>Admin : Assignment result
```

**Diagram sources**
- [booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [booking_routes.py:432-551](file://app/transport/api/booking_routes.py#L432-L551)

**Section sources**
- [booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [booking_routes.py:285-425](file://app/transport/api/booking_routes.py#L285-L425)
- [booking_routes.py:432-551](file://app/transport/api/booking_routes.py#L432-L551)
- [booking_routes.py:558-800](file://app/transport/api/booking_routes.py#L558-L800)

### Driver Matching and Offers
Drivers receive transient offers and accept them to convert into assignments. The driver offer surface merges legacy offers with durable request-first offers.

- List driver offers
  - Method: GET
  - Path: `/api/transport/drivers/me/offers`
  - Auth: login required
  - Response: merged offers list enriched with operating currency presentation

- Accept offer
  - Method: POST
  - Path: `/api/transport/drivers/me/offers/{booking_reference}/accept`
  - Auth: login required
  - Response: accepted offer result

- Decline offer
  - Method: POST
  - Path: `/api/transport/drivers/me/offers/{booking_reference}/decline`
  - Auth: login required
  - Response: declined offer result

- Trip lifecycle
  - Method: POST
  - Path: `/api/transport/drivers/me/trips/{booking_id}/status`
  - Auth: login required
  - Request body: status transition fields

- Go-live toggle
  - Method: POST
  - Path: `/api/transport/drivers/{driver_id}/status`
  - Auth: login required

- Vehicle switch
  - Method: POST
  - Path: `/api/transport/drivers/{driver_id}/vehicles/switch`
  - Auth: login required

Real-time location updates:
- Publish location: POST `/api/transport/drivers/{driver_id}/location`
  - Auth: login required; driver owns location or admin override
  - Request body: latitude, longitude, optional accuracy/speed/heading/client_ts
  - Response: 204 on success; rejects offline drivers and validates telemetry ranges

Driver-to-pickup and passenger routes:
- GET `/api/transport/drivers/me/trips/{booking_reference}/pickup-route`
- GET `/api/transport/drivers/me/trips/{booking_reference}/route`

CSRF token refresh:
- GET `/api/transport/csrf-token`
- Returns session-bound token with no-store cache policy

```mermaid
sequenceDiagram
participant Driver as "Driver Client"
participant API as "Driver API"
participant Offer as "Offer Service"
participant Dispatch as "RideRequest Dispatch"
Driver->>API : GET /drivers/me/offers
API->>Offer : list_driver_offers(profile.id)
Offer-->>API : legacy offers
API->>Dispatch : list_driver_offers(profile.id)
Dispatch-->>API : durable offers
API-->>Driver : merged offers
Driver->>API : POST /drivers/me/offers/{ref}/accept
API->>Dispatch : accept_offer(...)
Dispatch-->>API : accepted result
API-->>Driver : acceptance response
```

**Diagram sources**
- [driver_routes.py:753-800](file://app/transport/api/driver_routes.py#L753-L800)
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)

**Section sources**
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)
- [driver_routes.py:753-800](file://app/transport/api/driver_routes.py#L753-L800)

### Vehicle Operations
Vehicles are managed through CRUD, maintenance events, assignment history, and marketplace applications.

- List vehicles
  - Method: GET
  - Path: `/api/transport/vehicles`
  - Auth: admin required
  - Query params: vehicle_class, status, owner_type, is_available, is_trackable, maintenance_status, min_capacity, owner_id, insurance_expiring_days, search

- Register vehicle
  - Method: POST
  - Path: `/api/transport/vehicles`
  - Auth: admin required
  - Request body: owner_type, owner_id, license_plate, make, model, year, vehicle_type, vehicle_class, passenger_capacity; optional color/vin/features/photos

- Maintenance
  - Method: GET
  - Path: `/api/transport/vehicles/{vehicle_id}/maintenance`
  - Method: POST
  - Path: `/api/transport/vehicles/{vehicle_id}/maintenance`
  - Event types: service, inspection, insurance, odometer

- Marketplace applications
  - List applications: GET `/listings/{listing_id}/applications`
  - Approve application: POST `/applications/{application_id}/approve`
  - Reject application: POST `/applications/{application_id}/reject`
  - Withdraw application: POST `/applications/{application_id}/withdraw`

**Section sources**
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [vehicle_routes.py:175-263](file://app/transport/api/vehicle_routes.py#L175-L263)
- [vehicle_routes.py:270-400](file://app/transport/api/vehicle_routes.py#L270-L400)

### Reservations
Reservations represent windowed capacity commitments distinct from bookings.

- List reservations
  - Method: GET
  - Path: `/api/transport/reservations`
  - Auth: login required; owners and authorized organization members

- Create reservation
  - Method: POST
  - Path: `/api/transport/reservations`
  - Auth: login required
  - Request body: offering_code, provider_type, provider_id, window_start, window_end, required_quantity, mode, payment_timing, idempotency_key; optional payment_method, deposit fields, commercial_policy_ref, org context, event context, specific_vehicle_ids, estimated_value

- Cancel reservation
  - Method: POST
  - Path: `/api/transport/reservations/{reservation_reference}/cancel`
  - Auth: login required
  - Request body: optional reason

**Section sources**
- [reservation_routes.py:58-151](file://app/transport/api/reservation_routes.py#L58-L151)

### Route Preview
Informational planned driving route preview for the rider’s pre-commitment journey.

- Method: POST
- Path: `/api/transport/route-preview`
- Rate limit: 30 per minute keyed by user or IP
- Request body: pickup_latitude, pickup_longitude, dropoff_latitude, dropoff_longitude
- Response: resolved flag, distance_m, duration_s, provider, profile, geometry points
- Errors: invalid input (400), outside service area (422), unresolved provider fallback

**Section sources**
- [route_preview_routes.py:149-205](file://app/transport/api/route_preview_routes.py#L149-L205)

### Public Endpoints and Helpers
Public endpoints include health, status, fare estimate, availability, and nearby drivers. These are intentionally accessible without authentication for discovery and planning.

- Health: GET `/health`
- Status: GET `/transport/api/status`
- Fare estimate: POST `/transport/api/fare/estimate`
- Availability: GET `/transport/api/availability`
- Nearby drivers: GET `/transport/api/drivers/nearby`

**Section sources**
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)

## Dependency Analysis
Transport API resources are registered centrally and depend on services, models, and external providers:

- Central registry imports and registers resources for drivers, vehicles, bookings, incidents, routes, analytics, settings, reservations, fares, ride options, route previews, and ride requests.
- Services encapsulate matching, dispatch, routing, fare calculation, and settlement.
- Models define core entities and enums re-exported for public import surfaces.

```mermaid
graph LR
Registry["API Registry"] --> BookingRes["Booking Resources"]
Registry --> DriverRes["Driver Resources"]
Registry --> VehicleRes["Vehicle Resources"]
Registry --> FareRes["Fare & Ride Options"]
Registry --> RoutePreviewRes["Route Preview"]
Registry --> ReservationRes["Reservation Resources"]
Registry --> RequestRes["Ride Request Resources"]
BookingRes --> Models["Models"]
DriverRes --> Models
VehicleRes --> Models
FareRes --> Models
RoutePreviewRes --> Geo["Geo Routing"]
ReservationRes --> Models
RequestRes --> Models
```

**Diagram sources**
- [api_routes.py:12-267](file://app/transport/api/routes.py#L12-L267)

**Section sources**
- [api_routes.py:12-267](file://app/transport/api/routes.py#L12-L267)
- [models.py:1-300](file://app/transport/models.py#L1-L300)

## Performance Considerations
- Rate limiting:
  - Fare estimate and ride options use per-minute limits keyed by authenticated user ID or IP address.
  - Route preview applies the same keying strategy.
- Geospatial routing:
  - Road route measurement is invoked only when coordinates are supplied; explicit planning distances remain advisory and avoid unnecessary provider calls.
- Supply-aware quoting:
  - Ride options compute matchable candidates per class and publish only classes with at least one eligible candidate, reducing wasted routing and pricing work.
- Pagination and filtering:
  - Listing endpoints support filter_query, sort_query, and paginate helpers to keep responses bounded and efficient.
- Concurrency:
  - Assignment claims are atomic; concurrent claims or cancellations yield typed 409 responses to prevent double-assignment.
- Caching:
  - Route preview responses set private, no-store headers to prevent shared caching of location-sensitive geometry.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common error scenarios and resolutions:

- Authentication failures:
  - Fare estimate performs manual auth checks and returns 401 when unauthenticated.
  - Ensure clients send valid session cookies or bearer tokens for protected endpoints.

- Validation errors:
  - Booking schema enforces service type, provider type, currency, vehicle class, passenger/luggage counts, ISO pickup time, coordinate pairs, source evidence, and special requirements length.
  - Ride options reject boolean or non-numeric coordinates and validate passenger count ranges.

- Routing unavailability:
  - Fare estimate and ride options return 503 with code ROUTING_UNAVAILABLE when the road routing provider is down.
  - Clients should retry with backoff and degrade gracefully.

- No supply:
  - Ride options return 409 with code NO_SUPPLY when no eligible vehicle option is available for the pickup, service, and passenger count.
  - Clients should prompt users to adjust pickup location, reduce passenger count, or try again later.

- Assignment conflicts:
  - Booking assignment returns 409 on concurrent claim or cancellation; clients should refresh the booking state and retry.

- Payment reconciliation:
  - Admin payment creation only allows pending records; captured status must come from verified settlement paths.
  - Rider wallet settlement retries require completed trips and pending payment status.

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [ride_options_routes.py:62-366](file://app/transport/api/ride_options_routes.py#L62-L366)
- [booking_routes.py:432-551](file://app/transport/api/booking_routes.py#L432-L551)
- [booking_routes.py:558-800](file://app/transport/api/booking_routes.py#L558-L800)

## Conclusion
The transport API provides a robust, scalable foundation for ride hailing, driver matching, booking management, vehicle operations, and fleet administration. Canonical fare engines, supply-aware quoting, atomic assignment claims, and strict validation ensure correctness and security. Real-time location updates, route previews, and reservation workflows complement the core booking lifecycle. Clients should follow the documented flows, handle typed errors, and respect rate limits and service area constraints for reliable operation at scale.

[No sources needed since this section summarizes without analyzing specific files]