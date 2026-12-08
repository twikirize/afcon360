# Deposit API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [validators.py](file://app/wallet/validators.py)
- [exceptions.py](file://app/wallet/exceptions.py)
- [idempotency.py](file://app/wallet/middleware/idempotency.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [rate_limiting.py](file://app/utils/rate_limiting.py)
- [test_stage62a_transport_auth_public_id.py](file://tests/test_stage62a_transport_auth_public_id.py)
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
This document provides comprehensive API documentation for the deposit endpoint POST /api/wallet/deposit. It covers request and response schemas, amount validation, currency handling, payment method selection (mobile_money, card, wallet), external reference handling, idempotency via X-Idempotency-Key, rate limiting configuration, CSRF token validation, error responses, and practical client implementation examples with retry strategies.

## Project Structure
The deposit flow is implemented across a Flask blueprint, validators, service layer, middleware, and exception definitions:
- Blueprint and route: app/wallet/api/wallet_api.py
- Request validation and idempotency extraction: app/wallet/validators.py
- Service logic and limits: app/wallet/services/wallet_service.py
- Idempotency middleware: app/wallet/middleware/idempotency.py
- Custom exceptions: app/wallet/exceptions.py
- Rate limiting utilities: app/utils/rate_limiting.py
- Client contract tests: tests/test_stage62a_transport_auth_public_id.py

```mermaid
graph TB
A["Client"] --> B["Flask Route<br/>POST /api/wallet/deposit"]
B --> C["CSRF Validation<br/>validate_csrf_token"]
B --> D["Rate Limiting<br/>limiter.limit"]
B --> E["DepositRequest.validate"]
B --> F["extract_idempotency_key"]
B --> G["WalletService.deposit"]
G --> H["Limits & KYC Checks"]
G --> I["Atomic Idempotency<br/>tx_repo.get_or_create"]
G --> J["Ledger Credit Entry"]
G --> K["Audit Log"]
B --> L["Response Mapping<br/>_public_wallet_data"]
```

**Diagram sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)

## Core Components
- Endpoint: POST /api/wallet/deposit
- Authentication: login_required
- Security: CSRF token required via validate_csrf_token
- Rate limiting: 10 per minute, 50 per hour keyed by current_user.id
- Idempotency: X-Idempotency-Key header required; also supported via body fields
- Validation: DepositRequest validates amount and currency defaults
- Service: WalletService.deposit enforces account resolution, limits, idempotency, ledger posting, audit logging
- Response: Public payload excludes internal user_id

Key behaviors:
- Amount must be greater than zero and parsed as Decimal
- Currency defaults to USD when not provided
- Payment method and provider are optional metadata passed through
- External reference is recorded in ledger metadata
- Duplicate requests return existing transaction details
- Unsupported currency returns supported list
- Daily/monthly limits enforced by service
- Wallet not found returns 404
- Frozen wallet returns 403

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [exceptions.py:14-78](file://app/wallet/exceptions.py#L14-L78)

## Architecture Overview
The deposit endpoint applies layered security and business checks before committing funds:

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Flask Route<br/>deposit()"
participant CSRF as "CSRF Decorator"
participant Limiter as "Rate Limiter"
participant Validator as "DepositRequest"
participant Idem as "Idempotency Middleware"
participant Service as "WalletService.deposit"
participant Ledger as "Ledger Repository"
participant Audit as "Audit Log"
Client->>Route : POST /api/wallet/deposit
Route->>CSRF : validate_csrf_token
CSRF-->>Route : OK or 403
Route->>Limiter : enforce 10/min, 50/hr
Limiter-->>Route : OK or 429
Route->>Validator : validate(amount, currency)
Validator-->>Route : validated data
Route->>Idem : extract_idempotency_key()
Idem-->>Route : key or 400
Route->>Service : deposit(user_id, amount, currency, client_request_id, ...)
Service->>Service : resolve account, check frozen, limits
Service->>Ledger : atomic get_or_create(tx)
alt duplicate
Ledger-->>Service : existing tx
Service-->>Route : DUPLICATE_REQUEST
else new
Service->>Ledger : post credit entry
Service->>Audit : write audit log
Service-->>Route : success result
end
Route-->>Client : JSON response
```

**Diagram sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)

## Detailed Component Analysis

### Endpoint: POST /api/wallet/deposit
- Path: /api/wallet/deposit
- Method: POST
- Authentication: Required (login_required)
- Headers:
  - X-CSRF-Token or X-CSRFToken: CSRF token required by validate_csrf_token
  - X-Idempotency-Key: Unique client-generated key required for idempotency
- Body:
  - amount: string or numeric; must parse to Decimal > 0
  - currency: string; defaults to USD if omitted
  - payment_method: string; e.g., mobile_money, card, wallet
  - payment_provider: string; e.g., flutterwave, mtn_momo, airtel_money
  - external_reference: string; recorded in ledger metadata
  - metadata: object; additional context
- Success Response (200):
  - status: "success"
  - data:
    - transaction_id: string
    - amount: string
    - currency: string
    - new_balance: string
    - account_id: string (public identifier; internal user_id is stripped)
- Error Responses:
  - 400 INVALID_REQUEST: missing or invalid JSON
  - 400 VALIDATION_ERROR: invalid amount or other validation failure
  - 400 IDEMPOTENCY_KEY_REQUIRED: missing X-Idempotency-Key
  - 403 CSRF_TOKEN_REQUIRED or INVALID_CSRF_TOKEN: CSRF validation failed
  - 403 WALLET_FROZEN: wallet is frozen
  - 404 WALLET_NOT_FOUND: no wallet for user/currency
  - 409 DUPLICATE_REQUEST: duplicate idempotency key with existing transaction
  - 400 UNSUPPORTED_CURRENCY: unsupported currency with supported list
  - 429 LIMIT_EXCEEDED: daily/monthly limit exceeded with limit_type, limit, current
  - 500 INTERNAL_ERROR: unexpected server error

Implementation notes:
- The route uses _public_wallet_data to strip internal user_id from responses
- Idempotency key priority: header X-Idempotency-Key, then body idempotency_key or client_request_id
- Payment method and provider are forwarded to service and stored in ledger metadata
- External reference is stored in ledger metadata

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [wallet_api.py:502-511](file://app/wallet/api/wallet_api.py#L502-L511)
- [validators.py:57-79](file://app/wallet/validators.py#L57-L79)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)

### Request Validation and Idempotency Extraction
- DepositRequest.validate ensures:
  - amount parses to Decimal and is greater than zero
  - currency defaults to USD and is uppercased
  - idempotency_key and client_request_id are captured from body
- extract_idempotency_key prioritizes:
  - Header X-Idempotency-Key
  - Body idempotency_key
  - Body client_request_id

Complexity:
- Parsing and validation are O(1) operations on small payloads

Error handling:
- Invalid amount returns VALIDATION_ERROR
- Missing idempotency key returns IDEMPOTENCY_KEY_REQUIRED

**Section sources**
- [validators.py:11-40](file://app/wallet/validators.py#L11-L40)
- [validators.py:57-79](file://app/wallet/validators.py#L57-L79)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)

### Service Layer: WalletService.deposit
Responsibilities:
- Quantize amount to money precision
- Validate amount > 0
- Resolve canonical account identifier (account_id preferred; user_id fallback)
- Check wallet frozen status
- Enforce KYC, fraud risk, daily, and monthly limits
- Atomic idempotency via tx_repo.get_or_create
- Post ledger credit entry
- Update daily volume
- Write audit log
- Mark transaction completed
- Return public result with account_id

Data flow:
- Input: user_id or account_id, amount, currency, client_request_id, metadata, payment_method, payment_provider, external_reference
- Output: transaction_id, amount, currency, new_balance, account_id

Edge cases:
- Duplicate transaction returns existing transaction_id
- Unsupported currency raises UnsupportedCurrencyError
- Limits exceeded raise LimitExceededError
- Wallet not found raises WalletNotFoundError

**Section sources**
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [wallet_service.py:547-578](file://app/wallet/services/wallet_service.py#L547-L578)
- [wallet_service.py:631-664](file://app/wallet/services/wallet_service.py#L631-L664)

### Idempotency Middleware
Behavior:
- Applies to mutating methods (POST, PUT, PATCH, DELETE)
- Requires X-Idempotency-Key when configured
- Fast path via Redis cache; fallback to PostgreSQL source of truth
- On success, caches response in Redis and persists to PostgreSQL
- Restores original HTTP status code and body

TTL:
- Default TTL is 24 hours; configurable via IDEMPOTENCY.ttl_seconds

Security:
- Uses JSON serialization instead of pickle to avoid RCE risks

**Section sources**
- [idempotency.py:20-38](file://app/wallet/middleware/idempotency.py#L20-L38)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)

### Rate Limiting Configuration
Endpoint-specific limits:
- 10 per minute
- 50 per hour
- Keyed by current_user.id

Utilities:
- RateLimiter class supports windowed counters and headers
- Decorator pattern available for custom usage

Notes:
- Health endpoints are exempt from global quotas in tests
- Tests verify limiter behavior and headers

**Section sources**
- [wallet_api.py:556-561](file://app/wallet/api/wallet_api.py#L556-L561)
- [rate_limiting.py:18-101](file://app/utils/rate_limiting.py#L18-L101)
- [rate_limiting.py:104-170](file://app/utils/rate_limiting.py#L104-L170)
- [test_health_rate_limit.py:69-109](file://tests/test_health_rate_limit.py#L69-L109)

### CSRF Token Validation
- validate_csrf_token decorator requires X-CSRF-Token or X-CSRFToken
- Returns 403 with codes CSRF_TOKEN_REQUIRED or INVALID_CSRF_TOKEN
- Global error mapping handles expired or missing tokens and refresh URL

**Section sources**
- [wallet_api.py:89-122](file://app/wallet/api/wallet_api.py#L89-L122)
- [__init__.py:3034-3046](file://app/__init__.py#L3034-L3046)

### Payment Method Selection and External Reference Handling
- payment_method and payment_provider are optional and forwarded to service
- Ledger metadata includes payment_method, payment_provider, external_reference
- Available methods and providers are defined in configuration and mapped at runtime
- Mobile money providers include MTN and Airtel; card payments via Flutterwave/Paystack

Practical guidance:
- For mobile money deposits, set payment_method to mobile_money and specify provider
- For card payments, set payment_method to card and provider to flutterwave or paystack
- For wallet top-ups, set payment_method to wallet

**Section sources**
- [wallet_api.py:620-631](file://app/wallet/api/wallet_api.py#L620-L631)
- [wallet_service.py:330-342](file://app/wallet/services/wallet_service.py#L330-L342)
- [payment_config.py:45-85](file://app/transport/services/payment_config.py#L45-L85)

### Error Responses and Status Codes
- DUPLICATE_REQUEST: 409 with existing_transaction_id
- UNSUPPORTED_CURRENCY: 400 with supported_currencies
- LIMIT_EXCEEDED: 429 with limit_type, limit, current
- WALLET_NOT_FOUND: 404
- WALLET_FROZEN: 403
- VALIDATION_ERROR: 400
- CSRF errors: 403
- INTERNAL_ERROR: 500

**Section sources**
- [wallet_api.py:638-691](file://app/wallet/api/wallet_api.py#L638-L691)
- [exceptions.py:14-78](file://app/wallet/exceptions.py#L14-L78)

### Client Implementation Examples
Mobile Money Deposit:
- Set payment_method to mobile_money and payment_provider to mtn_momo or airtel_money
- Include X-Idempotency-Key and X-CSRF-Token
- Handle 409 DUPLICATE_REQUEST by using existing_transaction_id
- Retry on 429 with backoff using Retry-After header

Card Payment:
- Set payment_method to card and payment_provider to flutterwave or paystack
- Ensure currency is supported by provider
- Handle UNSUPPORTED_CURRENCY and retry after correcting currency

Wallet Top-Up:
- Set payment_method to wallet
- Ensure sufficient balance and limits
- Handle LIMIT_EXCEEDED and adjust amount or wait for reset

Retry Mechanism:
- Exponential backoff with jitter
- Respect Retry-After from 429 responses
- Use idempotency key to prevent double charges

**Section sources**
- [test_stage62a_transport_auth_public_id.py:292-312](file://tests/test_stage62a_transport_auth_public_id.py#L292-L312)
- [rate_limiting.py:78-101](file://app/utils/rate_limiting.py#L78-L101)

## Dependency Analysis
```mermaid
graph LR
V["validators.DepositRequest"] --> R["wallet_api.deposit"]
M["middleware.IdempotencyMiddleware"] --> R
S["services.WalletService.deposit"] --> R
E["exceptions.*"] --> R
RL["utils.rate_limiting.RateLimiter"] --> R
```

**Diagram sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [exceptions.py:14-78](file://app/wallet/exceptions.py#L14-L78)
- [rate_limiting.py:18-101](file://app/utils/rate_limiting.py#L18-L101)

**Section sources**
- [wallet_api.py:556-691](file://app/wallet/api/wallet_api.py#L556-L691)
- [validators.py:82-104](file://app/wallet/validators.py#L82-L104)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)
- [wallet_service.py:268-373](file://app/wallet/services/wallet_service.py#L268-L373)
- [exceptions.py:14-78](file://app/wallet/exceptions.py#L14-L78)
- [rate_limiting.py:18-101](file://app/utils/rate_limiting.py#L18-L101)

## Performance Considerations
- Idempotency lookup uses Redis fast path with PostgreSQL fallback to ensure durability
- Ledger posting and audit logging occur within a database transaction boundary
- Daily and monthly limit checks use repository queries optimized for volume tracking
- Rate limiting is lightweight and applied early to reject excess traffic quickly

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing CSRF token: Provide X-CSRF-Token or X-CSRFToken; refresh token if expired
- Missing idempotency key: Include X-Idempotency-Key; ensure uniqueness per intent
- Duplicate transaction: Use existing_transaction_id from 409 response; do not retry with same key
- Unsupported currency: Correct currency to supported list returned in response
- Limit exceeded: Wait for reset time indicated by Retry-After; reduce amount or wait for next period
- Wallet not found: Create wallet first or ensure correct currency account exists
- Frozen wallet: Resolve freeze reason and unfreeze before retry

**Section sources**
- [wallet_api.py:89-122](file://app/wallet/api/wallet_api.py#L89-L122)
- [wallet_api.py:638-691](file://app/wallet/api/wallet_api.py#L638-L691)
- [idempotency.py:128-231](file://app/wallet/middleware/idempotency.py#L128-L231)

## Conclusion
The POST /api/wallet/deposit endpoint enforces robust security, validation, idempotency, and limit checks while providing clear error semantics and public-safe responses. Clients should implement proper CSRF handling, idempotency keys, and retry logic with exponential backoff to ensure reliable deposits across mobile money, card, and wallet payment methods.

[No sources needed since this section summarizes without analyzing specific files]