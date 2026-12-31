# app/media/service.py

import hashlib
import re
import uuid as uuid_lib
from sqlalchemy import or_
from app.extensions import db
from app.audit.forensic_audit import ForensicAuditService
from flask import current_app
from app.media.utils.perceptual_hash import PerceptualHasher
from app.media.utils.virus_scanner import VirusScanner
from app.media.utils.content_moderator import ContentModerator
from app.media.utils.quota_manager import QuotaManager
from app.media.settings_service import MediaSettingsService


class MediaService:
    PLACEHOLDER_IMAGE = '/static/images/no-image.png'
    PHOTO_CATEGORIES = frozenset({
        'exterior', 'living_area', 'bedroom', 'bathroom',
        'kitchen', 'amenity', 'other'
    })
    _STORAGE_MODULE_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$", re.ASCII)
    _STORAGE_FILENAME_PATTERN = re.compile(
        r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,254}$", re.ASCII
    )

    @classmethod
    def validate_storage_identity(cls, module: str, entity_id: str) -> tuple[str, str]:
        """
        Canonicalize the two request-derived namespace components used in
        object keys. Media entity IDs are public UUIDs; never allow arbitrary
        route/form strings to become filesystem or object-storage path parts.
        """
        from werkzeug.utils import secure_filename

        if not isinstance(module, str):
            raise ValueError("Invalid media module.")
        safe_module = secure_filename(module)
        if (
            not safe_module
            or safe_module != module
            or cls._STORAGE_MODULE_PATTERN.fullmatch(safe_module) is None
            or module not in current_app.config.get("MEDIA_MODULE_CONFIG", {})
        ):
            raise ValueError("Invalid media module.")

        if not isinstance(entity_id, str) or not entity_id:
            raise ValueError("Media entity_id must be a canonical public resource identifier.")

        # Organisation.org_id historically uses the documented ORG- plus
        # 12-uppercase-hex format. It is an opaque, non-FK owner reference,
        # not a UUID. Permit it only for Transport media, where the upload and
        # read paths resolve the real Organisation and its transport fleet.
        if (
            module in {"transport", "transport_vehicle_documents"}
            and re.fullmatch(r"ORG-[0-9A-F]{12}", entity_id, re.ASCII)
        ):
            return safe_module, entity_id

        try:
            canonical_entity_id = str(uuid_lib.UUID(entity_id))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ValueError("Media entity_id must be a public UUID.") from exc
        if canonical_entity_id != entity_id:
            raise ValueError("Media entity_id must use canonical UUID format.")

        return safe_module, canonical_entity_id

    @classmethod
    def storage_entity_namespace_id(cls, module: str, entity_id: str) -> str:
        """Return the stable, path-safe storage namespace for a media entity.

        UUID-backed entities keep their historic 32-hex directory names.
        Transport organisation IDs use a deterministic, domain-separated
        digest because Organisation.org_id is an opaque ORG-* identifier,
        not a UUID. The same helper is used by writes, workers, and reads.
        """
        safe_module, canonical_entity_id = cls.validate_storage_identity(
            module, entity_id
        )
        try:
            return uuid_lib.UUID(canonical_entity_id).hex
        except (ValueError, TypeError, AttributeError):
            if (
                safe_module not in {"transport", "transport_vehicle_documents"}
                or re.fullmatch(
                    r"ORG-[0-9A-F]{12}", canonical_entity_id, re.ASCII
                ) is None
            ):
                raise ValueError("Media entity has no canonical storage namespace.")
            digest = hashlib.sha256(
                f"pamoja-media-entity:v1:{safe_module}:{canonical_entity_id}".encode("ascii")
            ).hexdigest()
            return f"org-{digest[:32]}"

    @classmethod
    def validate_storage_filename(cls, filename: str) -> str:
        """Return a path-safe ASCII filename for the storage-key namespace."""
        from werkzeug.utils import secure_filename

        if filename is not None and not isinstance(filename, str):
            raise ValueError("Filename must be text.")
        safe_filename = secure_filename(filename or "")[:255] or "upload"
        if cls._STORAGE_FILENAME_PATTERN.fullmatch(safe_filename) is None:
            raise ValueError("Filename contains unsupported path characters.")
        return safe_filename

    @classmethod
    def validate_photo_category(cls, category: str) -> str:
        """Validate and normalize the category stored with accommodation photos."""
        category = (category or 'other').strip().lower()
        if category not in cls.PHOTO_CATEGORIES:
            raise ValueError('Invalid photo category')
        return category

    @staticmethod
    def is_system_internal_storage_key(storage_key: str | None) -> bool:
        """Identify staging/chunk keys that must never be media-ID addressable."""
        parts = [part for part in str(storage_key or "").split("/") if part]
        return bool(
            parts
            and (
                parts[0] == "chunks"
                or (len(parts) >= 3 and parts[2] == "staging")
            )
        )

    @classmethod
    def get_original_url(cls, media):
        """Return the best usable URL from current and legacy media records."""
        if not media or getattr(media, "is_deleted", False):
            return None

        # Staging and chunk objects are internal processing data, not media.
        # Never fall through to stale persisted URLs for these records.
        storage_key = getattr(media, "storage_key", None)
        if storage_key and cls.is_system_internal_storage_key(storage_key):
            return None

        # Keep the permanent application-owned media ID as the retrieval
        # boundary. The endpoint resolves the recorded provider/location and
        # authorizes each request before reading the original object.
        public_id = getattr(media, "public_id", None)
        if storage_key:
            return (
                f"/api/media/{public_id}/original"
                if public_id
                else None
            )

        # URL-only media (for example, YouTube) has no object-store identity.
        urls = getattr(media, 'urls', None)
        if isinstance(urls, str) and urls:
            return urls
        if isinstance(urls, dict):
            for key in ('original', 'large', 'medium', 'small', 'tiny', 'url'):
                value = urls.get(key)
                if isinstance(value, str) and value.strip():
                    return value

        thumbnail_url = getattr(media, 'thumbnail_url', None)
        if isinstance(thumbnail_url, str) and thumbnail_url.strip():
            return thumbnail_url
        return None

    @classmethod
    def get_access_urls(cls, media) -> dict:
        """Return only application-owned delivery URLs for stored Media objects."""
        persisted_urls = (
            dict(media.urls or {})
            if isinstance(getattr(media, "urls", None), dict)
            else {}
        )
        storage_key = getattr(media, "storage_key", None)
        if not storage_key:
            return persisted_urls
        if cls.is_system_internal_storage_key(storage_key):
            return {}

        public_id = getattr(media, "public_id", None)
        original_url = cls.get_original_url(media)
        if not public_id or not original_url:
            return {}

        # A stored Media record may only return URLs owned by this application.
        # Do not preserve unknown provider fields or stale signed/object URLs.
        existing_variants = {
            variant
            for variant in ("tiny", "small", "medium", "large")
            if persisted_urls.get(variant)
        }
        route_base = f"/api/media/{public_id}"
        urls = {"original": original_url}
        if "url" in persisted_urls:
            urls["url"] = original_url
        if "download" in persisted_urls:
            urls["download"] = f"{route_base}/download"

        thumbnail_route = (
            f"{route_base}/variants/small"
            if "small" in existing_variants
            else original_url
        )
        if "thumbnail" in persisted_urls:
            urls["thumbnail"] = thumbnail_route
        if "thumbnail_url" in persisted_urls:
            urls["thumbnail_url"] = thumbnail_route
        for variant in existing_variants:
            urls[variant] = f"{route_base}/variants/{variant}"
        return urls

    @classmethod
    def get_display_url(cls, media):
        """Return media URL or placeholder if none exists."""
        return cls.get_original_url(media) or cls.PLACEHOLDER_IMAGE

    @classmethod
    def _get_module_config(cls, module: str) -> dict:
        """
        Get module config with DB settings override.
        DB settings take precedence over config.py defaults.
        """
        # Start with config.py defaults
        config = current_app.config['MEDIA_MODULE_CONFIG'].get(module)
        if not config:
            raise ValueError(f"Unknown module: {module}")

        # Apply DB settings override
        db_settings = MediaSettingsService.get_effective_config()
        if db_settings:
            # Override security settings from DB
            config = config.copy()
            if 'virus_scan_enabled' in db_settings:
                config['virus_scan_enabled'] = db_settings['virus_scan_enabled']
            if 'content_moderation_enabled' in db_settings:
                config['content_moderation_enabled'] = db_settings['content_moderation_enabled']
            if 'perceptual_hash_enabled' in db_settings:
                config['perceptual_hash_enabled'] = db_settings['perceptual_hash_enabled']
            if 'perceptual_hash_threshold' in db_settings:
                config['perceptual_hash_threshold'] = db_settings['perceptual_hash_threshold']
            if 'webp_quality' in db_settings:
                config['webp_quality'] = db_settings['webp_quality']
            if 'avif_quality' in db_settings:
                config['avif_quality'] = db_settings['avif_quality']
            if 'jpeg_quality' in db_settings:
                config['jpeg_quality'] = db_settings['jpeg_quality']

        return config

    @classmethod
    def upload_photo(cls, file, module: str, entity_id: str,
                     uploader_user_id: int, caption: str = None,
                     is_cover: bool = False, upload_session_id: str = None,
                     category: str = 'other', process_async: bool = True,
                     is_public: bool | None = None,
                     storage_location_key: str | None = None) -> dict:
        """
        Upload a photo for any module.
        entity_id MUST be a public UUID string (not BIGINT).
        uploader_user_id is the internal BIGINT (for DB FK only).
        process_async: when True, enqueue derivative processing; when False,
                      keep the validated/scanned original and mark it ready without
                      producing thumbnails or responsive variants. The latter is
                      intended for private evidence documents that are retrieved
                      through their permanent media-ID original route.
        Returns: {'media_id': str, 'status': 'ready'|'processing'|'pending',
                  'poll_url': str, 'raw_url': str}
        """
        from app.media.models import Media
        from app.media.validators import UploadValidator
        from app.media.validators import sniff_type
        from app.media.processors.image import ImageProcessor
        from app.media.storage import get_active_storage_backend
        from app.media.storage.registry import (
            build_storage_backend,
            get_storage_location,
        )
        from app.media.tasks import process_media_task

        category = cls.validate_photo_category(category)
        module, entity_id = cls.validate_storage_identity(module, entity_id)
        module_config = cls._get_module_config(module)
        module_public_default = bool(module_config.get("is_public", True))
        if is_public is not None and not isinstance(is_public, bool):
            raise ValueError("Media visibility must be a boolean.")
        # A private module can never be made public by a caller-supplied flag.
        media_is_public = (
            module_public_default if is_public is None
            else module_public_default and is_public
        )

        # 1. Validate file
        is_valid, error = UploadValidator.validate(file, module, module_config)
        if not is_valid:
            raise ValueError(error)

        file.seek(0)
        actual_mime_type = sniff_type(file.read(32))
        file.seek(0)
        if not actual_mime_type:
            raise ValueError("The uploaded file content type could not be verified.")
        media_type = 'document' if actual_mime_type == 'application/pdf' else 'photo'
        safe_filename = cls.validate_storage_filename(
            getattr(file, 'filename', '') or ''
        )

        # 2. Measure the bytes actually present in the stream. Do not trust
        # multipart Content-Length metadata as the authoritative stored size.
        try:
            file.seek(0, 2)
            file_size = file.tell()
            file.seek(0)
        except Exception as exc:
            raise ValueError("The uploaded file size could not be verified.") from exc
        if not isinstance(file_size, int) or file_size <= 0:
            raise ValueError("The uploaded file is empty or its size is invalid.")
        QuotaManager.enforce_quota(uploader_user_id, file_size, module)

        # 3. Virus scan
        is_clean, threat = VirusScanner.scan(file, file.filename or "upload")
        if not is_clean:
            raise ValueError(f"File rejected: security scan detected {threat}")

        # 4. Validate image structure and dimensions, or parse PDFs before
        # any object is written. Antivirus scanning above covers both formats.
        width, height = None, None
        if actual_mime_type == "application/pdf":
            from app.media.processors.document import DocumentProcessor

            try:
                max_pdf_pages = int(current_app.config.get("MEDIA_MAX_PDF_PAGES", 100))
                DocumentProcessor.validate_pdf(
                    file,
                    max_pages=max_pdf_pages,
                    max_bytes=int(module_config.get("max_size", file_size)),
                )
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("The uploaded PDF could not be safely inspected.") from exc
            finally:
                file.seek(0)
        if actual_mime_type.startswith("image/"):
            import warnings
            from PIL import Image as PILImage

            try:
                file.seek(0)
                with warnings.catch_warnings():
                    warnings.simplefilter("error", PILImage.DecompressionBombWarning)
                    with PILImage.open(file) as image:
                        width, height = image.size
                        image.verify()
                file.seek(0)
                is_safe, reason = ContentModerator.moderate(
                    file, width=width, height=height
                )
                if not is_safe:
                    raise ValueError(f"File rejected: {reason}")
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError(
                    "The uploaded image is invalid or exceeds supported dimensions."
                ) from exc
            finally:
                file.seek(0)

        # 5. Compute hashes
        sha256 = ImageProcessor.compute_hash(file)
        perceptual_hash = PerceptualHasher.compute(file)

        # 6. Check for exact duplicates (SHA-256)
        existing = db.session.query(Media).filter(
            Media.sha256_hash == sha256,
            Media.module == module,
            Media.entity_id == entity_id,
            # Do not let a private upload inherit a public object's URL/access
            # policy (or a public request inherit a private-only reference).
            Media.is_public == media_is_public,
            Media.is_deleted == False
        ).first()
        if existing:
            existing_urls = (
                dict(existing.urls or {})
                if isinstance(existing.urls, dict) else {}
            )
            existing_original = cls.get_original_url(existing)
            if existing_original:
                existing_urls["original"] = existing_original
            for variant in ("tiny", "small", "medium", "large"):
                if existing_urls.get(variant):
                    existing_urls[variant] = (
                        f"/api/media/{existing.public_id}/variants/{variant}"
                    )
            return {
                'media_id': existing.public_id,
                'status': existing.status,
                'urls': existing_urls,
                'raw_url': existing_original,
                'deduplicated': True
            }

        # 7. Check for near-duplicates (perceptual hash)
        if perceptual_hash:
            near_dupes = PerceptualHasher.find_near_duplicates(
                perceptual_hash,
                [m.perceptual_hash for m in
                 db.session.query(Media).filter(
                     Media.module == module,
                     Media.entity_id == entity_id,
                     Media.is_deleted == False,
                     Media.perceptual_hash != None
                 ).all() if m.perceptual_hash]
            )
            if near_dupes:
                # Log but don't reject — user may want to upload similar image
                current_app.logger.info(
                    f"Near-duplicate detected for user {uploader_user_id}: "
                    f"distance={near_dupes[0][1]}"
                )

        # 8. Check if animated
        is_animated = ImageProcessor.is_animated(file)

        # Allocate the permanent media identity before writing its object.
        # New raw keys include this ID so a retained, soft-deleted object's
        # historical path can never collide with a later re-upload.
        public_id = str(uuid_lib.uuid4())

        # 10. Save raw file to storage
        if storage_location_key:
            location = get_storage_location(storage_location_key)
            backend = build_storage_backend(location)
        else:
            backend, location = get_active_storage_backend()
        storage_entity_id = cls.storage_entity_namespace_id(module, entity_id)
        private_segment = (
            "private/" if not media_is_public and module_public_default else ""
        )
        raw_key = (
            f"{module}/{storage_entity_id}/{private_segment}"
            f"raw/{uuid_lib.UUID(public_id).hex}_{sha256[:16]}_{safe_filename}"
        )
        file.seek(0)
        backend.save(file, raw_key, actual_mime_type)
        storage_version_id = None
        metadata_reader = getattr(backend, "get_metadata", None)
        if callable(metadata_reader):
            try:
                storage_metadata = metadata_reader(raw_key)
                storage_version_id = storage_metadata.get("VersionId")
            except Exception:
                # Do not lose a valid upload merely because a backend does not
                # expose versions. OCI metadata is expected to provide it when
                # bucket versioning is enabled; the field remains nullable.
                current_app.logger.warning(
                    "Could not read object version metadata for media %s",
                    public_id,
                    exc_info=True,
                )

        # 11. Create Media record. Synchronous/original-only uploads are
        # already validated, virus-scanned, hashed and stored above; they do
        # not need to remain in a permanently pending processing state.
        from datetime import datetime, timezone

        raw_url = f"/api/media/{public_id}/original"
        completed_at = datetime.now(timezone.utc) if not process_async else None
        media = Media(
            public_id=public_id,
            module=module,
            entity_id=entity_id,
            uploaded_by=uploader_user_id,
            media_type=media_type,
            storage_key=raw_key,
            storage_backend=location.backend,
            storage_location_key=location.location_key,
            storage_version_id=storage_version_id,
            original_filename=safe_filename,
            file_size=file_size,
            mime_type=actual_mime_type,
            width=width,
            height=height,
            is_animated=is_animated,
            sha256_hash=sha256,
            perceptual_hash=perceptual_hash,
            upload_session_id=upload_session_id,
            status='pending' if process_async else 'ready',
            urls={} if process_async else {'original': raw_url},
            processing_completed_at=completed_at,
            caption=caption,
            processing_metadata={'photo_category': category},
            is_cover=is_cover,
            is_public=media_is_public,
        )
        db.session.add(media)
        db.session.flush()

        # 12. Audit for KYC
        if module_config.get('audit_required'):
            ForensicAuditService.log_attempt(
                entity_type='media',
                entity_id=public_id,
                action='upload',
                user_id=uploader_user_id,
                details={
                    'module': module,
                    'entity_id': entity_id,
                    'filename': file.filename,
                    'size': file_size,
                    'sha256': sha256[:16]
                }
            )

        # 13. Commit the media record before publishing to the optional broker.
        media_id = media.id
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            try:
                if storage_version_id:
                    backend.delete(raw_key, version_id=storage_version_id)
                else:
                    backend.delete(raw_key)
            except Exception:
                current_app.logger.warning(
                    "Could not remove orphan media object %s after DB commit failure",
                    raw_key,
                    exc_info=True,
                )
            raise

        celery_task_id = None
        processing_mode = 'pending' if process_async else 'original_only'
        if process_async:
            media.processing_enqueued_at = datetime.now(timezone.utc)
            db.session.commit()
            try:
                task = process_media_task.delay(media_id)
                celery_task_id = task.id
                processing_mode = 'async'
            except Exception as exc:
                current_app.logger.warning(
                    "Celery unavailable for media %s; using inline fallback: %s",
                    media_id,
                    exc,
                )
                media.processing_enqueued_at = None
                db.session.commit()
                from app.media.tasks import process_media_inline
                processing_mode = 'sync_fallback'
                process_media_inline(media_id)

        media = db.session.get(Media, media_id)
        if media is not None:
            db.session.refresh(media)

        return {
            'media_id': public_id,
            'status': media.status if media else 'pending',
            'poll_url': f"/api/media/status/{public_id}",
            'celery_task_id': celery_task_id,
            'processing_mode': processing_mode,
            'raw_url': raw_url,
            'quota_remaining': QuotaManager.get_quota_status(uploader_user_id, module)
        }

    @classmethod
    def submit_youtube_url(cls, youtube_url: str, module: str,
                           entity_id: str, uploader_user_id: int,
                           caption: str = None) -> dict:
        """
        Register a YouTube video URL (no file storage).
        """
        from app.media.models import Media
        from app.media.processors.video import YouTubeURLValidator

        video_id = YouTubeURLValidator.extract_video_id(youtube_url)
        if not video_id:
            raise ValueError("Invalid YouTube URL. Must be youtube.com or youtu.be link.")

        public_id = str(uuid_lib.uuid4())
        media = Media(
            public_id=public_id,
            module=module,
            entity_id=entity_id,
            uploaded_by=uploader_user_id,
            media_type='video_url',
            video_url=video_id,
            storage_backend='none',
            status='ready',
            caption=caption,
            is_public=True,
            urls={
                'embed': f"https://www.youtube.com/embed/{video_id}",
                'thumbnail': f"https://img.youtube.com/vi/{video_id}/mqdefault.jpg",
                'watch': f"https://www.youtube.com/watch?v={video_id}"
            }
        )
        db.session.add(media)
        db.session.commit()
        return {'media_id': public_id, 'status': 'ready', 'urls': media.urls}

    @classmethod
    def get_for_entity(cls, module: str, entity_id: str,
                       media_type: str = None,
                       legacy_entity_ids=None) -> list:
        """Fetch media for an entity, including explicitly supplied legacy IDs."""
        from app.media.models import Media
        entity_ids = list(dict.fromkeys(
            str(value) for value in [entity_id, *(legacy_entity_ids or [])]
            if value is not None and str(value).strip()
        ))
        q = db.session.query(Media).filter(
            Media.module == module,
            Media.entity_id.in_(entity_ids),
            or_(Media.is_deleted == False, Media.is_deleted.is_(None))
        ).order_by(Media.is_cover.desc(), Media.display_order.asc())
        if media_type:
            q = q.filter(Media.media_type == media_type)
        items = q.all()
        # ✅ Ensure each item has a public_id attribute
        for item in items:
            if not hasattr(item, 'public_id') or not item.public_id:
                item.public_id = str(item.id)
        return items

    @classmethod
    def delete(cls, media_public_id: str, requesting_user_id: int) -> bool:
        """Soft-delete a media record while retaining its objects for recovery."""
        from app.media.models import Media

        media = db.session.query(Media).filter(
            Media.public_id == media_public_id,
            Media.is_deleted == False
        ).first()
        if not media:
            return False

        # Gallery deletion is a logical removal, not an immediate object purge.
        # Preserve originals and derivatives for retention/recovery; any later
        # purge job must use this record's storage_location_key.
        media.soft_delete()  # BaseModel method
        db.session.commit()
        return True

