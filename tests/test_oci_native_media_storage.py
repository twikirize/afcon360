"""OCI native Instance Principal backend contracts (no live tenancy required)."""

import io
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
        CDN_BASE_URL="",
        MEDIA_MODULE_CONFIG={
            "accommodation": {"is_public": True},
            "accommodation_documents": {"is_public": False},
            "user": {"is_public": True},
            "kyc": {"is_public": False},
            "transport": {"is_public": True},
            "transport_documents": {"is_public": False},
            "events": {"is_public": True},
            "tourism": {"is_public": False},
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
            self.copy_kwargs = None
            self.get_calls = []
            self.head_calls = []
            self.delete_calls = []
            self.head_status = 200

        def copy_object(self, **kwargs):
            self.copy_kwargs = kwargs

        def get_object(self, *args, **kwargs):
            self.get_calls.append((args, kwargs))
            return SimpleNamespace(data=SimpleNamespace(raw=io.BytesIO(b"historical version")))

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

    from app.media.storage import oci_native

    upload_calls = []
    manager_options = []

    class FakeUploadManager:
        def __init__(self, sdk_client, **kwargs):
            manager_options.append(kwargs)

        def upload_stream(
            self, namespace_name, bucket_name, object_name, stream_ref, **kwargs
        ):
            chunks = []
            while True:
                block = stream_ref.read(4)
                if not block:
                    break
                chunks.append(block)
            upload_calls.append({
                "namespace_name": namespace_name,
                "bucket_name": bucket_name,
                "object_name": object_name,
                "payload": b"".join(chunks),
                "kwargs": kwargs,
            })

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )

    key = "accommodation/entity/raw/photo.jpg"
    assert backend.save(io.BytesIO(b"original bytes"), key, "image/jpeg") == key
    assert upload_calls[0]["namespace_name"] == "test-namespace"
    assert upload_calls[0]["bucket_name"] == "private-test-bucket"
    assert upload_calls[0]["object_name"] == key
    assert upload_calls[0]["payload"] == b"original bytes"
    assert upload_calls[0]["kwargs"]["content_type"] == "image/jpeg"
    assert upload_calls[0]["kwargs"]["part_size"] == oci_native.OCI_UPLOAD_PART_SIZE
    assert manager_options == [{
        "allow_multipart_uploads": True,
        "allow_parallel_uploads": True,
        "parallel_process_count": oci_native.OCI_UPLOAD_PARALLEL_PROCESSES,
    }]

    # Unknown modules fail closed before writing.
    with pytest.raises(ValueError, match="Unknown media module"):
        backend.save(
            io.BytesIO(b"nope"),
            "not-a-module/entity/raw/file.txt",
            "text/plain",
        )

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


