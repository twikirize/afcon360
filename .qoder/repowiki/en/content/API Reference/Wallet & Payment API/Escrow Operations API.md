# Escrow Operations API

<cite>
**Referenced Files in This Document**
- [escrow_routes.py](file://app/admin/owner/escrow_routes.py)
- [escrow_services.py](file://app/admin/owner/escrow_services.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [ESCROW.md](file://app/wallet/ESCROW.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [marketplace_service.py](file://app/accommodation/services/marketplace_service.py)
- [setup_platform_escrow.py](file://scripts/setup_platform_escrow.py)
- [test_wallet_invoice_boundary.py](file://tests/transport/test_wallet_invoice_boundary.py)
- [test_f03b_refund_payout_idempotency.py](file://tests/wallet/test_f03b_refund_payout_idempotency.py)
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
This document provides comprehensive API documentation for escrow operations within the platform. It covers owner-facing HTTP endpoints for escrow account management, fund holding and release flows used by marketplace modules, settlement lifecycle, condition evaluation, automated release configuration, dispute-related controls, and security and compliance considerations. The goal is to help clients implement escrow setup, progress monitoring, and settlement workflows safely and correctly.

## Project Structure
Escrow functionality spans several modules:
- Owner dashboard routes for creating, viewing, freezing, unfreezing, and configuring escrow accounts.
- Escrow service layer that encapsulates business logic and audit logging.
- Wallet ledger models that define accounts, statuses, and immutable double-entry ledger entries.
- Marketplace integrations that hold funds in escrow and release payouts after completion.
- Setup script that provisions platform accounts and organization linkage.

```mermaid
graph TB
subgraph "Owner Dashboard"
OR["Owner Routes<br/>/admin/owner/escrow/*"]
OS["Escrow Service"]
end
subgraph "Wallet Core"
AM["AccountModel"]
LE["LedgerEntryModel"]
LR["LedgerRepository"]
end
subgraph "Marketplace Modules"
MS["MarketplaceService"]
MIS["MarketplaceInvoiceService"]
end
subgraph "Setup"
SP["setup_platform_escrow.py"]
end
OR --> OS
OS --> AM
OS --> LE
OS --> LR
MS --> AM
MS --> LE
MIS --> AM
MIS --> LE
SP --> AM
```

**Diagram sources**
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [ledger.py:58-455](file://app/wallet/models/ledger.py#L58-L455)
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)
- [setup_platform_escrow.py:34-196](file://scripts/setup_platform_escrow.py#L34-L196)

**Section sources**
- [ESCROW.md:1-403](file://app/wallet/ESCROW.md#L1-L403)
- [ESCROW_ARCHITECTURE.md:1-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L1-L315)

## Core Components
- Owner Escrow Routes: Provide HTTP endpoints for account creation, detail view, freeze/unfreeze, settings, and transaction listing. All require owner authentication.
- Escrow Service: Encapsulates account queries, creation with unique account numbers, balance derivation from ledger, transaction retrieval, stats aggregation, and audit logging.
- Wallet Ledger Models: Define AccountModel (accounts), LedgerEntryModel (immutable entries), enums for owner type, status, and account type, plus lifecycle methods like freeze/unfreeze.
- Marketplace Integrations: Hold guest payments into platform escrow, calculate commission, and release host payouts upon completion or refund workflows.
- Setup Script: Creates platform organization and five platform accounts (revenue, escrow, operations, settlement, reserve).

Key responsibilities:
- Fund holding: Guest payments are directed to platform escrow accounts.
- Release conditions: Payouts occur after service completion confirmation; automated release days can be configured.
- Dispute controls: Accounts can be frozen to stop all transactions until reviewed.
- Audit trail: Every create, freeze, unfreeze, and transfer is logged with actor identity and details.

**Section sources**
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [ledger.py:58-455](file://app/wallet/models/ledger.py#L58-L455)
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)
- [setup_platform_escrow.py:34-196](file://scripts/setup_platform_escrow.py#L34-L196)

## Architecture Overview
The escrow architecture centers on a platform-owned account model with strict separation between customer funds and operating funds. Funds flow from guests into escrow, then split into platform revenue and provider settlement based on completed services. Automated release days and dual authorization provide operational controls.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant OwnerRoutes as "Owner Escrow Routes"
participant EscrowSvc as "EscrowService"
participant Wallet as "Wallet Ledger"
participant Marketplace as "MarketplaceService"
Client->>OwnerRoutes : POST /admin/owner/escrow/create
OwnerRoutes->>EscrowSvc : create_escrow_account(service_type, limits, dual_auth)
EscrowSvc->>Wallet : insert AccountModel (platform, escrow)
EscrowSvc-->>OwnerRoutes : success + account_number
OwnerRoutes-->>Client : redirect to account detail
Client->>Marketplace : charge_guest(booking, amount, currency)
Marketplace->>Wallet : transfer(guest -> platform escrow)
Marketplace->>Wallet : record commission held
Marketplace-->>Client : payment_held(transaction_id)
Client->>Marketplace : release_host_payout(booking)
Marketplace->>Wallet : transfer(platform escrow -> host settlement)
Marketplace-->>Client : payout_released(transaction_id)
```

**Diagram sources**
- [escrow_routes.py:44-80](file://app/admin/owner/escrow_routes.py#L44-L80)
- [escrow_services.py:114-186](file://app/admin/owner/escrow_services.py#L114-L186)
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)

## Detailed Component Analysis

### Owner Escrow Endpoints
These endpoints manage escrow accounts and settings. They are protected by owner authentication and render templates for the owner dashboard.

- GET /admin/owner/escrow
  - Purpose: Dashboard overview with account list, balances, stats, and settings.
  - Response: HTML template rendering accounts, stats, service types, and system config values.

- GET /admin/owner/escrow/create
  - Purpose: Display form to create a new escrow account for a service type.
  - Parameters: None (GET).

- POST /admin/owner/escrow/create
  - Purpose: Create a new escrow account.
  - Request fields:
    - service_type: string, one of accommodation, transport, events, tourism, tournament, wallet.
    - account_name: optional string.
    - description: optional string.
    - daily_limit: numeric string (default 1000000).
    - monthly_limit: numeric string (default 10000000).
    - require_dual_auth: boolean flag (on/off).
  - Behavior: Validates service type, checks for existing account per service, generates unique account number, binds to platform org, sets defaults, logs action.
  - Response: Redirect to account detail on success; flash error on failure.

- GET /admin/owner/escrow/<uuid:account_id>
  - Purpose: View account details including balance and recent transactions.
  - Response: HTML template rendering account info, balance, transactions, and service metadata.

- POST /admin/owner/escrow/<uuid:account_id>/freeze
  - Purpose: Freeze an escrow account.
  - Request fields:
    - reason: required string explaining the freeze.
  - Behavior: Validates account existence and current status, freezes via model method, commits, logs action.
  - Response: Redirect to account detail with flash message.

- POST /admin/owner/escrow/<uuid:account_id>/unfreeze
  - Purpose: Unfreeze an escrow account.
  - Behavior: Validates account exists and is frozen, unfreezes via model method, commits, logs action.
  - Response: Redirect to account detail with flash message.

- GET /admin/owner/escrow/settings
  - Purpose: Display global escrow settings.
  - Response: HTML template rendering current settings.

- POST /admin/owner/escrow/settings
  - Purpose: Update global escrow settings.
  - Request fields:
    - auto_release_days: string (default 2).
    - min_balance_alert: string (default 1000).
    - require_dual_auth_default: boolean flag (on/off).
  - Behavior: Upserts SystemConfig rows with keys prefixed escrow_.
  - Response: Redirect to settings page with flash message.

- GET /admin/owner/escrow/transactions
  - Purpose: Paginated transaction history across escrow accounts, optionally filtered by account_id.
  - Query parameters:
    - account_id: optional UUID.
    - page: integer (default 1).
  - Response: HTML template rendering paginated ledger entries and account list.

Security and validation:
- All endpoints require owner login and ownership checks.
- Freezing requires a non-empty reason.
- Settings updates persist to SystemConfig with updated_by tracking.

**Section sources**
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)

### Escrow Service Layer
The service layer implements core business rules for escrow accounts:
- Listing accounts with derived balances.
- Retrieving specific accounts by UUID or service type.
- Creating accounts with unique account numbers, platform binding, and audit logging.
- Freezing and unfreezing accounts with state checks and logging.
- Computing balances via ledger repository.
- Aggregating statistics by service type.

Complexity and performance:
- Balance computation aggregates ledger entries per account and currency; indexes exist on account_id and currency to optimize queries.
- Stats aggregation iterates accounts and sums balances; suitable for dashboard loads but should be cached if high frequency.

Error handling:
- Creation validates service type and uniqueness per service.
- Platform org ID must be configured; otherwise creation fails early.
- Freeze/unfreeze validate current status and log errors on failures.

**Section sources**
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)

### Wallet Ledger Data Model
The wallet module defines the canonical financial data structures:
- AccountModel: Represents financial accounts with ownership, type, status, limits, and metadata. Includes freeze/unfreeze lifecycle methods.
- LedgerEntryModel: Immutable double-entry records with positive amounts, entry types, currency, and timestamps.
- Enums: EntryType (DEBIT/CREDIT), AccountOwnerType (user/organisation/platform/system), AccountStatus (active/frozen/closed/suspended), AccountType (revenue/escrow/operations/settlement/reserve/user_wallet/org_wallet).

Balance derivation:
- Balances are never stored; they are computed by summing ledger entries for the account and currency.

Constraints and integrity:
- Check constraints enforce positive amounts and valid entry types.
- Indexes support efficient balance queries and filtering.

**Section sources**
- [ledger.py:58-455](file://app/wallet/models/ledger.py#L58-L455)

### Marketplace Escrow Integration
Marketplace modules integrate escrow for holding and releasing funds:
- Charge guest: Transfers guest funds to platform escrow, records held commission, returns transaction identifier.
- Release host payout: Transfers from platform escrow to host settlement, marks commission released, logs approver and approval source.
- Refund workflows: Support refunds through approved paths, ensuring consistent ledger entries and idempotent behavior.

Settlement lifecycle:
- Payment held in escrow upon booking payment.
- Commission recorded as held.
- Host payout released after completion confirmation.
- Refunds processed via approved workflows.

Idempotency and verification:
- Settlement operations use deterministic identifiers and verify canonical wallet transactions before marking invoices paid.
- Tests assert exactly one payout transfer and correct ledger counts under concurrency.

**Section sources**
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)
- [test_wallet_invoice_boundary.py:633-677](file://tests/transport/test_wallet_invoice_boundary.py#L633-L677)
- [test_f03b_refund_payout_idempotency.py:1330-1367](file://tests/wallet/test_f03b_refund_payout_idempotency.py#L1330-L1367)

### Setup and Platform Accounts
The setup script provisions the platform organization and five platform accounts:
- Revenue (collects commissions).
- Escrow (holds guest payments).
- Operations (operating expenses).
- Settlement (bulk payouts).
- Reserve (contingency funds).

It prints the internal organization ID to configure PLATFORM_ORG_ID in environment variables.

**Section sources**
- [setup_platform_escrow.py:34-196](file://scripts/setup_platform_escrow.py#L34-L196)

## Dependency Analysis
Escrow components depend on:
- Owner routes depend on EscrowService and SystemConfig.
- EscrowService depends on AccountModel, LedgerEntryModel, LedgerRepository, and audit utilities.
- MarketplaceService depends on WalletService transfers and AccountModel resolution.
- Setup script depends on Organisation and AccountModel.

```mermaid
classDiagram
class EscrowService {
+get_all_escrow_accounts() List
+get_escrow_account(account_id) AccountModel?
+get_escrow_account_by_service(service_type) AccountModel?
+create_escrow_account(...) tuple
+freeze_account(account_id, reason, frozen_by) tuple
+unfreeze_account(account_id, unfrozen_by) tuple
+get_account_balance(account_id) Decimal
+get_account_transactions(account_id, limit) List
+get_service_stats() Dict
}
class AccountModel {
+id UUID
+account_number String
+account_name String
+account_type String
+owner_type String
+status String
+currency String
+extra_data JSONB
+freeze(reason, frozen_by) void
+unfreeze() void
}
class LedgerEntryModel {
+id UUID
+account_id UUID
+amount Numeric
+entry_type String
+currency String
+created_at DateTime
+meta JSONB
}
class MarketplaceService {
+charge_guest(...) tuple
+release_host_payout(booking_id) tuple
+refund_guest(...) tuple
}
EscrowService --> AccountModel : "queries"
EscrowService --> LedgerEntryModel : "reads"
MarketplaceService --> AccountModel : "resolves"
MarketplaceService --> LedgerEntryModel : "records"
```

**Diagram sources**
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [ledger.py:58-455](file://app/wallet/models/ledger.py#L58-L455)
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)

**Section sources**
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [ledger.py:58-455](file://app/wallet/models/ledger.py#L58-L455)
- [marketplace_service.py:399-548](file://app/accommodation/services/marketplace_service.py#L399-L548)

## Performance Considerations
- Balance queries rely on indexes on account_id and currency; ensure these remain intact when modifying ledger queries.
- Stats aggregation loops over all escrow accounts; consider caching results for dashboards under high load.
- Transaction pagination uses server-side ordering and limiting; avoid large per_page values to prevent heavy queries.
- Idempotent settlement operations reduce retry overhead and prevent duplicate payouts.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing platform organization ID: Run setup script and set PLATFORM_ORG_ID in environment.
- Duplicate escrow account per service: Each service type allows only one escrow account; reuse existing.
- Account frozen: Unfreeze via owner dashboard or contact compliance; frozen accounts block all transactions.
- Insufficient wallet balance: Guest must top up wallet or choose another payment method.
- Ledger balance mismatch: Investigate pre-existing inconsistencies and run reconciliation scripts.

**Section sources**
- [ESCROW.md:332-363](file://app/wallet/ESCROW.md#L332-L363)
- [ESCROW_ARCHITECTURE.md:278-303](file://app/wallet/ESCROW_ARCHITECTURE.md#L278-L303)

## Conclusion
The escrow system provides secure fund holding, clear release conditions, and robust administrative controls. Owner endpoints enable account management and configuration, while marketplace integrations ensure funds move correctly from guests to escrow and then to providers upon completion. Security measures include owner-only access, audit trails, dual authorization options, and frozen account enforcement. Clients should follow the documented workflows for setup, monitoring, and settlement to maintain compliance and reliability.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Escrow Lifecycle Flowchart
```mermaid
flowchart TD
Start(["Guest Payment"]) --> Hold["Funds Held in Platform Escrow"]
Hold --> Confirm{"Service Completed?"}
Confirm --> |Yes| Split["Split: Host Payout + Platform Commission"]
Split --> HostPayout["Transfer to Host Settlement"]
Split --> PlatformRevenue["Transfer to Platform Revenue"]
Confirm --> |No| Review["Dispute or Cancellation"]
Review --> Refund["Refund Guest via Approved Workflow"]
Refund --> End(["Settlement Complete"])
HostPayout --> End
PlatformRevenue --> End
```

[No sources needed since this diagram shows conceptual workflow, not actual code structure]

### Practical Client Implementation Examples
- Escrow setup:
  - Call POST /admin/owner/escrow/create with service_type and limits.
  - Store returned account_number for future references.
- Progress monitoring:
  - Poll GET /admin/owner/escrow/<uuid:account_id> to retrieve balance and recent transactions.
  - Use GET /admin/owner/escrow/transactions?page=...&account_id=... for full history.
- Settlement workflows:
  - Integrate charge_guest to hold funds in escrow and capture transaction_id.
  - On completion, call release_host_payout to transfer funds to host settlement.
  - For refunds, use approved refund workflows to ensure consistent ledger entries.

[No sources needed since this section provides general guidance]

### Security Considerations
- Owner-only access enforced via decorators.
- Audit logging for all critical actions.
- No automatic creation of escrow accounts; explicit owner action required.
- Dual authorization configurable per account and globally.
- Frozen accounts block all incoming and outgoing transactions.
- Platform-only ownership ensures segregation of funds.

**Section sources**
- [ESCROW_ARCHITECTURE.md:222-229](file://app/wallet/ESCROW_ARCHITECTURE.md#L222-L229)
- [ESCROW.md:321-329](file://app/wallet/ESCROW.md#L321-L329)