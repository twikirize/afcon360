# Core Platform Services

<cite>
**Referenced Files in This Document**
- [config.py](file://app/config.py)
- [routes.py](file://app/auth/routes.py)
- [services.py](file://app/auth/services.py)
- [routes.py](file://app/kyc/routes.py)
- [services.py](file://app/kyc/services.py)
- [routes.py](file://app/notifications/routes.py)
- [routes.py](file://app/media/routes.py)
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
This document describes the core platform services that all business domains depend upon: authentication and identity, KYC and compliance, notifications, media services, and audit/compliance foundations. It explains implementation details, configuration options, API interfaces, integration patterns, security considerations, performance characteristics, and troubleshooting guidance. The goal is to make these foundational capabilities understandable for both technical and non-technical readers while remaining grounded in the repository’s actual code paths.

## Project Structure
The core platform services are implemented as modular Flask blueprints and service layers under app/:
- Authentication and Identity: app/auth (routes, services, OTP, sessions, roles, policies).
- KYC and Compliance: app/kyc (routes, services, NIRA verification, reupload flows).
- Notifications: app/notifications (API routes, preferences, templates, channel handlers, tasks).
- Media Services: app/media (routes, storage backends, validators, processing tasks).
- Audit and Compliance: app/audit (forensic audit trails, user audit logs), plus compliance integrations referenced by KYC and auth services.
- Configuration: app/config.py provides environment-layered configuration used across services.

```mermaid
graph TB
subgraph "Platform Services"
AUTH["Auth & Identity<br/>Routes + Services"]
KYC["KYC & Compliance<br/>Routes + Services"]
NOTIF["Notifications<br/>API Routes + Preferences"]
MEDIA["Media Services<br/>Routes + Storage Backends"]
AUDIT["Audit & Compliance<br/>Forensic + User Logs"]
CFG["Configuration<br/>Layered Env + Feature Flags"]
end
AUTH --> NOTIF
KYC --> NOTIF
MEDIA --> AUDIT
AUTH --> AUDIT
KYC --> AUDIT
CFG --> AUTH
CFG --> KYC
CFG --> NOTIF
CFG --> MEDIA
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [routes.py:1-800](file://app/kyc/routes.py#L1-L800)
- [services.py:1-800](file://app/kyc/services.py#L1-L800)
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [config.py:230-780](file://app/config.py#L230-L780)

**Section sources**
- [config.py:230-780](file://app/config.py#L230-L780)

## Core Components
- Authentication and Identity: Registration with optional email OTP, login, MFA/TOTP, session management, role-based access control, organization workspace context, and account recovery.
- KYC and Compliance: Identity verification tiers, document upload and validation, NIRA national ID verification, watchlist checks, AML-related workflows, regulatory reporting hooks, and profile canonicalization.
- Notifications: Email, SMS, push, and in-app messaging with template management, per-user preferences, aggregator configuration, dead-letter inspection, and broadcast announcements.
- Media Services: File upload validation, chunked/resumable uploads, local and OCI storage backends, pre-signed direct uploads, processing tasks, and quota enforcement.
- Audit and Compliance: Forensic audit trails, user action logging, compliance decision logging, and retention controls.

Key cross-cutting concerns:
- Security: CSRF protection, rate limiting, secure session cookies, token handling, secret redaction, and production validation.
- Performance: Redis-backed sessions and queues, Celery workers, ETag caching, module-level quotas, and optimized queries.
- Integration: Event signals and notification dispatch, audit emission, and configuration-driven toggles.

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [services.py:1-800](file://app/auth/services.py#L1-L800)
- [routes.py:1-800](file://app/kyc/routes.py#L1-L800)
- [services.py:1-800](file://app/kyc/services.py#L1-L800)
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [config.py:230-780](file://app/config.py#L230-L780)

## Architecture Overview
The platform uses a layered architecture where route handlers orchestrate service calls, which in turn interact with models, external providers, and background workers. Configuration drives behavior via environment variables and feature flags.

```mermaid
sequenceDiagram
participant Client as "Client App"
participant AuthBP as "Auth Routes"
participant AuthService as "Auth Services"
participant Session as "Session Store"
participant Notif as "Notification Service"
participant Audit as "Audit Log"
Client->>AuthBP : POST /register
AuthBP->>AuthService : register_user(...)
AuthService->>Audit : log attempt/completion
AuthService->>Notif : send signup notification
AuthService-->>AuthBP : result
AuthBP-->>Client : redirect to verify or login
Client->>AuthBP : POST /login
AuthBP->>AuthService : authenticate_user(...)
AuthService->>Session : start_server_session(...)
AuthService->>Audit : emit authenticated event
AuthService-->>AuthBP : success + session_id
AuthBP-->>Client : redirect to dashboard
```

**Diagram sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)

## Detailed Component Analysis

### Authentication and Identity System
Responsibilities:
- User registration with optional email OTP and pending registration flow.
- Login with password, lockout handling, and MFA/TOTP verification.
- Session management with Redis-backed server sessions and rotation on login.
- Role-based access control and organization workspace routing.
- Email and phone verification flows with OTP codes.

Implementation highlights:
- Registration validates inputs, enforces owner-controlled email verification toggle, and supports pending registration with OTP.
- Authentication emits audit events, handles failed attempts and lockouts, and starts server sessions on success.
- MFA/TOTP verification integrates with pyotp and records TOTP proofs; SMS path stores OTPs for verification.
- Post-login routing selects the highest-privilege dashboard and respects active workspace context.

Configuration options:
- SECRET_KEY, SECURITY_SALT, SESSION_TYPE, SESSION_COOKIE_* settings.
- REQUIRE_EMAIL_VERIFICATION, ALLOW_USERNAME_LOGIN, OTP TTLs, rate limits.
- Module flags and feature toggles.

Integration patterns:
- Emits audit events through a hook registry and writes to AuditLog.
- Triggers signup notifications via NotificationService.
- Uses session store for server-side sessions and CSRF tokens.

Security considerations:
- Constant-time delays for certain checks, session fixation prevention via session ID rotation, and strict cookie policies.
- Rate limiting on sensitive endpoints.
- Production validation ensures required secrets are present.

Performance considerations:
- Lazy imports in routes to reduce startup cost.
- Redis-backed sessions and rate limiting.
- Minimal DB writes during hot paths; heavy work deferred to background tasks where applicable.

Common issues and troubleshooting:
- Missing SMTP credentials cause verification emails to fail; use admin email provider settings and test queue.
- OTP failures may be due to expired sessions or exceeded attempts; check rate limits and keep-alive usage.
- MFA setup requires pyotp; ensure dependency availability.

```mermaid
flowchart TD
Start(["Login Request"]) --> Validate["Validate Credentials"]
Validate --> Valid{"Valid?"}
Valid --> |No| Fail["Record Failed Attempt<br/>Check Lockout"]
Valid --> |Yes| CheckMFA{"MFA Required?"}
CheckMFA --> |Yes| VerifyMFA["Verify TOTP/OTP"]
VerifyMFA --> MFASuccess{"Success?"}
MFASuccess --> |No| Fail
MFASuccess --> |Yes| CreateSession["Start Server Session"]
CheckMFA --> |No| CreateSession
CreateSession --> EmitAudit["Emit Authenticated Event"]
EmitAudit --> Redirect["Redirect to Dashboard"]
Fail --> End(["Return Error"])
Redirect --> End
```

**Diagram sources**
- [routes.py:33-153](file://app/auth/routes.py#L33-L153)
- [services.py:451-537](file://app/auth/services.py#L451-L537)

**Section sources**
- [routes.py:361-495](file://app/auth/routes.py#L361-L495)
- [routes.py:502-627](file://app/auth/routes.py#L502-L627)
- [routes.py:635-702](file://app/auth/routes.py#L635-L702)
- [routes.py:708-777](file://app/auth/routes.py#L708-L777)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:451-537](file://app/auth/services.py#L451-L537)
- [config.py:249-339](file://app/config.py#L249-L339)
- [config.py:424-468](file://app/config.py#L424-L468)

### KYC and Compliance System
Responsibilities:
- Identity verification tiers and upgrade paths.
- Document upload and validation, including selfie pairing and address proof.
- National ID verification via NIRA, watchlist checks, and manual review queues.
- Canonical identity synchronization between KYC evidence and UserProfile.
- AML compliance workflows and regulatory reporting hooks.

Implementation highlights:
- Routes expose tier info, limits, and verification forms; state computation maps statuses to UI progress.
- National ID submission validates format, runs watchlist checks, optionally writes canonical identity facts, persists KycRecord, and generates compliance reports.
- Services handle submit/approve/reject/revert, backfill missing profile facts from approved evidence, and sync legacy kyc_level snapshots.
- Signals integrate with notifications for submission and approval outcomes.

Configuration options:
- KYC_DEFAULT_JURISDICTION_CODE, AML_APPROVED_WORKING_CALENDARS, REGULATOR_REPORT_TIMEZONE.
- Media module config for KYC documents (size, types, private storage, audit requirements).

Integration patterns:
- ForensicAuditService logs attempts and completions.
- ComplianceLogger logs decisions when available.
- Notification signals trigger user/admin alerts.

Security considerations:
- Masking of ID numbers in display fields.
- Strict validation and re-submission guards.
- Private storage for KYC documents with signed URLs only.

Performance considerations:
- Cache invalidation after status changes.
- Efficient queries for pending/approved/rejected lists.
- Background report generation and signal dispatch.

Common issues and troubleshooting:
- Duplicate submissions prevented by server-side guards; check existing record status.
- Watchlist block_and_investigate results require support contact.
- Canonical identity write skipped if profile already verified; update via proper flows.

```mermaid
flowchart TD
Submit(["Submit National ID"]) --> ValidateFormat["Validate Format"]
ValidateFormat --> Valid{"Valid?"}
Valid --> |No| Error["Show Format Error"]
Valid --> |Yes| Watchlist["Run Watchlist Check"]
Watchlist --> Block{"Block?"}
Block --> |Yes| Support["Contact Support"]
Block --> |No| WriteCanonical["Write Missing Canonical Facts"]
WriteCanonical --> Persist["Persist KycRecord"]
Persist --> Report["Generate Compliance Report"]
Report --> Success["Redirect to Upgrade Page"]
```

**Diagram sources**
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)
- [services.py:35-131](file://app/kyc/services.py#L35-L131)

**Section sources**
- [routes.py:1-800](file://app/kyc/routes.py#L1-L800)
- [services.py:1-800](file://app/kyc/services.py#L1-L800)
- [config.py:380-413](file://app/config.py#L380-L413)
- [config.py:498-604](file://app/config.py#L498-L604)

### Notification System
Responsibilities:
- In-app inbox, unread counts, read/unread toggling, and important flags.
- Per-user preferences and channel opt-outs.
- Internal messaging (send, reply, archive).
- Admin communication settings for aggregators (email, SMS, push, webhook).
- Dead-letter queue inspection and retry; broadcast announcements.

Implementation highlights:
- REST endpoints list/filter notifications, manage preferences, and handle messages.
- Admin endpoints upsert provider settings and aggregators with encrypted config handling and secret redaction.
- Email provider settings support environment fallback and database-managed encryption; test task queues real delivery.
- Unread count endpoint uses ETag and conditional requests for efficient polling.

Configuration options:
- MAIL_* environment variables as fallback until Owner-managed row exists.
- Aggregator credentials stored securely; clear keys supported.
- Channel and type enumerations drive preference updates.

Integration patterns:
- NotificationService centralizes operations; signals emitted by other modules (e.g., KYC, auth) dispatch to channels.
- Tasks queue asynchronous delivery (e.g., email tests).

Security considerations:
- Secret redaction in serialized responses.
- Validation of port ranges and TLS/SSL mutual exclusivity.
- RBAC on admin endpoints.

Performance considerations:
- ETag caching on unread counts.
- Asynchronous delivery via Celery tasks.
- Efficient filtering and pagination on inbox queries.

Common issues and troubleshooting:
- First-time SMTP save requires re-entering environment credentials; otherwise blank values would stop using them.
- Test task status retrieval may fail if worker unavailable; check Celery health.
- Invalid module filters return explicit error payloads.

```mermaid
sequenceDiagram
participant Admin as "Admin UI"
participant NotifAPI as "Notifications API"
participant Settings as "CommunicationSettingsService"
participant Queue as "Celery Task Queue"
Admin->>NotifAPI : PUT /api/notifications/admin/email-provider
NotifAPI->>Settings : upsert_setting(..., config=encrypted)
Settings-->>NotifAPI : saved setting
NotifAPI-->>Admin : success + redacted config
Admin->>NotifAPI : POST /api/notifications/admin/email-provider/test
NotifAPI->>Queue : send_email_test_task(recipient)
Queue-->>NotifAPI : task_id
NotifAPI-->>Admin : queued status
```

**Diagram sources**
- [routes.py:481-630](file://app/notifications/routes.py#L481-L630)
- [routes.py:633-686](file://app/notifications/routes.py#L633-L686)

**Section sources**
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)

### Media Services
Responsibilities:
- File upload validation, chunked/resumable uploads, and processing tasks.
- Local and OCI storage backends with pre-signed direct uploads.
- Quota enforcement per user/module and entity ownership checks.
- Health monitoring and admin retry of failed items.

Implementation highlights:
- Upload endpoint validates module config, size, and quota; returns async processing result.
- Chunked upload protocol uses Redis session state and backend chunk storage; completion assembles and processes.
- Pre-signed upload creates a Media record in uploading state; client confirms to trigger processing.
- Health endpoint reports DB/Celery status, stuck items, and daily failures.

Configuration options:
- STORAGE_TYPE, MEDIA_LOCAL_PATH, OCI_* credentials, CDN_BASE_URL.
- Upload limits, image quality settings, virus scanning/content moderation/perceptual hash toggles.
- Per-module allowed types, sizes, roles, and public/private visibility.

Integration patterns:
- MediaService orchestrates validation, storage, and processing; tasks run resize/transcode.
- QuotaManager enforces per-user/module quotas.
- Forensic audit required for KYC module uploads.

Security considerations:
- Entity ownership checks prevent unauthorized media management.
- Private storage for KYC documents; signed URLs only.
- Rate limiting on upload and chunk endpoints.

Performance considerations:
- Direct-to-storage pre-signed uploads reduce server bandwidth.
- Chunked uploads improve reliability on unstable networks.
- Health endpoint surfaces bottlenecks (stuck items, worker count).

Common issues and troubleshooting:
- Unknown module returns explicit error; verify module config.
- Quota exceeded errors indicate user/module limits reached.
- Stuck items reported by health endpoint; use admin retry endpoint.

```mermaid
flowchart TD
Init(["Init Chunked Upload"]) --> Validate["Validate Module + Size + Quota"]
Validate --> OK{"OK?"}
OK --> |No| Err["Return Error"]
OK --> |Yes| SaveSession["Save Session in Redis"]
SaveSession --> Chunks["Upload Chunks"]
Chunks --> Complete["Complete Upload"]
Complete --> Assemble["Assemble Chunks"]
Assemble --> Process["Trigger Processing Task"]
Process --> Done(["Return Result"])
```

**Diagram sources**
- [routes.py:389-583](file://app/media/routes.py#L389-L583)

**Section sources**
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [config.py:498-604](file://app/config.py#L498-L604)

### Audit and Compliance Foundations
Responsibilities:
- Forensic audit trails for critical actions (registration, KYC decisions).
- User action logging with structured metadata.
- Compliance decision logging where available.
- Retention controls and production validation.

Implementation highlights:
- Auth services emit standardized audit events and write to AuditLog with safe payloads.
- KYC services log attempts/completions and decisions; backfill profile facts safely.
- Config exposes AUDIT_ENABLED and retention_days.

Security considerations:
- Sensitive data redaction (e.g., token hints).
- Strict field mapping to avoid leaking PII.

Performance considerations:
- Audit writes are decoupled where possible; background tasks handle heavy work.

Common issues and troubleshooting:
- Audit log creation failures logged but do not block primary flows.
- Compliance logger optional; fallback mock prevents import errors.

**Section sources**
- [services.py:56-94](file://app/auth/services.py#L56-L94)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [services.py:35-131](file://app/kyc/services.py#L35-L131)
- [config.py:479-488](file://app/config.py#L479-L488)

## Dependency Analysis
Core dependencies and relationships:
- Auth routes depend on auth services, session store, OTP service, and audit logging.
- KYC routes depend on KYC services, NIRA verification, watchlist checks, and notification signals.
- Notifications API depends on NotificationService, CommunicationSettingsService, and Celery tasks.
- Media routes depend on MediaService, storage backends, quota manager, and processing tasks.
- Configuration drives behavior across all services via environment variables and feature flags.

```mermaid
graph LR
CFG["Config"] --> AUTH["Auth Routes"]
CFG --> KYC["KYC Routes"]
CFG --> NOTIF["Notifications API"]
CFG --> MEDIA["Media Routes"]
AUTH --> AUDIT["Audit Log"]
KYC --> AUDIT
KYC --> NOTIF
AUTH --> NOTIF
MEDIA --> AUDIT
```

**Diagram sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [routes.py:1-800](file://app/kyc/routes.py#L1-L800)
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [config.py:230-780](file://app/config.py#L230-L780)

**Section sources**
- [routes.py:1-800](file://app/auth/routes.py#L1-L800)
- [routes.py:1-800](file://app/kyc/routes.py#L1-L800)
- [routes.py:1-800](file://app/notifications/routes.py#L1-L800)
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [config.py:230-780](file://app/config.py#L230-L780)

## Performance Considerations
- Use Redis-backed sessions and rate limiting to reduce DB load and protect endpoints.
- Prefer pre-signed direct uploads for large files to minimize server bandwidth.
- Enable ETag caching on frequently polled endpoints like unread counts.
- Offload heavy processing (resize, transcode, report generation) to Celery workers.
- Tune connection pool and timeouts via SQLALCHEMY_ENGINE_OPTIONS for high concurrency.
- Monitor health endpoints to detect stuck items and worker availability.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Authentication:
  - If email verification fails, verify Owner-managed SMTP settings and run the test task.
  - For OTP expiration or too many attempts, check rate limits and keep-alive usage.
  - Ensure pyotp is installed for MFA/TOTP verification.

- KYC:
  - Duplicate submissions are blocked; check existing record status before resubmitting.
  - Watchlist block_and_investigate requires support intervention.
  - Canonical identity write is skipped for verified profiles; use appropriate flows to update.

- Notifications:
  - First-time SMTP save requires re-entering environment credentials; otherwise blank values stop using them.
  - Test task status retrieval may fail if Celery worker is down; check worker health.
  - Invalid module filters return explicit error payloads; validate input.

- Media:
  - Unknown module errors indicate missing module config; add module to MEDIA_MODULE_CONFIG.
  - Quota exceeded errors indicate user/module limits; adjust quotas or clean up media.
  - Stuck items reported by health endpoint; use admin retry endpoint to re-queue.

- Audit/Compliance:
  - Audit log creation failures are logged but do not block primary flows; investigate persistent failures.
  - Compliance logger is optional; fallback mock prevents import errors.

**Section sources**
- [routes.py:481-630](file://app/notifications/routes.py#L481-L630)
- [routes.py:633-686](file://app/notifications/routes.py#L633-L686)
- [routes.py:389-583](file://app/media/routes.py#L389-L583)
- [services.py:246-445](file://app/auth/services.py#L246-L445)
- [routes.py:593-790](file://app/kyc/routes.py#L593-L790)

## Conclusion
The core platform services provide a robust foundation for authentication, KYC, notifications, media, and audit/compliance. They are configured via layered environment variables, enforce security best practices, and integrate tightly with business domains through signals, services, and background tasks. By following the configuration guidelines, leveraging performance optimizations, and using the troubleshooting steps, teams can operate these services reliably in development and production environments.

[No sources needed since this section summarizes without analyzing specific files]