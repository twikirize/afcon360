# Business Domains

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)
- [routes.py](file://app/transport/routes.py)
- [models.py](file://app/transport/models.py)
- [routes.py](file://app/wallet/routes.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/tourism/routes.py)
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
This document explains Pamoja’s independent business domains and how they compose into seamless customer journeys across accommodation, transport, payments, events, and tourism. Each domain is designed to operate independently while exposing clear integration points so that a guest can discover an event, book accommodation, arrange transport, pay through the wallet, and receive coordinated communications. The focus is on domain models, state machines, business rules, API endpoints, and cross-domain composition patterns.

## Project Structure
Pamoja organizes each domain under its own package with routes, models, services, and utilities:
- Accommodation: property management, room types, availability, booking lifecycle, guest coordination, host operations.
- Transport: driver and vehicle management, booking matching, real-time tracking, fleet operations, provider integration.
- Wallet and Payments: double-entry ledger, account management, transaction processing, escrow, payment method integrations.
- Events: event lifecycle, registration and ticketing, attendee coordination, metrics.
- Tourism: experience discovery and listing moderation.

```mermaid
graph TB
subgraph "Accommodation"
A_R["Routes"]
A_M["Property & Booking Models"]
A_S["State Machine"]
end
subgraph "Transport"
T_R["Routes"]
T_M["Driver, Vehicle, Booking Models"]
end
subgraph "Wallet"
W_R["Routes"]
W_M["Ledger & Account Models"]
end
subgraph "Events"
E_R["Routes"]
end
subgraph "Tourism"
TOUR_R["Routes"]
end
A_R --> A_M
A_R --> A_S
T_R --> T_M
W_R --> W_M
E_R --> W_R
A_R --> W_R
T_R --> W_R
TOUR_R --> E_R
```

**Diagram sources**
- [routes.py](file://app/accommodation/routes.py)
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)
- [routes.py](file://app/transport/routes.py)
- [models.py](file://app/transport/models.py)
- [routes.py](file://app/wallet/routes.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/tourism/routes.py)

**Section sources**
- [routes.py](file://app/accommodation/routes.py)
- [routes.py](file://app/transport/routes.py)
- [routes.py](file://app/wallet/routes.py)
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/tourism/routes.py)

## Core Components
- Accommodation Domain: Property and RoomType entities, booking lifecycle, cancellation policy engine, guest identity and registration, host moderation, and payment option resolution.
- Transport Domain: DriverProfile, Vehicle, and booking entities; service type catalog; fare estimation; availability and nearby drivers; marketplace applications; owner/operator permissions.
- Wallet Domain: Double-entry ledger (AccountModel, LedgerEntryModel), account creation and activation, deposit routing by source and currency, KYC limits, and audit logging.
- Events Domain: Event listing, landing context, organizer dashboards, registration flow with group support, payment method selection, and analytics/export.
- Tourism Domain: Public listings, detail view, moderator actions, and flagging workflow.

**Section sources**
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)
- [routes.py](file://app/transport/routes.py)
- [models.py](file://app/transport/models.py)
- [routes.py](file://app/wallet/routes.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/tourism/routes.py)

## Architecture Overview
The platform composes customer journeys by chaining domain APIs:
- Discovery: Tourism lists experiences; Events list events; Accommodation surfaces properties near event cities; Transport shows service options.
- Booking: Guests select accommodations or transport; Events register attendees; Payments are routed through Wallet.
- Coordination: Hosts manage bookings; Drivers accept assignments; Attendees receive QR codes and check-in flows; Wallet settles funds and releases escrow.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Events as "Events Routes"
participant Accommodation as "Accommodation Routes"
participant Transport as "Transport Routes"
participant Wallet as "Wallet Routes"
Guest->>Events : GET /events/<slug>
Events-->>Guest : Event context + ticket tiers
Guest->>Accommodation : GET /api/checkout/payment-options?property_id=...
Accommodation-->>Guest : Allowed payment methods
Guest->>Transport : POST /api/fare/estimate
Transport-->>Guest : Fare breakdown
Guest->>Wallet : POST /wallet/deposit (source, amount, currency)
Wallet-->>Guest : Deposit receipt
Guest->>Accommodation : Create booking (dates, rooms, payment)
Guest->>Events : POST /events/<slug>/register
Guest->>Transport : Book ride (service_type, pickup, dropoff)
Accommodation-->>Guest : Booking reference
Events-->>Guest : Registration confirmation
Transport-->>Guest : Booking confirmation
```

**Diagram sources**
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/accommodation/routes.py)
- [routes.py](file://app/transport/routes.py)
- [routes.py](file://app/wallet/routes.py)

## Detailed Component Analysis

### Accommodation Domain
The Accommodation domain manages properties, room types, availability, bookings, cancellations, and host operations. It exposes public and admin routes, integrates with payment policies, and coordinates with Events for context-aware bookings.

Key responsibilities:
- Property lifecycle: draft → submitted → under_review → approved → active/published → suspended/archived.
- Room types and capacity constraints.
- Availability scheduling and date-range validation.
- Booking lifecycle with status transitions and payment states.
- Cancellation policy engine with pre-checkin, mid-stay, and no-show phases.
- Guest identity and registration deadlines.
- Payment option resolution per property and amount.

```mermaid
classDiagram
class Property {
+string title
+string slug
+string property_type
+string listing_type
+decimal base_price_per_night
+boolean is_verified
+boolean is_active
+boolean is_publicly_visible
+can_be_booked() bool
+is_publicly_viewable() bool
}
class AccommodationBooking {
+string booking_reference
+date check_in
+date check_out
+integer num_nights
+string status
+string payment_status
+get_cancellation_quote() dict
+confirm() void
+cancel(user_id, reason) tuple
}
class BookingStateMachine {
+transition(booking, target_state, ...)
}
Property --> AccommodationBooking : "has many"
AccommodationBooking --> BookingStateMachine : "uses"
```

**Diagram sources**
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)

Business rules and state machine highlights:
- Public visibility requires the property to be bookable, publicly visible, and have at least one active room type.
- Booking statuses include draft, held, pending_payment, pending_approval, confirmed, checked_in, checked_out, closed, cancelled, no_show, expired, refunded.
- Payment statuses include unpaid, pending, processing, paid, partially_paid, failed, refunded, partial_refund.
- Cancellation quotes resolve from policy snapshots, then property overrides, then system defaults, returning allowed, phase, refundable_base, refund, fine, nights_remaining, days_until_checkin.

API endpoints and integration points:
- Checkout payment options: GET /api/checkout/payment-options?property_id=...&amount=... returns enabled methods and capabilities.
- Admin and moderation routes for approve/reject/suspend/archive/restore.
- Host publish route after approval and readiness checks.
- Analytics endpoints aggregating revenue, booking status/type breakdowns, property/listing types, top cities.

Integration with other domains:
- Events: booking context fields link to event participation and event IDs.
- Wallet: payment_method and wallet_txn_id recorded on booking; payment policy service resolves available methods.
- Tourism: not directly coupled; tourism provides discovery surfaces that can link to accommodation search.

**Section sources**
- [routes.py](file://app/accommodation/routes.py)
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)

### Transport Domain
The Transport domain handles driver profiles, vehicles, bookings, service types, fare estimation, availability, nearby drivers, and marketplace applications. It enforces ownership and permissions, supports JSON responses for AJAX, and integrates with Wallet for payments.

Key responsibilities:
- Driver verification, compliance, performance metrics, and operational zones.
- Vehicle specifications, insurance, maintenance, and current assignment tracking.
- Service type catalog and fare estimation.
- Real-time availability and nearby driver discovery.
- Owner application review and marketplace approvals.

```mermaid
classDiagram
class DriverProfile {
+bigint user_id
+string driver_code
+verification_tier
+compliance_status
+bool is_online
+bool is_available
+update_location(lat, lng, accuracy) void
+current_assignment()
}
class Vehicle {
+string license_plate
+string make
+string model
+int year
+vehicle_class
+json current_location
+bool is_available
+current_assignment()
+current_driver()
}
class BookingStatus {
<<enum>>
}
DriverProfile --> Vehicle : "drives via history"
Vehicle --> BookingStatus : "lifecycle"
```

**Diagram sources**
- [models.py](file://app/transport/models.py)

API endpoints and integration points:
- Health and status: GET /health, GET /api/status.
- Fare estimate: POST /api/fare/estimate with service_type, vehicle_class, distance_km.
- Availability: GET /api/availability returns vehicles by class.
- Nearby drivers: GET /api/drivers/nearby?zone=&vehicle_class=&limit=.
- Home and service detail pages with JSON fallback for AJAX.
- Dashboard overview and performance views.
- Marketplace owner application review, approve, reject.

Integration with other domains:
- Wallet: payment methods retrieval and booking payment references.
- Events: accommodation pane integration for passenger bookings.
- Geo: location updates and service areas.

**Section sources**
- [routes.py](file://app/transport/routes.py)
- [models.py](file://app/transport/models.py)

### Wallet and Payment System
The Wallet domain implements double-entry accounting, account management, transaction processing, escrow functionality, and payment method integrations. Balances are derived from immutable ledger entries; accounts track owner type, currency, volume limits, and freeze state.

Key responsibilities:
- Account creation and activation with terms acceptance and KYC checks.
- Deposits from mobile money, Flutterwave, or authorized agents; currency-to-country mapping and operator selection.
- Transaction usage counting and limit enforcement.
- Audit logging for critical financial events.

```mermaid
classDiagram
class AccountModel {
+uuid id
+string account_number
+string owner_type
+bigint user_id
+bigint organisation_id
+string account_type
+string status
+string currency
+bool is_frozen
+freeze(reason, frozen_by) void
+unfreeze() void
}
class LedgerEntryModel {
+uuid id
+uuid transaction_id
+uuid account_id
+string entry_type
+decimal amount
+string currency
+datetime created_at
+json meta
}
AccountModel "1" --> "*" LedgerEntryModel : "double-entry legs"
```

**Diagram sources**
- [ledger.py](file://app/wallet/models/ledger.py)

API endpoints and integration points:
- Wallet home and dashboard: GET /wallet/, GET /wallet/home, GET /wallet/dashboard.
- Activation: GET/POST /wallet/activate with CSRF and terms acceptance.
- Creation: GET/POST /wallet/create with KYC tier and terms acceptance.
- Deposit: GET/POST /wallet/deposit with source validation (mobile_money, flutterwave, agent), amount, currency, and KYC limit checks.

Integration with other domains:
- Accommodation: payment options resolved per property; booking records store payment_method and wallet_txn_id.
- Transport: payment methods retrieval and booking payment references.
- Events: payment method selection for registrations.

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [ledger.py](file://app/wallet/models/ledger.py)

### Events Domain
The Events domain manages event lifecycle, registration and ticketing, attendee coordination, and metrics collection. It provides public listing, landing context, organizer dashboards, registration flows with group support, and CSV export.

Key responsibilities:
- Event listing and landing page with safe template context.
- Organizer create/edit workflows with rate limiting and JSON/form handling.
- Registration gate checks, group size caps, and inline group registration.
- Payment method selection per event currency.
- Analytics and attendee export.

```mermaid
flowchart TD
Start(["Event Landing"]) --> Resolve["Resolve event by public_id or slug"]
Resolve --> Found{"Event found?"}
Found --> |No| NotFound["Render not found"]
Found --> |Yes| BuildContext["Build event context"]
BuildContext --> CanRegister{"Can register?"}
CanRegister --> |No| Unavailable["Show unavailable page"]
CanRegister --> |Yes| ShowForm["Render registration form"]
ShowForm --> Submit["POST /events/<identifier>/register"]
Submit --> GateCheck["Registration gate error?"]
GateCheck --> |Yes| Error["Return error JSON"]
GateCheck --> |No| GroupSize{"Group size <= MAX_INLINE_GROUP_SIZE?"}
GroupSize --> |No| BulkUpload["Require bulk upload"]
GroupSize --> |Yes| CreateRegistrations["Create registrations"]
CreateRegistrations --> Success["Return success JSON"]
```

**Diagram sources**
- [routes.py](file://app/events/routes.py)

API endpoints and integration points:
- Listing: GET /.
- Landing: GET /<identifier>.
- Event by public_id: GET /api/event/<public_id>.
- Properties for event: GET /api/<identifier>/properties.
- Hub and dashboards: GET /hub, GET /attendee-dashboard, GET /organizer/dashboard/<identifier>, GET /service-provider/dashboard.
- Create/Edit: GET/POST /create, GET/POST /<identifier>/edit.
- Scanner: GET /<identifier>/scanner.
- Analytics: GET /<identifier>/analytics.
- Export: GET /<identifier>/export.
- Payment methods: GET /api/<identifier>/payment-methods.
- Register: GET/POST /<identifier>/register.

Integration with other domains:
- Accommodation: property search fallback when module unavailable; context metadata links to event details.
- Wallet: balance display and payment method selection.
- Transport: accommodation pane integration for passenger bookings.

**Section sources**
- [routes.py](file://app/events/routes.py)

### Tourism Domain
The Tourism domain provides experience discovery and listing moderation. It tracks lightweight analytics, logs forensic attempts for detail views, and supports moderator approve/reject/flag workflows.

Key responsibilities:
- Public listing home page with published items.
- Detail view with KYC tier calculation and forensic audit logging.
- Moderator queue and single-listing review.
- Approve, reject, and flag actions with reasons and priorities.

API endpoints and integration points:
- Home: GET /.
- Detail: GET /detail/<slug>.
- Moderate: GET /moderate.
- Moderate listing: GET /moderate/listing/<id>.
- Moderate action: POST /moderate/<entity_type>/<id>/<action>.
- Flag listing: POST /moderate/listing/<id>/flag.

Integration with other domains:
- Events: discovery surface may link to event-related experiences.
- Accommodation and Transport: not directly coupled; tourism acts as a discovery layer.

**Section sources**
- [routes.py](file://app/tourism/routes.py)

## Dependency Analysis
Cross-domain dependencies are intentionally minimal and explicit:
- Events depend on Wallet for payment methods and balance display.
- Accommodation depends on Wallet for payment options and records wallet_txn_id on bookings.
- Transport depends on Wallet for payment methods and records booking payment references.
- Tourism is largely independent but can link to Events and other discovery surfaces.

```mermaid
graph LR
Events --> Wallet
Accommodation --> Wallet
Transport --> Wallet
Tourism --> Events
Accommodation --> Events
Transport --> Events
```

**Diagram sources**
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/accommodation/routes.py)
- [routes.py](file://app/transport/routes.py)
- [routes.py](file://app/wallet/routes.py)
- [routes.py](file://app/tourism/routes.py)

**Section sources**
- [routes.py](file://app/events/routes.py)
- [routes.py](file://app/accommodation/routes.py)
- [routes.py](file://app/transport/routes.py)
- [routes.py](file://app/wallet/routes.py)
- [routes.py](file://app/tourism/routes.py)

## Performance Considerations
- Use JSON fallbacks and pagination helpers to reduce payload sizes and improve AJAX responsiveness.
- Leverage indexes defined in models (e.g., property city/country, booking dates, driver online flags, vehicle class/status) for efficient queries.
- Apply rate limiting on sensitive endpoints such as event creation and registration.
- Derive balances from ledger entries rather than storing denormalized balances to avoid consistency overhead.
- Cache dashboard data where appropriate and fail open for optional services like Redis-backed rate limiting.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Wallet activation failures: ensure CSRF token present, terms accepted, and KYC requirements met; verify account exists and ownership matches.
- Deposit errors: validate source against allowed values, enforce positive amounts, and check KYC limits before processing.
- Event registration errors: confirm registration gates pass, group size within limits, and ticket tier validity; return structured JSON errors.
- Accommodation cancellation quotes: inspect policy snapshot version and effective policy resolution; fall back to legacy behavior only when necessary.
- Transport ownership checks: verify owner_type and owner_id relationships; ensure organization permissions for fleet access.

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [routes.py](file://app/events/routes.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [routes.py](file://app/transport/routes.py)

## Conclusion
Pamoja’s domains are independently operable yet composed into cohesive customer journeys. Accommodation manages property and booking lifecycles with robust cancellation policies; Transport orchestrates drivers, vehicles, and matching; Wallet provides secure double-entry accounting and escrow; Events handles registration and attendee coordination; Tourism offers discovery and moderation. Clear API boundaries and explicit integration points enable seamless experiences across all domains while preserving domain independence.

[No sources needed since this section summarizes without analyzing specific files]