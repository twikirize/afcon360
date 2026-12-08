# Integration Patterns

<cite>
**Referenced Files in This Document**
- [accommodation_booking_service.py](file://app/events/accommodation_booking_service.py)
- [accommodation_bridge.py](file://app/events/accommodation_bridge.py)
- [payment_service.py](file://app/events/payment_service.py)
- [dispatch.py](file://app/notifications/dispatch.py)
- [services.py](file://app/notifications/services.py)
- [tasks.py](file://app/notifications/tasks.py)
- [policy.py](file://app/notifications/events/policy.py)
- [wallet_service.py](file://app/wallet/services/wallet_service.py)
- [WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
- [routes.py](file://app/accommodation/routes.py)
- [test_attendee_accommodation_booking.py](file://tests/test_attendee_accommodation_booking.py)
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
This document explains how the Events domain integrates with Accommodation, Transport, Wallet, and Notification systems. It focuses on:

- Attendee-initiated accommodation booking for event participants.
- The events-owned bridge that links event assignments to accommodation bookings without owning accommodation state.
- Payment integration for ticket purchases, refunds, and financial reconciliation through the wallet system.
- Notification delivery for event reminders, updates, cancellations, and accommodation assignment across email, SMS, push, and in-app channels.
- Data synchronization patterns, event-driven flows, message queuing, error handling, retry mechanisms, consistency guarantees, API contracts, and end-to-end workflows.

The goal is to make cross-domain behavior understandable for both technical and non-technical readers while remaining grounded in the actual implementation.

## Project Structure
The relevant integration surface spans four modules:

- Events: orchestration, payment, and accommodation bridge.
- Accommodation: booking service, coordination contract, routes, and payment confirmation.
- Wallet: ledger-backed financial operations used by events and accommodation.
- Notifications: unified dispatch, channel handlers, scheduling tasks, and policy rules.

```mermaid
graph TB
Events["Events Domain<br/>Booking orchestration, payment, bridge"]
Accommodation["Accommodation Domain<br/>BookingService, CoordinationContract, Routes"]
Wallet["Wallet Domain<br/>Ledger, Accounts, Transactions"]
Notifications["Notifications Domain<br/>Dispatch, Handlers, Tasks, Policy"]
Events --> Accommodation
Events --> Wallet
Events --> Notifications
Accommodation --> Wallet
Accommodation --> Notifications
Wallet --> Notifications
```

**Diagram sources**
- [accommodation_booking_service.py:1-608](file://app/events/accommodation_booking_service.py#L1-L608)
- [accommodation_bridge.py:1-133](file://app/events/accommodation_bridge.py#L1-L133)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [routes.py:4498-4534](file://app/accommodation/routes.py#L4498-L4534)

**Section sources**
- [accommodation_booking_service.py:1-608](file://app/events/accommodation_booking_service.py#L1-L608)
- [accommodation_bridge.py:1-133](file://app/events/accommodation_bridge.py#L1-L133)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [routes.py:4498-4534](file://app/accommodation/routes.py#L4498-L4534)

## Core Components
- Attendee accommodation booking service: orchestrates availability checks, assignment creation, booking creation, guest slot coordination, completion link issuance, and payment requirement evaluation.
- Accommodation bridge: creates a per-assignment token, stores its hash and expiry on the event assignment, pre-fills an accommodation guest slot via the accommodation coordination contract, and sends an account-free completion email.
- Event payment service: validates tickets, enforces capacity, selects payment methods, processes wallet or mobile money payments, reserves capacity atomically, creates registrations, and compensates with refunds when registration fails after payment.
- Notification dispatch and service: resolves delivery zones, persists notifications, delivers through multiple channels, retries scheduled deliveries, and applies notification policies for events.
- Wallet service: provides atomic deposit, withdraw, transfer, balance queries, limit checks, and audit logging used by events and accommodation.

**Section sources**
- [accommodation_booking_service.py:73-608](file://app/events/accommodation_booking_service.py#L73-L608)
- [accommodation_bridge.py:22-133](file://app/events/accommodation_bridge.py#L22-L133)
- [payment_service.py:24-689](file://app/events/payment_service.py#L24-L689)
- [services.py:61-800](file://app/notifications/services.py#L61-L800)
- [dispatch.py:36-66](file://app/notifications/dispatch.py#L36-L66)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [wallet_service.py:49-200](file://app/wallet/services/wallet_service.py#L49-L200)

## Architecture Overview
The integration follows an event-driven, contract-based pattern:

- Events owns orchestration and business invariants for attendees and tickets.
- Accommodation owns booking state, property inventory, pricing, and guest slots.
- Wallet owns financial integrity through ledger entries and transactions.
- Notifications own delivery, preferences, templates, and retry semantics.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Events as "Events Booking Service"
participant Accommodation as "Accommodation BookingService"
participant Coordination as "AccommodationCoordinationContract"
participant Bridge as "AccommodationBridge"
participant Wallet as "WalletService"
participant Notifications as "NotificationService"
Client->>Events : Create attendee accommodation booking
Events->>Events : Validate registration + property + availability
Events->>Accommodation : create_booking(context=EVENT)
Accommodation-->>Events : Booking created
Events->>Coordination : ensure_event_guest_slot(booking_ref, attendee)
Coordination-->>Events : Guest slot reserved
Events->>Bridge : issue_accommodation_for_assignment(event, registration, booking, assignment)
Bridge->>Coordination : ensure_event_guest_slot (best-effort)
Bridge->>Notifications : send EVENT_ACCOMMODATION_ASSIGNED (email)
Events->>Events : Evaluate payment requirements
Events->>Wallet : fund_attendee_booking_from_organizer() if required
Wallet-->>Events : Transfer result
Events-->>Client : BookingCreationResult
```

**Diagram sources**
- [accommodation_booking_service.py:174-336](file://app/events/accommodation_booking_service.py#L174-L336)
- [accommodation_bridge.py:45-133](file://app/events/accommodation_bridge.py#L45-L133)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [wallet_service.py:49-200](file://app/wallet/services/wallet_service.py#L49-L200)

## Detailed Component Analysis

### Attendee Accommodation Booking Service
This service coordinates attendee-initiated accommodation bookings for event participants. It does not own booking state, payment state, wallet state, or property capacity; it orchestrates calls into existing domains.

Key responsibilities:
- Verify the attendee’s confirmed registration and property bookability.
- Check availability using accommodation services and lock inventory blocks.
- Create or reuse an EventAssignment linking the attendee to the event.
- Delegate booking creation to the accommodation BookingService with event context metadata.
- Reserve an accommodation guest slot via the coordination contract.
- Issue a completion link through the bridge.
- Evaluate payment requirements and allow organizer funding transfers.
- Cancel bookings and release guest slots consistently.

```mermaid
flowchart TD
Start(["create_booking_for_attendee"]) --> Validate["Validate registration and property"]
Validate --> Availability["Check property availability and room capacity"]
Availability --> Assignment["Get or create EventAssignment"]
Assignment --> CreateBooking["Call BookingService.create_booking(context=EVENT)"]
CreateBooking --> GuestSlot["Reserve guest slot via AccommodationCoordinationContract"]
GuestSlot --> Bridge["Issue completion link via AccommodationBridge"]
Bridge --> Policy["Evaluate payment requirements"]
Policy --> Result(["Return BookingCreationResult"])
```

**Diagram sources**
- [accommodation_booking_service.py:174-336](file://app/events/accommodation_booking_service.py#L174-L336)

Error handling:
- Registration mismatch, unconfirmed status, missing property, non-bookable property, insufficient capacity, and date unavailability raise domain-specific errors.
- Capacity exceeded during guest slot reservation triggers cancellation and rollback.
- Organizer funding failures map to wallet exceptions such as insufficient balance, compliance block, limit exceeded, and missing wallet.

Consistency guarantees:
- Idempotency keys are generated and passed to booking creation.
- Advisory locking and row-level queries prevent race conditions on inventory blocks.
- Cancellation releases the guest slot and clears assignment pointers within the same transaction.

API contract highlights:
- Input includes event, registration, property_id, check_in, check_out, rooms_requested, room_type_id, payment_timing, payment_method, special_requests, guest_name, guest_email, guest_phone, idempotency_key.
- Output includes booking, assignment, payment_timing, payment_required, required_amount, and allowed payment options.

**Section sources**
- [accommodation_booking_service.py:52-608](file://app/events/accommodation_booking_service.py#L52-L608)
- [test_attendee_accommodation_booking.py:202-229](file://tests/test_attendee_accommodation_booking.py#L202-L229)

### Accommodation Bridge
The bridge connects an event assignment to an accommodation booking without importing accommodation models directly. It uses the accommodation coordination contract to reserve a guest slot and sends an account-free completion email.

Responsibilities:
- Generate a per-assignment token and store its SHA-256 hash plus expiry on the event assignment.
- Pre-fill a guest slot in the booking using the coordination contract.
- Send an invitation email containing a secure completion link.
- Treat email delivery failures as non-fatal so they do not fail the assignment.

```mermaid
flowchart TD
Entry(["issue_accommodation_for_assignment"]) --> GuestSlot["Reserve guest slot via AccommodationCoordinationContract"]
GuestSlot --> Token["Generate token and compute hash"]
Token --> Persist["Store hash and expiry on EventAssignment"]
Persist --> Email["Send account-free completion email"]
Email --> Done(["Best-effort delivery"])
```

**Diagram sources**
- [accommodation_bridge.py:22-133](file://app/events/accommodation_bridge.py#L22-L133)

Security and privacy:
- Token entropy is high and never logged.
- Only the token appears in the public URL; no PII is placed in the query string.
- Completion is scoped to the matching guest slot and cannot change booking status or payment.

Data synchronization:
- The bridge ensures the attendee appears in the booking’s guest list immediately after assignment.
- Expiry is computed from the latest of event end date or booking check-out date plus seven days.

**Section sources**
- [accommodation_bridge.py:1-133](file://app/events/accommodation_bridge.py#L1-L133)

### Event Payment Service
The event payment service integrates ticket sales with wallet and mobile money providers. It enforces capacity before creating registrations and compensates with refunds when registration creation fails after payment.

Responsibilities:
- Validate event, ticket type, gate errors, and expected registration count.
- Normalize group attendees and detect duplicates before payment.
- Select payment method based on event preferences and platform configuration.
- Process wallet withdrawals or mobile money deposits.
- Reserve capacity atomically before creating registrations.
- Create primary and group registrations, commit, and return references.
- Compensate with refunds and release capacity on registration failure.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Payment as "EventPaymentService"
participant Inventory as "Inventory"
participant Wallet as "WalletService"
participant Mobile as "MobileMoneyService"
participant DB as "Database"
Client->>Payment : process_ticket_purchase(...)
Payment->>Payment : Validate event, ticket, gate, quantity
Payment->>Payment : Check available methods and prices
alt Wallet payment
Payment->>Wallet : withdraw(account, amount, client_request_id)
Wallet-->>Payment : success or error
else Mobile money
Payment->>Mobile : process_deposit(user, amount, currency, phone)
Mobile-->>Payment : success or error
end
Payment->>Inventory : decrement_capacity(ticket_type, quantity)
Inventory-->>Payment : ok or ReservationInventoryError
Payment->>DB : _create_registrations(...)
DB-->>Payment : registrations or exception
alt Registration failed
Payment->>Inventory : increment_capacity(ticket_type, quantity)
Payment->>Wallet : refund_payment(...)
Payment-->>Client : compensated failure
else Success
Payment-->>Client : success with registrations and payment reference
end
```

**Diagram sources**
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [payment_service.py:278-451](file://app/events/payment_service.py#L278-L451)
- [payment_service.py:462-625](file://app/events/payment_service.py#L462-L625)

Refunds and reconciliation:
- Refunds use WalletService.deposit with a unique client request ID and audit metadata.
- AuditService.financial records payment and refund lifecycle with amounts, currencies, statuses, and reasons.
- Compensation ensures seats are not stranded and users are not left paying for failed registrations.

**Section sources**
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)

### Notification System Integration
The notification system centralizes delivery across in-app, email, SMS, push, and webhook channels. It applies user preferences, module attribution, dual delivery for important confirmations, and retry logic for scheduled tasks.

Responsibilities:
- Resolve delivery zone based on user presence, opt-in preferences, and force_external intent.
- Persist notifications with type, module, channel, priority, context, and link.
- Deliver through registered handlers and log per-channel results.
- Support multi-channel sending and module-specific helpers for booking, transport, event, wallet, review, and KYC notifications.
- Schedule and retry notifications with attempts, deferred scheduling, and cancellation handling.

```mermaid
flowchart TD
Call(["NotificationService.send"]) --> Resolve["Resolve delivery zone and channels"]
Resolve --> Pref["Check user preferences"]
Pref --> Persist["Persist Notification record"]
Persist --> Deliver["Deliver via channel handlers"]
Deliver --> Log["Log per-channel results"]
Log --> Status["Update notification status"]
Status --> End(["Return notification or None"])
```

**Diagram sources**
- [services.py:281-532](file://app/notifications/services.py#L281-L532)

Event-driven patterns:
- Dispatch chooses Celery when a worker is available, otherwise falls back to a background thread.
- Scheduled tasks check status, skip already delivered or cancelled notifications, defer future schedules, increment attempts, and call NotificationService.send.
- Notification policy maps event types like EVENT_REGISTERED, EVENT_REMINDER_DUE, and EVENT_ACCOMMODATION_ASSIGNED to notification types, channels, priorities, and audiences.

**Section sources**
- [dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [services.py:61-800](file://app/notifications/services.py#L61-L800)
- [policy.py:394-419](file://app/notifications/events/policy.py#L394-L419)

### Wallet Integration for Payments and Reconciliation
The wallet service provides financial-grade operations backed by ledger entries and transactions. Events and accommodation integrate with it for withdrawals, deposits, transfers, and audit logging.

Key behaviors:
- Every financial operation is wrapped in database transactions with zero compensation logic at the application layer.
- Balance is derived from ledger entries; direct balance writes are forbidden.
- Limits include per-transaction, daily, and monthly ceilings enforced against ledger-derived volume.
- Currency validation and quantization ensure consistent monetary precision.

Integration points:
- Event ticket purchases call WalletService.withdraw for wallet payments and MobileMoneyService.process_deposit for mobile money.
- Event refunds call WalletService.deposit with audit metadata.
- Accommodation routes charge the guest and update booking payment status, then record a payment event with wallet_txn_id and idempotency key.

```mermaid
classDiagram
class WalletService {
+deposit(account_id, amount, currency, client_request_id, metadata)
+withdraw(account_id, amount, currency, client_request_id, metadata)
+transfer(from_account_id, to_account_id, amount, currency, client_request_id, metadata)
+get_balance(account_id, currency)
}
class EventPaymentService {
+process_ticket_purchase(...)
-_process_wallet_payment(...)
-_process_mobile_money_payment(...)
-_refund_payment(...)
-_create_registrations(...)
}
class AccommodationRoutes {
+charge_and_confirm_booking(...)
}
EventPaymentService --> WalletService : "uses"
AccommodationRoutes --> WalletService : "uses"
```

**Diagram sources**
- [wallet_service.py:49-200](file://app/wallet/services/wallet_service.py#L49-L200)
- [payment_service.py:32-689](file://app/events/payment_service.py#L32-L689)
- [routes.py:4498-4534](file://app/accommodation/routes.py#L4498-L4534)

**Section sources**
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)
- [WALLET_ARCHITECTURE.md:323-350](file://app/wallet/WALLET_ARCHITECTURE.md#L323-L350)
- [routes.py:4498-4534](file://app/accommodation/routes.py#L4498-L4534)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)

### Data Synchronization Patterns and Message Queuing
Synchronization between domains relies on explicit contracts and asynchronous delivery:

- Events → Accommodation: Use AccommodationCoordinationContract to reserve and release guest slots. Avoid direct model imports to preserve module independence.
- Events → Wallet: Use WalletService primitives (withdraw, deposit, transfer) with idempotency keys and audit metadata.
- Events → Notifications: Use NotificationService.send with explicit module and channel selection; rely on dispatch for Celery or background-thread fallback.
- Accommodation → Wallet: Charge guests and record payment events with wallet_txn_id and idempotency keys.
- Notifications → Channels: Use handlers for email, SMS, push, and webhook; apply preference policy and retry via scheduled tasks.

Queuing and retry:
- dispatch_notification enqueues Celery tasks when workers are available; otherwise runs delivery in a daemon thread.
- Notification tasks check status, handle scheduled deferrals, increment attempts, and call NotificationService.send.

**Section sources**
- [accommodation_bridge.py:1-133](file://app/events/accommodation_bridge.py#L1-L133)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [dispatch.py:1-66](file://app/notifications/dispatch.py#L1-L66)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)

### Error Handling, Retry Mechanisms, and Consistency Guarantees
- Accommodation booking: Availability checks acquire locks; capacity exceeded raises errors and rolls back; cancellation releases guest slots and clears assignment pointers in one transaction.
- Event payment: Capacity reservation precedes registration creation; on registration failure, capacity is released and wallet refunds are attempted; audit logs capture outcomes.
- Notifications: Delivery failures are logged per channel; scheduled tasks retry with attempt counters and deferred scheduling; cancellation skips processing.
- Wallet: Atomic transactions, limit checks, and audit logging ensure financial integrity; exceptions propagate to callers for compensation.

Consistency guarantees:
- Idempotency keys prevent duplicate charges and bookings.
- Ledger-derived balances avoid stale counters.
- Module boundaries enforce ownership: Events orchestrates, Accommodation owns bookings, Wallet owns money, Notifications owns delivery.

**Section sources**
- [accommodation_booking_service.py:126-336](file://app/events/accommodation_booking_service.py#L126-L336)
- [payment_service.py:186-276](file://app/events/payment_service.py#L186-L276)
- [services.py:417-532](file://app/notifications/services.py#L417-L532)
- [tasks.py:43-68](file://app/notifications/tasks.py#L43-L68)
- [wallet_service.py:49-200](file://app/wallet/services/wallet_service.py#L49-L200)

### API Contracts and Data Exchange Formats
Cross-domain communication uses structured inputs and outputs:

- Attendee accommodation booking:
  - Inputs: event, registration, property_id, check_in, check_out, num_guests, rooms_requested, room_type_id, payment_timing, payment_method, special_requests, guest_name, guest_email, guest_phone, idempotency_key.
  - Outputs: BookingCreationResult with booking, assignment, payment_timing, payment_required, required_amount, payment_options.
- Event ticket purchase:
  - Inputs: user_id, event_id, ticket_type_id, quantity, payment_method, mobile_money_operator, mobile_money_phone, group_attendees, create_primary_for_payer, group_booking_id, group_label, unit_price_override.
  - Outputs: success flag, registrations, payment_reference, total_paid, audit_transaction_id.
- Wallet operations:
  - Inputs: account_id, amount, currency, client_request_id, metadata.
  - Outputs: transaction status, balance changes, audit records.
- Notifications:
  - Inputs: user_id, notification_type, title, message, channels, link, priority, context, email, phone, force_external, module.
  - Outputs: persisted Notification record or None on failure.

These contracts are enforced by service methods and validated through domain checks and audit logging.

**Section sources**
- [accommodation_booking_service.py:174-336](file://app/events/accommodation_booking_service.py#L174-L336)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [wallet_service.py:49-200](file://app/wallet/services/wallet_service.py#L49-L200)

### Integrated Workflows

#### Booking Event + Accommodation Package
1. Attendee confirms event registration.
2. Attendee requests accommodation for event dates.
3. Service validates registration, property, and availability.
4. Booking is created with event context metadata.
5. Guest slot is reserved via coordination contract.
6. Bridge issues completion link and sends email.
7. Payment requirements are evaluated; organizer may fund attendee wallet.
8. Confirmation and reminder notifications are sent.

```mermaid
sequenceDiagram
participant Attendee as "Attendee"
participant Events as "Events Service"
participant Accommodation as "Accommodation"
participant Bridge as "Bridge"
participant Wallet as "Wallet"
participant Notifications as "Notifications"
Attendee->>Events : Request accommodation for event dates
Events->>Accommodation : create_booking(context=EVENT)
Accommodation-->>Events : Booking created
Events->>Bridge : issue_accommodation_for_assignment(...)
Bridge->>Notifications : Send EVENT_ACCOMMODATION_ASSIGNED
Events->>Wallet : Fund attendee if required
Wallet-->>Events : Transfer result
Events->>Notifications : Send confirmation and reminders
Events-->>Attendee : BookingConfirmation
```

**Diagram sources**
- [accommodation_booking_service.py:174-336](file://app/events/accommodation_booking_service.py#L174-L336)
- [accommodation_bridge.py:45-133](file://app/events/accommodation_bridge.py#L45-L133)
- [services.py:281-532](file://app/notifications/services.py#L281-L532)
- [payment_service.py:32-276](file://app/events/payment_service.py#L32-L276)

#### Automated Notification Sequences
- Event registration triggers EVENT_REGISTERED and admin notifications.
- Event reminders trigger EVENT_REMINDER_DUE with in_app and email channels.
- Accommodation assignment triggers EVENT_ACCOMMODATION_ASSIGNED with account-free completion link.
- Payment and wallet transactions trigger TRANSACTION_COMPLETED and related types.

**Section sources**
- [policy.py:394-419](file://app/notifications/events/policy.py#L394-L419)
- [services.py:730-760](file://app/notifications/services.py#L730-L760)
- [services.py:570-598](file://app/notifications/services.py#L570-L598)

## Dependency Analysis
The integration depends on clear boundaries:

- Events depends on AccommodationCoordinationContract, BookingService, WalletService, and NotificationService.
- Accommodation depends on WalletService for charging and on NotificationService for booking confirmations.
- Notifications depend on channel handlers and task scheduler.
- Wallet depends on repositories and ledger models for atomic financial operations.

```mermaid
graph LR
Events["Events"] --> Coordination["AccommodationCoordinationContract"]
Events --> Booking["Accommodation BookingService"]
Events --> Wallet["WalletService"]
Events --> Notify["NotificationService"]
Accommodation["Accommodation"] --> Wallet
Accommodation --> Notify
Notify --> Handlers["Channel Handlers"]
Notify --> Scheduler["Celery / Background Tasks"]
Wallet --> Repos["Repositories + Ledger"]
```

**Diagram sources**
- [accommodation_booking_service.py:1-608](file://app/events/accommodation_booking_service.py#L1-L608)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)

**Section sources**
- [accommodation_booking_service.py:1-608](file://app/events/accommodation_booking_service.py#L1-L608)
- [payment_service.py:1-689](file://app/events/payment_service.py#L1-L689)
- [services.py:1-800](file://app/notifications/services.py#L1-L800)
- [wallet_service.py:1-200](file://app/wallet/services/wallet_service.py#L1-L200)

## Performance Considerations
- Avoid blocking HTTP threads with SMTP or provider calls by using dispatch_notification for Celery or background-thread fallback.
- Prefer idempotency keys to prevent duplicate charges and bookings under concurrency.
- Use advisory locks and row-level queries to protect inventory and guest slots.
- Keep notification fan-outs off the request path; schedule or queue them.
- Derive balances from ledger entries rather than cached counters to avoid stale reads.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:

- Insufficient wallet balance: Ensure the payer has sufficient funds or choose another payment method.
- Platform escrow account missing: Configure platform organization ID and run setup scripts.
- Account repository returns None: Create accounts explicitly during onboarding or setup.
- Notification delivery failures: Check handler configuration, recipient validation, and scheduled retry logs.
- Capacity exhaustion after payment: Confirm capacity reservation and registration order; verify compensating refund and capacity release.

**Section sources**
- [WALLET_ARCHITECTURE.md:355-366](file://app/wallet/WALLET_ARCHITECTURE.md#L355-L366)
- [payment_service.py:186-276](file://app/events/payment_service.py#L186-L276)
- [services.py:417-532](file://app/notifications/services.py#L417-L532)

## Conclusion
The Events domain integrates with Accommodation, Wallet, and Notifications through explicit contracts, atomic financial operations, and asynchronous delivery. Attendee accommodation bookings are orchestrated safely with availability checks, guest slot coordination, and completion links. Ticket purchases enforce capacity, support multiple payment methods, and compensate reliably on failure. Notifications provide robust, preference-aware delivery across channels with retry and scheduling. Together, these patterns deliver consistent, auditable, and scalable cross-domain workflows.

[No sources needed since this section summarizes without analyzing specific files]