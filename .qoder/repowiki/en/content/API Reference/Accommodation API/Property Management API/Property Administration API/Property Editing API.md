# Property Editing API

<cite>
**Referenced Files in This Document**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/forms.py](file://app/accommodation/forms.py)
- [app/utils/location_timezone.py](file://app/utils/location_timezone.py)
- [app/audit/models.py](file://app/audit/models.py)
- [templates/accommodation/host/edit_listing.html](file://templates/accommodation/host/edit_listing.html)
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
This document provides comprehensive API documentation for the property editing endpoint that allows administrators and authorized accommodation roles to edit any property directly, bypassing ownership checks. It covers authentication and authorization requirements, form validation, field mapping, data transformation, timezone resolution, location change handling, coordinate reset behavior, image gallery processing, error handling, and audit trail considerations.

The primary endpoint is:
- `GET` / `POST` `/accommodation/admin/property/<property_id>/edit`
- Endpoint name: `admin_edit_property`

## Project Structure
The property editing workflow spans several modules:
- Route handler: `app/accommodation/routes.py`
- Form definition and validation rules: `app/accommodation/forms.py`
- Timezone and location resolution utility: `app/utils/location_timezone.py`
- Audit log model used across the platform: `app/audit/models.py`
- Edit listing template rendering context: `templates/accommodation/host/edit_listing.html`

```mermaid
graph TB
Client["Client Browser"] --> Route["admin_edit_property route<br/>app/accommodation/routes.py"]
Route --> Form["PropertyForm<br/>app/accommodation/forms.py"]
Route --> TZ["resolve_location_timezone<br/>app/utils/location_timezone.py"]
Route --> DB["Property database row"]
Route --> Template["edit_listing.html<br/>templates/accommodation/host/edit_listing.html"]
Route --> Audit["AuditLog model<br/>app/audit/models.py"]
```

**Diagram sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)
- [templates/accommodation/host/edit_listing.html:433-461](file://templates/accommodation/host/edit_listing.html#L433-L461)

**Section sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)
- [templates/accommodation/host/edit_listing.html:433-461](file://templates/accommodation/host/edit_listing.html#L433-L461)

## Core Components
- Endpoint: `admin_edit_property`
  - Path: `/accommodation/admin/property/<property_id>/edit`
  - Methods: `GET`, `POST`
  - Authentication: Required (`@login_required`)
  - Authorization: Requires one of the following roles: `admin`, `owner`, `accommodation_admin`
  - Behavior: Loads the target `Property` by ID and allows direct editing without ownership verification.

- Form: `PropertyForm`
  - Defines all editable fields, validators, defaults, and select choices.
  - Used to validate incoming POST data before applying updates.

- Timezone resolver: `resolve_location_timezone`
  - Resolves explicit IANA timezone first, then coordinates, then country default.
  - Raises validation errors when required inputs are missing or invalid.

- Audit model: `AuditLog`
  - Central immutable audit log schema with structured metadata.
  - The endpoint does not currently write audit entries; callers can integrate audit logging around the update transaction.

**Section sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)

## Architecture Overview
The endpoint follows a request-validation-update pattern:
1. Authenticate and authorize the caller.
2. Load the property record.
3. Populate the form on GET with existing values.
4. Validate submitted data on POST.
5. Compute whether location changed and resolve timezone accordingly.
6. Update property fields and persist changes.
7. Redirect back to the admin properties list on success.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "admin_edit_property"
participant Form as "PropertyForm"
participant TZ as "resolve_location_timezone"
participant DB as "Property Row"
participant Template as "edit_listing.html"
Client->>Route : GET /accommodation/admin/property/{id}/edit
Route->>DB : Load property by id
Route->>Form : Create and process with existing data
Route->>Template : Render edit form
Template-->>Client : HTML form
Client->>Route : POST updated form
Route->>Form : validate_on_submit()
alt Validation fails
Form-->>Route : Errors
Route->>Template : Re-render with errors
Template-->>Client : HTML with validation feedback
else Validation passes
Route->>TZ : Resolve timezone (explicit -> coords -> country)
TZ-->>Route : IANA timezone string
Route->>DB : Update fields and commit
Route-->>Client : Redirect to admin properties
end
```

**Diagram sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)
- [templates/accommodation/host/edit_listing.html:433-461](file://templates/accommodation/host/edit_listing.html#L433-L461)

## Detailed Component Analysis

### Endpoint: admin_edit_property
- Purpose: Allow authenticated users with `admin`, `owner`, or `accommodation_admin` roles to edit any property directly, bypassing ownership checks.
- Input:
  - URL parameter: `property_id`
  - Form fields: All fields defined in `PropertyForm`.
- Output:
  - On GET: Renders the edit form pre-populated with current property values.
  - On POST: Validates input, updates the property, and redirects to the admin properties page.
- Error handling:
  - If validation fails, re-renders the form with WTForms errors.
  - If an exception occurs during update, rolls back the session and flashes an error message.

Key behaviors:
- Bypasses ownership check for the loaded property.
- Updates explicitly listed fields only.
- Resets latitude and longitude when location changes.
- Resolves timezone using explicit IANA value, coordinates, or country default.
- Parses gallery URLs from newline-separated text into a list.
- Sets `updated_at` timestamp on successful save.

**Section sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)

### Form: PropertyForm
- Fields include:
  - Title, summary, description
  - Property type, listing type
  - Address line 1/2, city, state, country code, postal code
  - Timezone name (IANA), timezone confirmation hidden field
  - Base price per night, currency, cleaning fee, service fee percentage
  - Max guests, bedrooms, beds, bathrooms
  - Min/max stay nights
  - Cancellation policy
  - Check-in/check-out times
  - Booking mode, instant book legacy flag
  - Pets/smoking/events flags
  - House rules
  - Cover image URL
  - Gallery URLs (newline-separated)
  - SEO title and description
- Validators:
  - Required fields use `DataRequired`.
  - Length constraints apply to strings and text areas.
  - Numeric ranges enforced via `NumberRange`.
  - Select fields require valid choices populated at runtime.

Field constraints and business rules:
- Country code must be exactly two characters.
- Currency must be three characters.
- Service fee percentage must be between 0 and 100.
- Max guests must be between 1 and 50.
- Bedrooms/beds/bathrooms have upper bounds.
- Min stay nights required; max stay optional but bounded.
- Description requires minimum length.
- Title has minimum and maximum length.

Gallery processing:
- Input is newline-separated URLs.
- Server trims whitespace and filters empty lines.
- Stored as a list of cleaned URLs.

Timezone handling:
- Optional IANA timezone string validated through `require_iana_timezone`.
- When location changes, coordinates are cleared and timezone resolved from explicit value, coordinates, or country default.

**Section sources**
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)

### Timezone Resolution Logic
The endpoint uses `resolve_location_timezone` with the following precedence:
1. Explicit IANA timezone provided in the form.
2. WGS84 coordinates if both latitude and longitude are present.
3. Unambiguous country default where supported.

Behavior on location change:
- Compares old address tuple (address_line1, city, state, normalized country, postal_code) against new values.
- If changed:
  - Clears `latitude` and `longitude`.
  - Resolves timezone using explicit value, country, or raises a validation error if insufficient information.
- If unchanged:
  - Resolves timezone using explicit value (if provided), existing coordinates, or country default.

Validation errors:
- Missing or mismatched coordinates raise a validation error.
- Invalid IANA timezone names raise a validation error.
- Countries without a single unambiguous zone require explicit timezone or coordinates.

```mermaid
flowchart TD
Start(["Start"]) --> CheckExplicit["Check explicit IANA timezone"]
CheckExplicit --> |Present| UseExplicit["Use explicit IANA timezone"]
CheckExplicit --> |Absent| CheckCoords["Check latitude and longitude"]
CheckCoords --> |Both present| UseCoords["Resolve timezone from coordinates"]
CheckCoords --> |Missing or mismatched| ErrCoords["Raise validation error"]
UseCoords --> Done(["Return IANA timezone"])
UseExplicit --> Done
CheckCoords --> |Neither present| CheckCountry["Check country default"]
CheckCountry --> |Unambiguous| UseCountry["Use country default timezone"]
CheckCountry --> |Ambiguous or missing| ErrCountry["Raise validation error"]
UseCountry --> Done
```

**Diagram sources**
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)

**Section sources**
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)

### Data Transformation and Field Mapping
The endpoint maps form fields directly onto the property model:
- Text fields: title, summary, description, address_line1, address_line2, city, state, country, postal_code, meta_title
- Numeric fields: base_price_per_night, cleaning_fee, service_fee_pct, max_guests, bedrooms, beds, bathrooms, min_stay_nights, max_stay_nights
- Enum-like fields: property_type, listing_type, cancellation_policy, currency
- Boolean flags: instant_book, allow_pets, allow_smoking, allow_events
- Time fields: check_in_time, check_out_time
- Media fields: main_image, gallery (parsed from gallery_urls)
- Timestamp: updated_at set to current UTC time

Important notes:
- Only explicitly assigned fields are updated.
- Coordinates are reset when location changes.
- Timezone is recomputed based on the resolution logic.
- Gallery URLs are split by newline and trimmed.

**Section sources**
- [app/accommodation/routes.py:326-406](file://app/accommodation/routes.py#L326-L406)

### Authentication and Authorization
- Authentication:
  - The endpoint requires a logged-in user via `@login_required`.
- Authorization:
  - Requires one of the roles: `admin`, `owner`, `accommodation_admin`.
- Ownership check:
  - The endpoint intentionally bypasses ownership verification, allowing these roles to edit any property.

Security implications:
- Granting `admin`, `owner`, or `accommodation_admin` enables broad write access to properties.
- Ensure role assignment is tightly controlled.
- Consider adding audit logging around this endpoint for compliance.

**Section sources**
- [app/accommodation/routes.py:272-277](file://app/accommodation/routes.py#L272-L277)

### Example Workflows

#### Single Property Update Workflow
- Admin navigates to `/accommodation/admin/property/{id}/edit`.
- System renders the form with current values.
- Admin edits fields such as title, description, pricing, and timezone.
- On submit, the system validates input, resolves timezone, updates fields, commits changes, and redirects to the admin properties list.

#### Bulk Field Modifications
- While the endpoint handles one property at a time, bulk modifications can be achieved by iterating over multiple property IDs and invoking the same endpoint programmatically or via an admin tooling layer.
- Each invocation performs independent validation and persistence.

#### Validation Error Handling
- If required fields are missing or invalid, the form re-renders with WTForms error messages.
- Common errors include:
  - Missing title or description
  - Invalid country code length
  - Out-of-range numeric values
  - Invalid IANA timezone name
  - Missing coordinates when required

**Section sources**
- [app/accommodation/routes.py:284-425](file://app/accommodation/routes.py#L284-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)

### Image Gallery Processing
- Input format: Newline-separated URLs in the `gallery_urls` field.
- Processing:
  - Split by newline.
  - Trim whitespace.
  - Filter out empty lines.
  - Store as a list of cleaned URLs.
- Legacy support:
  - The template exposes `gallery_urls` for backward compatibility.

**Section sources**
- [app/accommodation/routes.py:396-396](file://app/accommodation/routes.py#L396-L396)
- [templates/accommodation/host/edit_listing.html:433-461](file://templates/accommodation/host/edit_listing.html#L433-L461)

### Coordinate Recalculation and Location Changes
- Location change detection compares the full address tuple including normalized country and postal code.
- On change:
  - Latitude and longitude are set to `None`.
  - Timezone is resolved using explicit IANA value, coordinates, or country default.
- On no change:
  - Timezone is resolved using explicit value (if provided), existing coordinates, or country default.

**Section sources**
- [app/accommodation/routes.py:328-375](file://app/accommodation/routes.py#L328-L375)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)

### Audit Trail Generation
- The central audit model is `AuditLog`, which stores structured metadata including action, resource type, resource id, user and organization references, and a JSON `meta` payload.
- The current endpoint does not automatically create audit entries.
- Recommended integration:
  - Wrap the update transaction with audit logging.
  - Record `action` as a property update event.
  - Include `changes` in `meta` to capture before/after field differences.
  - Capture `user_id`, `org_id`, `ip_address`, `user_agent`, and `device_id` from the request context.

```mermaid
classDiagram
class AuditLog {
+BigInteger user_id
+BigInteger org_id
+String action
+String resource_type
+String resource_id
+String ip_address
+String user_agent
+String device_id
+JSON meta
+log(user_id, action, resource_type, resource_id, meta, ip_address, user_agent, org_id, device_id, changes, db_session)
}
```

**Diagram sources**
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)

**Section sources**
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)

## Dependency Analysis
- Route depends on:
  - `PropertyForm` for validation and field definitions.
  - `resolve_location_timezone` for timezone computation.
  - Database session for persistence.
  - Template engine for rendering the edit form.
- Form depends on:
  - WTForms validators and Flask-WTF integration.
  - Catalog services for dynamic select choices.
- Timezone resolver depends on:
  - `timezonefinder` for coordinate-based lookup.
  - `require_iana_timezone` for strict IANA validation.

```mermaid
graph LR
Routes["routes.py"] --> Forms["forms.py"]
Routes --> TZ["location_timezone.py"]
Routes --> DB["Database Session"]
Routes --> Template["edit_listing.html"]
Forms --> Catalog["catalog_service"]
TZ --> TF["timezonefinder"]
TZ --> Policy["time_policy.require_iana_timezone"]
```

**Diagram sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)

**Section sources**
- [app/accommodation/routes.py:272-425](file://app/accommodation/routes.py#L272-L425)
- [app/accommodation/forms.py:40-223](file://app/accommodation/forms.py#L40-L223)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)

## Performance Considerations
- Validation is performed server-side using WTForms validators, which are efficient for typical form sizes.
- Timezone resolution may involve external lookups; cache results where appropriate to avoid repeated computations.
- Avoid unnecessary reads/writes by updating only changed fields.
- Consider batching bulk updates at a higher-level service to reduce transaction overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Validation errors:
  - Ensure required fields are present and within allowed ranges.
  - Verify country code is exactly two characters.
  - Confirm IANA timezone names are valid.
- Timezone resolution failures:
  - Provide an explicit IANA timezone when coordinates are missing or ambiguous.
  - Ensure both latitude and longitude are present when relying on coordinate-based resolution.
- Gallery parsing:
  - Use one URL per line.
  - Remove empty lines and trim whitespace.
- Permission errors:
  - Confirm the user has one of the required roles: `admin`, `owner`, `accommodation_admin`.
- Audit logging:
  - Integrate `AuditLog.log` around the update transaction to capture changes and actor context.

**Section sources**
- [app/accommodation/routes.py:326-406](file://app/accommodation/routes.py#L326-L406)
- [app/utils/location_timezone.py:111-151](file://app/utils/location_timezone.py#L111-L151)
- [app/audit/models.py:31-136](file://app/audit/models.py#L31-L136)

## Conclusion
The `admin_edit_property` endpoint provides a powerful mechanism for administrators and authorized accommodation roles to edit any property directly. It enforces robust form validation, applies clear business rules, handles timezone resolution safely, resets coordinates on location changes, and processes image galleries consistently. While it does not currently emit audit entries, integrating `AuditLog` around the update transaction will provide a complete compliance trail. Proper role management and careful configuration are essential due to the endpoint’s broad write capabilities.

[No sources needed since this section summarizes without analyzing specific files]