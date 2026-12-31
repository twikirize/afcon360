"""
Transport Admin Routes for AFCON360 - Production Ready.
All decorators imported from app.auth.decorators.
"""

from datetime import datetime, timedelta, timezone
import logging
from flask import (
    render_template, redirect, url_for, abort,
    current_app, request, flash, jsonify
)
from flask_login import login_required, current_user

from app.admin import admin_bp
from app.extensions import db
from app.auth.decorators import (
    admin_required,
    require_permission,
    require_fresh_user
)
from app.auth.context import ContextType, active_context_or_platform_required
from app.transport.decorator import module_enabled_required

# Setup logging
logger = logging.getLogger(__name__)


# -----------------------------
# Transport Admin Dashboard
# -----------------------------
@admin_bp.route("/transport-admin", endpoint="transport_admin_dashboard")
@login_required
@require_permission("transport.view")
@active_context_or_platform_required(ContextType.PLATFORM)
def transport_admin_dashboard():
    """Canonical Platform Transport Admin entry point and Overview.

    Authorization is ``transport.view`` (Phase D0/D2). All Overview data comes
    from the existing
    :class:`app.transport.services.dashboard_service.DashboardService`; no
    business calculations live in the route (Phase D3-A).

    Failure behaviour is deterministic: if the dashboard service cannot build a
    context the request fails with a 500 instead of hiding the fault behind a
    redirect to the same endpoint (the legacy ``/transport/admin/dashboard``
    self-redirect defect).
    """
    try:
        from app.transport.services.dashboard_service import get_dashboard_service

        context = get_dashboard_service().get_admin_dashboard_context()
        context.pop("module_enabled", None)
    except Exception:
        db.session.rollback()
        logger.exception("Transport Admin overview failed to build its context")
        abort(500)

    try:
        from app.auth.policy import can
        from app.transport.models import get_setting

        context["vehicle_verification_required"] = bool(
            get_setting("require_vehicle_verification_for_go_live", False)
        )
        context["can_manage_transport_settings"] = bool(
            can(current_user, "transport.settings")
        )
    except Exception:
        logger.exception("Transport Admin settings summary failed to build")
        context["vehicle_verification_required"] = False
        context["can_manage_transport_settings"] = False

    return render_template("admin/transport_admin_dashboard.html", **context)


