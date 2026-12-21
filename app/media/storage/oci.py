# app/media/storage/oci.py

import boto3
from botocore.client import Config as BotoConfig

from app.media.storage import StorageBackend


class OCIStorageBackend(StorageBackend):
    """
    Oracle Cloud Object Storage via S3-compatible API.
    Uses boto3 with OCI endpoint.
    """

    def _get_client(self):
        from flask import current_app
        cfg = current_app.config
        return boto3.client(
            's3',
            region_name=cfg['OCI_REGION'],
            endpoint_url=cfg['OCI_ENDPOINT_URL'],
            aws_access_key_id=cfg['OCI_ACCESS_KEY'],
            aws_secret_access_key=cfg['OCI_SECRET_KEY'],
            config=BotoConfig(signature_version='s3')
        )

    @staticmethod
    def _visibility_acl(storage_key: str) -> str:
        """Resolve object ACL from the first namespace component, failing closed."""
        from flask import current_app

        parts = storage_key.split("/")
        module = parts[0]
        if module == "chunks" or "staging" in parts or "private" in parts:
            return "private"
        module_config = current_app.config.get('MEDIA_MODULE_CONFIG', {}).get(module)
        if not module_config:
            raise ValueError("Unknown media module for object-storage key.")
        return "public-read" if module_config.get('is_public', False) else "private"

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        from flask import current_app
        client = self._get_client()
        bucket = current_app.config['OCI_BUCKET_NAME']
        acl = self._visibility_acl(storage_key)
        client.upload_fileobj(
            file_obj,
            bucket,
            storage_key,
            ExtraArgs={
                'ContentType': content_type,
                'ACL': acl,
            }
        )
        cdn_base = current_app.config.get('CDN_BASE_URL', '')
        if cdn_base:
            return f"{cdn_base}/{storage_key}"
        return f"{current_app.config['OCI_ENDPOINT_URL']}/{bucket}/{storage_key}"

    def promote_upload(self, staging_key: str, final_key: str, content_type: str):
        """Server-side copy a privately staged object after a clean virus scan."""
        from flask import current_app

        client = self._get_client()
        bucket = current_app.config['OCI_BUCKET_NAME']
        acl = self._visibility_acl(final_key)
        client.copy_object(
            Bucket=bucket,
            CopySource={'Bucket': bucket, 'Key': staging_key},
            Key=final_key,
            ContentType=content_type,
            MetadataDirective='REPLACE',
            ACL=acl,
        )
        cdn_base = current_app.config.get('CDN_BASE_URL', '')
        if cdn_base:
            return f"{cdn_base}/{final_key}"
        return f"{current_app.config['OCI_ENDPOINT_URL']}/{bucket}/{final_key}"

    def delete(self, storage_key: str) -> bool:
        from flask import current_app
        client = self._get_client()
        client.delete_object(
            Bucket=current_app.config['OCI_BUCKET_NAME'],
            Key=storage_key
        )
        return True

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        from flask import current_app
        if expires_in:
            # Signed URL for private content (KYC docs)
            client = self._get_client()
            return client.generate_presigned_url(
                'get_object',
                Params={'Bucket': current_app.config['OCI_BUCKET_NAME'], 'Key': storage_key},
                ExpiresIn=expires_in
            )
        cdn_base = current_app.config.get('CDN_BASE_URL', '')
        bucket = current_app.config['OCI_BUCKET_NAME']
        endpoint = current_app.config['OCI_ENDPOINT_URL']
        base = cdn_base if cdn_base else f"{endpoint}/{bucket}"
        return f"{base}/{storage_key}"

    def exists(self, storage_key: str) -> bool:
        from flask import current_app
        try:
            client = self._get_client()
            client.head_object(
                Bucket=current_app.config['OCI_BUCKET_NAME'],
                Key=storage_key
            )
            return True
        except Exception:
            return False

    def get_raw(self, storage_key: str):
        from flask import current_app
        client = self._get_client()
        bucket = current_app.config['OCI_BUCKET_NAME']
        obj = client.get_object(Bucket=bucket, Key=storage_key)
        return obj['Body']

    def get_metadata(self, storage_key: str) -> dict:
        """Read provider-reported object size and MIME type without downloading bytes."""
        from flask import current_app

        response = self._get_client().head_object(
            Bucket=current_app.config["OCI_BUCKET_NAME"],
            Key=storage_key,
        )
        return {
            "ContentLength": response.get("ContentLength"),
            "ContentType": response.get("ContentType"),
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
        bucket = current_app.config['OCI_BUCKET_NAME']

        # Every direct upload begins private, including public modules.
        # The signed POST policy binds the exact declared byte length. We do
        # not fall back to PUT because that flow cannot enforce a maximum body
        # size at the object store before confirmation.
        self._visibility_acl(storage_key)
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

        acl = "private"
        try:
            post = client.generate_presigned_post(
                Bucket=bucket,
                Key=storage_key,
                Fields={"Content-Type": content_type, "acl": acl},
                Conditions=[
                    {"Content-Type": content_type},
                    {"acl": acl},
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
