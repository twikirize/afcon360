# Driver & Vehicle Management

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [routes.py](file://app/transport/api/routes.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [go_live_service.py](file://app/transport/services/go_live_service.py)
- [onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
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
This document explains the Driver and Vehicle Management capabilities within the Transport domain. It covers the DriverProfile and Vehicle models, driver onboarding workflows, vehicle registration and compliance checks, availability and location tracking, API endpoints for CRUD and verification, rating and performance metrics, deactivation procedures, and integrations with Identity and Wallet systems. The goal is to provide a clear, code-grounded reference for developers and operators.

## Project Structure
The transport module organizes domain logic under app/transport:
- Models define entities such as DriverProfile, Vehicle, Booking, RideRequest, SearchCycle, OfferAttempt, and history tables.
- API routes expose REST endpoints for drivers and vehicles.
- Services implement business rules for provider onboarding, vehicle creation, status updates, and go-live readiness.
- Auth onboarding routes drive the multi-step driver registration flow.
- Mobile API exposes driver workspace summaries including operational preferences and compliance flags.
- Wallet API provides balance and account endpoints used by payment flows.

```mermaid
graph TB
subgraph "Transport Domain"
M["Models<br/>DriverProfile, Vehicle, Booking"]
DR["Driver Routes<br/>CRUD, Verification, Location"]
VR["Vehicle Routes<br/>List, Register, Detail"]
PS["Provider Service<br/>Onboarding, Vehicle Creation"]
GL["Go-Live Service<br/>Readiness Checks"]
end
subgraph "Auth & Identity"
OB["Onboarding Routes<br/>Multi-step Registration"]
MA["Mobile API<br/>Driver Workspace Summary"]
end
subgraph "Wallet"
WA["Wallet API<br/>Balance & Account"]
end
OB --> PS
PS --> M
DR --> M
VR --> M
GL --> M
MA --> M
WA -.-> M
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)
- [onboarding_routes.py:293-373](file://app/auth/onboarding_routes.py#L293-L373)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)
- [wallet_api.py:514-534](file://app/wallet/api/wallet_api.py#L514-L534)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)
- [onboarding_routes.py:293-373](file://app/auth/onboarding_routes.py#L293-L373)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)
- [wallet_api.py:514-534](file://app/wallet/api/wallet_api.py#L514-L534)

## Core Components
- DriverProfile: Encapsulates identity linkage, KYC and verification tiers, license validation, police clearance, performance metrics, ratings, operational zones, online/availability state, location tracking, and relationships to vehicles and bookings.
- Vehicle: Captures ownership, identification (plate/VIN), specifications (make/model/year/class/capacity), insurance and inspection records, maintenance state, QR/verification codes, current assignment, and relationships to drivers and bookings.
- DriverVehicleHistory: Tracks driver-vehicle assignments over time, including reasons and replacement scenarios.
- Booking, RideRequest, SearchCycle, OfferAttempt: Provide booking lifecycle context relevant to driver assignment and matching.

Key responsibilities:
- DriverProfile tracks verification tier, compliance status, license and police clearance flags, reliability/safety scores, acceptance/cancellation rates, average rating, and operational settings.
- Vehicle stores specs, insurance and roadworthiness dates, maintenance schedule, tracking flags, and current assignment via history.

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:862-904](file://app/transport/models.py#L862-L904)
- [models.py:910-1285](file://app/transport/models.py#L910-L1285)

## Architecture Overview
The system separates concerns across models, API routes, and services:
- API routes handle HTTP requests, input validation, authorization, and serialization.
- Services enforce business rules, encryption, feature flags, and cross-entity operations.
- Models encode schema, constraints, indexes, and relationships.
- Go-live service computes readiness based on profile, KYC, compliance, license validity, and vehicle requirements.
- Onboarding routes orchestrate multi-step registration and commit driver profiles.
- Mobile API returns driver workspace summary including verification and operational preferences.
- Wallet API supports payment-related endpoints consumed by transport flows.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "API Routes"
participant Service as "Provider Service"
participant Model as "Models"
participant GoLive as "Go-Live Service"
Client->>Routes : POST /drivers (register)
Routes->>Service : create_driver_profile(data)
Service->>Model : DriverProfile(...)
Service->>Model : Vehicle(...)
Client->>Routes : GET /drivers/ : id/go-live-status
Routes->>GoLive : compute_readiness(driver_id)
GoLive-->>Routes : checklist {ready, checks}
Routes-->>Client : JSON response
```

**Diagram sources**
- [driver_routes.py:153-252](file://app/transport/api/driver_routes.py#L153-L252)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [provider_service.py:897-944](file://app/transport/services/provider_service.py#L897-L944)
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)

## Detailed Component Analysis

### DriverProfile Model
- Identity and verification:
  - Links to System User Account via user_id.
  - verification_tier and compliance_status track KYC and approval state.
  - license_number_encrypted with encrypt/decrypt helpers; license_verified and expiry tracked.
  - police_clearance_verified and background_check_reference stored.
- Performance and ratings:
  - reliability_score, safety_score, acceptance_rate, cancellation_rate.
  - average_rating, total_ratings, rating_distribution JSONB.
- Operational state:
  - is_online, is_available, last_seen_at, last_location, location_updated_at.
  - auto_accept_bookings, max_concurrent_bookings.
- Capabilities and zones:
  - languages_spoken, vehicle_classes, service_types, operational_zones, preferred_zones, blacklisted_zones.
  - max_passenger_capacity, max_luggage_capacity.
- Relationships:
  - owned_vehicles, driving_history, vehicles (via history), organisations, marketplace_applications, approved_applications, vehicle_contracts.
  - current_assignment and current_vehicle properties filter active, non-deleted rows.

```mermaid
classDiagram
class DriverProfile {
+BigInteger user_id
+String driver_code
+Enum verification_tier
+Enum compliance_status
+Text license_number_encrypted
+Boolean license_verified
+DateTime license_expiry
+Boolean police_clearance_verified
+Integer reliability_score
+Integer safety_score
+Numeric average_rating
+Boolean is_online
+Boolean is_available
+JSONB last_location
+current_assignment()
+current_vehicle()
}
class Vehicle {
+String license_plate
+String make
+String model
+Integer year
+Enum vehicle_class
+Integer passenger_capacity
+Boolean insurance_verified
+DateTime insurance_expiry
+String status
+current_driver()
+current_booking()
}
class DriverVehicleHistory {
+BigInteger driver_id
+BigInteger vehicle_id
+DateTime started_at
+DateTime ended_at
+String assignment_reason
}
DriverProfile "1" o-- "*" Vehicle : "owned_vehicles"
DriverProfile "1" o-- "*" DriverVehicleHistory : "driving_history"
Vehicle "1" o-- "*" DriverVehicleHistory : "driving_history"
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [models.py:862-904](file://app/transport/models.py#L862-L904)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)

### Vehicle Model
- Identification and ownership:
  - owner_type, owner_id, license_plate unique, vin_number, registration_number.
- Specifications:
  - make, model, year, color, vehicle_type, vehicle_class.
  - passenger_capacity, luggage_capacity, luggage_space_cubic_meters.
- Compliance and insurance:
  - insurance_policy_number, insurance_provider, insurance_verified, insurance_expiry.
  - roadworthiness_certificate, roadworthiness_expiry, last_inspection_date, next_inspection_due.
- Maintenance:
  - odometer_reading_km, last_service_km, next_service_km, last_service_date, next_service_date, maintenance_status.
- Tracking and verification:
  - current_location JSONB, last_location_update, is_trackable, tracking_device_id.
  - qr_code_hash, verification_code.
- Status and assignment:
  - status, is_available, is_reserved, current_booking_id.
  - current_assignment and current_driver properties.

```mermaid
flowchart TD
Start(["Register Vehicle"]) --> Validate["Validate required fields<br/>license_plate, make, model, year,<br/>vehicle_type, vehicle_class, passenger_capacity"]
Validate --> Sanitize["Normalize aliases<br/>plate_number/license_plate,<br/>capacity/passenger_capacity"]
Sanitize --> Create["Create Vehicle row<br/>generate_qr_code(), verification_code"]
Create --> Store["Persist and return vehicle"]
Store --> End(["Done"])
```

**Diagram sources**
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [provider_service.py:897-944](file://app/transport/services/provider_service.py#L897-L944)

**Section sources**
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [provider_service.py:897-944](file://app/transport/services/provider_service.py#L897-L944)

### Driver Onboarding Workflow
- Multi-step onboarding collects personal details, license upload, operating country, and commits a DriverProfile.
- After submission, the user is switched into the Driver Workspace context; go-live capability gates are enforced later when going online.
- Errors map to specific guidance (KYC, email/phone verification, age eligibility).

```mermaid
sequenceDiagram
participant Rider as "Rider App"
participant Onboard as "Onboarding Routes"
participant Profile as "DriverProfile"
participant WS as "Workspace Context"
Rider->>Onboard : Step 1..N form submissions
Onboard->>Profile : _commit_driver_onboarding(user, data)
Profile-->>Onboard : DriverProfile created
Onboard->>WS : switch_context(type="driver", public_id=...)
Onboard-->>Rider : Redirect to driver dashboard
```

**Diagram sources**
- [onboarding_routes.py:293-373](file://app/auth/onboarding_routes.py#L293-L373)
- [onboarding_routes.py:419-450](file://app/auth/onboarding_routes.py#L419-L450)

**Section sources**
- [onboarding_routes.py:293-373](file://app/auth/onboarding_routes.py#L293-L373)
- [onboarding_routes.py:419-450](file://app/auth/onboarding_routes.py#L419-L450)

### Vehicle Registration and Compliance
- Registration validates required fields, normalizes aliases, generates QR hash and verification code, and persists the vehicle.
- Insurance verification can be toggled via feature flags; temporary plates are generated if missing.
- Update endpoint preserves sensitive state while allowing specification edits.

**Section sources**
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [provider_service.py:897-944](file://app/transport/services/provider_service.py#L897-L944)
- [provider_service.py:1725-1752](file://app/transport/services/provider_service.py#L1725-L1752)

### Driver Availability, Shift Scheduling, and Location Tracking
- Availability:
  - is_online and is_available flags; cannot be online without being available.
  - Last seen timestamp and location update endpoint validate coordinates and reject offline updates.
- Shift scheduling:
  - Assignment history tracks shift_start, breakdown_replacement, reassignment, ownership_change with authorized_by and notes.
- Location tracking:
  - Driver.update_location validates coordinates and persists last_location and location_updated_at.
  - Vehicle.current_location and last_location_update support vehicle-level tracking.

```mermaid
flowchart TD
A["POST /drivers/:id/location"] --> B{"Driver online?"}
B -- No --> E["Reject: offline"]
B -- Yes --> C["Validate lat/lng range"]
C --> D["Update last_location and location_updated_at"]
D --> F["Return success"]
```

**Diagram sources**
- [driver_routes.py:426-500](file://app/transport/api/driver_routes.py#L426-L500)
- [models.py:431-444](file://app/transport/models.py#L431-L444)

**Section sources**
- [driver_routes.py:426-500](file://app/transport/api/driver_routes.py#L426-L500)
- [models.py:431-444](file://app/transport/models.py#L431-L444)
- [models.py:862-904](file://app/transport/models.py#L862-L904)

### API Endpoints for Drivers and Vehicles
- Drivers:
  - List/Filter/Sort/Paginate: GET /api/transport/drivers
  - Create: POST /api/transport/drivers
  - Detail: GET/PUT/DELETE /api/transport/drivers/:id
  - Verification actions: POST /api/transport/drivers/:id/verification
  - Location: GET/POST /api/transport/drivers/:id/location
  - Go-live status: GET /api/transport/drivers/:id/go-live-status
  - Admin online override: POST /api/transport/drivers/:driver_code/admin-online-override
  - Vehicle switch (self-service): POST /api/transport/drivers/:driver_id/vehicles/switch
- Vehicles:
  - List/Filter/Sort/Paginate: GET /api/transport/vehicles
  - Register: POST /api/transport/vehicles
  - Detail: GET/PUT/DELETE /api/transport/vehicles/:vehicle_id
  - Maintenance: GET/POST /api/transport/vehicles/:vehicle_id/maintenance
  - Assignment: POST /api/transport/vehicles/:vehicle_id/assign
  - Contract request: POST /api/transport/vehicles/:vehicle_id/request-contract
  - Contract acceptance: POST /api/transport/contracts/:contract_id/accept

**Section sources**
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [driver_routes.py:255-357](file://app/transport/api/driver_routes.py#L255-L357)
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)
- [driver_routes.py:426-500](file://app/transport/api/driver_routes.py#L426-L500)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [routes.py:160-181](file://app/transport/api/routes.py#L160-L181)

### Verification Workflows and Go-Live Readiness
- Verification actions include verifying license, police clearance, updating verification tier, and updating compliance status.
- Go-live readiness checks evaluate:
  - Active driver profile
  - Identity verification (KYC)
  - Not suspended or blocked
  - Compliance approval
  - Valid license (present and not expired)
  - Vehicle requirement based on operating mode

```mermaid
flowchart TD
Start(["Compute Go-Live Readiness"]) --> Profile["Check active profile"]
Profile --> KYC["Check KYC verified"]
KYC --> Blocked["Check not suspended/blocked"]
Blocked --> Approval["Check compliance approved"]
Approval --> License["Check license present and not expired"]
License --> Vehicle["Check vehicle requirement"]
Vehicle --> Result{"All required checks pass?"}
Result -- Yes --> Ready["Ready = true"]
Result -- No --> NotReady["Ready = false with hints"]
```

**Diagram sources**
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)
- [go_live_service.py:190-227](file://app/transport/services/go_live_service.py#L190-L227)

**Section sources**
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)
- [go_live_service.py:190-227](file://app/transport/services/go_live_service.py#L190-L227)

### Driver Rating Systems and Performance Metrics
- Metrics tracked:
  - reliability_score, safety_score, acceptance_rate, cancellation_rate.
  - average_rating, total_ratings, rating_distribution.
- Trip statistics:
  - total_trips, completed_trips, total_duration_minutes, total_distance_km.
- Earnings and financials:
  - wallet_balance, total_earnings, commission_rate.

These fields are exposed through driver detail responses and used in dashboards and analytics.

**Section sources**
- [models.py:248-290](file://app/transport/models.py#L248-L290)
- [driver_routes.py:255-296](file://app/transport/api/driver_routes.py#L255-L296)

### Deactivation Procedures
- Soft delete sets is_deleted and clears online/available flags.
- Compliance suspension/activation toggles compliance_status.
- Admin online override allows bypassing certain gates with auditability; disabled override forces offline when no longer eligible.

**Section sources**
- [driver_routes.py:337-357](file://app/transport/api/driver_routes.py#L337-L357)
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)
- [routes.py:166-172](file://app/transport/api/routes.py#L166-L172)

### Integration with Identity and Wallet Systems
- Identity:
  - DriverProfile.user_id links to System User Account.
  - Onboarding switches context into Driver Workspace after successful submission.
  - Mobile API returns verification tier, compliance status, and operational preferences.
- Wallet:
  - Booking.wallet_transaction_id and wallet_balance_used link payments to bookings.
  - Wallet API exposes balance and account endpoints for payment processing.

```mermaid
graph LR
U["User (Identity)"] --> DP["DriverProfile.user_id"]
DP --> B["Booking.wallet_transaction_id"]
B -.-> W["Wallet API /me"]
```

**Diagram sources**
- [models.py:218-220](file://app/transport/models.py#L218-L220)
- [models.py:1093-1096](file://app/transport/models.py#L1093-L1096)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)
- [wallet_api.py:514-534](file://app/wallet/api/wallet_api.py#L514-L534)

**Section sources**
- [models.py:218-220](file://app/transport/models.py#L218-L220)
- [models.py:1093-1096](file://app/transport/models.py#L1093-L1096)
- [onboarding_routes.py:293-373](file://app/auth/onboarding_routes.py#L293-L373)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)
- [wallet_api.py:514-534](file://app/wallet/api/wallet_api.py#L514-L534)

## Dependency Analysis
- DriverProfile depends on:
  - User (identity), Vehicle (ownership/history), OrganisationTransportProfile (membership), Booking (assignments).
- Vehicle depends on:
  - DriverProfile (ownership/history), Booking (assignment), OrganisationTransportProfile (fleet ownership).
- Services depend on:
  - SettingsService for feature flags (insurance verification, data encryption).
  - Validation utilities for driver/vehicle registration.
- API routes depend on:
  - Authorization decorators (admin_required, transport_admin_required).
  - Helper utilities for pagination, filtering, sorting.

```mermaid
graph TD
DP["DriverProfile"] --> U["User"]
DP --> V["Vehicle"]
DP --> O["OrganisationTransportProfile"]
DP --> B["Booking"]
V --> DP
V --> B
PS["Provider Service"] --> SS["SettingsService"]
DR["Driver Routes"] --> AUTH["Auth Decorators"]
VR["Vehicle Routes"] --> UTILS["Helpers"]
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-800](file://app/transport/models.py#L589-L800)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [driver_routes.py:83-252](file://app/transport/api/driver_routes.py#L83-L252)
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)

## Performance Considerations
- Indexes:
  - DriverProfile: composite indexes on verification_tier/compliance_status/is_deleted, online/availability/last_seen_at, partial indexes for deleted/non-deleted rows.
  - Vehicle: indexes on license_plate, owner_type/owner_id, status/is_available/is_deleted, vehicle_class/status, current_location.
  - Booking: indexes on user_id/created_at, provider_type/provider_id/status, status/created_at, pickup_time/created_at, booking_reference, event_id/created_at, pickup/dropoff points, idempotency_key, ride_request_id/search_cycle_id.
- Constraints:
  - Check constraints enforce score ranges, capacity bounds, price positivity, valid statuses, and no_match reason conditions.
- Serialization:
  - Exclude sensitive fields like license_number_encrypted from responses.
- Queries:
  - Use viewonly relationships and filtered properties (current_assignment, current_vehicle, current_driver) to avoid unnecessary joins.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Driver cannot go online:
  - Ensure KYC verified, compliance approved, license present and not expired, and vehicle requirement met per go-live checks.
- Location updates rejected:
  - Verify driver is online; ensure latitude/longitude are numeric and within valid ranges.
- Vehicle registration fails:
  - Confirm required fields are present; normalize aliases; check duplicate license plate.
- Verification action errors:
  - Validate enum values for verification_tier and compliance_status; use server-side actor identity for verification_by.

**Section sources**
- [go_live_service.py:161-192](file://app/transport/services/go_live_service.py#L161-L192)
- [driver_routes.py:426-500](file://app/transport/api/driver_routes.py#L426-L500)
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)

## Conclusion
The Driver and Vehicle Management subsystem provides robust models, APIs, and services to manage driver verification, vehicle registration, operational state, and compliance. Go-live readiness ensures drivers meet all requirements before accepting rides. Integrations with Identity and Wallet systems enable secure user linking and payment processing. Proper indexing, constraints, and validation maintain data integrity and performance at scale.

[No sources needed since this section summarizes without analyzing specific files]