# -----------------------------
# Request + payment operational queues
# -----------------------------
@admin_bp.route(
    "/transport-admin/operations",
    endpoint="transport_admin_operations",
)
@login_required
@require_permission("transport.view")
@active_context_or_platform_required(ContextType.PLATFORM)
def transport_admin_operations():
    """Read-only operational queues for request matching and payment follow-up."""
    try:
        from sqlalchemy import and_, func
        from sqlalchemy.orm import joinedload, selectinload
        from app.transport.models import (
            Booking, BookingPayment, BookingStatus, PaymentStatus,
            RideRequest, SearchCycle,
        )

        now = datetime.now(timezone.utc)
        latest_cycle = (
            db.session.query(
                SearchCycle.ride_request_id.label("request_id"),
                func.max(SearchCycle.cycle_number).label("cycle_number"),
            )
            .filter(SearchCycle.is_deleted.is_(False))
            .group_by(SearchCycle.ride_request_id)
            .subquery()
        )

        def latest_cycle_rows(*conditions, limit=50):
            query = (
                db.session.query(RideRequest, SearchCycle)
                .outerjoin(
                    latest_cycle,
                    latest_cycle.c.request_id == RideRequest.id,
                )
                .outerjoin(
                    SearchCycle,
                    and_(
                        SearchCycle.ride_request_id == RideRequest.id,
                        SearchCycle.cycle_number == latest_cycle.c.cycle_number,
                        SearchCycle.is_deleted.is_(False),
                    ),
                )
                .filter(RideRequest.is_deleted.is_(False))
            )
            for condition in conditions:
                query = query.filter(condition)
            return query.order_by(RideRequest.created_at.desc()).limit(limit).all()

        active_request_count = (
            db.session.query(func.count(func.distinct(RideRequest.id)))
            .join(
                SearchCycle,
                SearchCycle.ride_request_id == RideRequest.id,
            )
            .filter(
                RideRequest.is_deleted.is_(False),
                RideRequest.status == "searching",
                SearchCycle.is_deleted.is_(False),
                SearchCycle.status == "searching",
            )
            .scalar() or 0
        )
        active_request_rows = latest_cycle_rows(
            RideRequest.status == "searching",
            SearchCycle.status == "searching",
        )
        # Keep every unsuccessful cycle from the last 24 hours, including
        # requests the rider subsequently retried. This lets operations see
        # repeated failures rather than silently hiding earlier cycle history.
        failed_request_rows = (
            db.session.query(RideRequest, SearchCycle)
            .join(SearchCycle, SearchCycle.ride_request_id == RideRequest.id)
            .filter(
                RideRequest.is_deleted.is_(False),
                SearchCycle.is_deleted.is_(False),
                SearchCycle.status == "expired",
                SearchCycle.terminal_reason.in_(("no_supply", "all_rejected")),
                SearchCycle.completed_at >= now - timedelta(hours=24),
            )
            .order_by(SearchCycle.completed_at.desc())
            .limit(50)
            .all()
        )
        failed_search_count = (
            db.session.query(func.count(SearchCycle.id))
            .join(RideRequest, RideRequest.id == SearchCycle.ride_request_id)
            .filter(
                RideRequest.is_deleted.is_(False),
                SearchCycle.is_deleted.is_(False),
                SearchCycle.status == "expired",
                SearchCycle.terminal_reason.in_(("no_supply", "all_rejected")),
                SearchCycle.completed_at >= now - timedelta(hours=24),
            )
            .scalar() or 0
        )
        pending_payment_query = (
            BookingPayment.query
            .join(Booking, Booking.id == BookingPayment.booking_id)
            .filter(
                BookingPayment.is_deleted.is_(False),
                BookingPayment.payment_status == PaymentStatus.PENDING,
                Booking.is_deleted.is_(False),
            )
        )
        pending_payment_count = pending_payment_query.count()

        # A separate oldest-first queue prevents active-trip payment rows
        # from burying completed trips that need actual settlement follow-up.
        completed_unpaid_query = Booking.query.filter(
            Booking.is_deleted.is_(False),
            Booking.status == BookingStatus.COMPLETED,
            Booking.payment_status == PaymentStatus.PENDING,
        )
        completed_unpaid_count = completed_unpaid_query.count()
        completed_unpaid_bookings = (
            completed_unpaid_query
            .options(selectinload(Booking.payments))
            .order_by(Booking.completed_at.asc(), Booking.id.asc())
            .limit(100)
            .all()
        )
        # One row per trip. A missing payment index row remains visible as a
        # reconciliation exception instead of disappearing from the queue.
        completed_unpaid_records = []
        for booking in completed_unpaid_bookings:
            pending_rows = [
                payment for payment in booking.payments
                if not payment.is_deleted
                and payment.payment_status == PaymentStatus.PENDING
            ]
            # The sequence-backed payment id is monotonic and avoids
            # comparing potentially mixed naive/aware legacy timestamps.
            latest_pending = max(
                pending_rows,
                key=lambda payment: int(payment.id or 0),
                default=None,
            )
            completed_unpaid_records.append((booking, latest_pending))

        pending_payment_records = (
            pending_payment_query
            .options(joinedload(BookingPayment.booking))
            .order_by(BookingPayment.created_at.desc())
            .limit(100)
            .all()
        )

        return render_template(
            "admin/transport_admin_operations.html",
            active_request_rows=active_request_rows,
            active_request_count=active_request_count,
            failed_request_rows=failed_request_rows,
            failed_search_count=failed_search_count,
            pending_payment_records=pending_payment_records,
            pending_payment_count=pending_payment_count,
            completed_unpaid_records=completed_unpaid_records,
            completed_unpaid_count=completed_unpaid_count,
            now=now,
            selected_section=request.args.get("section", "requests"),
        )
    except Exception:
        db.session.rollback()
        logger.exception("Transport Admin operations queue failed to load")
        abort(500)


# -----------------------------
# Vehicle Management Routes
# -----------------------------
@admin_bp.route("/transport-admin/vehicles", endpoint="transport_admin_vehicles")
@login_required
@require_permission("transport.view")
@active_context_or_platform_required(ContextType.PLATFORM)
def transport_admin_vehicles():
    """List and manage all vehicles."""
    try:
        from app.transport.models import Vehicle
        
        page = request.args.get('page', 1, type=int)
        status = request.args.get('status', 'all')
        
        query = Vehicle.query.filter_by(is_deleted=False)
        
        if status != 'all':
            query = query.filter_by(status=status)
        
        vehicles = query.order_by(Vehicle.created_at.desc()).paginate(
            page=page, per_page=20, error_out=False
        )
        
        return render_template(
            "admin/transport_admin/vehicles.html",
            vehicles=vehicles,
            current_status=status
        )
    except Exception as e:
        logger.error(f"Error loading vehicles: {e}")
        flash("Error loading vehicles.", "danger")
        return redirect(url_for('admin.transport_admin_dashboard'))


