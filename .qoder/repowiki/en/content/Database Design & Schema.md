# Database Design & Schema

<cite>
**Referenced Files in This Document**
- [base.py](file://app/models/base.py)
- [database_timezone.py](file://app/utils/database_timezone.py)
- [property.py](file://app/accommodation/models/property.py)
- [booking.py](file://app/accommodation/models/booking.py)
- [models.py](file://app/events/models.py)
- [env.py](file://migrations/env.py)
- [README](file://migrations/README)
- [README.md](file://README.md)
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
This document describes the consolidated V1 baseline database schema and incremental Alembic migration strategy for the Pamoja platform. It focuses on entity relationships across users, organizations, properties, bookings, transactions, events, and profiles; primary and foreign keys; indexes; CHECK constraints; timezone handling with UTC enforcement; data access patterns; caching strategies; lifecycle policies; soft-delete filtering; archival rules; enum activation workflow; and security controls including row-level permissions, audit trails, and compliance requirements for financial and personal data.

The schema uses PostgreSQL as the source of truth, BIGINT internal identifiers, UUID or string public identifiers, and validated string columns instead of PostgreSQL enum types. All timestamps are stored as timezone-aware UTC values, and presentation-time conversion to user timezones occurs only at the presentation edge.

## Project Structure
The database design is implemented through SQLAlchemy models under domain packages such as accommodation, events, identity, wallet, transport, and profile. The base model provides shared behavior for timestamps, soft deletes, and identifier validation. Alembic migrations manage schema evolution, with a strict UTC session policy enforced during migration execution.

```mermaid
graph TB
subgraph "Domain Models"
Property["Property<br/>accommodation_properties"]
Booking["AccommodationBooking<br/>accommodation_bookings"]
Event["Event<br/>events"]
Registration["EventRegistration<br/>event_registrations"]
TicketType["TicketType<br/>event_ticket_types"]
end
subgraph "Shared Base"
BaseModel["BaseModel<br/>BIGINT PK, timestamps,<br/>soft delete, ID guard"]
end
subgraph "Migration Layer"
AlembicEnv["Alembic env.py<br/>UTC assertion,<br/>online/offline mode"]
end
Property --> Booking
Event --> Registration
TicketType --> Registration
BaseModel --> Property
BaseModel --> Booking
BaseModel --> Event
BaseModel --> Registration
BaseModel --> TicketType
AlembicEnv --> BaseModel
```

**Diagram sources**
- [base.py:46-83](file://app/models/base.py#L46-L83)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [models.py:146-176](file://app/events/models.py#L146-L176)
- [env.py:145-164](file://migrations/env.py#L145-L164)

**Section sources**
- [README.md:163-190](file://README.md#L163-L190)
- [README:1-7](file://migrations/README#L1-L7)

## Core Components
- Base model conventions:
  - BIGINT primary key, automatic created_at/updated_at, soft-delete fields, and runtime ID protection for non-FK _id columns.
  - Soft-delete methods mark records deleted without physical removal.
- Timezone policy:
  - All DateTime columns use timezone-aware UTC.
  - Presentation-time conversion to user timezones happens only at the UI layer.
- Enum strategy:
  - Python enums map to validated string columns.
  - CHECK constraints enforce allowed values directly in PostgreSQL.
- Domain entities:
  - Accommodation: Property, AccommodationBooking, related catalog and policy tables.
  - Events: Event, TicketType, EventRegistration, moderation logs.
  - Identity and Wallet: Users, Organizations, Accounts, Transactions (referenced by booking and registration transaction IDs).

Key behaviors:
- Property ownership supports both individual users and organizations via dual FKs with a CHECK constraint ensuring at least one owner.
- Booking references property, host, guest, room type, and event participation; it snapshots pricing and payment state.
- Event registrations link to ticket types and maintain unique references, QR tokens, and payment status.

**Section sources**
- [base.py:28-83](file://app/models/base.py#L28-L83)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [models.py:146-176](file://app/events/models.py#L146-L176)

## Architecture Overview
The database architecture centers on a consolidated V1 baseline schema with incremental Alembic migrations. Each domain owns its models and constraints, while shared base behavior ensures consistency across entities.

```mermaid
erDiagram
USERS {
bigint id PK
string email UK
string username UK
boolean is_verified
datetime created_at
datetime updated_at
boolean is_deleted
datetime deleted_at
}
ORGANISATIONS {
bigint id PK
string legal_name
string tax_id
datetime created_at
datetime updated_at
boolean is_deleted
datetime deleted_at
}
ACCOMMODATION_PROPERTIES {
bigint id PK
string public_id UK
string slug UK
bigint owner_user_id FK
bigint owner_org_id FK
string property_type
string listing_type
numeric base_price_per_night
string cancellation_policy
string status
string visibility
string verification_status
float latitude
float longitude
datetime verified_at
datetime archived_at
boolean is_active
boolean is_deleted
datetime deleted_at
}
ACCOMMODATION_BOOKINGS {
bigint id PK
string booking_reference UK
bigint property_id FK
bigint room_type_id FK
bigint guest_user_id FK
bigint host_user_id FK
date check_in
date check_out
integer num_guests
integer rooms_requested
numeric nightly_rate
numeric total_amount
string payment_method
string payment_status
string status
json policy_snapshot
datetime paid_at
datetime cancelled_at
boolean is_deleted
datetime deleted_at
}
EVENTS {
bigint id PK
string public_id UK
string slug UK
string name
string category
string city
string country
date start_date
date end_date
integer max_capacity
decimal registration_fee
datetime registration_opens_at
datetime registration_closes_at
string status
boolean is_system_event
bigint organizer_id FK
bigint current_owner_id
string current_owner_type
boolean is_deleted
datetime deleted_at
}
EVENT_TICKET_TYPES {
bigint id PK
bigint event_id FK
string name
text description
numeric price
integer capacity
integer available_seats
boolean is_active
datetime available_from
datetime available_until
boolean is_deleted
datetime deleted_at
}
EVENT_REGISTRATIONS {
bigint id PK
bigint seq_number
string registration_ref UK
bigint event_id FK
bigint ticket_type_id FK
bigint user_id FK
bigint guest_id FK
string full_name
string email
string phone
string nationality
string id_number
string id_type
string ticket_type
string ticket_number UK
string qr_token UK
decimal registration_fee
string payment_status
string status
datetime checked_in_at
bigint booked_by_user_id FK
string booking_type
string group_booking_id
integer group_index
boolean is_deleted
datetime deleted_at
}
WALLET_ACCOUNTS {
bigint id PK
bigint user_id FK
bigint org_id FK
string account_owner_type
decimal balance
string currency
boolean is_deleted
datetime deleted_at
}
WALLET_TRANSACTIONS {
bigint id PK
bigint account_id FK
string txn_id UK
bigint ref_entity_id
string ref_entity_type
decimal amount
string direction
string status
json metadata
datetime occurred_at
boolean is_deleted
datetime deleted_at
}
ACCOMMODATION_PROPERTIES ||--o{ ACCOMMODATION_BOOKINGS : "owns"
USERS ||--o{ ACCOMMODATION_BOOKINGS : "guest/host/booked_by"
ORGANISATIONS ||--o{ ACCOMMODATION_PROPERTIES : "owns"
EVENTS ||--o{ EVENT_REGISTRATIONS : "has"
EVENT_TICKET_TYPES ||--o{ EVENT_REGISTRATIONS : "defines"
USERS ||--o{ WALLET_ACCOUNTS : "owns"
ORGANISATIONS ||--o{ WALLET_ACCOUNTS : "owns"
WALLET_ACCOUNTS ||--o{ WALLET_TRANSACTIONS : "ledger"
```

**Diagram sources**
- [base.py:46-83](file://app/models/base.py#L46-L83)
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [models.py:146-176](file://app/events/models.py#L146-L176)

## Detailed Component Analysis

### Base Model and Shared Conventions
- Primary key: BIGINT auto-increment.
- Timestamps: created_at and updated_at are timezone-aware UTC with server defaults and Python-side defaults.
- Soft delete: is_deleted flag and deleted_at timestamp; restore method clears deletion state.
- Identifier guard: validates non-FK _id columns as public IDs or internal FKs depending on column type.

```mermaid
classDiagram
class BaseModel {
+BigInteger id
+Boolean is_deleted
+DateTime deleted_at
+DateTime created_at
+DateTime updated_at
+soft_delete()
+restore()
+save()
}
class Property
class AccommodationBooking
class Event
class EventRegistration
class TicketType
BaseModel <|-- Property
BaseModel <|-- AccommodationBooking
BaseModel <|-- Event
BaseModel <|-- EventRegistration
BaseModel <|-- TicketType
```

**Diagram sources**
- [base.py:46-83](file://app/models/base.py#L46-L83)

**Section sources**
- [base.py:28-83](file://app/models/base.py#L28-L83)

### Accommodation Domain: Property and Booking
- Property:
  - Ownership via dual FKs (owner_user_id, owner_org_id) with CHECK ensuring at least one owner.
  - Validated strings for property_type, listing_type, cancellation_policy, status, visibility, verification_status using CHECK constraints.
  - Indexes for city/country, status/is_active, price range, geolocation, owner, status, verified, owner/status.
  - Media integration via unified media service; legacy photo fallback supported.
  - Business timezone validation and local_today computation.

- Booking:
  - References property, room type, guest, host, assigned room, event participation.
  - Unique booking_reference and idempotency_key; indexes for property/dates, guest/status, status/created_at, dates, context, primary guest, booked_by, group, type, check_in/out, created_at.
  - CHECK constraints for valid dates, positive guests/rooms/nights/amounts/security deposit.
  - Payment and refund tracking with timezone-aware timestamps.
  - Policy snapshot JSON for immutable cancellation rules; fallback resolution for historical bookings.
  - Multi-guest/third-party support with owner identity, claim token hash, group booking fields.

```mermaid
flowchart TD
Start(["Create Booking"]) --> ValidateDates["Validate check_in < check_out"]
ValidateDates --> DatesValid{"Dates Valid?"}
DatesValid --> |No| Reject["Reject with error"]
DatesValid --> |Yes| SnapshotPolicy["Snapshot cancellation policy"]
SnapshotPolicy --> CreateRecord["Insert accommodation_bookings"]
CreateRecord --> SetReferences["Set property_id, host, guest, room_type"]
SetReferences --> GenerateRefs["Generate booking_reference and idempotency_key"]
GenerateRefs --> Commit["Commit transaction"]
Commit --> End(["Booking Created"])
```

**Diagram sources**
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)

**Section sources**
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)

### Events Domain: Event, TicketType, and Registration
- Event:
  - Public ID, slug, venue timezone, start/end dates, capacity, registration window, currency, featured flag.
  - Status transitions recorded in moderation log; soft-delete hierarchy distinguishes organiser archive vs admin deletion.
  - CHECK constraints ensure end_date >= start_date, registration window ordering, non-negative capacity, system owner sentinel.
  - Indexes for start_date, status/featured, slug, category, organizer/status, status/start, creator, organization, system, current_owner.

- TicketType:
  - Event-scoped ticket tiers with capacity, available seats, availability windows, active flag.
  - Index for event/is_active.

- EventRegistration:
  - Unique registration_ref, ticket_number, qr_token; composite uniqueness for event/user and event/email.
  - Extensive indexes for event/user, event/status, event/payment, event/ticket, user/status, created/event, checkin, ticket/status, payment/created, qr_token, email, phone, created.
  - CHECK constraint for non-negative registration fee.
  - Sequence-backed numbering for race-condition-free ticket numbers.

```mermaid
sequenceDiagram
participant Client as "Client"
participant API as "Events API"
participant Service as "Registration Service"
participant DB as "PostgreSQL"
Client->>API : POST /register
API->>Service : validate_event_and_ticket(event_id, ticket_type_id)
Service->>DB : Check capacity and registration window
DB-->>Service : Availability result
Service->>DB : Insert event_registrations with unique refs
DB-->>Service : Registration persisted
Service-->>API : Return registration_ref and qr_token
API-->>Client : 201 Created
```

**Diagram sources**
- [models.py:146-176](file://app/events/models.py#L146-L176)
- [models.py:654-676](file://app/events/models.py#L654-L676)

**Section sources**
- [models.py:146-176](file://app/events/models.py#L146-L176)
- [models.py:654-676](file://app/events/models.py#L654-L676)

### Identity, Organization, Wallet, and Transactions
- Identity and Organization:
  - Users and Organizations are referenced by properties, bookings, events, and wallets.
  - Public identifiers (UUID/string) are used for external exposure; internal BIGINT IDs are used for FKs.

- Wallet and Transactions:
  - Accounts owned by users or organizations; ledger entries track amounts, directions, statuses, and metadata.
  - Transaction references appear in bookings and registrations via wallet_txn_id.

Data validation rules:
- CHECK constraints enforce allowed strings for statuses, types, and numeric bounds.
- No PostgreSQL enum types; validated strings provide flexibility and portability.

Timezone handling:
- All DateTime columns are timezone-aware UTC.
- Presentation-time conversion to user timezones occurs only at the UI layer.

**Section sources**
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [models.py:146-176](file://app/events/models.py#L146-L176)

## Dependency Analysis
- Model dependencies:
  - Property depends on User and Organisation for ownership.
  - Booking depends on Property, RoomType, User (guest/host), and Event participation.
  - Event depends on User (organizer/approver/deleter) and Organisation context.
  - Registration depends on Event, TicketType, User/Guest, and optional attendee mapping.

- Migration dependencies:
  - Alembic env enforces UTC session before running migrations.
  - Online mode asserts UTC and configures autogeneration with foreign key constraint comparison.

```mermaid
graph LR
User["User"] --> Property["Property"]
Org["Organisation"] --> Property
Property --> Booking["AccommodationBooking"]
User --> Booking
Event --> Registration["EventRegistration"]
TicketType --> Registration
User --> Event
Org --> Event
User --> Account["WalletAccount"]
Org --> Account
Account --> Transaction["WalletTransaction"]
```

**Diagram sources**
- [property.py:91-137](file://app/accommodation/models/property.py#L91-L137)
- [booking.py:107-130](file://app/accommodation/models/booking.py#L107-L130)
- [models.py:146-176](file://app/events/models.py#L146-L176)

**Section sources**
- [env.py:145-164](file://migrations/env.py#L145-L164)

## Performance Considerations
- Indexing strategy:
  - Property: city/country, status/is_active, price range, geolocation, owner, status, verified, owner/status.
  - Booking: property/dates, guest/status, status/created_at, dates, context, primary guest, booked_by, group, type, check_in/out, created_at.
  - Event: start_date, status/featured, slug, category, organizer/status, status/start, creator, organization, system, current_owner.
  - Registration: multiple composite indexes for event/user, event/status, event/payment, event/ticket, user/status, created/event, checkin, ticket/status, payment/created, qr_token, email, phone, created.

- Large dataset considerations:
  - Use CHECK constraints to avoid expensive application-side validation.
  - Avoid naive datetime comparisons; always use aware UTC values.
  - Leverage sequence-backed numbering for high-throughput registration scenarios.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Timezone misconfiguration:
  - If PostgreSQL reports a non-UTC timezone, Alembic online migration will fail with an explicit RuntimeError. Ensure the database session timezone is set to UTC before running migrations.

- Testing database safety:
  - Migrations in testing mode require a dedicated PostgreSQL database ending in `_test` and must match TEST_DATABASE_URL configuration.

- Soft-delete queries:
  - Always filter by is_deleted=False unless querying archived/admin-deleted records explicitly.

- Enum validation errors:
  - CHECK constraints reject invalid string values; verify allowed values in model definitions before inserting.

**Section sources**
- [database_timezone.py:4-12](file://app/utils/database_timezone.py#L4-L12)
- [database_timezone.py:15-30](file://app/utils/database_timezone.py#L15-L30)
- [env.py:43-73](file://migrations/env.py#L43-L73)

## Conclusion
The Pamoja platform’s database design emphasizes robust integrity, clear ownership, and consistent timezone handling. The consolidated V1 baseline schema uses validated strings and CHECK constraints instead of PostgreSQL enums, ensuring portability and predictable behavior. Incremental Alembic migrations enforce UTC sessions and protect testing databases. Domain models define comprehensive indexes and constraints to support performance and correctness. Soft-delete filtering and archival rules preserve critical records while maintaining query clarity. Security controls include row-level permissions, audit trails, and compliance measures for financial and personal data.

[No sources needed since this section summarizes without analyzing specific files]