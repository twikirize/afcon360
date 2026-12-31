# MEDIA-STORAGE-NATIVE-01 — Contract

## 1. Guarantee

Add a native OCI Object Storage backend using the OCI Python SDK with Instance Principal authentication. The bucket remains private (NoPublicAccess). Every object access is authorized at the application layer through a four-tier media visibility model: PUBLIC, OWNER_PRIVATE, RESTRICTED, SYSTEM_INTERNAL.

## 2. Current Behavior

- PR 331 (`work/media-storage-portability-20261230`) provides the registry architecture (`registry.py`, location snapshots, `chunks.py`) with a boto3 S3-compatible OCI backend (`oci.py`).
- `StorageBackend` interface: `save`, `delete`, `get_url`, `exists`, `get_raw`, `get_metadata`, `promote_upload`, `create_presigned_upload`.
- `get_url` signature: `(storage_key, expires_in: int = None, version_id: str | None = None)` — no `media_record` parameter.
- `promote_upload` copies the staged object; the route deletes staging afterward.
- `MEDIA_MODULE_CONFIG` defines public modules (`accommodation`, `user`, `transport`, `events`) and private modules (`accommodation_documents`, `kyc`, `transport_documents`, `transport_vehicle_documents`, `tourism`).
- Existing `oci.py` uses S3-compatible credentials profiles; Instance Principal is not supported.

## 3. Scope-In

- **New file**: `app/media/storage/oci_native.py` — `OCIInstancePrincipalBackend` implementing the full `StorageBackend` interface using `InstancePrincipalsSecurityTokenSigner`.
- **Registry selection** in `app/media/storage/registry.py`:
  - Explicit `credentials_profile="instance-principal"` → native backend.
  - Default profile with **no static S3 keys** → native backend (fail-closed for the S3 backend).
  - Named historical profiles → strict S3 backend (never silently inherit instance identity).
- **Visibility classification** (`resolve_visibility`):
  - `chunks` module or `staging` segment → `system_internal`.
  - Private module (`is_public=False`) → `restricted`.
  - `/private/` segment in public module → `owner_private`.
  - Otherwise → `public`.
  - Unknown module → `ValueError` (fail closed).
- **Public URL priority** in `get_url`:
  1. `MEDIA_PUBLIC_ENDPOINT` config
  2. Location `cdn_base_url` / `CDN_BASE_URL`
  3. `endpoint/bucket/key`
- **Non-public `get_url`**: requires positive non-bool `expires_in`; creates OCI Pre-Authenticated Request (PAR) with `ObjectRead` access. `version_id` raises `NotImplementedError` (PAR cannot pin version).
- **`promote_upload`**: server-side copy via `CopyObjectDetails`; preserves staged `Content-Type`; does **not** delete staging (caller responsibility).
- **`create_presigned_upload`**: validates size bounds, then raises `NotImplementedError` (PAR PUT cannot enforce byte length; callers fall back to streamed upload).
- **Module-level signer/client cache** with `_reset_instance_principal_cache()` for tests.
- **Config additions** in `app/config.py`:
  - `MEDIA_PUBLIC_ENDPOINT` env var.
  - Comment documenting `MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal`.
- **Contract tests**: `tests/test_oci_native_media_storage.py` (DB-free, 8 tests covering registry selection, signer usage, request shapes, visibility/URLs, PAR failure mapping, presigned fail-closed).
- **CI preflight** update in `.github/workflows/transport-request-first-tests.yml` to include the new test file.

## 4. Scope-Out

- No IAM policy changes (PAR_MANAGE, object-copy permissions remain pending owner approval).
- No production bucket cleanup of leftover test objects (`user/raw/test-*.txt`, `user/raw/test-multipart-*.bin`).
- No `STORAGE_TYPE` or `.env.runtime` changes in production.
- No database migrations.
- No changes to `oci.py` (S3-compatible backend) behavior.
- No changes to PR 331 registry architecture or location snapshot logic.

## 5. Interface Contract

- **New class**: `app.media.storage.oci_native.OCIInstancePrincipalBackend`
- **Registry hooks**: `_use_instance_principal_location`, `_default_profile_has_static_credentials`
- **Config keys**: `MEDIA_PUBLIC_ENDPOINT`, `MEDIA_STORAGE_CREDENTIAL_PROFILE`
- **Visibility type**: `MediaVisibility = Literal["public", "owner_private", "restricted", "system_internal"]` (in `app/media/storage/__init__.py`)

## 6. Proof of Done

- `OCIInstancePrincipalBackend` passes all 8 contract tests via `pytest -q --noconftest tests/test_oci_native_media_storage.py`.
- `python -m compileall` passes on all changed files.
- Registry correctly selects native backend for `instance-principal` profile and keyless default; selects S3 backend for default-with-keys and historical profiles.
- Visibility classification matches structural key rules (module, segment position).
- `get_url` public priority chain works; non-public requires `expires_in` and produces PAR.
- `promote_upload` uses `CopyObjectDetails` with `source_version_id`; returns public delivery URL.
- `get_metadata` returns `VersionId` from `version-id` header (not `opc-object-version-id`).
- PAR failure (401/403/404/BucketNotFound/NotAuthorized/NotAuthenticated) → `NotImplementedError` mentioning `PAR_MANAGE`.
- `create_presigned_upload` fails closed after size validation.

## 7. Rollback

Revert the feature branch commit (`b10f1c13`). No data rollback required — the backend is additive and not activated in production until `MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal` is set and IAM grants are approved.

## 8. Constraints

- Server/backend changes on `feat/oci-instance-principal-backend`; PR targets `work/media-storage-portability-20261230`.
- Do not include `mobile/**` or native build paths.
- Do not modify wallet, KYC, or identity code.
- Do not run migrations or alter production data.
- Do not broaden IAM without documented owner approval in private operations record.

## 9. Acceptance Criteria

- All 8 contract tests pass locally.
- CI preflight includes the new test file.
- Registry selection logic matches the documented truth table.
- `get_url` public/non-public behavior matches spec.
- `promote_upload` copies exact version, preserves content type, does not delete staging.
- PAR failure maps to `NotImplementedError` with actionable message.
- No LSP/compile errors on changed files.

## 10. Known Blockers (Post-Merge)

- PAR_MANAGE IAM permission required for signed URLs (currently excluded).
- Object-copy service-principal permission required for `promote_upload`.
- Production test artifacts in bucket pending cleanup approval.
- Local test DB at revision `20261214010000` vs head `20261231103000` blocks full pytest suite.

## 11. Post-Merge Implementation Clarification — 2026-12-31

This addendum supersedes the earlier PAR/public-endpoint wording in this contract where it differs from the merged implementation:

- Native `get_url()` resolves the active Media row in its recorded location and returns only `/api/media/<public_id>/original`. It does not return a public OCI object URL, CDN URL, or PAR URL.
- Current ownership/publication authorization is enforced by the application media route. Restricted KYC/KYB evidence continues to use its dedicated scoped routes.
- Native `create_presigned_upload()` validates the requested size and then returns the documented 501/NotImplemented fallback. Clients upload through the server-streamed media endpoint.
- The native upload/read path does not require `PAR_MANAGE`. The Frankfurt Object Storage service-principal copy grant remains a separate requirement for server-side promotion.
- Follow-up hardening must preserve the raw OCI response stream and only translate an explicit `ObjectNotFound` 404 to object absence. Missing bucket/namespace and ambiguous errors must propagate.

The post-merge hardening PR covers those source and regression-test corrections. Live acceptance on a dedicated non-production bucket remains outstanding.
