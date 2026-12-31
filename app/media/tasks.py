# app/media/tasks.py

from contextlib import contextmanager
from celery import shared_task
from app.extensions import db
from app.tasks.context import with_flask_app_context
from PIL import Image as PILImage
import logging
import io
import tempfile
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional
from sqlalchemy import or_, select, func, and_

logger = logging.getLogger(__name__)

MEDIA_PROCESSING_SPOOL_MEMORY_LIMIT = 2 * 1024 * 1024
MEDIA_PROCESSING_SOURCE_READ_SIZE = 1024 * 1024


def _process_media_core(media_id: int) -> Dict[str, Any]:
    """Claim one media row and process it once, using PostgreSQL as authority.

    The short claim transaction is committed before image/document work. A
    duplicate delivery sees the fresh processing lease and exits instead of
    processing the same object concurrently.
    """
    from app.media.models import Media
    from app.media.service import MediaService
    from app.media.storage import get_storage_backend_for_media

    now = datetime.now(timezone.utc)
    media = db.session.execute(
        select(Media).where(Media.id == media_id).with_for_update()
    ).scalar_one_or_none()
    if not media:
        return {"status": "failed", "error": "Media not found", "media_id": media_id}
    if media.status == "ready":
        return {
            "status": "ready",
            "urls": MediaService.get_access_urls(media),
            "skipped": True,
        }

    # The worker has one slot. Keep a lease longer than its 30-minute hard task
    # limit so the recovery sweep cannot start a duplicate long-running job.
    lease_cutoff = now - timedelta(minutes=35)
    if (
        media.status == "processing"
        and media.processing_started_at
        and media.processing_started_at > lease_cutoff
    ):
        return {"status": "processing", "skipped": True}

    if (media.processing_attempts or 0) >= 5:
        media.status = "failed"
        media.error_message = "Max retry attempts exceeded"
        media.failed_at = now
        media.processing_enqueued_at = None
        db.session.commit()
        return {"status": "failed", "error": media.error_message, "media_id": media_id}

    media.processing_attempts = (media.processing_attempts or 0) + 1
    media.processing_started_at = now
    media.processing_enqueued_at = None
    media.status = "processing"
    db.session.commit()

    # Do expensive storage/image work outside the claim transaction.
    media = db.session.get(Media, media_id)
    if media.media_type == "video_url":
        result = _process_video_url(media)
    else:
        backend = get_storage_backend_for_media(media)
        if media.media_type == "photo":
            result = _process_photo(media, backend)
        elif media.media_type in ("document", "pdf") or (
            media.mime_type and "pdf" in media.mime_type
        ):
            result = _process_document(media, backend)
        else:
            result = _process_document(media, backend)

    completed = db.session.execute(
        select(Media).where(Media.id == media_id).with_for_update()
    ).scalar_one_or_none()
    if not completed:
        raise RuntimeError(f"Media {media_id} disappeared during processing")
    if completed.status == "ready":
        return {
            "status": "ready",
            "urls": MediaService.get_access_urls(completed),
            "skipped": True,
        }

    completed.status = "ready"
    completed.urls = result.get("urls", {})
    # Persist application-owned links, not provider endpoints or expiring
    # signed URLs, so future API/task consumers stay provider-independent.
    completed.urls = MediaService.get_access_urls(completed)
    completed.width = result.get("width", completed.width)
    completed.height = result.get("height", completed.height)
    completed.is_animated = result.get("is_animated", completed.is_animated)
    completed.processing_completed_at = datetime.now(timezone.utc)
    completed.processing_enqueued_at = None
    completed.error_message = None
    completed.failed_at = None
    db.session.commit()

    try:
        _audit_completion(completed, result)
    except Exception:
        logger.warning("Media completion audit failed for %s", media_id, exc_info=True)

    return {"status": "ready", "urls": MediaService.get_access_urls(completed)}


def _record_media_processing_failure(media_id: int, error: Exception) -> str:
    """Persist retryable/permanent state after the work transaction is rolled back."""
    from app.media.models import Media

    db.session.rollback()
    media = db.session.execute(
        select(Media).where(Media.id == media_id).with_for_update()
    ).scalar_one_or_none()
    if not media:
        return "missing"
    if media.status == "ready":
        return "ready"

    retryable = _is_retryable_error(error) and (media.processing_attempts or 0) < 5
    media.status = "pending" if retryable else "failed"
    media.error_message = str(error)[:2000]
    media.processing_enqueued_at = None
    if retryable:
        media.failed_at = None
    else:
        media.failed_at = datetime.now(timezone.utc)
    db.session.commit()
    return media.status


