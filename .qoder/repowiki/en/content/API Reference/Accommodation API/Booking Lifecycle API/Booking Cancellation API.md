# Booking Cancellation API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [native_booking_service.py](file://app/accommodation/services/native_booking_service.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [cancellation_policy.py](file://app/accommodation/models/cancellation_policy.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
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
This document provides comprehensive API documentation for booking cancellation endpoints in the accommodation module. It covers HTTP methods, URL patterns, request and response schemas, cancellation policy enforcement, timing-based refund calculations, penalty application, inventory release, payment reversal workflows, and status transitions through the booking state machine. It also documents guest-initiated, host-initiated, and administrative override scenarios with practical examples.

## Project Structure
Cancellation functionality spans several layers:
- HTTP entry points expose mobile and web routes.
- Native service adapters translate client requests into service calls.
- The booking service enforces authorization, policy quoting, inventory release, state transitions, and refund workflow metadata.
- Policy models compute refunds, fines, and phases.
- The booking model exposes quote helpers and legacy fallbacks.
- The state machine defines valid transitions to `CANCELLED`.

```mermaid
graph TB
Client["Client App"] --> MobileAPI["Mobile API<br/>POST /accommodation/bookings/{reference}/cancel"]
Client --> WebHost["Web Host Routes<br/>POST /host/property/{id}/booking/{id}/cancel"]
MobileAPI --> NativeService["NativeAccommodationService.cancel_booking"]
NativeService --> BookingService["BookingService.cancel_booking"]
BookingService --> PolicyModel["CancellationPolicy.calculate_quote"]
BookingService --> BookingModel["AccommodationBooking.get_cancellation_quote"]
BookingService --> StateMachine["BookingStateMachine.transition(CANCELLED)"]
BookingService --> Inventory["BlockedDate + RoomType blocks"]
BookingService --> Marketplace["MarketplaceService.sign_*"]
BookingService --> Notification["booking_cancelled signal"]
```

**Diagram sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

**Section sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Core Components
- Mobile cancellation endpoint: POST `/accommodation/bookings/{booking_reference}/cancel`
  - Requires bearer token and idempotency key.
  - Delegates to native service adapter.
- Native service adapter: `NativeAccommodationService.cancel_booking`
  - Resolves booking by reference, authorizes caller, and invokes `BookingService.cancel_booking`.
- Booking service cancellation: `BookingService.cancel_booking`
  - Row-locks booking, validates actor, computes cancellation quote, releases inventory, transitions state, persists cancellation outcome snapshot, records host violations if applicable, creates pay-on-arrival penalties when needed, emits notification signal.
- Cancellation policy engine: `CancellationPolicy.calculate_quote`
  - Determines phase (pre-checkin, mid-stay, no-show), refundable base, refund amount, fine, and message based on policy type and timing.
- Booking model quote helper: `AccommodationBooking.get_cancellation_quote`
  - Resolves effective policy context and delegates to policy calculation; enforces user-type permissions.
- State machine: `BookingStateMachine.transition`
  - Enforces allowed transitions to `CANCELLED` from DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN.

**Section sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Architecture Overview
The cancellation flow is a coordinated sequence across HTTP, service, policy, and persistence layers.

```mermaid
sequenceDiagram
participant Client as "Client"
participant MobileAPI as "Mobile API"
participant NativeSvc as "NativeAccommodationService"
participant BookingSvc as "BookingService"
participant Policy as "CancellationPolicy"
participant Booking as "AccommodationBooking"
participant State as "BookingStateMachine"
participant Inv as "Inventory"
participant Market as "MarketplaceService"
participant Notify as "Notification Signal"
Client->>MobileAPI : POST /accommodation/bookings/{ref}/cancel {reason, idempotency_key}
MobileAPI->>NativeSvc : cancel_booking(user, ref, reason, ip, ua, idem)
NativeSvc->>BookingSvc : cancel_booking(booking_id, user_id, reason, ip, ua, idem)
BookingSvc->>Booking : row lock select_for_update()
BookingSvc->>Booking : get_cancellation_quote(cancelled_by_user_type)
Booking->>Policy : calculate_quote(total, paid, timing, dates, phase)
Policy-->>Booking : refund, fine, phase, message
Booking-->>BookingSvc : quote result
BookingSvc->>Inv : delete BlockedDate + release room type blocks
BookingSvc->>State : transition(CANCELLED)
BookingSvc->>Market : sign cancellation outcome & refund workflow
BookingSvc->>Notify : booking_cancelled.send(...)
BookingSvc-->>NativeSvc : success, message, refundable_cash_amount
NativeSvc-->>MobileAPI : result
MobileAPI-->>Client : {success, data}
```

**Diagram sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)

## Detailed Component Analysis

### HTTP Endpoints

#### Guest or platform-initiated cancellation via mobile API
- Method: `POST`
- Path: `/accommodation/bookings/{booking_reference}/cancel`
- Authentication: Bearer token required (`_bearer_required("user")`)
- Rate limit: 5 per minute per remote address
- Request body:
  - `reason`: optional string
  - `idempotency_key`: required string (8–128 chars); can also be provided via header `Idempotency-Key`
