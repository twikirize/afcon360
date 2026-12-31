"""Storage-location portability contracts for the unified media service."""

from io import BytesIO
from types import SimpleNamespace

import pytest

from app.extensions import db
from app.media.models import Media, MediaStorageLocation
from app.media.storage import get_storage_backend_for_media


class MemoryBackend:
    """Independent fake object store used to prove per-record location routing."""

    def __init__(self, label):
        self.label = label
        self.objects = {}

    def save(self, file_obj, storage_key, content_type):
        self.objects[storage_key] = file_obj.read()
        return f"memory://{self.label}/{storage_key}"

    def get_raw(self, storage_key):
        return BytesIO(self.objects[storage_key])

    def get_url(self, storage_key, expires_in=None):
        return f"memory://{self.label}/{storage_key}" + (
            f"?expires={expires_in}" if expires_in else ""
        )

    def delete(self, storage_key):
        self.objects.pop(storage_key, None)
        return True


def _location(location_key, backend):
    return MediaStorageLocation(
        location_key=location_key,
        backend=backend,
        local_root=None,
        local_url_prefix=None,
        oci_namespace="test-namespace" if backend == "oci" else None,
        oci_bucket=f"{location_key}-bucket" if backend == "oci" else None,
        oci_endpoint="https://object.test" if backend == "oci" else None,
        oci_region="us-ashburn-1" if backend == "oci" else None,
        cdn_base_url=None,
        credentials_profile="default" if backend == "oci" else None,
        is_legacy=False,
    )


def test_media_read_uses_recorded_location_after_active_backend_switch(
    app, monkeypatch
):
    from app.media.storage import registry

    local = MemoryBackend("local-old")
    oci = MemoryBackend("oci-old")
    backends = {"local-old": local, "oci-old": oci}

    with app.app_context():
        db.session.add_all([
            _location("local-old", "local"),
            _location("oci-old", "oci"),
        ])
        db.session.commit()
        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda location: backends[location.location_key],
        )
        media = SimpleNamespace(
            public_id="stable-media-public-id",
            storage_backend="oci",
            storage_location_key="oci-old",
            storage_key="events/entity/raw/original.jpg",
        )

        app.config["STORAGE_TYPE"] = "local"
        assert get_storage_backend_for_media(media) is oci
        oci.save(BytesIO(b"original OCI bytes"), media.storage_key, "image/jpeg")

        # Changing the write destination cannot redirect an existing media row.
        app.config["STORAGE_TYPE"] = "oci"
        assert get_storage_backend_for_media(media) is oci
        assert get_storage_backend_for_media(media).get_raw(
            media.storage_key
        ).read() == b"original OCI bytes"

        local_media = SimpleNamespace(
            public_id="another-stable-media-id",
            storage_backend="local",
            storage_location_key="local-old",
            storage_key="accommodation/entity/raw/property.jpg",
        )
        local.save(BytesIO(b"original local bytes"), local_media.storage_key, "image/jpeg")
        assert get_storage_backend_for_media(local_media) is local
        assert get_storage_backend_for_media(local_media).get_raw(
            local_media.storage_key
        ).read() == b"original local bytes"


def test_original_url_uses_recorded_location_not_stale_url_json(app, monkeypatch):
    from app.media.service import MediaService
    from app.media.storage import registry

    old_location_backend = MemoryBackend("historical-location")
    with app.app_context():
        db.session.add(_location("historical-url-location", "local"))
        db.session.commit()
        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda _location: old_location_backend,
        )
        media = SimpleNamespace(
            public_id="stable-url-media-id",
            storage_backend="local",
            storage_location_key="historical-url-location",
            storage_key="users/user-public-id/raw/photo.jpg",
            is_public=True,
            urls={"original": "https://obsolete-endpoint.example/old-bucket/photo.jpg"},
        )
        app.config["STORAGE_TYPE"] = "oci"

        assert MediaService.get_original_url(media) == (
            "/api/media/stable-url-media-id/original"
        )


def test_private_original_url_is_freshly_signed_from_recorded_location(
    app, monkeypatch
):
    from app.media.service import MediaService
    from app.media.storage import registry

    historical_backend = MemoryBackend("private-historical-location")
    with app.app_context():
        db.session.add(_location("private-url-location", "oci"))
        db.session.commit()
        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda _location: historical_backend,
        )
        media = SimpleNamespace(
            public_id="private-stable-url-id",
            storage_backend="oci",
            storage_location_key="private-url-location",
            storage_key="kyc/user-public-id/private/raw/document.pdf",
            is_public=False,
            urls={"original": "https://expired-signature.example/document.pdf"},
        )

        assert MediaService.get_original_url(media) == (
            "/api/media/private-stable-url-id/original"
        )


