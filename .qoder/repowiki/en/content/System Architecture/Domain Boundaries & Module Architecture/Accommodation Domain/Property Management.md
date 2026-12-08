# Property Management

<cite>
**Referenced Files in This Document**
- [property.py](file://app/accommodation/models/property.py)
- [host_profile.py](file://app/accommodation/models/host_profile.py)
- [property_document.py](file://app/accommodation/models/property_document.py)
- [availability.py](file://app/accommodation/models/availability.py)
- [routes.py](file://app/accommodation/routes.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [search_service.py](file://app/accommodation/services/search_service.py)
- [forms.py](file://app/accommodation/forms.py)
- [platform_override.py](file://app/accommodation/models/platform_override.py)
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
This document explains the Property Management domain within the Accommodation module. It covers how properties are created, managed, and moderated; the data model for properties, hosts, and documents; availability and pricing configuration; search and filtering; lifecycle states; and platform override mechanisms. The goal is to make the system understandable for both technical and non-technical readers while providing precise references to source files.

## Project Structure
The Property Management feature lives under app/accommodation with models, services, routes, forms, and utilities:
- Models define entities such as Property, HostProfile, PropertyDocument, AvailabilityRule, BlockedDate, and PlatformBookingPolicyOverride.
- Services implement moderation, search, availability, pricing, and identity logic.
- Routes expose endpoints for moderation actions and host workflows.
- Forms validate user input during property creation and editing.

```mermaid
graph TB
subgraph "Accommodation Domain"
A["Property Model<br/>property.py"]
B["Host Profile Model<br/>host_profile.py"]
C["Property Document Model<br/>property_document.py"]
D["Availability Models<br/>availability.py"]
E["Platform Override Model<br/>platform_override.py"]
F["Routes (Moderation & Host)<br/>routes.py"]
G["Moderation Service<br/>moderation_service.py"]
H["Search Service<br/>search_service.py"]
I["Forms (PropertyForm)<br/>forms.py"]
end
F --> G
F --> H
F --> I
G --> A
H --> A
I --> A
A --> D
A --> C
B --> A
E --> A
```

**Diagram sources**
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:14-200](file://app/accommodation/services/moderation_service.py#L14-L200)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)

**Section sources**
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:14-200](file://app/accommodation/services/moderation_service.py#L14-L200)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)

## Core Components
- Property: Central entity representing a listing with ownership, location, capacity, pricing, policies, media, status, verification, and relationships to amenities, rules, reviews, bookings, room types, rooms, availability rules, and blocked dates.
- HostProfile and HostOrganisationProfile: Track host-level settings, onboarding, payout methods, tax/compliance fields, and performance metrics.
- PropertyDocument: Supports attaching verification documents to either a property or a host, with type, status, and audit fields.
- Availability: BlockedDate and AvailabilityRule manage specific blocked dates and recurring rules.
- PlatformBookingPolicyOverride: Stores platform-wide booking policy overrides.

Key responsibilities:
- Property manages core listing data, visibility, verification, and public viewability.
- HostProfile tracks host operational state and metrics.
- PropertyDocument centralizes supporting files for verification.
- Availability provides calendar control via blocked dates and rules.
- Platform overrides enforce global constraints.

**Section sources**
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)

## Architecture Overview
The Property Management architecture integrates models, services, and routes to support creation, moderation, publication, search, and availability management.

```mermaid
sequenceDiagram
participant Host as "Host"
participant Routes as "Accommodation Routes"
participant Moderation as "ModerationService"
participant DB as "Property Model"
participant Search as "SearchService"
Host->>Routes : Submit property (via form)
Routes->>DB : Create/Update Property (draft/submitted)
Host->>Routes : Request moderation action
Routes->>Moderation : approve/publish/reject
Moderation->>DB : Update status, verification flags
Moderation-->>Host : Notification (approved/published)
Guest->>Search : Search properties (filters)
Search->>DB : Query active, verified, visible properties
Search-->>Guest : Results with relevance and filters
```

**Diagram sources**
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:132-200](file://app/accommodation/services/moderation_service.py#L132-L200)
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)

## Detailed Component Analysis

### Property Model
The Property model encapsulates:
- Ownership: supports individual users and organisations.
- Identity: public_id, title, slug, description, summary.
- Type and occupancy: property_type (structure) and listing_type (occupancy).
- Location: address lines, city, state, country, postal code, latitude/longitude, timezone_name.
- Capacity: max_guests, bedrooms, beds, bathrooms.
- Pricing: base_price_per_night, currency, cleaning_fee, service_fee_pct.
- Stay requirements: min/max stay nights.
- Policies: cancellation_policy, check_in/check_out times, instant_book, require_host_approval, booking_mode.
- House rules and permissions: house_rules, allow_pets/smoking/events.
- Media: main_image, gallery JSON, unified media integration via media_photos and cover_image_url/gallery_images.
- Status and visibility: status, visibility, is_publicly_visible, trust_score, readiness_score, is_verified, is_featured, is_active.
- Verification: verification_status, verified_at, verified_by, verification_notes, moderation_notes.
- Archive audit: archived_reason, archived_at, archived_by.
- Ratings and OTA signals: overall_rating, total_reviews, host_response_rate/time, last_booked_at, total_bookings, views_last_24h.
- Event context: event_metadata.
- Relationships: photos, amenities, rules, reviews, bookings, blocked_dates, availability_rules, booking_policy, cancellation_policies, payment_methods, room_types, rooms.

Validation and helpers:
- Timezone validation using IANA timezones.
- Business timezone resolution and local_today calculation.
- Title and max_guests validators.
- Public viewability gate combining can_be_booked, visibility, and active room types.

```mermaid
classDiagram
class Property {
+BigInteger owner_user_id
+BigInteger owner_org_id
+string public_id
+string title
+string slug
+text description
+string summary
+string property_type
+string listing_type
+string address_line1
+string address_line2
+string city
+string state
+string country
+string postal_code
+float latitude
+float longitude
+string timezone_name
+int max_guests
+int bedrooms
+int beds
+float bathrooms
+numeric base_price_per_night
+string currency
+numeric cleaning_fee
+numeric service_fee_pct
+int min_stay_nights
+int max_stay_nights
+string cancellation_policy
+string check_in_time
+string check_out_time
+bool instant_book
+bool require_host_approval
+string booking_mode
+int policy_violations
+int auto_suspend_threshold
+bool is_suspended
+text suspension_reason
+text house_rules
+bool allow_pets
+bool allow_smoking
+bool allow_events
+string main_image
+json gallery
+string status
+string visibility
+bool is_publicly_visible
+float trust_score
+float readiness_score
+bool is_verified
+bool is_featured
+bool is_active
+string verification_status
+datetime verified_at
+BigInteger verified_by
+text verification_notes
+text moderation_notes
+text archived_reason
+datetime archived_at
+BigInteger archived_by
+float overall_rating
+int total_reviews
+numeric host_response_rate
+int host_response_time_hours
+datetime last_booked_at
+int total_bookings
+int views_last_24h
+json event_metadata
+media_photos(media_type) list
+legacy_photo_urls() list
+cover_image_url() string
+gallery_images() list
+is_owner(user_id, org_id) bool
+soft_delete() void
+restore() void
+can_be_booked() bool
+is_publicly_viewable() bool
+validate_timezone_name(key, value) string
+business_timezone() string
+local_today() date
}
class PropertyPhoto {
+BigInteger property_id
+string storage_key
+string caption
+int display_order
+bool is_cover
+int file_size
+string mime_type
}
class Amenity {
+string code
+string name
+string category
+string icon
+int display_order
+bool is_active
}
class PropertyAmenity {
+BigInteger property_id
+BigInteger amenity_id
}
class PropertyRule {
+BigInteger property_id
+text rule_text
+bool is_important
}
Property "1" o-- "*" PropertyPhoto : "photos"
Property "1" o-- "*" PropertyAmenity : "amenities"
PropertyAmenity "n" --> "1" Amenity
Property "1" o-- "*" PropertyRule : "rules"
```

**Diagram sources**
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [property.py:565-641](file://app/accommodation/models/property.py#L565-L641)

**Section sources**
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [property.py:565-641](file://app/accommodation/models/property.py#L565-L641)

### HostProfile and HostOrganisationProfile
Host profiles track:
- Host status: is_active_host, is_suspended, suspended_at/reason/by.
- Onboarding: onboarding_completed, onboarding_step.
- Payout settings: default_payout_method, payout_account_details (organisation).
- Commission/fees: commission_override_pct.
- Tax/compliance: tax_id, tax_country, vat_number, business_registration_no (organisation).
- Performance metrics: total_listings, active_listings, total_bookings, total_reviews, avg_rating, total_earnings, pending_payout.
- Extra metadata: extra_data.

Individual vs organisation:
- HostProfile links to User.
- HostOrganisationProfile links to Organisation and includes additional business registration details and payout account JSON.

```mermaid
classDiagram
class HostProfile {
+BigInteger user_id
+bool is_active_host
+bool is_suspended
+datetime suspended_at
+string suspended_reason
+BigInteger suspended_by
+bool onboarding_completed
+string onboarding_step
+string default_payout_method
+numeric commission_override_pct
+string tax_id
+string tax_country
+string vat_number
+BigInteger total_listings
+BigInteger active_listings
+BigInteger total_bookings
+BigInteger total_reviews
+numeric avg_rating
+numeric total_earnings
+numeric pending_payout
+json extra_data
}
class HostOrganisationProfile {
+BigInteger org_id
+bool is_active_host
+bool is_suspended
+datetime suspended_at
+string suspended_reason
+BigInteger suspended_by
+bool onboarding_completed
+string onboarding_step
+string default_payout_method
+json payout_account_details
+numeric commission_override_pct
+string tax_id
+string tax_country
+string vat_number
+string business_registration_no
+BigInteger total_listings
+BigInteger active_listings
+BigInteger total_bookings
+BigInteger total_reviews
+numeric avg_rating
+numeric total_earnings
+numeric pending_payout
+json extra_data
}
HostProfile --> User : "user_id"
HostOrganisationProfile --> Organisation : "org_id"
```

**Diagram sources**
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)

**Section sources**
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)

### PropertyDocument System
PropertyDocument supports verification documents attached to either a property or a host:
- Attachments: property_id (optional), host_user_id (optional).
- Document info: document_type (enum), file_url, file_name, file_size, mime_type.
- Verification: status (enum), verified_at, verified_by, rejection_reason, expiry_date.
- Metadata: extra_data.

Validates document_type and status against enums.

```mermaid
classDiagram
class PropertyDocument {
+BigInteger property_id
+BigInteger host_user_id
+enum document_type
+string file_url
+string file_name
+BigInteger file_size
+string mime_type
+enum status
+datetime verified_at
+BigInteger verified_by
+text rejection_reason
+datetime expiry_date
+json extra_data
}
PropertyDocument --> Property : "property_id"
PropertyDocument --> User : "host_user_id"
```

**Diagram sources**
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)

**Section sources**
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)

### Availability Calendar Integration
Availability is controlled by:
- BlockedDate: per-date blocks with reason (booked, temporary_hold, owner_blocked, maintenance, seasonal), optional booking linkage, and notes.
- AvailabilityRule: recurring rules based on day_of_week or date range, with is_available flag and reason.

BlockedDate.is_active checks against property.local_today(). AvailabilityRule.is_active_today and applies_to_date evaluate applicability.

```mermaid
flowchart TD
Start(["Check Availability"]) --> GetRules["Load AvailabilityRules for property"]
GetRules --> CheckDay{"Rule matches today?"}
CheckDay --> |Yes| ApplyRule["Apply is_available flag"]
CheckDay --> |No| SkipRule["Skip rule"]
ApplyRule --> LoadBlocked["Load BlockedDates for property"]
SkipRule --> LoadBlocked
LoadBlocked --> CheckFuture{"blocked_date >= local_today?"}
CheckFuture --> |Yes| MarkBlocked["Mark date blocked"]
CheckFuture --> |No| IgnoreBlocked["Ignore historical block"]
MarkBlocked --> Result(["Return availability result"])
IgnoreBlocked --> Result
```

**Diagram sources**
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [property.py:530-543](file://app/accommodation/models/property.py#L530-L543)

**Section sources**
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [property.py:530-543](file://app/accommodation/models/property.py#L530-L543)

### Property Creation Workflow and Moderation
Creation and moderation flow:
- Host creates/edit property via PropertyForm (validated fields for title, description, location, pricing, capacity, policies, images).
- Property transitions through statuses: draft → submitted → under_review → approved → published.
- ModerationService enforces valid transitions, updates verification flags, logs history, and sends notifications.
- Host can publish an approved property if readiness checks pass.

```mermaid
sequenceDiagram
participant Host as "Host"
participant Form as "PropertyForm"
participant Routes as "Accommodation Routes"
participant Moderation as "ModerationService"
participant DB as "Property"
Host->>Form : Fill property details
Form-->>Routes : Submit validated data
Routes->>DB : Create/Update Property (status=draft/submitted)
Host->>Routes : Request moderation (approve/publish/reject)
Routes->>Moderation : Action(property_id, moderator_id, notes)
Moderation->>DB : Update status, verification fields
Moderation-->>Host : Notify outcome
Host->>Routes : Publish (if approved and ready)
Routes->>Moderation : publish_property(...)
Moderation->>DB : Set status=published
```

**Diagram sources**
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:132-200](file://app/accommodation/services/moderation_service.py#L132-L200)
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)

**Section sources**
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:132-200](file://app/accommodation/services/moderation_service.py#L132-L200)
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)

### Property Search and Filtering
Search capabilities include:
- Base query filters: status in ['active', 'published'], is_verified, not deleted, is_active, publicly visible, at least one active room type.
- Full-text search across title, description, city, country using PostgreSQL tsvector.
- Location filters: city, country, geo radius using straight-line distance expression.
- Price range filters: min_price, max_price.
- Guest capacity filter: guests.
- Property type and listing type filters.
- Minimum rating filter.
- Sorting: price asc/desc, newest, relevance (by overall_rating).
- Pagination: page, per_page, pages, has_more.

Fallback to hardcoded data when DB search fails.

```mermaid
flowchart TD
Start(["Search Properties"]) --> BuildQuery["Build base query with filters"]
BuildQuery --> TextSearch{"Has query term?"}
TextSearch --> |Yes| TSVector["Apply full-text search"]
TextSearch --> |No| GeoFilter{"Has lat/lng/radius?"}
TSVector --> GeoFilter
GeoFilter --> |Yes| Radius["Apply distance <= radius_km"]
GeoFilter --> |No| PriceFilter{"Has price range?"}
Radius --> PriceFilter
PriceFilter --> |Yes| PriceRange["Apply min/max price"]
PriceFilter --> |No| GuestsFilter{"Has guests?"}
PriceRange --> GuestsFilter
GuestsFilter --> |Yes| Guests["Apply max_guests >= guests"]
GuestsFilter --> |No| TypeFilters{"Has property/listing type?"}
Guests --> TypeFilters
TypeFilters --> |Yes| Types["Apply property_type/listing_type"]
TypeFilters --> |No| RatingFilter{"Has min_rating?"}
Types --> RatingFilter
RatingFilter --> |Yes| MinRating["Apply overall_rating >= min_rating"]
RatingFilter --> |No| Sort["Apply sorting"]
MinRating --> Sort
Sort --> Paginate["Paginate results"]
Paginate --> Return(["Return results"])
```

**Diagram sources**
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)

**Section sources**
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)

### Pricing Configuration
Pricing fields on Property include:
- base_price_per_night (numeric), currency (ISO 3-letter), cleaning_fee, service_fee_pct.
- Additional pricing-related policies and booking modes are configured via related models and services (e.g., booking_policy, payment methods).
- Platform overrides can constrain deposit and pay-on-arrival policies.

**Section sources**
- [property.py:200-222](file://app/accommodation/models/property.py#L200-L222)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)

### Property Lifecycle States and Platform Overrides
Lifecycle states:
- Valid transitions enforced by ModerationService: draft, submitted, pending_review, under_review, approved, needs_information, published, active (legacy), suspended, archived, rejected.
- Approval sets is_verified and verification_status to verified, records verified_at/verified_by, and notifies owner.
- Publishing requires approved status and readiness checks.
- Suspension and archival are supported.

Platform overrides:
- PlatformBookingPolicyOverride stores minimum deposit percentage, maximum pay-on-arrival days, VIP verification requirement, and AFCON restrictions.

**Section sources**
- [moderation_service.py:20-47](file://app/accommodation/services/moderation_service.py#L20-L47)
- [moderation_service.py:132-200](file://app/accommodation/services/moderation_service.py#L132-L200)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)

### Examples of CRUD Operations, Document Uploads, and Host Management Workflows
- Property CRUD:
  - Create/Edit: Use PropertyForm to validate inputs; routes persist changes; status transitions apply via moderation actions.
  - Read: SearchService queries active, verified, visible properties with filters and pagination.
  - Delete: soft_delete sets is_deleted, archived status, and deactivates property.
- Document uploads:
  - Attach PropertyDocument to property or host; set document_type and status; verification workflow updates verified_at/verified_by and rejection_reason.
- Host management:
  - HostProfile/HostOrganisationProfile track onboarding steps, payout settings, tax compliance, and performance metrics.
  - Host can publish approved properties after readiness checks.

**Section sources**
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [property.py:488-517](file://app/accommodation/models/property.py#L488-L517)

## Dependency Analysis
Key dependencies:
- Routes depend on ModerationService, SearchService, and PropertyForm.
- Property depends on media service for unified photo handling and on availability/timezone utilities.
- SearchService depends on Property, RoomType, and GEO SQL expressions.
- ModerationService depends on Property and PropertyModerationHistory.

```mermaid
graph TB
Routes["Routes<br/>routes.py"] --> Moderation["ModerationService<br/>moderation_service.py"]
Routes --> Search["SearchService<br/>search_service.py"]
Routes --> Forms["PropertyForm<br/>forms.py"]
Moderation --> Property["Property<br/>property.py"]
Search --> Property
Forms --> Property
Property --> Availability["Availability<br/>availability.py"]
Property --> Documents["PropertyDocument<br/>property_document.py"]
Property --> Host["HostProfile<br/>host_profile.py"]
Property --> Platform["PlatformOverride<br/>platform_override.py"]
```

**Diagram sources**
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:14-200](file://app/accommodation/services/moderation_service.py#L14-L200)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)

**Section sources**
- [routes.py:120-199](file://app/accommodation/routes.py#L120-L199)
- [moderation_service.py:14-200](file://app/accommodation/services/moderation_service.py#L14-L200)
- [search_service.py:62-197](file://app/accommodation/services/search_service.py#L62-L197)
- [forms.py:40-200](file://app/accommodation/forms.py#L40-L200)
- [property.py:91-367](file://app/accommodation/models/property.py#L91-L367)
- [availability.py:38-215](file://app/accommodation/models/availability.py#L38-L215)
- [property_document.py:21-91](file://app/accommodation/models/property_document.py#L21-L91)
- [host_profile.py:17-137](file://app/accommodation/models/host_profile.py#L17-L137)
- [platform_override.py:10-38](file://app/accommodation/models/platform_override.py#L10-L38)

## Performance Considerations
- Search uses eager loading (selectinload) to avoid N+1 queries and leverages PostgreSQL full-text search and indexes for performance.
- Availability checks use efficient date comparisons and leverage property.local_today() for timezone-aware calculations.
- View count increments include retry logic for serialization errors to improve resilience.
- Denormalized metrics (overall_rating, total_reviews, total_bookings, views_last_24h) reduce read complexity.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Property cannot be published: Ensure status is 'approved' and readiness checks pass; review moderation notes and verification status.
- Search returns no results: Verify property status is 'active' or 'published', is_verified is true, is_deleted is false, is_active is true, is_publicly_visible is true, and at least one room type is active.
- Availability conflicts: Confirm BlockedDate entries are future-dated relative to property.local_today(); ensure AvailabilityRule day_of_week or date ranges match intended periods.
- Document verification stuck: Check PropertyDocument status and rejection_reason; update verified_at/verified_by upon approval.

**Section sources**
- [moderation_service.py:132-200](file://app/accommodation/services/moderation_service.py#L132-L200)
- [search_service.py:86-100](file://app/accommodation/services/search_service.py#L86-L100)
- [availability.py:88-95](file://app/accommodation/models/availability.py#L88-L95)
- [property_document.py:81-91](file://app/accommodation/models/property_document.py#L81-L91)

## Conclusion
The Property Management domain provides a robust foundation for creating, moderating, and publishing property listings. The Property model captures comprehensive listing data, while HostProfile and PropertyDocument support host operations and verification. Availability controls ensure accurate calendars, and search/filtering delivers OTA-grade discovery. Lifecycle states and platform overrides enforce governance, and the moderation service ensures consistent transitions and notifications. Together, these components enable scalable and compliant accommodation management.

[No sources needed since this section summarizes without analyzing specific files]