def process_media_inline(media_id: int) -> Dict[str, Any]:
    """Use the current request process when Redis/Celery publish is unavailable."""
    try:
        return _process_media_core(media_id)
    except Exception as exc:
        logger.warning(
            "Inline media processing failed for %s; keeping durable retry state: %s",
            media_id,
            exc,
            exc_info=True,
        )
        status = _record_media_processing_failure(media_id, exc)
        return {
            "status": status,
            "error": str(exc)[:500],
            "media_id": media_id,
        }


@shared_task(
    name="app.media.tasks.process_media_task",
    bind=True,
    max_retries=5,
    default_retry_delay=30,
    acks_late=True,
    reject_on_worker_lost=True,
)
@with_flask_app_context
def process_media_task(self, media_id: int) -> Optional[Dict[str, Any]]:
    """Celery wrapper for the same PostgreSQL-claimed processing path."""
    try:
        return _process_media_core(media_id)
    except Exception as exc:
        logger.error("Media processing failed for %s: %s", media_id, exc, exc_info=True)
        status = _record_media_processing_failure(media_id, exc)
        if (
            status == "pending"
            and _is_retryable_error(exc)
            and self.request.retries < self.max_retries
        ):
            from app.media.models import Media
            media = db.session.get(Media, media_id)
            if media:
                media.processing_enqueued_at = datetime.now(timezone.utc)
                db.session.commit()
            delay = min(30 * (2 ** self.request.retries), 600)
            raise self.retry(exc=exc, countdown=delay)
        return {"status": status, "error": str(exc)[:500], "media_id": media_id}


def _open_media_original(backend, media):
    """Read the original object pinned to its provider version, when available."""
    if getattr(media, "storage_version_id", None):
        return backend.get_raw(
            media.storage_key, version_id=media.storage_version_id
        )
    return backend.get_raw(media.storage_key)


@contextmanager
def _open_media_original_for_processing(backend, media):
    """Provide a seekable file to processors without eagerly buffering OCI reads.

    Seekable local/S3 streams keep their existing direct path. Non-seekable
    object-store responses are copied in bounded chunks to a spooled temporary
    file, which stays in memory only up to the configured threshold and then
    rolls over to disk.
    """
    source = _open_media_original(backend, media)
    if source is None:
        raise FileNotFoundError(media.storage_key)

    close_source = getattr(source, "close", None)
    try:
        seekable_check = getattr(source, "seekable", None)
        if callable(seekable_check):
            try:
                is_seekable = bool(seekable_check())
            except (OSError, ValueError, io.UnsupportedOperation, NotImplementedError):
                is_seekable = False
        else:
            is_seekable = callable(getattr(source, "seek", None)) and callable(
                getattr(source, "tell", None)
            )

        if is_seekable:
            # Reset seekable backend streams before handing them to processors.
            source.seek(0)
            yield source
            return

        read = getattr(source, "read", None)
        if not callable(read):
            raise TypeError("Media storage backends must return readable binary streams.")

        with tempfile.SpooledTemporaryFile(
            max_size=MEDIA_PROCESSING_SPOOL_MEMORY_LIMIT,
            mode="w+b",
        ) as processing_file:
            while True:
                chunk = read(MEDIA_PROCESSING_SOURCE_READ_SIZE)
                if not isinstance(chunk, (bytes, bytearray, memoryview)):
                    raise TypeError("Media storage streams must return binary data.")
                if len(chunk) == 0:
                    break
                processing_file.write(chunk)

            processing_file.seek(0)
            yield processing_file
    finally:
        if callable(close_source):
            try:
                close_source()
            except Exception:
                logger.warning(
                    "Could not close original media stream for %s",
                    getattr(media, "storage_key", "<unknown>"),
                    exc_info=True,
                )


