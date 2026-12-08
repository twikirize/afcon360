# Double-Entry Ledger System

<cite>
**Referenced Files in This Document**
- [ledger.py](file://app/wallet/models/ledger.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [test_ledger_concurrency.py](file://tests/wallet/test_ledger_concurrency.py)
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

The double-entry ledger system is the financial core of the wallet module. It treats every monetary movement as a set of immutable ledger entries rather than mutable balance columns. The design follows three foundational rules:

- Never update a stored balance column directly.
- Always derive account balances from `ledger_entries` at query time.
- Treat every financial operation as one atomic database transaction with no compensation logic.

This document explains how debits and credits map to account types, how balances are calculated, how concurrent transactions are handled, and how high-volume operations remain safe and auditable.

## Project Structure

The ledger implementation lives under the wallet module and is organized by responsibility:

| Layer | Responsibility | Primary File |
|---|---|---|
| Domain models | Account, entry type, and immutable ledger record | [ledger.py](file://app/wallet/models/ledger.py) |
| Transaction model | Idempotent financial transaction envelope | [transaction.py](file://app/wallet/models/transaction.py) |
| Repository | Balance derivation, volume queries, and ledger persistence | [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py) |
| Service | Deposit, withdrawal, transfer, limits, audit, and atomicity | [wallet_service.py](file://app/wallet/services/wallet_service.py) |
| Tests | Concurrency, rollback, and derived-balance verification | [test_ledger_concurrency.py](file://tests/wallet/test_ledger_concurrency.py) |

```mermaid
graph TB
WalletService["WalletService<br/>deposit / withdraw / transfer"] --> LedgerRepository["LedgerRepository<br/>get_balance / post_entries"]
WalletService --> TransactionModel["TransactionModel<br/>idempotency + lifecycle"]
WalletService --> AccountModel["AccountModel<br/>owner + currency + status"]
LedgerRepository --> LedgerEntryModel["LedgerEntryModel<br/>debit or credit"]
WalletService --> AuditLogModel["AuditLogModel<br/>before_state / after_state"]
```

**Diagram sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [ledger_repository.py:16-24](file://app/wallet/repositories/ledger_repository.py#L16-L24)
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [transaction.py:18-34](file://app/wallet/models/transaction.py#L18-L34)

**Section sources**
- [ledger.py:1-38](file://app/wallet/models/ledger.py#L1-L38)
- [wallet_service.py:1-10](file://app/wallet/services/wallet_service.py#L1-L10)

## Core Components

### Debits, Credits, and the Accounting Equation

A double-entry transaction always records equal value on both sides. In this system:

- A **credit** increases an asset account or decreases a liability/equity account.
- A **debit** decreases an asset account or increases a liability/equity account.
- The accounting equation remains balanced because every operation posts paired entries through a single transaction.

The repository computes balance as:

```
balance = SUM(CREDIT) - SUM(DEBIT)
```

for a specific account and currency.

### Account Types

The model defines financial account classifications rather than strict GAAP account categories. The current classification includes:

| Account Type | Purpose |
|---|---|
| `user_wallet` | Individual user funds |
| `org_wallet` | Organisation funds |
| `revenue` | Platform revenue |
| `escrow` | Held funds pending settlement |
| `operations` | Operational platform funds |
| `settlement` | Settlement accounts |
| `reserve` | Reserve funds |

These types describe ownership and reporting context. They do not replace application-level validation that enforces whether a given business flow may debit or credit a particular account.

### Entry Model Structure

The ledger entry is intentionally minimal and immutable:

| Field | Meaning |
|---|---|
| `id` | Unique ledger row |
| `transaction_id` | Links all legs of one financial transaction |
| `account_id` | Target financial account |
| `entry_type` | `DEBIT` or `CREDIT` |
| `amount` | Positive amount only; enforced by database constraint |
| `currency` | Currency code for the leg |
| `created_at` | Immutable timestamp |
| `meta` | Optional JSONB metadata |

Database constraints enforce positive amounts and valid entry types. Indexes support balance, history, and transaction lookups.

### Validation Rules

Validation occurs at multiple layers:

1. **Database layer:** positive amounts, valid entry types, valid transaction statuses, and unique client request IDs.
2. **Repository layer:** balance calculation, daily/monthly volume derivation, and optional balance sufficiency checks.
3. **Service layer:** currency validation, per-transaction limits, KYC limits, fraud risk, freeze state, ownership, idempotency, and audit logging.

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger.py:150-159](file://app/wallet/models/ledger.py#L150-L159)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)
- [transaction.py:18-34](file://app/wallet/models/transaction.py#L18-L34)
- [transaction.py:36-58](file://app/wallet/models/transaction.py#L36-L58)

## Architecture Overview

The architecture separates domain models, repositories, and service orchestration.

```mermaid
classDiagram
class AccountModel {
+UUID id
+String owner_type
+BigInteger user_id
+BigInteger organisation_id
+String account_type
+String currency
+String status
+Boolean is_frozen
+freeze(reason, frozen_by)
+unfreeze()
}
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+String entry_type
+Decimal amount
+String currency
+DateTime created_at
+JSONB meta
}
class TransactionModel {
+UUID id
+String client_request_id
+String tx_type
+String status
+Decimal amount
+String currency
+BigInteger user_id
+BigInteger recipient_user_id
+JSONB tx_metadata
}
class LedgerRepository {
+post_entries(entries)
+get_balance(account_id, currency, as_of)
+get_balances(account_id)
+get_daily_volume(account_id, currency, since)
+get_monthly_volume(account_id, currency, since)
+validate_account_balance(account_id, currency, required_amount)
}
class WalletService {
+deposit(...)
+withdraw(...)
+transfer(...)
+get_balance(user_id)
+_check_daily_limit(...)
+_check_monthly_limit(...)
+_check_kyc_limits(...)
+_check_fraud_risk(...)
}
WalletService --> LedgerRepository : "uses"
WalletService --> TransactionModel : "creates"
WalletService --> AccountModel : "reads and locks"
LedgerRepository --> LedgerEntryModel : "persists and queries"
LedgerEntryModel --> TransactionModel : "references"
LedgerEntryModel --> AccountModel : "references"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-415](file://app/wallet/models/ledger.py#L161-L415)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)

## Detailed Component Analysis

### Ledger Entry Model

The ledger entry is the source of truth for money movements. Its key properties are:

- Entries are immutable once committed.
- Amounts must be positive.
- Entry types are restricted to debit or credit.
- Each entry references a transaction and an account.
- Indexes optimize balance, history, and transaction-based queries.

```mermaid
erDiagram
ACCOUNTS {
uuid id PK
string owner_type
bigint user_id
bigint organisation_id
string account_type
string currency
string status
boolean is_frozen
}
TRANSACTIONS {
uuid id PK
string client_request_id UK
string tx_type
string status
numeric amount
string currency
bigint user_id
bigint recipient_user_id
jsonb tx_metadata
}
LEDGER_ENTRIES {
uuid id PK
uuid transaction_id FK
uuid account_id FK
string entry_type
numeric amount
string currency
datetime created_at
jsonb meta
}
ACCOUNTS ||--o{ LEDGER_ENTRIES : "has many entries"
TRANSACTIONS ||--o{ LEDGER_ENTRIES : "produces entries"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-415](file://app/wallet/models/ledger.py#L161-L415)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

**Section sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

### Balance Derivation

Balance is never stored on the account row. Instead, the repository sums credited and debited amounts for the same account and currency.

```mermaid
flowchart TD
Start(["Balance Query"]) --> Filter["Filter ledger_entries<br/>by account_id and currency"]
Filter --> SumCredit["Sum CREDIT amounts"]
Filter --> SumDebit["Sum DEBIT amounts"]
SumCredit --> Subtract["Subtract DEBIT from CREDIT"]
SumDebit --> Subtract
Subtract --> Result{"Result NULL?"}
Result --> |Yes| Zero["Return zero"]
Result --> |No| Return["Return Decimal balance"]
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

The repository also supports:

- Multi-currency balance aggregation per account.
- Daily and monthly outgoing volume derived from debit entries.
- Optional historical balance as of a timestamp.
- Convenience balance sufficiency checking.

**Section sources**
- [ledger_repository.py:39-113](file://app/wallet/repositories/ledger_repository.py#L39-L113)
- [ledger_repository.py:115-181](file://app/wallet/repositories/ledger_repository.py#L115-L181)
- [ledger_repository.py:241-260](file://app/wallet/repositories/ledger_repository.py#L241-L260)

### Deposit Flow

A deposit credits the target account. The service performs validation, limit checks, idempotency resolution, ledger posting, audit logging, and completion marking inside one database transaction.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "WalletService.deposit"
participant TxRepo as "TransactionRepository"
participant LedgerRepo as "LedgerRepository"
participant DB as "Database"
Client->>Service : deposit(account_id, amount, currency, client_request_id)
Service->>Service : validate amount, currency, limits
Service->>DB : begin atomic transaction
Service->>TxRepo : get_or_create(client_request_id)
TxRepo->>DB : insert or return existing transaction
alt Already completed
Service->>LedgerRepo : get_balance(account_id, currency)
LedgerRepo->>DB : SUM(CREDIT) - SUM(DEBIT)
LedgerRepo-->>Service : balance
Service-->>Client : success with already_processed
else New transaction
Service->>LedgerRepo : post_entries([CREDIT])
LedgerRepo->>DB : insert ledger entry
Service->>Service : create audit log
Service->>TxRepo : mark COMPLETED
Service->>DB : commit
Service->>LedgerRepo : get_balance(account_id, currency)
LedgerRepo->>DB : SUM(CREDIT) - SUM(DEBIT)
LedgerRepo-->>Service : final balance
Service-->>Client : success with new_balance
end
```

**Diagram sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [ledger_repository.py:26-89](file://app/wallet/repositories/ledger_repository.py#L26-L89)

Key behaviors:

- Backward-compatible identifiers are resolved to the canonical `account_id`.
- Cross-currency deposits can convert into the account’s home currency.
- Duplicate client request IDs return the original completed result.
- Audit logs capture before and after balances.

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

### Withdrawal Flow

A withdrawal debits the sender’s account. Before posting, it verifies ownership, freeze state, KYC limits, fraud risk, available balance, daily limits, and monthly limits.

```mermaid
flowchart TD
Start(["Withdraw Request"]) --> Validate["Validate amount, currency, per-transaction limit"]
Validate --> Lock["Lock account by UUID"]
Lock --> Ownership{"Ownership or admin?"}
Ownership --> |No| Reject["Reject with permission error"]
Ownership --> |Yes| Freeze{"Account frozen?"}
Freeze --> |Yes| Frozen["Reject with frozen error"]
Freeze --> |No| Limits["Check KYC, fraud, daily, monthly limits"]
Limits --> Insufficient{"Derived balance >= amount?"}
Insufficient --> |No| InsufficientError["Reject insufficient balance"]
Insufficient --> |Yes| Idempotent["Resolve client_request_id"]
Idempotent --> Completed{"Already completed?"}
Completed --> |Yes| ReturnExisting["Return existing transaction and balance"]
Completed --> |No| PostDebit["Post DEBIT ledger entry"]
PostDebit --> Audit["Create audit log"]
Audit --> Complete["Mark transaction completed"]
Complete --> FinalBalance["Read final balance"]
FinalBalance --> End(["Return result"])
```

**Diagram sources**
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

**Section sources**
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

### Transfer Flow

A transfer is the clearest example of double-entry integrity. It debits the sender and credits the receiver within one transaction.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "WalletService.transfer"
participant FromAcc as "From Account"
participant ToAcc as "To Account"
participant LedgerRepo as "LedgerRepository"
participant DB as "Database"
Client->>Service : transfer(from_account_id, to_account_id, amount, currency, client_request_id)
Service->>Service : validate amount, currency, self-transfer guard
Service->>DB : begin atomic transaction
Service->>DB : lock both accounts in sorted order
Service->>Service : verify PIN when required
Service->>Service : check freeze, KYC, fraud, balance, daily, monthly limits
Service->>Service : resolve idempotency key
alt Reused key with different terms
Service-->>Client : duplicate transaction error
else Reused key matches
Service->>LedgerRepo : get_balance(from), get_balance(to)
LedgerRepo->>DB : SUM(CREDIT) - SUM(DEBIT)
LedgerRepo-->>Service : balances
Service-->>Client : success with already_processed
else New transfer
Service->>LedgerRepo : post_entries([DEBIT sender, CREDIT receiver])
LedgerRepo->>DB : insert two ledger entries
Service->>Service : optional platform fee entry
Service->>Service : create audit log
Service->>DB : commit
Service->>LedgerRepo : get_balance(from), get_balance(to)
LedgerRepo->>DB : SUM(CREDIT) - SUM(DEBIT)
LedgerRepo-->>Service : final balances
Service-->>Client : success with new balances
end
```

**Diagram sources**
- [wallet_service.py:971-1400](file://app/wallet/services/wallet_service.py#L971-L1400)
- [ledger_repository.py:26-89](file://app/wallet/repositories/ledger_repository.py#L26-L89)

Important guarantees:

- Both accounts are locked consistently to avoid deadlocks.
- Idempotency keys cannot be reused for different financial terms.
- A failed intermediate step rolls back both debit and credit.
- Final balances are read after commit using derived ledger values.

**Section sources**
- [wallet_service.py:971-1400](file://app/wallet/services/wallet_service.py#L971-L1400)

### Concurrent Transaction Handling

Concurrency safety comes from several mechanisms:

| Mechanism | Purpose |
|---|---|
| `db.begin()` | Groups all writes into one atomic transaction |
| Row locking via `for_update=True` | Prevents concurrent modification of the same account |
| Sorted account locking | Prevents deadlock during transfers |
| Unique `client_request_id` | Prevents double posting |
| Derived balance reads | Avoids stale cached balance columns |
| Deadlock retry decorator | Retries transient database conflicts |
| Rollback tests | Verify partial failures do not corrupt balances |

```mermaid
stateDiagram-v2
[*] --> Pending
Pending --> Completed : "all validations pass and entries posted"
Pending --> Failed : "validation or write failure"
Pending --> Cancelled : "business cancellation"
Completed --> [*]
Failed --> [*]
Cancelled --> [*]
```

**Diagram sources**
- [transaction.py:28-34](file://app/wallet/models/transaction.py#L28-L34)
- [wallet_service.py:599-600](file://app/wallet/services/wallet_service.py#L599-L600)
- [wallet_service.py:819-820](file://app/wallet/services/wallet_service.py#L819-L820)
- [wallet_service.py:1035-1036](file://app/wallet/services/wallet_service.py#L1035-L1036)

The concurrency test suite verifies that a simulated database error during ledger insertion does not leave inconsistent balances. After rollback, sender and receiver balances remain unchanged.

**Section sources**
- [test_ledger_concurrency.py:420-462](file://tests/wallet/test_ledger_concurrency.py#L420-L462)

### Practical Examples

#### Creating a Credit Entry

A credit entry represents incoming value. In practice, this is created by the deposit flow:

1. Resolve the target account.
2. Validate amount and currency.
3. Check limits and compliance.
4. Create or reuse a transaction.
5. Post a credit ledger entry.
6. Record audit information.
7. Mark the transaction completed.
8. Read the final derived balance.

#### Creating a Debit Entry

A debit entry represents outgoing value. In practice, this is created by withdrawal or transfer flows:

1. Resolve and lock the sender account.
2. Validate ownership and freeze state.
3. Check KYC, fraud, balance, and volume limits.
4. Create or reuse a transaction.
5. Post a debit ledger entry.
6. Record audit information.
7. Mark the transaction completed.
8. Read the final derived balance.

#### Calculating an Account Balance

Balance calculation is performed by querying all ledger entries for the account and currency:

1. Filter entries by `account_id` and `currency`.
2. Sum credited amounts.
3. Sum debited amounts.
4. Subtract debits from credits.
5. Return zero if no entries exist.

#### Ensuring Double-Entry Integrity

Integrity is maintained by:

- Requiring paired entries for multi-leg transactions.
- Using a shared `transaction_id` across all legs.
- Enforcing positive amounts and valid entry types.
- Running all changes inside one transaction.
- Reading balances from the ledger instead of stored columns.
- Testing rollback behavior explicitly.

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1400](file://app/wallet/services/wallet_service.py#L971-L1400)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)
- [ledger.py:66-78](file://app/wallet/models/ledger.py#L66-L78)

## Dependency Analysis

The wallet service depends on repositories, models, and external services.

```mermaid
graph LR
WalletService["WalletService"] --> AccountRepository["AccountRepository"]
WalletService --> TransactionRepository["TransactionRepository"]
WalletService --> LedgerRepository["LedgerRepository"]
WalletService --> CurrencyService["CurrencyService"]
WalletService --> CommissionService["CommissionService"]
WalletService --> KYCLimitService["KYCLimitService"]
WalletService --> FraudDetectionService["FraudDetectionService"]
WalletService --> FXService["FXService"]
LedgerRepository --> LedgerEntryModel["LedgerEntryModel"]
LedgerRepository --> AccountModel["AccountModel"]
WalletService --> TransactionModel["TransactionModel"]
```

**Diagram sources**
- [wallet_service.py:20-42](file://app/wallet/services/wallet_service.py#L20-L42)
- [ledger_repository.py:10-13](file://app/wallet/repositories/ledger_repository.py#L10-L13)

Coupling characteristics:

- The service orchestrates cross-cutting concerns such as limits, fraud detection, and FX conversion.
- The repository isolates SQL construction and balance derivation.
- Models define schema constraints and basic behavior.
- External services are invoked conditionally and wrapped so failures do not break core ledger operations.

Potential risks include:

- Tight coupling between service methods and multiple repositories.
- Conditional imports that can obscure runtime dependencies.
- Side effects such as notifications and commission recording outside the primary ledger write path.

**Section sources**
- [wallet_service.py:20-42](file://app/wallet/services/wallet_service.py#L20-L42)
- [ledger_repository.py:10-13](file://app/wallet/repositories/ledger_repository.py#L10-L13)

## Performance Considerations

High-volume financial workloads benefit from careful indexing and query design.

### Indexing Strategy

The ledger uses indexes for:

- Single-column account lookup.
- Transaction-based entry retrieval.
- Currency filtering.
- Time-based ordering.
- Composite account-and-currency balance queries.

Accounts also use indexes for owner, currency, type, status, and platform-scoped lookups.

### Query Complexity

Balance derivation is an aggregate query over ledger entries filtered by account and currency. Its cost grows with the number of entries for that account and currency. For high-volume accounts:

- Prefer pagination for history queries.
- Use `as_of` timestamps for historical snapshots.
- Avoid repeated full-account scans in tight loops.
- Keep currency scope narrow to reduce aggregation size.

### Atomic Operations

Atomicity reduces contention and prevents partial states. Recommended practices:

- Keep all ledger writes inside one transaction.
- Lock accounts before balance checks.
- Use unique client request IDs for idempotency.
- Retry transient deadlocks where appropriate.
- Avoid long-running side effects inside the critical section.

### Audit Trail Requirements

Every major operation creates an audit log with:

- Transaction identifier.
- Actor identity.
- Action description.
- Before and after balance state.
- IP address and user agent.
- Additional audit metadata.

This supports reconciliation, forensics, and regulatory review.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide

### Common Issues

| Symptom | Likely Cause | Resolution |
|---|---|---|
| Silent zero balance | Wrong ID type or wrong account lookup | Use internal user ID or account UUID and resolve by currency |
| Insufficient balance despite visible funds | Currency mismatch or stale balance cache | Ensure account and ledger currency match; always read derived balance |
| Duplicate charge risk | Missing idempotency key or non-atomic steps | Use unique `client_request_id` inside one transaction |
| Partial transfer | Intermediate write failure without rollback | Wrap debit and credit in one transaction |
| Frozen account rejection | Account freeze flag set | Unfreeze through account management or investigate compliance block |
| Limit exceeded | Daily, monthly, KYC, or per-transaction limit reached | Adjust limits or reduce amount |

### Debugging Steps

1. Confirm the account exists and belongs to the expected owner.
2. Confirm the requested currency matches the account currency.
3. Read the derived balance through the ledger repository.
4. Inspect ledger entries for the transaction ID.
5. Check transaction status and idempotency key.
6. Review audit logs for before and after balances.
7. Run rollback tests to confirm partial failures do not corrupt data.

**Section sources**
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1400](file://app/wallet/services/wallet_service.py#L971-L1400)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

## Conclusion

The double-entry ledger system derives financial truth from immutable ledger entries rather than mutable balance columns. Deposits credit accounts, withdrawals debit accounts, and transfers pair a debit with a credit inside one atomic transaction. Database constraints, idempotency keys, row locking, and comprehensive audit logs together preserve integrity under concurrency and high volume.

For future improvements, consider:

- Adding explicit account-type enforcement per business flow.
- Centralizing currency minor-unit handling.
- Expanding historical balance materialization for very high-volume accounts.
- Strengthening separation between financial writes and notification side effects.
- Extending automated reconciliation checks for cross-currency transfers.