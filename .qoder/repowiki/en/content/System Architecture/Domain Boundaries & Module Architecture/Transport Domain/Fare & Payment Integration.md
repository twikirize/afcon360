# Fare & Payment Integration

<cite>
**Referenced Files in This Document**
- [fare_service.py](file://app/transport/services/fare_service.py)
- [booking_service.py](file://app/transport/services/booking_service.py)
- [promotion_service.py](file://app/transport/services/promotion_service.py)
- [currency_presentation_service.py](file://app/transport/services/currency_presentation_service.py)
- [display_fx_service.py](file://app/wallet/services/display_fx_service.py)
- [marketplace_invoice_service.py](file://app/wallet/services/marketplace_invoice_service.py)
- [test_transport_fare_engine.py](file://tests/test_transport_fare_engine.py)
- [test_currency_presentation_service.py](file://tests/transport/test_currency_presentation_service.py)
- [test_display_fx_service.py](file://tests/wallet/test_display_fx_service.py)
- [test_wallet_invoice_boundary.py](file://tests/transport/test_wallet_invoice_boundary.py)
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
This document explains the Fare and Payment integration for ride services, focusing on pricing engines, fare calculation, payment coordination with the Wallet system, and multi-currency presentation. It covers:
- The canonical fare engine that computes estimates and final fares using distance, time (surge), vehicle class, and dynamic pricing factors.
- The fare quote flow that returns upfront estimates and breakdowns to passengers.
- The payment service that coordinates settlement through Wallet escrow and method validation.
- The currency presentation layer that provides localized display amounts without altering signed amounts.
- Surge pricing, promotional discounts, and fare adjustment mechanisms.
- Examples of fare calculation, quote generation, payment processing, and currency conversion operations.

## Project Structure
The relevant code is split across Transport and Wallet modules:
- Transport module owns the canonical fare math, booking creation, promotions, and driver-facing currency enrichment.
- Wallet module owns marketplace invoice settlement, payment method configuration, escrow resolution, and indicative FX presentation.

```mermaid
graph TB
subgraph "Transport"
FS["Fare Service<br/>calculate_estimate / calculate_final"]
BS["Booking Service<br/>create booking, select method"]
PS["Promotion Service<br/>apply promo codes"]
CPS["Currency Presentation Service<br/>enrich offers"]
end
subgraph "Wallet"
MIS["Marketplace Invoice Service<br/>settlement, receipts"]
DFS["Display FX Service<br/>indicative conversion"]
end
FS --> BS
PS --> BS
BS --> MIS
CPS --> DFS
MIS --> DFS
```

**Diagram sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [currency_presentation_service.py:15-92](file://app/transport/services/currency_presentation_service.py#L15-L92)
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)

**Section sources**
- [fare_service.py:1-473](file://app/transport/services/fare_service.py#L1-L473)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [currency_presentation_service.py:1-92](file://app/transport/services/currency_presentation_service.py#L1-L92)
- [display_fx_service.py:1-200](file://app/wallet/services/display_fx_service.py#L1-L200)
- [marketplace_invoice_service.py:1-200](file://app/wallet/services/marketplace_invoice_service.py#L1-L200)

## Core Components
- Fare Service: Canonical engine for estimate and final fare computation, surge rules, table versioning, and minimum-fare enforcement.
- Booking Service: Orchestrates booking creation, selects eligible payment methods, records applied surge, and integrates with Wallet settlement.
- Promotion Service: Validates and applies promo codes, accumulates discount metadata, and relies on the fare engine to recompute final price.
- Currency Presentation Service: Enriches driver offers with operating-market display currency using indicative FX.
- Display FX Service: Provides approximate home-currency equivalents from a provider, with caching and safe fallbacks.
- Marketplace Invoice Service: Validates payment methods, resolves escrow, performs settlement, and verifies canonical transactions.

**Section sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [currency_presentation_service.py:15-92](file://app/transport/services/currency_presentation_service.py#L15-L92)
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)

## Architecture Overview
The fare and payment architecture separates concerns:
- Pricing is centralized in the fare engine; all estimate and final calculations go through it.
- Booking orchestration ties together estimate, promotion, payment method eligibility, and settlement intent.
- Settlement is performed by the Wallet marketplace invoice service against configured payment methods and escrow accounts.
- Currency presentation is strictly display-only and never changes signed amounts or settlement values.

```mermaid
sequenceDiagram
participant Passenger as "Passenger App"
participant Transport as "Transport API"
participant Fare as "Fare Service"
participant Promo as "Promotion Service"
participant Book as "Booking Service"
participant Wallet as "Marketplace Invoice Service"
participant FX as "Display FX Service"
Passenger->>Transport : Request fare quote
Transport->>Fare : calculate_estimate(service_type, vehicle_class, distance_km, at)
Fare-->>Transport : {total, breakdown, currency, version}
Transport-->>Passenger : Quote with breakdown
Passenger->>Transport : Create booking with selected method
Transport->>Book : create_booking(...)
Book->>Fare : calculate_final(base_price, tolls, parking, promo_discount)
Book->>Promo : validate_and_apply_promo(booking)
Promo-->>Book : updated promotion_discount + metadata
Book->>Wallet : settle_after_completion(invoice_id, amount, currency, ...)
Wallet->>Wallet : validate method config, resolve escrow
Wallet-->>Book : settlement result
Transport-->>Passenger : Booking confirmed + receipt reference
Note over FX : Indicative display only; not used for settlement
```

**Diagram sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)

## Detailed Component Analysis

### Fare Engine: Estimate and Final Calculation
The fare engine is the single source of truth for pricing. It:
- Resolves operator-managed fare tables with versioning and effective timestamps.
- Computes base fare plus distance charge, applies vehicle class multiplier, then surge multiplier.
- Returns an explainable breakdown including inputs, multipliers, and total.
- Enforces a minimum fare floor on final prices.

Key behaviors:
- Surge uses server-local clock hour ranges defined in tables.
- Distance defaults are caller-supplied; the engine does not invent distance.
- Currency is attached by callers; the engine remains currency-agnostic.

```mermaid
flowchart TD
Start(["calculate_estimate"]) --> Resolve["Resolve fare tables at time 'at'"]
Resolve --> BaseLookup["Lookup base fare by service_type"]
BaseLookup --> Distance["Parse distance_km (default if missing/negative)"]
Distance --> ClassLookup["Lookup class multiplier by vehicle_class"]
ClassLookup --> Surge["_surge_for_hour(ref.hour, tables)"]
Surge --> Compute["subtotal = base + distance_charge<br/>total = subtotal * class_multiplier * surge"]
Compute --> Return["Return total, breakdown, inputs, currency, version"]
```

**Diagram sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)

Examples:
- Off-peak estimate: base + distance charge × class multiplier × off-peak surge.
- Peak estimate: same formula with peak surge multiplier recorded.
- Final fare: base + tolls + parking − promo discount, floored at minimum fare.

**Section sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [test_transport_fare_engine.py:28-63](file://tests/test_transport_fare_engine.py#L28-L63)

### Surge Pricing Algorithm
Surge is determined by the hour within configured peak windows. If no window matches, off-peak applies.

```mermaid
flowchart TD
S(["_surge_for_hour(hour, tables)"]) --> CheckPeak{"hour in any peak range?"}
CheckPeak --> |Yes| ApplyPeak["Return peak.multiplier"]
CheckPeak --> |No| ApplyOff["Return OFFPEAK_MULTIPLIER"]
```

**Diagram sources**
- [fare_service.py:358-368](file://app/transport/services/fare_service.py#L358-L368)

Operational notes:
- Surge is recorded at booking creation so estimates remain explainable.
- Timezone basis is preserved verbatim; changing it affects live prices.

**Section sources**
- [fare_service.py:358-368](file://app/transport/services/fare_service.py#L358-L368)
- [booking_service.py:686-692](file://app/transport/services/booking_service.py#L686-L692)

### Promotional Discount Application
Promotions are validated and accumulated into booking metadata. The fare engine recomputes final price from components, avoiding double application.

```mermaid
flowchart TD
PStart(["apply_promo_code"]) --> Validate["Validate promo code and eligibility"]
Validate --> CalcDiscount["Compute discount_amount"]
CalcDiscount --> Accumulate["Accumulate promotion_discount + metadata"]
Accumulate --> Recompute["Do NOT adjust final_price here<br/>Fare engine recomputes on next call"]
Recompute --> Commit["Persist and record metrics"]
```

**Diagram sources**
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)

Best practice:
- Always rely on `calculate_final` to derive `final_price` after updating `promotion_discount`.

**Section sources**
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)

### Payment Processing Coordination with Wallet
The booking service validates eligible payment methods and delegates settlement to the Wallet marketplace invoice service. Settlement requires:
- Enabled and active payment method with marketplace collection implemented.
- Currency support and allowed settlement timing.
- Amount within configured limits.
- A valid Transport escrow account for the currency.

```mermaid
sequenceDiagram
participant Book as "Booking Service"
participant Method as "PaymentMethodConfig"
participant Escrow as "Escrow Account"
participant Wallet as "Marketplace Invoice Service"
Book->>Method : Validate enabled, active, supports currency, timing, limits
Method-->>Book : Config OK
Book->>Escrow : Resolve platform escrow for currency
Escrow-->>Book : Escrow account
Book->>Wallet : settle_after_completion(invoice_id, amount, currency, request_id)
Wallet->>Wallet : Verify canonical transaction, payer, invoice, escrow
Wallet-->>Book : Settlement status + transaction_id
```

**Diagram sources**
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)
- [test_wallet_invoice_boundary.py:633-666](file://tests/transport/test_wallet_invoice_boundary.py#L633-L666)

Settlement verification ensures:
- Transaction status is completed and type is transfer.
- Amount and currency match the invoice.
- Payer and recipient correspond to invoice and escrow.
- Metadata includes marketplace invoice ID and escrow account ID.

**Section sources**
- [marketplace_invoice_service.py:693-717](file://app/wallet/services/marketplace_invoice_service.py#L693-L717)
- [test_wallet_invoice_boundary.py:633-666](file://tests/transport/test_wallet_invoice_boundary.py#L633-L666)

### Currency Presentation Service
Driver-facing offers are enriched with an indicative display amount based on the driver’s operating country. If no operating country is set, the original fare currency is retained. Conversion failures do not drop the offer.

```mermaid
flowchart TD
CStart(["enrich_driver_offers_with_operating_currency"]) --> ResolveCountry["Resolve operating_country_code"]
ResolveCountry --> LookupCurrency["home_currency_for_country(code)"]
LookupCurrency --> BuildDisplay["build_display_amount(amount, base_currency, preferred_currency)"]
BuildDisplay --> Enrich["Add display fields and labels"]
Enrich --> CEnd(["Return enriched offers"])
```

**Diagram sources**
- [currency_presentation_service.py:15-92](file://app/transport/services/currency_presentation_service.py#L15-L92)
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)

Important constraints:
- Display conversion is purely presentational; it never rewrites signed fare, request amount, Wallet invoice, earnings, or settlement.
- Missing/stale FX falls back to the original fare currency.

**Section sources**
- [currency_presentation_service.py:15-92](file://app/transport/services/currency_presentation_service.py#L15-L92)
- [test_currency_presentation_service.py:1-103](file://tests/transport/test_currency_presentation_service.py#L1-L103)

### Display FX Service
Provides indicative exchange rates from a provider with caching, freshness checks, and negative caching on failure. It rounds according to ISO 4217 minor-unit precision per currency.

```mermaid
flowchart TD
DStart(["build_display_amount"]) --> FetchRate["get_display_rate(base, preferred)"]
FetchRate --> Provider{"Provider available?"}
Provider --> |Yes| Convert["Convert and round by currency precision"]
Provider --> |No| Fallback["Return base amount and currency"]
Convert --> DEnd(["Return display fields"])
Fallback --> DEnd
```

**Diagram sources**
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)

Behavioral guarantees:
- Never used for settlement; invoices retain original denomination.
- Negative cache avoids repeated provider failures during batch conversions.

**Section sources**
- [display_fx_service.py:1-200](file://app/wallet/services/display_fx_service.py#L1-L200)
- [test_display_fx_service.py:103-142](file://tests/wallet/test_display_fx_service.py#L103-L142)

## Dependency Analysis
- Fare Service depends on operator-managed fare tables stored via TransportSetting and falls back to audited defaults.
- Booking Service composes fare estimation, promotion application, and payment method selection before invoking Wallet settlement.
- Promotion Service updates booking metadata and relies on the fare engine for final price derivation.
- Currency Presentation Service depends on home currency resolution and Display FX Service for indicative conversion.
- Display FX Service depends on an external provider endpoint and caches results safely.
- Marketplace Invoice Service validates payment method configuration, resolves escrow, and verifies canonical transactions.

```mermaid
graph LR
FS["Fare Service"] --> BS["Booking Service"]
PS["Promotion Service"] --> BS
BS --> MIS["Marketplace Invoice Service"]
CPS["Currency Presentation Service"] --> DFS["Display FX Service"]
MIS --> DFS
```

**Diagram sources**
- [fare_service.py:371-452](file://app/transport/services/fare_service.py#L371-L452)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [currency_presentation_service.py:15-92](file://app/transport/services/currency_presentation_service.py#L15-L92)
- [display_fx_service.py:169-200](file://app/wallet/services/display_fx_service.py#L169-L200)
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)

**Section sources**
- [fare_service.py:1-473](file://app/transport/services/fare_service.py#L1-L473)
- [booking_service.py:663-692](file://app/transport/services/booking_service.py#L663-L692)
- [promotion_service.py:248-280](file://app/transport/services/promotion_service.py#L248-L280)
- [currency_presentation_service.py:1-92](file://app/transport/services/currency_presentation_service.py#L1-L92)
- [display_fx_service.py:1-200](file://app/wallet/services/display_fx_service.py#L1-L200)
- [marketplace_invoice_service.py:1-200](file://app/wallet/services/marketplace_invoice_service.py#L1-L200)

## Performance Considerations
- Fare table resolution reads configuration once per call path; ensure TransportSetting queries are efficient and avoid heavy history scans in hot paths.
- Display FX uses process-level caching with short TTLs and negative caching to reduce provider calls during batch quote responses.
- Surge calculation is O(1) relative to configured peak windows; keep peak definitions concise.
- Avoid redundant recomputation: apply promotions once and let the fare engine derive final price.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Preview endpoint returns 401: Ensure the client is authenticated before requesting fare estimates.
- Quote breakdown missing fields: Confirm service_type and vehicle_class keys exist in resolved fare tables; unknown keys fall back to defaults.
- Surge mismatch between preview and final: Record surge_multiplier at booking creation and use the same engine for final calculation.
- Payment method unavailable: Verify method is enabled, active, supports currency, allows settlement timing, and amount is within configured limits.
- Escrow unavailable: Ensure a platform escrow account exists for the currency and service type.
- Display conversion shows base currency: FX provider may be unavailable or stale; this is expected fallback behavior.

**Section sources**
- [test_transport_fare_engine.py:188-213](file://tests/test_transport_fare_engine.py#L188-L213)
- [marketplace_invoice_service.py:170-188](file://app/wallet/services/marketplace_invoice_service.py#L170-L188)
- [display_fx_service.py:124-136](file://app/wallet/services/display_fx_service.py#L124-L136)

## Conclusion
The Fare and Payment integration centralizes pricing in a canonical engine, enforces consistent surge and minimum-fare rules, and coordinates settlement through Wallet escrow with strict method validation. Currency presentation remains strictly indicative, preserving signed amounts while offering localized display. Following these patterns ensures predictable pricing, auditability, and robust settlement flows.