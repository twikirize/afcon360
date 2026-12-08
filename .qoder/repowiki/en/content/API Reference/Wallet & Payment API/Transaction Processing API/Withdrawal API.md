# Withdrawal API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [validators.py](file://app/wallet/validators.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [kyc_limit_service.py](file://app/wallet/services/kyc_limit_service.py)
- [test_withdraw_api.py](file://tests/wallet/test_withdraw_api.py)
- [BACKLOG.md](file://BACKLOG.md)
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
This document provides comprehensive API documentation for the withdrawal endpoint POST /api/wallet/withdraw. It covers request and response schemas, destination types (mobile_money, bank_transfer, wallet), destination details structure, account resolution, idempotency requirements, rate limiting, security validations, balance checks, insufficient funds handling, and the end-to-end withdrawal processing workflow. Practical client examples are included for mobile money withdrawals, bank transfers, and internal wallet transfers with robust error handling.

## Project Structure
The withdrawal feature is implemented across the wallet module:
- API layer exposes the HTTP endpoint and handles validation, CSRF, authentication, idempotency headers, and error mapping.
- Service layer enforces business rules, performs atomic ledger operations, applies KYC and fraud checks, and records audit logs.
- Validators define the request schema for withdrawals.
- Exceptions define domain errors surfaced to clients.
- KYC limit service computes regulatory and operational limits applied during withdrawal.

```mermaid
graph TB
Client["Client"] --> API["POST /api/wallet/withdraw<br/>wallet_api.py"]
API --> Validator["WithdrawRequest.validate()<br/>validators.py"]
API --> Idem["Extract X-Idempotency-Key"]
API --> Resolve["Resolve Account by user_id + currency"]
API --> Service["WalletService.withdraw()<br/>wallet_service.py"]
Service --> Limits["KYC & daily/monthly limits<br/>kyc_limit_service.py"]
Service --> Ledger["Ledger debit + audit"]
Service --> Errors["Exceptions -> HTTP codes"]
```

**Diagram sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)
- [kyc_limit_service.py:410-527](file://app/wallet/services/kyc_limit_service.py#L410-L527)

**Section sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)
- [kyc_limit_service.py:410-527](file://app/wallet/services/kyc_limit_service.py#L410-L527)

## Core Components
- Endpoint: POST /api/wallet/withdraw
  - Authentication: login_required
  - CSRF protection: validate_csrf_token
  - Account state guard: require_not_frozen
  - Rate limiting: 5 per minute, 20 per hour (per user)
  - Idempotency: X-Idempotency-Key header required
  - Request body validated via WithdrawRequest
  - Server-side account resolution by authenticated user ID and requested currency
  - Delegates to WalletService.withdraw() for atomic processing

- Request schema (validated fields):
  - amount: string numeric; must be greater than zero
  - currency: string; uppercase; required
  - metadata: object; optional
  - destination_type: string; optional at API level; passed through to service
  - destination_details: object; optional at API level; passed through to service
  - payment_method: string; optional at API level; passed through to service
  - payment_provider: string; optional at API level; passed through to service

- Response schema:
  - status: "success" or "error"
  - data: object on success containing transaction_id, amount, currency, new_balance
  - code/message: present on error responses

**Section sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)

## Architecture Overview
The withdrawal flow ensures strong consistency and security:
- Input validation and CSRF check
- Idempotency key extraction
- Server-side account resolution (never trust client-supplied account IDs)
- Atomic service execution within a single database transaction
- Ownership verification, freeze check, KYC and fraud checks, balance check, daily/monthly limits
- Idempotent transaction creation and ledger debit
- Audit logging and completion marking
- Error mapping to HTTP status codes

```mermaid
sequenceDiagram
participant C as "Client"
participant A as "API Layer<br/>wallet_api.py"
participant V as "Validator<br/>validators.py"
participant S as "Service<br/>wallet_service.py"
participant L as "Limits/KYC<br/>kyc_limit_service.py"
participant DB as "Database"
C->>A : POST /api/wallet/withdraw<br/>Headers : X-Idempotency-Key, CSRF
A->>V : Validate(amount, currency, metadata)
V-->>A : Validated payload or error
A->>A : Extract X-Idempotency-Key
A->>DB : Resolve account by user_id + currency
DB-->>A : Account UUID
A->>S : withdraw(account_id, amount, currency, idempotency_key, ...)
S->>L : Check KYC/daily/monthly limits
L-->>S : OK or LimitExceededError
S->>DB : Lock account, verify ownership, freeze, balance
S->>DB : Create idempotent tx, ledger DEBIT, update volumes
S->>DB : Audit log, mark COMPLETED
S-->>A : Result {transaction_id, amount, currency, new_balance}
A-->>C : 200 Success or mapped error
```

**Diagram sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [kyc_limit_service.py:410-527](file://app/wallet/services/kyc_limit_service.py#L410-L527)

## Detailed Component Analysis

### Withdrawal Endpoint Contract
- Method: POST
- Path: /api/wallet/withdraw
- Headers:
  - Authorization: Bearer token (login_required)
  - X-CSRF-Token: required (validate_csrf_token)
  - X-Idempotency-Key: required unique client-generated key
- Body:
  - amount: string numeric > 0
  - currency: string uppercase
  - destination_type: string (e.g., "mobile_money", "bank_transfer", "wallet")
  - destination_details: object (see below)
  - metadata: object (optional)
  - payment_method: string (optional)
  - payment_provider: string (optional)

Destination types and details:
- mobile_money
  - phone: string (required for MoMo)
  - provider: string (e.g., "mtn")
- bank_transfer
  - account_number: string
  - bank_code: string
  - beneficiary_name: string
- wallet
  - user_id: integer (internal recipient)
  - currency: string (must match sender currency)

Success response:
- status: "success"
- data:
  - transaction_id: string
  - amount: string
  - currency: string
  - new_balance: string

Error responses:
- 400 VALIDATION_ERROR: invalid amount/currency
- 400 INVALID_REQUEST: missing JSON body
- 400 IDEMPOTENCY_KEY_REQUIRED: missing X-Idempotency-Key
- 403 WALLET_FROZEN: account frozen
- 404 WALLET_NOT_FOUND: no account for user+currency
- 402 INSUFFICIENT_BALANCE: insufficient funds
- 409 DUPLICATE_REQUEST: duplicate idempotency key
- 500 INTERNAL_ERROR: unexpected failure

Rate limiting:
- 5 requests per minute per user
- 20 requests per hour per user

Security validations:
- Authentication required
- CSRF token required
- Account resolved server-side from authenticated user and currency
- Ownership check enforced inside service
- Freeze check enforced before processing

Balance checking and insufficient funds:
- Balance derived from ledger within the same transaction
- InsufficientBalanceError raised when current_balance < amount
- Returns 402 with required, available, currency

Idempotency:
- DuplicateTransactionError returned when same idempotency key already processed
- Returns 409 with existing transaction reference

Processing workflow:
- Single atomic transaction encompassing lock, checks, ledger debit, volume updates, audit, and completion
- Commission recording attempted if agent_id present in destination_details or metadata
- Final balance computed after commit

**Section sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

### Account Resolution Process
- The API resolves the account using the authenticated user’s internal ID and the requested currency.
- If no account exists, it raises WalletNotFoundError, which maps to 404.
- The service then locks the account by UUID and verifies ownership.

```mermaid
flowchart TD
Start(["Start"]) --> Validate["Validate request"]
Validate --> Idem["Extract idempotency key"]
Idem --> Resolve["Resolve account by user_id + currency"]
Resolve --> Found{"Account found?"}
Found --> |No| NotFound["Raise WalletNotFoundError -> 404"]
Found --> |Yes| ServiceCall["Call WalletService.withdraw(account_id)"]
ServiceCall --> End(["Return result or mapped error"])
```

**Diagram sources**
- [wallet_api.py:759-776](file://app/wallet/api/wallet_api.py#L759-L776)
- [wallet_service.py:820-834](file://app/wallet/services/wallet_service.py#L820-L834)

**Section sources**
- [wallet_api.py:759-776](file://app/wallet/api/wallet_api.py#L759-L776)
- [wallet_service.py:820-834](file://app/wallet/services/wallet_service.py#L820-L834)

### Idempotency Requirements
- Clients must include X-Idempotency-Key header for every withdrawal attempt.
- Missing key returns 400 IDEMPOTENCY_KEY_REQUIRED.
- Duplicate keys return 409 DUPLICATE_REQUEST with the existing transaction ID.
- The service creates an idempotent transaction record and short-circuits on duplicates.

**Section sources**
- [wallet_api.py:751-757](file://app/wallet/api/wallet_api.py#L751-L757)
- [wallet_service.py:862-881](file://app/wallet/services/wallet_service.py#L862-L881)
- [exceptions.py:37-44](file://app/wallet/exceptions.py#L37-L44)

### Rate Limiting
- Enforced at the endpoint decorator level:
  - 5 per minute per user
  - 20 per hour per user

**Section sources**
- [wallet_api.py:702-703](file://app/wallet/api/wallet_api.py#L702-L703)

### Security Validations
- Authentication via login_required
- CSRF via validate_csrf_token
- Account not frozen via require_not_frozen
- Ownership enforced inside service
- Fraud risk and KYC checks performed in service

**Section sources**
- [wallet_api.py:699-703](file://app/wallet/api/wallet_api.py#L699-L703)
- [wallet_service.py:826-847](file://app/wallet/services/wallet_service.py#L826-L847)

### Balance Checking and Insufficient Funds Handling
- Balance is read from ledger within the transaction to avoid TOCTOU.
- If current_balance < amount, InsufficientBalanceError is raised.
- API returns 402 with required, available, currency.

**Section sources**
- [wallet_service.py:849-854](file://app/wallet/services/wallet_service.py#L849-L854)
- [wallet_api.py:794-802](file://app/wallet/api/wallet_api.py#L794-L802)
- [exceptions.py:25-34](file://app/wallet/exceptions.py#L25-L34)

### Withdrawal Processing Workflow
- Validates amount and currency
- Checks transaction limits and validates currency
- Rolls back any dangling read-only transactions
- Opens a single atomic transaction:
  - Locks account by UUID
  - Verifies ownership
  - Checks freeze status
  - Applies KYC limits
  - Performs fraud risk check
  - Checks balance
  - Checks daily and monthly limits
  - Creates idempotent transaction record
  - Posts ledger DEBIT entry
  - Updates daily volume
  - Records commission if applicable
  - Writes audit log
  - Marks transaction completed
- Returns final balance

```mermaid
flowchart TD
Enter(["Enter withdraw()"]) --> Validate["Validate amount/currency"]
Validate --> TxnLimit["_check_transaction_limit()"]
TxnLimit --> BeginTx["Begin atomic transaction"]
BeginTx --> Lock["Lock account by UUID"]
Lock --> Own["Ownership check"]
Own --> Freeze["Freeze check"]
Freeze --> KYC["KYC limit check"]
KYC --> Fraud["Fraud risk check"]
Fraud --> Bal["Balance check"]
Bal --> Daily["Daily limit check"]
Daily --> Monthly["Monthly limit check"]
Monthly --> Idem["Idempotent tx create/get"]
Idem --> IsDup{"Already completed?"}
IsDup --> |Yes| ReturnDup["Return existing tx result"]
IsDup --> |No| Debit["Post ledger DEBIT"]
Debit --> Volume["Update daily volume"]
Volume --> Comm["Record commission (optional)"]
Comm --> Audit["Write audit log"]
Audit --> Complete["Mark COMPLETED"]
Complete --> Exit(["Exit with result"])
```

**Diagram sources**
- [wallet_service.py:805-949](file://app/wallet/services/wallet_service.py#L805-L949)

**Section sources**
- [wallet_service.py:805-949](file://app/wallet/services/wallet_service.py#L805-L949)

### Practical Client Implementation Examples

- Mobile money withdrawal
  - Include X-Idempotency-Key header
  - Set destination_type to "mobile_money"
  - Provide destination_details.phone and destination_details.provider
  - Handle 402 for insufficient balance and 409 for duplicate request

- Bank transfer withdrawal
  - Set destination_type to "bank_transfer"
  - Provide destination_details.account_number, bank_code, beneficiary_name
  - Handle 404 if wallet not found and 403 if wallet frozen

- Internal wallet transfer
  - Set destination_type to "wallet"
  - Provide destination_details.user_id and matching currency
  - Ensure sufficient balance and correct currency

Common error handling:
- 400 VALIDATION_ERROR: validate amount and currency
- 400 IDEMPOTENCY_KEY_REQUIRED: add X-Idempotency-Key
- 403 WALLET_FROZEN: prompt user to unfreeze
- 404 WALLET_NOT_FOUND: ensure account exists for user+currency
- 402 INSUFFICIENT_BALANCE: show required vs available amounts
- 409 DUPLICATE_REQUEST: reuse existing transaction_id
- 500 INTERNAL_ERROR: retry with backoff and report failures

**Section sources**
- [wallet_api.py:705-732](file://app/wallet/api/wallet_api.py#L705-L732)
- [wallet_api.py:794-831](file://app/wallet/api/wallet_api.py#L794-L831)

## Dependency Analysis
- API depends on validators for request schema enforcement
- API depends on service for business logic and atomicity
- Service depends on KYC limit service for regulatory and operational limits
- Service depends on repositories for account, ledger, and transaction persistence
- Exceptions map to HTTP status codes in the API layer

```mermaid
graph LR
API["wallet_api.py"] --> VAL["validators.py"]
API --> SVC["wallet_service.py"]
SVC --> KYC["kyc_limit_service.py"]
SVC --> EXC["exceptions.py"]
```

**Diagram sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)
- [kyc_limit_service.py:410-527](file://app/wallet/services/kyc_limit_service.py#L410-L527)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

**Section sources**
- [wallet_api.py:698-831](file://app/wallet/api/wallet_api.py#L698-L831)
- [wallet_service.py:758-949](file://app/wallet/services/wallet_service.py#L758-L949)
- [validators.py:107-125](file://app/wallet/validators.py#L107-L125)
- [kyc_limit_service.py:410-527](file://app/wallet/services/kyc_limit_service.py#L410-L527)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

## Performance Considerations
- Use idempotency keys to prevent duplicate processing and reduce retries.
- Respect rate limits to avoid throttling; implement exponential backoff on 429.
- Keep payloads minimal; only include necessary destination details.
- Batch operations where possible outside the withdrawal path.
- Monitor KYC and fraud checks latency; consider caching non-sensitive lookups.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Missing CSRF token: ensure X-CSRF-Token is included; test coverage asserts 403 when absent.
- Missing idempotency key: ensure X-Idempotency-Key is present; otherwise 400 IDEMPOTENCY_KEY_REQUIRED.
- No wallet for user+currency: ensure account exists; otherwise 404 WALLET_NOT_FOUND.
- Wrong currency: resolve account using the correct currency; otherwise 404 WALLET_NOT_FOUND.
- Insufficient balance: check required vs available in 402 response.
- Duplicate request: reuse existing transaction_id from 409 response.
- Frozen wallet: handle 403 WALLET_FROZEN and guide user to unfreeze.
- Internal errors: inspect server logs; generic 500 INTERNAL_ERROR indicates unexpected exceptions.

**Section sources**
- [test_withdraw_api.py:175-200](file://tests/wallet/test_withdraw_api.py#L175-L200)
- [wallet_api.py:794-831](file://app/wallet/api/wallet_api.py#L794-L831)
- [BACKLOG.md:1814-1823](file://BACKLOG.md#L1814-L1823)

## Conclusion
The POST /api/wallet/withdraw endpoint provides a secure, idempotent, and rate-limited withdrawal mechanism with robust validation, account resolution, and atomic processing. Clients should always supply a unique X-Idempotency-Key, respect rate limits, and handle all documented error codes. The service enforces ownership, freeze status, KYC and fraud checks, balance verification, and limit compliance within a single transaction, ensuring consistency and auditability.