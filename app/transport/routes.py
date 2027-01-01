# app/transport/routes.py
"""
Transport Module Routes
Merged from scaffold (comprehensive route coverage) and production file
(security, logging, error handling, AJAX support).

Design principles:
- Every route is protected: module check + login + role where applicable
- JSON fallback on all routes for AJAX compatibility
- Consistent logging with user_id context on all actions
- Granular exception handling (NotFoundError, ValidationError, ServiceUnavailableError)
- Single responsibility: routing only - business logic lives in services
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
import os
from sqlalchemy.orm import joinedload

from flask import render_template, jsonify, request, url_for, flash, redirect, session, abort, send_file
from flask import current_app
from flask_login import login_required, current_user

from app.extensions import csrf
from app.transport.decorator import (
    module_enabled_required,
    role_required,
    transport_admin_required,
    rate_limit,
)
from app.auth.kyc_compliance import require_kyc_tier
from app.auth.decorators import (
    require_profile_completion,
    require_moderator,
    admin_required,
    require_permission,
)
from app.auth.context import (
    ContextType,
    active_context_required,
    workspace_context_entry_required,
    switch_context,
    ContextSwitchError,
)
from app.transport import transport_bp, transport_admin_bp
from app.utils.module_guard import module_enabled as check_module_enabled
from app.utils.exceptions import NotFoundError, ServiceUnavailableError, ValidationError
# MATCH-01-owned: the booking service raises app.utils.exceptions
# .PermissionError (alias of AuthorizationError, NOT the builtin) for
# booker violations in retry_matching. Imported explicitly so the retry
# route's 403 branch is live. Existing cancellation handlers and their
# bare `except PermissionError` (builtin) clauses are untouched.
from app.utils.exceptions import AuthorizationError as _Match01AuthError
from app.utils.audit import audit_log
from app.transport.services.payment_methods import get_available_transport_payment_methods
from app.transport.services import get_booking_service, get_provider_service, get_dashboard_service
from app.transport.services.go_live_service import can_go_live
from app.transport.services.assignment_service import ACTIVE_ASSIGNMENT_STATUSES
from app.transport.services.passenger_service import get_passenger_service
from app.transport.models import Booking, DriverProfile, Vehicle, TransportPassenger, ServiceType, BookingStatus, PaymentStatus
from app.transport.models import (
    ComplianceStatus, VehicleMarketplaceListing, DriverVehicleApplication,
    MarketplaceListingStatus, CompensationModel, get_setting,
)
from app.extensions import db
from app.transport.services.marketplace_service import get_marketplace_service
from app.identity.services.organization_permissions import OrganizationPermissionService
from app.identity.models.user import User
from app.identity.models.organisation import Organisation
from app.schemas.transport import BookingSchema
from app.schemas.common import ValidationError as SchemaValidationError

logger = logging.getLogger(__name__)   # noqa: E402


# =========================================================================
# Helpers
# =========================================================================

def _require_ownership(resource, user_id_attr, admin_allowed=True):
    """
    Check if current_user owns the resource or is admin.
    Returns the resource if check passes, otherwise aborts.
    """
    from flask_login import current_user

    if not resource:
        abort(404)

    if not hasattr(resource, user_id_attr):
        abort(404)

    # Admin can access anything if allowed
    if admin_allowed and (
        hasattr(current_user, 'has_global_role')
        and current_user.has_global_role('admin', 'super_admin', 'owner')
    ):
        return resource

    # Check ownership
    if getattr(resource, user_id_attr) != current_user.id:
        logger.warning(f"Ownership check failed: user_id={current_user.id} tried to access resource owned by {getattr(resource, user_id_attr)}")
        abort(403)

    return resource


def _require_vehicle_ownership(vehicle_model):
    """
    Ownership check for vehicles whose owner is a driver profile
    (owner_type='driver', owner_id=DriverProfile.id) or an organisation.
    Admins may access anything.
    """
    from flask_login import current_user

    if not vehicle_model:
        abort(404)

    if hasattr(current_user, 'is_admin') and current_user.is_admin:
        return vehicle_model

    owner_type = getattr(vehicle_model, 'owner_type', None)
    owner_id = getattr(vehicle_model, 'owner_id', None)

    if owner_type == 'driver':
        driver_ids = [d.id for d in DriverProfile.query.filter_by(
            user_id=current_user.id, is_deleted=False
        ).all()]
        if owner_id in driver_ids:
            return vehicle_model
    elif owner_type == "organisation":
        organisation = db.session.get(Organisation, owner_id)
        if organisation and OrganizationPermissionService.has_permission(
            current_user._get_current_object(),
            organisation,
            "org.transport.manage",
        ):
            return vehicle_model
    elif owner_id == current_user.id:
        return vehicle_model

    logger.warning(
        f"Ownership check failed: user_id={current_user.id} tried to access "
        f"vehicle owned by {owner_type}:{owner_id}"
    )
    abort(403)

def _count_open_incidents():
    """Count transport incidents that are still open."""
    from app.transport.models import TransportIncident

    try:
        return TransportIncident.query.filter(
            TransportIncident.is_deleted == False,  # noqa: E712
            TransportIncident.status.in_(["reported", "under_investigation"]),
        ).count()
    except Exception as e:
        logger.warning(f"Unable to count open incidents: {e}")
        return 0


def _wants_json_response():
    """Return whether the caller explicitly requested the JSON representation."""
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.accept_mimetypes.best == "application/json"
    )


def _json_or_template(template, status=200, **ctx):
    """
    Returns JSON for AJAX/API clients, HTML for browsers.
    Pagination objects are converted to the established JSON dictionary
    shape so HTML templates can use ORM objects without breaking JSON callers.
    """
    if _wants_json_response():
        json_ctx = dict(ctx)

        from flask_sqlalchemy.pagination import Pagination

        for key, value in list(json_ctx.items()):
            if isinstance(value, Pagination):
                serialized_items = []

                for item in value.items:
                    serializer = getattr(item, "to_dict", None)
                    serialized_items.append(
                        serializer() if callable(serializer) else item
                    )

                json_ctx[key] = {
                    "items": serialized_items,
                    "total": value.total,
                    "page": value.page,
                    "per_page": value.per_page,
                    "pages": value.pages,
                }

        return jsonify({"status": "ok", **json_ctx}), status

    return render_template(template, **ctx), status


_VEHICLE_JSON_FIELDS = (
    "license_plate",
    "registration_number",
    "make",
    "model",
    "year",
    "color",
    "vehicle_type",
    "vehicle_class",
    "passenger_capacity",
    "max_passenger_capacity",
    "luggage_capacity",
    "luggage_space_cubic_meters",
    "features",
    "accessibility_features",
    "safety_features",
)


def _vehicle_json_representation(vehicle):
    """Return an allow-listed, JSON-safe vehicle view without internal or secret fields."""
    return vehicle.to_dict(include=list(_VEHICLE_JSON_FIELDS))


def _paginate_args():
    """Extract page/per_page from query string. per_page capped at 100."""
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(request.args.get("per_page", 25, type=int), 100)
    return page, per_page


def _uid():
    """Shorthand for current_user.id for log lines."""
    return getattr(current_user, "id", "anon")


# =========================================================================
# Transport Admin Access Restriction
# All routes rendering transport/base.html require admin roles
# =========================================================================

_PUBLIC_ENDPOINTS = {
    # Public / landing
    "transport.home",
    "transport.new_home",
    "transport.service_detail",
    "transport.api_status",
    "transport.api_estimate_fare",
    "transport.api_availability",
    "transport.api_nearby_drivers",
    # Retired tombstone: /transport/bookings/new 301-redirects to home
    # (routes.bookings_new). Without this entry, the before_request hook
    # preempts the redirect and sends anonymous callers to login instead
    # of home, defeating the retirement.
    "transport.bookings_new",

    # Rider-facing (must be reachable by any authenticated rider)
    "transport.book_transport",
    "transport.bookings_index",
    "transport.bookings_cancel",
    "transport.rides_show",
    "transport.rides_cancel",
    "transport.rides_retry_matching",
    "transport.become_driver",
    "transport.register_vehicle",
    "transport.vehicle_dashboard",
    "transport.driver_dashboard",
    "transport.driver_dashboard_slash",
    "transport.driver_set_owner_share_auto_debit",
    "transport.driver_demand_cells",
    "transport.transport_service_worker",
    "transport.vehicle_marketplace",
    # Personal/driver/org vehicle detail surfaces enforce owner-scoped access
    # inside each route via _require_vehicle_ownership.
    "transport.vehicles_show",
    "transport.vehicles_edit",
    # Listing review performs its own listing-owner check before rendering.
    "transport.owner_application_review",
    # Rider incident reporting — linked from the rider ride page
    # (templates/transport/rides/show.html). The view's own decorators
    # are @module_enabled_required + @login_required only; without this
    # entry the before_request hook would gate it to admin roles and
    # any rider click would flash "You do not have permission".
    "transport.incidents_new",
    # Moderator queue — @require_moderator (moderator/admin/super_admin/
    # owner via has_global_role) is the precise gate, so these pass the
    # coarse before_request check the same way rider endpoints do.
    "transport.moderate",
    "transport.moderate_booking",
    "transport.moderate_vehicle",
    "transport.moderate_driver",
    "transport.moderate_action",
    # Booking passenger/accommodation pane — ownership is enforced
    # inside each handler via _require_ownership.
    "transport.booking_accommodation_pane",
    "transport.booking_accommodation_available",
    "transport.assign_accommodation_for_passenger",
    "transport.unassign_accommodation_for_passenger",
}

@transport_bp.before_request
def _restrict_transport_admin():
    if request.endpoint in _PUBLIC_ENDPOINTS:
        return
    if not current_user.is_authenticated:
        return redirect(url_for("auth.login"))
    from app.auth.helpers import has_global_role
    if not has_global_role(current_user, "owner", "super_admin", "admin", "transport_admin"):
        flash("You do not have permission to access this page.", "danger")
        return redirect(url_for("transport.home"))


# =========================================================================
# Service worker (public — browsers fetch it without session cookies)
# =========================================================================

@transport_bp.route("/sw.js")
def transport_service_worker():
    """Serve the driver PWA service worker from /transport/ for /transport/ scope."""
    path = os.path.join(current_app.static_folder or "", "transport", "sw.js")
    response = send_file(path, mimetype="application/javascript")
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Service-Worker-Allowed"] = "/transport/"
    return response


# =========================================================================
# Health & Status  (no auth - intentional)
# =========================================================================

@transport_bp.route("/api/status", methods=["GET"])
def api_status():
    """Check transport module status"""
    return jsonify({
        "module": "transport",
        "enabled": check_module_enabled("transport"),
        "timestamp": datetime.now(timezone.utc).isoformat()
    })


@transport_bp.route("/health", methods=["GET"])
def health():
    """Health check for transport module"""
    return jsonify({
        "module": "transport",
        "enabled": check_module_enabled("transport"),
        "services_available": True,
        "provider_service": get_provider_service() is not None,
        "booking_service": get_booking_service() is not None,
        "timestamp": datetime.now(timezone.utc).isoformat()
    })


# =========================================================================
# New Home Page API Endpoints  (no auth - intentional for public page)
# =========================================================================

@csrf.exempt
@transport_bp.route("/api/fare/estimate", methods=["POST"])
def api_estimate_fare():
    """Estimate fare for a given trip"""
    from app.transport.services.fare_service import calculate_estimate
    data = request.get_json(force=True) if request.is_json else {}
    service_type = data.get("service_type", "on_demand")
    vehicle_class = data.get("vehicle_class", "economy")
    distance_km = float(data.get("distance_km", 5))

    try:
        breakdown = calculate_estimate(
            service_type=service_type,
            vehicle_class=vehicle_class,
            distance_km=distance_km,
        )
        return jsonify({"success": True, "fare": breakdown})
    except Exception as e:
        logger.error(f"Fare estimation error: {e}")
        return jsonify({"success": False, "error": str(e)}), 400


@csrf.exempt
@transport_bp.route("/api/availability", methods=["GET"])
def api_availability():
    """Get real-time vehicle availability"""
    from app.transport.services.availability_service import available_by_class
    try:
        vehicles = available_by_class()
        return jsonify({"success": True, "vehicles": vehicles})
    except Exception as e:
        logger.error(f"Availability error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@csrf.exempt
@transport_bp.route("/api/drivers/nearby", methods=["GET"])
def api_nearby_drivers():
    """Get nearby active drivers"""
    provider_service = get_provider_service()
    try:
        zone = request.args.get("zone", type=str)
        vehicle_class = request.args.get("vehicle_class", type=str)
        limit = request.args.get("limit", 5, type=int)
        drivers = provider_service.get_available_drivers(
            zone=zone, vehicle_class=vehicle_class, limit=limit
        )
        return jsonify({"success": True, "drivers": drivers})
    except Exception as e:
        logger.error(f"Nearby drivers error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@csrf.exempt
@transport_bp.route("/api/vehicle/check-plate", methods=["GET"])
@login_required
@module_enabled_required("transport")
def api_check_license_plate():
    """Check if a license plate is already registered.
    
    Query params:
        license_plate: The license plate to check
    
    Returns:
        JSON with available (bool) and message (str)
    """
    license_plate = request.args.get("license_plate", "").strip().upper()
    
    if not license_plate:
        return jsonify({"success": False, "error": "License plate is required"}), 400
    
    if len(license_plate) < 3:
        return jsonify({"success": True, "available": True, "message": ""})
    
    try:
        existing = Vehicle.query.filter(
            Vehicle.license_plate == license_plate,
            Vehicle.is_deleted.is_(False)
        ).first()
        
        if existing:
            return jsonify({
                "success": True,
                "available": False,
                "message": f"A vehicle with license plate '{license_plate}' is already registered."
            })
        
        return jsonify({
            "success": True,
            "available": True,
            "message": "License plate is available."
        })
    except Exception as e:
        logger.error(f"License plate check error: {e}")
        return jsonify({"success": False, "error": "Failed to check license plate"}), 500


# =========================================================================
# Public / Fan-facing
# =========================================================================

@transport_bp.route("/", methods=["GET"])
@module_enabled_required("transport")
def home():
    """Transport module homepage with integrated booking form."""
    is_pane = request.args.get('_pane') == '1'
    # Dashboard shell pane (?_pane=1): the sidebar "Rides" nav and
    # ?view=/transport/ must show the rider's My Trips (past/present/
    # future), not the public landing home. Anonymous pane loads keep the
    # landing page (tests/test_transport_front_page.py pane contract).
    if is_pane and bool(getattr(current_user, "is_authenticated", False)):
        logger.info(f"Transport home pane served as My Trips for user_id={_uid()}")
        return render_template(
            "transport/bookings/_trips_panel.html", **_my_trips_context()
        )

    # Canonical, backend-sourced ride/service types for the front page cards.
    # These come from the real ServiceType enum (app/transport/models.py), never
    # fabricated in the template. Fares are NOT displayed because there is no
    # per-service fare shown before trip details; the booking form/quote flow
    # computes pricing. Honest pre-price messaging is used instead.
    service_labels = {
        "airport_arrival": "Airport Arrival",
        "airport_departure": "Airport Departure",
        "stadium_shuttle": "Stadium Shuttle",
        "hotel_transfer": "Hotel Transfer",
        "city_tour": "City Tour",
        "on_demand": "On-Demand Ride",
        "scheduled_route": "Scheduled Route",
        "custom_tour": "Custom Tour",
    }
    services = [
        {"key": st.value, "name": service_labels.get(st.value, st.value.replace("_", " ").title())}
        for st in ServiceType
    ]

    # Booking form context (prefill from query params so the form works inline)
    # Also restore from session if user was redirected after validation error
    saved_form = session.pop("transport_booking_form", None)
    payment_method_issue = session.pop("transport_payment_method_issue", None)
    if saved_form:
        pickup_value = saved_form.get("pickup_location", "").strip()
        dropoff_value = saved_form.get("dropoff_location", "").strip()
        selected_service = saved_form.get("service_type", "").strip()
    else:
        pickup_value = request.args.get("pickup_location", "").strip()
        dropoff_value = request.args.get("dropoff_location", "").strip()
        selected_service = request.args.get("service_type", "").strip()

    # User-scoped recent rides. Only surfaced for an authenticated user; never
    # leaks another user's bookings. Anonymous visitors get an honest login CTA.
    recent_rides = []
    ride_count = 0
    is_authenticated = bool(current_user.is_authenticated) if not current_user.is_anonymous else False
    if is_authenticated:
        try:
            booking_service = get_booking_service()
            recent_rides = booking_service.get_user_bookings(current_user.id, limit=5)
            ride_count = booking_service.count_user_bookings(current_user.id)
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error loading user bookings for user_id={_uid()}: {e}")

    logger.info(f"Transport home accessed by user_id={_uid()}, pane={is_pane}")

    ctx = dict(
        title="AFCON Transport & Travel",
        services=services,                    # already there: ServiceType enum
        transport_enabled=check_module_enabled("transport"),
        recent_rides=recent_rides,
        ride_count=ride_count,
        is_authenticated=is_authenticated,
        pickup_value=pickup_value,
        dropoff_value=dropoff_value,
        selected_service=selected_service,
        payment_methods=get_available_transport_payment_methods(
            current_user.id if is_authenticated else None
        ),
        default_service=(
            selected_service
            if selected_service in {s["key"] for s in services}
            else "on_demand"
        ),
        tile_url=current_app.config["TILE_PROVIDER_URL_TEMPLATE"],
        tile_attribution=current_app.config["TILE_PROVIDER_ATTRIBUTION"],
        saved_booking_form=saved_form,
        payment_method_issue=payment_method_issue,
    )

    return render_template("transport/new_home.html", **ctx)


@transport_bp.route("/new-home", methods=["GET"])
@module_enabled_required("transport")
def new_home():
    """Rider home alias — renders the same canonical template as home()."""
    is_pane = request.args.get('_pane') == '1'

    service_labels = {
        "airport_arrival": "Airport Arrival",
        "airport_departure": "Airport Departure",
        "stadium_shuttle": "Stadium Shuttle",
        "hotel_transfer": "Hotel Transfer",
        "city_tour": "City Tour",
        "on_demand": "On-Demand Ride",
        "scheduled_route": "Scheduled Route",
        "custom_tour": "Custom Tour",
    }
    services = [
        {"key": st.value, "name": service_labels.get(st.value, st.value.replace("_", " ").title())}
        for st in ServiceType
    ]

    # Booking form context (prefill from query params so the form works inline)
    # Also restore from session if user was redirected after validation error
    saved_form = session.pop("transport_booking_form", None)
    payment_method_issue = session.pop("transport_payment_method_issue", None)
    if saved_form:
        pickup_value = saved_form.get("pickup_location", "").strip()
        dropoff_value = saved_form.get("dropoff_location", "").strip()
        selected_service = saved_form.get("service_type", "").strip()
    else:
        pickup_value = request.args.get("pickup_location", "").strip()
        dropoff_value = request.args.get("dropoff_location", "").strip()
        selected_service = request.args.get("service_type", "").strip()

    recent_rides = []
    ride_count = 0
    is_authenticated = bool(current_user.is_authenticated) if not current_user.is_anonymous else False
    if is_authenticated:
        try:
            booking_service = get_booking_service()
            recent_rides = booking_service.get_user_bookings(current_user.id, limit=5)
            ride_count = booking_service.count_user_bookings(current_user.id)
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error loading user bookings for user_id={_uid()}: {e}")

    ctx = dict(
        title="AFCON360 - Your Ride, Your Game!",
        services=services,
        transport_enabled=check_module_enabled("transport"),
        recent_rides=recent_rides,
        ride_count=ride_count,
        is_authenticated=is_authenticated,
        pickup_value=pickup_value,
        dropoff_value=dropoff_value,
        selected_service=selected_service,
        payment_methods=get_available_transport_payment_methods(
            current_user.id if is_authenticated else None
        ),
        default_service=(
            selected_service
            if selected_service in {s["key"] for s in services}
            else "on_demand"
        ),
        tile_url=current_app.config["TILE_PROVIDER_URL_TEMPLATE"],
        tile_attribution=current_app.config["TILE_PROVIDER_ATTRIBUTION"],
        saved_booking_form=saved_form,
        payment_method_issue=payment_method_issue,
    )

    return render_template("transport/new_home.html", **ctx)


@transport_bp.route("/service/<uuid:service_id>", methods=["GET"])
@module_enabled_required("transport")
def service_detail(service_id):
    """View transport service details. JSON response when called via AJAX."""
    try:
        booking_service = get_booking_service()
        service = booking_service.get_service(service_id) if hasattr(booking_service, "get_service") else None
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading service {service_id} for user_id={_uid()}: {e}")
        service = None

    if not service:
        logger.warning(f"Service not found: {service_id}")
        if request.is_json:
            return jsonify({"status": "error", "message": "Service not found"}), 404
        flash("Service not found", "warning")
        return redirect(url_for("transport.home"))

    return _json_or_template("transport/service_detail.html", service=service)


# =========================================================================
# Dashboard
# =========================================================================

@transport_bp.route("/dashboard")
@transport_bp.route("/dashboard/overview")
@transport_bp.route("/dashboard", endpoint="transport_dashboard")
@module_enabled_required("transport")
@login_required
def dashboard_overview():
    """Transport dashboard overview"""
    logger.info(f"Dashboard overview accessed by user_id={_uid()}")
    try:
        ctx = dict(get_dashboard_service().get_cached_admin_dashboard())
    except Exception as e:
        logger.error(
            f"Error building dashboard overview for user_id={_uid()}: {e}",
            exc_info=True,
        )
        ctx = {}

    ctx.setdefault('total_bookings', 0)
    ctx.setdefault('active_drivers', 0)
    ctx.setdefault('available_vehicles', 0)
    ctx.setdefault('recent_bookings', [])

    ctx['open_incidents'] = _count_open_incidents()
    ctx['open_incidents_count'] = ctx['open_incidents']
    ctx['pending_bookings_count'] = ctx.get('pending_bookings', 0)

    return _json_or_template("transport/dashboard/overview.html", **ctx)


@transport_bp.route("/dashboard/performance")
@module_enabled_required("transport")
@login_required
def dashboard_performance():
    """Transport performance dashboard"""
    logger.info(f"Dashboard performance accessed by user_id={_uid()}")
    return _json_or_template("transport/analytics/performance.html")


# =========================================================================
# Marketplace — Owner Application Review (Part A)
# =========================================================================

@transport_bp.route("/listings/<int:listing_id>/applications", methods=["GET"])
@module_enabled_required("transport")
@login_required
def owner_application_review(listing_id):
    """Owner reviews applications for a listing."""
    marketplace_service = get_marketplace_service()
    listing = marketplace_service.get_listing(listing_id)
    if not listing:
        abort(404)

    listing = VehicleMarketplaceListing.query.options(
        joinedload(VehicleMarketplaceListing.vehicle)
    ).filter_by(id=listing_id, is_deleted=False).first()
    if not listing:
        abort(404)

    if not _is_listing_owner(listing):
        abort(403)

    applications = DriverVehicleApplication.query.options(
        joinedload(DriverVehicleApplication.driver)
        .joinedload(DriverProfile.user)
    ).filter(
        DriverVehicleApplication.listing_id == listing_id,
        DriverVehicleApplication.is_deleted == False,
    ).order_by(
        DriverVehicleApplication.applied_at.desc()
    ).all()

    return _json_or_template(
        "transport/owner_application_review.html",
        listing=listing,
        applications=applications,
        vehicle=listing.vehicle,
    )


@transport_bp.route("/listings/<int:listing_id>/applications/<int:application_id>/approve", methods=["POST"])
@module_enabled_required("transport")
@login_required
def owner_application_approve(listing_id, application_id):
    """Owner approves an application."""
    marketplace_service = get_marketplace_service()
    listing = marketplace_service.get_listing(listing_id)
    if not listing:
        abort(404)

    if not _is_listing_owner(listing):
        abort(403)

    application = DriverVehicleApplication.query.filter_by(
        id=application_id, is_deleted=False,
    ).first()
    if not application or application.listing_id != listing_id:
        abort(404)

    try:
        contract = marketplace_service.approve_application(
            application_id=application_id,
            owner_id=listing.owner_id,
        )
        if not contract:
            flash("Failed to approve application", "danger")
        else:
            flash("Application approved", "success")
    except ValueError as ve:
        flash(str(ve), "danger")
    except Exception as e:
        logger.error(f"Approve error: {e}")
        flash("An error occurred", "danger")

    return redirect(url_for("transport.owner_application_review", listing_id=listing_id))


@transport_bp.route("/listings/<int:listing_id>/applications/<int:application_id>/reject", methods=["POST"])
@module_enabled_required("transport")
@login_required
def owner_application_reject(listing_id, application_id):
    """Owner rejects an application."""
    marketplace_service = get_marketplace_service()
    listing = marketplace_service.get_listing(listing_id)
    if not listing:
        abort(404)

    if not _is_listing_owner(listing):
        abort(403)

    application = DriverVehicleApplication.query.filter_by(
        id=application_id, is_deleted=False,
    ).first()
    if not application or application.listing_id != listing_id:
        abort(404)

    try:
        success = marketplace_service.reject_application(
            application_id=application_id,
            owner_id=listing.owner_id,
            reason="Rejected by owner",
        )
        if not success:
            flash("Failed to reject application", "danger")
        else:
            flash("Application rejected", "success")
    except Exception as e:
        logger.error(f"Reject error: {e}")
        flash("An error occurred", "danger")

    return redirect(url_for("transport.owner_application_review", listing_id=listing_id))


def _is_listing_owner(listing):
    """Check if current_user owns the listing (user or organisation member with permission)."""
    # Get the actual user object to access internal ID
    user_obj = current_user._get_current_object()
    # Direct ownership: listing.owner_id references users.id
    if listing.owner_id == user_obj.id:
        return True
    # Organisation ownership: check if listing owner belongs to an org
    # and current user has org.transport.manage permission
    owner_user = db.session.get(User, listing.owner_id)
    if owner_user:
        # Check if owner user has an organisation membership
        from app.identity.models.organisation_member import OrganisationMember
        owner_membership = OrganisationMember.query.filter_by(
            user_id=owner_user.id, is_deleted=False
        ).first()
        if owner_membership:
            organisation = db.session.get(Organisation, owner_membership.organisation_id)
            if organisation:
                return OrganizationPermissionService.has_permission(
                    user_obj, organisation, 'org.transport.manage',
                )
    return False


def _marketplace_listing_views(limit=None):
    """Build the public view objects for the driver marketplace browse surface.

    Listing-backed (Part A): only active + public listings are surfaced, and a
    user's own listings are excluded. Only public display fields are exposed —
    no internal ids, no licence numbers (§12.1). request_url is built
    server-side, so the internal vehicle id never reaches the template.
    """
    query = (
        VehicleMarketplaceListing.query.options(
            joinedload(VehicleMarketplaceListing.vehicle),
        )
        .filter(
            VehicleMarketplaceListing.is_deleted == False,  # noqa: E712
            VehicleMarketplaceListing.listing_status == MarketplaceListingStatus.ACTIVE.value,
            VehicleMarketplaceListing.visibility == "public",
            VehicleMarketplaceListing.owner_id != current_user.id,
        )
        .order_by(VehicleMarketplaceListing.listed_at.desc())
    )
    if limit is not None:
        query = query.limit(limit)
    results = query.all()

    views = []
    for listing in results:
        vehicle = listing.vehicle
        if not vehicle or vehicle.is_deleted:
            continue
        views.append(
            {
                "title": listing.title or (f"{vehicle.make} {vehicle.model}"),
                "make": vehicle.make,
                "model": vehicle.model,
                "year": vehicle.year,
                "status": listing.listing_status.value,
                "description": listing.description,
                "vehicle_class": (
                    vehicle.vehicle_class.value
                    if hasattr(vehicle.vehicle_class, "value")
                    else vehicle.vehicle_class
                ),
                "passenger_capacity": vehicle.passenger_capacity,
                "owner_type_label": _owner_type_label(vehicle.owner_type),
                "compensation_label": _compensation_label(listing),
                "request_url": url_for(
                    "transport_api.vehicle_contract_request",
                    vehicle_id=vehicle.id,
                ),
            }
        )
    return views


def _owner_type_label(owner_type):
    """Human-readable owner label for a listing view object."""
    if owner_type == "organisation":
        return "Organisation"
    if owner_type == "driver":
        return "Driver owner"
    return "Private owner"


def _compensation_label(listing):
    """Human-readable compensation line for a listing view object."""
    value = (
        listing.compensation_model.value
        if hasattr(listing.compensation_model, "value")
        else listing.compensation_model
    )
    if value == CompensationModel.REVENUE_SPLIT.value:
        return f"{float(listing.driver_revenue_share_pct):g}% revenue share"
    if value == CompensationModel.FIXED_RENTAL.value:
        amount = float(listing.fixed_rental_amount or 0)
        frequency = listing.rental_frequency or ""
        return f"Fixed rental UGX {amount:,.0f}{' / ' + frequency if frequency else ''}"
    if value == CompensationModel.HYBRID.value:
        return (
            f"{float(listing.driver_revenue_share_pct):g}% revenue share"
            + (f" + UGX {float(listing.fixed_rental_amount or 0):,.0f}" if listing.fixed_rental_amount else "")
        )
    return "Compensation per agreement"


# =========================================================================
# Bookings
# =========================================================================

# My Trips list bounds: hard fetch cap (honest "N+" beyond it) and
# past-list pagination defaults used by the full page, the dashboard pane,
# and Load more chunk fetches alike.
_TRIPS_FETCH_CAP = 500
_TRIPS_PER_PAGE = 10
_TRIPS_PER_PAGE_MAX = 50


@transport_bp.route("/bookings")
@module_enabled_required("transport")
@login_required
def bookings_index():
    """Rider My Trips list — upcoming and past rides for one user."""
    logger.info(f"Bookings index accessed by user_id={_uid()}")
    ctx = _my_trips_context()
    # Dashboard pane fetch (?_pane=1) must receive the HTML fragment; the
    # _json_or_template XHR branch below would inject raw JSON into
    # #shellContent otherwise.
    if request.args.get("_pane") == "1":
        return render_template("transport/bookings/_trips_panel.html", **ctx)
    return _json_or_template("transport/bookings/index.html", **ctx)


def _my_trips_context():
    """User-scoped My Trips context (search + paginated past list).

    Shared by the full bookings page, the dashboard pane, and pane chunk
    fetches (Load more) so every surface renders from one context builder.

    - ``q``          server-side search term (passed to the service)
    - ``page``       1-based past-trip page; upcoming renders in full
    - ``per_page``   past trips per page (default 10, max 50)
    - ``past``       the current page slice of past trips only
    - ``total``      matched trips loaded (cap ``_TRIPS_FETCH_CAP``;
                     ``capped`` tells the template to render "N+")

    Never crosses user scopes: get_user_bookings is keyed on current_user.id.
    """
    q = (request.args.get("q", "") or "").strip()[:64]
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(
        max(request.args.get("per_page", _TRIPS_PER_PAGE, type=int), 1),
        _TRIPS_PER_PAGE_MAX,
    )
    rides = []
    try:
        rides = get_booking_service().get_user_bookings(
            current_user.id,
            limit=_TRIPS_FETCH_CAP,
            include_cancelled=True,
            include_draft=True,
            q=q,
        )
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading bookings for user_id={_uid()}: {e}")
    upcoming, past_all = _split_rides(rides)
    past_total = len(past_all)
    start = (page - 1) * per_page
    past = past_all[start:start + per_page]
    return {
        "rides": rides,
        "upcoming": upcoming,
        "past": past,
        "q": q,
        "page": page,
        "per_page": per_page,
        "past_total": past_total,
        "past_has_more": past_total > start + len(past),
        "total": len(rides),
        "capped": len(rides) >= _TRIPS_FETCH_CAP,
    }


def _split_rides(rides):
    """Split light booking dicts into (upcoming, past), newest first.

    Upcoming: live statuses with a pickup_time newer than now - 2 min.
    A live SCHEDULED ride also stays upcoming while its
    server-authoritative pickup_time is still NULL (PICKUP-TIME-AUTHORITY-P1:
    Deploy 2 releases matching 30 minutes before pickup). Everything
    else (completed/cancelled/no_show/disputed, missing or past
    pickup_time on an instant ride) is past. pickup_time arrives as an
    ISO string (or None) from get_user_bookings; booking_mode comes from
    booking_metadata.
    """
    from datetime import datetime, timedelta, timezone

    live = {
        "confirmed",
        "assigned",
        "driver_en_route",
        "pickup_arrived",
        "in_progress",
    }
    now = datetime.now(timezone.utc)
    upcoming, past = [], []
    for ride in sorted(rides, key=lambda r: r.get("created_at") or "", reverse=True):
        if ride.get("status") not in live:
            past.append(ride)
            continue
        when = _parse_ride_time(ride.get("pickup_time"))
        is_scheduled = ride.get("booking_mode") == "scheduled"
        if when is None:
            if is_scheduled:
                upcoming.append(ride)
            else:
                past.append(ride)
        elif when > now - timedelta(minutes=2):
            upcoming.append(ride)
        else:
            past.append(ride)
    return upcoming, past


def _parse_ride_time(value):
    """Parse an ISO datetime string to aware datetime, or None."""
    if not value:
        return None
    from datetime import datetime, timezone

    try:
        parsed = datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


@transport_bp.route("/bookings/new", methods=["GET"])
@module_enabled_required("transport")
def bookings_new():
    """Retired: /transport/ is now the only rider booking entry."""
    return redirect(url_for("transport.home"), code=301)


@transport_bp.route("/book", methods=["GET", "POST"])
@module_enabled_required("transport")
@login_required
@require_profile_completion
@require_kyc_tier(2)  # Tier 2 required for booking transport
@rate_limit("book_transport", per_minute=5)
def book_transport():
    """Submit a booking"""
    if request.method == "GET":
        # Cross-domain return journey: remember a safe local "back to" target
        # (e.g. a guest roster that called "Book Transport"). The value is
        # honored on successful booking so the operator lands back on the
        # assignment page with the fresh resource list loaded.
        _capture_return_to("transport_book_return_to")
        return render_template("transport/book.html")

    schema = BookingSchema()
    try:
        validated = schema.load(request.form)
    except SchemaValidationError as err:
        if current_app.config.get("TRANSPORT_BOOKING_SCHEMA_ENFORCE", False):
            logger.warning(
                "Booking schema rejected user_id=%s errors=%s", _uid(), err.messages
            )
            for messages in err.messages.values():
                if messages:
                    flash(messages[0], "danger")
            return redirect(url_for("transport.home"))
        logger.info("SCHEMA-SHADOW transport/booking errors=%s", err.messages)
        data = request.form.to_dict()
    else:
        # In shadow mode, keep the exact fallback behaviour for parity.
        if current_app.config.get("TRANSPORT_BOOKING_SCHEMA_ENFORCE", False):
            data = validated
        else:
            data = request.form.to_dict()

    # Payment choice is an explicit rider decision. Do not silently turn
    # a missing/unavailable choice into Cash, even while schema enforcement
    # remains in shadow mode.
    selected_payment_method = str(data.get("payment_method") or "").strip().lower()
    available_payment_methods = get_available_transport_payment_methods(current_user.id)
    allowed_payment_methods = {
        str(method.get("code") or "").strip().lower()
        for method in available_payment_methods
        if method.get("enabled", True)
    }
    if not selected_payment_method or selected_payment_method not in allowed_payment_methods:
        flash("Choose an available payment method before requesting the ride.", "danger")
        # Preserve form data for re-render
        session["transport_booking_form"] = data
        return redirect(url_for("transport.home"))
    
    # Find the selected method's status for UX hints
    selected_method_info = next((m for m in available_payment_methods if m.get("code") == selected_payment_method), None)
    if selected_method_info and selected_method_info.get("status") != "ready":
        # Method not ready - give rider options
        session["transport_booking_form"] = data
        session["transport_payment_method_issue"] = {
            "code": selected_payment_method,
            "label": selected_method_info.get("label"),
            "status": selected_method_info.get("status"),
            "message": selected_method_info.get("status_message"),
            "onboarding_url": selected_method_info.get("onboarding_url"),
        }
        flash(f"{selected_method_info.get('label')} is not ready: {selected_method_info.get('status_message')}", "warning")
        return redirect(url_for("transport.home"))
    
    data["payment_method"] = selected_payment_method

    try:
        # Instant on-demand hailing uses the durable request-first lifecycle:
        # the reference tracks intent/search, but no Booking row exists until
        # a driver accepts and the driver+vehicle assignment commits atomically.
        service_key = str(data.get("service_type") or "").strip().lower()
        mode_key = str(data.get("booking_mode") or "instant").strip().lower()
        if service_key == "on_demand" and mode_key == "instant":
            from app.transport.services.ride_request_service import RideRequestService
            from app.transport.services.ride_request_dispatch_service import (
                RideRequestDispatchService,
                RideRequestDispatchError,
            )

            request_payload = {
                "idempotency_key": data.get("idempotency_key"),
                "pickup": {
                    "latitude": data.get("pickup_latitude"),
                    "longitude": data.get("pickup_longitude"),
                    "address": data.get("pickup_location"),
                },
                "dropoff": {
                    "latitude": data.get("dropoff_latitude"),
                    "longitude": data.get("dropoff_longitude"),
                    "address": data.get("dropoff_location"),
                },
                "pickup_source": data.get("pickup_source"),
                "dropoff_source": data.get("dropoff_source"),
                "pickup_geocode": data.get("pickup_geocode"),
                "dropoff_geocode": data.get("dropoff_geocode"),
                "service_type": service_key,
                "vehicle_class": data.get("vehicle_class"),
                "passenger_count": data.get("passenger_count") or 1,
                "pickup_time": data.get("pickup_time") or None,
                "booking_mode": mode_key,
                "payment_method": selected_payment_method,
                "currency": data.get("currency") or "USD",
                "fare_quote_token": data.get("fare_quote_token"),
                "confirmed_fare_amount": data.get("confirmed_fare_amount"),
            }
            request_result = RideRequestService.create_request(
                current_user.id, request_payload
            )
            ride_request = request_result["request"]
            reference = ride_request.public_id
            # A dispatch infrastructure problem must not erase the durable
            # request/reference; normal recovery can resume a searching cycle.
            try:
                RideRequestDispatchService.start_search(reference)
            except RideRequestDispatchError as dispatch_error:
                logger.warning(
                    "Initial request dispatch deferred for %s: %s",
                    reference, dispatch_error.message,
                )
            except Exception:
                db.session.rollback()
                logger.exception(
                    "Initial request dispatch failed for %s; recovery will retry",
                    reference,
                )
            flash(
                f"Fare confirmed. We’re now matching you with a driver. Reference: {reference}",
                "success",
            )
            return redirect(url_for("transport.rides_show", booking_reference=reference))

        booking = get_booking_service().create_booking(current_user.id, data)
        ref = booking["data"]["booking_reference"]
        booking_id = booking["data"]["booking_id"]
        logger.info(f"Booking created: user_id={_uid()}, ref={ref}")

        # Cash rides are pay-later: run the canonical transition
        # PENDING_PAYMENT -> CONFIRMED (guarded map, confirmed_at + audit)
        # so the booking becomes claimable, then dispatch immediately so
        # the rider lands on a live matching screen. The
        # transport.dispatch_recovery beat stays as the safety net.
        # PICKUP-TIME-AUTHORITY-P1: SCHEDULED rides skip this immediate
        # confirm/dispatch — they stay PENDING_PAYMENT until the Deploy-2
        # scheduler releases matching 30 minutes before pickup.
        # Soft-fail: a dispatch problem must never block the redirect.
        if (selected_payment_method == "cash"
                and booking["data"].get("booking_mode") != "scheduled"):
            try:
                get_booking_service().transition_status(
                    booking_id, BookingStatus.CONFIRMED,
                    reason="cash_confirm",
                    initiated_by="rider",
                    actor=current_user,
                )
                from app.transport.services.matching_service import (
                    MatchingService,
                )
                outcome = MatchingService.discover_and_offer(booking_id)
                logger.info(
                    f"Cash booking confirmed + dispatched: id={booking_id} "
                    f"offers_created={outcome.get('offers_created', 0)}"
                )
            except Exception as e:
                db.session.rollback()
                logger.warning(
                    f"Post-create confirm/dispatch failed for booking "
                    f"{booking_id}: {e}", exc_info=True,
                )

        flash(f"Your booking was created. Reference: {ref}", "success")
        return_to = session.pop("transport_book_return_to", None)
        if return_to:
            return redirect(return_to)
        return redirect(url_for("transport.rides_show", booking_reference=ref))

    except ValidationError as e:
        db.session.rollback()
        logger.info("Transport booking rejected before request creation for user_id=%s: %s",
                    _uid(), e.message)
        flash(e.message, "warning")
        session["transport_booking_form"] = data
        return redirect(url_for("transport.home"))

    except ServiceUnavailableError:
        logger.error(f"Booking service unavailable for user_id={_uid()}")
        flash("Booking service temporarily unavailable", "warning")
        session["transport_booking_form"] = data
        return redirect(url_for("transport.home"))

    except Exception as e:
        db.session.rollback()
        logger.error(f"Booking error for user_id={_uid()}: {e}")
        flash(f"Booking error: {str(e)}", "danger")
        session["transport_booking_form"] = data
        return redirect(url_for("transport.home"))


def _capture_return_to(session_key: str):
    """Store only a root-relative, same-origin path in the session. Absolute
    URLs and protocol-relative URLs are rejected (open-redirect guard)."""
    target = (request.args.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//"):
        session[session_key] = target


@transport_bp.route("/bookings/<int:id>")
@module_enabled_required("transport")
@login_required
@transport_admin_required
def bookings_show(id):
    """Admin booking detail page (owner/super_admin/admin/transport_admin).

    Admin-only since the rider/admin page split: riders never open this
    page. Their surface is /transport/rides/<booking_reference> (ref-keyed
    matching + management view); this page keeps the internal-id detail
    view for admins.
    """
    try:
        # Get booking model (admin gate is the decorator above)
        from app.transport.models import Booking
        booking_model = db.session.get(Booking, id)

        if not booking_model:
            if request.is_json:
                return jsonify({"status": "error", "message": "Booking not found"}), 404
            flash("Booking not found", "warning")
            return redirect(url_for("transport.bookings_index"))

        # Get service representation
        booking = get_booking_service().get_booking(id)

        # Rider live-tracking approval (GEO rider node): the same
        # Transport-owned subject decision as the booking stream, so
        # the page never offers tracking the stream would deny.
        tracking_allowed = False
        tracking_booking_ref = None
        try:
            from flask_login import current_user as _cu
            from app.auth.helpers import has_global_role as _hgr
            from app.transport.services.tracking_service import (
                TrackingService as _TS)
            _subject = _TS.get_rider_tracking_subject(
                booking_model.booking_reference, int(_cu.id),
                bool(_hgr(_cu, "admin", "super_admin", "owner")))
            tracking_allowed = bool(_subject.get("allowed"))
            if tracking_allowed:
                tracking_booking_ref = booking_model.booking_reference
        except Exception:
            tracking_allowed = False
            tracking_booking_ref = None

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading booking {id} for user_id={_uid()}: {e}")
        booking = None

    if not booking:
        if request.is_json:
            return jsonify({"status": "error", "message": "Booking not found"}), 404
        flash("Booking not found", "warning")
        return redirect(url_for("transport.bookings_index"))

    return _json_or_template("transport/bookings/show.html", booking=booking, id=id,
                             tracking_allowed=tracking_allowed,
                             tracking_booking_ref=tracking_booking_ref)


@transport_bp.route("/bookings/<int:id>/cancel", methods=["POST"])
@module_enabled_required("transport")
@login_required
def bookings_cancel(id):
    """Passenger cancel binding (Stage-aware Policy).

    A passenger may cancel in these stages:
    - PENDING_PAYMENT, CONFIRMED (pre-assignment): allowed, fee based on timing
    - ASSIGNED, DRIVER_EN_ROUTE, PICKUP_ARRIVED (post-assignment): allowed,
      driver protection compensation may apply, safety/mismatch waives fee
    - IN_PROGRESS, COMPLETED: NOT allowed (separate safety process)
    """
    try:
        booking_model = db.session.get(Booking, id)
        if not booking_model:
            abort(404)
        _require_ownership(booking_model, "user_id")

        data = request.get_json(silent=True) or {}
        reason = data.get("reason", "passenger_request")
        reason_category = data.get("reason_category")
        safety_flag = data.get("safety_flag", False)

        result = get_booking_service().cancel_booking(
            id, user_id=current_user.id,
            reason=reason,
            reason_category=reason_category,
            safety_flag=safety_flag,
        )
        audit_log(action="booking_cancelled_passenger", resource_type="booking",
                  resource_id=id, user_id=current_user.id,
                  details={"status": "cancelled", "source": "passenger",
                            "reason_category": reason_category,
                            "safety_flag": safety_flag})
        logger.info(f"Booking {id} cancelled by passenger user_id={_uid()}, "
                    f"category={reason_category}, safety={safety_flag}")
        if request.is_json:
            return jsonify({"status": "success", **result}), 200
        flash("Booking cancelled successfully", "success")
    except ValidationError as e:
        logger.warning(f"Passenger cancel booking {id} rejected: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 409
        flash(str(e), "danger")
    except PermissionError as e:
        logger.warning(f"Passenger cancel booking {id} forbidden: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 403
        flash(str(e), "danger")
    except NotFoundError as e:
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 404
        flash(str(e), "warning")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Unexpected error while passenger cancelled booking {id}: {e}", exc_info=True)
        if request.is_json:
            return jsonify({"status": "error", "message": "Unable to cancel booking"}), 500
        flash("Unable to cancel booking", "danger")

    return redirect(url_for("transport.rides_show",
                            booking_reference=booking_model.booking_reference))


# ---------------------------------------------------------------------------
# Rider ride page — post-split rider surface (public id keyed, never internal id)
#
# /transport/bookings/<id> is the admin detail page (transport_admin_required).
# Riders own /transport/rides/<booking_reference>: live matching before a
# driver accepts, management (driver, tracking, cancel, chat) afterwards.
# ---------------------------------------------------------------------------

def _load_owned_ride(booking_reference):
    """Resolve a booking by its public reference and enforce rider ownership.

    Returns the Booking model; aborts 404 when unknown, 403 when the current
    user is neither the booker nor a global admin (established
    _require_ownership semantics).
    """
    booking_model = Booking.query.filter_by(
        booking_reference=booking_reference,
        is_deleted=False,
    ).first()
    if not booking_model:
        abort(404)
    _require_ownership(booking_model, "user_id")
    return booking_model


def _status_value(booking):
    """Booking status as a plain lowercase string from the service dict."""
    status = booking.get("status") if isinstance(booking, dict) else None
    if isinstance(status, dict):
        status = status.get("value")
    if hasattr(status, "value"):  # str-Enum members serialize as themselves
        status = status.value
    return str(status or "").lower()


_MATCHING_STATUSES = ("pending_payment", "confirmed")
_ASSIGNED_STATUSES = ("assigned", "driver_en_route", "pickup_arrived",
                      "in_progress", "completed")


@transport_bp.route("/rides/<string:booking_reference>")
@module_enabled_required("transport")
@login_required
def rides_show(booking_reference):
    """Rider tracking page from initial request through completed trip."""

    # A committed on-demand intent is tracked as RideRequest until a driver
    # wins. Only the winning acceptance transaction creates a Booking row.
    from app.transport.models import RideRequest, SearchCycle
    ride_request = RideRequest.query.filter_by(
        public_id=booking_reference, is_deleted=False
    ).first()
    if ride_request is not None and ride_request.status != "converted":
        if ride_request.user_id != current_user.id:
            abort(404)
        cycle = SearchCycle.query.filter_by(
            ride_request_id=ride_request.id, is_deleted=False
        ).order_by(SearchCycle.cycle_number.desc()).first()
        if cycle is None:
            abort(404)
        from app.transport.services.ride_request_service import serialize_request
        return render_template(
            "transport/rides/request_show.html",
            request_model=ride_request,
            request_data=serialize_request(ride_request, cycle),
            cycle=cycle,
            booking_reference=ride_request.public_id,
        )

    # Once converted, the exact same public reference resolves to the Booking
    # and the established full trip management/tracking page.
    # First try to find a converted RideRequest with this public_id, then use its booking.
    if ride_request is not None and ride_request.status == "converted":
        booking_model = Booking.query.filter_by(
            ride_request_id=ride_request.id, is_deleted=False
        ).first()
        if not booking_model:
            abort(404)
        _require_ownership(booking_model, "user_id")
    else:
        booking_model = _load_owned_ride(booking_reference)

    try:
        booking = get_booking_service().get_booking(booking_model.id)
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading ride {booking_reference} for "
                     f"user_id={_uid()}: {e}")
        flash("Booking not found", "warning")
        return redirect(url_for("transport.bookings_index"))

    status_value = _status_value(booking)
    is_matching = status_value in _MATCHING_STATUSES

    # MATCH-01-owned fast path (review Condition 2): a rider opening the page
    # re-evaluates the matching outcome (idempotent; a booking already past
    # CONFIRMED is a read-only no-op). This closes the no_supply window for
    # riders with the tab open; the dispatch_recovery beat is the safety net
    # for riders who closed the tab. The rider JSON detail endpoint stays
    # side-effect free by design.
    if status_value == "confirmed":
        try:
            from app.transport.services.matching_service import (
                MatchingService as _MS,
            )

            outcome = _MS.check_matching_outcome(booking_model.id)
            if outcome.get("terminal"):
                db.session.expire_all()
                booking = get_booking_service().get_booking(booking_model.id)
                status_value = _status_value(booking)
                is_matching = status_value in _MATCHING_STATUSES
        except Exception as e:
            db.session.rollback()
            logger.warning(f"Ride {booking_reference}: matching outcome "
                           f"check failed: {e}")

    # Driver identity is relationship data and therefore NOT part of the
    # serialized booking dict — load it explicitly for the assigned-and-after
    # management view (rider must see who is coming).
    driver = vehicle = None
    if status_value in _ASSIGNED_STATUSES:
        try:
            from app.transport.models import DriverProfile, Vehicle
            if booking_model.assigned_driver_id:
                driver = db.session.get(DriverProfile,
                                        booking_model.assigned_driver_id)
            if booking_model.assigned_vehicle_id:
                vehicle = db.session.get(Vehicle,
                                         booking_model.assigned_vehicle_id)
            elif driver is not None:
                vehicle = getattr(driver, "current_vehicle", None)
        except Exception as e:
            logger.warning(f"Ride {booking_reference}: driver/vehicle "
                           f"lookup failed: {e}")
    driver_user = driver.user if driver is not None else None

    # Rider-facing override transparency: when an admin has enabled the
    # driver online override, the rider must see that a standard verification
    # gate is being deliberately waived, and why. Only safe fields (reason,
    # timestamp) cross to the rider — never the acting admin's internal id.
    driver_override = None
    if driver is not None:
        from app.transport.services.admin_online_override_service import (
            AdminOnlineOverrideService,
        )
        _ov = AdminOnlineOverrideService.override_snapshot(driver)
        if AdminOnlineOverrideService.is_active(driver):
            driver_override = {
                "temporary": True,
                "reason": (_ov.get("reason") or "").strip(),
                "at": _ov.get("granted_at") or _ov.get("at"),
                "expires_at": _ov.get("expires_at"),
            }

    # CANCEL-FEE-SCHEDULED-P1: the rider dialog must show the same fee the
    # server will charge, computed here — never re-derived in JavaScript.
    try:
        _policy = get_booking_service().get_cancellation_policy(
            booking_model
        )
        cancellation_policy_preview = {
            "scheduled": bool(_policy.get("scheduled")),
            "fee": float(_policy.get("fee") or 0),
            "currency": _policy.get("currency") or "",
            "tier": _policy.get("tier") or "",
            "percentage": int(_policy.get("percentage") or 0),
        }
    except Exception as e:
        logger.warning(f"Ride {booking_reference}: cancellation preview "
                       f"failed: {e}")
        cancellation_policy_preview = {
            "scheduled": False, "fee": 0.0, "currency": "",
            "tier": "", "percentage": 0,
        }
    _pickup = getattr(booking_model, "pickup_time", None)
    if _pickup is not None and _pickup.tzinfo is None:
        _pickup = _pickup.replace(tzinfo=timezone.utc)
    pickup_time_iso = _pickup.isoformat() if _pickup is not None else ""

    # Rider live-tracking approval (GEO rider node): the same Transport-owned
    # subject decision as the booking stream, so the page never offers
    # tracking the stream would deny.
    tracking_allowed = False
    tracking_booking_ref = None
    try:
        from flask_login import current_user as _cu
        from app.auth.helpers import has_global_role as _hgr
        from app.transport.services.tracking_service import (
            TrackingService as _TS)
        _subject = _TS.get_rider_tracking_subject(
            booking_model.booking_reference, int(_cu.id),
            bool(_hgr(_cu, "admin", "super_admin", "owner")))
        tracking_allowed = bool(_subject.get("allowed"))
        if tracking_allowed:
            tracking_booking_ref = booking_model.booking_reference
    except Exception:
        tracking_allowed = False
        tracking_booking_ref = None

    # Rider rating ("tap the driver and rate him"): whether the trip is
    # rateable and what the rider already submitted. Both are read from the
    # model — the shared write endpoint re-enforces the same rules, so the
    # page never depends on rider-supplied state.
    can_rate_driver = (
        status_value == "completed"
        and booking_model.assigned_driver_id is not None
    )
    from app.transport.services.rating_service import get_rating_service
    try:
        existing_rating = get_rating_service().serialize_for_rider(
            booking_model.rating
        )
    except Exception as e:
        logger.warning(f"Ride {booking_reference}: rating lookup failed: {e}")
        existing_rating = None

    fare_authorization_context = None
    try:
        booking_meta = (
            booking_model.booking_metadata
            if isinstance(booking_model.booking_metadata, dict)
            else {}
        )
        wallet_invoice_id = booking_meta.get("wallet_invoice_id")
        if (
            wallet_invoice_id
            and str(booking_meta.get("payment_timing") or "").lower()
                == "pay_on_completion"
        ):
            from app.wallet.models.marketplace_invoice import (
                MarketplaceInvoiceAuthorization,
            )
            from app.wallet.services.marketplace_invoice_service import (
                MarketplaceInvoiceService,
            )

            wallet_invoice = MarketplaceInvoiceService.get_invoice(
                wallet_invoice_id
            )
            expected_service_reference = str(
                booking_meta.get("ride_request_public_id")
                or booking_model.booking_reference
            )
            if (
                wallet_invoice.service_code == "transport"
                and wallet_invoice.service_reference == expected_service_reference
                and int(wallet_invoice.payer_user_id) == int(booking_model.user_id)
                and str(wallet_invoice.currency).upper()
                    == str(getattr(booking_model.currency, "value", booking_model.currency)).upper()
                and wallet_invoice.status not in {"paid", "cash_received", "cancelled"}
            ):
                latest_authorization = (
                    MarketplaceInvoiceAuthorization.query
                    .filter_by(
                        invoice_id=wallet_invoice.id,
                        payer_user_id=int(current_user.id),
                    )
                    .order_by(
                        MarketplaceInvoiceAuthorization.authorized_at.desc()
                    )
                    .first()
                )
                now = datetime.now(timezone.utc)
                authorized = bool(
                    latest_authorization is not None
                    and latest_authorization.status == "active"
                    and latest_authorization.expires_at > now
                    and latest_authorization.max_amount >= wallet_invoice.amount
                )
                fare_authorization_context = {
                    "invoice_id": str(wallet_invoice.id),
                    "quoted_amount": str(
                        getattr(wallet_invoice, "quoted_amount", None)
                        or wallet_invoice.amount
                    ),
                    "current_amount": str(wallet_invoice.amount),
                    "maximum_amount": (
                        str(latest_authorization.max_amount)
                        if authorized
                        else str(wallet_invoice.amount)
                    ),
                    "currency": wallet_invoice.currency,
                    "payment_method": wallet_invoice.payment_method,
                    "authorized": authorized,
                    "authorization_status": (
                        latest_authorization.status
                        if latest_authorization is not None
                        else None
                    ),
                }
    except Exception:
        db.session.rollback()
        logger.exception(
            "Could not load Wallet fare authorization state for ride %s",
            booking_reference,
        )

    cash_receipt = None
    booking_meta = (
        booking_model.booking_metadata
        if isinstance(booking_model.booking_metadata, dict) else {}
    )
    cash_invoice_id = booking_meta.get("wallet_invoice_id")
    if (
        status_value == "completed"
        and str(booking_model.payment_method or "").lower() == "cash"
        and cash_invoice_id
    ):
        try:
            from app.wallet.services.marketplace_invoice_service import (
                MarketplaceInvoiceError,
                MarketplaceInvoiceService,
            )
            wallet_invoice = MarketplaceInvoiceService.get_invoice(
                cash_invoice_id, for_update=False
            )
            ride_request = getattr(booking_model, "ride_request", None)
            allowed_references = {str(booking_model.booking_reference)}
            request_reference = str(
                booking_meta.get("ride_request_public_id")
                or getattr(ride_request, "public_id", "")
                or ""
            ).strip()
            if request_reference:
                allowed_references.add(request_reference)
            invoice_reference = str(
                getattr(wallet_invoice, "service_reference", "") or ""
            ).strip()
            expected_amount = Decimal(str(
                booking_model.final_price
                if booking_model.final_price is not None
                else booking_model.total_amount
            )).quantize(Decimal("0.01"))
            invoice_amount = Decimal(str(wallet_invoice.amount)).quantize(Decimal("0.01"))
            expected_currency = str(getattr(
                booking_model.currency, "value", booking_model.currency
            ) or "").upper()
            if (
                str(getattr(wallet_invoice, "service_code", "") or "").strip().lower() != "transport"
                or int(getattr(wallet_invoice, "payer_user_id", 0) or 0) != int(booking_model.user_id)
                or str(getattr(wallet_invoice, "payment_method", "") or "").strip().lower() != "cash"
                or invoice_reference not in allowed_references
                or invoice_amount != expected_amount
                or str(getattr(wallet_invoice, "currency", "") or "").upper() != expected_currency
            ):
                raise MarketplaceInvoiceError(
                    "invoice_context_mismatch",
                    "The Wallet receipt does not match this rider's booking.",
                )
            cash_outcome = MarketplaceInvoiceService.get_service_financial_outcome(
                service_code="transport",
                service_reference=invoice_reference,
                invoice_id=cash_invoice_id,
            )
            cash_receipt = cash_outcome.get("cash_receipt")
            if isinstance(cash_receipt, dict):
                cash_receipt = dict(cash_receipt)
                cash_receipt["booking_reference"] = str(booking_model.booking_reference)
        except Exception:
            db.session.rollback()
            logger.exception(
                "Could not load verified Transport cash receipt for rider page %s",
                booking_reference,
            )

    return render_template(
        "transport/rides/show.html",
        booking=booking,
        booking_reference=booking_model.booking_reference,
        status_value=status_value,
        is_matching=is_matching,
        can_rate_driver=can_rate_driver,
        existing_rating=existing_rating,
        fare_authorization_context=fare_authorization_context,
        cash_receipt=cash_receipt,
        # MATCH-01-owned: terminal reason for the no_match branch (None
        # unless status is no_match; read from the model, never from rider
        # input). Also passed explicitly because cached service dicts may
        # predate the column.
        no_match_reason=getattr(booking_model, "no_match_reason", None),
        # Driver-cancel provenance (booking metadata, not rider input):
        # distinguishes "the assigned driver cancelled" from a plain
        # supply/all-rejected close on the same all_rejected reason.
        no_match_cause=(
            (booking_model.booking_metadata or {}).get("no_match_cause")
            if isinstance(booking_model.booking_metadata, dict) else None
        ),
        # MATCH-01-owned: "Adjust request" prefill (all_rejected only).
        # Computed server-side from the model (the `booking` context var is
        # a service dict, so model properties are read here, not in Jinja).
        prefill_pickup=booking_model.pickup_location_text or "",
        prefill_dropoff=booking_model.dropoff_location_text or "",
        prefill_service=(booking_model.service_type.value
                         if getattr(booking_model, "service_type", None)
                         is not None and hasattr(booking_model.service_type, "value")
                         else (booking_model.service_type or "")),
        driver=driver,
        driver_user=driver_user,
        driver_override=driver_override,
        vehicle=vehicle,
        tracking_allowed=tracking_allowed,
        tracking_booking_ref=tracking_booking_ref,
        booking_mode=(
            "scheduled" if cancellation_policy_preview["scheduled"]
            else "instant"
        ),
        booking_currency=cancellation_policy_preview["currency"],
        pickup_time_iso=pickup_time_iso,
        cancellation_policy_preview=cancellation_policy_preview,
        tile_url=current_app.config["TILE_PROVIDER_URL_TEMPLATE"],
        tile_attribution=current_app.config["TILE_PROVIDER_ATTRIBUTION"],
    )


@transport_bp.route("/rides/<string:booking_reference>/cancel", methods=["POST"])
@module_enabled_required("transport")
@login_required
def rides_cancel(booking_reference):
    """Passenger cancel for their own ride, keyed by public reference.

    Stage-aware cancellation policy:
    - Pre-assignment (PENDING_PAYMENT, CONFIRMED): allowed, fee based on timing
    - Post-assignment (ASSIGNED, DRIVER_EN_ROUTE, PICKUP_ARRIVED): allowed,
      driver protection compensation may apply, safety/mismatch waives fee
    - IN_PROGRESS, COMPLETED: NOT allowed (separate safety process)
    """
    booking_model = _load_owned_ride(booking_reference)
    try:
        data = request.get_json(silent=True) or {}
        reason = data.get("reason", "passenger_request")
        reason_category = data.get("reason_category")
        safety_flag = data.get("safety_flag", False)
        
        result = get_booking_service().cancel_booking(
            booking_model.id, user_id=current_user.id,
            reason=reason,
            reason_category=reason_category,
            safety_flag=safety_flag,
        )
        audit_log(action="booking_cancelled_passenger", resource_type="booking",
                  resource_id=booking_model.id, user_id=current_user.id,
                  details={"status": "cancelled", "source": "passenger",
                            "reason_category": reason_category,
                            "safety_flag": safety_flag})
        logger.info(f"Ride {booking_reference} cancelled by passenger "
                    f"user_id={_uid()}, category={reason_category}, safety={safety_flag}")
        if request.is_json:
            return jsonify({
                "status": "success",
                "data": (result or {}).get("data", {}),
            }), 200
        flash("Booking cancelled successfully", "success")
    except ValidationError as e:
        logger.warning(f"Passenger cancel ride {booking_reference} rejected: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 409
        flash(str(e), "danger")
    except PermissionError as e:
        logger.warning(f"Passenger cancel ride {booking_reference} forbidden: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 403
        flash(str(e), "danger")
    except NotFoundError as e:
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 404
        flash(str(e), "warning")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Unexpected error while cancelling ride "
                     f"{booking_reference}: {e}", exc_info=True)
        if request.is_json:
            return jsonify({"status": "error",
                            "message": "Unable to cancel booking"}), 500
        flash("Unable to cancel booking", "danger")

    return redirect(url_for("transport.rides_show",
                            booking_reference=booking_reference))


@transport_bp.route("/rides/<string:booking_reference>/cancel-request", methods=["POST"])
@module_enabled_required("transport")
@login_required
def rides_cancel_request(booking_reference):
    """Cancel a request-first ride before a driver accepts it."""
    from app.transport.models import RideRequest
    ride_request = RideRequest.query.filter_by(
        public_id=booking_reference, is_deleted=False
    ).first()
    if ride_request is None or ride_request.user_id != current_user.id:
        abort(404)

    try:
        from app.transport.services.ride_request_dispatch_service import (
            RideRequestDispatchService, RideRequestDispatchError,
        )
        outcome = RideRequestDispatchService.cancel_request(
            booking_reference, current_user.id
        )
        if request.is_json:
            return jsonify({"status": "success", **outcome}), 200
        flash("Ride request cancelled. No driver was assigned.", "success")
    except RideRequestDispatchError as e:
        if request.is_json:
            return jsonify({"status": "error", "code": e.code,
                            "message": e.message}), 409
        flash(e.message, "warning")
    except Exception:
        db.session.rollback()
        logger.exception("Request-first cancellation failed for %s", booking_reference)
        if request.is_json:
            return jsonify({"status": "error",
                            "message": "Unable to cancel this ride request"}), 500
        flash("Unable to cancel this ride request", "danger")
    return redirect(url_for("transport.rides_show", booking_reference=booking_reference))


# ---------------------------------------------------------------------------
# MATCH-01-owned: manual rider retry (rides section — NOT the cancellation
# section; cancellation-owned rides_cancel/bookings_cancel above untouched).
# ---------------------------------------------------------------------------

@transport_bp.route("/rides/<string:booking_reference>/retry", methods=["POST"])
@module_enabled_required("transport")
@login_required
def rides_retry_matching(booking_reference):
    """Retry an exhausted request-first search or legacy NO_MATCH booking."""

    from app.transport.models import RideRequest
    ride_request = RideRequest.query.filter_by(
        public_id=booking_reference, is_deleted=False
    ).first()
    if ride_request is not None and ride_request.status != "converted":
        if ride_request.user_id != current_user.id:
            abort(404)
        try:
            from app.transport.services.ride_request_dispatch_service import (
                RideRequestDispatchService, RideRequestDispatchError,
            )
            outcome = RideRequestDispatchService.retry_search(
                booking_reference, current_user.id
            )
            if request.is_json:
                return jsonify({"status": "success", **outcome}), 200
            flash("Searching for drivers again", "success")
        except RideRequestDispatchError as e:
            if request.is_json:
                return jsonify({"status": "error", "code": e.code,
                                "message": e.message}), 409
            flash(e.message, "warning")
        except Exception:
            db.session.rollback()
            logger.exception("Request-first retry failed for %s", booking_reference)
            if request.is_json:
                return jsonify({"status": "error",
                                "message": "Unable to restart matching"}), 500
            flash("Unable to restart matching", "danger")
        return redirect(url_for("transport.rides_show",
                                booking_reference=booking_reference))

    booking_model = _load_owned_ride(booking_reference)
    try:
        result = get_booking_service().retry_matching(
            booking_model.id, user_id=current_user.id)
        audit_log(action="ride_retry_matching", resource_type="booking",
                  resource_id=booking_model.id, user_id=current_user.id,
                  details={"status": "confirmed", "source": "rider_retry",
                           "offers_created": result.get("offers_created", 0)})
        logger.info(f"Ride {booking_reference} retry by "
                    f"user_id={_uid()}, offers={result.get('offers_created', 0)}")
        if request.is_json:
            return jsonify({"status": "success",
                            "offers_created": result.get("offers_created", 0)}), 200
        flash("Searching for drivers again", "success")
    except ValidationError as e:
        logger.warning(f"Ride retry {booking_reference} rejected: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 409
        flash(str(e), "danger")
    except (_Match01AuthError, PermissionError) as e:
        logger.warning(f"Ride retry {booking_reference} forbidden: {e}")
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 403
        flash(str(e), "danger")
    except NotFoundError as e:
        if request.is_json:
            return jsonify({"status": "error", "message": str(e)}), 404
        flash(str(e), "warning")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Unexpected error on ride retry "
                     f"{booking_reference}: {e}", exc_info=True)
        if request.is_json:
            return jsonify({"status": "error",
                            "message": "Unable to restart matching"}), 500
        flash("Unable to restart matching", "danger")

    return redirect(url_for("transport.rides_show",
                            booking_reference=booking_reference))


# ---------------------------------------------------------------------------
# Stage 5 – cross-domain accommodation coordination (TASK2: Transport → Accommodation)
# ---------------------------------------------------------------------------

@transport_bp.route("/bookings/<int:booking_id>/passengers/accommodation/pane", methods=["GET"], endpoint="booking_accommodation_pane")
@module_enabled_required("transport")
@login_required
def booking_accommodation_pane(booking_id):
    """Read-side pane data for the booking show page: every passenger plus its
    accommodation assignment summary."""
    from app.transport.models import Booking
    from app.transport.services.accommodation_coordination import (
        PassengerAccommodationCoordinationService,
        TransportAccommodationCoordinationError,
    )
    try:
        booking_model = db.session.get(Booking, booking_id)
        if not booking_model:
            return jsonify({"success": False, "error": "Booking not found"}), 404
        _require_ownership(booking_model, "user_id")
        result = PassengerAccommodationCoordinationService.pane(current_user, booking_id)
        for item in result.get("items", []):
            item["assign_url"] = url_for(
                "transport.assign_accommodation_for_passenger",
                booking_id=booking_id,
                passenger_id=item["passenger_id"],
            )
            item["unassign_url"] = url_for(
                "transport.unassign_accommodation_for_passenger",
                booking_id=booking_id,
                passenger_id=item["passenger_id"],
            )
        return jsonify({"success": True, **result})
    except TransportAccommodationCoordinationError as exc:
        return jsonify({"success": False, "code": exc.code, "error": exc.message}), 400
    except Exception:
        logger.exception("Accommodation pane failed for transport booking %s", booking_id)
        return jsonify({"success": False, "error": "The accommodation pane could not be loaded"}), 500


@transport_bp.route("/bookings/<int:booking_id>/passengers/accommodation/available", methods=["GET"], endpoint="booking_accommodation_available")
@module_enabled_required("transport")
@login_required
def booking_accommodation_available(booking_id):
    """Eligible Accommodation bookings owned by the current user, for the
    assign dropdown on the booking show page.

    Read-only cross-module query: Transport presents candidate target
    resources from the operator's own accommodation bookings, but
    Accommodation revalidates ownership/status/room/capacity atomically on
    every assignment — this list is a convenience for the operator, never a
    gate. The only client input on assignment is one of the booking references
    returned here."""
    from app.transport.services.accommodation_coordination import (
        PassengerAccommodationCoordinationService,
        ACCOMMODATION_ASSIGNABLE_STATUSES,
        _module_available,
        _status_value,
    )
    booking_model = db.session.get(Booking, booking_id)
    if not booking_model:
        return jsonify({"success": False, "error": "Booking not found"}), 404
    _require_ownership(booking_model, "user_id")

    items = []
    count_total = 0
    if _module_available("accommodation"):
        from app.accommodation.models.booking import AccommodationBooking

        owned = AccommodationBooking.query.filter(
            AccommodationBooking.is_deleted == False,  # noqa: E712
            db.or_(
                AccommodationBooking.booked_by_user_id == current_user.id,
                AccommodationBooking.booking_owner_id == current_user.id,
            ),
        ).all()
        count_total = len(owned)
        for candidate in owned:
            status = _status_value(getattr(candidate, "status", ""))
            if status not in ACCOMMODATION_ASSIGNABLE_STATUSES:
                continue
            entry = PassengerAccommodationCoordinationService._accommodation_summary(candidate)
            entry["status"] = status
            items.append(entry)
    return jsonify({
        "success": True,
        "count_total": count_total,
        "items": items,
        "assignable": sorted(ACCOMMODATION_ASSIGNABLE_STATUSES),
        "book_url": url_for(
            "accommodation.guest_search",
            next=url_for("transport.bookings_show", id=booking_id),
        ),
    })


def _accommodation_coordination_redirect(booking_id: int, *, unassign: bool = False, assignment_info: dict | None = None):
    """Post-change navigational fallback: flash and return to the booking show
    page (the assignment page) instead of a JSON response."""
    if assignment_info:
        passenger_name = assignment_info.get("passenger_name") or "Passenger"
        accommodation_ref = assignment_info.get("accommodation_booking_ref") or ""
        flash_message = (
            f"Accommodation assignment confirmed: {passenger_name} → "
            f"accommodation booking {accommodation_ref}."
        )
    else:
        flash_message = (
            "Accommodation booking assignment released."
            if unassign else
            "Accommodation booking assigned to the passenger."
        )
    flash(flash_message, "success")
    return redirect(url_for("transport.bookings_show", id=booking_id))


@transport_bp.route("/bookings/<int:booking_id>/passengers/<int:passenger_id>/accommodation/assign", methods=["POST"], endpoint="assign_accommodation_for_passenger")
@module_enabled_required("transport")
@login_required
def assign_accommodation_for_passenger(booking_id, passenger_id):
    """Assign an accommodation booking to a transport passenger."""
    from app.transport.services.accommodation_coordination import (
        PassengerAccommodationCoordinationService,
        TransportAccommodationCoordinationError,
    )
    if not request.is_json:
        ref = request.form.get("accommodation_booking_ref") or request.form.get("ref") or ""
        if not ref:
            flash("An accommodation booking reference is required", "danger")
            return _accommodation_coordination_redirect(booking_id)
        try:
            from app.transport.models import Booking
            booking_model = db.session.get(Booking, booking_id)
            if not booking_model:
                return _accommodation_coordination_redirect(booking_id)
            _require_ownership(booking_model, "user_id")
            result = PassengerAccommodationCoordinationService.assign_accommodation(
                current_user,
                transport_booking_id=booking_id,
                passenger_id=passenger_id,
                accommodation_booking_ref=ref,
            )
            return _accommodation_coordination_redirect(
                booking_id, assignment_info=result.get("assignment_info")
            )
        except TransportAccommodationCoordinationError as exc:
            db.session.rollback()
            flash(exc.message, "danger")
        except Exception:
            db.session.rollback()
            logger.exception("Accommodation assign failed for transport booking %s", booking_id)
            flash("The accommodation assignment could not be completed", "danger")
        return _accommodation_coordination_redirect(booking_id)
    try:
        from app.transport.models import Booking
        booking_model = db.session.get(Booking, booking_id)
        if not booking_model:
            return jsonify({"success": False, "error": "Booking not found"}), 404
        _require_ownership(booking_model, "user_id")
        data = request.get_json(silent=True) or {}
        ref = data.get("accommodation_booking_ref") or data.get("ref") or ""
        if not ref:
            return jsonify({"success": False, "error": "accommodation_booking_ref is required"}), 400
        result = PassengerAccommodationCoordinationService.assign_accommodation(
            current_user,
            transport_booking_id=booking_id,
            passenger_id=passenger_id,
            accommodation_booking_ref=ref,
        )
        return jsonify({"success": True, **result})
    except TransportAccommodationCoordinationError as exc:
        db.session.rollback()
        return jsonify({"success": False, "code": exc.code, "error": exc.message}), 400
    except Exception as exc:
        db.session.rollback()
        logger.exception("Accommodation assign failed for transport booking %s", booking_id)
        return jsonify({"success": False, "error": str(exc)}), 500


@transport_bp.route("/bookings/<int:booking_id>/passengers/<int:passenger_id>/accommodation/unassign", methods=["POST"], endpoint="unassign_accommodation_for_passenger")
@module_enabled_required("transport")
@login_required
def unassign_accommodation_for_passenger(booking_id, passenger_id):
    """Release the accommodation booking assignment from a transport passenger."""
    from app.transport.services.accommodation_coordination import (
        PassengerAccommodationCoordinationService,
        TransportAccommodationCoordinationError,
    )
    if not request.is_json:
        try:
            from app.transport.models import Booking
            booking_model = db.session.get(Booking, booking_id)
            if booking_model is None:
                return _accommodation_coordination_redirect(booking_id)
            _require_ownership(booking_model, "user_id")
            PassengerAccommodationCoordinationService.unassign_accommodation(
                current_user,
                transport_booking_id=booking_id,
                passenger_id=passenger_id,
            )
        except TransportAccommodationCoordinationError as exc:
            db.session.rollback()
            flash(exc.message, "danger")
        except Exception:
            db.session.rollback()
            logger.exception("Accommodation unassign failed for transport booking %s", booking_id)
            flash("The accommodation unassignment could not be completed", "danger")
        return _accommodation_coordination_redirect(booking_id, unassign=True)
    try:
        from app.transport.models import Booking
        booking_model = db.session.get(Booking, booking_id)
        if not booking_model:
            return jsonify({"success": False, "error": "Booking not found"}), 404
        _require_ownership(booking_model, "user_id")
        result = PassengerAccommodationCoordinationService.unassign_accommodation(
            current_user,
            transport_booking_id=booking_id,
            passenger_id=passenger_id,
        )
        return jsonify({"success": True, **result})
    except TransportAccommodationCoordinationError as exc:
        db.session.rollback()
        return jsonify({"success": False, "code": exc.code, "error": exc.message}), 400
    except Exception as exc:
        db.session.rollback()
        logger.exception("Accommodation unassign failed for transport booking %s", booking_id)
        return jsonify({"success": False, "error": str(exc)}), 500


@transport_bp.route("/bookings/<int:id>/edit")
@module_enabled_required("transport")
@login_required
@transport_admin_required
def bookings_edit(id):
    """Edit a booking (admin surface — companion page of bookings_show)."""
    booking_model = db.session.get(Booking, id)
    if not booking_model:
        abort(404)

    logger.info(f"Booking edit {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/bookings/edit.html", id=id,
                             booking=booking_model)


@transport_bp.route("/bookings/<int:id>/timeline")
@module_enabled_required("transport")
@login_required
@transport_admin_required
def bookings_timeline(id):
    """Booking event timeline (admin surface — companion of bookings_show)."""
    booking_model = db.session.get(Booking, id)
    if not booking_model:
        abort(404)

    logger.info(f"Booking timeline {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/bookings/timeline.html", id=id,
                             booking=booking_model)


@transport_bp.route("/bookings/<int:id>/payments")
@module_enabled_required("transport")
@login_required
@transport_admin_required
def bookings_payments(id):
    """Booking payment details (admin surface — receipt lives on the
    rider page for riders)."""
    booking_model = db.session.get(Booking, id)
    if not booking_model:
        abort(404)

    logger.info(f"Booking payments {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/bookings/payments.html", id=id,
                             booking=booking_model)



# =========================================================================
# Passengers (booker/coordinator management + secure claim)
# =========================================================================

@transport_bp.route("/bookings/<int:booking_id>/passengers", methods=["POST"])
@module_enabled_required("transport")
@login_required
def passenger_add(booking_id):
    """Add passengers to a booking (booker or authorised coordinator).
    Supports accountless passengers (name/email/phone only)."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return jsonify({"status": "error", "message": "Booking not found"}), 404
    _require_ownership(booking, "user_id")

    data = request.get_json(silent=True) or request.form.to_dict()
    svc = get_passenger_service()

    raw_uid = data.get("user_id")
    try:
        linked_uid = int(raw_uid) if raw_uid not in (None, "", "None") else None
    except (TypeError, ValueError):
        linked_uid = None

    try:
        passenger = svc.add_passenger(
            booking,
            name=data.get("name"),
            email=data.get("email") or None,
            phone=data.get("phone") or None,
            user_id=linked_uid,
            seat_label=data.get("seat_label") or None,
        )
        db.session.commit()
    except ValidationError as err:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(getattr(err, "message", err))}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"Passenger add failed for user_id={_uid()}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

    return jsonify({"status": "ok", "passenger": svc.serialize(passenger)}), 201


