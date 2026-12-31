"""Regression tests for user-facing KYC upload validation failures."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from flask import Flask, get_flashed_messages

from app.kyc import routes as kyc_routes
from app.kyc.routes import kyc_bp, verify_upload


def test_kyb_storage_reference_checksum_uses_sha256():
    """KYB reference fingerprints must use full-strength SHA-256."""
    import hashlib
    from app.identity.models.kyb import kyb_storage_reference_checksum

    reference = "/api/media/files/kyc/organisation/registration-certificate.pdf"
    checksum = kyb_storage_reference_checksum(reference)

    assert checksum == hashlib.sha256(reference.encode("utf-8")).hexdigest()
    assert len(checksum) == 64

    with pytest.raises(ValueError):
        kyb_storage_reference_checksum("")


def test_disallowed_document_type_redirects_with_validation_message(monkeypatch):
    """A rejected file type must not turn the upload form into a 500 response."""
    test_app = Flask(__name__)
    test_app.secret_key = "test-secret"
    test_app.register_blueprint(kyc_bp)

    fake_user = SimpleNamespace(id=1, public_id="user-public-id")
    query = MagicMock()
    query.filter_by.return_value.order_by.return_value.all.return_value = []
    monkeypatch.setattr(kyc_routes.KycRecord, "query", query)
    monkeypatch.setattr(kyc_routes, "current_user", fake_user)
    monkeypatch.setattr(kyc_routes, "_get_user_organisations", lambda: [])
    monkeypatch.setattr(kyc_routes, "is_acting_as_organization", lambda: False)
    monkeypatch.setattr(
        kyc_routes,
        "_save_uploaded_file",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            ValueError("File type 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' is not allowed for kyc.")
        ),
    )

    handler = verify_upload
    while hasattr(handler, "__wrapped__"):
        handler = handler.__wrapped__

    with test_app.test_request_context(
        "/kyc/verify/upload",
        method="POST",
        data={
            "kyc_type": "individual",
            "id_type": "national_id",
            "id_number": "CM1234567890",
            "kyc_doc_file": (
                BytesIO(b"not-a-supported-document"),
                "identity.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ),
        },
        content_type="multipart/form-data",
    ):
        response = handler()
        messages = get_flashed_messages(with_categories=True)

    assert response.status_code == 302
    assert any("not allowed" in message for _, message in messages)


def _unwrap_route(handler):
    while hasattr(handler, "__wrapped__"):
        handler = handler.__wrapped__
    return handler


def test_address_proof_upload_uses_private_media_reference(app, monkeypatch):
    """Address proof is stored by the KYC media pipeline, not as a pasted URL."""
    captured = {}
    fake_user = SimpleNamespace(id=44, public_id="address-proof-user")
    media_reference = "/api/media/11111111-1111-4111-8111-111111111111/original"

    def fake_save(file_storage, doc_key, *, process_async=True):
        captured["file_name"] = file_storage.filename
        captured["doc_key"] = doc_key
        captured["process_async"] = process_async
        return media_reference

    monkeypatch.setattr(kyc_routes, "current_user", fake_user)
    monkeypatch.setattr(kyc_routes, "_save_uploaded_file", fake_save)
    monkeypatch.setattr(
        kyc_routes.KycService,
        "submit_kyc",
        lambda **kwargs: captured.update(submission=kwargs),
    )

    handler = _unwrap_route(kyc_routes.verify_address)
    with app.test_request_context(
        "/kyc/verify/address",
        method="POST",
        data={
            "address_proof_file": (BytesIO(b"%PDF-1.4 address proof"), "utility-bill.pdf", "application/pdf"),
            "address_line1": "Plot 10",
            "address_line2": "Nakasero",
            "city": "Kampala",
            "state": "Central",
            "postal_code": "256",
            "country": "UG",
        },
        content_type="multipart/form-data",
    ):
        response = handler()

    assert response.status_code == 302
    assert response.location.rstrip("/").endswith("/kyc")
    assert captured["file_name"] == "utility-bill.pdf"
    assert captured["doc_key"] == "address_proof"
    assert captured["process_async"] is False
    assert captured["is_public"] is False
    assert captured["submission"]["document_url"] == media_reference
    assert captured["submission"]["record_type"] == "address_verification"
    assert captured["submission"]["user_id"] == fake_user.id


def test_address_proof_rejects_pasted_external_url_without_upload(app, monkeypatch):
    """The address-proof form must not persist a provider URL outside Media."""
    fake_user = SimpleNamespace(id=45, public_id="address-proof-user")
    submit_called = []
    monkeypatch.setattr(kyc_routes, "current_user", fake_user)
    monkeypatch.setattr(
        kyc_routes.KycService,
        "submit_kyc",
        lambda **kwargs: submit_called.append(kwargs),
    )

    handler = _unwrap_route(kyc_routes.verify_address)
    with app.test_request_context(
        "/kyc/verify/address",
        method="POST",
        data={
            "document_url": "https://external.example/utility-bill.pdf",
            "address_line1": "Plot 10",
            "city": "Kampala",
            "country": "UG",
        },
    ):
        response = handler()
        messages = get_flashed_messages(with_categories=True)

    assert response.status_code == 302
    assert response.location.endswith("/kyc/verify/address")
    assert submit_called == []
    assert any("Upload a proof-of-address document" in message for _, message in messages)



def test_kyc_upload_helper_sets_private_media_and_recorded_location_flags(app, monkeypatch):
    """All web KYC uploads, including address proof, are private Media objects."""
    captured = {}
    fake_user = SimpleNamespace(id=46, public_id="private-kyc-user")

    def fake_upload_photo(**kwargs):
        captured.update(kwargs)
        return {"raw_url": "/api/media/22222222-2222-4222-8222-222222222222/original"}

    monkeypatch.setattr(kyc_routes, "current_user", fake_user)
    monkeypatch.setattr(kyc_routes.MediaService, "upload_photo", fake_upload_photo)

    with app.test_request_context("/kyc/verify/address"):
        result = kyc_routes._save_uploaded_file(
            SimpleNamespace(filename="address-proof.pdf"),
            "address_proof",
            process_async=False,
        )

    assert result == "/api/media/22222222-2222-4222-8222-222222222222/original"
    assert captured["module"] == "kyc"
    assert captured["entity_id"] == fake_user.public_id
    assert captured["uploader_user_id"] == fake_user.id
    assert captured["process_async"] is False
    assert captured["is_public"] is False



def test_organisation_kyb_rejects_external_document_urls(app):
    """New KYB submissions cannot persist provider URLs outside the Media registry."""
    with app.app_context():
        submitter = SimpleNamespace(id=77, public_id="kyb-submitter")
        with pytest.raises(ValueError, match="external URLs are not accepted"):
            kyc_routes._validate_organisation_kyb_media_reference(
                "https://external.example/registration-certificate.pdf",
                submitter,
            )
        # A valid-looking application Media path on an external host is still
        # an external URL and must not be persisted as a KYB reference.
        with pytest.raises(ValueError, match="external URLs are not accepted"):
            kyc_routes._validate_organisation_kyb_media_reference(
                "https://external.example/api/media/11111111-1111-4111-8111-111111111111/original",
                submitter,
            )


def test_kyc_upload_template_has_no_external_url_or_unlinked_presign_paths():
    """All new KYC/KYB evidence is submitted with its owning compliance record."""
    from pathlib import Path

    template = (
        Path(__file__).resolve().parents[1]
        / "templates"
        / "kyc"
        / "verify_upload.html"
    ).read_text(encoding="utf-8")

    for field in (
        'name="document_url"',
        'name="selfie_url"',
        'name="org_document_url"',
        'name="replacement_url"',
    ):
        assert field not in template
    assert "handlePresignedUpload" not in template
    assert "presign/kyc" not in template



def test_companion_selfie_does_not_fall_back_to_filename(monkeypatch):
    """A missing Media reference must not be persisted as a bare filename."""
    from app.kyc import selfie_pair

    captured = {}

    def fake_upload_photo(**kwargs):
        captured.update(kwargs)
        return {"media_id": None, "raw_url": None}

    monkeypatch.setattr(
        selfie_pair.MediaService,
        "upload_photo",
        fake_upload_photo,
    )
    result = selfie_pair._persist_media(
        SimpleNamespace(filename="phone-selfie.jpg"),
        "selfie-owner-public-id",
        88,
    )

    assert result is None
    assert captured["is_public"] is False
    assert captured["entity_id"] == "selfie-owner-public-id"
    assert captured["uploader_user_id"] == 88
