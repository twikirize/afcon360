# Document Verification Workflow

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/kyc/routes.py)
- [models.py](file://app/kyc/models.py)
- [services.py](file://app/kyc/services.py)
- [nira_verification.py](file://app/kyc/nira_verification.py)
- [selfie_pair.py](file://app/kyc/selfie_pair.py)
- [selfie-capture.js](file://static/js/modules/user/selfie-capture.js)
- [validators.py](file://app/media/validators.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [tasks.py](file://app/media/tasks.py)
- [BACKLOG.md](file://BACKLOG.md)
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
This document explains the end-to-end document verification workflow for identity documents, selfie capture, and compliance review. It covers supported document types, upload validation, processing, manual review, status tracking, data retention considerations, privacy controls, and audit requirements. The goal is to make the system understandable for both technical and non-technical readers while remaining grounded in the actual implementation.

## Project Structure
The KYC module is organized around Flask routes, a service layer, models, specialized verification helpers, and cross-device selfie pairing. Media handling and validation are provided by a shared media subsystem.

```mermaid
graph TB
subgraph "KYC Module"
R["kyc/routes.py"]
S["kyc/services.py"]
M["kyc/models.py"]
N["kyc/nira_verification.py"]
P["kyc/selfie_pair.py"]
end
subgraph "Media Subsystem"
V["media/validators.py"]
C["media/utils/content_moderator.py"]
T["media/tasks.py"]
end
subgraph "Frontend"
J["static/js/modules/user/selfie-capture.js"]
end
R --> S
R --> M
R --> N
R --> P
R --> V
R --> C
R --> T
J --> R
P --> R
```

**Diagram sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [validators.py:1-37](file://app/media/validators.py#L1-L37)
- [content_moderator.py:43-73](file://app/media/utils/content_moderator.py#L43-L73)
- [tasks.py:207-252](file://app/media/tasks.py#L207-L252)
- [selfie-capture.js:1-210](file://static/js/modules/user/selfie-capture.js#L1-L210)

**Section sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [validators.py:1-37](file://app/media/validators.py#L1-L37)
- [content_moderator.py:43-73](file://app/media/utils/content_moderator.py#L43-L73)
- [tasks.py:207-252](file://app/media/tasks.py#L207-L252)
- [selfie-capture.js:1-210](file://static/js/modules/user/selfie-capture.js#L1-L210)

## Core Components
- Identity document upload and validation: Accepts individual or organization submissions, validates allowed document types, persists files through the media service, and creates KYC records.
- Selfie capture and pairing: WebRTC camera capture with quality feedback, optional file upload fallback, and cross-device QR pairing for camera-less devices.
- National ID verification: Format validation, watchlist checks, optional auto-verification flag, and manual review queueing.
- Manual review and status tracking: Admin and provider dashboards, pending queues, bulk actions, and user-facing status endpoints.
- Audit and compliance logging: Forensic audit logs, optional compliance logger integration, and signals for notifications.

**Section sources**
- [routes.py:52-70](file://app/kyc/routes.py#L52-L70)
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [selfie-capture.js:1-210](file://static/js/modules/user/selfie-capture.js#L1-L210)

## Architecture Overview
The verification flow begins at the KYC upload route, which validates inputs, saves uploaded files via the media service, and creates a KYC record. For national ID submissions, format and watchlist checks run before persisting the record. Selfies can be captured live, uploaded as files, or paired from a companion device. Reviewers access pending queues and update statuses; approvals backfill canonical profile facts and emit notifications.

```mermaid
sequenceDiagram
participant User as "User Browser"
participant Routes as "kyc/routes.py"
participant Media as "MediaService"
participant Service as "kyc/services.py"
participant Model as "kyc/models.py"
participant NIRA as "nira_verification.py"
participant Pair as "kyc/selfie_pair.py"
User->>Routes : POST /kyc/verify/upload
Routes->>Media : Save document/selfie
Media-->>Routes : URL reference
alt Selfie-only submission
Routes->>Service : submit_kyc(selfie_url)
else Identity document submission
Routes->>NIRA : verify_national_id(id_number)
NIRA-->>Routes : format + watchlist result
Routes->>Service : submit_kyc(document_url, selfie_url)
end
Service->>Model : Create KycRecord (pending)
Note over Service,Model : Record queued for manual review
User->>Pair : GET /kyc/selfie/pair (QR)
Pair-->>User : Token + QR
User->>Pair : POST /kyc/selfie/companion/upload
Pair-->>User : ready
User->>Routes : Submit with selfie_pair_nonce
Routes->>Pair : consume_pair(nonce, user_id)
Pair-->>Routes : selfie URL
Routes->>Service : submit_kyc(final selfie_url)
```

**Diagram sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)

## Detailed Component Analysis

### Identity Document Upload and Validation
- Supported document types include national_id, passport, driver_license, voter_card, plus evidence-only types such as proof_of_address, tin, income_source, and bank_reference. Identity-bearing types require a selfie; evidence-only types do not.
- Accepted types are governed by configuration; disabled types are rejected at the route.
- Uploaded files are validated and persisted via the media service, which sniffs real content types using magic bytes and enforces module allow-lists.
- Duplicate and re-submission guards prevent multiple open reviews for the same document type and block re-acceptance of already verified types unless a compliance-requested replacement link is used.

```mermaid
flowchart TD
Start(["POST /kyc/verify/upload"]) --> CheckType{"id_type accepted?"}
CheckType --> |No| Reject["Reject unsupported type"]
CheckType --> |Yes| CheckVerified{"Already verified type?"}
CheckVerified --> |Yes| RedirectReupload["Redirect to compliance replacement link"]
CheckVerified --> |No| CheckOpen{"Open review exists?"}
CheckOpen --> |Yes| BlockDuplicate["Block duplicate submission"]
CheckOpen --> |No| SaveFiles["Save document/selfie via MediaService"]
SaveFiles --> ValidateSelfie{"Identity doc requires selfie?"}
ValidateSelfie --> |Yes & missing| RequireSelfie["Require selfie capture/upload/pairing"]
ValidateSelfie --> |No or present| CreateRecord["Create KycRecord (pending)"]
CreateRecord --> End(["Status: pending"])
```

**Diagram sources**
- [routes.py:1410-1520](file://app/kyc/routes.py#L1410-L1520)
- [validators.py:1-37](file://app/media/validators.py#L1-L37)

**Section sources**
- [routes.py:52-70](file://app/kyc/routes.py#L52-L70)
- [routes.py:1410-1520](file://app/kyc/routes.py#L1410-L1520)
- [validators.py:1-37](file://app/media/validators.py#L1-L37)

### Selfie Capture and Cross-Device QR Pairing
- WebRTC camera integration provides live preview, framing guidance, and client-side quality analysis. If the camera is unavailable, users can upload a photo instead.
- Captured selfies are converted to JPEG base64 data URLs and either injected into the form or sent directly. Server-side decoding persists them via the media service.
- Cross-device pairing allows camera-less devices to complete the selfie by scanning a QR code. A short-lived, single-use token binds the session to the owner’s public ID. The phone uploads the selfie without login; the desktop polls until ready and consumes the selfie exactly once during KYC submission.

```mermaid
sequenceDiagram
participant Desktop as "Desktop Browser"
participant Pair as "kyc/selfie_pair.py"
participant Phone as "Phone Companion"
participant Media as "MediaService"
Desktop->>Pair : POST /kyc/selfie/pair
Pair-->>Desktop : token, nonce, QR
Desktop->>Pair : GET /kyc/selfie/companion/status?nonce
Pair-->>Desktop : pending
Phone->>Pair : POST /kyc/selfie/companion/upload (token, selfie_data_url)
Pair->>Media : Persist selfie under owner_public_id
Media-->>Pair : media URL
Pair-->>Phone : ok
Desktop->>Pair : GET /kyc/selfie/companion/status?nonce
Pair-->>Desktop : ready
Desktop->>Pair : consume_pair(nonce, user_id)
Pair-->>Desktop : selfie URL consumed
```

**Diagram sources**
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)
- [selfie-capture.js:106-210](file://static/js/modules/user/selfie-capture.js#L106-L210)

**Section sources**
- [selfie_pair.py:1-39](file://app/kyc/selfie_pair.py#L1-L39)
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)
- [selfie-capture.js:1-210](file://static/js/modules/user/selfie-capture.js#L1-L210)

### National ID Processing Pipeline
- Format validation ensures the National Identification Number follows the expected pattern.
- Watchlist checks compute a risk score and recommended action. High-risk recommendations block further processing.
- Optional auto-verification can approve valid-format IDs when enabled by configuration; otherwise, records enter manual review.
- Compliance reports are generated and audit events logged.

```mermaid
flowchart TD
Start(["submit_national_id"]) --> ValidateFormat["validate_nin_format"]
ValidateFormat --> Valid{"Valid format?"}
Valid --> |No| Error["Return format error"]
Valid --> |Yes| Watchlist["check_id_against_watchlist"]
Watchlist --> Risk{"Recommended action?"}
Risk --> |block_and_investigate| Block["Block submission"]
Risk --> |other| AutoVerify{"Auto-verify enabled?"}
AutoVerify --> |Yes| Approve["Set status verified"]
AutoVerify --> |No| Manual["Set status manual_review"]
Approve --> Persist["Persist KycRecord + report"]
Manual --> Persist
Persist --> End(["Queue for review or approved"])
```

**Diagram sources**
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [routes.py:699-790](file://app/kyc/routes.py#L699-L790)

**Section sources**
- [nira_verification.py:48-136](file://app/kyc/nira_verification.py#L48-L136)
- [routes.py:699-790](file://app/kyc/routes.py#L699-L790)

### Verification Queue, Manual Review, and Status Tracking
- Pending records are retrieved for admin and provider dashboards. Bulk actions allow approvers to approve or reject multiple records.
- Status computation maps database states to UI stages: submitted, processing, verified, and rejected.
- Approval backfills missing canonical profile facts (date of birth, nationality, address) from approved evidence without overwriting existing values. Rejection updates profile status and rejection reasons.
- Signals notify users and administrators on submission, approval, and rejection.

```mermaid
classDiagram
class KycRecord {
+user_id
+record_type
+document_type
+id_type
+id_number
+document_url
+selfie_url
+status
+risk_score
+scope
+raw_response
+calculate_enhanced_risk()
+is_expiring_soon(days)
}
class KycService {
+submit_kyc(...)
+approve_kyc(record_id, reviewer_id)
+reject_kyc(record_id, reviewer_id, reason)
+get_pending_kyc(limit)
+get_user_verification_status(user_id)
}
KycService --> KycRecord : "creates/updates"
```

**Diagram sources**
- [models.py:11-89](file://app/kyc/models.py#L11-L89)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [services.py:288-421](file://app/kyc/services.py#L288-L421)

**Section sources**
- [routes.py:794-912](file://app/kyc/routes.py#L794-L912)
- [services.py:288-421](file://app/kyc/services.py#L288-L421)
- [services.py:537-652](file://app/kyc/services.py#L537-L652)

### File Format Requirements and Size Constraints
- Content type sniffing uses magic-byte signatures to detect JPEG, PNG, WebP, PDF, HEIC, and HEIF. Client-declared types are not trusted.
- Brightness and aspect ratio checks provide basic fraud and spam resistance. Extremely dark or bright images may be flagged.
- Selfie data URL size is bounded by a configurable limit; oversized payloads are rejected before persistence.

```mermaid
flowchart TD
Upload["File received"] --> Sniff["Sniff MIME via magic bytes"]
Sniff --> Allowed{"Module allow-list OK?"}
Allowed --> |No| Reject["Reject invalid type"]
Allowed --> |Yes| Moderation["Brightness + aspect ratio checks"]
Moderation --> Pass{"Checks pass?"}
Pass --> |No| Flag["Flag or reject based on policy"]
Pass --> |Yes| Persist["Persist via MediaService"]
```

**Diagram sources**
- [validators.py:1-37](file://app/media/validators.py#L1-L37)
- [content_moderator.py:43-73](file://app/media/utils/content_moderator.py#L43-L73)
- [selfie_pair.py:396-398](file://app/kyc/selfie_pair.py#L396-L398)

**Section sources**
- [validators.py:1-37](file://app/media/validators.py#L1-L37)
- [content_moderator.py:43-73](file://app/media/utils/content_moderator.py#L43-L73)
- [selfie_pair.py:396-398](file://app/kyc/selfie_pair.py#L396-L398)

### Practical Examples

- Document submission:
  - Select an accepted id_type (national_id, passport, driver_license, voter_card).
  - Provide id_number and upload a document file or paste a document URL.
  - For identity-bearing types, capture a selfie via the camera widget, upload a selfie photo, or pair with a phone.
  - Submit; the record becomes pending for review.

- Selfie capture workflow:
  - Open the camera widget; follow framing guidance.
  - Review the captured image; retake if needed.
  - Confirm to inject the selfie into the form or send it directly.
  - On camera-less devices, scan the QR code, capture on the phone, and poll until ready.

- Verification result handling:
  - Users see stage-based progress: submitted, processing, verified, or rejected.
  - Approved records may backfill missing profile facts and mark the profile verified.
  - Rejected records show rejection reasons and allow resubmission via compliance links.

**Section sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:288-421](file://app/kyc/services.py#L288-L421)
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)

### Data Retention Policies, Privacy Considerations, and Audit Trail
- Personal identifiers are stored in KYC records with masked display fields; full numbers are retained only where necessary for compliance.
- Selfie and document URLs point to secure storage managed by the media service; ownership is bound to the user’s public ID.
- Audit trails are created for submission attempts and completions. Optional compliance logging integrates decisions and context.
- Data retention should align with regulatory requirements; consider configuring expiry warnings and scheduled cleanup for unused evidence.

**Section sources**
- [models.py:28-89](file://app/kyc/models.py#L28-L89)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [nira_verification.py:196-226](file://app/kyc/nira_verification.py#L196-L226)
- [BACKLOG.md:2426-2435](file://BACKLOG.md#L2426-L2435)

## Dependency Analysis
The KYC routes depend on services for record creation and decision operations, models for persistence, and external modules for media validation and moderation. National ID verification depends on format and watchlist logic. Selfie pairing depends on Redis-backed sessions and media persistence.

```mermaid
graph LR
Routes["kyc/routes.py"] --> Services["kyc/services.py"]
Routes --> Models["kyc/models.py"]
Routes --> NIRA["kyc/nira_verification.py"]
Routes --> Pair["kyc/selfie_pair.py"]
Routes --> MediaValidators["media/validators.py"]
Routes --> Moderation["media/utils/content_moderator.py"]
Pair --> MediaService["MediaService"]
Services --> ForensicAudit["ForensicAuditService"]
```

**Diagram sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)

**Section sources**
- [routes.py:1238-1551](file://app/kyc/routes.py#L1238-L1551)
- [services.py:35-130](file://app/kyc/services.py#L35-L130)
- [selfie_pair.py:308-435](file://app/kyc/selfie_pair.py#L308-L435)

## Performance Considerations
- Avoid redundant queries by leveraging indexes on user_id and status.
- Use pagination and limits for pending and search endpoints to prevent large result sets.
- Cache user KYC context where appropriate and invalidate on status changes.
- Offload heavy media processing to background tasks and handle retryable errors gracefully.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Camera permission denied: Ensure browser permissions allow camera access; fall back to file upload if unavailable.
- Pairing expired: Generate a new QR code; pairing tokens have a short TTL and are single-use.
- Unsupported document type: Check configuration for accepted id_types and ensure the selected type is enabled.
- Duplicate submission blocked: Wait for the outcome of the existing review or use the compliance replacement link.
- Large selfie payload: Reduce image size or resolution; the server rejects oversized data URLs.

**Section sources**
- [selfie-capture.js:137-150](file://static/js/modules/user/selfie-capture.js#L137-L150)
- [selfie_pair.py:396-398](file://app/kyc/selfie_pair.py#L396-L398)
- [routes.py:1410-1520](file://app/kyc/routes.py#L1410-L1520)

## Conclusion
The document verification workflow combines robust upload validation, optional OCR-like format checks, watchlist screening, and manual review. Selfie capture supports both on-device cameras and cross-device pairing, ensuring accessibility across devices. Status tracking, audit logging, and compliance integration provide transparency and accountability. Future enhancements should consider explicit liveness detection, configurable retention policies, and expanded OCR extraction to enrich automated validation.

[No sources needed since this section summarizes without analyzing specific files]