@transport_bp.route("/bookings/<int:booking_id>/passengers")
@module_enabled_required("transport")
@login_required
def passenger_list(booking_id):
    """List passengers for a booking (booker or authorised coordinator)."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return jsonify({"status": "error", "message": "Booking not found"}), 404
    _require_ownership(booking, "user_id")

    svc = get_passenger_service()
    passengers = svc.passengers_for_booking(int(booking.id))
    return jsonify({
        "status": "ok",
        "passengers": [svc.serialize(p) for p in passengers],
    })


@transport_bp.route("/bookings/<int:booking_id>/passengers/bulk", methods=["POST"])
@module_enabled_required("transport")
@login_required
def passenger_bulk_add(booking_id):
    """Bulk add multiple passengers at once (booker or authorised coordinator).
    Supports group/multi-passenger bookings; capacity is enforced per assignment."""
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return jsonify({"status": "error", "message": "Booking not found"}), 404
    _require_ownership(booking, "user_id")

    data = request.get_json(silent=True) or {}
    passengers = data.get("passengers", []) if isinstance(data, dict) else data
    if not isinstance(passengers, list) or not passengers:
        return jsonify({"status": "error", "message": "passengers list required"}), 400

    svc = get_passenger_service()
    try:
        created = svc.bulk_add_passengers(booking, passengers)
        db.session.commit()
    except ValidationError as err:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(getattr(err, "message", err))}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"Bulk passenger add failed for user_id={_uid()}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

    return jsonify({"status": "ok", "created": len(created),
                    "passengers": [svc.serialize(p) for p in created]}), 201


@transport_bp.route("/passengers/<int:passenger_id>/claim-token", methods=["POST"])
@module_enabled_required("transport")
@login_required
def passenger_issue_claim_token(passenger_id):
    """Issue a single-use, expiry-bound claim token for a passenger (booker only).
    Requires the passenger to have an email or phone for secure recipient binding."""
    passenger = db.session.get(TransportPassenger, passenger_id)
    if not passenger:
        return jsonify({"status": "error", "message": "Passenger not found"}), 404
    booking = db.session.get(Booking, passenger.booking_id)
    if not booking:
        return jsonify({"status": "error", "message": "Booking not found"}), 404
    _require_ownership(booking, "user_id")

    svc = get_passenger_service()
    try:
        token = svc.create_claim_token(passenger)
        db.session.commit()
    except ValidationError as err:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(getattr(err, "message", err))}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"Claim token issue failed for user_id={_uid()}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

    return jsonify({"status": "ok", "claim_token": token})


@transport_bp.route("/passenger/claim/<string:passenger_public_id>/<token>", methods=["GET"])
@module_enabled_required("transport")
@login_required
def passenger_claim_landing(passenger_public_id, token):
    """Landing page for a claim token. Requires authentication so the claim is
    bound to an AFCON360 user account (never a public form)."""
    svc = get_passenger_service()
    try:
        passenger = svc.validate_claim_token(passenger_public_id, token)
    except (ValidationError, PermissionError, NotFoundError) as err:
        flash(str(getattr(err, "message", err)), "danger")
        return redirect(url_for("transport.bookings_index"))
    return render_template("transport/passengers/claim.html",
                           passenger=passenger, token=token)


@transport_bp.route("/passenger/claim/<string:passenger_public_id>/<token>", methods=["POST"])
@module_enabled_required("transport")
@login_required
def passenger_claim(passenger_public_id, token):
    """Bind a claim token to the currently authenticated user (single-use)."""
    svc = get_passenger_service()
    try:
        passenger = svc.claim_with_token(passenger_public_id, token, current_user)
        db.session.commit()
    except (ValidationError, PermissionError, NotFoundError) as err:
        db.session.rollback()
        flash(str(getattr(err, "message", err)), "danger")
        return redirect(url_for("transport.home"))
    flash("Passenger linked to your account", "success")
    claimed_booking = db.session.get(Booking, passenger.booking_id)
    if not claimed_booking:
        return redirect(url_for("transport.bookings_index"))
    return redirect(url_for("transport.rides_show",
                            booking_reference=claimed_booking.booking_reference))


@transport_bp.route("/passengers/<int:passenger_id>/assign", methods=["POST"])
@module_enabled_required("transport")
@login_required
def passenger_assign_vehicle(passenger_id):
    """Assign (or reassign) a passenger to a specific vehicle, enforcing capacity
    and booking passenger-count bounds. Supports multi-vehicle group assignment."""
    passenger = db.session.get(TransportPassenger, passenger_id)
    if not passenger:
        return jsonify({"status": "error", "message": "Passenger not found"}), 404
    booking = db.session.get(Booking, passenger.booking_id)
    if not booking:
        return jsonify({"status": "error", "message": "Booking not found"}), 404
    _require_ownership(booking, "user_id")

    data = request.get_json(silent=True) or request.form.to_dict()
    vehicle_id = data.get("vehicle_id") or data.get("assigned_vehicle_id")
    try:
        vehicle_id = int(vehicle_id)
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "vehicle_id required"}), 400

    vehicle = db.session.get(Vehicle, vehicle_id)
    if not vehicle or vehicle.is_deleted:
        return jsonify({"status": "error", "message": "Vehicle not found"}), 404

    svc = get_passenger_service()
    try:
        passenger = svc.assign_vehicle(passenger, vehicle, booking=booking)
        db.session.commit()
    except ValidationError as err:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(getattr(err, "message", err))}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"Passenger assign failed for user_id={_uid()}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 400

    return jsonify({"status": "ok", "passenger": svc.serialize(passenger)})


# =========================================================================
# Drivers
# =========================================================================

@transport_bp.route("/drivers")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_index():
    """Drivers index"""
    logger.info(f"Drivers index accessed by user_id={_uid()}")
    return _json_or_template("transport/drivers/index.html")


@transport_bp.route("/drivers/new")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_new():
    """New driver form"""
    return render_template("transport/drivers/new.html")


@transport_bp.route("/become-driver", methods=["GET", "POST"])
@module_enabled_required("transport")
@login_required
@require_profile_completion
def become_driver():
    """Register as a transport driver"""
    if request.method == "GET":
        from app.utils.validators import TransportValidators
        return render_template(
            "transport/become_driver.html",
            countries=sorted(TransportValidators.AFCON_COUNTRIES),
            vehicle_classes=["ECONOMY", "COMFORT", "PREMIUM", "LUXURY", "VAN", "BUS"]
        )

    try:
        from app.schemas.transport import DriverRegistrationSchema
        data = DriverRegistrationSchema().load(request.form)
    except ImportError:
        data = request.form.to_dict()
    except ValidationError as err:
        for error in err.messages.values():
            flash(error[0], "danger")
        return redirect(url_for("transport.become_driver"))

    try:
        result = get_provider_service().register_driver(
            user_id=current_user.id,
            driver_data=data,
        )
        driver_id = result['data']['driver_id']
        logger.info(f"Driver registered: user_id={_uid()}, driver_id={driver_id}")
        driver = db.session.get(DriverProfile, driver_id)
        driver_public_id = getattr(driver, "public_id", None) or getattr(
            driver, "driver_code", None
        )

        if driver_public_id:
            try:
                switch_context(current_user, {
                    "type": "driver",
                    "public_id": str(driver_public_id),
                })
            except ContextSwitchError:
                return redirect(url_for("transport.driver_dashboard"))

        flash("Driver registration submitted for verification!", "success")
        return redirect(url_for("transport.driver_dashboard"))

    except Exception as e:
        db.session.rollback()
        logger.error(f"Driver registration error for user_id={_uid()}: {e}")
        flash(f"Registration error: {str(e)}", "danger")
        return redirect(url_for("transport.become_driver"))


@transport_bp.route("/drivers/<int:id>")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_show(id):
    """View driver profile"""
    try:
        # Get driver model with ownership check
        driver_model = db.session.get(DriverProfile, id)

        if not driver_model:
            if request.is_json:
                return jsonify({"status": "error", "message": "Driver not found"}), 404
            flash("Driver not found", "warning")
            return redirect(url_for("transport.drivers_index"))

        # Check ownership (driver.user_id) or admin
        _require_ownership(driver_model, "user_id", admin_allowed=True)

        # Get service representation
        driver = get_provider_service().get_driver(id)

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading driver {id} for user_id={_uid()}: {e}")
        driver = None

    if not driver:
        if request.is_json:
            return jsonify({"status": "error", "message": "Driver not found"}), 404
        flash("Driver not found", "warning")
        return redirect(url_for("transport.drivers_index"))

    return _json_or_template("transport/drivers/show.html", driver=driver, id=id)


@transport_bp.route("/drivers/<int:id>/edit")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_edit(id):
    """Edit driver profile"""
    logger.info(f"Driver edit {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/drivers/edit.html", id=id)


@transport_bp.route("/drivers/<int:id>/location")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_location(id):
    """Driver live location"""
    logger.info(f"Driver location {id} accessed by user_id={_uid()}")
    try:
        # GEO-14 CASE C repair: the template dereferences `driver`
        # (code, status, last location); the route previously passed only
        # `id`, so every visit raised UndefinedError ('driver' undefined).
        # Load the model the same way drivers_show does.
        driver_model = db.session.get(DriverProfile, id)

        if not driver_model:
            if request.is_json:
                return jsonify({"status": "error", "message": "Driver not found"}), 404
            flash("Driver not found", "warning")
            return redirect(url_for("transport.drivers_index"))

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading driver location {id} for user_id={_uid()}: {e}")

        if request.is_json:
            return jsonify({"status": "error", "message": "Driver not found"}), 404
        flash("Driver not found", "warning")
        return redirect(url_for("transport.drivers_index"))

    # D3 background-location truthfulness (additive display only): relative
    # age of the last location fix for the admin view, so an online driver
    # with a stale fix is never mistaken for live. Never alters freshness
    # semantics (D5), heartbeat cadence (D2), or stale UI badge logic (D6);
    # the "Live" badge condition is untouched.
    location_age_display = None
    try:
        updated_at = getattr(driver_model, "location_updated_at", None)
        if updated_at is not None:
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
            age_s = int((datetime.now(timezone.utc) - updated_at).total_seconds())
            if age_s < 0:
                age_s = 0
            if age_s < 60:
                location_age_display = f"{age_s}s ago"
            elif age_s < 3600:
                location_age_display = f"{age_s // 60}m ago"
            else:
                location_age_display = f"{age_s // 3600}h ago"
    except Exception:
        location_age_display = None

    return _json_or_template("transport/drivers/location.html", driver=driver_model, id=id,
                             location_age_display=location_age_display)


@transport_bp.route("/drivers/<int:id>/verification")
@module_enabled_required("transport")
@login_required
@admin_required
def drivers_verification(id):
    """Render the selected driver's verification record for an administrator."""
    driver_model = DriverProfile.query.filter_by(
        id=id,
        is_deleted=False,
    ).first_or_404()
    logger.info(f"Driver verification {id} accessed by user_id={_uid()}")
    return _json_or_template(
        "transport/drivers/verification.html",
        driver=driver_model,
        id=id,
    )


