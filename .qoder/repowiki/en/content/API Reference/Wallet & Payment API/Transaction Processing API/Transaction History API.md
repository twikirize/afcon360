# Transaction History API

<cite>
**Referenced Files in This Document**
- [wallet_api.py](file://app/wallet/api/wallet_api.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [routes.py](file://app/wallet/routes.py)
- [mobile_api.py](file://app/auth/mobile_api.py)
- [endpoints.md](file://Readme's/endpoints.md)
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
This document provides comprehensive API documentation for the transaction history endpoints that return a user’s wallet transactions. It focuses on:
- GET /api/wallet/transactions (web API)
- GET /wallet/transactions (native mobile API)
- Filtering by date range, transaction type, status, and amount ranges
- Pagination parameters, sorting options, and response schema
- Transaction metadata, audit trail information, and compliance reporting fields
- Practical client implementation examples for list retrieval, filtered searches, and export functionality
- Error handling and performance optimization tips for large datasets

## Project Structure
The transaction history feature spans multiple layers:
- Web API route under the wallet blueprint
- Native mobile API route under the auth blueprint
- Wallet service layer that encapsulates repository calls and data shaping
- Shared transaction model used across routes and services

```mermaid
graph TB
subgraph "Web API"
WA["wallet_api.get_transactions<br/>GET /api/wallet/transactions"]
end
subgraph "Native Mobile API"
MA["mobile_wallet_transactions<br/>GET /wallet/transactions"]
end
subgraph "Service Layer"
WS["WalletService.get_transaction_history"]
end
subgraph "Data Access"
TR["Transaction Repository<br/>get_user_transactions / get_transaction_count"]
end
subgraph "Models"
TM["TransactionModel"]
end
WA --> WS
MA --> TM
WS --> TR
TR --> TM
```

**Diagram sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [mobile_api.py:3035-3085](file://app/auth/mobile_api.py#L3035-L3085)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

**Section sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [mobile_api.py:3035-3085](file://app/auth/mobile_api.py#L3035-L3085)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

## Core Components
- Web API endpoint: GET /api/wallet/transactions
  - Accepts query parameters: limit, offset, type
  - Caps limit to a maximum value
  - Delegates to WalletService.get_transaction_history
  - Returns standardized success envelope with data payload including pagination flags
- Native mobile endpoint: GET /wallet/transactions
  - Accepts query parameters: limit, offset, type
  - Validates pagination and allowed transaction types
  - Applies server-side limit cap
  - Builds query over TransactionModel scoped to current user (sender or recipient)
  - Returns items with direction derived from sender/recipient relationship
- Service method: WalletService.get_transaction_history
  - Converts optional string type to enum if valid
  - Calls repository methods for paginated records and total count
  - Shapes transaction records into a consistent response structure
  - Includes metadata field per transaction record

Key behaviors:
- Sorting: newest first by created_at; secondary sort by id where applicable
- Pagination: limit capped server-side; has_more computed from total vs offset+limit
- Filtering:
  - Type filter supported by both web and mobile endpoints
  - Date range, status, and amount range filters are not implemented in these endpoints; clients should use server-side filtering via additional parameters if needed or pre-filter on the client side after retrieval

**Section sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)
- [mobile_api.py:3035-3085](file://app/auth/mobile_api.py#L3035-L3085)

## Architecture Overview
The transaction history flow is layered:
- Client sends HTTP GET request with query parameters
- Route handler validates inputs and caps limit
- For web API, handler delegates to WalletService
- Service queries repositories for paginated transactions and total count
- Response is shaped into a standard envelope with pagination metadata

```mermaid
sequenceDiagram
participant Client as "Client"
participant WebAPI as "wallet_api.get_transactions"
participant Service as "WalletService.get_transaction_history"
participant Repo as "Transaction Repository"
participant DB as "Database"
Client->>WebAPI : GET /api/wallet/transactions?limit=&offset=&type=
WebAPI->>Service : get_transaction_history(user_id, limit, offset, type)
Service->>Repo : get_user_transactions(user_id, tx_type, limit, offset)
Repo->>DB : SELECT ... ORDER BY created_at DESC
DB-->>Repo : rows
Repo-->>Service : transactions[]
Service->>Repo : get_transaction_count(user_id, tx_type)
Repo->>DB : COUNT(...)
DB-->>Repo : total
Repo-->>Service : total
Service-->>WebAPI : {transactions[], total, limit, offset, has_more}
WebAPI-->>Client : {"status" : "success","data" : ...}
```

**Diagram sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

## Detailed Component Analysis

### Web API: GET /api/wallet/transactions
- Path: /api/wallet/transactions
- Method: GET
- Authentication: Required (login_required)
- Query Parameters:
  - limit: integer, default 50, capped server-side
  - offset: integer, default 0
  - type: string, optional transaction type filter
- Response Schema:
  - status: "success" | "error"
  - data:
    - transactions: array of transaction objects
      - id: string
      - type: string
      - amount: string
      - currency: string
      - status: string
      - created_at: ISO datetime string
      - metadata: object (transaction metadata)
    - total: integer
    - limit: integer
    - offset: integer
    - has_more: boolean
- Error Handling:
  - On exception, returns status "error", code "INTERNAL_ERROR", and message

Implementation notes:
- Limit is capped to a maximum value before querying
- Delegates to WalletService.get_transaction_history which handles type conversion and repository calls
- Response includes metadata per transaction for extended context

**Section sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

### Native Mobile API: GET /wallet/transactions
- Path: /wallet/transactions
- Method: GET
- Authentication: Bearer token required (_bearer_required("user"))
- Query Parameters:
  - limit: integer, default 30, capped server-side
  - offset: integer, default 0
  - type: string, optional, must be one of: deposit, withdraw, transfer, refund, fee, adjustment
- Validation:
  - limit must be positive; offset must be non-negative
  - If type provided, must be in allowed set
- Response Schema:
  - success: boolean
  - data:
    - items: array of transaction objects
      - reference: string (transaction id)
      - type: string
      - direction: "sent" | "received"
      - amount: string
      - currency: string
      - status: string
      - created_at: ISO datetime string
    - total: integer
    - limit: integer
    - offset: integer
    - has_more: boolean
- Sorting:
  - Primary: created_at DESC
  - Secondary: id DESC
- Security:
  - Scoped to authenticated user’s transactions only (user_id or recipient_user_id)

**Section sources**
- [mobile_api.py:3035-3085](file://app/auth/mobile_api.py#L3035-L3085)

### Legacy Web Route: /api/transactions
- Path: /api/transactions
- Method: GET
- Authentication: login_required
- Behavior:
  - Fetches account for current user
  - Filters transactions where user is either sender or recipient
  - Orders by created_at DESC
  - Returns simplified transaction list without pagination metadata
- Notes:
  - This route does not implement pagination or advanced filtering
  - Prefer using /api/wallet/transactions for full features

**Section sources**
- [routes.py:2018-2051](file://app/wallet/routes.py#L2018-L2051)

### Service Layer: WalletService.get_transaction_history
- Responsibilities:
  - Convert optional string type to enum if valid
  - Call repository for paginated transactions and total count
  - Shape transaction records into consistent structure
  - Include metadata per transaction
- Input:
  - user_id: int
  - limit: int
  - offset: int
  - transaction_type: Optional[str]
- Output:
  - transactions: array of dicts
  - total: int
  - limit: int
  - offset: int
  - has_more: bool

Complexity:
- O(k) for k returned transactions
- Count query is separate; consider indexing on user_id and tx_type for performance

**Section sources**
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)

## Dependency Analysis
- Web API depends on WalletService
- WalletService depends on Transaction Repository
- Both web and mobile endpoints depend on TransactionModel for scoping and ordering
- Endpoint registry lists /api/wallet/transactions under wallet_api.get_transactions

```mermaid
graph LR
A["wallet_api.get_transactions"] --> B["WalletService.get_transaction_history"]
B --> C["Transaction Repository"]
C --> D["TransactionModel"]
E["mobile_wallet_transactions"] --> D
```

**Diagram sources**
- [wallet_api.py:990-1043](file://app/wallet/api/wallet_api.py#L990-L1043)
- [wallet_service.py:455-511](file://app/wallet/services/wallet_service.py#L455-L511)
- [mobile_api.py:3035-3085](file://app/auth/mobile_api.py#L3035-L3085)

**Section sources**
- [endpoints.md:350-380](file://Readme's/endpoints.md#L350-L380)

## Performance Considerations
- Pagination: Always use limit and offset; server caps limit to prevent excessive payloads
- Sorting: Use created_at DESC; add id DESC tie-breaker for deterministic ordering
- Filtering:
  - Type filter is supported; ensure values match allowed sets
  - Date range, status, and amount range filters are not implemented; consider client-side filtering or extend service/repository to support them
- Indexing: Ensure indexes on user_id, tx_type, created_at for efficient queries
- Large datasets:
  - Use incremental loading with has_more
  - Avoid unbounded offsets; prefer keyset pagination if available
- Caching: Consider caching read-only summaries at the service layer if appropriate

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid pagination:
  - Ensure limit > 0 and offset >= 0
  - Server enforces minimum validation on mobile endpoint
- Unsupported transaction type:
  - Mobile endpoint restricts type to a predefined set
  - Validate client input against allowed values
- Internal errors:
  - Web API returns status "error" with code "INTERNAL_ERROR"
  - Check server logs for stack traces and user context

Error responses:
- Web API:
  - status: "error"
  - code: "INTERNAL_ERROR"
  - message: descriptive error
- Mobile API:
  - success: false
  - code: specific error code (e.g., pagination_invalid, transaction_type_invalid)
  - message: human-readable description

**Section sources**
- [wallet_api.py:1037-1043](file://app/wallet/api/wallet_api.py#L1037-L1043)
- [mobile_api.py:3047-3051](file://app/auth/mobile_api.py#L3047-L3051)

## Conclusion
The transaction history endpoints provide secure, paginated access to user wallet transactions with consistent response schemas. The web API delegates to a service layer for robust data shaping and repository interactions, while the mobile API offers a streamlined interface with strict validation and safe field exposure. For advanced filtering (date range, status, amount), extend the service and repository layers to support these parameters and update the endpoints accordingly.

[No sources needed since this section summarizes without analyzing specific files]