def test_unknown_storage_location_fails_closed_instead_of_using_active_backend(app):
    with app.app_context():
        media = SimpleNamespace(
            storage_backend="local",
            storage_location_key="location-that-does-not-exist",
        )
        with pytest.raises(LookupError, match="not registered"):
            get_storage_backend_for_media(media)


def test_media_without_location_fails_closed_until_verified_backfill(app):
    with app.app_context():
        app.config.update(
            STORAGE_TYPE="oci",
            OCI_BUCKET_NAME="current-bucket",
            OCI_ENDPOINT_URL="https://object.current.test",
            OCI_REGION="us-ashburn-1",
        )
        media = SimpleNamespace(
            public_id="historic-media-without-location",
            storage_backend="oci",
            storage_location_key=None,
        )
        with pytest.raises(LookupError, match="verified historical location"):
            get_storage_backend_for_media(media)


def test_legacy_media_can_be_backfilled_by_permanent_media_public_id(
    app, test_user, monkeypatch, tmp_path
):
    from app.media.storage import registry

    backend = MemoryBackend("verified-old-local")
    with app.app_context():
        owner = db.session.merge(test_user)
        location = registry.register_storage_location(
            backend="local",
            location_key="verified-old-local",
            local_root=str(tmp_path / "historical-local-root"),
            local_url_prefix="/api/media/files",
            is_legacy=True,
        )
        media = Media(
            public_id="4fef7ab1-e1ad-4db0-9c08-1d891ec9b78a",
            module="events",
            entity_id="11111111-1111-4111-8111-111111111111",
            uploaded_by=owner.id,
            media_type="photo",
            storage_key="events/entity/raw/original.jpg",
            storage_backend="local",
            storage_location_key=None,
            original_filename="original.jpg",
            file_size=8,
            mime_type="image/jpeg",
            status="ready",
            urls={},
            is_public=True,
        )
        db.session.add(media)
        db.session.commit()

        summary = registry.backfill_legacy_storage_locations(
            media_location_by_public_id={
                media.public_id: location.location_key
            }
        )
        assert summary["media"] == 1
        assert media.storage_location_key == location.location_key

        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda resolved: backend,
        )
        backend.save(
            BytesIO(b"verified original"),
            media.storage_key,
            media.mime_type,
        )
        assert get_storage_backend_for_media(media) is backend
        assert get_storage_backend_for_media(media).get_raw(
            media.storage_key
        ).read() == b"verified original"


