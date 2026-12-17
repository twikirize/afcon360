# app/transport/services/rating_service.py
"""
Booking Rating Service - rider feedback for a completed trip's driver.

Purpose:
    Single canonical write path for ``transport_ratings``. Both the web rider
    ride page (templates/transport/rides/show.html) and the mobile User app
    submit through the same owner-scoped API resource, which delegates here.

Guards (all declared by app/transport/models.py::Rating, enforced here so a
bad payload never reaches a database CHECK/NOT NULL):
    * one rating per booking (uq_rating_booking) - a second submit is a
      409-style conflict, never a silent overwrite;
    * overall_rating between 1 and 5 (chk_rating_range);
    * felt_safe is NOT NULL - the rider must answer the safety question;
    * the trip must be completed and must have had a driver assigned.

Aggregates:
    DriverProfile.average_rating / total_ratings / rating_distribution are
    recomputed from the ratings table inside the same transaction (the table
    is the source of truth), so two concurrent submits cannot clobber each
    other with a read-modify-write average.
"""
import logging
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import func, select

from app.extensions import db
from app.transport.models import Booking, BookingStatus, DriverProfile, Rating
from app.utils.audit import audit_log
from app.utils.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)

logger = logging.getLogger(__name__)

# Optional aspect scores share the 1-5 scale of the overall score.
ASPECT_RATING_FIELDS = (
    "punctuality_rating",
    "vehicle_condition_rating",
    "driver_behavior_rating",
    "safety_rating",
    "value_for_money_rating",
)

REVIEW_TITLE_MAX = 200      # model: db.String(200)
SAFETY_INCIDENT_TYPE_MAX = 50  # model: db.String(50)
REVIEW_TEXT_MAX = 2000
SAFETY_CONCERN_DETAILS_MAX = 2000

RATING_PROVIDER_TYPE = "driver"


def _clean_text(value: Any, *, field: str, maximum: int) -> Optional[str]:
    """Normalise an optional free-text field to None or a length-capped string."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > maximum:
        raise ValidationError(
            message=f"{field} must be {maximum} characters or fewer",
            field=field,
            code="rating_text_too_long",
        )
    return text


def _clean_score(value: Any, *, field: str, required: bool) -> Optional[int]:
    """Normalise an optional/required 1-5 integer score."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValidationError(
                message="A rating from 1 to 5 is required",
                field=field,
                code="rating_required",
            )
        return None

    # bool is a subclass of int in Python, and int(4.5) truncates. Accept
    # only actual integers or digit-only strings; never coerce arbitrary values.
    if isinstance(value, bool):
        raise ValidationError(
            message=f"{field} must be a whole number between 1 and 5",
            field=field,
            code="invalid_rating",
        )
    if isinstance(value, int):
        score = value
    elif isinstance(value, str):
        text = value.strip()
        if not text or not text.isascii() or not text.isdigit():
            raise ValidationError(
                message=f"{field} must be a whole number between 1 and 5",
                field=field,
                code="invalid_rating",
            )
        score = int(text)
    else:
        raise ValidationError(
            message=f"{field} must be a whole number between 1 and 5",
            field=field,
            code="invalid_rating",
        )

    if score < 1 or score > 5:
        raise ValidationError(
            message=f"{field} must be between 1 and 5",
            field=field,
            code="invalid_rating",
        )
    return score


def _clean_bool(value: Any, *, field: str, required: bool) -> Optional[bool]:
    """Normalise a boolean. ``false`` must survive (never treated as absent)."""
    if value is None:
        if required:
            raise ValidationError(
                message="Please answer the safety question",
                field=field,
                code="felt_safe_required",
            )
        return False
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no"):
        return False
    raise ValidationError(
        message=f"{field} must be true or false",
        field=field,
        code="invalid_flag",
    )


