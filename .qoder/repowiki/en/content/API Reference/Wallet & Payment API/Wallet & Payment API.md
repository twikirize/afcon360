# Wallet & Payment API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/wallet/routes.py)
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [transaction.py](file://app/wallet/models/transaction.py)
- [ledger.py](file://app/wallet/models/ledger.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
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
This document provides comprehensive API documentation for the wallet and payment subsystem, covering account management, transactions, deposits, withdrawals, escrow operations, and payment method integration. It specifies HTTP methods, URL patterns, request/response schemas, parameter constraints, idempotency requirements, double-entry accounting principles, and financial compliance features. Practical client flows are included for deposit, transfer, and audit trail generation. Security considerations such as transaction signing, fraud prevention, and regulatory reporting are addressed.

## Project Structure
The wallet subsystem is organized into:
- Routes (Flask blueprints): web-facing routes and API endpoints
- Services: business logic for deposits, withdrawals, transfers, limits, KYC, FX, and notifications
- Models: immutable transaction records and double-entry ledger entries
- API layer: JSON REST endpoints with validation, CSRF protection, rate limiting, and error mapping

```mermaid
graph TB
subgraph "Client"
C["Web / Mobile Client"]
end
subgraph "Flask App"
R["Wallet Routes<br/>app/wallet/routes.py"]
A["Wallet API<br/>app/wallet/api/wallet_api.py"]
M["Mobile API<br/>app/auth/mobile_api.py"]
end
subgraph "Domain Services"
S["WalletService<br/>app/wallet/services/wallet_service.py"]
end
subgraph "Persistence"
T["TransactionModel<br/>app/wallet/models/transaction.py"]
L["LedgerEntryModel / AccountModel<br/>app/wallet/models/ledger.py"]
end
C --> R
C --> A
C --> M
R --> S
A --> S
M --> S
S --> T
S --> L
```

**Diagram sources**
- [routes.py:1-100](file://app/wallet/routes.py#L1-L100)
- [wallet_api.py:1-120](file://app/wallet/api/wallet_api.py#L1-L120)
- [mobile_api.py:3026-3058](file://app/auth/mobile_api.py#L3026-L3058)
- [wallet_service.py:1-120](file://app/wallet/services/wallet_service.py#L1-L120)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [ledger.py:1-120](file://app/wallet/models/ledger.py#L1-L120)

**Section sources**
- [routes.py:1-120](file://app/wallet/routes.py#L1-L120)
- [wallet_api.py:1-120](file://app/wallet/api/wallet_api.py#L1-L120)
- [mobile_api.py:3026-3058](file://app/auth/mobile_api.py#L3026-L3058)

## Core Components
- WalletService: central domain service implementing atomic, double-entry financial operations (deposit, withdraw, transfer), limit checks, KYC gating, FX conversion, fraud scoring, and idempotent processing.
- TransactionModel: immutable transaction record with DB-enforced unique client_request_id for idempotency.
- LedgerEntryModel and AccountModel: double-entry ledger and account metadata; balances are derived from ledger entries at query time.
- Wallet API: JSON endpoints for create, balance, deposit, withdraw, recipient resolution, and marketplace invoice certificate retrieval.
- Web routes: browser-based flows for dashboard, deposit, send, withdraw, transactions, agent payout, and provider callbacks/webhooks.
- Mobile API: mobile-specific endpoints including wallet transactions listing.

Key responsibilities:
- Validation and CSRF protection on state-changing endpoints
- Rate limiting on sensitive endpoints
- Idempotency via client_request_id
- Double-entry accounting via ledger entries
- Compliance checks (KYC, daily/monthly/regulatory limits, fraud detection)
- Audit logging and post-commit notifications (fire-and-forget)

**Section sources**
- [wallet_service.py:1-120](file://app/wallet/services/wallet_service.py#L1-L120)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [ledger.py:1-120](file://app/wallet/models/ledger.py#L1-L120)
- [wallet_api.py:1-120](file://app/wallet/api/wallet_api.py#L1-L120)
- [routes.py:1-120](file://app/wallet/routes.py#L1-L120)

## Architecture Overview
The system enforces a strict separation between presentation (routes/API), domain logic (services), and persistence (models). All money movement goes through WalletService, which uses a single database transaction per operation to ensure consistency. Balances are never stored; they are computed from ledger entries.

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "Wallet API<br/>/api/wallet/*"
participant Svc as "WalletService"
participant TX as "TransactionModel"
participant LD as "LedgerEntryModel"
participant ACC as "AccountModel"
Client->>API : POST /api/wallet/deposit {amount,currency,...}
API->>API : Validate + CSRF + Idempotency Key
API->>Svc : deposit(account_id,user_id,amount,currency,client_request_id,...)
Svc->>ACC : Lock account (for_update)
Svc->>Svc : KYC + Fraud + Limits
Svc->>TX : get_or_create(client_request_id)
alt Duplicate
TX-->>Svc : existing completed tx
Svc-->>API : success (already_processed)
else New
Svc->>LD : post_entries(CREDIT)
Svc->>ACC : update_volume(daily)
Svc->>TX : mark COMPLETED
end
Svc-->>API : result {transaction_id,new_balance,...}
API-->>Client : JSON response
```

**Diagram sources**
- [wallet_api.py:556-697](file://app/wallet/api/wallet_api.py#L556-L697)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

## Detailed Component Analysis

### Account Management Endpoints
- Create wallet
  - Method: POST
  - Path: /api/wallet/create
  - Auth: login_required, CSRF token required
  - Request body: optional currency selection
  - Response: account_id, currency, created_at
  - Notes: Uses home-currency resolver; returns 409 if wallet already exists

- Get my wallet balance
  - Method: GET
  - Path: /api/wallet/me
  - Auth: login_required
  - Response: exists, balance, currency, is_frozen

- Resolve recipient
  - Method: POST
  - Path: /api/wallet/recipients/resolve
  - Auth: login_required
  - Request body: identifier
  - Response: found, trusted, recipient details (masked identifiers only)

- Marketplace invoice certificate
  - Method: GET
  - Path: /api/wallet/marketplace/invoices/{invoice_id}/certificate
  - Auth: login_required, not frozen
  - Response: tamper-evident certificate with parties, ledger trail, attempts, allocations, context, verification

- List marketplace invoices (admin/finance)
  - Method: GET
  - Path: /api/wallet/marketplace/invoices
  - Auth: admin roles enforced
  - Query params: service_code, status, payment_method, payer_id, date_from, date_to, limit, offset

**Section sources**
- [wallet_api.py:130-313](file://app/wallet/api/wallet_api.py#L130-L313)
- [wallet_api.py:322-403](file://app/wallet/api/wallet_api.py#L322-L403)
- [wallet_api.py:409-495](file://app/wallet/api/wallet_api.py#L409-L495)
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)

### Deposit Endpoints
- Web form deposit
  - Method: GET/POST
  - Path: /wallet/deposit
  - Auth: login_required, deposit access, fresh user
  - Form fields: amount, currency, source (mobile_money/flutterwave/agent), phone_number/operator (for mobile money), agent_id (for agent), source_of_funds (large amounts)
  - Behavior: validates KYC limits, resolves account, routes by source, creates pending intent for agent, initiates MoMo or Flutterwave checkout, redirects to provider or dashboard

- Provider webhooks/callbacks
  - Methods: POST
  - Paths: /wallet/webhook/mobile_money, /wallet/webhook/flutterwave, /wallet/deposit/flutterwave/callback
  - Behavior: verifies signatures (Flutterwave), resolves reference, calls gateway verify_and_credit, credits ledger via WalletService.deposit(system_initiated=True)

- JSON deposit
  - Method: POST
  - Path: /api/wallet/deposit
  - Auth: login_required, CSRF, not frozen, rate-limited
  - Headers: X-Idempotency-Key
  - Body: amount, currency, payment_method, payment_provider, external_reference, metadata
  - Response: transaction_id, amount, currency, new_balance, account_id
  - Errors: VALIDATION_ERROR, IDEMPOTENCY_KEY_REQUIRED, LIMIT_EXCEEDED (429), WALLET_NOT_FOUND (404), WALLET_FROZEN (403), DUPLICATE_REQUEST (409), INTERNAL_ERROR (500)

```mermaid
flowchart TD
Start(["Deposit Entry"]) --> Validate["Validate amount/currency/source"]
Validate --> KYC{"KYC allowed?"}
KYC --> |No| Reject["Reject with reason"]
KYC --> |Yes| Route{"Source"}
Route --> |Agent| Intent["Create deposit intent (pending)"]
Route --> |Mobile Money| MoMo["Initiate MoMo push"]
Route --> |Flutterwave| FW["Initiate FW checkout"]
Intent --> Done(["Redirect to dashboard"])
MoMo --> Done
FW --> Redirect["Redirect to auth_url or confirm"]
Redirect --> Done
```

**Diagram sources**
- [routes.py:740-931](file://app/wallet/routes.py#L740-L931)
- [wallet_api.py:556-697](file://app/wallet/api/wallet_api.py#L556-L697)

**Section sources**
- [routes.py:740-931](file://app/wallet/routes.py#L740-L931)
- [wallet_api.py:556-697](file://app/wallet/api/wallet_api.py#L556-L697)

### Withdrawal Endpoints
- Web form withdrawal
  - Method: GET/POST
  - Path: /wallet/withdraw
  - Auth: login_required, withdraw access, fresh user, not frozen
  - Form fields: amount, currency, method, agent_id
  - Behavior: KYC check, resolve account, call WalletService.withdraw(...)

- JSON withdrawal
  - Method: POST
  - Path: /api/wallet/withdraw
  - Auth: login_required, CSRF, not frozen, rate-limited
  - Headers: X-Idempotency-Key
  - Body: amount, currency, destination_type, destination_details, payment_method, payment_provider, metadata
  - Response: transaction_id, amount, currency, new_balance
  - Errors: INSUFFICIENT_BALANCE, LIMIT_EXCEEDED, WALLET_NOT_FOUND, WALLET_FROZEN, VALIDATION_ERROR, IDEMPOTENCY_KEY_REQUIRED, INTERNAL_ERROR

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "Withdraw API"
participant Svc as "WalletService"
participant ACC as "AccountModel"
participant LD as "LedgerEntryModel"
participant TX as "TransactionModel"
Client->>API : POST /api/wallet/withdraw {amount,currency,...}
API->>API : Validate + CSRF + Idempotency Key
API->>Svc : withdraw(account_id, amount, currency, client_request_id,...)
Svc->>ACC : Lock account (for_update)
Svc->>Svc : KYC + Fraud + Limits
Svc->>TX : get_or_create(client_request_id)
alt Duplicate
TX-->>Svc : existing completed tx
Svc-->>API : success (already_processed)
else New
Svc->>LD : post_entries(DEBIT)
Svc->>ACC : update_volume(daily)
Svc->>TX : mark COMPLETED
end
Svc-->>API : result {transaction_id,new_balance,...}
API-->>Client : JSON response
```

**Diagram sources**
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)
- [wallet_service.py:758-800](file://app/wallet/services/wallet_service.py#L758-L800)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

**Section sources**
- [routes.py:1118-1205](file://app/wallet/routes.py#L1118-L1205)
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)

### Transfer/Send Operations
- Web send
  - Method: GET/POST
  - Path: /wallet/send
  - Auth: login_required, send access, fresh user, not frozen
  - Form fields: receiver_id, amount, currency, agent_fee, pin
  - Behavior: KYC check, resolve sender/receiver accounts, call WalletService.transfer(...)

- Balance and history
  - GET /api/wallet/me returns current balance
  - Mobile transactions endpoint lists user’s transactions with pagination and type filter

```mermaid
sequenceDiagram
participant Client as "Client"
participant Web as "Send Page"
participant Svc as "WalletService"
participant TX as "TransactionModel"
participant LD as "LedgerEntryModel"
participant ACC as "AccountModel"
Client->>Web : POST /wallet/send {receiver_id,amount,currency,pin}
Web->>Svc : transfer(from_account_id,to_account_id,amount,currency,client_request_id,...)
Svc->>ACC : Lock both accounts (for_update)
Svc->>Svc : KYC + Fraud + Limits
Svc->>TX : get_or_create(client_request_id)
alt Duplicate
TX-->>Svc : existing completed tx
Svc-->>Web : success (already_processed)
else New
Svc->>LD : post_entries(DEBIT on from, CREDIT on to)
Svc->>ACC : update_volume(daily)
Svc->>TX : mark COMPLETED
end
Svc-->>Web : result {transaction_id,new_balances,...}
Web-->>Client : redirect to dashboard
```

**Diagram sources**
- [routes.py:993-1111](file://app/wallet/routes.py#L993-L1111)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)
- [ledger.py:58-131](file://app/wallet/models/ledger.py#L58-L131)

**Section sources**
- [routes.py:993-1111](file://app/wallet/routes.py#L993-L1111)
- [mobile_api.py:3026-3058](file://app/auth/mobile_api.py#L3026-L3058)

### Escrow and Marketplace Invoice Certificate
- Escrow accounts are modeled as AccountType.ESCROW and can be used for marketplace payments. The marketplace invoice certificate endpoint aggregates all relevant facts, parties, method details, ledger trail, attempts, allocations, context, and verification checksum.

```mermaid
classDiagram
class AccountModel {
+string id
+string owner_type
+string account_type
+string currency
+bool is_frozen
+string status
}
class LedgerEntryModel {
+string id
+string entry_type
+decimal amount
+string currency
}
class TransactionModel {
+string id
+string tx_type
+string status
+decimal amount
+string currency
}
AccountModel "1" --> "*" LedgerEntryModel : "has many"
TransactionModel "1" --> "*" LedgerEntryModel : "references"
```

**Diagram sources**
- [ledger.py:161-455](file://app/wallet/models/ledger.py#L161-L455)
- [transaction.py:36-195](file://app/wallet/models/transaction.py#L36-L195)

**Section sources**
- [wallet_api.py:130-313](file://app/wallet/api/wallet_api.py#L130-L313)
- [ledger.py:161-455](file://app/wallet/models/ledger.py#L161-L455)

### Agent Payout and Cash-Out
- Agent payout history and request pages
  - Paths: /wallet/agent/payout/history, /wallet/agent/payout/request (GET/POST)
  - Behavior: commission summary, payout requests, submission flow

- Agent cash-out and refund
  - Paths: /wallet/agent/cashout (GET/POST), /wallet/agent/refund (GET/POST)
  - Behavior: confirm cash-out using reference, process refunds using references

**Section sources**
- [routes.py:1267-1376](file://app/wallet/routes.py#L1267-L1376)
- [routes.py:1482-1599](file://app/wallet/routes.py#L1482-L1599)

## Dependency Analysis
- API layer depends on validators, decorators (CSRF, role, not-frozen), and WalletService.
- WalletService depends on repositories, models, and auxiliary services (FX, KYC, fraud, commission).
- Persistence relies on SQLAlchemy models with DB-level constraints and indexes for idempotency and performance.

```mermaid
graph LR
API["wallet_api.py"] --> SVC["wallet_service.py"]
ROUTES["routes.py"] --> SVC
SVC --> TX["transaction.py"]
SVC --> LED["ledger.py"]
API --> VAL["validators (DepositRequest, WithdrawRequest)"]
API --> DEC["decorators (CSRF, require_not_frozen)"]
```

**Diagram sources**
- [wallet_api.py:1-120](file://app/wallet/api/wallet_api.py#L1-L120)
- [routes.py:1-120](file://app/wallet/routes.py#L1-L120)
- [wallet_service.py:1-120](file://app/wallet/services/wallet_service.py#L1-L120)
- [transaction.py:1-195](file://app/wallet/models/transaction.py#L1-L195)
- [ledger.py:1-120](file://app/wallet/models/ledger.py#L1-L120)

**Section sources**
- [wallet_api.py:1-120](file://app/wallet/api/wallet_api.py#L1-L120)
- [routes.py:1-120](file://app/wallet/routes.py#L1-L120)
- [wallet_service.py:1-120](file://app/wallet/services/wallet_service.py#L1-L120)

## Performance Considerations
- Use Decimal throughout for monetary precision; quantize to two decimals where appropriate.
- Leverage DB-level unique constraint on client_request_id to avoid TOCTOU races.
- Apply rate limiting on deposit/withdraw endpoints to mitigate abuse.
- Prefer ledger-derived volume queries over cached counters to ensure accuracy.
- Keep notifications fire-and-forget outside the transaction boundary to avoid blocking commits.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common errors and handling:
- VALIDATION_ERROR: Invalid or missing fields; ensure JSON structure matches schema.
- IDEMPOTENCY_KEY_REQUIRED: Missing X-Idempotency-Key header; include a unique key per logical operation.
- LIMIT_EXCEEDED (429): Per-transaction, daily, monthly, or KYC cumulative limits exceeded; adjust amount or KYC tier.
- WALLET_NOT_FOUND (404): No account for user/currency; create wallet first.
- WALLET_FROZEN (403): Account frozen; unfreeze before proceeding.
- DUPLICATE_REQUEST (409): Replayed idempotent request; return existing transaction_id.
- INTERNAL_ERROR (500): Unexpected server error; check logs and retry safely with same idempotency key.

Operational tips:
- Always pass X-Idempotency-Key for state-changing requests.
- For provider callbacks, ensure signature verification and reference resolution.
- Use audit logs and transaction IDs to trace issues across layers.

**Section sources**
- [wallet_api.py:556-697](file://app/wallet/api/wallet_api.py#L556-L697)
- [wallet_api.py:698-800](file://app/wallet/api/wallet_api.py#L698-L800)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

## Conclusion
The wallet and payment API implements a secure, compliant, and auditable financial system grounded in double-entry accounting and database-enforced idempotency. Clients should always provide idempotency keys, respect KYC and operational limits, and handle error responses gracefully. Provider integrations must verify signatures and rely on the gateway to credit ledgers atomically. The architecture ensures that balances are always derived from immutable ledger entries, providing a robust foundation for deposits, withdrawals, transfers, escrow operations, and regulatory reporting.