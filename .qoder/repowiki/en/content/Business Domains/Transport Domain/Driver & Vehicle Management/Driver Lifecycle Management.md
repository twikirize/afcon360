# Driver Lifecycle Management

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [cli_driver.py](file://app/transport/cli_driver.py)
- [seed_transport_driver.py](file://scripts/seed_transport_driver.py)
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
This document explains the complete driver lifecycle in the Transport domain: registration, onboarding, verification, approval, availability management, location tracking, deactivation, performance metrics, rating systems, suspension workflows, and integrations with identity and wallet systems. It focuses on the DriverProfile model, verification tiers, compliance status, license validation, police clearance, automated approval based on settings, API endpoints for CRUD and lifecycle transitions, and operational state tracking.

## Project Structure
Driver lifecycle logic spans several modules:
- Data model and persistence: `app/transport/models.py`
- Registration and eligibility service: `app/transport/services/provider_service.py`
- Web/API routes for drivers: `app/transport/api/driver_routes.py`
- Multi-step onboarding wizard: `app/auth/onboarding_routes.py`
- Mobile API surface exposing driver profile and compliance: `app/auth/mobile_api.py`
- CLI seeding and test fixtures: `app/transport/cli_driver.py`, `scripts/seed_transport_driver.py`

```mermaid
graph TB
subgraph "Identity"
U["User (identity)"]
KYC["KYC / Canonical Identity"]
end
subgraph "Transport Core"
DP["DriverProfile Model"]
PS["ProviderService"]
DR["Driver Routes"]
OR["Onboarding Routes"]
MA["Mobile API"]
end
subgraph "External Systems"
WS["Wallet System"]
GEO["Geo / Tracking Service"]
end
U --> DP
KYC --> PS
PS --> DP
OR --> PS
DR --> DP
MA --> DP
DP --> GEO
DP -.-> WS
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [provider_service.py:107-281](file://app/transport/services/provider_service.py#L107-L281)
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [provider_service.py:107-281](file://app/transport/services/provider_service.py#L107-L281)
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

## Core Components
- DriverProfile model: stores identity linkage, verification tiers, compliance status, license and police clearance fields, performance metrics, ratings, operational zones, online/availability flags, and location data.
- ProviderService: enforces eligibility, reads canonical identity/KYC facts, validates operating country, creates DriverProfile, applies feature-gated auto-approval, and manages caches.
- DriverRoutes: admin and authenticated endpoints for listing, creating, updating, soft-deleting drivers; verification actions; location publishing; trip route access.
- OnboardingRoutes: multi-step wizard that collects license details, uploads documents, commits a DriverProfile in PENDING state, and switches context to the driver workspace.
- Mobile API: exposes current driver profile, verification tier, compliance status, online/availability flags, and compliance details including license expiry.

Key responsibilities:
- Eligibility checks: identity verified, email verified, optional phone verification, age requirement, criminal screening policy.
- License validation: encrypted storage, expiry tracking, verification flag, verifier identity.
- Police clearance: verification flag, date, reference.
- Automated approval: controlled by settings such as `auto_approve_providers`, `require_license_verification`, `require_police_clearance`.
- Availability and location: `is_online`, `is_available`, last seen, last location JSON, validated coordinates.
- Ratings and metrics: average rating, distribution, reliability/safety scores, trip counters.

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [provider_service.py:205-281](file://app/transport/services/provider_service.py#L205-L281)
- [provider_service.py:669-844](file://app/transport/services/provider_service.py#L669-L844)
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

## Architecture Overview
The driver lifecycle is governed by a clear separation of concerns:
- Identity and KYC are authoritative sources for eligibility.
- ProviderService orchestrates registration and eligibility enforcement.
- DriverRoutes expose REST endpoints for administrative and driver-facing operations.
- OnboardingRoutes provide a guided UI flow culminating in DriverProfile creation.
- Location updates go through a dedicated tracking service path.
- Wallet integration is referenced via profile metadata and mobile API exposure but not directly modified here.

```mermaid
sequenceDiagram
participant User as "Driver"
participant Onboard as "OnboardingRoutes"
participant Provider as "ProviderService"
participant DB as "DriverProfile (DB)"
participant Geo as "TrackingService"
participant Mobile as "Mobile API"
User->>Onboard : Submit steps 1-3 (license, docs, country)
Onboard->>Provider : validate_driver_eligibility(user_id)
Provider-->>Onboard : eligibility result or error
Onboard->>DB : Create DriverProfile (PENDING)
Note over Onboard,DB : Context switched to driver workspace
User->>Mobile : GET /drivers/me/profile
Mobile->>DB : Read verification_tier, compliance_status, flags
Mobile-->>User : Profile + compliance summary
User->>Geo : POST location (online only)
Geo-->>User : 204 No Content
```

**Diagram sources**
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)
- [provider_service.py:205-281](file://app/transport/services/provider_service.py#L205-L281)
- [driver_routes.py:426-574](file://app/transport/api/driver_routes.py#L426-L574)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

## Detailed Component Analysis

### DriverProfile Model
The DriverProfile model centralizes driver lifecycle state:
- Verification tiers: PENDING, BASIC_VERIFIED, FULLY_VERIFIED (and additional platform/event-certified tiers used elsewhere).
- Compliance status: PENDING_REVIEW, APPROVED, etc.
- License validation: encrypted license number, verification flag, verifier timestamp and actor, expiry date.
- Police clearance: verification flag, date, background check status and reference.
- Performance metrics: reliability_score, safety_score, acceptance_rate, cancellation_rate, total_trips, completed_trips, duration, distance.
- Ratings: average_rating, total_ratings, rating_distribution.
- Operational state: is_online, is_available, last_seen_at, last_location JSON, location_updated_at.
- Capabilities: languages_spoken, vehicle_classes, service_types, operational_zones, preferred_zones, blacklisted_zones, capacities.
- Financial: wallet_balance, total_earnings, commission_rate.
- Relationships: user link, owned vehicles, driving history, organization memberships, marketplace applications, contracts.

```mermaid
classDiagram
class DriverProfile {
+BigInteger user_id
+String driver_code
+Enum verification_tier
+Enum compliance_status
+Boolean license_verified
+DateTime license_verified_at
+BigInteger license_verified_by
+DateTime license_expiry
+Boolean police_clearance_verified
+DateTime police_clearance_date
+String background_check_status
+String background_check_reference
+Integer reliability_score
+Integer safety_score
+Numeric acceptance_rate
+Numeric cancellation_rate
+Integer total_trips
+Integer completed_trips
+Numeric average_rating
+Integer total_ratings
+JSONB rating_distribution
+JSONB languages_spoken
+JSONB vehicle_classes
+JSONB service_types
+JSONB operational_zones
+JSONB preferred_zones
+JSONB blacklisted_zones
+Integer max_passenger_capacity
+Integer max_luggage_capacity
+Boolean is_online
+Boolean is_available
+DateTime last_seen_at
+JSONB last_location
+DateTime location_updated_at
+Boolean auto_accept_bookings
+Integer max_concurrent_bookings
+Numeric wallet_balance
+Numeric total_earnings
+Numeric commission_rate
+Boolean requires_retraining
+DateTime last_training_date
+DateTime next_training_due
+String emergency_contact_name
+String emergency_contact_phone
+String emergency_contact_relationship
+JSONB driver_metadata
+update_location(lat, lng, accuracy)
+is_fully_verified()
+current_vehicle
}
class Vehicle {
+String license_plate
+String make
+String model
+Integer year
+Enum vehicle_class
+Boolean is_available
+JSONB current_location
}
DriverProfile "1" o-- "many" Vehicle : "owned_vehicles"
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-798](file://app/transport/models.py#L589-L798)

### Driver Onboarding Workflow
The onboarding wizard guides users through:
- Step 1: Personal identity read-only (canonical identity remains in UserProfile).
- Step 2: Driving license number, expiry, class, and optional document upload.
- Step 3: Operating country code selection.

Commitment rules:
- Eligibility is validated before profile creation.
- Duplicate registration guard exists.
- Transport provider intention is declared resource-free.
- DriverProfile is created with PENDING verification and PENDING_REVIEW compliance.
- Context switches to the driver workspace after successful submission.

```mermaid
flowchart TD
Start(["Start Onboarding"]) --> Step1["Step 1: Confirm identity (read-only)"]
Step1 --> Step2["Step 2: License number + expiry + class + upload"]
Step2 --> ValidateLicense{"Valid license fields?"}
ValidateLicense --> |No| Retry2["Return to Step 2"]
ValidateLicense --> |Yes| Step3["Step 3: Operating country code"]
Step3 --> ValidateCountry{"Supported country?"}
ValidateCountry --> |No| Retry3["Return to Step 3"]
ValidateCountry --> |Yes| Commit["Commit DriverProfile (PENDING)"]
Commit --> SwitchCtx["Switch to Driver Workspace"]
SwitchCtx --> End(["Redirect to Driver Dashboard"])
```

**Diagram sources**
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)

**Section sources**
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)

