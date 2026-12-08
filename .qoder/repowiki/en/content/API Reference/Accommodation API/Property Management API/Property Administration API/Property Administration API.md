# Property Administration API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [accommodation_admin.py](file://app/admin/route_modules/accommodation_admin.py)
- [native_booking_service.py](file://app/accommodation/services/native_booking_service.py)
- [readiness_service.py](file://app/accommodation/services/readiness_service.py)
- [trust_service.py](file://app/accommodation/services/trust_service.py)
- [routes_ultimate.py](file://app/admin/routes_ultimate.py)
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
This document provides comprehensive API documentation for property administration endpoints focused on accommodation listings. It covers administrative operations including viewing all properties, filtering by status and visibility, verification queue management, approval/rejection workflows, activation/suspension toggles, booking browsing, settings access, and analytics redirections. It also documents authentication requirements, authorization levels, search and pagination behavior, and practical examples for administrative workflows and reporting queries. Where applicable, it references related services that support compliance checks and trust scoring.

## Project Structure
The property administration functionality is primarily implemented under the accommodation blueprint with additional compatibility redirects under the admin route modules. Key files include:
- Accommodation routes defining admin pages and actions
- Admin compatibility module providing legacy URL redirects to canonical endpoints
- Services supporting search, readiness/completeness, and trust scoring

```mermaid
graph TB
subgraph "Accommodation Module"
A["app/accommodation/routes.py"]
B["app/accommodation/services/native_booking_service.py"]
C["app/accommodation/services/readiness_service.py"]
D["app/accommodation/services/trust_service.py"]
end
subgraph "Admin Compatibility Layer"
E["app/admin/route_modules/accommodation_admin.py"]
F["app/admin/routes_ultimate.py"]
end
A --> B
A --> C
A --> D
E --> A
F -. "User management (not property)" .- A
```

**Diagram sources**
- [routes.py:712-919](file://app/accommodation/routes.py#L712-L919)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)
- [native_booking_service.py:170-204](file://app/accommodation/services/native_booking_service.py#L170-L204)
- [readiness_service.py:62-130](file://app/accommodation/services/readiness_service.py#L62-L130)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)
- [routes_ultimate.py:1-200](file://app/admin/routes_ultimate.py#L1-L200)

**Section sources**
- [routes.py:712-919](file://app/accommodation/routes.py#L712-L919)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)

## Core Components
- Verification Queue: Lists pending, verified, and rejected properties with counts and pagination. Supports approve and reject actions.
- Properties Management: Browse all non-deleted properties with filters for workflow stage, verification status, visibility, property type, listing type, missing info, and text search. Includes pagination.
- Toggle Active/Suspended: Activate or suspend a property with immediate status updates.
- Bookings Management: Browse bookings with status filters and search; includes detail view with ownership checks.
- Settings Access: Platform-level accommodation settings retrieval.
- Analytics Redirects: Legacy admin URLs redirect to canonical analytics and settings pages.

Authentication and Authorization:
- Most endpoints require login and specific roles such as admin, owner, accommodation_admin, moderator, or super_admin depending on the action.
- Booking detail enforces ownership checks via identity service before rendering.

Search and Pagination:
- Properties page supports multi-field search across title, city, country.
- Pagination uses query parameters with default per-page sizes.

Export Functionality:
- No explicit export endpoints are defined in the referenced property administration routes. Export-related UI elements exist elsewhere but are not part of these property admin endpoints.

Practical Examples:
- Filter properties by verification status and visibility, then paginate results.
- Approve or reject a property from the verification queue.
- Toggle a property’s active state.
- Browse bookings filtered by status and search terms.

**Section sources**
- [routes.py:712-919](file://app/accommodation/routes.py#L712-L919)
- [routes.py:919-1009](file://app/accommodation/routes.py#L919-L1009)

## Architecture Overview
The property administration architecture centers around Flask blueprints and decorators for role-based access control. The accommodation blueprint exposes admin endpoints for verification, properties, bookings, and settings. A compatibility layer under admin route modules redirects legacy URLs to canonical endpoints. Services provide supporting logic for search, completeness scoring, and trust signals.

```mermaid
sequenceDiagram
participant Client as "Admin Client"
participant Routes as "Accommodation Routes"
participant DB as "Property/Booking Models"
participant Service as "Readiness/Trust Services"
Client->>Routes : GET /admin/verification?status=pending_review&page=1
Routes->>DB : Query properties with filters and pagination
DB-->>Routes : Paginated properties + counts
Routes-->>Client : Render verification page
Client->>Routes : POST /admin/verification/{id}/approve
Routes->>DB : Update property status, verification fields
DB-->>Routes : Commit success/failure
Routes-->>Client : Redirect to verification page
Client->>Routes : GET /admin/properties?q=&workflow_stage=all&...
Routes->>DB : Build complex filter query
DB-->>Routes : Paginated properties
Routes-->>Client : Render properties page
Client->>Routes : POST /admin/properties/{id}/toggle-active
Routes->>DB : Toggle status and is_active flag
DB-->>Routes : Commit result
Routes-->>Client : Redirect to properties page
```

**Diagram sources**
- [routes.py:712-919](file://app/accommodation/routes.py#L712-L919)

## Detailed Component Analysis

### Verification Queue Endpoints
- GET /admin/verification
  - Purpose: List properties filtered by status (pending_review, verified, rejected) with counts and pagination.
  - Authentication: Requires login and roles admin, owner, accommodation_admin, or moderator.
  - Filters: status (query param), page (pagination).
  - Response: Renders verification template with paginated properties and counts.

- POST /admin/verification/{property_id}/approve
  - Purpose: Approve a property, set status to active, mark verified, update timestamps and verifier ID.
  - Authentication: Requires login and roles admin, owner, accommodation_admin, or moderator.
  - Behavior: Updates verification fields and commits transaction; redirects back to verification page.

- POST /admin/verification/{property_id}/reject
  - Purpose: Reject a property with a reason, set status to suspended, mark verification_status rejected, store notes.
  - Authentication: Requires login and roles admin, owner, accommodation_admin, or moderator.
  - Behavior: Updates rejection fields and commits transaction; redirects back to verification page.

```mermaid
flowchart TD
Start(["Verification Action"]) --> LoadProp["Load Property by ID"]
LoadProp --> Decision{"Action Type"}
Decision --> |Approve| SetActive["Set status=active<br/>is_verified=True<br/>verification_status=verified<br/>timestamps+verifier"]
Decision --> |Reject| SetSuspended["Set status=suspended<br/>is_active=False<br/>verification_status=rejected<br/>notes=reason"]
SetActive --> Commit["Commit Transaction"]
SetSuspended --> Commit
Commit --> Redirect["Redirect to Verification Page"]
```

**Diagram sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)

**Section sources**
- [routes.py:712-806](file://app/accommodation/routes.py#L712-L806)

### Properties Management Endpoints
- GET /admin/properties
  - Purpose: Browse all non-deleted properties with rich filters and search.
  - Authentication: Requires login and roles admin, owner, accommodation_admin, or moderator.
  - Filters:
    - workflow_stage: filter by property status
    - verification_status: filter by verification status
    - visibility: filter by visibility
    - property_type: filter by property type
    - listing_type: filter by listing type
    - missing_info: special filters for no_photos, no_pricing, no_rooms, no_kyc
    - q: text search across title, city, country
  - Pagination: page parameter with per_page=25.
  - Response: Renders properties template with filters and options.

- POST /admin/properties/{property_id}/toggle-active
  - Purpose: Activate or suspend a property.
  - Authentication: Requires login and roles admin, owner, or accommodation_admin.
  - Behavior: Toggles status between active/suspended and sets is_active accordingly; commits transaction; redirects to properties page.

```mermaid
flowchart TD
Start(["Properties Query"]) --> BuildQ["Build base query (non-deleted)"]
BuildQ --> ApplyFilters{"Apply optional filters"}
ApplyFilters --> Workflow["workflow_stage"]
ApplyFilters --> Verification["verification_status"]
ApplyFilters --> Visibility["visibility"]
ApplyFilters --> PType["property_type"]
ApplyFilters --> LType["listing_type"]
ApplyFilters --> Missing["missing_info"]
ApplyFilters --> Search["q (title/city/country)"]
ApplyFilters --> Paginate["paginate(page, per_page=25)"]
Paginate --> Render["Render properties template"]
```

**Diagram sources**
- [routes.py:810-915](file://app/accommodation/routes.py#L810-L915)

**Section sources**
- [routes.py:810-915](file://app/accommodation/routes.py#L810-L915)

### Bookings Management Endpoints
- GET /admin/bookings
  - Purpose: Browse all accommodation bookings with status filters and search.
  - Authentication: Requires login and roles admin, owner, or accommodation_admin.
  - Filters:
    - status: multiple selection (all included)
    - q: search across booking_reference, guest_name, guest_email
  - Pagination: page parameter with per_page=25.
  - Response: Renders bookings template with status counts.

- GET /admin/booking/{booking_id}
  - Purpose: Admin view of a single booking with full details and audit log.
  - Authentication: Requires login and roles admin, owner, accommodation_admin, or super_admin.
  - Authorization: Enforces ownership check via identity service; aborts with 403 if unauthorized.
  - Response: Renders booking detail template with commission and property data.

```mermaid
sequenceDiagram
participant Admin as "Admin Client"
participant Routes as "Accommodation Routes"
participant Identity as "IdentityService"
participant DB as "Booking/Property Models"
Admin->>Routes : GET /admin/booking/{id}
Routes->>DB : Load booking and property
Routes->>Identity : can_manage_property(user, owner_user_id, owner_org_id)
Identity-->>Routes : true/false
alt Authorized
Routes->>DB : Load commission and property data
Routes-->>Admin : Render booking detail
else Unauthorized
Routes-->>Admin : 403 Forbidden
end
```

**Diagram sources**
- [routes.py:919-993](file://app/accommodation/routes.py#L919-L993)

**Section sources**
- [routes.py:919-993](file://app/accommodation/routes.py#L919-L993)

### Settings and Analytics Redirects
- GET /admin/settings
  - Purpose: Retrieve platform-level accommodation settings keyed by system config.
  - Authentication: Requires login and roles admin, owner, or accommodation_admin.
  - Behavior: Queries SystemConfig entries with key prefix accommodation_.

- Legacy Admin Redirects (compatibility layer)
  - Endpoints under /accommodation-admin/* redirect to canonical accommodation endpoints for dashboard, properties, verification, bookings, reviews, analytics, settings, pricing.
  - Authentication: Requires login and role accommodation_admin.
  - Behavior: Simple redirects without business logic.

**Section sources**
- [routes.py:996-1009](file://app/accommodation/routes.py#L996-L1009)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)

### Compliance and Trust Support
- Readiness Service
  - Provides completeness scoring for properties based on address, photos, pricing, capacity, policies, status, room types, and room configuration.
  - Useful for compliance checks and generating actionable feedback for hosts.

- Trust Service
  - Computes trust scores using identity signals (email, phone, KYC, address) and property signals (main image, etc.).
  - Supports moderation and risk assessment workflows.

These services are invoked indirectly through admin workflows and templates rather than direct API endpoints in the referenced routes.

**Section sources**
- [readiness_service.py:62-130](file://app/accommodation/services/readiness_service.py#L62-L130)
- [trust_service.py:27-58](file://app/accommodation/services/trust_service.py#L27-L58)

## Dependency Analysis
The property administration endpoints depend on:
- SQLAlchemy models for Property and AccommodationBooking
- Role-based decorators for authorization
- Identity service for ownership checks on booking details
- SystemConfig for settings retrieval
- Compatibility redirects mapping legacy URLs to canonical endpoints

```mermaid
graph TB
R["Accommodation Routes"] --> M1["Property Model"]
R --> M2["AccommodationBooking Model"]
R --> S1["SystemConfig"]
R --> I["IdentityService"]
R --> D["Role Decorators"]
C["Compatibility Redirects"] --> R
```

**Diagram sources**
- [routes.py:712-993](file://app/accommodation/routes.py#L712-L993)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)

**Section sources**
- [routes.py:712-993](file://app/accommodation/routes.py#L712-L993)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)

## Performance Considerations
- Pagination: All list endpoints use pagination to limit memory usage and improve response times. Default per_page values are 20–25 depending on endpoint.
- Filtering: Complex filters are applied at the database level using SQLAlchemy queries to minimize client-side processing.
- Caching: Verification page sets Cache-Control headers to reduce repeated server load during review sessions.
- Ownership Checks: Booking detail performs identity checks before rendering; ensure efficient lookup paths for owner relationships.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Approval/Rejection Failures
  - Symptom: Flash messages indicating failure to approve or reject.
  - Cause: Database commit exceptions or invalid property states.
  - Resolution: Check logs for exceptions; verify property exists and has required fields; retry action.

- Toggle Active/Suspended Errors
  - Symptom: Flash message “Could not update property status.”
  - Cause: Transaction rollback due to constraint violations or concurrency issues.
  - Resolution: Inspect property constraints; ensure user has required roles; retry after resolving conflicts.

- Booking Detail 403
  - Symptom: Forbidden when accessing booking detail.
  - Cause: Ownership check failed; user lacks required roles or does not own the property.
  - Resolution: Confirm user roles and ownership; escalate to super_admin if necessary.

- Legacy Redirects Not Working
  - Symptom: Requests to /accommodation-admin/* do not reach intended pages.
  - Cause: Blueprint registration or URL mismatches.
  - Resolution: Verify compatibility module imports and redirects; ensure canonical endpoints are registered.

**Section sources**
- [routes.py:762-806](file://app/accommodation/routes.py#L762-L806)
- [routes.py:894-915](file://app/accommodation/routes.py#L894-L915)
- [routes.py:969-993](file://app/accommodation/routes.py#L969-L993)
- [accommodation_admin.py:22-147](file://app/admin/route_modules/accommodation_admin.py#L22-L147)

## Conclusion
The property administration API provides robust endpoints for managing accommodation listings, including verification workflows, property browsing with advanced filters, activation/suspension toggles, booking management, and settings access. Authentication and authorization are enforced via role-based decorators, with ownership checks for sensitive operations. While export functionality is not exposed in these endpoints, the system supports comprehensive search, filtering, and pagination suitable for administrative tasks. Related services enhance compliance and trust assessments, ensuring a secure and auditable environment for property administration.

[No sources needed since this section summarizes without analyzing specific files]