# Escrow System

<cite>
**Referenced Files in This Document**
- [ESCROW.md](file://app/wallet/ESCROW.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [ledger.py](file://app/wallet/models/ledger.py)
- [escrow_services.py](file://app/admin/owner/escrow_services.py)
- [escrow_routes.py](file://app/admin/owner/escrow_routes.py)
- [commission_service.py](file://app/wallet/services/commission_service.py)
- [marketplace_invoice_service.py](file://app/wallet/services/marketplace_invoice_service.py)
- [marketplace_service.py](file://app/accommodation/services/marketplace_service.py)
- [test_wallet_invoice_boundary.py](file://tests/transport/test_wallet_invoice_boundary.py)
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
This document explains the AFCON360 escrow system that holds customer funds during marketplace transactions, releases them conditionally, and supports dispute resolution. It covers account structure, fund locking, conditional release logic, commission calculation and distribution, lifecycle states, automated triggers, manual workflows, audit trails, examples, security, fraud prevention, and regulatory compliance.

## Project Structure
The escrow system is implemented across wallet models, owner management routes and services, marketplace invoice settlement, and module-specific integration points such as accommodation.

```mermaid
graph TB
subgraph "Wallet Layer"
A["AccountModel<br/>LedgerEntryModel"]
B["LedgerRepository"]
C["CommissionService"]
D["MarketplaceInvoiceService"]
end
subgraph "Owner Management"
E["EscrowService"]
F["Escrow Routes"]
end
subgraph "Modules"
G["Accommodation MarketplaceService"]
H["Transport / Events / Tourism"]
end
A --> B
E --> A
E --> B
F --> E
D --> A
D --> B
G --> D
H --> D
```

**Diagram sources**
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [escrow_routes.py:18-214](file://app/admin/owner/escrow_routes.py#L18-L214)
- [commission_service.py:22-145](file://app/wallet/services/commission_service.py#L22-L145)
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [marketplace_service.py:511-528](file://app/accommodation/services/marketplace_service.py#L511-L528)

**Section sources**
- [ESCROW.md:24-63](file://app/wallet/ESCROW.md#L24-L63)
- [ESCROW_ARCHITECTURE.md:27-83](file://app/wallet/ESCROW_ARCHITECTURE.md#L27-L83)

## Core Components
- Platform accounts: revenue, escrow, operations, settlement, reserve.
- Account model with platform flags, status, limits, and freeze/unfreeze behavior.
- Double-entry ledger for immutable transaction records; balances are derived at query time.
- Owner-only escrow management service and routes for creation, freezing, unfreezing, and settings.
- Commission service for calculating and recording commissions.
- Marketplace invoice service for verifying settlement against canonical wallet transfers.
- Module integrations (e.g., accommodation) to move funds into escrow and release payouts.

Key responsibilities:
- Hold funds securely until conditions are met.
- Enforce dual authorization and audit logging for high-risk actions.
- Provide clear state transitions for hold, release, refund, and dispute.
- Support automated release windows and manual intervention.

**Section sources**
- [ESCROW.md:24-63](file://app/wallet/ESCROW.md#L24-L63)
- [ESCROW.md:321-328](file://app/wallet/ESCROW.md#L321-L328)
- [ESCROW_ARCHITECTURE.md:14-24](file://app/wallet/ESCROW_ARCHITECTURE.md#L14-L24)
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)
- [commission_service.py:22-145](file://app/wallet/services/commission_service.py#L22-L145)
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)

## Architecture Overview
The escrow architecture centers on a single platform-owned account set and double-entry ledger. Funds flow from customers into the platform escrow account, then split between provider payout and platform commission upon completion or approved refund.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Module as "Module (e.g., Accommodation)"
participant Invoice as "MarketplaceInvoiceService"
participant Wallet as "WalletService"
participant Ledger as "LedgerEntries"
participant Escrow as "Platform Escrow Account"
participant Settlement as "Settlement Account"
participant Revenue as "Revenue Account"
Guest->>Module : "Initiate payment"
Module->>Invoice : "Create invoice / intent"
Invoice->>Wallet : "Transfer to escrow (hold)"
Wallet->>Ledger : "Debit guest, Credit escrow"
Note over Ledger : "Immutable entries; balance derived"
Module->>Module : "Service completed"
Module->>Invoice : "Settle after completion"
Invoice->>Wallet : "Release to provider + commission"
Wallet->>Ledger : "Debit escrow, Credit provider & platform"
Note over Escrow,Settlement,Revenue : "Funds split per policy"
```

**Diagram sources**
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [test_wallet_invoice_boundary.py:378-460](file://tests/transport/test_wallet_invoice_boundary.py#L378-L460)
- [marketplace_service.py:511-528](file://app/accommodation/services/marketplace_service.py#L511-L528)
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)

## Detailed Component Analysis

### Escrow Account Model and Fund Locking
- AccountModel carries ownership, type, status, limits, and platform flags.
- AccountStatus includes active, frozen, closed, suspended.
- Freeze/unfreeze methods update status and metadata; frozen accounts block new transactions.
- Balances are never stored; they are computed from LedgerEntryModel records.

```mermaid
classDiagram
class AccountModel {
+id
+account_number
+account_name
+account_type
+owner_type
+user_id
+platform_account
+status
+currency
+is_frozen
+daily_volume_limit
+monthly_volume_limit
+require_dual_authorization
+extra_data
+display_type()
+freeze(reason, frozen_by)
+unfreeze()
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
AccountModel "1" o-- "*" LedgerEntryModel : "balances derived from"
```

**Diagram sources**
- [ledger.py:58-132](file://app/wallet/models/ledger.py#L58-L132)
- [ledger.py:161-416](file://app/wallet/models/ledger.py#L161-L416)

**Section sources**
- [ledger.py:142-159](file://app/wallet/models/ledger.py#L142-L159)
- [ledger.py:252-336](file://app/wallet/models/ledger.py#L252-L336)
- [ledger.py:401-416](file://app/wallet/models/ledger.py#L401-L416)

### Escrow Service and Owner Management
- EscrowService provides CRUD-like operations for platform escrow accounts: list, get by ID/service, create, freeze, unfreeze, balance, transactions, and stats.
- Creation enforces one escrow account per service type and binds to the platform organisation.
- Freezing/unfreezing logs owner actions and updates account status.
- Balance queries use LedgerRepository to compute sums from ledger entries.

```mermaid
flowchart TD
Start(["Owner Action"]) --> Create{"Create Escrow?"}
Create --> |Yes| Validate["Validate service_type<br/>Check existing account"]
Validate --> Build["Build AccountModel<br/>Set platform flags, limits, extra_data"]
Build --> Persist["Persist and log action"]
Create --> |No| Manage{"Freeze/Unfreeze?"}
Manage --> |Freeze| Freeze["Update status=frozen<br/>Log action"]
Manage --> |Unfreeze| Unfreeze["Update status=active<br/>Log action"]
Manage --> Query["Query balance/transactions"]
Persist --> End(["Done"])
Freeze --> End
Unfreeze --> End
Query --> End
```

**Diagram sources**
- [escrow_services.py:113-186](file://app/admin/owner/escrow_services.py#L113-L186)
- [escrow_services.py:187-242](file://app/admin/owner/escrow_services.py#L187-L242)
- [escrow_services.py:244-297](file://app/admin/owner/escrow_services.py#L244-L297)

**Section sources**
- [escrow_services.py:22-59](file://app/admin/owner/escrow_services.py#L22-L59)
- [escrow_services.py:62-112](file://app/admin/owner/escrow_services.py#L62-L112)
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)

### Commission Calculation and Distribution
- CommissionService reads rules from app config or agent terms and calculates commission amounts.
- record_commission persists an AgentCommission record without performing ledger postings; actual payouts create ledger entries later.
- For marketplace transactions, platform commission is separated from provider payout when releasing from escrow.

```mermaid
flowchart TD
A["Transaction Amount"] --> B["Get Rule by Source Type"]
B --> C{"Platform Fee Provided?"}
C --> |Yes| D["Base = Platform Fee"]
C --> |No| E["Base = Amount × Rate"]
D --> F["Quantize to 6 decimals"]
E --> F
F --> G["Record Commission (pending)"]
G --> H["Payout creates ledger entries"]
```

**Diagram sources**
- [commission_service.py:42-76](file://app/wallet/services/commission_service.py#L42-L76)
- [commission_service.py:78-114](file://app/wallet/services/commission_service.py#L78-L114)

**Section sources**
- [commission_service.py:22-145](file://app/wallet/services/commission_service.py#L22-L145)

### Conditional Release and Dispute Resolution
- MarketplaceInvoiceService verifies that the canonical wallet transfer matches the invoice before marking it paid.
- Module-specific flows (e.g., accommodation) handle release to host payout and platform commission, and support refunds with human review and external execution paths.
- Refund workflow tracks risk flags, integrity checks, and requires approval when automatic authorization is not safe.

```mermaid
sequenceDiagram
participant Module as "Accommodation Service"
participant Invoice as "MarketplaceInvoiceService"
participant Wallet as "WalletService"
participant Ledger as "Ledger"
participant Host as "Host Payout"
participant Platform as "Platform Revenue"
Module->>Invoice : "settle_after_completion(invoice, amount, currency)"
Invoice->>Wallet : "Verify canonical transfer"
Wallet-->>Invoice : "Verified"
Invoice->>Wallet : "Release to host + commission"
Wallet->>Ledger : "Debit escrow, Credit host & platform"
Module->>Module : "Refund request"
Module->>Module : "Screening + human review if needed"
Module->>Wallet : "Execute refund (system-initiated)"
Wallet->>Ledger : "Reverse partial/full amount"
```

**Diagram sources**
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [marketplace_service.py:752-822](file://app/accommodation/services/marketplace_service.py#L752-L822)
- [marketplace_service.py:1031-1062](file://app/accommodation/services/marketplace_service.py#L1031-L1062)
- [marketplace_service.py:1189-1214](file://app/accommodation/services/marketplace_service.py#L1189-L1214)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

**Section sources**
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [marketplace_service.py:511-528](file://app/accommodation/services/marketplace_service.py#L511-L528)
- [marketplace_service.py:752-822](file://app/accommodation/services/marketplace_service.py#L752-L822)
- [marketplace_service.py:1031-1062](file://app/accommodation/services/marketplace_service.py#L1031-L1062)
- [marketplace_service.py:1189-1214](file://app/accommodation/services/marketplace_service.py#L1189-L1214)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

### Escrow Lifecycle State Machine
```mermaid
stateDiagram-v2
[*] --> Active
Active --> Frozen : "Freeze (owner/compliance)"
Frozen --> Active : "Unfreeze (owner/compliance)"
Active --> Closed : "Close (policy)"
Frozen --> Closed : "Close (policy)"
note right of Active
Holds incoming payments
Supports outgoing transfers
end note
note right of Frozen
No new transactions
Existing funds locked
end note
```

**Diagram sources**
- [ESCROW_ARCHITECTURE.md:86-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L86-L118)
- [ledger.py:142-159](file://app/wallet/models/ledger.py#L142-L159)

### Automated Release Triggers and Manual Workflows
- Global settings include auto-release days and minimum balance alerts.
- Automated release occurs after service completion and the configured window elapses.
- Manual intervention is supported via owner dashboard freeze/unfreeze and module-specific refund approvals.

```mermaid
flowchart TD
S["Service Completed"] --> W["Wait Auto-Release Days"]
W --> R{"Auto-Release Reached?"}
R --> |Yes| Release["Release to Provider + Commission"]
R --> |No| Monitor["Monitor Balance Alerts"]
Monitor --> Manual{"Manual Intervention?"}
Manual --> |Yes| Approve["Approve Release/Refund"]
Manual --> |No| Wait
Approve --> Release
```

**Diagram sources**
- [escrow_routes.py:148-187](file://app/admin/owner/escrow_routes.py#L148-L187)
- [ESCROW.md:205-214](file://app/wallet/ESCROW.md#L205-L214)

### Audit Trails and Security Controls
- Every escrow action (create, freeze, unfreeze, transfer) is logged via owner action logging.
- Dual authorization can be required per account for high-risk transfers.
- Platform-only ownership ensures escrow accounts cannot be owned by external entities.
- Balances are derived from ledger entries to prevent tampering.

**Section sources**
- [ESCROW_ARCHITECTURE.md:22-24](file://app/wallet/ESCROW_ARCHITECTURE.md#L22-L24)
- [ESCROW.md:321-328](file://app/wallet/ESCROW.md#L321-L328)
- [escrow_services.py:169-177](file://app/admin/owner/escrow_services.py#L169-L177)
- [escrow_services.py:201-209](file://app/admin/owner/escrow_services.py#L201-L209)
- [escrow_services.py:230-238](file://app/admin/owner/escrow_services.py#L230-L238)

## Dependency Analysis
- EscrowService depends on AccountModel, LedgerRepository, and owner action logging.
- Escrow routes depend on EscrowService and SystemConfig for settings.
- MarketplaceInvoiceService depends on WalletService and canonical transaction verification.
- Module integrations call marketplace settlement and refund flows.

```mermaid
graph LR
Routes["Escrow Routes"] --> Service["EscrowService"]
Service --> Model["AccountModel"]
Service --> Repo["LedgerRepository"]
Service --> Log["log_owner_action"]
Invoice["MarketplaceInvoiceService"] --> Wallet["WalletService"]
Invoice --> Model
Invoice --> Repo
Module["Accommodation MarketplaceService"] --> Invoice
```

**Diagram sources**
- [escrow_routes.py:18-214](file://app/admin/owner/escrow_routes.py#L18-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [marketplace_service.py:511-528](file://app/accommodation/services/marketplace_service.py#L511-L528)

**Section sources**
- [escrow_routes.py:18-214](file://app/admin/owner/escrow_routes.py#L18-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)

## Performance Considerations
- Balance derivation uses indexed ledger queries; ensure indexes on account_id, currency, and created_at remain effective.
- Avoid storing balances in columns; always derive from ledger entries to maintain consistency.
- Use pagination for transaction lists and limit large queries to avoid heavy loads.
- Idempotency keys prevent duplicate transfers; tests validate duplicate rejection.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing platform organization configuration: run setup script and set environment variable.
- Duplicate key constraints: clean up legacy constraints before migration.
- Escrow account already exists: use the existing account per service type.
- Account frozen: unfreeze via owner dashboard or contact compliance.
- Insufficient wallet balance: prompt user to top up or choose another method.

**Section sources**
- [ESCROW.md:66-144](file://app/wallet/ESCROW.md#L66-L144)
- [ESCROW.md:332-341](file://app/wallet/ESCROW.md#L332-L341)

## Conclusion
The AFCON360 escrow system provides secure fund holding, conditional release, and robust dispute handling through a platform-owned account structure, double-entry ledger, and strict audit controls. It integrates with modules like accommodation to enforce marketplace policies, supports automated release windows, and enables manual interventions with full traceability.

[No sources needed since this section summarizes without analyzing specific files]