# Group Registration API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [services.py](file://app/events/services.py)
- [payment_service.py](file://app/events/payment_service.py)
- [models.py](file://app/events/models.py)
- [constants.py](file://app/events/constants.py)
- [tasks.py](file://app/events/tasks.py)
- [bulk_upload.py](file://app/events/bulk_upload.py)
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
This document provides detailed API documentation for group event registration endpoints. It explains the booking_type parameter (SELF vs GROUP), the group_attendees_data structure for bulk attendee submissions, group_booking_id generation, MAX_INLINE_GROUP_SIZE constraints, and group_label functionality. It also covers request formats for multiple attendees, primary registrant handling, attendee data validation, asynchronous processing for large groups, error handling for partial failures, capacity limits, security considerations, audit logging, and integration with payment processing for group transactions.

## Project Structure
Group registration is implemented across several modules:
- HTTP route handling and inline group submission logic
- Service layer for registration orchestration
- Payment service for paid group bookings
- Data models for registrations and group fields
- Constants for group size limits
- Celery tasks for asynchronous QR generation and email delivery
- Bulk upload utilities for larger groups beyond inline limits

```mermaid
graph TB
Client["Client"] --> Routes["Event Registration Route<br/>app/events/routes.py"]
Routes --> Services["EventService.register_for_event<br/>app/events/services.py"]
Routes --> PaymentSvc["EventPaymentService.process_ticket_purchase<br/>app/events/payment_service.py"]
Services --> Models["EventRegistration model<br/>app/events/models.py"]
PaymentSvc --> Models
Routes --> Constants["MAX_INLINE_GROUP_SIZE<br/>app/events/constants.py"]
Services --> Tasks["Celery process_event_registration<br/>app/events/tasks.py"]
Routes --> Bulk["Bulk Upload Utilities<br/>app/events/bulk_upload.py"]
```

**Diagram sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [models.py:740-778](file://app/events/models.py#L740-L778)
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

**Section sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [models.py:740-778](file://app/events/models.py#L740-L778)
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

## Core Components
- Event registration route handles both SELF and GROUP booking types, validates inputs, enforces group size limits, generates group_booking_id, and processes multiple attendees.
- EventService.register_for_event orchestrates registration creation, including third-party attendee resolution and group metadata propagation.
- EventPaymentService.process_ticket_purchase supports paid group bookings with quantity alignment, payment method validation, capacity reservation, and registration creation.
- EventRegistration model stores group fields: booking_type, group_booking_id, group_label, group_index, and attendee_user_id.
- Constants define MAX_INLINE_GROUP_SIZE to constrain inline form submissions.
- Celery task process_event_registration performs asynchronous QR generation and confirmation emails for confirmed/free registrations.
- Bulk upload utilities provide an alternative path for large groups beyond inline limits.

Key responsibilities:
- Validate booking_type at the route boundary.
- Enforce MAX_INLINE_GROUP_SIZE before processing group attendees.
- Generate a single group_booking_id per group session.
- Handle primary registrant (booker) and additional attendees.
- Persist group_label and group_index on each registration.
- Integrate with payment service for paid events.
- Queue asynchronous tasks for QR and email delivery.

**Section sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [models.py:740-778](file://app/events/models.py#L740-L778)
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

## Architecture Overview
The group registration flow integrates route handling, service orchestration, payment processing, and background tasks.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Route as "Event Registration Route"
participant Service as "EventService"
participant Payment as "EventPaymentService"
participant DB as "Database"
participant Task as "Celery Task"
Client->>Route : POST /events/register (booking_type=GROUP, group_attendees_data)
Route->>Route : Validate booking_type and group size (MAX_INLINE_GROUP_SIZE)
Route->>Route : Generate group_booking_id if GROUP
alt Paid event
Route->>Payment : process_ticket_purchase(group_attendees, create_primary_for_payer=true)
Payment->>DB : Reserve capacity and validate payment methods
Payment-->>Route : Registrations + payment_reference
else Free event
Route->>Service : register_for_event(booking_type=GROUP/THIRD_PARTY)
Service->>DB : Create registrations with group fields
Service-->>Route : Registrations
end
Route-->>Client : success, registration_ref, redirect or JSON
Route->>Task : queue process_event_registration(registration_id, event_slug)
Task->>DB : Load registration and event
Task->>Task : Generate QR code and send confirmation email
Task-->>Route : Async completion logged
```

**Diagram sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)

## Detailed Component Analysis

### Group Registration Route
- Accepts form data including booking_type, ticket_type_id, discount_code, and group_attendees_data.
- Validates booking_type using BookingType.is_valid; returns 400 for invalid values.
- For SELF bookings, prevents duplicate registration by user and event.
- Generates a single group_booking_id when booking_type is GROUP.
- Enforces MAX_INLINE_GROUP_SIZE by counting total attendees (including booker if attending).
- Processes primary registrant first (if not already registered), then iterates through group_attendees_data to register additional attendees.
- Collects errors per attendee and returns partial success with errors list when some registrations fail.
- Returns JSON for AJAX requests with success flag, registration_ref, redirect URL, and errors.

Request format highlights:
- booking_type: "self" or "group"
- group_attendees_data: JSON string array of attendee objects
- Each attendee object includes name, email, phone, nationality
- Optional discount_code applied per-seat

Response structure highlights:
- success: boolean
- registration_ref: string (primary registration reference)
- redirect: string (confirmation page URL)
- errors: array of strings (per-attendee errors)

Capacity limit handling:
- If capacity is insufficient, SoldOutException is caught and added to errors; loop breaks early.

Security and validation:
- booking_type validated at route boundary
- Email uniqueness checked per event
- Name/email required for attendees
- Group size constrained by server-side check

**Section sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)

### EventService Registration Orchestration
- register_for_event accepts booking_type, attendee details, and group metadata (group_booking_id, group_index, group_label).
- For THIRD_PARTY bookings, resolves or creates attendee user via find_or_create_attendee_user.
- For GROUP bookings, ensures group_booking_id exists; otherwise generates one.
- Delegates to optimistic or pessimistic registration paths; currently uses optimistic path.
- Persists group fields on EventRegistration and generates refs (registration_ref, ticket_number, qr_token).

Complexity and performance:
- Optimistic path reduces lock contention but may retry on serialization conflicts.
- Sequence generation depends on current registration count; safe within transaction boundaries.

Error handling:
- Returns tuple (registration_dict, qr_code, error_string)
- Handles sold-out conditions and unexpected exceptions

**Section sources**
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)

### Payment Service for Group Bookings
- process_ticket_purchase supports group_attendees and create_primary_for_payer flag.
- Calculates expected_registrations based on quantity and whether payer is included.
- Validates payment methods against event preferences and platform configuration.
- Reserves capacity atomically before creating registrations; compensates with refund on failure.
- Creates primary registration (if requested) and additional attendee registrations.
- Returns registrations, payment_reference, total_paid, and audit_transaction_id.

Data validation:
- Pre-checks duplicate attendee emails before payment to avoid paying then failing.
- Ensures quantity matches group_attendees when create_primary_for_payer is false.

Capacity management:
- Uses decrement_capacity/increment_capacity to maintain inventory integrity.

**Section sources**
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [payment_service.py:450-689](file://app/events/payment_service.py#L450-L689)

### Data Model: EventRegistration
- Stores group-related fields:
  - booking_type: "self", "group", "third_party"
  - group_booking_id: UUID string shared across all attendees in a group
  - group_label: optional label for the group
  - group_index: position within the group (0 for primary, 1..N for others)
  - attendee_user_id: NULL for self bookings; set for third-party/group attendees

Ref generation:
- registration_ref, ticket_number, and qr_token are generated deterministically.

Relationships:
- Links to Event, TicketType, User (booked_by, attendee_user), and Guest.

**Section sources**
- [models.py:740-778](file://app/events/models.py#L740-L778)

### Group Size Limits and Bulk Upload
- MAX_INLINE_GROUP_SIZE defines maximum attendees per inline form submission.
- Exceeding this limit returns an error directing users to bulk upload.
- Bulk upload utilities support coordinator-managed flows and apply group_booking_id and group_label consistently.

Constraints:
- Inline limit enforced server-side before processing attendees.
- Bulk upload provides alternative for larger groups.

**Section sources**
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

### Asynchronous Processing Workflow
- After successful registration, a Celery task is queued to generate QR codes and send confirmation emails.
- The task is idempotent and skips pending-payment registrations.
- Retries with exponential backoff and logs failures.

Workflow:
- Route queues task with registration_id and event_slug.
- Task loads registration and event, checks status, generates QR, updates notes, sends emails.
- Logs progress and handles retries.

**Section sources**
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)

## Dependency Analysis
Group registration depends on:
- Route layer for input validation and control flow
- Service layer for registration orchestration
- Payment service for paid bookings and capacity reservation
- Data models for persistence and ref generation
- Constants for group size limits
- Celery tasks for async processing

```mermaid
graph LR
Routes["routes.py"] --> Services["services.py"]
Routes --> Payment["payment_service.py"]
Services --> Models["models.py"]
Payment --> Models
Routes --> Constants["constants.py"]
Services --> Tasks["tasks.py"]
Routes --> Bulk["bulk_upload.py"]
```

**Diagram sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [models.py:740-778](file://app/events/models.py#L740-L778)
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

**Section sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [services.py:2334-2533](file://app/events/services.py#L2334-L2533)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [models.py:740-778](file://app/events/models.py#L740-L778)
- [constants.py:310-322](file://app/events/constants.py#L310-L322)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)
- [bulk_upload.py:396-450](file://app/events/bulk_upload.py#L396-L450)

## Performance Considerations
- Inline group submissions are limited to MAX_INLINE_GROUP_SIZE to prevent heavy payloads.
- Optimistic registration reduces lock contention; retries handle serialization conflicts.
- Capacity reservation occurs before registration creation to avoid overselling.
- Asynchronous QR generation and email delivery offload work from the request path.
- Bulk upload provides a scalable alternative for large groups.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid booking_type: Ensure value is "self" or "group"; route returns 400.
- Duplicate self registration: Prevented by checking existing registration; returns 409.
- Group size exceeded: Server rejects with message to use bulk upload; return 400.
- Missing attendee name/email: Skipped and added to errors; ensure required fields.
- Duplicate attendee email: Detected pre-check; returns error per attendee.
- Sold out: Caught exception adds error and stops further processing; return partial success.
- Payment method not accepted: Validated against event preferences; returns error.
- Capacity exhausted after payment: Refund issued and error returned; inventory released.

Operational tips:
- Check errors array in response for per-attendee failures.
- Use redirect URL to display confirmation page with group results.
- Monitor Celery task logs for QR generation and email delivery issues.

**Section sources**
- [routes.py:720-919](file://app/events/routes.py#L720-L919)
- [payment_service.py:35-240](file://app/events/payment_service.py#L35-L240)
- [tasks.py:61-200](file://app/events/tasks.py#L61-L200)

## Conclusion
Group registration endpoints support flexible booking modes, robust validation, and scalable processing. The system enforces group size limits, generates consistent group identifiers, and integrates seamlessly with payment services. Asynchronous tasks ensure reliable post-registration workflows. Adhering to the documented request formats and handling partial failures appropriately will enable smooth group registration experiences.

[No sources needed since this section summarizes without analyzing specific files]