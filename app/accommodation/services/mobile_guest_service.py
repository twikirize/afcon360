"""Bearer-native guest lifecycle endpoints for Accommodation.

All decisions remain delegated to the existing booking, payment, registration,
review, availability and cancellation services. This module only adapts those
domain services to the authenticated mobile API boundary.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, or_

from app.extensions import db
from app.accommodation.services.native_booking_service import (
    NativeAccommodationError,
    NativeAccommodationService,
)


class MobileAccommodationGuestService:
    """Mobile adapters for guest-only Accommodation journeys."""

    @staticmethod
    def _booking_for_user(user, reference):
        from app.accommodation.models.booking import AccommodationBooking

        booking = AccommodationBooking.query.filter_by(
            booking_reference=str(reference),
            is_deleted=False,
        ).first()
        if booking is None:
            raise NativeAccommodationError("booking_not_found", "Booking not found.", 404)
        allowed_ids = {
            int(booking.guest_user_id or 0),
            int(booking.primary_guest_id or 0),
            int(booking.booked_by_user_id or 0),
            int(booking.booking_owner_id or 0),
        }
        if int(user.id) not in allowed_ids:
            # Return the same response for an unknown and an unowned reference.
            raise NativeAccommodationError("booking_not_found", "Booking not found.", 404)
        return booking

    @staticmethod
    def list_destinations(query=None, limit=12):
        from app.accommodation.models.property import Property

        safe_limit = max(1, min(int(limit or 12), 30))
        rows_query = db.session.query(
            Property.city,
            Property.country,
            func.count(Property.id).label("property_count"),
        ).filter(
            Property.is_active.is_(True),
            Property.is_verified.is_(True),
            Property.is_publicly_visible.is_(True),
            Property.status.in_(("active", "published")),
            Property.is_deleted.is_(False),
        )
        if query:
            term = f"%{str(query).strip()[:80]}%"
            rows_query = rows_query.filter(
                or_(Property.city.ilike(term), Property.country.ilike(term))
            )
        rows = (
            rows_query.group_by(Property.city, Property.country)
            .order_by(Property.city.asc(), Property.country.asc())
            .limit(safe_limit)
            .all()
        )
        return {
            "items": [
                {
                    "city": city,
                    "country": country,
                    "label": ", ".join(part for part in (city, country) if part),
                    "property_count": int(count or 0),
                }
                for city, country, count in rows
            ],
            "limit": safe_limit,
        }

    @staticmethod
    def get_availability(property_public_id, *, check_in, check_out, num_guests=1, rooms_requested=1):
        from app.accommodation.services.availability_service import AvailabilityService

        prop = NativeAccommodationService._bookable_property(property_public_id)
        start_date, end_date = NativeAccommodationService._parse_dates(check_in, check_out)
        try:
            guests = int(num_guests or 1)
            rooms = int(rooms_requested or 1)
        except (TypeError, ValueError) as exc:
            raise NativeAccommodationError(
                "availability_parameters_invalid",
                "Guest and room counts must be whole numbers.",
                400,
            ) from exc
        if not 1 <= guests <= 32 or not 1 <= rooms <= 10:
            raise NativeAccommodationError(
                "availability_parameters_invalid",
                "Choose 1–32 guests and 1–10 rooms.",
                400,
            )
        try:
            if start_date < prop.local_today():
                raise NativeAccommodationError(
                    "booking_date_in_past",
                    "Check-in must be today or later at the property's location.",
                    400,
                )
        except (AttributeError, ValueError) as exc:
            raise NativeAccommodationError(
                "property_timezone_unavailable",
                "This property cannot confirm availability until its timezone is configured.",
                409,
            ) from exc

        availability = AvailabilityService.get_room_type_availability(
            prop.id,
            start_date,
            end_date,
            num_guests=guests,
            num_rooms=rooms,
        )
        return {
            "property_public_id": str(prop.public_id),
            "check_in": start_date.isoformat(),
            "check_out": end_date.isoformat(),
            "num_guests": guests,
            "rooms_requested": rooms,
            "room_types": availability.get("room_types", []),
            "available": any(
                item.get("is_available") and item.get("can_accommodate_guests")
                for item in availability.get("room_types", [])
            ),
        }

    @staticmethod
    def get_payment_options(property_public_id, *, amount="0"):
        from app.accommodation.services.payment_policy_service import PaymentPolicyService

        prop = NativeAccommodationService._bookable_property(property_public_id)
        try:
            booking_amount = Decimal(str(amount or "0"))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise NativeAccommodationError(
                "payment_amount_invalid",
                "Enter a valid booking amount.",
                400,
            ) from exc
        if booking_amount < 0:
            raise NativeAccommodationError(
                "payment_amount_invalid",
                "Booking amount cannot be negative.",
                400,
            )
        options = PaymentPolicyService.get_allowed_options(
            property_id=prop.id,
            booking_amount=booking_amount,
            guest_type="normal",
        )
        return {
            "property_public_id": str(prop.public_id),
            "currency": str(prop.currency or "USD").upper(),
            **options,
        }

    @classmethod
    def get_dashboard(cls, user):
        from app.accommodation.services.guest_dashboard_service import GuestDashboardService
        from app.accommodation.models.feedback import AccommodationBookingAmendment, AccommodationComplaint

        dashboard = GuestDashboardService.get_dashboard_data(int(user.id))

        def serialize_rows(rows):
            return [NativeAccommodationService._serialize_booking(row["booking"]) for row in rows]

        current = dashboard.get("current_stay")
        complaints = dashboard.get("complaints") or []
        amendments = dashboard.get("pending_amendments") or []
        return {
            "today": dashboard.get("today").isoformat() if dashboard.get("today") else None,
            "stats": dashboard.get("stats") or {},
            "current_stay": (
                NativeAccommodationService._serialize_booking(current["booking"])
                if current else None
            ),
            "upcoming": serialize_rows(dashboard.get("upcoming") or []),
            "past": serialize_rows(dashboard.get("past") or []),
            "completed_history": serialize_rows(dashboard.get("completed_history") or []),
            "cancelled_bookings": serialize_rows(dashboard.get("cancelled_bookings") or []),
            "payments_due": serialize_rows(dashboard.get("payments_due") or []),
            "ready_to_review": serialize_rows(dashboard.get("ready_to_review") or []),
            "complaints": [
                {
                    "public_id": str(item.public_id),
                    "reference": item.reference,
                    "category": item.category,
                    "subject": item.subject,
                    "description": item.description,
                    "status": item.status,
                    "priority": item.priority,
                    "resolution": item.resolution,
                    "created_at": item.created_at.isoformat() if item.created_at else None,
                }
                for item in complaints
            ],
            "pending_amendments": [
                cls._serialize_amendment(item)
                for item in amendments
            ],
        }

    @staticmethod
    def _serialize_amendment(item):
        booking = getattr(item, "booking", None)
        return {
            "public_id": str(item.public_id),
            "booking_reference": booking.booking_reference if booking else None,
            "amendment_type": item.amendment_type,
            "current_check_in": item.current_check_in.isoformat() if item.current_check_in else None,
            "current_check_out": item.current_check_out.isoformat() if item.current_check_out else None,
            "requested_check_in": item.requested_check_in.isoformat() if item.requested_check_in else None,
            "requested_check_out": item.requested_check_out.isoformat() if item.requested_check_out else None,
            "current_guests": item.current_guests,
            "requested_guests": item.requested_guests,
            "requested_special_requests": item.requested_special_requests,
            "reason": item.reason,
            "status": item.status,
            "host_response": item.host_response,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }

    @classmethod
    def create_amendment(cls, user, reference, data):
        from app.accommodation.models.feedback import AccommodationBookingAmendment

        booking = cls._booking_for_user(user, reference)
        if booking.status not in ("confirmed", "pending_approval"):
            raise NativeAccommodationError(
                "booking_not_amendable",
                "This booking can no longer be amended.",
                409,
            )
        amendment_type = str(data.get("amendment_type") or "other").strip().lower()
        if amendment_type not in {"dates", "guests", "special_requests", "other"}:
            raise NativeAccommodationError(
                "amendment_type_invalid",
                "Choose a supported amendment type.",
                400,
            )
        reason = str(data.get("reason") or "").strip()[:1000]
        amendment = AccommodationBookingAmendment(
            booking_id=booking.id,
            requested_by_user_id=int(user.id),
            amendment_type=amendment_type,
            current_check_in=booking.check_in,
            current_check_out=booking.check_out,
            current_guests=booking.num_guests,
            reason=reason or None,
            status="pending",
        )
        if amendment_type == "dates":
            try:
                new_check_in = date.fromisoformat(str(data.get("requested_check_in") or ""))
                new_check_out = date.fromisoformat(str(data.get("requested_check_out") or ""))
                property_today = booking.accommodation_property.local_today()
            except (TypeError, ValueError, AttributeError) as exc:
                raise NativeAccommodationError(
                    "amendment_dates_invalid",
                    "Enter valid new check-in and check-out dates.",
                    400,
                ) from exc
            if new_check_in < property_today or new_check_out <= new_check_in:
                raise NativeAccommodationError(
                    "amendment_dates_invalid",
                    "New check-in must be today or later and check-out must follow check-in.",
                    400,
                )
            amendment.requested_check_in = new_check_in
            amendment.requested_check_out = new_check_out
        elif amendment_type == "guests":
            try:
                guests = int(data.get("requested_guests"))
            except (TypeError, ValueError) as exc:
                raise NativeAccommodationError(
                    "amendment_guests_invalid",
                    "Enter a valid guest count.",
                    400,
                ) from exc
            if not 1 <= guests <= 32:
                raise NativeAccommodationError(
                    "amendment_guests_invalid",
                    "Guest count must be between 1 and 32.",
                    400,
                )
            amendment.requested_guests = guests
        elif amendment_type == "special_requests":
            value = str(data.get("requested_special_requests") or "").strip()
            if not value:
                raise NativeAccommodationError(
                    "amendment_details_required",
                    "Enter the requested changes.",
                    400,
                )
            amendment.requested_special_requests = value[:2000]
        db.session.add(amendment)
        db.session.commit()
        return cls._serialize_amendment(amendment)

    @classmethod
    def create_complaint(cls, user, data):
        from app.accommodation.models.feedback import AccommodationComplaint
        from app.accommodation.models.property import Property

        category = str(data.get("category") or "other").strip().lower()
        priority = str(data.get("priority") or "medium").strip().lower()
        if category not in {"cleanliness", "safety", "billing", "host", "facility", "booking", "other"}:
            raise NativeAccommodationError("complaint_category_invalid", "Choose a valid complaint category.", 400)
        if priority not in {"low", "medium", "high", "urgent"}:
            raise NativeAccommodationError("complaint_priority_invalid", "Choose a valid complaint priority.", 400)
        subject = str(data.get("subject") or "").strip()
        description = str(data.get("description") or "").strip()
        if not subject or not description:
            raise NativeAccommodationError("complaint_fields_required", "Subject and description are required.", 400)
        booking = None
        booking_reference = str(data.get("booking_reference") or "").strip()
        if booking_reference:
            booking = cls._booking_for_user(user, booking_reference)
        property_obj = booking.accommodation_property if booking else None
        property_public_id = str(data.get("property_public_id") or "").strip()
        if property_public_id and property_obj is None:
            property_obj = Property.query.filter_by(
                public_id=property_public_id,
                is_deleted=False,
                is_publicly_visible=True,
            ).first()
            if property_obj is None:
                raise NativeAccommodationError("property_not_found", "Property not found.", 404)
        complaint = AccommodationComplaint(
            user_id=int(user.id),
            booking_id=booking.id if booking else None,
            property_id=property_obj.id if property_obj else None,
            host_user_id=booking.host_user_id if booking else (
                property_obj.owner_user_id if property_obj else None
            ),
            category=category,
            subject=subject[:255],
            description=description[:10000],
            priority=priority,
            status="open",
        )
        complaint.generate_reference()
        db.session.add(complaint)
        db.session.commit()
        try:
            from app.notifications.services import NotificationService
            NotificationService.send(
                user_id=int(user.id),
                notification_type="accommodation_complaint_opened",
                title="Complaint received",
                message=f"Your complaint '{complaint.subject}' has been logged. Reference {complaint.reference}.",
                channels=["in_app"],
                module="accommodation",
            )
        except Exception:
            # The complaint is durable even if the optional notification path is down.
            pass
        return {
            "public_id": str(complaint.public_id),
            "reference": complaint.reference,
            "category": complaint.category,
            "subject": complaint.subject,
            "description": complaint.description,
            "status": complaint.status,
            "priority": complaint.priority,
            "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
        }

    @classmethod
    def submit_review(cls, user, reference, data):
        booking = cls._booking_for_user(user, reference)
        try:
            overall = int(data.get("overall_rating"))
        except (TypeError, ValueError) as exc:
            raise NativeAccommodationError("review_rating_invalid", "Choose an overall rating from 1 to 5.", 400) from exc
        if not 1 <= overall <= 5:
            raise NativeAccommodationError("review_rating_invalid", "Choose an overall rating from 1 to 5.", 400)

        optional_ratings = {}
        for field in (
            "cleanliness_rating",
            "accuracy_rating",
            "checkin_rating",
            "communication_rating",
            "location_rating",
            "value_rating",
        ):
            raw = data.get(field)
            if raw in (None, ""):
                optional_ratings[field] = None
                continue
            try:
                value = int(raw)
            except (TypeError, ValueError) as exc:
                raise NativeAccommodationError("review_rating_invalid", "All ratings must be whole numbers from 1 to 5.", 400) from exc
            if not 1 <= value <= 5:
                raise NativeAccommodationError("review_rating_invalid", "All ratings must be from 1 to 5.", 400)
            optional_ratings[field] = value

        from app.accommodation.services.review_service import ReviewService
        review, error = ReviewService.submit_review(
            booking_id=booking.id,
            reviewer_id=int(user.id),
            overall_rating=overall,
            comment=str(data.get("comment") or "")[:5000],
            **optional_ratings,
        )
        if error:
            raise NativeAccommodationError("review_not_submitted", error, 409)
        return {
            "status": review.status,
            "overall_rating": review.overall_rating,
            "comment": review.comment,
            "published": bool(review.is_published),
            "created_at": review.created_at.isoformat() if review.created_at else None,
        }

    @classmethod
    def list_registrations(cls, user, reference):
        from app.accommodation.models.guest_registration import GuestRegistration

        booking = cls._booking_for_user(user, reference)
        rows = GuestRegistration.query.filter_by(
            booking_id=booking.id,
            is_active=True,
        ).order_by(GuestRegistration.created_at.asc()).all()
        return {
            "booking_reference": booking.booking_reference,
            "items": [
                {
                    "guest_name": row.guest_name,
                    "guest_email": row.guest_email,
                    "guest_phone": row.guest_phone,
                    "relationship_type": row.relationship_type,
                    "age": row.age,
                    "date_of_birth": row.date_of_birth.isoformat() if row.date_of_birth else None,
                    "nationality": row.nationality,
                    "id_document_type": row.id_document_type,
                    "status": row.status,
                    "is_verified": bool(row.is_verified),
                }
                for row in rows
            ],
            "required_fields": (
                booking.accommodation_property.booking_policy.required_registration_fields
                if booking.accommodation_property and booking.accommodation_property.booking_policy
                else []
            ),
            "active_count": len(rows),
            "capacity": int(booking.num_guests or 1),
        }

    @classmethod
    def create_registration(cls, user, reference, data):
        from app.accommodation.models.booking import AccommodationBookingStatus
        from app.accommodation.models.booking_policy import PropertyBookingPolicy
        from app.accommodation.services.registration_service import RegistrationService

        booking = cls._booking_for_user(user, reference)
        if booking.status not in (
            AccommodationBookingStatus.CONFIRMED.value,
            AccommodationBookingStatus.PENDING_APPROVAL.value,
        ):
            raise NativeAccommodationError(
                "registration_unavailable",
                "Guest registration is only available for confirmed or pending-approval bookings.",
                409,
            )
        fields = {
            "full_name": str(data.get("guest_name") or "").strip(),
            "phone": str(data.get("guest_phone") or "").strip(),
            "email": str(data.get("guest_email") or "").strip(),
            "id_document_type": str(data.get("id_document_type") or "").strip(),
            "id_document_number": str(data.get("id_document_number") or "").strip(),
            "date_of_birth": str(data.get("date_of_birth") or "").strip(),
            "nationality": str(data.get("nationality") or "").strip(),
        }
        policy = PropertyBookingPolicy.query.filter_by(property_id=booking.property_id).first()
        required = policy.required_registration_fields if policy and policy.required_registration_fields else []
        for name in required:
            if not fields.get(name):
                raise NativeAccommodationError(
                    "registration_fields_required",
                    f"{name.replace('_', ' ').title()} is required for this booking.",
                    400,
                )
        try:
            age = int(data["age"]) if data.get("age") not in (None, "") else None
            date_of_birth = date.fromisoformat(fields["date_of_birth"]) if fields["date_of_birth"] else None
        except (TypeError, ValueError) as exc:
            raise NativeAccommodationError("registration_details_invalid", "Enter a valid age and date of birth.", 400) from exc

        try:
            row = RegistrationService.create(
                booking,
                name=fields["full_name"],
                email=fields["email"],
                phone=fields["phone"],
                id_document_type=fields["id_document_type"],
                id_document_number=fields["id_document_number"],
                source="self",
                relationship_type=str(data.get("relationship_type") or "adult"),
                age=age,
                date_of_birth=date_of_birth,
                nationality=fields["nationality"],
                guest_user_id=int(user.id) if str(data.get("relationship_type") or "adult").strip().lower() == "primary" else None,
            )
        except ValueError as exc:
            raise NativeAccommodationError("registration_not_created", str(exc), 409) from exc
        return {
            "guest_name": row.guest_name,
            "guest_email": row.guest_email,
            "guest_phone": row.guest_phone,
            "relationship_type": row.relationship_type,
            "age": row.age,
            "date_of_birth": row.date_of_birth.isoformat() if row.date_of_birth else None,
            "nationality": row.nationality,
            "id_document_type": row.id_document_type,
            "status": row.status,
            "is_verified": bool(row.is_verified),
        }

    @classmethod
    def transition_stay(cls, user, reference, *, action, ip_address=None, user_agent=None):
        from app.accommodation.models.booking import AccommodationBookingStatus
        from app.accommodation.state_machine.booking_states import BookingStateMachine, InvalidStateTransition

        booking = cls._booking_for_user(user, reference)
        if action == "check_in":
            target = AccommodationBookingStatus.CHECKED_IN
            trigger = "guest_self_checkin"
            booking.is_checked_in = True
            timestamp_field = "checked_in_at"
            actor_field = "checked_in_by"
            reason = "Guest self check-in"
        elif action == "check_out":
            target = AccommodationBookingStatus.CHECKED_OUT
            trigger = "guest_self_checkout"
            booking.is_checked_out = True
            timestamp_field = "checked_out_at"
            actor_field = "checked_out_by"
            reason = "Guest self check-out"
        else:
            raise NativeAccommodationError("stay_action_invalid", "Unsupported stay action.", 400)
        try:
            BookingStateMachine.transition(
                booking,
                target,
                changed_by_user_id=int(user.id),
                reason=reason,
                ip_address=ip_address,
                user_agent=user_agent,
                trigger=trigger,
            )
        except InvalidStateTransition as exc:
            db.session.rollback()
            raise NativeAccommodationError(
                "stay_action_unavailable",
                "This action is not available yet. Check the booking dates and registration requirements.",
                409,
            ) from exc
        setattr(booking, timestamp_field, datetime.now(timezone.utc))
        setattr(booking, actor_field, int(user.id))
        db.session.commit()
        return NativeAccommodationService._serialize_booking(booking)

    @classmethod
    def add_special_request(cls, user, reference, data):
        from app.accommodation.services.special_request_service import SpecialRequestService

        booking = cls._booking_for_user(user, reference)
        text = str(data.get("request_text") or "").strip()
        if not text:
            raise NativeAccommodationError("special_request_required", "Enter your request.", 400)
        if len(text) > 2000:
            raise NativeAccommodationError("special_request_too_long", "Your request must be 2,000 characters or fewer.", 400)
        try:
            item = SpecialRequestService.add_request(
                booking.id,
                text,
                request_type=str(data.get("request_type") or "other"),
                requested_by_user_id=int(user.id),
                source="dashboard",
            )
        except ValueError as exc:
            raise NativeAccommodationError("special_request_invalid", str(exc), 400) from exc
        return {
            "request_type": item.request_type,
            "request_text": item.request_text,
            "status": item.status,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }

    @classmethod
    def get_guest_pass(cls, user, reference):
        booking = cls._booking_for_user(user, reference)
        try:
            from app.utils.url import absolute_url_for
            pass_url = absolute_url_for("accommodation.guest_pass", reference=booking.booking_reference)
        except Exception:
            from flask import url_for
            pass_url = url_for("accommodation.guest_pass", reference=booking.booking_reference, _external=True)
        return {
            "booking_reference": booking.booking_reference,
            "pass_url": pass_url,
            "property_title": booking.accommodation_property.title if booking.accommodation_property else None,
            "check_in": booking.check_in.isoformat() if booking.check_in else None,
            "check_out": booking.check_out.isoformat() if booking.check_out else None,
            "guest_name": booking.primary_guest_name or booking.guest_name,
        }

    @classmethod
    def pay_outstanding_balance(cls, user, reference, *, pin, client_idempotency_key):
        from app.accommodation.models.booking_payment import AccommodationBookingPayment
        from app.accommodation.services.payment_processors.wallet_processor import WalletProcessor

        booking = cls._booking_for_user(user, reference)
        raw_key = str(client_idempotency_key or "").strip()
        if not 8 <= len(raw_key) <= 128:
            raise NativeAccommodationError(
                "idempotency_key_required",
                "A unique payment request key is required.",
                400,
            )
        if not str(pin or "").strip():
            raise NativeAccommodationError("transaction_pin_required", "Enter your wallet transaction PIN.", 403)
        amount_due = Decimal(str(booking.amount_due or 0))
        if amount_due <= Decimal("0.00"):
            amount_due = max(
                Decimal("0.00"),
                Decimal(str(booking.total_amount or 0)) - Decimal(str(booking.amount_paid or 0)),
            )
        if amount_due <= Decimal("0.00"):
            raise NativeAccommodationError("no_balance_due", "There is no outstanding balance to pay.", 409)

        idempotency_key = hashlib.sha256(
            f"accommodation-balance-v1:{int(user.id)}:{booking.booking_reference}:{raw_key}".encode("utf-8")
        ).hexdigest()[:64]
        event = AccommodationBookingPayment.query.filter_by(
            idempotency_key=idempotency_key,
        ).first()
        if event and event.payment_status == "success" and event.wallet_txn_id:
            return NativeAccommodationService._serialize_booking(booking)
        if event and event.payment_status == "pending":
            raise NativeAccommodationError("payment_in_progress", "This balance payment is already processing.", 409)
        if event is None:
            event = AccommodationBookingPayment(
                booking_id=booking.id,
                wallet_txn_id=None,
                payment_reference=AccommodationBookingPayment.generate_payment_reference(),
                payment_status="pending",
                payment_method="wallet",
                payment_gateway="wallet",
                idempotency_key=idempotency_key,
            )
            db.session.add(event)
        else:
            event.payment_status = "pending"
            event.failure_reason = None
            event.retry_count = int(event.retry_count or 0) + 1

        # WalletProcessor resolves the booking by its idempotency key and
        # MarketplaceService enforces the transaction PIN and ledger rules.
        booking.idempotency_key = idempotency_key
        db.session.commit()
        success, txn_id, error = WalletProcessor().charge(
            user_id=int(user.id),
            amount=amount_due,
            currency=str(booking.currency or "USD").upper(),
            description=f"Accommodation balance payment {booking.booking_reference}",
            idempotency_key=idempotency_key,
            metadata={
                "transaction_pin": str(pin),
                "balance_payment": True,
                "booking_reference": booking.booking_reference,
            },
        )
        if not success:
            event.payment_status = "failed"
            event.failure_reason = str(error or "Wallet payment failed.")[:2000]
            db.session.commit()
            status = 402 if "insufficient" in str(error or "").lower() else 409
            raise NativeAccommodationError("balance_payment_failed", str(error or "Wallet payment failed."), status)

        # The payment event's unique idempotency key prevents a retry from
        # applying the same wallet transaction to the balance twice.
        event.wallet_txn_id = str(txn_id)
        event.gateway_transaction_id = str(txn_id)
        event.payment_status = "success"
        paid_before = Decimal(str(booking.amount_paid or 0))
        booking.amount_paid = paid_before + amount_due
        booking.amount_due = max(Decimal("0.00"), Decimal(str(booking.total_amount or 0)) - booking.amount_paid)
        booking.payment_status = "paid" if booking.amount_due <= Decimal("0.00") else "partially_paid"
        booking.wallet_txn_id = str(txn_id)
        if booking.amount_due <= Decimal("0.00"):
            booking.paid_at = datetime.now(timezone.utc)
        db.session.commit()
        return NativeAccommodationService._serialize_booking(booking)
