# Tracking & Analytics API

<cite>
**Referenced Files in This Document**
- [app/geo/routes.py](file://app/geo/routes.py)
- [app/geo/realtime.py](file://app/geo/realtime.py)
- [app/transport/api/routes.py](file://app/transport/api/routes.py)
- [app/transport/api/dashboard_routes.py](file://app/transport/api/dashboard_routes.py)
- [app/transport/api/analytic_routes.py](file://app/transport/api/analytic_routes.py)
- [app/monitor/routes.py](file://app/monitor/routes.py)
- [static/js/geo/geo-realtime.js](file://static/js/geo/geo-realtime.js)
- [templates/transport/rides/show.html](file://templates/transport/rides/show.html)
- [tests/test_geo_realtime_fallback.cjs](file://tests/test_geo_realtime_fallback.cjs)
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
10. [Appendices](#appendices)

## Introduction
This document provides comprehensive API documentation for tracking and analytics endpoints used by the transport module. It covers:
- Real-time location streaming via Server-Sent Events (SSE) with HTTP fallback
- Trip monitoring endpoints for booking and driver trip lifecycle
- Performance, revenue, and summary analytics endpoints
- Dashboard overview metrics and KPI definitions
- Client integration patterns for live tracking, map visualization, and analytics dashboards
- WebSocket/Socket.IO usage for owner monitoring dashboards
- Data aggregation strategies and performance monitoring capabilities

The goal is to enable clients to implement live tracking, route previews, ETA calculations, progress tracking, and analytics dashboards using well-defined contracts.

## Project Structure
Tracking and analytics are implemented across several modules:
- GEO module exposes SSE location streams, history, activity/demand cells, geocoding, reverse lookup, tiles proxy, and health endpoints
- Transport API registers REST resources including dashboard overview and analytics endpoints
- Realtime layer defines event envelopes, Redis pub/sub channels, and SSE iteration logic
- Frontend assets provide client-side SSE handling and polling fallbacks
- Monitor module renders an owner dashboard that uses Socket.IO for live system events

```mermaid
graph TB
subgraph "GEO Module"
GEO_ROUTES["geo/routes.py"]
GEO_REALTIME["geo/realtime.py"]
end
subgraph "Transport API"
TAPI_ROUTES["transport/api/routes.py"]
DASH["transport/api/dashboard_routes.py"]
ANALYTICS["transport/api/analytic_routes.py"]
end
subgraph "Monitoring"
MONITOR["monitor/routes.py"]
end
subgraph "Frontend"
JS_CLIENT["static/js/geo/geo-realtime.js"]
RIDE_TEMPLATE["templates/transport/rides/show.html"]
end
GEO_ROUTES --> GEO_REALTIME
TAPI_ROUTES --> DASH
TAPI_ROUTES --> ANALYTICS
JS_CLIENT --> GEO_ROUTES
RIDE_TEMPLATE --> GEO_ROUTES
MONITOR --> |"SocketIO"| MONITOR
```

**Diagram sources**
- [app/geo/routes.py:1-800](file://app/geo/routes.py#L1-L800)
- [app/geo/realtime.py:1-266](file://app/geo/realtime.py#L1-L266)
- [app/transport/api/routes.py:1-267](file://app/transport/api/routes.py#L1-L267)
- [app/transport/api/dashboard_routes.py:1-374](file://app/transport/api/dashboard_routes.py#L1-L374)
- [app/transport/api/analytic_routes.py:1-438](file://app/transport/api/analytic_routes.py#L1-L438)
- [app/monitor/routes.py:1-38](file://app/monitor/routes.py#L1-L38)
- [static/js/geo/geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [templates/transport/rides/show.html:768-797](file://templates/transport/rides/show.html#L768-L797)

**Section sources**
- [app/geo/routes.py:1-800](file://app/geo/routes.py#L1-L800)
- [app/transport/api/routes.py:1-267](file://app/transport/api/routes.py#L1-L267)

## Core Components
- Location Streaming (SSE): Authorized per-entity stream delivering snapshot then live updates; degraded state when realtime channel unavailable
- Location History: Chronological observation list for a single entity
- Activity/Demand Cells: Aggregated spatial counts for observations and booking requests
- Geocoding and Reverse Lookup: Anonymous-allowed search and address resolution with provider attribution
- Tiles Proxy: Cached raster basemap tiles from upstream provider
- Dashboard Overview: Single aggregated JSON payload for admin dashboard
- Analytics Endpoints: Summary, revenue, and performance metrics
- Monitoring Dashboard: Owner/super_admin page rendering live system events via Socket.IO

Key responsibilities:
- GEO routes define HTTP surfaces and authorization boundaries
- Realtime layer defines event envelope, channel scoping, and SSE iteration
- Transport API aggregates business metrics and serves analytics
- Frontend assets handle SSE connection, fallback polling, and map updates

**Section sources**
- [app/geo/routes.py:1-800](file://app/geo/routes.py#L1-L800)
- [app/geo/realtime.py:1-266](file://app/geo/realtime.py#L1-L266)
- [app/transport/api/dashboard_routes.py:1-374](file://app/transport/api/dashboard_routes.py#L1-L374)
- [app/transport/api/analytic_routes.py:1-438](file://app/transport/api/analytic_routes.py#L1-L438)
- [app/monitor/routes.py:1-38](file://app/monitor/routes.py#L1-L38)

## Architecture Overview
The tracking and analytics architecture combines:
- REST endpoints for analytics and dashboard data
- SSE for real-time location updates with Redis pub/sub as the transport
- Fallback polling for environments without SSE support
- Socket.IO for owner monitoring dashboards

```mermaid
sequenceDiagram
participant Client as "Client App"
participant GeoRoutes as "geo/routes.py"
participant Realtime as "geo/realtime.py"
participant Redis as "Redis Pub/Sub"
participant DB as "Database"
Client->>GeoRoutes : GET /geo/stream/location/{entity_type}/{public_ref}
GeoRoutes->>DB : Resolve internal id and fetch latest location
DB-->>GeoRoutes : Latest location or missing
GeoRoutes->>Realtime : Build snapshot event
Realtime-->>GeoRoutes : Snapshot envelope
GeoRoutes->>Redis : Subscribe to scoped channel
Redis-->>GeoRoutes : Messages (location events)
GeoRoutes-->>Client : text/event-stream (snapshot + location frames)
Note over GeoRoutes,Redis : On failure, emit degraded state and close stream
```

**Diagram sources**
- [app/geo/routes.py:596-689](file://app/geo/routes.py#L596-L689)
- [app/geo/realtime.py:175-266](file://app/geo/realtime.py#L175-L266)

## Detailed Component Analysis

### Real-Time Location Streaming (SSE)
- Endpoint: GET /geo/stream/location/{entity_type}/{public_ref}
- Authorization: login_required + admin_required + require_module_enabled("transport")
- Behavior:
  - Resolves public reference to internal id
  - Emits initial snapshot (current canonical location) or a missing state
  - Subscribes to Redis channel scoped by entity_type and public_ref
  - Streams location events; emits degraded state on channel loss
- Event Envelope:
  - version, event, entity_type, public_ref, latitude, longitude, accuracy, observed_at, age_s, fresh, source
- Error Handling:
  - Unknown entity_type or invalid public_ref returns 404
  - Channel failures yield degraded state frame and terminate stream

```mermaid
flowchart TD
Start(["GET /geo/stream/location/{entity_type}/{public_ref}"]) --> Validate["Validate entity_type and public_ref"]
Validate --> |Invalid| NotFound["Return 404"]
Validate --> Resolve["Resolve internal id"]
Resolve --> Snapshot["Fetch latest location"]
Snapshot --> EmitSnapshot{"Snapshot available?"}
EmitSnapshot --> |Yes| SendSnapshot["Emit snapshot event"]
EmitSnapshot --> |No| SendMissing["Emit missing state"]
SendSnapshot --> Subscribe["Subscribe to Redis channel"]
SendMissing --> Subscribe
Subscribe --> StreamLoop["Iterate messages"]
StreamLoop --> Parse["Parse location event"]
Parse --> |Valid| SendLocation["Emit location event"]
Parse --> |Invalid| Skip["Skip malformed message"]
StreamLoop --> Heartbeat["Emit heartbeat if idle"]
StreamLoop --> ChannelError{"Channel error?"}
ChannelError --> |Yes| Degraded["Emit degraded state and close"]
ChannelError --> |No| StreamLoop
```

**Diagram sources**
- [app/geo/routes.py:596-689](file://app/geo/routes.py#L596-L689)
- [app/geo/realtime.py:194-266](file://app/geo/realtime.py#L194-L266)

**Section sources**
- [app/geo/routes.py:596-689](file://app/geo/routes.py#L596-L689)
- [app/geo/realtime.py:1-266](file://app/geo/realtime.py#L1-L266)

### Location History
- Endpoint: GET /geo/history/location/{entity_type}/{public_ref}
- Authorization: login_required + admin_required + require_module_enabled("transport")
- Parameters:
  - since: optional ISO datetime
  - until: optional ISO datetime
  - limit: default 100
- Response:
  - success: boolean
  - data: array of observations (chronological, oldest first)
  - count: number of observations
- Error Handling:
  - Invalid parameters return 400
  - Unknown references return 404

**Section sources**
- [app/geo/routes.py:692-729](file://app/geo/routes.py#L692-L729)

### Activity and Demand Cells
- Endpoints:
  - GET /geo/activity/cells
  - GET /geo/demand/cells
- Authorization: login_required + admin_required + require_module_enabled("transport")
- Parameters:
  - entity_type: required for activity endpoint
  - since/until: required time window
  - bbox: optional bounding box for activity endpoint
- Responses:
  - activity: cell_key, center, count, distinct_entities
  - demand: cell_key, center, request_count
- Notes:
  - Demand signal derived from booking_request_points; GEO bins points only
  - Historical aggregates never labeled live

**Section sources**
- [app/geo/routes.py:732-800](file://app/geo/routes.py#L732-L800)

### Geocoding and Reverse Lookup
- Endpoints:
  - GET /geo/api/geocode?q=<query>&limit=<n>&service=<transport|accommodation|events|tourism>
  - GET /geo/api/reverse?lat=<lat>&lon=<lon>
- Authorization: anonymous-allowed (no geo.view)
- Contract:
  - geocode: results[] with label, latitude, longitude, provider; attribution present when applicable
  - reverse: provider, display_name (when presentable), presentable flag, attribution
- Rate Limiting:
  - geocode: 60/min
  - reverse: 60/min
- Cache:
  - geocode results cached in Redis with TTL; service area annotation applied post-cache

**Section sources**
- [app/geo/routes.py:267-410](file://app/geo/routes.py#L267-L410)
- [app/geo/routes.py:444-534](file://app/geo/routes.py#L444-L534)

### Tiles Proxy
- Endpoint: GET /geo/api/tiles/<z>/<x>/<y>.png
- Authorization: anonymous-allowed
- Behavior:
  - Proxies upstream tile provider with first-party User-Agent
  - Caches tiles in Redis for a week
  - Returns image/png with cache headers; X-Pamoja-Tile-Source indicates cache vs upstream
- Error Handling:
  - 404 for invalid indices
  - 502 for upstream failures; client shows map unavailable fallback

**Section sources**
- [app/geo/routes.py:413-442](file://app/geo/routes.py#L413-L442)

### Service Area Check
- Endpoint: POST /geo/api/service-area/check
- Authorization: anonymous-allowed
- Request Body:
  - service: transport|accommodation|events|tourism
  - pickup/dropoff or latitude/longitude
- Response:
  - supported, enabled, reason, field, message
- Purpose:
  - Determines whether a location or trip is within active service areas

**Section sources**
- [app/geo/routes.py:143-209](file://app/geo/routes.py#L143-L209)

### Health Endpoints
- Endpoints:
  - GET /geo/api/health (JSON, unguarded)
  - GET /geo/health (HTML, requires geo.view permission)
- Payload:
  - module, status, adapters (valhalla, photon, geoapify, tiles)
- Purpose:
  - Tooling liveness check and human-readable status page

**Section sources**
- [app/geo/routes.py:79-105](file://app/geo/routes.py#L79-L105)
- [app/geo/routes.py:229-264](file://app/geo/routes.py#L229-L264)

### Transport API Registration
- Central registration of REST resources under /api/transport
- Includes drivers, vehicles, bookings, incidents, scheduled routes, analytics, settings, payment methods, and dashboard overview
- Key endpoints relevant to tracking/analytics:
  - /api/transport/dashboard/overview
  - /api/transport/analytics/summary
  - /api/transport/analytics/revenue
  - /api/transport/analytics/performance

**Section sources**
- [app/transport/api/routes.py:1-267](file://app/transport/api/routes.py#L1-L267)

### Dashboard Overview
- Endpoint: GET /api/transport/dashboard/overview
- Authorization: admin_required
- Response Sections:
  - live_operations: active_drivers, available_drivers, live_bookings, available_vehicles, active_routes, active_ride_requests, pending_payment_records
  - pending_actions: driver_approvals, vehicle_approvals, unassigned_bookings, open_incidents, critical_incidents, disputed_bookings, unreconciled_payments, completed_unpaid_trips, unsuccessful_searches_24h, total
  - today: date, new_bookings, completed, cancelled, revenue, new_drivers
  - alerts: actionable warnings with level, type, message, count, action_url
  - recent_activity: last 10 bookings, last 5 incidents
  - quick_stats: last_7_days and last_30_days with bookings, revenue, avg_rating

KPI Definitions:
- Completion rate: completed / total bookings * 100
- Cancellation rate: cancelled / total bookings * 100
- Incident rate: incidents_in_period / completed_total * 100
- Average rating: mean of overall_rating across ratings

**Section sources**
- [app/transport/api/dashboard_routes.py:1-374](file://app/transport/api/dashboard_routes.py#L1-L374)

### Analytics Endpoints
- Summary: GET /api/transport/analytics/summary
  - Period defaults to last 30 days
  - Returns bookings by status, completion/cancellation rates, driver/vehicle stats, open incidents, average rating
- Revenue: GET /api/transport/analytics/revenue
  - Totals: revenue, platform_fees, provider_earnings, tax_collected, paid_bookings, average_booking_value
  - by_service_type: service_type, bookings, revenue
  - daily_trend: date, bookings, revenue
  - top_drivers: driver_id, trips, gross_earnings
- Performance: GET /api/transport/analytics/performance
  - trip_performance: completed_trips, on_time_pickup_rate_pct, avg_duration_minutes, avg_estimated_minutes, avg_distance_km
  - driver_performance: avg_rating, avg_reliability_score, avg_safety_score, avg_acceptance_rate_pct, avg_cancellation_rate_pct
  - safety: incidents_in_period, incident_rate_pct
  - demand_by_service_type: service_type, bookings
  - rating_distribution: rating -> count

Parameters:
- from_date, to_date: ISO datetime strings; defaults to last 30 days

**Section sources**
- [app/transport/api/analytic_routes.py:1-438](file://app/transport/api/analytic_routes.py#L1-L438)

### Monitoring Dashboard (Socket.IO)
- Endpoint: GET /monitor
- Authorization: require_role("owner", "super_admin")
- Behavior:
  - Renders auto-updating dashboard showing reservation attempts, ticket sales, sold-out and error events pushed over Socket.IO
  - Surfaces runtime environment and async_mode availability

WebSocket Usage:
- Socket.IO is used for console/host/monitor channels; no location channel exists
- Clients connect to monitor page and receive live events via Socket.IO

**Section sources**
- [app/monitor/routes.py:1-38](file://app/monitor/routes.py#L1-L38)

### Client Integration Examples
- Live Tracking Integration:
  - Use SSE client library to connect to /geo/stream/location/{entity_type}/{public_ref}
  - Handle snapshot, location, and state events
  - Implement retry and reconnect logic; fall back to polling when SSE unsupported
- Map Visualization:
  - Update marker position on location events
  - Center map on current location and adjust zoom
  - Display freshness indicator based on fresh flag and observed_at timestamp
- Analytics Dashboard Setup:
  - Fetch dashboard overview on load
  - Poll analytics endpoints periodically with from_date/to_date filters
  - Render charts for revenue trends, performance metrics, and rating distribution

Client-side SSE handling and fallback polling are implemented in the frontend assets:
- geo-realtime.js manages EventSource connection, snapshot/location/state handlers, and polling fallback
- show.html demonstrates ride tracking UI integration with map markers and live state labels

**Section sources**
- [static/js/geo/geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [templates/transport/rides/show.html:768-797](file://templates/transport/rides/show.html#L768-L797)
- [tests/test_geo_realtime_fallback.cjs:1-39](file://tests/test_geo_realtime_fallback.cjs#L1-L39)

## Dependency Analysis
Component relationships:
- GEO routes depend on realtime layer for event envelope and SSE iteration
- Transport API depends on models and services for aggregating metrics
- Frontend assets depend on GEO routes for SSE and polling endpoints
- Monitoring dashboard depends on Socket.IO for live events

```mermaid
graph LR
GEO_ROUTES["geo/routes.py"] --> GEO_REALTIME["geo/realtime.py"]
GEO_ROUTES --> DB["Database"]
GEO_ROUTES --> REDIS["Redis Pub/Sub"]
TAPI_ROUTES["transport/api/routes.py"] --> DASH["dashboard_routes.py"]
TAPI_ROUTES --> ANALYTICS["analytic_routes.py"]
JS_CLIENT["geo-realtime.js"] --> GEO_ROUTES
RIDE_TEMPLATE["rides/show.html"] --> GEO_ROUTES
MONITOR["monitor/routes.py"] --> SOCKETIO["Socket.IO"]
```

**Diagram sources**
- [app/geo/routes.py:1-800](file://app/geo/routes.py#L1-L800)
- [app/geo/realtime.py:1-266](file://app/geo/realtime.py#L1-L266)
- [app/transport/api/routes.py:1-267](file://app/transport/api/routes.py#L1-L267)
- [app/transport/api/dashboard_routes.py:1-374](file://app/transport/api/dashboard_routes.py#L1-L374)
- [app/transport/api/analytic_routes.py:1-438](file://app/transport/api/analytic_routes.py#L1-L438)
- [app/monitor/routes.py:1-38](file://app/monitor/routes.py#L1-L38)
- [static/js/geo/geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [templates/transport/rides/show.html:768-797](file://templates/transport/rides/show.html#L768-L797)

**Section sources**
- [app/geo/routes.py:1-800](file://app/geo/routes.py#L1-L800)
- [app/transport/api/routes.py:1-267](file://app/transport/api/routes.py#L1-L267)

## Performance Considerations
- Rate Limiting:
  - Geocoding and reverse lookup endpoints are rate-limited at 60 requests per minute
  - Tiles proxy is rate-limited at 600 requests per minute
- Caching:
  - Geocode results cached in Redis with TTL; service area decisions not cached to reflect live config changes
  - Tiles proxied and cached in Redis for a week
- SSE Optimization:
  - Non-blocking poll loop with cooperative gevent sleep
  - Heartbeats emitted after idle periods to keep intermediaries alive
  - Degraded state emitted on channel loss to avoid blocking retries
- Aggregation Queries:
  - Analytics endpoints use SQLAlchemy func aggregations to minimize raw SQL overhead
  - Date range filtering reduces query scope

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- SSE Connection Failures:
  - Client falls back to polling when EventSource is unsupported
  - Retry budget exhausted triggers polling mode
- Channel Loss:
  - Server emits degraded state; client should treat as snapshot-only
- Invalid Parameters:
  - Geocoding and reverse lookup validate coordinates and query length; return 400 for invalid inputs
- Authorization Errors:
  - Admin-only endpoints require proper roles; ensure login and permissions are set
- Redis Unavailability:
  - Publication skipped; SSE degrades gracefully; location reads fall back to database where applicable

**Section sources**
- [static/js/geo/geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [app/geo/routes.py:596-689](file://app/geo/routes.py#L596-L689)
- [app/geo/routes.py:267-410](file://app/geo/routes.py#L267-L410)
- [app/geo/routes.py:444-534](file://app/geo/routes.py#L444-L534)

## Conclusion
The tracking and analytics API provides robust real-time location streaming, comprehensive analytics endpoints, and a unified dashboard overview. The architecture leverages SSE with Redis pub/sub for live updates, fallback polling for compatibility, and Socket.IO for owner monitoring. Clients can integrate live tracking, map visualization, and analytics dashboards using well-defined contracts and error-handling strategies.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Implementation Examples
- Live Tracking Integration:
  - Connect to SSE endpoint with entity_type and public_ref
  - Handle snapshot, location, and state events
  - Implement retry and reconnect logic; fall back to polling when SSE unsupported
- Map Visualization:
  - Update marker position on location events
  - Center map on current location and adjust zoom
  - Display freshness indicator based on fresh flag and observed_at timestamp
- Analytics Dashboard Setup:
  - Fetch dashboard overview on load
  - Poll analytics endpoints periodically with from_date/to_date filters
  - Render charts for revenue trends, performance metrics, and rating distribution

**Section sources**
- [static/js/geo/geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [templates/transport/rides/show.html:768-797](file://templates/transport/rides/show.html#L768-L797)
- [tests/test_geo_realtime_fallback.cjs:1-39](file://tests/test_geo_realtime_fallback.cjs#L1-L39)