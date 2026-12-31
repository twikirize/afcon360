"""Bearer-authenticated Native User KYC history, uploads, and private evidence access.

This module deliberately reuses the canonical KYC and Media services. It adds
no schema changes: private Media public IDs are associated with each KYC record
in the existing JSON scope field, while legacy web uploads are resolved
through their owner-scoped Media storage paths.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import PurePath
from urllib.parse import unquote, urlsplit

from flask import Response, current_app, g, request
from flask_limiter.util import get_remote_address
from werkzeug.utils import secure_filename

from app.extensions import db, limiter


_NATIVE_MEDIA_SCOPE_KEY = "_native_kyc_media_v1"
_IDENTITY_DOCUMENT_TYPES = frozenset({
    "national_id", "passport", "driver_license", "voter_card",
})
_PRIVATE_KYC_MIME_TYPES = frozenset({
    "application/pdf", "image/jpeg", "image/png",
})
_DOCUMENT_URL_FIELDS = {
    "document": "document_url",
    "selfie": "selfie_url",
    "front_image": "front_image_url",
    "back_image": "back_image_url",
}
_OPEN_REVIEW_STATUSES = frozenset({
    "pending", "manual_review", "under_review", "in_review",
})
_VERIFIED_REVIEW_STATUSES = frozenset({"verified", "approved"})
_USER_VISIBLE_COMPLIANCE_STATUSES = frozenset({
    "pending", "approved", "rejected", "escalated",
    "clarification_requested", "reupload_requested",
})


def _native_user():
    context = getattr(g, "_afcon360_mobile_auth_context", None) or {}
    return context.get("user")


def _iso(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return None


def _record_status(record):
    value = getattr(record, "status", None) or "pending"
    return str(getattr(value, "value", value)).lower()


def _record_compliance_status(record):
    value = getattr(record, "compliance_status", None)
    if value is None:
        return None
    normalized = str(getattr(value, "value", value)).strip().lower()
    return normalized if normalized in _USER_VISIBLE_COMPLIANCE_STATUSES else None


def _safe_masked_id_number(record):
    value = str(getattr(record, "id_number_masked", None) or "").strip()
    if not value:
        return None
    # Never trust the legacy masked column to be fully masked: some old
    # rows contain one marker while still exposing most of the identifier.
    if len(value) > 4:
        return value[:2] + ("*" * (len(value) - 4)) + value[-2:]
    return "*" * len(value)


def _user_visible_rejection_reason(record):
    if _record_status(record) != "rejected":
        return None
    reason = str(getattr(record, "rejection_reason", None) or "").strip()
    return reason[:500] or None


def _record_media_scope(record):
    scope = getattr(record, "scope", None)
    if not isinstance(scope, dict):
        return {}
    media = scope.get(_NATIVE_MEDIA_SCOPE_KEY)
    return media if isinstance(media, dict) else {}


def _media_path_matches_record_url(record_url, storage_key):
    if not isinstance(record_url, str) or not record_url.strip() or not storage_key:
        return False
    try:
        path = unquote(urlsplit(record_url.strip()).path or record_url.strip())
    except (TypeError, ValueError):
        return False
    key = str(storage_key).strip().lstrip("/")
    if not key:
        return False
    return path == key or path.endswith("/" + key) or ("/" + key + "?") in record_url


def _record_references_media(record, document_key, media):
    if not media or getattr(media, "module", None) != "kyc":
        return False
    if getattr(media, "uploaded_by", None) != getattr(record, "user_id", None):
        return False
    record_user = getattr(record, "user", None)
    record_owner_public_id = getattr(record_user, "public_id", None)
    if (
        record_owner_public_id
        and str(getattr(media, "entity_id", "")) != str(record_owner_public_id)
    ):
        return False
    mapped_id = _record_media_scope(record).get(document_key)
    if mapped_id:
        # Once a durable association exists, it is authoritative. Do not fall
        # back to a stale URL that could point at an older or unrelated object.
        return str(mapped_id) == str(getattr(media, "public_id", ""))

    url_field = _DOCUMENT_URL_FIELDS.get(document_key)
    record_url = getattr(record, url_field, None) if url_field else None
    # Historical KYC uploads sometimes stored the Media public_id directly
    # before async URL generation completed; honor that only after the Media
    # row has already passed this authenticated owner's private-media query.
    if record_url and str(record_url) == str(getattr(media, "public_id", "")):
        return True
    if _media_path_matches_record_url(record_url, getattr(media, "storage_key", None)):
        return True

    urls = getattr(media, "urls", None)
    if isinstance(urls, dict) and record_url:
        return any(
            isinstance(value, str) and value == record_url
            for value in urls.values()
        )
    return False


def _get_user_records(user):
    from app.kyc.services import KycService

    records = KycService.get_user_kyc(user.id)
    # Re-check the owner and soft-delete state at this API boundary. Never
    # accept an owner identifier from request data.
    return [
        record for record in records
        if getattr(record, "user_id", None) == user.id
        and not bool(getattr(record, "is_deleted", False))
    ]


def _get_owned_private_media(user):
    from app.media.models import Media

    return db.session.query(Media).filter(
        Media.module == "kyc",
        Media.entity_id == str(user.public_id),
        Media.uploaded_by == user.id,
        Media.is_public.is_(False),
        Media.is_deleted.is_(False),
    ).order_by(Media.created_at.desc()).all()


def _media_for_document(record, document_key, media_items):
    return next(
        (
            media for media in media_items
            if _record_references_media(record, document_key, media)
            and getattr(media, "is_public", True) is False
            and getattr(media, "is_deleted", False) is False
        ),
        None,
    )


def _document_payload(record, document_key, media_items, replacement_request=None, user=None):
    url_field = _DOCUMENT_URL_FIELDS[document_key]
    submitted = bool(getattr(record, url_field, None))
    media = _media_for_document(record, document_key, media_items)
    status = _record_status(record)
    document = {
        "key": document_key,
        "uploaded": submitted or media is not None,
        "available": media is not None,
        "review_status": status,
        "compliance_status": _record_compliance_status(record),
        "review_scope": "submission",
        "reviewed_at": _iso(
            getattr(record, "compliance_reviewed_at", None)
            or getattr(record, "verified_at", None)
        ),
        "media_id": getattr(media, "public_id", None) if media else None,
        "file_name": (
            secure_filename(str(getattr(media, "original_filename", "") or ""))
            or None
        ) if media else None,
        "mime_type": getattr(media, "mime_type", None) if media else None,
        "size_bytes": getattr(media, "file_size", None) if media else None,
        "processing_status": getattr(media, "status", None) if media else None,
        "access_path": (
            f"/api/mobile/v1/kyc/documents/{media.public_id}"
            if media else None
        ),
    }
    if replacement_request and replacement_request.get("document_key") == document_key:
        replacement = {
            "reason": replacement_request.get("reason"),
            "requested_at": replacement_request.get("requested_at"),
        }
        if user is not None and document_key in {"document", "selfie"}:
            from app.kyc.reupload import make_reupload_token

            replacement["token"] = make_reupload_token(
                kind="individual",
                entity_id=record.id,
                owner_public_id=user.public_id,
                document_key=document_key,
            )
        document["replacement_request"] = replacement
    else:
        document["replacement_request"] = None
    return document


def _serialize_record(record, user, media_items):
    from app.kyc.reupload import get_individual_reupload_request

    replacement_request = get_individual_reupload_request(
        getattr(record, "compliance_notes", None)
    )
    documents = {
        key: _document_payload(
            record,
            key,
            media_items,
            replacement_request=replacement_request,
            user=user,
        )
        for key in _DOCUMENT_URL_FIELDS
        if getattr(record, _DOCUMENT_URL_FIELDS[key], None)
        or (
            replacement_request
            and replacement_request.get("document_key") == key
        )
        or _media_for_document(record, key, media_items) is not None
    }
    return {
        "record_type": getattr(record, "record_type", None),
        "id_type": getattr(record, "id_type", None),
        "id_number_masked": _safe_masked_id_number(record),
        "status": _record_status(record),
        "compliance_status": _record_compliance_status(record),
        "created_at": _iso(getattr(record, "created_at", None)),
        "updated_at": _iso(getattr(record, "updated_at", None)),
        "reviewed_at": _iso(
            getattr(record, "compliance_reviewed_at", None)
            or getattr(record, "verified_at", None)
        ),
        "verified_at": (
            _iso(getattr(record, "verified_at", None))
            if _record_status(record) in _VERIFIED_REVIEW_STATUSES
            else None
        ),
        "expiry_date": _iso(getattr(record, "expiry_date", None)),
        "rejection_reason": _user_visible_rejection_reason(record),
        "documents": documents,
    }


def _kyc_settings():
    from app.kyc_config_schema import get_kyc_settings

    return get_kyc_settings() or {}


def _accepted_document_types():
    settings = _kyc_settings()
    accepted = settings.get(
        "kyc_accepted_id_types",
        ["national_id", "passport", "driver_license", "voter_card"],
    )
    if not isinstance(accepted, (tuple, list, set)):
        return set()
    return {
        str(value).strip().lower()
        for value in accepted
        if isinstance(value, str) and value.strip()
    }


def _selfie_required():
    return bool(_kyc_settings().get("kyc_require_selfie", True))


def _canonical_id_number(user, id_type):
    try:
        from app.profile.services.canonical_identity import get_canonical_identity

        identity = get_canonical_identity(user)
    except Exception:
        current_app.logger.exception(
            "Native KYC could not resolve canonical identity for account %s",
            getattr(user, "public_id", "unknown"),
        )
        return None
    if (
        identity is not None
        and str(getattr(identity, "id_type", "") or "").strip().lower() == id_type
    ):
        return getattr(identity, "id_number", None)
    return None


def _upload_private_kyc_file(file_storage, user, document_key):
    if file_storage is None or not (getattr(file_storage, "filename", "") or "").strip():
        raise ValueError("A document file is required.")

    from app.media.models import Media
    from app.media.service import MediaService
    from app.media.validators import sniff_type

    if document_key == "selfie":
        file_storage.stream.seek(0)
        detected_type = sniff_type(file_storage.stream.read(32))
        file_storage.stream.seek(0)
        if detected_type not in {"image/jpeg", "image/png"}:
            raise ValueError("A selfie must be a JPEG or PNG image.")

    result = MediaService.upload_photo(
        file=file_storage,
        module="kyc",
        entity_id=str(user.public_id),
        uploader_user_id=user.id,
        category="other",
        process_async=True,
        is_public=False,
    )
    media_id = result.get("media_id") if isinstance(result, dict) else None
    media = db.session.query(Media).filter(
        Media.public_id == media_id,
        Media.module == "kyc",
        Media.entity_id == str(user.public_id),
        Media.uploaded_by == user.id,
        Media.is_public.is_(False),
        Media.is_deleted.is_(False),
    ).first()
    if media is None or not media.storage_key:
        raise RuntimeError("The private KYC upload could not be confirmed.")

    mime_type = str(getattr(media, "mime_type", "") or "").lower()
    if mime_type not in _PRIVATE_KYC_MIME_TYPES:
        if not result.get("deduplicated"):
            try:
                MediaService.delete(media.public_id, user.id)
            except Exception:
                current_app.logger.exception("Rejected KYC media cleanup failed")
        raise ValueError("The document format is not supported.")

    # KycRecord supports a durable bare Media public_id reference. The admin
    # compliance resolver understands this form and resolves the current object
    # when a reviewer opens it; do not persist a short-lived signed URL.
    return media, str(media.public_id), not bool(result.get("deduplicated"))


def _cleanup_new_media(media_items, user):
    if not media_items:
        return
    from app.media.service import MediaService

    for media in media_items:
        try:
            MediaService.delete(media.public_id, user.id)
        except Exception:
            current_app.logger.exception(
                "Could not clean up an uncommitted Native KYC media upload"
            )


def _set_record_media_reference(record, document_key, media):
    scope = getattr(record, "scope", None)
    scope = dict(scope) if isinstance(scope, dict) else {}
    media_map = scope.get(_NATIVE_MEDIA_SCOPE_KEY)
    media_map = dict(media_map) if isinstance(media_map, dict) else {}
    media_map[document_key] = str(media.public_id)
    scope[_NATIVE_MEDIA_SCOPE_KEY] = media_map
    record.scope = scope


def _record_conflict(records, id_type):
    from app.kyc.reupload import get_individual_reupload_request

    for record in records:
        if str(getattr(record, "id_type", "") or "").strip().lower() != id_type:
            continue
        status = _record_status(record)
        replacement = get_individual_reupload_request(
            getattr(record, "compliance_notes", None)
        )
        if replacement and replacement.get("document_key") in {"document", "selfie"}:
            return (
                "kyc_replacement_required",
                "Compliance requested a replacement. Use the replacement action shown on this record.",
                409,
            )
        if status in _VERIFIED_REVIEW_STATUSES:
            return (
                "kyc_already_verified",
                "This document type is already verified. Contact compliance if the record needs correction.",
                409,
            )
        if status in _OPEN_REVIEW_STATUSES:
            return (
                "kyc_already_under_review",
                "A submission for this document type is already under review.",
                409,
            )
    return None


def _mime_for_media(media):
    mime_type = str(getattr(media, "mime_type", "") or "").lower()
    return mime_type if mime_type in _PRIVATE_KYC_MIME_TYPES else None


def _record_references_any_media(records, media):
    for record in records:
        for document_key in _DOCUMENT_URL_FIELDS:
            if _record_references_media(record, document_key, media):
                return True
    return False


def register_mobile_kyc_routes(mobile_api_bp, bearer_required, error_response, logger):
    """Attach the Native User KYC routes to the existing versioned mobile API."""

    @mobile_api_bp.get("/kyc")
    @limiter.limit("20 per minute", key_func=get_remote_address)
    @bearer_required("user")
    def mobile_kyc_history():
        user = _native_user()
        try:
            records = _get_user_records(user)
            media_items = _get_owned_private_media(user)
            data = [
                _serialize_record(record, user, media_items)
                for record in records
            ]
            response = Response(
                current_app.json.dumps({"success": True, "data": {"records": data}}),
                status=200,
                mimetype="application/json",
            )
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            return response
        except Exception:
            logger.exception(
                "Native KYC history could not be loaded for account %s",
                getattr(user, "public_id", "unknown"),
            )
            return error_response(
                "kyc_history_unavailable",
                "Your verification history is temporarily unavailable. Please try again.",
                503,
            )

    @mobile_api_bp.post("/kyc")
    @limiter.limit("8 per hour", key_func=get_remote_address)
    @bearer_required("user")
    def mobile_kyc_submit():
        from app.kyc.services import KycService

        user = _native_user()
        uploaded_media = []
        created_media = []
        kyc_committed = False
        try:
            id_type = str(request.form.get("id_type") or "").strip().lower()
            if not id_type or id_type not in _accepted_document_types():
                return error_response(
                    "kyc_document_type_not_accepted",
                    "Choose an identity document type currently accepted by AFCON360.",
                    400,
                )

            records = _get_user_records(user)
            conflict = _record_conflict(records, id_type)
            if conflict:
                return error_response(*conflict)

            id_number = _canonical_id_number(user, id_type)
            if not id_number:
                id_number = str(request.form.get("id_number") or "").strip()
            if not id_number or len(id_number) > 128:
                return error_response(
                    "kyc_id_number_required",
                    "Enter the document number shown on your identity document.",
                    400,
                )

            document_file = request.files.get("document") or request.files.get("kyc_doc_file")
            selfie_file = request.files.get("selfie") or request.files.get("selfie_file")
            if document_file is None or not (document_file.filename or "").strip():
                return error_response(
                    "kyc_document_required",
                    "Upload a clear image or PDF of your identity document.",
                    400,
                )
            if id_type in _IDENTITY_DOCUMENT_TYPES and _selfie_required() and (
                selfie_file is None or not (selfie_file.filename or "").strip()
            ):
                return error_response(
                    "kyc_selfie_required",
                    "A live selfie image is required for this identity document.",
                    400,
                )

            document_media, document_url, document_created = _upload_private_kyc_file(
                document_file, user, "document"
            )
            uploaded_media.append(document_media)
            if document_created:
                created_media.append(document_media)

            selfie_url = None
            selfie_media = None
            if selfie_file and (selfie_file.filename or "").strip():
                selfie_media, selfie_url, selfie_created = _upload_private_kyc_file(
                    selfie_file, user, "selfie"
                )
                uploaded_media.append(selfie_media)
                if selfie_created:
                    created_media.append(selfie_media)

            scope = {
                _NATIVE_MEDIA_SCOPE_KEY: {
                    "document": str(document_media.public_id),
                    **(
                        {"selfie": str(selfie_media.public_id)}
                        if selfie_media is not None else {}
                    ),
                }
            }
            filename = str(getattr(document_media, "original_filename", "") or "")
            suffix = PurePath(filename).suffix.lower().lstrip(".")
            document_type = (
                "jpeg" if suffix in {"jpg", "jpeg"}
                else suffix if suffix in {"png", "pdf"}
                else "image"
            )
            record = KycService.submit_kyc(
                user_id=user.id,
                id_type=id_type,
                id_number=id_number,
                document_url=document_url,
                selfie_url=selfie_url,
                country=(
                    str(request.form.get("country") or "").strip().upper()
                    if len(str(request.form.get("country") or "").strip()) == 2
                    and str(request.form.get("country") or "").strip().isalpha()
                    else None
                ),
                address_line1=str(request.form.get("address_line1") or "").strip()[:255] or None,
                address_line2=str(request.form.get("address_line2") or "").strip()[:255] or None,
                city=str(request.form.get("city") or "").strip()[:120] or None,
                state=str(request.form.get("state") or "").strip()[:120] or None,
                postal_code=str(request.form.get("postal_code") or "").strip()[:20] or None,
                record_type=f"{id_type}_verification",
                document_type=document_type,
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
                scope=scope,
            )
            kyc_committed = True
            data = _serialize_record(record, user, uploaded_media)
            response = Response(
                current_app.json.dumps({"success": True, "data": data}),
                status=201,
                mimetype="application/json",
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        except ValueError:
            db.session.rollback()
            if not kyc_committed:
                _cleanup_new_media(created_media, user)
            return error_response(
                "kyc_upload_rejected",
                "The uploaded file could not be accepted. Check its type, size, and image quality.",
                400,
            )
        except Exception:
            db.session.rollback()
            if not kyc_committed:
                _cleanup_new_media(created_media, user)
            logger.exception(
                "Native KYC submission failed for account %s",
                getattr(user, "public_id", "unknown"),
            )
            return error_response(
                "kyc_submission_unavailable",
                "AFCON360 could not submit your verification documents. Please try again.",
                503,
            )

    @mobile_api_bp.post("/kyc/replacements")
    @limiter.limit("8 per hour", key_func=get_remote_address)
    @bearer_required("user")
    def mobile_kyc_replace_document():
        from app.kyc.models import KycRecord
        from app.kyc.services import KycService
        from app.kyc.reupload import (
            clear_individual_reupload_request,
            get_individual_reupload_request,
            load_reupload_token,
        )
        from app.audit.forensic_audit import ForensicAuditService

        user = _native_user()
        uploaded_media = None
        created_media = False
        replacement_committed = False
        audit_id = None
        token = str(request.form.get("replacement_token") or "").strip()
        try:
            payload = load_reupload_token(token, user.public_id)
            if payload.get("kind") != "individual":
                raise ValueError("Invalid replacement request.")
            document_key = payload.get("document_key")
            if document_key not in {"document", "selfie"}:
                raise ValueError("Invalid replacement request.")
            record_id = payload.get("entity_id")
            if isinstance(record_id, bool) or not isinstance(record_id, int):
                raise ValueError("Invalid replacement request.")

            record = KycRecord.query.filter_by(
                id=record_id,
                user_id=user.id,
                is_deleted=False,
            ).first()
            if record is None:
                return error_response(
                    "kyc_replacement_not_found",
                    "This replacement request is no longer available.",
                    404,
                )
            active_request = get_individual_reupload_request(record.compliance_notes)
            if (
                not active_request
                or active_request.get("document_key") != document_key
            ):
                return error_response(
                    "kyc_replacement_not_active",
                    "This replacement request is no longer active.",
                    409,
                )

            file_storage = (
                request.files.get(document_key)
                or request.files.get("replacement_file")
            )
            if file_storage is None or not (file_storage.filename or "").strip():
                return error_response(
                    "kyc_replacement_file_required",
                    "Upload the replacement document requested by compliance.",
                    400,
                )

            audit_id = ForensicAuditService.log_attempt(
                entity_type="kyc",
                entity_id=str(record.id),
                action="native_document_replacement",
                user_id=user.id,
                details={"document_key": document_key, "surface": "native_user"},
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
            )
            uploaded_media, replacement_url, created_media = _upload_private_kyc_file(
                file_storage, user, document_key
            )
            setattr(
                record,
                "document_url" if document_key == "document" else "selfie_url",
                replacement_url,
            )
            _set_record_media_reference(record, document_key, uploaded_media)
            record.status = "pending"
            record.compliance_status = "pending"
            record.compliance_notes = clear_individual_reupload_request(
                record.compliance_notes
            )
            record.checked_by = None
            record.compliance_reviewed_at = None
            record.compliance_reviewed_by = None
            record.verified_at = None
            record.expiry_date = None
            record.rejection_reason = None
            db.session.commit()
            replacement_committed = True
            KycService.invalidate_user_kyc_cache(user.id)
            try:
                ForensicAuditService.log_completion(
                    audit_id=audit_id,
                    status="completed",
                    result_details={
                        "record_id": record.id,
                        "document_key": document_key,
                        "media_id": uploaded_media.public_id,
                    },
                )
            except Exception:
                logger.exception("Native KYC replacement completion audit failed")
            media_items = _get_owned_private_media(user)
            data = _serialize_record(record, user, media_items)
            response = Response(
                current_app.json.dumps({"success": True, "data": data}),
                status=200,
                mimetype="application/json",
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        except ValueError:
            db.session.rollback()
            if not replacement_committed and uploaded_media is not None and created_media:
                _cleanup_new_media([uploaded_media], user)
            return error_response(
                "kyc_replacement_invalid",
                "This replacement request is invalid or expired. Refresh your verification history and try again.",
                400,
            )
        except Exception:
            db.session.rollback()
            if not replacement_committed and uploaded_media is not None and created_media:
                _cleanup_new_media([uploaded_media], user)
            if audit_id and not replacement_committed:
                try:
                    ForensicAuditService.log_completion(
                        audit_id=audit_id,
                        status="failed",
                        result_details={"reason": "native_replacement_failed"},
                    )
                except Exception:
                    logger.exception("Native KYC replacement failure audit could not be completed")
            logger.exception(
                "Native KYC replacement failed for account %s",
                getattr(user, "public_id", "unknown"),
            )
            return error_response(
                "kyc_replacement_unavailable",
                "AFCON360 could not submit this replacement document. Please try again.",
                503,
            )

    @mobile_api_bp.get("/kyc/documents/<string:media_public_id>")
    @limiter.limit("20 per minute", key_func=get_remote_address)
    @bearer_required("user")
    def mobile_kyc_document_access(media_public_id):
        from app.audit.forensic_audit import ForensicAuditService

        user = _native_user()
        try:
            records = _get_user_records(user)
            media_items = _get_owned_private_media(user)
            media = next(
                (
                    item for item in media_items
                    if str(getattr(item, "public_id", "")) == str(media_public_id)
                ),
                None,
            )
            if (
                media is None
                or not getattr(media, "storage_key", None)
                or not _record_references_any_media(records, media)
            ):
                return error_response(
                    "kyc_document_not_found",
                    "This verification document is not available.",
                    404,
                )

            mime_type = _mime_for_media(media)
            if not mime_type:
                return error_response(
                    "kyc_document_not_found",
                    "This verification document is not available.",
                    404,
                )

            audit_id = ForensicAuditService.log_attempt(
                entity_type="kyc_media",
                entity_id=str(media.public_id),
                action="native_document_access",
                user_id=user.id,
                details={"surface": "native_user"},
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
            )
            from app.media.storage import get_storage_backend_for_media

            backend = get_storage_backend_for_media(media)
            if getattr(media, "storage_version_id", None):
                file_stream = backend.get_raw(
                    media.storage_key, version_id=media.storage_version_id
                )
            else:
                file_stream = backend.get_raw(media.storage_key)
            if file_stream is None:
                return error_response(
                    "kyc_document_unavailable",
                    "This verification document is temporarily unavailable.",
                    503,
                )
            filename = secure_filename(
                str(getattr(media, "original_filename", "") or "kyc-document")
            ) or "kyc-document"
            as_download = request.args.get("download", "").strip().lower() in {"1", "true", "yes"}
            disposition = "attachment" if as_download else "inline"

            def stream_file():
                try:
                    while True:
                        chunk = file_stream.read(64 * 1024)
                        if not chunk:
                            break
                        yield chunk
                finally:
                    close = getattr(file_stream, "close", None)
                    if callable(close):
                        close()

            response = Response(
                stream_file(),
                status=200,
                mimetype=mime_type,
                direct_passthrough=True,
            )
            response.headers["Content-Disposition"] = (
                f'{disposition}; filename="{filename}"'
            )
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Pragma"] = "no-cache"
            response.headers["X-Content-Type-Options"] = "nosniff"
            if getattr(media, "file_size", None):
                response.headers["Content-Length"] = str(media.file_size)
            if audit_id:
                ForensicAuditService.log_completion(
                    audit_id=audit_id,
                    status="authorized",
                    result_details={"media_id": media.public_id},
                )
            return response
        except Exception:
            logger.exception(
                "Native KYC document access failed for account %s",
                getattr(user, "public_id", "unknown"),
            )
            return error_response(
                "kyc_document_unavailable",
                "This verification document is temporarily unavailable.",
                503,
            )
