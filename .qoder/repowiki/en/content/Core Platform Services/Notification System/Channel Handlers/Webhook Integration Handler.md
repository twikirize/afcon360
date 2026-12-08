# Webhook Integration Handler

<cite>
**Referenced Files in This Document**
- [webhook.py](file://app/notifications/channel_handlers/webhook.py)
- [webhooks.py](file://app/notifications/events/webhooks.py)
- [consumers.py](file://app/notifications/events/consumers.py)
- [models.py](file://app/notifications/events/models.py)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
- [webhooks_api.py](file://app/wallet/api/webhooks.py)
- [webhook_event_model.py](file://app/wallet/models/webhook_event.py)
- [webhook_service.py](file://app/wallet/services/webhook_service.py)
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
This document explains the webhook integration handler used to receive external system notifications and deliver platform events to partner endpoints. It covers two distinct flows:

- Inbound provider webhooks: HTTP endpoints verify signatures, optionally encrypt raw payloads, enqueue events, and rely on a background worker for idempotent financial processing.
- Outbound partner webhooks: Platform events are fanned out to registered partners with HMAC signature headers, timestamped replay protection, retry backoff, circuit breaker, dead-letter handling, and admin replay.

The goal is to help you configure endpoints, understand security measures, implement custom processors, and monitor delivery status reliably.

## Project Structure
The webhook subsystem spans inbound API routes, a Celery-based processor, outbound event consumers, persistence models, and an administrative service layer.

```mermaid
graph TB
subgraph "Inbound Provider Webhooks"
API["Flask Routes<br/>/webhooks/*"]
Model["WebhookEvent Row"]
Worker["Celery Worker<br/>process_webhook_events"]
Wallet["WalletService.deposit()"]
end
subgraph "Outbound Partner Webhooks"
Consumer["WebhookConsumer<br/>fans out deliveries"]
Delivery["WebhookDelivery Rows"]
Dispatcher["WebhookDispatcher<br/>HTTP POST + HMAC"]
Subscription["EventSubscription"]
end
API --> Model
Model --> Worker
Worker --> Wallet
Consumer --> Delivery
Delivery --> Dispatcher
Dispatcher --> Subscription
```

**Diagram sources**
- [webhooks_api.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_event_model.py:6-21](file://app/wallet/models/webhook_event.py#L6-L21)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [consumers.py:294-373](file://app/notifications/events/consumers.py#L294-L373)
- [models.py:246-332](file://app/notifications/events/models.py#L246-L332)
- [webhooks.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)

**Section sources**
- [webhooks_api.py:1-302](file://app/wallet/api/webhooks.py#L1-L302)
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)
- [consumers.py:1-454](file://app/notifications/events/consumers.py#L1-L454)
- [models.py:1-333](file://app/notifications/events/models.py#L1-L333)
- [webhooks.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)
- [webhook_event_model.py:1-36](file://app/wallet/models/webhook_event.py#L1-L36)
- [webhook_service.py:1-72](file://app/wallet/services/webhook_service.py#L1-L72)

## Core Components
- Inbound webhook API: Validates provider-specific signatures or API keys, scrubs sensitive fields, optionally encrypts raw bodies, and enqueues `WebhookEvent` rows.
- Background worker: Re-verifies signatures, applies idempotency, credits wallets, marks payouts complete/failed, and implements exponential backoff and dead-lettering.
- Outbound consumer: Fans domain events to active subscriptions, builds stable payloads, and records per-attempt deliveries.
- Outbound dispatcher: Sends HTTP POST requests with HMAC-SHA256 signatures, timestamps, and delivery IDs; applies retry backoff, circuit breaker, and dead-letter transitions.
- Models: Define subscription configuration, delivery attempts, and inbound event storage.
- Service layer: Provides pagination, stats, detail retrieval, retry, delete, and bulk delete operations for inbound webhook events.

**Section sources**
- [webhooks_api.py:23-281](file://app/wallet/api/webhooks.py#L23-L281)
- [webhook_processor.py:41-621](file://app/tasks/webhook_processor.py#L41-L621)
- [consumers.py:294-373](file://app/notifications/events/consumers.py#L294-L373)
- [webhooks.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)
- [models.py:246-332](file://app/notifications/events/models.py#L246-L332)
- [webhook_event_model.py:6-36](file://app/wallet/models/webhook_event.py#L6-L36)
- [webhook_service.py:9-72](file://app/wallet/services/webhook_service.py#L9-L72)

## Architecture Overview
The system separates inbound payment-provider callbacks from outbound partner event subscriptions.

```mermaid
sequenceDiagram
participant Provider as "Payment Provider"
participant API as "Flask /webhooks/*"
participant DB as "webhook_events"
participant Worker as "Celery process_webhook_events"
participant Wallet as "WalletService.deposit()"
Provider->>API : POST with signature/API key
API->>API : Verify signature or API key
API->>DB : Insert scrubbed payload + optional encrypted raw_body
API-->>Provider : 202 Accepted
Worker->>DB : Fetch due events
Worker->>Worker : Re-verify stored signature
Worker->>Wallet : deposit(user_id, amount, currency, client_request_id)
Wallet-->>Worker : Transaction result
Worker->>DB : Mark processed or failed/dead_letter
```

**Diagram sources**
- [webhooks_api.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)
- [webhook_event_model.py:6-21](file://app/wallet/models/webhook_event.py#L6-L21)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)

## Detailed Component Analysis

### Inbound Webhook API
Responsibilities:
- Accept provider callbacks under `/webhooks`.
- Validate provider-specific signatures or API keys.
- Scrub sensitive fields from payloads before persisting.
- Optionally encrypt raw request body using a configured key.
- Enqueue `WebhookEvent` rows with status `queued`.

Key behaviors:
- Flutterwave: verifies `verif-hash` header against SHA-256 over raw body.
- Paystack: verifies `x-paystack-signature` header against SHA-512 over raw body.
- MTN MoMo and Airtel Money: validate `X-API-Key` header.
- Generic endpoint: accepts arbitrary JSON and stores it for custom integrations.
- Health endpoint: reports configured providers.

Security notes:
- Signature verification uses constant-time comparison.
- Sensitive fields like card numbers, CVVs, and long numeric account numbers are redacted before storage.
- Optional encryption of raw body preserves exact byte ordering for later re-verification.

Response handling:
- Returns `202 Accepted` with an event ID after successful enqueue.
- Returns `401 Unauthorized` for invalid signatures or API keys.
- Returns `500 Internal Server Error` on unexpected errors during enqueue.

Configuration:
- Secrets come from application config keys such as `FLUTTERWAVE_SECRET_KEY`, `PAYSTACK_SECRET_KEY`, `MTN_MOMO_API_KEY`, `AIRTEL_MONEY_API_KEY`.
- Optional `WEBHOOK_PAYLOAD_ENCRYPTION_KEY` enables raw-body encryption.

**Section sources**
- [webhooks_api.py:23-302](file://app/wallet/api/webhooks.py#L23-L302)

### Background Webhook Processor
Responsibilities:
- Poll queued and due failed events every minute via Celery beat.
- Re-verify provider signatures using stored raw body (or fallback JSON).
- Apply idempotency by checking existing transactions keyed by `client_request_id`.
- Credit wallets only when safe and validated.
- Implement exponential backoff and move exhausted retries to `dead_letter`.
- Alert owners and emit metrics when dead-lettered.

Retry policy:
- Attempt schedule: immediate, then 2^attempt minutes up to a maximum attempt threshold.
- After exceeding max attempts, status becomes `dead_letter`.

Idempotency:
- The worker checks `TransactionModel.client_request_id` before crediting.
- Duplicate provider references are skipped if already completed.

Failure handling:
- Errors increment retry count, cap last_error length, and schedule next retry.
- Dead-letter alerts include owner notification and Redis/metric counters.

Provider routing:
- Flutterwave: handles charge completion and transfer outcomes.
- Paystack: handles charge success and transfer outcomes.
- MTN MoMo and Airtel Money: handle success states.

**Section sources**
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)

### Outbound Webhook Consumer
Responsibilities:
- Fan externally visible domain events to active subscriptions.
- Build a stable public payload excluding internal metadata.
- Record per-subscription delivery attempts.

Signature generation:
- Computes HMAC-SHA256 over `{timestamp}.{body}` using the subscription secret.
- Includes timestamp in signed material to prevent replay attacks.

Payload contract:
- Public fields include event type, version, event ID, timestamp, correlation ID, and data.
- Internal metadata is excluded from partner payloads.

**Section sources**
- [consumers.py:294-373](file://app/notifications/events/consumers.py#L294-L373)

### Outbound Webhook Dispatcher
Responsibilities:
- Deliver queued `WebhookDelivery` rows to partner endpoints.
- Attach security headers including event ID, delivery ID, event type, timestamp, and HMAC signature.
- Handle timeouts and response codes.
- Update delivery status and subscription failure counters.

Retry policy:
- Backoff ladder: 10s, 30s, 2m, 10m, 1h.
- Max attempts default to 6 unless overridden by subscription.
- After max attempts, delivery moves to `dead_letter`.

Circuit breaker:
- If consecutive failures reach a threshold, the subscription is auto-paused to protect queue health.

Success/failure handling:
- Success clears consecutive failures and updates last success time.
- Failure logs error, increments attempts, schedules retry, and may pause subscription.

Admin replay:
- Supports replaying a specific delivery by resetting status and scheduling immediate retry.

**Section sources**
- [webhooks.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)

### Data Models
- `WebhookEvent`: Stores inbound provider events, scrubbed payload, optional encrypted raw body, signature, status, retry counts, and timestamps.
- `EventSubscription`: Defines partner endpoint, subscribed event types, HMAC secret, timeout, max attempts, and circuit-breaker counters.
- `WebhookDelivery`: Tracks per-attempt outbound delivery, including response code/body, last error, and scheduled retry time.

These models enforce constraints and indexes that support efficient querying and lifecycle management.

**Section sources**
- [webhook_event_model.py:1-36](file://app/wallet/models/webhook_event.py#L1-L36)
- [models.py:246-332](file://app/notifications/events/models.py#L246-L332)

### Webhook Service Layer
Responsibilities:
- Paginate inbound webhook events with filters for status and provider.
- Provide aggregate statistics.
- Retrieve detailed event information including payload, raw body, signature, and lifecycle fields.
- Retry failed events safely.
- Delete single or multiple webhook events.

Usage:
- Admin UIs and scripts can use this service to inspect, retry, and clean up webhook events without touching lower-level repositories directly.

**Section sources**
- [webhook_service.py:1-72](file://app/wallet/services/webhook_service.py#L1-L72)

### Channel Handler Stub
A minimal channel handler exists for generic webhook notifications. It validates recipients trivially and returns a success acknowledgement. This stub is separate from the robust outbound partner webhook flow implemented by the consumer and dispatcher.

**Section sources**
- [webhook.py:1-22](file://app/notifications/channel_handlers/webhook.py#L1-L22)

## Dependency Analysis
```mermaid
classDiagram
class WebhookEvent {
+provider
+event_type
+payload
+raw_body
+signature
+status
+retry_count
+next_retry_at
+last_error
+processed_at
}
class EventSubscription {
+subscriber
+description
+event_types
+endpoint
+secret
+status
+api_version
+max_attempts
+timeout_seconds
+consecutive_failures
+last_success_at
+last_failure_at
+owner_user_id
+matches(event_type) bool
}
class WebhookDelivery {
+subscription_id
+event_id
+event_type
+delivery_id
+endpoint
+payload
+status
+attempts
+max_attempts
+next_attempt_at
+response_code
+response_body
+last_error
+delivered_at
}
class WebhookConsumer {
+name
+interested_in(envelope) bool
+process(envelope) dict
+build_payload(envelope, subscription) dict
+sign(secret, body, timestamp) str
}
class WebhookDispatcher {
+batch_size
+due(limit) WebhookDelivery[]
+deliver(delivery) bool
+run_once(limit) dict
+replay(delivery_id) bool
}
WebhookConsumer --> EventSubscription : "reads"
WebhookConsumer --> WebhookDelivery : "creates"
WebhookDispatcher --> WebhookDelivery : "queries and updates"
WebhookDispatcher --> EventSubscription : "loads"
```

**Diagram sources**
- [webhook_event_model.py:6-21](file://app/wallet/models/webhook_event.py#L6-L21)
- [models.py:246-332](file://app/notifications/events/models.py#L246-L332)
- [consumers.py:294-373](file://app/notifications/events/consumers.py#L294-L373)
- [webhooks.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)

## Performance Considerations
- Inbound API performs lightweight validation and persistence; heavy processing is offloaded to the worker.
- Worker batches events and commits per-event to avoid long-running transactions.
- Exponential backoff reduces load on failing providers and downstream systems.
- Circuit breaker pauses subscriptions after sustained failures to protect queue throughput.
- Payload scrubbing and optional encryption add CPU overhead but reduce PII risk and preserve signature integrity.
- Indexes on status, timestamps, and foreign keys optimize queries for due deliveries and retries.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Invalid signature on inbound provider webhooks:
  - Ensure correct secret configuration and that the raw body used for verification matches what the provider signed.
  - Check that scrubbing does not alter fields required by the provider’s signature algorithm.

- Duplicate credits:
  - Idempotency relies on `client_request_id`; ensure the provider reference is unique and persisted correctly.
  - Confirm transaction lookup finds the initiated record before crediting.

- Stuck retries:
  - Verify `next_retry_at` and `retry_count` fields are updated.
  - Check Celery beat scheduling and worker availability.

- Dead-lettered events:
  - Review `last_error` and provider status.
  - Use admin retry only after fixing root cause; safety checks should prevent reprocessing completed transactions.

- Outbound delivery failures:
  - Inspect `response_code` and truncated `response_body` in `WebhookDelivery`.
  - Confirm subscription endpoint is reachable and responds within timeout.
  - Monitor circuit breaker state; paused subscriptions require manual resume.

- Monitoring and logging:
  - Log entries capture enqueue, signature verification, wallet credit, retry scheduling, and dead-letter transitions.
  - Dead-letter alerts increment Redis counters and emit metrics for dashboards.

**Section sources**
- [webhooks_api.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_processor.py:41-621](file://app/tasks/webhook_processor.py#L41-L621)
- [webhooks.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)

## Conclusion
The webhook integration handler provides secure, reliable, and observable communication between external systems and the platform. Inbound provider callbacks are validated, sanitized, and processed idempotently in the background. Outbound partner webhooks are delivered with strong security headers, retry policies, circuit breaking, and dead-letter handling. Administrators can monitor, retry, and replay deliveries through dedicated services and endpoints. Following the configuration and troubleshooting guidance ensures robust integrations and minimizes operational risk.

[No sources needed since this section summarizes without analyzing specific files]