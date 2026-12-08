# Account Management & Wallet Operations

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [WALLET_SYSTEM_DOCUMENTATION.md](file://templates/wallet/WALLET_SYSTEM_DOCUMENTATION.md)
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
This document explains account management and wallet operations with a focus on wallet creation, funding, transfers, withdrawals, and balance management. It covers account types, ownership models, lifecycle states, KYC requirements, compliance checks, deposit and withdrawal flows, internal transfers, and balance synchronization. Security measures, fraud prevention, rate limiting, error handling patterns, troubleshooting guidance, and performance optimization tips are included to help both developers and operators implement and operate the system safely.

## Project Structure
The wallet subsystem is organized into routes (HTTP entry points), services (business logic), models (data schema), exceptions (error taxonomy), enums (shared constants), and supporting modules for KYC, payments, and native integrations. The most relevant files for this document are:
- Routes: wallet HTTP endpoints and orchestration
- Services: atomic financial operations, limits, FX, and notifications
- Models: accounts, ledger entries, and account metadata
- Exceptions: consistent error types across the module
- Enums: payment providers and methods
- KYC compliance: tier definitions and requirement labels
- Native withdrawal service: external payout flow
- Mobile API: mobile-specific transfer validation and routing
- Documentation: user-facing flows and prerequisites

```mermaid
graph TB
subgraph "Wallet Module"
R["Routes<br/>app/wallet/routes.py"]
S["Services<br/>app/wallet/services/wallet_service.py"]
M["Models<br/>app/wallet/models/ledger.py"]
E["Exceptions<br/>app/wallet/exceptions.py"]
EN["Enums<br/>app/wallet/enums.py"]
end
subgraph "Cross-Cutting"
KYC["KYC Compliance<br/>app/auth/kyc_compliance.py"]
NWS["Native Withdrawal Service<br/>app/wallet/services/native_withdrawal_service.py"]
MA["Mobile API<br/>app/auth/mobile_api.py"]
end
R --> S
S --> M
S --> E
S --> EN
R --> KYC
R --> NWS
R --> MA
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)

## Core Components
- Account model and ownership: Accounts represent financial accounts owned by users or organisations. Ownership is enforced via owner type and foreign keys. Balances are derived from double-entry ledger entries, never stored directly.
- Ledger entries: Immutable records of debits and credits that form the source of truth for balances.
- Wallet service: Encapsulates deposit, withdrawal, transfer, and balance queries with atomic transactions, idempotency, limit checks, FX conversion, fraud checks, and audit logging.
- Exceptions: A consistent set of domain errors for missing wallets, insufficient funds, frozen wallets, limit violations, unsupported currencies, PIN issues, and compliance blocks.
- KYC tiers and requirements: Tiered access controls and requirement labels drive feature gating and transaction limits.
- Payment providers and methods: Enumerations define supported providers and methods used throughout deposit and withdrawal flows.
- Native withdrawal service: Handles external payouts with quotes, fees, destination encryption, and provider submission state.
- Mobile API: Validates sender/recipient identity, currency matching, PIN presence, and resolves recipient accounts for mobile transfers.

Key responsibilities:
- Creation and activation of user accounts
- Funding via multiple sources with KYC and daily/monthly limits
- Internal transfers between accounts with PIN verification and idempotency
- Withdrawals to external destinations with quotes and provider integration
- Balance derivation from ledger entries for consistency and auditability

**Section sources**
- [ledger.py](file://app/wallet/models/ledger.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)

## Architecture Overview
The wallet architecture follows a strict separation of concerns:
- Routes handle HTTP requests, input validation, CSRF, and orchestration
- Services enforce business rules, atomicity, limits, FX, fraud, and audit
- Models define immutable ledger entries and account metadata
- Exceptions provide uniform error semantics
- KYC and compliance gate features and limits
- Native withdrawal and mobile API integrate external systems and client constraints

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Wallet Routes"
participant Service as "WalletService"
participant Repos as "Repositories"
participant Ledger as "LedgerEntries"
participant Audit as "AuditLog"
Client->>Routes : "POST /deposit"
Routes->>Service : "deposit(account_id, amount, currency, ...)"
Service->>Repos : "get_by_id(account_id, for_update=True)"
Repos-->>Service : "Account"
Service->>Service : "FX conversion if needed"
Service->>Service : "KYC + daily + monthly limits"
Service->>Service : "Fraud risk check"
Service->>Repos : "get_or_create(client_request_id)"
Service->>Ledger : "post_entries(CREDIT)"
Service->>Repos : "update_volume(daily)"
Service->>Audit : "record_deposit"
Service->>Repos : "update_status(COMPLETED)"
Service-->>Routes : "result"
Routes-->>Client : "success response"
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)

## Detailed Component Analysis

### Account Types, Ownership, and Lifecycle States
- Owner types: user, organisation, platform, system
- Account statuses: active, frozen, closed, suspended
- Account types: revenue, escrow, operations, settlement, reserve, user_wallet, org_wallet
- Ownership invariants: an account references either a user or an organisation, not both; organisation wallets are unique per (organisation, currency)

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
+id
+user_id
+organisation_id
+currency
+status
+account_type
+owner_type
+is_frozen
+frozen_reason
}
class LedgerEntryModel {
+id
+transaction_id
+account_id
+entry_type
+amount
+currency
+created_at
+meta
}
AccountModel "1" o-- "many" LedgerEntryModel : "owns"
```

**Diagram sources**
- [ledger.py](file://app/wallet/models/ledger.py)

**Section sources**
- [ledger.py](file://app/wallet/models/ledger.py)

### Wallet Creation and Activation Workflow
- Creation requires email verification and terms acceptance
- Home currency resolution occurs at first-wallet creation
- Creation is tracked and audited; ownership verification prevents hijacking
- Activation requires explicit opt-in and terms acceptance; audit logs record activation

```mermaid
flowchart TD
Start(["Start"]) --> CheckEmail["Check email verified"]
CheckEmail --> |No| RedirectCreate["Redirect to create page"]
CheckEmail --> |Yes| AcceptTerms["Accept terms"]
AcceptTerms --> |No| ShowForm["Show create form"]
AcceptTerms --> |Yes| ResolveCurrency["Resolve home currency"]
ResolveCurrency --> CreateAccount["Create account (verified=False)"]
CreateAccount --> TrackCreation["Track creation steps"]
TrackCreation --> VerifyOwnership["Verify ownership"]
VerifyOwnership --> AuditCreate["Record audit log"]
AuditCreate --> ActivateFlow["Redirect to activation"]
ActivateFlow --> End(["End"])
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)

**Section sources**
- [routes.py](file://app/wallet/routes.py)

### Deposit Process and Funding Sources
- Supported deposit sources include mobile money, Flutterwave, and authorized agents
- Amount validation, KYC limits, daily/monthly limits, and fraud checks are enforced
- Auto-FX converts non-home-currency deposits into the account’s home currency
- Idempotency ensures duplicate submissions do not double-credit
- Ledger CREDIT entry updates balance; daily volume increments; audit log records action

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Deposit Route"
participant Service as "WalletService.deposit"
participant FX as "FXService"
participant Repo as "Repositories"
participant Ledger as "Ledger"
participant Audit as "AuditLog"
Client->>Route : "POST /deposit (source, amount, currency)"
Route->>Service : "deposit(...)"
Service->>Repo : "get_by_id(account_id, for_update=True)"
alt Currency != account.currency
Service->>FX : "get_rate_safe(base, quote)"
FX-->>Service : "rate"
Service->>Service : "convert amount to home currency"
end
Service->>Service : "KYC + daily + monthly limits"
Service->>Service : "fraud risk check"
Service->>Repo : "get_or_create(client_request_id)"
Service->>Ledger : "post_entries(CREDIT)"
Service->>Repo : "update_volume(daily)"
Service->>Audit : "record_deposit"
Service->>Repo : "update_status(COMPLETED)"
Service-->>Route : "result"
Route-->>Client : "success"
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

### Transfer Between Accounts (Internal)
- Sender must have an active wallet; receiver must already have a wallet (no auto-create)
- Receiver lookup supports internal ID or public ID
- PIN verification required before transfer execution
- Atomic transaction debits sender and credits receiver with two ledger entries
- Idempotency key prevents duplicate transfers

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Send Route"
participant Service as "WalletService.transfer"
participant Repo as "Repositories"
participant Ledger as "Ledger"
Client->>Route : "POST /send (receiver_id, amount, currency, pin)"
Route->>Route : "validate sender/receiver accounts"
Route->>Service : "transfer(sender_account, receiver_account, amount, currency, pin)"
Service->>Repo : "lock sender account"
Service->>Service : "PIN verify + limits + fraud"
Service->>Ledger : "DEBIT sender"
Service->>Ledger : "CREDIT receiver"
Service->>Repo : "update volumes + status"
Service-->>Route : "result"
Route-->>Client : "success"
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)

**Section sources**
- [routes.py](file://app/wallet/routes.py)

### Withdrawal Process and External Payouts
- Withdrawals require active wallet, sufficient balance, and compliance checks
- Native withdrawal service manages quotes, fees, destination encryption, and provider submission state
- Transaction reserved with PENDING status until provider confirms completion

```mermaid
flowchart TD
Start(["Withdraw Request"]) --> Validate["Validate wallet + balance + limits"]
Validate --> Quote["Get quote (fee, network, destination)"]
Quote --> Reserve["Reserve transaction (PENDING)"]
Reserve --> Submit["Submit to provider"]
Submit --> ProviderOK{"Provider OK?"}
ProviderOK --> |Yes| Complete["Mark COMPLETED + update volumes"]
ProviderOK --> |No| Fail["Handle failure + rollback/rescue"]
Complete --> End(["End"])
Fail --> End
```

**Diagram sources**
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)

**Section sources**
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)

### Balance Synchronization and Derivation
- Balances are always derived from ledger entries at query time
- No direct balance column updates; integrity guaranteed by double-entry bookkeeping
- Daily and monthly volumes are updated alongside ledger entries and checked against operational and regulatory limits

```mermaid
flowchart TD
Query(["Balance Query"]) --> SumLedger["Sum DEBIT/CREDIT entries for account + currency"]
SumLedger --> Result["Return derived balance"]
```

**Diagram sources**
- [ledger.py](file://app/wallet/models/ledger.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

**Section sources**
- [ledger.py](file://app/wallet/models/ledger.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

### KYC Requirements and Compliance Checks
- KYC tiers define minimum requirements for features like send/withdraw
- Requirement labels map to documents and verifications (phone, name, national ID, selfie, proof of address, TIN, income source, bank reference, organisation registration, trading license, UBO)
- Activity-based tier requirements and thresholds control review/reporting triggers

```mermaid
flowchart TD
Start(["Feature Gate"]) --> GetTier["Compute current KYC tier"]
GetTier --> CheckReq["Check activity tier requirements"]
CheckReq --> Allowed{"Allowed?"}
Allowed --> |Yes| Proceed["Proceed with operation"]
Allowed --> |No| Block["Block + show next requirements"]
```

**Diagram sources**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)

**Section sources**
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)

### Security Measures, Fraud Prevention, Rate Limiting, and Error Handling
- Security:
  - CSRF validation on sensitive forms
  - Fresh user requirement for critical actions
  - Ownership checks and admin bypass only where appropriate
  - Transaction PIN verification for transfers
- Fraud prevention:
  - Risk checks integrated into deposit and transfer flows
  - Compliance block errors when rules trigger
- Rate limiting:
  - Operational daily and monthly limits enforced via ledger-derived volumes
  - Per-transaction limits configurable via application config
- Error handling:
  - Consistent exception types for wallet-not-found, insufficient balance, frozen wallet, limit exceeded, unsupported currency, PIN error, compliance block
  - Atomic transactions ensure zero compensation; failures roll back fully

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [exceptions.py](file://app/wallet/exceptions.py)

### Practical Examples and User Flows
- Creating a wallet:
  - Ensure email verified
  - Accept terms
  - Choose home currency (resolved automatically if not provided)
  - Account created with verified=False; redirect to activation
- Funding an account:
  - Select deposit source (mobile money, Flutterwave, agent)
  - Enter amount and currency
  - System validates KYC and limits, performs FX if needed, credits ledger, updates daily volume, records audit
- Executing a transfer:
  - Provide receiver identifier (internal ID or public ID)
  - Enter amount and currency
  - Provide transaction PIN
  - System debits sender, credits receiver, updates volumes, records audit
- Retrieving account information:
  - Dashboard displays derived balance, recent transactions, and effective limits
  - Overview shows home/local currency and balances

User-facing flows and prerequisites are documented in the wallet documentation.

**Section sources**
- [WALLET_SYSTEM_DOCUMENTATION.md](file://templates/wallet/WALLET_SYSTEM_DOCUMENTATION.md)
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

## Dependency Analysis
- Routes depend on services for all write paths and on repositories for data access
- Services depend on models for ledger and account schemas
- Services use enums for payment providers/methods
- KYC compliance influences feature gates and limits
- Native withdrawal service integrates external payout providers
- Mobile API enforces client-side constraints and resolves recipients

```mermaid
graph LR
Routes["Routes"] --> Service["WalletService"]
Service --> Repos["Repositories"]
Service --> Models["Models (Accounts/Ledger)"]
Service --> Exceptions["Exceptions"]
Service --> Enums["Enums"]
Routes --> KYC["KYC Compliance"]
Routes --> Native["Native Withdrawal Service"]
Routes --> Mobile["Mobile API"]
```

**Diagram sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)

**Section sources**
- [routes.py](file://app/wallet/routes.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [enums.py](file://app/wallet/enums.py)
- [kyc_compliance.py](file://app/auth/kyc_compliance.py)
- [native_withdrawal_service.py](file://app/wallet/services/native_withdrawal_service.py)
- [mobile_api.py](file://app/auth/mobile_api.py)

## Performance Considerations
- Use database-level atomic transactions to avoid partial updates and race conditions
- Prefer ledger-derived balances over cached counters to ensure correctness
- Apply idempotency keys to prevent duplicate processing under retries
- Quantize monetary values consistently to avoid floating-point drift
- Lock accounts during writes to prevent concurrent modifications
- Minimize side effects outside the transaction; fire-and-forget notifications should not break atomicity
- Indexes on ledger entries and accounts support efficient balance and volume queries

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Wallet not found:
  - Ensure the account exists for the user or organisation and matches the currency
  - Use account UUID as primary identifier; resolve from user ID only when necessary
- Insufficient balance:
  - Verify ledger entries exist; balances are derived, so check debit/credit history
- Frozen wallet:
  - Review frozen reason and unfreeze via administrative processes
- Limit exceeded:
  - Check KYC tier, daily/monthly operational limits, and regulatory thresholds
- Unsupported currency:
  - Confirm currency is supported and matches account home currency or FX conversion path
- Duplicate transaction:
  - Ensure idempotency key uniqueness; re-submitting same key returns existing result
- PIN errors:
  - Require transaction PIN for transfers; validate PIN before executing
- Compliance block:
  - Investigate rule triggers and adjust KYC or compliance settings as needed

Error types and messages are standardized through the exceptions module.

**Section sources**
- [exceptions.py](file://app/wallet/exceptions.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

## Conclusion
The wallet system enforces financial integrity through double-entry ledgers, atomic transactions, and comprehensive checks for KYC, limits, fraud, and compliance. Account creation and activation follow secure workflows with audit trails. Deposits support multiple sources with FX conversion, while transfers and withdrawals maintain strong security and idempotency guarantees. Balances are always derived from immutable ledger entries, ensuring consistency and auditability. Operators can rely on standardized exceptions and robust error handling to diagnose and resolve issues efficiently.

[No sources needed since this section summarizes without analyzing specific files]