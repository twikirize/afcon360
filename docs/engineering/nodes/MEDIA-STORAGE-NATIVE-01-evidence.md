# MEDIA-STORAGE-NATIVE-01 — Evidence

## Implementation Summary

Commit: `b10f1c13` (branch `feat/oci-instance-principal-backend`, PR #334 targeting `work/media-storage-portability-20261230`)

## Files Changed

| File | Lines | Purpose |
|------|-------|---------|
| `app/media/storage/oci_native.py` | +398 | New `OCIInstancePrincipalBackend` using OCI SDK with Instance Principal auth |
| `app/media/storage/registry.py` | +39 | Selection logic: `_use_instance_principal_location`, `_default_profile_has_static_credentials` |
| `app/media/storage/__init__.py` | +13 | `MediaVisibility` type alias added to base interface |
| `app/config.py` | +4 | `MEDIA_PUBLIC_ENDPOINT` config; comment for `MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal` |
| `tests/test_oci_native_media_storage.py` | +352 | 8 DB-free contract tests |
| `.github/workflows/transport-request-first-tests.yml` | +2 | Preflight includes new test file |

## Verification Executed

### Contract Tests (DB-free, `--noconftest`)

```bash
& ".venv\Scripts\python.exe" -m pytest -q --noconftest tests/test_oci_native_media_storage.py
```

**Result**: 8 passed in ~1.8s

| Test | Verifies |
|------|----------|
| `test_registry_selects_native_backend_for_instance_principal` | Registry truth table: instance-principal profile, default w/o keys, default with keys, historical profile |
| `test_native_backend_uses_instance_principal_signer` | Signer/client cache created and reused; `_reset_instance_principal_cache()` works |
| `test_native_backend_request_shapes_and_versioned_operations` | `save` PUT with content_type; `promote_upload` CopyObjectDetails with source_version_id; `get_raw`/`get_metadata`/`exists`/`delete` with version_id |
| `test_native_backend_metadata_and_404_behaviour` | 404 → `exists=False`, `delete=True`, `FileNotFoundError` on `get_raw`/`get_metadata` |
| `test_native_backend_visibility_tiers_and_urls` | `resolve_visibility` all 4 tiers; public URL priority chain; non-public requires expires_in; version_id → NotImplementedError |
| `test_native_backend_signed_url_uses_preauthenticated_request` | PAR details: ObjectRead, tz-aware expires, name prefix; full URL uses native endpoint from client.base_client.endpoint |
| `test_native_backend_maps_missing_par_permission_to_not_implemented` | 401/403/404/BucketNotFound/NotAuthorized/NotAuthenticated → NotImplementedError mentioning PAR_MANAGE |
| `test_native_backend_refuses_unbounded_presigned_upload` | Size validation → ValueError; then NotImplementedError |

### Compile Check

```bash
& ".venv\Scripts\python.exe" -m compileall -q app/media/storage/oci_native.py app/media/storage/registry.py app/media/storage/__init__.py app/config.py tests/test_oci_native_media_storage.py
```

**Result**: ok

### Registry Selection Truth Table (from test)

| credentials_profile | OCI_ACCESS_KEY | OCI_SECRET_KEY | Selected Backend |
|---------------------|----------------|----------------|------------------|
| instance-principal | any | any | OCIInstancePrincipalBackend |
| default | unset | unset | OCIInstancePrincipalBackend |
| default | set | set | OCIStorageBackend (S3) |
| default | set | None | OCIStorageBackend (S3) |
| historical-archive | any | any | OCIStorageBackend (S3) |

### Visibility Classification (from test)

| Storage Key | Tier |
|-------------|------|
| `accommodation/entity/raw/photo.jpg` | public |
| `user/entity/private/raw/photo.jpg` | owner_private |
| `kyc/entity/raw/document.pdf` | restricted |
| `user/entity/staging/upload.jpg` | system_internal |
| `chunks/upload/0/digest` | system_internal |
| `unknown/entity/raw/file.jpg` | ValueError |
| `accommodation/entity/raw/staging` | public (filename not segment) |

### Public URL Priority Chain

1. `MEDIA_PUBLIC_ENDPOINT` → `https://media.example.test/{key}`
2. Location `cdn_base_url` → `https://cdn.example.test/{key}`
3. Endpoint URL → `https://object.example.test/bucket/{key}`

### OCI SDK Verified Behaviors (from live container inspection)

- `put_object` accepts `content_type` kwarg; no version_id
- `get_object` returns Response with `.data.content` (bytes); supports `version_id`
- `head_object`/`delete_object` support `version_id` query param
- `head_object` version header is `version-id` (NOT `opc-object-version-id`); headers mixed-case → lower-cased
- `CopyObjectDetails` model required (camelCase dict fails); fields: source_object_name, destination_*, source_version_id
- `create_preauthenticated_request` requires `PAR_MANAGE` IAM; 404/401/403 → mapped to NotImplementedError
- PAR access_uri uses native endpoint `https://objectstorage.{region}.oraclecloud.com{access_uri}`
- Multipart auto-handled by SDK (21 MiB → 3 parts verified)

## Known Gaps (Post-Merge, Require Owner Action)

1. **PAR_MANAGE permission** — IAM policy must grant `manage preauthenticated-requests` on the media bucket. Currently excluded; backend raises `NotImplementedError` with actionable message.
2. **Object-copy permission** — `promote_upload` uses `copy_object`; requires service-principal object-copy grant. Pending approval.
3. **Production test artifacts** — `user/raw/test-*.txt` (4), `user/raw/test-multipart-*.bin` observed; not deleted (requires approval).
4. **Local test DB** — PostgreSQL at revision `20261214010000` vs head `20261231103000`; full pytest suite blocked by `setup_database` fixture. DB-free tests pass with `--noconftest`.

## CI Integration

Preflight workflow updated to include `tests/test_oci_native_media_storage.py` in existence check and pytest command. Will run on PR #334.

## Rollback

Revert commit `b10f1c13`. No data changes — backend is additive, not activated until `MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal` is set in production.

## Post-Merge Verification Addendum — 2026-12-31

PR #334 was merged into `main` at `b1e801c8622aa630aedfac61baa8d8d9eaf8023a`. The original eight-test baseline is historical evidence for the initial implementation; the current native test file has been extended to cover:

- Returning the OCI raw response stream without reading the eager `.content` property, including bounded reads from a simulated 32 MiB object.
- Treating only `ObjectNotFound` as idempotent absence for delete/existence/read/metadata operations.
- Propagating `BucketNotFound`, `NamespaceNotFound`, and ambiguous 404 responses.

The repository's main PostgreSQL private-media preflight includes `tests/test_oci_native_media_storage.py`. The live application host has not been updated by the GitHub merge, and no live OCI native acceptance has yet been recorded.
