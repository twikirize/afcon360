# Vehicle Fleet Administration

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [enums.py](file://app/utils/enums.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [_form.html](file://templates/transport/vehicles/_form.html)
- [SUPPLY-ELIGIBILITY-v1.md](file://docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md)
- [test_marketplace_operational_flow.py](file://tests/transport/test_marketplace_operational_flow.py)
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
This document explains Vehicle Fleet Administration within the Transport domain. It covers the Vehicle model, registration and compliance workflows, classification system, availability and assignment management, maintenance scheduling, lifecycle transitions, capacity constraints, integration with driver profiles and bookings, and the REST API endpoints for fleet operations. The goal is to provide both a conceptual overview and code-level traceability for developers and operators.

## Project Structure
The vehicle fleet functionality spans several modules:
- Data models define vehicles, assignments, and related entities.
- API routes expose CRUD, maintenance, and assignment endpoints.
- Services implement registration, validation, and marketplace flows.
- Enums centralize vehicle class values.
- Templates render vehicle forms.

```mermaid
graph TB
subgraph "Transport Module"
M["Models<br/>Vehicle, DriverProfile,<br/>DriverVehicleHistory"]
R["API Routes<br/>vehicle_routes.py"]
S["Services<br/>provider_service.py"]
E["Enums<br/>VehicleClass"]
T["Templates<br/>_form.html"]
end
R --> M
R --> S
S --> M
T --> R
E --> M
E --> S
```

**Diagram sources**
- [models.py](file://app/transport/models.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [enums.py](file://app/utils/enums.py)
- [_form.html](file://templates/transport/vehicles/_form.html)

**Section sources**
- [models.py](file://app/transport/models.py)
- [vehicle_routes.py](file://app/transport/api/vehicle_routes.py)
- [provider_service.py](file://app/transport/services/provider_service.py)
- [enums.py](file://app/utils/enums.py)
- [_form.html](file://templates/transport/vehicles/_form.html)

## Core Components
- Vehicle: Represents a physical asset with specifications, compliance, maintenance, and operational status.
- DriverProfile: Represents an individual driver with verification, availability, and current vehicle relationship.
- DriverVehicleHistory: Authoritative audit trail for driver-to-vehicle assignments.
- Booking: Links passengers, drivers, and vehicles during trip fulfillment.
- VehicleClass: Enumerates economy, comfort, premium, luxury, van, bus.

Key responsibilities:
- Vehicle stores make, model, year, capacity, vehicle_class, insurance, inspection, registration, and maintenance fields.
- DriverProfile tracks verification tiers, compliance, and current vehicle via history.
- DriverVehicleHistory records every assignment with reasons and authorizers.
- Booking ties trips to assigned vehicles and drivers.

**Section sources**
- [models.py:589-822](file://app/transport/models.py#L589-L822)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:862-905](file://app/transport/models.py#L862-L905)
- [models.py:910-1188](file://app/transport/models.py#L910-L1188)
- [enums.py:111-127](file://app/utils/enums.py#L111-L127)

## Architecture Overview
The fleet administration architecture centers on:
- A canonical Vehicle model with rich attributes and relationships.
- Assignment governed by DriverVehicleHistory for auditability.
- Registration and updates through provider services and API routes.
- Classification via VehicleClass enum.
- Maintenance and compliance tracked per vehicle.

```mermaid
classDiagram
class Vehicle {
+owner_type
+owner_id
+license_plate
+make
+model
+year
+vehicle_class
+passenger_capacity
+luggage_capacity
+insurance_policy_number
+insurance_expiry
+roadworthiness_certificate
+last_inspection_date
+next_inspection_due
+odometer_reading_km
+status
+is_available
+current_booking()
+current_driver()
+current_assignment()
}
class DriverProfile {
+user_id
+verification_tier
+compliance_status
+is_online
+is_available
+current_vehicle()
+driving_history
}
class DriverVehicleHistory {
+driver_id
+vehicle_id
+started_at
+ended_at
+assignment_reason
+authorized_by
}
class Booking {
+assigned_driver_id
+assigned_vehicle_id
+status
+passenger_count
}
Vehicle "1" o-- "*" DriverVehicleHistory : "driving_history"
DriverProfile "1" o-- "*" DriverVehicleHistory : "driving_history"
Booking "1" o-- "1" Vehicle : "assigned_vehicle"
Booking "1" o-- "1" DriverProfile : "assigned_driver"
```

**Diagram sources**
- [models.py:589-822](file://app/transport/models.py#L589-L822)
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:862-905](file://app/transport/models.py#L862-L905)
- [models.py:910-1188](file://app/transport/models.py#L910-L1188)

## Detailed Component Analysis

### Vehicle Model and Specifications
The Vehicle model captures:
- Ownership (owner_type, owner_id).
- Identification (license_plate, vin_number, registration_number).
- Specifications (make, model, year, color, vehicle_type, vehicle_class).
- Capacity (passenger_capacity, max_passenger_capacity, luggage_capacity, luggage_space_cubic_meters).
- Compliance (insurance fields, roadworthiness certificate, inspection dates).
- Features and safety metadata.
- Tracking (location JSONB, tracking flags).
- Maintenance (odometer, service dates/kms, maintenance_status).
- Operational status (status, is_available, is_reserved, current_booking_id).
- Documents (photo_urls, document_urls for insurance/registration/inspection).

Capacity constraints are enforced at the database level (e.g., passenger_capacity range, year bounds).

```mermaid
flowchart TD
Start(["Create or Update Vehicle"]) --> ValidateSpecs["Validate specs<br/>make/model/year/class/capacity"]
ValidateSpecs --> CheckConstraints{"DB constraints pass?"}
CheckConstraints --> |No| Error["Return validation error"]
CheckConstraints --> |Yes| Persist["Persist Vehicle row"]
Persist --> GenerateQR["Generate QR hash"]
GenerateQR --> Done(["Done"])
```

**Diagram sources**
- [models.py:589-822](file://app/transport/models.py#L589-L822)

**Section sources**
- [models.py:589-822](file://app/transport/models.py#L589-L822)

### Vehicle Registration Procedures
Registration supports multiple owners:
- Driver-owned vehicles: ownership recorded; assignment established via canonical helper.
- Organisation-owned vehicles: require transport profile.
- Personal user-owned vehicles: validated against user existence.

Registration flow includes:
- Owner type validation.
- Transport profile checks for organisations.
- Content flag guard before registration.
- Internal registration method that creates Vehicle rows.
- For driver-owned vehicles, automatic assignment via assign_driver_to_vehicle.

```mermaid
sequenceDiagram
participant Client as "Client"
participant ProviderService as "ProviderService.register_vehicle"
participant DB as "Database"
participant Models as "assign_driver_to_vehicle"
Client->>ProviderService : POST register_vehicle(owner_type, owner_id, vehicle_data)
ProviderService->>DB : Validate owner / org profile
ProviderService->>DB : Create Vehicle row
alt owner_type == driver
ProviderService->>Models : assign_driver_to_vehicle(driver, vehicle, reason)
Models->>DB : Insert DriverVehicleHistory
end
ProviderService->>DB : Commit transaction
ProviderService-->>Client : success + vehicle_id
```

**Diagram sources**
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)
- [models.py:2830-2849](file://app/transport/models.py#L2830-L2849)

**Section sources**
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)
- [provider_service.py:1744-1762](file://app/transport/services/provider_service.py#L1744-L1762)
- [models.py:2830-2849](file://app/transport/models.py#L2830-L2849)

### Vehicle Classification System
VehicleClass enumerates supported classes:
- economy
- comfort
- premium
- luxury
- van
- bus

These map to service types and eligibility rules across matching and supply systems.

```mermaid
flowchart LR
VC["VehicleClass"] --> E["economy"]
VC --> C["comfort"]
VC --> P["premium"]
VC --> L["luxury"]
VC --> V["van"]
VC --> B["bus"]
```

**Diagram sources**
- [enums.py:111-127](file://app/utils/enums.py#L111-L127)

**Section sources**
- [enums.py:111-127](file://app/utils/enums.py#L111-L127)
- [_form.html:30-56](file://templates/transport/vehicles/_form.html#L30-L56)

### Vehicle Availability Management and Assignment
Availability semantics:
- Vehicle.is_available indicates not currently on a trip (busy flag).
- DriverProfile.is_available indicates qualification to drive (not busy).
- Assignment uses DriverVehicleHistory to maintain authoritative relationships.

Assignment operations:
- Assign driver to vehicle: create new history row, end previous if needed.
- Unassign driver: end current history row.
- Marketplace contract acceptance activates contract and establishes history.

```mermaid
sequenceDiagram
participant Admin as "Admin API"
participant Routes as "VehicleAssignmentResource"
participant Models as "assign_driver_to_vehicle"
participant DB as "Database"
Admin->>Routes : POST /vehicles/{id}/assign {action : "assign", driver_id}
Routes->>Models : assign_driver_to_vehicle(driver, vehicle, reason)
Models->>DB : End prior assignment if exists
Models->>DB : Insert DriverVehicleHistory
DB-->>Models : assignment id
Models-->>Routes : assignment
Routes-->>Admin : success + assignment details
```

**Diagram sources**
- [vehicle_routes.py:411-480](file://app/transport/api/vehicle_routes.py#L411-L480)
- [models.py:2830-2849](file://app/transport/models.py#L2830-L2849)

**Section sources**
- [vehicle_routes.py:411-480](file://app/transport/api/vehicle_routes.py#L411-L480)
- [models.py:2830-2849](file://app/transport/models.py#L2830-L2849)
- [test_marketplace_operational_flow.py:223-248](file://tests/transport/test_marketplace_operational_flow.py#L223-L248)

### Maintenance Scheduling, Inspection Reminders, and Compliance Monitoring
Maintenance endpoints support:
- Service events: update last/next service date and km, set maintenance_status to ok.
- Inspection events: update last/next inspection due, certificate number, expiry.
- Insurance events: update provider, policy number, expiry, coverage amount, verified flag.
- Odometer updates with monotonicity check.

Compliance monitoring:
- Expiry checks for insurance and inspections.
- Alerts surfaced when service or inspection is due or insurance expired.

```mermaid
flowchart TD
Input(["POST maintenance event"]) --> Type{"event_type"}
Type --> |service| Service["Update last/next service date & km<br/>Set maintenance_status=ok"]
Type --> |inspection| Inspection["Update last/next inspection due<br/>Certificate & expiry"]
Type --> |insurance| Insurance["Update provider/policy/expiry/coverage<br/>Set verified=true"]
Type --> |odometer| Odometer["Validate non-decreasing odometer"]
Service --> Commit["Commit changes"]
Inspection --> Commit
Insurance --> Commit
Odometer --> Commit
Commit --> Alerts["Compute alerts:<br/>service_due, inspection_due, insurance_expired"]
```

**Diagram sources**
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)

**Section sources**
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)

### Vehicle Lifecycle from Registration to Decommissioning
Lifecycle stages:
- Registered: created via provider service or admin route.
- Active: available for assignment and booking.
- Assigned: linked to a driver via DriverVehicleHistory.
- In use: associated with active bookings.
- Soft-deleted: marked deleted, unavailable, status updated.

Status transitions:
- Creation sets status to active and is_available true.
- Assignment does not change status but establishes history.
- Deletion soft-deletes and sets status to deleted.

```mermaid
stateDiagram-v2
[*] --> Registered
Registered --> Active : "register_vehicle_internal"
Active --> Assigned : "assign_driver_to_vehicle"
Assigned --> InUse : "booking assigned"
InUse --> Assigned : "booking completed"
Assigned --> Deleted : "soft delete"
Active --> Deleted : "soft delete"
```

**Diagram sources**
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)
- [vehicle_routes.py:239-263](file://app/transport/api/vehicle_routes.py#L239-L263)

**Section sources**
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)
- [vehicle_routes.py:239-263](file://app/transport/api/vehicle_routes.py#L239-L263)

### Capacity Constraints, Passenger Limits, and Luggage Space
- passenger_capacity constrained to positive values and upper bound.
- max_passenger_capacity and luggage_capacity stored for detailed planning.
- luggage_space_cubic_meters provides volumetric constraint.
- Booking.passenger_count constrained to valid ranges.

Operational checks:
- Route capacity and booked seats computed from confirmed bookings.
- Matching and availability services consider single active assignment per driver and vehicle.

**Section sources**
- [models.py:589-822](file://app/transport/models.py#L589-L822)
- [models.py:910-1188](file://app/transport/models.py#L910-L1188)
- [models.py:1797-1888](file://app/transport/models.py#L1797-L1888)

### Integration with Driver Profiles and Booking System
- DriverProfile.current_vehicle resolves the active assignment.
- Vehicle.current_driver resolves the active assignment.
- Booking.assigned_driver_id and assigned_vehicle_id link trips to resources.
- Marketplace contract acceptance creates DriverVehicleHistory and enables Go-Live eligibility.

**Section sources**
- [models.py:187-461](file://app/transport/models.py#L187-L461)
- [models.py:589-822](file://app/transport/models.py#L589-L822)
- [models.py:910-1188](file://app/transport/models.py#L910-L1188)
- [test_marketplace_operational_flow.py:223-248](file://tests/transport/test_marketplace_operational_flow.py#L223-L248)

### API Endpoints for Vehicle Operations
Fleet management endpoints:
- List vehicles: GET /api/transport/vehicles with filters, sort, pagination.
- Register vehicle: POST /api/transport/vehicles.
- Get vehicle detail: GET /api/transport/vehicles/{id}.
- Update vehicle: PUT /api/transport/vehicles/{id}.
- Soft delete vehicle: DELETE /api/transport/vehicles/{id}.
- Maintenance: GET/POST /api/transport/vehicles/{id}/maintenance.
- Assignment: POST /api/transport/vehicles/{id}/assign.
- Contract request: POST /api/transport/vehicles/{id}/request-contract.
- Contract acceptance: POST /api/transport/contracts/{contract_id}/accept.
- Application list/approve/reject: marketplace application endpoints.

Notes:
- Most endpoints require admin roles where specified.
- Validation returns structured errors with success flags.

**Section sources**
- [vehicle_routes.py:64-169](file://app/transport/api/vehicle_routes.py#L64-L169)
- [vehicle_routes.py:175-263](file://app/transport/api/vehicle_routes.py#L175-L263)
- [vehicle_routes.py:270-404](file://app/transport/api/vehicle_routes.py#L270-L404)
- [vehicle_routes.py:411-480](file://app/transport/api/vehicle_routes.py#L411-L480)
- [vehicle_routes.py:487-606](file://app/transport/api/vehicle_routes.py#L487-L606)
- [vehicle_routes.py:612-800](file://app/transport/api/vehicle_routes.py#L612-L800)

## Dependency Analysis
Key dependencies:
- Vehicle depends on enums (VehicleClass), base models, and relationships to DriverProfile and DriverVehicleHistory.
- ProviderService orchestrates registration and calls assignment helpers.
- API routes depend on models and services, enforcing authorization and validation.
- Marketplace flows integrate contracts and applications with assignment activation.

```mermaid
graph TB
Enums["VehicleClass (enums.py)"] --> Models["Vehicle (models.py)"]
Models --> Routes["vehicle_routes.py"]
Services["provider_service.py"] --> Models
Routes --> Services
Marketplace["Marketplace flows"] --> Routes
Marketplace --> Models
```

**Diagram sources**
- [enums.py:111-127](file://app/utils/enums.py#L111-L127)
- [models.py:589-822](file://app/transport/models.py#L589-L822)
- [vehicle_routes.py:64-169](file://app/transport/api/vehicle_routes.py#L64-L169)
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)

**Section sources**
- [SUPPLY-ELIGIBILITY-v1.md:129-143](file://docs/transport/nodes/SUPPLY-ELIGIBILITY-v1.md#L129-L143)
- [vehicle_routes.py:64-169](file://app/transport/api/vehicle_routes.py#L64-L169)
- [provider_service.py:950-1066](file://app/transport/services/provider_service.py#L950-L1066)

## Performance Considerations
- Use indexes on license_plate, owner keys, status, vehicle_class, and location fields.
- Partial unique index ensures one active assignment per vehicle.
- Avoid unbounded JSON queues; use normalized tables for attempts and history.
- Pagination and filtering reduce payload sizes for large fleets.
- Monotonic odometer checks prevent invalid updates.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate license plate: ensure uniqueness before registration.
- Cannot delete vehicle with active booking: clear or complete booking first.
- Odometer decrease rejected: validate non-decreasing readings.
- Unknown event_type in maintenance: use service, inspection, insurance, or odometer.
- Driver not found on assignment: verify driver exists and is not deleted.
- Marketplace contract not listed: ensure listing is active and public.

**Section sources**
- [vehicle_routes.py:128-169](file://app/transport/api/vehicle_routes.py#L128-L169)
- [vehicle_routes.py:239-263](file://app/transport/api/vehicle_routes.py#L239-L263)
- [vehicle_routes.py:345-404](file://app/transport/api/vehicle_routes.py#L345-L404)
- [vehicle_routes.py:411-480](file://app/transport/api/vehicle_routes.py#L411-L480)
- [vehicle_routes.py:487-606](file://app/transport/api/vehicle_routes.py#L487-L606)

## Conclusion
Vehicle Fleet Administration integrates robust data modeling, strict compliance and maintenance tracking, and clear assignment auditing. The system enforces capacity constraints, supports multiple owner types, and exposes comprehensive APIs for fleet operations. By following the documented workflows and leveraging the provided endpoints, operators can manage vehicles effectively throughout their lifecycle while maintaining safety, compliance, and operational efficiency.