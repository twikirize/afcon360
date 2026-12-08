# Booking Creation API

<cite>
**Referenced Files in This Document**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/services/abuse_prevention_service.py](file://app/accommodation/services/abuse_prevention_service.py)
- [app/accommodation/services/availability_service.py](file://app/accommodation/services/availability_service.py)
- [app/accommodation/state_machine/policy_evaluator.py](file://app/accommodation/state_machine/policy_evaluator.py)
- [tests/integration/test_booking_idempotency.py](file://tests/integration/test_booking_idempotency.py)
- [templates/accommodation/booking.md](file://templates/accommodation/booking.md)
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

This document describes the booking creation workflow for accommodation bookings. It focuses on:

- The HTTP entry point used by the web checkout flow.
- The request parameters required to create a booking.
- How the system determines the booking flow type and initial status.
- Idempotency handling that prevents duplicate bookings.
- Temporary inventory holds created during checkout.
- Anti-abuse checks that protect properties and guests.
- Practical client implementation guidance, including error handling and integration with pricing calculations.

The documentation is written for both backend engineers integrating with the service and product engineers explaining the guest checkout experience.

## Project Structure

Booking creation is implemented across three layers:

| Layer | Responsibility | Primary File |
|---|---|---|
| HTTP route | Parses form data, creates temporary hold, computes charge amount, calls booking service | `app/accommodation/routes.py` |
| Booking service | Validates inputs, enforces idempotency, checks availability, calculates pricing, persists booking, transitions state | `app/accommodation/services/booking_service.py` |
| Supporting services | Abuse prevention, availability blocking, policy evaluation | `app/accommodation/services/abuse_prevention_service.py`, `app/accommodation/services/availability_service.py`, `app/accommodation/state_machine/policy_evaluator.py` |

```mermaid
graph TB
Client["Client or Web Form"] --> Route["Accommodation Checkout Route"]
Route --> Hold["Temporary Inventory Hold"]
Route --> Service["BookingService.create_booking"]
Service --> Abuse["AbusePreventionService"]
Service --> Availability["AvailabilityService"]
Service --> Pricing["PricingService"]
Service --> State["BookingStateMachine"]
Service --> Database["AccommodationBooking"]
```

**Diagram sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [app/accommodation/services/booking_service.py:232-686](file://app/accommodation/services/booking_service.py#L232-L686)
- [app/accommodation/services/abuse_prevention_service.py:12-74](file://app/accommodation/services/abuse_prevention_service.py#L12-L74)
- [app/accommodation/services/availability_service.py:689-718](file://app/accommodation/services/availability_service.py#L689-L718)

**Section sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [app/accommodation/services/booking_service.py:232-686](file://app/accommodation/services/booking_service.py#L232-L686)

## Core Components

### Booking Creation Entry Point

The primary booking creation path is handled by the accommodation checkout route. For the current web implementation, the route accepts form data from the guest checkout page and delegates most business logic to `BookingService.create_booking`.

Key responsibilities of the route:

- Parse `property_id`, `check_in`, `check_out`, `num_guests`, `rooms_requested`, `payment_method`, and `payment_timing`.
- Create a temporary inventory hold before calling the booking service.
- Compute the immediate charge amount based on payment timing.
- Generate an idempotency key from user, property, dates, guest count, and booking context.
- Call `BookingService.create_booking` with all required fields.
- Handle booking creation errors by releasing the temporary hold and returning a user-facing message.
- Set phase-specific deadlines for hold expiration and approval.

The older template-based checkout example also shows how `idempotency_key` can be derived deterministically from the same input set.

**Section sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [templates/accommodation/booking.md:382-595](file://templates/accommodation/booking.md#L382-L595)

### Booking Service

`BookingService.create_booking` is the authoritative booking creation method. It performs validation, idempotency deduplication, anti-abuse checks, availability verification, pricing calculation, booking persistence, temporary hold creation, and state transitions.

Important behaviors:

- Uses an advisory lock on the property to serialize concurrent booking attempts.
- Rejects invalid date ranges and room requests.
- Returns an existing booking when the same idempotency key is submitted again.
- Enforces occupancy limits per requested room.
- Skips anti-abuse checks in development mode but applies them otherwise.
- Locks inventory rows before checking availability.
- Calculates total pricing through `PricingService`.
- Stores `payment_method`, `payment_timing`, `payment_guaranteed`, and `guarantee_type` on the booking.
- Creates temporary holds unless `skip_hold_creation=True`.
- Transitions the booking through `HELD`, then either `PENDING_APPROVAL` or `PENDING_PAYMENT`.

**Section sources**
- [app/accommodation/services/booking_service.py:150-686](file://app/accommodation/services/booking_service.py#L150-L686)

### Abuse Prevention Service

Anti-abuse protection is optional and controlled by system configuration. When enabled, it checks:

- Maximum pending holds per guest.
- Maximum pending holds per property.
- Booking rate limit per guest.
- Suspicious behavior detection.

In development mode, these checks are skipped to simplify testing.

**Section sources**
- [app/accommodation/services/abuse_prevention_service.py:12-74](file://app/accommodation/services/abuse_prevention_service.py#L12-L74)
- [app/accommodation/services/booking_service.py:336-365](file://app/accommodation/services/booking_service.py#L336-L365)

### Availability Service

Availability and temporary holds are managed by `AvailabilityService`. During booking creation:

- Room-type unit blocks are created when `room_type_id` is present.
- Property-level blocked dates are created when no room type is selected.
- Existing temporary holds can be converted to booked when `skip_hold_creation=True`.
- Expired holds release inventory through `expire_room_holds`.

**Section sources**
- [app/accommodation/services/availability_service.py:689-718](file://app/accommodation/services/availability_service.py#L689-L718)
- [app/accommodation/services/booking_service.py:510-568](file://app/accommodation/services/booking_service.py#L510-L568)

## Architecture Overview

The booking creation architecture separates HTTP routing, business rules, inventory management, and state transitions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Accommodation Checkout Route"
participant Hold as "AvailabilityService"
participant Service as "BookingService"
participant Abuse as "AbusePreventionService"
participant Pricing as "PricingService"
participant State as "BookingStateMachine"
participant DB as "Database"
Client->>Route : POST checkout form
Route->>Hold : Create temporary hold
Route->>Service : create_booking(...)
Service->>DB : Acquire advisory lock
Service->>Service : Validate inputs
Service->>Service : Check idempotency key
Service->>Abuse : Run abuse checks
Service->>Hold : Check availability
Service->>Pricing : Calculate total price
Service->>DB : Insert AccommodationBooking
Service->>Hold : Block inventory or convert hold
Service->>State : Transition to HELD
alt Flow requires host approval
Service->>State : Transition to PENDING_APPROVAL
else Instant flow
Service->>State : Transition to PENDING_PAYMENT
end
Route-->>Client : Booking reference and next step
```

**Diagram sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [app/accommodation/services/booking_service.py:232-686](file://app/accommodation/services/booking_service.py#L232-L686)
- [app/accommodation/services/abuse_prevention_service.py:12-74](file://app/accommodation/services/abuse_prevention_service.py#L12-L74)
- [app/accommodation/services/availability_service.py:689-718](file://app/accommodation/services/availability_service.py#L689-L718)

## Detailed Component Analysis

### Request Parameters

The booking creation endpoint accepts form or JSON-like parameters depending on the caller. The following table documents the core parameters used by the current implementation.

| Parameter | Type | Required | Description |
|---|---|---:|---|
| `property_id` | integer | Yes | Identifier of the accommodation property being booked. |
| `guest_user_id` | integer | Conditional | Identifier of the guest account. May be omitted for unregistered third-party guests. |
| `host_user_id` | integer | Yes | Identifier of the property owner or host. |
| `check_in` | date string | Yes | Check-in date in `YYYY-MM-DD` format. |
| `check_out` | date string | Yes | Check-out date in `YYYY-MM-DD` format. Must be after check-in. |
| `num_guests` | integer | Yes | Number of guests staying in the requested rooms. |
| `rooms_requested` | integer | Yes | Number of rooms requested. Must be at least one. |
| `payment_method` | string | Optional | Payment method such as wallet, card, mobile money, invoice, or cash. |
| `payment_timing` | string | Optional | Payment timing such as `pay_now`, `deposit`, `pay_on_arrival`, or `invoice`. |
| `payment_guaranteed` | boolean | Optional | Indicates whether a payment guarantee exists. |
| `guarantee_type` | string | Optional | Type of guarantee, such as wallet balance or card authorization. |
| `idempotency_key` | string | Recommended | Unique key generated by the client to prevent duplicate bookings. |
| `primary_guest_name` | string | Conditional | Name of the person staying when booking for someone else. |
| `primary_guest_email` | string | Conditional | Email of the person staying when booking for someone else. |
| `primary_guest_phone` | string | Optional | Phone number of the person staying. |
| `special_requests` | string | Optional | Guest special requests passed to the host. |
| `booking_type` | string | Optional | Booking context such as `self`, `third_party`, or `group`. |
| `group_booking_id` | string | Conditional | Group identifier for multi-room bookings. |
| `room_number` | integer | Conditional | Room number within a group booking. |
| `guest_instructions` | string | Optional | Instructions for the guest or host. |
| `ip_address` | string | Optional | Client IP address for audit purposes. |
| `user_agent` | string | Optional | Browser or app user agent for audit purposes. |

**Section sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [app/accommodation/services/booking_service.py:232-271](file://app/accommodation/services/booking_service.py#L232-L271)
- [templates/accommodation/booking.md:454-526](file://templates/accommodation/booking.md#L454-L526)

### Booking Flow Type Determination

The booking flow type controls whether a booking requires host approval or proceeds toward payment immediately. The determination happens inside `BookingService._determine_booking_flow_type`.

Flow types:

| Flow Type | Meaning | Initial Status Effect |
|---|---|---|
| `instant` | Host allows instant booking and payment conditions are satisfied. | Booking moves toward `PENDING_PAYMENT` after being held. |
| `host_approval` | Host requires manual approval. | Booking moves to `PENDING_APPROVAL`. |
| `pay_on_arrival_approval` | Guest chooses pay-on-arrival. Cash risk requires host approval. | Booking moves to `PENDING_APPROVAL`. |
| `deposit_approval` | Guest chooses deposit and payment guarantee is required. | Booking moves to `PENDING_APPROVAL`. |
| `invoice_approval` | Guest chooses invoice. Deferred payment requires host approval. | Booking moves to `PENDING_APPROVAL`. |

Decision logic:

1. If the property uses `host_approval` booking mode, the flow is `host_approval`.
2. If no payment timing is provided, the system checks whether the property allows `pay_now`. If yes, the flow is `instant`; otherwise, it falls back to `host_approval`.
3. `pay_on_arrival` always maps to `pay_on_arrival_approval`.
4. `invoice` always maps to `invoice_approval`.
5. `deposit` maps to `deposit_approval` when a payment guarantee is required.
6. `pay_now` maps to `instant` only if the property allows `pay_now`.
7. Any unrecognized value falls back to `host_approval`.

After creation, the service transitions the booking to `HELD`, then either `PENDING_APPROVAL` or `PENDING_PAYMENT` based on the computed flow type.

```mermaid
flowchart TD
Start["Start Booking Flow"] --> HostMode{"Property booking_mode<br/>is host_approval?"}
HostMode --> |Yes| HostApproval["Return host_approval"]
HostMode --> |No| TimingProvided{"payment_timing provided?"}
TimingProvided --> |No| AllowPayNow{"Policy allow_pay_now?"}
AllowPayNow --> |Yes| Instant["Return instant"]
AllowPayNow --> |No| HostApproval
TimingProvided --> |Yes| TimingValue{"Timing value"}
TimingValue --> |pay_on_arrival| PayOnArrival["Return pay_on_arrival_approval"]
TimingValue --> |invoice| Invoice["Return invoice_approval"]
TimingValue --> |deposit| Deposit["Return deposit_approval"]
TimingValue --> |pay_now| PayNow{"Policy allow_pay_now?"}
PayNow --> |Yes| Instant
PayNow --> |No| HostApproval
TimingValue --> |other| HostApproval
```

**Diagram sources**
- [app/accommodation/services/booking_service.py:161-227](file://app/accommodation/services/booking_service.py#L161-L227)

**Section sources**
- [app/accommodation/services/booking_service.py:161-227](file://app/accommodation/services/booking_service.py#L161-L227)
- [app/accommodation/services/booking_service.py:581-617](file://app/accommodation/services/booking_service.py#L581-L617)
- [app/accommodation/state_machine/policy_evaluator.py:71-102](file://app/accommodation/state_machine/policy_evaluator.py#L71-L102)

### Idempotency Key Handling

Idempotency prevents duplicate bookings when clients retry requests due to network failures or UI double submission.

Behavior:

- The route generates an idempotency key from user identity, property, dates, guest count, and booking context.
- `BookingService.create_booking` checks for an existing booking with the same idempotency key and guest user ID.
- On a match, the service returns the existing booking instead of creating a new one.
- Integration tests verify that repeated submissions return the same booking reference and mark the replay as idempotent.
- A race-condition fallback handles integrity errors by looking up the existing booking.

Clients should generate a unique idempotency key once per checkout session and reuse it for retries.

**Section sources**
- [app/accommodation/routes.py:2159-2172](file://app/accommodation/routes.py#L2159-L2172)
- [app/accommodation/services/booking_service.py:309-318](file://app/accommodation/services/booking_service.py#L309-L318)
- [app/accommodation/services/booking_service.py:667-678](file://app/accommodation/services/booking_service.py#L667-L678)
- [tests/integration/test_booking_idempotency.py:142-176](file://tests/integration/test_booking_idempotency.py#L142-L176)

### Temporary Hold Creation on Inventory

When a guest starts checkout, the system reserves inventory so other users cannot book the same dates.

Hold behavior:

- The route creates a temporary hold before calling the booking service.
- `BookingService.create_booking` creates temporary blocks for either room-type units or property-level blocked dates.
- If `skip_hold_creation=True`, existing temporary holds are converted to booked instead of creating new ones.
- Holds have configurable expiration times.
- Expired holds release inventory through `expire_room_holds`.

```mermaid
flowchart TD
Checkout["Guest submits checkout"] --> HoldCreate["Create temporary hold"]
HoldCreate --> BookingCall["Call BookingService.create_booking"]
BookingCall --> SkipHold{"skip_hold_creation?"}
SkipHold --> |Yes| ConvertHold["Convert existing temporary hold to booked"]
SkipHold --> |No| BlockInventory["Block room-type units or property dates"]
ConvertHold --> Persist["Persist booking record"]
BlockInventory --> Persist
Persist --> Transition["Transition booking state"]
Transition --> Release{"Cancellation or expiry?"}
Release --> |Yes| ReleaseInventory["Release temporary inventory"]
Release --> |No| KeepHold["Keep hold until confirmation or expiry"]
```

**Diagram sources**
- [app/accommodation/routes.py:2100-2116](file://app/accommodation/routes.py#L2100-L2116)
- [app/accommodation/services/booking_service.py:510-568](file://app/accommodation/services/booking_service.py#L510-L568)
- [app/accommodation/services/availability_service.py:689-718](file://app/accommodation/services/availability_service.py#L689-L718)

**Section sources**
- [app/accommodation/routes.py:2100-2116](file://app/accommodation/routes.py#L2100-L2116)
- [app/accommodation/services/booking_service.py:510-568](file://app/accommodation/services/booking_service.py#L510-L568)
- [app/accommodation/services/availability_service.py:689-718](file://app/accommodation/services/availability_service.py#L689-L718)

### Anti-Abuse Prevention Mechanisms

Anti-abuse checks protect both guests and properties from excessive or suspicious booking activity.

Mechanisms:

- **User hold limit**: Prevents a guest from holding too many pending bookings.
- **Property hold limit**: Prevents a single property from being overwhelmed by pending holds.
- **Rate limit**: Prevents rapid repeated booking attempts from the same guest.
- **Suspicious behavior detection**: Provides additional fraud protection when available.

These checks are skipped in development mode but enforced in production-like environments.

**Section sources**
- [app/accommodation/services/abuse_prevention_service.py:12-74](file://app/accommodation/services/abuse_prevention_service.py#L12-L74)
- [app/accommodation/services/booking_service.py:336-365](file://app/accommodation/services/booking_service.py#L336-L365)

### Error Handling for Availability Conflicts

Availability conflicts are detected before the booking is persisted. Common errors include:

- Insufficient units for the requested room count.
- Selected dates not available.
- Invalid date range.
- Property not found or not bookable.
- Occupancy exceeds allowed guests per requested room.

When an availability conflict occurs, the service returns an error message. The route releases any temporary hold created earlier and redirects the client back to the property detail or search page with a user-friendly message.

**Section sources**
- [app/accommodation/services/booking_service.py:294-334](file://app/accommodation/services/booking_service.py#L294-L334)
- [app/accommodation/services/booking_service.py:382-417](file://app/accommodation/services/booking_service.py#L382-L417)
- [app/accommodation/routes.py:2212-2216](file://app/accommodation/routes.py#L2212-L2216)

### Practical Client Implementation Examples

#### Basic Booking Creation Workflow

A typical client workflow should:

1. Load property details and calculate pricing using the pricing service.
2. Collect `property_id`, `check_in`, `check_out`, `num_guests`, `rooms_requested`, and payment options.
3. Generate a stable idempotency key for the checkout session.
4. Submit the booking creation request.
5. Handle success by displaying the booking reference and next steps.
6. Handle failure by showing the specific error and allowing retry with the same idempotency key.

#### Idempotent Retry Pattern

If the client receives a timeout or unknown response:

- Do not generate a new idempotency key.
- Resubmit the same request with the original key.
- Treat a successful response containing the same booking reference as completion.
- Treat an idempotent replay response as confirmation that the booking already exists.

#### Payment Timing Integration

Payment timing affects both charge amount and booking flow:

| Payment Timing | Immediate Charge | Approval Requirement |
|---|---:|---:|
| `pay_now` | Full amount | Depends on flow; often moves toward `PENDING_PAYMENT`. |
| `deposit` | Partial deposit amount | Often requires host approval when guarantee is required. |
| `pay_on_arrival` | No upfront charge | Requires host approval due to cash risk. |
| `invoice` | No upfront charge | Requires host approval because payment is deferred. |

Clients should use the payment options endpoint to determine supported methods and amounts before presenting checkout options.

**Section sources**
- [app/accommodation/routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [app/accommodation/routes.py:2118-2141](file://app/accommodation/routes.py#L2118-L2141)
- [app/accommodation/services/booking_service.py:161-227](file://app/accommodation/services/booking_service.py#L161-L227)
- [tests/integration/test_booking_idempotency.py:142-176](file://tests/integration/test_booking_idempotency.py#L142-L176)

## Dependency Analysis

Booking creation depends on several internal services and models.

```mermaid
graph LR
Routes["accommodation routes"] --> BookingService["BookingService"]
BookingService --> Abuse["AbusePreventionService"]
BookingService --> Availability["AvailabilityService"]
BookingService --> Pricing["PricingService"]
BookingService --> StateMachine["BookingStateMachine"]
BookingService --> PolicyEvaluator["PolicyEvaluator"]
BookingService --> Models["AccommodationBooking"]
Routes --> Hold["RoomHold / BlockedDate"]
```

**Diagram sources**
- [app/accommodation/routes.py:2100-2299](file://app/accommodation/routes.py#L2100-L2299)
- [app/accommodation/services/booking_service.py:232-686](file://app/accommodation/services/booking_service.py#L232-L686)
- [app/accommodation/state_machine/policy_evaluator.py:71-102](file://app/accommodation/state_machine/policy_evaluator.py#L71-L102)

Coupling notes:

- The route depends on `BookingService` for business logic.
- `BookingService` depends on abuse prevention, availability, pricing, and state machine services.
- Policy evaluation reads property booking mode and stored booking flow type.
- Temporary holds interact with `BlockedDate` and `InventoryBlock` records.

**Section sources**
- [app/accommodation/services/booking_service.py:232-686](file://app/accommodation/services/booking_service.py#L232-L686)
- [app/accommodation/state_machine/policy_evaluator.py:71-102](file://app/accommodation/state_machine/policy_evaluator.py#L71-L102)

## Performance Considerations

Booking creation involves multiple database operations and external service calls. Important performance characteristics include:

- Advisory locks serialize concurrent booking attempts for the same property.
- Row-level locking prevents double-booking of the last available room.
- Idempotency checks avoid duplicate writes.
- Anti-abuse checks are skipped in development mode to reduce overhead.
- Temporary holds are created atomically with the booking record.
- Pricing calculation is performed once per booking attempt.

Recommended optimizations:

- Cache property policies where appropriate.
- Use connection pooling for database queries.
- Avoid redundant availability checks by reusing pre-checked data when possible.
- Monitor long-running transactions caused by slow payment processors.
- Log idempotent replays separately from new bookings for observability.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

Common booking creation issues and their causes:

| Symptom | Likely Cause | Resolution |
|---|---|---|
| Duplicate booking reference returned | Idempotency key reused | Reuse the same key; treat response as success. |
| Dates not available | Overlapping confirmed or blocked dates | Change dates or contact host. |
| Too many active bookings | User hold limit exceeded | Complete or wait for pending bookings to expire. |
| High demand on property | Property hold limit exceeded | Retry later. |
| Booking expired | Temporary hold expired | Start checkout again and create a new hold. |
| Payment failed | Insufficient wallet balance or processor error | Update payment method and retry. |
| Invalid state transition | Booking attempted outside valid lifecycle | Follow state machine transitions. |

Debugging tips:

- Check the booking reference returned by the service.
- Inspect the `expires_at` field for temporary holds.
- Review logs for idempotent replay markers.
- Verify `payment_timing` and `payment_guaranteed` values.
- Confirm that `check_out` is strictly after `check_in`.

**Section sources**
- [app/accommodation/services/booking_service.py:309-318](file://app/accommodation/services/booking_service.py#L309-L318)
- [app/accommodation/services/booking_service.py:478-482](file://app/accommodation/services/booking_service.py#L478-L482)
- [app/accommodation/services/abuse_prevention_service.py:19-58](file://app/accommodation/services/abuse_prevention_service.py#L19-L58)

## Conclusion

The accommodation booking creation API is built around a clear separation of concerns:

- The route handles HTTP input, temporary holds, and charge computation.
- The booking service centralizes validation, idempotency, availability, pricing, persistence, and state transitions.
- Abuse prevention protects against excessive or suspicious activity.
- Availability services manage temporary inventory holds and release them on expiry or cancellation.
- Flow type determination ensures the correct initial status based on host policy and guest payment choice.

For reliable client integrations, always provide a stable idempotency key, handle availability conflicts gracefully, respect payment timing semantics, and implement retry logic that preserves the original key.

[No sources needed since this section summarizes without analyzing specific files]