# Accommodation Domain

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [property.py](file://app/accommodation/models/property.py)
- [room.py](file://app/accommodation/models/room.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [booking_forms.py](file://app/accommodation/booking_forms.py)
- [__init__.py](file://app/accommodation/__init__.py)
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
This document describes the Accommodation domain with a focus on property management, room types, availability scheduling, booking lifecycle, and guest coordination. It explains the Property model with host relationships, RoomType definitions, Booking state machine transitions, and Availability calculations. It also documents the end-to-end booking flow from search to confirmation, including payment integration, cancellation policies, and guest registration. Host dashboard capabilities for property management, calendar views, booking administration, and earnings tracking are covered, along with the guest experience for search, booking forms, confirmation workflows, and reviews. Finally, it details API endpoints for availability checking, booking creation/modification, and property management, plus integration points with the Wallet system and the Events domain for event-based accommodation bookings.

## Project Structure
The Accommodation module is organized into models, services, state machines, utilities, routes, and forms:
- Models define Property, RoomType, Room, InventoryBlock, RoomBooking, and AccommodationBooking with associated enums and constraints.
- Services encapsulate business logic such as search, availability, pricing, payment policy, moderation, identity, and registration.
- State machines separate booking lifecycle from payment lifecycle.
- Routes expose web endpoints for guests, hosts, and admins, including moderation and dashboards.
- Forms support low-friction checkout and deferred guest registration.

```mermaid
graph TB
subgraph "Accommodation Module"
R["Routes<br/>routes.py"]
M1["Models<br/>property.py, room.py, booking.py"]
S1["State Machines<br/>booking_states.py, payment_states.py"]
F["Forms<br/>booking_forms.py"]
end
subgraph "External Domains"
W["Wallet System"]
E["Events Domain"]
end
R --> M1
R --> S1
R --> F
R --> W
R --> E
```

**Diagram sources**
- [routes.py:1-800](file://app/accommodation/routes.py#L1-L800)
- [property.py:1-667](file://app/accommodation/models/property.py#L1-L667)
- [room.py:1-299](file://app/accommodation/models/room.py#L1-L299)
- [booking.py:1-800](file://app/accommodation/models/booking.py#L1-L800)
- [booking_states.py:1-295](file://app/accommodation/state_machine/booking_states.py#L1-L295)
- [payment_states.py:1-452](file://app/accommodation/state_machine/payment_states.py#L1-L452)
- [booking_forms.py:1-49](file://app/accommodation/booking_forms.py#L1-L49)

**Section sources**
- [__init__.py:1-85](file://app/accommodation/__init__.py#L1-L85)
- [routes.py:1-800](file://app/accommodation/routes.py#L1-L800)

## Core Components
- Property: Represents an accommodation listing with owner (user or organization), location, capacity, pricing, policies, media, visibility, verification, and relationships to room types, rooms, inventory blocks, and bookings.
- RoomType: Sellable SKU per property with capacity, pricing, total units, and availability computed from bookings and inventory blocks.
- Room: Physical room instance with maintenance status and assignment to bookings via RoomBooking.
- AccommodationBooking: Central entity capturing dates, pricing snapshot, payment status, context (including event), ownership, group bookings, and check-in/out tracking.
- State Machines: BookingStateMachine enforces valid booking lifecycle transitions; PaymentStateMachine tracks financial reality independently.

Key responsibilities:
- Property exposes public visibility checks, media resolution, timezone-aware local date helpers, and relationships to room types and bookings.
- RoomType provides booked_units and available_units using current property-local date and active bookings/inventory blocks.
- AccommodationBooking includes cancellation quote computation, refund handling, and computed readiness for check-in.

**Section sources**
- [property.py:1-667](file://app/accommodation/models/property.py#L1-L667)
- [room.py:1-299](file://app/accommodation/models/room.py#L1-L299)
- [booking.py:1-800](file://app/accommodation/models/booking.py#L1-L800)

## Architecture Overview
The Accommodation domain integrates with Wallet payments and Events context while maintaining clear boundaries between booking lifecycle and payment lifecycle.

```mermaid
classDiagram
class Property {
+owner_user_id
+owner_org_id
+public_id
+title
+slug
+property_type
+listing_type
+base_price_per_night
+currency
+cancellation_policy
+is_publicly_visible
+can_be_booked()
+is_publicly_viewable()
+local_today()
}
class RoomType {
+name
+max_guests
+total_units
+base_price_per_night
+booked_units()
+available_units()
}
class Room {
+room_number
+status
+is_available()
+assign_booking()
+release()
}
class AccommodationBooking {
+check_in
+check_out
+num_nights
+nightly_rate
+total_amount
+payment_status
+status
+context_type
+event_id
+get_cancellation_quote()
+confirm()
+cancel()
}
Property "1" --> "*" RoomType : "has"
Property "1" --> "*" Room : "has"
RoomType "1" --> "*" Room : "contains"
Property "1" --> "*" AccommodationBooking : "receives"
RoomType "1" --> "*" AccommodationBooking : "sellable"
```

**Diagram sources**
- [property.py:1-667](file://app/accommodation/models/property.py#L1-L667)
- [room.py:1-299](file://app/accommodation/models/room.py#L1-L299)
- [booking.py:1-800](file://app/accommodation/models/booking.py#L1-L800)

## Detailed Component Analysis

### Property Model and Host Relationships
- Ownership supports both individual users and organizations through nullable foreign keys with a constraint ensuring at least one owner exists.
- Public visibility requires the property to be bookable, publicly visible, and have at least one active room type.
- Timezone-aware methods compute local today and validate IANA timezones.
- Media resolution uses a unified media service with fallback to legacy columns.

```mermaid
flowchart TD
Start(["Property Visibility Check"]) --> Bookable{"can_be_booked()?"}
Bookable --> |No| NotVisible["Not publicly viewable"]
Bookable --> |Yes| PublicFlag{"is_publicly_visible?"}
PublicFlag --> |No| NotVisible
PublicFlag --> |Yes| HasActiveRoom{"Any active RoomType?"}
HasActiveRoom --> |No| NotVisible
HasActiveRoom --> |Yes| Visible["Publicly viewable"]
```

**Diagram sources**
- [property.py:500-517](file://app/accommodation/models/property.py#L500-L517)

**Section sources**
- [property.py:1-667](file://app/accommodation/models/property.py#L1-L667)

### RoomType Definitions and Availability Calculations
- RoomType defines sellable SKUs with capacity, pricing, and unit counts.
- Availability is computed by summing booked units from confirmed/checked-in bookings overlapping today and subtracting blocked units from InventoryBlock rows that are not marked as booked.
- If the property’s business timezone cannot be resolved, the model conservatively treats all units as unavailable until explicit timezone configuration is provided.

```mermaid
flowchart TD
Start(["Compute Available Units"]) --> Today["Resolve property.local_today()"]
Today --> ResolveOK{"Timezone resolved?"}
ResolveOK --> |No| BlockAll["Return total_units (block all)"]
ResolveOK --> |Yes| SumBooked["Sum rooms_requested for active bookings overlapping today"]
SumBooked --> Blocks["Sum InventoryBlock.units_blocked for overlapping ranges"]
Blocks --> Calc["Available = max(0, total_units - (booked + blocked))"]
Calc --> End(["Result"])
```

**Diagram sources**
- [room.py:62-104](file://app/accommodation/models/room.py#L62-L104)

**Section sources**
- [room.py:1-299](file://app/accommodation/models/room.py#L1-L299)

### Booking Lifecycle and State Machine Transitions
- The BookingStateMachine defines valid transitions across DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN, CHECKED_OUT, CLOSED, CANCELLED, REFUNDED, EXPIRED, NO_SHOW, and legacy states.
- Check-in eligibility is computed based on CONFIRMED status, property-local check-in date, and registration requirements. Registration deadline is soft: if passed, check-in still allowed with warnings.
- Refund transitions require a positive refund amount.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> HELD
DRAFT --> CANCELLED
HELD --> PENDING_PAYMENT
HELD --> PENDING_APPROVAL
HELD --> EXPIRED
HELD --> CANCELLED
PENDING_PAYMENT --> CONFIRMED
PENDING_PAYMENT --> CANCELLED
PENDING_PAYMENT --> EXPIRED
PENDING_APPROVAL --> CONFIRMED
PENDING_APPROVAL --> CANCELLED
CONFIRMED --> CHECKED_IN
CONFIRMED --> CANCELLED
CONFIRMED --> NO_SHOW
CHECKED_IN --> CHECKED_OUT
CHECKED_IN --> CANCELLED
CHECKED_OUT --> CLOSED
CANCELLED --> REFUNDED
```

**Diagram sources**
- [booking_states.py:26-87](file://app/accommodation/state_machine/booking_states.py#L26-L87)

**Section sources**
- [booking_states.py:1-295](file://app/accommodation/state_machine/booking_states.py#L1-L295)
- [booking.py:486-520](file://app/accommodation/models/booking.py#L486-L520)

### Payment State Machine and Integration Points
- The PaymentStateMachine tracks UNPAID, PENDING, PROCESSING, PARTIALLY_PAID, PAID, FAILED, REFUND_PENDING, REFUNDED, PARTIAL_REFUND, and CANCELLED.
- It never controls booking lifecycle; it reflects financial reality.
- Entry point initiate_payment creates a pending payment event; mark_processing, mark_paid, mark_partially_paid, mark_failed, initiate_refund, and mark_refunded manage subsequent transitions.
- Integration with Wallet occurs via wallet_txn_id fields and payment processors invoked by routes/services.

```mermaid
flowchart TD
Init(["Initiate Payment"]) --> Pending["PENDING"]
Pending --> Processing["PROCESSING"]
Processing --> Paid["PAID"]
Processing --> Partial["PARTIALLY_PAID"]
Partial --> Paid
Partial --> Failed["FAILED"]
Paid --> RefundPending["REFUND_PENDING"]
RefundPending --> Refunded["REFUNDED"]
RefundPending --> PartialRefund["PARTIAL_REFUND"]
PartialRefund --> Refunded
Failed --> Unpaid["UNPAID"]
Failed --> Cancelled["CANCELLED"]
```

**Diagram sources**
- [payment_states.py:47-105](file://app/accommodation/state_machine/payment_states.py#L47-L105)

**Section sources**
- [payment_states.py:1-452](file://app/accommodation/state_machine/payment_states.py#L1-L452)

### Booking Flow: Search to Confirmation
- Search and detail pages use Property queries filtered by public visibility and active room types.
- Checkout begins with StayPartyForm (dates, party size, rooms), followed by PaymentSelectionForm (method and timing). Guest identity can be deferred via GuestRosterEntryForm.
- Payment options are retrieved server-side using PaymentPolicyService.get_allowed_options.
- Booking creation flows through BookingService and state machine transitions, with cancellation quotes computed against policy snapshots or effective policies.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Routes as "Accommodation Routes"
participant Policy as "PaymentPolicyService"
participant BookingSvc as "BookingService"
participant SM as "BookingStateMachine"
participant PaySM as "PaymentStateMachine"
Guest->>Routes : GET /detail/<public_id>
Routes-->>Guest : Property detail page
Guest->>Routes : POST /checkout (StayPartyForm)
Routes->>Policy : get_allowed_options(property_id, amount)
Policy-->>Routes : Allowed payment options
Routes-->>Guest : Payment selection form
Guest->>Routes : POST PaymentSelectionForm + GuestRosterEntryForm
Routes->>BookingSvc : create_booking(...)
BookingSvc->>SM : transition(DRAFT -> HELD/PENDING_APPROVAL)
BookingSvc->>PaySM : initiate_payment(...)
PaySM-->>BookingSvc : PENDING payment event
BookingSvc->>SM : transition(PENDING_PAYMENT -> CONFIRMED) after payment success
BookingSvc-->>Guest : Confirmation with reference
```

**Diagram sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [booking_forms.py:1-49](file://app/accommodation/booking_forms.py#L1-L49)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)
- [payment_states.py:257-301](file://app/accommodation/state_machine/payment_states.py#L257-L301)

**Section sources**
- [routes.py:473-535](file://app/accommodation/routes.py#L473-L535)
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [booking_forms.py:1-49](file://app/accommodation/booking_forms.py#L1-L49)

### Cancellation Policies and Refunds
- Effective cancellation policy resolution prefers immutable policy snapshots captured at booking time, then falls back to property-specific overrides or legacy policy names.
- get_cancellation_quote computes phase (pre_checkin, mid_stay, no_show), refundable base, refund, fine, nights remaining, and days until check-in.
- Legacy fallback ensures backward compatibility for older bookings without complete snapshots.

```mermaid
flowchart TD
Start(["Cancellation Quote"]) --> StatusCheck{"Status cancellable?"}
StatusCheck --> |No| Denied["allowed=False"]
StatusCheck --> |Yes| PolicySnap{"Policy snapshot present?"}
PolicySnap --> |Yes| BuildPolicy["Build CancellationPolicy from snapshot"]
PolicySnap --> |No| Fallback["Fallback to effective policy name"]
BuildPolicy --> Phase["Determine phase (pre/mid/no-show)"]
Fallback --> Phase
Phase --> Compute["Calculate refundable_base, refund, fine"]
Compute --> Result(["Quote result"])
```

**Diagram sources**
- [booking.py:535-682](file://app/accommodation/models/booking.py#L535-L682)

**Section sources**
- [booking.py:535-800](file://app/accommodation/models/booking.py#L535-L800)

### Guest Registration and Identity
- Deferred guest identity collection supports third-party and group bookings via claim-link flows.
- All required guests registered is computed from GuestRegistration records; missing registrations trigger reminders but do not block check-in once deadlines pass.
- Property-level guest identity requirement can be enforced at check-in readiness.

**Section sources**
- [booking.py:329-343](file://app/accommodation/models/booking.py#L329-L343)
- [booking.py:417-461](file://app/accommodation/models/booking.py#L417-L461)

### Host Dashboard and Property Management
- Host registration route creates host identity profiles and links to payout methods.
- Admin and moderator routes provide moderation actions (approve, publish, reject, suspend, reinstate, archive, restore).
- Analytics endpoint aggregates monthly revenue, booking status/type breakdowns, property/listing type distributions, top cities, and summary totals.
- Verification queue allows filtering and bulk actions on properties.

```mermaid
flowchart TD
HostReg["Host Register"] --> Profile["Create Host Profile"]
Profile --> Publish["Publish Approved Property"]
Publish --> Live["Live Listing"]
AdminMod["Admin/Moderator Actions"] --> Approve["Approve"]
AdminMod --> Reject["Reject"]
AdminMod --> Suspend["Suspend"]
AdminMod --> Archive["Archive"]
AdminMod --> Restore["Restore"]
Analytics["Analytics"] --> Revenue["Monthly Revenue"]
Analytics --> Breakdowns["Status/Type Breakdowns"]
Analytics --> TopCities["Top Cities"]
```

**Diagram sources**
- [routes.py:538-576](file://app/accommodation/routes.py#L538-L576)
- [routes.py:120-269](file://app/accommodation/routes.py#L120-L269)
- [routes.py:579-709](file://app/accommodation/routes.py#L579-L709)

**Section sources**
- [routes.py:538-576](file://app/accommodation/routes.py#L538-L576)
- [routes.py:120-269](file://app/accommodation/routes.py#L120-L269)
- [routes.py:579-709](file://app/accommodation/routes.py#L579-L709)

### API Endpoints for Availability, Booking, and Property Management
- Payment options endpoint returns enabled methods and property-specific capabilities for a given amount.
- Property moderation endpoints handle approve, publish, reject, request changes, suspend, reinstate, archive, and restore.
- Admin edit property route updates comprehensive property fields, recalculates timezone when location changes, and persists changes.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Accommodation Routes"
participant Policy as "PaymentPolicyService"
Client->>Routes : GET /api/checkout/payment-options?property_id=&amount=
Routes->>Policy : get_allowed_options(property_id, amount)
Policy-->>Routes : Options payload
Routes-->>Client : JSON response
```

**Diagram sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)

**Section sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes.py:120-269](file://app/accommodation/routes.py#L120-L269)
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)

### Integration with Wallet and Events
- Wallet integration:
  - Booking stores wallet_txn_id and payment_method; PaymentStateMachine marks processing/paid/refunded with wallet references.
  - PaymentPolicyService determines allowed options per property and amount.
- Events integration:
  - Booking captures context_type and context_id, plus event_id and event_participation_id for event-based accommodations.
  - Property has event_host_registrations relationship linking to EventHostRegistration.

**Section sources**
- [booking.py:217-228](file://app/accommodation/models/booking.py#L217-L228)
- [property.py:318-324](file://app/accommodation/models/property.py#L318-L324)
- [payment_states.py:257-301](file://app/accommodation/state_machine/payment_states.py#L257-L301)

## Dependency Analysis
- Routes depend on models for data access and validation, services for business logic, and state machines for lifecycle enforcement.
- Models depend on each other via relationships (Property ↔ RoomType ↔ Room, Property ↔ AccommodationBooking).
- State machines are independent: BookingStateMachine governs booking lifecycle; PaymentStateMachine governs financial state.
- External integrations include Wallet (payment events, wallet_txn_id) and Events (context fields, relationships).

```mermaid
graph LR
Routes["Routes"] --> Models["Models"]
Routes --> Services["Services"]
Routes --> SM["State Machines"]
Models --> RelA["Relationships"]
SM --> BookingSM["BookingStateMachine"]
SM --> PaymentSM["PaymentStateMachine"]
Routes --> Wallet["Wallet"]
Routes --> Events["Events"]
```

**Diagram sources**
- [routes.py:1-800](file://app/accommodation/routes.py#L1-L800)
- [booking_states.py:1-295](file://app/accommodation/state_machine/booking_states.py#L1-L295)
- [payment_states.py:1-452](file://app/accommodation/state_machine/payment_states.py#L1-L452)

**Section sources**
- [routes.py:1-800](file://app/accommodation/routes.py#L1-L800)

## Performance Considerations
- Use property-local timezone for availability and check-in decisions to avoid incorrect date comparisons across timezones.
- Prefer immutable policy snapshots for cancellation quotes to reduce repeated policy resolution overhead.
- Indexes on property status, owner, price range, geolocation, and booking dates support efficient queries for search, analytics, and availability.
- Avoid eager loading large media sets; rely on unified media service with lazy resolution and fallbacks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Payment option lookup failures:
  - Ensure property_id and amount are valid; handle exceptions and return error responses.
- View count update retries:
  - Implement retry with backoff for serialization errors; log warnings and rollback on failure.
- Moderation actions:
  - Validate user roles and property existence; flash appropriate messages and redirect to admin properties.
- Cancellation quote computation:
  - Verify policy snapshot completeness; fall back to legacy resolution when necessary; ensure decimal quantization.

**Section sources**
- [routes.py:78-95](file://app/accommodation/routes.py#L78-L95)
- [routes.py:97-117](file://app/accommodation/routes.py#L97-L117)
- [routes.py:120-269](file://app/accommodation/routes.py#L120-L269)
- [booking.py:535-800](file://app/accommodation/models/booking.py#L535-L800)

## Conclusion
The Accommodation domain provides a robust foundation for property management, room type definitions, availability scheduling, and a clear separation between booking and payment lifecycles. The state machines enforce valid transitions, while models and services implement availability calculations, cancellation policies, and guest registration workflows. Host dashboards and admin moderation tools streamline property operations, and integration points with Wallet and Events enable comprehensive booking experiences. Adhering to timezone-aware computations and immutable policy snapshots ensures correctness and performance across the system.