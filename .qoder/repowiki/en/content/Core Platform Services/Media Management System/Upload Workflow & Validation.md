# Upload Workflow & Validation

<cite>
**Referenced Files in This Document**
- [routes.py](file://app/media/routes.py)
- [service.py](file://app/media/service.py)
- [models.py](file://app/media/models.py)
- [validators.py](file://app/media/validators.py)
- [tasks.py](file://app/media/tasks.py)
- [image.py](file://app/media/processors/image.py)
- [quota_manager.py](file://app/media/utils/quota_manager.py)
- [virus_scanner.py](file://app/media/utils/virus_scanner.py)
- [storage_init.py](file://app/media/storage/__init__.py)
- [settings_service.py](file://app/media/settings_service.py)
- [media_handling.md](file://Readme's/media_handling.md)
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
This document explains the media upload workflow with a focus on validation, processing pipeline, and status tracking. It covers file type checking, size limits, security scans, background processing, storage backends, and the unified media model schema. Practical examples include upload requests, progress polling, and error recovery. Security considerations such as input sanitization, access controls, and audit trails are included alongside background task processing for optimization and cleanup.

## Project Structure
The media module is organized into clear layers:
- Routes expose REST endpoints for uploads, YouTube URL submission, status polling, entity listing, deletion, cover selection, reordering, chunked uploads, presigned direct uploads, and health checks.
- Service orchestrates validation, quota enforcement, virus scanning, content moderation, hashing/deduplication, storage writes, record creation, auditing, and async task queuing.
- Validators perform magic-byte sniffing and allow-list checks against module configuration.
- Tasks implement Celery-based background processing with retries, self-healing, and cleanup.
- Processors handle image optimization (WebP variants), video URL handling, and document processing.
- Storage abstraction supports local filesystem and OCI Object Storage with optional S3.
- Utils provide quota management, virus scanning, perceptual hashing, and monitoring.
- Settings service merges database-backed settings with Flask config defaults.

```mermaid
graph TB
Client["Client"] --> Routes["Flask Routes<br/>upload, youtube, status, entity, delete, reorder,<br/>chunked init/upload/complete, presign, confirm"]
Routes --> Service["MediaService<br/>validate, quota, scan, hash, store, queue"]
Service --> Validator["UploadValidator<br/>size + magic sniff + allow-list"]
Service --> Quota["QuotaManager<br/>enforce per-user quotas"]
Service --> Scanner["VirusScanner<br/>ClamAV or signature fallback"]
Service --> Storage["StorageBackend<br/>local / oci / s3"]
Service --> Model["Media / MediaProcessingJob"]
Service --> Task["Celery process_media_task"]
Task --> ImageProc["ImageProcessor<br/>WebP variants"]
Task --> Storage
Task --> Model
```

**Diagram sources**
- [routes.py:28-115](file://app/media/routes.py#L28-L115)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [validators.py:31-68](file://app/media/validators.py#L31-L68)
- [quota_manager.py:76-85](file://app/media/utils/quota_manager.py#L76-L85)
- [virus_scanner.py:103-127](file://app/media/utils/virus_scanner.py#L103-L127)
- [storage_init.py:49-65](file://app/media/storage/__init__.py#L49-L65)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [image.py:52-117](file://app/media/processors/image.py#L52-L117)
- [models.py:237-348](file://app/media/models.py#L237-L348)

**Section sources**
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [models.py:1-348](file://app/media/models.py#L1-L348)
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)
- [image.py:1-155](file://app/media/processors/image.py#L1-L155)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)
- [storage_init.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)
- [media_handling.md:104-137](file://Readme's/media_handling.md#L104-L137)

## Core Components
- Upload API: Accepts multipart/form-data with file and entity_id; returns 202 with poll URL and Celery task id.
- YouTube URL API: Validates and stores YouTube URLs without file storage.
- Status Polling: Returns current status, URLs, and error messages.
- Entity Listing: Retrieves all media for a module/entity with ordering and cover flags.
- Deletion: Soft-deletes records and removes from storage backend best-effort.
- Cover Selection and Reorder: Updates cover flag and display order using public IDs.
- Chunked Uploads: Initializes session, uploads chunks, assembles, and processes.
- Presigned Direct Uploads: Provides pre-signed targets for client-to-storage uploads when supported.
- Health Check: Reports DB/Celery health, counts by status, oldest stuck item, and failed today.

Key responsibilities:
- Validation: Size, magic-byte sniffing, allowed types per module.
- Security: Virus scanning (ClamAV or signatures), content moderation, access control checks.
- Deduplication: SHA-256 exact match and perceptual near-duplicate detection.
- Storage: Backend abstraction for local/OCI/S3; raw storage plus generated variants.
- Background Processing: Celery tasks with retry/backoff, self-healing, and cleanup.

**Section sources**
- [routes.py:28-115](file://app/media/routes.py#L28-L115)
- [routes.py:118-184](file://app/media/routes.py#L118-L184)
- [routes.py:187-212](file://app/media/routes.py#L187-L212)
- [routes.py:215-300](file://app/media/routes.py#L215-L300)
- [routes.py:389-583](file://app/media/routes.py#L389-L583)
- [routes.py:586-704](file://app/media/routes.py#L586-L704)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [service.py:260-294](file://app/media/service.py#L260-L294)
- [service.py:296-343](file://app/media/service.py#L296-L343)

## Architecture Overview
End-to-end flow from request to final storage and status transitions:

```mermaid
sequenceDiagram
participant C as "Client"
participant R as "Routes (/api/media)"
participant S as "MediaService"
participant V as "UploadValidator"
participant Q as "QuotaManager"
participant VS as "VirusScanner"
participant ST as "StorageBackend"
participant M as "Media (DB)"
participant T as "Celery Task"
participant IP as "ImageProcessor"
C->>R : POST /upload/<module> (multipart)
R->>S : upload_photo(file, module, entity_id, user_id, ...)
S->>V : validate(file, module, config)
V-->>S : (valid, error)
S->>Q : enforce_quota(user_id, size, module)
Q-->>S : ok or raise ValueError
S->>VS : scan(file)
VS-->>S : clean or threat
S->>ST : save(raw_key, content_type)
S->>M : create Media(pending)
S->>T : delay(process_media_task(media.id))
R-->>C : 202 {media_id, status=processing, poll_url, celery_task_id}
T->>ST : get_raw(storage_key)
T->>IP : process(file_data, prefix, backend)
IP->>ST : save(variant keys)
T->>M : update urls, width/height, status=ready
```

**Diagram sources**
- [routes.py:28-69](file://app/media/routes.py#L28-L69)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [validators.py:31-68](file://app/media/validators.py#L31-L68)
- [quota_manager.py:76-85](file://app/media/utils/quota_manager.py#L76-L85)
- [virus_scanner.py:103-127](file://app/media/utils/virus_scanner.py#L103-L127)
- [storage_init.py:49-65](file://app/media/storage/__init__.py#L49-L65)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [image.py:52-117](file://app/media/processors/image.py#L52-L117)
- [models.py:237-348](file://app/media/models.py#L237-L348)

## Detailed Component Analysis

### Upload Validation Pipeline
Validation ensures safe and compliant uploads before any storage write:
- File size check against module max_size.
- Magic-byte sniffing to determine real MIME type.
- Allow-list check against module configuration.
- Quota enforcement per user/module.
- Virus scanning via ClamAV or signature fallback.
- Content moderation heuristic checks.
- SHA-256 exact duplicate detection and perceptual near-duplicate logging.
- Animated image detection and dimension extraction.

```mermaid
flowchart TD
Start(["Start upload"]) --> Size["Check file size vs module max"]
Size --> |Too large| ErrSize["Return error"]
Size --> Sniff["Sniff MIME via magic bytes"]
Sniff --> Allowed{"Type in allowed_types?"}
Allowed --> |No| ErrType["Return error"]
Allowed --> Quota["Enforce per-user quota"]
Quota --> |Exceeded| ErrQuota["Return error"]
Quota --> Scan["Virus scan (ClamAV/signatures)"]
Scan --> |Threat| ErrScan["Return error"]
Scan --> Moderate["Content moderation"]
Moderate --> |Unsafe| ErrModerate["Return error"]
Moderate --> Hash["Compute SHA-256 + perceptual hash"]
Hash --> Dup{"Exact duplicate exists?"}
Dup --> |Yes| ReturnDup["Return existing media"]
Dup --> |No| Store["Save raw to storage"]
Store --> Record["Create Media record (pending)"]
Record --> Queue["Queue Celery task"]
Queue --> End(["Return 202 with poll_url"])
```

**Diagram sources**
- [validators.py:31-68](file://app/media/validators.py#L31-L68)
- [service.py:115-258](file://app/media/service.py#L115-L258)
- [quota_manager.py:76-85](file://app/media/utils/quota_manager.py#L76-L85)
- [virus_scanner.py:103-127](file://app/media/utils/virus_scanner.py#L103-L127)

**Section sources**
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)

### Processing Pipeline and Status Transitions
Background processing transforms raw files into optimized variants and updates status:
- Task increments attempts, sets status to processing, fetches raw file, and delegates to processors based on media_type.
- Photo processing generates WebP variants and stores them; updates width/height and animated flag.
- Video URL processing builds embed/thumbnail/watch URLs.
- Document processing uses dedicated processor.
- On success, status becomes ready with populated urls; on failure, status may be pending (retryable) or failed (permanent).
- Self-healing task re-queues stuck items; cleanup marks old failures for admin review.

```mermaid
stateDiagram-v2
[*] --> Pending : "create Media"
Pending --> Processing : "task starts"
Processing --> Ready : "variants stored, urls set"
Processing --> Pending : "retryable error"
Processing --> Failed : "max retries exceeded"
Ready --> [*]
Failed --> Pending : "admin retry"
```

**Diagram sources**
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py:262-350](file://app/media/tasks.py#L262-L350)
- [tasks.py:353-394](file://app/media/tasks.py#L353-L394)
- [models.py:237-348](file://app/media/models.py#L237-L348)

**Section sources**
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)
- [image.py:52-117](file://app/media/processors/image.py#L52-L117)
- [models.py:237-348](file://app/media/models.py#L237-L348)

### Media Model Schema
Unified media record tracks metadata, URLs, and processing state:
- Identity: public_id (UUID), internal id inherited.
- Context: module, entity_id (public UUID string), uploaded_by (internal BIGINT FK).
- Classification: media_type (photo/video_url/document/pdf), mime_type, original_filename, file_size.
- Storage: storage_key, storage_backend, urls JSON, thumbnail_url.
- Dimensions and animation: width, height, duration, is_animated.
- Processing: status, processing_attempts, timestamps, error_message, processing_metadata.
- Display: caption, display_order, is_cover.
- Access: is_public.
- Relationships: processing_jobs cascade.

```mermaid
erDiagram
MEDIA {
bigint id PK
string public_id UK
string module
string entity_id
bigint uploaded_by FK
string media_type
string storage_key
string storage_backend
string video_url
string original_filename
int file_size
string mime_type
string sha256_hash
string perceptual_hash
int width
int height
int duration
string thumbnail_url
boolean is_animated
string upload_session_id
string status
json urls
string caption
int display_order
boolean is_cover
boolean is_public
timestamp created_at
timestamp updated_at
timestamp deleted_at
}
MEDIA_PROCESSING_JOB {
bigint id PK
bigint media_id FK
string celery_task_id
string job_type
string status
timestamp started_at
timestamp completed_at
text error
json result
timestamp created_at
timestamp updated_at
timestamp deleted_at
}
MEDIA ||--o{ MEDIA_PROCESSING_JOB : "has many jobs"
```

**Diagram sources**
- [models.py:237-348](file://app/media/models.py#L237-L348)

**Section sources**
- [models.py:1-348](file://app/media/models.py#L1-L348)

### Security Controls and Audit Trails
- Input sanitization: Magic-byte sniffing prevents trusting client-declared types; allow-list enforces module-specific types.
- Access controls: Route-level checks ensure only owners/managers can modify property media; status and delete endpoints verify ownership.
- Security scans: Virus scanning via ClamAV with signature fallback; content moderation heuristics.
- Auditing: Forensic audit logs for KYC-related uploads and processing completion details.
- Quotas: Per-user storage limits enforced at upload time; detailed quota status returned to clients.

**Section sources**
- [routes.py:11-25](file://app/media/routes.py#L11-L25)
- [routes.py:28-115](file://app/media/routes.py#L28-L115)
- [service.py:115-258](file://app/media/service.py#L115-L258)
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [tasks.py:239-260](file://app/media/tasks.py#L239-L260)

### Background Task Processing and Cleanup
- Retry policy: Exponential backoff with jitter; auto-retry for transient errors; max retries enforced.
- Self-healing: Scheduled task re-queues stuck pending/processing items older than thresholds.
- Cleanup: Periodic task marks old failed items for admin review and notifies.
- Metrics: Health endpoint reports counts by status, oldest stuck, failed today, and Celery worker health.

**Section sources**
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py:262-350](file://app/media/tasks.py#L262-L350)
- [tasks.py:353-394](file://app/media/tasks.py#L353-L394)
- [routes.py:215-300](file://app/media/routes.py#L215-L300)

### Practical Examples

- Upload request (multipart):
  - Endpoint: POST /api/media/upload/<module>
  - Fields: file, entity_id, caption, is_cover, category
  - Response: 202 with media_id, status=processing, poll_url, celery_task_id

- Submit YouTube URL:
  - Endpoint: POST /api/media/youtube/<module>
  - Payload: youtube_url, entity_id, caption
  - Response: 201 with media_id, status=ready, urls (embed/thumbnail/watch)

- Progress tracking:
  - Endpoint: GET /api/media/status/<media_public_id>
  - Response: media_id, status, urls, error

- Error recovery:
  - Admin retry: POST /api/media/admin/retry-failed with media_id or bulk retry
  - Health check: GET /api/media/health to inspect DB/Celery and stuck items

- Chunked uploads:
  - Init: POST /api/media/upload/chunk/init
  - Upload chunk: PUT /api/media/upload/chunk/<upload_id>
  - Complete: POST /api/media/upload/chunk/<upload_id>/complete

- Presigned direct upload:
  - Get target: POST /api/media/presign/<module>
  - Confirm: POST /api/media/confirm/<media_public_id>

**Section sources**
- [routes.py:28-115](file://app/media/routes.py#L28-L115)
- [routes.py:118-184](file://app/media/routes.py#L118-L184)
- [routes.py:215-300](file://app/media/routes.py#L215-L300)
- [routes.py:389-583](file://app/media/routes.py#L389-L583)
- [routes.py:586-704](file://app/media/routes.py#L586-L704)

## Dependency Analysis
High-level dependencies across components:

```mermaid
graph LR
Routes["routes.py"] --> Service["service.py"]
Service --> Validators["validators.py"]
Service --> Quota["utils/quota_manager.py"]
Service --> Scanner["utils/virus_scanner.py"]
Service --> Storage["storage/__init__.py"]
Service --> Models["models.py"]
Service --> Settings["settings_service.py"]
Service --> Tasks["tasks.py"]
Tasks --> ImageProc["processors/image.py"]
Tasks --> Storage
Tasks --> Models
```

**Diagram sources**
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)
- [storage_init.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [models.py:1-348](file://app/media/models.py#L1-L348)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)
- [image.py:1-155](file://app/media/processors/image.py#L1-L155)

**Section sources**
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [models.py:1-348](file://app/media/models.py#L1-L348)
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)
- [image.py:1-155](file://app/media/processors/image.py#L1-L155)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)
- [storage_init.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)

## Performance Considerations
- Async processing offloads CPU-heavy image optimization from request threads.
- WebP compression with responsive sizes reduces bandwidth and improves load times.
- Content-addressable deduplication avoids redundant storage and network transfer.
- Quota enforcement prevents abuse and protects storage costs.
- Health endpoint enables proactive monitoring of stuck tasks and Celery workers.
- Self-healing tasks recover from transient failures without manual intervention.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Upload returns 400 "No file provided": Ensure form has enctype="multipart/form-data".
- Upload returns 400 "entity_id required": Pass entity_id in form data.
- Processing stuck in "pending": Start Celery worker; use health endpoint to inspect stuck items.
- File not found in production: Verify STORAGE_TYPE and credentials; confirm storage backend exists.
- Duplicate upload not deduplicated: Check if file content changed; SHA-256 must match exactly.
- Quota exceeded: Review per-user usage and adjust quotas or reduce file sizes.

**Section sources**
- [routes.py:28-69](file://app/media/routes.py#L28-L69)
- [routes.py:215-300](file://app/media/routes.py#L215-L300)
- [service.py:115-258](file://app/media/service.py#L115-L258)
- [media_handling.md:493-502](file://Readme's/media_handling.md#L493-L502)

## Conclusion
The media upload workflow combines robust validation, secure scanning, efficient storage abstraction, and resilient background processing. The unified media model centralizes metadata and processing state, while status polling and admin tools enable reliable operations. With deduplication, responsive optimization, and quota enforcement, the system balances performance, cost, and security for diverse modules and markets.

[No sources needed since this section summarizes without analyzing specific files]