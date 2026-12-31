"""Optional real-OCI acceptance test.

Run only against a separately provisioned, versioned non-production test bucket.
This file skips unless every OCI_MEDIA_TEST_* setting and the explicit
OCI_MEDIA_TEST_CONFIRM_NON_PRODUCTION=YES acknowledgement are present.
"""

from __future__ import annotations

import hashlib
import os
import urllib.parse
import urllib.request
import uuid
from types import SimpleNamespace

import pytest


_REQUIRED_ENV = (
    "OCI_MEDIA_TEST_NAMESPACE",
    "OCI_MEDIA_TEST_BUCKET",
    "OCI_MEDIA_TEST_ENDPOINT",
    "OCI_MEDIA_TEST_REGION",
    "OCI_MEDIA_TEST_ACCESS_KEY",
    "OCI_MEDIA_TEST_SECRET_KEY",
)


def _multipart_body(fields: dict, filename: str, content_type: str, payload: bytes):
    boundary = f"----PamojaMediaTest{uuid.uuid4().hex}"
    chunks = []
    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode(),
            b"\r\n",
        ])
    chunks.extend([
        f"--{boundary}\r\n".encode(),
        (
            f'Content-Disposition: form-data; name="file"; '
            f'filename="{filename}"\r\n'
        ).encode(),
        f"Content-Type: {content_type}\r\n\r\n".encode(),
        payload,
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])
    return boundary, b"".join(chunks)


def test_live_oci_sigv4_post_promote_versioned_read_and_delete(app):
    missing = [key for key in _REQUIRED_ENV if not os.getenv(key)]
    if missing or os.getenv("OCI_MEDIA_TEST_CONFIRM_NON_PRODUCTION") != "YES":
        pytest.skip(
            "Set all OCI_MEDIA_TEST_* values and explicitly confirm a non-production test bucket."
        )

    bucket = os.environ["OCI_MEDIA_TEST_BUCKET"]
    if "test" not in bucket.lower():
        pytest.fail(
            "Refusing live OCI test: OCI_MEDIA_TEST_BUCKET must contain 'test' "
            "so production buckets cannot be targeted accidentally."
        )

    from app.media.storage.oci import OCIStorageBackend

    namespace = os.environ["OCI_MEDIA_TEST_NAMESPACE"]
    endpoint = os.environ["OCI_MEDIA_TEST_ENDPOINT"]
    region = os.environ["OCI_MEDIA_TEST_REGION"]
    profile_name = "oci-media-portability-test"
    storage_location = SimpleNamespace(
        backend="oci",
        oci_namespace=namespace,
        oci_bucket=bucket,
        oci_endpoint=endpoint,
        oci_region=region,
        cdn_base_url=None,
        credentials_profile=profile_name,
    )

    with app.app_context():
        app.config["OCI_CREDENTIAL_PROFILES"] = {
            **(app.config.get("OCI_CREDENTIAL_PROFILES") or {}),
            profile_name: {
                "access_key": os.environ["OCI_MEDIA_TEST_ACCESS_KEY"],
                "secret_key": os.environ["OCI_MEDIA_TEST_SECRET_KEY"],
            },
        }
        backend = OCIStorageBackend(storage_location=storage_location)

        key_prefix = f"media-storage-portability-test/{uuid.uuid4().hex}"
        staging_key = f"{key_prefix}/staging/original.bin"
        final_key = f"{key_prefix}/raw/original.bin"
        payload = b"Pamoja OCI media portability acceptance payload\n"
        content_type = "application/octet-stream"
        staging_version = None
        final_version = None

        try:
            presigned = backend.create_presigned_upload(
                staging_key,
                content_type,
                expected_size=len(payload),
                max_size=len(payload),
            )
            assert presigned["method"] == "POST"
            assert "acl" not in {key.lower() for key in presigned["fields"]}

            boundary, body = _multipart_body(
                presigned["fields"], "original.bin", content_type, payload
            )
            request = urllib.request.Request(
                presigned["url"],
                data=body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                assert 200 <= response.status < 300

            staging_metadata = backend.get_metadata(staging_key)
            staging_version = staging_metadata.get("VersionId")
            assert staging_version, "The OCI test bucket must have object versioning enabled."
            assert staging_metadata["ContentLength"] == len(payload)
            assert backend.get_raw(
                staging_key, version_id=staging_version
            ).read() == payload

            signed_url = backend.get_url(
                staging_key,
                expires_in=120,
                version_id=staging_version,
            )
            algorithm = urllib.parse.parse_qs(
                urllib.parse.urlparse(signed_url).query
            ).get("X-Amz-Algorithm", [])
            assert algorithm == ["AWS4-HMAC-SHA256"]
            with urllib.request.urlopen(signed_url, timeout=60) as response:
                signed_bytes = response.read()
            assert signed_bytes == payload

            backend.promote_upload(staging_key, final_key, content_type)
            final_metadata = backend.get_metadata(final_key)
            final_version = final_metadata.get("VersionId")
            assert final_version, "Promoted object must retain version identity."
            assert final_metadata["ContentLength"] == len(payload)
            assert final_metadata["ContentType"] == content_type

            original = backend.get_raw(final_key, version_id=final_version).read()
            assert hashlib.sha256(original).hexdigest() == hashlib.sha256(payload).hexdigest()

            backend.delete(staging_key, version_id=staging_version)
            backend.delete(final_key, version_id=final_version)
            staging_version = None
            final_version = None
            assert not backend.exists(staging_key)
            assert not backend.exists(final_key)
        finally:
            # Only touch these unique test keys. Exact VersionId deletes avoid
            # leaving prior versions behind in the isolated test bucket.
            if staging_version:
                backend.delete(staging_key, version_id=staging_version)
            if final_version:
                backend.delete(final_key, version_id=final_version)