### Registration and Eligibility Enforcement
ProviderService enforces:
- Identity verified via canonical identity/KYC.
- Email verified.
- Optional phone verification based on settings.
- Minimum age requirement from settings.
- Criminal record screening policy (fail-closed when enabled without authoritative result).
- Account active status.
- Operating country must be supported (UG, KE, TZ).
- Duplicate registration prevention using Redis lock and DB unique constraint.
- Feature-gated auto-approval: if enabled and required documents are present and not mandatory, sets BASIC_VERIFIED and APPROVED; otherwise PENDING and PENDING_REVIEW.

```mermaid
flowchart TD
A["Register Driver"] --> B["Get canonical identity"]
B --> C{"Identity verified?"}
C --> |No| E["Reject: IDENTITY_NOT_VERIFIED"]
C --> |Yes| D{"Email verified?"}
D --> |No| F["Reject: EMAIL_NOT_VERIFIED"]
D --> |Yes| G{"Phone required & verified?"}
G --> |No| H["Reject: PHONE_NOT_VERIFIED"]
G --> |Yes| I{"Age >= min_driver_age?"}
I --> |No| J["Reject: AGE_REQUIREMENT_NOT_MET"]
I --> |Yes| K{"Criminal screening enabled?"}
K --> |Yes| L{"Authoritative result available?"}
L --> |No| M["Reject: CRIMINAL_SCREENING_UNAVAILABLE"]
L --> |Yes| N{"Has criminal record?"}
N --> |Yes| O["Reject: CRIMINAL_RECORD_FOUND"]
N --> |No| P{"Account active?"}
P --> |No| Q["Reject: ACCOUNT_NOT_ACTIVE"]
P --> |Yes| R["Proceed to registration"]
```

