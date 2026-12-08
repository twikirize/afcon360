# Transport Domain

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [routes.py](file://app/transport/routes.py)
- [booking_service.py](file://app/transport/services/booking_service.py)
- [matching_service.py](file://app/transport/services/matching_service.py)
- [fare_service.py](file://app/transport/services/fare_service.py)
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [transport.py](file://app/schemas/transport.py)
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
The Transport domain owns fleet operations, driver management, vehicle coordination, and real-time journey booking independently from other platform domains. It models drivers, vehicles, bookings, dispatch offers, assignments, and trip execution while integrating with Wallet for payment processing, Notifications for trip updates, and Geo services for routing, mapping, service-area policy, and live location streaming. The module exposes both browser routes and JSON endpoints, enforces ownership and workspace access, and implements a deterministic matching algorithm, a canonical fare engine, and resilient tracking.

## Project Structure
The Transport domain is organized by responsibility:
- Models define drivers, organizations, vehicles, bookings, and related history.
- Routes expose public, rider, driver, and admin surfaces with consistent JSON fallbacks and ownership checks.
- Services encapsulate booking lifecycle, matching, fare calculation, provider eligibility, and tracking.
- Schemas mirror service validation rules at the API boundary.

```mermaid
graph TB
subgraph "Transport Module"
R["Routes<br/>routes.py"]
M["Models<br/>models.py"]
BS["Booking Service<br/>booking_service.py"]
MS["Matching Service<br/>matching_service.py"]
FS["Fare Service<br/>fare_service.py"]
PS["Provider Service<br/>provider_service.py"]
TS["Tracking Service<br/>tracking_service.py"]
SC["Schema<br/>schemas/transport.py"]
end
subgraph "External Domains"
GEO["Geo Services"]
WALLET["Wallet"]
NOTIF["Notifications"]
end
R --> BS
R --> MS
R --> FS
R --> PS
R --> TS
BS --> MS
BS --> FS
BS --> GEO
MS --> GEO
TS --> GEO
BS --> WALLET
MS --> NOTIF
```

**Diagram sources**
- [routes.py:1-100](file://app/transport/routes.py#L1-L100)
- [models.py:180-800](file://app/transport/models.py#L180-L800)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [fare_service.py:1-473](file://app/transport/services/fare_service.py#L1-L473)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [provider_service.py:107-800](file://app/transport/services/provider_service.py#L107-L800)
- [transport.py:1-232](file://app/schemas/transport.py#L1-L232)

**Section sources**
- [routes.py:1-100](file://app/transport/routes.py#L1-L100)
- [models.py:180-800](file://app/transport/models.py#L180-L800)
- [transport.py:1-232](file://app/schemas/transport.py#L1-L232)

## Core Components
- DriverProfile: KYC-aware profile, license encryption, compliance status, operational zones, capacity, ratings, and workspace activation gating.
- OrganisationTransportProfile: Fleet operator profile with capabilities, compliance, and fleet metrics.
- Vehicle: Registration, insurance, inspection, maintenance, availability, and current assignment.
- Booking: Lifecycle state machine, quote binding, currency enforcement, and matching window.
- MatchingService: Candidate pool discovery, geofencing, class/service/capacity eligibility, scoring, offer creation, and terminal matching outcomes.
- FareService: Canonical estimate and final pricing with surge, class multipliers, minimum fare, and versioned tables.
- TrackingService: Location update, Redis-backed freshness, durable observation history, and rider tracking authorization.
- ProviderService: Identity verification, eligibility, registration, and fleet counts.

**Section sources**
- [models.py:180-800](file://app/transport/models.py#L180-L800)
- [matching_service.py:38-793](file://app/transport/services/matching_service.py#L38-L793)
- [fare_service.py:1-473](file://app/transport/services/fare_service.py#L1-L473)
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [provider_service.py:107-800](file://app/transport/services/provider_service.py#L107-L800)

## Architecture Overview
The Transport domain orchestrates a clean separation between request handling, business logic, and data modeling. Routes validate context and delegate to services; services coordinate domain logic and external integrations; models persist canonical state. Matching and fare computation are centralized so preview and final pricing remain consistent. Realtime tracking uses Redis for low-latency reads and persists observations for auditability.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant Routes as "Transport Routes"
participant Booking as "BookingService"
participant Fare as "FareService"
participant Match as "MatchingService"
participant Geo as "Geo Services"
participant Wallet as "Wallet"
participant Notif as "Notifications"
Rider->>Routes : POST /api/book
Routes->>Booking : create_booking(...)
Booking->>Geo : geocode + service area check
Booking->>Fare : calculate_estimate(quoted_at)
Booking->>Wallet : method eligibility (non-cash)
Booking->>Match : matchable candidates (class, capacity)
Booking-->>Routes : PENDING_PAYMENT booking
Routes-->>Rider : {booking_reference}
Note over Match,Notif : Later, discover_and_offer creates transient offers<br/>and notifies drivers when fresh.
```

**Diagram sources**
- [routes.py:358-408](file://app/transport/routes.py#L358-L408)
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)
- [fare_service.py:371-424](file://app/transport/services/fare_service.py#L371-L424)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)

## Detailed Component Analysis

### Driver Profile Model and Workspace Activation
Driver profiles store encrypted license numbers, compliance and verification tiers, performance metrics, capacity, and operational settings. A driver becomes eligible for workspace participation after completing onboarding; go-live (online toggle) requires additional capability checks independent of workspace access.

Key responsibilities:
- KYC linkage through user identity and verification tier.
- License number encryption and decryption via hybrid property.
- Compliance status and fully verified predicate.
- Operational zones, preferred zones, and blacklisted zones.
- Capacity constraints for passengers and luggage.
- Current assignment and current vehicle resolution.

```mermaid
classDiagram
class DriverProfile {
+BigInteger user_id
+String driver_code
+VerificationTierEnum verification_tier
+ComplianceStatusEnum compliance_status
+Boolean license_verified
+DateTime license_expiry
+Integer reliability_score
+Integer safety_score
+Numeric average_rating
+JSONB languages_spoken
+JSONB vehicle_classes
+JSONB service_types
+JSONB operational_zones
+Integer max_passenger_capacity
+Boolean is_online
+Boolean is_available
+current_assignment()
+current_vehicle()
+is_fully_verified()
}
class Vehicle {
+String license_plate
+VehicleClassEnum vehicle_class
+Integer passenger_capacity
+Boolean is_available
+current_driver()
}
DriverProfile "1" o-- "many" Vehicle : owned_vehicles
```

**Diagram sources**
- [models.py:187-462](file://app/transport/models.py#L187-L462)
- [models.py:589-800](file://app/transport/models.py#L589-L800)

Workspace activation flow:
- Onboarding completes step 3 and switches into the driver context without requiring KYC tier.
- Go-live transitions require capability checks; pending or non-compliant drivers cannot go online.

```mermaid
flowchart TD
Start(["Complete Step 3"]) --> CreateProfile["Create DriverProfile"]
CreateProfile --> SwitchContext["Switch to Driver Context"]
SwitchContext --> Dashboard["Render Driver Dashboard"]
Dashboard --> CheckGoLive{"Can Go Live?"}
CheckGoLive -- "No" --> ShowPending["Show Pending Banner<br/>Hide Online Toggle"]
CheckGoLive -- "Yes" --> EnableToggle["Enable Online Toggle"]
EnableToggle --> GoOnline["POST /api/transport/drivers/{id}/status"]
GoOnline --> SetOnline["Set is_online=True"]
```

**Diagram sources**
- [routes.py:301-310](file://app/transport/routes.py#L301-L310)
- [provider_service.py:669-800](file://app/transport/services/provider_service.py#L669-L800)

**Section sources**
- [models.py:187-462](file://app/transport/models.py#L187-L462)
- [provider_service.py:669-800](file://app/transport/services/provider_service.py#L669-L800)
- [routes.py:301-310](file://app/transport/routes.py#L301-L310)

### Vehicle Model and Fleet Management
Vehicles carry registration, insurance, inspection, maintenance, features, and availability. Ownership supports individual drivers and organizations. Maintenance fields track odometer, last/next service dates and KM, and roadworthiness.

Responsibilities:
- Unique license plate and VIN.
- Insurance policy number, expiry, coverage amount, and verification flag.
- Inspection due dates and maintenance status.
- Availability flags and current booking reference.
- QR code hash generation for verification.
- Current assignment and current driver resolution.

```mermaid
classDiagram
class Vehicle {
+String license_plate
+String vin_number
+String registration_number
+String make
+String model
+Integer year
+VehicleClassEnum vehicle_class
+Integer passenger_capacity
+String insurance_policy_number
+DateTime insurance_expiry
+DateTime next_inspection_due
+Integer odometer_reading_km
+String maintenance_status
+Boolean is_available
+BigInteger current_booking_id
+generate_qr_code()
+current_assignment()
+current_driver()
}
class OrganisationTransportProfile {
+BigInteger organisation_id
+Boolean accepts_bookings
+Integer fleet_size
+JSONB operational_zones
}
OrganisationTransportProfile "1" o-- "many" Vehicle : fleet_vehicles
```

**Diagram sources**
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:467-583](file://app/transport/models.py#L467-L583)

**Section sources**
- [models.py:589-800](file://app/transport/models.py#L589-L800)

### Ride Request Lifecycle
The ride request lifecycle spans quote binding, payment method eligibility, canonical location snapshots, service-area enforcement, matching window, and assignment.

Lifecycle stages:
- DRAFT/PENDING_PAYMENT: validated and priced.
- CONFIRMED: enters matching window; offers created for top-ranked candidates.
- ASSIGNED: driver claims via AssignmentService.
- DRIVER_EN_ROUTE -> PICKUP_ARRIVED -> IN_PROGRESS -> COMPLETED or DISPUTED.
- NO_MATCH: terminal matching failure; manual retry allowed.

```mermaid
stateDiagram-v2
[*] --> PENDING_PAYMENT
PENDING_PAYMENT --> CONFIRMED
CONFIRMED --> ASSIGNED
CONFIRMED --> NO_MATCH
ASSIGNED --> DRIVER_EN_ROUTE
DRIVER_EN_ROUTE --> PICKUP_ARRIVED
PICKUP_ARRIVED --> IN_PROGRESS
IN_PROGRESS --> COMPLETED
IN_PROGRESS --> DISPUTED
DISPUTED --> COMPLETED
NO_MATCH --> CONFIRMED
```

**Diagram sources**
- [booking_service.py:185-206](file://app/transport/services/booking_service.py#L185-L206)

**Section sources**
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)
- [booking_service.py:185-206](file://app/transport/services/booking_service.py#L185-L206)

### Matching Algorithm
Matching discovers an active candidate pool, applies geofencing, validates exact vehicle class and service eligibility, enforces passenger capacity, computes proximity-based scores, and creates transient offers. Terminal outcomes distinguish no supply versus all rejected.

Algorithm highlights:
- Pool discovery via availability service filtered by service type, passenger count, and zone.
- Geofencing excludes drivers outside supported areas.
- Exact assigned vehicle class must match requested class; profile-only promises do not qualify.
- Proximity bands add score; rating and acceptance rate contribute; estimated arrival derived from distance.
- Offer creation degrades safely; recovery beats rediscover.

```mermaid
flowchart TD
A["Start Matching"] --> B["Discover Candidate Pool"]
B --> C{"Geofencing Enabled?"}
C -- "Yes" --> D["Filter by Pickup Area"]
C -- "No" --> E["Keep Pool"]
D --> F["Validate Class/Service/Capacity"]
E --> F
F --> G["Compute Score<br/>Proximity + Rating + Acceptance"]
G --> H{"Score >= Threshold?"}
H -- "No" --> I["Exclude Candidate"]
H -- "Yes" --> J["Rank Candidates"]
J --> K["Create Transient Offers"]
K --> L["Notify Drivers (Fresh Only)"]
L --> M["Check Outcome<br/>Window/Pool Exhaustion"]
M --> N{"Terminal?"}
N -- "Yes" --> O["Mark NO_MATCH"]
N -- "No" --> P["Await Driver Decision"]
```

**Diagram sources**
- [matching_service.py:114-201](file://app/transport/services/matching_service.py#L114-L201)
- [matching_service.py:485-635](file://app/transport/services/matching_service.py#L485-L635)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)

**Section sources**
- [matching_service.py:114-201](file://app/transport/services/matching_service.py#L114-L201)
- [matching_service.py:485-635](file://app/transport/services/matching_service.py#L485-L635)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)

### Real-Time Tracking System
Tracking updates persist to Redis with TTL, update the database for drivers (and their current vehicle), append durable location observations, and publish best-effort realtime events. Rider tracking authorization ensures only owners or admins can observe assigned drivers during active assignment states.

Key behaviors:
- Validate latitude/longitude and optional telemetry (accuracy, speed, heading).
- Store canonical location in Redis and DB; propagate to current vehicle.
- Append LocationObservation row for durable history.
- Publish realtime event via Geo realtime layer.
- Rider tracking subject resolves allowed driver public reference based on booking state and ownership.

```mermaid
sequenceDiagram
participant Driver as "Driver App"
participant Track as "TrackingService"
participant Redis as "Redis"
participant DB as "Database"
participant GeoRT as "Geo Realtime"
Driver->>Track : update_location(driver_id, payload)
Track->>Track : validate coordinates
Track->>Redis : setex(location_key, ttl, json)
Track->>DB : update driver.last_location
Track->>DB : append LocationObservation
Track->>GeoRT : publish_location_event(...)
GeoRT-->>Track : best-effort result
Track-->>Driver : success
```

**Diagram sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [tracking_service.py:272-340](file://app/transport/services/tracking_service.py#L272-L340)
- [tracking_service.py:342-394](file://app/transport/services/tracking_service.py#L342-L394)

**Section sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [tracking_service.py:272-340](file://app/transport/services/tracking_service.py#L272-L340)
- [tracking_service.py:342-394](file://app/transport/services/tracking_service.py#L342-L394)

### Fare Calculation Engine
The canonical fare engine computes estimates and final fares using versioned tables. Estimates include base fare, distance charge, class multiplier, and surge multiplier; finals apply tolls/parking and promotions, floored at the configured minimum. Surge uses server-local clock hours; distance is caller-supplied kilometers.

Engine responsibilities:
- Resolve effective fare tables by version and effective time.
- Validate operator-supplied table shapes.
- Compute estimate inputs and breakdown.
- Compute final price with floor enforcement.

```mermaid
flowchart TD
A["Inputs: service_type, vehicle_class, distance_km, quoted_at"] --> B["Resolve Tables (version, effective_from)"]
B --> C["Base Fare Lookup"]
B --> D["Class Multiplier Lookup"]
B --> E["Distance Rate per KM"]
B --> F["Peak Hours & Surge Multiplier"]
C --> G["Subtotal = Base + Distance Charge"]
D --> H["Total = Subtotal * Class Multiplier * Surge"]
E --> G
F --> H
H --> I["Return Estimate with Breakdown"]
```

**Diagram sources**
- [fare_service.py:371-424](file://app/transport/services/fare_service.py#L371-L424)
- [fare_service.py:215-238](file://app/transport/services/fare_service.py#L215-L238)
- [fare_service.py:289-355](file://app/transport/services/fare_service.py#L289-L355)

**Section sources**
- [fare_service.py:1-473](file://app/transport/services/fare_service.py#L1-L473)

### Integration Points
- Wallet: Non-cash payment methods are checked against the exact server-signed road-distance fare and its authoritative currency before booking creation.
- Notifications: Fresh offers trigger driver notifications; failures degrade without undoing dispatch work.
- Geo: Routing and mapping provide distance/duration used by quotes; service-area policy gates trips; realtime publishes location events.

Examples:
- Driver onboarding: validate identity, sanitize input, enforce operating country, create intent, encrypt sensitive fields, create profile, set initial online/available state.
- Vehicle registration: validate owner type, ensure unique plate, set insurance/inspection fields, mark availability.
- Ride booking: validate schema, resolve canonical locations, enforce service area, load signed quote, compute estimate, verify payment method, create booking, enter matching window.
- Fleet management: list/count org vehicles and drivers, filter by availability and status.

**Section sources**
- [provider_service.py:669-800](file://app/transport/services/provider_service.py#L669-L800)
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)
- [matching_service.py:743-779](file://app/transport/services/matching_service.py#L743-L779)
- [tracking_service.py:162-178](file://app/transport/services/tracking_service.py#L162-L178)

## Dependency Analysis
Transport depends on:
- Geo services for geocoding, service-area policy, routing measurements, and realtime publication.
- Wallet for payment method eligibility and future payment processing.
- Notifications for driver offer notifications.
- Auth/context for workspace switching and role checks.

Coupling patterns:
- Services use singleton getters and module-level locks where needed.
- Matching delegates offer creation and claim to dedicated services.
- Tracking integrates with Redis and Geo realtime best-effort.

```mermaid
graph LR
BS["BookingService"] --> MS["MatchingService"]
BS --> FS["FareService"]
BS --> GEO["Geo Services"]
BS --> WALLET["Wallet"]
MS --> OFFER["OfferService"]
MS --> NOTIF["Notifications"]
TS["TrackingService"] --> GEO
R["Routes"] --> BS
R --> MS
R --> FS
R --> PS["ProviderService"]
R --> TS
```

**Diagram sources**
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [routes.py:1-100](file://app/transport/routes.py#L1-L100)

**Section sources**
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)
- [matching_service.py:280-373](file://app/transport/services/matching_service.py#L280-L373)
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [routes.py:1-100](file://app/transport/routes.py#L1-L100)

## Performance Considerations
- Matching uses a bounded pool size and configurable window; ranking avoids repeated SQL by reusing the candidate snapshot.
- Tracking stores locations in Redis with TTL and falls back to DB reads; durable observations are appended per update.
- Fare tables support versioned configuration; unknown/invalid configs fail closed to audited defaults.
- Routes return JSON for AJAX clients and paginate results consistently.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- No available drivers: check service area policy, driver online/availability, vehicle class/service eligibility, and passenger capacity.
- Matching terminal outcomes: inspect offer attempts and declined counts; pool exhaustion triggers all_rejected immediately; window expiry triggers no_supply if zero offers were ever created.
- Fare mismatch: ensure the client submits the exact signed quote token and confirmed amount; currency must match the quote’s currency.
- Tracking gaps: verify Redis availability, canonical location keys, and that the driver has a valid driver_code for channel resolution.
- Payment method errors: confirm the selected method is ready for the exact server-signed fare and currency.

**Section sources**
- [matching_service.py:396-482](file://app/transport/services/matching_service.py#L396-L482)
- [booking_service.py:573-643](file://app/transport/services/booking_service.py#L573-L643)
- [tracking_service.py:210-270](file://app/transport/services/tracking_service.py#L210-L270)

## Conclusion
The Transport domain provides a cohesive, production-ready foundation for fleet operations and real-time journey booking. Drivers and vehicles are modeled with compliance, maintenance, and availability controls. Bookings bind signed quotes, enforce service-area policy, and enter a deterministic matching process that considers proximity, availability, ratings, and capacity. The canonical fare engine guarantees consistency between preview and final pricing. Tracking integrates Redis and Geo realtime for live updates while preserving durable history. Integrations with Wallet and Notifications complete the end-to-end flow, and workspace activation separates participation from go-live eligibility.