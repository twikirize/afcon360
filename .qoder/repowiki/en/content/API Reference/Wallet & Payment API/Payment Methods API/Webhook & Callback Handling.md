# Webhook & Callback Handling

<cite>
**Referenced Files in This Document**
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
- [webhook_event.py](file://app/wallet/models/webhook_event.py)
- [webhook_repository.py](file://app/wallet/repositories/webhook_repository.py)
- [webhook_service.py](file://app/wallet/services/webhook_service.py)
- [webhooks_dispatcher.py](file://app/notifications/events/webhooks.py)
- [consumers.py](file://app/notifications/events/consumers.py)
- [routes.py](file://app/notifications/events/routes.py)
- [test_process_webhook_dead_letter.py](file://tests/test_process_webhook_dead_letter.py)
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
This document provides comprehensive API documentation for webhook and callback processing endpoints that receive payment notifications from external providers. It covers HTTP methods, URL patterns, request/response schemas, signature verification, event payload validation, idempotency handling, event routing, error handling, retry mechanisms, dead letter queues, and practical client implementation examples for reliable payment notification handling.

## Project Structure
The webhook system is split into two directions:
- Inbound webhooks: Receive provider callbacks, verify signatures, enqueue events, and process them asynchronously to credit wallets or update payouts.
- Outbound partner webhooks: Deliver platform events to registered external subscribers with strong reliability guarantees (signature, timestamp, delivery id, retry budget, DLQ, replay).

```mermaid
graph TB
subgraph "Inbound Webhooks"
FW["Flutterwave /webhooks/flutterwave"]
PS["Paystack /webhooks/paystack"]
MTN["MTN MoMo /webhooks/mtn-momo"]
AM["Airtel Money /webhooks/airtel-money"]
GEN["Generic /webhooks/generic"]
WE["WebhookEvent table"]
WP["Celery Worker<br/>process_webhook_events"]
WS["WalletService.deposit"]
end
subgraph "Outbound Partner Webhooks"
WC["WebhookConsumer"]
WD["WebhookDispatcher"]
ES["EventSubscription"]
WDLY["WebhookDelivery"]
PARTNER["Partner Endpoint"]
end
FW --> WE
PS --> WE
MTN --> WE
AM --> WE
GEN --> WE
WE --> WP
WP --> WS
WP --> WE
WC --> WD
WD --> ES
WD --> WDLY
WD --> PARTNER
```

**Diagram sources**
- [webhooks.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_event.py:6-22](file://app/wallet/models/webhook_event.py#L6-L22)
- [webhooks_dispatcher.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)

**Section sources**
- [webhooks.py:1-302](file://app/wallet/api/webhooks.py#L1-L302)
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)
- [webhook_event.py:1-36](file://app/wallet/models/webhook_event.py#L1-L36)
- [webhooks_dispatcher.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)

## Core Components
- Inbound webhook routes: Accept provider callbacks, verify signatures, scrub sensitive fields, encrypt raw bodies when configured, persist a WebhookEvent row, and return 202 Accepted.
- Background worker: Polls due WebhookEvent rows, re-verifies signatures, dispatches to provider-specific handlers, credits wallets idempotently, and manages retries/dead letters.
- Outbound dispatcher: Delivers platform events to partners with HMAC signatures, timestamps, delivery ids, exponential backoff, circuit breaker, and dead-letter support.

Key responsibilities:
- Signature verification per provider.
- Payload scrubbing and optional encryption.
- Idempotent wallet crediting via transaction lookup by client_request_id.
- Retry scheduling with exponential backoff and dead lettering.
- Owner alerting on dead letter.
- Outbound partner delivery with signature, timestamp, and retry budget.

**Section sources**
- [webhooks.py:23-70](file://app/wallet/api/webhooks.py#L23-L70)
- [webhooks.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)
- [webhooks_dispatcher.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)

## Architecture Overview
The inbound flow verifies provider signatures, enqueues events, and processes them off the critical path. The outbound flow fans platform events to subscribed partner endpoints with robust reliability.

```mermaid
sequenceDiagram
participant Provider as "Payment Provider"
participant API as "Flask Webhook Routes"
participant DB as "WebhookEvent"
participant Worker as "Celery Worker"
participant Wallet as "WalletService"
Provider->>API : POST /webhooks/{provider}
API->>API : Verify signature
API->>DB : Insert WebhookEvent (queued)
API-->>Provider : 202 Accepted {id}
Note over Worker : Beat polls every 60s
Worker->>DB : SELECT due events
Worker->>Worker : Re-verify signature
Worker->>Wallet : deposit(..., client_request_id=ref)
Wallet-->>Worker : Transaction result
Worker->>DB : Update status (processed/failed/dead_letter)
```

**Diagram sources**
- [webhooks.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)

## Detailed Component Analysis

### Inbound Webhook Endpoints
All inbound endpoints live under the `/webhooks` blueprint. Each endpoint:
- Verifies provider-specific signature or API key.
- Scrubs sensitive fields from the payload.
- Optionally encrypts the raw body using a configured key.
- Persists a WebhookEvent row with status `queued`.
- Returns 202 Accepted with an event id.

Endpoints:
- POST /webhooks/flutterwave
  - Header: verif-hash
  - Body: JSON event payload
  - Response: {status: "accepted", id: <event_id>}
- POST /webhooks/paystack
  - Header: x-paystack-signature
  - Body: JSON event payload
  - Response: {status: "accepted", id: <event_id>}
- POST /webhooks/mtn-momo
  - Header: X-API-Key
  - Body: JSON event payload
  - Response: {status: "accepted", id: <event_id>}
- POST /webhooks/airtel-money
  - Header: X-API-Key
  - Body: JSON event payload
  - Response: {status: "accepted", id: <event_id>}
- POST /webhooks/generic
  - Header: X-API-Key
  - Body: JSON event payload
  - Response: {status: "accepted", id: <event_id>}
- GET /webhooks/health
  - Response: {status: "healthy", providers: {...}}

Signature verification:
- Flutterwave: HMAC-SHA256 over raw body using FLUTTERWAVE_SECRET_KEY; header verif-hash.
- Paystack: HMAC-SHA512 over raw body using PAYSTACK_SECRET_KEY; header x-paystack-signature.
- MTN/Airtel: API key comparison via X-API-Key.

Payload scrubbing:
- Sensitive keys like card, cvv, pan are redacted.
- Long numeric account numbers are redacted.

Raw body encryption:
- If WEBHOOK_PAYLOAD_ENCRYPTION_KEY is set, raw_body is stored as ENCRYPTED:<token>.
- Worker decrypts at processing time if present.

Idempotency:
- Enqueue is not idempotent; idempotency is enforced during wallet crediting by looking up existing transactions by client_request_id.

Error handling:
- Invalid signature returns 401.
- Enqueue errors return 500 with message.

**Section sources**
- [webhooks.py:23-70](file://app/wallet/api/webhooks.py#L23-L70)
- [webhooks.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhooks.py:284-298](file://app/wallet/api/webhooks.py#L284-L298)

### Webhook Event Model and Repository
Data model:
- provider: string
- event_type: string
- payload: JSON
- raw_body: TEXT (optional, may be encrypted)
- signature: string
- status: string (queued, processing, processed, failed, dead_letter)
- retry_count: integer
- next_retry_at: datetime
- last_error: text
- processed_at: datetime

Repository operations:
- get_by_id
- get_paginated with filters (status, provider, search)
- get_stats (totals, success rate, provider breakdown)
- retry_webhook (failed → queued)
- delete_webhook
- bulk_delete

Service layer:
- get_paginated_webhooks
- get_stats
- get_webhook_detail
- retry_webhook
- delete_webhook
- bulk_delete_webhooks

**Section sources**
- [webhook_event.py:1-36](file://app/wallet/models/webhook_event.py#L1-L36)
- [webhook_repository.py:12-119](file://app/wallet/repositories/webhook_repository.py#L12-L119)
- [webhook_service.py:9-72](file://app/wallet/services/webhook_service.py#L9-L72)

### Background Webhook Processor
Responsibilities:
- Poll due WebhookEvent rows (queued or failed with next_retry_at <= now).
- Mark processing, route to provider handler, commit per event.
- On failure, increment retry_count, compute next_retry_at with exponential backoff, or move to dead_letter after MAX_ATTEMPTS.
- Alert owner on dead_letter via SMS/email and increment Redis counter.

Provider handlers:
- Flutterwave: charge.completed credits wallet; transfer.completed/disburse updates payout status.
- Paystack: charge.success credits wallet; transfer.success/failure updates payout status.
- MTN MoMo: SUCCESSFUL/success credits wallet.
- Airtel Money: TS/SUCCESS/success credits wallet.

Idempotent wallet crediting:
- Lookup TransactionModel by client_request_id.
- If COMPLETED, skip duplicate.
- Resolve user_id from existing transaction.
- Call WalletService.deposit with client_request_id as idempotency key.

Retry schedule:
- Attempt 1 immediate, then 2^attempt minutes.
- After MAX_ATTEMPTS, status becomes dead_letter.

Dead letter alerting:
- Notify owner (SMS + email) and increment Redis counter.
- Best-effort; failures do not prevent state persistence.

Payout handling:
- Complete or fail native withdrawals via NativeWithdrawalService when applicable.
- Legacy withdrawal paths preserved.

```mermaid
flowchart TD
Start([Start Batch]) --> Fetch["Fetch due WebhookEvents"]
Fetch --> HasEvents{"Any events?"}
HasEvents --> |No| End([Return])
HasEvents --> |Yes| Loop["For each event"]
Loop --> MarkProc["Mark processing"]
MarkProc --> Route["Route to provider handler"]
Route --> HandlerOK{"Handler OK?"}
HandlerOK --> |Yes| CommitOK["Commit processed"]
HandlerOK --> |No| FailStep["Increment retry_count<br/>Compute next_retry_at"]
FailStep --> MaxAttempts{"retry_count >= MAX_ATTEMPTS?"}
MaxAttempts --> |Yes| DeadLetter["Set dead_letter<br/>Alert owner"]
MaxAttempts --> |No| Failed["Set failed"]
CommitOK --> Next["Next event"]
DeadLetter --> Next
Failed --> Next
Next --> More{"More events?"}
More --> |Yes| Loop
More --> |No| Continuation{"Batch full?"}
Continuation --> |Yes| Schedule["Schedule continuation"]
Continuation --> |No| End
Schedule --> End
```

**Diagram sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)

**Section sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)

### Outbound Partner Webhook Dispatcher
Responsibilities:
- Fan platform events to active subscriptions.
- Send headers: X-AFCON360-Event-Id, X-AFCON360-Delivery-Id, X-AFCON360-Event-Type, X-AFCON360-Timestamp, X-AFCON360-Signature (sha256).
- Exponential backoff schedule: 10s, 30s, 2m, 10m, 1h.
- Circuit breaker auto-pauses subscription after sustained failures.
- Dead letter after max attempts; supports replay.

```mermaid
sequenceDiagram
participant Consumer as "WebhookConsumer"
participant Dispatcher as "WebhookDispatcher"
participant Sub as "EventSubscription"
participant Delivery as "WebhookDelivery"
participant Partner as "Partner Endpoint"
Consumer->>Sub : Find active subscriptions
Consumer->>Delivery : Create delivery row
Dispatcher->>Delivery : due(limit)
Dispatcher->>Sub : Load subscription
Dispatcher->>Partner : POST with signed headers
Partner-->>Dispatcher : 2xx or error
alt Success
Dispatcher->>Delivery : delivered
Dispatcher->>Sub : Reset consecutive_failures
else Failure
Dispatcher->>Delivery : retrying with next_attempt_at
Dispatcher->>Sub : Increment consecutive_failures
alt Exceeded threshold
Dispatcher->>Sub : Pause subscription
end
end
```

**Diagram sources**
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)
- [webhooks_dispatcher.py:48-201](file://app/notifications/events/webhooks.py#L48-L201)

**Section sources**
- [webhooks_dispatcher.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)

## Dependency Analysis
- Inbound routes depend on configuration for secrets and encryption keys.
- Worker depends on database session, Celery app context, and wallet services.
- Outbound dispatcher depends on requests library and subscription/delivery models.
- Tests validate dead letter alerting behavior.

```mermaid
graph LR
API["webhooks.py"] --> Repo["webhook_repository.py"]
API --> Model["webhook_event.py"]
Worker["webhook_processor.py"] --> Model
Worker --> Service["wallet services"]
Dispatcher["webhooks_dispatcher.py"] --> Consumers["consumers.py"]
Dispatcher --> Models["subscription/delivery models"]
Tests["test_process_webhook_dead_letter.py"] --> Worker
```

**Diagram sources**
- [webhooks.py:1-302](file://app/wallet/api/webhooks.py#L1-L302)
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)
- [webhooks_dispatcher.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)
- [test_process_webhook_dead_letter.py:1-116](file://tests/test_process_webhook_dead_letter.py#L1-L116)

**Section sources**
- [webhooks.py:1-302](file://app/wallet/api/webhooks.py#L1-L302)
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)
- [webhooks_dispatcher.py:1-202](file://app/notifications/events/webhooks.py#L1-L202)
- [consumers.py:294-320](file://app/notifications/events/consumers.py#L294-L320)
- [test_process_webhook_dead_letter.py:1-116](file://tests/test_process_webhook_dead_letter.py#L1-L116)

## Performance Considerations
- Inbound routes perform minimal work: signature verification, scrubbing, optional encryption, and insert. Heavy processing is offloaded to the worker.
- Worker uses batched queries with skip_locked to avoid contention and schedules continuations to yield between batches.
- Exponential backoff reduces load on failing dependencies.
- Dead letter alerting is best-effort to avoid blocking processing.
- Outbound dispatcher uses fixed backoff ladder and circuit breaker to protect queue health.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid signature: Ensure correct secret/key and exact raw body used for HMAC computation. For Flutterwave and Paystack, re-verification occurs in the worker using stored raw_body.
- Duplicate credits: Idempotency relies on client_request_id matching an existing transaction. If missing, no credit occurs and logs indicate manual review required.
- Stuck events: Check WebhookEvent status and retry_count. Use repository/service retry operations to requeue failed events.
- Dead letter alerts: Owner receives SMS/email; check Redis counter and dashboards. Investigate root cause and replay if appropriate.
- Outbound delivery failures: Inspect WebhookDelivery status, response_code, and last_error. Adjust timeout and retry budget; consider pausing/resuming subscriptions.

Operational checks:
- Health endpoint confirms provider configuration presence.
- Stats endpoint provides totals, success rates, and provider breakdowns.

**Section sources**
- [webhooks.py:284-298](file://app/wallet/api/webhooks.py#L284-L298)
- [webhook_repository.py:56-92](file://app/wallet/repositories/webhook_repository.py#L56-L92)
- [webhook_service.py:49-72](file://app/wallet/services/webhook_service.py#L49-L72)
- [webhook_processor.py:112-144](file://app/tasks/webhook_processor.py#L112-L144)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)
- [webhooks_dispatcher.py:133-163](file://app/notifications/events/webhooks.py#L133-L163)

## Conclusion
The webhook system separates fast-path acceptance from heavy processing, ensuring reliable payment notifications through signature verification, payload scrubbing, idempotent wallet crediting, robust retries, and dead letter handling. Outbound partner webhooks provide strong reliability with signatures, timestamps, delivery ids, backoff, circuit breaker, and replay capabilities.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Implementation Examples

#### Webhook Registration
- Configure provider secrets and API keys in application configuration.
- Set WEBHOOK_PAYLOAD_ENCRYPTION_KEY to enable raw body encryption.
- Register partner subscriptions with active status and desired event types.

#### Signature Verification
- Flutterwave: Compute HMAC-SHA256 over raw body using FLUTTERWAVE_SECRET_KEY and compare with verif-hash.
- Paystack: Compute HMAC-SHA512 over raw body using PAYSTACK_SECRET_KEY and compare with x-paystack-signature.
- MTN/Airtel: Compare X-API-Key against configured values.

#### Event Processing
- Validate event_type and status fields per provider.
- Resolve provider_reference and amount; ensure they exist before crediting.
- Use client_request_id as idempotency key when calling deposit.

#### Monitoring Setup
- Track WebhookEvent stats (total, queued, processed, failed, success_rate).
- Monitor dead_letter_count in Redis and metrics client.
- Review WebhookDelivery history for outbound failures and adjust timeouts/retries.

**Section sources**
- [webhooks.py:42-70](file://app/wallet/api/webhooks.py#L42-L70)
- [webhooks.py:72-281](file://app/wallet/api/webhooks.py#L72-L281)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhook_repository.py:56-92](file://app/wallet/repositories/webhook_repository.py#L56-L92)
- [webhooks_dispatcher.py:86-121](file://app/notifications/events/webhooks.py#L86-L121)