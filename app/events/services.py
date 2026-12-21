# app/events/services.py - OPTIMIZED VERSION (FIXED CIRCULAR IMPORT)
# Changes: Fixed N+1 queries in get_attendee_dashboard_data, removed circular import

"""
Event Service - DB-backed event management
Now using SQLAlchemy models instead of in-memory dict
"""
from datetime import datetime, timezone, timedelta, date
from typing import List, Dict, Optional, Tuple, Any
import logging
import re
import json
import qrcode
import functools
import hashlib
import time
from io import BytesIO
import base64
import secrets
from flask import url_for, current_app
from app.extensions import db, redis_client
# REMOVED: import app.events.models  <-- THIS CAUSED CIRCULAR IMPORT
from app.admin.models import ContentFlag
from app.events.constants import EventStatus, BookingType, RegistrationAvailability
from app.events.trust_service import EventTrustService, TrustLevel
from app.events.attendee_accounts import find_or_create_attendee_user

# Remove tight coupling to accommodation module
try:
    from app.accommodation.models.booking import BookingContextType
except ImportError:
    from enum import Enum
    class BookingContextType(Enum):
        EVENT = "event"
        TOURISM = "tourism"
        TRANSPORT = "transport"
        GENERAL = "general"
from sqlalchemy import func, case, and_
from decimal import Decimal

logger = logging.getLogger(__name__)

# Service provider data will be fetched via signals or separate services
Property = None
Vehicle = None


