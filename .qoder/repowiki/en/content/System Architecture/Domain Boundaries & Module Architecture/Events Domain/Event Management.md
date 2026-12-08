# Event Management

<cite>
**Referenced Files in This Document**
- [models.py](file://app/events/models.py)
- [services.py](file://app/events/services.py)
- [routes.py](file://app/events/routes.py)
- [constants.py](file://app/events/constants.py)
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
This document explains the Event Management subsystem with a focus on event creation, scheduling, publishing, and lifecycle management. It covers the Event model structure, status transitions from draft to published to ongoing to archived, validation rules, approval workflows, editing capabilities, versioning, audit trails, the publishing system that controls visibility, search and filtering by type/date/location/availability, cancellation and modification policies, and practical examples for different event types and state transitions.

## Project Structure
The Event Management feature is implemented under the events module:
- Data models define the Event, TicketType, and registration-related entities.
- Services encapsulate business logic such as creation, updates, availability checks, and status transitions.
- Routes expose HTTP endpoints for organizers, attendees, and administrators.
- Constants centralize statuses, allowed transitions, and booking types.

```mermaid
graph TB
subgraph "Events Module"
M["Models<br/>Event, TicketType, Registrations"]
S["Services<br/>EventService"]
R["Routes<br/>Flask endpoints"]
C["Constants<br/>EventStatus, Transitions"]
end
R --> S
S --> M
S --> C
R --> C
```

**Diagram sources**
- [models.py:146-335](file://app/events/models.py#L146-L335)
- [services.py:131-150](file://app/events/services.py#L131-L150)
- [routes.py:129-177](file://app/events/routes.py#L129-L177)
- [constants.py:93-123](file://app/events/constants.py#L93-L123)

**Section sources**
- [models.py:146-335](file://app/events/models.py#L146-L335)
- [services.py:131-150](file://app/events/services.py#L131-L150)
- [routes.py:129-177](file://app/events/routes.py#L129-L177)
- [constants.py:93-123](file://app/events/constants.py#L93-L123)

## Core Components
- Event model: stores identity, venue, scheduling, capacity, currency, contact, moderation fields, ownership, and soft-delete flags. Includes timezone handling and helper properties for status checks.
- TicketType: per-event ticket tiers with price, capacity, availability windows, and sold-out detection.
- EventRegistration: attendee records with payment status, check-in, group bookings, and unique identifiers.
- EventService: orchestrates creation, updates, availability snapshots, registration gating, status transitions, and dashboards.
- Routes: public listing, landing pages, organizer actions (create/edit), attendee registration, and admin/moderation flows.
- Constants: canonical EventStatus enum, allowed transitions, and RegistrationAvailability states.

Key responsibilities:
- Creation enforces required fields, slug uniqueness, trust-based auto-publish/approval, and optional ticket tier setup.
- Availability considers event phase, venue timezone, registration windows, capacity, and ticket windows.
- Status transitions are validated against ALLOWED_TRANSITIONS and recorded via moderation logs.
- Editing re-resolves venue timezone when location changes and applies venue-local deadlines safely.

**Section sources**
- [models.py:146-335](file://app/events/models.py#L146-L335)
- [models.py:556-644](file://app/events/models.py#L556-L644)
- [models.py:654-787](file://app/events/models.py#L654-L787)
- [services.py:131-150](file://app/events/services.py#L131-L150)
- [services.py:289-437](file://app/events/services.py#L289-L437)
- [services.py:719-941](file://app/events/services.py#L719-L941)
- [services.py:944-993](file://app/events/services.py#L944-L993)
- [routes.py:357-442](file://app/events/routes.py#L357-L442)
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [constants.py:93-123](file://app/events/constants.py#L93-L123)
- [constants.py:198-205](file://app/events/constants.py#L198-L205)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

## Architecture Overview
The event lifecycle flows through routes into services, which validate inputs, enforce business rules, interact with models, and persist changes. Public listings show only published events; registration requires an open window and available capacity. Moderation and administrative actions transition events through defined states and log every change.

```mermaid
sequenceDiagram
participant U as "User/Organizer/Admin"
participant RT as "Routes"
participant SV as "EventService"
participant MD as "Models"
participant CT as "Constants"
U->>RT : Create/Edit/Transition/Register
RT->>SV : Call service method
SV->>CT : Validate status/transitions
SV->>MD : Persist Event/Ticket/Registration
SV-->>RT : Result (event dict or error)
RT-->>U : Response (redirect, JSON, page)
```

**Diagram sources**
- [routes.py:357-442](file://app/events/routes.py#L357-L442)
- [services.py:719-941](file://app/events/services.py#L719-L941)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)
- [models.py:146-335](file://app/events/models.py#L146-L335)

## Detailed Component Analysis

### Event Model and Lifecycle
- Identity and metadata: public_id, slug, name, description, category, city, country, venue, timezone_name, start_date, end_date, max_capacity, registration_required, registration_fee, currency, website, contact_email, contact_phone, event_metadata.
- Ownership and context: creator vs owner, organization linkage, system events flag, original_creator_id.
- Moderation and control: approved_at/by, rejected_at/reason, suspension/deactivation/takedown fields, completed_at/published_at timestamps, soft-delete fields, optimistic version counter.
- Timezone helpers: validates IANA timezone, resolves business timezone, computes local_today for venue calendar.
- Status helpers: boolean properties for each status, terminal-state check, registration eligibility, moderation requirement.
- Transition API: transition_to validates and records EventModerationLog, sets timestamps, and handles ARCHIVED/DELETED side effects. Also provides soft_delete, admin_remove, restore.

```mermaid
classDiagram
class Event {
+string public_id
+string slug
+string name
+string category
+string city
+string country
+string venue
+string timezone_name
+date start_date
+date end_date
+int max_capacity
+bool registration_required
+decimal registration_fee
+string currency
+string status
+datetime approved_at
+datetime rejected_at
+datetime completed_at
+datetime published_at
+bool is_deleted
+int version
+business_timezone()
+local_today()
+transition_to(new_status, actor_id, reason, ip, ua)
+soft_delete(user_id, reason)
+admin_remove(admin_id, reason)
+restore()
}
class TicketType {
+int id
+string name
+decimal price
+int capacity
+int available_seats
+datetime available_from
+datetime available_until
+bool is_active
+is_sold_out_flag
+reserve_seat()
+release_seat(count)
}
class EventRegistration {
+int seq_number
+string registration_ref
+int event_id
+int ticket_type_id
+int user_id
+string full_name
+string email
+string phone
+string ticket_number
+string qr_token
+decimal registration_fee
+string payment_status
+string status
+datetime checked_in_at
}
Event "1" --> "*" TicketType : "has many"
Event "1" --> "*" EventRegistration : "has many"
```

**Diagram sources**
- [models.py:146-335](file://app/events/models.py#L146-L335)
- [models.py:556-644](file://app/events/models.py#L556-L644)
- [models.py:654-787](file://app/events/models.py#L654-L787)

**Section sources**
- [models.py:146-335](file://app/events/models.py#L146-L335)
- [models.py:384-444](file://app/events/models.py#L384-L444)
- [models.py:447-527](file://app/events/models.py#L447-L527)
- [models.py:556-644](file://app/events/models.py#L556-L644)
- [models.py:654-787](file://app/events/models.py#L654-L787)

### Event Statuses and Allowed Transitions
- Canonical statuses include draft, pending_approval, approved, rejected, published, suspended, paused, completed, cancelled, archived, deleted, plus legacy active.
- Allowed transitions are centralized and enforced by validate_transition.
- Registration is permitted only when status is published.
- Terminal states include completed, cancelled, archived, deleted.

```mermaid
flowchart TD
DRAFT["DRAFT"] --> PENDING["PENDING_APPROVAL"]
PENDING --> APPROVED["APPROVED"]
PENDING --> REJECTED["REJECTED"]
APPROVED --> PUBLISHED["PUBLISHED"]
PUBLISHED --> SUSPENDED["SUSPENDED"]
PUBLISHED --> PAUSED["PAUSED"]
PUBLISHED --> COMPLETED["COMPLETED"]
PUBLISHED --> CANCELLED["CANCELLED"]
SUSPENDED --> PUBLISHED
PAUSED --> PUBLISHED
CANCELLED --> ARCHIVED["ARCHIVED"]
REJECTED --> DELETED["DELETED"]
ARCHIVED --> DELETED
COMPLETED --> ARCHIVED
```

**Diagram sources**
- [constants.py:93-123](file://app/events/constants.py#L93-L123)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

**Section sources**
- [constants.py:93-123](file://app/events/constants.py#L93-L123)
- [constants.py:160-168](file://app/events/constants.py#L160-L168)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

### Event Creation Workflow
- Required fields: name, city, start_date. Slug is derived from name and made unique.
- Trust-based decisions: high-trust users may auto-publish; medium-trust may auto-approve with auto-publish-on-approval; system settings can override.
- Ticket configuration: free events get a Free Entry tier; paid events require at least one tier.
- Organizer roles: creates EventRole for owners and organization admins/owners.
- Moderation submission: if pending_approval, submits for moderation pipeline.

```mermaid
sequenceDiagram
participant UI as "Organizer UI"
participant RT as "Create Route"
participant SV as "EventService.create_event"
participant DB as "Database"
UI->>RT : POST /events/create
RT->>RT : Validate required fields
RT->>SV : create_event(data, user_id)
SV->>SV : Resolve timezone, compute trust level
SV->>DB : Insert Event + TicketTypes
SV->>DB : Create EventRole(s)
SV-->>RT : Event dict or error
RT-->>UI : Redirect or JSON response
```

**Diagram sources**
- [routes.py:357-442](file://app/events/routes.py#L357-L442)
- [services.py:719-941](file://app/events/services.py#L719-L941)

**Section sources**
- [routes.py:357-442](file://app/events/routes.py#L357-L442)
- [services.py:719-941](file://app/events/services.py#L719-L941)

### Event Editing and Versioning
- Owner-only edit path with authorization checks.
- Venue timezone re-resolution when city/venue/country changes; explicit confirmation required when reusing old zone.
- Venue-local registration opens/closes times parsed and applied using the resolved timezone.
- Optimistic locking via version column; update invalidates availability cache.

```mermaid
flowchart TD
Start(["Edit Request"]) --> Auth{"Owner or Admin?"}
Auth --> |No| Deny["Unauthorized"]
Auth --> |Yes| TZ["Resolve venue timezone"]
TZ --> Apply["Apply fields and deadlines"]
Apply --> Commit["Commit + invalidate cache"]
Commit --> Done(["Updated"])
```

**Diagram sources**
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [services.py:944-993](file://app/events/services.py#L944-L993)

**Section sources**
- [routes.py:444-499](file://app/events/routes.py#L444-L499)
- [services.py:944-993](file://app/events/services.py#L944-L993)

### Publishing System and Visibility
- Events become visible to attendees only when status is published.
- Auto-publish paths exist for high-trust users and system settings.
- Before publishing, open moderation flags must be resolved.
- Published events appear in public lists and landing pages.

```mermaid
flowchart TD
Draft["Draft/Pending/Approved"] --> CheckFlags["Check moderation flags"]
CheckFlags --> |Open| Block["Block publish"]
CheckFlags --> |Clear| Publish["Set status=PUBLISHED"]
Publish --> Visible["Publicly visible"]
```

**Diagram sources**
- [services.py:119-125](file://app/events/services.py#L119-L125)
- [services.py:719-941](file://app/events/services.py#L719-L941)
- [routes.py:129-177](file://app/events/routes.py#L129-L177)

**Section sources**
- [services.py:119-125](file://app/events/services.py#L119-L125)
- [services.py:719-941](file://app/events/services.py#L719-L941)
- [routes.py:129-177](file://app/events/routes.py#L129-L177)

### Registration Availability and Capacity
- Availability snapshot considers:
  - Event phase (upcoming/live/expired) based on venue timezone.
  - Registration windows (opens_at, closes_at).
  - Capacity limits at event and ticket-tier levels.
  - Ticket availability windows and sold-out state.
  - Whether event is published and registration is required.
- Cache uses Redis with singleflight to avoid stampedes; mutation paths bypass cache.

```mermaid
flowchart TD
Input["Event + now"] --> Zone["Resolve venue timezone"]
Zone --> Phase["Compute event_phase"]
Phase --> Windows["Check registration windows"]
Windows --> Cap["Count registrations vs capacity"]
Cap --> Tickets["Evaluate ticket windows & sold-out"]
Tickets --> State["Derive RegistrationAvailability"]
State --> Snapshot["Return availability snapshot"]
```

**Diagram sources**
- [services.py:289-437](file://app/events/services.py#L289-L437)

**Section sources**
- [services.py:289-437](file://app/events/services.py#L289-L437)

### Search and Filtering
- Public list returns published events ordered by creation time.
- Landing page builds a safe context including event details and availability.
- Admin UI includes client-side search across name and city.

```mermaid
flowchart TD
List["GET /events"] --> Query["Filter status=PUBLISHED"]
Query --> Render["Render list template"]
Landing["GET /events/<identifier>"] --> Context["Build event context"]
Context --> Page["Render landing page"]
```

**Diagram sources**
- [routes.py:129-177](file://app/events/routes.py#L129-L177)
- [services.py:523-538](file://app/events/services.py#L523-L538)

**Section sources**
- [routes.py:129-177](file://app/events/routes.py#L129-L177)
- [services.py:523-538](file://app/events/services.py#L523-L538)

### Cancellation and Modification Policies
- Cancellation transitions event to cancelled and archives after completion.
- Cancelling an event triggers cancellation of associated accommodation bookings.
- Organiser soft-delete moves event to archived; admin hard-remove moves to deleted.
- Restore reverts archived back to draft for revision.

```mermaid
stateDiagram-v2
[*] --> Draft
Draft --> PendingApproval
PendingApproval --> Approved
PendingApproval --> Rejected
Approved --> Published
Published --> Suspended
Published --> Paused
Published --> Completed
Published --> Cancelled
Cancelled --> Archived
Rejected --> Deleted
Archived --> Deleted
Completed --> Archived
```

**Diagram sources**
- [constants.py:212-273](file://app/events/constants.py#L212-L273)
- [services.py:672-716](file://app/events/services.py#L672-L716)
- [models.py:497-527](file://app/events/models.py#L497-L527)

**Section sources**
- [constants.py:212-273](file://app/events/constants.py#L212-L273)
- [services.py:672-716](file://app/events/services.py#L672-L716)
- [models.py:497-527](file://app/events/models.py#L497-L527)

### Examples and Workflows

#### Creating Different Event Types
- Free event: set registration_required=true, no ticket tiers; system creates a Free Entry tier.
- Paid event: provide ticket_tiers with name, price, capacity; ensure at least one tier.
- System or organization events: require appropriate roles; organization events link organization_id and grant owner roles to org admins/owners.

References:
- [services.py:719-941](file://app/events/services.py#L719-L941)
- [routes.py:357-442](file://app/events/routes.py#L357-L442)

#### Managing Event Schedules
- Set start_date and end_date; venue timezone governs local_today and default registration close behavior.
- Optionally set registration_opens_at and registration_closes_at as venue-local times; they are converted to UTC using the resolved timezone.

References:
- [models.py:215-239](file://app/events/models.py#L215-L239)
- [services.py:175-227](file://app/events/services.py#L175-L227)
- [services.py:230-244](file://app/events/services.py#L230-L244)

#### Handling State Transitions
- Approve/reject: requires moderator permissions; logs action and timestamps.
- Publish/unpublish: owner or moderator permission; ensures no open moderation flags.
- Suspend/resume/pause/resume: operational holds on live events.
- Cancel/archive/delete: terminal states with audit trail.

References:
- [services.py:574-680](file://app/events/services.py#L574-L680)
- [constants.py:212-273](file://app/events/constants.py#L212-L273)

## Dependency Analysis
- Routes depend on services for all business operations and on constants for status enums.
- Services depend on models for persistence and on constants for validation.
- Models depend on base utilities and utils.time_policy for timezone validation.
- External integrations: wallet service (optional), accommodation module (optional), moderation pipeline (optional).

```mermaid
graph LR
Routes["Routes"] --> Services["EventService"]
Services --> Models["Event, TicketType, Registrations"]
Services --> Constants["EventStatus, Transitions"]
Models --> Utils["time_policy, location_timezone"]
Services --> Wallet["WalletService (optional)"]
Services --> Accommodation["Accommodation (optional)"]
Services --> Moderation["Moderation Pipeline (optional)"]
```

**Diagram sources**
- [routes.py:1-31](file://app/events/routes.py#L1-L31)
- [services.py:1-41](file://app/events/services.py#L1-L41)
- [models.py:49-66](file://app/events/models.py#L49-L66)

**Section sources**
- [routes.py:1-31](file://app/events/routes.py#L1-L31)
- [services.py:1-41](file://app/events/services.py#L1-L41)
- [models.py:49-66](file://app/events/models.py#L49-L66)

## Performance Considerations
- Availability snapshot caching: Redis-backed with singleflight to prevent cache stampedes during sale-open spikes.
- Database indexes: performance indexes on start_date, status+featured, slug, category, organizer+status, status+start_date, creator, organization, system flag, current_owner.
- Transaction isolation: decorators ensure REPEATABLE_READ where needed; rollback on errors.
- N+1 query avoidance: lazy imports and selective joins; dashboard methods optimized.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Cannot publish due to open moderation flags: resolve flags before publishing.
- Invalid timezone: ensure IANA timezone is valid; multi-zone countries require explicit selection.
- Registration blocked: check event phase, publication status, registration windows, capacity, and ticket availability.
- Duplicate registration: idempotency key prevents duplicates; database constraints act as fallback.
- Unauthorized edits: verify owner or admin role; EventRole grants organizer permissions.

**Section sources**
- [services.py:119-125](file://app/events/services.py#L119-L125)
- [services.py:175-227](file://app/events/services.py#L175-L227)
- [services.py:289-437](file://app/events/services.py#L289-L437)
- [services.py:1481-1599](file://app/events/services.py#L1481-L1599)

## Conclusion
The Event Management subsystem provides a robust, auditable, and timezone-aware framework for creating, scheduling, publishing, and managing events. It enforces strict lifecycle transitions, supports flexible ticketing and capacity controls, and integrates with moderation, ownership transfer, and optional modules like wallets and accommodation. The design emphasizes data integrity, performance, and clear separation of concerns between routes, services, models, and constants.