def test_legacy_upload_session_and_chunk_can_map_to_distinct_locations(
    app, test_user
):
    from datetime import datetime, timedelta, timezone

    from app.media.models import MediaUploadSession, MediaUploadChunk
    from app.media.storage.registry import backfill_legacy_storage_locations

    with app.app_context():
        owner = db.session.merge(test_user)
        session_location = _location("legacy-session-location", "local")
        chunk_location = _location("legacy-chunk-location", "oci")
        db.session.add_all([session_location, chunk_location])
        db.session.flush()

        session = MediaUploadSession(
            public_id="d8b43fd7-2c15-4d2d-a0a2-cb2f68ea4a22",
            module="events",
            entity_id="11111111-1111-4111-8111-111111111111",
            filename="event-photo.jpg",
            content_type="image/jpeg",
            total_size=12,
            total_chunks=1,
            uploaded_by=owner.id,
            status="uploading",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.session.add(session)
        db.session.flush()
        chunk = MediaUploadChunk(
            session_id=session.id,
            chunk_index=0,
            storage_key="chunks/legacy-session/0",
            file_size=12,
            sha256_hash="a" * 64,
        )
        db.session.add(chunk)
        db.session.commit()

        summary = backfill_legacy_storage_locations(
            upload_session_location_by_public_id={
                session.public_id: session_location.location_key
            },
            chunk_location_by_id={chunk.id: chunk_location.location_key},
        )

        assert summary["sessions"] == 1
        assert summary["chunks"] == 1
        assert session.storage_location_key == session_location.location_key
        assert chunk.storage_location_key == chunk_location.location_key


def test_media_backend_must_match_registered_location(app):
    with app.app_context():
        db.session.add(_location("mismatched-location", "oci"))
        db.session.commit()
        media = SimpleNamespace(
            public_id="backend-mismatch-media",
            storage_backend="local",
            storage_location_key="mismatched-location",
        )
        with pytest.raises(RuntimeError, match="records backend"):
            get_storage_backend_for_media(media)


def test_new_local_location_identity_changes_when_physical_root_changes(
    app, tmp_path
):
    from app.media.storage.registry import get_active_storage_location

    with app.app_context():
        app.config.update(STORAGE_TYPE="local", MEDIA_STORAGE_LOCATION_ID=None)
        app.config["MEDIA_LOCAL_PATH"] = str(tmp_path / "root-one")
        first = get_active_storage_location()
        first_key = first.location_key
        db.session.flush()

        app.config["MEDIA_LOCAL_PATH"] = str(tmp_path / "root-two")
        second = get_active_storage_location()
        assert second.location_key != first_key
        assert second.local_root == str((tmp_path / "root-two").resolve())
        db.session.rollback()


def test_oci_bucket_change_registers_new_location_and_keeps_old_readable(
    app, monkeypatch
):
    from app.media.storage import registry
    from app.media.storage.registry import (
        get_active_storage_location,
        get_storage_location,
    )

    old_bucket = MemoryBackend("oci-bucket-before-change")
    new_bucket = MemoryBackend("oci-bucket-after-change")

    with app.app_context():
        app.config.update(
            STORAGE_TYPE="oci",
            MEDIA_STORAGE_LOCATION_ID=None,
            OCI_NAMESPACE="test-namespace",
            OCI_BUCKET_NAME="pamoja-media-before-change",
            OCI_ENDPOINT_URL="https://object-storage.old.test",
            OCI_REGION="eu-frankfurt-1",
            CDN_BASE_URL=None,
            MEDIA_STORAGE_CREDENTIAL_PROFILE="test-profile",
        )
        old_location = get_active_storage_location()
        db.session.commit()

        app.config["OCI_BUCKET_NAME"] = "pamoja-media-after-change"
        new_location = get_active_storage_location()
        db.session.commit()

        assert old_location.location_key != new_location.location_key
        assert old_location.oci_bucket == "pamoja-media-before-change"
        assert new_location.oci_bucket == "pamoja-media-after-change"
        assert get_storage_location(old_location.location_key).oci_bucket == (
            "pamoja-media-before-change"
        )

        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda location: (
                old_bucket
                if location.location_key == old_location.location_key
                else new_bucket
            ),
        )
        old_media = SimpleNamespace(
            public_id="asset-uploaded-before-bucket-switch",
            storage_backend="oci",
            storage_location_key=old_location.location_key,
            storage_key="events/event-public-id/raw/original.jpg",
        )
        old_bucket.save(
            BytesIO(b"original bytes in old bucket"),
            old_media.storage_key,
            "image/jpeg",
        )

        # The active write destination is now the new bucket, but old media
        # keeps resolving to the old immutable bucket identity.
        assert get_storage_backend_for_media(old_media) is old_bucket
        assert get_storage_backend_for_media(old_media).get_raw(
            old_media.storage_key
        ).read() == b"original bytes in old bucket"


def test_gallery_delete_soft_deletes_without_purging_retained_original(
    app, test_user, monkeypatch
):
    from app.media.service import MediaService
    from app.media.storage import registry

    stored = MemoryBackend("retained")
    with app.app_context():
        owner = db.session.merge(test_user)
        location = _location("retained-local", "local")
        db.session.add(location)
        db.session.flush()
        media = Media(
            public_id="b99f4c90-f3ce-4a7e-9f6a-2a29ce76b0b4",
            module="accommodation",
            entity_id="11111111-1111-4111-8111-111111111111",
            uploaded_by=owner.id,
            media_type="photo",
            storage_key="accommodation/entity/raw/photo.jpg",
            storage_backend="local",
            storage_location_key=location.location_key,
            original_filename="photo.jpg",
            file_size=8,
            mime_type="image/jpeg",
            status="ready",
            urls={},
            is_public=True,
        )
        db.session.add(media)
        db.session.commit()
        stored.save(BytesIO(b"retained"), media.storage_key, media.mime_type)
        monkeypatch.setattr(
            registry,
            "build_storage_backend",
            lambda resolved: stored,
        )

        assert MediaService.delete(media.public_id, owner.id) is True
        db.session.refresh(media)
        assert media.is_deleted is True
        assert media.storage_key == "accommodation/entity/raw/photo.jpg"
        assert media.storage_location_key == location.location_key
        assert stored.get_raw(media.storage_key).read() == b"retained"
        assert MediaService.get_original_url(media) is None


