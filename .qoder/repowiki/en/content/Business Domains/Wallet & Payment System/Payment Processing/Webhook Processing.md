# Webhook Processing

<cite>
**Referenced Files in This Document**
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [regulator_service.py](file://app/wallet/services/regulator_service.py)
- [regulator_api.py](file://app/wallet/routes/regulator_api.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [webhooks.py (outbound dispatcher)](file://app/notiﬁcations/events/webhooks.py)
- [models.py (outbound models)](file://app/notiﬁcations/events/models.py)
- [webhook_repository.py](file://app/wallet/repositories/webhook_repository.py)
- [webhook_service.py](file://app/wallet/services/webhook_service.py)
- [edit_provider.html](file://templates/owner/wallet_config/edit_provider.html)
- [WALLET_SECURITY_ARCHITECTURE.md](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md)
- [ALL_QA.md](file://Readme's/ALL_QA.md)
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
This document explains how the platform processes asynchronous payment confirmations from external providers via webhooks. It covers endpoint security (signature verification, IP whitelisting considerations), event routing and dispatching by provider and event type, idempotency to prevent duplicate processing, error handling with retries and dead letter queues, monitoring/logging, payload transformation and schema validation, and backward compatibility strategies.

## Project Structure
The webhook system spans inbound provider notifications, a queue-backed worker that credits wallets safely, and an outbound partner webhook dispatcher for platform events.

```mermaid
graph TB
subgraph "Inbound"
A["Provider Webhook Endpoints<br/>Signature Verification"] --> B["WebhookEvent Queue<br/>(Celery task)"]
end
subgraph "Processing"
B --> C["WebhookProcessor<br/>Provider Routing"]
C --> D["WalletService.deposit()<br/>Idempotent Credit"]
C --> E["Payout Handlers<br/>Complete/Fail"]
end
subgraph "Outbound"
F["WebhookDispatcher<br/>Partner Delivery"] --> G["Partner Endpoint"]
end
H["Regulator Service<br/>Config & Signature"] --> A
I["Mobile Money Provider<br/>Verify Webhook"] --> A
```

**Diagram sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [payment_gateway.py:873-876](file://app/wallet/services/payment_gateway.py#L873-L876)
- [regulator_service.py:303-414](file://app/wallet/services/regulator_service.py#L303-L414)
- [mobile_money.py:541-555](file://app/wallet/payments/mobile_money.py#L541-L555)
- [webhooks.py (outbound dispatcher):48-201](file://app/notiﬁcations/events/webhooks.py#L48-L201)

**Section sources**
- [webhook_processor.py:1-621](file://app/tasks/webhook_processor.py#L1-L621)
- [payment_gateway.py:89-124](file://app/wallet/services/payment_gateway.py#L89-L124)
- [regulator_service.py:303-414](file://app/wallet/services/regulator_service.py#L303-L414)
- [mobile_money.py:541-570](file://app/wallet/payments/mobile_money.py#L541-L570)
- [webhooks.py (outbound dispatcher):1-202](file://app/notiﬁcations/events/webhooks.py#L1-L202)

## Core Components
- Inbound webhook endpoints verify signatures and enqueue events for async processing.
- Celery worker polls queued events, routes by provider, re-verifies signatures, and performs idempotent wallet operations.
- Outbound dispatcher delivers platform events to partners with HMAC signing, retry/backoff, circuit breaker, and dead-letter handling.
- Repository and service layers provide pagination, stats, manual retry, and admin visibility.

Key responsibilities:
- Security: signature verification, fail-closed behavior, optional IP allowlisting at gateway level.
- Reliability: exponential backoff, dead letter, audit logging, owner alerts.
- Idempotency: provider reference checks and DB-level unique constraints on client_request_id.
- Observability: metrics, Redis counters, detailed logs, admin dashboards.

**Section sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhook_repository.py:43-118](file://app/wallet/repositories/webhook_repository.py#L43-L118)
- [webhook_service.py:1-43](file://app/wallet/services/webhook_service.py#L1-L43)
- [webhooks.py (outbound dispatcher):48-201](file://app/notiﬁcations/events/webhooks.py#L48-L201)

## Architecture Overview
End-to-end flow from provider to wallet credit and partner notification.

```mermaid
sequenceDiagram
participant P as "Payment Provider"
participant EP as "Webhook Endpoint"
participant Q as "Queue (WebhookEvent)"
participant W as "WebhookProcessor"
participant WS as "WalletService"
participant TX as "TransactionModel"
participant OD as "Outbound Dispatcher"
P->>EP : "POST /webhooks/{provider} + headers"
EP->>EP : "Verify signature (HMAC)"
EP->>Q : "Enqueue WebhookEvent"
Note over EP,Q : "Fail closed if secret missing"
W->>Q : "Poll eligible events"
W->>W : "Route by provider/event_type"
W->>W : "Re-verify signature"
W->>TX : "Lookup by client_request_id"
alt Duplicate or unknown ref
W-->>Q : "Skip or log"
else Valid and new
W->>WS : "deposit(user, amount, currency, client_request_id)"
WS-->>W : "Result (transaction_id)"
W-->>Q : "Mark processed"
end
OD->>OD : "Pick due deliveries"
OD->>P : "POST partner endpoint with HMAC headers"
OD-->>OD : "Retry/backoff or dead_letter"
```

**Diagram sources**
- [payment_gateway.py:873-876](file://app/wallet/services/payment_gateway.py#L873-L876)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [webhooks.py (outbound dispatcher):48-201](file://app/notiﬁcations/events/webhooks.py#L48-L201)

## Detailed Component Analysis

### Inbound Webhook Security
- Signature verification is enforced before any money logic. For Flutterwave and Paystack, HMAC-SHA256/HMAC-SHA512 are computed against the raw body using configured secrets; constant-time comparison is used. If secrets are missing, endpoints fail closed.
- Raw bodies and signatures are retained for forensics; card data is scrubbed before storage.
- IP whitelisting can be applied at the reverse proxy/gateway layer; the application enforces cryptographic verification as the primary control.

```mermaid
flowchart TD
Start(["Receive Webhook"]) --> CheckSecret{"Secret configured?"}
CheckSecret --> |No| Reject["Return 401 Invalid configuration"]
CheckSecret --> |Yes| VerifySig["Compute HMAC over raw body"]
VerifySig --> SigOK{"Signature valid?"}
SigOK --> |No| Reject
SigOK --> |Yes| Enqueue["Persist WebhookEvent + raw_body/signature"]
Enqueue --> Accept["Return 202 Accepted"]
```

**Diagram sources**
- [WALLET_SECURITY_ARCHITECTURE.md:123-131](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md#L123-L131)
- [mobile_money.py:541-555](file://app/wallet/payments/mobile_money.py#L541-L555)
- [regulator_api.py:64-81](file://app/wallet/routes/regulator_api.py#L64-L81)

**Section sources**
- [WALLET_SECURITY_ARCHITECTURE.md:123-131](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md#L123-L131)
- [mobile_money.py:541-570](file://app/wallet/payments/mobile_money.py#L541-L570)
- [regulator_api.py:64-81](file://app/wallet/routes/regulator_api.py#L64-L81)

### Event Routing and Dispatching
- The worker selects handlers by provider and event type:
  - Flutterwave: charge.completed, transfer.completed/disburse
  - Paystack: charge.success, transfer.success/failed
  - MTN MoMo: status-based success
  - Airtel Money: status-based success
- Each handler re-verifies the stored signature before acting, then maps fields to a common credit/payout path.

```mermaid
flowchart TD
Evt["WebhookEvent"] --> Route{"Provider?"}
Route --> |flutterwave| FW["Handle Flutterwave"]
Route --> |paystack| PS["Handle Paystack"]
Route --> |mtn_momo| MM["Handle MTN MoMo"]
Route --> |airtel_money| AM["Handle Airtel Money"]
Route --> |other| LogUnknown["Log unknown provider"]
FW --> FWType{"Event Type"}
FWType --> |charge.completed| CreditFW["Credit Wallet"]
FWType --> |transfer.*| PayoutFW["Complete/Fail Payout"]
PS --> PSType{"Event Type"}
PSType --> |charge.success| CreditPS["Credit Wallet"]
PSType --> |transfer.*| PayoutPS["Complete/Fail Payout"]
MM --> MMStatus{"Status"}
MMStatus --> |success| CreditMM["Credit Wallet"]
AM --> AMStatus{"Status"}
AMStatus --> |success| CreditAM["Credit Wallet"]
```

**Diagram sources**
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)

**Section sources**
- [webhook_processor.py:186-205](file://app/tasks/webhook_processor.py#L186-L205)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)

### Idempotency Handling
- Two-layer protection:
  - Worker checks TransactionModel by client_request_id; if already COMPLETED, skip.
  - WalletService.deposit uses client_request_id as idempotency key; DB-level unique constraint prevents double-credits.
- Unknown or missing references are logged and skipped without raising, preventing loops.

```mermaid
flowchart TD
Start(["_credit_wallet_safe"]) --> Validate["Validate provider_reference and amount"]
Validate --> Lookup{"Find Transaction by client_request_id"}
Lookup --> |Found & COMPLETED| Skip["Log duplicate and return"]
Lookup --> |Found & not COMPLETED| UseUser["Use existing user_id"]
Lookup --> |Not Found| LogErr["Log error and return (manual review)"]
UseUser --> Deposit["WalletService.deposit(client_request_id)"]
Deposit --> Done(["Success"])
Skip --> Done
LogErr --> Done
```

**Diagram sources**
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)

**Section sources**
- [webhook_processor.py:396-482](file://app/tasks/webhook_processor.py#L396-L482)
- [ALL_QA.md:241-244](file://Readme's/ALL_QA.md#L241-L244)

### Error Handling, Retries, and Dead Letter Queues
- Retry schedule: exponential backoff in minutes (2^attempt). After MAX_ATTEMPTS, events move to dead_letter.
- On failure, last_error is capped and persisted; next_retry_at is scheduled.
- Dead letter triggers owner alert (SMS/email) and increments Redis counter/metrics.
- Outbound partner delivery has its own backoff ladder, max attempts, and circuit breaker auto-pause after consecutive failures.

```mermaid
stateDiagram-v2
[*] --> queued
queued --> processing : "worker picks up"
processing --> processed : "success"
processing --> failed : "exception"
failed --> processing : "retry (backoff)"
failed --> dead_letter : "attempts >= MAX_ATTEMPTS"
processing --> dead_letter : "attempts >= MAX_ATTEMPTS"
```

**Diagram sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhooks.py (outbound dispatcher):133-163](file://app/notiﬁcations/events/webhooks.py#L133-L163)

**Section sources**
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)
- [webhooks.py (outbound dispatcher):133-163](file://app/notiﬁcations/events/webhooks.py#L133-L163)

### Payload Transformation and Schema Validation
- Providers send different field names; handlers normalize to common fields (reference, amount, currency).
- Amounts may require unit conversion (e.g., kobo to base currency).
- Signature re-verification uses stored raw_body when available; supports encrypted raw_body with fallback to JSON serialization for older events.
- Admin UI exposes webhook URL guidance for providers.

```mermaid
flowchart TD
Raw["Provider Payload"] --> Normalize["Normalize fields<br/>(ref, amount, currency)"]
Normalize --> Convert["Convert units if needed"]
Convert --> ReVerify["Re-verify signature<br/>(raw_body or JSON)"]
ReVerify --> Action{"Action?"}
Action --> |Charge| Credit["Credit Wallet"]
Action --> |Transfer| Payout["Complete/Fail Payout"]
```

**Diagram sources**
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)
- [edit_provider.html:142-165](file://templates/owner/wallet_config/edit_provider.html#L142-L165)

**Section sources**
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)
- [edit_provider.html:142-165](file://templates/owner/wallet_config/edit_provider.html#L142-L165)

### Backward Compatibility Considerations
- Legacy payout paths preserved alongside native withdrawal service integration based on transaction metadata version.
- Signature re-verification falls back to JSON serialization when raw_body is missing or decryption fails.
- Unknown providers are logged and marked processed to avoid infinite loops.

**Section sources**
- [webhook_processor.py:573-620](file://app/tasks/webhook_processor.py#L573-L620)
- [webhook_processor.py:211-389](file://app/tasks/webhook_processor.py#L211-L389)

### Monitoring, Logging, and Debugging Tools
- Batch timing metrics logged per run (total, app_init, query, process).
- Per-event errors captured with truncation; critical alerts on dead letter.
- Redis counter and optional metrics client increment on dead letter.
- Repository provides paginated views, stats, and manual retry/delete utilities.
- Outbound dispatcher tracks response codes/bodies and subscription health with circuit breaker.

**Section sources**
- [webhook_processor.py:145-179](file://app/tasks/webhook_processor.py#L145-L179)
- [webhook_processor.py:485-570](file://app/tasks/webhook_processor.py#L485-L570)
- [webhook_repository.py:43-118](file://app/wallet/repositories/webhook_repository.py#L43-L118)
- [webhook_service.py:1-43](file://app/wallet/services/webhook_service.py#L1-L43)
- [webhooks.py (outbound dispatcher):100-185](file://app/notiﬁcations/events/webhooks.py#L100-L185)

## Dependency Analysis
High-level dependencies between components involved in webhook processing.

```mermaid
graph LR
EP["Webhook Endpoint"] --> PG["PaymentGateway Orchestrator"]
PG --> GW["Provider Gateways"]
EP --> WE["WebhookEvent (DB)"]
WE --> WP["WebhookProcessor (Celery)"]
WP --> WS["WalletService"]
WS --> TX["TransactionModel"]
WP --> PW["Payout Handlers"]
OD["Outbound Dispatcher"] --> ES["EventSubscription"]
OD --> WD["WebhookDelivery"]
```

**Diagram sources**
- [payment_gateway.py:873-876](file://app/wallet/services/payment_gateway.py#L873-L876)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhooks.py (outbound dispatcher):48-201](file://app/notiﬁcations/events/webhooks.py#L48-L201)
- [models.py (outbound models):281-315](file://app/notiﬁcations/events/models.py#L281-L315)

**Section sources**
- [payment_gateway.py:873-876](file://app/wallet/services/payment_gateway.py#L873-L876)
- [webhook_processor.py:41-179](file://app/tasks/webhook_processor.py#L41-L179)
- [webhooks.py (outbound dispatcher):48-201](file://app/notiﬁcations/events/webhooks.py#L48-L201)
- [models.py (outbound models):281-315](file://app/notiﬁcations/events/models.py#L281-L315)

## Performance Considerations
- Batched polling with small pages and continuation queuing reduces long-running tasks and allows workers to serve other work.
- Database locking with skip_locked avoids concurrent processing of the same event.
- Exponential backoff limits load during transient failures.
- Outbound dispatcher uses bounded backoff ladder and circuit breaker to protect overall throughput.
- Audit and logging truncate large payloads/errors to bound storage and IO overhead.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing signature or secret: endpoints fail closed; ensure provider secrets are configured.
- Duplicate credits: verify TransactionModel.client_request_id uniqueness and idempotency checks.
- Stuck events: check retry_count, next_retry_at, and last_error; use repository retry utility.
- Dead letters: inspect dead_letter_count metric and owner alerts; perform manual review and safe retry.
- Outbound delivery failures: examine response_code/body, subscription consecutive_failures, and auto-paused state.

Operational recommendations:
- Ensure DB unique index on transactions.client_request_id exists and is monitored.
- Add automated tests for webhook idempotency and PIN lockout flows.
- Redact PII and enforce payload size limits before persisting raw payloads.

**Section sources**
- [ALL_QA.md:430-497](file://Readme's/ALL_QA.md#L430-L497)
- [webhook_processor.py:101-144](file://app/tasks/webhook_processor.py#L101-L144)
- [webhook_repository.py:94-118](file://app/wallet/repositories/webhook_repository.py#L94-L118)
- [webhooks.py (outbound dispatcher):133-163](file://app/notiﬁcations/events/webhooks.py#L133-L163)

## Conclusion
The webhook subsystem combines strong cryptographic verification, robust idempotency, and resilient retry/dead-letter mechanisms to safely process asynchronous payment confirmations. Provider-specific normalization ensures reliable crediting and payout updates, while comprehensive observability and admin tooling support operational reliability. Adhering to the outlined best practices will maintain correctness under retries, duplicates, and partial failures.