# Driver Workspace -- Active Trip derivation (presentation-only).
# `next_action` mirrors the canonical driver transition table
# (DriverTripResource / _DRIVER_TRIP_ACTIONS); statuses come from
# ACTIVE_ASSIGNMENT_STATUSES (single source of truth for engagement).
_DRIVER_TRIP_ACTION_BY_STATUS = {
    "in_progress": "complete",
    "pickup_arrived": "start",
    "driver_en_route": "arrive",
    "assigned": "en_route",
}
_DRIVER_TRIP_PRIORITY = (
    "in_progress", "pickup_arrived", "driver_en_route", "assigned",
)


def _driver_active_trip(bookings):
    """Highest-priority in-flight booking assigned to this driver, in the
    dict form the Active Trip card renders (with derived ``next_action``).

    Presentation-only: no state changes. DISPUTED bookings render without
    an action (no driver self-transition out of a dispute).
    """
    active = [b for b in bookings if b.get("status") in ACTIVE_ASSIGNMENT_STATUSES]
    if not active:
        return None
    active.sort(
        key=lambda b: (
            _DRIVER_TRIP_PRIORITY.index(b["status"])
            if b["status"] in _DRIVER_TRIP_PRIORITY
            else len(_DRIVER_TRIP_PRIORITY)
        )
    )
    trip = dict(active[0])
    trip["next_action"] = _DRIVER_TRIP_ACTION_BY_STATUS.get(trip["status"])
    # Driver-cancel is pre-start only; an in-progress trip must be completed
    # (or support must intervene) -- never self-cancelled.
    trip["can_cancel"] = trip["status"] in {
        "assigned", "driver_en_route", "pickup_arrived",
    }
    return trip


