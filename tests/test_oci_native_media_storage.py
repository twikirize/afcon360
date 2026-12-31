"""OCI native Instance Principal backend contracts (no live tenancy required)."""

import io
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from flask import Flask
from oci.exceptions import ServiceError
from oci.object_storage.models import CopyObjectDetails


def _location(**overrides):
    values = {
        "backend": "oci",
        "oci_namespace": "test-namespace",
        "oci_bucket": "private-test-bucket",
        "oci_endpoint": "https://object.example.test",
        "oci_region": "eu-frankfurt-1",
        "cdn_base_url": None,
        "credentials_profile": "instance-principal",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def storage_app():
    app = Flask(__name__)
    app.config.update(
        MEDIA_PUBLIC_ENDPOINT="",
        CDN_BASE_URL="",
        MEDIA_MODULE_CONFIG={
            "accommodation": {"is_public": True},
            "user": {"is_public": True},
            "kyc": {"is_public": False},
        },
        OCI_CREDENTIAL_PROFILES={},
        OCI_ACCESS_KEY=None,
        OCI_SECRET_KEY=None,
    )
    with app.app_context():
        yield app


def test_registry_selects_native_backend_for_instance_principal(storage_app):
    from app.media.storage.oci import OCIStorageBackend
    from app.media.storage.oci_native import OCIInstancePrincipalBackend
    from app.media.storage.registry import build_storage_backend

    assert isinstance(
        build_storage_backend(_location()),
        OCIInstancePrincipalBackend,
    )
    # No static keys for the default profile selects Instance Principal,
    # because the S3-compatible backend cannot sign without keys.
    assert isinstance(
        build_storage_backend(_location(credentials_profile="default")),
        OCIInstancePrincipalBackend,
    )
    storage_app.config.update(OCI_ACCESS_KEY="access", OCI_SECRET_KEY="secret")
    assert isinstance(
        build_storage_backend(_location(credentials_profile="default")),
        OCIStorageBackend,
    )
    # Partial static credentials keep the S3-compatible error path instead of
    # silently switching authentication modes.
    storage_app.config.update(OCI_ACCESS_KEY="access", OCI_SECRET_KEY=None)
    assert isinstance(
        build_storage_backend(_location(credentials_profile="default")),
        OCIStorageBackend,
    )
    storage_app.config.update(OCI_ACCESS_KEY="access", OCI_SECRET_KEY="secret")
    # This is an explicit override
    assert isinstance(
        build_storage_backend(_location(credentials_profile="instance-principal")),
        OCIInstancePrincipalBackend,
    )
    assert isinstance(
        build_storage_backend(_location(credentials_profile="historical-archive")),
        OCIStorageBackend,
    )


def test_native_backend_uses_instance_principal_signer(storage_app, monkeypatch):
    from app.media.storage import oci_native

    created = {}

    class FakeSigner:
        pass

    class FakeClient:
        def __init__(self, config, signer=None):
            created["config"] = config
            created["signer"] = signer

    oci_native._reset_instance_principal_cache()
    monkeypatch.setattr(
        oci_native, "InstancePrincipalsSecurityTokenSigner", FakeSigner
    )
    monkeypatch.setattr(oci_native, "ObjectStorageClient", FakeClient)
    try:
        backend = oci_native.OCIInstancePrincipalBackend(
            storage_location=_location()
        )
        client = backend._get_client()
        assert isinstance(client, FakeClient)
        assert backend._get_client() is client
        assert created["config"] == {"region": "eu-frankfurt-1"}
        assert isinstance(created["signer"], FakeSigner)
    finally:
        oci_native._reset_instance_principal_cache()


def test_native_backend_request_shapes_and_versioned_operations(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def __init__(self):
            self.put_kwargs = None
            self.copy_kwargs = None
            self.get_calls = []
            self.head_calls = []
            self.delete_calls = []
            self.head_status = 200

        def put_object(self, **kwargs):
            self.put_kwargs = kwargs

        def copy_object(self, **kwargs):
            self.copy_kwargs = kwargs

        def get_object(self, *args, **kwargs):
            self.get_calls.append((args, kwargs))
            return SimpleNamespace(data=SimpleNamespace(content=b"historical version"))

        def head_object(self, *args, **kwargs):
            self.head_calls.append((args, kwargs))
            if self.head_status == 404:
                raise ServiceError(404, "ObjectNotFound", {}, "missing")
            return SimpleNamespace(
                headers={
                    "Content-Length": "18",
                    "Content-Type": "text/plain",
                    "version-id": "version-42",
                    "etag": '"etag-42"',
                }
            )

        def delete_object(self, *args, **kwargs):
            self.delete_calls.append((args, kwargs))
            if self.head_status == 404:
                raise ServiceError(404, "ObjectNotFound", {}, "missing")

    client = FakeClient()
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: client)

    key = "accommodation/entity/raw/photo.jpg"
    backend.save(io.BytesIO(b"original bytes"), key, "image/jpeg")
    assert client.put_kwargs["namespace_name"] == "test-namespace"
    assert client.put_kwargs["bucket_name"] == "private-test-bucket"
    assert client.put_kwargs["object_name"] == key
    assert client.put_kwargs["put_object_body"] == b"original bytes"
    assert client.put_kwargs["content_type"] == "image/jpeg"
    assert "acl" not in {name.lower() for name in client.put_kwargs}

    # Unknown modules fail closed before writing.
    with pytest.raises(ValueError, match="Unknown media module"):
        backend.save(
            io.BytesIO(b"nope"),
            "not-a-module/entity/raw/file.txt",
            "text/plain",
        )

    from app.media.storage import oci_native

    wait_calls = []

    class FakeCompositeOperations:
        def __init__(self, sdk_client):
            self.sdk_client = sdk_client

        def copy_object_and_wait_for_state(
            self, *, namespace_name, bucket_name, copy_object_details,
            wait_for_states, waiter_kwargs
        ):
            wait_calls.append({
                "namespace_name": namespace_name,
                "bucket_name": bucket_name,
                "copy_object_details": copy_object_details,
                "wait_for_states": wait_for_states,
                "waiter_kwargs": waiter_kwargs,
            })
            self.sdk_client.copy_object(
                namespace_name=namespace_name,
                bucket_name=bucket_name,
                copy_object_details=copy_object_details,
            )
            return SimpleNamespace(data=SimpleNamespace(status="COMPLETED"))

    monkeypatch.setattr(
        oci_native,
        "ObjectStorageClientCompositeOperations",
        FakeCompositeOperations,
    )

    staging_key = "accommodation/entity/staging/photo.jpg"
    final_key = "accommodation/entity/raw/final.jpg"
    backend.promote_upload(
        staging_key,
        final_key,
        "image/jpeg",
        source_version_id="staged-version-42",
    )
    assert wait_calls[0]["wait_for_states"] == ["COMPLETED", "FAILED", "CANCELED"]
    assert wait_calls[0]["waiter_kwargs"] == {
        "max_interval_seconds": 2,
        "max_wait_seconds": 120,
    }
    details = client.copy_kwargs["copy_object_details"]
    assert isinstance(details, CopyObjectDetails)
    assert client.copy_kwargs["namespace_name"] == "test-namespace"
    assert client.copy_kwargs["bucket_name"] == "private-test-bucket"
    assert details.source_object_name == staging_key
    assert details.destination_object_name == final_key
    assert details.destination_namespace == "test-namespace"
    assert details.destination_bucket == "private-test-bucket"
    assert details.destination_region == "eu-frankfurt-1"
    assert details.source_version_id == "staged-version-42"
    # The staging version is deleted by the caller, not inside promote_upload.
    assert client.delete_calls == []

    restricted_final_key = "kyc/entity/raw/document.pdf"
    assert backend.promote_upload(
        staging_key,
        restricted_final_key,
        "application/pdf",
        source_version_id="staged-version-42",
    ) == restricted_final_key

    assert backend.get_raw(key, version_id="version-42").read() == b"historical version"
    assert client.get_calls[0][1]["version_id"] == "version-42"

    metadata = backend.get_metadata(key, version_id="version-42")
    assert metadata["ContentLength"] == 18
    assert metadata["ContentType"] == "text/plain"
    assert metadata["VersionId"] == "version-42"
    assert metadata["ETag"] == "etag-42"
    assert client.head_calls[-1][1]["version_id"] == "version-42"

    assert backend.exists(key) is True
    backend.delete(key, version_id="version-42")
    assert client.delete_calls[-1][1]["version_id"] == "version-42"


@pytest.mark.parametrize("copy_status", ["FAILED", None, "TIMEOUT"])
def test_native_backend_promotion_requires_completed_copy_work_request(
    storage_app, monkeypatch, copy_status
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeCompositeOperations:
        def __init__(self, sdk_client):
            self.sdk_client = sdk_client

        def copy_object_and_wait_for_state(self, **kwargs):
            if copy_status == "TIMEOUT":
                raise TimeoutError("copy work request timed out")
            if copy_status is None:
                return SimpleNamespace()
            return SimpleNamespace(data=SimpleNamespace(status=copy_status))

    class FakeClient:
        pass

    monkeypatch.setattr(
        oci_native,
        "ObjectStorageClientCompositeOperations",
        FakeCompositeOperations,
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    with pytest.raises(RuntimeError, match="OCI object copy"):
        backend.promote_upload(
            "accommodation/entity/staging/photo.jpg",
            "accommodation/entity/raw/final.jpg",
            "image/jpeg",
            source_version_id="staged-version-42",
        )


def test_native_backend_save_returns_storage_reference_for_nonpublic_objects(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def __init__(self):
            self.saved_keys = []

        def put_object(self, **kwargs):
            self.saved_keys.append(kwargs["object_name"])

    client = FakeClient()
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: client)

    nonpublic_keys = (
        "user/entity/private/raw/photo.jpg",
        "kyc/entity/raw/document.pdf",
        "user/entity/staging/upload.jpg",
        "chunks/upload/0/digest",
    )
    for storage_key in nonpublic_keys:
        result = backend.save(
            io.BytesIO(b"private bytes"),
            storage_key,
            "application/octet-stream",
        )
        assert result == storage_key
        assert not result.startswith("http")

    assert client.saved_keys == list(nonpublic_keys)


def test_native_backend_metadata_and_404_behaviour(storage_app, monkeypatch):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class MissingClient:
        def head_object(self, *args, **kwargs):
            raise ServiceError(404, "ObjectNotFound", {}, "missing")

        def get_object(self, *args, **kwargs):
            raise ServiceError(404, "ObjectNotFound", {}, "missing")

        def delete_object(self, *args, **kwargs):
            raise ServiceError(404, "ObjectNotFound", {}, "missing")

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: MissingClient())

    assert backend.exists("user/entity/raw/missing.jpg") is False
    assert backend.delete("user/entity/raw/missing.jpg") is True
    with pytest.raises(FileNotFoundError):
        backend.get_raw("user/entity/raw/missing.jpg")
    with pytest.raises(FileNotFoundError):
        backend.get_metadata("user/entity/raw/missing.jpg")


def test_native_backend_visibility_tiers_and_urls(storage_app, monkeypatch):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    assert backend.resolve_visibility("accommodation/entity/raw/photo.jpg") == "public"
    # Segments are positional: a filename called "staging" is not a staging key.
    assert backend.resolve_visibility("accommodation/entity/raw/staging") == "public"
    assert (
        backend.resolve_visibility("user/entity/private/raw/photo.jpg")
        == "owner_private"
    )
    assert backend.resolve_visibility("kyc/entity/raw/document.pdf") == "restricted"
    assert backend.resolve_visibility("user/entity/staging/upload.jpg") == "system_internal"
    assert backend.resolve_visibility("chunks/upload/0/digest") == "system_internal"
    with pytest.raises(ValueError, match="Unknown media module"):
        backend.resolve_visibility("unknown/entity/raw/file.jpg")

    public_key = "accommodation/entity/raw/photo.jpg"
    storage_app.config["MEDIA_PUBLIC_ENDPOINT"] = "https://media.example.test"
    assert backend.get_url(public_key) == f"https://media.example.test/{public_key}"

    storage_app.config["MEDIA_PUBLIC_ENDPOINT"] = ""
    cdn_backend = OCIInstancePrincipalBackend(
        storage_location=_location(cdn_base_url="https://cdn.example.test/")
    )
    assert cdn_backend.get_url(public_key) == f"https://cdn.example.test/{public_key}"
    assert backend.get_url(public_key) == (
        f"https://object.example.test/private-test-bucket/{public_key}"
    )

    # Owner-private and restricted media require a signed read URL.
    for private_key in (
        "user/entity/private/raw/photo.jpg",
        "kyc/entity/raw/document.pdf",
    ):
        with pytest.raises(ValueError, match="expires_in"):
            backend.get_url(private_key)

    # Internal objects must never be converted into public or PAR URLs,
    # even when a caller supplies a valid positive expiry.
    def unexpected_par(*args, **kwargs):
        pytest.fail("System-internal media must not create a pre-authenticated request.")

    monkeypatch.setattr(backend, "_create_preauthenticated_request", unexpected_par)
    for internal_key in (
        "user/entity/staging/upload.jpg",
        "chunks/upload/0/digest",
    ):
        with pytest.raises(ValueError, match="System-internal"):
            backend.get_url(internal_key, expires_in=120)

    with pytest.raises(NotImplementedError, match="version"):
        backend.get_url(public_key, version_id="version-42")


def test_native_backend_signed_url_uses_preauthenticated_request(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        base_client = SimpleNamespace(
            endpoint="https://objectstorage.eu-frankfurt-1.oraclecloud.com/"
        )

        def __init__(self):
            self.details = None

        def create_preauthenticated_request(self, **kwargs):
            self.details = kwargs["create_preauthenticated_request_details"]
            return SimpleNamespace(
                data=SimpleNamespace(
                    access_uri="/p/token/n/test-namespace/b/private-test-bucket/o/doc"
                )
            )

    client = FakeClient()
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: client)

    key = "kyc/entity/raw/document.pdf"
    url = backend.get_url(key, expires_in=120)
    assert url == (
        "https://objectstorage.eu-frankfurt-1.oraclecloud.com"
        "/p/token/n/test-namespace/b/private-test-bucket/o/doc"
    )
    assert client.details.object_name == key
    assert client.details.access_type == "ObjectRead"
    expires = client.details.time_expires
    assert expires.tzinfo is not None
    assert expires > datetime.now(timezone.utc)


def test_native_backend_maps_missing_par_permission_to_not_implemented(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def create_preauthenticated_request(self, **kwargs):
            raise ServiceError(404, "BucketNotFound", {}, "not authorized")

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())
    with pytest.raises(NotImplementedError, match="PAR_MANAGE"):
        backend.get_url("kyc/entity/raw/document.pdf", expires_in=120)


def test_native_backend_refuses_unbounded_presigned_upload(storage_app):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    with pytest.raises(ValueError, match="positive expected upload size"):
        backend.create_presigned_upload(
            "user/entity/staging/upload.jpg",
            "image/jpeg",
            expected_size=0,
            max_size=1024,
        )
    with pytest.raises(NotImplementedError, match="Size-bound pre-signed uploads"):
        backend.create_presigned_upload(
            "user/entity/staging/upload.jpg",
            "image/jpeg",
            expected_size=8,
            max_size=1024,
        )