def test_media_id_original_and_download_routes_resolve_private_recorded_location(
    app, authenticated_client, test_user, tmp_path
):
    """Stable media IDs proxy the recorded original only after owner authorization."""
    import uuid

    from app.media.models import Media
    from app.media.storage.local import LocalStorageBackend
    from app.media.storage.registry import register_storage_location

    payload = b"%PDF-1.4\nstable private media original\n%%EOF"
    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = str(owner.public_id)
        media_public_id = str(uuid.uuid4())
        location = register_storage_location(
            backend="local",
            location_key=f"media-id-route-{uuid.uuid4().hex[:16]}",
            local_root=str(tmp_path / "media-id-route"),
            local_url_prefix="/api/media/files",
        )
        backend = LocalStorageBackend(
            base_path=location.local_root,
            url_prefix=location.local_url_prefix,
        )
        storage_key = (
            f"kyc/{uuid.UUID(owner_public_id).hex}/raw/"
            f"{uuid.UUID(media_public_id).hex}_evidence.pdf"
        )
        backend.save(
            BytesIO(payload),
            storage_key,
            "application/pdf",
        )
        media = Media(
            public_id=media_public_id,
            module="kyc",
            entity_id=owner_public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            storage_location_key=location.location_key,
            original_filename="evidence.pdf",
            file_size=len(payload),
            mime_type="application/pdf",
            status="ready",
            urls={},
            is_public=False,
        )
        db.session.add(media)
        db.session.commit()

    anonymous = app.test_client()
    assert anonymous.get(
        f"/api/media/{media_public_id}/original"
    ).status_code == 404

    original = authenticated_client.get(
        f"/api/media/{media_public_id}/original"
    )
    assert original.status_code == 200
    assert original.data == payload
    assert "no-store" in original.headers.get("Cache-Control", "")

    download = authenticated_client.get(
        f"/api/media/{media_public_id}/download"
    )
    assert download.status_code == 200
    assert download.data == payload
    assert "attachment" in download.headers.get("Content-Disposition", "")


def test_kyb_media_reference_resolves_only_active_kyc_media_rows(app, test_user):
    """Compliance link generation never treats external URLs as Media identities."""
    import uuid

    from app.admin.compliance.routes import _kyb_document_media_public_id

    with app.app_context():
        owner = db.session.merge(test_user)
        public_id = str(uuid.uuid4())
        storage_key = (
            f"kyc/{uuid.UUID(str(owner.public_id)).hex}/raw/"
            f"{uuid.UUID(public_id).hex}_certificate.pdf"
        )
        media = Media(
            public_id=public_id,
            module="kyc",
            entity_id=str(owner.public_id),
            uploaded_by=owner.id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            original_filename="certificate.pdf",
            file_size=12,
            mime_type="application/pdf",
            status="ready",
            urls={},
            is_public=False,
        )
        db.session.add(media)
        db.session.commit()

        assert _kyb_document_media_public_id(
            f"/api/media/{public_id}/original"
        ) == public_id
        assert _kyb_document_media_public_id(public_id) == public_id
        assert _kyb_document_media_public_id(
            f"/api/media/files/{storage_key}"
        ) == public_id
        assert _kyb_document_media_public_id(
            "https://legacy-provider.example/bucket/certificate.pdf"
        ) is None


