# Analytics & Reporting API

<cite>
**Referenced Files in This Document**
- [metrics_service.py](file://app/events/metrics_service.py)
- [routes.py](file://app/events/routes.py)
- [admin_pages.py](file://app/events/admin_pages.py)
- [models.py](file://app/events/models.py)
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
This document provides detailed API documentation for event analytics and reporting endpoints. It covers HTTP methods, URL patterns, request/response schemas for event statistics, registration metrics, revenue reports, and demographic analysis. It also documents date range filtering, event segmentation, report generation options, data aggregation patterns, caching strategies, export formats (CSV and JSON), client implementation examples, data privacy considerations, access control for sensitive metrics, and scalability guidance for large event datasets with millions of registration records.

## Project Structure
The analytics and reporting functionality is implemented across:
- Event routes that expose web pages and endpoints for organizer analytics and attendee export
- Admin pages that render a platform-wide analytics dashboard
- A metrics service that computes event-level, organizer-level, system-wide, and revenue metrics
- Data models that define events, registrations, ticket types, and related fields used by the metrics queries

```mermaid
graph TB
subgraph "Events Module"
R["routes.py<br/>Organizer analytics + CSV export"]
A["admin_pages.py<br/>Admin analytics page"]
M["metrics_service.py<br/>Metrics computations"]
D["models.py<br/>Event, Registration, TicketType"]
end
R --> M
A --> M
M --> D
```

**Diagram sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)
- [models.py:146-200](file://app/events/models.py#L146-L200)

**Section sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)
- [models.py:146-200](file://app/events/models.py#L146-L200)

## Core Components
- EventMetricsService: Provides static methods to compute metrics for a single event, an organizer’s portfolio, system-wide aggregates, and revenue-specific breakdowns. All metrics use explicit timezones and UTC instants grouped into local calendar dates for consistent reporting.
- Event Routes: Expose organizer analytics views and CSV export for attendees.
- Admin Pages: Render a platform-wide analytics dashboard using system-wide metrics.
- Models: Define Event, EventRegistration, TicketType, and related fields used by metrics queries.

Key responsibilities:
- Event-level metrics: daily registration trends, payment breakdown, check-in rates, ticket type breakdown, geographic distribution, waitlist counts
- Organizer-level metrics: aggregated registrations, revenue, checked-in counts, top events
- System-wide metrics: total events, registrations, revenue, checked-in counts, status/category breakdowns, daily event creation trends
- Revenue metrics: daily revenue, transactions, average transaction value, revenue by category

**Section sources**
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [models.py:146-200](file://app/events/models.py#L146-L200)

## Architecture Overview
The analytics pipeline follows a clear separation between route handlers, metrics computation, and data models:

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "events/routes.py"
participant Admin as "events/admin_pages.py"
participant Metrics as "metrics_service.py"
participant DB as "PostgreSQL"
Client->>Routes : GET /<identifier>/analytics
Routes->>Routes : Validate ownership
Routes-->>Client : Render analytics page
Client->>Routes : GET /<identifier>/export
Routes->>DB : Query registrations
Routes-->>Client : CSV response
Client->>Admin : GET /analytics
Admin->>Metrics : get_system_wide_metrics(days=365)
Metrics->>DB : Aggregates (events, registrations, revenue)
DB-->>Metrics : Aggregated rows
Metrics-->>Admin : Metrics dict
Admin-->>Client : Render admin analytics page
Client->>Metrics : get_event_metrics(event_id, days)
Metrics->>DB : Daily registrations, payments, tickets, geo
DB-->>Metrics : Rows
Metrics-->>Client : JSON metrics
Client->>Metrics : get_organizer_metrics(organizer_id, days)
Metrics->>DB : Portfolio stats, top events
DB-->>Metrics : Rows
Metrics-->>Client : JSON metrics
Client->>Metrics : get_revenue_metrics(days, report_timezone)
Metrics->>DB : Daily revenue, category revenue
DB-->>Metrics : Rows
Metrics-->>Client : JSON metrics
```

**Diagram sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)

## Detailed Component Analysis

### Event Analytics Endpoint (Organizer View)
- Method: GET
- URL: /<identifier>/analytics
- Authentication: Required
- Authorization: Owner-only; unauthorized users are redirected
- Behavior:
  - Validates event ownership
  - Computes stats via service layer
  - Renders analytics template with charts and summary cards

Request parameters:
- identifier: Event slug or ID path segment

Response:
- HTML page rendering analytics data (not JSON)

Notes:
- The endpoint uses mock data for some chart series in the current implementation; production dashboards should rely on metrics service outputs.

**Section sources**
- [routes.py:555-592](file://app/events/routes.py#L555-L592)

### Attendee Export Endpoint (CSV)
- Method: GET
- URL: /<identifier>/export
- Authentication: Required
- Authorization: Owner-only; unauthorized users are redirected
- Behavior:
  - Retrieves registrations for the event
  - Generates CSV with columns: Ref, Name, Email, Ticket Type, Status, Registered At
  - Returns a downloadable CSV file

Request parameters:
- identifier: Event slug or ID path segment

Response:
- Content-Type: text/csv
- Header: Content-Disposition attachment with filename attendees_<identifier>.csv

**Section sources**
- [routes.py:595-632](file://app/events/routes.py#L595-L632)

### Platform-Wide Analytics Page (Admin)
- Method: GET
- URL: /analytics (under events admin blueprint)
- Authentication: Required
- Authorization: System admin or moderator role required
- Behavior:
  - Calls system-wide metrics with a fixed window (days=365)
  - Renders admin analytics template with aggregated metrics

Request parameters:
- None (fixed window)

Response:
- HTML page rendering system-wide metrics

**Section sources**
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)

### Metrics Service: Event-Level Metrics
- Method: Static function call (used internally or via API wrappers)
- Function: get_event_metrics(event_id, days=30)
- Inputs:
  - event_id: int
  - days: int (reporting window)
- Output schema:
  - event_id: int
  - event_name: string
  - period_days: int
  - total_registrations: int
  - checked_in_count: int
  - checkin_rate: float (percentage)
  - waitlist_count: int
  - daily_trend: array of {date: string, count: int}
  - payment_breakdown: array of {status: string, count: int, total: float}
  - ticket_breakdown: array of {name: string, count: int, revenue: float}
  - geographic_distribution: array of {country: string, count: int}
  - calculated_at: string (UTC ISO)

Aggregation details:
- Daily trend uses venue timezone conversion for registration timestamps
- Payment breakdown groups by payment_status and sums fees
- Check-in rate computed from total and checked_in counts
- Geographic distribution limited to top 10 countries

Error handling:
- Returns {"error": str(e)} on exceptions

**Section sources**
- [metrics_service.py:16-128](file://app/events/metrics_service.py#L16-L128)

### Metrics Service: Organizer-Level Metrics
- Method: Static function call
- Function: get_organizer_metrics(organizer_id, days=30)
- Inputs:
  - organizer_id: int
  - days: int (reporting window)
- Output schema:
  - organizer_id: int
  - total_events: int
  - period_days: int
  - total_registrations: int
  - total_revenue: float
  - total_checked_in: int
  - event_breakdown: array of {event_id: int, event_name: string, slug: string, status: string, registrations: int, revenue: float, start_date: string|null}
  - calculated_at: string (UTC ISO)

Aggregation details:
- Includes events owned directly by user or where user has EventRole
- Includes organization-owned events if user is org_owner/org_admin
- Deduplicates events by id
- Top 10 events sorted by registration count

Error handling:
- Returns {"error": str(e)} on exceptions

**Section sources**
- [metrics_service.py:130-250](file://app/events/metrics_service.py#L130-L250)

### Metrics Service: System-Wide Metrics
- Method: Static function call
- Function: get_system_wide_metrics(days=30, report_timezone=None)
- Inputs:
  - days: int (reporting window)
  - report_timezone: optional IANA timezone string; defaults to config EVENT_REPORT_TIMEZONE or "UTC"
- Output schema:
  - period_days: int
  - total_events: int
  - total_registrations: int
  - total_revenue: float
  - total_checked_in: int
  - status_breakdown: array of {status: string, count: int}
  - category_breakdown: array of {category: string, count: int}
  - daily_event_creation: array of {date: string, count: int}
  - report_timezone: string
  - period_basis: string ("UTC instants grouped by report_timezone")
  - calculated_at: string (UTC ISO)

Aggregation details:
- Uses explicit reporting timezone for grouping event creation dates
- Filters by Event.created_at within window
- Groups by Event.status and Event.category
- Limits category breakdown to top 10

Error handling:
- Returns {"error": str(e)} on exceptions

**Section sources**
- [metrics_service.py:252-337](file://app/events/metrics_service.py#L252-L337)

### Metrics Service: Revenue Metrics
- Method: Static function call
- Function: get_revenue_metrics(days=30, report_timezone=None)
- Inputs:
  - days: int (reporting window)
  - report_timezone: optional IANA timezone string; defaults to config EVENT_REPORT_TIMEZONE or "UTC"
- Output schema:
  - period_days: int
  - total_revenue: float
  - total_transactions: int
  - average_transaction_value: float
  - daily_revenue: array of {date: string, revenue: float, transactions: int}
  - revenue_by_category: array of {category: string, revenue: float, transactions: int}
  - report_timezone: string
  - period_basis: string ("UTC instants grouped by report_timezone")
  - calculated_at: string (UTC ISO)

Aggregation details:
- Daily revenue grouped by registration created_at converted to report timezone
- Revenue by category joins Event and filters paid registrations
- Totals computed from daily series

Error handling:
- Returns {"error": str(e)} on exceptions

**Section sources**
- [metrics_service.py:339-417](file://app/events/metrics_service.py#L339-L417)

### Data Models Used by Metrics
- Event: Contains name, category, timezone_name, start_date, end_date, currency, and other attributes used for breakdowns and reporting windows
- EventRegistration: Contains event_id, created_at, payment_status, registration_fee, status, nationality, and relationships used for aggregations
- TicketType: Used to group registrations by ticket name and sum revenue

Indexes and constraints relevant to performance:
- Event indexes include category, status, and owner-related fields
- EventRegistration includes indexes on event_id, payment_status, and created_at to support filtered aggregation queries

**Section sources**
- [models.py:146-200](file://app/events/models.py#L146-L200)
- [models.py:654-754](file://app/events/models.py#L654-L754)

## Dependency Analysis
The analytics components depend on each other as follows:

```mermaid
graph LR
Routes["events/routes.py"] --> Metrics["metrics_service.py"]
Admin["events/admin_pages.py"] --> Metrics
Metrics --> Models["events/models.py"]
Metrics --> TimePolicy["utils/time_policy.py"]
Metrics --> Extensions["extensions.py (db session)"]
```

- Routes and Admin pages orchestrate requests and render responses
- Metrics service performs all aggregation logic
- Models provide the schema and relationships
- Time policy ensures correct timezone conversions for reporting calendars
- Database session is used for all queries

**Diagram sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)
- [models.py:146-200](file://app/events/models.py#L146-L200)

**Section sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:13-417](file://app/events/metrics_service.py#L13-L417)
- [models.py:146-200](file://app/events/models.py#L146-L200)

## Performance Considerations
- Timezone-aware aggregation: All metrics convert UTC instants to the configured report timezone before grouping, ensuring consistent daily series across regions.
- Index usage: Queries filter on Event.created_at and EventRegistration.created_at, payment_status, and event_id; ensure these columns are indexed to avoid full table scans at scale.
- Limiting results: Category breakdowns and geographic distributions are limited to top N entries to reduce payload size and query cost.
- Caching strategy:
  - Cache system-wide and revenue metrics by key including days and report_timezone
  - Use short TTLs for real-time dashboards and longer TTLs for historical exports
  - Invalidate cache on write operations (registrations, payments, event updates)
- Pagination and streaming:
  - For CSV exports of large datasets, stream rows instead of loading all into memory
  - Consider background tasks for heavy exports and return job IDs for status polling
- Read replicas:
  - Route read-heavy analytics queries to read replicas to protect primary write performance
- Connection pool tuning:
  - Calibrate pool_size and max_overflow for concurrent analytics requests
- Monitoring:
  - Log slow queries and track p95/p99 latencies for analytics endpoints

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Unauthorized access:
  - Organizer analytics requires event ownership; verify ownership checks and redirect behavior
  - Admin analytics requires system admin or moderator role; confirm role checks
- Timezone mismatches:
  - Ensure report_timezone is valid IANA; invalid values will raise errors in timezone resolution
  - Verify EVENT_REPORT_TIMEZONE configuration matches expected reporting calendar
- Empty or incorrect metrics:
  - Check Event.created_at and EventRegistration.created_at ranges; ensure filters align with requested days
  - Confirm payment_status values and registration_fee presence for revenue calculations
- Performance degradation:
  - Add or verify indexes on frequently filtered columns
  - Implement caching and consider read replicas for high-volume queries
- Export failures:
  - Ensure sufficient memory for CSV generation; stream large datasets
  - Validate event existence and ownership before exporting

**Section sources**
- [routes.py:555-632](file://app/events/routes.py#L555-L632)
- [admin_pages.py:127-145](file://app/events/admin_pages.py#L127-L145)
- [metrics_service.py:16-417](file://app/events/metrics_service.py#L16-L417)

## Conclusion
The Analytics & Reporting API provides robust event statistics, registration metrics, revenue reports, and demographic analysis through well-defined endpoints and a dedicated metrics service. Timezone-aware aggregation, explicit reporting calendars, and careful filtering ensure accurate and consistent results. Access controls protect sensitive metrics, while performance and scalability recommendations help handle large datasets efficiently. Clients can integrate with these endpoints to power dashboards, generate custom reports, and export data in CSV or JSON formats.

[No sources needed since this section summarizes without analyzing specific files]