@admin_bp.route("/transport-admin/vehicles/create", endpoint="transport_admin_create_vehicle", methods=['GET', 'POST'])
@login_required
@require_permission("transport.manage")
def transport_admin_create_vehicle():
    """Create new vehicle."""
    try:
        if request.method == 'POST':
            from app.transport.models import Vehicle
            from app.transport.services.provider_service import get_provider_service
            
            # Process vehicle creation
            vehicle_data = {
                'make': request.form.get('make'),
                'model': request.form.get('model'),
                'year': request.form.get('year', type=int),
                'license_plate': request.form.get('license_plate'),
                'vehicle_type': request.form.get('vehicle_type'),
                'capacity': request.form.get('capacity', type=int),
                'owner_id': request.form.get('owner_id', type=int),
                'created_by': current_user.id
            }
            
            provider_service = get_provider_service()
            vehicle = provider_service.create_vehicle(vehicle_data)
            if vehicle:
                flash("Vehicle created successfully.", "success")
                return redirect(url_for('admin.transport_admin_vehicles'))
            else:
                flash("Error creating vehicle.", "danger")
        
        return render_template("admin/transport_admin/create_vehicle.html")
    except Exception as e:
        logger.error(f"Error creating vehicle: {e}")
        flash("Error creating vehicle.", "danger")
        return redirect(url_for('admin.transport_admin_vehicles'))


@admin_bp.route("/transport-admin/vehicles/<int:vehicle_id>/edit", endpoint="transport_admin_edit_vehicle", methods=['GET', 'POST'])
@login_required
@require_permission("transport.manage")
def transport_admin_edit_vehicle(vehicle_id):
    """Edit existing vehicle."""
    try:
        from app.transport.models import Vehicle
        from app.transport.services.provider_service import get_provider_service
        
        vehicle = Vehicle.query.get_or_404(vehicle_id)
        
        if request.method == 'POST':
            # Process vehicle update
            vehicle_data = {
                'make': request.form.get('make'),
                'model': request.form.get('model'),
                'year': request.form.get('year', type=int),
                'license_plate': request.form.get('license_plate'),
                'vehicle_type': request.form.get('vehicle_type'),
                'capacity': request.form.get('capacity', type=int),
                'status': request.form.get('status')
            }
            
            provider_service = get_provider_service()
            if provider_service.update_vehicle(vehicle_id, vehicle_data):
                flash("Vehicle updated successfully.", "success")
                return redirect(url_for('admin.transport_admin_vehicles'))
            else:
                flash("Error updating vehicle.", "danger")
        
        return render_template("admin/transport_admin/edit_vehicle.html", vehicle=vehicle)
    except Exception as e:
        logger.error(f"Error editing vehicle: {e}")
        flash("Error editing vehicle.", "danger")
        return redirect(url_for('admin.transport_admin_vehicles'))


@admin_bp.route("/transport-admin/vehicles/<int:vehicle_id>/delete", endpoint="transport_admin_delete_vehicle", methods=['POST'])
@login_required
@require_permission("transport.manage")
@require_fresh_user
def transport_admin_delete_vehicle(vehicle_id):
    """Delete vehicle."""
    try:
        from app.transport.models import Vehicle
        from app.transport.services.provider_service import get_provider_service
        
        vehicle = Vehicle.query.get_or_404(vehicle_id)
        
        provider_service = get_provider_service()
        if provider_service.delete_vehicle(vehicle_id):
            flash(f"Vehicle '{vehicle.make} {vehicle.model}' deleted successfully.", "warning")
        else:
            flash("Error deleting vehicle.", "danger")
        
        return redirect(url_for('admin.transport_admin_vehicles'))
    except Exception as e:
        logger.error(f"Error deleting vehicle: {e}")
        flash("Error deleting vehicle.", "danger")
        return redirect(url_for('admin.transport_admin_vehicles'))


