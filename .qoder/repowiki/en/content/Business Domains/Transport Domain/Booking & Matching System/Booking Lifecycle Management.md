# Booking Lifecycle Management

<cite>
**Referenced Files in This Document**
- [models.py](file://app/transport/models.py)
- [booking_service.py](file://app/transport/services/booking_service.py)
- [enums.py](file://app/utils/enums.py)
- [booking_routes.py](file://app/transport/api/booking_routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [coordination_contract.py](file://app/transport/services/coordination_contract.py)
- [PICKUP-TIME-OWNERSHIP-SPEC.md](file://docs/transport/nodes/PICKUP-TIME-OWNERSHIP-SPEC.md)
- [BACKLOG.md](file://BACKLOG.md)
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
This document explains the transport booking lifecycle from creation to completion. It covers the Booking model structure, status transitions, validation rules, creation flow (passenger details, pickup/dropoff locations, service type selection, and fare estimation), state machine enforcement, modification capabilities, cancellation policies and penalties, metadata handling, audit trails, persistence patterns, and edge cases such as concurrent modifications, booking expiration, and recovery mechanisms.

## Project Structure
The transport booking system is implemented across models, services, API routes, shared enums, and supporting documentation:

- Data model and constraints live in the transport models module.
- The booking service orchestrates creation, validation, matching, pricing, and lifecycle transitions.
- Shared enums define canonical values for statuses, currencies, vehicle classes, and payment states.
- API routes expose booking endpoints and admin creation paths.
- Mobile API exposes read-only booking summaries with cancellation eligibility.
- Coordination contract serializes passenger assignment using advisory locks.
- Supporting specs and backlog notes capture policy decisions and evidence requirements.

```mermaid
graph TB
Client["Client / Rider App"] --> Routes["Booking API Routes"]
Routes --> Service["BookingService"]
Service --> Models["Booking Model"]
Service --> Enums["Shared Enums"]
Service --> Geo["Location Snapshots & Geocoding"]
Service --> Fare["Fare Quote & Estimate"]
Service --> Matching["Matching Service"]
Service --> Wallet["Payment Method Eligibility"]
Models --> DB[("PostgreSQL")]
```

**Diagram sources**
- [booking_routes.py:194-224](file://app/transport/api/booking_routes.py#L194-L224)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)
- [enums.py:49-165](file://app/utils/enums.py#L49-L165)

**Section sources**
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [enums.py:49-165](file://app/utils/enums.py#L49-L165)

## Core Components
- Booking model: central entity holding trip, pricing, payment, assignment, metadata, and lifecycle timestamps.
- Status enum: canonical set of booking statuses including terminal and failure states.
- Booking service: end-to-end orchestration for creation, validation, quoting, matching, and transition enforcement.
- API routes: HTTP entry points for booking creation and admin operations.
- Mobile API: serialized booking view used by mobile clients.
- Coordination contract: safe passenger assignment with advisory locking.

Key responsibilities:
- Enforce canonical location snapshots and geocode evidence.
- Validate and lock fare quotes; compute estimates and currency alignment.
- Check supply availability before persisting a booking.
- Persist idempotency keys and metadata for traceability.
- Enforce allowed status transitions via a single source of truth.

**Section sources**
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)
- [enums.py:49-165](file://app/utils/enums.py#L49-L165)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [booking_routes.py:194-224](file://app/transport/api/booking_routes.py#L194-L224)
- [mobile_api.py:2397-2434](file://app/auth/mobile_api.py#L2397-L2434)
- [coordination_contract.py:224-282](file://app/transport/services/coordination_contract.py#L224-L282)

## Architecture Overview
The booking lifecycle flows through validated inputs, canonical location resolution, signed fare quote acceptance, supply matching, and persisted booking creation. Subsequent lifecycle changes are governed by an explicit state machine.

```mermaid
sequenceDiagram
participant Rider as "Rider Client"
participant Routes as "Booking API Routes"
participant Service as "BookingService"
participant Geo as "Location Snapshot Builder"
participant Fare as "Fare Quote & Estimate"
participant Match as "Matching Service"
participant DB as "Database"
Rider->>Routes : POST create_booking
Routes->>Service : create_booking(customer_id, data)
Service->>Geo : build_canonical_location_snapshot(pickup, dropoff)
Geo-->>Service : canonical locations
Service->>Fare : load_fare_quote + validate + calculate_estimate
Fare-->>Service : accepted amount, distance, duration, surge
Service->>Match : matchable_candidates_for_trip(...)
Match-->>Service : available or error
Service->>DB : insert Booking (status=PENDING_PAYMENT)
DB-->>Service : persisted row
Service-->>Routes : {success, booking_reference}
Routes-->>Rider : response
```

**Diagram sources**
- [booking_routes.py:194-224](file://app/transport/api/booking_routes.py#L194-L224)
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)

## Detailed Component Analysis

### Booking Model Structure and Validation Rules
The Booking model defines the complete booking record, including identification, user/provider context, service and trip details, timing, passengers, pricing, payment, assignment, lifecycle timestamps, and metadata.

Important aspects:
- Identification: unique booking reference, optional external references.
- User and provider: foreign key to user, provider type and identifier.
- Service and trip: service type, subtype, canonical pickup/dropoff JSONB snapshots, addresses, instructions, contacts.
- Timing: mode-aware pickup time, request receipt timestamp, estimated/actual times.
- Passengers and luggage: counts, details JSON, special and accessibility requirements.
- Pricing and payment: base price, surge multiplier, component prices, final amounts, currency, exchange rate, payment status/method/gateway, wallet integration, idempotency key.
- Status and reasons: VARCHAR status with CHECK constraint, no_match_reason required when terminal, cancellation fields.
- Assignment: driver, vehicle, route links; timestamps for driver events.
- Contingency and group booking: flags, original provider, fallback, group leader/size.
- Event orchestration: event participation linkage.
- Metadata and audit: JSONB metadata and audit log; lifecycle timestamps for confirmed/completed/cancelled/archived.
- Constraints: sane pickup time relative to created_at, valid pickup_mode, passenger count bounds, positive price bounds, status CHECK, no_match_reason conditional requirement, uniqueness on idempotency_key and conversion linkage.

```mermaid
classDiagram
class Booking {
+string booking_reference
+bigint user_id
+string provider_type
+bigint provider_id
+string service_type
+jsonb pickup_location
+jsonb dropoff_location
+datetime pickup_time
+int passenger_count
+decimal base_price
+decimal total_amount
+string currency
+string payment_status
+string status
+bigint assigned_driver_id
+bigint assigned_vehicle_id
+jsonb booking_metadata
+jsonb audit_log
+datetime confirmed_at
+datetime completed_at
+datetime cancelled_at
+datetime archived_at
}
```

**Diagram sources**
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)

**Section sources**
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)

### Status Enum and State Machine
The canonical BookingStatus enum includes DRAFT, PENDING_PAYMENT, CONFIRMED, ASSIGNED, DRIVER_EN_ROUTE, PICKUP_ARRIVED, IN_PROGRESS, COMPLETED, CANCELLED, NO_SHOW, DISPUTED, and NO_MATCH. The service enforces a single source of truth for allowed transitions.

Allowed transitions include:
- DRAFT → PENDING_PAYMENT, CANCELLED
- PENDING_PAYMENT → CONFIRMED, CANCELLED
- CONFIRMED → ASSIGNED, NO_MATCH, CANCELLED
- ASSIGNED → DRIVER_EN_ROUTE, CANCELLED
- DRIVER_EN_ROUTE → PICKUP_ARRIVED, CANCELLED
- PICKUP_ARRIVED → IN_PROGRESS, NO_SHOW
- IN_PROGRESS → COMPLETED, DISPUTED
- DISPUTED → COMPLETED, CANCELLED
- NO_MATCH → CONFIRMED (manual retry only)

Terminal states have no outbound edges.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> PENDING_PAYMENT : "validate & reserve"
DRAFT --> CANCELLED : "cancel"
PENDING_PAYMENT --> CONFIRMED : "accept quote & match"
PENDING_PAYMENT --> CANCELLED : "cancel"
CONFIRMED --> ASSIGNED : "assign driver"
CONFIRMED --> NO_MATCH : "matching failed"
CONFIRMED --> CANCELLED : "cancel"
ASSIGNED --> DRIVER_EN_ROUTE : "driver starts"
ASSIGNED --> CANCELLED : "cancel"
DRIVER_EN_ROUTE --> PICKUP_ARRIVED : "arrives"
DRIVER_EN_ROUTE --> CANCELLED : "cancel"
PICKUP_ARRIVED --> IN_PROGRESS : "start ride"
PICKUP_ARRIVED --> NO_SHOW : "no show"
IN_PROGRESS --> COMPLETED : "finish"
IN_PROGRESS --> DISPUTED : "dispute"
DISPUTED --> COMPLETED : "resolve"
DISPUTED --> CANCELLED : "resolve cancel"
NO_MATCH --> CONFIRMED : "retry matching"
COMPLETED --> [*]
CANCELLED --> [*]
NO_SHOW --> [*]
```

**Diagram sources**
- [enums.py:49-61](file://app/utils/enums.py#L49-L61)
- [booking_service.py:185-206](file://app/transport/services/booking_service.py#L185-L206)

**Section sources**
- [enums.py:49-61](file://app/utils/enums.py#L49-L61)
- [booking_service.py:185-206](file://app/transport/services/booking_service.py#L185-L206)

### Booking Creation Flow
Creation validates input, resolves canonical locations, accepts the signed fare quote, checks supply, verifies payment method eligibility, computes estimate, and persists the booking in PENDING_PAYMENT.

Key steps:
- Idempotency dedupe: reuse existing booking if same key and trip fingerprint; reject mismatched reuse.
- Input validation: coordinates must use latitude/longitude; both endpoints must resolve to canonical coordinates.
- Location snapshots: enforce provenance markers and geocode evidence where required.
- Service area enforcement: owner-managed policy at write boundary.
- Fare quote acceptance: load, validate, and accept server-signed road measurement; currency must match quote.
- Estimate calculation: compute base price, surge multiplier, distance, duration.
- Payment method eligibility: non-cash methods must be ready for the exact fare and currency.
- Mode handling: instant uses server clock; scheduled requires local pickup time with minimum lead time.
- Supply check: ensure matchable candidates exist for service type, vehicle class, and passenger count.
- Persistence: create Booking with all required fields and metadata; return public reference.

```mermaid
flowchart TD
Start(["create_booking"]) --> Dedupe["Check idempotency key<br/>and trip fingerprint"]
Dedupe --> Validate["Validate coordinates & locations"]
Validate --> Snapshots["Build canonical location snapshots"]
Snapshots --> Area["Enforce service area policy"]
Area --> Quote["Load & validate fare quote"]
Quote --> Estimate["Calculate estimate & surge"]
Estimate --> Payment["Verify payment method eligibility"]
Payment --> Mode{"instant or scheduled?"}
Mode --> |instant| PickupNow["Set pickup_time = now"]
Mode --> |scheduled| Lead["Resolve local pickup_time<br/>enforce minimum lead"]
PickupNow --> Match["Check matchable candidates"]
Lead --> Match
Match --> Persist["Persist Booking (PENDING_PAYMENT)"]
Persist --> End(["Return booking_reference"])
```

**Diagram sources**
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)

**Section sources**
- [booking_service.py:327-800](file://app/transport/services/booking_service.py#L327-L800)

### Modification Capabilities
Modification surfaces include:
- Passenger count and luggage count updates via edit forms.
- Date/time changes require revalidation against mode and lead-time rules.
- Location updates require new canonical snapshots and geocode evidence.
- Any change that affects fare or supply should trigger re-quoting and re-matching.

Operational guidance:
- Re-validate pickup_time and mode before applying date/time changes.
- Re-resolve canonical locations and re-enforce service area policy.
- Re-check payment method eligibility if fare or currency changes.
- Record changes in metadata and audit log for traceability.

**Section sources**
- [models.py:1018-1057](file://app/transport/models.py#L1018-L1057)
- [booking_service.py:393-564](file://app/transport/services/booking_service.py#L393-L564)

### Cancellation Policies, Refunds, and Penalties
Cancellation behavior includes:
- Standard and late cancellation fees for scheduled bookings.
- No-show fees with grace period.
- Driver-late-cancel credit logic.
- Caps applied as face value in booking currency; FX conversion decision deferred per backlog.

Policy constants:
- Standard rate and cap.
- Late rate and cap.
- No-show rate and cap.
- Grace window for no-show.
- Driver-late-cancel credit rate.

Refund processing:
- Refund amounts are computed based on policy and phase; penalties may apply.
- Idempotency keys prevent duplicate penalty charges.

Currency note:
- Caps are currently face-value in booking currency; base-currency caps and FX evidence are deferred pending product/finance decision.

**Section sources**
- [booking_service.py:47-58](file://app/transport/services/booking_service.py#L47-L58)
- [BACKLOG.md:103-123](file://BACKLOG.md#L103-L123)

### Metadata Handling, Audit Trails, and Data Persistence
Metadata and audit:
- booking_metadata stores operational context such as customer_id, request_id, vehicle_class, timestamps, fare version/effective_from, and matching window cursor.
- audit_log records lifecycle events for traceability.
- Idempotency_key ensures replay safety without mutating rows on successful reads.

Persistence patterns:
- Unique index on idempotency_key (non-null).
- Conversion linkage indexes for ride_request_id and search_cycle_id (nullable-safe uniqueness).
- Lifecycle timestamps (confirmed_at, completed_at, cancelled_at, archived_at) mark key milestones.

**Section sources**
- [models.py:1096-1167](file://app/transport/models.py#L1096-L1167)
- [booking_service.py:778-809](file://app/transport/services/booking_service.py#L778-L809)

### Edge Cases: Concurrent Modifications, Expiration, and Recovery
Concurrency:
- Advisory transaction locks serialize capacity-sensitive operations during coordination.
- Idempotency keys prevent duplicate writes on retries.

Expiration:
- Matching window measured from metadata cursor; back-compat falls back to confirmed_at.
- Minimum lead-time enforcement prevents near-future scheduled pickups.

Recovery:
- Legacy rows without trip fingerprints are rejected for idempotent replay to avoid silent mutation.
- No-match reason required when terminal; app-level guard plus database CHECK constraint.

**Section sources**
- [coordination_contract.py:224-282](file://app/transport/services/coordination_contract.py#L224-L282)
- [booking_service.py:239-275](file://app/transport/services/booking_service.py#L239-L275)
- [booking_service.py:340-385](file://app/transport/services/booking_service.py#L340-L385)
- [models.py:977-994](file://app/transport/models.py#L977-L994)

### Common Operations and Error Handling
Common operations:
- Create booking: validates inputs, accepts quote, checks supply, persists PENDING_PAYMENT.
- Cancel booking: applies policy-based fees and updates status.
- Assign driver: transitions to ASSIGNED and sets driver/vehicle timestamps.
- Complete booking: transitions to COMPLETED and records completion timestamp.

Error handling scenarios:
- Invalid coordinates or missing lat/lng pairs.
- Missing or invalid fare quote token.
- Currency mismatch between quote and request.
- Payment method not ready for fare.
- No matchable supply for selected class/passenger count.
- Scheduled pickup too soon relative to minimum lead time.
- Idempotency key reused with different trip.

Mobile cancellation eligibility:
- Cancellation allowed for ASSIGNED, DRIVER_EN_ROUTE, and PICKUP_ARRIVED statuses.

**Section sources**
- [booking_service.py:387-434](file://app/transport/services/booking_service.py#L387-L434)
- [booking_service.py:583-643](file://app/transport/services/booking_service.py#L583-L643)
- [booking_service.py:645-683](file://app/transport/services/booking_service.py#L645-L683)
- [booking_service.py:692-750](file://app/transport/services/booking_service.py#L692-L750)
- [booking_service.py:756-772](file://app/transport/services/booking_service.py#L756-L772)
- [mobile_api.py:2397-2434](file://app/auth/mobile_api.py#L2397-L2434)

## Dependency Analysis
Transport booking components depend on shared enums, location snapshot builders, fare quote/estimate services, matching service, and payment method eligibility.

```mermaid
graph LR
Enums["Enums (BookingStatus, ServiceType, VehicleClass, Currency, PaymentStatus)"] --> Service["BookingService"]
Models["Booking Model"] --> Service
Geo["Location Snapshots"] --> Service
Fare["Fare Quote & Estimate"] --> Service
Match["Matching Service"] --> Service
Wallet["Payment Methods"] --> Service
Service --> Routes["API Routes"]
Service --> Models
```

**Diagram sources**
- [enums.py:49-165](file://app/utils/enums.py#L49-L165)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)
- [booking_routes.py:194-224](file://app/transport/api/booking_routes.py#L194-L224)

**Section sources**
- [enums.py:49-165](file://app/utils/enums.py#L49-L165)
- [booking_service.py:313-800](file://app/transport/services/booking_service.py#L313-L800)
- [models.py:910-1200](file://app/transport/models.py#L910-L1200)
- [booking_routes.py:194-224](file://app/transport/api/booking_routes.py#L194-L224)

## Performance Considerations
- Use canonical location snapshots to avoid repeated geocoding and ensure consistent queries.
- Leverage indexes on status, user_id, created_at, pickup_time, and booking_reference for common queries.
- Keep metadata compact; store only necessary operational context.
- Avoid unnecessary recomputation of estimates; reuse accepted quote facts.
- Apply advisory locks only around critical sections to minimize contention.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Coordinates validation errors: ensure latitude/longitude are present and numeric; avoid legacy lat/lng keys.
- Fare quote invalid: verify token integrity and that quoted_at is a signed local reference time.
- Currency mismatch: align requested currency with quote currency.
- Payment method not ready: confirm method eligibility for the exact fare and currency.
- No supply: review vehicle class and passenger count; refresh options.
- Scheduled pickup too soon: respect minimum lead time at pickup timezone.
- Idempotency replay conflicts: do not reuse keys with different trips; refresh page to obtain new key.

**Section sources**
- [booking_service.py:387-434](file://app/transport/services/booking_service.py#L387-L434)
- [booking_service.py:583-643](file://app/transport/services/booking_service.py#L583-L643)
- [booking_service.py:645-683](file://app/transport/services/booking_service.py#L645-L683)
- [booking_service.py:692-750](file://app/transport/services/booking_service.py#L692-L750)
- [booking_service.py:340-385](file://app/transport/services/booking_service.py#L340-L385)

## Conclusion
The transport booking lifecycle is governed by a robust model, strict validation, canonical location snapshots, signed fare quote acceptance, supply matching, and an explicit state machine. Idempotency, metadata, and audit logs provide traceability and recovery. Cancellation policies and penalties are enforced with clear rates and caps, while currency conversion remains deferred pending product/finance decisions. Proper error handling and concurrency controls ensure reliable operation under real-world conditions.

[No sources needed since this section summarizes without analyzing specific files]