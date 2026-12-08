# Escrow & Fund Holding System

<cite>
**Referenced Files in This Document**
- [ESCROW.md](file://app/wallet/ESCROW.md)
- [ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [GLOBAL_FUNDS_ARCHITECTURE.md](file://app/wallet/GLOBAL_FUNDS_ARCHITECTURE.md)
- [setup_platform_escrow.py](file://scripts/setup_platform_escrow.py)
- [escrow_routes.py](file://app/admin/owner/escrow_routes.py)
- [escrow_services.py](file://app/admin/owner/escrow_services.py)
- [commission_service.py](file://app/wallet/services/commission_service.py)
- [marketplace_service.py](file://app/accommodation/services/marketplace_service.py)
- [assignment_service.py](file://app/transport/services/assignment_service.py)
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
This document explains the escrow and fund holding system that secures customer payments until service delivery is confirmed, then releases funds to providers while collecting platform commissions and fees. It covers account types, fund locking and unlocking, conditional release triggers, commission calculation, dispute handling, compliance and audit requirements, and operational guidance for creating escrow arrangements, holding funds, releasing payments, and resolving disputes.

## Project Structure
The escrow system spans wallet models, owner management routes and services, setup scripts, and integration points across modules such as accommodation, transport, events, tourism, and tournament. The owner dashboard provides UI for managing escrow accounts, viewing balances, freezing/unfreezing accounts, and configuring global settings.

```mermaid
graph TB
subgraph "Owner Management"
R["escrow_routes.py"]
S["escrow_services.py"]
end
subgraph "Wallet Core"
L["AccountModel / LedgerEntryModel"]
LR["LedgerRepository"]
end
subgraph "Setup"
SP["setup_platform_escrow.py"]
end
subgraph "Modules Using Escrow"
ACC["accommodation marketplace_service.py"]
TRN["transport assignment_service.py"]
end
R --> S
S --> L
S --> LR
SP --> L
ACC --> L
TRN --> L
```

**Diagram sources**
- [escrow_routes.py:1-214](file://app/admin/owner/escrow_routes.py#L1-L214)
- [escrow_services.py:1-297](file://app/admin/owner/escrow_services.py#L1-L297)
- [setup_platform_escrow.py:1-196](file://scripts/setup_platform_escrow.py#L1-L196)
- [marketplace_service.py:1402-1448](file://app/accommodation/services/marketplace_service.py#L1402-L1448)
- [assignment_service.py:588-618](file://app/transport/services/assignment_service.py#L588-L618)

**Section sources**
- [ESCROW.md:1-403](file://app/wallet/ESCROW.md#L1-L403)
- [ESCROW_ARCHITECTURE.md:1-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L1-L315)

## Core Components
- Platform accounts: revenue, escrow, operations, settlement, reserve. These are created by a one-time setup script and bound to the platform organization.
- Service-specific escrow accounts: one per service type (e.g., accommodation, transport, events), identified via extra_data.service_type.
- Owner management: create, view, freeze/unfreeze, and configure escrow accounts through owner-only routes and services.
- Commission and fees: calculated at completion or refund time using configured rules and agent terms where applicable.
- Dispute and refund workflows: reconciliation checks against original payment and escrow records; external execution or recovery paths when needed.
- Audit and compliance: owner actions logged, frozen accounts block transactions, balances derived from ledger entries.

Key responsibilities:
- Account lifecycle and visibility: creation, active/frozen states, balance derivation, transaction history.
- Integration hooks: modules deposit into escrow on payment and release upon service completion.
- Settings: auto-release days, minimum balance alerts, default dual authorization behavior.

**Section sources**
- [ESCROW.md:24-44](file://app/wallet/ESCROW.md#L24-L44)
- [ESCROW.md:290-318](file://app/wallet/ESCROW.md#L290-L318)
- [ESCROW_ARCHITECTURE.md:14-24](file://app/wallet/ESCROW_ARCHITECTURE.md#L14-L24)
- [ESCROW_ARCHITECTURE.md:73-83](file://app/wallet/ESCROW_ARCHITECTURE.md#L73-L83)
- [ESCROW_ARCHITECTURE.md:210-218](file://app/wallet/ESCROW_ARCHITECTURE.md#L210-L218)

## Architecture Overview
The escrow architecture separates customer funds from operating funds, holds them in platform-owned escrow accounts, and releases them conditionally after service confirmation. Platform commissions and fees are collected separately.

```mermaid
sequenceDiagram
participant Guest as "Guest"
participant Module as "Module Payment Flow"
participant Wallet as "Wallet/Ledger"
participant Escrow as "Escrow Account"
participant Provider as "Provider Settlement"
participant Revenue as "Platform Revenue"
Guest->>Module : "Pay for service"
Module->>Wallet : "Debit guest wallet"
Wallet-->>Escrow : "Credit escrow (hold)"
Note over Escrow : "Funds held until service completion"
Module->>Module : "Service completed and confirmed"
Module->>Escrow : "Release provider amount"
Escrow-->>Provider : "Credit settlement"
Module->>Revenue : "Collect commission"
Revenue-->>Revenue : "Credit platform revenue"
```

**Diagram sources**
- [ESCROW.md:47-63](file://app/wallet/ESCROW.md#L47-L63)
- [ESCROW.md:290-318](file://app/wallet/ESCROW.md#L290-L318)

## Detailed Component Analysis

### Platform Accounts and Setup
- A one-time script creates the platform organization and five platform accounts with distinct purposes and limits.
- The script prints the internal organization ID to set in environment configuration so all platform accounts bind correctly.

```mermaid
flowchart TD
Start(["Run setup script"]) --> CreateOrg["Create or find platform org"]
CreateOrg --> CreateAccounts["Create 5 platform accounts<br/>revenue, escrow, operations, settlement, reserve"]
CreateAccounts --> PrintID["Print PLATFORM_ORG_ID"]
PrintID --> EnvConfig["Set PLATFORM_ORG_ID in .env"]
EnvConfig --> End(["Ready for escrow usage"])
```

**Diagram sources**
- [setup_platform_escrow.py:93-164](file://scripts/setup_platform_escrow.py#L93-L164)
- [setup_platform_escrow.py:167-196](file://scripts/setup_platform_escrow.py#L167-L196)

**Section sources**
- [ESCROW.md:66-144](file://app/wallet/ESCROW.md#L66-L144)
- [setup_platform_escrow.py:34-90](file://scripts/setup_platform_escrow.py#L34-L90)

### Escrow Account Lifecycle and Ownership
- Escrow accounts are platform-owned and service-isolated via extra_data.service_type.
- Creation is explicit via owner dashboard or setup script; no automatic creation by payment flows.
- Frozen accounts cannot process new transactions; existing funds remain locked until unfrozen or manually released.

```mermaid
stateDiagram-v2
[*] --> NoAccount
NoAccount --> Active : "Owner creates via dashboard or setup"
Active --> Frozen : "Freeze (owner/compliance)"
Frozen --> Active : "Unfreeze (owner/compliance)"
Active --> Active : "Receive/pay within limits"
```

**Diagram sources**
- [ESCROW_ARCHITECTURE.md:86-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L86-L118)

**Section sources**
- [ESCROW_ARCHITECTURE.md:14-24](file://app/wallet/ESCROW_ARCHITECTURE.md#L14-L24)
- [ESCROW_ARCHITECTURE.md:86-118](file://app/wallet/ESCROW_ARCHITECTURE.md#L86-L118)

### Owner Management Routes and Services
- Owner-only routes provide dashboard overview, create, detail, freeze/unfreeze, settings, and transaction views.
- Services encapsulate business logic: listing accounts with balances, lookup by UUID or service type, creation with validation and audit logging, freeze/unfreeze with state checks, balance retrieval, transaction queries, and aggregated stats.

```mermaid
classDiagram
class EscrowService {
+get_all_escrow_accounts() Dict[]
+get_escrow_account(account_id) AccountModel?
+get_escrow_account_by_service(service_type) AccountModel?
+create_escrow_account(...) tuple
+freeze_account(account_id, reason, frozen_by) tuple
+unfreeze_account(account_id, unfrozen_by) tuple
+get_account_balance(account_id) Decimal
+get_account_transactions(account_id, limit) List
+get_service_stats() Dict
}
class EscrowRoutes {
+escrow_index()
+escrow_create()
+escrow_detail(account_id)
+escrow_freeze(account_id)
+escrow_unfreeze(account_id)
+escrow_settings()
+escrow_transactions()
}
EscrowRoutes --> EscrowService : "delegates"
```

**Diagram sources**
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)

**Section sources**
- [escrow_routes.py:25-214](file://app/admin/owner/escrow_routes.py#L25-L214)
- [escrow_services.py:62-297](file://app/admin/owner/escrow_services.py#L62-L297)

### Commission Calculation and Platform Fees
- Commission rates can be sourced from agent terms for cash-in/cash-out directions or from application config rules.
- At completion or refund scenarios, the system calculates platform commission and ensures reconciliation with original payment and escrow records.

```mermaid
flowchart TD
Start(["Calculate commission"]) --> SourceType{"Source type?"}
SourceType --> |deposit/withdraw| AgentTerms["Read agent direction terms"]
SourceType --> |other| ConfigRules["Read COMMISSION_RULES"]
AgentTerms --> RateCalc["Compute rate and agent share"]
ConfigRules --> RateCalc
RateCalc --> Apply["Apply to amount and platform fee"]
Apply --> Result(["Commission value"])
```

**Diagram sources**
- [commission_service.py:38-64](file://app/wallet/services/commission_service.py#L38-L64)

**Section sources**
- [commission_service.py:38-64](file://app/wallet/services/commission_service.py#L38-L64)

### Conditional Release Triggers and Automated Release Conditions
- Funds are held in escrow until service completion is confirmed by the relevant module.
- Global settings include auto-release days after service completion; these settings are stored in system configuration and surfaced in the owner settings page.
- Transport terminal transitions wire release logic to free resources and finalize assignments.

```mermaid
sequenceDiagram
participant Module as "Accommodation/Transport/etc."
participant Escrow as "Escrow Account"
participant Provider as "Provider Settlement"
participant Revenue as "Platform Revenue"
Module->>Escrow : "Hold funds on payment"
Module->>Module : "Mark service completed"
alt Auto-release enabled
Module->>Escrow : "Auto-release after configured days"
else Manual release
Module->>Escrow : "Release on confirmation"
end
Escrow-->>Provider : "Transfer provider amount"
Escrow-->>Revenue : "Transfer platform commission"
```

**Diagram sources**
- [ESCROW.md:290-318](file://app/wallet/ESCROW.md#L290-L318)
- [ESCROW.md:205-214](file://app/wallet/ESCROW.md#L205-L214)
- [assignment_service.py:588-618](file://app/transport/services/assignment_service.py#L588-L618)

**Section sources**
- [ESCROW.md:205-214](file://app/wallet/ESCROW.md#L205-L214)
- [ESCROW.md:290-318](file://app/wallet/ESCROW.md#L290-L318)
- [assignment_service.py:588-618](file://app/transport/services/assignment_service.py#L588-L618)

### Dispute Resolution and Refund Workflows
- Refund requests are screened against hard flags such as missing original payment or escrow records; if unreconcilable, the request remains in review.
- If the original payment channel is external, the workflow may require external execution before marking refunded.
- If escrow has already been released or cannot be reconciled, financial recovery is required before payment.

```mermaid
flowchart TD
Start(["Refund request"]) --> Screen["Screen against hard flags"]
Screen --> Flags{"Hard flags present?"}
Flags --> |Yes| Review["Keep in review"]
Flags --> |No| Channel{"External payment channel?"}
Channel --> |Yes| ExternalPending["Approved pending external execution"]
Channel --> |No| EscrowCheck{"Escrow held and reconcilable?"}
EscrowCheck --> |Yes| ProcessRefund["Process refund from escrow"]
EscrowCheck --> |No| RecoveryRequired["Financial recovery required"]
Review --> End(["End"])
ExternalPending --> End
ProcessRefund --> End
RecoveryRequired --> End
```

**Diagram sources**
- [marketplace_service.py:1402-1448](file://app/accommodation/services/marketplace_service.py#L1402-L1448)

**Section sources**
- [marketplace_service.py:1402-1448](file://app/accommodation/services/marketplace_service.py#L1402-L1448)

### Practical Examples
- Creating an escrow arrangement:
  - Use the owner dashboard to create a service-specific escrow account; each service type allows only one escrow account.
  - Configure daily/monthly volume limits and optional dual authorization.
- Holding funds:
  - When a guest pays, funds are transferred to the platform escrow account and held until service completion.
- Releasing payments:
  - After service completion confirmation, the system releases the provider amount to settlement and transfers the platform commission to revenue.
- Handling disputes:
  - Refund screening checks original payment and escrow records; external channels may require pending execution; recovery is required if escrow cannot be reconciled.

**Section sources**
- [ESCROW.md:148-214](file://app/wallet/ESCROW.md#L148-L214)
- [ESCROW.md:290-318](file://app/wallet/ESCROW.md#L290-L318)
- [marketplace_service.py:1402-1448](file://app/accommodation/services/marketplace_service.py#L1402-L1448)

### Regulatory Compliance, Audit Requirements, and Financial Reporting
- Compliance rules:
  - No auto-creation of escrow accounts; explicit owner action required.
  - Dual authorization configurable per account; enforced at transfer time.
  - Frozen accounts stop all transactions until unfrozen.
  - Platform-only ownership; balances derived from ledger entries to prevent tampering.
- Audit trail:
  - Every create, freeze, unfreeze, and transfer is logged with actor and details.
- Financial reporting:
  - Platform accounts map to IFRS categories; balances are computed from immutable ledger entries.
  - Transaction history is available per account and globally filtered by account.

**Section sources**
- [ESCROW.md:321-329](file://app/wallet/ESCROW.md#L321-L329)
- [ESCROW_ARCHITECTURE.md:222-229](file://app/wallet/ESCROW_ARCHITECTURE.md#L222-L229)
- [ESCROW_ARCHITECTURE.md:289-302](file://app/wallet/ESCROW_ARCHITECTURE.md#L289-L302)

## Dependency Analysis
The escrow system depends on wallet models and repositories for account and ledger operations, owner routes and services for management, and module integrations for payment and release flows.

```mermaid
graph TB
R["escrow_routes.py"] --> S["escrow_services.py"]
S --> M["AccountModel / LedgerEntryModel"]
S --> LR["LedgerRepository"]
SP["setup_platform_escrow.py"] --> M
ACC["accommodation marketplace_service.py"] --> M
TRN["transport assignment_service.py"] --> M
CS["commission_service.py"] --> ACC
```

**Diagram sources**
- [escrow_routes.py:1-214](file://app/admin/owner/escrow_routes.py#L1-L214)
- [escrow_services.py:1-297](file://app/admin/owner/escrow_services.py#L1-L297)
- [setup_platform_escrow.py:1-196](file://scripts/setup_platform_escrow.py#L1-L196)
- [marketplace_service.py:1402-1448](file://app/accommodation/services/marketplace_service.py#L1402-L1448)
- [assignment_service.py:588-618](file://app/transport/services/assignment_service.py#L588-L618)
- [commission_service.py:38-64](file://app/wallet/services/commission_service.py#L38-L64)

**Section sources**
- [ESCROW_ARCHITECTURE.md:266-275](file://app/wallet/ESCROW_ARCHITECTURE.md#L266-L275)

## Performance Considerations
- Balance derivation:
  - Balances are computed from ledger entries rather than stored columns; ensure efficient queries and indexing on account_id and currency for high-volume environments.
- Pagination and limits:
  - Transaction lists use pagination and limits to avoid large result sets.
- Concurrency and locks:
  - Terminal transitions and releases should preserve row-level safety; ensure database constraints and session options prevent partial updates.
- Volume controls:
  - Daily and monthly volume limits help cap exposure and guide capacity planning.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing platform organization ID:
  - Ensure PLATFORM_ORG_ID is set in environment configuration after running the setup script.
- Duplicate constraint errors:
  - Remove legacy constraints that block multiple accounts per organization, then re-run migrations.
- Escrow account already exists:
  - Each service type allows only one escrow account; use the existing account.
- Account frozen:
  - Unfreeze via the owner dashboard or contact compliance.
- Insufficient wallet balance:
  - Guest must top up wallet or choose another payment method.

**Section sources**
- [ESCROW.md:332-341](file://app/wallet/ESCROW.md#L332-L341)

## Conclusion
The escrow and fund holding system provides secure, auditable, and compliant management of customer funds. It isolates platform revenue from customer-held funds, enforces conditional release upon service completion, supports dispute resolution with reconciliation checks, and offers owner-driven controls for account lifecycle and global settings. Proper setup, configuration, and adherence to compliance rules ensure reliable operation at scale.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Quick Reference Card
- Setup steps: run migration, run setup script, set environment variables, restart application.
- Owner URLs: platform accounts, escrow dashboard, create escrow, settings, transactions.
- Account map: revenue, escrow, operations, settlement, reserve.
- Money flow: guest pays to escrow; host paid from settlement; platform keeps revenue.

**Section sources**
- [ESCROW.md:366-396](file://app/wallet/ESCROW.md#L366-L396)