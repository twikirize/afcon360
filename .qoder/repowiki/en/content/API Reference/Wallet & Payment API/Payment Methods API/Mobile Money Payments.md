# Mobile Money Payments

<cite>
**Referenced Files in This Document**
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [routes.py](file://app/wallet/routes.py)
- [webhooks.py](file://app/wallet/api/webhooks.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [mobile_money_processor.py](file://app/accommodation/services/payment_processors/mobile_money_processor.py)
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
This document provides comprehensive API documentation for mobile money payment processing endpoints supporting MTN Mobile Money, Airtel Money, and M-PESA across East African markets (Uganda, Kenya, Nigeria). It covers HTTP methods, URL patterns, request/response schemas, provider authentication, phone number validation, country-specific configuration, transaction status polling, callback handling, error responses, retry mechanisms, and practical client implementation examples for initiating payments, confirming them, and processing webhooks.

## Project Structure
Mobile money functionality is implemented under the wallet module with clear separation between:
- Payment orchestration and provider integration logic
- Webhook routes for provider callbacks
- Deposit intent persistence for asynchronous flows
- Provider configuration and method metadata

```mermaid
graph TB
subgraph "Wallet Module"
R["wallet/routes.py"]
MM["wallet/payments/mobile_money.py"]
DI["wallet/services/deposit_intent.py"]
GW["wallet/services/payment_gateway.py"]
PM["wallet/models/payment_method.py"]
WMH["wallet/api/webhooks.py"]
end
R --> MM
R --> DI
R --> GW
MM --> DI
MM --> GW
WMH --> MM
PM --> MM
```

**Diagram sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)
- [webhooks.py:165-228](file://app/wallet/api/webhooks.py#L165-L228)

**Section sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)

## Core Components
- MobileMoneyService: Orchestrates deposit initiation, provider calls, audit logging, and webhook verification.
- Wallet Routes: Exposes deposit initiation and public webhook endpoints.
- Deposit Intent Service: Persists pending intents to reconcile provider confirmations safely.
- Payment Gateway: Provides higher-level deposit entry points used by other modules.
- Payment Method Metadata: Declares supported operators, countries, currencies, limits, and URLs.
- Accommodation Mobile Money Processor: Placeholder for future direct charge/refund flows.

Key responsibilities:
- Initiate push/STK requests per operator/country
- Persist a pending intent keyed by reference
- Verify provider webhooks with signature checks
- Credit the wallet only on confirmed provider status
- Maintain audit records throughout the lifecycle

**Section sources**
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)
- [mobile_money_processor.py:1-30](file://app/accommodation/services/payment_processors/mobile_money_processor.py#L1-L30)

## Architecture Overview
The system uses an asynchronous push/STK flow:
- Client initiates a deposit via a protected route
- System creates a pending audit record and persists a deposit intent
- Provider push is initiated; the client receives a pending response
- Provider sends a webhook; system validates signature, resolves intent, and credits the wallet
- Audit records are updated at each stage

```mermaid
sequenceDiagram
participant Client as "Client App"
participant Routes as "wallet/routes.py"
participant Service as "MobileMoneyService"
participant Intent as "DepositIntent"
participant Provider as "Provider API"
participant Wallet as "WalletService"
Client->>Routes : POST /deposit (source=mobile_money)
Routes->>Service : initiate_deposit(user_id, amount, currency, phone_number)
Service->>Intent : save_deposit_intent(reference, intent)
Service->>Provider : POST deposit/push (operator/country specific)
Provider-->>Service : {success, provider_reference}
Service-->>Routes : {status : pending, reference, audit_transaction_id}
Routes-->>Client : 200 OK (pending)
Provider->>Routes : POST /webhook/mobile_money
Routes->>Service : verify_webhook(payload, headers)
Service->>Intent : consume_deposit_intent(reference)
Service->>Wallet : deposit(account_id, amount, currency, system_initiated=True)
Wallet-->>Service : success
Service-->>Routes : {success : true}
Routes-->>Provider : 200 OK
```

**Diagram sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)

