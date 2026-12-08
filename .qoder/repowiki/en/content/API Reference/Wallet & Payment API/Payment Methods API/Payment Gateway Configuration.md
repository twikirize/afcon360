# Payment Gateway Configuration

<cite>
**Referenced Files in This Document**
- [payment_config_routes.py](file://app/transport/api/payment_config_routes.py)
- [payment_config_service.py](file://app/transport/services/payment_config.py)
- [config_model.py](file://app/wallet/models/config.py)
- [org_payment_gateway.py](file://app/identity/models/org_payment_gateway.py)
- [provider_config_resolver.py](file://app/wallet/services/provider_config_resolver.py)
- [payment_gateway.py](file://app/wallet/services/payment_gateway.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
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
This document provides comprehensive API documentation for payment gateway configuration and management endpoints. It covers HTTP methods, URL patterns, request/response schemas, provider onboarding parameters, currency configuration, fee structures, regional restrictions, and the provider configuration resolver system including fallback mechanisms, load balancing, and health monitoring. Practical client implementation examples are included to demonstrate dynamic provider selection, configuration updates, and monitoring setup.

## Project Structure
The payment configuration surface spans three layers:
- Transport-level payment method configuration APIs (admin/owner controlled)
- Wallet-level provider configuration model with encrypted credentials
- Identity-level organisation-specific gateway configuration
- Provider configuration resolver that centralizes credential resolution with DB-first priority and app-config fallback

```mermaid
graph TB
subgraph "Transport Layer"
TAPI["Payment Config Routes<br/>REST endpoints"]
TSVC["Payment Config Service<br/>country-aware rules"]
end
subgraph "Wallet Layer"
WCFG["PaymentProviderConfig Model<br/>encrypted credentials"]
RESOLVER["ProviderConfigResolver<br/>DB-first + app config fallback"]
FACTORY["PaymentGatewayFactory<br/>gateway registry"]
end
subgraph "Identity Layer"
OPGW["OrganisationPaymentGateway<br/>per-org gateway settings"]
end
TAPI --> TSVC
TSVC --> WCFG
RESOLVER --> WCFG
RESOLVER --> FACTORY
OPGW --> RESOLVER
```

**Diagram sources**
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)
- [payment_config_service.py:126-298](file://app/transport/services/payment_config.py#L126-L298)
- [config_model.py:14-205](file://app/wallet/models/config.py#L14-L205)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)
- [org_payment_gateway.py:20-230](file://app/identity/models/org_payment_gateway.py#L20-L230)

**Section sources**
- [payment_config_routes.py:1-288](file://app/transport/api/payment_config_routes.py#L1-L288)
- [payment_config_service.py:1-371](file://app/transport/services/payment_config.py#L1-L371)
- [config_model.py:1-397](file://app/wallet/models/config.py#L1-L397)
- [org_payment_gateway.py:1-230](file://app/identity/models/org_payment_gateway.py#L1-L230)
- [provider_config_resolver.py:1-151](file://app/wallet/services/provider_config_resolver.py#L1-L151)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)

## Core Components
- Transport Payment Method Configuration API: Admin/owner endpoints to list, update, seed defaults, toggle, and query available methods per country and user context.
- Wallet Provider Configuration Model: Encrypted storage of provider credentials, environment flags, webhook settings, and metadata; includes helpers for active lookup and default seeding.
- Organisation Payment Gateway Model: Per-organisation gateway configuration with provider-specific fields, supported currencies, limits, fees, and verification status.
- Provider Configuration Resolver: Centralized resolver that prioritizes database-backed provider configs over app config fallbacks, with secure decryption and availability checks.
- Payment Gateway Factory: Registry of gateway implementations and country-based provider availability mapping.

**Section sources**
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)
- [payment_config_service.py:126-298](file://app/transport/services/payment_config.py#L126-L298)
- [config_model.py:14-205](file://app/wallet/models/config.py#L14-L205)
- [org_payment_gateway.py:20-230](file://app/identity/models/org_payment_gateway.py#L20-L230)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)

## Architecture Overview
The system uses a layered approach:
- Transport API exposes REST endpoints for configuration management.
- Transport service enforces country-aware rules and persists configuration via TransportSetting.
- Wallet model stores provider credentials securely and supports active lookups.
- Resolver resolves provider configuration from DB first, then falls back to app config if no DB entry exists.
- Factory maps providers to gateway implementations and filters by country.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant API as "PaymentConfigRoutes"
participant Svc as "PaymentConfigService"
participant DB as "TransportSetting / Models"
participant Res as "ProviderConfigResolver"
participant Fact as "PaymentGatewayFactory"
Client->>API : GET /api/transport/payment-methods/config
API->>Svc : get_all_methods()
Svc->>DB : read setting or defaults
DB-->>Svc : methods[]
Svc-->>API : methods[]
API-->>Client : {success,data : {methods,total}}
Client->>API : PUT /api/transport/payment-methods/config
API->>Svc : update_configuration(methods[], actor_user_id)
Svc->>DB : persist setting
DB-->>Svc : ok
Svc-->>API : {success,methods}
API-->>Client : {success,data,message}
Client->>API : GET /api/transport/payment-methods/available
API->>Svc : get_methods_for_country(country,user_has_wallet)
Svc-->>API : filtered methods[]
API-->>Client : {success,data : {methods,default_method,total}}
Note over Res,Fact : Provider resolution at runtime
Res->>DB : get_active_config(provider,is_sandbox)
DB-->>Res : config or None
alt DB disabled or missing
Res->>Res : fallback to app config
end
Res-->>Fact : resolved config
```

**Diagram sources**
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)
- [payment_config_service.py:165-298](file://app/transport/services/payment_config.py#L165-L298)
- [provider_config_resolver.py:30-105](file://app/wallet/services/provider_config_resolver.py#L30-L105)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)

## Detailed Component Analysis

### Transport Payment Method Configuration API
Endpoints:
- GET /api/transport/payment-methods/config
  - Purpose: List all configured payment methods. Admin sees all; non-admin sees enabled only.
  - Auth: login_required; admin check via transport.settings permission.
  - Response: { success: true, data: { methods: [...], total: number } }
- PUT /api/transport/payment-methods/config
  - Purpose: Update payment method configuration.
  - Auth: require_super_admin.
  - Request body: { methods: [...] }
  - Response: { success: true, data: result, message: string }
- POST /api/transport/payment-methods/config/seed-defaults
  - Purpose: Seed default payment method configuration.
  - Auth: require_super_admin.
  - Response: { success: true, data: result, message: string }
- GET /api/transport/payment-methods/available
  - Purpose: Get payment methods available for current user (country-aware).
  - Auth: login_required.
  - Response: { success: true, data: { methods: [...], default_method: object|null, total: number } }
- GET /api/transport/payment-methods/options
  - Purpose: Get ALL payment methods with Wallet-certified eligibility status.
  - Query params: currency, amount, timing.
  - Auth: login_required.
  - Response: { success: true, data: { methods: [...], total: number, currency: string, amount: string, timing: string } }
- GET /api/transport/payment-methods/config/<method_code>
  - Purpose: Get a specific payment method configuration.
  - Auth: login_required; non-admin restricted to enabled methods.
  - Response: { success: true, data: method_object }
- PUT /api/transport/payment-methods/config/<method_code>
  - Purpose: Update a specific payment method.
  - Auth: require_super_admin.
  - Request body: allowed fields include enabled, default, label, description, countries, metadata.
  - Response: { success: true, data: result, message: string }
- POST /api/transport/payment-methods/config/<method_code>/toggle
  - Purpose: Enable/disable a payment method quickly.
  - Auth: require_super_admin.
  - Request body: { enabled: boolean }
  - Response: { success: true, data: result, message: string }

Request/Response Schema Notes:
- Methods array items include code, label, description, category, enabled, default, countries, requires_wallet, gateway, metadata.
- Country filtering is enforced server-side; non-admin responses exclude disabled methods.
- Error responses use { success: false, error: string } with appropriate HTTP codes (400, 404, 500).

**Section sources**
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)

### Transport Payment Method Configuration Service
Responsibilities:
- Load configuration from TransportSetting with fallback to defaults.
- Provide country-aware filtering and wallet requirement checks.
- Persist updated configurations and invalidate cache.
- Seed defaults when needed.

Key behaviors:
- get_all_methods(force_reload): returns cached or freshly loaded methods.
- get_enabled_methods(): filters by enabled flag.
- get_methods_for_country(country_code, user_has_wallet): applies country and wallet constraints, sorts by sort_order.
- get_default_method(): returns default method or first available.
- update_configuration(methods[], actor_user_id): validates, persists, and invalidates cache.
- seed_defaults(actor_user_id): seeds DEFAULT_PAYMENT_METHODS into TransportSetting.

Country detection and wallet checks:
- get_user_country(user_id): resolves user country from profile or org membership; falls back to app default.
- get_user_wallet_status(user_id, currency_code): checks existence of wallet account in requested currency.

**Section sources**
- [payment_config_service.py:126-371](file://app/transport/services/payment_config.py#L126-L371)

### Wallet Provider Configuration Model
Purpose:
- Store provider credentials securely with encryption at rest.
- Support environment toggles (sandbox/live), webhook settings, and metadata.
- Provide active configuration lookup and default seeding.

Key fields:
- provider_name, display_name, is_sandbox
- secret_key, public_key, encryption_key (encrypted)
- config_json (JSON), webhook_url, webhook_secret
- is_active, is_enabled, timestamps, audit fields

Methods:
- to_dict(include_secrets=False): serializes with masked keys unless secrets included.
- test_connection(): placeholder for provider-specific connectivity tests.
- get_active_config(provider_name, is_sandbox): retrieves active, enabled config.
- initialize_defaults(): seeds default provider rows (Flutterwave, Paystack, MTN Momo, Airtel Money).

Security:
- Credentials are encrypted using Fernet derived from app config or SECRET_KEY.
- Decryption failures log errors and return None for sensitive properties.

**Section sources**
- [config_model.py:14-205](file://app/wallet/models/config.py#L14-L205)

### Organisation Payment Gateway Model
Purpose:
- Allow each organisation to configure their own payment gateways for receiving funds.
- Enforce provider-specific field schemas, supported currencies, limits, and fees.

Key fields:
- organisation_id, provider, environment
- api_key, api_secret, merchant_id
- webhook_url, config_json, supported_currencies
- min_amount, max_amount, transaction_fee, fee_currency
- is_active, is_verified, audit fields

Provider schema:
- provider_config returns per-provider fields, currencies, and descriptions.
- Validation ensures provider and environment values are valid enums.

Class methods:
- get_for_organisation(organisation_id): list all gateways.
- get_active_for_organisation(organisation_id): list active gateways.
- get_by_provider(organisation_id, provider): single gateway lookup.
- create_or_update(organisation_id, provider, **kwargs): upsert logic.

**Section sources**
- [org_payment_gateway.py:20-230](file://app/identity/models/org_payment_gateway.py#L20-L230)

### Provider Configuration Resolver
Purpose:
- Centralize provider configuration resolution with DB-first priority and app-config fallback.
- Ensure secure decryption and availability checks.

Resolution order:
1. Enabled PaymentProviderConfig from database for requested provider and environment.
2. Fallback to current_app.config if no DB config exists.

Rules:
- If DB config exists but is disabled/inactive, return None (no static fallback).
- If credentials cannot be decrypted, raise ValueError securely.
- Add environment info and source marker to resolved config.

Utilities:
- get_all_active(): returns map of provider to config.
- is_provider_available(provider): boolean availability check.
- get_provider_status(): status map across all providers.

**Section sources**
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)

### Payment Gateway Factory
Purpose:
- Register and retrieve gateway implementations.
- Provide country-based provider availability mapping.

Key behaviors:
- get_gateway(provider): returns gateway instance or raises error for unsupported providers.
- register_gateway(provider, gateway_class): adds new gateway to registry.
- get_available_providers(country_code): filters registered providers by country mapping.

Orchestrator:
- PaymentOrchestrator coordinates initiate/verify operations across gateways and handles webhooks.

**Section sources**
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)

### Payment Method Configuration Model
Purpose:
- Define available payment methods globally with provider details, capabilities, and limits.

Key fields:
- method_id, display_name, method_type, provider_name, country_code
- is_enabled, is_active, requires_phone
- api_key, api_secret, sandbox_url, production_url, use_sandbox
- supported_currencies, allowed_timings, marketplace_collection_implemented
- min_amount, max_amount, transaction_fee, config_json, audit fields

Utilities:
- is_available: computed property combining enabled and active flags.
- api_url: selects sandbox or production URL based on use_sandbox.
- supports_currency(currency): checks supported currencies.
- calculate_fee(amount): computes fee based on transaction_fee.
- get_available_methods(currency): filters enabled and active methods by currency.
- initialize_defaults(): seeds default method rows (wallet, cash, mobile money variants, mock gateway).

**Section sources**
- [payment_method.py:17-287](file://app/wallet/models/payment_method.py#L17-L287)

## Dependency Analysis
Component relationships:
- Transport API depends on Transport Service for business logic and persistence.
- Transport Service reads/writes TransportSetting and relies on country detection and wallet status helpers.
- Provider Configuration Resolver depends on Wallet Provider Configuration Model and app config fallback.
- Payment Gateway Factory registers gateway classes and filters by country.
- Organisation Payment Gateway Model provides per-org configuration used by higher layers.

```mermaid
classDiagram
class PaymentConfigRoutes {
+get()
+put()
+post()
+get(method_code)
+put(method_code)
+post(method_code)/toggle
}
class PaymentConfigService {
+get_all_methods()
+get_enabled_methods()
+get_methods_for_country()
+get_default_method()
+update_configuration()
+seed_defaults()
}
class PaymentProviderConfig {
+to_dict()
+test_connection()
+get_active_config()
+initialize_defaults()
}
class ProviderConfigResolver {
+get()
+get_all_active()
+is_provider_available()
+get_provider_status()
}
class PaymentGatewayFactory {
+get_gateway()
+register_gateway()
+get_available_providers()
}
class OrganisationPaymentGateway {
+provider_config
+get_config_fields()
+get_supported_currencies()
+create_or_update()
}
PaymentConfigRoutes --> PaymentConfigService : "uses"
PaymentConfigService --> PaymentProviderConfig : "persists via TransportSetting"
ProviderConfigResolver --> PaymentProviderConfig : "reads active config"
ProviderConfigResolver --> PaymentGatewayFactory : "delegates country availability"
OrganisationPaymentGateway --> ProviderConfigResolver : "consumes resolver"
```

**Diagram sources**
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)
- [payment_config_service.py:165-298](file://app/transport/services/payment_config.py#L165-L298)
- [config_model.py:14-205](file://app/wallet/models/config.py#L14-L205)
- [provider_config_resolver.py:16-151](file://app/wallet/services/provider_config_resolver.py#L16-L151)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)
- [org_payment_gateway.py:20-230](file://app/identity/models/org_payment_gateway.py#L20-L230)

**Section sources**
- [payment_config_routes.py:1-288](file://app/transport/api/payment_config_routes.py#L1-L288)
- [payment_config_service.py:1-371](file://app/transport/services/payment_config.py#L1-L371)
- [config_model.py:1-397](file://app/wallet/models/config.py#L1-L397)
- [provider_config_resolver.py:1-151](file://app/wallet/services/provider_config_resolver.py#L1-L151)
- [payment_gateway.py:817-878](file://app/wallet/services/payment_gateway.py#L817-L878)
- [org_payment_gateway.py:1-230](file://app/identity/models/org_payment_gateway.py#L1-L230)

## Performance Considerations
- Caching: PaymentConfigService caches methods in memory; force_reload can bypass cache for immediate consistency after updates.
- Database indexes: Unique constraints and indexes on provider_name and environment improve lookup performance.
- Encryption overhead: Credential encryption/decryption occurs on access; avoid frequent calls in hot paths and prefer batched operations.
- Country filtering: Server-side filtering reduces payload size and avoids client-side computation.
- Default seeding: Initialize defaults once during setup to minimize repeated writes.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing or invalid JSON body: Ensure requests to PUT endpoints include a valid JSON body with required fields.
- Permission errors: Super admin or owner roles are required for write operations; verify user permissions.
- Provider not found: For method-specific endpoints, ensure method_code exists and is enabled for non-admin users.
- Decryption failures: If credentials cannot be decrypted, the resolver raises an error; verify DB_ENCRYPTION_KEY and stored ciphertext integrity.
- Country filtering unexpected results: Confirm user country detection and organization membership; check app default country fallback.

Operational tips:
- Use seed-defaults endpoint to reset configuration to known good state.
- Monitor last_tested_at and last_test_result fields on provider configs to track connectivity.
- Validate supported_currencies and allowed_timings against provider capabilities before initiating payments.

**Section sources**
- [payment_config_routes.py:60-91](file://app/transport/api/payment_config_routes.py#L60-L91)
- [payment_config_routes.py:221-254](file://app/transport/api/payment_config_routes.py#L221-L254)
- [provider_config_resolver.py:58-66](file://app/wallet/services/provider_config_resolver.py#L58-L66)
- [config_model.py:181-189](file://app/wallet/models/config.py#L181-L189)

## Conclusion
The payment gateway configuration system provides robust, secure, and flexible management of provider credentials, per-organisation settings, and country-aware payment methods. The resolver ensures reliable configuration resolution with secure fallbacks, while the factory and orchestrator enable scalable provider integration. Administrators can manage methods via clear REST endpoints, and clients can dynamically select providers based on region and user context. Proper validation, auditing, and caching support operational reliability and performance.

[No sources needed since this section summarizes without analyzing specific files]