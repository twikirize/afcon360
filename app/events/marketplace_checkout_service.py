"""Events-owned paid ticket obligations fulfilled from Wallet invoices."""
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
import uuid
import hashlib
import json
import logging

from app.extensions import db

logger = logging.getLogger(__name__)
CENT = Decimal("0.01")


class EventMarketplaceCheckoutError(Exception):
    def __init__(self, code, message, status_code=409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _amount(value):
    try:
        result = Decimal(str(value)).quantize(CENT)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise EventMarketplaceCheckoutError("ticket_price_invalid", "The ticket price could not be verified.", 503) from exc
    if not result.is_finite() or result <= 0:
        raise EventMarketplaceCheckoutError("not_a_paid_ticket", "This purchase flow requires a paid ticket.", 409)
    return result


def _email(value):
    value = str(value or "").strip().lower()
    local, sep, domain = value.partition("@")
    if (not sep or not local or not domain or "@" in domain or
            any(ch.isspace() for ch in value) or "." not in domain or
            domain.startswith(".") or domain.endswith(".") or len(value) > 255):
        raise EventMarketplaceCheckoutError("attendee_email_invalid", "Enter a valid email address for every attendee.", 400)
    return value


def _field(value, limit, label, required=False):
    value = str(value or "").strip()
    if required and not value:
        raise EventMarketplaceCheckoutError("attendee_details_required", label + " is required.", 400)
    if len(value) > limit:
        raise EventMarketplaceCheckoutError("attendee_details_invalid", label + " is too long.", 400)
    return value


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(raw).hexdigest().upper()


class EventMarketplaceCheckoutService:
    """Create pending ticket records, then fulfil only from a reconciled Wallet invoice."""

    @staticmethod
    def _available_paid_ticket_capacity(ticket, event_id):
        """Return sellable tier/event capacity after pending paid invoice demand.

        An unpaid Wallet invoice does not decrement canonical inventory. Its
        pending Event rows count as soft demand against both its ticket tier
        and any Event-wide max_capacity shared by multiple tiers.
        """
        from app.events.models import Event, EventRegistration

        ticket_capacity = int(ticket.capacity or 0)
        event = db.session.get(Event, int(event_id))
        if event is None:
            raise EventMarketplaceCheckoutError(
                "event_not_found",
                "This Event is no longer available.",
                404,
            )

        pending_tier = (
            EventRegistration.query.filter_by(
                event_id=int(event_id),
                ticket_type_id=int(ticket.id),
                status=EventRegistration.STATUS_PENDING_PAYMENT,
                payment_status=EventRegistration.PAYMENT_PENDING,
            ).count()
        ) if ticket_capacity > 0 and ticket.available_seats is not None else 0

        if ticket_capacity > 0:
            if ticket.available_seats is None:
                # _sync_available_seats counts all non-cancelled/non-expired
                # Event rows, including pending invoice rows, so do not
                # subtract pending_tier a second time in this branch.
                ticket._sync_available_seats()
                tier_remaining = max(0, int(ticket.available_seats or 0))
            else:
                tier_remaining = max(
                    0,
                    int(ticket.available_seats or 0) - int(pending_tier or 0),
                )
        else:
            tier_remaining = None  # unlimited ticket tier

        event_capacity = int(event.max_capacity or 0)
        if event_capacity > 0:
            confirmed_event = (
                EventRegistration.query.filter_by(event_id=int(event_id))
                .filter(
                    EventRegistration.status.in_(("confirmed", "checked_in"))
                )
                .count()
            )
            pending_event = (
                EventRegistration.query.filter_by(
                    event_id=int(event_id),
                    status=EventRegistration.STATUS_PENDING_PAYMENT,
                    payment_status=EventRegistration.PAYMENT_PENDING,
                ).count()
            )
            event_remaining = max(
                0,
                event_capacity - int(confirmed_event or 0) - int(pending_event or 0),
            )
        else:
            event_remaining = None

        finite_limits = [
            value
            for value in (tier_remaining, event_remaining)
            if value is not None
        ]
        return min(finite_limits) if finite_limits else None

    @staticmethod
    def _normalize(user, guests, include_booker, max_attendees=25):
        from app.profile.services.canonical_identity import get_canonical_identity
        if not isinstance(guests or [], list):
            raise EventMarketplaceCheckoutError("invalid_group_attendees", "Attendees must be supplied as a list.", 400)
        guests = guests or []
        max_attendees = max(1, int(max_attendees or 25))
        max_guests = max_attendees - (1 if include_booker else 0)
        if len(guests) > max_guests:
            raise EventMarketplaceCheckoutError("group_too_large", f"This purchase can include up to {max_guests} guest attendees.", 400)

        try:
            identity = get_canonical_identity(user)
        except Exception:
            identity = None
        owner_email = _email(getattr(identity, "email", None) or user.email)
        rows = []
        if include_booker:
            rows.append({
                "kind": "booker", "user_id": int(user.id),
                "name": _field(getattr(identity, "full_name", None) or user.username or owner_email, 255, "Name", True),
                "email": owner_email,
                "phone": _field(getattr(identity, "phone", None) or getattr(user, "phone", None), 50, "Phone"),
                "nationality": _field(getattr(identity, "nationality", None), 64, "Nationality"),
                "id_type": None, "id_number": "",
            })
        if not include_booker and not guests:
            raise EventMarketplaceCheckoutError("attendees_required", "Add at least one attendee.", 400)

        seen = {owner_email}
        for i, item in enumerate(guests, start=1):
            if not isinstance(item, dict):
                raise EventMarketplaceCheckoutError("invalid_group_attendee", f"Attendee {i} is invalid.", 400)
            email = _email(item.get("email"))
            if email in seen:
                raise EventMarketplaceCheckoutError("duplicate_attendee_email", "Each attendee must use a different email address; the booker is already known.", 409)
            seen.add(email)
            id_type = _field(item.get("id_type"), 30, "Identification type").lower()
            id_number = _field(item.get("id_number"), 100, "Identification number")
            if id_type and id_type not in {"passport", "national_id", "drivers_license"}:
                raise EventMarketplaceCheckoutError("attendee_id_type_invalid", f"Attendee {i} identification type is not supported.", 400)
            if bool(id_type) != bool(id_number):
                raise EventMarketplaceCheckoutError("attendee_identity_incomplete", f"Attendee {i} must provide both identification type and number.", 400)
            rows.append({
                "kind": "guest", "user_id": None,
                "name": _field(item.get("name") or item.get("full_name"), 255, "Attendee name", True),
                "email": email,
                "phone": _field(item.get("phone"), 50, "Phone"),
                "nationality": _field(item.get("nationality"), 64, "Nationality"),
                "id_type": id_type or None, "id_number": id_number,
            })
        if not rows or len(rows) > max_attendees:
            raise EventMarketplaceCheckoutError("group_too_large", f"A booking can contain between one and {max_attendees} attendees.", 400)
        return rows

    @classmethod
    def create_paid_purchase(
        cls, user, *, event_public_id, ticket_type_id, attendees=None,
        include_booker=True, request_key=None, success_return_url=None,
        cancel_return_url=None, group_label=None, max_attendees=25,
    ):
        from app.events.models import Event, TicketType, EventRegistration
        from app.events.constants import EventStatus, BookingType
        from app.events.services import EventService
        from app.events.attendee_accounts import find_or_create_attendee_user
        from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError, MarketplaceInvoiceService

        try:
            if not isinstance(include_booker, bool):
                raise EventMarketplaceCheckoutError(
                    "invalid_booker_attendance",
                    "Booker attendance must be a boolean.",
                    400,
                )
            event = Event.query.filter_by(
                public_id=str(event_public_id),
                status=EventStatus.PUBLISHED.value,
                is_deleted=False,
            ).with_for_update().first()
            if event is None:
                raise EventMarketplaceCheckoutError("event_not_found", "This published event is no longer available.", 404)
            ticket = TicketType.query.filter_by(
                id=int(ticket_type_id), event_id=event.id, is_active=True,
            ).with_for_update().first()
            if ticket is None:
                raise EventMarketplaceCheckoutError("ticket_type_unavailable", "The selected ticket type is no longer available.", 409)
            gate = EventService._registration_gate_error(event, ticket.id)
            if gate:
                raise EventMarketplaceCheckoutError("registration_closed", gate, 409)

            price = _amount(ticket.price)
            currency = str(event.currency or "USD").strip().upper()

            # Fingerprint the submitted intent before applying the booker rule.
            # This makes a retry resolve the same invoice even when the booker
            # already has a ticket and is excluded from the billed guest count.
            rows = cls._normalize(user, attendees, include_booker, max_attendees=max_attendees)
            fingerprint_payload = {
                "payer": int(user.id),
                "event": str(event.public_id),
                "ticket": int(ticket.id),
                "unit_price": str(price),
                "currency": currency,
                "include_booker": bool(include_booker),
                "attendees": [
                    {
                        key: row[key]
                        for key in (
                            "kind", "user_id", "name", "email", "phone",
                            "nationality", "id_type", "id_number",
                        )
                    }
                    for row in rows
                ],
            }
            fingerprint = _digest(fingerprint_payload)
            nonce = str(request_key or "").strip()
            if len(nonce) > 255:
                raise EventMarketplaceCheckoutError(
                    "idempotency_key_invalid",
                    "The purchase request key is too long.",
                    400,
                )
            # A supplied idempotency key identifies one purchase intent.
            # Reusing it with changed attendee/ticket details resolves to the
            # same reference and is rejected by the stored intent fingerprint.
            key_digest = _digest(
                {"payer": int(user.id), "request_key": nonce}
                if nonce
                else {"payer": int(user.id), "fingerprint": fingerprint}
            )
            reference = "EVP-" + key_digest[:44]
            invoice_key = "EVENTS-" + key_digest[:48]

            existing_invoice = MarketplaceInvoiceService.find_invoice(
                "events", reference, for_update=True
            )
            if existing_invoice is not None:
                if str(existing_invoice.status or "").lower() in {"cancelled", "failed", "refunded", "partially_refunded"}:
                    raise EventMarketplaceCheckoutError(
                        "purchase_closed",
                        "This Wallet invoice is no longer payable. Start a new purchase with a new request key.",
                        409,
                    )
                metadata = (
                    existing_invoice.invoice_metadata
                    if isinstance(existing_invoice.invoice_metadata, dict)
                    else {}
                )
                expected_refs = metadata.get("registration_references") or []
                expected_count = int(
                    metadata.get("attendee_count") or len(expected_refs)
                )
                expected_amount = (price * expected_count).quantize(CENT)
                if (
                    int(existing_invoice.payer_user_id) != int(user.id)
                    or metadata.get("events_purchase_fingerprint") != fingerprint
                    or int(metadata.get("event_id") or 0) != int(event.id)
                    or int(metadata.get("ticket_type_id") or 0) != int(ticket.id)
                    or Decimal(str(existing_invoice.amount)).quantize(CENT) != expected_amount
                    or str(existing_invoice.currency).upper() != currency
                ):
                    raise EventMarketplaceCheckoutError(
                        "purchase_idempotency_conflict",
                        "This purchase reference has different ticket or attendee details.",
                        409,
                    )
                existing_rows = EventRegistration.query.filter_by(
                    booked_by_user_id=int(user.id),
                    group_booking_id=reference,
                ).order_by(EventRegistration.group_index.asc()).all()
                if (
                    len(existing_rows) != expected_count
                    or [row.registration_ref for row in existing_rows] != expected_refs
                ):
                    raise EventMarketplaceCheckoutError(
                        "purchase_reconciliation_required",
                        "The ticket records do not match their Wallet invoice. Contact support before retrying.",
                        503,
                    )
                return cls._response(
                    existing_invoice, event, reference, existing_rows, True
                )

            existing_booker_registration = EventRegistration.query.filter_by(
                event_id=event.id,
                user_id=int(user.id),
            ).first()
            booker_already_registered = False
            if include_booker and existing_booker_registration is not None:
                # A confirmed self ticket already satisfies the booker's
                # attendance. A group invoice must cover only the new guests.
                if not any(row["kind"] == "guest" for row in rows):
                    raise EventMarketplaceCheckoutError(
                        "already_registered",
                        "You already have a registration for this event.",
                        409,
                    )
                if existing_booker_registration.status == "pending_payment":
                    raise EventMarketplaceCheckoutError(
                        "booker_registration_pending",
                        "Your existing ticket is still awaiting payment. Resolve it before creating another ticket purchase.",
                        409,
                    )
                rows = [row for row in rows if row["kind"] != "booker"]
                booker_already_registered = True

            count = len(rows)
            total = (price * count).quantize(CENT)
            for row in rows:
                if EventRegistration.query.filter_by(event_id=event.id, email=row["email"]).first():
                    raise EventMarketplaceCheckoutError("attendee_already_registered", row["name"] + " is already registered for this event.", 409)

            available = cls._available_paid_ticket_capacity(ticket, event.id)
            if available is not None and available < count:
                raise EventMarketplaceCheckoutError(
                    "ticket_capacity_unavailable",
                    f"Only {available} tickets remain available for new paid purchases.",
                    409,
                )

            group = _field(group_label, 150, "Group label") or None
            created = []
            for index, attendee in enumerate(rows):
                attendee_id = attendee["user_id"]
                if attendee["kind"] == "guest":
                    attendee_id, error = find_or_create_attendee_user(
                        email=attendee["email"], name=attendee["name"],
                        phone=attendee["phone"] or None, create_guest_account=False,
                    )
                    if error:
                        raise EventMarketplaceCheckoutError("attendee_account_lookup_failed", "An attendee account could not be verified. Try again.", 503)
                booking_type = (
                    BookingType.SELF.value if attendee["kind"] == "booker" and count == 1
                    else BookingType.GROUP.value if attendee["kind"] == "booker"
                    else BookingType.THIRD_PARTY.value
                )
                reg = EventRegistration(
                    event_id=event.id, ticket_type_id=ticket.id,
                    user_id=attendee_id, full_name=attendee["name"], email=attendee["email"],
                    phone=attendee["phone"] or None, nationality=attendee["nationality"] or None,
                    id_type=attendee["id_type"], id_number=attendee["id_number"] or None,
                    ticket_type=ticket.name,
                    registration_ref="TMP-" + uuid.uuid4().hex,
                    ticket_number="TMP-" + uuid.uuid4().hex,
                    qr_token="TMP-" + uuid.uuid4().hex,
                    registration_fee=price,
                    payment_status="pending", wallet_txn_id=None, status="pending_payment",
                    registered_by=booking_type, booked_by_user_id=int(user.id),
                    booking_type=booking_type, group_booking_id=reference,
                    group_label=group, attendee_user_id=attendee_id if attendee["kind"] == "guest" else None,
                    group_index=index,
                )
                db.session.add(reg)
                created.append(reg)
            db.session.flush()
            for reg in created:
                if not reg.seq_number:
                    raise EventMarketplaceCheckoutError("registration_sequence_unavailable", "Ticket references could not be generated safely. No payment was attempted.", 503)
                reg.generate_refs(event.slug)
            db.session.flush()

            from flask import url_for
            if success_return_url is None:
                success_return_url = url_for(
                    "events.marketplace_payment_return",
                    purchase_reference=reference,
                )
            if cancel_return_url is None:
                cancel_return_url = url_for(
                    "events.marketplace_payment_cancel",
                    purchase_reference=reference,
                )

            invoice_metadata = {
                "events_purchase_fingerprint": fingerprint,
                "event_id": int(event.id),
                "event_public_id": str(event.public_id),
                "event_name": event.name,
                "ticket_type_id": int(ticket.id),
                "ticket_type_name": ticket.name,
                "attendee_count": count,
                "booker_already_registered": booker_already_registered,
                "registration_references": [r.registration_ref for r in created],
                "collection_policy": {"allow_partial_payment": False},
                "success_return_url": success_return_url,
                "cancel_return_url": cancel_return_url,
            }
            invoice = MarketplaceInvoiceService.create_invoice(
                idempotency_key=invoice_key, service_code="events",
                service_reference=reference, payer_user_id=int(user.id),
                amount=total, currency=currency, payment_method=None,
                settlement_timing="pay_now", service_country_code=None,
                payer_country_code=None, metadata=invoice_metadata, commit=False,
            )
            db.session.commit()
            EventService.invalidate_registration_availability(event)
            return cls._response(invoice, event, reference, created, False)
        except EventMarketplaceCheckoutError:
            db.session.rollback()
            raise
        except MarketplaceInvoiceError as exc:
            db.session.rollback()
            code = "purchase_idempotency_conflict" if exc.code == "invoice_idempotency_conflict" else "wallet_invoice_unavailable"
            raise EventMarketplaceCheckoutError(code, exc.message, 409 if code == "purchase_idempotency_conflict" else 503) from exc
        except Exception as exc:
            db.session.rollback()
            logger.exception("Paid Event purchase creation failed")
            raise EventMarketplaceCheckoutError("event_purchase_unavailable", "AFCON360 could not create this ticket invoice. No payment was attempted.", 503) from exc

    @staticmethod
    def _registration_summary(registration):
        """Expose a booker marker only when the attendee is the actual payer/booker."""
        return {
            "registration_reference": registration.registration_ref,
            "ticket_number": registration.ticket_number,
            "attendee_name": registration.full_name,
            "is_booker": bool(
                registration.user_id is not None
                and registration.booked_by_user_id is not None
                and int(registration.user_id) == int(registration.booked_by_user_id)
            ),
            "status": registration.status,
            "payment_status": registration.payment_status,
        }

    @staticmethod
    def _response(invoice, event, reference, registrations, already_processed):
        from flask import url_for
        return {
            "purchase_reference": reference,
            "wallet_invoice_id": str(invoice.id),
            "checkout_url": url_for("wallet.marketplace_invoice_checkout", invoice_id=invoice.id),
            "event_public_id": str(event.public_id),
            "event_name": event.name,
            "amount": str(invoice.amount),
            "currency": invoice.currency,
            "payment_status": invoice.status,
            "booker_already_registered": bool(
                (invoice.invoice_metadata or {}).get("booker_already_registered", False)
                if isinstance(invoice.invoice_metadata, dict)
                else False
            ),
            "registrations": [
                EventMarketplaceCheckoutService._registration_summary(registration)
                for registration in registrations
            ],
            "already_processed": bool(already_processed),
        }

    @classmethod
    def get_paid_purchase(cls, user, purchase_reference):
        """Return a payer-scoped Wallet invoice so a pending native purchase can resume."""
        from app.events.models import EventRegistration
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceError,
            MarketplaceInvoiceService,
        )

        reference = str(purchase_reference or "").strip()
        if not reference.startswith("EVP-"):
            raise EventMarketplaceCheckoutError(
                "purchase_not_found",
                "This paid Event purchase is not available to this account.",
                404,
            )
        try:
            invoice = MarketplaceInvoiceService.find_invoice(
                "events", reference, for_update=False
            )
            if invoice is None or int(invoice.payer_user_id) != int(user.id):
                raise EventMarketplaceCheckoutError(
                    "purchase_not_found",
                    "This paid Event purchase is not available to this account.",
                    404,
                )
            if str(invoice.status or "").lower() in {"cancelled", "failed", "refunded", "partially_refunded"}:
                raise EventMarketplaceCheckoutError(
                    "purchase_closed",
                    "This Wallet invoice is no longer payable.",
                    409,
                )
            invoice_status = str(invoice.status or "").strip().lower()
            if invoice_status in {
                "cancelled",
                "failed",
                "refunded",
                "partially_refunded",
                "partially_paid",
                "cash_received",
            }:
                raise EventMarketplaceCheckoutError(
                    "purchase_closed",
                    "This Wallet invoice is closed or requires reconciliation. It cannot be paid again.",
                    409,
                )
            metadata = invoice.invoice_metadata if isinstance(invoice.invoice_metadata, dict) else {}
            if invoice_status not in {"paid", "refund_pending"}:
                from app.events.models import Event, TicketType
                from app.events.services import EventService

                event = Event.query.filter_by(
                    id=int(metadata.get("event_id") or 0),
                    public_id=str(metadata.get("event_public_id") or ""),
                    is_deleted=False,
                    status="published",
                ).first()
                ticket = db.session.get(
                    TicketType,
                    int(metadata.get("ticket_type_id") or 0),
                )
                if (
                    event is None
                    or ticket is None
                    or int(ticket.event_id) != int(event.id)
                    or EventService._registration_gate_error(event, ticket.id)
                ):
                    raise EventMarketplaceCheckoutError(
                        "purchase_closed",
                        "Ticket sales or registration have closed for this Event. This unpaid invoice cannot be resumed.",
                        409,
                    )

            rows = EventRegistration.query.filter_by(
                booked_by_user_id=int(user.id),
                group_booking_id=reference,
            ).order_by(EventRegistration.group_index.asc()).all()
            expected_refs = metadata.get("registration_references") or []
            if (
                not rows
                or len(rows) != len(expected_refs)
                or [row.registration_ref for row in rows] != expected_refs
                or any(row.status not in {"pending_payment", "confirmed"} for row in rows)
            ):
                raise EventMarketplaceCheckoutError(
                    "purchase_registration_mismatch",
                    "This Event purchase needs reconciliation before it can resume.",
                    503,
                )
            from flask import url_for
            return {
                "purchase_reference": reference,
                "wallet_invoice_id": str(invoice.id),
                "checkout_url": url_for(
                    "wallet.marketplace_invoice_checkout",
                    invoice_id=invoice.id,
                ),
                "event_public_id": str(metadata.get("event_public_id") or ""),
                "event_name": str(metadata.get("event_name") or ""),
                "amount": str(invoice.amount),
                "currency": str(invoice.currency),
                "payment_status": str(invoice.status),
                "booker_already_registered": bool(metadata.get("booker_already_registered", False)),
                "status": "pending_payment",
                "payment_owner": "wallet",
                "registrations": [
                    cls._registration_summary(row)
                    for row in rows
                ],
                "already_processed": True,
            }
        except EventMarketplaceCheckoutError:
            db.session.rollback()
            raise
        except MarketplaceInvoiceError as exc:
            db.session.rollback()
            raise EventMarketplaceCheckoutError(
                "wallet_invoice_unavailable",
                exc.message,
                503,
            ) from exc
        except Exception as exc:
            db.session.rollback()
            logger.exception("Could not reload paid Event purchase %s", reference)
            raise EventMarketplaceCheckoutError(
                "purchase_unavailable",
                "Wallet could not reload this Event purchase. Try again.",
                503,
            ) from exc

    @classmethod
    def expire_stale_purchase(cls, purchase_reference, *, cutoff_time):
        """Expire old pending Event purchases only after Wallet closes the invoice.

        Paid invoices go through the ordinary Events fulfilment/refund path.
        Unpaid invoices are cancelled by Wallet first. No inventory is released
        here because paid invoice registrations never decrement inventory
        before settlement.
        """
        from app.events.models import EventRegistration
        from app.identity.models.user import User
        from app.wallet.services.marketplace_invoice_service import (
            MarketplaceInvoiceError,
            MarketplaceInvoiceService,
        )

        reference = str(purchase_reference or "").strip()
        if not reference.startswith("EVP-"):
            return {"status": "ignored", "purchase_reference": reference}

        try:
            invoice = MarketplaceInvoiceService.find_invoice(
                "events", reference, for_update=False
            )
            if invoice is None:
                raise EventMarketplaceCheckoutError(
                    "wallet_invoice_not_found",
                    "The Wallet invoice for this pending Event purchase could not be found.",
                    503,
                )

            created_at = invoice.created_at
            if created_at is not None and created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            if created_at is not None and created_at > cutoff_time:
                return {"status": "not_due", "purchase_reference": reference}

            status = str(invoice.status or "").strip().lower()
            if status == "paid":
                payer_id = int(invoice.payer_user_id)
                invoice_id = invoice.id
                db.session.rollback()
                payer = db.session.get(User, payer_id)
                if payer is None:
                    raise EventMarketplaceCheckoutError(
                        "purchase_payer_unavailable",
                        "The payer account for this Wallet invoice could not be loaded.",
                        503,
                    )
                try:
                    result = cls.confirm_paid_purchase(
                        payer,
                        reference,
                        invoice_id=invoice_id,
                    )
                    return {
                        "status": "confirmed",
                        "purchase_reference": reference,
                        "already_processed": bool(result.get("already_processed")),
                    }
                except EventMarketplaceCheckoutError as exc:
                    if exc.code == "ticket_purchase_refunded":
                        return {"status": "refunded", "purchase_reference": reference}
                    raise

            if status == "refund_pending":
                invoice_metadata = invoice.invoice_metadata if isinstance(invoice.invoice_metadata, dict) else {}
                pending_refund = invoice_metadata.get("pending_refund")
                expected_refund_key = "event-unfulfillable-" + str(invoice.id)
                if (
                    not isinstance(pending_refund, dict)
                    or pending_refund.get("idempotency_key") != expected_refund_key
                    or not pending_refund.get("reason")
                ):
                    return {
                        "status": "manual_review",
                        "purchase_reference": reference,
                        "invoice_status": status,
                    }
                payer_id = int(invoice.payer_user_id)
                invoice_id = invoice.id
                refund_reason = str(
                    pending_refund.get("reason")
                    or "Retry previously initiated Event ticket refund."
                )[:255]
                db.session.rollback()
                payer = db.session.get(User, payer_id)
                invoice = MarketplaceInvoiceService.get_invoice(invoice_id, for_update=False)
                rows = EventRegistration.query.filter_by(
                    booked_by_user_id=payer_id,
                    group_booking_id=reference,
                ).with_for_update().all()
                if payer is None or not rows:
                    raise EventMarketplaceCheckoutError(
                        "purchase_refund_recovery_unavailable",
                        "The payer or pending Event registrations could not be reloaded for Wallet refund recovery.",
                        503,
                    )
                try:
                    cls._refund_unfulfillable(
                        payer,
                        invoice,
                        rows,
                        refund_reason,
                    )
                except EventMarketplaceCheckoutError as exc:
                    if exc.code == "ticket_purchase_refunded":
                        return {"status": "refunded", "purchase_reference": reference}
                    raise

            if status in {"pending", "due"}:
                cancellation = MarketplaceInvoiceService.cancel_unpaid_invoice(
                    invoice.id,
                    reason="Event ticket checkout expired after two hours without payment.",
                    initiated_by_user_id=None,
                )
                status = str(cancellation.get("status") or "").lower()
                if status != "cancelled":
                    return {"status": "retry", "purchase_reference": reference}

            if status not in {"cancelled", "failed", "refunded"}:
                return {
                    "status": "manual_review",
                    "purchase_reference": reference,
                    "invoice_status": status,
                }

            rows = EventRegistration.query.filter_by(
                booked_by_user_id=int(invoice.payer_user_id),
                group_booking_id=reference,
                status="pending_payment",
                payment_status="pending",
            ).with_for_update().all()
            now = datetime.now(timezone.utc).isoformat()
            for row in rows:
                row.status = EventRegistration.STATUS_EXPIRED
                row.payment_status = (
                    EventRegistration.PAYMENT_REFUNDED
                    if status == "refunded"
                    else EventRegistration.PAYMENT_EXPIRED
                )
                row.notes = (
                    str(row.notes or "")
                    + f"\nWallet invoice {status}; Event registration expired at {now}."
                ).strip()
            if rows:
                db.session.commit()
            else:
                db.session.rollback()
            return {
                "status": "expired",
                "purchase_reference": reference,
                "invoice_status": status,
                "registrations_expired": len(rows),
            }
        except EventMarketplaceCheckoutError:
            db.session.rollback()
            raise
        except MarketplaceInvoiceError as exc:
            db.session.rollback()
            if exc.code in {
                "invoice_attempt_in_progress",
                "invoice_funds_already_collected",
            }:
                return {"status": "retry", "purchase_reference": reference}
            raise EventMarketplaceCheckoutError(
                "wallet_invoice_expiry_unavailable",
                exc.message,
                503,
            ) from exc
        except Exception as exc:
            db.session.rollback()
            logger.exception("Could not expire stale Event purchase %s", reference)
            raise EventMarketplaceCheckoutError(
                "purchase_expiry_unavailable",
                "The pending Event purchase could not be safely expired.",
                503,
            ) from exc

    @classmethod
    def confirm_paid_purchase(cls, user, purchase_reference, *, invoice_id=None):
        from app.events.models import Event, TicketType, EventRegistration
        from app.events.services import EventService
        from app.events.inventory import decrement_capacity, ReservationInventoryError
        from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError, MarketplaceInvoiceService

        reference = str(purchase_reference or "").strip()
        if not reference:
            raise EventMarketplaceCheckoutError("purchase_reference_required", "A purchase reference is required.", 400)
        try:
            # Keep database lock ordering consistent with invoice creation:
            # Event row first, then Wallet invoice, then Event registrations.
            invoice_preview = MarketplaceInvoiceService.find_invoice(
                "events", reference, for_update=False
            )
            if invoice_preview is None or int(invoice_preview.payer_user_id) != int(user.id):
                raise EventMarketplaceCheckoutError("purchase_not_found", "This Event purchase is not available to this account.", 404)
            preview_metadata = (
                invoice_preview.invoice_metadata
                if isinstance(invoice_preview.invoice_metadata, dict)
                else {}
            )
            event_lock_id = preview_metadata.get("event_id")
            if event_lock_id:
                db.session.query(Event).filter_by(
                    id=int(event_lock_id)
                ).with_for_update().first()

            invoice = MarketplaceInvoiceService.find_invoice(
                "events", reference, for_update=True
            )
            if invoice is None or int(invoice.payer_user_id) != int(user.id):
                raise EventMarketplaceCheckoutError("purchase_not_found", "This Event purchase is not available to this account.", 404)
            if invoice_id is not None and str(invoice.id) != str(invoice_id):
                raise EventMarketplaceCheckoutError("wallet_invoice_mismatch", "The Wallet invoice does not match this Event purchase.", 409)
            outcome = MarketplaceInvoiceService.get_service_financial_outcome(
                service_code="events", service_reference=reference, invoice_id=invoice.id,
            )
            total = Decimal(str(outcome.get("invoice_amount") or "0")).quantize(CENT)
            net = Decimal(str(outcome.get("net_collected_amount") or "0")).quantize(CENT)
            due = Decimal(str(outcome.get("outstanding_amount") or "0")).quantize(CENT)
            refunded = Decimal(str(outcome.get("amount_refunded") or "0")).quantize(CENT)

            metadata = invoice.invoice_metadata if isinstance(invoice.invoice_metadata, dict) else {}
            rows = EventRegistration.query.filter_by(
                booked_by_user_id=int(user.id), group_booking_id=reference,
            ).order_by(EventRegistration.group_index.asc()).with_for_update().all()
            expected_refs = metadata.get("registration_references") or []
            if not rows or len(rows) != len(expected_refs) or [r.registration_ref for r in rows] != expected_refs:
                raise EventMarketplaceCheckoutError("purchase_registration_mismatch", "Pending Event registrations do not match the Wallet invoice.", 503)

            if outcome.get("status") == "refunded" and refunded >= total:
                cls._mark_registrations_refunded(
                    rows,
                    "Wallet confirmed a full refund for this Event ticket purchase.",
                )
                db.session.commit()
                raise EventMarketplaceCheckoutError(
                    "ticket_purchase_refunded",
                    "Wallet refunded this purchase. No active entry pass remains.",
                    409,
                )

            if outcome.get("status") == "refund_pending":
                pending_refund = metadata.get("pending_refund")
                expected_refund_key = "event-unfulfillable-" + str(invoice.id)
                if (
                    not isinstance(pending_refund, dict)
                    or pending_refund.get("idempotency_key") != expected_refund_key
                    or not pending_refund.get("reason")
                ):
                    raise EventMarketplaceCheckoutError(
                        "paid_ticket_refund_unresolved",
                        "Wallet has a pending refund that cannot be safely matched to this Event purchase. Contact support; do not pay again.",
                        503,
                    )
                cls._refund_unfulfillable(
                    user,
                    invoice,
                    rows,
                    str(pending_refund["reason"]),
                )

            if (outcome.get("status") != "paid" or total <= 0 or net < total or due > 0 or refunded > 0):
                raise EventMarketplaceCheckoutError("ticket_payment_not_settled", "Wallet has not confirmed full payment. No entry ticket has been issued.", 409)

            if all(r.status == "confirmed" and r.payment_status == "paid" for r in rows):
                return cls._confirmed_response(rows, True)
            if any(r.status in {"expired", "cancelled"} for r in rows):
                db.session.rollback()
                return cls._refund_unfulfillable(
                    user,
                    invoice,
                    rows,
                    "The pending Event ticket registration expired or was cancelled before Wallet payment completed.",
                )
            if any(r.status not in {"pending_payment", "confirmed"} for r in rows):
                raise EventMarketplaceCheckoutError("purchase_not_fulfillable", "One or more ticket registrations are no longer eligible.", 409)
            if any(r.status == "confirmed" for r in rows):
                raise EventMarketplaceCheckoutError("purchase_registration_mismatch", "The paid purchase has an inconsistent partial confirmation state. Contact support.", 503)

            event = db.session.query(Event).filter_by(
                id=int(metadata.get("event_id") or 0),
                public_id=str(metadata.get("event_public_id") or ""),
            ).with_for_update().first()
            ticket = db.session.get(TicketType, int(metadata.get("ticket_type_id") or 0))
            if (event is None or ticket is None or int(ticket.event_id) != int(event.id)
                    or event.status != "published" or bool(event.is_deleted)
                    or any(int(r.event_id) != int(event.id) or int(r.ticket_type_id) != int(ticket.id) for r in rows)):
                db.session.rollback()
                return cls._refund_unfulfillable(user, invoice, rows, "The Event or ticket is no longer available.")

            gate_error = EventService._registration_gate_error(event, ticket.id)
            if gate_error:
                db.session.rollback()
                return cls._refund_unfulfillable(user, invoice, rows, gate_error)
            try:
                decrement_capacity(ticket.id, len(rows), event_id=event.id)
            except ReservationInventoryError as exc:
                db.session.rollback()
                return cls._refund_unfulfillable(user, invoice, rows, "Ticket inventory was exhausted before fulfilment: " + str(exc))

            for row in rows:
                row.status = "confirmed"
                row.payment_status = "paid"
                row.notes = (str(row.notes or "") + "\nWallet invoice fully reconciled.").strip()
            db.session.commit()
            EventService.invalidate_registration_availability(event)
            return cls._confirmed_response(rows, False)
        except EventMarketplaceCheckoutError:
            db.session.rollback()
            raise
        except MarketplaceInvoiceError as exc:
            db.session.rollback()
            raise EventMarketplaceCheckoutError("wallet_outcome_unavailable", exc.message, 503) from exc
        except Exception as exc:
            db.session.rollback()
            logger.exception("Paid Event ticket confirmation failed")
            raise EventMarketplaceCheckoutError("ticket_confirmation_unavailable", "Wallet payment could not be matched to a confirmed ticket. Refresh ticket history before retrying.", 503) from exc

    @staticmethod
    def _mark_registrations_refunded(registrations, note):
        """Project a Wallet-confirmed full refund onto non-entitled Event rows."""
        for row in registrations:
            if row.status in {"pending_payment", "confirmed"}:
                row.status = "cancelled"
            if row.status in {"cancelled", "expired"}:
                row.payment_status = "refunded"
                row.notes = (
                    str(row.notes or "") + "\n" + str(note or "Wallet refund confirmed.")
                ).strip()

    @classmethod
    def _refund_unfulfillable(cls, user, invoice, registrations, reason):
        from app.events.models import EventRegistration
        from app.wallet.services.marketplace_invoice_service import MarketplaceInvoiceError, MarketplaceInvoiceService
        try:
            result = MarketplaceInvoiceService.process_refund(
                invoice_id=invoice.id, amount=invoice.amount, currency=invoice.currency,
                reason=str(reason)[:255], initiated_by_user_id=int(user.id),
                idempotency_key="event-unfulfillable-" + str(invoice.id),
            )
        except MarketplaceInvoiceError as exc:
            db.session.rollback()
            logger.critical("Paid Event invoice refund unresolved for %s: %s", invoice.id, exc.code)
            raise EventMarketplaceCheckoutError("paid_ticket_refund_unresolved", "Wallet received payment but could not confirm the required refund. Do not pay again; contact support.", 503) from exc
        if result.get("status") != "refunded":
            raise EventMarketplaceCheckoutError("paid_ticket_refund_unresolved", "Wallet has not confirmed the refund. No entry pass has been issued.", 503)
        fresh_rows = []
        for row in registrations:
            fresh = EventRegistration.query.filter_by(id=row.id).with_for_update().first()
            if fresh is not None:
                fresh_rows.append(fresh)
        cls._mark_registrations_refunded(
            fresh_rows,
            "Wallet confirmed a full refund because the Event ticket could not be fulfilled.",
        )
        db.session.commit()
        raise EventMarketplaceCheckoutError("ticket_purchase_refunded", "The ticket became unavailable before it could be issued. Wallet has refunded the payment.", 409)

    @staticmethod
    def _confirmed_response(rows, already_processed):
        from app.events.services import EventService
        return {
            "purchase_reference": rows[0].group_booking_id,
            "status": "confirmed",
            "already_processed": bool(already_processed),
            "registrations": [{
                "registration_reference": row.registration_ref,
                "ticket_number": row.ticket_number,
                "attendee_name": row.full_name,
                "status": row.status,
                "payment_status": row.payment_status,
            } for row in rows],
        }
