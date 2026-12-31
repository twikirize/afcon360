# app/media/routes.py

import os
import uuid as uuid_lib
from flask import Blueprint, request, jsonify, current_app, send_file, abort
from flask_login import login_required, current_user
from werkzeug.utils import safe_join
from app.extensions import limiter, db

media_bp = Blueprint('media', __name__, url_prefix='/api/media')


def _is_platform_media_admin(user) -> bool:
    """Only platform owner/admin roles can inspect or operate media globally."""
    if not getattr(user, "is_authenticated", False):
        return False
    from app.auth.helpers import has_global_role

    return bool(has_global_role(user, "owner", "super_admin", "admin"))


def _can_manage_entity_media(module: str, entity_id: str, user) -> bool:
    """Authorize media writes against the canonical owner of a real module entity."""
    if not getattr(user, "is_authenticated", False):
        return False

    # User profile media and generic KYC uploads are strictly self-owned.
    # Staff KYC evidence must use the separately audited, case-scoped endpoints.
    if module in {"user", "kyc"}:
        return _is_media_entity_owner(entity_id, user)

    if module in {"accommodation", "accommodation_documents"}:
        from app.accommodation.models.property import Property
        from app.accommodation.services.identity_service import AccommodationIdentityService

        prop = db.session.query(Property).filter(
            Property.public_id == entity_id,
            Property.is_deleted == False,
        ).first()
        return bool(
            prop and AccommodationIdentityService.can_manage_property(
                user, prop.owner_user_id, prop.owner_org_id
            )
        )

    if module == "transport_documents":
        from app.identity.models.user import User
        from app.transport.models import DriverProfile
        from app.auth.helpers import has_global_role

        document_owner = User.query.filter_by(
            public_id=entity_id,
            is_deleted=False,
            is_active=True,
        ).first()
        if document_owner is None:
            return False
        driver_profile = DriverProfile.query.filter_by(
            user_id=document_owner.id,
            is_deleted=False,
        ).first()
        if driver_profile is None:
            return False
        return bool(
            document_owner.id == user.id
            or has_global_role(
                user,
                "owner",
                "super_admin",
                "admin",
                "transport_admin",
                "compliance_officer",
            )
        )

    if module == "events":
        from app.events.models import Event
        from app.events.permissions import can_manage_event

        event = Event.query.filter_by(
            public_id=entity_id,
            is_deleted=False,
        ).first()
        if event is None:
            return False
        allowed, _reason = can_manage_event(user, event)
        return bool(allowed)

    if module in {"transport", "transport_vehicle_documents"}:
        from app.identity.models.user import User
        from app.identity.models.organisation import Organisation
        from app.identity.services.organization_permissions import OrganizationPermissionService
        from app.transport.models import (
            DriverProfile,
            OrganisationTransportProfile,
            Vehicle,
        )
        from app.auth.helpers import has_global_role

        is_platform_transport_admin = has_global_role(
            user, "owner", "super_admin", "admin", "transport_admin"
        )

        # Vehicle currently has no public_id. Media therefore uses the stable
        # public owner ID (User.public_id or Organisation.org_id), and only
        # owners with a real non-deleted vehicle may manage that owner scope.
        owner_user = User.query.filter_by(
            public_id=entity_id,
            is_deleted=False,
        ).first()
        if owner_user is not None:
            personal_vehicle = Vehicle.query.filter_by(
                owner_type="user",
                owner_id=owner_user.id,
                is_deleted=False,
            ).first()
            driver_profile = DriverProfile.query.filter_by(
                user_id=owner_user.id,
                is_deleted=False,
            ).first()
            driver_vehicle = None
            if driver_profile is not None:
                driver_vehicle = Vehicle.query.filter_by(
                    owner_type="driver",
                    owner_id=driver_profile.id,
                    is_deleted=False,
                ).first()
            if personal_vehicle is None and driver_vehicle is None:
                return False
            return bool(owner_user.id == user.id or is_platform_transport_admin)

        organisation = Organisation.query.filter_by(
            org_id=entity_id,
            is_deleted=False,
            is_active=True,
        ).first()
        if organisation is None:
            return False
        transport_profile = OrganisationTransportProfile.query.filter_by(
            organisation_id=organisation.id,
            is_deleted=False,
        ).first()
        if transport_profile is None:
            return False
        fleet_vehicle = Vehicle.query.filter_by(
            owner_type="organisation",
            owner_id=organisation.id,
            is_deleted=False,
        ).first()
        if fleet_vehicle is None:
            return False
        if is_platform_transport_admin:
            return True
        return bool(
            OrganizationPermissionService.has_permission(
                user, organisation, "org.transport.manage"
            )
        )

    # TODO(Tourism media integration): connect the approved Tourism owner
    # resolver at THIS decision point once Tourism ships its canonical media-
    # owning resource and permission service. Resolve a persisted resource by
    # public_id, then prove its current individual/organisation owner through
    # Tourism's provider-participation, active membership and scoped-permission
    # rules. Enforce MODULE_FLAGS["tourism"], soft-delete and resource scope.
    # Never grant access from a tourism_admin role, arbitrary UUID, or client-
    # supplied organisation ID. Keep this fail-closed until PostgreSQL tests
    # prove cross-operator denial and authorised owner writes.
    return False


def _is_media_entity_owner(entity_id: str, user) -> bool:
    """Return whether an authenticated account owns the requested media entity."""
    if not getattr(user, "is_authenticated", False):
        return False
    public_id = getattr(user, "public_id", None)
    if not public_id:
        return False
    try:
        return uuid_lib.UUID(str(public_id)) == uuid_lib.UUID(str(entity_id))
    except (ValueError, TypeError, AttributeError):
        return False


def _safe_local_media_storage_key(filename: str):
    """Return a root-relative key only after Werkzeug proves path containment."""
    if not isinstance(filename, str) or not filename:
        return None
    configured_root = current_app.config.get(
        'MEDIA_LOCAL_PATH', '/tmp/afcon360_media'
    )
    try:
        root = os.path.realpath(
            os.path.expanduser(os.fspath(configured_root))
        )
        candidate = safe_join(root, filename)
        if candidate is None:
            return None
        relative = os.path.relpath(candidate, root)
    except (OSError, TypeError, ValueError):
        return None
    if relative in {"", "."} or relative == os.pardir or relative.startswith(
        os.pardir + os.sep
    ):
        return None
    return relative.replace(os.sep, "/")


def _media_access_urls(media):
    """Return only application-owned delivery links for object-backed media."""
    from app.media.service import MediaService

    return MediaService.get_access_urls(media)


def _media_for_local_storage_key(storage_key: str, components: list[str]):
    """Resolve a local raw/derived object to its media privacy record."""
    from app.media.models import Media

    raw_index = (
        3 if len(components) >= 5 and components[2] == "private"
        else 2
    )
    if len(components) > raw_index + 1 and components[raw_index] == "raw":
        return Media.query.filter_by(
            storage_key=storage_key,
        ).first()

    # Image/document variants use {module}/{entity_uuid}/{media_uuid}_{variant}.
    variant_index = 3 if len(components) == 4 and components[2] == "private" else 2
    if len(components) == variant_index + 1:
        media_prefix = components[variant_index].split("_", 1)[0]
        if len(media_prefix) == 32:
            try:
                media_public_id = str(uuid_lib.UUID(hex=media_prefix))
            except (ValueError, TypeError, AttributeError):
                return None
            return Media.query.filter_by(
                public_id=media_public_id,
            ).first()
    return None


def _open_media_object(backend, storage_key: str, version_id: str | None = None):
    """Open one exact object version when the backend supports versioned reads."""
    if version_id:
        return backend.get_raw(storage_key, version_id=version_id)
    return backend.get_raw(storage_key)


def _delete_media_object(backend, storage_key: str, version_id: str | None = None):
    """Delete only the exact object version when a provider version is recorded."""
    if version_id:
        return backend.delete(storage_key, version_id=version_id)
    return backend.delete(storage_key)


