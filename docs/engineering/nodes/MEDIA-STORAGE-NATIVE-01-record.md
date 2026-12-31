# MEDIA-STORAGE-NATIVE-01 — Record

## Status: PASS

**Node ID**: MEDIA-STORAGE-NATIVE-01
**Contract**: `docs/engineering/nodes/MEDIA-STORAGE-NATIVE-01-contract.md`
**Evidence**: `docs/engineering/nodes/MEDIA-STORAGE-NATIVE-01-evidence.md`
**Commit**: `b10f1c13`
**Branch**: `feat/oci-instance-principal-backend`
**PR**: #334 (targeting `work/media-storage-portability-20261230`)

## Scope Delivered

All Scope-In items implemented and verified:

- ✅ `OCIInstancePrincipalBackend` in `app/media/storage/oci_native.py` (398 lines)
- ✅ Registry selection logic in `app/media/storage/registry.py` (truth table verified)
- ✅ `MediaVisibility` type alias in `app/media/storage/__init__.py`
- ✅ `MEDIA_PUBLIC_ENDPOINT` config and Instance Principal profile comment in `app/config.py`
- ✅ 8 DB-free contract tests in `tests/test_oci_native_media_storage.py` (all pass with `--noconftest`)
- ✅ CI preflight workflow updated to include new test file

## Acceptance Criteria Met

| Criterion | Verified |
|-----------|----------|
| All 8 contract tests pass locally | ✅ `pytest -q --noconftest` → 8 passed |
| Registry selection matches truth table | ✅ Test covers 5 profile/key combinations |
| Visibility classification matches spec | ✅ 6 assertions including edge cases |
| Public URL priority chain works | ✅ 3-level fallback tested |
| Non-public `get_url` requires `expires_in` | ✅ ValueError on None/0/bool; PAR created on valid int |
| `promote_upload` uses `CopyObjectDetails` with `source_version_id` | ✅ Request shape verified |
| `get_metadata` extracts `VersionId` from `version-id` header | ✅ Header parsing tested |
| PAR failure → `NotImplementedError` mentioning `PAR_MANAGE` | ✅ 401/403/404/BucketNotFound/NotAuthorized/NotAuthenticated |
| `create_presigned_upload` fails closed after size validation | ✅ ValueError → NotImplementedError |
| No LSP/compile errors on changed files | ✅ `python -m compileall` ok |

## Post-Merge Blockers (Not in Scope)

| Blocker | Owner Action Required |
|---------|----------------------|
| PAR_MANAGE IAM permission | Add policy statement; verify PAR works in container |
| Object-copy permission for `promote_upload` | Grant service-principal object-copy; verify copy works |
| Cleanup production test artifacts | Run cleanup script after approval |
| Local test DB migration | Upgrade test PostgreSQL to head `20261231103000` (requires approval) |

## Rollback Plan

Revert `b10f1c13`. No database changes, no production activation. The feature branch is additive only.

## Follow-Ups

1. Merge PR #334 into `work/media-storage-portability-20261230` after CI passes.
2. Obtain IAM grants (PAR_MANAGE, object-copy) using private operations runbook.
3. Execute bucket cleanup of `user/raw/test-*.txt` and `user/raw/test-multipart-*.bin` after approval.
4. Upgrade local test database to migration head for full pytest suite.
5. Production rollout: set `MEDIA_STORAGE_CREDENTIAL_PROFILE=instance-principal` only after IAM verified.

## Sign-Off

**Human (Contract Author)**: ✅ Approved contract
**Agent (Implementation)**: ✅ Delivered per contract, evidence recorded
**Gate**: PASS

## Post-Merge Status Clarification — 2026-12-31

The original PASS records the source implementation and its initial DB-free contract tests only. It is not a production deployment or live OCI acceptance sign-off.

PR #331 and PR #334 are now merged into `main`. The running application host remains on its previously reported deployed commit until a separately approved deployment is performed.

The native OCI implementation has two post-merge hardening corrections under review: preserve streaming on object reads and classify 404s by the exact OCI error code. The current test suite adds regression coverage for those behaviours.

Remaining activation gates are live native OCI acceptance against a dedicated non-production bucket, the scoped Frankfurt copy-service authorization, historical media-location mapping, and file-preserving local-volume planning. No PAR_MANAGE grant is required by the merged native upload/read path. Do not use the production media bucket or production database for acceptance tests.
