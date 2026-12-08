# Core Accounting System

<cite>
**Referenced Files in This Document**
- [ledger.py](file://app/wallet/models/ledger.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [account_repository.py](file://app/wallet/repositories/account_repository.py)
- [transaction_repository.py](file://app/wallet/repositories/transaction_repository.py)
- [wallet_repository.py](file://app/wallet/repositories/wallet_repository.py)
- [ab6dd422c152_initial_schema.py](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py)
- [comprehensive_audit.py](file://app/audit/comprehensive_audit.py)
- [SECURITY_FIXES_COMPLETE.md](file://Readme's/SECURITY_FIXES_COMPLETE.md)
- [IMPLEMENTATION_REPORT.md](file://app/wallet/IMPLEMENTATION_REPORT.md)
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
This document explains the Core Accounting System focused on double-entry bookkeeping, account management, and transaction processing. It covers:
- The Ledger model that records immutable debit and credit entries as the single source of truth for balances.
- The Account model representing user wallets, agent accounts, and platform accounts with balance derived from ledger entries.
- The Transaction model providing audit trails, status tracking, and idempotency guarantees.
- Repositories implementing atomic operations, concurrent access handling, and reconciliation-friendly queries.
- Practical examples of creating journal entries, calculating balances, and maintaining accounting integrity.
- Database constraints, indexes, and performance optimization strategies for high-volume transactions.

## Project Structure
The core accounting subsystem lives under app/wallet and is composed of models, repositories, and supporting migrations and documentation.

```mermaid
graph TB
subgraph "Models"
L["LedgerEntryModel<br/>ledger.py"]
A["AccountModel<br/>ledger.py"]
T["TransactionModel<br/>transaction.py"]
end
subgraph "Repositories"
LR["LedgerRepository<br/>ledger_repository.py"]
AR["AccountRepository<br/>account_repository.py"]
TR["TransactionRepository<br/>transaction_repository.py"]
WR["WalletRepository<br/>wallet_repository.py"]
end
subgraph "Database"
M["Migrations<br/>initial schema"]
end
subgraph "Audit & Docs"
AUD["Comprehensive Audit Model<br/>comprehensive_audit.py"]
DOC["Implementation Report<br/>IMPLEMENTATION_REPORT.md"]
end
WR --> AR
WR --> LR
LR --> L
AR --> A
TR --> T
L --- T
A --- L
M --- L
M --- A
M --- T
AUD -.-> T
DOC -.-> A
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)
- [transaction.py:36-193](file://app/wallet/models/transaction.py#L36-L193)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)
- [ab6dd422c152_initial_schema.py:73-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L73-L93)
- [comprehensive_audit.py:74-106](file://app/audit/comprehensive_audit.py#L74-L106)
- [IMPLEMENTATION_REPORT.md:31-58](file://app/wallet/IMPLEMENTATION_REPORT.md#L31-L58)

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [transaction_repository.py:1-244](file://app/wallet/repositories/transaction_repository.py#L1-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)
- [ab6dd422c152_initial_schema.py:73-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L73-L93)
- [comprehensive_audit.py:74-106](file://app/audit/comprehensive_audit.py#L74-L106)
- [IMPLEMENTATION_REPORT.md:31-58](file://app/wallet/IMPLEMENTATION_REPORT.md#L31-L58)

## Core Components
- LedgerEntryModel: Immutable double-entry record. Every financial operation creates at least two entries (debit and credit). Balance is always derived from these entries.
- AccountModel: Financial account for users, organisations, platform, or system. Supports owner type, account type, currency, freeze state, volume counters, limits, and reporting fields. Balance is never stored; it is derived from ledger entries.
- TransactionModel: Immutable transaction record with DB-enforced idempotency via a unique client_request_id. Tracks lifecycle states, amounts, currencies, fees, conversions, and metadata.
- Repositories:
  - LedgerRepository: Posts entries and computes balances, volumes, and history purely from ledger_entries.
  - AccountRepository: Provides row-level locking, freeze/unfreeze, and volume updates.
  - TransactionRepository: Implements atomic get-or-create using PostgreSQL ON CONFLICT to prevent duplicate transactions.
  - WalletRepository: Orchestrates account lookup and ledger-based balance retrieval.

Key principles enforced by design:
- Never update a balance column directly.
- Balance = SUM(CREDIT) - SUM(DEBIT) computed at query time.
- Every financial operation is one transaction with zero compensation.

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger.py:134-400](file://app/wallet/models/ledger.py#L134-L400)
- [transaction.py:18-193](file://app/wallet/models/transaction.py#L18-L193)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)

## Architecture Overview
The accounting architecture follows strict double-entry rules with database-backed invariants and repository-driven operations.

```mermaid
classDiagram
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+String entry_type
+Numeric amount
+String currency
+DateTime created_at
+JSONB meta
}
class AccountModel {
+UUID id
+String account_number
+String account_name
+String owner_type
+BigInteger user_id
+BigInteger organisation_id
+Boolean platform_account
+String account_type
+String status
+String currency
+Boolean is_frozen
+Numeric daily_volume
+Numeric monthly_volume
+Numeric daily_volume_limit
+Numeric monthly_volume_limit
+Numeric per_transaction_limit
+Boolean require_dual_authorization
+Boolean verified
+JSONB extra_data
+DateTime created_at
+DateTime updated_at
+is_platform_account() bool
+display_type() string
+freeze(reason, frozen_by) void
+unfreeze() void
}
class TransactionModel {
+UUID id
+String client_request_id
+String tx_type
+String status
+Numeric amount
+String currency
+BigInteger user_id
+BigInteger recipient_user_id
+UUID account_id
+String external_reference
+String payment_provider
+String payment_method
+Numeric fee_amount
+String fee_currency
+Numeric conversion_rate
+Numeric converted_amount
+String converted_currency
+JSONB tx_metadata
+DateTime created_at
+DateTime completed_at
+DateTime failed_at
+Text failure_reason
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
class AccountRepository {
+get_by_id(account_id, for_update) AccountModel
+get_by_user_id(user_id, currency, for_update) AccountModel
+get_wallets_for_update(user_ids) List
+get_or_create(user_id, currency) AccountModel
+freeze_account(account_id, reason) bool
+unfreeze_account(account_id) bool
+reset_daily_volume(account_id) bool
+reset_monthly_volume(account_id) bool
+update_volume(account_id, amount, volume_type) bool
}
class TransactionRepository {
+get_or_create(client_request_id, tx_type, amount, currency, user_id, recipient_user_id, metadata) TransactionModel
+get_by_id(tx_id) TransactionModel
+get_by_client_request_id(client_request_id) TransactionModel
+get_by_external_reference(external_reference) TransactionModel
+update_status(tx_id, status, failure_reason) bool
+get_user_transactions(user_id, tx_type, status, limit, offset) List
+get_transaction_count(user_id, tx_type, status) int
}
class WalletRepository {
+get_or_create_by_user_id(user_id) AccountModel
+get_balance(user_id, currency) Dict
}
LedgerEntryModel --> TransactionModel : "belongs to"
LedgerEntryModel --> AccountModel : "affects"
LedgerRepository --> LedgerEntryModel : "reads/writes"
AccountRepository --> AccountModel : "reads/writes"
TransactionRepository --> TransactionModel : "reads/writes"
WalletRepository --> AccountRepository : "uses"
WalletRepository --> LedgerRepository : "uses"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)
- [transaction.py:36-193](file://app/wallet/models/transaction.py#L36-L193)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)

## Detailed Component Analysis

### Ledger Entry Model and Double-Entry Rules
- Purpose: Immutable record of each side of a financial movement.
- Constraints: Positive amounts only; valid entry types; indexed for fast queries.
- Indexes: Per-account, per-currency, per-transaction, and per-created_at; composite index supports balance queries.
- Integrity: Check constraints enforce domain rules at the database level.

```mermaid
flowchart TD
Start(["Create Journal Entries"]) --> Validate["Validate Amount > 0<br/>and Entry Type in {DEBIT,CREDIT}"]
Validate --> InsertDebit["Insert DEBIT entry<br/>for source account"]
InsertDebit --> InsertCredit["Insert CREDIT entry<br/>for destination account"]
InsertCredit --> Commit["Commit within caller transaction"]
Commit --> End(["Balance Derived Later"])
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger_repository.py:26-37](file://app/wallet/repositories/ledger_repository.py#L26-L37)

**Section sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ab6dd422c152_initial_schema.py:73-93](file://migrations/_retired_versions/ab6dd422c152_initial_schema.py#L73-L93)

### Account Model and Balance Derivation
- Purpose: Represents user wallets, agent accounts, and platform accounts.
- Ownership: Supports USER, ORGANISATION, PLATFORM, SYSTEM owners with consistency checks.
- Currency: One account per owner per currency; partial unique index for organisation wallets.
- Status and Freeze: Lifecycle states and freeze controls with audit fields.
- Volume and Limits: Daily/monthly counters and configurable limits; dual authorization flag.
- Reporting: Chart-of-accounts code, IFRS category, and extra JSONB metadata.
- Balance Rule: Balance is never stored; always derived from ledger_entries.

```mermaid
flowchart TD
Lookup["Lookup Account by user_id + currency"] --> Exists{"Account exists?"}
Exists -- "No" --> ReturnNone["Return None / handle missing"]
Exists -- "Yes" --> QueryLedger["Query ledger_entries for account + currency"]
QueryLedger --> SumCredits["SUM(CREDIT)"]
SumCredits --> SumDebits["SUM(DEBIT)"]
SumDebits --> Compute["Balance = SUM(CREDIT) - SUM(DEBIT)"]
Compute --> ReturnBalance["Return Decimal balance"]
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)

**Section sources**
- [ledger.py:134-400](file://app/wallet/models/ledger.py#L134-L400)
- [IMPLEMENTATION_REPORT.md:31-58](file://app/wallet/IMPLEMENTATION_REPORT.md#L31-L58)

### Transaction Model and Idempotency
- Purpose: Immutable transaction record with lifecycle tracking and rich metadata.
- Idempotency: Unique constraint on client_request_id prevents duplicates at the database level.
- Status Tracking: pending, completed, failed, cancelled with timestamps and optional failure reasons.
- Fees and FX: Fee amount/currency and optional conversion rate/amount/currency.
- Auditing: External references, payment provider/method, and flexible JSONB metadata.

```mermaid
sequenceDiagram
participant Client as "Client"
participant TXR as "TransactionRepository"
participant DB as "PostgreSQL"
participant LEDGER as "LedgerRepository"
participant ACCOUNT as "AccountRepository"
Client->>TXR : get_or_create(client_request_id, tx_type, amount, currency, ...)
TXR->>DB : INSERT ... ON CONFLICT DO NOTHING RETURNING
DB-->>TXR : New or existing TransactionModel
TXR->>ACCOUNT : Lock accounts (SELECT FOR UPDATE)
TXR->>LEDGER : post_entries([debit, credit])
LEDGER-->>TXR : Entries added to session
TXR->>DB : COMMIT (all changes atomic)
TXR-->>Client : TransactionModel
```

**Diagram sources**
- [transaction_repository.py:29-90](file://app/wallet/repositories/transaction_repository.py#L29-L90)
- [ledger_repository.py:26-37](file://app/wallet/repositories/ledger_repository.py#L26-L37)
- [account_repository.py:85-106](file://app/wallet/repositories/account_repository.py#L85-L106)

**Section sources**
- [transaction.py:18-193](file://app/wallet/models/transaction.py#L18-L193)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)

### Ledger Repository: Atomic Balance Calculations and Concurrent Access
- Posting: Adds entries to the current session without committing; callers manage transaction boundaries.
- Balance: Computes SUM(CREDIT) - SUM(DEBIT) using SQL CASE aggregation; supports as-of snapshots.
- Multi-Currency Balances: Groups by currency to return all balances for an account.
- Volumes: Sums debits over rolling windows for daily and monthly volume calculations.
- History: Retrieves recent entries for a transaction or account with pagination.
- Validation: Checks sufficient balance before debits.

```mermaid
flowchart TD
Input["Input: account_id, currency, as_of?"] --> BuildQuery["Build SELECT with SUM(CASE WHEN entry_type='CREDIT' THEN amount ELSE 0 END)<br/>- SUM(CASE WHEN entry_type='DEBIT' THEN amount ELSE 0 END)"]
BuildQuery --> Filter["WHERE account_id AND currency (+ created_at <= as_of)"]
Filter --> Execute["Execute query"]
Execute --> Result{"Scalar result?"}
Result -- "Yes" --> Return["Return Decimal"]
Result -- "No" --> Zero["Return Decimal('0')"]
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)

### Account Repository: Row-Level Locking and Safe Mutations
- Lookups: By ID or by user_id + currency; optional SELECT FOR UPDATE for safe mutations.
- Deadlock Prevention: Consistent lock ordering when acquiring multiple wallets.
- Freezing: Freeze/unfreeze with audit fields.
- Volume Counters: Reset and increment daily/monthly counters atomically.

```mermaid
flowchart TD
Start(["Mutate Account"]) --> Lock["SELECT ... WITH FOR UPDATE"]
Lock --> Update["Update fields (e.g., is_frozen, daily_volume)"]
Update --> Flush["Flush to session"]
Flush --> Commit["Caller commits transaction"]
Commit --> End(["Safe mutation complete"])
```

**Diagram sources**
- [account_repository.py:28-48](file://app/wallet/repositories/account_repository.py#L28-L48)
- [account_repository.py:85-106](file://app/wallet/repositories/account_repository.py#L85-L106)
- [account_repository.py:128-238](file://app/wallet/repositories/account_repository.py#L128-L238)

**Section sources**
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)

### Wallet Repository: Orchestration Layer
- Orchestrates account lookup and ledger-based balance retrieval.
- Returns structured balance info including existence flags and account identifiers.

**Section sources**
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)

## Dependency Analysis
- Models depend on SQLAlchemy and PostgreSQL-specific features (UUID, JSONB).
- Repositories depend on models and the shared db session.
- TransactionRepository uses PostgreSQL ON CONFLICT for idempotency.
- AccountRepository uses SELECT FOR UPDATE to avoid race conditions.
- LedgerRepository composes SQL aggregations for balance derivation.

```mermaid
graph LR
LR["LedgerRepository"] --> LM["LedgerEntryModel"]
AR["AccountRepository"] --> AM["AccountModel"]
TR["TransactionRepository"] --> TM["TransactionModel"]
WR["WalletRepository"] --> AR
WR --> LR
LM --- TM
AM --- LM
```

**Diagram sources**
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)
- [transaction.py:36-193](file://app/wallet/models/transaction.py#L36-L193)

**Section sources**
- [ledger_repository.py:1-260](file://app/wallet/repositories/ledger_repository.py#L1-L260)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [transaction_repository.py:1-244](file://app/wallet/repositories/transaction_repository.py#L1-L244)
- [wallet_repository.py:42-90](file://app/wallet/repositories/wallet_repository.py#L42-L90)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-400](file://app/wallet/models/ledger.py#L161-L400)
- [transaction.py:36-193](file://app/wallet/models/transaction.py#L36-L193)

## Performance Considerations
- Indexes:
  - ledger_entries: account_id, transaction_id, currency, created_at, and composite account_id+currency for balance queries.
  - transactions: status, tx_type, created_at, plus indexes on client_request_id, user_id, recipient_user_id, account_id, external_reference.
  - accounts: user_id, organisation_id, currency, owner_type, account_number, account_type, status, platform_account; partial unique index for organisation wallets.
- Aggregations:
  - Use SQL CASE aggregations inside a single query to compute balances and volumes efficiently.
- Concurrency:
  - Use SELECT FOR UPDATE with consistent ordering to prevent deadlocks.
  - Rely on DB-enforced unique constraints for idempotency.
- Partitioning and Archival:
  - For very high volume, consider partitioning ledger_entries by created_at and archiving historical data while keeping recent partitions hot.
- Query Patterns:
  - Prefer as-of queries for point-in-time balances.
  - Group-by-currency queries for multi-currency dashboards.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Duplicate Transactions:
  - Symptom: Repeated attempts with the same client_request_id.
  - Resolution: TransactionRepository uses ON CONFLICT DO NOTHING; ensure the unique constraint exists and is not bypassed.
- Incorrect Balances:
  - Symptom: Balance does not match expected value.
  - Resolution: Verify that all financial operations posted both debit and credit entries and that no direct balance writes occurred.
- Deadlocks:
  - Symptom: Intermittent lock timeouts during transfers.
  - Resolution: Ensure consistent lock ordering via get_wallets_for_update and use SELECT FOR UPDATE consistently.
- Missing Accounts:
  - Symptom: Balance queries return empty results.
  - Resolution: Confirm account creation during onboarding; WalletRepository returns existence flags when accounts are absent.
- Audit Gaps:
  - Symptom: Inconsistent audit logs after failures.
  - Resolution: Keep audit log writes inside the same transaction boundary so they roll back together with financial operations.

**Section sources**
- [transaction_repository.py:29-90](file://app/wallet/repositories/transaction_repository.py#L29-L90)
- [account_repository.py:85-106](file://app/wallet/repositories/account_repository.py#L85-L106)
- [wallet_repository.py:61-90](file://app/wallet/repositories/wallet_repository.py#L61-L90)
- [SECURITY_FIXES_COMPLETE.md:286-306](file://Readme's/SECURITY_FIXES_COMPLETE.md#L286-L306)

## Conclusion
The Core Accounting System enforces rigorous double-entry bookkeeping through immutable ledger entries, derived balances, and robust transaction semantics. Repositories provide atomic operations, concurrency safeguards, and efficient queries backed by targeted indexes and constraints. This design ensures accounting integrity, auditability, and scalability for high-volume financial operations.

[No sources needed since this section summarizes without analyzing specific files]