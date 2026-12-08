# Fleet Operations API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/transport/api/routes.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [driver_routes.py](file://app/transport/api/driver_routes.py)
- [organisation_routes.py](file://app/transport/api/organisation_routes.py)
- [models.py](file://app/transport/models.py)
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
10. [Appendices](#appendices)

## Introduction
This document provides comprehensive API documentation for fleet operations endpoints covering vehicle registration, maintenance tracking, driver management, and organization administration. It specifies HTTP methods, URL patterns, request/response schemas, parameter constraints, compliance and audit considerations, and practical client workflows such as vehicle lifecycle management, driver assignment, and fleet analytics.

## Project Structure
The transport module exposes a REST API through Flask-RESTful resources registered centrally. The key files are:
- Central resource registration and endpoint naming
- Vehicle resources for registration, detail, maintenance, assignment, and marketplace contract flows
- Driver resources for listing, verification, location, history, offers, and trip lifecycle
- Organisation resources for profile management, fleet summaries, and driver roster operations
- Domain models defining entities such as Vehicle, DriverProfile, and OrganisationTransportProfile
- Transport schema definitions used to validate booking-related payloads

```mermaid
graph TB
A["API Router<br/>app/transport/api/routes.py"] --> B["Vehicle Resources<br/>app/transport/api/vehicle_routes.py"]
A --> C["Driver Resources<br/>app/transport/api/driver_routes.py"]
A --> D["Organisation Resources<br/>app/transport/api/organisation_routes.py"]
B --> E["Domain Models<br/>app/transport/models.py"]
C --> E
D --> E
F["Transport Schemas<br/>app/schemas/transport.py"] --> A
```

**Diagram sources**
- [routes.py:12-267](file://app/transport/api/routes.py#L12-L267)
- [vehicle_routes.py:1-800](file://app/transport/api/vehicle_routes.py#L1-L800)
- [driver_routes.py:1-800](file://app/transport/api/driver_routes.py#L1-L800)
- [organisation_routes.py:1-365](file://app/transport/api/organisation_routes.py#L1-L365)
- [models.py:1-800](file://app/transport/models.py#L1-L800)
- [transport.py:1-232](file://app/schemas/transport.py#L1-L232)

**Section sources**
- [routes.py:12-267](file://app/transport/api/routes.py#L12-L267)

## Core Components
- Vehicle lifecycle: list, create, update, soft-delete, maintenance events, assignment/unassignment, marketplace application and contract acceptance
- Driver lifecycle: list, create, update, soft-delete, verification actions, location publishing, history, offer surface, trip route access
- Organisation lifecycle: list, create, update, fleet summary, driver roster add/remove
- Compliance and audit: encrypted license fields, verification tiers, compliance status, insurance and inspection tracking, assignment history

**Section sources**
- [vehicle_routes.py:64-800](file://app/transport/api/vehicle_routes.py#L64-L800)
- [driver_routes.py:83-800](file://app/transport/api/driver_routes.py#L83-L800)
- [organisation_routes.py:38-365](file://app/transport/api/organisation_routes.py#L38-L365)
- [models.py:187-800](file://app/transport/models.py#L187-L800)

## Architecture Overview
The API is organized by domain with centralized registration. Each resource enforces authentication and role-based access where required. Business logic is implemented within the resource handlers and leverages domain models and shared helpers for filtering, sorting, and pagination.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Router as "API Router<br/>routes.py"
participant VehicleRes as "VehicleResource<br/>vehicle_routes.py"
participant Model as "Vehicle Model<br/>models.py"
participant DB as "Database"
Client->>Router : POST /api/transport/vehicles
Router->>VehicleRes : Dispatch to VehicleListResource.post()
VehicleRes->>Model : Validate required fields and uniqueness
Model->>DB : Insert new vehicle row
DB-->>Model : Persisted entity
Model-->>VehicleRes : Vehicle instance
VehicleRes-->>Client : 201 { success, data }
```

**Diagram sources**
- [routes.py:174-181](file://app/transport/api/routes.py#L174-L181)
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [models.py:589-742](file://app/transport/models.py#L589-L742)

## Detailed Component Analysis

### Vehicle Registration and Management
Endpoints:
- GET /api/transport/vehicles
- POST /api/transport/vehicles
- GET /api/transport/vehicles/{vehicle_id}
- PUT /api/transport/vehicles/{vehicle_id}
- DELETE /api/transport/vehicles/{vehicle_id}

Authentication and authorization:
- All listed endpoints require admin access via decorator.

Request parameters and body:
- List filters (query):
  - vehicle_class, status, owner_type, is_available, is_trackable, maintenance_status
  - min_capacity (passenger_capacity__gte)
  - insurance_expiring_days
  - search (plate/make/model/registration_number)
  - owner_id
- Create body (JSON):
  - Required: owner_type, owner_id, license_plate, make, model, year, vehicle_type, vehicle_class, passenger_capacity
  - Optional: color, vin_number, registration_number, features, safety_features, accessibility_features, photo_urls
- Update body (JSON):
  - Updatable: color, features, accessibility_features, safety_features, passenger_capacity, max_passenger_capacity, luggage_capacity, is_available, is_trackable, tracking_device_id, status, maintenance_status, photo_urls, document_urls

Response schema:
- Success responses include a top-level success flag and data payload containing serialized vehicle objects or metadata.
- Error responses include success=false and an error message string.

Compliance and audit:
- License numbers are stored encrypted; serialization excludes sensitive fields.
- Soft delete sets is_deleted and timestamps while marking unavailable.

Practical client workflow example:
- Register a vehicle, then update features and availability, then soft-delete when retired.

**Section sources**
- [vehicle_routes.py:64-168](file://app/transport/api/vehicle_routes.py#L64-L168)
- [vehicle_routes.py:175-263](file://app/transport/api/vehicle_routes.py#L175-L263)
- [models.py:589-742](file://app/transport/models.py#L589-L742)

### Vehicle Maintenance Tracking
Endpoints:
- GET /api/transport/vehicles/{vehicle_id}/maintenance
- POST /api/transport/vehicles/{vehicle_id}/maintenance

Request parameters and body:
- Maintenance event types:
  - service: last_service_date, last_service_km, next_service_date, next_service_km, odometer_km
  - inspection: last_inspection_date, next_inspection_due, certificate_number, roadworthiness_expiry
  - insurance: provider, policy_number, expiry, coverage_amount
  - odometer: odometer_km

Response schema:
- GET returns maintenance status, service schedule, inspection schedule, insurance details, and alerts.
- POST updates records and returns serialized vehicle data.

Compliance and audit:
- Dates are parsed into UTC-aware datetimes.
- Odometer cannot decrease; validation errors return 400.

Practical client workflow example:
- Record a service event with odometer reading and next service date, then query maintenance status to compute alerts.

```mermaid
flowchart TD
Start(["POST maintenance"]) --> Parse["Parse event_type and fields"]
Parse --> Type{"Event type?"}
Type --> |service| Service["Update service dates/km and status"]
Type --> |inspection| Inspection["Update inspection dates and certificate"]
Type --> |insurance| Insurance["Update provider/policy/expiry/coverage"]
Type --> |odometer| Odometer["Validate non-decreasing odometer"]
Service --> Commit["Commit transaction"]
Inspection --> Commit
Insurance --> Commit
Odometer --> Commit
Commit --> End(["Return updated vehicle"])
```

**Diagram sources**
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)

**Section sources**
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)

### Vehicle Assignment and Marketplace Contracts
Endpoints:
- POST /api/transport/vehicles/{vehicle_id}/assign
- POST /api/transport/vehicles/{vehicle_id}/request-contract
- POST /api/transport/contracts/{contract_id}/accept

Request parameters and body:
- Assign:
  - action=assign with driver_id, optional reason and notes
  - action=unassign with optional notes
- Request contract:
  - Optional contract terms; authenticated user is always the actor
- Accept contract:
  - Contract ID; driver must be authorized

Response schema:
- Assign returns assignment_id, driver_id, vehicle_id, started_at
- Request contract returns application_id, status, listing_id
- Accept contract returns contract_id, status, vehicle_id, driver_id, activated_at

Compliance and audit:
- Assignment uses DriverVehicleHistory for full audit trail.
- Marketplace ownership checks support driver/user/organisation owners.

Practical client workflow example:
- Owner lists vehicle, driver requests contract, owner approves, driver accepts, assignment recorded.

```mermaid
sequenceDiagram
participant Admin as "Admin"
participant VehicleRes as "VehicleAssignmentResource"
participant Model as "Models"
participant Market as "MarketplaceService"
Admin->>VehicleRes : POST /vehicles/{id}/assign {action : "assign", driver_id}
VehicleRes->>Model : assign_driver_to_vehicle(...)
Model-->>VehicleRes : Assignment record
VehicleRes-->>Admin : {success, data : assignment}
Admin->>VehicleRes : POST /vehicles/{id}/request-contract
VehicleRes->>Market : submit_application(current_user.id, listing_id, data)
Market-->>VehicleRes : Application
VehicleRes-->>Admin : {success, data : application}
Driver->>VehicleRes : POST /contracts/{id}/accept
VehicleRes->>Market : accept_contract_terms(contract_id, driver_id)
Market-->>VehicleRes : Activated contract
VehicleRes-->>Driver : {success, data : contract}
```

**Diagram sources**
- [vehicle_routes.py:411-606](file://app/transport/api/vehicle_routes.py#L411-L606)

**Section sources**
- [vehicle_routes.py:411-606](file://app/transport/api/vehicle_routes.py#L411-L606)

### Driver Management and Verification
Endpoints:
- GET /api/transport/drivers
- POST /api/transport/drivers
- GET /api/transport/drivers/{driver_id}
- PUT /api/transport/drivers/{driver_id}
- DELETE /api/transport/drivers/{driver_id}
- POST /api/transport/drivers/{driver_id}/verification
- GET /api/transport/drivers/{driver_id}/location
- POST /api/transport/drivers/{driver_id}/location
- GET /api/transport/drivers/{driver_id}/history

Authentication and authorization:
- Listing, creation, detail retrieval, and deletion require admin access.
- Location update requires login and ownership or admin role.

Request parameters and body:
- List filters (query):
  - verification_tier, compliance_status, is_online, is_available, min_rating
  - search (driver_code, username, email)
- Create body (JSON):
  - Required: user_id, driver_code
  - Optional: license_number, languages_spoken, vehicle_classes, service_types, max_passenger_capacity, max_luggage_capacity, commission_rate
- Update body (JSON):
  - Updatable: languages_spoken, vehicle_classes, service_types, operational_zones, preferred_zones, max_passenger_capacity, max_luggage_capacity, commission_rate, is_online, is_available
- Verification actions:
  - verify_license, verify_police, verify_tier, update_compliance
- Location publish (JSON):
  - latitude, longitude, accuracy, speed, heading, client_ts

Response schema:
- Success responses include success=true and data payload with serialized driver objects or metadata.
- Error responses include success=false and an error message string.

Compliance and audit:
- License number is encrypted at rest; excluded from serialization.
- Verification tier and compliance status use canonical enums.

Practical client workflow example:
- Create driver profile, set capabilities, perform background checks and license verification, publish location during shift, retrieve history.

**Section sources**
- [driver_routes.py:83-253](file://app/transport/api/driver_routes.py#L83-L253)
- [driver_routes.py:255-357](file://app/transport/api/driver_routes.py#L255-L357)
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)
- [driver_routes.py:600-651](file://app/transport/api/driver_routes.py#L600-L651)

### Organisation Administration
Endpoints:
- GET /api/transport/organisations
- POST /api/transport/organisations
- GET /api/transport/organisations/{org_id}
- PUT /api/transport/organisations/{org_id}
- GET /api/transport/organisations/{org_id}/drivers
- POST /api/transport/organisations/{org_id}/drivers
- DELETE /api/transport/organisations/{org_id}/drivers

Authentication and authorization:
- All endpoints require admin access.

Request parameters and body:
- List filters (query):
  - registration_type, compliance_status, accepts_bookings, is_suspended, license_verified, insurance_verified
  - can_provide capability filter
- Create body (JSON):
  - Required: organisation_id, registration_type
  - Optional: business_license_number, tax_identification_number, manager contact fields, commission_rate, payment_terms_days, capability flags, operational_zones, languages_supported, service_hours
- Update body (JSON):
  - Updatable: manager contact fields, commission_rate, payment_terms_days, operational_zones, languages_supported, service_hours, capability flags, max_group_size, accepts_bookings, is_suspended
  - Compliance fields: compliance_status, license_verified, insurance_verified, insurance_expiry

Response schema:
- Detail response includes organisation, fleet_summary, driver_summary, contact, compliance.
- Driver roster operations return success messages or errors.

Compliance and audit:
- Insurance expiry parsing validates ISO-8601 and stores UTC-aware datetime.

Practical client workflow example:
- Create organisation profile, configure capabilities and zones, add drivers, review fleet summary and compliance status.

**Section sources**
- [organisation_routes.py:38-137](file://app/transport/api/organisation_routes.py#L38-L137)
- [organisation_routes.py:143-256](file://app/transport/api/organisation_routes.py#L143-L256)
- [organisation_routes.py:262-365](file://app/transport/api/organisation_routes.py#L262-L365)

### Data Models and Schemas
Key entities:
- DriverProfile: verification tier, compliance status, encrypted license, background check reference, operational zones, performance metrics, current assignment
- OrganisationTransportProfile: registration type, compliance status, insurance verification, capabilities, fleet size, operational zones, service hours
- Vehicle: ownership, identification, specifications, capacity, compliance and insurance, features, maintenance, status, current assignment

Schema usage:
- Booking-related schema defines validated fields for service type, provider type, currency, vehicle class, coordinates, and geocode evidence.

**Section sources**
- [models.py:187-462](file://app/transport/models.py#L187-L462)
- [models.py:467-583](file://app/transport/models.py#L467-L583)
- [models.py:589-742](file://app/transport/models.py#L589-L742)
- [transport.py:19-232](file://app/schemas/transport.py#L19-L232)

## Dependency Analysis
Centralized routing registers all resources with explicit endpoint names. Resources depend on:
- Domain models for persistence and relationships
- Shared helpers for filtering, sorting, and pagination
- Organization permission service for multi-tenant ownership checks
- Marketplace service for application and contract flows

```mermaid
graph LR
R["routes.py<br/>register_api_resources"] --> V["vehicle_routes.py"]
R --> D["driver_routes.py"]
R --> O["organisation_routes.py"]
V --> M["models.py"]
D --> M
O --> M
V --> P["OrganizationPermissionService"]
V --> MS["MarketplaceService"]
```

**Diagram sources**
- [routes.py:12-267](file://app/transport/api/routes.py#L12-L267)
- [vehicle_routes.py:1-800](file://app/transport/api/vehicle_routes.py#L1-L800)
- [driver_routes.py:1-800](file://app/transport/api/driver_routes.py#L1-L800)
- [organisation_routes.py:1-365](file://app/transport/api/organisation_routes.py#L1-L365)
- [models.py:1-800](file://app/transport/models.py#L1-L800)

**Section sources**
- [routes.py:12-267](file://app/transport/api/routes.py#L12-L267)

## Performance Considerations
- Filtering, sorting, and pagination are handled via shared helpers to avoid arbitrary column injection and ensure safe queries.
- Indexes on common columns (e.g., verification_tier, compliance_status, is_deleted, owner_type, owner_id) improve query performance.
- Date parsing is centralized to prevent timezone inconsistencies and reduce database overhead.
- Soft deletes and view-only relationships minimize write conflicts and simplify read paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing JSON body: Ensure Content-Type is application/json and include required fields.
- Invalid enum values: Use canonical enum values for verification_tier and compliance_status.
- Duplicate entries: License plate and driver_code uniqueness checks return 409 on conflict.
- Ownership and permissions: Non-authorized users receive 403; verify org.transport.manage permission for organisation-owned vehicles.
- Date parsing errors: Provide YYYY-MM-DD or ISO-8601 datetime strings; naive datetimes are treated as UTC.
- Odometer decreases: Maintenance POST rejects decreasing readings with 400.

**Section sources**
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [vehicle_routes.py:345-404](file://app/transport/api/vehicle_routes.py#L345-L404)
- [driver_routes.py:153-253](file://app/transport/api/driver_routes.py#L153-L253)
- [organisation_routes.py:193-256](file://app/transport/api/organisation_routes.py#L193-L256)

## Conclusion
The Fleet Operations API provides robust endpoints for managing vehicles, drivers, and organisations with strong compliance, auditability, and security controls. Centralized routing, strict input validation, and clear ownership semantics enable reliable fleet lifecycle management, driver assignment, and regulatory reporting.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Workflows

#### Vehicle Lifecycle Management
- Register a vehicle with required fields and generate QR code.
- Update features, availability, and maintenance status.
- Record maintenance events (service, inspection, insurance).
- Assign/unassign drivers using assignment history.
- Soft-delete when retired.

**Section sources**
- [vehicle_routes.py:128-168](file://app/transport/api/vehicle_routes.py#L128-L168)
- [vehicle_routes.py:212-263](file://app/transport/api/vehicle_routes.py#L212-L263)
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)
- [vehicle_routes.py:411-481](file://app/transport/api/vehicle_routes.py#L411-L481)

#### Driver Assignment and Onboarding
- Create driver profile with capabilities and capacities.
- Perform verification actions (license, police clearance, tier, compliance).
- Publish location during active shifts.
- Retrieve assignment history and recent trips.

**Section sources**
- [driver_routes.py:153-253](file://app/transport/api/driver_routes.py#L153-L253)
- [driver_routes.py:359-424](file://app/transport/api/driver_routes.py#L359-L424)
- [driver_routes.py:426-575](file://app/transport/api/driver_routes.py#L426-L575)
- [driver_routes.py:600-651](file://app/transport/api/driver_routes.py#L600-L651)

#### Fleet Analytics
- Query vehicle list with filters and pagination for fleet overview.
- Retrieve organisation detail including fleet summary and driver summary.
- Use maintenance status and alerts to plan inspections and renewals.

**Section sources**
- [vehicle_routes.py:64-127](file://app/transport/api/vehicle_routes.py#L64-L127)
- [organisation_routes.py:143-191](file://app/transport/api/organisation_routes.py#L143-L191)
- [vehicle_routes.py:270-343](file://app/transport/api/vehicle_routes.py#L270-L343)