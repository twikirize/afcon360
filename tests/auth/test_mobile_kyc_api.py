"""Security and ownership tests for the Native User KYC API."""
from io import BytesIO
from types import SimpleNamespace

import pytest


def _authenticate_native_user(monkeypatch, user, client="user"):
    from app.auth import mobile_api

    captured = {}

    def require_mobile_context(expected_client=None):
        from flask import jsonify

        captured["expected_client"] = expected_client
        if expected_client and expected_client != client:
            return None, (jsonify({
                "success": False,
                "code": "wrong_mobile_client",
                "message": "This endpoint is not available to this client.",
            }), 403)
        return {"user": user, "record": {"client": client}}, None

    monkeypatch.setattr(mobile_api, "require_mobile_context", require_mobile_context)
    return captured


def _record(user_id=101, **overrides):
    fields = {
        "id": 11,
        "user_id": user_id,
        "is_deleted": False,
        "record_type": "national_id_verification",
        "id_type": "national_id",
        "id_number": "CM1234567890",
        # Simulate a legacy row where the so-called masked column is not masked.
        "id_number_masked": "CM1234567890",
        "document_url": None,
        "selfie_url": None,
        "front_image_url": None,
        "back_image_url": None,
        "status": "pending",
        "compliance_status": "pending",
        "created_at": None,
        "updated_at": None,
        "verified_at": None,
        "expiry_date": None,
        "compliance_reviewed_at": None,
        "compliance_notes": "private internal reviewer comments",
        "raw_response": {"provider_secret": "do-not-return"},
        "user": SimpleNamespace(id=user_id),
        "scope": {},
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _media(user, public_id="media-private-1", storage_key="kyc/user/raw/id.pdf"):
    return SimpleNamespace(
        public_id=public_id,
        module="kyc",
        entity_id=user.public_id,
        uploaded_by=user.id,
        is_public=False,
        is_deleted=False,
        storage_key=storage_key,
        mime_type="application/pdf",
        original_filename="national-id.pdf",
        file_size=1234,
        status="ready",
        urls={},
        created_at=None,
    )


def test_native_kyc_history_is_owner_scoped_and_redacts_sensitive_fields(client, monkeypatch):
    from app.kyc import native_api
    from app.kyc.services import KycService

    user = SimpleNamespace(id=101, public_id="user-public-101")
    other_user_record = _record(user_id=202)
    from datetime import datetime, timezone

    owned_record = _record(
        user_id=user.id,
        status="in_review",
        compliance_status="clarification_requested",
        verified_at=datetime.now(timezone.utc),
    )
    _authenticate_native_user(monkeypatch, user)
    monkeypatch.setattr(
        KycService,
        "get_user_kyc",
        staticmethod(lambda _user_id: [owned_record, other_user_record]),
    )
    monkeypatch.setattr(native_api, "_get_owned_private_media", lambda _user: [])

    response = client.get(
        "/api/mobile/v1/kyc",
        headers={"Authorization": "Bearer native-user-token"},
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["success"] is True
    assert len(body["data"]["records"]) == 1
    item = body["data"]["records"][0]
    assert item["id_number_masked"] == "CM********90"
    assert item["status"] == "in_review"
    assert item["compliance_status"] == "clarification_requested"
    assert item["verified_at"] is None
    assert "id_number" not in item
    serialized = response.get_data(as_text=True)
    assert "CM1234567890" not in serialized
    assert "private internal reviewer comments" not in serialized
    assert "provider_secret" not in serialized
    assert "user_id" not in serialized
    assert response.headers["Cache-Control"] == "no-store"


def test_native_kyc_route_requires_user_client_context(client, monkeypatch):
    user = SimpleNamespace(id=101, public_id="user-public-101")
    captured = _authenticate_native_user(monkeypatch, user, client="driver")

    response = client.get(
        "/api/mobile/v1/kyc",
        headers={"Authorization": "Bearer native-driver-token"},
    )

    assert captured["expected_client"] == "user"
    # The bearer guard owns client rejection; the KYC route does not run for Driver.
    assert response.status_code == 403
    assert response.get_json()["code"] == "wrong_mobile_client"


def test_native_kyc_document_access_streams_only_record_linked_private_media(
    client, monkeypatch
):
    from app.kyc import native_api
    from app.audit.forensic_audit import ForensicAuditService
    from app.media import storage as storage_module

    user = SimpleNamespace(id=101, public_id="user-public-101")
    media = _media(user)
    record = _record(
        user_id=user.id,
        document_url="/api/media/files/kyc/user/raw/id.pdf",
        scope={"_native_kyc_media_v1": {"document": media.public_id}},
    )
    _authenticate_native_user(monkeypatch, user)
    monkeypatch.setattr(native_api, "_get_user_records", lambda _user: [record])
    monkeypatch.setattr(native_api, "_get_owned_private_media", lambda _user: [media])
    monkeypatch.setattr(ForensicAuditService, "log_attempt", staticmethod(lambda **_kw: "audit-1"))
    monkeypatch.setattr(ForensicAuditService, "log_completion", staticmethod(lambda **_kw: None))

    class FakeStorage:
        def get_raw(self, storage_key):
            assert storage_key == media.storage_key
            return BytesIO(b"private-identity-document")

    monkeypatch.setattr(storage_module, "get_storage_backend_for_media", lambda _media: FakeStorage())

    denied = client.get(
        "/api/mobile/v1/kyc/documents/not-linked-to-record",
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert denied.status_code == 404

    allowed = client.get(
        f"/api/mobile/v1/kyc/documents/{media.public_id}?download=1",
        headers={"Authorization": "Bearer native-user-token"},
    )
    assert allowed.status_code == 200
    assert allowed.data == b"private-identity-document"
    assert allowed.headers["Cache-Control"] == "private, no-store"
    assert allowed.headers["X-Content-Type-Options"] == "nosniff"
    assert allowed.headers["Content-Disposition"].startswith("attachment;")


def test_native_kyc_initial_submission_uses_authenticated_owner_and_private_media(
    client, app, monkeypatch
):
    from app.auth import mobile_api
    from app.kyc import native_api
    from app.kyc.services import KycService

    user = SimpleNamespace(id=101, public_id="user-public-101")
    _authenticate_native_user(monkeypatch, user)
    monkeypatch.setattr(native_api, "_accepted_document_types", lambda: {"national_id"})
    monkeypatch.setattr(native_api, "_canonical_id_number", lambda _user, _id_type: "CANONICAL-NIN-123")
    monkeypatch.setattr(native_api, "_get_user_records", lambda _user: [])
    document = _media(user, "media-doc", "kyc/user/raw/nin.pdf")
    selfie = SimpleNamespace(**{
        **vars(_media(user, "media-selfie", "kyc/user/raw/selfie.jpg")),
        "mime_type": "image/jpeg",
        "original_filename": "selfie.jpg",
    })

    def upload(_file, _user, key):
        return (document, document.public_id, True) if key == "document" else (
            selfie, selfie.public_id, True
        )

    monkeypatch.setattr(native_api, "_upload_private_kyc_file", upload)
    captured = {}

    def submit_kyc(**kwargs):
        captured.update(kwargs)
        return _record(
            user_id=user.id,
            record_type=kwargs["record_type"],
            id_type=kwargs["id_type"],
            id_number=kwargs["id_number"],
            id_number_masked="CA********23",
            document_url=kwargs["document_url"],
            selfie_url=kwargs["selfie_url"],
            scope=kwargs["scope"],
            status="pending",
        )

    monkeypatch.setattr(KycService, "submit_kyc", staticmethod(submit_kyc))

    response = client.post(
        "/api/mobile/v1/kyc",
        data={
            "id_type": "national_id",
            "id_number": "CLIENT-SUPPLIED-VALUE-MUST-NOT-OVERRIDE-CANONICAL",
            "document": (BytesIO(b"%PDF-1.7 dummy document"), "nin.pdf"),
            "selfie": (BytesIO(b"fake-jpeg-bytes"), "selfie.jpg"),
        },
        headers={"Authorization": "Bearer native-user-token"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 201
    assert captured["user_id"] == user.id
    assert captured["id_number"] == "CANONICAL-NIN-123"
    assert captured["scope"]["_native_kyc_media_v1"] == {
        "document": "media-doc",
        "selfie": "media-selfie",
    }
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json()["data"]["documents"]["document"]["available"] is True
    assert "CANONICAL-NIN-123" not in response.get_data(as_text=True)


def test_native_kyc_document_binding_does_not_accept_an_unrelated_media_url():
    from app.kyc.native_api import _record_references_media

    user = SimpleNamespace(id=101, public_id="user-public-101")
    record = _record(
        user_id=user.id,
        document_url="/api/media/files/kyc/user/raw/other.pdf",
        scope={"_native_kyc_media_v1": {"document": "media-right"}},
    )
    unrelated_media = _media(user, "media-wrong", "kyc/user/raw/other.pdf")

    assert _record_references_media(record, "document", unrelated_media) is False



def test_native_kyc_replacement_consumes_the_owner_bound_request(client, monkeypatch):
    from datetime import datetime, timezone

    from app.audit.forensic_audit import ForensicAuditService
    from app.kyc import native_api
    from app.kyc.models import KycRecord
    from app.kyc.reupload import make_reupload_token, set_individual_reupload_request
    from app.kyc.services import KycService

    invalidated_users = []
    monkeypatch.setattr(
        KycService,
        "invalidate_user_kyc_cache",
        staticmethod(lambda user_id: invalidated_users.append(user_id)),
    )

    user = SimpleNamespace(id=101, public_id="user-public-101")
    record = _record(
        user_id=user.id,
        id=313,
        status="rejected",
        compliance_status="rejected",
        compliance_notes=set_individual_reupload_request(
            None,
            "document",
            "Please upload a clearer scan of this document.",
            requested_by=909,
        ),
        checked_by=909,
        compliance_reviewed_at=datetime.now(timezone.utc),
        compliance_reviewed_by=909,
        verified_at=datetime.now(timezone.utc),
        expiry_date=datetime.now(timezone.utc),
        rejection_reason="The uploaded image is not clear enough.",
        scope={},
    )
    _authenticate_native_user(monkeypatch, user)

    class RecordQuery:
        def filter_by(self, **kwargs):
            assert kwargs == {
                "id": record.id,
                "user_id": user.id,
                "is_deleted": False,
            }
            return self

        def first(self):
            return record

    replacement_media = _media(
        user,
        "media-replacement-313",
        "kyc/user/raw/replacement.pdf",
    )
    monkeypatch.setattr(
        native_api,
        "_upload_private_kyc_file",
        lambda _file, _user, _key: (
            replacement_media,
            replacement_media.public_id,
            True,
        ),
    )
    monkeypatch.setattr(
        native_api,
        "_get_owned_private_media",
        lambda _user: [replacement_media],
    )
    monkeypatch.setattr(
        ForensicAuditService,
        "log_attempt",
        staticmethod(lambda **_kwargs: "audit-replacement"),
    )
    monkeypatch.setattr(
        ForensicAuditService,
        "log_completion",
        staticmethod(lambda **_kwargs: None),
    )

    with client.application.app_context():
        monkeypatch.setattr(KycRecord, "query", RecordQuery(), raising=False)
        token = make_reupload_token(
            kind="individual",
            entity_id=record.id,
            owner_public_id=user.public_id,
            document_key="document",
        )

    response = client.post(
        "/api/mobile/v1/kyc/replacements",
        data={
            "replacement_token": token,
            "replacement_file": (BytesIO(b"%PDF-1.7 replacement"), "replacement.pdf"),
        },
        headers={"Authorization": "Bearer native-user-token"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert record.document_url == replacement_media.public_id
    assert record.scope["_native_kyc_media_v1"]["document"] == replacement_media.public_id
    assert record.status == "pending"
    assert record.compliance_status == "pending"
    assert record.checked_by is None
    assert record.compliance_reviewed_at is None
    assert record.compliance_reviewed_by is None
    assert record.verified_at is None
    assert record.expiry_date is None
    assert record.rejection_reason is None
    assert response.get_json()["data"]["status"] == "pending"
    assert response.get_json()["data"]["documents"]["document"]["available"] is True
    assert record.compliance_notes is None
    assert invalidated_users == [user.id]



def test_native_kyc_blocks_duplicate_when_compliance_has_assigned_record():
    from app.kyc.native_api import _record_conflict

    assigned_record = _record(
        user_id=101,
        id_type="national_id",
        status="in_review",
        compliance_status="clarification_requested",
    )

    conflict = _record_conflict([assigned_record], "national_id")

    assert conflict == (
        "kyc_already_under_review",
        "A submission for this document type is already under review.",
        409,
    )


def test_native_kyc_hides_unknown_internal_compliance_status_values():
    from app.kyc.native_api import _record_compliance_status

    record = _record(
        user_id=101,
        compliance_status="reviewer_internal_escalation_queue",
    )

    assert _record_compliance_status(record) is None



def test_native_kyc_resolves_legacy_bare_media_id_with_owner_binding():
    from app.kyc.native_api import _record_references_media

    user = SimpleNamespace(id=101, public_id="user-public-101")
    media = _media(user, "legacy-media-id", "kyc/user/raw/legacy.pdf")
    record = _record(
        user_id=user.id,
        document_url=media.public_id,
        scope={},
    )

    assert _record_references_media(record, "document", media) is True

    foreign_media = _media(
        SimpleNamespace(id=202, public_id="other-user-public-202"),
        "legacy-media-id",
        "kyc/other-user/raw/legacy.pdf",
    )
    assert _record_references_media(record, "document", foreign_media) is False



def test_native_kyc_rejection_reason_is_user_visible_only_for_rejected_records():
    from app.kyc.native_api import _user_visible_rejection_reason

    rejected = _record(
        user_id=101,
        status="rejected",
        rejection_reason="Please upload a clearer scan.",
    )
    pending = _record(
        user_id=101,
        status="pending",
        rejection_reason="Stale prior reviewer comment.",
    )

    assert _user_visible_rejection_reason(rejected) == "Please upload a clearer scan."
    assert _user_visible_rejection_reason(pending) is None


def test_native_kyc_selfie_requirement_obeys_owner_configuration(monkeypatch):
    from app.kyc import native_api

    monkeypatch.setattr(
        native_api,
        "_kyc_settings",
        lambda: {"kyc_require_selfie": False},
    )

    assert native_api._selfie_required() is False
