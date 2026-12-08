# Availability & Scheduling System

<cite>
**Referenced Files in This Document**
- [availability.py](file://app/accommodation/models/availability.py)
- [availability_service.py](file://app/accommodation/services/availability_service.py)
- [predictive_availability_service.py](file://app/accommodation/services/predictive_availability_service.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [routes.py](file://app/accommodation/routes.py)
- [test_accommodation_date_range_rules.py](file://tests/test_accommodation_date_range_rules.py)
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
This document explains the Availability & Scheduling System for accommodation, focusing on how room availability is calculated and managed across date ranges, blocked dates, seasonal rules, and predictive forecasting. It covers:
- The Availability data model (blocked dates, recurring rules, holds)
- Availability calculation algorithms (overlapping booking detection, minimum stay enforcement, advance booking restrictions)
- PredictiveAvailabilityService for demand forecasting and dynamic pricing suggestions
- Bulk updates, calendar blocking, and maintenance scheduling
- Integration with external booking channels and rate synchronization
- Availability query API for real-time checking
- Caching strategies and conflict resolution when multiple sources update availability concurrently

## Project Structure
The availability subsystem lives primarily under app/accommodation with models, services, routes, and tests:
- Models define blocked dates, availability rules, and short-lived inventory holds
- Services implement availability checks, cascading alternatives, bulk blocking/unblocking, and predictive features
- Routes expose endpoints used by hosts, guests, and integrations
- Tests validate critical invariants such as range validation and cascade behavior

```mermaid
graph TB
subgraph "Models"
A["BlockedDate"]
B["AvailabilityRule"]
C["RoomHold"]
end
subgraph "Services"
D["AvailabilityService"]
E["PredictiveAvailabilityService"]
F["HostService"]
G["BookingService"]
end
subgraph "API"
H["Accommodation Routes"]
end
A --> D
B --> D
C --> D
D --> F
D --> G
E --> D
H --> D
H --> E
```

**Diagram sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

**Section sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

## Core Components
- Availability data model
  - BlockedDate: per-property, per-date blocks with reasons and optional booking linkage
  - AvailabilityRule: recurring day-of-week or date-range rules that override availability
  - RoomHold: short-lived pre-booking hold with expiration and conversion to bookings
- AvailabilityService
  - Single-day and range availability checks
  - Room-type availability and capacity matching
  - Tiered fallbacks (exact match → same property alternatives → nearby properties)
  - Bulk block/unblock, temporary holds, and expired hold cleanup
- PredictiveAvailabilityService
  - ML-style availability prediction using historical, market, competitor, event, and seasonality signals
  - Waitlist management with flexible date matching and priority scoring
  - Price impact estimation and recommendation generation
- HostService
  - Calendar snapshot construction combining room types, inventory blocks, and bookings
- BookingService
  - Flow determination, idempotency, state machine integration, and deadline handling

**Section sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)

## Architecture Overview
The system composes models and services to compute availability, enforce constraints, and provide predictive insights.

```mermaid
classDiagram
class BlockedDate {
+property_id
+blocked_date
+reason
+note
+created_by
+is_active()
}
class AvailabilityRule {
+property_id
+day_of_week
+start_date
+end_date
+is_available
+reason
+applies_to_date(check_date) bool
}
class RoomHold {
+property_id
+room_type_id
+check_in
+check_out
+units
+hold_minutes
+expires_at
+status
+mark_released(reason)
+mark_expired()
+mark_converted(booking_id)
}
class AvailabilityService {
+is_date_available(property_id, check_date, exclude_booking_id) bool
+is_range_available(property_id, check_in, check_out, exclude_booking_id) (bool, list, str)
+get_room_type_availability(...)
+get_availability_cascade(...)
+block_dates(...)
+create_hold(...)
+release_hold(...)
+unblock_dates(...)
+expire_room_holds(now) int
}
class PredictiveAvailabilityService {
+predict_availability(...)
+join_waitlist(...)
+process_waitlist_opportunities(...)
}
class HostService {
+get_property_calendar_snapshot(...)
}
class BookingService {
+_determine_booking_flow_type(...)
}
BlockedDate --> AvailabilityService : "used by"
AvailabilityRule --> AvailabilityService : "used by"
RoomHold --> AvailabilityService : "managed by"
AvailabilityService --> HostService : "delegates unit checks"
PredictiveAvailabilityService --> AvailabilityService : "consumes availability"
BookingService --> AvailabilityService : "uses holds and blocks"
```

**Diagram sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)

## Detailed Component Analysis

### Availability Model
- BlockedDate
  - Enforces unique constraint per property+date and indexes for fast queries
  - Reason enum includes booked, temporary_hold, owner_blocked, maintenance, seasonal
  - Active logic uses property-local timezone-aware “today”
- AvailabilityRule
  - Supports either day-of-week or a date range; mutually exclusive semantics enforced at usage
  - Provides applies_to_date for precise rule matching
- RoomHold
  - Tracks short-lived holds with status transitions (active → released/expired/converted)
  - Expiration flags and helper methods for lifecycle management

```mermaid
erDiagram
BLOCKED_DATES {
bigint property_id PK
date blocked_date
string reason
text note
bigint created_by
}
AVAILABILITY_RULES {
bigint property_id PK
integer day_of_week
date start_date
date end_date
boolean is_available
text reason
}
ROOM_HOLDS {
bigint property_id PK
bigint room_type_id
date check_in
date check_out
integer units
integer hold_minutes
datetime expires_at
string status
}
PROPERTY ||--o{ BLOCKED_DATES : "has"
PROPERTY ||--o{ AVAILABILITY_RULES : "has"
PROPERTY ||--o{ ROOM_HOLDS : "has"
```

**Diagram sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)

**Section sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)