- Response:
  - Success: `{ "success": true, "data": <result> }`
  - Error: `{ "success": false, "error": "<code>", "message": "<message>" }` with appropriate HTTP status codes

Notes:
- The endpoint validates idempotency key length and forwards all inputs to the native service adapter.
- On failure, it returns standardized error responses and logs exceptions.

**Section sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)

#### Host-initiated cancellation via web route
- Method: `POST`
- Path: `/accommodation/host/property/{property_id}/booking/{booking_id}/cancel`
- Authorization: Host identity enforced; tests verify cross-property and cross-org access are denied.
- Request body:
  - `reason`: string
- Behavior:
  - Validates that the booking belongs to the property context.
  - Delegates to the same cancellation service path used by guests.

Notes:
- Tests assert 404 when attempting to cancel a booking not bound to the property URL.
- Successful cancellations redirect back to the host property dashboard.

**Section sources**
- [test_org10_adversarial_cross_property.py:615-672](file://tests/test_org10_adversarial_cross_property.py#L615-L672)

### Service Layer: Native Adapter and Booking Service

#### NativeAccommodationService.cancel_booking
- Resolves booking by `booking_reference`.
- Authorizes caller against guest-related fields: `guest_user_id`, `booked_by_user_id`, `primary_guest_id`, `booking_owner_id`.
- Calls `BookingService.cancel_booking` with normalized inputs.
- Returns structured result or raises `NativeAccommodationError`.

**Section sources**
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)

#### BookingService.cancel_booking
Key responsibilities:
- Row-locking: Uses `select_for_update()` on the booking row to prevent concurrent cancellations.
- Authorization: Allows cancellation only by authorized actors:
  - `booking_owner_id`, `booked_by_user_id`, `guest_user_id`, `primary_guest_id`, `host_user_id`.
- Quoting: Computes cancellation quote using `AccommodationBooking.get_cancellation_quote` with `cancelled_by_user_type` ("host" vs "guest").
- Inventory release:
  - Deletes `BlockedDate` rows for the booking.
  - Releases room type blocks via `AvailabilityService.release_room_type_blocks` when `room_type_id` is present.
- State transition: Transitions booking to `CANCELLED` via `BookingStateMachine.transition` with trigger `"booking_cancelled"`.
- Snapshot persistence:
  - Persists `policy_snapshot.cancellation_outcome` including policy name, phase, refundable base, refund, fine, nights remaining, days until check-in, cancelled_by, cancelled_at, from_status, and policy snapshot version.
  - Signs cancellation outcome and refund workflow via `MarketplaceService.sign_cancellation_outcome` and `sign_refund_workflow`.
- Host violation recording: If host cancels a confirmed or checked-in booking, records a policy violation for the property.
- Payment timing handling:
  - For `pay_now` or `deposit`, sets `refundable_cash_amount = refund`.
  - For `pay_on_arrival`, creates a `CancellationPenalty` debt record when fine > 0.
- Review flags:
  - Adds flags such as `provider_cancellation_liability_review` for host cancellations and `booking_time_policy_snapshot_incomplete` when snapshot version is not v2.
  - Sets refund workflow state to `pending_human_review` or `screening` when necessary.
- Notifications: Emits `booking_cancelled` signal after commit; does not directly call notification subsystem.
- Idempotency: Penalty creation uses idempotency key derived from request or generated timestamp.

Important constraints:
- Does not set `booking.refund_amount`, `refunded_at`, or `payment_status=REFUNDED`; those are updated only after completed wallet ledger movement or verified external-provider refund.

**Section sources**
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)

### Policy Engine: CancellationPolicy.calculate_quote
Inputs:
- `total_amount`, `amount_paid`, `payment_timing` (`pay_now`, `deposit`, `pay_on_arrival`, invoice)
- `check_in`, `check_out`, `cancellation_date`
- `is_checked_in`, `nights_remaining`

Outputs:
- `allowed`: boolean
- `phase`: `pre_checkin`, `mid_stay`, `no_show`
- `policy`: policy name
- `refundable_base`: base amount eligible for refund/fine calculation
- `refund`: computed refund amount
- `fine`: computed penalty amount
- `nights_remaining`, `days_until_checkin`
- `message`: human-readable explanation

Phase logic:
- Pre-checkin:
  - Flexible: full refund ≥ 1 day before check-in; otherwise none.
  - Moderate: 100% refund ≥ 5 days; 50% refund 1–4 days; 0% within 1 day.
  - Strict: 50% refund ≥ 7 days; 0% within 7 days.
  - Super-strict: 50% refund ≥ 30 days; 25% refund 14–29 days; 0% within 14 days.
  - No-show: 0% refund.
- Mid-stay:
  - Pro-rata refund for unused nights based on `mid_stay_refund_pct`.
- No-show:
  - Fine calculated as first night or full stay depending on `no_show_penalty`; refund is zero.

Payment timing adjustments:
- `pay_now`/`deposit`: refundable base equals amount paid.
- `pay_on_arrival`: refundable base equals total; fine creates debt.

