# Event Bus & Stream Processing

<cite>
**Referenced Files in This Document**
- [bus.py](file://app/notiﬁcations/events/bus.py)
- [outbox.py](file://app/notiﬁcations/events/outbox.py)
- [models.py](file://app/notiﬁcations/events/models.py)
- [schemas.py](file://app/notiﬁcations/events/schemas.py)
- [publisher.py](file://app/notiﬁcations/events/publisher.py)
- [consumers.py](file://app/notiﬁcations/events/consumers.py)
- [registry.py](file://app/notiﬁcations/events/registry.py)
- [replay.py](file://app/notiﬁcations/events/replay.py)
- [context.py](file://app/notiﬁcations/events/context.py)
- [__init__.py](file://app/notiﬁcations/events/__init__.py)
- [README.md](file://app/notiﬁcations/README.md)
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
This document explains the Redis Streams-based event bus and outbox pattern used to deliver domain events reliably across AFCON360 services. It covers:
- Reliable publishing through a transactional outbox
- Consumer registration and fan-out processing
- Stream routing, consumer groups, and at-least-once delivery
- Dead letter handling and replay capabilities
- Monitoring, debugging, scaling, and performance guidance

The system separates durable facts (domain events) from communication artifacts (notifications), ensuring that business state changes are never lost or duplicated even when downstream consumers fail.

## Project Structure
The event backbone lives under `app/notifications/events` and is intentionally layered:
- Schema and tracing utilities define the canonical envelope and correlation context
- Registry defines event taxonomy and validation contracts
- Publisher stages events into PostgreSQL as both ledger and outbox rows
- Outbox relay publishes pending rows to Redis Streams
- EventBus wraps Redis Streams for producing and consuming
- Consumers implement idempotent handlers with error classification
- Replay supports targeted reprocessing without disturbing other consumers

```mermaid
graph TB
subgraph "Producer"
P["Domain Service"]
Pub["EventPublisher<br/>build_envelope + stage"]
end
subgraph "Persistence"
Ledger["domain_events"]
Outbox["outbox_events"]
Idem["processed_events"]
end
subgraph "Relay"
Relay["OutboxRelay<br/>claim + publish_row"]
end
subgraph "Bus"
Bus["EventBus<br/>Redis Streams"]
end
subgraph "Consumers"
NC["NotificationConsumer"]
AC["AuditConsumer"]
AnC["AnalyticsConsumer"]
WC["WebhookConsumer"]
end
P --> Pub
Pub --> Ledger
Pub --> Outbox
Relay --> Bus
Outbox --> Relay
Bus --> NC
Bus --> AC
Bus --> AnC
Bus --> WC
NC --> Idem
AC --> Idem
AnC --> Idem
WC --> Idem
```

**Diagram sources**
- [publisher.py:96-174](file://app/notiﬁcations/events/publisher.py#L96-L174)
- [outbox.py:57-200](file://app/notiﬁcations/events/outbox.py#L57-L200)
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)
- [models.py:80-333](file://app/notiﬁcations/events/models.py#L80-L333)

**Section sources**
- [__init__.py:1-47](file://app/notiﬁcations/events/__init__.py#L1-L47)
- [README.md:131-164](file://app/notiﬁcations/README.md#L131-L164)

## Core Components
- EventEnvelope: Canonical wire format carrying identity, aggregate, actor, tracing, payload, and metadata.
- EventRegistry and EventType: Centralized taxonomy, versioning, required fields, and visibility flags.
- EventPublisher: Builds envelopes, validates against registry, and stages ledger + outbox rows atomically.
- OutboxRelay: Claims due outbox rows, publishes to Redis, applies backoff and dead-lettering.
- EventBus: Thin wrapper over Redis Streams for publish, read, ack, group management, and metrics.
- BaseConsumer and concrete consumers: Notification, Audit, Analytics, Webhook — all idempotent via processed_events.
- EventReplayer: Targeted replay of historical events without disturbing unrelated consumers.
- Context propagation: Correlation and causation IDs propagate across request, task, and consumer boundaries.

Key guarantees:
- Atomicity: Events are written in the same DB transaction as business changes.
- Idempotency: Stable event_id plus processed_events ensure safe redelivery.
- Traceability: correlation_id chains journeys; causation_id links parent-child events.
- Versioning: event_version allows payload evolution without breaking old consumers.
- Replay: Durable ledger enables targeted reprocessing.

**Section sources**
- [schemas.py:61-227](file://app/notiﬁcations/events/schemas.py#L61-L227)
- [registry.py:33-232](file://app/notiﬁcations/events/registry.py#L33-L232)
- [publisher.py:96-259](file://app/notiﬁcations/events/publisher.py#L96-L259)
- [outbox.py:57-238](file://app/notiﬁcations/events/outbox.py#L57-L238)
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)
- [replay.py:34-188](file://app/notiﬁcations/events/replay.py#L34-L188)
- [context.py:41-146](file://app/notiﬁcations/events/context.py#L41-L146)

## Architecture Overview
The architecture uses a transactional outbox to guarantee reliable publication, Redis Streams for durable fan-out, and idempotent consumers for safe processing.

```mermaid
sequenceDiagram
participant Svc as "Domain Service"
participant Pub as "EventPublisher"
participant DB as "PostgreSQL"
participant Relay as "OutboxRelay"
participant Bus as "EventBus (Redis Streams)"
participant C1 as "NotificationConsumer"
participant C2 as "AuditConsumer"
participant C3 as "AnalyticsConsumer"
participant C4 as "WebhookConsumer"
Svc->>Pub : emit_event(event_type, payload, ...)
Pub->>DB : flush DomainEvent + OutboxEvent (no commit)
Note over Pub,DB : Rows join caller's transaction
Svc->>Svc : db.session.commit()
Relay->>DB : claim due outbox rows (SKIP LOCKED)
Relay->>Bus : xadd namespaced stream + firehose
Bus-->>C1 : xreadgroup batch
Bus-->>C2 : xreadgroup batch
Bus-->>C3 : xreadgroup batch
Bus-->>C4 : xreadgroup batch
C1->>Bus : xack on success
C2->>Bus : xack on success
C3->>Bus : xack on success
C4->>Bus : xack on success
```

**Diagram sources**
- [publisher.py:177-259](file://app/notiﬁcations/events/publisher.py#L177-L259)
- [outbox.py:65-200](file://app/notiﬁcations/events/outbox.py#L65-L200)
- [bus.py:85-202](file://app/notiﬁcations/events/bus.py#L85-L202)
- [consumers.py:93-127](file://app/notiﬁcations/events/consumers.py#L93-L127)

## Detailed Component Analysis

### Event Envelope and Tracing
- EventEnvelope carries immutable identity, aggregate, actor, tracing, payload, and metadata.
- Metadata captures environment, hostname, request headers, and extra diagnostics.
- child() creates causally linked child events for forensics.
- Context propagation uses contextvars to maintain correlation/causation across threads/greenlets/asyncio.

```mermaid
classDiagram
class EventEnvelope {
+string event_type
+dict payload
+string event_id
+int event_version
+string aggregate_type
+string aggregate_id
+string actor_type
+string actor_id
+string correlation_id
+string causation_id
+datetime occurred_at
+dict metadata
+to_dict() dict
+to_json() string
+from_dict(data) EventEnvelope
+from_json(raw) EventEnvelope
+from_model(event) EventEnvelope
+get(key, default) any
+user_id int?
+child(event_type, payload, **kwargs) EventEnvelope
}
class EventMeta {
+string source
+string environment
+string hostname
+string request_id
+string ip_address
+string user_agent
+dict extra
+to_dict() dict
+from_dict(data) EventMeta
}
EventEnvelope --> EventMeta : "metadata"
```

**Diagram sources**
- [schemas.py:61-227](file://app/notiﬁcations/events/schemas.py#L61-L227)
- [context.py:41-146](file://app/notiﬁcations/events/context.py#L41-L146)

**Section sources**
- [schemas.py:61-227](file://app/notiﬁcations/events/schemas.py#L61-L227)
- [context.py:41-146](file://app/notiﬁcations/events/context.py#L41-L146)

### Event Registry and Taxonomy
- EventType enumerates canonical event types across identity, security, KYC, wallet, accommodation, bookings, transport, events, cross-module coordination, messaging, and system.
- EventDefinition stores version, description, aggregate type, required fields, audit flag, external visibility, and optional validator.
- EventRegistry enforces validation, strict mode for CI, and tracks externally visible events for partner webhooks.

Practical implications:
- Required fields prevent malformed payloads from reaching consumers.
- Versioning allows schema evolution without breaking older consumers.
- External visibility gates which events can be exposed to partners.

**Section sources**
- [registry.py:33-232](file://app/notiﬁcations/events/registry.py#L33-L232)
- [registry.py:235-390](file://app/notiﬁcations/events/registry.py#L235-L390)

### Publisher and Transactional Outbox
- EventPublisher.build_envelope validates against registry, resolves actor, and constructs an envelope with correlation/causation context.
- EventPublisher.stage writes DomainEvent and OutboxEvent rows using flush(), joining the caller’s transaction.
- emit_event returns None on staging failure without raising, protecting business operations.
- publish_event commits immediately for fire-and-forget scenarios.

```mermaid
flowchart TD
Start(["emit_event"]) --> Build["Build envelope<br/>validate + resolve actor"]
Build --> Stage["Stage DomainEvent + OutboxEvent<br/>flush() only"]
Stage --> Commit{"Caller committed?"}
Commit --> |Yes| Done(["Atomic with business change"])
Commit --> |No| Defer(["Relay will publish later"])
```

**Diagram sources**
- [publisher.py:96-174](file://app/notiﬁcations/events/publisher.py#L96-L174)
- [publisher.py:177-259](file://app/notiﬁcations/events/publisher.py#L177-L259)

**Section sources**
- [publisher.py:96-259](file://app/notiﬁcations/events/publisher.py#L96-L259)

### Outbox Relay and Backoff
- OutboxRelay.claim selects due rows with SKIP LOCKED for horizontal scaling, marking them publishing and locking per worker.
- publish_row deserializes envelope, calls EventBus.publish, updates status, and marks ledger published.
- _fail increments attempts, sets next available_at with exponential backoff, and dead-letters after max_attempts.
- run_once batches work, handles bus unavailability, and reports counters.

```mermaid
flowchart TD
Claim["Claim due rows<br/>SKIP LOCKED"] --> ForEach{"For each row"}
ForEach --> Deserialize["Deserialize envelope"]
Deserialize --> Publish["Bus.publish(envelope)"]
Publish --> Success{"Success?"}
Success --> |Yes| MarkPublished["Mark outbox + ledger published"]
Success --> |No| Fail["Increment attempts + backoff"]
Fail --> Retry{"Attempts < max?"}
Retry --> |Yes| Schedule["Set available_at + FAILED"]
Retry --> |No| DLQ["Dead letter + mark ledger"]
MarkPublished --> Next["Next row"]
Schedule --> Next
DLQ --> Next
Next --> End(["Batch complete"])
```

**Diagram sources**
- [outbox.py:65-200](file://app/notiﬁcations/events/outbox.py#L65-L200)

**Section sources**
- [outbox.py:57-238](file://app/notiﬁcations/events/outbox.py#L57-L238)

### EventBus and Redis Streams
- EventBus.publish appends to namespaced stream and firehose, returning message id or raising PublishError.
- Consumer groups are created idempotently; read uses xreadgroup with block for idle waiting.
- claim_stale reclaims messages from dead consumers via xautoclaim.
- ack acknowledges successful processing; pending_count and stream_length provide observability.

```mermaid
classDiagram
class EventBus {
+int maxlen
+client
+available() bool
+publish(envelope) string?
+ensure_group(stream, group) bool
+read(group, consumer, stream, count, block_ms) list
+claim_stale(group, consumer, stream, min_idle_ms, count) list
+ack(group, message_id, stream) void
+pending_count(group, stream) int
+stream_length(stream) int
}
```

**Diagram sources**
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)

**Section sources**
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)

### Consumers and Registration
- BaseConsumer provides interested_in filtering, already_processed check, correlation scope, and outcome recording.
- NotificationConsumer resolves directives via policy engine and sends notifications by roles or users.
- AuditConsumer writes compliance records; AnalyticsConsumer emits structured logs; WebhookConsumer queues outbound deliveries with signing and retry model.
- ConsumerRegistry dispatches to all consumers, isolating failures and updating ledger status.

```mermaid
classDiagram
class BaseConsumer {
+string name
+interested_in(envelope) bool
+process(envelope) any
+already_processed(event_id) bool
+handle(envelope) dict
}
class NotificationConsumer {
+name = "notification"
+interested_in(envelope) bool
+process(envelope) dict
}
class AuditConsumer {
+name = "audit"
+interested_in(envelope) bool
+process(envelope) dict
}
class AnalyticsConsumer {
+name = "analytics"
+process(envelope) dict
}
class WebhookConsumer {
+name = "webhook"
+interested_in(envelope) bool
+process(envelope) dict
+sign(secret, body, timestamp) string
}
class ConsumerRegistry {
+register(consumer) BaseConsumer
+dispatch(envelope, only) dict
}
BaseConsumer <|-- NotificationConsumer
BaseConsumer <|-- AuditConsumer
BaseConsumer <|-- AnalyticsConsumer
BaseConsumer <|-- WebhookConsumer
ConsumerRegistry --> BaseConsumer : "dispatches to"
```

**Diagram sources**
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)

**Section sources**
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)

### Event Replay and Dead Letter Handling
- EventReplayer queries the durable ledger with filters, supports dry runs, targeted replay, and reset_consumer opt-in.
- Dead letters occur when outbox retries exceed max_attempts or when consumers raise PermanentConsumerError.
- Admin tools can inspect and requeue dead-lettered rows.

```mermaid
flowchart TD
Filter["Filter domain_events<br/>by type/time/correlation/status"] --> DryRun{"dry_run?"}
DryRun --> |Yes| Report["Return preview counts + ids"]
DryRun --> |No| Reset{"reset_consumer?"}
Reset --> |Yes| Clear["Clear processed_events for target consumers"]
Reset --> |No| Dispatch["Dispatch envelope to selected consumers"]
Clear --> Dispatch
Dispatch --> Update["Update ledger status based on results"]
Update --> Done(["Replay complete"])
```

**Diagram sources**
- [replay.py:34-188](file://app/notiﬁcations/events/replay.py#L34-L188)
- [outbox.py:138-166](file://app/notiﬁcations/events/outbox.py#L138-L166)
- [consumers.py:108-127](file://app/notiﬁcations/events/consumers.py#L108-L127)

**Section sources**
- [replay.py:34-188](file://app/notiﬁcations/events/replay.py#L34-L188)
- [outbox.py:138-238](file://app/notiﬁcations/events/outbox.py#L138-L238)
- [consumers.py:108-127](file://app/notiﬁcations/events/consumers.py#L108-L127)

## Dependency Analysis
- Producer depends on registry for validation and context for tracing.
- Publisher depends on models for ledger and outbox rows.
- OutboxRelay depends on EventBus and models for claiming and publishing.
- EventBus depends on Redis client and schemas for decoding.
- Consumers depend on models, registry, policy engine, and idempotency table.
- Replay depends on models and consumer registry for targeted dispatch.

```mermaid
graph LR
Registry["EventRegistry"] --> Publisher["EventPublisher"]
Context["Context Propagation"] --> Publisher
Publisher --> Models["Models (DomainEvent, OutboxEvent)"]
Models --> OutboxRelay["OutboxRelay"]
OutboxRelay --> Bus["EventBus"]
Bus --> Consumers["Consumers"]
Consumers --> Models
Replay["EventReplayer"] --> Models
Replay --> Consumers
```

**Diagram sources**
- [publisher.py:96-259](file://app/notiﬁcations/events/publisher.py#L96-L259)
- [outbox.py:57-238](file://app/notiﬁcations/events/outbox.py#L57-L238)
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)
- [replay.py:34-188](file://app/notiﬁcations/events/replay.py#L34-L188)

**Section sources**
- [publisher.py:96-259](file://app/notiﬁcations/events/publisher.py#L96-L259)
- [outbox.py:57-238](file://app/notiﬁcations/events/outbox.py#L57-L238)
- [bus.py:48-254](file://app/notiﬁcations/events/bus.py#L48-L254)
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)
- [replay.py:34-188](file://app/notiﬁcations/events/replay.py#L34-L188)

## Performance Considerations
- Batch sizes: Tune OutboxRelay.batch_size and EventBus.read(count) to balance throughput and latency.
- Stream trimming: DEFAULT_MAXLEN bounds memory while preserving durable history in PostgreSQL.
- Consumer groups: Use distinct groups per consumer to avoid contention and enable independent scaling.
- Stale reclaim: Adjust claim_stale min_idle_ms to reclaim stranded messages promptly without false positives.
- Backoff schedule: Exponential backoff prevents hot loops during Redis outages; cap at MAX_BACKOFF.
- Indexing: Ensure indexes on status, available_at, event_type, correlation_id, and aggregate keys exist for efficient claims and queries.
- Graceful degradation: EventBus.available checks allow producers to fall back to outbox-only mode when Redis is unavailable.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Redis unavailable: EventBus.publish raises PublishError; OutboxRelay defers and retries with backoff. Monitor bus availability and outbox stats.
- Duplicate processing: Verify processed_events entries; BaseConsumer skips duplicates automatically.
- Poisoned messages: Check last_error and attempts; dead-lettered rows require manual inspection and requeue.
- Stuck locks: stale_lock_seconds assumes orphaned rows; adjust if workers take longer than expected.
- Missing consumers: Ensure ConsumerRegistry registers all intended consumers; use only parameter for targeted dispatch.
- Correlation traces: Use trace(correlation_id) to reconstruct journeys and identify failed steps.

Operational tips:
- Use EventReplayer.dry_run to preview impact before replay.
- Use OutboxRelay.dead_letters and requeue for DLQ remediation.
- Monitor pending_count and stream_length for queue depth and backlog.

**Section sources**
- [bus.py:72-80](file://app/notiﬁcations/events/bus.py#L72-L80)
- [outbox.py:138-238](file://app/notiﬁcations/events/outbox.py#L138-L238)
- [consumers.py:93-127](file://app/notiﬁcations/events/consumers.py#L93-L127)
- [replay.py:70-188](file://app/notiﬁcations/events/replay.py#L70-L188)

## Conclusion
The event bus combines a transactional outbox, Redis Streams, and idempotent consumers to deliver reliable, scalable, and observable event processing. The design ensures atomicity between business state and event publication, protects against duplicates, supports targeted replay, and provides clear operational controls for monitoring and recovery.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Event Schema Definition
Canonical envelope fields include event_id, event_type, event_version, aggregate identifiers, actor information, correlation/causation IDs, occurrence time, payload, and metadata.

**Section sources**
- [schemas.py:61-227](file://app/notiﬁcations/events/schemas.py#L61-L227)

### Message Routing
- Namespacing: event_type determines stream namespace (e.g., payment.successful -> afcon360:events:payment).
- Firehose: All events also append to afcon360:events:all for global consumption.
- Consumer groups: Each consumer group reads independently; ack semantics ensure at-least-once delivery.

**Section sources**
- [bus.py:38-46](file://app/notiﬁcations/events/bus.py#L38-L46)
- [bus.py:85-108](file://app/notiﬁcations/events/bus.py#L85-L108)

### Practical Examples

Publishing events:
- Use emit_event inside a service method, then commit the session so the event and business change are atomic.
- For fire-and-forget tasks, use publish_event which commits immediately.

Registering consumers:
- Implement a subclass of BaseConsumer with interested_in and process methods.
- Register it with ConsumerRegistry so it receives dispatched events.

Handling failures:
- Raise RetryableConsumerError for transient errors to trigger redelivery.
- Raise PermanentConsumerError to move to dead letter.
- Inspect OutboxRelay.dead_letters and use requeue after fixing root causes.

Monitoring and debugging:
- Track EventBus.pending_count and stream_length for queue health.
- Use EventReplayer.trace(correlation_id) to reconstruct journeys.
- Use EventReplayer.preview and dry_run to validate replays.

Scaling considerations:
- Run multiple OutboxRelay workers; SKIP LOCKED prevents double-publishing.
- Scale consumers horizontally with unique consumer names per instance.
- Tune batch sizes, block times, and backoff schedules for high-throughput environments.

**Section sources**
- [publisher.py:177-259](file://app/notiﬁcations/events/publisher.py#L177-L259)
- [consumers.py:52-454](file://app/notiﬁcations/events/consumers.py#L52-L454)
- [outbox.py:65-238](file://app/notiﬁcations/events/outbox.py#L65-L238)
- [bus.py:129-223](file://app/notiﬁcations/events/bus.py#L129-L223)
- [replay.py:70-188](file://app/notiﬁcations/events/replay.py#L70-L188)