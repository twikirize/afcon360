# Booking Management API

<cite>
**Referenced Files in This Document**
- [app/transport/api/booking_routes.py](file://app/transport/api/booking_routes.py)
- [app/transport/services/booking_service.py](file://app/transport/services/booking_service.py)
- [app/transport/routes.py](file://app/transport/routes.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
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
This document provides comprehensive API documentation for booking management endpoints across the Transport and Accommodation modules. It covers HTTP methods, URL patterns, request/response schemas, booking modes (instant vs scheduled), payment processing, passenger details, special requirements, state machine transitions, validation rules, business logic enforcement, idempotency, transaction boundaries, rollback procedures, and practical client implementation examples.

## Project Structure
The booking management surface is implemented primarily under:
- Transport REST API: `app/transport/api/booking_routes.py`
- Transport service layer: `app/transport/services/booking_service.py`
- Transport web routes: `app/transport/routes.py`
- Accommodation booking model and cancellation logic: `app/accommodation/models/booking.py`
- Accommodation web routes: `app/accommodation/routes.py`

```mermaid
graph TB
subgraph "Transport Module"
TAPI["Booking REST API<br/>app/transport/api/booking_routes.py"]
TSVC["Booking Service<br/>app/transport/services/booking_service.py"]
TRoutes["Web Routes<br/>app/transport/routes.py"]
end
subgraph "Accommodation Module"
AMODEL["Booking Model & Cancellation<br/>app/accommodation/models/booking.py"]
ARoutes["Web Routes<br/>app/accommodation/routes.py"]
end
TAPI --> TSVC
TRoutes --> TSVC
TRoutes --> TAPI
ARoutes --> AMODEL
```

**Diagram sources**
- [app/transport/api/booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/transport/routes.py:78-103](file://app/transport/routes.py#L78-L103)
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)
- [app/accommodation/routes.py:78-95](file://app/accommodation/routes.py#L78-L95)

**Section sources**
- [app/transport/api/booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/transport/routes.py:78-103](file://app/transport/routes.py#L78-L103)
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)
- [app/accommodation/routes.py:78-95](file://app/accommodation/routes.py#L78-L95)

## Core Components
- Transport Booking REST API:
  - List and create bookings (admin).
  - Detail, update, soft-delete (admin).
  - Status transitions (admin).
  - Assignment via canonical claim (admin).
  - Payment reconciliation (admin) and rider wallet settlement retry (rider).
  - Route association (admin).
- Transport Booking Service:
  - Canonical status transition enforcement with a single source of truth for allowed edges.
  - Terminal transitions trigger canonical release of driver/vehicle resources.
  - Location coordinate validation and canonical snapshot building.
- Accommodation Booking Model:
  - Cancellation policy resolution and refund calculation.
  - State machine integration for confirm/cancel.

**Section sources**
- [app/transport/api/booking_routes.py:101-234](file://app/transport/api/booking_routes.py#L101-L234)
- [app/transport/api/booking_routes.py:285-425](file://app/transport/api/booking_routes.py#L285-L425)
- [app/transport/api/booking_routes.py:432-551](file://app/transport/api/booking_routes.py#L432-L551)
- [app/transport/api/booking_routes.py:558-811](file://app/transport/api/booking_routes.py#L558-L811)
- [app/transport/api/booking_routes.py:818-868](file://app/transport/api/booking_routes.py#L818-L868)
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/transport/services/booking_service.py:1641-1760](file://app/transport/services/booking_service.py#L1641-L1760)
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)

## Architecture Overview
The Transport booking lifecycle is enforced by a central service that validates all state transitions and coordinates resource assignment/release. The REST API exposes admin and rider-facing operations, while web routes provide UI flows and cross-module coordination (e.g., accommodation pane data).

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "Booking REST API"
participant Svc as "Booking Service"
participant DB as "Database"
Client->>API : POST /api/transport/bookings (admin)
API->>Svc : Create booking (mode, locations, pricing)
Svc->>DB : Persist booking row
DB-->>Svc : Row created
Svc-->>API : Booking reference + summary
API-->>Client : 201 Created
Client->>API : POST /api/transport/bookings/{id}/status (admin)
API->>Svc : Transition status
Svc->>DB : Validate edge, update timestamps, audit_log
DB-->>Svc : Committed
Svc-->>API : Refreshed booking (+ optional release)
API-->>Client : 200 OK
```

**Diagram sources**
- [app/transport/api/booking_routes.py:169-234](file://app/transport/api/booking_routes.py#L169-L234)
- [app/transport/api/booking_routes.py:432-484](file://app/transport/api/booking_routes.py#L432-L484)
- [app/transport/services/booking_service.py:1641-1760](file://app/transport/services/booking_service.py#L1641-L1760)

## Detailed Component Analysis

### Transport Booking Creation (Admin)
- Method: POST
- URL: /api/transport/bookings
- Authentication: Admin required
- Request body fields:
  - user_id: integer
  - service_type: string
  - provider_type: string
  - pickup_location: object with latitude/longitude (canonical)
  - dropoff_location: object with latitude/longitude (canonical)
  - passenger_count: integer
  - base_price: number
  - subtotal: number
  - total_amount: number
  - final_price: number
  - pickup_mode: "instant" or "scheduled" (optional)
  - pickup_time: datetime (required when not instant)
- Response:
  - success: boolean
  - data: booking object (includes booking_reference)
  - status: 201 on success

Validation and business rules:
- pickup_mode must be "instant" or "scheduled".
- For non-instant mode, pickup_time is required.
- Locations are validated to require both latitude and longitude; legacy lat/lng keys are rejected.
- Instant mode sets pickup_time and request_received_at to current UTC time.
- On validation failure, returns 400 with error message.

Idempotency and transactions:
- Each call creates a new booking; clients should generate unique references upstream if needed.
- Errors roll back the session before returning errors.

**Section sources**
- [app/transport/api/booking_routes.py:169-234](file://app/transport/api/booking_routes.py#L169-L234)
- [app/transport/services/booking_service.py:92-115](file://app/transport/services/booking_service.py#L92-L115)

### Transport Booking Detail, Update, Soft-Delete (Admin)
- GET /api/transport/bookings/{booking_reference}
  - Requires login; owner or admin only.
  - Returns booking detail, driver display, vehicle, route, payments, incidents, rating.
  - Non-admin responses strip internal identifiers and sensitive metadata.
- PUT /api/transport/bookings/{booking_reference}
  - Admin only.
  - Updatable fields include instructions, contact info, special_requirements, accessibility_requirements, passenger_count, luggage_count, booking_metadata.
- DELETE /api/transport/bookings/{booking_reference}
  - Admin only.
  - Rejects active assignments (returns 409 with code "active_assignment").
  - Clears assigned_driver_id/assigned_vehicle_id if present before soft-deletion.

Response shapes:
- success: boolean
- data: booking object or null
- error/code: present on failures

**Section sources**
- [app/transport/api/booking_routes.py:285-425](file://app/transport/api/booking_routes.py#L285-L425)

### Transport Booking Status Transitions (Admin)
- POST /api/transport/bookings/{booking_id}/status
- Authentication: Admin required
- Request body:
  - status: one of the allowed next states from the current status
  - reason: optional string
- Response:
  - success: boolean
  - data: refreshed booking
  - release: optional result when terminal transitions release resources

State machine:
- Enforced by a single source of truth mapping current status to allowed targets.
- Terminal transitions (completed/cancelled) on assigned bookings trigger canonical release of driver/vehicle resources within the same transaction.
- Invalid transitions return 422 with allowed_transitions list.
- Dispatch-related conflicts return 409 with typed code.

```mermaid
flowchart TD
Start(["Transition Request"]) --> Validate["Validate status enum"]
Validate --> Allowed{"Allowed transition?"}
Allowed --> |No| Err422["Return 422 with allowed_transitions"]
Allowed --> |Yes| CheckTerminal{"Terminal + assigned?"}
CheckTerminal --> |Yes| Release["Canonical release(driver/vehicle)"]
CheckTerminal --> |No| Update["Update status + timestamps + audit_log"]
Release --> Commit["Commit transaction"]
Update --> Commit
Commit --> Success["Return refreshed booking (+release if any)"]
```

**Diagram sources**
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/transport/services/booking_service.py:1641-1760](file://app/transport/services/booking_service.py#L1641-L1760)

**Section sources**
- [app/transport/api/booking_routes.py:432-484](file://app/transport/api/booking_routes.py#L432-L484)
- [app/transport/services/booking_service.py:1641-1760](file://app/transport/services/booking_service.py#L1641-L1760)

### Transport Booking Assignment (Admin)
- POST /api/transport/bookings/{booking_id}/assign
- Authentication: Admin required
- Request body:
  - driver_id: integer (required)
  - vehicle_id: integer (optional; defaults to driver’s current vehicle)
  - force: boolean (optional)
- Behavior:
  - Uses canonical dispatch claim primitive.
  - Atomic assignment; concurrent claims or cancellations win and yield typed 409.
  - Unauthorized attempts return 403; conflicts return 409.

**Section sources**
- [app/transport/api/booking_routes.py:491-551](file://app/transport/api/booking_routes.py#L491-L551)

### Transport Payments and Settlement
- GET /api/transport/bookings/{booking_id}/payments
  - Lists payment records for a booking; includes total_paid computed from captured payments.
- POST /api/transport/bookings/{booking_id}/payments
  - Admin-only reconciliation endpoint to create a pending payment record.
  - Validates method, currency, amount against stored booking values.
  - Refuses CAPTURED status creation; only PENDING records allowed here.
  - Returns 409 with specific codes for mismatches or duplicates.
- POST /api/transport/rides/{booking_reference}/payment/settle-wallet
  - Rider-only retry for completed trips using Wallet payment.
  - Derives amount/currency/method from stored booking; cannot set CAPTURED directly.
  - Idempotent replay returns success with idempotent_replay flag when already captured.

Transaction and idempotency:
- Reconciliation uses row-level locking on the booking row.
- Settlement retries are safe to repeat; server detects already-captured state.

**Section sources**
- [app/transport/api/booking_routes.py:558-811](file://app/transport/api/booking_routes.py#L558-L811)

### Transport Route Association (Admin)
- GET /api/transport/bookings/{booking_id}/route
  - Returns assigned scheduled route or null.
- POST /api/transport/bookings/{booking_id}/route
  - Assigns an active scheduled route; checks capacity against passenger_count.
  - Updates route availability atomically with booking assignment.

**Section sources**
- [app/transport/api/booking_routes.py:818-868](file://app/transport/api/booking_routes.py#L818-L868)

### Accommodation Booking Cancellation and Policy
- Cancellation flow:
  - Model method enforces cancellable statuses and resolves effective cancellation policy from snapshots or property/system defaults.
  - Computes refund/fine based on phase (pre-checkin/mid-stay/no-show) and policy rules.
  - Updates cancellation timestamps, reasons, and payment status when applicable.

Business rules:
- Cancellability depends on current status and policy snapshot.
- Refund amounts are quantized and tied to payment status updates.

**Section sources**
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)
- [app/accommodation/models/booking.py:535-649](file://app/accommodation/models/booking.py#L535-L649)

### Cross-Module Coordination (Transport <-> Accommodation)
- Read-side panes:
  - Transport booking show page loads passenger accommodation assignment summaries.
  - Accommodation guest roster loads transport assignment summaries.
- Write-side assignment:
  - Transport assigns accommodation booking reference to a passenger; Accommodation revalidates ownership/status/room/capacity atomically.
  - Available lists are convenience data; authoritative checks occur at assignment time.

Error handling:
- Coordination errors return structured JSON with code and message.

**Section sources**
- [app/transport/routes.py:1773-1806](file://app/transport/routes.py#L1773-L1806)
- [app/transport/routes.py:1885-1907](file://app/transport/routes.py#L1885-L1907)
- [app/accommodation/routes.py:3114-3130](file://app/accommodation/routes.py#L3114-L3130)

## Dependency Analysis
```mermaid
classDiagram
class BookingREST {
+list()
+create()
+detail()
+update()
+delete()
+status()
+assign()
+payments_get()
+payments_post()
+settle_wallet()
+route_get()
+route_post()
}
class BookingService {
+transition_status()
+mark_no_match()
+_validate_booking_location_coordinates()
+STATUS_TRANSITIONS
}
class AccommodationBookingModel {
+confirm()
+cancel()
+get_cancellation_quote()
}
BookingREST --> BookingService : "delegates"
BookingService --> AccommodationBookingModel : "policy concepts similar"
```

**Diagram sources**
- [app/transport/api/booking_routes.py:101-868](file://app/transport/api/booking_routes.py#L101-L868)
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)

**Section sources**
- [app/transport/api/booking_routes.py:101-868](file://app/transport/api/booking_routes.py#L101-L868)
- [app/transport/services/booking_service.py:185-236](file://app/transport/services/booking_service.py#L185-L236)
- [app/accommodation/models/booking.py:497-520](file://app/accommodation/models/booking.py#L497-L520)

## Performance Considerations
- Use pagination and filtering on listing endpoints to avoid large payloads.
- Prefer reference-based lookups (booking_reference) where supported to reduce ID exposure.
- Avoid repeated calls to status transitions; rely on idempotent settlement retries for payments.
- Coordinate cross-module reads (panes) efficiently; they are read-only and revalidated on writes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid status transition:
  - Symptom: 422 response with allowed_transitions.
  - Action: Choose a status from the allowed list returned in the response.
- Active assignment prevents deletion:
  - Symptom: 409 with code "active_assignment".
  - Action: Cancel or complete the booking first; use status transitions which trigger canonical release.
- Payment reconciliation mismatch:
  - Symptom: 409 with codes like "payment_method_mismatch", "payment_currency_mismatch", "payment_amount_mismatch", "payment_record_exists".
  - Action: Ensure method, currency, and amount match the stored booking exactly; reconcile only pending records.
- Wallet settlement unavailable:
  - Symptom: 503 with code "wallet_payment_unavailable".
  - Action: Retry later; trip remains completed and unpaid until successful settlement.

**Section sources**
- [app/transport/api/booking_routes.py:432-484](file://app/transport/api/booking_routes.py#L432-L484)
- [app/transport/api/booking_routes.py:558-811](file://app/transport/api/booking_routes.py#L558-L811)

## Conclusion
The booking management APIs enforce strict validation, canonical state transitions, and atomic resource management. Admin endpoints manage the full lifecycle, while rider endpoints support safe settlement retries. Cross-module coordination ensures consistency between transport and accommodation assignments. Clients should follow the documented schemas, handle typed error codes, and respect idempotency and transaction semantics.