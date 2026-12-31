"""Audited identity correction workflow for verified AFCON360 profiles.

The existing ProfileChangeRequest table is reused. A case is represented by one
request row per changed immutable field; the rows share a UUID case reference in
their JSON audit trail so no second identity store or schema change is needed.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import or_

from app.extensions import db
from app.profile.models import (
    IMMUTABLE_AFTER_VERIFICATION,
    ProfileChangeRequest,
    UserProfile,
    UserProfileAudit,
)
from app.utils.enums import Gender


CORRECTABLE_IDENTITY_FIELDS = frozenset({
    "full_name",
    "date_of_birth",
    "gender",
    "nationality",
})
FIELD_LABELS = {
    "full_name": "Full legal name",
    "date_of_birth": "Date of birth",
    "gender": "Gender",
    "nationality": "Nationality",
}
OPEN_STATUSES = ("pending", "clarification")


def _value_text(value: Any) -> str:
    if value is None:
        return ""
    enum_value = getattr(value, "value", None)
    if enum_value is not None:
        return str(enum_value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _normalise_field_value(field_name: str, raw_value: Any) -> str:
    """Validate a proposed value using the canonical profile field contracts."""
    value = str(raw_value or "").strip()
    if not value:
        raise ValueError(f"{FIELD_LABELS[field_name]} cannot be blank.")

    if field_name == "full_name":
        if len(value) > 128:
            raise ValueError("Full legal name must be 128 characters or fewer.")
        if len(value) < 2:
            raise ValueError("Full legal name is too short.")
        return value

    if field_name == "date_of_birth":
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Date of birth must be a valid YYYY-MM-DD date.") from exc
        if parsed > date.today():
            raise ValueError("Date of birth cannot be in the future.")
        if parsed.year < 1900:
            raise ValueError("Date of birth is outside the accepted range.")
        return parsed.isoformat()

    if field_name == "gender":
        allowed = set(Gender.values())
        if value not in allowed:
            raise ValueError("Select a valid gender value.")
        return value

    if field_name == "nationality":
        if len(value) > 64:
            raise ValueError("Nationality must be 64 characters or fewer.")
        return value

    if field_name == "id_type":
        allowed = set(IDType.values())
        if value not in allowed:
            raise ValueError("Select a valid identification document type.")
        return value

    if field_name == "id_number":
        if len(value) > 64:
            raise ValueError("Identification document number must be 64 characters or fewer.")
        return value

    raise ValueError("That identity field cannot be corrected through this workflow.")


def _effective_actor_roles(actor) -> set[str]:
    """Respect the currently selected global role, not merely assigned roles."""
    roles = set(getattr(actor, "role_names", []) or [])
    try:
        from flask import has_request_context
        if has_request_context():
            from app.auth.helpers import get_active_role_name
            active_role = get_active_role_name()
            if active_role:
                return {active_role} if active_role in roles else set()
    except Exception:
        pass
    return roles


def _canonical_kyc_storage_key(media, target_public_id: str) -> str | None:
    """Reconstruct the exact KYC object key; never trust a stored path prefix."""
    if media is None:
        return None

    from flask import current_app
    from app.media.service import MediaService

    try:
        module, canonical_entity_id = MediaService.validate_storage_identity(
            "kyc", str(target_public_id)
        )
        safe_filename = MediaService.validate_storage_filename(
            getattr(media, "original_filename", None) or "identity-evidence"
        )
    except (TypeError, ValueError):
        return None

    digest = str(getattr(media, "sha256_hash", "") or "").lower()
    if (
        len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest)
    ):
        return None

    module_config = current_app.config.get("MEDIA_MODULE_CONFIG", {}).get(module, {})
    private_segment = (
        "private/"
        if getattr(media, "is_public", True) is False
        and bool(module_config.get("is_public", True))
        else ""
    )
    try:
        media_public_id = uuid.UUID(str(getattr(media, "public_id", None))).hex
    except (ValueError, TypeError, AttributeError):
        return None

    canonical_key = (
        f"{module}/{uuid.UUID(canonical_entity_id).hex}/{private_segment}raw/"
        f"{media_public_id}_{digest[:16]}_{safe_filename}"
    )
    stored_key = getattr(media, "storage_key", None)
    if not isinstance(stored_key, str) or stored_key != canonical_key:
        return None
    return canonical_key


def _validate_media_evidence(profile: UserProfile, evidence: list[dict] | None) -> list[dict]:
    """Accept only stored KYC media objects belonging to the target account."""
    evidence = list(evidence or [])
    if len(evidence) > 5:
        raise ValueError("You may attach up to five supporting documents.")
    if not evidence:
        return []

    from app.media.models import Media

    target_user = getattr(profile, "user", None)
    target_public_id = getattr(target_user, "public_id", None)
    if not target_public_id:
        raise ValueError("The target account could not be resolved for evidence validation.")

    validated = []
    seen = set()
    for item in evidence:
        if not isinstance(item, dict) or not item.get("media_id"):
            raise ValueError("Supporting evidence must reference a stored KYC document.")
        media_id = str(item["media_id"])
        if media_id in seen:
            continue
        seen.add(media_id)
        media = Media.query.filter_by(
            public_id=media_id,
            module="kyc",
            entity_id=str(target_public_id),
            is_deleted=False,
        ).first()
        storage_key = _canonical_kyc_storage_key(media, target_public_id)
        media_status = str(getattr(media, "status", "") or "").lower()
        if (
            media is None
            or not storage_key
            or getattr(media, "is_public", True) is not False
            or media_status not in {"pending", "processing", "ready"}
        ):
            raise ValueError(
                "Supporting evidence must be a private, scanned KYC object stored "
                "against the affected account and ready for review."
            )
        validated.append({
            "media_id": media.public_id,
            "filename": getattr(media, "original_filename", None) or "identity-evidence",
            "content_type": getattr(media, "mime_type", None),
            "size": getattr(media, "file_size", None),
        })
    return validated


def _validate_existing_kyc_reference(profile: UserProfile, reference: str):
    """Resolve a supplied reference to an approved KYC record for this user."""
    reference = (reference or "").strip()
    if not reference:
        return None
    if len(reference) > 200:
        raise ValueError("The existing KYC reference is too long.")
    user = getattr(profile, "user", None)
    if user is None or getattr(user, "id", None) is None:
        raise ValueError("The account holder could not be resolved for KYC evidence lookup.")

    from app.kyc.models import KycRecord

    record = (
        KycRecord.query
        .filter(
            KycRecord.user_id == user.id,
            KycRecord.is_deleted.is_(False),
            KycRecord.status.in_(("verified", "approved")),
            or_(
                KycRecord.reference_code == reference,
                KycRecord.verification_id == reference,
            ),
        )
        .first()
    )
    if record is None:
        raise ValueError(
            "That reference does not match an approved KYC record for this account. "
            "Attach the supporting document or use the correct KYC reference."
        )
    if not (
        getattr(record, "document_url", None)
        or getattr(record, "front_image_url", None)
        or getattr(record, "back_image_url", None)
        or getattr(record, "raw_response", None)
        or getattr(record, "scope", None)
    ):
        raise ValueError(
            "The referenced KYC record has no retrievable supporting evidence. "
            "Please attach the document for independent review."
        )
    return {
        "reference": reference,
        "record_type": getattr(record, "record_type", None),
        "verification_status": getattr(record, "status", None),
    }


def _validate_case_rows(rows: list[ProfileChangeRequest]) -> str:
    """Require every field row to represent one complete, consistent case."""
    if not rows:
        raise ValueError("Correction case not found.")
    case_ids = {_case_id_for_row(row) for row in rows}
    profile_ids = {int(row.user_profile_id) for row in rows}
    requester_ids = {int(row.requested_by_user_id) for row in rows}
    statuses = {str(row.status) for row in rows}
    reasons = {str(row.reason or "") for row in rows}
    fields = [str(row.field_name) for row in rows]
    if (
        len(case_ids) != 1
        or None in case_ids
        or len(profile_ids) != 1
        or len(requester_ids) != 1
        or len(statuses) != 1
        or len(reasons) != 1
        or len(set(fields)) != len(fields)
    ):
        raise ValueError("Correction case data is inconsistent.")
    return next(iter(case_ids))


def _case_id_for_row(row: ProfileChangeRequest) -> str | None:
    for entry in row.audit_trail or []:
        if isinstance(entry, dict) and entry.get("case_id"):
            return str(entry["case_id"])
    return None


def _case_event(
    row: ProfileChangeRequest,
    action: str,
    actor_id: int,
    *,
    case_id: str,
    notes: str | None = None,
    details: dict | None = None,
) -> None:
    """Assign a fresh JSON list so SQLAlchemy always detects the audit mutation."""
    trail = list(row.audit_trail or [])
    entry = {
        "action": action,
        "case_id": case_id,
        "performed_by": int(actor_id),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "notes": notes,
    }
    if details:
        entry["details"] = details
    trail.append(entry)
    row.audit_trail = trail


def _case_evidence(rows: list[ProfileChangeRequest]) -> list[dict]:
    evidence = []
    seen = set()
    for row in rows:
        for entry in row.audit_trail or []:
            if not isinstance(entry, dict):
                continue
            candidates = entry.get("evidence") or (entry.get("details") or {}).get("evidence") or []
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                media_id = item.get("media_id")
                key = str(media_id or item.get("filename") or item)
                if key not in seen:
                    seen.add(key)
                    evidence.append(dict(item))
    return evidence


def _case_external_reference(rows: list[ProfileChangeRequest]) -> str | None:
    for row in rows:
        for entry in row.audit_trail or []:
            if not isinstance(entry, dict):
                continue
            reference = entry.get("external_evidence_reference")
            if not reference:
                reference = (entry.get("details") or {}).get("external_evidence_reference")
            if reference:
                return str(reference)
    return None


def _case_verified_kyc_reference(rows: list[ProfileChangeRequest]) -> dict | None:
    for row in rows:
        for entry in row.audit_trail or []:
            if not isinstance(entry, dict):
                continue
            reference = entry.get("verified_kyc_reference")
            if not reference:
                reference = (entry.get("details") or {}).get("verified_kyc_reference")
            if isinstance(reference, dict):
                return dict(reference)
    return None


def _case_source(rows: list[ProfileChangeRequest]) -> str:
    for row in rows:
        for entry in row.audit_trail or []:
            if isinstance(entry, dict) and entry.get("action") == "case_submitted":
                return str(entry.get("source") or "customer")
    return "customer"


def _case_events(rows: list[ProfileChangeRequest]) -> list[dict]:
    """Deduplicate the common case events replicated across field rows."""
    found = {}
    for row in rows:
        for entry in row.audit_trail or []:
            if not isinstance(entry, dict):
                continue
            key = (
                entry.get("timestamp"),
                entry.get("action"),
                entry.get("performed_by"),
                entry.get("notes"),
            )
            found[key] = entry
    return sorted(found.values(), key=lambda item: item.get("timestamp") or "")


class IdentityCorrectionService:
    """Create, review and apply identity correction cases without unlocking KYC."""

    @staticmethod
    def create_case(
        *,
        profile: UserProfile,
        actor,
        proposed_values: dict,
        reason: str,
        source: str,
        evidence: list[dict],
        external_evidence_reference: str | None = None,
    ) -> str:
        if not profile:
            raise ValueError("A user profile is required.")
        reason = (reason or "").strip()
        if len(reason) < 12:
            raise ValueError("Please provide a meaningful explanation (at least 12 characters).")
        if len(reason) > 2000:
            raise ValueError("The explanation is too long.")
        external_evidence_reference = (external_evidence_reference or "").strip()
        if len(external_evidence_reference) > 200:
            raise ValueError("The existing evidence reference is too long.")
        if source not in {"customer", "system_admin", "compliance", "super_admin"}:
            raise ValueError("Invalid correction-case source.")

        actor_roles = _effective_actor_roles(actor)
        target_user = getattr(profile, "user", None)
        if source == "customer":
            if not target_user or getattr(actor, "public_id", None) != target_user.public_id:
                raise PermissionError("Customers may only request corrections to their own identity.")
        elif source == "system_admin" and "admin" not in actor_roles:
            raise PermissionError("Only a System Admin may initiate this type of case.")
        elif source == "compliance" and "compliance_officer" not in actor_roles:
            raise PermissionError("Only a Compliance Officer may initiate this type of case.")
        elif source == "super_admin" and "super_admin" not in actor_roles:
            raise PermissionError("Only a Super Admin may initiate this type of case.")

        profile_status = getattr(profile, "verification_status", None)
        profile_status = getattr(profile_status, "value", profile_status)
        if profile_status != "verified":
            raise ValueError(
                "This workflow is for verified identity corrections. "
                "Unverified profiles must be completed through the normal profile/KYC process."
            )

        cleaned = {}
        for field_name, raw_value in (proposed_values or {}).items():
            if field_name not in CORRECTABLE_IDENTITY_FIELDS:
                raise ValueError(f"{field_name} is not an eligible identity field.")
            normalized = _normalise_field_value(field_name, raw_value)
            current_value = _value_text(getattr(profile, field_name, None))
            if current_value == normalized:
                raise ValueError(
                    f"{FIELD_LABELS[field_name]} already contains the proposed value."
                )
            cleaned[field_name] = normalized

        if not cleaned:
            raise ValueError("Select at least one identity field to correct.")
        validated_evidence = _validate_media_evidence(profile, evidence)
        validated_kyc_reference = (
            _validate_existing_kyc_reference(profile, external_evidence_reference)
            if external_evidence_reference else None
        )
        if not validated_evidence and not validated_kyc_reference:
            raise ValueError("Attach supporting identity evidence or provide an approved KYC evidence reference.")

        # Do not permit two live correction cases to race on the same field.
        open_rows = (
            ProfileChangeRequest.query
            .filter_by(user_profile_id=profile.id)
            .filter(ProfileChangeRequest.status.in_(OPEN_STATUSES))
            .all()
        )
        open_fields = {row.field_name for row in open_rows}
        conflicts = sorted(set(cleaned) & open_fields)
        if conflicts:
            labels = ", ".join(FIELD_LABELS[field] for field in conflicts)
            raise ValueError(f"There is already an open correction request for: {labels}.")

        case_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        submission_event = {
            "action": "case_submitted",
            "case_id": case_id,
            "performed_by": int(actor.id),
            "timestamp": timestamp,
            "notes": reason,
            "source": source,
            "target_public_id": getattr(target_user, "public_id", None),
            "evidence": validated_evidence,
            "external_evidence_reference": (external_evidence_reference or "").strip() or None,
            "verified_kyc_reference": validated_kyc_reference,
        }

        try:
            for field_name, requested_value in cleaned.items():
                request_row = ProfileChangeRequest(
                    user_profile_id=profile.id,
                    field_name=field_name,
                    old_value=_value_text(getattr(profile, field_name, None)),
                    requested_value=requested_value,
                    requested_by_user_id=int(actor.id),
                    reason=reason,
                    # Approval is deliberately enforced by this service, not by
                    # the legacy all-flags-must-be-true approval implementation.
                    requires_admin_approval=False,
                    requires_compliance_approval=False,
                    requires_super_admin_approval=False,
                    requires_owner_approval=False,
                    status="pending",
                    audit_trail=[dict(submission_event)],
                )
                db.session.add(request_row)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return case_id

    @staticmethod
    def rows_for_profile(profile: UserProfile) -> list[ProfileChangeRequest]:
        rows = (
            ProfileChangeRequest.query
            .filter_by(user_profile_id=profile.id)
            .order_by(ProfileChangeRequest.created_at.desc(), ProfileChangeRequest.id.desc())
            .all()
        )
        return [row for row in rows if _case_id_for_row(row)]

    @staticmethod
    def get_case(profile: UserProfile, case_id: str) -> list[ProfileChangeRequest]:
        rows = [
            row for row in IdentityCorrectionService.rows_for_profile(profile)
            if _case_id_for_row(row) == str(case_id)
        ]
        return rows

    @staticmethod
    def case_view(rows: list[ProfileChangeRequest]) -> dict:
        case_id = _validate_case_rows(rows)
        profile = rows[0].user_profile
        target_user = getattr(profile, "user", None)
        requester = db.session.get(__import__(
            "app.identity.models.user", fromlist=["User"]
        ).User, rows[0].requested_by_user_id)
        return {
            "case_id": case_id,
            "rows": rows,
            "profile": profile,
            "target_user": target_user,
            "requester": requester,
            "status": rows[0].status,
            "reason": rows[0].reason,
            "source": _case_source(rows),
            "evidence": _case_evidence(rows),
            "external_evidence_reference": _case_external_reference(rows),
            "verified_kyc_reference": _case_verified_kyc_reference(rows),
            "events": _case_events(rows),
        }

    @staticmethod
    def case_for_review(case_id: str) -> dict | None:
        """Resolve a case by its opaque case reference, including closed history."""
        rows = (
            ProfileChangeRequest.query
            .order_by(ProfileChangeRequest.created_at.desc())
            .limit(10000)
            .all()
        )
        matched = [row for row in rows if _case_id_for_row(row) == str(case_id)]
        if not matched:
            return None
        try:
            return IdentityCorrectionService.case_view(matched)
        except ValueError:
            return None

    @staticmethod
    def open_cases(limit: int = 300) -> list[dict]:
        # Load every row for open cases before applying the presentation
        # limit. Limiting field rows first could truncate a multi-field case at
        # a page boundary and lead a reviewer to approve only part of it.
        open_rows = (
            ProfileChangeRequest.query
            .filter(ProfileChangeRequest.status.in_(OPEN_STATUSES))
            .order_by(ProfileChangeRequest.created_at.desc())
            .all()
        )
        if not open_rows:
            return []

        candidate_case_ids = {
            _case_id_for_row(row) for row in open_rows if _case_id_for_row(row)
        }
        candidate_profile_ids = {
            int(row.user_profile_id) for row in open_rows
        }
        # Load every field row for each candidate profile, not merely the
        # currently open rows. Otherwise a partially closed multi-field case
        # could be presented as a valid subset and reviewed partially.
        all_candidate_rows = (
            ProfileChangeRequest.query
            .filter(ProfileChangeRequest.user_profile_id.in_(candidate_profile_ids))
            .order_by(ProfileChangeRequest.created_at.desc())
            .all()
        )
        grouped = {}
        for row in all_candidate_rows:
            case_id = _case_id_for_row(row)
            if case_id in candidate_case_ids:
                grouped.setdefault(case_id, []).append(row)

        cases = []
        for case_rows in grouped.values():
            try:
                case = IdentityCorrectionService.case_view(case_rows)
                if case["status"] not in OPEN_STATUSES:
                    continue
                cases.append(case)
            except ValueError:
                continue
        return sorted(
            cases,
            key=lambda item: item["rows"][0].created_at or datetime.min,
            reverse=True,
        )[:max(1, int(limit))]

    @staticmethod
    def request_clarification(
        rows: list[ProfileChangeRequest], *, actor, message: str
    ) -> None:
        actor_roles = _effective_actor_roles(actor)
        case_id = _validate_case_rows(rows)
        if int(rows[0].requested_by_user_id) == int(actor.id):
            raise PermissionError("The case initiator cannot review their own correction request.")
        if not actor_roles.intersection({"super_admin", "compliance_officer"}):
            raise PermissionError("Only Compliance Officer or Super Admin may request clarification.")
        message = (message or "").strip()
        if len(message) < 8:
            raise ValueError("A clarification question is required.")
        if any(row.status not in OPEN_STATUSES for row in rows):
            raise ValueError("This case is no longer awaiting review.")
        for row in rows:
            row.status = "clarification"
            _case_event(row, "clarification_requested", actor.id, case_id=case_id, notes=message)
        db.session.commit()

    @staticmethod
    def respond_to_clarification(
        *,
        profile: UserProfile,
        case_id: str,
        actor,
        message: str,
        updated_values: dict | None = None,
        evidence: list[dict] | None = None,
        external_evidence_reference: str | None = None,
    ) -> None:
        rows = IdentityCorrectionService.get_case(profile, case_id)
        resolved_case_id = _validate_case_rows(rows)
        if resolved_case_id != str(case_id) or any(
            row.status != "clarification" for row in rows
        ):
            raise ValueError("This case is not awaiting your clarification.")
        message = (message or "").strip()
        if len(message) < 4:
            raise ValueError("Please provide a response to the reviewer's question.")
        if any(int(row.requested_by_user_id) != int(actor.id) for row in rows):
            # An administrator may have initiated the case on the customer's
            # behalf; the target account holder is still allowed to respond.
            if not getattr(actor, "public_id", None) or actor.public_id != profile.user.public_id:
                raise PermissionError("Only the affected account holder can respond to this case.")

        by_field = {row.field_name: row for row in rows}
        for field_name, raw_value in (updated_values or {}).items():
            if field_name not in by_field:
                raise ValueError("Only fields included in this case can be amended.")
            by_field[field_name].requested_value = _normalise_field_value(field_name, raw_value)

        new_evidence = _validate_media_evidence(profile, evidence)
        external_reference = (external_evidence_reference or "").strip()
        validated_kyc_reference = (
            _validate_existing_kyc_reference(profile, external_reference)
            if external_reference else None
        )
        case_event_details = {
            "evidence": new_evidence,
            "external_evidence_reference": external_reference or None,
            "verified_kyc_reference": validated_kyc_reference,
        }
        for row in rows:
            row.status = "pending"
            _case_event(
                row,
                "customer_response",
                actor.id,
                case_id=case_id,
                notes=message,
                details=case_event_details,
            )
        db.session.commit()

    @staticmethod
    def reject_case(rows: list[ProfileChangeRequest], *, actor, reason: str) -> None:
        actor_roles = _effective_actor_roles(actor)
        case_id = _validate_case_rows(rows)
        if int(rows[0].requested_by_user_id) == int(actor.id):
            raise PermissionError("The case initiator cannot reject their own correction request.")
        if not actor_roles.intersection({"super_admin", "compliance_officer"}):
            raise PermissionError("Only Compliance Officer or Super Admin may reject an identity correction.")
        reason = (reason or "").strip()
        if len(reason) < 8:
            raise ValueError("A reason is required when rejecting a correction.")
        if any(row.status not in OPEN_STATUSES for row in rows):
            raise ValueError("This action requires one consistent open correction case.")
        now = datetime.now(timezone.utc)
        for row in rows:
            row.status = "rejected"
            row.rejected_at = now
            row.rejected_by = int(actor.id)
            row.rejection_reason = reason
            _case_event(row, "rejected", actor.id, case_id=case_id, notes=reason)
        db.session.commit()

    @staticmethod
    def apply_case(
        rows: list[ProfileChangeRequest],
        *,
        actor,
        approval_reason: str,
        privileged_override: bool = False,
    ) -> UserProfile:
        """Apply approved values atomically while leaving verified status intact."""
        case_id = _validate_case_rows(rows)
        actor_roles = _effective_actor_roles(actor)
        if any(int(row.requested_by_user_id) == int(actor.id) for row in rows):
            raise PermissionError("The person who initiated a correction cannot approve or apply it.")
        if not actor_roles.intersection({"super_admin", "compliance_officer"}):
            raise PermissionError("Only Super Admin or Compliance Officer can authorize an identity correction.")
        if any(row.status != "pending" for row in rows):
            raise ValueError(
                "A correction case must be pending after any requested clarification before it can be applied."
            )
        approval_reason = (approval_reason or "").strip()
        if len(approval_reason) < 8:
            raise ValueError("An approval justification is required.")
        if privileged_override and len(approval_reason) < 20:
            raise ValueError("A privileged override requires a detailed justification (at least 20 characters).")

        fresh_totp = db.session.info.pop("identity_correction_fresh_totp", None)
        if (
            not isinstance(fresh_totp, dict)
            or fresh_totp.get("actor_id") != int(actor.id)
            or fresh_totp.get("case_id") != case_id
        ):
            raise PermissionError(
                "A fresh, unused authenticator code is required for this approval."
            )

        external_reference = _case_external_reference(rows)
        profile = db.session.get(UserProfile, rows[0].user_profile_id)
        if not profile:
            raise ValueError("Correction case profile could not be resolved.")
        _validate_media_evidence(profile, _case_evidence(rows))
        if external_reference:
            _validate_existing_kyc_reference(profile, external_reference)
        elif not _case_evidence(rows):
            raise ValueError("The correction cannot be applied without supporting identity evidence.")
        profile_status = getattr(profile, "verification_status", None)
        profile_status = getattr(profile_status, "value", profile_status)
        if profile_status != "verified":
            raise ValueError("The profile is no longer verified. Reassess its KYC state before applying this correction.")
        if any(row.user_profile_id != profile.id for row in rows):
            raise ValueError("Correction case profile could not be resolved.")

        # Re-check both the protected-field allowlist and the original values.
        changes = {}
        audit_rows = []
        for row in rows:
            if row.field_name not in CORRECTABLE_IDENTITY_FIELDS or row.field_name not in IMMUTABLE_AFTER_VERIFICATION:
                raise ValueError("The case contains a field that is not eligible for identity correction.")
            current_value = _value_text(getattr(profile, row.field_name, None))
            if current_value != (row.old_value or ""):
                raise ValueError(
                    f"{FIELD_LABELS[row.field_name]} changed after this case was opened. "
                    "The case needs a fresh review before it can be applied."
                )
            requested = _normalise_field_value(row.field_name, row.requested_value)
            if row.field_name == "date_of_birth":
                changes[row.field_name] = date.fromisoformat(requested)
            else:
                changes[row.field_name] = requested
            audit_rows.append((row.field_name, current_value, requested))

        now = datetime.now(timezone.utc)
        actor_role = (
            "super_admin" if "super_admin" in actor_roles else "compliance_officer"
        )
        authorization = {
            "case_id": case_id,
            "profile_id": profile.id,
            "approved_by": int(actor.id),
            "requested_by": int(rows[0].requested_by_user_id),
            "changes": dict(changes),
            "expires_after_flush": True,
        }
        session_info = db.session.info
        if session_info.get("identity_correction_authorization"):
            raise RuntimeError("Another identity correction is already active in this transaction.")

        try:
            if profile.verification_status == "verified":
                session_info["identity_correction_authorization"] = authorization

            profile._current_user_id = int(actor.id)
            for field_name, value in changes.items():
                setattr(profile, field_name, value)
            for field_name, old_value, new_value in audit_rows:
                db.session.add(UserProfileAudit(
                    user_profile_id=profile.id,
                    field_name=field_name,
                    old_value=old_value or None,
                    attempted_value=new_value,
                    attempted_by_user_id=int(actor.id),
                ))

            for row in rows:
                row.status = "applied"
                row.approved_at = now
                row.applied_at = now
                row.applied_by = int(actor.id)
                if actor_role == "super_admin":
                    row.requires_super_admin_approval = True
                    row.super_admin_approved = True
                    row.super_admin_approved_by = int(actor.id)
                    row.super_admin_approved_at = now
                    row.super_admin_approval_notes = approval_reason
                else:
                    row.requires_compliance_approval = True
                    row.compliance_approved = True
                    row.compliance_approved_by = int(actor.id)
                    row.compliance_approved_at = now
                    row.compliance_approval_notes = approval_reason
                _case_event(
                    row,
                    "privileged_override_applied" if privileged_override else "approved_and_applied",
                    actor.id,
                    case_id=case_id,
                    notes=approval_reason,
                    details={
                        "approver_role": actor_role,
                        "privileged_override": bool(privileged_override),
                        "verification_status_preserved": profile.verification_status,
                    },
                )

            # Flush under the exact case authorization, then revoke that
            # exception before the transaction can perform any later flush.
            db.session.flush()
            session_info.pop("identity_correction_authorization", None)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        finally:
            session_info.pop("identity_correction_authorization", None)
            if hasattr(profile, "_current_user_id"):
                delattr(profile, "_current_user_id")

        # Identity-dependent KYC decisions may be cached. Invalidate only; the
        # approved evidence and historical KYC decisions are not overwritten.
        try:
            from app.kyc.services import KycService
            if profile.user:
                KycService.invalidate_user_kyc_cache(profile.user.id)
        except Exception:
            pass
        return profile