def with_transaction(isolation_level="REPEATABLE_READ"):
    """Decorator to ensure methods run within a database transaction."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            if db.session.is_active:
                return func(*args, **kwargs)
            original_isolation = db.session.connection().connection.isolation_level
            try:
                db.session.connection().connection.set_isolation_level(
                    getattr(db.session.connection().connection, f'ISOLATION_LEVEL_{isolation_level}')
                )
                with db.session.begin_nested():
                    result = func(*args, **kwargs)
                    return result
            except Exception as e:
                db.session.rollback()
                logger.error(f"Transaction failed in {func.__name__}: {e}")
                raise
            finally:
                db.session.connection().connection.set_isolation_level(original_isolation)
        return wrapper
    return decorator


class IdempotencyChecker:
    """Prevents duplicate processing of requests.

    Redis is the fast distributed guard. If it is unavailable, the event
    registration transaction still applies its database uniqueness checks;
    callers must treat that database result as the authoritative fallback.
    """
    @staticmethod
    def check_and_store(key: str, ttl_seconds: int = 300) -> bool:
        if redis_client is None:
            return False
        cache_key = f"idempotency:{key}"
        try:
            result = redis_client.set(cache_key, "1", nx=True, ex=ttl_seconds)
        except Exception as exc:
            logger.warning(
                "Redis idempotency guard unavailable; relying on database "
                "registration constraints: %s",
                exc,
            )
            return False
        return result is not True

    @staticmethod
    def generate_key(user_id: int, identifier: str, data_hash: str) -> str:
        key_data = f"{user_id}:{identifier}:{data_hash}"
        return hashlib.sha256(key_data.encode()).hexdigest()


try:
    from app.wallet.services.wallet_service import WalletService
except ImportError as e:
    logger.warning(f"WalletService not found: {e}")
    WalletService = None

try:
    from app.events.signal_handlers import (
        event_registered, event_cancelled, event_capacity_released,
        offer_services_after_registration, service_provider_data_requested
    )
    SIGNALS_AVAILABLE = True
except ImportError:
    SIGNALS_AVAILABLE = False
    logger.warning("Signals not available")


def _assert_no_open_flags(event_id: int):
    count = ContentFlag.query.filter_by(
        entity_type="event", entity_id=event_id, status="open"
    ).count()
    if count:
        raise ValueError(f"Cannot publish event {event_id}: {count} open moderation flag(s) must be resolved first.")


class SoldOutException(Exception):
    pass


class EventService:
    """Event management with database persistence"""

    @staticmethod
    def is_event_expired(event, today: Optional[date] = None) -> bool:
        """Return whether an event ended before the supplied calendar day.

        Event dates are date-only values, so the configured ``end_date`` is
        inclusive and registration closes at the start of the next day.
        """
        if not event or not event.end_date:
            return False
        end_date = event.end_date.date() if isinstance(event.end_date, datetime) else event.end_date
        if today is None:
            try:
                today = event.local_today()
            except ValueError:
                # Unknown venue calendar is not assumed to be the process date.
                return False
        return end_date < today

    @staticmethod
    def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _registration_close_at(cls, event) -> Optional[datetime]:
        close_at = cls._as_utc(getattr(event, "registration_closes_at", None))
        if close_at:
            return close_at
        if event.start_date:
            from app.utils.time_policy import require_iana_timezone
            zone = require_iana_timezone(
                event.business_timezone(), field="event venue timezone"
            )
            return datetime.combine(
                event.start_date, datetime.min.time(), tzinfo=zone
            ).astimezone(timezone.utc)
        return None

    @staticmethod
    def _parse_datetime(value, timezone_name: str = None) -> Optional[datetime]:
        """Parse a venue-local wall time into a UTC instant.

        Offset-bearing timestamps must agree with the event's IANA zone;
        ambiguous/nonexistent DST times are rejected by the shared resolver.
        """
        if value in (None, ""):
            return None
        if not timezone_name:
            raise ValueError("An event venue IANA timezone is required for registration deadlines")
        from app.utils.time_policy import resolve_local_datetime
        try:
            return resolve_local_datetime(value, timezone_name)["utc_datetime"]
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid venue-local registration time: {exc}") from exc

    @classmethod
    def _resolve_event_timezone_for_update(cls, event, data: Dict) -> str:
        """Re-resolve the venue calendar when its physical location changes."""
        from app.utils.location_timezone import resolve_location_timezone

        new_country = data.get("country") or event.country
        location_changed = (
            str(data.get("city", event.city) or "").strip().casefold()
            != str(event.city or "").strip().casefold()
            or str(data.get("venue", event.venue) or "").strip().casefold()
            != str(event.venue or "").strip().casefold()
            or str(new_country or "").strip().upper()
            != str(event.country or "").strip().upper()
        )
        requested_timezone = str(data.get("timezone_name") or "").strip() or None
        timezone_confirmed = str(
            data.get("timezone_name_confirmed") or ""
        ).strip().lower() in {"1", "true", "yes", "on"}
        if location_changed:
            # A prefilled old venue zone is not evidence for the new location.
            # A different zone is a new selection; reusing the same zone needs confirmation.
            if not (
                requested_timezone
                and (
                    timezone_confirmed
                    or requested_timezone != event.timezone_name
                )
            ):
                requested_timezone = None
        elif not requested_timezone:
            requested_timezone = event.timezone_name
        # Multi-zone countries fail closed if the organiser has not selected a zone.
        return resolve_location_timezone(
            explicit_timezone=requested_timezone,
            country=new_country,
        )

    @classmethod
    def _apply_registration_deadline_updates(
        cls, event, data: Dict, timezone_name: str
    ) -> None:
        """Apply submitted venue-local wall times even when the venue zone changed."""
        for input_name, model_attribute in (
            ("registration_opens_at", "registration_opens_at"),
            ("registration_closes_at", "registration_closes_at"),
        ):
            if input_name in data:
                setattr(
                    event,
                    model_attribute,
                    cls._parse_datetime(data.get(input_name), timezone_name),
                )

    @staticmethod
    def _parse_bool(value, default: bool = False) -> bool:
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    @classmethod
    def _availability_message(cls, state: str, reason: str = None,
                              opens_at: Optional[datetime] = None,
                              closes_at: Optional[datetime] = None) -> str:
        if state == RegistrationAvailability.EXPIRED.value:
            return "This event has ended. Registration and ticket purchases are closed."
        if state == RegistrationAvailability.NOT_OPEN.value:
            if opens_at:
                return f"Registration opens on {opens_at.strftime('%Y-%m-%d %H:%M UTC')}."
            return "Registration is not open yet."
        if state == RegistrationAvailability.SOLD_OUT.value:
            return "All available registration places or ticket tiers are sold out."
        if reason == "registration_deadline":
            return "The registration and ticket-purchase deadline has passed."
        if reason == "not_required":
            return "Registration is not required for this event."
        if reason == "not_published":
            return "Registration is not available for this event yet."
        return "Registration is currently unavailable."

    @staticmethod
    def _is_public_registration_status(status: str) -> bool:
        # ``active`` is retained for events created before EventStatus was
        # consolidated; new events use ``published``.
        return status in {EventStatus.PUBLISHED.value, "active"}

    @staticmethod
    def _registration_cache_key(event) -> str:
        identifier = (
            getattr(event, "public_id", None)
            or getattr(event, "slug", None)
            or getattr(event, "id", None)
        )
        return f"events:registration-availability:{identifier}"

    @classmethod
    def get_registration_availability(cls, event, now: Optional[datetime] = None,
                                      use_cache: bool = True) -> Dict[str, Any]:
        """Return the public availability snapshot for an event.

        Redis is used only for presentation.  Passing ``use_cache=False`` is
        required by mutation paths so capacity and deadlines are re-read from
        the database immediately before creating a registration.

        When caching is enabled the (potentially expensive) snapshot is
        computed under singleflight so a cache stampede at sale-open time T
        collapses to a single DB read per key.
        """
        now = cls._as_utc(now or datetime.now(timezone.utc))
        cache_key = cls._registration_cache_key(event)
        if use_cache and redis_client:
            from app.utils.singleflight import singleflight_json

            ttl = int(current_app.config.get("EVENT_AVAILABILITY_CACHE_TTL", 30))
            try:
                return singleflight_json(
                    cache_key, lambda: cls._availability_snapshot(event, now), ttl
                )
            except Exception as exc:
                # This cache is presentation-only. A Redis outage must not
                # prevent the public event page from showing live DB-backed
                # availability; mutation paths always bypass this cache.
                logger.warning(
                    "Event availability cache unavailable; using database "
                    "snapshot for %s: %s",
                    cache_key,
                    exc,
                )
        return cls._availability_snapshot(event, now)

    @classmethod
    def _availability_snapshot(cls, event, now: datetime) -> Dict[str, Any]:
        """Pure computation of the public availability snapshot (no caching)."""
        event_end = event.end_date
        try:
            from app.utils.time_policy import require_iana_timezone
            event_zone = require_iana_timezone(
                event.business_timezone(), field="event venue timezone"
            )
            event_today = now.astimezone(event_zone).date()
            venue_calendar_ready = True
        except ValueError:
            event_zone = None
            event_today = None
            venue_calendar_ready = False

        expired = bool(venue_calendar_ready and event_end and event_end < event_today)
        event_phase = "upcoming"
        if venue_calendar_ready and event_end and event_end >= event_today:
            event_phase = "live" if event.start_date and event.start_date <= event_today else "upcoming"

        opens_at = cls._as_utc(getattr(event, "registration_opens_at", None))
        if venue_calendar_ready:
            closes_at = cls._registration_close_at(event)
        else:
            # Do not compute the default venue-midnight cutoff without a
            # resolvable venue calendar. An explicit UTC instant remains
            # readable, but the availability state below stays closed.
            closes_at = cls._as_utc(
                getattr(event, "registration_closes_at", None)
            )
        total_statuses = ("confirmed", "checked_in")
        Registration = cls._get_registration_class()
        total_regs = Registration.query.filter(
            Registration.event_id == event.id,
            Registration.status.in_(total_statuses),
        ).count()
        event_remaining = None
        event_sold_out = False
        if event.max_capacity and event.max_capacity > 0:
            event_remaining = max(0, event.max_capacity - total_regs)
            event_sold_out = event_remaining == 0

        tickets = []
        active_tickets = []
        has_future_ticket = False
        has_open_ticket = False
        for ticket in event.ticket_types:
            if not ticket.is_active:
                continue
            ticket_count = Registration.query.filter(
                Registration.ticket_type_id == ticket.id,
                Registration.status.in_(total_statuses),
            ).count()
            remaining = max(0, ticket.capacity - ticket_count) if ticket.capacity else None
            sold_out = remaining == 0 if remaining is not None else False
            ticket_opens = cls._as_utc(ticket.available_from)
            ticket_closes = cls._as_utc(ticket.available_until)
            in_window = (not ticket_opens or now >= ticket_opens) and (
                not ticket_closes or now < ticket_closes
            )
            if ticket_opens and now < ticket_opens:
                has_future_ticket = True
            if in_window and not sold_out:
                has_open_ticket = True
            active_tickets.append(ticket)
            tickets.append({
                "id": ticket.id,
                "name": ticket.name,
                "description": ticket.description or "",
                "price": float(ticket.price or 0),
                "currency": event.currency,
                "capacity": ticket.capacity,
                "registration_count": ticket_count,
                "remaining": remaining,
                "is_sold_out": sold_out,
                "is_active": ticket.is_active,
                "available_from": ticket_opens.isoformat() if ticket_opens else None,
                "available_until": ticket_closes.isoformat() if ticket_closes else None,
                "is_available_now": in_window and not sold_out,
            })

        reason = None
        if not venue_calendar_ready:
            state, reason = RegistrationAvailability.CLOSED.value, "timezone_unconfigured"
        elif expired:
            state = RegistrationAvailability.EXPIRED.value
        elif not cls._is_public_registration_status(event.status):
            state, reason = RegistrationAvailability.CLOSED.value, "not_published"
        elif not event.registration_required and not active_tickets:
            state, reason = RegistrationAvailability.CLOSED.value, "not_required"
        elif opens_at and now < opens_at:
            state = RegistrationAvailability.NOT_OPEN.value
        elif closes_at and now >= closes_at:
            state, reason = RegistrationAvailability.CLOSED.value, "registration_deadline"
        elif event_sold_out or (active_tickets and not has_open_ticket and not has_future_ticket):
            state, reason = RegistrationAvailability.SOLD_OUT.value, "capacity"
        elif active_tickets and not has_open_ticket:
            state = RegistrationAvailability.NOT_OPEN.value if has_future_ticket else RegistrationAvailability.CLOSED.value
        else:
            state = RegistrationAvailability.OPEN.value

        snapshot = {
            "state": state,
            "event_phase": event_phase if not expired else "expired",
            "reason": reason,
            "message": cls._availability_message(state, reason, opens_at, closes_at),
            "opens_at": opens_at.isoformat() if opens_at else None,
            "closes_at": closes_at.isoformat() if closes_at else None,
            "total_registrations": total_regs,
            "remaining_capacity": event_remaining,
            "is_sold_out": event_sold_out,
            "ticket_types": tickets,
        }
        return snapshot

    @staticmethod
    def invalidate_registration_availability(event) -> None:
        if not redis_client or not event:
            return
        try:
            redis_client.delete(EventService._registration_cache_key(event))
        except Exception as exc:
            logger.debug("Event availability cache invalidation failed: %s", exc)

    @classmethod
    def _registration_gate_error(cls, event, ticket_type_id=None) -> Optional[str]:
        snapshot = cls._availability_snapshot(event, datetime.now(timezone.utc))
        if snapshot["state"] != RegistrationAvailability.OPEN.value:
            return snapshot["message"]
        if ticket_type_id:
            ticket = next(
                (item for item in snapshot["ticket_types"] if item["id"] == ticket_type_id),
                None,
            )
            if not ticket or not ticket["is_available_now"]:
                return "The selected ticket type is not currently available."
        return None

    # Helper to import models only when needed (avoids circular import)
    @staticmethod
    def _get_event_model_class():
        from app.events.models import Event
        return Event

    @staticmethod
    def _get_ticket_type_class():
        from app.events.models import TicketType
        return TicketType

    @staticmethod
    def _get_registration_class():
        from app.events.models import EventRegistration
        return EventRegistration

    @staticmethod
    def _get_waitlist_class():
        from app.events.models import Waitlist
        return Waitlist

    @staticmethod
    def _get_assignment_class():
        from app.events.models import EventAssignment
        return EventAssignment

    @staticmethod
    def sanitize_status(status_value):
        """Safely convert any status value to a valid EventStatus string."""
        from app.events.constants import EventStatus

        if status_value is None:
            return EventStatus.DRAFT.value
        if isinstance(status_value, EventStatus):
            return status_value.value

        status_str = str(status_value).strip()

        if status_str.startswith("EventStatus."):
            enum_name = status_str.split(".", 1)[1]
            logger.error(f"sanitize_status received a Python enum repr '{status_str}'. Attempting recovery.")
            try:
                return EventStatus[enum_name].value
            except KeyError:
                logger.error(f"Recovery failed - unknown enum name '{enum_name}', defaulting to DRAFT")
                return EventStatus.DRAFT.value

        try:
            return EventStatus(status_str).value
        except ValueError:
            pass

        try:
            return EventStatus[status_str.upper()].value
        except KeyError:
            pass

        logger.warning(f"Legacy status value encountered: '{status_str}', defaulting to DRAFT")
        return EventStatus.DRAFT.value

    @classmethod
    def get_all_events(cls, status: str = None) -> List[Dict]:
        Event = cls._get_event_model_class()
        query = Event.query
        if status:
            sanitized_status = cls.sanitize_status(status)
            query = query.filter_by(status=sanitized_status)
        else:
            query = query.filter_by(status=EventStatus.PUBLISHED)
        events = query.order_by(Event.created_at.desc(), Event.id.desc()).all()
        return [cls._event_to_dict(event) for event in events]

    @classmethod
    def get_event(cls, event_id: str) -> Optional[Dict]:
        Event = cls._get_event_model_class()
        event = Event.query.filter_by(slug=event_id).first()
        return cls._event_to_dict(event) if event else None

    @classmethod
    def toggle_favorite(cls, public_id: str, user_id: int) -> Tuple[Optional[bool], int, Optional[str]]:
        """Toggle an event in the user's existing dashboard favorites list."""
        Event = cls._get_event_model_class()
        event = Event.query.filter_by(public_id=public_id, is_deleted=False).first()
        if not event:
            return None, 0, "Event not found"

        from app.admin.models import UserDashboardConfig

        config = UserDashboardConfig.query.filter_by(user_id=user_id).first()
        if not config:
            config = UserDashboardConfig(user_id=user_id, featured_items=[])
            db.session.add(config)
        elif config.is_deleted:
            config.restore()

        favorites = config.featured_items if isinstance(config.featured_items, list) else []
        marker = f"event:{event.public_id}"
        if marker in favorites:
            favorites.remove(marker)
            favorited = False
        else:
            favorites.append(marker)
            favorited = True

        config.featured_items = favorites
        db.session.commit()
        favorite_count = sum(
            1 for item in favorites
            if isinstance(item, str) and item.startswith("event:")
        )
        return favorited, favorite_count, None

    @classmethod
    def change_event_status(cls, event_id: str, new_status: str, user_id: int,
                            reason: str = None, ip_address: str = None,
                            user_agent: str = None) -> Tuple[bool, Optional[str]]:
        from app.events.constants import EventStatus
        from app.events.models import EventModerationLog
        from app.identity.models.user import User as UserModel
        from app.auth.helpers import has_global_permission

        event = cls.get_event_model(event_id)
        if not event:
            return False, "Event not found"

        if isinstance(new_status, str):
            try:
                new_status = EventStatus(new_status)
            except ValueError:
                return False, f"Invalid status: {new_status}"

        ALLOWED_TRANSITIONS = {
            EventStatus.PENDING_APPROVAL: [EventStatus.APPROVED, EventStatus.REJECTED],
            EventStatus.APPROVED: [EventStatus.PUBLISHED],
            EventStatus.PUBLISHED: [EventStatus.SUSPENDED, EventStatus.PAUSED, EventStatus.CANCELLED],
            EventStatus.SUSPENDED: [EventStatus.PUBLISHED],
            EventStatus.PAUSED: [EventStatus.PUBLISHED],
            EventStatus.CANCELLED: [EventStatus.ARCHIVED],
            EventStatus.REJECTED: [EventStatus.DELETED],
            EventStatus.DRAFT: [EventStatus.PENDING_APPROVAL, EventStatus.DELETED],
            EventStatus.ARCHIVED: [EventStatus.DELETED],
        }

        if event.status not in ALLOWED_TRANSITIONS:
            return False, f"Cannot transition from status {event.status.value}"
        if new_status not in ALLOWED_TRANSITIONS[event.status]:
            return False, f"Cannot transition from {event.status.value} to {new_status.value}"

        ACTION_MAP = {
            (EventStatus.PENDING_APPROVAL, EventStatus.APPROVED): 'approve',
            (EventStatus.PENDING_APPROVAL, EventStatus.REJECTED): 'reject',
            (EventStatus.PUBLISHED, EventStatus.SUSPENDED): 'suspend',
            (EventStatus.SUSPENDED, EventStatus.PUBLISHED): 'reactivate',
            (EventStatus.PUBLISHED, EventStatus.PAUSED): 'pause',
            (EventStatus.PAUSED, EventStatus.PUBLISHED): 'resume',
            (EventStatus.DRAFT, EventStatus.DELETED): 'delete',
            (EventStatus.REJECTED, EventStatus.DELETED): 'delete',
            (EventStatus.ARCHIVED, EventStatus.DELETED): 'delete',
            (EventStatus.APPROVED, EventStatus.PUBLISHED): 'publish',
            (EventStatus.PUBLISHED, EventStatus.CANCELLED): 'cancel',
            (EventStatus.CANCELLED, EventStatus.ARCHIVED): 'archive',
        }

        action = ACTION_MAP.get((event.status, new_status), 'status_change')

        user = db.session.get(UserModel, user_id)
        if not user:
            return False, "User not found"

        if new_status in (EventStatus.APPROVED, EventStatus.REJECTED):
            if not has_global_permission(user, "events.approve"):
                return False, "You do not have permission to approve or reject events"
        elif new_status in (EventStatus.SUSPENDED, EventStatus.DELETED):
            if not has_global_permission(user, "content.moderate"):
                return False, "You do not have permission to suspend or delete events"
        elif new_status == EventStatus.PUBLISHED:
            is_owner = _is_event_owner(user, event)
            if not (has_global_permission(user, "events.approve") or is_owner):
                return False, "You do not have permission to publish this event"

        if new_status == EventStatus.PUBLISHED:
            _assert_no_open_flags(event.id)

        if (event.status == EventStatus.APPROVED and new_status == EventStatus.APPROVED and
            event.event_metadata and event.event_metadata.get("auto_publish_on_approval")):
            new_status = EventStatus.PUBLISHED
            action = 'publish'
            logger.info(f"Auto-publishing event {event.id} for medium-trust user after approval")

        old_status = event.status
        event.status = new_status

        if new_status == EventStatus.APPROVED:
            event.approved_at = datetime.now(timezone.utc)
            event.approved_by_id = user_id
        elif new_status == EventStatus.REJECTED:
            event.rejected_at = datetime.now(timezone.utc)
            event.rejection_reason = reason

        log_entry = EventModerationLog(
            event_id=event.id, user_id=user_id, action=action,
            from_status=old_status, to_status=new_status, reason=reason,
            ip_address=ip_address, user_agent=user_agent
        )
        db.session.add(log_entry)

        try:
            db.session.commit()
            logger.info(f"Event {event.slug} status changed from {old_status.value} to {new_status.value} by user {user_id}")
            
            # If event is cancelled, cancel associated accommodation bookings
            if action == 'cancel':
                cls._cancel_event_accommodation_bookings(event, user_id, reason)
            
            return True, None
        except Exception as e:
            db.session.rollback()
            logger.error(f"Failed to change event status: {e}")
            return False, str(e)

    @classmethod
    def _cancel_event_accommodation_bookings(cls, event, user_id: int, reason: str = None) -> None:
        """
        Cancel all accommodation bookings associated with this event.
        
        This is called when an event is cancelled to ensure attendees' 
        accommodation bookings are properly cancelled with refunds processed
        according to the booking's cancellation policy.
        """
        try:
            from app.accommodation.models.booking import AccommodationBooking
            from app.accommodation.services.booking_service import BookingService
            
            # Find all accommodation bookings linked to this event
            bookings = AccommodationBooking.query.filter(
                AccommodationBooking.event_id == event.id,
                AccommodationBooking.is_deleted.is_(False),
                AccommodationBooking.status.notin_(['cancelled', 'checked_out', 'closed'])
            ).all()
            
            for booking in bookings:
                try:
                    # Use the booking service's cancel method which handles
                    # refunds according to the booking's cancellation policy
                    success, msg, refund = booking.cancel(user_id, reason or f"Event '{event.name}' was cancelled")
                    if success:
                        logger.info(f"Cancelled accommodation booking {booking.booking_reference} for cancelled event {event.slug}: {msg}")
                    else:
                        logger.warning(f"Failed to cancel accommodation booking {booking.booking_reference} for event {event.slug}: {msg}")
                except Exception as e:
                    logger.error(f"Error cancelling accommodation booking {booking.booking_reference} for event {event.slug}: {e}")
                    # Continue with other bookings
        except Exception as e:
            logger.error(f"Error in _cancel_event_accommodation_bookings for event {event.slug}: {e}")
            # Don't raise - event cancellation should succeed even if accommodation cleanup has issues

    @classmethod
    def create_event(cls, data: Dict, user_id: int, creator_type: str = 'individual', organization_id: int = None) -> Tuple[Optional[Dict], Optional[str]]:
        try:
            from app.auth.helpers import has_global_role, has_org_role
            from app.identity.models.user import User
            from app.events.models import Event, TicketType, EventStatus

            user = db.session.get(User, user_id)
            if not user:
                return None, 'User not found'

            can_create_system = has_global_role(user, 'owner', 'super_admin', 'admin', 'event_manager')

            if creator_type == 'system' and not can_create_system:
                return None, 'Only system admins can create system events'

            if creator_type == 'organization':
                if not organization_id:
                    return None, 'Organization ID required'
                if not has_org_role(user, organization_id, 'org_owner', 'org_admin'):
                    return None, 'Not authorized to create events for this organization'

            slug = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-")
            original_slug = slug
            counter = 1
            while Event.query.filter_by(slug=slug).first():
                slug = f"{original_slug}-{counter}"
                counter += 1

            from app.events.settings_model import EventSettings
            evt_settings = EventSettings.get()

            status = EventStatus.PENDING_APPROVAL
            approved_at = None
            approved_by_id = None

            trust_level = EventTrustService.calculate_trust_level(user)
            should_auto_publish, trust_reason = EventTrustService.should_auto_publish(user, trust_level)
            logger.info(f"Trust analysis for user {user.id}: Level={trust_level}, Auto-publish={should_auto_publish}")

            if evt_settings.auto_publish:
                status = EventStatus.PUBLISHED
                approved_at = datetime.now(timezone.utc)
                approved_by_id = user_id
            elif trust_level == TrustLevel.HIGH:
                status = EventStatus.PUBLISHED
                approved_at = datetime.now(timezone.utc)
                approved_by_id = user_id
                logger.info(f"High trust user {user.username} - event auto-published")
            elif trust_level == TrustLevel.MEDIUM:
                status = EventStatus.APPROVED
                approved_at = datetime.now(timezone.utc)
                approved_by_id = user_id
                event_metadata = data.get("metadata", {})
                event_metadata["auto_publish_on_approval"] = True
                data["metadata"] = event_metadata
                logger.info(f"Medium trust user {user.username} - event auto-approved for publishing")
            elif evt_settings.event_manager_auto_approve and has_global_role(user, 'event_manager'):
                status = EventStatus.APPROVED
                approved_at = datetime.now(timezone.utc)
                approved_by_id = user_id
            elif not evt_settings.require_approval:
                status = EventStatus.APPROVED
                approved_at = datetime.now(timezone.utc)
                approved_by_id = user_id

            registration_required = cls._parse_bool(
                data.get("registration_required"), default=True
            )
            from app.utils.location_timezone import resolve_location_timezone
            event_country = data.get("country") or "UG"
            event_timezone = resolve_location_timezone(
                explicit_timezone=data.get("timezone_name"),
                country=event_country,
            )
            event = Event(
                slug=slug, name=data["name"], description=data.get("description", ""),
                category=data.get("category", "other"), city=data["city"], country=event_country,
                venue=data.get("venue", ""), timezone_name=event_timezone,
                start_date=datetime.strptime(data["start_date"], "%Y-%m-%d").date() if data.get("start_date") else None,
                end_date=datetime.strptime(data["end_date"], "%Y-%m-%d").date() if data.get("end_date") else None,
                registration_required=registration_required,
                registration_opens_at=cls._parse_datetime(
                    data.get("registration_opens_at"), event_timezone
                ),
                registration_closes_at=cls._parse_datetime(
                    data.get("registration_closes_at"), event_timezone
                ),
                currency=data.get("currency", "USD"),
                website=data.get("website"), contact_email=data.get("contact_email"),
                contact_phone=data.get("contact_phone"), event_metadata=data.get("metadata", {}),
                status=status, created_by_type=creator_type,
                organizer_id=user_id,
                created_by_entity_id=(
                    0 if creator_type == 'system'
                    else organization_id if creator_type == 'organization'
                    else user_id
                ),
                organization_id=organization_id if creator_type == 'organization' else None,
                is_system_event=(creator_type == 'system'), original_creator_id=user_id,
                current_owner_type=creator_type,
                current_owner_id=organization_id if creator_type == 'organization' else user_id,
                approved_at=approved_at, approved_by_id=approved_by_id,
            )

            event.generate_ref()
            db.session.add(event)
            db.session.flush()

            if status == EventStatus.PUBLISHED:
                _assert_no_open_flags(event.id)

            if registration_required:
                event_type = data.get("event_type", "free")
                if event_type == "free":
                    ticket = TicketType(event_id=event.id, name="Free Entry", description="Free admission", price=0, capacity=0, is_active=True)
                    db.session.add(ticket)
                elif event_type in ("paid", "ticketed"):
                    if not data.get("ticket_tiers"):
                        db.session.rollback()
                        return None, "Paid events require at least one ticket tier."
                    for tier_data in data["ticket_tiers"]:
                        available_from = None
                        available_until = None
                        if tier_data.get("available_from"):
                            available_from = cls._parse_datetime(
                                tier_data["available_from"], event_timezone
                            )
                        if tier_data.get("available_until"):
                            available_until = cls._parse_datetime(
                                tier_data["available_until"], event_timezone
                            )
                        ticket = TicketType(event_id=event.id, name=tier_data["name"], price=tier_data["price"],
                                          capacity=tier_data.get("capacity", 0), is_active=True,
                                          available_from=available_from, available_until=available_until)
                        db.session.add(ticket)
                else:
                    db.session.rollback()
                    return None, f"Invalid event type: {event_type}. Must be 'free' or 'paid'."

            db.session.commit()

            # Create EventRole for the event owner (individual or organization)
            try:
                from app.events.models import EventRole
                if creator_type == 'individual':
                    owner_role = EventRole(
                        event_id=event.id,
                        user_id=user_id,
                        role="owner",
                        title="Event Owner",
                        assigned_by_id=user_id,
                        permissions=[
                            'view_coordination', 'manage_coordination', 'check_in',
                            'guest.view', 'guest.create', 'guest.edit', 'guest.import',
                            'guest.archive', 'guest.link_account', 'guest.merge',
                            'assignment.view', 'accommodation.assign', 'accommodation.cancel',
                            'accommodation.allocate_room', 'transport.assign', 'transport.cancel',
                            'transport.plan', 'tourism.assign', 'tourism.cancel',
                            'experience.assign', 'wallet.view', 'allowance.create',
                            'allowance.adjust', 'wallet.authorise_spend', 'financial.approve',
                            'financial.view', 'journey.view', 'journey.manage',
                            'journey.override', 'exception.resolve', 'coverage.view',
                            'group.view', 'group.create', 'group.edit', 'group.bulk_assign',
                            'group.vip_manage', 'notify.guest', 'notify.bulk', 'message.view',
                        ],
                    )
                    db.session.add(owner_role)
                elif creator_type == 'organization' and organization_id:
                    # For organization events, create EventRole for org admins/owners
                    from app.identity.models.user import User
                    from sqlalchemy.orm import joinedload
                    
                    org_members = User.query.join(User.organisations).filter(
                        User.organisations.any(id=organization_id)
                    ).options(joinedload(User.organisations)).all()
                    
                    for member in org_members:
                        if member.has_org_role(organization_id, "org_owner", "org_admin"):
                            owner_role = EventRole(
                                event_id=event.id,
                                user_id=member.id,
                                role="owner",
                                title="Event Owner",
                                organisation_id=organization_id,
                                assigned_by_id=user_id,
                                permissions=[
                                    'view_coordination', 'manage_coordination', 'check_in',
                                    'guest.view', 'guest.create', 'guest.edit', 'guest.import',
                                    'guest.archive', 'guest.link_account', 'guest.merge',
                                    'assignment.view', 'accommodation.assign', 'accommodation.cancel',
                                    'accommodation.allocate_room', 'transport.assign', 'transport.cancel',
                                    'transport.plan', 'tourism.assign', 'tourism.cancel',
                                    'experience.assign', 'wallet.view', 'allowance.create',
                                    'allowance.adjust', 'wallet.authorise_spend', 'financial.approve',
                                    'financial.view', 'journey.view', 'journey.manage',
                                    'journey.override', 'exception.resolve', 'coverage.view',
                                    'group.view', 'group.create', 'group.edit', 'group.bulk_assign',
                                    'group.vip_manage', 'notify.guest', 'notify.bulk', 'message.view',
                                ],
                            )
                            db.session.add(owner_role)
                
                db.session.commit()
            except Exception as role_exc:
                logger.warning(f"Failed to create owner EventRole for event {event.id}: {role_exc}")
                db.session.rollback()

            try:
                if status == EventStatus.PENDING_APPROVAL:
                    from app.admin.moderator.pipeline import submit_for_moderation
                    submit_for_moderation(entity_type="event", object_id=event.id,
                                        reason="New event submission - awaiting moderator review",
                                        submitted_by_user=user, priority="normal")
            except Exception as mod_exc:
                logger.warning(f"Moderation submit failed for event {event.id}: {mod_exc}")

            logger.info(f"Event created: {event.slug} by user {user_id}")
            return cls._event_to_dict(event), None

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error creating event: {e}")
            return None, str(e)

    @classmethod
    def update_event(cls, event_id: str, data: Dict, user_id: int) -> Tuple[bool, Optional[str]]:
        from app.identity.models.user import User
        from app.events.permissions import _is_event_owner
        Event = cls._get_event_model_class()
        event = Event.query.filter_by(slug=event_id).first()
        if not event:
            return False, "Event not found"
        user = db.session.get(User, user_id)
        if not user or not _is_event_owner(user, event):
            return False, "Unauthorized"
        try:
            new_country = data.get("country") or event.country
            new_timezone = cls._resolve_event_timezone_for_update(event, data)
            event.country = new_country
            event.timezone_name = new_timezone

            for key, value in data.items():
                if key in {"country", "timezone_name"}:
                    continue
                if key == "name":
                    event.name = value
                elif key == "description":
                    event.description = value
                elif key == "city":
                    event.city = value
                elif key == "venue":
                    event.venue = value
                elif key == "start_date" and value:
                    event.start_date = datetime.strptime(value, "%Y-%m-%d").date()
                elif key == "end_date" and value:
                    event.end_date = datetime.strptime(value, "%Y-%m-%d").date()
                elif key in {"registration_opens_at", "registration_closes_at"}:
                    # Applied below in one operation using the newly selected venue zone.
                    pass
                elif key == "registration_required":
                    event.registration_required = cls._parse_bool(value)
                elif key == "website":
                    event.website = value
                elif key == "contact_email":
                    event.contact_email = value
                elif key == "contact_phone":
                    event.contact_phone = value
            cls._apply_registration_deadline_updates(event, data, new_timezone)
            event.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            cls.invalidate_registration_availability(event)
            return True, None
        except Exception as e:
            db.session.rollback()
            return False, str(e)

    @classmethod
    def request_event_transfer(
        cls, 
        event_slug: str, 
        requester_id: int, 
        to_owner_type: str, 
        to_owner_id: int, 
        reason: str = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Initiates a formal request to transfer ownership of an event.
        Must be approved by the target or an administrator to take effect.
        """
        Event = cls._get_event_model_class()
        from app.events.models import EventTransferRequest, TransferStatus, OwnerType
        
        event = Event.query.filter_by(slug=event_slug).first()
        if not event:
            return False, "Event not found"

        # Verify authority to transfer (must be current owner or super admin)
        from app.events.permissions import _is_event_owner
        from app.identity.models.user import User
        requester = User.query.get(requester_id)
        
        if not requester or not (_is_event_owner(requester, event) or requester.is_super_admin()):
            return False, "Unauthorized to transfer event ownership"

        if to_owner_type not in [OwnerType.INDIVIDUAL.value, OwnerType.ORGANIZATION.value]:
            return False, "Invalid target owner type"

        try:
            req = EventTransferRequest(
                event_id=event.id,
                from_user_id=event.current_owner_id if event.current_owner_type == OwnerType.INDIVIDUAL else None,
                from_organization_id=event.current_owner_id if event.current_owner_type == OwnerType.ORGANIZATION else None,
                to_user_id=to_owner_id if to_owner_type == OwnerType.INDIVIDUAL else None,
                to_organization_id=to_owner_id if to_owner_type == OwnerType.ORGANIZATION else None,
                requested_by_id=requester_id,
                reason=reason,
                status=TransferStatus.PENDING.value
            )
            db.session.add(req)
            db.session.commit()
            return True, None
        except Exception as e:
            db.session.rollback()
            return False, str(e)

    @classmethod
    def approve_event_transfer(
        cls, 
        request_id: int, 
        approver_id: int
    ) -> Tuple[bool, Optional[str]]:
        """
        Approves an EventTransferRequest, mutates the event's current_owner,
        and records the transition in EventTransferLog.
        """
        from app.events.models import EventTransferRequest, EventTransferLog, TransferStatus, OwnerType
        Event = cls._get_event_model_class()
        from app.identity.models.user import User

        req = EventTransferRequest.query.get(request_id)
        if not req or req.status != TransferStatus.PENDING.value:
            return False, "Transfer request not found or not pending"

        event = Event.query.get(req.event_id)
        if not event:
            return False, "Event no longer exists"

        approver = User.query.get(approver_id)
        if not approver:
            return False, "Approver not found"

        is_target = (
            (req.to_user_id is not None and approver.id == req.to_user_id)
            or (
                req.to_organization_id is not None
                and approver.has_org_role(req.to_organization_id, "org_owner", "org_admin")
            )
        )
        is_admin = approver.is_super_admin()
        if not (is_target or is_admin):
            return False, "Unauthorized to approve this transfer request"

        # In a real system, verify if approver has the right to accept (e.g. is target owner or admin)
        # For hardening, we explicitly ensure the change is atomic and logged.
        
        to_owner_type = OwnerType.INDIVIDUAL if req.to_user_id else OwnerType.ORGANIZATION
        to_owner_id = req.to_user_id if req.to_user_id else req.to_organization_id

        try:
            req.approve(approver_id)

            log_entry = EventTransferLog(
                event_id=event.id,
                from_owner_type=event.current_owner_type,
                from_owner_id=event.current_owner_id,
                to_owner_type=to_owner_type,
                to_owner_id=to_owner_id,
                transferred_by_id=approver_id,
                extra_data={"request_id": req.id, "reason": req.reason}
            )
            db.session.add(log_entry)

            # Capture old owner for EventRole update
            old_owner_type = event.current_owner_type
            old_owner_id = event.current_owner_id

            event.current_owner_type = to_owner_type
            event.current_owner_id = to_owner_id
            event.updated_at = datetime.now(timezone.utc)

            db.session.commit()

            # Update EventRoles after successful transfer
            try:
                from app.events.models import EventRole
                
                # Deactivate old owner's EventRole
                old_roles = EventRole.query.filter_by(
                    event_id=event.id, 
                    role="owner"
                ).filter(
                    EventRole.user_id == old_owner_id
                ).all()
                for old_role in old_roles:
                    old_role.is_active = False
                
                # Create new owner's EventRole
                if to_owner_type == OwnerType.INDIVIDUAL and to_owner_id:
                    new_owner_role = EventRole(
                        event_id=event.id,
                        user_id=to_owner_id,
                        role="owner",
                        title="Event Owner",
                        assigned_by_id=approver_id,
                        permissions=[
                            'view_coordination', 'manage_coordination', 'check_in',
                            'guest.view', 'guest.create', 'guest.edit', 'guest.import',
                            'guest.archive', 'guest.link_account', 'guest.merge',
                            'assignment.view', 'accommodation.assign', 'accommodation.cancel',
                            'accommodation.allocate_room', 'transport.assign', 'transport.cancel',
                            'transport.plan', 'tourism.assign', 'tourism.cancel',
                            'experience.assign', 'wallet.view', 'allowance.create',
                            'allowance.adjust', 'wallet.authorise_spend', 'financial.approve',
                            'financial.view', 'journey.view', 'journey.manage',
                            'journey.override', 'exception.resolve', 'coverage.view',
                            'group.view', 'group.create', 'group.edit', 'group.bulk_assign',
                            'group.vip_manage', 'notify.guest', 'notify.bulk', 'message.view',
                        ],
                    )
                    db.session.add(new_owner_role)
                
                elif to_owner_type == OwnerType.ORGANIZATION and to_owner_id:
                    # For organization transfers, create EventRole for org admins/owners
                    from app.identity.models.user import User
                    from sqlalchemy.orm import joinedload
                    
                    org_members = User.query.join(User.organisations).filter(
                        User.organisations.any(id=to_owner_id)
                    ).options(joinedload(User.organisations)).all()
                    
                    for member in org_members:
                        if member.has_org_role(to_owner_id, "org_owner", "org_admin"):
                            new_owner_role = EventRole(
                                event_id=event.id,
                                user_id=member.id,
                                role="owner",
                                title="Event Owner",
                                organisation_id=to_owner_id,
                                assigned_by_id=approver_id,
                                permissions=[
                                    'view_coordination', 'manage_coordination', 'check_in',
                                    'guest.view', 'guest.create', 'guest.edit', 'guest.import',
                                    'guest.archive', 'guest.link_account', 'guest.merge',
                                    'assignment.view', 'accommodation.assign', 'accommodation.cancel',
                                    'accommodation.allocate_room', 'transport.assign', 'transport.cancel',
                                    'transport.plan', 'tourism.assign', 'tourism.cancel',
                                    'experience.assign', 'wallet.view', 'allowance.create',
                                    'allowance.adjust', 'wallet.authorise_spend', 'financial.approve',
                                    'financial.view', 'journey.view', 'journey.manage',
                                    'journey.override', 'exception.resolve', 'coverage.view',
                                    'group.view', 'group.create', 'group.edit', 'group.bulk_assign',
                                    'group.vip_manage', 'notify.guest', 'notify.bulk', 'message.view',
                                ],
                            )
                            db.session.add(new_owner_role)
                
                db.session.commit()
            except Exception as role_exc:
                logger.warning(f"Failed to update EventRoles after transfer for event {event.id}: {role_exc}")
                db.session.rollback()

            return True, None
        except Exception as e:
            db.session.rollback()
            return False, str(e)

    @classmethod
    def delete_event(cls, event_id: str, user_id: int) -> Tuple[bool, Optional[str]]:
        Event = cls._get_event_model_class()
        Registration = cls._get_registration_class()
        event = Event.query.filter_by(slug=event_id).first()
        if not event:
            return False, "Event not found"
        user = db.session.get(User, user_id)
        if not user or not _is_event_owner(user, event):
            return False, "Unauthorized"
        registrations = Registration.query.filter_by(event_id=event.id).count()
        if registrations > 0:
            return False, f"Cannot delete event with {registrations} existing registrations"
        from sqlalchemy import func
        event.is_deleted = True
        event.deleted_at = func.now()
        event.deleted_by_id = user_id
        event.status = EventStatus.ARCHIVED
        db.session.commit()
        return True, None

    @classmethod
    def get_events_by_organizer(cls, organizer_id: int) -> List[Dict]:
        Event = cls._get_event_model_class()
        from sqlalchemy import or_, and_
        from app.events.models import EventRole
        events = Event.query.outerjoin(
            EventRole, Event.id == EventRole.event_id
        ).filter(
            or_(
                and_(Event.current_owner_type == 'individual', Event.current_owner_id == organizer_id),
                EventRole.user_id == organizer_id
            )
        ).order_by(Event.created_at.desc()).all()
        return [cls._event_to_dict(event) for event in events]

    @classmethod
    def get_organizer_event_models(cls, user: Any) -> List[Any]:
        """Return Event model instances the user can manage.

        Includes individually owned events, events where the user holds an
        active EventRole, and events owned by organisations the user administers.
        Used by universal (cross-event) management routes.
        """
        Event = cls._get_event_model_class()
        from sqlalchemy import or_, and_
        from app.events.models import EventRole

        managed = Event.query.outerjoin(
            EventRole, Event.id == EventRole.event_id
        ).filter(
            or_(
                and_(Event.current_owner_type == 'individual', Event.current_owner_id == user.id),
                EventRole.user_id == user.id
            )
        ).order_by(Event.created_at.desc()).all()

        org_event_ids = set()
        for membership in getattr(user, "organisations", []):
            if user.has_org_role(membership.organisation_id, "org_owner", "org_admin"):
                org_events = Event.query.filter_by(organisation_id=membership.organisation_id).all()
                managed.extend(org_events)

        seen = set()
        unique = []
        for e in managed:
            if e.id not in seen:
                seen.add(e.id)
                unique.append(e)
        return unique

    @classmethod
    def get_featured_event(cls) -> Optional[Dict]:
        Event = cls._get_event_model_class()
        featured = Event.query.filter_by(featured=True, status=EventStatus.PUBLISHED).first()
        if featured:
            return cls._event_to_dict(featured)
        from datetime import date
        upcoming = Event.query.filter(Event.status == EventStatus.PUBLISHED, Event.start_date >= date.today()
        ).order_by(Event.start_date).first()
        return cls._event_to_dict(upcoming) if upcoming else None

    @classmethod
    def get_upcoming_events(cls, limit: int = 3, exclude_featured: bool = False) -> List[Dict]:
        from datetime import date
        Event = cls._get_event_model_class()
        query = Event.query.filter(Event.status == EventStatus.PUBLISHED, Event.start_date >= date.today()
        ).order_by(Event.start_date)
        events = query.limit(limit + 1).all()
        if exclude_featured:
            featured = cls.get_featured_event()
            if featured:
                events = [e for e in events if e.slug != featured.get('slug')]
        return [cls._event_to_dict(event) for event in events[:limit]]

    @classmethod
    def get_event_stats(cls, event_id: str) -> Dict:
        event = cls.get_event_model(event_id)
        if not event:
            return {}
        Registration = cls._get_registration_class()
        registrations = Registration.query.filter_by(event_id=event.id).all()
        total_registrations = len(registrations)
        total_revenue = sum(float(r.registration_fee) for r in registrations if r.payment_status == 'paid')
        checked_in_count = len([r for r in registrations if r.status == 'checked_in'])
        return {"event": cls._event_to_dict(event), "total_registrations": total_registrations,
                "total_revenue": total_revenue, "checked_in_count": checked_in_count}

    @classmethod
    def get_event_model(cls, event_id: str):
        """Get the actual Event model instance by slug"""
        Event = cls._get_event_model_class()
        return Event.query.filter_by(slug=event_id).first()

    @classmethod
    def get_event_model_by_public_id(cls, public_id: str):
        """Get the actual Event model instance by public_id"""
        Event = cls._get_event_model_class()
        return Event.query.filter_by(public_id=public_id).first()

    @classmethod
    def approve_event(cls, event_id: str, admin_id: int) -> Tuple[bool, Optional[str]]:
        event = cls.get_event_model(event_id)
        if not event:
            return False, "Event not found"
        _assert_no_open_flags(event.id)
        event.status = EventStatus.PUBLISHED
        event.approved_at = datetime.now(timezone.utc)
        event.approved_by_id = admin_id
        event.rejected_at = None
        event.rejection_reason = None
        db.session.commit()
        logger.info(f"Event approved: {event.slug} by admin {admin_id}")
        return True, None

    @classmethod
    def reject_event(cls, event_id: str, admin_id: int, reason: str = None) -> Tuple[bool, Optional[str]]:
        event = cls.get_event_model(event_id)
        if not event:
            return False, "Event not found"
        event.status = EventStatus.REJECTED
        event.rejected_at = datetime.now(timezone.utc)
        event.rejection_reason = reason
        event.approved_at = None
        event.approved_by_id = None
        db.session.commit()
        logger.info(f"Event rejected: {event.slug} by admin {admin_id}")
        return True, None

    @classmethod
    def _event_to_dict(cls, event) -> Dict:
        website = event.website
        if website == "":
            website = None
        status_value = event.status if event.status else None
        sanitized_status = cls.sanitize_status(status_value) if status_value else None
        return {
            "id": event.public_id, "slug": event.slug, "event_ref": event.event_ref,
            "name": event.name, "description": event.description or '', "category": event.category,
            "city": event.city, "country": event.country, "venue": event.venue,
            "timezone_name": event.timezone_name,
            "start_date": event.start_date.isoformat() if event.start_date else None,
            "end_date": event.end_date.isoformat() if event.end_date else None,
            "created_at": event.created_at.isoformat() if event.created_at else None,
            "updated_at": event.updated_at.isoformat() if event.updated_at else None,
            "max_capacity": event.max_capacity, "registration_required": event.registration_required,
            "registration_fee": float(event.registration_fee) if event.registration_fee else 0,
            "registration_opens_at": cls._as_utc(getattr(event, "registration_opens_at", None)).isoformat()
            if getattr(event, "registration_opens_at", None) else None,
            "registration_closes_at": cls._as_utc(getattr(event, "registration_closes_at", None)).isoformat()
            if getattr(event, "registration_closes_at", None) else None,
            "currency": event.currency, "status": sanitized_status, "featured": event.featured,
            "organizer_id": event.organizer_id, "website": website,
            "contact_email": event.contact_email, "contact_phone": event.contact_phone,
            "metadata": event.event_metadata or {},
            "approved_at": event.approved_at.isoformat() if event.approved_at else None,
            "rejected_at": event.rejected_at.isoformat() if event.rejected_at else None,
            "rejection_reason": event.rejection_reason,
            "ticket_types": [cls._ticket_type_to_dict(tt) for tt in event.ticket_types] if event.ticket_types else []
        }

    @classmethod
    def _ticket_type_to_dict(cls, ticket_type) -> Dict:
        Registration = cls._get_registration_class()
        reg_count = Registration.query.filter_by(ticket_type_id=ticket_type.id).count()
        metadata = {}
        if ticket_type.event and ticket_type.event.event_metadata:
            metadata = ticket_type.event.event_metadata.get(f"ticket_tier_{ticket_type.id}", {})
        return {
            "id": ticket_type.id, "name": ticket_type.name,
            "description": metadata.get("description", ticket_type.description or ""),
            "price": float(ticket_type.price), "capacity": ticket_type.capacity,
            "registration_count": reg_count,
            "available_from": ticket_type.available_from.isoformat() if ticket_type.available_from else None,
            "available_until": ticket_type.available_until.isoformat() if ticket_type.available_until else None,
            "is_active": ticket_type.is_active, "benefits": metadata.get("benefits", []),
            "min_purchase": metadata.get("min_purchase", 1), "payment_methods": metadata.get("payment_methods", [])
        }

    @classmethod
    def get_registration_count(cls, event_id: str, ticket_type_id: int = None) -> int:
        event = cls.get_event_model(event_id)
        if not event:
            return 0
        Registration = cls._get_registration_class()
        query = Registration.query.filter_by(event_id=event.id)
        if ticket_type_id:
            query = query.filter_by(ticket_type_id=ticket_type_id)
        return query.count()

    @classmethod
    def get_registrations_by_event(cls, event_id: str, status: str = None) -> List[Dict]:
        event = cls.get_event_model(event_id)
        if not event:
            return []
        Registration = cls._get_registration_class()
        query = Registration.query.filter_by(event_id=event.id)
        if status:
            query = query.filter_by(status=status)
        registrations = query.order_by(Registration.created_at.desc()).all()
        return [cls._registration_to_dict(reg) for reg in registrations]

    @classmethod
    def get_user_registrations(cls, user_id: int) -> List[Dict]:
        Registration = cls._get_registration_class()
        registrations = Registration.query.filter_by(user_id=user_id).order_by(Registration.created_at.desc()).all()
        return [cls._registration_to_dict(reg) for reg in registrations]

    @classmethod
    def get_registrations_made_for_others(cls, user_id: int) -> List[Dict]:
        """
        Get all registrations where this user booked for someone else.
        Returns registrations where booked_by_user_id == user_id AND user_id != user_id.
        """
        Registration = cls._get_registration_class()

        rows = Registration.query.filter(
            Registration.booked_by_user_id == user_id,
            Registration.user_id != user_id
        ).order_by(
            Registration.group_booking_id,
            func.coalesce(Registration.group_index, 0).asc()
        ).all()

        return [cls._registration_to_dict(r) for r in rows]

    @classmethod
    def group_registrations_by_batch(cls, registrations: List[Dict]) -> List[Dict]:
        """
        Group a list of registration dicts by group_booking_id.
        Returns list of {group_booking_id, group_label, event, attendees: [...]}
        """
        groups = {}
        for reg in registrations:
            gid = reg.get('group_booking_id')
            if not gid:
                # Individual registrations become their own "group"
                gid = f"single_{reg['id']}"

            if gid not in groups:
                groups[gid] = {
                    'group_booking_id': reg.get('group_booking_id'),
                    'group_label': reg.get('group_label'),
                    'event': reg.get('event'),
                    'attendees': []
                }
            groups[gid]['attendees'].append(reg)

        # Sort attendees within each group by group_index
        for gid in groups:
            groups[gid]['attendees'].sort(key=lambda x: x.get('group_index', 0))

        return list(groups.values())

    @classmethod
    def get_group_registrations_ordered(cls, group_booking_id: str) -> List[Dict]:
        """Get all registrations in a group, ordered by group_index (0 first, then 1..N)"""
        Registration = cls._get_registration_class()
        registrations = Registration.query.filter_by(
            group_booking_id=group_booking_id
        ).order_by(
            func.coalesce(Registration.group_index, 0).asc()
        ).all()
        return [cls._registration_to_dict(r) for r in registrations]

    @classmethod
    @with_transaction(isolation_level="REPEATABLE_READ")
    def register_for_event_optimistic(cls, identifier: str, user_id: int, data: Dict,
                                      idempotency_key: str = None, max_retries: int = 5,
                                      booking_type: str = BookingType.SELF.value,
                                      attendee_user_id: int = None,
                                      group_booking_id: str = None,
                                      group_index: Optional[int] = None,
                                      group_label: Optional[str] = None) -> Tuple[
        Optional[Dict], Optional[str], Optional[str]]:
        from sqlalchemy import func
        from decimal import Decimal

        if idempotency_key:
            if IdempotencyChecker.check_and_store(idempotency_key):
                logger.warning(f"Duplicate registration attempt detected: {idempotency_key}")
                Event = cls._get_event_model_class()
                Registration = cls._get_registration_class()
                event = Event.query.filter_by(slug=identifier).first()
                if event:
                    # Check for existing registration for THIS attendee
                    check_user_id = attendee_user_id or user_id
                    existing_reg = Registration.query.filter_by(event_id=event.id, user_id=check_user_id).first()
                else:
                    existing_reg = None
                if existing_reg:
                    qr_code = cls._generate_qr_code(existing_reg.qr_token, existing_reg.registration_ref)
                    return cls._registration_to_dict(existing_reg), qr_code, "Duplicate request - registration already processed"
                return None, None, "Duplicate request"

        if not idempotency_key:
            data_hash = hashlib.sha256(str(sorted(data.items())).encode()).hexdigest()
            idempotency_key = IdempotencyChecker.generate_key(user_id, identifier, data_hash)

        for attempt in range(max_retries):
            try:
                Event = cls._get_event_model_class()
                TicketType = cls._get_ticket_type_class()
                Registration = cls._get_registration_class()

                event = Event.query.filter_by(slug=identifier).first()
                if not event:
                    return None, None, "Event not found"

                ticket_type_id = data.get("ticket_type_id")
                gate_error = cls._registration_gate_error(event, ticket_type_id)
                if gate_error:
                    logger.warning("Registration blocked for %s: %s", identifier, gate_error)
                    return None, None, gate_error
                ticket_type = None

                if ticket_type_id:
                    ticket_type = TicketType.query.filter_by(id=ticket_type_id, event_id=event.id, is_active=True).first()
                    if not ticket_type:
                        return None, None, "Invalid ticket type"
                else:
                    ticket_type = TicketType.query.filter_by(event_id=event.id, is_active=True).order_by(TicketType.price.asc()).first()
                    if not ticket_type:
                        has_paid_tier = any(
                            ticket.price and ticket.price > 0
                            for ticket in event.ticket_types
                        )
                        if has_paid_tier or event.registration_fee:
                            return None, None, "No active ticket types available for this event."
                        ticket_type = TicketType(
                            event_id=event.id,
                            name="Free Entry",
                            description="Free admission",
                            price=0,
                            capacity=0,
                            is_active=True,
                        )
                        db.session.add(ticket_type)
                        db.session.flush()

                discount_amount = Decimal("0.00")
                discount_code = data.get("discount_code")
                if discount_code:
                    discount, error = cls.validate_discount_code(identifier, discount_code, ticket_type_id)
                    if error:
                        return None, None, f"Discount code error: {error}"
                    if discount:
                        discount_amount = discount

                ticket_price = Decimal(str(ticket_type.price))
                final_price = max(ticket_price - discount_amount, Decimal("0.00"))

                actual_attendee_id = attendee_user_id or user_id
                check_user_id = user_id
                if booking_type == BookingType.THIRD_PARTY.value:
                    check_user_id = attendee_user_id if attendee_user_id else user_id
                elif booking_type == BookingType.GROUP.value:
                    check_user_id = None

                if check_user_id:
                    existing = Registration.query.filter_by(
                        event_id=event.id,
                        user_id=check_user_id
                    ).first()
                    if existing:
                        if idempotency_key:
                            return None, None, (
                                "Duplicate request - registration already processed"
                            )
                        if booking_type == BookingType.THIRD_PARTY.value:
                            attendee_name = data.get("full_name")
                            attendee_email = data.get("email")
                            return None, None, f"The attendee ({attendee_name or attendee_email}) is already registered for this event"
                        return None, None, "You are already registered for this event"

                if ticket_type.capacity and ticket_type.capacity > 0:
                    from app.events.inventory import decrement_capacity, ReservationInventoryError
                    try:
                        decrement_capacity(ticket_type.id, 1, event_id=event.id)
                    except ReservationInventoryError as exc:
                        raise SoldOutException(str(exc))

                reg_count = db.session.query(func.count(Registration.id)).filter_by(event_id=event.id).scalar() or 0
                sequence = reg_count + 1

                registration = Registration(
                    event_id=event.id, user_id=actual_attendee_id, ticket_type_id=ticket_type.id,
                    full_name=data.get("full_name", "").strip(), email=data.get("email", "").strip().lower(),
                    phone=data.get("phone", "").strip(), nationality=data.get("nationality", "").strip(),
                    id_number=data.get("id_number", "").strip(), id_type=data.get("id_type", "national_id"),
                    ticket_type=ticket_type.name, registration_fee=float(ticket_type.price),
                    payment_status="free" if ticket_type.price == 0 else "pending",
                    registered_by=booking_type, 
                    status="confirmed" if ticket_type.price == 0 else "pending_payment",
                    # NEW: Third-party registration tracking
                    booked_by_user_id=user_id,
                    booking_type=booking_type,
                    group_booking_id=group_booking_id,
                    group_index=group_index,
                    group_label=group_label,
                    attendee_user_id=actual_attendee_id if booking_type != "self" else None
                )

                registration.generate_refs(event.slug, sequence)
                db.session.add(registration)
                db.session.flush()

                qr_code = cls._generate_qr_code(registration.qr_token, registration.registration_ref)

                logger.info(f"User {user_id} registered attendee {actual_attendee_id}: {registration.registration_ref} (sequence {sequence})")
                db.session.commit()
                cls.invalidate_registration_availability(event)

                return cls._registration_to_dict(registration), qr_code, None

            except SoldOutException as e:
                raise e
            except Exception as e:
                logger.warning(f"Registration attempt {attempt + 1} failed: {e}")
                # A PostgreSQL serialization failure aborts the current
                # transaction.  Roll it back before the retry can issue SQL;
                # otherwise every subsequent attempt fails with
                # InFailedSqlTransaction.
                db.session.rollback()
                if attempt == max_retries - 1:
                    logger.error(f"Max retries exceeded for registration: {e}")
                    return None, None, "Registration failed after multiple attempts. Please try again."
                time.sleep(0.1 * (2 ** attempt))

        return None, None, "Registration failed"

    @classmethod
    @with_transaction(isolation_level="REPEATABLE_READ")
    def add_to_waitlist(cls, identifier: str, user_id: int, data: Dict) -> Tuple[Optional[Dict], Optional[str]]:
        try:
            Event = cls._get_event_model_class()
            Registration = cls._get_registration_class()
            Waitlist = cls._get_waitlist_class()
            TicketType = cls._get_ticket_type_class()

            event = Event.query.filter_by(slug=identifier, is_deleted=False).first()
            if not event:
                return None, "Event not found"

            existing_reg = Registration.query.filter_by(event_id=event.id, user_id=user_id).first()
            if existing_reg:
                return None, "You are already registered for this event"

            existing_waitlist = Waitlist.query.filter_by(event_id=event.id, user_id=user_id, status="pending").first()
            if existing_waitlist:
                return cls._waitlist_to_dict(existing_waitlist), "Already on waitlist"

            ticket_type_id = data.get("ticket_type_id")
            ticket_type = None
            if ticket_type_id:
                ticket_type = TicketType.query.filter_by(id=ticket_type_id, event_id=event.id).first()

            last_position = db.session.query(func.max(Waitlist.position)).filter_by(event_id=event.id, status="pending").scalar() or 0

            waitlist_entry = Waitlist(
                event_id=event.id, user_id=user_id, ticket_type_id=ticket_type.id if ticket_type else None,
                position=last_position + 1, email=data.get("email", ""), phone=data.get("phone", ""), status="pending"
            )

            db.session.add(waitlist_entry)
            db.session.flush()

            logger.info(f"User {user_id} added to waitlist for event {identifier} at position {waitlist_entry.position}")
            return cls._waitlist_to_dict(waitlist_entry), None

        except Exception as e:
            logger.error(f"Error adding to waitlist: {e}")
            return None, str(e)

    @classmethod
    def _waitlist_to_dict(cls, waitlist) -> Dict:
        return {
            "id": waitlist.id, "event_id": waitlist.event_id, "user_id": waitlist.user_id,
            "ticket_type_id": waitlist.ticket_type_id, "position": waitlist.position,
            "status": waitlist.status, "email": waitlist.email, "phone": waitlist.phone,
            "created_at": waitlist.created_at.isoformat() if waitlist.created_at else None,
            "notified_at": waitlist.notified_at.isoformat() if waitlist.notified_at else None,
            "converted_at": waitlist.converted_at.isoformat() if waitlist.converted_at else None,
        }

    @classmethod
    def register_for_event_with_payment(cls, identifier: str, user_id: int, data: Dict) -> Tuple[
        Optional[Dict], Optional[str], Optional[str]]:
        from decimal import Decimal

        try:
            with db.session.begin_nested():
                Event = cls._get_event_model_class()
                TicketType = cls._get_ticket_type_class()
                Registration = cls._get_registration_class()

                event = Event.query.with_for_update().filter_by(slug=identifier).first()
                if not event:
                    return None, None, "Event not found"

                ticket_type_id = data.get("ticket_type_id")
                gate_error = cls._registration_gate_error(event, ticket_type_id)
                if gate_error:
                    logger.warning("Payment registration blocked for %s: %s", identifier, gate_error)
                    return None, None, gate_error
                ticket_type = None

                if ticket_type_id:
                    ticket_type = TicketType.query.with_for_update().filter_by(id=ticket_type_id, event_id=event.id).first()
                    if not ticket_type:
                        return None, None, "Invalid ticket type"
                else:
                    ticket_type = TicketType.query.with_for_update().filter_by(event_id=event.id, price=0, is_active=True).first()
                    if not ticket_type:
                        return None, None, "No ticket type selected or available for registration."

                if ticket_type.capacity > 0:
                    current_count = db.session.query(db.func.count(Registration.id)).filter_by(ticket_type_id=ticket_type.id).scalar()
                    if current_count >= ticket_type.capacity:
                        return None, None, f"Ticket tier '{ticket_type.name}' is sold out"

                if event.max_capacity > 0:
                    event_count = db.session.query(db.func.count(Registration.id)).filter_by(event_id=event.id).scalar()
                    if event_count >= event.max_capacity:
                        return None, None, "Event has reached full capacity"

                existing = Registration.query.filter_by(event_id=event.id, user_id=user_id).first()
                if existing:
                    return None, None, "You are already registered for this event"

                fee = float(ticket_type.price)
                requires_payment = fee > 0

                payment_txn_id = None
                payment_status = "free"

                if requires_payment:
                    if not WalletService:
                        logger.error("WalletService not available for payment processing.")
                        return None, None, "Payment service temporarily unavailable. Please try again later."

                    try:
                        wallet_service = WalletService()
                        account = wallet_service.account_repo.get_by_user_id(user_id, event.currency)
                        if not account:
                            return None, None, f"No wallet found for {event.currency}"

                        client_request_id = f"EVT-REG-{identifier}-{user_id}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
                        result = wallet_service.withdraw(
                            account_id=str(account.id), amount=Decimal(str(fee)), currency=event.currency,
                            client_request_id=client_request_id,
                            metadata={"event_slug": identifier, "event_name": event.name, "purpose": "event_ticket_purchase"}
                        )

                        if result.get("status") != "success":
                            error = result.get("error", "Payment failed")
                            logger.error(f"Payment failed for user {user_id}: {error}")
                            if "insufficient" in error.lower() or "balance" in error.lower():
                                return None, None, "Insufficient funds in your wallet. Please top up and try again."
                            return None, None, f"Payment failed: {error}"

                        payment_txn_id = result.get("transaction_id")
                        payment_status = "paid"
                        logger.info(f"Payment successful for user {user_id}: {payment_txn_id}")

                    except ImportError as e:
                        logger.error(f"WalletService import error: {e}")
                        return None, None, "Payment service configuration error."
                    except Exception as payment_error:
                        logger.error(f"Payment processing error for user {user_id}: {payment_error}", exc_info=True)
                        return None, None, "Payment processing failed. Please try again or contact support."

                last_reg = Registration.query.filter_by(event_id=event.id).order_by(Registration.id.desc()).first()
                sequence = (last_reg.id if last_reg else 0) + 1

                registration = Registration(
                    event_id=event.id, user_id=user_id, ticket_type_id=ticket_type.id,
                    full_name=data.get("full_name", "").strip(), email=data.get("email", "").strip().lower(),
                    phone=data.get("phone", "").strip(), nationality=data.get("nationality", "").strip(),
                    id_number=data.get("id_number", "").strip(), id_type=data.get("id_type", "national_id"),
                    ticket_type=ticket_type.name, registration_fee=fee, payment_status=payment_status,
                    wallet_txn_id=payment_txn_id, registered_by="self",
                    status="confirmed" if payment_status in ["paid", "free"] else "pending_payment"
                )

                registration.generate_refs(event.slug, sequence)
                db.session.add(registration)

                qr_code = cls._generate_qr_code(registration.qr_token, registration.registration_ref)

                logger.info(f"User {user_id} registered for {identifier} with payment {payment_status}")
                cls.invalidate_registration_availability(event)

                if SIGNALS_AVAILABLE:
                    try:
                        from flask import current_app
                        event_registered.send(current_app._get_current_object(), user_id=user_id,
                                             event_id=event.id, registration_id=registration.id,
                                             ticket_type=ticket_type.name)
                    except Exception as sig_error:
                        logger.warning(f"Failed to send event_registered signal: {sig_error}")

                return cls._registration_to_dict(registration), qr_code, None

        except Exception as e:
            logger.error(f"Registration with payment failed: {e}", exc_info=True)
            return None, None, "An unexpected error occurred during registration"

    @classmethod
    def check_in_attendee(cls, qr_token: str, checked_by_user_id: int) -> Tuple[bool, Optional[str], Optional[Dict]]:
        from datetime import datetime, timezone, date, timedelta
        import hmac
        import hashlib
        import os

        parts = qr_token.rsplit(':', 1)
        if len(parts) != 2:
            return False, "Invalid or tampered QR code", None
        payload, provided_sig = parts[0], parts[1]

        key = os.environ.get('QR_SECRET_KEY', 'dev-secret-change-in-production').encode()
        expected_sig = hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()[:24]

        if not hmac.compare_digest(provided_sig, expected_sig):
            return False, "Invalid or tampered QR code", None

        payload_parts = payload.split(':')
        if len(payload_parts) < 2:
            return False, "Invalid QR code format", None
        reg_ref_from_payload = payload_parts[1]

        Registration = cls._get_registration_class()
        Event = cls._get_event_model_class()
        registration = Registration.query.filter_by(registration_ref=reg_ref_from_payload).first()

        if not registration:
            return False, "Invalid QR code", None

        event = db.session.get(Event, registration.event_id)
        if event and event.end_date:
            if date.today() > event.end_date + timedelta(days=1):
                return False, "This ticket has expired", None

        if registration.status == "checked_in":
            return False, f"Already checked in at {registration.checked_in_at.strftime('%Y-%m-%d %H:%M')}", None

        if registration.status == "cancelled":
            return False, "Registration has been cancelled", None

        registration.status = "checked_in"
        registration.checked_in_at = datetime.now(timezone.utc)
        registration.checked_in_by_id = checked_by_user_id

        db.session.commit()

        event = db.session.get(Event, registration.event_id)

        result = {
            "name": registration.full_name, "ticket_type": registration.ticket_type,
            "ticket_type_id": registration.ticket_type_id,
            "event_name": event.name if event else "Unknown",
            "event_start_date": event.start_date.isoformat() if event and event.start_date else None,
            "event_venue": event.venue if event else None, "registration_ref": registration.registration_ref,
            "photo_url": None, "nationality": registration.nationality, "phone": registration.phone,
            "checked_in_at": registration.checked_in_at.isoformat() if registration.checked_in_at else None,
        }

        logger.info(f"Checked in: {registration.registration_ref} by user {checked_by_user_id}")
        return True, f"Welcome {registration.full_name}! Successfully checked in.", result

    @classmethod
    def check_in_attendee_by_ref(cls, registration_ref: str, checked_by_user_id: int) -> Tuple[bool, Optional[str], Optional[Dict]]:
        Registration = cls._get_registration_class()
        Event = cls._get_event_model_class()

        registration = Registration.query.filter_by(registration_ref=registration_ref).first()
        if not registration:
            return False, "Registration not found", None

        event = db.session.get(Event, registration.event_id)
        if event and event.end_date:
            if date.today() > event.end_date + timedelta(days=1):
                return False, "This ticket has expired", None

        if registration.status == "checked_in":
            return False, f"Already checked in at {registration.checked_in_at.strftime('%Y-%m-%d %H:%M')}", None

        if registration.status == "cancelled":
            return False, "Registration has been cancelled", None

        registration.status = "checked_in"
        registration.checked_in_at = datetime.now(timezone.utc)
        registration.checked_in_by_id = checked_by_user_id
        db.session.commit()

        result = {
            "name": registration.full_name, "ticket_type": registration.ticket_type,
            "ticket_type_id": registration.ticket_type_id,
            "event_name": event.name if event else "Unknown",
            "event_start_date": event.start_date.isoformat() if event and event.start_date else None,
            "event_venue": event.venue if event else None, "registration_ref": registration.registration_ref,
            "photo_url": None, "nationality": registration.nationality, "phone": registration.phone,
            "checked_in_at": registration.checked_in_at.isoformat() if registration.checked_in_at else None,
        }

        logger.info(f"Checked in by ref: {registration.registration_ref} by user {checked_by_user_id}")
        return True, f"Welcome {registration.full_name}! Successfully checked in.", result

    @classmethod
    def _generate_qr_code(cls, qr_token: str, registration_ref: str) -> str:
        qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
        qr.add_data(qr_token)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buffered = BytesIO()
        img.save(buffered, format="PNG")
        img_str = base64.b64encode(buffered.getvalue()).decode()
        return f"data:image/png;base64,{img_str}"

    @classmethod
    def _registration_to_dict(cls, registration) -> Dict:
        Event = cls._get_event_model_class()
        event = db.session.get(Event, registration.event_id)

        event_dict = {
            "id": event.public_id if event else None, "slug": event.slug if event else None,
            "name": event.name if event else None,
            "start_date": event.start_date.isoformat() if event and event.start_date else None,
            "end_date": event.end_date.isoformat() if event and event.end_date else None,
        } if event else {"id": None, "slug": None, "name": "Unknown Event", "start_date": None, "end_date": None}

        result = {
            "id": registration.id, "registration_ref": registration.registration_ref,
            "ticket_number": registration.ticket_number, "qr_token": registration.qr_token,
            "full_name": registration.full_name, "email": registration.email, "phone": registration.phone,
            "nationality": registration.nationality, "ticket_type": registration.ticket_type,
            "ticket_type_id": registration.ticket_type_id, "status": registration.status,
            "payment_status": registration.payment_status,
            "registration_fee": float(registration.registration_fee),
            "checked_in_at": registration.checked_in_at.isoformat() if registration.checked_in_at else None,
            "created_at": registration.created_at.isoformat() if registration.created_at else None,
            "booking_type": registration.booking_type,
            "registered_by": registration.booking_type,  # deprecated alias
            "group_booking_id": registration.group_booking_id,
            "group_index": registration.group_index,
            "group_label": registration.group_label,
            "event": event_dict,
        }

        if not result.get('ticket_number'):
            result['ticket_number'] = result['registration_ref']
        if result.get('qr_token'):
            result['qr_token_hint'] = result['qr_token'][:8] + '...'
            del result['qr_token']
        else:
            result['qr_token_hint'] = None
        if not result.get('status'):
            result['status'] = 'confirmed'
        if not result.get('payment_status'):
            result['payment_status'] = 'free'
        if not result.get('registration_fee'):
            result['registration_fee'] = 0.0
        if not result.get('ticket_type'):
            result['ticket_type'] = 'General Admission'
        if not result.get('event'):
            result['event'] = {"id": None, "slug": None, "name": "Unknown Event", "start_date": None, "end_date": None}

        if hasattr(registration, 'discount_code_applied'):
            result['discount_code_applied'] = registration.discount_code_applied
        if hasattr(registration, 'discount_amount'):
            result['discount_amount'] = float(registration.discount_amount) if registration.discount_amount else 0.0

        try:
            Assignment = cls._get_assignment_class()
            assignment = Assignment.query.filter_by(event_id=registration.event_id, attendee_id=registration.user_id).first()
            if assignment:
                result['assignment'] = cls._assignment_to_dict(assignment)
        except Exception as e:
            logger.warning(f"Could not load assignment for registration {registration.id}: {e}")

        return result

    # OPTIMIZED VERSION - Fixes N+1 queries
    @classmethod
    def check_organizer_eligibility(cls, user_id: int) -> Dict[str, Any]:
        """
        Determine whether an attendee may "Become an Organizer".

        Eligibility requires:
          1. Account verification — email + phone verified and account active.
          2. Attendance history — at least one attended event (checked_in) OR
             a minimum number of registrations, proving real platform usage.

        Returns a structured result so the UI can both gate the flow and
        explain exactly what is missing.
        """
        from app.identity.models.user import User
        from app.auth.kyc_compliance import calculate_kyc_tier
        from app.events.models import OrganizerProfile

        ATTENDANCE_THRESHOLD = 1  # attended events required
        REGISTRATION_FLOOR = 2    # or this many total registrations

        user = db.session.get(User, user_id)
        if not user:
            return {
                "eligible": False,
                "reasons": ["Account not found."],
                "metrics": {},
                "already_organizer": False,
            }

        account_verified = bool(
            getattr(user, "email_verified", False)
            and getattr(user, "phone_verified", False)
            and getattr(user, "is_active", False)
        )

        try:
            kyc = calculate_kyc_tier(user_id)
            kyc_tier = kyc.get("tier")
        except Exception:
            kyc_tier = None

        attendee = cls.get_attendee_dashboard_data(user_id)
        attended_count = attendee.get("attended_count", 0)
        total_registrations = attendee.get("upcoming_count", 0) + attendee.get("past_count", 0)

        already_organizer = bool(
            OrganizerProfile.query.filter_by(user_id=user_id, is_deleted=False)
            .filter(OrganizerProfile.status.in_(["approved", "pending_review"]))
            .first()
        )

        reasons = []
        if not account_verified:
            if not getattr(user, "email_verified", False):
                reasons.append("Verify your email address")
            if not getattr(user, "phone_verified", False):
                reasons.append("Verify your phone number")
            if not getattr(user, "is_active", False):
                reasons.append("Activate your account")
        if attended_count < ATTENDANCE_THRESHOLD and total_registrations < REGISTRATION_FLOOR:
            reasons.append(
                f"Attend at least {ATTENDANCE_THRESHOLD} event"
                f"{'s' if ATTENDANCE_THRESHOLD != 1 else ''} "
                f"(or register for {REGISTRATION_FLOOR}+ events)"
            )

        eligible = (not reasons) and (not already_organizer)

        return {
            "eligible": eligible,
            "already_organizer": already_organizer,
            "reasons": reasons,
            "metrics": {
                "account_verified": account_verified,
                "email_verified": bool(getattr(user, "email_verified", False)),
                "phone_verified": bool(getattr(user, "phone_verified", False)),
                "kyc_tier": kyc_tier,
                "attended_count": attended_count,
                "total_registrations": total_registrations,
                "attendance_threshold": ATTENDANCE_THRESHOLD,
                "registration_floor": REGISTRATION_FLOOR,
            },
        }
    @classmethod
    def get_attendee_dashboard_data(cls, user_id: int) -> Dict:
        from sqlalchemy.orm import joinedload
        from datetime import date

        Registration = cls._get_registration_class()
        Assignment = cls._get_assignment_class()

        # Include tickets owned by this attendee and tickets the same user
        # purchased for guests. This lets the payer resume an unpaid Wallet
        # invoice from the attendee dashboard without exposing it to others.
        from sqlalchemy import or_
        all_registrations = Registration.query.options(
            joinedload(Registration.event)
        ).filter(
            or_(
                Registration.user_id == int(user_id),
                Registration.booked_by_user_id == int(user_id),
            )
        ).order_by(Registration.created_at.desc()).all()

        # Query 2: Fetch all assignments for this user in ONE query
        assignments = Assignment.query.filter_by(attendee_id=user_id).all()

        # Create lookup map for O(1) access
        assignment_map = {assignment.event_id: cls._assignment_to_dict(assignment) for assignment in assignments}

        upcoming_registrations = []
        past_registrations = []
        attended_count = 0
        total_spent = 0.0

        for reg in all_registrations:
            event = reg.event  # Already loaded - NO extra query!
            if not event:
                continue

            reg_dict = cls._registration_to_dict_with_assignments(reg, assignment_map)
            reg_dict["is_purchase_owner"] = bool(
                reg.booked_by_user_id is not None
                and int(reg.booked_by_user_id) == int(user_id)
            )
            reg_dict["purchase_reference"] = (
                str(reg.group_booking_id)
                if reg_dict["is_purchase_owner"]
                and str(reg.group_booking_id or "").startswith("EVP-")
                else None
            )

            if event.end_date and event.end_date >= date.today():
                upcoming_registrations.append(reg_dict)
            else:
                past_registrations.append(reg_dict)

            if reg.status == 'checked_in':
                attended_count += 1
            if reg.payment_status in {"paid", "free"} and reg.status in {"confirmed", "checked_in", "attended"}:
                total_spent += float(reg.registration_fee or 0)

        upcoming_registrations.sort(key=lambda x: x['event']['start_date'] if x['event']['start_date'] else '9999-12-31')
        past_registrations.sort(key=lambda x: x['event']['start_date'] if x['event']['start_date'] else '0000-01-01', reverse=True)

        return {
            "upcoming_registrations": upcoming_registrations,
            "past_registrations": past_registrations,
            "upcoming_count": len(upcoming_registrations),
            "past_count": len(past_registrations),
            "attended_count": attended_count,
            "total_spent": f"{total_spent:.2f}"
        }

    @classmethod
    def _registration_to_dict_with_assignments(cls, registration, assignment_map: Dict = None) -> Dict:
        """Convert Registration model to dict WITHOUT extra database queries."""
        event = registration.event  # Already loaded - NO extra query!

        event_dict = {
            "id": event.public_id if event else None, "slug": event.slug if event else None,
            "name": event.name if event else None,
            "start_date": event.start_date.isoformat() if event and event.start_date else None,
            "end_date": event.end_date.isoformat() if event and event.end_date else None,
        } if event else {"id": None, "slug": None, "name": "Unknown Event", "start_date": None, "end_date": None}

        result = {
            "id": registration.id, "event_id": registration.event_id,
            "registration_ref": registration.registration_ref, "ticket_number": registration.ticket_number,
            "full_name": registration.full_name, "email": registration.email, "phone": registration.phone,
            "nationality": registration.nationality, "ticket_type": registration.ticket_type,
            "ticket_type_id": registration.ticket_type_id, "status": registration.status,
            "payment_status": registration.payment_status,
            "registration_fee": float(registration.registration_fee) if registration.registration_fee else 0.0,
            "checked_in_at": registration.checked_in_at.isoformat() if registration.checked_in_at else None,
            "created_at": registration.created_at.isoformat() if registration.created_at else None,
            "booking_type": registration.booking_type,
            "registered_by": registration.registered_by,
            "group_booking_id": registration.group_booking_id,
            "group_index": registration.group_index,
            "group_label": registration.group_label,
            "event": event_dict,
        }

        if assignment_map and registration.event_id in assignment_map:
            result['assignment'] = assignment_map[registration.event_id]

        if not result.get('ticket_number'):
            result['ticket_number'] = result['registration_ref']
        if not result.get('status'):
            result['status'] = 'confirmed'
        if not result.get('payment_status'):
            result['payment_status'] = 'free'
        if not result.get('ticket_type'):
            result['ticket_type'] = 'General Admission'

        return result

    @classmethod
    def get_event_model_by_id(cls, event_id: int):
        Event = cls._get_event_model_class()
        return db.session.get(Event, event_id)

    @classmethod
    def get_events_by_organisation(cls, organisation_id: int) -> List[Dict]:
        Event = cls._get_event_model_class()
        events = Event.query.filter_by(organisation_id=organisation_id).order_by(Event.created_at.desc()).all()
        return [cls._event_to_dict(event) for event in events]

    @classmethod
    def get_events_managed_by_user(cls, user_id: int) -> List[Dict]:
        from app.identity.models.user import User
        from app.events.permissions import _is_event_owner
        Event = cls._get_event_model_class()
        user = db.session.get(User, user_id)
        if not user:
            return []
        events = []
        from sqlalchemy import or_, and_
        from app.events.models import EventRole
        user_events = Event.query.outerjoin(
            EventRole, Event.id == EventRole.event_id
        ).filter(
            or_(
                and_(Event.current_owner_type == 'individual', Event.current_owner_id == user_id),
                EventRole.user_id == user_id
            )
        ).all()
        events.extend(user_events)
        for membership in user.organisations:
            if user.has_org_role(membership.organisation_id, "org_owner", "org_admin"):
                org_events = Event.query.filter_by(organisation_id=membership.organisation_id).all()
                events.extend(org_events)
        unique_events = {e.id: e for e in events}.values()
        return [cls._event_to_dict(event) for event in unique_events]

    @classmethod
    def add_ticket_type(cls, identifier: str, data: Dict, user_id: int) -> Tuple[Optional[Dict], Optional[str]]:
        event = cls.get_event_model(identifier)
        if not event:
            return None, "Event not found"
        user = db.session.get(User, user_id)
        if not user or not _is_event_owner(user, event):
            return None, "Unauthorized"
        try:
            TicketType = cls._get_ticket_type_class()
            name = str(data.get("name") or "").strip()
            if not name:
                return None, "Ticket tier name is required"

            capacity_value = data.get("capacity")
            capacity = 0 if capacity_value in (None, "") else int(capacity_value)
            if capacity < 0:
                return None, "Capacity cannot be negative"

            ticket_type = TicketType(
                event_id=event.id, name=name, description=data.get("description"),
                price=data.get("price") or 0, capacity=capacity,
                available_from=datetime.strptime(data["available_from"], "%Y-%m-%dT%H:%M") if data.get("available_from") else None,
                available_until=datetime.strptime(data["available_until"], "%Y-%m-%dT%H:%M") if data.get("available_until") else None,
                is_active=data.get("is_active", True)
            )
            db.session.add(ticket_type)
            db.session.commit()
            return cls._ticket_type_to_dict(ticket_type), None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @classmethod
    def get_organizer_dashboard_data(cls, user_id: int) -> Dict:
        managed_events = cls.get_events_managed_by_user(user_id)
        Event = cls._get_event_model_class()
        Registration = cls._get_registration_class()
        from sqlalchemy import or_, and_
        from app.events.models import EventRole
        event_models = Event.query.outerjoin(
            EventRole, Event.id == EventRole.event_id
        ).filter(
            or_(
                and_(Event.current_owner_type == 'individual', Event.current_owner_id == user_id),
                EventRole.user_id == user_id
            )
        ).all()
        total_registrations = 0
        total_revenue = 0.0
        total_checkins = 0
        active_events_list = []
        for event_model in event_models:
            reg_count = Registration.query.filter_by(event_id=event_model.id).count()
            reg_revenue = db.session.query(func.sum(Registration.registration_fee)).filter_by(
                event_id=event_model.id, payment_status='paid'
            ).scalar() or 0
            checked_in = Registration.query.filter_by(
                event_id=event_model.id, status='checked_in'
            ).count()
            total_registrations += reg_count
            total_revenue += float(reg_revenue)
            total_checkins += checked_in
            if event_model.status in ['active', 'published']:
                event_dict = cls._event_to_dict(event_model)
                event_dict['registration_count'] = reg_count
                event_dict['revenue'] = float(reg_revenue)
                active_events_list.append(event_dict)
        return {
            "stats": {"total_events": len(managed_events), "total_registrations": total_registrations,
                     "total_revenue": f"{total_revenue:.2f}", "total_checkins": total_checkins,
                     "active_events": len(active_events_list)},
            "active_events": active_events_list[:5], "managed_events": managed_events
        }

    @classmethod
    def get_service_provider_dashboard_data(cls, user_id: int) -> Dict:
        from flask import current_app
        dashboard_data = {"user_properties": [], "user_vehicles": [], "relevant_events": [],
                         "event_assignments": [], "property_count": 0, "vehicle_count": 0}
        try:
            from app.events.signal_handlers import service_provider_data_requested
            responses = []
            def collect_response(sender, **kwargs):
                responses.append(kwargs)
            service_provider_data_requested.connect(collect_response, weak=False)
            service_provider_data_requested.send(current_app._get_current_object(), user_id=user_id, dashboard_data=dashboard_data)
            service_provider_data_requested.disconnect(collect_response)
            for response in responses:
                if 'properties' in response:
                    dashboard_data['user_properties'].extend(response['properties'])
                if 'vehicles' in response:
                    dashboard_data['user_vehicles'].extend(response['vehicles'])
                if 'event_assignments' in response:
                    dashboard_data['event_assignments'].extend(response['event_assignments'])
        except Exception as e:
            logger.warning(f"Could not collect service provider data via signals: {e}")
        service_cities = set()
        for prop in dashboard_data['user_properties']:
            if isinstance(prop, dict) and prop.get('city'):
                service_cities.add(prop['city'])
            elif hasattr(prop, 'city') and prop.city:
                service_cities.add(prop.city)
        for vehicle in dashboard_data['user_vehicles']:
            if isinstance(vehicle, dict) and vehicle.get('current_location'):
                service_cities.add(vehicle['current_location'])
            elif hasattr(vehicle, 'current_location') and vehicle.current_location:
                service_cities.add(vehicle.current_location)
        if service_cities:
            Event = cls._get_event_model_class()
            all_published_events = Event.query.filter(
                Event.status == EventStatus.PUBLISHED, Event.city.in_(list(service_cities))
            ).order_by(Event.start_date).limit(5).all()
            dashboard_data['relevant_events'] = [cls._event_to_dict(e) for e in all_published_events]
        dashboard_data['property_count'] = len(dashboard_data['user_properties'])
        dashboard_data['vehicle_count'] = len(dashboard_data['user_vehicles'])
        return dashboard_data

    @classmethod
    def register_for_event(cls, identifier: str, user_id: int, data: Dict,
                           booking_type: str = BookingType.SELF.value,
                           attendee_email: str = None,
                           attendee_name: str = None,
                           attendee_phone: str = None,
                           group_booking_id: str = None,
                           group_index: Optional[int] = None,
                           group_label: Optional[str] = None) -> Tuple[Optional[Dict], Optional[str], Optional[str]]:
        
        # Determine attendee ID based on booking type
        attendee_user_id = user_id  # default to booker (self)
        
        if booking_type == BookingType.THIRD_PARTY.value:
            # Create or find attendee user
            attendee_user_id, error = find_or_create_attendee_user(
                email=attendee_email,
                name=attendee_name,
                phone=attendee_phone
            )
            if error:
                return None, None, error
        
        # For group bookings, generate ID if not provided
        if booking_type == BookingType.GROUP.value and not group_booking_id:
            import uuid
            group_booking_id = str(uuid.uuid4())

        use_optimistic = True
        if use_optimistic:
            return cls.register_for_event_optimistic(
                identifier, user_id, data, 
                booking_type=booking_type,
                attendee_user_id=attendee_user_id,
                group_booking_id=group_booking_id,
                group_index=group_index,
                group_label=group_label
            )
        else:
            return cls._register_for_event_pessimistic(
                identifier, user_id, data,
                booking_type=booking_type,
                attendee_user_id=attendee_user_id,
                group_booking_id=group_booking_id,
                group_index=group_index,
                group_label=group_label
            )

    @classmethod
    def _register_for_event_pessimistic(cls, identifier: str, user_id: int, data: Dict,
                                       booking_type: str = BookingType.SELF.value,
                                       attendee_user_id: int = None,
                                       group_booking_id: str = None,
                                       group_index: Optional[int] = None,
                                       group_label: Optional[str] = None) -> Tuple[Optional[Dict], Optional[str], Optional[str]]:
        from sqlalchemy import func
        try:
            with db.session.begin_nested():
                Event = cls._get_event_model_class()
                TicketType = cls._get_ticket_type_class()
                Registration = cls._get_registration_class()
                event = Event.query.with_for_update().filter_by(slug=identifier).first()
                if not event:
                    return None, None, "Event not found"
                ticket_type_id = data.get("ticket_type_id")
                gate_error = cls._registration_gate_error(event, ticket_type_id)
                if gate_error:
                    logger.warning("Registration blocked for %s: %s", identifier, gate_error)
                    return None, None, gate_error
                ticket_type = None
                if ticket_type_id:
                    ticket_type = TicketType.query.with_for_update().filter_by(id=ticket_type_id, event_id=event.id).first()
                    if not ticket_type:
                        return None, None, "Invalid ticket type"
                else:
                    ticket_type = TicketType.query.with_for_update().filter_by(event_id=event.id, is_active=True).order_by(TicketType.price.asc()).first()
                    if not ticket_type:
                        has_paid_tier = any(
                            ticket.price and ticket.price > 0
                            for ticket in event.ticket_types
                        )
                        if has_paid_tier or event.registration_fee:
                            return None, None, "No active ticket types available for this event."
                        ticket_type = TicketType(
                            event_id=event.id,
                            name="Free Entry",
                            description="Free admission",
                            price=0,
                            capacity=0,
                            is_active=True,
                        )
                        db.session.add(ticket_type)
                        db.session.flush()
                # Determine who we're checking for before changing capacity.
                actual_attendee_id = attendee_user_id or user_id
                check_user_id = user_id
                if booking_type == BookingType.THIRD_PARTY.value:
                    check_user_id = attendee_user_id if attendee_user_id else user_id
                elif booking_type == BookingType.GROUP.value:
                    check_user_id = None

                if check_user_id:
                    existing = Registration.query.filter_by(
                        event_id=event.id,
                        user_id=check_user_id
                    ).first()
                    if existing:
                        if booking_type == BookingType.THIRD_PARTY.value:
                            attendee_name = data.get("full_name")
                            attendee_email = data.get("email")
                            return None, None, f"The attendee ({attendee_name or attendee_email}) is already registered for this event"
                        return None, None, "You are already registered for this event"

                email_val = (data.get("email") or "").strip().lower()
                if email_val:
                    existing_email = Registration.query.filter_by(
                        event_id=event.id,
                        email=email_val
                    ).first()
                    if existing_email:
                        if booking_type == BookingType.THIRD_PARTY.value:
                            attendee_name = data.get("full_name")
                            return None, None, f"The attendee ({attendee_name or email_val}) is already registered for this event"
                        return None, None, "You are already registered for this event"

                if ticket_type.capacity > 0:
                    from app.events.inventory import decrement_capacity, ReservationInventoryError
                    try:
                        decrement_capacity(ticket_type.id, 1, event_id=event.id)
                    except ReservationInventoryError as exc:
                        raise SoldOutException(str(exc))

                count = db.session.query(func.count(Registration.id)).filter_by(event_id=event.id).scalar()
                sequence = (count if count else 0) + 1
                registration = Registration(
                    event_id=event.id, user_id=actual_attendee_id, ticket_type_id=ticket_type.id,
                    full_name=data.get("full_name", "").strip(), email=data.get("email", "").strip().lower(),
                    phone=data.get("phone", "").strip(), nationality=data.get("nationality", "").strip(),
                    id_number=data.get("id_number", "").strip(), id_type=data.get("id_type", "national_id"),
                    ticket_type=ticket_type.name, registration_fee=float(ticket_type.price),
                    payment_status="free" if ticket_type.price == 0 else "pending",
                    registered_by=booking_type, 
                    status="confirmed" if ticket_type.price == 0 else "pending_payment",
                    # NEW: Third-party registration tracking
                    booked_by_user_id=user_id,
                    booking_type=booking_type,
                    group_booking_id=group_booking_id,
                    group_index=group_index,
                    group_label=group_label,
                    attendee_user_id=actual_attendee_id if booking_type != BookingType.SELF.value else None
                )
                registration.generate_refs(event.slug, sequence)
                db.session.add(registration)
                db.session.flush()
                qr_code = cls._generate_qr_code(registration.qr_token, registration.registration_ref)
                logger.info(f"User {user_id} registered attendee {actual_attendee_id}: {registration.registration_ref}")
                if SIGNALS_AVAILABLE:
                    try:
                        from flask import current_app
                        from app.events.signal_handlers import event_registered, offer_services_after_registration
                        event_registered.send(current_app._get_current_object(), user_id=actual_attendee_id, event_id=event.id,
                                             registration_id=registration.id, ticket_type=ticket_type.name)
                        offer_services_after_registration.send(current_app._get_current_object(), user_id=actual_attendee_id,
                                                              event_id=event.id, event_slug=event.slug,
                                                              event_name=event.name, event_city=event.city,
                                                              event_start_date=event.start_date.isoformat() if event.start_date else None,
                                                              registration_id=registration.id)
                    except Exception as sig_error:
                        logger.warning(f"Failed to send signals: {sig_error}")
                return cls._registration_to_dict(registration), qr_code, None
        except Exception as e:
            if "sold out" in str(e).lower():
                logger.warning(f"Sold out: {e}")
                return None, None, str(e)
            logger.error(f"Registration failed: {e}", exc_info=True)
            return None, None, "An unexpected error occurred during registration"

    @classmethod
    def validate_discount_code(cls, identifier: str, code: str, ticket_type_id: Optional[int] = None) -> Tuple[Optional[Decimal], Optional[str]]:
        from decimal import Decimal
        event = cls.get_event_model(identifier)
        if not event:
            return None, "Event not found"
        TicketType = cls._get_ticket_type_class()
        ticket_type = None
        if ticket_type_id:
            ticket_type = TicketType.query.filter_by(id=ticket_type_id, event_id=event.id).first()
            if not ticket_type:
                return None, "Invalid ticket type"
        from app.events.models import DiscountCode
        discount = DiscountCode.query.filter_by(event_id=event.id, code=code.strip().upper(), is_active=True).first()
        if not discount:
            return None, "Invalid discount code"
        if not discount.is_valid():
            return None, "Discount code has expired or reached its usage limit"
        if ticket_type:
            ticket_price = Decimal(str(ticket_type.price))
        else:
            ticket_price = Decimal("0.00")
        discount_amount = discount.calculate_discount(ticket_price)
        discount.used_count = (discount.used_count or 0) + 1
        db.session.add(discount)
        logger.info(f"Discount code '{code}' validated for event '{identifier}': {discount_amount}")
        return discount_amount, None

    @classmethod
    def create_participation(cls, user_id: int, identifier: str, role: str = 'attendee',
                             control_mode: str = 'self_managed') -> Tuple[Optional[Dict], Optional[str]]:
        try:
            from app.events.models import Event, EventRegistration, TicketType
            from sqlalchemy import func
            event = Event.query.filter_by(slug=identifier).first()
            if not event:
                return None, "Event not found"
            existing = EventRegistration.query.filter_by(event_id=event.id, user_id=user_id).first()
            if existing:
                return cls._registration_to_dict(existing), "Participation already exists"
            
            # Get or create a default ticket type for the event
            ticket_type = TicketType.query.filter_by(event_id=event.id, is_active=True).first()
            if not ticket_type:
                ticket_type = TicketType(
                    event_id=event.id,
                    name="General",
                    price=0,
                    capacity=0,
                    is_active=True,
                )
                db.session.add(ticket_type)
                db.session.flush()
            
            # Generate sequence number for refs
            count = db.session.query(func.count(EventRegistration.id)).filter_by(event_id=event.id).scalar()
            sequence = (count if count else 0) + 1
            
            registration = EventRegistration(
                event_id=event.id,
                user_id=user_id,
                ticket_type_id=ticket_type.id,
                full_name=getattr(user_id, 'full_name', 'Guest') if hasattr(user_id, 'full_name') else 'Guest',
                email=getattr(user_id, 'email', '') if hasattr(user_id, 'email') else '',
                status='confirmed',
                ticket_type=ticket_type.name,
                registration_fee=float(ticket_type.price),
                payment_status='free' if ticket_type.price == 0 else 'pending',
                registered_by='self',
                booking_type='self',
            )
            registration.generate_refs(event.slug, sequence)
            db.session.add(registration)
            db.session.flush()
            db.session.commit()
            logger.info(f"Participation created: user {user_id} for event {identifier} as {role}")
            return cls._registration_to_dict(registration), None
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error creating participation: {e}")
            return None, str(e)

    @classmethod
    def assign_service_to_attendee(cls, attendee_id: int, identifier: str,
                                   booking_type: str, booking_id: int,
                                   managed_by: Optional[int] = None,
                                   notes: Optional[str] = None) -> Tuple[Optional[Dict], Optional[str]]:
        try:
            from app.events.models import Event, EventAssignment, EventRegistration
            event = Event.query.filter_by(slug=identifier).first()
            if not event:
                return None, "Event not found"
            participation = EventRegistration.query.filter_by(event_id=event.id, user_id=attendee_id).first()
            if not participation:
                return None, "User is not participating in this event"
            assignment = EventAssignment.query.filter_by(event_id=event.id, attendee_id=attendee_id).first()
            if not assignment:
                assignment = EventAssignment(event_id=event.id, attendee_id=attendee_id, managed_by=managed_by, notes=notes)
                db.session.add(assignment)
            if booking_type == 'accommodation':
                assignment.accommodation_booking_id = booking_id
                try:
                    from app.accommodation.models.booking import AccommodationBooking
                    acc_booking = db.session.get(AccommodationBooking, booking_id)
                    if acc_booking:
                        acc_booking.event_id = event.id
                except ImportError:
                    logger.warning("Could not import AccommodationBooking, skipping event_id update")
            elif booking_type == 'transport':
                assignment.transport_booking_id = booking_id
                try:
                    from app.transport.services.coordination_contract import (
                        TransportCoordinationContract,
                        TransportCoordinationContractError,
                    )
                    TransportCoordinationContract.tag_booking_for_event(booking_id, event.id)
                except ImportError:
                    logger.warning("Could not import TransportCoordinationContract, skipping event_id tag")
                except TransportCoordinationContractError as exc:
                    logger.warning("Could not tag transport booking for event: %s", exc)
            elif booking_type == 'meal':
                assignment.meal_booking_id = booking_id
            else:
                return None, f"Invalid booking type: {booking_type}"
            db.session.commit()
            try:
                from app.audit.comprehensive_audit import AuditService
                AuditService.data_change(entity_type="event_assignment", entity_id=str(assignment.id), operation="update",
                                        old_value=None,
                                        new_value={"event_id": event.id, "attendee_id": attendee_id,
                                                  f"{booking_type}_booking_id": booking_id, "managed_by": managed_by},
                                        changed_by=managed_by or attendee_id,
                                        extra_data={"event_slug": identifier, "booking_type": booking_type})
            except ImportError:
                logger.warning("AuditService not available, skipping audit log")
            logger.info(f"Service assigned: {booking_type} booking {booking_id} to attendee {attendee_id} for event {identifier}")
            return cls._assignment_to_dict(assignment), None
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error assigning service to attendee: {e}")
            return None, str(e)

    @classmethod
    def _assignment_to_dict(cls, assignment) -> Dict:
        return {
            "id": assignment.id, "event_id": assignment.event_id, "attendee_id": assignment.attendee_id,
            "accommodation_booking_id": assignment.accommodation_booking_id,
            "transport_booking_id": assignment.transport_booking_id, "meal_booking_id": assignment.meal_booking_id,
            "managed_by": assignment.managed_by, "notes": assignment.notes, "schedule_json": assignment.schedule_json,
            "created_at": assignment.created_at.isoformat() if assignment.created_at else None,
            "updated_at": assignment.updated_at.isoformat() if assignment.updated_at else None,
        }

    @classmethod
    def get_event_participations(cls, identifier: str, role: Optional[str] = None) -> List[Dict]:
        try:
            from app.events.models import Event, EventRegistration
            event = Event.query.filter_by(slug=identifier).first()
            if not event:
                return []
            query = EventRegistration.query.filter_by(event_id=event.id)
            if role:
                query = query.filter_by(role=role)
            registrations = query.order_by(EventRegistration.created_at.desc()).all()
            return [cls._registration_to_dict(reg) for reg in registrations]
        except Exception as e:
            logger.error(f"Error getting event participations: {e}")
            return []

    @classmethod
    def get_event_assignments(cls, identifier: str) -> List[Dict]:
        try:
            from app.events.models import Event, EventAssignment
            event = Event.query.filter_by(slug=identifier).first()
            if not event:
                return []
            assignments = EventAssignment.query.filter_by(event_id=event.id).order_by(EventAssignment.created_at.desc()).all()
            return [cls._assignment_to_dict(assignment) for assignment in assignments]
        except Exception as e:
            logger.error(f"Error getting event assignments: {e}")
            return []

    @classmethod
    def get_attendee_assignments(cls, user_id: int) -> List[Dict]:
        try:
            from app.events.models import EventAssignment
            assignments = EventAssignment.query.filter_by(attendee_id=user_id).order_by(EventAssignment.created_at.desc()).all()
            return [cls._assignment_to_dict(assignment) for assignment in assignments]
        except Exception as e:
            logger.error(f"Error getting attendee assignments: {e}")
            return []

    @classmethod
    def cancel_registration(cls, registration_ref: str, user_id: int) -> Tuple[bool, Optional[str]]:
        from datetime import date
        Registration = cls._get_registration_class()
        TicketType = cls._get_ticket_type_class()
        registration = Registration.query.filter_by(registration_ref=registration_ref).first()
        if not registration:
            return False, "Registration not found"
        if registration.user_id != user_id:
            return False, "Unauthorized"
        if registration.status == "cancelled":
            return False, "Already cancelled"
        if registration.status == "checked_in":
            return False, "Cannot cancel a checked-in registration"
        event = cls.get_event_model_by_id(registration.event_id)
        if event and event.start_date and event.start_date < date.today():
            return False, "Cannot cancel past events"
        registration.status = "cancelled"
        if registration.ticket_type_id:
            ticket_type = db.session.get(TicketType, registration.ticket_type_id)
            if ticket_type and ticket_type.capacity and ticket_type.capacity > 0:
                from app.events.inventory import increment_capacity
                increment_capacity(ticket_type.id, 1)
        db.session.commit()
        cls.invalidate_registration_availability(event)
        logger.info(f"Registration {registration_ref} cancelled by user {user_id}")
        return True, None

    @classmethod
    def build_event_context_json(cls, event_slug: str, user_id: Optional[int] = None,
                                today: Optional[date] = None) -> Dict[str, Any]:
        event = cls.get_event_model(event_slug)
        if not event:
            return {'event_found': False, 'event_slug': event_slug}
        calculation_now = (
            datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
            if today else datetime.now(timezone.utc)
        )
        availability = cls.get_registration_availability(
            event, now=calculation_now, use_cache=today is None
        )
        Registration = cls._get_registration_class()
        user_registered = False
        user_registration_ref = None
        if user_id:
            user_reg = Registration.query.filter_by(event_id=event.id, user_id=user_id).first()
            if user_reg and user_reg.status != 'cancelled':
                user_registered = True
                user_registration_ref = user_reg.registration_ref
        is_free_event = True
        min_price = 0
        for ticket in availability['ticket_types']:
            price = ticket['price']
            if price > 0:
                is_free_event = False
                if min_price == 0 or price < min_price:
                    min_price = price
        return {
            'event_found': True, 'event_slug': event.slug, 'event_name': event.name,
            'event_description': event.description or '', 'event_category': event.category,
            'event_city': event.city, 'event_country': event.country, 'event_venue': event.venue or '',
            'event_start_date': event.start_date.isoformat() if event.start_date else None,
            'event_end_date': event.end_date.isoformat() if event.end_date else None,
            'event_currency': event.currency, 'event_status': event.status if event.status else None,
            'event_featured': event.featured, 'event_metadata': event.event_metadata or {},
            'contact_email': event.contact_email, 'contact_phone': event.contact_phone, 'website': event.website,
            'max_capacity': event.max_capacity or 0,
            'total_registrations': availability['total_registrations'],
            'remaining_capacity': availability['remaining_capacity'],
            'is_sold_out': availability['is_sold_out'],
            'user_registered': user_registered, 'user_registration_ref': user_registration_ref,
            'event_is_expired': availability['state'] == RegistrationAvailability.EXPIRED.value,
            'registration_availability': availability['state'],
            'registration_reason': availability['reason'],
            'registration_message': availability['message'],
            'event_phase': availability['event_phase'],
            'registration_opens_at': availability['opens_at'],
            'registration_closes_at': availability['closes_at'],
            'can_register': availability['state'] == RegistrationAvailability.OPEN.value,
            'ticket_types': availability['ticket_types'],
            'is_free_event': is_free_event, 'min_price': min_price,
        }

    @classmethod
    def build_event_context(cls, event_slug: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        from types import SimpleNamespace
        context = cls.build_event_context_json(event_slug, user_id)
        if not context.get('event_found'):
            return context
        context['event'] = SimpleNamespace(
            name=context['event_name'], description=context['event_description'], slug=context['event_slug'],
            city=context['event_city'], country=context['event_country'], venue=context['event_venue'],
            start_date=context['event_start_date'], end_date=context['event_end_date'],
            currency=context['event_currency'], status=context['event_status'], featured=context['event_featured'],
            website=context['website'], contact_email=context['contact_email'], contact_phone=context['contact_phone'],
            metadata=context['event_metadata'], max_capacity=context['max_capacity'], ticket_types=context['ticket_types'],
            registration_opens_at=context['registration_opens_at'],
            registration_closes_at=context['registration_closes_at'],
        )
        return context

    @classmethod
    def get_admin_dashboard_data(cls) -> Dict:
        try:
            Event = cls._get_event_model_class()
            Registration = cls._get_registration_class()
            total_events = Event.query.filter_by(is_deleted=False).count()
            published_events = Event.query.filter_by(status='published', is_deleted=False).count()
            pending_events = Event.query.filter_by(status='pending_approval', is_deleted=False).count()
            rejected_events = Event.query.filter_by(status='rejected', is_deleted=False).count()
            active_events = Event.query.filter_by(status='active', is_deleted=False).count()
            suspended_events = Event.query.filter_by(status='suspended', is_deleted=False).count()
            total_registrations = Registration.query.count()
            checked_in_registrations = Registration.query.filter_by(status='checked_in').count()
            return {
                'total_events': total_events, 'published_events': published_events,
                'pending_events': pending_events, 'rejected_events': rejected_events,
                'active_events': active_events, 'suspended_events': suspended_events,
                'total_registrations': total_registrations, 'checked_in_registrations': checked_in_registrations
            }
        except Exception as e:
            logger.error(f"Error in get_admin_dashboard_data: {e}", exc_info=True)
            return {
                'total_events': 0, 'published_events': 0, 'pending_events': 0,
                'rejected_events': 0, 'active_events': 0, 'suspended_events': 0,
                'total_registrations': 0, 'checked_in_registrations': 0
            }
