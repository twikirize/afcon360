# Bank Transfer Integration

<cite>
**Referenced Files in This Document**
- [alipay.py](file://app/wallet/payments/alipay.py)
- [wechat.py](file://app/wallet/payments/wechat.py)
- [reconciliation_service.py](file://app/wallet/services/reconciliation_service.py)
- [travel_rule_service.py](file://app/wallet/services/travel_rule_service.py)
- [GLOBAL_FUNDS_ARCHITECTURE.md](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md)
- [8a0deccce6f6_initial_full_schema_baseline.py](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py)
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
This document provides comprehensive API documentation for bank transfer and alternative payment method integrations, focusing on Alipay and WeChat Pay deposit flows, direct bank transfer concepts, settlement processing, reconciliation, and regulatory compliance. It includes HTTP methods, URL patterns, request/response schemas, parameter specifications, and practical client implementation examples for cross-border scenarios.

## Project Structure
The integration spans wallet payment services, audit logging, reconciliation, and travel rule compliance:
- Payment providers: Alipay and WeChat Pay deposit flows with audit trails
- Reconciliation service to compare ledger vs transaction balances
- Travel Rule service for regulatory checks and reporting
- Global funds architecture describing external sending/withdrawals and FX handling

```mermaid
graph TB
subgraph "Payment Providers"
A["AlipayService"]
B["WeChatPayService"]
end
subgraph "Wallet Core"
W["WalletService.deposit()"]
R["ReconciliationService"]
T["TravelRuleService"]
end
subgraph "Audit & Compliance"
AU["AuditService.financial()"]
TRC["TravelRuleConfig / TravelRuleTransfer"]
end
A --> W
B --> W
A --> AU
B --> AU
R --> W
T --> TRC
```

**Diagram sources**
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)
- [reconciliation_service.py:14-146](file://app/wallet/services/reconciliation_service.py#L14-L146)
- [travel_rule_service.py:15-330](file://app/wallet/services/travel_rule_service.py#L15-L330)

**Section sources**
- [alipay.py:1-343](file://app/wallet/payments/alipay.py#L1-L343)
- [wechat.py:1-518](file://app/wallet/payments/wechat.py#L1-L518)
- [reconciliation_service.py:1-146](file://app/wallet/services/reconciliation_service.py#L1-L146)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)
- [GLOBAL_FUNDS_ARCHITECTURE.md:63-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L63-L86)

## Core Components
- AlipayService: Deposit initiation via Alipay page pay, signature generation, webhook verification, and wallet deposit upon success.
- WeChatPayService: Native QR-based deposit flow, order query/close, signature generation/verification, and wallet deposit upon success.
- ReconciliationService: Daily reconciliation comparing ledger balance vs intended balance from completed transactions; logs mismatches.
- TravelRuleService: Config management, threshold checks, creation/verification/reporting of Travel Rule transfers.

Key responsibilities:
- Provider-specific payment initiation and verification
- Audit trail creation and updates across provider interactions
- Wallet deposit upon successful provider confirmation
- Regulatory checks and reporting for cross-border or high-value transfers
- Reconciliation to ensure data integrity between ledger and transactions

**Section sources**
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)
- [reconciliation_service.py:14-146](file://app/wallet/services/reconciliation_service.py#L14-L146)
- [travel_rule_service.py:15-330](file://app/wallet/services/travel_rule_service.py#L15-L330)

## Architecture Overview
The system integrates third-party payment providers (Alipay, WeChat Pay) with internal wallet services, audit logging, and compliance modules. Deposits are initiated by calling provider APIs, generating secure signatures, and redirecting users to provider pages or displaying QR codes. Upon provider webhooks, the system verifies signatures, updates audit records, and credits the user’s wallet. Reconciliation runs periodically to detect drifts between ledger entries and transaction history. Travel Rule compliance is enforced for applicable transfers.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant Alipay as "AlipayService"
participant WeChat as "WeChatPayService"
participant Wallet as "WalletService"
participant Audit as "AuditService"
participant ProvA as "Alipay Gateway"
participant ProvW as "WeChat Pay Gateway"
Note over Client,ProvA : Deposit via Alipay
Client->>Alipay : process_deposit(user_id, amount, currency, return_url, notify_url)
Alipay->>Audit : financial(pending)
Alipay->>ProvA : alipay.trade.page.pay (signed params)
ProvA-->>Alipay : payment_url
Alipay->>Audit : financial(pending_payment)
Alipay-->>Client : {payment_url, audit_transaction_id}
ProvA-->>Alipay : Webhook (trade_status=TRADE_SUCCESS)
Alipay->>Audit : verify_signature()
Alipay->>Wallet : deposit(user_id, amount, currency, metadata)
Wallet-->>Alipay : deposit_result
Alipay->>Audit : financial(completed)
Alipay-->>ProvA : 200 OK
Note over Client,ProvW : Deposit via WeChat Pay
Client->>WeChat : process_deposit(user_id, amount, currency, description)
WeChat->>Audit : financial(pending)
WeChat->>ProvW : unifiedorder (signed)
ProvW-->>WeChat : prepay_id, code_url
WeChat->>Audit : financial(pending_payment)
WeChat-->>Client : {qr_code, qr_data, audit_transaction_id}
ProvW-->>WeChat : Webhook (result_code=SUCCESS)
WeChat->>Audit : verify_signature()
WeChat->>Wallet : deposit(user_id, amount, currency, metadata)
Wallet-->>WeChat : deposit_result
WeChat->>Audit : financial(completed)
WeChat-->>ProvW : 200 OK
```

**Diagram sources**
- [alipay.py:34-214](file://app/wallet/payments/alipay.py#L34-L214)
- [alipay.py:216-315](file://app/wallet/payments/alipay.py#L216-L315)
- [wechat.py:35-183](file://app/wallet/payments/wechat.py#L35-L183)
- [wechat.py:250-352](file://app/wallet/payments/wechat.py#L250-L352)

## Detailed Component Analysis

### Alipay Integration
- Deposit initiation:
  - Method: Internal service call (not a public HTTP endpoint in this file)
  - Inputs: user_id, amount, currency, return_url, notify_url, idempotency_key
  - Behavior: Creates pending audit record, builds signed parameters, generates payment URL, returns payment_url and audit_transaction_id
  - Signature: Simplified MD5 in current implementation; production should use RSA2
  - Webhook verification: Verifies signature, checks trade_status, calls WalletService.deposit, updates audit to completed
- Request/Response schema:
  - Initiation response fields: success, audit_transaction_id, payment_url, provider_reference, amount, currency
  - Webhook payload fields: out_trade_no, trade_status, total_amount, currency, passback_params (audit_transaction_id, user_id)
- Error handling:
  - Provider errors captured and audit updated to failed
  - Signature mismatch returns failure without deposit

```mermaid
flowchart TD
Start(["process_deposit"]) --> Balance["Get balance snapshot"]
Balance --> AuditPending["Create audit record (pending)"]
AuditPending --> BuildParams["Build Alipay params + sign"]
BuildParams --> CallProvider{"Call Alipay API"}
CallProvider --> |Success| UpdatePending["Update audit (pending_payment)"]
UpdatePending --> ReturnURL["Return payment_url + audit_transaction_id"]
CallProvider --> |Error| UpdateFailed["Update audit (failed)"]
UpdateFailed --> ReturnErr["Return error + audit_transaction_id"]
ReturnURL --> Webhook["Webhook received"]
Webhook --> VerifySig{"Verify signature"}
VerifySig --> |Invalid| FailNoDeposit["Return failure"]
VerifySig --> |Valid| CheckStatus{"trade_status == TRADE_SUCCESS?"}
CheckStatus --> |Yes| Deposit["WalletService.deposit()"]
Deposit --> UpdateCompleted["Update audit (completed)"]
CheckStatus --> |No| UpdateNotSuccess["Update audit (failed)"]
```

**Diagram sources**
- [alipay.py:34-214](file://app/wallet/payments/alipay.py#L34-L214)
- [alipay.py:216-315](file://app/wallet/payments/alipay.py#L216-L315)

**Section sources**
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)

### WeChat Pay Integration
- Deposit initiation:
  - Method: Internal service call
  - Inputs: user_id, amount, currency, description, idempotency_key
  - Behavior: Creates pending audit record, calls WeChat Pay unifiedorder, generates QR code, returns qr_code, qr_data, and audit_transaction_id
  - Signature: MD5-based in current implementation; production should follow official signing rules
  - Order query/close: Provides query_order_status and close_order helpers
  - Webhook verification: Verifies signature, checks result_code, calls WalletService.deposit, updates audit to completed
- Request/Response schema:
  - Initiation response fields: success, audit_transaction_id, qr_code, qr_data, provider_reference, amount, currency
  - Webhook payload fields: out_trade_no, transaction_id, result_code, total_fee, time_end
- Error handling:
  - Provider errors captured and audit updated to failed
  - Signature mismatch returns failure without deposit

```mermaid
flowchart TD
Start(["process_deposit"]) --> Balance["Get balance snapshot"]
Balance --> AuditPending["Create audit record (pending)"]
AuditPending --> UnifiedOrder["Call WeChat unifiedorder (signed)"]
UnifiedOrder --> QRGen["Generate QR code from code_url"]
QRGen --> UpdatePending["Update audit (pending_payment)"]
UpdatePending --> ReturnQR["Return qr_code + qr_data + audit_transaction_id"]
ReturnQR --> Webhook["Webhook received"]
Webhook --> VerifySig{"Verify signature"}
VerifySig --> |Invalid| FailNoDeposit["Return failure"]
VerifySig --> |Valid| CheckResult{"result_code == SUCCESS?"}
CheckResult --> |Yes| Deposit["WalletService.deposit()"]
Deposit --> UpdateCompleted["Update audit (completed)"]
CheckResult --> |No| UpdateNotSuccess["Update audit (failed)"]
```

**Diagram sources**
- [wechat.py:35-183](file://app/wallet/payments/wechat.py#L35-L183)
- [wechat.py:250-352](file://app/wallet/payments/wechat.py#L250-L352)

**Section sources**
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)

### Direct Bank Transfers and Settlement Processing
- External sending/withdrawals:
  - Domestic withdrawal: Debit wallet, trigger aggregator API to push funds to target bank account
  - Cross-border remittance: Quote FX cost, debit wallet in source currency, trigger aggregator to deliver target currency to recipient
- Settlement timing:
  - Ledger actions occur only upon definitive success/webhook confirmation
  - Aggregator handles last-mile delivery and deducts from corporate settlement account

```mermaid
flowchart TD
UserReq["User requests withdrawal"] --> KYCLimit["KYCLimitService check"]
KYCLimit --> FXQuote{"Cross-currency?"}
FXQuote --> |Yes| LockFX["Lock FX rate + calculate spread"]
FXQuote --> |No| SkipFX["Skip FX"]
LockFX --> DebitWallet["Debit user wallet"]
SkipFX --> DebitWallet
DebitWallet --> Aggregator["Aggregator API call"]
Aggregator --> Confirm{"Webhook/Confirmation"}
Confirm --> |Success| Settle["Settlement to corporate account"]
Confirm --> |Failure| Rollback["Rollback/Retry"]
```

**Diagram sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:63-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L63-L86)

**Section sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:63-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L63-L86)

### Reconciliation Service
- Purpose: Compare derived ledger balance against intended balance from completed transactions
- Process:
  - Create reconciliation run record
  - For each account, compute ledger balance (credits - debits)
  - Compute transaction balance (deposits/refunds + received transfers - withdrawals/fees - sent transfers)
  - Log mismatches and notify alerts
- Output: Summary with total_accounts and mismatches list including drift details

```mermaid
flowchart TD
Start(["run_daily_reconciliation"]) --> CreateRun["Create ReconciliationRun (running)"]
CreateRun --> Accounts["Load all accounts"]
Accounts --> Loop{"For each account"}
Loop --> LedgerBal["_get_ledger_balance()"]
Loop --> TxBal["_get_transaction_balance()"]
LedgerBal --> Compare{"ledger != tx?"}
Compare --> |Yes| LogIssue["Log ReconciliationIssue + alert"]
Compare --> |No| NextAccount["Next account"]
LogIssue --> NextAccount
NextAccount --> EndRun["Mark run completed + summary"]
```

**Diagram sources**
- [reconciliation_service.py:23-81](file://app/wallet/services/reconciliation_service.py#L23-L81)
- [reconciliation_service.py:83-145](file://app/wallet/services/reconciliation_service.py#L83-L145)

**Section sources**
- [reconciliation_service.py:1-146](file://app/wallet/services/reconciliation_service.py#L1-L146)

### Travel Rule Compliance
- Configuration:
  - Enable/disable Travel Rule, thresholds for fiat/crypto, jurisdiction exemptions, VASP endpoints
- Checks:
  - Determine if Travel Rule applies based on amount thresholds
- Records:
  - Create TravelRuleTransfer with originator/beneficiary details
  - Verification workflow with score and status
  - Reporting to VASP with timestamps and responses

```mermaid
classDiagram
class TravelRuleService {
+update_config(admin_id, admin_name, admin_role, **updates)
+check_travel_rule_required(amount, currency, is_crypto)
+create_travel_rule_transfer(transaction_id, originator_info, beneficiary_info, amount, currency, transaction_purpose, originator_vasp, beneficiary_vasp)
+verify_travel_rule_transfer(transfer_id, verification_score, admin_id, admin_name, admin_role, status, rejection_reason)
+report_to_vasp(transfer_id, vasp_response, admin_id, admin_name, admin_role)
+get_config()
+get_pending_transfers(limit)
}
class TravelRuleConfig {
+enabled
+fiat_threshold_usd
+crypto_threshold_usd
+apply_to_all_jurisdictions
+exempted_jurisdictions
+collect_originator_info
+collect_beneficiary_info
+collect_transaction_purpose
+verify_originator_identity
+verify_beneficiary_identity
+auto_report_to_vasp
+retain_records_days
+vasp_api_endpoint
+vasp_api_key
+vasp_timeout_seconds
}
class TravelRuleTransfer {
+transaction_id
+originator_name
+originator_account_number
+originator_address
+originator_dob
+originator_id_number
+originator_nationality
+beneficiary_name
+beneficiary_account_number
+beneficiary_address
+beneficiary_dob
+beneficiary_id_number
+beneficiary_nationality
+amount
+currency
+transaction_purpose
+status
+verification_score
+rejection_reason
+reported_to_vasp
+vasp_response
+vasp_reported_at
}
TravelRuleService --> TravelRuleConfig : "reads/updates"
TravelRuleService --> TravelRuleTransfer : "creates/verifies/reports"
```

**Diagram sources**
- [travel_rule_service.py:15-330](file://app/wallet/services/travel_rule_service.py#L15-L330)

**Section sources**
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)

## Dependency Analysis
- Payment services depend on:
  - WalletService for deposits
  - AuditService for financial audit records
  - Flask current_app for configuration (gateway URLs, app IDs, keys)
- Reconciliation depends on:
  - AccountModel, LedgerEntryModel, TransactionModel for balance calculations
  - ReconciliationRun and ReconciliationIssue for tracking
- Travel Rule depends on:
  - TravelRuleConfig and TravelRuleTransfer models
  - AdminAuditService for change logging

```mermaid
graph LR
Alipay["AlipayService"] --> Wallet["WalletService"]
Alipay --> Audit["AuditService"]
WeChat["WeChatPayService"] --> Wallet
WeChat --> Audit
Reconc["ReconciliationService"] --> Ledger["LedgerEntryModel"]
Reconc --> Tx["TransactionModel"]
Reconc --> Acc["AccountModel"]
TRS["TravelRuleService"] --> TRC["TravelRuleConfig"]
TRS --> TRT["TravelRuleTransfer"]
```

**Diagram sources**
- [alipay.py:26-343](file://app/wallet/payments/alipay.py#L26-L343)
- [wechat.py:27-518](file://app/wallet/payments/wechat.py#L27-L518)
- [reconciliation_service.py:14-146](file://app/wallet/services/reconciliation_service.py#L14-L146)
- [travel_rule_service.py:15-330](file://app/wallet/services/travel_rule_service.py#L15-L330)

**Section sources**
- [alipay.py:1-343](file://app/wallet/payments/alipay.py#L1-L343)
- [wechat.py:1-518](file://app/wallet/payments/wechat.py#L1-L518)
- [reconciliation_service.py:1-146](file://app/wallet/services/reconciliation_service.py#L1-L146)
- [travel_rule_service.py:1-330](file://app/wallet/services/travel_rule_service.py#L1-L330)

## Performance Considerations
- Signature generation and verification:
  - Current implementations use MD5; upgrade to RSA2 for Alipay and official WeChat signing for production security and performance
- Network timeouts:
  - Ensure appropriate timeouts for provider API calls to avoid blocking
- Audit writes:
  - Batch or async audit updates where possible to reduce latency
- Reconciliation:
  - Run off-peak hours; paginate accounts and limit queries to prevent DB load spikes

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Invalid signature on webhooks:
  - Ensure proper key usage and correct parameter sorting before hashing
  - Validate that passback_params contains required fields (audit_transaction_id, user_id)
- Failed provider calls:
  - Check configuration values (ALIPAY_APP_ID, WECHAT_PAY_APP_ID, etc.)
  - Inspect logs for provider error messages and update audit records accordingly
- Reconciliation mismatches:
  - Review ReconciliationIssue details for account_id, drift, and balances
  - Investigate missing or duplicate ledger entries and transaction statuses

**Section sources**
- [alipay.py:317-343](file://app/wallet/payments/alipay.py#L317-L343)
- [wechat.py:354-387](file://app/wallet/payments/wechat.py#L354-L387)
- [reconciliation_service.py:23-81](file://app/wallet/services/reconciliation_service.py#L23-L81)

## Conclusion
The integration provides robust deposit flows for Alipay and WeChat Pay with comprehensive audit trails, wallet crediting upon successful provider confirmations, and strong reconciliation processes to ensure data integrity. Travel Rule compliance supports regulatory requirements for cross-border and high-value transfers. Production hardening should focus on cryptographic signing, secure key management, and resilient network handling.

[No sources needed since this section summarizes without analyzing specific files]