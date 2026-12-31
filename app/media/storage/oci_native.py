# app/media/storage/oci_native.py
"""Oracle Cloud Object Storage backend using the native OCI SDK and Instance Principals.

The bucket stays private (NoPublicAccess). Application code authorizes every
read, and this backend classifies each storage key into the Pamoja media
visibility tiers:

- PUBLIC: delivery through MEDIA_PUBLIC_ENDPOINT, CDN_BASE_URL, or direct URL
- OWNER_PRIVATE: signed URL only; owner authorization is required by the caller
- RESTRICTED: signed URL only; compliance/finance authorization is required
- SYSTEM_INTERNAL: backend-only staging/chunk objects; no external delivery
"""

from __future__ import annotations

import io
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from flask import current_app
from oci.auth.signers import InstancePrincipalsSecurityTokenSigner
from oci.exceptions import ServiceError
from oci.object_storage import (
    ObjectStorageClient,
    ObjectStorageClientCompositeOperations,
)
from oci.object_storage.models import (
    CopyObjectDetails,
    CreatePreauthenticatedRequestDetails,
)

from app.media.storage import MediaVisibility, StorageBackend

logger = logging.getLogger(__name__)

INSTANCE_PRINCIPAL_PROFILE = "instance-principal"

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

        if not bool(module_config.get("is_public", True)):
            return "restricted"

        if len(parts) >= 3 and parts[2] == "private":
            return "owner_private"

        return "public"

    def _object_url(self, storage_key: str) -> str:
        cdn_base = (
            self._location_value("cdn_base_url", "CDN_BASE_URL") or ""
        ).rstrip("/")
        if cdn_base:
            return f"{cdn_base}/{quote(storage_key)}"

        endpoint = (
            self._location_value("oci_endpoint", "OCI_ENDPOINT_URL") or ""
        ).rstrip("/")
        if not endpoint:
            raise RuntimeError("OCI endpoint is required for the media location.")
        return f"{endpoint}/{self._bucket()}/{quote(storage_key)}"

    def _public_delivery_url(self, storage_key: str) -> str:
        public_endpoint = (
            current_app.config.get("MEDIA_PUBLIC_ENDPOINT") or ""
        ).rstrip("/")
        if public_endpoint:
            return f"{public_endpoint}/{quote(storage_key)}"
        return self._object_url(storage_key)

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        """Upload an object with Instance Principal authentication."""
        # Unknown namespaces fail closed before a write reaches the bucket.
        visibility = self.resolve_visibility(storage_key)

        client = self._get_client()
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)
        data = file_obj.read() if hasattr(file_obj, "read") else file_obj
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)

        try:
            client.put_object(
                namespace_name=self._namespace(),
                bucket_name=self._bucket(),
                object_name=storage_key,
                put_object_body=data,
                content_type=content_type,
            )
        except ServiceError as exc:
            logger.error("OCI put_object failed for %s: %s", storage_key, exc)
            raise

        # Private and system-internal objects must not yield provider URLs.
        return (
            self._public_delivery_url(storage_key)
            if visibility == "public"
            else storage_key
        )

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
        final_visibility = self.resolve_visibility(final_key)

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

        return (
            self._public_delivery_url(final_key)
            if final_visibility == "public"
            else final_key
        )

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
            if exc.status == 404:
                return True
            logger.error("OCI delete_object failed for %s: %s", storage_key, exc)
            raise

    def get_url(
        self,
        storage_key: str,
        expires_in: int = None,
        version_id: str | None = None,
    ) -> str:
        """Return a public delivery URL or a signed pre-authenticated URL.

        Public visibility objects use the public delivery endpoint. Other
        tiers require ``expires_in`` and return a read-only Pre-Authenticated
        Request URL. Pre-Authenticated Requests cannot pin a historical object
        version, so a caller needing version-pinned retrieval must use
        ``get_raw(storage_key, version_id=...)``.
        """
        visibility = self.resolve_visibility(storage_key)
        if visibility == "system_internal":
            raise ValueError(
                "System-internal media objects cannot be exposed through an external URL."
            )
        if version_id:
            raise NotImplementedError(
                "OCI Pre-Authenticated Request URLs cannot be pinned to an "
                "object version; use get_raw with version_id instead."
            )

        if visibility == "public":
            return self._public_delivery_url(storage_key)

        if (
            not isinstance(expires_in, int)
            or isinstance(expires_in, bool)
            or expires_in <= 0
        ):
            raise ValueError(
                "A positive expires_in value is required for non-public media."
            )
        return self._create_preauthenticated_request(storage_key, expires_in)

    def _create_preauthenticated_request(self, storage_key: str, expires_in: int) -> str:
        client = self._get_client()
        details = CreatePreauthenticatedRequestDetails(
            name=f"pamoja-read-{storage_key.replace('/', '-')[:64]}",
            object_name=storage_key,
            access_type="ObjectRead",
            time_expires=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        )
        try:
            response = client.create_preauthenticated_request(
                namespace_name=self._namespace(),
                bucket_name=self._bucket(),
                create_preauthenticated_request_details=details,
            )
        except ServiceError as exc:
            logger.error(
                "OCI create_preauthenticated_request failed for %s: %s",
                storage_key, exc,
            )
            if exc.status in (401, 403, 404) or exc.code in {
                "BucketNotFound", "NotAuthorized", "NotAuthenticated",
            }:
                raise NotImplementedError(
                    "Pre-Authenticated Request URLs require the PAR_MANAGE "
                    "permission on the media bucket."
                ) from exc
            raise

        access_uri = response.data.access_uri
        base_client = getattr(client, "base_client", None)
        endpoint = getattr(base_client, "endpoint", None)
        if not endpoint:
            endpoint = f"https://objectstorage.{self._region()}.oraclecloud.com"
        return f"{str(endpoint).rstrip('/')}{access_uri}"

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
            if exc.status == 404:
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
            if exc.status == 404:
                raise FileNotFoundError(storage_key) from exc
            logger.error("OCI get_object failed for %s: %s", storage_key, exc)
            raise
        return io.BytesIO(response.data.content)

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
            if exc.status == 404:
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
