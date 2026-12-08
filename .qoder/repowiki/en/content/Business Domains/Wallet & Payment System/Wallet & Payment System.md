# Wallet & Payment System

<cite>
**Referenced Files in This Document**
- [WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
- [ESCROW.md](file://app/wallet/ESCROW.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [IMPLEMENTATION_REPORT.md](file://app/wallet/IMPLEMENTATION_REPORT.md)
- [ledger.py](file://app/wallet/models/ledger.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [commission_service.py](file://app/wallet/services/commission_service.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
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
This document explains the Wallet & Payment System with a focus on double-entry accounting, account management, transaction processing, escrow functionality, and payment method integrations. It covers:
- Ledger model implementing double-entry bookkeeping (debit and credit entries).
- Account model for user wallets, agent accounts, and platform accounts with balance derivation and limits.
- Transaction model with audit trails, status tracking, and reconciliation support.
- Escrow system for holding funds during transactions, release conditions, and dispute handling.
- Payment method integrations including mobile money providers and custom processors.
- Commission system for marketplace transactions, fee calculations, and payout processing.
- API endpoints for wallet operations, payment processing, reporting, and administrative controls.
- Security measures, fraud detection, compliance requirements, and regulatory reporting.

## Project Structure
The wallet module is organized by domain concerns:
- Models define immutable financial records and configuration.
- Services implement core financial operations, limits, commissions, and integrations.
- Payments directory contains provider-specific integrations.
- Documentation files describe architecture, setup, and operational guidance.

```mermaid
graph TB
subgraph "Wallet Module"
M1["Models<br/>ledger.py, transaction.py, payment_method.py"]
S1["Services<br/>wallet_service.py, commission_service.py"]
P1["Payments<br/>mobile_money.py"]
end
subgraph "Consumers"
C1["Accommodation"]
C2["Events"]
C3["Transport"]
end
M1 --> S1
S1 --> P1
C1 --> S1
C2 --> S1
C3 --> S1
```

**Diagram sources**
- [ledger.py:1-75](file://app/wallet/models/ledger.py#L1-L75)
- [transaction.py:1-60](file://app/wallet/models/transaction.py#L1-L60)
- [payment_method.py:1-80](file://app/wallet/models/payment_method.py#L1-L80)
- [wallet_service.py:1-65](file://app/wallet/services/wallet_service.py#L1-L65)
- [commission_service.py:1-40](file://app/wallet/services/commission_service.py#L1-L40)
- [mobile_money.py:1-35](file://app/wallet/payments/mobile_money.py#L1-L35)

**Section sources**
- [WALLET_ARCHITECTURE.md:1-40](file://app/wallet/WALLET_ARCHITECTURE.md#L1-L40)
- [PAYMENT_ARCHITECTURE.md:1-50](file://app/wallet/PAYMENT_ARCHITECTURE.md#L1-L50)

## Core Components
- Double-entry ledger: Every debit has a matching credit; balances are derived from ledger entries at query time.
- Accounts: User wallets, organisation wallets, and platform accounts (revenue, escrow, operations, settlement, reserve).
- Transactions: Immutable records with idempotency keys, status lifecycle, and metadata.
- Payment methods: Global configuration with per-method fees, limits, and supported currencies.
- Escrow: Platform-owned holding accounts with service isolation and owner-only management.
- Commissions: Configurable rates, pending records, and payout linkage.

Key responsibilities:
- WalletService orchestrates deposits, withdrawals, transfers, and limit checks.
- CommissionService calculates and records commissions without performing ledger postings.
- MobileMoneyService integrates external operators and updates audit trails.

**Section sources**
- [ledger.py:52-132](file://app/wallet/models/ledger.py#L52-L132)
- [transaction.py:18-195](file://app/wallet/models/transaction.py#L18-L195)
- [payment_method.py:17-125](file://app/wallet/models/payment_method.py#L17-L125)
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [commission_service.py:22-40](file://app/wallet/services/commission_service.py#L22-L40)
- [mobile_money.py:24-35](file://app/wallet/payments/mobile_money.py#L24-L35)

## Architecture Overview
The wallet module is the single source of truth for all financial events. Domain modules (accommodation, transport, events) store thin references to canonical transactions via wallet_txn_id and read amounts, currency, gateway details, and status from TransactionModel.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Acc as "Accommodation Service"
participant Pay as "PaymentProcessor"
participant WS as "WalletService"
participant TX as "TransactionModel"
participant LD as "LedgerEntryModel"
Client->>Acc : Checkout request
Acc->>Pay : Validate method + policy
Pay->>WS : deposit/withdraw/transfer
WS->>TX : Create immutable transaction
WS->>LD : Post debit + credit entries
WS-->>Pay : Success/failure
Pay-->>Acc : Update booking wallet_txn_id
Acc-->>Client : Confirmation
```

**Diagram sources**
- [PAYMENT_ARCHITECTURE.md:26-50](file://app/wallet/PAYMENT_ARCHITECTURE.md#L26-L50)
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [transaction.py:36-60](file://app/wallet/models/transaction.py#L36-L60)
- [ledger.py:58-78](file://app/wallet/models/ledger.py#L58-L78)

## Detailed Component Analysis

### Ledger Model (Double-Entry Accounting)
- EntryType defines DEBIT and CREDIT.
- LedgerEntryModel stores immutable legs with amount, currency, entry_type, and FKs to accounts and transactions.
- Balance is always derived from ledger_entries; no balance column exists on accounts.

```mermaid
classDiagram
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+string entry_type
+decimal amount
+string currency
+datetime created_at
+json meta
}
class AccountModel {
+UUID id
+string account_number
+string account_name
+string account_type
+string owner_type
+BigInteger user_id
+BigInteger organisation_id
+boolean platform_account
+string status
+string currency
}
LedgerEntryModel --> AccountModel : "account_id FK"
LedgerEntryModel --> TransactionModel : "transaction_id FK"
```

**Diagram sources**
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)
- [ledger.py:161-260](file://app/wallet/models/ledger.py#L161-L260)
- [transaction.py:36-60](file://app/wallet/models/transaction.py#L36-L60)

**Section sources**
- [ledger.py:52-132](file://app/wallet/models/ledger.py#L52-L132)
- [ledger.py:161-260](file://app/wallet/models/ledger.py#L161-L260)

### Account Model (User, Organisation, Platform)
- AccountOwnerType supports USER, ORGANISATION, PLATFORM, SYSTEM.
- AccountStatus supports ACTIVE, FROZEN, CLOSED, SUSPENDED.
- AccountType includes REVENUE, ESCROW, OPERATIONS, SETTLEMENT, RESERVE, USER_WALLET, ORG_WALLET.
- Ownership constraints ensure single-owner semantics and consistency between owner_type and referenced IDs.
- Platform accounts are explicitly flagged and managed via owner dashboards and setup scripts.

```mermaid
flowchart TD
Start(["Account Creation"]) --> CheckOwner{"owner_type?"}
CheckOwner --> |user| SetUser["Set user_id, organisation_id NULL"]
CheckOwner --> |organisation| SetOrg["Set organisation_id, user_id NULL"]
CheckOwner --> |platform/system| SetPlatform["Set user_id, organisation_id NULL"]
SetUser --> Save["Persist AccountModel"]
SetOrg --> Save
SetPlatform --> Save
Save --> Limits["Apply daily/monthly/per-transaction limits"]
Limits --> Active(["Active Account"])
```

**Diagram sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-260](file://app/wallet/models/ledger.py#L161-L260)
- [WALLET_ARCHITECTURE.md:102-129](file://app/wallet/WALLET_ARCHITECTURE.md#L102-L129)

**Section sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-260](file://app/wallet/models/ledger.py#L161-L260)
- [WALLET_ARCHITECTURE.md:102-129](file://app/wallet/WALLET_ARCHITECTURE.md#L102-L129)

### Transaction Model (Audit, Status, Reconciliation)
- TransactionType enumerates DEPOSIT, WITHDRAW, TRANSFER, FEE, REFUND, ADJUSTMENT.
- TransactionStatus enforces lifecycle states: PENDING, COMPLETED, FAILED, CANCELLED.
- client_request_id provides DB-enforced idempotency to prevent double-charges.
- Metadata fields capture fees, conversion rates, external references, and provider details.

```mermaid
stateDiagram-v2
[*] --> Pending
Pending --> Completed : "success"
Pending --> Failed : "error"
Pending --> Cancelled : "cancellation"
Completed --> [*]
Failed --> [*]
Cancelled --> [*]
```

**Diagram sources**
- [transaction.py:18-34](file://app/wallet/models/transaction.py#L18-L34)
- [transaction.py:36-60](file://app/wallet/models/transaction.py#L36-L60)

**Section sources**
- [transaction.py:18-195](file://app/wallet/models/transaction.py#L18-L195)

### Escrow System (Holding Funds, Release Conditions, Disputes)
- Platform-owned escrow accounts hold guest payments until service completion.
- Five standard platform accounts: Revenue, Escrow, Operations, Settlement, Reserve.
- Service-specific escrow accounts can be created per business line (accommodation, transport, events, tourism, tournament, wallet).
- Owner-only dashboards manage creation, freeze/unfreeze, settings, and transaction history.

```mermaid
flowchart TD
GuestPay["Guest pays"] --> Escrow["Platform Escrow (holding)"]
Escrow --> Confirm{"Service completed?"}
Confirm --> |Yes| Split["Split: Host payout + Platform commission"]
Split --> Settlement["Platform Settlement"]
Split --> Revenue["Platform Revenue"]
Confirm --> |No| Hold["Hold in Escrow"]
Hold --> Escrow
```

**Diagram sources**
- [ESCROW.md:24-62](file://app/wallet/ESCROW.md#L24-L62)
- [ESCROW_ARCHITECTURE.md:73-84](file://app/wallet/ESCROW_ARCHITECTURE.md#L73-L84)

**Section sources**
- [ESCROW.md:24-62](file://app/wallet/ESCROW.md#L24-L62)
- [ESCROW.md:148-215](file://app/wallet/ESCROW.md#L148-L215)
- [ESCROW_ARCHITECTURE.md:73-84](file://app/wallet/ESCROW_ARCHITECTURE.md#L73-L84)
- [ESCROW_ARCHITECTURE.md:158-208](file://app/wallet/ESCROW_ARCHITECTURE.md#L158-L208)

### Payment Method Integrations (Mobile Money, Custom Processors)
- PaymentMethodConfig is the global registry of available methods, with per-method fees, limits, supported currencies, and sandbox/production URLs.
- Default methods include wallet, cash, and multiple mobile money providers across Uganda, Kenya, and Nigeria.
- MobileMoneyService coordinates provider calls, audit logging, and wallet deposits upon success.

```mermaid
sequenceDiagram
participant Client as "Client"
participant MM as "MobileMoneyService"
participant Provider as "Mobile Money Provider"
participant WS as "WalletService"
participant Audit as "AuditService"
Client->>MM : process_deposit(user, amount, currency, phone)
MM->>Audit : Create pending audit record
MM->>Provider : Call operator API
alt Success
MM->>WS : deposit(user, amount, currency, metadata)
WS-->>MM : Success
MM->>Audit : Update audit completed
MM-->>Client : Success response
else Failure
MM->>Audit : Update audit failed
MM-->>Client : Error response
end
```

**Diagram sources**
- [mobile_money.py:35-213](file://app/wallet/payments/mobile_money.py#L35-L213)
- [payment_method.py:17-125](file://app/wallet/models/payment_method.py#L17-L125)

**Section sources**
- [payment_method.py:17-125](file://app/wallet/models/payment_method.py#L17-L125)
- [mobile_money.py:35-213](file://app/wallet/payments/mobile_money.py#L35-L213)

### Commission System (Marketplace Fees, Calculations, Payouts)
- CommissionService reads rules from application config or agent terms and computes commission amounts.
- record_commission persists AgentCommission records in pending state; actual payouts create ledger entries when paid.
- get_commission_summary and get_agent_commissions provide list/summary APIs for wallet API layer.

```mermaid
flowchart TD
A["Transaction Amount"] --> B["Get Rule (source_type)"]
B --> C["Calculate Commission"]
C --> D["Record AgentCommission (pending)"]
D --> E["Payout Processing (creates ledger entries)"]
```

**Diagram sources**
- [commission_service.py:42-77](file://app/wallet/services/commission_service.py#L42-L77)
- [commission_service.py:78-114](file://app/wallet/services/commission_service.py#L78-L114)

**Section sources**
- [commission_service.py:22-40](file://app/wallet/services/commission_service.py#L22-L40)
- [commission_service.py:42-77](file://app/wallet/services/commission_service.py#L42-L77)
- [commission_service.py:78-114](file://app/wallet/services/commission_service.py#L78-L114)

### Wallet Service (Deposits, Withdrawals, Transfers, Limits)
- WalletService enforces strict rules: never update balance columns directly; derive balances from ledger; use atomic database transactions.
- Limit checks include per-transaction, daily, monthly, and KYC-based cumulative limits.
- Admin dashboard data aggregates total system balance using ledger entries.

```mermaid
flowchart TD
Start(["Operation Request"]) --> Validate["Validate amount/currency"]
Validate --> Limits{"Limits OK?"}
Limits --> |No| Reject["Reject with LimitExceededError"]
Limits --> |Yes| TxCreate["Create TransactionModel"]
TxCreate --> LedgerPost["Post Debit + Credit LedgerEntryModel"]
LedgerPost --> Commit["Commit Transaction"]
Commit --> Success(["Success Response"])
```

**Diagram sources**
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [wallet_service.py:101-214](file://app/wallet/services/wallet_service.py#L101-L214)

**Section sources**
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [wallet_service.py:101-214](file://app/wallet/services/wallet_service.py#L101-L214)

## Dependency Analysis
- WalletService depends on repositories for accounts, transactions, and ledgers, plus CurrencyService and CommissionService.
- PaymentMethodConfig is consumed by accommodation, events, and admin modules to determine available methods and policies.
- MobileMoneyService depends on WalletService and AuditService to coordinate provider interactions and audit trails.

```mermaid
graph LR
WS["WalletService"] --> AR["AccountRepository"]
WS --> TR["TransactionRepository"]
WS --> LR["LedgerRepository"]
WS --> CS["CurrencyService"]
WS --> CMS["CommissionService"]
PM["PaymentMethodConfig"] --> ACC["Accommodation"]
PM --> EVT["Events"]
PM --> ADM["Admin"]
MM["MobileMoneyService"] --> WS
MM --> AUD["AuditService"]
```

**Diagram sources**
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [payment_method.py:17-125](file://app/wallet/models/payment_method.py#L17-L125)
- [mobile_money.py:24-35](file://app/wallet/payments/mobile_money.py#L24-L35)

**Section sources**
- [wallet_service.py:49-65](file://app/wallet/services/wallet_service.py#L49-L65)
- [payment_method.py:17-125](file://app/wallet/models/payment_method.py#L17-L125)
- [mobile_money.py:24-35](file://app/wallet/payments/mobile_money.py#L24-L35)

## Performance Considerations
- Balance queries should leverage indexes on ledger_entries(account_id, currency) and transactions(status, tx_type, created_at).
- Use WalletSystemConfig for operational daily/monthly ceilings to avoid per-account lookups where possible.
- Prefer thin indexes in domain modules (wallet_txn_id) rather than duplicating amounts or gateway timestamps.
- Avoid storing balances in accounts; always compute from ledger to maintain integrity and reduce write amplification.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- RuntimeError: Wallet account not found — user must activate wallet or choose another payment method.
- RuntimeError: Platform escrow account not found — run setup script and set environment variables.
- Insufficient wallet balance — top up wallet or select alternative payment method.
- Duplicate key constraint errors — clean up old constraints before migration if necessary.
- Pre-existing import errors (e.g., datetime NameError) unrelated to wallet changes must be fixed in the respective module.

Operational tips:
- Ensure PLATFORM_ORG_ID and PLATFORM_COMMISSION_PCT are configured.
- Verify that platform accounts exist before checkout flows.
- Use owner dashboards to view platform and escrow accounts, freeze/unfreeze, and review transactions.

**Section sources**
- [WALLET_ARCHITECTURE.md:355-364](file://app/wallet/WALLET_ARCHITECTURE.md#L355-L364)
- [ESCROW.md:332-341](file://app/wallet/ESCROW.md#L332-L341)
- [IMPLEMENTATION_REPORT.md:264-279](file://app/wallet/IMPLEMENTATION_REPORT.md#L264-L279)

## Conclusion
The Wallet & Payment System implements robust double-entry accounting with explicit account lifecycles, immutable transaction records, and comprehensive escrow management. Payment method configurations centralize provider capabilities, while services enforce limits, idempotency, and auditability. The design ensures that domain modules remain thin consumers of wallet services, preserving the wallet module as the single source of truth for financial events.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### API Endpoints Reference
- Wallet operations: deposit, withdraw, transfer, balance, transaction history.
- Payment processing: initiate provider payments, verify status, handle webhooks.
- Reporting: webhook stats, commission summaries, agent commissions.
- Administrative controls: platform account management, escrow dashboard, settings.

For exact endpoint paths and authentication requirements, refer to the wallet API layer and owner routes documented in the implementation report and architecture guides.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:419-458](file://app/wallet/PAYMENT_ARCHITECTURE.md#L419-L458)
- [IMPLEMENTATION_REPORT.md:94-121](file://app/wallet/IMPLEMENTATION_REPORT.md#L94-L121)
- [ESCROW_ARCHITECTURE.md:158-208](file://app/wallet/ESCROW_ARCHITECTURE.md#L158-L208)

### Security, Fraud Detection, Compliance, and Regulatory Reporting
- Idempotency via client_request_id prevents double-charges.
- Webhook signature verification and PII scrubbing protect provider callbacks.
- Fraud detection and compliance engines enforce thresholds and monitoring.
- Regulatory reporting supports AML, KYC, and compliance obligations.

**Section sources**
- [PAYMENT_ARCHITECTURE.md:645-671](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L671)
- [WALLET_ARCHITECTURE.md:274-284](file://app/wallet/WALLET_ARCHITECTURE.md#L274-L284)