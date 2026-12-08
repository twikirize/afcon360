# Booking Modification API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [pricing_service.py](file://app/accommodation/services/pricing_service.py)
- [booking_price_adjustment.py](file://app/accommodation/models/booking_price_adjustment.py)
- [test_accommodation_modify_booking_dates.py](file://tests/test_accommodation_modify_booking_dates.py)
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
This document provides detailed API documentation for booking modification endpoints focused on changing existing accommodation bookings. It covers the host-facing endpoint that modifies check-in and/or check-out dates, including validation rules (minimum/maximum stay, property timezone handling, availability checks), pricing recalculation (refunds or additional charges), audit trails, authority checks, and notification behavior. Practical examples illustrate date extension/reduction scenarios and partial refund processing flows.

## Project Structure
The booking modification feature is implemented across:
- A Flask route that accepts host requests to modify booking dates.
- A service layer that enforces business rules, performs availability and pricing calculations, updates inventory blocks, records price adjustments, and emits notifications.
- A pricing service that computes deltas, refunds, and amounts owed.
- A model that persists adjustment records for auditing.

```mermaid
graph TB
Host["Host UI / Admin"] --> Route["POST /host/booking/{id}/modify-dates"]
Route --> Service["BookingService.modify_booking_dates"]
Service --> Pricing["PricingService.calculate_modification_price"]
Service --> Avail["AvailabilityService.check_availability_for_dates"]
Service --> Audit["ForensicAuditService.log_attempt/completion"]
Service --> Model["BookingPriceAdjustment"]
Service --> Notify["Signal → NotificationService.notify_booking_dates_modified"]
```

**Diagram sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)
- [booking_price_adjustment.py:28-98](file://app/accommodation/models/booking_price_adjustment.py#L28-L98)

**Section sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)

## Core Components
- Host Modify Dates Endpoint: Accepts form fields for new check-in/check-out dates, validates input, delegates to the service, and returns a redirect with flash messages summarizing changes and any price adjustments.
- Booking Service: Performs authority checks, status restrictions, timezone-aware date validation, min/max stay enforcement, availability checks, inventory re-blocking, pricing recalculation, persistence of adjustments, audit logging, and optional guest notification.
- Pricing Service: Computes old/new totals, delta amount, refund amount, and amount owed based on the original rate structure captured at booking time.
- Price Adjustment Model: Persists before/after snapshots of dates, nights, totals, and financial deltas for full auditability.

**Section sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)
- [booking_price_adjustment.py:28-98](file://app/accommodation/models/booking_price_adjustment.py#L28-L98)

## Architecture Overview
The modification flow is a multi-step pipeline:
1. The host submits a POST request with new dates and optional reason/notification flag.
2. The route validates basic inputs and calls the service.
3. The service:
   - Locks the booking row.
   - Validates authority and status.
   - Resolves target dates using property timezone.
   - Enforces min/max stay and availability.
   - Recalculates pricing.
   - Releases old inventory blocks and creates new ones.
   - Updates booking totals and due/refund fields.
   - Records a price adjustment.
   - Logs audit events.
   - Emits a signal to notify guests if requested.

```mermaid
sequenceDiagram
participant Host as "Host"
participant Route as "Accommodation Routes"
participant Svc as "BookingService"
participant Prc as "PricingService"
participant Avl as "AvailabilityService"
participant DB as "Database"
participant Aud as "ForensicAuditService"
participant Ntf as "Notification Signal"
Host->>Route : POST /host/booking/{id}/modify-dates
Route->>Svc : modify_booking_dates(...)
Svc->>DB : SELECT ... FOR UPDATE
Svc->>Svc : Authority + Status checks
Svc->>Svc : Timezone + Date validity
Svc->>Avl : check_availability_for_dates(...)
Avl-->>Svc : available?
Svc->>Prc : calculate_modification_price(...)
Prc-->>Svc : {old_total,new_total,delta,refund,owed}
Svc->>DB : Release old blocks / Create new blocks
Svc->>DB : Update booking totals
Svc->>DB : Insert BookingPriceAdjustment
Svc->>Aud : log_attempt + log_completion
alt notify_guest
Svc->>Ntf : booking_dates_modified.send(...)
end
Svc-->>Route : success/error + result
Route-->>Host : Redirect with flash summary
```

**Diagram sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)

