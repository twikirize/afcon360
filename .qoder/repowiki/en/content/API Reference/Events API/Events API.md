# Events API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [api.py](file://app/events/api.py)
- [services.py](file://app/events/services.py)
- [models.py](file://app/events/models.py)
- [constants.py](file://app/events/constants.py)
- [inventory.py](file://app/events/inventory.py)
- [sale_guard.py](file://app/events/sale_guard.py)
- [routes_accommodation.py](file://app/events/routes_accommodation.py)
- [routes_organizer.py](file://app/events/routes_organizer.py)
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
This document provides comprehensive API documentation for the Events domain endpoints. It covers event creation, registration management, attendee coordination, ticketing, analytics, state machine transitions, inventory management, and integrations with accommodation services. It also includes practical client implementation examples, concurrency handling strategies for high-demand events, and scalability considerations.

## Project Structure
The Events module is organized by feature boundaries:
- Routes define HTTP entry points for public, organizer, admin, and service provider roles.
- Services encapsulate business logic such as availability checks, registration processing, and moderation actions.
- Models define persistent entities including Event, TicketType, EventRegistration, and related relationships.
- Inventory primitives provide atomic seat reservation and capacity management.
- Sale guard provides a global or per-event kill switch for onsales.
- Accommodation routes integrate event attendees with hotel/community-host bookings.

```mermaid
graph TB
subgraph "HTTP Layer"
R["Flask Routes<br/>app/events/routes.py"]
RA["Accommodation Routes<br/>app/events/routes_accommodation.py"]
RO["Organizer Routes<br/>app/events/routes_organizer.py"]
API["Favorites API<br/>app/events/api.py"]
end
subgraph "Business Layer"
S["EventService<br/>app/events/services.py"]
I["Inventory Primitives<br/>app/events/inventory.py"]
SG["Sale Guard<br/>app/events/sale_guard.py"]
end
subgraph "Data Layer"
M["Models<br/>app/events/models.py"]
C["Constants & Enums<br/>app/events/constants.py"]
end
R --> S
RA --> S
RO --> S
API --> S
S --> M
S --> I
R --> SG
S --> C
```

**Diagram sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [routes_accommodation.py:1-60](file://app/events/routes_accommodation.py#L1-L60)
- [routes_organizer.py:1-40](file://app/events/routes_organizer.py#L1-L40)
- [api.py:1-42](file://app/events/api.py#L1-L42)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [inventory.py:1-60](file://app/events/inventory.py#L1-L60)
- [sale_guard.py:1-40](file://app/events/sale_guard.py#L1-L40)
- [models.py:1-120](file://app/events/models.py#L1-L120)
- [constants.py:1-60](file://app/events/constants.py#L1-L60)

**Section sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [models.py:1-120](file://app/events/models.py#L1-L120)
- [constants.py:1-60](file://app/events/constants.py#L1-L60)
- [inventory.py:1-60](file://app/events/inventory.py#L1-L60)
- [sale_guard.py:1-40](file://app/events/sale_guard.py#L1-L40)
- [routes_accommodation.py:1-60](file://app/events/routes_accommodation.py#L1-L60)
- [routes_organizer.py:1-40](file://app/events/routes_organizer.py#L1-L40)
- [api.py:1-42](file://app/events/api.py#L1-L42)

## Core Components
- EventService: Central business logic for event lifecycle, availability snapshots, registration gating, moderation transitions, and dashboard data aggregation.
- Models: Event, TicketType, EventRegistration, and related tables enforce referential integrity, unique constraints, and audit fields.
- Inventory: Atomic decrement/increment primitives and TicketHold lifecycle for high-concurrency sales.
- Sale Guard: Global/per-event sale mode control to protect onsales under high demand.
- Accommodation Integration: Assign/unassign attendees to hotel bookings via GuestCoordinationService.

Key responsibilities:
- Availability snapshot computation and caching.
- Registration gate validation (event status, deadlines, ticket windows).
- Idempotency and deduplication for registration submissions.
- Moderation state transitions with permission checks and audit logs.
- Capacity management with atomic operations and event-level caps.

**Section sources**
- [services.py:120-460](file://app/events/services.py#L120-L460)
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [inventory.py:190-400](file://app/events/inventory.py#L190-L400)
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [routes_accommodation.py:141-206](file://app/events/routes_accommodation.py#L141-L206)

## Architecture Overview
The Events API follows a layered architecture:
- HTTP layer exposes REST endpoints for listing, landing pages, dashboards, registration, check-in, analytics, and administrative actions.
- Service layer enforces business rules, computes availability, processes registrations, and coordinates with external modules (wallet, accommodation).
- Data layer persists events, tickets, registrations, and holds with strong constraints and indexes.
- Concurrency controls use Redis-backed idempotency, singleflight cache, and PostgreSQL conditional updates to prevent overselling.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes"
participant Service as "EventService"
participant Inventory as "Inventory"
participant DB as "PostgreSQL"
participant Redis as "Redis"
Client->>Routes : POST /events/<identifier>/register
Routes->>Service : _registration_gate_error()
Service->>DB : Read event + ticket types
Service-->>Routes : Gate result
alt Gate OK
Routes->>Service : register_for_event_*()
Service->>Inventory : reserve_capacity()/decrement_capacity()
Inventory->>DB : Conditional UPDATE tier seats
DB-->>Inventory : Rowcount/updated
Inventory-->>Service : Hold or success
Service->>DB : Create EventRegistration
Service->>Redis : Idempotency key store
Service-->>Routes : Registration result
Routes-->>Client : JSON response
else Gate FAIL
Routes-->>Client : 410/400 error with message
end
```

**Diagram sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:288-460](file://app/events/services.py#L288-L460)
- [inventory.py:315-400](file://app/events/inventory.py#L315-L400)

## Detailed Component Analysis

### Event Creation and Management
- Endpoints:
  - GET/POST /events/create
  - GET/POST /events/<identifier>/edit
  - GET /events/<identifier>
  - GET /events/api/event/<public_id>
  - GET /events/api/<identifier>/properties
- Request schemas:
  - Event creation supports form and JSON payloads; required fields include name, city, start_date; optional fields include description, category, venue, country, timezone_name, end_date, max_capacity, currency, registration_required, registration_opens_at, registration_closes_at, website, contact_email, contact_phone, metadata, and ticket_tiers array.
  - Edit endpoint accepts JSON payload with same fields; server converts venue-local times to UTC using the event’s IANA timezone.
- Response schemas:
  - Event objects expose public_id, slug, event_ref, name, description, category, city, country, venue, timezone_name, start_date, end_date, created_at, updated_at, max_capacity, registration_required, registration_fee, currency, status, featured, organizer_id, website, contact_email, contact_phone, metadata, approved_at, rejected_at, rejection_reason, and ticket_types.
- Business rules:
  - Slug uniqueness enforced at DB level.
  - Timezone validation requires valid IANA zone; venue changes trigger re-resolution.
  - Registration deadlines parsed from venue-local wall time into UTC.
  - Auto-publish/auto-approve based on trust level and settings.

```mermaid
flowchart TD
Start(["Create/Edit Event"]) --> Validate["Validate Required Fields"]
Validate --> Valid{"Valid?"}
Valid --> |No| ReturnError["Return 400 with field errors"]
Valid --> |Yes| ResolveTZ["Resolve Venue Timezone"]
ResolveTZ --> ParseDeadlines["Parse registration_opens_at/closes_at"]
ParseDeadlines --> Persist["Persist Event + TicketTypes"]
Persist --> Success["Return Event DTO"]
ReturnError --> End(["Exit"])
Success --> End
```

**Diagram sources**
- [routes.py:357-500](file://app/events/routes.py#L357-L500)
- [services.py:719-800](file://app/events/services.py#L719-L800)
- [models.py:146-240](file://app/events/models.py#L146-L240)

**Section sources**
- [routes.py:357-500](file://app/events/routes.py#L357-L500)
- [services.py:719-800](file://app/events/services.py#L719-L800)
- [models.py:146-240](file://app/events/models.py#L146-L240)

### Public Event Listing and Landing
- Endpoints:
  - GET /events/
  - GET /events/<identifier>
  - GET /events/api/event/<public_id>
  - GET /events/api/<identifier>/properties
- Behavior:
  - List returns published events only.
  - Landing builds a safe template context and integrates property suggestions when applicable.
  - Properties endpoint returns JSON with properties list and count.

**Section sources**
- [routes.py:129-208](file://app/events/routes.py#L129-L208)

### Registration Workflow
- Endpoints:
  - GET /events/<identifier>/register
  - POST /events/<identifier>/register
  - GET /events/api/<identifier>/payment-methods
- Request schemas:
  - Registration supports self, third_party, and group booking types.
  - Group bookings require group_attendees_data JSON array; inline group size capped by MAX_INLINE_GROUP_SIZE.
  - Ticket selection validated against availability window and sold-out state.
- Response schemas:
  - Registration confirmation includes registration_ref, ticket_number, qr_token, payment_status, and status.
- Business rules:
  - Gate checks event expiration, publication status, registration windows, ticket availability, and user duplicates.
  - Idempotency guard prevents duplicate processing.
  - Payment methods endpoint returns available methods and currency.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Register Route"
participant Service as "EventService"
participant Inv as "Inventory"
participant Wallet as "WalletService"
participant DB as "PostgreSQL"
Client->>Route : POST /events/<identifier>/register {booking_type, ticket_type_id, ...}
Route->>Service : _registration_gate_error(event, ticket_type_id)
Service->>DB : Snapshot availability
Service-->>Route : Gate OK or Error
alt Gate OK
Route->>Inv : reserve_capacity()/decrement_capacity()
Inv->>DB : Conditional UPDATE seats
DB-->>Inv : Updated rows
Inv-->>Route : Hold or success
Route->>Service : create registration record
Route->>Wallet : process payment (if paid)
Wallet-->>Route : txn_id
Route-->>Client : 201 {registration_ref, qr_token, status}
else Gate FAIL
Route-->>Client : 410/400 {error, message}
end
```

**Diagram sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:288-460](file://app/events/services.py#L288-L460)
- [inventory.py:315-400](file://app/events/inventory.py#L315-L400)

**Section sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:288-460](file://app/events/services.py#L288-L460)
- [inventory.py:315-400](file://app/events/inventory.py#L315-L400)

### Attendee Coordination and Check-In
- Endpoints:
  - GET /events/<identifier>/scanner
  - GET /events/<identifier>/export
  - GET /events/<identifier>/analytics
- Behavior:
  - Scanner interface validates staff permissions and renders scanner UI.
  - Export generates CSV of attendees with ref, name, email, ticket type, status, registered_at.
  - Analytics aggregates stats, daily trends, checkin trends, revenue by ticket, and demographics.

**Section sources**
- [routes.py:502-593](file://app/events/routes.py#L502-L593)

### Organizer Dashboards and Universal Dispatch
- Endpoints:
  - GET /events/organizer/dashboards
  - GET /events/organizer/scanner
  - GET /events/organizer/export
  - GET /events/organizer/staff
  - GET /events/organizer/waitlist
- Behavior:
  - Universal dispatch lists all events the current user organizes and routes to specific tools.
  - Waitlist view counts pending waitlists across events.

**Section sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)

### Accommodation Integration
- Endpoints:
  - GET /events/accommodation
  - GET /events/<slug>/accommodation
  - GET /events/api/<slug>/accommodation/attendees
  - GET /events/api/<slug>/accommodation/inventory
  - POST /events/api/<slug>/accommodation/assign
  - POST /events/api/<slug>/accommodation/unassign
  - POST /events/api/<slug>/accommodation/bulk-assign
  - GET /events/api/<slug>/accommodation/bulk-assign-template
- Behavior:
  - Attendees needing accommodation assignment are paginated and searchable.
  - Inventory view shows hotel bookings with payment visibility fields.
  - Assign/unassign operations delegate to GuestCoordinationService with capability checks.
  - Bulk assign accepts CSV mapping attendee emails to booking references.

```mermaid
flowchart TD
AStart(["Accommodation Assign"]) --> Auth["Check can_view_coordination"]
Auth --> Valid{"Valid request?"}
Valid --> |No| ErrResp["Return 403/400 with code/message"]
Valid --> |Yes| ServiceCall["GuestCoordinationService.assign_accommodation(...)"]
ServiceCall --> Result["Return assignment_ref/status"]
ErrResp --> AEnd(["Exit"])
Result --> AEnd
```

**Diagram sources**
- [routes_accommodation.py:141-206](file://app/events/routes_accommodation.py#L141-L206)

**Section sources**
- [routes_accommodation.py:25-273](file://app/events/routes_accommodation.py#L25-L273)

### Favorites and Organizer Eligibility API
- Endpoints:
  - POST /api/events/<public_id>/toggle-favorite
  - GET /api/events/become-organizer/eligibility
- Behavior:
  - Toggle favorite updates UserDashboardConfig.featured_items and returns favorited flag and count.
  - Eligibility query returns organizer eligibility details.

**Section sources**
- [api.py:1-42](file://app/events/api.py#L1-L42)

### State Machine Transitions
- Statuses:
  - DRAFT, PENDING_APPROVAL, APPROVED, REJECTED, PUBLISHED, SUSPENDED, PAUSED, COMPLETED, CANCELLED, ARCHIVED, DELETED.
- Allowed transitions defined centrally; service layer enforces permissions and writes moderation logs.
- Special behaviors:
  - Auto-publish on approval for medium-trust users if configured.
  - Cancel action triggers cancellation of associated accommodation bookings.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> PENDING_APPROVAL : "submit"
PENDING_APPROVAL --> APPROVED : "approve"
PENDING_APPROVAL --> REJECTED : "reject"
APPROVED --> PUBLISHED : "publish"
PUBLISHED --> SUSPENDED : "suspend"
PUBLISHED --> PAUSED : "pause"
PUBLISHED --> COMPLETED : "end_date passes"
PUBLISHED --> CANCELLED : "cancel"
CANCELLED --> ARCHIVED : "archive"
ARCHIVED --> DELETED : "admin remove"
REJECTED --> DELETED : "delete"
PUBLISHED --> DELETED : "admin remove"
```

**Diagram sources**
- [constants.py:93-196](file://app/events/constants.py#L93-L196)
- [services.py:574-681](file://app/events/services.py#L574-L681)

**Section sources**
- [constants.py:93-196](file://app/events/constants.py#L93-L196)
- [services.py:574-681](file://app/events/services.py#L574-L681)

### Inventory Management and High-Demand Sales
- Primitives:
  - decrement_capacity(ticket_type_id, quantity, event_id): atomic decrement without hold.
  - increment_capacity(ticket_type_id, quantity): atomic increment to return seats.
  - reserve_capacity(event_id, ticket_type_id, quantity, user_id, hold_minutes, idempotency_key, commit): decrements seats and creates TicketHold with TTL.
  - release_hold(hold, reason): releases reserved hold and returns seats.
  - confirm_reservation(hold, wallet_txn_id, registration_id): marks hold confirmed; idempotent.
- Invariants:
  - Event-level cap enforced via row lock and derived consumed seats calculation.
  - Tier-level cap enforced via conditional UPDATE ensuring no oversell.
  - Deadlock/serialization retries applied to critical paths.

```mermaid
flowchart TD
RStart(["Reserve Seats"]) --> CheckQty["Validate quantity >= 1"]
CheckQty --> Decrement["_atomic_decrement(event_id, ticket_type_id, quantity)"]
Decrement --> EventCap{"Event cap applies?"}
EventCap --> |Yes| LockEvent["Lock event row + compute consumed"]
LockEvent --> CapOK{"Within cap?"}
CapOK --> |No| RaiseErr["Raise ReservationInventoryError"]
CapOK --> |Yes| UpdateTier["Conditional UPDATE tier.available_seats"]
EventCap --> |No| UpdateTier
UpdateTier --> Rows{"Rows updated?"}
Rows --> |No| InspectTT["Inspect ticket type: not found/inactive/unlimited/insufficient"]
InspectTT --> RaiseErr
Rows --> |Yes| CreateHold["Create TicketHold with TTL"]
CreateHold --> Commit["Commit transaction"]
Commit --> REnd(["Return Hold"])
RaiseErr --> REnd
```

**Diagram sources**
- [inventory.py:190-400](file://app/events/inventory.py#L190-L400)

**Section sources**
- [inventory.py:190-400](file://app/events/inventory.py#L190-L400)

### Sale Guard and Kill Switch
- Modes:
  - open, waitlist_only, paused, closed.
- Behavior:
  - Global and per-event sale modes stored in Redis with fallback to config.
  - Decorator blocks reserve/confirm when mode is not open; returns standardized high-demand or unavailable responses.

**Section sources**
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)

## Dependency Analysis
- Routes depend on EventService for business logic and on models for persistence.
- EventService depends on constants for status enums and transitions, on inventory for atomic capacity operations, and on signals/wallet/accommodation modules where available.
- Inventory depends on models (Event, TicketType) and uses SQLAlchemy for atomic updates.
- Accommodation routes depend on GuestCoordinationService and AccommodationBooking models.

```mermaid
graph LR
Routes["routes.py"] --> Service["services.py"]
Routes --> Models["models.py"]
Service --> Constants["constants.py"]
Service --> Inventory["inventory.py"]
Service --> Models
Inventory --> Models
Routes --> SaleGuard["sale_guard.py"]
RoutesAcc["routes_accommodation.py"] --> Service
RoutesAcc --> Models
```

**Diagram sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [models.py:1-120](file://app/events/models.py#L1-L120)
- [constants.py:1-60](file://app/events/constants.py#L1-L60)
- [inventory.py:1-60](file://app/events/inventory.py#L1-L60)
- [sale_guard.py:1-40](file://app/events/sale_guard.py#L1-L40)
- [routes_accommodation.py:1-60](file://app/events/routes_accommodation.py#L1-L60)

**Section sources**
- [routes.py:1-120](file://app/events/routes.py#L1-L120)
- [services.py:1-120](file://app/events/services.py#L1-L120)
- [models.py:1-120](file://app/events/models.py#L1-L120)
- [constants.py:1-60](file://app/events/constants.py#L1-L60)
- [inventory.py:1-60](file://app/events/inventory.py#L1-L60)
- [sale_guard.py:1-40](file://app/events/sale_guard.py#L1-L40)
- [routes_accommodation.py:1-60](file://app/events/routes_accommodation.py#L1-L60)

## Performance Considerations
- Availability snapshot caching:
  - Redis-backed singleflight reduces DB load during sale-open spikes.
  - Cache TTL configurable; presentation-only cache bypassed for mutations.
- Concurrency controls:
  - Idempotency keys in Redis prevent duplicate registration processing.
  - PostgreSQL conditional UPDATE ensures no oversell; event row locking serializes event-level cap decisions.
  - Deadlock/serialization retries wrap critical transactions.
- Rate limiting:
  - Redis-backed rate limiter for create_event endpoint; fail-open behavior logs warnings.
- Scalability recommendations:
  - Use async task queues for heavy post-registration work (notifications, analytics).
  - Partition hot tables with appropriate indexes; avoid N+1 queries in dashboards.
  - Monitor Redis health; degrade gracefully when unavailable.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Registration gate errors:
  - Event expired, not published, registration deadline passed, or ticket not available now.
  - Resolution: Verify event status, registration windows, and ticket availability windows.
- Duplicate registration:
  - Self booking already exists for the user and event.
  - Resolution: Prevent client-side resubmission; rely on idempotency keys.
- Sold out or insufficient inventory:
  - Ticket tier sold out or event reached full capacity.
  - Resolution: Check inventory primitives and event-level cap; consider waitlist flow.
- Sale mode blocking:
  - Global or per-event sale mode set to paused/closed/waitlist_only.
  - Resolution: Adjust sale mode via admin controls; handle 409/503 responses in clients.
- Accommodation assignment failures:
  - Invalid registration_ref or booking_ref; unauthorized access.
  - Resolution: Ensure correct refs and permissions; validate CSV format for bulk assign.

**Section sources**
- [services.py:288-460](file://app/events/services.py#L288-L460)
- [inventory.py:190-400](file://app/events/inventory.py#L190-L400)
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [routes_accommodation.py:141-206](file://app/events/routes_accommodation.py#L141-L206)

## Conclusion
The Events API provides a robust, secure, and scalable foundation for event lifecycle management, registration processing, and attendee coordination. Its design emphasizes atomic inventory operations, strict state transitions, and integration points with accommodation services. Clients should implement idempotency, handle high-demand responses, and respect registration gates to ensure reliable operation under load.

[No sources needed since this section summarizes without analyzing specific files]