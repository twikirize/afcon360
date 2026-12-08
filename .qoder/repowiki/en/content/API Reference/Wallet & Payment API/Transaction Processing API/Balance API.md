# Balance API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [wallet_repository.py](file://app/wallet/repositories/wallet_repository.py)
- [ledger_repository.py](file://app/wallet/repositories/ledger_repository.py)
- [routes.py](file://app/wallet/routes.py)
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
This document provides comprehensive API documentation for the wallet balance endpoints, with a focus on GET /api/wallet/me. It explains how the current user’s wallet balance is retrieved, including currency information and frozen status. It also documents multi-currency support, balance calculation methods derived from the double-entry ledger, and practical client integration patterns for displaying wallet information in UI components.

## Project Structure
The balance endpoint lives under the wallet module’s REST API blueprint and delegates to service and repository layers that compute balances from ledger entries.

```mermaid
graph TB
Client["Client App"] --> API["Flask Blueprint<br/>/api/wallet"]
API --> Route["GET /api/wallet/me"]
Route --> Service["WalletService.get_balance()"]
Service --> Repo["WalletRepository.get_balance()"]
Repo --> Ledger["LedgerRepository.get_balance()"]
Ledger --> DB[("PostgreSQL<br/>ledger_entries")]
```

**Diagram sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [wallet_api.py:1-45](file://app/wallet/api/wallet_api.py#L1-L45)
- [wallet_service.py:420-453](file://app/wallet/services/wallet_service.py#L420-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:1-200](file://app/wallet/repositories/ledger_repository.py#L1-L200)

## Core Components
- Wallet API route: GET /api/wallet/me returns the authenticated user’s wallet data, including existence flag, balance, currency, and frozen status. Internal identifiers are stripped before response serialization.
- WalletService.get_balance(): Validates ownership, resolves internal IDs, and delegates to the wallet repository.
- WalletRepository.get_balance(): Resolves the account by user ID, then computes balance via the ledger repository. Returns a structured payload including exists, balance, currency, and frozen flags.
- LedgerRepository.get_balance(): Computes balance as SUM(CREDIT) - SUM(DEBIT) for the given account and currency.

Key behaviors:
- Multi-currency: Balances are computed per currency; the account’s currency is used when available.
- Frozen status: The account’s is_frozen flag and optional frozen_reason are included.
- Ownership checks: The service enforces that only the owning user (or admin) can read the balance.

**Section sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

## Architecture Overview
The balance flow is a thin API layer delegating to domain services and repositories. All monetary values are Decimal-based and derived from immutable ledger entries.

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Flask Route<br/>/api/wallet/me"
participant S as "WalletService"
participant W as "WalletRepository"
participant L as "LedgerRepository"
participant D as "Database"
C->>R : "GET /api/wallet/me"
R->>S : "get_balance(internal_user_id)"
S->>W : "get_balance(user_id)"
W->>D : "SELECT account by user_id"
W->>L : "get_balance(account_id, currency)"
L->>D : "SUM(CREDIT) - SUM(DEBIT) WHERE account_id AND currency"
D-->>L : "Decimal balance"
L-->>W : "Decimal balance"
W-->>S : "Payload {exists, balance, currency, is_frozen, ...}"
S-->>R : "Payload"
R-->>C : "JSON {status, data}"
```

**Diagram sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

## Detailed Component Analysis

### Endpoint: GET /api/wallet/me
- Purpose: Retrieve the current authenticated user’s wallet balance with currency and frozen status.
- Authentication: Requires login.
- Response schema:
  - status: "success" or "error"
  - data:
    - exists: boolean indicating whether an account exists for the user
    - balance: string representation of the computed balance
    - currency: account currency code
    - is_frozen: boolean indicating if the account is frozen
    - frozen_reason: optional reason when frozen
    - updated_at: optional ISO timestamp of last update
- Error handling: On exceptions, returns status "error" with code "INTERNAL_ERROR".

```mermaid
flowchart TD
Start(["Request GET /api/wallet/me"]) --> Auth["Ensure authenticated"]
Auth --> Resolve["Resolve internal user id"]
Resolve --> ServiceCall["WalletService.get_balance(user_id)"]
ServiceCall --> RepoCall["WalletRepository.get_balance(user_id)"]
RepoCall --> AccountCheck{"Account exists?"}
AccountCheck --> |No| NoAccount["Return {exists:false, balance:'0', currency, is_frozen:false}"]
AccountCheck --> |Yes| LedgerCalc["LedgerRepository.get_balance(account_id, currency)"]
LedgerCalc --> BuildPayload["Build payload with frozen flags"]
BuildPayload --> Serialize["Strip internal ids"]
Serialize --> End(["JSON response"])
NoAccount --> Serialize
```

**Diagram sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)

### Balance Calculation Methods
- Derivation rule: Balance = SUM(CREDIT) - SUM(DEBIT) for the specific account and currency.
- Currency scoping: Queries filter by both account_id and currency, ensuring accurate per-currency balances.
- Optional time-bounded queries: An as_of parameter allows historical balance computation.
- Multi-currency aggregation: A separate method returns all currency balances for an account grouped by currency.

```mermaid
flowchart TD
A["Input: account_id, currency"] --> B["Sum credits where entry_type=CREDIT"]
A --> C["Sum debits where entry_type=DEBIT"]
B --> D["Balance = credit_sum - debit_sum"]
C --> D
D --> E["Return Decimal balance"]
```

**Diagram sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)
- [ledger_repository.py:91-113](file://app/wallet/repositories/ledger_repository.py#L91-L113)

### Multi-Currency Support
- Per-currency balances: Each query filters by currency, so users can hold multiple currencies independently.
- Account currency: When an account exists, its currency is returned alongside the balance.
- Resolution path: The repository uses the account’s currency when computing the balance; if no account exists, it returns a default structure with the requested currency.

Practical implications:
- Clients should always display the currency field from the response.
- For operations requiring a specific currency (e.g., withdrawals), ensure the request currency matches the account currency resolved server-side.

**Section sources**
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

### Frozen Status and Account State
- Frozen flag: The response includes is_frozen to indicate whether the account is restricted.
- Frozen reason: When frozen, frozen_reason may be provided.
- Ownership and access: Only the owning user (or admin) can retrieve the balance; attempts by others raise permission errors.

UI guidance:
- If is_frozen is true, disable send/withdraw actions and show the frozen_reason to the user.
- If exists is false, prompt the user to create a wallet.

**Section sources**
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)

### Practical Client Implementation Examples
Below are conceptual examples showing how clients can integrate the balance endpoint. Replace placeholders with your environment details.

- Basic balance query
  - Method: GET
  - Path: /api/wallet/me
  - Headers: Authorization (Bearer token), Accept: application/json
  - Success response: JSON with status "success" and data containing exists, balance, currency, is_frozen
  - Error response: JSON with status "error", code "INTERNAL_ERROR", and message

- Real-time updates
  - Polling: Periodically call GET /api/wallet/me (e.g., every 10–30 seconds) and update the UI state.
  - Event-driven: If your app uses websockets or server-sent events, refresh the balance on relevant wallet events (deposit, withdrawal, transfer).

- UI component integration
  - Display fields: balance, currency, is_frozen, frozen_reason
  - Conditional rendering:
    - If exists is false, show “Create Wallet” action
    - If is_frozen is true, show warning banner and disable outgoing actions
  - Formatting: Render balance using the currency field; round to the currency’s minor unit where appropriate

Note: These are implementation patterns; do not hardcode internal identifiers. Always rely on the response schema.

[No sources needed since this section provides general guidance]

## Dependency Analysis
The balance endpoint depends on layered modules:
- Flask blueprint registers routes under /api/wallet
- WalletService orchestrates ownership checks and calls repositories
- WalletRepository resolves accounts and delegates balance computation
- LedgerRepository performs SQL aggregation over ledger entries

```mermaid
graph LR
BP["Blueprint '/api/wallet'"] --> ME["Route 'me'"]
ME --> WS["WalletService"]
WS --> WR["WalletRepository"]
WR --> LR["LedgerRepository"]
LR --> DB[("ledger_entries")]
```

**Diagram sources**
- [wallet_api.py:1-45](file://app/wallet/api/wallet_api.py#L1-L45)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

**Section sources**
- [wallet_api.py:1-45](file://app/wallet/api/wallet_api.py#L1-L45)
- [wallet_service.py:424-453](file://app/wallet/services/wallet_service.py#L424-L453)
- [wallet_repository.py:61-97](file://app/wallet/repositories/wallet_repository.py#L61-L97)
- [ledger_repository.py:39-89](file://app/wallet/repositories/ledger_repository.py#L39-L89)

## Performance Considerations
- Balance derivation: Balances are computed from ledger entries; ensure indexes exist on ledger_entries(account_id, currency) for efficient aggregation.
- Caching: Consider short-lived caching for read-heavy scenarios, invalidating on write operations (deposits, withdrawals, transfers).
- Pagination and limits: While GET /api/wallet/me returns a single balance, related transaction endpoints should use pagination to avoid large payloads.
- Concurrency: Double-entry ledger writes are atomic; reads are consistent snapshots based on committed transactions.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- 401 Unauthorized: Ensure the client sends valid authentication credentials.
- 500 Internal Server Error: Check server logs for ownership violations or database errors.
- Insufficient balance on downstream operations: Verify the balance returned by GET /api/wallet/me and confirm the requested currency matches the account currency.
- Frozen account: If is_frozen is true, resolve the frozen_reason and guide the user through unfreeze procedures.

Additional notes:
- Mobile endpoints expose wallet transactions and account metadata; ensure your client handles these consistently with the REST API responses.

**Section sources**
- [wallet_api.py:514-549](file://app/wallet/api/wallet_api.py#L514-L549)
- [mobile_api.py:3026-3058](file://app/auth/mobile_api.py#L3026-L3058)

## Conclusion
GET /api/wallet/me provides a secure, auditable way to retrieve the current user’s wallet balance with currency and frozen status. Balances are derived from the double-entry ledger, ensuring accuracy and consistency across multi-currency accounts. Clients should render the response fields responsibly, handle frozen states, and implement real-time updates via polling or event-driven mechanisms.

[No sources needed since this section summarizes without analyzing specific files]