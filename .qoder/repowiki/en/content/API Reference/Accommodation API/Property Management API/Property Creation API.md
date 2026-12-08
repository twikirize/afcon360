# Property Creation API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [forms.py](file://app/accommodation/forms.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [property.py](file://app/accommodation/models/property.py)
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
This document provides comprehensive API documentation for creating accommodation listings through the property creation flow. It focuses on the host-facing listing creation endpoint and its supporting validation, authentication, business rules, and lifecycle transitions from draft to submission for moderation review. The goal is to help clients implement correct JSON payloads, handle errors, and understand required fields, data types, and constraints.

The implementation uses a Flask blueprint with form-based validation (WTForms), a service layer that persists properties, and model-level database constraints. Authentication is enforced via Flask-Login decorators, and role/capability checks are applied before allowing listing creation.

## Project Structure
Property creation is implemented across four primary layers:
- Routes: HTTP entry point, authentication, capability gating, and orchestration.
- Forms: Field definitions, validators, and choice population.
- Service: Business logic, normalization, persistence, and write-boundary enforcement.
- Models: Database schema, constraints, and ORM relationships.

```mermaid
graph TB
Client["Client"] --> Route["Accommodation Route<br/>POST /host/listings/create"]
Route --> Form["PropertyForm<br/>WTForms Validation"]
Route --> Service["HostService.create_property"]
Service --> Model["Property Model<br/>Constraints & Defaults"]
Model --> DB["Database"]
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)

## Core Components
- Route handler: Authenticates the user, enforces capability gates, validates form input, calls the service, and redirects after success or shows errors.
- Form definition: Declares all fields, validators, and default values used by the creation flow.
- Service method: Normalizes inputs, resolves timezone, constructs the Property entity, sets initial status, and persists it.
- Model: Defines columns, constraints, defaults, and validation hooks.

Key responsibilities:
- Authentication and authorization: `@login_required` and capability checks.
- Validation: WTForms field-level and route-level checks.
- Persistence: Service creates the Property row and related payment methods.
- Lifecycle: New properties start as pending review and inactive until approved/published.

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)

## Architecture Overview
The property creation flow follows a layered architecture:
- HTTP Layer: Receives requests, applies authentication, and delegates to the service.
- Validation Layer: WTForms validates incoming data and populates choices.
- Service Layer: Applies business rules, normalizes data, and persists entities.
- Data Layer: SQLAlchemy models enforce schema and constraints.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Accommodation Route"
participant Form as "PropertyForm"
participant Service as "HostService"
participant Model as "Property Model"
participant DB as "Database"
Client->>Route : POST /host/listings/create
Route->>Route : @login_required + capability checks
Route->>Form : validate_on_submit()
Form-->>Route : validated data
Route->>Service : create_property(data, owner_user_id/org_id)
Service->>Model : construct Property with defaults
Service->>DB : persist Property + payment methods
DB-->>Service : persisted entity
Service-->>Route : Property instance
Route-->>Client : 302 redirect to management page
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)

## Detailed Component Analysis

### Endpoint Definition and Behavior
- Method and path: POST /host/listings/create
- Authentication: Requires a logged-in user via Flask-Login.
- Capability gating:
  - Individual hosts must have the accommodation provider capability activated.
  - Organisation hosts must be eligible and have the accommodation provider capability activated.
- Form processing: Uses WTForms to validate and populate fields.
- Success behavior: Persists a new Property with status pending_review and inactive; notifies stakeholders; redirects to property management.
- Error handling: Rolls back on failure and displays an error message.

```mermaid
flowchart TD
Start(["Request Received"]) --> Auth["Authenticate User"]
Auth --> CapCheck{"Capability Activated?"}
CapCheck --> |No| RedirectDash["Redirect to Host Dashboard"]
CapCheck --> |Yes| Validate["Validate Form Fields"]
Validate --> Valid{"Valid?"}
Valid --> |No| ShowErrors["Show Validation Errors"]
Valid --> |Yes| Create["Create Property via Service"]
Create --> Persist["Persist to Database"]
Persist --> Notify["Notify Moderation Queue"]
Notify --> Success["Redirect to Management Page"]
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)

### Request Payload Schema
The following table documents the request payload fields accepted by the property creation flow. These correspond to the WTForm fields and service mapping.

- title
  - Type: string
  - Required: Yes
  - Constraints: Length between 3 and 200 characters
  - Notes: Used to generate a unique slug
- summary
  - Type: string
  - Required: No
  - Constraints: Maximum length 500 characters
- description
  - Type: string
  - Required: Yes
  - Constraints: Minimum length 30 characters
- property_type
  - Type: string (enum value)
  - Required: Yes
  - Allowed values: apartment, house, villa, lodge, hostel, hotel, guesthouse, boutique_hotel, resort
