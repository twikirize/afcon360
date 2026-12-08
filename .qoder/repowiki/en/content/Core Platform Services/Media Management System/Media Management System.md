# Media Management System

<cite>
**Referenced Files in This Document**
- [models.py](file://app/media/models.py)
- [service.py](file://app/media/service.py)
- [routes.py](file://app/media/routes.py)
- [tasks.py](file://app/media/tasks.py)
- [validators.py](file://app/media/validators.py)
- [storage/__init__.py](file://app/media/storage/__init__.py)
- [storage/local.py](file://app/media/storage/local.py)
- [storage/oci.py](file://app/media/storage/oci.py)
- [processors/image.py](file://app/media/processors/image.py)
- [processors/video.py](file://app/media/processors/video.py)
- [processors/document.py](file://app/media/processors/document.py)
- [utils/perceptual_hash.py](file://app/media/utils/perceptual_hash.py)
- [utils/virus_scanner.py](file://app/media/utils/virus_scanner.py)
- [utils/content_moderator.py](file://app/media/utils/content_moderator.py)
- [utils/quota_manager.py](file://app/media/utils/quota_manager.py)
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
This document explains the media management system focused on secure file upload validation, storage backends (local filesystem and Oracle Cloud Infrastructure), and background processing tasks. It covers image, video, and document processors with validation rules and transformation capabilities; content moderation including virus scanning, perceptual hashing for near-duplicate detection, and quota management; upload workflows with thumbnail generation and CDN integration; and security considerations for access control and content filtering. Practical examples are provided through API references and configuration guidance.

## Project Structure
The media module is organized into clear layers:
- Models define unified media records and processing job tracking.
- Service orchestrates uploads, validation, hashing, moderation, and async task submission.
- Routes expose REST endpoints for uploads, YouTube URL registration, status polling, entity retrieval, deletion, cover selection, reordering, chunked uploads, presigned direct-to-storage uploads, and health checks.
- Storage abstraction supports local filesystem and OCI Object Storage via a common interface.
- Processors handle image optimization (WebP variants), YouTube URL validation, and document handling.
- Utilities provide virus scanning, perceptual hashing, content moderation, and quota enforcement.
- Tasks implement Celery-based asynchronous processing with retry logic and self-healing.

```mermaid
graph TB
subgraph "API Layer"
R["Routes<br/>upload, youtube, status, entity, delete"]
end
subgraph "Service Layer"
S["MediaService<br/>validate, hash, moderate, enqueue"]
end
subgraph "Storage Abstraction"
B["StorageBackend"]
L["LocalStorageBackend"]
O["OCIStorageBackend"]
end
subgraph "Processors"
I["ImageProcessor"]
V["YouTubeURLValidator"]
D["DocumentProcessor"]
end
subgraph "Utilities"
P["PerceptualHasher"]
C["ContentModerator"]
Q["QuotaManager"]
W["VirusScanner"]
end
subgraph "Background"
T["Celery Tasks<br/>process_media_task"]
end
R --> S
S --> B
B --> L
B --> O
S --> I
S --> V
S --> D
S --> P
S --> C
S --> Q
S --> W
S --> T
```

**Diagram sources**
- [routes.py:28-155](file://app/media/routes.py#L28-L155)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)
- [processors/image.py:7-155](file://app/media/processors/image.py#L7-L155)
- [processors/video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [processors/document.py:10-52](file://app/media/processors/document.py#L10-L52)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

**Section sources**
- [models.py:21-348](file://app/media/models.py#L21-L348)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)
- [storage/__init__.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [storage/local.py:1-50](file://app/media/storage/local.py#L1-L50)
- [storage/oci.py:1-138](file://app/media/storage/oci.py#L1-L138)
- [processors/image.py:1-155](file://app/media/processors/image.py#L1-L155)
- [processors/video.py:1-26](file://app/media/processors/video.py#L1-L26)
- [processors/document.py:1-52](file://app/media/processors/document.py#L1-L52)
- [media_handling.md:104-137](file://Readme's/media_handling.md#L104-L137)

## Core Components
- Unified Media Model: A single table stores all media types across modules, with fields for public identity, module context, uploader, classification, storage key/backend, dimensions, hashes, URLs, and access flags. Processing metadata and job relationships enable robust async workflows.
- Storage Abstraction: A base interface defines save, delete, get_url, exists, get_raw, and create_presigned_upload. Local backend writes to disk and serves via a Flask route; OCI backend uses boto3 with an S3-compatible endpoint and supports signed URLs and pre-signed uploads.
- Upload Validation: Magic-byte sniffing determines real MIME type, size limits are enforced per module, and allowed types are checked against module configuration.
- Content Moderation: Virus scanning rejects malicious files; heuristic content moderation can reject unsafe content; perceptual hashing detects near-duplicates without rejecting similar images.
- Quota Management: Per-user/host/org quotas are enforced at upload time, with configurable limits and optional enforcement toggles.
- Image Optimization: WebP variants are generated for responsive delivery; animated images are handled efficiently; SHA-256 deduplication avoids storing duplicates.
- Video Handling: Only YouTube URLs are registered; no video files are stored, eliminating storage and bandwidth costs.
- Background Processing: Celery tasks process photos, documents, and video URLs with retries, exponential backoff, and self-healing for stuck jobs.

**Section sources**
- [models.py:21-348](file://app/media/models.py#L21-L348)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [processors/image.py:7-155](file://app/media/processors/image.py#L7-L155)
- [processors/video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

## Architecture Overview
The system follows a layered architecture:
- API routes validate inputs, enforce permissions, and delegate to the service layer.
- The service performs validation, quota checks, virus scanning, content moderation, hashing, duplicate checks, storage writes, and queues background tasks.
- Storage abstraction decouples local and cloud backends.
- Processors transform media (image variants, document previews, YouTube URL normalization).
- Celery tasks perform heavy work asynchronously with retry and self-healing.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Media Routes"
participant Service as "MediaService"
participant Validator as "UploadValidator"
participant Quota as "QuotaManager"
participant Scanner as "VirusScanner"
participant Moderator as "ContentModerator"
participant Hasher as "PerceptualHasher"
participant Backend as "StorageBackend"
participant Task as "Celery Task"
Client->>Routes : POST /api/media/upload/<module>
Routes->>Service : upload_photo(...)
Service->>Validator : validate(file, module, config)
Validator-->>Service : is_valid, error
Service->>Quota : enforce_quota(user_id, size, module)
Service->>Scanner : scan(file, filename)
Scanner-->>Service : is_clean, threat
Service->>Moderator : moderate(file)
Moderator-->>Service : is_safe, reason
Service->>Hasher : compute(file)
Hasher-->>Service : perceptual_hash
Service->>Backend : save(raw_key, content_type)
Backend-->>Service : url/key
Service->>Task : process_media_task.delay(media.id)
Task-->>Client : 202 Accepted with poll_url
```

**Diagram sources**
- [routes.py:28-70](file://app/media/routes.py#L28-L70)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [validators.py:31-70](file://app/media/validators.py#L31-L70)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

## Detailed Component Analysis

### Storage Abstraction Layer
The storage abstraction provides a consistent interface for saving, deleting, retrieving URLs, checking existence, reading raw bytes, and generating presigned uploads. Two implementations exist:
- LocalStorageBackend: Writes to a configured directory and returns a URL prefix path.
- OCIStorageBackend: Uses boto3 with an S3-compatible endpoint, supports public/private ACLs, signed URLs, and pre-signed POST/PUT uploads.

```mermaid
classDiagram
class StorageBackend {
+save(file_obj, storage_key, content_type) str
+delete(storage_key) bool
+get_url(storage_key, expires_in) str
+exists(storage_key) bool
+get_raw(storage_key) FileLike
+create_presigned_upload(storage_key, content_type, expires_in) dict
}
class LocalStorageBackend {
+save(file_obj, storage_key, content_type) str
+delete(storage_key) bool
+get_url(storage_key, expires_in) str
+exists(storage_key) bool
+get_raw(storage_key) FileLike
}
class OCIStorageBackend {
+save(file_obj, storage_key, content_type) str
+delete(storage_key) bool
+get_url(storage_key, expires_in) str
+exists(storage_key) bool
+get_raw(storage_key) FileLike
+create_presigned_upload(storage_key, content_type, expires_in) dict
}
StorageBackend <|-- LocalStorageBackend
StorageBackend <|-- OCIStorageBackend
```

**Diagram sources**
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)

**Section sources**
- [storage/__init__.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [storage/local.py:1-50](file://app/media/storage/local.py#L1-L50)
- [storage/oci.py:1-138](file://app/media/storage/oci.py#L1-L138)

### Upload Validation and Security
Validation ensures safe and compliant uploads:
- Size limits per module.
- Magic-byte sniffing to determine real MIME type.
- Allowed type allow-list per module.
- Virus scanning rejects malicious content.
- Content moderation applies heuristic checks.
- Quota enforcement prevents overuse.

```mermaid
flowchart TD
Start(["Upload Entry"]) --> ValidateSize["Validate size vs module max"]
ValidateSize --> SniffType["Sniff MIME from magic bytes"]
SniffType --> AllowList{"Allowed by module?"}
AllowList --> |No| Reject["Reject with error"]
AllowList --> |Yes| QuotaCheck["Enforce user/host/org quota"]
QuotaCheck --> VirusScan["Virus scan file"]
VirusScan --> Clean{"Clean?"}
Clean --> |No| Reject
Clean --> Moderate["Content moderation"]
Moderate --> Safe{"Safe?"}
Safe --> |No| Reject
Safe --> Hash["Compute SHA-256 and perceptual hash"]
Hash --> Dedup{"Exact duplicate?"}
Dedup --> |Yes| ReturnExisting["Return existing media"]
Dedup --> |No| Store["Store raw file via backend"]
Store --> Enqueue["Queue async processing"]
Enqueue --> End(["202 Accepted"])
```

**Diagram sources**
- [validators.py:31-70](file://app/media/validators.py#L31-L70)
- [service.py:98-258](file://app/media/service.py#L98-L258)

**Section sources**
- [validators.py:1-70](file://app/media/validators.py#L1-L70)
- [service.py:98-258](file://app/media/service.py#L98-L258)

### Image Processor and Thumbnails
Image processing generates responsive WebP variants and handles animated images:
- Sizes: tiny, small, medium, large, original.
- Quality settings optimized for low-bandwidth environments.
- Animated detection for GIF/WebP; frame limiting to avoid heavy processing.
- SHA-256 hashing used for deduplication.

```mermaid
flowchart TD
Start(["Image Input"]) --> DetectAnim["Detect animation"]
DetectAnim --> Static{"Static?"}
Static --> |Yes| Resize["Resize per size"]
Static --> |No| TinyOnly["Generate tiny + original frames"]
Resize --> SaveWebP["Save as WEBP variant"]
TinyOnly --> SaveWebP
SaveWebP --> Collect["Collect URLs per size"]
Collect --> End(["Return urls dict"])
```

**Diagram sources**
- [processors/image.py:7-155](file://app/media/processors/image.py#L7-L155)

**Section sources**
- [processors/image.py:1-155](file://app/media/processors/image.py#L1-L155)

### Video Processor (YouTube URLs)
Video handling does not store files:
- Validates and extracts YouTube IDs from supported URL patterns.
- Returns embed, thumbnail, and watch URLs.
- Zero storage cost; relies on YouTube’s CDN.

```mermaid
flowchart TD
Start(["YouTube URL"]) --> Extract["Extract video ID"]
Extract --> Valid{"Valid ID?"}
Valid --> |No| Error["Return invalid URL error"]
Valid --> |Yes| Build["Build embed/thumbnail/watch URLs"]
Build --> End(["Return urls dict"])
```

**Diagram sources**
- [processors/video.py:6-26](file://app/media/processors/video.py#L6-L26)

**Section sources**
- [processors/video.py:1-26](file://app/media/processors/video.py#L1-L26)

### Document Processor
Document processing stores originals and provides fallback thumbnails:
- PDF inspection attempts page count if libraries are available.
- Saves original and sets tiny fallback to original URL.
- Handles generic binaries when not PDF.

```mermaid
flowchart TD
Start(["Document Input"]) --> CheckPDF{"Is PDF?"}
CheckPDF --> |Yes| Inspect["Inspect pages (optional)"]
CheckPDF --> |No| Bin["Treat as binary"]
Inspect --> SaveOrig["Save original"]
Bin --> SaveOrig
SaveOrig --> SetTiny["Set tiny = original"]
SetTiny --> End(["Return urls dict"])
```

**Diagram sources**
- [processors/document.py:10-52](file://app/media/processors/document.py#L10-L52)

**Section sources**
- [processors/document.py:1-52](file://app/media/processors/document.py#L1-L52)

### Content Moderation, Perceptual Hashing, and Quotas
- Virus scanning: Rejects files flagged by scanner.
- Content moderation: Heuristic checks for unsafe content.
- Perceptual hashing: Computes hashes and finds near-duplicates; logs warnings but allows similar uploads.
- Quota management: Enforces per-user/host/org limits before storage.

```mermaid
flowchart TD
Start(["File In"]) --> Scan["Virus scan"]
Scan --> Moderate["Content moderation"]
Moderate --> Hash["Compute perceptual hash"]
Hash --> FindNearDupes["Find near-duplicates"]
FindNearDupes --> LogWarn["Log warning (allow upload)"]
LogWarn --> Quota["Enforce quota"]
Quota --> End(["Proceed or reject"])
```

**Diagram sources**
- [service.py:136-183](file://app/media/service.py#L136-L183)
- [utils/perceptual_hash.py](file://app/media/utils/perceptual_hash.py)
- [utils/virus_scanner.py](file://app/media/utils/virus_scanner.py)
- [utils/content_moderator.py](file://app/media/utils/content_moderator.py)
- [utils/quota_manager.py](file://app/media/utils/quota_manager.py)

**Section sources**
- [service.py:136-183](file://app/media/service.py#L136-L183)

### Upload Workflows and Thumbnail Generation
Two primary upload flows:
- Streamed upload: Client sends multipart form data; server validates, stores, and enqueues processing.
- Presigned direct-to-storage: Server issues a presigned target; client uploads directly to storage; then confirms to trigger processing.

Thumbnail generation occurs asynchronously via Celery tasks that call the image processor to produce WebP variants.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Routes"
participant Service as "MediaService"
participant Backend as "StorageBackend"
participant Task as "Celery Task"
alt Streamed Upload
Client->>Routes : POST /api/media/upload/<module>
Routes->>Service : upload_photo(...)
Service->>Backend : save(raw_key, content_type)
Service->>Task : process_media_task.delay(media.id)
Task-->>Client : Poll /status until ready
else Presigned Direct Upload
Client->>Routes : POST /api/media/presign/<module>
Routes->>Backend : create_presigned_upload(...)
Backend-->>Client : url/method/fields/headers
Client->>Backend : PUT/POST file bytes
Client->>Routes : POST /api/media/confirm/<media_id>
Routes->>Task : process_media_task.delay(media.id)
Task-->>Client : Poll /status until ready
end
```

**Diagram sources**
- [routes.py:28-70](file://app/media/routes.py#L28-L70)
- [routes.py:586-704](file://app/media/routes.py#L586-L704)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

**Section sources**
- [routes.py:28-70](file://app/media/routes.py#L28-L70)
- [routes.py:586-704](file://app/media/routes.py#L586-L704)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

### CDN Integration
CDN URLs are optionally prepended for public objects:
- OCI backend returns CDN base URL when configured; otherwise falls back to endpoint/bucket path.
- Signed URLs are generated for private content (e.g., KYC) with expiry.

```mermaid
flowchart TD
Start(["Get URL"]) --> CheckSigned{"expires_in set?"}
CheckSigned --> |Yes| Sign["Generate presigned URL"]
CheckSigned --> |No| UseCDN{"CDN configured?"}
UseCDN --> |Yes| CDN["Return CDN/base + key"]
UseCDN --> |No| Endpoint["Return endpoint/bucket/key"]
Sign --> End(["URL"])
CDN --> End
Endpoint --> End
```

**Diagram sources**
- [storage/oci.py:54-68](file://app/media/storage/oci.py#L54-L68)

**Section sources**
- [storage/oci.py:27-68](file://app/media/storage/oci.py#L27-L68)

### Background Task Processing
Celery tasks handle:
- Photo processing: fetch raw, extract metadata, generate variants, update URLs and dimensions.
- Video URL processing: build embed/thumbnail/watch URLs.
- Document processing: store original and set fallback thumbnail.
- Retry logic with exponential backoff and jitter; permanent failure after max retries.
- Self-healing scheduled tasks to recover stuck pending/processing items.
- Cleanup of failed items older than threshold and marking for admin review.

```mermaid
flowchart TD
Start(["process_media_task"]) --> Load["Load media record"]
Load --> Skip{"Already ready?"}
Skip --> |Yes| Done(["Return ready"])
Skip --> |No| Attempts{"Attempts < max?"}
Attempts --> |No| Fail["Mark failed, log"]
Attempts --> |Yes| Type{"media_type"}
Type --> |photo| Photo["Fetch raw, process variants"]
Type --> |video_url| Video["Build YouTube URLs"]
Type --> |document| Doc["Store original, set fallback"]
Photo --> Update["Update urls/dimensions/status"]
Video --> Update
Doc --> Update
Update --> Audit["Audit completion"]
Audit --> Done
```

**Diagram sources**
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py:132-207](file://app/media/tasks.py#L132-L207)
- [tasks.py:262-350](file://app/media/tasks.py#L262-L350)
- [tasks.py:353-394](file://app/media/tasks.py#L353-L394)

**Section sources**
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)

## Dependency Analysis
Key dependencies and relationships:
- Routes depend on MediaService for business logic and on validators, quota manager, and storage backend.
- MediaService depends on models, processors, utilities, and Celery tasks.
- Storage abstraction isolates local and OCI implementations.
- Processors rely on PIL and optional PDF libraries; they interact with storage backend to persist variants.
- Utilities encapsulate security and moderation concerns.

```mermaid
graph LR
Routes["Routes"] --> Service["MediaService"]
Service --> Models["Models"]
Service --> Validators["UploadValidator"]
Service --> Quota["QuotaManager"]
Service --> Scanner["VirusScanner"]
Service --> Moderator["ContentModerator"]
Service --> Hasher["PerceptualHasher"]
Service --> Backend["StorageBackend"]
Backend --> Local["LocalStorageBackend"]
Backend --> OCI["OCIStorageBackend"]
Service --> ImageProc["ImageProcessor"]
Service --> VideoProc["YouTubeURLValidator"]
Service --> DocProc["DocumentProcessor"]
Service --> Tasks["Celery Tasks"]
```

**Diagram sources**
- [routes.py:28-155](file://app/media/routes.py#L28-L155)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

**Section sources**
- [routes.py:1-713](file://app/media/routes.py#L1-L713)
- [service.py:1-343](file://app/media/service.py#L1-L343)
- [storage/__init__.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [tasks.py:1-394](file://app/media/tasks.py#L1-L394)

## Performance Considerations
- Asynchronous processing offloads CPU-intensive image resizing and document handling from request threads.
- Responsive WebP variants reduce bandwidth and improve load times on low-bandwidth networks.
- SHA-256 deduplication reduces storage and network overhead for repeated uploads.
- Presigned direct-to-storage uploads bypass application server bottlenecks for large files.
- Chunked uploads support unreliable connections and improve resilience.
- Self-healing tasks prevent stuck jobs from blocking pipelines.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Upload returns 400 “No file provided”: Ensure multipart/form-data and presence of file field.
- Upload returns 400 “entity_id required”: Pass entity_id in form data.
- Processing stuck in “pending”: Verify Celery worker is running and tasks are enqueued.
- File not found in production: Confirm STORAGE_TYPE=oci and valid OCI credentials.
- Duplicate upload not deduplicated: Check if file content changed; hash must match exactly.

Additional diagnostics:
- Health endpoint returns database and Celery status, counts by processing state, oldest stuck item, and failed today count.
- Admin retry endpoint can re-queue failed media individually or in bulk.

**Section sources**
- [routes.py:215-300](file://app/media/routes.py#L215-L300)
- [routes.py:303-352](file://app/media/routes.py#L303-L352)
- [media_handling.md:493-502](file://Readme's/media_handling.md#L493-L502)

## Conclusion
The media management system provides a secure, scalable, and efficient pipeline for handling images, videos (via URLs), and documents. It combines strict validation, content moderation, virus scanning, perceptual hashing, and quota enforcement with flexible storage backends and robust background processing. The design enables zero-code migration between local and OCI storage, CDN-ready URL generation, and resilient operations through retries and self-healing tasks.

[No sources needed since this section summarizes without analyzing specific files]