## Detailed Component Analysis

### API Endpoints

#### Initiate Mobile Money Deposit
- Method: POST
- URL: /deposit
- Authentication: Required (session-based login)
- Body fields:
  - source: "mobile_money"
  - amount: numeric
  - currency: ISO code (UGX, KES, NGN)
  - phone_number: string (validated per operator/country)
  - operator: optional; defaults based on currency
- Response:
  - success: boolean
  - status: "pending"
  - reference: idempotency key or generated reference
  - provider_reference: optional provider ID
  - audit_transaction_id: internal tracking ID
  - message: user-facing instruction

Notes:
- The endpoint delegates to MobileMoneyService.initiate_deposit
- Phone number validation and country derivation are handled before calling the service
- On success, the client should poll or wait for webhook confirmation

**Section sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)

#### Mobile Money Webhook
- Method: POST
- URL: /webhook/mobile_money
- Authentication: Public (no session required); signature validation enforced
- Headers:
  - X-Provider-Signature or X-Hub-Signature or X-Signature (HMAC-SHA256)
- Body:
  - reference or tx_ref or CheckoutRequestID or data.tx_ref
  - status values include "success", "completed", "paid", "successful"
- Response:
  - success: boolean
  - message: human-readable result
  - reference: resolved reference
  - account_id: credited account identifier

Notes:
- Signature validation is mandatory; missing or invalid signatures are rejected
- Only successful statuses credit the wallet
- The wallet is credited using system-initiated deposit to avoid balance inflation

