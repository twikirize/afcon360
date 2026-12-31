# app/media/storage/__init__.py
"""
Storage backend abstraction for media files.
Supports local filesystem (dev) and OCI Object Storage (production).

Storage-key classifications are not authorization decisions:
- PUBLIC: eligible for public delivery only after the application checks publication state
- OWNER_PRIVATE: the application media route checks current ownership
- RESTRICTED: the owning module applies role, permission and case scope
- SYSTEM_INTERNAL: staging/chunk data is never exposed through media URLs
"""

from typing import Literal, TypeAlias


MediaVisibility: TypeAlias = Literal[
    "public", "owner_private", "restricted", "system_internal"
]


class StorageBackend:
    """Abstract base — all backends implement this interface."""

    def save(self, file_obj, storage_key: str, content_type: str) -> str:
        """Save bytes and return a storage reference, never an authorization grant."""
        raise NotImplementedError

    def delete(self, storage_key: str, version_id: str | None = None) -> bool:
        raise NotImplementedError

    def get_url(
        self,
        storage_key: str,
        expires_in: int = None,
        version_id: str | None = None,
    ) -> str:
        """Return an application-owned media URL, never a raw provider object URL."""
        raise NotImplementedError

    def exists(self, storage_key: str, version_id: str | None = None) -> bool:
        raise NotImplementedError

    def get_raw(self, storage_key: str, version_id: str | None = None):
        """Return a file-like object for one exact object version when supported."""
        raise NotImplementedError

    def get_metadata(
        self, storage_key: str, version_id: str | None = None
    ) -> dict:
        """Return authoritative size, MIME type, checksum and provider version metadata."""
        raise NotImplementedError

    def promote_upload(
        self,
        staging_key: str,
        final_key: str,
        content_type: str,
        source_version_id: str | None = None,
    ):
        """Promote the exact privately staged object version after a clean scan."""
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
    """Resolve only the media row's persisted location; never infer a legacy one."""
    from app.media.storage.registry import get_storage_backend_for_media as resolve_media

    return resolve_media(media)


def get_storage_backend() -> StorageBackend:
    """Backward-compatible alias for the active *write* backend only.

    Historical reads must use get_storage_backend_for_media() or
    get_storage_backend_for_location(); STORAGE_TYPE is not a read selector.
    """
    return get_active_storage_backend()[0]
