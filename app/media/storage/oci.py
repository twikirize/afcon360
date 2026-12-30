# app/media/storage/oci.py

import boto3
from botocore.client import Config as BotoConfig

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
        cdn_base = self._location_value("cdn_base_url", "CDN_BASE_URL") or ''
        if cdn_base:
            return f"{cdn_base}/{storage_key}"
        endpoint = self._location_value("oci_endpoint", "OCI_ENDPOINT_URL")
        return f"{endpoint}/{bucket}/{storage_key}"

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
        cdn_base = self._location_value("cdn_base_url", "CDN_BASE_URL") or ''
        if cdn_base:
            return f"{cdn_base}/{final_key}"
        endpoint = self._location_value("oci_endpoint", "OCI_ENDPOINT_URL")
        return f"{endpoint}/{bucket}/{final_key}"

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

    def get_url(
        self,
        storage_key: str,
        expires_in: int = None,
        version_id: str | None = None,
    ) -> str:
        from flask import current_app
        if expires_in:
            # Signed URL for private content (KYC docs)
            client = self._get_client()
            params = {
                "Bucket": self._location_value("oci_bucket", "OCI_BUCKET_NAME"),
                "Key": storage_key,
            }
            if version_id:
                params["VersionId"] = version_id
            return client.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=expires_in
            )
        cdn_base = self._location_value("cdn_base_url", "CDN_BASE_URL") or ''
        bucket = self._location_value("oci_bucket", "OCI_BUCKET_NAME")
        endpoint = self._location_value("oci_endpoint", "OCI_ENDPOINT_URL")
        base = cdn_base if cdn_base else f"{endpoint}/{bucket}"
        return f"{base}/{storage_key}"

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
