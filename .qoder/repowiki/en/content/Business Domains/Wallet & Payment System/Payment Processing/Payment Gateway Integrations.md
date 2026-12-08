# Payment Gateway Integrations

<cite>
**Referenced Files in This Document**
- [future_adds.py](file://app/transport/services/future_adds.py)
- [__init__.py](file://app/wallet/payments/__init__.py)
- [flutterwave.py](file://app/wallet/payments/flutterwave.py)
- [paystack.py](file://app/wallet/payments/paystack.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [paypal.py](file://app/wallet/payments/paypal.py)
- [alipay.py](file://app/wallet/payments/alipay.py)
- [wechat.py](file://app/wallet/payments/wechat.py)
- [visa.py](file://app/wallet/payments/visa.py)
- [config.py](file://app/wallet/models/config.py)
- [provider_config_resolver.py](file://app/wallet/services/provider_config_resolver.py)
- [org_payment_gateway.py](file://app/identity/models/org_payment_gateway.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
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
This document explains the payment gateway abstraction layer that supports multiple providers across cards, mobile money, and regional wallets. It covers the base interface, concrete provider implementations, configuration management with encrypted credentials, environment-specific settings, discovery of available methods by location and account status, webhook handling patterns, error normalization, retry strategies, idempotency keys, refund handling, and settlement considerations. The goal is to make the system understandable for both technical and non-technical readers while remaining grounded in the actual codebase.

## Project Structure
The payment integration spans several modules:
- Provider abstractions and a simple factory are defined under transport services as a conceptual baseline.
- Concrete provider integrations live under wallet payments.
- Configuration is stored in a database model with encryption and resolved through a centralized resolver.
- Organization-level gateway metadata and capability checks complement per-provider configuration.
- Wallet service orchestrates ledger updates and balances around provider calls.

```mermaid
graph TB
subgraph "Abstraction Layer"
A["PaymentGateway (interface)"]
F["PaymentGatewayFactory"]
end
subgraph "Provider Implementations"
FW["FlutterwaveService"]
PS["PaystackService"]
MM["MobileMoneyService"]
PP["PayPalService"]
AL["AlipayService"]
WC["WeChatPayService"]
VS["VisaService"]
end
subgraph "Configuration"
CFG["PaymentProviderConfig"]
RES["ProviderConfigResolver"]
ORG["OrganisationPaymentGateway"]
end
subgraph "Orchestration"
WS["WalletService"]
end
A --> FW
A --> PS
A --> MM
A --> PP
A --> AL
A --> WC
A --> VS
F --> FW
F --> PS
F --> MM
F --> PP
F --> AL
F --> WC
F --> VS
RES --> CFG
ORG --> CFG
FW --> WS
PS --> WS
MM --> WS
PP --> WS
AL --> WS
WC --> WS
VS --> WS
```

**Diagram sources**
- [future_adds.py:12-141](file://app/transport/services/future_adds.py#L12-L141)
- [__init__.py:1-20](file://app/wallet/payments/__init__.py#L1-L20)
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)
- [org_payment_gateway.py:91-114](file://app/identity/models/org_payment_gateway.py#L91-L114)

**Section sources**
- [future_adds.py:1-225](file://app/transport/services/future_adds.py#L1-L225)
- [__init__.py:1-20](file://app/wallet/payments/__init__.py#L1-L20)
- [config.py:1-397](file://app/wallet/models/config.py#L1-L397)
- [provider_config_resolver.py:1-131](file://app/wallet/services/provider_config_resolver.py#L1-L131)
- [org_payment_gateway.py:91-114](file://app/identity/models/org_payment_gateway.py#L91-L114)

## Core Components
- Base interface and factory:
  - A minimal base interface defines initiate_payment, verify_payment, and refund.
  - A factory maps provider names to concrete gateway instances.
- Provider services:
  - Each provider has a dedicated service class implementing deposit flows, verification, and webhooks where applicable.
- Configuration:
  - Encrypted credential storage with environment toggles and active flags.
  - Resolver prioritizes database-backed config over app config fallback.
- Discovery:
  - Method availability depends on configured providers, supported countries/methods, and user-linked identities.
- Orchestration:
  - Providers call WalletService.deposit only after provider confirmation or webhook success, ensuring balance integrity.

Key responsibilities:
- Flutterwave: redirect checkout, verification, and credit; idempotency via tx_ref; audit trail; reconciliation on failure.
- Paystack: initialize transaction, authorization URL, webhook signature verification, and credit on confirmation.
- Mobile Money: operator/country routing, push/STK initiation, intent persistence, webhook verification, and ledger credit.
- PayPal: OAuth token flow, approval URL, execution path, and deposit upon completion.
- Alipay: RSA2 signing, redirect payment URL, notify_url verification, and deposit on success.
- WeChat Pay: unified order, QR generation, signature verification, order query/close, and deposit on notification.
- Visa: card payload, optional 3DS, webhook verification, and refund endpoint.

**Section sources**
- [future_adds.py:12-141](file://app/transport/services/future_adds.py#L12-L141)
- [flutterwave.py:14-508](file://app/wallet/payments/flutterwave.py#L14-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [paypal.py:24-357](file://app/wallet/payments/paypal.py#L24-L357)
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)
- [visa.py:24-519](file://app/wallet/payments/visa.py#L24-L519)
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)
- [org_payment_gateway.py:91-114](file://app/identity/models/org_payment_gateway.py#L91-L114)

## Architecture Overview
The architecture separates concerns into three layers:
- Abstraction and selection:
  - Base interface and factory provide a uniform contract and provider selection.
- Provider adapters:
  - Each adapter encapsulates provider-specific API calls, signatures, redirects, and webhooks.
- Configuration and orchestration:
  - Encrypted configuration is resolved centrally; providers call WalletService to update balances only after confirmed funds.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Adapter as "Provider Service"
participant Provider as "External Provider"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>Adapter : "Initiate deposit"
Adapter->>Audit : "Create pending financial audit"
Adapter->>Provider : "Call provider API"
alt "Immediate charge"
Provider-->>Adapter : "Success"
Adapter->>Wallet : "Deposit (idempotent)"
Wallet-->>Adapter : "Ledger updated"
Adapter->>Audit : "Update completed"
Adapter-->>Client : "Success response"
else "Redirect / async"
Provider-->>Adapter : "Authorization URL / reference"
Adapter-->>Client : "Redirect to provider"
Note over Adapter,Provider : "Webhook later confirms"
Provider->>Adapter : "Webhook"
Adapter->>Wallet : "Deposit (system-initiated)"
Wallet-->>Adapter : "Ledger updated"
Adapter->>Audit : "Update completed"
Adapter-->>Client : "Confirmation"
end
```

**Diagram sources**
- [flutterwave.py:245-508](file://app/wallet/payments/flutterwave.py#L245-L508)
- [paystack.py:33-443](file://app/wallet/payments/paystack.py#L33-L443)
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)

## Detailed Component Analysis

### Base Interface and Factory
- Base interface:
  - Defines initiate_payment, verify_payment, and refund contracts.
- Factory:
  - Maps provider strings to gateway instances and raises an error for unsupported providers.

```mermaid
classDiagram
class PaymentGateway {
+initiate_payment(amount, payload) Dict
+verify_payment(reference) Dict
+refund(reference, amount) Dict
}
class MpesaGateway
class MTNMoMoGateway
class AirtelMoneyGateway
class FlutterwaveGateway
class StripeGateway
class PaymentGatewayFactory {
+get_gateway(provider) PaymentGateway
}
PaymentGateway <|-- MpesaGateway
PaymentGateway <|-- MTNMoMoGateway
PaymentGateway <|-- AirtelMoneyGateway
PaymentGateway <|-- FlutterwaveGateway
PaymentGateway <|-- StripeGateway
PaymentGatewayFactory --> PaymentGateway : "returns instance"
```

**Diagram sources**
- [future_adds.py:12-141](file://app/transport/services/future_adds.py#L12-L141)

**Section sources**
- [future_adds.py:12-141](file://app/transport/services/future_adds.py#L12-L141)

### Flutterwave Integration
- Deposit flow:
  - Creates pending audit, calls provider, updates wallet only on success, records completion audit.
- Redirect checkout:
  - Initiates checkout without crediting, persists intent, returns authorization URL.
- Verification:
  - Verifies provider status, validates amount/currency against intent, credits ledger idempotently, marks intent completed.
- Error handling:
  - On provider failure, audit marked failed; on wallet update failure after charge, critical security audit raised.

```mermaid
flowchart TD
Start(["process_deposit"]) --> Balance["Snapshot balance"]
Balance --> AuditPending["Create pending audit"]
AuditPending --> CallFW["Call Flutterwave API"]
CallFW --> Success{"Provider success?"}
Success -- "No" --> AuditFailed["Mark audit failed"] --> ReturnFail["Return failure"]
Success -- "Yes" --> Deposit["WalletService.deposit(idempotent)"]
Deposit --> AuditComplete["Mark audit completed"]
AuditComplete --> ReturnOK["Return success with references"]
```

**Diagram sources**
- [flutterwave.py:29-203](file://app/wallet/payments/flutterwave.py#L29-L203)

**Section sources**
- [flutterwave.py:29-508](file://app/wallet/payments/flutterwave.py#L29-L508)

### Paystack Integration
- Deposit flow:
  - Converts amount to smallest unit, creates pending audit, initializes transaction, returns authorization URL.
- Verification:
  - Verifies transaction by reference, extracts user from metadata, deposits to wallet, updates audit.
- Webhook:
  - Validates HMAC-SHA512 signature, processes successful charge events, credits wallet idempotently.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Paystack as "PaystackService"
participant Provider as "Paystack API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>Paystack : "Initialize deposit"
Paystack->>Audit : "Pending audit"
Paystack->>Provider : "POST /transaction/initialize"
Provider-->>Paystack : "authorization_url, access_code"
Paystack-->>Client : "Redirect URL"
Note over Paystack,Provider : "Webhook later"
Provider->>Paystack : "charge.success webhook"
Paystack->>Paystack : "Verify signature"
Paystack->>Wallet : "Deposit (idempotent)"
Wallet-->>Paystack : "Ledger updated"
Paystack->>Audit : "Completed audit"
Paystack-->>Provider : "200 OK"
```

**Diagram sources**
- [paystack.py:33-443](file://app/wallet/payments/paystack.py#L33-L443)

**Section sources**
- [paystack.py:33-443](file://app/wallet/payments/paystack.py#L33-L443)

### Mobile Money Integration (MTN MoMo, Airtel Money, M-Pesa)
- Deposit flow:
  - Routes by operator and country, creates pending audit, sends push/STK request, persists intent, returns pending.
- Webhook verification:
  - Validates signature, resolves intent by reference, credits ledger idempotently, updates audit.
- Operator specifics:
  - Uganda and Nigeria endpoints for MTN/Airtel; Kenya STK Push for M-Pesa with callback URL.

```mermaid
flowchart TD
Init(["initiate_deposit"]) --> AuditP["Create pending audit"]
AuditP --> Route{"Operator/Country"}
Route --> |MTN UG| MTNUG["Send MTN UG push"]
Route --> |Airtel UG| AirtelUG["Send Airtel UG push"]
Route --> |Safaricom KE| MPESA["Send M-Pesa STK"]
Route --> |MTN NG| MTNNG["Send MTN NG push"]
Route --> |Airtel NG| AirtelNG["Send Airtel NG push"]
MTNUG --> Intent["Persist intent"]
AirtelUG --> Intent
MPESA --> Intent
MTNNG --> Intent
AirtelNG --> Intent
Intent --> ReturnPending["Return pending with reference"]
```

**Diagram sources**
- [mobile_money.py:421-532](file://app/wallet/payments/mobile_money.py#L421-L532)

**Section sources**
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)

### PayPal Integration
- Deposit flow:
  - Obtains OAuth token, creates payment, returns approval URL.
- Execution:
  - Executes approved payment, extracts amount/currency, deposits to wallet, updates audit.
- Webhook:
  - Placeholder verification logic; production should use PayPal’s webhook verification endpoint.

```mermaid
sequenceDiagram
participant Client as "Client"
participant PayPal as "PayPalService"
participant Provider as "PayPal API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>PayPal : "Create payment"
PayPal->>Provider : "OAuth token + create payment"
Provider-->>PayPal : "approval_url"
PayPal-->>Client : "Redirect to approval_url"
Client->>PayPal : "Execute payment"
PayPal->>Provider : "Execute payment"
Provider-->>PayPal : "approved"
PayPal->>Wallet : "Deposit (idempotent)"
Wallet-->>PayPal : "Ledger updated"
PayPal->>Audit : "Completed audit"
PayPal-->>Client : "Success"
```

**Diagram sources**
- [paypal.py:32-338](file://app/wallet/payments/paypal.py#L32-L338)

**Section sources**
- [paypal.py:32-357](file://app/wallet/payments/paypal.py#L32-L357)

### Alipay Integration
- Deposit flow:
  - Builds parameters, signs with RSA2 (placeholder MD5), generates payment URL, sets notify_url.
- Verification:
  - Verifies signature, checks trade status, deposits to wallet, updates audit.

```mermaid
flowchart TD
Start(["process_deposit"]) --> Sign["Build params + sign"]
Sign --> URL["Generate payment URL"]
URL --> Await["Await notify_url"]
Await --> Verify{"Signature valid & TRADE_SUCCESS?"}
Verify -- "Yes" --> Deposit["WalletService.deposit"]
Deposit --> AuditDone["Audit completed"]
AuditDone --> Done(["Success"])
Verify -- "No" --> Fail(["Failure"])
```

**Diagram sources**
- [alipay.py:34-343](file://app/wallet/payments/alipay.py#L34-L343)

**Section sources**
- [alipay.py:34-343](file://app/wallet/payments/alipay.py#L34-L343)

### WeChat Pay Integration
- Deposit flow:
  - Calls unified order API, generates QR code, awaits notification.
- Verification:
  - Verifies signature, converts fen to currency units, deposits to wallet, updates audit.
- Order management:
  - Query order status and close order endpoints included.

```mermaid
sequenceDiagram
participant Client as "Client"
participant WeChat as "WeChatPayService"
participant Provider as "WeChat Pay API"
participant Wallet as "WalletService"
participant Audit as "AuditService"
Client->>WeChat : "Create order"
WeChat->>Provider : "Unified order"
Provider-->>WeChat : "code_url / prepay_id"
WeChat-->>Client : "QR code"
Provider->>WeChat : "Notification"
WeChat->>WeChat : "Verify signature"
WeChat->>Wallet : "Deposit (idempotent)"
Wallet-->>WeChat : "Ledger updated"
WeChat->>Audit : "Completed audit"
WeChat-->>Provider : "Acknowledge"
```

**Diagram sources**
- [wechat.py:35-518](file://app/wallet/payments/wechat.py#L35-L518)

**Section sources**
- [wechat.py:35-518](file://app/wallet/payments/wechat.py#L35-L518)

### Visa Direct Integration
- Deposit flow:
  - Sends card payload, optional 3DS redirect, deposits on approval.
- 3DS verification:
  - Verifies PA-Res and MD, completes payment, deposits to wallet.
- Webhook:
  - Verifies HMAC signature, processes payment.completed/payment.failed events.
- Refund:
  - Refund endpoint with original transaction ID and reason.

```mermaid
flowchart TD
Start(["process_deposit"]) --> Card["Send card payload"]
Card --> ThreeDS{"3DS required?"}
ThreeDS -- "Yes" --> Redirect["Redirect to 3DS"]
Redirect --> Verify3DS["Verify PA-Res + MD"]
Verify3DS --> Deposit["WalletService.deposit"]
ThreeDS -- "No" --> Deposit
Deposit --> AuditDone["Audit completed"]
AuditDone --> Done(["Success"])
```

**Diagram sources**
- [visa.py:32-519](file://app/wallet/payments/visa.py#L32-L519)

**Section sources**
- [visa.py:32-519](file://app/wallet/payments/visa.py#L32-L519)

### Provider Configuration Management
- Encrypted storage:
  - Secret, public, and encryption keys are stored encrypted at rest.
- Environment toggles:
  - Sandbox/live mode controlled by boolean flag; active and enabled flags gate usage.
- Defaults:
  - Default configurations seeded for Flutterwave, Paystack, MTN MoMo, and Airtel Money with supported countries and methods.
- Resolver:
  - Prioritizes DB config; if disabled/inactive, never falls back; otherwise falls back to app config with source tagging.

```mermaid
flowchart TD
Request["Resolve config(provider, sandbox)"] --> DBCheck{"DB config exists?"}
DBCheck -- "No" --> AppFallback["Read app config"]
DBCheck -- "Yes" --> Enabled{"is_enabled AND is_active?"}
Enabled -- "No" --> None["Return None (disabled)"]
Enabled -- "Yes" --> Decrypt["Decrypt keys"]
Decrypt --> Valid{"Keys present?"}
Valid -- "No" --> Error["Raise ValueError"]
Valid -- "Yes" --> Return["Return config dict"]
AppFallback --> ReturnApp["Return app config with IS_SANDBOX/_SOURCE"]
```

**Diagram sources**
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)

**Section sources**
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)

### Organization-Level Gateway Metadata
- Credential presence checks vary by provider type.
- Provider-specific configuration schema includes fields like api_key, api_secret, and encryption_key.

**Section sources**
- [org_payment_gateway.py:91-114](file://app/identity/models/org_payment_gateway.py#L91-L114)

### Payment Method Discovery System
- Discovery rules:
  - Use ProviderConfigResolver to determine active providers.
  - For mobile money, check user’s verified phone identity linkage and provider country support.
  - Combine provider capabilities (supported countries/methods) with user context to return available methods.

```mermaid
flowchart TD
Start(["Discover methods"]) --> Providers["Get active providers"]
Providers --> Methods["Map supported methods per provider"]
Methods --> UserContext{"User linked phone / country?"}
UserContext -- "Yes" --> Ready["Mark method ready"]
UserContext -- "No" --> Setup["Mark needs_setup with link URL"]
Ready --> Results["Return method list"]
Setup --> Results
```

**Diagram sources**
- [wallet_service.py:2007-2035](file://app/wallet/services/wallet_service.py#L2007-L2035)
- [provider_config_resolver.py:108-131](file://app/wallet/services/provider_config_resolver.py#L108-L131)

**Section sources**
- [wallet_service.py:2007-2035](file://app/wallet/services/wallet_service.py#L2007-L2035)
- [provider_config_resolver.py:108-131](file://app/wallet/services/provider_config_resolver.py#L108-L131)

## Dependency Analysis
- Provider services depend on:
  - Flask current_app for configuration.
  - AuditService for comprehensive financial and API call auditing.
  - WalletService for ledger operations and balance snapshots.
- Configuration depends on:
  - SQLAlchemy models and encryption utilities.
  - Flask current_app for encryption key resolution.
- Discovery depends on:
  - ProviderConfigResolver for active configs.
  - WalletService for user-linked identities and balances.

```mermaid
graph LR
FW["FlutterwaveService"] --> WS["WalletService"]
PS["PaystackService"] --> WS
MM["MobileMoneyService"] --> WS
PP["PayPalService"] --> WS
AL["AlipayService"] --> WS
WC["WeChatPayService"] --> WS
VS["VisaService"] --> WS
RES["ProviderConfigResolver"] --> CFG["PaymentProviderConfig"]
ORG["OrganisationPaymentGateway"] --> CFG
```

**Diagram sources**
- [flutterwave.py:14-508](file://app/wallet/payments/flutterwave.py#L14-L508)
- [paystack.py:25-443](file://app/wallet/payments/paystack.py#L25-L443)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [paypal.py:24-357](file://app/wallet/payments/paypal.py#L24-L357)
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)
- [visa.py:24-519](file://app/wallet/payments/visa.py#L24-L519)
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)

**Section sources**
- [__init__.py:1-20](file://app/wallet/payments/__init__.py#L1-L20)
- [config.py:14-274](file://app/wallet/models/config.py#L14-L274)
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)

## Performance Considerations
- Prefer asynchronous flows:
  - Use redirect/webhook patterns to avoid long-lived requests and reduce timeouts.
- Idempotency:
  - Always pass idempotency keys or client_request_id to prevent duplicate credits.
- Auditing overhead:
  - Keep audit writes lightweight; batch where possible and avoid blocking provider calls.
- Network resilience:
  - Set explicit timeouts and implement retries for transient failures at the orchestration layer.
- Encryption cost:
  - Cache decrypted keys within request scope when safe; avoid repeated decryption in hot paths.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing or invalid provider configuration:
  - Ensure DB config is active/enabled and keys decrypt successfully; fall back to app config only when allowed.
- Signature verification failures:
  - Validate HMAC headers and secrets; ensure raw payload is used for signature computation.
- Amount/currency mismatches:
  - Compare provider-provided amounts and currencies against persisted intents before crediting.
- Duplicate credits:
  - Rely on idempotency keys and WalletService uniqueness; mark intents completed only after ledger success.
- Reconciliation gaps:
  - When provider charges but wallet update fails, review critical security audits and trigger manual reconciliation.

**Section sources**
- [provider_config_resolver.py:16-131](file://app/wallet/services/provider_config_resolver.py#L16-L131)
- [flutterwave.py:204-243](file://app/wallet/payments/flutterwave.py#L204-L243)
- [paystack.py:359-443](file://app/wallet/payments/paystack.py#L359-L443)
- [mobile_money.py:534-714](file://app/wallet/payments/mobile_money.py#L534-L714)

## Conclusion
The payment gateway abstraction layer provides a consistent interface for diverse providers, secure configuration management, robust webhook handling, and strong idempotency guarantees. By deferring ledger credits until provider confirmation and maintaining comprehensive audit trails, the system ensures financial integrity and operational transparency. Discovery logic adapts to user context and provider capabilities, enabling dynamic method presentation based on location, currency, and account status.

[No sources needed since this section summarizes without analyzing specific files]