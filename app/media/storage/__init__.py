# app/media/storage/__init__.py
"""
Storage backend abstraction for media files.
Supports local filesystem (dev) and OCI Object Storage (production).
"""


class StorageBackend:
    """Abstract base — all backends implement this interface."""

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        """Save file. Returns public URL or storage path."""
        raise NotImplementedError

    def delete(self, storage_key: str) -> bool:
        raise NotImplementedError

    def get_url(self, storage_key: str, expires_in: int = None) -> str:
        """Get URL. expires_in=None for public URL, int for signed URL (seconds)."""
        raise NotImplementedError

    def exists(self, storage_key: str) -> bool:
        raise NotImplementedError

    def get_raw(self, storage_key: str):
        """Return file-like object for reading (used by image processor)."""
        raise NotImplementedError

    def get_metadata(self, storage_key: str) -> dict:
        """Return authoritative object metadata such as ContentLength and ContentType."""
        raise NotImplementedError

    def promote_upload(self, staging_key: str, final_key: str, content_type: str):
        """Promote a privately staged, scanned upload to its final visibility."""
        raise NotImplementedError

    def create_presigned_upload(
        self,
        storage_key: str,
        content_type: str,
        expires_in: int = 900,
        expected_size: int | None = None,
        max_size: int | None = None,
    ):
        """
        Return a dict with a direct-to-storage upload target so the client can
        PUT/POST bytes straight to the bucket, bypassing the app server.

        Returns:
            {
                'url': str,            # direct upload URL
                'method': 'PUT'|'POST',
                'fields': dict,        # extra form fields (presigned POST)
                'headers': dict,       # required request headers (presigned PUT)
            }

        Backends without presigning support (e.g. local filesystem) raise
        NotImplementedError so callers fall back to server-streamed uploads.
        """
        raise NotImplementedError


def get_active_storage_backend() -> tuple[StorageBackend, object]:
    """Return the configured write destination and its durable location record."""
    from app.media.storage.registry import build_storage_backend, get_active_storage_location

    location = get_active_storage_location()
    return build_storage_backend(location), location


def get_storage_backend_for_location(
    location_key: str | None, backend_type: str | None = None
) -> StorageBackend:
    """Resolve a backend from a persisted location, never from STORAGE_TYPE."""
    from app.media.storage.registry import (
        build_storage_backend, get_legacy_storage_location, get_storage_location,
    )

    location = (
        get_storage_location(location_key)
        if location_key
        else get_legacy_storage_location(backend_type)
    )
    return build_storage_backend(location)


def get_storage_backend_for_media(media) -> StorageBackend:
    """Resolve the exact location recorded on an individual Media row."""
    return get_storage_backend_for_location(
        getattr(media, "storage_location_key", None),
        backend_type=getattr(media, "storage_backend", None) or "local",
    )


def get_storage_backend() -> StorageBackend:
    """Backward-compatible alias for the active *write* backend only.

    Historical reads must use get_storage_backend_for_media() or
    get_storage_backend_for_location(); STORAGE_TYPE is not a read selector.
    """
    return get_active_storage_backend()[0]
