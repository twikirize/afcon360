# Transfer API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [validators.py](file://app/wallet/validators.py)
- [exceptions.py](file://app/wallet/exceptions.py)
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
This document provides comprehensive API documentation for the transfer endpoint POST /api/wallet/transfer. It covers request/response schemas, recipient resolution, amount validation, inter-wallet transfers, idempotency requirements, rate limiting, and security validations. Practical client implementation examples are included for peer-to-peer, business-to-business, and automated payment flows with robust error handling.

## Project Structure
The transfer feature is implemented under the wallet module:
- API layer: app/wallet/api/wallet_api.py defines the HTTP route and request/response handling.
- Service layer: app/wallet/services/wallet_service.py implements the atomic transfer workflow, including PIN verification, balance checks, limits, FX conversion, ledger posting, audit logging, and notifications.
- Validation: app/wallet/validators.py validates transfer payloads.
- Exceptions: app/wallet/exceptions.py defines domain-specific errors used across the service and API layers.

```mermaid
graph TB
Client["Client App"] --> API["Wallet API<br/>POST /api/wallet/transfer"]
API --> Validator["TransferRequest.validate()"]
API --> Service["WalletService.transfer()"]
Service --> Ledger["Ledger Repo"]
Service --> TxRepo["Transaction Repo"]
Service --> AccountRepo["Account Repo"]
Service --> Audit["Audit Log"]
Service --> Notify["Notifications (best-effort)"]
```

**Diagram sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

## Core Components
- Endpoint: POST /api/wallet/transfer
- Authentication: Requires login; CSRF token validated; sender must not be frozen.
- Rate limiting: 10 per minute and 50 per hour per authenticated user.
- Idempotency: X-Idempotency-Key header required; duplicate detection with term matching.
- Recipient resolution: Receiver account existence ensured before processing.
- Amount validation: Positive amount, currency required, quantized to two decimals.
- Security: Transaction PIN verification inside a transaction boundary; ownership checks; KYC and fraud checks; daily/monthly limits.
- Inter-wallet transfers: Supports same-currency and cross-currency transfers using FX rates.
- Platform fees: Optional platform fee recorded atomically as an additional debit entry.

Key responsibilities:
- API layer: Request parsing, validation, idempotency key extraction, exception mapping, response formatting.
- Service layer: Atomic transfer orchestration, PIN verification, freeze checks, limit checks, FX conversion, ledger posting, audit logging, notifications.

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)
- [validators.py:128-153](file://app/wallet/validators.py#L128-L153)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

## Architecture Overview
The transfer flow enforces strict ordering and atomicity:
- Validate payload and extract idempotency key.
- Ensure receiver has a wallet account.
- Verify sender PIN within a transaction boundary.
- Lock both accounts consistently to prevent deadlocks.
- Check freeze status, KYC limits, fraud risk, daily/monthly limits.
- Compute FX if currencies differ.
- Check balances and post two ledger entries (debit sender, credit receiver).
- Record optional platform fee as an additional debit.
- Update volume counters, create audit log, mark transaction completed.
- Send best-effort notifications.

```mermaid
sequenceDiagram
participant C as "Client"
participant A as "Wallet API"
participant V as "Validator"
participant S as "WalletService"
participant L as "Ledger Repo"
participant T as "Tx Repo"
participant R as "Account Repo"
participant N as "Notifications"
C->>A : POST /api/wallet/transfer + X-Idempotency-Key
A->>V : validate(data)
V-->>A : validated fields or error
A->>S : ensure_account_exists(to_user_id, currency)
S-->>A : receiver account or null
A->>S : transfer(from_user_id, to_user_id, amount, currency, client_request_id, ...)
S->>S : PIN verify (inside tx)
S->>R : lock accounts (consistent order)
S->>S : freeze/KYC/fraud/daily/monthly checks
S->>S : FX conversion if needed
S->>L : post_entries([DEBIT sender, CREDIT receiver])
S->>T : get_or_create(client_request_id)
S->>S : update_volume, audit_log, mark COMPLETED
S-->>A : result
A-->>C : {status, data}
S->>N : notify_transfer_sent/received (best-effort)
```

**Diagram sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

## Detailed Component Analysis

### Endpoint: POST /api/wallet/transfer
- Path: /api/wallet/transfer
- Method: POST
- Headers:
  - Authorization: Bearer token (login_required)
  - X-CSRF-Token: Required (validate_csrf_token)
  - X-Idempotency-Key: Required string
- Body schema:
  - to_user_id: integer (required)
  - amount: string decimal (required, positive)
  - currency: string ISO code (required)
  - note: string (optional)
  - metadata: object (optional)
  - platform_fee: string decimal (optional)
  - fee_currency: string ISO code (optional; defaults to currency)
  - pin: string (required for user-initiated transfers)
- Success response:
  - status: "success"
  - data:
    - transaction_id: string
    - amount: string
    - currency: string
    - new_balance_from: string
    - new_balance_to: string
- Error responses:
  - 400 INVALID_REQUEST: Missing body
  - 400 VALIDATION_ERROR: Invalid fields
  - 400 IDEMPOTENCY_KEY_REQUIRED: Missing X-Idempotency-Key
  - 404 WALLET_NOT_FOUND: Sender or receiver account missing
  - 404 RECEIVER_NO_WALLET: Receiver does not have a wallet
  - 402 INSUFFICIENT_BALANCE: Insufficient funds (includes required, available, currency)
  - 403 INVALID_PIN: Invalid or locked PIN
  - 409 DUPLICATE_REQUEST: Duplicate idempotency key with different terms
  - 500 INTERNAL_ERROR: Unexpected server error

Implementation highlights:
- Validates payload via TransferRequest.validate().
- Extracts idempotency key from header.
- Ensures receiver account exists.
- Calls WalletService.transfer() with all parameters.
- Maps exceptions to structured JSON errors.

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [validators.py:128-153](file://app/wallet/validators.py#L128-L153)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

### Service: WalletService.transfer()
Responsibilities:
- Quantize amount and validate inputs.
- Reject self-transfers and non-positive amounts.
- Validate currency.
- Ensure single transaction boundary; rollback on failure.
- Verify sender PIN inside the transaction to avoid TOCTOU.
- Lock both accounts in consistent order to prevent deadlocks.
- Enforce ownership and active account checks.
- Check freeze status for both accounts.
- Apply KYC limits and fraud risk checks.
- Handle cross-currency transfers via FX service.
- Check derived ledger balances and enforce daily/monthly limits.
- Enforce idempotency with term matching.
- Post two ledger entries atomically (debit sender, credit receiver).
- Optionally record platform fee as an additional debit entry.
- Update daily volume counters.
- Create audit log and mark transaction completed.
- Send best-effort notifications.

Error semantics:
- Raises specific exceptions for insufficient balance, duplicate transactions, wallet not found, frozen wallets, invalid PIN, permission errors, and limit exceeded.

```mermaid
flowchart TD
Start(["Start transfer"]) --> Validate["Quantize & validate inputs"]
Validate --> SelfCheck{"Self-transfer?"}
SelfCheck --> |Yes| ErrSelf["Raise ValueError"]
SelfCheck --> |No| Currency["Validate currency"]
Currency --> BeginTx["Begin atomic transaction"]
BeginTx --> PinVerify["Verify sender PIN (inside tx)"]
PinVerify --> LockAccounts["Lock both accounts (consistent order)"]
LockAccounts --> FreezeCheck["Check freeze status"]
FreezeCheck --> Limits["KYC limits + Fraud risk"]
Limits --> FX["FX conversion if currencies differ"]
FX --> BalanceCheck["Check ledger balances"]
BalanceCheck --> VolumeLimits["Daily + Monthly limits"]
VolumeLimits --> Idempotency["Idempotency check + term match"]
Idempotency --> PostEntries["Post DEBIT/CREDIT ledger entries"]
PostEntries --> FeeEntry["Optional platform fee entry"]
FeeEntry --> UpdateVolume["Update daily volume"]
UpdateVolume --> Audit["Create audit log"]
Audit --> Complete["Mark transaction COMPLETED"]
Complete --> Notify["Best-effort notifications"]
Notify --> End(["End"])
```

**Diagram sources**
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

**Section sources**
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

### Validators: TransferRequest
Validates transfer payloads:
- amount: parsed and validated to be greater than zero.
- to_user_id: required; supports alias receiver_user_id.
- currency: required; normalized to uppercase.
- idempotency_key: extracted from idempotency_key or client_request_id.
- note and metadata: optional.

Returns a tuple of (validated_fields, error_message).

**Section sources**
- [validators.py:128-153](file://app/wallet/validators.py#L128-L153)

### Exceptions: Wallet Domain Errors
Used by API and service layers to standardize error handling:
- WalletNotFoundError
- InsufficientBalanceError
- DuplicateTransactionError
- WalletFrozenError
- LimitExceededError
- UnsupportedCurrencyError
- ConversionError
- PaymentError
- TransactionPINError
- InsufficientFundsError
- TransactionNotFoundError
- ComplianceBlockError

These exceptions map to structured JSON responses with codes such as WALLET_NOT_FOUND, INSUFFICIENT_BALANCE, DUPLICATE_REQUEST, INVALID_PIN, etc.

**Section sources**
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

## Dependency Analysis
- The API depends on validators for input validation and on WalletService for business logic.
- WalletService depends on repositories (ledger, transaction, account), FX service, commission service, and notification utilities.
- Exceptions provide a shared contract between API and service layers for error propagation.

```mermaid
graph LR
API["wallet_api.py"] --> VAL["validators.py"]
API --> SVC["wallet_service.py"]
SVC --> EXC["exceptions.py"]
SVC --> LEDGER["Ledger Repo"]
SVC --> TX["Tx Repo"]
SVC --> ACC["Account Repo"]
SVC --> FX["FX Service"]
SVC --> COMM["Commission Service"]
SVC --> NOTIF["Notifications"]
```

**Diagram sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)
- [validators.py:128-153](file://app/wallet/validators.py#L128-L153)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)

## Performance Considerations
- Atomic transactions: All critical steps occur within a single database transaction to ensure consistency and enable full rollback on failure.
- Account locking: Accounts are locked in a consistent sorted order to prevent deadlocks during concurrent transfers.
- Idempotency early return: Existing completed transactions with matching terms short-circuit further processing, avoiding redundant debits and limit checks.
- Best-effort notifications: Notifications are sent outside the transaction to minimize latency and avoid blocking financial operations.
- FX conversion: Cross-currency transfers compute FX rates only when necessary and quantify results to two decimals.
- Rate limiting: Enforced at the API layer to protect against abuse and maintain system stability.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing X-Idempotency-Key: Provide a unique client-generated key per transfer attempt.
- Invalid amount or currency: Ensure amount is a positive decimal string and currency is a valid ISO code.
- Receiver no wallet: Ask the recipient to create a wallet account in the target currency before transferring.
- Insufficient balance: Check sender’s ledger balance; include platform_fee in total debit calculation.
- Invalid PIN: Ensure sender has set a transaction PIN and that the provided PIN is correct and unlocked.
- Duplicate request: Reuse the same X-Idempotency-Key only for identical financial terms; otherwise generate a new key.
- Frozen wallet: Resolve account freeze status before attempting transfers.
- Internal error: Review server logs for stack traces; retry after transient failures.

**Section sources**
- [wallet_api.py:838-986](file://app/wallet/api/wallet_api.py#L838-L986)
- [wallet_service.py:972-1400](file://app/wallet/services/wallet_service.py#L972-L1400)
- [exceptions.py:1-137](file://app/wallet/exceptions.py#L1-L137)

## Conclusion
The POST /api/wallet/transfer endpoint provides a secure, idempotent, and auditable mechanism for inter-wallet transfers. It enforces strong validation, PIN-based authorization, freeze and limit checks, FX conversion, and atomic ledger updates. Clients should implement robust error handling for untrusted recipients, insufficient balances, and transfer failures, and always supply a unique idempotency key to guarantee safe retries.

[No sources needed since this section summarizes without analyzing specific files]