def test_media_access_urls_rewrite_original_and_responsive_variants(app):
    from app.media.service import MediaService

    media = SimpleNamespace(
        public_id="stable-responsive-media-id",
        storage_key="tourism/entity/raw/original.jpg",
        storage_backend="local",
        storage_location_key="historical-location",
        is_public=False,
        urls={
            "original": "https://old-provider.example/bucket/original.jpg",
            "url": "https://old-provider.example/bucket/alias.jpg",
            "thumbnail": "https://old-provider.example/bucket/thumbnail.jpg",
            "thumbnail_url": "https://old-provider.example/bucket/thumbnail-url.jpg",
            "download": "https://old-provider.example/bucket/download.pdf",
            "unknown_alias": "https://old-provider.example/bucket/other.jpg",
            "tiny": "https://old-provider.example/bucket/tiny.webp",
            "small": "https://old-provider.example/bucket/small.webp",
            "medium": "https://old-provider.example/bucket/medium.webp",
            "large": "https://old-provider.example/bucket/large.webp",
        },
    )

    urls = MediaService.get_access_urls(media)
    assert urls["original"] == "/api/media/stable-responsive-media-id/original"
    assert urls["url"] == "/api/media/stable-responsive-media-id/original"
    assert urls["thumbnail"] == (
        "/api/media/stable-responsive-media-id/variants/small"
    )
    assert urls["thumbnail_url"] == (
        "/api/media/stable-responsive-media-id/variants/small"
    )
    assert urls["download"] == "/api/media/stable-responsive-media-id/download"
    assert "unknown_alias" not in urls
    for variant in ("tiny", "small", "medium", "large"):
        assert urls[variant] == (
            f"/api/media/stable-responsive-media-id/variants/{variant}"
        )

