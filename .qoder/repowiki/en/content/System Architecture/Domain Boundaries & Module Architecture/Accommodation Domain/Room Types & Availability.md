# Room Types & Availability

<cite>
**Referenced Files in This Document**
- [room.py](file://app/accommodation/models/room.py)
- [availability.py](file://app/accommodation/models/availability.py)
- [availability_service.py](file://app/accommodation/services/availability_service.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [pricing_service.py](file://app/accommodation/services/pricing_service.py)
- [dynamic_pricing_service.py](file://app/accommodation/services/dynamic_pricing_service.py)
- [backfill_room_types.py](file://scripts/backfill_room_types.py)
- [test_accommodation_capacity_rules.py](file://tests/test_accommodation_capacity_rules.py)
- [test_fix_accommodation_unit_availability.py](file://tests/test_fix_accommodation_unit_availability.py)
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
10. [Appendices](#appendices)

## Introduction
This document explains how room types and availability are modeled, priced, and managed for accommodation inventory. It covers:
- Room type definitions with capacity, pricing, and unit counts
- Blocked dates, seasonal rules, and temporary holds
- Availability checks across property-wide and room-type scopes
- Rate calculations, fees, discounts, and refund logic
- Integration points that prevent overbooking and support real-time changes
- Seasonal pricing rules, minimum stay requirements, and advance booking restrictions
- Examples of availability queries, rate calculations, and bulk operations

## Project Structure
The relevant code is organized under the accommodation module:
- Models define room types, physical rooms, inventory blocks, blocked dates, and availability rules
- Services implement availability checks, blocking/unblocking, holds, and pricing
- Host service computes available units by subtracting confirmed bookings and inventory blocks from total units
- Scripts backfill default room types for existing properties
- Tests validate capacity rules and availability formulas

```mermaid
graph TB
subgraph "Models"
RT["RoomType"]
IB["InventoryBlock"]
BD["BlockedDate"]
AR["AvailabilityRule"]
RH["RoomHold"]
end
subgraph "Services"
AVS["AvailabilityService"]
HS["HostService"]
PS["PricingService"]
DPS["DynamicPricingService"]
end
RT --> IB
RT --> |"used by"| HS
BD --> |"checked by"| AVS
AR --> |"applied by"| AVS
RH --> |"tracks holds"| AVS
AVS --> HS
PS --> RT
DPS --> RT
```

**Diagram sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)
- [availability_service.py:20-103](file://app/accommodation/services/availability_service.py#L20-L103)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:17-163](file://app/accommodation/services/pricing_service.py#L17-L163)
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)

**Section sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability_service.py:20-103](file://app/accommodation/services/availability_service.py#L20-L103)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:17-163](file://app/accommodation/services/pricing_service.py#L17-L163)
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)

## Core Components
- RoomType: Sellable SKU with capacity (max_guests, bedrooms, beds, bathrooms), pricing (base_price_per_night, cleaning_fee, service_fee_pct), currency, and total_units. Provides booked_units and available_units helpers.
- InventoryBlock: Sparse per-room-type blocks for non-default availability (maintenance, owner block, seasonal close, temporary hold).
- BlockedDate: Per-property blocked dates with reasons (booked, temporary_hold, owner_blocked, maintenance, seasonal).
- AvailabilityRule: Recurring rules by day-of-week or date range to enable/disable availability.
- RoomHold: Short-lived pre-booking hold with expiration tracking and conversion to a booking.
- AvailabilityService: Property and room-type availability checks, blocking/unblocking, holds, and cascaded alternatives.
- HostService.available_units: Real availability formula for room types using total_units minus confirmed bookings minus inventory blocks.
- PricingService: Total calculation, modification price, and refund logic based on policies.
- DynamicPricingService: Advanced pricing recommendations using market signals and strategies.

**Section sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)
- [availability_service.py:20-103](file://app/accommodation/services/availability_service.py#L20-L103)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:17-163](file://app/accommodation/services/pricing_service.py#L17-L163)
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)

## Architecture Overview
The system separates concerns between models (data and constraints), services (business logic), and host-level computations (inventory math). Availability checks combine multiple layers:
- Property-wide checks: BlockedDate + AvailabilityRule
- Room-type checks: HostService.available_units using AccommodationBooking and InventoryBlock
- Holds: Temporary reservations via RoomHold and either BlockedDate or InventoryBlock depending on multi-unit context
- Pricing: Base rates, fees, taxes, discounts, and refunds computed by PricingService; optional dynamic pricing via DynamicPricingService

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "AvailabilityService"
participant DB as "Database"
participant Host as "HostService"
participant Price as "PricingService"
Client->>API : Check availability (property_id, check_in, check_out, guests, rooms)
API->>DB : Query BlockedDate and AvailabilityRule
alt Room-type scope
API->>Host : available_units(room_type_id, check_in, check_out)
Host->>DB : Sum AccommodationBooking.rooms_requested
Host->>DB : Sum InventoryBlock.units_blocked
Host-->>API : Available units
else Property-wide scope
API-->>Client : is_range_available result
end
Client->>Price : calculate_total(property, dates, room_type_id, discounts)
Price-->>Client : breakdown (subtotal, fees, taxes, total)
```

**Diagram sources**
- [availability_service.py:26-103](file://app/accommodation/services/availability_service.py#L26-L103)
- [availability_service.py:141-196](file://app/accommodation/services/availability_service.py#L141-L196)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)

## Detailed Component Analysis

### Room Type Model and Inheritance from Properties
RoomType defines the sellable SKU with:
- Identity: name, description, short_code
- Capacity: max_guests, bedrooms, beds, bathrooms
- Pricing: base_price_per_night, currency, cleaning_fee, service_fee_pct
- Inventory: total_units
- Status: is_active
- Relationships: rooms, inventory_blocks

Inheritance/backfill:
- A script creates a default RoomType per Property when missing, copying capacity and pricing fields from the property.

```mermaid
classDiagram
class RoomType {
+BigInteger property_id
+String name
+Text description
+Integer max_guests
+Integer bedrooms
+Integer beds
+Float bathrooms
+String short_code
+Numeric base_price_per_night
+String currency
+Numeric cleaning_fee
+Numeric service_fee_pct
+Integer total_units
+Boolean is_active
+booked_units() int
+available_units() int
}
class InventoryBlock {
+BigInteger room_type_id
+BigInteger booking_id
+Date date_range_start
+Date date_range_end
+Integer units_blocked
+String reason
+BigInteger created_by
}
RoomType "1" o-- "*" InventoryBlock : "has"
```

**Diagram sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)

**Section sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [backfill_room_types.py:16-45](file://scripts/backfill_room_types.py#L16-L45)

### Availability Model: Blocked Dates, Rules, and Holds
- BlockedDate: One row per blocked date per property, with reasons including temporary_hold, owner_blocked, maintenance, seasonal, and booked.
- AvailabilityRule: Recurring rules by day_of_week or date range to toggle availability.
- RoomHold: Tracks short-lived holds with expires_at, status transitions, and conversion to bookings.

```mermaid
classDiagram
class BlockedDate {
+BigInteger property_id
+BigInteger booking_id
+Date blocked_date
+String reason
+Text note
+BigInteger created_by
+is_active() bool
}
class AvailabilityRule {
+BigInteger property_id
+Integer day_of_week
+Date start_date
+Date end_date
+Boolean is_available
+Text reason
+is_active_today() bool
+applies_to_date(date) bool
}
class RoomHold {
+BigInteger property_id
+BigInteger room_type_id
+BigInteger booking_id
+BigInteger guest_user_id
+Date check_in
+Date check_out
+Integer units
+Integer hold_minutes
+DateTime expires_at
+String status
+String hold_type
+Integer approval_sla_hours
+is_expired_flag() bool
+mark_released(reason)
+mark_expired()
+mark_converted(booking_id)
}
BlockedDate --> "belongs to" Property
AvailabilityRule --> "belongs to" Property
RoomHold --> "links to" Property
RoomHold --> "optional link to" RoomType
```

**Diagram sources**
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)

**Section sources**
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)

### AvailabilityService: Checks, Blocking, Unblocking, and Holds
Key capabilities:
- is_date_available: Checks BlockedDate, then room-type availability if present, then AvailabilityRule.
- is_range_available: Iterates days and aggregates blocked dates.
- get_room_type_availability: Computes per-room-type availability, capacity matching, partial availability, and blocked dates.
- get_availability_cascade: Tiered fallback (exact match → same property alternatives → nearby properties).
- block_dates / unblock_dates: Bulk create/delete BlockedDate rows.
- create_hold / release_hold / expire_room_holds: Manage temporary holds and their expiration.
- get_available_units / is_room_type_available / block_room_type_units / release_room_type_blocks: Room-type scoped inventory operations.

```mermaid
flowchart TD
Start(["Check availability"]) --> Scope{"Room-type scoped?"}
Scope --> |Yes| Units["HostService.available_units"]
Scope --> |No| Range["is_range_available"]
Units --> Enough{"Units >= requested?"}
Enough --> |Yes| ReturnAvail["Return available"]
Enough --> |No| ReturnLimited["Return limited/sold out"]
Range --> Blocked["Collect blocked dates"]
Blocked --> AnyBlocked{"Any blocked?"}
AnyBlocked --> |Yes| ReturnUnavailable["Return unavailable + blocked_dates"]
AnyBlocked --> |No| ReturnAvailable["Return available"]
```

**Diagram sources**
- [availability_service.py:26-103](file://app/accommodation/services/availability_service.py#L26-L103)
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)
- [availability_service.py:141-196](file://app/accommodation/services/availability_service.py#L141-L196)
- [availability_service.py:361-411](file://app/accommodation/services/availability_service.py#L361-L411)
- [availability_service.py:413-522](file://app/accommodation/services/availability_service.py#L413-L522)
- [availability_service.py:651-686](file://app/accommodation/services/availability_service.py#L651-L686)
- [availability_service.py:743-762](file://app/accommodation/services/availability_service.py#L743-L762)
- [availability_service.py:782-854](file://app/accommodation/services/availability_service.py#L782-L854)

**Section sources**
- [availability_service.py:26-103](file://app/accommodation/services/availability_service.py#L26-L103)
- [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)
- [availability_service.py:141-196](file://app/accommodation/services/availability_service.py#L141-L196)
- [availability_service.py:361-411](file://app/accommodation/services/availability_service.py#L361-L411)
- [availability_service.py:413-522](file://app/accommodation/services/availability_service.py#L413-L522)
- [availability_service.py:651-686](file://app/accommodation/services/availability_service.py#L651-L686)
- [availability_service.py:743-762](file://app/accommodation/services/availability_service.py#L743-L762)
- [availability_service.py:782-854](file://app/accommodation/services/availability_service.py#L782-L854)

### HostService.available_units: Real-Time Inventory Math
- Formula: total_units - confirmed_bookings - blocked_units
- Confirmed bookings sum uses rooms_requested where available; legacy rows without rooms_requested count as one room.
- InventoryBlocks exclude reason='booked' to avoid double counting with AccommodationBooking.

```mermaid
flowchart TD
A["Start"] --> B["Load RoomType.total_units"]
B --> C["Sum AccommodationBooking.rooms_requested overlapping dates"]
C --> D["Sum InventoryBlock.units_blocked overlapping dates (exclude 'booked')"]
D --> E["available = max(0, total_units - booked - blocked)"]
E --> F["Return available"]
```

**Diagram sources**
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)

**Section sources**
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)

### PricingService: Rates, Fees, Discounts, and Refunds
- calculate_total: Computes subtotal (nightly_rate × nights × rooms), cleaning fee, service fee percentage, taxes, discounts (promo, loyalty, wallet credit), and final total.
- calculate_modification_price: Recalculates totals after date changes while preserving captured rate structure.
- calculate_refund: Applies flexible/moderate/strict/super-strict cancellation policies.

```mermaid
flowchart TD
S(["calculate_total"]) --> N["nights = check_out - check_in"]
N --> R["rooms = max(1, num_rooms)"]
R --> P{"room_type_id provided?"}
P --> |Yes| RT["Use RoomType.base_price_per_night, cleaning_fee, service_fee_pct"]
P --> |No| PR["Use Property.base_price_per_night, cleaning_fee, service_fee_pct"]
RT --> SUB["subtotal = nightly_rate * nights * rooms"]
PR --> SUB
SUB --> SF["service_fee = subtotal * (service_fee_pct / 100)"]
SF --> TAX["taxes = (subtotal + cleaning_fee + service_fee) * tax_rate_pct / 100"]
TAX --> DISC["discounts = promo + loyalty + wallet_credit"]
DISC --> GT["gross_total = subtotal + cleaning_fee + service_fee + taxes"]
GT --> TOT["total = gross_total - min(discounts, gross_total)"]
TOT --> OUT(["Return breakdown"])
```

**Diagram sources**
- [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)

**Section sources**
- [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)
- [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)
- [pricing_service.py:165-239](file://app/accommodation/services/pricing_service.py#L165-L239)

### DynamicPricingService: Strategy-Based Recommendations
- Strategies: aggressive, balanced, occupancy, competitive
- Inputs: demand score, competitor pricing, event impact, seasonality, weather
- Outputs: optimal price, confidence, reasoning, expected occupancy, revenue projection

```mermaid
flowchart TD
I(["Inputs"]) --> M["Gather market signals"]
M --> H["Analyze historical performance"]
H --> D["Predict demand (ML features)"]
D --> C["Competitive position analysis"]
C --> O["Calculate optimal price (strategy-based)"]
O --> R["Generate reasoning"]
R --> X(["Recommendation"])
```

**Diagram sources**
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)
- [dynamic_pricing_service.py:269-312](file://app/accommodation/services/dynamic_pricing_service.py#L269-L312)

**Section sources**
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)
- [dynamic_pricing_service.py:269-312](file://app/accommodation/services/dynamic_pricing_service.py#L269-L312)

### Minimum Stay Requirements and Advance Booking Restrictions
- Properties store min_stay_nights; booking modifications enforce minimum stay constraints.
- Availability checks do not directly enforce advance booking windows; such restrictions should be applied at the booking/service layer before calling availability methods.

**Section sources**
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)

### Special Room Configurations and Physical Rooms
- RoomType represents the sellable SKU; Room represents individual physical rooms with status, maintenance flags, and assignment to bookings.
- Physical room assignment is separate from room-type inventory; sync_room_type_inventory preserves configured sellable capacity.

**Section sources**
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [host_service.py:1712-1716](file://app/accommodation/services/host_service.py#L1712-L1716)

### Examples of Operations

- Availability query (property-wide):
  - Use is_range_available to determine if a date range is free and collect blocked dates.
  - Reference: [availability_service.py:105-138](file://app/accommodation/services/availability_service.py#L105-L138)

- Availability query (room-type scoped):
  - Use get_available_units or is_room_type_available to verify sufficient units for a date range.
  - Reference: [availability_service.py:743-762](file://app/accommodation/services/availability_service.py#L743-L762), [availability_service.py:765-779](file://app/accommodation/services/availability_service.py#L765-L779)

- Rate calculation:
  - Use calculate_total with property or room_type_id, nights, rooms, and optional discounts/taxes.
  - Reference: [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)

- Modification recalculation:
  - Use calculate_modification_price to compute delta, refund, or amount owed after changing dates.
  - Reference: [pricing_service.py:33-87](file://app/accommodation/services/pricing_service.py#L33-L87)

- Refund computation:
  - Use calculate_refund with cancellation policy and cancellation date.
  - Reference: [pricing_service.py:165-239](file://app/accommodation/services/pricing_service.py#L165-L239)

- Block/unblock dates (property-wide):
  - Use block_dates and unblock_dates to manage BlockedDate rows.
  - Reference: [availability_service.py:361-411](file://app/accommodation/services/availability_service.py#L361-L411), [availability_service.py:651-686](file://app/accommodation/services/availability_service.py#L651-L686)

- Temporary holds:
  - Use create_hold to reserve inventory during checkout; release_hold or expire_room_holds to release.
  - Reference: [availability_service.py:413-522](file://app/accommodation/services/availability_service.py#L413-L522), [availability_service.py:570-648](file://app/accommodation/services/availability_service.py#L570-L648), [availability_service.py:690-720](file://app/accommodation/services/availability_service.py#L690-L720)

- Room-type inventory blocking:
  - Use block_room_type_units and release_room_type_blocks for room-type-scoped blocks.
  - Reference: [availability_service.py:782-854](file://app/accommodation/services/availability_service.py#L782-L854)

- Backfill default RoomType for existing properties:
  - Run the backfill script to create a default RoomType per Property.
  - Reference: [backfill_room_types.py:16-45](file://scripts/backfill_room_types.py#L16-L45)

## Dependency Analysis
- AvailabilityService depends on:
  - BlockedDate and AvailabilityRule for property-wide checks
  - HostService.available_units for room-type availability
  - RoomType and InventoryBlock for room-type scoping
  - RoomHold for temporary hold lifecycle
- HostService.available_units depends on:
  - AccommodationBooking (active statuses)
  - InventoryBlock (excluding 'booked' reason)
- PricingService depends on:
  - Property and RoomType for base rates and fees
  - Money utilities for precise decimal arithmetic
- DynamicPricingService is independent but conceptually integrates with market data sources.

```mermaid
graph LR
AVS["AvailabilityService"] --> BD["BlockedDate"]
AVS --> AR["AvailabilityRule"]
AVS --> HS["HostService"]
HS --> RT["RoomType"]
HS --> AB["AccommodationBooking"]
HS --> IB["InventoryBlock"]
AVS --> RH["RoomHold"]
PS["PricingService"] --> RT
PS --> PR["Property"]
DPS["DynamicPricingService"] --> RT
```

**Diagram sources**
- [availability_service.py:26-103](file://app/accommodation/services/availability_service.py#L26-L103)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)

**Section sources**
- [availability_service.py:26-103](file://app/accommodation/services/availability_service.py#L26-L103)
- [host_service.py:1667-1709](file://app/accommodation/services/host_service.py#L1667-L1709)
- [pricing_service.py:90-163](file://app/accommodation/services/pricing_service.py#L90-L163)
- [dynamic_pricing_service.py:35-89](file://app/accommodation/services/dynamic_pricing_service.py#L35-L89)

## Performance Considerations
- Avoid iterating every day for large ranges; prefer range queries and indexes on BlockedDate and InventoryBlock.
- Use get_available_units for room-type checks to leverage aggregated sums rather than per-day loops.
- Batch operations for block/unblock and expired hold cleanup to reduce transaction overhead.
- Cache frequently accessed property settings (min_stay_nights, base prices) where appropriate.
- Ensure indexes exist on foreign keys and date ranges for efficient overlap queries.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Overbooking prevention:
  - Always call get_available_units or is_room_type_available before creating a booking or block.
  - For modifications, pass exclude_booking_id to ignore the current booking’s own blocks.
  - Reference: [availability_service.py:857-898](file://app/accommodation/services/availability_service.py#L857-L898)

- Temporary holds expiring:
  - Use release_expired_holds or expire_room_holds to clean up expired holds and release inventory.
  - Reference: [availability_service.py:570-648](file://app/accommodation/services/availability_service.py#L570-L648), [availability_service.py:690-720](file://app/accommodation/services/availability_service.py#L690-L720)

- Incorrect availability due to legacy bookings:
  - HostService.available_units treats rows without rooms_requested as one room; ensure updates migrate legacy data.
  - Reference: [host_service.py:1678-1692](file://app/accommodation/services/host_service.py#L1678-L1692)

- Capacity rule validation:
  - Tests confirm group sizes are rejected when insufficient rooms are available.
  - Reference: [test_accommodation_capacity_rules.py:22-49](file://tests/test_accommodation_capacity_rules.py#L22-L49)

- Availability formula verification:
  - Tests assert total_units - booked - blocked equals available units.
  - Reference: [test_fix_accommodation_unit_availability.py:99-115](file://tests/test_fix_accommodation_unit_availability.py#L99-L115)

**Section sources**
- [availability_service.py:570-648](file://app/accommodation/services/availability_service.py#L570-L648)
- [availability_service.py:690-720](file://app/accommodation/services/availability_service.py#L690-L720)
- [host_service.py:1678-1692](file://app/accommodation/services/host_service.py#L1678-L1692)
- [test_accommodation_capacity_rules.py:22-49](file://tests/test_accommodation_capacity_rules.py#L22-L49)
- [test_fix_accommodation_unit_availability.py:99-115](file://tests/test_fix_accommodation_unit_availability.py#L99-L115)

## Conclusion
Room types provide structured SKUs with capacity and pricing, while availability combines property-wide blocks, recurring rules, and room-type inventory math. AvailabilityService orchestrates checks, holds, and cascaded alternatives; HostService enforces the core inventory formula; PricingService ensures transparent cost breakdowns and refunds; DynamicPricingService offers advanced strategy-driven recommendations. Together, these components prevent overbooking, support real-time changes, and scale across single-unit and multi-unit properties.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Data Flow Summary
- Input: property_id, check_in, check_out, guests, rooms, room_type_id (optional)
- Processing:
  - Property-wide: BlockedDate + AvailabilityRule
  - Room-type: HostService.available_units (AccommodationBooking + InventoryBlock)
  - Holds: RoomHold lifecycle
- Output: availability status, blocked dates, available units, pricing breakdown

[No sources needed since this section provides conceptual overview]