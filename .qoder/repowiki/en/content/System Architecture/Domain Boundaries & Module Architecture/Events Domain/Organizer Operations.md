# Organizer Operations

<cite>
**Referenced Files in This Document**
- [routes_organizer.py](file://app/events/routes_organizer.py)
- [permissions.py](file://app/events/permissions.py)
- [metrics_service.py](file://app/events/metrics_service.py)
- [models.py](file://app/events/models.py)
- [services.py](file://app/events/services.py)
- [routes.py](file://app/events/routes.py)
- [attendees.html](file://templates/events/organizer/attendees.html)
- [analytics.html](file://templates/events/organizer/analytics.html)
- [scanner.html](file://templates/events/organizer/scanner.html)
- [dispatch_universal.html](file://templates/events/organizer/dispatch_universal.html)
- [events_hub.html](file://templates/events/events_hub.html)
- [user_dashboard.html](file://templates/user/user_dashboard.html)
- [seed_roles.py](file://app/auth/seed_roles.py)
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
This document explains the Organizer Operations subsystem for event management, analytics, and administrative functions. It covers the organizer role system with permissions, the organizer dashboard, attendee management tools, analytics and reporting, operational check-in workflows, and the permission model that controls access levels. The content is grounded in the codebase and includes diagrams to visualize flows and relationships.

## Project Structure
Organizer operations are implemented across a small set of focused modules:
- Routes and dispatchers for the organizer hub and per-event tools
- Permission and role resolution for event-level staff and platform roles
- Metrics service for analytics and reporting
- Event models and services for registrations, assignments, and attendance
- Templates for dashboards, attendees, analytics, and scanner UIs

```mermaid
graph TB
subgraph "Organizer Hub"
R_ORG["routes_organizer.py"]
T_DISP["dispatch_universal.html"]
end
subgraph "Per-Event Tools"
R_EVT["routes.py"]
T_ATT["attendees.html"]
T_ANA["analytics.html"]
T_SCAN["scanner.html"]
end
subgraph "Permissions & Roles"
P_PERM["permissions.py"]
P_SEED["seed_roles.py"]
end
subgraph "Data & Analytics"
M_MODELS["models.py"]
M_SERV["services.py"]
M_METRICS["metrics_service.py"]
end
R_ORG --> T_DISP
R_ORG --> R_EVT
R_EVT --> T_ATT
R_EVT --> T_ANA
R_EVT --> T_SCAN
R_EVT --> M_SERV
R_EVT --> M_METRICS
P_PERM --> R_EVT
P_PERM --> R_ORG
M_SERV --> M_MODELS
M_METRICS --> M_MODELS
```

**Diagram sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [routes.py:567-599](file://app/events/routes.py#L567-L599)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [models.py:1-200](file://app/events/models.py#L1-L200)
- [services.py:1-200](file://app/events/services.py#L1-L200)
- [dispatch_universal.html:30-58](file://templates/events/organizer/dispatch_universal.html#L30-L58)
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)

**Section sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [routes.py:567-599](file://app/events/routes.py#L567-L599)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [models.py:1-200](file://app/events/models.py#L1-L200)
- [services.py:1-200](file://app/events/services.py#L1-L200)
- [dispatch_universal.html:30-58](file://templates/events/organizer/dispatch_universal.html#L30-L58)
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)

## Core Components
- Organizer hub routes provide universal entry points to dashboards, scanners, exports, staff management, and waitlist review.
- Permissions define a clear hierarchy from platform owners down to event-level staff, plus granular guest-operation permissions.
- Metrics service computes event, organizer, system-wide, and revenue metrics with explicit timezone handling.
- Models define events, ownership semantics, and registration fields used by dashboards and reports.
- Services implement core event logic including registration, availability, and coordination helpers.
- Templates render the organizer dashboard, attendee lists, analytics charts, and real-time scanner UI.

**Section sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [models.py:1-200](file://app/events/models.py#L1-L200)
- [services.py:1-200](file://app/events/services.py#L1-L200)
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)

## Architecture Overview
The organizer workflow starts at the hub, which lists all events the current user organizes and dispatches to per-event tools. Per-event routes enforce permissions via the permission module and call services and metrics to render dashboards, manage attendees, and run check-ins.

```mermaid
sequenceDiagram
participant U as "Organizer User"
participant H as "Hub Routes<br/>routes_organizer.py"
participant E as "Event Routes<br/>routes.py"
participant P as "Permissions<br/>permissions.py"
participant S as "Services<br/>services.py"
participant M as "Metrics Service<br/>metrics_service.py"
participant DB as "Database"
U->>H : Open Organizer Hub
H->>S : Get organizer events
S->>DB : Query events owned or staffed
DB-->>S : Events list
S-->>H : Events
H-->>U : Dispatch page (dashboards, scanner, export, staff, waitlist)
U->>E : Open per-event tool (dashboard, attendees, analytics, scanner)
E->>P : Resolve roles / permissions
P-->>E : Authorized?
E->>S : Fetch stats / attendees / assignments
S->>DB : Queries
DB-->>S : Data
E->>M : Compute metrics (optional)
M->>DB : Aggregations
DB-->>M : Aggregated data
M-->>E : Metrics
E-->>U : Rendered page
```

**Diagram sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [routes.py:567-599](file://app/events/routes.py#L567-L599)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [services.py:1-200](file://app/events/services.py#L1-L200)

## Detailed Component Analysis

### Organizer Role System and Permissions
- Role hierarchy spans platform owner/super_admin/admin/event_manager down to org_owner/org_admin, event organiser, co_organizer, steward, volunteer.
- Granular guest-operation permissions group capabilities such as guest management, coordination, wallet/allowance, journey, groups, communication, audit/compliance, and check-in.
- Default bundles map roles to permission sets; authorities receive all permissions.
- Event-level staff action map supports legacy actions like check_in.
- Seed roles include organization-level permissions for viewing/managing events, staff, analytics, tickets, and check-in.

```mermaid
classDiagram
class Permissions {
+resolve_user_roles(user, event) set
+has_guest_operation_permission(user, event, perm) bool
+get_event_guest_permissions(user, event) dict
+can_manage_event(user, event) bool
+can_view_coordination(user, event) bool
+can_manage_coordination(user, event) bool
+can_assign_accommodation(user, event) bool
+can_assign_transport(user, event) bool
+can_cancel_assignment(user, event, capability) bool
}
class SeedRoles {
+org.events.view
+org.events.manage
+org.events.staff.manage
+org.events.analytics
+org.events.tickets.manage
+org.events.checkin
}
Permissions --> SeedRoles : "uses org perms"
```

**Diagram sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [seed_roles.py:255-279](file://app/auth/seed_roles.py#L255-L279)

**Section sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [seed_roles.py:255-279](file://app/auth/seed_roles.py#L255-L279)

### Organizer Dashboard and Universal Dispatch
- The hub provides universal endpoints for dashboards, scanner, export, staff, and waitlist.
- Each endpoint fetches organizer events and renders a shared dispatch template with quick-action cards.
- Waitlist counts are aggregated and shown as badges on event cards.

```mermaid
flowchart TD
Start(["Open Organizer Hub"]) --> FetchEvents["Fetch organizer events"]
FetchEvents --> RenderDispatch["Render dispatch page"]
RenderDispatch --> ChooseTool{"Choose tool"}
ChooseTool --> |Dashboard| OpenDash["Open per-event dashboard"]
ChooseTool --> |Scanner| OpenScan["Open per-event scanner"]
ChooseTool --> |Export| OpenExport["Open per-event export"]
ChooseTool --> |Staff| OpenStaff["Open per-event staff"]
ChooseTool --> |Waitlist| OpenWait["Open per-event dashboard with waitlist badge"]
OpenDash --> End(["Done"])
OpenScan --> End
OpenExport --> End
OpenStaff --> End
OpenWait --> End
```

**Diagram sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [dispatch_universal.html:30-58](file://templates/events/organizer/dispatch_universal.html#L30-L58)

**Section sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [dispatch_universal.html:30-58](file://templates/events/organizer/dispatch_universal.html#L30-L58)

### Attendee Management Tools
- Attendee list template shows registration number, name, email, ticket type, status, checked-in time, and actions.
- Export route allows exporting attendee lists.
- Assignment utilities support CSV generation and coordination views.

```mermaid
sequenceDiagram
participant Org as "Organizer"
participant AttView as "Attendees Template"
participant Route as "Export Route"
participant Svc as "Services"
participant DB as "Database"
Org->>AttView : View Attendees
AttView->>Svc : Load registrations
Svc->>DB : Query EventRegistration
DB-->>Svc : Registrations
Svc-->>AttView : List
Org->>Route : Export CSV
Route->>Svc : Build CSV
Svc->>DB : Query registrations
DB-->>Svc : Data
Svc-->>Route : CSV stream
Route-->>Org : Download
```

**Diagram sources**
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [routes.py:595-599](file://app/events/routes.py#L595-L599)
- [assignment.py:906-937](file://app/events/assignment.py#L906-L937)

**Section sources**
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [routes.py:595-599](file://app/events/routes.py#L595-L599)
- [assignment.py:906-937](file://app/events/assignment.py#L906-L937)

### Analytics and Reporting System
- Analytics template displays total registrations, check-in rate, daily trends, ticket breakdown, and demographics.
- Metrics service computes:
  - Event metrics: daily trend, payment breakdown, ticket breakdown, geographic distribution, waitlist count, check-in rate.
  - Organizer metrics: aggregate across owned/staffed events, top events, revenue, checked-in totals.
  - System-wide metrics: event creation trends, status/category breakdowns.
  - Revenue metrics: daily revenue, category revenue, average transaction value.

```mermaid
flowchart TD
A["Request Metrics"] --> B["Resolve Timezone"]
B --> C{"Scope?"}
C --> |Event| D["Aggregate EventRegistrations<br/>by venue timezone"]
C --> |Organizer| E["Union Owned + Staffed Events"]
C --> |System| F["All Events Created in Period"]
D --> G["Compute Trends, Payments, Tickets, Geo, Waitlist"]
E --> H["Sum Registrations, Revenue, Checked-In"]
F --> I["Status/Category Breakdowns, Daily Creation"]
G --> J["Return Event Metrics"]
H --> K["Return Organizer Metrics"]
I --> L["Return System Metrics"]
```

**Diagram sources**
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)

**Section sources**
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)

### Check-In Management and Real-Time Monitoring
- Scanner template integrates QR scanning, manual entry fallback, and real-time stats polling.
- Check-in stats API enforces organizer/system-admin authorization and returns totals and recent check-ins.

```mermaid
sequenceDiagram
participant Scanner as "Scanner UI"
participant API as "Check-In Stats API"
participant Auth as "Permission Check"
participant DB as "Database"
Scanner->>API : GET /api/<slug>/checkin-stats
API->>Auth : Verify organizer/system admin
Auth-->>API : Allowed
API->>DB : Count registered/checked-in, recent scans
DB-->>API : Counts + recent
API-->>Scanner : JSON stats
Scanner->>API : POST check-in (QR token)
API->>DB : Update registration status
DB-->>API : Success
API-->>Scanner : Result
```

**Diagram sources**
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)

**Section sources**
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)

### Event Promotion, Marketing Integrations, and Audience Targeting
- The codebase exposes attendee export and analytics views suitable for building marketing segments and tracking campaign performance.
- Demographics and ticket-type breakdowns inform targeting strategies.
- Communication-related permissions exist for notifying guests and sending bulk messages.

[No sources needed since this section synthesizes existing features without analyzing specific files]

### Operational Tasks: Check-In, Badge Printing, and Real-Time Monitoring
- Check-in is supported via QR scanner and manual entry.
- Registration confirmation templates include print actions for tickets/badges.
- Real-time monitoring is provided through the check-in stats endpoint and live UI updates.

**Section sources**
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [events_hub.html:841-868](file://templates/events/events_hub.html#L841-L868)

### Permission System Summary
- Platform roles: owner, super_admin, admin, event_manager.
- Organization roles: org_owner, org_admin.
- Event roles: organiser, co_organizer, steward, volunteer.
- Guest operation permissions grouped into functional areas with default bundles per role.
- Seed roles define organization-level permissions for events, staff, analytics, tickets, and check-in.

**Section sources**
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [seed_roles.py:255-279](file://app/auth/seed_roles.py#L255-L279)

## Dependency Analysis
```mermaid
graph LR
R_ORG["routes_organizer.py"] --> S["services.py"]
R_EVT["routes.py"] --> S
R_EVT --> P["permissions.py"]
R_EVT --> M["metrics_service.py"]
S --> MD["models.py"]
M --> MD
T_ATT["attendees.html"] --> R_EVT
T_ANA["analytics.html"] --> R_EVT
T_SCAN["scanner.html"] --> R_EVT
```

**Diagram sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [routes.py:567-599](file://app/events/routes.py#L567-L599)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [services.py:1-200](file://app/events/services.py#L1-L200)
- [models.py:1-200](file://app/events/models.py#L1-L200)
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)

**Section sources**
- [routes_organizer.py:1-109](file://app/events/routes_organizer.py#L1-L109)
- [routes.py:567-599](file://app/events/routes.py#L567-L599)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [permissions.py:1-800](file://app/events/permissions.py#L1-L800)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)
- [services.py:1-200](file://app/events/services.py#L1-L200)
- [models.py:1-200](file://app/events/models.py#L1-L200)
- [attendees.html:94-126](file://templates/events/organizer/attendees.html#L94-L126)
- [analytics.html:1-129](file://templates/events/organizer/analytics.html#L1-L129)
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)

## Performance Considerations
- Use venue-local timezones consistently for daily trends and revenue grouping to avoid off-by-one errors across regions.
- Prefer aggregated SQL queries for metrics rather than client-side loops to reduce payload size and server load.
- Cache frequent read-only aggregates where appropriate and invalidate on state changes.
- Limit exported datasets and paginate large attendee lists to prevent memory spikes.
- Ensure check-in stats endpoint remains lightweight; return only necessary fields and limit recent entries.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If the scanner shows “Server Connection Error,” verify CSRF headers and network connectivity to the check-in API.
- If check-in stats show zero values, confirm the user has organizer/system-admin rights and that registrations have valid statuses.
- For missing analytics data, ensure event venue timezone is configured and registrations have timestamps within the selected period.
- When export fails, validate required columns and row constraints in bulk uploads.

**Section sources**
- [scanner.html:1-169](file://templates/events/organizer/scanner.html#L1-L169)
- [routes.py:1293-1330](file://app/events/routes.py#L1293-L1330)
- [metrics_service.py:1-418](file://app/events/metrics_service.py#L1-L418)

## Conclusion
Organizer Operations provide a cohesive system for managing events, attendees, and analytics with strong permission controls. The hub simplifies navigation across tools, while granular permissions ensure precise access control. Analytics and reporting deliver actionable insights, and operational tools like check-in and export streamline day-to-day tasks. Following the patterns and safeguards described here will help maintain reliability, security, and performance as the system scales.