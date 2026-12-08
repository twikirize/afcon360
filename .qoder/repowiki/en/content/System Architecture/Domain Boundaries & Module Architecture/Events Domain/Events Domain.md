# Events Domain

<cite>
**Referenced Files in This Document**
- [models.py](file://app/events/models.py)
- [services.py](file://app/events/services.py)
- [routes.py](file://app/events/routes.py)
- [permissions.py](file://app/events/permissions.py)
- [constants.py](file://app/events/constants.py)
- [inventory.py](file://app/events/inventory.py)
- [payment_service.py](file://app/events/payment_service.py)
- [sale_guard.py](file://app/events/sale_guard.py)
- [trust_service.py](file://app/events/trust_service.py)
- [attendee_accounts.py](file://app/events/attendee_accounts.py)
- [guest_management.py](file://app/events/guest_management.py)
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
The Events domain owns the complete lifecycle of events, organizers, attendees, and related relationships while remaining independent from accommodation and transport domains. It provides:
- Event model structure with types, scheduling, venue information, and capacity management.
- Organizer role system with permissions for creation, management, and attendee oversight.
- Attendee registration workflow including waitlist support, ticket generation, and access control.
- Event timeline with phases such as draft, published, ongoing, and archived states.
- Integration patterns with Accommodation for event-related stays, Transport for event transportation, and Wallet for ticket sales and refunds.
- Security measures including sale guards, capacity limits, and fraud prevention.
- Notification system for reminders, updates, and cancellations.

This document explains how these pieces fit together and how to operate them safely at scale.

## Project Structure
The Events module is organized around models, services, routes, permissions, and supporting utilities:
- Models define the authoritative data schema for events, tickets, registrations, holds, and guests.
- Services implement business logic, availability snapshots, moderation transitions, and dashboards.
- Routes expose HTTP endpoints for public pages, organizer actions, and attendee flows.
- Permissions enforce platform, organization, and event-level roles and granular guest operations.
- Inventory provides atomic seat reservation primitives for high-concurrency onsales.
- Payment service integrates wallet and mobile money payment methods.
- Sale guard offers a global or per-event kill switch for high-demand onsales.
- Trust service computes auto-publish eligibility based on KYC, account age, and history.
- Guest management exposes account-independent guest operations and communication.

```mermaid
graph TB
subgraph "Events Module"
M["Models<br/>Event, TicketType, EventRegistration"]
S["Services<br/>Availability, Moderation, Dashboards"]
R["Routes<br/>Public, Organizer, Attendee"]
P["Permissions<br/>Roles, Guest Operations"]
I["Inventory<br/>Atomic Holds & Seats"]
PS["Payment Service<br/>Wallet & Mobile Money"]
SG["Sale Guard<br/>Global / Per-Event Mode"]
TS["Trust Service<br/>Auto-Publish Rules"]
GA["Guest Management<br/>Guests, Groups, Notify"]
end
subgraph "External Domains"
ACC["Accommodation"]
TRN["Transport"]
WAL["Wallet"]
NOTIF["Notifications"]
end
R --> S
S --> M
S --> I
S --> PS
R --> P
R --> SG
S --> TS
GA --> P
GA --> NOTIF
S -. "event cancellation" .-> ACC
P -. "transport.assign / cancel" .-> TRN
PS -. "withdraw / deposit" .-> WAL
```

**Diagram sources**
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [services.py:131-437](file://app/events/services.py#L131-L437)
- [routes.py:129-800](file://app/events/routes.py#L129-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [inventory.py:80-400](file://app/events/inventory.py#L80-L400)
- [payment_service.py:24-689](file://app/events/payment_service.py#L24-L689)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [trust_service.py:1-162](file://app/events/trust_service.py#L1-L162)
- [guest_management.py:1-800](file://app/events/guest_management.py#L1-L800)

**Section sources**
- [models.py:1-800](file://app/events/models.py#L1-L800)
- [services.py:1-800](file://app/events/services.py#L1-L800)
- [routes.py:1-800](file://app/events/routes.py#L1-L800)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [inventory.py:1-400](file://app/events/inventory.py#L1-L400)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [trust_service.py:1-162](file://app/events/trust_service.py#L1-L162)
- [guest_management.py:1-800](file://app/events/guest_management.py#L1-L800)

## Core Components
- Event model: stores identity, venue, scheduling, status, ownership, and moderation fields. Includes helpers for timezone resolution, soft delete, and state transitions.
- TicketType: defines tiers, pricing, capacity, and availability windows; exposes sold-out checks and seat reservation/release.
- EventRegistration: records attendee details, ticket type, payment status, QR token, group booking metadata, and check-in state.
- TicketHold: short-lived reservation hold with TTL, idempotency key, and confirmation lifecycle.
- EventStatus and RegistrationAvailability: single source of truth for lifecycle and public availability states.
- EventService: availability snapshot, moderation transitions, dashboards, and orchestration of registration flows.
- Inventory: atomic decrement/increment and reserve/confirm/release primitives for high-concurrency onsales.
- PaymentService: validates methods, processes wallet/mobile money payments, creates registrations, and compensates on failure.
- Permissions: platform, organization, and event-level roles plus granular guest operation permissions.
- SaleGuard: Redis-backed global/per-event sale mode enforcement.
- TrustService: score-based auto-publish decisions using KYC, account age, and event history.
- GuestManagement: account-independent guest CRUD, groups, journey view, and notifications.

**Section sources**
- [models.py:146-800](file://app/events/models.py#L146-L800)
- [constants.py:93-322](file://app/events/constants.py#L93-L322)
- [services.py:131-800](file://app/events/services.py#L131-L800)
- [inventory.py:80-400](file://app/events/inventory.py#L80-L400)
- [payment_service.py:24-689](file://app/events/payment_service.py#L24-L689)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)
- [trust_service.py:1-162](file://app/events/trust_service.py#L1-L162)
- [guest_management.py:1-800](file://app/events/guest_management.py#L1-L800)

## Architecture Overview
The Events module orchestrates event creation, moderation, publication, attendance, and post-event archiving. It remains independent from Accommodation and Transport by exposing permission-gated coordination capabilities rather than owning their records. Financial flows are delegated to Wallet.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Events Routes"
participant Perm as "Permissions"
participant Svc as "EventService"
participant Inv as "Inventory"
participant Pay as "PaymentService"
participant WAL as "Wallet"
participant DB as "PostgreSQL"
Client->>Routes : POST /create or /register
Routes->>Perm : Validate role/context
Perm-->>Routes : Authorized
Routes->>Svc : Create event or register
Svc->>DB : Persist Event / TicketType
alt Paid flow
Svc->>Pay : process_ticket_purchase(...)
Pay->>WAL : withdraw(...)
WAL-->>Pay : success/failure
Pay->>Inv : decrement_capacity(...)
Inv-->>Pay : ok/error
Pay->>DB : Create EventRegistration
Pay-->>Svc : registrations
else Free flow
Svc->>Inv : decrement_capacity(...)
Inv-->>Svc : ok/error
Svc->>DB : Create EventRegistration
end
Svc-->>Routes : Result
Routes-->>Client : JSON/Redirect
```

**Diagram sources**
- [routes.py:357-800](file://app/events/routes.py#L357-L800)
- [permissions.py:640-760](file://app/events/permissions.py#L640-L760)
- [services.py:719-800](file://app/events/services.py#L719-L800)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)

## Detailed Component Analysis

### Event Model and Lifecycle
- Event captures name, category, city/country, venue, timezone, start/end dates, max capacity, registration window, currency, and moderation timestamps.
- Ownership distinguishes creator (immutable) from current owner (mutable via transfer). System events use sentinel owner ID zero.
- Status transitions are validated against ALLOWED_TRANSITIONS and recorded in moderation logs. Soft-delete sets ARCHIVED; admin hard-remove sets DELETED.
- Timezone validation enforces IANA zones; business_timezone resolves venue calendar; local_today returns venue-local date.

```mermaid
stateDiagram-v2
[*] --> DRAFT
DRAFT --> PENDING_APPROVAL : submit
PENDING_APPROVAL --> APPROVED : approve
PENDING_APPROVAL --> REJECTED : reject
APPROVED --> PUBLISHED : publish
PUBLISHED --> SUSPENDED : suspend
PUBLISHED --> PAUSED : pause
PUBLISHED --> COMPLETED : end_date passes
PUBLISHED --> CANCELLED : cancel
SUSPENDED --> PUBLISHED : resume
PAUSED --> PUBLISHED : resume
COMPLETED --> ARCHIVED : archive
CANCELLED --> ARCHIVED : archive
REJECTED --> DELETED : delete
DRAFT --> DELETED : delete
ARCHIVED --> DELETED : hard_remove
PUBLISHED --> DELETED : hard_remove
```

**Diagram sources**
- [constants.py:93-273](file://app/events/constants.py#L93-L273)
- [models.py:208-527](file://app/events/models.py#L208-L527)

**Section sources**
- [models.py:146-550](file://app/events/models.py#L146-L550)
- [constants.py:93-273](file://app/events/constants.py#L93-L273)

### Organizer Role System and Permissions
- Platform roles: owner, super_admin, admin, event_manager, moderator.
- Organization roles: org_owner, org_admin scoped to the owning organization.
- Event-level staff roles: co_organizer, steward, volunteer, operations_manager, accommodation_coordinator, transport_coordinator, guest_services_coordinator, finance_manager, checkin_staff, auditor, delegation_lead.
- Granular guest-operation permissions cover guest management, assignment, wallet/allowance, journey, groups, communication, audit, and check-in.
- Authority resolution grants all permissions to platform/event owners and managers; otherwise, union of EventRole.permissions and defaults applies.

```mermaid
classDiagram
class Permissions {
+is_system_admin(user) bool
+is_event_manager(user) bool
+can_manage_event(user, event) (bool,str)
+can_view_coordination(user, event) (bool,str)
+can_manage_coordination(user, event) (bool,str)
+has_guest_operation_permission(user, event, perm) (bool,str)
}
class EventRole {
+role string
+permissions list
}
class User {
+id int
+roles list
}
class Event {
+current_owner_type string
+current_owner_id int
+organization_id int
}
Permissions --> EventRole : "reads"
Permissions --> User : "checks roles"
Permissions --> Event : "resolves owner/org"
```

**Diagram sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)

**Section sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)

### Attendee Registration Workflow
- Public availability is computed via EventService._availability_snapshot, considering venue timezone, registration windows, ticket windows, and capacity.
- Registration gate errors prevent purchases when not open, expired, sold out, or deadline passed.
- Group bookings validate inline size caps and generate a single group_booking_id.
- Paid flows validate payment methods, perform wallet or mobile money payments, atomically decrement inventory, then create registrations. On failure, compensating refunds and capacity release are attempted.

```mermaid
flowchart TD
Start(["Start Registration"]) --> Gate["Check Availability Snapshot"]
Gate --> Open{"Open?"}
Open -- No --> Error["Return Gate Error"]
Open -- Yes --> Type{"Paid or Free?"}
Type -- Free --> Reserve["Decrement Capacity"]
Type -- Paid --> Pay["Validate Method & Process Payment"]
Pay --> Reserve
Reserve --> Reg["Create Registrations"]
Reg --> Done(["Success"])
Reserve --> |Error| Refund["Compensate Refund + Release"]
Refund --> Fail(["Failure"])
```

**Diagram sources**
- [services.py:289-437](file://app/events/services.py#L289-L437)
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)

**Section sources**
- [services.py:289-437](file://app/events/services.py#L289-L437)
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)

### Waitlist Management and Access Control
- High-demand onsales can be redirected to waitlist-only mode via SaleGuard without code changes.
- When sale mode is waitlist_only, reserve/confirm endpoints return a standardized high-demand response.
- Global or per-event sale modes are stored in Redis with configuration fallbacks.

```mermaid
flowchart TD
Req(["Reserve/Confirm Request"]) --> Mode["Read Global/Per-Event Mode"]
Mode --> Open{"Mode == open?"}
Open -- Yes --> Allow["Proceed"]
Open -- No --> WL{"Mode == waitlist_only?"}
WL -- Yes --> WLResp["Return high_demand 409"]
WL -- No --> Unavail["Return sale_unavailable 503"]
```

**Diagram sources**
- [sale_guard.py:56-133](file://app/events/sale_guard.py#L56-L133)

**Section sources**
- [sale_guard.py:1-133](file://app/events/sale_guard.py#L1-L133)

### Ticketing and Capacity Management
- TicketType tracks price, capacity, available_seats, and availability windows. Sold-out checks derive from available seats.
- Inventory uses atomic conditional UPDATE to decrement tier seats and enforces event-level max capacity under row locks.
- Reservation lifecycle supports reserve-then-pay with TicketHold TTL, idempotency keys, and confirm/release/expired/cancel transitions.

```mermaid
classDiagram
class TicketType {
+capacity int
+available_seats int
+is_sold_out_flag() bool
}
class TicketHold {
+reservation_token string
+status string
+expires_at datetime
+mark_confirmed(wallet_txn_id, registration_id)
+mark_released(reason)
+mark_expired()
+mark_cancelled(reason)
}
class Inventory {
+decrement_capacity(ticket_type_id, quantity, event_id)
+increment_capacity(ticket_type_id, quantity)
+reserve_capacity(event_id, ticket_type_id, quantity, ...)
+release_hold(hold, reason)
+confirm_reservation(hold, wallet_txn_id, registration_id)
}
Inventory --> TicketType : "atomic decrement"
Inventory --> TicketHold : "create/confirm/release"
```

**Diagram sources**
- [models.py:556-644](file://app/events/models.py#L556-L644)
- [inventory.py:80-400](file://app/events/inventory.py#L80-L400)

**Section sources**
- [models.py:556-644](file://app/events/models.py#L556-L644)
- [inventory.py:80-400](file://app/events/inventory.py#L80-L400)

### Event Timeline and Phases
- Phases include draft, pending approval, approved, published, suspended, paused, completed, cancelled, archived, and deleted.
- Registration availability maps to not_open, open, closed, sold_out, and expired, derived from event data and time.
- Auto-publish rules consider trust level, settings, and user factors.

```mermaid
flowchart TD
Draft["Draft"] --> Pending["Pending Approval"]
Pending --> Approved["Approved"]
Approved --> Published["Published"]
Published --> Operational["Suspended / Paused / Completed / Cancelled"]
Operational --> Archived["Archived"]
Archived --> Deleted["Deleted"]
```

**Diagram sources**
- [constants.py:93-273](file://app/events/constants.py#L93-L273)
- [trust_service.py:18-126](file://app/events/trust_service.py#L18-L126)

**Section sources**
- [constants.py:93-273](file://app/events/constants.py#L93-L273)
- [trust_service.py:18-126](file://app/events/trust_service.py#L18-L126)

### Integration Patterns
- Accommodation: Event cancellation triggers cancellation of associated accommodation bookings through a dedicated helper that calls the booking service’s cancel method.
- Transport: Permission model includes transport.assign, transport.cancel, and transport.plan capabilities for event staff; actual transport records remain owned by the Transport domain.
- Wallet: PaymentService integrates wallet withdrawals/deposits and mobile money providers; refunds are compensating deposits on registration failures.

```mermaid
graph LR
EV["Event"] -. "cancel()" .-> ACC["Accommodation Booking"]
EV -. "transport.assign/cancel" .-> TRN["Transport Assignment"]
REG["EventRegistration"] -. "wallet_txn_id" .-> WAL["Wallet Ledger"]
```

**Diagram sources**
- [services.py:682-716](file://app/events/services.py#L682-L716)
- [permissions.py:109-163](file://app/events/permissions.py#L109-L163)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)

**Section sources**
- [services.py:682-716](file://app/events/services.py#L682-L716)
- [permissions.py:109-163](file://app/events/permissions.py#L109-L163)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)

### Security Measures
- Sale guards provide global or per-event kill switches for high-demand onsales.
- Capacity limits are enforced atomically at both tier and event levels.
- Fraud prevention includes idempotency keys, duplicate email checks, and compensation on registration failures.

```mermaid
flowchart TD
Guard["Sale Guard"] --> Check["Global/Per-Event Mode"]
Check --> Open{"Open?"}
Open -- No --> Block["Block Reserve/Confirm"]
Open -- Yes --> Cap["Atomic Capacity Check"]
Cap --> Idem["Idempotency & Duplicate Checks"]
Idem --> Proceed["Allow Flow"]
```

**Diagram sources**
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)
- [payment_service.py:92-120](file://app/events/payment_service.py#L92-L120)

**Section sources**
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)
- [payment_service.py:92-120](file://app/events/payment_service.py#L92-L120)

### Notification System
- Guest management supports individual and bulk notifications via email and in-app channels.
- Notifications are best-effort and audited; delivery failures do not break core flows.

```mermaid
sequenceDiagram
participant Admin as "Organizer"
participant GM as "GuestManagement"
participant NS as "NotificationService"
Admin->>GM : notify_guest / notify_bulk
GM->>NS : send(title, message, channels)
NS-->>GM : result
GM-->>Admin : success/failure summary
```

**Diagram sources**
- [guest_management.py:417-504](file://app/events/guest_management.py#L417-L504)

**Section sources**
- [guest_management.py:417-504](file://app/events/guest_management.py#L417-L504)

### Examples of Flows

#### Event Creation Flow
- Organizer submits event data; service computes slug, timezone, trust level, and initial status.
- Auto-publish may apply based on settings and trust level.
- Ticket tiers are created; free events receive a Free Entry tier.

```mermaid
sequenceDiagram
participant Org as "Organizer"
participant Routes as "Events Routes"
participant Svc as "EventService"
participant DB as "PostgreSQL"
Org->>Routes : POST /create
Routes->>Svc : create_event(data, user_id)
Svc->>DB : Insert Event + TicketTypes
Svc-->>Routes : event dict
Routes-->>Org : redirect or JSON
```

**Diagram sources**
- [routes.py:357-441](file://app/events/routes.py#L357-L441)
- [services.py:719-800](file://app/events/services.py#L719-L800)

#### Attendee Registration Process
- Attendee selects ticket type; route validates gate error and group constraints.
- Paid flow processes payment, reserves capacity, and creates registrations; free flow reserves capacity directly.

```mermaid
sequenceDiagram
participant Att as "Attendee"
participant Routes as "Events Routes"
participant Svc as "EventService"
participant Pay as "PaymentService"
participant Inv as "Inventory"
Att->>Routes : POST /register
Routes->>Svc : _registration_gate_error(...)
alt Paid
Routes->>Pay : process_ticket_purchase(...)
Pay->>Inv : decrement_capacity(...)
Pay-->>Routes : registrations
else Free
Routes->>Inv : decrement_capacity(...)
Inv-->>Routes : ok
end
Routes-->>Att : success
```

**Diagram sources**
- [routes.py:659-800](file://app/events/routes.py#L659-L800)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [inventory.py:190-287](file://app/events/inventory.py#L190-L287)

#### Organizer Dashboard Operations
- Organizer dashboard loads stats, registrations, and analytics for a specific event.
- Export attendees to CSV and scanner interface for check-in are available.

```mermaid
sequenceDiagram
participant Org as "Organizer"
participant Routes as "Events Routes"
participant Svc as "EventService"
Org->>Routes : GET /organizer/dashboard/<identifier>
Routes->>Svc : get_event_stats(...)
Svc-->>Routes : stats + registrations
Routes-->>Org : dashboard template
```

**Diagram sources**
- [routes.py:297-316](file://app/events/routes.py#L297-L316)

## Dependency Analysis
- Events depends on Identity for users, Auth for roles/permissions, Wallet for payments, and Notifications for messaging.
- Coordination with Accommodation and Transport is permission-gated and does not own their records.
- Inventory centralizes seat mutation to prevent overselling and race conditions.

```mermaid
graph TB
Events["Events"] --> Identity["Identity Users"]
Events --> Auth["Auth Roles"]
Events --> Wallet["Wallet Payments"]
Events --> Notifications["Notifications"]
Events -. "coordination perms" .-> Accommodation["Accommodation"]
Events -. "coordination perms" .-> Transport["Transport"]
```

**Diagram sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [payment_service.py:24-689](file://app/events/payment_service.py#L24-L689)
- [guest_management.py:1-800](file://app/events/guest_management.py#L1-L800)

**Section sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [payment_service.py:24-689](file://app/events/payment_service.py#L24-L689)
- [guest_management.py:1-800](file://app/events/guest_management.py#L1-L800)

## Performance Considerations
- Use Redis-backed singleflight for availability snapshots to avoid cache stampedes during onsales.
- Atomic conditional UPDATE prevents serialization anomalies and overselling under READ COMMITTED.
- Deadlock/serialization retries protect reserve/confirm transactions under hot onsales.
- Presentation caching is optional; mutation paths bypass cache to ensure live capacity reads.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If registration fails after payment, verify compensating refund and capacity release paths in payment service.
- For high-demand scenarios, check global/per-event sale mode in Redis and ensure SaleGuard responses are handled by clients.
- When availability appears stale, invalidate registration availability cache and recompute snapshot.
- For moderation issues, ensure no open content flags block publishing and that transition permissions are correct.

**Section sources**
- [payment_service.py:233-276](file://app/events/payment_service.py#L233-L276)
- [sale_guard.py:82-133](file://app/events/sale_guard.py#L82-L133)
- [services.py:440-447](file://app/events/services.py#L440-L447)
- [services.py:119-125](file://app/events/services.py#L119-L125)

## Conclusion
The Events domain provides a robust, secure, and scalable foundation for event lifecycle management, attendee coordination, and ticketing. It maintains clear boundaries with Accommodation and Transport while integrating tightly with Wallet and Notifications. Atomic inventory controls, permission-gated coordination, and configurable sale modes ensure safe operations even under high demand. Organizers gain powerful dashboards and tools, while attendees experience reliable registration and access control.