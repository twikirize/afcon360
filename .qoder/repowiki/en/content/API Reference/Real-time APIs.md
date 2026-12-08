# Real-time APIs

<cite>
**Referenced Files in This Document**
- [app/__init__.py](file://app/__init__.py)
- [app/extensions.py](file://app/extensions.py)
- [app/accommodation/sockets.py](file://app/accommodation/sockets.py)
- [app/production_console/sockets.py](file://app/production_console/sockets.py)
- [app/monitor/broadcaster.py](file://app/monitor/broadcaster.py)
- [app/backup/backup_service.py](file://app/backup/backup_service.py)
- [app/geo/routes.py](file://app/geo/routes.py)
- [tests/test_geo_rider_tracking.py](file://tests/test_geo_rider_tracking.py)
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
This document specifies the real-time communication interfaces used by the application, focusing on Socket.IO namespaces, connection and authorization flows, event types, room/channel patterns, and error handling. It also documents the Server-Sent Events (SSE) rider tracking stream as a complementary real-time channel for live driver updates and booking status changes. The goal is to provide clear specifications for clients connecting for live updates, driver tracking, booking confirmations, and system alerts, along with practical implementation guidance for reconnection and graceful degradation.

## Project Structure
Real-time capabilities are implemented across several modules:
- Application bootstrap configures Flask-SocketIO and registers namespaces.
- A production console namespace provides authenticated, role-gated log streaming.
- An accommodation dashboard namespace demonstrates login-required connections and subscription semantics.
- A monitor broadcaster emits structured reservation events to all connected clients.
- A backup progress tracker emits lifecycle updates over Socket.IO.
- Rider tracking uses an SSE endpoint backed by Redis pub/sub for live location and state frames.

```mermaid
graph TB
Client["Client App"] --> |WebSocket| SIO["Flask-SocketIO Server"]
SIO --> NS_Console["Production Console Namespace<br/>/console"]
SIO --> NS_Host["Host Dashboard Namespace<br/>/ws/host-dashboard"]
SIO --> Broadcaster["Monitor Broadcaster"]
SIO --> Backup["Backup Progress Emitter"]
Client --> |SSE| Stream["Rider Tracking Stream<br/>/geo/rider/<ref>/stream"]
Stream --> Redis["Redis Pub/Sub Channels"]
```

**Diagram sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)
- [app/accommodation/sockets.py:1-16](file://app/accommodation/sockets.py#L1-L16)
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)
- [app/backup/backup_service.py:150-176](file://app/backup/backup_service.py#L150-L176)
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)

**Section sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)

## Core Components
- Socket.IO server initialization and message queue configuration.
- Namespaces:
  - Production Console (/console): owner/super-admin only, with history, filtering, and ping/pong.
  - Host Dashboard (/ws/host-dashboard): login_required, subscribe semantics.
- Broadcasters:
  - Monitor reservation events broadcast to all clients.
  - Backup progress emitter per operation.
- Rider tracking SSE:
  - Snapshot then live location frames; closed on terminal states or access changes.

Key responsibilities:
- Authorization at connect time for sensitive namespaces.
- Best-effort broadcasting that never blocks core business flows.
- Per-tick revalidation for rider tracking streams.

**Section sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)
- [app/accommodation/sockets.py:1-16](file://app/accommodation/sockets.py#L1-L16)
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)
- [app/backup/backup_service.py:150-176](file://app/backup/backup_service.py#L150-L176)
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)

## Architecture Overview
The runtime architecture combines WebSocket-based namespaces for admin and operational dashboards with an SSE-based stream for passenger-facing rider tracking. Redis acts as both a cache/pub-sub backend and optional Socket.IO message queue.

```mermaid
sequenceDiagram
participant C as "Client"
participant S as "Socket.IO Server"
participant N as "ProductionConsoleNamespace"
participant R as "Redis"
C->>S : Connect /console
S->>N : on_connect(auth?)
N->>N : Validate request context + current_user
N->>N : Check roles (owner/super_admin)
alt Authorized
N-->>C : emit("connected", {status,user,role})
N-->>C : emit("history", {events})
else Unauthorized
N-->>C : disconnect()
end
C->>S : emit("ping", {timestamp?})
S->>N : on_ping(data)
N-->>C : emit("pong", {timestamp})
```

**Diagram sources**
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)

## Detailed Component Analysis

### Socket.IO Initialization and Configuration
- Async mode and message queue are configured during app startup.
- If Redis is unavailable or async_mode requires monkey-patching not present, Socket.IO runs single-process without cross-worker fan-out via message queue.
- Namespaces are registered after Socket.IO init when enabled.

```mermaid
flowchart TD
Start(["App Startup"]) --> CheckEnabled{"SOCKETIO_ENABLED?"}
CheckEnabled --> |No| Skip["Skip Socket.IO init"]
CheckEnabled --> |Yes| ProbeRedis["Probe Redis availability"]
ProbeRedis --> QueueOK{"Message queue usable?"}
QueueOK --> |Yes| InitMQ["Init Socket.IO with message_queue=REDIS_URL"]
QueueOK --> |No| SingleProc["Init Socket.IO single-process"]
InitMQ --> RegisterNS["Register namespaces"]
SingleProc --> RegisterNS
RegisterNS --> End(["Ready"])
Skip --> End
```

**Diagram sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)

**Section sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)

### Production Console Namespace (/console)
- Purpose: Real-time log streaming for authorized Owner/Super Admin users.
- Connection:
  - Requires HTTP request context and authenticated user.
  - Role check enforces owner or super_admin.
- Events:
  - Server-to-client:
    - connected: initial handshake payload including user and role.
    - history: recent events list.
    - history_cleared: confirmation after clearing history.
    - pong: response to ping.
    - error: permission or operation errors.
  - Client-to-server:
    - request_history: fetch recent events.
    - clear_history: clear logs (owner only).
    - filter_change: client-side filter update (acknowledged).
    - ping: health check.

```mermaid
classDiagram
class ProductionConsoleNamespace {
+on_connect(auth)
+on_disconnect()
+on_request_history(data)
+on_clear_history(data)
+on_filter_change(data)
+on_ping(data)
}
```

**Diagram sources**
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)

**Section sources**
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)

