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


def get_or_create_storage_location(
    backend_type: str | None = None, *, legacy: bool = False
):
    """Return the registered immutable location for the supplied configuration."""
    from app.media.models import MediaStorageLocation

    snapshot = _location_snapshot(backend_type, legacy=legacy)
    location = db.session.query(MediaStorageLocation).filter_by(
        location_key=snapshot["location_key"]
    ).first()
    if location is not None:
        for name, value in snapshot.items():
            if getattr(location, name) != value:
                raise RuntimeError(
                    "Media storage location identity is immutable. "
                    "Use a new MEDIA_STORAGE_LOCATION_ID when its configuration changes."
                )
        return location

    location = MediaStorageLocation(**snapshot)
    db.session.add(location)
    db.session.flush()
    return location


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


def build_storage_backend(location):
    """Construct a backend using the immutable location snapshot."""
    if location.backend == "local":
        from app.media.storage.local import LocalStorageBackend

        return LocalStorageBackend(
            base_path=location.local_root,
            url_prefix=location.local_url_prefix,
        )
    if location.backend == "oci":
        from app.media.storage.oci import OCIStorageBackend

        return OCIStorageBackend(storage_location=location)
    raise ValueError(f"Unsupported media storage backend: {location.backend}")


def get_active_storage_location():
    """Resolve STORAGE_TYPE as the destination for new uploads only."""
    return get_or_create_storage_location()


def get_legacy_storage_location(backend_type: str | None = None):
    """Create a compatibility snapshot for rows predating location identities."""
    return get_or_create_storage_location(backend_type, legacy=True)


def get_storage_backend_for_location(
    location_key: str | None, backend_type: str | None = None
):
    """Resolve one exact persisted location, or an explicit legacy backend snapshot."""
    location = (
        get_storage_location(location_key)
        if location_key
        else get_legacy_storage_location(backend_type)
    )
    return build_storage_backend(location)


def get_storage_backend_for_media(media):
    """Resolve a media object's recorded location, never the current write target."""
    return get_storage_backend_for_location(
        getattr(media, "storage_location_key", None),
        backend_type=getattr(media, "storage_backend", None) or "local",
    )


def backfill_legacy_storage_locations() -> dict:
    """Attach current known physical locations to rows that lack location keys.

    Run once after the additive schema is deployed and before changing any
    backend configuration. Historical bucket/root changes that predate location
    recording cannot be inferred; reconstruct them from deployment records.
    """
    from app.media.models import Media, MediaUploadSession
    from app.accommodation.models.property import PropertyPhoto

    counts = {"media": 0, "sessions": 0, "chunks": 0, "property_photos": 0}
    backend_types = {
        row[0]
        for row in db.session.query(Media.storage_backend).filter(
            Media.storage_location_key.is_(None),
            Media.storage_backend.in_(("local", "oci")),
        ).distinct().all()
    }
    locations = {}
    for backend_type in sorted(backend_types):
        locations[backend_type] = get_or_create_storage_location(
            backend_type, legacy=True
        )
        rows = db.session.query(Media).filter(
            Media.storage_backend == backend_type,
            Media.storage_location_key.is_(None),
        ).all()
        for row in rows:
            row.storage_location_key = locations[backend_type].location_key
            counts["media"] += 1

    sessions = db.session.query(MediaUploadSession).filter(
        MediaUploadSession.storage_location_key.is_(None)
    ).all()
    if sessions:
        # Sessions expire quickly. Configuration history is required if the
        # old destination changed between session creation and this backfill.
        session_location = get_or_create_storage_location(legacy=True)
        for session in sessions:
            session.storage_location_key = session_location.location_key
            counts["sessions"] += 1
            for chunk in session.chunks:
                if chunk.storage_location_key is None:
                    chunk.storage_location_key = session_location.location_key
                    counts["chunks"] += 1

    # Pre-unified accommodation photos never persisted a backend identity.
    # Map them only after an operator verifies the historical deployment root.
    property_photos = db.session.query(PropertyPhoto).filter(
        PropertyPhoto.storage_location_key.is_(None)
    ).all()
    if property_photos:
        property_location = get_or_create_storage_location(legacy=True)
        for photo in property_photos:
            photo.storage_location_key = property_location.location_key
            counts["property_photos"] += 1

    db.session.commit()
    return counts
