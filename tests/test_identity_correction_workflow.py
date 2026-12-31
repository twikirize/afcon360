"""Contract tests for the audited verified-identity correction workflow."""
from datetime import date
import uuid
from types import SimpleNamespace

import pytest

from app.extensions import db
from app.identity.models.user import User
from app.kyc.models import KycRecord
from app.profile.models import ProfileChangeRequest, UserProfile, UserProfileAudit
from app.profile.services.identity_correction_service import IdentityCorrectionService
from tests.conftest import _login_client


def _attach_verified_profile(app, user, *, full_name="Nabirye Amina", dob=date(1992, 3, 12)):
    with app.app_context():
        attached_user = db.session.merge(user)
        profile = UserProfile(
            user_id=attached_user.public_id,
            full_name=full_name,
            date_of_birth=dob,
            gender="female",
            nationality="UG",
            verification_status="verified",
            profile_completed=True,
        )
        db.session.add(profile)
        db.session.flush()
        evidence_reference = f"TEST-KYC-{attached_user.public_id[:12]}"
        db.session.add(KycRecord(
            user_id=attached_user.id,
            record_type="identity_correction_test",
            id_number="TEST-IDENTITY-REFERENCE",
            status="verified",
            reference_code=evidence_reference,
            document_url="private://identity-correction-test-evidence",
            raw_response={"fixture": "approved evidence"},
        ))
        db.session.commit()
        return attached_user.public_id, profile.id, evidence_reference