### Host Dashboard Namespace (/ws/host-dashboard)
- Purpose: Login-required dashboard channel for host operations.
- Connection:
  - Protected by login_required.
- Events:
  - on_connect: logs connection identity.
  - on_subscribe: accepts a channel name from client and logs subscription intent.

```mermaid
classDiagram
class HostDashboardNamespace {
+on_connect()
+on_subscribe(data)
}
```

**Diagram sources**
- [app/accommodation/sockets.py:1-16](file://app/accommodation/sockets.py#L1-L16)

**Section sources**
- [app/accommodation/sockets.py:1-16](file://app/accommodation/sockets.py#L1-L16)

### Monitor Reservation Event Broadcaster
- Purpose: Decoupled best-effort broadcast of reservation/confirmation events to all connected monitor clients.
- Contract:
  - Emits reservation_event with type, status, ticket_type_id, quantity, available, message, timestamp.
  - Errors are logged and swallowed to avoid blocking reservation flows.

```mermaid
flowchart TD
EmitStart["Broadcast reservation_event"] --> BuildPayload["Build payload with metadata"]
BuildPayload --> TryEmit{"socketio.emit()"}
TryEmit --> |Success| Done["Clients receive event"]
TryEmit --> |Exception| LogWarn["Log warning and continue"]
```

**Diagram sources**
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)

**Section sources**
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)

### Backup Progress Emitter
- Purpose: Emit backup lifecycle progress to UI clients over Socket.IO within a specific namespace.
- Behavior:
  - Emits backup_progress with snapshot of internal state.
  - Never lets socket errors break the backup process.

```mermaid
flowchart TD
StateChange["Backup step/progress change"] --> GetState["get_state() under lock"]
GetState --> Emit["emit('backup_progress', state, namespace)"]
Emit --> NextStep["Continue backup flow"]
```

