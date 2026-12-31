# app/media/storage/oci.py

import boto3
from botocore.client import Config as BotoConfig
from urllib.parse import quote

from app.media.storage import StorageBackend


class OCIStorageBackend(StorageBackend):
    """
    Oracle Cloud Object Storage via S3-compatible API.

    Bucket, endpoint and region come from an immutable location snapshot.
    Credentials remain runtime secrets and are never stored in the registry.
    """

    def __init__(self, storage_location=None):
        self.storage_location = storage_location

    def _location_value(self, attribute: str, config_key: str):
        from flask import current_app

        if self.storage_location is not None:
            # Persisted None (for example, no CDN) is part of the immutable
            # snapshot; do not inherit a later deployment setting.
            return getattr(self.storage_location, attribute, None)
        return current_app.config.get(config_key)

    def _get_client(self):
        from flask import current_app

        cfg = current_app.config
        profile_name = self._location_value(
            "credentials_profile", "MEDIA_STORAGE_CREDENTIAL_PROFILE"
        ) or "default"
        profiles = cfg.get("OCI_CREDENTIAL_PROFILES", {}) or {}
        profile = (profiles.get(profile_name, {}) or {}) if isinstance(profiles, dict) else {}
        if profile_name == "default":
            # Backwards-compatible top-level secrets are the default profile only.
            access_key = profile.get("access_key") or cfg.get("OCI_ACCESS_KEY")
            secret_key = profile.get("secret_key") or cfg.get("OCI_SECRET_KEY")
        else:
            # Historical locations must use their named profile exactly. Never
            # silently sign requests with credentials for the active destination.
            access_key = profile.get("access_key")
            secret_key = profile.get("secret_key")
        if not access_key or not secret_key:
            raise RuntimeError(
                f"OCI credentials are not configured for media profile {profile_name!r}."
            )
        return boto3.client(
            "s3",
            region_name=self._location_value("oci_region", "OCI_REGION"),
            endpoint_url=self._location_value("oci_endpoint", "OCI_ENDPOINT_URL"),
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=BotoConfig(signature_version="s3v4"),
        )

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        from flask import current_app
        client = self._get_client()
        bucket = self._location_value("oci_bucket", "OCI_BUCKET_NAME")
        client.upload_fileobj(
            file_obj,
            bucket,
            storage_key,
            ExtraArgs={"ContentType": content_type}
        )
        # The Media row and application-owned media-ID route are created by
        # MediaService after upload. Do not return a provider or CDN URL.
        return storage_key

    def promote_upload(
        self,
        staging_key: str,
        final_key: str,
        content_type: str,
        source_version_id: str | None = None,
    ):
        """Server-side copy the exact privately staged object version after scanning."""
        client = self._get_client()
        bucket = self._location_value("oci_bucket", "OCI_BUCKET_NAME")
        copy_source = {"Bucket": bucket, "Key": staging_key}
        if source_version_id:
            copy_source["VersionId"] = source_version_id
        client.copy_object(
            Bucket=bucket,
            CopySource=copy_source,
            Key=final_key,
            ContentType=content_type,
            MetadataDirective='REPLACE',
        )
        # The caller finalizes the Media row and obtains the application-owned
        # media-ID route after the copy and integrity checks complete.
        return final_key

    def delete(self, storage_key: str, version_id: str | None = None) -> bool:
        from flask import current_app
        client = self._get_client()
        params = {
            "Bucket": self._location_value("oci_bucket", "OCI_BUCKET_NAME"),
            "Key": storage_key,
        }
        if version_id:
            params["VersionId"] = version_id
        client.delete_object(**params)
        return True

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
        a bearer URL. Each read is authorized against the current Media row and
        its owning entity by the application route.
        """
        from app.media.service import MediaService

        if MediaService.is_system_internal_storage_key(storage_key):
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
        from flask import current_app
        try:
            client = self._get_client()
            params = {
                "Bucket": self._location_value("oci_bucket", "OCI_BUCKET_NAME"),
                "Key": storage_key,
            }
            if version_id:
                params["VersionId"] = version_id
            client.head_object(**params)
            return True
        except Exception:
            return False

    def get_raw(self, storage_key: str, version_id: str | None = None):
        from flask import current_app
        client = self._get_client()
        bucket = self._location_value("oci_bucket", "OCI_BUCKET_NAME")
        params = {"Bucket": bucket, "Key": storage_key}
        if version_id:
            params["VersionId"] = version_id
        obj = client.get_object(**params)
        return obj["Body"]

    def get_metadata(
        self, storage_key: str, version_id: str | None = None
    ) -> dict:
        """Read size, MIME type and version metadata for an exact object version."""
        params = {
            "Bucket": self._location_value("oci_bucket", "OCI_BUCKET_NAME"),
            "Key": storage_key,
        }
        if version_id:
            params["VersionId"] = version_id
        response = self._get_client().head_object(**params)
        return {
            "ContentLength": response.get("ContentLength"),
            "ContentType": response.get("ContentType"),
            "VersionId": response.get("VersionId"),
            "ETag": response.get("ETag"),
            "ChecksumSHA256": response.get("ChecksumSHA256"),
        }

    def create_presigned_upload(
        self,
        storage_key: str,
        content_type: str,
        expires_in: int = 900,
        expected_size: int | None = None,
        max_size: int | None = None,
    ):
        from flask import current_app
        client = self._get_client()
        bucket = self._location_value("oci_bucket", "OCI_BUCKET_NAME")

        # Every direct upload begins private, including public modules.
        # The signed POST policy binds the exact declared byte length. We do
        # not fall back to PUT because that flow cannot enforce a maximum body
        # size at the object store before confirmation.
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

        try:
            post = client.generate_presigned_post(
                Bucket=bucket,
                Key=storage_key,
                Fields={"Content-Type": content_type},
                Conditions=[
                    {"Content-Type": content_type},
                    ["content-length-range", expected_size, expected_size],
                ],
                ExpiresIn=expires_in,
            )
        except Exception as exc:
            raise NotImplementedError(
                "Secure size-bound presigned POST is unavailable for this bucket."
            ) from exc

        return {
            "url": post["url"],
            "method": "POST",
            "fields": post["fields"],
            "headers": {},
        }
