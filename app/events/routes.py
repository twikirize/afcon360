 # app/events/routes.py

"""
Event routes - Unified entry points for all user roles
"""
from flask import render_template, request, jsonify, redirect, url_for, flash, session, make_response, current_app
from flask_login import login_required, current_user
from datetime import date
from decimal import Decimal
from app.events import events_bp
from app.events.services import EventService, SoldOutException
from app.events.permissions import _is_event_owner
from app.events.models import Event, EventRegistration, TicketType, Waitlist
from app.events.permissions import (
    is_system_admin,
    is_super_admin,
    can_approve_event,
    can_reject_event,
    can_publish_event,
    can_suspend_event,
    can_unsuspend_event,
    can_takedown_event,
    can_pause_event,
    can_resume_event,
    can_cancel_event,
    can_delete_event,
    can_hard_delete_event,
)
from app.auth.context import ContextType, active_context_or_platform_required, event_owner_context_required, event_hub_context_required
from app.events.constants import EventStatus, BookingType, MAX_INLINE_GROUP_SIZE
from app.auth.decorators import require_moderator, require_fresh_user
from app.extensions import csrf


# Remove tight coupling - define fallback functions
def search_properties(city=None, limit=10):
    """Fallback function when accommodation module is not available"""
    # Return empty list to avoid breaking the UI
    return []


# Define a fallback BookingContextType
try:
    from app.accommodation.models.booking import BookingContextType
except ImportError:
    from enum import Enum


    class BookingContextType(Enum):
        EVENT = "event"
        TOURISM = "tourism"
        TRANSPORT = "transport"
        GENERAL = "general"
from app.extensions import db, redis_client
from app.events.tasks import process_event_registration
from sqlalchemy import func
from datetime import datetime, timezone, timezone, timedelta
import logging
import html
import uuid


# Input sanitization
def sanitize_html(text, max_length=5000):
    """Sanitize HTML input to prevent XSS."""
    if not text:
        return text

    # Truncate to max length
    if len(text) > max_length:
        text = text[:max_length]

    # Escape HTML special characters
    text = html.escape(text)

    # Allow safe line breaks
    text = text.replace('\n', '<br>')

    return text


import secrets


# CSRF protection

def rate_limit(key, limit=10, window=60):
    """Redis-backed rate limiter safe for multi-worker deployments."""
    cache_client = getattr(redis_client, "optional_cache_client", redis_client)
    if cache_client is None:
        # Fail open if Redis is unavailable - log and allow.
        logger.warning(f"Rate limiter Redis unavailable, allowing request for key: {key}")
        return True
    try:
        pipe = cache_client.pipeline()
        cache_key = f"rate_limit:{key}"
        pipe.incr(cache_key)
        pipe.expire(cache_key, window)
        results = pipe.execute()
        current_count = results[0]
        return current_count <= limit
    except Exception as e:
        logger.warning(f"Rate limiter error: {e}, allowing request")
        return True


logger = logging.getLogger(__name__)


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def resolve_event(identifier):
    '''Resolve event by public_id (UUID) or slug'''
    from app.events.models import Event
    # Try as public_id first (exact UUID match)
    event = Event.query.filter_by(public_id=identifier).first()
    if event:
        return event
    # Fall back to slug
    return Event.query.filter_by(slug=identifier).first()


# ============================================================
# PUBLIC ROUTES
# ============================================================

from app.utils.module_guard import require_module_enabled

@events_bp.route("/")
@require_module_enabled("events")
def list():
    """List all events"""
    events = EventService.get_all_events(status=EventStatus.PUBLISHED)
    if request.args.get('_pane') == '1':
        # Loaded inside the unified user dashboard pane — render fragment only
        return render_template('events/public/list_pane.html', events=events)
    return render_template('events/public/list.html', events=events)


@events_bp.route("/<identifier>")
def landing(identifier=None):
    """Landing page for an event - Clean Flask pattern with safe context"""
    
    # Build safe template context (no ORM objects)
    context = EventService.build_event_context(
        identifier, 
        current_user.id if current_user.is_authenticated else None
    )
    
    if not context.get('event_found'):
        return render_template('events/public/not_found.html', event_slug=identifier), 404
    
    # Past events keep their public details, but do not need live accommodation
    # inventory or booking suggestions.
    is_past_event = context.get('event_is_expired', False)
    properties = [] if is_past_event else search_properties(city=context['event_city'])
    
    # Get start time from metadata
    start_time = context['event_metadata'].get('start_time', '00:00:00')
    
    # Pass context to template - this makes all variables available
    return render_template(
        'events/public/landing.html',
        **context,  # Unpacks event_name, event_description, ticket_types, etc.
        properties=properties,
        is_past_event=is_past_event,
        context_type=BookingContextType.EVENT.value,
        context_id=context['event_slug'],
        context_metadata={
            'event_name': context['event_name'],
            'event_dates': f"{context['event_start_date']} to {context['event_end_date']}" if context['event_end_date'] else '',
            'venue': context['event_venue'] or ''
        },
        is_admin=is_system_admin(current_user) if current_user.is_authenticated else False,
        now=datetime.utcnow,
        event_start_time=start_time
    )


@events_bp.route("/api/event/<public_id>")
def api_get_event_by_public_id(public_id):
    """Get event by public_id (UUID)"""
    event_model = resolve_event(public_id)
    if not event_model:
        return jsonify({'error': 'Event not found'}), 404
    return jsonify(EventService._event_to_dict(event_model))


@events_bp.route("/api/<identifier>/properties")
def api_properties(identifier=None):
    """JSON API for event properties"""
    lookup = identifier
    if not lookup:
        return jsonify({'error': 'Event not found'}), 404

    event_model = resolve_event(lookup)
    if not event_model:
        return jsonify({'error': 'Event not found'}), 404
    event = EventService._event_to_dict(event_model)
    if not event:
        return jsonify({'error': 'Event not found'}), 404

    properties = search_properties(city=event['city'])
    return jsonify({
        'success': True,
        'properties': properties,
        'count': len(properties)
    })


# ============================================================
# DASHBOARDS (THE HUB)
# ============================================================

@events_bp.route("/hub")
@login_required
@event_hub_context_required()
def events_hub():
    """Unified landing page for all event-related activities"""
    from app.wallet.services.wallet_service import WalletService

    # Fetch unified data
    attendee_data = EventService.get_attendee_dashboard_data(current_user.id)
    organizer_data = EventService.get_organizer_dashboard_data(current_user.id)
    provider_data = EventService.get_service_provider_dashboard_data(current_user.id)

    wallet_balance = 0
    try:
        wallet_service = WalletService()
        balance_data = wallet_service.get_balance(current_user.id)
        if balance_data and balance_data.get('balance'):
            wallet_balance = float(balance_data.get('balance', 0))
    except Exception:
        pass

    admin_stats = None
    if is_system_admin(current_user):
        admin_stats = EventService.get_admin_dashboard_data()

    organizer_stats = organizer_data['stats']

    return render_template('events/events_hub.html',
                           registrations=attendee_data['upcoming_registrations'],
                           managed_events=organizer_data['active_events'],
                           relevant_events=provider_data['relevant_events'],
                           wallet_balance=wallet_balance,
                           admin_stats=admin_stats,
                           total_events=organizer_stats.get('total_events', 0),
                           total_registrations=organizer_stats.get('total_registrations', 0),
                           total_revenue=float(organizer_stats.get('total_revenue') or 0),
                           total_checkins=organizer_stats.get('total_checkins', 0))


@events_bp.route("/attendee-dashboard")
@login_required
def attendee_dashboard():
    """Attendee Dashboard - Post-registration hub (QR code, transport, accommodation, cancel, etc.)"""
    try:
        attendee_data = EventService.get_attendee_dashboard_data(current_user.id)

        from app.wallet.services.wallet_service import WalletService

        wallet = None
        try:
            wallet_service = WalletService()
            balance_data = wallet_service.get_balance(current_user.id)
            if balance_data:
                wallet = type('Wallet', (), {'balance': float(balance_data.get('balance', 0))})()
        except Exception:
            pass

        from datetime import date
        return render_template('events/attendee/my_registrations.html',
                           registrations=attendee_data['upcoming_registrations'] + attendee_data['past_registrations'],
                           upcoming_registrations=attendee_data['upcoming_registrations'],
                           past_registrations=attendee_data['past_registrations'],
                           upcoming_count=attendee_data['upcoming_count'],
                           attended_count=attendee_data['attended_count'],
                           total_spent=attendee_data['total_spent'],
                           wallet_balance=float(wallet.balance) if wallet else 0.0,
                           current_date=date.today().isoformat())
    except Exception as e:
        logger.error(f"Error loading attendee dashboard: {e}")
        from datetime import date
        return render_template('events/attendee/my_registrations.html',
                           registrations=[],
                           upcoming_registrations=[],
                           past_registrations=[],
                           upcoming_count=0,
                           attended_count=0,
                           total_spent='0.00',
                           wallet_balance=0.0,
                           current_date=date.today().isoformat())


@events_bp.route("/my-registrations")
@login_required
def my_registrations():
    """Redirect to attendee dashboard - legacy URL."""
    return redirect(url_for('events.attendee_dashboard'))


@events_bp.route("/organizer/dashboard/<identifier>")
@login_required
@event_owner_context_required()
def organizer_dashboard(identifier):
    """Specific Event Organizer Dashboard"""
    event = EventService.get_event(identifier)

    event_model = EventService.get_event_model(identifier)

    if not event_model or not _is_event_owner(current_user, event_model):
        flash('Unauthorized access', 'danger')
        return redirect(url_for('events.my_events'))

    stats = EventService.get_event_stats(identifier)
    registrations = EventService.get_registrations_by_event(identifier)

    return render_template('events/organizer/organizer_dashboard.html',
                           event=event,
                           stats=stats,
                           registrations=registrations)


@events_bp.route("/service-provider/dashboard")
@login_required
def service_provider_dashboard():
    """Service Provider Dashboard"""
    from decimal import Decimal
    from app.wallet.services.wallet_service import WalletService

    data = EventService.get_service_provider_dashboard_data(current_user.id)

    wallet_balance = Decimal('0')
    try:
        wallet = WalletService.get_wallet_by_user_id(current_user.id)
        if wallet:
            balance_data = WalletService().get_balance(str(wallet.user_id))
            wallet_balance = balance_data.get('balance', Decimal('0'))
    except Exception:
        pass

    return render_template('events/service_provider/service_provider_dashboard.html',
                           user_properties=data['user_properties'],
                           user_vehicles=data['user_vehicles'],
                           relevant_events=data['relevant_events'],
                           wallet_balance=wallet_balance,
                           event_bookings=data['event_assignments'])


# ============================================================
# ORGANIZER ACTIONS
# ============================================================

@events_bp.route("/my-events")
@login_required
def my_events():
    """Organizer List - User's managed events page"""
    events = EventService.get_events_by_organizer(current_user.id)
    return render_template('events/organizer/my_events.html', events=events)


@events_bp.route("/create", methods=['GET', 'POST'])
@login_required
def create_event():
    """Create event page"""
    # Rate limiting
    if not rate_limit(f"create_event:{current_user.id}", limit=5, window=300):
        return jsonify({'success': False, 'error': 'Too many requests. Please try again later.'}), 429

    if request.method == 'GET':
        return render_template('events/organizer/create.html')

    # Handle both JSON and form data

    # Get data based on content type
    if request.is_json:
        data = request.get_json()
    else:
        # Handle form data
        data = request.form.to_dict()
    
    # Phase 4 Legacy Observability: Log if `organizer_id` is passed by the client.
    if 'organizer_id' in data:
        import logging
        logger = logging.getLogger(__name__)
        logger.warning(
            f"LEGACY API USAGE: Client passed 'organizer_id' to create_event endpoint. "
            f"User ID: {current_user.id}, IP: {request.remote_addr}, User Agent: {request.user_agent}"
        )

    # Event creation includes registration by default; free events receive a Free Entry tier.
    data['registration_required'] = True
    # Handle ticket tiers for form data
    tier_names = request.form.getlist('tier_name[]')
    tier_prices = request.form.getlist('tier_price[]')
    tier_capacities = request.form.getlist('tier_capacity[]')

    if tier_names and tier_names[0]:  # At least one tier is provided
        data['ticket_tiers'] = []
        for i in range(len(tier_names)):
            if tier_names[i]:  # Only add if name is not empty
                data['ticket_tiers'].append({
                    'name': tier_names[i],
                    'price': float(tier_prices[i]) if i < len(tier_prices) and tier_prices[i] else 0.0,
                    'capacity': int(tier_capacities[i]) if i < len(tier_capacities) and tier_capacities[i] else None
                })

    data.setdefault('registration_required', True)

    print(f"ðŸ”¥ Received data: {data}")

    if not data:
        return jsonify({'success': False, 'error': 'No data provided'}), 400

    # Validate required fields
    required_fields = ['name', 'city', 'start_date']
    for field in required_fields:
        if not data.get(field):
            return jsonify({'success': False, 'error': f'Missing required field: {field}'}), 400

    try:
        event, error = EventService.create_event(data, current_user.id)
        if error:
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'error': error}), 400
            flash(f'Error: {error}', 'danger')
            return redirect(url_for('events.create_event'))

        # For AJAX/fetch requests, return JSON
        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'redirect': url_for('events.my_events'),
                'message': 'Event created successfully!'
            })

        # For regular form submissions, redirect
        flash('Event created successfully!', 'success')
        return redirect(url_for('events.my_events'))
    except Exception as e:
        logger.error(f"Error creating event: {e}")
        print(f"ðŸ”¥ Exception in create_event: {e}")
        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'error': 'Internal server error'}), 500
        flash('Internal server error', 'danger')
        return redirect(url_for('events.create_event'))


