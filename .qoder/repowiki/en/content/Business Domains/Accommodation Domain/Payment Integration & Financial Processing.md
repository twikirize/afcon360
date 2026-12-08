# Payment Integration & Financial Processing

<cite>
**Referenced Files in This Document**
- [payment_option_service.py](file://app/accommodation/services/payment_option_service.py)
- [payment_policy_service.py](file://app/accommodation/services/payment_policy_service.py)
- [booking_payment.py](file://app/accommodation/models/booking_payment.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [mobile_money.py](file://app/wallet/payments/mobile_money.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [marketplace_service.py](file://app/accommodation/services/marketplace_service.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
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
This document explains the payment integration and financial processing for accommodation bookings. It covers how payment methods are discovered and validated, how deposits and final payments are calculated based on cancellation policies, how booking payments are tracked and reconciled with the wallet system, and how refunds are processed including partial refunds and penalties. It also documents security measures, PCI considerations, fraud prevention, webhook handling, and error recovery procedures.

## Project Structure
The payment functionality spans several modules:
- Accommodation services define policy-driven options and method availability.
- Wallet integrations handle external providers (e.g., mobile money) and internal ledger operations.
- Models capture booking-level payment state and link to canonical wallet transactions.

```mermaid
graph TB
subgraph "Accommodation"
POS["PaymentOptionService"]
PPS["PaymentPolicyService"]
BPay["AccommodationBookingPayment"]
Booking["AccommodationBooking"]
end
subgraph "Wallet"
WSvc["WalletService"]
MM["MobileMoneyService"]
end
subgraph "External Providers"
MTN["MTN Uganda"]
AIRTEL["Airtel Uganda"]
SAFARICOM["Safaricom M-PESA"]
MTN_NG["MTN Nigeria"]
AIRTEL_NG["Airtel Nigeria"]
end
POS --> PPS
PPS --> Booking
BPay --> Booking
Booking --> WSvc
WSvc --> MM
MM --> MTN
MM --> AIRTEL
MM --> SAFARICOM
MM --> MTN_NG
MM --> AIRTEL_NG
```

**Diagram sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)
- [booking.py:107-343](file://app/accommodation/models/booking.py#L107-L343)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [wallet_service.py:1885-2035](file://app/wallet/services/wallet_service.py#L1885-L2035)

**Section sources**
- [payment_option_service.py:1-67](file://app/accommodation/services/payment_option_service.py#L1-L67)
- [payment_policy_service.py:1-155](file://app/accommodation/services/payment_policy_service.py#L1-L155)
- [booking_payment.py:1-92](file://app/accommodation/models/booking_payment.py#L1-L92)
- [booking.py:1-800](file://app/accommodation/models/booking.py#L1-L800)
- [mobile_money.py:1-714](file://app/wallet/payments/mobile_money.py#L1-L714)
- [wallet_service.py:1885-2035](file://app/wallet/services/wallet_service.py#L1885-L2035)

## Core Components
- PaymentOptionService: Provides available payment methods for a given currency, maps method types to icons, and checks availability.
- PaymentPolicyService: Retrieves property-specific policies, computes allowed timings, deposit percentages, and enforces platform overrides.
- AccommodationBookingPayment: Thin index linking a booking to its canonical wallet transaction, caching status and reference for fast queries.
- AccommodationBooking: Holds payment timing, amounts, statuses, and policy snapshots; calculates cancellation quotes and integrates with refund workflows.
- MobileMoneyService: Integrates with African mobile money operators, manages audit trails, provider calls, and webhooks for crediting wallets.
- WalletService: Central ledger service used by mobile money flows and other integrations to perform deposits and balance checks.

**Section sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)
- [booking.py:107-343](file://app/accommodation/models/booking.py#L107-L343)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [wallet_service.py:1885-2035](file://app/wallet/services/wallet_service.py#L1885-L2035)

## Architecture Overview
The payment architecture separates concerns between discovery/validation (option and policy services), booking state and policy snapshots, and execution via the wallet system and external providers.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant POS as "PaymentOptionService"
participant PPS as "PaymentPolicyService"
participant Booking as "AccommodationBooking"
participant WSvc as "WalletService"
participant MM as "MobileMoneyService"
participant Provider as "Mobile Money Provider"
Client->>POS : Get available methods (currency)
POS-->>Client : Methods list
Client->>PPS : Get allowed options (property_id, amount)
PPS-->>Client : Options (timings, deposit %, methods)
Client->>Booking : Create booking (policy snapshot)
Booking-->>Client : Booking created
Client->>MM : Initiate deposit (user_id, amount, phone)
MM->>Provider : Send push request
Provider-->>MM : Pending confirmation
MM-->>Client : Status pending
Provider-->>MM : Webhook (success/failure)
MM->>WSvc : Deposit to wallet (system-initiated)
WSvc-->>MM : Success/Failure
MM-->>Client : Confirmation result
```

**Diagram sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)
- [wallet_service.py:1885-2035](file://app/wallet/services/wallet_service.py#L1885-L2035)

## Detailed Component Analysis

### PaymentOptionService
Responsibilities:
- Query configured payment methods for a currency.
- Return structured method metadata including fees, limits, and icons.
- Provide quick availability checks per method and globally.

Key behaviors:
- Aggregates method configs into a normalized list.
- Maps method_type to icon names for UI rendering.
- Validates method availability against currency support.

```mermaid
flowchart TD
Start(["Start"]) --> Query["Query PaymentMethodConfig for currency"]
Query --> Normalize["Normalize fields<br/>id, method_id, display_name,<br/>method_type, provider_name,<br/>country_code, requires_phone,<br/>transaction_fee, min_amount, max_amount,<br/>icon"]
Normalize --> Return(["Return methods list"])
```

**Diagram sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)

**Section sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)

### PaymentPolicyService
Responsibilities:
- Retrieve or create property booking policies.
- Compute allowed payment timings and deposit settings.
- Enforce platform-wide overrides (e.g., disable pay-on-arrival, minimum deposit percentage).
- Build method options filtered by property linkage and currency support.

Key behaviors:
- Filters enabled property payment methods and merges with global config.
- Applies platform override flags and constraints.
- Returns comprehensive options including guest requirements and cancellation policy references.

```mermaid
flowchart TD
Start(["Start"]) --> GetPolicy["Get or create PropertyBookingPolicy"]
GetPolicy --> EnabledMethods["Fetch enabled PropertyPaymentMethod entries"]
EnabledMethods --> FilterConfig["Filter PaymentMethodConfig by IDs + enabled + active"]
FilterConfig --> BuildOptions["Build options:<br/>timing, deposit %, allowed_methods,<br/>guest_requirements, cancellation"]
BuildOptions --> PlatformOverride{"Platform override present?"}
PlatformOverride --> |Yes| ApplyOverrides["Apply restrictions:<br/>pay_on_arrival disabled,<br/>minimum deposit %, VIP verification,<br/>max days, AFCON restrictions"]
PlatformOverride --> |No| SkipOverrides["Skip overrides"]
ApplyOverrides --> Return(["Return options"])
SkipOverrides --> Return
```

**Diagram sources**
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)

**Section sources**
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)

### AccommodationBookingPayment
Responsibilities:
- Index a booking to its canonical wallet transaction.
- Cache payment_status, method, gateway, and gateway_transaction_id for fast module queries.
- Track retry_count and idempotency_key for callback deduplication.

Design notes:
- Intentionally thin; all financial details live in the wallet TransactionModel.
- Unique constraints ensure idempotent callbacks and unique human-readable references.

```mermaid
classDiagram
class AccommodationBookingPayment {
+BigInteger booking_id
+String idempotency_key
+String wallet_txn_id
+String payment_reference
+String payment_status
+String payment_method
+String payment_gateway
+String gateway_transaction_id
+Text failure_reason
+Integer retry_count
+DateTime created_at
+DateTime updated_at
+generate_payment_reference() String
}
```

**Diagram sources**
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)

**Section sources**
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)

### AccommodationBooking (Payment Flow & Policy Snapshot)
Responsibilities:
- Store payment timing, amounts, and statuses.
- Maintain policy_snapshot capturing cancellation rules at booking time.
- Calculate cancellation quotes using effective policy resolution.
- Coordinate refund workflows and penalty handling.

Key behaviors:
- Resolves effective cancellation policy from snapshot, then property, then default.
- Computes phases (pre-checkin, mid-stay, no-show) and refund/fine lines.
- Integrates with marketplace and booking services to sign and store refund workflows.

```mermaid
flowchart TD
Start(["Cancellation Request"]) --> CheckStatus{"Booking cancellable?"}
CheckStatus --> |No| Deny["Deny cancellation"]
CheckStatus --> |Yes| ResolvePolicy["Resolve effective policy<br/>(snapshot > property > default)"]
ResolvePolicy --> DeterminePhase["Determine phase<br/>(pre_checkin / mid_stay / no_show)"]
DeterminePhase --> ComputeQuote["Compute refundable_base, refund, fine"]
ComputeQuote --> PermissionCheck{"User type permission"}
PermissionCheck --> |Guest not allowed| Deny
PermissionCheck --> |Host/platform| Allow["Allow cancellation"]
Allow --> StoreSnapshot["Store policy_snapshot + refund_workflow<br/>with HMAC signatures"]
StoreSnapshot --> ExecuteRefund{"Execution path"}
ExecuteRefund --> |Escrow held| ReleaseEscrow["Release escrow / recover if needed"]
ExecuteRefund --> |Pay on arrival penalty| CreatePenalty["Create CancellationPenalty debt record"]
ReleaseEscrow --> Finalize["Finalize refund workflow"]
CreatePenalty --> Finalize
Finalize --> End(["Done"])
```

**Diagram sources**
- [booking.py:535-682](file://app/accommodation/models/booking.py#L535-L682)
- [booking_service.py:1809-1835](file://app/accommodation/services/booking_service.py#L1809-L1835)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

**Section sources**
- [booking.py:107-343](file://app/accommodation/models/booking.py#L107-L343)
- [booking.py:535-682](file://app/accommodation/models/booking.py#L535-L682)
- [booking_service.py:1809-1835](file://app/accommodation/services/booking_service.py#L1809-L1835)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

### MobileMoneyService (Integration & Webhooks)
Responsibilities:
- Process deposits via multiple African operators (MTN Uganda/Airtel Uganda/Safaricom Kenya/MTN Nigeria/Airtel Nigeria).
- Create audit records before provider calls and update them on completion or failure.
- Initiate async pushes without crediting until provider webhook confirms.
- Validate webhook signatures and credit the wallet ledger only upon verified success.

Key behaviors:
- Maintains operator/country context and sandbox toggles.
- Persists deposit intents to reconcile webhooks to correct accounts.
- Uses WalletService.deposit for ledger updates with rich metadata.

```mermaid
sequenceDiagram
participant Client as "Client"
participant MM as "MobileMoneyService"
participant Audit as "AuditService"
participant Provider as "Provider API"
participant Intent as "DepositIntent"
participant WSvc as "WalletService"
Client->>MM : initiate_deposit(user_id, account_id, amount, currency, phone)
MM->>Audit : Create pending audit record
MM->>Provider : Send push request
Provider-->>MM : Pending confirmation
MM->>Intent : Save intent (reference, user_id, amount, currency, operator, country)
MM-->>Client : Status pending
Provider-->>MM : Webhook (status, reference)
MM->>Intent : Consume intent (reference)
MM->>WSvc : Deposit (system_initiated, metadata)
WSvc-->>MM : Success/Failure
MM->>Audit : Update audit (completed/failed)
MM-->>Client : Confirmation result
```

**Diagram sources**
- [mobile_money.py:421-714](file://app/wallet/payments/mobile_money.py#L421-L714)
- [wallet_service.py:1885-2035](file://app/wallet/services/wallet_service.py#L1885-L2035)

**Section sources**
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)

## Dependency Analysis
- PaymentOptionService depends on PaymentMethodConfig to enumerate methods.
- PaymentPolicyService depends on PropertyBookingPolicy, PropertyPaymentMethod, PlatformBookingPolicyOverride, and PaymentMethodConfig.
- AccommodationBookingPayment links to AccommodationBooking and references wallet transactions via wallet_txn_id.
- MobileMoneyService depends on WalletService and AuditService, and interacts with external provider APIs.
- Refund workflows integrate MarketplaceService signing and BookingService coordination.

```mermaid
graph LR
POS["PaymentOptionService"] --> PMC["PaymentMethodConfig"]
PPS["PaymentPolicyService"] --> PBPO["PropertyBookingPolicy"]
PPS --> PPM["PropertyPaymentMethod"]
PPS --> PBO["PlatformBookingPolicyOverride"]
PPS --> PMC
BPay["AccommodationBookingPayment"] --> Booking["AccommodationBooking"]
Booking --> WSvc["WalletService"]
MM["MobileMoneyService"] --> WSvc
MM --> Audit["AuditService"]
MM --> Provider["Provider APIs"]
Booking --> Market["MarketplaceService"]
Booking --> BookSvc["BookingService"]
```

**Diagram sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [booking_service.py:1809-1835](file://app/accommodation/services/booking_service.py#L1809-L1835)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

**Section sources**
- [payment_option_service.py:12-67](file://app/accommodation/services/payment_option_service.py#L12-L67)
- [payment_policy_service.py:19-155](file://app/accommodation/services/payment_policy_service.py#L19-L155)
- [booking_payment.py:27-92](file://app/accommodation/models/booking_payment.py#L27-L92)
- [mobile_money.py:24-714](file://app/wallet/payments/mobile_money.py#L24-L714)
- [booking_service.py:1809-1835](file://app/accommodation/services/booking_service.py#L1809-L1835)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

## Performance Considerations
- Use cached payment_status in AccommodationBookingPayment for fast module-level queries instead of joining wallet tables.
- Prefer idempotency keys for payment callbacks and deposit intents to avoid duplicate processing.
- Keep provider calls asynchronous where possible (push flows) and rely on webhooks for finalization.
- Minimize database writes during high-volume periods by batching audit updates and deferring non-critical metadata.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing signature or secret for provider webhooks: Ensure configuration includes operator-specific webhook secrets and headers are forwarded correctly.
- Unknown or expired deposit reference: Verify deposit intent exists and is consumed; check reference mapping in webhook payload.
- Wallet deposit failures after successful provider call: Inspect WalletService.deposit response and audit logs; retry with idempotency key.
- Refund workflow stuck in approval: Confirm escrow reconciliation and commission status; escalate to manual review when recovery is required.

**Section sources**
- [mobile_money.py:534-714](file://app/wallet/payments/mobile_money.py#L534-L714)
- [marketplace_service.py:1423-1448](file://app/accommodation/services/marketplace_service.py#L1423-L1448)

## Conclusion
The accommodation payment integration leverages clear separation of concerns: method discovery and policy enforcement in accommodation services, robust booking state and policy snapshots, and secure execution via the wallet system and external providers. Mobile money flows emphasize auditability, idempotency, and webhook-based finalization. Refund workflows incorporate policy calculations, escrow handling, and penalty deductions, ensuring compliance and transparency throughout the lifecycle.

[No sources needed since this section summarizes without analyzing specific files]