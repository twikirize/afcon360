# Account Management API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/wallet/routes.py)
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [home_currency_service.py](file://app/wallet/services/home_currency_service.py)
- [kyc_limit_service.py](file://app/wallet/services/kyc_limit_service.py)
- [wallet_status_service.py](file://app/wallet/services/wallet_status_service.py)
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
This document provides comprehensive API documentation for wallet account management endpoints. It covers HTTP methods, URL patterns, request and response schemas for account creation, balance queries, account status checks, and lifecycle operations. It also documents currency configuration, KYC tier requirements, compliance validation, double-entry accounting principles, client implementation examples, and security considerations including authentication, authorization, and fraud prevention.

## Project Structure
The wallet module exposes two primary entry points:
- Browser-facing routes under the wallet blueprint (HTML templates and redirects).
- REST API endpoints under the wallet API blueprint for programmatic access.

```mermaid
graph TB
subgraph "Wallet Module"
R["routes.py<br/>Browser routes"]
A["wallet_api.py<br/>REST API"]
S["wallet_service.py<br/>Domain service"]
L["ledger.py<br/>Account + Ledger models"]
H["home_currency_service.py<br/>Home currency resolver"]
K["kyc_limit_service.py<br/>KYC limits"]
W["wallet_status_service.py<br/>Feature gating"]
end
Client["Client App"] --> A
Client --> R
A --> S
R --> S
S --> L
S --> K
S --> H
R --> W
```

**Diagram sources**
- [routes.py:37-38](file://app/wallet/routes.py#L37-L38)
- [wallet_api.py:44-45](file://app/wallet/api/wallet_api.py#L44-L45)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [ledger.py:161-203](file://app/wallet/models/ledger.py#L161-L203)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)
- [kyc_limit_service.py:125-204](file://app/wallet/services/kyc_limit_service.py#L125-L204)
- [wallet_status_service.py:70-80](file://app/wallet/services/wallet_status_service.py#L70-L80)

**Section sources**
- [routes.py:37-38](file://app/wallet/routes.py#L37-L38)
- [wallet_api.py:44-45](file://app/wallet/api/wallet_api.py#L44-L45)

## Core Components
- Wallet API Blueprint: Defines REST endpoints for wallet creation, recipient resolution, balance retrieval, deposits, withdrawals, and related operations.
- Wallet Service: Implements financial-grade logic with atomic transactions, ledger-based balances, limit checks, KYC enforcement, and fraud scoring.
- Ledger Models: Define immutable double-entry ledger entries and account metadata; balances are derived from ledger entries.
- Home Currency Service: Resolves a user’s primary wallet currency from explicit choice, profile country, or platform default.
- KYC Limit Service: Enforces per-action, daily, and monthly regulatory limits based on KYC/KYB tiers.
- Wallet Status Service: Determines feature access based on activation state and KYC level.

**Section sources**
- [wallet_api.py:322-402](file://app/wallet/api/wallet_api.py#L322-L402)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)
- [kyc_limit_service.py:125-204](file://app/wallet/services/kyc_limit_service.py#L125-L204)
- [wallet_status_service.py:70-80](file://app/wallet/services/wallet_status_service.py#L70-L80)

## Architecture Overview
The wallet system follows strict financial integrity rules:
- Balance is never stored; it is derived from ledger entries at query time.
- Every financial operation occurs within a single database transaction.
- Ownership and access controls are enforced before any write.

```mermaid
sequenceDiagram
participant C as "Client"
participant API as "wallet_api.py"
participant SVC as "wallet_service.py"
participant DB as "Database"
participant LED as "LedgerModel"
C->>API : POST /api/wallet/create
API->>SVC : create_wallet(...)
SVC->>DB : begin()
SVC->>DB : insert AccountModel
SVC->>DB : commit()
API-->>C : {status : "success", data : {account_id,currency,...}}
C->>API : GET /api/wallet/me
API->>SVC : get_balance(user_id)
SVC->>LED : sum(CREDIT - DEBIT) by account/currency
LED-->>SVC : balance
SVC-->>API : {balance,currency,...}
API-->>C : {status : "success", data : {...}}
```

**Diagram sources**
- [wallet_api.py:322-402](file://app/wallet/api/wallet_api.py#L322-L402)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)

## Detailed Component Analysis

### Account Creation
- Endpoint: POST /api/wallet/create
- Authentication: Required (login_required)
- CSRF: Required via X-CSRF-Token header
- Request body: JSON object with optional currency field
- Response: success with account_id, currency, created_at; error codes for already exists, invalid request, unsupported home currency, internal error

Key behaviors:
- Prevents duplicate accounts per user.
- Resolves home currency using the same resolver as browser onboarding.
- Persists AccountModel and returns account details.

```mermaid
flowchart TD
Start(["POST /api/wallet/create"]) --> CheckExisting{"Account exists?"}
CheckExisting --> |Yes| Return409["Return WALLET_ALREADY_EXISTS"]
CheckExisting --> |No| ResolveCurrency["Resolve home currency"]
ResolveCurrency --> CreateAccount["Create AccountModel"]
CreateAccount --> Commit["Commit transaction"]
Commit --> Return201["Return success with account_id, currency"]
```

**Diagram sources**
- [wallet_api.py:322-402](file://app/wallet/api/wallet_api.py#L322-L402)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)

**Section sources**
- [wallet_api.py:322-402](file://app/wallet/api/wallet_api.py#L322-L402)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)

### Balance Query
- Endpoint: GET /api/wallet/me
- Authentication: Required (login_required)
- Response: success with exists, balance, currency, is_frozen; error code for internal error

Key behaviors:
- Uses WalletService.get_balance to derive balance from ledger entries.
- Strips internal user_id from public payload.

```mermaid
sequenceDiagram
participant C as "Client"
participant API as "wallet_api.py"
participant SVC as "wallet_service.py"
participant LED as "LedgerModel"
C->>API : GET /api/wallet/me
API->>SVC : get_balance(internal_user_id)
SVC->>LED : compute balance by account/currency
LED-->>SVC : balance
SVC-->>API : {balance,currency,...}
API-->>C : {status : "success", data : {exists,balance,currency,is_frozen}}
```

**Diagram sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)

**Section sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)

### Deposit
- Endpoint: POST /api/wallet/deposit
- Authentication: Required (login_required)
- CSRF: Required via X-CSRF-Token header
- Idempotency: Required via X-Idempotency-Key header
- Rate limiting: Applied per user
- Request body: amount, currency, payment_method, payment_provider, external_reference, metadata
- Response: success with transaction_id, amount, currency, new_balance; error codes for validation, idempotency, unsupported currency, limit exceeded, wallet not found, wallet frozen, duplicate request

Key behaviors:
- Validates deposit request schema.
- Enforces per-transaction, daily, monthly, and KYC cumulative limits.
- Runs fraud risk scoring.
- Creates a credit ledger entry and marks transaction completed atomically.

```mermaid
flowchart TD
Start(["POST /api/wallet/deposit"]) --> Validate["Validate request + CSRF + idempotency key"]
Validate --> Limits["Check per-transaction, daily, monthly, KYC limits"]
Limits --> Fraud["Run fraud risk scoring"]
Fraud --> Atomic["Begin atomic transaction"]
Atomic --> Credit["Create CREDIT ledger entry"]
Credit --> UpdateVolume["Update daily volume"]
UpdateVolume --> Complete["Mark transaction COMPLETED"]
Complete --> Return200["Return success with transaction_id, new_balance"]
```

**Diagram sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

### Withdrawal
- Endpoint: POST /api/wallet/withdraw
- Authentication: Required (login_required)
- CSRF: Required via X-CSRF-Token header
- Idempotency: Required via X-Idempotency-Key header
- Rate limiting: Applied per user
- Request body: amount, currency, destination_type, destination_details, payment_method, payment_provider, metadata
- Response: success with transaction_id, amount, currency, new_balance; error codes for insufficient balance, validation, idempotency, unsupported currency, limit exceeded, wallet not found, wallet frozen

Key behaviors:
- Resolves account by user_id and requested currency server-side.
- Debits ledger entry and updates volumes atomically.
- Enforces all applicable limits and fraud checks.

```mermaid
flowchart TD
Start(["POST /api/wallet/withdraw"]) --> Validate["Validate request + CSRF + idempotency key"]
Validate --> ResolveAccount["Resolve account by user_id + currency"]
ResolveAccount --> Limits["Check per-transaction, daily, monthly, KYC limits"]
Limits --> Fraud["Run fraud risk scoring"]
Fraud --> Atomic["Begin atomic transaction"]
Atomic --> Debit["Create DEBIT ledger entry"]
Debit --> UpdateVolume["Update daily volume"]
UpdateVolume --> Complete["Mark transaction COMPLETED"]
Complete --> Return200["Return success with transaction_id, new_balance"]
```

**Diagram sources**
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)
- [wallet_service.py:758-800](file://app/wallet/services/wallet_service.py#L758-L800)

**Section sources**
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)
- [wallet_service.py:758-800](file://app/wallet/services/wallet_service.py#L758-L800)

### Recipient Resolution
- Endpoint: POST /api/wallet/recipients/resolve
- Authentication: Required (login_required)
- Request body: identifier (phone number or other supported identity)
- Response: success with found, trusted, recipient details; 404 if not found

Key behaviors:
- Returns masked identifiers and trust status without exposing internal IDs.
- Untrusted recipients must not be used as transfer destinations.

**Section sources**
- [wallet_api.py:409-495](file://app/wallet/api/wallet_api.py#L409-L495)

### Account Lifecycle and Activation
- Browser route: GET/POST /wallet/activate
- Behavior: Requires login and fresh session; validates terms acceptance; sets verified flag and records audit events; redirects to PIN setup if missing.

- Browser route: GET/POST /wallet/create
- Behavior: Requires email verification and terms acceptance; resolves home currency; creates account; records creation tracker and audit log.

- Dashboard routing: GET /wallet/dashboard
- Behavior: Renders wallet dashboard with balance, recent transactions, and limits; handles no-wallet state.

**Section sources**
- [routes.py:184-289](file://app/wallet/routes.py#L184-L289)
- [routes.py:560-737](file://app/wallet/routes.py#L560-L737)
- [routes.py:332-465](file://app/wallet/routes.py#L332-L465)

### Double-Entry Accounting Principles
- Ledger entries are immutable and include entry type (DEBIT/CREDIT), amount, currency, and metadata.
- Balances are always derived from ledger entries; no direct balance column updates.
- Each financial operation writes paired entries within a single transaction to ensure integrity.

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
+string owner_type
+BigInteger user_id
+BigInteger organisation_id
+string account_type
+string status
+string currency
+bool is_frozen
+string frozen_reason
+datetime frozen_at
+decimal daily_volume
+decimal monthly_volume
+bool verified
+datetime terms_accepted_at
}
LedgerEntryModel --> AccountModel : "belongs to"
```

**Diagram sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger.py:161-203](file://app/wallet/models/ledger.py#L161-L203)

**Section sources**
- [ledger.py:52-131](file://app/wallet/models/ledger.py#L52-L131)
- [ledger.py:161-203](file://app/wallet/models/ledger.py#L161-L203)

### KYC Tier Requirements and Compliance Validation
- KYC levels determine feature availability and per-transaction/daily/monthly limits.
- Operational ceilings from WalletSystemConfig apply per action (deposit/withdraw/transfer).
- Regulatory cumulative limits are enforced via ledger-derived volume calculations.

```mermaid
flowchart TD
Start(["Transaction Request"]) --> KYCLevel["Get KYC level"]
KYCLevel --> PerTxn["Compute effective per-transaction limit"]
PerTxn --> DailyMonthly["Check daily/monthly cumulative limits"]
DailyMonthly --> Allowed{"Allowed?"}
Allowed --> |No| Block["Return LimitExceededError"]
Allowed --> |Yes| Proceed["Proceed with transaction"]
```

**Diagram sources**
- [kyc_limit_service.py:125-204](file://app/wallet/services/kyc_limit_service.py#L125-L204)
- [kyc_limit_service.py:206-274](file://app/wallet/services/kyc_limit_service.py#L206-L274)

**Section sources**
- [kyc_limit_service.py:125-204](file://app/wallet/services/kyc_limit_service.py#L125-L204)
- [kyc_limit_service.py:206-274](file://app/wallet/services/kyc_limit_service.py#L206-L274)

### Currency Configuration
- Home currency resolution order: explicit request > profile country mapping > configured platform default.
- Supported home currencies are validated; invalid values raise errors.
- Existing accounts retain their original currency even if unsupported for new wallets.

**Section sources**
- [home_currency_service.py:14-45](file://app/wallet/services/home_currency_service.py#L14-L45)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)
- [home_currency_service.py:130-152](file://app/wallet/services/home_currency_service.py#L130-L152)

### Security Considerations
- Authentication: All wallet API endpoints require login.
- Authorization: Ownership checks prevent operating on other users’ accounts; admin roles bypass ownership where appropriate.
- CSRF: State-changing endpoints require X-CSRF-Token header.
- Idempotency: Deposits and withdrawals require X-Idempotency-Key to prevent duplicates.
- Rate limiting: Financial endpoints are rate-limited per user.
- Fraud prevention: Fraud detection scoring can block transactions based on risk patterns.
- Freeze protection: Frozen wallets reject operations with clear error codes.

**Section sources**
- [wallet_api.py:55-86](file://app/wallet/api/wallet_api.py#L55-L86)
- [wallet_api.py:89-122](file://app/wallet/api/wallet_api.py#L89-L122)
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)
- [wallet_service.py:277-307](file://app/wallet/services/wallet_service.py#L277-L307)

## Dependency Analysis
- Wallet API depends on WalletService for domain logic.
- WalletService depends on repositories and models for persistence and ledger operations.
- KYCLimitService integrates with KYC configuration and regulatory volume calculator.
- HomeCurrencyService integrates with profile and platform config.

```mermaid
graph LR
API["wallet_api.py"] --> SVC["wallet_service.py"]
SVC --> REPO["Repositories"]
SVC --> MODEL["ledger.py"]
SVC --> KYC["kyc_limit_service.py"]
SVC --> HOME["home_currency_service.py"]
API --> STATUS["wallet_status_service.py"]
```

**Diagram sources**
- [wallet_api.py:44-45](file://app/wallet/api/wallet_api.py#L44-L45)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)
- [kyc_limit_service.py:125-204](file://app/wallet/services/kyc_limit_service.py#L125-L204)
- [home_currency_service.py:99-127](file://app/wallet/services/home_currency_service.py#L99-L127)
- [wallet_status_service.py:70-80](file://app/wallet/services/wallet_status_service.py#L70-L80)

**Section sources**
- [wallet_api.py:44-45](file://app/wallet/api/wallet_api.py#L44-L45)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)

## Performance Considerations
- Use pagination for transaction history and list endpoints.
- Leverage indexes on ledger_entries for balance and volume queries.
- Avoid unnecessary reads; resolve account server-side to minimize client complexity.
- Apply idempotency keys to prevent redundant processing.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Duplicate wallet creation: Ensure only one account per user; handle 409 WALLET_ALREADY_EXISTS.
- Missing CSRF token: Include X-CSRF-Token header for state-changing requests.
- Unsupported home currency: Validate currency against supported list; use resolver for defaults.
- Insufficient balance: Verify available balance and limits; handle INSUFFICIENT_BALANCE.
- Limit exceeded: Review KYC tier and operational ceilings; handle LIMIT_EXCEEDED.
- Wallet frozen: Check freeze status and reason; handle WALLET_FROZEN.

**Section sources**
- [wallet_api.py:388-402](file://app/wallet/api/wallet_api.py#L388-L402)
- [wallet_api.py:638-691](file://app/wallet/api/wallet_api.py#L638-L691)
- [wallet_api.py:794-800](file://app/wallet/api/wallet_api.py#L794-L800)

## Conclusion
The wallet account management API enforces strong financial integrity through double-entry accounting, atomic transactions, and comprehensive KYC and fraud controls. Clients should implement robust authentication, CSRF, idempotency, and error handling to ensure reliable and secure operations.

[No sources needed since this section summarizes without analyzing specific files]