@transport_bp.route("/driver-dashboard")
@module_enabled_required("transport")
@login_required
@workspace_context_entry_required(ContextType.DRIVER)
def driver_dashboard():
    """Driver's personal dashboard (Driver Workspace home).

    Presentation-only consolidation (Phase C): the view reuses the existing
    transport services and adds no business logic. Workspace entry stays a
    PARTICIPATION capability — a live, non-blocked DriverProfile is required
    by the dedicated workspace-entry gate, and go-live readiness remains composed solely by
    ``can_go_live``. Operational data (earnings, owned vs assigned vehicles,
    upcoming/recent bookings) is surfaced from the authoritative services so
    the home presents one coherent driver workspace instead of admin links.
    """
    provider_service = get_provider_service()
    booking_service = get_booking_service()
    try:
        profile = provider_service.get_driver_profile(current_user.id)
        approved = bool(
            profile and profile.compliance_status == ComplianceStatus.APPROVED
        )
        bookings = (
            booking_service.get_driver_bookings(current_user.id) if approved else []
        )
        upcoming = (
            booking_service.get_driver_upcoming_bookings(current_user.id, limit=5)
            if approved
            else []
        )
        recent = (
            booking_service.get_driver_recent_bookings(current_user.id, limit=5)
            if approved
            else []
        )
        earnings = (
            booking_service.get_driver_earnings(current_user.id) if profile else 0.0
        )
        owned_vehicles = (
            provider_service.get_user_vehicles(current_user.id) if profile else []
        )
        assigned_vehicle = profile.current_vehicle if profile else None
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading driver dashboard for user_id={_uid()}: {e}")
        profile = None
        bookings = []
        upcoming = []
        recent = []
        earnings = 0.0
        owned_vehicles = []
        assigned_vehicle = None

    # Earnings balances come from Wallet's settlement ledger, not the
    # historical Transport gross-fare report. This read path is side-effect free.
    settlement_summary = {}
    payout_schedule = "weekly"
    if profile is not None:
        try:
            from app.wallet.services.marketplace_settlement_service import (
                MarketplaceSettlementService,
            )
            settlement_summary = MarketplaceSettlementService.get_user_summary(
                int(current_user.id),
                service_code="transport",
            )
            driver_metadata = (
                profile.driver_metadata
                if isinstance(profile.driver_metadata, dict)
                else {}
            )
            payout_schedule = str(
                driver_metadata.get("payout_schedule") or "weekly"
            ).lower()
        except Exception:
            db.session.rollback()
            logger.exception(
                "Driver Wallet settlement summary unavailable for user_id=%s",
                _uid(),
            )
            settlement_summary = {}

    # Live offers have two compatible sources while the request-first
    # lifecycle is rolled out: legacy Redis/Booking offers, plus durable
    # PostgreSQL RideRequest/SearchCycle/OfferAttempt offers. Render both
    # into the same driver card contract so the page baseline matches the
    # driver's polling API and does not reload continuously.
    offers = []
    if profile is not None:
        try:
            from app.transport.services.offer_service import OfferService
            offers = OfferService.list_driver_offers(profile.id) or []
        except Exception as e:
            db.session.rollback()
            logger.warning(
                f"Error loading legacy live offers for profile {_uid()}: {e}"
            )

        try:
            from app.transport.services.ride_request_dispatch_service import (
                RideRequestDispatchService,
            )
            request_offers = RideRequestDispatchService.list_driver_offers(profile.id) or []
            known_refs = {o.get("booking_reference") for o in offers}
            offers.extend(
                offer for offer in request_offers
                if offer.get("booking_reference") not in known_refs
            )
        except Exception as e:
            db.session.rollback()
            logger.warning(
                f"Error loading request-first offers for profile {_uid()}: {e}"
            )
    if profile is not None and offers:
        try:
            from app.transport.services.currency_presentation_service import (
                enrich_driver_offers_with_operating_currency,
            )
            offers = enrich_driver_offers_with_operating_currency(offers, profile)
        except Exception:
            logger.warning(
                "Driver offer home-currency presentation unavailable; keeping base fare",
                exc_info=True,
            )
    offer_count = len(offers)

    # GO-LIVE capability: entering the Driver Workspace is participation;
    # going online composes the authoritative readiness gates. The result is
    # rendered to the template so the online toggle is disabled and the
    # checklist panel is shown until every required gate passes.
    go_live = can_go_live(profile) if profile is not None else None

    # Active Trip (BACKLOG active-trip entry): the driver's in-flight
    # booking, derived presentation-only from the already-loaded bookings
    # so the focus card and Trips panel can render the lifecycle control.
    active_trip = _driver_active_trip(bookings)

    # Marketplace "Find Vehicle" section (Part A): listing-backed, in sync with
    # the browse page's source. Never fed from a raw Vehicle query.
    available_marketplace_vehicles = _marketplace_listing_views(limit=5)

    # Read-only data projections for the current consolidated workspace panels.
    scheduled_routes = []
    switchable_vehicles = []
    vehicle_history = []
    incidents = []
    if profile is not None:
        from types import SimpleNamespace
        from app.transport.models import (
            ScheduledRoute, DriverVehicleHistory, TransportIncident,
        )
        try:
            rows = (
                ScheduledRoute.query
                .filter_by(current_driver_id=profile.id, is_active=True, is_cancelled=False)
                .order_by(ScheduledRoute.next_departure.asc())
                .limit(10)
                .all()
            )
            scheduled_routes = [
                SimpleNamespace(
                    name=row.name, route_code=row.route_code,
                    route_type=row.route_type, primary_zone=row.primary_zone,
                    next_departure=row.next_departure.isoformat() if row.next_departure else None,
                    available_seats=row.available_seats,
                    vehicle_capacity=row.vehicle_capacity,
                    price_per_seat=row.price_per_seat, is_free=row.is_free,
                )
                for row in rows
            ]
        except Exception:
            db.session.rollback()
            logger.warning("Driver scheduled-route panel unavailable for profile %s", profile.id, exc_info=True)

        current_vehicle_id = getattr(assigned_vehicle, "id", None)
        switchable_vehicles = [
            vehicle for vehicle in (owned_vehicles or [])
            if vehicle.id != current_vehicle_id
            and str(getattr(vehicle, "status", "")).lower() == "active"
            and bool(getattr(vehicle, "is_available", True))
        ]

        try:
            rows = (
                DriverVehicleHistory.query
                .filter_by(driver_id=profile.id)
                .order_by(DriverVehicleHistory.started_at.desc())
                .limit(8)
                .all()
            )
            vehicle_history = [
                SimpleNamespace(
                    license_plate=row.vehicle.license_plate if row.vehicle else "Vehicle",
                    assignment_reason=row.assignment_reason, was_breakdown=row.was_breakdown,
                    started_at=row.started_at.isoformat() if row.started_at else None,
                    ended_at=row.ended_at.isoformat() if row.ended_at else None,
                )
                for row in rows
            ]
        except Exception:
            db.session.rollback()
            logger.warning("Driver vehicle-history panel unavailable for profile %s", profile.id, exc_info=True)

        try:
            incidents = (
                TransportIncident.query
                .filter(
                    TransportIncident.driver_id == profile.id,
                    TransportIncident.is_deleted.is_(False),
                    TransportIncident.status.notin_(("resolved", "closed")),
                )
                .order_by(TransportIncident.created_at.desc())
                .limit(8)
                .all()
            )
        except Exception:
            db.session.rollback()
            logger.warning("Driver safety panel unavailable for profile %s", profile.id, exc_info=True)

    # Location publishing cadence: drives the workspace's
    # live geolocation pings and the Location card's stated cadence.
    try:
        ping_interval = int(get_setting(
            "driver.location_ping_interval_seconds", 120
        ))
    except (TypeError, ValueError):
        ping_interval = 120

    # The canonical driver URL serves the integrated seven-panel workspace.
    # Prototype alternatives remain available only through their explicit
    # preview/version routes; a SystemConfig flag must not silently replace
    # the production dashboard with a standalone prototype.
    template = "transport/driver/driver_dashboard.html"

    # Read-only network opportunity count: confirmed bookings still awaiting
    # a driver claim. This uses the same lifecycle state as the dispatch queue.
    try:
        open_requests_count = Booking.query.filter_by(
            is_deleted=False,
            status=BookingStatus.CONFIRMED,
            assigned_driver_id=None,
        ).count()
    except Exception:
        db.session.rollback()
        logger.warning("Driver dashboard opportunity count unavailable", exc_info=True)
        open_requests_count = 0

    # The shared notification table stores subject/body; the dashboard card
    # expects title/message. Project the two fields without mutating records,
    # and keep this preview strictly scoped to this user's transport notices.
    notifications = []
    notification_unread = 0
    try:
        from types import SimpleNamespace as _NotificationView
        from app.notifications.models import Notification, NotificationModule

        notification_query = Notification.query.filter_by(
            user_id=current_user.id,
            module=NotificationModule.TRANSPORT.value,
            is_deleted=False,
        )
        notification_unread = notification_query.filter_by(is_read=False).count()
        notification_rows = (
            notification_query
            .order_by(Notification.created_at.desc())
            .limit(5)
            .all()
        )
        notifications = [
            _NotificationView(
                title=row.subject or "Notification",
                message=row.body or "",
                is_read=bool(row.is_read),
                created_at=row.created_at.isoformat() if row.created_at else "",
            )
            for row in notification_rows
        ]
    except Exception:
        db.session.rollback()
        logger.warning(
            "Driver transport-notification preview unavailable for user %s",
            _uid(),
            exc_info=True,
        )

    # Shared GEO renderer configuration is public/browser-safe (tile URL,
    # attribution and default centre only). It keeps the driver map on the
    # supported Leaflet renderer rather than the retired MapLibre prototype.
    from app.geo.config import load_geo_config
    from app.geo.map_renderer import build_public_map_config
    map_config = build_public_map_config(load_geo_config(current_app))

    return _json_or_template(
        template,
        map_config=map_config,
        driver_profile=profile,
        bookings=bookings,
        upcoming=upcoming,
        recent=recent,
        earnings=earnings,
        settlement_summary=settlement_summary,
        payout_schedule=payout_schedule,
        owned_vehicles=owned_vehicles,
        assigned_vehicle=assigned_vehicle,
        go_live=go_live,
        available_marketplace_vehicles=available_marketplace_vehicles,
        ping_interval_seconds=ping_interval,
        offers=offers,
        offer_count=offer_count,
        active_trip=active_trip,
        open_requests_count=open_requests_count,
        scheduled_routes=scheduled_routes,
        switchable_vehicles=switchable_vehicles,
        vehicle_history=vehicle_history,
        incidents=incidents,
        notifications=notifications,
        notification_unread=notification_unread,
    )



