# Attendee Coordination API

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/events/routes.py)
- [services.py](file://app/events/services.py)
- [guest_management.py](file://app/events/guest_management.py)
- [attendees.html](file://templates/events/organizer/attendees.html)
- [scanner.html](file://templates/events/organizer/scanner.html)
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
This document provides comprehensive API documentation for attendee coordination endpoints used during event check-in, QR code validation, attendance tracking, and guest management. It covers HTTP methods, URL patterns, request/response schemas, authorization rules, state transitions, and performance considerations for high-volume entry scenarios. Practical client implementation examples are included for mobile check-in workflows, barcode scanning integration, and live attendance dashboards.

## Project Structure
Attendee coordination is implemented across the events module:
- Routes define HTTP endpoints for check-in, stats, registration lookup, and guest operations.
- Services implement business logic including QR signature verification, attendance state transitions, and QR code generation.
- Guest management routes provide account-independent guest lifecycle operations with granular permissions and audit logging.
- Templates demonstrate front-end usage for staff scanner UIs and organizer attendee lists.

```mermaid
graph TB
subgraph "Frontend"
A["Organizer Attendee List<br/>attendees.html"]
B["Staff Scanner UI<br/>scanner.html"]
end
subgraph "Flask Events Module"
R["Event Routes<br/>routes.py"]
S["Event Service<br/>services.py"]
G["Guest Management Routes<br/>guest_management.py"]
end
subgraph "Data & External"
DB["Event Registration Store"]
AUD["Forensic Audit"]
end
A --> R
B --> R
R --> S
R --> G
S --> DB
G --> AUD
```

**Diagram sources**
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [guest_management.py:72-106](file://app/events/guest_management.py#L72-L106)
- [attendees.html:205-246](file://templates/events/organizer/attendees.html#L205-L246)
- [scanner.html:144-169](file://templates/events/organizer/scanner.html#L144-L169)

**Section sources**
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [guest_management.py:72-106](file://app/events/guest_management.py#L72-L106)
- [attendees.html:205-246](file://templates/events/organizer/attendees.html#L205-L246)
- [scanner.html:144-169](file://templates/events/organizer/scanner.html#L144-L169)

## Core Components
- Check-in endpoint: Accepts a signed QR token, validates it, enforces event expiry and duplicate check-in rules, updates attendance status, and returns attendee details.
- Real-time check-in statistics: Aggregates totals and recent check-ins for dashboards.
- Guest management: Account-independent guest CRUD, import, linking to accounts, merging, journey view, and notifications with granular permissions and forensic audit.
- Frontend integrations: Organizer attendee list and staff scanner UIs that call the check-in and stats APIs.

**Section sources**
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)
- [attendees.html:205-246](file://templates/events/organizer/attendees.html#L205-L246)
- [scanner.html:144-169](file://templates/events/organizer/scanner.html#L144-L169)

## Architecture Overview
The check-in flow uses a signed QR token containing a payload and HMAC signature. The route extracts the token, delegates to the service for cryptographic verification and business checks, then persists the check-in and returns a compact attendee summary. Stats are computed from the registration store and exposed for real-time dashboards.

```mermaid
sequenceDiagram
participant Client as "Mobile / Staff App"
participant Route as "Check-in Route<br/>routes.py"
participant Service as "EventService.check_in_attendee<br/>services.py"
participant DB as "Registration Store"
participant Audit as "Forensic Audit"
Client->>Route : POST /api/checkin {qr_token}
Route->>Route : Rate limit guard
Route->>Service : validate_and_checkin(qr_token, user_id)
Service->>DB : Lookup registration by registration_ref
Service->>Service : Verify HMAC signature + event expiry + duplicate check-in
Service->>DB : Update status=checked_in, checked_in_at, checked_in_by_id
Service-->>Route : success, message, attendee
Route-->>Client : {success,message,attendee}
Note over Service,Audit : Optional audit logging for compliance
```

**Diagram sources**
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [services.py:1826-1921](file://app/events/services.py#L1826-L1921)

## Detailed Component Analysis

### Check-in Verification and Attendance Tracking
- Endpoint: POST /api/checkin
- Authentication: Required (login_required).
- Request body: JSON object with qr_token string.
- Response: JSON with success flag, message, and optional attendee summary.
- Validation rules:
  - Token must be present.
  - HMAC signature must match server secret; tampered tokens are rejected.
  - Event must not be expired beyond configured grace period.
  - Duplicate check-in is prevented; already checked-in registrations return an error.
- State transition: confirmed -> checked_in; recorded timestamp and operator user ID.

```mermaid
flowchart TD
Start(["POST /api/checkin"]) --> Extract["Extract qr_token from JSON"]
Extract --> Exists{"Token present?"}
Exists -- No --> Err400["Return 400 Missing qr_token"]
Exists -- Yes --> Validate["Validate HMAC signature"]
Validate --> Valid{"Signature valid?"}
Valid -- No --> ErrInvalid["Return 400 Invalid or tampered QR code"]
Valid -- Yes --> Lookup["Lookup registration by registration_ref"]
Lookup --> Found{"Registration found?"}
Found -- No --> ErrNotFound["Return 400 Invalid QR code"]
Found -- Yes --> Expiry{"Event expired?"}
Expiry -- Yes --> ErrExpired["Return 400 Ticket expired"]
Expiry -- No --> Dup{"Already checked_in?"}
Dup -- Yes --> ErrDup["Return 400 Already checked in"]
Dup -- No --> Update["Set status=checked_in,<br/>checked_in_at, checked_in_by_id"]
Update --> Success["Return success + attendee summary"]
```

**Diagram sources**
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [services.py:1826-1921](file://app/events/services.py#L1826-L1921)

**Section sources**
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [services.py:1826-1921](file://app/events/services.py#L1826-L1921)

### Real-time Check-in Statistics
- Endpoint: GET /api/<event_slug>/checkin-stats
- Authentication: Required (login_required).
- Authorization: Event owner or system admin.
- Response: JSON with total_registered, total_checked_in, and recent_checkins array.
- Usage: Polling or WebSocket-driven dashboard updates.

```mermaid
sequenceDiagram
participant Dashboard as "Live Dashboard"
participant Route as "Stats Route<br/>routes.py"
participant DB as "Registration Store"
Dashboard->>Route : GET /api/{slug}/checkin-stats
Route->>Route : Resolve event + permission check
Route->>DB : Count confirmed+checked_in
Route->>DB : Count checked_in
Route->>DB : Fetch last 10 checked_in rows
DB-->>Route : Counts + recent
Route-->>Dashboard : {total_registered,total_checked_in,recent_checkins}
```

**Diagram sources**
- [routes.py:1297-1343](file://app/events/routes.py#L1297-L1343)

**Section sources**
- [routes.py:1297-1343](file://app/events/routes.py#L1297-L1343)

### QR Code Generation and Validation
- QR generation: Service builds a QR image from a signed token composed of payload and HMAC signature.
- Payload format: Contains registration reference; signature ensures integrity.
- Validation: Server recomputes expected signature and compares using constant-time comparison.

```mermaid
classDiagram
class EventService {
+check_in_attendee(qr_token, user_id) tuple
+_generate_qr_code(qr_token, registration_ref) string
}
class QRValidation {
+verify_signature(payload, provided_sig) bool
+lookup_registration(registration_ref) EventRegistration
}
EventService --> QRValidation : "uses"
```

**Diagram sources**
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)

**Section sources**
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)

### Guest Management Endpoints
Guest management supports account-independent guests linked to events via EventGuest and EventRegistration. All mutating actions require granular permissions and emit forensic audit facts.

- Create guest: POST /{event_ref}/guests
  - Body: full_name, email, phone (optional), nationality (optional)
  - Response: 201 with guest_ref, full_name, email
- Edit guest: PUT /{event_ref}/guests/{guest_ref}
  - Body: fields to update (full_name, email, phone, nationality)
  - Response: success, changed boolean
- Archive guest: POST /{event_ref}/guests/{guest_ref}/archive
  - Response: archived boolean
- Import guests: POST /{event_ref}/guests/import
  - Body: CSV text or multipart file key "file"
  - Response: succeeded, failed, errors (first 20)
- Link guest account: POST /{event_ref}/guests/{guest_ref}/link
  - Body: create_account boolean, email
  - Response: guest_ref, user_id
- Merge guest: POST /{event_ref}/guests/{guest_ref}/merge
  - Body: target_user_id or target_email
  - Response: guest_ref, user_id
- Guest journey: GET /{event_ref}/guests/{guest_ref}/journey
  - Response: success, guest info, registration (nullable), capabilities, exceptions
- Notify guest: POST /{event_ref}/guests/{guest_ref}/notify
  - Body: title, message
  - Response: success, result per guest
- Bulk notify: POST /{event_ref}/guests/notify
  - Body: title, message, guest_refs (optional)
  - Response: success, succeeded, failed, results (first 50)

```mermaid
flowchart TD
A["Create/Edit/Archive/Import Guests"] --> P["Permission Gate<br/>guest.*"]
B["Link/Merge Guest"] --> P
C["Journey View"] --> P
D["Notify/Bulk Notify"] --> P
P --> Q["Database Mutation"]
Q --> F["Forensic Audit Log"]
```

**Diagram sources**
- [guest_management.py:72-106](file://app/events/guest_management.py#L72-L106)
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)

**Section sources**
- [guest_management.py:135-505](file://app/events/guest_management.py#L135-L505)

### Frontend Integration Examples
- Organizer attendee list:
  - Calls POST /api/checkin with qr_token from data attributes.
  - Displays success/error messages and reloads page on success.
- Staff scanner UI:
  - Sends qr_token and event_id to backend.
  - Updates result banner and refreshes stats immediately after successful check-in.

```mermaid
sequenceDiagram
participant UI as "Attendee List UI"
participant API as "POST /api/checkin"
UI->>API : {qr_token}
API-->>UI : {success,message}
UI->>UI : Show alert / reload
```

**Diagram sources**
- [attendees.html:205-246](file://templates/events/organizer/attendees.html#L205-L246)
- [scanner.html:144-169](file://templates/events/organizer/scanner.html#L144-L169)

**Section sources**
- [attendees.html:205-246](file://templates/events/organizer/attendees.html#L205-L246)
- [scanner.html:144-169](file://templates/events/organizer/scanner.html#L144-L169)

## Dependency Analysis
- Routes depend on:
  - EventService for check-in logic and QR utilities.
  - Permission helpers for event ownership and system admin checks.
  - Database models for Event and EventRegistration.
- Services depend on:
  - Cryptographic libraries for HMAC verification.
  - QR code library for image generation.
  - Timezone and date utilities for event expiry checks.
- Guest management depends on:
  - ForensicAuditService for audit logging.
  - NotificationService for best-effort delivery.

```mermaid
graph LR
R["routes.py"] --> S["services.py"]
R --> M["guest_management.py"]
S --> DB["EventRegistration"]
M --> AUD["ForensicAuditService"]
M --> NOTI["NotificationService"]
```

**Diagram sources**
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [guest_management.py:72-106](file://app/events/guest_management.py#L72-L106)

**Section sources**
- [routes.py:1269-1343](file://app/events/routes.py#L1269-L1343)
- [services.py:1826-1931](file://app/events/services.py#L1826-L1931)
- [guest_management.py:72-106](file://app/events/guest_management.py#L72-L106)

## Performance Considerations
- Rate limiting:
  - Check-in endpoint applies per-user rate limiting (e.g., 60 requests per 60 seconds). If Redis is unavailable, requests are allowed but logged.
- Idempotency:
  - Registration paths use Redis-backed idempotency keys to prevent duplicate processing; database constraints act as fallback.
- Availability caching:
  - Event availability snapshots can be cached in Redis with singleflight to avoid stampedes at sale-open time.
- Query optimization:
  - Stats endpoint performs targeted counts and limits recent check-ins to 10 rows.
- Best practices for high-volume check-in:
  - Use short polling intervals (e.g., 2–5 seconds) for dashboards.
  - Batch UI updates and debounce rapid scans.
  - Ensure QR tokens are pre-generated and stored securely; avoid regenerating on every scan.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing qr_token:
  - Ensure POST body includes qr_token; GET path expects query param token.
- Invalid or tampered QR code:
  - Verify HMAC signature matches server secret; regenerate QR if corrupted.
- Ticket expired:
  - Event end_date plus grace period has passed; do not allow further check-ins.
- Already checked in:
  - Prevent duplicate check-ins; inform staff and log incident.
- Forbidden or unauthorized:
  - Confirm login session and role (event owner/system admin) for stats and organizer pages.
- Rate limited:
  - Reduce scan frequency; implement backoff in client.

**Section sources**
- [routes.py:1269-1294](file://app/events/routes.py#L1269-L1294)
- [services.py:1826-1921](file://app/events/services.py#L1826-L1921)

## Conclusion
The Attendee Coordination API provides secure, auditable, and performant endpoints for check-in, QR validation, attendance tracking, and guest management. By combining cryptographic token verification, strict authorization, and concise response schemas, it supports robust mobile check-in workflows and real-time dashboards suitable for high-volume event entry.

[No sources needed since this section summarizes without analyzing specific files]