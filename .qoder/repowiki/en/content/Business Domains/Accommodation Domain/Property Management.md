# Property Management

<cite>
**Referenced Files in This Document**
- [property.py](file://app/accommodation/models/property.py)
- [room.py](file://app/accommodation/models/room.py)
- [host_profile.py](file://app/accommodation/models/host_profile.py)
- [availability.py](file://app/accommodation/models/availability.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [search_service.py](file://app/accommodation/services/search_service.py)
- [routes.py](file://app/accommodation/routes.py)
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
This document explains the Property Management subsystem for accommodation listings. It covers property creation, configuration, and lifecycle management; the Property model with host relationships; property types such as hotel, apartment, and villa; amenities and location data; RoomType definitions including capacity, pricing, and availability; HostProfile verification status, ratings, and performance metrics; listing workflows including image uploads, description management, and policy configuration; room management features like room numbering, maintenance scheduling, and status tracking; relationships between properties, rooms, and bookings; and search indexing, filtering, and performance optimization for large catalogs.

## Project Structure
The accommodation module is organized by feature:
- Models define the database schema for properties, rooms, room types, availability, host profiles, and related entities.
- Services encapsulate business logic for property creation, updates, dashboard analytics, availability calculations, and search.
- Routes expose host-facing endpoints for listing creation, room management, and maintenance operations.
- The module blueprint registers routes and provides permission guards.

```mermaid
graph TB
subgraph "Accommodation Module"
BP["Blueprint<br/>accommodation"]
R["Routes<br/>host_create_listing,<br/>host_rooms,<br/>host_room_maintenance"]
HS["HostService<br/>create_property,<br/>update_property,<br/>dashboard analytics"]
SS["SearchService<br/>full-text + filters"]
M1["Property Model"]
M2["RoomType Model"]
M3["Room Model"]
M4["Availability Models<br/>BlockedDate, AvailabilityRule, RoomHold"]
M5["HostProfile Models"]
end
BP --> R
R --> HS
R --> M1
R --> M2
R --> M3
HS --> M1
HS --> M2
HS --> M3
HS --> M4
HS --> M5
SS --> M1
```

**Diagram sources**
- [__init__.py:10-52](file://app/accommodation/__init__.py#L10-L52)
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)
- [host_profile.py:17-76](file://app/accommodation/models/host_profile.py#L17-L76)

**Section sources**
- [__init__.py:10-52](file://app/accommodation/__init__.py#L10-L52)
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)
- [host_profile.py:17-76](file://app/accommodation/models/host_profile.py#L17-L76)

## Core Components
- Property: Represents a listing entity with ownership (individual or organization), identity fields, structure type, occupancy type, location, capacity, pricing, stay requirements, policies, media references, visibility, trust/readiness scores, verification state, moderation notes, archive audit, denormalized ratings, OTA signals, event metadata, SEO fields, and relationships to photos, amenities, rules, reviews, bookings, blocked dates, availability rules, cancellation policies, payment methods, room types, and rooms.
- RoomType: Defines sellable SKUs for multi-unit properties with capacity, pricing, inventory units, active flag, and relationships to physical rooms and inventory blocks.
- Room: Physical room with number, floor, name, active flag, status, maintenance flags and schedule, features override, notes, and booking assignments.
- Availability: BlockedDate for individual date blocks, RoomHold for short-lived checkout holds, and AvailabilityRule for recurring rules.
- HostProfile and HostOrganisationProfile: Track host status, onboarding, payout settings, commission overrides, tax/compliance fields, and denormalized performance stats.

Key behaviors:
- Property creation persists only property-level details; inventory is configured later via the host workflow.
- Search uses PostgreSQL full-text search and filters by city, country, radius, price range, guest capacity, property type, and listing type.
- Room availability considers booked units and inventory blocks; RoomType exposes available_units and booked_units.
- Maintenance scheduling sets room status and timestamps; RoomBooking tracks assignment and check-in/out transitions.

**Section sources**
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)
- [property.py:565-641](file://app/accommodation/models/property.py#L565-L641)
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [room.py:248-292](file://app/accommodation/models/room.py#L248-L292)
- [availability.py:38-95](file://app/accommodation/models/availability.py#L38-L95)
- [availability.py:97-154](file://app/accommodation/models/availability.py#L97-L154)
- [availability.py:160-215](file://app/accommodation/models/availability.py#L160-L215)
- [host_profile.py:17-76](file://app/accommodation/models/host_profile.py#L17-L76)
- [host_profile.py:78-137](file://app/accommodation/models/host_profile.py#L78-L137)

## Architecture Overview
The system separates concerns across models, services, and routes:
- Routes handle HTTP requests, enforce authentication and capability gates, and delegate to services.
- Services implement business logic, including property creation/update, timezone resolution, dashboard analytics, and search queries.
- Models define schemas, constraints, and relationships, with validation helpers and computed properties.

```mermaid
sequenceDiagram
participant Host as "Host UI"
participant Route as "host_create_listing"
participant Service as "HostService.create_property"
participant DB as "Database"
participant Media as "Media Service"
Host->>Route : POST /host/listings/create
Route->>Route : Validate capability & eligibility
Route->>Service : create_property(data, owner_user_id, owner_org_id)
Service->>DB : Insert Property (status=pending_review)
Service->>DB : Create default payment method if enabled
Service-->>Route : Property instance
Route->>Media : Upload images (unified hub)
Media-->>Route : URLs stored in media records
Route-->>Host : Redirect to property management
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)

## Detailed Component Analysis

### Property Model and Lifecycle
- Ownership supports both individual users and organizations through foreign keys and constraint checks ensuring at least one owner is present.
- Identity includes public_id, title, slug, description, summary, and SEO fields. Slug generation ensures uniqueness and length limits.
- Structure type (property_type) and occupancy type (listing_type) are validated via check constraints.
- Location fields include address lines, city, state, country, postal code, latitude, longitude, and IANA timezone_name used for local calendar operations.
- Capacity fields include max_guests, bedrooms, beds, bathrooms.
- Pricing fields include base_price_per_night, currency, cleaning_fee, service_fee_pct.
- Stay requirements include min_stay_nights and max_stay_nights.
- Policies include cancellation_policy, check_in_time, check_out_time, instant_book, require_host_approval, booking_mode, house_rules, allow_pets/smoking/events.
- Policy violation tracking includes counts, thresholds, suspension flags, and reasons.
- Media integration uses unified media hub; cover_image_url and gallery_images resolve canonical URLs with fallbacks to legacy columns.
- Status and visibility control public viewability; can_be_booked and is_publicly_viewable enforce booking and visibility gates.
- Verification fields track unverified/pending/verified/rejected states with timestamps and notes.
- Denormalized ratings and OTA signals support dashboards and search ranking.
- Relationships connect to photos, amenities, rules, reviews, bookings, blocked dates, availability rules, cancellation policies, payment methods, room types, and rooms.

```mermaid
classDiagram
class Property {
+BigInteger owner_user_id
+BigInteger owner_org_id
+String public_id
+String title
+String slug
+Text description
+String property_type
+String listing_type
+String address_line1
+String city
+String country
+Float latitude
+Float longitude
+String timezone_name
+Integer max_guests
+Numeric base_price_per_night
+String currency
+String cancellation_policy
+Boolean instant_book
+String booking_mode
+Boolean is_verified
+String verification_status
+Float overall_rating
+Integer total_reviews
+media_photos()
+cover_image_url
+gallery_images()
+can_be_booked()
+is_publicly_viewable()
}
class PropertyPhoto {
+BigInteger property_id
+String storage_key
+String caption
+Integer display_order
+Boolean is_cover
}
class Amenity {
+String code
+String name
+String category
+String icon
+Integer display_order
+Boolean is_active
}
class PropertyAmenity {
+BigInteger property_id
+BigInteger amenity_id
}
class PropertyRule {
+BigInteger property_id
+Text rule_text
+Boolean is_important
}
Property "1" o-- "*" PropertyPhoto : "photos"
Property "1" o-- "*" PropertyAmenity : "amenities"
PropertyAmenity "1" o-- "1" Amenity : "amenity"
Property "1" o-- "*" PropertyRule : "rules"
```

**Diagram sources**
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)
- [property.py:565-641](file://app/accommodation/models/property.py#L565-L641)

**Section sources**
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)
- [property.py:565-641](file://app/accommodation/models/property.py#L565-L641)

### RoomType Definitions and Availability
- RoomType defines SKU-level capacity (max_guests, bedrooms, beds, bathrooms), pricing (base_price_per_night, currency, cleaning_fee, service_fee_pct), inventory units (total_units), and active flag.
- Booked units are computed from confirmed/check-in bookings overlapping today plus non-booked inventory blocks; available_units equals total minus booked.
- InventoryBlock represents sparse availability exceptions with reason codes (maintenance, renovation, seasonal close, owner block, temporary hold, booked).
- RoomType relationships link to physical rooms and inventory blocks.

```mermaid
flowchart TD
Start(["Compute RoomType Availability"]) --> GetToday["Resolve property local today"]
GetToday --> QueryBookings["Sum rooms_requested for active bookings overlapping today"]
QueryBookings --> QueryBlocks["Sum units_blocked for non-booked inventory blocks overlapping today"]
QueryBlocks --> ComputeBooked["booked_units = bookings + blocks"]
ComputeBooked --> Available["available_units = max(0, total_units - booked_units)"]
Available --> End(["Return availability"])
```

**Diagram sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)

**Section sources**
- [room.py:23-107](file://app/accommodation/models/room.py#L23-L107)
- [room.py:126-167](file://app/accommodation/models/room.py#L126-L167)

### Room Management Features
- Room stores physical identifiers (room_number, floor, name), active flag, status, maintenance flags and schedule, features override, and notes.
- Maintenance scheduling sets status to maintenance, records reason and start/end times; release_from_maintenance resets status and timestamps.
- Booking assignment sets status to booked; release resets to available.
- RoomBooking links bookings to specific rooms, tracks assigned_at, assigned_by, check_in/out dates, status, and notes; check_in and check_out update statuses and release rooms on checkout.

```mermaid
stateDiagram-v2
[*] --> Available
Available --> Booked : "assign_booking()"
Available --> Maintenance : "set_maintenance(reason, end_date)"
Booked --> Available : "release()"
Maintenance --> Available : "release_from_maintenance()"
Booked --> CheckedIn : "check_in(user_id)"
CheckedIn --> CheckedOut : "check_out()"
CheckedOut --> Available : "room.release()"
```

**Diagram sources**
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [room.py:248-292](file://app/accommodation/models/room.py#L248-L292)

**Section sources**
- [room.py:173-242](file://app/accommodation/models/room.py#L173-L242)
- [room.py:248-292](file://app/accommodation/models/room.py#L248-L292)

### HostProfile Model and Performance Metrics
- Individual HostProfile tracks user linkage, active/suspended status, onboarding step, payout method, commission override, tax/vat fields, and denormalized stats (listings, bookings, reviews, ratings, earnings, pending payout).
- Organisation HostOrganisationProfile mirrors these fields for org-owned hosts, including payout account details and business registration number.
- Stats are refreshed by background tasks; they provide quick access to performance metrics without heavy aggregation.

**Section sources**
- [host_profile.py:17-76](file://app/accommodation/models/host_profile.py#L17-L76)
- [host_profile.py:78-137](file://app/accommodation/models/host_profile.py#L78-L137)

### Property Listing Creation Workflow
- The host_create_listing route enforces two operational gates: accommodation eligibility (individual or organisation) and activation of the accommodation provider capability.
- HostService.create_property validates ownership, resolves timezone from explicit selection or coordinates/country, generates unique slug, constructs Property with defaults, sets status to pending_review, and auto-creates a default wallet payment method if globally enabled.
- No automatic inventory is created; RoomTypes and rooms must be configured via the inventory workflow before publication.
- Image handling integrates with the unified media hub; Property.cover_image_url and gallery_images resolve canonical URLs with fallbacks.

```mermaid
sequenceDiagram
participant Host as "Host"
participant Route as "host_create_listing"
participant Service as "HostService.create_property"
participant DB as "Database"
participant Media as "Unified Media Hub"
Host->>Route : Submit listing form
Route->>Route : Check capability & eligibility
Route->>Service : create_property(data, owner_user_id, owner_org_id)
Service->>DB : Insert Property (pending_review)
Service->>DB : Add default payment method if enabled
Service-->>Route : Property instance
Route->>Media : Upload images
Media-->>Route : Store media records
Route-->>Host : Redirect to property management
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)

### Amenities Configuration and Location Data
- Amenity master table defines standardized codes, names, categories, icons, ordering, and active flags.
- PropertyAmenity junction links properties to amenities with uniqueness per property-amenity pair.
- Location data includes structured address fields, geocoordinates, and IANA timezone_name used for local calendar operations and availability computations.

**Section sources**
- [property.py:600-641](file://app/accommodation/models/property.py#L600-L641)
- [property.py:180-190](file://app/accommodation/models/property.py#L180-L190)

### Policy Configuration
- Cancellation policy is stored as a string column constrained to allowed values.
- Stay requirements, check-in/out times, instant book, host approval, booking mode, house rules, and pet/smoking/event allowances are persisted on the Property.
- Policy violations are tracked with thresholds and suspension flags.

**Section sources**
- [property.py:214-230](file://app/accommodation/models/property.py#L214-L230)
- [property.py:216-222](file://app/accommodation/models/property.py#L216-L222)

### Relationship Between Properties, Rooms, and Bookings
- Property has relationships to RoomType and Room; RoomType has relationship to Room and InventoryBlock.
- RoomBooking links AccommodationBooking to specific Room instances, enabling physical room assignment and status transitions during check-in/out.
- Availability calculations consider bookings and inventory blocks to determine unit availability.

```mermaid
erDiagram
PROPERTY ||--o{ ROOM_TYPE : "has"
PROPERTY ||--o{ ROOM : "has"
ROOM_TYPE ||--o{ ROOM : "defines"
ROOM ||--o{ ROOM_BOOKING : "assigned_to"
BOOKING ||--o{ ROOM_BOOKING : "links"
```

**Diagram sources**
- [property.py:365-366](file://app/accommodation/models/property.py#L365-L366)
- [room.py:59-60](file://app/accommodation/models/room.py#L59-L60)
- [room.py:189-190](file://app/accommodation/models/room.py#L189-L190)
- [room.py:248-292](file://app/accommodation/models/room.py#L248-L292)

**Section sources**
- [property.py:365-366](file://app/accommodation/models/property.py#L365-L366)
- [room.py:59-60](file://app/accommodation/models/room.py#L59-L60)
- [room.py:189-190](file://app/accommodation/models/room.py#L189-L190)
- [room.py:248-292](file://app/accommodation/models/room.py#L248-L292)

### Property Search Indexing and Filtering
- Full-text search uses PostgreSQL tsvector over title, description, city, and country.
- Filters include city, country, geographic radius using straight-line distance expression, price range, guest capacity, property type, and listing type.
- Indices on city/country, status/is_active, base_price_per_night, latitude/longitude, owner fields, status, and verified flag support efficient queries.

```mermaid
flowchart TD
Q["Search Request"] --> Text["Full-text query on title/description/city/country"]
Q --> Loc["City/Country filters"]
Q --> Geo["Radius filter using lat/lng"]
Q --> Price["Min/Max price range"]
Q --> Guests["Guest capacity >= requested"]
Q --> Types["Property type + Listing type"]
Text --> Build["Build SQLAlchemy query"]
Loc --> Build
Geo --> Build
Price --> Build
Guests --> Build
Types --> Build
Build --> Execute["Execute query with indices"]
Execute --> Results["Return matching properties"]
```

**Diagram sources**
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:93-102](file://app/accommodation/models/property.py#L93-L102)

**Section sources**
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:93-102](file://app/accommodation/models/property.py#L93-L102)

## Dependency Analysis
- Routes depend on HostService for property creation/update and on models for persistence.
- HostService depends on Property, RoomType, Room, Availability models, and PaymentMethodConfig for defaults.
- SearchService depends on Property model fields and PostgreSQL functions for full-text and spatial queries.
- Property model depends on media service for canonical image resolution and utility modules for timezone validation.

```mermaid
graph LR
Routes["Routes"] --> HostService["HostService"]
HostService --> PropertyModel["Property"]
HostService --> RoomTypeModel["RoomType"]
HostService --> RoomModel["Room"]
HostService --> AvailabilityModels["BlockedDate, AvailabilityRule, RoomHold"]
SearchService["SearchService"] --> PropertyModel
PropertyModel --> MediaService["MediaService"]
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:77-219](file://app/accommodation/services/host_service.py#L77-L219)
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)
- [property.py:399-479](file://app/accommodation/models/property.py#L399-L479)

## Performance Considerations
- Use existing database indices on city/country, status/is_active, base_price_per_night, latitude/longitude, owner fields, status, and verified flag to optimize search and dashboard queries.
- Full-text search leverages PostgreSQL tsvector; ensure English text normalization and avoid excessive concatenation in queries.
- Avoid loading large result sets into memory; cap upcoming bookings and recent bookings in SQL where possible.
- Denormalized stats on HostProfile reduce expensive aggregations; refresh via background tasks.
- For large catalogs, prefer filtered queries with precise predicates (city, country, price range, guests, types) and leverage spatial expressions for radius searches.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Capability gating: If creating a listing fails due to missing accommodation provider capability, activate it in the capabilities dashboard before proceeding.
- Timezone issues: Ensure timezone_name is set and valid; Property.business_timezone and local_today rely on IANA timezones. Invalid or missing zones can cause availability errors.
- Maintenance scheduling: Verify maintenance_start and maintenance_end are set correctly; use release_from_maintenance to reset status.
- Room numbering conflicts: UniqueConstraint on property_id and room_number prevents duplicates; bulk add routes skip duplicates and report warnings.
- Search results empty: Confirm filters match indexed fields; verify full-text terms exist in title/description/city/country and that coordinates/radius are valid.

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [property.py:521-543](file://app/accommodation/models/property.py#L521-L543)
- [room.py:224-242](file://app/accommodation/models/room.py#L224-L242)
- [routes.py:6525-6553](file://app/accommodation/routes.py#L6525-L6553)
- [search_service.py:102-147](file://app/accommodation/services/search_service.py#L102-L147)

## Conclusion
The Property Management subsystem provides a robust foundation for accommodation listings with clear separation of concerns across models, services, and routes. Property creation enforces eligibility and capability gates, while inventory remains a separate operational resource configured by hosts. RoomType and Room models support capacity, pricing, availability, and maintenance scheduling. HostProfile models capture verification status and performance metrics. Search functionality leverages PostgreSQL full-text search and spatial filters for efficient discovery. Proper use of indices, denormalized stats, and localized timezone handling ensures scalability and correctness for large property catalogs.

[No sources needed since this section summarizes without analyzing specific files]