@transport_bp.post("/driver/earnings/owner-share-auto-debit")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_set_owner_share_auto_debit():
    """Record or revoke a driver's standing mandate for future cash-owner obligations."""
    from app.transport.models import DriverProfile
    from app.wallet.models.audit import AuditLogModel

    data = request.get_json(silent=True) if request.is_json else request.form
    raw_value = data.get("authorize") if data else None
    if isinstance(raw_value, bool):
        authorize = raw_value
    else:
        normalized_value = str(raw_value or "").strip().lower()
        if normalized_value not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
            return jsonify({
                "success": False,
                "error": "An explicit authorize=true or authorize=false choice is required.",
            }), 400
        authorize = normalized_value in {"1", "true", "yes", "on"}

    confirmation = data.get("confirm_auto_debit") if data else None
    if authorize and not (
        confirmation is True
        or str(confirmation or "").strip().lower() in {"1", "true", "yes", "on"}
    ):
        return jsonify({
            "success": False,
            "error": "Explicit confirmation of the automatic Wallet debit mandate is required.",
        }), 400

    profile = (
        DriverProfile.query.filter_by(
            user_id=int(current_user.id),
            is_deleted=False,
        )
        .with_for_update()
        .first()
    )
    if profile is None:
        return jsonify({
            "success": False,
            "error": "An active driver profile is required.",
        }), 403

    metadata = dict(profile.driver_metadata or {}) if isinstance(
        profile.driver_metadata, dict
    ) else {}
    previous = metadata.get("wallet_owner_share_auto_debit_authorized") is True
    now = datetime.now(timezone.utc)
    if authorize:
        metadata["wallet_owner_share_auto_debit_authorized"] = True
        metadata["wallet_owner_share_auto_debit_accepted_at"] = now.isoformat()
        metadata["wallet_owner_share_auto_debit_policy_version"] = (
            "transport-owner-share-wallet-debit-v1"
        )
    else:
        metadata["wallet_owner_share_auto_debit_authorized"] = False
        metadata["wallet_owner_share_auto_debit_revoked_at"] = now.isoformat()
    profile.driver_metadata = metadata
    db.session.add(profile)
    db.session.add(AuditLogModel(
        actor_id=int(current_user.id),
        action=(
            "transport_owner_share_wallet_auto_debit_authorized"
            if authorize else
            "transport_owner_share_wallet_auto_debit_revoked"
        ),
        description=(
            "Driver authorized automatic Wallet recovery of recorded vehicle-owner cash-share obligations for trips started after this consent."
            if authorize else
            "Driver revoked automatic Wallet recovery for trips started after this revocation; existing trip-start mandates remain unchanged."
        ),
        before_state={
            "wallet_owner_share_auto_debit_authorized": previous,
        },
        after_state={
            "wallet_owner_share_auto_debit_authorized": authorize,
            "policy_version": (
                "transport-owner-share-wallet-debit-v1" if authorize else None
            ),
            "effective_scope": "future_trip_start_snapshots_only",
        },
        request_id=f"transport-owner-share-auto-debit:{profile.id}:{int(now.timestamp())}",
    ))
    db.session.commit()

    if request.is_json:
        return jsonify({
            "success": True,
            "data": {
                "wallet_owner_share_auto_debit_authorized": authorize,
                "policy_version": (
                    "transport-owner-share-wallet-debit-v1" if authorize else None
                ),
                "effective_scope": "future_trip_start_snapshots_only",
            },
        }), 200
    flash(
        (
            "Automatic Wallet recovery is enabled for future revenue-share rides."
            if authorize else
            "Automatic Wallet recovery is disabled for future rides. Existing ride obligations remain payable."
        ),
        "success",
    )
    return redirect(url_for("transport.driver_dashboard") + "#earnings")


