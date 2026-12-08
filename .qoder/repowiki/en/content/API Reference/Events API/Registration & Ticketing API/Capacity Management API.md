# Capacity Management API

<cite>
**Referenced Files in This Document**
- [app/events/registration_availability.md](file://app/events/registration_availability.md)
- [app/events/inventory.py](file://app/events/inventory.py)
- [app/events/sale_guard.py](file://app/events/sale_guard.py)
- [app/events/models.py](file://app/events/models.py)
- [app/events/services.py](file://app/events/services.py)
- [app/events/tasks.py](file://app/events/tasks.py)
- [app/events/routes.py](file://app/events/routes.py)
- [app/events/routes_organizer.py](file://app/events/routes_organizer.py)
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

This document describes the event capacity management and availability system for the AFCON360 application. It explains how public availability is computed, how real-time capacity validation prevents overbooking, how waitlist enrollment and conversion work, and how the registration gate protects concurrent registration attempts during high-demand sales.

The system separates presentation from authorization:

- Public availability snapshots are cached for fast display.
- Mutation paths (reservation, payment confirmation, cancellation) always re-read authoritative data immediately before making a decision.
- Inventory changes go through atomic database operations so two clients cannot consume the same seat.
- A Redis-backed sale guard can redirect demand to a waitlist or pause sales without redeploying code.

## Project Structure

Capacity-related behavior spans models, services, inventory primitives, routes, background tasks, and documentation contracts.

```mermaid
graph TB
Client["Client"] --> Routes["Event Routes"]
Routes --> SaleGuard["Sale Guard"]
Routes --> Services["EventService"]
Services --> Availability["Availability Snapshot"]
Services --> Inventory["Inventory Primitives"]
Inventory --> TicketType["TicketType Row"]
Inventory --> TicketHold["TicketHold Row"]
Services --> Waitlist["Waitlist Model"]
Tasks["Background Tasks"] --> Waitlist
Tasks --> Inventory
Cache["Redis Cache"] -. "presentation only" .-> Availability
```

**Diagram sources**
- [app/events/routes.py:3000-3199](file://app/events/routes.py#L3000-L3199)
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)
- [app/events/services.py:288-447](file://app/events/services.py#L288-L447)
- [app/events/inventory.py:190-400](file://app/events/inventory.py#L190-L400)
- [app/events/models.py:556-644](file://app/events/models.py#L556-L644)
- [app/events/models.py:853-889](file://app/events/models.py#L853-L889)
- [app/events/tasks.py:380-579](file://app/events/tasks.py#L380-L579)

**Section sources**
- [app/events/registration_availability.md:1-53](file://app/events/registration_availability.md#L1-L53)
- [app/events/inventory.py:1-31](file://app/events/inventory.py#L1-L31)
- [app/events/sale_guard.py:1-16](file://app/events/sale_guard.py#L1-L16)

## Core Components

### Availability State Contract

Public availability is derived from event dates, registration windows, ticket windows, ticket capacity, and current UTC time. The documented states are:

| State | Meaning | Registration allowed? |
|---|---|---|
| `not_open` | Event is published but registration has not opened yet. | No |
| `open` | Event is published, registration is required, at least one active ticket window is open, and no close/expiry predicate applies. | Yes |
| `closed` | Registration deadline passed, event is not eligible, or tickets are not currently available. | No |
| `sold_out` | Event-level or ticket-level capacity is exhausted. | No |
| `expired` | Event end date has passed. | No |

Expired state takes precedence over all other states. If there is no explicit registration close, registration closes at the start of the event’s `start_date`.

**Section sources**
- [app/events/registration_availability.md:3-21](file://app/events/registration_availability.md#L3-L21)

### Authority and Invariants

- Organizers configure registration opening and closing timestamps; the database enforces that the closing timestamp is after the opening timestamp when both are set.
- Public visitors may observe availability.
- Only authenticated users may initiate registration.
- The registration service recalculates availability with fresh database reads immediately before capacity or payment work.
- Cached availability is presentation-only and never authorizes a reservation.
- Successful registrations and cancellations invalidate the event availability cache.
- No registration is created when the state is `not_open`, `closed`, `sold_out`, or `expired`.

**Section sources**
- [app/events/registration_availability.md:23-35](file://app/events/registration_availability.md#L23-L35)

### Atomic Inventory Primitives

The inventory module is the single place that mutates ticket capacity. Its lifecycle is:

```mermaid
flowchart TD
Start["Reservation Request"] --> CheckQuantity["Validate quantity >= 1"]
CheckQuantity --> LoadModels["Load Event and TicketType"]
LoadModels --> CheckEventExists{"Event exists?"}
CheckEventExists --> |No| ErrorEvent["Raise ReservationInventoryError"]
CheckEventExists --> |Yes| CheckEventCap{"Event max_capacity configured?"}
CheckEventCap --> |Yes| LockEvent["Lock Event row"]
LockEvent --> ComputeConsumed["Compute consumed seats"]
ComputeConsumed --> EventCapExceeded{"consumed + quantity > max_capacity?"}
EventCapExceeded --> |Yes| ErrorFull["Raise ReservationInventoryError"]
EventCapExceeded --> |No| ConditionalDecrement["Conditional UPDATE on TicketType"]
CheckEventCap --> |No| ConditionalDecrement
ConditionalDecrement --> RowsUpdated{"Rows updated?"}
RowsUpdated --> |No| DiagnoseTier["Diagnose missing, inactive, unlimited, or insufficient seats"]
DiagnoseTier --> TierError["Raise precise ReservationInventoryError"]
RowsUpdated --> |Yes| Success["Capacity decremented"]
```

**Diagram sources**
- [app/events/inventory.py:190-273](file://app/events/inventory.py#L190-L273)

Key behaviors:

- `_atomic_decrement` performs a conditional `UPDATE` on `event_ticket_types.available_seats`.
- It does not use a prior snapshot read of the hot tier row, avoiding serialization anomalies under `READ COMMITTED`.
- When an event-level `max_capacity` is configured, the event row is locked while computing consumed seats across limited ticket types.
- `decrement_capacity` is the legacy/fallback path that decrements without creating a hold.
- `increment_capacity` atomically returns seats to the pool.
- `reserve_capacity` decrements inventory immediately and creates a short-lived `TicketHold`.
- `release_hold` releases a reserved hold and returns its seats.
- `confirm_reservation` marks a reserved hold confirmed and is idempotent.

**Section sources**
- [app/events/inventory.py:33-31](file://app/events/inventory.py#L33-L31)
- [app/events/inventory.py:190-273](file://app/events/inventory.py#L190-L273)
- [app/events/inventory.py:275-312](file://app/events/inventory.py#L275-L312)
- [app/events/inventory.py:316-363](file://app/events/inventory.py#L316-L363)
- [app/events/inventory.py:366-400](file://app/events/inventory.py#L366-L400)

### Sale Guard

The sale guard provides an admin kill-switch and per-event sale mode. Valid modes are:

| Mode | Behavior |
|---|---|
| `open` | Normal sales proceed. |
| `waitlist_only` | Reserve/confirm requests return a high-demand response directing clients to the waitlist. |
| `paused` | Sales are temporarily unavailable. |
| `closed` | Sales are disabled. |

Global and per-event modes are stored in Redis with a configuration fallback. The `sale_guard` decorator checks global mode first, then per-event mode when applicable.

**Section sources**
- [app/events/sale_guard.py:1-16](file://app/events/sale_guard.py#L1-L16)
- [app/events/sale_guard.py:24-27](file://app/events/sale_guard.py#L24-L27)
- [app/events/sale_guard.py:56-67](file://app/events/sale_guard.py#L56-L67)
- [app/events/sale_guard.py:70-79](file://app/events/sale_guard.py#L70-L79)
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)

### Waitlist Model

The waitlist tracks pending entries for an event and optional ticket type. Important fields include:

| Field | Purpose |
|---|---|
| `event_id` | Owning event. |
| `user_id` | Linked user account. |
| `ticket_type_id` | Optional ticket type interest. |
| `position` | Queue order for conversion. |
| `status` | Lifecycle state such as `pending` or `converted`. |
| `email` | Contact email. |
| `phone` | Optional contact phone. |
| `notified_at` | When notification was sent. |
| `converted_at` | When converted into a registration. |
| `notification_sent` | Whether notification was already sent. |
| `conversion_attempts` | Retry tracking for conversion. |

A unique constraint prevents duplicate user entries per event.

**Section sources**
- [app/events/models.py:853-889](file://app/events/models.py#L853-L889)

### Ticket Type and Sold-Out Detection

`TicketType` stores `capacity`, `available_seats`, `is_active`, and per-ticket time windows. Sold-out detection logic:

- Unlimited tiers (`capacity == 0`) are never sold out.
- If `available_seats` is missing, it is recomputed from confirmed and checked-in registrations excluding cancelled and expired registrations.
- A tier is sold out when `available_seats <= 0`.

**Section sources**
- [app/events/models.py:556-644](file://app/events/models.py#L556-L644)

### Availability Snapshot Logic

`EventService.get_registration_availability` returns a presentation snapshot. With caching enabled, it uses a singleflight wrapper around `_availability_snapshot`. Mutation paths must pass `use_cache=False` so the database is read immediately before capacity decisions.

The snapshot includes:

| Field | Meaning |
|---|---|
| `state` | One of `not_open`, `open`, `closed`, `sold_out`, `expired`. |
| `event_phase` | `upcoming`, `live`, or `expired`. |
| `reason` | Human-readable reason when not open or closed. |
| `message` | User-facing message. |
| `opens_at` | Registration opening time. |
| `closes_at` | Registration closing time. |
| `total_registrations` | Confirmed plus checked-in registrations. |
| `remaining_capacity` | Event-level remaining capacity when `max_capacity` is configured. |
| `is_sold_out` | Event-level sold-out flag. |
| `ticket_types` | Per-tier counts, windows, and availability. |

The state decision order is:

1. Expired if the event end date is before the venue calendar day.
2. Closed if the event is not in a public registration status.
3. Closed if registration is not required and there are no active tickets.
4. Not open if registration has not opened.
5. Closed if the registration deadline has passed.
6. Sold out if event capacity is exhausted or all active tickets are closed and none are open.
7. Open otherwise.

**Section sources**
- [app/events/services.py:288-447](file://app/events/services.py#L288-L447)

### Background Waitlist Conversion

When capacity becomes available, a background task can convert pending waitlist entries into registrations. The task:

1. Loads the event and ticket type.
2. Queries pending waitlist entries ordered by position.
3. Attempts registration for each entry up to the number of released seats.
4. Marks converted entries and commits once per batch.
5. Retries transient failures with exponential backoff.

**Section sources**
- [app/events/tasks.py:380-473](file://app/events/tasks.py#L380-L473)

### Cancellation and Capacity Release

Cancelling a registration updates the registration status and returns the seat to the ticket pool when the tier has finite capacity. The availability cache is then invalidated.

**Section sources**
- [app/events/services.py:2717-2728](file://app/events/services.py#L2717-L2728)

## Architecture Overview

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Event Route"
participant Guard as "Sale Guard"
participant Service as "EventService"
participant Cache as "Redis Availability Cache"
participant DB as "PostgreSQL"
participant Inventory as "Inventory Module"
participant Hold as "TicketHold"
participant Waitlist as "Waitlist"
Client->>Route : "Check availability"
Route->>Service : "get_registration_availability(event)"
Service->>Cache : "Read cached snapshot"
alt Cache hit
Cache-->>Service : "Snapshot"
else Cache miss or mutation path
Service->>DB : "Query event, tickets, registrations"
DB-->>Service : "Data"
Service-->>Cache : "Write snapshot with TTL"
end
Service-->>Route : "Availability snapshot"
Route-->>Client : "State, remaining capacity, ticket details"
Client->>Route : "Reserve seats"
Route->>Guard : "Check sale mode"
alt Sale mode is waitlist_only or paused
Guard-->>Route : "High demand or unavailable response"
Route-->>Client : "409 or 503"
else Sale mode is open
Guard-->>Route : "Proceed"
Route->>Service : "Registration flow"
Service->>Inventory : "reserve_capacity(event_id, ticket_type_id, quantity)"
Inventory->>DB : "Conditional decrement on TicketType"
DB-->>Inventory : "Rowcount"
alt Seats available
Inventory->>DB : "Create TicketHold"
DB-->>Inventory : "Hold created"
Inventory-->>Service : "TicketHold"
Service-->>Route : "Reservation result"
Route-->>Client : "Hold token and expiry"
else Insufficient seats
Inventory-->>Service : "ReservationInventoryError"
Service-->>Route : "Business rejection"
Route-->>Client : "Sold-out or insufficient seats"
end
end
```

**Diagram sources**
- [app/events/services.py:288-447](file://app/events/services.py#L288-L447)
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)
- [app/events/inventory.py:316-363](file://app/events/inventory.py#L316-L363)
- [app/events/inventory.py:190-273](file://app/events/inventory.py#L190-L273)

## Detailed Component Analysis

### Availability Checking API

#### GET `/api/<slug>/registered-check`

Checks whether an email is already registered for an event slug.

| Aspect | Value |
|---|---|
| Method | GET |
| Path parameter | `slug` |
| Query parameters | `email` |
| Success response | `registered` boolean and message |
| Failure response | JSON error object |

This endpoint is useful for client-side duplication prevention but is not the authoritative capacity gate.

**Section sources**
- [app/events/routes.py:3000-3013](file://app/events/routes.py#L3000-L3013)

#### GET `/api/<slug>/accommodation/available-properties`

Lists accommodation properties available for an attendee’s event dates.

| Aspect | Value |
|---|---|
| Method | GET |
| Path parameter | `slug` |
| Required query parameters | `check_in`, `check_out` |
| Optional query parameters | `num_guests`, `rooms_requested` |
| Success response | `success`, `properties`, `count` |
| Validation failure | HTTP 400 |
| Server failure | HTTP 500 |

This route delegates to the attendee accommodation booking service and is separate from ticket capacity.

**Section sources**
- [app/events/routes.py:3020-3065](file://app/events/routes.py#L3020-L3065)

#### POST `/api/<slug>/accommodation/book`

Creates an accommodation booking for an attendee linked to an event.

| Aspect | Value |
|---|---|
| Method | POST |
| Path parameter | `slug` |
| Required body fields | `property_id`, `check_in`, `check_out` |
| Optional body fields | `num_guests`, `rooms_requested`, `room_type_id`, `payment_timing`, `payment_method`, `special_requests`, `guest_name`, `guest_email`, `guest_phone`, `idempotency_key` |
| Success response | Booking and assignment details |
| Business error | HTTP 400 with code and message |
| Server error | HTTP 500 |

**Section sources**
- [app/events/routes.py:3068-3190](file://app/events/routes.py#L3068-L3190)

### Remaining Capacity and Ticket Details

Remaining capacity is not exposed as a standalone lightweight endpoint in the referenced files. Instead, availability is returned through the event availability snapshot produced by `EventService.get_registration_availability`. Clients should call the event detail or landing context endpoints that invoke this service.

For ticket-level remaining capacity:

| Source | Field |
|---|---|
| Event-level | `remaining_capacity` when `max_capacity > 0` |
| Ticket-level | `remaining` per ticket type |
| Ticket-level | `is_sold_out` per ticket type |
| Ticket-level | `is_available_now` based on window and sold-out state |

Unlimited ticket capacity is represented by `remaining = None`.

**Section sources**
- [app/events/services.py:360-437](file://app/events/services.py#L360-L437)
- [app/events/models.py:586-607](file://app/events/models.py#L586-L607)

### Waitlist Enrollment and Status

There is no dedicated REST endpoint for waitlist enrollment in the referenced route files. Waitlist data is surfaced through organizer views and metrics.

| Area | Behavior |
|---|---|
| Organizer dispatch | Lists events with pending waitlist counts. |
| Waitlist model | Stores per-event, per-user, optional per-ticket-type entries with position and status. |
| Auto-conversion | Background task converts pending entries when seats become available. |
| Metrics | Waitlist count is included in event metrics. |

Practical workflow:

1. Client detects sold-out or high-demand state.
2. Client enrolls the user in the waitlist through the appropriate business layer.
3. System records a pending waitlist entry with position.
4. Background processing converts entries when capacity is released.
5. Converted entries are marked and their conversion timestamp recorded.

**Section sources**
- [app/events/routes_organizer.py:78-108](file://app/events/routes_organizer.py#L78-L108)
- [app/events/models.py:853-889](file://app/events/models.py#L853-L889)
- [app/events/tasks.py:380-473](file://app/events/tasks.py#L380-L473)

### Registration Gate and High-Concurrency Protection

The registration gate combines several layers:

1. **Sale guard**: Global or per-event Redis mode blocks or redirects reserve/confirm flows.
2. **Availability snapshot**: Presentation cache is bypassed for mutations.
3. **Database uniqueness**: Registrations have constraints such as event-email and event-user combinations.
4. **Atomic inventory**: Conditional `UPDATE` on `TicketType.available_seats` prevents double consumption.
5. **Event-level lock**: When `max_capacity` is configured, the event row is locked while computing consumed seats.
6. **Deadlock retry**: Inventory functions are wrapped with deadlock retries.
7. **Idempotency checker**: Redis-based request deduplication falls back to database uniqueness when Redis is unavailable.

```mermaid
flowchart TD
Request["Registration Request"] --> Auth["Authenticated user check"]
Auth --> SaleMode["Sale guard mode check"]
SaleMode --> |open| AvailabilityGate["Fresh availability snapshot"]
SaleMode --> |waitlist_only| WaitlistResponse["Return high-demand waitlist response"]
SaleMode --> |paused or closed| UnavailableResponse["Return temporarily unavailable response"]
AvailabilityGate --> InventoryCheck["Atomic inventory check"]
InventoryCheck --> |Seats available| CreateHold["Create TicketHold"]
InventoryCheck --> |Insufficient seats| SoldOutResponse["Return sold-out or insufficient seats"]
CreateHold --> Payment["Payment step"]
Payment --> Confirm["Confirm reservation"]
Confirm --> Invalidate["Invalidate availability cache"]
Invalidate --> Success["Return registration result"]
```

**Diagram sources**
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)
- [app/events/services.py:288-447](file://app/events/services.py#L288-L447)
- [app/events/inventory.py:190-273](file://app/events/inventory.py#L190-L273)
- [app/events/inventory.py:316-363](file://app/events/inventory.py#L316-L363)
- [app/events/services.py:73-100](file://app/events/services.py#L73-L100)

### Capacity Calculation Logic

Capacity calculation distinguishes three levels:

| Level | Rule |
|---|---|
| Event level | `remaining_capacity = max(0, max_capacity - total_registrations)` when `max_capacity > 0`. |
| Ticket level | `remaining = max(0, capacity - registration_count)` when capacity is finite. |
| Unlimited tier | `remaining = None`; sold-out is false. |

Cancellation increments `available_seats` only when the ticket type has finite capacity. Backfill or stale-state recovery uses `_sync_available_seats`, which counts confirmed and checked-in registrations excluding cancelled and expired rows.

**Section sources**
- [app/events/services.py:354-437](file://app/events/services.py#L354-L437)
- [app/events/services.py:2717-2728](file://app/events/services.py#L2717-L2728)
- [app/events/models.py:586-607](file://app/events/models.py#L586-L607)

### Practical Examples

#### Example 1: Query Event Availability

Call the event availability endpoint that invokes `EventService.get_registration_availability`. Inspect:

- `state`
- `message`
- `remaining_capacity`
- `is_sold_out`
- `ticket_types[].remaining`
- `ticket_types[].is_sold_out`
- `ticket_types[].is_available_now`

If `state` is `open`, proceed to reservation. Otherwise, show the provided message.

#### Example 2: Handle High-Demand Redirect

If the sale guard returns `waitlist_only`, do not retry reservation. Instead:

1. Show the high-demand message.
2. Enroll the user in the waitlist.
3. Poll or listen for waitlist conversion notifications.
4. Retry reservation only after conversion.

#### Example 3: Handle Sold-Out Response

If inventory returns `ReservationInventoryError`, treat it as a business rejection:

1. Do not retry blindly.
2. Update UI to show sold-out or insufficient seats.
3. Offer waitlist enrollment.
4. Log the ticket type and requested quantity for diagnostics.

#### Example 4: Handle Concurrent Registration Attempts

Under concurrency:

1. Use idempotency keys where supported.
2. Let the database enforce uniqueness.
3. Treat `ReservationInventoryError` as final.
4. Avoid client-side optimistic assumptions about `remaining_capacity`.
5. Respect the sale guard response instead of hammering the reservation endpoint.

## Dependency Analysis

```mermaid
graph LR
Routes["routes.py"] --> SaleGuard["sale_guard.py"]
Routes --> Services["services.py"]
Services --> Models["models.py"]
Services --> Inventory["inventory.py"]
Services --> Cache["Redis availability cache"]
Inventory --> Models
Tasks["tasks.py"] --> Models
Tasks --> Inventory
OrganizerRoutes["routes_organizer.py"] --> Models
```

**Diagram sources**
- [app/events/routes.py:3000-3199](file://app/events/routes.py#L3000-L3199)
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)
- [app/events/services.py:288-447](file://app/events/services.py#L288-L447)
- [app/events/models.py:556-644](file://app/events/models.py#L556-L644)
- [app/events/models.py:853-889](file://app/events/models.py#L853-L889)
- [app/events/inventory.py:190-400](file://app/events/inventory.py#L190-L400)
- [app/events/tasks.py:380-579](file://app/events/tasks.py#L380-L579)
- [app/events/routes_organizer.py:78-108](file://app/events/routes_organizer.py#L78-L108)

Coupling summary:

- Routes depend on services and the sale guard.
- Services depend on models, Redis, and inventory.
- Inventory depends on models and PostgreSQL row-level atomicity.
- Background tasks depend on models and inventory.
- Organizer routes depend on models for waitlist counts.

Potential circular-import risks are mitigated by lazy model imports inside services.

## Performance Considerations

### Caching Strategy

- Availability snapshots are cached in Redis with a configurable TTL.
- Singleflight collapses cache stampedes at sale-open time into one database read per key.
- Mutations bypass the cache and recompute availability immediately before capacity decisions.
- Successful registrations and cancellations invalidate the cache.
- If Redis is unavailable, presentation falls back to a direct database snapshot.

Recommendations:

- Keep `EVENT_AVAILABILITY_CACHE_TTL` short enough to track time boundaries accurately.
- Always pass `use_cache=False` for mutation paths.
- Never treat cached `remaining_capacity` as authorization.

### Database Locking and Atomicity

- Tier-level inventory changes use a conditional `UPDATE` rather than a read-then-write pattern.
- Event-level capacity checks use `with_for_update()` when `max_capacity` is configured.
- Deadlock and serialization failures are retried through `retry_on_deadlock`.
- Expired ticket holds are released in batches using `with_for_update(skip_locked=True)`.

Recommendations:

- Monitor PostgreSQL serialization failures and deadlock rates.
- Keep reservation transactions small and focused.
- Avoid long-running work between inventory decrement and payment confirmation.

### Concurrency Controls

- Idempotency checking uses Redis with database uniqueness as a fallback.
- Unique constraints prevent duplicate registrations per event-email and event-user.
- Sale guard reduces load by rejecting or redirecting non-essential traffic during incidents.

Recommendations:

- Include idempotency keys for client retries.
- Surface clear error codes for sold-out, insufficient seats, and sale-unavailable cases.
- Rate-limit public availability queries separately from mutation endpoints.

## Troubleshooting Guide

### Symptom: Clients See Sold Out Even Though Seats Appear Available

Likely causes:

- Event-level `max_capacity` reached.
- Ticket window closed or inactive.
- Availability cache not invalidated.
- Stale `available_seats` value.

Actions:

1. Check `state`, `reason`, and `message` from the availability snapshot.
2. Verify `ticket_types[].is_available_now`.
3. Call `_sync_available_seats` if `available_seats` is missing.
4. Invalidate the availability cache after registration or cancellation.

**Section sources**
- [app/events/services.py:354-437](file://app/events/services.py#L354-L437)
- [app/events/models.py:586-607](file://app/events/models.py#L586-L607)

### Symptom: Double Reservation Under Concurrency

Likely causes:

- Legacy read-modify-write path used instead of inventory primitives.
- Missing idempotency key.
- Client retry without server-side deduplication.

Actions:

1. Ensure all capacity mutations go through `inventory.py`.
2. Add idempotency keys for registration requests.
3. Treat `ReservationInventoryError` as final.
4. Review database uniqueness constraints.

**Section sources**
- [app/events/inventory.py:190-273](file://app/events/inventory.py#L190-L273)
- [app/events/services.py:73-100](file://app/events/services.py#L73-L100)

### Symptom: Waitlist Entries Are Not Converted

Likely causes:

- No pending entries for the ticket type.
- Registration failed for the user.
- Task did not run or retried out.
- Entry already converted or cancelled.

Actions:

1. Query pending waitlist entries ordered by position.
2. Confirm the background task ran for the event and ticket type.
3. Check conversion logs and `conversion_attempts`.
4. Re-run conversion after capacity release.

**Section sources**
- [app/events/tasks.py:380-473](file://app/events/tasks.py#L380-L473)
- [app/events/models.py:853-889](file://app/events/models.py#L853-L889)

### Symptom: Reservation Returns High Demand or Temporarily Unavailable

Likely causes:

- Global or per-event sale mode is `waitlist_only`, `paused`, or `closed`.
- Redis sale mode is inconsistent with configuration.

Actions:

1. Read global and per-event sale mode.
2. Clear or update the Redis key.
3. Return the provided message to the client.
4. Direct clients to the waitlist when mode is `waitlist_only`.

**Section sources**
- [app/events/sale_guard.py:56-79](file://app/events/sale_guard.py#L56-L79)
- [app/events/sale_guard.py:82-132](file://app/events/sale_guard.py#L82-L132)

## Conclusion

The capacity management system separates presentation from enforcement. Public availability is fast and cached, while reservations are protected by atomic inventory operations, event-level locking, idempotency, and a Redis-backed sale guard. Waitlist enrollment and background conversion provide a controlled overflow path when demand exceeds supply. For peak registration periods, rely on database atomicity, short cache TTLs, singleflight availability computation, and clear client handling of high-demand and sold-out responses.