def _process_photo(media, backend) -> Dict[str, Any]:
    """Process photo media with proper error handling."""
    from app.media.processors.image import ImageProcessor

    result = {}

    if not media.storage_key:
        raise ValueError("No storage key for media")

    with _open_media_original_for_processing(backend, media) as file_data:
        from app.media.service import MediaService
        safe_module, canonical_entity_id = MediaService.validate_storage_identity(
            media.module, media.entity_id
        )
        safe_media_id = uuid.UUID(media.public_id).hex
        from flask import current_app
        module_public_default = current_app.config.get(
            "MEDIA_MODULE_CONFIG", {}
        ).get(safe_module, {}).get("is_public", True)
        private_segment = (
            "/private" if not media.is_public and module_public_default else ""
        )
        entity_namespace_id = MediaService.storage_entity_namespace_id(
            safe_module, canonical_entity_id
        )
        prefix = (
            f"{safe_module}/{entity_namespace_id}"
            f"{private_segment}/{safe_media_id}"
        )

        # Extract metadata if needed
        if not media.width or not media.height:
            try:
                file_data.seek(0)
                with PILImage.open(file_data) as img:
                    media.width, media.height = img.size
                    media.is_animated = getattr(img, 'is_animated', False)
                    result['width'] = media.width
                    result['height'] = media.height
                    result['is_animated'] = media.is_animated
                file_data.seek(0)
            except Exception as e:
                logger.warning(f"Failed to extract metadata: {e}")

        # Process image variants
        try:
            urls = ImageProcessor.process(file_data, prefix, backend)
            result['urls'] = urls
            return result
        except Exception as e:
            logger.error(f"Image processing failed: {e}")
            raise RuntimeError(f"Image processing failed: {str(e)}")


def _process_video_url(media) -> Dict[str, Any]:
    """Process video URL media."""
    if not media.video_url:
        raise ValueError("Video URL is required")

    # Detect platform
    video_id = media.video_url
    urls = {
        'embed': f"https://www.youtube.com/embed/{video_id}",
        'thumbnail': f"https://img.youtube.com/vi/{video_id}/mqdefault.jpg",
        'watch': f"https://www.youtube.com/watch?v={video_id}",
        'platform': 'youtube'
    }

    return {'urls': urls, 'width': 1280, 'height': 720}


def _process_document(media, backend) -> Dict[str, Any]:
    """Process document media (PDFs, docs)."""
    from app.media.processors.document import DocumentProcessor

    if not media.storage_key:
        raise ValueError("No storage key for document media")

    with _open_media_original_for_processing(backend, media) as file_data:
        from app.media.service import MediaService
        safe_module, canonical_entity_id = MediaService.validate_storage_identity(
            media.module, media.entity_id
        )
        safe_media_id = uuid.UUID(media.public_id).hex
        entity_namespace_id = MediaService.storage_entity_namespace_id(
            safe_module, canonical_entity_id
        )
        prefix = f"{safe_module}/{entity_namespace_id}/{safe_media_id}"

        try:
            urls = DocumentProcessor.process(
                file_data,
                prefix,
                backend,
                max_bytes=int(media.file_size or 10 * 1024 * 1024),
            )
            return {'urls': urls}
        except Exception as e:
            logger.error(f"Document processing failed: {e}")
            raise RuntimeError(f"Document processing failed: {str(e)}")


def _is_retryable_error(error: Exception) -> bool:
    """Determine if an error is retryable."""
    retryable_exceptions = (
        ConnectionError,
        TimeoutError,
        IOError,
        OSError,
        MemoryError,
    )

    if isinstance(error, retryable_exceptions):
        return True

    error_msg = str(error).lower()
    retryable_patterns = [
        'timeout',
        'connection',
        'unavailable',
        'too many requests',
        'rate limit',
        'temporary',
        'storage',
        'network',
        'resource temporarily unavailable'
    ]

    return any(pattern in error_msg for pattern in retryable_patterns)


def _audit_completion(media, result):
    """Log audit for processing completion."""
    try:
        from app.audit.forensic_audit import ForensicAuditService
        if media.module == 'kyc':
            ForensicAuditService.log_completion(
                audit_id=media.public_id,
                status='completed',
                result_details={
                    'media_id': media.public_id,
                    'urls': result.get('urls', {}),
                    'width': media.width,
                    'height': media.height,
                    'is_animated': media.is_animated,
                    'processing_time': (
                            media.processing_completed_at - media.processing_started_at
                    ).total_seconds() if media.processing_started_at else None
                }
            )
    except Exception as e:
        logger.warning(f"Failed to log audit: {e}")