### Availability Calculation Algorithms
- Single-day availability
  - Checks manual blocks first, then room type availability if present, otherwise falls back to confirmed bookings covering the date, and finally evaluates availability rules
- Range availability
  - Validates check-out > check-in; iterates days to collect blocked dates and returns the first unavailable reason
- Room-type availability and capacity
  - Computes available units per room type over the range, matches guest count and requested rooms, and reports partial availability where applicable
- Cascaded search
  - Tier 0 exact match, Tier 1 same-property alternatives, Tier 2 nearby properties ranked by distance and availability

```mermaid
flowchart TD
Start(["Check availability"]) --> ValidateRange["Validate check-in < check-out"]
ValidateRange --> |Invalid| ReturnError["Return error: invalid range"]
ValidateRange --> |Valid| CheckManualBlocks["Check manual blocks per day"]
CheckManualBlocks --> HasRoomTypes{"Room types exist?"}
HasRoomTypes --> |Yes| CheckUnits["Check available units per day"]
HasRoomTypes --> |No| CheckBookings["Check confirmed bookings covering date"]
CheckUnits --> Rules["Evaluate availability rules"]
CheckBookings --> Rules
Rules --> Result["Return availability result"]
```

**Diagram sources**
- [availability_service.py:25-138](file://app/accommodation/services/availability_service.py#L25-L138)
- [availability_service.py:140-280](file://app/accommodation/services/availability_service.py#L140-L280)

**Section sources**
- [availability_service.py:25-138](file://app/accommodation/services/availability_service.py#L25-L138)
- [availability_service.py:140-280](file://app/accommodation/services/availability_service.py#L140-L280)
- [test_accommodation_date_range_rules.py:8-31](file://tests/test_accommodation_date_range_rules.py#L8-L31)

### Minimum Stay Requirements and Advance Booking Restrictions
- Minimum stay enforcement
  - Range validation ensures non-empty stays; additional business rules can be applied around minimum nights before computing availability
- Advance booking restrictions
  - Service-level guards reject invalid ranges early; advanced policies can restrict booking windows via rules and holds

```mermaid
flowchart TD
Input(["check_in, check_out"]) --> Compare["compare check_out vs check_in"]
Compare --> |check_out <= check_in| Reject["Reject with error"]
Compare --> |valid| Compute["Compute availability per day"]
Compute --> ApplyRules["Apply min-stay and advance booking policies"]
ApplyRules --> Output(["Result: available/blocked + reasons"])
```

**Diagram sources**
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)

**Section sources**
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)

### PredictiveAvailabilityService
- Demand forecasting
  - Aggregates historical availability, booking velocity, cancellation rates, last-minute patterns, market demand, competitor pressure, events, and seasonality
  - Produces a prediction category (high/moderate/low/unlikely/sold out) with confidence and factors
- Alternative dates and price impact
  - Suggests nearby dates with better availability and estimates price impact based on scarcity
- Waitlist management
  - Joins waitlists with priority scoring, flexible date matching, and notifications when opportunities arise

```mermaid
sequenceDiagram
participant Client as "Client"
participant PAS as "PredictiveAvailabilityService"
participant AS as "AvailabilityService"
participant DB as "Data Sources"
Client->>PAS : predict_availability(property_id, check_in, check_out, num_guests)
PAS->>DB : gather historical data
PAS->>DB : analyze booking patterns
PAS->>DB : analyze market demand
PAS->>DB : analyze competitor availability
PAS->>DB : analyze event impact
PAS->>DB : analyze seasonality
PAS->>AS : quick availability checks for alternatives
PAS-->>Client : forecast(prediction, confidence, factors, alternatives, price_impact, recommendation)
```

**Diagram sources**
- [predictive_availability_service.py:62-110](file://app/accommodation/services/predictive_availability_service.py#L62-L110)
- [predictive_availability_service.py:352-416](file://app/accommodation/services/predictive_availability_service.py#L352-L416)
- [predictive_availability_service.py:418-479](file://app/accommodation/services/predictive_availability_service.py#L418-L479)

**Section sources**
- [predictive_availability_service.py:62-110](file://app/accommodation/services/predictive_availability_service.py#L62-L110)
- [predictive_availability_service.py:352-416](file://app/accommodation/services/predictive_availability_service.py#L352-L416)
- [predictive_availability_service.py:418-479](file://app/accommodation/services/predictive_availability_service.py#L418-L479)

### Bulk Availability Updates, Calendar Blocking, and Maintenance Scheduling
- Bulk blocking
  - block_dates creates per-day entries for a range, skipping duplicates
- Unblocking
  - unblock_dates removes blocks within a range, optionally filtered by booking or reason
- Temporary holds
  - create_hold supports single-unit (BlockedDate) and multi-unit (InventoryBlock) paths, tracks RoomHold with expiration
- Expired hold cleanup
  - release_expired_holds and expire_room_holds clear stale holds and associated blocks

```mermaid
flowchart TD
Start(["Bulk operation"]) --> ChooseOp{"Operation"}
ChooseOp --> |Block| BlockRange["Iterate dates and insert BlockedDate"]
ChooseOp --> |Unblock| UnblockRange["Delete BlockedDate rows in range"]
ChooseOp --> |Create Hold| CreateHold["Determine single/multi-unit path<br/>Insert InventoryBlock or BlockedDate<br/>Create RoomHold"]
ChooseOp --> |Release Hold| ReleaseHold["Delete temporary blocks<br/>Mark RoomHold released"]
ChooseOp --> |Expire Holds| ExpireHolds["Find active holds past expiry<br/>Mark expired and release blocks"]
BlockRange --> Commit["Commit transaction"]
UnblockRange --> Commit
CreateHold --> Commit
ReleaseHold --> Commit
ExpireHolds --> Commit
```

**Diagram sources**
- [availability_service.py:360-411](file://app/accommodation/services/availability_service.py#L360-L411)
- [availability_service.py:413-523](file://app/accommodation/services/availability_service.py#L413-L523)
- [availability_service.py:524-648](file://app/accommodation/services/availability_service.py#L524-L648)
- [availability_service.py:650-720](file://app/accommodation/services/availability_service.py#L650-L720)

**Section sources**
- [availability_service.py:360-411](file://app/accommodation/services/availability_service.py#L360-L411)
- [availability_service.py:413-523](file://app/accommodation/services/availability_service.py#L413-L523)
- [availability_service.py:524-648](file://app/accommodation/services/availability_service.py#L524-L648)
- [availability_service.py:650-720](file://app/accommodation/services/availability_service.py#L650-L720)

### Integration with External Booking Channels and Rate Synchronization
- Channel performance metrics
  - HostService aggregates bookings and revenue by channel using context_type as a proxy
- Rate synchronization
  - AvailabilityService computes per-room-type availability which feeds into rate displays and channel sync processes
- Real-time updates
  - Accommodation routes integrate with services to serve up-to-date availability and pricing information

```mermaid
sequenceDiagram
participant Channel as "External Channel"
participant Routes as "Accommodation Routes"
participant AS as "AvailabilityService"
participant HS as "HostService"
Channel->>Routes : GET /api/availability?property_id&dates
Routes->>AS : get_room_type_availability(...)
AS->>HS : available_units(room_type_id, dates)
HS-->>AS : units available
AS-->>Routes : availability summary
Routes-->>Channel : JSON response
```

**Diagram sources**
- [availability_service.py:140-196](file://app/accommodation/services/availability_service.py#L140-L196)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

**Section sources**
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [availability_service.py:140-196](file://app/accommodation/services/availability_service.py#L140-L196)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

### Availability Query API for Real-Time Checking
- Endpoints exposed through accommodation routes call AvailabilityService to return:
  - Per-day availability
  - Range availability with blocked dates and reasons
  - Room-type availability with capacity and partial availability details
  - Cascaded results including nearby alternatives

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Accommodation Routes"
participant AS as "AvailabilityService"
Client->>Routes : GET /api/availability?property_id&check_in&check_out
Routes->>AS : is_range_available(...)
AS-->>Routes : (available, blocked_dates, reason)
Routes-->>Client : JSON payload
```

**Diagram sources**
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

**Section sources**
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

### Caching Strategies for Performance Optimization
- Redis-backed caching configuration keys include enabling caching and setting TTL for query caches
- Singleflight pattern prevents thundering herds by locking cache computation and re-checking after lock acquisition
- Event availability cache degrades gracefully to database snapshots when Redis is unavailable

```mermaid
flowchart TD
Request(["Cache request"]) --> TryRedis["Try read from Redis"]
TryRedis --> Hit{"Cache hit?"}
Hit --> |Yes| ReturnCached["Return cached data"]
Hit --> |No| AcquireLock["Acquire singleflight lock"]
AcquireLock --> Recheck["Re-check cache inside lock"]
Recheck --> |Hit| ReturnCached
Recheck --> |Miss| Compute["Compute data"]
Compute --> WriteCache["Write to Redis with TTL"]
WriteCache --> ReturnComputed["Return computed data"]
```

**Diagram sources**
- [singleflight.py:36-51](file://app/utils/singleflight.py#L36-L51)

**Section sources**
- [singleflight.py:36-51](file://app/utils/singleflight.py#L36-L51)

### Conflict Resolution When Multiple Booking Sources Update Availability Simultaneously
- Idempotency and replay protection
  - Transport booking service enforces idempotency keys and replays existing bookings safely
  - Structural integrity errors are handled to avoid false service outages
- Concurrency safeguards
  - Booking creation uses atomic transactions and rollback on failure
  - Event coordination uses row-level locks to resolve conflicts during assignment

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Routes as "Booking Routes"
participant BS as "BookingService"
participant DB as "Database"
Guest->>Routes : POST /book (idempotency_key)
Routes->>BS : create_booking(user_id, payload)
BS->>DB : Insert with unique key
DB-->>BS : Success or IntegrityError
alt Success
BS-->>Routes : Booking created
else IntegrityError
BS-->>Routes : Replay existing booking (idempotent)
end
Routes-->>Guest : Response
```

**Diagram sources**
- [booking_service.py:358-386](file://app/accommodation/services/booking_service.py#L358-L386)
- [booking_service.py:921-947](file://app/accommodation/services/booking_service.py#L921-L947)

**Section sources**
- [booking_service.py:358-386](file://app/accommodation/services/booking_service.py#L358-L386)
- [booking_service.py:921-947](file://app/accommodation/services/booking_service.py#L921-L947)

## Dependency Analysis
- Models depend on base model and extensions for ORM integration
- AvailabilityService depends on:
  - BlockedDate and AvailabilityRule for manual and recurring controls
  - RoomType and InventoryBlock for multi-unit properties
  - HostService for unit availability calculations
  - BookingService for holds and deadlines
- PredictiveAvailabilityService consumes availability and integrates with market/event data sources
- Routes orchestrate requests and delegate to services

```mermaid
graph LR
Models["Models (BlockedDate, AvailabilityRule, RoomHold)"] --> ASvc["AvailabilityService"]
HSvc["HostService"] --> ASvc
BSvc["BookingService"] --> ASvc
PASvc["PredictiveAvailabilityService"] --> ASvc
Routes["Accommodation Routes"] --> ASvc
Routes --> PASvc
```

**Diagram sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

**Section sources**
- [availability.py:38-214](file://app/accommodation/models/availability.py#L38-L214)
- [availability_service.py:20-800](file://app/accommodation/services/availability_service.py#L20-L800)
- [predictive_availability_service.py:51-641](file://app/accommodation/services/predictive_availability_service.py#L51-L641)
- [host_service.py:1078-1109](file://app/accommodation/services/host_service.py#L1078-L1109)
- [booking_service.py:150-200](file://app/accommodation/services/booking_service.py#L150-L200)
- [routes.py:1-300](file://app/accommodation/routes.py#L1-L300)

## Performance Considerations
- Use per-day granularity for availability checks to keep queries targeted
- Prefer room-type availability for multi-unit properties to reduce full-property scans
- Cache frequent availability queries with appropriate TTLs and use singleflight to prevent duplicate computations
- Batch bulk operations (block/unblock) and page through expired holds to avoid long-running transactions

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Invalid date ranges
  - Ensure check-out is strictly after check-in; tests assert rejection with a clear error message
- Partial availability
  - Inspect blocked_dates returned by room-type availability to identify specific days causing partial status
- Stale holds
  - Run release_expired_holds or expire_room_holds to clean up expired temporary holds and restore availability
- Conflicting blocks
  - Verify reason values and ensure temporary holds are not conflicting with permanent blocks; unblock by reason or booking filter

**Section sources**
- [test_accommodation_date_range_rules.py:8-31](file://tests/test_accommodation_date_range_rules.py#L8-L31)
- [availability_service.py:140-196](file://app/accommodation/services/availability_service.py#L140-L196)
- [availability_service.py:524-648](file://app/accommodation/services/availability_service.py#L524-L648)
- [availability_service.py:650-720](file://app/accommodation/services/availability_service.py#L650-L720)

## Conclusion
The Availability & Scheduling System combines robust data models, precise availability algorithms, and predictive forecasting to deliver accurate, real-time room availability. It supports bulk operations, temporary holds, and graceful degradation for caching. With idempotency and concurrency safeguards, it remains reliable under concurrent updates from multiple booking sources. For optimal performance, leverage room-type availability, cache aggressively with singleflight, and schedule periodic cleanup of expired holds.