## Detailed Component Analysis

### HTTP Endpoint: Modify Booking Dates
- Method: POST
- URL Pattern: /host/booking/{booking_id}/modify-dates
- Authentication: Required (login_required)
- Rate Limiting: 20 per minute
- Request Form Fields:
  - new_check_in: YYYY-MM-DD (optional)
  - new_check_out: YYYY-MM-DD (optional)
  - reason: string (optional)
  - notify_guest: true/false (defaults to true)
- Response Behavior:
  - Redirects to the host booking detail page with flash messages indicating success or failure.
  - On success, includes summary of price adjustment, pending refund, amount owed, and guest notification status when applicable.

Validation performed by the route:
- Date format parsing (YYYY-MM-DD).
- At least one of new_check_in or new_check_out must be provided.

Delegation:
- Delegates all business logic to BookingService.modify_booking_dates.

**Section sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)

### Business Logic: BookingService.modify_booking_dates
Responsibilities:
- Row-level locking for concurrency safety.
- Authority checks: only the booking’s host or authorized administrators can modify dates.
- Status restrictions: only CONFIRMED or CHECKED_IN bookings may be modified.
- Property timezone handling: uses property.local_today() to validate against local calendar.
- Date validation:
  - Check-in cannot be in the past at the property.
  - Check-out must be after check-in and not in the past.
  - No-op rejection if no actual change is proposed.
- Min/max stay enforcement: compares new night count against property constraints.
- Availability check: excludes the current booking’s own blocks to avoid self-conflict.
- Inventory re-blocking:
  - Releases old blocks (legacy BlockedDate and room-type scoped InventoryBlock).
  - Creates new blocks for non-confirmed/non-checked-in statuses; confirmed/checked-in rely on rooms_requested.
- Pricing recalculation:
  - Uses PricingService.calculate_modification_price to compute old/new totals, delta, refund, and amount owed.
- Persistence:
  - Updates booking fields (check_in, check_out, num_nights, total_amount, amount_due, refund_amount).
  - Inserts a BookingPriceAdjustment record capturing before/after snapshots.
- Audit trail:
  - Logs attempt and completion via ForensicAuditService with rich details.
- Notifications:
  - Emits a signal to notify guests if requested; failures are logged without aborting the transaction.

Return contract:
- Returns (success: bool, error_message: Optional[str], result_dict: Optional[dict]).
- On success, result_dict contains:
  - adjustment_id, old/new dates, old/new totals, delta_amount, refund_amount, amount_owed, currency.

Error handling:
- Rolls back on exceptions and returns a generic failure message.

**Section sources**
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)

### Pricing Recalculation: PricingService.calculate_modification_price
Behavior:
- Computes nights from the new date range.
- Applies the booking’s nightly_rate, cleaning_fee, service_fee, and taxes (flat per stay).
- Calculates:
  - new_subtotal = nightly_rate × nights
  - new_total = new_subtotal + cleaning_fee + service_fee + taxes
  - old_total = booking.total_amount
  - delta_amount = new_total − old_total
  - refund_amount = max(−delta, 0)
  - amount_owed = max(delta, 0)
- Returns a dictionary with keys: nights, new_subtotal, new_total, old_total, delta_amount, refund_amount, amount_owed, old_amount_paid, currency.

Complexity:
- O(1) arithmetic operations over fixed fields.

Edge cases:
- Raises ValueError if check-out is not after check-in.

**Section sources**
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)

### Data Model: BookingPriceAdjustment
Purpose:
- Captures a complete before/after snapshot for every date modification, enabling full auditability and reconciliation.