def test_legacy_accommodation_upload_adapter_uses_private_media_id_route(
    app, test_user, monkeypatch
):
    from io import BytesIO
    from werkzeug.datastructures import FileStorage
    from flask_login import login_user
    from app.accommodation.services.identity_service import AccommodationIdentityService
    from app.media.service import MediaService, upload_file

    captured = {}

    with app.app_context():
        # test_user may be detached/expired by the fixture teardown boundary.
        # Read only its SQLAlchemy identity token, then load a fresh row.
        from sqlalchemy import inspect
        from app.identity.models.user import User

        identity = inspect(test_user).identity
        assert identity is not None
        owner_id = identity[0]
        owner = db.session.get(User, owner_id)
        assert owner is not None
        property_public_id = "44444444-4444-4444-8444-444444444444"
        property_row = SimpleNamespace(
            id=901,
            public_id=property_public_id,
            owner_user_id=owner_id,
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

        def fake_upload_photo(**kwargs):
            captured.update(kwargs)
            return {
                "media_id": "55555555-5555-4555-8555-555555555555",
                "raw_url": "/api/media/55555555-5555-4555-8555-555555555555/original",
            }

        monkeypatch.setattr(MediaService, "upload_photo", fake_upload_photo)
        file_storage = FileStorage(
            stream=BytesIO(b"%PDF-1.4 property deed"),
            filename="property-deed.pdf",
            content_type="application/pdf",
        )

        with app.test_request_context("/"):
            login_user(owner)
            result = upload_file(
                file_storage,
                module="accommodation",
                entity_id=property_row.id,
            )

 
    assert result == (
        "/api/media/55555555-5555-4555-8555-555555555555/original"
    )
    assert captured["module"] == "accommodation_documents"
    assert captured["entity_id"] == property_public_id
    assert captured["uploader_user_id"] == owner_id
    assert captured["process_async"] is False
    assert captured["is_public"] is False

def test_vehicle_media_owner_resolver_handles_user_driver_and_organisation(app, monkeypatch):
    from types import SimpleNamespace

    from app.extensions import db
    from app.identity.models.organisation import Organisation
    from app.identity.models.user import User
    from app.transport.models import DriverProfile
    from app.transport.api.vehicle_routes import _vehicle_media_owner_entity_id

    user = SimpleNamespace(
        public_id="11111111-1111-4111-8111-111111111111",
        is_deleted=False,
        is_active=True,
    )
    driver = SimpleNamespace(user_id=41, is_deleted=False)
    organisation = SimpleNamespace(
        org_id="ORG-ABCDEF123456",
        is_deleted=False,
        is_active=True,
    )
    rows = {
        (User, 41): user,
        (DriverProfile, 91): driver,
        (Organisation, 72): organisation,
    }
    monkeypatch.setattr(db.session, "get", lambda model, key: rows.get((model, key)))

    with app.app_context():
        assert _vehicle_media_owner_entity_id("user", 41) == user.public_id
        assert _vehicle_media_owner_entity_id("driver", 91) == user.public_id
        assert _vehicle_media_owner_entity_id("organisation", 72) == organisation.org_id
        assert _vehicle_media_owner_entity_id("unknown", 72) is None


def test_vehicle_document_references_are_private_owner_scoped_media_ids(app, monkeypatch):
    from types import SimpleNamespace
    import pytest

    from app.media.models import Media
    from app.transport.api.vehicle_routes import _validate_vehicle_document_urls

    owner_id = "33333333-3333-4333-8333-333333333333"
    media = SimpleNamespace(
        public_id="44444444-4444-4444-8444-444444444444",
        module="transport_vehicle_documents",
        entity_id=owner_id,
        is_deleted=False,
        storage_key="transport_vehicle_documents/entity/raw/document.pdf",
        storage_location_key="test-location",
        status="ready",
        mime_type="application/pdf",
    )

    class Query:
        def filter_by(self, **filters):
            self.filters = filters
            return self

        def first(self):
            return media if all(
                getattr(media, key, None) == value
                for key, value in self.filters.items()
            ) else None

    monkeypatch.setattr(Media, "query", Query())
    document_url = f"/api/media/{media.public_id}/original"

    with app.app_context():
        assert _validate_vehicle_document_urls(
            {"insurance": document_url, "registration": None},
            owner_entity_id=owner_id,
        )["insurance"] == document_url
        with pytest.raises(ValueError, match="External or modified media URLs"):
            _validate_vehicle_document_urls(
                {"insurance": "https://object-storage.example/bucket/file.pdf"},
                owner_entity_id=owner_id,
            )
        with pytest.raises(ValueError, match="belong to the owner"):
            _validate_vehicle_document_urls(
                {"insurance": document_url},
                owner_entity_id="55555555-5555-4555-8555-555555555555",
            )


def test_vehicle_photo_references_require_owner_scoped_image_media(app, monkeypatch):
    from types import SimpleNamespace
    import pytest

    from app.media.models import Media
    from app.transport.api.vehicle_routes import _validate_vehicle_photo_urls

    owner_id = "66666666-6666-4666-8666-666666666666"
    photo = SimpleNamespace(
        public_id="77777777-7777-4777-8777-777777777777",
        module="transport",
        entity_id=owner_id,
        is_deleted=False,
        storage_key="transport/entity/raw/photo.jpg",
        storage_location_key="test-location",
        status="ready",
        mime_type="image/jpeg",
    )

    class Query:
        def filter_by(self, **filters):
            self.filters = filters
            return self

        def first(self):
            return photo if all(
                getattr(photo, key, None) == value
                for key, value in self.filters.items()
            ) else None

    monkeypatch.setattr(Media, "query", Query())
    photo_url = f"/api/media/{photo.public_id}/original"

    with app.app_context():
        assert _validate_vehicle_photo_urls(
            [photo_url], owner_entity_id=owner_id
        ) == [photo_url]
        with pytest.raises(ValueError, match="uploaded image"):
            photo.mime_type = "application/pdf"
            _validate_vehicle_photo_urls([photo_url], owner_entity_id=owner_id)

        legacy_url = "https://legacy.example/vehicle.jpg"
        assert _validate_vehicle_photo_urls(
            [legacy_url],
            owner_entity_id=owner_id,
            previous_urls=[legacy_url],
        ) == [legacy_url]

def test_media_storage_identity_allows_only_transport_org_owner_reference(app):
    import pytest

    from app.media.service import MediaService

    with app.app_context():
        assert MediaService.validate_storage_identity(
            "transport", "ORG-ABCDEF123456"
        ) == ("transport", "ORG-ABCDEF123456")
        assert MediaService.validate_storage_identity(
            "transport_vehicle_documents", "ORG-ABCDEF123456"
        ) == ("transport_vehicle_documents", "ORG-ABCDEF123456")

        with pytest.raises(ValueError, match="public UUID"):
            MediaService.validate_storage_identity(
                "kyc", "ORG-ABCDEF123456"
            )
        with pytest.raises(ValueError, match="public UUID"):
            MediaService.validate_storage_identity(
                "transport", "ORG-not-a-safe-reference"
            )

def test_storage_entity_namespace_preserves_uuid_keys_and_hashes_transport_org_ids(app):
    from app.media.service import MediaService

    user_id = "11111111-1111-4111-8111-111111111111"
    org_id = "ORG-ABCDEF123456"

    with app.app_context():
        # Do not change the historic namespace for UUID-backed media.
        assert MediaService.storage_entity_namespace_id(
            "kyc", user_id
        ) == "11111111111141118111111111111111"

        first = MediaService.storage_entity_namespace_id("transport", org_id)
        second = MediaService.storage_entity_namespace_id("transport", org_id)
        vehicle_documents = MediaService.storage_entity_namespace_id(
            "transport_vehicle_documents", org_id
        )

        assert first == second
        assert first.startswith("org-")
        assert len(first) == 36
        assert first != vehicle_documents
        assert "/" not in first and "\\" not in first

        with pytest.raises(ValueError):
            MediaService.storage_entity_namespace_id("kyc", org_id)

def test_chunk_storage_pins_provider_version_and_retries_without_overwrite():
    from io import BytesIO

    from app.media.storage.chunks import (
        delete_chunk_object,
        read_chunk_object,
        save_chunk_object,
    )

    class VersionedBackend:
        def __init__(self):
            self.objects = {}
            self.current = {}
            self.counter = 0
            self.read_requests = []
            self.delete_requests = []
            self.save_calls = 0

        def exists(self, key, version_id=None):
            return key in self.objects and (
                version_id in self.objects[key] if version_id else bool(self.objects[key])
            )

        def save(self, file_obj, key, content_type):
            self.counter += 1
            version_id = f"version-{self.counter}"
            self.objects.setdefault(key, {})[version_id] = file_obj.read()
            self.current[key] = version_id
            self.save_calls += 1

        def get_metadata(self, key, version_id=None):
            selected = version_id or self.current[key]
            payload = self.objects[key][selected]
            return {"ContentLength": len(payload), "VersionId": selected}

        def get_raw(self, key, version_id=None):
            selected = version_id or self.current[key]
            self.read_requests.append((key, selected))
            return BytesIO(self.objects[key][selected])

        def delete(self, key, version_id=None):
            self.delete_requests.append((key, version_id))
            if version_id:
                self.objects.get(key, {}).pop(version_id, None)
                if self.current.get(key) == version_id:
                    remaining = list(self.objects.get(key, {}))
                    if remaining:
                        self.current[key] = remaining[-1]
                    else:
                        self.current.pop(key, None)
            else:
                self.objects.pop(key, None)
                self.current.pop(key, None)
            return True

    backend = VersionedBackend()
    payload = b"chunk bytes"
    key = "chunks/session/0/" + __import__("hashlib").sha256(payload).hexdigest()

    version_id, created = save_chunk_object(
        backend, key, payload, "application/octet-stream"
    )
    assert version_id == "version-1"
    assert created is True
    assert backend.save_calls == 1

    retry_version, retry_created = save_chunk_object(
        backend,
        key,
        payload,
        "application/octet-stream",
        expected_version_id=version_id,
    )
    assert retry_version == version_id
    assert retry_created is False
    assert backend.save_calls == 1

    assert read_chunk_object(backend, key, version_id).read() == payload
    delete_chunk_object(backend, key, version_id)
    assert backend.delete_requests == [(key, version_id)]
    assert backend.exists(key) is False


def test_user_media_publicity_requires_an_active_account(app, monkeypatch):
    from app.identity.models.user import User
    from app.media.routes import _media_record_is_public

    class FakeQuery:
        def __init__(self, row):
            self.row = row
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters.update(kwargs)
            return self

        def first(self):
            return self.row

    with app.app_context():
        media = SimpleNamespace(
            module="user",
            entity_id="11111111-1111-4111-8111-111111111111",
            is_public=True,
        )
        active_user = SimpleNamespace(is_active=True, is_deleted=False)
        query = FakeQuery(active_user)
        monkeypatch.setattr(User, "query", query, raising=False)
        assert _media_record_is_public(media) is True
        assert query.filters == {
            "public_id": media.entity_id,
            "is_deleted": False,
            "is_active": True,
        }

        monkeypatch.setattr(User, "query", FakeQuery(None), raising=False)
        assert _media_record_is_public(media) is False


def test_accommodation_media_publicity_requires_current_published_property(
    app, monkeypatch
):
    from app.accommodation.models.property import Property
    from app.media.routes import _media_record_is_public

    class FakeQuery:
        def __init__(self, row):
            self.row = row

        def filter(self, *args):
            return self

        def first(self):
            return self.row

    with app.app_context():
        media = SimpleNamespace(
            module="accommodation",
            entity_id="22222222-2222-4222-8222-222222222222",
            is_public=True,
        )
        public_property = SimpleNamespace(
            is_active=True,
            is_publicly_visible=True,
            visibility="public",
            status="published",
        )
        monkeypatch.setattr(
            db.session, "query", lambda model: FakeQuery(public_property)
        )
        assert _media_record_is_public(media) is True

        for hidden_property in (
            SimpleNamespace(
                is_active=False,
                is_publicly_visible=True,
                visibility="public",
                status="published",
            ),
            SimpleNamespace(
                is_active=True,
                is_publicly_visible=False,
                visibility="public",
                status="published",
            ),
            SimpleNamespace(
                is_active=True,
                is_publicly_visible=True,
                visibility="private",
                status="published",
            ),
            SimpleNamespace(
                is_active=True,
                is_publicly_visible=True,
                visibility="public",
                status="pending",
            ),
        ):
            monkeypatch.setattr(
                db.session, "query", lambda model, row=hidden_property: FakeQuery(row)
            )
            assert _media_record_is_public(media) is False


def test_event_media_publicity_requires_published_event_and_transport_stays_private(
    app, monkeypatch
):
    from app.events.models import Event
    from app.media.routes import _media_record_is_public

    class FakeQuery:
        def __init__(self, row):
            self.row = row
            self.filters = {}

        def filter_by(self, **kwargs):
            self.filters.update(kwargs)
            return self

        def first(self):
            return self.row

    with app.app_context():
        event_media = SimpleNamespace(
            module="events",
            entity_id="33333333-3333-4333-8333-333333333333",
            is_public=True,
        )
        published = SimpleNamespace(status="published")
        query = FakeQuery(published)
        monkeypatch.setattr(Event, "query", query, raising=False)
        assert _media_record_is_public(event_media) is True
        assert query.filters == {
            "public_id": event_media.entity_id,
            "is_deleted": False,
        }

        monkeypatch.setattr(Event, "query", FakeQuery(SimpleNamespace(status="draft")), raising=False)
        assert _media_record_is_public(event_media) is False

        transport_media = SimpleNamespace(
            module="transport",
            entity_id="44444444-4444-4444-8444-444444444444",
            is_public=True,
        )
        assert app.config["MEDIA_MODULE_CONFIG"]["transport"]["is_public"] is True
        assert _media_record_is_public(transport_media) is False


def test_media_id_route_never_serves_system_internal_staging_objects(
    app, authenticated_client, test_user, tmp_path
):
    """Uploading records do not expose their unscanned staging bytes via Media IDs."""
    import uuid

    from app.media.models import Media
    from app.media.service import MediaService
    from app.media.storage.local import LocalStorageBackend
    from app.media.storage.registry import register_storage_location

    payload = b"unscanned KYC bytes"
    with app.app_context():
        owner = db.session.merge(test_user)
        owner_public_id = str(owner.public_id)
        media_public_id = str(uuid.uuid4())
        location = register_storage_location(
            backend="local",
            location_key=f"media-staging-route-{uuid.uuid4().hex[:16]}",
            local_root=str(tmp_path / "media-staging-route"),
            local_url_prefix="/api/media/files",
        )
        backend = LocalStorageBackend(
            base_path=location.local_root,
            url_prefix=location.local_url_prefix,
        )
        staging_key = (
            f"kyc/{uuid.UUID(owner_public_id).hex}/staging/"
            f"{uuid.UUID(media_public_id).hex}_upload.pdf"
        )
        backend.save(BytesIO(payload), staging_key, "application/pdf")
        media = Media(
            public_id=media_public_id,
            module="kyc",
            entity_id=owner_public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=staging_key,
            storage_backend="local",
            storage_location_key=location.location_key,
            original_filename="upload.pdf",
            file_size=len(payload),
            mime_type="application/pdf",
            status="uploading",
            urls={"original": "https://stale-provider.example/unscanned.pdf"},
            is_public=False,
        )
        db.session.add(media)
        db.session.commit()

        assert MediaService.is_system_internal_storage_key(staging_key) is True
        assert MediaService.is_system_internal_storage_key(
            "chunks/upload/0/digest"
        ) is True
        assert MediaService.get_original_url(media) is None
        assert MediaService.get_access_urls(media) == {}

    response = authenticated_client.get(
        f"/api/media/{media_public_id}/original"
    )
    assert response.status_code == 404
