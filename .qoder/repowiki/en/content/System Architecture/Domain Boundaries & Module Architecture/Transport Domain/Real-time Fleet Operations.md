# Real-time Fleet Operations

<cite>
**Referenced Files in This Document**
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [realtime.py](file://app/geo/realtime.py)
- [routes.py](file://app/transport/routes.py)
- [dashboard_routes.py](file://app/transport/api/dashboard_routes.py)
- [dashboard_service.py](file://app/transport/services/dashboard_service.py)
- [road_distance_service.py](file://app/transport/services/road_distance_service.py)
- [driver-map.js](file://static/js/modules/transport/driver-map.js)
- [geo-realtime.js](file://static/js/geo/geo-realtime.js)
- [rider_status_sync.js](file://static/js/modules/transport/rider_status_sync.js)
- [driver-passenger-route.js](file://static/js/modules/transport/driver-passenger-route.js)
- [driver-pickup-route.js](file://static/js/modules/transport/driver-pickup-route.js)
- [location.html](file://templates/transport/drivers/location.html)
- [test_geo_realtime.py](file://tests/test_geo_realtime.py)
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
This document explains the real-time fleet operations system for live tracking, dispatch coordination, and fleet management. It covers:
- The tracking service that persists driver location updates and publishes best-effort real-time events.
- The GEO realtime boundary that builds, validates, and streams location events over Server-Sent Events (SSE).
- Driver route services that provide road-based distance, duration, and geometry for navigation and ETA.
- Event listeners and client-side modules that render live maps, status changes, trip progress, and notifications.
- Fleet dashboards and dispatch coordination endpoints that expose active drivers, vehicles, and operational metrics.
- Real-time passenger notifications through polling and SSE-driven map updates.

The design intentionally separates concerns: Transport owns business rules and data access; GEO owns delivery mechanics; the frontend owns presentation and user interaction.

## Project Structure
Real-time fleet operations span backend services, a delivery boundary, API routes, and browser modules:
- Backend services: `TrackingService`, dashboard aggregation, and road routing measurement.
- Delivery boundary: `build_location_event`, `publish_location_event`, and SSE iteration.
- Routes: transport web/API routes and admin dashboard endpoints.
- Frontend: driver map, rider status sync, passenger route panels, and SSE client.

```mermaid
graph TB
subgraph "Backend"
TS["TrackingService<br/>update_location / get_location"]
RT["GEO Realtime<br/>build / publish / iter_location_events"]
DS["Dashboard Service<br/>admin context"]
DR["Road Distance Service<br/>measure_road_route"]
end
subgraph "Frontend"
DM["Driver Map Module"]
RS["Rider Status Sync"]
PR["Passenger Route Panel"]
GR["GeoRealtime Client"]
end
subgraph "Transport Routes"
TR["Transport Routes"]
DAR["Admin Dashboard Routes"]
end
subgraph "Storage"
REDIS["Redis"]
DB["Database"]
end
DM --> TR
RS --> TR
PR --> TR
TR --> TS
TS --> REDIS
TS --> DB
TS --> RT
RT --> REDIS
DAR --> DS
PR --> DR
GR --> TR
```

**Diagram sources**
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [realtime.py:68-186](file://app/geo/realtime.py#L68-L186)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)
- [road_distance_service.py:77-125](file://app/transport/services/road_distance_service.py#L77-L125)
- [driver-map.js:339-368](file://static/js/modules/transport/driver-map.js#L339-L368)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)

**Section sources**
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [realtime.py:68-186](file://app/geo/realtime.py#L68-L186)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)
- [road_distance_service.py:77-125](file://app/transport/services/road_distance_service.py#L77-L125)
- [driver-map.js:339-368](file://static/js/modules/transport/driver-map.js#L339-L368)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)

## Core Components
- TrackingService: Validates and persists driver/vehicle locations, writes durable history, and publishes best-effort realtime events.
- GEO Realtime: Builds canonical event envelopes, publishes to scoped Redis channels, and streams snapshot-then-live SSE frames.
- Road Distance Service: Measures driving distance and duration via the routing provider and returns normalized results.
- Dashboard Service and Routes: Aggregate live operational metrics for admin dashboards.
- Frontend Modules: Driver map rendering, rider status polling, passenger route panels, and SSE client for live tracking.

**Section sources**
- [tracking_service.py:48-188](file://app/transport/services/tracking_service.py#L48-L188)
- [realtime.py:68-186](file://app/geo/realtime.py#L68-L186)
- [road_distance_service.py:77-125](file://app/transport/services/road_distance_service.py#L77-L125)
- [dashboard_service.py:57-86](file://app/transport/services/dashboard_service.py#L57-L86)
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)
- [driver-map.js:339-368](file://static/js/modules/transport/driver-map.js#L339-L368)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)

## Architecture Overview
The system uses a clear separation between domain logic and delivery mechanism:
- Producers (drivers/apps) call update_location.
- TrackingService validates, persists, and publishes an event envelope.
- GEO Realtime formats and publishes to a per-entity channel.
- Consumers subscribe via SSE, receive a snapshot followed by live updates.
- Dashboards aggregate metrics from models and services.
- Frontend modules render maps, status, and route facts.

```mermaid
sequenceDiagram
participant App as "Driver App"
participant TR as "Transport Routes"
participant TS as "TrackingService"
participant REDIS as "Redis"
participant RT as "GEO Realtime"
participant SSE as "SSE Stream"
participant UI as "Rider UI"
App->>TR : POST /transport/api/drivers/location
TR->>TS : update_location(driver_id, payload)
TS->>REDIS : setex(location_key, ttl, json)
TS->>DB : persist last_location + history
TS->>RT : publish_location_event(channel, envelope)
RT->>REDIS : publish(channel, envelope)
UI->>SSE : GET /geo/stream/location/{entity}/{ref}
SSE-->>UI : event : snapshot
RT-->>SSE : next_message() -> parse -> event : location
SSE-->>UI : event : location
```

**Diagram sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [realtime.py:175-249](file://app/geo/realtime.py#L175-L249)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)

## Detailed Component Analysis

### Tracking Service
Responsibilities:
- Validate coordinates and optional telemetry fields.
- Persist latest location to Redis with TTL and to the database for drivers.
- Append durable location observations.
- Publish best-effort realtime events on scoped channels.
- Provide booking-level tracking helpers and nearby driver queries.

Key behaviors:
- Location write path is resilient: Redis failures degrade gracefully without breaking persistence.
- Realtime publication is best-effort and never blocks or fails the write path.
- Public references (driver_code/license_plate) are used for channels and history.

```mermaid
flowchart TD
Start(["update_location"]) --> Validate["Validate latitude/longitude and optional fields"]
Validate --> StoreRedis["Store JSON in Redis with TTL"]
StoreRedis --> PersistDB["Persist last_location and append history"]
PersistDB --> ResolveRef["Resolve public_ref for entity"]
ResolveRef --> Publish["Publish envelope to scoped channel"]
Publish --> Return(["Return success result"])
Validate --> |Validation error| Error(["Raise ValidationError"])
PersistDB --> |DB error| Rollback(["Rollback and return error"])
```

**Diagram sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)

**Section sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [tracking_service.py:209-270](file://app/transport/services/tracking_service.py#L209-L270)
- [tracking_service.py:272-340](file://app/transport/services/tracking_service.py#L272-L340)
- [tracking_service.py:342-394](file://app/transport/services/tracking_service.py#L342-L394)
- [tracking_service.py:464-516](file://app/transport/services/tracking_service.py#L464-L516)

### GEO Realtime Boundary
Responsibilities:
- Build canonical location event envelopes with freshness facts.
- Parse inbound payloads safely without raising.
- Publish to per-entity channels using Redis pub/sub.
- Stream snapshot-then-live SSE frames with heartbeats and degraded state handling.

Design notes:
- Channels are scoped by entity type and public reference.
- Clients must treat freshness flags, not channel presence, as truth.
- Dead channels emit a degraded frame and stop retrying on the loop thread.

```mermaid
classDiagram
class Realtime {
+EVENT_VERSION
+EVENT_LOCATION_UPDATED
+ENTITY_TYPES
+CHANNEL_PREFIX
+location_channel(entity_type, public_ref) string
+build_location_event(entity_type, public_ref, location) dict
+parse_location_event(raw) dict?
+publish_location_event(redis, entity_type, public_ref, event) bool
+format_sse(event_name, data) string
+iter_location_events(next_message, snapshot_event) Iterator~string~
}
```

**Diagram sources**
- [realtime.py:43-50](file://app/geo/realtime.py#L43-L50)
- [realtime.py:59-115](file://app/geo/realtime.py#L59-L115)
- [realtime.py:118-186](file://app/geo/realtime.py#L118-L186)
- [realtime.py:189-249](file://app/geo/realtime.py#L189-L249)

**Section sources**
- [realtime.py:59-115](file://app/geo/realtime.py#L59-L115)
- [realtime.py:118-186](file://app/geo/realtime.py#L118-L186)
- [realtime.py:189-249](file://app/geo/realtime.py#L189-L249)

### Driver Route Services
Responsibilities:
- Measure road-based distance and duration between pickup and dropoff.
- Normalize provider responses and validate geometry.
- Raise service-unavailable errors when routing is unresolved or malformed.

Client integration:
- Driver-to-pickup route panel fetches and renders road route facts and map geometry.
- Passenger route panel verifies accepted route and displays facts and geometry.

```mermaid
flowchart TD
A["Request route measurement"] --> B["Call routing service"]
B --> C{"Resolved and valid?"}
C --> |Yes| D["Normalize distance/duration/provider/geometry"]
D --> E["Return normalized result"]
C --> |No| F["Raise ServiceUnavailableError"]
```

**Diagram sources**
- [road_distance_service.py:77-125](file://app/transport/services/road_distance_service.py#L77-L125)
- [driver-pickup-route.js:27-39](file://static/js/modules/transport/driver-pickup-route.js#L27-L39)
- [driver-passenger-route.js:162-211](file://static/js/modules/transport/driver-passenger-route.js#L162-L211)

**Section sources**
- [road_distance_service.py:77-125](file://app/transport/services/road_distance_service.py#L77-L125)
- [driver-pickup-route.js:156-193](file://static/js/modules/transport/driver-pickup-route.js#L156-L193)
- [driver-passenger-route.js:162-211](file://static/js/modules/transport/driver-passenger-route.js#L162-L211)

### Event Listeners and Real-time State Changes
Responsibilities:
- Rider status sync polls booking status and applies UI updates for lifecycle transitions.
- GeoRealtime client connects to SSE, handles snapshot, location, and state frames.
- Driver map module updates marker position and heading based on location updates.

```mermaid
sequenceDiagram
participant UI as "Rider UI"
participant RS as "rider_status_sync.js"
participant SSE as "GeoRealtime Client"
participant MAP as "DriverMap"
RS->>RS : Poll booking status
RS->>MAP : Render driver card and tracking
UI->>SSE : Connect to /geo/stream/location/{type}/{ref}
SSE-->>UI : event : snapshot
SSE-->>UI : event : location
UI->>MAP : updateDriverLocation(lat, lng, accuracy, heading)
```

**Diagram sources**
- [rider_status_sync.js:331-460](file://static/js/modules/transport/rider_status_sync.js#L331-L460)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [driver-map.js:339-368](file://static/js/modules/transport/driver-map.js#L339-L368)

**Section sources**
- [rider_status_sync.js:331-460](file://static/js/modules/transport/rider_status_sync.js#L331-L460)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [driver-map.js:339-368](file://static/js/modules/transport/driver-map.js#L339-L368)

### Fleet Management Dashboard
Responsibilities:
- Aggregate live counts for active drivers, available vehicles, active bookings, and search cycles.
- Provide quick stats and recent activity for admin dashboards.
- Serve cached dashboard contexts for performance.

```mermaid
flowchart TD
Req(["GET /transport/admin/dashboard"]) --> Q1["Count active_drivers / available_drivers"]
Q1 --> Q2["Count live_bookings"]
Q2 --> Q3["Count available_vehicles"]
Q3 --> Q4["Count active_routes"]
Q4 --> Q5["Compute request-first metrics"]
Q5 --> Resp(["Return dashboard context"])
```

**Diagram sources**
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)
- [dashboard_service.py:57-86](file://app/transport/services/dashboard_service.py#L57-L86)

**Section sources**
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)
- [dashboard_service.py:57-86](file://app/transport/services/dashboard_service.py#L57-L86)

### Dispatch Coordination System
Responsibilities:
- Expose availability and nearby driver endpoints for matching and dispatch decisions.
- Use provider and tracking services to determine online/available drivers and their latest positions.
- Support organization-scoped fleet summaries for managers.

```mermaid
sequenceDiagram
participant Dispatcher as "Dispatch UI"
participant TR as "Transport Routes"
participant PS as "Provider Service"
participant TS as "TrackingService"
Dispatcher->>TR : GET /transport/api/drivers/nearby
TR->>PS : get_available_drivers(zone, vehicle_class, limit)
PS-->>TR : candidate drivers
TR->>TS : get_nearby_drivers(location, radius_km, limit)
TS-->>TR : sorted nearby drivers with distances
TR-->>Dispatcher : JSON response
```

**Diagram sources**
- [routes.py:393-408](file://app/transport/routes.py#L393-L408)
- [tracking_service.py:464-516](file://app/transport/services/tracking_service.py#L464-L516)

**Section sources**
- [routes.py:393-408](file://app/transport/routes.py#L393-L408)
- [tracking_service.py:464-516](file://app/transport/services/tracking_service.py#L464-L516)

### Real-time Notifications for Passengers
Responsibilities:
- Rider status sync polls booking status and updates UI for arrival, en-route, and completion states.
- GeoRealtime client receives snapshot and location events to show live tracking.
- Templates wire the SSE stream URL per driver code for rider pages.

```mermaid
flowchart TD
Start(["Ride page loads"]) --> Poll["Poll booking status"]
Poll --> Apply["Apply status to UI"]
Apply --> Track["Render tracking map"]
Track --> Connect["Connect to SSE stream"]
Connect --> Snapshot["Receive snapshot"]
Snapshot --> Live["Receive live location"]
Live --> Update["Update map and ETA"]
```

**Diagram sources**
- [rider_status_sync.js:331-460](file://static/js/modules/transport/rider_status_sync.js#L331-L460)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [location.html:115-139](file://templates/transport/drivers/location.html#L115-L139)

**Section sources**
- [rider_status_sync.js:331-460](file://static/js/modules/transport/rider_status_sync.js#L331-L460)
- [geo-realtime.js:269-327](file://static/js/geo/geo-realtime.js#L269-L327)
- [location.html:115-139](file://templates/transport/drivers/location.html#L115-L139)

## Dependency Analysis
- TrackingService depends on:
  - Redis for fast location cache and pub/sub.
  - Database for authoritative driver records and durable observation history.
  - GEO Realtime for publishing location events.
- GEO Realtime depends on:
  - Redis pub/sub for scoped channels.
  - Validation utilities for coordinate normalization and freshness checks.
- Frontend modules depend on:
  - Transport REST endpoints for status and route facts.
  - SSE stream for live location updates.
  - Map libraries for rendering markers and polylines.

```mermaid
graph LR
TS["TrackingService"] --> REDIS["Redis"]
TS --> DB["Database"]
TS --> RT["GEO Realtime"]
RT --> REDIS
TR["Transport Routes"] --> TS
DAR["Admin Dashboard Routes"] --> DS["Dashboard Service"]
FE["Frontend Modules"] --> TR
FE --> RT
```

**Diagram sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [realtime.py:175-249](file://app/geo/realtime.py#L175-L249)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)

**Section sources**
- [tracking_service.py:54-188](file://app/transport/services/tracking_service.py#L54-L188)
- [realtime.py:175-249](file://app/geo/realtime.py#L175-L249)
- [routes.py:331-408](file://app/transport/routes.py#L331-L408)
- [dashboard_routes.py:41-98](file://app/transport/api/dashboard_routes.py#L41-L98)

## Performance Considerations
- Redis-backed location cache reduces database reads and supports low-latency reads.
- SSE streaming avoids heavy polling; heartbeat frames keep connections alive.
- Snapshot-first contract ensures clients recover quickly after reconnects.
- Best-effort publication prevents blocking the critical write path.
- Dashboard caching reduces repeated metric computation.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable during location update:
  - The write path degrades gracefully; persisted state remains authoritative.
  - Logs warn about Redis unavailability; check Redis connectivity.
- SSE stream degraded:
  - When the pubsub connection dies, a degraded frame is emitted and the stream closes.
  - Clients should reconnect and rely on the snapshot frame.
- Routing unavailable:
  - If the routing provider is down or returns invalid data, a service-unavailable error is raised.
  - Frontend panels display appropriate messages and avoid fallbacks.

**Section sources**
- [tracking_service.py:111-121](file://app/transport/services/tracking_service.py#L111-L121)
- [tracking_service.py:162-179](file://app/transport/services/tracking_service.py#L162-L179)
- [realtime.py:227-249](file://app/geo/realtime.py#L227-L249)
- [road_distance_service.py:85-125](file://app/transport/services/road_distance_service.py#L85-L125)
- [test_geo_realtime.py:434-467](file://tests/test_geo_realtime.py#L434-L467)

## Conclusion
The real-time fleet operations system combines robust location persistence, best-effort realtime delivery, and clear front-end contracts. TrackingService ensures durability and resilience; GEO Realtime provides safe, scoped streaming; dashboards and dispatch endpoints expose actionable metrics; and frontend modules deliver live tracking, route facts, and status updates. Together, they enable reliable live tracking, dispatch coordination, and fleet management at scale.

[No sources needed since this section summarizes without analyzing specific files]