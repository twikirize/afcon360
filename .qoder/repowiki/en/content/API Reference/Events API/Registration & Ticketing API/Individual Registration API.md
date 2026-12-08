# Individual Registration API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [services.py](file://app/events/services.py)
- [models.py](file://app/events/models.py)
- [payment_service.py](file://app/events/payment_service.py)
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
This document provides detailed API documentation for individual event registration endpoints, focusing on the POST /api/<identifier>/register endpoint used for single attendee registrations. It explains request parameters, validation rules, response schemas, and the end-to-end registration flow from form submission to confirmation. It also covers CSRF protection, rate limiting, duplicate prevention, state transitions for registration status, capacity validation, authentication requirements, user context validation, and integration with the canonical identity system for pre-filling attendee data. Practical examples illustrate JSON request/response formats and error handling for common scenarios such as sold-out events, expired registrations, and existing registrations.

## Project Structure
The registration feature is implemented within the Events module:
- Route definitions and HTTP handling live in app/events/routes.py.
- Business logic, gate checks, and service methods are in app/events/services.py.
- Data models and constraints are defined in app/events/models.py.
- Payment processing and inventory coordination are handled by app/events/payment_service.py.

```mermaid
graph TB
Client["Client App"] --> Routes["Flask Routes<br/>app/events/routes.py"]
Routes --> Service["EventService<br/>app/events/services.py"]
Service --> Models["EventRegistration Model<br/>app/events/models.py"]
Service --> Payment["EventPaymentService<br/>app/events/payment_service.py"]
Payment --> Inventory["Inventory/Reservations"]
Service --> DB["Database"]
```

**Diagram sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

**Section sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Core Components
- Registration route handler: Validates input, enforces booking type, checks duplicates, coordinates payment or free registration, and returns a JSON response or redirects to confirmation.
- EventService: Provides registration gates (expired, capacity), idempotency guard, ticket resolution, and registration creation helpers.
- EventRegistration model: Defines database constraints, unique keys, indexes, and status constants.
- EventPaymentService: Coordinates capacity reservation, payment, registration creation, and compensating refunds on failure.

Key responsibilities:
- Input parsing supports both JSON and form submissions.
- Booking types include SELF, GROUP, and THIRD_PARTY.
- Paid events use payment service; free events use direct registration.
- Group bookings support multiple attendees with email-based duplicate checks.
- Confirmation page uses session-stored registration data and QR code generation.

**Section sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Architecture Overview
The registration flow integrates route-level validation, service-level business rules, and payment/inventory coordination. The sequence below maps actual code paths for paid and free registrations.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes<br/>routes.py"
participant Service as "EventService<br/>services.py"
participant Payment as "EventPaymentService<br/>payment_service.py"
participant DB as "Database"
Client->>Routes : POST /events/<identifier>/register
Routes->>Routes : Validate booking_type, parse JSON/form
Routes->>Service : _registration_gate_error(event, ticket_type_id)
alt Paid event with ticket_type_id
Routes->>Payment : process_ticket_purchase(...)
Payment->>DB : decrement_capacity(...)
Payment-->>Routes : success + registrations
Routes->>DB : query registration_ref
Routes-->>Client : JSON {success, registration_ref, redirect}
else Free event
Routes->>Service : register_for_event(...)
Service->>DB : create registration
Service-->>Routes : registration_ref
Routes-->>Client : JSON {success, registration_ref, redirect}
end
```

**Diagram sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Detailed Component Analysis

### Endpoint: POST /events/<identifier>/register
- Authentication: Requires login via Flask-Login and fresh user check.
- Identifier resolution: Accepts slug; event lookup occurs before processing.
- Request body: Supports both JSON and form-encoded payloads.
- Booking type: SELF, GROUP, THIRD_PARTY validated at route boundary.
- Duplicate prevention:
  - SELF: Prevents re-registration by user for the same event.
  - GROUP: Email-based duplicate checks for additional attendees.
- Capacity validation:
  - Ticket tier capacity enforced via service and inventory.
  - Event max capacity enforced via service.
- Payment flow:
  - Paid events call payment service to reserve capacity, charge, and create registrations.
  - Compensating refund on registration failure for wallet payments.
- Free flow:
  - Direct registration via service without payment.
- Response:
  - JSON for AJAX requests with success flag, registration_ref, and redirect URL.
  - Redirect to confirmation page for non-AJAX requests.

Request parameters (JSON or form):
- full_name: string, required for third-party/group attendees; may be pre-filled from canonical identity.
- email: string, required for third-party/group attendees; must be unique per event.
- phone: string, optional.
- nationality: string, optional.
- ticket_type_id: integer, required for paid events; ignored if no ticket types exist.
- booking_type: string, one of SELF, GROUP, THIRD_PARTY.
- group_attendees_data: JSON array for GROUP bookings; each item includes name, email, phone, nationality.
- discount_code: string, optional.
- payment_method: string, default wallet; used for paid events.
- mobile_money_operator: string, optional.
- mobile_money_phone: string, optional.

Validation rules:
- booking_type must be valid enum value.
- For SELF, user cannot already have a registration for the event.
- For GROUP, total attendees capped by server-side limit; missing name/email skipped or errors collected.
- For paid events, ticket_type_id must exist; capacity checked before payment.
- For third-party, attendee fields mapped into data payload.

Response schema (JSON):
- success: boolean
- registration_ref: string (present on success)
- redirect: string (URL to confirmation page)
- message: string (optional)
- errors: array (for partial failures in GROUP bookings)

Error handling:
- Sold out: Returns error indicating ticket tier sold out.
- Expired event: Returns 410 with error that registration closed.
- Existing registration: Returns 409 for SELF duplicate.
- Invalid booking_type: Returns 400.
- Unexpected errors: Returns 500 with generic message.

CSRF protection:
- The application initializes CSRF via extensions; ensure CSRF tokens are included when submitting forms from browsers.

Rate limiting:
- A Redis-backed rate limiter helper exists; it fails open if Redis is unavailable. Apply per-user or per-event keys as needed.

Authentication and user context:
- Requires authenticated user; current_user.id used throughout.
- Canonical identity prefill reads person data from UserProfile for full_name, email, phone, nationality.

Integration with canonical identity:
- GET path pre-fills form fields using get_canonical_identity(current_user).
- POST path can accept these fields directly; they are persisted into registration.

Practical examples:
- Successful paid registration (JSON):
  - Request:
    - {
      "ticket_type_id": 123,
      "booking_type": "SELF",
      "payment_method": "wallet",
      "full_name": "Jane Doe",
      "email": "jane@example.com",
      "phone": "+254700000000",
      "nationality": "Kenyan"
    }
  - Response:
    - {
      "success": true,
      "registration_ref": "ER-EVENT-00000001",
      "redirect": "/events/registration-confirmation/ER-EVENT-00000001"
    }
- Sold-out event:
  - Response:
    - {
      "success": false,
      "error": "Ticket tier 'General' is sold out"
    }
- Expired registration:
  - Response:
    - {
      "success": false,
      "error": "Event registration closed. This event has already ended."
    },
    - Status: 410
- Existing registration (SELF):
  - Response:
    - {
      "success": false,
      "error": "You are already registered for this event"
    },
    - Status: 409

State transitions for registration status:
- Default status upon successful registration is confirmed.
- Additional statuses include pending_payment, cancelled, checked_in, no_show, expired.
- Payment failures may result in pending_payment or refunded states depending on flow.

Capacity validation:
- Ticket tier capacity enforced via inventory decrement; exceptions indicate exhaustion.
- Event max capacity enforced via service count checks.

Group bookings:
- Server-side cap on inline group size; larger groups require bulk upload.
- Email-based duplicate checks prevent re-registering the same attendee.
- Session stores group registrations and errors for confirmation display.

Confirmation page:
- Retrieves registration by registration_ref.
- Permission check allows attendee, booker, or organizer.
- Displays QR code and group details if applicable.

**Section sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

### Class Diagram: EventRegistration Model
```mermaid
classDiagram
class EventRegistration {
+BigInteger seq_number
+String registration_ref
+BigInteger event_id
+BigInteger ticket_type_id
+BigInteger user_id
+BigInteger guest_id
+String full_name
+String email
+String phone
+String nationality
+String id_number
+String id_type
+String ticket_type
+String ticket_number
+String qr_token
+Numeric registration_fee
+String payment_status
+String wallet_txn_id
+String status
+DateTime checked_in_at
+BigInteger checked_in_by_id
+String discount_code_applied
+Numeric discount_amount
+String registered_by
+Text notes
+BigInteger booked_by_user_id
+String booking_type
+String group_booking_id
+String group_label
+BigInteger attendee_user_id
+Integer group_index
+is_checked_in_flag() bool
+is_confirmed_flag() bool
+is_cancelled_flag() bool
+registered_by_display() str
+generate_refs(event_slug, sequence) void
}
```

**Diagram sources**
- [models.py:654-849](file://app/events/models.py#L654-L849)

### Flowchart: Registration Gate and Capacity Validation
```mermaid
flowchart TD
Start(["Function Entry"]) --> ParseInput["Parse JSON/Form Data"]
ParseInput --> ValidateBookingType{"Valid booking_type?"}
ValidateBookingType --> |No| Return400["Return 400 Invalid booking_type"]
ValidateBookingType --> |Yes| CheckSelfDup{"SELF duplicate?"}
CheckSelfDup --> |Yes| Return409["Return 409 Already registered"]
CheckSelfDup --> |No| ResolveTicket["Resolve ticket_type_id"]
ResolveTicket --> GateCheck{"Gate error?"}
GateCheck --> |Yes| Return410["Return 410 Gate error (expired/capacity)"]
GateCheck --> |No| IsPaid{"Paid event?"}
IsPaid --> |Yes| ReserveCapacity["Reserve capacity"]
ReserveCapacity --> ProcessPayment["Process payment"]
ProcessPayment --> CreateReg["Create registrations"]
CreateReg --> Success["Return success + ref"]
IsPaid --> |No| FreeReg["Free registration"]
FreeReg --> Success
ReserveCapacity --> |Failure| Refund["Compensating refund (wallet)"]
Refund --> ReturnError["Return error with refund notice"]
```

**Diagram sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Dependency Analysis
- Route dependencies:
  - Imports EventService, SoldOutException, EventRegistration, TicketType, Waitlist.
  - Uses ContextType and decorators for authentication and context enforcement.
  - Integrates redis_client for rate limiting and idempotency guard.
- Service dependencies:
  - Uses db.session, redis_client, and time utilities.
  - Integrates trust service and attendee account helpers.
- Payment dependencies:
  - Coordinates with inventory decrement/increment and wallet refund flows.
- Model dependencies:
  - Enforces unique constraints and indexes for referential integrity and performance.

```mermaid
graph TB
Routes["routes.py"] --> Services["services.py"]
Routes --> Models["models.py"]
Routes --> Payment["payment_service.py"]
Services --> Models
Services --> Payment
Payment --> Models
```

**Diagram sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

**Section sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [models.py:654-849](file://app/events/models.py#L654-L849)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Performance Considerations
- Use Redis-backed rate limiting and idempotency guards where available; they fail open to avoid blocking legitimate traffic.
- Prefer JSON payloads for AJAX requests to reduce overhead and enable structured responses.
- Avoid large inline group sizes; enforce server-side caps and use bulk upload for larger groups.
- Ensure proper indexing on event_id, user_id, email, and status columns to optimize queries during duplicate checks and capacity counting.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Sold-out event:
  - Symptom: Error indicates ticket tier sold out.
  - Resolution: Verify ticket capacity and current counts; adjust capacity or waitlist strategy.
- Expired registration:
  - Symptom: 410 response stating registration closed.
  - Resolution: Confirm event end_date and venue timezone; update registration deadlines if needed.
- Existing registration:
  - Symptom: 409 response for SELF duplicate.
  - Resolution: Inform user they are already registered; provide link to confirmation or cancellation flow.
- Payment failure:
  - Symptom: Error after capacity reservation.
  - Resolution: Check wallet refund logs; retry registration or notify user.
- Rate limiting:
  - Symptom: Requests allowed due to Redis unavailability.
  - Resolution: Ensure Redis is configured; monitor warnings and consider stricter limits per user/event.

**Section sources**
- [routes.py:659-1109](file://app/events/routes.py#L659-L1109)
- [services.py:1701-1738](file://app/events/services.py#L1701-L1738)
- [payment_service.py:189-263](file://app/events/payment_service.py#L189-L263)

## Conclusion
The POST /events/<identifier>/register endpoint provides a robust, secure, and scalable mechanism for individual event registrations. It enforces authentication, validates inputs, prevents duplicates, manages capacity, and integrates payment processing with compensating refunds. The confirmation page completes the flow by displaying QR codes and group details. Proper configuration of CSRF, rate limiting, and Redis ensures reliability under load. Adhering to the documented request parameters, validation rules, and error handling will help clients integrate successfully and handle edge cases gracefully.

[No sources needed since this section summarizes without analyzing specific files]