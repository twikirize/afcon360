# Storage Backends

<cite>
**Referenced Files in This Document**
- [app/media/storage/__init__.py](file://app/media/storage/__init__.py)
- [app/media/storage/local.py](file://app/media/storage/local.py)
- [app/media/storage/oci.py](file://app/media/storage/oci.py)
- [app/media/service.py](file://app/media/service.py)
- [app/media/models.py](file://app/media/models.py)
- [app/config.py](file://app/config.py)
- [app/media/settings_service.py](file://app/media/settings_service.py)
- [app/media/routes.py](file://app/media/routes.py)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md)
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
This document explains the media storage abstraction layer that supports local filesystem and Oracle Cloud Infrastructure (OCI) Object Storage backends. It covers the storage interface contract, backend registration and selection logic, configuration options, directory structure and file naming conventions for local storage, OCI authentication and bucket operations, CDN integration, URL generation, security considerations, and practical usage examples.

## Project Structure
The storage subsystem lives under `app/media/storage` with a clear separation between:
- Abstraction and factory: `app/media/storage/__init__.py`
- Local filesystem implementation: `app/media/storage/local.py`
- OCI S3-compatible implementation: `app/media/storage/oci.py`

Media orchestration, validation, hashing, quota checks, and async processing live in `app/media/service.py`. Configuration is centralized in `app/config.py`, while runtime settings can be overridden through `app/media/settings_service.py`. The `Media` model persists storage keys and metadata in `app/media/models.py`.

```mermaid
graph TB
A["MediaService<br/>upload_photo()"] --> B["Storage Backend Factory<br/>get_storage_backend()"]
B --> C["LocalStorageBackend"]
B --> D["OCIStorageBackend"]
A --> E["Media Model<br/>storage_key, urls"]
A --> F["Settings Service<br/>effective config"]
A --> G["Config<br/>STORAGE_TYPE, MEDIA_*, OCI_*"]
```

**Diagram sources**
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/media/storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [app/media/storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)
- [app/media/service.py:98-258](file://app/media/service.py#L98-L258)
- [app/media/models.py:237-323](file://app/media/models.py#L237-L323)
- [app/media/settings_service.py:123-144](file://app/media/settings_service.py#L123-L144)
- [app/config.py:498-604](file://app/config.py#L498-L604)

**Section sources**
- [app/media/storage/__init__.py:1-66](file://app/media/storage/__init__.py#L1-L66)
- [app/media/storage/local.py:1-50](file://app/media/storage/local.py#L1-L50)
- [app/media/storage/oci.py:1-138](file://app/media/storage/oci.py#L1-L138)
- [app/media/service.py:1-343](file://app/media/service.py#L1-L343)
- [app/media/models.py:1-348](file://app/media/models.py#L1-L348)
- [app/config.py:498-604](file://app/config.py#L498-L604)
- [app/media/settings_service.py:123-144](file://app/media/settings_service.py#L123-L144)

## Core Components
- StorageBackend abstract base class defines the contract: save, delete, get_url, exists, get_raw, create_presigned_upload.
- LocalStorageBackend implements filesystem persistence under a configurable base path and returns URLs based on a configurable prefix.
- OCIStorageBackend uses boto3 against an S3-compatible endpoint to upload, read, sign URLs, and generate presigned uploads.
- get_storage_backend selects the backend at runtime using STORAGE_TYPE from Flask config.

Key behaviors:
- Local backend creates directories as needed and writes files directly to disk.
- OCI backend sets ACLs per module configuration and supports both public and private content via signed URLs.
- Presigned upload support allows clients to upload directly to storage when available; local backend raises NotImplementedError so callers fall back to server-streamed uploads.

**Section sources**
- [app/media/storage/__init__.py:8-66](file://app/media/storage/__init__.py#L8-L66)
- [app/media/storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [app/media/storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)

## Architecture Overview
The media service orchestrates uploads by validating inputs, enforcing quotas, scanning for viruses, moderating content, computing hashes, deduplicating, persisting metadata, and delegating actual storage to the selected backend.

```mermaid
sequenceDiagram
participant Client as "Client"
participant Routes as "Media Routes"
participant Service as "MediaService.upload_photo()"
participant Validator as "UploadValidator"
participant Quota as "QuotaManager"
participant Scanner as "VirusScanner"
participant Moderator as "ContentModerator"
participant Hasher as "ImageProcessor"
participant Backend as "StorageBackend"
participant DB as "Media Model"
Client->>Routes : POST /api/media/upload
Routes->>Service : upload_photo(file, module, entity_id, ...)
Service->>Validator : validate(file, module, module_config)
Validator-->>Service : valid or error
Service->>Quota : enforce_quota(user_id, size, module)
Service->>Scanner : scan(file)
Scanner-->>Service : clean or threat
Service->>Moderator : moderate(file)
Moderator-->>Service : safe or reason
Service->>Hasher : compute_hash(file)
Hasher-->>Service : sha256
Service->>DB : check duplicates by sha256
DB-->>Service : existing or none
Service->>Backend : save(file_obj, storage_key, content_type)
Backend-->>Service : url/path
Service->>DB : create Media record
Service-->>Routes : {media_id, status, poll_url}
```

**Diagram sources**
- [app/media/service.py:98-258](file://app/media/service.py#L98-L258)
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/media/models.py:237-323](file://app/media/models.py#L237-L323)

## Detailed Component Analysis

### Storage Interface Contract
The storage interface requires:
- save(file_obj, storage_key, content_type) -> str
- delete(storage_key) -> bool
- get_url(storage_key, expires_in=None) -> str
- exists(storage_key) -> bool
- get_raw(storage_key) -> file-like
- create_presigned_upload(storage_key, content_type, expires_in=900) -> dict

Local backend does not support presigned uploads and raises NotImplementedError, prompting callers to stream uploads through the application.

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
class LocalStorageBackend {
-_get_base_path() string
+save(file_obj, storage_key, content_type) string
+delete(storage_key) bool
+get_url(storage_key, expires_in) string
+exists(storage_key) bool
+get_raw(storage_key) file_like
}
class OCIStorageBackend {
-_get_client() client
+save(file_obj, storage_key, content_type) string
+delete(storage_key) bool
+get_url(storage_key, expires_in) string
+exists(storage_key) bool
+get_raw(storage_key) file_like
+create_presigned_upload(storage_key, content_type, expires_in) dict
}
StorageBackend <|-- LocalStorageBackend
StorageBackend <|-- OCIStorageBackend
```

**Diagram sources**
- [app/media/storage/__init__.py:8-47](file://app/media/storage/__init__.py#L8-L47)
- [app/media/storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [app/media/storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)

**Section sources**
- [app/media/storage/__init__.py:8-47](file://app/media/storage/__init__.py#L8-L47)

### Backend Registration and Selection Logic
Selection is driven by the STORAGE_TYPE environment variable mapped into Flask config:
- 'oci' -> OCIStorageBackend
- 's3' -> S3StorageBackend (if implemented)
- default -> LocalStorageBackend

The factory is called lazily per request/task to avoid import-time coupling.

```mermaid
flowchart TD
Start(["Request"]) --> ReadCfg["Read STORAGE_TYPE from Flask config"]
ReadCfg --> Check{"Value?"}
Check --> |oci| UseOCI["Instantiate OCIStorageBackend"]
Check --> |s3| UseS3["Instantiate S3StorageBackend"]
Check --> |other| UseLocal["Instantiate LocalStorageBackend"]
UseOCI --> End(["Return backend"])
UseS3 --> End
UseLocal --> End
```

**Diagram sources**
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/config.py:498-516](file://app/config.py#L498-L516)

**Section sources**
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/config.py:498-516](file://app/config.py#L498-L516)

### Local Storage Implementation
Directory structure:
- Base path configured by MEDIA_LOCAL_PATH (default /tmp/afcon360_media).
- Directories are created automatically as needed.
- Files are written under the base path using the provided storage_key.

File naming conventions:
- storage_key follows the pattern module/entity_id/raw/sha256[:16]_original_filename.
- Example key shape: accommodation/<entity_public_id>/raw/<sha256_prefix>_<filename>.

URL generation:
- Returns MEDIA_LOCAL_URL_PREFIX joined with storage_key.
- Default prefix is /api/media/files.

Permissions:
- Uses OS-level permissions on the configured base path; ensure the process user has write access.

```mermaid
flowchart TD
SaveStart(["save(file_obj, storage_key, content_type)"]) --> GetBase["Resolve base path from config"]
GetBase --> MakeDir["Ensure parent directories exist"]
MakeDir --> WriteFile["Write bytes to full_path"]
WriteFile --> BuildURL["Build URL from MEDIA_LOCAL_URL_PREFIX + storage_key"]
BuildURL --> SaveEnd(["Return URL"])
```

**Diagram sources**
- [app/media/storage/local.py:16-30](file://app/media/storage/local.py#L16-L30)

**Section sources**
- [app/media/storage/local.py:10-50](file://app/media/storage/local.py#L10-L50)
- [app/media/service.py:198-203](file://app/media/service.py#L198-L203)
- [app/config.py:501-503](file://app/config.py#L501-L503)

### OCI Storage Backend
Authentication:
- Uses boto3 with S3-compatible endpoint.
- Credentials come from OCI_REGION, OCI_ENDPOINT_URL, OCI_ACCESS_KEY, OCI_SECRET_KEY.

Bucket management:
- Bucket name from OCI_BUCKET_NAME.
- Uploads set ContentType and ACL based on module configuration.

CDN integration:
- If CDN_BASE_URL is set, returned URLs use the CDN base instead of the storage endpoint.

Signed URLs:
- For private content, get_url generates presigned URLs with an expiry.

Presigned uploads:
- Attempts presigned POST first; falls back to presigned PUT if unsupported.
- ACL determined by module configuration (public-read vs private).

Error handling:
- exists wraps head_object in try/except and returns False on failure.
- delete and other operations rely on underlying SDK exceptions; callers should handle failures gracefully.

```mermaid
sequenceDiagram
participant Service as "MediaService"
participant Backend as "OCIStorageBackend"
participant S3 as "OCI S3-Compatible API"
Service->>Backend : save(file_obj, storage_key, content_type)
Backend->>S3 : upload_fileobj(bucket, key, ExtraArgs)
S3-->>Backend : success
Backend-->>Service : URL (CDN or endpoint/bucket/key)
Service->>Backend : get_url(storage_key, expires_in)
alt expires_in provided
Backend->>S3 : generate_presigned_url('get_object')
S3-->>Backend : signed URL
else public
Backend-->>Service : CDN or endpoint URL
end
Service->>Backend : create_presigned_upload(storage_key, content_type, expires_in)
Backend->>S3 : generate_presigned_post(...)
alt POST supported
S3-->>Backend : post url + fields
else fallback
Backend->>S3 : generate_presigned_url('put_object')
S3-->>Backend : put url
end
Backend-->>Service : {url, method, fields, headers}
```

**Diagram sources**
- [app/media/storage/oci.py:15-138](file://app/media/storage/oci.py#L15-L138)

**Section sources**
- [app/media/storage/oci.py:9-138](file://app/media/storage/oci.py#L9-L138)
- [app/config.py:505-516](file://app/config.py#L505-L516)

### Configuration Options
Environment variables and defaults relevant to storage:
- STORAGE_TYPE: local | oci | s3
- MEDIA_LOCAL_PATH: filesystem root for local backend
- MEDIA_LOCAL_URL_PREFIX: URL prefix for local backend
- OCI_NAMESPACE, OCI_BUCKET_NAME, OCI_REGION, OCI_ACCESS_KEY, OCI_SECRET_KEY, OCI_ENDPOINT_URL
- CDN_BASE_URL: optional CDN base for generated URLs
- Module-specific limits and visibility via MEDIA_MODULE_CONFIG

Runtime overrides:
- MediaSettingsService merges database-backed settings over config defaults for image quality, quotas, CDN base URL, and signed URL expiry.

```mermaid
graph LR
Env["Environment Variables"] --> Config["Flask Config"]
Config --> Factory["get_storage_backend()"]
Config --> Service["MediaService"]
Settings["MediaSettingsService"] --> Service
Settings --> Config
```

**Diagram sources**
- [app/config.py:498-604](file://app/config.py#L498-L604)
- [app/media/settings_service.py:123-144](file://app/media/settings_service.py#L123-L144)

**Section sources**
- [app/config.py:498-604](file://app/config.py#L498-L604)
- [app/media/settings_service.py:123-144](file://app/media/settings_service.py#L123-L144)

### Practical Examples

- Configure backend selection:
  - Set STORAGE_TYPE=local for development or STORAGE_TYPE=oci for production.
  - Ensure OCI credentials and endpoint are set when using OCI.

- Upload flow:
  - Call MediaService.upload_photo with file, module, entity_id, uploader_user_id.
  - The service validates, enforces quotas, scans, moderates, computes hashes, deduplicates, saves raw file via backend, records Media row, and queues async processing.

- URL retrieval:
  - Use MediaService.get_original_url or MediaService.get_display_url to resolve best usable URL.
  - For private content, pass expires_in to get_url to obtain a signed URL.

- Presigned direct-to-storage upload:
  - Request create_presigned_upload from the backend; client uploads directly to storage.
  - Local backend raises NotImplementedError; callers should stream through the app.

- File operations:
  - Delete: MediaService.delete soft-deletes the record and attempts backend deletion.
  - Exists: Backend.exists checks presence before further operations.

**Section sources**
- [app/media/service.py:98-258](file://app/media/service.py#L98-L258)
- [app/media/service.py:320-343](file://app/media/service.py#L320-L343)
- [app/media/storage/local.py:22-49](file://app/media/storage/local.py#L22-L49)
- [app/media/storage/oci.py:27-138](file://app/media/storage/oci.py#L27-L138)

### Security Considerations
Access controls:
- Module configuration determines allowed roles and whether content is public or private.
- KYC module is private by default; signed URLs are used for access.

Path traversal prevention:
- storage_key is constructed internally from validated module, entity_id, and SHA-256 hash; do not accept arbitrary paths from users.
- Local backend joins storage_key with base path; ensure storage_key cannot escape the base directory.

Data encryption:
- At rest: rely on storage provider encryption (OCI Object Storage) and filesystem permissions.
- In transit: HTTPS enforced via CDN or storage endpoint.
- Secrets: store OCI credentials and other secrets in protected runtime configuration; do not commit them to code.

Auditability:
- KYC uploads trigger forensic audit logging.

**Section sources**
- [app/config.py:561-604](file://app/config.py#L561-L604)
- [app/media/service.py:232-246](file://app/media/service.py#L232-L246)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md:1-16](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md#L1-L16)

### Storage Backend Selection Logic and Fallback Mechanisms
- Selection:
  - STORAGE_TYPE determines which backend is instantiated.
- Fallbacks:
  - Local backend does not implement presigned uploads; callers must stream uploads through the application.
  - OCI backend prefers presigned POST and falls back to presigned PUT if POST is unsupported.
  - get_url returns CDN URL when configured; otherwise it returns endpoint-based URL.

**Section sources**
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/media/storage/oci.py:89-138](file://app/media/storage/oci.py#L89-L138)

## Dependency Analysis
High-level dependencies:
- MediaService depends on validators, scanners, moderators, quota manager, settings service, and storage backend factory.
- Storage backends depend on Flask current_app config and external libraries (boto3 for OCI).
- Models define schema for Media and MediaProcessingJob.

```mermaid
graph TB
MS["MediaService"] --> UF["UploadValidator"]
MS --> QS["QuotaManager"]
MS --> VS["VirusScanner"]
MS --> CM["ContentModerator"]
MS --> HF["ImageProcessor"]
MS --> SS["MediaSettingsService"]
MS --> SB["StorageBackend Factory"]
SB --> LB["LocalStorageBackend"]
SB --> OB["OCIStorageBackend"]
MS --> MM["Media Model"]
```

**Diagram sources**
- [app/media/service.py:1-343](file://app/media/service.py#L1-L343)
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/media/models.py:237-348](file://app/media/models.py#L237-L348)

**Section sources**
- [app/media/service.py:1-343](file://app/media/service.py#L1-L343)
- [app/media/storage/__init__.py:49-66](file://app/media/storage/__init__.py#L49-L66)
- [app/media/models.py:237-348](file://app/media/models.py#L237-L348)

## Performance Considerations
- Content-addressable storage: SHA-256 deduplication avoids redundant storage and processing.
- Perceptual hashing detects near-duplicates without rejecting similar images.
- Async processing: Celery tasks optimize images and thumbnails off the critical path.
- CDN reduces origin load and improves latency for public assets.
- Presigned uploads bypass the application server for large files, reducing memory and CPU usage.

[No sources needed since this section provides general guidance]

## Troubleshooting Guide
Common issues and resolutions:
- Missing OCI credentials:
  - Ensure OCI_ACCESS_KEY, OCI_SECRET_KEY, OCI_REGION, OCI_ENDPOINT_URL, and OCI_BUCKET_NAME are set.
- Incorrect STORAGE_TYPE:
  - Verify STORAGE_TYPE matches intended backend; default is local.
- Local path permissions:
  - Confirm the process user can write to MEDIA_LOCAL_PATH.
- CDN URL not applied:
  - Set CDN_BASE_URL; otherwise URLs point to storage endpoint.
- Signed URL expiry:
  - Adjust signed_url_expiry_seconds in MediaSettingsService effective config.
- Backup off-site verification:
  - Off-site backup verifies object size and checksum; failures retain local artifacts for investigation.

**Section sources**
- [app/config.py:498-516](file://app/config.py#L498-L516)
- [app/media/settings_service.py:123-144](file://app/media/settings_service.py#L123-L144)
- [docs/operations/OCI_OFFSITE_BACKUP_SETUP.md:1-16](file://docs/operations/OCI_OFFSITE_BACKUP_SETUP.md#L1-L16)

## Conclusion
The storage abstraction cleanly separates concerns between local development and production-grade OCI storage. The factory pattern enables runtime selection, while module configuration governs access control and visibility. By combining validation, scanning, moderation, hashing, and async processing, the system ensures secure, efficient, and scalable media handling. Proper configuration of environment variables and runtime settings ensures correct behavior across environments, and presigned uploads plus CDN integration improve performance and reduce server load.

[No sources needed since this section summarizes without analyzing specific files]