# Accommodation Domain

<cite>
**Referenced Files in This Document**
- [app/accommodation/__init__.py](file://app/accommodation/__init__.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/booking_forms.py](file://app/accommodation/booking_forms.py)
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/models/host_profile.py](file://app/accommodation/models/host_profile.py)
- [app/accommodation/models/guest_registration.py](file://app/accommodation/models/guest_registration.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_states.py](file://app/accommodation/state_machine/booking_states.py)
</cite>

## Table of Contents
1. Introduction
2. Project Structure
3. Core Components
4. Architecture Overview
5. Detailed Component Analysis
6. Dependency Analysis
7. Performance Considerations
8. Troubleshooting Guide
9. Conclusion

## Introduction
This document explains the Accommodation domain as implemented in the repository. It focuses on property management, room types and inventory, availability tracking, guest registration, stay assignments, and the booking lifecycle. It also documents integration points with Wallet for payments, Notifications for confirmations, and Events for event-scoped accommodations, plus moderation workflows and platform override capabilities. The goal is to make the module understandable for both technical and non-technical readers while remaining grounded in the actual codebase.

## Project Structure
The Accommodation module is organized into models, services, state machines, routes, forms, and utilities:
- Models define Property, RoomType, Room, InventoryBlock, Booking, GuestRegistration, HostProfile, and related entities.
- Services encapsulate business logic such as booking orchestration, availability, pricing, moderation, identity, and payment policy.
- State machines govern booking transitions.
- Routes expose HTTP endpoints for guests, hosts, and moderators.
- Forms capture low-friction checkout inputs and deferred guest rosters.

```mermaid
graph TB
subgraph "Accommodation Module"
R["routes.py"]
F["booking_forms.py"]
M1["models/property.py"]
M2["models/room.py"]
M3["models/booking.py"]
M4["models/host_profile.py"]
M5["models/guest_registration.py"]
S1["services/booking_service.py"]
SM["state_machine/booking_states.py"]
end
R --> S1
R --> M1
R --> M2
R --> M3
R --> M4
R --> M5
S1 --> SM
R --> F
```

**Diagram sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/booking_forms.py](file://app/accommodation/booking_forms.py)
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/models/host_profile.py](file://app/accommodation/models/host_profile.py)
- [app/accommodation/models/guest_registration.py](file://app/accommodation/models/guest_registration.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_states.py](file://app/accommodation/state_machine/booking_states.py)

**Section sources**
- [app/accommodation/__init__.py](file://app/accommodation/__init__.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)

## Core Components
- Property model: owns listings, host identity linkage, visibility, verification, and relationships to rooms, reviews, bookings, and policies.
- Room and RoomType: SKU-level sellable units with total_units and sparse inventory blocks; physical Room tracks maintenance and assignment.
- Booking: central entity capturing dates, pricing snapshot, payment status, context (event/tour/corporate), owner vs booker, group bookings, special requests, and check-in/out.
- GuestRegistration: per-guest identity and document capture, status, host overrides, and reassignment audit trail.
- HostProfile and HostOrganisationProfile: host settings, payout methods, tax/VAT fields, and performance stats.

Key responsibilities:
- Property manages listing metadata, media, rules, and public visibility boundaries.
- RoomType manages unit inventory and availability calculations.
- Booking orchestrates reservation lifecycle, cancellation quotes, and payment coordination via services.
- GuestRegistration captures required identity data and supports deferred collection flows.

**Section sources**
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/models/host_profile.py](file://app/accommodation/models/host_profile.py)
- [app/accommodation/models/guest_registration.py](file://app/accommodation/models/guest_registration.py)

## Architecture Overview
The Accommodation module exposes HTTP routes that validate input, enforce permissions, and delegate to service layers. Services coordinate with models, state machines, and external modules like Wallet and Notifications. Availability and pricing are computed from Property, RoomType, InventoryBlock, and Booking data. Moderation actions update Property status and history.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Accommodation Routes"
participant Service as "BookingService"
participant State as "BookingStateMachine"
participant Models as "Property/Room/Booking"
participant Wallet as "Wallet Integration"
participant Notify as "Notifications"
Client->>Routes : "Create booking request"
Routes->>Service : "create_booking(...)"
Service->>Models : "Validate availability & pricing"
Service->>State : "Transition to pending/confirmed"
Service->>Wallet : "Charge or authorize"
Wallet-->>Service : "Payment result"
Service->>Notify : "Send confirmation"
Service-->>Routes : "Booking reference"
Routes-->>Client : "201 Created + reference"
```

**Diagram sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

## Detailed Component Analysis

### Property Model and Listing Lifecycle
The Property model defines structure type (apartment, house, villa, etc.) and occupancy type (entire_place, private_room, shared_room). It includes location, capacity, pricing, house rules, media references, trust/readiness scores, verification flags, and moderation notes. Public visibility requires active status, verification, and at least one active RoomType.

Key behaviors:
- can_be_booked enforces active/published, verified, not deleted.
- is_publicly_viewable mirrors public search filters and ensures an active room type exists.
- media_photos integrates with the unified media hub; legacy photo URLs remain supported.
- Timezone-aware helpers compute local_today and business_timezone for accurate availability.

Moderation and verification:
- Verification statuses include unverified, pending, verified, rejected.
- Statuses include draft, submitted, under_review, approved, needs_information, active, published, suspended, archived, pending_review.
- Admin and moderator routes approve, publish, reject, request changes, suspend, reinstate, archive, and restore properties.

```mermaid
classDiagram
class Property {
+public_id
+title
+slug
+property_type
+listing_type
+address_line1
+city
+country
+timezone_name
+max_guests
+base_price_per_night
+currency
+cancellation_policy
+instant_book
+is_verified
+status
+visibility
+can_be_booked()
+is_publicly_viewable()
}
class RoomType {
+name
+total_units
+base_price_per_night
+is_active
+available_units()
}
class Room {
+room_number
+status
+is_available
}
class Review {
+overall_rating
}
Property "1" --> "*" RoomType : "has"
Property "1" --> "*" Room : "has"
Property "1" --> "*" Review : "receives"
```

**Diagram sources**
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)

**Section sources**
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)

### Room Types, Rooms, and Inventory Blocks
RoomType represents a sellable SKU with total_units and pricing. It computes booked_units by summing confirmed/checked-in bookings overlapping today and adding blocked units from InventoryBlock. Available_units is total_units minus booked_units.

InventoryBlock provides sparse availability control for date ranges and reasons (maintenance, renovation, seasonal close, owner block, temporary hold, booked).

Physical Room tracks maintenance state and assignment to bookings via RoomBooking.

```mermaid
flowchart TD
Start(["Compute availability"]) --> LoadToday["Resolve property local_today()"]
LoadToday --> QueryBookings["Sum rooms_requested for<br/>CONFIRMED/CHECKED_IN overlapping today"]
QueryBookings --> QueryBlocks["Sum units_blocked from InventoryBlock<br/>overlapping today"]
QueryBlocks --> Compute["booked_units = bookings + blocks"]
Compute --> Avail["available_units = max(0, total_units - booked_units)"]
Avail --> End(["Return availability"])
```

**Diagram sources**
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)

**Section sources**
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)

### Booking Model and Cancellation Policy
AccommodationBooking captures:
- Dates, nights, guests, rooms_requested, nightly_rate, fees, taxes, total_amount, currency.
- Payment method, payment_status, wallet_txn_id, paid_at, refund fields.
- Context (event/tour/corporate/group/individual), event participation links.
- Owner vs booker separation, primary guest, group booking grouping, special instructions.
- Assigned room, check-in/out tracking, deadlines (hold, approval, registration).
- Security deposit, payment guarantee, policy_snapshot, guest_identity_id.

Cancellation:
- CANCELLABLE_STATUSES include draft, held, pending, pending_payment, pending_approval, confirmed, checked_in.
- get_cancellation_quote resolves effective policy from immutable snapshot, then property policy, then system default.
- Phase determination: pre_checkin, mid_stay, no_show. Refund/fine computed by policy.
- Legacy fallback ensures backward compatibility.

```mermaid
flowchart TD
A["Cancel request"] --> B{"Status cancellable?"}
B -- No --> E["Return not allowed"]
B -- Yes --> C["Resolve effective policy<br/>(snapshot → property → system)"]
C --> D{"Phase"}
D --> |Pre-checkin| P["Calculate days_until_checkin"]
D --> |Mid-stay| M["Calculate nights_remaining"]
D --> |No-show| N["Apply no-show penalty"]
P --> Q["Quote refund/fine"]
M --> Q
N --> Q
Q --> F["Update booking status/refund fields"]
```

**Diagram sources**
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

**Section sources**
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

### Guest Registration Workflow
GuestRegistration tracks per-guest identity and documents, relationship type, age, host-configurable fields, verification, host overrides, and reassignment audit trail. It supports:
- Deferred identity collection after payment via claim-link flow.
- Host override with reason and timestamp.
- Event assignment linkage and optional transport coordination reference.
- Slot retirement without deleting identity history.

```mermaid
sequenceDiagram
participant Book as "BookingService"
participant Reg as "GuestRegistration"
participant Host as "Host Policy"
participant Notify as "Notifications"
Book->>Reg : "Create registration row(s)"
Reg-->>Book : "Pending registrations"
Book->>Host : "Check require_guest_identity"
Host-->>Book : "Policy decision"
Book->>Notify : "Send registration reminder"
Note over Book,Reg : "Guest completes identity/documents later"
```

**Diagram sources**
- [app/accommodation/models/guest_registration.py](file://app/accommodation/models/guest_registration.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

**Section sources**
- [app/accommodation/models/guest_registration.py](file://app/accommodation/models/guest_registration.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

### Host Profile and Ownership
HostProfile and HostOrganisationProfile store host settings, payout methods, commission overrides, tax/VAT fields, and denormalized performance metrics. Properties link to either owner_user_id or owner_org_id, enabling individual or organizational ownership.

**Section sources**
- [app/accommodation/models/host_profile.py](file://app/accommodation/models/host_profile.py)
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)

### Booking State Machine
The booking state machine controls transitions between states such as draft, held, pending_payment, pending_approval, confirmed, checked_in, checked_out, closed, cancelled, no_show, expired, refunded. Transitions are invoked through model methods and the state machine to ensure consistent audit trails and triggers.

```mermaid
stateDiagram-v2
[*] --> Draft
Draft --> Held : "reserve"
Held --> PendingPayment : "await payment"
PendingPayment --> Confirmed : "payment success"
PendingApproval --> Confirmed : "host approval"
Confirmed --> CheckedIn : "check-in"
CheckedIn --> CheckedOut : "check-out"
Confirmed --> Cancelled : "cancel"
CheckedIn --> Cancelled : "mid-stay cancel"
CheckedOut --> Closed : "close"
PendingPayment --> Expired : "hold expired"
Confirmed --> Refunded : "refund"
```

**Diagram sources**
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/state_machine/booking_states.py](file://app/accommodation/state_machine/booking_states.py)

**Section sources**
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/state_machine/booking_states.py](file://app/accommodation/state_machine/booking_states.py)

### Booking Service Layer
The BookingService coordinates reservation creation, modification, cancellation, and payment. It validates availability using Property and RoomType, applies pricing and fees, enforces payment timing, and updates booking status via the state machine. It also handles:
- Idempotency keys to prevent duplicate bookings.
- Group bookings reserving quantity atomically and deferring room assignment.
- Special requests captured in booking and persisted separately.
- Coordination with Wallet for charges/authorizations and Notifications for confirmations.

Common operations:
- Create booking: validate dates, availability, pricing, payment method, and transition to pending/confirmed.
- Modify dates: recalculate nights and totals, re-validate availability, adjust payment if needed.
- Cancel: compute cancellation quote, apply policy, update status and refund fields.
- Check-in/out: verify eligibility (confirmed, paid/partially paid, registration complete), set timestamps, assign rooms.

**Section sources**
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

### Low-Friction Checkout and Deferred Roster
Forms support a two-step checkout:
- StayPartyForm collects booking_type, check_in, check_out, num_guests, num_rooms without requiring guest identity.
- PaymentSelectionForm selects payment_method_id and payment_timing, validated server-side against property policy.
- GuestRosterEntryForm captures guest name, email, phone, and ID document details for deferred collection.
- SpecialRequestsForm allows additional preferences.

**Section sources**
- [app/accommodation/booking_forms.py](file://app/accommodation/booking_forms.py)

### Moderation Workflow and Platform Overrides
Moderation routes enable approve, publish, reject, request changes, suspend, reinstate, archive, and restore. ModerationService encapsulates these actions and maintains history. Platform override capabilities allow admins to edit any property directly and manage verification queues.

```mermaid
flowchart TD
A["Property submitted"] --> B["Under review"]
B --> C{"Moderator action"}
C --> |Approve| D["Approved"]
C --> |Reject| E["Rejected"]
C --> |Request changes| B
D --> F{"Host publishes?"}
F --> |Yes| G["Published"]
F --> |No| H["Active but not visible"]
G --> I["Publicly viewable if verified + active + room types"]
E --> J["Suspended"]
K["Archive"] --> L["Soft-deleted"]
L --> M["Restore to draft"]
```

**Diagram sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)

**Section sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)

### Integration Points
- Wallet: Payment options endpoint returns enabled methods and property-specific capabilities. BookingService coordinates charges/authorizations and records wallet_txn_id and payment_status.
- Notifications: Confirmations and reminders are triggered around booking confirmation, registration deadlines, and check-in eligibility.
- Events: Booking supports context_type and context_id, linking to event participation. Event-scoped accommodations use event metadata and assignment flows.

**Section sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)

## Dependency Analysis
Accommodation depends on:
- Identity/User for owners, bookers, guests, and moderators.
- Media service for unified photos and cover images.
- Wallet for payment processing and ledger integration.
- Notifications for confirmations and reminders.
- Events for event-scoped accommodations and assignments.
- Utils for time policy, timezone resolution, and id guards.

```mermaid
graph LR
Acc["Accommodation"] --> Id["Identity/User"]
Acc --> Med["Media Service"]
Acc --> Wal["Wallet"]
Acc --> Notif["Notifications"]
Acc --> Ev["Events"]
Acc --> Util["Utils (time/id)"]
```

[No sources needed since this diagram shows conceptual dependencies, not specific file mappings]

## Performance Considerations
- Use property.local_today() consistently to avoid timezone drift in availability queries.
- Leverage indexes on booking dates, status, and property_id for efficient queries.
- Denormalize frequently accessed metrics (views_last_24h, total_views, ratings) and refresh via background tasks.
- Prefer sparse InventoryBlock rows for availability overrides instead of dense calendars.
- Batch updates for view counts and analytics to reduce contention.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Booking cannot be cancelled: verify status is in CANCELLABLE_STATUSES and policy allows cancellation; inspect get_cancellation_quote output.
- Check-in denied: ensure booking is CONFIRMED, payment is PAID or PARTIALLY_PAID, check_in_date_reached is true, and all_required_guests_registered is satisfied.
- Availability mismatch: confirm property.timezone_name resolves correctly and RoomType.booked_units includes both bookings and InventoryBlock overlaps.
- Moderation actions fail: check user roles and ModerationService.get_available_actions; review history entries for prior state constraints.

**Section sources**
- [app/accommodation/models/booking.py](file://app/accommodation/models/booking.py)
- [app/accommodation/models/room.py](file://app/accommodation/models/room.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)

## Conclusion
The Accommodation domain provides a robust foundation for property management, room inventory, availability tracking, guest registration, and booking lifecycle management. Its clear separation of concerns across models, services, and state machines enables reliable operations, while integration points with Wallet, Notifications, and Events support end-to-end guest experiences. Moderation workflows and platform overrides ensure governance and operational flexibility.

[No sources needed since this section summarizes without analyzing specific files]