- listing_type
  - Type: string (enum value)
  - Required: Yes
  - Allowed values: entire_place, private_room, shared_room
- address_line1
  - Type: string
  - Required: Yes
  - Constraints: Length between 3 and 255 characters
- address_line2
  - Type: string
  - Required: No
  - Constraints: Maximum length 255 characters
- city
  - Type: string
  - Required: Yes
  - Constraints: Length between 2 and 100 characters
- state
  - Type: string
  - Required: No
  - Constraints: Maximum length 100 characters
- country
  - Type: string
  - Required: Yes
  - Constraints: ISO 2-letter code; normalized to uppercase
- timezone_name
  - Type: string
  - Required: No
  - Constraints: IANA timezone identifier; maximum length 64 characters
- postal_code
  - Type: string
  - Required: No
  - Constraints: Maximum length 20 characters
- base_price_per_night
  - Type: number (decimal)
  - Required: Yes
  - Constraints: Non-negative; stored with two decimal places
- currency
  - Type: string
  - Required: Yes
  - Constraints: ISO 3-letter code; normalized to uppercase
- cleaning_fee
  - Type: number (decimal)
  - Required: No
  - Constraints: Non-negative; stored with two decimal places
- service_fee_pct
  - Type: number (decimal)
  - Required: No
  - Constraints: Percentage between 0 and 100; stored with two decimal places
- max_guests
  - Type: integer
  - Required: Yes
  - Constraints: Between 1 and 50
- bedrooms
  - Type: integer
  - Required: No
  - Constraints: Between 0 and 25
- beds
  - Type: integer
  - Required: No
  - Constraints: Between 0 and 30
- bathrooms
  - Type: number (decimal)
  - Required: No
  - Constraints: Between 0 and 20; one decimal place
- min_stay_nights
  - Type: integer
  - Required: Yes
  - Constraints: Between 1 and 90
- max_stay_nights
  - Type: integer
  - Required: No
  - Constraints: Between 1 and 180
- cancellation_policy
  - Type: string (enum value)
  - Required: Yes
  - Allowed values: flexible, moderate, strict, super_strict
- check_in_time
  - Type: string
  - Required: No
  - Default: 14:00
- check_out_time
  - Type: string
  - Required: No
  - Default: 11:00
- booking_mode
  - Type: string
  - Required: Yes
  - Allowed values: instant, host_approval
- instant_book
  - Type: boolean
  - Required: No
- allow_pets
  - Type: boolean
  - Required: No
- allow_smoking
  - Type: boolean
  - Required: No
- allow_events
  - Type: boolean
  - Required: No
- house_rules
  - Type: string
  - Required: No
  - Constraints: Maximum length 2000 characters
- main_image
  - Type: string
  - Required: No
  - Constraints: URL string; maximum length 500 characters
- gallery_urls
  - Type: string
  - Required: No
  - Constraints: One URL per line; maximum length 4000 characters
- meta_title
  - Type: string
  - Required: No
  - Constraints: Maximum length 255 characters
- meta_description
  - Type: string
  - Required: No
  - Constraints: Maximum length 500 characters

Notes:
- Media uploads: The current creation flow accepts image URLs rather than binary uploads. Gallery images are parsed from newline-separated URLs.
- Timezone resolution: If coordinates or country change, the service resolves the authoritative IANA timezone.
- Currency normalization: Input currency codes are uppercased before persistence.

**Section sources**
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)
- [property.py:91-366](file://app/accommodation/models/property.py#L91-L366)

### Response Schemas and Status Codes
- Success:
  - Status: 302 Found
  - Location: Redirect to property management page
  - Body: HTML redirect response
- Validation errors:
  - Status: 200 OK (form rendering with errors)
  - Body: HTML form with validation messages
- Capability not activated:
  - Status: 302 Found
  - Location: Redirect to host dashboard
  - Body: Flash warning message
- Internal server error:
  - Status: 500 Internal Server Error
  - Body: Error details logged; user sees generic error flash

Clients should handle redirects and display flash messages appropriately. For programmatic integrations, wrap the call in a client-side redirect handler and surface errors to users.

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)

### Authentication and Role-Based Access Control
- Authentication:
  - The route requires a logged-in user via Flask-Login’s `@login_required`.
- Capability gating:
  - Individual hosts must have the accommodation provider capability activated.
  - Organisation hosts must be eligible and have the accommodation provider capability activated.
- Ownership and management:
  - After creation, only the owning user or organisation can manage the property.

These checks ensure that only authorized hosts can create listings and that organisational writes are gated at both the route and service boundaries.

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)

### Property Lifecycle: Draft to Submission for Moderation
- Initial state:
  - New properties are created with status pending_review and inactive.
- Moderation queue:
  - A notification is sent so moderators can review the listing.
