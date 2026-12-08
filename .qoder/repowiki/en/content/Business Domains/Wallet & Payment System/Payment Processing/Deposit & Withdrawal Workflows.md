# Deposit & Withdrawal Workflows

<cite>
**Referenced Files in This Document**
- [WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [IMPLEMENTATION_REPORT.md](file://app/wallet/IMPLEMENTATION_REPORT.md)
- [SECURITY_FRAUD_PREVENTION.md](file://app/wallet/SECURITY_FRAUD_PREVENTION.md)
- [GLOBAL_FUNDS_ARCHITECTURE.md](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md)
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
This document explains the end-to-end deposit and withdrawal workflows for AFCON360’s wallet system. It covers intent creation, validation rules, amount limits, compliance checks, multi-step payment initiation, confirmation handling, ledger updates, verification requirements, fraud detection, approval chains, native withdrawals to external wallets, bank transfers, cash-out options, state transitions, error recovery, audit trails, currency conversion, fee calculation, and settlement timing. The content is grounded in the wallet module architecture and cross-module integration contracts documented in the repository.

## Project Structure
The wallet module owns all financial operations and provides a single source of truth for money movement. Cross-domain modules (accommodation, transport, events) consume wallet services and store only thin references to canonical transactions.

```mermaid
graph TB
subgraph "Wallet Module"
A["AccountModel<br/>accounts"]
B["LedgerEntryModel<br/>ledger_entries"]
C["TransactionModel<br/>transactions"]
D["PaymentMethodConfig<br/>payment_method_configs"]
E["WalletService"]
F["PaymentGateway"]
end
subgraph "Domain Modules"
G["Accommodation"]
H["Transport"]
I["Events"]
end
G --> E
H --> E
I --> E
E --> C
E --> B
E --> A
F --> E
D --> G
D --> H
D --> I
```

**Diagram sources**
- [WALLET_ARCHITECTURE.md:27-99](file://app/wallet/WALLET_ARCHITECTURE.md#L27-L99)
- [PAYMENT_ARCHITECTURE.md:130-186](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L186)
- [PAYMENT_ARCHITECTURE.md:226-320](file://app/wallet/PAYMENT_ARCHITECTURE.md#L226-L320)

**Section sources**
- [WALLET_ARCHITECTURE.md:14-24](file://app/wallet/WALLET_ARCHITECTURE.md#L14-L24)
- [PAYMENT_ARCHITECTURE.md:26-51](file://app/wallet/PAYMENT_ARCHITECTURE.md#L26-L51)

## Core Components
- AccountModel: Chart of accounts with owner types, status, limits, and platform flags. Balances are derived from ledger entries.
- LedgerEntryModel: Double-entry records that drive balance derivation.
- TransactionModel: Immutable record of every financial event with idempotency keys.
- PaymentMethodConfig: Global registry of payment methods, fees, min/max amounts, and supported currencies.
- WalletService: Core financial engine for deposit, withdraw, transfer, and balance queries.
- PaymentGateway: Abstract gateway layer for provider integrations and webhook routing.

Key behaviors:
- No auto-creation of accounts; explicit onboarding required.
- Balance is always derived from ledger entries.
- Domain modules store only thin indexes linked via wallet_txn_id.

**Section sources**
- [WALLET_ARCHITECTURE.md:27-99](file://app/wallet/WALLET_ARCHITECTURE.md#L27-L99)
- [WALLET_ARCHITECTURE.md:102-129](file://app/wallet/WALLET_ARCHITECTURE.md#L102-L129)
- [PAYMENT_ARCHITECTURE.md:130-186](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L186)

## Architecture Overview
Deposits and withdrawals flow through a unified pipeline: gatekeeper checks (KYC, limits), FX evaluation (if cross-currency), execution via aggregator or internal transfer, and immutable ledger writes upon success. Platform escrow accounts hold funds until service completion, then release to providers.

```mermaid
sequenceDiagram
participant User as "User"
participant Domain as "Domain Service"
participant WS as "WalletService"
participant GW as "PaymentGateway"
participant TX as "TransactionModel"
participant LD as "LedgerEntryModel"
participant ESC as "Escrow Account"
User->>Domain : Initiate deposit/withdrawal
Domain->>WS : Validate KYC, limits, fraud risk
alt Cross-currency
WS->>WS : Evaluate FX rate and spread
end
alt External funding
WS->>GW : Initiate payment (card/mobile money/bank)
GW-->>WS : Webhook confirmation
else Internal transfer
WS->>ESC : Transfer to/from escrow
end
WS->>TX : Create immutable transaction
WS->>LD : Post double-entry ledger
WS-->>Domain : Success with wallet_txn_id
Domain-->>User : Confirmation
```

**Diagram sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:19-45](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L19-L45)
- [GLOBAL_FUNDS_ARCHITECTURE.md:48-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L48-L86)
- [PAYMENT_ARCHITECTURE.md:162-186](file://app/wallet/PAYMENT_ARCHITECTURE.md#L162-L186)

## Detailed Component Analysis

### Deposit Intent Creation and Validation
Deposit intents are created by domain services or user flows and validated against:
- KYC tier limits enforced by KYCLimitService.
- Daily/monthly/per-transaction limits configured per account.
- Fraud scoring thresholds via FraudDetectionService.
- Supported currencies and min/max amounts from PaymentMethodConfig.
- Account existence and active status; frozen accounts block deposits.

Validation outcomes:
- Allow: Proceed to payment initiation.
- Review: Medium-risk score triggers admin review queue.
- Block: High-risk score or limit violation blocks the operation.

```mermaid
flowchart TD
Start(["Create Deposit Intent"]) --> KYC["Check KYC Tier Limits"]
KYC --> KYCPass{"Within Limits?"}
KYCPass --> |No| Block["Block Deposit"]
KYCPass --> |Yes| Fraud["Run Fraud Scoring"]
Fraud --> Risk{"Risk Level"}
Risk --> |High| Block
Risk --> |Medium| Review["Queue Admin Review"]
Risk --> |Low| FX["FX Evaluation if Cross-Currency"]
FX --> Gateway["Initiate Payment Gateway"]
Gateway --> Confirm["Await Webhook Confirmation"]
Confirm --> Ledger["Write Transaction + Ledger Entries"]
Ledger --> End(["Deposit Complete"])
```

**Diagram sources**
- [SECURITY_FRAUD_PREVENTION.md:25-67](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L25-L67)
- [GLOBAL_FUNDS_ARCHITECTURE.md:19-45](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L19-L45)
- [PAYMENT_ARCHITECTURE.md:54-93](file://app/wallet/PAYMENT_ARCHITECTURE.md#L54-L93)

**Section sources**
- [SECURITY_FRAUD_PREVENTION.md:25-67](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L25-L67)
- [WALLET_ARCHITECTURE.md:274-284](file://app/wallet/WALLET_ARCHITECTURE.md#L274-L284)

### Multi-Step Deposit Process
Deposits may be internal (wallet top-up) or external (gateway). For external funding:
- Payment initiation via PaymentGateway.
- Webhook signature verification and PII scrubbing.
- On confirmed success, WalletService writes TransactionModel and LedgerEntryModel.
- Domain modules update thin indexes with wallet_txn_id and payment_status.

For internal wallet deposits:
- Balance check ensures sufficient funds before charging.
- Processor returns failure tuples without raising exceptions.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Domain as "Domain Service"
participant WS as "WalletService"
participant GW as "PaymentGateway"
participant TX as "TransactionModel"
participant LD as "LedgerEntryModel"
Client->>Domain : Submit deposit request
Domain->>WS : Validate and prepare
WS->>GW : Initiate external payment
GW-->>WS : Webhook (verified)
WS->>TX : Create immutable transaction
WS->>LD : Post debit/credit entries
WS-->>Domain : Success payload
Domain-->>Client : Confirmation with wallet_txn_id
```

**Diagram sources**
- [PAYMENT_ARCHITECTURE.md:188-224](file://app/wallet/PAYMENT_ARCHITECTURE.md#L188-L224)
- [PAYMENT_ARCHITECTURE.md:305-320](file://app/wallet/PAYMENT_ARCHITECTURE.md#L305-L320)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:188-224](file://app/wallet/PAYMENT_ARCHITECTURE.md#L188-L224)
- [WALLET_ARCHITECTURE.md:224-250](file://app/wallet/WALLET_ARCHITECTURE.md#L224-L250)

### Withdrawal Processing Workflows
Withdrawals include:
- Internal P2P transfers between wallets.
- Native withdrawals to external wallets or mobile money.
- Bank transfers and cash-out options.

Processing steps:
- Verify account not frozen and KYC limits allow withdrawal volume.
- Run fraud scoring; high risk blocks or escalates.
- If cross-currency, evaluate FX rate and spread.
- Debit sender account and credit destination (internal or aggregator).
- Write TransactionModel and LedgerEntryModel on success.
- Update domain thin indexes with wallet_txn_id.

```mermaid
flowchart TD
WStart(["Initiate Withdrawal"]) --> CheckFrozen["Verify Account Not Frozen"]
CheckFrozen --> KYC["Check KYC Limits"]
KYC --> Fraud["Run Fraud Scoring"]
Fraud --> FX["FX Evaluation if Cross-Currency"]
FX --> Debit["Debit Sender Account"]
Debit --> Destination{"Internal or External?"}
Destination --> |Internal| Credit["Credit Receiver Account"]
Destination --> |External| Aggregator["Call Aggregator Transfer"]
Aggregator --> Confirm["Await Confirmation"]
Credit --> Ledger["Write Transaction + Ledger"]
Confirm --> Ledger
Ledger --> WEnd(["Withdrawal Complete"])
```

**Diagram sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:48-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L48-L86)
- [SECURITY_FRAUD_PREVENTION.md:68-123](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L68-L123)

**Section sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:48-86](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L48-L86)
- [SECURITY_FRAUD_PREVENTION.md:68-123](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L68-L123)

### State Machine Transitions
Account lifecycle states:
- No Account → Active (after explicit onboarding and KYC acceptance).
- Active → Frozen/Suspended/Closed (admin/compliance actions).
- Frozen → Active (unfreeze with audit log).

Escrow account lifecycle:
- Created by owner dashboard or setup script.
- Active supports incoming/outgoing transfers.
- Frozen blocks new transactions; funds remain locked.

```mermaid
stateDiagram-v2
[*] --> NoAccount
NoAccount --> Active : "Onboarding + KYC"
Active --> Frozen : "Admin/Compliance Freeze"
Frozen --> Active : "Unfreeze"
Active --> Closed : "Closure"
Closed --> [*]
```

**Diagram sources**
- [WALLET_ARCHITECTURE.md:132-178](file://app/wallet/WALLET_ARCHITECTURE.md#L132-L178)
- [ESCROW_ARCHITECTURE.md:86-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L86-L118)

**Section sources**
- [WALLET_ARCHITECTURE.md:132-178](file://app/wallet/WALLET_ARCHITECTURE.md#L132-L178)
- [ESCROW_ARCHITECTURE.md:86-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L86-L118)

### Error Recovery Patterns
- Idempotency keys prevent double-charges on retries.
- Webhook retry logic via WebhookService for failed confirmations.
- Domain modules track retry_count and failure_reason in thin indexes.
- Failed payments trigger compensating actions (e.g., refunds or cancellations) where applicable.

```mermaid
flowchart TD
EStart(["Payment Initiated"]) --> Attempt["Attempt Gateway Call"]
Attempt --> Success{"Success?"}
Success --> |Yes| Commit["Commit Transaction + Ledger"]
Success --> |No| Retry["Retry with Backoff"]
Retry --> MaxRetries{"Max Retries?"}
MaxRetries --> |No| Attempt
MaxRetries --> |Yes| Fail["Mark Failed + Log Reason"]
Commit --> EEnd(["Recovered/Completed"])
Fail --> EEnd
```

**Diagram sources**
- [PAYMENT_ARCHITECTURE.md:435-458](file://app/wallet/PAYMENT_ARCHITECTURE.md#L435-L458)
- [PAYMENT_ARCHITECTURE.md:645-671](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L671)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:435-458](file://app/wallet/PAYMENT_ARCHITECTURE.md#L435-L458)
- [PAYMENT_ARCHITECTURE.md:645-671](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L671)

### Audit Trail Generation
- All financial events are recorded immutably in TransactionModel.
- Double-entry ledger entries provide full traceability.
- Owner actions (create, freeze, unfreeze, transfer) are logged via audit functions.
- Fraud alerts and suspicious activity patterns are persisted for review.

**Section sources**
- [WALLET_ARCHITECTURE.md:274-284](file://app/wallet/WALLET_ARCHITECTURE.md#L274-L284)
- [ESCROW_ARCHITECTURE.md:222-229](file://app/wallet/ESCROW_ARCHITECTURE.md#L222-L229)
- [SECURITY_FRAUD_PREVENTION.md:124-149](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L124-L149)

### Currency Conversion During Deposits/Withdrawals
- Cross-currency flows use an internal FX engine to quote rates and apply spreads.
- Deposits: Gateway collects local currency; ledger credits home currency based on quoted rate.
- Withdrawals: System debits home currency and delivers target currency via aggregator.

**Section sources**
- [GLOBAL_FUNDS_ARCHITECTURE.md:29-45](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L29-L45)
- [GLOBAL_FUNDS_ARCHITECTURE.md:57-74](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md#L57-L74)

### Fee Calculation
- PaymentMethodConfig defines transaction_fee per method.
- Fees are calculated at payment initiation and recorded in TransactionModel metadata.
- Platform commission is applied during settlement flows.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:54-93](file://app/wallet/PAYMENT_ARCHITECTURE.md#L54-L93)
- [IMPLEMENTATION_REPORT.md:236-247](file://app/wallet/IMPLEMENTATION_REPORT.md#L236-L247)

### Settlement Timing
- Escrow holds funds until service completion; auto-release days configurable.
- Settlement batches payouts via platform settlement account.
- Commission captured into platform revenue account.

**Section sources**
- [ESCROW_ARCHITECTURE.md:210-219](file://app/wallet/ESCROW_ARCHITECTURE.md#L210-L219)
- [IMPLEMENTATION_REPORT.md:427-442](file://app/wallet/IMPLEMENTATION_REPORT.md#L427-L442)

## Dependency Analysis
Wallet module dependencies and relationships:
- Domain modules depend on WalletService for financial operations.
- PaymentMethodConfig governs available methods across domains.
- PaymentGateway abstracts provider integrations.
- TransactionModel and LedgerEntryModel are written exclusively by wallet services.

```mermaid
graph TB
WS["WalletService"] --> TX["TransactionModel"]
WS --> LD["LedgerEntryModel"]
WS --> ACC["AccountModel"]
WS --> GW["PaymentGateway"]
PM["PaymentMethodConfig"] --> DOM["Domain Services"]
DOM --> WS
```

**Diagram sources**
- [PAYMENT_ARCHITECTURE.md:130-186](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L186)
- [WALLET_ARCHITECTURE.md:296-320](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L320)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:130-186](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L186)
- [WALLET_ARCHITECTURE.md:296-320](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L320)

## Performance Considerations
- Balance derivation from ledger entries avoids stale stored balances but requires aggregation queries; ensure proper indexing on account_id and currency.
- Idempotency keys reduce duplicate processing overhead.
- Webhook retries should use exponential backoff to avoid provider throttling.
- KYC and fraud checks should leverage cached session data and existing indexes to minimize latency.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- RuntimeError: Wallet account not found — user must activate wallet or choose another payment method.
- RuntimeError: Platform escrow account not found — run setup script and set PLATFORM_ORG_ID.
- Insufficient wallet balance — user must top up wallet or choose another payment method.
- AccountRepository.get_or_create() returns None — create account explicitly via onboarding or setup script.
- Pre-existing NameError in availability_service.py — unrelated to wallet changes; fix in that module.

**Section sources**
- [WALLET_ARCHITECTURE.md:355-364](file://app/wallet/WALLET_ARCHITECTURE.md#L355-L364)
- [IMPLEMENTATION_REPORT.md:264-279](file://app/wallet/IMPLEMENTATION_REPORT.md#L264-L279)

## Conclusion
AFCON360’s deposit and withdrawal workflows are built on a robust wallet module that enforces strict validation, compliance, and auditability. The system uses a unified pipeline for gatekeeping, FX evaluation, execution, and immutable ledger writes. Escrow accounts isolate funds until service completion, while platform accounts capture commissions and manage settlements. Security controls including KYC limits, fraud scoring, and identity verification protect users and the platform. With clear state transitions, error recovery patterns, and comprehensive audit trails, the system provides reliable fund movement across domestic and cross-border scenarios.