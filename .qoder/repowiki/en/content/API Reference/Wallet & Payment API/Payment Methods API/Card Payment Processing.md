# Card Payment Processing

<cite>
**Referenced Files in This Document**
- [flutterwave.py](file://app/wallet/payments/flutterwave.py)
- [paystack.py](file://app/wallet/payments/paystack.py)
- [visa.py](file://app/wallet/payments/visa.py)
- [settings.py](file://app/owner/routes/settings.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [routes.py](file://app/wallet/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [payment_system_documentation.md](file://docs/payment_system_documentation.md)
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
This document provides comprehensive API documentation for card payment processing through Flutterwave and Paystack integrations, with additional coverage of Visa Direct 3D Secure flows. It covers HTTP methods, URL patterns, request/response schemas, card tokenization guidance, 3D Secure authentication, merchant configuration, settlement processing, error handling, chargeback management considerations, and PCI compliance requirements. Practical client implementation examples show card payment initiation, authentication flows, and webhook processing for multi-currency support across African markets.

## Project Structure
The card payment functionality is implemented as gateway adapters under the wallet payments module. Each adapter encapsulates provider-specific logic, audit logging, and integration with the internal WalletService for ledger updates. Webhook endpoints and owner settings expose configuration and callback handling.

```mermaid
graph TB
Client["Client App<br/>Web/Mobile"] --> Routes["Wallet Routes"]
Routes --> FW["FlutterwaveService"]
Routes --> PS["PaystackService"]
Routes --> VS["VisaService"]
FW --> ProviderFW["Flutterwave API"]
PS --> ProviderPS["Paystack API"]
VS --> ProviderVS["Visa Direct API"]
FW --> Wallet["WalletService"]
PS --> Wallet
VS --> Wallet
Webhooks["Webhook Endpoints"] --> PS
Webhooks --> FW
Settings["Owner Settings"] --> FW
Settings --> PS
```

**Diagram sources**
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [paystack.py:1-443](file://app/wallet/payments/paystack.py#L1-L443)
- [visa.py:1-519](file://app/wallet/payments/visa.py#L1-L519)
- [webhooks.py:124-140](file://app/wallet/api/webhooks.py#L124-L140)
- [routes.py:896-980](file://app/wallet/routes.py#L896-L980)
- [settings.py:80-191](file://app/owner/routes/settings.py#L80-L191)

**Section sources**
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [paystack.py:1-443](file://app/wallet/payments/paystack.py#L1-L443)
- [visa.py:1-519](file://app/wallet/payments/visa.py#L1-L519)
- [settings.py:80-191](file://app/owner/routes/settings.py#L80-L191)
- [webhooks.py:124-140](file://app/wallet/api/webhooks.py#L124-L140)
- [routes.py:896-980](file://app/wallet/routes.py#L896-L980)

## Core Components
- FlutterwaveService: Initiates deposits via redirect checkout, verifies provider status, validates amount/currency, credits wallet idempotently, and maintains a complete audit trail.
- PaystackService: Initializes transactions, returns authorization URLs, verifies payments, handles webhooks with signature verification, and updates balances upon confirmation.
- VisaService: Processes card payments, supports 3D Secure redirects and verification, handles webhooks, and includes refund capability.

Key responsibilities:
- Create pending audit records before calling providers.
- Call provider APIs with correct headers and payloads.
- Update audit records on success/failure.
- Credit wallets only after provider confirmation.
- Enforce idempotency to prevent duplicate credits.
- Validate amounts and currencies against provider responses.

**Section sources**
- [flutterwave.py:14-508](file://app/wallet/payments/flutterwave.py#L14-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [visa.py:24-519](file://app/wallet/payments/visa.py#L24-L519)

## Architecture Overview
The system follows a consistent flow:
1. Client initiates a deposit or payment.
2. Server creates a pending audit record.
3. Adapter calls the provider API (Flutterwave/Paystack/Visa).
4. On success, adapter credits the wallet via WalletService.
5. Audit records are updated with completion details.
6. Webhooks verify and finalize asynchronous payments.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Wallet Routes"
participant Adapter as "Gateway Adapter"
participant Provider as "Provider API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>Routes : "Initiate deposit/payment"
Routes->>Adapter : "process_deposit/initiate_deposit"
Adapter->>Audit : "Create pending financial audit"
Adapter->>Provider : "POST /payments or /transaction/initialize"
Provider-->>Adapter : "Authorization URL or approval"
Adapter->>Wallet : "deposit(...) after confirmation"
Wallet-->>Adapter : "Ledger credit result"
Adapter->>Audit : "Update financial audit completed"
Adapter-->>Routes : "Result with transaction_id"
Routes-->>Client : "Response with status and references"
```

**Diagram sources**
- [flutterwave.py:29-203](file://app/wallet/payments/flutterwave.py#L29-L203)
- [paystack.py:33-242](file://app/wallet/payments/paystack.py#L33-L242)
- [visa.py:32-252](file://app/wallet/payments/visa.py#L32-L252)

## Detailed Component Analysis

### Flutterwave Card Payments
- HTTP Methods and URLs:
  - POST {FLUTTERWAVE_BASE_URL}/payments
  - GET {FLUTTERWAVE_BASE_URL}/transactions/verify_by_reference?tx_ref={reference}
- Request Schemas:
  - Initiate deposit payload includes tx_ref, amount, currency, payment_options, redirect_url, customer.id, meta.source/account_id.
  - Verification uses tx_ref reference.
- Response Schemas:
  - Initiation returns success, status, reference, authorization_url, provider_reference, audit_transaction_id.
  - Verification returns success, status, reference, account_id, already_processed flag.
- Parameters:
  - user_id, amount, currency, payment_method, redirect_url, idempotency_key/reference.
- Error Handling:
  - Provider failures update audit as failed and return requires_retry.
  - Amount/currency mismatch marks intent failed and returns error.
  - Critical reconciliation alerts when provider charges but wallet update fails.
- Settlement Processing:
  - Credits wallet only after provider verification; uses idempotent client_request_id to prevent duplicates.
- Multi-Currency Support:
  - Validates provider currency against intent currency; supports NGN, GHS, KES, UGX, ZAR, USD.

```mermaid
flowchart TD
Start(["Initiate Deposit"]) --> CreateIntent["Create Pending Intent & Audit"]
CreateIntent --> CallProvider["POST /payments"]
CallProvider --> ProviderOK{"Provider Success?"}
ProviderOK --> |No| FailAudit["Mark Audit Failed"] --> ReturnFail["Return Failure"]
ProviderOK --> |Yes| SaveIntent["Save Deposit Intent"]
SaveIntent --> Redirect["Return Authorization URL"]
Redirect --> Verify["Verify by Reference"]
Verify --> Match{"Amount/Currency Match?"}
Match --> |No| MarkFailed["Mark Intent Failed"] --> ReturnMismatch["Return Mismatch Error"]
Match --> |Yes| Credit["Credit Wallet Idempotently"]
Credit --> Complete["Mark Intent Completed & Audit Completed"]
Complete --> ReturnSuccess["Return Success"]
```

**Diagram sources**
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)

**Section sources**
- [flutterwave.py:14-508](file://app/wallet/payments/flutterwave.py#L14-L508)

### Paystack Card Payments
- HTTP Methods and URLs:
  - POST {PAYSTACK_BASE_URL}/transaction/initialize
  - GET {PAYSTACK_BASE_URL}/transaction/verify/{reference}
  - Webhook endpoint: app/wallet/api/webhooks.py paystack_webhook()
- Request Schemas:
  - Initialize payload includes email, amount (smallest unit), currency, reference, metadata.user_id/transaction_id/client_metadata.
  - Verification uses reference.
- Response Schemas:
  - Initialization returns status, transaction_id, provider_reference, authorization_url, access_code, amount, currency.
  - Verification returns status, transaction_id, amount, currency, provider_reference.
- Parameters:
  - user_id, amount, currency, email, idempotency_key, metadata.
- Error Handling:
  - Provider failures update audit as failed and return requires_retry.
  - Webhook signature verification rejects invalid signatures.
  - Missing user_id in webhook returns error.
- Settlement Processing:
  - Balance updated via webhook or verification after confirmation; idempotent via reference.
- Multi-Currency Support:
  - Converts amounts to smallest units per currency (NGN/GHS/USD/KES/ZAR).

```mermaid
sequenceDiagram
participant Client as "Client"
participant Adapter as "PaystackService"
participant Provider as "Paystack API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>Adapter : "process_deposit(user_id, amount, currency, email)"
Adapter->>Audit : "Create pending financial audit"
Adapter->>Provider : "POST /transaction/initialize"
Provider-->>Adapter : "authorization_url, access_code"
Adapter-->>Client : "Redirect to authorization_url"
Note over Client,Provider : "User completes 3DS on provider page"
Client->>Adapter : "verify_payment(reference)"
Adapter->>Provider : "GET /transaction/verify/{reference}"
Provider-->>Adapter : "Payment data"
Adapter->>Wallet : "deposit(..., idempotency_key=reference)"
Adapter->>Audit : "Update financial audit completed"
Adapter-->>Client : "Success with transaction_id"
```

**Diagram sources**
- [paystack.py:33-242](file://app/wallet/payments/paystack.py#L33-L242)
- [paystack.py:244-357](file://app/wallet/payments/paystack.py#L244-L357)

**Section sources**
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [webhooks.py:124-140](file://app/wallet/api/webhooks.py#L124-L140)

### Visa Direct 3D Secure Payments
- HTTP Methods and URLs:
  - POST {VISA_DIRECT_BASE_URL}/payments
  - POST {VISA_DIRECT_BASE_URL}/payments/3ds/verify
  - POST {VISA_DIRECT_BASE_URL}/refunds
- Request Schemas:
  - Payment payload includes merchant_id, transaction_id, amount.currency/value, payment_method.card.*, billing_address, customer.*, return_url, webhook_url, 3ds_required.
  - 3DS verification payload includes transaction_id, pa_res, md.
- Response Schemas:
  - Payment may require 3DS redirect; returns requires_3ds, redirect_url, provider_reference.
  - 3DS verification returns success or error message.
- Parameters:
  - user_id, amount, currency, card_data, billing_address, idempotency_key.
- Error Handling:
  - Provider errors update audit as failed.
  - 3DS verification failures return detailed error messages.
- Settlement Processing:
  - Credits wallet after successful 3DS verification or webhook confirmation.
- Refund Capability:
  - Refund endpoint processes approvals and logs outcomes.

```mermaid
flowchart TD
Init(["Initiate Visa Payment"]) --> CallAPI["POST /payments"]
CallAPI --> Requires3DS{"3DS Required?"}
Requires3DS --> |Yes| Redirect["Redirect to 3DS URL"]
Redirect --> Verify3DS["POST /payments/3ds/verify"]
Verify3DS --> Success{"Verification Success?"}
Success --> |Yes| Credit["Credit Wallet"]
Credit --> Complete["Update Audit Completed"]
Complete --> Done(["Done"])
Success --> |No| Fail["Return Error"]
Requires3DS --> |No| ImmediateCredit["Immediate Credit if Approved"]
ImmediateCredit --> Complete
```

**Diagram sources**
- [visa.py:32-252](file://app/wallet/payments/visa.py#L32-L252)
- [visa.py:254-346](file://app/wallet/payments/visa.py#L254-L346)

**Section sources**
- [visa.py:24-519](file://app/wallet/payments/visa.py#L24-L519)

### Merchant Configuration
- Owner settings expose public keys, environments, aggregator IDs, secret keys, webhook URLs, and fee structures for Flutterwave and Paystack.
- Configuration keys include FLUTTERWAVE_PUBLIC_KEY, FLUTTERWAVE_SECRET_KEY, FLUTTERWAVE_ENVIRONMENT, PAYSTACK_PUBLIC_KEY, PAYSTACK_SECRET_KEY, PAYSTACK_ENVIRONMENT, and fee percentages.

**Section sources**
- [settings.py:80-191](file://app/owner/routes/settings.py#L80-L191)

### Webhook Processing
- Paystack webhook endpoint verifies signatures using HMAC-SHA512 and processes charge.success events to credit wallets.
- Flutterwave callbacks integrate with deposit intent verification and ledger crediting.

**Section sources**
- [paystack.py:359-443](file://app/wallet/payments/paystack.py#L359-L443)
- [webhooks.py:124-140](file://app/wallet/api/webhooks.py#L124-L140)
- [routes.py:896-980](file://app/wallet/routes.py#L896-L980)

## Dependency Analysis
- Gateway adapters depend on:
  - Flask current_app for configuration.
  - AuditService for financial and API call audits.
  - WalletService for balance queries and deposits.
  - Requests library for provider HTTP calls.
- External dependencies:
  - Flutterwave API base URL and secret key.
  - Paystack API base URL and secret key.
  - Visa Direct API base URL, merchant ID, and webhook secret.

```mermaid
graph LR
FW["FlutterwaveService"] --> Audit["AuditService"]
FW --> Wallet["WalletService"]
FW --> ProviderFW["Flutterwave API"]
PS["PaystackService"] --> Audit
PS --> Wallet
PS --> ProviderPS["Paystack API"]
VS["VisaService"] --> Audit
VS --> Wallet
VS --> ProviderVS["Visa Direct API"]
```

**Diagram sources**
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [paystack.py:1-443](file://app/wallet/payments/paystack.py#L1-L443)
- [visa.py:1-519](file://app/wallet/payments/visa.py#L1-L519)

**Section sources**
- [flutterwave.py:1-508](file://app/wallet/payments/flutterwave.py#L1-L508)
- [paystack.py:1-443](file://app/wallet/payments/paystack.py#L1-L443)
- [visa.py:1-519](file://app/wallet/payments/visa.py#L1-L519)

## Performance Considerations
- Use idempotency keys and provider references to prevent duplicate credits.
- Validate amounts and currencies early to avoid unnecessary wallet operations.
- Implement retries for transient provider failures with exponential backoff.
- Monitor response times and log them in audit records for performance analysis.
- Ensure webhook endpoints are fast and idempotent to handle high throughput.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Common issues:
  - Provider timeouts: Check network connectivity, API keys, and gateway status pages.
  - Transactions stuck in pending: Verify webhook accessibility, signature validation, and transaction logs.
  - Balance discrepancies: Review audit logs, reconcile with provider statements, and check for critical reconciliation alerts.
- Debugging:
  - Enable debug logging and inspect audit records for each step.
  - Use provider verification endpoints to confirm payment status.
  - Validate webhook signatures and ensure secrets are correctly configured.

**Section sources**
- [flutterwave.py:204-243](file://app/wallet/payments/flutterwave.py#L204-L243)
- [paystack.py:359-443](file://app/wallet/payments/paystack.py#L359-L443)
- [visa.py:348-468](file://app/wallet/payments/visa.py#L348-L468)

## Conclusion
The card payment processing system integrates Flutterwave, Paystack, and Visa Direct with robust audit trails, idempotent settlement, and secure webhook handling. It supports multi-currency operations across African markets and adheres to best practices for error handling, security, and compliance. Proper configuration, monitoring, and testing ensure reliable payment flows and accurate financial records.

[No sources needed since this section summarizes without analyzing specific files]