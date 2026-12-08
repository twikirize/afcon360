# Host Dashboard & Operations

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [marketplace_service.py](file://app/accommodation/services/marketplace_service.py)
- [dashboard.html](file://templates/accommodation/host/dashboard.html)
- [calendar.html](file://templates/accommodation/host/calendar.html)
- [earnings.html](file://templates/accommodation/host/earnings.html)
- [booking_detail.html](file://templates/accommodation/host/booking_detail.html)
- [financials.html](file://templates/accommodation/admin/financials.html)
- [implement_host dashboard.md](file://implement_host dashboard.md)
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
This document explains the Host Dashboard and Operations for accommodation hosts. It covers the host management interface, property overview, booking calendar, earnings summary, quick actions, property management features, booking administration, calendar availability management, earnings tracking, guest communication tools, review management, reporting, mobile-responsive design considerations, and accessibility compliance. The content is grounded in the repository’s routes, services, templates, and implementation notes.

## Project Structure
The host-facing functionality is implemented under the accommodation module:
- Routes define endpoints for the host dashboard, calendar, earnings, and booking operations.
- Services compute dashboard data, analytics, revenue summaries, and calendar snapshots.
- Templates render the host UI including dashboards, calendars, earnings, and booking details.

```mermaid
graph TB
subgraph "Host UI"
T1["dashboard.html"]
T2["calendar.html"]
T3["earnings.html"]
T4["booking_detail.html"]
end
subgraph "Accommodation Module"
R1["routes.py<br/>host_dashboard, host_calendar, host_earnings"]
S1["host_service.py<br/>get_dashboard_data, get_property_calendar_snapshot"]
S2["marketplace_service.py<br/>get_host_earnings, get_host_payout_history"]
end
T1 --> R1
T2 --> R1
T3 --> R1
T4 --> R1
R1 --> S1
R1 --> S2
```

**Diagram sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

**Section sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

## Core Components
- Host Dashboard route renders the main dashboard with listings, upcoming bookings, stats, revenue summary, monthly revenue, ratings, views, conversion rate, insights, and advanced analytics.
- Calendar route provides a month view with property-level blocked dates, bookings, and availability indicators.
- Earnings route shows host earnings and payout history via marketplace service.
- Booking detail route displays booking information, commission, and QR pass for check-in verification.

Key responsibilities:
- Route handlers orchestrate context resolution, authorization, and template rendering.
- Service layer computes metrics, analytics, and calendar snapshots.
- Templates present property overview, booking calendar, earnings summary, and quick actions.

**Section sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

## Architecture Overview
The host dashboard follows a clear separation between presentation (templates), routing (Flask endpoints), and business logic (services). Data flows from database models through services to routes and finally to templates. Advanced analytics are computed by dedicated methods within the service layer.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Route as "routes.py<br/>host_dashboard"
participant Service as "host_service.py<br/>get_dashboard_data"
participant Template as "dashboard.html"
Browser->>Route : GET /host/dashboard
Route->>Service : get_dashboard_data(owner_user_id|owner_org_id)
Service-->>Route : {stats, properties, bookings, revenue_summary,<br/>monthly_revenue, insights, advanced_metrics,...}
Route->>Template : render_template(...context...)
Template-->>Browser : Host Dashboard UI
```

**Diagram sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [dashboard.html](file://templates/accommodation/host/dashboard.html)

## Detailed Component Analysis

### Host Dashboard Layout and Property Overview
- The dashboard route resolves the active host context, ensures identity, and gathers comprehensive data:
  - Properties list and status breakdown (active, pending_review, draft, suspended).
  - Stats: total listings, occupancy rate, average price, reviews, views, response rate, conversion rate.
  - Upcoming and recent bookings scoped to the host’s properties.
  - Revenue summary by currency and monthly revenue series for charts.
  - Advanced analytics: performance metrics, guest intelligence, competitive intelligence, revenue forecast, channel performance, seasonal trends, booking velocity, AI insights.
- Blocked dates for temporary holds are fetched and passed to the template.

```mermaid
flowchart TD
Start(["GET /host/dashboard"]) --> Resolve["Resolve host context<br/>and identity"]
Resolve --> Gather["Gather dashboard data<br/>via HostService.get_dashboard_data"]
Gather --> Blocked["Fetch blocked dates<br/>for host properties"]
Blocked --> Render["Render dashboard.html<br/>with stats, listings, bookings,<br/>revenue, insights, advanced metrics"]
Render --> End(["UI displayed"])
```

**Diagram sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)

**Section sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)

### Booking Administration Interface
- Booking detail page shows booking metadata, property info, commission, and a QR pass for check-in verification.
- Authorization checks ensure only authorized hosts can manage bookings.
- Quick actions include check-in handling and release of temporary holds on dates.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Route as "routes.py<br/>host_booking_detail"
participant Service as "BookingService/SearchService"
participant Template as "booking_detail.html"
Browser->>Route : GET /host/booking/{id}
Route->>Service : Load booking + property + commission
Service-->>Route : booking, property, commission
Route->>Template : render booking_detail.html
Template-->>Browser : Booking details + QR pass
```

**Diagram sources**
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)
- [booking_detail.html](file://templates/accommodation/host/booking_detail.html)

**Section sources**
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)

### Calendar View and Availability Management
- The calendar route loads a month window and calls the service to produce a snapshot containing:
  - Days with status (available, booked, blocked), blocked reasons, and per-day bookings.
  - Bookings overlapping the window and blocked dates (manual blocks).
  - Optional scoping by room type and inventory blocks for multi-unit properties.
- The template renders the calendar payload for interactive availability management.

```mermaid
flowchart TD
CStart(["GET /host/calendar?month&property_id&room_type_id"]) --> ResolveMonth["Resolve month window"]
ResolveMonth --> Snapshot["HostService.get_property_calendar_snapshot"]
Snapshot --> Payload{"Build days array:<br/>status, blocked_reason, bookings"}
Payload --> RenderCalendar["Render calendar.html<br/>with payload"]
RenderCalendar --> CEnd(["Interactive calendar UI"])
```

**Diagram sources**
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [calendar.html](file://templates/accommodation/host/calendar.html)

**Section sources**
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)

### Earnings Tracking and Payout History
- The earnings route retrieves host earnings and payout history using the marketplace service.
- The template presents earnings totals, payout history, and related financials.
- Admin financials template includes recent transactions with commission and host payout columns.

```mermaid
sequenceDiagram
participant Browser as "Browser"
participant Route as "routes.py<br/>host_earnings"
participant Marketplace as "marketplace_service.py"
participant Template as "earnings.html"
Browser->>Route : GET /host/earnings
Route->>Marketplace : get_host_earnings(host_user_id)
Route->>Marketplace : get_host_payout_history(host_user_id)
Marketplace-->>Route : earnings, payout_history
Route->>Template : render earnings.html
Template-->>Browser : Earnings & payouts UI
```

**Diagram sources**
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)
- [earnings.html](file://templates/accommodation/host/earnings.html)
- [financials.html](file://templates/accommodation/admin/financials.html)

**Section sources**
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

### Reporting Features: Occupancy, Revenue Analytics, Performance Metrics
- Dashboard data includes occupancy rate, average price, total views, conversion rate, and response rate.
- Monthly revenue series supports trend analysis.
- Advanced analytics provide performance metrics (ADR, RevPAR, lead time, cancellation rate), guest intelligence (repeat guest rate, LTV, satisfaction trend), competitive intelligence, revenue forecasts, channel performance, seasonal trends, and booking velocity.

```mermaid
classDiagram
class HostService {
+get_dashboard_data(owner_user_id, owner_org_id) Dict
+get_advanced_analytics(owner_user_id, owner_org_id, properties) Dict
+get_property_calendar_snapshot(property_id, start_date, end_date, room_type_id) Dict
-_calculate_occupancy(properties) float
-_calculate_avg_price(properties) float
-_calculate_avg_rating(properties) float
-_calculate_conversion_rate(properties) float
-_calculate_monthly_revenue(bookings_query, owner_user_id, owner_org_id) List
}
class Routes {
+host_dashboard()
+host_calendar()
+host_earnings()
}
Routes --> HostService : "uses"
```

**Diagram sources**
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:560-759](file://app/accommodation/services/host_service.py#L560-L759)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)

**Section sources**
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:560-759](file://app/accommodation/services/host_service.py#L560-L759)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)

### Guest Communication Tools, Review Management, and Rating System
- Reviews and ratings are surfaced in dashboard stats (total reviews, average rating) and used in insights generation.
- Booking detail includes commission and QR pass for check-in verification, supporting host-guest interactions at arrival.
- The dashboard exposes response rate metrics to help hosts monitor communication performance.

[No sources needed since this section summarizes existing fields without analyzing specific files]

### Mobile-Responsive Design and Accessibility Compliance
- Implementation notes highlight responsive design and mobile optimization across the dashboard.
- The project includes general mobile optimization guidance and static assets for mobile experiences.

**Section sources**
- [implement_host dashboard.md:1-30](file://implement_host dashboard.md#L1-L30)
- [implement_host dashboard.md:1653-1681](file://implement_host dashboard.md#L1653-L1681)

## Dependency Analysis
The host dashboard depends on:
- Flask routes for endpoint handling and template rendering.
- Host service for data aggregation, analytics, and calendar snapshots.
- Marketplace service for earnings and payout history.
- Templates for UI composition.

```mermaid
graph LR
A["routes.py"] --> B["host_service.py"]
A --> C["marketplace_service.py"]
A --> D["dashboard.html"]
A --> E["calendar.html"]
A --> F["earnings.html"]
A --> G["booking_detail.html"]
```

**Diagram sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

**Section sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)
- [host_service.py:360-508](file://app/accommodation/services/host_service.py#L360-L508)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)
- [marketplace_service.py:1673-1701](file://app/accommodation/services/marketplace_service.py#L1673-L1701)

## Performance Considerations
- Queries are capped before loading into memory (e.g., upcoming bookings limited to 10 rows).
- Monthly revenue calculation iterates over the last 12 months efficiently using grouped queries.
- Calendar snapshot builds day-by-day arrays with precomputed blocked maps and filtered bookings.
- Advanced analytics compute multiple dimensions (performance, guest intelligence, competitive intelligence, forecasting) but reuse base booking query sets where possible.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Unauthorized access to booking or property pages: Ensure the current user has host identity and appropriate ownership/organization permissions.
- Missing blocked dates: Verify that blocked dates exist for the property and fall within the requested window; confirm timezone handling for local today calculations.
- Earnings not showing: Confirm marketplace service returns earnings and payout history for the host user ID.
- Calendar empty: Check that bookings overlap the selected window and that room types/inventory blocks are correctly associated.

**Section sources**
- [routes.py:4692-4770](file://app/accommodation/routes.py#L4692-L4770)
- [routes.py:5199-5253](file://app/accommodation/routes.py#L5199-L5253)
- [routes.py:4806-4822](file://app/accommodation/routes.py#L4806-L4822)
- [routes.py:5916-5945](file://app/accommodation/routes.py#L5916-L5945)
- [host_service.py:1490-1664](file://app/accommodation/services/host_service.py#L1490-L1664)

## Conclusion
The Host Dashboard and Operations provide a comprehensive interface for managing properties, viewing and modifying bookings, controlling availability via a rich calendar, tracking earnings and payouts, and accessing advanced analytics. The architecture cleanly separates concerns between routes, services, and templates, enabling scalable enhancements such as real-time updates, smart insights, and improved mobile experiences.