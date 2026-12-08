# Wallet & Payment Foundation

<cite>
**Referenced Files in This Document**
- [WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [SECURITY_FRAUD_PREVENTION.md](file://app/wallet/SECURITY_FRAUD_PREVENTION.md)
- [ledger.py](file://app/wallet/models/ledger.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [account_repository.py](file://app/wallet/repositories/account_repository.py)
- [enums.py](file://app/wallet/enums.py)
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
This document explains the wallet and payment foundation with a focus on double-entry accounting, account management, transaction processing, and escrow. It covers ledger architecture, account types, transaction states, reconciliation concepts, payment method integrations, currency handling, regulatory compliance features, wallet creation, funding, transfers, withdrawals, balance management, security measures, fraud prevention, audit trail requirements, troubleshooting guidance, and performance optimization for high-volume operations.

## Project Structure
The wallet module is organized into models, services, repositories, payments, API, routes, and documentation. The core financial data model lives under models, business logic under services, and persistence helpers under repositories. Documentation files define architectural rules, escrow behavior, payment flows, and security controls.

```mermaid
graph TB
subgraph "Wallet Module"
M["Models<br/>ledger.py, transaction.py"]
S["Services<br/>wallet_service.py"]
R["Repositories<br/>account_repository.py, ledger_repository.py"]
P["Payments<br/>gateway + providers"]
A["API / Routes"]
D["Docs<br/>WALLET_ARCHITECTURE.md, ESCROW_ARCHITECTURE.md,<br/>PAYMENT_ARCHITECTURE.md, SECURITY_FRAUD_PREVENTION.md"]
end
A --> S
S --> R
S --> M
S --> P
R --> M
D -. guides .-> S
D -. guides .-> R
```

**Diagram sources**
- [WALLET_ARCHITECTURE.md:1-405](file://app/wallet/WALLET_ARCHITECTURE.md#L1-L405)
- [ESCROW_ARCHITECTURE.md:1-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L1-L315)
- [PAYMENT_ARCHITECTURE.md:1-874](file://app/wallet/PAYMENT_ARCHITECTURE.md#L1-L874)
- [SECURITY_FRAUD_PREVENTION.md:1-250](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L1-L250)
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [wallet_service.py:400-1150](file://app/wallet/services/wallet_service.py#L400-L1150)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)

**Section sources**
- [WALLET_ARCHITECTURE.md:1-405](file://app/wallet/WALLET_ARCHITECTURE.md#L1-L405)
- [PAYMENT_ARCHITECTURE.md:1-874](file://app/wallet/PAYMENT_ARCHITECTURE.md#L1-L874)

## Core Components
- Double-entry ledger: balances are derived from immutable ledger entries; no balance column exists on accounts.
- Accounts: user wallets, organisation wallets, and platform accounts (revenue, escrow, operations, settlement, reserve).
- Transactions: immutable records with DB-enforced idempotency via unique client_request_id.
- Services: deposit, withdraw, transfer, balance derivation, volume tracking, KYC/fraud checks, FX conversion.
- Repositories: account and ledger access with row-level locking where needed.
- Payments: provider gateway abstraction and integrations; thin module indexes link to canonical transactions.
- Escrow: platform-owned service-specific holding accounts with owner-only management.

Key responsibilities:
- Models define schema, constraints, and enumerations.
- Services enforce business rules, limits, and atomicity.
- Repositories provide safe, locked reads and writes.
- Documentation codifies rules for cross-module integration and compliance.

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [wallet_service.py:400-1150](file://app/wallet/services/wallet_service.py#L400-L1150)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [WALLET_ARCHITECTURE.md:1-405](file://app/wallet/WALLET_ARCHITECTURE.md#L1-L405)
- [ESCROW_ARCHITECTURE.md:1-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L1-L315)
- [PAYMENT_ARCHITECTURE.md:1-874](file://app/wallet/PAYMENT_ARCHITECTURE.md#L1-L874)

## Architecture Overview
The wallet module is the single source of truth for all financial events. Domain modules store only thin references to canonical transactions.

```mermaid
graph TB
Client["Client / Admin / Owner"]
Routes["Routes / API"]
WS["WalletService"]
AR["AccountRepository"]
LR["LedgerRepository"]
TM["TransactionModel"]
LM["LedgerEntryModel"]
AM["AccountModel"]
PM["PaymentGateway + Providers"]
DomA["Accommodation"]
DomT["Transport"]
DomE["Events"]
Client --> Routes
Routes --> WS
WS --> AR
WS --> LR
WS --> TM
WS --> LM
WS --> AM
WS --> PM
DomA --> WS
DomT --> WS
DomE --> WS
```

**Diagram sources**
- [WALLET_ARCHITECTURE.md:296-353](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L353)
- [PAYMENT_ARCHITECTURE.md:26-51](file://app/wallet/PAYMENT_ARCHITECTURE.md#L26-L51)
- [wallet_service.py:400-1150](file://app/wallet/services/wallet_service.py#L400-L1150)

## Detailed Component Analysis

### Ledger and Account Model
- EntryType defines DEBIT/CREDIT.
- LedgerEntryModel stores immutable legs with amount, currency, entry_type, and metadata.
- AccountModel defines ownership (user, organisation, platform, system), status, currency, freeze flags, volume counters, limits, and optional platform_account flag.
- Balance is always computed as sum(credits) - sum(debits) per account and currency.

```mermaid
classDiagram
class AccountModel {
+UUID id
+string account_number
+string account_name
+string account_description
+string owner_type
+BigInteger user_id
+BigInteger organisation_id
+boolean platform_account
+string account_type
+string status
+string currency
+boolean is_frozen
+numeric daily_volume
+numeric monthly_volume
+numeric daily_volume_limit
+numeric monthly_volume_limit
+numeric per_transaction_limit
+boolean require_dual_authorization
+jsonb extra_data
+freeze(reason, frozen_by)
+unfreeze()
}
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+string entry_type
+numeric amount
+string currency
+datetime created_at
+jsonb meta
}
class TransactionModel {
+UUID id
+string client_request_id
+string tx_type
+string status
+numeric amount
+string currency
+BigInteger user_id
+BigInteger recipient_user_id
+UUID account_id
+string external_reference
+string payment_provider
+string payment_method
+numeric fee_amount
+string fee_currency
+numeric conversion_rate
+numeric converted_amount
+string converted_currency
+jsonb tx_metadata
}
AccountModel "1" o-- "*" LedgerEntryModel : "has many"
TransactionModel "1" o-- "*" LedgerEntryModel : "has many"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)

### Transaction Processing and Atomicity
- Deposit credits an account, updates daily volume, records commission if applicable, logs audit, and marks transaction completed.
- Withdraw debits an account after balance check, updates volume, records commission if applicable, logs audit, and marks completed.
- Transfer locks both accounts in consistent order, verifies PIN when required, enforces limits and KYC/fraud checks, creates two ledger entries atomically, and marks completed.
- All operations use DB-enforced idempotency via unique client_request_id and wrap changes in a single transaction.

```mermaid
sequenceDiagram
participant C as "Caller"
participant WS as "WalletService"
participant AR as "AccountRepository"
participant LR as "LedgerRepository"
participant TX as "TransactionModel"
participant LE as "LedgerEntryModel"
C->>WS : deposit(account_id, amount, currency, client_request_id)
WS->>AR : get_by_id(account_id, for_update=True)
AR-->>WS : AccountModel
WS->>WS : KYC / Fraud / Limits checks
WS->>TX : get_or_create(client_request_id, ...)
alt already completed
TX-->>WS : existing completed transaction
WS-->>C : success (already_processed)
else new transaction
WS->>LE : post_entries(CREDIT)
WS->>LR : update daily volume
WS->>TX : update_status(COMPLETED)
WS-->>C : success
end
```

**Diagram sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [ledger_repository.py:26-89](file://app/wallet/repositories/ledger_repository.py#L26-L89)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1150](file://app/wallet/services/wallet_service.py#L971-L1150)

### Reconciliation and Balance Derivation
- Balances are derived by summing credits minus debits per account and currency.
- Volume queries compute outgoing debit totals over time windows for daily/monthly limit enforcement.
- Reconciliation is achieved by comparing derived balances against expected values and investigating mismatches through ledger history.

```mermaid
flowchart TD
Start(["Reconciliation Entry"]) --> Query["Query ledger entries for account + currency"]
Query --> SumCredits["Sum credits"]
SumCredits --> SumDebits["Sum debits"]
SumDebits --> Compute["Balance = Credits - Debits"]
Compute --> Compare{"Matches expected?"}
Compare --> |Yes| Done(["Reconciled"])
Compare --> |No| Investigate["Investigate mismatched entries"]
Investigate --> Fix["Correct or escalate"]
Fix --> Done
```

**Diagram sources**
- [ledger_repository.py:39-113](file://app/wallet/repositories/ledger_repository.py#L39-L113)
- [ledger_repository.py:115-181](file://app/wallet/repositories/ledger_repository.py#L115-L181)

**Section sources**
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)

### Escrow System
- Escrow accounts are platform-owned, service-isolated, and never auto-created.
- Each service type maps to a dedicated escrow account identified via extra_data.service_type.
- Funds are held until service delivery confirmation, then released to providers; platform commission is recorded separately.
- Owner-only routes manage creation, freeze/unfreeze, settings, and transaction history.

```mermaid
flowchart TD
Guest["Guest Payment"] --> Escrow["Platform Escrow Account"]
Escrow --> Release["Release to Provider Settlement"]
Escrow --> Commission["Record Platform Commission"]
Owner["Owner Dashboard"] --> Manage["Create / Freeze / Unfreeze Escrow"]
```

**Diagram sources**
- [ESCROW_ARCHITECTURE.md:14-24](file://app/wallet/ESCROW_ARCHITECTURE.md#L14-L24)
- [ESCROW_ARCHITECTURE.md:73-83](file://app/wallet/ESCROW_ARCHITECTURE.md#L73-L83)
- [ESCROW_ARCHITECTURE.md:158-170](file://app/wallet/ESCROW_ARCHITECTURE.md#L158-L170)
- [ESCROW_ARCHITECTURE.md:266-275](file://app/wallet/ESCROW_ARCHITECTURE.md#L266-L275)

**Section sources**
- [ESCROW_ARCHITECTURE.md:1-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L1-L315)

### Payment Method Integrations and Currency Handling
- Global payment methods are configured centrally; domain modules consume them and store only thin indexes linked to canonical transactions.
- Mobile money, card, and bank transfer flows integrate via a gateway abstraction; webhooks verify signatures and persist events.
- Currency conversion can occur at deposit time when deposit currency differs from account home currency; metadata captures original amounts and applied rates.

```mermaid
sequenceDiagram
participant Caller as "Domain Module"
participant GW as "PaymentGateway"
participant Prov as "Provider"
participant WS as "WalletService"
participant TX as "TransactionModel"
participant DOM as "Domain Index"
Caller->>GW : initiate_payment(method, amount, currency)
GW->>Prov : request
Prov-->>GW : callback/webhook
GW->>WS : deposit(...)
WS->>TX : create + ledger entries
WS-->>GW : success
GW-->>Caller : success
Caller->>DOM : store wallet_txn_id + status
```

**Diagram sources**
- [PAYMENT_ARCHITECTURE.md:130-224](file://app/wallet/PAYMENT_ARCHITECTURE.md#L130-L224)
- [PAYMENT_ARCHITECTURE.md:419-459](file://app/wallet/PAYMENT_ARCHITECTURE.md#L419-L459)
- [wallet_service.py:621-641](file://app/wallet/services/wallet_service.py#L621-L641)

**Section sources**
- [PAYMENT_ARCHITECTURE.md:1-874](file://app/wallet/PAYMENT_ARCHITECTURE.md#L1-L874)
- [wallet_service.py:621-641](file://app/wallet/services/wallet_service.py#L621-L641)

### Security Measures, Fraud Prevention, and Audit Trail
- KYC-based limits enforced before any financial operation.
- Transaction risk scoring evaluates amount, velocity, hourly limits, new recipients, IP, unusual patterns, and off-hours activity.
- Account freeze/thaw supported; frozen accounts block all operations.
- Identity verification required for sensitive actions; session-based verification with TTL.
- Suspicious activity monitoring creates alerts for admin review.
- Audit logging captures before/after states, actor, IP, user agent, and metadata.

```mermaid
flowchart TD
Tx["Financial Operation"] --> KYC["KYC Limit Check"]
KYC --> Fraud["Fraud Risk Score"]
Fraud --> Limits["Daily/Monthly Limits"]
Limits --> Freeze{"Account Frozen?"}
Freeze --> |Yes| Block["Block Operation"]
Freeze --> |No| Proceed["Proceed with Idempotent Write"]
Proceed --> Audit["Audit Log + Notification"]
```

**Diagram sources**
- [SECURITY_FRAUD_PREVENTION.md:23-149](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L23-L149)
- [wallet_service.py:642-652](file://app/wallet/services/wallet_service.py#L642-L652)
- [wallet_service.py:843-860](file://app/wallet/services/wallet_service.py#L843-L860)

**Section sources**
- [SECURITY_FRAUD_PREVENTION.md:1-250](file://app/wallet/SECURITY_FRAUD_PREVENTION.md#L1-L250)
- [wallet_service.py:642-652](file://app/wallet/services/wallet_service.py#L642-L652)
- [wallet_service.py:843-860](file://app/wallet/services/wallet_service.py#L843-L860)

### Practical Examples

#### Creating a Transaction (Deposit)
- Validate inputs, quantize amount, validate currency, check transaction limit.
- Resolve account by UUID, enforce ownership, check freeze.
- Optionally convert currency to account home currency and record FX metadata.
- Enforce KYC, fraud, daily, and monthly limits.
- Create idempotent transaction, post credit ledger entry, update daily volume, record commission if applicable, log audit, mark completed.

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

#### Handling a Payment (Withdraw)
- Validate inputs, quantize amount, validate currency, check transaction limit.
- Resolve account by UUID, enforce ownership, check freeze.
- Enforce KYC, fraud, and derive current balance; reject if insufficient.
- Enforce daily and monthly limits.
- Create idempotent transaction, post debit ledger entry, update daily volume, record commission if applicable, log audit, mark completed.

**Section sources**
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

#### Managing Escrow Accounts
- Owners create service-specific escrow accounts via owner dashboard or setup script.
- Escrow accounts are platform-owned and isolated by service type.
- Freezing stops new transactions; funds remain locked until unfrozen or manually released.
- Transfers from escrow to settlement and revenue follow platform policy.

**Section sources**
- [ESCROW_ARCHITECTURE.md:104-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L104-L118)
- [ESCROW_ARCHITECTURE.md:158-170](file://app/wallet/ESCROW_ARCHITECTURE.md#L158-L170)
- [ESCROW_ARCHITECTURE.md:266-275](file://app/wallet/ESCROW_ARCHITECTURE.md#L266-L275)

## Dependency Analysis
- WalletService depends on AccountRepository, LedgerRepository, TransactionModel, LedgerEntryModel, and AccountModel.
- Repositories depend on models and SQLAlchemy session.
- Payment integrations call WalletService to write canonical transactions; domain modules store thin indexes referencing wallet_txn_id.
- Enums define shared provider and method identifiers.

```mermaid
graph TB
WS["WalletService"] --> AR["AccountRepository"]
WS --> LR["LedgerRepository"]
WS --> TM["TransactionModel"]
WS --> LM["LedgerEntryModel"]
WS --> AM["AccountModel"]
AR --> AM
LR --> LM
PM["PaymentGateway"] --> WS
Dom["Domain Modules"] --> WS
```

**Diagram sources**
- [wallet_service.py:400-1150](file://app/wallet/services/wallet_service.py#L400-L1150)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [enums.py:1-24](file://app/wallet/enums.py#L1-L24)

**Section sources**
- [wallet_service.py:400-1150](file://app/wallet/services/wallet_service.py#L400-L1150)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [enums.py:1-24](file://app/wallet/enums.py#L1-L24)

## Performance Considerations
- Use row-level locking with consistent ordering to prevent deadlocks during multi-account operations.
- Prefer derived balance queries using indexed columns (account_id, currency, created_at).
- Keep transactions short and atomic; avoid long-running work inside database transactions.
- Offload notifications and heavy computations outside the committed transaction boundary.
- Leverage idempotency keys to eliminate duplicate charges without retries that mutate state.
- Cache read-heavy configuration (payment methods) at application boundaries where appropriate.
- Monitor webhook retry queues and dead-letter handling to avoid backpressure.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common symptoms and resolutions:
- RuntimeError: Wallet account not found — user has no account; activate wallet or choose another payment method.
- RuntimeError: Platform escrow account not found — environment variable missing or account not created; run setup script and set env var.
- Insufficient wallet balance — account balance less than charge amount; top up wallet or choose another payment method.
- AccountRepository.get_or_create() returns None — auto-creation disabled; create account explicitly via onboarding or setup script.
- NameError: name 'datetime' is not defined — pre-existing bug unrelated to wallet changes; fix in availability_service.py.

Additional checks:
- Verify idempotency key uniqueness and transaction status consistency.
- Confirm KYC levels and limits align with transaction size and frequency.
- Ensure webhook signature verification and PII scrubbing are enabled.
- Review audit logs for before/after states and actor attribution.

**Section sources**
- [WALLET_ARCHITECTURE.md:355-364](file://app/wallet/WALLET_ARCHITECTURE.md#L355-L364)
- [PAYMENT_ARCHITECTURE.md:645-671](file://app/wallet/PAYMENT_ARCHITECTURE.md#L645-L671)

## Conclusion
The wallet and payment foundation implements robust double-entry accounting with immutable transactions, derived balances, strict ownership and limit enforcement, and comprehensive audit trails. Escrow accounts isolate platform-held funds per service, while payment integrations funnel through a central gateway layer. Cross-module consumers reference canonical transactions via thin indexes, ensuring a single source of truth. Security and fraud controls are integrated into every transaction path, and operational practices emphasize idempotency, atomicity, and performance-safe patterns.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Key Data Structures Summary
- AccountModel: financial account with ownership, status, currency, freeze flags, volume counters, limits, and platform flags.
- LedgerEntryModel: immutable double-entry leg with amount, currency, entry_type, and metadata.
- TransactionModel: immutable transaction with DB-enforced idempotency, classification, fees, conversions, and metadata.

**Section sources**
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

### Operational Notes
- Run platform setup script to create platform organisation and accounts; capture PLATFORM_ORG_ID.
- Use owner-only routes to manage escrow accounts and settings.
- Maintain payment method catalogue centrally; domain modules consume it.
- Ensure webhook endpoints verify signatures and persist events for replay and auditing.

**Section sources**
- [WALLET_ARCHITECTURE.md:181-222](file://app/wallet/WALLET_ARCHITECTURE.md#L181-L222)
- [ESCROW_ARCHITECTURE.md:232-263](file://app/wallet/ESCROW_ARCHITECTURE.md#L232-L263)
- [PAYMENT_ARCHITECTURE.md:419-459](file://app/wallet/PAYMENT_ARCHITECTURE.md#L419-L459)