**Section sources**
- [routes.py:944-952](file://app/wallet/routes.py#L944-L952)
- [mobile_money.py:534-690](file://app/wallet/payments/mobile_money.py#L534-L690)

#### Legacy Provider Webhooks (MTN/Airtel)
- Methods: POST
- URLs:
  - /webhooks/mtn-momo
  - /webhooks/airtel-money
- Authentication: API key header X-API-Key compared against configured keys
- Behavior:
  - Enqueues webhook events for async processing
  - Encrypts raw payload when configured
  - Returns accepted or error status codes

Notes:
- These endpoints enqueue events rather than directly crediting wallets
- Use the unified /webhook/mobile_money path for new integrations

**Section sources**
- [webhooks.py:165-228](file://app/wallet/api/webhooks.py#L165-L228)

### Provider Integration Patterns

#### MTN Mobile Money (Uganda)
- Operator: mtn
- Country: UG
- Currency: UGX
- Endpoint: POST deposit
- Auth: Bearer token from MTN_UG_API_KEY
- Payload fields:
  - amount: float
  - phone_number: string
  - reference: string
  - currency: "UGX"
  - description: string
- Sandbox URL toggle available
- Success returns JSON with provider reference

#### Airtel Money (Uganda)
- Operator: airtel
- Country: UG
- Currency: UGX
- Endpoint: POST deposit
- Auth: Bearer token from AIRTEL_UG_API_KEY
- Payload fields:
  - amount: float
  - phone_number: string
  - reference: string
  - currency: "UGX"
  - description: string
- Sandbox URL toggle available

#### M-PESA (Kenya)
- Operator: safaricom
- Country: KE
- Currency: KES
- Endpoint: STK Push processrequest
- Auth: Bearer token from MPESA_API_KEY
- Payload fields:
  - BusinessShortCode
  - TransactionType: "CustomerPayBillOnline"
  - Amount: integer (smallest unit)
  - PhoneNumber: string
  - CallBackURL: configured callback
  - AccountReference: string
  - TransactionDesc: string
  - Timestamp: string
  - Password: base64-encoded passkey
- Response includes CheckoutRequestID and status codes

#### MTN Mobile Money (Nigeria)
- Operator: mtn
- Country: NG
- Currency: NGN
- Endpoint: POST deposit
- Auth: Bearer token from MTN_NG_API_KEY
- Payload fields:
  - amount: float
  - phone_number: string
  - reference: string
  - currency: "NGN"
  - description: string
- Sandbox URL toggle available

#### Airtel Money (Nigeria)
- Operator: airtel
- Country: NG
- Currency: NGN
- Endpoint: POST deposit
- Auth: Bearer token from AIRTEL_NG_API_KEY
- Payload fields:
  - amount: float
  - phone_number: string
  - reference: string
  - currency: "NGN"
  - description: string
- Sandbox URL toggle available

**Section sources**
- [mobile_money.py:215-419](file://app/wallet/payments/mobile_money.py#L215-L419)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)

### Request/Response Schemas

#### Initiate Deposit Request
- Fields:
  - source: "mobile_money"
  - amount: number
  - currency: string (ISO code)
  - phone_number: string
  - operator: string (optional)
- Response:
  - success: boolean
  - status: "pending"
  - reference: string
  - provider_reference: string (optional)
  - audit_transaction_id: string
  - message: string

#### Webhook Request
- Headers:
  - X-Provider-Signature or X-Hub-Signature or X-Signature
- Body:
  - reference or tx_ref or CheckoutRequestID or data.tx_ref
  - status: string ("success", "completed", "paid", "successful")
- Response:
  - success: boolean
  - message: string
  - reference: string
  - account_id: string

**Section sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)

### Phone Number Validation and Country Configuration
- Phone numbers are passed through to provider APIs; validation rules depend on operator/country
- Country is derived from currency when not explicitly provided
- Supported mappings:
  - UGX -> Uganda (mtn, airtel)
  - KES -> Kenya (safaricom)
  - NGN -> Nigeria (mtn, airtel)
- Method metadata defines min/max amounts, fees, and sandbox/production URLs

**Section sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)

### Provider Authentication
- Authorization: Bearer tokens read from application config keys per operator/country
- Webhook signature: HMAC-SHA256 over raw payload using operator/country-specific secret
- Legacy webhooks use X-API-Key header comparison

**Section sources**
- [mobile_money.py:215-419](file://app/wallet/payments/mobile_money.py#L215-L419)
- [mobile_money.py:534-556](file://app/wallet/payments/mobile_money.py#L534-L556)
- [webhooks.py:165-228](file://app/wallet/api/webhooks.py#L165-L228)

### Transaction Status Polling
- After initiation, clients receive a pending status with a reference
- Clients may poll or rely on webhooks for final status
- Audit records track stages: initiating_push, completed, failed

**Section sources**
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)

### Callback Handling and Error Responses
- Webhook handler validates signature, resolves intent, and credits wallet only on success
- Errors include invalid signature, unknown/expired reference, and non-success statuses
- Audit records are updated with failure details

**Section sources**
- [mobile_money.py:534-690](file://app/wallet/payments/mobile_money.py#L534-L690)

### Retry Mechanisms
- Pending intents ensure idempotent reconciliation
- Audit logs capture failures and errors for operational review
- Legacy webhooks enqueue events for background processing

**Section sources**
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)
- [webhooks.py:165-228](file://app/wallet/api/webhooks.py#L165-L228)

### Practical Client Implementation Examples

#### Payment Initiation (East Africa)
- Step 1: Submit POST /deposit with source=mobile_money, amount, currency, phone_number
- Step 2: Receive pending response with reference and audit_transaction_id
- Step 3: Prompt user to approve on device (PIN entry)
- Step 4: Wait for webhook or poll status using reference

#### Confirmation Handling
- Monitor webhook /webhook/mobile_money
- Validate signature using configured secret
- Resolve intent by reference and await wallet credit confirmation

#### Webhook Processing
- Accept POST /webhook/mobile_money
- Extract reference and status from payload
- Validate signature and call verify_webhook
- Return 200 OK on success; log errors for retries

**Section sources**
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)
- [mobile_money.py:557-690](file://app/wallet/payments/mobile_money.py#L557-L690)

## Dependency Analysis

```mermaid
classDiagram
class MobileMoneyService {
+process_deposit(...)
+initiate_deposit(...)
+verify_webhook(...)
-_validate_webhook_signature(...)
-_mtn_uganda_deposit(...)
-_airtel_uganda_deposit(...)
-_mpesa_deposit(...)
-_mtn_nigeria_deposit(...)
-_airtel_nigeria_deposit(...)
}
class WalletRoutes {
+POST /deposit
+POST /webhook/mobile_money
}
class DepositIntent {
+save_deposit_intent(...)
+consume_deposit_intent(...)
+get_deposit_intent(...)
+mark_deposit_intent_status(...)
}
class WalletService {
+deposit(...)
+get_balance(...)
}
class PaymentMethodMetadata {
+method_id
+provider_name
+country_code
+supported_currencies
+min_amount
+max_amount
+transaction_fee
+sandbox_url
+production_url
}
WalletRoutes --> MobileMoneyService : "delegates"
MobileMoneyService --> DepositIntent : "persists/resolves"
MobileMoneyService --> WalletService : "credits ledger"
MobileMoneyService --> PaymentMethodMetadata : "reads config"
```

**Diagram sources**
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [deposit_intent.py](file://app/wallet/services/deposit_intent.py)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)

**Section sources**
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [routes.py:850-960](file://app/wallet/routes.py#L850-L960)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)

## Performance Considerations
- Use sandbox toggles during development to avoid real charges
- Keep timeouts reasonable for provider STK pushes (e.g., M-PESA timeout)
- Prefer asynchronous webhook processing to reduce latency
- Cache operator/country mappings where appropriate
- Ensure audit writes do not block critical paths

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid webhook signature: Ensure X-Provider-Signature matches HMAC-SHA256 computed with configured secret
- Unknown or expired deposit reference: Confirm reference exists and has not been consumed
- Non-success webhook status: Do not credit wallet; update audit as failed
- Provider API errors: Log provider_error and audit stage; retry or alert operations
- Missing operator/country: Derive from currency or validate form inputs before calling service

Operational tips:
- Inspect audit records for transaction_id and stage
- Check provider_response and provider_reference fields
- Validate environment variables for API keys and secrets
- Use legacy webhooks only for backward compatibility; prefer unified webhook path

**Section sources**
- [mobile_money.py:534-690](file://app/wallet/payments/mobile_money.py#L534-L690)
- [routes.py:944-960](file://app/wallet/routes.py#L944-L960)

## Conclusion
The mobile money payment system provides robust, auditable, and secure integration with major East African providers. It enforces strict signature validation, defers wallet credits until provider confirmation, and maintains comprehensive audit trails. Clients should initiate deposits, handle pending states, and process webhooks securely. Future enhancements can extend the accommodation processor to support direct charge/refund flows.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Configuration Keys
- MTN_UG_API_KEY
- AIRTEL_UG_API_KEY
- MPESA_API_KEY
- MPESA_PASSKEY
- MPESA_BUSINESS_SHORT_CODE
- MPESA_CALLBACK_URL
- MTN_NG_API_KEY
- AIRTEL_NG_API_KEY
- WEBHOOK_PAYLOAD_ENCRYPTION_KEY
- Operator/Country webhook secrets (e.g., MTN_UG_WEBHOOK_SECRET)

**Section sources**
- [mobile_money.py:215-419](file://app/wallet/payments/mobile_money.py#L215-L419)
- [mobile_money.py:534-556](file://app/wallet/payments/mobile_money.py#L534-L556)

### Supported Operators and Countries
- MTN Mobile Money: Uganda (UG), Nigeria (NG)
- Airtel Money: Uganda (UG), Nigeria (NG)
- M-PESA: Kenya (KE)

**Section sources**
- [mobile_money.py:215-419](file://app/wallet/payments/mobile_money.py#L215-L419)
- [payment_method.py:218-249](file://app/wallet/models/payment_method.py#L218-L249)