Key fields:
- adjustment_type: "date_modification", "early_checkout", "late_checkin"
- old/new_check_in, old/new_check_out
- old/new_num_nights
- old/new_total_amount, old_nightly_rate
- delta_amount (positive => guest owes more; negative => refund)
- old_amount_paid, new_amount_due, refund_amount
- reason, notify_guest, payment_processed
- changed_by_user_id (host/admin who made the change)
- adjustment_metadata (JSON context such as IP, user agent, currency)

Constraints:
- Enumerated adjustment_type values enforced via check constraint.
- new_num_nights must be non-negative.

**Section sources**
- [booking_price_adjustment.py:28-98](file://app/accommodation/models/booking_price_adjustment.py#L28-L98)

### Validation Rules and State Restrictions
- Authority: Only the booking’s host or users with global roles (owner, super_admin, accommodation_admin) may modify dates.
- Status: Only CONFIRMED or CHECKED_IN bookings can be modified.
- Timezone: Property must have a valid IANA timezone; otherwise, modifications are rejected.
- Date rules:
  - Check-in cannot be in the past at the property.
  - Check-out must be after check-in and not in the past.
  - No-op changes are rejected.
- Stay length:
  - Must satisfy property.min_stay_nights and property.max_stay_nights.
- Availability:
  - New dates must be available for the same room type and units needed, excluding the current booking’s own blocks.

**Section sources**
- [booking_service.py:736-810](file://app/accommodation/services/booking_service.py#L736-L810)

### Practical Examples

#### Example 1: Extend Stay (Additional Charge)
- Scenario: Guest extends stay by 1 night.
- Flow:
  - Route receives new_check_out extended by 1 day.
  - Service validates dates, availability, and min/max stay.
  - Pricing recalculates new_total > old_total; delta_amount > 0; amount_owed > 0.
  - Inventory blocks updated; adjustment recorded; audit logged; optional guest notification sent.
- Outcome:
  - Booking updated with new dates and higher total.
  - Amount owed reflects the additional charge.
  - Flash message indicates amount owed and guest notification status.

**Section sources**
- [routes.py:6034-6062](file://app/accommodation/routes.py#L6034-L6062)
- [booking_service.py:812-968](file://app/accommodation/services/booking_service.py#L812-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)

#### Example 2: Shorten Stay (Partial Refund)
- Scenario: Guest shortens stay by 1 night.
- Flow:
  - Route receives new_check_out reduced by 1 day.
  - Service validates dates, availability, and min/max stay.
  - Pricing recalculates new_total < old_total; delta_amount < 0; refund_amount > 0.
  - Inventory blocks released and re-blocked; adjustment recorded; audit logged; optional guest notification sent.
- Outcome:
  - Booking updated with new dates and lower total.
  - Refund amount set on the booking; refund workflow may require approval depending on platform policy.
  - Flash message indicates pending refund and guest notification status.

**Section sources**
- [routes.py:6034-6062](file://app/accommodation/routes.py#L6034-L6062)
- [booking_service.py:812-968](file://app/accommodation/services/booking_service.py#L812-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)

#### Example 3: No-Op Change Rejected
- Scenario: Proposed dates match current booking.
- Flow:
  - Service detects no change and rejects with an informative error.
- Outcome:
  - No database writes, no audit entry, no notification.

**Section sources**
- [booking_service.py:764-766](file://app/accommodation/services/booking_service.py#L764-L766)

#### Example 4: Past Date Rejection
- Scenario: Proposed check-in is in the past at the property.
- Flow:
  - Service resolves today using property.local_today() and rejects the request.
- Outcome:
  - Error returned; no side effects.

**Section sources**
- [booking_service.py:773-785](file://app/accommodation/services/booking_service.py#L773-L785)

#### Example 5: Availability Conflict
- Scenario: New dates conflict with other bookings.
- Flow:
  - AvailabilityService reports unavailability; service rejects the request.
- Outcome:
  - Error returned; no side effects.

**Section sources**
- [booking_service.py:800-810](file://app/accommodation/services/booking_service.py#L800-L810)

### Notification System for Booking Changes
- When notify_guest is True, the service emits a signal that triggers notification handlers.
- Notification handlers send guest-facing updates (email/in-app) about new dates and balance/refund information; hosts receive in-app notifications regardless of the flag.
- Failures in notification emission are logged but do not abort the modification transaction.

**Section sources**
- [booking_service.py:942-953](file://app/accommodation/services/booking_service.py#L942-L953)

## Dependency Analysis
The modification flow depends on several internal services and models:
- Routes depend on BookingService for business logic.
- BookingService depends on:
  - PricingService for price recalculation.
  - AvailabilityService for availability checks and inventory blocking.
  - ForensicAuditService for audit logging.
  - BookingPriceAdjustment model for persistence.
  - Notification signals for guest/host notifications.

```mermaid
classDiagram
class AccommodationRoutes {
+host_modify_booking_dates(booking_id)
}
class BookingService {
+modify_booking_dates(booking_id, host_user_id, new_check_in, new_check_out, reason, notify_guest, ip_address, user_agent)
}
class PricingService {
+calculate_modification_price(booking, new_check_in, new_check_out)
}
class AvailabilityService {
+check_availability_for_dates(property_id, check_in, check_out, exclude_booking_id, room_type_id, units_needed)
+release_room_type_blocks(room_type_id, check_in, check_out, booking_id)
+block_room_type_units(room_type_id, check_in, check_out, units_to_block, reason, booking_id, created_by)
}
class BookingPriceAdjustment {
+adjustment_type
+old_check_in
+new_check_out
+delta_amount
+refund_amount
+changed_by_user_id
}
class ForensicAuditService {
+log_attempt(...)
+log_completion(...)
}
AccommodationRoutes --> BookingService : "delegates"
BookingService --> PricingService : "uses"
BookingService --> AvailabilityService : "uses"
BookingService --> BookingPriceAdjustment : "persists"
BookingService --> ForensicAuditService : "logs"
```

**Diagram sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)
- [booking_price_adjustment.py:28-98](file://app/accommodation/models/booking_price_adjustment.py#L28-L98)

**Section sources**
- [routes.py:5996-6062](file://app/accommodation/routes.py#L5996-L6062)
- [booking_service.py:694-968](file://app/accommodation/services/booking_service.py#L694-L968)

## Performance Considerations
- Row-level locking ensures safe concurrent modifications.
- Availability checks and inventory re-blocking are performed within a single transactional scope to prevent inconsistent states.
- Pricing calculation is O(1) and relies on pre-captured rate components to minimize recomputation overhead.
- Audit logging and notifications are decoupled where possible; notification failures do not block core transactions.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common errors and resolutions:
- Invalid date format: Ensure dates are provided in YYYY-MM-DD format.
- Missing dates: Provide at least one of new_check_in or new_check_out.
- Authorization denied: Confirm the caller is the booking host or has an authorized global role.
- Status restriction: Only CONFIRMED or CHECKED_IN bookings can be modified.
- Timezone misconfiguration: Ensure the property has a valid IANA timezone configured.
- Past dates: Check-in cannot be in the past; check-out must be after check-in and not in the past.
- Min/max stay violations: Adjust the stay length to meet property constraints.
- Availability conflicts: Choose alternative dates that do not conflict with other bookings.
- Generic failure: If an exception occurs during modification, the system rolls back and returns a generic error; inspect logs for underlying causes.

**Section sources**
- [routes.py:6014-6062](file://app/accommodation/routes.py#L6014-L6062)
- [booking_service.py:736-810](file://app/accommodation/services/booking_service.py#L736-L810)
- [booking_service.py:970-973](file://app/accommodation/services/booking_service.py#L970-L973)

## Conclusion
The booking modification API provides a robust, auditable mechanism for hosts to adjust booking dates while enforcing strict validation, availability, and pricing rules. It ensures data consistency through atomic transactions, maintains comprehensive audit trails, and supports optional guest notifications. By adhering to the documented validation rules and state restrictions, integrators can safely implement date extensions, reductions, and partial refund workflows.

[No sources needed since this section summarizes without analyzing specific files]