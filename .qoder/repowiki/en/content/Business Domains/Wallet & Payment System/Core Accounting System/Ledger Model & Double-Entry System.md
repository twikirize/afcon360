# Ledger Model & Double-Entry System

<cite>
**Referenced Files in This Document**
- [ledger.py](file://app/wallet/models/ledger.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ab6dd422c152_initial_schema.py](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py)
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
This document explains the double-entry ledger model that serves as the immutable source of truth for all financial balances. It covers the `LedgerEntryModel` class, the `EntryType` enum (DEBIT/CREDIT), database schema constraints and indexes, and the accounting rules that guarantee integrity: never update balance columns directly, always derive balances from ledger entries, and ensure every financial operation is atomic with zero compensation. It also provides examples of creating debit and credit entries, querying account balances through SUM operations, and maintaining accounting integrity under concurrent access.

## Project Structure
The ledger implementation lives in the wallet module:
- Models define immutable ledger records and accounts.
- Repository methods perform read and write operations against ledger entries.
- Services orchestrate transactions, enforce business rules, and post ledger entries atomically.

```mermaid
graph TB
subgraph "Wallet Module"
A["AccountModel<br/>Financial account"]
B["LedgerEntryModel<br/>Immutable ledger entry"]
C["EntryType<br/>DEBIT / CREDIT"]
D["LedgerRepository<br/>Balance derivation and posting"]
E["WalletService<br/>Atomic transaction orchestration"]
end
subgraph "Database"
F["accounts"]
G["transactions"]
H["ledger_entries"]
end
A --> |has many| B
B --> |belongs to| F
B --> |belongs to| G
D --> |reads/writes| B
E --> |uses| D
E --> |creates| B
```

**Diagram sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger_repository.py:16-89](file://app/wallet/repositories/ledger_repository.py#L16-L89)
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)

**Section sources**
- [ledger.py:1-131](file://app/wallet/models/ledger.py#L1-L131)
- [ledger_repository.py:1-89](file://app/wallet/repositories/ledger_repository.py#L1-L89)
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)

## Core Components
- EntryType: Enumerates DEBIT and CREDIT used by every ledger leg.
- LedgerEntryModel: Immutable record linking a transaction and an account, carrying amount, currency, timestamp, and optional metadata.
- AccountModel: Financial account metadata; balances are not stored here but derived from ledger entries.
- LedgerRepository: Provides safe posting and balance derivation using SQL aggregation over ledger entries.

Key responsibilities:
- Never mutate balance columns directly.
- Always create at least two ledger entries per transaction (debit + credit).
- Derive balances via SUM(CREDIT) - SUM(DEBIT).

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger_repository.py:16-89](file://app/wallet/repositories/ledger_repository.py#L16-L89)

## Architecture Overview
The ledger enforces double-entry bookkeeping through strict modeling and repository queries. Transactions are atomic, and balances are computed on demand.

```mermaid
classDiagram
class EntryType {
+DEBIT
+CREDIT
}
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+String entry_type
+Numeric(18,6) amount
+String currency
+DateTime created_at
+JSONB meta
+__repr__()
}
class AccountModel {
+UUID id
+String account_number
+String owner_type
+BigInteger user_id
+BigInteger organisation_id
+String account_type
+String status
+String currency
+Boolean is_frozen
+Numeric daily_volume
+Numeric monthly_volume
+is_platform_account() bool
+display_type() str
+freeze(reason, frozen_by) void
+unfreeze() void
}
class LedgerRepository {
+post_entries(entries) void
+get_balance(account_id, currency, as_of) Decimal
+get_balances(account_id) Dict[str, Decimal]
+get_daily_volume(account_id, currency, since) Decimal
+get_monthly_volume(account_id, currency, since) Decimal
+get_entries_for_transaction(transaction_id, limit) List[LedgerEntryModel]
+get_account_ledger_history(account_id, currency, limit, offset) List[LedgerEntryModel]
+validate_account_balance(account_id, currency, required_amount) bool
}
EntryType --> LedgerEntryModel : "used by"
LedgerEntryModel --> AccountModel : "references"
LedgerRepository --> LedgerEntryModel : "queries and posts"
```

**Diagram sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)

## Detailed Component Analysis

### LedgerEntryModel and EntryType
- EntryType defines DEBIT and CREDIT.
- LedgerEntryModel stores immutable legs of a transaction:
  - Primary key: UUID.
  - Foreign keys: transaction_id -> transactions.id, account_id -> accounts.id.
  - Validation: CHECK(amount > 0), CHECK(entry_type IN ('DEBIT','CREDIT', ...)).
  - Indexes: account_id, transaction_id, currency, created_at, composite (account_id, currency).

