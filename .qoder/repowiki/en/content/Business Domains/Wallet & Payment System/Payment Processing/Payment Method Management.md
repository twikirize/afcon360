# Payment Method Management

<cite>
**Referenced Files in This Document**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [payment_service.py](file://app/events/payment_service.py)
- [reservation_policy_evaluator.py](file://app/transport/services/reservation_policy_evaluator.py)
- [test_payment_identity.py](file://tests/wallet/test_payment_identity.py)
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
This document explains how payment methods are stored, validated, and managed across the platform. It covers registration workflows for cards, bank accounts, mobile money numbers, and digital wallets; identity verification processes such as phone number normalization and verification; lifecycle management including activation, deactivation, removal, and replacement; provider-specific validation rules and country restrictions; discovery and recommendation of available methods; and fallback strategies when primary methods fail. The wallet module is the single owner of payment definitions and financial operations, while domain modules (accommodation, events, transport) consume wallet services and store only thin references to canonical transactions.

## Project Structure
Payment method management spans several modules:
- Wallet module owns configuration, identities, and transactional ledger.
- Events and accommodation modules consume wallet services and expose per-event or property-level preferences.
- Transport module enforces policy gates around payment timing and method selection.

```mermaid
graph TB
subgraph "Wallet Module"
PMC["PaymentMethodConfig"]
PI["PaymentIdentityModel"]
WSV["WalletService"]
CE["ComplianceEngine"]
end
subgraph "Events Module"
EPS["EventPaymentService"]
end
subgraph "Accommodation Module"
POS["PaymentOptionService"]
PPS["PaymentPolicyService"]
end
subgraph "Transport Module"
RPE["ReservationPolicyEvaluator"]
end
PMC --> WSV
PI --> WSV
CE --> WSV
EPS --> PMC
POS --> PMC
PPS --> PMC
RPE --> WSV
```

**Diagram sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [payment_service.py](file://app/events/payment_service.py)

**Section sources**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Core Components
- PaymentMethodConfig: Global registry of payment methods with provider details, currency support, fees, limits, sandbox/production URLs, and marketplace collection flags.
- EventPaymentPreference: Per-event acceptance of global methods and preferred currency settings.
- PaymentIdentityModel and PaymentIdentityService: Canonical addressable identities (phone, email, AFCON360 ID, merchant code), normalization, registration, and recipient resolution.
- WalletService: Discovery and status evaluation of user-available payment methods, including KYC, PIN, balance checks, and provider mapping.
- ComplianceEngine: Country-specific compliance requirements and restricted/high-risk country handling.

Key responsibilities:
- Store and validate payment method configurations.
- Normalize and register payment identities.
- Discover available methods per user, currency, and settlement timing.
- Enforce compliance and country restrictions.
- Provide recommendation-ready method lists with status messages and onboarding URLs.

**Section sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)

## Architecture Overview
The system uses a centralized payment configuration and identity model, with domain modules delegating payment processing to wallet services.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Events as "EventPaymentService"
participant Wallet as "WalletService"
participant Config as "PaymentMethodConfig"
participant Identity as "PaymentIdentityService"
participant Ledger as "TransactionModel/Ledger"
Client->>Events : Request available methods
Events->>Config : Query enabled+active methods
Config-->>Events : Methods list
Events->>Wallet : Evaluate user eligibility (KYC, PIN, balance)
Wallet->>Identity : Resolve normalized identity if needed
Identity-->>Wallet : Verified identity + masked display
Wallet-->>Events : Ranked methods with status
Events-->>Client : Available methods + recommendations
Client->>Events : Submit payment
Events->>Wallet : Process via selected method
Wallet->>Ledger : Create immutable transaction
Ledger-->>Wallet : Transaction confirmed
Wallet-->>Events : Success
Events-->>Client : Confirmation
```

**Diagram sources**
- [payment_service.py](file://app/events/payment_service.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)

## Detailed Component Analysis

### Payment Method Configuration and Discovery
- PaymentMethodConfig defines method_id, display_name, method_type, provider_name, country_code, supported_currencies, min/max amounts, fees, and marketplace_collection_implemented.
- get_available_methods filters by enabled and active, optionally by currency.
- initialize_defaults seeds common methods (wallet, cash, mobile money variants).
- WalletService.get_user_payment_method_status evaluates per-user availability based on KYC, PIN, wallet account status, and balance, returning status messages and onboarding URLs.

```mermaid
flowchart TD
Start(["Discover Methods"]) --> LoadConfigs["Load enabled+active PaymentMethodConfig"]
LoadConfigs --> FilterCurrency{"Filter by currency?"}
FilterCurrency --> |Yes| ByCurrency["Keep methods supporting currency"]
FilterCurrency --> |No| AllMethods["Use all methods"]
ByCurrency --> UserChecks["Check user KYC, PIN, wallet account, balance"]
AllMethods --> UserChecks
UserChecks --> StatusMap["Map method_id to provider and status"]
StatusMap --> Results["Return ranked results with status_message and onboarding_url"]
```

**Diagram sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

**Section sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

### Identity Registration and Verification
- PaymentIdentityModel stores normalized values for PHONE, EMAIL, AFCON360_ID, MERCHANT_CODE with ownership and verification state.
- PaymentIdentityService normalizes inputs, registers idempotently, and sets verified flags.
- resolve_payment_recipient resolves a raw identifier to a trusted recipient representation without exposing sensitive data.

```mermaid
classDiagram
class PaymentIdentityModel {
+string identity_type
+string identity_value
+string normalized_value
+string owner_type
+BigInteger owner_id
+BigInteger organisation_id
+UUID account_id
+boolean is_verified
+boolean is_primary
+boolean is_active
}
class PaymentIdentityService {
+register(identity_type, raw_value, owner_type, owner_id, account_id, is_verified, is_primary)
+set_verified(identity_id, verified)
}
PaymentIdentityService --> PaymentIdentityModel : "creates/updates"
```

**Diagram sources**
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)

**Section sources**
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)
- [test_payment_identity.py](file://tests/wallet/test_payment_identity.py)

### Card, Bank Account, Mobile Money, and Digital Wallet Workflows
- Cards and bank transfers:
  - Card payments are advertised but placeholders exist; saved card detection uses PaymentIdentity with provider metadata.
  - Bank transfer is modeled as a method type in configuration and can be surfaced through gateway integrations.
- Mobile money:
  - Provider mapping includes MTN, Airtel, Safaricom per country; requires_phone is true for mobile money defaults.
  - WalletService maps method_id to provider and returns status for setup or readiness.
- Digital wallet:
  - Wallet method supports multiple currencies, no fee, and requires KYC and optional PIN.

Recommendation logic:
- WalletService computes status per method: needs_setup, needs_kyc, needs_pin, low_balance, ready, unavailable.
- Cash is marked default for certain contexts; wallet is recommended when eligible.

Fallback strategy:
- If primary method is unavailable due to KYC/PIN/balance, WalletService provides onboarding URLs to guide users.
- For mobile money and card providers, missing saved instruments lead to setup flows.

**Section sources**
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)

### Identity Verification Processes
- Phone normalization converts various formats to E.164 Uganda form and detects identity types from raw strings.
- Email normalization lowercases and strips whitespace.
- AFCON360 ID and merchant codes are uppercased and trimmed.
- Verification state is tracked via is_verified; set_verified updates records.

```mermaid
flowchart TD
Input["Raw Identifier"] --> Detect["Detect identity type"]
Detect --> Normalize["Normalize value"]
Normalize --> Register["Register or update identity"]
Register --> Verify["Set verified flag"]
Verify --> Resolve["Resolve recipient safely"]
```

**Diagram sources**
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)

**Section sources**
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)

### Lifecycle Management: Activation, Deactivation, Removal, Replacement
- Activation/deactivation:
  - PaymentMethodConfig has is_enabled and is_active flags; get_available_methods filters both.
  - Marketplace collection flag controls visibility in marketplace modules.
- Removal/replacement:
  - Idempotent registration allows updating existing identities without duplication.
  - Replacing a primary identity involves setting is_primary on the new record.

Operational notes:
- Admins enable/disable methods globally; properties/events can restrict accepted methods.
- Default seeding ensures baseline methods exist; mobile money entries are disabled by default and require phone.

**Section sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity_service.py](file://app/wallet/services/payment_identity_service.py)

### Provider-Specific Validation Rules, Country Restrictions, and Compliance
- Provider rules:
  - Supported currencies, min/max amounts, and transaction fees are defined per method.
  - allowed_timings control when a method can settle (e.g., pay_now, deposit, pay_on_completion).
- Country restrictions:
  - ComplianceEngine defines KYC requirements per country and maintains restricted/high-risk country lists.
  - Transactions from restricted countries are blocked; high-risk countries trigger elevated scrutiny.
- Compliance checks:
  - Missing KYC fields (BVN, NIN, national ID, etc.) produce required actions and risk levels.

```mermaid
flowchart TD
Start(["Compliance Check"]) --> LoadUser["Load user"]
LoadUser --> CountryCheck{"Country restricted?"}
CountryCheck --> |Yes| Block["Block transaction"]
CountryCheck --> |No| Requirements["Load country requirements"]
Requirements --> ValidateFields["Validate KYC fields and limits"]
ValidateFields --> Result["Return ComplianceResult with actions"]
```

**Diagram sources**
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)

**Section sources**
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)

### Payment Method Discovery and Recommendation Algorithms
- Discovery:
  - WalletService queries enabled+active PaymentMethodConfig, filters by currency, and evaluates user eligibility.
  - Returns structured results with code, label, status, status_message, category, is_default, onboarding_url, and balance where applicable.
- Recommendation:
  - Cash is default in offline contexts; wallet is recommended when KYC and PIN are satisfied and balance suffices.
  - Mobile money and card methods surface setup flows if not configured.

**Section sources**
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [payment_method.py](file://app/wallet/models/payment_method.py)

### Fallback Strategies When Primary Methods Fail
- If wallet is inactive or insufficient balance, WalletService returns low_balance or needs_setup with onboarding URLs.
- If KYC is incomplete, status indicates needs_kyc with guidance URL.
- If PIN is missing, status indicates needs_pin with settings URL.
- For mobile money and card, missing saved instruments result in setup flows; otherwise ready.

**Section sources**
- [wallet_service.py](file://app/wallet/services/wallet_service.py)

## Dependency Analysis
- Domain modules depend on wallet services for method discovery and payment processing.
- PaymentMethodConfig is consumed by events, accommodation, and admin modules.
- PaymentIdentityService underpins recipient resolution used by transfers and payment flows.
- ComplianceEngine integrates into wallet service decisions to enforce country and KYC policies.

```mermaid
graph LR
PMC["PaymentMethodConfig"] --> EPS["EventPaymentService"]
PMC --> POS["PaymentOptionService"]
PMC --> RPE["ReservationPolicyEvaluator"]
PI["PaymentIdentityModel"] --> WSV["WalletService"]
WSV --> CE["ComplianceEngine"]
```

**Diagram sources**
- [payment_method.py](file://app/wallet/models/payment_method.py)
- [payment_identity.py](file://app/wallet/models/payment_identity.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [compliance_engine.py](file://app/wallet/services/compliance_engine.py)
- [payment_service.py](file://app/events/payment_service.py)
- [reservation_policy_evaluator.py](file://app/transport/services/reservation_policy_evaluator.py)

**Section sources**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Performance Considerations
- Balance derivation:
  - Wallet balances are derived from ledger entries rather than stored, ensuring consistency at the cost of computation during queries.
- Filtering and sorting:
  - Method discovery filters by enabled/active and currency, then sorts by default and label; keep datasets small by leveraging indexes on method_id and currency support.
- Normalization:
  - Identity normalization is lightweight regex-based; ensure input validation before normalization to avoid unnecessary work.
- Compliance checks:
  - Country requirement lookups should be cached where appropriate to reduce repeated DB reads.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Card payments not processing:
  - Placeholders exist; integrate real card processors and ensure PCI DSS compliance.
- Mobile money sandbox URLs hardcoded:
  - Replace with configurable endpoints and verify connectivity tests.
- Webhook replay protection:
  - Implement timestamp/nonce validation beyond signature verification.
- Placeholder wallet service in accommodation:
  - Integrate real WalletService calls instead of always succeeding.

Operational checks:
- Verify PaymentMethodConfig.is_enabled and is_active for desired methods.
- Ensure user KYC and PIN states align with method requirements.
- Confirm supported_currencies match event or booking currency.

**Section sources**
- [PAYMENT_ARCHITECTURE.md](file://app/wallet/PAYMENT_ARCHITECTURE.md)

## Conclusion
Payment method management centers on a robust configuration model, normalized identity handling, and a wallet-driven discovery and recommendation engine. Provider-specific rules and country compliance are enforced centrally, while domain modules consume these capabilities through thin references to canonical transactions. Current gaps include placeholder integrations for cards and invoices, webhook replay protection, and full real-world gateway wiring. Addressing these will complete the end-to-end payment lifecycle and strengthen security and compliance posture.