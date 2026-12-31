# app/media/storage/oci_native.py
"""Private OCI Object Storage backend using Instance Principal authentication.

Object bytes remain in a private bucket. The application-owned media-ID route
is the only delivery boundary: it re-checks ownership, permissions and current
publication state on every request. Storage-key classification is defence in
depth, not an authorization decision.
"""

from __future__ import annotations

import io
import logging
import tempfile
from importlib.metadata import PackageNotFoundError, version as package_version
from typing import Any
from urllib.parse import quote

from packaging.version import InvalidVersion, Version

from flask import current_app
from oci.auth.signers import InstancePrincipalsSecurityTokenSigner
from oci.exceptions import ServiceError
from oci.object_storage import (
    ObjectStorageClient,
    ObjectStorageClientCompositeOperations,
    UploadManager,
)
from oci.object_storage.models import CopyObjectDetails

from app.media.storage import MediaVisibility, StorageBackend

logger = logging.getLogger(__name__)

INSTANCE_PRINCIPAL_PROFILE = "instance-principal"
OCI_UPLOAD_STREAM_MIN_VERSION = Version("2.54.0")
OCI_UPLOAD_PART_SIZE = 10 * 1024 * 1024
OCI_UPLOAD_PARALLEL_PROCESSES = 3
OCI_UPLOAD_SOURCE_READ_SIZE = 1024 * 1024
OCI_UPLOAD_SPOOL_MEMORY_LIMIT = 2 * 1024 * 1024


def _is_object_not_found(exc: ServiceError) -> bool:
    """Return True only for an absent object, never for a missing bucket/namespace."""
    return (
        getattr(exc, "status", None) == 404
        and str(getattr(exc, "code", "") or "").strip().lower() == "objectnotfound"
    )

_instance_principal_signer = None
_instance_principal_clients: dict[str, ObjectStorageClient] = {}


def _reset_instance_principal_cache() -> None:
    """Clear the cached signer and clients (used by tests)."""
    global _instance_principal_signer
    _instance_principal_signer = None
    _instance_principal_clients.clear()


def _get_instance_principal_signer() -> InstancePrincipalsSecurityTokenSigner:
    global _instance_principal_signer

    if _instance_principal_signer is None:
        try:
            _instance_principal_signer = InstancePrincipalsSecurityTokenSigner()
        except Exception as exc:
            raise RuntimeError(
                "OCI Instance Principal authentication is unavailable. Verify the "
                "application runs on an OCI compute instance whose Dynamic Group "
                "and IAM policy authorize the media bucket."
            ) from exc
    return _instance_principal_signer


def _get_instance_principal_client(region: str) -> ObjectStorageClient:
    client = _instance_principal_clients.get(region)
    if client is None:
        client = ObjectStorageClient(
            {"region": region}, signer=_get_instance_principal_signer()
        )
        _instance_principal_clients[region] = client
    return client


def _installed_oci_sdk_version() -> Version:
    """Return the installed OCI SDK version or fail closed when unknown."""
    try:
        return Version(package_version("oci"))
    except (PackageNotFoundError, InvalidVersion) as exc:
        raise RuntimeError(
            "The installed OCI Python SDK version could not be verified."
        ) from exc


def _ensure_upload_stream_sdk_compatibility() -> Version:
    """Reject SDK releases affected by OCI's multipart stream corruption issue."""
    installed = _installed_oci_sdk_version()
    if installed < OCI_UPLOAD_STREAM_MIN_VERSION:
        raise RuntimeError(
            "OCI UploadManager.upload_stream requires OCI Python SDK "
            f">={OCI_UPLOAD_STREAM_MIN_VERSION}; found {installed}."
        )
    return installed