```mermaid
flowchart TD
Start(["Create LedgerEntryModel"]) --> ValidateAmount["Validate amount > 0"]
ValidateAmount --> ValidAmount{"Valid?"}
ValidAmount --> |No| Reject["Reject invalid amount"]
ValidAmount --> |Yes| SetEntryType["Set entry_type = DEBIT or CREDIT"]
SetEntryType --> Persist["Persist within caller's transaction"]
Persist --> End(["Done"])
Reject --> End
```

**Diagram sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)

### Database Schema and Constraints
- Table: ledger_entries
  - Columns: id (UUID PK), transaction_id (UUID FK), account_id (UUID FK), entry_type (VARCHAR), amount (NUMERIC(18,6)), currency (VARCHAR), created_at (TIMESTAMP WITH TIME ZONE), meta (JSONB).
  - Constraints:
    - ck_ledger_amount_positive: amount > 0.
    - ck_ledger_entry_type_valid: entry_type restricted to DEBIT/CREDIT variants.
    - Foreign keys with CASCADE delete to transactions and accounts.
  - Indexes:
    - ix_ledger_account_id
    - ix_ledger_transaction_id
    - ix_ledger_currency
    - ix_ledger_created_at
    - ix_ledger_account_currency (composite for balance queries)

```mermaid
erDiagram
LEDGER_ENTRIES {
uuid id PK
uuid transaction_id FK
uuid account_id FK
varchar entry_type
numeric amount
varchar currency
timestamp created_at
jsonb meta
}
ACCOUNTS {
uuid id PK
string account_number UK
string owner_type
bigint user_id
bigint organisation_id
string account_type
string status
string currency
boolean is_frozen
numeric daily_volume
numeric monthly_volume
}
TRANSACTIONS {
uuid id PK
string type
decimal amount
string currency
timestamp created_at
}
LEDGER_ENTRIES ||--|| ACCOUNTS : "account_id"
LEDGER_ENTRIES ||--|| TRANSACTIONS : "transaction_id"
```

