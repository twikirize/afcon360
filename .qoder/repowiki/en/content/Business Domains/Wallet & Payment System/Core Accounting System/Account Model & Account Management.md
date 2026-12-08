# Account Model & Account Management

<cite>
**Referenced Files in This Document**
- [ledger.py](file://app/wallet/models/ledger.py)
- [account_number.py](file://app/wallet/utils/account_number.py)
- [account_repository.py](file://app/wallet/repositories/account_repository.py)
- [escrow_services.py](file://app/admin/owner/escrow_services.py)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [test_payment_identity.py](file://tests/wallet/test_payment_identity.py)
- [regulatory_volume_calculator.py](file://app/wallet/services/regulatory_volume_calculator.py)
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
This document explains the financial account model used for wallets, platform accounts, and system accounts. It covers:
- The `AccountModel` class and its role as the central financial account entity.
- The `AccountOwnerType` enum: USER, ORGANISATION, PLATFORM, SYSTEM.
- The `AccountType` enum: REVENUE, ESCROW, OPERATIONS, SETTLEMENT, RESERVE, USER_WALLET, ORG_WALLET.
- The relationship model where an account references either a user or an organisation, enforced by database check constraints.
- Lifecycle management with ACTIVE, FROZEN, CLOSED, SUSPENDED statuses and freeze/unfreeze methods.
- Volume tracking fields (daily_volume, monthly_volume), limit enforcement (daily_volume_limit, monthly_volume_limit, per_transaction_limit), and verification status.
- Examples of creating different account types, managing states, and enforcing business rules.
- The auto-generated, unique account_number system.

## Project Structure
The account model lives in the wallet module under models, utilities, repositories, and services. Key files:
- `app/wallet/models/ledger.py`: Defines `AccountModel`, enums, constraints, lifecycle methods, and the insert-time account number generator.
- `app/wallet/utils/account_number.py`: Generates stable, human-facing account numbers independent of internal IDs.
- `app/wallet/repositories/account_repository.py`: Provides atomic operations including freeze/unfreeze and volume updates.
- `app/admin/owner/escrow_services.py`: Shows how platform/system escrow accounts are created using `AccountModel`.
- `app/wallet/ESCROW_ARCHITECTURE.md`: Documents escrow usage of the same `AccountModel` table.
- `tests/wallet/test_payment_identity.py`: Validates account number formats and ownership semantics.
- `app/wallet/services/regulatory_volume_calculator.py`: Implements daily/monthly regulatory limit checks.

```mermaid
graph TB
subgraph "Wallet Module"
A["AccountModel<br/>accounts"]
B["AccountOwnerType<br/>user, organisation, platform, system"]
C["AccountType<br/>revenue, escrow, operations,<br/>settlement, reserve, user_wallet, org_wallet"]
D["LedgerEntryModel<br/>ledger_entries"]
E["AccountRepository<br/>atomic ops"]
F["Account Number Generator<br/>stable identifiers"]
G["RegulatoryVolumeCalculator<br/>limits"]
end
A --> B
A --> C
A --> D
E --> A
F --> A
G --> A
```

**Diagram sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [account_number.py:52-77](file://app/wallet/utils/account_number.py#L52-L77)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

**Section sources**
- [ledger.py:1-455](file://app/wallet/models/ledger.py#L1-L455)
- [account_number.py:1-87](file://app/wallet/utils/account_number.py#L1-L87)
- [account_repository.py:1-238](file://app/wallet/repositories/account_repository.py#L1-L238)
- [escrow_services.py:114-163](file://app/admin/owner/escrow_services.py#L114-L163)
- [ESCROW_ARCHITECTURE.md:27-52](file://app/wallet/ESCROW_ARCHITECTURE.md#L27-L52)
- [test_payment_identity.py:80-141](file://tests/wallet/test_payment_identity.py#L80-L141)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

## Core Components
- `AccountOwnerType`: Enumerates owner categories (USER, ORGANISATION, PLATFORM, SYSTEM).
- `AccountStatus`: Enumerates lifecycle states (ACTIVE, FROZEN, CLOSED, SUSPENDED).
- `AccountType`: Enumerates financial roles (REVENUE, ESCROW, OPERATIONS, SETTLEMENT, RESERVE, USER_WALLET, ORG_WALLET).
- `AccountModel`: Central financial account entity with identity, ownership, type, status, currency, freeze state, volume tracking, limits, verification, reporting codes, metadata, and timestamps. Includes `freeze()` and `unfreeze()` methods.
- `LedgerEntryModel`: Immutable double-entry ledger records; balances are derived from entries, not stored on accounts.

Key responsibilities:
- Enforce single-owner invariant via check constraints.
- Generate stable, unique account numbers at insert time.
- Provide lifecycle transitions through explicit methods and repository operations.
- Track daily and monthly volumes and support limit checks.

**Section sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

## Architecture Overview
The account architecture centers on `AccountModel` as the authoritative financial account record. Ownership is modeled by referencing either a user or an organization, never both. Account numbers are generated independently of internal IDs to remain stable and non-leaking. Volume tracking and limits are maintained on the account and enforced by services.

```mermaid
classDiagram
class AccountOwnerType {
+USER
+ORGANISATION
+PLATFORM
+SYSTEM
}
class AccountStatus {
+ACTIVE
+FROZEN
+CLOSED
+SUSPENDED
}
class AccountType {
+REVENUE
+ESCROW
+OPERATIONS
+SETTLEMENT
+RESERVE
+USER_WALLET
+ORG_WALLET
}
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
+text frozen_reason
+datetime frozen_at
+BigInteger frozen_by
+decimal daily_volume
+datetime daily_volume_reset_at
+decimal monthly_volume
+datetime monthly_volume_reset_at
+decimal daily_volume_limit
+decimal monthly_volume_limit
+decimal per_transaction_limit
+boolean require_dual_authorization
+boolean verified
+datetime terms_accepted_at
+string chart_of_accounts_code
+string ifrs_category
+jsonb extra_data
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
+decimal amount
+string currency
+datetime created_at
+jsonb meta
}
AccountModel --> AccountOwnerType : "uses"
AccountModel --> AccountStatus : "uses"
AccountModel --> AccountType : "uses"
LedgerEntryModel --> AccountModel : "references"
```

**Diagram sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

## Detailed Component Analysis

### AccountModel: Identity, Ownership, Type, Status, Currency, Freeze, Volume, Limits, Verification
- Identity:
  - `account_number`: Unique, human-facing identifier generated automatically unless provided.
  - `account_name`, `account_description`: Human-readable labels.
- Ownership:
  - `owner_type`: One of USER, ORGANISATION, PLATFORM, SYSTEM.
  - `user_id`: FK to users.id for USER/PLATFORM/SYSTEM owners.
  - `organisation_id`: FK to organisations.id for ORGANISATION owners.
  - `platform_account`: Boolean flag indicating platform-owned accounts.
  - Check constraints enforce:
    - Single-owner invariant: exactly one of `user_id` or `organisation_id` is set.
    - Owner-type consistency: USER and PLATFORM/SYSTEM must have `user_id`; ORGANISATION may have `organisation_id` (legacy tolerance).
- Type and Status:
  - `account_type`: Financial classification (REVENUE, ESCROW, OPERATIONS, SETTLEMENT, RESERVE, USER_WALLET, ORG_WALLET).
  - `status`: Lifecycle state (ACTIVE, FROZEN, CLOSED, SUSPENDED).
- Currency:
  - `currency`: ISO code, default USD.
- Freeze:
  - `is_frozen`, `frozen_reason`, `frozen_at`, `frozen_by`: Track freeze state and audit trail.
  - Methods:
    - `freeze(reason, frozen_by)`: Sets status to FROZEN and populates freeze fields.
    - `unfreeze()`: Resets to ACTIVE and clears freeze fields.
- Volume tracking:
  - `daily_volume`, `daily_volume_reset_at`, `monthly_volume`, `monthly_volume_reset_at`: Track rolling volumes and reset points.
- Limits:
  - `daily_volume_limit`, `monthly_volume_limit`, `per_transaction_limit`: Configurable caps.
  - `require_dual_authorization`: Flag for dual-approval workflows.
- Verification:
  - `verified`: Account-specific verification flag.
  - `terms_accepted_at`: Terms acceptance timestamp.
- Reporting and metadata:
  - `chart_of_accounts_code`, `ifrs_category`: Accounting categorization.
  - `extra_data`: JSONB for flexible metadata.
- Timestamps:
  - `created_at`, `updated_at`: Lifecycle timestamps.

```mermaid
flowchart TD
Start(["Create Account"]) --> Validate["Validate owner_type and owner reference"]
Validate --> OwnerCheck{"owner_type = USER/PLATFORM/SYSTEM?"}
OwnerCheck --> |Yes| SetUser["Set user_id, ensure organisation_id NULL"]
OwnerCheck --> |No| OrgCheck{"owner_type = ORGANISATION?"}
OrgCheck --> |Yes| SetOrg["Set organisation_id, ensure user_id NULL"]
OrgCheck --> |No| Error["Reject invalid owner configuration"]
SetUser --> GenNumber["Generate account_number if missing"]
SetOrg --> GenNumber
GenNumber --> Insert["Insert into accounts"]
Insert --> Done(["Account ready"])
```

**Diagram sources**
- [ledger.py:188-202](file://app/wallet/models/ledger.py#L188-L202)
- [ledger.py:428-454](file://app/wallet/models/ledger.py#L428-L454)

**Section sources**
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

### Relationship Model: User vs Organisation Ownership
- Exactly one owner reference is allowed:
  - `ck_accounts_single_owner`: Ensures `user_id IS NULL OR organisation_id IS NULL`.
  - `ck_accounts_owner_type_consistent`: Enforces that USER and PLATFORM/SYSTEM accounts carry a real `user_id`, while ORGANISATION accounts carry `organisation_id` (legacy tolerance).
- Indexes:
  - `ix_accounts_user_id`, `ix_accounts_organisation_id`, `ix_accounts_currency`, `ix_accounts_owner_type`, `ix_account_account_number` (unique), `ix_account_type`, `ix_account_status`, `ix_account_platform`.
  - Partial unique index `uq_accounts_org_owner_currency`: One organisation wallet per (organisation, currency), excluding non-organisation owners.

```mermaid
erDiagram
ACCOUNTS {
uuid id PK
string account_number UK
string account_name
string account_description
string owner_type
bigint user_id FK
bigint organisation_id FK
boolean platform_account
string account_type
string status
string currency
boolean is_frozen
text frozen_reason
datetime frozen_at
bigint frozen_by FK
decimal daily_volume
datetime daily_volume_reset_at
decimal monthly_volume
datetime monthly_volume_reset_at
decimal daily_volume_limit
decimal monthly_volume_limit
decimal per_transaction_limit
boolean require_dual_authorization
boolean verified
datetime terms_accepted_at
string chart_of_accounts_code
string ifrs_category
jsonb extra_data
datetime created_at
datetime updated_at
}
USERS {
bigint id PK
}
ORGANISATIONS {
bigint id PK
}
ACCOUNTS ||--o| USERS : "user_id (for USER/PLATFORM/SYSTEM)"
ACCOUNTS ||--o| ORGANISATIONS : "organisation_id (for ORGANISATION)"
```

**Diagram sources**
- [ledger.py:168-203](file://app/wallet/models/ledger.py#L168-L203)
- [ledger.py:205-377](file://app/wallet/models/ledger.py#L205-L377)

**Section sources**
- [ledger.py:168-203](file://app/wallet/models/ledger.py#L168-L203)

### Account Lifecycle Management: ACTIVE, FROZEN, CLOSED, SUSPENDED
- Default status is ACTIVE.
- Freezing:
  - `freeze(reason, frozen_by)` sets status to FROZEN and records freeze details.
  - Repository-level `freeze_account(account_id, reason)` atomically locks and updates `is_frozen`, `frozen_reason`, and `frozen_at`.
- Unfreezing:
  - `unfreeze()` resets status to ACTIVE and clears freeze fields.
  - Repository-level `unfreeze_account(account_id)` atomically updates `is_frozen` and clears freeze metadata.
- Other statuses (CLOSED, SUSPENDED) are supported by the `status` field and can be managed by higher-level services or admin flows.

```mermaid
stateDiagram-v2
[*] --> ACTIVE
ACTIVE --> FROZEN : "freeze(reason, frozen_by)"
FROZEN --> ACTIVE : "unfreeze()"
ACTIVE --> CLOSED : "close()"
ACTIVE --> SUSPENDED : "suspend()"
FROZEN --> CLOSED : "close()"
FROZEN --> SUSPENDED : "suspend()"
CLOSED --> [*]
SUSPENDED --> ACTIVE : "reactivate()"
```

**Diagram sources**
- [ledger.py:142-148](file://app/wallet/models/ledger.py#L142-L148)
- [ledger.py:401-416](file://app/wallet/models/ledger.py#L401-L416)
- [account_repository.py:128-171](file://app/wallet/repositories/account_repository.py#L128-L171)

**Section sources**
- [ledger.py:142-148](file://app/wallet/models/ledger.py#L142-L148)
- [ledger.py:401-416](file://app/wallet/models/ledger.py#L401-L416)
- [account_repository.py:128-171](file://app/wallet/repositories/account_repository.py#L128-L171)

### Volume Tracking and Limit Enforcement
- Fields:
  - `daily_volume`, `daily_volume_reset_at`, `monthly_volume`, `monthly_volume_reset_at`.
  - `daily_volume_limit`, `monthly_volume_limit`, `per_transaction_limit`.
  - `require_dual_authorization`.
- Repository operations:
  - `update_volume(account_id, amount, volume_type='daily')`: Increments daily or monthly volume counters.
  - `reset_daily_volume(account_id)`, `reset_monthly_volume(account_id)`: Reset counters and timestamps.
- Regulatory checks:
  - `RegulatoryVolumeCalculator.check_daily_limit(...)` and `check_monthly_limit(...)` compute current volume and compare against proposed amounts and configured limits.

```mermaid
sequenceDiagram
participant Caller as "Service"
participant Repo as "AccountRepository"
participant Acc as "AccountModel"
participant Calc as "RegulatoryVolumeCalculator"
Caller->>Calc : check_daily_limit(account_id, currency, proposed_amount, daily_limit)
Calc-->>Caller : (allowed, current_volume, limit)
alt Allowed
Caller->>Repo : update_volume(account_id, proposed_amount, 'daily')
Repo->>Acc : daily_volume += amount
Acc-->>Repo : updated
Repo-->>Caller : True
Caller->>Acc : commit transaction
else Exceeded
Caller-->>Caller : Reject transaction
end
```

**Diagram sources**
- [account_repository.py:211-238](file://app/wallet/repositories/account_repository.py#L211-L238)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

**Section sources**
- [ledger.py:299-336](file://app/wallet/models/ledger.py#L299-L336)
- [account_repository.py:173-238](file://app/wallet/repositories/account_repository.py#L173-L238)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

### Auto-Generated Account Number System and Unique Constraints
- Generation:
  - On insert, if `account_number` is not provided, `_generate_account_number` calls `generate_account_number(owner_type, currency, account_type)`.
  - Format:
    - USER: `ACC-<CURRENCY>-<RANDOM6>`
    - ORGANISATION: `ORG-<CURRENCY>-<RANDOM6>`
    - PLATFORM: `PLT-<TYPE_ABBR>-<CURRENCY>-<RANDOM4>`
    - SYSTEM: `SYS-<TYPE_ABBR>-<CURRENCY>-<RANDOM4>`
  - Collision handling: retries up to 5 times; fallback appends entropy.
- Validation:
  - `is_valid_account_number(value)` ensures structural correctness (uppercase alphanumeric parts, 3 or 4 segments).
- Constraints:
  - `ix_account_account_number` enforces uniqueness across all accounts.
  - Tests validate prefixes and independence from internal IDs.

```mermaid
flowchart TD
Insert(["Before Insert"]) --> HasNumber{"account_number provided?"}
HasNumber --> |Yes| Skip["Skip generation"]
HasNumber --> |No| Generate["generate_account_number(owner_type, currency, account_type)"]
Generate --> Exists{"Exists in accounts?"}
Exists --> |No| Assign["Assign candidate"]
Exists --> |Yes| Retry["Retry up to 5 times"]
Retry --> Exists
Assign --> Done(["Row inserted"])
Skip --> Done
```

**Diagram sources**
- [ledger.py:428-454](file://app/wallet/models/ledger.py#L428-L454)
- [account_number.py:52-87](file://app/wallet/utils/account_number.py#L52-L87)
- [test_payment_identity.py:80-141](file://tests/wallet/test_payment_identity.py#L80-L141)

**Section sources**
- [ledger.py:428-454](file://app/wallet/models/ledger.py#L428-L454)
- [account_number.py:1-87](file://app/wallet/utils/account_number.py#L1-L87)
- [test_payment_identity.py:80-141](file://tests/wallet/test_payment_identity.py#L80-L141)

### Creating Different Account Types and Managing States
- Platform/System Escrow Accounts:
  - Created via `EscrowService.create_escrow_account(...)`, setting `owner_type=PLATFORM`, `account_type=ESCROW`, `platform_account=True`, and appropriate limits and metadata.
- User Wallets:
  - Typically created during onboarding with `owner_type=USER`, `account_type=USER_WALLET`, and a generated `account_number`.
- Organisation Wallets:
  - Created with `owner_type=ORGANISATION`, `account_type=ORG_WALLET`, and `organisation_id` set.
- State Management:
  - Use `freeze()`/`unfreeze()` on `AccountModel` or repository methods for atomic updates.
  - Higher-level services manage CLOSED/SUSPENDED transitions based on business rules.

```mermaid
sequenceDiagram
participant Admin as "Admin Service"
participant Escrow as "EscrowService"
participant DB as "AccountRepository"
participant Acc as "AccountModel"
Admin->>Escrow : create_escrow_account(service_type, ...)
Escrow->>DB : get_or_create / query existing
Escrow->>Acc : construct AccountModel(PLATFORM, ESCROW, limits, extra_data)
Acc-->>Escrow : account_number generated
Escrow->>DB : persist account
DB-->>Escrow : success
Escrow-->>Admin : account created
```

**Diagram sources**
- [escrow_services.py:114-163](file://app/admin/owner/escrow_services.py#L114-L163)
- [ESCROW_ARCHITECTURE.md:27-52](file://app/wallet/ESCROW_ARCHITECTURE.md#L27-L52)

**Section sources**
- [escrow_services.py:114-163](file://app/admin/owner/escrow_services.py#L114-L163)
- [ESCROW_ARCHITECTURE.md:27-52](file://app/wallet/ESCROW_ARCHITECTURE.md#L27-L52)

## Dependency Analysis
- `AccountModel` depends on:
  - `AccountOwnerType`, `AccountStatus`, `AccountType` enums.
  - `LedgerEntryModel` for balance derivation.
  - `generate_account_number` utility for ID-independent account numbers.
- Repositories depend on `AccountModel` for atomic operations and locking.
- Services like `EscrowService` construct `AccountModel` instances with specific owner/type/status configurations.
- Regulatory services depend on account fields to enforce limits.

```mermaid
graph TB
Enums["Enums<br/>AccountOwnerType, AccountStatus, AccountType"]
Model["AccountModel"]
Ledger["LedgerEntryModel"]
Utils["Account Number Generator"]
Repo["AccountRepository"]
Escrow["EscrowService"]
Reg["RegulatoryVolumeCalculator"]
Enums --> Model
Utils --> Model
Repo --> Model
Escrow --> Model
Reg --> Model
Ledger --> Model
```

**Diagram sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [account_number.py:52-87](file://app/wallet/utils/account_number.py#L52-L87)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [escrow_services.py:114-163](file://app/admin/owner/escrow_services.py#L114-L163)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

**Section sources**
- [ledger.py:134-159](file://app/wallet/models/ledger.py#L134-L159)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [account_number.py:52-87](file://app/wallet/utils/account_number.py#L52-L87)
- [account_repository.py:18-238](file://app/wallet/repositories/account_repository.py#L18-L238)
- [escrow_services.py:114-163](file://app/admin/owner/escrow_services.py#L114-L163)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

## Performance Considerations
- Balance derivation: Balances are computed from `ledger_entries`, avoiding stale columns and ensuring accuracy.
- Indexing: Multiple indexes optimize queries by user, organisation, currency, owner type, account number, type, status, and platform flag.
- Locking: Repository methods use `SELECT FOR UPDATE` and consistent ordering to prevent deadlocks during concurrent operations.
- Collision handling: Account number generation includes retry logic and entropy fallback to minimize contention.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Constraint violations:
  - If inserting an account with both `user_id` and `organisation_id`, expect `ck_accounts_single_owner` failure.
  - If `owner_type` does not match owner references, expect `ck_accounts_owner_type_consistent` failure.
- Duplicate account numbers:
  - Ensure `account_number` is unique; collisions trigger retry logic but extremely rare cases append entropy.
- Freeze/unfreeze issues:
  - Use repository methods for atomic updates; verify `is_frozen` and timestamps after operations.
- Volume limit rejections:
  - Confirm `daily_volume_limit` and `monthly_volume_limit` are set; use `RegulatoryVolumeCalculator` to validate before committing transactions.

**Section sources**
- [ledger.py:188-202](file://app/wallet/models/ledger.py#L188-L202)
- [ledger.py:428-454](file://app/wallet/models/ledger.py#L428-L454)
- [account_repository.py:128-171](file://app/wallet/repositories/account_repository.py#L128-L171)
- [regulatory_volume_calculator.py:269-300](file://app/wallet/services/regulatory_volume_calculator.py#L269-L300)

## Conclusion
The `AccountModel` provides a robust foundation for financial account management across users, organisations, platforms, and systems. Its design enforces strict ownership invariants, supports comprehensive lifecycle control, tracks volumes and limits, and generates stable, unique account numbers. Combined with ledger-based balance derivation and repository-level atomic operations, it ensures data integrity and scalability for complex financial workflows.

[No sources needed since this section summarizes without analyzing specific files]