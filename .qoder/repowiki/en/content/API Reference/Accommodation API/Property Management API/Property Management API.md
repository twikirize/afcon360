# Property Management API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [forms.py](file://app/accommodation/forms.py)
- [property.py](file://app/accommodation/models/property.py)
- [moderation_service.py](file://app/accommodation/services/moderation_service.py)
- [availability_service.py](file://app/accommodation/services/availability_service.py)
- [pricing_service.py](file://app/accommodation/services/pricing_service.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [payment_policy_service.py](file://app/accommodation/services/payment_policy_service.py)
- [media_service.py](file://app/accommodation/services/media_service.py)
- [decorators.py](file://app/auth/decorators.py)
- [roles.py](file://app/auth/roles.py)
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
This document provides comprehensive API documentation for property management endpoints within the accommodation module. It covers HTTP methods, URL patterns, request and response schemas, authentication and role-based access control, validation rules, image handling, pricing configuration, availability settings, moderation workflows, and administrative operations. The goal is to enable clients to implement property CRUD operations, bulk updates, status transitions, and moderation actions safely and correctly.

## Project Structure
The accommodation module exposes a consolidated set of routes that handle:
- Public discovery and detail views
- Guest search, availability, checkout, and confirmation flows
- Host registration, listing editing, and policy configuration
- Moderator and admin moderation queues, approval/rejection, suspension, reinstatement, archiving, and restoration
- Administrative analytics, verification queue, and settings

```mermaid
graph TB
Client["Client"] --> Routes["Accommodation Routes<br/>app/accommodation/routes.py"]
Routes --> Auth["Auth Decorators<br/>require_role / require_moderator"]
Routes --> Moderation["ModerationService"]
Routes --> Availability["AvailabilityService"]
Routes --> Pricing["PricingService"]
Routes --> Booking["BookingService"]
Routes --> PaymentPolicy["PaymentPolicyService"]
Routes --> Media["MediaService"]
Routes --> Models["Property / Room / Booking Models"]
```

**Diagram sources**
- [routes.py:1-120](file://app/accommodation/routes.py#L1-L120)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

**Section sources**
- [routes.py:1-120](file://app/accommodation/routes.py#L1-L120)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)

## Core Components
- Property model and enums define property types, listing types, statuses, and visibility flags used across endpoints.
- ModerationService encapsulates approve, publish, reject, request changes, suspend, reinstate, archive, and restore actions with audit notes.
- AvailabilityService manages date-range checks, room-type availability, holds, and SLA extensions.
- PricingService computes totals, cleaning fees, service fees, and currency-aware amounts.
- BookingService creates bookings, confirms them, handles idempotency, and integrates payment events.
- PaymentPolicyService resolves allowed payment methods and timings per property and amount.
- MediaService provides original URLs for gallery images and fallbacks.

Key responsibilities:
- Validation and normalization of form data
- Authorization via decorators and ownership checks
- Business rule enforcement (availability, pricing, policies)
- Consistent error responses and flash messages for web flows

**Section sources**
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

## Architecture Overview
The accommodation routes layer orchestrates requests through services and models. Authentication and authorization are enforced by decorators. Moderation actions transition properties through workflow states. Availability and pricing are validated before booking creation. Payment options are resolved dynamically based on property configuration and guest context.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Accommodation Routes"
participant A as "AvailabilityService"
participant P as "PricingService"
participant B as "BookingService"
participant M as "ModerationService"
participant PM as "PaymentPolicyService"
C->>R : POST /api/checkout/payment-options?property_id&amount
R->>PM : get_allowed_options(property_id, amount)
PM-->>R : {allowed_methods, allowed_timings}
R-->>C : JSON response
C->>R : GET /api/availability?property_id&check_in&check_out&num_guests&num_rooms
R->>A : get_availability_cascade(...)
A-->>R : {room_types, alternatives}
R-->>C : JSON response
C->>R : POST /guest/checkout
R->>A : is_range_available(...)
R->>P : calculate_total(...)
R->>B : create_booking(...), confirm_booking(...)
R-->>C : Redirect to confirmation or pending approval
```

**Diagram sources**
- [routes.py:78-96](file://app/accommodation/routes.py#L78-L96)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

## Detailed Component Analysis

### Property Creation and Updates
- Admin edit route allows updating all property fields including title, summary, description, type, listing type, address, timezone, pricing, capacity, cancellation policy, check-in/out times, instant book, house rules, main image, gallery URLs, and meta fields.
- Location changes reset coordinates and recompute timezone; gallery URLs are normalized from newline-separated input.
- Form processing uses PropertyForm and catalog lookups for property types and cancellation policies.

Request/response schema highlights:
- Input: form fields mapped to property attributes; numeric fields validated; country upper-cased; timezone resolved explicitly or inferred.
- Output: redirect with flash success or error; database commit with rollback on failure.

Authentication and roles:
- Requires login and specific roles for admin edits.

Validation and error handling:
- Field-level validation via form; location change triggers coordinate reset; exceptions caught and rolled back.

Image handling:
- Main image and gallery URLs updated; media resolution occurs elsewhere during display.

Pricing configuration:
- Base price, cleaning fee, service fee percentage persisted; currency retained.

Availability settings:
- Min/max stay nights, check-in/out times stored; actual availability computed at runtime.

```mermaid
flowchart TD
Start(["Admin Edit Property"]) --> Load["Load Property and Form"]
Load --> Validate{"Form Valid?"}
Validate --> |No| ShowErrors["Render Errors"]
Validate --> |Yes| UpdateFields["Update Property Fields"]
UpdateFields --> LocationChanged{"Location Changed?"}
LocationChanged --> |Yes| ResetCoords["Reset Coordinates<br/>Resolve Timezone"]
LocationChanged --> |No| KeepTimezone["Keep Existing Timezone"]
ResetCoords --> Save["Commit Changes"]
KeepTimezone --> Save
Save --> Success["Flash Success and Redirect"]
Save --> Error["Rollback and Flash Error"]
```

**Diagram sources**
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)

**Section sources**
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)

### Moderation Workflows
Moderation endpoints support:
- Approve: mark property approved
- Publish: make property publicly visible after approval
- Reject: set status suspended with reason
- Request changes: return to draft or needs information
- Suspend: temporarily disable property
- Reinstate: move back to pending review
- Archive: soft-delete with reason and notes
- Restore: undo archive and return to draft

All actions require login and appropriate roles. Notes and reasons are captured for auditability.

```mermaid
stateDiagram-v2
[*] --> Draft
Draft --> Submitted : "Host submits"
Submitted --> UnderReview : "Moderator reviews"
UnderReview --> Approved : "Approve"
UnderReview --> NeedsInformation : "Request changes"
Approved --> Published : "Publish"
Published --> Suspended : "Suspend"
Suspended --> PendingReview : "Reinstate"
Published --> Archived : "Archive"
Archived --> Draft : "Restore"
```

**Diagram sources**
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)

**Section sources**
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)

### Guest Search and Availability
Public endpoints:
- Guest search page and JSON API accept city, dates, guests, rooms, and filters.
- Autocomplete returns city and property suggestions.
- Availability endpoint validates inputs, enforces public boundary, and returns room-type availability with alternatives.

Response includes success flag, error messages, and structured availability data. Rate limiting applies to JSON endpoints.

```mermaid
sequenceDiagram
participant G as "Guest Client"
participant R as "Routes"
participant S as "SearchService"
participant A as "AvailabilityService"
G->>R : GET /guest/api/search?city&check_in&check_out&guests&rooms
R->>S : search_properties(params)
S-->>R : properties list
R-->>G : JSON {success, properties, count}
G->>R : GET /api/availability?property_id&check_in&check_out&num_guests&num_rooms
R->>A : get_availability_cascade(...)
A-->>R : availability result
R-->>G : JSON {success, room_types, alternatives}
```

**Diagram sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)

**Section sources**
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)

### Checkout and Booking Lifecycle
Checkout flow performs extensive validation:
- Required fields: property_id, check_in, check_out
- Property existence and bookability checks
- Date validation against today and range constraints
- Room type selection and capacity validation
- Host resolution from owner_user_id or org primary contact
- Availability checks and room-type availability
- Payment method and timing validation against policy
- Hold creation, pricing calculation, payment processing, booking creation, confirmation, and notifications

Idempotency key prevents duplicate bookings. Policy snapshot captures cancellation rules at booking time. Payment ledger transitions reflect paid or pending states. Group and third-party bookings generate claim tokens and shared registration links.

```mermaid
flowchart TD
Enter(["POST /guest/checkout"]) --> ValidateRequired["Validate required fields"]
ValidateRequired --> PropertyCheck["Verify property exists and is bookable"]
PropertyCheck --> Dates["Validate dates and ranges"]
Dates --> RoomType["Validate room type and capacity"]
RoomType --> Availability["Check availability and room availability"]
Availability --> PaymentOptions["Resolve payment options and timing"]
PaymentOptions --> Hold["Create temporary hold"]
Hold --> Pricing["Calculate total pricing"]
Pricing --> Payment["Process payment if required"]
Payment --> CreateBooking["Create booking with idempotency key"]
CreateBooking --> Confirm["Confirm booking via policy evaluator"]
Confirm --> Notifications["Send notifications"]
Notifications --> Redirect["Redirect to confirmation or pending approval"]
```

**Diagram sources**
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

**Section sources**
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

### Administrative Operations
Administrative endpoints include:
- Properties listing with filters for workflow stage, verification status, visibility, property/listing type, missing info, and search query
- Toggle active/suspended status
- Verification queue with approve/reject actions
- Settings update for system configs
- Analytics dashboard aggregating revenue, booking breakdowns, property types, top cities, and counts

These endpoints require login and specific roles. Responses are primarily HTML templates with pagination and filter state.

**Section sources**
- [routes.py:809-915](file://app/accommodation/routes.py#L809-L915)
- [routes.py:919-993](file://app/accommodation/routes.py#L919-L993)
- [routes.py:996-1041](file://app/accommodation/routes.py#L996-L1041)
- [routes.py:579-709](file://app/accommodation/routes.py#L579-L709)

### Authentication and Role-Based Access Control
- Most protected routes use login_required and require_role decorators.
- Moderator-only routes enforce moderator capability.
- Ownership checks ensure hosts can only manage their own properties.
- Super admin bypasses ownership for certain admin operations.

Common roles:
- admin, moderator, owner, accommodation_admin, super_admin

Error responses:
- 403 Forbidden when authorization fails
- 404 Not Found for missing resources
- 400 Bad Request for invalid parameters
- 500 Internal Server Error for unexpected failures

**Section sources**
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

### Data Validation and Image Handling
- Form validation ensures required fields and correct types.
- Country codes are normalized; timezone resolution considers explicit input and location changes.
- Gallery URLs are split by newlines and stripped; legacy photo URLs are merged with media service results.
- Media service provides original URLs and categories; fallbacks prevent broken galleries.

**Section sources**
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [routes.py:1208-1381](file://app/accommodation/routes.py#L1208-L1381)

### Pricing Configuration and Availability Settings
- Base price, cleaning fee, service fee percentage, and currency are stored on the property.
- Min/max stay nights and check-in/out times influence availability and booking rules.
- PricingService calculates totals including fees and currency-aware amounts.
- AvailabilityService enforces date range validity, room-type capacity, and holds.

**Section sources**
- [routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

### Practical Client Implementation Examples
- Property CRUD: Use admin edit route to update fields; validate form data server-side; handle redirects and flash messages.
- Bulk updates: Leverage admin properties listing with filters; toggle active/suspended status via dedicated endpoint.
- Status transitions: Call moderation endpoints (approve, publish, reject, request changes, suspend, reinstate, archive, restore) with notes and reasons; respect role requirements.
- Availability checks: Query availability endpoint with property_id, check_in, check_out, num_guests, num_rooms; handle partial availability and alternatives.
- Checkout: Submit POST /guest/checkout with required fields; process payment options; handle pending approval and confirmation redirects.

[No sources needed since this section provides general guidance]

## Dependency Analysis
The accommodation routes depend on:
- Auth decorators for authorization
- ModerationService for workflow transitions
- AvailabilityService for date and room availability
- PricingService for cost calculations
- BookingService for booking lifecycle
- PaymentPolicyService for payment method resolution
- MediaService for image URLs
- Models for persistence

Potential circular dependencies are avoided by importing services lazily within route handlers where necessary.

```mermaid
graph TB
Routes["Accommodation Routes"] --> Auth["Auth Decorators"]
Routes --> Moderation["ModerationService"]
Routes --> Availability["AvailabilityService"]
Routes --> Pricing["PricingService"]
Routes --> Booking["BookingService"]
Routes --> PaymentPolicy["PaymentPolicyService"]
Routes --> Media["MediaService"]
Routes --> Models["Property / Room / Booking Models"]
```

**Diagram sources**
- [routes.py:1-120](file://app/accommodation/routes.py#L1-L120)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

**Section sources**
- [routes.py:1-120](file://app/accommodation/routes.py#L1-L120)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)

## Performance Considerations
- Rate limiting applied to search, availability, and checkout endpoints to protect backend resources.
- Lightweight view counting avoids heavy audit logging on high-traffic detail pages.
- Availability cascade returns partial availability and alternatives to reduce client retries.
- Database transactions wrap critical sections with rollback on errors.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid property_id or missing dates: Ensure required fields are present and valid; checkout validates and redirects with flash messages.
- Payment method not allowed: Verify payment options returned by payment policy service; ensure timing is supported.
- Availability conflicts: Check availability endpoint; adjust dates or room types; holds may be released on failures.
- Moderation action failures: Review notes and reasons; ensure roles permit the action; check logs for exceptions.

**Section sources**
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)

## Conclusion
The accommodation module provides a robust set of property management endpoints covering creation, updates, moderation, and administrative operations. Authentication and role-based access control ensure secure interactions. Availability and pricing validations protect business integrity. Clients should follow the documented request/response schemas and handle errors gracefully.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Endpoints Summary
- Payment options: GET /api/checkout/payment-options
- Availability: GET /api/availability
- Guest search: GET /guest/api/search
- Autocomplete: GET /guest/api/autocomplete
- Checkout: GET/POST /guest/checkout
- Moderation actions: POST /moderate/property/{id}/approve|publish|reject|request-changes|suspend|reinstate|archive|restore
- Admin properties: GET /admin/properties
- Toggle active/suspended: POST /admin/properties/{id}/toggle-active
- Verification approve/reject: POST /admin/verification/{id}/approve|reject
- Settings update: POST /admin/settings/update

**Section sources**
- [routes.py:78-96](file://app/accommodation/routes.py#L78-L96)
- [routes.py:1561-1608](file://app/accommodation/routes.py#L1561-L1608)
- [routes.py:1118-1143](file://app/accommodation/routes.py#L1118-L1143)
- [routes.py:1146-1189](file://app/accommodation/routes.py#L1146-L1189)
- [routes.py:1611-2673](file://app/accommodation/routes.py#L1611-L2673)
- [routes.py:120-270](file://app/accommodation/routes.py#L120-L270)
- [routes.py:809-915](file://app/accommodation/routes.py#L809-L915)
- [routes.py:996-1041](file://app/accommodation/routes.py#L996-L1041)