**Diagram sources**
- [provider_service.py:125-281](file://app/transport/services/provider_service.py#L125-L281)

**Section sources**
- [provider_service.py:125-281](file://app/transport/services/provider_service.py#L125-L281)

### License Validation and KYC Relationship
- License number is stored encrypted at rest; hybrid property provides decryption for authorized access.
- license_verified indicates whether the license has been verified.
- license_verified_at and license_verified_by capture audit trail.
- license_expiry tracks validity period.
- KYC relationship: eligibility depends on canonical identity and KYC decisions; driver onboarding does not create or overwrite canonical identity fields.

```mermaid
flowchart TD
S["Submit license_number + license_expiry"] --> T{"data_encryption_enabled?"}
T --> |Yes| U["Encrypt license_number"]
T --> |No| V["Store plaintext (not recommended)"]
U --> W["Persist DriverProfile.license_number_encrypted"]
V --> W
W --> X["Verification step: set license_verified, license_verified_at, license_verified_by"]
X --> Y["Compliance decision: APPROVED or PENDING_REVIEW"]
```

**Diagram sources**
- [models.py:394-429](file://app/transport/models.py#L394-L429)
- [provider_service.py:753-775](file://app/transport/services/provider_service.py#L753-L775)

**Section sources**
- [models.py:394-429](file://app/transport/models.py#L394-L429)
- [provider_service.py:753-775](file://app/transport/services/provider_service.py#L753-L775)

### Police Clearance Verification Process
- police_clearance_verified boolean indicates completion.
- police_clearance_date records verification date.
- background_check_status and background_check_reference track external checks.
- Admin verification action can mark clearance verified and set reference.

```mermaid
flowchart TD
A["Admin verifies police clearance"] --> B["Set police_clearance_verified = True"]
B --> C["Set police_clearance_date = now"]
C --> D["Set background_check_reference"]
D --> E["Persist and log"]
```

**Diagram sources**
- [driver_routes.py:382-385](file://app/transport/api/driver_routes.py#L382-L385)

**Section sources**
- [driver_routes.py:382-385](file://app/transport/api/driver_routes.py#L382-L385)

### Automated Approval Based on Settings
- require_license_verification and require_police_clearance control mandatory checks.
- auto_approve_providers enables automatic BASIC_VERIFIED and APPROVED when inputs satisfy conditions.
- If auto-approve is disabled or requirements are unmet, profile remains PENDING and PENDING_REVIEW.

```mermaid
flowchart TD
A["Registration input"] --> B{"auto_approve_providers?"}
B --> |No| C["verification_tier = PENDING<br/>compliance_status = PENDING_REVIEW"]
B --> |Yes| D{"license present AND NOT require_license?"}
D --> |Yes| E["license_verified = True"]
D --> |No| F["license_verified = False"]
E --> G{"police clearance present AND NOT require_police?"}
G --> |Yes| H["police_clearance_verified = True"]
G --> |No| I["police_clearance_verified = False"]
H --> J["verification_tier = BASIC_VERIFIED<br/>compliance_status = APPROVED"]
I --> J
F --> J
```

**Diagram sources**
- [provider_service.py:753-775](file://app/transport/services/provider_service.py#L753-L775)

**Section sources**
- [provider_service.py:753-775](file://app/transport/services/provider_service.py#L753-L775)

### Driver Availability Management and Location Tracking
- is_online and is_available flags control dispatch readiness.
- Route-level validation prevents setting is_online without is_available.
- Location updates require driver to be online; coordinates are validated and passed to TrackingService.
- last_seen_at updated on successful location publish.

```mermaid
sequenceDiagram
participant App as "Driver App"
participant Route as "DriverLocationResource"
participant Track as "TrackingService"
participant DB as "DriverProfile"
App->>Route : POST location (lat, lng, accuracy, speed, heading, client_ts)
Route->>DB : Check is_online
alt Offline
Route-->>App : 403 offline
else Online
Route->>Track : update_location('driver', id, payload)
Track-->>Route : success/failure
Route->>DB : Update last_seen_at
Route-->>App : 204 No Content
end
```

**Diagram sources**
- [driver_routes.py:426-574](file://app/transport/api/driver_routes.py#L426-L574)

**Section sources**
- [driver_routes.py:426-574](file://app/transport/api/driver_routes.py#L426-L574)

### Driver Deactivation, Suspension, and Soft Delete
- Soft delete sets is_deleted and clears operational flags (is_online, is_available).
- Suspension is conceptually represented by compliance_status and operational flags; admin can update compliance and availability.
- Deletion is guarded against soft-deleted rows.

```mermaid
flowchart TD
A["Admin deletes driver"] --> B["Load non-deleted driver"]
B --> C["Set is_deleted = True"]
C --> D["Set deleted_at = now"]
D --> E["Clear is_online = False"]
E --> F["Clear is_available = False"]
F --> G["Commit and log"]
```

**Diagram sources**
- [driver_routes.py:337-356](file://app/transport/api/driver_routes.py#L337-L356)

**Section sources**
- [driver_routes.py:337-356](file://app/transport/api/driver_routes.py#L337-L356)

### Performance Metrics and Rating Systems
- Reliability and safety scores are bounded by constraints.
- Acceptance and cancellation rates tracked numerically.
- Average rating and rating distribution maintained; total_ratings incremented.
- Trip statistics include total_trips, completed_trips, duration, distance.

```mermaid
flowchart TD
A["Trip completion"] --> B["Increment total_trips / completed_trips"]
B --> C["Update total_duration_minutes / total_distance_km"]
C --> D["Recalculate average_rating and rating_distribution"]
D --> E["Adjust reliability_score / safety_score"]
```

**Diagram sources**
- [models.py:248-263](file://app/transport/models.py#L248-L263)

**Section sources**
- [models.py:248-263](file://app/transport/models.py#L248-L263)

### Integration with Identity and Wallet Systems
- Identity: eligibility reads canonical identity and KYC decisions; driver onboarding never writes canonical identity fields.
- Wallet: DriverProfile includes wallet_balance and total_earnings; mobile API exposes compliance and operational preferences. Payment processing is separate and not modified by driver lifecycle endpoints.

```mermaid
graph LR
ID["Identity / KYC"] --> EL["Eligibility Checks"]
EL --> REG["Driver Registration"]
REG --> DP["DriverProfile"]
DP -.-> WAL["Wallet Balance / Earnings"]
DP -.-> MOB["Mobile API Exposure"]
```

**Diagram sources**
- [provider_service.py:125-281](file://app/transport/services/provider_service.py#L125-L281)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

**Section sources**
- [provider_service.py:125-281](file://app/transport/services/provider_service.py#L125-L281)
- [mobile_api.py:1414-1439](file://app/auth/mobile_api.py#L1414-L1439)

### API Endpoints for Driver Operations
- List drivers: supports filtering by verification_tier, compliance_status, is_online, is_available, min_rating; sorting and pagination.
- Create driver: admin-only; validates user existence, uniqueness of driver_code, capacity ranges, vehicle classes, service types.
- Get driver detail: includes current assignment, recent trips, earnings, owned vehicles.
- Update driver: updatable fields include operational preferences and availability; enforces is_online => is_available.
- Delete driver: soft delete with operational flag cleanup.
- Verification actions: verify_license, verify_police, verify_tier, update_compliance.
- Location: get last known location; post location with strict validation and tracking service integration.
- CSRF token refresh: session-bound token refresh endpoint.

```mermaid
sequenceDiagram
participant Admin as "Admin Client"
participant API as "DriverRoutes"
participant DB as "DriverProfile"
Admin->>API : GET /api/transport/drivers?filters
API->>DB : Query with filters/sort/paginate
DB-->>API : Results
API-->>Admin : {success, data, pagination}
Admin->>API : PUT /api/transport/drivers/{id}
API->>DB : Apply updatable fields + constraints
DB-->>API : Updated entity
API-->>Admin : {success, data}
Admin->>API : POST /api/transport/drivers/{id}/verification
API->>DB : Apply verification action
DB-->>API : Updated entity
API-->>Admin : {success, data}
```

**Diagram sources**
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)

**Section sources**
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)

### CLI and Seed Utilities
- CLI driver utility sets comprehensive profile fields, ensures KYC alignment, and configures operational defaults.
- Seed script creates a sample driver with approved compliance, online/available flags, fresh location, and associated vehicle.

```mermaid
flowchart TD
A["CLI seed driver"] --> B["Create DriverProfile with defaults"]
B --> C["Ensure KYC scope matches Go-Live requirements"]
C --> D["Set compliance_status = APPROVED"]
D --> E["Set is_online = True, is_available = True"]
E --> F["Attach vehicle and location"]
```

**Diagram sources**
- [cli_driver.py:326-360](file://app/transport/cli_driver.py#L326-L360)
- [seed_transport_driver.py:41-79](file://scripts/seed_transport_driver.py#L41-L79)

**Section sources**
- [cli_driver.py:326-360](file://app/transport/cli_driver.py#L326-L360)
- [seed_transport_driver.py:41-79](file://scripts/seed_transport_driver.py#L41-L79)

## Dependency Analysis
- DriverProfile depends on User (identity), Vehicle (ownership/history), and optional organization associations.
- ProviderService depends on canonical identity/KYC services, settings service, validators, security utilities, monitoring/caching/rate-limiting/idempotency helpers.
- DriverRoutes depend on auth decorators, transport admin decorators, enums, and helper utilities for filtering/sorting/pagination.
- OnboardingRoutes depend on transaction utilities, media/KYC upload paths, and provider participation service.

```mermaid
graph TB
DP["DriverProfile"] --> U["User"]
DP --> V["Vehicle"]
PS["ProviderService"] --> ID["Canonical Identity/KYC"]
PS --> ST["SettingsService"]
PS --> VL["Validators"]
DR["DriverRoutes"] --> DEC["Auth/Transport Decorators"]
OR["OnboardingRoutes"] --> TX["db_transaction"]
OR --> PP["Provider Participation Service"]
```

**Diagram sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [provider_service.py:107-281](file://app/transport/services/provider_service.py#L107-L281)
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [provider_service.py:107-281](file://app/transport/services/provider_service.py#L107-L281)
- [driver_routes.py:83-423](file://app/transport/api/driver_routes.py#L83-L423)
- [onboarding_routes.py:245-468](file://app/auth/onboarding_routes.py#L245-L468)

## Performance Considerations
- Indexes on verification_tier, compliance_status, is_online, is_available, last_seen_at optimize common queries.
- Partial indexes reduce scan size for active vs deleted rows.
- Full-text search vector computed on driver_code and encrypted license number for searchable identifiers.
- Caching prefixes and TTLs defined in ProviderService for provider-related queries.
- Rate limiting and idempotency guards protect registration endpoints.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Identity not verified: ensure KYC/Tier-2 requirements are met before onboarding submission.
- Email/phone not verified: redirect to verification flows.
- Age requirement not met: collect DOB and confirm minimum age.
- Criminal screening unavailable: fail closed when enabled without authoritative result; contact support.
- Invalid operating country: choose UG, KE, or TZ.
- Duplicate registration: prevent re-registration; use existing profile.
- Location rejected: driver must be online; coordinates must be valid numbers within bounds; accuracy/speed/heading must be finite and within allowed ranges.
- Verification action errors: ensure enum values are valid; use server-side actor identity for license verification.

**Section sources**
- [provider_service.py:205-281](file://app/transport/services/provider_service.py#L205-L281)
- [driver_routes.py:426-574](file://app/transport/api/driver_routes.py#L426-L574)
- [driver_routes.py:359-423](file://app/transport/api/driver_routes.py#L359-L423)

## Conclusion
The driver lifecycle integrates identity verification, KYC eligibility, document validation, police clearance, automated approval policies, availability and location tracking, performance metrics, and robust API surfaces. The DriverProfile model serves as the single source of truth for verification tiers, compliance status, and operational state. ProviderService enforces domain rules, while DriverRoutes and OnboardingRoutes provide secure, validated entry points for administrative and driver-facing operations. Integrations with identity and wallet systems are respected without compromising data boundaries.

[No sources needed since this section summarizes without analyzing specific files]