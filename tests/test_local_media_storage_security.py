"""Security contracts for filesystem-backed media storage."""

import io
import uuid

import pytest

from app.media.storage.local import LocalStorageBackend
from tests.conftest import _login_client


@pytest.fixture
def local_backend(app, tmp_path):
    with app.app_context():
        media_root = tmp_path / "media"
        app.config.update(
            MEDIA_LOCAL_PATH=str(media_root),
            MEDIA_LOCAL_URL_PREFIX="/api/media/files",
            STORAGE_TYPE="local",
        )
        yield LocalStorageBackend(), media_root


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
    local_backend, client, test_user
):
    backend, _ = local_backend
    from app.extensions import db
    from app.identity.models.user import User

    with client.application.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = owner.public_id
        other_user = User(
            username=f"media_other_{uuid.uuid4().hex[:8]}",
            email=f"media_other_{uuid.uuid4().hex[:8]}@test.example.com",
            is_active=True,
        )
        other_user.set_password("TestPass123!")
        db.session.add(other_user)
        db.session.commit()

    storage_key = (
        f"kyc/{uuid.UUID(owner_public_id).hex}/raw/private-identity-document.pdf"
    )
    backend.save(
        io.BytesIO(b"private identity evidence"),
        storage_key,
        "application/pdf",
    )
    url = f"/api/media/files/{storage_key}"

    # Anonymous and unrelated authenticated accounts cannot use the generic
    # local file route to bypass the case-scoped KYC evidence viewer.
    assert client.get(url).status_code == 404
    _login_client(client, other_user)
    assert client.get(url).status_code == 404

    _login_client(client, test_user)
    response = client.get(url)
    assert response.status_code == 200
    assert response.data == b"private identity evidence"
    assert "no-store" in response.headers.get("Cache-Control", "")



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
