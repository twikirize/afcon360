"""Version-pinned storage helpers for resumable media-upload chunks."""
from __future__ import annotations

import hashlib
from io import BytesIO


def save_chunk_object(
    backend,
    storage_key: str,
    payload: bytes,
    content_type: str,
    *,
    expected_version_id: str | None = None,
) -> tuple[str | None, bool]:
    """Ensure one immutable content-addressed chunk exists and verify its bytes.

    Chunk keys include the payload SHA-256, so different retries never overwrite
    a prior chunk at the same key. When the key already exists, this function
    verifies and reuses the exact version rather than creating another version.
    Returns (provider_version_id, object_was_created).
    """
    expected_digest = hashlib.sha256(payload).hexdigest()

    if backend.exists(storage_key, version_id=expected_version_id):
        metadata = backend.get_metadata(
            storage_key, version_id=expected_version_id
        )
        version_id = metadata.get("VersionId") or expected_version_id
        stream = (
            backend.get_raw(storage_key, version_id=version_id)
            if version_id
            else backend.get_raw(storage_key)
        )
        try:
            actual = stream.read()
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        if len(actual) != len(payload) or hashlib.sha256(actual).hexdigest() != expected_digest:
            raise RuntimeError("Existing stored chunk does not match its content-addressed key.")
        return version_id, False

    backend.save(BytesIO(payload), storage_key, content_type)
    version_id = None
    try:
        metadata = backend.get_metadata(storage_key)
        version_id = metadata.get("VersionId")
        if metadata.get("ContentLength") not in (None, len(payload)):
            raise RuntimeError("Stored chunk size does not match its upload.")
        stream = (
            backend.get_raw(storage_key, version_id=version_id)
            if version_id
            else backend.get_raw(storage_key)
        )
        try:
            actual = stream.read()
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
        if len(actual) != len(payload) or hashlib.sha256(actual).hexdigest() != expected_digest:
            raise RuntimeError("Stored chunk failed its upload integrity check.")
        return version_id, True
    except Exception:
        try:
            backend.delete(storage_key, version_id=version_id) if version_id else backend.delete(storage_key)
        except Exception:
            pass
        raise


def read_chunk_object(backend, storage_key: str, version_id: str | None = None):
    """Read the exact stored chunk version where an identity is available."""
    return (
        backend.get_raw(storage_key, version_id=version_id)
        if version_id
        else backend.get_raw(storage_key)
    )


def delete_chunk_object(backend, storage_key: str, version_id: str | None = None) -> bool:
    """Delete the exact stored chunk version where an identity is available."""
    return (
        backend.delete(storage_key, version_id=version_id)
        if version_id
        else backend.delete(storage_key)
    )
