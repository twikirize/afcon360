"""Bearer-native event discovery and free-ticket registration.

Event publication, registration windows, ticket inventory, registration
records and QR generation remain owned by the existing events domain.
Paid ticket checkout is intentionally gated until the event payment flow has
an approved PIN-authorized, balanced settlement contract.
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
        metadata = event.event_metadata if isinstance(event.event_metadata, dict) else {}
        image_url = next(
            (
                str(metadata.get(key)).strip()
                for key in ("flyer_url", "flyer", "poster_url", "banner_image", "cover_image", "image_url")
                if isinstance(metadata.get(key), str)
                and str(metadata.get(key)).strip().startswith(("https://", "http://"))
            ),
            None,
        )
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
            "timezone_name": event.timezone_name,
            "image_url": image_url,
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
            raise NativeEventError(
                "ticket_selection_expired",
                "The ticket selection expired. Reload the event and try again.",
                409,
            ) from exc
        except BadSignature as exc:
            raise NativeEventError(
                "ticket_selection_invalid",
                "This ticket selection is invalid.",
                400,
            ) from exc
        if data.get("event_public_id") != str(event.public_id):
            raise NativeEventError(
                "ticket_selection_event_mismatch",
                "This ticket selection belongs to another event.",
                403,
            )
        from app.events.models import TicketType
        ticket = TicketType.query.filter_by(
            id=data.get("ticket_type_id"),
            event_id=event.id,
            is_active=True,
        ).first()
        if ticket is None:
            raise NativeEventError(
                "ticket_type_unavailable",
                "This ticket type is no longer available.",
                409,
            )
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
        event = cls._get_public_event(event_public_id)
        ticket = cls._load_ticket_token(event, ticket_token)

        from app.events.services import EventService
        gate_error = EventService._registration_gate_error(event, ticket.id)
        if gate_error:
            raise NativeEventError("registration_closed", gate_error, 409)

        price = Decimal(str(ticket.price or "0"))
        if price > Decimal("0"):
            raise NativeEventError(
                "paid_ticket_checkout_unavailable",
                "This ticket requires payment. Paid checkout is unavailable until Wallet-owned invoice authorization and settlement are enabled; no Wallet debit was attempted.",
                409,
            )

        from app.events.payment_service import EventPaymentService
        from app.events.models import EventRegistration

        # The inline group path mirrors the PWA attendee form, but is limited
        # to free tickets. The authenticated User is always the booker and the
        # primary attendee; client-supplied user IDs are never accepted.
        from app.events.constants import MAX_INLINE_GROUP_SIZE

        attendees = group_attendees or []
        normalized_attendees = []
        group_id = None
        normalized_group_label = None
        max_group_attendees = max(1, int(MAX_INLINE_GROUP_SIZE))
        if include_booker is not None and not isinstance(include_booker, bool):
            raise NativeEventError(
                "invalid_booker_attendance",
                "Booker attendance must be a boolean when supplied.",
                400,
            )
        if attendees:
            if not isinstance(attendees, list) or len(attendees) > max_group_attendees:
                raise NativeEventError(
                    "invalid_group_attendees",
                    f"A booking can include up to {max_group_attendees} guest attendees.",
                    400,
                )
            try:
                import uuid
                group_id = str(uuid.UUID(str(group_booking_id or "")))
            except (TypeError, ValueError, AttributeError):
                raise NativeEventError(
                    "group_booking_id_required",
                    "A valid group booking reference is required.",
                    400,
                )

            if group_label is not None:
                normalized_group_label = str(group_label).strip()[:100] or None

            owner_emails = {
                str(getattr(user, "email", "") or "").strip().lower()
            }
            try:
                from app.profile.services.canonical_identity import get_canonical_identity
                owner_identity = get_canonical_identity(user)
                owner_emails.add(str(getattr(owner_identity, "email", "") or "").strip().lower())
            except Exception:
                # The account email remains a secondary duplicate guard if
                # optional canonical profile fields are temporarily unavailable.
                pass
            owner_emails.discard("")

            seen_emails = set()
            for index, attendee in enumerate(attendees, start=1):
                if not isinstance(attendee, dict):
                    raise NativeEventError(
                        "invalid_group_attendee",
                        f"Attendee {index} is not valid.",
                        400,
                    )
                name = str(attendee.get("name") or attendee.get("full_name") or "").strip()
                email = str(attendee.get("email") or "").strip().lower()
                phone = str(attendee.get("phone") or "").strip()
                nationality = str(attendee.get("nationality") or "").strip()
                id_type = str(attendee.get("id_type") or "").strip().lower()
                id_number = str(attendee.get("id_number") or "").strip()

                if not name or not email:
                    raise NativeEventError(
                        "group_attendee_details_required",
                        f"Attendee {index} must include a name and email address.",
                        400,
                    )
                if (
                    len(name) > 255 or len(email) > 255 or len(phone) > 50
                    or len(nationality) > 64 or len(id_type) > 30 or len(id_number) > 100
                ):
                    raise NativeEventError(
                        "group_attendee_details_invalid",
                        f"Attendee {index} details exceed the allowed length.",
                        400,
                    )

                # Validate the basic address structure without a backtracking
                # regex over user-controlled input.
                local_part, separator, domain = email.partition("@")
                if (
                    not separator
                    or not local_part
                    or not domain
                    or "@" in domain
                    or any(character.isspace() for character in email)
                    or "." not in domain
                    or domain.startswith(".")
                    or domain.endswith(".")
                ):
                    raise NativeEventError(
                        "group_attendee_email_invalid",
                        f"Attendee {index} email address is not valid.",
                        400,
                    )
                if id_type and id_type not in {"passport", "national_id", "drivers_license"}:
                    raise NativeEventError(
                        "group_attendee_id_type_invalid",
                        f"Attendee {index} identification type is not supported.",
                        400,
                    )
                if email in owner_emails:
                    raise NativeEventError(
                        "group_attendee_is_booker",
                        "Use a different email address for each additional attendee; your own account is already included in the group.",
                        409,
                    )
                if email in seen_emails:
                    raise NativeEventError(
                        "duplicate_group_attendee",
                        "Each attendee in a group must use a different email address.",
                        409,
                    )
                seen_emails.add(email)
                normalized_attendees.append({
                    "name": name,
                    "email": email,
                    "phone": phone,
                    "nationality": nationality,
                    "id_type": id_type or None,
                    "id_number": id_number or None,
                    "group_index": index,
                })
        elif group_booking_id:
            raise NativeEventError(
                "group_attendees_required",
                "Add at least one additional attendee for a group booking.",
                400,
            )

        if normalized_attendees:
            # Serialise free group submissions for this event while checking
            # and creating the group. The event row exists even when no row
            # yet exists for a new group UUID, so locking it closes the
            # concurrent same-key "both saw no registrations" race without a
            # new schema object or weakening the existing inventory locks.
            from app.events.models import Event
            from app.events.constants import EventStatus

            locked_event = Event.query.filter_by(
                id=int(event.id),
                status=EventStatus.PUBLISHED.value,
                is_deleted=False,
            ).with_for_update().first()
            if locked_event is None:
                raise NativeEventError(
                    "event_unavailable",
                    "This event is no longer accepting registrations.",
                    409,
                )
            event = locked_event

            # Make a repeated request with the same group key idempotent. It
            # may return only the exact group already created by this booker;
            # conflicting reuse must not silently mix attendees or ticket types.
            existing_group = EventRegistration.query.filter_by(
                event_id=event.id,
                booked_by_user_id=int(user.id),
                group_booking_id=group_id,
            ).order_by(EventRegistration.group_index.asc()).all()
            if existing_group:
                booker_in_group = any(
                    row.group_index == 0 and row.user_id == int(user.id)
                    for row in existing_group
                )
                existing_guests = {
                    (
                        str(row.full_name or "").strip().casefold(),
                        str(row.email or "").strip().lower(),
                        str(getattr(row, "phone", None) or "").strip(),
                        str(getattr(row, "nationality", None) or "").strip(),
                        str(getattr(row, "id_type", None) or "").strip().lower(),
                        str(getattr(row, "id_number", None) or "").strip(),
                    )
                    for row in existing_group
                    if row.group_index not in (None, 0)
                }
                expected_guests = {
                    (
                        row["name"].casefold(),
                        row["email"],
                        str(row.get("phone") or "").strip(),
                        str(row.get("nationality") or "").strip(),
                        str(row.get("id_type") or "").strip().lower(),
                        str(row.get("id_number") or "").strip(),
                    )
                    for row in normalized_attendees
                }
                expected_count = len(normalized_attendees) + (1 if booker_in_group else 0)
                same_request = (
                    len(existing_group) == expected_count
                    and existing_guests == expected_guests
                    and (include_booker is None or booker_in_group is include_booker)
                    and all(
                        row.ticket_type_id == int(ticket.id)
                        and row.status == "confirmed"
                        and row.payment_status == "free"
                        for row in existing_group
                    )
                )
                if not same_request:
                    raise NativeEventError(
                        "group_booking_key_conflict",
                        "This group reference has already been used for a different or no-longer-active registration.",
                        409,
                    )
                return {
                    "group_booking_id": group_id,
                    "registrations": [cls._serialize_registration(row) for row in existing_group],
                    "booker_registered": booker_in_group,
                    "already_processed": True,
                }

            existing_primary = EventRegistration.query.filter_by(
                event_id=event.id,
                user_id=int(user.id),
            ).first()
            create_primary_for_payer = (
                existing_primary is None
                if include_booker is None
                else include_booker
            )
            if create_primary_for_payer and existing_primary is not None:
                raise NativeEventError(
                    "booker_already_registered",
                    "You already have a ticket for this event and cannot register yourself twice.",
                    409,
                )
            total_attendees = len(normalized_attendees) + (1 if create_primary_for_payer else 0)
            if total_attendees > int(MAX_INLINE_GROUP_SIZE):
                raise NativeEventError(
                    "group_too_large",
                    f"A booking can include up to {int(MAX_INLINE_GROUP_SIZE)} total attendees.",
                    400,
                )

            result = EventPaymentService().process_ticket_purchase(
                user_id=int(user.id),
                event_id=int(event.id),
                ticket_type_id=int(ticket.id),
                quantity=1 if create_primary_for_payer else len(normalized_attendees),
                payment_method="wallet",
                group_attendees=normalized_attendees,
                create_primary_for_payer=create_primary_for_payer,
                group_booking_id=group_id,
                group_label=normalized_group_label,
            )
            if not result.get("success"):
                message = str(result.get("error") or "AFCON360 could not complete this group registration.")
                code = "already_registered" if "already registered" in message.lower() else "group_registration_failed"
                raise NativeEventError(code, message, 409)

            registrations = EventRegistration.query.filter_by(
                event_id=event.id,
                booked_by_user_id=int(user.id),
                group_booking_id=group_id,
            ).order_by(EventRegistration.group_index.asc()).all()
            expected_registration_count = len(normalized_attendees) + (1 if create_primary_for_payer else 0)
            if (
                len(registrations) != expected_registration_count
                or not registrations
                or (
                    create_primary_for_payer
                    and (registrations[0].group_index != 0 or registrations[0].user_id != int(user.id))
                )
                or any(
                    row.ticket_type_id != int(ticket.id)
                    or row.status != "confirmed"
                    or row.payment_status != "free"
                    for row in registrations
                )
            ):
                current_app.logger.error(
                    "Native event group registration could not be verified for user %s",
                    user.public_id,
                )
                raise NativeEventError(
                    "group_registration_unverified",
                    "AFCON360 could not verify every ticket in this group. Contact support before retrying.",
                    503,
                )

            return {
                "group_booking_id": group_id,
                "registrations": [cls._serialize_registration(row) for row in registrations],
                "booker_registered": create_primary_for_payer,
                "already_processed": False,
            }

        result = EventPaymentService().process_ticket_purchase(
            user_id=int(user.id),
            event_id=int(event.id),
            ticket_type_id=int(ticket.id),
            quantity=1,
            payment_method="wallet",
            create_primary_for_payer=True,
        )
        if not result.get("success"):
            message = str(result.get("error") or "AFCON360 could not complete this registration.")
            code = "already_registered" if "already registered" in message.lower() else "ticket_registration_failed"
            raise NativeEventError(code, message, 409)

        registrations = result.get("registrations") or []
        if len(registrations) != 1 or not registrations[0].get("registration_ref"):
            current_app.logger.error(
                "Event registration service returned an unexpected free-ticket result for user %s",
                user.public_id,
            )
            raise NativeEventError(
                "ticket_registration_unverified",
                "AFCON360 could not verify the ticket registration. Contact support before trying again.",
                503,
            )

        registration = EventRegistration.query.filter_by(
            registration_ref=registrations[0]["registration_ref"],
            event_id=event.id,
            booked_by_user_id=user.id,
        ).first()
        if registration is None:
            raise NativeEventError(
                "ticket_registration_unverified",
                "The registration was created but could not be verified for this account. Contact support.",
                503,
            )
        return cls._serialize_registration(registration)

    @staticmethod
    def _event_phase(event):
        """Classify an event using its own venue timezone, never the device clock."""
        if event is None:
            return "unknown"
        status = str(getattr(getattr(event, "status", None), "value", getattr(event, "status", ""))).lower()
        if status == "cancelled":
            return "cancelled"
        if status in {"suspended", "paused", "archived", "deleted"}:
            return "unavailable"
        if status == "completed":
            return "past"
        if not event.start_date:
            return "undated"
        try:
            today = event.local_today()
        except Exception:
            return "unknown"
        last_day = event.end_date or event.start_date
        if today > last_day:
            return "past"
        if today >= event.start_date:
            return "in_progress"
        return "upcoming"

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
            cancellation_message = (
                "Paid-ticket cancellation is unavailable until its refund workflow is approved."
            )
        elif event and event.start_date:
            try:
                if event.start_date < event.local_today():
                    can_cancel = False
                    cancellation_message = "This event has already started."
            except Exception:
                can_cancel = False
                cancellation_message = "Cancellation eligibility cannot be verified right now."

        return {
            "registration_reference": registration.registration_ref,
            "ticket_number": registration.ticket_number,
            "event_phase": NativeEventService._event_phase(event),
            "event": {
                "public_id": str(event.public_id) if event else None,
                "name": event.name if event else None,
                "city": event.city if event else None,
                "country": event.country if event else None,
                "start_date": event.start_date.isoformat() if event and event.start_date else None,
                "end_date": event.end_date.isoformat() if event and event.end_date else None,
                "timezone_name": event.timezone_name if event else None,
                "image_url": NativeEventService._event_summary(event).get("image_url") if event else None,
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
        total = q.count()
        rows = q.order_by(EventRegistration.created_at.desc()).offset(offset).limit(limit + 1).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        return {
            "items": [cls._serialize_registration(item, int(user.id)) for item in rows],
            "limit": limit,
            "offset": offset,
            "total": int(total),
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

    @classmethod
    def get_access_pass(cls, user, registration_reference):
        from app.events.models import EventRegistration
        from app.events.services import EventService

        registration = EventRegistration.query.filter_by(
            registration_ref=str(registration_reference),
        ).filter(or_(
            EventRegistration.user_id == int(user.id),
            EventRegistration.booked_by_user_id == int(user.id),
            EventRegistration.attendee_user_id == int(user.id),
        )).with_for_update().first()
        if registration is None:
            raise NativeEventError("registration_not_found", "Ticket registration not found.", 404)

        status = str(registration.status or "").lower()
        payment_status = str(registration.payment_status or "").lower()
        if status != "confirmed" or payment_status not in {"free", "paid"}:
            raise NativeEventError(
                "access_pass_unavailable",
                "This registration is not currently eligible for an entry pass.",
                409,
            )

        event = db.session.get(EventService._get_event_model_class(), registration.event_id)
        from app.events.constants import EventStatus

        raw_event_status = getattr(event, "status", None)
        event_status = str(getattr(raw_event_status, "value", raw_event_status) or "").lower()
        published_status = str(EventStatus.PUBLISHED.value).lower()
        if (
            event is None
            or bool(getattr(event, "is_deleted", False))
            or event_status != published_status
        ):
            raise NativeEventError(
                "access_pass_unavailable",
                "The event is no longer available for entry.",
                409,
            )

        # A published event without a start date has no verifiable entry
        # window. Fail closed rather than issuing a reusable QR credential.
        if not event.start_date:
            raise NativeEventError(
                "access_pass_unavailable",
                "The event's start date cannot be verified, so its entry pass is unavailable.",
                409,
            )

        try:
            today = event.local_today()
        except Exception as exc:
            raise NativeEventError(
                "access_pass_unavailable",
                "The event's local date cannot be verified right now.",
                503,
            ) from exc

        last_event_day = event.end_date or event.start_date
        if last_event_day and today > last_event_day:
            raise NativeEventError(
                "access_pass_expired",
                "This event has ended; its entry pass is no longer available.",
                409,
            )

        if not registration.qr_token:
            raise NativeEventError(
                "access_pass_unavailable",
                "The entry pass has not been issued for this registration.",
                409,
            )

        return {
            "registration_reference": registration.registration_ref,
            "ticket_number": registration.ticket_number,
            "event_name": event.name,
            "event_date": event.start_date.isoformat() if event.start_date else None,
            "timezone_name": event.timezone_name,
            "status": "valid",
            "qr_code": EventService._generate_qr_code(
                registration.qr_token,
                registration.registration_ref,
            ),
        }

    @classmethod
    def cancel_registration(cls, user, registration_reference):
        from app.events.models import EventRegistration, TicketType
        from app.events.services import EventService
        from app.events.inventory import increment_capacity

        # Match the PWA attendee contract: only the registered attendee
        # may cancel their own registration; the person who booked for others
        # does not gain cancellation authority over those attendees' tickets.
        registration = EventRegistration.query.filter_by(
            registration_ref=str(registration_reference),
            user_id=int(user.id),
        ).with_for_update().first()
        if registration is None:
            raise NativeEventError("registration_not_found", "Ticket registration not found.", 404)

        status = str(registration.status or "").lower()
        payment_status = str(registration.payment_status or "").lower()
        if status == "cancelled":
            raise NativeEventError("already_cancelled", "This registration is already cancelled.", 409)
        if status == "checked_in":
            raise NativeEventError("ticket_already_used", "A checked-in ticket cannot be cancelled.", 409)
        if status != "confirmed":
            raise NativeEventError("cancellation_unavailable", "This registration is not eligible for cancellation.", 409)
        if payment_status != "free":
            raise NativeEventError(
                "paid_cancellation_unavailable",
                "Paid-ticket cancellation is unavailable until an approved refund workflow is available. No cancellation or refund was made.",
                409,
            )

        event = db.session.get(EventService._get_event_model_class(), registration.event_id)
        if event is None or bool(getattr(event, "is_deleted", False)):
            raise NativeEventError("event_unavailable", "The event is no longer available.", 409)
        if event.start_date:
            try:
                if event.start_date < event.local_today():
                    raise NativeEventError("event_already_started", "This event has already started.", 409)
            except NativeEventError:
                raise
            except Exception as exc:
                raise NativeEventError(
                    "cancellation_unavailable",
                    "The event's local date cannot be verified right now.",
                    503,
                ) from exc

        registration.status = "cancelled"
        ticket_type = db.session.get(TicketType, registration.ticket_type_id) if registration.ticket_type_id else None
        if ticket_type and ticket_type.capacity and ticket_type.capacity > 0:
            increment_capacity(ticket_type.id, 1)

        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

        try:
            EventService.invalidate_registration_availability(event)
        except Exception:
            current_app.logger.warning(
                "Could not invalidate event availability cache after native ticket cancellation",
                exc_info=True,
            )
        return {
            "registration_reference": registration.registration_ref,
            "status": "cancelled",
            "refund_status": "not_applicable",
            "message": "Your free ticket registration has been cancelled.",
        }
