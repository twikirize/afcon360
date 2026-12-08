# Payment & Fare API

<cite>
**Referenced Files in This Document**
- [fare_routes.py](file://app/transport/api/fare_routes.py)
- [fare_service.py](file://app/transport/services/fare_service.py)
- [payment_config_routes.py](file://app/transport/api/payment_config_routes.py)
- [payment_config.py](file://app/transport/services/payment_config.py)
- [routes.py](file://app/transport/api/routes.py)
- [probe_booking_modes.py](file://scripts/probe_booking_modes.py)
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
This document provides comprehensive API documentation for payment and fare calculation endpoints used by the transport module. It covers:
- Fare estimation endpoint behavior, parameters, and response schemas
- Payment method configuration endpoints and validation rules
- Transaction processing flow from quote to final payment
- Detailed parameter specifications for fare components (base fare, distance charges, time-based pricing, surcharges)
- Currency handling and validation
- Fare calculation algorithms, dynamic pricing factors, and promotional discount application
- Practical client implementation examples for fare quote generation, payment flow integration, and receipt generation
- Security considerations, PCI compliance guidance, and financial reconciliation processes

## Project Structure
The payment and fare functionality is implemented across transport API routes and services:
- Transport fare estimation and configuration routes
- Canonical fare engine service with versioned tables and surge logic
- Payment method configuration routes backed by a service that persists settings and applies country-aware filtering
- Route registration wiring the endpoints into the Flask app

```mermaid
graph TB
subgraph "Transport API"
FR["FareEstimateResource<br/>POST /api/transport/fare/estimate"]
FC["FareConfigResource<br/>GET/PUT /api/transport/fare/config"]
PMCA["PaymentMethodsAvailableResource<br/>GET /payment-methods/available"]
PMCO["PaymentMethodsOptionsResource<br/>GET /payment-methods/options"]
PMCD["PaymentMethodDetailResource<br/>GET/PUT /payment-methods/config/<method_code>"]
PMCT["PaymentMethodToggleResource<br/>POST /payment-methods/config/<method_code>/toggle"]
end
subgraph "Services"
FS["FareService<br/>calculate_estimate(), calculate_final()"]
PCS["PaymentConfigService<br/>get_methods_for_country(), update_configuration()"]
end
subgraph "Persistence"
TS["TransportSetting<br/>fare.tables, payment.methods"]
end
FR --> FS
FC --> FS
PMCA --> PCS
PMCO --> PCS
PMCD --> PCS
PMCT --> PCS
FS --> TS
PCS --> TS
```

**Diagram sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [fare_routes.py:145-222](file://app/transport/api/fare_routes.py#L145-L222)
- [payment_config_routes.py:32-149](file://app/transport/api/payment_config_routes.py#L32-L149)
- [payment_config_routes.py:152-288](file://app/transport/api/payment_config_routes.py#L152-L288)
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [payment_config.py:165-287](file://app/transport/services/payment_config.py#L165-L287)

**Section sources**
- [fare_routes.py:1-222](file://app/transport/api/fare_routes.py#L1-L222)
- [payment_config_routes.py:1-288](file://app/transport/api/payment_config_routes.py#L1-L288)
- [routes.py:259-267](file://app/transport/api/routes.py#L259-L267)

## Core Components
- Fare estimation endpoint returns a planning estimate using the canonical fare engine. It supports optional route resolution via coordinates or explicit distance input. The response includes currency, version, total, breakdown, inputs, and notes clarifying that final fares may differ due to trip facts and promotions.
- Fare configuration endpoint allows owners/delegated super admins to read and write governed fare tables with versioning and audit trail.
- Payment method configuration endpoints expose available methods per user context, allow admin reads/writes, and support toggling and defaults seeding.

Key responsibilities:
- FareService: single source of truth for fare math, table resolution, surge logic, minimum fare enforcement, and final fare computation.
- PaymentConfigService: manages enabled methods, country availability, default selection, and persistence via TransportSetting.

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [fare_service.py:31-29](file://app/transport/services/fare_service.py#L31-L29)
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [payment_config_routes.py:32-149](file://app/transport/api/payment_config_routes.py#L32-L149)
- [payment_config.py:165-287](file://app/transport/services/payment_config.py#L165-L287)

## Architecture Overview
The system separates planning estimates from final transaction amounts:
- Planning estimate uses configured fare tables and surge multipliers at a reference time.
- Final amount incorporates tolls, parking fees, promotion discounts, and enforces the active minimum fare.
- Payment methods are filtered by country and wallet eligibility; options include status labels for readiness.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant FareAPI as "FareEstimateResource"
participant Geo as "Road Distance Service"
participant Engine as "FareService.calculate_estimate"
participant Tables as "TransportSetting.fare.tables"
participant PayCfg as "PaymentConfigService"
participant PayAPI as "PaymentMethodsOptionsResource"
Client->>FareAPI : POST /api/transport/fare/estimate
alt Coordinates provided
FareAPI->>Geo : measure_road_route(pickup, dropoff)
Geo-->>FareAPI : {distance_km, duration_s}
else Explicit distance
FareAPI->>FareAPI : use estimated_distance_km
end
FareAPI->>Engine : calculate_estimate(service_type, vehicle_class, distance_km)
Engine->>Tables : resolve_tables(at=now)
Tables-->>Engine : {tables, version, effective_from}
Engine-->>FareAPI : {currency, version, total, breakdown, inputs}
FareAPI-->>Client : 200 OK + data
Client->>PayAPI : GET /api/transport/payment-methods/options?currency&amount&timing
PayAPI->>PayCfg : get_transport_payment_options(...)
PayCfg-->>PayAPI : methods[] with status
PayAPI-->>Client : 200 OK + data
```

**Diagram sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [payment_config_routes.py:152-193](file://app/transport/api/payment_config_routes.py#L152-L193)
- [payment_config.py:165-287](file://app/transport/services/payment_config.py#L165-L287)

## Detailed Component Analysis

### Fare Estimation Endpoint
- Method: POST
- URL: /api/transport/fare/estimate
- Authentication: Required (returns 401 if unauthenticated)
- Rate limiting: 30 requests per minute keyed by user context

Request schema:
- service_type: string, default "on_demand"
- vehicle_class: string, default "comfort"
- currency: string, ISO-3 code, validated against allowed currencies
- estimated_distance_km: number (optional)
- pickup_latitude, pickup_longitude, dropoff_latitude, dropoff_longitude: numbers (all four required when any is supplied)

Response schema:
- success: boolean
- data:
  - currency: string
  - currency_note: string explaining no FX conversion
  - version: integer (fare table version)
  - total: number
  - breakdown: object with base_fare, distance_charge, class_multiplier, surge_multiplier
  - inputs: object with service_type, vehicle_class, distance_km, surge_hour
  - distance_basis: "road_network" | "explicit_planning_input" | "planning_default"
  - duration_s: number (when route resolved)
  - duration_minutes: number (when route resolved)
  - route_provider: string (when route resolved)
  - default_distance_km: number
  - note: string clarifying planning vs final fare

Error responses:
- 401: Authentication required
- 400: Validation errors (missing coordinates, unknown currency, invalid estimate parameters)
- 503: Routing unavailable

Implementation highlights:
- If coordinates are provided, road routing provider resolves distance; explicit distance is ignored in this case.
- Currency is echoed but not converted; unknown codes are rejected.
- Estimate uses canonical fare engine with versioned tables and surge based on hour.

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)

### Fare Calculation Algorithm
Algorithm summary:
- Resolve effective fare tables at reference time (default now).
- Base fare selected by service_type; fallback to "on_demand".
- Distance charge = distance_km × distance_rate_per_km; negative distances fall back to default.
- Class multiplier applied by vehicle_class; fallback to default class.
- Surge multiplier determined by peak hours configuration.
- Total = (base_fare + distance_charge) × class_multiplier × surge_multiplier.
- Minimum fare enforced only on final amount, not on estimate.

```mermaid
flowchart TD
Start(["calculate_estimate"]) --> Resolve["resolve_tables(at)"]
Resolve --> Base["Select base_fare by service_type"]
Base --> Dist["Compute distance_charge = distance_km * rate"]
Dist --> Class["Select class_multiplier by vehicle_class"]
Class --> Surge["_surge_for_hour(hour)"]
Surge --> Subtotal["subtotal = base + distance_charge"]
Subtotal --> Total["total = subtotal * class_multiplier * surge_multiplier"]
Total --> Return(["Return {currency, version, inputs, breakdown, total}"])
```

**Diagram sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)

**Section sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)

### Fare Configuration Endpoint
- Methods: GET, PUT
- URL: /api/transport/fare/config
- Authentication: Required
- Authorization: Owner or delegated Super Admin role required; broad super_admin alone is insufficient without delegation

GET response:
- success: boolean
- data:
  - key: string
  - version: integer
  - effective_from: string (ISO-8601)
  - tables: object (base_fares, distance_rate_per_km, class_multipliers, minimum_fare, peak, currency)
  - history: array of {version, changed_at, changed_by}

PUT request:
- tables: object conforming to required keys and shapes
- effective_from: optional ISO-8601 timestamp for staging future versions

PUT response:
- success: boolean
- data: {version, effective_from}

Validation and governance:
- Shape validation ensures completeness and numeric constraints.
- Version increments automatically; history persisted via TransportSetting audit trail.
- Cache invalidation occurs on write.

**Section sources**
- [fare_routes.py:145-222](file://app/transport/api/fare_routes.py#L145-L222)
- [fare_service.py:91-158](file://app/transport/services/fare_service.py#L91-L158)
- [fare_service.py:215-287](file://app/transport/services/fare_service.py#L215-L287)
- [fare_service.py:289-355](file://app/transport/services/fare_service.py#L289-L355)

### Payment Method Configuration Endpoints
- GET /api/transport/payment-methods/config
  - Returns all configured methods; non-admins see only enabled methods
- PUT /api/transport/payment-methods/config
  - Requires super admin; updates methods array and persists via TransportSetting
- POST /api/transport/payment-methods/config/seed-defaults
  - Seeds default methods configuration
- GET /api/transport/payment-methods/available
  - Country-aware list of available methods for current user
- GET /api/transport/payment-methods/options?currency&amount&timing
  - Returns methods with Wallet-certified eligibility status (ready, needs_setup, needs_kyc, needs_pin, low_balance, unavailable)
- GET/PUT /api/transport/payment-methods/config/<method_code>
  - Read/update specific method configuration
- POST /api/transport/payment-methods/config/<method_code>/toggle
  - Enable/disable a method quickly

Request/response patterns:
- All writes require JSON body and super admin role where applicable.
- Responses include success flag, data payload, and error messages on failure.
- Country detection uses user profile or organization membership; defaults to app config.

**Section sources**
- [payment_config_routes.py:32-149](file://app/transport/api/payment_config_routes.py#L32-L149)
- [payment_config_routes.py:152-288](file://app/transport/api/payment_config_routes.py#L152-L288)
- [payment_config.py:165-287](file://app/transport/services/payment_config.py#L165-L287)
- [payment_config.py:301-371](file://app/transport/services/payment_config.py#L301-L371)

### Final Fare Computation
Final fare differs from estimate by including trip facts and promotions:
- Inputs: base_price, toll_fees, parking_fees, promotion_discount, minimum_fare (optional)
- Logic: final = base_price + toll_fees + parking_fees - promotion_discount; floored at minimum_fare
- Minimum fare resolution: uses active configured floor unless explicitly passed

Use cases:
- Apply known tolls/parking after trip completion
- Apply promo discounts at payment time
- Enforce minimum fare policy consistently

**Section sources**
- [fare_service.py:427-452](file://app/transport/services/fare_service.py#L427-L452)

### Practical Client Implementation Examples

#### Fare Quote Generation
- Call POST /api/transport/fare/estimate with service_type, vehicle_class, and either coordinates or estimated_distance_km.
- Use returned total and breakdown for UI display; store version and inputs for traceability.
- Note that final fare may change due to tolls, waiting/cancellation rules, and promotions.

Reference example path:
- See probe script usage for measuring route and issuing a fare quote token.

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [probe_booking_modes.py:38-68](file://scripts/probe_booking_modes.py#L38-L68)

#### Payment Flow Integration
- Retrieve available methods via GET /api/transport/payment-methods/available or options via GET /api/transport/payment-methods/options with currency, amount, and timing.
- Select a method based on status labels (ready, needs_setup, etc.).
- Proceed to payment gateway or internal wallet flow as indicated by method metadata.

**Section sources**
- [payment_config_routes.py:122-193](file://app/transport/api/payment_config_routes.py#L122-L193)
- [payment_config.py:198-230](file://app/transport/services/payment_config.py#L198-L230)

#### Receipt Generation
- After payment, compute final amount using calculate_final with authoritative trip facts.
- Include version, inputs, breakdown, and final total in receipts for auditability.

**Section sources**
- [fare_service.py:427-452](file://app/transport/services/fare_service.py#L427-L452)

## Dependency Analysis
Component relationships:
- FareEstimateResource depends on FareService.calculate_estimate and optionally on road distance service for route resolution.
- FareConfigResource depends on FareService.read_configuration and update_fare_tables.
- Payment configuration resources depend on PaymentConfigService for CRUD operations and country-aware filtering.
- Persistence layer uses TransportSetting for both fare tables and payment methods configuration.

```mermaid
graph LR
FE["FareEstimateResource"] --> FS["FareService"]
FC["FareConfigResource"] --> FS
PMCA["PaymentMethodsAvailableResource"] --> PCS["PaymentConfigService"]
PMCO["PaymentMethodsOptionsResource"] --> PCS
PMCD["PaymentMethodDetailResource"] --> PCS
PMCT["PaymentMethodToggleResource"] --> PCS
FS --> TS["TransportSetting"]
PCS --> TS
```

**Diagram sources**
- [fare_routes.py:30-222](file://app/transport/api/fare_routes.py#L30-L222)
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [payment_config.py:165-287](file://app/transport/services/payment_config.py#L165-L287)

**Section sources**
- [routes.py:259-267](file://app/transport/api/routes.py#L259-L267)

## Performance Considerations
- Fare estimation is rate-limited to protect backend services.
- Table resolution caches effective tables and version; writes invalidate cache.
- Payment method configuration uses an in-process cache with forced reload capability.
- Avoid excessive coordinate-based route calls; prefer planning defaults when appropriate for UI previews.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- 401 Authentication required: Ensure valid session/token; endpoint performs manual auth check.
- 400 Validation errors:
  - Missing coordinates: Provide all four coordinate fields when any is present.
  - Unknown currency: Use a supported ISO-3 code.
  - Invalid estimate parameters: Check service_type, vehicle_class, and distance values.
- 503 Routing unavailable: External routing provider may be down; retry or fall back to planning defaults.
- Configuration write failures: Verify owner/delegated super admin role and tables shape; check audit logs.

Operational tips:
- Log warnings for rejected estimates and configuration reads/writes.
- Use version and effective_from fields to diagnose pricing discrepancies.
- For payment method issues, verify country detection and wallet existence for currency-specific methods.

**Section sources**
- [fare_routes.py:30-142](file://app/transport/api/fare_routes.py#L30-L142)
- [fare_routes.py:145-222](file://app/transport/api/fare_routes.py#L145-L222)
- [payment_config_routes.py:32-288](file://app/transport/api/payment_config_routes.py#L32-L288)

## Conclusion
The Payment & Fare API provides a robust, auditable foundation for transport pricing and payments:
- A canonical fare engine ensures consistency between planning estimates and final transactions.
- Governed fare tables support versioning, audit trails, and staged rollouts.
- Payment method configuration is country-aware and integrates with wallet eligibility checks.
- Clients should treat estimates as planning figures and compute final amounts with trip facts and promotions.

[No sources needed since this section summarizes without analyzing specific files]

## Appendices

### Security and PCI Compliance Guidance
- Enforce authentication on all endpoints; avoid exposing sensitive payloads in logs.
- Do not handle raw card data in your application; rely on certified gateways and wallets.
- Validate all inputs server-side; reject unknown currencies and malformed configurations.
- Maintain audit trails for configuration changes and financial events.
- Reconcile transactions regularly using versioned fare data and final amounts.

[No sources needed since this section provides general guidance]