def _check_media_database_health():
    """Probe database availability without returning driver exception details."""
    from sqlalchemy import literal, select

    try:
        db.session.execute(select(literal(1)))
        return True, None
    except Exception:
        current_app.logger.exception(
            "Media health database connectivity check failed"
        )
        return False, "Database connectivity check failed."


@media_bp.route('/upload/<module>', methods=['POST'])
@login_required
@limiter.limit("50 per minute")
def upload(module: str):
    """
    Upload photo for a module.
    Requires: multipart/form-data with 'file' and 'entity_id' fields.
    Returns: 202 Accepted with media_id and poll URL.
    CSRF: Protected by Flask-WTF (POST method in WTF_CSRF_METHODS).
    """
    from app.media.service import MediaService

    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']
    entity_id = request.form.get('entity_id')
    caption = request.form.get('caption')
    is_cover = request.form.get('is_cover', 'false').lower() == 'true'
    category = request.form.get('category', 'other')

    if not entity_id:
        return jsonify({'error': 'entity_id required'}), 400
    if not _can_manage_entity_media(module, entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    try:
        result = MediaService.upload_photo(
            file=file,
            module=module,
            entity_id=entity_id,
            uploader_user_id=current_user.id,  # internal BIGINT
            caption=caption,
            is_cover=is_cover,
            category=category,
        )
        return jsonify(result), 202
    except ValueError:
        current_app.logger.info(
            "Media upload rejected by validation for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Invalid media upload details.'}), 400
    except Exception as e:
        current_app.logger.exception(f"Media upload error: {e}")
        return jsonify({'error': 'Upload failed. Please try again.'}), 500


@media_bp.route('/youtube/<module>', methods=['POST'])
@login_required
@limiter.limit("20 per minute")
def submit_youtube(module: str):
    """Submit a YouTube URL for a module entity."""
    from app.media.service import MediaService
    data = request.get_json()
    if not data or 'youtube_url' not in data or 'entity_id' not in data:
        return jsonify({'error': 'youtube_url and entity_id required'}), 400
    if not _can_manage_entity_media(module, data['entity_id'], current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    try:
        result = MediaService.submit_youtube_url(
            youtube_url=data['youtube_url'],
            module=module,
            entity_id=data['entity_id'],
            uploader_user_id=current_user.id,
            caption=data.get('caption')
        )
        return jsonify(result), 201
    except ValueError:
        current_app.logger.info(
            "YouTube media submission rejected by validation for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Invalid YouTube media details.'}), 400


@media_bp.route('/status/<media_public_id>', methods=['GET'])
@login_required
def status(media_public_id: str):
    """Poll processing status for a media item."""
    from app.media.models import Media
    media = db.session.query(Media).filter(
        Media.public_id == media_public_id,
        Media.is_deleted == False
    ).first()
    if not media:
        return jsonify({'error': 'Not found'}), 404
    if not _can_manage_entity_media(media.module, media.entity_id, current_user):
        abort(404)
    return jsonify({
        'media_id': media.public_id,
        'status': media.status,
        'urls': _media_access_urls(media),
        # Persisted worker exceptions may contain file paths, provider details,
        # or other internals. Keep the response contract but expose only a
        # stable user-facing message for terminal processing failures.
        'error': (
            'Media processing failed. Please try again or contact support.'
            if media.status == 'failed' else None
        )
    })



def _media_record_is_public(media) -> bool:
    """Require both the Media flag and the real owning entity's public state."""
    module_config = current_app.config.get("MEDIA_MODULE_CONFIG", {}).get(
        getattr(media, "module", "")
    )
    if (
        not module_config
        or not bool(getattr(media, "is_public", True))
        or not bool(module_config.get("is_public", True))
    ):
        return False

    if media.module == "user":
        from app.identity.models.user import User

        account = User.query.filter_by(
            public_id=media.entity_id,
            is_deleted=False,
            is_active=True,
        ).first()
        return account is not None

    if media.module == "accommodation":
        from app.accommodation.models.property import Property

        property_row = db.session.query(Property).filter(
            Property.public_id == media.entity_id,
            Property.is_deleted == False,
        ).first()
        return bool(
            property_row
            and property_row.is_active
            and property_row.is_publicly_visible
            and property_row.visibility == "public"
            and property_row.status in {"active", "published"}
        )

    if media.module == "events":
        from app.events.models import Event

        event = Event.query.filter_by(
            public_id=media.entity_id,
            is_deleted=False,
        ).first()
        status_value = getattr(
            getattr(event, "status", None), "value",
            getattr(event, "status", None),
        )
        return bool(event and str(status_value).lower() == "published")

    if media.module == "transport":
        # Vehicle has no stable public_id, so owner-scoped media cannot be
        # published safely per vehicle. Keep private until Media references a
        # specific public Vehicle identity.
        return False

    # KYC is private by configuration. Tourism must remain non-public until
    # its canonical listing/publication and safety-readiness resolver is shipped.
    # When Tourism is integrated, connect that resolver here as well as in
    # _can_manage_entity_media(); a Media.is_public flag alone is never enough.
    # Unknown modules must never inherit public access.
    return False


def _media_record_can_be_read(media) -> bool:
    """Authorize by current entity ownership, never historical uploader identity."""
    if _media_record_is_public(media):
        return True
    return _can_manage_entity_media(
        media.module, media.entity_id, current_user
    )


def _serve_media_record(media_public_id: str, *, download: bool, variant: str | None = None):
    """Stream a media-ID object only after record-level authorization."""
    from app.media.models import Media
    from app.media.service import MediaService
    from app.media.storage import get_storage_backend_for_media

    media = db.session.query(Media).filter(
        Media.public_id == media_public_id,
        Media.is_deleted == False,
    ).first()
    if (
        not media
        or not media.storage_key
        or MediaService.is_system_internal_storage_key(media.storage_key)
        or not _media_record_can_be_read(media)
    ):
        abort(404)

    storage_key = media.storage_key
    version_id = media.storage_version_id
    if variant is not None:
        if variant not in {"tiny", "small", "medium", "large"}:
            abort(404)
        try:
            safe_module, canonical_entity_id = MediaService.validate_storage_identity(
                media.module, media.entity_id
            )
            entity_hex = MediaService.storage_entity_namespace_id(
                safe_module, canonical_entity_id
            )
            media_hex = uuid_lib.UUID(media.public_id).hex
        except (ValueError, TypeError, AttributeError):
            abort(404)
        module_public_default = current_app.config.get(
            "MEDIA_MODULE_CONFIG", {}
        ).get(safe_module, {}).get("is_public", True)
        private_segment = (
            "/private" if not media.is_public and module_public_default else ""
        )
        storage_key = (
            f"{safe_module}/{entity_hex}{private_segment}/"
            f"{media_hex}_{variant}.webp"
        )
        version_id = None

    try:
        backend = get_storage_backend_for_media(media)
        stored_file = (
            backend.get_raw(storage_key, version_id=version_id)
            if version_id
            else backend.get_raw(storage_key)
        )
    except (FileNotFoundError, OSError, ValueError, LookupError, RuntimeError):
        abort(404)

    filename = (
        media.original_filename or f"{media.public_id}.bin"
        if variant is None
        else f"{media.public_id}_{variant}.webp"
    )
    mimetype = (
        "image/webp" if variant is not None
        else media.mime_type or "application/octet-stream"
    )
    response = send_file(
        stored_file,
        mimetype=mimetype,
        as_attachment=download,
        download_name=filename,
        conditional=False,
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    is_public = _media_record_is_public(media)
    if is_public:
        response.headers["Cache-Control"] = "public, max-age=300"
    else:
        response.headers["Cache-Control"] = "private, no-store"
    return response



@media_bp.route('/accommodation-photos/<int:photo_id>/original', methods=['GET'])
def legacy_accommodation_photo_original(photo_id: int):
    """Serve a legacy PropertyPhoto from its recorded location and property ACL."""
    from flask import send_file
    from app.accommodation.models.property import PropertyPhoto
    from app.media.storage import get_storage_backend_for_location

    photo = db.session.query(PropertyPhoto).filter(
        PropertyPhoto.id == photo_id,
        PropertyPhoto.is_deleted == False,
    ).first()
    if (
        not photo
        or not photo.storage_key
        or not photo.storage_location_key
        or not photo.property
        or getattr(photo.property, "is_deleted", False)
    ):
        abort(404)

    property_obj = photo.property
    is_public = bool(
        property_obj.is_active
        and property_obj.is_publicly_visible
        and property_obj.visibility == "public"
        and property_obj.status in {"active", "published"}
    )
    can_manage = _can_manage_entity_media(
        "accommodation", str(property_obj.public_id), current_user
    )
    if not (is_public or can_manage):
        abort(404)

    try:
        backend = get_storage_backend_for_location(
            photo.storage_location_key
        )
        stored_file = backend.get_raw(photo.storage_key)
    except (FileNotFoundError, OSError, ValueError, LookupError, RuntimeError):
        abort(404)

    response = send_file(
        stored_file,
        mimetype=photo.mime_type or "application/octet-stream",
        conditional=False,
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    if is_public:
        response.headers["Cache-Control"] = "public, max-age=300"
    else:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@media_bp.route('/<media_public_id>/original', methods=['GET'])
def media_original(media_public_id: str):
    """Permanently resolve the original object by media_public_id."""
    return _serve_media_record(media_public_id, download=False)


@media_bp.route('/<media_public_id>/download', methods=['GET'])
def media_download(media_public_id: str):
    """Download the original object by media_public_id after authorization."""
    return _serve_media_record(media_public_id, download=True)


@media_bp.route('/<media_public_id>/variants/<variant>', methods=['GET'])
def media_variant(media_public_id: str, variant: str):
    """Resolve a generated image variant using the media row's recorded location."""
    return _serve_media_record(media_public_id, download=False, variant=variant)


@media_bp.route('/entity/<module>/<entity_id>', methods=['GET'])
@login_required
def get_entity_media(module: str, entity_id: str):
    """Get all media for a module entity."""
    from app.media.service import MediaService

    module_config = current_app.config.get('MEDIA_MODULE_CONFIG', {}).get(module)
    if not module_config:
        abort(404)

    if not module_config.get('is_public', True) and not _can_manage_entity_media(
        module, entity_id, current_user
    ):
        # Private namespaces (KYC, Accommodation verification and Transport
        # documents) use their owning module's real resource-level ACL.
        abort(404)

    items = MediaService.get_for_entity(module, entity_id)
    # Filter by the effective entity/media access policy. For accommodation
    # this includes property publication visibility, not only the Media flag.
    items = [item for item in items if _media_record_can_be_read(item)]

    return jsonify([{
        'media_id': m.public_id,
        'media_type': m.media_type,
        'urls': _media_access_urls(m),
        'caption': m.caption,
        'category': (m.processing_metadata or {}).get('photo_category', 'other'),
        'is_cover': m.is_cover,
        'display_order': m.display_order,
        'status': m.status
    } for m in items])


@media_bp.route('/delete/<media_public_id>', methods=['DELETE'])
@login_required
def delete(media_public_id: str):
    """Soft-delete a media item."""
    from app.media.service import MediaService
    from app.media.models import Media

    media = db.session.query(Media).filter(
        Media.public_id == media_public_id,
        Media.is_deleted == False,
    ).first()
    if not media:
        return jsonify({'error': 'Not found or already deleted'}), 404
    if not _can_manage_entity_media(media.module, media.entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403
    success = MediaService.delete(media_public_id, current_user.id)
    if not success:
        return jsonify({'error': 'Not found or already deleted'}), 404
    return jsonify({'deleted': True})


@media_bp.route('/set-cover/<media_public_id>', methods=['POST'])
@login_required
def set_cover(media_public_id: str):
    """Set a media item as the cover image for its entity."""
    from app.media.models import Media

    media = db.session.query(Media).filter(
        Media.public_id == media_public_id,
        Media.is_deleted == False
    ).first()

    if not media:
        return jsonify({'error': 'Media not found'}), 404
    if not _can_manage_entity_media(media.module, media.entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    # Remove cover from other media for same entity
    db.session.query(Media).filter(
        Media.module == media.module,
        Media.entity_id == media.entity_id,
        Media.is_deleted == False
    ).update({'is_cover': False})

    # Set this as cover
    media.is_cover = True
    db.session.commit()

    return jsonify({'success': True, 'media_id': media_public_id})


@media_bp.route('/reorder/<module>/<entity_id>', methods=['POST'])
@login_required
def reorder(module: str, entity_id: str):
    """Persist a host's gallery order using public media identifiers."""
    from app.media.models import Media

    if not _can_manage_entity_media(module, entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403
    payload = request.get_json(silent=True) or {}
    media_ids = payload.get('media_ids')
    if not isinstance(media_ids, list) or len(media_ids) > 100:
        return jsonify({'error': 'media_ids must be a list of at most 100 items'}), 400

    items = db.session.query(Media).filter(
        Media.module == module,
        Media.entity_id == entity_id,
        Media.public_id.in_(media_ids),
        Media.is_deleted == False,
    ).all()
    if len(items) != len(media_ids):
        return jsonify({'error': 'One or more media items do not belong to this property'}), 400
    by_public_id = {item.public_id: item for item in items}
    for order, public_id in enumerate(media_ids):
        by_public_id[public_id].display_order = order
    db.session.commit()
    return jsonify({'success': True})


@media_bp.route('/health', methods=['GET'])
@login_required
def media_health():
    """
    Health check endpoint for media system.
    Returns system status, queue health, and processing metrics.
    """
    if not _is_platform_media_admin(current_user):
        abort(403)

    from sqlalchemy import func, select
    from datetime import datetime, timezone
    from app.media.models import Media

    db_healthy, db_error = _check_media_database_health()

    counts = {}
    for status_name in ['pending', 'processing', 'ready', 'failed']:
        counts[status_name] = db.session.scalar(
            select(func.count()).select_from(Media).where(Media.status == status_name)
        ) or 0

    counts['total'] = sum(counts.values())

    oldest_stuck = db.session.execute(
        select(
            Media.public_id,
            Media.status,
            Media.created_at,
            Media.processing_attempts,
        )
        .where(Media.status.in_(['pending', 'processing']))
        .order_by(Media.created_at.asc())
        .limit(1)
    ).first()

    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    failed_today = db.session.scalar(
        select(func.count())
        .select_from(Media)
        .where(Media.status == 'failed', Media.failed_at >= today)
    ) or 0

    celery_healthy = False
    celery_workers = 0
    try:
        from app.celery_app import celery_app
        inspect = celery_app.control.inspect()
        if inspect:
            active = inspect.active()
            if active:
                celery_healthy = True
                celery_workers = len(active)
    except Exception:
        celery_healthy = False

    if db_healthy and celery_healthy:
        overall_status = 'ok'
    elif db_healthy:
        overall_status = 'degraded'
    else:
        overall_status = 'unhealthy'

    return jsonify({
        'status': overall_status,
        'database': {
            'healthy': db_healthy,
            'error': db_error
        },
        'celery': {
            'healthy': celery_healthy,
            'workers': celery_workers
        },
        'media_counts': counts,
        'oldest_stuck': {
            'public_id': oldest_stuck[0] if oldest_stuck else None,
            'status': oldest_stuck[1] if oldest_stuck else None,
            'created_at': oldest_stuck[2].isoformat() if oldest_stuck else None,
            'attempts': oldest_stuck[3] if oldest_stuck else None
        } if oldest_stuck else None,
        'failed_today': failed_today,
        'timestamp': datetime.now(timezone.utc).isoformat()
    })


@media_bp.route('/admin/retry-failed', methods=['POST'])
@login_required
def retry_failed_media():
    """
    Admin endpoint to manually retry failed media.
    """
    if not _is_platform_media_admin(current_user):
        abort(403)

    from app.media.tasks import process_media_task
    from app.media.models import Media

    data = request.get_json(silent=True) or {}
    media_id = data.get('media_id')

    if media_id:
        media = db.session.query(Media).filter(
            Media.public_id == media_id,
            Media.is_deleted == False
        ).first()
        if not media:
            return jsonify({'error': 'Media not found'}), 404

        media.status = 'pending'
        media.processing_attempts = 0
        media.failed_at = None
        db.session.commit()

        task = process_media_task.delay(media.id)
        return jsonify({
            'success': True,
            'media_id': media_id,
            'task_id': task.id,
            'message': 'Media re-queued for processing'
        })
    else:
        failed_media = db.session.query(Media).filter(
            Media.status == 'failed',
            Media.is_deleted == False
        ).all()
        count = len(failed_media)
        for media in failed_media:
            media.status = 'pending'
            media.processing_attempts = 0
            media.failed_at = None
            db.session.commit()
            process_media_task.delay(media.id)

        return jsonify({
            'success': True,
            'count': count,
            'message': f'Re-queued {count} failed media items for processing'
        })


@media_bp.route('/files/<path:filename>', methods=['GET'])
def serve_local_file(filename: str):
    """
    Serve local media through the hardened storage backend.

    Public module files remain anonymously readable. Private module files are
    owner-only here; privileged correction reviewers use the separate,
    case-scoped evidence endpoint rather than this generic file URL.
    """
    storage_key = _safe_local_media_storage_key(filename)
    if not storage_key:
        abort(404)
    components = storage_key.split('/')
    if (
        len(components) < 2
        or not components[0]
        or components[0] == 'chunks'
        or (len(components) >= 3 and components[2] == 'staging')
    ):
        abort(404)

    module_config = current_app.config.get('MEDIA_MODULE_CONFIG', {}).get(components[0])
    if not module_config:
        # Unknown namespaces must not inherit the public-module default.
        abort(404)

    media_record = _media_for_local_storage_key(storage_key, components)
    # Unindexed paths have no authoritative owner/visibility record. Legacy
    # accommodation photos are served by their dedicated property-scoped route.
    if (
        media_record is None
        or getattr(media_record, "is_deleted", False)
    ):
        abort(404)
    media_is_public = _media_record_is_public(media_record)
    if not (media_is_public or _can_manage_entity_media(
        media_record.module, media_record.entity_id, current_user
    )):
        abort(404)

    from app.media.storage import get_storage_backend_for_location, get_storage_backend_for_media
    try:
        if media_record is not None:
            if getattr(media_record, "storage_backend", None) != "local":
                abort(404)
            backend = get_storage_backend_for_media(media_record)
        else:
            # Legacy accommodation photos are first-class media records too.
            # Do not infer a local root for an unindexed key: require the exact
            # location persisted on the owning PropertyPhoto row.
            from app.accommodation.models.property import PropertyPhoto

            legacy_photo = db.session.query(PropertyPhoto).filter_by(
                storage_key=storage_key
            ).first()
            if (
                legacy_photo is None
                or getattr(legacy_photo, "is_deleted", False)
                or not legacy_photo.storage_location_key
                or not legacy_photo.property
                or getattr(legacy_photo.property, "is_deleted", False)
            ):
                abort(404)
            legacy_property = legacy_photo.property
            property_is_public = bool(
                legacy_property.is_active
                and legacy_property.is_publicly_visible
                and legacy_property.visibility == "public"
                and legacy_property.status in {"active", "published"}
            )
            can_manage_legacy_property = _can_manage_entity_media(
                "accommodation",
                str(legacy_property.public_id),
                current_user,
            )
            if not (property_is_public or can_manage_legacy_property):
                abort(404)
            backend = get_storage_backend_for_location(
                legacy_photo.storage_location_key
            )
        stored_file = backend.get_raw(storage_key)
    except (FileNotFoundError, OSError, ValueError, LookupError):
        abort(404)

    lower_name = components[-1].lower()
    mimetype = None
    if lower_name.endswith('.pdf'):
        mimetype = 'application/pdf'
    elif lower_name.endswith(('.jpg', '.jpeg')):
        mimetype = 'image/jpeg'
    elif lower_name.endswith('.png'):
        mimetype = 'image/png'
    elif lower_name.endswith('.webp'):
        mimetype = 'image/webp'

    response = send_file(stored_file, mimetype=mimetype, conditional=False, max_age=0)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if lower_name.endswith(('.pdf', '.jpg', '.jpeg', '.png', '.webp')):
        response.headers['Content-Disposition'] = 'inline'
    if not media_is_public:
        response.headers['Cache-Control'] = 'private, no-store'
    return response


# ============================================================================
# CHUNKED / RESUMABLE UPLOAD ENDPOINTS
# ============================================================================
# PostgreSQL is the durable session/progress source. Redis is not involved.

@media_bp.route('/upload/chunk/init', methods=['POST'])
@login_required
@limiter.limit("10 per minute")
def init_chunked_upload():
    """Create a durable resumable-upload session."""
    from datetime import datetime, timedelta, timezone
    from app.media.models import MediaUploadSession
    from app.media.service import MediaService
    from app.media.storage.registry import get_active_storage_location
    from app.media.utils.quota_manager import QuotaManager

    data = request.get_json(silent=True) or request.form
    module = data.get('module')
    entity_id = data.get('entity_id')
    filename = (data.get('filename') or '').strip()
    raw_content_type = data.get('content_type')
    content_type = (
        (str(raw_content_type) if raw_content_type is not None else "")
        .split(";")[0]
        .strip()
        .lower()
    )
    raw_total_size = data.get("total_size", 0)
    raw_total_chunks = data.get("total_chunks", 0)
    if isinstance(raw_total_size, bool) or isinstance(raw_total_chunks, bool):
        return jsonify({'error': 'total_size and total_chunks must be integers'}), 400
    try:
        total_size = int(raw_total_size)
        total_chunks = int(raw_total_chunks)
    except (TypeError, ValueError):
        return jsonify({'error': 'total_size and total_chunks must be integers'}), 400

    if not all([module, entity_id, filename, total_size, total_chunks]):
        return jsonify({'error': 'Missing required fields'}), 400
    if total_size <= 0 or total_chunks <= 0 or total_chunks > 5000 or total_chunks > total_size:
        return jsonify({'error': 'Invalid upload size or chunk count'}), 400
    if not content_type:
        return jsonify({'error': 'A valid content_type is required'}), 400

    try:
        module, entity_id = MediaService.validate_storage_identity(module, entity_id)
    except ValueError:
        current_app.logger.warning(
            "Rejected chunk-upload media identity input for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Invalid media module or entity identifier'}), 400

    module_config = current_app.config['MEDIA_MODULE_CONFIG'].get(module)
    if not module_config:
        return jsonify({'error': f"Unknown module: {module}"}), 400
    if not _can_manage_entity_media(module, entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    max_size = module_config.get('max_size', 20 * 1024 * 1024)
    if total_size > max_size:
        return jsonify({'error': f"File too large. Max {max_size // (1024*1024)}MB"}), 400
    allowed_types = module_config.get('allowed_types', [])
    if content_type not in allowed_types:
        return jsonify({'error': 'This file type is not allowed for this media module.'}), 400
    try:
        QuotaManager.enforce_quota(current_user.id, total_size, module)
    except ValueError:
        current_app.logger.info(
            "Media upload quota rejected for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Storage quota exceeded.'}), 400

    upload_id = str(uuid_lib.uuid4())
    upload_location = get_active_storage_location()
    upload_session = MediaUploadSession(
        public_id=upload_id,
        module=module,
        entity_id=entity_id,
        filename=filename[:255],
        content_type=content_type[:100],
        total_size=total_size,
        total_chunks=total_chunks,
        uploaded_by=current_user.id,
        status='uploading',
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        storage_location_key=upload_location.location_key,
    )
    db.session.add(upload_session)
    db.session.commit()

    return jsonify({
        'upload_id': upload_id,
        'total_chunks': total_chunks,
        'chunk_size': (total_size + total_chunks - 1) // total_chunks,
        'expires_at': upload_session.expires_at.isoformat(),
    }), 201


@media_bp.route('/upload/chunk/<upload_id>', methods=['PUT'])
@login_required
@limiter.limit("100 per minute")
def upload_chunk(upload_id: str):
    """Store or replace one chunk idempotently; persist its manifest in PostgreSQL."""
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256
    from io import BytesIO
    from app.media.models import MediaUploadSession, MediaUploadChunk
    from app.media.storage import get_storage_backend_for_location

    if 'chunk' not in request.files:
        return jsonify({'error': 'No chunk provided'}), 400
    try:
        chunk_index = int(request.form.get('chunk_index', -1))
    except (TypeError, ValueError):
        return jsonify({'error': 'chunk_index must be an integer'}), 400

    upload_session = db.session.query(MediaUploadSession).filter(
        MediaUploadSession.public_id == upload_id,
        MediaUploadSession.is_deleted == False,
    ).with_for_update().first()
    if not upload_session:
        return jsonify({'error': 'Upload session not found'}), 404
    if upload_session.uploaded_by != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    if not _can_manage_entity_media(
        upload_session.module, upload_session.entity_id, current_user
    ):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    expires_at = upload_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        return jsonify({'error': 'Upload session expired'}), 410
    if upload_session.status != 'uploading':
        return jsonify({'error': 'Upload session is not accepting chunks'}), 409
    if chunk_index < 0 or chunk_index >= upload_session.total_chunks:
        return jsonify({'error': 'chunk_index is outside the upload session'}), 400

    chunk = request.files['chunk']
    # Bound memory to this upload's declared chunk size before reading. The
    # request-wide body ceiling is defence in depth, not a replacement for a
    # per-session/per-chunk limit.
    try:
        declared_total_size = int(upload_session.total_size)
        declared_total_chunks = int(upload_session.total_chunks)
    except (TypeError, ValueError, OverflowError):
        return jsonify({'error': 'Upload session size metadata is invalid'}), 409
    if declared_total_size <= 0 or declared_total_chunks <= 0:
        return jsonify({'error': 'Upload session size metadata is invalid'}), 409

    max_chunk_size = (
        declared_total_size + declared_total_chunks - 1
    ) // declared_total_chunks
    payload = chunk.read(max_chunk_size + 1)
    if not payload:
        return jsonify({'error': 'Chunk is empty'}), 400
    if len(payload) > max_chunk_size:
        return jsonify({'error': 'Chunk exceeds the authorized chunk size'}), 413

    existing = db.session.query(MediaUploadChunk).filter_by(
        session_id=upload_session.id,
        chunk_index=chunk_index,
    ).first()
    other_chunks = db.session.query(MediaUploadChunk).filter(
        MediaUploadChunk.session_id == upload_session.id,
        MediaUploadChunk.chunk_index != chunk_index,
    ).all()
    if sum(row.file_size for row in other_chunks) + len(payload) > upload_session.total_size:
        return jsonify({'error': 'Uploaded chunks exceed the declared file size'}), 400

    # Use the database-resolved session UUID, not the untrusted URL segment.
    safe_upload_id = uuid_lib.UUID(upload_session.public_id).hex
    digest = sha256(payload).hexdigest()
    if not upload_session.storage_location_key:
        return jsonify({'error': 'Upload storage location is unavailable; restart this upload.'}), 409

    backend = get_storage_backend_for_location(upload_session.storage_location_key)
    previous = None
    if existing:
        previous = {
            "storage_key": existing.storage_key,
            "storage_version_id": existing.storage_version_id,
            "storage_location_key": (
                existing.storage_location_key or upload_session.storage_location_key
            ),
        }

    # Same-content retries reuse the stored chunk. New content gets a new
    # content-addressed key, so versioned buckets never overwrite an old chunk.
    same_existing_chunk = bool(
        existing
        and existing.file_size == len(payload)
        and existing.sha256_hash == digest
        and existing.storage_location_key == upload_session.storage_location_key
        and existing.storage_key
    )
    storage_key = (
        existing.storage_key
        if same_existing_chunk
        else f"chunks/{safe_upload_id}/{chunk_index:d}/{digest}"
    )
    expected_version_id = (
        existing.storage_version_id if same_existing_chunk else None
    )

    from app.media.storage.chunks import (
        delete_chunk_object,
        save_chunk_object,
    )
    storage_version_id, object_created = save_chunk_object(
        backend,
        storage_key,
        payload,
        chunk.content_type or upload_session.content_type or 'application/octet-stream',
        expected_version_id=expected_version_id,
    )

    if existing:
        existing.storage_key = storage_key
        existing.storage_location_key = upload_session.storage_location_key
        existing.storage_version_id = storage_version_id
        existing.file_size = len(payload)
        existing.sha256_hash = digest
    else:
        db.session.add(MediaUploadChunk(
            session_id=upload_session.id,
            chunk_index=chunk_index,
            storage_key=storage_key,
            file_size=len(payload),
            sha256_hash=digest,
            storage_location_key=upload_session.storage_location_key,
            storage_version_id=storage_version_id,
        ))
    upload_session.expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        if object_created:
            try:
                delete_chunk_object(backend, storage_key, storage_version_id)
            except Exception:
                current_app.logger.warning(
                    "Could not remove uncommitted chunk object %s",
                    storage_key,
                    exc_info=True,
                )
        raise

    if previous and (
        previous["storage_key"] != storage_key
        or previous["storage_location_key"] != upload_session.storage_location_key
        or (
            previous["storage_version_id"]
            and previous["storage_version_id"] != storage_version_id
        )
    ):
        try:
            previous_backend = get_storage_backend_for_location(
                previous["storage_location_key"]
            )
            delete_chunk_object(
                previous_backend,
                previous["storage_key"],
                previous["storage_version_id"],
            )
        except Exception:
            current_app.logger.warning(
                "Could not remove replaced upload chunk %s",
                previous["storage_key"],
                exc_info=True,
            )

    uploaded_count = db.session.query(MediaUploadChunk.id).filter_by(
        session_id=upload_session.id
    ).count()
    return jsonify({
        'chunk_index': chunk_index,
        'uploaded': uploaded_count,
        'total': upload_session.total_chunks,
    }), 200


@media_bp.route('/upload/chunk/<upload_id>/complete', methods=['POST'])
@login_required
@limiter.limit("10 per minute")
def complete_chunked_upload(upload_id: str):
    """Assemble verified chunks and hand off to the canonical media service."""
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256
    import io
    from app.media.models import Media, MediaUploadSession, MediaUploadChunk
    from app.media.service import MediaService
    from app.media.storage import get_storage_backend_for_location

    upload_session = db.session.query(MediaUploadSession).filter(
        MediaUploadSession.public_id == upload_id,
        MediaUploadSession.is_deleted == False,
    ).with_for_update().first()
    if not upload_session:
        return jsonify({'error': 'Upload session not found'}), 404
    if upload_session.uploaded_by != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403
    if not _can_manage_entity_media(
        upload_session.module, upload_session.entity_id, current_user
    ):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    if upload_session.status == 'completed' and upload_session.media_public_id:
        media = db.session.query(Media).filter(
            Media.public_id == upload_session.media_public_id,
            Media.is_deleted == False,
        ).first()
        if not media:
            return jsonify({'error': 'Completed upload media is no longer available'}), 410
        return jsonify({
            'media_id': media.public_id,
            'status': media.status,
            'poll_url': f"/api/media/status/{media.public_id}",
            'idempotent_replay': True,
        }), 202

    # Recover a completion interrupted after MediaService committed its row.
    prior_media = db.session.query(Media).filter(
        Media.upload_session_id == upload_session.public_id,
        Media.is_deleted == False,
    ).first()
    if prior_media:
        upload_session.status = 'completed'
        upload_session.media_public_id = prior_media.public_id
        upload_session.completed_at = datetime.now(timezone.utc)
        upload_session.expires_at = datetime.now(timezone.utc) + timedelta(days=1)
        db.session.commit()
        return jsonify({
            'media_id': prior_media.public_id,
            'status': prior_media.status,
            'poll_url': f"/api/media/status/{prior_media.public_id}",
            'idempotent_replay': True,
        }), 202

    if not upload_session.storage_location_key:
        return jsonify({'error': 'Upload storage location is unavailable; restart this upload.'}), 409

    now = datetime.now(timezone.utc)
    expires_at = upload_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        return jsonify({'error': 'Upload session expired'}), 410
    if upload_session.status == 'assembling':
        updated_at = upload_session.updated_at
        if updated_at and updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if updated_at and updated_at > now - timedelta(minutes=5):
            return jsonify({'error': 'Upload completion is already in progress'}), 409
        upload_session.status = 'uploading'
    if upload_session.status != 'uploading':
        return jsonify({'error': 'Upload session cannot be completed'}), 409

    chunks = db.session.query(MediaUploadChunk).filter_by(
        session_id=upload_session.id
    ).order_by(MediaUploadChunk.chunk_index.asc()).all()
    if len(chunks) != upload_session.total_chunks:
        return jsonify({'error': 'Not all chunks have been uploaded'}), 400
    if [row.chunk_index for row in chunks] != list(range(upload_session.total_chunks)):
        return jsonify({'error': 'Upload contains missing chunk indexes'}), 400
    if sum(row.file_size for row in chunks) != upload_session.total_size:
        return jsonify({'error': 'Uploaded bytes do not match the declared file size'}), 400

    session_pk = upload_session.id
    session_snapshot = {
        'module': upload_session.module,
        'entity_id': upload_session.entity_id,
        'filename': upload_session.filename,
        'content_type': upload_session.content_type,
        'total_chunks': upload_session.total_chunks,
        'total_size': upload_session.total_size,
        'public_id': upload_session.public_id,
        'storage_location_key': upload_session.storage_location_key,
    }
    chunk_snapshot = [
        {
            'storage_key': row.storage_key,
            'file_size': row.file_size,
            'sha256_hash': row.sha256_hash,
            'storage_location_key': row.storage_location_key or upload_session.storage_location_key,
            'storage_version_id': row.storage_version_id,
        }
        for row in chunks
    ]
    upload_session.status = 'assembling'
    db.session.commit()

    assembled = io.BytesIO()
    try:
        for row in chunk_snapshot:
            if not row['storage_location_key']:
                raise RuntimeError("Upload chunk has no recorded storage location.")
            backend = get_storage_backend_for_location(row['storage_location_key'])
            from app.media.storage.chunks import read_chunk_object
            chunk_stream = read_chunk_object(
                backend,
                row['storage_key'],
                row.get('storage_version_id'),
            )
            if not chunk_stream:
                raise ValueError("A stored upload chunk is missing")
            payload = chunk_stream.read()
            if (
                len(payload) != row['file_size']
                or sha256(payload).hexdigest() != row['sha256_hash']
            ):
                raise ValueError("A stored upload chunk failed its integrity check")
            assembled.write(payload)
        if assembled.tell() != session_snapshot['total_size']:
            raise ValueError("Assembled upload size does not match the declaration")
        assembled.seek(0)

        class ChunkedFile:
            def __init__(self, data, filename, content_type):
                self.data = data
                self.filename = filename
                self.content_type = content_type
                self.content_length = len(data.getvalue())

            def read(self, size=-1):
                return self.data.read(size)

            def seek(self, pos, whence=0):
                return self.data.seek(pos, whence)

            def tell(self):
                return self.data.tell()

        result = MediaService.upload_photo(
            file=ChunkedFile(
                assembled,
                session_snapshot['filename'],
                session_snapshot['content_type'],
            ),
            module=session_snapshot['module'],
            entity_id=session_snapshot['entity_id'],
            uploader_user_id=current_user.id,
            upload_session_id=session_snapshot['public_id'],
            storage_location_key=session_snapshot['storage_location_key'],
        )
    except ValueError as exc:
        db.session.rollback()
        current = db.session.get(MediaUploadSession, session_pk)
        if current and current.status == 'assembling':
            current.status = 'uploading'
            current.expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
            db.session.commit()
        current_app.logger.info(
            "Chunked media upload failed validation for session %s",
            upload_id,
        )
        return jsonify({'error': 'The uploaded file failed validation.'}), 400
    except Exception as exc:
        current_app.logger.exception("Chunked upload completion failed: %s", exc)
        db.session.rollback()
        current = db.session.get(MediaUploadSession, session_pk)
        if current and current.status == 'assembling':
            current.status = 'uploading'
            current.expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
            db.session.commit()
        return jsonify({'error': 'Upload could not be completed'}), 500

    current = db.session.get(MediaUploadSession, session_pk)
    if current:
        current.status = 'completed'
        current.media_public_id = result.get('media_id')
        current.completed_at = datetime.now(timezone.utc)
        current.expires_at = datetime.now(timezone.utc) + timedelta(days=1)
        db.session.commit()

    # The later cleanup task removes these objects; cleanup failure cannot turn
    # a successfully persisted upload into an HTTP error.
    return jsonify(result), 202


@media_bp.route('/presign/<module>', methods=['POST'])
@login_required
@limiter.limit("30 per minute")
def presign(module: str):
    """
    Return a direct-to-storage (pre-signed) upload target so the client can
    PUT/POST the file bytes straight to the bucket, bypassing the app server.
    Only available for backends that support pre-signed uploads (OCI/S3).
    Local dev falls back to the streamed /upload endpoint (this returns 501).
    """
    from app.media.storage import get_active_storage_backend
    import uuid as _uuid

    data = request.get_json(silent=True) or request.form
    entity_id = data.get('entity_id')
    filename = data.get('filename')
    content_type = (
        (data.get('content_type', 'application/octet-stream') or "")
        .split(";")[0].strip().lower()
    )
    raw_total_size = data.get('total_size', 0)
    if isinstance(raw_total_size, bool):
        return jsonify({'error': 'total_size must be a positive integer'}), 400
    try:
        total_size = int(raw_total_size)
    except (TypeError, ValueError):
        return jsonify({'error': 'total_size must be a positive integer'}), 400
    category = data.get('category', 'other')

    if not all([entity_id, filename]):
        return jsonify({'error': 'entity_id and filename required'}), 400
    try:
        from app.media.service import MediaService
        module, entity_id = MediaService.validate_storage_identity(module, entity_id)
        safe_filename = MediaService.validate_storage_filename(filename)
        category = MediaService.validate_photo_category(category)
    except ValueError:
        current_app.logger.warning(
            "Rejected invalid pre-signed media upload request for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Invalid media upload details.'}), 400

    if not _can_manage_entity_media(module, entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403

    module_config = current_app.config['MEDIA_MODULE_CONFIG'].get(module)
    if not module_config:
        return jsonify({'error': f"Unknown module: {module}"}), 400

    max_size = module_config.get('max_size', 20 * 1024 * 1024)
    if total_size <= 0:
        return jsonify({'error': 'File size must be greater than zero.'}), 400
    if total_size > max_size:
        return jsonify({'error': f"File too large. Max {max_size // (1024*1024)}MB"}), 400
    allowed_types = module_config.get('allowed_types', [])
    if content_type not in allowed_types:
        return jsonify({'error': 'This file type is not allowed for this media module.'}), 400

    try:
        from app.media.utils.quota_manager import QuotaManager
        QuotaManager.enforce_quota(current_user.id, total_size, module)
    except ValueError:
        current_app.logger.info(
            "Pre-signed media upload quota rejected for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Storage quota exceeded.'}), 400
    except Exception:
        current_app.logger.exception(
            "Pre-signed media upload quota check failed for user %s",
            current_user.id,
        )
        return jsonify({'error': 'Upload could not be authorized at this time.'}), 503

    backend, location = get_active_storage_backend()
    try:
        # SHA-256 unknown pre-upload; use a random key to avoid collisions.
        storage_entity_id = MediaService.storage_entity_namespace_id(module, entity_id)
        storage_key = (
            f"{module}/{storage_entity_id}/staging/"
            f"{_uuid.uuid4().hex}_{safe_filename}"
        )
        target = backend.create_presigned_upload(
            storage_key,
            content_type,
            expires_in=900,
            expected_size=total_size,
            max_size=max_size,
        )
    except NotImplementedError:
        return jsonify({'error': 'pre-signed upload not supported for this storage backend'}), 501

    # Reserve a Media record in 'uploading' so processing can pick it up after
    # the client confirms the direct upload via /api/media/confirm.
    public_id = str(_uuid.uuid4())
    from app.media.models import Media
    media = Media(
        public_id=public_id,
        module=module,
        entity_id=entity_id,
        uploaded_by=current_user.id,
        media_type=('document' if content_type.split(';')[0].strip() == 'application/pdf' else 'photo'),
        storage_key=storage_key,
        storage_backend=location.backend,
        storage_location_key=location.location_key,
        original_filename=safe_filename,
        mime_type=content_type,
        file_size=total_size,
        processing_metadata={'photo_category': category},
        is_public=module_config.get('is_public', True),
        status='uploading',  # awaiting client confirmation of direct upload
    )
    db.session.add(media)
    db.session.commit()

    target['media_id'] = public_id
    target['storage_key'] = storage_key
    target['confirm_url'] = f"/api/media/confirm/{public_id}"
    return jsonify(target), 200


@media_bp.route('/confirm/<media_public_id>', methods=['POST'])
@login_required
@limiter.limit("30 per minute")
def confirm_upload(media_public_id: str):
    """Confirm storage, then enqueue or process without depending on Redis."""
    from datetime import datetime, timezone
    from hashlib import sha256
    from app.media.models import Media
    from app.media.tasks import process_media_task, process_media_inline
    from app.media.storage import get_storage_backend_for_media

    media = db.session.query(Media).filter(
        Media.public_id == media_public_id,
        Media.is_deleted == False
    ).first()
    if not media:
        return jsonify({'error': 'Not found'}), 404
    if not _can_manage_entity_media(media.module, media.entity_id, current_user):
        return jsonify({'error': 'You are not allowed to manage this media'}), 403
    if media.uploaded_by != current_user.id:
        return jsonify({'error': 'Only the account that uploaded this file can confirm it'}), 403

    # Pre-signed uploads bypass MediaService.upload_photo, so this
    # confirmation boundary must scan the stored object before it becomes
    # processable or receives public/derived URLs.
    if media.status in {'pending', 'processing', 'ready'}:
        return jsonify({
            'media_id': media.public_id,
            'status': media.status,
            'poll_url': f"/api/media/status/{media.public_id}",
            'idempotent_replay': True,
        }), 202
    if media.status != 'uploading':
        return jsonify({'error': 'This upload cannot be confirmed'}), 409

    backend = get_storage_backend_for_media(media)
    if not media.storage_key or not backend.exists(media.storage_key):
        return jsonify({'error': 'File not found in storage'}), 409

    module_config = current_app.config.get("MEDIA_MODULE_CONFIG", {}).get(media.module) or {}
    max_size = int(module_config.get("max_size", 20 * 1024 * 1024))
    try:
        metadata = backend.get_metadata(media.storage_key)
        actual_size = int(metadata.get("ContentLength"))
        stored_content_type = (
            (metadata.get("ContentType") or "").split(";")[0].strip().lower()
        )
        # OCI VersionId is durable provider identity when bucket versioning is
        # enabled. Pin subsequent staging reads to this exact uploaded version.
        media.storage_version_id = metadata.get("VersionId") or None
    except Exception:
        current_app.logger.warning(
            "Could not verify staged object metadata for media %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            "error": "The uploaded file could not be verified yet. Please retry confirmation."
        }), 503

    allowed_types = module_config.get("allowed_types", [])
    declared_content_type = (
        (media.mime_type or "").split(";")[0].strip().lower()
    )
    if (
        actual_size <= 0
        or actual_size != media.file_size
        or actual_size > max_size
        or stored_content_type != declared_content_type
        or stored_content_type not in allowed_types
    ):
        media.status = "failed"
        media.error_message = "Uploaded file metadata did not match the authorized upload."
        media.failed_at = datetime.now(timezone.utc)
        db.session.commit()
        try:
            _delete_media_object(
                backend, media.storage_key, media.storage_version_id
            )
        except Exception:
            current_app.logger.error(
                "Could not remove upload with invalid metadata for media %s",
                media.public_id,
                exc_info=True,
            )
        return jsonify({
            "error": "The uploaded file did not match its authorized size or file type."
        }), 400

    # Calculate a full SHA-256 over uploaded bytes, not uploader metadata or
    # an object-store ETag (not a portable content checksum).
    try:
        digest = sha256()
        hashed_size = 0
        hash_stream = _open_media_object(
            backend, media.storage_key, media.storage_version_id
        )
        try:
            while True:
                block = hash_stream.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
                hashed_size += len(block)
        finally:
            close_hash_stream = getattr(hash_stream, "close", None)
            if callable(close_hash_stream):
                close_hash_stream()
        if hashed_size != actual_size:
            raise ValueError("Stored object byte count changed during verification.")
        media.sha256_hash = digest.hexdigest()
    except Exception:
        current_app.logger.warning(
            "Could not calculate a complete SHA-256 for direct-upload media %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            "error": "The uploaded file could not be fully verified yet. Please retry confirmation."
        }), 503

    try:
        from app.media.utils.virus_scanner import VirusScanner
        stored_file = _open_media_object(
            backend, media.storage_key, media.storage_version_id
        )
        if stored_file is None:
            return jsonify({'error': 'File not found in storage'}), 409
        try:
            is_clean, threat = VirusScanner.scan(
                stored_file,
                media.original_filename or "upload",
            )
        finally:
            close_file = getattr(stored_file, "close", None)
            if callable(close_file):
                close_file()
    except Exception:
        # Keep the row in uploading state so confirmation can be retried when
        # ClamAV/object storage recovers. Never enqueue an unscanned object.
        current_app.logger.warning(
            "Direct-upload malware scan unavailable or failed for media %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            'error': 'Security scanning is temporarily unavailable. Please retry confirmation.'
        }), 503

    if not is_clean:
        current_app.logger.warning(
            "Direct-upload malware scan rejected media %s: %s",
            media.public_id,
            threat or "Unknown threat",
        )
        media.status = 'failed'
        media.error_message = 'File rejected by security scanning.'
        media.failed_at = datetime.now(timezone.utc)
        media.processing_enqueued_at = None
        db.session.commit()
        try:
            _delete_media_object(
                backend, media.storage_key, media.storage_version_id
            )
        except Exception:
            current_app.logger.error(
                "Failed to remove rejected direct-upload object for media %s",
                media.public_id,
                exc_info=True,
            )
        return jsonify({'error': 'File rejected by security scanning.'}), 400

    # Provider MIME metadata is supplied by the uploader and is not proof
    # of the bytes. Verify the actual content signature before promotion.
    try:
        from app.media.validators import sniff_type

        header_stream = _open_media_object(
            backend, media.storage_key, media.storage_version_id
        )
        try:
            signature = header_stream.read(32)
        finally:
            close_header_stream = getattr(header_stream, "close", None)
            if callable(close_header_stream):
                close_header_stream()
        actual_content_type = sniff_type(signature)
    except Exception:
        current_app.logger.warning(
            "Could not inspect staged upload signature for media %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            "error": "The uploaded file type could not be verified yet. Please retry confirmation."
        }), 503

    if actual_content_type != declared_content_type or actual_content_type not in allowed_types:
        media.status = "failed"
        media.error_message = "Uploaded file signature did not match its declared type."
        media.failed_at = datetime.now(timezone.utc)
        db.session.commit()
        try:
            _delete_media_object(
                backend, media.storage_key, media.storage_version_id
            )
        except Exception:
            current_app.logger.error(
                "Could not remove upload with invalid content signature for media %s",
                media.public_id,
                exc_info=True,
            )
        return jsonify({
            "error": "The uploaded file content did not match its declared file type."
        }), 400

    # Run the same structural image/PDF inspection and moderation as
    # multipart/chunk uploads. A clean ClamAV scan and matching magic bytes
    # alone are not enough to make a staged object processable.
    validation_spool = None
    try:
        import tempfile
        from app.media.content_validation import inspect_media_payload

        validation_spool = tempfile.SpooledTemporaryFile(
            max_size=2 * 1024 * 1024,
            mode="w+b",
        )
        validation_stream = _open_media_object(
            backend, media.storage_key, media.storage_version_id
        )
        copied_size = 0
        try:
            while True:
                block = validation_stream.read(1024 * 1024)
                if not block:
                    break
                copied_size += len(block)
                if copied_size > min(actual_size, max_size):
                    raise ValueError("Staged media exceeded its authorized byte limit.")
                validation_spool.write(block)
        finally:
            close_validation_stream = getattr(validation_stream, "close", None)
            if callable(close_validation_stream):
                close_validation_stream()
        if copied_size != actual_size:
            raise ValueError("Staged media byte count changed during content inspection.")
        content_metadata = inspect_media_payload(
            validation_spool,
            module_config,
            expected_mime_type=declared_content_type,
            max_bytes=actual_size,
        )
        media.width = content_metadata["width"]
        media.height = content_metadata["height"]
        media.is_animated = content_metadata["is_animated"]
    except ValueError as exc:
        media.status = "failed"
        media.error_message = "Uploaded file failed structural content validation."
        media.failed_at = datetime.now(timezone.utc)
        db.session.commit()
        try:
            _delete_media_object(
                backend, media.storage_key, media.storage_version_id
            )
        except Exception:
            current_app.logger.error(
                "Could not remove structurally invalid staged media %s",
                media.public_id,
                exc_info=True,
            )
        current_app.logger.warning(
            "Direct-upload structural validation rejected media %s: %s",
            media.public_id,
            exc,
            exc_info=True,
        )
        return jsonify({
            "error": "The uploaded file is invalid or not supported for this upload."
        }), 400
    except Exception:
        current_app.logger.warning(
            "Could not inspect staged media content for %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            "error": "The uploaded file could not be safely inspected yet. Please retry confirmation."
        }), 503
    finally:
        if validation_spool is not None:
            validation_spool.close()

    # Direct uploads live under a private staging key. Publish/copy to the
    # canonical raw namespace only after ClamAV has confirmed the bytes clean.
    storage_parts = media.storage_key.split("/")
    if len(storage_parts) < 4 or storage_parts[2] != "staging":
        current_app.logger.warning(
            "Rejecting legacy or non-staged pre-signed media confirmation %s",
            media.public_id,
        )
        media.status = "failed"
        media.error_message = "Direct upload must be repeated through the secure upload flow."
        media.failed_at = datetime.now(timezone.utc)
        db.session.commit()
        try:
            _delete_media_object(
                backend, media.storage_key, media.storage_version_id
            )
        except Exception:
            current_app.logger.error(
                "Could not remove legacy direct-upload object %s",
                media.public_id,
                exc_info=True,
            )
        return jsonify({
            'error': 'Please restart this upload using the secure upload flow.'
        }), 409

    staging_key = media.storage_key
    final_version_id = None
    try:
        from app.media.service import MediaService
        safe_filename = MediaService.validate_storage_filename(
            media.original_filename or "upload"
        )
        entity_namespace_id = MediaService.storage_entity_namespace_id(
            media.module, media.entity_id
        )
        final_key = (
            f"{media.module}/{entity_namespace_id}/raw/"
            f"{uuid_lib.UUID(media.public_id).hex}_{safe_filename}"
        )
        if media.storage_version_id:
            backend.promote_upload(
                staging_key,
                final_key,
                media.mime_type or "application/octet-stream",
                source_version_id=media.storage_version_id,
            )
        else:
            backend.promote_upload(
                staging_key,
                final_key,
                media.mime_type or "application/octet-stream",
            )
        final_metadata = backend.get_metadata(final_key)
        if (
            int(final_metadata.get("ContentLength") or 0) != actual_size
            or (
                (final_metadata.get("ContentType") or "").split(";")[0].strip().lower()
                != declared_content_type
            )
        ):
            raise ValueError("Promoted object metadata does not match the verified original.")
        final_version_id = final_metadata.get("VersionId") or None
        final_hash = sha256()
        final_hashed_size = 0
        final_stream = _open_media_object(
            backend, final_key, final_version_id
        )
        try:
            while True:
                block = final_stream.read(1024 * 1024)
                if not block:
                    break
                final_hash.update(block)
                final_hashed_size += len(block)
        finally:
            close_final_stream = getattr(final_stream, "close", None)
            if callable(close_final_stream):
                close_final_stream()
        if (
            final_hashed_size != actual_size
            or final_hash.hexdigest() != digest.hexdigest()
        ):
            raise ValueError("Promoted object checksum differs from the verified upload.")
        media.storage_key = final_key
        media.storage_version_id = final_version_id
        media.sha256_hash = final_hash.hexdigest()
        db.session.commit()
    except Exception:
        db.session.rollback()
        try:
            if "final_key" in locals():
                _delete_media_object(backend, final_key, final_version_id)
        except Exception:
            current_app.logger.error(
                "Could not remove uncommitted promoted object for media %s",
                media.public_id,
                exc_info=True,
            )
        current_app.logger.warning(
            "Could not promote scanned direct-upload object for media %s",
            media.public_id,
            exc_info=True,
        )
        return jsonify({
            'error': 'The scanned upload could not be published yet. Please retry confirmation.'
        }), 503

    try:
        _delete_media_object(backend, staging_key, metadata.get("VersionId"))
    except Exception:
        # The staging object remains private, so cleanup failure cannot expose it.
        current_app.logger.error(
            "Could not remove private staging object for media %s",
            media.public_id,
            exc_info=True,
        )

    media.status = 'pending'
    media.processing_enqueued_at = datetime.now(timezone.utc)
    db.session.commit()

    celery_task_id = None
    processing_mode = 'async'
    try:
        task = process_media_task.delay(media.id)
        celery_task_id = task.id
    except Exception as exc:
        current_app.logger.warning(
            "Celery publish unavailable for confirmed media %s; processing inline: %s",
            media.id,
            exc,
        )
        processing_mode = 'sync_fallback'
        media.processing_enqueued_at = None
        db.session.commit()
        process_media_inline(media.id)

    db.session.refresh(media)
    return jsonify({
        'media_id': media.public_id,
        'status': media.status,
        'poll_url': f"/api/media/status/{media.public_id}",
        'celery_task_id': celery_task_id,
        'processing_mode': processing_mode,
    }), 202


@login_required
def get_quota():
    """Get current user's storage quota status."""
    from app.media.utils.quota_manager import QuotaManager

    module = request.args.get('module')
    status = QuotaManager.get_quota_status(current_user.id, module)
    return jsonify(status)