def test_unverified_customer_can_complete_profile_before_verification(
    app, client, test_user
):
    """The generic profile-completion flow remains available to unverified users."""
    with app.app_context():
        user = db.session.merge(test_user)
        profile = UserProfile(
            user_id=user.public_id,
            full_name="Pending Original Name",
            verification_status="pending",
            profile_completed=False,
        )
        db.session.add(profile)
        db.session.commit()
        profile_id = profile.id

    _login_client(client, test_user)
    response = client.post(
        "/complete-profile",
        data={
            "full_name": "Updated Pending Name",
            "phone_number": "+256700000123",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        updated = db.session.get(UserProfile, profile_id)
        assert updated.full_name == "Updated Pending Name"
        assert updated.phone_number == "+256700000123"
        assert updated.profile_completed is True
        assert updated.verification_status == "pending"


def test_verified_customer_can_open_a_multi_field_correction_case(app, authenticated_client, test_user):
    _, profile_id, evidence_reference = _attach_verified_profile(app, test_user)

    response = authenticated_client.get("/profile/identity-corrections")
    assert response.status_code == 200
    assert b"Request correction of personal details" in response.data

    response = authenticated_client.post(
        "/profile/identity-corrections",
        data={
            "fields": ["full_name", "date_of_birth"],
            "new_full_name": "Amina Nabirye",
            "new_date_of_birth": "1991-03-12",
            "reason": "The original profile details were entered in the wrong order and the birth year was mistyped.",
            "existing_evidence_reference": evidence_reference,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        assert profile.verification_status == "verified"
        assert profile.full_name == "Nabirye Amina"
        assert profile.date_of_birth == date(1992, 3, 12)
        rows = ProfileChangeRequest.query.filter_by(user_profile_id=profile_id).all()
        assert len(rows) == 2
        assert {row.field_name for row in rows} == {"full_name", "date_of_birth"}
        case_ids = {
            entry["case_id"]
            for row in rows
            for entry in (row.audit_trail or [])
            if entry.get("action") == "case_submitted"
        }
        assert len(case_ids) == 1
        assert {row.status for row in rows} == {"pending"}


def test_customer_appeal_uploads_supporting_document_through_private_kyc_media(
    app, authenticated_client, test_user, monkeypatch
):
    """A submitted evidence file is stored as private KYC media and attached to the case."""
    from io import BytesIO
    from app.media.models import Media
    from app.media.utils import virus_scanner
    from app.media.utils.content_moderator import ContentModerator
    from app.media.processors.image import ImageProcessor
    from app.media.utils.perceptual_hash import PerceptualHasher

    user_public_id, _profile_id, _evidence_reference = _attach_verified_profile(app, test_user)
    storage_calls = []
    scanner_calls = []
    stored_objects = {}
    stored_content_types = {}

    class FakeStorage:
        def save(self, file_obj, storage_key, content_type):
            payload = file_obj.read()
            storage_calls.append((storage_key, content_type, payload))
            stored_objects[storage_key] = payload
            stored_content_types[storage_key] = content_type
            return f"/api/media/files/{storage_key}"

        def get_raw(self, storage_key, version_id=None):
            from io import BytesIO
            return BytesIO(stored_objects[storage_key])

        def get_metadata(self, storage_key, version_id=None):
            return {
                "ContentLength": len(stored_objects[storage_key]),
                "ContentType": stored_content_types[storage_key],
                "VersionId": None,
            }

        def get_url(self, storage_key, expires_in=None):
            return f"/api/media/files/{storage_key}"

    monkeypatch.setattr(
        "app.media.storage.registry.build_storage_backend",
        lambda _location: FakeStorage(),
    )
    monkeypatch.setattr(
        virus_scanner.VirusScanner,
        "scan",
        classmethod(
            lambda _cls, file_obj, filename="upload": (
                scanner_calls.append(filename) or (True, "")
            )
        ),
    )
    monkeypatch.setattr(
        ContentModerator,
        "moderate",
        classmethod(lambda _cls, *_args, **_kwargs: (True, "")),
    )
    monkeypatch.setattr(
        ImageProcessor,
        "is_animated",
        classmethod(lambda _cls, *_args, **_kwargs: False),
    )
    monkeypatch.setattr(
        PerceptualHasher,
        "compute",
        classmethod(lambda _cls, *_args, **_kwargs: None),
    )

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    pdf_buffer = BytesIO()
    writer.write(pdf_buffer)
    valid_pdf = pdf_buffer.getvalue()

    response = authenticated_client.post(
        "/profile/identity-corrections",
        data={
            "fields": ["full_name"],
            "new_full_name": "Amina Nabirye",
            "reason": "The name order on my verified profile differs from the official identity document.",
            "evidence_files": (
                BytesIO(valid_pdf),
                "identity-evidence.pdf",
                "application/pdf",
            ),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert scanner_calls == ["identity-evidence.pdf"]
    raw_uploads = [
        item for item in storage_calls
        if "/raw/" in item[0] and not item[0].endswith("_original.pdf")
    ]
    assert len(raw_uploads) == 1
    storage_key, mime_type, stored_bytes = raw_uploads[0]
    assert storage_key.startswith(
        f"kyc/{uuid.UUID(user_public_id).hex}/raw/"
    )
    assert mime_type == "application/pdf"
    assert stored_bytes.startswith(b"%PDF-1.4")
    # Upload is queued; this request-level contract asserts the private raw
    # object and case reference. The media worker owns the later document preview.

    with app.app_context():
        media = Media.query.filter_by(
            module="kyc",
            entity_id=user_public_id,
            original_filename="identity-evidence.pdf",
        ).one()
        assert media.is_public is False
        assert media.storage_key == storage_key

        rows = ProfileChangeRequest.query.filter_by(
            user_profile_id=UserProfile.query.filter_by(
                user_id=user_public_id
            ).one().id,
            field_name="full_name",
        ).all()
        assert len(rows) == 1
        submitted_event = next(
            event for event in (rows[0].audit_trail or [])
            if isinstance(event, dict) and event.get("action") == "case_submitted"
        )
        assert len(submitted_event["evidence"]) == 1
        assert submitted_event["evidence"][0]["media_id"] == media.public_id




@pytest.mark.parametrize(
    ("status", "is_public", "key_segment"),
    [
        ("uploading", False, "raw"),
        ("failed", False, "raw"),
        ("pending", True, "raw"),
        ("ready", False, "staging"),
    ],
)
def test_identity_correction_rejects_unscanned_or_public_kyc_evidence(
    app, test_user, status, is_public, key_segment
):
    """An evidence reference must be private, scanned and out of staging."""
    from app.media.models import Media
    from app.profile.services.identity_correction_service import _validate_media_evidence

    public_id, profile_id, _evidence_reference = _attach_verified_profile(
        app, test_user
    )
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        owner = User.query.filter_by(public_id=public_id).one()
        media_id = str(uuid.uuid4())
        storage_key = (
            f"kyc/{uuid.UUID(public_id).hex}/{key_segment}/"
            f"{uuid.uuid4().hex}_identity-evidence.pdf"
        )
        media = Media(
            public_id=media_id,
            module="kyc",
            entity_id=public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=storage_key,
            storage_backend="local",
            original_filename="identity-evidence.pdf",
            file_size=32,
            mime_type="application/pdf",
            status=status,
            is_public=is_public,
            urls={},
        )
        db.session.add(media)
        db.session.commit()

        with pytest.raises(ValueError, match="private, scanned KYC object"):
            _validate_media_evidence(profile, [{"media_id": media_id}])


def test_identity_correction_accepts_private_scanned_pending_kyc_evidence(
    app, test_user
):
    """A streamed KYC upload is pending after its synchronous malware scan completes."""
    from app.media.models import Media
    from app.profile.services.identity_correction_service import _validate_media_evidence

    public_id, profile_id, _evidence_reference = _attach_verified_profile(
        app, test_user
    )
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        owner = User.query.filter_by(public_id=public_id).one()
        media_id = str(uuid.uuid4())
        media = Media(
            public_id=media_id,
            module="kyc",
            entity_id=public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=(
                f"kyc/{uuid.UUID(public_id).hex}/raw/"
                f"{uuid.UUID(media_id).hex}_{'a' * 16}_identity-evidence.pdf"
            ),
            sha256_hash="a" * 64,
            storage_backend="local",
            original_filename="identity-evidence.pdf",
            file_size=32,
            mime_type="application/pdf",
            status="pending",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()

        validated = _validate_media_evidence(
            profile,
            [{"media_id": media_id, "filename": "caller-controlled-name.pdf"}],
        )

        assert validated == [{
            "media_id": media_id,
            "filename": "identity-evidence.pdf",
            "content_type": "application/pdf",
            "size": 32,
        }]



@pytest.mark.parametrize(
    ("field_name", "proposed_value"),
    [
        ("id_type", "passport"),
        ("id_number", "NEW-IDENTITY-NUMBER"),
    ],
)
def test_kyc_document_identifiers_cannot_use_profile_correction_workflow(
    app, test_user, field_name, proposed_value
):
    """Document identifiers must be replaced and re-verified through KYC."""
    public_id, profile_id, evidence_reference = _attach_verified_profile(
        app, test_user
    )
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)
        with pytest.raises(
            ValueError,
            match=f"{field_name} is not an eligible identity field",
        ):
            IdentityCorrectionService.create_case(
                profile=profile,
                actor=actor,
                proposed_values={field_name: proposed_value},
                reason="This document identifier must use the KYC replacement process.",
                source="customer",
                evidence=[],
                external_evidence_reference=evidence_reference,
            )
        db.session.rollback()


def test_requester_cannot_approve_own_identity_correction(app, test_user):
    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)
        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={"date_of_birth": "1991-03-12"},
            reason="The customer identified an incorrect year of birth.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        with pytest.raises(PermissionError, match="cannot approve"):
            IdentityCorrectionService.apply_case(
                rows,
                actor=actor,
                approval_reason="I confirm that this is correct.",
            )
        db.session.rollback()


def test_only_super_admin_or_compliance_can_apply_a_correction(app, test_user):
    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)
        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={"full_name": "Amina Nabirye"},
            reason="Correcting a transposed legal name from the submitted ID.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        admin = SimpleNamespace(id=987654, role_names=["admin"])
        with pytest.raises(PermissionError, match="Only Super Admin or Compliance Officer"):
            IdentityCorrectionService.apply_case(
                rows,
                actor=admin,
                approval_reason="The supporting document has been reviewed.",
            )
        db.session.rollback()


def test_super_admin_correction_applies_exact_values_and_keeps_verified_lock(app, test_user):
    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)
        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={
                "full_name": "Amina Nabirye",
                "date_of_birth": "1991-03-12",
            },
            reason="The approved identification record corrects the name order and birth year.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        approver = SimpleNamespace(id=987655, role_names=["super_admin"])
        db.session.info["identity_correction_fresh_totp"] = {
            "actor_id": approver.id,
            "case_id": case_id,
        }

        corrected = IdentityCorrectionService.apply_case(
            rows,
            actor=approver,
            approval_reason="The official identity document was independently checked and the discrepancy is substantiated.",
        )

        assert corrected.verification_status == "verified"
        assert corrected.full_name == "Amina Nabirye"
        assert corrected.date_of_birth == date(1991, 3, 12)
        assert all(row.status == "applied" for row in rows)
        audit = UserProfileAudit.query.filter_by(user_profile_id=profile_id).all()
        assert {entry.field_name for entry in audit} == {"full_name", "date_of_birth"}
        assert db.session.info.get("identity_correction_authorization") is None


def test_direct_immutable_edit_still_fails_without_an_approved_case(app, test_user):
    _, profile_id, _ = _attach_verified_profile(app, test_user)
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        profile.full_name = "Unapproved Direct Edit"
        with pytest.raises(ValueError, match="cannot be changed after verification"):
            db.session.commit()
        db.session.rollback()
        profile = db.session.get(UserProfile, profile_id)
        assert profile.full_name == "Nabirye Amina"
        assert profile.verification_status == "verified"


def test_customer_cannot_open_correction_when_profile_is_not_verified(app, client, test_user):
    with app.app_context():
        user = db.session.merge(test_user)
        profile = UserProfile(
            user_id=user.public_id,
            full_name="Unverified Member",
            verification_status="pending",
        )
        db.session.add(profile)
        db.session.commit()

    _login_client(client, test_user)
    response = client.get("/profile/identity-corrections", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/profile/edit")



def test_correction_cannot_be_applied_while_customer_clarification_is_pending(app, test_user):
    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)
        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={"date_of_birth": "1991-03-12"},
            reason="The customer identified an incorrect year of birth.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        reviewer = SimpleNamespace(id=987656, role_names=["compliance_officer"])
        IdentityCorrectionService.request_clarification(
            rows,
            actor=reviewer,
            message="Please provide an additional explanation of the date discrepancy.",
        )

        approver = SimpleNamespace(id=987657, role_names=["super_admin"])
        with pytest.raises(ValueError, match="pending after any requested clarification"):
            IdentityCorrectionService.apply_case(
                rows,
                actor=approver,
                approval_reason="The submitted record supports the corrected date.",
            )

        db.session.expire_all()
        unchanged_profile = db.session.get(UserProfile, profile_id)
        refreshed_rows = IdentityCorrectionService.get_case(unchanged_profile, case_id)
        assert unchanged_profile.date_of_birth == date(1992, 3, 12)
        assert unchanged_profile.verification_status == "verified"
        assert {row.status for row in refreshed_rows} == {"clarification"}


def test_reject_case_refuses_rows_from_multiple_correction_cases(app, test_user):
    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        actor = User.query.filter_by(public_id=public_id).first()
        profile = db.session.get(UserProfile, profile_id)

        first_case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={"date_of_birth": "1991-03-12"},
            reason="The customer identified an incorrect year of birth.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        second_case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={"full_name": "Amina Nabirye"},
            reason="The customer supplied a corrected legal name from official evidence.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        first_rows = IdentityCorrectionService.get_case(profile, first_case_id)
        second_rows = IdentityCorrectionService.get_case(profile, second_case_id)
        reviewer = SimpleNamespace(id=987658, role_names=["compliance_officer"])

        with pytest.raises(ValueError, match="case data is inconsistent"):
            IdentityCorrectionService.reject_case(
                first_rows + second_rows,
                actor=reviewer,
                reason="The supporting evidence does not substantiate the changes.",
            )

        assert {row.status for row in first_rows + second_rows} == {"pending"}



def test_privileged_identity_correction_requires_fresh_single_use_totp(
    app, monkeypatch
):
    from app.profile import routes as profile_routes

    monkeypatch.setattr(
        profile_routes,
        "_log_identity_correction",
        lambda *args, **kwargs: None,
    )
    actor = SimpleNamespace(id=987659, mfa_enabled=False)

    with app.test_request_context("/", method="POST", data={}):
        with pytest.raises(PermissionError, match="enable MFA"):
            profile_routes._identity_correction_require_step_up(actor, "test-case")

    actor.mfa_enabled = True
    verification_calls = []

    def verify_fresh(_actor, code):
        verification_calls.append(code)
        return code == "123456"

    monkeypatch.setattr(
        profile_routes, "_identity_correction_verify_fresh_totp", verify_fresh
    )
    with app.test_request_context(
        "/", method="POST", data={"mfa_code": "12345678"}
    ):
        with pytest.raises(PermissionError, match="fresh, unused"):
            profile_routes._identity_correction_require_step_up(actor, "test-case")
    assert verification_calls == []

    with app.test_request_context(
        "/", method="POST", data={"mfa_code": "654321"}
    ):
        with pytest.raises(PermissionError, match="fresh, unused"):
            profile_routes._identity_correction_require_step_up(actor, "test-case")

    with app.test_request_context(
        "/", method="POST", data={"mfa_code": "123456"}
    ):
        assert profile_routes._identity_correction_require_step_up(
            actor, "test-case"
        ) is None
        assert profile_routes.db.session.info["identity_correction_fresh_totp"] == {
            "actor_id": actor.id,
            "case_id": "test-case",
        }
    assert verification_calls == ["654321", "123456"]


def test_unverified_customer_can_edit_identity_fields_before_verification(
    app, client, test_user
):
    """The normal profile editor remains available until verification is complete."""
    with app.app_context():
        attached_user = db.session.merge(test_user)
        profile = UserProfile(
            user_id=attached_user.public_id,
            full_name="Original Pending Name",
            date_of_birth=date(1992, 3, 12),
            gender="female",
            nationality="UG",
            verification_status="pending",
            profile_completed=False,
        )
        db.session.add(profile)
        db.session.commit()
        profile_id = profile.id

    _login_client(client, test_user)
    response = client.post(
        "/profile/edit",
        data={
            "full_name": "Corrected Pending Name",
            "date_of_birth": "1991-03-12",
            "nationality": "KE",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    with app.app_context():
        updated = db.session.get(UserProfile, profile_id)
        assert updated.full_name == "Corrected Pending Name"
        assert updated.date_of_birth == date(1991, 3, 12)
        assert updated.nationality == "KE"
        assert updated.verification_status == "pending"


@pytest.mark.parametrize("complete_transition", [False, True])
def test_verified_identity_remains_immutable_when_completion_flag_is_stale_or_completing(
    app, test_user, complete_transition
):
    """Neither False profile_completed nor its False-to-True transition unlocks a verified name."""
    _, profile_id, _ = _attach_verified_profile(app, test_user)
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        profile.profile_completed = False
        db.session.commit()

        profile.full_name = "Attempted Unapproved Identity Change"
        if complete_transition:
            profile.profile_completed = True

        with pytest.raises(ValueError, match="full_name cannot be changed after verification"):
            db.session.commit()

        db.session.rollback()
        unchanged = db.session.get(UserProfile, profile_id)
        assert unchanged.full_name == "Nabirye Amina"
        assert unchanged.verification_status == "verified"
        assert unchanged.profile_completed is False


def test_verified_stale_incomplete_profile_shows_correction_banner(
    app, client, test_user
):
    """A stale incomplete-session banner must show the verified identity appeal path."""
    public_id, _profile_id, _evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        profile = UserProfile.query.filter_by(user_id=public_id).one()
        profile.profile_completed = False
        db.session.commit()

    _login_client(client, test_user)
    with client.session_transaction() as user_session:
        user_session["profile_incomplete"] = True

    response = client.get("/profile/edit")
    assert response.status_code == 200
    assert b"Your verified identity is protected." in response.data
    assert b"Review / Request Correction" in response.data

    with app.app_context():
        profile = UserProfile.query.filter_by(user_id=public_id).one()
        assert profile.full_name == "Nabirye Amina"
        assert profile.verification_status == "verified"
        assert profile.profile_completed is False



@pytest.mark.parametrize(
    ("role_name", "source", "field_name", "proposed_value"),
    [
        ("admin", "system_admin", "full_name", "Amina Nabirye"),
        ("compliance_officer", "compliance", "date_of_birth", "1991-03-12"),
        ("super_admin", "super_admin", "nationality", "KE"),
    ],
)
def test_authorized_staff_roles_can_initiate_verified_identity_corrections(
    app, test_user, role_name, source, field_name, proposed_value
):
    """Real persisted Admin, Compliance and Super Admin roles can open independent cases."""
    import uuid
    from app.identity.models.user import UserRole
    from app.identity.models.roles_permission import get_or_create_role

    public_id, profile_id, evidence_reference = _attach_verified_profile(app, test_user)
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        target_user = db.session.query(User).filter_by(public_id=public_id).one()
        role = get_or_create_role(role_name, commit=False)
        uid = uuid.uuid4().hex[:12]
        actor = User(
            username=f"identity_{role_name}_{uid}",
            email=f"identity_{role_name}_{uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        actor.set_password("TestPass123!")
        db.session.add(actor)
        db.session.flush()
        db.session.add(UserRole(user_id=actor.id, role_id=role.id))
        db.session.flush()

        assert role_name in actor.role_names
        assert actor.id != target_user.id
        assert actor.public_id != public_id

        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=actor,
            proposed_values={field_name: proposed_value},
            reason="The affected customer supplied evidence supporting this correction.",
            source=source,
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        assert len(rows) == 1
        assert rows[0].requested_by_user_id == actor.id
        assert rows[0].status == "pending"
        assert rows[0].field_name == field_name
        assert rows[0].audit_trail[0]["source"] == source




@pytest.mark.parametrize(
    "changes",
    [
        {"status": "clarification"},
        {"requested_by_user_id": 999999},
        {"user_profile_id": 999999},
        {"field_name": "full_name"},
    ],
)
def test_identity_case_rows_reject_inconsistent_multi_field_cases(changes):
    """A multi-field case cannot be reviewed as a partial or mixed-actor group."""
    from types import SimpleNamespace
    from app.profile.services.identity_correction_service import _validate_case_rows

    base = {
        "user_profile_id": 101,
        "requested_by_user_id": 202,
        "status": "pending",
        "reason": "Evidence supports the requested correction.",
        "field_name": "full_name",
        "audit_trail": [{"case_id": "case-123"}],
    }
    first = SimpleNamespace(**base)
    second_values = dict(base)
    second_values["field_name"] = "date_of_birth"
    second_values.update(changes)
    second = SimpleNamespace(**second_values)

    with pytest.raises(ValueError, match="case data is inconsistent"):
        _validate_case_rows([first, second])


def test_identity_case_rows_accept_consistent_multi_field_case():
    from types import SimpleNamespace
    from app.profile.services.identity_correction_service import _validate_case_rows

    rows = [
        SimpleNamespace(
            user_profile_id=101,
            requested_by_user_id=202,
            status="pending",
            reason="Evidence supports the requested correction.",
            field_name=field,
            audit_trail=[{"case_id": "case-123"}],
        )
        for field in ("full_name", "date_of_birth")
    ]

    assert _validate_case_rows(rows) == "case-123"



def test_system_admin_queue_exposes_only_cases_the_admin_initiated(
    app, monkeypatch
):
    """Ordinary admins cannot browse correction cases initiated by other staff."""
    from flask import g
    from app.profile import routes as profile_routes

    actor = SimpleNamespace(id=800001, role_names=["admin"])
    own_case = {
        "case_id": "own-case",
        "rows": [SimpleNamespace(requested_by_user_id=actor.id)],
    }
    another_case = {
        "case_id": "another-admin-case",
        "rows": [SimpleNamespace(requested_by_user_id=800002)],
    }

    from app.profile.services.identity_correction_service import IdentityCorrectionService
    monkeypatch.setattr(
        IdentityCorrectionService,
        "open_cases",
        staticmethod(lambda: [own_case, another_case]),
    )
    monkeypatch.setattr(profile_routes, "_identity_correction_roles", lambda _actor: {"admin"})
    monkeypatch.setattr(profile_routes, "_identity_correction_can_review", lambda _actor: False)
    monkeypatch.setattr(
        profile_routes,
        "render_template",
        lambda _template, **context: context,
    )

    # Exercise the queue scoping function itself; login/fresh-user/limiter
    # wrappers are covered by the route authentication contract, not this
    # focused ownership-filter test.
    view = profile_routes.staff_identity_corrections
    while hasattr(view, "__wrapped__"):
        view = view.__wrapped__

    with app.test_request_context("/profile/staff-identity-corrections"):
        g.fresh_user = actor
        result = view()

    assert [case["case_id"] for case in result["cases"]] == ["own-case"]



def test_identity_correction_totp_counter_is_single_use(app, test_user):
    """PostgreSQL atomically allows a TOTP counter once and rejects replay/rollback."""
    import hashlib
    from app.models.system_config import SystemConfig
    from app.profile.routes import _consume_identity_correction_totp_step

    secret = "identity-correction-replay-test-secret"
    fingerprint = hashlib.sha256(secret.encode("utf-8")).hexdigest()[:24]

    with app.app_context():
        attached_user = db.session.merge(test_user)
        actor_id = int(attached_user.id)
        key = f"identity_correction_totp:{actor_id}:{fingerprint}"
        SystemConfig.query.filter_by(key=key).delete()
        db.session.commit()

        assert _consume_identity_correction_totp_step(actor_id, secret, 123456)
        assert not _consume_identity_correction_totp_step(actor_id, secret, 123456)
        assert not _consume_identity_correction_totp_step(actor_id, secret, 123455)
        assert _consume_identity_correction_totp_step(actor_id, secret, 123457)

        SystemConfig.query.filter_by(key=key).delete()
        db.session.commit()


def test_identity_correction_verifies_real_totp_once(app, test_user):
    """The real authenticator code succeeds once and cannot be replayed."""
    import hashlib
    import pyotp
    from app.identity.models.user import MFASecret
    from app.models.system_config import SystemConfig
    from app.profile.routes import _identity_correction_verify_fresh_totp

    with app.app_context():
        attached_user = db.session.merge(test_user)
        actor_id = int(attached_user.id)
        attached_user.mfa_enabled = True
        secret = pyotp.random_base32()

        factor = MFASecret.query.filter_by(
            user_id=actor_id, mfa_type="totp"
        ).first()
        if factor is None:
            factor = MFASecret(
                user_id=actor_id,
                mfa_type="totp",
                secret=secret,
                is_active=True,
            )
            db.session.add(factor)
        else:
            factor.secret = secret
            factor.is_active = True
        db.session.commit()

        fingerprint = hashlib.sha256(secret.encode("utf-8")).hexdigest()[:24]
        counter_key = f"identity_correction_totp:{actor_id}:{fingerprint}"
        SystemConfig.query.filter_by(key=counter_key).delete()
        db.session.commit()

        actor = SimpleNamespace(id=actor_id)
        code = pyotp.TOTP(secret).now()
        assert _identity_correction_verify_fresh_totp(actor, code) is True
        assert _identity_correction_verify_fresh_totp(actor, code) is False

        SystemConfig.query.filter_by(key=counter_key).delete()
        db.session.delete(factor)
        attached_user.mfa_enabled = False
        db.session.commit()


def test_identity_correction_service_rejects_approval_without_fresh_totp(
    app, test_user
):
    """The service layer cannot apply a correction without route-issued TOTP proof."""
    public_id, profile_id, evidence_reference = _attach_verified_profile(
        app, test_user
    )
    with app.app_context():
        requester = User.query.filter_by(public_id=public_id).one()
        profile = db.session.get(UserProfile, profile_id)
        case_id = IdentityCorrectionService.create_case(
            profile=profile,
            actor=requester,
            proposed_values={"full_name": "Amina Nabirye"},
            reason="The official record supports the corrected legal name.",
            source="customer",
            evidence=[],
            external_evidence_reference=evidence_reference,
        )
        rows = IdentityCorrectionService.get_case(profile, case_id)
        independent_approver = SimpleNamespace(
            id=requester.id + 100000, role_names=["compliance_officer"]
        )
        with pytest.raises(PermissionError, match="fresh, unused authenticator code"):
            IdentityCorrectionService.apply_case(
                rows,
                actor=independent_approver,
                approval_reason="Independent review confirms the official identity record.",
            )
        db.session.rollback()


def test_tampered_identity_evidence_storage_key_is_rejected(app, test_user):
    """A database path with traversal or a mismatched digest is not valid KYC evidence."""
    from app.media.models import Media
    from app.profile.services.identity_correction_service import _validate_media_evidence

    public_id, profile_id, _evidence_reference = _attach_verified_profile(
        app, test_user
    )
    with app.app_context():
        profile = db.session.get(UserProfile, profile_id)
        owner = User.query.filter_by(public_id=public_id).one()
        media_id = str(uuid.uuid4())
        canonical_key = (
            f"kyc/{uuid.UUID(public_id).hex}/raw/"
            f"{uuid.UUID(media_id).hex}_{'b' * 16}_identity-evidence.pdf"
        )
        media = Media(
            public_id=media_id,
            module="kyc",
            entity_id=public_id,
            uploaded_by=owner.id,
            media_type="document",
            storage_key=canonical_key,
            sha256_hash="b" * 64,
            storage_backend="local",
            original_filename="identity-evidence.pdf",
            file_size=32,
            mime_type="application/pdf",
            status="pending",
            is_public=False,
            urls={},
        )
        db.session.add(media)
        db.session.commit()

        assert _validate_media_evidence(
            profile, [{"media_id": media_id}]
        )[0]["media_id"] == media_id

        media.storage_key = (
            f"kyc/{uuid.UUID(public_id).hex}/raw/../../outside/identity-evidence.pdf"
        )
        db.session.commit()

        with pytest.raises(ValueError, match="private, scanned KYC object"):
            _validate_media_evidence(profile, [{"media_id": media_id}])


@pytest.mark.parametrize("tampering", ["digest", "traversal", "owner"])
def test_staff_evidence_http_endpoint_rejects_tampered_storage_key(
    app, client, test_user, monkeypatch, tampering
):
    """The real staff download endpoint must reject a mismatched key before storage access."""
    from app.identity.models.user import UserRole
    from app.identity.models.roles_permission import get_or_create_role
    from app.media.models import Media
    from app.profile.services.identity_correction_service import IdentityCorrectionService

    target_public_id, _profile_id, _evidence_reference = _attach_verified_profile(
        app, test_user
    )

    with app.app_context():
        target = User.query.filter_by(public_id=target_public_id).one()
        reviewer_uid = uuid.uuid4().hex[:12]
        reviewer = User(
            username=f"evidence_reviewer_{reviewer_uid}",
            email=f"evidence_reviewer_{reviewer_uid}@test.example.com",
            is_verified=True,
            is_active=True,
        )
        reviewer.set_password("TestPass123!")
        db.session.add(reviewer)
        db.session.flush()

        compliance_role = get_or_create_role("compliance_officer", commit=False)
        db.session.add(UserRole(user_id=reviewer.id, role_id=compliance_role.id))
        db.session.flush()

        media_id = str(uuid.uuid4())
        digest = "b" * 64
        canonical_prefix = f"kyc/{uuid.UUID(target_public_id).hex}/raw/"
        if tampering == "digest":
            stored_key = f"{canonical_prefix}{'a' * 16}_identity-evidence.pdf"
        elif tampering == "traversal":
            stored_key = (
                f"{canonical_prefix}../../outside/identity-evidence.pdf"
            )
        else:
            stored_key = (
                f"kyc/{uuid.uuid4().hex}/raw/"
                f"{digest[:16]}_identity-evidence.pdf"
            )

        db.session.add(Media(
            public_id=media_id,
            module="kyc",
            entity_id=target_public_id,
            uploaded_by=target.id,
            media_type="document",
            storage_key=stored_key,
            storage_backend="local",
            original_filename="identity-evidence.pdf",
            file_size=32,
            mime_type="application/pdf",
            sha256_hash=digest,
            status="pending",
            is_public=False,
            urls={},
        ))
        db.session.commit()

    # Keep this fixture deterministic: private KYC keys in this test use
    # the canonical raw/ segment, and the only defect is the stored key.
    app.config["MEDIA_MODULE_CONFIG"] = {"kyc": {"is_public": False}}
    app.config["STORAGE_TYPE"] = "local"

    storage_accesses = []

    class FakeStorage:
        def get_raw(self, storage_key):
            storage_accesses.append(("get_raw", storage_key))
            raise AssertionError("Tampered evidence must never be read from storage")

        def get_url(self, storage_key, expires_in=None):
            storage_accesses.append(("get_url", storage_key))
            raise AssertionError("Tampered evidence must never receive a signed URL")

    monkeypatch.setattr(
        "app.media.storage.get_storage_backend_for_media",
        lambda _media: (storage_accesses.append(("backend", None)) or FakeStorage()),
    )

    def case_for_review(_case_id):
        target_user = User.query.filter_by(public_id=target_public_id).one()
        return {
            "target_user": target_user,
            "evidence": [{"media_id": media_id}],
        }

    monkeypatch.setattr(
        IdentityCorrectionService,
        "case_for_review",
        staticmethod(case_for_review),
    )

    _login_client(client, reviewer)
    response = client.get(
        f"/profile/admin/identity-corrections/"
        f"case-endpoint-security-test/evidence/{media_id}",
        follow_redirects=False,
    )

    assert response.status_code == 404
    assert storage_accesses == []