@events_bp.route("/<identifier>/edit", methods=['GET', 'POST'])
@login_required
def edit_event(identifier):
    """Edit event page"""
    event = EventService.get_event(identifier)

    event_model = EventService.get_event_model(identifier)

    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        flash('Unauthorized', 'danger')
        return redirect(url_for('events.my_events'))

    if request.method == 'GET':
        event = dict(event or {})
        try:
            from zoneinfo import ZoneInfo
            event_zone = ZoneInfo(event_model.business_timezone())
            def _local_datetime_value(value):
                if not value:
                    return ""
                parsed = (
                    value if isinstance(value, datetime)
                    else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                )
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.astimezone(event_zone).strftime("%Y-%m-%dT%H:%M")
            event["registration_opens_at_local"] = _local_datetime_value(
                event_model.registration_opens_at
            )
            event["registration_closes_at_local"] = _local_datetime_value(
                event_model.registration_closes_at
            )
        except (ValueError, TypeError):
            # Older multi-timezone events require an owner/admin to set their
            # venue zone before venue-local deadlines can be edited.
            event["registration_opens_at_local"] = ""
            event["registration_closes_at_local"] = ""
        return render_template('events/organizer/edit.html', event=event)

    try:
        data = request.get_json()
        if 'organizer_id' in data:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(
                f"LEGACY API USAGE: Client passed 'organizer_id' to edit_event endpoint. "
                f"User ID: {current_user.id}, IP: {request.remote_addr}, User Agent: {request.user_agent}"
            )
        success, error = EventService.update_event(identifier, data, current_user.id)
        if not success:
            return jsonify({'success': False, 'error': error}), 400

        return jsonify({'success': True, 'redirect': url_for('events.my_events')})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/<identifier>/scanner")
@login_required
def scanner(identifier):
    """Scanner interface for event staff"""
    event = EventService.get_event(identifier)
    if not event:
        return render_template('events/public/not_found.html', event_slug=identifier), 404

    # Define can_check_in_attendees locally since app.events.permissions doesn't exist
    def can_check_in_attendees(user, event_data):
        """Check if user can check in attendees for an event"""
        if not user or not user.is_authenticated:
            return False

        # Event owners/operators can always check in
        event_model = EventService.get_event_model(event_data.get('slug'))
        if event_model and _is_event_owner(user, event_model):
            return True

        # System admins can check in
        if is_system_admin(user):
            return True

        # Check if user has event staff role with check-in permission
        from app.events.models import EventRole
        # Get the actual event model to get the database ID
        event_model = EventService.get_event_model(identifier)
        if not event_model:
            return False

        staff_role = EventRole.query.filter_by(
            event_id=event_model.id,
            user_id=user.id,
            is_active=True
        ).first()

        if staff_role:
            # Check if role has check-in permission
            # NOTE: EventRole.permissions is a JSON column (not an ORM relationship),
            # so this read is safe and doesn't trigger lazy loading.
            permissions = staff_role.permissions or []
            if 'check_in_attendees' in permissions:
                return True

        return False

    if not can_check_in_attendees(current_user, event):
        flash('Unauthorized', 'danger')
        return redirect(url_for('events.landing', identifier=identifier))

    return render_template('events/organizer/scanner.html', event=event)