@transport_bp.post("/driver/earnings/cash-commission/<uuid:invoice_id>/pay")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_pay_cash_commission(invoice_id):
    """Pay the platform commission recorded against a driver's cash ride."""
    data = request.get_json(silent=True) if request.is_json else request.form
    pin = data.get("pin") if data else None
    if not isinstance(pin, str) or not pin.strip():
        flash("Enter your Wallet transaction PIN to pay the cash-ride commission.", "warning")
        return redirect(url_for("transport.driver_dashboard") + "#earnings")
    try:
        from app.wallet.services.marketplace_settlement_service import (
            MarketplaceSettlementError,
            MarketplaceSettlementService,
        )
        result = MarketplaceSettlementService.pay_cash_commission(
            invoice_id=invoice_id,
            driver_user_id=int(current_user.id),
            pin=pin,
        )
        flash(
            f"Cash-ride commission of {result['commission_paid']} {result.get('currency', '')} paid.",
            "success",
        )
    except MarketplaceSettlementError as exc:
        flash(str(exc), "warning")
    except Exception:
        db.session.rollback()
        logger.exception("Cash-ride commission payment failed for driver %s", _uid())
        flash("The commission payment could not be completed. No payment was confirmed.", "danger")
    return redirect(url_for("transport.driver_dashboard") + "#earnings")


@transport_bp.post("/driver/earnings/cash-owner-share/<uuid:invoice_id>/pay")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_pay_cash_vehicle_owner_share(invoice_id):
    """Remit the vehicle owner's recorded share from a cash-collected ride."""
    data = request.get_json(silent=True) if request.is_json else request.form
    pin = data.get("pin") if data else None
    if not isinstance(pin, str) or not pin.strip():
        flash("Enter your Wallet transaction PIN to remit the vehicle-owner share.", "warning")
        return redirect(url_for("transport.driver_dashboard") + "#earnings")
    try:
        from app.wallet.services.marketplace_settlement_service import (
            MarketplaceSettlementError,
            MarketplaceSettlementService,
        )
        result = MarketplaceSettlementService.pay_cash_vehicle_owner_share(
            invoice_id=invoice_id,
            driver_user_id=int(current_user.id),
            pin=pin,
        )
        if result.get("status") == "paid":
            flash(
                f"{result['owner_share_paid']} {result.get('currency', '')} was collected into Pamoja and credited to the vehicle owner's Wallet.",
                "success",
            )
        else:
            flash(
                f"{result['owner_share_paid']} {result.get('currency', '')} was collected into Transport escrow. The vehicle owner's Wallet credit is queued; you do not need to hand over cash or pay again.",
                "info",
            )
    except MarketplaceSettlementError as exc:
        flash(str(exc), "warning")
    except Exception:
        db.session.rollback()
        logger.exception("Cash vehicle-owner share remittance failed for driver %s", _uid())
        flash("The vehicle-owner share could not be transferred. No payment was confirmed.", "danger")
    return redirect(url_for("transport.driver_dashboard") + "#earnings")


@transport_admin_bp.post("/marketplace-settlements/<uuid:line_id>/release")
@module_enabled_required("transport")
@login_required
def admin_release_manual_marketplace_settlement(line_id):
    """Wallet Admin action to release a manually held Transport beneficiary amount."""
    from app.auth.policy import can_release_marketplace_settlements

    if not can_release_marketplace_settlements(current_user):
        return jsonify({
            "success": False,
            "code": "FORBIDDEN",
            "error": "Wallet Admin authorization is required to release marketplace settlements.",
        }), 403

    try:
        from app.wallet.services.marketplace_settlement_service import (
            MarketplaceSettlementError,
            MarketplaceSettlementService,
        )
        result = MarketplaceSettlementService.release_manual_settlement(
            line_id=line_id,
            actor_user_id=int(current_user.id),
        )
        return jsonify({"success": True, "data": result}), 200
    except MarketplaceSettlementError as exc:
        db.session.rollback()
        logger.warning(
            "Manual Transport marketplace release rejected for line %s: %s",
            line_id,
            exc,
        )
        return jsonify({
            "success": False,
            "error": "The manual beneficiary release could not be completed.",
        }), 409
    except Exception:
        db.session.rollback()
        logger.exception(
            "Manual Transport marketplace release failed for line %s",
            line_id,
        )
        return jsonify({
            "success": False,
            "error": "The manual beneficiary release could not be completed.",
        }), 503


# Driver demand overlay — aggregate booking requests, never live driver supply.
# Driver demand overlay — aggregate booking requests, never live driver supply.
@transport_bp.get("/api/driver/demand/cells")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_demand_cells():
    """Cookie-authenticated website adapter for the shared demand service."""
    from app.transport.services.driver_demand_service import get_driver_demand_cells

    profile = DriverProfile.query.filter_by(
        user_id=current_user.id,
        is_deleted=False,
    ).first()
    response = jsonify(get_driver_demand_cells(profile))
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    response.headers["Vary"] = "Cookie"
    return response


@transport_bp.route("/driver/dashboard/compare")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_compare():
    """Comparison page to test all 3 dashboard versions."""
    return _json_or_template(
        "transport/driver/dashboard_compare.html",
        driver_profile=profile,
        bookings=bookings,
        upcoming=upcoming,
        recent=recent,
        earnings=earnings,
        owned_vehicles=owned_vehicles,
        assigned_vehicle=assigned_vehicle,
        go_live=go_live,
        available_marketplace_vehicles=available_marketplace_vehicles,
        ping_interval_seconds=ping_interval,
        offers=offers,
        offer_count=offer_count,
        active_trip=active_trip,
    )


@transport_bp.route("/driver/dashboard/preview/1")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_preview_1():
    """Dashboard 1 Preview - Original."""
    import os
    DASHBOARD_PREVIEW_DIR = os.path.join(os.path.dirname(__file__), '..', 'dashboard_preview')
    from flask import send_from_directory
    return send_from_directory(DASHBOARD_PREVIEW_DIR, "dashboard_1_original.html")


@transport_bp.route("/driver/dashboard/preview/2")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_preview_2():
    """Dashboard 2 Preview - Map."""
    import os
    DASHBOARD_PREVIEW_DIR = os.path.join(os.path.dirname(__file__), '..', 'dashboard_preview')
    from flask import send_from_directory
    return send_from_directory(DASHBOARD_PREVIEW_DIR, "dashboard_2_map.html")


@transport_bp.route("/driver/dashboard/preview/3")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_preview_3():
    """Dashboard 3 Preview - Modern."""
    import os
    DASHBOARD_PREVIEW_DIR = os.path.join(os.path.dirname(__file__), '..', 'dashboard_preview')
    from flask import send_from_directory
    return send_from_directory(DASHBOARD_PREVIEW_DIR, "dashboard_3_modern.html")


@transport_bp.route("/driver/dashboard/preview")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_preview_index():
    """Dashboard Comparison Preview."""
    import os
    DASHBOARD_PREVIEW_DIR = os.path.join(os.path.dirname(__file__), '..', 'dashboard_preview')
    from flask import send_from_directory
    return send_from_directory(DASHBOARD_PREVIEW_DIR, "index.html")


@transport_bp.route("/driver/dashboard/1")
def driver_dashboard_v1():
    """DASHBOARD 1: Restored Working (original b84ffd8^ inline CSS/JS)."""
    return _json_or_template(
        "transport/driver/driver_dashboard_RESTORED_WORKING.html",
        driver_profile=profile,
        bookings=bookings,
        upcoming=upcoming,
        recent=recent,
        earnings=earnings,
        owned_vehicles=owned_vehicles,
        assigned_vehicle=assigned_vehicle,
        go_live=go_live,
        available_marketplace_vehicles=available_marketplace_vehicles,
        ping_interval_seconds=ping_interval,
        offers=offers,
        offer_count=offer_count,
        active_trip=active_trip,
    )


@transport_bp.route("/driver/dashboard/2")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_v2():
    """DASHBOARD 2: Final Working (map + bottom sheet, fixed nav)."""
    return _json_or_template(
        "transport/driver/driver_dashboard_FINAL_WORKING.html",
        driver_profile=profile,
        bookings=bookings,
        upcoming=upcoming,
        recent=recent,
        earnings=earnings,
        owned_vehicles=owned_vehicles,
        assigned_vehicle=assigned_vehicle,
        go_live=go_live,
        available_marketplace_vehicles=available_marketplace_vehicles,
        ping_interval_seconds=ping_interval,
        offers=offers,
        offer_count=offer_count,
        active_trip=active_trip,
    )


@transport_bp.route("/driver/dashboard/3")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def driver_dashboard_v3():
    """DASHBOARD 3: New Standalone (modern Uber-style, no base.html)."""
    # Determine which dashboard version to use based on system config
    from app.models.system_config import SystemConfig
    dashboard_version = SystemConfig.get('driver_dashboard_version', '3')  # '1', '2', or '3'
    template_map = {
        '1': 'transport/driver/driver_dashboard_RESTORED_WORKING.html',
        '2': 'transport/driver/driver_dashboard_FINAL_WORKING.html',
        '3': 'transport/driver/driver_dashboard_new.html',
    }
    template = template_map.get(dashboard_version, template_map['3'])

    return _json_or_template(
        template,
        driver_profile=profile,
        bookings=bookings,
        upcoming=upcoming,
        recent=recent,
        earnings=earnings,
        owned_vehicles=owned_vehicles,
        assigned_vehicle=assigned_vehicle,
        go_live=go_live,
        available_marketplace_vehicles=available_marketplace_vehicles,
        ping_interval_seconds=ping_interval,
        offers=offers,
        offer_count=offer_count,
        active_trip=active_trip,
        scheduled_routes=scheduled_routes,
        switchable_vehicles=switchable_vehicles,
        vehicle_history=vehicle_history,
        incidents=incidents,
    )


@transport_bp.route("/driver/dashboard")
@module_enabled_required("transport")
@login_required
@workspace_context_entry_required(ContextType.DRIVER)
def driver_dashboard_slash():
    """Alias of driver_dashboard.

    Legacy duplicate of the working `driver_dashboard` route. Its original
    body referenced `Trip`, `DriverAvailability`, and `Vehicle.driver_id`,
    none of which exist in the current transport model, so every request
    raised ImportError (500). Redirect to the canonical route instead.
    """
    return redirect(url_for("transport.driver_dashboard"))


@transport_bp.route("/vehicle-marketplace")
@module_enabled_required("transport")
@login_required
@active_context_required(ContextType.DRIVER)
def vehicle_marketplace():
    """Driver marketplace browse: active + public listings seeking drivers.

    Listing-backed (Part A): queries VehicleMarketplaceListing (not raw
    Vehicle). Only ACTIVE + public listings are shown; a user's own listings
    are excluded by the view builder's filter. Display-only — the request
    action is handled by the delegated JS calling the existing request-contract
    API (server-built data-url; no internal ids rendered, §12.1).
    """
    marketplace_vehicles = _marketplace_listing_views()
    return render_template(
        "transport/vehicle_marketplace.html",
        marketplace_vehicles=marketplace_vehicles,
    )


# =========================================================================
# Vehicles
# =========================================================================

@transport_bp.route("/vehicles")
@module_enabled_required("transport")
@login_required
def vehicles_index():
    """Vehicles index"""
    logger.info(f"Vehicles index accessed by user_id={_uid()}")
    return _json_or_template("transport/vehicles/index.html")


@transport_bp.route("/vehicles/new")
@module_enabled_required("transport")
@login_required
def vehicles_new():
    """New vehicle form"""
    return render_template("transport/vehicles/new.html")


@transport_bp.route("/register-vehicle", methods=["GET", "POST"])
@module_enabled_required("transport")
@login_required
@require_profile_completion
def register_vehicle():
    """Register a vehicle for transport service.

    Vehicle registration is deliberately separated from the driver go-live
    capability: an approved driver may register a vehicle BEFORE reaching the
    Tier-2 KYC threshold. The Tier-2 gate is enforced when the driver attempts
    to go online (``driver_go_live_kyc_qualified`` via ``can_go_live``), not
    here. A non-driver personal vehicle keeps the existing Tier-3 threshold.
    """
    svc = get_provider_service()
    driver = svc.get_driver_profile(current_user.id)

    # Driver-owned vehicles are a post-approval step. Do not send a pending
    # driver through KYC upgrade just to discover they are not approved yet.
    if driver:
        status = getattr(driver.compliance_status, "value", driver.compliance_status)
        if str(status).lower() != "approved":
            flash(
                "Your driver profile must be approved before you can register a vehicle.",
                "info",
            )
            return redirect(url_for("transport.driver_dashboard"))

    # Drivers may register vehicles regardless of KYC tier; the Tier-2 gate
    # applies to going online, not to vehicle ownership/registration.
    # Non-driver personal vehicles keep the Tier-3 threshold.
    required_tier = None if driver else 3

    if required_tier is not None:
        from app.auth.kyc_compliance import calculate_kyc_tier
        if calculate_kyc_tier(current_user.id)["tier"] < required_tier:
            session["kyc_redirect_url"] = request.url
            session["required_tier"] = required_tier
            flash(
                "Complete the required identity verification before registering this vehicle.",
                "warning",
            )
            return redirect(
                url_for(
                    "kyc.upgrade",
                    purpose=None,
                )
            )

    if request.method == "GET":
        return render_template(
            "transport/register_vehicle.html",
            vehicle_classes=["ECONOMY", "COMFORT", "PREMIUM", "LUXURY", "VAN", "BUS", "MINIBUS"]
        )

    try:
        from app.schemas.transport import VehicleRegistrationSchema
        data = VehicleRegistrationSchema().load(request.form)
    except ImportError:
        data = request.form.to_dict()
    except ValidationError as err:
        for error in err.messages.values():
            flash(error[0], "danger")
        return redirect(url_for("transport.register_vehicle"))

    try:
        # Vehicle ownership is independent of driver-workspace participation.
        # Approved drivers register against their DriverProfile; users without
        # a driver profile may register a personally owned vehicle directly.
        owner_type = "driver" if driver else "user"
        owner_id = driver.id if driver else current_user.id
        result = svc.register_vehicle(
            owner_type=owner_type,
            owner_id=owner_id,
            vehicle_data=data,
        )
        vehicle_id = result['data']['vehicle_id']
        logger.info(f"Vehicle registered: user_id={_uid()}, vehicle_id={vehicle_id}")
        flash("Vehicle registration submitted!", "success")
        return redirect(url_for("transport.vehicle_dashboard"))

    except Exception as e:
        db.session.rollback()
        logger.error(f"Vehicle registration error for user_id={_uid()}: {e}")
        flash(f"Registration error: {str(e)}", "danger")
        return redirect(url_for("transport.register_vehicle"))