class RatingService:
    """Business logic for transport booking ratings."""

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def submit_booking_rating(
        self,
        booking: Booking,
        *,
        user_id: int,
        payload: Dict[str, Any],
    ) -> Rating:
        """Create the single rating a rider may leave for a completed trip.

        Ownership is expected to be proven by the calling resource; it is
        re-checked here because the booking object is the authorization
        boundary for the write.
        """
        if booking is None or booking.is_deleted:
            raise NotFoundError(
                "Booking not found", resource_type="booking", resource_id=None
            )
        if booking.user_id != user_id:
            raise AuthorizationError(
                "Only the rider who booked this trip can rate it"
            )
        if booking.status != BookingStatus.COMPLETED:
            raise ConflictError(
                message="A trip can be rated once it is completed",
                resource="booking",
                conflict_type="trip_not_completed",
                code="trip_not_completed",
            )
        if booking.assigned_driver_id is None:
            raise ConflictError(
                message="This trip had no driver to rate",
                resource="booking",
                conflict_type="driver_not_assigned",
                code="driver_not_assigned",
            )
        if self._existing_rating(booking.id) is not None:
            raise ConflictError(
                message="You have already rated this trip",
                resource="booking",
                conflict_type="rating_already_submitted",
                code="rating_already_submitted",
            )

        payload = payload or {}
        overall = _clean_score(
            payload.get("overall_rating"), field="overall_rating", required=True
        )
        felt_safe = _clean_bool(payload.get("felt_safe"), field="felt_safe", required=True)

        aspects = {
            field: _clean_score(payload.get(field), field=field, required=False)
            for field in ASPECT_RATING_FIELDS
        }

        # A safety concern is opt-in; when reported, its details must persist.
        concern_reported = _clean_bool(
            payload.get("safety_concern_reported"),
            field="safety_concern_reported",
            required=False,
        )
        concern_details = _clean_text(
            payload.get("safety_concern_details"),
            field="safety_concern_details",
            maximum=SAFETY_CONCERN_DETAILS_MAX,
        )
        incident_type = _clean_text(
            payload.get("safety_incident_type"),
            field="safety_incident_type",
            maximum=SAFETY_INCIDENT_TYPE_MAX,
        )

        rating = Rating(
            booking_id=booking.id,
            user_id=user_id,
            provider_type=RATING_PROVIDER_TYPE,
            provider_id=booking.assigned_driver_id,
            overall_rating=overall,
            punctuality_rating=aspects["punctuality_rating"],
            vehicle_condition_rating=aspects["vehicle_condition_rating"],
            driver_behavior_rating=aspects["driver_behavior_rating"],
            safety_rating=aspects["safety_rating"],
            value_for_money_rating=aspects["value_for_money_rating"],
            felt_safe=felt_safe,
            safety_concern_reported=concern_reported,
            safety_concern_details=concern_details,
            safety_incident_type=incident_type,
            review_title=_clean_text(
                payload.get("review_title"),
                field="review_title",
                maximum=REVIEW_TITLE_MAX,
            ),
            review_text=_clean_text(
                payload.get("review_text") if "review_text" in payload
                else payload.get("comment"),
                field="review_text",
                maximum=REVIEW_TEXT_MAX,
            ),
            is_verified_booking=True,
        )
        db.session.add(rating)
        db.session.flush()

        self._refresh_driver_aggregates(booking.assigned_driver_id)

        audit_log(
            action="transport_booking_rated",
            resource_type="transport_rating",
            resource_id=rating.id,
            user_id=user_id,
            details={
                "booking_id": booking.id,
                "booking_reference": booking.booking_reference,
                "overall_rating": overall,
                "felt_safe": felt_safe,
                "safety_concern_reported": concern_reported,
            },
        )
        db.session.commit()
        logger.info(
            "Rider %s rated trip %s %s/5 (felt_safe=%s)",
            user_id, booking.booking_reference, overall, felt_safe,
        )
        return rating

    # ------------------------------------------------------------------
    # Reads / helpers
    # ------------------------------------------------------------------

    def _existing_rating(self, booking_id: int) -> Optional[Rating]:
        return Rating.query.filter_by(
            booking_id=booking_id, is_deleted=False
        ).first()

    def get_booking_rating(self, booking_id: int) -> Optional[Rating]:
        """The rider-visible rating for a booking, if one was submitted."""
        return self._existing_rating(booking_id)

    def _refresh_driver_aggregates(self, driver_id: int) -> None:
        """Recompute DriverProfile rating counters from the ratings table."""
        # Serialize all aggregate refreshes for this driver. The row lock is
        # acquired before reading the ratings table, so a concurrent submit
        # waits for the prior transaction to commit and then sees its rating.
        profile = db.session.execute(
            select(DriverProfile)
            .where(DriverProfile.id == driver_id)
            .with_for_update()
        ).scalar_one_or_none()
        if profile is None:
            logger.warning("Rating saved for missing driver profile %s", driver_id)
            return

        rows = (
            db.session.query(Rating.overall_rating, func.count(Rating.id))
            .filter(
                Rating.provider_type == RATING_PROVIDER_TYPE,
                Rating.provider_id == driver_id,
                Rating.is_deleted == False,  # noqa: E712
            )
            .group_by(Rating.overall_rating)
            .all()
        )
        distribution = {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0}
        total = 0
        weighted = 0
        for score, count in rows:
            key = str(score)
            if key in distribution:
                distribution[key] = int(count)
            total += int(count)
            weighted += int(score) * int(count)

        profile.rating_distribution = distribution
        profile.total_ratings = total
        profile.average_rating = (
            round(weighted / total, 2) if total else Decimal("0.00")
        )
        db.session.add(profile)

    def serialize_for_rider(self, rating: Optional[Rating]) -> Optional[Dict[str, Any]]:
        """Rider-safe projection of a rating (dual-ID law: no internal FKs).

        Mirrors what the rider is allowed to see of their own feedback:
        the scores, the safety answer, the review text and the submit time.
        ``booking_id``/``user_id``/``provider_id``/``responded_by`` and the
        moderation columns stay behind the admin boundary.
        """
        if rating is None:
            return None
        return {
            "overall_rating": rating.overall_rating,
            "punctuality_rating": rating.punctuality_rating,
            "vehicle_condition_rating": rating.vehicle_condition_rating,
            "driver_behavior_rating": rating.driver_behavior_rating,
            "safety_rating": rating.safety_rating,
            "value_for_money_rating": rating.value_for_money_rating,
            "felt_safe": rating.felt_safe,
            "safety_concern_reported": bool(rating.safety_concern_reported),
            "review_title": rating.review_title,
            "review_text": rating.review_text,
            "created_at": (
                rating.created_at.isoformat() if rating.created_at else None
            ),
        }


# ------------------------------------------------------------------
# Singleton getter
# ------------------------------------------------------------------
_service_instance = None


def get_rating_service() -> RatingService:
    global _service_instance
    if _service_instance is None:
        _service_instance = RatingService()
    return _service_instance
