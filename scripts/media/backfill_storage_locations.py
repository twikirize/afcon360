"""Verify and explicitly backfill historical media storage locations.

This command is deliberately inert unless --apply is supplied. It never copies,
deletes, or rewrites media objects. It only assigns exact, operator-verified
storage-location identities to database rows after confirming mapped objects
exist at the specified physical location.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from app.extensions import db


_ALLOWED_LOCATION_FIELDS = {
    "location_key",
    "backend",
    "local_root",
    "local_url_prefix",
    "oci_namespace",
    "oci_bucket",
    "oci_endpoint",
    "oci_region",
    "cdn_base_url",
    "credentials_profile",
    "is_legacy",
}


def _load_mapping(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file_obj:
        payload = json.load(file_obj)
    if not isinstance(payload, dict):
        raise ValueError("Mapping document must be a JSON object.")
    allowed_document_fields = {
        "locations",
        "media_location_by_public_id",
        "upload_session_location_by_public_id",
        "chunk_location_by_id",
        "property_photo_location_by_id",
    }
    unknown_document_fields = set(payload) - allowed_document_fields
    if unknown_document_fields:
        raise ValueError(
            "Unknown mapping-document fields (secrets are not accepted): "
            + ", ".join(sorted(str(value) for value in unknown_document_fields))
        )

    locations = payload.get("locations")
    if not isinstance(locations, list) or not locations:
        raise ValueError("Mapping must contain a non-empty locations array.")

    keys = set()
    for location in locations:
        if not isinstance(location, dict):
            raise ValueError("Every location entry must be a JSON object.")
        unknown = set(location) - _ALLOWED_LOCATION_FIELDS
        if unknown:
            raise ValueError(
                "Unknown storage-location fields (credentials are never accepted): "
                + ", ".join(sorted(unknown))
            )
        if not location.get("location_key") or not location.get("backend"):
            raise ValueError("Every location requires location_key and backend.")
        if not isinstance(location["location_key"], str) or not isinstance(
            location["backend"], str
        ):
            raise ValueError("location_key and backend must be text values.")

        location_key = location["location_key"]
        if (
            location_key != location_key.strip()
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", location_key) is None
        ):
            raise ValueError(f"Invalid storage location key: {location_key!r}.")
        backend = location["backend"].strip().lower()
        if backend not in {"local", "oci"}:
            raise ValueError("Only local and oci storage locations can be mapped.")
        if location_key in keys:
            raise ValueError("Duplicate location_key in mapping document.")
        keys.add(location_key)

        if "is_legacy" in location and not isinstance(location["is_legacy"], bool):
            raise ValueError("is_legacy must be a JSON boolean.")
        if backend == "local":
            if not isinstance(location.get("local_root"), str) or not location["local_root"].strip():
                raise ValueError("A local mapping requires the exact historical local_root.")
            if any(location.get(name) for name in (
                "oci_namespace", "oci_bucket", "oci_endpoint", "oci_region",
                "cdn_base_url", "credentials_profile",
            )):
                raise ValueError("Local locations cannot contain OCI location fields.")
        else:
            if not all(
                isinstance(location.get(name), str) and location[name].strip()
                for name in ("oci_namespace", "oci_bucket", "oci_endpoint", "oci_region")
            ):
                raise ValueError(
                    "An OCI mapping requires namespace, bucket, endpoint and region."
                )
            if location.get("local_root") or location.get("local_url_prefix"):
                raise ValueError("OCI locations cannot contain local filesystem fields.")

    numeric_id_fields = {"chunk_location_by_id", "property_photo_location_by_id"}
    for field in (
        "media_location_by_public_id",
        "upload_session_location_by_public_id",
        "chunk_location_by_id",
        "property_photo_location_by_id",
    ):
        mapping = payload.get(field, {})
        if not isinstance(mapping, dict):
            raise ValueError(f"{field} must be a JSON object.")
        canonical_ids = set()
        for key, value in mapping.items():
            if not isinstance(value, str) or not value or value != value.strip():
                raise ValueError(f"{field} location values must be exact non-empty location keys.")
            if field in numeric_id_fields:
                if isinstance(key, bool):
                    raise ValueError(f"{field} keys must be positive database row IDs.")
                try:
                    canonical_id = int(key)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{field} keys must be positive database row IDs.") from exc
                if canonical_id <= 0 or str(canonical_id) != str(key):
                    raise ValueError(f"{field} keys must be canonical positive integer IDs.")
            else:
                if not isinstance(key, str) or not key.strip() or key != key.strip():
                    raise ValueError(f"{field} keys must be exact public ID strings.")
                canonical_id = key
            if canonical_id in canonical_ids:
                raise ValueError(f"{field} contains duplicate identifiers after normalization.")
            canonical_ids.add(canonical_id)
        unknown_locations = set(mapping.values()) - keys
        if unknown_locations:
            raise ValueError(
                f"{field} refers to locations not declared in locations: "
                + ", ".join(sorted(unknown_locations))
            )
    return payload


def _record_exists_in_location(
    backend,
    key: str,
    label: str,
    *,
    version_id: str | None = None,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    expected_content_type: str | None = None,
) -> dict:
    """Verify the exact object version and its content before mapping a row."""
    import hashlib

    if not isinstance(key, str) or not key.strip():
        raise ValueError(f"{label} has no stored object key; refusing to map it.")

    try:
        exists = backend.exists(key, version_id=version_id)
    except TypeError:
        if version_id:
            raise RuntimeError(
                f"{label} backend cannot verify its pinned object version."
            )
        exists = backend.exists(key)
    if not exists:
        identity = f" (version {version_id})" if version_id else ""
        raise RuntimeError(
            f"{label} object{identity} was not found at the declared storage location."
        )

    metadata = backend.get_metadata(key, version_id=version_id)
    actual_size = metadata.get("ContentLength")
    if actual_size is None:
        raise RuntimeError(f"{label} object metadata has no content length.")
    actual_size = int(actual_size)
    if expected_size is not None and actual_size != int(expected_size):
        raise RuntimeError(
            f"{label} size mismatch: database={expected_size}, object={actual_size}."
        )

    actual_content_type = (
        (metadata.get("ContentType") or "").split(";", 1)[0].strip().lower()
    )
    expected_type = (
        (expected_content_type or "").split(";", 1)[0].strip().lower()
    )
    if expected_type and actual_content_type and expected_type != actual_content_type:
        raise RuntimeError(
            f"{label} content-type mismatch: database={expected_type}, "
            f"object={actual_content_type}."
        )

    actual_version_id = metadata.get("VersionId")
    if version_id and actual_version_id and actual_version_id != version_id:
        raise RuntimeError(f"{label} provider returned a different object version.")

    stream = backend.get_raw(key, version_id=version_id)
    digest = hashlib.sha256()
    bytes_read = 0
    try:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
            bytes_read += len(block)
    finally:
        close_stream = getattr(stream, "close", None)
        if callable(close_stream):
            close_stream()

    if bytes_read != actual_size:
        raise RuntimeError(
            f"{label} streamed byte count does not match object metadata."
        )

    actual_sha256 = digest.hexdigest()
    if expected_sha256 and actual_sha256.lower() != str(expected_sha256).strip().lower():
        raise RuntimeError(f"{label} SHA-256 mismatch; refusing to map it.")

    return {
        "bytes_verified": bytes_read,
        "sha256": actual_sha256,
        "version_id": actual_version_id or version_id,
        "content_type": actual_content_type or None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mapping",
        required=True,
        type=Path,
        help="Protected operator-generated JSON mapping file (never commit it).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist the explicit mappings. Without this flag the command is read-only.",
    )
    parser.add_argument(
        "--confirm-database",
        help="Exact PostgreSQL database name required together with --apply.",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Additional explicit acknowledgement required when APP_ENV is prod.",
    )
    args = parser.parse_args()

    try:
        mapping = _load_mapping(args.mapping)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))

    app = create_app()
    with app.app_context():
        from sqlalchemy import text

        database_name = db.session.execute(
            text("SELECT current_database()")
        ).scalar_one()
        environment = str(
            os.getenv("APP_ENV")
            or app.config.get("APP_ENV")
            or app.config.get("ENVIRONMENT")
            or ""
        ).strip().lower()

        counts = {
            "locations": len(mapping["locations"]),
            "media_public_ids": len(mapping.get("media_location_by_public_id", {})),
            "upload_sessions": len(
                mapping.get("upload_session_location_by_public_id", {})
            ),
            "chunks": len(mapping.get("chunk_location_by_id", {})),
            "property_photos": len(
                mapping.get("property_photo_location_by_id", {})
            ),
        }
        print(json.dumps({
            "database": database_name,
            "environment": environment or "unspecified",
            "mode": "apply" if args.apply else "read-only-plan",
            "mapping_counts": counts,
            "object_changes": 0,
        }, indent=2))

        if not args.apply:
            print(
                "Read-only plan only. No location rows or media records were changed. "
                "Add --apply and --confirm-database with the exact database name "
                "only after the mapping and physical object locations have been reviewed."
            )
            return 0

        if args.confirm_database != database_name:
            raise RuntimeError(
                "--confirm-database must exactly match the connected database name."
            )
        if environment in {"prod", "production"} and not args.allow_production:
            raise RuntimeError(
                "Production apply requires the additional --allow-production acknowledgement."
            )

        from app.accommodation.models.property import PropertyPhoto
        from app.media.models import (
            Media,
            MediaUploadChunk,
            MediaUploadSession,
        )
        from app.media.storage.registry import (
            backfill_legacy_storage_locations,
            build_storage_backend,
            register_storage_location,
        )

        db.session.rollback()
        registered = {}
        verified_objects = []
        try:
            # Do not let LocalStorageBackend.exists() create a missing path as
            # a side effect of verifying a historical mapping.
            for location_data in mapping["locations"]:
                if location_data["backend"].strip().lower() == "local":
                    local_root = Path(
                        os.path.expanduser(location_data.get("local_root") or "")
                    )
                    if not local_root.is_dir():
                        raise RuntimeError(
                            "Historical local media root is not an existing directory: "
                            + str(local_root)
                        )

            for location_data in mapping["locations"]:
                location = register_storage_location(**location_data)
                registered[location.location_key] = location

            for public_id, location_key in mapping.get(
                "media_location_by_public_id", {}
            ).items():
                row = db.session.query(Media).filter_by(
                    public_id=public_id
                ).one_or_none()
                if row is None:
                    raise LookupError(f"Media row not found: {public_id}")
                location = registered[location_key]
                if str(row.storage_backend or "").lower() != location.backend:
                    raise ValueError(
                        f"Media backend mismatch for {public_id}: "
                        f"{row.storage_backend!r} vs {location.backend!r}"
                    )
                if not row.storage_key:
                    raise ValueError(
                        f"Media {public_id} has no object key; URL-only media cannot be location-mapped."
                    )
                verification = _record_exists_in_location(
                    build_storage_backend(location),
                    row.storage_key,
                    f"Media {public_id}",
                    version_id=row.storage_version_id,
                    expected_size=row.file_size,
                    expected_sha256=row.sha256_hash,
                    expected_content_type=row.mime_type,
                )
                verified_objects.append({
                    "record_type": "media",
                    "record_id": public_id,
                    **verification,
                })

            for chunk_id, location_key in mapping.get(
                "chunk_location_by_id", {}
            ).items():
                row = db.session.get(MediaUploadChunk, int(chunk_id))
                if row is None:
                    raise LookupError(f"Upload chunk row not found: {chunk_id}")
                verification = _record_exists_in_location(
                    build_storage_backend(registered[location_key]),
                    row.storage_key,
                    f"Upload chunk {chunk_id}",
                    version_id=row.storage_version_id,
                    expected_size=row.file_size,
                    expected_sha256=row.sha256_hash,
                )
                verified_objects.append({
                    "record_type": "upload_chunk",
                    "record_id": int(chunk_id),
                    **verification,
                })

            for photo_id, location_key in mapping.get(
                "property_photo_location_by_id", {}
            ).items():
                row = db.session.get(PropertyPhoto, int(photo_id))
                if row is None:
                    raise LookupError(
                        f"Accommodation photo row not found: {photo_id}"
                    )
                verification = _record_exists_in_location(
                    build_storage_backend(registered[location_key]),
                    row.storage_key,
                    f"Accommodation photo {photo_id}",
                    expected_size=row.file_size,
                    expected_content_type=row.mime_type,
                )
                verified_objects.append({
                    "record_type": "property_photo",
                    "record_id": int(photo_id),
                    **verification,
                })

            session_map = mapping.get(
                "upload_session_location_by_public_id", {}
            )
            for public_id in session_map:
                row = db.session.query(MediaUploadSession).filter_by(
                    public_id=public_id
                ).one_or_none()
                if row is None:
                    raise LookupError(f"Upload session not found: {public_id}")

            summary = backfill_legacy_storage_locations(
                media_location_by_public_id=mapping.get(
                    "media_location_by_public_id", {}
                ),
                upload_session_location_by_public_id=session_map,
                chunk_location_by_id={
                    int(key): value
                    for key, value in mapping.get(
                        "chunk_location_by_id", {}
                    ).items()
                },
                property_photo_location_by_id={
                    int(key): value
                    for key, value in mapping.get(
                        "property_photo_location_by_id", {}
                    ).items()
                },
                assume_legacy_chunks_match_session=False,
            )
        except Exception:
            db.session.rollback()
            raise

        print(json.dumps({
            "database": database_name,
            "result": summary,
            "verified_objects": verified_objects,
            "verified_object_count": len(verified_objects),
            "note": (
                "Unmapped rows remain unchanged and fail closed. "
                "No objects were copied, deleted, or rewritten."
            ),
        }, indent=2))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Media storage backfill stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)
