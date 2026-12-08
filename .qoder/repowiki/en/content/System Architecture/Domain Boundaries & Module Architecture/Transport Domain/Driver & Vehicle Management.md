# Driver & Vehicle Management

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [kyc_models.py](file://app/kyc/models.py)
- [profile_models.py](file://app/profile/models.py)
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md)
- [test_driver_workspace_activation.py](file://tests/test_driver_workspace_activation.py)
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
This document explains the Driver and Vehicle Management subsystem for AFCON360 transport operations. It covers driver onboarding, profile management, KYC verification, license validation, background checks, workspace activation, vehicle registration, insurance validation, maintenance scheduling, operational status tracking, availability management, shift scheduling, and performance metrics. The provider service layer orchestrates lifecycle operations, document uploads, and compliance checks. Examples are provided as code paths and references to source files rather than inline code snippets.

## Project Structure
The relevant implementation spans:
- Transport models for drivers, vehicles, and relationships
- Provider service for driver and vehicle lifecycle operations
- API routes for driver and vehicle endpoints
- KYC and profile models for identity and verification data
- Documentation and tests that define onboarding contracts and workspace activation behavior

```mermaid
graph TB
subgraph "Transport Module"
M["Models<br/>DriverProfile, Vehicle"]
S["Provider Service<br/>Lifecycle & Compliance"]
DR["Driver Routes<br/>API Endpoints"]
VR["Vehicle Routes<br/>API Endpoints"]
end
subgraph "Identity & Verification"
P["UserProfile<br/>Personal & KYC fields"]
K["KycRecord<br/>Verification records"]
end
subgraph "Docs & Tests"
D["Onboarding Contract"]
T["Workspace Activation Tests"]
end
DR --> S
VR --> S
S --> M
S --> K
S --> P
D --> DR
T --> DR
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [vehicle_routes.py:64-487](file://app/transport/api/vehicle_routes.py#L64-L487)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)
- [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [vehicle_routes.py:64-487](file://app/transport/api/vehicle_routes.py#L64-L487)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)
- [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)

## Core Components
- DriverProfile: Captures driver identity, KYC tier, compliance status, license details, background checks, performance metrics, operational zones, online/availability state, training flags, emergency contact, and relationships to vehicles and organizations. Includes encrypted license storage, full-text search vector, and computed properties for current assignment and current vehicle.
- Vehicle: Captures ownership (driver or organization), identification, specifications, capacity, insurance and roadworthiness, features, location tracking, safety verification codes, maintenance schedule, operational status, and relationships to drivers through history and marketplace listings.
- KycRecord: Stores verification records with generic categorization, document URLs, selfie, address, verification workflow, risk scoring, AML/PEP/sanctions screening flags, and compliance integration fields.
- UserProfile: Authoritative personal and KYC information store with immutability enforcement after verification, completion percentage, and safe serialization.

Key responsibilities:
- Driver onboarding and workspace activation gate by KYC tier and compliance status
- License validation and encryption at rest
- Background check status tracking
- Vehicle registration with insurance and inspection dates
- Maintenance scheduling via odometer and date-based thresholds
- Operational status and availability toggles
- Performance metrics and ratings aggregation

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)

## Architecture Overview
The system uses a layered approach:
- API routes expose REST endpoints for driver and vehicle operations
- Provider service encapsulates business logic for lifecycle, document handling, and compliance checks
- Models enforce schema constraints, indexes, and computed properties
- KYC and profile models provide identity and verification context
- Onboarding contract defines KYC thresholds and go-live gates
- Tests validate workspace activation and session context transitions

```mermaid
sequenceDiagram
participant Client as "Client App"
participant DriverRoutes as "DriverRoutes"
participant ProviderService as "ProviderService"
participant Models as "Transport Models"
participant KYC as "KYC Records"
participant Profile as "UserProfile"
Client->>DriverRoutes : POST /drivers/onboard
DriverRoutes->>ProviderService : create_driver_profile(data)
ProviderService->>Models : Create DriverProfile
ProviderService->>KYC : Check verification tier
ProviderService->>Profile : Read canonical fields
ProviderService-->>DriverRoutes : DriverProfile created
DriverRoutes-->>Client : 201 Created + redirect to dashboard
Note over Client,Profile : Workspace activation depends on KYC tier and compliance status
```

**Diagram sources**
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)
- [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)

## Detailed Component Analysis

### DriverProfile Model
- Identity and verification: user_id, driver_code, verification_tier, compliance_status, license_number_encrypted, license_verified, police_clearance_verified, background_check fields
- Performance and ratings: reliability_score, safety_score, acceptance_rate, cancellation_rate, average_rating, total_ratings, rating_distribution
- Trip statistics: total_trips, completed_trips, total_duration_minutes, total_distance_km
- Capabilities and preferences: languages_spoken, vehicle_classes, service_types, operational_zones, preferred_zones, blacklisted_zones, max_passenger_capacity, max_luggage_capacity
- Operational settings: is_online, is_available, last_seen_at, last_location, auto_accept_bookings, max_concurrent_bookings
- Financial: wallet_balance, total_earnings, commission_rate
- Compliance flags: requires_retraining, last_training_date, next_training_due
- Emergency contact: name, phone, relationship
- Relationships: user, owned_vehicles, driving_history, vehicles (via history), organisations, marketplace_applications, approved_applications, vehicle_contracts
- Computed properties: current_assignment, current_vehicle, is_fully_verified, license_number (decryptor)
- Indexes: composite and partial indexes for performance and filtering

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
+String background_check_status
+Integer reliability_score
+Integer safety_score
+Numeric acceptance_rate
+Numeric cancellation_rate
+Integer total_trips
+Integer completed_trips
+Numeric average_rating
+JSONB languages_spoken
+JSONB vehicle_classes
+JSONB service_types
+JSONB operational_zones
+Boolean is_online
+Boolean is_available
+DateTime last_seen_at
+JSONB last_location
+Boolean requires_retraining
+DateTime last_training_date
+DateTime next_training_due
+current_assignment()
+current_vehicle()
+is_fully_verified()
+license_number
}
class Vehicle {
+String owner_type
+BigInteger owner_id
+String license_plate
+String vin_number
+String make
+String model
+Integer year
+Enum vehicle_class
+Integer passenger_capacity
+Boolean insurance_verified
+DateTime insurance_expiry
+DateTime last_inspection_date
+DateTime next_inspection_due
+Integer odometer_reading_km
+String maintenance_status
+String status
+Boolean is_available
+current_assignment()
+current_driver()
}
class KycRecord {
+BigInteger user_id
+String record_type
+String id_number
+String document_url
+String selfie_url
+String status
+DateTime verified_at
+Integer verification_score
+Float enhanced_risk_score
+Boolean aml_screened
+Boolean pep_screened
+Boolean sanctions_screened
}
class UserProfile {
+String user_id
+String full_name
+Date date_of_birth
+Enum gender
+String nationality
+String address
+String city
+String country
+String phone_number
+String email
+Enum verification_status
+Enum kyc_level
+Boolean email_verified
+Boolean phone_verified
+Boolean profile_completed
}
DriverProfile "1" o-- "*" Vehicle : "owned_vehicles"
DriverProfile "1" o-- "*" KycRecord : "verification records"
DriverProfile "1" o-- "1" UserProfile : "identity link"
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)

### Vehicle Model
- Ownership: owner_type, owner_id; supports driver-owned and organization-owned fleets
- Identification: license_plate, vin_number, registration_number
- Specifications: make, model, year, color, vehicle_type, vehicle_class
- Capacity: passenger_capacity, max_passenger_capacity, luggage_capacity, luggage_space_cubic_meters
- Compliance: insurance_policy_number, insurance_provider, insurance_verified, insurance_expiry, coverage amount; roadworthiness_certificate, roadworthiness_expiry, last_inspection_date, next_inspection_due
- Features: JSONB features, accessibility_features, safety_features
- Tracking: current_location (JSONB), last_location_update, is_trackable, tracking_device_id
- Safety: qr_code_hash, verification_code
- Maintenance: odometer_reading_km, last_service_km, next_service_km, last_service_date, next_service_date, maintenance_status
- Status: status, is_available, is_reserved, current_booking_id
- Images and documents: photo_urls, document_urls (insurance, registration, inspection)
- Relationships: owner_driver, organisation_owner, driving_history, drivers (via history), marketplace_listing
- Computed properties: current_assignment, current_driver, generate_qr_code, validate_location

```mermaid
flowchart TD
Start(["Vehicle Registration"]) --> ValidateSpecs["Validate make/model/year/class/capacity"]
ValidateSpecs --> InsuranceCheck{"Insurance verified?"}
InsuranceCheck --> |No| RequireUpload["Require insurance document upload"]
InsuranceCheck --> |Yes| InspectionCheck{"Inspection due?"}
InspectionCheck --> |Yes| ScheduleInspection["Schedule inspection and set next_inspection_due"]
InspectionCheck --> |No| SetStatus["Set status=active and is_available=true"]
SetStatus --> Save["Persist Vehicle row"]
Save --> End(["Registration Complete"])
RequireUpload --> End
ScheduleInspection --> Save
```

**Diagram sources**
- [models.py:589-798](file://app/transport/models.py#L589-L798)

**Section sources**
- [models.py:589-798](file://app/transport/models.py#L589-L798)

### Provider Service Layer
Responsibilities:
- Driver profile creation with sanitized inputs
- License number encryption when feature enabled
- Auto-approval logic based on license and police clearance requirements
- Setting verification_tier and compliance_status
- Populating capabilities and operational preferences
- Orchestrating document uploads and compliance checks
- Managing driver and vehicle lifecycle transitions

Example path:
- Driver profile creation flow: sanitize input, encrypt license if enabled, create DriverProfile with appropriate tiers and statuses, populate languages and vehicle classes, persist and return.

**Section sources**
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)

### Driver Onboarding Workflow
Contract highlights:
- KYC consumes NIN from canonical profile when available; otherwise collects once
- Driver vehicle registration uses Tier-2 KYC threshold aligned with Driver Go-Live
- Non-driver personal vehicle registration retains Tier-3 threshold
- Existing KYC/go-live controls remain authoritative; fail closed without mock results
- No database schema change required

Steps:
1. Application submission and KYC initiation
2. Identity verification using NIN and supporting documents
3. License validation and police clearance checks
4. Training completion and retraining flags
5. Workspace activation upon meeting Tier-2 requirements
6. Redirect to driver dashboard with active driver context

```mermaid
sequenceDiagram
participant Driver as "Driver"
participant Routes as "DriverRoutes"
participant Provider as "ProviderService"
participant KYC as "KycRecord"
participant Profile as "UserProfile"
participant DB as "Database"
Driver->>Routes : Submit application
Routes->>Provider : Validate and create profile
Provider->>KYC : Initiate Tier-2 verification
Provider->>Profile : Read canonical NIN
KYC-->>Provider : Verification result
Provider->>DB : Persist DriverProfile
Provider-->>Routes : Profile created
Routes-->>Driver : Redirect to driver-dashboard (if verified)
```

**Diagram sources**
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)

**Section sources**
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)

### Vehicle Registration Processes
- Collect vehicle specs and capacity
- Validate insurance policy and expiry
- Record inspection dates and schedule next inspection
- Assign QR code hash and verification code
- Set operational status and availability
- Link to driver via history assignment when assigned

Operational status management:
- status: active/inactive/maintenance/etc.
- is_available: toggle for fleet dispatch
- is_reserved: booking linkage
- current_booking_id: transient reference during assignment

Maintenance schedules:
- Odometer-based thresholds (last_service_km, next_service_km)
- Date-based thresholds (last_service_date, next_service_date)
- maintenance_status reflects current condition

**Section sources**
- [models.py:589-798](file://app/transport/models.py#L589-L798)

### Fleet Assignment Procedures
- Driver assigns to vehicle via history entry with started_at and ended_at
- Current assignment resolved by querying non-ended, non-deleted history rows
- Vehicle’s current_driver derived similarly
- Marketplace listing optional for public visibility

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)

### Driver Availability Management and Shift Scheduling
- is_online and is_available booleans control dispatch eligibility
- last_seen_at tracks recency of activity
- last_location JSONB stores coordinates and accuracy
- auto_accept_bookings and max_concurrent_bookings configure acceptance behavior
- Dashboard service methods compute online status and availability for UI

Shift scheduling:
- Preferred and operational zones influence matching
- Service types and vehicle classes determine eligible requests
- Reliability and safety scores affect prioritization

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)

### Performance Metrics Tracking
- Aggregated metrics: total_trips, completed_trips, total_duration_minutes, total_distance_km
- Ratings: average_rating, total_ratings, rating_distribution
- Acceptance and cancellation rates
- Reliability and safety scores used in matching and ranking

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)

### API Endpoints Overview
Driver endpoints:
- List, detail, verification, location, CSRF token, history, trip routes, offers, status, vehicle switch, admin override

Vehicle endpoints:
- List, detail, maintenance, assignment, contract request

These endpoints delegate to the provider service for business logic and persistence.

**Section sources**
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [vehicle_routes.py:64-487](file://app/transport/api/vehicle_routes.py#L64-L487)

## Dependency Analysis
- DriverProfile depends on User (system account), KycRecord (verification), and Vehicle (ownership/history)
- Vehicle depends on DriverProfile (owner) and OrganisationTransportProfile (fleet owner)
- Provider service depends on models, KYC records, and profile data
- API routes depend on provider service and models

```mermaid
graph LR
DR["DriverRoutes"] --> PS["ProviderService"]
VR["VehicleRoutes"] --> PS
PS --> DP["DriverProfile"]
PS --> V["Vehicle"]
PS --> KR["KycRecord"]
PS --> UP["UserProfile"]
DP --> V
V --> DP
```

**Diagram sources**
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [vehicle_routes.py:64-487](file://app/transport/api/vehicle_routes.py#L64-L487)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)

**Section sources**
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [vehicle_routes.py:64-487](file://app/transport/api/vehicle_routes.py#L64-L487)
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [profile_models.py:36-331](file://app/profile/models.py#L36-L331)

## Performance Considerations
- Composite and partial indexes on driver_profiles and transport_vehicles optimize common queries (status, availability, zone filters)
- Full-text search vector on driver_code and license_number supports efficient lookup
- JSONB fields for locations, features, and metadata reduce normalization overhead but require careful indexing strategies
- Encrypted license storage adds minimal overhead; ensure encryption keys are managed securely
- Avoid N+1 queries when loading current assignments; use eager loading where possible
- Use read-only viewonly relationships to prevent accidental writes across associations

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Driver cannot access dashboard after step 3: verify KYC tier meets Tier-2 requirement and compliance status is APPROVED; check session active_context_type and active_role
- License not decrypted: ensure encryption feature flag is enabled and stored value starts with 'enc:' prefix
- Vehicle unavailable: confirm status=active and is_available=true; inspect maintenance_status and next_inspection_due
- Background check pending: update background_check_status and reference; integrate external check provider
- Workspace activation failure: ensure verification_tier and compliance_status align with contract rules; review onboarding contract and tests

**Section sources**
- [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md:22-123](file://docs/transport/nodes/DRIVER-ONBOARDING-SINGLE-ENTRY-contract.md#L22-L123)

## Conclusion
The Driver & Vehicle Management subsystem integrates identity verification, compliance checks, and operational controls to support safe and efficient transport services. Driver profiles capture comprehensive KYC and performance data, while vehicles track registration, insurance, inspections, and maintenance. The provider service enforces lifecycle policies and compliance gates, and API routes expose consistent endpoints for frontend and mobile clients. Adhering to the onboarding contract ensures consistent workspace activation and go-live readiness.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Example Workflows (Code Paths)
- Driver profile creation: sanitize input, encrypt license if enabled, set verification_tier and compliance_status, persist DriverProfile
  - Path: [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- Driver onboarding redirect to dashboard:
  - Path: [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- Vehicle registration and status management:
  - Path: [models.py:589-798](file://app/transport/models.py#L589-L798)
- KYC verification status and missing requirements:
  - Path: [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- Workspace activation test assertions:
  - Path: [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)

**Section sources**
- [provider_service.py:756-775](file://app/transport/services/provider_service.py#L756-L775)
- [driver_routes.py:83-1880](file://app/transport/api/driver_routes.py#L83-L1880)
- [models.py:589-798](file://app/transport/models.py#L589-L798)
- [kyc_models.py:11-163](file://app/kyc/models.py#L11-L163)
- [test_driver_workspace_activation.py:281-344](file://tests/test_driver_workspace_activation.py#L281-L344)