**Diagram sources**
- [app/backup/backup_service.py:150-176](file://app/backup/backup_service.py#L150-L176)

**Section sources**
- [app/backup/backup_service.py:150-176](file://app/backup/backup_service.py#L150-L176)

### Rider Tracking SSE Stream
- Purpose: Provide passengers with a live view of driver location and booking status using Server-Sent Events.
- Flow:
  - Validates booking reference and viewer permissions.
  - Emits an initial snapshot or missing/state frame.
  - Subscribes to Redis pub/sub driver channel and yields live location frames.
  - Revalidates subject on each tick; closes stream if terminal state, assignment released, or driver changed.
  - Gracefully degrades to snapshot-only when realtime channel is unavailable.

```mermaid
sequenceDiagram
participant P as "Passenger Client"
participant G as "Geo Route"
participant TS as "TrackingService"
participant RS as "Redis Pub/Sub"
P->>G : GET /geo/rider/{ref}/stream
G->>TS : get_rider_tracking_subject(ref)
TS-->>G : {allowed, driver_public_ref, reason?}
alt Allowed
G->>RS : subscribe(location_channel(driver))
G-->>P : event : snapshot (or state : missing)
loop Live frames
RS-->>G : location event
G-->>P : event : location
Note over G : Revalidate subject on each tick
alt Terminal or mismatch
G-->>P : event : state {status : closed}
end
end
else Not allowed
G-->>P : 404
end
```

**Diagram sources**
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)

**Section sources**
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)
- [tests/test_geo_rider_tracking.py:219-379](file://tests/test_geo_rider_tracking.py#L219-L379)

## Dependency Analysis
- Socket.IO depends on:
  - Flask-SocketIO extension.
  - Optional Redis message queue for multi-worker fan-out.
  - Authentication and role checks for protected namespaces.
- Rider tracking depends on:
  - Transport service for subject validation.
  - Redis pub/sub for driver location channels.
  - Robust error handling to degrade to snapshot-only when Redis is unavailable.

```mermaid
graph LR
Extensions["app/extensions.py"] --> SIO["Flask-SocketIO"]
Init["app/__init__.py"] --> SIO
Init --> NS_C["Production Console Namespace"]
Init --> NS_H["Host Dashboard Namespace"]
Broadcaster["app/monitor/broadcaster.py"] --> SIO
Backup["app/backup/backup_service.py"] --> SIO
GeoRoutes["app/geo/routes.py"] --> Redis["Redis Pub/Sub"]
Tests["tests/test_geo_rider_tracking.py"] --> GeoRoutes
```

**Diagram sources**
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)
- [app/accommodation/sockets.py:1-16](file://app/accommodation/sockets.py#L1-L16)
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)
- [app/backup/backup_service.py:150-176](file://app/backup/backup_service.py#L150-L176)
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)
- [tests/test_geo_rider_tracking.py:219-379](file://tests/test_geo_rider_tracking.py#L219-L379)

**Section sources**
- [app/extensions.py:28-32](file://app/extensions.py#L28-L32)
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)

## Performance Considerations
- Socket.IO message queue:
  - Only enable when Redis is reachable; otherwise run single-process to avoid blocking retries.
  - Cross-worker fan-out is tracked separately when message queue is disabled.
- Broadcasting:
  - All broadcasts are best-effort; failures are logged and do not block business logic.
- Rider tracking:
  - Per-tick revalidation ensures minimal overhead while maintaining security.
  - Degradation path avoids long waits when Redis pub/sub is unavailable.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Socket.IO disabled:
  - Verify SOCKETIO_ENABLED and Redis connectivity; check logs for single-process fallback messages.
- Production console connection rejected:
  - Ensure request context exists, user is authenticated, and has owner or super_admin role.
- Reservation events not received:
  - Confirm broadcaster emits reservation_event; inspect warnings for failed emits.
- Rider tracking stream closed early:
  - Check booking status transitions, assignment release, or driver mismatch; verify Redis pub/sub availability.

**Section sources**
- [app/__init__.py:1230-1283](file://app/__init__.py#L1230-L1283)
- [app/production_console/sockets.py:20-129](file://app/production_console/sockets.py#L20-L129)
- [app/monitor/broadcaster.py:1-43](file://app/monitor/broadcaster.py#L1-L43)
- [app/geo/routes.py:913-1043](file://app/geo/routes.py#L913-L1043)
- [tests/test_geo_rider_tracking.py:219-379](file://tests/test_geo_rider_tracking.py#L219-L379)

## Conclusion
The real-time layer combines Socket.IO namespaces for secure, role-gated dashboards and an SSE-based rider tracking stream for passenger visibility. Socket.IO is initialized conditionally with robust fallbacks, and broadcasters ensure non-blocking delivery. Rider tracking enforces strict per-tick authorization and gracefully degrades when realtime channels are unavailable. Clients should implement reconnection logic, handle closed states, and respect best-effort semantics for broadcasts.

[No sources needed since this section summarizes without analyzing specific files]