@shared_task(name="app.media.tasks.process_pending_media")
@with_flask_app_context
def process_pending_media(batch_size: int = 20):
    """Republish durable pending rows when the existing Celery worker is healthy."""
    from app.media.models import Media

    now = datetime.now(timezone.utc)
    pending_cutoff = now - timedelta(minutes=3)
    processing_cutoff = now - timedelta(minutes=35)
    limit = max(1, min(int(batch_size), 50))

    candidates = db.session.scalars(
        select(Media)
        .where(
            or_(
                and_(
                    Media.status == "pending",
                    Media.created_at < pending_cutoff,
                    or_(
                        Media.processing_enqueued_at.is_(None),
                        Media.processing_enqueued_at < pending_cutoff,
                    ),
                ),
                and_(
                    Media.status == "processing",
                    Media.processing_started_at < processing_cutoff,
                ),
            ),
            or_(Media.processing_attempts.is_(None), Media.processing_attempts < 5),
        )
        .order_by(Media.created_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()

    queued = 0
    for row in candidates:
        media_id = row.id
        row.status = "pending"
        row.processing_enqueued_at = datetime.now(timezone.utc)
        db.session.commit()
        try:
            process_media_task.delay(media_id)
            queued += 1
        except Exception as exc:
            logger.warning(
                "Could not publish media recovery task for %s; row remains pending: %s",
                row.public_id,
                exc,
            )
            db.session.rollback()
            current = db.session.get(Media, media_id)
            if current and current.status != "ready":
                current.status = "pending"
                current.processing_enqueued_at = None
                db.session.commit()

    counts = {
        status: (
            db.session.scalar(
                select(func.count()).select_from(Media).where(Media.status == status)
            ) or 0
        )
        for status in ("ready", "pending", "processing", "failed")
    }
    return {
        "recovered": queued,
        "counts": counts,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@shared_task(name="app.media.tasks.cleanup_expired_upload_sessions")
@with_flask_app_context
def cleanup_expired_upload_sessions(batch_size: int = 50):
    """Delete expired chunk objects and manifests in bounded batches."""
    from app.media.models import MediaUploadSession, MediaUploadChunk
    from app.media.storage import get_storage_backend_for_location

    now = datetime.now(timezone.utc)
    limit = max(1, min(int(batch_size), 100))
    sessions = db.session.scalars(
        select(MediaUploadSession)
        .where(MediaUploadSession.expires_at < now)
        .order_by(MediaUploadSession.expires_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    removed = 0
    for session in sessions:
        chunks = db.session.query(MediaUploadChunk).filter_by(
            session_id=session.id
        ).all()
        cleanup_ok = True
        for chunk in chunks:
            try:
                location_key = chunk.storage_location_key or session.storage_location_key
                if not location_key:
                    raise RuntimeError(
                        "Upload chunk has no recorded location; refusing active-backend deletion."
                    )
                backend = get_storage_backend_for_location(location_key)
                from app.media.storage.chunks import delete_chunk_object
                delete_chunk_object(
                    backend,
                    chunk.storage_key,
                    getattr(chunk, "storage_version_id", None),
                )
            except Exception:
                cleanup_ok = False
                logger.warning(
                    "Could not remove expired upload chunk %s",
                    chunk.storage_key,
                    exc_info=True,
                )
        if cleanup_ok:
            db.session.delete(session)
            removed += 1
    db.session.commit()
    return {"removed": removed, "checked": len(sessions)}


@shared_task
@with_flask_app_context
def cleanup_failed_media():
    """
    Cleanup permanently failed media (mark for deletion, notify admins).
    Runs once per hour.
    """
    from app.media.models import Media

    logger.info("🧹 Running failed media cleanup...")

    # Find failed media older than 24 hours
    failed_cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    failed_media = db.session.scalars(
        select(Media)
        .where(
            Media.status == 'failed',
            Media.failed_at < failed_cutoff,
            Media.notified.is_(False),
        )
        .limit(100)
    ).all()

    if not failed_media:
        logger.info("No failed media to cleanup")
        return {'cleaned': 0}

    # Mark as notified to avoid duplicate alerts
    for row in failed_media:
        row.notified = True
        row.cleaned_at = datetime.now(timezone.utc)
        logger.info(f"📧 Marked failed media {row.public_id} for admin review: {row.error_message}")

    db.session.commit()

    # Send admin notification (implement with your notification system)
    # send_admin_alert(f"{len(failed_media)} media items failed processing")

    return {
        'cleaned': len(failed_media),
        'timestamp': datetime.now(timezone.utc).isoformat()
    }