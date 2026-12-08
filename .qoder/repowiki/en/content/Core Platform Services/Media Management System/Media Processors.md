# Media Processors

<cite>
**Referenced Files in This Document**
- [image.py](file://app/media/processors/image.py)
- [video.py](file://app/media/processors/video.py)
- [document.py](file://app/media/processors/document.py)
- [service.py](file://app/media/service.py)
- [models.py](file://app/media/models.py)
- [validators.py](file://app/media/validators.py)
- [tasks.py](file://app/media/tasks.py)
- [virus_scanner.py](file://app/media/utils/virus_scanner.py)
- [perceptual_hash.py](file://app/media/utils/perceptual_hash.py)
- [storage/__init__.py](file://app/media/storage/__init__.py)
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
This document explains the media processors for images, videos, and documents within the application. It covers how image thumbnails are generated, formats are converted, quality is optimized, and metadata is extracted; how YouTube URLs are validated and associated with entities; and how documents (including PDFs) are processed with validation and size limits. It also details format detection, compression algorithms, performance optimizations, practical workflows, custom transformations, error handling, and security considerations such as malicious file detection and resource limits.

## Project Structure
The media subsystem is organized into:
- Processors: image, video, and document processing logic
- Service: orchestration of upload, validation, scanning, hashing, storage, and async processing
- Models: persistent schema for media records and settings
- Validators: magic-byte sniffing and allow-list enforcement
- Tasks: Celery-based async processing pipeline with retries and self-healing
- Utils: virus scanning, perceptual hashing, quotas, and monitoring
- Storage: backend abstraction for local and cloud object storage
- Routes: HTTP endpoints for uploads, YouTube submission, status polling, and chunked uploads

```mermaid
graph TB
subgraph "HTTP Layer"
R["Routes<br/>upload, youtube, status"]
end
subgraph "Service Layer"
S["MediaService<br/>validate, scan, hash, store, queue"]
end
subgraph "Processors"
IP["ImageProcessor"]
VP["YouTubeURLValidator"]
DP["DocumentProcessor"]
end
subgraph "Async Pipeline"
T["Celery Tasks<br/>process_media_task"]
end
subgraph "Storage"
SB["Storage Backend<br/>local / oci / s3"]
end
subgraph "Security & Utils"
VS["VirusScanner"]
PH["PerceptualHasher"]
VLD["UploadValidator"]
end
R --> S
S --> VLD
S --> VS
S --> PH
S --> SB
S --> T
T --> IP
T --> DP
T --> VP
```

**Diagram sources**
- [routes.py:28-95](file://app/media/routes.py#L28-L95)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [image.py:7-155](file://app/media/processors/image.py#L7-L155)
- [video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [document.py:10-52](file://app/media/processors/document.py#L10-L52)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [validators.py:31-69](file://app/media/validators.py#L31-L69)
- [virus_scanner.py:16-135](file://app/media/utils/virus_scanner.py#L16-L135)
- [perceptual_hash.py:13-84](file://app/media/utils/perceptual_hash.py#L13-L84)

**Section sources**
- [routes.py:28-95](file://app/media/routes.py#L28-L95)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)

## Core Components
- ImageProcessor: Generates responsive WebP variants, supports animated images, computes SHA-256 hashes, and saves to storage via a backend.
- YouTubeURLValidator: Validates and extracts YouTube video IDs from multiple URL patterns.
- DocumentProcessor: Stores originals, detects PDFs, and returns safe fallback URLs for thumbnail consumers.
- MediaService: Orchestrates validation, quota checks, virus scanning, content moderation, hashing, duplicate checks, storage, and async processing.
- UploadValidator: Sniffs real MIME types using magic bytes and enforces module allow-lists and size limits.
- VirusScanner: Scans files using ClamAV when available, otherwise falls back to signature checks.
- PerceptualHasher: Computes average-hash fingerprints for near-duplicate detection.
- Storage Backend: Abstract interface implemented by local and cloud providers; used to save, retrieve, and delete files.

**Section sources**
- [image.py:7-155](file://app/media/processors/image.py#L7-L155)
- [video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [document.py:10-52](file://app/media/processors/document.py#L10-L52)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [validators.py:31-69](file://app/media/validators.py#L31-L69)
- [virus_scanner.py:16-135](file://app/media/utils/virus_scanner.py#L16-L135)
- [perceptual_hash.py:13-84](file://app/media/utils/perceptual_hash.py#L13-L84)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)

## Architecture Overview
The system follows a layered architecture:
- HTTP routes accept uploads or YouTube submissions
- Service layer validates inputs, enforces quotas, scans for threats, computes hashes, stores raw files, and queues async tasks
- Celery tasks perform heavy processing (image resizing, document handling, metadata extraction)
- Storage backend abstracts local/cloud persistence
- Security utilities protect against malware and near-duplicates

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Media Routes"
participant Service as "MediaService"
participant Validator as "UploadValidator"
participant Scanner as "VirusScanner"
participant Hasher as "PerceptualHasher"
participant Storage as "Storage Backend"
participant Task as "Celery Task"
participant Processor as "Image/Document Processor"
Client->>Routes : POST /api/media/upload/<module>
Routes->>Service : upload_photo(...)
Service->>Validator : validate(file, module, config)
Validator-->>Service : (is_valid, error)
Service->>Scanner : scan(file)
Scanner-->>Service : (clean, threat)
Service->>Hasher : compute(file)
Hasher-->>Service : perceptual_hash
Service->>Storage : save(raw_key, content_type)
Storage-->>Service : url/key
Service->>Task : process_media_task.delay(media.id)
Task->>Processor : process(file_data, prefix, backend)
Processor-->>Task : urls + metadata
Task->>Storage : save(variants)
Task-->>Service : update Media.urls/status
```

**Diagram sources**
- [routes.py:28-69](file://app/media/routes.py#L28-L69)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [validators.py:31-69](file://app/media/validators.py#L31-L69)
- [virus_scanner.py:104-135](file://app/media/utils/virus_scanner.py#L104-L135)
- [perceptual_hash.py:20-49](file://app/media/utils/perceptual_hash.py#L20-L49)
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [image.py:52-117](file://app/media/processors/image.py#L52-L117)
- [document.py:17-52](file://app/media/processors/document.py#L17-L52)

## Detailed Component Analysis

### Image Processor
Capabilities:
- Thumbnail generation across predefined sizes
- Format conversion to WebP with aggressive compression
- Quality optimization tuned for Africa-first constraints
- Animated image support (GIF/WebP) with frame limiting
- SHA-256 hashing for deduplication

Key behaviors:
- Detects animated images and handles frames efficiently
- Converts modes appropriately before saving
- Saves each variant to storage and returns a map of size names to URLs

```mermaid
flowchart TD
Start(["Start"]) --> Open["Open image"]
Open --> Animate{"Animated?"}
Animate --> |Yes| Tiny["Generate tiny from first frames"]
Animate --> |No| Static["Resize per size"]
Tiny --> SaveTiny["Save WEBP tiny"]
Static --> Convert["Convert mode (RGB/RGBA)"]
Convert --> SaveVariant["Save WEBP variant"]
SaveTiny --> NextSize["Next size"]
SaveVariant --> NextSize
NextSize --> Done(["Return {size:url}"])
```

**Diagram sources**
- [image.py:28-117](file://app/media/processors/image.py#L28-L117)

Practical examples:
- Uploading a photo triggers variant generation and storage of original plus thumbnails
- Animated GIFs produce a tiny animated WebP and other sizes fall back to original frames

Error handling:
- Exceptions during image opening or saving are caught upstream in task processing

Performance notes:
- Uses LANCZOS resampling
- Limits frames for animated images to reduce CPU usage
- Aggressive WebP quality and method selection

**Section sources**
- [image.py:7-155](file://app/media/processors/image.py#L7-L155)

### Video Processor (YouTube URL Validation)
Capabilities:
- Validates YouTube URLs and extracts video IDs
- No local storage; YouTube serves as CDN
- Produces embed, thumbnail, and watch URLs

Validation patterns:
- Supports standard watch URLs, embed URLs, and short youtu.be links

Integration:
- Service registers a video_url type media record with precomputed URLs

```mermaid
flowchart TD
Input["YouTube URL"] --> Validate["Match known patterns"]
Validate --> |Match| Extract["Extract video ID"]
Validate --> |No match| Reject["Reject invalid URL"]
Extract --> Build["Build embed/thumbnail/watch URLs"]
Build --> Store["Store media record with urls"]
```

**Diagram sources**
- [video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [service.py:260-294](file://app/media/service.py#L260-L294)

**Section sources**
- [video.py:6-26](file://app/media/processors/video.py#L6-L26)
- [service.py:260-294](file://app/media/service.py#L260-L294)

### Document Processor
Capabilities:
- Stores original documents
- Detects PDFs by magic bytes
- Returns original and fallback thumbnail URLs
- Optionally inspects PDF page count if libraries are present

Behavior:
- If PDF detected, attempts to read page count for logging
- Always saves original and sets tiny to original as fallback

```mermaid
flowchart TD
Start(["Start"]) --> Read["Read header"]
Read --> IsPDF{"Starts with %PDF?"}
IsPDF --> |Yes| Inspect["Try inspect pages"]
IsPDF --> |No| Skip["Skip inspection"]
Inspect --> SaveOrig["Save original"]
Skip --> SaveOrig
SaveOrig --> Return["Return {original, tiny}"]
```

**Diagram sources**
- [document.py:17-52](file://app/media/processors/document.py#L17-L52)

**Section sources**
- [document.py:10-52](file://app/media/processors/document.py#L10-L52)

### Processing Pipeline and Tasks
Responsibilities:
- Enqueue processing after upload
- Retry with exponential backoff
- Track attempts, timing, and errors
- Self-heal stuck jobs
- Update Media records with results

```mermaid
sequenceDiagram
participant Queue as "Celery Queue"
participant Task as "process_media_task"
participant Photo as "_process_photo"
participant Doc as "_process_document"
participant YT as "_process_video_url"
participant DB as "Database"
Queue->>Task : media_id
Task->>DB : load Media
alt media_type == photo
Task->>Photo : fetch raw, extract dims, generate variants
Photo-->>Task : urls, width, height, is_animated
else media_type == video_url
Task->>YT : build embed/thumbnail/watch
YT-->>Task : urls
else document/pdf
Task->>Doc : store original, return urls
Doc-->>Task : urls
end
Task->>DB : set status=ready, urls, timestamps
```

**Diagram sources**
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py:132-207](file://app/media/tasks.py#L132-L207)

**Section sources**
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [tasks.py:132-207](file://app/media/tasks.py#L132-L207)

### Validation and Security
- UploadValidator sniffs real MIME types using magic signatures and enforces module allow-lists and size limits
- VirusScanner uses ClamAV when available, otherwise falls back to signature checks
- PerceptualHasher computes average-hash fingerprints for near-duplicate detection
- Quotas enforced at upload time based on user/module configuration

```mermaid
flowchart TD
In["File input"] --> Size["Check size limit"]
Size --> Magic["Sniff MIME via magic bytes"]
Magic --> Allow{"Allowed type?"}
Allow --> |No| Reject["Reject with reason"]
Allow --> |Yes| Scan["Virus scan (ClamAV or signatures)"]
Scan --> Clean{"Clean?"}
Clean --> |No| Block["Block and report threat"]
Clean --> |Yes| Hash["Compute SHA-256 and perceptual hash"]
Hash --> Dedup{"Exact/near duplicates?"}
Dedup --> |Exact| Reuse["Reuse existing record"]
Dedup --> |Near| Log["Log similarity"]
Dedup --> |None| Proceed["Proceed to storage and queue"]
```

**Diagram sources**
- [validators.py:31-69](file://app/media/validators.py#L31-L69)
- [virus_scanner.py:104-135](file://app/media/utils/virus_scanner.py#L104-L135)
- [perceptual_hash.py:20-84](file://app/media/utils/perceptual_hash.py#L20-L84)
- [service.py:117-185](file://app/media/service.py#L117-L185)

**Section sources**
- [validators.py:31-69](file://app/media/validators.py#L31-L69)
- [virus_scanner.py:16-135](file://app/media/utils/virus_scanner.py#L16-L135)
- [perceptual_hash.py:13-84](file://app/media/utils/perceptual_hash.py#L13-L84)
- [service.py:117-185](file://app/media/service.py#L117-L185)

### Storage Backend Abstraction
- Provides save, delete, get_url, exists, get_raw, and optional presigned upload methods
- Factory selects backend based on configuration (local, OCI, S3)

```mermaid
classDiagram
class StorageBackend {
+save(file_obj, storage_key, content_type) string
+delete(storage_key) bool
+get_url(storage_key, expires_in) string
+exists(storage_key) bool
+get_raw(storage_key) file_like
+create_presigned_upload(storage_key, content_type, expires_in) dict
}
```

**Diagram sources**
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)

**Section sources**
- [storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)

## Dependency Analysis
High-level dependencies:
- Routes depend on MediaService for business logic
- MediaService depends on UploadValidator, VirusScanner, PerceptualHasher, Storage Backend, and Celery Tasks
- Tasks depend on ImageProcessor, DocumentProcessor, and Storage Backend
- Models define persistent structures for Media and MediaSettings

```mermaid
graph LR
Routes["Routes"] --> Service["MediaService"]
Service --> Validator["UploadValidator"]
Service --> Scanner["VirusScanner"]
Service --> Hasher["PerceptualHasher"]
Service --> Storage["Storage Backend"]
Service --> Tasks["Celery Tasks"]
Tasks --> ImageProc["ImageProcessor"]
Tasks --> DocProc["DocumentProcessor"]
Tasks --> Storage
Models["Models"] -.-> Service
Models -.-> Tasks
```

**Diagram sources**
- [routes.py:28-95](file://app/media/routes.py#L28-L95)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [models.py:21-348](file://app/media/models.py#L21-L348)

**Section sources**
- [routes.py:28-95](file://app/media/routes.py#L28-L95)
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [tasks.py:17-130](file://app/media/tasks.py#L17-L130)
- [models.py:21-348](file://app/media/models.py#L21-L348)

## Performance Considerations
- Image processing uses efficient resampling and limits frames for animated images
- WebP quality and method are tuned for small file sizes while preserving visual fidelity
- Perceptual hashing operates on reduced-size grayscale images for speed
- Celery tasks include retry with exponential backoff and jitter to handle transient failures
- Self-healing tasks recover stuck pending or processing items
- Storage backends can serve files directly (presigned URLs) to reduce server load

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Invalid YouTube URL: Ensure the URL matches supported patterns; service raises an error otherwise
- File too large or disallowed type: Check module config and UploadValidator output
- Virus detected: Review VirusScanner logs and threat name; block upload
- Near-duplicate warning: Logged but not rejected; consider adjusting threshold if needed
- Stuck processing: Use health endpoint and admin retry endpoint; scheduled cleanup re-queues stuck items
- Storage errors: Verify backend availability and permissions; tasks log and retry where appropriate

Operational tips:
- Monitor /api/media/health for database and Celery worker status
- Use /api/media/admin/retry-failed to manually re-queue failed items
- Inspect MediaProcessingJob records for detailed job outcomes

**Section sources**
- [routes.py:215-300](file://app/media/routes.py#L215-L300)
- [routes.py:303-352](file://app/media/routes.py#L303-L352)
- [tasks.py:262-394](file://app/media/tasks.py#L262-L394)

## Conclusion
The media processors provide robust, secure, and scalable handling of images, videos, and documents. They integrate validation, security scanning, hashing, and asynchronous processing to deliver optimized outputs while maintaining strong error handling and operational observability. The design supports flexible storage backends and extensible processing pipelines suitable for diverse modules and use cases.

[No sources needed since this section summarizes without analyzing specific files]