def test_native_backend_save_returns_only_storage_references(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    saved_keys = []

    class FakeClient:
        pass

    class FakeUploadManager:
        def __init__(self, sdk_client, **kwargs):
            pass

        def upload_stream(
            self, namespace_name, bucket_name, object_name, stream_ref, **kwargs
        ):
            while stream_ref.read(32):
                pass
            saved_keys.append(object_name)

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    storage_keys = (
        "accommodation/entity/raw/photo.jpg",
        "events/entity/raw/poster.jpg",
        "user/entity/raw/avatar.jpg",
        "transport/entity/raw/vehicle.jpg",
        "kyc/entity/raw/document.pdf",
        "user/entity/staging/upload.jpg",
        "chunks/upload/0/digest",
    )
    for storage_key in storage_keys:
        result = backend.save(
            io.BytesIO(b"stored bytes"),
            storage_key,
            "application/octet-stream",
        )
        assert result == storage_key
        assert not result.startswith(("http://", "https://"))

    assert saved_keys == list(storage_keys)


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


def test_native_backend_visibility_and_application_media_urls(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    assert backend.resolve_visibility("accommodation/entity/raw/photo.jpg") == "public"
    assert backend.resolve_visibility("events/entity/raw/poster.jpg") == "public"
    assert backend.resolve_visibility("user/entity/raw/avatar.jpg") == "public"
    assert backend.resolve_visibility("accommodation/entity/raw/staging") == "public"
    assert (
        backend.resolve_visibility("user/entity/private/raw/photo.jpg")
        == "owner_private"
    )
    assert backend.resolve_visibility("kyc/entity/raw/document.pdf") == "restricted"
    assert backend.resolve_visibility(
        "accommodation_documents/entity/raw/verification.pdf"
    ) == "restricted"
    assert backend.resolve_visibility(
        "transport_documents/entity/raw/vehicle.pdf"
    ) == "restricted"
    # Transport has no stable public vehicle identity, even though its upload
    # module remains enabled for public-facing photo submissions in the UI.
    assert backend.resolve_visibility("transport/entity/raw/vehicle.jpg") == "restricted"
    assert backend.resolve_visibility("tourism/entity/raw/place.jpg") == "restricted"
    assert backend.resolve_visibility(
        "user/entity/staging/upload.jpg"
    ) == "system_internal"
    assert backend.resolve_visibility("chunks/upload/0/digest") == "system_internal"
    with pytest.raises(ValueError, match="Unknown media module"):
        backend.resolve_visibility("unknown/entity/raw/file.jpg")

    lookups = []
    media_record = SimpleNamespace(
        public_id="12345678-1234-4234-8234-123456789abc",
        storage_version_id="version-42",
    )

    def lookup(storage_key):
        lookups.append(storage_key)
        return media_record

    monkeypatch.setattr(backend, "_get_media_record_for_key", lookup)

    # Public, owner-private and restricted records all use the same Pamoja
    # media-ID route; the route itself performs current entity/owner checks.
    for storage_key in (
        "accommodation/entity/raw/photo.jpg",
        "events/entity/raw/poster.jpg",
        "user/entity/private/raw/avatar.jpg",
        "kyc/entity/raw/document.pdf",
        "transport/entity/raw/vehicle.jpg",
    ):
        assert backend.get_url(storage_key, expires_in=300) == (
            "/api/media/12345678-1234-4234-8234-123456789abc/original"
        )

    assert backend.get_url(
        "kyc/entity/raw/document.pdf", version_id="version-42"
    ).endswith("/original")
    with pytest.raises(ValueError, match="does not match"):
        backend.get_url(
            "kyc/entity/raw/document.pdf", version_id="different-version"
        )

    def unexpected_lookup(storage_key):
        pytest.fail("System-internal media must not resolve to an external route.")

    monkeypatch.setattr(backend, "_get_media_record_for_key", unexpected_lookup)
    for internal_key in (
        "user/entity/staging/upload.jpg",
        "chunks/upload/0/digest",
    ):
        with pytest.raises(ValueError, match="System-internal"):
            backend.get_url(internal_key, expires_in=120)


def test_native_backend_upload_manager_streams_large_data_and_restores_position(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class TrackingStream:
        def __init__(self, size, position=7):
            self.size = size
            self.position = position
            self.unbounded_reads = 0

        def tell(self):
            return self.position

        def seek(self, position):
            self.position = position
            return position

        def read(self, size=-1):
            if size is None or size < 0:
                self.unbounded_reads += 1
                size = self.size - self.position
            count = min(size, self.size - self.position)
            self.position += count
            return b"x" * count

    stream = TrackingStream(oci_native.OCI_UPLOAD_PART_SIZE * 2 + 17)
    uploaded = {}
    manager_settings = {}

    class FakeClient:
        pass

    class FakeUploadManager:
        def __init__(self, sdk_client, **kwargs):
            manager_settings.update(kwargs)

        def upload_stream(
            self, namespace_name, bucket_name, object_name, stream_ref, **kwargs
        ):
            part_sizes = []
            while True:
                part = stream_ref.read(kwargs["part_size"])
                if not part:
                    break
                part_sizes.append(len(part))
            uploaded.update({
                "namespace": namespace_name,
                "bucket": bucket_name,
                "key": object_name,
                "part_sizes": part_sizes,
                "content_type": kwargs["content_type"],
            })

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    key = "accommodation/entity/raw/large-photo.jpg"
    assert backend.save(stream, key, "image/jpeg") == key

    assert uploaded["part_sizes"] == [
        oci_native.OCI_UPLOAD_PART_SIZE,
        oci_native.OCI_UPLOAD_PART_SIZE,
        17,
    ]
    assert uploaded["content_type"] == "image/jpeg"
    assert uploaded["namespace"] == "test-namespace"
    assert uploaded["bucket"] == "private-test-bucket"
    assert uploaded["key"] == key
    assert manager_settings == {
        "allow_multipart_uploads": True,
        "allow_parallel_uploads": True,
        "parallel_process_count": oci_native.OCI_UPLOAD_PARALLEL_PROCESSES,
    }
    assert stream.unbounded_reads == 0
    assert stream.tell() == 7


def test_native_backend_upload_failure_propagates_and_restores_position(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeStream:
        def __init__(self):
            self.position = 9

        def tell(self):
            return self.position

        def seek(self, position):
            self.position = position

        def read(self, size=-1):
            if self.position == 0:
                self.position = 1
                return b"x"
            return b""

    class FakeUploadManager:
        def __init__(self, sdk_client, **kwargs):
            pass

        def upload_stream(self, *args, **kwargs):
            raise RuntimeError("multipart upload failed")

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: object())
    stream = FakeStream()

    with pytest.raises(RuntimeError, match="multipart upload failed"):
        backend.save(
            stream,
            "accommodation/entity/raw/failing-upload.jpg",
            "image/jpeg",
        )
    assert stream.tell() == 9


def test_native_backend_rejects_unsafe_oci_sdk_for_stream_upload(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    manager_created = []

    class FakeUploadManager:
        def __init__(self, *args, **kwargs):
            manager_created.append(True)

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.53.1"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())

    with pytest.raises(RuntimeError, match="requires OCI Python SDK"):
        backend.save(
            io.BytesIO(b"data"),
            "accommodation/entity/raw/file.jpg",
            "image/jpeg",
        )
    assert manager_created == []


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


def test_native_backend_rejects_empty_files_before_creating_upload_manager(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    manager_created = []

    class FakeUploadManager:
        def __init__(self, *args, **kwargs):
            manager_created.append(True)

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())

    with pytest.raises(ValueError, match="Empty media files"):
        backend.save(
            io.BytesIO(b""),
            "accommodation/entity/raw/empty.jpg",
            "image/jpeg",
        )
    assert manager_created == []


def test_native_backend_source_read_failure_occurs_before_multipart_session(
    storage_app, monkeypatch
):
    from app.media.storage import oci_native
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    manager_created = []

    class BrokenStream:
        def __init__(self):
            self.position = 12

        def tell(self):
            return self.position

        def seek(self, position):
            self.position = position

        def read(self, size=-1):
            raise OSError("source media stream failed")

    class FakeUploadManager:
        def __init__(self, *args, **kwargs):
            manager_created.append(True)

    monkeypatch.setattr(oci_native, "UploadManager", FakeUploadManager)
    monkeypatch.setattr(
        oci_native,
        "_installed_oci_sdk_version",
        lambda: oci_native.Version("2.190.0"),
    )
    backend = OCIInstancePrincipalBackend(storage_location=_location())
    stream = BrokenStream()

    with pytest.raises(OSError, match="source media stream failed"):
        backend.save(
            stream,
            "accommodation/entity/raw/source-failure.jpg",
            "image/jpeg",
        )
    assert manager_created == []
    assert stream.tell() == 12


def test_native_backend_get_raw_returns_incremental_stream_without_content_buffer(
    storage_app, monkeypatch
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class LargeStreamingBody:
        def __init__(self, size):
            self.remaining = size
            self.read_sizes = []
            self.closed = False

        @property
        def content(self):
            raise AssertionError("The complete OCI object must never be buffered.")

        def read(self, size=-1):
            self.read_sizes.append(size)
            if size is None or size < 0:
                raise AssertionError("OCI media reads must be bounded.")
            count = min(size, self.remaining)
            self.remaining -= count
            return b"x" * count

        def close(self):
            self.closed = True

    body = LargeStreamingBody(32 * 1024 * 1024)

    class FakeClient:
        def get_object(self, *args, **kwargs):
            return SimpleNamespace(data=SimpleNamespace(raw=body))

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    stream = backend.get_raw("accommodation/entity/raw/large.bin")
    assert stream is body
    first = stream.read(1024 * 1024)
    second = stream.read(1024 * 1024)
    assert len(first) == 1024 * 1024
    assert len(second) == 1024 * 1024
    assert body.remaining == 30 * 1024 * 1024
    assert body.read_sizes == [1024 * 1024, 1024 * 1024]
    stream.close()
    assert body.closed is True


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("ObjectNotFound", "idempotent"),
        ("BucketNotFound", "raise"),
        ("NamespaceNotFound", "raise"),
        ("NotAuthorizedOrNotFound", "raise"),
    ],
)
def test_native_backend_delete_only_suppresses_confirmed_missing_object(
    storage_app, monkeypatch, code, expected
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def delete_object(self, *args, **kwargs):
            raise ServiceError(404, code, {}, "simulated OCI not-found response")

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    if expected == "idempotent":
        assert backend.delete("accommodation/entity/raw/file.jpg") is True
    else:
        with pytest.raises(ServiceError) as error:
            backend.delete("accommodation/entity/raw/file.jpg")
        assert error.value.code == code


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("ObjectNotFound", "absent"),
        ("BucketNotFound", "raise"),
        ("NamespaceNotFound", "raise"),
    ],
)
def test_native_backend_exists_does_not_mask_bucket_or_namespace_errors(
    storage_app, monkeypatch, code, expected
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def head_object(self, *args, **kwargs):
            raise ServiceError(404, code, {}, "simulated OCI not-found response")

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    if expected == "absent":
        assert backend.exists("accommodation/entity/raw/file.jpg") is False
    else:
        with pytest.raises(ServiceError) as error:
            backend.exists("accommodation/entity/raw/file.jpg")
        assert error.value.code == code


@pytest.mark.parametrize(
    ("operation", "code", "expected"),
    [
        ("get_object", "ObjectNotFound", "file-not-found"),
        ("get_object", "BucketNotFound", "raise"),
        ("get_object", "NamespaceNotFound", "raise"),
        ("head_object", "ObjectNotFound", "file-not-found"),
        ("head_object", "BucketNotFound", "raise"),
        ("head_object", "NamespaceNotFound", "raise"),
    ],
)
def test_native_backend_reads_only_translate_confirmed_object_not_found(
    storage_app, monkeypatch, operation, code, expected
):
    from app.media.storage.oci_native import OCIInstancePrincipalBackend

    class FakeClient:
        def get_object(self, *args, **kwargs):
            raise ServiceError(404, code, {}, "simulated OCI not-found response")

        def head_object(self, *args, **kwargs):
            raise ServiceError(404, code, {}, "simulated OCI not-found response")

    backend = OCIInstancePrincipalBackend(storage_location=_location())
    monkeypatch.setattr(backend, "_get_client", lambda: FakeClient())

    if expected == "file-not-found":
        with pytest.raises(FileNotFoundError):
            if operation == "get_object":
                backend.get_raw("accommodation/entity/raw/file.jpg")
            else:
                backend.get_metadata("accommodation/entity/raw/file.jpg")
    else:
        with pytest.raises(ServiceError) as error:
            if operation == "get_object":
                backend.get_raw("accommodation/entity/raw/file.jpg")
            else:
                backend.get_metadata("accommodation/entity/raw/file.jpg")
        assert error.value.code == code


class _NonSeekableMediaStream:
    def __init__(self, payload):
        self._source = io.BytesIO(payload)
        self.read_sizes = []
        self.closed = False

    def seekable(self):
        return False

    def read(self, size=-1):
        self.read_sizes.append(size)
        if size is None or size < 0:
            raise AssertionError("Storage source reads must be bounded.")
        return self._source.read(size)

    def close(self):
        self.closed = True
        self._source.close()


class _ProcessingStorageBackend:
    def __init__(self, source):
        self.source = source
        self.get_calls = []
        self.saved = {}

    def get_raw(self, storage_key, version_id=None):
        self.get_calls.append((storage_key, version_id))
        return self.source

    def save(self, file_obj, storage_key, content_type):
        self.saved[storage_key] = {
            "content": file_obj.read(),
            "content_type": content_type,
        }
        return storage_key


def _processing_media(**overrides):
    values = {
        "storage_key": "accommodation/entity/raw/original.bin",
        "storage_version_id": "version-42",
        "module": "accommodation",
        "entity_id": "11111111-1111-4111-8111-111111111111",
        "public_id": "22222222-2222-4222-8222-222222222222",
        "is_public": True,
        "file_size": 10 * 1024 * 1024,
        "width": 8,
        "height": 8,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_processing_adapter_spools_large_non_seekable_stream_with_bounded_reads(
    storage_app,
):
    from app.media.tasks import (
        MEDIA_PROCESSING_SOURCE_READ_SIZE,
        _open_media_original_for_processing,
    )

    payload = b"z" * (5 * 1024 * 1024 + 31)
    source = _NonSeekableMediaStream(payload)
    backend = _ProcessingStorageBackend(source)
    media = _processing_media()

    with _open_media_original_for_processing(backend, media) as processing_file:
        assert processing_file.seekable()
        assert getattr(processing_file, "_rolled", False) is True
        assert processing_file.read(7) == payload[:7]
        processing_file.seek(0)
        assert processing_file.read() == payload

    assert source.closed is True
    assert backend.get_calls == [(media.storage_key, media.storage_version_id)]
    assert source.read_sizes
    assert all(0 < size <= MEDIA_PROCESSING_SOURCE_READ_SIZE for size in source.read_sizes)


def test_photo_processing_accepts_non_seekable_version_pinned_oci_stream(
    storage_app,
):
    from PIL import Image
    from app.media.tasks import _process_photo

    png = io.BytesIO()
    Image.new("RGB", (8, 8), (20, 40, 60)).save(png, format="PNG")
    payload = png.getvalue()
    source = _NonSeekableMediaStream(payload)
    backend = _ProcessingStorageBackend(source)
    media = _processing_media(storage_key="accommodation/entity/raw/photo.png")

    result = _process_photo(media, backend)

    assert set(result["urls"]) == {"tiny", "small", "medium", "large", "original"}
    assert len(backend.saved) == 5
    assert all(item["content"] for item in backend.saved.values())
    assert source.closed is True
    assert backend.get_calls == [(media.storage_key, media.storage_version_id)]
    assert all(0 < size <= 1024 * 1024 for size in source.read_sizes)


def test_document_processing_accepts_non_seekable_version_pinned_oci_stream(
    storage_app,
):
    from app.media.tasks import _process_document

    from io import BytesIO
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    pdf_buffer = BytesIO()
    writer.write(pdf_buffer)
    payload = pdf_buffer.getvalue()
    source = _NonSeekableMediaStream(payload)
    backend = _ProcessingStorageBackend(source)
    media = _processing_media(
        storage_key="accommodation/entity/raw/document.pdf",
        width=None,
        height=None,
        file_size=len(payload),
    )

    result = _process_document(media, backend)

    assert set(result["urls"]) == {"original", "tiny"}
    assert len(backend.saved) == 1
    saved = next(iter(backend.saved.values()))
    assert saved["content"] == payload
    assert saved["content_type"] == "application/pdf"
    assert source.closed is True
    assert backend.get_calls == [(media.storage_key, media.storage_version_id)]
    assert all(0 < size <= 1024 * 1024 for size in source.read_sizes)


def test_processing_adapter_closes_non_seekable_source_when_consumer_fails(
    storage_app,
):
    from app.media.tasks import _open_media_original_for_processing

    source = _NonSeekableMediaStream(b"stream data")
    backend = _ProcessingStorageBackend(source)
    media = _processing_media()

    with pytest.raises(RuntimeError, match="processor failed"):
        with _open_media_original_for_processing(backend, media) as processing_file:
            assert processing_file.seekable()
            raise RuntimeError("processor failed")

    assert source.closed is True


def test_processing_adapter_closes_non_seekable_source_when_spooling_fails(
    storage_app,
):
    from app.media.tasks import _open_media_original_for_processing

    class BrokenStream(_NonSeekableMediaStream):
        def read(self, size=-1):
            self.read_sizes.append(size)
            raise OSError("OCI response stream interrupted")

    source = BrokenStream(b"unused")
    backend = _ProcessingStorageBackend(source)
    media = _processing_media()

    with pytest.raises(OSError, match="OCI response stream interrupted"):
        with _open_media_original_for_processing(backend, media):
            pytest.fail("A broken OCI response must not reach the processor.")

    assert source.closed is True
