# Content Moderation System

<cite>
**Referenced Files in This Document**
- [service.py](file://app/media/service.py)
- [models.py](file://app/media/models.py)
- [settings_service.py](file://app/media/settings_service.py)
- [perceptual_hash.py](file://app/media/utils/perceptual_hash.py)
- [virus_scanner.py](file://app/media/utils/virus_scanner.py)
- [content_moderator.py](file://app/media/utils/content_moderator.py)
- [quota_manager.py](file://app/media/utils/quota_manager.py)
- [Moderation.md](file://Readme's/Moderation.md)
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
This document explains the content moderation system for media uploads, focusing on virus scanning, perceptual hashing for near-duplicate detection, and quota management. It covers how uploads are validated, scanned, moderated, deduplicated, and stored; how settings are configured and cached; and how quotas are enforced per user and module. Practical workflows, configuration guidance, security considerations, and performance optimizations are included to help developers integrate and operate the system safely and efficiently.

## Project Structure
The moderation pipeline is implemented under the media module and integrates with utilities for scanning, moderation, hashing, and quotas. Settings are persisted in a single-row model with Redis caching. The upload flow orchestrates validation, quota checks, virus scanning, content moderation, hashing, duplicate checks, storage, and async processing.

```mermaid
graph TB
A["MediaService.upload_photo"] --> B["UploadValidator.validate"]
A --> C["QuotaManager.enforce_quota"]
A --> D["VirusScanner.scan"]
A --> E["ContentModerator.moderate"]
A --> F["ImageProcessor.compute_hash"]
A --> G["PerceptualHasher.compute"]
A --> H["Exact duplicate check (SHA-256)"]
A --> I["Near-duplicate check (perceptual hash)"]
A --> J["Storage backend.save"]
A --> K["Create Media record"]
A --> L["Queue Celery task"]
M["MediaSettingsService.get_effective_config"] --> N["MediaService._get_module_config"]
O["MediaSettings.get + Redis cache"] --> M
```

**Diagram sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [settings_service.py:92-144](file://app/media/settings_service.py#L92-L144)
- [models.py:130-190](file://app/media/models.py#L130-L190)

**Section sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)
- [models.py:21-234](file://app/media/models.py#L21-L234)

## Core Components
- Virus scanner: Integrates ClamAV when available and falls back to signature checks.
- Content moderator: Applies lightweight heuristics (dimensions, aspect ratio, brightness, color variance).
- Perceptual hasher: Computes average hashes and compares using Hamming distance for near-duplicates.
- Quota manager: Enforces per-user storage limits, with optional module overrides.
- Settings service: Provides effective configuration from database-backed settings with Redis caching.
- Media service: Orchestrates the end-to-end upload workflow including validation, scanning, moderation, hashing, deduplication, storage, and async processing.

Key responsibilities and interactions are detailed in the following sections.

**Section sources**
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)
- [content_moderator.py:1-121](file://app/media/utils/content_moderator.py#L1-L121)
- [perceptual_hash.py:1-84](file://app/media/utils/perceptual_hash.py#L1-L84)
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)
- [service.py:98-258](file://app/media/service.py#L98-L258)

## Architecture Overview
The upload pipeline enforces security and quality at multiple stages:
- Validation ensures file type and size constraints based on module config and DB settings.
- Quota enforcement prevents exceeding per-user storage limits.
- Virus scanning blocks malicious files using ClamAV or signature fallback.
- Content moderation applies heuristic filters to reject suspicious images.
- Hashing computes SHA-256 and perceptual hashes for exact and near-duplicate detection.
- Storage persists raw files and creates a Media record.
- Async processing handles optimization and thumbnail generation via Celery.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Service as "MediaService"
participant Validator as "UploadValidator"
participant Quota as "QuotaManager"
participant Scanner as "VirusScanner"
participant Moderator as "ContentModerator"
participant Hasher as "PerceptualHasher"
participant Storage as "Storage Backend"
participant DB as "Database"
participant Celery as "Celery Task"
Client->>Service : upload_photo(file, module, entity_id, uploader_user_id)
Service->>Validator : validate(file, module, config)
Validator-->>Service : valid?
Service->>Quota : enforce_quota(user_id, file_size, module)
Quota-->>Service : ok or raise
Service->>Scanner : scan(file, filename)
Scanner-->>Service : clean? threat?
Service->>Moderator : moderate(file)
Moderator-->>Service : safe? reason?
Service->>Hasher : compute(file)
Hasher-->>Service : perceptual_hash
Service->>DB : check exact duplicate (sha256)
DB-->>Service : existing?
Service->>Hasher : find_near_duplicates(perceptual_hash, existing_hashes)
Hasher-->>Service : matches?
Service->>Storage : save(raw_key, file)
Storage-->>Service : key
Service->>DB : create Media record
Service->>Celery : process_media_task(media.id)
Celery-->>Service : queued
Service-->>Client : {media_id, status, poll_url}
```

**Diagram sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [perceptual_hash.py:19-84](file://app/media/utils/perceptual_hash.py#L19-L84)
- [virus_scanner.py:103-135](file://app/media/utils/virus_scanner.py#L103-L135)
- [content_moderator.py:95-121](file://app/media/utils/content_moderator.py#L95-L121)
- [quota_manager.py:76-85](file://app/media/utils/quota_manager.py#L76-L85)

## Detailed Component Analysis

### Virus Scanning Integration
- Primary path: Attempts to run ClamAV daemon via subprocess; parses output to detect threats.
- Fallback path: Signature-based checks against known malicious patterns in the first 4KB of the file.
- Fail-open behavior: On timeouts or errors, scans return clean to avoid blocking legitimate uploads.
- Temp file handling: Writes uploaded content to a temporary file for ClamAV and cleans up afterward.

```mermaid
flowchart TD
Start(["scan(file_obj, filename)"]) --> WriteTmp["Write file to temp file"]
WriteTmp --> TryClamav{"ClamAV available?"}
TryClamav --> |Yes| RunClamav["Run clamdscan"]
RunClamav --> Result{"Return code"}
Result --> |0| Clean["Return clean"]
Result --> |1| Threat["Parse threat name<br/>Return infected"]
Result --> |Other| Warn["Log warning<br/>Return clean (fail open)"]
TryClamav --> |No| SigCheck["Signature scan (first 4KB)"]
SigCheck --> Found{"Pattern found?"}
Found --> |Yes| Infected["Return infected"]
Found --> |No| Clean
Clean --> Cleanup["Delete temp file"]
Infected --> Cleanup
Warn --> Cleanup
```

**Diagram sources**
- [virus_scanner.py:32-135](file://app/media/utils/virus_scanner.py#L32-L135)

**Section sources**
- [virus_scanner.py:1-135](file://app/media/utils/virus_scanner.py#L1-L135)

### Perceptual Hashing for Near-Duplicate Detection
- Algorithm: Average hash (aHash) computed by converting to grayscale, resizing to a small grid, comparing pixel values to the mean, and encoding bits into a hex string.
- Similarity metric: Hamming distance between two hashes; lower distance indicates higher similarity.
- Threshold configuration: Controlled by perceptual_hash_threshold in MediaSettings; default threshold is 6 bits out of 64.
- Near-duplicate detection: Compares target hash against existing hashes within the same module and entity context; logs but does not reject similar uploads.

```mermaid
flowchart TD
Compute["compute(file_obj)"] --> Open["Open image"]
Open --> Gray["Convert to grayscale"]
Gray --> Resize["Resize to NxN (default 8x8)"]
Resize --> Mean["Compute mean pixel value"]
Mean --> Bits["Generate bits (pixel > mean)"]
Bits --> Hex["Encode bits to hex string"]
Hex --> Return["Return hex hash"]
Compare["find_near_duplicates(target, existing, threshold)"] --> Loop["For each existing hash"]
Loop --> Dist["Hamming distance"]
Dist --> Check{"dist <= threshold?"}
Check --> |Yes| Add["Add (hash, dist) to results"]
Check --> |No| Next["Next"]
Add --> Sort["Sort by distance"]
Sort --> ReturnList["Return sorted list"]
```

**Diagram sources**
- [perceptual_hash.py:19-84](file://app/media/utils/perceptual_hash.py#L19-L84)

**Section sources**
- [perceptual_hash.py:1-84](file://app/media/utils/perceptual_hash.py#L1-L84)
- [models.py:38-45](file://app/media/models.py#L38-L45)
- [service.py:146-183](file://app/media/service.py#L146-L183)

### Quota Management
- Enforcement: Checks current usage against configured quota before allowing upload; raises an error if exceeded.
- Configuration: Defaults can be overridden per module via MEDIA_MODULE_CONFIG; effective bytes derived from DB settings.
- Usage calculation: Sums file sizes of non-deleted Media records for the user, optionally filtered by module.
- Status reporting: Returns detailed quota status including used, remaining, and percentage.

```mermaid
flowchart TD
Start(["enforce_quota(user_id, file_size, module)"]) --> GetQuota["get_user_quota(user_id, module)"]
GetQuota --> GetUsage["get_user_usage(user_id, module)"]
GetUsage --> Remaining["remaining = quota - usage"]
Remaining --> Check{"file_size <= remaining?"}
Check --> |No| Raise["Raise ValueError with details"]
Check --> |Yes| Allow["Allow upload"]
Allow --> End(["Return True"])
Raise --> End
```

**Diagram sources**
- [quota_manager.py:23-107](file://app/media/utils/quota_manager.py#L23-L107)

**Section sources**
- [quota_manager.py:1-107](file://app/media/utils/quota_manager.py#L1-L107)
- [service.py:124-135](file://app/media/service.py#L124-L135)

### Content Filtering Rules
- Dimension checks: Rejects extremely large or tiny images to prevent DoS.
- Aspect ratio checks: Rejects extreme aspect ratios.
- Brightness checks: Rejects nearly black or white images that may indicate steganography or spam.
- Color variance checks: Rejects solid color images that suggest placeholder abuse.
- Extensibility: Designed to integrate external ML APIs (e.g., AWS Rekognition) for advanced moderation.

```mermaid
flowchart TD
Start(["moderate(file_obj, width, height)"]) --> DimCheck{"width/height provided?"}
DimCheck --> |Yes| Dimensions["check_dimensions(width, height)"]
Dimensions --> Ratio["check_aspect_ratio(width, height)"]
DimCheck --> |No| Brightness["check_brightness(file_obj)"]
Ratio --> Brightness
Brightness --> Variance["check_color_variance(file_obj)"]
Variance --> Result{"All checks pass?"}
Result --> |Yes| Safe["Return (True, '')"]
Result --> |No| Unsafe["Return (False, reason)"]
```

**Diagram sources**
- [content_moderator.py:34-121](file://app/media/utils/content_moderator.py#L34-L121)

**Section sources**
- [content_moderator.py:1-121](file://app/media/utils/content_moderator.py#L1-L121)

### Settings and Scan Result Caching
- Database-backed settings: MediaSettings stores platform-wide flags and thresholds (virus scanning, content moderation, perceptual hashing, quotas, quality, CDN).
- Redis caching: MediaSettings.get caches settings in Redis for 5 minutes; invalidates on save.
- Effective configuration: MediaSettingsService.get_effective_config merges DB settings with Flask config defaults, providing consistent values across services.
- Module overrides: Supports per-module max sizes and allowed types via module_overrides.

```mermaid
classDiagram
class MediaSettings {
+bool virus_scan_enabled
+bool content_moderation_enabled
+bool perceptual_hash_enabled
+int perceptual_hash_threshold
+int max_photo_size_mb
+int max_document_size_mb
+string upload_rate_limit
+string chunked_upload_rate_limit
+int webp_quality
+int avif_quality
+int jpeg_quality
+int user_quota_mb
+int host_quota_mb
+int org_quota_mb
+bool quota_enforcement_enabled
+json module_overrides
+string cdn_base_url
+int signed_url_expiry_seconds
+get() MediaSettings
+save(updated_by_id) tuple
+to_dict() dict
}
class MediaSettingsService {
+get_all() dict
+get(key, default) any
+update(data, updated_by_id) tuple
+get_effective_config() dict
}
MediaSettingsService --> MediaSettings : "reads/writes"
```

**Diagram sources**
- [models.py:21-234](file://app/media/models.py#L21-L234)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)

**Section sources**
- [models.py:21-234](file://app/media/models.py#L21-L234)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)

### Upload Workflow Orchestration
- Steps:
  1. Validate file against module config and DB settings.
  2. Enforce quota for the uploader.
  3. Scan for viruses (ClamAV or signatures).
  4. Moderate content (heuristics).
  5. Compute SHA-256 and perceptual hash.
  6. Check exact duplicates (SHA-256) and near-duplicates (perceptual hash).
  7. Save raw file to storage and create Media record.
  8. Queue async processing (optimization, thumbnails).
  9. Return metadata including poll URL and quota status.

```mermaid
flowchart TD
A["upload_photo"] --> V["Validate"]
V --> Q["Enforce Quota"]
Q --> S["Virus Scan"]
S --> M["Content Moderate"]
M --> H["Compute Hashes"]
H --> D1["Exact Duplicate Check"]
D1 --> D2["Near-Duplicate Check"]
D2 --> Store["Save to Storage"]
Store --> Record["Create Media Record"]
Record --> Queue["Queue Celery Task"]
Queue --> Return["Return Response"]
```

**Diagram sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)

**Section sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)

### Practical Examples and Workflows
- Upload a photo:
  - Call MediaService.upload_photo with file, module, entity_id, and uploader_user_id.
  - The system validates, enforces quota, scans, moderates, hashes, deduplicates, stores, and queues processing.
  - Response includes media_id, status, poll_url, and quota_remaining.
- Configure thresholds:
  - Update MediaSettings via MediaSettingsService.update to adjust perceptual_hash_threshold, virus_scan_enabled, content_moderation_enabled, and quotas.
  - Changes are persisted and Redis cache invalidated; effective config reflects updates immediately after next read.
- Custom filters:
  - Extend ContentModerator with additional checks (e.g., NSFW detection via external API) and integrate into the moderate method.
- Quota enforcement:
  - Use QuotaManager.enforce_quota before uploads; handle ValueError to inform users of remaining quota.

**Section sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [settings_service.py:38-90](file://app/media/settings_service.py#L38-L90)
- [quota_manager.py:76-107](file://app/media/utils/quota_manager.py#L76-L107)

## Dependency Analysis
- MediaService depends on:
  - UploadValidator for file validation.
  - QuotaManager for storage limits.
  - VirusScanner for malware detection.
  - ContentModerator for heuristic checks.
  - ImageProcessor for hashing and animation detection.
  - PerceptualHasher for near-duplicate detection.
  - Storage backend for persistence.
  - MediaSettingsService for effective configuration.
- Settings flow:
  - MediaSettings.get reads from Redis cache or DB, creating defaults if missing.
  - MediaSettingsService.get_effective_config merges DB settings with Flask config defaults.
- Moderation dashboard:
  - Unified queue and actions are supported by the broader moderation system documented in Moderation.md.

```mermaid
graph LR
Service["MediaService"] --> Validator["UploadValidator"]
Service --> Quota["QuotaManager"]
Service --> Scanner["VirusScanner"]
Service --> Moderator["ContentModerator"]
Service --> ImgProc["ImageProcessor"]
Service --> PH["PerceptualHasher"]
Service --> Storage["Storage Backend"]
Service --> Settings["MediaSettingsService"]
Settings --> Model["MediaSettings"]
```

**Diagram sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [settings_service.py:92-144](file://app/media/settings_service.py#L92-L144)
- [models.py:130-190](file://app/media/models.py#L130-L190)

**Section sources**
- [service.py:98-258](file://app/media/service.py#L98-L258)
- [settings_service.py:1-169](file://app/media/settings_service.py#L1-L169)
- [Moderation.md:1-283](file://Readme's/Moderation.md#L1-L283)

## Performance Considerations
- Redis caching: MediaSettings.get caches settings for 5 minutes to reduce DB load; invalidate on changes.
- Lightweight hashing: aHash uses small image grids to minimize CPU cost while detecting near-duplicates.
- Heuristic moderation: Downsample images during brightness and color variance checks to speed up processing.
- Fail-open scanning: ClamAV timeouts and errors return clean to avoid blocking uploads; log warnings for observability.
- Async processing: Heavy tasks (optimization, thumbnails) are queued via Celery to keep upload latency low.
- Quota checks: Summation over non-deleted Media records; consider indexing and aggregation strategies for high-volume scenarios.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
- Virus scan failures:
  - If ClamAV is unavailable or times out, the system falls back to signature checks; verify clamdscan availability and logs.
- Content moderation rejections:
  - Review dimension, aspect ratio, brightness, and color variance thresholds; adjust ContentModerator constants or extend checks.
- Quota exceeded:
  - Inspect QuotaManager.get_user_usage and get_user_quota; ensure module-specific overrides are set correctly.
- Near-duplicate logs:
  - Check application logs for near-duplicate detections; adjust perceptual_hash_threshold if too strict or lenient.
- Settings not applying:
  - Ensure MediaSettingsService.update is called and cache is invalidated; verify effective config via get_effective_config.

**Section sources**
- [virus_scanner.py:32-135](file://app/media/utils/virus_scanner.py#L32-L135)
- [content_moderator.py:34-121](file://app/media/utils/content_moderator.py#L34-L121)
- [quota_manager.py:23-107](file://app/media/utils/quota_manager.py#L23-L107)
- [settings_service.py:38-90](file://app/media/settings_service.py#L38-L90)

## Conclusion
The content moderation system provides a robust, configurable pipeline for secure and high-quality media uploads. It integrates virus scanning, heuristic content moderation, perceptual hashing for near-duplicate detection, and per-user quota enforcement. Settings are centrally managed with Redis caching, and the upload workflow is orchestrated to balance security, performance, and user experience. Developers can extend moderation rules, tune thresholds, and integrate external services to meet specific requirements while maintaining auditability and reliability.

[No sources needed since this section summarizes without analyzing specific files]