# Module Catalog

<cite>
**Referenced Files in This Document**
- [app.py](file://app.py)
- [config.py](file://app/config.py)
- [module_toggle_service.py](file://app/utils/module_toggle_service.py)
- [module_guard.py](file://app/utils/module_guard.py)
- [auth/__init__.py](file://app/auth/__init__.py)
- [auth/mobile_api.py](file://app/auth/mobile_api.py)
- [identity/models/__init__.py](file://app/identity/models/__init__.py)
- [identity/services/__init__.py](file://app/identity/services/__init__.py)
- [profile/routes.py](file://app/profile/routes.py)
- [kyc/routes.py](file://app/kyc/routes.py)
- [kyc/upgrade_routes.py](file://app/kyc/upgrade_routes.py)
- [accommodation/models/__init__.py](file://app/accommodation/models/__init__.py)
- [events/models.py](file://app/events/models.py)
- [events/README.md](file://app/events/README.md)
- [wallet/WALLET_ARCHITECTURE.md](file://app/wallet/WALLET_ARCHITECTURE.md)
- [wallet/ESCROW_ARCHITECTURE.md](file://app/wallet/ESCROW_ARCHITECTURE.md)
- [notifications/models.py](file://app/notifications/models.py)
- [user/routes.py](file://app/user/routes.py)
- [Documentation/PROFILE_KYC_SYSTEM.md](file://app/Documentation/PROFILE_KYC_SYSTEM.md)
- [Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md)
- [Documentation/ARCHITECTURE_PASS_5_FINAL.md](file://app/Documentation/ARCHITECTURE_PASS_5_FINAL.md)
- [IMPLEMENTATION_LOG.md](file://IMPLEMENTATION_LOG.md)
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
This module catalog documents the Pamoja platform’s major functional modules, their responsibilities, capabilities, and relationships. It emphasizes that each domain should remain independently useful while composing into joined-up journeys such as event registration plus accommodation and transport bookings, or wallet payments across services. The catalog also explains module activation and deactivation through a database-backed toggle system with environment defaults and owner-controlled overrides.

## Project Structure
Pamoja is organized by feature domains under `app/`, with shared infrastructure in `app/utils`, `app/models`, and configuration in `app/config.py`. The application entry point initializes Flask, Socket.IO, and environment-aware configuration. Feature flags are loaded from environment variables and merged with database overrides at runtime.

```mermaid
graph TB
A["Application Entry<br/>app.py"] --> B["Configuration Layer<br/>app/config.py"]
B --> C["Module Flags Defaults<br/>MODULE_FLAGS"]
C --> D["Database Overrides<br/>SystemConfig MODULE_FLAGS"]
D --> E["Runtime Merge<br/>ModuleToggleService"]
E --> F["Feature Guards<br/>module_guard.py"]
F --> G["Domain Blueprints<br/>auth, identity, profile, kyc,<br/>accommodation, events, transport,<br/>wallet, tourism, tournament,<br/>notifications, media, admin, audit"]
```

**Diagram sources**
- [app.py:32-43](file://app.py#L32-L43)
- [config.py:341-370](file://app/config.py#L341-L370)
- [module_toggle_service.py:19-80](file://app/utils/module_toggle_service.py#L19-L80)
- [module_guard.py:54-84](file://app/utils/module_guard.py#L54-L84)

**Section sources**
- [app.py:32-43](file://app.py#L32-L43)
- [config.py:230-370](file://app/config.py#L230-L370)
- [module_toggle_service.py:1-113](file://app/utils/module_toggle_service.py#L1-L113)
- [module_guard.py:1-120](file://app/utils/module_guard.py#L1-L120)

## Core Components
The following table maps package names to Pamoja capabilities and current responsibilities. Each module is designed to be independently useful and composable into cross-domain journeys.

| Package | Capability | Current Responsibility | Key Features | Relationships |
|---|---|---|---|---|
| `auth` | Account access and authentication | Identity, credentials, tokens, sessions, authorization policy, email/OTP flows, mobile login | Login/logout, MFA reconciliation, pending registration, OTP store, security policy hooks | Depends on identity models; integrates with notifications for account events |
| `identity` | Organizations, roles, permissions | Canonical user and organization model, memberships, roles, permissions, KYB/KYC hooks | Organization lifecycle, member roles, provider capabilities, compliance settings | Consumed by auth, admin, events, accommodation, transport, wallet |
| `profile` | Personal profiles | Public and private profile views, display info, role badges, stats | Public-safe profile rendering, own-profile editing gate, fan team fields | Reads identity and KYC status; surfaces in dashboard and templates |
| `kyc` | Verification workflows | National ID verification, selfie pairing, re-upload, upgrade flows, canonical identity sync | NIRA verification, manual review queue, accepted ID types, masked storage | Writes canonical identity; triggers notifications and audit records |
| `accommodation` | Property and stay operations | Properties, listings, bookings, policies, payments, guest identity, commissions | Instant/request booking modes, cancellation policies, group bookings, availability | Integrates with wallet for payments, events for assigned stays, notifications for updates |
| `transport` | Fleet and mobility | Driver profiles, vehicles, matching, dispatch, assignments, tracking | Offer TTL, stall timeout, candidate pool, schema enforcement, real-time tracking | Uses wallet for payments, notifications for assignment updates, geo for routing |
| `wallet` | Financial ledger and payments | Accounts, ledger entries, transactions, payment methods, escrow, limits | Double-entry ledger, daily/monthly limits, multi-currency, refund flow | Source of truth for all financial events; consumed by accommodation, events, transport |
| `tourism` | Experience services | Listings, destinations, content, analytics | Experience cards, public listing view, admin content management | Optional module; can integrate with events and accommodation packages |
| `events` | Gatherings and ticketing | Events, registrations, ticket tiers, groups, inventory, payments | Atomic capacity updates, optimistic locking, waitlist, organizer dashboards | Integrates with accommodation bridge, wallet for payments, notifications for attendee updates |
| `tournament` | Specialized tournament capability | Tournament mode toggles, fan context, match feed placeholders | Flag-driven UI, fan dashboard integration, config injection | Controlled by MODULE_FLAGS; composes with events and fan experience |
| `event_accommodation` | Integration layer | Bridges event assignments to accommodation bookings | Guest coordination, assignment-to-stay mapping, free/paid stays | Depends on events and accommodation; uses notifications and wallet references |
| `notifications` | Shared communications | Channel handlers, delivery, preferences, templates, module labels | Email/SMS channels, module icons/labels, event-driven dispatch | Consumed by all modules; provides consistent bell UI and module categorization |
| `media` | File services | Storage backends, processors, validators, metrics, admin routes | Local/OCI/S3 storage, virus scan, content moderation, perceptual hash, quotas | Used by accommodation photos, KYC documents, transport assets, event media |
| `admin` | Platform administration | Owner/staff/moderator tools, classification, trust settings, agent management | Role provisioning, feature flag toggling, compliance settings, audit export | Controls MODULE_FLAGS via SystemConfig; orchestrates cross-module governance |
| `audit/compliance` | Regulatory workflows | Forensic audit, comprehensive audit, AML checks, compliance logs | Immutable logs, retention policy, regulator timezones, working calendars | Audits auth, KYC, wallet, admin actions; supports compliance reporting |
| `fan/user/dashboard` | Customer experiences | Fan profile, user dashboard, recommended content, module visibility | Wallet banner, upcoming events, tourism listings, module-enabled panes | Aggregates data from events, accommodation, transport, wallet, notifications |

**Section sources**
- [auth/__init__.py:1-11](file://app/auth/__init__.py#L1-L11)
- [auth/mobile_api.py:357-390](file://app/auth/mobile_api.py#L357-L390)
- [identity/models/__init__.py:1-23](file://app/identity/models/__init__.py#L1-L23)
- [identity/services/__init__.py:1-10](file://app/identity/services/__init__.py#L1-L10)
- [profile/routes.py:32-65](file://app/profile/routes.py#L32-L65)
- [kyc/routes.py:676-746](file://app/kyc/routes.py#L676-L746)
- [kyc/upgrade_routes.py:370-402](file://app/kyc/upgrade_routes.py#L370-L402)
- [accommodation/models/__init__.py:1-42](file://app/accommodation/models/__init__.py#L1-L42)
- [events/models.py:1196-1227](file://app/events/models.py#L1196-L1227)
- [events/README.md:201-226](file://app/events/README.md#L201-L226)
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)
- [wallet/ESCROW_ARCHITECTURE.md:289-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L289-L315)
- [notifications/models.py:138-165](file://app/notifications/models.py#L138-L165)
- [user/routes.py:440-467](file://app/user/routes.py#L440-L467)
- [Documentation/PROFILE_KYC_SYSTEM.md:45-92](file://app/Documentation/PROFILE_KYC_SYSTEM.md#L45-L92)
- [Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:69-84](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L69-L84)
- [Documentation/ARCHITECTURE_PASS_5_FINAL.md:415-449](file://app/Documentation/ARCHITECTURE_PASS_5_FINAL.md#L415-L449)

## Architecture Overview
Pamoja’s architecture separates concerns by domain while enabling composition through well-defined interfaces. Authentication and identity provide foundational trust. Domain modules (accommodation, transport, events, tourism, tournament) expose services and routes. Wallet acts as the single source of truth for financial events. Notifications provide cross-cutting communication. Admin and audit/compliance govern and observe behavior. Module flags control runtime activation.

```mermaid
graph TB
subgraph "Identity Layer"
Auth["Auth<br/>credentials, sessions, MFA"]
Identity["Identity<br/>User, Organisation, Roles"]
Profile["Profile<br/>Public/Private Views"]
KYC["KYC<br/>Verification Workflows"]
end
subgraph "Domain Services"
Accommodation["Accommodation<br/>Properties, Bookings"]
Transport["Transport<br/>Fleet, Matching, Dispatch"]
Events["Events<br/>Registrations, Inventory"]
Tourism["Tourism<br/>Experiences"]
Tournament["Tournament<br/>Flag-Driven Mode"]
end
subgraph "Cross-Cutting"
Wallet["Wallet<br/>Ledger, Payments, Escrow"]
Notifications["Notifications<br/>Channels, Templates"]
Media["Media<br/>Storage, Processing"]
Admin["Admin<br/>Owner Tools, Classification"]
Audit["Audit/Compliance<br/>Forensic, AML"]
end
Auth --> Identity
Identity --> Profile
Identity --> KYC
Accommodation --> Wallet
Events --> Wallet
Transport --> Wallet
Events --> Accommodation
Tournament --> Events
Notifications --> Accommodation
Notifications --> Events
Notifications --> Transport
Media --> Accommodation
Media --> KYC
Media --> Transport
Admin --> Audit
Admin --> Notifications
Admin --> Wallet
```

**Diagram sources**
- [auth/__init__.py:1-11](file://app/auth/__init__.py#L1-L11)
- [identity/models/__init__.py:1-23](file://app/identity/models/__init__.py#L1-L23)
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)
- [notifications/models.py:138-165](file://app/notifications/models.py#L138-L165)
- [events/README.md:201-226](file://app/events/README.md#L201-L226)

## Detailed Component Analysis

### Auth Module
Primary responsibility: Provide secure account access, session management, token handling, and authorization policy hooks. It exposes thin routes and delegates flows to services. Mobile login reconciles MFA requirements and revokes stale sessions when needed.

Key features:
- Registration and login flows with OTP and email verification fallbacks
- Session management and device-bound tokens
- Security policy hooks for owner MFA enforcement
- Delegation and ownership boundaries

Relationships:
- Depends on identity models for users and roles
- Triggers notifications for account events
- Integrates with KYC for verification-gated access

```mermaid
sequenceDiagram
participant Client as "Mobile Client"
participant Auth as "Auth Mobile API"
participant Identity as "Identity Models"
participant Sessions as "Session Store"
participant Notify as "Notifications"
Client->>Auth : POST /auth/register
Auth->>Identity : Create User + Pending Registration
Auth->>Sessions : Issue OTP Token
Auth-->>Client : OTP Challenge
Client->>Auth : Submit OTP
Auth->>Identity : Verify Credentials
Auth->>Sessions : Create Session
Auth->>Notify : Send Account Event
Auth-->>Client : Login Result
```

**Diagram sources**
- [auth/mobile_api.py:357-390](file://app/auth/mobile_api.py#L357-L390)

**Section sources**
- [auth/__init__.py:1-11](file://app/auth/__init__.py#L1-L11)
- [auth/mobile_api.py:357-390](file://app/auth/mobile_api.py#L357-L390)

### Identity Module
Primary responsibility: Maintain canonical identities for individuals and organizations, including memberships, roles, and permissions. It enforces isolation so permissions granted in one organization do not leak to another.

Key features:
- Organization lifecycle and operational state
- Member-role assignments and direct permission overrides
- Provider capability codes and participation records
- Compliance settings and KYB/KYC hooks

Relationships:
- Consumed by auth for user context
- Used by admin for role provisioning
- Referenced by events, accommodation, and transport for ownership and authorization

```mermaid
classDiagram
class User {
+id
+public_id
+email
+role_names()
}
class Organisation {
+id
+org_id
+is_active
+is_operational
}
class OrganisationMember {
+user_id
+org_id
+is_active
}
class OrgUserRole {
+org_id
+role_code
}
class Permission {
+code
+description
}
class RolePermission {
+role_id
+permission_id
}
OrganisationMember --> Organisation : "belongs to"
OrganisationMember --> User : "links"
OrgUserRole --> OrganisationMember : "assigned by"
RolePermission --> Permission : "grants"
```

**Diagram sources**
- [identity/models/__init__.py:1-23](file://app/identity/models/__init__.py#L1-L23)
- [Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:69-84](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L69-L84)

**Section sources**
- [identity/models/__init__.py:1-23](file://app/identity/models/__init__.py#L1-L23)
- [identity/services/__init__.py:1-10](file://app/identity/services/__init__.py#L1-L10)
- [Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md:69-84](file://app/Documentation/UNIFIED_IDENTITY_CONTEXT_SPEC.md#L69-L84)

### Profile Module
Primary responsibility: Render public and private profile information safely. Public views exclude sensitive personal data, while authenticated owners see edit controls and completion indicators.

Key features:
- Public-safe profile display with avatar, bio, location, and role badges
- Own-profile editing gated by authentication
- Stats placeholders and fan team fields
- Tournament mode flag exposure

Relationships:
- Reads identity and KYC status
- Surfaces in dashboard and templates
- Composes with fan/user dashboard for aggregated experiences

**Section sources**
- [profile/routes.py:32-65](file://app/profile/routes.py#L32-L65)
- [Documentation/PROFILE_KYC_SYSTEM.md:45-92](file://app/Documentation/PROFILE_KYC_SYSTEM.md#L45-L92)

### KYC Module
Primary responsibility: Manage identity verification workflows, including national ID checks, selfie pairing, re-upload, and canonical identity synchronization. It enforces server-side guards against duplicate submissions and respects owner-configured accepted ID types.

Key features:
- NIRA verification with auto/manual review paths
- Masked ID storage and reference code persistence
- Upgrade flows and form validation
- Canonical identity write-back when approved

Relationships:
- Writes to canonical identity bank
- Triggers audit and notification events
- Influences profile verification badge and transaction limits

```mermaid
flowchart TD
Start(["KYC Submission"]) --> Validate["Validate ID Type + Number"]
Validate --> Guard{"Existing Record Under Review?"}
Guard --> |Yes| Block["Block Duplicate Submission"]
Guard --> |No| Verify["Run NIRA Verification"]
Verify --> Decision{"Auto Verified?"}
Decision --> |Yes| Approve["Set Status Verified"]
Decision --> |No| Manual["Queue Manual Review"]
Approve --> Sync["Write Canonical Identity"]
Manual --> Sync
Sync --> Persist["Persist KycRecord"]
Persist --> Notify["Trigger Notification"]
Notify --> End(["KYC Complete"])
Block --> End
```

**Diagram sources**
- [kyc/routes.py:676-746](file://app/kyc/routes.py#L676-L746)
- [kyc/upgrade_routes.py:370-402](file://app/kyc/upgrade_routes.py#L370-L402)

**Section sources**
- [kyc/routes.py:676-746](file://app/kyc/routes.py#L676-L746)
- [kyc/upgrade_routes.py:370-402](file://app/kyc/upgrade_routes.py#L370-L402)

### Accommodation Module
Primary responsibility: Manage properties, listings, bookings, policies, and guest identity. It supports instant and request-based booking modes, cancellation policies, group bookings, and commission tracking.

Key features:
- Property lifecycle and verification status
- Booking status history and payment method mapping
- Policy overrides and platform-level rules
- Guest identity profiles and host contact information

Relationships:
- Integrates with wallet for payment references
- Receives event-assigned stays via event_accommodation bridge
- Uses notifications for booking lifecycle updates
- Leverages media for property photos

**Section sources**
- [accommodation/models/__init__.py:1-42](file://app/accommodation/models/__init__.py#L1-L42)

### Transport Module
Primary responsibility: Handle fleet management, driver profiles, vehicle assignment, matching, dispatch, and real-time tracking. It enforces offer TTLs, stall timeouts, and schema adoption gates.

Key features:
- Candidate offering and recovery batches
- Matching windows and per-offer timeouts
- Vehicle ownership vs assignment separation
- Real-time location and route preview

Relationships:
- Uses wallet for payment settlement
- Sends notifications for assignment and status changes
- Integrates with geo for routing and service areas

**Section sources**
- [config.py:380-398](file://app/config.py#L380-L398)

### Wallet Module
Primary responsibility: Serve as the single source of truth for financial events, maintaining accounts, ledger entries, transactions, and payment methods. It enforces limits, refunds, and escrow where applicable.

Key features:
- Double-entry ledger with immutable transaction records
- Daily/monthly limits and multi-currency support
- Refund and conversion flows
- Escrow accounts and platform fund management

Relationships:
- Consumed by accommodation, events, and transport for payment references
- Provides audit trail for regulatory compliance
- Exposes APIs for balance and transaction queries

```mermaid
graph LR
Accommodation["Accommodation Booking"] --> Txn["TransactionModel"]
Events["Event Registration"] --> Txn
Transport["Transport Booking"] --> Txn
Txn --> Ledger["LedgerEntryModel"]
Ledger --> Balance["AccountBalance"]
Txn --> PaymentRef["PaymentReference"]
```

**Diagram sources**
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)

**Section sources**
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)
- [wallet/ESCROW_ARCHITECTURE.md:289-315](file://app/wallet/ESCROW_ARCHITECTURE.md#L289-L315)

### Tourism Module
Primary responsibility: Provide experience listings, destinations, and content management. It is an optional module controlled by feature flags and can compose with events and accommodation for packaged offerings.

Key features:
- Public listing view with pagination
- Admin content and destination management
- Analytics endpoints and settings

Relationships:
- Can link to events and accommodation packages
- Uses notifications for promotional updates

**Section sources**
- [config.py:341-370](file://app/config.py#L341-L370)

### Events Module
Primary responsibility: Manage events, registrations, ticket tiers, groups, and inventory with concurrency-safe capacity updates. It supports waitlists, organizer dashboards, and signal-based integrations.

Key features:
- Atomic SQL updates and optimistic locking
- Unlimited vs limited capacity handling
- Group membership without granting organizer authority
- Organizer and attendee dashboards

Relationships:
- Bridges to accommodation for assigned stays
- Uses wallet for payment references
- Emits notifications for registration lifecycle

**Section sources**
- [events/models.py:1196-1227](file://app/events/models.py#L1196-L1227)
- [events/README.md:201-226](file://app/events/README.md#L201-L226)

### Tournament Module
Primary responsibility: Provide a specialized tournament mode that influences UI and fan experience. It is controlled by MODULE_FLAGS and integrates with the fan dashboard and events.

Key features:
- Flag-driven tournament_mode context
- Fan dashboard conditional blocks
- Configuration injection into templates

Relationships:
- Composes with events and fan/user dashboard
- Controlled by admin via feature flags

**Section sources**
- [Documentation/ARCHITECTURE_PASS_5_FINAL.md:415-449](file://app/Documentation/ARCHITECTURE_PASS_5_FINAL.md#L415-L449)

### Event Accommodation Integration
Primary responsibility: Bridge event assignments to accommodation bookings, supporting free and paid stays, guest coordination, and host contact information.

Key features:
- Assignment-to-stay mapping
- Free stay labeling and pricing metadata
- Host contact exposure for community hosts

Relationships:
- Depends on events and accommodation
- Uses notifications and wallet references

**Section sources**
- [events/README.md:201-226](file://app/events/README.md#L201-L226)

### Notifications Module
Primary responsibility: Provide shared communication channels, templates, and module-specific labels/icons for the notification bell. It decouples senders from delivery mechanisms.

Key features:
- Channel handlers for email and SMS
- Module labels and icons for UI categorization
- Event-driven dispatch and preferences

Relationships:
- Consumed by all modules for lifecycle updates
- Provides consistent UX across domains

**Section sources**
- [notifications/models.py:138-165](file://app/notifications/models.py#L138-L165)

### Media Module
Primary responsibility: Manage file storage, processing, validation, and metrics across modules. It supports local, OCI, and S3 backends with virus scanning and content moderation.

Key features:
- Per-module upload policies and role restrictions
- Quotas and perceptual hashing
- Admin routes and metrics

Relationships:
- Used by accommodation, KYC, transport, and events
- Enforced by admin policies

**Section sources**
- [config.py:498-604](file://app/config.py#L498-L604)

### Admin Module
Primary responsibility: Provide owner, staff, and moderator tools for classification, trust settings, agent management, and feature flag control. It orchestrates cross-module governance and compliance.

Key features:
- Role provisioning and classification
- Feature flag toggling via SystemConfig
- Compliance settings and audit export

Relationships:
- Controls MODULE_FLAGS and SYSTEM_CONFIG
- Audits actions and sends notifications

**Section sources**
- [IMPLEMENTATION_LOG.md:10-27](file://IMPLEMENTATION_LOG.md#L10-L27)

### Audit/Compliance Module
Primary responsibility: Maintain forensic and comprehensive audit logs, AML checks, and compliance settings. It supports regulator timezones and working calendars.

Key features:
- Immutable audit records with retention
- AML regulatory models and services
- Timezone-aware reporting

Relationships:
- Observes auth, KYC, wallet, and admin actions
- Supports compliance reporting and alerts

**Section sources**
- [config.py:400-412](file://app/config.py#L400-L412)

### Fan/User/Dashboard Module
Primary responsibility: Aggregate customer experiences across modules, showing wallet banners, upcoming events, tourism listings, and module-enabled panes. It adapts to user roles and module flags.

Key features:
- Dashboard mode selection and shell context
- Module visibility based on flags
- Recommended content and priority actions

Relationships:
- Aggregates data from events, accommodation, transport, wallet, notifications
- Reflects MODULE_FLAGS in UI

**Section sources**
- [user/routes.py:440-467](file://app/user/routes.py#L440-L467)

## Dependency Analysis
Modules depend on identity and auth for trust, on wallet for financial truth, and on notifications for communication. Domain modules compose through explicit integration points rather than tight coupling. Feature flags gate optional modules at runtime.

```mermaid
graph TB
Identity["Identity"] --> Auth["Auth"]
Auth --> Profile["Profile"]
Identity --> KYC["KYC"]
Events["Events"] --> Accommodation["Accommodation"]
Events --> Wallet["Wallet"]
Accommodation --> Wallet
Transport["Transport"] --> Wallet
Tourism["Tourism"] --> Events
Tournament["Tournament"] --> Events
Notifications["Notifications"] --> Events
Notifications --> Accommodation
Notifications --> Transport
Media["Media"] --> Accommodation
Media --> KYC
Media --> Transport
Admin["Admin"] --> Notifications
Admin --> Wallet
Audit["Audit/Compliance"] --> Admin
```

**Diagram sources**
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)
- [notifications/models.py:138-165](file://app/notifications/models.py#L138-L165)
- [events/README.md:201-226](file://app/events/README.md#L201-L226)

**Section sources**
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)
- [notifications/models.py:138-165](file://app/notifications/models.py#L138-L165)
- [events/README.md:201-226](file://app/events/README.md#L201-L226)

## Performance Considerations
- Use database-backed module flags to avoid frequent reloads; merge defaults with overrides once per request via middleware.
- Prefer atomic SQL updates and optimistic locking for high-concurrency domains like events and transport.
- Keep wallet as the single source of truth to avoid redundant financial reads across modules.
- Apply rate limiting and idempotency headers for external-facing endpoints.
- Cache module status in templates using safe helpers to prevent repeated lookups.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- If a module appears disabled, verify MODULE_FLAGS in SystemConfig and ensure the toggle was saved by an authorized role.
- Check that environment variables for feature flags do not conflict with database overrides; external exports always win over .env files.
- For KYC submission failures, confirm accepted ID types and existing record guards to avoid duplicates.
- For wallet integration issues, ensure every module stores only `wallet_txn_id` and reads amounts/status from TransactionModel.
- For navigation links to disabled modules, use safe_url helpers to render module-disabled pages instead of broken URLs.

**Section sources**
- [module_toggle_service.py:94-113](file://app/utils/module_toggle_service.py#L94-L113)
- [module_guard.py:11-52](file://app/utils/module_guard.py#L11-L52)
- [kyc/routes.py:676-746](file://app/kyc/routes.py#L676-L746)
- [wallet/WALLET_ARCHITECTURE.md:296-321](file://app/wallet/WALLET_ARCHITECTURE.md#L296-L321)

## Conclusion
Pamoja’s modules are designed to be independently useful while composing into joined-up journeys. Identity and auth establish trust; domain modules deliver core capabilities; wallet centralizes financial truth; notifications unify communication; admin and audit/compliance govern and observe. Database-backed feature flags enable safe activation and deactivation, ensuring domains remain robust whether used alone or together.

[No sources needed since this section summarizes without analyzing specific files]