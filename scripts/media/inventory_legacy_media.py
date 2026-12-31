"""Build a protected, read-only inventory for historical media mapping.

The report deliberately omits raw legacy pointers and signed URL query strings.
It includes stable row identifiers, ownership references, pointer classification,
and SHA-256 fingerprints so operators can reconcile records without exporting
names, email addresses, document numbers, or access tokens.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app
from app.extensions import db


_MEDIA_ROUTE_RE = re.compile(
    r"/api/media/([0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})(?:/|$)",
    re.IGNORECASE,
)
_WINDOWS_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _pointer_kind(value: str) -> tuple[str, str | None]:
    """Classify a pointer without assuming that it identifies a live object."""
    text = value.strip()
    media_match = _MEDIA_ROUTE_RE.search(text)
    if media_match:
        return "media_id_reference", media_match.group(1).lower()

    parsed = urlsplit(text)
    if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
        return "external_url", None
    if _WINDOWS_PATH_RE.match(text):
        return "filesystem_path", None
    if text.startswith("/"):
        return "application_or_absolute_path", None
    if "/" in text or "\\" in text:
        return "object_key_or_relative_path", None
    return "opaque_reference", None


def _safe_pointer_preview(value: str) -> str:
    """Return a query-, fragment-, and credential-free preview for review."""
    text = value.strip()
    parsed = urlsplit(text)
    if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
        host = parsed.hostname
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme.lower(), host, parsed.path, "", ""))
    # For path-like references, strip URL query/fragment without normalising
    # the actual source string used to calculate the fingerprint.
    return text.split("#", 1)[0].split("?", 1)[0][:500]


def _pointer_record(
    *,
    table: str,
    record_id: int | str,
    owners: dict,
    field: str,
    value_path: str,
    value: str,
) -> dict:
    kind, media_public_id = _pointer_kind(value)
    return {
        "table": table,
        "record_id": record_id,
        "owner_refs": owners,
        "field": field,
        "value_path": value_path,
        "kind": kind,
        "media_public_id": media_public_id,
        "safe_preview": _safe_pointer_preview(value),
        "reference_sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
    }


def _looks_like_pointer(value: str) -> bool:
    text = value.strip()
    kind, _media_id = _pointer_kind(text)
    return kind != "opaque_reference" or bool(
        re.search(r"\.(?:jpe?g|png|webp|gif|pdf|heic|docx?|xlsx?)$", text, re.IGNORECASE)
    )


def _string_leaves(value, prefix: str = ""):
    """Yield pointer-like string leaves, excluding unrelated JSON labels/captions."""
    if isinstance(value, str):
        if value.strip() and _looks_like_pointer(value):
            yield prefix or "$", value
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from _string_leaves(child, f"{prefix}[{index}]")
    elif isinstance(value, dict):
        pointer_key = re.compile(
            r"(?:^(?:url|uri|path|file|image|photo|document|src|storage_key|"
            r"media_id|media_ref|media_reference)$|"
            r"_(?:url|uri|path|file|storage_key|media_id|media_ref|media_reference)$)",
            re.IGNORECASE,
        )
        for key, child in value.items():
            child_path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(child, str):
                if pointer_key.search(str(key)) or _looks_like_pointer(child):
                    yield from _string_leaves(child, child_path)
            elif isinstance(child, (dict, list, tuple)):
                yield from _string_leaves(child, child_path)


def _build_legacy_pointer_inventory() -> list[dict]:
    from app.accommodation.models.guest_identity import GuestIdentityProfile
    from app.accommodation.models.guest_registration import GuestRegistration
    from app.accommodation.models.property import Property, PropertyPhoto
    from app.accommodation.models.property_document import PropertyDocument
    from app.feed.models import Advertisement, Post
    from app.identity.individuals.individual_document import IndividualKYCDocument
    from app.identity.models.kyb import OrganisationKYBDocument
    from app.identity.models.licence_document import OrganisationDocument
    from app.identity.models.user import User
    from app.events.models import Event
    from app.kyc.models import KycRecord
    from app.profile.models import UserProfile
    from app.transport.models import DriverProfile, Vehicle

    records: list[dict] = []

    def add_direct(model, fields: tuple[str, ...], owner_fields: tuple[str, ...]):
        for row in db.session.query(model).yield_per(500):
            owners = {
                name: getattr(row, name, None)
                for name in owner_fields
                if getattr(row, name, None) is not None
            }
            for field in fields:
                value = getattr(row, field, None)
                if isinstance(value, str) and value.strip():
                    records.append(_pointer_record(
                        table=model.__tablename__,
                        record_id=row.id,
                        owners=owners,
                        field=field,
                        value_path="$",
                        value=value,
                    ))

    def add_json(model, fields: tuple[str, ...], owner_fields: tuple[str, ...]):
        for row in db.session.query(model).yield_per(500):
            owners = {
                name: getattr(row, name, None)
                for name in owner_fields
                if getattr(row, name, None) is not None
            }
            for field in fields:
                value = getattr(row, field, None)
                for value_path, pointer in _string_leaves(value):
                    records.append(_pointer_record(
                        table=model.__tablename__,
                        record_id=row.id,
                        owners=owners,
                        field=field,
                        value_path=value_path,
                        value=pointer,
                    ))

    # Identity and compliance documents.
    add_direct(
        KycRecord,
        ("document_url", "selfie_url", "front_image_url", "back_image_url"),
        ("user_id",),
    )
    add_direct(IndividualKYCDocument, ("file_path",), ("user_id",))
    add_direct(UserProfile, ("id_document_url", "avatar_url"), ("user_id",))
    add_direct(
        GuestRegistration,
        ("id_document_url",),
        ("booking_id", "guest_user_id"),
    )
    add_direct(
        GuestIdentityProfile,
        ("document_image",),
        ("user_id",),
    )
    add_direct(OrganisationDocument, ("storage_key",), ("organisation_id",))
    add_direct(OrganisationKYBDocument, ("storage_key",), ("organisation_id",))
    add_direct(
        PropertyDocument,
        ("file_url",),
        ("property_id", "host_user_id"),
    )
    add_direct(
        Post,
        ("media_url",),
        ("author_id", "author_type", "source_module", "source_item_id"),
    )
    add_direct(
        Advertisement,
        ("image_url",),
        ("advertiser_id", "source_module"),
    )

    # Events may carry older poster/gallery references inside their JSON metadata.
    add_json(
        Event,
        ("event_metadata",),
        ("public_id", "current_owner_type", "current_owner_id", "organizer_id"),
    )

    # Transport and accommodation galleries/documents held in JSON or columns.
    add_json(Vehicle, ("photo_urls", "document_urls"), ("owner_type", "owner_id"))
    add_direct(Property, ("main_image",), ("owner_user_id", "owner_org_id"))
    add_json(Property, ("gallery",), ("owner_user_id", "owner_org_id"))
    add_direct(PropertyPhoto, ("storage_key",), ("property_id",))

    # Driver licence evidence is nested on DriverProfile, not User.
    for row in db.session.query(DriverProfile).yield_per(500):
        metadata = row.driver_metadata if isinstance(row.driver_metadata, dict) else {}
        pointer = metadata.get("licence_document_url")
        if isinstance(pointer, str) and pointer.strip():
            records.append(_pointer_record(
                table=DriverProfile.__tablename__,
                record_id=row.id,
                owners={"user_id": row.user_id},
                field="driver_metadata",
                value_path="licence_document_url",
                value=pointer,
            ))

    records.sort(key=lambda item: (
        item["table"], str(item["record_id"]), item["field"], item["value_path"]
    ))
    return records


def _build_inventory(database_name: str, environment: str) -> dict:
    from app.media.models import Media, MediaStorageLocation, MediaUploadChunk, MediaUploadSession
    from app.accommodation.models.property import PropertyPhoto

    unresolved_media = []
    for row in db.session.query(Media).filter(
        Media.storage_location_key.is_(None),
        Media.storage_backend.in_(("local", "oci")),
        Media.storage_key.isnot(None),
    ).yield_per(500):
        unresolved_media.append({
            "public_id": row.public_id,
            "module": row.module,
            "entity_id": row.entity_id,
            "storage_backend": row.storage_backend,
            "storage_key": row.storage_key,
            "storage_version_id": row.storage_version_id,
            "file_size": row.file_size,
            "mime_type": row.mime_type,
            "sha256": row.sha256_hash,
            "status": row.status,
        })

    non_object_media = []
    for row in db.session.query(Media).filter(
        Media.storage_location_key.is_(None),
    ).filter(
        (Media.storage_backend.notin_(("local", "oci")))
        | (Media.storage_key.is_(None))
    ).yield_per(500):
        non_object_media.append({
            "public_id": row.public_id,
            "module": row.module,
            "entity_id": row.entity_id,
            "storage_backend": row.storage_backend,
            "media_type": row.media_type,
            "status": row.status,
            "has_legacy_urls": bool(row.urls),
            "classification": "not_mappable_as_object_without_additional_evidence",
        })

    unresolved_sessions = []
    for row in db.session.query(MediaUploadSession).filter(
        MediaUploadSession.storage_location_key.is_(None)
    ).yield_per(500):
        unresolved_sessions.append({
            "public_id": row.public_id,
            "module": row.module,
            "entity_id": row.entity_id,
            "status": row.status,
            "total_chunks": row.total_chunks,
        })

    unresolved_chunks = []
    for row in db.session.query(MediaUploadChunk).filter(
        MediaUploadChunk.storage_location_key.is_(None)
    ).yield_per(500):
        unresolved_chunks.append({
            "id": row.id,
            "session_id": row.session_id,
            "storage_key": row.storage_key,
            "storage_version_id": row.storage_version_id,
            "file_size": row.file_size,
            "sha256": row.sha256_hash,
        })

    unresolved_photos = []
    for row in db.session.query(PropertyPhoto).filter(
        PropertyPhoto.storage_location_key.is_(None)
    ).yield_per(500):
        unresolved_photos.append({
            "id": row.id,
            "property_id": row.property_id,
            "storage_key": row.storage_key,
            "file_size": row.file_size,
            "mime_type": row.mime_type,
        })

    locations = []
    for row in db.session.query(MediaStorageLocation).order_by(
        MediaStorageLocation.location_key
    ).yield_per(500):
        locations.append({
            "location_key": row.location_key,
            "backend": row.backend,
            "local_root": row.local_root,
            "local_url_prefix": row.local_url_prefix,
            "oci_namespace": row.oci_namespace,
            "oci_bucket": row.oci_bucket,
            "oci_endpoint": row.oci_endpoint,
            "oci_region": row.oci_region,
            "cdn_base_url": row.cdn_base_url,
            "credentials_profile": row.credentials_profile,
            "is_legacy": row.is_legacy,
        })

    legacy_pointers = _build_legacy_pointer_inventory()
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "database": database_name,
        "environment": environment or "unspecified",
        "registered_locations": locations,
        "unmapped_storage_rows": {
            "media": unresolved_media,
            "non_object_media": non_object_media,
            "upload_sessions": unresolved_sessions,
            "chunks": unresolved_chunks,
            "property_photos": unresolved_photos,
        },
        "legacy_pointer_inventory": legacy_pointers,
        "counts": {
            "registered_locations": len(locations),
            "unmapped_media_objects": len(unresolved_media),
            "non_object_media": len(non_object_media),
            "unmapped_upload_sessions": len(unresolved_sessions),
            "unmapped_chunks": len(unresolved_chunks),
            "unmapped_property_photos": len(unresolved_photos),
            "legacy_pointer_values": len(legacy_pointers),
        },
        "safety": {
            "read_only": True,
            "objects_read": False,
            "database_rows_changed": 0,
            "raw_legacy_pointers_exported": False,
            "signed_query_strings_exported": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="New protected inventory JSON file; existing files are never overwritten.",
    )
    args = parser.parse_args()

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

        output_path = args.output.expanduser()
        if output_path.exists():
            parser.error("Output already exists; choose a new protected file path.")
        if not output_path.parent.is_dir():
            parser.error("Output directory must already exist and be access-controlled.")

        inventory = _build_inventory(database_name, environment)
        serialized = json.dumps(inventory, indent=2, sort_keys=True) + "\n"

        # Create atomically and restrict permissions on POSIX. The report still
        # contains operational identifiers and storage keys and must be protected.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        descriptor = os.open(str(output_path), flags, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file_obj:
                file_obj.write(serialized)
        except Exception:
            try:
                output_path.unlink(missing_ok=True)
            finally:
                raise

        print(json.dumps({
            "result": "inventory_created",
            "path": str(output_path),
            "database": database_name,
            "environment": environment or "unspecified",
            "counts": inventory["counts"],
            "report_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
            "database_rows_changed": 0,
            "objects_read_or_changed": 0,
            "note": "Protect this report; it contains operational row identifiers and storage keys.",
        }, indent=2))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Legacy media inventory stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)
