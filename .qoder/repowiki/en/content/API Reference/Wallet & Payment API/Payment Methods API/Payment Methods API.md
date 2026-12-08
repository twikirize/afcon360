# Payment Methods API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/wallet/routes.py)
- [flutterwave.py](file://app/wallet/payments/flutterwave.py)
- [paystack.py](file://app/wallet/payments/paystack.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [provider_config_resolver.py](file://app/wallet/services/provider_config_resolver.py)
- [config.py](file://app/wallet/models/config.py)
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
This document provides comprehensive API documentation for payment method integration endpoints covering mobile money processing, card payments, bank transfers, and multi-currency support. It includes parameter specifications for payment provider configuration, merchant onboarding, webhook handling, settlement processing, and gateway adapters for Paystack, Flutterwave, and mobile money operators. Practical client implementation examples are provided for payment initiation, status polling, and webhook processing. Security considerations include signature verification, idempotency, PCI-relevant data handling, and regulatory reporting via audit trails.

## Project Structure
The payment system is implemented under the wallet module with clear separation between routes (HTTP entry points), payment providers (adapters), services (orchestration), and models (configuration).

```mermaid
graph TB
subgraph "Wallet Routes"
R1["/wallet/deposit<br/>GET / POST"]
R2["/wallet/webhook/mobile_money<br/>POST"]
R3["/wallet/webhook/flutterwave<br/>POST"]
R4["/wallet/deposit/flutterwave/callback<br/>GET"]
end
subgraph "Payment Providers"
P1["FlutterwaveService"]
P2["PaystackService"]
P3["MobileMoneyService"]
end
subgraph "Services"
S1["ProviderConfigResolver"]
S2["WalletService"]
end
subgraph "Models"
M1["PaymentProviderConfig"]
end
R1 --> P1
R1 --> P2
R1 --> P3
R2 --> P3
R3 --> P1
R4 --> P1
P1 --> S2
P2 --> S2
P3 --> S2
P1 --> S1
P2 --> S1
P3 --> S1
S1 --> M1
```

**Diagram sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [config.py:14-275](file://app/wallet/models/config.py#L14-L275)

**Section sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)
- [config.py:14-275](file://app/wallet/models/config.py#L14-L275)

## Core Components
- Wallet deposit routes handle form-based deposits, source validation, KYC limits, and routing to provider-specific flows.
- Provider services implement initiation, verification, and webhook handling for Flutterwave, Paystack, and Mobile Money operators.
- Configuration resolver centralizes provider credentials and capabilities from database-backed configuration with fallbacks.
- Audit and ledger integration ensure every financial action is recorded before crediting balances.

Key responsibilities:
- HTTP endpoints: validate inputs, enforce KYC limits, route by source, return user-facing results or redirect URLs.
- Provider adapters: call external APIs, verify signatures, reconcile amounts/currencies, update audit records, and credit wallets only after confirmation.
- Configuration: encrypted storage of keys, supported methods, base URLs, and environment toggles.

**Section sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [config.py:14-275](file://app/wallet/models/config.py#L14-L275)

## Architecture Overview
The architecture follows a layered approach:
- Routes layer validates requests and delegates to provider services.
- Provider services encapsulate external integrations and ensure safe ordering of audit, provider calls, and ledger updates.
- Configuration resolver supplies provider settings and capability metadata.
- Ledger and audit subsystems record all financial events and provide reconciliation hooks.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant WalletRoutes as "Wallet Routes"
participant Provider as "Provider Service"
participant Gateway as "External Provider API"
participant WalletSvc as "WalletService"
participant Audit as "AuditService"
Client->>WalletRoutes : POST /wallet/deposit
WalletRoutes->>WalletRoutes : Validate amount, currency, source, KYC limits
WalletRoutes->>Provider : initiate_deposit(...)
Provider->>Audit : Create pending audit record
Provider->>Gateway : Initiate checkout/push
Gateway-->>Provider : Authorization URL / Push request ID
Provider-->>WalletRoutes : {status : pending, reference, authorization_url}
WalletRoutes-->>Client : Redirect to authorization_url or show pending message
Note over Client,Gateway : User completes payment on provider side
Client->>WalletRoutes : GET /wallet/deposit/flutterwave/callback?tx_ref=...
WalletRoutes->>Provider : verify_and_credit(reference)
Provider->>Gateway : Verify transaction by reference
Gateway-->>Provider : Confirmed status + amount/currency
Provider->>WalletSvc : deposit(account_id, amount, currency, client_request_id, ...)
WalletSvc-->>Provider : success
Provider->>Audit : Update audit to completed
Provider-->>WalletRoutes : {success : true, account_id}
WalletRoutes-->>Client : Redirect to dashboard with success flash
```

**Diagram sources**
- [routes.py:893-986](file://app/wallet/routes.py#L893-L986)
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)

## Detailed Component Analysis

### Deposit Endpoints
- GET /wallet/deposit
  - Purpose: Render deposit form with available methods and KYC limits.
  - Authentication: Required.
  - Response: HTML page with methods derived from configured payment methods.
- POST /wallet/deposit
  - Purpose: Process deposit request based on selected source (mobile_money, flutterwave, agent).
  - Parameters:
    - amount: Decimal string; must be greater than zero.
    - currency: ISO code; validated against supported currencies.
    - source: One of mobile_money, flutterwave, agent.
    - phone_number: Required when source is mobile_money.
    - operator: Optional; defaults per currency-country mapping.
    - payment_method: For Flutterwave; e.g., mobilemoney, card, bank_transfer.
    - source_of_funds: Required for large deposits above threshold.
  - Behavior:
    - Enforces KYC limits and source-of-funds declaration.
    - Routes to Mobile Money or Flutterwave service initiation.
    - Returns redirect to provider authorization URL or success flash.
  - Error handling:
    - Invalid amount, missing required fields, unsupported source, limit exceeded.
    - Errors logged and flashed back to deposit page.

**Section sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)

### Webhooks and Callbacks
- POST /wallet/webhook/mobile_money
  - Purpose: Receive mobile money provider webhook and credit wallet.
  - Signature validation: HMAC-SHA256 using operator/country-specific secret header.
  - Processing:
    - Resolve pending intent by reference.
    - Trust amount/currency from intent; call WalletService.deposit with system_initiated=True.
    - Mark intent completed; update audit.
  - Response: JSON result with success/failure and error details.
- POST /wallet/webhook/flutterwave
  - Purpose: Receive Flutterwave webhook and verify/credit deposit.
  - Signature validation: Compare header verif-hash with configured hash.
  - Processing:
    - Extract tx_ref; call FlutterwaveService.verify_and_credit(reference).
    - Verifies provider status, amount/currency match, then credits wallet.
  - Response: JSON result with success/failure.
- GET /wallet/deposit/flutterwave/callback
  - Purpose: Browser redirect back from Flutterwave checkout.
  - Processing:
    - Extract tx_ref; call FlutterwaveService.verify_and_credit(reference).
    - Flash success or warning; redirect to dashboard.

**Section sources**
- [routes.py:934-986](file://app/wallet/routes.py#L934-L986)
- [mobile_money.py:534-714](file://app/wallet/payments/mobile_money.py#L534-L714)
- [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)

### Provider Adapters

#### FlutterwaveAdapter
- Initiation:
  - Creates pending audit record.
  - Calls provider payments endpoint with tx_ref, amount, currency, payment_options, redirect_url.
  - Stores pending deposit intent with authorization_url and provider_reference.
  - Returns {status: pending, reference, authorization_url}.
- Verification and Credit:
  - Validates reference length; resolves intent.
  - Calls provider verify_by_reference; checks status successful.
  - Verifies amount/currency match intent.
  - Credits wallet via WalletService.deposit with system_initiated=True.
  - Updates audit to completed; marks intent completed.
- Webhook Handling:
  - Signature verification using HMAC-SHA256.
  - Processes charge.completed and transfer.completed events.
  - Credits wallet for successful charges; marks payouts completed.

```mermaid
flowchart TD
Start(["Initiate Flutterwave Deposit"]) --> AuditPending["Create Pending Audit Record"]
AuditPending --> CallProvider["Call Provider Payments Endpoint"]
CallProvider --> ProviderSuccess{"Provider Success?"}
ProviderSuccess --> |No| AuditFailed["Update Audit Failed"]
AuditFailed --> ReturnFail["Return Failure"]
ProviderSuccess --> |Yes| StoreIntent["Store Pending Deposit Intent"]
StoreIntent --> ReturnPending["Return Pending with Authorization URL"]
ReturnPending --> WebhookOrCallback["Webhook or Callback"]
WebhookOrCallback --> VerifyRef["Verify Reference with Provider"]
VerifyRef --> AmountCheck{"Amount/Currency Match?"}
AmountCheck --> |No| MarkFailed["Mark Intent Failed"]
AmountCheck --> |Yes| CreditWallet["Credit Wallet via WalletService.deposit"]
CreditWallet --> UpdateAudit["Update Audit Completed"]
UpdateAudit --> CompleteIntent["Mark Intent Completed"]
CompleteIntent --> ReturnSuccess["Return Success"]
```

**Diagram sources**
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)

**Section sources**
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)

#### PaystackAdapter
- Initiation:
  - Creates pending audit record.
  - Calls Paystack initialize transaction with email, amount in smallest unit, currency, reference.
  - Returns authorization_url and access_code; does not credit immediately.
- Verification:
  - Calls Paystack verify endpoint; if success, extracts amount/currency and user_id from metadata.
  - Credits wallet via WalletService.deposit with idempotency key.
  - Updates audit to completed.
- Webhook Handling:
  - Verifies signature using HMAC-SHA512.
  - On charge.success, extracts reference, amount, currency, user_id; credits wallet.
  - Logs security event and returns success.

**Section sources**
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)

#### MobileMoneyAdapter
- Initiation:
  - Creates pending audit record.
  - Sends operator-specific push (MTN Uganda/Airtel Uganda/Safaricom Kenya/MTN Nigeria/Airtel Nigeria).
  - Stores pending deposit intent with operator, country, phone_number, provider_reference.
  - Returns {status: pending, reference, provider_reference}.
- Webhook Verification:
  - Validates signature using HMAC-SHA256 with operator/country-specific secret.
  - Resolves intent; trusts amount/currency from intent.
  - Credits wallet via WalletService.deposit with system_initiated=True.
  - Marks intent completed; updates audit.

**Section sources**
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)

### Multi-Currency Support
- Currency derivation:
  - Home currency resolved at wallet creation; explicit choice overrides profile default.
  - Deposit forms accept currency; mobile money maps currency to country/operator defaults.
- Provider capabilities:
  - Supported currencies and methods stored in provider config JSON.
  - Resolver exposes supported_methods and supported_currencies for UI and routing.

**Section sources**
- [routes.py:40-62](file://app/wallet/routes.py#L40-L62)
- [config.py:207-275](file://app/wallet/models/config.py#L207-L275)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)

### Payment Provider Configuration
- Encrypted storage:
  - Secret/public/encryption keys stored encrypted at rest.
  - Config includes base_url, supported_countries, supported_methods, webhook_url, webhook_secret.
- Resolution:
  - Database-backed active config with kill switch and environment toggle.
  - Fallback to app config for pre-migration compatibility.
- Defaults:
  - Seed defaults for Flutterwave, Paystack, MTN Mobile Money, Airtel Money.

**Section sources**
- [config.py:14-275](file://app/wallet/models/config.py#L14-L275)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)

### Settlement and Reconciliation
- Settlement flow:
  - Deposits credited only after provider confirmation (webhook or callback).
  - Intent lifecycle ensures idempotent credits; duplicate callbacks ignored.
- Reconciliation:
  - Audit records capture balance snapshots before/after.
  - Critical failures log security events requiring manual reconciliation.

**Section sources**
- [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)
- [mobile_money.py:557-714](file://app/wallet/payments/mobile_money.py#L557-L714)

## Dependency Analysis
```mermaid
classDiagram
class WalletRoutes {
+deposit_page()
+deposit_form()
+mobile_money_deposit_webhook()
+flutterwave_deposit_webhook()
+flutterwave_deposit_callback()
}
class FlutterwaveService {
+initiate_deposit(...)
+verify_and_credit(...)
+handle_webhook(...)
}
class PaystackService {
+process_deposit(...)
+verify_payment(...)
+handle_webhook(...)
}
class MobileMoneyService {
+initiate_deposit(...)
+verify_webhook(...)
}
class ProviderConfigResolver {
+get(provider)
+is_provider_available(provider)
+get_provider_status()
}
class PaymentProviderConfig {
+secret_key
+public_key
+encryption_key
+config_json
+webhook_url
+webhook_secret
}
WalletRoutes --> FlutterwaveService : "delegates"
WalletRoutes --> PaystackService : "delegates"
WalletRoutes --> MobileMoneyService : "delegates"
FlutterwaveService --> ProviderConfigResolver : "reads config"
PaystackService --> ProviderConfigResolver : "reads config"
MobileMoneyService --> ProviderConfigResolver : "reads config"
ProviderConfigResolver --> PaymentProviderConfig : "queries DB"
```

**Diagram sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [config.py:14-275](file://app/wallet/models/config.py#L14-L275)

**Section sources**
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)

## Performance Considerations
- Use Redis caching for transaction metadata where applicable to reduce provider calls.
- Prefer webhooks over polling for finality; implement retry logic for transient failures.
- Validate inputs early to avoid unnecessary provider calls.
- Ensure timeouts and retries are bounded; log response times for monitoring.
- Avoid blocking transactions with heavy I/O; use async tasks for notifications and post-commit hooks.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid webhook signature:
  - Ensure correct header and secret configuration; recompute HMAC-SHA256/HMAC-SHA512 as required.
- Duplicate credits:
  - Rely on idempotency keys and intent lifecycle; check already_processed flag.
- Amount/currency mismatch:
  - Verify provider response against intent; mark failed and alert for reconciliation.
- Provider outage:
  - Log errors; surface user-friendly messages; implement retry/backoff; monitor dead-lettered webhooks.
- KYC limit exceeded:
  - Enforce limits before provider calls; display clear reasons to users.

**Section sources**
- [mobile_money.py:534-714](file://app/wallet/payments/mobile_money.py#L534-L714)
- [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)
- [routes.py:740-986](file://app/wallet/routes.py#L740-L986)

## Conclusion
The payment methods API provides secure, auditable, and extensible integration with multiple providers across Africa. It enforces strong validation, signature verification, idempotency, and regulatory reporting. The layered architecture separates concerns between routes, adapters, services, and configuration, enabling reliable settlement and reconciliation workflows.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Implementation Examples

- Payment Initiation (Flutterwave)
  - Steps:
    - POST /wallet/deposit with source=flutterwave, amount, currency, payment_method.
    - Receive {status: pending, authorization_url}.
    - Redirect user to authorization_url.
  - References:
    - [routes.py:893-913](file://app/wallet/routes.py#L893-L913)
    - [flutterwave.py:245-366](file://app/wallet/payments/flutterwave.py#L245-L366)

- Status Polling (Flutterwave)
  - Steps:
    - After redirect, GET /wallet/deposit/flutterwave/callback?tx_ref=...
    - Server verifies and credits; returns success/failure.
  - References:
    - [routes.py:976-986](file://app/wallet/routes.py#L976-L986)
    - [flutterwave.py:367-508](file://app/wallet/payments/flutterwave.py#L367-L508)

- Webhook Processing (Mobile Money)
  - Steps:
    - Configure operator/country webhook secret.
    - Receive POST /wallet/webhook/mobile_money with payload and signature header.
    - Validate signature; resolve intent; credit wallet; update audit.
  - References:
    - [routes.py:944-953](file://app/wallet/routes.py#L944-L953)
    - [mobile_money.py:534-714](file://app/wallet/payments/mobile_money.py#L534-L714)

- Card Payments (Paystack)
  - Steps:
    - POST /wallet/deposit with source=flutterwave and payment_method=card (or use Paystack adapter directly).
    - Receive authorization_url; complete on provider side.
    - Verify via webhook or callback; credit wallet.
  - References:
    - [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)

- Bank Transfers
  - Steps:
    - Use provider-specific bank_transfer channel/method.
    - Follow same initiation/verification pattern; credit upon confirmation.
  - References:
    - [flutterwave.py:160-205](file://app/wallet/payments/flutterwave.py#L160-L205)
    - [paystack.py:498-523](file://app/wallet/payments/paystack.py#L498-L523)

### Security Considerations
- PCI Compliance:
  - Do not store raw card numbers; rely on provider-hosted checkout.
  - Use tokenization and provider references for reconciliation.
- Data Encryption:
  - Encrypt sensitive keys at rest; validate webhook signatures securely.
- Regulatory Reporting:
  - Capture audit records with balance snapshots and metadata.
  - Flag critical reconciliations and enable admin review.

[No sources needed since this section provides general guidance]