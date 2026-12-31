"""Regression tests for the protected historical media inventory and mapping gates."""
from io import BytesIO
import json

import pytest

from scripts.media.backfill_storage_locations import (
    _load_mapping,
    _record_exists_in_location,
)
from scripts.media.inventory_legacy_media import (
    _pointer_kind,
    _pointer_record,
    _safe_pointer_preview,
    _string_leaves,
)


class VersionedObjectBackend:
    def __init__(self, payload: bytes, version_id: str = "v-17"):
        self.payload = payload
        self.version_id = version_id
        self.exists_requests = []
        self.read_requests = []

    def exists(self, key, version_id=None):
        self.exists_requests.append((key, version_id))
        return key == "private/raw/file.pdf" and (
            version_id is None or version_id == self.version_id
        )

    def get_metadata(self, key, version_id=None):
        assert key == "private/raw/file.pdf"
        assert version_id in (None, self.version_id)
        return {
            "ContentLength": len(self.payload),
            "ContentType": "application/pdf",
            "VersionId": self.version_id,
        }

    def get_raw(self, key, version_id=None):
        assert key == "private/raw/file.pdf"
        assert version_id in (None, self.version_id)
        self.read_requests.append((key, version_id))
        return BytesIO(self.payload)


def _valid_mapping():
    return {
        "locations": [{
            "location_key": "legacy-local-2026",
            "backend": "local",
            "local_root": "/srv/pamoja/media",
            "local_url_prefix": "/api/media/files",
            "is_legacy": True,
        }],
        "media_location_by_public_id": {
            "00000000-0000-4000-8000-000000000001": "legacy-local-2026"
        },
        "upload_session_location_by_public_id": {},
        "chunk_location_by_id": {"501": "legacy-local-2026"},
        "property_photo_location_by_id": {},
    }


def test_mapping_loader_accepts_explicit_local_location(tmp_path):
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(json.dumps(_valid_mapping()), encoding="utf-8")

    parsed = _load_mapping(mapping_path)

    assert parsed["locations"][0]["location_key"] == "legacy-local-2026"
    assert parsed["chunk_location_by_id"]["501"] == "legacy-local-2026"


def test_mapping_loader_rejects_noncanonical_duplicate_chunk_ids(tmp_path):
    payload = _valid_mapping()
    payload["chunk_location_by_id"] = {
        "501": "legacy-local-2026",
        "0501": "legacy-local-2026",
    }
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="canonical positive integer"):
        _load_mapping(mapping_path)


def test_mapping_loader_rejects_mixed_local_and_oci_location_fields(tmp_path):
    payload = _valid_mapping()
    payload["locations"][0]["oci_bucket"] = "unexpected-bucket"
    mapping_path = tmp_path / "mapping.json"
    mapping_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="cannot contain OCI"):
        _load_mapping(mapping_path)


def test_mapping_verifier_reads_exact_provider_version_and_checks_digest():
    payload = b"%PDF-1.7\nverified historical file\n%%EOF"
    import hashlib

    backend = VersionedObjectBackend(payload)
    result = _record_exists_in_location(
        backend,
        "private/raw/file.pdf",
        "Media public-id",
        version_id="v-17",
        expected_size=len(payload),
        expected_sha256=hashlib.sha256(payload).hexdigest(),
        expected_content_type="application/pdf",
    )

    assert backend.exists_requests == [("private/raw/file.pdf", "v-17")]
    assert backend.read_requests == [("private/raw/file.pdf", "v-17")]
    assert result["bytes_verified"] == len(payload)
    assert result["version_id"] == "v-17"
    assert result["sha256"] == hashlib.sha256(payload).hexdigest()


def test_mapping_verifier_rejects_hash_size_and_version_mismatches():
    payload = b"verified bytes"
    backend = VersionedObjectBackend(payload)

    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        _record_exists_in_location(
            backend,
            "private/raw/file.pdf",
            "Media public-id",
            version_id="v-17",
            expected_sha256="0" * 64,
        )

    with pytest.raises(RuntimeError, match="size mismatch"):
        _record_exists_in_location(
            backend,
            "private/raw/file.pdf",
            "Media public-id",
            version_id="v-17",
            expected_size=len(payload) + 1,
        )

    with pytest.raises(RuntimeError, match="not found"):
        _record_exists_in_location(
            backend,
            "private/raw/file.pdf",
            "Media public-id",
            version_id="missing-version",
        )


def test_legacy_pointer_inventory_redacts_signed_url_secrets():
    value = "https://user:password@cdn.example/private/id.pdf?token=secret&sig=abc#page=2"

    row = _pointer_record(
        table="kyc_records",
        record_id=81,
        owners={"user_id": 12},
        field="document_url",
        value_path="$",
        value=value,
    )

    assert row["kind"] == "external_url"
    assert row["safe_preview"] == "https://cdn.example/private/id.pdf"
    assert "password" not in row["safe_preview"]
    assert "secret" not in row["safe_preview"]
    assert row["reference_sha256"]
    assert "value" not in row


def test_legacy_pointer_inventory_recognizes_application_media_id_routes():
    media_public_id = "12345678-1234-4123-8123-123456789abc"
    kind, resolved_id = _pointer_kind(
        f"/api/media/{media_public_id}/original"
    )

    assert kind == "media_id_reference"
    assert resolved_id == media_public_id


def test_pointer_preview_strips_query_and_fragment_from_relative_reference():
    assert _safe_pointer_preview(
        "/legacy/kyc/document.pdf?download_token=private#page=1"
    ) == "/legacy/kyc/document.pdf"

def test_json_inventory_keeps_media_pointer_values_not_captions():
    source = {
        "caption": "A lovely day at the match",
        "document_type": "passport",
        "media_caption": "A description, not a file reference",
        "poster_image_url": "https://cdn.example/event/poster.jpg?sig=private",
        "assets": [
            "media/hero.webp",
            "not a file label",
            {"document_path": "/srv/private/event/permit.pdf"},
        ],
    }

    leaves = list(_string_leaves(source))

    assert leaves == [
        ("poster_image_url", "https://cdn.example/event/poster.jpg?sig=private"),
        ("assets[0]", "media/hero.webp"),
        ("assets[2].document_path", "/srv/private/event/permit.pdf"),
    ]