def upload_file(file, module: str, entity_id: int | str) -> str:
    """Compatibility adapter for the active Accommodation document upload route.

    That route supplies an internal Property.id. Resolve it to the Property's
    public UUID, enforce the existing host/property permission service, and
    store verification evidence in its private media namespace.
    """
    if module != "accommodation":
        raise ValueError("The legacy upload adapter only supports Accommodation documents.")

    from flask_login import current_user
    from app.accommodation.models.property import Property
    from app.accommodation.services.identity_service import AccommodationIdentityService

    try:
        property_id = int(entity_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid Accommodation property ID is required.") from exc

    prop = db.session.query(Property).filter(
        Property.id == property_id,
        Property.is_deleted == False,
    ).first()
    if prop is None:
        raise ValueError("Accommodation property was not found.")
    if not AccommodationIdentityService.can_manage_property(
        current_user, prop.owner_user_id, prop.owner_org_id
    ):
        raise PermissionError("You are not allowed to upload documents for this property.")

    result = MediaService.upload_photo(
        file=file,
        module="accommodation_documents",
        entity_id=str(prop.public_id),
        uploader_user_id=current_user.id,
        category="other",
        process_async=False,
        is_public=False,
    )
    raw_url = result.get("raw_url")
    if (
        not result.get("media_id")
        or not isinstance(raw_url, str)
        or not raw_url.startswith("/api/media/")
    ):
        raise RuntimeError("The media service did not return a permanent media reference.")
    return raw_url
