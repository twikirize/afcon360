# Property Analytics API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/accommodation/routes.py)
- [host_service.py](file://app/accommodation/services/host_service.py)
- [accommodation_admin.py](file://app/admin/route_modules/accommodation_admin.py)
- [analytics.html](file://templates/accommodation/admin/analytics.html)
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
This document provides comprehensive API documentation for the property analytics endpoints that power platform-wide accommodation metrics. It focuses on:
- The admin_analytics endpoint for revenue tracking, booking statistics, property distribution, and performance indicators.
- Date range filtering using a configurable report timezone.
- Data aggregation methods used to compute monthly revenue, booking breakdowns by status and type, property type distributions, listing type distributions, and top city rankings.
- Authentication requirements (admin, owner, accommodation_admin roles).
- Timezone handling for report generation.
- HostService.get_admin_dashboard_stats method behavior and its role in the admin dashboard.
- SQL query patterns and performance optimization techniques for large datasets.

## Project Structure
The analytics feature spans route definitions, service logic, and templates:
- Route layer exposes the analytics page and redirects from legacy admin module paths.
- Service layer computes platform-wide stats and advanced analytics.
- Template renders the analytics dashboard with KPIs and charts.

```mermaid
graph TB
Client["Client"] --> AdminRoutes["Accommodation Routes<br/>/admin/analytics"]
AdminRoutes --> HostService["HostService<br/>get_admin_dashboard_stats()"]
AdminRoutes --> DB["Database<br/>Bookings, Properties, Reviews"]
AdminRoutes --> Template["Template<br/>accommodation/admin/analytics.html"]
AdminRedirects["Admin Module Redirects<br/>/accommodation-admin/analytics"] --> AdminRoutes
```

**Diagram sources**
- [routes.py:580-709](file://app/accommodation/routes.py#L580-L709)
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)
- [accommodation_admin.py:118-123](file://app/admin/route_modules/accommodation_admin.py#L118-L123)
- [analytics.html:1-35](file://templates/accommodation/admin/analytics.html#L1-L35)

**Section sources**
- [routes.py:580-709](file://app/accommodation/routes.py#L580-L709)
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)
- [accommodation_admin.py:118-123](file://app/admin/route_modules/accommodation_admin.py#L118-L123)
- [analytics.html:1-35](file://templates/accommodation/admin/analytics.html#L1-L35)

## Core Components
- Admin Analytics Endpoint: Provides platform-wide accommodation analytics including monthly revenue, booking status/type breakdowns, property/listing type distributions, top cities, and summary totals.
- HostService.get_admin_dashboard_stats: Returns platform-wide stats for the admin dashboard, including total properties, bookings, active hosts, average rating, growth percentages, and host status.
- Admin Module Redirects: Legacy routes under /accommodation-admin/* redirect to canonical accommodation endpoints.

Key responsibilities:
- Enforce authentication via required roles.
- Compute time-bounded metrics using a configured IANA timezone.
- Aggregate data through SQL queries and Python-side calculations.
- Render results into the analytics template.

**Section sources**
- [routes.py:580-709](file://app/accommodation/routes.py#L580-L709)
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)
- [accommodation_admin.py:118-123](file://app/admin/route_modules/accommodation_admin.py#L118-L123)

## Architecture Overview
The analytics flow begins at the route layer, which validates roles and builds aggregated data. Timezone-aware date ranges are computed before querying the database. Aggregations include revenue sums, counts by status/type, and top-city ranking. Results are passed to the template for rendering.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Accommodation Routes<br/>admin_analytics()"
participant TZ as "Time Policy<br/>require_iana_timezone()"
participant DB as "Database"
participant Template as "Analytics Template"
Client->>Route : GET /admin/analytics
Route->>TZ : Resolve report timezone
TZ-->>Route : Report zone (IANA)
Route->>DB : Query monthly revenue per month
Route->>DB : Group-by booking status
Route->>DB : Group-by booking type
Route->>DB : Group-by property type
Route->>DB : Group-by listing type
Route->>DB : Top cities by count
Route->>DB : Summary totals (revenue, bookings, properties, reviews, avg rating)
DB-->>Route : Aggregated metrics
Route->>Template : Render with metrics
Template-->>Client : HTML analytics dashboard
```

**Diagram sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)

## Detailed Component Analysis

### Admin Analytics Endpoint (/admin/analytics)
- Purpose: Provide platform-wide accommodation analytics for admins, owners, and accommodation admins.
- Authentication: Requires login and one of the roles: admin, owner, accommodation_admin.
- Timezone Handling: Uses a configurable IANA timezone (ACCOMMODATION_REPORT_TIMEZONE, default UTC) to compute today’s date and monthly windows.
- Data Aggregation:
  - Monthly Revenue: Sum of total_amount for confirmed/checked_in/checked_out bookings over the last 12 months.
  - Booking Status Breakdown: Count grouped by booking status.
  - Booking Type Breakdown: Count grouped by booking_type.
  - Property Type Breakdown: Count grouped by property_type for non-deleted properties.
  - Listing Type Breakdown: Count grouped by listing_type for non-deleted properties.
  - Top Cities: Top 8 cities by active, non-deleted property count.
  - Summary Totals: Total revenue, total bookings, total properties, total published reviews, average rating.

Example outputs:
- Revenue reports: monthly_revenue array with month labels and amounts.
- Booking breakdowns: booking_status_breakdown and booking_type_breakdown arrays.
- Property distributions: property_type_breakdown and listing_type_breakdown arrays.
- Top city rankings: top_cities array with city names and counts.

```mermaid
flowchart TD
Start(["Request /admin/analytics"]) --> Auth["Require login + role<br/>admin|owner|accommodation_admin"]
Auth --> TZ["Resolve report timezone<br/>config ACCOMMODATION_REPORT_TIMEZONE"]
TZ --> MonthlyRev["Compute monthly revenue<br/>last 12 months"]
MonthlyRev --> StatusBreak["Group-by booking status"]
StatusBreak --> TypeBreak["Group-by booking type"]
TypeBreak --> PropTypeBreak["Group-by property type"]
PropTypeBreak --> ListingTypeBreak["Group-by listing type"]
ListingTypeBreak --> TopCities["Top 8 cities by count"]
TopCities --> Totals["Summary totals<br/>revenue/bookings/properties/reviews/rating"]
Totals --> Render["Render analytics template"]
Render --> End(["Response"])
```

**Diagram sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)

**Section sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)

### HostService.get_admin_dashboard_stats
- Purpose: Return platform-wide accommodation stats for the admin dashboard.
- Behavior:
  - Counts total properties and bookings.
  - Computes active hosts via distinct owner_user_id where properties are active and not deleted.
  - Calculates average rating across rated properties; defaults to a placeholder when none exist.
  - Computes month-over-month growth placeholders for properties and bookings using created_at filters.
  - Derives host_status based on active_hosts and current month bookings.
  - Returns structured dict with keys such as total_properties, total_bookings, active_hosts, average_rating, property_growth, bookings_growth, host_status, rating_change.

Usage:
- Called by the accommodation admin dashboard route to populate dashboard widgets.

```mermaid
classDiagram
class HostService {
+get_admin_dashboard_stats() Dict
+get_advanced_analytics(owner_user_id, owner_org_id, properties) Dict
+get_dashboard_data(owner_user_id, owner_org_id) Dict
+_calculate_monthly_revenue(bookings_query, owner_user_id, owner_org_id) List
+_calc_performance_metrics(properties, revenue_bookings, all_bookings) Dict
+_calc_guest_intelligence(properties, revenue_bookings) Dict
+_calc_competitive_intelligence(properties, performance_metrics) Dict
+_calc_channel_performance(revenue_bookings) List
+_calc_seasonal_trends(revenue_bookings) Dict
+_generate_ai_insights(advanced_metrics, performance_metrics, competitive_intelligence, guest_intelligence) List
}
```

**Diagram sources**
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)
- [host_service.py:691-768](file://app/accommodation/services/host_service.py#L691-L768)
- [host_service.py:773-822](file://app/accommodation/services/host_service.py#L773-L822)
- [host_service.py:827-894](file://app/accommodation/services/host_service.py#L827-L894)
- [host_service.py:899-969](file://app/accommodation/services/host_service.py#L899-L969)
- [host_service.py:1085-1112](file://app/accommodation/services/host_service.py#L1085-L1112)
- [host_service.py:1117-1152](file://app/accommodation/services/host_service.py#L1117-L1152)
- [host_service.py:1157-1286](file://app/accommodation/services/host_service.py#L1157-L1286)

**Section sources**
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)

### Admin Module Redirects
- Purpose: Maintain backward compatibility by redirecting legacy admin module analytics routes to canonical accommodation endpoints.
- Behavior:
  - /accommodation-admin/analytics redirects to accommodation.admin_analytics.
  - Other accommodation-admin routes redirect to their canonical counterparts.

**Section sources**
- [accommodation_admin.py:118-123](file://app/admin/route_modules/accommodation_admin.py#L118-L123)

### Template Rendering
- Purpose: Render the analytics dashboard with KPIs, charts, and navigation links.
- Content:
  - Breadcrumb and title.
  - Live data indicator.
  - Navigation to properties and bookings pages.
  - Placeholder for flash messages and KPI strip.

**Section sources**
- [analytics.html:1-35](file://templates/accommodation/admin/analytics.html#L1-L35)

## Dependency Analysis
- Route dependencies:
  - Requires Flask request context and Jinja2 template rendering.
  - Uses SQLAlchemy session for direct queries and ORM models for aggregations.
  - Imports time policy utility to enforce IANA timezone configuration.
- Service dependencies:
  - HostService depends on SQLAlchemy models (Property, AccommodationBooking) and utility functions for date/time calculations.
  - Advanced analytics depend on review models and additional computations for channel performance and seasonal trends.

```mermaid
graph TB
Routes["Accommodation Routes"] --> TZ["Time Policy Utility"]
Routes --> Models["SQLAlchemy Models<br/>Property, AccommodationBooking, Review"]
Routes --> Session["SQLAlchemy Session"]
Routes --> Template["Jinja2 Template"]
Services["HostService"] --> Models
Services --> Session
```

**Diagram sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)

**Section sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)
- [host_service.py:511-595](file://app/accommodation/services/host_service.py#L511-L595)

## Performance Considerations
- Use SQL-level aggregations (SUM, COUNT, GROUP BY) to minimize application memory usage.
- Filter early with is_deleted and is_active flags to reduce dataset size.
- Limit top cities to a fixed number (e.g., 8) to avoid large result sets.
- For large datasets:
  - Ensure indexes on created_at, status, property_id, and city columns.
  - Avoid loading full entity graphs; select only needed fields.
  - Cache frequently accessed aggregates if appropriate (e.g., monthly revenue snapshots).
  - Consider partitioning or materialized views for historical reporting.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Authentication failures:
  - Ensure the user has one of the required roles: admin, owner, accommodation_admin.
  - Verify login state and role assignment.
- Timezone issues:
  - Confirm ACCOMMODATION_REPORT_TIMEZONE is set to a valid IANA timezone.
  - Validate that require_iana_timezone resolves correctly.
- Empty or unexpected metrics:
  - Check that bookings have statuses in the expected set (confirmed, checked_in, checked_out).
  - Verify property and listing types are populated and not deleted.
  - Ensure reviews are published when computing average ratings.

**Section sources**
- [routes.py:589-709](file://app/accommodation/routes.py#L589-L709)

## Conclusion
The property analytics API provides robust platform-wide metrics for accommodation operations. It enforces strict role-based access, uses timezone-aware date ranges, and leverages efficient SQL aggregations to deliver actionable insights. HostService.get_admin_dashboard_stats complements the endpoint by supplying core dashboard statistics. Proper indexing and caching strategies can further optimize performance for large datasets.

[No sources needed since this section summarizes without analyzing specific files]