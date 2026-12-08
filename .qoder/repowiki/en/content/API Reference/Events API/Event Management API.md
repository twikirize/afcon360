# Event Management API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [api.py](file://app/events/api.py)
- [services.py](file://app/events/services.py)
- [models.py](file://app/events/models.py)
- [permissions.py](file://app/events/permissions.py)
- [decorators.py](file://app/auth/decorators.py)
- [context.py](file://app/auth/context.py)
- [endpoints.md](file://Readme's/endpoints.md)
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
This document provides comprehensive API documentation for event management endpoints. It covers HTTP methods, URL patterns, request and response schemas for creating, editing, listing, and managing the lifecycle of events. It also documents authentication and authorization requirements, input validation, error handling, rate limiting, security considerations, and practical client examples for CRUD operations, bulk management, and integration with the organizer dashboard.

The event module exposes both web routes and a small JSON API surface. The primary entry points are:
- Web routes under `/events/*` for dashboards, registration, and organizer actions.
- A JSON API prefix under `/api/events/*` for favorites and eligibility checks.
- Public read-only helpers such as `/events/<identifier>` and `/events/api/<identifier>/properties`.

Event creation requires an authenticated user. Editing is restricted to event owners or system administrators. Moderation actions (approve, reject, suspend, pause, resume, delete) require platform-level permissions.

## Project Structure
The event feature is implemented primarily under `app/events`:
- `routes.py` defines Flask routes for public pages, dashboards, organizer actions, registration, and moderation.
- `api.py` defines a small JSON API blueprint for favorites and organizer eligibility.
- `services.py` contains business logic for event creation, updates, status transitions, availability, and registrations.
- `models.py` defines database models for events, ticket types, and registrations.
- `permissions.py` implements role-based access control and ownership checks.
- `auth/decorators.py` provides reusable decorators for authentication, roles, and permissions.
- `auth/context.py` enforces active context requirements for hub and owner-scoped routes.

```mermaid
graph TB
Client["Client"]
Routes["Flask Routes<br/>app/events/routes.py"]
Api["JSON API Blueprint<br/>app/events/api.py"]
Service["EventService<br/>app/events/services.py"]
Models["Models<br/>app/events/models.py"]
Permissions["Permissions<br/>app/events/permissions.py"]
AuthDecorators["Auth Decorators<br/>app/auth/decorators.py"]
Context["Context Guards<br/>app/auth/context.py"]
Client --> Routes
Client --> Api
Routes --> Service
Routes --> Permissions
Routes --> Context
Api --> Service
Service --> Models
Routes --> AuthDecorators
```

**Diagram sources**
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [api.py:1-42](file://app/events/api.py#L1-L42)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1021-1058](file://app/auth/context.py#L1021-L1058)

**Section sources**
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [api.py:1-42](file://app/events/api.py#L1-L42)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1021-1058](file://app/auth/context.py#L1021-L1058)

## Core Components
- Event routes handle public listing, landing pages, organizer dashboards, registration, and moderation actions.
- JSON API blueprint handles favorites toggling and organizer eligibility checks.
- EventService encapsulates business rules for event creation, updates, status transitions, availability snapshots, and registration gating.
- Models define Event, TicketType, and EventRegistration with constraints, indexes, and relationships.
- Permissions implement role-based access control and ownership checks across platform, organization, and event scopes.
- Auth decorators provide login_required, require_fresh_user, and other guards used by routes.

Key responsibilities:
- Input validation and sanitization occur at route boundaries and within services.
- Rate limiting is applied on create_event via Redis-backed limiter.
- Authentication uses Flask-Login; sensitive routes use require_fresh_user.
- Authorization uses permissions.py helpers and auth decorators.

**Section sources**
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [api.py:1-42](file://app/events/api.py#L1-L42)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)

## Architecture Overview
The event management architecture follows a layered pattern:
- Presentation layer: Flask routes render templates or return JSON responses.
- Service layer: EventService performs business logic, transactional operations, and integrates with trust and moderation systems.
- Data layer: SQLAlchemy models persist events, tickets, and registrations.
- Security layer: Auth decorators enforce authentication; permissions.py enforces authorization; context guards enforce active context.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes"
participant Service as "EventService"
participant DB as "Database"
participant Cache as "Redis"
Client->>Routes : POST /events/create
Routes->>Routes : Validate required fields
Routes->>Cache : Rate limit check
Routes->>Service : create_event(data, user_id)
Service->>DB : Insert Event + TicketTypes
Service-->>Routes : {event, error}
Routes-->>Client : JSON success or error
```

**Diagram sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [services.py:719-800](file://app/events/services.py#L719-L800)

## Detailed Component Analysis

### Create Event
- Method: POST
- URL: `/events/create`
- Authentication: Required (`@login_required`)
- Authorization: Any authenticated user can create; auto-publishing depends on trust level and settings.
- Request body supports both JSON and form data. For form data, ticket tiers are provided as arrays: `tier_name[]`, `tier_price[]`, `tier_capacity[]`.
- Required fields: `name`, `city`, `start_date`. Optional fields include `description`, `category`, `country`, `venue`, `timezone_name`, `end_date`, `registration_required`, `registration_opens_at`, `registration_closes_at`, `currency`, `website`, `contact_email`, `contact_phone`, `metadata`, and ticket tiers.
- Response:
  - Success: JSON `{ "success": true, "redirect": "/events/my-events", "message": "Event created successfully!" }`
  - Validation error: JSON `{ "success": false, "error": "Missing required field: <field>" }` with 400
  - Rate limited: JSON `{ "success": false, "error": "Too many requests. Please try again later." }` with 429
  - Internal error: JSON `{ "success": false, "error": "Internal server error" }` with 500

```mermaid
flowchart TD
Start(["POST /events/create"]) --> CheckAuth["Authenticated?"]
CheckAuth --> |No| Redirect["Redirect to login"]
CheckAuth --> |Yes| RateLimit["Redis rate limit check"]
RateLimit --> |Blocked| Return429["Return 429 Too Many Requests"]
RateLimit --> |Allowed| ParseData["Parse JSON or form data"]
ParseData --> ValidateFields["Validate name, city, start_date"]
ValidateFields --> |Invalid| Return400["Return 400 Missing Field"]
ValidateFields --> |Valid| CallService["Call EventService.create_event"]
CallService --> Persist["Persist Event + TicketTypes"]
Persist --> ReturnSuccess["Return 200 JSON success"]
```

**Diagram sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [services.py:719-800](file://app/events/services.py#L719-L800)

**Section sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [services.py:719-800](file://app/events/services.py#L719-L800)

### Edit Event
- Method: GET/POST
- URL: `/events/<identifier>/edit`
- Authentication: Required (`@login_required`)
- Authorization: Event owner or system administrator.
- Request body: JSON object with editable fields including `name`, `description`, `category`, `city`, `country`, `venue`, `timezone_name`, `timezone_name_confirmed`, `start_date`, `end_date`, `registration_required`, `registration_opens_at`, `registration_closes_at`, `currency`, `website`, `contact_email`, `contact_phone`, `metadata`, and ticket tier updates.
- Response:
  - Success: JSON `{ "success": true, "redirect": "/events/my-events" }`
  - Unauthorized: Flash message and redirect to `/events/my-events`
  - Error: JSON `{ "success": false, "error": "<message>" }` with 400 or 500

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Flask Routes"
participant Service as "EventService"
participant DB as "Database"
Client->>Routes : POST /events/<identifier>/edit
Routes->>Routes : Check owner/admin
Routes->>Service : update_event(identifier, data, user_id)
Service->>DB : Update Event fields + Timezone
Service-->>Routes : {success, error}
Routes-->>Client : JSON success or error
```

**Diagram sources**
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [services.py:944-1045](file://app/events/services.py#L944-L1045)

**Section sources**
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [services.py:944-1045](file://app/events/services.py#L944-L1045)

### List Events
- Method: GET
- URL: `/events/`
- Authentication: Not required for public listing; returns published events.
- Query parameters: `_pane=1` renders a fragment for the unified dashboard pane.
- Response: HTML template rendering a list of published events.

**Section sources**
- [routes.py:129-137](file://app/events/routes.py#L129-L137)
- [services.py:522-532](file://app/events/services.py#L522-L532)

### Get Event by Public ID
- Method: GET
- URL: `/events/api/event/<public_id>`
- Authentication: Not required.
- Response: JSON representation of the event via `EventService._event_to_dict`. Returns 404 if not found.

**Section sources**
- [routes.py:180-186](file://app/events/routes.py#L180-L186)

### Toggle Favorite
- Method: POST
- URL: `/api/events/<public_id>/toggle-favorite`
- Authentication: Required (`@login_required`)
- Response:
  - Success: JSON `{ "success": true, "event_id": "<public_id>", "favorited": true/false, "favorite_count": N }`
  - Not found: JSON `{ "success": false, "error": "Event not found" }` with 404
  - Bad request: JSON `{ "success": false, "error": "<message>" }` with 400

**Section sources**
- [api.py:17-34](file://app/events/api.py#L17-L34)
- [services.py:540-572](file://app/events/services.py#L540-L572)

### Organizer Eligibility
- Method: GET
- URL: `/api/events/become-organizer/eligibility`
- Authentication: Required (`@login_required`)
- Response: JSON `{ "success": true, ... }` with eligibility details from `EventService.check_organizer_eligibility`.

**Section sources**
- [api.py:37-42](file://app/events/api.py#L37-L42)

### Registration
- Method: GET/POST
- URL: `/events/<identifier>/register`
- Authentication: Required (`@login_required`, `@require_fresh_user`)
- Authorization: Depends on event availability and registration gates.
- Request body: Supports JSON or form data. Includes `ticket_type_id`, `booking_type` (self/group), group attendees data, and attendee details.
- Response:
  - Success: JSON or redirect based on content type.
  - Expired: JSON `{ "success": false, "error": "Event registration closed..." }` with 410
  - Already registered: JSON `{ "success": false, "error": "You are already registered for this event" }` with 409
  - Invalid booking type: JSON `{ "success": false, "error": "Invalid booking_type: ..." }` with 400
  - Group size exceeded: JSON `{ "success": false, "error": "Groups larger than N must use bulk upload..." }` with 400

```mermaid
flowchart TD
Start(["POST /events/<identifier>/register"]) --> Auth["Require fresh user"]
Auth --> GateCheck["EventService._registration_gate_error"]
GateCheck --> |Closed| Return410["Return 410 Closed"]
GateCheck --> |Open| ParseBooking["Parse booking_type and attendees"]
ParseBooking --> SelfReg{"Self registration?"}
SelfReg --> |Yes| CheckDup["Check duplicate registration"]
CheckDup --> |Exists| Return409["Return 409 Already Registered"]
CheckDup --> |New| CreateReg["Create registration"]
SelfReg --> |No| GroupReg["Handle group registration"]
GroupReg --> SizeCheck{"Group size <= MAX_INLINE_GROUP_SIZE?"}
SizeCheck --> |No| Return400["Return 400 Bulk Upload Required"]
SizeCheck --> |Yes| CreateRegs["Create multiple registrations"]
CreateReg --> ReturnSuccess["Return success"]
CreateRegs --> ReturnSuccess
```

**Diagram sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:448-460](file://app/events/services.py#L448-L460)

**Section sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:448-460](file://app/events/services.py#L448-L460)

### Moderation Actions
- Approve: `POST /events/<identifier>/approve`
- Reject: `POST /events/<identifier>/reject`
- Suspend: `POST /events/<identifier>/suspend`
- Pause: `POST /events/<identifier>/pause`
- Resume: `POST /events/<identifier>/resume`
- Delete: `POST /events/<identifier>/delete`

These actions require platform-level permissions as defined in `permissions.py` and enforced by service logic in `EventService.change_event_status`. Responses follow standard JSON patterns with success or error messages.

**Section sources**
- [routes.py:1352-1540](file://app/events/routes.py#L1352-L1540)
- [services.py:574-680](file://app/events/services.py#L574-L680)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)

## Dependency Analysis
The event module depends on:
- Flask-Login for authentication.
- SQLAlchemy models for persistence.
- Redis for rate limiting and idempotency.
- Auth decorators for role and permission enforcement.
- Context guards for hub and owner-scoped routes.

```mermaid
graph LR
Routes["routes.py"] --> Services["services.py"]
Routes --> Permissions["permissions.py"]
Routes --> AuthDecorators["auth/decorators.py"]
Routes --> Context["auth/context.py"]
Services --> Models["models.py"]
Services --> Redis["Redis"]
```

**Diagram sources**
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1021-1058](file://app/auth/context.py#L1021-L1058)

**Section sources**
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [decorators.py:1-800](file://app/auth/decorators.py#L1-L800)
- [context.py:1021-1058](file://app/auth/context.py#L1021-L1058)

## Performance Considerations
- Availability snapshot caching: EventService caches registration availability in Redis with singleflight to prevent cache stampedes.
- Database indexes: Event and registration models include performance indexes for common queries.
- Transaction isolation: EventService uses nested transactions with configurable isolation levels for critical operations.
- Rate limiting: Redis-backed limiter prevents abuse on create_event.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing required fields: Ensure `name`, `city`, and `start_date` are present in create requests.
- Rate limiting: If receiving 429, reduce request frequency or implement retry with backoff.
- Unauthorized edits: Verify the current user is the event owner or has admin privileges.
- Registration closed: Check event status, registration deadlines, and ticket availability.
- Group size limits: Use bulk upload for groups larger than the inline limit.

**Section sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [services.py:448-460](file://app/events/services.py#L448-L460)

## Conclusion
The Event Management API provides a robust set of endpoints for creating, editing, listing, and managing event lifecycles. It enforces strong authentication and authorization through role-based controls and ownership checks. Input validation, rate limiting, and caching ensure reliability and performance. Clients should adhere to the documented request/response schemas and handle errors appropriately for a smooth integration experience.

[No sources needed since this section summarizes without analyzing specific files]