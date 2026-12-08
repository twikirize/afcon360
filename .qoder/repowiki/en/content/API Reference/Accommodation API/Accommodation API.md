# Accommodation API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [search_service.py](file://app/accommodation/services/search_service.py)
- [availability_service.py](file://app/accommodation/services/availability_service.py)
- [property.py](file://app/accommodation/models/property.py)
- [IMPLEMENTATION_VERIFICATION_REPORT.md](file://docs/accommodation/IMPLEMENTATION_VERIFICATION_REPORT.md)
- [test_org9_public_boundaries.py](file://tests/test_org9_public_boundaries.py)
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
This document provides comprehensive API documentation for the accommodation domain endpoints. It covers property management, room availability, booking lifecycle, guest coordination, and search functionality. The focus is on HTTP methods, URL patterns, request/response schemas, validation rules, business constraints, error responses, and practical client workflows. Rate limiting, caching strategies, and performance considerations are included to support high-traffic scenarios.

## Project Structure
The accommodation module exposes routes under a Flask blueprint and delegates business logic to services:
- Routes define HTTP endpoints and enforce authentication, authorization, and rate limits.
- Search service implements OTA-grade filtering, ranking, and fallback behavior.
- Availability service handles date range checks, room-type capacity, temporary holds, and nearby alternatives.
- Property model defines canonical visibility, status, and ownership fields used by public boundaries.

```mermaid
graph TB
Client["Client"] --> Router["Flask Blueprint<br/>accommodation_bp"]
Router --> SearchSvc["Search Service"]
Router --> AvailSvc["Availability Service"]
Router --> PropModel["Property Model"]
SearchSvc --> DB["Database"]
AvailSvc --> DB
PropModel --> DB
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [availability_service.py:105-196](file://app/accommodation/services/availability_service.py#L105-L196)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)

**Section sources**
- [routes.py:1-70](file://app/accommodation/routes.py#L1-L70)
- [search_service.py:1-20](file://app/accommodation/services/search_service.py#L1-L20)
- [availability_service.py:1-24](file://app/accommodation/services/availability_service.py#L1-L24)
- [property.py:87-137](file://app/accommodation/models/property.py#L87-L137)

## Core Components
- Search endpoints expose JSON results with pagination and filters.
- Availability endpoint returns count-based per-room-type availability and cascade recommendations.
- Checkout flow validates dates, rooms, payment options, creates temporary holds, processes payments, and persists bookings.
- Public boundary enforcement ensures only bookable, publicly visible properties are served to guests.

Key responsibilities:
- SearchService: query building, filtering, sorting, and serialization.
- AvailabilityService: date-range checks, room-type capacity, temporary holds, and nearby alternatives.
- Property model: canonical visibility and status flags that gate public access.

**Section sources**
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [availability_service.py:105-196](file://app/accommodation/services/availability_service.py#L105-L196)
- [property.py:248-278](file://app/accommodation/models/property.py#L248-L278)

## Architecture Overview
The accommodation API follows a layered approach:
- Route handlers validate inputs, enforce roles, and apply rate limits.
- Services encapsulate business logic (search, availability, pricing, payment policy).
- Models provide persistence and constraints.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Routes"
participant S as "Search Service"
participant A as "Availability Service"
participant P as "Property Model"
participant DB as "Database"
C->>R : GET /guest/api/search?city=&check_in=&check_out=&guests=
R->>S : search_properties(params)
S->>DB : Query properties + eager loads
DB-->>S : Properties
S-->>R : {properties,total,pages}
R-->>C : JSON response
C->>R : GET /api/availability?property_id=&check_in=&check_out=&num_guests=&num_rooms=
R->>A : get_availability_cascade(...)
A->>P : Load property
A->>DB : Room types + inventory
DB-->>A : Data
A-->>R : Tiered availability + partial info
R-->>C : JSON response
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [availability_service.py:198-280](file://app/accommodation/services/availability_service.py#L198-L280)

## Detailed Component Analysis

### Guest Search API
- Method: GET
- Path: /accommodation/guest/api/search
- Authentication: None (public)
- Rate limit: 30 requests per minute
- Query parameters:
  - city: string (optional)
  - check_in: YYYY-MM-DD (optional)
  - check_out: YYYY-MM-DD (optional)
  - guests: integer (default 1; accepted up to 1000)
  - rooms: integer (default 1; accepted up to 1000)
  - property_type: string (optional)
  - listing_type: string (optional)
- Response schema:
  - success: boolean
  - properties: array of property objects
  - count: integer

Validation and constraints:
- Guests and rooms are parsed as integers with defaults.
- Filters pass through to search service which applies status, verification, active, and visibility constraints.

Error responses:
- No explicit error payload; empty or filtered result set when no matches.

Practical workflow:
- Client builds query from user inputs and renders results.
- For real-time updates, call this endpoint on parameter changes.

**Section sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)

### Destination Autocomplete
- Method: GET
- Path: /accommodation/guest/api/autocomplete
- Authentication: None (public)
- Query parameters:
  - q: string (minimum length 2)
- Response schema:
  - suggestions: array of suggestion objects with type, label, and optional id/city/country/count/icon

Behavior:
- Returns top cities and matching property titles.
- Applies public visibility constraints.

**Section sources**
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)

### Property Detail Page
- Method: GET
- Path: /accommodation/guest/{identifier}
- Authentication: None (public)
- Identifier resolution:
  - numeric ID
  - public_id
  - slug
- Public boundary:
  - Only properties passing canonical public visibility and having at least one active room type are served.
- Additional data:
  - View counter increment
  - Gallery media via media service
  - Urgency signals
  - Availability and price breakdown when check_in/check_out provided

Error handling:
- 404 when property not found or not publicly viewable.

**Section sources**
- [routes.py:1208-1381](file://app/accommodation/routes.py#L1208-L1381)
- [test_org9_public_boundaries.py:1-123](file://tests/test_org9_public_boundaries.py#L1-L123)

### Real-Time Availability API
- Method: GET
- Path: /accommodation/api/availability
- Authentication: None (public)
- Rate limit: 30 requests per minute
- Query parameters:
  - property_id: integer
  - check_in: YYYY-MM-DD
  - check_out: YYYY-MM-DD
  - num_guests: integer (default 2)
  - num_rooms: integer (default 1)
- Validation:
  - Required parameters present
  - Date parsing and ordering enforced
  - Property must be bookable and publicly visible
- Response schema:
  - success: boolean
  - property_id: integer
  - property_name: string
  - check_in: ISO date
  - check_out: ISO date
  - guest_count: integer
  - rooms_requested: integer
  - tier0_exact_match: array of available room types
  - tier1_same_property: array of alternative room types
  - tier2_nearby_properties: array of nearby properties with room type and distance
  - partial_availability: object with blocked_dates and available_from
  - room_types: detailed per-room-type availability

Error responses:
- 400 for missing or invalid parameters
- 404 when property not bookable or not publicly visible
- 500 for unexpected server errors

Practical workflow:
- Client calls this endpoint on date/guest/room changes to update UI.
- Use tier0/tier1/tier2 to show exact matches, alternatives, and nearby options.

```mermaid
flowchart TD
Start(["Request /api/availability"]) --> Validate["Validate params and dates"]
Validate --> Valid{"Valid?"}
Valid --> |No| Err400["Return 400 with error"]
Valid --> |Yes| Gate["Check can_be_booked() and is_publicly_visible"]
Gate --> Bookable{"Bookable and visible?"}
Bookable --> |No| Err404["Return 404"]
Bookable --> |Yes| Cascade["AvailabilityService.get_availability_cascade(...)"]
Cascade --> Result["Build response with tiers and partial info"]
Result --> End(["Return JSON"])
Err400 --> End
Err404 --> End
```

**Diagram sources**
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [availability_service.py:198-280](file://app/accommodation/services/availability_service.py#L198-L280)

**Section sources**
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [availability_service.py:198-280](file://app/accommodation/services/availability_service.py#L198-L280)

### Checkout Flow
- Method: GET and POST
- Path: /accommodation/guest/checkout
- Authentication: Required (login_required)
- Rate limit: 5 requests per minute
- Purpose:
  - GET: Render checkout form with validated session/query data
  - POST: Create booking, process payment, finalize deadlines, and handle third-party claim tokens

Input validation (POST):
- Required fields: property_id, check_in, check_out
- Guests and rooms must be positive
- property_id must be a valid positive integer
- Property must exist and be bookable
- Dates must be future and check_out > check_in
- Room type selection required when active room types exist
- Host resolution via owner_user_id or org primary contact
- Availability re-check before booking creation
- Payment method and timing must be allowed for the property
- Wallet balance sufficient if wallet selected
- Cash eligibility checks for cash payments

Booking creation:
- Idempotency key computed from user, property, dates, guests, and booking context
- Temporary hold created first
- Booking persisted with phase-specific deadlines based on payment timing
- Third-party bookings generate claim token and notify owner

Payment processing:
- Processor selection by payment_method
- Charge amount determined by payment_timing (pay_now, deposit, invoice, pay_on_arrival)
- On failure: release hold, mark payment failed, notify user

Response:
- Redirects back to property detail with flash messages on validation failures
- Success path persists booking and links RoomHold to booking

```mermaid
sequenceDiagram
participant U as "User"
participant R as "Checkout Route"
participant V as "Validators"
participant H as "Hold Service"
participant B as "Booking Service"
participant P as "Payment Processor"
U->>R : POST /guest/checkout
R->>V : Validate fields, dates, rooms, host
V-->>R : OK or redirect with flash
R->>H : create_hold(property_id, dates, units)
H-->>R : hold_success, hold_id
R->>B : create_booking(..., idempotency_key, skip_hold_creation=True)
B-->>R : booking reference
R->>P : charge(user, amount, currency, metadata)
P-->>R : success/failure
alt payment success
R->>R : Update booking payment fields and deadlines
R-->>U : Redirect to confirmation or detail
else payment failure
R->>H : release_hold(...)
R-->>U : Redirect with error
end
```

**Diagram sources**
- [routes.py:1611-2400](file://app/accommodation/routes.py#L1611-L2400)
- [availability_service.py:414-522](file://app/accommodation/services/availability_service.py#L414-L522)

**Section sources**
- [routes.py:1611-2400](file://app/accommodation/routes.py#L1611-L2400)

### Property Management Endpoints
These endpoints manage property lifecycle and moderation:
- Admin edit property: /admin/property/{property_id}/edit (GET/POST)
- Moderate actions: approve/publish/reject/request-changes/suspend/reinstate/archive/restore
- Host publish: /host/property/{property_id}/publish (POST)
- Verification queue: /admin/verification (GET), approve/reject (POST)
- Toggle active: /admin/properties/{property_id}/toggle-active (POST)
- Settings: /admin/settings (GET), /admin/settings/update (POST)

Authorization:
- Require login and specific roles (admin, moderator, owner, accommodation_admin).

Business logic:
- Enforce approval states before publishing.
- Check readiness before host publish.
- Soft-delete archive with restore capability.

**Section sources**
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)
- [routes.py:809-916](file://app/accommodation/routes.py#L809-L916)
- [routes.py:996-1041](file://app/accommodation/routes.py#L996-L1041)

### Search Service Details
- Implements full-text search using PostgreSQL tsvector.
- Supports location filters, radius, price range, guest capacity, property/listing types, minimum rating, and sorting.
- Eager loading avoids N+1 queries.
- Fallback to hardcoded data when database is unavailable.

Response includes:
- properties array
- total count
- page and per_page
- pages and has_more

**Section sources**
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [search_service.py:215-291](file://app/accommodation/services/search_service.py#L215-L291)

### Availability Service Details
Core capabilities:
- is_date_available: checks manual blocks, room-type availability, and rules.
- is_range_available: iterates dates and aggregates blocked dates.
- get_room_type_availability: per-room-type counts, capacity matching, and blocked dates.
- get_availability_cascade: Tier 0 exact match, Tier 1 same-property alternatives, Tier 2 nearby properties.
- create_hold/release_hold: temporary holds for payment/approval SLAs.
- expire_room_holds/get_available_units/is_room_type_available/block/unblock helpers.

Complexity notes:
- Range checks iterate days; consider caching for large ranges.
- Nearby alternatives use approximate lat/lng bounding box then compute distances.

**Section sources**
- [availability_service.py:25-138](file://app/accommodation/services/availability_service.py#L25-L138)
- [availability_service.py:140-196](file://app/accommodation/services/availability_service.py#L140-L196)
- [availability_service.py:198-358](file://app/accommodation/services/availability_service.py#L198-L358)
- [availability_service.py:360-522](file://app/accommodation/services/availability_service.py#L360-L522)
- [availability_service.py:524-648](file://app/accommodation/services/availability_service.py#L524-L648)
- [availability_service.py:689-720](file://app/accommodation/services/availability_service.py#L689-L720)
- [availability_service.py:722-800](file://app/accommodation/services/availability_service.py#L722-L800)

### Property Model and Public Boundaries
- Status and visibility fields control public exposure.
- Indexes optimize common queries.
- Constraints enforce valid enums and relationships.
- Public boundary enforcement requires:
  - Active or published status
  - Verified flag
  - Publicly visible
  - Not deleted
  - At least one active room type

Tests lock these boundaries for guest detail and availability endpoints.

**Section sources**
- [property.py:28-81](file://app/accommodation/models/property.py#L28-L81)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [property.py:248-278](file://app/accommodation/models/property.py#L248-L278)
- [test_org9_public_boundaries.py:1-123](file://tests/test_org9_public_boundaries.py#L1-L123)

## Dependency Analysis
- Routes depend on:
  - SearchService for property discovery
  - AvailabilityService for date and room availability
  - Property model for visibility and status checks
  - PaymentPolicyService and processors for checkout
- Services depend on:
  - SQLAlchemy ORM and extensions
  - GEO utilities for distance calculations
  - Database tables for properties, room types, bookings, and blocks

```mermaid
graph LR
Routes["Accommodation Routes"] --> SearchSvc["SearchService"]
Routes --> AvailSvc["AvailabilityService"]
Routes --> PropModel["Property Model"]
SearchSvc --> DB["SQLAlchemy DB"]
AvailSvc --> DB
PropModel --> DB
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [availability_service.py:198-280](file://app/accommodation/services/availability_service.py#L198-L280)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)

**Section sources**
- [routes.py:1-70](file://app/accommodation/routes.py#L1-L70)
- [search_service.py:1-20](file://app/accommodation/services/search_service.py#L1-L20)
- [availability_service.py:1-24](file://app/accommodation/services/availability_service.py#L1-L24)

## Performance Considerations
- Rate limiting:
  - Search: 30/min
  - Availability: 30/min
  - Checkout: 5/min
- Caching strategies:
  - Cache search results by normalized query parameters (city, dates, guests, filters).
  - Cache availability cascades per property and date window.
  - Use Redis for short-lived holds and frequent reads.
- Database optimizations:
  - Eager loading in search to avoid N+1 queries.
  - Indexes on city, country, status, verified, and geolocation columns.
  - Pagination for lists and admin views.
- High-traffic tips:
  - Debounce frontend calls to availability and search.
  - Serve autocomplete from cache.
  - Batch expired hold cleanup via bounded pages.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing required parameters in availability: ensure property_id, check_in, check_out are present and correctly formatted.
- Invalid date range: check-out must be after check-in.
- Property not bookable: verify status, verification, visibility, and active room types.
- Checkout validation failures: confirm property_id, dates, room_type_id, guests, rooms, and payment method/timing.
- Payment failures: release holds and retry with correct payment method or wallet balance.
- Rate limit exceeded: wait for the window to reset or reduce request frequency.

Operational checks:
- Inspect logs for checkout debug entries and availability errors.
- Verify property visibility and room type activity.
- Confirm payment policy allows selected method and timing.

**Section sources**
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2400](file://app/accommodation/routes.py#L1611-L2400)

## Conclusion
The accommodation API provides robust endpoints for searching properties, checking real-time availability, and completing bookings with strong validation and public boundary enforcement. Services encapsulate complex logic around availability cascades, temporary holds, and payment flows. Rate limiting and caching strategies help maintain performance under load. Clients should implement debouncing, proper error handling, and respect rate limits for reliable integration.

[No sources needed since this section summarizes without analyzing specific files]