"""Bearer-native event discovery, free registration and ticket history.

Event publication, registration windows, ticket inventory, attendee records
and QR access-pass generation remain Events-owned. Free tickets are registered
directly in Events. Paid attendee purchases are orchestrated by
EventMarketplaceCheckoutService and collected only through Wallet marketplace
invoices; this service never accepts or processes a payment PIN.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import or_

from flask import current_app
from app.extensions import db


class NativeEventError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class NativeEventService:
    TICKET_TOKEN_MAX_AGE_SECONDS = 900

    @staticmethod
    def _serializer():
        secret = current_app.secret_key
        if not secret:
            raise NativeEventError("events_unavailable", "AFCON360 cannot securely prepare tickets right now.", 503)
        return URLSafeTimedSerializer(secret, salt="afcon360-native-event-ticket-v1")

    @classmethod
    def _get_public_event(cls, public_id):
        from app.events.models import Event
        from app.events.constants import EventStatus

        event = Event.query.filter_by(
            public_id=str(public_id),
            status=EventStatus.PUBLISHED.value,
            is_deleted=False,
        ).first()
        if event is None:
            raise NativeEventError("event_not_found", "This event is not available for public discovery.", 404)
        return event

    @staticmethod
    def _event_summary(event):
        return {
            "public_id": str(event.public_id),
            "slug": event.slug,
            "name": event.name,
            "description": event.description or "",
            "category": event.category,
            "city": event.city,
            "country": event.country,
            "venue": event.venue,
            "start_date": event.start_date.isoformat() if event.start_date else None,
            "end_date": event.end_date.isoformat() if event.end_date else None,
            "currency": str(event.currency or "USD").upper(),
            "featured": bool(event.featured),
            "registration_required": bool(event.registration_required),
            "registration_fee": str(event.registration_fee or Decimal("0")),
            "website": event.website,
        }

    @staticmethod
    def _ticket_token(event, ticket):
        return NativeEventService._serializer().dumps({
            "event_public_id": str(event.public_id),
            "ticket_type_id": int(ticket.id),
            "event_status": str(event.status),
        })

    @classmethod
    def _ticket_types(cls, event):
        from app.events.services import EventService

        availability = EventService.get_registration_availability(event, use_cache=False)
        availability_by_id = {
            int(item["id"]): item
            for item in availability.get("ticket_types", [])
        }
        now = datetime.now(timezone.utc)
        result = []
        for ticket in (event.ticket_types or []):
            if not ticket.is_active:
                continue
            gate = availability_by_id.get(int(ticket.id), {})
            # The atomic inventory service reserves seats by decrementing this
            # database counter; use it rather than a registration-count estimate,
            # which does not include active ticket holds.
            remaining = ticket.available_seats if ticket.capacity and ticket.capacity > 0 else None
            if ticket.capacity and ticket.capacity > 0 and remaining is None:
                ticket._sync_available_seats()
                remaining = ticket.available_seats
            opens_at = ticket.available_from
            closes_at = ticket.available_until
            if opens_at and opens_at.tzinfo is None:
                opens_at = opens_at.replace(tzinfo=timezone.utc)
            if closes_at and closes_at.tzinfo is None:
                closes_at = closes_at.replace(tzinfo=timezone.utc)
            window_open = (not opens_at or now >= opens_at) and (not closes_at or now < closes_at)
            available = (
                availability.get("state") == "open"
                and window_open
                and (remaining is None or int(remaining or 0) > 0)
                and bool(gate.get("is_available_now", True))
            )
            result.append({
                "ticket_token": cls._ticket_token(event, ticket),
                "name": ticket.name,
                "description": ticket.description or "",
                "price": str(ticket.price or Decimal("0")),
                "currency": str(event.currency or "USD").upper(),
                "capacity_limited": bool(ticket.capacity and ticket.capacity > 0),
                "remaining": int(remaining) if remaining is not None else None,
                "available_from": opens_at.isoformat() if opens_at else None,
                "available_until": closes_at.isoformat() if closes_at else None,
                "is_available_now": available,
            })
        return result

    @classmethod
    def list_events(cls, *, query=None, city=None, country=None, category=None, limit=20, offset=0):
        from app.events.models import Event
        from app.events.constants import EventStatus

        limit = max(1, min(int(limit or 20), 50))
        offset = max(0, int(offset or 0))
        q = Event.query.filter(
            Event.status == EventStatus.PUBLISHED.value,
            Event.is_deleted.is_(False),
        )
        if query:
            term = f"%{str(query).strip()[:100]}%"
            q = q.filter(or_(
                Event.name.ilike(term),
                Event.description.ilike(term),
                Event.city.ilike(term),
                Event.venue.ilike(term),
            ))
        if city:
            q = q.filter(Event.city.ilike(f"%{str(city).strip()[:100]}%"))
        if country:
            q = q.filter(Event.country.ilike(f"%{str(country).strip()[:100]}%"))
        if category:
            q = q.filter(Event.category.ilike(f"%{str(category).strip()[:50]}%"))
        q = q.order_by(Event.start_date.asc().nullslast(), Event.created_at.desc(), Event.id.desc())
        items = q.offset(offset).limit(limit + 1).all()
        has_more = len(items) > limit
        items = items[:limit]
        return {
            "items": [cls._event_summary(item) for item in items],
            "limit": limit,
            "offset": offset,
            "has_more": has_more,
        }

    @classmethod
    def get_event(cls, public_id):
        event = cls._get_public_event(public_id)
        data = cls._event_summary(event)
        data["ticket_availability"] = cls._ticket_types(event)
        from app.events.services import EventService
        snapshot = EventService.get_registration_availability(event, use_cache=False)
        data["registration"] = {
            "state": snapshot.get("state"),
            "message": snapshot.get("message"),
            "opens_at": snapshot.get("opens_at"),
            "closes_at": snapshot.get("closes_at"),
            "remaining_capacity": snapshot.get("remaining_capacity"),
        }
        return data

    @classmethod
    def _load_ticket_token(cls, event, token):
        try:
            data = cls._serializer().loads(
                str(token or ""),
                max_age=cls.TICKET_TOKEN_MAX_AGE_SECONDS,
            )
        except SignatureExpired as exc:
            raise NativeEventError("ticket_selection_expired", "The ticket selection expired. Reload the event and try again.", 409) from exc
        except BadSignature as exc:
            raise NativeEventError("ticket_selection_invalid", "This ticket selection is invalid.", 400) from exc
        if data.get("event_public_id") != str(event.public_id):
            raise NativeEventError("ticket_selection_event_mismatch", "This ticket selection belongs to another event.", 403)
        from app.events.models import TicketType
        ticket = TicketType.query.filter_by(
            id=data.get("ticket_type_id"),
            event_id=event.id,
            is_active=True,
        ).first()
        if ticket is None:
            raise NativeEventError("ticket_type_unavailable", "This ticket type is no longer available.", 409)
        return ticket

    @classmethod
    def register_free_ticket(
        cls,
        user,
        *,
        event_public_id,
        ticket_token,
        group_attendees=None,
        group_booking_id=None,
        group_label=None,
        include_booker=None,
    ):
        """Create a free Events entitlement without invoking any payment service."""
        import uuid
        from app.events.models import Event, EventRegistration
        from app.events.constants import EventStatus, BookingType, MAX_INLINE_GROUP_SIZE
        from app.events.inventory import decrement_capacity, ReservationInventoryError
        from app.events.services import EventService
        from app.profile.services.canonical_identity import get_canonical_identity
        from app.events.attendee_accounts import find_or_create_attendee_user

        event = cls._get_public_event(event_public_id)
        ticket = cls._load_ticket_token(event, ticket_token)
        gate_error = EventService._registration_gate_error(event, ticket.id)
        if gate_error:
            raise NativeEventError("registration_closed", gate_error, 409)
        price = Decimal(str(ticket.price or "0"))
        if price > Decimal("0"):
            raise NativeEventError(
                "paid_ticket_checkout_unavailable",
                "This ticket requires payment. Create a Wallet invoice through the paid-ticket purchase endpoint; no debit was attempted.",
                409,
            )
        if include_booker is not None and not isinstance(include_booker, bool):
            raise NativeEventError("invalid_booker_attendance", "Booker attendance must be a boolean.", 400)

        guest_inputs = group_attendees or []
        if not isinstance(guest_inputs, list):
            raise NativeEventError("invalid_group_attendees", "Group attendees must be supplied as a list.", 400)
        if len(guest_inputs) > MAX_INLINE_GROUP_SIZE:
            raise NativeEventError(
                "invalid_group_attendees",
                f"A booking can include up to {MAX_INLINE_GROUP_SIZE} guest attendees.",
                400,
            )

        try:
            identity = get_canonical_identity(user)
        except Exception:
            identity = None
        def valid_email(value):
            value = str(value or "").strip().lower()
            if not value or len(value) > 255 or any(character.isspace() for character in value):
                return False
            local_part, separator, domain = value.partition("@")
            return bool(
                separator and local_part and domain and
                "@" not in domain and "." in domain and
                not domain.startswith(".") and not domain.endswith(".")
            )
        booker_email = str(getattr(identity, "email", None) or getattr(user, "email", "") or "").strip().lower()
        booker_name = str(
            getattr(identity, "full_name", None)
            or getattr(user, "username", None)
            or booker_email
        ).strip()
        if not valid_email(booker_email):
            raise NativeEventError("booker_identity_unavailable", "Your account email must be verified before registering.", 409)
        if not booker_name or len(booker_name) > 255:
            raise NativeEventError("booker_identity_unavailable", "Your attendee name could not be verified.", 409)

        normalized_guests = []
        seen_emails = {booker_email}
        for index, attendee in enumerate(guest_inputs, start=1):
            if not isinstance(attendee, dict):
                raise NativeEventError("invalid_group_attendee", f"Attendee {index} is invalid.", 400)
            name = str(attendee.get("name") or attendee.get("full_name") or "").strip()
            email = str(attendee.get("email") or "").strip().lower()
            phone = str(attendee.get("phone") or "").strip()
            nationality = str(attendee.get("nationality") or "").strip()
            id_type = str(attendee.get("id_type") or "").strip().lower()
            id_number = str(attendee.get("id_number") or "").strip()
            if not name or len(name) > 255 or not email:
                raise NativeEventError("group_attendee_details_required", f"Attendee {index} must include a name and email address.", 400)
            if not valid_email(email):
                raise NativeEventError("group_attendee_email_invalid", f"Attendee {index} email address is invalid.", 400)
            if len(email) > 255 or len(phone) > 50 or len(nationality) > 64 or len(id_type) > 30 or len(id_number) > 100:
                raise NativeEventError("group_attendee_details_invalid", f"Attendee {index} details exceed the allowed length.", 400)
            if id_type and id_type not in {"passport", "national_id", "drivers_license"}:
                raise NativeEventError("group_attendee_id_type_invalid", f"Attendee {index} identification type is not supported.", 400)
            if bool(id_type) != bool(id_number):
                raise NativeEventError("group_attendee_identity_incomplete", f"Attendee {index} must provide both identification type and number.", 400)
            if email in seen_emails:
                raise NativeEventError("duplicate_group_attendee", "Each attendee must use a different email address; the booker is already known.", 409)
            seen_emails.add(email)
            normalized_guests.append({
                "name": name,
                "email": email,
                "phone": phone,
                "nationality": nationality,
                "id_type": id_type or None,
                "id_number": id_number or None,
            })

        if not guest_inputs and group_booking_id:
            raise NativeEventError("group_attendees_required", "Add at least one guest or use the single-ticket registration flow.", 400)

        normalized_group_id = None
        if guest_inputs:
            try:
                normalized_group_id = str(uuid.UUID(str(group_booking_id or "")))
            except (TypeError, ValueError, AttributeError) as exc:
                raise NativeEventError("group_booking_id_required", "A valid group booking reference is required.", 400) from exc

        normalized_group_label = str(group_label or "").strip()[:100] or None

        try:
            # Serialise free group registrations on the event row so a retry
            # with the same idempotency key cannot duplicate any attendee.
            locked_event = Event.query.filter_by(
                id=int(event.id),
                status=EventStatus.PUBLISHED.value,
                is_deleted=False,
            ).with_for_update().first()
            if locked_event is None:
                raise NativeEventError("event_unavailable", "This event is no longer accepting registrations.", 409)
            event = locked_event
            from app.events.models import TicketType
            locked_ticket = TicketType.query.filter_by(
                id=int(ticket.id),
                event_id=int(event.id),
                is_active=True,
            ).with_for_update().first()
            if locked_ticket is None or Decimal(str(locked_ticket.price or "0")) > Decimal("0"):
                raise NativeEventError("ticket_type_unavailable", "The selected free ticket is no longer available.", 409)
            ticket = locked_ticket
            gate_error = EventService._registration_gate_error(event, ticket.id)
            if gate_error:
                raise NativeEventError("registration_closed", gate_error, 409)

            if normalized_group_id:
                existing_group = EventRegistration.query.filter_by(
                    event_id=event.id,
                    booked_by_user_id=int(user.id),
                    group_booking_id=normalized_group_id,
                ).order_by(EventRegistration.group_index.asc()).all()
                if existing_group:
                    existing_booker = any(
                        row.group_index == 0 and row.user_id == int(user.id)
                        for row in existing_group
                    )
                    existing_guests = [
                        (str(row.full_name or "").strip().casefold(), str(row.email or "").strip().lower(),
                         str(row.phone or "").strip(), str(row.nationality or "").strip(),
                         str(row.id_type or "").strip().lower(), str(row.id_number or "").strip())
                        for row in existing_group if row.group_index not in (None, 0)
                    ]
                    expected_guests = [
                        (row["name"].casefold(), row["email"], row["phone"], row["nationality"],
                         str(row["id_type"] or "").lower(), str(row["id_number"] or ""))
                        for row in normalized_guests
                    ]
                    expected_booker = (
                        existing_booker if include_booker is None else include_booker
                    )
                    if (
                        existing_booker == expected_booker
                        and existing_guests == expected_guests
                        and len(existing_group) == len(normalized_guests) + (1 if existing_booker else 0)
                        and all(
                            row.ticket_type_id == int(ticket.id)
                            and row.status == "confirmed"
                            and row.payment_status == "free"
                            for row in existing_group
                        )
                    ):
                        return {
                            "group_booking_id": normalized_group_id,
                            "registrations": [cls._serialize_registration(row, int(user.id)) for row in existing_group],
                            "booker_registered": existing_booker,
                            "already_processed": True,
                        }
                    raise NativeEventError(
                        "group_booking_key_conflict",
                        "This group reference was already used for different attendee details.",
                        409,
                    )

            existing_primary = EventRegistration.query.filter_by(
                event_id=event.id,
                user_id=int(user.id),
            ).first()
            create_booker = (
                existing_primary is None
                if include_booker is None
                else include_booker
            )
            if create_booker and existing_primary is not None:
                raise NativeEventError("booker_already_registered", "You already have a ticket for this event.", 409)
            if existing_primary is not None and not normalized_guests:
                raise NativeEventError("already_registered", "You already have a ticket for this event.", 409)
            if not create_booker and not normalized_guests:
                raise NativeEventError("attendees_required", "Add at least one guest attendee.", 400)

            attendees_to_create = []
            for attendee_email in [booker_email if create_booker else None] + [row["email"] for row in normalized_guests]:
                if not attendee_email:
                    continue
                existing_email = EventRegistration.query.filter_by(
                    event_id=event.id,
                    email=attendee_email,
                ).first()
                if existing_email is not None:
                    raise NativeEventError(
                        "attendee_already_registered",
                        "An attendee using this email address is already registered for this event.",
                        409,
                    )
            if create_booker:
                attendees_to_create.append({
                    "user_id": int(user.id),
                    "name": booker_name,
                    "email": booker_email,
                    "phone": str(getattr(identity, "phone", None) or getattr(user, "phone", None) or "").strip(),
                    "nationality": str(getattr(identity, "nationality", None) or "").strip(),
                    "id_type": None,
                    "id_number": None,
                    "booking_type": BookingType.SELF.value if len(normalized_guests) == 0 else BookingType.GROUP.value,
                })

            for attendee in normalized_guests:
                existing_email = EventRegistration.query.filter_by(
                    event_id=event.id,
                    email=attendee["email"],
                ).first()
                if existing_email:
                    raise NativeEventError("attendee_already_registered", f"{attendee['name']} is already registered.", 409)
                attendee_user_id, lookup_error = find_or_create_attendee_user(
                    email=attendee["email"],
                    name=attendee["name"],
                    phone=attendee["phone"] or None,
                    create_guest_account=False,
                )
                if lookup_error:
                    raise NativeEventError("attendee_account_lookup_failed", "An attendee account could not be verified.", 503)
                attendees_to_create.append({
                    **attendee,
                    "user_id": attendee_user_id,
                    "booking_type": BookingType.THIRD_PARTY.value,
                })

            if len(attendees_to_create) > MAX_INLINE_GROUP_SIZE:
                raise NativeEventError("group_too_large", f"A booking can include up to {MAX_INLINE_GROUP_SIZE} total attendees.", 400)

            from app.events.inventory import decrement_capacity, ReservationInventoryError
            try:
                decrement_capacity(int(ticket.id), len(attendees_to_create), event_id=int(event.id))
            except ReservationInventoryError as exc:
                raise NativeEventError("ticket_capacity_unavailable", str(exc), 409) from exc

            registrations = []
            for index, attendee in enumerate(attendees_to_create):
                booking_type = attendee["booking_type"]
                row = EventRegistration(
                    event_id=int(event.id),
                    ticket_type_id=int(ticket.id),
                    user_id=attendee["user_id"],
                    full_name=attendee["name"],
                    email=attendee["email"],
                    phone=attendee["phone"] or None,
                    nationality=attendee["nationality"] or None,
                    id_type=attendee["id_type"],
                    id_number=attendee["id_number"],
                    ticket_type=ticket.name,
                    registration_ref="TMP-" + uuid.uuid4().hex,
                    ticket_number="TMP-" + uuid.uuid4().hex,
                    qr_token="TMP-" + uuid.uuid4().hex,
                    registration_fee=Decimal("0"),
                    payment_status="free",
                    status="confirmed",
                    registered_by=booking_type,
                    booked_by_user_id=int(user.id),
                    booking_type=booking_type,
                    group_booking_id=normalized_group_id,
                    group_label=normalized_group_label,
                    attendee_user_id=attendee["user_id"] if booking_type != BookingType.SELF.value else None,
                    group_index=(index + (0 if create_booker else 1)) if normalized_group_id else None,
                )
                db.session.add(row)
                registrations.append(row)

            db.session.flush()
            for row in registrations:
                if not row.seq_number:
                    raise NativeEventError("ticket_reference_unavailable", "A ticket reference could not be generated.", 503)
                row.generate_refs(event.slug)
            db.session.commit()
            try:
                EventService.invalidate_registration_availability(event)
            except Exception:
                current_app.logger.warning(
                    "Could not invalidate availability after native free registration",
                    exc_info=True,
                )
            if normalized_group_id:
                return {
                    "group_booking_id": normalized_group_id,
                    "registrations": [cls._serialize_registration(row, int(user.id)) for row in registrations],
                    "booker_registered": create_booker,
                    "already_processed": False,
                }
            return cls._serialize_registration(registrations[0], int(user.id))
        except NativeEventError:
            db.session.rollback()
            raise
        except Exception as exc:
            db.session.rollback()
            current_app.logger.exception("Native free Event group registration failed for user %s", getattr(user, "public_id", "unknown"))
            raise NativeEventError(
                "event_registration_unavailable",
                "AFCON360 could not complete this free registration. Check your ticket history before retrying.",
                503,
            ) from exc

    @staticmethod
    def _serialize_registration(registration, viewer_user_id=None):
        from app.events.services import EventService

        event = db.session.get(EventService._get_event_model_class(), registration.event_id)
        status = str(registration.status or "").lower()
        payment_status = str(registration.payment_status or "").lower()
        can_cancel = (
            viewer_user_id is not None
            and registration.user_id == int(viewer_user_id)
            and status == "confirmed"
            and payment_status == "free"
        )
        cancellation_message = None
        if status != "confirmed":
            can_cancel = False
            cancellation_message = (
                "This registration has already been cancelled."
                if status == "cancelled"
                else "This ticket is no longer eligible for cancellation."
            )
        elif payment_status != "free":
            can_cancel = False
            cancellation_message = "Paid-ticket cancellation is unavailable until its refund workflow is approved."
        elif event and event.start_date:
            try:
                if event.start_date < event.local_today():
                    can_cancel = False
                    cancellation_message = "This event has already started."
            except Exception:
                can_cancel = False
                cancellation_message = "Cancellation eligibility cannot be verified right now."

        summary = NativeEventService._event_summary(event) if event else {}
        return {
            "registration_reference": registration.registration_ref,
            "ticket_number": registration.ticket_number,
            "is_booker": bool(
                viewer_user_id is not None
                and registration.booked_by_user_id is not None
                and int(registration.booked_by_user_id) == int(viewer_user_id)
                and registration.user_id is not None
                and int(registration.user_id) == int(viewer_user_id)
            ),
            "purchase_reference": (
                str(registration.group_booking_id)
                if viewer_user_id is not None
                and registration.booked_by_user_id == int(viewer_user_id)
                and str(registration.group_booking_id or "").startswith("EVP-")
                else None
            ),
            "event_phase": NativeEventService._event_phase(event),
            "event": {
                "public_id": str(event.public_id) if event else None,
                "name": event.name if event else None,
                "city": event.city if event else None,
                "country": event.country if event else None,
                "start_date": event.start_date.isoformat() if event and event.start_date else None,
                "end_date": event.end_date.isoformat() if event and event.end_date else None,
                "timezone_name": event.timezone_name if event else None,
                "image_url": summary.get("image_url") if event else None,
            },
            "ticket_type": registration.ticket_type,
            "attendee_name": registration.full_name,
            "status": registration.status,
            "payment_status": registration.payment_status,
            "amount": str(registration.registration_fee or Decimal("0")),
            "currency": str(event.currency if event else "USD").upper(),
            "created_at": registration.created_at.isoformat() if registration.created_at else None,
            "can_cancel": can_cancel,
            "cancellation_message": cancellation_message,
            "refund_status": "not_applicable" if payment_status == "free" else "not_started",
        }

    @classmethod
    def list_registrations(cls, user, *, limit=20, offset=0):
        from app.events.models import EventRegistration
        limit = max(1, min(int(limit or 20), 50))
        offset = max(0, int(offset or 0))
        q = EventRegistration.query.filter(or_(
            EventRegistration.user_id == int(user.id),
            EventRegistration.booked_by_user_id == int(user.id),
            EventRegistration.attendee_user_id == int(user.id),
        ))
        rows = q.order_by(EventRegistration.created_at.desc()).offset(offset).limit(limit + 1).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        return {
            "items": [cls._serialize_registration(item, int(user.id)) for item in rows],
            "limit": limit,
            "offset": offset,
            "has_more": has_more,
        }

    @classmethod
    def get_registration(cls, user, registration_reference):
        from app.events.models import EventRegistration
        registration = EventRegistration.query.filter_by(
            registration_ref=str(registration_reference),
        ).filter(or_(
            EventRegistration.user_id == int(user.id),
            EventRegistration.booked_by_user_id == int(user.id),
            EventRegistration.attendee_user_id == int(user.id),
        )).first()
        if registration is None:
            raise NativeEventError("registration_not_found", "Ticket registration not found.", 404)
        return cls._serialize_registration(registration, int(user.id))