**Diagram sources**
- [ab6dd422c152_initial_schema.py:74-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L74-L93)
- [8a0deccce6f6_initial_full_schema_baseline.py:1368-1376](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py#L1368-L1376)

**Section sources**
- [ab6dd422c152_initial_schema.py:74-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L74-L93)
- [8a0deccce6f6_initial_full_schema_baseline.py:1368-1376](file://migrations/_retired_versions/8a0deccce6f6_initial_full_schema_baseline.py#L1368-L1376)

### Balance Derivation Rules
- Rule: Never update balance columns directly.
- Rule: Balance = SUM(CREDIT) - SUM(DEBIT) over ledger_entries for the given account and currency.
- Optional time-bounded balance via as_of timestamp.

```mermaid
flowchart TD
QStart(["Query Balance"]) --> BuildCredit["SUM(CASE WHEN entry_type='CREDIT' THEN amount ELSE 0 END)"]
BuildCredit --> BuildDebit["SUM(CASE WHEN entry_type='DEBIT' THEN amount ELSE 0 END)"]
BuildDebit --> Compute["credit_sum - debit_sum"]
Compute --> Filter["WHERE account_id = ? AND currency = ?"]
Filter --> OptionalTime{"as_of provided?"}
OptionalTime --> |Yes| AddTime["AND created_at <= as_of"]
OptionalTime --> |No| ReturnResult["Return result or 0"]
AddTime --> ReturnResult
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

### Atomic Transaction Flow: Deposit and Withdrawal
- Deposit flow:
  - Create transaction record.
  - Post one CREDIT ledger entry to the recipient account.
  - Update daily volume counters.
  - Audit log and mark transaction completed.
- Withdrawal flow:
  - Lock account row.
  - Validate ownership, freeze state, KYC limits, fraud risk, and sufficient balance.
  - Ensure idempotency via client_request_id.
  - Post one DEBIT ledger entry.
  - Update daily volume counters.
  - Audit log and mark transaction completed.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "WalletService"
participant Repo as "LedgerRepository"
participant DB as "Database"
Client->>Service : deposit(account_id, amount, currency)
Service->>DB : begin transaction
Service->>DB : create transaction record
Service->>Repo : post_entries([LedgerEntryModel(CREDIT)])
Repo->>DB : insert ledger entry
Service->>DB : update daily volume
Service->>DB : audit log
Service->>DB : mark transaction COMPLETED
Service->>DB : commit
Service-->>Client : success + new_balance
Client->>Service : withdraw(account_id, amount, currency)
Service->>DB : begin transaction
Service->>DB : SELECT FOR UPDATE account
Service->>Repo : get_balance(account_id, currency)
Repo->>DB : SUM(CREDIT)-SUM(DEBIT)
DB-->>Repo : balance
Repo-->>Service : balance
Service->>DB : validate limits and idempotency
Service->>Repo : post_entries([LedgerEntryModel(DEBIT)])
Repo->>DB : insert ledger entry
Service->>DB : update daily volume
Service->>DB : audit log
Service->>DB : mark transaction COMPLETED
Service->>DB : commit
Service-->>Client : success + new_balance
```

**Diagram sources**
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)
- [wallet_service.py:819-910](file://app/wallet/services/wallet_service.py#L819-L910)
- [ledger_repository.py:26-89](file://app/wallet/repositories/ledger_repository.py#L26-L89)

**Section sources**
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)
- [wallet_service.py:819-910](file://app/wallet/services/wallet_service.py#L819-L910)

### Examples of Creating Entries and Querying Balances
- Creating a credit entry:
  - Construct LedgerEntryModel with entry_type=EntryType.CREDIT, link to transaction_id and account_id, set amount and currency, then call post_entries within a transaction.
- Creating a debit entry:
  - Construct LedgerEntryModel with entry_type=EntryType.DEBIT, same linkage and validation, then call post_entries within a transaction.
- Querying account balance:
  - Use get_balance(account_id, currency, as_of?) to compute SUM(CREDIT) - SUM(DEBIT) filtered by account and currency.

These patterns are implemented in the service layer and repository respectively.

**Section sources**
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)
- [wallet_service.py:883-897](file://app/wallet/services/wallet_service.py#L883-L897)
- [ledger_repository.py:26-89](file://app/wallet/repositories/ledger_repository.py#L26-L89)

## Dependency Analysis
- EntryType is consumed by LedgerEntryModel and repository queries.
- LedgerRepository depends on LedgerEntryModel and performs SQL aggregation.
- WalletService orchestrates business logic and uses LedgerRepository to post entries and derive balances.
- Database-level foreign keys ensure referential integrity between ledger_entries, accounts, and transactions.

```mermaid
graph LR
EntryType["EntryType"] --> LedgerEntryModel["LedgerEntryModel"]
LedgerEntryModel --> LedgerRepository["LedgerRepository"]
LedgerRepository --> WalletService["WalletService"]
LedgerEntryModel --> Accounts["accounts"]
LedgerEntryModel --> Transactions["transactions"]
```

**Diagram sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger_repository.py:16-89](file://app/wallet/repositories/ledger_repository.py#L16-L89)
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger_repository.py:16-89](file://app/wallet/repositories/ledger_repository.py#L16-L89)
- [wallet_service.py:670-752](file://app/wallet/services/wallet_service.py#L670-L752)

## Performance Considerations
- Composite index (account_id, currency) accelerates balance queries that filter by both fields.
- Individual indexes on account_id, transaction_id, currency, and created_at support common query patterns such as history retrieval and time-bounded balances.
- Amount validation at the database level prevents negative or zero amounts, reducing application-side checks.
- Using SUM(CASE...) avoids materializing full ledgers into memory; results are aggregated in the database.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Insufficient balance errors occur when SUM(CREDIT) - SUM(DEBIT) < requested amount. Verify ledger entries exist and are correctly posted.
- Idempotency failures can arise if client_request_id is reused incorrectly; ensure unique request IDs per intended operation.
- Concurrency issues are mitigated by row-level locking during withdrawals and by deriving balances inside the same transaction.
- Constraint violations:
  - ck_ledger_amount_positive: ensure amount > 0.
  - ck_ledger_entry_type_valid: ensure entry_type is DEBIT or CREDIT.

**Section sources**
- [wallet_service.py:819-910](file://app/wallet/services/wallet_service.py#L819-L910)
- [ab6dd422c152_initial_schema.py:74-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L74-L93)

## Conclusion
The ledger model enforces double-entry bookkeeping by making ledger entries immutable and authoritative. Balances are always derived from these entries using precise SQL aggregation, protected by strong database constraints and indexes. Every financial operation is wrapped in an atomic transaction with no compensation steps, ensuring consistency and auditability. Following these rules guarantees accounting integrity even under concurrent access.

[No sources needed since this section summarizes without analyzing specific files]