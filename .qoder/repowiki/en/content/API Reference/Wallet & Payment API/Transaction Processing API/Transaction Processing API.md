# Transaction Processing API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [routes.py](file://app/wallet/routes.py)
- [idempotency.py](file://app/utils/idempotency.py)
- [transactions.py](file://app/utils/transactions.py)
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
This document provides comprehensive API documentation for transaction processing endpoints in the wallet module. It covers deposit operations, withdrawal requests, transfer transactions, and payment-related flows. The guide includes HTTP methods, URL patterns, request/response schemas, parameter validation rules, currency conversion behavior, fee handling, idempotency requirements using X-Idempotency-Key headers, transaction state management, audit trail generation, error handling strategies, retry mechanisms, and compliance reporting considerations. Practical client implementation examples are included to help you implement deposit flows, withdrawal processing, and transaction history retrieval.

## Project Structure
The transaction processing functionality is implemented under the wallet module with a clear separation between API routes, service logic, and shared utilities:

- API layer: Flask blueprints exposing REST endpoints under /api/wallet
- Service layer: WalletService encapsulating business logic, validations, limits, FX conversion, and ledger updates
- Utilities: Idempotency helpers and database transaction context managers
- Web routes: Browser-facing pages and redirects (not part of this API doc)

```mermaid
graph TB
Client["Client App"] --> API["Flask API Blueprint<br/>/api/wallet/*"]
API --> Service["WalletService"]
Service --> Repos["Repositories<br/>Account, Transaction, Ledger"]
Service --> FX["FXService"]
Service --> Limits["KYC & Limit Checks"]
Service --> Audit["AuditLogModel"]
Repos --> DB[("Database")]
```

**Diagram sources**
- [wallet_api.py:44-46](file://app/wallet/api/wallet_api.py#L44-L46)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)

**Section sources**
- [wallet_api.py:44-46](file://app/wallet/api/wallet_api.py#L44-L46)
- [wallet_service.py:49-64](file://app/wallet/services/wallet_service.py#L49-L64)

## Core Components
- Deposit endpoint: POST /api/wallet/deposit
- Withdrawal endpoint: POST /api/wallet/withdraw
- Transfer endpoint: POST /api/wallet/transfer
- Transaction history: GET /api/wallet/transactions
- Currency info and conversion: GET /api/wallet/currencies, POST /api/wallet/convert
- Balance and identity: GET /api/wallet/me

Key behaviors:
- All mutating endpoints require X-Idempotency-Key header
- Amounts are validated as positive decimals with two decimal places
- Currency validation uses supported currencies; cross-currency deposits and transfers apply FX rates
- KYC and operational limits are enforced before ledger updates
- Audits and ledger entries are created atomically within a single database transaction

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_api.py:993-1043](file://app/wallet/api/wallet_api.py#L993-L1043)
- [wallet_api.py:1235-1276](file://app/wallet/api/wallet_api.py#L1235-L1276)
- [wallet_api.py:1279-1370](file://app/wallet/api/wallet_api.py#L1279-L1370)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

## Architecture Overview
The API layer validates input, enforces CSRF where applicable, extracts idempotency keys, and delegates to WalletService. The service performs ownership checks, freeze checks, KYC and fraud checks, limit checks, FX conversion when needed, atomic ledger posting, volume updates, optional commission recording, audit logging, and status transitions. Notifications are best-effort and do not affect transaction outcomes.

```mermaid
sequenceDiagram
participant C as "Client"
participant A as "API Route"
participant S as "WalletService"
participant R as "Repositories"
participant L as "Ledger"
participant D as "Database"
C->>A : "POST /api/wallet/deposit {amount, currency, ...} + X-Idempotency-Key"
A->>A : "Validate JSON, extract idempotency key"
A->>S : "deposit(user_id, amount, currency, client_request_id, metadata)"
S->>S : "Quantize, validate currency, check limits"
S->>R : "Resolve account by UUID"
S->>S : "Freeze/KYC/fraud checks"
S->>S : "FX conversion if needed"
S->>D : "Begin atomic transaction"
S->>R : "Create or reuse transaction (idempotency)"
S->>L : "Post credit entry"
S->>R : "Update daily volume"
S->>D : "Commit"
S-->>A : "Result {transaction_id, amount, currency, new_balance}"
A-->>C : "200 OK {status, data}"
```

**Diagram sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

## Detailed Component Analysis

### Deposit Operations
- Method and path: POST /api/wallet/deposit
- Authentication: Required (login_required)
- CSRF: Required via X-CSRF-Token header
- Rate limiting: 10 per minute, 50 per hour per user
- Headers:
  - Authorization: Bearer token (as configured by your auth system)
  - X-Idempotency-Key: unique_client_generated_key (required)
  - X-CSRF-Token: required
- Request body fields:
  - amount: string decimal > 0, max 2 decimals
  - currency: ISO code, must be supported
  - payment_method: optional string (e.g., mobile_money, flutterwave)
  - payment_provider: optional string (e.g., flutterwave, paystack)
  - external_reference: optional string
  - metadata: optional object (e.g., agent_id, marketplace invoice fields)
- Response schema (success):
  - status: "success"
  - data:
    - transaction_id: string
    - amount: string
    - currency: string
    - new_balance: string
    - account_id: string
- Error responses:
  - INVALID_REQUEST (400)
  - VALIDATION_ERROR (400)
  - IDEMPOTENCY_KEY_REQUIRED (400)
  - UNSUPPORTED_CURRENCY (400)
  - LIMIT_EXCEEDED (429)
  - WALLET_NOT_FOUND (404)
  - WALLET_FROZEN (403)
  - DUPLICATE_REQUEST (409)
  - INTERNAL_ERROR (500)

Behavior highlights:
- Auto-FX: If deposit currency differs from account home currency, FX rate is applied and metadata records original amounts/rate
- KYC and regulatory cumulative limits enforced
- Fraud risk scoring integrated
- Atomic idempotency ensures duplicate requests return existing transaction result
- Audit log entry created with IP and user agent

Practical client example (conceptual):
- Generate a unique X-Idempotency-Key per request
- Send POST /api/wallet/deposit with amount, currency, and optional payment details
- On 409 DUPLICATE_REQUEST, use existing_transaction_id to reconcile
- On 429 LIMIT_EXCEEDED, back off and inform the user

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_service.py:517-752](file://app/wallet/services/wallet_service.py#L517-L752)

### Withdrawal Requests
- Method and path: POST /api/wallet/withdraw
- Authentication: Required
- CSRF: Required via X-CSRF-Token header
- Rate limiting: 5 per minute, 20 per hour per user
- Headers:
  - X-Idempotency-Key: required
  - X-CSRF-Token: required
- Request body fields:
  - amount: string decimal > 0, max 2 decimals
  - currency: ISO code, must be supported
  - destination_type: optional string (e.g., mobile_money, bank)
  - destination_details: optional object (e.g., phone, provider, bank details)
  - payment_method: optional string
  - payment_provider: optional string
  - metadata: optional object (e.g., agent_id)
- Response schema (success):
  - status: "success"
  - data:
    - transaction_id: string
    - amount: string
    - currency: string
    - new_balance: string
    - account_id: string
- Error responses:
  - INVALID_REQUEST (400)
  - VALIDATION_ERROR (400)
  - IDEMPOTENCY_KEY_REQUIRED (400)
  - INSUFFICIENT_BALANCE (402)
  - WALLET_NOT_FOUND (404)
  - WALLET_FROZEN (403)
  - DUPLICATE_REQUEST (409)
  - INTERNAL_ERROR (500)

Behavior highlights:
- Account resolved server-side by user ID and requested currency
- Balance derived from ledger; insufficient balance returns 402
- KYC, fraud, daily/monthly limits enforced
- Atomic idempotency prevents double debits
- Optional commission recording for agents
- Audit log entry created

Practical client example (conceptual):
- Validate amount and currency on client side
- Include destination details appropriate for chosen destination_type
- Retry only on network errors; avoid reusing X-Idempotency-Key after success

**Section sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-965](file://app/wallet/services/wallet_service.py#L758-L965)

### Transfer Transactions
- Method and path: POST /api/wallet/transfer
- Authentication: Required
- CSRF: Required via X-CSRF-Token header
- Rate limiting: 10 per minute, 50 per hour per user
- Headers:
  - X-Idempotency-Key: required
  - X-CSRF-Token: required
- Request body fields:
  - to_user_id: integer internal user ID
  - amount: string decimal > 0, max 2 decimals
  - currency: ISO code, must be supported
  - note: optional string
  - platform_fee: optional string decimal
  - fee_currency: optional string (defaults to transfer currency)
  - pin: optional string (4–6 digits)
  - metadata: optional object (e.g., marketplace invoice fields)
- Response schema (success):
  - status: "success"
  - data:
    - transaction_id: string
    - amount: string
    - currency: string
    - new_balance_from: string
    - new_balance_to: string
    - from_account_id: string
    - to_account_id: string
    - note: string (optional)
- Error responses:
  - INVALID_REQUEST (400)
  - VALIDATION_ERROR (400)
  - IDEMPOTENCY_KEY_REQUIRED (400)
  - INSUFFICIENT_BALANCE (402)
  - WALLET_NOT_FOUND (404)
  - INVALID_PIN (403)
  - DUPLICATE_REQUEST (409)
  - INTERNAL_ERROR (500)

Behavior highlights:
- Receiver account existence verified prior to transfer
- Cross-currency support: debit and credit may differ in currency based on account home currencies and FX rates
- Platform fee can be deducted from sender’s account in specified fee_currency
- PIN verification performed inside the transaction boundary for security
- Atomic idempotency with strict terms matching to prevent replay misuse
- Two ledger entries posted atomically (debit sender, credit receiver), plus optional platform fee entry
- Optional commission recording for agents
- Audit log entry created

Practical client example (conceptual):
- Resolve recipient identity via recipient resolution endpoint before transferring
- Provide platform_fee and fee_currency if applicable
- Include pin for user-authorized transfers
- Handle 409 DUPLICATE_REQUEST by reconciling with existing_transaction_id

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:971-1422](file://app/wallet/services/wallet_service.py#L971-L1422)

### Payment Processing and Related Endpoints
- Recipient resolution: POST /api/wallet/recipients/resolve
  - Purpose: Resolve human-supplied identifier to masked recipient info without debiting or authorizing
  - Response includes found/trusted flags and masked identifiers
- Marketplace invoice certificate: GET /api/wallet/marketplace/invoices/{invoice_id}/certificate
  - Purpose: Retrieve tamper-evident payment certificate with full ledger trail and parties
- Marketplace invoice list: GET /api/wallet/marketplace/invoices
  - Purpose: Admin/Finance listing with filters (service_code, status, payment_method, payer_id, date range, pagination)

These endpoints integrate with payment workflows but do not directly perform money movement. They provide visibility and reconciliation capabilities for marketplace payments.

**Section sources**
- [wallet_api.py:130-206](file://app/wallet/api/wallet_api.py#L130-L206)
- [wallet_api.py:213-313](file://app/wallet/api/wallet_api.py#L213-L313)
- [wallet_api.py:409-495](file://app/wallet/api/wallet_api.py#L409-L495)

### Transaction History Retrieval
- Method and path: GET /api/wallet/transactions
- Authentication: Required
- Query parameters:
  - limit: integer (max 100)
  - offset: integer
  - type: optional string filter by transaction type
- Response schema (success):
  - status: "success"
  - data:
    - transactions: array of objects with id, type, amount, currency, status, created_at, metadata
    - total: integer
    - limit: integer
    - offset: integer
    - has_more: boolean

Implementation notes:
- Pagination capped at 100 to prevent heavy queries
- Filters by transaction type supported
- Errors return INTERNAL_ERROR (500)

**Section sources**
- [wallet_api.py:993-1043](file://app/wallet/api/wallet_api.py#L993-L1043)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

### Currency Conversion and Rates
- List currencies and rates: GET /api/wallet/currencies
  - Returns supported currencies, home/local defaults, current rates, last_updated timestamp
- Convert amount (estimate only): POST /api/wallet/convert
  - Body: amount, from_currency, to_currency
  - Response: original_amount, original_currency, converted_amount, target_currency, rate, fee, net_amount

Behavior highlights:
- Validation ensures both currencies are supported
- Conversion applies fees when requested
- Does not create financial transactions; purely informational

**Section sources**
- [wallet_api.py:1235-1276](file://app/wallet/api/wallet_api.py#L1235-L1276)
- [wallet_api.py:1279-1370](file://app/wallet/api/wallet_api.py#L1279-L1370)

### Idempotency Requirements
- Header: X-Idempotency-Key (required for deposit, withdraw, transfer)
- Behavior:
  - Duplicate keys return existing transaction results (409 DUPLICATE_REQUEST with existing_transaction_id)
  - Keys are validated and extracted by API layer and passed to service layer
  - Service layer enforces atomic idempotency within transactions
  - Transfer endpoint enforces strict terms matching to prevent replay across different financial terms

Best practices:
- Clients must generate unique keys per intended operation
- Do not reuse keys after success; use new keys for retries
- On 409, reconcile using existing_transaction_id

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:654-675](file://app/wallet/services/wallet_service.py#L654-L675)
- [wallet_service.py:862-881](file://app/wallet/services/wallet_service.py#L862-L881)
- [wallet_service.py:1115-1188](file://app/wallet/services/wallet_service.py#L1115-L1188)

### Transaction State Management and Audit Trail
- States:
  - Transactions are created and marked COMPLETED within a single atomic transaction
  - Duplicate detection returns existing transaction IDs without altering state
- Audit trail:
  - Each deposit, withdraw, and transfer creates an AuditLogModel entry with before/after balances, IP, user agent, and metadata
  - Commission recording is attempted inside the transaction boundary where applicable

Operational guarantees:
- No compensation logic; all-or-nothing semantics
- Volume counters updated atomically
- Notifications are best-effort and do not affect transaction integrity

**Section sources**
- [wallet_service.py:717-732](file://app/wallet/services/wallet_service.py#L717-L732)
- [wallet_service.py:927-946](file://app/wallet/services/wallet_service.py#L927-L946)
- [wallet_service.py:1353-1379](file://app/wallet/services/wallet_service.py#L1353-L1379)

### Amount Validation, Currency Conversion, Fee Calculation, and Metadata
- Amount validation:
  - Positive decimals with up to two decimal places
  - Quantized to money precision in service layer
- Currency conversion:
  - Deposits: auto-FX if deposit currency differs from account home currency; metadata records original amounts and FX rate
  - Transfers: cross-currency handled by computing debit and credit amounts based on account home currencies and FX rates
- Fee calculation:
  - Platform fee optional on transfers; deducted from sender’s account in fee_currency
  - Commission recording optional for agents on deposit, withdraw, and transfer
- Metadata:
  - Used to record agent_id, marketplace invoice fields, settlement timing, escrow details, and client-provided context

**Section sources**
- [wallet_service.py:621-640](file://app/wallet/services/wallet_service.py#L621-L640)
- [wallet_service.py:1221-1246](file://app/wallet/services/wallet_service.py#L1221-L1246)
- [wallet_service.py:1313-1326](file://app/wallet/services/wallet_service.py#L1313-L1326)
- [wallet_service.py:695-715](file://app/wallet/services/wallet_service.py#L695-L715)
- [wallet_service.py:902-925](file://app/wallet/services/wallet_service.py#L902-L925)
- [wallet_service.py:1328-1348](file://app/wallet/services/wallet_service.py#L1328-L1348)

### Compliance Reporting Requirements
- KYC-based transaction limits enforced before any ledger changes
- Regulatory cumulative limits (daily/monthly) checked when account_id is supplied
- Fraud risk scoring integrated; blocked transactions raise compliance errors
- Audit logs capture essential context for compliance review

Recommendations:
- Ensure KYC levels are set appropriately for users
- Monitor fraud scores and block thresholds
- Use audit logs and marketplace certificates for reconciliation and reporting

**Section sources**
- [wallet_service.py:216-276](file://app/wallet/services/wallet_service.py#L216-L276)
- [wallet_service.py:277-307](file://app/wallet/services/wallet_service.py#L277-L307)
- [wallet_api.py:130-206](file://app/wallet/api/wallet_api.py#L130-L206)

## Dependency Analysis
The API blueprint depends on validators, services, repositories, and models. Key dependencies include:

- Validators: DepositRequest, WithdrawRequest, TransferRequest, extract_idempotency_key
- Services: WalletService, CurrencyService, CommissionService, PayoutService
- Repositories: WalletRepository, AccountRepository, TransactionRepository, LedgerRepository
- Models: AccountModel, LedgerEntryModel, TransactionModel, AuditLogModel
- Utilities: db_retry (retry_on_deadlock), id_validator (assert_internal_id)

```mermaid
graph LR
API["wallet_api.py"] --> V["validators.py"]
API --> WS["wallet_service.py"]
WS --> AR["account_repository.py"]
WS --> TR["transaction_repository.py"]
WS --> LR["ledger_repository.py"]
WS --> CS["currency_service.py"]
WS --> CM["commission_service.py"]
WS --> FX["fx_service.py"]
WS --> AL["audit_log_model.py"]
```

**Diagram sources**
- [wallet_api.py:20-42](file://app/wallet/api/wallet_api.py#L20-L42)
- [wallet_service.py:20-43](file://app/wallet/services/wallet_service.py#L20-L43)

**Section sources**
- [wallet_api.py:20-42](file://app/wallet/api/wallet_api.py#L20-L42)
- [wallet_service.py:20-43](file://app/wallet/services/wallet_service.py#L20-L43)

## Performance Considerations
- Rate limiting protects endpoints from abuse
- Deadlock retry decorator improves resilience under concurrency
- Atomic transactions reduce contention and ensure consistency
- Ledger-derived balances avoid stale counters
- Pagination caps prevent heavy queries on history endpoints

Recommendations:
- Implement exponential backoff on client retries for 429 and 500 responses
- Cache currency rates on the client side for estimates, but always fetch live rates for actual conversions
- Avoid large limit values; use pagination

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing X-Idempotency-Key: Add the header and regenerate unique keys per request
- Insufficient balance: Verify available balance via GET /api/wallet/me and adjust amount
- Unsupported currency: Check supported currencies via GET /api/wallet/currencies
- Duplicate request: Reconcile using existing_transaction_id from 409 response
- Wallet frozen: Review account status and unfreeze process
- Invalid PIN: Ensure transaction PIN is set and correct for transfers

Retry mechanisms:
- Network errors: Retry with backoff; do not reuse X-Idempotency-Key after success
- 429 LIMIT_EXCEEDED: Back off and inform the user; consider reducing amount or waiting until next window
- 500 INTERNAL_ERROR: Retry once with backoff; escalate if persistent

Compliance checks:
- KYC limits exceeded: Prompt user to complete KYC or reduce amount
- Fraud block: Investigate patterns and contact support

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)

## Conclusion
The transaction processing API provides secure, auditable, and idempotent operations for deposits, withdrawals, and transfers. It enforces robust validation, KYC and fraud checks, FX conversion, and atomic ledger updates. Clients should implement proper idempotency, handle error codes gracefully, and leverage history and currency endpoints for reconciliation and user experience.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Practical Client Implementation Examples

- Deposit flow:
  - Generate X-Idempotency-Key
  - POST /api/wallet/deposit with amount, currency, and optional payment details
  - Handle 409 DUPLICATE_REQUEST by using existing_transaction_id
  - Confirm new_balance in response

- Withdrawal processing:
  - Validate amount and currency
  - POST /api/wallet/withdraw with destination details
  - Handle 402 INSUFFICIENT_BALANCE and 409 DUPLICATE_REQUEST
  - Confirm new_balance in response

- Transaction history retrieval:
  - GET /api/wallet/transactions?limit=50&offset=0&type=deposit
  - Paginate using has_more and update offset accordingly

[No sources needed since this section provides conceptual guidance]