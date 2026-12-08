# Ledger Repository & Balance Calculations

<cite>
**Referenced Files in This Document**
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [reconciliation_service.py](file://app/wallet/services/reconciliation_service.py)
- [db_retry.py](file://app/utils/db_retry.py)
- [redis_lock.py](file://app/utils/redis_lock.py)
- [test_ledger_concurrency.py](file://tests/wallet/test_ledger_concurrency.py)
- [conftest.py](file://tests/conftest.py)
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
This document explains the Ledger Repository and its role in atomic balance calculations and concurrent access handling for the wallet system. Balances are derived from ledger entries using SQL aggregation functions rather than stored values, ensuring a single source of truth and strong consistency. The repository pattern encapsulates all ledger operations, including balance calculation methods, transaction query builders, and bulk posting. We also cover concurrency patterns, database locking strategies, transaction isolation considerations, performance optimizations (indexes, batching), error handling with retries, and integration with SQLAlchemy sessions and connection pooling.

## Project Structure
The ledger subsystem is organized around models, repositories, services, and utilities:
- Models define immutable double-entry ledger records and financial accounts.
- The repository provides read-only derived balances and write helpers that participate in caller-managed transactions.
- Services orchestrate business flows, enforce limits, and coordinate repositories.
- Utilities provide retry logic and distributed locks for high-volume scenarios.

```mermaid
graph TB
subgraph "Wallet Module"
M["Models<br/>ledger.py"]
R["Repository<br/>ledger_repository.py"]
S["Services<br/>wallet_service.py<br/>reconciliation_service.py"]
U["Utilities<br/>db_retry.py<br/>redis_lock.py"]
end
S --> R
R --> M
S --> U
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [reconciliation_service.py:14-83](file://app/wallet/services/reconciliation_service.py#L14-L83)
- [db_retry.py:22-102](file://app/utils/db_retry.py#L22-L102)
- [redis_lock.py:21-60](file://app/utils/redis_lock.py#L21-L60)

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)
- [reconciliation_service.py:1-145](file://app/wallet/services/reconciliation_service.py#L1-L145)
- [db_retry.py:1-140](file://app/utils/db_retry.py#L1-L140)
- [redis_lock.py:1-61](file://app/utils/redis_lock.py#L1-L61)

## Core Components
- LedgerEntryModel: Immutable double-entry record with amount, entry type, currency, timestamps, and indexes optimized for balance queries.
- AccountModel: Financial account metadata; balances are never stored here.
- LedgerRepository: Encapsulates all ledger reads and writes; balances are computed via SQL aggregation.
- WalletService: Orchestrates wallet operations, enforces limits, and coordinates repositories within database transactions.
- ReconciliationService: Compares derived ledger balances against transaction history to detect drift.
- Retry and Lock Utilities: Provide deadlock-aware retries and distributed locking for cross-process safety.

Key responsibilities:
- Derive balances at query time using SUM(CREDIT) - SUM(DEBIT).
- Post multiple ledger entries atomically within a caller-managed session transaction.
- Enforce daily/monthly volume limits by querying ledger-derived volumes.
- Support pagination and filtering for ledger history and statements.

**Section sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [reconciliation_service.py:14-83](file://app/wallet/services/reconciliation_service.py#L14-L83)

## Architecture Overview
The architecture follows a repository pattern where all balance derivations occur in the database layer using SQL aggregation. Services compose repositories and utilities to implement business rules while preserving atomicity and consistency.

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
+jsonb meta
}
class AccountModel {
+UUID id
+string account_number
+string owner_type
+BigInteger user_id
+BigInteger organisation_id
+string account_type
+string status
+string currency
+boolean is_frozen
+decimal daily_volume
+decimal monthly_volume
}
class LedgerRepository {
+post_entries(entries) void
+get_balance(account_id, currency, as_of) Decimal
+get_balances(account_id) Dict
+get_daily_volume(account_id, currency, since) Decimal
+get_monthly_volume(account_id, currency, since) Decimal
+get_entries_for_transaction(transaction_id, limit) List
+get_account_ledger_history(account_id, currency, limit, offset) List
+validate_account_balance(account_id, currency, required_amount) bool
}
class WalletService {
+__init__(db_session)
+_check_daily_limit(...)
+_check_monthly_limit(...)
}
class ReconciliationService {
+run_daily_reconciliation() Dict
+_get_ledger_balance(account_id, currency) Decimal
+_get_transaction_balance(account_id, currency) Decimal
}
LedgerRepository --> LedgerEntryModel : "queries"
ReconciliationService --> LedgerEntryModel : "aggregates"
WalletService --> LedgerRepository : "uses"
WalletService --> AccountModel : "reads"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-380](file://app/wallet/models/ledger.py#L161-L380)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [reconciliation_service.py:14-83](file://app/wallet/services/reconciliation_service.py#L14-L83)

## Detailed Component Analysis

### LedgerRepository: Atomic Balance Calculations and Query Builders
LedgerRepository implements the repository pattern for ledger operations. All balance calculations use SQL aggregation over ledger entries, guaranteeing that balances reflect the true state of debits and credits.

Highlights:
- get_balance computes SUM(CREDIT) - SUM(DEBIT) with optional as-of timestamp filtering.
- get_balances returns per-currency balances grouped by currency.
- Volume methods compute outgoing debit totals over configurable windows.
- History and transaction queries support pagination and ordering.
- post_entries participates in the caller’s transaction boundary without committing.

```mermaid
flowchart TD
Start(["get_balance(account_id, currency, as_of)"]) --> BuildAgg["Build credit_sum and debit_sum aggregates"]
BuildAgg --> ApplyFilters["Filter by account_id and currency"]
ApplyFilters --> AsOfCheck{"as_of provided?"}
AsOfCheck --> |Yes| AddTimeFilter["Add created_at <= as_of"]
AsOfCheck --> |No| SkipTime["Skip time filter"]
AddTimeFilter --> Execute["Execute SELECT aggregate"]
SkipTime --> Execute
Execute --> Result["Return Decimal or zero"]
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)

### Models: Immutable Ledger Entries and Account Metadata
LedgerEntryModel defines immutable double-entry records with constraints and indexes tailored for balance queries. AccountModel holds account metadata and configuration but does not store balances.

Key points:
- Check constraints ensure positive amounts and valid entry types.
- Indexes include composite account+currency for efficient balance queries.
- Account number generation is handled via an event listener on insert.

```mermaid
erDiagram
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
ACCOUNTS {
uuid id PK
string account_number UK
string owner_type
bigint user_id FK
bigint organisation_id FK
string account_type
string status
string currency
boolean is_frozen
numeric daily_volume
numeric monthly_volume
}
ACCOUNTS ||--o{ LEDGER_ENTRIES : "has many entries"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-380](file://app/wallet/models/ledger.py#L161-L380)

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)

### WalletService: Transaction Orchestration and Limit Enforcement
WalletService composes repositories and enforces business rules such as daily and monthly limits. It uses ledger-derived volumes to make decisions, ensuring consistency with the ledger.

Highlights:
- Uses LedgerRepository.get_daily_volume and get_monthly_volume for authoritative volume checks.
- Integrates retry-on-deadlock decorator for robustness under concurrency.
- Coordinates WalletRepository, AccountRepository, TransactionRepository, and LedgerRepository within a single database transaction.

```mermaid
sequenceDiagram
participant Client as "Caller"
participant Service as "WalletService"
participant Repo as "LedgerRepository"
participant DB as "SQLAlchemy Session"
Client->>Service : initiate operation
Service->>Repo : get_daily_volume(account_id, currency)
Repo->>DB : execute aggregated query
DB-->>Repo : volume result
Repo-->>Service : volume
Service->>Service : enforce limits
Service->>Repo : post_entries(entries)
Service->>DB : commit transaction
Service-->>Client : success
```

**Diagram sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [wallet_service.py:119-165](file://app/wallet/services/wallet_service.py#L119-L165)
- [ledger_repository.py:115-181](file://app/wallet/repositories/ledger_repository.py#L115-L181)

**Section sources**
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)

### ReconciliationService: Drift Detection Between Ledger and Transactions
ReconciliationService compares derived ledger balances against transaction-based balances to detect mismatches. It logs issues and can notify stakeholders when drift is found.

Highlights:
- Computes ledger balance via SUM(CREDIT) - SUM(DEBIT).
- Computes transaction balance by aggregating completed transfers and deposits/withdrawals.
- Records mismatches and marks reconciliation runs complete or failed.

```mermaid
flowchart TD
Start(["run_daily_reconciliation()"]) --> LoadAccounts["Load all accounts"]
LoadAccounts --> ForEach{"For each account"}
ForEach --> |Yes| GetLedger["Compute ledger balance"]
GetLedger --> GetTx["Compute transaction balance"]
GetTx --> Compare{"Balances equal?"}
Compare --> |No| LogIssue["Record mismatch and alert"]
Compare --> |Yes| NextAccount["Next account"]
LogIssue --> NextAccount
NextAccount --> |More| ForEach
ForEach --> |No| Complete["Mark run completed"]
Complete --> End(["Done"])
```

**Diagram sources**
- [reconciliation_service.py:23-83](file://app/wallet/services/reconciliation_service.py#L23-L83)
- [reconciliation_service.py:83-145](file://app/wallet/services/reconciliation_service.py#L83-L145)

**Section sources**
- [reconciliation_service.py:1-145](file://app/wallet/services/reconciliation_service.py#L1-L145)

### Concurrency Control: Retries, Locks, and Isolation
High-volume financial operations require robust concurrency control:
- Database-level retries with exponential backoff handle deadlocks and transient errors.
- Distributed locks guard critical sections across processes.
- Test harness serializes test sessions using PostgreSQL advisory locks to avoid cross-session interference.

```mermaid
flowchart TD
Op(["Database Operation"]) --> Try["Attempt execution"]
Try --> Success{"Success?"}
Success --> |Yes| Return["Return result"]
Success --> |No| Classify["Classify error"]
Classify --> Deadlock{"Deadlock or transient?"}
Deadlock --> |Yes| Rollback["Rollback session"]
Rollback --> Backoff["Exponential backoff"]
Backoff --> Retry["Retry up to N times"]
Retry --> Try
Deadlock --> |No| Fail["Raise error"]
```

**Diagram sources**
- [db_retry.py:22-102](file://app/utils/db_retry.py#L22-L102)
- [redis_lock.py:21-60](file://app/utils/redis_lock.py#L21-L60)
- [conftest.py:198-262](file://tests/conftest.py#L198-L262)

**Section sources**
- [db_retry.py:1-140](file://app/utils/db_retry.py#L1-L140)
- [redis_lock.py:1-61](file://app/utils/redis_lock.py#L1-L61)
- [conftest.py:198-262](file://tests/conftest.py#L198-L262)

### Examples: Running Balances, Statements, and Reconciliation
- Running balances: Use LedgerRepository.get_balance with optional as_of to compute historical balances.
- Account statements: Use LedgerRepository.get_account_ledger_history with pagination and optional currency filters.
- Reconciliation: Use ReconciliationService.run_daily_reconciliation to compare ledger vs transaction balances and log mismatches.

These examples align with the repository methods and service flows described above.

**Section sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)
- [ledger_repository.py:207-239](file://app/wallet/repositories/ledger_repository.py#L207-L239)
- [reconciliation_service.py:23-83](file://app/wallet/services/reconciliation_service.py#L23-L83)

## Dependency Analysis
The ledger subsystem has clear boundaries:
- Models depend only on SQLAlchemy and enums.
- Repository depends on models and the shared db session.
- Services depend on repositories and utilities.
- Utilities are independent and reusable across modules.

```mermaid
graph LR
Models["Models (ledger.py)"] --> Repo["Repository (ledger_repository.py)"]
Repo --> ServiceA["WalletService (wallet_service.py)"]
Repo --> ServiceB["ReconciliationService (reconciliation_service.py)"]
UtilsA["Retry (db_retry.py)"] --> ServiceA
UtilsB["Lock (redis_lock.py)"] --> ServiceA
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [reconciliation_service.py:14-83](file://app/wallet/services/reconciliation_service.py#L14-L83)
- [db_retry.py:22-102](file://app/utils/db_retry.py#L22-L102)
- [redis_lock.py:21-60](file://app/utils/redis_lock.py#L21-L60)

**Section sources**
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)
- [reconciliation_service.py:1-145](file://app/wallet/services/reconciliation_service.py#L1-L145)
- [db_retry.py:1-140](file://app/utils/db_retry.py#L1-L140)
- [redis_lock.py:1-61](file://app/utils/redis_lock.py#L1-L61)

## Performance Considerations
- Index utilization: Composite index on account_id + currency accelerates balance queries; additional indexes on transaction_id, currency, and created_at support common filters and ordering.
- Aggregation in SQL: Using SUM and CASE avoids loading full row sets into application memory.
- Batching: post_entries accepts a list of entries to be added within a single transaction, reducing round-trips.
- Pagination: History queries use limit/offset to bound result sets.
- Caching: While balances are derived, consider caching derived results for read-heavy dashboards with appropriate invalidation strategies.
- Connection pooling: Ensure SQLAlchemy engine pool settings match workload; tune min/max pool sizes and timeouts for high concurrency.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Deadlocks under load: Wrap critical operations with retry_on_deadlock to automatically retry with exponential backoff and rollback aborted transactions.
- Lock acquisition failures: Use redis_lock context manager to acquire distributed locks safely; handle expiration gracefully.
- Test session conflicts: Tests serialize access to the test database using PostgreSQL advisory locks to prevent cross-session deadlocks.
- Slow queries: Verify indexes exist for account_id + currency and created_at; profile queries and adjust pagination.

**Section sources**
- [db_retry.py:22-102](file://app/utils/db_retry.py#L22-L102)
- [redis_lock.py:21-60](file://app/utils/redis_lock.py#L21-L60)
- [conftest.py:198-262](file://tests/conftest.py#L198-L262)

## Conclusion
The Ledger Repository ensures atomic, consistent balance calculations by deriving balances from immutable ledger entries using SQL aggregation. Combined with robust retry mechanisms, distributed locking, and careful indexing, the system supports high-volume financial operations while maintaining correctness. Services orchestrate these components within database transactions, enforcing limits and providing reconciliation capabilities to detect and report drift.

[No sources needed since this section summarizes without analyzing specific files]