@transport_bp.route("/vehicles/<int:id>")
@module_enabled_required("transport")
@login_required
def vehicles_show(id):
    """View vehicle details"""
    try:
        # Get vehicle model with ownership check
        vehicle_model = db.session.get(Vehicle, id)

        if not vehicle_model:
            if request.is_json:
                return jsonify({"status": "error", "message": "Vehicle not found"}), 404
            flash("Vehicle not found", "warning")
            return redirect(url_for("transport.vehicles_index"))

        # Check ownership (vehicle owner driver/organisation) or admin
        _require_vehicle_ownership(vehicle_model)

        # Get service representation
        vehicle = get_provider_service().get_vehicle(id)

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading vehicle {id} for user_id={_uid()}: {e}")
        vehicle = None

    if not vehicle:
        if request.is_json:
            return jsonify({"status": "error", "message": "Vehicle not found"}), 404
        flash("Vehicle not found", "warning")
        return redirect(url_for("transport.vehicles_index"))

    if _wants_json_response():
        return _json_or_template(
            "transport/vehicles/show.html",
            vehicle=_vehicle_json_representation(vehicle),
            id=id,
        )
    return _json_or_template("transport/vehicles/show.html", vehicle=vehicle, id=id)


@transport_bp.route("/vehicles/<int:id>/edit", methods=["GET", "POST"])
@module_enabled_required("transport")
@login_required
def vehicles_edit(id):
    """Edit an owned vehicle's editable specifications.

    The service owns validation/persistence and deliberately preserves
    ownership, moderation, availability, verification and assignment state.
    """
    logger.info(f"Vehicle edit {id} accessed by user_id={_uid()}")
    vehicle_model = db.session.get(Vehicle, id)
    if vehicle_model is None:
        abort(404)

    # Keep the authorization exception outside generic service error handling:
    # unauthorized users must receive 403, never a misleading redirect.
    _require_vehicle_ownership(vehicle_model)

    if request.method == "POST":
        try:
            get_provider_service().update_vehicle(id, request.form.to_dict())
        except ValidationError as exc:
            db.session.rollback()
            flash(f"Vehicle details were not saved: {exc}", "danger")
            return redirect(url_for("transport.vehicles_edit", id=id))
        except Exception as exc:
            db.session.rollback()
            logger.warning(
                "Vehicle edit failed for vehicle_id=%s user_id=%s: %s",
                id, _uid(), exc, exc_info=True,
            )
            flash("Vehicle details could not be saved. Please review the fields and try again.", "danger")
            return redirect(url_for("transport.vehicles_edit", id=id))

        flash("Vehicle details updated successfully.", "success")
        return redirect(url_for("transport.vehicles_show", id=id))

    vehicle = get_provider_service().get_vehicle(id)
    if not vehicle:
        abort(404)
    if _wants_json_response():
        return _json_or_template(
            "transport/vehicles/edit.html",
            vehicle=_vehicle_json_representation(vehicle),
            id=id,
        )
    return _json_or_template("transport/vehicles/edit.html", vehicle=vehicle, id=id)


@transport_bp.route("/vehicles/<int:id>/maintenance")
@module_enabled_required("transport")
@login_required
def vehicles_maintenance(id):
    """Vehicle maintenance records"""
    logger.info(f"Vehicle maintenance {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/vehicles/maintenance.html", id=id)


@transport_bp.route("/vehicles/<int:id>/location")
@module_enabled_required("transport")
@login_required
def vehicles_location(id):
    """Vehicle live location"""
    logger.info(f"Vehicle location {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/vehicles/location.html", id=id)


@transport_bp.route("/vehicle-dashboard")
@module_enabled_required("transport")
@login_required
@require_profile_completion
@require_kyc_tier(3)  # Tier 3 required to manage vehicles
def vehicle_dashboard():
    """Vehicle management dashboard"""
    try:
        vehicles = get_provider_service().get_user_vehicles(current_user.id)
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error loading vehicle dashboard for user_id={_uid()}: {e}")
        vehicles = []

    return _json_or_template("transport/vehicle_dashboard.html", vehicles=vehicles)


# =========================================================================
# Incidents
# =========================================================================

@transport_bp.route("/incidents")
@module_enabled_required("transport")
@login_required
def incidents_index():
    """Incidents index"""
    logger.info(f"Incidents index accessed by user_id={_uid()}")
    return _json_or_template("transport/incidents/index.html")


@transport_bp.route("/incidents/new")
@module_enabled_required("transport")
@login_required
def incidents_new():
    """New incident form"""
    return render_template("transport/incidents/new.html")


@transport_bp.route("/incidents/<int:id>")
@module_enabled_required("transport")
@login_required
def incidents_show(id):
    """View incident details"""
    logger.info(f"Incident {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/incidents/show.html", id=id)


@transport_bp.route("/incidents/<int:id>/investigate")
@module_enabled_required("transport")
@login_required
@role_required("admin")
def incidents_investigate(id):
    """Incident investigation panel - admin only"""
    logger.info(f"Incident investigation {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/incidents/investigate.html", id=id)


@transport_bp.route("/incidents/<int:id>/evidence")
@module_enabled_required("transport")
@login_required
def incidents_evidence(id):
    """Incident evidence files"""
    logger.info(f"Incident evidence {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/incidents/evidence.html", id=id)


# =========================================================================
# Organisations
# =========================================================================

@transport_bp.route("/organisations")
@module_enabled_required("transport")
@login_required
def organisations_index():
    """Organisations index"""
    logger.info(f"Organisations index accessed by user_id={_uid()}")
    return _json_or_template("transport/organisations/index.html")


@transport_bp.route("/organisations/new")
@module_enabled_required("transport")
@login_required
@role_required("admin")
def organisations_new():
    """New organisation form - admin only"""
    return render_template("transport/organisations/new.html")


@transport_bp.route("/organisations/<int:id>")
@module_enabled_required("transport")
@login_required
def organisations_show(id):
    """View organisation details"""
    logger.info(f"Organisation {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/organisations/show.html", id=id)


@transport_bp.route("/organisations/<int:id>/drivers")
@module_enabled_required("transport")
@login_required
def organisations_drivers(id):
    """Organisation drivers list"""
    logger.info(f"Organisation drivers {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/organisations/drivers.html", id=id)


@transport_bp.route("/organisations/<int:id>/vehicles")
@module_enabled_required("transport")
@login_required
def organisations_vehicles(id):
    """Organisation vehicles list"""
    logger.info(f"Organisation vehicles {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/organisations/vehicles.html", id=id)


# =========================================================================
# Transport Routes
# =========================================================================

@transport_bp.route("/routes")
@module_enabled_required("transport")
@login_required
def routes_index():
    """Routes index"""
    logger.info(f"Routes index accessed by user_id={_uid()}")
    return _json_or_template("transport/routes/index.html")


@transport_bp.route("/routes/new")
@module_enabled_required("transport")
@login_required
@role_required("admin")
def routes_new():
    """New route form - admin only"""
    return render_template("transport/routes/new.html")


@transport_bp.route("/routes/<int:id>")
@module_enabled_required("transport")
@login_required
def routes_show(id):
    """View route details"""
    logger.info(f"Route {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/routes/show.html", id=id)


@transport_bp.route("/routes/<int:id>/schedule")
@module_enabled_required("transport")
@login_required
def routes_schedule(id):
    """Route schedule"""
    logger.info(f"Route schedule {id} accessed by user_id={_uid()}")
    return _json_or_template("transport/routes/schedule.html", id=id)


# =========================================================================
# Analytics
# =========================================================================

@transport_bp.route("/analytics")
@module_enabled_required("transport")
@login_required
def analytics_index():
    """Analytics index"""
    logger.info(f"Analytics index accessed by user_id={_uid()}")
    # Provide default context to avoid template errors
    ctx = {
        "tab": "overview",
        "current_days": 30,
        "from_date": "",
        "to_date": "",
        "summary": {
            "total_bookings": 0,
            "completion_rate": 0,
            "avg_rating": "-",
            "total_revenue": "0",
            "on_time_rate": 0,
        },
        "chart_labels": [],
        "chart_bookings": [],
        "chart_revenue": [],
        "service_labels": [],
        "service_data": [],
        "chart_ontime": [],
        "top_drivers": [],
    }
    return _json_or_template("transport/analytics/index.html", **ctx)


@transport_bp.route("/analytics/revenue")
@module_enabled_required("transport")
@login_required
def analytics_revenue():
    """Revenue analytics"""
    logger.info(f"Analytics revenue accessed by user_id={_uid()}")
    return _json_or_template("transport/analytics/revenue.html")


@transport_bp.route("/analytics/performance")
@module_enabled_required("transport")
@login_required
def analytics_performance():
    """Performance analytics"""
    logger.info(f"Analytics performance accessed by user_id={_uid()}")
    return _json_or_template("transport/analytics/performance.html")


# =========================================================================
# Settings
# =========================================================================

@transport_bp.route("/settings")
@module_enabled_required("transport")
@login_required
@role_required("admin")
def settings_index():
    """Settings - admin only"""
    logger.info(f"Settings accessed by user_id={_uid()}")
    from app.transport.models import get_setting, init_transport_settings

    init_transport_settings()
    vehicle_verification_required = bool(
        get_setting("require_vehicle_verification_for_go_live", False)
    )
    return _json_or_template(
        "transport/settings/index.html",
        vehicle_verification_required=vehicle_verification_required,
    )


