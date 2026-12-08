# Wallet Service Integration

<cite>
**Referenced Files in This Document**
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [account_repository.py](file://app/wallet/repositories/account_repository.py)
- [wallet_repository.py](file://app/wallet/repositories/wallet_repository.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [transaction_repository.py](file://app/wallet/repositories/transaction_repository.py)
- [WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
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
10. [Appendices](#appendices)

## Introduction
This document explains how the core accounting system integrates with higher-level wallet operations through the WalletService class and its supporting repositories and models. It focuses on:
- Creating accounts and validating ownership
- Processing deposits, withdrawals, and transfers
- Managing balances derived from a double-entry ledger
- Converting business transactions into immutable ledger entries
- Error handling, validation, idempotency, and rollback behavior
- Security, authorization, KYC, fraud checks, and audit logging
- Integration points with payment processors, escrow systems, and reporting services

The design enforces that money integrity is guaranteed by the database, not application logic. Balances are never stored; they are always derived from ledger entries at query time.

## Project Structure
The wallet integration spans several layers:
- Service layer: WalletService orchestrates business rules, limits, compliance, and atomicity
- Repository layer: AccountRepository, LedgerRepository, TransactionRepository encapsulate data access
- Model layer: AccountModel and LedgerEntryModel define the financial schema and constraints
- Documentation: Architecture and implementation reports describe platform accounts, escrow, and cross-module integration

```mermaid
graph TB
WS["WalletService"] --> AR["AccountRepository"]
WS --> LR["LedgerRepository"]
WS --> TR["TransactionRepository"]
WS --> CR["CurrencyService"]
AR --> AM["AccountModel"]
LR --> LE["LedgerEntryModel"]
TR --> TM["TransactionModel"]
WS --> CS["CommissionService"]
WS --> FX["FXService"]
```

**Diagram sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [account_repository.py:18-26](file://app/wallet/repositories/account_repository.py#L18-L26)
- [ledger_repository.py:16-24](file://app/wallet/repositories/ledger_repository.py#L16-L24)
- [transaction_repository.py:18-27](file://app/wallet/repositories/transaction_repository.py#L18-L27)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

**Section sources**
- [WALLET_ARCHITECTURE.md:1-405](file://app/wallet/WALLET_ARCHITECTURE.md#L1-L405)
- [IMPLEMENTATION_REPORT.md:1-539](file://app/wallet/IMPLEMENTATION_REPORT.md#L1-L539)

## Core Components
- WalletService: Central service for deposit, withdraw, transfer, balance, and admin helpers. It enforces limits, KYC, fraud checks, idempotency, and audit logging within single database transactions.
- AccountRepository: Reads and locks accounts, freezes/unfreezes, updates volume counters, and prevents auto-creation.
- LedgerRepository: Posts ledger entries and computes balances, daily/monthly volumes, and history.
- TransactionRepository: Provides DB-enforced idempotency via unique client_request_id and status transitions.
- AccountModel and LedgerEntryModel: Define account ownership, types, statuses, and immutable double-entry records.

Key responsibilities:
- No direct balance column updates; all changes go through ledger entries
- Atomic transactions with no compensation logic
- Ownership checks, freeze checks, limit checks, KYC, fraud scoring
- Audit logs and optional notifications outside committed transactions

**Section sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

## Architecture Overview
The wallet module treats the ledger as the source of truth. Business operations (deposit, withdraw, transfer) are converted into one or more ledger entries inside a single transaction. Balances are computed by summing credits minus debits per account and currency.

```mermaid
sequenceDiagram
participant Client as "Client"
participant WS as "WalletService"
participant AR as "AccountRepository"
participant TR as "TransactionRepository"
participant LR as "LedgerRepository"
participant DB as "Database"
Client->>WS : "transfer(from_account_id, to_account_id, amount, currency, client_request_id)"
WS->>AR : "get_by_id(from/to, for_update=True)"
AR->>DB : "SELECT ... FOR UPDATE"
DB-->>AR : "Account rows"
WS->>TR : "get_or_create(client_request_id, TRANSFER, ...)"
TR->>DB : "INSERT ON CONFLICT DO NOTHING"
DB-->>TR : "Transaction row"
WS->>LR : "post_entries([DEBIT sender, CREDIT receiver])"
LR->>DB : "INSERT ledger entries"
WS->>TR : "update_status(COMPLETED)"
WS-->>Client : "Result with new balances"
```

**Diagram sources**
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)
- [account_repository.py:28-48](file://app/wallet/repositories/account_repository.py#L28-L48)
- [transaction_repository.py:29-90](file://app/wallet/repositories/transaction_repository.py#L29-L90)
- [ledger_repository.py:26-38](file://app/wallet/repositories/ledger_repository.py#L26-L38)

## Detailed Component Analysis

### WalletService: Deposit Flow
Deposit credits an account, validates inputs, applies FX conversion if needed, enforces KYC and fraud checks, ensures idempotency, posts a credit ledger entry, updates daily volume, optionally records commission, writes audit log, marks transaction completed, and returns final balance.

```mermaid
flowchart TD
Start(["deposit()"]) --> Validate["Validate amount, currency, limits"]
Validate --> Resolve["Resolve account_id or user_id"]
Resolve --> Lock["Lock account (for_update)"]
Lock --> FreezeCheck{"Account frozen?"}
FreezeCheck --> |Yes| RaiseFrozen["Raise WalletFrozenError"]
FreezeCheck --> |No| FX{"Currency differs from account?"}
FX --> |Yes| Convert["Convert amount to account currency"]
FX --> |No| KYC["_check_kyc_limits()"]
Convert --> KYC
KYC --> Fraud["_check_fraud_risk()"]
Fraud --> DailyLimit["_check_daily_limit()"]
DailyLimit --> MonthlyLimit["_check_monthly_limit()"]
MonthlyLimit --> Idem["get_or_create(client_request_id)"]
Idem --> Exists{"Already completed?"}
Exists --> |Yes| ReturnExisting["Return existing result"]
Exists --> |No| PostCredit["Post CREDIT ledger entry"]
PostCredit --> UpdateVol["Update daily volume"]
UpdateVol --> Commission["Optional commission recording"]
Commission --> Audit["Write audit log"]
Audit --> Complete["Mark transaction COMPLETED"]
Complete --> FinalBalance["Compute final balance"]
FinalBalance --> Notify["Fire-and-forget notification"]
Notify --> End(["Return success"])
```

**Diagram sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

### WalletService: Withdrawal Flow
Withdrawal debits an account after verifying ownership, freeze state, KYC, fraud risk, derived balance, and operational limits. It then creates a debit ledger entry, updates daily volume, optionally records commission, writes audit log, marks transaction completed, and returns final balance.

```mermaid
flowchart TD
Start(["withdraw()"]) --> Validate["Validate amount, currency, limits"]
Validate --> Lock["Lock account (for_update)"]
Lock --> FreezeCheck{"Account frozen?"}
FreezeCheck --> |Yes| RaiseFrozen["Raise WalletFrozenError"]
FreezeCheck --> |No| KYC["_check_kyc_limits()"]
KYC --> Fraud["_check_fraud_risk()"]
Fraud --> Balance["Derived balance check"]
Balance --> LimitDaily["_check_daily_limit()"]
LimitDaily --> LimitMonthly["_check_monthly_limit()"]
LimitMonthly --> Idem["get_or_create(client_request_id)"]
Idem --> Exists{"Already completed?"}
Exists --> |Yes| ReturnExisting["Return existing result"]
Exists --> |No| PostDebit["Post DEBIT ledger entry"]
PostDebit --> UpdateVol["Update daily volume"]
UpdateVol --> Commission["Optional commission recording"]
Commission --> Audit["Write audit log"]
Audit --> Complete["Mark transaction COMPLETED"]
Complete --> FinalBalance["Compute final balance"]
FinalBalance --> Notify["Fire-and-forget notification"]
Notify --> End(["Return success"])
```

**Diagram sources**
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

**Section sources**
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

### WalletService: Transfer Flow
Transfer moves funds between two accounts atomically. It verifies PIN for user-initiated transfers, locks both accounts consistently, validates terms for idempotency, checks freeze states, applies KYC and fraud checks, handles cross-currency conversion, checks derived balance, enforces limits, posts debit and credit ledger entries, optionally posts platform fee, updates daily volume, writes audit log, marks transaction completed, and returns new balances.

```mermaid
sequenceDiagram
participant Client as "Client"
participant WS as "WalletService"
participant AR as "AccountRepository"
participant TR as "TransactionRepository"
participant LR as "LedgerRepository"
participant FX as "FXService"
Client->>WS : "transfer(from, to, amount, currency, client_request_id)"
WS->>WS : "PIN verification (user-initiated)"
WS->>AR : "get_by_id(sorted IDs, for_update=True)"
AR-->>WS : "from_account, to_account"
WS->>TR : "get_or_create(client_request_id, TRANSFER, ...)"
TR-->>WS : "Transaction row"
WS->>FX : "Get rate if currencies differ"
FX-->>WS : "Rate"
WS->>LR : "post_entries([DEBIT from, CREDIT to, optional fee])"
LR-->>WS : "Entries posted"
WS->>TR : "update_status(COMPLETED)"
WS-->>Client : "Result with new balances"
```

**Diagram sources**
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

**Section sources**
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

### Data Models and Constraints
AccountModel defines ownership, type, status, freeze metadata, limits, and identifiers. LedgerEntryModel defines immutable double-entry records with positive amounts and valid entry types. Database constraints enforce single-owner consistency, owner-type consistency, and positive ledger amounts.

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
+string frozen_reason
+datetime frozen_at
+BigInteger frozen_by
+Decimal daily_volume
+Decimal monthly_volume
+Decimal daily_volume_limit
+Decimal monthly_volume_limit
+Decimal per_transaction_limit
+boolean require_dual_authorization
+boolean verified
+datetime terms_accepted_at
+string chart_of_accounts_code
+string ifrs_category
+JSONB extra_data
+datetime created_at
+datetime updated_at
+is_platform_account() bool
+display_type() string
+freeze(reason, frozen_by) void
+unfreeze() void
}
class LedgerEntryModel {
+UUID id
+UUID transaction_id
+UUID account_id
+string entry_type
+Decimal amount
+string currency
+datetime created_at
+JSONB meta
}
AccountModel "1" --> "many" LedgerEntryModel : "has many entries"
```

**Diagram sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

**Section sources**
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

### Repositories and Abstractions
- AccountRepository provides locked reads, freeze/unfreeze, and volume updates. get_or_create does not create accounts automatically.
- LedgerRepository posts entries and computes balances, volumes, and histories.
- TransactionRepository provides DB-enforced idempotency via unique client_request_id and status transitions.
- WalletRepository wraps AccountRepository and LedgerRepository for backward compatibility and exposes balance dictionaries.

```mermaid
classDiagram
class AccountRepository {
+get_by_id(account_id, for_update) AccountModel?
+get_by_user_id(user_id, currency, for_update) AccountModel?
+get_wallets_for_update(user_ids) AccountModel[]
+get_or_create(user_id, currency) AccountModel?
+freeze_account(account_id, reason) bool
+unfreeze_account(account_id) bool
+reset_daily_volume(account_id) bool
+reset_monthly_volume(account_id) bool
+update_volume(account_id, amount, volume_type) bool
}
class LedgerRepository {
+post_entries(entries) void
+get_balance(account_id, currency, as_of) Decimal
+get_balances(account_id) Dict~string, Decimal~
+get_daily_volume(account_id, currency, since) Decimal
+get_monthly_volume(account_id, currency, since) Decimal
+get_entries_for_transaction(transaction_id, limit) LedgerEntryModel[]
+get_account_ledger_history(account_id, currency, limit, offset) LedgerEntryModel[]
+validate_account_balance(account_id, currency, required_amount) bool
}
class TransactionRepository {
+get_or_create(client_request_id, tx_type, amount, currency, user_id, recipient_user_id, metadata) TransactionModel
+get_by_id(tx_id) TransactionModel?
+get_by_client_request_id(client_request_id) TransactionModel?
+get_by_external_reference(external_reference) TransactionModel?
+update_status(tx_id, status, failure_reason) bool
+get_user_transactions(user_id, tx_type, status, limit, offset) TransactionModel[]
+get_transaction_count(user_id, tx_type, status) int
}
class WalletRepository {
+get_by_user_id(user_id, for_update) AccountModel?
+get_or_create_by_user_id(user_id) AccountModel?
+get_balance(user_id, currency) Dict
+check_frozen(user_id) bool
+get_frozen_reason(user_id) string?
+update_balance(*args, **kwargs) void
}
WalletRepository --> AccountRepository : "delegates"
WalletRepository --> LedgerRepository : "delegates"
```

**Diagram sources**
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:13-134](file://app/wallet/repositories/wallet_repository.py#L13-L134)

**Section sources**
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)
- [wallet_repository.py:13-134](file://app/wallet/repositories/wallet_repository.py#L13-L134)

### Error Handling, Validation, and Rollback
- Input validation: Amount must be positive; currency must be supported; zero/negative rejected early.
- Ownership and freeze checks: Non-owner or frozen accounts raise PermissionError or WalletFrozenError.
- Limits: Per-transaction, daily, monthly, and KYC cumulative limits enforced before ledger writes.
- Idempotency: Unique client_request_id prevents double-charges; duplicate keys return existing results when terms match.
- Atomicity: All financial operations run inside a single db.session.begin() block; any exception triggers full rollback.
- Notifications and commissions: Best-effort, outside committed transaction boundaries to avoid breaking atomicity.

Common exceptions:
- InsufficientBalanceError
- UnsupportedCurrencyError
- WalletNotFoundError
- LimitExceededError
- DuplicateTransactionError
- WalletFrozenError
- ComplianceBlockError

**Section sources**
- [wallet_service.py:101-307](file://app/wallet/services/wallet_service.py#L101-L307)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

### Security, Authorization, and Audit Logging
- Ownership checks: Admin roles bypass ownership; otherwise current_user.id must match account.user_id.
- PIN verification: User-initiated transfers verify transaction PIN inside the transaction to prevent TOCTOU.
- KYC and fraud: KYCLimitService and FraudDetectionService gate high-risk or excessive transactions.
- Audit logs: Every deposit, withdrawal, and transfer writes an AuditLogModel with before/after states, IP, user agent, and metadata.
- ID policy: Internal BIGINT IDs used for relations; UUID public IDs used externally.

**Section sources**
- [wallet_service.py:69-76](file://app/wallet/services/wallet_service.py#L69-L76)
- [wallet_service.py:216-307](file://app/wallet/services/wallet_service.py#L216-L307)
- [wallet_service.py:717-729](file://app/wallet/services/wallet_service.py#L717-L729)
- [wallet_service.py:927-943](file://app/wallet/services/wallet_service.py#L927-L943)
- [wallet_service.py:1353-1376](file://app/wallet/services/wallet_service.py#L1353-L1376)

### Common Wallet Operations Examples
- Deposit: Credit an account, apply FX if needed, enforce limits, post credit entry, update daily volume, record commission if applicable, write audit log, mark completed.
- Withdrawal: Debit an account after balance and limit checks, post debit entry, update daily volume, record commission if applicable, write audit log, mark completed.
- Transfer: Debit sender and credit recipient atomically, handle cross-currency conversion, post entries including optional platform fee, update daily volume, write audit log, mark completed.

These flows ensure double-entry integrity and provide idempotent, auditable, and secure money movement.

**Section sources**
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

### Integration with Other Wallet Components
- Payment processors: Wallet processor must check account existence and balance before charging; returns error tuples instead of raising.
- Escrow systems: Platform escrow accounts hold guest payments; settlement and revenue accounts receive payouts and commissions.
- Reporting services: Admin dashboard aggregates total balance from ledger entries and counts transactions and active wallets.
- Cross-module references: Accommodation, transport, and events store thin indexes linked to TransactionModel via wallet_txn_id.

**Section sources**
- [WALLET_ARCHITECTURE.md:224-250](file://app/wallet/WALLET_ARCHITECTURE.md#L224-L250)
- [WALLET_ARCHITECTURE.md:296-352](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L352)
- [wallet_service.py:1428-1448](file://app/wallet/services/wallet_service.py#L1428-L1448)

## Dependency Analysis
WalletService depends on repositories for data access and on auxiliary services for currency conversion, commission calculation, KYC, and fraud detection. Repositories depend on SQLAlchemy models and database constraints to enforce integrity.

```mermaid
graph TB
WS["WalletService"] --> AR["AccountRepository"]
WS --> LR["LedgerRepository"]
WS --> TR["TransactionRepository"]
WS --> CS["CurrencyService"]
WS --> CM["CommissionService"]
WS --> FX["FXService"]
AR --> AM["AccountModel"]
LR --> LE["LedgerEntryModel"]
TR --> TM["TransactionModel"]
```

**Diagram sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [account_repository.py:18-26](file://app/wallet/repositories/account_repository.py#L18-L26)
- [ledger_repository.py:16-24](file://app/wallet/repositories/ledger_repository.py#L16-L24)
- [transaction_repository.py:18-27](file://app/wallet/repositories/transaction_repository.py#L18-L27)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

**Section sources**
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [ledger_repository.py:16-260](file://app/wallet/repositories/ledger_repository.py#L16-L260)
- [transaction_repository.py:18-244](file://app/wallet/repositories/transaction_repository.py#L18-L244)

## Performance Considerations
- Use SELECT FOR UPDATE to lock accounts consistently and prevent deadlocks by sorting IDs before locking.
- Derive balances from ledger queries; avoid caching stale counters.
- Enforce idempotency at the database level to eliminate TOCTOU races.
- Keep notifications and side effects best-effort outside committed transactions to preserve atomicity.
- Quantize monetary values to fixed precision to avoid floating-point errors.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common symptoms and fixes:
- RuntimeError: Wallet account not found — User selected wallet but has no account; activate wallet or choose another payment method.
- RuntimeError: Platform escrow account not found — PLATFORM_ORG_ID not set or account missing; run setup script and set env var.
- Insufficient wallet balance — Account balance less than charge amount; top up wallet or choose another payment method.
- AccountRepository.get_or_create() returns None — Auto-creation disabled; create account explicitly during onboarding.

Additional checks:
- Ensure unique client_request_id per intended money movement.
- Verify account is not frozen and KYC/fraud checks pass.
- Confirm currency is supported and limits allow the operation.

**Section sources**
- [WALLET_ARCHITECTURE.md:355-364](file://app/wallet/WALLET_ARCHITECTURE.md#L355-L364)

## Conclusion
The WalletService integrates business operations with a robust double-entry ledger through well-defined repositories and models. It guarantees money integrity via database constraints, atomic transactions, idempotency, and comprehensive validation. Security controls include ownership checks, PIN verification, KYC, fraud scoring, and audit logging. The architecture supports platform accounts, escrow, and cross-module integrations while keeping balances derived and immutable ledger entries authoritative.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices
- Setup and environment variables for platform accounts and commission percentage are documented in the implementation report.
- Migration steps and known issues are included for safe deployment and troubleshooting.

**Section sources**
- [IMPLEMENTATION_REPORT.md:236-250](file://app/wallet/IMPLEMENTATION_REPORT.md#L236-L250)
- [IMPLEMENTATION_REPORT.md:264-279](file://app/wallet/IMPLEMENTATION_REPORT.md#L264-L279)