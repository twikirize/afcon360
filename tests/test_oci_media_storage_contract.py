"""OCI S3-compatibility request-contract tests (no live tenancy required)."""

import io


def test_oci_client_uses_signature_v4(app, monkeypatch):
    from app.media.storage import oci

    created = {}

    def fake_client(service_name, **kwargs):
        created.update(service_name=service_name, **kwargs)
        return object()

    monkeypatch.setattr(oci.boto3, "client", fake_client)
    with app.app_context():
        app.config.update(
            OCI_ACCESS_KEY="test-access",
            OCI_SECRET_KEY="test-secret",
            OCI_REGION="us-ashburn-1",
            OCI_ENDPOINT_URL="https://object.example.test",
            OCI_BUCKET_NAME="private-test-bucket",
        )
        oci.OCIStorageBackend()._get_client()

    assert created["service_name"] == "s3"
    assert created["config"].signature_version == "s3v4"


def test_oci_upload_copy_and_presign_never_send_object_acl(app, monkeypatch):
    from app.media.storage.oci import OCIStorageBackend

    class FakeClient:
        def __init__(self):
            self.upload_args = None
            self.copy_args = None
            self.post_args = None

        def upload_fileobj(self, file_obj, bucket, key, ExtraArgs):
            self.upload_args = (bucket, key, ExtraArgs)

        def copy_object(self, **kwargs):
            self.copy_args = kwargs

        def generate_presigned_post(self, **kwargs):
            self.post_args = kwargs
            return {"url": "https://object.example.test", "fields": kwargs["Fields"]}

    client = FakeClient()
    backend = OCIStorageBackend()
    monkeypatch.setattr(backend, "_get_client", lambda: client)

    with app.app_context():
        app.config.update(
            OCI_BUCKET_NAME="private-test-bucket",
            OCI_ENDPOINT_URL="https://object.example.test",
            CDN_BASE_URL="",
        )
        assert backend.save(
            io.BytesIO(b"original"),
            "events/entity/raw/original.jpg",
            "image/jpeg",
        ) == "events/entity/raw/original.jpg"
        assert backend.promote_upload(
            "events/entity/staging/upload",
            "events/entity/raw/final.jpg",
            "image/jpeg",
            source_version_id="staged-version-42",
        ) == "events/entity/raw/final.jpg"
        backend.create_presigned_upload(
            "events/entity/staging/upload",
            "image/jpeg",
            expected_size=8,
            max_size=1024,
        )

    assert client.upload_args[2] == {"ContentType": "image/jpeg"}
    assert client.copy_args["CopySource"]["VersionId"] == "staged-version-42"
    assert "ACL" not in client.copy_args
    assert "acl" not in {key.lower() for key in client.post_args["Fields"]}
    assert not any(
        isinstance(condition, dict)
        and any(key.lower() == "acl" for key in condition)
        for condition in client.post_args["Conditions"]
    )
    assert ["content-length-range", 8, 8] in client.post_args["Conditions"]


def test_oci_reads_and_deletes_the_recorded_object_version(app, monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    import pytest

    from app.media.storage.oci import OCIStorageBackend

    class FakeClient:
        def __init__(self):
            self.get_args = None
            self.head_args = None
            self.delete_args = None
            self.sign_args = None

        def get_object(self, **kwargs):
            self.get_args = kwargs
            return {"Body": BytesIO(b"historical version")}

        def head_object(self, **kwargs):
            self.head_args = kwargs
            return {
                "ContentLength": 18,
                "ContentType": "text/plain",
                "VersionId": "version-42",
            }

        def generate_presigned_url(self, operation, Params, ExpiresIn):
            self.sign_args = (operation, Params, ExpiresIn)
            return "https://object.example.test/signed"

        def delete_object(self, **kwargs):
            self.delete_args = kwargs

    client = FakeClient()
    backend = OCIStorageBackend()
    monkeypatch.setattr(backend, "_get_client", lambda: client)
    with app.app_context():
        app.config["OCI_BUCKET_NAME"] = "private-test-bucket"
        assert backend.get_raw("users/u/raw/file.txt", version_id="version-42").read() == b"historical version"
        metadata = backend.get_metadata("users/u/raw/file.txt", version_id="version-42")
        assert metadata["VersionId"] == "version-42"
        assert client.get_args["VersionId"] == "version-42"
        assert client.head_args["VersionId"] == "version-42"
        media_record = SimpleNamespace(
            public_id="12345678-1234-4234-8234-123456789abc",
            storage_version_id="version-42",
        )
        monkeypatch.setattr(
            backend,
            "_get_media_record_for_key",
            lambda storage_key: media_record,
        )
        assert backend.get_url(
            "users/u/raw/file.txt",
            expires_in=60,
            version_id="version-42",
        ) == "/api/media/12345678-1234-4234-8234-123456789abc/original"
        assert client.sign_args is None
        with pytest.raises(ValueError, match="does not match"):
            backend.get_url(
                "users/u/raw/file.txt",
                expires_in=60,
                version_id="wrong-version",
            )
        backend.delete("users/u/raw/file.txt", version_id="version-42")
        assert client.delete_args["VersionId"] == "version-42"


def test_oci_named_historical_profile_never_falls_back_to_default_credentials(app):
    from types import SimpleNamespace
    import pytest
    from app.media.storage.oci import OCIStorageBackend

    location = SimpleNamespace(
        credentials_profile="historical-oci-media",
        oci_region="us-ashburn-1",
        oci_endpoint="https://historical.example.test",
        oci_bucket="historical-media",
    )
    backend = OCIStorageBackend(storage_location=location)
    with app.app_context():
        app.config.update(
            OCI_ACCESS_KEY="active-default-access",
            OCI_SECRET_KEY="active-default-secret",
            OCI_CREDENTIAL_PROFILES={},
        )
        with pytest.raises(RuntimeError, match="credentials are not configured"):
            backend._get_client()
