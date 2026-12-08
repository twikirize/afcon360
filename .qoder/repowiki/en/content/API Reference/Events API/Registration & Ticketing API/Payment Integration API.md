# Payment Integration API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [payment_service.py](file://app/events/payment_service.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [webhook_processor.py](file://app/tasks/webhook_processor.py)
- [payment_config_routes.py](file://app/transport/api/payment_config_routes.py)
- [payment_option_service.py](file://app/accommodation/services/payment_option_service.py)
- [WALLET_SECURITY_ARCHITECTURE.md](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md)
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
This document provides detailed API documentation for event payment processing integration, focusing on the GET /api/<identifier>/payment-methods endpoint and the broader payment service architecture. It explains how available payment options are discovered based on event currency and configuration, how wallet integration works, how payment methods are validated, and how transactions are processed end-to-end. The guide also covers idempotency keys, retry mechanisms, webhook handling, error scenarios, security considerations including PCI compliance, sensitive data handling, and audit trail requirements.

## Project Structure
The payment-related functionality spans several modules:
- Events module exposes the payment method discovery endpoint and orchestrates ticket purchase flows.
- Wallet services provide payment method eligibility, balance checks, withdrawals, deposits, and idempotent transaction handling.
- Webhook processing ensures provider notifications are applied idempotently.
- Transport and accommodation modules expose related payment configuration endpoints and utilities.

```mermaid
graph TB
Client["Client App"] --> EventsAPI["Events API<br/>GET /api/<identifier>/payment-methods"]
EventsAPI --> EventPaymentService["EventPaymentService"]
EventPaymentService --> WalletService["WalletService"]
WalletService --> Ledger["Ledger Repository"]
WalletService --> Accounts["Account Repository"]
WalletService --> Transactions["Transaction Repository"]
Provider["External Providers"] --> WebhookProcessor["Webhook Processor"]
WebhookProcessor --> WalletService
```

**Diagram sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

**Section sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

## Core Components
- Events Payment Method Discovery Endpoint: Returns configured and eligible payment methods for an event based on currency and admin preferences.
- Event Payment Service: Orchestrates validation, payment routing (wallet or mobile money), capacity reservation, registration creation, and compensating refunds.
- Wallet Service: Provides per-method eligibility, KYC/PIN checks, balance verification, idempotent withdrawal/deposit, and analytics.
- Webhook Processor: Applies external provider notifications with idempotency protection and status reconciliation.

Key responsibilities:
- Discover available methods: filter by enabled/active, currency support, event acceptance, and settlement timing.
- Validate user readiness: wallet account status, KYC, PIN, linked phone or card identity.
- Process payments: debit wallet or initiate mobile money deposit; record audit entries.
- Ensure consistency: reserve capacity before payment, create registrations after success, compensate on failure.
- Handle retries and webhooks: deduplicate via client_request_id/provider_reference and update statuses safely.

**Section sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

## Architecture Overview
The payment flow integrates events, wallet, and external providers through a clear separation of concerns:
- Events API resolves the event and delegates to EventPaymentService for method discovery and purchase orchestration.
- EventPaymentService validates inputs, checks event preferences, selects payment method, and coordinates with WalletService or MobileMoneyService.
- WalletService enforces idempotency, performs ledger operations, and records comprehensive audit trails.
- External provider webhooks are reconciled by WebhookProcessor using idempotency keys tied to original transactions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant EventsAPI as "Events API"
participant EPS as "EventPaymentService"
participant WS as "WalletService"
participant MM as "MobileMoneyService"
participant DB as "Database"
participant Prov as "Provider"
Client->>EventsAPI : GET /api/<identifier>/payment-methods
EventsAPI->>EPS : get_available_payment_methods(currency, event_id)
EPS->>DB : Query PaymentMethodConfig + EventPaymentPreference
DB-->>EPS : Configured methods + accepted list
EPS-->>EventsAPI : Methods with availability flags
EventsAPI-->>Client : {success, payment_methods, currency}
Client->>EventsAPI : POST register(event, tickets, method)
EventsAPI->>EPS : process_ticket_purchase(...)
alt Wallet
EPS->>WS : withdraw(account, amount, client_request_id)
WS->>DB : Idempotency check + ledger debit
WS-->>EPS : success/failure
else Mobile Money
EPS->>MM : process_deposit(user, amount, currency, phone)
MM-->>EPS : success/failure
end
EPS->>DB : Reserve capacity + create registrations
EPS-->>EventsAPI : Result with references
EventsAPI-->>Client : Registration + payment reference
```

**Diagram sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)

## Detailed Component Analysis

### GET /api/<identifier>/payment-methods
Purpose:
- Retrieve available payment options for an event based on event currency and configuration.

Behavior:
- Resolves the event by identifier.
- Delegates to EventPaymentService.get_available_payment_methods with event currency and event ID.
- Returns a structured payload including payment methods, their availability, and the event currency.

Response shape:
- success: boolean
- payment_methods: array of method descriptors
- currency: event currency code

Method descriptor fields include:
- id: method identifier
- name: display name
- description: human-readable description
- icon: visual indicator
- available: whether the method is usable
- min_amount/max_amount: limits
- transaction_fee: fee calculation baseline
- operator/country/requires_phone: for mobile money
- disabled_reason: explanation when not available

Eligibility logic:
- Filters configured methods by enabled/active and currency support.
- Honors event-level accepted methods.
- Adds fallback card entry marked unavailable.

```mermaid
flowchart TD
Start(["Request GET /api/<identifier>/payment-methods"]) --> Resolve["Resolve event by identifier"]
Resolve --> HasEvent{"Event found?"}
HasEvent --> |No| NotFound["Return 404"]
HasEvent --> |Yes| CallService["Call EventPaymentService.get_available_payment_methods"]
CallService --> FilterMethods["Filter by enabled/active + currency + event preferences"]
FilterMethods --> BuildDescriptors["Build method descriptors with fees and metadata"]
BuildDescriptors --> Return["Return {success, payment_methods, currency}"]
```

**Diagram sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)

Practical example:
- Request: GET /api/my-event-slug/payment-methods
- Response includes methods like wallet, mobile money operators, and a placeholder card option with availability and fee details.

Security and access:
- Requires authentication via login_required decorator.

Error scenarios:
- Event not found returns 404.
- Disabled or unsupported methods include disabled_reason explaining why they cannot be used.

**Section sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)

### Payment Service Architecture
Responsibilities:
- Validate event and ticket type.
- Enforce registration gates and duplicate checks.
- Calculate total price and determine free vs paid purchases.
- Validate selected payment method against event preferences and platform configuration.
- Route to wallet or mobile money processing.
- Reserve capacity atomically before creating registrations.
- Create registrations and commit changes.
- Compensate with refunds on failures.

Wallet integration:
- Checks wallet account existence and balance.
- Records audit entries for pending, failed, and completed states.
- Uses client_request_id for idempotent withdrawal.

Mobile money integration:
- Maps currency to country.
- Delegates deposit to MobileMoneyService.
- Returns provider reference on success.

Refund handling:
- Issues compensating deposit to restore funds when registration fails.
- Records refund audit entries.

```mermaid
classDiagram
class EventPaymentService {
+process_ticket_purchase(...)
-_process_wallet_payment(...)
-_process_mobile_money_payment(...)
-_refund_payment(...)
-_create_registrations(...)
-_create_single_registration(...)
+get_available_payment_methods(...)
}
class WalletService {
+withdraw(...)
+deposit(...)
+get_user_payment_method_status(...)
}
class MobileMoneyService {
+process_deposit(...)
}
EventPaymentService --> WalletService : "uses"
EventPaymentService --> MobileMoneyService : "uses"
```

**Diagram sources**
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)

**Section sources**
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)

### Wallet Service and Payment Method Validation
Capabilities:
- Returns all configured payment methods with per-method eligibility status.
- Validates wallet account activity, KYC, PIN, and balance sufficiency.
- Checks mobile money provider linkage via PaymentIdentity.
- Supports card provider linkage via PaymentIdentity.
- Sorts results with default first and labels alphabetically.

Eligibility outcomes:
- ready: method can be used immediately.
- needs_setup: missing prerequisites (e.g., wallet account, provider link).
- needs_kyc: KYC verification required.
- needs_pin: transaction PIN required.
- low_balance: insufficient funds for the requested amount.
- unavailable: not supported for currency or settlement timing.

```mermaid
flowchart TD
Start(["get_user_payment_method_status"]) --> LoadConfigs["Load enabled+active configs"]
LoadConfigs --> CheckCurrency{"Supports currency?"}
CheckCurrency --> |No| MarkUnavailable["Mark unavailable"]
CheckCurrency --> |Yes| CheckTiming{"Allowed timing?"}
CheckTiming --> |No| MarkUnavailable
CheckTiming --> |Yes| EvaluateMethod{"Method type"}
EvaluateMethod --> |wallet| WalletChecks["Check account active, KYC, PIN, balance"]
EvaluateMethod --> |cash| ReadyCash["Ready (default)"]
EvaluateMethod --> |mobile_money| MomoChecks["Check linked Phone identity"]
EvaluateMethod --> |card| CardChecks["Check saved merchant code identity"]
WalletChecks --> BuildResult["Build result dict"]
MomoChecks --> BuildResult
CardChecks --> BuildResult
ReadyCash --> BuildResult
BuildResult --> Sort["Sort default first + label"]
Sort --> Return(["Return results"])
```

**Diagram sources**
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)

**Section sources**
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)

### Transaction Processing and Idempotency
Idempotency:
- Deposit, withdraw, and transfer operations require an idempotency key extracted from headers or request body.
- The system looks up existing transactions under row locks before performing money movement.
- If a completed transaction exists with matching terms, it returns success without re-debiting.
- A reused key attempting to change payer, recipient, or invoice terms is rejected.
- Pending/failed/cancelled transactions block posting new ledger entries for the same key.

Retry mechanisms:
- Webhook processor queries queued or retriable failed events with skip_locked to avoid concurrent processing.
- Duplicate provider references are skipped if the corresponding transaction is already completed.
- Backoff and retry counts are managed at the task level.

Audit trail:
- Financial transactions are recorded with status transitions, balances before/after, IP/user agent, and metadata.
- Refunds are logged with reasons and references.

```mermaid
sequenceDiagram
participant Client as "Client"
participant WS as "WalletService"
participant TX as "TransactionRepository"
participant LED as "LedgerRepository"
participant AUD as "AuditService"
Client->>WS : withdraw(account, amount, client_request_id)
WS->>TX : get_or_create(client_request_id, terms)
TX-->>WS : existing or new tx
alt Existing completed
WS-->>Client : success (already_processed)
else New or non-completed
WS->>LED : debit account
WS->>AUD : record pending/completed/failed
WS-->>Client : success with transaction_id
end
```

**Diagram sources**
- [WALLET_SECURITY_ARCHITECTURE.md:54-61](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md#L54-L61)
- [wallet_service.py:1260-1285](file://app/wallet/services/wallet_service.py#L1260-L1285)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

**Section sources**
- [WALLET_SECURITY_ARCHITECTURE.md:54-61](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md#L54-L61)
- [wallet_service.py:1260-1285](file://app/wallet/services/wallet_service.py#L1260-L1285)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

### Error Scenarios
Common errors and handling:
- Insufficient funds: wallet balance below amount returns failure with specific message.
- Payment method unavailability: method disabled, inactive, unsupported currency, or not accepted by event preference.
- Transaction failures: provider errors or ledger issues result in failed audit entries and compensation where applicable.
- Capacity exhaustion: reserved seats released and refunds issued for wallet payments.
- Registration failure: compensating refund attempted; critical cases escalate to support.

Operational guidance:
- Surface disabled_reason to clients so UI can guide users to fix prerequisites.
- Use client_request_id to prevent duplicate charges on retries.
- Log detailed audit entries for troubleshooting and compliance.

**Section sources**
- [payment_service.py:169-276](file://app/events/payment_service.py#L169-L276)
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [payment_service.py:627-680](file://app/events/payment_service.py#L627-L680)

### Security Measures
PCI compliance considerations:
- Sensitive card data should not be stored or transmitted by this service; card payments are currently marked unavailable and routed via external providers.
- Use tokenized provider integrations and ensure webhooks validate signatures and amounts.

Sensitive data handling:
- Avoid logging full identifiers; use masked values and references.
- Store only necessary metadata; keep PII out of audit logs unless required and protected.

Audit trail requirements:
- Record transaction lifecycle with status, balances, timestamps, and context.
- Include reason codes for refunds and failures.
- Maintain immutable records for financial reconciliation.

**Section sources**
- [payment_service.py:328-451](file://app/events/payment_service.py#L328-L451)
- [WALLET_SECURITY_ARCHITECTURE.md:54-61](file://docs/architecture/WALLET_SECURITY_ARCHITECTURE.md#L54-L61)

## Dependency Analysis
Inter-module dependencies:
- Events routes depend on EventPaymentService for method discovery and purchase orchestration.
- EventPaymentService depends on WalletService and MobileMoneyService for payment execution.
- WalletService depends on repositories for accounts, ledgers, and transactions, plus AuditService for compliance.
- WebhookProcessor depends on TransactionModel and WalletService for reconciliation.

Cross-cutting concerns:
- Authentication and authorization enforced at route boundaries.
- Idempotency enforced at service and repository layers.
- Audit logging across payment and refund paths.

```mermaid
graph LR
EventsRoutes["Events Routes"] --> EPS["EventPaymentService"]
EPS --> WS["WalletService"]
EPS --> MM["MobileMoneyService"]
WS --> Repos["Repositories (Accounts/Ledger/Transactions)"]
WS --> Audit["AuditService"]
WebhookProc["WebhookProcessor"] --> WS
WebhookProc --> Txn["TransactionModel"]
```

**Diagram sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

**Section sources**
- [routes.py:639-656](file://app/events/routes.py#L639-L656)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [wallet_service.py:1852-2088](file://app/wallet/services/wallet_service.py#L1852-L2088)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

## Performance Considerations
- Prefer method discovery caching for frequently accessed events to reduce repeated config queries.
- Use batched ledger reads where possible during method eligibility evaluation.
- Ensure database indexes exist on client_request_id and provider_reference for fast idempotency checks.
- Limit heavy computations in hot paths; defer non-critical metadata generation.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Diagnosing common issues:
- Insufficient funds: verify wallet balance and KYC/PIN status; guide users to top-up.
- Method unavailable: check disabled_reason and event preferences; confirm currency support and provider linkage.
- Duplicate charges: ensure client_request_id is unique per intent; inspect transaction history for duplicates.
- Webhook delays: review webhook queue status and retry counts; confirm provider_reference matches client_request_id.

Operational steps:
- Inspect audit entries for transaction lifecycle and error messages.
- Validate that idempotency keys are propagated from client to service layer.
- Confirm webhook endpoints are reachable and signatures verified.

**Section sources**
- [payment_service.py:169-276](file://app/events/payment_service.py#L169-L276)
- [webhook_processor.py:412-444](file://app/tasks/webhook_processor.py#L412-L444)

## Conclusion
The event payment integration provides a robust, auditable, and idempotent payment flow. The GET /api/<identifier>/payment-methods endpoint surfaces accurate, configuration-driven options, while the EventPaymentService and WalletService coordinate secure transactions with strong safeguards against duplicates and inconsistencies. Proper error handling, audit trails, and webhook reconciliation ensure reliability and compliance. Clients should always supply idempotency keys, handle disabled reasons gracefully, and reconcile provider webhooks using provider references.