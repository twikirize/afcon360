"""Security contracts for filesystem-backed media storage."""

import io
import uuid

import pytest

from app.extensions import db

from app.media.storage.local import LocalStorageBackend
from tests.conftest import _login_client


@pytest.fixture
def local_backend(app, tmp_path):
    media_root = tmp_path / "media"
    with app.app_context():
        app.config.update(
            MEDIA_LOCAL_PATH=str(media_root),
            MEDIA_LOCAL_URL_PREFIX="/api/media/files",
            STORAGE_TYPE="local",
        )
        backend = LocalStorageBackend()
        from app.media.storage.registry import get_active_storage_location
        storage_location = get_active_storage_location()
        db.session.commit()
        backend.storage_location_key = storage_location.location_key

    # Do not hold an application context across HTTP requests. Flask-Login
    # caches current_user on app-context g; retaining this context would let
    # the anonymous file request leak into the subsequent authenticated
    # owner request and make the security test fail with a false 401.
    yield backend, media_root


def test_media_storage_key_builder_accepts_only_canonical_namespace(app):
    from app.media.service import MediaService

    with app.app_context():
        module = next(iter(app.config["MEDIA_MODULE_CONFIG"]))
        entity_id = str(uuid.uuid4())

        validated_module, validated_entity_id = (
            MediaService.validate_storage_identity(module, entity_id)
        )
        assert validated_module == module
        assert validated_entity_id == entity_id

        with pytest.raises(ValueError, match="Invalid media module"):
            MediaService.validate_storage_identity("../escape", entity_id)

        with pytest.raises(ValueError, match="public UUID"):
            MediaService.validate_storage_identity(module, "../escape")


def test_media_storage_filename_builder_returns_safe_ascii_name(app):
    from app.media.service import MediaService

    with app.app_context():
        safe_filename = MediaService.validate_storage_filename(
            "../../private evidence?.pdf"
        )
        assert safe_filename
        assert "/" not in safe_filename
        assert "\\" not in safe_filename
        assert safe_filename.isascii()
        assert safe_filename == MediaService.validate_storage_filename(safe_filename)


def test_local_storage_round_trip_allows_nested_media_keys(local_backend):
    backend, media_root = local_backend
    storage_key = "kyc/9b7b4a5c/raw/identity-document.pdf"

    url = backend.save(
        io.BytesIO(b"private identity evidence"),
        storage_key,
        "application/pdf",
    )

    assert url == f"/api/media/files/{storage_key}"
    assert backend.exists(storage_key)
    assert (media_root / storage_key).read_bytes() == b"private identity evidence"

    with backend.get_raw(storage_key) as stored_file:
        assert stored_file.read() == b"private identity evidence"

    assert backend.delete(storage_key) is True
    assert backend.exists(storage_key) is False


@pytest.mark.parametrize(
    "storage_key",
    [
        "../outside.txt",
        "kyc/../../outside.txt",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "\\\\server\\share\\secret.txt",
        "folder\\..\\outside.txt",
        "folder//outside.txt",
        "folder/./outside.txt",
        "folder/%2e%2e/outside.txt",
        "C:relative/path.txt",
        "NUL/device.txt",
        "CON",
        "CON.txt",
        "NUL.txt",
        "AUX",
        "COM1",
        "LPT9",
        "NUL:",
        "folder/name with spaces.txt",
        "folder/évidence.txt",
        "folder/name?.txt",
        "folder/a+b.txt",
        "folder/.hidden.txt",
        "folder/..evil",
        "",
        "   ",
        None,
    ],
)
def test_local_storage_rejects_traversal_and_absolute_keys(local_backend, storage_key):
    backend, _ = local_backend

    with pytest.raises(ValueError):
        backend.get_url(storage_key)

    with pytest.raises(ValueError):
        backend.exists(storage_key)

    with pytest.raises(ValueError):
        backend.get_raw(storage_key)

    with pytest.raises(ValueError):
        backend.delete(storage_key)

    with pytest.raises(ValueError):
        backend.save(io.BytesIO(b"must not escape"), storage_key, "text/plain")


def test_local_storage_portable_fallback_round_trip(local_backend, monkeypatch):
    backend, media_root = local_backend
    monkeypatch.setattr(
        LocalStorageBackend,
        "_supports_secure_dir_fd",
        staticmethod(lambda: False),
    )
    storage_key = "kyc/fallback/private-document.pdf"

    url = backend.save(
        io.BytesIO(b"portable fallback evidence"),
        storage_key,
        "application/pdf",
    )

    assert url.endswith(f"/{storage_key}")
    assert backend.exists(storage_key)
    with backend.get_raw(storage_key) as stored_file:
        assert stored_file.read() == b"portable fallback evidence"
    assert backend.delete(storage_key) is True
    assert backend.exists(storage_key) is False
    assert not (media_root / "kyc" / "fallback" / "private-document.pdf").exists()


