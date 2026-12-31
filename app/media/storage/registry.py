"""Persistent, immutable identities for physical media-storage locations.

Only non-secret routing data is persisted. Runtime credentials remain in the
application's secret configuration and are resolved by credentials profile.
A changed bucket, endpoint, region or local root produces a distinct location.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from flask import current_app

from app.extensions import db


_LOCATION_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
_SUPPORTED_BACKENDS = frozenset({"local", "oci"})


def _location_snapshot(backend_type: str | None = None, *, legacy: bool = False) -> dict:
    cfg = current_app.config
    backend = str(backend_type or cfg.get("STORAGE_TYPE", "local")).strip().lower()
    if backend not in _SUPPORTED_BACKENDS:
        raise ValueError(f"Unsupported media storage backend: {backend}")

    if backend == "local":
        configured_root = cfg.get("MEDIA_LOCAL_PATH", "/tmp/afcon360_media")
        snapshot = {
            "backend": backend,
            "local_root": str(
                Path(os.path.expanduser(os.fspath(configured_root))).resolve()
            ),
            "local_url_prefix": str(
                cfg.get("MEDIA_LOCAL_URL_PREFIX", "/api/media/files")
            ),
            "oci_namespace": None,
            "oci_bucket": None,
            "oci_endpoint": None,
            "oci_region": None,
            "cdn_base_url": None,
            "credentials_profile": None,
        }
    else:
        snapshot = {
            "backend": backend,
            "local_root": None,
            "local_url_prefix": None,
            "oci_namespace": cfg.get("OCI_NAMESPACE") or None,
            "oci_bucket": cfg.get("OCI_BUCKET_NAME") or None,
            "oci_endpoint": cfg.get("OCI_ENDPOINT_URL") or None,
            "oci_region": cfg.get("OCI_REGION") or None,
            "cdn_base_url": cfg.get("CDN_BASE_URL") or None,
            "credentials_profile": str(
                cfg.get("MEDIA_STORAGE_CREDENTIAL_PROFILE", "default")
            ),
        }
        if not all(snapshot[name] for name in ("oci_bucket", "oci_endpoint", "oci_region")):
            raise RuntimeError(
                "OCI media location is incomplete; bucket, endpoint and region are required."
            )

    payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    explicit_key = None if legacy else cfg.get("MEDIA_STORAGE_LOCATION_ID")
    if explicit_key:
        location_key = str(explicit_key).strip()
        if not _LOCATION_KEY_PATTERN.fullmatch(location_key):
            raise ValueError(
                "MEDIA_STORAGE_LOCATION_ID must be a safe 1-64 character identifier."
            )
    else:
        prefix = "legacy-" if legacy else "loc-"
        location_key = prefix + hashlib.sha256(payload.encode("utf-8")).hexdigest()[
            : 64 - len(prefix)
        ]

    return {
        "location_key": location_key,
        "is_legacy": bool(legacy),
        **snapshot,
    }


def _persist_location_snapshot(snapshot: dict):
    """Insert or return an immutable location row."""
    from app.media.models import MediaStorageLocation

    location = db.session.query(MediaStorageLocation).filter_by(
        location_key=snapshot["location_key"]
    ).first()
    if location is not None:
        for name, value in snapshot.items():
            if getattr(location, name) != value:
                raise RuntimeError(
                    "Media storage location identity is immutable. "
                    "Register changed physical storage under a new location key."
                )
        return location

    location = MediaStorageLocation(**snapshot)
    db.session.add(location)
    db.session.flush()
    return location


def register_storage_location(
    *,
    backend: str,
    location_key: str | None = None,
    local_root: str | None = None,
    local_url_prefix: str | None = None,
    oci_namespace: str | None = None,
    oci_bucket: str | None = None,
    oci_endpoint: str | None = None,
    oci_region: str | None = None,
    cdn_base_url: str | None = None,
    credentials_profile: str | None = None,
    is_legacy: bool = False,
):
    """Register an exact physical location without storing credentials.

    Use this to reconstruct historical locations from deployment records before
    mapping old media/session/photo IDs to them. The credential profile is only
    a name; secrets remain in the runtime environment.
    """
    backend = str(backend or "").strip().lower()
    if backend not in _SUPPORTED_BACKENDS:
        raise ValueError(f"Unsupported media storage backend: {backend}")

    if backend == "local":
        if not isinstance(local_root, str) or not local_root.strip():
            raise ValueError("A local storage location requires its exact local_root.")
        snapshot = {
            "backend": backend,
            "local_root": str(
                Path(os.path.expanduser(local_root)).resolve()
            ),
            "local_url_prefix": str(local_url_prefix or "/api/media/files"),
            "oci_namespace": None,
            "oci_bucket": None,
            "oci_endpoint": None,
            "oci_region": None,
            "cdn_base_url": None,
            "credentials_profile": None,
        }
    else:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (oci_bucket, oci_endpoint, oci_region)
        ):
            raise ValueError(
                "An OCI storage location requires its exact bucket, endpoint and region."
            )
        snapshot = {
            "backend": backend,
            "local_root": None,
            "local_url_prefix": None,
            "oci_namespace": oci_namespace or None,
            "oci_bucket": oci_bucket.strip(),
            "oci_endpoint": oci_endpoint.rstrip("/"),
            "oci_region": oci_region.strip(),
            "cdn_base_url": cdn_base_url.rstrip("/") if cdn_base_url else None,
            "credentials_profile": str(credentials_profile or "default").strip(),
        }

    payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    if location_key is None:
        prefix = "legacy-" if is_legacy else "loc-"
        location_key = prefix + hashlib.sha256(payload.encode("utf-8")).hexdigest()[
            : 64 - len(prefix)
        ]
    else:
        location_key = str(location_key).strip()
        if not _LOCATION_KEY_PATTERN.fullmatch(location_key):
            raise ValueError(
                "Storage location key must be a safe 1-64 character identifier."
            )

    return _persist_location_snapshot({
        "location_key": location_key,
        "is_legacy": bool(is_legacy),
        **snapshot,
    })


def get_or_create_storage_location(
    backend_type: str | None = None, *, legacy: bool = False
):
    """Return the immutable location for the currently configured write target."""
    snapshot = _location_snapshot(backend_type, legacy=legacy)
    return register_storage_location(
        location_key=snapshot["location_key"],
        backend=snapshot["backend"],
        local_root=snapshot["local_root"],
        local_url_prefix=snapshot["local_url_prefix"],
        oci_namespace=snapshot["oci_namespace"],
        oci_bucket=snapshot["oci_bucket"],
        oci_endpoint=snapshot["oci_endpoint"],
        oci_region=snapshot["oci_region"],
        cdn_base_url=snapshot["cdn_base_url"],
        credentials_profile=snapshot["credentials_profile"],
        is_legacy=snapshot["is_legacy"],
    )

def get_storage_location(location_key: str):
    """Resolve only a registered location; never substitute the active destination."""
    from app.media.models import MediaStorageLocation

    if not isinstance(location_key, str) or not location_key.strip():
        raise ValueError("A media storage location key is required.")
    location = db.session.query(MediaStorageLocation).filter_by(
        location_key=location_key
    ).first()
    if location is None:
        raise LookupError(f"Media storage location is not registered: {location_key}")
    return location


def _default_profile_has_static_credentials() -> bool:
    """Return True when any S3-compatible credential material is configured."""
    cfg = current_app.config
    profiles = cfg.get("OCI_CREDENTIAL_PROFILES", {}) or {}
    profile = (
        (profiles.get("default", {}) or {}) if isinstance(profiles, dict) else {}
    )
    return bool(
        profile.get("access_key")
        or profile.get("secret_key")
        or cfg.get("OCI_ACCESS_KEY")
        or cfg.get("OCI_SECRET_KEY")
    )


def _use_instance_principal_location(location) -> bool:
    """Select the native OCI backend for Instance Principal authenticated buckets.

    An explicit ``instance-principal`` credential profile always selects the
    native backend. The default profile also selects it when no static
    S3-compatible keys are configured, because that backend cannot sign
    requests without keys. Named historical profiles stay strict so an
    archive can never silently read with the active instance's identity.
    """
    from app.media.storage.oci_native import INSTANCE_PRINCIPAL_PROFILE

    profile_name = str(getattr(location, "credentials_profile", "") or "").strip()
    normalized = profile_name.lower() or "default"
    if normalized == INSTANCE_PRINCIPAL_PROFILE:
        return True
    if normalized == "default":
        return not _default_profile_has_static_credentials()
    return False


def build_storage_backend(location):
    """Construct a backend using the immutable location snapshot."""
    if location.backend == "local":
        from app.media.storage.local import LocalStorageBackend

        return LocalStorageBackend(
            base_path=location.local_root,
            url_prefix=location.local_url_prefix,
        )
    if location.backend == "oci":
        if _use_instance_principal_location(location):
            from app.media.storage.oci_native import OCIInstancePrincipalBackend

            return OCIInstancePrincipalBackend(storage_location=location)
        from app.media.storage.oci import OCIStorageBackend

        return OCIStorageBackend(storage_location=location)
    raise ValueError(f"Unsupported media storage backend: {location.backend}")


def get_active_storage_location():
    """Resolve STORAGE_TYPE as the destination for new uploads only."""
    return get_or_create_storage_location()


def get_legacy_storage_location(backend_type: str):
    """Create an explicitly requested legacy snapshot for non-Media legacy paths."""
    if not backend_type:
        raise ValueError("An explicit legacy backend type is required.")
    return get_or_create_storage_location(backend_type, legacy=True)


def get_storage_backend_for_location(
    location_key: str | None, backend_type: str | None = None
):
    """Resolve a registered location or an explicitly named legacy backend.

    Passing neither value is an error; this resolver never falls back to the
    current STORAGE_TYPE write destination.
    """
    if location_key:
        location = get_storage_location(location_key)
    elif backend_type:
        location = get_legacy_storage_location(backend_type)
    else:
        raise ValueError("A storage location key or explicit legacy backend is required.")
    return build_storage_backend(location)


def get_storage_backend_for_media(media):
    """Resolve the exact location saved on a Media row, failing closed if absent."""
    if media is None:
        raise LookupError("Media record is unavailable; storage cannot be resolved.")
    location_key = getattr(media, "storage_location_key", None)
    if not location_key:
        public_id = getattr(media, "public_id", None) or "<unknown>"
        raise LookupError(
            f"Media {public_id} has no recorded storage location. "
            "Map it to a verified historical location before retrieval."
        )
    location = get_storage_location(location_key)
    recorded_backend = str(getattr(media, "storage_backend", "") or "").lower()
    if recorded_backend and recorded_backend != location.backend:
        raise RuntimeError(
            f"Media {getattr(media, 'public_id', '<unknown>')} records backend "
            f"{recorded_backend!r}, but its storage location is {location.backend!r}."
        )
    return build_storage_backend(location)


def backfill_legacy_storage_locations(
    *,
    media_location_by_public_id: dict[str, str] | None = None,
    verified_media_backend_types: tuple[str, ...] = (),
    upload_session_location_key: str | None = None,
    upload_session_location_by_public_id: dict[str, str] | None = None,
    chunk_location_by_id: dict[int, str] | None = None,
    assume_legacy_chunks_match_session: bool = False,
    property_photo_location_key: str | None = None,
    property_photo_location_by_id: dict[int, str] | None = None,
) -> dict:
    """Backfill only after an operator verifies each historical destination.

    Unified Media rows can be mapped individually by their permanent public ID.
    The backend-wide shortcut is safe only when every row of that backend is
    known to have used the same loaded historical configuration. Legacy chunk
    sessions and accommodation photos accept per-record maps so multiple old
    roots/buckets can be reconstructed without guessing. Unmapped rows remain
    untouched.
    """
    from app.media.models import Media, MediaUploadSession, MediaUploadChunk
    from app.accommodation.models.property import PropertyPhoto

    counts = {
        "media": 0,
        "media_unmapped": 0,
        "sessions": 0,
        "sessions_unmapped": 0,
        "chunks": 0,
        "chunks_unmapped": 0,
        "property_photos": 0,
        "property_photos_unmapped": 0,
    }
    verified_types = {
        str(value).strip().lower()
        for value in verified_media_backend_types
        if str(value).strip().lower() in _SUPPORTED_BACKENDS
    }
    explicit_mapping = dict(media_location_by_public_id or {})
    explicitly_mapped_ids = set()
    for media_public_id, location_key in explicit_mapping.items():
        if not isinstance(media_public_id, str) or not media_public_id.strip():
            raise ValueError("Explicit media backfill keys must be media_public_id values.")
        media = db.session.query(Media).filter_by(public_id=media_public_id).first()
        if media is None:
            raise LookupError(f"Media record not found for backfill: {media_public_id}")
        location = get_storage_location(location_key)
        if location.backend != str(media.storage_backend or "").lower():
            raise ValueError(
                f"Storage backend mismatch for media {media_public_id}: "
                f"row={media.storage_backend!r}, location={location.backend!r}"
            )
        if media.storage_location_key and media.storage_location_key != location.location_key:
            raise RuntimeError(
                f"Media {media_public_id} already has a different immutable location."
            )
        if media.storage_location_key is None:
            media.storage_location_key = location.location_key
            counts["media"] += 1
        explicitly_mapped_ids.add(media_public_id)

    media_rows = db.session.query(Media).filter(
        Media.storage_location_key.is_(None),
        Media.storage_backend.in_(("local", "oci")),
    ).all()
    for media in media_rows:
        if media.public_id in explicitly_mapped_ids:
            continue
        backend_type = str(media.storage_backend or "").lower()
        if backend_type not in verified_types:
            counts["media_unmapped"] += 1
            continue
        location = get_or_create_storage_location(backend_type, legacy=True)
        media.storage_location_key = location.location_key
        counts["media"] += 1

    sessions = db.session.query(MediaUploadSession).all()
    session_map = dict(upload_session_location_by_public_id or {})
    sessions_by_public_id = {session.public_id: session for session in sessions}
    unknown_session_ids = set(session_map) - set(sessions_by_public_id)
    if unknown_session_ids:
        raise LookupError(
            "Upload sessions not found for backfill: "
            + ", ".join(sorted(str(value) for value in unknown_session_ids))
        )

    chunk_map = dict(chunk_location_by_id or {})
    chunks = db.session.query(MediaUploadChunk).all()
    chunks_by_id = {chunk.id: chunk for chunk in chunks}
    unknown_chunk_ids = set(chunk_map) - set(chunks_by_id)
    if unknown_chunk_ids:
        raise LookupError(
            "Upload chunks not found for backfill: "
            + ", ".join(sorted(str(value) for value in unknown_chunk_ids))
        )

    default_session_location = (
        get_storage_location(upload_session_location_key)
        if upload_session_location_key
        else None
    )
    for session in sessions:
        requested_session_key = session_map.get(session.public_id)
        if requested_session_key is None and default_session_location is not None:
            requested_session_key = default_session_location.location_key

        if requested_session_key:
            location = get_storage_location(requested_session_key)
            if (
                session.storage_location_key
                and session.storage_location_key != location.location_key
            ):
                raise RuntimeError(
                    f"Upload session {session.public_id} already has a different immutable location."
                )
            if session.storage_location_key is None:
                session.storage_location_key = location.location_key
                counts["sessions"] += 1
        elif session.storage_location_key:
            location = get_storage_location(session.storage_location_key)
        else:
            location = None
            counts["sessions_unmapped"] += 1

        for chunk in session.chunks:
            requested_chunk_key = chunk_map.get(chunk.id)
            if requested_chunk_key:
                chunk_location = get_storage_location(requested_chunk_key)
                if (
                    chunk.storage_location_key
                    and chunk.storage_location_key != chunk_location.location_key
                ):
                    raise RuntimeError(
                        f"Upload chunk {chunk.id} already has a different immutable location."
                    )
                if chunk.storage_location_key is None:
                    chunk.storage_location_key = chunk_location.location_key
                    counts["chunks"] += 1
            elif chunk.storage_location_key is None:
                if assume_legacy_chunks_match_session and location is not None:
                    chunk.storage_location_key = location.location_key
                    counts["chunks"] += 1
                else:
                    counts["chunks_unmapped"] += 1

    property_photos = db.session.query(PropertyPhoto).filter(
        PropertyPhoto.storage_location_key.is_(None)
    ).all()
    property_photo_map = dict(property_photo_location_by_id or {})
    photos_by_id = {photo.id: photo for photo in property_photos}
    unknown_photo_ids = set(property_photo_map) - set(photos_by_id)
    if unknown_photo_ids:
        raise LookupError(
            "Accommodation photos not found for backfill: "
            + ", ".join(sorted(str(value) for value in unknown_photo_ids))
        )
    default_photo_location = (
        get_storage_location(property_photo_location_key)
        if property_photo_location_key
        else None
    )
    for photo in property_photos:
        location_key = property_photo_map.get(photo.id)
        if location_key is None and default_photo_location is not None:
            location_key = default_photo_location.location_key
        if not location_key:
            counts["property_photos_unmapped"] += 1
            continue
        location = get_storage_location(location_key)
        photo.storage_location_key = location.location_key
        counts["property_photos"] += 1

    db.session.commit()
    return counts