class OCIInstancePrincipalBackend(StorageBackend):
    """Oracle Cloud Object Storage via the OCI Python SDK with Instance Principal auth."""

    def __init__(self, storage_location=None):
        self.storage_location = storage_location

    def _location_value(self, attribute: str, config_key: str):
        if self.storage_location is not None:
            # The immutable location snapshot is authoritative, including None
            # values such as an unset CDN base URL.
            return getattr(self.storage_location, attribute, None)
        return current_app.config.get(config_key)

    def _namespace(self) -> str:
        value = self._location_value("oci_namespace", "OCI_NAMESPACE")
        if not value:
            raise RuntimeError("OCI namespace is required for the media location.")
        return value

    def _bucket(self) -> str:
        value = self._location_value("oci_bucket", "OCI_BUCKET_NAME")
        if not value:
            raise RuntimeError("OCI bucket is required for the media location.")
        return value

    def _region(self) -> str:
        value = self._location_value("oci_region", "OCI_REGION")
        if not value:
            raise RuntimeError("OCI region is required for the media location.")
        return value

    def _get_client(self) -> ObjectStorageClient:
        return _get_instance_principal_client(self._region())

    def resolve_visibility(self, storage_key: str) -> MediaVisibility:
        """Classify a storage key into a Pamoja media visibility tier."""
        parts = [part for part in str(storage_key or "").split("/") if part]
        if not parts:
            raise ValueError("Storage key is missing its module namespace.")

        module = parts[0]
        # Mirrors the local-serving guard: chunk uploads and staged uploads are
        # never externally deliverable regardless of their module namespace.
        if module == "chunks" or (len(parts) >= 3 and parts[2] == "staging"):
            return "system_internal"

        module_config = current_app.config.get("MEDIA_MODULE_CONFIG", {}).get(module)
        if not module_config:
            raise ValueError(f"Unknown media module: {module}")

        # Transport keys are currently scoped to owners/drivers/organisations,
        # not to a stable public Vehicle identity. Never promote them to public
        # based only on the module's upload configuration.
        if module == "transport":
            return "restricted"

        if not bool(module_config.get("is_public", True)):
            return "restricted"

        if len(parts) >= 3 and parts[2] == "private":
            return "owner_private"

        # "public" is only a storage-key classification. The application media
        # route must still check Media.is_public and the current entity state.
        return "public"

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        """Stream an object into the private bucket using OCI UploadManager."""
        self.resolve_visibility(storage_key)

        # Spool the input incrementally before creating the OCI multipart
        # session. This keeps memory bounded and ensures request-stream/disk
        # read failures happen before any multipart upload exists to clean up.
        _ensure_upload_stream_sdk_compatibility()

        if hasattr(file_obj, "read"):
            stream = file_obj
        elif isinstance(file_obj, (bytes, bytearray, memoryview)):
            stream = io.BytesIO(bytes(file_obj))
        else:
            raise TypeError("Media uploads require a readable stream or bytes.")

        original_position = None
        seek = getattr(stream, "seek", None)
        tell = getattr(stream, "tell", None)
        if callable(seek):
            try:
                if callable(tell):
                    original_position = tell()
                seek(0)
            except (OSError, ValueError, io.UnsupportedOperation):
                original_position = None

        try:
            with tempfile.SpooledTemporaryFile(
                max_size=OCI_UPLOAD_SPOOL_MEMORY_LIMIT,
                mode="w+b",
            ) as upload_spool:
                total_size = 0
                while True:
                    chunk = stream.read(OCI_UPLOAD_SOURCE_READ_SIZE)
                    if not chunk:
                        break
                    if not isinstance(chunk, (bytes, bytearray, memoryview)):
                        raise TypeError("Media upload streams must return binary data.")
                    block = bytes(chunk)
                    upload_spool.write(block)
                    total_size += len(block)

                if total_size <= 0:
                    raise ValueError("Empty media files are not accepted by OCI storage.")

                upload_spool.seek(0)
                try:
                    upload_manager = UploadManager(
                        self._get_client(),
                        allow_multipart_uploads=True,
                        allow_parallel_uploads=True,
                        parallel_process_count=OCI_UPLOAD_PARALLEL_PROCESSES,
                    )
                    upload_manager.upload_stream(
                        self._namespace(),
                        self._bucket(),
                        storage_key,
                        upload_spool,
                        part_size=OCI_UPLOAD_PART_SIZE,
                        content_type=content_type,
                    )
                except Exception:
                    # UploadManager aborts a failed multipart session when OCI
                    # IAM permits AbortMultipartUpload. Never create a Media
                    # record or report success after an upload failure.
                    logger.exception(
                        "OCI streaming media upload failed for %s", storage_key
                    )
                    raise
        finally:
            if original_position is not None and callable(seek):
                try:
                    seek(original_position)
                except (OSError, ValueError, io.UnsupportedOperation):
                    logger.warning(
                        "Could not restore media stream position after OCI upload",
                        exc_info=True,
                    )

        # MediaService persists the application-owned Media-ID URL separately.
        return storage_key

    def promote_upload(
        self,
        staging_key: str,
        final_key: str,
        content_type: str,
        source_version_id: str | None = None,
    ) -> str:
        """Server-side copy a privately staged object after a clean virus scan.

        The caller remains responsible for deleting the staging version. The
        staged object was uploaded with its declared Content-Type, which the
        server-side copy preserves on the final object.
        """
        self.resolve_visibility(final_key)

        client = self._get_client()
        namespace = self._namespace()
        bucket = self._bucket()
        copy_details = CopyObjectDetails(
            source_object_name=staging_key,
            destination_region=self._region(),
            destination_namespace=namespace,
            destination_bucket=bucket,
            destination_object_name=final_key,
        )
        if source_version_id:
            copy_details.source_version_id = source_version_id

        try:
            copy_result = ObjectStorageClientCompositeOperations(
                client
            ).copy_object_and_wait_for_state(
                namespace_name=namespace,
                bucket_name=bucket,
                copy_object_details=copy_details,
                wait_for_states=["COMPLETED", "FAILED", "CANCELED"],
                waiter_kwargs={
                    "max_interval_seconds": 2,
                    "max_wait_seconds": 120,
                },
            )
        except Exception as exc:
            logger.error(
                "OCI object-copy work request failed from %s to %s: %s",
                staging_key, final_key, exc,
            )
            raise RuntimeError(
                "OCI object copy did not complete; its work request could not be verified."
            ) from exc

        copy_work_request = getattr(copy_result, "data", None)
        copy_status = str(
            getattr(copy_work_request, "status", "") or ""
        ).upper()
        if copy_status != "COMPLETED":
            logger.error(
                "OCI object-copy work request ended in status %s for %s",
                copy_status or "unknown",
                final_key,
            )
            raise RuntimeError(
                "OCI object copy did not reach COMPLETED; "
                f"work-request status was {copy_status or 'unknown'}."
            )

        # Delivery is generated later from the Media public ID and is always
        # authorized by the application route, never by a bucket/CDN URL.
        return final_key

    def delete(self, storage_key: str, version_id: str | None = None) -> bool:
        client = self._get_client()
        kwargs = {}
        if version_id:
            kwargs["version_id"] = version_id
        try:
            client.delete_object(
                self._namespace(), self._bucket(), storage_key, **kwargs
            )
            return True
        except ServiceError as exc:
            if _is_object_not_found(exc):
                # Deleting an already-absent object is idempotent. A missing
                # bucket or namespace is a configuration failure and must surface.
                return True
            logger.error("OCI delete_object failed for %s: %s", storage_key, exc)
            raise

    def _get_media_record_for_key(self, storage_key: str):
        """Resolve a key to its active Media row in this exact location."""
        from app.media.models import Media

        query = Media.query.filter_by(storage_key=storage_key, is_deleted=False)
        location_key = getattr(self.storage_location, "location_key", None)
        if location_key:
            query = query.filter_by(storage_location_key=location_key)
        media = query.first()
        if media is None:
            raise LookupError(
                "Media storage keys are not addressable without an active Media record."
            )
        return media

    def get_url(
        self,
        storage_key: str,
        expires_in: int = None,
        version_id: str | None = None,
    ) -> str:
        """Return an application-owned media-ID route, never a provider URL.

        expires_in is retained for interface compatibility; it does not mint
        a bearer URL. Each request to the route is authorized against the
        current Media row and its current owning entity. Restricted compliance
        evidence must use its separate case-scoped application route.
        """
        visibility = self.resolve_visibility(storage_key)
        if visibility == "system_internal":
            raise ValueError(
                "System-internal media objects cannot be exposed through an external URL."
            )

        media = self._get_media_record_for_key(storage_key)
        recorded_version_id = getattr(media, "storage_version_id", None)
        if version_id and str(version_id) != str(recorded_version_id or ""):
            raise ValueError(
                "The requested object version does not match the active Media record."
            )
        return f"/api/media/{quote(str(media.public_id), safe='')}/original"

    def exists(self, storage_key: str, version_id: str | None = None) -> bool:
        client = self._get_client()
        kwargs = {}
        if version_id:
            kwargs["version_id"] = version_id
        try:
            client.head_object(
                self._namespace(), self._bucket(), storage_key, **kwargs
            )
            return True
        except ServiceError as exc:
            if _is_object_not_found(exc):
                return False
            logger.error("OCI head_object failed for %s: %s", storage_key, exc)
            raise

    def get_raw(self, storage_key: str, version_id: str | None = None):
        client = self._get_client()
        kwargs = {}
        if version_id:
            kwargs["version_id"] = version_id
        try:
            response = client.get_object(
                self._namespace(), self._bucket(), storage_key, **kwargs
            )
        except ServiceError as exc:
            if _is_object_not_found(exc):
                raise FileNotFoundError(storage_key) from exc
            logger.error("OCI get_object failed for %s: %s", storage_key, exc)
            raise

        # OCI SDK GetObject returns a streaming response. Its raw body is
        # file-like and can be consumed incrementally by Flask or media workers.
        # Never access response.data.content here: that eagerly buffers the
        # complete object in process memory.
        stream = getattr(response.data, "raw", response.data)
        if not callable(getattr(stream, "read", None)):
            close = getattr(response.data, "close", None)
            if callable(close):
                close()
            raise RuntimeError("OCI GetObject did not return a readable response stream.")
        return stream

    def get_metadata(
        self, storage_key: str, version_id: str | None = None
    ) -> dict[str, Any]:
        client = self._get_client()
        kwargs = {}
        if version_id:
            kwargs["version_id"] = version_id
        try:
            response = client.head_object(
                self._namespace(), self._bucket(), storage_key, **kwargs
            )
        except ServiceError as exc:
            if _is_object_not_found(exc):
                raise FileNotFoundError(storage_key) from exc
            logger.error("OCI head_object failed for %s: %s", storage_key, exc)
            raise

        headers = {str(key).lower(): value for key, value in response.headers.items()}
        etag = headers.get("etag") or ""
        return {
            "ContentLength": int(headers.get("content-length") or 0),
            "ContentType": headers.get("content-type") or "application/octet-stream",
            "VersionId": headers.get("version-id"),
            "ETag": etag.strip('"'),
            "ChecksumSHA256": headers.get("x-content-sha256"),
        }

    def create_presigned_upload(
        self,
        storage_key: str,
        content_type: str,
        expires_in: int = 900,
        expected_size: int | None = None,
        max_size: int | None = None,
    ):
        """Fail closed: OCI PAR PUT uploads cannot enforce an exact byte length.

        The S3-compatible backend uses a signed POST policy with a
        ``content-length-range`` condition. OCI Pre-Authenticated Requests only
        support object PUT without a size condition, so direct uploads are
        refused here and callers fall back to the streamed upload endpoint.
        """
        if (
            not isinstance(expected_size, int)
            or isinstance(expected_size, bool)
            or expected_size <= 0
        ):
            raise ValueError("A positive expected upload size is required.")
        if (
            not isinstance(max_size, int)
            or isinstance(max_size, bool)
            or max_size <= 0
            or expected_size > max_size
        ):
            raise ValueError("The expected upload size exceeds the module limit.")

        raise NotImplementedError(
            "Size-bound pre-signed uploads are unavailable for the OCI native "
            "Instance Principal backend."
        )
