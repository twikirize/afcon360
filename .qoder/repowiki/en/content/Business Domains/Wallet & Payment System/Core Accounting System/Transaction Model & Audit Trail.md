# Transaction Model & Audit Trail

<cite>
**Referenced Files in This Document**
- [transaction.py](file://app/wallet/models/transaction.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [audit.py](file://app/wallet/models/audit.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [test_ledger_concurrency.py](file://tests/wallet/test_ledger_concurrency.py)
- [WALLET_IMPLEMENTATION_STATUS.md](file://Readme's/WALLET_IMPLEMENTATION_STATUS.md)
- [SECURITY_FIXES_COMPLETE.md](file://Readme's/SECURITY_FIXES_COMPLETE.md)
- [1784928111150-fix-travel-rule-fk-type.md](file://.kilo/plans/1784928111150-fix-travel-rule-fk-type.md)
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
This document explains the Transaction Model and its audit trail within the wallet subsystem. It focuses on how complete financial transactions are modeled, tracked through their lifecycle, reconciled against double-entry ledger records, and audited for compliance. The TransactionModel represents a single business transaction with idempotency guarantees, while related debit and credit entries are stored as LedgerEntryModel rows. AuditLogModel provides an immutable record of actions with before/after state snapshots. Together these components form the boundary between business operations (e.g., transfers, deposits, withdrawals) and accounting records.

## Project Structure
The transaction model lives under the wallet module alongside the ledger and audit models:
- TransactionModel: defines transaction classification, status, amounts, currencies, references, fees, conversion details, metadata, and lifecycle timestamps.
- LedgerEntryModel: immutable double-entry ledger lines tied to a transaction and account.
- AccountModel: financial accounts whose balances are derived from ledger entries.
- AuditLogModel: immutable audit trail linked to transactions and actors.

```mermaid
graph TB
subgraph "Wallet Models"
TM["TransactionModel<br/>transactions"]
LE["LedgerEntryModel<br/>ledger_entries"]
AC["AccountModel<br/>accounts"]
AL["AuditLogModel<br/>wallet_audit_logs"]
end
TM --> |"groups"| LE
LE --> |"belongs to"| AC
TM --> |"referenced by"| AL
```

**Diagram sources**
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)
- [ledger.py:161-381](file://app/wallet/models/ledger.py#L161-L381)
- [audit.py:15-135](file://app/wallet/models/audit.py#L15-L135)

**Section sources**
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [audit.py:1-206](file://app/wallet/models/audit.py#L1-L206)
- [WALLET_IMPLEMENTATION_STATUS.md:115-137](file://Readme's/WALLET_IMPLEMENTATION_STATUS.md#L115-L137)

## Core Components
- TransactionModel
  - Represents a complete financial transaction with DB-enforced idempotency via a unique client_request_id.
  - Tracks type (deposit, withdraw, transfer, fee, refund, adjustment), status (pending, completed, failed, cancelled), amount/currency, primary user, optional recipient, account reference, external references, payment provider/method, fees, FX conversion, flexible metadata, and lifecycle timestamps.
- LedgerEntryModel
  - Immutable double-entry line items (DEBIT/CREDIT) that always sum to zero per transaction.
  - Each entry links to a transaction and an account; balance is derived at query time.
- AccountModel
  - Financial account for users, organizations, platform, or system. Balance is never stored; it is computed from ledger entries.
- AuditLogModel
  - Immutable audit trail recording actor, action, description, before/after JSONB snapshots, request context, risk indicators, and timestamps. Linked to transactions when applicable.

Key responsibilities:
- TransactionModel: durable, idempotent transaction record with status tracking and metadata.
- LedgerEntryModel: authoritative accounting entries used for reconciliation and balance derivation.
- AuditLogModel: forensic audit trail with full context and immutability.

**Section sources**
- [transaction.py:18-195](file://app/wallet/models/transaction.py#L18-L195)
- [ledger.py:52-132](file://app/wallet/models/ledger.py#L52-L132)
- [ledger.py:134-381](file://app/wallet/models/ledger.py#L134-L381)
- [audit.py:15-135](file://app/wallet/models/audit.py#L15-L135)

## Architecture Overview
Transactions act as the boundary between business operations and accounting records. A typical flow creates one TransactionModel row and one or more LedgerEntryModel rows in a single database transaction. AuditLogModel rows are recorded inside the same transaction to ensure consistency.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "WalletService"
participant TxRepo as "TransactionRepository"
participant LedgerRepo as "LedgerRepository"
participant DB as "PostgreSQL"
Client->>Service : "Initiate operation (e.g., transfer)"
Service->>TxRepo : "Create TransactionModel (client_request_id unique)"
TxRepo->>DB : "INSERT transactions"
DB-->>TxRepo : "Transaction id"
Service->>LedgerRepo : "Create LedgerEntryModel rows (debit + credit)"
LedgerRepo->>DB : "INSERT ledger_entries"
Service->>DB : "Commit transaction"
Service->>DB : "INSERT wallet_audit_logs (same transaction)"
DB-->>Service : "Success"
Service-->>Client : "Result with transaction id"
```

**Diagram sources**
- [wallet_service.py:49-68](file://app/wallet/services/wallet_service.py#L49-L68)
- [ledger_repository.py:41-85](file://app/wallet/repositories/ledger_repository.py#L41-L85)
- [audit.py:15-135](file://app/wallet/models/audit.py#L15-L135)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

## Detailed Component Analysis

### TransactionModel: Lifecycle, Status Tracking, and Idempotency
- Lifecycle states: pending → completed | failed | cancelled.
- Status enforced by a check constraint; positive amount enforced by a check constraint.
- Idempotency: client_request_id is unique at the database level, preventing duplicate processing even under concurrency.
- Metadata and references: tx_metadata (JSONB), external_reference, payment_provider, payment_method, fees, FX conversion fields.
- Lifecycle timestamps: created_at, completed_at, failed_at, failure_reason.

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
- [transaction.py:28-34](file://app/wallet/models/transaction.py#L28-L34)
- [transaction.py:44-58](file://app/wallet/models/transaction.py#L44-L58)
- [transaction.py:66-84](file://app/wallet/models/transaction.py#L66-L84)

**Section sources**
- [transaction.py:18-195](file://app/wallet/models/transaction.py#L18-L195)

### LedgerEntryModel: Double-Entry Grouping and Reconciliation
- Every financial operation creates at least two entries (one DEBIT, one CREDIT).
- Entries link to a transaction and an account; amounts are strictly positive.
- Balance is derived by summing credits minus debits per account and currency.

```mermaid
flowchart TD
Start(["Start"]) --> CreateTx["Create TransactionModel"]
CreateTx --> CreateDebit["Create DEBIT LedgerEntryModel"]
CreateDebit --> CreateCredit["Create CREDIT LedgerEntryModel"]
CreateCredit --> Commit["Commit DB transaction"]
Commit --> Reconcile["Reconcile: SUM(CREDIT) - SUM(DEBIT) per account/currency"]
Reconcile --> End(["End"])
```

**Diagram sources**
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)
- [ledger_repository.py:41-85](file://app/wallet/repositories/ledger_repository.py#L41-L85)

**Section sources**
- [ledger.py:52-132](file://app/wallet/models/ledger.py#L52-L132)
- [ledger_repository.py:41-85](file://app/wallet/repositories/ledger_repository.py#L41-L85)

### AuditLogModel: Immutable Audit Trail
- Records who did what, when, and the before/after state.
- Links to transactions when applicable; includes IP address, user agent, request ID, risk score, AML flags, and review flags.
- Designed to be never updated or deleted, ensuring forensic integrity.

```mermaid
classDiagram
class AuditLogModel {
+id
+transaction_id
+actor_id
+action
+description
+before_state
+after_state
+ip_address
+user_agent
+request_id
+risk_score
+aml_flagged
+requires_review
+audit_metadata
+created_at
}
```

**Diagram sources**
- [audit.py:15-135](file://app/wallet/models/audit.py#L15-L135)

**Section sources**
- [audit.py:1-206](file://app/wallet/models/audit.py#L1-L206)

### WalletService Integration: Atomicity and Rollback Semantics
- WalletService orchestrates repositories for wallets, accounts, transactions, and ledger entries.
- All operations use database-level atomicity; no compensation logic—transactions either fully succeed or fully rollback.
- Audit logs are written inside the same transaction so failures roll back consistently.

```mermaid
sequenceDiagram
participant Svc as "WalletService"
participant TxR as "TransactionRepository"
participant LgR as "LedgerRepository"
participant DB as "DB Session"
Svc->>TxR : "Insert TransactionModel"
Svc->>LgR : "Insert LedgerEntryModel rows"
Svc->>DB : "Begin transaction"
DB-->>Svc : "In-memory session"
Svc->>DB : "Commit"
Note over Svc,DB : "If any step fails, entire transaction rolls back"
```

**Diagram sources**
- [wallet_service.py:49-68](file://app/wallet/services/wallet_service.py#L49-L68)
- [SECURITY_FIXES_COMPLETE.md:286-306](file://Readme's/SECURITY_FIXES_COMPLETE.md#L286-L306)

**Section sources**
- [wallet_service.py:29-68](file://app/wallet/services/wallet_service.py#L29-L68)
- [SECURITY_FIXES_COMPLETE.md:286-306](file://Readme's/SECURITY_FIXES_COMPLETE.md#L286-L306)

### Error Handling and Validation
- Duplicate idempotency key raises a domain error indicating the existing transaction id.
- Frozen wallets, limit exceedances, unsupported currencies, insufficient funds, missing transactions, and compliance blocks raise specific errors.
- Tests simulate DB errors mid-transaction to verify rollback behavior and balance preservation.

```mermaid
flowchart TD
A["Operation Request"] --> B{"Idempotency Key Exists?"}
B -- Yes --> E["Raise DuplicateTransactionError"]
B -- No --> C{"Limits / KYC / Compliance OK?"}
C -- No --> F["Raise LimitExceededError / ComplianceBlockError"]
C -- Yes --> D["Execute DB Transaction"]
D --> G{"Succeeded?"}
G -- No --> H["Rollback and Raise InsufficientBalanceError / other errors"]
G -- Yes --> I["Commit and Return Result"]
```

**Diagram sources**
- [exceptions.py:39-136](file://app/wallet/exceptions.py#L39-L136)
- [test_ledger_concurrency.py:420-450](file://tests/wallet/test_ledger_concurrency.py#L420-L450)

**Section sources**
- [exceptions.py:39-136](file://app/wallet/exceptions.py#L39-L136)
- [test_ledger_concurrency.py:420-450](file://tests/wallet/test_ledger_concurrency.py#L420-L450)

### Examples: Creating Transactions, Linking Ledger Entries, Querying Histories
- Creating a transaction:
  - Use WalletService to create a TransactionModel with a unique client_request_id.
  - The service writes ledger entries and audit logs within the same transaction.
- Linking ledger entries:
  - For each side of the money movement, insert a LedgerEntryModel row referencing the transaction and account.
- Querying histories:
  - Render transaction history views using TransactionModel fields such as status and created_at.
  - Compute balances by aggregating ledger entries per account and currency.

References:
- Transaction creation and orchestration: [wallet_service.py:49-68](file://app/wallet/services/wallet_service.py#L49-L68)
- Ledger balance calculation: [ledger_repository.py:41-85](file://app/wallet/repositories/ledger_repository.py#L41-L85)
- History templates: [overview.html:142-179](file://templates/wallet/overview.html#L142-L179), [transaction_history.html:137-180](file://templates/wallet/transaction_history.html#L137-L180)

**Section sources**
- [wallet_service.py:49-68](file://app/wallet/services/wallet_service.py#L49-L68)
- [ledger_repository.py:41-85](file://app/wallet/repositories/ledger_repository.py#L41-L85)
- [overview.html:142-179](file://templates/wallet/overview.html#L142-L179)
- [transaction_history.html:137-180](file://templates/wallet/transaction_history.html#L137-L180)

## Dependency Analysis
- TransactionModel depends on:
  - Users (via user_id and recipient_user_id)
  - Accounts (via account_id)
  - LedgerEntryModel (grouped by transaction_id)
  - AuditLogModel (linked by transaction_id)
- LedgerEntryModel depends on:
  - TransactionModel (transaction_id FK)
  - AccountModel (account_id FK)
- AuditLogModel depends on:
  - TransactionModel (transaction_id FK)
  - Users (actor_id FK)

```mermaid
graph LR
U["Users"] --> T["TransactionModel"]
A["AccountModel"] --> L["LedgerEntryModel"]
T --> L
T --> AL["AuditLogModel"]
U --> AL
```

**Diagram sources**
- [transaction.py:60-126](file://app/wallet/models/transaction.py#L60-L126)
- [ledger.py:80-126](file://app/wallet/models/ledger.py#L80-L126)
- [audit.py:33-53](file://app/wallet/models/audit.py#L33-L53)

**Section sources**
- [transaction.py:60-126](file://app/wallet/models/transaction.py#L60-L126)
- [ledger.py:80-126](file://app/wallet/models/ledger.py#L80-L126)
- [audit.py:33-53](file://app/wallet/models/audit.py#L33-L53)

## Performance Considerations
- Indexes:
  - Transactions: status, type, created_at, and indexes on foreign keys and client_request_id.
  - Ledger entries: account_id, transaction_id, currency, created_at, and composite index for balance queries.
  - Audit logs: transaction_id, actor_id, action, created_at, ip_address, and composite actor_time.
- Balance computation:
  - Aggregates credits and debits per account and currency; consider materialized views or caching for high-frequency reads if needed.
- Concurrency:
  - Database-level unique constraints and atomic transactions prevent races and partial updates.
  - Deadlock retries are supported by repository conventions.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate transaction due to idempotency:
  - Symptom: DuplicateTransactionError with existing transaction id.
  - Resolution: Use the returned transaction id; do not retry with the same client_request_id.
- Frozen wallet:
  - Symptom: WalletFrozenError.
  - Resolution: Unfreeze via admin workflow or wait for policy change.
- Limits exceeded:
  - Symptom: LimitExceededError with daily/monthly/per_transaction details.
  - Resolution: Adjust limits or split into smaller transactions.
- Insufficient funds:
  - Symptom: InsufficientBalanceError with required vs available amounts.
  - Resolution: Fund the account or reduce amount.
- Unsupported currency:
  - Symptom: UnsupportedCurrencyError with supported list.
  - Resolution: Convert or use a supported currency.
- Missing transaction:
  - Symptom: TransactionNotFoundError.
  - Resolution: Verify transaction id and access permissions.
- Compliance block:
  - Symptom: ComplianceBlockError with reason and rule name.
  - Resolution: Review compliance rules and adjust inputs.

Verification tips:
- Confirm balances match ledger sums:
  - Use tests to assert calculated balance equals ledger-derived balance.
- Ensure audit logs exist inside transactions:
  - Confirm audit rows are present only when the transaction commits.

**Section sources**
- [exceptions.py:39-136](file://app/wallet/exceptions.py#L39-L136)
- [test_ledger_concurrency.py:420-450](file://tests/wallet/test_ledger_concurrency.py#L420-L450)
- [test_ledger_concurrency.py:477-512](file://tests/wallet/test_ledger_concurrency.py#L477-L512)
- [SECURITY_FIXES_COMPLETE.md:286-306](file://Readme's/SECURITY_FIXES_COMPLETE.md#L286-L306)

## Conclusion
The TransactionModel, together with LedgerEntryModel and AuditLogModel, provides a robust foundation for financial transactions with strong idempotency, clear lifecycle states, and comprehensive auditability. Balances are derived from immutable ledger entries, ensuring reconciliation integrity. WalletService enforces atomicity and consistent rollback semantics, while explicit exceptions guide error handling. This design cleanly separates business operations from accounting records and supports compliance requirements through detailed, immutable audit trails.