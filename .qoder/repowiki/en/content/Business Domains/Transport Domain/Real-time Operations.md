# Real-time Operations

<cite>
**Referenced Files in This Document**
- [tracking_service.py](file://app/transport/services/tracking_service.py)
- [realtime.py](file://app/geo/realtime.py)
- [listeners.py](file://app/notifications/listeners.py)
- [event_listeners.py](file://app/transport/event_listeners.py)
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
This document explains the real-time operations for the Transport domain, focusing on live tracking, status updates, and real-time communication between drivers, passengers, and the platform. It covers the TrackingService implementation for monitoring driver locations, route progress, and ETA calculations; WebSocket/SSE-based real-time updates; event listeners for location updates, status changes, and ride phase transitions; dashboards for drivers and passengers; notification integration; geofencing capabilities; performance considerations for high-frequency updates; and error handling for network interruptions and data synchronization.

## Project Structure
The real-time transport features span three primary areas:
- Transport tracking service (location persistence, distance/ETA heuristics, authorization to observe a rider’s trip)
- GEO realtime delivery boundary (scoped Redis channels, SSE streaming, envelope validation)
- Notifications and event listeners (ride lifecycle signals, driver assignment notifications)

```mermaid
graph TB
subgraph "Transport"
TS["TrackingService<br/>update_location / get_location<br/>track_booking / nearby_drivers"]
EL["Event Listeners<br/>transport_booking_created<br/>transport_driver_assigned"]
end
subgraph "GEO Realtime"
RT["Realtime Boundary<br/>build_location_event<br/>publish_location_event<br/>iter_location_events"]
end
subgraph "Notifications"
NL["Notification Listeners<br/>notify_transport_ride_requested<br/>notify_driver_assigned"]
end
TS --> RT
EL --> NL
```

**Diagram sources**
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [realtime.py:59-265](file://app/geo/realtime.py#L59-L265)
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

**Section sources**
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [realtime.py:59-265](file://app/geo/realtime.py#L59-L265)
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

## Core Components
- TrackingService: Validates and persists driver/vehicle locations, computes distances and ETA heuristics, publishes best-effort realtime events, and exposes booking-level tracking endpoints.
- GEO Realtime Boundary: Builds canonical location event envelopes, publishes them onto scoped Redis channels, and streams them via Server-Sent Events with snapshot-first semantics.
- Notification Listeners: React to transport lifecycle signals (booking created, driver assigned) and dispatch notifications to riders and drivers.
- Transport Event Listeners: Connect module-level signals to transport-specific handlers (e.g., creating offers or enriching dashboard data).

Key responsibilities:
- Location update path: validate → persist (Redis + DB) → publish realtime (best-effort) → record metrics.
- Location read path: prefer Redis, fallback to database, return source metadata.
- Booking tracking: assemble driver/vehicle locations, compute ETA heuristic, generate simplified polyline.
- Authorization for rider tracking: ensure only the booking owner or admin can stream the assigned driver’s location.

**Section sources**
- [tracking_service.py:48-534](file://app/transport/services/tracking_service.py#L48-L534)
- [realtime.py:59-265](file://app/geo/realtime.py#L59-L265)
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

## Architecture Overview
The real-time architecture uses a producer-consumer model:
- Producers: Driver apps call update_location; the service writes authoritative state and emits a realtime event.
- Consumers: Passenger dashboards subscribe to an SSE endpoint for a specific driver public reference; they receive a snapshot followed by incremental updates.
- Notifications: Lifecycle signals trigger notifications for ride requests and driver assignments.

```mermaid
sequenceDiagram
participant Driver as "Driver App"
participant TS as "TrackingService.update_location"
participant DB as "Database"
participant Redis as "Redis"
participant RT as "GEO Realtime"
participant Passenger as "Passenger Dashboard"
participant SSE as "SSE Stream"
Driver->>TS : "update_location(entity_type, entity_id, location_data)"
TS->>DB : "Persist last_location / history"
TS->>Redis : "Set TTL-scoped key"
TS->>RT : "publish_location_event(channel, envelope)"
Note over RT : "Best-effort; never blocks write path"
Passenger->>SSE : "Connect to channel for driver public_ref"
SSE-->>Passenger : "snapshot (latest state)"
RT-->>SSE : "location.updated events"
SSE-->>Passenger : "location frames"
```

**Diagram sources**
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [realtime.py:175-265](file://app/geo/realtime.py#L175-L265)

## Detailed Component Analysis

### TrackingService
Responsibilities:
- Validate incoming GPS telemetry (latitude, longitude, optional accuracy/speed/heading, optional client_ts).
- Persist authoritative location to Redis (TTL-scoped) and to the database (driver and vehicle records).
- Append durable observation history per GEO-15 rules.
- Publish best-effort realtime events on scoped channels using public references.
- Provide booking-level tracking: fetch driver/vehicle locations, compute distance and ETA heuristic, build simplified polyline.
- Authorize rider tracking subject: allow only booking owner/admin when in active assignment states with a live driver.

Complexity and performance:
- Each update performs one DB commit plus optional Redis publish; publication failures degrade gracefully.
- Distance calculation delegates to canonical GEO math; returns None if coordinates are invalid.
- Nearby drivers query filters online/available drivers and applies freshness cutoff before computing distances.

Error handling:
- Validation errors raise typed exceptions.
- Database errors rollback and log details.
- Redis unavailability is logged and does not block persistence.

```mermaid
flowchart TD
Start(["update_location"]) --> Validate["Validate required fields<br/>and coordinate ranges"]
Validate --> Build["Build location_update dict<br/>with timestamp and optional fields"]
Build --> RedisWrite["Write to Redis with TTL"]
RedisWrite --> DBWrite{"Entity type == 'driver'?"}
DBWrite --> |Yes| UpdateDriver["Update driver.last_location<br/>and current_vehicle.current_location"]
DBWrite --> |No| SkipDriver["Skip driver update"]
UpdateDriver --> History["Append LocationObservation row"]
SkipDriver --> History
History --> Commit["Commit transaction"]
Commit --> Metrics["Record metric"]
Metrics --> Publish["Publish realtime event (best-effort)"]
Publish --> Return(["Return result"])
```

**Diagram sources**
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)

**Section sources**
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [tracking_service.py:209-270](file://app/transport/services/tracking_service.py#L209-L270)
- [tracking_service.py:272-340](file://app/transport/services/tracking_service.py#L272-L340)
- [tracking_service.py:342-395](file://app/transport/services/tracking_service.py#L342-L395)
- [tracking_service.py:464-516](file://app/transport/services/tracking_service.py#L464-L516)

### GEO Realtime Boundary
Responsibilities:
- Define the canonical location event envelope (version, event name, entity_type, public_ref, coordinates, observed_at, age_s, fresh flag, source).
- Re-validate payloads and reject malformed messages safely.
- Publish events onto scoped channels keyed by entity_type and public_ref.
- Serve SSE streams that begin with a snapshot and then stream incremental updates, emitting heartbeats and degraded-state frames when needed.

Design principles:
- Public references only (never internal IDs).
- Snapshot-first semantics for reconnect recovery.
- Non-blocking poll loop on the gevent event-loop thread; pubsub connection loss yields a degraded frame and exits safely.

```mermaid
classDiagram
class RealtimeBoundary {
+EVENT_VERSION
+EVENT_LOCATION_UPDATED
+ENTITY_TYPES
+CHANNEL_PREFIX
+location_channel(entity_type, public_ref) string
+build_location_event(entity_type, public_ref, location, source, now) Dict
+parse_location_event(raw) Optional[Dict]
+publish_location_event(redis, entity_type, public_ref, event) bool
+format_sse(event_name, data) string
+iter_location_events(next_message, snapshot_event, retry_ms, heartbeat_s, poll_s) Iterator~string~
}
```

**Diagram sources**
- [realtime.py:43-265](file://app/geo/realtime.py#L43-L265)

**Section sources**
- [realtime.py:59-115](file://app/geo/realtime.py#L59-L115)
- [realtime.py:118-186](file://app/geo/realtime.py#L118-L186)
- [realtime.py:189-265](file://app/geo/realtime.py#L189-L265)

### Notification Listeners
Responsibilities:
- Subscribe to transport lifecycle signals (booking created, driver assigned).
- Dispatch notifications through the notification service for ride requests and driver assignments.
- Ensure robustness by logging failures without breaking request flows.

Integration points:
- Transport signals originate from the transport module; listeners forward to NotificationService methods for actual delivery.

```mermaid
sequenceDiagram
participant Transport as "Transport Module"
participant Signals as "Signals"
participant Listeners as "Notification Listeners"
participant Service as "NotificationService"
Transport->>Signals : "emit(transport_booking_created)"
Signals-->>Listeners : "invoke handler"
Listeners->>Service : "notify_transport_ride_requested(booking)"
Transport->>Signals : "emit(transport_driver_assigned)"
Signals-->>Listeners : "invoke handler"
Listeners->>Service : "notify_driver_assigned(booking, driver_name)"
```

**Diagram sources**
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)

**Section sources**
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)

### Transport Event Listeners
Responsibilities:
- Connect module-level signals to transport-specific handlers during app initialization.
- Enrich dashboard data and create event-related transport offers when appropriate.

**Section sources**
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

## Dependency Analysis
- TrackingService depends on:
  - GEO services for distance computation and point normalization.
  - Redis for fast, TTL-scoped location cache.
  - Database for authoritative state and durable observation history.
  - GEO Realtime for best-effort event publication.
- GEO Realtime depends on:
  - Redis pub/sub for scoped channels.
  - Validation utilities for safe parsing and normalization.
- Notification Listeners depend on:
  - Signal infrastructure and NotificationService for delivery.
- Transport Event Listeners depend on:
  - Events module signals and Transport models/services.

```mermaid
graph LR
TS["TrackingService"] --> GEO["GEO Services"]
TS --> DB["Database"]
TS --> REDIS["Redis"]
TS --> RT["GEO Realtime"]
RT --> REDIS
NL["Notification Listeners"] --> NS["NotificationService"]
TEL["Transport Event Listeners"] --> TM["Transport Models/Services"]
```

**Diagram sources**
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [realtime.py:175-265](file://app/geo/realtime.py#L175-L265)
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

**Section sources**
- [tracking_service.py:54-207](file://app/transport/services/tracking_service.py#L54-L207)
- [realtime.py:175-265](file://app/geo/realtime.py#L175-L265)
- [listeners.py:280-301](file://app/notifications/listeners.py#L280-L301)
- [event_listeners.py:75-82](file://app/transport/event_listeners.py#L75-L82)

## Performance Considerations
- High-frequency location updates:
  - Prefer Redis for low-latency reads; TTL ensures stale entries expire automatically.
  - Database writes are kept minimal and atomic; each update performs a single commit.
  - Realtime publication is best-effort and non-blocking; failures do not affect persistence.
- SSE streaming:
  - Snapshot-first approach avoids replay gaps on reconnect.
  - Heartbeat frames keep intermediaries alive; poll loop is cooperative and non-blocking.
- Distance and ETA:
  - Use canonical GEO math for accurate haversine distance; ETA heuristic is linear with distance.
- Nearby drivers:
  - Filter by online/available flags and freshness cutoff before computing distances; limit results.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable:
  - Location writes still persist to the database; realtime push is skipped. Check logs for warnings and verify Redis connectivity.
- Malformed realtime events:
  - The parser rejects unknown versions, missing fields, and out-of-range coordinates; check producer payloads and version compatibility.
- SSE stream degrades:
  - A lost pubsub connection yields a degraded state frame; clients should handle reconnection and rely on snapshots.
- Invalid coordinates:
  - Validation enforces latitude/longitude ranges; ensure clients send valid GPS data.
- Authorization failures for rider tracking:
  - Only booking owners or admins can observe assigned drivers in active assignment states; verify viewer identity and booking status.

**Section sources**
- [tracking_service.py:111-121](file://app/transport/services/tracking_service.py#L111-L121)
- [tracking_service.py:166-178](file://app/transport/services/tracking_service.py#L166-L178)
- [realtime.py:118-186](file://app/geo/realtime.py#L118-L186)
- [realtime.py:224-237](file://app/geo/realtime.py#L224-L237)
- [tracking_service.py:342-395](file://app/transport/services/tracking_service.py#L342-L395)

## Conclusion
The real-time transport system combines robust location persistence, efficient caching, and best-effort realtime delivery to provide reliable live tracking for drivers and passengers. TrackingService centralizes validation, persistence, and authorization, while GEO Realtime ensures safe, scoped, and resilient streaming. Notification listeners integrate seamlessly with the transport lifecycle to keep all parties informed. With careful attention to performance and error handling, the system scales under high-frequency updates and recovers gracefully from network interruptions.

[No sources needed since this section summarizes without analyzing specific files]