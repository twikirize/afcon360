# Payment Processing & Gateway Integration

<cite>
**Referenced Files in This Document**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [enums.py](file://app/wallet/enums.py)
- [__init__.py](file://app/wallet/payments/__init__.py)
- [flutterwave.py](file://app/wallet/payments/flutterwave.py)
- [paystack.py](file://app/wallet/payments/paystack.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [paypal.py](file://app/wallet/payments/paypal.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [webhook_service.py](file://app/wallet/services/webhook_service.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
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
This document explains the payment processing and gateway integration for multi-provider support and transaction lifecycle management. It covers the payment gateway abstraction layer, provider adapters, configuration management, supported methods (Stripe via organization gateway, mobile money, PayPal, Flutterwave, Paystack), payment initiation, status tracking, webhook handling, reconciliation, security, idempotency, retry mechanisms, and troubleshooting guidance. The wallet module is the canonical financial authority: it owns payment method configuration, transactions, ledger entries, and provider integrations. Domain modules such as accommodation, events, and transport reference wallet transactions through thin indexes rather than maintaining duplicate ledgers.

## Project Structure
The payment system spans several layers:
- Configuration and policy: `PaymentMethodConfig` and per-event preferences define available methods, fees, limits, and acceptance rules.
- Gateway abstraction: `BasePaymentGateway`, concrete gateways, and a factory route requests to providers.
- Provider adapters: Flutterwave, Paystack, Mobile Money operators, PayPal, Alipay, WeChat, Visa, and an organization-level Stripe gateway.
- Webhook pipeline: HTTP endpoints accept provider callbacks, verify signatures, scrub PII, persist events, and enqueue background processing.
- Reconciliation and audit: Wallet services coordinate deposits, withdrawals, transfers, and reconciliation; comprehensive audit records capture every financial event.

```mermaid
graph TB
subgraph "Configuration"
PMC["PaymentMethodConfig"]
EPP["EventPaymentPreference"]
end
subgraph "Gateway Abstraction"
BPG["BasePaymentGateway"]
FVG["FlutterwaveGateway"]
PSG["PaystackGateway"]
PMF["PaymentGatewayFactory"]
end
subgraph "Provider Adapters"
FW["FlutterwaveService"]
PS["PaystackService"]
MM["MobileMoneyService"]
PP["PayPalService"]
ORG["OrganisationPaymentGateway"]
end
subgraph "Webhooks"
WH_API["/webhooks/*"]
WHPROC["WebhookProcessor"]
WHSVC["WebhookService"]
end
subgraph "Wallet Core"
WS["WalletService"]
TX["TransactionModel"]
LED["LedgerEntryModel"]
end
PMC --> EPP
PMC --> WS
EPP --> WS
PMF --> FVG
PMF --> PSG
FVG --> WS
PSG --> WS
FW --> WS
PS --> WS
MM --> WS
PP --> WS
ORG --> WS
WH_API --> WHPROC
WHPROC --> WS
WHPROC --> TX
WHPROC --> LED
WHSVC --> WH_API
```

**Diagram sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [flutterwave.py:14-24](file://app/wallet/payments/flutterwave.py#L14-L24)
- [paystack.py:25-31](file://app/wallet/payments/paystack.py#L25-L31)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [paypal.py:24-31](file://app/wallet/payments/paypal.py#L24-L31)
- [org_payment_gateway.py:170-193](file://app/identity/models/org_payment_gateway.py#L170-L193)
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)
- [payment_method.py:17-132](file://app/wallet/models/payment_method.py#L17-L132)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:26-50](file://app/wallet/PAYMENT_ARCHITECTURE.md#L26-L50)
- [PAYMENT_ARCHITECTURE.md:54-128](file://app/wallet/PAYMENT_ARCHITECTURE.md#L54-L128)
- [PAYMENT_ARCHITECTURE.md:188-224](file://app/wallet/PAYMENT_ARCHITECTURE.md#L188-L224)
- [PAYMENT_ARCHITECTURE.md:419-459](file://app/wallet/PAYMENT_ARCHITECTURE.md#L419-L459)

## Core Components
- Payment method configuration: Global registry of methods with provider details, currencies, limits, fees, sandbox toggles, and marketplace capability flags.
- Gateway abstraction: Abstract base class defines initiate, verify, payout, and webhook handling; factory resolves provider-specific implementations.
- Provider adapters: Concrete services implement provider APIs, audit trails, idempotency keys, and deposit flows.
- Webhook endpoints: Signature verification, PII scrubbing, persistence, and async processing.
- Wallet core: Transaction model and ledger ensure double-entry accounting and idempotent credits.

Key responsibilities:
- `PaymentMethodConfig`: Single source of truth for available methods, currency support, fees, and marketplace readiness.
- `BasePaymentGateway` and subclasses: Encapsulate provider communication, caching, references, and webhooks.
- `FlutterwaveService`, `PaystackService`, `MobileMoneyService`, `PayPalService`: Deposit orchestration with audit logging and balance updates only after confirmation.
- `/webhooks/*`: Accepts provider callbacks, validates signatures, scrubs sensitive data, enqueues events, and returns early to avoid timeouts.
- `WebhookProcessor`: Idempotent credit path using `client_request_id` and `TransactionModel`.

**Section sources**
- [payment_method.py:17-132](file://app/wallet/models/payment_method.py#L17-L132)
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [flutterwave.py:14-24](file://app/wallet/payments/flutterwave.py#L14-L24)
- [paystack.py:25-31](file://app/wallet/payments/paystack.py#L25-L31)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [paypal.py:24-31](file://app/wallet/payments/paypal.py#L24-L31)
- [webhooks.py:23-70](file://app/wallet/api/webhooks.py#L23-L70)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

## Architecture Overview
The architecture separates concerns across configuration, gateway abstraction, provider adapters, webhook ingestion, and wallet core. Providers are integrated through standardized interfaces, while the wallet module remains the sole writer of financial state.

```mermaid
classDiagram
class BasePaymentGateway {
+initiate_payment(request)
+verify_payment(ref)
+initiate_payout(request)
+verify_payout(ref)
+handle_webhook(payload, signature)
}
class FlutterwaveGateway {
+initiate_payment(request)
+verify_payment(ref)
+initiate_payout(request)
+verify_payout(ref)
+handle_webhook(payload, signature)
}
class PaystackGateway {
+initiate_payment(request)
+verify_payment(ref)
+initiate_payout(request)
+verify_payout(ref)
+handle_webhook(payload, signature)
}
class PaymentGatewayFactory {
+get_gateway(provider)
}
class FlutterwaveService {
+process_deposit(...)
+initiate_deposit(...)
+verify_and_credit(...)
}
class PaystackService {
+process_deposit(...)
+verify_payment(...)
+handle_webhook(...)
}
class MobileMoneyService {
+process_deposit(...)
+initiate_deposit(...)
+verify_webhook(...)
}
class PayPalService {
+process_deposit(...)
+execute_payment(...)
+verify_webhook(...)
}
BasePaymentGateway <|-- FlutterwaveGateway
BasePaymentGateway <|-- PaystackGateway
PaymentGatewayFactory --> FlutterwaveGateway : "resolves"
PaymentGatewayFactory --> PaystackGateway : "resolves"
FlutterwaveService ..> BasePaymentGateway : "uses patterns"
PaystackService ..> BasePaymentGateway : "uses patterns"
MobileMoneyService ..> BasePaymentGateway : "uses patterns"
PayPalService ..> BasePaymentGateway : "uses patterns"
```

**Diagram sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [flutterwave.py:14-24](file://app/wallet/payments/flutterwave.py#L14-L24)
- [paystack.py:25-31](file://app/wallet/payments/paystack.py#L25-L31)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [paypal.py:24-31](file://app/wallet/payments/paypal.py#L24-L31)

## Detailed Component Analysis

### Payment Method Configuration and Policy
- `PaymentMethodConfig` provides global enablement, active flags, required phone fields, API credentials, sandbox toggles, supported currencies, min/max amounts, transaction fees, and marketplace collection flags.
- `EventPaymentPreference` allows per-event acceptance of methods and preferred currency settings.
- Default methods include wallet, cash, and multiple mobile money options across Uganda, Kenya, and Nigeria.

Practical usage:
- Query available methods by currency.
- Check if a method supports a given currency.
- Initialize defaults during setup or migrations.

**Section sources**
- [payment_method.py:17-132](file://app/wallet/models/payment_method.py#L17-L132)
- [payment_method.py:139-287](file://app/wallet/models/payment_method.py#L139-L287)
- [PAYMENT_ARCHITECTURE.md:54-128](file://app/wallet/PAYMENT_ARCHITECTURE.md#L54-L128)

### Gateway Abstraction Layer
- `BasePaymentGateway` defines the contract for initiating payments, verifying statuses, initiating payouts, verifying payouts, and handling webhooks.
- Concrete gateways (`FlutterwaveGateway`, `PaystackGateway`) implement provider-specific logic, including signature verification, reference generation, Redis caching, and status mapping.
- `PaymentGatewayFactory` resolves gateways by provider enum.

Key behaviors:
- Configuration resolution from DB or app config.
- Reference generation and Redis-backed transaction caching.
- Consistent response shapes for success/failure/error states.

**Section sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [enums.py:8-24](file://app/wallet/enums.py#L8-L24)

### Provider Adapters

#### Flutterwave Adapter
- Supports direct deposit flow and async redirect checkout with pending intent storage.
- Verifies amount/currency against intent before crediting.
- Uses `WalletService.deposit()` with idempotency via `client_request_id`.
- Comprehensive audit trail captures balance snapshots, API call metrics, and failure stages.

Initiation and verification sequence:

```mermaid
sequenceDiagram
participant Client as "Client"
participant FW as "FlutterwaveService"
participant Provider as "Flutterwave API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>FW : initiate_deposit(user_id, amount, currency, method, redirect_url)
FW->>Audit : create pending audit record
FW->>Provider : POST /payments
Provider-->>FW : authorization_url + provider_reference
FW->>FW : save_deposit_intent(reference, intent)
FW-->>Client : redirect URL
Note over Client,Provider : User completes payment on provider site
Client->>FW : verify_and_credit(reference)
FW->>Provider : GET /transactions/verify_by_reference?tx_ref=reference
Provider-->>FW : provider_status, amount, currency
FW->>Wallet : deposit(account_id, amount, currency, client_request_id=reference)
Wallet-->>FW : deposit_result
FW->>Audit : update audit completed
FW-->>Client : completed
```

**Diagram sources**
- [flutterwave.py:245-366](file://app/wallet/payments/flutterwave.py#L245-L366)
- [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)

**Section sources**
- [flutterwave.py:14-24](file://app/wallet/payments/flutterwave.py#L14-L24)
- [flutterwave.py:29-203](file://app/wallet/payments/flutterwave.py#L29-L203)
- [flutterwave.py:245-366](file://app/wallet/payments/flutterwave.py#L245-L366)
- [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)

#### Paystack Adapter
- Initializes transactions, returns authorization URLs, and defers balance updates until confirmation via webhook or explicit verification.
- Handles webhook signature verification and processes successful charges into wallet deposits.
- Maintains audit records for each stage.

**Section sources**
- [paystack.py:25-31](file://app/wallet/payments/paystack.py#L25-L31)
- [paystack.py:33-242](file://app/wallet/payments/paystack.py#L33-L242)
- [paystack.py:244-357](file://app/wallet/payments/paystack.py#L244-L357)
- [paystack.py:359-443](file://app/wallet/payments/paystack.py#L359-L443)

#### Mobile Money Adapter
- Supports MTN Uganda/Airtel Uganda/Safaricom Kenya/MTN Nigeria/Airtel Nigeria.
- Initiates push/STK requests without crediting; stores pending intent keyed by reference.
- Webhook verification consumes intent, validates signature, and credits wallet only upon confirmed status.

Flowchart for mobile money deposit:

```mermaid
flowchart TD
Start(["Initiate Deposit"]) --> CreateIntent["Create pending audit + store intent"]
CreateIntent --> SendPush["Send provider push request"]
SendPush --> PushOK{"Push accepted?"}
PushOK --> |No| Fail["Mark failed + return error"]
PushOK --> |Yes| WaitWebhook["Await provider webhook"]
WaitWebhook --> VerifySig["Validate webhook signature"]
VerifySig --> SigOK{"Signature valid?"}
SigOK --> |No| Reject["Reject webhook"]
SigOK --> |Yes| ResolveIntent["Resolve pending intent by reference"]
ResolveIntent --> IntentFound{"Intent found?"}
IntentFound --> |No| Unknown["Unknown/expired reference"]
IntentFound --> |Yes| Credit["Call WalletService.deposit() with client_request_id"]
Credit --> CreditOK{"Deposit succeeded?"}
CreditOK --> |Yes| Complete["Mark intent completed + audit completed"]
CreditOK --> |No| MarkFailed["Mark intent failed + audit failed"]
Complete --> End(["Done"])
MarkFailed --> End
Fail --> End
Reject --> End
Unknown --> End
```

**Diagram sources**
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)

**Section sources**
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [mobile_money.py:35-214](file://app/wallet/payments/mobile_money.py#L35-L214)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)

#### PayPal Adapter
- Creates PayPal payment, obtains approval URL, executes approved payment, and deposits to wallet.
- Includes webhook signature verification stub and audit logging.

**Section sources**
- [paypal.py:24-31](file://app/wallet/payments/paypal.py#L24-L31)
- [paypal.py:32-228](file://app/wallet/payments/paypal.py#L32-L228)
- [paypal.py:230-338](file://app/wallet/payments/paypal.py#L230-L338)
- [paypal.py:340-357](file://app/wallet/payments/paypal.py#L340-L357)

#### Organization-Level Stripe Gateway
- Provides dynamic configuration fields for Stripe and bank transfer, including display name, account details, SWIFT code, branch, and supported currencies.
- Used by organization models to configure international card payments and manual bank transfers.

**Section sources**
- [org_payment_gateway.py:170-193](file://app/identity/models/org_payment_gateway.py#L170-L193)

### Webhook Handling and Status Tracking
- Endpoints for Flutterwave, Paystack, MTN Momo, Airtel Money, and generic custom integrations.
- Signature verification uses HMAC SHA256/SHA512 where applicable; API key checks for mobile money providers.
- Sensitive fields are scrubbed before persistence; raw body may be encrypted when configured.
- Events are persisted with status queued and processed asynchronously.

Sequence diagram for webhook ingestion:

```mermaid
sequenceDiagram
participant Provider as "Provider"
participant WH as "Webhook Endpoint"
participant Scrub as "PII Scrubber"
participant DB as "WebhookEvent"
participant Worker as "WebhookProcessor"
participant Wallet as "WalletService"
Provider->>WH : POST /webhooks/{provider}
WH->>WH : Verify signature / API key
alt Valid
WH->>Scrub : Redact sensitive fields
Scrub-->>WH : Scrubbed payload
WH->>DB : Insert WebhookEvent(status='queued')
DB-->>WH : Persisted event id
WH-->>Provider : 202 Accepted
Worker->>DB : Consume queued events
Worker->>Worker : Match provider_reference to TransactionModel
Worker->>Wallet : deposit(user_id, amount, currency, client_request_id)
Wallet-->>Worker : Result
Worker->>DB : Update status + audit
else Invalid
WH-->>Provider : 401 Unauthorized
end
```

**Diagram sources**
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [webhooks.py:123-164](file://app/wallet/api/webhooks.py#L123-L164)
- [webhooks.py:167-207](file://app/wallet/api/webhooks.py#L167-L207)
- [webhooks.py:210-249](file://app/wallet/api/webhooks.py#L210-L249)
- [webhooks.py:252-281](file://app/wallet/api/webhooks.py#L252-L281)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

**Section sources**
- [webhooks.py:23-70](file://app/wallet/api/webhooks.py#L23-L70)
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [webhooks.py:123-164](file://app/wallet/api/webhooks.py#L123-L164)
- [webhooks.py:167-207](file://app/wallet/api/webhooks.py#L167-L207)
- [webhooks.py:210-249](file://app/wallet/api/webhooks.py#L210-L249)
- [webhooks.py:252-281](file://app/wallet/api/webhooks.py#L252-L281)
- [webhook_service.py:9-72](file://app/wallet/services/webhook_service.py#L9-L72)

### Reconciliation Processes
- Manual reconciliation entry point exists in wallet service, delegating to a reconciliation service.
- Webhook processor includes idempotency checks against `TransactionModel.client_request_id` to prevent duplicate credits.
- Documentation highlights missing scheduled nightly reconciliation jobs and dead-letter queueing for failed webhooks.

Recommendations:
- Implement scheduled reconciliation jobs that match provider records to ledger entries and produce actionable reports.
- Add durable queueing and dead-letter tables for webhook retries.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:645-672](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L672)
- [PAYMENT_ARCHITECTURE.md:674-702](file://app/wallet/PAYMENT_ARCHITECTURE.md#L674-L702)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

### Security, PCI Compliance, Idempotency, and Retry Mechanisms
- Idempotency:
  - `BookingPayment.idempotency_key` and `TransactionModel.client_request_id` prevent double-charges.
  - Webhook processor checks existing transaction status and calls `WalletService.deposit()` with `client_request_id` for DB-level uniqueness.
- Webhook signature verification:
  - HMAC SHA256 for Flutterwave, SHA512 for Paystack; API key checks for mobile money providers.
- PII scrubbing:
  - Recursive redaction of card numbers, CVVs, PANs, and long numeric account numbers before DB storage.
- Audit trail:
  - Comprehensive audit logs capture financial events, API calls, and security events.
- Known gaps:
  - No PCI DSS compliance for card payments; placeholders only.
  - Webhook replay protection not fully implemented beyond signature.
  - Mobile money sandbox URLs hardcoded in defaults.

Best practices:
- Always validate signatures and use constant-time comparison.
- Store minimal PII; prefer external references and encrypted raw payloads.
- Enforce idempotency at both application and database levels.
- Use background workers with retry/backoff and dead-letter queues.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:645-672](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L672)
- [webhooks.py:23-70](file://app/wallet/api/webhooks.py#L23-L70)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

## Dependency Analysis
- Configuration dependencies:
  - `PaymentMethodConfig` drives availability and fee calculations consumed by domain modules.
- Gateway dependencies:
  - `BasePaymentGateway` relies on `ProviderConfigResolver` and app config for secrets and endpoints.
  - Concrete gateways depend on `requests`, `hmac`, `hashlib`, and Redis cache utilities.
- Provider adapter dependencies:
  - Each adapter depends on `WalletService` for deposits and `AuditService` for logging.
  - Mobile money adapters depend on operator-specific endpoints and environment toggles.
- Webhook dependencies:
  - Endpoints depend on signature verification helpers and `WebhookEvent` persistence.
  - Processor depends on `TransactionModel` and `WalletService` for idempotent credits.

```mermaid
graph LR
PMC["PaymentMethodConfig"] --> WS["WalletService"]
EPP["EventPaymentPreference"] --> WS
BPG["BasePaymentGateway"] --> CFG["ProviderConfigResolver"]
FVG["FlutterwaveGateway"] --> WS
PSG["PaystackGateway"] --> WS
FW["FlutterwaveService"] --> WS
PS["PaystackService"] --> WS
MM["MobileMoneyService"] --> WS
PP["PayPalService"] --> WS
WH["WebhookEndpoint"] --> DB["WebhookEvent"]
WP["WebhookProcessor"] --> TX["TransactionModel"]
WP --> WS
```

**Diagram sources**
- [payment_method.py:17-132](file://app/wallet/models/payment_method.py#L17-L132)
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [flutterwave.py:14-24](file://app/wallet/payments/flutterwave.py#L14-L24)
- [paystack.py:25-31](file://app/wallet/payments/paystack.py#L25-L31)
- [mobile_money.py:24-34](file://app/wallet/payments/mobile_money.py#L24-L34)
- [paypal.py:24-31](file://app/wallet/payments/paypal.py#L24-L31)
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

**Section sources**
- [payment_gateway.py:85-145](file://app/wallet/services/payment_gateway.py#L85-L145)
- [payment_gateway.py:147-484](file://app/wallet/services/payment_gateway.py#L147-L484)
- [payment_gateway.py:486-800](file://app/wallet/services/payment_gateway.py#L486-L800)
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)

## Performance Considerations
- Prefer asynchronous webhook processing to avoid blocking HTTP responses.
- Cache provider transaction metadata in Redis with appropriate TTLs to reduce repeated lookups.
- Use smallest-unit integers for provider APIs to avoid floating-point precision issues.
- Limit synchronous provider calls with timeouts and retries; surface errors gracefully.
- Avoid storing large payloads; scrub and optionally encrypt raw bodies before persistence.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid webhook signature:
  - Ensure correct secret configuration and header names; use constant-time comparison.
- Duplicate webhooks:
  - Rely on `TransactionModel.client_request_id` uniqueness and idempotent deposit calls.
- Missing user context in webhooks:
  - Validate that provider metadata contains `user_id`; log and reject unknown references.
- Amount/currency mismatch:
  - For Flutterwave, compare provider amount/currency against stored intent before crediting.
- Provider API failures:
  - Log network errors, mark audits as failed, and expose retry mechanisms.
- Reconciliation gaps:
  - Implement scheduled jobs to match provider records to ledger entries; add admin UI for exceptions.

Operational tips:
- Monitor webhook health endpoint for provider configuration presence.
- Inspect `WebhookEvent` status and retry counts; requeue failed events manually when necessary.
- Review audit logs for balance snapshots, API call metrics, and failure stages.

**Section sources**
- [webhooks.py:284-298](file://app/wallet/api/webhooks.py#L284-L298)
- [webhook_processor.py:412-477](file://app/tasks/webhook_processor.py#L412-L477)
- [PAYMENT_ARCHITECTURE.md:645-672](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L672)

## Conclusion
The payment system centers on a robust gateway abstraction and well-defined provider adapters, with the wallet module as the single source of truth for financial state. Configuration management enables flexible method availability, while webhook pipelines provide secure, auditable, and idempotent credit paths. Current gaps include full PCI compliance, scheduled reconciliation, and comprehensive webhook retry/dead-letter handling. Addressing these will strengthen reliability, compliance, and operational visibility.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Examples

- Configuring payment providers:
  - Set provider secrets and endpoints in app configuration or provider config resolver.
  - Enable methods in `PaymentMethodConfig` and set allowed timings and currencies.
  - For organizations, configure Stripe fields and supported currencies via organization gateway model.

- Initiating payments:
  - Use provider services (`FlutterwaveService.initiate_deposit`, `PaystackService.process_deposit`, `MobileMoneyService.initiate_deposit`, `PayPalService.process_deposit`) to start flows and return authorization URLs or pending intents.
  - Store intents for async confirmation; do not credit balances prematurely.

- Handling callbacks:
  - Route provider webhooks to `/webhooks/*` endpoints; verify signatures and scrub PII.
  - Persist events as queued and process asynchronously; credit wallets idempotently.

- Managing failures:
  - Log failures in audit records; mark intents as failed when appropriate.
  - Provide admin tools to inspect and retry failed webhooks.

**Section sources**
- [flutterwave.py:245-366](file://app/wallet/payments/flutterwave.py#L245-L366)
- [paystack.py:33-242](file://app/wallet/payments/paystack.py#L33-L242)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [paypal.py:32-228](file://app/wallet/payments/paypal.py#L32-L228)
- [webhooks.py:72-120](file://app/wallet/api/webhooks.py#L72-L120)
- [org_payment_gateway.py:170-193](file://app/identity/models/org_payment_gateway.py#L170-L193)