# -----------------------------
# Driver Management Routes
# -----------------------------
@admin_bp.route("/transport-admin/drivers", endpoint="transport_admin_drivers")
@login_required
@require_permission("transport.driver_review")
@module_enabled_required("transport")
def transport_admin_drivers():
    """Compatibility entry point for the canonical Transport review queue."""
    values = {}
    for key in ("status", "compliance", "kyc", "page", "search", "sort"):
        value = request.args.get(key)
        if value not in (None, ""):
            values[key] = value
    return redirect(url_for("admin.moderator.transport_drivers", **values))


@admin_bp.route(
    "/transport-admin/drivers/<int:driver_id>/verify",
    endpoint="transport_admin_verify_driver",
    methods=["POST"],
)
@login_required
@require_permission("transport.driver_review")
@module_enabled_required("transport")
def transport_admin_verify_driver(driver_id):
    """Legacy verify endpoint delegated to the single driver review service."""
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import (
        DriverReviewAuthorizationError,
        DriverReviewService,
    )

    driver = DriverReviewService.scope_driver_query(
        DriverProfile.query.filter_by(is_deleted=False), current_user
    ).filter(DriverProfile.id == driver_id).first_or_404()
    try:
        result = DriverReviewService.act(
            driver_code=driver.driver_code,
            action="approve",
            actor=current_user,
        )
        flash(
            f"Driver {result['driver_code']} approved for Transport onboarding.",
            "success",
        )
    except DriverReviewAuthorizationError:
        abort(403)
    except Exception as exc:
        db.session.rollback()
        logger.exception(
            "Legacy driver verify delegate failed (driver_code=%s)",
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


@admin_bp.route(
    "/transport-admin/drivers/<int:driver_id>/reject",
    endpoint="transport_admin_reject_driver",
    methods=["POST"],
)
@login_required
@require_permission("transport.driver_review")
@module_enabled_required("transport")
def transport_admin_reject_driver(driver_id):
    """Legacy reject endpoint delegated to the single driver review service."""
    from app.transport.models import DriverProfile
    from app.transport.services.driver_review_service import (
        DriverReviewAuthorizationError,
        DriverReviewService,
    )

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
        flash(
            f"Driver {result['driver_code']} application rejected.",
            "warning",
        )
    except DriverReviewAuthorizationError:
        abort(403)
    except Exception as exc:
        db.session.rollback()
        logger.exception(
            "Legacy driver reject delegate failed (driver_code=%s)",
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


# -----------------------------
# Booking Management
# -----------------------------
@admin_bp.route("/transport-admin/bookings", endpoint="transport_admin_bookings")
@login_required
@require_permission("transport.view")
def transport_admin_bookings():
    """Manage transport bookings."""
    try:
        from app.transport.models import Booking
        
        page = request.args.get('page', 1, type=int)
        status = request.args.get('status', 'all')
        
        query = Booking.query.filter_by(is_deleted=False)
        
        if status != 'all':
            query = query.filter_by(status=status)
        
        bookings = query.order_by(
            Booking.created_at.desc()
        ).paginate(page=page, per_page=20, error_out=False)
        
        return render_template(
            "admin/transport_admin/bookings.html",
            bookings=bookings,
            current_status=status
        )
    except Exception as e:
        logger.error(f"Error loading bookings: {e}")
        flash("Error loading bookings.", "danger")
        return redirect(url_for('admin.transport_admin_dashboard'))


@admin_bp.route("/transport-admin/bookings/<int:booking_id>/approve", endpoint="transport_admin_approve_booking", methods=['POST'])
@login_required
@require_permission("transport.manage")
def transport_admin_approve_booking(booking_id):
    """Approve transport booking."""
    try:
        from app.transport.models import Booking
        from app.transport.services.booking_service import get_booking_service
        
        booking = Booking.query.get_or_404(booking_id)
        
        booking_service = get_booking_service()
        if booking_service.approve_booking(booking_id):
            flash(f"Booking for {booking.user.username} approved.", "success")
        else:
            flash("Error approving booking.", "danger")
        
        return redirect(url_for('admin.transport_admin_bookings'))
    except Exception as e:
        logger.error(f"Error approving booking: {e}")
        flash("Error approving booking.", "danger")
        return redirect(url_for('admin.transport_admin_bookings'))


@admin_bp.route("/transport-admin/bookings/<int:booking_id>/reject", endpoint="transport_admin_reject_booking", methods=['POST'])
@login_required
@require_permission("transport.manage")
def transport_admin_reject_booking(booking_id):
    """Reject transport booking."""
    try:
        from app.transport.models import Booking
        from app.transport.services.booking_service import get_booking_service
        
        booking = Booking.query.get_or_404(booking_id)
        reason = request.form.get('reason', 'No reason provided')
        
        booking_service = get_booking_service()
        if booking_service.reject_booking(booking_id, reason):
            flash(f"Booking for {booking.user.username} rejected.", "warning")
        else:
            flash("Error rejecting booking.", "danger")
        
        return redirect(url_for('admin.transport_admin_bookings'))
    except Exception as e:
        logger.error(f"Error rejecting booking: {e}")
        flash("Error rejecting booking.", "danger")
        return redirect(url_for('admin.transport_admin_bookings'))


# -----------------------------
# Organization Management
# -----------------------------
@admin_bp.route("/transport-admin/organizations", endpoint="transport_admin_organizations")
@login_required
@require_permission("transport.view")
def transport_admin_organizations():
    """Manage transport organizations."""
    try:
        from app.transport.models import OrganisationTransportProfile
        
        organizations = OrganisationTransportProfile.query.filter_by(
            is_deleted=False
        ).order_by(OrganisationTransportProfile.created_at.desc()).all()
        
        return render_template(
            "admin/transport_admin/organizations.html",
            organizations=organizations
        )
    except Exception as e:
        logger.error(f"Error loading organizations: {e}")
        flash("Error loading organizations.", "danger")
        return redirect(url_for('admin.transport_admin_dashboard'))


# -----------------------------
# Analytics and Settings
# -----------------------------
@admin_bp.route("/transport-admin/analytics", endpoint="transport_admin_analytics")
@login_required
@require_permission("transport.view")
def transport_admin_analytics():
    """Transport analytics and reports."""
    try:
        from app.transport.services.dashboard_service import get_dashboard_service
        
        # Get analytics data
        dashboard_service = get_dashboard_service()
        analytics = dashboard_service.get_analytics_data()
        
        return render_template(
            "admin/transport_admin/analytics.html",
            analytics=analytics
        )
    except Exception as e:
        logger.error(f"Error loading analytics: {e}")
        flash("Error loading analytics.", "danger")
        return redirect(url_for('admin.transport_admin_dashboard'))


@admin_bp.route("/transport-admin/settings", endpoint="transport_admin_settings")
@login_required
@require_permission("transport.settings")
def transport_admin_settings():
    """Transport admin settings."""
    try:
        from app.transport.models import get_setting

        vehicle_verification_required = bool(
            get_setting("require_vehicle_verification_for_go_live", False)
        )
        return render_template(
            "admin/transport_admin/settings.html",
            vehicle_verification_required=vehicle_verification_required,
        )
    except Exception as e:
        from app.utils.error_handler import log_error_to_audit
        from flask_login import current_user
        log_error_to_audit(
            user_id=current_user.id if current_user.is_authenticated else None,
            error_type="SETTINGS_LOAD_ERROR",
            error_message=str(e),
            context={"module": "transport_admin", "template": "settings.html"}
        )
        flash("Unable to load settings. Please try again later.", "warning")
        return redirect(url_for('admin.transport_admin_dashboard'))


@admin_bp.route(
    "/transport-admin/settings/vehicle-verification",
    endpoint="transport_admin_toggle_vehicle_verification",
    methods=["POST"],
)
@login_required
@require_permission("transport.settings")
def transport_admin_toggle_vehicle_verification():
    """Toggle whether the assigned vehicle must be verified for driver go-live.

    Vehicle registration requirements are not finalised, so this is OFF by
    default. Transport admin / admin / super admin can turn it on once the
    requirement is ready; drivers then cannot go online until their assigned
    vehicle is insurance-verified and roadworthy.
    """
    from app.transport.models import (
        get_setting,
        init_transport_settings,
        update_setting,
    )

    # Ensure the setting row exists on databases seeded before this flag was
    # added (the seeder is idempotent and only creates missing keys).
    init_transport_settings()

    current_value = bool(
        get_setting("require_vehicle_verification_for_go_live", False)
    )
    new_value = not current_value

    updated = update_setting(
        "require_vehicle_verification_for_go_live",
        new_value,
        modified_by=getattr(current_user, "id", None),
    )
    if updated:
        flash(
            "Vehicle verification is now "
            + ("required for go-live." if new_value else "not required for go-live."),
            "success",
        )
    else:
        flash("Unable to update the vehicle verification setting.", "danger")

    # Never redirect to the user-supplied Referer. It is not a trusted
    # navigation target; return to the canonical settings page instead.
    return redirect(url_for("admin.transport_admin_settings"))