def test_local_storage_portable_fallback_rejects_external_symlink(
    local_backend, tmp_path, monkeypatch
):
    backend, media_root = local_backend
    monkeypatch.setattr(
        LocalStorageBackend,
        "_supports_secure_dir_fd",
        staticmethod(lambda: False),
    )

    external_dir = tmp_path / "fallback-outside"
    external_dir.mkdir()
    external_file = external_dir / "secret.txt"
    external_file.write_text("outside media root", encoding="utf-8")

    media_root.mkdir(parents=True, exist_ok=True)
    link = media_root / "external"
    try:
        link.symlink_to(external_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available on this platform.")

    with pytest.raises(ValueError):
        backend.get_raw("external/secret.txt")
    with pytest.raises(ValueError):
        backend.exists("external/secret.txt")
    with pytest.raises(ValueError):
        backend.save(
            io.BytesIO(b"must not escape"),
            "external/new-file.txt",
            "text/plain",
        )
    with pytest.raises(ValueError):
        backend.delete("external/secret.txt")

    assert external_file.read_text(encoding="utf-8") == "outside media root"


def test_local_storage_rejects_symlink_to_path_outside_media_root(local_backend, tmp_path):
    backend, media_root = local_backend
    media_root.mkdir(parents=True, exist_ok=True)

    external_dir = tmp_path / "outside"
    external_dir.mkdir()
    external_file = external_dir / "secret.txt"
    external_file.write_text("outside media root", encoding="utf-8")

    link = media_root / "external"
    try:
        link.symlink_to(external_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available on this platform.")

    with pytest.raises(ValueError):
        backend.get_raw("external/secret.txt")

    with pytest.raises(ValueError):
        backend.exists("external/secret.txt")

    # URL generation validates the logical key. Actual filesystem access is
    # blocked by descriptor-relative no-follow checks.
    assert backend.get_url("external/secret.txt").endswith("/external/secret.txt")

    with pytest.raises(ValueError):
        backend.save(
            io.BytesIO(b"must not write outside"),
            "external/new-file.txt",
            "text/plain",
        )

    with pytest.raises(ValueError):
        backend.delete("external/secret.txt")

    assert external_file.read_text(encoding="utf-8") == "outside media root"


def test_local_storage_rejects_internal_symlink_components(local_backend):
    backend, media_root = local_backend
    target_dir = media_root / "real"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / "document.txt"
    target_file.write_text("valid media", encoding="utf-8")

    link = media_root / "alias"
    try:
        link.symlink_to(target_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available on this platform.")

    with pytest.raises(ValueError):
        backend.get_raw("alias/document.txt")

    with pytest.raises(ValueError):
        backend.exists("alias/document.txt")

    # A display URL preserves the stored logical key; the read route still
    # refuses to follow the symlink when it accesses the object.
    assert backend.get_url("alias/document.txt").endswith("/alias/document.txt")
    assert target_file.read_bytes() == b"valid media"


def test_local_storage_uses_private_file_and_directory_permissions(local_backend):
    import os
    import stat

    backend, media_root = local_backend
    storage_key = "kyc/private/identity-document.pdf"
    backend.save(io.BytesIO(b"private"), storage_key, "application/pdf")

    if os.name != "posix":
        pytest.skip("POSIX permission bits are not available on this platform.")

    assert stat.S_IMODE(media_root.stat().st_mode) == 0o700
    assert stat.S_IMODE((media_root / "kyc").stat().st_mode) == 0o700
    assert stat.S_IMODE((media_root / "kyc" / "private").stat().st_mode) == 0o700
    assert stat.S_IMODE((media_root / storage_key).stat().st_mode) == 0o600


def test_local_storage_does_not_follow_a_final_component_symlink(local_backend, tmp_path):
    backend, media_root = local_backend
    media_root.mkdir(parents=True, exist_ok=True)
    external_file = tmp_path / "outside-final.txt"
    external_file.write_text("external", encoding="utf-8")

    link = media_root / "document.txt"
    try:
        link.symlink_to(external_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not available on this platform.")

    with pytest.raises(ValueError):
        backend.get_raw("document.txt")

    with pytest.raises(ValueError):
        backend.exists("document.txt")

    assert backend.get_url("document.txt").endswith("/document.txt")

    with pytest.raises(ValueError):
        backend.delete("document.txt")

    with pytest.raises(ValueError):
        backend.save(io.BytesIO(b"overwrite attempt"), "document.txt", "text/plain")

    assert external_file.read_text(encoding="utf-8") == "external"



def test_presign_validation_error_does_not_expose_exception_details(authenticated_client):
    response = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": "../private",
            "filename": "identity-document.pdf",
            "content_type": "application/pdf",
            "total_size": 1024,
        },
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid media upload details."}
    assert "../private" not in response.get_data(as_text=True)
    assert "public UUID" not in response.get_data(as_text=True)


def test_private_kyc_entity_media_listing_is_owner_only(authenticated_client, test_user):
    target_public_id = str(uuid.uuid4())
    denied = authenticated_client.get(
        f"/api/media/entity/kyc/{target_public_id}"
    )
    assert denied.status_code == 404

    from app.extensions import db

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        own_public_id = owner.public_id

    own = authenticated_client.get(
        f"/api/media/entity/kyc/{own_public_id}"
    )
    assert own.status_code == 200
    assert own.get_json() == []


def test_private_kyc_local_file_requires_owner_and_is_not_cacheable(
    local_backend, app, test_user, authenticated_client
):
    backend, _ = local_backend
    anonymous_client = app.test_client()
    owner_client = authenticated_client
    from app.extensions import db
    from app.identity.models.user import User
    from tests.conftest import _login_client

    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = str(owner.public_id)
        owner_id = int(owner.id)
        other_user = User(
            username=f"media_other_{uuid.uuid4().hex[:8]}",
            email=f"media_other_{uuid.uuid4().hex[:8]}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        other_user.set_password("TestPass123!")
        db.session.add(other_user)
        db.session.commit()
        other_public_id = str(other_user.public_id)
        other_user_id = int(other_user.id)

    storage_key = (
        f"kyc/{uuid.UUID(owner_public_id).hex}/raw/private-identity-document.pdf"
    )
    # The backend resolves its configured root through current_app.
    # Keep this context limited to direct storage calls so it cannot leak
    # Flask-Login's cached current_user into the HTTP authorization checks.
    with app.app_context():
        backend.save(
            io.BytesIO(b"private identity evidence"),
            storage_key,
            "application/pdf",
        )
        assert backend.exists(storage_key)
        stored = backend.get_raw(storage_key)
        try:
            assert stored.read() == b"private identity evidence"
        finally:
            stored.close()
        from app.media.models import Media
        db.session.add(Media(
            public_id=str(uuid.uuid4()),
            module="kyc",
            entity_id=owner_public_id,
            uploaded_by=owner_id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            storage_location_key=backend.storage_location_key,
            original_filename="private-identity-document.pdf",
            file_size=len(b"private identity evidence"),
            mime_type="application/pdf",
            status="ready",
            urls={},
            is_public=False,
        ))
        db.session.commit()
    url = f"/api/media/files/{storage_key}"

    # Anonymous access is denied.
    assert anonymous_client.get(url).status_code == 404

    # The standard authenticated client proves the owner can list and fetch
    # the private KYC object before switching the session to another account.
    assert owner_client.get(
        f"/api/media/entity/kyc/{owner_public_id}"
    ).status_code == 200

    # Reuse the fixture-backed client and change only its login identity. This
    # avoids a second manually-created test client whose cookie session was not
    # being restored consistently by this application's test configuration.
    with app.app_context():
        other_user = db.session.get(User, other_user_id)
        _login_client(owner_client, other_user)
    assert owner_client.get(
        f"/api/media/entity/kyc/{other_public_id}"
    ).status_code == 200
    assert owner_client.get(url).status_code == 404

    # Restore the owner and prove the authorized private download is cache-safe.
    with app.app_context():
        owner = db.session.get(User, owner_id)
        _login_client(owner_client, owner)
    response = owner_client.get(url)
    assert response.status_code == 200
    assert response.data == b"private identity evidence"
    assert "no-store" in response.headers.get("Cache-Control", "")


def test_media_status_never_exposes_raw_processing_exception_details(
    authenticated_client, test_user, local_backend
):
    from app.extensions import db
    from app.media.models import Media

    internal_error = (
        'Traceback (most recent call last): /srv/app/private-storage/kyc.pdf; '
        'provider credential or database detail'
    )
    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        media = Media(
            public_id=str(uuid.uuid4()),
            module='kyc',
            entity_id=str(owner.public_id),
            uploaded_by=owner.id,
            media_type='document',
            storage_key=f'kyc/{uuid.UUID(str(owner.public_id)).hex}/raw/evidence.pdf',
            storage_backend='local',
            storage_location_key=local_backend[0].storage_location_key,
            original_filename='evidence.pdf',
            file_size=64,
            mime_type='application/pdf',
            status='failed',
            urls={},
            error_message=internal_error,
            is_public=False,
        )
        db.session.add(media)
        db.session.commit()
        media_public_id = media.public_id

    response = authenticated_client.get(f'/api/media/status/{media_public_id}')
    assert response.status_code == 200
    payload = response.get_json()
    assert payload['status'] == 'failed'
    assert payload['error'] == (
        'Media processing failed. Please try again or contact support.'
    )
    assert internal_error not in response.get_data(as_text=True)


def test_generic_kyc_upload_paths_cannot_target_another_account(authenticated_client):
    target_public_id = str(uuid.uuid4())

    upload = authenticated_client.post(
        "/api/media/upload/kyc",
        data={
            "entity_id": target_public_id,
            "file": (io.BytesIO(b"not processed because authorization must fail first"), "identity.pdf", "application/pdf"),
        },
        content_type="multipart/form-data",
    )
    presign = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": target_public_id,
            "filename": "identity.pdf",
            "content_type": "application/pdf",
            "total_size": 1024,
        },
    )
    chunk_init = authenticated_client.post(
        "/api/media/upload/chunk/init",
        json={
            "module": "kyc",
            "entity_id": target_public_id,
            "filename": "identity.pdf",
            "total_size": 1024,
            "total_chunks": 1,
            "content_type": "application/pdf",
        },
    )

    assert upload.status_code == 403
    assert presign.status_code == 403
    assert chunk_init.status_code == 403



def test_private_media_owner_check_normalizes_uuid_representations():
    from types import SimpleNamespace
    from app.media.routes import _is_media_entity_owner

    canonical_id = str(uuid.uuid4())
    legacy_hex_id = uuid.UUID(canonical_id).hex
    owner = SimpleNamespace(is_authenticated=True, public_id=canonical_id)

    assert _is_media_entity_owner(canonical_id, owner)
    assert _is_media_entity_owner(legacy_hex_id, owner)
    assert not _is_media_entity_owner(str(uuid.uuid4()), owner)
    assert not _is_media_entity_owner(canonical_id, SimpleNamespace(is_authenticated=False, public_id=canonical_id))



def test_media_health_probe_does_not_expose_database_exception_details(app, monkeypatch):
    from app.extensions import db
    from app.media.routes import _check_media_database_health

    secret_detail = "INTERNAL_DB_ENDPOINT_AND_STACK_DETAILS"
    with app.app_context():
        session = db.session()
        original_execute = session.execute

        def fail_probe(statement, *args, **kwargs):
            raise RuntimeError(secret_detail)

        monkeypatch.setattr(session, "execute", fail_probe)
        healthy, error = _check_media_database_health()
        assert healthy is False
        assert error == "Database connectivity check failed."
        assert secret_detail not in error
        monkeypatch.setattr(session, "execute", original_execute)



def test_chunk_upload_init_accepts_allowed_normalized_content_type(
    app, authenticated_client, test_user
):
    """Chunked uploads validate and persist an allowed MIME type."""
    with app.app_context():
        user_public_id = db.session.merge(test_user).public_id

    response = authenticated_client.post(
        "/api/media/upload/chunk/init",
        json={
            "module": "kyc",
            "entity_id": user_public_id,
            "filename": "identity-document.pdf",
            "content_type": "Application/PDF; charset=binary",
            "total_size": 1024,
            "total_chunks": 1,
        },
    )
    assert response.status_code == 201

    from app.media.models import MediaUploadSession
    with app.app_context():
        session_row = MediaUploadSession.query.filter_by(
            public_id=response.get_json()["upload_id"]
        ).one()
        assert session_row.content_type == "application/pdf"


def test_chunk_upload_init_rejects_unlisted_content_type(
    app, authenticated_client, test_user
):
    """Chunked uploads reject types outside the module's allow-list."""
    with app.app_context():
        user_public_id = db.session.merge(test_user).public_id

    response = authenticated_client.post(
        "/api/media/upload/chunk/init",
        json={
            "module": "kyc",
            "entity_id": user_public_id,
            "filename": "payload.exe",
            "content_type": "application/x-msdownload",
            "total_size": 1024,
            "total_chunks": 1,
        },
    )
    assert response.status_code == 400
    assert "not allowed" in response.get_json()["error"].lower()


def test_chunk_upload_init_does_not_expose_quota_exception_details(
    authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.media.utils.quota_manager import QuotaManager

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id

    secret_detail = "INTERNAL_QUOTA_QUERY_DETAILS"

    def fail_quota(cls, user_id, file_size, module=None):
        raise ValueError(secret_detail)

    monkeypatch.setattr(QuotaManager, "enforce_quota", classmethod(fail_quota))
    response = authenticated_client.post(
        "/api/media/upload/chunk/init",
        json={
            "module": "kyc",
            "entity_id": owner_public_id,
            "filename": "identity.pdf",
            "content_type": "application/pdf",
            "total_size": 1024,
            "total_chunks": 1,
        },
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Storage quota exceeded."}
    assert secret_detail not in response.get_data(as_text=True)


def test_presigned_upload_does_not_expose_quota_exception_details(
    authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.media.utils.quota_manager import QuotaManager

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id

    secret_detail = "INTERNAL_PRESIGN_QUOTA_QUERY_DETAILS"

    def fail_quota(cls, user_id, file_size, module=None):
        raise ValueError(secret_detail)

    monkeypatch.setattr(QuotaManager, "enforce_quota", classmethod(fail_quota))
    response = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": owner_public_id,
            "filename": "identity.pdf",
            "content_type": "application/pdf",
            "total_size": 1024,
        },
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Storage quota exceeded."}
    assert secret_detail not in response.get_data(as_text=True)


def test_chunk_upload_completion_does_not_expose_validation_exception_details(
    authenticated_client, test_user, local_backend, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256
    from app.extensions import db
    from app.media.models import MediaUploadSession, MediaUploadChunk
    from app.media.service import MediaService

    backend, _ = local_backend
    chunk_payload = b"identity-evidence-content"

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        upload_id = str(uuid.uuid4())
        from app.media.storage.registry import get_active_storage_location
        upload_location = get_active_storage_location()
        upload_session = MediaUploadSession(
            public_id=upload_id,
            module="kyc",
            entity_id=owner.public_id,
            filename="identity.pdf",
            content_type="application/pdf",
            total_size=len(chunk_payload),
            total_chunks=1,
            uploaded_by=owner.id,
            status="uploading",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            storage_location_key=upload_location.location_key,
        )
        db.session.add(upload_session)
        db.session.flush()

        storage_key = f"chunks/{uuid.UUID(upload_id).hex}/0"
        backend.save(
            io.BytesIO(chunk_payload),
            storage_key,
            "application/pdf",
        )
        db.session.add(MediaUploadChunk(
            session_id=upload_session.id,
            chunk_index=0,
            storage_key=storage_key,
            file_size=len(chunk_payload),
            sha256_hash=sha256(chunk_payload).hexdigest(),
            storage_location_key=upload_location.location_key,
        ))
        db.session.commit()

    secret_detail = "INTERNAL_MEDIA_VALIDATION_PATH_DETAILS"

    def fail_upload(cls, **kwargs):
        raise ValueError(secret_detail)

    monkeypatch.setattr(MediaService, "upload_photo", classmethod(fail_upload))
    response = authenticated_client.post(
        f"/api/media/upload/chunk/{upload_id}/complete"
    )

    assert response.status_code == 400
    assert response.get_json() == {
        "error": "The uploaded file failed validation."
    }
    assert secret_detail not in response.get_data(as_text=True)
    with authenticated_client.application.app_context():
        refreshed = db.session.query(MediaUploadSession).filter_by(
            public_id=upload_id
        ).one()
        assert refreshed.status == "uploading"












def test_media_service_marks_public_module_upload_private_when_requested(
    app, test_user, monkeypatch
):
    """An internal private-item request changes both the row and the object-key ACL namespace."""
    import uuid
    from io import BytesIO
    from PIL import Image as PILImage
    from werkzeug.datastructures import FileStorage
    from app.extensions import db
    from app.media.service import MediaService
    from app.media.models import Media
    from app.media.validators import UploadValidator
    from app.media.processors.image import ImageProcessor
    from app.media.utils.content_moderator import ContentModerator
    from app.media.utils.perceptual_hash import PerceptualHasher
    from app.media.utils.quota_manager import QuotaManager
    from app.media.utils.virus_scanner import VirusScanner

    public_module = next(
        name for name, config in app.config["MEDIA_MODULE_CONFIG"].items()
        if config.get("is_public", False)
    )
    saved = []
    raw_url_requests = []

    class FakeStorage:
        def save(self, file_obj, storage_key, content_type):
            saved.append((storage_key, content_type))
            return f"/api/media/files/{storage_key}"

        def get_url(self, storage_key, expires_in=None):
            raw_url_requests.append((storage_key, expires_in))
            return f"https://signed.example.test/{storage_key}?expires={expires_in}"

    monkeypatch.setattr(
        "app.media.storage.registry.build_storage_backend",
        lambda _location: FakeStorage(),
    )
    monkeypatch.setattr(
        UploadValidator,
        "validate",
        classmethod(lambda _cls, *_args, **_kwargs: (True, None)),
    )
    monkeypatch.setattr(
        "app.media.validators.sniff_type",
        lambda _header: "image/png",
    )
    monkeypatch.setattr(
        VirusScanner,
        "scan",
        classmethod(lambda _cls, *_args, **_kwargs: (True, "")),
    )
    monkeypatch.setattr(
        ContentModerator,
        "moderate",
        classmethod(lambda _cls, *_args, **_kwargs: (True, "")),
    )
    monkeypatch.setattr(
        ImageProcessor,
        "compute_hash",
        classmethod(lambda _cls, *_args, **_kwargs: "a" * 64),
    )
    monkeypatch.setattr(
        ImageProcessor,
        "is_animated",
        classmethod(lambda _cls, *_args, **_kwargs: False),
    )
    monkeypatch.setattr(
        PerceptualHasher,
        "compute",
        classmethod(lambda _cls, *_args, **_kwargs: None),
    )
    monkeypatch.setattr(
        QuotaManager,
        "enforce_quota",
        classmethod(lambda _cls, *_args, **_kwargs: True),
    )

    # Generate a real, CRC-valid PNG. A signature-only test payload is
    # correctly rejected by the upload service's structural image verifier.
    png_buffer = BytesIO()
    PILImage.new("RGB", (1, 1), (255, 255, 255)).save(png_buffer, format="PNG")
    png = png_buffer.getvalue()
    uploaded = FileStorage(
        stream=BytesIO(png),
        filename="private-evidence.png",
        content_type="image/png",
        content_length=1,
    )

    with app.app_context():
        user = db.session.merge(test_user)
        from app.media.storage.registry import get_or_create_storage_location
        location = get_or_create_storage_location()
        existing_public_id = str(uuid.uuid4())
        existing_public = Media(
            public_id=existing_public_id,
            module=public_module,
            entity_id=user.public_id,
            uploaded_by=user.id,
            media_type="photo",
            storage_key=f"{public_module}/{user.public_id}/raw/previous-public.png",
            storage_backend=location.backend,
            storage_location_key=location.location_key,
            original_filename="previous-public.png",
            file_size=len(png),
            mime_type="image/png",
            sha256_hash="a" * 64,
            status="ready",
            urls={"original": f"/api/media/{existing_public_id}/original"},
            is_public=True,
        )
        db.session.add(existing_public)
        db.session.commit()

        result = MediaService.upload_photo(
            file=uploaded,
            module=public_module,
            entity_id=user.public_id,
            uploader_user_id=user.id,
            process_async=False,
            is_public=False,
        )
        media = Media.query.filter_by(public_id=result["media_id"]).one()

        assert media.public_id != existing_public_id
        assert media.is_public is False
        assert Media.query.filter_by(public_id=existing_public_id).one().is_public is True
        assert media.file_size == len(png)
        assert "/private/raw/" in media.storage_key
        assert saved[0][0] == media.storage_key
        assert raw_url_requests == []
        assert result["raw_url"] == f"/api/media/{media.public_id}/original"
        assert media.status == "ready"
        assert media.processing_completed_at is not None
        assert media.urls == {
            "original": f"/api/media/{media.public_id}/original"
        }
        assert result["status"] == "ready"
        assert result["processing_mode"] == "original_only"



def test_oci_storage_uses_bucket_policy_without_object_acls(app, monkeypatch):
    """OCI objects are private during direct upload; final ACL follows module policy."""
    from app.media.storage.oci import OCIStorageBackend

    class FakeOCIClient:
        def __init__(self):
            self.uploads = []
            self.presigned_posts = []
            self.presigned_puts = []
            self.copies = []

        def upload_fileobj(self, file_obj, bucket, key, ExtraArgs):
            self.uploads.append((bucket, key, ExtraArgs.copy()))

        def generate_presigned_post(self, **kwargs):
            self.presigned_posts.append(kwargs)
            return {"url": "https://object.example.test", "fields": kwargs["Fields"]}

        def generate_presigned_url(self, operation, Params, ExpiresIn):
            self.presigned_puts.append((operation, Params.copy(), ExpiresIn))
            return "https://object.example.test/presigned-put"

        def copy_object(self, **kwargs):
            self.copies.append(kwargs)

    client = FakeOCIClient()
    backend = OCIStorageBackend()
    monkeypatch.setattr(backend, "_get_client", lambda: client)

    with app.app_context():
        app.config["OCI_BUCKET_NAME"] = "test-bucket"
        app.config["OCI_ENDPOINT_URL"] = "https://object.example.test"
        app.config["CDN_BASE_URL"] = ""

        public_module = next(
            name for name, config in app.config["MEDIA_MODULE_CONFIG"].items()
            if config.get("is_public", False)
        )

        backend.save(
            io.BytesIO(b"private identity evidence"),
            f"kyc/{uuid.uuid4().hex}/raw/evidence.pdf",
            "application/pdf",
        )
        backend.save(
            io.BytesIO(b"public photo"),
            f"{public_module}/{uuid.uuid4().hex}/raw/photo.webp",
            "image/webp",
        )

        assert client.uploads[0][2] == {"ContentType": "application/pdf"}
        assert client.uploads[1][2] == {"ContentType": "image/webp"}
        private_item_key = (
            f"{public_module}/{uuid.uuid4().hex}/private/raw/private-evidence.pdf"
        )
        backend.save(
            io.BytesIO(b"individually private evidence"),
            private_item_key,
            "application/pdf",
        )
        assert client.uploads[2][2] == {"ContentType": "application/pdf"}

        staging_key = f"{public_module}/{uuid.uuid4().hex}/staging/scan-first.pdf"
        presigned = backend.create_presigned_upload(
            staging_key,
            "application/pdf",
            expected_size=1024,
            max_size=10 * 1024 * 1024,
        )
        assert presigned["method"] == "POST"
        assert "acl" not in {key.lower() for key in client.presigned_posts[0]["Fields"]}
        assert not any(
            isinstance(condition, dict)
            and any(key.lower() == "acl" for key in condition)
            for condition in client.presigned_posts[0]["Conditions"]
        )
        assert ["content-length-range", 1024, 1024] in client.presigned_posts[0]["Conditions"]

        # The final public URL is not granted until after a server-side copy
        # following a clean ClamAV verdict.
        final_key = f"{public_module}/{uuid.uuid4().hex}/raw/approved.pdf"
        backend.promote_upload(staging_key, final_key, "application/pdf")
        assert "ACL" not in client.copies[-1]
        assert client.copies[-1]["CopySource"]["Key"] == staging_key
        assert client.copies[-1]["Key"] == final_key

        private_item_final = (
            f"{public_module}/{uuid.uuid4().hex}/private/"
            f"{uuid.uuid4().hex}_approved.pdf"
        )
        backend.promote_upload(staging_key, private_item_final, "application/pdf")
        assert "ACL" not in client.copies[-1]

        private_staging = f"kyc/{uuid.uuid4().hex}/staging/private.pdf"
        private_final = f"kyc/{uuid.uuid4().hex}/raw/approved.pdf"
        backend.promote_upload(private_staging, private_final, "application/pdf")
        assert "ACL" not in client.copies[-1]


def test_oci_refuses_unbounded_put_fallback_when_secure_post_is_unavailable(app, monkeypatch):
    """Secure direct uploads fail closed rather than falling back to unconstrained PUT."""
    from app.media.storage.oci import OCIStorageBackend

    class FakeOCIClient:
        def generate_presigned_post(self, **_kwargs):
            raise NotImplementedError("POST signing unsupported")

    backend = OCIStorageBackend()
    monkeypatch.setattr(backend, "_get_client", lambda: FakeOCIClient())

    with app.app_context():
        app.config["OCI_BUCKET_NAME"] = "test-bucket"
        staging_key = f"kyc/{uuid.uuid4().hex}/staging/evidence.pdf"
        with pytest.raises(NotImplementedError, match="Secure size-bound presigned POST"):
            backend.create_presigned_upload(
                staging_key,
                "application/pdf",
                expected_size=1024,
                max_size=10 * 1024 * 1024,
            )


def test_oci_storage_reports_authoritative_object_metadata(app, monkeypatch):
    from app.media.storage.oci import OCIStorageBackend

    class FakeOCIClient:
        def head_object(self, **kwargs):
            assert kwargs["Bucket"] == "test-bucket"
            assert kwargs["Key"] == "kyc/private/staging/identity.pdf"
            return {
                "ContentLength": 2048,
                "ContentType": "application/pdf",
                "VersionId": "version-123",
                "ETag": '"etag-123"',
            }

    backend = OCIStorageBackend()
    monkeypatch.setattr(backend, "_get_client", lambda: FakeOCIClient())
    with app.app_context():
        app.config["OCI_BUCKET_NAME"] = "test-bucket"
        assert backend.get_metadata("kyc/private/staging/identity.pdf") == {
            "ContentLength": 2048,
            "ContentType": "application/pdf",
            "VersionId": "version-123",
            "ETag": '"etag-123"',
            "ChecksumSHA256": None,
        }


def test_private_media_file_in_public_module_is_not_publicly_served(
    app, client, local_backend, test_user, test_host
):
    """Per-item privacy is enforced for anonymous, unrelated and owner accounts."""
    from app.media.models import Media

    backend, _media_root = local_backend
    with app.app_context():
        owner = db.session.merge(test_user)
        uploader = db.session.merge(test_user)
        owner_public_id = owner.public_id
        public_module = next(
            name for name, config in app.config["MEDIA_MODULE_CONFIG"].items()
            if config.get("is_public", True) and name not in {"kyc", "accommodation"}
        )
        media_public_id = str(uuid.uuid4())
        media_hex = uuid.UUID(media_public_id).hex
        entity_hex = uuid.UUID(owner_public_id).hex
        storage_key = (
            f"{public_module}/{entity_hex}/private/raw/"
            "private-evidence.pdf"
        )
        variant_key = (
            f"{public_module}/{entity_hex}/private/"
            f"{media_hex}_original.pdf"
        )
        backend.save(io.BytesIO(b"private evidence"), storage_key, "application/pdf")
        backend.save(
            io.BytesIO(b"private processed evidence"),
            variant_key,
            "application/pdf",
        )
        media = Media(
            public_id=media_public_id,
            module=public_module,
            entity_id=owner_public_id,
            uploaded_by=uploader.id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            storage_location_key=backend.storage_location_key,
            original_filename="private-evidence.pdf",
            file_size=len(b"private evidence"),
            mime_type="application/pdf",
            status="ready",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()
        other_public_id = db.session.merge(test_host).public_id

    anonymous_response = client.get(f"/api/media/files/{storage_key}")
    assert anonymous_response.status_code == 404

    other_client = app.test_client()
    from tests.conftest import _login_client
    with other_client.session_transaction() as session:
        session["_user_id"] = other_public_id
        session["_fresh"] = True
    _login_client(other_client, test_host)
    other_response = other_client.get(f"/api/media/files/{storage_key}")
    assert other_response.status_code == 404

    owner_client = app.test_client()
    with owner_client.session_transaction() as session:
        session["_user_id"] = owner_public_id
        session["_fresh"] = True
    owner_response = owner_client.get(f"/api/media/files/{storage_key}")
    assert owner_response.status_code == 200
    assert owner_response.data == b"private evidence"
    assert owner_response.headers.get("Cache-Control") == "private, no-store"

    variant_response = owner_client.get(f"/api/media/files/{variant_key}")
    assert variant_response.status_code == 200
    assert variant_response.data == b"private processed evidence"
    assert variant_response.headers.get("Cache-Control") == "private, no-store"




def test_staff_uploader_cannot_read_kyc_evidence_from_generic_file_url(
    app, client, local_backend, test_user
):
    """Staff-uploaded KYC evidence stays behind the case-scoped evidence route."""
    from app.media.models import Media
    from app.identity.models.user import User, UserRole
    from app.identity.models.roles_permission import get_or_create_role
    import uuid

    backend, _media_root = local_backend
    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id
        storage_key = (
            f"kyc/{uuid.UUID(owner_public_id).hex}/raw/"
            "identity-evidence.pdf"
        )
        backend.save(
            io.BytesIO(b"%PDF-1.4\nprivate identity evidence\n%%EOF"),
            storage_key,
            "application/pdf",
        )
        media = Media(
            public_id=str(uuid.uuid4()),
            module="kyc",
            entity_id=owner_public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            storage_location_key=backend.storage_location_key,
            original_filename="identity-evidence.pdf",
            file_size=len(b"%PDF-1.4\nprivate identity evidence\n%%EOF"),
            mime_type="application/pdf",
            status="ready",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()

        # Create a compliance officer (not owner) as the staff uploader
        staff_uid = uuid.uuid4().hex[:8]
        staff = User(
            username=f"media_staff_{staff_uid}",
            email=f"media_staff_{staff_uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        staff.set_password("TestPass123!")
        db.session.add(staff)
        db.session.flush()

        compliance_role = get_or_create_role("compliance_officer", commit=False)
        db.session.add(UserRole(user_id=staff.id, role_id=compliance_role.id))
        db.session.flush()

        staff_public_id = staff.public_id

    staff_client = app.test_client()
    with staff_client.session_transaction() as session:
        session["_user_id"] = staff_public_id
        session["_fresh"] = True
    staff_response = staff_client.get(f"/api/media/files/{storage_key}")
    assert staff_response.status_code == 404

    owner_client = app.test_client()
    with owner_client.session_transaction() as session:
        session["_user_id"] = owner_public_id
        session["_fresh"] = True
    owner_response = owner_client.get(f"/api/media/files/{storage_key}")
    assert owner_response.status_code == 200
    assert owner_response.data.startswith(b"%PDF-1.4")


def test_private_media_status_does_not_disclose_urls_to_unrelated_users(
    app, client, test_user, test_host, monkeypatch
):
    """A public module's private media URL is not disclosed by its status endpoint."""
    from app.media.models import Media
    from tests.conftest import _login_client

    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id
        media = Media(
            public_id=str(uuid.uuid4()),
            module="user",
            entity_id=owner_public_id,
            uploaded_by=owner.id,
            media_type="photo",
            storage_key=f"user/{uuid.UUID(owner_public_id).hex}/raw/private.jpg",
            storage_backend="local",
            original_filename="private.jpg",
            file_size=10,
            mime_type="image/jpeg",
            status="ready",
            is_public=False,
            urls={"original": "https://private.example.test/private.jpg"},
        )
        db.session.add(media)
        db.session.commit()
        media_public_id = media.public_id

    _login_client(client, test_host)
    response = client.get(f"/api/media/status/{media_public_id}")
    assert response.status_code == 404

    _login_client(client, test_user)
    owner_response = client.get(f"/api/media/status/{media_public_id}")
    assert owner_response.status_code == 200
    stable_urls = {
        "original": f"/api/media/{media_public_id}/original"
    }
    assert owner_response.get_json()["urls"] == stable_urls
    assert "private.example.test" not in owner_response.get_data(as_text=True)

    owner_listing = client.get(
        f"/api/media/entity/user/{owner_public_id}"
    )
    assert owner_listing.status_code == 200
    assert owner_listing.get_json()[0]["urls"] == stable_urls
    assert "private.example.test" not in owner_listing.get_data(as_text=True)


def test_local_file_route_rejects_unknown_media_module(app, local_backend):
    """A namespace absent from MEDIA_MODULE_CONFIG cannot fall through as public."""
    backend, _media_root = local_backend
    storage_key = f"unregistered/{uuid.uuid4().hex}/raw/probe.txt"
    backend.save(
        io.BytesIO(b"must not be served"),
        storage_key,
        "text/plain",
    )

    response = app.test_client().get(f"/api/media/files/{storage_key}")
    assert response.status_code == 404


def test_local_file_route_path_boundary_rejects_parent_traversal(app):
    from app.media.routes import _safe_local_media_storage_key

    with app.app_context():
        assert _safe_local_media_storage_key("kyc/owner/raw/document.pdf") == (
            "kyc/owner/raw/document.pdf"
        )
        assert _safe_local_media_storage_key("../outside/secret.txt") is None
        assert _safe_local_media_storage_key("kyc/../../outside/secret.txt") is None
        assert _safe_local_media_storage_key("") is None


def test_generic_media_upload_does_not_expose_validation_exception_details(
    authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.media.service import MediaService

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id

    secret_detail = "INTERNAL_MEDIA_VALIDATION_AND_STORAGE_DETAILS"

    def fail_upload(cls, **kwargs):
        raise ValueError(secret_detail)

    monkeypatch.setattr(MediaService, "upload_photo", classmethod(fail_upload))
    response = authenticated_client.post(
        "/api/media/upload/kyc",
        data={
            "entity_id": owner_public_id,
            "file": (io.BytesIO(b"identity evidence"), "identity.pdf", "application/pdf"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid media upload details."}
    assert secret_detail not in response.get_data(as_text=True)


def test_youtube_media_submission_does_not_expose_validation_exception_details(
    authenticated_client, test_user, monkeypatch
):
    from app.extensions import db
    from app.media.service import MediaService

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id

    secret_detail = "INTERNAL_YOUTUBE_VALIDATION_DETAILS"

    def fail_submission(cls, **kwargs):
        raise ValueError(secret_detail)

    monkeypatch.setattr(MediaService, "submit_youtube_url", classmethod(fail_submission))
    response = authenticated_client.post(
        "/api/media/youtube/user",
        json={
            "entity_id": owner_public_id,
            "youtube_url": "https://www.youtube.com/watch?v=abcdefghijk",
        },
    )

    assert response.status_code == 400
    assert response.get_json() == {"error": "Invalid YouTube media details."}
    assert secret_detail not in response.get_data(as_text=True)

def test_unhandled_api_exception_does_not_expose_internal_path_details(
    app, monkeypatch
):
    """Unhandled API failures must not echo exception paths to callers."""
    secret_detail = f"/srv/afcon360/private/kyc/{uuid.uuid4().hex}.pdf"

    def raise_internal_error(media_public_id):
        raise RuntimeError(
            f"Unable to open private evidence at {secret_detail}"
        )

    # Reuse the already-registered media status route. Flask forbids adding
    # routes after the app has served its first request, which this shared
    # application fixture may already have done.
    assert "media.status" in app.view_functions
    monkeypatch.setitem(
        app.view_functions, "media.status", raise_internal_error
    )
    route_path = f"/api/media/status/{uuid.uuid4()}"

    response = app.test_client().get(route_path)

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "An unexpected server error occurred. Please try again."
    }
    assert secret_detail not in response.get_data(as_text=True)


def _create_presigned_kyc_media(
    app, user, *, uploader=None, file_size=23, mime_type="application/pdf"
):
    from app.media.models import Media

    with app.app_context():
        attached_user = db.session.merge(user)
        attached_uploader = (
            db.session.merge(uploader) if uploader is not None else attached_user
        )
        media = Media(
            public_id=str(uuid.uuid4()),
            module="kyc",
            entity_id=attached_user.public_id,
            uploaded_by=attached_uploader.id,
            media_type="document",
            storage_key=f"kyc/{uuid.UUID(attached_user.public_id).hex}/staging/evidence.pdf",
            storage_backend="s3",
            original_filename="evidence.pdf",
            file_size=file_size,
            mime_type=mime_type,
            status="uploading",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()
        return media.public_id, attached_user.id, attached_user.public_id


class _FakeObjectStorage:
    def __init__(
        self,
        payload=b"private evidence",
        content_type="application/pdf",
        version_id=None,
    ):
        self.payload = payload
        self.content_type = content_type
        self.version_id = version_id
        self.read_versions = []
        self.deleted = []
        self.promoted = []

    def exists(self, _key):
        return True

    def get_metadata(self, _key, version_id=None):
        if version_id is not None:
            assert version_id == self.version_id
        return {
            "ContentLength": len(self.payload),
            "ContentType": self.content_type,
            "VersionId": self.version_id,
        }

    def get_raw(self, _key, version_id=None):
        self.read_versions.append(version_id)
        return io.BytesIO(self.payload)

    def promote_upload(
        self, staging_key, final_key, content_type, source_version_id=None
    ):
        self.promoted.append(
            (staging_key, final_key, content_type, source_version_id)
        )
        return final_key

    def delete(self, key, version_id=None):
        self.deleted.append((key, version_id))
        return True






def test_kyc_presign_creates_private_staging_media_record(
    app, authenticated_client, test_user, monkeypatch
):
    """KYC direct uploads start private and use a non-public staging namespace."""
    from app.media.models import Media
    from app.media.utils.quota_manager import QuotaManager

    class PresignStorage:
        def create_presigned_upload(
            self, storage_key, content_type, expires_in=900,
            expected_size=None, max_size=None,
        ):
            assert expected_size == 1024
            assert max_size == app.config["MEDIA_MODULE_CONFIG"]["kyc"]["max_size"]
            return {
                "url": "https://object.example.test/presigned",
                "method": "POST",
                "fields": {"acl": "private"},
                "headers": {},
                "storage_key": storage_key,
                "content_type": content_type,
                "expires_in": expires_in,
            }

    monkeypatch.setattr(
        "app.media.storage.registry.build_storage_backend",
        lambda _location: PresignStorage(),
    )
    monkeypatch.setattr(
        QuotaManager,
        "enforce_quota",
        classmethod(lambda cls, *_args, **_kwargs: None),
    )

    with app.app_context():
        user_public_id = db.session.merge(test_user).public_id

    response = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": user_public_id,
            "filename": "identity-document.pdf",
            "content_type": "application/pdf",
            "total_size": 1024,
        },
    )

    assert response.status_code == 200
    body = response.get_json()
    assert "/staging/" in body["storage_key"]
    assert body["fields"]["acl"] == "private"
    with app.app_context():
        media = Media.query.filter_by(public_id=body["media_id"]).one()
        assert media.status == "uploading"
        assert media.is_public is False
        assert media.storage_key == body["storage_key"]


def test_presign_rejects_nonpositive_size_and_unapproved_content_type(
    app, authenticated_client, test_user
):
    """Direct uploads must stay within module MIME and positive-size policy."""
    with app.app_context():
        user_public_id = db.session.merge(test_user).public_id

    invalid_size = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": user_public_id,
            "filename": "identity-document.pdf",
            "content_type": "application/pdf",
            "total_size": 0,
        },
    )
    assert invalid_size.status_code == 400

    invalid_type = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": user_public_id,
            "filename": "identity-document.exe",
            "content_type": "application/x-msdownload",
            "total_size": 1024,
        },
    )
    assert invalid_type.status_code == 400



def test_local_file_route_never_serves_presigned_staging_keys(
    app, local_backend, test_user
):
    """A staged upload remains unavailable through the local file-serving route."""
    backend, _media_root = local_backend
    with app.app_context():
        user_public_id = db.session.merge(test_user).public_id
        public_module = next(
            name for name, config in app.config["MEDIA_MODULE_CONFIG"].items()
            if config.get("is_public", False)
        )
        staging_key = (
            f"{public_module}/{uuid.UUID(user_public_id).hex}/staging/"
            "unscanned-upload.pdf"
        )
        backend.save(io.BytesIO(b"unscanned"), staging_key, "application/pdf")

    response = app.test_client().get(f"/api/media/files/{staging_key}")
    assert response.status_code == 404


def test_presigned_upload_confirmation_is_limited_to_original_uploader(
    app, client, test_user, test_admin, monkeypatch
):
    """An entity owner who did not create the presigned upload cannot confirm it."""
    from tests.conftest import _login_client
    from app.media.utils import virus_scanner

    media_public_id, _user_id, _public_id = _create_presigned_kyc_media(
        app, test_user, uploader=test_admin
    )
    scanner_called = []
    monkeypatch.setattr(
        virus_scanner.VirusScanner,
        "scan",
        lambda *_args, **_kwargs: scanner_called.append(True) or (True, ""),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 403
    assert not scanner_called



def test_presigned_upload_rejects_actual_size_mismatch_before_scanning(
    app, client, test_user, monkeypatch
):
    payload = b"%PDF-1.4\nactual bytes\n%%EOF"
    declared_size = len(payload) + 1
    media_public_id, _user_id, user_public_id = _create_presigned_kyc_media(
        app, test_user, file_size=declared_size
    )
    backend = _FakeObjectStorage(payload)
    scanner_calls = []

    monkeypatch.setattr("app.media.storage.get_storage_backend_for_media", lambda _media: backend)
    monkeypatch.setattr(
        "app.media.utils.virus_scanner.VirusScanner.scan",
        lambda *_args, **_kwargs: scanner_calls.append(True) or (True, ""),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 400
    assert scanner_calls == []
    assert backend.promoted == []
    assert backend.deleted == [
        (f"kyc/{uuid.UUID(user_public_id).hex}/staging/evidence.pdf", None)
    ]


def test_presigned_upload_rejects_content_signature_mismatch_before_promotion(
    app, client, test_user, monkeypatch
):
    payload = b"not actually a PDF document"
    media_public_id, _user_id, user_public_id = _create_presigned_kyc_media(
        app, test_user, file_size=len(payload)
    )
    backend = _FakeObjectStorage(payload, content_type="application/pdf")
    queued = []

    monkeypatch.setattr("app.media.storage.get_storage_backend_for_media", lambda _media: backend)
    monkeypatch.setattr(
        "app.media.utils.virus_scanner.VirusScanner.scan",
        lambda *_args, **_kwargs: (True, ""),
    )
    from app.media import tasks as media_tasks
    monkeypatch.setattr(
        media_tasks.process_media_task,
        "delay",
        lambda media_id: queued.append(media_id),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 400
    assert not queued
    assert backend.promoted == []
    assert backend.deleted == [
        (f"kyc/{uuid.UUID(user_public_id).hex}/staging/evidence.pdf", None)
    ]


def test_presigned_upload_is_scanned_before_processing(
    app, client, test_user, monkeypatch
):
    """A direct-to-storage upload cannot enter processing before a clean ClamAV result."""
    from types import SimpleNamespace
    from app.media.models import Media
    from tests.conftest import _login_client
    from app.media.utils import virus_scanner
    from app.media import tasks as media_tasks

    from pypdf import PdfWriter
    from io import BytesIO

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    pdf_buffer = BytesIO()
    writer.write(pdf_buffer)
    payload = pdf_buffer.getvalue()

    media_public_id, _user_id, user_public_id = _create_presigned_kyc_media(
        app, test_user, file_size=len(payload)
    )
    backend = _FakeObjectStorage(
        payload, version_id="test-oci-version-42"
    )
    scanner_calls = []
    queued = []

    def scan_stream(stream, filename):
        scanner_calls.append((stream.read(), filename))
        return True, ""

    monkeypatch.setattr("app.media.storage.get_storage_backend_for_media", lambda _media: backend)
    monkeypatch.setattr(virus_scanner.VirusScanner, "scan", scan_stream)
    monkeypatch.setattr(
        media_tasks.process_media_task,
        "delay",
        lambda media_id: queued.append(media_id) or SimpleNamespace(id="task-clean"),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 202, response.get_json()
    assert scanner_calls == [(payload, "evidence.pdf")]
    assert len(queued) == 1
    staging_key = f"kyc/{uuid.UUID(user_public_id).hex}/staging/evidence.pdf"
    final_key = (
        f"kyc/{uuid.UUID(user_public_id).hex}/raw/"
        f"{uuid.UUID(media_public_id).hex}_evidence.pdf"
    )
    assert backend.promoted == [
        (staging_key, final_key, "application/pdf", "test-oci-version-42")
    ]
    assert backend.deleted == [(staging_key, "test-oci-version-42")]
    with app.app_context():
        media = Media.query.filter_by(public_id=media_public_id).one()
        assert media.status == "pending"
        assert media.storage_key == final_key
        assert media.storage_version_id == "test-oci-version-42"
        import hashlib
        assert media.sha256_hash == hashlib.sha256(payload).hexdigest()
        # Hash, malware scan, signature probe, bounded structural validation,
        # and post-promotion hash each read the pinned staged/final version.
        assert backend.read_versions == ["test-oci-version-42"] * 5


def test_presigned_upload_is_not_processed_when_clamav_is_unavailable(
    app, client, test_user, monkeypatch
):
    """A scanner outage leaves direct uploads unconfirmed and unprocessable."""
    from app.media.models import Media
    from tests.conftest import _login_client
    from app.media.utils import virus_scanner
    from app.media import tasks as media_tasks

    payload = b"%PDF-1.4\nprivate evidence\n%%EOF"
    media_public_id, _user_id, user_public_id = _create_presigned_kyc_media(
        app, test_user, file_size=len(payload)
    )
    backend = _FakeObjectStorage(payload)
    queued = []

    monkeypatch.setattr("app.media.storage.get_storage_backend_for_media", lambda _media: backend)
    monkeypatch.setattr(
        virus_scanner.VirusScanner,
        "scan",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("clamd unavailable")),
    )
    monkeypatch.setattr(
        media_tasks.process_media_task,
        "delay",
        lambda media_id: queued.append(media_id),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 503
    assert not queued
    assert backend.promoted == []
    assert backend.deleted == []
    with app.app_context():
        media = Media.query.filter_by(public_id=media_public_id).one()
        assert media.status == "uploading"
        assert media.processing_enqueued_at is None


def test_presigned_upload_rejects_and_removes_infected_object(
    app, client, test_user, monkeypatch
):
    """An infected pre-signed object is failed and deleted before processing."""
    from app.media.models import Media
    from tests.conftest import _login_client
    from app.media.utils import virus_scanner
    from app.media import tasks as media_tasks

    payload = b"%PDF-1.4\ninfected payload\n%%EOF"
    media_public_id, _user_id, user_public_id = _create_presigned_kyc_media(
        app, test_user, file_size=len(payload)
    )
    backend = _FakeObjectStorage(payload)
    queued = []

    monkeypatch.setattr("app.media.storage.get_storage_backend_for_media", lambda _media: backend)
    monkeypatch.setattr(
        virus_scanner.VirusScanner,
        "scan",
        lambda *_args, **_kwargs: (False, "Eicar-Test-Signature"),
    )
    monkeypatch.setattr(
        media_tasks.process_media_task,
        "delay",
        lambda media_id: queued.append(media_id),
    )
    _login_client(client, test_user)

    response = client.post(f"/api/media/confirm/{media_public_id}")

    assert response.status_code == 400
    assert not queued
    staging_key = f"kyc/{uuid.UUID(user_public_id).hex}/staging/evidence.pdf"
    assert backend.promoted == []
    assert backend.deleted == [(staging_key, None)]
    with app.app_context():
        media = Media.query.filter_by(public_id=media_public_id).one()
        assert media.status == "failed"
        assert media.error_message == "File rejected by security scanning."


def test_base_model_setattr_uses_declared_id_kinds_for_real_assignments(app):
    """The actual model setter accepts provider tokens but guards real identities."""
    from app.media.models import Media
    from app.utils.id_guard import IDGuard
    from app.utils.id_kinds import IDKind, id_kind_of
    import pytest

    with app.app_context():
        IDGuard.enable()
        assert id_kind_of(Media.__table__.columns["storage_version_id"]) == IDKind.EXTERNAL_STRING_ID
        assert id_kind_of(Media.__table__.columns["public_id"]) == IDKind.PUBLIC_ID

        media = Media()
        media.storage_version_id = "test-oci-version-42"
        media.entity_id = "opaque-module-entity-reference"
        media.storage_version_id = ""  # Empty external tokens remain strings, not UUIDs.
        assert media.storage_version_id == ""
        media.storage_version_id = "test-oci-version-42"
        assert media.storage_version_id == "test-oci-version-42"
        assert media.entity_id == "opaque-module-entity-reference"

        with pytest.raises(RuntimeError, match="Public ID is not a valid UUID"):
            media.public_id = "not-a-public-uuid"

        with pytest.raises(RuntimeError, match=r"Expected int \(BIGINT\)"):
            media.uploaded_by = "not-an-internal-foreign-key"

        # bool subclasses int in Python but must never pass as a BIGINT ID.
        with pytest.raises(RuntimeError, match=r"Expected int \(BIGINT\)"):
            media.uploaded_by = True

        with pytest.raises(RuntimeError, match=r"Expected int \(BIGINT\)"):
            IDGuard.check_internal_id(True, "BaseModel.__setattr__ regression")


def test_media_module_ownership_is_self_scoped_for_user_and_kyc(app, test_user):
    from app.extensions import db
    from app.media.routes import _can_manage_entity_media
    import uuid

    with app.app_context():
        user = db.session.merge(test_user)
        assert _can_manage_entity_media("user", user.public_id, user)
        assert _can_manage_entity_media("kyc", user.public_id, user)
        other_id = str(uuid.uuid4())
        assert not _can_manage_entity_media("user", other_id, user)
        assert not _can_manage_entity_media("kyc", other_id, user)


def test_events_media_uses_canonical_event_permission(app, monkeypatch):
    from types import SimpleNamespace
    from app.events.models import Event
    from app.events import permissions
    from app.media.routes import _can_manage_entity_media
    import uuid

    event_id = str(uuid.uuid4())
    event = SimpleNamespace(public_id=event_id, is_deleted=False)

    class Query:
        def filter_by(self, **kwargs):
            assert kwargs == {"public_id": event_id, "is_deleted": False}
            return self
        def first(self):
            return event

    with app.app_context():
        user = SimpleNamespace(id=991, is_authenticated=True)
        monkeypatch.setattr(Event, "query", Query())
        monkeypatch.setattr(
            permissions, "can_manage_event",
            lambda actor, row: (actor.id == 991, ""),
        )
        assert _can_manage_entity_media("events", event_id, user)
        monkeypatch.setattr(
            permissions, "can_manage_event",
            lambda actor, row: (False, "denied"),
        )
        assert not _can_manage_entity_media("events", event_id, user)


def test_transport_media_requires_real_user_vehicle_owner(app, monkeypatch):
    from types import SimpleNamespace
    from app.identity.models.user import User
    from app.transport.models import DriverProfile, Vehicle
    from app.auth import helpers
    from app.media.routes import _can_manage_entity_media
    import uuid

    owner_public_id = str(uuid.uuid4())
    owner = SimpleNamespace(id=501, public_id=owner_public_id, is_deleted=False)
    driver = SimpleNamespace(id=81, user_id=501, is_deleted=False)
    vehicle = SimpleNamespace(owner_type="driver", owner_id=81, is_deleted=False)

    class Query:
        def __init__(self, values):
            self.values = values
            self.filters = None
        def filter_by(self, **kwargs):
            self.filters = kwargs
            return self
        def first(self):
            return self.values.get(tuple(sorted(self.filters.items())))

    with app.app_context():
        monkeypatch.setattr(User, "query", Query({
            tuple(sorted({"public_id": owner_public_id, "is_deleted": False}.items())): owner
        }))
        monkeypatch.setattr(DriverProfile, "query", Query({
            tuple(sorted({"user_id": 501, "is_deleted": False}.items())): driver
        }))
        monkeypatch.setattr(Vehicle, "query", Query({
            tuple(sorted({"owner_type": "user", "owner_id": 501, "is_deleted": False}.items())): None,
            tuple(sorted({"owner_type": "driver", "owner_id": 81, "is_deleted": False}.items())): vehicle,
        }))
        monkeypatch.setattr(helpers, "has_global_role", lambda *_args: False)

        owner_actor = SimpleNamespace(id=501, is_authenticated=True)
        other_actor = SimpleNamespace(id=502, is_authenticated=True)
        assert _can_manage_entity_media("transport", owner_public_id, owner_actor)
        assert not _can_manage_entity_media("transport", owner_public_id, other_actor)


def test_transport_media_requires_organisation_fleet_and_transport_permission(
    app, monkeypatch
):
    from types import SimpleNamespace
    from app.identity.models.organisation import Organisation
    from app.identity.services.organization_permissions import OrganizationPermissionService
    from app.transport.models import OrganisationTransportProfile, Vehicle
    from app.auth import helpers
    from app.media.routes import _can_manage_entity_media
    import uuid

    org_public_id = str(uuid.uuid4())
    organisation = SimpleNamespace(
        id=701, org_id=org_public_id, is_deleted=False, is_active=True
    )
    profile = SimpleNamespace(organisation_id=701, is_deleted=False)
    vehicle = SimpleNamespace(owner_type="organisation", owner_id=701, is_deleted=False)

    class Query:
        def __init__(self, value):
            self.value = value
        def filter_by(self, **kwargs):
            return self
        def first(self):
            return self.value

    with app.app_context():
        monkeypatch.setattr(Organisation, "query", Query(organisation))
        monkeypatch.setattr(OrganisationTransportProfile, "query", Query(profile))
        monkeypatch.setattr(Vehicle, "query", Query(vehicle))
        monkeypatch.setattr(helpers, "has_global_role", lambda *_args: False)
        actor = SimpleNamespace(id=800, is_authenticated=True)
        monkeypatch.setattr(
            OrganizationPermissionService,
            "has_permission",
            staticmethod(lambda user, org, permission: (
                user.id == 800 and org.id == 701 and permission == "org.transport.manage"
            )),
        )
        assert _can_manage_entity_media("transport", org_public_id, actor)
        monkeypatch.setattr(
            OrganizationPermissionService,
            "has_permission",
            staticmethod(lambda *_args: False),
        )
        assert not _can_manage_entity_media("transport", org_public_id, actor)


def test_transport_media_fails_closed_without_vehicle_or_provider_profile(
    app, monkeypatch
):
    from types import SimpleNamespace
    from app.identity.models.organisation import Organisation
    from app.identity.models.user import User
    from app.transport.models import (
        DriverProfile,
        OrganisationTransportProfile,
        Vehicle,
    )
    from app.auth import helpers
    from app.media.routes import _can_manage_entity_media
    import uuid

    entity_id = str(uuid.uuid4())

    class Query:
        def filter_by(self, **kwargs):
            return self
        def first(self):
            return None

    with app.app_context():
        monkeypatch.setattr(User, "query", Query())
        monkeypatch.setattr(Organisation, "query", Query())
        monkeypatch.setattr(DriverProfile, "query", Query())
        monkeypatch.setattr(OrganisationTransportProfile, "query", Query())
        monkeypatch.setattr(Vehicle, "query", Query())
        monkeypatch.setattr(helpers, "has_global_role", lambda *_args: False)
        actor = SimpleNamespace(id=900, is_authenticated=True)
        assert not _can_manage_entity_media("transport", entity_id, actor)


def test_transport_media_is_not_public_without_vehicle_public_identity(app):
    from types import SimpleNamespace
    from app.media.routes import _media_record_is_public

    media = SimpleNamespace(
        module="transport",
        entity_id="11111111-1111-4111-8111-111111111111",
        is_public=True,
    )
    with app.app_context():
        assert _media_record_is_public(media) is False




def test_tourism_and_unknown_media_modules_fail_closed(app):
    from types import SimpleNamespace
    from app.media.routes import _can_manage_entity_media, _media_record_is_public

    admin = SimpleNamespace(
        id=900,
        is_authenticated=True,
        public_id="11111111-1111-4111-8111-111111111111",
    )
    with app.app_context():
        assert not _can_manage_entity_media("tourism", admin.public_id, admin)
        assert not _can_manage_entity_media("unregistered-module", admin.public_id, admin)
        tourism_media = SimpleNamespace(
            module="tourism",
            entity_id=admin.public_id,
            is_public=True,
        )
        assert _media_record_is_public(tourism_media) is False
        assert app.config["MEDIA_MODULE_CONFIG"]["tourism"]["is_public"] is False


def test_historical_uploader_does_not_retain_private_media_access(app, monkeypatch):
    from types import SimpleNamespace
    import app.media.routes as media_routes

    actor = SimpleNamespace(id=77, is_authenticated=True)
    media = SimpleNamespace(
        module="events",
        entity_id="11111111-1111-4111-8111-111111111111",
        uploaded_by=77,
        is_public=False,
    )
    monkeypatch.setattr(media_routes, "current_user", actor)
    monkeypatch.setattr(media_routes, "_media_record_is_public", lambda _media: False)
    monkeypatch.setattr(media_routes, "_can_manage_entity_media", lambda *_args: False)
    with app.app_context():
        assert media_routes._media_record_can_be_read(media) is False


def test_global_media_operations_require_platform_admin(app, monkeypatch):
    from types import SimpleNamespace
    from app.auth import helpers
    from app.media.routes import _is_platform_media_admin

    user = SimpleNamespace(is_authenticated=True, id=10)
    monkeypatch.setattr(
        helpers, "has_global_role",
        lambda actor, *roles: actor.id == 10 and "admin" in roles,
    )
    with app.app_context():
        assert _is_platform_media_admin(user)
        monkeypatch.setattr(helpers, "has_global_role", lambda *_args: False)
        assert not _is_platform_media_admin(user)
        assert not _is_platform_media_admin(SimpleNamespace(is_authenticated=False))



def test_organisation_kyb_internal_media_reference_is_submitter_owned(app, test_user):
    """A member cannot attach another account's private KYC media as KYB evidence."""
    from types import SimpleNamespace
    from app.extensions import db
    from app.identity.models.user import User
    from app.kyc.routes import _validate_organisation_kyb_media_reference
    from app.media.models import Media
    import pytest
    import uuid

    with app.app_context():
        user = db.session.merge(test_user)
        media_public_id = str(uuid.uuid4())
        media = Media(
            public_id=media_public_id,
            module="kyc",
            entity_id=str(user.public_id),
            uploaded_by=user.id,
            media_type="document",
            storage_key=f"kyc/{uuid.UUID(str(user.public_id)).hex}/raw/kyb-proof.pdf",
            original_filename="kyb-proof.pdf",
            file_size=32,
            mime_type="application/pdf",
            sha256_hash="a" * 64,
            status="pending",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()
        reference = f"/api/media/{media_public_id}/original"

        assert _validate_organisation_kyb_media_reference(reference, user) == reference
        unrelated_account = SimpleNamespace(
            id=user.id + 100000,
            public_id=str(uuid.uuid4()),
        )
        with pytest.raises(ValueError, match="must belong to the account submitting"):
            _validate_organisation_kyb_media_reference(reference, unrelated_account)


def test_organisation_kyb_media_download_requires_uploader_org_membership(app, monkeypatch):
    """Compliance downloads cannot follow a KYB pointer to another tenant's media."""
    from types import SimpleNamespace
    from app.identity.models.organisation_member import OrganisationMember
    from app.identity.models.user import User
    from app.admin.compliance import routes as compliance_routes

    uploader = SimpleNamespace(id=301, public_id="11111111-1111-4111-8111-111111111111")
    organisation = SimpleNamespace(id=901)
    media = SimpleNamespace(uploaded_by=uploader.id, entity_id=uploader.public_id)

    class Query:
        """Small query double that honours the filter predicates used by the route."""

        def __init__(self, value):
            self.value = value
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters.update(kwargs)
            return self

        def first(self):
            if self.value is None:
                return None
            if any(getattr(self.value, key, None) != expected for key, expected in self.filters.items()):
                return None
            return self.value

    with app.app_context():
        user_query = Query(uploader)
        monkeypatch.setattr(User, "query", user_query)
        monkeypatch.setattr(OrganisationMember, "query", Query(None))
        assert not compliance_routes._kyb_media_belongs_to_organisation(media, organisation)
        assert user_query.filters == {
            "id": uploader.id,
            "public_id": uploader.public_id,
        }

        membership = SimpleNamespace(
            user_id=uploader.id,
            organisation_id=organisation.id,
        )
        membership_query = Query(membership)
        monkeypatch.setattr(OrganisationMember, "query", membership_query)
        assert compliance_routes._kyb_media_belongs_to_organisation(media, organisation)
        assert membership_query.filters == {
            "user_id": uploader.id,
            "organisation_id": organisation.id,
        }

        mismatched_media = SimpleNamespace(
            uploaded_by=uploader.id,
            entity_id="other-public-id",
        )
        assert not compliance_routes._kyb_media_belongs_to_organisation(
            mismatched_media, organisation
        )

def test_private_transport_documents_are_driver_and_transport_admin_scoped(
    app, test_user, monkeypatch
):
    from types import SimpleNamespace
    from app.auth import helpers
    from app.media.routes import _can_manage_entity_media, _media_record_is_public
    from app.transport.models import DriverProfile

    class DriverQuery:
        def filter_by(self, **_kwargs):
            return self

        def first(self):
            return SimpleNamespace(id=901)

    monkeypatch.setattr(DriverProfile, "query", DriverQuery())
    monkeypatch.setattr(helpers, "has_global_role", lambda *_args: False)

    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = str(owner.public_id)
        assert _can_manage_entity_media(
            "transport_documents", owner_public_id, owner
        )

        stranger = SimpleNamespace(
            is_authenticated=True,
            id=owner.id + 100000,
            public_id="22222222-2222-4222-8222-222222222222",
        )
        assert not _can_manage_entity_media(
            "transport_documents", owner_public_id, stranger
        )

        media = SimpleNamespace(
            module="transport_documents",
            entity_id=owner_public_id,
            is_public=False,
            media_type="document",
        )
        assert not _media_record_is_public(media)
        db.session.rollback()


def test_private_accommodation_documents_use_property_owner_permission(
    app, test_user, monkeypatch
):
    from types import SimpleNamespace
    from app.accommodation.models.property import Property
    from app.accommodation.services.identity_service import AccommodationIdentityService
    from app.media.routes import _can_manage_entity_media, _media_record_is_public

    with app.app_context():
        owner = db.session.merge(test_user)
        property_row = SimpleNamespace(
            public_id="33333333-3333-4333-8333-333333333333",
            owner_user_id=owner.id,
            owner_org_id=None,
            is_deleted=False,
        )

        class Query:
            def filter(self, *_args, **_kwargs):
                return self

            def first(self):
                return property_row

        monkeypatch.setattr(db.session, "query", lambda _model: Query())
        monkeypatch.setattr(
            AccommodationIdentityService,
            "can_manage_property",
            staticmethod(lambda user, owner_user_id, _owner_org_id: user.id == owner_user_id),
        )

        assert _can_manage_entity_media(
            "accommodation_documents", property_row.public_id, owner
        )
        stranger = SimpleNamespace(is_authenticated=True, id=owner.id + 100000)
        assert not _can_manage_entity_media(
            "accommodation_documents", property_row.public_id, stranger
        )
        media = SimpleNamespace(
            module="accommodation_documents",
            entity_id=property_row.public_id,
            is_public=False,
            media_type="document",
        )
        assert not _media_record_is_public(media)


def test_oci_native_presign_fails_closed_without_reserving_media_record(
    app, authenticated_client, test_user, monkeypatch
):
    """Native OCI refuses unbounded PAR PUT and the route reserves no Media row."""
    from types import SimpleNamespace

    from app.media.models import Media
    from app.media.storage.oci_native import OCIInstancePrincipalBackend
    from app.media.utils.quota_manager import QuotaManager

    with app.app_context():
        user = db.session.merge(test_user)
        user_public_id = str(user.public_id)
        uploader_id = user.id
        filename = f"oci-native-no-presign-{uuid.uuid4().hex}.pdf"
        before_ids = {
            row.public_id
            for row in Media.query.filter_by(
                module="kyc",
                entity_id=user_public_id,
                uploaded_by=uploader_id,
            ).all()
        }

    location = SimpleNamespace(
        location_key="oci-native-presign-test",
        backend="oci",
        oci_namespace="test-namespace",
        oci_bucket="private-test-bucket",
        oci_endpoint="https://object.example.test",
        oci_region="eu-frankfurt-1",
        cdn_base_url=None,
        credentials_profile="instance-principal",
    )
    backend = OCIInstancePrincipalBackend(storage_location=location)
    monkeypatch.setattr(
        "app.media.storage.get_active_storage_backend",
        lambda: (backend, location),
    )
    monkeypatch.setattr(
        QuotaManager,
        "enforce_quota",
        classmethod(lambda cls, *_args, **_kwargs: None),
    )

    response = authenticated_client.post(
        "/api/media/presign/kyc",
        json={
            "entity_id": user_public_id,
            "filename": filename,
            "content_type": "application/pdf",
            "total_size": 1024,
        },
    )

    assert response.status_code == 501
    with app.app_context():
        after_ids = {
            row.public_id
            for row in Media.query.filter_by(
                module="kyc",
                entity_id=user_public_id,
                uploaded_by=uploader_id,
            ).all()
        }
    assert after_ids == before_ids



def test_chunk_upload_reads_no_more_than_declared_chunk_size(
    authenticated_client, test_user
):
    """A tiny session cannot force the server to buffer a huge chunk."""
    from datetime import datetime, timedelta, timezone
    from io import BytesIO
    from app.extensions import db
    from app.media.models import MediaUploadSession
    from app.media.storage.registry import get_active_storage_location

    with authenticated_client.application.app_context():
        owner = db.session.merge(test_user)
        upload_id = str(uuid.uuid4())
        session_row = MediaUploadSession(
            public_id=upload_id,
            module="kyc",
            entity_id=owner.public_id,
            filename="identity.pdf",
            content_type="application/pdf",
            total_size=10,
            total_chunks=2,
            uploaded_by=owner.id,
            status="uploading",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            storage_location_key=get_active_storage_location().location_key,
        )
        db.session.add(session_row)
        db.session.flush()
        session_id = session_row.id
        db.session.commit()

    response = authenticated_client.put(
        f"/api/media/upload/chunk/{upload_id}",
        data={
            "chunk_index": "0",
            "chunk": (BytesIO(b"A" * 6), "chunk.bin"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "authorized chunk size" in response.get_json()["error"].lower()

    with authenticated_client.application.app_context():
        from app.media.models import MediaUploadChunk
        assert db.session.query(MediaUploadChunk).filter_by(
            session_id=session_id
        ).count() == 0
