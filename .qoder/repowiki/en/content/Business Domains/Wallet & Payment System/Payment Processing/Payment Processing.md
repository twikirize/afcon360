# Payment Processing

<cite>
**Referenced Files in This Document**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [routes.py](file://app/wallet/routes.py)
- [agent_cashin_service.py](file://app/wallet/services/agent_cashin_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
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
This document explains the payment processing system with a focus on:
- Payment gateway abstraction supporting multiple providers (Flutterwave, Paystack, mobile money operators).
- Deposit intent creation, validation, and confirmation flows.
- Withdrawal processing with verification steps and compliance checks.
- Payment method registration, validation, and lifecycle management.
- Webhook handling for asynchronous confirmations, error handling strategies, and retry mechanisms.
- Currency conversion, fee calculation, and settlement processes.

The wallet module is the single owner of payment definitions and financial operations. Domain modules (accommodation, events, transport) consume wallet services and store only thin references to canonical transactions.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:26-50](file://app/wallet/PAYMENT_ARCHITECTURE.md#L26-L50)

## Project Structure
The payment subsystem spans configuration, gateway abstraction, provider integrations, ledger models, and webhook endpoints:
- Configuration and catalog: `PaymentMethodConfig`, `EventPaymentPreference`
- Gateway abstraction: `BasePaymentGateway`, `FlutterwaveGateway`, `PaystackGateway`
- Provider integrations: Flutterwave, Paystack, Mobile Money
- Ledger and transaction model: `TransactionModel`
- Webhook endpoints: `/webhooks/*`
- Wallet service orchestration: `WalletService`
- Deposit intents and agent cash-in: deposit intent persistence and confirmation

```mermaid
graph TB
subgraph "Configuration"
PMC["PaymentMethodConfig"]
EPP["EventPaymentPreference"]
end
subgraph "Gateway Abstraction"
BPG["BasePaymentGateway"]
FW["FlutterwaveGateway"]
PS["PaystackGateway"]
end
subgraph "Provider Integrations"
MM["MobileMoneyService"]
end
subgraph "Ledger"
TX["TransactionModel"]
WS["WalletService"]
end
subgraph "Webhooks"
WH["Webhook Endpoints"]
end
PMC --> WS
EPP --> WS
BPG --> FW
BPG --> PS
FW --> WS
PS --> WS
MM --> WS
WH --> FW
WH --> PS
WS --> TX
```

**Diagram sources**
- [payment_method.py:17-139](file://app/wallet/models/payment_method.py#L17-L139)
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [webhooks.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:130-224](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L224)

## Core Components
- PaymentMethodConfig: Global registry of payment methods, including supported currencies, limits, fees, and marketplace capability flags.
- EventPaymentPreference: Per-event acceptance of global methods and preferred currency settings.
- TransactionModel: Immutable, idempotent transaction record with DB-enforced uniqueness on client_request_id.
- BasePaymentGateway and provider gateways: Abstract interface for initiate_payment, verify_payment, initiate_payout, verify_payout, handle_webhook.
- WalletService: Financial engine enforcing atomicity, limits, KYC, fraud checks, and ledger writes.
- MobileMoneyService: Operator-specific deposit flow with audit trail and wallet credit.
- Webhook endpoints: Signature verification, PII scrubbing, event persistence, and background processing.

Key responsibilities:
- Method catalog and availability filtering by currency and property/event preferences.
- Deposit intent creation, validation, and confirmation via agents or external channels.
- Withdrawal initiation and payout verification through provider APIs.
- Fee calculation from method config and currency conversion metadata in transactions.

**Section sources**
- [payment_method.py:17-139](file://app/wallet/models/payment_method.py#L17-L139)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [wallet_service.py:49-118](file://app/wallet/services/wallet_service.py#L49-L118)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [webhooks.py:23-40](file://app/wallet/api/webhooks.py#L23-L40)

## Architecture Overview
The architecture separates concerns across configuration, gateway abstraction, provider implementations, and ledger integrity.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Wallet Routes"
participant Intent as "Deposit Intent"
participant Agent as "Agent Cash-In Service"
participant Gateway as "Payment Gateway"
participant Provider as "External Provider"
participant WS as "WalletService"
participant TX as "TransactionModel"
Client->>Routes : "Create deposit intent"
Routes->>Intent : "Persist pending intent"
Client->>Agent : "Confirm cash-in with reference"
Agent->>WS : "deposit(user_id, amount, currency, ...)"
WS->>TX : "Insert immutable transaction"
WS-->>Agent : "Success/Failure"
Agent-->>Client : "Confirmation result"
Provider-->>Gateway : "Webhook callback"
Gateway->>WS : "Process successful deposit"
WS->>TX : "Update completed state"
```

**Diagram sources**
- [routes.py:806-863](file://app/wallet/routes.py#L806-L863)
- [agent_cashin_service.py:39-123](file://app/wallet/services/agent_cashin_service.py#L39-L123)
- [payment_gateway.py:435-484](file://app/wallet/services/payment_gateway.py#L435-L484)
- [wallet_service.py:49-118](file://app/wallet/services/wallet_service.py#L49-L118)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

## Detailed Component Analysis

### Payment Gateway Abstraction Layer
The gateway layer defines a consistent interface for initiating payments, verifying outcomes, initiating payouts, verifying payouts, and handling webhooks. It resolves provider configuration, caches intermediate transaction data, and normalizes provider statuses.

```mermaid
classDiagram
class BasePaymentGateway {
+initiate_payment(request) PaymentResponse
+verify_payment(ref) PaymentResponse
+initiate_payout(request) PayoutResponse
+verify_payout(ref) PayoutResponse
+handle_webhook(payload, signature) bool
-_generate_reference(prefix) string
-_cache_transaction(ref, data, ttl) void
-_get_cached_transaction(ref) dict
}
class FlutterwaveGateway {
+initiate_payment(request) PaymentResponse
+verify_payment(ref) PaymentResponse
+initiate_payout(request) PayoutResponse
+verify_payout(ref) PayoutResponse
+handle_webhook(payload, signature) bool
}
class PaystackGateway {
+initiate_payment(request) PaymentResponse
+verify_payment(ref) PaymentResponse
+initiate_payout(request) PayoutResponse
+verify_payout(ref) PayoutResponse
+handle_webhook(payload, signature) bool
}
BasePaymentGateway <|-- FlutterwaveGateway
BasePaymentGateway <|-- PaystackGateway
```

**Diagram sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)

Key behaviors:
- Configuration resolution uses a resolver that prefers database-backed provider settings with application config fallbacks.
- Reference generation and Redis caching support idempotency and quick status lookups.
- Webhook handlers validate signatures and route events to deposit or payout completion logic.

**Section sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)

### Deposit Intent Creation, Validation, and Confirmation
Deposits can be initiated via web forms or agent cash-in flows. The routes persist a pending intent with account, user, amount, currency, source, and audit identifiers. Agent cash-in confirms the intent after operator authorization and float accounting.

```mermaid
flowchart TD
Start(["Start"]) --> CreateIntent["Create pending deposit intent<br/>with account, user, amount, currency, source"]
CreateIntent --> ValidateIntent{"Intent valid?"}
ValidateIntent --> |No| ReturnError["Return error: invalid/expired reference"]
ValidateIntent --> |Yes| AgentCheck{"Source == agent?"}
AgentCheck --> |Yes| AgentOps["Operator authorization and float guard"]
AgentCheck --> |No| DirectDeposit["Direct deposit path"]
AgentOps --> CallDeposit["Call WalletService.deposit(...)"]
DirectDeposit --> CallDeposit
CallDeposit --> PersistTx["Persist TransactionModel"]
PersistTx --> ConfirmIntent["Consume deposit intent"]
ConfirmIntent --> End(["End"])
ReturnError --> End
```

**Diagram sources**
- [routes.py:806-863](file://app/wallet/routes.py#L806-L863)
- [agent_cashin_service.py:39-123](file://app/wallet/services/agent_cashin_service.py#L39-L123)

Operational notes:
- Large deposits may require source-of-funds declaration.
- Agent cash-in enforces operator permissions and refunds float on failure.
- Deposit intent consumption occurs after successful wallet credit.

**Section sources**
- [routes.py:806-863](file://app/wallet/routes.py#L806-L863)
- [agent_cashin_service.py:39-123](file://app/wallet/services/agent_cashin_service.py#L39-L123)

### Withdrawal Processing with Verification and Compliance
Withdrawals are initiated via provider payout APIs. A successful response typically indicates queued or pending status; finalization depends on provider verification or signed webhook.

```mermaid
sequenceDiagram
participant Client as "Client"
participant GW as "Payment Gateway"
participant Provider as "Provider API"
participant WS as "WalletService"
participant TX as "TransactionModel"
Client->>GW : "Initiate payout"
GW->>Provider : "Create transfer/payout"
Provider-->>GW : "Queued/Pending"
GW-->>Client : "Payout initiated"
Provider-->>GW : "Webhook or verify_payout"
GW->>WS : "Mark payout completed/failed"
WS->>TX : "Update withdrawal outcome"
```

**Diagram sources**
- [payment_gateway.py:313-433](file://app/wallet/services/payment_gateway.py#L313-L433)

Compliance integration:
- Fraud detection and KYC checks occur before financial operations.
- Compliance engine evaluates country restrictions, missing KYC documents, and AML thresholds.

**Section sources**
- [payment_gateway.py:313-433](file://app/wallet/services/payment_gateway.py#L313-L433)
- [wallet_service.py:216-307](file://app/wallet/services/wallet_service.py#L216-L307)
- [compliance_engine.py:263-322](file://app/wallet/services/compliance_engine.py#L263-L322)

### Payment Method Registration, Validation, and Lifecycle Management
PaymentMethodConfig is the single source of truth for available methods, including provider details, supported currencies, min/max amounts, fees, and marketplace collection flags. EventPaymentPreference restricts accepted methods per event.

```mermaid
erDiagram
PAYMENT_METHOD_CONFIGS {
varchar method_id PK
varchar display_name
varchar method_type
varchar provider_name
varchar country_code
boolean is_enabled
boolean is_active
boolean requires_phone
json supported_currencies
numeric min_amount
numeric max_amount
numeric transaction_fee
json allowed_timings
boolean marketplace_collection_implemented
}
EVENT_PAYMENT_PREFERENCES {
bigint event_id FK
bigint user_id FK
json accepted_methods
varchar preferred_currency
boolean auto_convert_wallet
numeric wallet_conversion_rate
json payment_settings
}
PAYMENT_METHOD_CONFIGS ||--o{ EVENT_PAYMENT_PREFERENCES : "accepted_methods filters"
```

**Diagram sources**
- [payment_method.py:17-139](file://app/wallet/models/payment_method.py#L17-L139)
- [payment_method.py:289-339](file://app/wallet/models/payment_method.py#L289-L339)

Lifecycle highlights:
- Admin enables/disables methods globally; properties/events filter further.
- Allowed timings and marketplace collection flags control checkout visibility.
- Default methods include wallet, cash, and several mobile money options.

**Section sources**
- [payment_method.py:17-139](file://app/wallet/models/payment_method.py#L17-L139)
- [payment_method.py:289-339](file://app/wallet/models/payment_method.py#L289-L339)

### Webhook Handling for Asynchronous Confirmations
Webhook endpoints verify signatures, scrub sensitive fields, encrypt raw payloads when configured, and enqueue events for background processing.

```mermaid
sequenceDiagram
participant Provider as "Provider"
participant WH as "Webhook Endpoint"
participant DB as "WebhookEvent"
participant GW as "Gateway Handler"
participant WS as "WalletService"
participant TX as "TransactionModel"
Provider->>WH : "POST /webhooks/{provider}"
WH->>WH : "Verify signature"
WH->>DB : "Store scrubbed payload + raw_body"
DB-->>WH : "Enqueued"
Note over WH,DB : "Background worker processes event"
GW->>WS : "Process successful deposit"
WS->>TX : "Complete transaction"
```

**Diagram sources**
- [webhooks.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)
- [webhooks.py:167-249](file://app/wallet/api/webhooks.py#L167-L249)
- [payment_gateway.py:435-484](file://app/wallet/services/payment_gateway.py#L435-L484)

Error handling and retries:
- Invalid signatures return 401.
- Payload encryption fails gracefully to plaintext storage.
- Background processing supports re-queueing failed events.

**Section sources**
- [webhooks.py:23-40](file://app/wallet/api/webhooks.py#L23-L40)
- [webhooks.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)
- [webhooks.py:167-249](file://app/wallet/api/webhooks.py#L167-L249)

### Currency Conversion, Fee Calculation, and Settlement
- Fees are derived from PaymentMethodConfig.transaction_fee and applied at method level.
- Transactions store fee_amount, fee_currency, conversion_rate, converted_amount, and converted_currency for cross-currency flows.
- CurrencyService validates supported currencies; WalletService enforces operational daily/monthly limits using ledger-derived volumes.

Practical implications:
- Use conversion metadata in tx_metadata and transaction fields for reconciliation.
- Ensure method-level fees align with provider charges and platform policy.

**Section sources**
- [payment_method.py:102-104](file://app/wallet/models/payment_method.py#L102-L104)
- [transaction.py:138-162](file://app/wallet/models/transaction.py#L138-L162)
- [wallet_service.py:119-214](file://app/wallet/services/wallet_service.py#L119-L214)

## Dependency Analysis
The payment system composes configuration, gateway abstraction, provider integrations, and ledger services.

```mermaid
graph LR
PMC["PaymentMethodConfig"] --> WS["WalletService"]
EPP["EventPaymentPreference"] --> WS
BPG["BasePaymentGateway"] --> FW["FlutterwaveGateway"]
BPG --> PS["PaystackGateway"]
FW --> WS
PS --> WS
MM["MobileMoneyService"] --> WS
WS --> TX["TransactionModel"]
WH["Webhook Endpoints"] --> FW
WH --> PS
```

**Diagram sources**
- [payment_method.py:17-139](file://app/wallet/models/payment_method.py#L17-L139)
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [webhooks.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)

Coupling and cohesion:
- WalletService centralizes financial operations and limit enforcement.
- Gateway classes encapsulate provider-specific protocols while sharing base utilities.
- Models enforce immutability and idempotency at the database level.

Potential circular dependencies:
- Avoid direct imports between domain modules and wallet services; use thin references via wallet_txn_id.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:555-643](file://app/wallet/PAYMENT_ARCHITECTURE.md#L555-L643)

## Performance Considerations
- Prefer ledger-derived balances rather than cached counters to avoid stale state.
- Use Redis caching for provider transaction intermediates to reduce repeated calls.
- Enforce limits via ledger volume queries to prevent double-counting.
- Keep webhook handlers lightweight: verify, scrub, persist, and delegate processing to background workers.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid webhook signature: ensure correct secret keys and hashing algorithm per provider.
- Provider timeout or unknown outcome: reconcile via verify_payout or provider status endpoint; do not assume success.
- Duplicate deposit attempts: rely on DB-enforced client_request_id uniqueness in TransactionModel.
- Insufficient funds or KYC blocks: check WalletService limit checks and compliance engine results.

Operational tips:
- Monitor webhook health endpoint for provider configuration presence.
- Review audit trails for deposit stages and provider call outcomes.
- Reconcile pending payouts using provider verification endpoints.

**Section sources**
- [webhooks.py:72-164](file://app/wallet/api/webhooks.py#L72-L164)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [wallet_service.py:119-307](file://app/wallet/services/wallet_service.py#L119-L307)
- [compliance_engine.py:263-322](file://app/wallet/services/compliance_engine.py#L263-L322)

## Conclusion
The payment processing system provides a robust, auditable foundation for multi-provider payments. The gateway abstraction standardizes interactions, while the wallet service ensures atomicity, compliance, and ledger integrity. Deposit intents and agent cash-in enable flexible funding paths, and webhook handling guarantees reliable asynchronous confirmations. With careful attention to fees, conversions, and settlement verification, the system supports secure and scalable payment operations across markets.

[No sources needed since this section summarizes without analyzing specific files]