@events_bp.route("/<identifier>/analytics")
@login_required
def event_analytics(identifier):
    """Detailed event analytics for organizers"""
    event = EventService.get_event(identifier)

    event_model = EventService.get_event_model(identifier)

    if not event_model or not _is_event_owner(current_user, event_model):
        flash('Unauthorized access', 'danger')
        return redirect(url_for('events.my_events'))

    # Mock data for charts
    daily_trend = [
        {'date': (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d'), 'count': 5 + i}
        for i in range(7, 0, -1)
    ]
    checkin_trend = [
        {'date': (datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d'), 'count': 2 + i}
        for i in range(7, 0, -1)
    ]

    stats = EventService.get_event_stats(identifier)
    # Add rate calculation
    stats['checked_in'] = stats.get('checked_in_count', 0)
    stats['total'] = stats.get('total_registrations', 0)
    stats['checkin_rate'] = round((stats['checked_in'] / stats['total'] * 100), 1) if stats['total'] > 0 else 0

    revenue_by_ticket = {tt['name']: tt['registration_count'] * tt['price'] for tt in event.get('ticket_types', [])}
    demographics = {'Uganda': 45, 'Kenya': 12, 'Tanzania': 8, 'Other': 15}  # Mock data

    return render_template('events/organizer/analytics.html',
                           event=event,
                           stats=stats,
                           daily_trend=daily_trend,
                           checkin_trend=checkin_trend,
                           revenue_by_ticket=revenue_by_ticket,
                           demographics=demographics)


@events_bp.route("/<identifier>/export")
@login_required
def export_attendees(identifier):
    """Export attendee list as CSV"""
    event = EventService.get_event(identifier)

    event_model = EventService.get_event_model(identifier)

    if not event_model or not _is_event_owner(current_user, event_model):
        flash('Unauthorized', 'danger')
        return redirect(url_for('events.my_events'))

    registrations = EventService.get_registrations_by_event(identifier)

    import io
    import csv
    from flask import Response

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Ref', 'Name', 'Email', 'Ticket Type', 'Status', 'Registered At'])

    for reg in registrations:
        writer.writerow([
            reg['registration_ref'],
            reg['full_name'],
            reg['email'],
            reg['ticket_type'],
            reg['status'],
            reg['created_at']
        ])

    output.seek(0)
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=attendees_{identifier}.csv"}
    )


# ============================================================
# REGISTRATION & CHECK-IN
# ============================================================

@events_bp.route("/api/<identifier>/payment-methods")
@login_required
@require_fresh_user
def api_payment_methods(identifier):
    """Expose only methods Wallet currently supports for the selected ticket."""
    event = Event.query.filter_by(slug=identifier).first()
    if not event:
        return jsonify({"success": False, "error": "Event not found"}), 404
    ticket_id = request.args.get("ticket_type_id", type=int)
    if not ticket_id:
        return jsonify({
            "success": True,
            "payment_owner": "wallet",
            "payment_methods": [],
            "message": "Choose a ticket first. Wallet determines the available collection methods after the invoice is created.",
            "currency": event.currency,
        }), 200
    ticket = TicketType.query.filter_by(
        id=ticket_id,
        event_id=event.id,
        is_active=True,
    ).first()
    if ticket is None:
        return jsonify({"success": False, "error": "Ticket type not found"}), 404
    if not ticket.price or Decimal(str(ticket.price)) <= Decimal("0"):
        return jsonify({
            "success": True,
            "payment_owner": "events",
            "payment_methods": [],
            "message": "Free tickets do not require Wallet payment.",
            "currency": event.currency,
        }), 200
    try:
        from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceService
        methods = MarketplaceInvoiceService.list_available_methods(
            payer_user_id=int(current_user.id),
            currency=str(event.currency or "USD").upper(),
            amount=Decimal(str(ticket.price)),
            settlement_timing="pay_now",
            service_country_code=None,
            payer_country_code=None,
            service_code="events",
        )
        return jsonify({
            "success": True,
            "payment_owner": "wallet",
            "payment_methods": methods,
            "currency": event.currency,
            "message": "Wallet owns payment-method selection and authorization.",
        }), 200
    except Exception:
        db.session.rollback()
        logger.exception("Wallet payment-method lookup failed for Event %s", event.public_id)
        return jsonify({
            "success": True,
            "payment_owner": "wallet",
            "payment_methods": [],
            "message": "Wallet could not confirm an available collection method. Create no payment outside Wallet.",
            "currency": event.currency,
        }), 200


@events_bp.route("/<identifier>/register", methods=['GET', 'POST'])
@login_required
@require_fresh_user
def register(identifier):
    """Register for an event with async processing and payment integration"""
    from app.events.models import Event as EventModel
    from app.events.view_models import EventRegistrationViewModel
    
    if request.method == 'GET':
        # Get both formats following system convention
        context = EventService.build_event_context(identifier, current_user.id)
        json_context = EventService.build_event_context_json(identifier, current_user.id)
        
        if not json_context.get('event_found'):
            return render_template('events/public/not_found.html', event_slug=identifier), 404

        if not json_context.get('can_register'):
            return render_template(
                'events/attendee/registration_unavailable.html',
                event=context['event'],
                event_data=json_context,
            )
        
        # Canonical identity prefill (Identity Center rule §5 in AGENTS.md):
        # read person data from UserProfile, never from the User account row.
        from app.profile.services.canonical_identity import get_canonical_identity
        identity = get_canonical_identity(current_user)
        user_data = {
            'full_name': identity.full_name or getattr(current_user, 'username', current_user.email),
            'email': identity.email or current_user.email,
            'phone': identity.phone or getattr(current_user, 'phone', ''),
            'nationality': identity.nationality or '',
        }
        
        # Pass both: 'event' for template dot notation, 'event_data' for JSON serialization
        return render_template('events/attendee/register.html',
                               event=context['event'] if context.get('event_found') else None,
                               event_data=json_context,
                               user_data=user_data,
                               user_registered=json_context.get('user_registered', False),
                               registration_closed=json_context.get('event_is_expired', False),
                               purchase_idempotency_key=uuid.uuid4().hex)
    
    # POST handling
    event_model = EventModel.query.filter_by(slug=identifier).first()
    if not event_model:
        return render_template('events/public/not_found.html', event_slug=identifier), 404

    if EventService.is_event_expired(event_model):
        return jsonify({
            'success': False,
            'error': 'Event registration closed. This event has already ended.'
        }), 410
    
    # Create view_model for POST handling
    view_model = EventRegistrationViewModel(event_model, current_user)
    
    try:
        # Handle both JSON and form data
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
            # Convert numeric fields only if event has ticket types
            if 'ticket_type_id' in data and data['ticket_type_id'] and event_model.ticket_types:
                data['ticket_type_id'] = int(data['ticket_type_id'])
            elif 'ticket_type_id' in data and (not data['ticket_type_id'] or not event_model.ticket_types):
                data['ticket_type_id'] = None

        # A single active ticket tier is unambiguous and can be resolved
        # server-side for older clients. Multiple tiers require an explicit
        # selection; never let a missing tier fall through to the free path.
        if not data.get("ticket_type_id"):
            active_tiers = TicketType.query.filter_by(
                event_id=event_model.id,
                is_active=True,
            ).order_by(TicketType.id.asc()).all()
            if len(active_tiers) == 1:
                data["ticket_type_id"] = int(active_tiers[0].id)
            elif len(active_tiers) > 1:
                return jsonify({
                    "success": False,
                    "code": "ticket_selection_required",
                    "error": "Select a ticket type before registering.",
                }), 400

        gate_error = EventService._registration_gate_error(
            event_model, data.get('ticket_type_id')
        )
        if gate_error:
            return jsonify({'success': False, 'error': gate_error}), 410

        selected_ticket = None
        if data.get('ticket_type_id'):
            selected_ticket = TicketType.query.filter_by(
                id=data.get('ticket_type_id'),
                event_id=event_model.id,
                is_active=True,
            ).first()
            if selected_ticket is None:
                return jsonify({'success': False, 'error': 'Selected ticket type is unavailable.'}), 409
        selected_ticket_is_paid = bool(
            selected_ticket is not None
            and selected_ticket.price is not None
            and Decimal(str(selected_ticket.price)) > Decimal("0")
        )
        
        # NEW: Get booking type and attendee info
        booking_type = data.get('booking_type', BookingType.SELF.value)
        
        # Validate booking_type at route boundary
        if not BookingType.is_valid(booking_type):
            return jsonify({'success': False, 'error': f'Invalid booking_type: {booking_type}'}), 400

        if booking_type == BookingType.SELF.value:
            existing_self_registration = EventRegistration.query.filter_by(
                event_id=event_model.id,
                user_id=current_user.id
            ).first()
            if existing_self_registration:
                return jsonify({
                    'success': False,
                    'error': 'You are already registered for this event'
                }), 409
        
        # Single group_booking_id generation site (Phase 0.4)
        group_booking_id = None
        if booking_type == BookingType.GROUP.value:
            supplied_group_key = str(
                data.get("group_booking_id")
                or data.get("idempotency_key")
                or ""
            ).strip()
            group_booking_id = supplied_group_key or str(uuid.uuid4())
            logger.info("Using group purchase request key: %s", group_booking_id)
        
        group_label = data.get('group_label', '').strip() or None

        # Normalize the group request once so the booker is either included
        # exactly once or excluded. The payer's identity always comes from the
        # canonical profile, never from a client-supplied attendee row.
        group_attendees = []
        include_booker = False
        existing_primary = None
        if booking_type == BookingType.GROUP.value:
            import json
            raw_group_attendees = data.get("group_attendees_data", "[]")
            try:
                group_attendees = (
                    json.loads(raw_group_attendees)
                    if isinstance(raw_group_attendees, str)
                    else raw_group_attendees
                )
            except (TypeError, ValueError):
                return jsonify({
                    "success": False,
                    "code": "invalid_group_attendees",
                    "error": "Group attendee details are invalid.",
                }), 400
            if not isinstance(group_attendees, list) or not group_attendees:
                return jsonify({
                    "success": False,
                    "code": "attendees_required",
                    "error": "Add at least one guest to create a group booking.",
                }), 400
            if any(not isinstance(item, dict) for item in group_attendees):
                return jsonify({
                    "success": False,
                    "code": "invalid_group_attendee",
                    "error": "Every group attendee must be a valid object.",
                }), 400

            include_booker = str(data.get("include_booker") or "").strip().lower() in {
                "1", "true", "yes", "on"
            }
            from app.profile.services.canonical_identity import get_canonical_identity
            canonical_identity = get_canonical_identity(current_user)
            payer_email = str(
                canonical_identity.email or current_user.email or ""
            ).strip().lower()
            payer_rows = [
                item for item in group_attendees
                if str(item.get("email") or "").strip().lower() == payer_email
            ]
            if include_booker:
                if len(payer_rows) != 1:
                    return jsonify({
                        "success": False,
                        "code": "booker_identity_mismatch",
                        "error": "The included booker must match the signed-in account email.",
                    }), 400
                # EventMarketplaceCheckoutService creates this registration
                # from the canonical identity; it must not be duplicated as a
                # guest row supplied by the browser.
                group_attendees = [
                    item for item in group_attendees
                    if str(item.get("email") or "").strip().lower() != payer_email
                ]
            elif payer_rows:
                return jsonify({
                    "success": False,
                    "code": "booker_inclusion_mismatch",
                    "error": "Use the Include myself option to add the signed-in payer to this group.",
                }), 400

            existing_primary = EventRegistration.query.filter_by(
                event_id=event_model.id,
                user_id=current_user.id,
            ).first()
            total_attendees = len(group_attendees) + (
                1 if include_booker and existing_primary is None else 0
            )
            if total_attendees < 1:
                return jsonify({
                    "success": False,
                    "code": "attendees_required",
                    "error": "Add at least one attendee to this group booking.",
                }), 400
            if total_attendees > MAX_INLINE_GROUP_SIZE:
                return jsonify({
                    'success': False,
                    'error': f"Groups larger than {MAX_INLINE_GROUP_SIZE} must use bulk upload. "
                             f"Please use the 'Import from spreadsheet' option."
                }), 400

        if booking_type == BookingType.GROUP.value and not selected_ticket_is_paid:
            registrations_created = []
            errors = []
            
            # 1. Register or find primary registrant
            existing_primary = EventRegistration.query.filter_by(
                event_id=event_model.id,
                user_id=current_user.id
            ).first()
            
            primary_ref = None
            if include_booker and not existing_primary:
                # Register the primary registrant only when the payer opted in.
                primary_reg, primary_qr, primary_err = EventService.register_for_event(
                    identifier, current_user.id, data,
                    booking_type=BookingType.GROUP.value,
                    group_booking_id=group_booking_id,
                    group_index=0,
                    group_label=group_label
                )
                if primary_err:
                    return jsonify({'success': False, 'error': f"Failed to register yourself: {primary_err}"}), 400
                primary_ref = primary_reg['registration_ref']
                registrations_created.append(primary_reg)
            elif existing_primary is not None:
                primary_ref = existing_primary.registration_ref
            else:
                primary_ref = None

            # 2. Register additional attendees
            next_group_index = 1 if include_booker and not existing_primary else 0
            for idx, attendee in enumerate(group_attendees, start=next_group_index):
                attendee_email = attendee.get('email', '').strip().lower()
                attendee_name = attendee.get('name', '').strip()
                attendee_phone = attendee.get('phone', '').strip()
                attendee_nationality = attendee.get('nationality', '').strip()

                if not attendee_email or not attendee_name:
                    errors.append("Missing name or email for attendee")
                    continue

                # Check if this attendee is already registered (by email)
                existing = EventRegistration.query.filter_by(
                    event_id=event_model.id,
                    email=attendee_email
                ).first()

                if existing:
                    errors.append(f"{attendee_name} ({attendee_email}) is already registered")
                    continue

                try:
                    # Discount applies per-seat - see REFACTOR_PLAN.md 4.3
                    discount_code = data.get('discount_code', '').strip() or None
                    attendee_data = {
                        'ticket_type_id': data.get('ticket_type_id'),
                        'full_name': attendee_name,
                        'email': attendee_email,
                        'phone': attendee_phone,
                        'nationality': attendee_nationality
                    }
                    if discount_code:
                        attendee_data['discount_code'] = discount_code

                    reg, qr, err = EventService.register_for_event(
                        identifier,
                        current_user.id,
                        attendee_data,
                        booking_type=BookingType.THIRD_PARTY.value,
                        attendee_email=attendee_email,
                        attendee_name=attendee_name,
                        attendee_phone=attendee_phone,
                        group_booking_id=group_booking_id,
                        group_index=idx,
                        group_label=group_label
                    )

                    if err:
                        errors.append(f"{attendee_name}: {err}")
                    else:
                        # Store reg and qr for the confirmation page
                        reg['qr_code'] = qr
                        registrations_created.append(reg)
                except SoldOutException as e:
                    errors.append(f"{attendee_name}: Ticket sold out - {str(e)}")
                    break
                except Exception as e:
                    errors.append(f"{attendee_name}: {str(e)}")
                    logger.error("Registration error for %s: %s", attendee_name, e)

            if registrations_created:
                flash(
                    f"Registered {len(registrations_created)} attendees. Errors: {len(errors)}",
                    'warning' if errors else 'success'
                )

                # Prepare session data for confirmation
                first_reg = registrations_created[0]
                session['last_registration'] = {
                    'registration': first_reg,
                    'qr_code': first_reg.get('qr_code'),
                    'event': view_model.to_dict(),
                    'group_registrations': registrations_created,
                    'errors': errors
                }

                is_ajax = request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                if is_ajax:
                    return jsonify({
                        'success': True,
                        'registration_ref': first_reg['registration_ref'],
                        'redirect': url_for('events.registration_confirmation', reg_ref=first_reg['registration_ref']),
                        'errors': errors
                    })
                else:
                    return redirect(url_for('events.registration_confirmation', reg_ref=first_reg['registration_ref']))
            else:
                return jsonify({'success': False, 'error': f"Failed to register any attendees: {', '.join(errors)}"}), 400

        attendee_email = data.get('attendee_email', '').strip()
        attendee_name = data.get('attendee_name', '').strip()
        attendee_phone = data.get('attendee_phone', '').strip()
        attendee_nationality = data.get('attendee_nationality', '').strip()
        group_booking_id = data.get('group_booking_id')

        # Paid versus free checkout follows the selected ticket price, not a global event flag.
        is_paid_event = selected_ticket_is_paid
        
        # Paid group attendees create one Events obligation and one Wallet invoice.
        if booking_type == BookingType.GROUP.value and selected_ticket_is_paid:
            from app.events.marketplace_checkout_service import (
                EventMarketplaceCheckoutError,
                EventMarketplaceCheckoutService,
            )
            try:
                purchase = EventMarketplaceCheckoutService.create_paid_purchase(
                    current_user,
                    event_public_id=event_model.public_id,
                    ticket_type_id=data['ticket_type_id'],
                    attendees=group_attendees,
                    include_booker=include_booker,
                    request_key=group_booking_id or data.get('group_booking_id') or data.get('idempotency_key'),
                    group_label=group_label,
                )
            except EventMarketplaceCheckoutError as exc:
                return jsonify({'success': False, 'code': exc.code, 'error': exc.message}), exc.status_code

            is_ajax = request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            if is_ajax:
                return jsonify({
                    'success': True,
                    'payment_required': True,
                    'payment_owner': 'wallet',
                    'message': 'Your guest tickets are reserved as a pending purchase. Complete payment in Wallet to receive the tickets.',
                    **purchase,
                }), 202
            return redirect(purchase['checkout_url'])

        if selected_ticket_is_paid:
            from app.events.marketplace_checkout_service import (
                EventMarketplaceCheckoutError,
                EventMarketplaceCheckoutService,
            )
            is_third_party = booking_type == BookingType.THIRD_PARTY.value
            attendee_payload = []
            if is_third_party:
                attendee_payload = [{
                    'name': attendee_name or data.get('full_name'),
                    'email': attendee_email or data.get('email'),
                    'phone': attendee_phone or data.get('phone'),
                    'nationality': attendee_nationality or data.get('nationality'),
                    'id_type': data.get('attendee_id_type') or data.get('id_type'),
                    'id_number': data.get('attendee_id_number') or data.get('id_number'),
                }]
            try:
                purchase = EventMarketplaceCheckoutService.create_paid_purchase(
                    current_user,
                    event_public_id=event_model.public_id,
                    ticket_type_id=data['ticket_type_id'],
                    attendees=attendee_payload,
                    include_booker=not is_third_party,
                    request_key=data.get('idempotency_key') or data.get('group_booking_id'),
                    group_label=group_label,
                )
            except EventMarketplaceCheckoutError as exc:
                return jsonify({'success': False, 'code': exc.code, 'error': exc.message}), exc.status_code

            is_ajax = request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            if is_ajax:
                return jsonify({
                    'success': True,
                    'payment_required': True,
                    'payment_owner': 'wallet',
                    'message': 'Complete payment in Wallet. Events will issue your ticket only after Wallet confirms full settlement.',
                    **purchase,
                }), 202
            return redirect(purchase['checkout_url'])
        else:
            # Sync individual attendee fields into 'data' dict for Service compatibility
            if booking_type == BookingType.THIRD_PARTY.value:
                data['full_name'] = attendee_name
                data['email'] = attendee_email
                data['phone'] = attendee_phone
                data['nationality'] = attendee_nationality

            # Process free event registration
            registration, qr_code, error = EventService.register_for_event(
                identifier, current_user.id, data,
                booking_type=booking_type,
                attendee_email=attendee_email,
                attendee_name=attendee_name,
                attendee_phone=attendee_phone,
                group_booking_id=group_booking_id,
                group_label=group_label
            )
            
            if error:
                return jsonify({'success': False, 'error': error}), 400
            
            registration_ref = registration['registration_ref']
        
        # Store registration data in session for confirmation page
        from app.events.models import EventRegistration
        reg_obj = EventRegistration.query.filter_by(registration_ref=registration_ref).first()
        if reg_obj:
            qr_code = EventService._generate_qr_code(reg_obj.qr_token, reg_obj.registration_ref)
            session['last_registration'] = {
                'registration': EventService._registration_to_dict(reg_obj),
                'qr_code': qr_code,
                'event': view_model.to_dict()
            }
        
        # Flash email reminder if not configured
        mail_configured = False
        try:
            mail_server = current_app.config.get('MAIL_SERVER')
            if mail_server:
                mail_configured = True
        except Exception:
            pass
        if not mail_configured and not session.get('email_reminder_shown', False):
            flash('⚠️ Email notifications are not configured. Please set up MAIL_SERVER in .env file.', 'warning')
            session['email_reminder_shown'] = True
        
        # Determine if this is an AJAX request
        is_ajax = request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        
        if is_ajax:
            return jsonify({
                'success': True,
                'registration_ref': registration_ref,
                'redirect': url_for('events.registration_confirmation', reg_ref=registration_ref),
                'message': 'Registration successful!'
            }), 200
        else:
            return redirect(url_for('events.registration_confirmation', reg_ref=registration_ref))
    
    except SoldOutException as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        logger.error(f"Registration route error: {e}")
        return jsonify({'success': False, 'error': "An unexpected error occurred."}), 500


@events_bp.route("/wallet/return/<string:purchase_reference>")
@login_required
@require_fresh_user
def marketplace_payment_return(purchase_reference):
    """Turn a Wallet-confirmed invoice into Events-owned ticket entitlements."""
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )
    from app.events.models import EventRegistration, Event

    try:
        result = EventMarketplaceCheckoutService.confirm_paid_purchase(
            current_user,
            purchase_reference,
        )
        registrations = result.get("registrations") or []
        if not registrations:
            raise EventMarketplaceCheckoutError(
                "ticket_confirmation_unavailable",
                "Wallet payment was confirmed, but no Event ticket records were returned.",
                503,
            )
        first_ref = registrations[0]["registration_reference"]
        first = EventRegistration.query.filter_by(
            registration_ref=first_ref,
            booked_by_user_id=current_user.id,
        ).first()
        if first is None:
            raise EventMarketplaceCheckoutError(
                "ticket_confirmation_unavailable",
                "The confirmed ticket could not be loaded for this account.",
                503,
            )
        event = db.session.get(Event, first.event_id)
        group_rows = EventRegistration.query.filter_by(
            booked_by_user_id=current_user.id,
            group_booking_id=purchase_reference,
            status="confirmed",
            payment_status="paid",
        ).order_by(EventRegistration.group_index.asc()).all()
        group_display = []
        for row in group_rows:
            item = EventService._registration_to_dict(row)
            item["qr_code"] = EventService._generate_qr_code(row.qr_token, row.registration_ref)
            group_display.append(item)
        first_display = next(
            (item for item in group_display if item.get("registration_ref") == first_ref),
            EventService._registration_to_dict(first),
        )
        session["last_registration"] = {
            "registration": first_display,
            "qr_code": first_display.get("qr_code"),
            "event": EventService.get_event(event.slug) if event else {},
            "group_registrations": group_display if len(group_display) > 1 else None,
            "errors": [],
        }
        flash("Wallet confirmed full payment. Your Event ticket is now issued.", "success")
        return redirect(url_for("events.registration_confirmation", reg_ref=first_ref))
    except EventMarketplaceCheckoutError as exc:
        flash(exc.message, "warning" if exc.status_code < 500 else "danger")
        return redirect("/events")
    except Exception:
        db.session.rollback()
        logger.exception("Events Wallet payment return could not confirm purchase %s", purchase_reference)
        flash("Wallet payment could not be matched to an Event ticket. Do not pay again; refresh your ticket history or contact support.", "danger")
        return redirect("/events")


@events_bp.route("/wallet/resume/<string:purchase_reference>")
@login_required
@require_fresh_user
def marketplace_payment_resume(purchase_reference):
    """Resume the same payer-owned Wallet invoice from the Events dashboard."""
    from app.events.marketplace_checkout_service import (
        EventMarketplaceCheckoutError,
        EventMarketplaceCheckoutService,
    )
    try:
        purchase = EventMarketplaceCheckoutService.get_paid_purchase(
            current_user,
            purchase_reference,
        )
        return redirect(url_for(
            "wallet.marketplace_invoice_checkout",
            invoice_id=purchase["wallet_invoice_id"],
        ))
    except EventMarketplaceCheckoutError as exc:
        flash(exc.message, "warning" if exc.status_code < 500 else "danger")
        return redirect(url_for("events.attendee_dashboard"))
    except Exception:
        db.session.rollback()
        logger.exception("Could not resume Wallet invoice %s for payer %s", purchase_reference, current_user.id)
        flash("Wallet could not reload this ticket payment. Do not create another purchase; refresh your registrations or contact support.", "danger")
        return redirect(url_for("events.attendee_dashboard"))


@events_bp.route("/wallet/cancel/<string:purchase_reference>")
@login_required
@require_fresh_user
def marketplace_payment_cancel(purchase_reference):
    """Return from Wallet without creating or confirming a paid ticket."""
    from app.events.models import EventRegistration

    pending = EventRegistration.query.filter_by(
        booked_by_user_id=current_user.id,
        group_booking_id=purchase_reference,
    ).first()
    if pending is not None:
        flash("Payment was not completed. No Event ticket or entry QR has been issued.", "info")
        event = Event.query.filter_by(id=pending.event_id).first()
        if event:
            return redirect(url_for("events.landing", identifier=event.slug))
    else:
        flash("This Event purchase could not be found for your account.", "warning")
    return redirect("/events")


@events_bp.route("/registration-confirmation/<reg_ref>")
@login_required
def registration_confirmation(reg_ref):
    """Show registration confirmation with QR code"""
    try:
        from app.events.models import EventRegistration
        from sqlalchemy import func
        
        registration = EventRegistration.query.filter_by(registration_ref=reg_ref).first()
        
        # Permission check - allow attendee, booker, or organizer
        if not registration:
            flash('Registration not found', 'danger')
            return redirect(url_for('events.my_registrations'))
        
        from app.events.permissions import can_manage_registration
        if not can_manage_registration(current_user, registration):
            flash('You do not have permission to view this registration', 'danger')
            return redirect(url_for('events.my_registrations'))

        # A pending paid registration is an obligation only, never an entry ticket.
        if registration.status != "confirmed" or registration.payment_status not in {"free", "paid"}:
            flash("This ticket has not been issued. Complete Wallet payment and wait for Events confirmation.", "warning")
            pending_event = db.session.get(Event, registration.event_id)
            if pending_event:
                return redirect(url_for("events.landing", identifier=pending_event.slug))
            return redirect("/events")
        
        # Try to get group data from session first (for immediate feedback)
        session_data = session.get('last_registration')
        group_registrations = None
        group_errors = []
        
        if session_data and session_data.get('registration', {}).get('registration_ref') == reg_ref:
            group_registrations = session_data.get('group_registrations')
            group_errors = session_data.get('errors', [])
        
        # If not in session, reconstruct from database
        if group_registrations is None and registration.group_booking_id:
            siblings = EventRegistration.query.filter_by(
                group_booking_id=registration.group_booking_id
            ).order_by(
                func.coalesce(EventRegistration.group_index, 0).asc()
            ).all()
            
            if len(siblings) > 1:
                group_registrations = [
                    EventService._registration_to_dict(r) for r in siblings
                ]
        
        # Generate QR code
        qr_code = EventService._generate_qr_code(registration.qr_token, registration.registration_ref)
        event = EventService.get_event(registration.event.slug)
        
        mail_configured = bool(current_app.config.get('MAIL_SERVER'))
        
        return render_template(
            'events/attendee/registration_confirmation.html',
            registration=EventService._registration_to_dict(registration),
            qr_code=qr_code,
            event=event,
            group_registrations=group_registrations,
            errors=group_errors,
            mail_configured=mail_configured
        )
    except Exception as e:
        logger.error(f"registration_confirmation error: {e}")
        flash('An error occurred while loading the confirmation page.', 'danger')
        return redirect(url_for('events.my_registrations'))


@events_bp.route("/event/<identifier>/attendees")
@login_required
def event_attendees(identifier):
    """Show attendees for an event (organizer only)"""
    event = EventService.get_event(identifier)
    if not event:
        return render_template('events/public/not_found.html', event_slug=identifier), 404

    # Check if user is organizer or system admin
    event_model = EventService.get_event_model(identifier)

    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        flash('You do not have permission to view attendees', 'danger')
        return redirect(url_for('events.landing', identifier=identifier))

    registrations = EventService.get_registrations_by_event(identifier)
    
    # Enrich with group info
    for reg in registrations:
        if reg.get('group_booking_id'):
            # Count siblings in this event
            sibling_count = sum(1 for r in registrations 
                               if r.get('group_booking_id') == reg['group_booking_id'])
            reg['group_size'] = sibling_count
        else:
            reg['group_size'] = 1
    
    # Get booker names for third-party registrations
    booker_ids = set(r.get('booked_by_user_id') for r in registrations if r.get('booked_by_user_id'))
    booker_names = {}
    if booker_ids:
        from app.identity.models.user import User
        bookers = User.query.filter(User.id.in_(booker_ids)).all()
        booker_names = {b.id: b.username or b.email for b in bookers}
    
    for reg in registrations:
        if reg.get('booked_by_user_id'):
            reg['booked_by_name'] = booker_names.get(reg['booked_by_user_id'], 'Unknown')
    
    # Get distinct groups for filter
    distinct_groups = {}
    for reg in registrations:
        if reg.get('group_booking_id'):
            gid = reg['group_booking_id']
            if gid not in distinct_groups:
                distinct_groups[gid] = reg.get('group_label', gid[:8])
    
    stats = {
        'total': len(registrations),
        'checked_in': len([r for r in registrations if r.get('status') == 'checked_in']),
        'confirmed': len([r for r in registrations if r.get('status') == 'confirmed']),
        'cancelled': len([r for r in registrations if r.get('status') == 'cancelled']),
    }

    return render_template(
        'events/organizer/attendees.html',
        event=event,
        registrations=registrations,
        stats=stats,
        booker_names=booker_names,
        distinct_groups=distinct_groups.items()
    )


@events_bp.route("/registration/<reg_ref>/cancel", methods=['POST'])
@login_required
def cancel_registration(reg_ref):
    """Cancel a registration"""
    from app.events.models import EventRegistration
    from app.events.permissions import can_manage_registration

    registration = EventRegistration.query.filter_by(registration_ref=reg_ref).first()
    if not registration:
        return jsonify({'success': False, 'error': 'Registration not found'}), 404

    # Use centralized permission check
    if not can_manage_registration(current_user, registration):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    success, error = EventService.cancel_registration(reg_ref, current_user.id)
    if success:
        return jsonify({'success': True, 'message': 'Registration cancelled successfully'})
    else:
        return jsonify({'success': False, 'error': error}), 400


@events_bp.route("/dismiss-email-reminder", methods=['POST'])
@login_required
def dismiss_email_reminder():
    """Dismiss the email configuration reminder"""
    session.pop('email_reminder_shown', None)
    return jsonify({'success': True})


@events_bp.route("/api/checkin", methods=['GET', 'POST'])
@login_required
def api_checkin():
    """JSON API for QR code check-in"""
    # Rate limiting: 60 requests per 60 seconds per user
    if not rate_limit(f"checkin:{current_user.id}", limit=60, window=60):
        return jsonify({'success': False, 'error': 'Too many requests. Please slow down.'}), 429

    # Extract token from POST JSON body or GET query param
    qr_token = None
    if request.method == 'POST':
        data = request.get_json()
        if data:
            qr_token = data.get('qr_token')
    else:
        qr_token = request.args.get('token')

    if not qr_token:
        return jsonify({'success': False, 'error': 'Missing qr_token parameter'}), 400

    success, message, attendee = EventService.check_in_attendee(qr_token, current_user.id)

    if success:
        return jsonify({'success': True, 'message': message, 'attendee': attendee})
    else:
        return jsonify({'success': False, 'error': message}), 400


@events_bp.route("/api/<event_slug>/checkin-stats")
@login_required
def api_checkin_stats(event_slug):
    """JSON API for real-time check-in stats (used by scanner dashboard)"""
    event = resolve_event(event_slug)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Permission check: only organizer or system admin
    if not (_is_event_owner(current_user, event) or is_system_admin(current_user)):
        return jsonify({'success': False, 'error': 'Forbidden'}), 403

    from app.events.models import EventRegistration

    # Total registered = confirmed + checked_in
    total_registered = EventRegistration.query.filter(
        EventRegistration.event_id == event.id,
        EventRegistration.status.in_(['confirmed', 'checked_in'])
    ).count()

    # Total checked in
    total_checked_in = EventRegistration.query.filter(
        EventRegistration.event_id == event.id,
        EventRegistration.status == 'checked_in'
    ).count()

    # Last 10 check-ins
    recent_qs = EventRegistration.query.filter(
        EventRegistration.event_id == event.id,
        EventRegistration.status == 'checked_in'
    ).order_by(EventRegistration.checked_in_at.desc()).limit(10).all()

    recent_checkins = []
    for reg in recent_qs:
        recent_checkins.append({
            'full_name': reg.full_name,
            'ticket_type': reg.ticket_type,
            'checked_in_at': reg.checked_in_at.isoformat() if reg.checked_in_at else None,
            'registration_ref': reg.registration_ref,
        })

    return jsonify({
        'success': True,
        'total_registered': total_registered,
        'total_checked_in': total_checked_in,
        'recent_checkins': recent_checkins,
    })


# ============================================================
# EVENT MODERATION ROUTES (Protected backend-driven state transitions)
# ============================================================

@events_bp.route("/<identifier>/approve", methods=['POST'])
@login_required
def approve_event(identifier):
    """Approve a pending event"""
    event_model = resolve_event(identifier)
    if not event_model:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    if not is_system_admin(current_user):
        return jsonify({'success': False, 'error': 'Only system administrators can approve events'}), 403

    try:
        event_model.status = 'published'
        event_model.approved_at = datetime.now(timezone.utc)
        event_model.approved_by_id = current_user.id

        db.session.commit()

        return jsonify({'success': True, 'message': f'Event "{event_model.name}" approved successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/<identifier>/reject", methods=['POST'])
@login_required
def reject_event(identifier):
    """Reject a pending event"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    has_perm, error = require_event_permission(current_user, event, 'reject')
    if not has_perm:
        return jsonify({'success': False, 'error': error}), 403

    # Require reason for rejection
    if request.is_json and not request.json.get('reason'):
        return jsonify({'success': False, 'error': 'Reason is required for rejection'}), 400

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        EventStatus.REJECTED,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event rejected'})


@events_bp.route("/<identifier>/suspend", methods=['POST'])
@login_required
def suspend_event(identifier):
    """Suspend a live event"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    has_perm, error = require_event_permission(current_user, event, 'suspend')
    if not has_perm:
        return jsonify({'success': False, 'error': error}), 403

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        EventStatus.SUSPENDED,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event suspended'})


@events_bp.route("/<identifier>/reactivate", methods=['POST'])
@login_required
def reactivate_event(identifier):
    """Reactivate a suspended event"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    has_perm, error = require_event_permission(current_user, event, 'reactivate')
    if not has_perm:
        return jsonify({'success': False, 'error': error}), 403

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        EventStatus.PUBLISHED,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event reactivated'})


@events_bp.route("/<identifier>/pause", methods=['POST'])
@login_required
def pause_event(identifier):
    """Pause a live event"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    has_perm, error = require_event_permission(current_user, event, 'pause')
    if not has_perm:
        return jsonify({'success': False, 'error': error}), 403

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        EventStatus.PAUSED,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event paused'})


@events_bp.route("/<identifier>/resume", methods=['POST'])
@login_required
def resume_event(identifier):
    """Resume a paused event"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    has_perm, error = require_event_permission(current_user, event, 'resume')
    if not has_perm:
        return jsonify({'success': False, 'error': error}), 403

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        EventStatus.PUBLISHED,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event resumed'})


@events_bp.route("/<identifier>/delete", methods=['POST'])
@login_required
def delete_event(identifier):
    """Delete an event (soft delete)"""
    from app.events.constants import EventStatus
    from app.events.permissions import require_event_permission

    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission
    ok, err = can_delete_event(current_user, event)
    if not ok:
        return jsonify({'success': False, 'error': err}), 403

    # Determine target status based on super admin
    target_status = EventStatus.DELETED if is_super_admin(current_user) else EventStatus.ARCHIVED

    # Change status
    success, error = EventService.change_event_status(
        identifier,
        target_status,
        current_user.id,
        reason=request.json.get('reason') if request.is_json else None,
        ip_address=request.remote_addr,
        user_agent=request.user_agent.string if request.user_agent else None
    )

    if not success:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'message': 'Event deleted'})


# ============================================================
# SYSTEM ADMIN ROUTES
# ============================================================

@events_bp.route("/admin/dashboard")
@login_required
def admin_dashboard():
    """Super admin dashboard"""
    if not is_system_admin(current_user):
        flash('Admin access required', 'danger')
        return redirect(url_for('events.list'))

    # Get dashboard data using the service
    dashboard_data = EventService.get_admin_dashboard_data()

    # Get pending events for approval
    pending_approval = Event.query.filter_by(status=EventStatus.PENDING_APPROVAL, is_deleted=False).order_by(
        Event.created_at.desc()).all()

    # Get recent events - order by status to show published and suspended first, then by creation date
    recent_events = Event.query.filter_by(is_deleted=False).order_by(Event.status.desc(),
                                                                     Event.created_at.desc()).limit(20).all()

    # Get category distribution
    categories = db.session.query(Event.category, func.count(Event.id)).filter_by(is_deleted=False).group_by(
        Event.category).all()

    return render_template('events/admin/dashboard.html',
                           total_events=dashboard_data.get('total_events', 0),
                           published_events=dashboard_data.get('published_events', 0),
                           pending_events=dashboard_data.get('pending_events', 0),
                           rejected_events=dashboard_data.get('rejected_events', 0),
                           total_registrations=dashboard_data.get('total_registrations', 0),
                           checked_in_registrations=dashboard_data.get('checked_in_registrations', 0),
                           pending_approval=pending_approval,
                           recent_events=recent_events,
                           categories=categories)


@events_bp.route("/admin/<identifier>/approve", methods=['POST'])
@login_required
def admin_approve(identifier):
    """Admin approve event"""
    from app.events.permissions import can_approve_event
    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404
    ok, err = can_approve_event(current_user, event)
    if not ok:
        return jsonify({'success': False, 'error': err}), 403

    previous_status = event.status
    # Approve moves the event to APPROVED (publishing is a separate action)
    event.status = EventStatus.APPROVED
    event.approved_at = datetime.now(timezone.utc)
    event.approved_by_id = current_user.id
    # Clear any rejection fields if they exist
    event.rejected_at = None
    event.rejection_reason = None

    db.session.commit()

    # Audit logging
    logger.info(
        f"MODERATION | approve | event={event.slug} | admin={current_user.id} "
        f"| previous_status={previous_status}"
    )

    return jsonify({'success': True, 'message': f'Event {event.name} approved'})


@events_bp.route("/admin/<identifier>/reject", methods=['POST'])
@login_required
def admin_reject(identifier):
    """Admin reject event"""
    from app.events.permissions import can_reject_event
    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404
    ok, err = can_reject_event(current_user, event)
    if not ok:
        return jsonify({'success': False, 'error': err}), 403
    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'error': 'No data provided'}), 400
    reason = data.get('reason', 'No reason provided')

    previous_status = event.status
    event.status = EventStatus.REJECTED
    event.rejected_at = datetime.now(timezone.utc)
    event.rejection_reason = reason
    # Clear any approval fields if they exist
    event.approved_at = None
    event.approved_by_id = None

    db.session.commit()

    # Audit logging
    logger.info(
        f"MODERATION | reject | event={event.slug} | admin={current_user.id} "
        f"| previous_status={previous_status} | reason={reason[:80]}"
    )

    return jsonify({'success': True, 'message': f'Event {event.name} rejected'})


@events_bp.route("/admin/<identifier>/suspend", methods=['POST'])
@login_required
def admin_suspend(identifier):
    """Suspend an active/published/approved event."""
    # FIX: fetch event FIRST, THEN check permissions
    event = resolve_event(identifier)
    if not event or event.is_deleted:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    ok, err = can_suspend_event(current_user, event)
    if not ok:
        return jsonify({'success': False, 'error': err}), 403

    data = request.get_json() or {}
    reason = data.get('reason', '').strip()
    duration = data.get('duration', '7d')

    if not reason:
        return jsonify({'success': False, 'error': 'Suspension reason is required'}), 400

    # Allow suspending published OR approved events
    allowed_statuses = (EventStatus.PUBLISHED.value, EventStatus.APPROVED.value if hasattr(EventStatus, 'APPROVED') else 'approved', 'published', 'approved')
    # Only allow suspending APPROVED or PUBLISHED events
    if event.status not in (EventStatus.APPROVED, EventStatus.PUBLISHED):
        return jsonify({'success': False, 'error': f'Cannot suspend an event with status "{event.status.value}"'}), 400

    previous_status = event.status
    event.status = EventStatus.SUSPENDED
    event.suspension_reason = reason
    event.suspension_duration = duration
    event.suspended_at = datetime.now(timezone.utc)
    event.suspended_by_id = current_user.id

    try:
        db.session.commit()
        logger.info(
            f"MODERATION | suspend | event={event.slug} | admin={current_user.id} "
            f"| previous_status={previous_status} | duration={duration} | reason={reason[:80]}"
        )
        return jsonify({'success': True, 'message': f'Event "{event.name}" suspended ({duration})'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"admin_suspend error: {e}")
        return jsonify({'success': False, 'error': 'Database error'}), 500


@events_bp.route("/admin/<identifier>/deactivate", methods=['POST'])
@login_required
def admin_deactivate(identifier):
    """Deactivate an event - disabled but NOT deleted."""
    # FIX: fetch event FIRST
    event = resolve_event(identifier)
    if not event or event.is_deleted:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Use pause-level permission for deactivation semantics
    ok, err = can_pause_event(current_user, event)
    if not ok and not is_system_admin(current_user):
        return jsonify({'success': False, 'error': err or 'Only admins can deactivate events'}), 403

    data = request.get_json() or {}
    reason = data.get('reason', '').strip()
    if not reason:
        return jsonify({'success': False, 'error': 'Deactivation reason is required'}), 400

    # Disallow deactivating terminal states
    if event.status in (EventStatus.ARCHIVED, EventStatus.DELETED):
        return jsonify({'success': False, 'error': f'Event is already "{event.status.value}"'}), 400

    # Represent deactivation using PAUSED state, with separate audit fields
    event.status = EventStatus.PAUSED
    event.deactivation_reason = reason
    event.deactivated_at = datetime.now(timezone.utc)
    event.deactivated_by_id = current_user.id

    try:
        db.session.commit()
        logger.info(
            f"MODERATION | deactivate | event={event.slug} | admin={current_user.id} "
            f"| reason={reason[:80]}"
        )
        return jsonify({'success': True, 'message': f'Event "{event.name}" deactivated'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"admin_deactivate error: {e}")
        return jsonify({'success': False, 'error': 'Database error'}), 500


@events_bp.route("/admin/<identifier>/takedown", methods=['POST'])
@login_required
def admin_takedown(identifier):
    """Policy takedown - severe enforcement, compliance logged."""
    # FIX: fetch event FIRST
    event = resolve_event(identifier)
    if not event or event.is_deleted:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    ok, err = can_takedown_event(current_user, event)
    if not ok:
        return jsonify({'success': False, 'error': err}), 403

    data = request.get_json() or {}
    category = data.get('category', '').strip()
    reason = data.get('reason', '').strip()
    notify_organiser = data.get('notify_organiser', True)

    if not category:
        return jsonify({'success': False, 'error': 'Violation category is required'}), 400
    if not reason:
        return jsonify({'success': False, 'error': 'Detailed reason is required'}), 400

    VALID_CATEGORIES = {
        'fraud', 'illegal_activity', 'hate_speech',
        'misinformation', 'spam', 'copyright', 'other'
    }
    if category not in VALID_CATEGORIES:
        return jsonify({'success': False, 'error': 'Invalid violation category'}), 400

    event.takedown_reason = reason
    event.takedown_category = category
    event.taken_down_at = datetime.now(timezone.utc)
    event.taken_down_by_id = current_user.id
    event.status = EventStatus.ARCHIVED
    event.rejection_reason = f"[POLICY TAKEDOWN - {category.upper()}] {reason}"
    event.is_deleted = True
    event.deleted_at = datetime.now(timezone.utc)
    event.deleted_by_id = current_user.id

    try:
        db.session.commit()
        logger.warning(
            f"COMPLIANCE | takedown | event={event.slug} | admin={current_user.id} "
            f"| category={category} | notify={notify_organiser} | reason={reason[:120]}"
        )
        return jsonify({
            'success': True,
            'message': f'Event "{event.name}" taken down for policy violation ({category})'
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"admin_takedown error: {e}")
        return jsonify({'success': False, 'error': 'Database error'}), 500


@events_bp.route("/admin/<identifier>/publish", methods=['POST'])
@login_required
def admin_publish(identifier):
    """Publish an approved event."""
    event = EventService.get_event_model(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    if not is_system_admin(current_user):
        return jsonify({'success': False, 'error': 'Admin access required'}), 403

    # Only allow publish from APPROVED
    if event.status != EventStatus.APPROVED:
        return jsonify({'success': False, 'error': f'Cannot publish event with status "{event.status.value}"'}), 400

    previous_status = event.status
    event.status = EventStatus.PUBLISHED
    event.approved_at = event.approved_at or datetime.now(timezone.utc)
    event.approved_by_id = event.approved_by_id or current_user.id

    try:
        db.session.commit()
        logger.info(
            f"MODERATION | publish | event={event.slug} | admin={current_user.id} "
            f"| previous_status={previous_status}"
        )
        return jsonify({'success': True, 'message': f'Event "{event.name}" published'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/admin/<identifier>/restore", methods=['POST'])
@login_required
def admin_restore(identifier):
    """
    Restore a suspended event back to active - only for super_admin and owner.
    Clears suspension fields.
    """
    if not is_system_admin(current_user):
        return jsonify({'success': False, 'error': 'Unauthorized - Super Admin access required'}), 403

    event = resolve_event(identifier)
    if not event or event.is_deleted:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    if event.status != EventStatus.SUSPENDED:
        return jsonify({'success': False, 'error': f'Event is not suspended (current: {event.status})'}), 400

    event.status = EventStatus.PUBLISHED
    event.suspension_reason = None
    event.suspension_duration = None
    event.suspended_at = None
    event.suspended_by_id = None

    try:
        db.session.commit()
        logger.info(
            f"MODERATION | restore | event={event.slug} | admin={current_user.id}"
        )
        return jsonify({'success': True, 'message': f'Event "{event.name}" reinstated as active'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"admin_restore error: {e}")
        return jsonify({'success': False, 'error': 'Database error'}), 500


@events_bp.route("/admin/<identifier>/resume", methods=['POST'])
@login_required
def admin_resume(identifier):
    """
    Resume a paused event back to published - admin/moderator endpoint.
    """
    if not is_system_admin(current_user):
        return jsonify({'success': False, 'error': 'Unauthorized - Admin access required'}), 403

    event = resolve_event(identifier)
    if not event or event.is_deleted:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    if event.status != EventStatus.PAUSED:
        return jsonify({'success': False, 'error': f'Event is not paused (current: {event.status})'}), 400

    event.status = EventStatus.PUBLISHED

    try:
        db.session.commit()
        logger.info(
            f"MODERATION | resume | event={event.slug} | admin={current_user.id}"
        )
        return jsonify({'success': True, 'message': f'Event "{event.name}" resumed'})
    except Exception as e:
        db.session.rollback()
        logger.error(f"admin_resume error: {e}")
        return jsonify({'success': False, 'error': 'Database error'}), 500


@events_bp.route("/admin/events")
@login_required
def admin_events():
    """View all events as admin or moderator with status filtering."""
    # Allow moderators as well as admins
    if not (is_system_admin(current_user) or current_user.has_global_role('moderator')):
        return redirect(url_for('events.list'))

    raw_status = request.args.get('status', 'all')

    # Normalize: strip the "EventStatus." prefix that templates sometimes
    # produce when they accidentally use str(EventStatus.X) instead of
    # EventStatus.X.value.  e.g. "EventStatus.APPROVED" â†’ "approved"
    # This handles the root-cause fix; sanitize_status handles the rest.
    normalized = raw_status
    if normalized.startswith("EventStatus."):
        # "EventStatus.APPROVED" â†’ "APPROVED" â†’ try to match enum by name
        enum_name = normalized.split(".", 1)[1]  # "APPROVED"
        try:
            normalized = EventStatus[enum_name].value  # "approved"
        except KeyError:
            logger.warning(
                f"admin_events: unknown enum name '{enum_name}' in query param "
                f"'{raw_status}' - showing all events"
            )
            normalized = "all"

    if normalized == "all":
        events = Event.query.filter_by(is_deleted=False).order_by(
            Event.created_at.desc()
        ).all()
        current_filter = "all"
    elif normalized == "taken_down":
        # Special admin view: items that were taken down (archived due to policy)
        # Criteria: status=ARCHIVED, is_deleted=True, takedown_category is not NULL
        events = (
            Event.query
            .filter(
                Event.status == EventStatus.ARCHIVED,
                Event.is_deleted.is_(True),
                Event.takedown_category.isnot(None)
            )
            .order_by(Event.created_at.desc())
            .all()
        )
        current_filter = "taken_down"
    else:
        # sanitize_status maps lowercase values ("approved") to the DB string
        sanitized_status = EventService.sanitize_status(normalized)
        events = Event.query.filter_by(
            status=sanitized_status, is_deleted=False
        ).order_by(Event.created_at.desc()).all()
        current_filter = sanitized_status  # always a clean lowercase string

    # Build a clean status â†’ label map so the template never needs to
    # construct URLs from enum objects directly.
    status_options = {s.value: s.value.replace("_", " ").title()
                      for s in EventStatus}

    # Build counts for tabs including a dedicated 'taken_down' bucket
    try:
        count_all = Event.query.filter_by(is_deleted=False).count()
        def cnt(status):
            return Event.query.filter_by(status=status, is_deleted=False).count()
        counts = {
            'all': count_all,
            'published': cnt(EventStatus.PUBLISHED),
            'approved': cnt(EventStatus.APPROVED),
            'pending_approval': cnt(EventStatus.PENDING_APPROVAL),
            'suspended': cnt(EventStatus.SUSPENDED),
            'paused': cnt(EventStatus.PAUSED),
            'rejected': cnt(EventStatus.REJECTED),
            'completed': cnt(EventStatus.COMPLETED),
            'cancelled': cnt(EventStatus.CANCELLED),
            'archived': cnt(EventStatus.ARCHIVED),
            'taken_down': (
                Event.query
                .filter(
                    Event.status == EventStatus.ARCHIVED,
                    Event.is_deleted.is_(True),
                    Event.takedown_category.isnot(None)
                )
                .count()
            ),
        }
    except Exception:
        counts = {}

    # Audit log for moderator viewing
    if current_user.has_global_role('moderator'):
        from app.audit.comprehensive_audit import AuditService
        AuditService.security(
            event_type="moderator_view_events",
            severity="info",
            description=f"Moderator {current_user.id} viewed all events (filter={current_filter})",
            user_id=current_user.id,
            ip_address=request.remote_addr,
        )

    return render_template(
        'events/admin/events.html',
        events=events,
        current_filter=current_filter,  # always a clean lowercase string
        status_options=status_options,  # {"approved": "Approved", ...}
        counts=counts,
        is_moderator=current_user.has_global_role('moderator'),
    )


@events_bp.route("/api/admin/stats")
@login_required
def api_admin_stats():
    """JSON API for admin dashboard stats - used by the super admin panel."""
    if not is_system_admin(current_user):
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    try:
        data = EventService.get_admin_dashboard_data()
        logger.info(f"API admin stats: {data}")
        return jsonify({
            "success": True,
            "total_events": data.get('total_events', 0),
            "published_events": data.get('published_events', 0),
            "pending_events": data.get('pending_events', 0),
            "rejected_events": data.get('rejected_events', 0),
            "total_registrations": data.get('total_registrations', 0),
            "checked_in_registrations": data.get('checked_in_registrations', 0)
        })
    except Exception as e:
        logger.error(f"api_admin_stats error: {e}")
        return jsonify({"success": False, "error": "Could not load stats"}), 500


@events_bp.route("/api/admin/pending-events")
@login_required
def api_pending_events():
    """JSON API for pending events list - used by the owner dashboard."""
    if not is_system_admin(current_user):
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    try:
        pending_events = Event.query.filter_by(status=EventStatus.PENDING_APPROVAL).order_by(
            Event.created_at.desc()).all()
        events_data = []
        for event in pending_events:
            events_data.append({
                'name': event.name,
                'slug': event.slug,
                'city': event.city,
                'organizer_id': event.organizer_id,
                'organizer_name': event.organizer.username if event.organizer else f"User {event.organizer_id}"
            })
        return jsonify({"success": True, "events": events_data})
    except Exception as e:
        logger.error(f"api_pending_events error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@events_bp.route("/<identifier>/add-ticket-type", methods=['POST'])
@login_required
def add_ticket_type(identifier):
    """Add a new ticket type to an event"""
    event = EventService.get_event(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    event_model = EventService.get_event_model(identifier)


    if not event_model or not _is_event_owner(current_user, event_model):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'}), 400

        # Call service to add ticket type
        ticket_type, error = EventService.add_ticket_type(identifier, data, current_user.id)

        if error:
            return jsonify({'success': False, 'error': error}), 400

        return jsonify({'success': True, 'ticket_type': ticket_type})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/<identifier>/assign-service", methods=['POST'])
@login_required
def assign_service_to_attendee_route(identifier):
    """Assign accommodation or transport to an attendee"""
    event = EventService.get_event(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check if user is organizer or system admin
    event_model = EventService.get_event_model(identifier)

    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'error': 'No data provided'}), 400

    attendee_id = data.get('attendee_id')
    booking_type = data.get('booking_type')  # 'accommodation' or 'transport'
    booking_id = data.get('booking_id')

    if not attendee_id or not booking_type or not booking_id:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400

    if booking_type not in ['accommodation', 'transport', 'meal']:
        return jsonify({'success': False, 'error': 'Invalid booking type'}), 400

    result, error = EventService.assign_service_to_attendee(
        attendee_id=attendee_id,
        identifier=identifier,
        booking_type=booking_type,
        booking_id=booking_id,
        managed_by=current_user.id
    )

    if error:
        return jsonify({'success': False, 'error': error}), 400

    return jsonify({'success': True, 'assignment': result, 'message': f'{booking_type.title()} assigned successfully'})


@events_bp.route("/<identifier>/assignments")
@login_required
def get_event_assignments(identifier):
    """Get all assignments for an event"""
    event = EventService.get_event(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check if user is organizer or system admin
    event_model = EventService.get_event_model(identifier)

    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403

    assignments = EventService.get_event_assignments(identifier)
    return jsonify({'success': True, 'assignments': assignments})


@events_bp.route("/<identifier>/available-bookings/<booking_type>")
@login_required
def get_available_bookings(identifier, booking_type):
    """Get available bookings (accommodation/transport) for an event's city"""
    event = EventService.get_event(identifier)
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    city = event.get('city')
    if not city:
        return jsonify({'success': False, 'error': 'Event city not specified'}), 400

    bookings = []

    if booking_type == 'accommodation':
        try:
            from app.accommodation.models.booking import AccommodationBooking
            from app.accommodation.models.property import Property

            # Get properties in the event city
            properties = Property.query.filter_by(city=city, is_active=True).all()
            property_ids = [p.id for p in properties]

            if property_ids:
                # Get available bookings for these properties
                acc_bookings = AccommodationBooking.query.filter(
                    AccommodationBooking.property_id.in_(property_ids),
                    AccommodationBooking.status.in_(['confirmed', 'pending'])
                ).all()

                for booking in acc_bookings:
                    bookings.append({
                        'id': booking.id,
                        'type': 'accommodation',
                        'name': f"{booking.property.name} - {booking.room_type or 'Room'}",
                        'guest_name': booking.guest_name or f"Guest #{booking.user_id}",
                        'check_in': booking.check_in.isoformat() if booking.check_in else None,
                        'check_out': booking.check_out.isoformat() if booking.check_out else None,
                    })
        except ImportError:
            logger.warning("Accommodation module not available")
        except Exception as e:
            logger.error(f"Error fetching accommodation bookings: {e}")

    elif booking_type == 'transport':
        try:
            from app.transport.models import Booking as TransportBooking

            # Get transport bookings (simplified - you may want to filter by route/location)
            transport_bookings = TransportBooking.query.filter(
                TransportBooking.status.in_(['confirmed', 'pending'])
            ).all()

            for booking in transport_bookings:
                bookings.append({
                    'id': booking.id,
                    'type': 'transport',
                    'name': f"{booking.vehicle_type or 'Vehicle'} - {booking.pickup_location} to {booking.dropoff_location}",
                    'guest_name': f"User #{booking.user_id}",
                    'pickup_time': booking.pickup_time.isoformat() if booking.pickup_time else None,
                })
        except ImportError:
            logger.warning("Transport module not available")
        except Exception as e:
            logger.error(f"Error fetching transport bookings: {e}")

    return jsonify({'success': True, 'bookings': bookings})


@events_bp.route("/<identifier>/staff")
@login_required
def event_staff(identifier):
    """Manage event staff"""
    event = EventService.get_event(identifier)
    if not event:
        return render_template('events/public/not_found.html', event_slug=identifier), 404

    # Check permission
    event_model = EventService.get_event_model(identifier)

    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        flash('Only event organizers can manage staff', 'danger')
        return redirect(url_for('events.landing', identifier=identifier))

    from app.events.models import EventRole
    from app.events.permissions import EVENT_STAFF_ROLE_PERMISSIONS, GUEST_OPERATIONS_PERMISSION_GROUPS
    
    event_model = EventService.get_event_model(identifier)
    staff = EventRole.query.filter_by(
        event_id=event_model.id, is_active=True
    ).all() if event_model else []

    # Build permission descriptions for UI
    permission_descriptions = {}
    for group_name, perms in GUEST_OPERATIONS_PERMISSION_GROUPS.items():
        for perm in perms:
            # Humanize: replace dots with spaces, title case
            permission_descriptions[perm] = perm.replace('.', ' ').replace('_', ' ').title()

    # Convert sets to lists for JSON serialization
    role_permissions_json = {role: [*perms] for role, perms in EVENT_STAFF_ROLE_PERMISSIONS.items()}

    # Role choices for dropdown
    role_choices = [
        ('co_organizer', 'Co-Organizer'),
        ('operations_manager', 'Operations Manager'),
        ('accommodation_manager', 'Accommodation Manager'),
        ('transport_manager', 'Transport Manager'),
        ('guest_services_manager', 'Guest Services Manager'),
        ('finance_manager', 'Finance Manager'),
        ('steward', 'Steward'),
        ('volunteer', 'Volunteer'),
    ]

    return render_template(
        'events/admin/staff.html',
        event=event,
        staff=staff,
        role_permissions=role_permissions_json,
        permission_descriptions=permission_descriptions,
        role_choices=role_choices
    )


# ============================================================================
# STAFF MANAGEMENT ENDPOINTS (for event_staff template)
# ============================================================================

@events_bp.route("/<identifier>/staff-dashboard", methods=['GET'])
@login_required
def staff_dashboard(identifier):
    """Alias for event_staff - used by template"""
    return redirect(url_for('events.event_staff', identifier=identifier))


@events_bp.route("/<identifier>/staff/search-users", methods=['GET'])
@login_required
@csrf.exempt
def search_users(identifier):
    """Search users for staff assignment"""
    query = request.args.get('q', '').strip()
    if not query or len(query) < 2:
        return jsonify({'users': []})
    
    # Check permission
    event_model = EventService.get_event_model(identifier)
    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        return jsonify({'users': []})
    
    from app.identity.models.user import User
    from sqlalchemy import or_
    
    users = User.query.filter(
        or_(
            User.username.ilike(f'%{query}%'),
            User.email.ilike(f'%{query}%')
        )
    ).limit(10).all()
    
    return jsonify({
        'users': [{'email': u.email, 'username': u.username} for u in users]
    })


@events_bp.route("/<identifier>/staff", methods=['POST'])
@login_required
@csrf.exempt
def update_staff(identifier):
    """Add or update staff member"""
    # Debug: log raw request data
    raw_data = request.get_data(as_text=True)
    current_app.logger.debug(f"update_staff raw request data: {raw_data}")
    current_app.logger.debug(f"Content-Type: {request.content_type}")
    
    data = request.get_json(silent=True)
    if not data:
        # Try form data as fallback
        if request.form:
            data = request.form.to_dict()
            current_app.logger.debug(f"Using form data: {data}")
        else:
            current_app.logger.warning(f"Empty request body for update_staff. Raw: {raw_data}")
            return jsonify({'success': False, 'error': 'No data provided'}), 400
    
    event_model = EventService.get_event_model(identifier)
    if not event_model or not (_is_event_owner(current_user, event_model) or is_system_admin(current_user)):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    email = data.get('email', '').strip().lower()
    title = data.get('title', '').strip()
    role = data.get('role', '').strip()
    permissions = data.get('permissions', [])
    staff_id = data.get('staff_id')
    
    if not email or not role:
        return jsonify({'success': False, 'error': 'Email and role required'}), 400
    
    from app.events.models import EventRole
    from app.identity.models.user import User
    from app.notifications.services import NotificationService
    from app.notifications.models import NotificationType, NotificationChannel
    
    user = User.query.filter_by(email=email).first()
    if not user:
        # Auto-create user account
        import secrets
        user = User(
            email=email,
            username=email.split('@')[0],
            password_hash=secrets.token_urlsafe(32),
            is_active=True
        )
        db.session.add(user)
        db.session.flush()
    
    try:
        is_new_staff = False
        if staff_id:
            # Update existing
            staff = EventRole.query.get_or_404(staff_id)
            if staff.event_id != event_model.id:
                return jsonify({'success': False, 'error': 'Staff not found for this event'}), 404
            
            old_role = staff.role
            old_title = staff.title
            old_permissions = staff.permissions
            
            staff.title = title
            staff.role = role
            staff.permissions = permissions
            
            notification_type = NotificationType.EVENT_STAFF_UPDATED
            action = "updated"
        else:
            # Add new - check if already active staff
            existing = EventRole.query.filter_by(
                event_id=event_model.id, user_id=user.id, is_active=True
            ).first()
            if existing:
                return jsonify({'success': False, 'error': 'User is already staff for this event'}), 400
            
            # Check for inactive record with same role (due to unique constraint on event_id, user_id, role)
            inactive_staff = EventRole.query.filter_by(
                event_id=event_model.id, user_id=user.id, role=role, is_active=False
            ).first()
            
            if inactive_staff:
                # Reactivate existing inactive record
                inactive_staff.title = title
                inactive_staff.permissions = permissions
                inactive_staff.assigned_by_id = current_user.id
                inactive_staff.is_active = True
                staff = inactive_staff
                is_new_staff = True  # Treat as new for notification purposes
                notification_type = NotificationType.EVENT_STAFF_ADDED
                action = "added"
            else:
                staff = EventRole(
                    event_id=event_model.id,
                    user_id=user.id,
                    role=role,
                    title=title,
                    permissions=permissions,
                    assigned_by_id=current_user.id,
                    is_active=True
                )
                db.session.add(staff)
                
                is_new_staff = True
                notification_type = NotificationType.EVENT_STAFF_ADDED
                action = "added"
        
        db.session.commit()
        
        # Send notification to the staff member
        try:
            event_name = event_model.name if hasattr(event_model, 'name') else str(event_model)
            event_slug = event_model.slug if hasattr(event_model, 'slug') else identifier
            
            # Generate absolute URL for email links
            staff_dashboard_url = url_for('events.staff_dashboard', identifier=event_slug, _external=True)
            event_home_url = url_for('events.landing', identifier=event_slug, _external=True)
            
            if is_new_staff:
                message = (
                    f"Congratulations! You have been selected to act as {role.replace('_', ' ').title()}"
                    f"{f' ({title})' if title else ''} for the event \"{event_name}\". "
                    f"Kindly log in at the staff portal to perform your duties."
                )
            else:
                message = (
                    f"Your staff role for the event \"{event_name}\" has been updated. "
                    f"You are now {role.replace('_', ' ').title()}"
                    f"{f' ({title})' if title else ''}. "
                    f"Please log in at the staff portal to review your updated permissions and duties."
                )
            
            current_app.logger.info(f"Sending staff notification: type={notification_type}, action={action}, user_id={user.id}, email={user.email}")
            
            NotificationService.send(
                user_id=user.id,
                notification_type=notification_type,
                title=f"Staff Role {action.title()}: {event_name}",
                message=message,
                data={
                    'event_id': event_model.id,
                    'event_name': event_name,
                    'event_slug': event_slug,
                    'role': role,
                    'title': title,
                    'permissions': permissions,
                    'action': action,
                },
                channels=[NotificationChannel.IN_APP, NotificationChannel.EMAIL],
                link=staff_dashboard_url,
                priority='normal',
                module='events',
            )
            current_app.logger.info(f"Staff notification sent successfully")
        except Exception as notify_error:
            current_app.logger.warning(f"Failed to send staff notification: {notify_error}")
        
        return jsonify({
            'success': True, 
            'message': f'Staff {action} successfully',
            'staff': {
                'id': staff.id,
                'email': user.email,
                'username': user.username,
                'role': staff.role,
                'title': staff.title,
                'permissions': staff.permissions,
                'is_new': is_new_staff,
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/staff/<int:staff_id>/remove", methods=['POST'])
@login_required
@csrf.exempt
def remove_staff(staff_id):
    """Remove staff member from event"""
    from app.events.models import EventRole
    from app.notifications.services import NotificationService
    from app.notifications.models import NotificationType, NotificationChannel

    staff = EventRole.query.get_or_404(staff_id)
    event = EventService.get_event_model_by_id(staff.event_id)

    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404

    # Check permission - use the is_system_admin function defined at the top of the file
    if not (_is_event_owner(current_user, event) or is_system_admin(current_user)):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    # Get user info before deactivating
    user = staff.user
    event_name = event.name if hasattr(event, 'name') else str(event)
    event_slug = event.slug if hasattr(event, 'slug') else None
    
    # Generate absolute URL for email links
    event_home_url = url_for('events.landing', identifier=event_slug, _external=True) if event_slug else url_for('events.list', _external=True)

    try:
        staff.is_active = False
        db.session.commit()
        
        # Send notification to the removed staff member
        try:
            message = (
                f"You have been removed from your role as {staff.role.replace('_', ' ').title()}"
                f"{f' ({staff.title})' if staff.title else ''} for the event \"{event_name}\". "
                f"Your access to the staff portal for this event has been revoked. "
                f"If you believe this is an error, please contact the event organizer."
            )
            
            NotificationService.send(
                user_id=user.id,
                notification_type=NotificationType.EVENT_STAFF_REMOVED,
                title=f"Staff Role Removed: {event_name}",
                message=message,
                data={
                    'event_id': event.id,
                    'event_name': event_name,
                    'event_slug': event_slug,
                    'role': staff.role,
                    'title': staff.title,
                },
                channels=[NotificationChannel.IN_APP, NotificationChannel.EMAIL],
                link=event_home_url,
                priority='normal',
                module='events',
            )
        except Exception as notify_error:
            current_app.logger.warning(f"Failed to send staff removal notification: {notify_error}")
        
        return jsonify({'success': True, 'message': 'Staff member removed successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/admin/debug/events")
@login_required
def admin_debug_events():
    """Debug endpoint to list all events with their statuses"""
    import os
    if os.getenv('FLASK_ENV', 'production') == 'production' and \
            not os.getenv('ENABLE_DEBUG_ENDPOINTS', '').lower() == 'true':
        return jsonify({"success": False, "error": "Not available"}), 404

    if not is_system_admin(current_user):
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    try:
        events = Event.query.all()
        events_data = []
        for event in events:
            events_data.append({
                'id': event.id,
                'slug': event.slug,
                'name': event.name,
                'status': event.status,
                'is_deleted': event.is_deleted,
                'created_at': event.created_at.isoformat() if event.created_at else None,
                'organizer_id': event.organizer_id
            })

        # Count by status
        status_counts = {}
        for event in events:
            status = event.status
            status_counts[status] = status_counts.get(status, 0) + 1

        return jsonify({
            "success": True,
            "events": events_data,
            "counts": status_counts,
            "total": len(events)
        })
    except Exception as e:
        logger.error(f"admin_debug_events error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@events_bp.route("/admin/debug/counts")
@login_required
def admin_debug_counts():
    """Quick debug endpoint for event counts"""
    import os
    if os.getenv('FLASK_ENV', 'production') == 'production' and \
            not os.getenv('ENABLE_DEBUG_ENDPOINTS', '').lower() == 'true':
        return jsonify({"success": False, "error": "Not available"}), 404

    if not is_system_admin(current_user):
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    try:
        from sqlalchemy import func
        counts = {
            'total': Event.query.filter_by(is_deleted=False).count(),
            'published': Event.query.filter_by(status=EventStatus.PUBLISHED, is_deleted=False).count(),
            'pending': Event.query.filter_by(status=EventStatus.PENDING_APPROVAL, is_deleted=False).count(),
            'rejected': Event.query.filter_by(status=EventStatus.REJECTED, is_deleted=False).count(),
            'suspended': Event.query.filter_by(status=EventStatus.SUSPENDED, is_deleted=False).count(),
            # Handle legacy 'deactivated' status separately
            'deactivated': Event.query.filter(
                Event.status == 'deactivated',
                Event.is_deleted == False
            ).count(),
            'archived': Event.query.filter_by(status=EventStatus.ARCHIVED, is_deleted=False).count(),
        }

        # Registration counts
        from app.events.models import EventRegistration
        reg_counts = {
            'total': EventRegistration.query.count(),
            'checked_in': EventRegistration.query.filter_by(status='checked_in').count(),
        }

        return jsonify({
            "success": True,
            "event_counts": counts,
            "registration_counts": reg_counts
        })
    except Exception as e:
        logger.error(f"admin_debug_counts error: {e}")


# ============================================================================
# MODERATOR ROUTES
# ============================================================================

@events_bp.route("/moderate")
@login_required
@require_moderator
def moderate():
    """Show all events for moderators (same data as admin view)"""
    
    # Use the same query as admin_events - show all non-deleted events
    events = Event.query.filter_by(is_deleted=False).order_by(
        Event.created_at.desc()
    ).all()
    
    # Build status options and counts (same as admin_events)
    status_options = {s.value: s.value.replace("_", " ").title()
                      for s in EventStatus}
    
    try:
        count_all = Event.query.filter_by(is_deleted=False).count()
        def cnt(status):
            return Event.query.filter_by(status=status, is_deleted=False).count()
        counts = {
            'all': count_all,
            'published': cnt(EventStatus.PUBLISHED),
            'approved': cnt(EventStatus.APPROVED),
            'pending_approval': cnt(EventStatus.PENDING_APPROVAL),
            'suspended': cnt(EventStatus.SUSPENDED),
            'paused': cnt(EventStatus.PAUSED),
            'rejected': cnt(EventStatus.REJECTED),
            'completed': cnt(EventStatus.COMPLETED),
            'cancelled': cnt(EventStatus.CANCELLED),
            'archived': cnt(EventStatus.ARCHIVED),
            'taken_down': (
                Event.query
                .filter(
                    Event.status == EventStatus.ARCHIVED,
                    Event.is_deleted.is_(True),
                    Event.takedown_category.isnot(None)
                )
                .count()
            ),
        }
    except Exception:
        counts = {}
    
    # Audit log for moderator viewing
    from app.audit.comprehensive_audit import AuditService
    AuditService.security(
        event_type="moderator_view_events",
        severity="info",
        description=f"Moderator {current_user.id} viewed all events via moderate route",
        user_id=current_user.id,
        ip_address=request.remote_addr,
    )
    
    return render_template(
        'events/admin/events.html',
        events=events,
        current_filter='all',
        status_options=status_options,
        counts=counts,
        is_moderator=True,
    )


@events_bp.route("/moderate/<int:id>")
@login_required
@require_moderator
def moderate_detail(id):
    """Show single event for moderation review"""
    
    event = Event.query.get_or_404(id)
    
    return render_template('events/moderate_detail.html', event=event)


@events_bp.route("/moderate/<int:id>/<action>", methods=['POST'])
@login_required
@require_moderator
def moderate_action(id, action):
    """Approve, reject, or flag an event"""
    
    event = Event.query.get_or_404(id)
    
    if action == 'approve':
        if can_approve_event(current_user, event):
            event.status = EventStatus.PUBLISHED
            event.approved_at = datetime.now(timezone.utc)
            event.approved_by_id = current_user.id
            db.session.commit()
            flash('Event approved successfully.', 'success')
        else:
            flash('You do not have permission to approve this event.', 'danger')
    
    elif action == 'reject':
        if can_reject_event(current_user, event):
            reason = request.form.get('reason', '').strip()
            if not reason:
                flash('Rejection reason is required.', 'warning')
                return redirect(url_for('events.moderate_detail', id=id))
            
            event.status = EventStatus.REJECTED
            event.rejected_at = datetime.now(timezone.utc)
            event.rejection_reason = reason
            db.session.commit()
            flash('Event rejected successfully.', 'success')
        else:
            flash('You do not have permission to reject this event.', 'danger')
    
    elif action == 'flag':
        from app.admin.services import create_flag
        reason = request.form.get('reason', '').strip()
        priority = request.form.get('priority', 'medium')
        
        if not reason:
            flash('Reason required for flagging.', 'warning')
            return redirect(url_for('events.moderate_detail', id=id))
        
        ok, flag = create_flag(
            user=current_user,
            entity_type='event',
            entity_id=id,
            reason=reason,
            priority=priority
        )
        
        if ok:
            flash(f'Event flagged for review (Priority: {priority})', 'warning')
        else:
            flash(f'Failed to flag: {flag}', 'danger')
    
    return redirect(url_for('events.moderate'))


# ============================================================================
# CONTACT ORGANIZER ROUTES
# ============================================================================

@events_bp.route("/<int:event_id>/contact-organizer", methods=['POST'])
@login_required
def contact_organizer(event_id):
    """Send a message to event organizer"""
    try:
        from app.events.models import Event, OrganizerMessage
        from app.identity.models.user import User

        data = request.get_json()
        message_text = data.get('message')
        
        if not message_text:
            return jsonify({'success': False, 'error': 'Message is required'}), 400
        
        event = db.session.get(Event, event_id)
        if not event:
            return jsonify({'success': False, 'error': 'Event not found'}), 404
        
        # Save message to database
        new_message = OrganizerMessage(
            event_id=event_id,
            user_id=current_user.id,
            message=message_text,
            status='unread'
        )
        db.session.add(new_message)
        db.session.commit()
        
        # Send email to organizer (via unified notification EmailHandler)
        from app.notifications.models import (
            Notification as _Notification,
            NotificationType,
            NotificationChannel,
            NotificationModule,
            NotificationStatus,
        )
        from app.notifications.channel_handlers.email import EmailHandler

        # Determine the primary contact
        contact_user_id = event.current_owner_id if event.current_owner_type == 'individual' else (event.original_creator_id or event.organizer_id)
        organizer = db.session.get(User, contact_user_id) if contact_user_id else None
        if organizer and organizer.email:
            organizer_html = render_template('email/organizer_message.html',
                event_name=event.name,
                user_name=current_user.username or current_user.email,
                user_email=current_user.email,
                message=message_text
            )
            EmailHandler().deliver(
                _Notification(
                    user_id=organizer.id,
                    email=organizer.email,
                    type=NotificationType.MESSAGE_NOTIFICATION,
                    channel=NotificationChannel.EMAIL,
                    module=NotificationModule.EVENTS,
                    status=NotificationStatus.PENDING,
                    subject=f"[AFCON360] New message about {event.name}",
                    body=organizer_html,
                    priority='normal',
                ),
                {'email': organizer.email, 'user_id': organizer.id},
            )

        # Send confirmation to user (via unified notification EmailHandler)
        confirm_html = render_template('email/message_confirmation.html',
            event_name=event.name,
            user_name=current_user.username or current_user.email
        )
        EmailHandler().deliver(
            _Notification(
                user_id=current_user.id,
                email=current_user.email,
                type=NotificationType.MESSAGE_NOTIFICATION,
                channel=NotificationChannel.EMAIL,
                module=NotificationModule.EVENTS,
                status=NotificationStatus.PENDING,
                subject=f"[AFCON360] Your message to {event.name} was sent",
                body=confirm_html,
                priority='normal',
            ),
            {'email': current_user.email, 'user_id': current_user.id},
        )

        return jsonify({'success': True, 'message': 'Message sent to organizer'})
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error contacting organizer: {e}")
        return jsonify({'success': False, 'error': 'Failed to send message'}), 500


# ============================================================================
# BECOME ORGANIZER ROUTES
# ============================================================================

@events_bp.route("/become-organizer", methods=['POST'])
@login_required
def become_organizer():
    """Create an OrganizerProfile for the current user after eligibility check."""
    try:
        from app.events.models import OrganizerProfile
        from datetime import datetime, timezone
        
        # Check eligibility first
        eligibility = EventService.check_organizer_eligibility(current_user.id)
        
        if not eligibility.get("eligible", False):
            return jsonify({
                "success": False, 
                "error": "Not eligible to become an organizer",
                "reasons": eligibility.get("reasons", []),
                "already_organizer": eligibility.get("already_organizer", False)
            }), 400
        
        if eligibility.get("already_organizer", False):
            return jsonify({
                "success": False,
                "error": "Already an organizer",
                "redirect": url_for("events.organizer_dashboards")
            }), 400
        
        # Create OrganizerProfile
        metrics = eligibility.get("metrics", {})
        profile = OrganizerProfile(
            user_id=current_user.id,
            account_verified=metrics.get("account_verified", False),
            kyc_tier=metrics.get("kyc_tier"),
            attended_events_count=metrics.get("attended_count", 0),
            total_registrations=metrics.get("total_registrations", 0),
            status="approved",
            eligibility_passed=True,
            approved_at=datetime.now(timezone.utc)
        )
        db.session.add(profile)
        db.session.commit()
        
        return jsonify({
            "success": True, 
            "message": "Organizer profile created successfully",
            "redirect": url_for("events.organizer_dashboards")
        })
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating organizer profile: {e}")
        return jsonify({'success': False, 'error': 'Failed to create organizer profile'}), 500


@events_bp.route("/messages/<int:message_id>/read", methods=['POST'])
@login_required
def mark_message_read(message_id):
    """Mark a message as read (organizer only)"""
    try:
        from app.events.models import OrganizerMessage
        
        message = db.session.get(OrganizerMessage, message_id)
        if not message:
            return jsonify({'success': False, 'error': 'Message not found'}), 404
        
        # Verify user is the event organizer
        if not _is_event_owner(current_user, message.event):
            return jsonify({'success': False, 'error': 'Unauthorized'}), 403
        
        message.status = 'read'
        db.session.commit()
        
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@events_bp.route("/organizer/messages")
@login_required
def organizer_messages():
    """View messages from attendees (organizer only)"""
    from app.events.models import OrganizerMessage, Event
    
    from sqlalchemy import or_, and_
    from app.events.models import EventRole
    messages = OrganizerMessage.query.join(Event)\
        .outerjoin(EventRole, Event.id == EventRole.event_id)\
        .filter(or_(
            and_(Event.current_owner_type == 'individual', Event.current_owner_id == current_user.id),
            EventRole.user_id == current_user.id
        ))\
        .order_by(OrganizerMessage.created_at.desc())\
        .all()
    
    return render_template('events/organizer/messages.html', messages=messages)


@events_bp.route("/api/<slug>/check-registration")
@login_required
def api_check_registration(slug):
    """Check if an email is already registered for this event"""
    email = request.args.get('email', '').strip().lower()
    if not email:
        return jsonify({'registered': False})

    event = Event.query.filter_by(slug=slug).first()
    if not event:
        return jsonify({'registered': False})

    existing = EventRegistration.query.filter_by(
        event_id=event.id,
        email=email
    ).first()

    return jsonify({
        'registered': existing is not None,
        'message': 'Already registered' if existing else 'Available'
    })


# ============================================================================
# ATTENDEE ACCOMMODATION BOOKING ROUTES
# ============================================================================

@events_bp.route("/api/<slug>/accommodation/available-properties")
@login_required
def api_attendee_accommodation_available_properties(slug):
    """
    List properties available for the event dates that the attendee can book.
    
    Query params:
      - check_in (required): Check-in date (YYYY-MM-DD)
      - check_out (required): Check-out date (YYYY-MM-DD)
      - num_guests (optional): Number of guests (default 1)
      - rooms_requested (optional): Number of rooms (default 1)
    """
    from app.events.accommodation_booking_service import AttendeeAccommodationBookingService
    from app.events.models import Event
    
    event = Event.query.filter_by(slug=slug).first()
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404
    
    try:
        check_in_str = request.args.get('check_in')
        check_out_str = request.args.get('check_out')
        if not check_in_str or not check_out_str:
            return jsonify({'success': False, 'error': 'check_in and check_out are required'}), 400
        
        from datetime import date
        check_in = date.fromisoformat(check_in_str)
        check_out = date.fromisoformat(check_out_str)
        
        num_guests = request.args.get('num_guests', 1, type=int)
        rooms_requested = request.args.get('rooms_requested', 1, type=int)
        
        properties = AttendeeAccommodationBookingService.list_available_properties_for_event(
            event, check_in, check_out, num_guests, rooms_requested
        )
        
        return jsonify({
            'success': True,
            'properties': properties,
            'count': len(properties),
        })
    except ValueError as e:
        return jsonify({'success': False, 'error': 'Invalid date format, use YYYY-MM-DD'}), 400
    except Exception as e:
        current_app.logger.error(f"Available properties error: {e}")
        return jsonify({'success': False, 'error': 'Failed to fetch available properties'}), 500


@events_bp.route("/api/<slug>/accommodation/book", methods=['POST'])
@login_required
def api_attendee_accommodation_book(slug):
    """
    Create an accommodation booking for the current attendee.
    
    Expected JSON payload:
    {
        "property_id": 123,
        "check_in": "2026-10-01",
        "check_out": "2026-10-05",
        "num_guests": 2,
        "rooms_requested": 1,
        "room_type_id": 456,  # optional
        "payment_timing": "pay_now",  # optional: pay_now, deposit, pay_on_arrival, pay_at_checkout, invoice
        "payment_method": "wallet",  # optional
        "special_requests": "Late check-in",  # optional
        "guest_name": "John Doe",  # optional (defaults to registration name)
        "guest_email": "john@example.com",  # optional (defaults to registration email)
        "guest_phone": "+256700000000",  # optional
        "idempotency_key": "optional-key"  # optional
    }
    """
    from app.events.accommodation_booking_service import AttendeeAccommodationBookingService, AttendeeAccommodationBookingError
    from app.events.models import Event, EventRegistration
    
    event = Event.query.filter_by(slug=slug).first()
    if not event:
        return jsonify({'success': False, 'error': 'Event not found'}), 404
    
    # Find the current user's registration for this event
    registration = EventRegistration.query.filter_by(
        event_id=event.id,
        user_id=current_user.id,
        is_deleted=False,
    ).first()
    
    if not registration:
        # Check for third-party registration where current_user booked for attendee
        registration = EventRegistration.query.filter_by(
            event_id=event.id,
            booked_by_user_id=current_user.id,
            is_deleted=False,
        ).first()
    
    if not registration:
        return jsonify({'success': False, 'error': 'No registration found for this event'}), 404
    
    try:
        data = request.get_json(silent=True) or {}
        
        property_id = data.get('property_id')
        check_in_str = data.get('check_in')
        check_out_str = data.get('check_out')
        
        if not property_id or not check_in_str or not check_out_str:
            return jsonify({'success': False, 'error': 'property_id, check_in, and check_out are required'}), 400
        
        from datetime import date
        check_in = date.fromisoformat(check_in_str)
        check_out = date.fromisoformat(check_out_str)
        
        num_guests = data.get('num_guests', 1)
        rooms_requested = data.get('rooms_requested', 1)
        room_type_id = data.get('room_type_id')
        payment_timing = data.get('payment_timing')
        payment_method = data.get('payment_method')
        special_requests = data.get('special_requests')
        guest_name = data.get('guest_name')
        guest_email = data.get('guest_email')
        guest_phone = data.get('guest_phone')
        idempotency_key = data.get('idempotency_key')
        
        result = AttendeeAccommodationBookingService.create_booking_for_attendee(
            event=event,
            registration=registration,
            property_id=property_id,
            check_in=check_in,
            check_out=check_out,
            num_guests=num_guests,
            rooms_requested=rooms_requested,
            room_type_id=room_type_id,
            payment_timing=payment_timing,
            payment_method=payment_method,
            special_requests=special_requests,
            guest_name=guest_name,
            guest_email=guest_email,
            guest_phone=guest_phone,
            idempotency_key=idempotency_key,
        )
        
        return jsonify({
            'success': True,
            'booking': {
                'id': result.booking.id,
                'booking_reference': result.booking.booking_reference,
                'property_id': result.booking.property_id,
                'check_in': result.booking.check_in.isoformat() if result.booking.check_in else None,
                'check_out': result.booking.check_out.isoformat() if result.booking.check_out else None,
                'num_guests': result.booking.num_guests,
                'rooms_requested': result.booking.rooms_requested,
                'total_amount': float(result.booking.total_amount),
                'currency': result.booking.currency,
                'status': result.booking.status,
                'payment_status': result.booking.payment_status,
                'payment_timing': result.payment_timing,
                'payment_required': result.payment_required,
                'required_amount': float(result.required_amount) if result.required_amount else None,
                'payment_options': result.payment_options,
            },
            'assignment': {
                'id': result.assignment.id,
                'accommodation_booking_id': result.assignment.accommodation_booking_id,
            },
        }), 201
        
    except ValueError as e:
        return jsonify({'success': False, 'error': 'Invalid date format, use YYYY-MM-DD'}), 400
    except AttendeeAccommodationBookingError as e:
        return jsonify({'success': False, 'code': e.code, 'error': e.message, 'details': e.details}), 400
    except Exception as e:
        current_app.logger.error(f"Attendee accommodation booking error: {e}")
        return jsonify({'success': False, 'error': 'Failed to create accommodation booking'}), 500


@events_bp.route("/api/registration/<reg_ref>/accommodation/requirements")
@login_required
def api_attendee_accommodation_requirements(reg_ref):
    """
    Get payment and policy requirements for an attendee's accommodation booking.
    """
    from app.events.accommodation_booking_service import AttendeeAccommodationBookingService
    from app.events.models import EventRegistration
    
    registration = EventRegistration.query.filter_by(registration_ref=reg_ref).first()
    if not registration:
        return jsonify({'success': False, 'error': 'Registration not found'}), 404
    
    # Permission check: attendee, booker, or organizer
    from app.events.permissions import can_manage_registration
    if not can_manage_registration(current_user, registration):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    event = registration.event
    requirements = AttendeeAccommodationBookingService.get_booking_requirements(event, registration)
    
    return jsonify({'success': True, 'requirements': requirements})


@events_bp.route("/api/registration/<reg_ref>/accommodation/fund", methods=['POST'])
@login_required
def api_attendee_accommodation_fund(reg_ref):
    """
    Organizer funds attendee's accommodation booking via wallet transfer.
    
    Expected JSON payload:
    {
        "amount": 500.00,
        "currency": "USD",
        "idempotency_key": "optional-key"
    }
    
    Uses WalletService.transfer() - the ONLY wallet movement primitive.
    No "top-up" subsystem.
    """
    from app.events.accommodation_booking_service import AttendeeAccommodationBookingService, AttendeeAccommodationBookingError
    from app.events.models import EventRegistration
    from decimal import Decimal
    
    registration = EventRegistration.query.filter_by(registration_ref=reg_ref).first()
    if not registration:
        return jsonify({'success': False, 'error': 'Registration not found'}), 404
    
    event = registration.event
    
    # Verify current user is the event organizer
    from app.events.permissions import _is_event_owner
    if not _is_event_owner(current_user, event):
        return jsonify({'success': False, 'error': 'Only the event organizer can fund attendee bookings'}), 403
    
    try:
        data = request.get_json(silent=True) or {}
        
        amount = data.get('amount')
        currency = data.get('currency', 'USD')
        idempotency_key = data.get('idempotency_key')
        
        if amount is None:
            return jsonify({'success': False, 'error': 'amount is required'}), 400
        
        amount = Decimal(str(amount))
        
        result = AttendeeAccommodationBookingService.fund_attendee_booking_from_organizer(
            event=event,
            registration=registration,
            amount=amount,
            currency=currency,
            idempotency_key=idempotency_key,
        )
        
        return jsonify({
            'success': True,
            'transfer': result,
        })
        
    except AttendeeAccommodationBookingError as e:
        return jsonify({'success': False, 'code': e.code, 'error': e.message, 'details': e.details}), 400
    except Exception as e:
        current_app.logger.error(f"Attendee accommodation funding error: {e}")
        return jsonify({'success': False, 'error': 'Failed to fund accommodation booking'}), 500


@events_bp.route("/api/registration/<reg_ref>/accommodation/cancel", methods=['POST'])
@login_required
def api_attendee_accommodation_cancel(reg_ref):
    """
    Cancel an attendee's accommodation booking.
    
    Delegates to AccommodationBooking.cancel() which handles
    refunds according to the booking's cancellation policy.
    """
    from app.events.accommodation_booking_service import AttendeeAccommodationBookingService
    from app.events.models import EventRegistration
    
    registration = EventRegistration.query.filter_by(registration_ref=reg_ref).first()
    if not registration:
        return jsonify({'success': False, 'error': 'Registration not found'}), 404
    
    # Permission check: attendee, booker, or organizer
    from app.events.permissions import can_manage_registration
    if not can_manage_registration(current_user, registration):
        return jsonify({'success': False, 'error': 'Unauthorized'}), 403
    
    event = registration.event
    reason = None
    if request.is_json:
        reason = request.get_json(silent=True).get('reason')
    
    success = AttendeeAccommodationBookingService.cancel_attendee_booking(
        event=event,
        registration=registration,
        actor_user_id=current_user.id,
        reason=reason,
    )
    
    if success:
        return jsonify({'success': True, 'message': 'Accommodation booking cancelled'})
    else:
        return jsonify({'success': False, 'error': 'Failed to cancel accommodation booking'}), 400