- Publication:
  - Properties become publicly visible only after approval and publication by moderators or hosts when allowed.

```mermaid
stateDiagram-v2
[*] --> PendingReview : "Create Property"
PendingReview --> Approved : "Moderator Approves"
Approved --> Published : "Host Publishes"
Published --> Active : "System Activation"
Approved --> NeedsInformation : "Changes Requested"
PendingReview --> Suspended : "Moderator Rejects"
Suspended --> PendingReview : "Reinstate"
Published --> Archived : "Admin Archives"
Archived --> Draft : "Restore"
```

**Diagram sources**
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [routes.py:126-269](file://app/accommodation/routes.py#L126-L269)

**Section sources**
- [property.py:61-80](file://app/accommodation/models/property.py#L61-L80)
- [property.py:248-288](file://app/accommodation/models/property.py#L248-L288)
- [routes.py:126-269](file://app/accommodation/routes.py#L126-L269)

### Practical Client Implementation Examples
- JSON request payload example:
  - Include all required fields such as title, description, property_type, listing_type, address details, pricing configuration, and policies.
  - Optional fields include summary, state, postal_code, timezone_name, cleaning_fee, service_fee_pct, max_guests, bedrooms, beds, bathrooms, min/max stay nights, check-in/out times, booking_mode, boolean flags, house_rules, media URLs, and SEO metadata.
- Error handling patterns:
  - Handle 302 redirects to the host dashboard when capability is not activated.
  - Display validation errors returned by the form.
  - Surface generic server errors to users while logging detailed diagnostics.
- Response handling:
  - Follow redirects to the property management page.
  - Use flash messages to inform users about success or failures.

Example payload structure (conceptual):
- {
  - "title": "...",
  - "description": "...",
  - "property_type": "hotel",
  - "listing_type": "entire_place",
  - "address_line1": "...",
  - "city": "...",
  - "country": "UG",
  - "base_price_per_night": 120.00,
  - "currency": "USD",
  - "cancellation_policy": "moderate",
  - "booking_mode": "instant",
  - "max_guests": 2,
  - "min_stay_nights": 1,
  - "check_in_time": "14:00",
  - "check_out_time": "11:00",
  - "allow_pets": false,
  - "allow_smoking": false,
  - "allow_events": false,
  - "main_image": "https://example.com/image.jpg",
  - "gallery_urls": "https://example.com/gallery1.jpg\nhttps://example.com/gallery2.jpg"
  }

Note: The actual endpoint is a form-based route; clients should submit form-encoded data or use the provided UI flow. For programmatic access, adapt the payload to match the form fields.

**Section sources**
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)

## Dependency Analysis
The property creation flow depends on several modules and services:
- Flask-Login for authentication.
- WTForms for validation and choice population.
- Catalog service for property type, listing type, currency, and cancellation policy options.
- Identity service for eligibility checks.
- Provider participation service for capability activation checks.
- Notification service to alert moderation queues.
- Payment method configuration to initialize default payment methods.

```mermaid
graph TB
Route["Accommodation Route"] --> Login["Flask-Login"]
Route --> Form["WTForms PropertyForm"]
Route --> Catalog["Catalog Service"]
Route --> Identity["Identity Service"]
Route --> Participation["Provider Participation Service"]
Route --> Notification["Notification Service"]
Route --> Service["HostService"]
Service --> Model["Property Model"]
Service --> Payment["PaymentMethodConfig"]
```

**Diagram sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)

## Performance Considerations
- Form validation occurs server-side; keep payloads minimal and avoid unnecessary fields.
- Timezone resolution may involve external lookups; provide explicit timezone_name when possible to reduce computation.
- Image URLs are parsed and deduplicated; limit gallery size to improve performance.
- Avoid frequent retries on capability checks; cache capability status where appropriate.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Capability not activated:
  - Ensure the accommodation provider capability is activated for individual or organisation hosts.
- Validation errors:
  - Check field lengths, ranges, and enum values.
- Timezone mismatch:
  - Provide a valid IANA timezone or coordinates; the service will resolve the authoritative zone.
- Media URLs invalid:
  - Ensure URLs are accessible and follow the expected format.
- Redirect loops:
  - Verify capability checks and ownership permissions.

**Section sources**
- [routes.py:4941-5062](file://app/accommodation/routes.py#L4941-L5062)
- [forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [host_service.py:81-219](file://app/accommodation/services/host_service.py#L81-L219)

## Conclusion
The property creation API integrates authentication, capability gating, robust validation, and clear lifecycle transitions. Clients should submit complete and valid payloads, handle redirects and flash messages, and respect the moderation workflow. The layered design ensures security, consistency, and maintainability across the accommodation module.

[No sources needed since this section summarizes without analyzing specific files]