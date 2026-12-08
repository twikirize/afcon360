# Payment Processing API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [routes.py](file://app/transport/api/routes.py)
- [payment_service.py](file://app/events/payment_service.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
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
This document provides comprehensive API documentation for payment processing endpoints across the platform. It covers:
- Payment method discovery and policy evaluation
- Transaction initiation (deposits, withdrawals, marketplace settlement)
- Payment status tracking via webhooks and provider verification
- Amount validation, currency handling, tax and fee structures
- Security requirements, PCI considerations, and error handling

The wallet module is the single owner of payment definitions and financial operations. Domain modules (accommodation, events, transport) consume wallet services and store thin references to canonical transactions.

## Project Structure
Payment-related code is primarily organized under:
- Wallet API endpoints for user-facing financial operations
- Webhook endpoints for provider callbacks
- Payment method configuration models
- Provider gateway abstraction and integrations
- Domain-specific payment flows (events, accommodation, transport)

```mermaid
graph TB
subgraph "Wallet Module"
WA["wallet_api.py"]
WH["webhooks.py"]
PM["payment_method.py"]
PG["payment_gateway.py"]
end
subgraph "Domain Modules"
EV["events/payment_service.py"]
ACC["accommodation/state_machine/payment_states.py"]
TR["transport/api/routes.py"]
end
WA --> PM
WA --> PG
WH --> PG
EV --> PM
EV --> WA
ACC --> WA
TR --> PM
```

**Diagram sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_service.py](file://app/events/payment_service.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [routes.py](file://app/transport/api/routes.py)

**Section sources**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Core Components
- PaymentMethodConfig: Global registry of supported payment methods, currencies, limits, fees, and timing rules.
- WalletService: Core financial engine for deposits, withdrawals, transfers, balance queries, and analytics.
- Webhook handlers: Provider callback ingestion with signature verification, PII scrubbing, and background processing.
- Domain payment services: Events and accommodation orchestrate payments through WalletService and persist thin references.

Key responsibilities:
- Discovery: Return available methods filtered by currency, property/event preferences, and timing.
- Initiation: Validate amounts, enforce idempotency, call providers or internal wallet logic, create canonical transactions.
- Status tracking: Verify provider status, process webhooks, update domain records via wallet_txn_id.

**Section sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Architecture Overview
The system follows a clear separation between wallet-owned financial operations and domain-specific booking flows.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant API as "Wallet API (/api/wallet)"
participant WS as "WalletService"
participant GW as "PaymentGateway"
participant Prov as "Provider (Flutterwave/Paystack/MoMo)"
participant DB as "Transactions + Ledger"
Client->>API : POST /deposit (amount, currency, method, idempotency key)
API->>WS : deposit(user_id, amount, currency, metadata, method, provider)
WS->>GW : initiate(provider, payload)
GW->>Prov : request payment
Prov-->>GW : response (status, reference)
GW-->>WS : PaymentResponse
WS->>DB : create TransactionModel + ledger entries
WS-->>API : result (transaction_id, new_balance)
API-->>Client : success or error with codes
```

**Diagram sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Detailed Component Analysis

### Payment Method Discovery and Policy Engine
- Discovery returns enabled and active methods filtered by currency and per-event or per-property preferences.
- The policy engine evaluates allowed timings (pay_now, pay_on_arrival, deposit), KYC state, wallet activation, PIN presence, and balance sufficiency.
- For events, EventPaymentPreference intersects global availability with event-level accepted methods.

```mermaid
flowchart TD
Start(["Start"]) --> LoadMethods["Load PaymentMethodConfig<br/>filter by currency"]
LoadMethods --> ApplyPolicy{"Apply policy:<br/>property/event preferences,<br/>timing, KYC, PIN, balance"}
ApplyPolicy --> |Eligible| BuildList["Build method list with status,<br/>label, category, onboarding_url"]
ApplyPolicy --> |Not eligible| MarkUnavailable["Mark unavailable with reason"]
BuildList --> Sort["Sort default first, then label"]
MarkUnavailable --> Sort
Sort --> End(["Return methods"])
```

**Diagram sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_service.py](file://app/events/payment_service.py)
- [wallet_api.py](file://app/wallet/api/wallet_api.py)

Practical notes:
- Use GET endpoints exposed by domain modules to discover methods for a specific context (e.g., events).
- Respect min_amount, max_amount, transaction_fee, and allowed_timings from PaymentMethodConfig.
- Card payments are placeholders; mobile money and wallet paths are implemented.

**Section sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_service.py](file://app/events/payment_service.py)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

### Transaction Initiation: Deposit
- Endpoint: POST /api/wallet/deposit
- Authentication: Required (login_required)
- CSRF: X-CSRF-Token header required
- Idempotency: X-Idempotency-Key header required
- Rate limiting: Enforced per user
- Request body includes amount, currency, optional payment_method, payment_provider, external_reference, and metadata
- Response includes transaction_id, amount, currency, and new_balance

Validation and behavior:
- Validates JSON body and schema
- Extracts idempotency key from header or body
- Resolves internal user ID
- Calls WalletService.deposit with validated inputs and metadata
- Returns standardized error responses for duplicate requests, unsupported currency, limit exceeded, wallet not found/frozen, and validation errors

```mermaid
sequenceDiagram
participant C as "Client"
participant A as "Wallet API"
participant S as "WalletService"
participant D as "DB"
C->>A : POST /api/wallet/deposit {amount,currency,method,provider,external_reference}
A->>A : validate_csrf_token()
A->>A : extract_idempotency_key()
A->>S : deposit(user_id, amount, currency, client_request_id, metadata, ...)
S->>D : create TransactionModel + ledger
S-->>A : result
A-->>C : {status,data : {transaction_id,...}}
```

**Diagram sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)

**Section sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)

### Transaction Initiation: Withdrawal
- Endpoint: POST /api/wallet/withdraw
- Authentication: Required (login_required)
- CSRF: X-CSRF-Token header required
- Idempotency: X-Idempotency-Key header required
- Rate limiting: Enforced per user
- Request body includes amount, currency, destination_type, destination_details, optional payment_method/provider
- Response includes transaction_id, amount, currency, and new_balance

Validation and behavior:
- Validates JSON body and schema
- Extracts idempotency key
- Resolves account for authenticated user and requested currency
- Calls WalletService.withdraw with account_id, amount, currency, client_request_id, metadata, and destination details
- Returns standardized error responses for insufficient balance, wallet not found/frozen, and validation errors

```mermaid
sequenceDiagram
participant C as "Client"
participant A as "Wallet API"
participant S as "WalletService"
participant D as "DB"
C->>A : POST /api/wallet/withdraw {amount,currency,destination_type,details}
A->>A : validate_csrf_token()
A->>A : extract_idempotency_key()
A->>S : withdraw(account_id, amount, currency, client_request_id, metadata, ...)
S->>D : debit ledger + create TransactionModel
S-->>A : result
A-->>C : {status,data : {transaction_id,...}}
```

**Diagram sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)

**Section sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)

### Payment Status Tracking and Webhooks
- Webhook endpoints accept provider callbacks:
  - POST /webhooks/flutterwave
  - POST /webhooks/paystack
  - POST /webhooks/mtn-momo
  - POST /webhooks/airtel-money
  - POST /webhooks/generic
- Signature verification:
  - Flutterwave uses HMAC SHA256 with secret key
  - Paystack uses HMAC SHA512 with secret key
  - Mobile money providers use API key headers
- Payload handling:
  - Scrub sensitive fields before persistence
  - Optionally encrypt raw_body when configured
  - Persist webhook event with status queued for background processing

Provider verification:
- PaymentGateway.verify_payment supports provider-specific verification calls and returns normalized PaymentResponse.

```mermaid
sequenceDiagram
participant Prov as "Provider"
participant WH as "Webhook Handler"
participant DB as "WebhookEvent"
participant GW as "PaymentGateway"
participant WS as "WalletService"
Prov->>WH : POST /webhooks/{provider} (payload + signature)
WH->>WH : verify_signature()
WH->>DB : insert WebhookEvent (scrubbed payload, raw_body)
Note over WH,DB : Background worker processes queued events
DB-->>GW : trigger verification if needed
GW-->>WS : update transaction based on provider status
WS-->>DB : finalize TransactionModel + ledger
```

**Diagram sources**
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)

**Section sources**
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)

### Refund Processing and State Machine
- Accommodation payment states define valid transitions including refund paths:
  - PAID can transition to REFUND_PENDING, PARTIAL_REFUND, or REFUNDED
  - REFUND_PENDING can transition to REFUNDED or PARTIAL_REFUND
- Refunds require prior successful payment states and follow strict transitions.

```mermaid
stateDiagram-v2
[*] --> UNPAID
UNPAID --> PENDING : "initiate"
PENDING --> PROCESSING : "processing"
PROCESSING --> PAID : "success"
PROCESSING --> FAILED : "failure"
PAID --> REFUND_PENDING : "refund request"
REFUND_PENDING --> REFUNDED : "refund complete"
REFUND_PENDING --> PARTIAL_REFUND : "partial refund"
PARTIAL_REFUND --> REFUNDED : "complete"
FAILED --> UNPAID : "retry/cancel"
PAID --> PARTIAL_REFUND : "partial refund"
PARTIAL_REFUND --> REFUND_PENDING : "re-open"
```

**Diagram sources**
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)

**Section sources**
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)

### Practical Client Implementation Examples

- Payment flow integration:
  - Discover methods using domain endpoints that query PaymentMethodConfig and apply policy filters.
  - Initiate deposit or withdrawal via /api/wallet/deposit or /api/wallet/withdraw with required headers and idempotency keys.
  - Handle provider redirects or form submissions returned by gateway responses.
  - Poll or listen for webhook updates to confirm final status.

- Webhook handling:
  - Implement server-side verification for each provider’s signature algorithm.
  - Scrub sensitive data before logging or storing payloads.
  - Queue events for background processing and reconcile with TransactionModel.

- Refund processing:
  - Ensure prior successful payment state before initiating refunds.
  - Follow state machine transitions for partial and full refunds.
  - Update domain records via wallet_txn_id after wallet confirms refund completion.

[No sources needed since this section provides general guidance]

## Dependency Analysis
- Wallet API depends on WalletService for all financial operations and on validators for request schemas.
- Webhook handlers depend on PaymentGateway for provider verification and on WebhookEvent persistence.
- Domain modules depend on PaymentMethodConfig for discovery and on WalletService for transaction creation.

```mermaid
graph LR
WA["wallet_api.py"] --> WS["WalletService"]
WA --> PM["payment_method.py"]
WH["webhooks.py"] --> PG["payment_gateway.py"]
WH --> DB["WebhookEvent"]
EV["events/payment_service.py"] --> PM
EV --> WA
ACC["accommodation/state_machine/payment_states.py"] --> WA
TR["transport/api/routes.py"] --> PM
```

**Diagram sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_service.py](file://app/events/payment_service.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [routes.py](file://app/transport/api/routes.py)

**Section sources**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Performance Considerations
- Idempotency keys prevent duplicate charges and reduce retry overhead.
- Rate limiting protects financial endpoints from abuse.
- Balance derivation from ledger avoids stale cached balances.
- Webhook processing is queued to decouple provider callbacks from synchronous request handling.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common error scenarios and resolutions:
- Duplicate request: Occurs when the same idempotency key is reused; return existing transaction_id.
- Unsupported currency: Validate against PaymentMethodConfig.supported_currencies and client-requested currency.
- Limit exceeded: Enforce KYC-based limits; return current usage and limit values.
- Wallet not found/frozen: Ensure wallet exists and is active; handle frozen reasons gracefully.
- Insufficient balance: Check derived balance from ledger; guide users to deposit funds.
- Invalid CSRF token: Require X-CSRF-Token header for state-changing operations.
- Webhook signature mismatch: Verify provider secrets and algorithm; reject invalid signatures early.

**Section sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)

## Conclusion
The payment processing API centralizes financial operations in the wallet module while allowing domain modules to orchestrate bookings through thin references to canonical transactions. Discovery and policy engines ensure methods are appropriate for context, and robust webhook handling plus provider verification support reliable status tracking. Adhering to idempotency, rate limiting, and security practices ensures safe and compliant payment flows.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Reference Summary

- Payment method discovery
  - Use domain endpoints that query PaymentMethodConfig and apply policy filters (currency, timing, KYC, PIN, balance).
  - Respect min_amount, max_amount, transaction_fee, and allowed_timings.

- Transaction initiation
  - POST /api/wallet/deposit
    - Headers: X-CSRF-Token, X-Idempotency-Key
    - Body: amount, currency, optional payment_method, payment_provider, external_reference, metadata
    - Response: transaction_id, amount, currency, new_balance
  - POST /api/wallet/withdraw
    - Headers: X-CSRF-Token, X-Idempotency-Key
    - Body: amount, currency, destination_type, destination_details, optional payment_method/provider
    - Response: transaction_id, amount, currency, new_balance

- Webhook endpoints
  - POST /webhooks/flutterwave
  - POST /webhooks/paystack
  - POST /webhooks/mtn-momo
  - POST /webhooks/airtel-money
  - POST /webhooks/generic
  - Behavior: signature verification, PII scrubbing, optional payload encryption, queued processing

- Refund processing
  - Follow state machine transitions for refund paths.
  - Ensure prior successful payment state.
  - Update domain records via wallet_txn_id after confirmation.

**Section sources**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)