Message generation:
- Full/partial/no-refund messages include policy name and amounts.

**Section sources**
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)

### Booking Model Quote Helper: AccommodationBooking.get_cancellation_quote
Responsibilities:
- Resolve effective policy context:
  - Prefer policy snapshot taken at booking time.
  - Fall back to `PropertyBookingPolicy` row.
  - Further fall back to `Property.cancellation_policy`.
- Determine phase and days/nights metrics.
- Delegate to `CancellationPolicy.calculate_quote`.
- Permission enforcement:
  - Guest cancellations must satisfy policy `allowed`.
  - Host/platform cancellations always allowed but still subject to policy refund/fine computation.

Legacy fallback:
- `_get_legacy_cancellation_quote` supports older behavior for compatibility.

**Section sources**
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [booking.py:739-825](file://app/accommodation/models/booking.py#L739-L825)

### State Machine: BookingStateMachine.transition
Allowed transitions to `CANCELLED`:
- From `DRAFT`, `HELD`, `PENDING_PAYMENT`, `PENDING_APPROVAL`, `CONFIRMED`, `CHECKED_IN`.

Transitions record:
- `from_status`, `to_status`, `changed_by`, `trigger`, `change_metadata`.

**Section sources**
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Dependency Analysis

```mermaid
classDiagram
class MobileAPI {
+POST "/accommodation/bookings/{ref}/cancel"
}
class NativeAccommodationService {
+cancel_booking(user, reference, reason, ip, ua, idem)
}
class BookingService {
+cancel_booking(booking_id, user_id, reason, ip, ua, idem)
}
class AccommodationBooking {
+get_cancellation_quote(cancelled_by_user_type)
+status_enum
+policy_snapshot
}
class CancellationPolicy {
+calculate_quote(total, paid, timing, check_in, check_out, cancellation_date, is_checked_in, nights_remaining)
}
class BookingStateMachine {
+transition(booking, target, changed_by, reason, trigger)
}
class MarketplaceService {
+sign_cancellation_outcome(booking, outcome)
+sign_refund_workflow(booking, workflow)
}
class AvailabilityService {
+release_room_type_blocks(room_type_id, check_in, check_out, booking_id)
}
MobileAPI --> NativeAccommodationService : "delegates"
NativeAccommodationService --> BookingService : "invokes"
BookingService --> AccommodationBooking : "reads & updates"
AccommodationBooking --> CancellationPolicy : "uses"
BookingService --> BookingStateMachine : "transitions"
BookingService --> MarketplaceService : "signs outcomes"
BookingService --> AvailabilityService : "releases blocks"
```

**Diagram sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

**Section sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [native_booking_service.py:628-656](file://app/accommodation/services/native_booking_service.py#L628-L656)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [booking.py:650-682](file://app/accommodation/models/booking.py#L650-L682)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)
- [booking_states.py:37-69](file://app/accommodation/state_machine/booking_states.py#L37-L69)

## Performance Considerations
- Concurrency control: Row-level locking via `select_for_update()` prevents race conditions during cancellation.
- Idempotency: Idempotency keys protect against duplicate penalty creation and ensure stable refund keys owned by marketplace services.
- Rate limiting: Mobile endpoint applies a 5-per-minute limiter keyed by remote address.
- Minimal synchronous work: Notification emission occurs after commit and is wrapped to avoid blocking cancellation persistence.
- Efficient inventory release: Direct deletion of `BlockedDate` rows and targeted room type block release reduce overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid or missing idempotency key:
  - Ensure `Idempotency-Key` header or `idempotency_key` field is between 8 and 128 characters.
- Unauthorized cancellation:
  - Only authorized actors (owner, booker, named guest, primary guest, host) can cancel. Verify caller identity and booking ownership fields.
- Policy disallows guest cancellation:
  - Check policy type and timing; guest cancellations must satisfy `allowed` from the quote.
- Host cancellation liability:
  - Host cancellations of confirmed or checked-in bookings record policy violations; review property suspension thresholds.
- Pay-on-arrival penalties:
  - When fine > 0, a `CancellationPenalty` record is created; ensure idempotency key uniqueness to avoid duplicates.
- Refund workflow pending:
  - For `pay_now`/`deposit`, refund workflow may enter `screening` or `pending_human_review`; funds move only after ledger transfer or provider verification.

**Section sources**
- [mobile_api.py:2882-2909](file://app/auth/mobile_api.py#L2882-L2909)
- [booking_service.py:1636-1884](file://app/accommodation/services/booking_service.py#L1636-L1884)
- [cancellation_policy.py:235-399](file://app/accommodation/models/cancellation_policy.py#L235-L399)

## Conclusion
The booking cancellation API integrates robust authorization, policy-driven refund calculations, inventory release, and state transitions. It separates cancellation from refund completion, ensuring accurate auditability and compliance. Guests, hosts, and platform operators follow consistent workflows with clear policy enforcement and review mechanisms. Proper use of idempotency keys and understanding of policy phases ensures predictable outcomes across different payment timings and cancellation scenarios.

[No sources needed since this section summarizes without analyzing specific files]