# =========================================================================
# Organisation Dashboard
# =========================================================================
@transport_bp.route("/organisation/dashboard", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("organisation_admin")
def organisation_dashboard():
    """
    Organisation's transport dashboard
    """
    try:
        org_id = getattr(current_user, 'organisation_id', None)
        if not org_id:
            flash("Organisation not found", "danger")
            return redirect(url_for("transport.home"))

        ctx = get_dashboard_service().get_organisation_dashboard_context(org_id)
        return render_template("transport/organisation/dashboard.html", **ctx)

    except Exception as e:
        db.session.rollback()
        logger.error(f"Organisation dashboard error: {e}", exc_info=True)
        flash("Unable to load dashboard", "danger")
        return redirect(url_for("transport.home"))



# -------------------------------------------------------------------------
# Admin - Bookings
# -------------------------------------------------------------------------

@transport_admin_bp.route("/bookings", methods=["GET"])
@module_enabled_required("transport")
@login_required
@transport_admin_required
def list_bookings():
    """View all bookings with pagination"""
    page, per_page = _paginate_args()
    try:
        bookings = get_booking_service().list_all_bookings(page=page, per_page=per_page)
        logger.info(f"Bookings list accessed by user_id={_uid()} page={page}")
        return _json_or_template(
            "transport/admin/bookings.html",
            bookings=bookings, page=page, per_page=per_page
        )
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error listing bookings for user_id={_uid()}: {e}", exc_info=True)
        flash("Unable to load bookings", "danger")
        return redirect(url_for("transport.home"))


@transport_admin_bp.route("/bookings/<int:booking_id>", methods=["GET"])
@module_enabled_required("transport")
@login_required
@transport_admin_required
def booking_detail(booking_id):
    """Admin-facing booking detail. Full data, admin actions, audit trail."""
    from app.transport.models import Booking, BookingPayment

    booking_model = db.session.get(Booking, booking_id)
    if not booking_model or booking_model.is_deleted:
        abort(404)

    try:
        booking = get_booking_service().get_booking(booking_id)
    except Exception as e:
        logger.error(f"Error loading booking {booking_id} for admin: {e}")
        booking = None

    if not booking:
        flash("Booking not found", "warning")
        return redirect(url_for("transport_admin.list_bookings"))

    # Full audit log (the model already accumulates it via booking_routes)
    audit_log = booking_model.audit_log or []

    # Payments
    payments = BookingPayment.query.filter_by(
        booking_id=booking_id, is_deleted=False
    ).order_by(BookingPayment.created_at.desc()).all()

    # Passenger list
    try:
        passenger_list = list(get_passenger_service().passengers_for_booking(booking_id))
    except Exception:
        passenger_list = []

    return render_template(
        "transport/admin/details.html",
        booking=booking,
        booking_model=booking_model,
        booking_id=booking_id,
        audit_log=audit_log,
        payments=payments,
        passengers=passenger_list,
        status_transitions=[s.value for s in BookingStatus],
    )


@transport_admin_bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@module_enabled_required("transport")
@login_required
@transport_admin_required
def cancel_booking(booking_id):
    """Cancel a booking as admin"""
    try:
        get_booking_service().cancel_booking(booking_id, user_id=current_user.id)
        logger.info(f"Booking {booking_id} cancelled by user_id={_uid()}")
        audit_log(action="booking_cancelled_admin", resource_type="booking",
                  resource_id=booking_id, user_id=current_user.id, details={"status": "cancelled"})
        flash(f"Booking {booking_id} cancelled successfully", "success")

    except NotFoundError as e:
        logger.warning(f"Cancel booking {booking_id} - not found - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except ServiceUnavailableError as e:
        logger.error(f"Service unavailable cancelling booking {booking_id} - user_id={_uid()}: {e}", exc_info=True)
        flash("Booking service unavailable", "danger")

    except ValidationError as e:
        logger.warning(f"Validation error cancelling booking {booking_id} - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except Exception as e:
        db.session.rollback()
        logger.error(f"Unexpected error cancelling booking {booking_id} - user_id={_uid()}: {e}", exc_info=True)
        flash("Unexpected error cancelling booking", "danger")

    return redirect(url_for("transport_admin.list_bookings"))


# -------------------------------------------------------------------------
# Admin - Drivers
# -------------------------------------------------------------------------

@transport_admin_bp.route("/drivers", methods=["GET"])
@module_enabled_required("transport")
@login_required
@require_permission("transport.driver_review")
def list_drivers():
    """Transport admin entry point to the canonical onboarding review queue."""
    values = {}
    for key in ("status", "compliance", "kyc", "page", "search", "sort"):
        value = request.args.get(key)
        if value not in (None, ""):
            values[key] = "pending_review" if key == "status" and value == "pending" else value
    return redirect(
        url_for("admin.moderator.transport_drivers", **values)
    )


@transport_admin_bp.route("/drivers/filter", methods=["GET"])
@module_enabled_required("transport")
@login_required
@require_permission("transport.driver_review")
def drivers_filter():
    """Compatibility filter entry point redirected to the scoped review queue."""
    values = {}
    status = request.args.get("status", "").strip().lower()
    if status:
        values["status"] = (
            "pending_review" if status in {"pending", "pending_review"} else status
        )
    online = request.args.get("online")
    if online not in (None, ""):
        values["online"] = online
    page = request.args.get("page")
    if page:
        values["page"] = page
    return redirect(url_for("admin.moderator.transport_drivers", **values))


@transport_admin_bp.route("/drivers/<int:driver_id>/approve", methods=["POST"])
@module_enabled_required("transport")
@login_required
@require_permission("transport.driver_review")
def approve_driver(driver_id):
    """Compatibility approval endpoint delegated to DriverReviewService."""
    from app.transport.services.driver_review_service import (
        DriverReviewAuthorizationError,
        DriverReviewService,
    )

    from app.transport.services.driver_review_service import DriverReviewService
    driver = DriverReviewService.scope_driver_query(
        DriverProfile.query.filter_by(is_deleted=False), current_user
    ).filter(DriverProfile.id == driver_id).first_or_404()
    try:
        result = DriverReviewService.act(
            driver_code=driver.driver_code,
            action="approve",
            actor=current_user,
        )
        flash(f"Driver {result['driver_code']} approved.", "success")
    except DriverReviewAuthorizationError:
        abort(403)
    except Exception as exc:
        db.session.rollback()
        logger.exception(
            "Legacy transport approval failed (driver_code=%s)",
            driver.driver_code,
        )
        flash(
            getattr(exc, "message", "Unable to approve this driver application."),
            "danger",
        )
    return redirect(url_for(
        "admin.moderator.view_transport_driver",
        driver_code=driver.driver_code,
    ))


@transport_admin_bp.route("/drivers/<int:driver_id>/reject", methods=["POST"])
@module_enabled_required("transport")
@login_required
@require_permission("transport.driver_review")
def reject_driver(driver_id):
    """Compatibility rejection endpoint delegated to DriverReviewService."""
    from app.transport.services.driver_review_service import (
        DriverReviewAuthorizationError,
        DriverReviewService,
    )

    from app.transport.services.driver_review_service import DriverReviewService
    driver = DriverReviewService.scope_driver_query(
        DriverProfile.query.filter_by(is_deleted=False), current_user
    ).filter(DriverProfile.id == driver_id).first_or_404()
    try:
        result = DriverReviewService.act(
            driver_code=driver.driver_code,
            action="reject",
            actor=current_user,
            reason=request.form.get("reason", ""),
        )
        flash(f"Driver {result['driver_code']} application rejected.", "warning")
    except DriverReviewAuthorizationError:
        abort(403)
    except Exception as exc:
        db.session.rollback()
        logger.exception(
            "Legacy transport rejection failed (driver_code=%s)",
            driver.driver_code,
        )
        flash(
            getattr(exc, "message", "Unable to reject this driver application."),
            "danger",
        )
    return redirect(url_for(
        "admin.moderator.view_transport_driver",
        driver_code=driver.driver_code,
    ))


@transport_admin_bp.route("/drivers/<string:driver_code>/detail", methods=["GET"])
@module_enabled_required("transport")
@login_required
def admin_driver_detail(driver_code):
    """Admin driver detail page resolved by the public driver code."""
    from flask import abort
    from app.auth.helpers import has_global_role

    can_operate_transport = has_global_role(
        current_user, "owner", "super_admin", "admin", "transport_admin"
    )
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
        OverrideAuthorizationError,
    )
    try:
        AdminOnlineOverrideService.authorize_actor(current_user)
        can_manage_override = True
    except OverrideAuthorizationError:
        can_manage_override = False
    # Wallet Admin may inspect Transport's driver payout policy, but policy
    # ownership remains with the platform's top-level authorities.
    can_view_payout_policy = has_global_role(current_user, "wallet_admin")
    can_manage_payout_policy = has_global_role(
        current_user, "super_admin", "owner"
    )
    if not (can_operate_transport or can_view_payout_policy or can_manage_override):
        abort(403)

    driver = DriverProfile.query.filter_by(
        driver_code=driver_code,
        is_deleted=False,
    ).first_or_404()
    if can_manage_override:
        try:
            AdminOnlineOverrideService._enforce_active_organisation(
                driver, current_user
            )
        except OverrideAuthorizationError:
            abort(403)

    meta = (
        driver.driver_metadata
        if isinstance(driver.driver_metadata, dict)
        else {}
    )
    raw_override_present = "admin_online_override" in meta
    raw_override = meta.get("admin_online_override")
    override_malformed = raw_override_present and (
        not isinstance(raw_override, dict)
        or "enabled" not in raw_override
        or not (
            raw_override.get("enabled") is True
            or raw_override.get("enabled") is False
        )
    )
    override = (
        dict(raw_override)
        if isinstance(raw_override, dict)
        else (
            {
                "enabled": "invalid",
                "reason": "Stored override metadata is malformed; revoke it before go-live.",
            }
            if raw_override_present else None
        )
    )
    from app.transport.services.admin_online_override_service import (
        AdminOnlineOverrideService,
    )
    override_active = AdminOnlineOverrideService.is_active(driver)
    # UI controls follow the grant-creation flag; expiry status follows the
    # effective strict-enforcement state, which can remain locked after flag-off.
    override_ttl_enabled = AdminOnlineOverrideService.ttl_management_available()
    override_ttl_enforcement_active = AdminOnlineOverrideService.ttl_enabled()
    override_ttl_policy_sealed = AdminOnlineOverrideService.ttl_enforcement_locked()
    override_expires_at = (
        override.get("expires_at") if isinstance(override, dict) else None
    )
    override_grantor_name = None
    if isinstance(override, dict) and override.get("by"):
        from app.identity.models.user import User
        try:
            grantor = db.session.get(User, int(override["by"]))
        except (TypeError, ValueError):
            grantor = None
        if grantor is not None:
            override_grantor_name = (
                getattr(grantor, "display_name", None)
                or getattr(grantor, "full_name", None)
                or "Authorized administrator"
            )
    override_remaining_seconds = None
    override_remaining_label = None
    override_expiry_eat_label = None
    override_expiry_utc_label = None
    if override_expires_at:
        try:
            remaining_expiry = datetime.fromisoformat(
                str(override_expires_at).replace("Z", "+00:00")
            )
            if remaining_expiry.tzinfo is not None and remaining_expiry.utcoffset() is not None:
                expiry_utc = remaining_expiry.astimezone(timezone.utc)
                from zoneinfo import ZoneInfo
                expiry_kampala = expiry_utc.astimezone(ZoneInfo("Africa/Kampala"))
                # Keep UTC as the audit/source-of-truth value while showing
                # the same instant in the administrator's operational timezone.
                override_expiry_eat_label = (
                    f"{expiry_kampala.day} "
                    f"{expiry_kampala.strftime('%B %Y, %H:%M')} EAT"
                )
                override_expiry_utc_label = expiry_utc.strftime(
                    "%Y-%m-%d %H:%M:%S UTC"
                )
                override_remaining_seconds = max(
                    0,
                    int((expiry_utc - datetime.now(timezone.utc)).total_seconds()),
                )
                remaining_minutes = override_remaining_seconds // 60
                remaining_days, remainder = divmod(remaining_minutes, 24 * 60)
                remaining_hours, remaining_mins = divmod(remainder, 60)
                override_remaining_label = (
                    f"{remaining_days}d {remaining_hours}h {remaining_mins}m"
                )
            else:
                override_remaining_label = "Invalid expiry"
        except (TypeError, ValueError):
            override_remaining_seconds = None
            override_remaining_label = "Invalid expiry"
    override_expiry_passed = False
    if isinstance(override, dict) and override.get("expires_at"):
        try:
            raw_expiry = datetime.fromisoformat(
                str(override["expires_at"]).replace("Z", "+00:00")
            )
            if raw_expiry.tzinfo is not None and raw_expiry.utcoffset() is not None:
                override_expiry_passed = datetime.now(timezone.utc) >= raw_expiry.astimezone(timezone.utc)
        except (TypeError, ValueError):
            override_expiry_passed = True
    override_status = (
        "revoked" if isinstance(override, dict) and override.get("revoked_at") else
        "invalid" if override_malformed else
        "expired" if (
            isinstance(override, dict)
            and (override.get("expired_at") or override_expiry_passed)
        ) else
        "active" if override_active else
        "transition" if (
            isinstance(override, dict)
            and override.get("enabled") is True
            and override.get("legacy_transition") is True
            and not override_ttl_enforcement_active
        ) else
        "legacy" if (
            isinstance(override, dict)
            and override.get("enabled") is True
            and not override_ttl_enforcement_active
        ) else
        "legacy" if isinstance(override, dict) and override.get("enabled") is True else
        "off"
    )

    payout_schedule = str(meta.get("payout_schedule") or "weekly").strip().lower()
    if payout_schedule not in {"instant", "daily", "weekly", "biweekly", "deferred"}:
        payout_schedule = "weekly"
    payout_policy = {
        "schedule": payout_schedule,
        "delay_days": meta.get("payout_delay_days"),
        "updated_at": meta.get("payout_policy_updated_at"),
        "updated_by": meta.get("payout_policy_updated_by"),
        "reason": meta.get("payout_policy_reason"),
    }

    return render_template(
        "transport/admin/driver_detail.html",
        driver=driver,
        override=override if isinstance(override, dict) else None,
        override_active=override_active,
        override_ttl_enabled=override_ttl_enabled,
        override_ttl_enforcement_active=override_ttl_enforcement_active,
        override_ttl_policy_sealed=override_ttl_policy_sealed,
        override_status=override_status,
        override_expires_at=override_expires_at,
        override_expiry_eat_label=override_expiry_eat_label,
        override_expiry_utc_label=override_expiry_utc_label,
        override_grantor_name=override_grantor_name,
        override_remaining_seconds=override_remaining_seconds,
        override_remaining_label=override_remaining_label,
        can_manage_override=can_manage_override,
        payout_policy=payout_policy,
        can_operate_transport=can_operate_transport,
        can_manage_payout_policy=can_manage_payout_policy,
    )


@transport_admin_bp.post("/drivers/<string:driver_code>/payout-policy")
@module_enabled_required("transport")
@login_required
def admin_update_driver_payout_policy(driver_code):
    """Owner/Super Admin-controlled Transport payout timing policy for future trips."""
    from flask import abort
    from app.auth.helpers import has_global_role
    if not has_global_role(current_user, "super_admin", "owner"):
        abort(403)

    driver = (
        DriverProfile.query.filter_by(
            driver_code=driver_code,
            is_deleted=False,
        )
        .with_for_update()
        .first_or_404()
    )
    data = request.get_json(silent=True) if request.is_json else request.form
    data = data or {}
    schedule = str(data.get("payout_schedule") or "").strip().lower()
    reason = str(data.get("reason") or "").strip()

    # Manual release remains unavailable until its dedicated finance release queue/API exists.
    allowed_schedules = {"instant", "daily", "weekly", "biweekly", "deferred"}
    if schedule not in allowed_schedules:
        flash("Choose a valid driver payout schedule.", "warning")
        return redirect(url_for("transport_admin.admin_driver_detail", driver_code=driver_code))
    if not reason or len(reason) > 300:
        flash("A reason of 1–300 characters is required for a payout policy change.", "warning")
        return redirect(url_for("transport_admin.admin_driver_detail", driver_code=driver_code))

    delay_days = None
    if schedule == "deferred":
        try:
            raw_delay = data.get("payout_delay_days")
            if isinstance(raw_delay, bool):
                raise ValueError("boolean is not a number of days")
            delay_days = int(raw_delay)
        except (TypeError, ValueError):
            delay_days = None
        if delay_days is None or delay_days < 1 or delay_days > 90:
            flash("Deferred payout must be between 1 and 90 days.", "warning")
            return redirect(url_for("transport_admin.admin_driver_detail", driver_code=driver_code))

    before_meta = (
        dict(driver.driver_metadata)
        if isinstance(driver.driver_metadata, dict)
        else {}
    )
    before = {
        "payout_schedule": before_meta.get("payout_schedule", "weekly"),
        "payout_delay_days": before_meta.get("payout_delay_days"),
    }
    now = datetime.now(timezone.utc)
    after = {
        "payout_schedule": schedule,
        "payout_delay_days": delay_days,
    }
    updated_meta = dict(before_meta)
    updated_meta.update(after)
    updated_meta.update({
        "payout_policy_updated_at": now.isoformat(),
        "payout_policy_updated_by": int(current_user.id),
        "payout_policy_reason": reason,
    })
    driver.driver_metadata = updated_meta

    from app.wallet.models.audit import AuditLogModel
    audit = AuditLogModel(
        actor_id=int(current_user.id),
        action="transport_driver_payout_policy_updated",
        description="Owner/Super Admin changed the payout schedule for future Transport trips.",
        before_state=before,
        after_state={
            **after,
            "effective_from": "trips_started_after_this_change",
            "reason": reason,
        },
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None,
        request_id=(
            request.headers.get("X-Request-ID")
            or request.headers.get("X-Correlation-ID")
            or f"transport-payout-policy:{driver.driver_code}:{now.isoformat()}"
        )[:100],
        audit_metadata={"driver_code": driver.driver_code},
    )
    db.session.add(audit)
    db.session.add(driver)
    db.session.commit()
    flash(
        "Payout policy saved. It applies to trips started after this change; existing trip snapshots are unchanged.",
        "success",
    )
    return redirect(url_for("transport_admin.admin_driver_detail", driver_code=driver_code))


# -------------------------------------------------------------------------
# Admin - Vehicles
# -------------------------------------------------------------------------

@transport_admin_bp.route("/vehicles", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def list_vehicles():
    """List all registered vehicles with pagination"""
    page, per_page = _paginate_args()
    try:
        vehicles = get_provider_service().list_vehicles(page=page, per_page=per_page)
        logger.info(f"Vehicles list accessed by user_id={_uid()} page={page}")
        return _json_or_template(
            "transport/admin/vehicles.html",
            vehicles=vehicles, page=page, per_page=per_page
        )
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error listing vehicles for user_id={_uid()}: {e}", exc_info=True)
        flash("Unable to load vehicles", "danger")
        return redirect(url_for("transport.home"))


@transport_admin_bp.route("/vehicles/<string:vehicle_ref>/detail", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def admin_vehicle_detail(vehicle_ref):
    """Read-only vehicle detail page using an opaque QR reference.

    Older records without a QR hash remain reachable through their unique
    licence plate. Internal database IDs are never accepted as references.
    """
    vehicle = Vehicle.query.filter_by(
        qr_code_hash=vehicle_ref,
        is_deleted=False,
    ).first()

    if vehicle is None:
        vehicle = Vehicle.query.filter_by(
            license_plate=vehicle_ref,
            is_deleted=False,
        ).first_or_404()

    return render_template(
        "transport/admin/vehicle_detail.html",
        vehicle=vehicle,
    )


@transport_admin_bp.route("/vehicles/<int:vehicle_id>/approve", methods=["POST"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def approve_vehicle(vehicle_id):
    """Approve vehicle registration"""
    try:
        get_provider_service().update_vehicle_status(vehicle_id, "approved")
        logger.info(f"Vehicle {vehicle_id} approved by user_id={_uid()}")
        audit_log(action="vehicle_approved", resource_type="vehicle",
                  resource_id=vehicle_id, user_id=current_user.id, details={"status": "approved"})
        flash(f"Vehicle {vehicle_id} approved", "success")

    except NotFoundError as e:
        logger.warning(f"Approve vehicle {vehicle_id} - not found - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except ValidationError as e:
        logger.warning(f"Validation error approving vehicle {vehicle_id} - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error approving vehicle {vehicle_id} - user_id={_uid()}: {e}", exc_info=True)
        flash("Unable to approve vehicle", "danger")

    return redirect(url_for("transport_admin.list_vehicles"))


@transport_admin_bp.route("/vehicles/<int:vehicle_id>/reject", methods=["POST"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def reject_vehicle(vehicle_id):
    """Reject vehicle registration"""
    try:
        get_provider_service().update_vehicle_status(vehicle_id, "rejected")
        logger.info(f"Vehicle {vehicle_id} rejected by user_id={_uid()}")
        audit_log(action="vehicle_rejected", resource_type="vehicle",
                  resource_id=vehicle_id, user_id=current_user.id, details={"status": "rejected"})
        flash(f"Vehicle {vehicle_id} rejected", "warning")

    except NotFoundError as e:
        logger.warning(f"Reject vehicle {vehicle_id} - not found - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except ValidationError as e:
        logger.warning(f"Validation error rejecting vehicle {vehicle_id} - user_id={_uid()}: {e}")
        flash(str(e), "danger")

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error rejecting vehicle {vehicle_id} - user_id={_uid()}: {e}", exc_info=True)
        flash("Unable to reject vehicle", "danger")

    return redirect(url_for("transport_admin.list_vehicles"))


# -------------------------------------------------------------------------
# Admin - Routes
# -------------------------------------------------------------------------

@transport_admin_bp.route("/routes", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def admin_routes():
    """Admin view of all scheduled routes"""
    page, per_page = _paginate_args()
    logger.info(f"Admin routes list accessed by user_id={_uid()}")
    return _json_or_template("transport/routes/index.html", page=page, per_page=per_page)


# -------------------------------------------------------------------------
# Admin - Incidents
# -------------------------------------------------------------------------

@transport_admin_bp.route("/incidents", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def admin_incidents():
    """Admin view of all incidents"""
    page, per_page = _paginate_args()
    logger.info(f"Admin incidents list accessed by user_id={_uid()}")
    return _json_or_template("transport/incidents/index.html", page=page, per_page=per_page)


# -------------------------------------------------------------------------
# Admin - Settings
# -------------------------------------------------------------------------

@transport_admin_bp.route("/settings", methods=["GET", "POST"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def admin_settings():
    """Admin transport settings"""
    logger.info(f"Admin settings accessed by user_id={_uid()}")
    from app.transport.models import get_setting, init_transport_settings

    init_transport_settings()
    vehicle_verification_required = bool(
        get_setting("require_vehicle_verification_for_go_live", False)
    )
    return _json_or_template(
        "transport/settings/index.html",
        vehicle_verification_required=vehicle_verification_required,
    )


# -------------------------------------------------------------------------
# Admin - Reports
# -------------------------------------------------------------------------

@transport_admin_bp.route("/reports/bookings", methods=["GET"])
@module_enabled_required("transport")
@login_required
@role_required("admin")
def bookings_report():
    """Generate booking reports"""
    try:
        report_data = get_booking_service().generate_booking_report()
        logger.info(f"Booking report generated by user_id={_uid()}")
        return _json_or_template("transport/admin/reports/bookings.html", report=report_data)

    except ServiceUnavailableError as e:
        logger.error(f"Service unavailable generating report - user_id={_uid()}: {e}", exc_info=True)
        flash("Reporting service temporarily unavailable", "danger")
        return redirect(url_for("transport_admin.admin_dashboard"))

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error generating booking report - user_id={_uid()}: {e}", exc_info=True)
        flash("Unable to generate report", "danger")
        return redirect(url_for("transport_admin.admin_dashboard"))


# -------------------------------------------------------------------------
# Transport Admin Dashboard - THE ONE SUPER ADMIN CLICKS
# -------------------------------------------------------------------------
@transport_admin_bp.route("/dashboard", methods=["GET"])
@module_enabled_required("transport")
@login_required
def dashboard():
    """Transport Admin Dashboard - accessible by admins and super admins"""
    try:
        from datetime import datetime, timezone

        # Check if user has either admin or super_admin role
        if not (current_user.has_global_role('admin') or current_user.is_super_admin()):
            logger.warning(f"Access denied to transport admin dashboard for user_id={_uid()}")
            flash("Access denied. Admin privileges required.", "danger")
            return redirect(url_for("transport.home"))

        # Base template requirements (for transport/base.html)
        ctx = {
            # Navigation badges
            'pending_bookings_count': 0,
            'open_incidents_count': 0,
            'unread_notifications': 0,

            # Basic info
            'module_enabled': check_module_enabled('transport'),
            'now': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M'),

            # Admin dashboard stats (with defaults)
            'total_bookings': 0,
            'pending_drivers': 0,
            'pending_vehicles': 0,
            'today_bookings': 0,
            'today_revenue': 0,
            'pending_bookings': 0,
            'confirmed_bookings': 0,
            'completed_bookings': 0,
            'cancelled_bookings': 0,
            'active_bookings': 0,
            'active_drivers': 0,
            'available_vehicles': 0,
            'active_ride_requests': 0,
            'unsuccessful_searches_24h': 0,
            'completed_unpaid_trips': 0,
            'pending_payment_records': 0,
            'recent_bookings': []
        }

        # Try to get real data from services
        try:
            ctx['total_bookings'] = get_booking_service().count_bookings()
            ctx['pending_drivers'] = get_provider_service().count_pending_drivers()
            ctx['pending_vehicles'] = get_provider_service().count_pending_vehicles()

            # Today's stats
            today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            try:
                ctx['today_bookings'] = get_booking_service().count_bookings_since(today_start)
            except AttributeError:
                ctx['today_bookings'] = 0

            # Recent bookings
            ctx['recent_bookings'] = get_booking_service().get_recent_bookings(limit=5)

            # Status breakdown
            ctx['pending_bookings'] = get_booking_service().count_bookings_by_status('pending_payment')
            ctx['confirmed_bookings'] = get_booking_service().count_bookings_by_status('confirmed')
            ctx['completed_bookings'] = get_booking_service().count_bookings_by_status('completed')
            ctx['cancelled_bookings'] = get_booking_service().count_bookings_by_status('cancelled')

            # Derived stats
            ctx['active_bookings'] = ctx['confirmed_bookings']
            ctx['pending_bookings_count'] = ctx['pending_bookings']  # For badge
            ctx['active_drivers'] = get_provider_service().count_active_drivers()
            ctx['available_vehicles'] = get_provider_service().count_available_vehicles()

            # Request-first dispatch and pay-at-completion operational queues.
            # These are read-only aggregates; no admin dashboard GET writes
            # request, booking, assignment, or payment state.
            from app.transport.models import RideRequest, SearchCycle, BookingPayment
            ctx['active_ride_requests'] = (
                SearchCycle.query.join(
                    RideRequest, RideRequest.id == SearchCycle.ride_request_id
                ).filter(
                    RideRequest.is_deleted == False,
                    RideRequest.status == "searching",
                    SearchCycle.is_deleted == False,
                    SearchCycle.status == "searching",
                ).count()
            )
            ctx['unsuccessful_searches_24h'] = SearchCycle.query.filter(
                SearchCycle.is_deleted == False,
                SearchCycle.status == "expired",
                SearchCycle.terminal_reason.in_(["no_supply", "all_rejected"]),
                SearchCycle.completed_at >= datetime.now(timezone.utc) - timedelta(hours=24),
            ).count()
            ctx['completed_unpaid_trips'] = Booking.query.filter(
                Booking.is_deleted == False,
                Booking.status == BookingStatus.COMPLETED,
                Booking.payment_status == PaymentStatus.PENDING,
            ).count()
            ctx['pending_payment_records'] = BookingPayment.query.filter(
                BookingPayment.is_deleted == False,
                BookingPayment.payment_status == PaymentStatus.PENDING,
            ).count()

        except AttributeError as e:
            logger.warning(f"Some stats methods not available: {e}")
            # Keep defaults, template has |default filters

        logger.info(f"Transport admin dashboard loaded for user_id={_uid()}")
        return render_template("transport/admin/dashboard.html", **ctx)

    except Exception as e:
        db.session.rollback()
        logger.error(f"Transport admin dashboard error: {e}", exc_info=True)
        flash("Unable to load dashboard. Please try again.", "danger")
        return redirect(url_for("transport_admin.dashboard"))


# ============================================================================
# MODERATOR ROUTES
# ============================================================================

@transport_bp.route("/moderate")
@login_required
@require_moderator
def moderate():
    """Legacy transport moderator queue — retired onto the canonical
    admin moderator surface (BL-17/18). Preserved as a guarded redirect
    so saved links keep working."""
    return redirect(url_for('admin.moderator.transport_moderation'))


@transport_bp.route("/moderate/booking/<int:id>")
@login_required
@require_moderator
def moderate_booking(id):
    """Legacy booking review page — redirects to the canonical view."""
    Booking.query.get_or_404(id)
    return redirect(
        url_for('admin.moderator.view_transport_booking', booking_id=id)
    )


@transport_bp.route("/moderate/vehicle/<int:id>")
@login_required
@require_moderator
def moderate_vehicle(id):
    """Legacy vehicle review page — redirects to the canonical view."""
    Vehicle.query.get_or_404(id)
    return redirect(
        url_for('admin.moderator.view_transport_vehicle', vehicle_id=id)
    )


@transport_bp.route("/moderate/driver/<int:id>")
@login_required
@require_permission("transport.driver_review")
@module_enabled_required("transport")
def moderate_driver(id):
    """Legacy integer-ID review URL — redirect to the public driver-code route."""
    from app.transport.services.driver_review_service import DriverReviewService

    driver = DriverReviewService.scope_driver_query(
        DriverProfile.query.filter_by(is_deleted=False), current_user
    ).filter(DriverProfile.id == id).first_or_404()
    return redirect(
        url_for(
            'admin.moderator.view_transport_driver',
            driver_code=driver.driver_code,
        )
    )


@transport_bp.route("/moderate/<entity_type>/<int:id>/<action>", methods=['POST'])
@login_required
@module_enabled_required("transport")
def moderate_action(entity_type, id, action):
    """Legacy moderation action endpoint delegated to the canonical handler.

    Driver review uses its dedicated capability; vehicle and booking moderation
    retain the historical moderator gate.
    """
    if entity_type == "driver":
        from app.auth.policy import can

        if not can(current_user, "transport.driver_review"):
            abort(403)
    else:
        require_moderator(lambda: None)()

    from app.admin.moderator.routes import (
        transport_moderate_action as canonical_moderate_action,
    )

    return canonical_moderate_action(entity_type, entity_id=id, action=action)

