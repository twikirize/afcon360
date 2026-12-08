# Domain Boundaries & Module Architecture

<cite>
**Referenced Files in This Document**
- [app/__init__.py](file://app/__init__.py)
- [app/config.py](file://app/config.py)
- [app/utils/module_toggle_service.py](file://app/utils/module_toggle_service.py)
- [app/utils/module_switch.py](file://app/utils/module_switch.py)
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_state_machine.py](file://app/accommodation/state_machine/booking_state_machine.py)
- [app/transport/routes.py](file://app/transport/routes.py)
- [app/transport/models.py](file://app/transport/models.py)
- [app/transport/services/matching_service.py](file://app/transport/services/matching_service.py)
- [app/transport/services/tracking_service.py](file://app/transport/services/tracking_service.py)
- [app/events/routes.py](file://app/events/routes.py)
- [app/events/models.py](file://app/events/models.py)
- [app/events/services.py](file://app/events/services.py)
- [app/tourism/routes.py](file://app/tourism/routes.py)
- [app/admin/routes.py](file://app/admin/routes.py)
- [app/admin/decorators.py](file://app/admin/decorators.py)
- [app/auth/onboarding_routes.py](file://app/auth/onboarding_routes.py)
- [app/notifications/events/registry.py](file://app/notifications/events/registry.py)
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
This document explains how the Pamoja platform separates business capabilities into independently owned modules and how those modules communicate while preserving domain boundaries. It focuses on five domains: Accommodation, Transport, Events, Tourism, and Admin. It also documents module isolation, dependency injection patterns, inter-domain communication protocols, feature flags for activation and deactivation, lazy loading for performance, data ownership boundaries, and cross-domain service contracts.

The platform uses a Flask application factory with layered configuration, database-backed module toggles, and an event registry that coordinates cross-domain workflows such as event-to-accommodation and event-to-transport coordination.

## Project Structure
Pamoja organizes each domain under its own package with clear responsibilities:
- `app/accommodation` manages properties, room types, availability, and booking lifecycle.
- `app/transport` manages drivers, vehicles, matching, real-time tracking, and fleet operations.
- `app/events` manages events, registrations, ticketing, and attendee coordination.
- `app/tourism` provides experience discovery and provider integration.
- `app/admin` provides administration tools, user management, and content moderation.
- Cross-cutting concerns live under `app/auth`, `app/notifications`, `app/utils`, and `app/config`.

```mermaid
graph TB
subgraph "Platform Core"
Factory["Flask App Factory<br/>create_app()"]
Config["Layered Configuration<br/>Config + TestingConfig"]
Flags["ModuleToggleService"]
Registry["Notification Event Registry"]
end
subgraph "Domains"
Accommodation["Accommodation Domain"]
Transport["Transport Domain"]
Events["Events Domain"]
Tourism["Tourism Domain"]
Admin["Admin Domain"]
end
Factory --> Config
Factory --> Flags
Factory --> Registry
Accommodation --> Registry
Transport --> Registry
Events --> Registry
Admin --> Flags
Admin --> Registry
Tourism --> Registry
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-780](file://app/config.py#L230-L780)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-780](file://app/config.py#L230-L780)

## Core Components
- Application factory and environment resolution: The app factory initializes extensions, validates secrets, configures Redis, sets up rate limiting, and prepares lazy module loading.
- Layered configuration: Environment files are loaded in precedence order, then merged into a typed configuration class with production validation.
- Feature flags: A database-backed toggle service merges defaults from configuration with runtime overrides stored in SystemConfig.
- Inter-domain event registry: A central registry defines transport and event domain events used by notifications and cross-domain coordination.

Key behaviors:
- Startup fails closed when required secrets or Redis are unavailable in deployed environments.
- Module flags default to configuration values but can be overridden at runtime through the admin-controlled SystemConfig store.
- Cross-domain coordination is expressed as named events (for example, accommodation and transport assignments tied to events).

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-780](file://app/config.py#L230-L780)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

## Architecture Overview
The platform follows a modular architecture where each domain owns its models, services, routes, and state machines. Cross-domain interactions occur through well-defined event contracts rather than direct coupling.

```mermaid
graph TB
Client["Client / Browser / Mobile"]
Routes["Domain Routes"]
Services["Domain Services"]
Models["Domain Models"]
DB["PostgreSQL"]
Cache["Redis Cache"]
Queue["Celery / Background Tasks"]
Events["Event Registry"]
Client --> Routes
Routes --> Services
Services --> Models
Models --> DB
Services --> Cache
Services --> Queue
Services --> Events
```

**Diagram sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:230-780](file://app/config.py#L230-L780)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

## Detailed Component Analysis

### Accommodation Domain
Responsibilities:
- Property management: property catalog, documents, and owner context.
- Room types and inventory: room type definitions and per-property rooms.
- Availability and capacity: date-range rules, physical room assignment, and concurrency-safe updates.
- Booking lifecycle: creation, modification, checkout, cancellation, and recovery.

Implementation highlights:
- Routes expose listing, search, and booking endpoints.
- Models define property, room type, room, and booking entities.
- Services encapsulate booking orchestration, including availability checks and payment handoff.
- State machine governs transitions between booking states.

```mermaid
classDiagram
class Property {
+id
+owner_id
+slug
+status
+address
}
class RoomType {
+id
+name
+capacity
+base_rate
}
class Room {
+id
+property_id
+room_type_id
+room_number
+status
}
class Booking {
+id
+property_id
+booked_by_user_id
+check_in
+check_out
+num_nights
+total_amount
+status
}
Property "1" o-- "*" Room : "has"
RoomType "1" o-- "*" Room : "defines"
Property "1" o-- "*" Booking : "receives"
```

**Diagram sources**
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_state_machine.py](file://app/accommodation/state_machine/booking_state_machine.py)

```mermaid
flowchart TD
Start(["Booking Request"]) --> ValidateDates["Validate Check-in / Check-out"]
ValidateDates --> CheckAvailability["Check Room Availability"]
CheckAvailability --> Available{"Rooms Available?"}
Available --> |No| Reject["Reject Booking"]
Available --> |Yes| Reserve["Reserve Inventory"]
Reserve --> CreateBooking["Create Booking Record"]
CreateBooking --> TransitionState["Transition Booking State"]
TransitionState --> Confirm["Confirm Booking"]
Confirm --> End(["Booking Confirmed"])
Reject --> End
```

**Diagram sources**
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_state_machine.py](file://app/accommodation/state_machine/booking_state_machine.py)

**Section sources**
- [app/accommodation/routes.py](file://app/accommodation/routes.py)
- [app/accommodation/models/property.py](file://app/accommodation/models/property.py)
- [app/accommodation/services/booking_service.py](file://app/accommodation/services/booking_service.py)
- [app/accommodation/state_machine/booking_state_machine.py](file://app/accommodation/state_machine/booking_state_machine.py)

### Transport Domain
Responsibilities:
- Driver and vehicle management: profiles, verification tiers, compliance status, and vehicle classes.
- Booking matching: offer generation, candidate ranking, and driver assignment.
- Real-time tracking: location updates, ETA computation, and trip lifecycle.
- Fleet operations: availability, online status, and dispatch controls.

Implementation highlights:
- Routes expose booking, tracking, and driver workspace endpoints.
- Models define drivers, vehicles, bookings, and related entities.
- Matching service computes ranked candidates and sends offers.
- Tracking service updates driver locations and integrates with notifications.

```mermaid
sequenceDiagram
participant Passenger as "Passenger"
participant TransportRoutes as "Transport Routes"
participant Matching as "MatchingService"
participant Drivers as "Driver Profiles"
participant Notifications as "Notification Service"
Passenger->>TransportRoutes : "Create Booking Request"
TransportRoutes->>Matching : "Find Candidates"
Matching->>Drivers : "Query Eligible Drivers"
Drivers-->>Matching : "Candidate List"
Matching->>Matching : "Rank Candidates"
Matching->>Notifications : "Send Offer Notification"
Matching-->>TransportRoutes : "Offer Result"
TransportRoutes-->>Passenger : "Booking Response"
```

**Diagram sources**
- [app/transport/routes.py](file://app/transport/routes.py)
- [app/transport/services/matching_service.py](file://app/transport/services/matching_service.py)
- [app/transport/services/tracking_service.py](file://app/transport/services/tracking_service.py)

**Section sources**
- [app/transport/routes.py](file://app/transport/routes.py)
- [app/transport/models.py](file://app/transport/models.py)
- [app/transport/services/matching_service.py](file://app/transport/services/matching_service.py)
- [app/transport/services/tracking_service.py](file://app/transport/services/tracking_service.py)

### Events Domain
Responsibilities:
- Event lifecycle management: creation, approval, scheduling, and closure.
- Registration and ticketing: ticket types, capacity, and registration flow.
- Attendee coordination: guest accounts, assignments, and cross-domain integrations.

Implementation highlights:
- Routes manage event pages, organizer actions, and public listings.
- Models define events, ticket types, and registrations.
- Services coordinate registration availability, payments, and cross-domain assignments.

```mermaid
flowchart TD
Create(["Create Event"]) --> Approve["Approve Event"]
Approve --> Publish["Publish Event"]
Publish --> OpenRegistration["Open Registration"]
OpenRegistration --> SellTickets["Sell Tickets"]
SellTickets --> AssignAccommodation["Assign Accommodation"]
AssignAccommodation --> AssignTransport["Assign Transport"]
AssignTransport --> CloseEvent["Close Event"]
```

**Diagram sources**
- [app/events/routes.py](file://app/events/routes.py)
- [app/events/models.py](file://app/events/models.py)
- [app/events/services.py](file://app/events/services.py)

**Section sources**
- [app/events/routes.py](file://app/events/routes.py)
- [app/events/models.py](file://app/events/models.py)
- [app/events/services.py](file://app/events/services.py)

### Tourism Domain
Responsibilities:
- Experience discovery: search, filtering, and provider catalogs.
- Provider integration: linking tourism offerings to providers and events.

Implementation highlights:
- Routes expose discovery endpoints and detail views.
- Integration points connect to identity and media systems.

```mermaid
graph LR
Discovery["Discovery Routes"] --> Catalog["Provider Catalog"]
Discovery --> Search["Search & Filters"]
Catalog --> Media["Media Assets"]
Search --> Results["Results Page"]
```

**Diagram sources**
- [app/tourism/routes.py](file://app/tourism/routes.py)

**Section sources**
- [app/tourism/routes.py](file://app/tourism/routes.py)

### Admin Domain
Responsibilities:
- Platform administration: settings, analytics, and system controls.
- User management: roles, permissions, and moderation queues.
- Content moderation: review, flagging, and cross-platform oversight.

Implementation highlights:
- Routes provide admin dashboards and settings.
- Decorators enforce role-based access across admin features.
- Moderation UI supports queue management and cross-platform actions.

```mermaid
graph TB
AdminRoutes["Admin Routes"] --> RoleGate["Role-Based Decorators"]
AdminRoutes --> Settings["System Settings"]
AdminRoutes --> Moderation["Moderation Queues"]
RoleGate --> Users["User Management"]
Settings --> Flags["Feature Flags"]
```

**Diagram sources**
- [app/admin/routes.py](file://app/admin/routes.py)
- [app/admin/decorators.py](file://app/admin/decorators.py)

**Section sources**
- [app/admin/routes.py](file://app/admin/routes.py)
- [app/admin/decorators.py](file://app/admin/decorators.py)

## Dependency Analysis
Module isolation is enforced through:
- Feature flags: Each domain has a toggle controlled by configuration defaults and runtime overrides.
- Lazy loading: Modules are initialized after core extensions, reducing startup time.
- Event contracts: Cross-domain dependencies use named events rather than direct imports.

```mermaid
graph TB
Config["Config MODULE_FLAGS"] --> Toggle["ModuleToggleService"]
Toggle --> Accommodation["Accommodation Enabled?"]
Toggle --> Transport["Transport Enabled?"]
Toggle --> Events["Events Enabled?"]
Toggle --> Tourism["Tourism Enabled?"]
Toggle --> Admin["Admin Enabled?"]
Events --> Registry["Event Registry"]
Accommodation --> Registry
Transport --> Registry
```

**Diagram sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

**Section sources**
- [app/config.py:341-354](file://app/config.py#L341-L354)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/utils/module_switch.py:1-3](file://app/utils/module_switch.py#L1-L3)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

## Performance Considerations
- Deep lazy loading reduces initial import overhead; modules load on demand after core initialization.
- Redis-backed cache and sessions improve throughput and horizontal scaling.
- Database connection pooling and timeouts are configured centrally to prevent resource exhaustion.
- Rate limiting and idempotency guards protect high-throughput endpoints.

Recommendations:
- Keep module toggles enabled only for active domains to reduce route registration and model bootstrapping.
- Use background tasks for heavy operations like media processing and reconciliation.
- Monitor Redis connectivity and fall back gracefully in development without compromising production safety.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing encryption key or secret key in production: The app factory enforces required secrets before starting. Ensure environment variables are set and validated.
- Redis unavailable in production: The factory refuses to start if shared Redis is unreachable. Verify Redis URL and network reachability.
- Module not visible: Check the database-backed module flags via the admin settings and confirm the override is persisted.
- Cross-domain coordination failures: Inspect the event registry entries and notification delivery logs for transport and event events.

Operational tips:
- Use the admin settings page to toggle modules and verify effective flags.
- Review startup logs for environment resolution and extension initialization errors.
- Validate event payloads and consumer handlers for cross-domain flows.

**Section sources**
- [app/__init__.py:545-800](file://app/__init__.py#L545-L800)
- [app/config.py:607-679](file://app/config.py#L607-L679)
- [app/utils/module_toggle_service.py:12-113](file://app/utils/module_toggle_service.py#L12-L113)
- [app/notifications/events/registry.py:332-351](file://app/notifications/events/registry.py#L332-L351)

## Conclusion
Pamoja’s domain boundaries separate business capabilities into independently owned modules while enabling safe cross-domain collaboration through event contracts. The Accommodation, Transport, Events, Tourism, and Admin domains each own their data and lifecycle logic. Feature flags and lazy loading provide operational control and performance optimization. Data isolation is maintained by domain-scoped models and services, and inter-domain communication is standardized through the notification event registry. This structure supports scalable evolution, clear ownership, and robust deployment practices.

[No sources needed since this section summarizes without analyzing specific files]