# Booking Lifecycle & State Machine

<cite>
**Referenced Files in This Document**
- [booking_states.py](file://app/accommodation/state_machine/booking_states.py)
- [payment_states.py](file://app/accommodation/state_machine/payment_states.py)
- [policy_evaluator.py](file://app/accommodation/state_machine/policy_evaluator.py)
- [__init__.py](file://app/accommodation/state_machine/__init__.py)
- [routes.py](file://app/accommodation/routes.py)
- [booking_service.py](file://app/accommodation/services/booking_service.py)
- [test_accommodation_booking.py](file://tests/test_accommodation_booking.py)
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
This document explains the accommodation booking lifecycle and state machine design, focusing on reservation management and state transitions. It covers:
- The complete booking flow from creation to completion
- All supported states and valid transitions
- The BookingStateMachine that enforces valid booking transitions
- The PaymentStateMachine for independent payment lifecycle management
- The PolicyEvaluator system bridging booking and payment while preserving separation of concerns
- Integration points with Wallet, Notifications, and Events
- Validation rules, guest registration requirements, and special request handling
- Examples of transitions, policy evaluations, and common operations

## Project Structure
The booking lifecycle is implemented across three core modules under the accommodation state machine package:
- BookingStateMachine: manages booking lifecycle transitions independently from payment
- PaymentStateMachine: manages payment lifecycle independently from booking
- PolicyEvaluator: bridges booking and payment by evaluating policy requirements before transitions

```mermaid
graph TB
subgraph "Accommodation State Machine"
BS["BookingStateMachine<br/>Valid transitions + history"]
PS["PaymentStateMachine<br/>Valid transitions + history"]
PE["PolicyEvaluator<br/>BookingPolicyEvaluator / PaymentPolicyEvaluator"]
end
subgraph "Integration Points"
WALLET["Wallet Services"]
NOTIF["Notifications"]
EVENTS["Events Module"]
end
ROUTE["Accommodation Routes"] --> BS
ROUTE --> PS
ROUTE --> PE
PE --> PS
ROUTE --> WALLET
ROUTE --> NOTIF
ROUTE --> EVENTS
```

**Diagram sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [payment_states.py:47-452](file://app/accommodation/state_machine/payment_states.py#L47-L452)
- [policy_evaluator.py:40-346](file://app/accommodation/state_machine/policy_evaluator.py#L40-L346)
- [routes.py:2503-2531](file://app/accommodation/routes.py#L2503-L2531)

**Section sources**
- [__init__.py:1-36](file://app/accommodation/state_machine/__init__.py#L1-L36)

## Core Components
- BookingStateMachine: Defines valid booking state transitions, computed check-in eligibility, and transition history logging. It does not depend on payment state; payment gating is delegated to the policy evaluator.
- PaymentStateMachine: Defines valid payment state transitions, helper methods for success/failure/terminal states, and a rich set of convenience methods (initiate_payment, mark_processing, mark_paid, mark_partially_paid, mark_failed, initiate_refund, mark_refunded).
- PolicyEvaluator: Evaluates whether a booking transition requires host approval or payment based on property policies and current payment state. Provides can_confirm, can_check_in, and requirement summaries.

Key responsibilities:
- Enforce valid transitions and prevent invalid operations
- Maintain audit history for both booking and payment transitions
- Bridge policy requirements without coupling the two state machines

**Section sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [payment_states.py:47-452](file://app/accommodation/state_machine/payment_states.py#L47-L452)
- [policy_evaluator.py:40-346](file://app/accommodation/state_machine/policy_evaluator.py#L40-L346)

## Architecture Overview
The architecture separates concerns between booking lifecycle and payment lifecycle, using a policy layer to coordinate them.

```mermaid
classDiagram
class BookingStateMachine {
+can_transition(booking, new_status) bool
+transition(booking, new_status, ...) AccommodationBooking
+get_next_states(current_status) list
+is_terminal(status) bool
}
class PaymentStateMachine {
+can_transition(current_state, new_state, booking, amount) bool
+transition(payment_event, new_state, ...) AccommodationBookingPayment
+initiate_payment(booking, amount, method, ...) AccommodationBookingPayment
+mark_processing(payment_event, ...) void
+mark_paid(payment_event, amount, ...) void
+mark_partially_paid(payment_event, amount, ...) void
+mark_failed(payment_event, reason, ...) void
+initiate_refund(payment_event, amount, reason, ...) void
+mark_refunded(payment_event, amount, ...) void
}
class BookingPolicyEvaluator {
+can_confirm(booking, payment_being_made) PolicyDecision
+can_check_in(booking) PolicyDecision
+get_booking_requirements(booking) dict
}
class PaymentPolicyEvaluator {
+get_required_payment_for_confirmation(booking) PaymentRequirement
+get_allowed_payment_timings(property_id) list
+calculate_deposit_amount(booking) Decimal
}
BookingStateMachine <.. BookingPolicyEvaluator : "uses for policy checks"
BookingPolicyEvaluator ..> PaymentStateMachine : "reads payment state"
```

**Diagram sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)
- [payment_states.py:47-452](file://app/accommodation/state_machine/payment_states.py#L47-L452)
- [policy_evaluator.py:40-346](file://app/accommodation/state_machine/policy_evaluator.py#L40-L346)

## Detailed Component Analysis

### BookingStateMachine
- Purpose: Manage booking lifecycle transitions independent of payment.
- States: DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN, CHECKED_OUT, CLOSED, CANCELLED, EXPIRED, NO_SHOW, REFUNDED (and legacy PENDING, PAYMENT_PARTIAL).
- Valid transitions are explicitly defined; terminal states have no outgoing transitions.
- Computed check-in eligibility:
  - Requires CONFIRMED status
  - Check-in date must be reached at property timezone
  - Guest registration must satisfy soft deadline rules
- Refunds require a positive refund amount.
- Transition method records full audit history including trigger, IP, user agent, and metadata.

```mermaid
flowchart TD
Start(["Transition Request"]) --> Validate["Validate transition against VALID_TRANSITIONS"]
Validate --> |Invalid| RaiseErr["Raise InvalidStateTransition"]
Validate --> |Valid| SpecialChecks{"Special checks?"}
SpecialChecks --> |Check-in| CheckIn["Computed READY_FOR_CHECKIN:<br/>CONFIRMED + check-in date reached + registration satisfied"]
SpecialChecks --> |Refund| RefundAmt["Ensure refund_amount > 0"]
SpecialChecks --> |Other| Apply["Apply new status"]
CheckIn --> Apply
RefundAmt --> Apply
Apply --> History["Record BookingStatusHistory with trigger/metadata"]
History --> End(["Return updated booking"])
```

**Diagram sources**
- [booking_states.py:89-115](file://app/accommodation/state_machine/booking_states.py#L89-L115)
- [booking_states.py:117-186](file://app/accommodation/state_machine/booking_states.py#L117-L186)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)

**Section sources**
- [booking_states.py:26-295](file://app/accommodation/state_machine/booking_states.py#L26-L295)

### PaymentStateMachine
- Purpose: Manage payment lifecycle independent of booking confirmation.
- States: UNPAID, PENDING, PROCESSING, PARTIALLY_PAID, PAID, FAILED, REFUND_PENDING, REFUNDED, PARTIAL_REFUND, CANCELLED.
- Valid transitions define allowed flows, including partial payments and refunds.
- Helper methods encapsulate common flows:
  - initiate_payment: create payment event and transition to PENDING
  - mark_processing: gateway processing
  - mark_paid / mark_partially_paid: record successful payments
  - mark_failed: record failures and increment retry count
  - initiate_refund / mark_refunded: manage full and partial refunds
- Transition method records payment-related history entries with payment context.

```mermaid
stateDiagram-v2
[*] --> UNPAID
UNPAID --> PENDING : "initiate"
PENDING --> PROCESSING : "gateway start"
PENDING --> PARTIALLY_PAID : "partial"
PENDING --> PAID : "full"
PENDING --> FAILED : "failure"
PENDING --> CANCELLED : "cancel"
PROCESSING --> PAID : "success"
PROCESSING --> PARTIALLY_PAID : "partial"
PROCESSING --> FAILED : "failure"
PARTIALLY_PAID --> PAID : "complete"
PARTIALLY_PAID --> REFUND_PENDING : "refund"
PARTIALLY_PAID --> CANCELLED : "cancel"
PAID --> REFUND_PENDING : "refund"
PAID --> PARTIAL_REFUND : "partial refund"
REFUND_PENDING --> REFUNDED : "completed"
REFUND_PENDING --> PARTIAL_REFUND : "partial"
REFUND_PENDING --> PAID : "refund cancelled"
PARTIAL_REFUND --> REFUND_PENDING : "retry"
PARTIAL_REFUND --> REFUNDED : "completed"
FAILED --> UNPAID : "retry"
FAILED --> PENDING : "retry"
FAILED --> CANCELLED : "cancel"
CANCELLED --> [*]
REFUNDED --> [*]
```

**Diagram sources**
- [payment_states.py:55-105](file://app/accommodation/state_machine/payment_states.py#L55-L105)

**Section sources**
- [payment_states.py:47-452](file://app/accommodation/state_machine/payment_states.py#L47-L452)

### PolicyEvaluator
- Purpose: Bridge booking and payment state machines by evaluating policy requirements before transitions.
- BookingPolicyEvaluator:
  - can_confirm: evaluates host approval requirement, payment timing/guarantee/deposit, expiry, and returns a structured decision
  - can_check_in: validates confirmed status, property timezone, check-in date, registration, and optional payment guarantee per policy
  - get_booking_requirements: aggregates policy and financial summary for UI and services
- PaymentPolicyEvaluator:
  - get_required_payment_for_confirmation: delegates to booking policy evaluation
  - get_allowed_payment_timings: returns allowed timings based on property policy
  - calculate_deposit_amount: computes deposit based on percentage

```mermaid
flowchart TD
A["Request to confirm/check-in"] --> B["Load PropertyBookingPolicy"]
B --> C{"Host approval required?"}
C --> |Yes| D["Require host_approved_at"]
C --> |No| E["Proceed"]
D --> F["Return PolicyDecision denied"]
E --> G{"Payment timing"}
G --> |pay_now| H["Check guarantee or paid/partially_paid"]
G --> |deposit| I["Check deposit % vs amount_paid"]
G --> |pay_on_arrival/pay_at_checkout/invoice| J["No upfront payment"]
H --> K["Return PolicyDecision"]
I --> K
J --> K
```

**Diagram sources**
- [policy_evaluator.py:48-125](file://app/accommodation/state_machine/policy_evaluator.py#L48-L125)
- [policy_evaluator.py:127-204](file://app/accommodation/state_machine/policy_evaluator.py#L127-L204)
- [policy_evaluator.py:206-264](file://app/accommodation/state_machine/policy_evaluator.py#L206-L264)

**Section sources**
- [policy_evaluator.py:40-346](file://app/accommodation/state_machine/policy_evaluator.py#L40-L346)

### Booking Creation and Modification Workflows
- Creation:
  - BookingService.create_booking initializes a DRAFT booking and sets initial fields such as payment timing and flow type.
  - Depending on policy, the booking may move to HELD or PENDING_APPROVAL.
- Modification:
  - Date changes and other modifications should go through service methods that revalidate availability and policy constraints.
- Confirmation:
  - After payment events are recorded, BookingService.confirm_booking uses PolicyEvaluator to determine if confirmation is allowed and then transitions via BookingStateMachine.

**Section sources**
- [booking_service.py:233-260](file://app/accommodation/services/booking_service.py#L233-L260)
- [booking_service.py:1250-1320](file://app/accommodation/services/booking_service.py#L1250-L1320)

### Cancellation Policies and Refund Processing
- Cancellation:
  - Allowed from eligible states (e.g., DRAFT, HELD, PENDING_PAYMENT, PENDING_APPROVAL, CONFIRMED, CHECKED_IN) depending on policy and business rules.
  - Cancellation triggers payment cancellation or refund initiation where applicable.
- Refunds:
  - PaymentStateMachine.initiate_refund transitions to REFUND_PENDING or PARTIAL_REFUND based on amount relative to total.
  - PaymentStateMachine.mark_refunded finalizes refunds and updates wallet transaction references.

**Section sources**
- [payment_states.py:403-452](file://app/accommodation/state_machine/payment_states.py#L403-L452)
- [booking_states.py:69-75](file://app/accommodation/state_machine/booking_states.py#L69-L75)

### Integration Points
- Wallet:
  - PaymentStateMachine integrates with wallet transactions via wallet_txn_id and gateway_transaction_id fields during processing and payment completion.
- Notifications:
  - Transitions emit triggers and metadata suitable for notification dispatch (e.g., payment_initiated, payment_completed, refund_initiated).
- Events:
  - Event-scoped bookings use the same state machines; routes and services orchestrate payment and confirmation within event contexts.

**Section sources**
- [payment_states.py:257-301](file://app/accommodation/state_machine/payment_states.py#L257-L301)
- [payment_states.py:303-324](file://app/accommodation/state_machine/payment_states.py#L303-L324)
- [payment_states.py:325-355](file://app/accommodation/state_machine/payment_states.py#L325-L355)
- [payment_states.py:356-381](file://app/accommodation/state_machine/payment_states.py#L356-L381)
- [payment_states.py:383-401](file://app/accommodation/state_machine/payment_states.py#L383-L401)

### Booking Validation Rules, Guest Registration, and Special Requests
- Validation:
  - BookingStateMachine.can_transition enforces valid transitions and special checks (check-in computation, refund amount).
  - PolicyEvaluator enforces host approval and payment requirements before confirmation.
- Guest Registration:
  - Check-in eligibility includes a soft registration deadline; incomplete registration past deadline still allows check-in with warnings.
- Special Requests:
  - Handled at the service/model layer; state machines remain agnostic to content but preserve audit metadata.

**Section sources**
- [booking_states.py:117-186](file://app/accommodation/state_machine/booking_states.py#L117-L186)
- [policy_evaluator.py:206-264](file://app/accommodation/state_machine/policy_evaluator.py#L206-L264)

### Examples of Booking State Transitions
- Instant book flow:
  - DRAFT → HELD → PENDING_PAYMENT → CONFIRMED
- Host approval flow:
  - DRAFT → HELD → PENDING_APPROVAL → CONFIRMED
- Pay-on-arrival flow:
  - DRAFT → HELD → PENDING_APPROVAL → CONFIRMED (no upfront payment), then payment at arrival/checkout
- Check-in and checkout:
  - CONFIRMED → CHECKED_IN → CHECKED_OUT → CLOSED
- Cancellation and refund:
  - CONFIRMED → CANCELLED → REFUNDED (via payment refund flow)

**Section sources**
- [test_accommodation_booking.py:356-384](file://tests/test_accommodation_booking.py#L356-L384)
- [booking_states.py:37-87](file://app/accommodation/state_machine/booking_states.py#L37-L87)

### Checkout and Confirmation Sequence
```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Accommodation Routes"
participant PS as "PaymentStateMachine"
participant BE as "BookingService"
participant PE as "PolicyEvaluator"
participant BS as "BookingStateMachine"
Client->>Route : Submit checkout (dates, guests, payment method)
Route->>PS : initiate_payment(...)
PS-->>Route : Payment event (PENDING)
Route->>PS : mark_processing(...)
Route->>PS : mark_paid(...) or mark_partially_paid(...)
Route->>BE : confirm_booking(id, txn_id, ip, ua)
BE->>PE : can_confirm(booking, payment_being_made=True)
PE-->>BE : PolicyDecision (allowed/denied)
alt Allowed
BE->>BS : transition(booking, CONFIRMED, ...)
BS-->>BE : Updated booking
BE-->>Route : Success
else Denied
BE-->>Route : Error details
end
Route-->>Client : Confirmation result
```

**Diagram sources**
- [routes.py:2503-2531](file://app/accommodation/routes.py#L2503-L2531)
- [payment_states.py:257-301](file://app/accommodation/state_machine/payment_states.py#L257-L301)
- [payment_states.py:303-324](file://app/accommodation/state_machine/payment_states.py#L303-L324)
- [payment_states.py:325-355](file://app/accommodation/state_machine/payment_states.py#L325-L355)
- [policy_evaluator.py:48-125](file://app/accommodation/state_machine/policy_evaluator.py#L48-L125)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)

## Dependency Analysis
- BookingStateMachine depends on:
  - AccommodationBookingStatus enum
  - BookingStatusHistory for audit trail
  - GuestRegistration model for registration checks
- PaymentStateMachine depends on:
  - AccommodationBookingPayment model
  - BookingStatusHistory for payment-related history entries
- PolicyEvaluator depends on:
  - PropertyBookingPolicy for policy configuration
  - PaymentState for reading current payment state
  - BookingStateMachine for registration checks during check-in evaluation

```mermaid
graph LR
BS["BookingStateMachine"] --> ENUM["AccommodationBookingStatus"]
BS --> HIST["BookingStatusHistory"]
BS --> GR["GuestRegistration"]
PS["PaymentStateMachine"] --> PAY["AccommodationBookingPayment"]
PS --> HIST
PE["PolicyEvaluator"] --> POL["PropertyBookingPolicy"]
PE --> PS
PE --> BS
```

**Diagram sources**
- [booking_states.py:13-18](file://app/accommodation/state_machine/booking_states.py#L13-L18)
- [booking_states.py:254-282](file://app/accommodation/state_machine/booking_states.py#L254-L282)
- [payment_states.py:21-25](file://app/accommodation/state_machine/payment_states.py#L21-L25)
- [payment_states.py:217-236](file://app/accommodation/state_machine/payment_states.py#L217-L236)
- [policy_evaluator.py:8-13](file://app/accommodation/state_machine/policy_evaluator.py#L8-L13)

**Section sources**
- [booking_states.py:13-18](file://app/accommodation/state_machine/booking_states.py#L13-L18)
- [payment_states.py:21-25](file://app/accommodation/state_machine/payment_states.py#L21-L25)
- [policy_evaluator.py:8-13](file://app/accommodation/state_machine/policy_evaluator.py#L8-L13)

## Performance Considerations
- Keep state transitions atomic and minimal; rely on database session flushes only when necessary.
- Avoid heavy queries inside transition paths; load policy and payment state once per operation.
- Use computed check-in eligibility rather than storing derived flags to reduce synchronization overhead.
- Prefer idempotency keys for payment initiation to prevent duplicate charges.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- InvalidStateTransition errors:
  - Ensure the requested transition exists in VALID_TRANSITIONS for the current status.
  - For check-in, verify CONFIRMED status, check-in date reached, and registration satisfaction.
  - For refunds, ensure refund_amount > 0.
- InvalidPaymentTransition errors:
  - Verify the target payment state is allowed from the current state.
  - For partial payments, ensure amount > 0 and within total limits (validated at service layer).
- Policy denial on confirmation:
  - Check host approval requirement and host_approved_at.
  - Verify payment timing and guarantee/deposit requirements.
  - Confirm booking has not expired.

**Section sources**
- [booking_states.py:89-115](file://app/accommodation/state_machine/booking_states.py#L89-L115)
- [booking_states.py:224-295](file://app/accommodation/state_machine/booking_states.py#L224-L295)
- [payment_states.py:107-148](file://app/accommodation/state_machine/payment_states.py#L107-L148)
- [policy_evaluator.py:48-125](file://app/accommodation/state_machine/policy_evaluator.py#L48-L125)

## Conclusion
The accommodation booking lifecycle is governed by a clear separation of concerns:
- BookingStateMachine enforces valid booking transitions and computed check-in eligibility.
- PaymentStateMachine manages the financial reality of payments independently.
- PolicyEvaluator coordinates policy-driven prerequisites without coupling the two state machines.
Together, they provide robust, auditable, and extensible support for booking creation, modification, confirmation, cancellation, and refunds, integrating cleanly with Wallet, Notifications, and Events.